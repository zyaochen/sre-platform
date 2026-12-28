# PLT-22｜索引｜平台工程可靠性算术速查：爆炸半径、镜像分发、容量冗余与冷启动公式

[上一篇：PLT-21｜索引｜平台工程 Runbook 总表与公开事故案例库](21-platform-runbook-index.md) ｜ [目录](README.md)

> 平台工程方案评审常在非线性瓶颈上失准：状态锁利用率过 72% 后排队陡升、中心镜像直拉呈线性恶化、跨 AZ 转发税与全冷缓存回源放大往往超出直觉一个数量级。本篇将全书 22 篇正文（`PLT-01..20` 与 `PLT-23..24`）定量模型收束为 5 组共 32 个可执行子命令，封装于纯 Python 标准库脚本 `tools/arith.py` 并可经 `run <NN|all>` 直调 `calc/01..20.py` 与 `calc/23..24.py`，逐式给出数学表达、适用边界、实跑输出与敏感性对照。

## 核心结论

- **声明式基础设施受限于服务端令牌桶与锁排队**：3,000 资源刷新在 20 req/s 桶下需 867.2 s（14.45 min），并发从 10 调至 50 仅省 1.0 s[[1]](https://developer.hashicorp.com/terraform/cli/commands/plan)[[2]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。持锁 18.07 min 在 2.4 次/h 排队 29.45 min，切至 3.0 min 降至 0.26 min[[3]](https://developer.hashicorp.com/terraform/language/state/locking)；三层误删防线将共因 MTBF 从 5.0 年推至 2,222.2 年[[4]](https://www.openpolicyagent.org/docs/terraform)。
- **交付自依赖与拉取风暴决定止损边界**：6 环节 99.9% 串行 CI/CD 年停 3,145.7 min[[5]](https://sre.google/sre-book/embracing-risk/)；99.99% 年度预算 52.56 min，Break-Glass 8 min 占 15.22%，受阻 CI 66 min 占 125.57%[[6]](https://sre.google/workbook/implementing-slos/)。500 节点拉 2.0 GiB 镜像中心需 16.84 min，P2P 9 跳仅 18.2 s（55.5 倍）[[7]](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)[[8]](https://d7y.io/docs/next/)；三波同步把 200 集群坏变更波及降 93.9%[[9]](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Progressive-Syncs/)。
- **多集群受五道硬边界与有状态约束**：80% 水位与 ≤10% 损失需 10 Cells[[10]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html)；`/16` 配 `/24` 硬顶 256 节点（254 IP/节点）[[11]](https://kubernetes.io/docs/setup/best-practices/cluster-large/)；500 节点并发 10 排空需 400.0 min（6.67 h）[[12]](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)；APF 600 席借 20% 封顶 120 席[[13]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)；3.0x 超卖令 OOM 概率飙至 8.1688%[[14]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)；8 TB Local PV 3 副本限速重建 11.11 h 使百群年失多数派率升至 14.28%，5 副本降至 0.0030%，2 TB 快照真实 RTO 从 204.33 min 借 FSR+1 h 压至 14.75 min。
- **多区冗余与 FinOps 有精确拐点**：N+1 开销 $`1/(M-1)`$ 由 2 AZ 的 100.00% 降至 3 AZ 50.00%、6 AZ 20.00%[[15]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；AWS `/22` 子网余 1,019 IP，30 Pod/节点撑 32 节点[[16]](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)。100 Gbps 66.67% 跨区月耗 432,022 USD，亲和压至 5% 仅 32,400 USD[[17]](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)；40% 折扣报童最优覆盖 40.0%[[18]](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)。
- **混沌校验机制、冷缓存与迁移退服守住底线**：99.95% 月预算下 5% 流量 60 s 中止仅耗 3.00 s（0.231%）[[19]](https://principlesofchaos.org/)；1 条 99.5% 弱同步依赖年增 2,626.7 min 停机；95%/98% 冷缓存放大源库 20.00x/50.00x[[20]](https://aws.amazon.com/builders-library/caching-challenges-and-strategies/)；500 TB 在线迁移在 $`\rho=0.20`$ 下 86.81 h 收敛、$`\rho=0.90`$ 放大至 694.44 h，退服长尾拖延 6 个月会把 Day 0 回本从 14.5 个月推迟到 38.5 个月。

## 第 1 章 · 平台工程算术体系与工具用法

平台工程横跨声明式基础设施、交付链路、多集群编排、容量经济与灾难冷启动五层。评审失准常源于用线性均值估算非线性瓶颈：令牌桶耗尽后的重试退避、趋近 1 的锁排队、幂次衰减的串行可用性、跨 AZ 转发税、$`1/(1-h)`$ 冷缓存冲击以及迁移追平的 $`1/(1-\rho)`$ 发散。全书将 22 篇正文核心模型收束在纯 Python 标准库脚本 `tools/arith.py` 中，提供单公式子命令（32 个）、章节完整仿真委托 `run <NN|all>`（执行 `calc/01..20.py` 与 `calc/23..24.py`）与内置回归自检 `--selftest`。

![五组 32 个公式子命令覆盖平台工程全栈可靠性算术](assets/22-platform-arithmetic/fig-01.svg)

```text
$ python3 tools/arith.py --selftest
arith.py selftest OK (32 formulas + chapter runner)
```

| 阶段 | 正文篇目 | 封装子命令（共 32 个） |
|---|---|---|
| 1 · 声明式基础设施 | [PLT-01](./01-iac-state-blast-radius.md)–[PLT-04](./04-immutable-infra-image-factory.md) | `state_plan` `lock_queue` `blast_ccf` `drift_risk` `crd_poll` `image_wave` |
| 2 · 交付与自依赖 | [PLT-05](./05-cicd-pipeline-resilience.md)–[PLT-08](./08-break-glass-emergency-delivery.md) | `pipeline_avail` `rollback_budget` `pull_storm` `gitops_poll` `wave_blast` `breakglass_slo` |
| 3 · 多集群平台 | [PLT-09](./09-multi-cluster-fleet-architecture.md)–[PLT-12](./12-internal-developer-platform-golden-paths.md)、[PLT-24](./24-stateful-workloads-k8s-operators-local-pv.md) | `cell_count` `cidr_nodes` `upgrade_drain` `apf_seats` `mem_overcommit` `template_blast` `pv_rebuild_quorum` `snapshot_rto` |
| 4 · 容量与经济性 | [PLT-13](./13-capacity-modeling-demand-forecast.md)–[PLT-16](./16-cloud-finops-unit-economics.md) | `az_redundancy` `cap_stock` `drain_stress` `subnet_pods` `fallback_avail` `cross_az_cost` `newsvendor_ri` |
| 5 · 混沌与冷启动 | [PLT-17](./17-chaos-engineering-game-days.md)–[PLT-20](./20-regional-cold-start-bootstrap.md)、[PLT-23](./23-large-scale-migration-decommissioning.md) | `chaos_budget` `static_stab` `cold_cache` `mig_catchup` `overlap_payback` |

统一单位与记法：镜像容量用二进制 `GiB`（$`1024^3\text{ B}`$），链路带宽用十进制 `Gbps`，云账单流量用十进制 `GB`/`TB`（`pull_storm` 自动换算防 7.37% 口径差）。年度 SLO 按 365 天（$`525,600\text{ min}`$），月度 SLO 与跨区费用按 30 天（$`43,200\text{ min}`$）[[6]](https://sre.google/workbook/implementing-slos/)；行内数学严格用 `$`...`$`，块级公式用 `$$ ... $$`。

## 第 2 章 · 阶段 1 公式速查：声明式基础设施（PLT-01..04）

本阶段由六个算术量锚定：刷新限流、锁排队、共因误删、漂移滞留、控制器轮询与基础镜像波次。

### 2.1 IaC 状态刷新耗时（`state_plan`）

$$C_{\text{api}} = N k, \qquad T_{\text{plan}} = \frac{\min(C_{\text{api}}, B)}{P / \text{RTT}} + \frac{\max(0, C_{\text{api}} - B)}{R}(1 + \alpha) + (3.0 + 0.01 N)$$

物理含义：$`N`$ 个托管资源每次 `plan` 触发 $`k`$ 次只读云 API，前 $`B`$ 次走突发并发 $`P/\text{RTT}`$，超额调用受限于云端令牌桶补充速率 $`R`$（req/s）并叠加 $`\alpha`$ 退避税，加上本地图遍历开销 $`3.0+0.01N`$ s[[1]](https://developer.hashicorp.com/terraform/cli/commands/plan)[[2]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)（详见 [PLT-01](./01-iac-state-blast-radius.md)）。

适用边界与失效条件：适用于单账户共享读令牌桶的全量刷新；多条 CI 流水线并发刷同一账户时会瓜分 $`R`$ 导致耗时倍增，启用 `-refresh=false` 或跨独立令牌桶则耗时更低。

```text
$ python3 tools/arith.py state_plan 3000 4 100 20 0.40 10 0.12
api_calls=12,000, plan=867.2 s (14.45 min)
```

| 场景 | $`N`$ | 并发 $`P`$ | API 调用 | Plan 耗时 |
|---|---|---|---|---|
| 切分小状态（推荐） | 300 | 10 | 1,200 | 84.2 s (1.40 min) |
| 中等状态 | 1,000 | 10 | 4,000 | 287.2 s (4.79 min) |
| 单体基线 | 3,000 | 10 | 12,000 | 867.2 s (14.45 min) |
| 仅调高 `-parallelism` | 3,000 | 50 | 12,000 | 866.2 s (14.44 min) |
| 巨型单体 | 5,000 | 10 | 20,000 | 1,447.2 s (24.12 min) |

把并发度从 10 提到 50 仅省 1.0 s，因 99.17% 的调用卡在 20 req/s 服务端补充速率；切分至 300 资源可将刷新缩短 10.3 倍至 1.40 min。

### 2.2 状态锁 M/G/1 排队等待（`lock_queue`）

$$\rho = \lambda \cdot \frac{S}{60}, \qquad W_q = \frac{\rho S}{1 - \rho}\cdot\frac{1 + C_s^2}{2}, \qquad T_{\text{lead}} = W_q + S$$

物理含义：Pollaczek-Khinchine 公式刻画单一远端状态锁（S3 条件写或 DynamoDB 锁表）的排队延迟[[3]](https://developer.hashicorp.com/terraform/language/state/locking)。变更到达率 $`\lambda`$（次/h）、平均持锁 $`S`$（min）、服务时间变异系数 $`C_s`$；$`\rho \ge 1`$ 时队列发散返回 `inf`（详见 [PLT-01](./01-iac-state-blast-radius.md)）。

适用边界与失效条件：假定泊松独立到达且无锁抢占；发版窗口批量合入 PR 或误用 `force-unlock` 会放大真实等待与状态损坏风险。

```text
$ python3 tools/arith.py lock_queue 18.07 2.4 0.5
rho=0.7228, wait=29.45 min, total_lead=47.52 min
```

![状态锁利用率过 72% 后排队时间陡升至 105.7 分钟](assets/22-platform-arithmetic/fig-02.svg)

| 场景 | 持锁 $`S`$ (min) | 到达 $`\lambda`$ (/h) | $`C_s`$ | 利用率 $`\rho`$ | 等待 $`W_q`$ (min) | 总交付 (min) |
|---|---|---|---|---|---|---|
| 单体低/中峰 | 18.07 | 1.0 / 1.5 / 2.0 | 0.5 | 0.3012 / 0.4518 / 0.6023 | 4.87 / 9.31 / 17.11 | 22.94 / 27.38 / 35.18 |
| 单体基线 | 18.07 | 2.4 | 0.5 | 0.7228 | 29.45 | 47.52 |
| 高方差审批 | 18.07 | 2.4 | 1.0 | 0.7228 | 47.12 | 65.19 |
| 趋近饱和 / 崩溃 | 18.07 | 2.7 / 3.0 | 0.5 | 0.8132 / 0.9035 | 49.15 / 105.74 | 67.22 / 123.81 |
| 切分后小状态 | 3.00 | 2.4 / 3.0 | 0.5 | 0.1200 / 0.1500 | 0.26 / 0.33 | 3.26 / 3.33 |

$`\rho`$ 由 0.7228 升至 0.9035，排队从 29.45 min 陡升至 105.74 min；切分后持锁 3.0 min，在 1.0/1.5/2.0/2.4/2.7/3.0 次/h 下等待仅 0.10/0.15/0.21/0.26/0.29/0.33 min。

### 2.3 共因全局误删频率与 MTBF（`blast_ccf`）

$$\lambda_{\text{global}} = (N_{\text{chg}} p_{\text{def}})\,\beta\,(1-c_{\text{canary}})(1-c_{\text{opa}})(1-c_{\text{cloud}}), \qquad P_{\text{yr}} = 1 - e^{-\lambda_{\text{global}}}, \qquad \text{MTBF} = \frac{1}{\lambda_{\text{global}}}$$

物理含义：用共因失效 $`\beta`$ 因子模型量化破坏性变更突破区域隔离并穿透金丝雀、OPA 策略[[4]](https://www.openpolicyagent.org/docs/terraform)与云端删除保护三层防线的年度全局误删率（详见 [PLT-01](./01-iac-state-blast-radius.md)）。

适用边界与失效条件：要求三层防线权限与配置源严格独立；若同一自动化角色可绕过 OPA 覆盖并解除云端禁删，各层失效正相关，实际 MTBF 会明显缩水。

```text
$ python3 tools/arith.py blast_ccf 500 0.002 0.20 0.85 0.85 0.90
raw=1.000/yr, global=0.00045/yr, P_yr=0.045%, MTBF=2222.2 yr
```

![三层误删防线将共因全局误删 MTBF 推高至 2222 年](assets/22-platform-arithmetic/fig-03.svg)

| 防护组合 | $`\beta`$ | 拦截率 (金丝雀/OPA/云) | 全局失效率 (/yr) | 年度概率 | MTBF (年) |
|---|---|---|---|---|---|
| 无防线 | 0.20 | 0 / 0 / 0 | 0.20000 | 18.127% | 5.0 |
| 仅金丝雀 | 0.20 | 0.85 / 0 / 0 | 0.03000 | 2.955% | 33.3 |
| 金丝雀 + OPA | 0.20 | 0.85 / 0.85 / 0 | 0.00450 | 0.449% | 222.2 |
| 三层完整防线（基线） | 0.20 | 0.85 / 0.85 / 0.90 | 0.00045 | 0.045% | 2,222.2 |
| 高共享耦合模块 | 0.50 | 0.85 / 0.85 / 0.90 | 0.00113 | 0.112% | 888.9 |

仅靠区域隔离在 $`\beta=0.20`$ 下 MTBF 仅 5.0 年；逐层叠加三道独立屏障后拉高 444 倍至 2,222.2 年。

### 2.4 配置漂移潜伏概率与驻留时间（`drift_risk`）

$$P(\text{drift}) = 1 - e^{-\lambda T_c}, \qquad E[\text{dwell}] = \frac{T_c}{2}$$

物理含义：人工 ClickOps 以泊松速率 $`\lambda`$（次/h）产生漂移、巡检周期为 $`T_c`$（h）时，周期末存在未检出漂移的概率及平均暴露驻留时长（详见 [PLT-02](./02-config-drift-reconciliation.md)）。

适用边界与失效条件：适用于常态零散修改；事故急救期突发批量改配不符合齐次泊松，需改用云审计事件流近实时触发。

```text
$ python3 tools/arith.py drift_risk 0.1 168
P(drift)=100.00%, mean_dwell=84.0 h
```

| 巡检策略 | 漂移率 $`\lambda`$ (/h) | 周期 $`T_c`$ (h) | 周期末漂移概率 | 平均驻留 (h) |
|---|---|---|---|---|
| 按周巡检（基线） | 0.10 | 168 | 100.00% | 84.0 |
| 按日 / 每 6 h / 每 1 h | 0.10 | 24 / 6 / 1 | 90.93% / 45.12% / 9.52% | 12.0 / 3.0 / 0.5 |
| 收紧控制台 + 日检 | 0.02 | 24 | 38.12% | 12.0 |

### 2.5 声明式云资源控制器轮询 QPS（`crd_poll`）

$$\text{QPS}_{\text{poll}} = \frac{M}{T_{\text{poll}}}, \qquad U_{\text{quota}} = \frac{\text{QPS}_{\text{poll}}}{Q_{\text{limit}}}$$

物理含义：Crossplane / ACK 托管 $`M`$ 个外部资源按 $`T_{\text{poll}}`$（s）周期轮询的稳态读速率与云账户 API 持续配额 $`Q_{\text{limit}}`$（如 AWS RDS 12 req/s[[21]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html)）之比[[22]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)（详见 [PLT-03](./03-kubernetes-operators-crossplane.md)）。

适用边界与失效条件：不含控制器重启全量 Relist 突发及与其他工具共享账户的竞争，稳态 $`U_{\text{quota}}`$ 应严控在 40% 以内。

```text
$ python3 tools/arith.py crd_poll 2000 60 12
poll_QPS=33.33 req/s, quota_util=277.8%
```

| 场景 | 资源 $`M`$ | 间隔 (s) | 配额 (req/s) | 稳态 QPS | 配额占比 |
|---|---|---|---|---|---|
| 默认 60 s 轮询（基线） | 2,000 | 60 | 12 | 33.33 | 277.8% |
| 放宽至 300 s / 600 s | 2,000 | 300 / 600 | 12 | 6.67 / 3.33 | 55.6% / 27.8% |
| 拆账户 500 资源 | 500 | 60 | 12 | 8.33 | 69.4% |
| 单账户扩至 5,000 资源 | 5,000 | 300 | 12 | 16.67 | 138.9% |

### 2.6 不可变基础镜像滚动波次窗口（`image_wave`）

$$W = \left\lceil \frac{N}{B} \right\rceil, \qquad T_{\text{total}} = W \cdot (T_{\text{verify}} + T_{\text{boot}})$$

物理含义：$`N`$ 台节点按每波 $`B`$ 台替换为 Golden Image，每波耗时为启动就绪 $`T_{\text{boot}}`$（默认 5.0 min）加健康观测 $`T_{\text{verify}}`$（详见 [PLT-04](./04-immutable-infra-image-factory.md)）。

适用边界与失效条件：假定等宽批大小、无回滚且云库存充足；指数递增波次与 CVE 暴露时长见 `run 04`。

```text
$ python3 tools/arith.py image_wave 1000 50 15
waves=20, total=400.0 min (6.67 h)
```

| 场景 | 节点 $`N`$ | 批大小 $`B`$ | 观测窗 (min) | 波次 $`W`$ | 总耗时 |
|---|---|---|---|---|---|
| 5% 等宽保守滚动（基线） | 1,000 | 50 | 15 | 20 | 400.0 min (6.67 h) |
| 10% / 20% 提速滚动 | 1,000 | 100 / 200 | 15 | 10 / 5 | 200.0 min (3.33 h) / 100.0 min (1.67 h) |
| 30 min 严密观测 | 1,000 | 50 | 30 | 20 | 700.0 min (11.67 h) |

## 第 3 章 · 阶段 2 公式速查：交付与自依赖（PLT-05..08）

故障止损受限于交付链路的六个算术量：串行 CI/CD 衰减、重建 vs 不可变回滚、拉取风暴、GitOps 轮询、波次爆炸与破窗收益。

### 3.1 串行 CI/CD 流水线联合可用性（`pipeline_avail`）

$$A_{\text{joint}} = A_{\text{stage}}^{\,k}, \qquad D_{\text{yr}} = (1 - A_{\text{joint}}) \times 525,600\text{ min}$$

物理含义：常规发布强依赖 $`k`$ 个串行环节（Git、SSO/IAM、CI Runner、制品库、扫描签名、CD 控制器），各环节独立可用性为 $`A_{\text{stage}}`$ 时的联合可用性与年度不可发布分钟数[[5]](https://sre.google/sre-book/embracing-risk/)（详见 [PLT-05](./05-cicd-pipeline-resilience.md)）。

适用边界与失效条件：独立失效仅是乐观基线；若流水线部署在受损生产集群内部（控制面自依赖），故障期条件不可用概率会远高于稳态均值。

```text
$ python3 tools/arith.py pipeline_avail 6 0.999
joint_avail=99.4015%, annual_downtime=3145.7 min
```

| 场景 | 环节 $`k`$ | 单环节可用性 | 联合可用性 | 年不可发布 (min) |
|---|---|---|---|---|
| 弱环节链路 | 6 | 0.9950 | 97.0373% | 15,572.2 |
| 典型 6 环节（基线） | 6 | 0.9990 | 99.4015% | 3,145.7 |
| 10 环节过载检查 | 10 | 0.9990 | 99.0045% | 5,232.4 |
| 3 环节精简回滚路径 | 3 | 0.9990 | 99.7003% | 1,575.2 |
| 四个九强化流水线 | 6 | 0.9999 | 99.9400% | 315.3 |

### 3.2 重建回滚 vs 不可变回滚预算占比（`rollback_budget`）

$$B_{\text{yr}} = \left(1 - \frac{\text{SLO}\%}{100}\right)\times 525,600, \qquad \text{Burn}_{\text{reb}} = \frac{T_{\text{reb}}}{B_{\text{yr}}}, \qquad \text{Burn}_{\text{imm}} = \frac{T_{\text{imm}}}{B_{\text{yr}}}$$

物理含义：对比 `git revert` 重编打包（$`T_{\text{reb}}`$）与直接切回已签名不可变 Digest（$`T_{\text{imm}}`$）对年度错误预算的占用[[6]](https://sre.google/workbook/implementing-slos/)（详见 [PLT-05](./05-cicd-pipeline-resilience.md)）。

适用边界与失效条件：按全量中断计；若重编时上游包仓库同步故障，$`T_{\text{reb}}`$ 将无界拉长。

```text
$ python3 tools/arith.py rollback_budget 25 2 99.95
annual_budget=262.80 min, rebuild=9.51%, immutable_rollback=0.76%
```

| 场景 | 重建 / 不可变 (min) | 年度 SLO | 年度预算 (min) | 重建占比 | 不可变占比 |
|---|---|---|---|---|---|
| 99.95% 核心服务（基线） | 25 / 2 | 99.95% | 262.80 | 9.51% | 0.76% |
| 99.99% 极核心服务 | 25 / 2 | 99.99% | 52.56 | 47.56% | 3.81% |
| 45 min 重型重编 | 45 / 2 | 99.95% | 262.80 | 17.12% | 0.76% |

### 3.3 大规模镜像拉取风暴：中心仓库 vs P2P 树（`pull_storm`）

$$S_{\text{Gb}} = S_{\text{GiB}} \cdot \frac{1024^3 \cdot 8}{10^9}, \qquad T_{\text{central}} = \frac{N S_{\text{Gb}}}{\text{BW}_c \eta}, \qquad T_{\text{p2p}} = \lceil \log_2 N \rceil \cdot \frac{S_{\text{Gb}}}{\text{BW}_{\text{node}} \eta}$$

物理含义：$`N`$ 台节点并发拉取 $`S_{\text{GiB}}`$ 镜像时，中心 OCI Registry 受统一出口 $`\text{BW}_c`$ 制约呈 $`O(N)`$ 线性恶化[[7]](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)；Dragonfly 等 P2P 树按节点带宽 $`\text{BW}_{\text{node}}`$（默认 10 Gbps）扩散仅需 $`\lceil \log_2 N \rceil`$ 跳，呈 $`O(\log_2 N)`$ 增长[[8]](https://d7y.io/docs/next/)（详见 [PLT-06](./06-artifact-registry-image-distribution.md)）。

适用边界与失效条件：$`T_{\text{p2p}}`$ 为整包逐跳上界（分片流水线更快），未计入层解压 CPU/磁盘 I/O 及中心 429 退避雪崩。

```text
$ python3 tools/arith.py pull_storm 500 2.0 10 0.85
total_vol=1,000.0 GiB, central=1010.6 s (16.84 min), p2p_hops=9, p2p_bound=18.2 s
```

![500 节点直拉耗时 16.84 分，P2P 树压至 18.2 秒](assets/22-platform-arithmetic/fig-04.svg)

| 场景 | 节点 $`N`$ | 镜像 (GiB) | 中心 (Gbps) | 总流量 (GiB) | 中心耗时 | P2P 跳数 / 下界 |
|---|---|---|---|---|---|---|
| 200 节点扩容 | 200 | 2.0 | 10 | 400.0 | 404.2 s (6.74 min) | 8 跳 / 16.2 s |
| 500 节点基线 | 500 | 2.0 | 10 | 1,000.0 | 1,010.6 s (16.84 min) | 9 跳 / 18.2 s |
| 1,000 节点全量升级 | 1,000 | 2.0 | 10 | 2,000.0 | 2,021.2 s (33.69 min) | 10 跳 / 20.2 s |
| 中心扩至 40 Gbps | 500 | 2.0 | 40 | 1,000.0 | 252.6 s (4.21 min) | 9 跳 / 18.2 s |
| 镜像瘦身至 0.4 GiB | 500 | 0.4 | 10 | 200.0 | 202.1 s (3.37 min) | 9 跳 / 3.6 s |

500 节点基线下 P2P 比 10 Gbps 中心直拉提速 55.5 倍（1,010.6 s vs 18.2 s）；扩至 1,000 节点中心翻倍到 33.69 min，P2P 仅多 1 跳至 20.2 s。

### 3.4 GitOps 控制器稳态轮询 QPS（`gitops_poll`）

$$\text{QPS}_{\text{git}} = \frac{A}{T_{\text{reconcile}}}, \qquad \text{Calls/h} = \text{QPS}_{\text{git}} \times 3600$$

物理含义：Argo CD 对 $`A`$ 个 Application 按默认 180 s 轮询 Git 产生的稳态 QPS 与每小时调用量[[23]](https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/)（详见 [PLT-07](./07-gitops-at-scale.md)）。

适用边界与失效条件：同仓同分支命中 repo-server 缓存时远端 Git 压力更低；多仓分散或无 Webhook 时极易触发 Git API 限流。

```text
$ python3 tools/arith.py gitops_poll 2000 180
poll_QPS=11.11 req/s, calls_per_hour=40,000
```

| 场景 | Application $`A`$ | 间隔 (s) | 稳态 QPS | 每小时调用 |
|---|---|---|---|---|
| 默认配置（基线） | 2,000 | 180 | 11.11 | 40,000 |
| 激进 60 s 轮询 | 2,000 | 60 | 33.33 | 120,000 |
| Webhook + 600 s 备用保障 | 2,000 | 600 | 3.33 | 12,000 |
| 5,000 应用大型舰队 | 5,000 | 180 | 27.78 | 100,000 |

### 3.5 三波渐进同步期望爆炸面积（`wave_blast`）

$$E_{\text{global}} = p N, \qquad E_{\text{prog}} = p\Big[c w_1 + (1-c)c(w_1+w_2) + (1-c)^2 N\Big]$$

物理含义：Argo CD ApplicationSet Progressive Syncs 分三波（$`w_1`$ → $`w_2`$ → 余量）推送配置，前两波校验机制独立捕获率为 $`c`$ 时对缺陷率 $`p`$ 坏变更期望波及集群数的削减[[9]](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Progressive-Syncs/)（详见 [PLT-07](./07-gitops-at-scale.md)）。

适用边界与失效条件：要求首批具备代表性流量且波间烘焙长于故障潜伏期；慢泄漏类缺陷会令 $`c \to 0`$。

```text
$ python3 tools/arith.py wave_blast 200 1 20 0.01 0.80
global_E=2.00 clusters, progressive_E=0.12 clusters, reduction=93.9%
```

![三波渐进同步将 200 集群坏变更期望波及削减 93.9%](assets/22-platform-arithmetic/fig-05.svg)

| 场景 | 集群 $`N`$ | 波次 ($`w_1,w_2`$) | 捕获率 $`c`$ | 全局期望 | 渐进期望 | 削减比例 |
|---|---|---|---|---|---|---|
| 弱校验机制 50% | 200 | 1, 20 | 0.50 | 2.00 | 0.56 | 72.1% |
| 标准三波（基线） | 200 | 1, 20 | 0.80 | 2.00 | 0.12 | 93.9% |
| 强自动金丝雀 90% | 200 | 1, 20 | 0.90 | 2.00 | 0.05 | 97.6% |
| 300 集群三区域 | 300 | 1, 30 | 0.80 | 3.00 | 0.18 | 94.1% |

### 3.6 Break-Glass 破窗旁路预算收益（`breakglass_slo`）

$$\text{Burn}_{\text{bg}} = \frac{T_{\text{bg}}}{B_{\text{yr}}}, \qquad \text{Burn}_{\text{blk}} = \frac{T_{\text{blk}}}{B_{\text{yr}}}$$

物理含义：当 CI/CD 与生产同船受损时，对比启用预演练的 Break-Glass 离线旁路（$`T_{\text{bg}}`$）与等待修复 CI（$`T_{\text{blk}}`$）占年度预算 $`B_{\text{yr}}`$ 的比例[[6]](https://sre.google/workbook/implementing-slos/)（详见 [PLT-08](./08-break-glass-emergency-delivery.md)）。

适用边界与失效条件：前提是破窗凭据定期轮换演练且事后有状态回填；未经演练的破窗工具反而可能放大事故。

```text
$ python3 tools/arith.py breakglass_slo 8 66 99.99
annual_budget=52.56 min, breakglass=15.22%, blocked_CI=125.57%
```

| 场景 | 破窗 / 阻塞 CI (min) | 年度 SLO | 年度预算 (min) | 破窗占比 | 阻塞 CI 占比 |
|---|---|---|---|---|---|
| 99.99% 极核心（基线） | 8 / 66 | 99.99% | 52.56 | 15.22% | 125.57% |
| 99.95% 常规核心 | 8 / 66 | 99.95% | 262.80 | 3.04% | 25.11% |
| 5 min 极速破窗 vs 2 h 阻塞 | 5 / 120 | 99.99% | 52.56 | 9.51% | 228.31% |

## 第 4 章 · 阶段 3 公式速查：多集群平台（PLT-09..12, 24）

本阶段八个公式给出多集群平台不可逾越的五道硬红线、模板治理收益，以及有状态 Local PV 重建与 CSI 快照恢复 RTO 算术。

![五道硬算术红线约束多集群规模、排空窗口与租户隔离](assets/22-platform-arithmetic/fig-06.svg)

### 4.1 最小 Cell 集群切分数量（`cell_count`）

$$N_{\text{loss}} = \left\lceil \frac{1}{f_{\text{max}}} \right\rceil, \qquad N_{N-1} = \left\lceil \frac{1}{1 - U_{\text{max}}} \right\rceil, \qquad N_{\text{rec}} = \max(N_{\text{loss}}, N_{N-1})$$

物理含义：同时满足单 Cell 故障最大损失比例 $`\le f_{\text{max}}`$ 以及失一 Cell 后余下 $`N-1`$ 个 Cell 不超安全利用率上限 $`U_{\text{max}}`$ 的最小对等 Cell 数[[10]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html)（详见 [PLT-09](./09-multi-cluster-fleet-architecture.md)）。

适用边界与失效条件：假定各 Cell 流量均等且路由可快速均摊；存在头部大租户偏斜或需 N-2 容灾时须提高切分数。

```text
$ python3 tools/arith.py cell_count 0.80 0.10
min_for_loss=10, min_for_N-1=6, recommended_cells=10
```

| 场景 | 上限 $`U_{\text{max}}`$ | 最大损失 $`f_{\text{max}}`$ | $`N_{\text{loss}}`$ | $`N_{N-1}`$ | 建议 Cells |
|---|---|---|---|---|---|
| 严控 10% 损失（基线） | 0.80 | 0.10 | 10 | 6 | 10 |
| 允许 20% 损失 | 0.80 | 0.20 | 5 | 6 | 6 |
| 90% 紧绷水位 | 0.90 | 0.20 | 5 | 11 | 11 |
| 5% 极严爆炸半径 | 0.75 | 0.05 | 20 | 4 | 20 |

### 4.2 VPC 与节点 Pod CIDR 最大节点数（`cidr_nodes`）

$$N_{\text{max}} = 2^{\text{prefix}_{\text{node}} - \text{prefix}_{\text{vpc}}}, \qquad \text{IPs}_{\text{pod/node}} = 2^{32 - \text{prefix}_{\text{node}}} - 2$$

物理含义：静态为每节点划分 `/node_prefix` Pod 网段时，集群总网段 `/vpc_prefix` 所锁死的最大节点数与单节点可用 Pod IP（扣网络号与广播地址 2 个）[[11]](https://kubernetes.io/docs/setup/best-practices/cluster-large/)（详见 [PLT-09](./09-multi-cluster-fleet-architecture.md)）。

适用边界与失效条件：适用于节点独占 CIDR 块模式；AWS VPC CNI 直接从子网池分配 IP 请用第 5.4 节 `subnet_pods`。

```text
$ python3 tools/arith.py cidr_nodes 16 24
max_nodes=256, usable_pod_IPs_per_node=254
```

| 集群网段 | 节点掩码 | 最大节点数 | 单节点可用 Pod IP |
|---|---|---|---|
| /16（基线） | /24 | 256 | 254 |
| /16 | /25 | 512 | 126 |
| /16 | /26 | 1,024 | 62 |
| /14 | /24 | 1,024 | 254 |

### 4.3 原地滚动升级排空窗口（`upgrade_drain`）

$$B = \left\lceil \frac{N}{K} \right\rceil, \qquad T_{\text{total}} = B \cdot T_{\text{drain}}$$

物理含义：$`N`$ 台节点按每批 `maxUnavailable` = $`K`$ 串行排空升级，每批耗时 $`T_{\text{drain}}`$ 分钟的总变更窗口[[12]](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)（详见 [PLT-10](./10-k8s-fleet-upgrades-lifecycle.md)）。

适用边界与失效条件：假定无误配 `maxUnavailable: 0` PDB 死锁；存在阻塞 PDB 时窗口趋于无穷，需改用蓝绿新节点池切换。

```text
$ python3 tools/arith.py upgrade_drain 500 10 8
batches=50, total=400.0 min (6.67 h)
```

| 场景 | 节点 $`N`$ | 并发 $`K`$ | 单批 (min) | 批数 $`B`$ | 总耗时 |
|---|---|---|---|---|---|
| 2% 并发（基线） | 500 | 10 | 8 | 50 | 400.0 min (6.67 h) |
| 5% 提速 / 1% 保守 | 500 | 25 / 5 | 8 | 20 / 100 | 160.0 min (2.67 h) / 800.0 min (13.33 h) |
| 慢排空（20 min/批） | 500 | 10 | 20 | 50 | 1,000.0 min (16.67 h) |

### 4.4 APF 优先级并发席位与借用上限（`apf_seats`）

$$S_{\text{max}} = \min\big(S_{\text{total}},\; \text{round}(S_{\text{nom}}(1+b))\big), \qquad S_{\text{prot}} = S_{\text{total}} - S_{\text{max}}$$

物理含义：`kube-apiserver` 总并发席位 $`S_{\text{total}}`$（默认 600）下，单租户标称席位 $`S_{\text{nom}}`$ 配 `borrowingLimitPercent` = $`b`$ 后的最高可占席位与留给系统/他租户的保底席位[[13]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)（详见 [PLT-11](./11-multi-tenancy-noisy-neighbors.md)）。

适用边界与失效条件：APF 只限并发请求数，不防超大 `List` 序列化内存 OOM；不显式设 $`b`$ 时默认可借光全部空闲席位。

```text
$ python3 tools/arith.py apf_seats 600 100 0.20
nominal=100, max_with_borrow=120, protected_other=480
```

| 场景 | 总席位 | 标称席位 | 借用 $`b`$ | 最大可占 | 保底其他 |
|---|---|---|---|---|---|
| 严控 20% 借用（基线） | 600 | 100 | 0.20 | 120 | 480 |
| 放宽 50% / 100% | 600 | 100 | 0.50 / 1.00 | 150 / 200 | 450 / 400 |
| 禁止借用硬隔离 | 600 | 60 | 0.00 | 60 | 540 |

### 4.5 多租户节点内存超卖 OOM 概率（`mem_overcommit`）

$$k_{\text{crit}} = \max\left(1,\left\lceil\frac{m}{r}\right\rceil\right), \qquad P_{\text{OOM}} = \sum_{j=k_{\text{crit}}}^{m}\binom{m}{j} p_{\text{peak}}^{\,j}(1-p_{\text{peak}})^{m-j}$$

物理含义：单节点以超卖比 $`r`$ 混部 $`m`$ 个租户、单租户冲峰概率 $`p_{\text{peak}} = 1 - p_{\text{below}}`$ 时，至少 $`k_{\text{crit}}`$ 个租户同时达峰触发不可压缩内存 OOM 的概率[[14]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)（详见 [PLT-11](./11-multi-tenancy-noisy-neighbors.md)）。

适用边界与失效条件：独立二项分布仅是乐观下界；整点任务或大促同步冲击具强正相关性，须用 `run 11` Beta-二项模型复核。

```text
$ python3 tools/arith.py mem_overcommit 1.5 0.95 16
peak_tenants_to_OOM>=11, node_OOM_prob=0.0000%
```

| 场景 | 超卖比 $`r`$ | 稳态 $`p_{\text{below}}`$ | 临界峰值租户 | 节点 OOM 概率 |
|---|---|---|---|---|
| 1.5x 保守（基线） | 1.5 | 0.95 | >= 11 | 0.0000% |
| 1.5x 常规活跃 / 高波动 | 1.5 | 0.80 / 0.70 | >= 11 | 0.0033% / 0.1566% |
| 2.0x / 2.5x 超卖 | 2.0 / 2.5 | 0.80 | >= 8 / >= 7 | 0.7004% / 2.6657% |
| 3.0x 危险超卖 | 3.0 | 0.80 | >= 6 | 8.1688% |

同样 80% 稳态概率下，超卖比从 1.5x 推至 3.0x 会把单节点 OOM 概率从 0.0033% 放大 2,475 倍至 8.1688%，工程红线应锁在 1.5x 内。

### 4.6 黄金路径模板升级爆炸半径（`template_blast`）

$$E_{\text{float}} = S p_{\text{def}}, \qquad E_{\text{pinned}} = p_{\text{def}}\big[c\cdot 1 + (1-c) S\big]$$

物理含义：共享 IDP 黄金路径模板服务 $`S`$ 个微服务，比较浮动引用 `main` 分支与锁定 SemVer + 单样板金丝雀（拦截率 $`c`$）的期望受波及服务数（详见 [PLT-12](./12-internal-developer-platform-golden-paths.md)）。

适用边界与失效条件：依赖样板服务覆盖真实生产配置路径且升级 Bot 分批限速；过简样板会让 $`c`$ 失真。

```text
$ python3 tools/arith.py template_blast 200 0.02 0.85
floating_E=4.00 svcs, pinned_canary_E=0.62 svcs, reduction=84.6%
```

| 场景 | 服务数 $`S`$ | 拦截率 $`c`$ | 浮动波及 | 锁版本+金丝雀 | 削减比例 |
|---|---|---|---|---|---|
| 弱拦截 50% | 200 | 0.50 | 4.00 svcs | 2.01 svcs | 49.7% |
| 标准基线 85% | 200 | 0.85 | 4.00 svcs | 0.62 svcs | 84.6% |
| 强拦截 95% | 200 | 0.95 | 4.00 svcs | 0.22 svcs | 94.5% |
| 500 服务大型 IDP | 500 | 0.85 | 10.00 svcs | 1.52 svcs | 84.8% |

### 4.7 Local PV 副本重建窗与舰队失多数派概率（`pv_rebuild_quorum`）

$$T_{\text{rebuild}} = \frac{D\cdot 10^6}{3600 B_{\text{rebuild}}}, \qquad P_{\text{ql}\mid\text{fail}}(R) = \sum_{k=f}^{R-1}\binom{R-1}{k} q^k(1-q)^{R-1-k}, \qquad P_{\text{fleet,yr}} = 1 - (1 - P_{\text{ql}\mid\text{fail}})^{N(R\cdot\text{AFR}+M)}$$

物理含义：Local NVMe 单副本容量 $`D`$（TB）按 $`B_{\text{rebuild}}`$（MB/s）重建时，$`R`$ 副本共识集群（容错 $`f=(R-1)/2`$）在单次重建窗及百群舰队年度维护周期内丧失法定人数的概率（详见 [PLT-24](./24-stateful-workloads-k8s-operators-local-pv.md) 与 `run 24`）。

```text
$ python3 tools/arith.py pv_rebuild_quorum 8.0 200 3 0.05 100 12
T_rebuild=11.11 h, P_ql_event=126.831 ppm, fleet_events=1215.0/yr, fleet_P_yr=14.2822%
$ python3 tools/arith.py pv_rebuild_quorum 8.0 200 5 0.05 100 12
T_rebuild=11.11 h, P_ql_event=0.024 ppm, fleet_events=1225.0/yr, fleet_P_yr=0.0030%
```

### 4.8 CSI 快照预热与 WAL 回放真实 RTO（`snapshot_rto`）

$$\text{RTO}_{\text{real}} = T_{\text{mv}} + \frac{D_{\text{snap}}\cdot 10^6}{60 B_{\text{hydrate}}} + \frac{\lambda_{\text{wal}}\cdot 3600 T_{\text{int}}}{60 B_{\text{replay}}}$$

物理含义：拆穿 30 s 建卷幻觉，量化快照卷顺序预热（`hydrate_mbs=0` 表示 EBS FSR 零拉块预热）与 WAL PITR 回放的真实 RTO（详见 [PLT-24](./24-stateful-workloads-k8s-operators-local-pv.md)）。

```text
$ python3 tools/arith.py snapshot_rto 2.0 250 6.0 15.0 80.0
hydrate=133.33 min, WAL=324.0 GB (67.50 min), total_RTO=204.33 min (3.41 h)
$ python3 tools/arith.py snapshot_rto 2.0 0 1.0 15.0 80.0
hydrate=0.00 min, WAL=54.0 GB (11.25 min), total_RTO=14.75 min (0.25 h)
```

## 第 5 章 · 阶段 4 与阶段 5 公式速查：容量经济性与混沌冷启动（PLT-13..20, 23）

阶段 4（7 式）刻画冗余、库存、撤离、子网、替代池、跨区税与报童覆盖；阶段 5（5 式）收束混沌校验机制、弱同步依赖、冷缓存放大，以及计划内大规模迁移追平窗口与双跑回本拐点。

### 5.1 多可用区 N+1 静态稳定冗余开销（`az_redundancy`）

$$\text{Overhead}_{N+1} = \frac{1}{M - 1}, \qquad U_{\text{normal}} = \frac{M - 1}{M} \qquad (M \ge 2)$$

物理含义：单 AZ 失联时不依赖控制面扩容（静态稳定）即可由余下 $`M-1`$ 个 AZ 完整接管峰值，常态需额外预置 $`1/(M-1)`$ 容量且单区水位严控在 $`(M-1)/M`$ 以内[[15]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)（详见 [PLT-13](./13-capacity-modeling-demand-forecast.md) 与 [PLT-18](./18-dependency-mapping-hidden-couplings.md)）。

适用边界与失效条件：要求跨 AZ 均摊且故障独立；超过 4–5 AZ 后计算冗余边际递减，但有状态副本同步开销上升。

```text
$ python3 tools/arith.py az_redundancy 3
N+1_overhead=50.00%, normal_cap_limit=66.67%
```

![2 至 6 个 AZ，N+1 冗余从 100% 降至 20%](assets/22-platform-arithmetic/fig-07.svg)

| 可用区 $`M`$ | 2 AZ | 3 AZ（基线） | 4 AZ | 5 AZ | 6 AZ |
|---|---|---|---|---|---|
| N+1 额外冗余开销 | 100.00% | 50.00% | 33.33% | 25.00% | 20.00% |
| 平时单区容量上限 | 50.00% | 66.67% | 75.00% | 80.00% | 83.33% |

### 5.2 交付提前期与统计安全库存（`cap_stock`）

$$D_{\text{proj}} = D_0 (1 + g)^L, \qquad S_{\text{safe}} = z \sigma \sqrt{L}, \qquad C_{\text{target}} = D_{\text{proj}} + S_{\text{safe}}$$

物理含义：面对 $`L`$ 个月供应链/预留交付提前期，目标容量由月复合增速 $`g`$ 外推峰值加上应对独立月预测标准差 $`\sigma`$ 的统计安全库存构成（正态临界值 $`z=1.96`$ 对应上侧 97.5%，$`z=2.33`$ 对应 99%[[24]](https://www.itl.nist.gov/div898/handbook/eda/section3/eda3671.htm)；详见 [PLT-13](./13-capacity-modeling-demand-forecast.md)）。

适用边界与失效条件：不含突发阶跃流量与季节性大促，大促活动须在 $`D_{\text{proj}}`$ 上单独叠加营销倍率。

```text
$ python3 tools/arith.py cap_stock 1000 0.05 3 120 1.96
projected_peak=1157.6, safety_stock=407.4, target_cap=1565.0
```

| 场景 | 月增速 $`g`$ | 提前期 $`L`$ (月) | $`z`$ | 预测峰值 | 安全库存 | 目标容量 |
|---|---|---|---|---|---|---|
| 压缩交付至 1 月 | 0.05 | 1 | 1.96 | 1,050.0 | 235.2 | 1,285.2 |
| 标准 3 月（基线） | 0.05 | 3 | 1.96 | 1,157.6 | 407.4 | 1,565.0 |
| 99% 高保供 | 0.05 | 3 | 2.33 | 1,157.6 | 484.3 | 1,641.9 |
| 6 月长供应链 | 0.05 | 6 | 1.96 | 1,340.1 | 576.1 | 1,916.2 |

### 5.3 单区撤离压测与同侪负载倍增（`drain_stress`）

$$M_{\text{peer}} = 1 + \frac{f}{R - 1}, \qquad \text{Share}_{\text{peer}} = \frac{M_{\text{peer}}}{R}$$

物理含义：$`R`$ 个等规模区域中将一区按比例 $`f`$ 切流均摊给余下 $`R-1`$ 个同侪区时，各同侪区的负载倍增系数与全局流量占比（详见 [PLT-14](./14-production-load-testing-shadowing.md) 与 [PLT-19](./19-cloud-provider-outage-evacuation.md)）。

适用边界与失效条件：假定 GSLB 严格均分；地理就近路由偏斜或 DNS 缓存粘滞会让主承接区高于本值。

```text
$ python3 tools/arith.py drain_stress 3 0.50
peer_load_mult=1.250x, peer_global_share=41.67%
```

| 场景 | 区域数 $`R`$ | 撤离比例 $`f`$ | 同侪负载倍数 | 单同侪全局份额 |
|---|---|---|---|---|
| 3 区半量演练（基线） | 3 | 0.50 | 1.250x | 41.67% |
| 3 区全量撤离 | 3 | 1.00 | 1.500x | 50.00% |
| 2 区全量撤离 | 2 | 1.00 | 2.000x | 100.00% |
| 4 区 / 5 区全量撤离 | 4 / 5 | 1.00 | 1.333x / 1.250x | 33.33% / 25.00% |

### 5.4 云子网可用 IP 与节点容量墙（`subnet_pods`）

$$\text{IP}_{\text{usable}} = 2^{32 - \text{prefix}} - N_{\text{res}}, \qquad N_{\text{nodes}} = \left\lfloor \frac{\text{IP}_{\text{usable}}}{\text{pods\_per\_node} + 1} \right\rfloor$$

物理含义：AWS VPC CNI 直接从子网分配 Pod IP 时，扣除每子网 5 个云保留 IP[[16]](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)，按每节点 1 个宿主 IP 加 Pod 数向下取整得硬节点上限（详见 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md)）。

适用边界与失效条件：未扣减 `WARM_IP_TARGET` 预热池、负载均衡器 IP 及 30 s 冷却期，实际可调度上限更紧；切换 IPv6 或 Prefix Delegation 可缓解。

```text
$ python3 tools/arith.py subnet_pods 22 30
usable_IPs=1,019, max_nodes=32
```

| 场景 | 子网掩码 | 每节点 Pod | 可用 IP | 最大节点数 |
|---|---|---|---|---|
| `/22` 中密度（基线） | /22 | 30 | 1,019 | 32 |
| `/22` 高密 58 / 110 Pod | /22 | 58 / 110 | 1,019 | 17 / 9 |
| `/20` 宽裕 / `/24` 狭小 | /20 / /24 | 30 | 4,091 / 251 | 131 / 8 |

### 5.5 多实例族弹性替代获取概率（`fallback_avail`）

$$q = 1 - p_{\text{single}}, \qquad q_{\text{fail}} = \rho_{\text{corr}} q + (1 - \rho_{\text{corr}}) q^k, \qquad P(\text{acquire}) = 1 - q_{\text{fail}}$$

物理含义：Karpenter / EC2 Fleet 在 $`k`$ 个替代实例族间轮询扩容时，计入同区共因缺货相关性 $`\rho_{\text{corr}}`$ 后的容量获取成功率与枯竭率（详见 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md)）。

适用边界与失效条件：对称共同冲击近似；单区故障挤兑时 $`\rho_{\text{corr}}`$ 升至 0.30–0.50，核心池须配合 ODCR 硬预留。

```text
$ python3 tools/arith.py fallback_avail 0.80 4 0.10
P(acquire)=97.86%, P(exhaust)=2.14%
```

| 场景 | 单族 $`p`$ | 族数 $`k`$ | 相关性 $`\rho_{\text{corr}}`$ | 获取成功 | 枯竭概率 |
|---|---|---|---|---|---|
| 锁死单族 | 0.80 | 1 | 0.00 | 80.00% | 20.00% |
| 4 族独立 / 轻度相关（基线） | 0.80 | 4 | 0.00 / 0.10 | 99.84% / 97.86% | 0.16% / 2.14% |
| 4 族热点 / 灾备挤兑 | 0.80 | 4 | 0.30 / 0.50 | 93.89% / 89.92% | 6.11% / 10.08% |

### 5.6 跨可用区流量税月度账单（`cross_az_cost`）

$$\text{GB}_{\text{mo}} = \frac{\text{BW}_{\text{Gbps}} f_{\text{xaz}}}{8}\times 2,592,000, \qquad \text{Cost}_{\text{mo}} = \text{GB}_{\text{mo}} \cdot P_{\text{GB}}$$

物理含义：3 AZ 集群未开启拓扑感知路由时约 66.67% 东西向流量跨区转发，按 AWS 双向 0.02 USD/GB 计价[[17]](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)得 30 天标准月账单（详见 [PLT-16](./16-cloud-finops-unit-economics.md)）。

适用边界与失效条件：单向计价或企业折扣可调第 3 参数；开启 `PreferSameZone` 需配单区副本数均衡与过载回退防热点。

```text
$ python3 tools/arith.py cross_az_cost 100 0.6667 0.02
monthly_cross_AZ=21,601.1 TB, monthly_cost=$432,022
```

| 场景 | 带宽 (Gbps) | 跨区比例 | 单价 (USD/GB) | 月跨区流量 (TB) | 月费用 (USD) |
|---|---|---|---|---|---|
| 3 AZ 随机转发（基线） | 100 | 66.67% | 0.02 | 21,601.1 | 432,022 |
| 亲和压至 20% / 5% | 100 | 20.00% / 5.00% | 0.02 | 6,480.0 / 1,620.0 | 129,600 / 32,400 |
| 250 Gbps 大型中台 | 250 | 66.67% | 0.02 | 54,002.7 | 1,080,054 |
| 单向或 5 折计价 | 100 | 66.67% | 0.01 | 21,601.1 | 216,011 |

### 5.7 预留承诺报童最优覆盖率（`newsvendor_ri`）

$$q^* = F(C^*) = \frac{c_u}{c_u + c_o} = \frac{d P_{\text{od}}}{d P_{\text{od}} + (1 - d) P_{\text{od}}} = d, \qquad P(D > C^*) = 1 - d$$

物理含义：由报童模型推导，Savings Plans / RI 相对按需折扣率为 $`d`$ 时[[18]](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)，最优小时承诺 $`C^*`$ 恰好落在需求分布的第 $`d`$ 分位，刻意让 $`1-d`$ 高峰时段走按需溢出（详见 [PLT-16](./16-cloud-finops-unit-economics.md)）。

适用边界与失效条件：假定需求分布平稳；存在业务收缩或架构迁移风险时应下调有效 $`d`$。

```text
$ python3 tools/arith.py newsvendor_ri 0.40
optimal_coverage_quantile=40.0%, peak_exceedance_P(D>C*)=60.0%
```

| 折扣率 $`d`$ | 25% (1 年无预付) | 30% (1 年全预付) | 40%（基线） | 55% (3 年 Compute SP) | 65% (3 年 EC2 SP) |
|---|---|---|---|---|---|
| 最优需求分位 $`q^*`$ | 25.0% | 30.0% | 40.0% | 55.0% | 65.0% |
| 允许溢出按需时段 | 75.0% | 70.0% | 60.0% | 45.0% | 35.0% |

### 5.8 混沌实验自动中止误差预算（`chaos_budget`）

$$B_{\text{mo,s}} = \left(1 - \frac{\text{SLO}_{\text{mo}}\%}{100}\right)\times 2,592,000, \qquad T_{\text{burn}} = f_{\text{traffic}} \cdot T_{\text{abort}}$$

物理含义：混沌故障注入圈定 $`f_{\text{traffic}}`$ 流量且可在 $`T_{\text{abort}}`$ 秒内自动撤除时，最坏 100% 失败情形下的等效全站中断秒数及月度预算占比[[19]](https://principlesofchaos.org/)（详见 [PLT-17](./17-chaos-engineering-game-days.md)）。

适用边界与失效条件：要求故障不跨共享依赖溢出，且 $`T_{\text{abort}}`$ 必须含采集、判定与撤销端到端延迟。

```text
$ python3 tools/arith.py chaos_budget 0.05 60 99.95
monthly_budget=21.60 min, worst_burn=3.00 s (0.231% of monthly budget)
```

| 场景 | 流量 $`f`$ | 中止 $`T_{\text{abort}}`$ (s) | 月度 SLO | 月预算 (min) | 最坏烧毁 (s) | 预算占比 |
|---|---|---|---|---|---|---|
| 标准受控演练（基线） | 5% | 60 | 99.95% | 21.60 | 3.00 | 0.231% |
| 四个九 5% / 1% 灰度 | 5% / 1% | 60 | 99.99% | 4.32 | 3.00 / 0.60 | 1.157% / 0.231% |
| 20% 流量 / 人工 5 min | 20% / 5% | 60 / 300 | 99.95% | 21.60 | 12.00 / 15.00 | 0.926% / 1.157% |

### 5.9 隐蔽弱同步依赖可用性拖累（`static_stab`）

$$A_{\text{core}} = A_0^{\,k}, \qquad A_{\text{coupled}} = A_{\text{core}} \cdot A_{\text{weak}}, \qquad \Delta D_{\text{yr}} = (A_{\text{core}} - A_{\text{coupled}})\times 525,600$$

物理含义：$`k`$ 个 99.99% 核心服务串联主路径中若混入 1 个无降级备用保障的 $`A_{\text{weak}}`$ 同步弱依赖，整链可用性被短板拉低所多出的年度停机分钟数[[5]](https://sre.google/sre-book/embracing-risk/)[[15]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)（详见 [PLT-18](./18-dependency-mapping-hidden-couplings.md)）。

适用边界与失效条件：仅算独立返回失败；若弱依赖慢挂起占满调用方线程池，级联停机会成倍扩大。

```text
$ python3 tools/arith.py static_stab 0.995 5
core_avail=99.9500%, coupled_avail=99.4503%, extra_downtime=2626.7 min/yr
```

| 弱依赖可用性 | 核心服务 $`k`$ | 原核心可用性 | 耦合后可用性 | 额外年停机 (min/yr) |
|---|---|---|---|---|
| 0.9900 (99.0%) | 5 | 99.9500% | 98.9505% | 5,253.4 |
| 0.9950（基线） | 5 | 99.9500% | 99.4503% | 2,626.7 |
| 0.9990 / 0.9999 | 5 | 99.9500% | 99.8501% / 99.9400% | 525.3 / 52.5 |
| 0.9950（10 服务链） | 10 | 99.9000% | 99.4005% | 2,625.4 |

### 5.10 全冷缓存源库流量放大倍数（`cold_cache`）

$$\text{Amp} = \frac{1}{1 - h} \qquad (0 \le h < 1)$$

物理含义：稳态命中率为 $`h`$ 的前端缓存归零失温时，后端数据库立刻承受的穿透 QPS 相对稳态 $`Q(1-h)`$ 的放大倍率[[20]](https://aws.amazon.com/builders-library/caching-challenges-and-strategies/)（详见 [PLT-19](./19-cloud-provider-outage-evacuation.md) 与 [PLT-20](./20-regional-cold-start-bootstrap.md)）。

适用边界与失效条件：未乘客户端超时重试倍率（2 次重试会再放大 3 倍）；命中率超过 90% 的业务严禁冷启直开 100% 入口。

```text
$ python3 tools/arith.py cold_cache 0.95
origin_DB_amplification=20.00x
```

![95% 命中率缓存失温将把源库 QPS 放大 20 倍至 200 倍](assets/22-platform-arithmetic/fig-08.svg)

| 稳态命中率 $`h`$ | 80.0% | 90.0% | 95.0%（基线） | 98.0% | 99.0% | 99.5% |
|---|---|---|---|---|---|---|
| 稳态穿透占比 | 20.0% | 10.0% | 5.0% | 2.0% | 1.0% | 0.5% |
| 全冷源库放大倍数 | 5.00x | 10.00x | 20.00x | 50.00x | 100.00x | 200.00x |

### 5.11 在线迁移带宽与增量追平收敛窗口（`mig_catchup`）

$$\text{BW}_{\text{mig}} = \min\left(\eta_{\text{net}} \cdot \frac{\text{BW}_{\text{net}}}{8},\; \text{BW}_{\text{src}},\; \text{BW}_{\text{dst}}\right), \qquad \rho = \frac{\lambda_{\text{write}}}{\text{BW}_{\text{mig}}}, \qquad T_{\text{total}} = \frac{D_0 / \text{BW}_{\text{mig}}}{1 - \rho} \quad (\rho < 1)$$

物理含义：PB 级在线迁移先受网络、源库保护限流与目标端写入三者短板约束，再因全量拷贝期持续写入积压增量 $`D_\Delta = \lambda_{\text{write}} T_{\text{bulk}}`$ 而按 $`1/(1-\rho)`$ 放大；$`\rho \ge 1`$ 时增量永不收敛（详见 [PLT-23](./23-large-scale-migration-decommissioning.md) 与 `run 23`）。

适用边界与失效条件：按十进制 `1 TB = 1,000 GB`、`1 GB/s = 8 Gbps` 计，假定写速率平稳且 CDC 日志保留长于 $`T_{\text{total}}`$；工程校验机制要求 $`\rho \le 0.50`$，超过 0.70 阻断启动并卸载快照至只读从库。

```text
$ python3 tools/arith.py mig_catchup 500 40 0.80 2.0 3.0 0.40
BW_mig=2.00 GB/s, rho=0.200, bulk=69.44 h, delta=100.0 TB, catchup=17.36 h, total=86.81 h (3.62 d)
$ python3 tools/arith.py mig_catchup 500 40 0.80 2.0 3.0 1.80
BW_mig=2.00 GB/s, rho=0.900, bulk=69.44 h, delta=450.0 TB, catchup=625.00 h, total=694.44 h (28.94 d)
$ python3 tools/arith.py mig_catchup 500 40 0.80 2.0 3.0 2.00
BW_mig=2.00 GB/s, rho=1.000, bulk=69.44 h, delta=500.0 TB, catchup=inf h, total=inf h (diverges)
```

### 5.12 双跑重叠成本与退服回本拐点（`overlap_payback`）

$$I_{\text{ov}} = \alpha C_{\text{new}} T_{\text{mig}} + C_{\text{new}} T_{\text{tail}} + C_{\text{xfer}}, \qquad T_{\text{payback}} = \frac{I_{\text{ov}}}{C_{\text{old}} - C_{\text{new}}}, \qquad T_{\text{be}} = T_{\text{mig}} + T_{\text{tail}} + T_{\text{payback}}$$

物理含义：老机房固定账单 $`C_{\text{old}}`$ 具备阶跃不可切分性，稳态月省 $`\Delta C = C_{\text{old}} - C_{\text{new}}`$ 只在彻底退服后兑现；最后 10% 长尾滞留 $`T_{\text{tail}}`$ 个月会以 100% 新区月费叠加延长回本周期（详见 [PLT-23](./23-large-scale-migration-decommissioning.md)）。

适用边界与失效条件：要求 $`C_{\text{old}} > C_{\text{new}}`$ 且忽略折现率；若拖延引发老机房续约违约金或跨年合同整期锁定，实际损失高于线性估算。

```text
$ python3 tools/arith.py overlap_payback 400000 300000 4 0.75 150000 0
overlap_invest=$1,050,000, payback_after_exit=10.5 mo, breakeven_day0=14.5 mo
$ python3 tools/arith.py overlap_payback 400000 300000 4 0.75 150000 6
overlap_invest=$2,850,000, payback_after_exit=28.5 mo, breakeven_day0=38.5 mo
```

| 退服收尾档位 | 长尾拖延 $`T_{\text{tail}}`$ | 重叠总投入 $`I_{\text{ov}}`$ | 退服后回本 | Day 0 总回本 |
|---|---:|---:|---:|---:|
| 零尾延按期关停 | 0 个月 | $1,050,000 | 10.5 个月 | 14.5 个月 |
| 常规收尾（2 月） | 2 个月 | $1,650,000 | 16.5 个月 | 22.5 个月 |
| 长尾停滞（6 月） | 6 个月 | $2,850,000 | 28.5 个月 | 38.5 个月 |
| 放弃清理（12 月） | 12 个月 | $4,650,000 | 46.5 个月 | 62.5 个月 |

## 第 6 章 · 全书 22 篇 `calc/NN.py` 对照表与端到端组合推演

需要离散事件仿真、非线性尾分布或 DAG 关键路径求解时，直接调用 `python3 tools/arith.py run <NN|all>` 运行对应章节脚本。

### 6.1 `calc/01..20.py` 与 `calc/23..24.py` 映射总表

| 命令 | 篇目 | 脚本仿真核心 |
|---|---|---|
| `run 01` | [PLT-01](./01-iac-state-blast-radius.md) | 锁饱和曲线、四层共因 MTBF、版本存储、OPA 评分 |
| `run 02` | [PLT-02](./02-config-drift-reconciliation.md) | 漂移滞留、盲目回写碰撞、API 配额、导入工时 |
| `run 03` | [PLT-03](./03-kubernetes-operators-crossplane.md) | 调谐 QPS、CRD 内存、etcd 写放大、删除防护 |
| `run 04` | [PLT-04](./04-immutable-infra-image-factory.md) | 雪花分叉、烘焙 vs 启动、EBS FSR、CVE 暴露 |
| `run 05` | [PLT-05](./05-cicd-pipeline-resilience.md) | 串行可用性、故障期条件阻断、镜像缓存韧性 |
| `run 06` | [PLT-06](./06-artifact-registry-image-distribution.md) | 中心 vs P2P 拉取、镜像瘦身、限流与退避 |
| `run 07` | [PLT-07](./07-gitops-at-scale.md) | Git 轮询、控制器分片、三波同步、OCI 对比 |
| `run 08` | [PLT-08](./08-break-glass-emergency-delivery.md) | 破窗预算、Shamir 门限、离线存活、回填漂移 |
| `run 09` | [PLT-09](./09-multi-cluster-fleet-architecture.md) | CIDR 天花板、控制面扇出、Cell 冗余与成本 |
| `run 10` | [PLT-10](./10-k8s-fleet-upgrades-lifecycle.md) | 扩展支持费、滚动 vs 蓝绿、波次与 PDB 死锁 |
| `run 11` | [PLT-11](./11-multi-tenancy-noisy-neighbors.md) | APF 突发、Shuffle Sharding、Beta-二项 OOM |
| `run 12` | [PLT-12](./12-internal-developer-platform-golden-paths.md) | Erlang-C 工单、模板爆炸、抽象泄漏 MTTR |
| `run 13` | [PLT-13](./13-capacity-modeling-demand-forecast.md) | USL 峰值、M/G/1 等待比、复合增长安全库存 |
| `run 14` | [PLT-14](./14-production-load-testing-shadowing.md) | 撤离迁移、影子开销、M/M/c 驻留与压测拐点 |
| `run 15` | [PLT-15](./15-cloud-quotas-capacity-exhaustion.md) | 子网 IP、令牌桶、多族共因替代、ODCR 经济 |
| `run 16` | [PLT-16](./16-cloud-finops-unit-economics.md) | 跨 AZ 费、报童预留、孤儿清理、单位经济 |
| `run 17` | [PLT-17](./17-chaos-engineering-game-days.md) | 预算校验机制、多跳重试卷积、链路超时放大 |
| `run 18` | [PLT-18](./18-dependency-mapping-hidden-couplings.md) | 弱依赖拖累、静态稳定 TTL、多 AZ 冗余 |
| `run 19` | [PLT-19](./19-cloud-provider-outage-evacuation.md) | 撤离 RTO 关键路径、冷缓存、DR 对照与多云 |
| `run 20` | [PLT-20](./20-regional-cold-start-bootstrap.md) | Kahn/Tarjan 验环、四层 DAG、预热与队列排空 |
| `run 23` | [PLT-23](./23-large-scale-migration-decommissioning.md) | PB 迁移追平、双跑回本、对账误漏报、长尾退服与 800-88 擦除 |
| `run 24` | [PLT-24](./24-stateful-workloads-k8s-operators-local-pv.md) | Local PV 重建失多数派、NodeLost Fencing、PDB 碰撞、Operator 波次与快照 RTO |

### 6.2 300 集群、3 区域平台工程端到端组合推演（【示意】）

以【示意】全球平台串联六道防线：3 区域（每区 3 AZ）、300 集群（单核心 Cell 峰值 600 节点、镜像 2.5 GiB）、月 SLO 99.95%、东西向 150 Gbps、缓存命中 95%（元数据 98%）。

![300 集群三区域端到端推演：六道算术串联平台韧性防线](assets/22-platform-arithmetic/fig-09.svg)

一、状态切分与锁排队：单区 2,400 资源单体 `plan` 11.55 min，持锁 11.65 min（2.4 次/h）排队 6.35 min；拆为 6×400 资源后 `plan` 降至 1.89 min（持锁 2.12 min），排队仅 0.12 min。

```text
$ python3 tools/arith.py state_plan 2400 4 100 20 0.40 10 0.12
api_calls=9,600, plan=693.2 s (11.55 min)
$ python3 tools/arith.py state_plan 400 4 100 20 0.40 10 0.12
api_calls=1,600, plan=113.2 s (1.89 min)
$ python3 tools/arith.py lock_queue 11.65 2.4 0.5
rho=0.4660, wait=6.35 min, total_lead=18.00 min
$ python3 tools/arith.py lock_queue 2.12 2.4 0.5
rho=0.0848, wait=0.12 min, total_lead=2.24 min
```

二、P2P 分发与三波同步：600 节点拉 2.5 GiB 镜像（1,500.0 GiB）中心 10 Gbps 需 25.26 min，P2P 10 跳压至 25.3 s（提速 59.9 倍）；300 集群 3→30→全量三波（80% 捕获）将波及从 3.00 压至 0.20 集群（降 93.4%）。

```text
$ python3 tools/arith.py pull_storm 600 2.5 10 0.85
total_vol=1,500.0 GiB, central=1515.9 s (25.26 min), p2p_hops=10, p2p_bound=25.3 s
$ python3 tools/arith.py wave_blast 300 3 30 0.01 0.80
global_E=3.00 clusters, progressive_E=0.20 clusters, reduction=93.4%
```

三、四、多 AZ 冗余与跨 AZ 流量税：3 AZ 需 50.00% N+1 冗余（平时 ≤66.67%），75% 上限与 ≤10% 损失需 10 Cells，单区全撤同侪倍增 1.500x；150 Gbps 东西向流量 66.67% 跨区月耗 `$648,032`（32,401.6 TB），同区亲和压至 10% 降至 `$97,200`（4,860.0 TB），月省 550,832 USD。

```text
$ python3 tools/arith.py az_redundancy 3
N+1_overhead=50.00%, normal_cap_limit=66.67%
$ python3 tools/arith.py cell_count 0.75 0.10
min_for_loss=10, min_for_N-1=4, recommended_cells=10
$ python3 tools/arith.py drain_stress 3 1.00
peer_load_mult=1.500x, peer_global_share=50.00%
$ python3 tools/arith.py cross_az_cost 150 0.6667 0.02
monthly_cross_AZ=32,401.6 TB, monthly_cost=$648,032
$ python3 tools/arith.py cross_az_cost 150 0.10 0.02
monthly_cross_AZ=4,860.0 TB, monthly_cost=$97,200
```

五、六、混沌校验机制与冷缓存：5% 流量配 90 s 自动中止最坏耗 4.50 s（0.347% 月预算）；95% 与 98% 缓存失温产生 20.00x 与 50.00x 源库放大，冷启必须分步放量预热。

```text
$ python3 tools/arith.py chaos_budget 0.05 90 99.95
monthly_budget=21.60 min, worst_burn=4.50 s (0.347% of monthly budget)
$ python3 tools/arith.py cold_cache 0.95
origin_DB_amplification=20.00x
$ python3 tools/arith.py cold_cache 0.98
origin_DB_amplification=50.00x
```

## 第 7 章 · 算术校准与复算 Runbook

- [ ] **工具自检**：评审前跑 `python3 tools/arith.py --selftest`，确认零退出码与 32 式断言通过。
- [ ] **状态锁红线**：对生产状态跑 `state_plan` 与 `lock_queue`；`rho > 0.50` 或 `plan > 5 min` 须拆状态，禁用 `-parallelism` 或 `force-unlock` 掩盖。
- [ ] **共因误删审计**：季度跑 `blast_ccf` 复核 $`\beta`$ 与三层独立性；`MTBF < 500 yr` 时收紧 OPA 豁免并补齐云侧删除保护。
- [ ] **控制器配额审批**：Crossplane / ACK 纳管前跑 `crd_poll`；稳态 `quota_util > 40%` 即拉长 `poll-interval` 或拆账户。
- [ ] **回滚与破窗校验机制**：SLO ≥99.95% 服务跑 `pipeline_avail`、`rollback_budget` 与 `breakglass_slo`；重建超预算 10% 或阻塞 CI 超 25% 强制不可变回滚与季度破窗演练。
- [ ] **拉取风暴核验**：镜像 >1.5 GiB 或单波扩容 >200 节点前跑 `pull_storm`；中心直拉超 5 min 强制接入 P2P 与镜像瘦身。
- [ ] **GitOps 轮询与波次**：应用超 1,000 或集群超 50 前跑 `gitops_poll` 与 `wave_blast`；配 Webhook + 长备用保障，三波削减率须 ≥90%。
- [ ] **多集群天花板、排空与有状态**：建集群前跑 `cell_count`、`cidr_nodes`、`subnet_pods`；升级前跑 `upgrade_drain` 并清零 `maxUnavailable: 0` PDB；有状态 Local PV 与快照灾备跑 `pv_rebuild_quorum` 与 `snapshot_rto`。
- [ ] **多租户 APF 与内存超卖**：接入新租户前跑 `apf_seats`、`mem_overcommit` 与 `run 11`；强制 `borrowingLimitPercent <= 20%`、超卖 ≤1.5x。
- [ ] **容量库存与替代池**：季度容量评审跑 `az_redundancy`、`cap_stock`、`drain_stress` 与 `fallback_avail`；常态水位 <$`(M-1)/M`$，核心灾备池配 ODCR。
- [ ] **跨 AZ 税与报童对账**：每月跑 `cross_az_cost` 与 `newsvendor_ri`；跨区超 15% 查亲和路由，Savings Plans 锚定折扣 $`d`$ 对应分位。
- [ ] **混沌中止、冷缓存与迁移退服核算**：GameDay 审批跑 `chaos_budget`（最坏 <1% 月预算）与 `static_stab`；命中率 >90% 必跑 `cold_cache` 与 `run 20` 落地阶梯预热；整机房搬迁立项跑 `mig_catchup`（$`\rho \le 0.50`$）、`overlap_payback` 与 `run 23`。

## 第 8 章 · 延伸阅读

- [PLT-01｜声明式基础设施｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md)
- [PLT-06｜交付与自依赖｜制品库、镜像分发与大规模拉取风暴：OCI Registry 高可用、限流熔断与 P2P 加速](./06-artifact-registry-image-distribution.md)
- [PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
- [PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md)
- [PLT-23｜混沌与冷启动｜计划内大规模迁移与退服工程：整机房搬迁、双写对账、僵尸流量清理与下线验收](./23-large-scale-migration-decommissioning.md)
- [PLT-21｜索引｜平台工程 Runbook 总表与公开事故案例库](./21-platform-runbook-index.md)

## 参考文献

[1] HashiCorp. Terraform CLI `plan` Command (2026) [https://developer.hashicorp.com/terraform/cli/commands/plan](https://developer.hashicorp.com/terraform/cli/commands/plan)

[2] AWS. Amazon EC2 API Request Throttling (2026) [https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)

[3] HashiCorp. Terraform State Locking (2026) [https://developer.hashicorp.com/terraform/language/state/locking](https://developer.hashicorp.com/terraform/language/state/locking)

[4] Open Policy Agent. Using OPA with Terraform (2026) [https://www.openpolicyagent.org/docs/terraform](https://www.openpolicyagent.org/docs/terraform)

[5] Google. Site Reliability Engineering, Ch. 3: Embracing Risk (2016) [https://sre.google/sre-book/embracing-risk/](https://sre.google/sre-book/embracing-risk/)

[6] Google. The Site Reliability Workbook, Ch. 2: Implementing SLOs (2018) [https://sre.google/workbook/implementing-slos/](https://sre.google/workbook/implementing-slos/)

[7] OCI. Distribution Specification (2026) [https://github.com/opencontainers/distribution-spec/blob/main/spec.md](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)

[8] CNCF Dragonfly. P2P-Based Image Distribution (2026) [https://d7y.io/docs/next/](https://d7y.io/docs/next/)

[9] Argo Project. ApplicationSet Progressive Syncs (2026) [https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Progressive-Syncs/](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Progressive-Syncs/)

[10] AWS. Reducing Scope of Impact with Cell-Based Architecture (2026) [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html)

[11] Kubernetes. Considerations for Large Clusters (2026) [https://kubernetes.io/docs/setup/best-practices/cluster-large/](https://kubernetes.io/docs/setup/best-practices/cluster-large/)

[12] Kubernetes. Specifying a Disruption Budget (PDB) (2026) [https://kubernetes.io/docs/tasks/run-application/configure-pdb/](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)

[13] Kubernetes. API Priority and Fairness (APF) (2026) [https://kubernetes.io/docs/concepts/cluster-administration/flow-control/](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)

[14] Kubernetes. Resource Management for Pods and Containers (2026) [https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)

[15] AWS Builders' Library. Static Stability Using Availability Zones (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[16] AWS. VPC Subnet Sizing and Reserved IPs (2026) [https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)

[17] AWS. Track Inter-AZ and NAT Gateway Traffic with EKS (2025) [https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)

[18] AWS. What Are Savings Plans? (2026) [https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)

[19] Principles of Chaos Engineering (2019) [https://principlesofchaos.org/](https://principlesofchaos.org/)

[20] AWS Builders' Library. Caching Challenges and Strategies (2019) [https://aws.amazon.com/builders-library/caching-challenges-and-strategies/](https://aws.amazon.com/builders-library/caching-challenges-and-strategies/)

[21] AWS. Amazon RDS API Request Throttling (2026) [https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html)

[22] Crossplane. Managed Resources & Poll Interval (2026) [https://docs.crossplane.io/latest/managed-resources/managed-resources/](https://docs.crossplane.io/latest/managed-resources/managed-resources/)

[23] Argo Project. Argo CD High Availability & Polling (2026) [https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/](https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/)

[24] NIST/SEMATECH. e-Handbook: Normal Distribution Critical Values (2012) [https://www.itl.nist.gov/div898/handbook/eda/section3/eda3671.htm](https://www.itl.nist.gov/div898/handbook/eda/section3/eda3671.htm)

---

上一篇：[PLT-21｜索引｜平台工程 Runbook 总表与公开事故案例库](./21-platform-runbook-index.md) · [目录](./README.md)
