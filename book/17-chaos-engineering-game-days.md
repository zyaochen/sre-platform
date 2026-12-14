# PLT-17｜混沌与冷启动｜混沌工程实验设计与安全护栏：稳态假说、故障注入层次、自动中止与演练真效度

> **一句话**：把生产节点随机下线或凭直觉拔网线制造的是失控事故而非混沌工程；可落地、可审计的混沌工程依赖五步受控实验闭环——量化稳态假说、按统计功效与月度错误预算框定爆炸半径、按最小权限选择内核/代理/云控三层故障注入、以带外硬超时兜底端到端自动中止链路，并用高真效度标尺根除「剧场式演练」。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何 1%–10% 实验流量配合 60 s 自动中止，即便实验组 100% 失败，对 99.95% 月度错误预算（21.6 min）的最坏消耗仍不超过 0.46%，而缺少护栏的 10 分钟全量人工介入一次就会吞掉 46.30%？
> - 为何 3 层串行 RPC 调用链单独注入 5% 丢包时超时率仅 0.76%、单独注入每跳 100 ms 延迟时超时率为 0.00%，但两者同时注入却让超时率跃升至 14.26%（双向丢包时达 26.49%），放大 18.80 倍？
> - 为何纸面宣称的「30 秒自动止损」，在叠加指标采集周期、CloudWatch/Prometheus 多点评估与 BGP/路由收敛后，真实生效时间往往拉长到 150–210 秒，甚至因监控同域掉进 `INSUFFICIENT_DATA` 而彻底失灵？
> - 为何双机房并行转发生产流量稳定运行数月，一做 100% 活流量容灾切流仍会引发 32 分钟大面积中断，以及为何「提前扩容、只挑无状态服务、低谷跑完归档」的剧场式演练反而会放大线上脆弱性？
>
> 使用方式：第 1 章建立稳态假说、样本量功效与错误预算护栏算术；第 2 章拆解三层故障注入矩阵与 3 层 RPC 复合超时放大模型；第 3 章剖析自动中止延迟、数据缺失盲区与注入残留清理；第 4 章给出反剧场式演练的真效度标尺与渐进放量矩阵；第 5 章对照一手公开事故、开源缺陷审计、官方演练规范与机制推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **预算护栏把最坏风险锁在月度配额的几百分之一内**：按 99.95% 月度 SLO（30 天共 21.6 min = 1,296 s 错误预算）计算[[5]](https://sre.google/sre-book/service-level-objectives/)，在实验组 100% 失败、对照组正常的最坏假设下，若自动中止在 60 s 内生效，1%、5%、10% 实验流量对应的等效全站不可用耗时分别为 0.60 s、3.00 s 与 6.00 s，仅占月度预算的 0.0463%（约 0.05%，即 1/2,160）、0.2315%（约 0.23%，即 1/432）与 0.4630%（约 0.46%，即 1/216）；若中止压缩至 30 s，三档降至 0.0231%（0.02%）、0.1157%（0.12%）与 0.2315%（0.23%）。相反，全量 100% 流量无自动中止、靠值班 600 s（10 min）人工恢复，单次最坏即耗去 46.30% 月度预算。
- **延迟与丢包在多层串行 RPC 上存在相变式复合放大**：在 3 跳串行 RPC 链路（单跳基线 30 ms、总基线 90 ms、端到端超时 500 ms、Linux TCP 最小重传超时 200 ms）上，仅注入 5% 单向丢包时超时率仅 0.76%，仅注入每跳 +100 ms 延迟时超时率 0.00%（总耗时 390 ms）；两者叠加后剩余裕量从 410 ms 缩至 110 ms，小于单次 200 ms TCP RTO，任意一跳丢包即触发超时，超时率跳升至 14.26%（放大 18.80 倍），双向 5% 丢包时进一步升至 26.49%[[16]](https://man7.org/linux/man-pages/man8/tc-netem.8.html)[[17]](https://datatracker.ietf.org/doc/html/rfc6298)。
- **自动中止的真实耗时由告警评估窗口与数据面收敛主导**：AWS FIS 支持每个模板绑定最多 5 条 Amazon CloudWatch Alarm 作为 Stop Conditions[[7]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)[[11]](https://docs.aws.amazon.com/fis/latest/userguide/fis-quotas.html)，Prometheus 告警受 `evaluation_interval` 与 `for` 持续期制约[[22]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)。常规 `1 min × 2 点` 的 CloudWatch 告警配合 FIS 撤回端到端耗时约 150 s，`1 min × 3 点` 达 210 s；若注入切断了指标上报而未将 CloudWatch 缺失数据策略设为 `breaching`，告警会陷入 `INSUFFICIENT_DATA` 而静默跳过中止[[12]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html)。
- **故障注入器自身是高危控制面，清理与中止缺陷会把实验拖成事故**：`tc netem` 缺乏内置 TTL，异常退出会留下孤儿 qdisc；Chaos Mesh 靠 Finalizer 追踪恢复，强行剥离可能遗留底层规则[[20]](https://chaos-mesh.org/docs/clean-up-chaos-experiments/)。社区核实的两起缺陷——PR `#4829` 修复前 `CrashLoopBackOff` Pod 致 `ipset`/`iptables`/`tc` 永久残留[[25]](https://github.com/chaos-mesh/chaos-mesh/pull/4829)，以及截至 2026 年 12 月仍处于 `open` 状态的 Issue `#5306` 致 `StatusCheck` 在 `recordsHistoryLimit < failureThreshold` 时永不中止[[26]](https://github.com/chaos-mesh/chaos-mesh/issues/5306)——证明注入器需叠加独立带外超时与无残留巡检。
- **高真效度演练的核心判据是真实条件与护栏转化率**：Google DiRT 年度演练在生产系统施加可控中断以暴露未知弱点[[4]](https://sre.google/sre-book/lessons-learned/)，Wikimedia 每半年执行带提前 3 周 Dry Run 与 Live Test 的双中心活流量切换[[24]](https://wikitech.wikimedia.org/wiki/Switch_Datacenter)。只挑无状态服务、事前扩容、低谷避开核心依赖的剧场式演练只会制造虚假安全感，演练的价值在于把暴露出的路径错配、超时失算与监控盲区固化为常态化回归护栏[[1]](https://principlesofchaos.org/)[[23]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)。

本篇对应全书「验证与冷启动」维度的起点。前四个阶段已经建立起声明式 IaC 状态底座、抗自依赖交付流水线、多集群隔离舰队以及压测与 FinOps 容量模型，但任何未经真实故障扰动检验的冗余设计都只是静态假设——配置漂移与拓扑演进会悄然引入隐性单点与超时错配。混沌工程把「等真实事故验证架构」转变为「在错误预算可控边界内主动证伪冗余假说」，为后续 `PLT-18` 的隐蔽依赖发现、`PLT-19` 的云区域逃生与 `PLT-20` 的零依赖冷启动奠定验证基石。

![混沌实验五步闭环用稳态假说与自动中止锁定生产风险](assets/17-chaos-engineering-game-days/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 实验前如何定量框定流量切片、观测时长与预算上限？ | 稳态假说、双比例 Z 检验、错误预算最坏消耗 | `calc/17.py`、SLO 看板 |
| 第 2 章 | 内核、代理、云控三层如何选型？复合故障为何放大超时？ | `tc netem`、Envoy Fault Filter、Chaos Mesh / FIS、离散卷积 | `tc`、Envoy、AWS FIS |
| 第 3 章 | 为何自动中止拖到 150 s 以上？缺失数据与残留怎么防？ | 四段中止延迟拆解、`TreatMissingData`、Safety Lever、Finalizer | CloudWatch、Prometheus |
| 第 4 章 | 如何根除剧场式演练，把发现转化为永久护栏？ | Google DiRT、Netflix ChAP、5 维真效度卡与四象限放量 | GameDay 矩阵、CI 回归 |
| 第 5 章 | 活流量切流与混沌工具缺陷究竟如何酿成事故？ | 路径缺陷+BGP 收敛、CrashLoop 残留、StatusCheck 截断盲区 | GitHub 复盘、Chaos Mesh |
| 第 6 章 | 实验准入、中止负测、零残留核验与应急止损怎么操作？ | 12 项量化检查阈值、带外止损开关与无残留验证 | `aws fis`、`kubectl`、`tc` |

---

## 第 1 章 · 稳态假说与受控实验设计：把混沌演练变成可证伪的科学实验

直接往生产集群随机杀 Pod 或临时敲一条丢包命令，制造的是没有对照与止损线的破坏。Principles of Chaos Engineering 将混沌工程定义为：通过对系统开展受控实验，建立对系统在生产环境动荡条件下保持稳定的信心[[1]](https://principlesofchaos.org/)。Ali Basiri 等人在 2016 年 *IEEE Software* 论文中指出，面对高频持续发布的分布式微服务架构，仅靠静态代码审查与组件单测已无法推断全局涌现行为，唯有在系统边界开展经验探索，观测可量化的外部输出[[2]](https://arxiv.org/abs/1702.05843)。

### 1.1 稳态假说（Steady-State Hypothesis）：看业务 SLI 而非内部 CPU

混沌实验的常见误区是把「Pod 未重启」「CPU 低于 80%」当作通过标准。Principles of Chaos 强调，稳态假说锚定代表真实用户体验的可度量输出，而非内部属性[[1]](https://principlesofchaos.org/)。容器处于 `Running` 状态，不代表用户结算请求没有卡死在耗尽的数据库连接池里。一条可机器判定的稳态假说包含四个要素：

1. **边界 SLI 口径**：选用调用方可见的黄金指标——业务口径有效成功率、端到端 p95/p99 延迟、核心吞吐（如 Netflix ChAP 追踪的每秒视频起播成功次数 SPS[[3]](https://arxiv.org/abs/1905.04648)）及数据一致性差值。
2. **基线区间与证伪阈值**：明确同期稳态基线（如基线错误率 $`p_0 = 0.10\%`$、p99 延迟 180 ms）与越界判据（如实验组错误率高出对照组 `+0.20%` 或 p99 超 350 ms 持续 30 s）。
3. **同期对照隔离**：避免仅做「实验前后时间对比」。线上流量受外部事件与发布波动干扰，Netflix ChAP 通过 Spinnaker 并行拉起同构的对照组（baseline）与实验组（canary）小型克隆集群，将小比例真实流量均分至两组实时比对 KPI，剥离时间漂移与流量成分混淆[[3]](https://arxiv.org/abs/1905.04648)。
4. **次生效应记录**：注入前写明预期容错行为（如单 AZ 缓存失联后 50 ms 内超时回源、数据库 CPU 升幅 ≤15 个百分点）。哪怕用户侧 SLI 侥幸未破红线，只要数据库 CPU 冲高 50 个百分点，即算发现高价值隐藏瓶颈。

### 1.2 统计功效与观测窗口算术：1% 流量在低 QPS 服务上为何得出假阴性

缩小实验组流量能压低爆炸半径，却会拉长检出退化所需时间。设对照组基线错误率为 $`p_0`$，待检出的退化错误率为 $`p_1 = p_0 + \Delta`$，双侧显著性 $`\alpha = 0.05`$（$`z_{1-\alpha/2} \approx 1.960`$）、功效 $`1 - \beta = 0.80`$（$`z_{1-\beta} \approx 0.842`$），均值 $`\bar{p} = (p_0 + p_1)/2`$。由双比例 Z 检验公式，每组最小样本量 $`n`$ 与观测时长 $`T_{\text{obs}} = n / (Q \cdot f)`$ 为（序贯检验细节见 [CTL-15｜变更控制｜金丝雀的统计判定：样本量与功效、SPRT 与 mSPRT 序贯检验、多重比较与偷看问题](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/)）：

$$n = \left\lceil \frac{\left(z_{1-\alpha/2}\sqrt{2\bar{p}(1-\bar{p})} + z_{1-\beta}\sqrt{p_0(1-p_0) + p_1(1-p_1)}\right)^2}{(p_1 - p_0)^2} \right\rceil$$

运行 `python3 calc/17.py`（Model 4，基线 $`p_0 = 0.1\%`$）得不同流量下的最小样本与观测窗口：

| 检出目标（$`p_0 \to p_1`$） | 绝对增量 $`\Delta`$ | 服务总 QPS | 实验占比 $`f`$ | 实验组 QPS | 每组样本量 $`n`$ | 最小观测（s） | 最小观测（min） |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.1% → 0.3% | +0.2% | 5,000 req/s | 1% | 50 req/s | 7,833 | 156.7 s | 2.61 min |
| 0.1% → 0.3% | +0.2% | 5,000 req/s | 5% | 250 req/s | 7,833 | 31.3 s | 0.52 min |
| 0.1% → 0.6% | +0.5% | 5,000 req/s | 1% | 50 req/s | 2,189 | 43.8 s | 0.73 min |
| 0.1% → 0.3% | +0.2% | 200 req/s | 1% | 2 req/s | 7,833 | 3,916.5 s | 65.28 min |
| 0.1% → 0.3% | +0.2% | 200 req/s | 5% | 10 req/s | 7,833 | 783.3 s | 13.05 min |
| 0.1% → 0.6% | +0.5% | 200 req/s | 5% | 10 req/s | 2,189 | 218.9 s | 3.65 min |

在 5,000 req/s 网关上，1% 流量（50 req/s）仅需 156.7 s（2.61 min）即可检出 +0.2% 错误率抬升，5% 流量仅需 31.3 s；但 200 req/s 的中小服务若机械套用「1% 流量跑 5 分钟」，每组仅采到 600 个请求，远低于 7,833 门槛（需 65.28 min）。对此类服务，工程上要么在护栏保护下将切片放宽至 5% 并观测 13–15 min，要么借助可控合成/回放流量（见 `PLT-14`）补足样本，避免把统计假阴性误判为系统强韧。

### 1.3 爆炸半径阶梯与月度错误预算护栏算术

生产混沌按四级爆炸半径渐进推进：L1 请求染色切片（0.1%–1% 流量，零基建改动）→ L2 单 Pod / 隔离实验副本组（1%–5% 流量）→ L3 单节点 / 单子网（5%–15% 流量）→ L4 单 AZ 断电与跨区切流（25%–100% 区域流量）。

用精确算术校验这套阶梯的预算安全边界（`calc/17.py` Model 1）。按 30 天标准月（43,200 min = 2,592,000 s），99.95% SLO 的月度错误预算为 $`B_{99.95} = 21.6\text{ min} = 1{,}296\text{ s}`$，99.99% SLO 为 $`B_{99.99} = 4.32\text{ min} = 259.2\text{ s}`$[[5]](https://sre.google/sre-book/service-level-objectives/)。取最坏假设：实验组流量占比 $`f`$ 在整个端到端中止耗时 $`T_{\text{abort}}`$ 内 100% 全部失败（$`e_{\text{exp}} = 1.0`$），对照组正常，则等效全站不可用耗时与预算占比为：

$$\Delta B = f \cdot e_{\text{exp}} \cdot T_{\text{abort}}, \qquad \text{BudgetShare} = \frac{\Delta B}{B_{\text{month}}} \times 100\%$$

运行 `python3 calc/17.py` 得到完整预算消耗矩阵：

| 实验流量 $`f`$ | 中止耗时 $`T_{\text{abort}}`$ | 最坏等效不可用 | 占 99.95% 预算（21.6 min） | 两位约数 | 折合预算分数 | 占 99.99% 预算（4.32 min） |
|---:|---:|---:|---:|---:|---:|---:|
| 1.0% | 30 s | 0.30 s (0.005 min) | 0.0231% | 0.02% | 1 / 4,320 | 0.1157% |
| 1.0% | 60 s | 0.60 s (0.010 min) | 0.0463% | 0.05% | 1 / 2,160 | 0.2315% |
| 1.0% | 180 s | 1.80 s (0.030 min) | 0.1389% | 0.14% | 1 / 720 | 0.6944% |
| 1.0% | 600 s | 6.00 s (0.100 min) | 0.4630% | 0.46% | 1 / 216 | 2.3148% |
| 5.0% | 30 s | 1.50 s (0.025 min) | 0.1157% | 0.12% | 1 / 864 | 0.5787% |
| 5.0% | 60 s | 3.00 s (0.050 min) | 0.2315% | 0.23% | 1 / 432 | 1.1574% |
| 5.0% | 180 s | 9.00 s (0.150 min) | 0.6944% | 0.69% | 1 / 144 | 3.4722% |
| 5.0% | 600 s | 30.00 s (0.500 min) | 2.3148% | 2.31% | 1 / 43.2 | 11.5741% |
| 10.0% | 30 s | 3.00 s (0.050 min) | 0.2315% | 0.23% | 1 / 432 | 1.1574% |
| 10.0% | 60 s | 6.00 s (0.100 min) | 0.4630% | 0.46% | 1 / 216 | 2.3148% |
| 10.0% | 180 s | 18.00 s (0.300 min) | 1.3889% | 1.39% | 1 / 72 | 6.9444% |
| 10.0% | 600 s | 60.00 s (1.000 min) | 4.6296% | 4.63% | 1 / 21.6 | 23.1481% |
| 25.0% | 60 s | 15.00 s (0.250 min) | 1.1574% | 1.16% | 1 / 86.4 | 5.7870% |
| 100.0% | 60 s | 60.00 s (1.000 min) | 4.6296% | 4.63% | 1 / 21.6 | 23.1481% |
| 100.0% | 600 s | 600.00 s (10.00 min) | 46.2963% | 46.30% | 1 / 2.2 | 231.4815% |

![60 秒中止将 1% 到 10% 流量实验最坏预算消耗锁在 0.46% 内](assets/17-chaos-engineering-game-days/fig-02.svg)

结果清晰划定了安全护栏的数学红线：
1. **60 s 中止把 1%–10% 流量实验稳锁在 0.5% 红线内**：99.95% SLO 下，1%/5%/10% 流量在 60 s 内止损的最坏消耗分别仅 0.05%、0.23% 与 0.46%，处于单次实验 0.5%（6.48 s）月度红线之内；一旦放大到 25% 流量（1.16%）或中止拖到 180 s（10% 流量达 1.39%），即越过单次红线。
2. **缺失自动中止会把可控实验变成灾难**：若退回人工 600 s（10 min）处置，10% 流量最坏耗去 4.63% 预算，100% 全量实验一次直接吞掉 46.30%；若演变为 32 min（1,920 s）级全量中断，消耗高达 99.95% 月度预算的 148.15%。
3. **99.99% 核心服务同步收紧切片**：4.32 min 预算下，10% 流量 + 60 s 中止占比达 2.31%，常态演练宜收紧到 1% 流量 + 30–60 s 中止（0.12%–0.23%），且月度剩余错误预算低于 20% 时冻结非应急注入（错误预算政策见 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](https://zyaochen.github.io/sre-runbook/02-slo-math/)）。

![中止耗时拉长到 600 秒时，10% 流量实验最坏耗去 4.63% 预算](assets/17-chaos-engineering-game-days/fig-03.svg)

---

## 第 2 章 · 分层故障注入工程矩阵：内核网络、应用代理与云控制面

不同抽象层的故障注入器在隔离粒度、拟真度、权限面与清理风险上截然不同。按故障假说选取最小必要层次，并在注入前算清多层调用链的复合放大，是避免误伤同机租户与触发级联雪崩的关键。

### 2.1 内核与网络层：`tc netem` 的真实边界与孤儿规则风险

Linux `iproute2` 中的 `tc netem`（Network Emulator）队列规则在内核收发路径上提供延迟、抖动、相关性、随机丢包、4 状态马尔可夫突发丢包、Gilbert-Elliot 模型、数据包损坏、重复、乱序与限速能力[[16]](https://man7.org/linux/man-pages/man8/tc-netem.8.html)。生产环境不直接在宿主机物理网卡裸跑，而是限定在目标容器独立的 network namespace 内并附带自动回滚定时器：

```bash
# 在目标容器 netns 内注入单向 100 ms ± 10 ms（25% 相关性）延迟与 5% 随机丢包
nsenter -t "$TARGET_PID" -n tc qdisc replace dev eth0 root netem \
  delay 100ms 10ms 25% loss random 5%

# 核验生效规则与丢包计数
nsenter -t "$TARGET_PID" -n tc -s qdisc show dev eth0

# 撤回注入
nsenter -t "$TARGET_PID" -n tc qdisc del dev eth0 root
```

`tc-netem(8)` 手册页记载了四条常见工程陷阱[[16]](https://man7.org/linux/man-pages/man8/tc-netem.8.html)：
- **TSQ（TCP Small Queues）导致发送端出口注入失真**：内核 TSQ 会依据本机队列积压反压发送端；为测得逼真的 TCP 拥塞行为，`netem` 需挂载在接收端主机的入口（ingress，通常经 `ifb` 设备重定向），而非仅挂在发送端出口[[16]](https://man7.org/linux/man-pages/man8/tc-netem.8.html)。
- **抖动隐式触发乱序**：`netem` 队列按发送时间戳出队，当抖动大于包间到达间隔时，后发包可能先出队，令 TCP 误判丢包并提前降窗[[16]](https://man7.org/linux/man-pages/man8/tc-netem.8.html)。
- **qdisc 组合冲突与时钟精度**：`netem` 复用 `skb` 控制块存储延迟，与其他分层 qdisc 组合可能失效，且精度受限于内核时钟中断粒度[[16]](https://man7.org/linux/man-pages/man8/tc-netem.8.html)。
- **无内置租约与特权面广**：需 `CAP_NET_ADMIN` 权限且无自动到期机制；若误施于 `hostNetwork: true` 容器或宿主根命名空间，会连带瘫痪 kubelet、节点 DNS 与同机全部租户。

### 2.2 进程与应用代理层：Envoy HTTP Fault Injection 的请求级切片

验证上游超时、熔断与重试预算时，应用代理层比内核层更精准且可毫秒级撤回。Envoy 的 `type.googleapis.com/envoy.extensions.filters.http.fault.v3.HTTPFault` 过滤器支持按目标 `upstream_cluster`、`downstream_nodes` 与 HTTP `headers` 精确匹配流量，注入延迟（`delay`）、HTTP/gRPC 错误中止（`abort`）与响应限速（`response_rate_limit`）[[14]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)[[15]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/filters/http/fault/v3/fault.proto)（网格数据面细节见 [NET-16｜云原生｜南北网关与东西网格：Gateway API、Envoy、Sidecar 与 Ambient Mesh](https://zyaochen.github.io/sre-network/16-gateway-service-mesh/)）。

使用 Envoy 故障过滤器有三条官方安全边界：
1. **置于过滤器链最前端**：`envoy.filters.http.fault` 放在 router 等其他过滤器之前才能截获真实入口路径[[14]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)。
2. **用 `max_active_faults` 封顶并发故障并剥离外部不可信头**：开启头部动态控制（`x-envoy-fault-delay-request`、`x-envoy-fault-abort-request` 等）对不可信客户端暴露极具风险；官方建议配置 `max_active_faults` 限制最大并发活跃故障数，超额请求直接放行并递增 `faults_overflow` 计数[[14]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)[[15]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/filters/http/fault/v3/fault.proto)。
3. **留意 Dry-Run 跳过上限检查**：v3 Proto 的 Dry-Run 模式只记录 `aborts_dry_run` 与动态元数据而不真实中断请求，但它跳过 `max_active_faults` 校验，因此 Dry-Run 命中数可能高于真实强制执行时的中止数[[15]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/filters/http/fault/v3/fault.proto)。

```yaml
http_filters:
  - name: envoy.filters.http.fault
    typed_config:
      "@type": type.googleapis.com/envoy.extensions.filters.http.fault.v3.HTTPFault
      max_active_faults: 100
      upstream_cluster: checkout-backend
      headers:
        - name: x-chaos-slice
          string_match:
            exact: "canary-1pct"
      delay:
        fixed_delay: 0.1s
        percentage: { numerator: 5, denominator: HUNDRED }
      abort:
        http_status: 503
        percentage: { numerator: 1, denominator: HUNDRED }
  - name: envoy.filters.http.router
    typed_config:
      "@type": type.googleapis.com/envoy.extensions.filters.http.router.v3.Router
```

Envoy 无法模拟底层内核 TCP 半开连接耗尽、宿主机磁盘挂起或云控制面扩容拒绝，跨基础设施层的容灾检验需要交给集群与云控注入器[[14]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)。

### 2.3 集群与云控制面层：Chaos Mesh、LitmusChaos 与 AWS FIS 对比

- **Chaos Mesh**：由 Controller Manager 与节点级特权 DaemonSet（`chaos-daemon`）组成。`NetworkChaos` 依赖内核 `NET_SCH_NETEM` 模块支持网络分区、延迟/丢包/乱序模拟与带宽限制[[18]](https://chaos-mesh.org/docs/simulate-network-chaos-on-kubernetes/)。官方文档明示前提：注入期间 Controller Manager 与 Chaos Daemon 之间的连接需要保持畅通，否则已注入的网络故障无法恢复[[18]](https://chaos-mesh.org/docs/simulate-network-chaos-on-kubernetes/)。工作流中通过 `StatusCheck` 执行 HTTP 健康探测并支持失败自动中止[[19]](https://chaos-mesh.org/docs/status-check-in-workflow/)，依赖 Kubernetes Finalizer 确保故障恢复后才删除 CRD[[20]](https://chaos-mesh.org/docs/clean-up-chaos-experiments/)。
- **LitmusChaos**：核心差异在于可插拔 Resilience Probes（`httpProbe`、`promProbe`、`cmdProbe`、`k8sProbe`），支持 `SoT`、`EoT`、`Edge`、`Continuous` 与 `OnChaos`（仅在故障持续期内轮询）五种执行阶段，将各探针通过比例 `probeSuccessPercentage` 写入 `ChaosResult`，并以全部探针与内置准入/退出条件的逻辑与作为最终通过判据[[21]](https://docs.litmuschaos.io/docs/concepts/probes)。
- **AWS Fault Injection Service（FIS）**：面向云基础设施层的托管注入平台。其官方场景库提供预构建的 AZ Availability: Power Interruption 场景，组合多项症状模拟单可用区彻底断电[[10]](https://docs.aws.amazon.com/fis/latest/userguide/az-availability-scenario.html)：通过 `aws:ec2:stop-instances` 停掉带 `AzImpairmentPower` 标签的实例（连带删除 EKS Pod、停止 ECS 任务），通过 `aws:ec2:asg-insufficient-instance-capacity-error` 阻断坏区 Auto Scaling 扩容以检验静态稳定性[[13]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，同步叠加子网断联、RDS 与 ElastiCache 故障转移、EBS 卷无响应及 S3 Express One Zone 受损；默认先注入 30 min 断电症状，随后追加 30 min 模拟恢复期抖动[[10]](https://docs.aws.amazon.com/fis/latest/userguide/az-availability-scenario.html)。每个模板可配最多 5 条 Stop Conditions[[11]](https://docs.aws.amazon.com/fis/latest/userguide/fis-quotas.html)，且每账户每区域提供全局一键拉闸的 Safety Lever[[9]](https://docs.aws.amazon.com/fis/latest/userguide/safety-lever.html)。

![三层故障注入工具在粒度、权限面与清理风险上各划边界](assets/17-chaos-engineering-game-days/fig-04.svg)

### 2.4 复合放大算术：5% 丢包与 100 ms 延迟如何击穿 3 层串行 RPC 链路

真实生产退化常由「排队附加延迟」与「少量物理丢包」共同引发。用精确离散卷积模型（`calc/17.py` Model 2）揭示为何两个单因素看起来极温和的故障叠加后会触发相变悬崖。

设 3 层串行 RPC 调用链 $`A \to B \to C \to D`$（$`H = 3`$ 跳长连接）：单跳正常基线 $`t_0 = 30\text{ ms}`$（含处理与同机房集群网络 RTT，3 跳合计 90 ms），端到端截止时间 $`T_{\text{deadline}} = 500\text{ ms}`$（常态安全裕量 410 ms）。因短 RPC 载荷仅 1–2 个 MSS，丢包无法凑够 3 个 DupACK 触发快速重传，只能触发 TCP 重传超时（RTO）。RFC 6298 定义未测 RTT 前初始 RTO 为 1 s 及连续丢包指数退避[[17]](https://datatracker.ietf.org/doc/html/rfc6298)，已建长连接的 Linux 内核最小基线为 `TCP_RTO_MIN = 200 ms`。单次穿越丢包率 $`p`$ 的链路，经历 $`k`$ 次丢包（概率 $`p^k(1-p)`$）的额外重传耗时为 $`R(k) = \text{RTO}_1 \cdot (2^k - 1)`$（$`k=0 \to 0`$、$`k=1 \to 200\text{ ms}`$、$`k=2 \to 600\text{ ms}`$）。整条链路经 $`M`$ 次独立丢包口（单向 $`M=3`$，双向请求+响应 $`M=6`$）的精确卷积总耗时为：

$$T_{\text{total}} = H \cdot (t_0 + \Delta d) + \sum_{i=1}^{M} R(k_i), \qquad P_{\text{timeout}} = P(T_{\text{total}} > T_{\text{deadline}})$$

运行 `python3 calc/17.py` 得出六组精确解析解：

| 注入场景（3 跳串行，基线 90 ms，Deadline 500 ms） | 基础耗时 | 剩余裕量 | 端到端超时率 | 平均耗时 | p95 耗时 | p99 耗时 |
|---|---:|---:|---:|---:|---:|---:|
| 基线（0% 丢包 + 0 ms 延迟） | 90 ms | 410 ms | 0.00% | 90.0 ms | 90 ms | 90 ms |
| 单因素：仅 5% 单向丢包（0 ms 延迟，RTO=200 ms） | 90 ms | 410 ms | 0.76% | 123.3 ms | 290 ms | 490 ms |
| 单因素：仅 +100 ms/跳延迟（0% 丢包） | 390 ms | 110 ms | 0.00% | 390.0 ms | 390 ms | 390 ms |
| 复合：5% 单向丢包 + 100 ms/跳延迟（RTO=200 ms） | 390 ms | 110 ms | 14.26% | 423.3 ms | 590 ms | 790 ms |
| 复合：5% 双向丢包 + 100 ms/跳延迟（RTO=200 ms） | 390 ms | 110 ms | 26.49% | 456.7 ms | 590 ms | 990 ms |
| 复合：5% 单向丢包 + 100 ms/跳（适配 RTO=300 ms） | 390 ms | 110 ms | 14.26% | 440.0 ms | 690 ms | 990 ms |

单独注入 5% 单向丢包时，410 ms 裕量能容纳多达两次不同跳上的 200 ms RTO（`90 + 400 = 490 ms <= 500 ms`），因此超时率仅 0.76%；单独注入每跳 +100 ms 延迟时，基础耗时 390 ms 仍在 500 ms 内，超时率 0.00%。但 300 ms 附加延迟悄悄把剩余裕量压缩到只剩 110 ms，跌破单次 200 ms RTO 门槛——此时 3 跳中任意一跳丢 1 个包（`390 + 200 = 590 ms > 500 ms`），整条请求立即超时。端到端超时率于是从 0.76% 跃升至 $`1 - 0.95^3 = 14.26\%`$，放大 18.80 倍；若请求与响应双向均经历 5% 丢包，超时率进一步跃升至 $`1 - 0.95^6 = 26.49\%`$，p99 达 990 ms。

固定 5% 丢包扫描每跳注入延迟，可以看到在 +30 ms 至 +70 ms 区间单向超时率稳定在 1.4%（精确 1.40%），跨过 +70 ms 进入 +80 ms 后即触发 70 ms → 80 ms 相变悬崖：

| 每跳附加延迟 | 3 跳基础耗时 | 剩余裕量（距 500 ms） | 单向 5% 丢包超时率 | 双向 5% 丢包超时率 | 物理状态 |
|---:|---:|---:|---:|---:|---|
| +0 ms | 90 ms | 410 ms | 0.76% | 1.68% | 容忍 2 次独立 RTO |
| +30 ms | 180 ms | 320 ms | 1.40% | 4.44% | 容忍 1 次 RTO |
| +60 ms | 270 ms | 230 ms | 1.40% | 4.44% | 容忍 1 次 RTO |
| +70 ms | 300 ms | 200 ms | 1.40% | 4.44% | 恰触 200 ms RTO 临界线 |
| +80 ms | 330 ms | 170 ms | 14.26% | 26.49% | 悬崖跃迁：0 次 RTO 容忍 |
| +100 ms | 390 ms | 110 ms | 14.26% | 26.49% | 任一报文丢包即超时 |
| +120 ms | 450 ms | 50 ms | 14.26% | 26.49% | 极端脆弱区 |
| +140 ms | 510 ms | -10 ms | 100.00% | 100.00% | 零丢包也全量超时 |

![每跳延迟跨过 70 ms 裕量悬崖后，3 层 RPC 超时率跃升十倍](assets/17-chaos-engineering-game-days/fig-05.svg)

调用深度与无预算重试会进一步放大破坏。`calc/17.py` 显示，保持 110 ms 残余裕量，链路从 1 跳加深到 5 跳时，单向超时率从 5.00% 升至 22.62%，双向从 9.75% 升至 40.13%；若每层均配最多 2 次应用重试且无全局重试预算，单跳超时率升至 20% 时，到达最底层的流量放大倍数 $`(1 + q + q^2)^H`$ 在 3 层达 1.907×，在 5 层达 2.932×（重试预算与 deadline 透传见 [CTL-07｜过载与准入｜重试预算与截止时间传播：重试放大算术、客户端自适应限流与 deadline 透传](https://zyaochen.github.io/sre-control/07-retry-budget-deadline/)）。只跑单因素混沌实验会给人 0.00% 与 0.76% 的假安全感，复合注入才是测出裕量悬崖的必需手段。

---

## 第 3 章 · 自动化中止开关（Abort Condition）与控制面失灵逃生

第 1 章的预算上限成立的前提是自动中止开关在预设 $`T_{\text{abort}}`$ 内可靠生效。工程现场里，中止链路最易在告警评估耗时、缺失数据状态机以及清理残留三个位置失守。

### 3.1 中止链路端到端延迟拆解：为何「30 秒止损」常变成 150 秒

一次自动中止依次跨越四段串联耗时：$`T_{\text{abort}} = t_{\text{emit}} + t_{\text{eval}} + t_{\text{dispatch}} + t_{\text{converge}}`$。指标采集（$`t_{\text{emit}}`$）通常占 5–15 s；告警评估（$`t_{\text{eval}}`$）则是最大耗时来源——Prometheus 受 `evaluation_interval` 与 `for` 持续窗口约束[[22]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)，CloudWatch 标准指标按 60 s 周期聚合，常规 `2 out of 2`（120 s）或 `3 out of 3`（180 s）直接把评估段推高至 2–3 分钟（长窗口稀释效应见 [OBS-09｜时序与高基数｜时序查询算术与慢查询治理：rate/increase 窗口盲区、子查询扫描放大、Recording Rule 分层与规则评估延迟](https://zyaochen.github.io/sre-observability/09-promql-recording-burnrate/) 与 Google SRE Workbook[[6]](https://sre.google/workbook/alerting-on-slos/)）。控制面下发（$`t_{\text{dispatch}}`$）通常耗 2–10 s，其中 AWS FIS 在停止实验时会先完成当前动作尚未结束的 post-actions，且已停实验无法恢复[[8]](https://docs.aws.amazon.com/fis/latest/userguide/stop-experiment.html)。数据面收敛（$`t_{\text{converge}}`$）对 Envoy/`tc` 仅需 3–10 s，对实例重启或 BGP 边界路由重收敛则可达数十分钟[[23]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)。

以单次实验最坏消耗不超过 99.95% 月度预算 0.5%（6.48 s 等效停机）为红线，`calc/17.py` Model 3 反推出六套架构对应的最大安全流量占比 $`f_{\max} = 6.48 / T_{\text{abort}}`$：

| 中止监控与执行架构 | 采集 | 评估 | 下发 | 收敛 | 总耗时 $`T_{\text{abort}}`$ | 0.5% 红线最大流量 $`f_{\max}`$ | 5% 流量最坏耗预算 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 极速本地流式（Envoy/Mantis 级） | 5 s | 10 s | 2 s | 3 s | 20 s | 32.40% | 0.08% |
| 标准 Prometheus + Chaos Mesh | 15 s | 30 s | 5 s | 10 s | 60 s | 10.80% | 0.23% |
| CloudWatch 1m×2 点 + AWS FIS | 15 s | 120 s | 5 s | 10 s | 150 s | 4.32% | 0.58% |
| CloudWatch 1m×3 点 + AWS FIS | 15 s | 180 s | 5 s | 10 s | 210 s | 3.09% | 0.81% |
| 无自动中止（人工值班 10 min） | 60 s | 180 s | 300 s | 60 s | 600 s | 1.08% | 2.31% |
| 边界 BGP 切流回滚（32 min 级） | 20 s | 40 s | 60 s | 1,800 s | 1,920 s | 0.34% | 7.41% |

![纸面 30 秒中止常在采集、评估与收敛四段叠加下拖成 150 秒](assets/17-chaos-engineering-game-days/fig-06.svg)

使用默认 `1 min × 2 点`（150 s）或 `1 min × 3 点`（210 s）CloudWatch 告警驱动 AWS FIS 时，0.5% 红线下的安全流量上限仅为 3%–4%。若要在 10% 流量下保持 60 s 级止损，需切换至 CloudWatch 10 s 高精度指标、Prometheus 专用短窗口规则（如 `rate(http_requests_total{status=~"5.."}[30s])` 配 `for: 15s`）或 Mantis 级实时流比对[[3]](https://arxiv.org/abs/1905.04648)。

### 3.2 Stop Conditions 与 StatusCheck 的三类静默盲区

1. **指标断流掉进 `INSUFFICIENT_DATA`**：AWS FIS 仅在绑定告警进入 `ALARM` 状态时停止实验[[7]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)。若网络分区切断指标上报，默认 `missing` 策略会让告警停在 `INSUFFICIENT_DATA` 而不触发中止。CloudWatch 官方文档明确指出，对于持续上报的回滚告警，可将 `TreatMissingData` 设为 `breaching`，把数据断流视同越界立即止损[[12]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html)。
2. **监控自依赖**：若 Prometheus、Alertmanager 或 Chaos Controller 部署在被注入故障的同一可用区或 CNI 网段，实验引发的断网会同步失明中止通道（控制面自依赖详见 `PLT-05` 与 `PLT-08`）。中止观测平面需跨区物理隔离，并辅以区外黑盒合成拨测。
3. **中止器自身逻辑缺陷与负测试缺失**：Chaos Mesh `StatusCheck` 依据连续失败数对比 `failureThreshold`[[19]](https://chaos-mesh.org/docs/status-check-in-workflow/)，但社区开放缺陷 `#5306` 暴露出当 `recordsHistoryLimit < failureThreshold` 时，裁剪后的记录永远无法达到阈值，导致 `abortWithStatusCheck` 静默失效[[26]](https://github.com/chaos-mesh/chaos-mesh/issues/5306)。因此任何自动中止链路进生产前都需执行一次「中止开关负测试」——临时设定必然越界的假阈值（如延迟 > 1 ms），亲眼验证系统在设计秒数内真实叫停实验。

在单实验护栏之上，AWS FIS 为每账户每区域提供全局一键拉闸的 Safety Lever（默认 `disengaged`）；真实事故突发时切换为 `engaged` 即可立即停掉全部运行中实验并拒启新实验[[9]](https://docs.aws.amazon.com/fis/latest/userguide/safety-lever.html)（开关高可用见 [CTL-16｜变更控制｜功能开关与熔断开关：评估一致性、开关依赖、过期开关清理与开关系统自身故障](https://zyaochen.github.io/sre-control/16-feature-flags-kill-switch/)）：

```bash
aws fis update-safety-lever-state \
  --id "default" \
  --state '{"status": "engaged", "reason": "INC-2026-1214 production latency spike"}'
```

### 3.3 不可逆动作边界、带外硬超时（TTL）与残留规则清理防线

故障动作按可逆性分两类：可逆持续注入（`tc netem`、Envoy 中止、NACL 黑洞）可在中止后数秒撤回；不可逆瞬时破坏（停 EC2 实例、删 Pod、RDS 主备切换）一旦发出，Stop Condition 只能阻止工作流后续动作而无法把已停机实例瞬间复原[[8]](https://docs.aws.amazon.com/fis/latest/userguide/stop-experiment.html)，需靠事前标签白名单与目标数上限锁死影响面。

防备「控制面断联致底层规则永久残留」依靠三道防线：
- **带外硬超时（Dead-Man's Switch）**：手工或脚本级 `tc netem` 注入前，先用节点本地独立定时器（如 `systemd-run --on-active=120s`）预埋清理任务，即使控制面彻底失联也能按本地时钟自清。
- **慎用 Finalizer 强删**：Chaos Mesh 官方文档警示，`chaos-mesh.chaos-mesh.org/cleanFinalizer=forced` 注解仅强制剥离卡死的 CRD Finalizer，可能在目标对象上遗留未恢复的底层规则[[20]](https://chaos-mesh.org/docs/clean-up-chaos-experiments/)；强删后需随即巡检节点网络命名空间或滚动重建目标 Pod。
- **实验后零残留机械验收**：流水线末尾统一核查 `tc qdisc show`、`iptables-save`、`ipset list` 与 Envoy `config_dump`，并确认 SLI 在 3 分钟内回归基线。

---

## 第 4 章 · 演练真效度与反「剧场式演练」：从作秀到持续护栏

工具齐全却在大故障面前失灵，根因往往是演练滑向「剧场式演练（Chaos Theater）」——所有设计都在迎合「汇报全绿」，而非把隐藏弱点逼出水面。

### 4.1 识别四种典型的「剧场式演练」反模式

- **专挑无状态边缘服务**：反复杀挂着 CDN 的 20 副本无状态渲染 Pod，却以「太核心」为由永久豁免主从数据库切换、分布式锁与认证中心，让最脆弱的有状态链路零验证裸奔。
- **事前秘密扩容与手工预热**：季度单 AZ 撤离前悄悄把另两区副本翻倍、调大连接池并派人盯屏秒级手救，演练完再缩回原样；这种作弊演练无法检验真实凌晨故障时的常态静态稳定性[[13]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)（跨区容量预置见 `PLT-19`）。
- **永远选凌晨低谷并绕开核心依赖**：在峰值 10% 的低流量下做断网，既不触发连接池竞争与重试风暴，也撞不上云扩容 API 限流。
- **只留报告不转护栏**：演练发现了缺少超时、告警迟到与 Runbook 过期，复盘记下待办便归档关单，既不跟踪修复也不原样重跑，半年后同款缺陷在真实事故中爆发。

![高真效度演练用真实流量、盲测与护栏闭环取代剧场式作秀](assets/17-chaos-engineering-game-days/fig-07.svg)

### 4.2 Google DiRT 与 Wikimedia 双中心切换：高真效度工业标尺

两套公开长期运行的高真效度体系为平台团队提供了可参照标尺：

- **Google DiRT（Disaster Recovery Testing）**：Google SRE 书第 33 章记载，年度 DiRT 主动把生产系统推向极限并制造可控真实中断，目标明确指向三件事：验证系统反应符合预期、发现意外弱点、加固系统以防失控事故[[4]](https://sre.google/sre-book/lessons-learned/)。该章亦将灾备演练（Preparedness and Disaster Testing）与无指责复盘文化（Postmortem Culture）并列为高可靠行业共有的核心实践，强调通过系统性调查与纠正预防措施防止同类故障复发[[4]](https://sre.google/sre-book/lessons-learned/)。
- **Wikimedia 半年期活流量数据中心切换**：`Switch_Datacenter` 规范规定主备双中心（`eqiad` 与 `codfw`）每半年互换且不立刻切回[[24]](https://wikitech.wikimedia.org/wiki/Switch_Datacenter)。正式切换前 10 周公告，前 3 周对 `sre.switchdc.mediawiki` 与 `sre.discovery.datacenter` 执行 `--dry-run`、并对 `sre.switchdc.mediawiki` 执行 `--live-test` 扫描脚本回归；正式切换分 8 天推进（Day 1 流量与基础服务排空 → Day 2 短时只读窗口完成 MediaWiki 数据库主从锁写切换 → Day 3 部署服务与特殊任务 → Day 8 重新合池）[[24]](https://wikitech.wikimedia.org/wiki/Switch_Datacenter)。切过去要真实承接半年全球流量，彻底堵死了临时扩容作弊空间。
- **Netflix ChAP 持续微实验**：将延迟与故障注入嵌入 Spinnaker 流水线，以真实流量小切片常态化比对基线与实验组，把单次演练发现沉淀为持续回归检测[[3]](https://arxiv.org/abs/1905.04648)。

### 4.3 演练真效度 5 维审计卡与四象限推进矩阵

用 5 维审计卡为每次演练量化打分（每维 0–2 分，满分 10 分；低于 6 分判定为剧场式演练，不计入韧性达标）：

| 审计维度 | 0 分（剧场式） | 1 分（过渡态） | 2 分（高真效度） |
|---|---|---|---|
| 1. 流量真实性 | 仅测试环境或凌晨 <15% 低谷 | 白天非峰值流量（30%–60%） | 白天常规或高峰真实生产流量（带预算护栏） |
| 2. 容量诚实度 | 事前临时扩容或手工预热 | 局部冻结缩容但未额外加机 | 100% 按常态容量与自动弹性运行 |
| 3. 盲测与值班度 | 仅脚本作者自测，未通知值班 | 提前预告精确故障点与时刻 | 仅告时间窗不告故障点，当班 On-Call 实操 |
| 4. 护栏实证度 | 靠人工口头止损，无自动中止 | 配了自动中止但未做负测试 | 60 s 级自动中止经负测验真 + 带外 TTL/拉闸 |
| 5. 护栏转化率 | 仅留文字报告，无缺陷单 | 建单但修复后未重跑验证 | 缺陷 100% 关联合入 PR，原样重跑转绿入回归 |

推进路径按「业务关键度 × 爆炸半径与回滚复杂度」四象限展开：左上象限（核心强依赖 × 小半径切片）用 1%–5% Envoy 注入配 60 s 自动中止优先常态化；左下象限（边缘弱依赖 × 小半径）供业务团队自助演练清理与探针；右下象限（边缘弱依赖 × 大半径黑洞）专项验证优雅降级与静态稳定（详见 `PLT-18`）；右上象限（核心强依赖 × 单 AZ / 跨区切流）在前三象限缺陷清零且备妥 Safety Lever 后，按季度或半年执行预演与实战 GameDay（演练文化与组织机制见 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](https://zyaochen.github.io/sre-runbook/16-chaos-drills/)）。

![按业务关键度与爆炸半径分象限推进，先小切片再跨区盲演](assets/17-chaos-engineering-game-days/fig-08.svg)

---

## 第 5 章 · 典型故障与公开事故：演练失控、注入器残留与中止链路盲区

以下对照一起一手活流量演练事故、一组开源混沌工具缺陷审计、一组官方高真效度规范与一组机制推演，还原安全护栏的实战成败。

### 5.1 【公开事故】GitHub 互联网边缘机房活流量切流演练中断（2023 年 6 月）：HA 并行运行掩盖独立接管缺陷与 BGP 重收敛延迟

2023 年 7 月 12 日，GitHub 官方博客发布《GitHub Availability Report: June 2023》，披露 2023 年 6 月 29 日一次计划内活流量故障转移演练引发约 32 分钟区域中断的经过[[23]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)。

为消除网络架构历史单点，GitHub 于 2023 年 1 月建成第二座互联网边缘接入设施，此后一直与第一座边缘设施在高可用（HA）架构下共同活跃转发生产流量[[23]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)。6 月 29 日团队作为设施验收步骤执行活流量故障转移测试，验证主设施失效时副设施能否独立接管。自 17:39 UTC 起，测试暴露了副侧一处网络路径配置缺陷（network path configuration issue），使其无法正确承担主设施角色，导致北美部分地区（尤其是美国东海岸）与南美地区访问中断约 32 分钟[[23]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)。监控立即告警，团队在接警 2 分钟内（within two minutes of being alerted）回滚变更并恢复主设施在线，但随后流量重平衡与边界路由器重收敛耗去大量额外时间，最终历时约 32 分钟才恢复公网连通[[23]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)。

这起事故印证了两项机制判断：其一，第二设施并行跑了五个月真实流量，却未暴露独立承接主角色的路由配置缺陷，证明只有真实切流演练能验出隐性单点；其二，指令回滚耗时（2 分钟）远不等于数据面物理收敛耗时（32 分钟，按全量等效算达 99.95% 月度预算的 148.15%），凡触及 BGP/DNS 的大半径演练需以物理收敛上限而非 API 回滚耗时评估爆炸半径。

### 5.2 【公开事件·审计报告】Chaos Mesh NetworkChaos 清理残留死锁（#4827/#4829）与 StatusCheck 中止静默失效（#5306/#5307）

两起经 GitHub API 源码级核实的 `chaos-mesh/chaos-mesh` 真实缺陷，分别击中了「清理残留」与「自动中止」两道防线：

1. **NetworkChaos 目标容器进入 `CrashLoopBackOff` 致 `ipset`/`iptables`/`tc` 永久残留（Issue `#4827` / PR `#4829`，已于 2026-04-16 合入）**：
   2026 年 2 月社区在 Chaos Mesh v2.7.x（Kubernetes v1.32.9-eks）上报告：当 `NetworkChaos` 分区阻断 Pod 的 liveness probe 使应用容器进入 `CrashLoopBackOff` 后，实验结束清理阶段 `chaos-daemon` 调用 `GetPidFromContainerID` 获取应用容器 PID 失败（`"task not found"`），无法切入其 network namespace 刷除规则[[25]](https://github.com/chaos-mesh/chaos-mesh/pull/4829)。因 Pod 网络命名空间由持久存活的 pause/sandbox 容器持有，旧的 `iptables`、`ipset` 与 `tc` 规则永久滞留，把 Pod 锁死在无限重启循环里，即便删掉 CRD 也无法自愈。贡献者 `kklysenko` 提交的 PR `#4829`（2026-02-11 提交，2026-04-16 正式合入 `merged: true`）通过新增 `GetSandboxPidFromPodUID` 回退查询 pause 容器 PID 修复了该死锁[[25]](https://github.com/chaos-mesh/chaos-mesh/pull/4829)。
2. **StatusCheck 记录上限低于阈值致自动中止静默失效（Issue `#5306` / PR `#5307`，截至 2026 年 12 月仍处于 `open` 状态，尚未合入）**：
   2026 年 12 月 6 日披露的缺陷显示，当 `StatusCheck` 的 `recordsHistoryLimit` 小于 `failureThreshold`（或 Synchronous 模式的 `successThreshold`）时，`controllers/statuscheck/worker.go` 自行计数达标后停机，但 `controllers/statuscheck/conditions.go` 却基于已被裁剪至 `recordsHistoryLimit` 长度的 `status.records` 计算连续失败数，`isThresholdExceed` 恒为 `false`[[26]](https://github.com/chaos-mesh/chaos-mesh/issues/5306)。未设 `duration` 时节点永久挂起，设了 `duration` 则按 `DurationExceed` 而非 `FailureThresholdExceed` 结束，导致依赖 `abortWithStatusCheck` 的工作流完全跳过自动中止。截至 2026 年 12 月核对，Issue `#5306` 与修复 PR `#5307` 仍为 `open` 未合入状态[[26]](https://github.com/chaos-mesh/chaos-mesh/issues/5306)。

### 5.3 【厂商公告】Wikimedia Foundation 半年期活流量切换与 Google DiRT 演练纪律

Wikimedia 公开的 `Switch_Datacenter` 手册将双中心（`eqiad`/`codfw`）每半年一次的活流量切换固定为制度化交付：提前 10 周通知、提前 3 周用 `--dry-run` 与 Live Test 扫描剧本漂移、正式切换按 Day 1 流量排空 → Day 2 短时只读锁主切换 → Day 3 部署机迁移 → Day 8 合池推进，且切过去真实运行半年不回切，从机制上根除了事前临时扩容作弊[[24]](https://wikitech.wikimedia.org/wiki/Switch_Datacenter)。Google SRE Book 第 33 章记录的年度 DiRT 演练与无指责复盘文化，则将「主动制造可控生产中断以验证系统响应、暴露未知弱点并加固系统」确立为常态化工程纪律[[4]](https://sre.google/sre-book/lessons-learned/)。

### 5.4 【示意】3 层串行 RPC 复合注入叠加监控自依赖导致的自动中止失灵推演

以下为按机制构造的示意场景，数字为算例。

设某交易平台核心下单链路为 3 层串行微服务 $`A \to B \to C \to D`$（单跳基线 30 ms，总基线 90 ms，端到端超时 500 ms，99.95% 月度错误预算 21.6 min = 1,296 s）。团队此前单独测过 5% 单向丢包（超时率 0.76%）与每跳 +100 ms 延迟（超时率 0.00%），便乐观跳过 1% 切片，直接对 10% 白天生产流量施加「5% 丢包 + 每跳 100 ms 延迟」复合注入，并绑定默认配置的 CloudWatch 告警（1 min × 3 点，缺失数据保持默认 `missing`）。

![复合故障触发监控自依赖，令自动中止失灵并放大超时中断](assets/17-chaos-engineering-game-days/fig-09.svg)

注入启动后四重故障链式爆发：每跳 +100 ms 延迟将剩余裕量压缩至 110 ms（低于 200 ms TCP RTO），叠加 5% 丢包令端到端超时率立即跃升至 14.26%（双向受扰接口达 26.49%）；三层无预算重试把底层流量瞬间放大至 1.907×，拖慢同节点非实验请求；目标节点上的指标上报代理复用受损网卡断流，CloudWatch 告警因默认 `missing` 策略掉进 `INSUFFICIENT_DATA`，中止开关静默失灵；因未埋本地硬超时 TTL，直到区外拨测告警唤醒值班，历时 600 s 人工拉闸清理才恢复，原本最坏仅耗 0.46% 预算（6.00 s）的实验被拖成 4.63%（波及全节点时逼近 46.30%）的严重消耗。按本篇护栏重构后，实验前经 `calc/17.py` 识破 70 ms → 80 ms 悬崖、将初始切片锁在 1%（60 s 止损最坏 0.05%）、监控跨区隔离并设 `TreatMissingData=breaching` 且事前负测、本机预埋 120 s TTL，每一环都能将失控提前截断。

---

## 第 6 章 · Runbook：混沌实验准入、注入清理、中止验证与真效度审计

实验评审、上线演练与值班应急处置按以下 12 项逐条执行，预算、超时与样本量算术统一运行 `python3 calc/17.py` 复算。

- [ ] **演练前复算错误预算上限与当前剩余配额**：运行 `python3 calc/17.py` 核对目标 SLO、实验流量占比 $`f`$ 与实测端到端中止耗时 $`T_{\text{abort}}`$ 的最坏预算消耗。阈值：单次常规实验最坏消耗超过月度预算 0.5%（99.95% SLO 下为 6.48 s 等效停机），或服务剩余错误预算低于 20% 时，驳回准入并缩小切片或压低中止窗口。
- [ ] **验算稳态假说最小样本量与观测时长**：按服务真实 QPS、基线错误率 $`p_0`$ 与目标检出增量 $`\Delta`$ 运行 `python3 calc/17.py` 核算每组样本量 $`n`$ 与观测时长 $`T_{\text{obs}}`$。阈值：计划时长短于 80% 功效对应的 $`T_{\text{obs}}`$ 时，调高受控切片、延长观测窗或接入隔离合成流量，不把统计假阴性记作通过。
- [ ] **复合网络注入前过调用链裕量悬崖检查**：盘点链路串行跳数 $`H`$、单跳基线延迟、端到端 deadline 与重试配置，运行 `python3 calc/17.py` 校验剩余裕量 $`T_{\text{deadline}} - H(t_0 + \Delta d)`$ 是否低于 Linux `TCP_RTO_MIN`（200 ms）。阈值：裕量低于 200 ms 时，初始切片收紧至 1% 以内，并前置确认各层启用 Retry Budget 与 deadline 透传。
- [ ] **审计故障注入选择器与最小权限边界**：执行 `kubectl get networkchaos,podchaos -A -o yaml` 或 `aws fis get-experiment-template --id <TEMPLATE_ID>` 核验目标范围。阈值：未显式排除 `kube-system`、观测命名空间与控制面节点，或云模板未绑定专用标签（如 `AzImpairmentPower`）与数量上限的，驳回整改。
- [ ] **核验 Envoy 故障注入头部控制与并发上限**：检查 Envoy `envoy.filters.http.fault` 配置与 `curl -s http://127.0.0.1:9901/stats | grep fault`。阈值：启用 `header_delay`/`header_abort` 的入口网关未配 `max_active_faults` 或未在边缘剥离不可信 `x-envoy-fault-*` 头部时，定为 P1 安全缺陷立即封堵。
- [ ] **核查自动中止的缺失数据策略、窗口延迟与配置自洽**：执行 `aws cloudwatch describe-alarms --alarm-names <STOP_ALARM> --query 'MetricAlarms[*].[AlarmName,Period,EvaluationPeriods,DatapointsToAlarm,TreatMissingData]'`。阈值：持续上报指标的 `TreatMissingData` 不为 `breaching` 或 `Period × DatapointsToAlarm` 超出设计 $`T_{\text{abort}}`$ 时，改为 10 s 高精度指标与 `breaching`；Chaos Mesh `StatusCheck` 同步核验 `recordsHistoryLimit >= max(failureThreshold, successThreshold)`（规避 `#5306`）。
- [ ] **执行「中止开关负测试」验真**：正式进生产前，将 Stop Condition / StatusCheck 临时调至必然触发的假阈值（如延迟 > 1 ms）跑一次短时预演，实测触发至完全撤回秒数。阈值：未自动停止、耗时超设计 $`T_{\text{abort}}`$ 的 1.5 倍或撤回后有残留的，暂停正式演练并排查告警链路。
- [ ] **预埋带外硬超时（TTL）与全局拉闸权限**：底层 `tc netem` 注入前先注册本地独立定时恢复（如 `systemd-run --on-active=120s nsenter -t <TARGET_PID> -n tc qdisc del dev <IF> root`）；AWS FIS 演练前确认值班账号具备 `aws fis update-safety-lever-state` 权限并备好可直接粘贴的拉闸命令。
- [ ] **核验中止观测平面与注入故障域物理隔离**：检查 Prometheus/Alertmanager、指标上报代理与 Chaos Controller 的所在 AZ、节点组与网段。阈值：中止依赖组件落入实验爆炸半径内时，迁至独立管理集群或增配区外黑盒合成探针。
- [ ] **实验后强制执行三层「零残留」机械验收**：批量核查目标节点与 Pod 的 `tc -s qdisc show`、`iptables-save | grep -i chaos`、`ipset list -n`、`kubectl get networkchaos -A` 及 `aws fis get-experiment --id <EXP_ID> --query 'experiment.state'`。阈值：发现遗留 `netem`/`chaos` 规则或卡在 `Deleting` 态的 Finalizer，不可仅靠 `chaos-mesh.chaos-mesh.org/cleanFinalizer=forced` 强删了事，立即进入目标 pause/sandbox 命名空间清规则或重建受影响 Pod，并确认 Chaos Mesh 已升级至含 PR `#4829` 的版本。
- [ ] **值班应急：疑似演练失控的 30 秒止损三步法**：真实生产告警触发时无条件执行「真实事故优先」——① AWS 拉闸 `aws fis update-safety-lever-state --id "default" --state '{"status":"engaged","reason":"emergency"}'`（K8s 删全部活跃 Chaos CRD 并暂停 Workflow）；② 核查内核规则清零与 Envoy 故障路由下线；③ 涉及 BGP/DNS 切流立即回滚并持续盯紧路由收敛曲线至 SLI 连续 5 分钟恢复稳态。
- [ ] **演练后 5 维真效度打分与护栏转化闭环**：复盘按第 4.3 节 5 维审计卡逐项打分。阈值：总分低于 6 分判为低效度演练并限期整改；所有暴露出的超时、重试、依赖或监控缺陷在 14 天内关联修复 PR，并以原参数重跑同一实验全程稳态绿灯后关单纳入定期回归。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇成本与可靠性权衡：[PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
- 下一篇隐蔽依赖与静态稳定：[PLT-18｜混沌与冷启动｜隐蔽依赖发现与控制面隔离：静态稳定性、强弱依赖降级与隐性单点审计](./18-dependency-mapping-hidden-couplings.md)
- 生产流量隔离与真实拐点探测：[PLT-14｜容量与经济性｜全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md)
- 控制面失灵时的破窗旁路：[PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md)
- 整区级撤离与跨区容量预置：[PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)
- 从零拉起的无环冷启动演练：[PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md)

兄弟书目交叉对照：

- 混沌演练文化与错误预算基础：[SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](https://zyaochen.github.io/sre-runbook/16-chaos-drills/) 与 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](https://zyaochen.github.io/sre-runbook/02-slo-math/)
- 重试放大、统计序贯检验与熔断开关：[CTL-07｜过载与准入｜重试预算与截止时间传播：重试放大算术、客户端自适应限流与 deadline 透传](https://zyaochen.github.io/sre-control/07-retry-budget-deadline/)、[CTL-15｜变更控制｜金丝雀的统计判定：样本量与功效、SPRT 与 mSPRT 序贯检验、多重比较与偷看问题](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/) 与 [CTL-16｜变更控制｜功能开关与熔断开关：评估一致性、开关依赖、过期开关清理与开关系统自身故障](https://zyaochen.github.io/sre-control/16-feature-flags-kill-switch/)
- 告警评估窗口盲区与服务网格代理：[OBS-09｜时序与高基数｜时序查询算术与慢查询治理：rate/increase 窗口盲区、子查询扫描放大、Recording Rule 分层与规则评估延迟](https://zyaochen.github.io/sre-observability/09-promql-recording-burnrate/) 与 [NET-16｜云原生｜南北网关与东西网格：Gateway API、Envoy、Sidecar 与 Ambient Mesh](https://zyaochen.github.io/sre-network/16-gateway-service-mesh/)

---

## 参考文献

[1] Principles of Chaos Community. Principles of Chaos Engineering (2019) [https://principlesofchaos.org/](https://principlesofchaos.org/)

[2] Ali Basiri, Niosha Behnam, Ruud de Rooij, Lorin Hochstein, Luke Kosewski, Justin Reynolds, Casey Rosenthal. Chaos Engineering (IEEE Software 2016 / arXiv:1702.05843) [https://arxiv.org/abs/1702.05843](https://arxiv.org/abs/1702.05843)

[3] Ali Basiri, Lorin Hochstein, Nora Jones, Haley Tucker. Automating Chaos Experiments in Production (IEEE/ACM ICSE-SEIP 2019 / arXiv:1905.04648) [https://arxiv.org/abs/1905.04648](https://arxiv.org/abs/1905.04648)

[4] Jennifer Petoff (Google). Site Reliability Engineering — Chapter 33: Lessons Learned from Other Industries (DiRT) (2016) [https://sre.google/sre-book/lessons-learned/](https://sre.google/sre-book/lessons-learned/)

[5] Chris Jones, John Wilkes, Niall Murphy, Cody Smith (Google). Site Reliability Engineering — Chapter 4: Service Level Objectives (2016) [https://sre.google/sre-book/service-level-objectives/](https://sre.google/sre-book/service-level-objectives/)

[6] Steven Thurgood, Jess Frame, Anthony Lenton, Carmela Quinito, Anton Tolchanov, Nejc Trdin (Google). The Site Reliability Workbook — Chapter 5: Alerting on SLOs (2018) [https://sre.google/workbook/alerting-on-slos/](https://sre.google/workbook/alerting-on-slos/)

[7] Amazon Web Services. AWS Fault Injection Service User Guide: Stop conditions for AWS FIS (2026) [https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)

[8] Amazon Web Services. AWS Fault Injection Service User Guide: Stop an experiment (2026) [https://docs.aws.amazon.com/fis/latest/userguide/stop-experiment.html](https://docs.aws.amazon.com/fis/latest/userguide/stop-experiment.html)

[9] Amazon Web Services. AWS Fault Injection Service User Guide: Safety Levers for AWS FIS (2026) [https://docs.aws.amazon.com/fis/latest/userguide/safety-lever.html](https://docs.aws.amazon.com/fis/latest/userguide/safety-lever.html)

[10] Amazon Web Services. AWS Fault Injection Service User Guide: AZ Availability — Power Interruption Scenario (2026) [https://docs.aws.amazon.com/fis/latest/userguide/az-availability-scenario.html](https://docs.aws.amazon.com/fis/latest/userguide/az-availability-scenario.html)

[11] Amazon Web Services. AWS Fault Injection Service User Guide: Quotas and limitations for AWS FIS (2026) [https://docs.aws.amazon.com/fis/latest/userguide/fis-quotas.html](https://docs.aws.amazon.com/fis/latest/userguide/fis-quotas.html)

[12] Amazon Web Services. Amazon CloudWatch User Guide: Configuring how CloudWatch alarms treat missing data (2026) [https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html)

[13] Mike Furr (AWS Builders' Library). Static stability using Availability Zones (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[14] Envoy Proxy Authors. Envoy Documentation: HTTP Fault Injection Filter (2026) [https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)

[15] Envoy Proxy Authors. Envoy v3 API Reference: Fault Injection Proto (2026) [https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/filters/http/fault/v3/fault.proto](https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/filters/http/fault/v3/fault.proto)

[16] Linux man-pages Project. tc-netem(8) — Network Emulator Manual Page (2026) [https://man7.org/linux/man-pages/man8/tc-netem.8.html](https://man7.org/linux/man-pages/man8/tc-netem.8.html)

[17] Vern Paxson, Mark Allman, Jerry Chu, Matt Sargent (IETF). RFC 6298: Computing TCP's Retransmission Timer (2011) [https://datatracker.ietf.org/doc/html/rfc6298](https://datatracker.ietf.org/doc/html/rfc6298)

[18] Chaos Mesh Authors (CNCF). Simulate Network Faults on Kubernetes (2026) [https://chaos-mesh.org/docs/simulate-network-chaos-on-kubernetes/](https://chaos-mesh.org/docs/simulate-network-chaos-on-kubernetes/)

[19] Chaos Mesh Authors (CNCF). Status Check in Workflow (2026) [https://chaos-mesh.org/docs/status-check-in-workflow/](https://chaos-mesh.org/docs/status-check-in-workflow/)

[20] Chaos Mesh Authors (CNCF). Clean up Chaos Experiments (2026) [https://chaos-mesh.org/docs/clean-up-chaos-experiments/](https://chaos-mesh.org/docs/clean-up-chaos-experiments/)

[21] LitmusChaos Authors (CNCF). Litmus Documentation: Resilience Probes (2026) [https://docs.litmuschaos.io/docs/concepts/probes](https://docs.litmuschaos.io/docs/concepts/probes)

[22] Prometheus Authors (CNCF). Alerting rules Documentation (2026) [https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)

[23] Jakub Oleksy (GitHub). GitHub Availability Report: June 2023 (2023) [https://github.blog/news-insights/company-news/github-availability-report-june-2023/](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)

[24] Wikimedia Foundation SRE. Wikitech: Switch Datacenter (2026) [https://wikitech.wikimedia.org/wiki/Switch_Datacenter](https://wikitech.wikimedia.org/wiki/Switch_Datacenter)

[25] Chaos Mesh Contributors (kklysenko). PR #4829: fix(chaosdaemon): use sandbox container for NetworkChaos recovery as fallback (merged 2026-04-16) [https://github.com/chaos-mesh/chaos-mesh/pull/4829](https://github.com/chaos-mesh/chaos-mesh/pull/4829)

[26] Chaos Mesh Contributors. Issue #5306: StatusCheck never completes when recordsHistoryLimit is lower than the threshold (open, 2026-12-06) [https://github.com/chaos-mesh/chaos-mesh/issues/5306](https://github.com/chaos-mesh/chaos-mesh/issues/5306)

---

上一篇：[PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md) · [目录](./README.md) · 下一篇：[PLT-18｜混沌与冷启动｜隐蔽依赖发现与控制面隔离：静态稳定性、强弱依赖降级与隐性单点审计](./18-dependency-mapping-hidden-couplings.md)
