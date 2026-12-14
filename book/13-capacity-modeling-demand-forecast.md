# PLT-13｜容量与经济性｜容量建模与需求预测：业务指标映射、季节性高峰、提前期安全库存与瓶颈木桶

> **一句话**：容量规划不能用「去年峰值乘 1.5」粗略估算——业务指标到硬件资源存在非线性映射与负扩展拐点，真实可落地的目标容量由基线需求、复合增长、季节高峰、提前期安全库存、扩缩缓冲与多可用区静态冗余共同决定，且全链路吞吐由扇出放大后最先触顶的隐蔽硬配额锁死。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何给集群多加一倍节点，有效吞吐反而跨过拐点倒退，甚至把全舰队拖入线程耗尽？
> - 为何日常峰值仅 20,000 req/s，按 3 个月硬件采购提前期与 3 AZ 单区容错拆解，目标容量却高达 82,302 req/s（330 实例）？
> - 为何从 3 AZ 扩至 4 AZ 能把 N+1 静态冗余税从 50.00% 压至 33.33%，小规模业务扩至 5 AZ 却让月总账单反增 800 USD/month？
> - 为何大促前前端应用已扩至 4.50× 承载力，流量刚到 1.53× 就因 NAT 网关端口耗尽或 RDS 连接封顶而全站卡死？
>
> 使用方式：第 1 章建立资源向量映射、USL 负扩展与排队论拐点模型；第 2 章拆解五项容量公式、季节分解、提前期安全库存与冷启动缓冲；第 3 章量化 2–6 AZ 静态冗余与成本拐点；第 4 章推导 1:3:5 调用链扇出与隐蔽硬配额木桶；第 5 章对照三起一手公开事件与示意推演；大促备战与值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **横向扩容存在负扩展拐点**：按 Neil Gunther 通用扩展定律（USL）[[19]](https://arxiv.org/abs/0808.1431)，当串行竞争系数 $`\sigma = 0.02`$、节点间一致性惩罚 $`\kappa = 0.0005`$ 时，集群在 44 节点（理论拐点 $`N^* = 44.27`$）达到 15.68× 峰值吞吐；扩至 100 节点反跌至 12.61×（单节点效率仅 12.6%）。2020 年 11 月 Amazon Kinesis 前端小规模扩容即因节点间全互联线程耗尽引发逾 17 小时中断（05:15–22:23 PST）[[24]](https://aws.amazon.com/message/11201/)。
- **交付提前期同时放大增长项与安全库存**：在基线 20,000 req/s、月增 6%、大促 1.80×、单月误差 $`\sigma_m = 1{,}200\text{ req/s}`$、99% 服务水平（$`z = 2.326`$）、15% 缓冲与 3 AZ N+1 条件下，提前期由 0.25 月（约 1 周）拉长至 6.0 月，安全库存从 1,395.6 增至 6,837.0 req/s，3-AZ 目标容量从 65.42k（264 实例）升至 99.88k req/s（402 实例），增幅达 52.7%。缩短提前期 $`L`$ 的成本杠杆远大于单纯微调预测参数。
- **多可用区静态稳定的经济拐点受固定底座摊薄支配**：按静态稳定原则预置容错算力[[7]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/design-your-workload-to-withstand-component-failures.html)，N+1 额外冗余从 3 AZ 的 50.00%（单区常态 66.67%）降至 4 AZ 的 33.33% 与 5 AZ 的 25.00%。计入每 AZ 1,800 USD/month 固定底座（示意）后，基线算力 12,000 USD/month 的小规模业务由 4 AZ 扩至 5 AZ 月增 800 USD/month，而 60,000 USD/month 的中规模业务由 3 AZ 升至 4 AZ 可净省 8,200 USD/month。
- **全链路容量被扇出后的最窄隐蔽配额锁死**：在 1:3:5 三级调用链（累计扇出 1× / 3× / 15×）应对 3.00×（30,000 req/s）大促时，即便前端扩至 90 副本（4.50×），单 EIP AWS NAT 网关 55,000 并发连接上限[[14]](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html)会在 1.53×（15,278 req/s）处率先触顶，32 GiB RDS PostgreSQL 默认 3,599 可用连接上限[[16]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html)会在 1.79×（17,900 req/s）处打满，超时后 2 次重试更将底层扇出由 15× 放大至 45×。
- **被动扩缩在突发与网络阻塞期可能反向拆台**：开场爬坡 1,500 req/s/min 下，240 s（4.00 min）冷态扩容要求至少 30.0% 静态缓冲（+6,000 req/s），预热池压至 75 s（1.25 min）才可降至 9.4%。若缩容路径受裸 CPU 信号驱动而缺乏保护，下游丢包令线程阻塞反而拉低 CPU 触发误缩容——Slack 2021 年 1 月 4 日假期回归高峰中断（其 Web 层虽同时监控 CPU 与 Apache 线程，仍因低 CPU 信号先触发误缩容）即为典型实证[[23]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

本篇是全书「容量与经济性」维度的起点。平台工程在前三阶段解决声明式底座边界、交付自依赖与多集群隔离之后，随之面对的核心命题是在物理资源约束与云账单压力之间建立可复算的容量模型。后续的生产全链路压测（`PLT-14`）、云配额枯竭治理（`PLT-15`）与 FinOps 单位成本优化（`PLT-16`），均以此处的映射矩阵、安全库存公式与木桶模型为底座。

![容量规划分五层闭环，任一硬配额都是全链路木桶](assets/13-capacity-modeling-demand-forecast/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 业务指标到资源为何非线性？加节点为何变慢？ | 资源向量矩阵、USL 负扩展、M/G/1 拐点与 USE 方法 | `calc/13.py`、USE 清单 |
| 第 2 章 | 面对增长、大促与采购周期，目标容量如何算出？ | 五项容量公式、Prophet 分解、$`z \sigma \sqrt{L}`$、冷启动缓冲 | `calc/13.py`、PromQL、Prophet |
| 第 3 章 | 3 AZ、4 AZ、5 AZ 的静态冗余税与成本拐点在哪？ | N+1 / N+2 算术、固定底座摊薄、有状态非对称冗余 | AWS Static Stability、`calc/13.py` |
| 第 4 章 | 扩足前端为何大促照样卡死？隐蔽配额如何挖出？ | 1:3:5 扇出放大、RDS/NAT/ALB 配额、重试放大、Auxon | `aws` CLI、NALSD |
| 第 5 章 | 冷缓存、全互联扩容与 50 倍误差在现场如何演化？ | TGW 瓶颈与误缩容、$`O(N^2)`$ 线程耗尽、50× 动态重构 | 一手公开事件与算例对照 |
| 第 6 章 | 大促前与季度评审如何按阈值逐项排查容量？ | 12 项覆盖预测、USE 拐点、安全库存与硬配额的 Runbook | `calc/13.py`、PromQL、`aws`、`kubectl` |

---

## 第 1 章 · 从业务指标到硬件资源：为何「去年峰值 × 1.5」在非线性系统里必败

给去年峰值机器数乘以 1.5 当作今年预算，暗含三条在分布式系统里经常失效的线性假设：单位请求消耗的硬件资源恒定、节点数翻倍则吞吐翻倍、单节点利用率逼近 100% 前延迟维持平稳。本章逐一拆解这三条假设的失效机理，建立单节点与集群有效容量的定量标定方法。

### 1.1 业务指标到资源向量的多维映射与混合负载漂移

业务侧提出的往往是业务指标（DAU、订单峰值、大促并发、开售点击率），平台侧交付的则是多维硬件与配额向量（接入层 vCPU、缓存内存、数据库 IOPS、存储与网络带宽、连接槽位）。Google SRE Book《Handling Overload》指出，单用全局 QPS 衡量容量容易失真，因为不同请求（如不同客户端或时段）对资源的消耗可能相差悬殊且会随软件版本漂移[[3]](https://sre.google/sre-book/handling-overload/)。

更贴近生产的做法是建立资源消耗矩阵 $`\mathbf{A}`$。设系统包含 $`m`$ 类核心请求，峰值到达率组成业务需求向量 $`\mathbf{b} = [b_1, \dots, b_m]^T`$；底层包含 $`r`$ 维资源，第 $`j`$ 类请求对第 $`i`$ 维资源的边际消耗为 $`a_{ij}`$，常驻基线开销（内核、Sidecar、监控代理、连接池保活）为 $`\mathbf{u}_{\text{fixed}}`$，则净资源需求向量为：

$$\mathbf{u} = \mathbf{A} \cdot \mathbf{b} + \mathbf{u}_{\text{fixed}}$$

Google《Site Reliability Workbook》中的 Non-Abstract Large System Design（NALSD）要求从架构草图起就逐维算出具体吞吐与 I/O——例如原文核算 ClickMap 与 QueryMap 在 $`1.02 \times 10^6\text{ queries/sec}`$、每条 2 KB 下直接对应 2.04 GB/sec（约 16 Gbps）网络带宽，提前暴露网络瓶颈[[6]](https://sre.google/workbook/non-abstract-design/)。

大促与极端活动期间，混合负载漂移（Workload Mix Shift）还会令系数矩阵 $`\mathbf{A}`$ 自身跳变：

- **读/写比例反转**：日常商品浏览与下单比例可达 50:1，95% 流量停在 CDN 与缓存；限时抢购开场 10 秒内浏览/下单比缩至 5:1，写事务占比扩大 10 倍，主库行锁、WAL 刷盘与复制延迟超线性抬升，入口 QPS 仅翻倍时数据库写 IOPS 可能扩大 20 倍。
- **冷缓存放大效应**：长假复工、全站重启或跨区切换后客户端与热点缓存变冷。若缓存命中率由 90% 滑落至 70%，穿透至数据库的流量占比由 10% 升至 30%，入口总流量不变，后端数据库真实压力已增至 3 倍。
- **载荷体积与依赖深度漂移**：大促聚合页挂载更多 SKU、优惠券核销与风控字段，单次请求序列化体积翻倍会同步拉高应用层 CPU、GC 停顿与网关出口带宽。

因此，容量建模需分别针对常态高峰、大促写高峰与冷缓存恢复三类工况回归系数矩阵 $`\mathbf{A}`$，对每一维资源独立求解并取全维包络。

### 1.2 Gunther 通用扩展定律（USL）：竞争与一致性惩罚如何制造负扩展

测准单节点吞吐后，将单节点容量乘以节点数 $`N`$ 仍会高估集群真实容量。Amdahl 定律指出串行比例 $`\sigma`$ 使最大加速比止步于 $`1/\sigma`$，但仍假设吞吐随 $`N`$ 单调不减。现实中，带分布式锁的数据库、全互联心跳舰队或共享缓存同步集群越过某一规模后，继续加节点会使总吞吐绝对下降。

Neil J. Gunther 提出的通用扩展定律（USL）以有理函数刻画这一负扩展特性[[19]](https://arxiv.org/abs/0808.1431)：

$$C(N) = \frac{N}{1 + \sigma (N - 1) + \kappa N (N - 1)}$$

其中 $`\sigma \in [0, 1)`$ 为竞争系数（Contention），描述共享队列与串行临界区引发的排队延迟（$`\kappa = 0`$ 时退化为 Amdahl 定律）；$`\kappa \ge 0`$ 为一致性惩罚系数（Coherency），描述节点间状态同步、缓存失效广播与全互联通信产生的 $`O(N^2)`$ 两两开销。令 $`dC/dN = 0`$，即得有效吞吐达峰的理论拐点：

$$N^* = \sqrt{\frac{1 - \sigma}{\kappa}}$$

运行 `python3 calc/13.py` 构造示意算例：设某有状态集群存在 2% 串行竞争（$`\sigma = 0.02`$）与万分之五的一致性同步开销（$`\kappa = 0.0005`$），解析拐点为 $`N^* = \sqrt{0.98 / 0.0005} = 44.27`$ 节点。下表对比 1 至 100 节点下三种模型的相对有效吞吐：

| 集群节点数 $`N`$ | 理想线性 $`C_{\text{lin}}(N)`$ | Amdahl 模型 $`(\kappa = 0)`$ | USL 模型 $`(\kappa = 0.0005)`$ | USL 单节点效率 $`C(N)/N`$ |
|---:|---:|---:|---:|---:|
| 1 | 1.00× | 1.00× | 1.00× | 100.0% |
| 4 | 4.00× | 3.77× | 3.75× | 93.8% |
| 8 | 8.00× | 7.02× | 6.85× | 85.6% |
| 16 | 16.00× | 12.31× | 11.27× | 70.4% |
| 32 | 32.00× | 19.75× | 15.12× | 47.3% |
| 44（拐点 $`N^*`$） | 44.00× | 23.66× | 15.68× | 35.6% |
| 64 | 64.00× | 28.32× | 14.97× | 23.4% |
| 80 | 80.00× | 31.01× | 13.94× | 17.4% |
| 100 | 100.00× | 33.56× | 12.61× | 12.6% |

![USL 一致性惩罚让集群在 44 节点达峰后反向跌至 12.61×](assets/13-capacity-modeling-demand-forecast/fig-02.svg)

数字揭示了两处反直觉现象：在 1–8 节点的小规模压测期，USL（6.85×）与 Amdahl（7.02×）差异甚微，单节点效率高达 85.6%，极易误判为近似线性；可一旦越过 44 节点（15.68× 峰值），继续扩容到 100 节点虽使硬件开销翻倍有余，有效吞吐反倒跌回 12.61×（低于 32 节点），87.4% 算力耗散在跨节点协调中。

规避 USL 负扩展的工程手段是限制单个同步域规模：Google SRE Book《Load Balancing in the Datacenter》通过确定性 Subsetting 把每个客户端连接的后端池约束在固定子集内[[2]](https://sre.google/sre-book/load-balancing-datacenter/)；AWS Well-Architected `REL10-BP03` 则以隔舱和单元化（Cellularization）限制单 Cell 最大规模，靠水平复制独立 Cell 扩容[[10]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_fault_isolation_use_bulkhead.html)。第 5.2 节 Amazon Kinesis 2020 年中断便是单舰队 $`O(N^2)`$ 互联越界的直接后果[[24]](https://aws.amazon.com/message/11201/)。

### 1.3 排队论利用率拐点与 USE 方法的容量标定

单实例理论满载吞吐与满足 P99 SLO 的安全有效容量之间，横亘着排队论的非线性拐点。设单资源服务时间均值 $`E[S]`$、利用率 $`\rho \in [0, 1)`$、服务时间变异系数 $`c_s`$，由 M/G/1 的 Pollaczek–Khinchine 公式得平均响应时间相对纯服务时间的放大倍数：

$$\frac{E[T]}{E[S]} = 1 + \frac{\rho}{1 - \rho} \cdot \frac{1 + c_s^2}{2}$$

由 `python3 calc/13.py` 算得不同变异系数下的响应放大曲线：

| 资源利用率 $`\rho`$ | M/D/1（$`c_s = 0`$） | M/M/1（$`c_s = 1`$） | 重尾负载（$`c_s = 2`$） |
|---:|---:|---:|---:|
| 0.30 | 1.21× | 1.43× | 2.07× |
| 0.50 | 1.50× | 2.00× | 3.50× |
| 0.60 | 1.75× | 2.50× | 4.75× |
| 0.70 | 2.17× | 3.33× | 6.83× |
| 0.80 | 3.00× | 5.00× | 11.00× |
| 0.85 | 3.83× | 6.67× | 15.17× |
| 0.90 | 5.50× | 10.00× | 23.50× |
| 0.95 | 10.50× | 20.00× | 48.50× |

对含慢查询或 GC 抖动的在线服务（$`c_s \approx 1 \text{–} 2`$），利用率由 0.50 推至 0.85 时平均响应倍数由 3.50× 跃升至 15.17×，进入 0.95 则达 48.50×。AWS Builders' Library《Using load shedding to avoid overload》指出，极端过载时大量请求积压在 TCP 接收缓冲区中，待服务端读出时客户端早已超时，算力全部消耗在无效重试上[[8]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。

标定单实例安全有效容量 $`C_{\text{unit}}`$ 需采用 Brendan Gregg 的 USE 方法（Utilization, Saturation, Errors）——对每一项资源检查利用率、饱和度与错误数[[18]](https://www.brendangregg.com/usemethod.html)：

- **Utilization（利用率）**：资源处于繁忙状态的时间或空间占比。时延敏感型无状态服务的稳态目标利用率通常锚定在 50%–65%，有状态存储层压低至 40%–55%（排队论控制约束详见兄弟书 `CTL-02`）。
- **Saturation（饱和度）**：资源无法立即消化而排队的额外工作量（如 CPU run-queue、Linux PSI `some avg10`、磁盘 I/O 队列、连接池等待队列）。平均 CPU 仅 55% 时，单核软中断打满或磁盘排队陡增同样标志拐点已至。
- **Errors（错误数）**：OOM Kill、网卡丢包、NAT 端口分配失败、数据库连接拒绝或云 API 限流计数。任一维度的错误计数离零，即表明该维度已先于 CPU 触顶。

联立压测找出「任一资源饱和度陡升、错误数刚离零或 P99 触及 SLO 80%」时的吞吐，才是可输入后续容量公式的基准单实例有效容量 $`C_{\text{unit}}`$。

---

## 第 2 章 · 完整容量公式与季节性需求预测：趋势、周期、提前期与安全库存

标定单实例有效容量后，下一步是面向数周至数个月的供给周期算出准确的目标采购与预留容量。本章给出可逐项拆解与回测校准的五项容量公式，揭示交付提前期 $`L`$ 与预测误差 $`\sigma`$ 对安全库存的决定作用，并量化分钟级自动扩缩反应窗口所需的最小缓冲下限。

### 2.1 五项容量拆解公式与时间序列季节性分解

将目标采购/预留总容量 $`C_{\text{target}}`$ 拆解为五个可独立校验的分量：

1. **当前基线峰值 $`D_0`$**：取近期 28–90 天剔除单分钟异常毛刺后的日常高峰 P99（而非全天均值）。
2. **有机增长趋势项 $`(1 + g)^L`$**：设月复合有机增长率为 $`g`$，供给交付提前期为 $`L`$（月）。待新容量正式交付上线时，日常基线已自然增长至 $`D_{\text{trend}}(L) = D_0 \cdot (1 + g)^L`$。
3. **周期与大促季节性项 $`M_{\text{season}}`$**：业务流量同时包含日内、周内、月结与年度大促周期。Meta 开源的 Prophet 以可分解回归模型将时间序列拆为非线性趋势 $`g(t)`$、傅里叶级数拟合的多重季节项 $`s(t)`$、用户显式标注的节假日/大促事件项 $`h(t)`$ 与残差 $`\epsilon_t`$[[20]](https://github.com/meta/prophet)：

$$y(t) = g(t) + s(t) + h(t) + \epsilon_t$$

   当大促振幅随业务体量等比放大时，采用乘法季节因子 $`M_{\text{season}}`$，得提前期终点的峰值需求 $`D_{\text{peak}}(L) = D_{\text{trend}}(L) \cdot M_{\text{season}}`$。AWS EC2 Auto Scaling Predictive Scaling 可通过机器学习识别重复的日/周周期提前扩容[[12]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-predictive-scaling.html)，但对历史曲线中从未出现的一次性营销活动或爆款首发无能为力，此类外生增量需由业务侧以显式事件项注入 $`h(t)`$。
4. **提前期安全库存 $`SS(L, z)`$**：设单月预测残差标准差为 $`\sigma_m`$。在各月预测误差近似独立同分布下，跨越交付提前期 $`L`$ 个月的累积误差标准差按 $`\sqrt{L}`$ 放大（$`\sigma_L = \sigma_m \sqrt{L}`$）。对应单侧服务水平系数 $`z`$（95% 取 $`1.645`$、99% 取 $`2.326`$、99.9% 取 $`3.090`$），安全库存为：

$$SS(L, z) = z \cdot \sigma_m \cdot \sqrt{L}$$

5. **扩缩延迟缓冲 $`h`$ 与多可用区静态冗余 $`R_{\text{az}}`$**：在趋势、季节峰与安全库存之上乘以 $`(1 + h)`$ 吸收微突发与滚动发布损耗，再乘以 $`K`$ 可用区容忍 $`k`$ 区失联的静态冗余系数 $`K/(K - k)`$，得到完整容量公式：

$$C_{\text{target}} = \left[ D_0 (1 + g)^L \cdot M_{\text{season}} + z \cdot \sigma_m \sqrt{L} \right] \cdot (1 + h) \cdot \frac{K}{K - k}$$

日常短期监测可辅以 Prometheus 原生函数[[22]](https://prometheus.io/docs/prometheus/latest/querying/functions/)：用 `quantile_over_time` 抽去噪峰值、用 `predict_linear` 做简单线性趋势告警，或在启用 `--enable-feature=promql-experimental-functions` 后使用 `double_exponential_smoothing`（Prometheus v2 曾称 `holt_winters`，v3 文档更正为不含三重季节项的 Holt 双指数平滑[[22]](https://prometheus.io/docs/prometheus/latest/querying/functions/)）。中长期采购订单仍需以带多季节分解的完整五项公式为准。

### 2.2 完整容量公式算例：交付提前期与服务水平如何推高预留规模

以下由 `python3 calc/13.py` 给出可复算示意算例（对应成长期在线交易核心服务）：

- 当前日常基线峰值 $`D_0 = 20{,}000\text{ req/s}`$，月复合增长率 $`g = 6\%/\text{month}`$
- 季度大促季节性倍数 $`M_{\text{season}} = 1.80`$，单月预测误差标准差 $`\sigma_m = 1{,}200\text{ req/s}`$
- 扩缩缓冲系数 $`h = 0.15`$（15% Headroom），3 AZ 单区容错（$`K = 3, k = 1`$，系数 $`1.50`$）
- 单实例经 USE 方法标定的安全有效容量 $`C_{\text{unit}} = 250\text{ req/s}`$（实例数向上圆整为 3 的倍数以保持三区均衡）

固定 99% 服务水平（$`z = 2.326`$），对比四条典型基础设施供给路径：

| 供给路径与提前期 $`L`$ | 趋势日常峰 $`D_{\text{trend}}`$ | 大促目标峰 $`D_{\text{peak}}`$ | 99% 安全库存 $`SS`$ | 叠加 15% 缓冲 | 3-AZ 目标容量 $`C_{\text{target}}`$ | 均衡实例数（每 AZ） |
|---|---:|---:|---:|---:|---:|---:|
| 云弹性/预热池（0.25 月 / 约 1 周） | 20,293.5 req/s | 36,528.3 req/s | 1,395.6 req/s | 43,612.4 req/s | 65,418.7 req/s | 264（88/AZ） |
| 云大批量预留（1.0 月） | 21,200.0 req/s | 38,160.0 req/s | 2,791.2 req/s | 47,093.9 req/s | 70,640.8 req/s | 285（95/AZ） |
| 通用服务器采购（3.0 月） | 23,820.3 req/s | 42,876.6 req/s | 4,834.5 req/s | 54,867.7 req/s | 82,301.6 req/s | 330（110/AZ） |
| 定制硬件/供电（6.0 月） | 28,370.4 req/s | 51,066.7 req/s | 6,837.0 req/s | 66,589.3 req/s | 99,883.9 req/s | 402（134/AZ） |

以 3.0 个月服务器采购路径为例，五项逐级放大的算术如下：20,000 req/s 经 3 个月 6% 复利达 23,820.3 req/s（取整 23,820）；乘 1.80× 大促倍数达 42,876.6 req/s（取整 42,877）；加 99% 安全库存 4,834.5 req/s（取整 4,835）后为 47,711.1 req/s（取整 47,711）；乘 1.15 扩缩缓冲达 54,867.7 req/s（取整 54,868）；再乘 3 AZ N+1 系数 1.50，最终落定在 82,301.6 req/s（取整 82,302 req/s），需 330 台均衡实例（每 AZ 110 台）。

![五项叠加让 3 个月提前期目标容量涨至 82,302 req/s](assets/13-capacity-modeling-demand-forecast/fig-03.svg)

再看服务水平安全系数 $`z`$（95% / 99% / 99.9%）跨提前期的敏感度对照（目标容量同时以 `k req/s` 呈现，括号为 3 AZ 均衡实例数）：

| 提前期 $`L`$ | 95%（$`z = 1.645`$） | 99%（$`z = 2.326`$） | 99.9%（$`z = 3.090`$） |
|---|---|---|---|
| 0.25 月（1 周） | SS 987 · 64.71k req/s（261） | SS 1,396 · 65.42k req/s（264） | SS 1,854 · 66.21k req/s（267） |
| 1.0 月 | SS 1,974 · 69.23k req/s（279） | SS 2,791 · 70.64k req/s（285） | SS 3,708 · 72.22k req/s（291） |
| 3.0 月 | SS 3,419 · 79.86k req/s（321） | SS 4,835 · 82.30k req/s（330） | SS 6,422 · 85.04k req/s（342） |
| 6.0 月 | SS 4,835 · 96.43k req/s（387） | SS 6,837 · 99.88k req/s（402） | SS 9,083 · 103.76k req/s（417） |

![交付提前期从 1 周拉长到 6 个月，目标容量扩大 52.7%](assets/13-capacity-modeling-demand-forecast/fig-04.svg)

数据清晰标出了成本优化的主杠杆：在 99% 服务水平下，提前期从 0.25 月拉长到 6.0 月会使目标容量从 65.42k 扩至 99.88k req/s（扩大 52.7%，多买 138 台实例）；而在 3.0 月提前期下，将服务水平从 95% 拉升至 99.9% 仅让目标容量从 79.86k 增至 85.04k req/s（增幅 6.5%）。压低交付提前期 $`L`$ 的经济回报，远高于试图靠压缩安全系数 $`z`$ 冒险省钱。

当供应链自身存在交付期波动（标准差 $`\sigma_{\text{LT}}`$）时，风险会进一步叠加。设 3.0 月采购路径的交付期标准差 $`\sigma_{\text{LT}} = 0.5`$ 月，峰值月自然增量 $`\Delta D = D_0 \cdot M_{\text{season}} \cdot g = 2{,}160.0\text{ req/s/month}`$，计入交付期方差的安全库存变为：

$$SS_{\text{var}} = z \cdot \sqrt{L \cdot \sigma_m^2 + (\Delta D)^2 \cdot \sigma_{\text{LT}}^2}$$

`calc/13.py` 算出此时 99% 安全库存由 4,834.5 升至 5,448.2 req/s（额外抬高 12.7%）。对交付周期长达数季度的稀缺 GPU 与机房供电（详见兄弟书 `AI-20` 与 `FAC-19`），交付期不确定性往往比需求误差本身更具破坏力。

### 2.3 供给延迟与冷启动窗口：为何自动扩缩兜不住大促开场前 5 分钟

除按月计的采购提前期外，大促开售的分钟级瞬态还受限于自动扩缩的反应延迟 $`T_{\text{scale}}`$。Kubernetes HorizontalPodAutoscaler（`autoscaling/v2`）的期望副本计算公式为[[21]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)：

$$\text{desiredReplicas} = \left\lceil \text{currentReplicas} \times \frac{\text{currentMetricValue}}{\text{desiredMetricValue}} \right\rceil$$

缩容时 HPA 依据 `behavior.scaleDown.stabilizationWindowSeconds`（默认 300 s）取窗口内最高期望值防抖动[[21]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)；AWS EC2 Auto Scaling 目标追踪策略同样依赖实例预热时间（Instance Warmup）过滤冷机指标噪声[[13]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html)。但冷态扩容完整走完四段串行路径并不轻松：

1. 指标抓取与窗口确认：60 s；
2. 云节点申请启动与入群：90 s；
3. 容器镜像拉取解压（并发风暴见 `PLT-06`）：45 s；
4. 应用冷启动、建连池与缓存预热：45 s。

四段合计 $`T_{\text{scale}} = 240\text{ s}`$（4.00 min）。若开场流量在 20,000 req/s 基线上以 $`R_{\text{ramp}} = 1{,}500\text{ req/s/min}`$ 爬坡，在首批冷机就绪前的 4.00 分钟空白窗内，存量实例需独自吸收 $`\Delta Q = 6{,}000\text{ req/s}`$ 增量，所需静态缓冲 Headroom 下限高达 30.0%（远超常态 15%）。改用预测式预置加预热池（节点 15 s 激活、镜像预置 0 s 拉取、指标 30 s、暖机 30 s）可将总延迟压缩至 $`T_{\text{warm}} = 75\text{ s}`$（1.25 min），窗口增量降至 1,875 req/s，最小 Headroom 同步压低至 9.4%。预测式托底配动态式兜底的控制环动力学详见兄弟书 `CTL-09` 与 `CTL-10`。

---

## 第 3 章 · 故障域冗余与静态稳定算术：3 AZ、4 AZ 与 5 AZ 的成本拐点

五项容量公式中对云账单影响最大的单因子往往是末端的故障域冗余系数 $`K/(K - k)`$。在 3 AZ 架构中它直接带来 50% 的额外算力支出，诱使不少团队平时只按 100% 峰值配资源，寄望单区故障时再靠 Auto Scaling 在健康区临时补机。本章结合静态稳定原则与多区固定底座成本，给出 2–6 AZ 的精确冗余曲线与规模拐点。

### 3.1 静态稳定与双模态失稳：为何故障时不能指望控制面救火

AWS Builders' Library《Static stability using Availability Zones》与 Well-Architected `REL11-BP05` 将「故障时依赖控制面动态扩容恢复」界定为双模态行为（Bimodal Behavior）——正常态与故障态走两条完全不同的运行路径[[7]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/design-your-workload-to-withstand-component-failures.html)。单 AZ 故障期间指望事后扩容会连续遭遇三重阻断：

- **控制面共因降级**：云厂商尽量将数据面与控制面解耦，使已有实例靠本地状态持续运转，但区域级故障期间创建/修改实例的控制面 API 极易限流或失灵[[7]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)（控制面自依赖详见 `PLT-05`）。
- **同区租户挤兑库存**：受损 AZ 的大量租户会在同一分钟向健康 AZ 发起 Auto Scaling 请求，触发云端库存枯竭或配额撞顶（详见 `PLT-15`）。
- **级联过载早于新机就绪**：健康 AZ 在等待新机拉起的 4–10 分钟内承受 150% 瞬时流量，利用率越过 95% 引发 M/G/1 延迟发散与健康检查连锁摘除[[4]](https://sre.google/sre-book/addressing-cascading-failures/)。

静态稳定架构在故障前即把容错算力预置于各健康 AZ：单区失联后，数据面负载均衡直接摘除故障区，剩余 AZ 不调用任何创建 API 即可平稳承接全量峰值，Auto Scaling 仅在后台异步补充损耗冗余。正如 AWS 官方所述，采用 3 AZ 时预先超配 50% 容量，使每个 AZ 常态运行在压测承载上限的约 66%[[7]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。

### 3.2 N+1 与 N+2 冗余成本曲线：3 AZ、4 AZ 与 5 AZ 的量化对比

设业务均匀铺在 $`K`$ 个独立可用区，容忍任意 $`k`$ 区同时失联（$`k = 1`$ 为 N+1，$`k = 2`$ 为 N+2，$`K > k`$），总预置容量为 $`C_{\text{total}} = \frac{K}{K - k} D`$，额外冗余比例与常态单区负载占比分别为：

$$\text{Extra}(K, k) = \frac{k}{K - k}, \qquad \text{NormalLoad}(K, k) = \frac{K - k}{K}$$

运行 `python3 calc/13.py` 得出 2 至 6 AZ 的精确对照：

| 可用区数 $`K`$ | N+1 额外冗余比例 | N+1 单区常态负载 | N+2 额外冗余比例 | N+2 单区常态负载 |
|---:|---:|---:|---:|---:|
| 2 AZ | 100.00% | 50.00% | 不可满足（N/A） | 不可满足（N/A） |
| 3 AZ | 50.00% | 66.67% | 200.00% | 33.33% |
| 4 AZ | 33.33% | 75.00% | 100.00% | 50.00% |
| 5 AZ | 25.00% | 80.00% | 66.67% | 60.00% |
| 6 AZ | 20.00% | 83.33% | 50.00% | 66.67% |

![N+1 静态冗余由 3 AZ 扩至 5 AZ，额外算力降至 25%](assets/13-capacity-modeling-demand-forecast/fig-05.svg)

数字解释了两条通行架构基准：N+1 下从 2 AZ 到 3 AZ 额外算力减半（100.00% → 50.00%），3 AZ 到 4 AZ 再降 16.67 个百分点（50.00% → 33.33%），4 AZ 到 5 AZ 仅降 8.33 个百分点（33.33% → 25.00%）；而 Google SRE Book《Addressing Cascading Failures》举例，当单集群拐点为 5,000 QPS、业务峰值 19,000 QPS 时，按 N+2 规划需部署约 6 个集群[[4]](https://sre.google/sre-book/addressing-cascading-failures/)；从冗余几何看，3 AZ 跑 N+2 需 200.00% 冗余税，铺至 6 个故障域才可将 N+2 冗余税压回 50.00%。

但单看算力比例会误以为 AZ 越多越省钱。每增开一个 AZ 都附带固定平台底座开销 $`F_{\text{az}}`$（每区独立 NAT 网关、LB 节点、VPC Endpoint、监控基座与最小守护副本），N+1 月总成本为：

$$\text{Cost}(K) = B_{\text{base}} \cdot \frac{K}{K - 1} + K \cdot F_{\text{az}}$$

取示意底座单价 $`F_{\text{az}} = 1{,}800\text{ USD/month}`$（核对于 2026 年 12 月，未含跨 AZ 流量费），`calc/13.py` 给出小、中、大三档规模在 2 至 6 AZ 下的月总成本与净省额：

| 基线算力规模 $`B_{\text{base}}`$ | 2 AZ 总成本 | 3 AZ 总成本 | 4 AZ 总成本 | 5 AZ 总成本 | 6 AZ 总成本 | 3→4 净省 | 4→5 净省 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 小规模（12,000 USD/month） | 27,600 USD | 23,400 USD | 23,200 USD | 24,000 USD | 25,200 USD | 200 USD | -800 USD |
| 中规模（60,000 USD/month） | 123,600 USD | 95,400 USD | 87,200 USD | 84,000 USD | 82,800 USD | 8,200 USD | 3,200 USD |
| 大规模（240,000 USD/month） | 483,600 USD | 365,400 USD | 327,200 USD | 309,000 USD | 298,800 USD | 38,200 USD | 18,200 USD |

![固定底座摊薄决定多 AZ 拐点：小规模 5 AZ 反增 800 美元/月](assets/13-capacity-modeling-demand-forecast/fig-06.svg)

令 $`\text{Cost}(K) - \text{Cost}(K+1) > 0`$，即得从 $`K`$ 个 AZ 扩至 $`K+1`$ 个 AZ 在成本上净省钱的解析门槛：

$$B_{\text{base}} > K(K - 1) \cdot F_{\text{az}}$$

代入 $`F_{\text{az}} = 1{,}800\text{ USD/month}`$：3 AZ 升 4 AZ 门槛为 10,800 USD/month，小规模（12,000 USD/month）仅微省 200 USD/month；4 AZ 升 5 AZ 门槛升至 21,600 USD/month，小规模盲目扩 5 AZ 反而每月净增 800 USD/month。大规模（240,000 USD/month）虽在 3→4 与 4→5 分别净省 38,200 与 18,200 USD/month，仍需核算跨 AZ 流量费（详见 `PLT-16`），若未配置同 AZ 拓扑路由，省下的计算费可能被跨区带宽费抵消。

### 3.3 有状态层与无状态层的非对称冗余策略

$`K/(K-1)`$ 公式适用于无状态池与均匀分片层（例如 Google Workbook 中靠 ECMP 均匀分包、直接按 N+1 建模的 Maglev[[5]](https://sre.google/workbook/managing-load/)），但有状态底座呈现不同几何特性：

- **主从关系型数据库（Active-Standby）**：写流量汇聚在单主实例，异区热备待命[[7]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，写容量静态冗余恒为 100%（2×），增加第 3 个 AZ 仅能扩展只读副本，无法把主库写冗余压至 50%。
- **Raft / Paxos 法定人数集群**：多数派提交需存活 $`\lfloor M/2 \rfloor + 1`$ 节点。3 节点跨 3 AZ 容忍 1 区失联，5 节点跨 5 AZ 才容忍 2 区失联；4 节点跨 4 AZ 多数派门槛升至 3，容错数仍是 1，白耗 33% 副本与同步开销（详参兄弟书 `DATA-06`、`DATA-10` 与 `FAC-11`）。

因此，成熟平台普遍采用分层非对称冗余：无状态计算层按规模在 3 AZ 与 4 AZ 间取经济拐点并启用同区亲和路由，共识控制面锁定奇数 3 AZ（或 5 AZ），关系型主库保持 100% 写冗余热备配独立只读池。

---

## 第 4 章 · 多级调用链的瓶颈木桶：扇出放大、隐蔽硬配额与意图规划

单层算准容量并留足多 AZ 静态冗余，若忽略微服务调用链的扇出放大与云端硬配额，大促零点照样失守。全链路系统的真实承载上限等于各应用层与底层网络、存储硬配额折算回入口流量后的最小值——最窄的那块短板锁死整条链路。

### 4.1 三级 1:3:5 调用链算例：前端扩足 4.50× 为何在 1.53× 处彻底卡死

设核心交易链路为三级微服务，扇出比例严格为 1 : 3 : 5：入口每 1 次请求，L1 前端/BFF 调用 L2 订单/风控层 3 次；每次 L2 调用再向 L3 鉴权/库存/数据库 API 发起 5 次调用，使 L3 相对入口累计扇出达 $`1 \times 3 \times 5 = 15\times`$。

设日常入口基线 $`Q_0 = 10{,}000\text{ req/s}`$，大促目标为 3.00×（30,000 req/s）。大促前各团队分散扩容：L1 按 3× 加 N+1 扩到 90 副本；L2 扩到 150 副本（仅达 3×、零 N+1）；L3 受预算制约只扩到 200 副本。同时链路隐含两道未核验的云端硬上限：

1. **隐蔽木桶 A — Amazon RDS PostgreSQL 默认连接上限**：L3 共用一台 32 GiB 内存主库。AWS RDS 官方文档规定 PostgreSQL 默认 `max_connections` 为 `LEAST({DBInstanceClassMemory/9531392}, 5000)`[[16]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html)（实际实例中 `DBInstanceClassMemory` 会先扣除 OS 与 RDS 管理进程预留内存，略小于标称规格）。按 32 GiB（$`34{,}359{,}738{,}368\text{ bytes}`$）标称上限折算为 `3,604` 连接（实际默认值略低）；以 PostgreSQL 15 及以下默认扣除 5 个保留槽位（3 个 `superuser_reserved_connections` + 2 个 `rds.rds_superuser_reserved_connections`；PostgreSQL 16+ 改由原生 `reserved_connections` 管理）计，业务可用至多 3,599 连接。按每 L3 副本连接池 20 条计算，最多挂载 $`\lfloor 3{,}599 / 20 \rfloor = 179`$ 个 L3 副本，超出即拒连。即使紧急升配至 128 GiB（除法原始值 14,419），仍被 5,000 默认硬帽封顶（可用 4,995），依旧低于 300 副本 × 20 所需的 6,000 连接。
2. **隐蔽木桶 B — AWS VPC NAT 网关端口分配上限**：L2 折合每次入口请求向单一外部支付/反欺诈端点（固定 `IP:443/TCP`）发起 1.5 次出口调用，全部经由绑定 1 个主 EIP 的公有 NAT 网关出网。AWS VPC 文档说明，NAT 网关每个 IPv4 地址对每个唯一目标（目标 IP + 端口 + 协议三元组）最多支持 55,000 并发连接[[14]](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html)[[15]](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-troubleshooting.html)。若单次调用含握手、RTT 与端口回收的平均驻留时间 $`W = 2.4\text{ s}`$，由 Little 定律 $`L = \lambda W`$ 得最大外部吞吐：

$$\lambda_{\text{ext,max}} = \frac{55{,}000}{2.4} = 22{,}916.7\text{ req/s}$$

   除以 1.5 次外部调用/入口请求，入口仅冲至 15,278 req/s（1.53× 基线）即撞穿 55,000 端口上限，触发 `ErrorPortAllocation` 丢包。

运行 `python3 calc/13.py`，将三层应用与两处硬配额全部折算回最大入口承载倍数：

| 链路层级 / 隐蔽资源 | 相对入口扇出 | 基线需求 | 3.00× 大促需求 | 3× 净需副本（含 N+1） | 实际配置 / 硬配额 | 最大入口吞吐 | 实际承载倍数 |
|---|---:|---:|---:|---:|---|---:|---:|
| L1 前端 / BFF | 1× | 10,000 req/s | 30,000 req/s | 60（90） | 90 副本（500 req/s/Pod） | 45,000 req/s | 4.50× |
| L2 订单 / 风控中层 | 3× | 30,000 req/s | 90,000 req/s | 150（225） | 150 副本（600 req/s/Pod） | 30,000 req/s | 3.00×（零 N+1） |
| L3 鉴权 / 库存底层 | 15× | 150,000 req/s | 450,000 req/s | 300（450） | 200 副本（1,500 req/s/Pod） | 20,000 req/s | 2.00× |
| 隐蔽木桶 A：RDS PG 32 GiB | 20 conn/Pod | 3,000 conn | 6,000 conn | 需代理池化 | 3,599 可用连接（≤179 Pod） | 17,900 req/s | 1.79× |
| 隐蔽木桶 B：NAT 网关（1 EIP） | 1.5× 外部 | 36,000 端口 | 108,000 端口 | 需 ≥2 EIP | 单 IPv4 55,000 并发连接 | 15,278 req/s | 1.53× |

![1:3:5 扇出放大 15 倍，NAT 与 RDS 率先成木桶](assets/13-capacity-modeling-demand-forecast/fig-07.svg)

![前端扩至 4.50× 仍无用，NAT 1.53× 先锁死全链路](assets/13-capacity-modeling-demand-forecast/fig-08.svg)

若未设重试预算，过载还会触发二次放大：NAT 端口耗尽引发超时后，L2 默认重试 2 次（共 3 次尝试）会让 L3 有效扇出从 15× 跳至 45×。即使入口被挡在 15,278 req/s，L3 瞬间需求也冲到 687,500 req/s（现有 200 副本上限的 2.29×），将应用层与数据库一并拖垮。Google SRE Book《Handling Overload》为此要求把重试比例严格纳入客户端重试预算与自适应限流[[3]](https://sre.google/sre-book/handling-overload/)。

对症治理的代价极低：给公有 NAT 网关关联第 2 个 Elastic IP（AWS 默认配额即支持 2 个 EIP，调配额上限 8 个 IPv4 共 440,000 连接[[14]](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html)）并启用 Keep-Alive/HTTP2 复用，仅 2 EIP 就可将出口上限提至 30,556 req/s（3.06×）；在 L3 前加装 PgBouncer 或 Amazon RDS Proxy 做事务级连接复用（详见兄弟书 `DATA-04`），即可斩断副本数与数据库物理连接的线性绑定。

### 4.2 五类最容易漏扩的隐蔽资源与云配额清单

AWS Well-Architected `REL01` 强调，服务配额旨在防止误开通与接口滥用，一旦未纳入容量清单就会在大促或故障切流时截断全部弹性[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html)。容量审计清单需强制覆盖以下五类隐蔽瓶颈：

1. **出口 NAT 端口与跨 VPC 网关**：AWS 公有 NAT 网关带宽由 5 Gbps 自动扩至 100 Gbps、包转发由 100 万 pps 扩至 1,000 万 pps，却对单 IPv4 单目的地硬卡 55,000 并发连接[[14]](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html)。跨 VPC 的 Transit Gateway 同样存在突发爬坡速度上限，陡峭回归高峰可能超越其自动扩容速率[[23]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。
2. **数据库连接公式与静态重启约束**：除 PostgreSQL 的 `LEAST({DBInstanceClassMemory/9531392}, 5000)` 外，RDS MariaDB 10.5+ 采用 `LEAST({DBInstanceClassMemory/25165760}, 12000)`[[16]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html)；且 RDS PostgreSQL 的 `max_connections` 属静态参数，调整需重启主库，临阵无法热改。
3. **负载均衡器 Target 与规则配额**：AWS ALB 官方配额为单 ALB 默认 1,000 Targets（可申请调高）与 100 Target Groups（不可调高）[[17]](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-limits.html)。Kubernetes 采用 `ip` 模式将海量细粒度 Pod 直接注册到 ALB 时，大促扩容容易撞穿 1,000 Targets 软上限。
4. **操作系统内核句柄、线程与端口表**：含 `nofile`、`kernel.threads-max`、`pids.max`、`net.ipv4.ip_local_port_range` 与 `nf_conntrack_max`。第 5.1 节 Slack `provision-service` 撞穿 Linux open files[[23]](https://slack.engineering/slacks-outage-on-january-4th-2021/) 与第 5.2 节 Kinesis 撞穿 OS 线程上限[[24]](https://aws.amazon.com/message/11201/) 均落在此类。
5. **共享底座地址与解析配额**：VPC 子网剩余 IPv4 决定 Pod 扩容硬上限（前缀碎片化见 `PLT-09`）；此外 CoreDNS/VPC Resolver 吞吐、KMS 加解密 QPS 与遥测上报管线均会在翻倍扩容时同步承压。

### 4.3 从电子表格到意图驱动容量规划（Auxon 与 NALSD）

微服务跨过百级规模后，手工电子表格维护扇出矩阵注定落后于架构演进。Google SRE Book 第 18 章介绍的 Auxon 系统提出了意图驱动容量规划（Intent-Based Capacity Planning）范式[[1]](https://sre.google/sre-book/software-engineering-in-sre/)：

- **声明服务意图**：各团队以配置语言或 API 声明性能基准、上下游依赖扇出、故障域冗余目标与业务优先级，而不再手工拼凑机房装箱清单。
- **线性规划自动装箱**：Auxon 将全站服务意图、需求预测、供给与单价编译为混合整数规划或线性规划问题（MILP/LP），由求解器自动产出全局资源分配计划[[1]](https://sre.google/sre-book/software-engineering-in-sre/)。
- **依赖图自动传播**：任一上游调整增长预期或新增调用边，系统自动沿依赖图重算所有下游副本与配额缺口。

中小平台可将这一思想落地为版本化的 `capacity.yaml` 契约：每个服务登记单实例压测容量、依赖扇出与绑定的 RDS/NAT/ALB 配额引用，CI 定期运行 DAG 传播脚本自动暴露最短木桶，再交由 `PLT-14` 全链路生产压测做实证核验。

---

## 第 5 章 · 典型故障与公开事故：冷缓存高峰、负扩展与 50 倍误判

以下对照两起一手公开生产事故复盘、一起极端预测失真的官方工程实践以及一组按第 4 章机制构造的示意推演，验证前述数学模型在生产现场的真实威力。

### 5.1 【公开事故】Slack 2021 年 1 月 4 日假期回归高峰中断：冷缓存、Transit Gateway 隐蔽瓶颈与自动扩缩误缩容

2021 年 2 月 1 日，Slack 工程团队在官方博客复盘了新年假期后首个周一早高峰持续近 4 小时的全站中断[[23]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。假期期间用户下线使流量跌入全年谷底；1 月 4 日早晨全球用户同步重连，客户端本地缓存均处于冷态（cold caches），首次拉取数据量远超平日，一夜之间从全年最低谷跳上最高峰之一，并叠加了整点与半点外部定时提醒的微高峰[[23]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

最先触顶的木桶是负责互联 VPC 的 AWS Transit Gateway（TGW）：原本预期由云厂商透明扩容的 TGW 未能跟上回归流量斜率，在 Web 层与后端之间开始丢包。故障随之沿四步级联放大[[23]](https://slack.engineering/slacks-outage-on-january-4th-2021/)：

1. **06:57 PST — 成功率下滑与观测中断**：消息发送成功率降至 99%（常态高于 99.999%），同时依赖同一网络的监控看板不可用，值班团队丧失实时视图。
2. **07:00 PST 前后 — 低 CPU 假象触发误缩容**：网络丢包令 Web 层 Apache 工作线程大量阻塞等待，服务器 CPU 利用率不升反降；基于 CPU 的自动伸缩误判流量回落，竟在高峰前夕触发缩容（downscale），砍掉在线实例并掐断了排障工程师的 SSH 会话。
3. **07:01–07:15 PST — 急扩 1,200 台撞穿隐藏上限**：07:00 PST 整点流量涌入后可用工作线程耗尽，系统在 14 分钟内试图紧急新增 1,200 台 Web 实例；但负责初始化的 `provision-service` 同样跑在受损网络上，连续撞穿 Linux 打开文件描述符上限（open files limit）与一项 AWS 账户配额，大批半成品实例既无法接流又占满扩容额度。
4. **08:15–10:40 PST — 供给恢复、Panic Mode 与手动扩 TGW**：约 08:15 PST `provision-service` 恢复；09:15 PST 尽管健康检查仍大面积失败，负载均衡开启 panic mode（忽略摘除把流量均摊至全部节点）配合重试与熔断拉回降级服务；最终 AWS 手动调大 TGW 容量，至 10:40 PST 变更在全部 AZ 生效，延迟与错误率恢复正常。

![Slack 2021 事故因 TGW 过载与误缩容持续近 4 小时](assets/13-capacity-modeling-demand-forecast/fig-09.svg)

这起事故印证了三条设计准则：假期与重启首日的模型需计入冷缓存系数；自动缩容绝不能单绑 CPU 利用率，需以饱和度与并发连接护栏锁定最小副本下限；实例引导服务自身的句柄与云配额本身就是关键瓶颈。

### 5.2 【公开事故】Amazon Kinesis 2020 年 11 月 25 日 US-EAST-1 中断：一次小规模扩容触发 O(N²) 线程耗尽

2020 年 11 月 25 日，AWS US-EAST-1 爆发大规模 Amazon Kinesis Data Streams 中断，波及 Amazon Cognito、CloudWatch、Lambda、AutoScaling、EventBridge、ECS 与 EKS，并一度阻碍 AWS Service Health Dashboard 更新[[24]](https://aws.amazon.com/message/11201/)。官方报告为第 1.2 节的 USL 负扩展写下了最直接的注脚。

Kinesis 后端已完成单元化隔离（back-end cell-clusters），前端则是一支负责鉴权、限流与请求路由的共享 `front-end` 舰队，每台节点需维护全量 `shard-map` 缓存；为此，每台前端服务器会为舰队内每一台其他前端服务器创建操作系统线程，构成典型的 $`O(N^2)`$ 全互联通信拓扑[[24]](https://aws.amazon.com/message/11201/)。

- **02:44 AM – 03:47 AM PST**：团队对 US-EAST-1 前端舰队执行了一次相对小规模的容量扩容，存量节点随之发现新成员并建立通信线程。
- **05:15 AM PST**：首批 Kinesis 读写错误告警响起。
- **09:39 AM PST**：根因确认并非内存不足，而是新增容量使舰队中所有服务器同时超过操作系统允许的最大线程数上限，导致 `shard-map` 缓存无法构建、路由全面失效。
- **10:07 AM 至 10:23 PM PST**：AWS 移除新增容量（未经进一步测试未贸然调高 OS 线程上限），加入引导期直连权威元数据存储的配置以加速重启，自 10:07 AM PST 起分批拉回前端舰队，错误率自午间起稳步回落，至 10:23 PM PST 完全恢复正常[[24]](https://aws.amazon.com/message/11201/)。

AWS 事后采取的整改措施精准指向 $`N`$ 与 $`\kappa`$：短期换用更大 CPU/内存规格机型以减少前端节点总数（直接压小 $`N`$）并补齐细粒度线程告警；中期将 `shard-map` 剥离至独立集群并加速前端舰队单元化拆分（Cellularization），切断单舰队全互联增长路径[[24]](https://aws.amazon.com/message/11201/)。

### 5.3 【厂商公告】Google Cloud 与 Niantic Pokémon GO 上线扩容（2016 年）：实际峰值超初始预估 50 倍时的动态架构应对

2016 年 9 月 Google Cloud 官方工程博客与 Google《Site Reliability Workbook》第 11 章共同披露了 Pokémon GO 上线期的极端扩容过程[[5]](https://sre.google/workbook/managing-load/)[[25]](https://cloud.google.com/blog/products/containers-kubernetes/bringing-pokemon-go-to-life-on-google-cloud)。上线前，团队以核心状态库 Cloud Datastore 作为全局流量代理，设定了 1× 初始目标与约 5× 的最坏情况预估（worst-case estimate）；上线后全球流量迅速冲至初始目标的 50×——达到最坏预估的 10×[[25]](https://cloud.google.com/blog/products/containers-kubernetes/bringing-pokemon-go-to-life-on-google-cloud)。《Site Reliability Workbook》进一步指出，随着流量逼近峰值，由于前端代理过载掩盖，真实客户端需求甚至比此前已观测到的流量高出 200%[[5]](https://sre.google/workbook/managing-load/)。

面对 50× 级别的黑天鹅预测误差，单纯靠拉高安全系数 $`z`$ 并不经济。团队接住峰值靠的是把提前期 $`L`$ 与架构天花板同步推向极限：一方面由 Google CRE 依托云端弹性为 GKE 集群快速供给数万核计算资源并借助托管 Cloud Datastore 消化底层压力；另一方面在不停服状态下在线升级 GKE 集群迎战日本区上线，并将入口从 Network Load Balancer 切换至吞吐更高、连接更快且更适配 HTTPS 的全球 HTTP/S Load Balancer[[25]](https://cloud.google.com/blog/products/containers-kubernetes/bringing-pokemon-go-to-life-on-google-cloud)。这明确划出了静态容量建模的适用边界：公式负责以最优成本覆盖 99% 置信区间内的趋势与周期高峰，而面对 10× 以上的外生病毒式爆发，防线在于短提前期云弹性、无单点架构与入口过载保护（见 `SRE-10`）。

### 5.4 【示意】大促前漏算 1:3:5 扇出与 NAT/RDS 硬配额的零点过载推演

以下为按机制构造的示意场景，数字为算例（与第 4.1 节 `calc/13.py` 完全一致）。

某在线零售平台备战 3.00× 大促（日常 10,000 req/s → 目标 30,000 req/s）。各团队各自扩容：L1 前端扩至 90 副本（4.50×），L2 中层扩至 150 副本（3.00×、零 N+1），L3 底层仅扩至 200 副本（2.00×），且仅对 L1 做了 Mock 下游的单层压测。零点开售第 40 秒，入口流量刚达 15,278 req/s（1.53×），L1 CPU 利用率仅 34%，外部支付成功率即大幅下滑：L2 折合 1.5× 外部出口调用在 2.4 s 平均驻留时间下瞬间占满单 EIP NAT 网关 55,000 端口上限，CloudWatch `ErrorPortAllocation` 陡增。

随后 L2 未设预算的 2 次超时重试（共 3 次尝试）把 L3 有效扇出从 15× 拉高至 45×，底层瞬间涌入 687,500 req/s（超出 200 副本容量 2.29×）；自动伸缩急拉新 L3 副本，但第 180 个副本启动即撞穿 32 GiB RDS PostgreSQL 默认 3,599 可用连接上限（1.79× 入口等价天花板），下单链路停摆 35 分钟。若提前执行第 6 章清单：为 NAT 网关增绑第 2 个 EIP 并启用连接复用（出口天花板升至 3.06×）、在 L3 前部署 PgBouncer 池化连接、按 1:3:5 扇出配齐 L2/L3 的 N+1 副本（225 与 450 副本）并锁定重试预算 ≤10%，系统即可平稳渡过 30,000 req/s 叠加单 AZ 故障的双重考验。

---

## 第 6 章 · Runbook：容量建模、提前期复核与全链路木桶排查清单

季度容量规划评审、大促 T-14 天备战或值班容量告急时，按以下 12 项逐条核查；全部公式算例复算运行 `python3 calc/13.py`。

- [ ] **复算趋势、大促峰、安全库存与多 AZ 目标容量**：将最新 P99 基线 $`D_0`$、月增 $`g`$、大促倍数 $`M_{\text{season}}`$、过去 6 个月预测残差标准差 $`\sigma_m`$ 与交付提前期 $`L`$ 代入 `python3 calc/13.py`。阈值：已批容量低于 99%（$`z = 2.326`$）下的 3-AZ 目标值，或交付期标准差 $`\sigma_{\text{LT}} > 0.25 L`$ 而未计入方差项时，立即追加采购或配额工单，不靠下调 $`z`$ 掩盖缺口。
- [ ] **用 PromQL 核查去噪基线峰值与提前期耗尽倒计时**：在 Prometheus 执行：
  ```promql
  quantile_over_time(0.99, sum(rate(http_requests_total{job="api-gateway"}[5m]))[28d:5m])
  predict_linear(node_memory_MemAvailable_bytes{cluster="prod"}[14d], 30 * 86400) < 0
  ```
  阈值：任一核心资源池在 `1.5 × L` 内线性外推触及目标安全利用率上限（无状态 65%、有状态 55%）即提前发起扩容，大促周期另叠加 Prophet 季节因子。
- [ ] **按 USE 方法复核单实例有效容量拐点**：并行核查每维资源的 Utilization、Saturation（如 `node_pressure_cpu_waiting_seconds_total`、`node_vmstat_pgmajfault`、连接池等待长度）与 Errors。阈值：常态高峰 CPU 超 65%、PSI CPU 等待占比超 5% 或 P99/P50 超过 4× 时，重新压测下调单实例标称容量 $`C_{\text{unit}}`$。
- [ ] **审计全互联集群与有状态组件的 USL 负扩展风险**：查询 `sum by (instance) (node_processes_threads)` 并对照 `sysctl kernel.threads-max` 与 `pids.max`。阈值：单节点线程数超过 OS 上限 60%，或扩容 20% 节点后单位节点有效吞吐下降超过 10% 时，停止扩大单集群，改做 Subsetting 或 Cell 化拆分。
- [ ] **核验多可用区静态稳定副本分布**：运行 `kubectl get pods -n <NS> -l app=<APP> -o wide` 按 `topology.kubernetes.io/zone` 汇总各 AZ 副本，对照 `python3 calc/13.py` 校验单区最大稳态负载（3 AZ ≤ 66.67%、4 AZ ≤ 75.00%、5 AZ ≤ 80.00%）。阈值：任意单 AZ 失联会使存活区负载超单实例安全容量 100% 时，补足静态预置副本并配置 `topologySpreadConstraints`（`maxSkew: 1`）。
- [ ] **评估多 AZ 扩展的固定底座经济拐点**：盘点单 AZ 固定底座月成本 $`F_{\text{az}}`$ 与基线计算月成本 $`B_{\text{base}}`$，校验 $`B_{\text{base}} > K(K - 1) F_{\text{az}}`$ 及同 AZ 拓扑路由（`trafficDistribution: PreferSameZone`，Kubernetes v1.34 起取代已废弃的 `PreferClose`）。阈值：不满足门槛的小规模业务保持 3 AZ，避免扩至 5 AZ 倒贴账单；中大规模扩 4 AZ 前先验收跨区流量收敛。
- [ ] **校验微服务调用链扇出矩阵与各层副本缺口**：从分布式 Tracing 导出 L1 → L2 → L3 实测 P95 扇出比，输入 `python3 calc/13.py` 核对每层大促 3× 及 N+1 副本数。阈值：任一中下游层级的实际承载倍数低于入口目标倍数（或低于入口倍数 × 1.5 的 N+1 要求）即暂缓大促放行。
- [ ] **核查 Amazon RDS 连接数公式上限与连接池复用**：执行 AWS CLI 查询实例规格与静态参数：
  ```bash
  aws rds describe-db-instances --db-instance-identifier <DB_ID> \
    --query 'DBInstances[0].{Class:DBInstanceClass,ParamGroup:DBParameterGroups[0].DBParameterGroupName}'
  aws rds describe-db-parameters --db-parameter-group-name <PG_NAME> \
    --query "Parameters[?ParameterName=='max_connections'].{Name:ParameterName,Value:ParameterValue,ApplyType:ApplyType}"
  ```
  阈值：目标副本总数 × 单副本连接池上限超过 `LEAST({DBInstanceClassMemory/9531392}, 5000)` 扣 5 后可用值的 70% 时，前置 PgBouncer 或 Amazon RDS Proxy 做事务级复用，避免临阵重启主库。
- [ ] **核查 AWS VPC NAT 网关 EIP 数量与端口分配错误**：执行 AWS CLI 核对绑定 IP 数与近 24 小时 `ErrorPortAllocation`：
  ```bash
  aws ec2 describe-nat-gateways --filter Name=vpc-id,Values=<VPC_ID> \
    --query 'NatGateways[*].{Id:NatGatewayId,State:State,IPs:length(NatGatewayAddresses)}'
  # Linux (GNU date)；macOS/BSD 将 -d '24 hours ago' 改为 -v-24H
  aws cloudwatch get-metric-statistics --namespace AWS/NATGateway \
    --metric-name ErrorPortAllocation --dimensions Name=NatGatewayId,Value=<NAT_ID> \
    --start-time "$(date -u -d '24 hours ago' +%Y-%m-%dT%H:%M:%SZ)" --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --period 300 --statistics Sum
  ```
  阈值：`ErrorPortAllocation` 任意周期大于 0，或按 Little 定律测算对单一外部目标并发连接超 `55,000 × IP数 × 70%` 时，增绑辅助 EIP（默认上限 2 个，超限提前申请配额至最多 8 个）并启用客户端连接复用。
- [ ] **核查 ALB Targets 配额与生产子网剩余 IPv4**：执行 `aws elbv2 describe-target-health --target-group-arn <TG_ARN> --query 'length(TargetHealthDescriptions)'` 与 `aws ec2 describe-subnets --subnet-ids <SUBNET_IDS> --query 'Subnets[*].[SubnetId,AvailabilityZone,AvailableIpAddressCount]'`。阈值：单 ALB 总 Targets 超 700（默认上限 1,000）或任一子网可用 IP 低于大促新增 Pod/节点数 2 倍时，提前提配额、拆 ALB 或扩次级 CIDR。
- [ ] **审计 HPA 指标选型与防误缩容护栏**：执行 `kubectl get hpa -A -o yaml` 核查 `metrics`、`minReplicas` 与 `behavior.scaleDown.stabilizationWindowSeconds`。阈值：核心服务仅绑裸 CPU 且无覆盖静稳下限的 `minReplicas` 或稳定窗口小于 300 s 时，补齐并发请求/队列深度复合指标；大促前 30 分钟按计划预热并临时冻结缩容。
- [ ] **压测冷启动反应窗口并校准 Headroom 与重试预算**：实测指标触发至新 Pod 完成预热的端到端耗时 $`T_{\text{scale}}`$，核验 `T_scale * R_ramp <= Headroom`。阈值：冷扩容超 180 s 或所需 Headroom 超 25% 时，引入节点预热池、本地镜像缓存（见 `PLT-06`）及预测式扩缩（如 AWS Predictive Scaling 先以 `ForecastOnly` 模式回测校准），同时在全部下游客户端实施 ≤10% 的全局重试预算与自适应限流。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇内部开发者平台的抽象与护栏边界：[PLT-12｜多集群平台｜内部开发者平台（IDP）的可靠性边界：黄金路径抽象泄漏、模板升级爆炸与自助护栏](./12-internal-developer-platform-golden-paths.md)
- 下一篇用生产流量校验本文单机容量与瓶颈木桶：[PLT-14｜容量与经济性｜全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md)
- 云配额枯竭、API 限流与实例族替代矩阵：[PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md)
- 跨 AZ 流量费、预留承诺与单位业务成本优化：[PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
- 区域级撤离的跨区预置容量与 RTO 算术：[PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)

兄弟书目交叉对照：

- 容量与过载保护方法论导论：[SRE-10｜地基｜容量与过载：排队论、利用率与压测](https://zyaochen.github.io/sre-runbook/10-capacity-overload/)
- 排队论拐点与自动扩缩控制动力学：[CTL-02｜控制论底座｜排队论给控制器的约束：利特尔定律、利用率拐点、尾延迟放大与滞后信号](https://zyaochen.github.io/sre-control/02-queueing-for-controllers/)、[CTL-09｜伸缩与编排｜自动扩缩控制环：HPA 算法与稳定窗口、KEDA 事件驱动、节点扩缩时延与冷启动](https://zyaochen.github.io/sre-control/09-autoscaling-loops/) 与 [CTL-10｜伸缩与编排｜预测式扩缩与容量缓冲：预测误差、提前量、缓冲量算术与预测失效时的回退](https://zyaochen.github.io/sre-control/10-predictive-scaling-headroom/)
- 数据库连接池 Little 定律算术：[DATA-04｜存储引擎｜连接池、执行计划与雪崩保护：Little 定律算池容量、统计失真、计划跳变与 SQL 熔断](https://zyaochen.github.io/sre-data/04-pool-slowquery-overload/)
- 物理故障域与超长供应链电力/GPU 容量规划：[FAC-11｜灾害与故障域｜物理故障域：机房、楼、园区与可用区的距离、共享基础设施与相关故障](https://zyaochen.github.io/sre-facility/11-physical-fault-domains/)、[FAC-19｜AI 设施｜电力容量与供应链：电网接入、交付周期、选址约束与容量规划提前量](https://zyaochen.github.io/sre-facility/19-power-capacity-supply-chain/) 与 [AI-20｜Agent 与 AI 经济性｜GPU 机群容量规划与多区域容灾：交付周期、配额枯竭、跨区流量切换与架构演进](https://zyaochen.github.io/sre-ai-infra/20-gpu-fleet-capacity-planning/)
- 同城多活与跨地域流量逃逸：[NET-12｜多数据中心｜多活与跨地域网络：光速时延下限、同城双活、异地单元化与流量逃逸](https://zyaochen.github.io/sre-network/12-multi-dc-ha/)

---

## 参考文献

[1] Google. Site Reliability Engineering — Chapter 18: Software Engineering in SRE (Auxon) (2016) [https://sre.google/sre-book/software-engineering-in-sre/](https://sre.google/sre-book/software-engineering-in-sre/)

[2] Google. Site Reliability Engineering — Chapter 20: Load Balancing in the Datacenter (2016) [https://sre.google/sre-book/load-balancing-datacenter/](https://sre.google/sre-book/load-balancing-datacenter/)

[3] Google. Site Reliability Engineering — Chapter 21: Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[4] Google. Site Reliability Engineering — Chapter 22: Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[5] Google. The Site Reliability Workbook — Chapter 11: Managing Load (2018) [https://sre.google/workbook/managing-load/](https://sre.google/workbook/managing-load/)

[6] Google. The Site Reliability Workbook — Chapter 12: Non-Abstract Large System Design (2018) [https://sre.google/workbook/non-abstract-design/](https://sre.google/workbook/non-abstract-design/)

[7] Amazon Web Services (AWS Builders' Library). Static stability using Availability Zones (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[8] Amazon Web Services (AWS Builders' Library). Using load shedding to avoid overload (2019) [https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)

[9] Amazon Web Services. AWS Well-Architected Reliability Pillar — REL01: Manage service quotas and constraints (2025) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html)

[10] Amazon Web Services. AWS Well-Architected Reliability Pillar — REL10-BP03: Use bulkhead architectures to limit scope of impact (2025) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_fault_isolation_use_bulkhead.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_fault_isolation_use_bulkhead.html)

[11] Amazon Web Services. AWS Well-Architected Reliability Pillar — REL11: Design your workload to withstand component failures (2025) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/design-your-workload-to-withstand-component-failures.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/design-your-workload-to-withstand-component-failures.html)

[12] Amazon Web Services. Amazon EC2 Auto Scaling: Predictive scaling (2025) [https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-predictive-scaling.html](https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-predictive-scaling.html)

[13] Amazon Web Services. Amazon EC2 Auto Scaling: Target tracking scaling policies (2025) [https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html)

[14] Amazon Web Services. Amazon VPC User Guide: NAT gateway basics (2025) [https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-basics.html)

[15] Amazon Web Services. Amazon VPC User Guide: Troubleshoot NAT gateways (2025) [https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-troubleshooting.html](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-troubleshooting.html)

[16] Amazon Web Services. Amazon RDS User Guide: Quotas and constraints for Amazon RDS (2025) [https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html)

[17] Amazon Web Services. Elastic Load Balancing: Quotas for your Application Load Balancers (2025) [https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-limits.html](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-limits.html)

[18] Brendan Gregg. The USE Method (2012) [https://www.brendangregg.com/usemethod.html](https://www.brendangregg.com/usemethod.html)

[19] Neil J. Gunther. A General Theory of Computational Scalability Based on Rational Functions (arXiv:0808.1431) (2008) [https://arxiv.org/abs/0808.1431](https://arxiv.org/abs/0808.1431)

[20] Meta. Prophet: Forecasting at Scale (2025) [https://github.com/meta/prophet](https://github.com/meta/prophet)

[21] Kubernetes Documentation. Horizontal Pod Autoscaling (2025) [https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)

[22] Prometheus Documentation. PromQL Query Functions (2025) [https://prometheus.io/docs/prometheus/latest/querying/functions/](https://prometheus.io/docs/prometheus/latest/querying/functions/)

[23] Slack Engineering. Slack's Outage on January 4th 2021 (2021) [https://slack.engineering/slacks-outage-on-january-4th-2021/](https://slack.engineering/slacks-outage-on-january-4th-2021/)

[24] Amazon Web Services. Summary of the Amazon Kinesis Event in the Northern Virginia (US-EAST-1) Region (2020) [https://aws.amazon.com/message/11201/](https://aws.amazon.com/message/11201/)

[25] Google Cloud Blog. Bringing Pokémon GO to life on Google Cloud (2016) [https://cloud.google.com/blog/products/containers-kubernetes/bringing-pokemon-go-to-life-on-google-cloud](https://cloud.google.com/blog/products/containers-kubernetes/bringing-pokemon-go-to-life-on-google-cloud)

---

上一篇：[PLT-12｜多集群平台｜内部开发者平台（IDP）的可靠性边界：黄金路径抽象泄漏、模板升级爆炸与自助护栏](./12-internal-developer-platform-golden-paths.md) · [目录](./README.md) · 下一篇：[PLT-14｜容量与经济性｜全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md)
