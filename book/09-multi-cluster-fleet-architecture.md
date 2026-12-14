# PLT-09｜多集群平台｜多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理

> **一句话**：继续往同一个 Kubernetes 集群里加节点，往往在远低于官方 5,000 节点上限之前，先撞上 `/16` 配默认 `/24` 掩码的 256 节点 IP 上限、etcd 8 GiB 空间配额锁死与控制面升级爆炸半径；可复算的解法是用单集群 80% 调度水位与单次故障流量损失上限推导最小集群数，在 4–10 个中型 Cell 集群的 U 型甜蜜区落脚，并将跨集群流量、配置分发与可观测聚合建为相互隔离的独立层面。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何官方写明单集群支持 5,000 节点与 150,000 Pods，但许多团队刚扩到 256 节点或 300 节点左右，新 Pod 就因 IP 地址池耗尽或子网碎片化大面积 `Pending`？
> - 为何双集群（`K=2`）的平时安全水位被迫压在 40.00%（N+1 需 4,000 台节点），而拆到 10 集群（`K=10`）在把单点爆炸半径压到 10.00% 的同时，反而把 N+1 总节点降至 2,230 台？
> - 为何把 2,000 节点从 `1×2,000` 拆成 `4×500`，在 EKS 标准支持下月平台税仅从算力基线的 3.37% 升到 5.40%，却把单次控制面爆炸半径砍掉 75%；而拆成 `40×50` 时平台税会抬高至 22.14%？
> - 为何已拆成数百个集群或跨 5 区域、3 家云厂商的舰队，仍会在一次全舰队推送遥测组件或自动 OS 补丁时全线失守？
>
> 使用方式：第 1 章拆解单大集群上限、WATCH 扇出、etcd 配额与 CIDR 算术；第 2 章建立拆分范式与最小集群数 / N+1 推导；第 3 章量化五档成本-韧性曲线及 AI 超大集群例外；第 4 章剖析跨集群流量、配置与观测面；第 5 章复盘 3 起一手公开事件与 1 组示意推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **单集群硬拐点远早于 5,000 节点到来**：Kubernetes v1.37 官方扩展目标同时受 5,000 节点、110 Pods/节点、150,000 总 Pods 与 300,000 总容器四项联合约束[[1]](https://kubernetes.io/docs/setup/best-practices/cluster-large/)，AWS EKS 指南更建议在超过 300 节点或 5,000 Pods 前提前制定扩容方案[[9]](https://docs.aws.amazon.com/eks/latest/best-practices/scalability.html)。生产中最先触底的常是 `/16` 网段配默认 `--node-cidr-mask-size=24` 锁死的 256 节点上限[[7]](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-controller-manager/)、AWS 3×`/20` 子网下 204–250 节点的 IP 瓶颈[[11]](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)[[13]](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)，以及 Event 混布或 CRD 膨胀后逼近 8 GiB 建议上限的 etcd `NOSPACE` 写锁死[[3]](https://etcd.io/docs/v3.5/dev-guide/limit/)[[4]](https://etcd.io/docs/v3.5/op-guide/maintenance/)。
- **EndpointSlice 把全节点 WATCH 扇出从平方级压回线性**：全节点 Service 每秒 0.5 次变更时，传统 `Endpoints` 在 5,000 节点下的理论广播带宽达 1,788.14 MiB/s；启用 v1.21 稳定的 `EndpointSlice`（默认 100 端点/片）后降至 35.76 MiB/s，压低 50.0 倍[[5]](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)。OpenAI 在 7,500 节点集群中亦实测 `EndpointSlice` 将超 1 GB/s 的 `O(N^2)` 推送负载压低了约 1,000 倍[[22]](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)。
- **最小集群数由可承受爆炸半径与 80% 安全水位共同推导**：有效峰值 1,600 节点、单集群安全水位上限 80%（无冗余基线 2,000 节点）下，单点故障影响 $`\le 10\%`$ 要求至少 $`K_{\min} = 10`$ 个集群。相比 `K=2`（平时水位 40.00%、N+1 需 4,000 节点），`K=10` 让平时水位回到 72.00%、N+1 总节点降至 2,230 台，省下 44.25% 冗余算力[[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)。
- **4×500 与 10×200 落在通用在线业务的成本-韧性甜蜜区**：以 2,000 基线 Worker（440,000 USD/month 示意）及 AWS EKS 标准支持 0.10 USD/cluster/hour（73.00 USD/month）计[[14]](https://aws.amazon.com/eks/pricing/)，`1×2,000` 拆成 `4×500` 仅令月平台税由 14,813.00 USD（3.37%）升至 23,772.00 USD（5.40%），多花 2.04% 算力费即压低 75% 爆炸半径；而 `40×50` 会把平台税推高至 97,400.00 USD/month（22.14%），若升级滞后进入 EKS 扩展支持（0.60 USD/cluster/hour，438.00 USD/month），仅托管控制面费就达 17,520.00 USD/month[[14]](https://aws.amazon.com/eks/pricing/)。
- **多集群不自动免疫共因变更**：OpenAI 2024 年 12 月 11 日事故中，全舰队推送按节点规模放大 API 开销的遥测组件叠加 20 分钟 DNS 缓存盲区，导致服务中断 4 小时 22 分钟[[23]](https://status.openai.com/incidents/ctrsv3lwd797)；Datadog 2023 年 3 月 8 日跨 5 区域 3 家云厂商中断亦源于一条绕过分波通道的自动 `systemd` 补丁同时清除了数万节点的 Cilium 路由[[24]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

本篇承接全书「状态与漂移」「交付与自依赖」两大底座维度，进入「多集群平台」运行时，同时直接关联「容量与经济性」与「验证与冷启动」。在单集群之上划清物理与逻辑故障域，决定着控制面 OOM、误升级或 IP 枯竭的真实爆炸半径；拆得太粗会放大单点失效，拆得太碎则会被跨集群发现、配置分发、版本升级与可观测聚合的管理税反噬。

![多集群舰队在单集群上限、Cell 拆分与治理税之间求稳](assets/09-multi-cluster-fleet-architecture/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 何时不该再往单集群加节点？256 节点与 8 GiB 拐点如何触发？ | 5,000 节点标杆、WATCH `O(N^2)` 与 EndpointSlice、etcd 配额、CIDR `/24` 与 `/28` 碎片 | `kubectl`、`etcdctl`、`calc/09.py` |
| 第 2 章 | 按区、按 Cell 还是按业务拆？最小集群数如何推导？ | 故障域对齐、Cell Router 极薄化、80% 水位与 `K_min` / N+1 冗余算术 | AWS Cell 架构、GKE Fleet、`calc/09.py` |
| 第 3 章 | 1×2,000 vs 4×500 vs 40×50 的成本拐点与 AI 例外在哪？ | EKS 标准/扩展定价、Add-on 固定税、装箱碎片、AI 单 Pod 占节点 | `calc/09.py`、EKS Pricing、GKE 65k |
| 第 4 章 | 跨集群流量、配置分发与监控如何不演变为新全局单点？ | KEP-1645 MCS、Cilium Cluster Mesh、Istio 多主、分波 GitOps、Thanos | `ServiceExport`、Cilium、Thanos |
| 第 5 章 | 大集群雪崩、多云共因断网与前缀碎片风暴如何引爆？ | 规模放大 API 风暴、20 min DNS 盲区、OS 补丁清路由、`/28` 重试风暴 | OpenAI / Datadog 复盘、`aws/amazon-vpc-cni-k8s` |
| 第 6 章 | 值班或季度体检如何量化审计集群拐点与舰队健康？ | 12 项阈值：etcd 体积、API p99、连续 `/28`、浸泡窗、查询限流 | `etcdctl`、`aws ec2`、PromQL、`calc/09.py` |

---

## 第 1 章 · 单大集群的物理与运维拐点：5,000 节点标杆、etcd 8 GiB 与 /16 地址耗尽

什么时候不该继续往同一个 Kubernetes 集群里加节点？把官方文档里的「5,000 节点」当成默认舒适区，往往会在节点刚过 250 台时遭遇 IP 耗尽，或在千节点级被 CRD 膨胀打穿 etcd 配额。单集群的真实拐点由四条叠加约束决定：控制面 SLO 边界、API Server WATCH 扇出、etcd 空间上限，以及 CNI 地址池的离散分配算术。

### 1.1 官方扩展目标与 SIG Scalability SLO：为何「最多 5,000 节点」不等于「放满 5,000 节点」

Kubernetes v1.37 官方文档《Considerations for large clusters》将单集群设计目标定义为四项同时成立的联合阈值[[1]](https://kubernetes.io/docs/setup/best-practices/cluster-large/)：单节点不超过 110 Pods、单集群不超过 5,000 节点、总 Pods 不超过 150,000、总容器不超过 300,000。若高配节点平均塞到 100 Pods，1,500 节点处就会先撞上 150,000 总 Pods 天花板；唯有把密度控制在 30 Pods/节点以内，才可能同时跑满 5,000 节点[[1]](https://kubernetes.io/docs/setup/best-practices/cluster-large/)。

上游 SIG Scalability 以「你承诺、我承诺」契约界定可扩展性：仅当运维方合理配置集群、克制使用扩展机制并守住推荐负载时，系统才承诺满足官方 SLO（且明确把 CRD 与聚合资源排除在默认保障外）[[2]](https://github.com/kubernetes/community/blob/master/sig-scalability/slos/slos.md)：

| 官方 SLI 维度 | 口径范围（不含虚拟/聚合资源与 CRD） | 官方 SLO（按集群-天 p99） | 超标后的直接线上症状 |
|---|---|---|---|
| 单对象变更 API 延迟 | 任意 `(resource, verb)`，5 分钟窗 p99 | $`\le 1\text{ s}`$ | 调度绑定变慢、节点 Lease 心跳抖动 |
| 非流式只读延迟（单资源） | `scope=resource`，5 分钟窗 p99 | $`\le 1\text{ s}`$ | 控制器 Reconcile 排队、Webhook 超时 |
| 非流式只读延迟（大范围） | `scope=namespace` 或 `scope=cluster`，5 分钟窗 p99 | $`\le 30\text{ s}`$ | Informer 断链重连引发全量 LIST 风暴 |
| 无状态 Pod 启动延迟 | 扣减拉镜像与 Init 容器，创建到全容器 Watch 可见 | $`\le 5\text{ s}`$ | HPA 扩容滞后、故障摘除恢复拉长 |

生产集群普遍运行网格注入 Webhook、策略引擎与各类 Operator（单控制器过载数学见兄弟书 `CTL-11`，CRD 膨胀代价见 `PLT-03`），控制面预算远紧于裸集群基准。因此 AWS EKS 可扩展性指南将专门规划线划在 300 节点或 5,000 Pods，提示团队在此之前权衡单集群运维简化与多集群隔离[[9]](https://docs.aws.amazon.com/eks/latest/best-practices/scalability.html)。

云厂商托管控制面虽能把上限推得更高——例如 Google Cloud GKE Standard 于 2024 年 11 月宣布用 Spanner 分布式键值存储取代传统 etcd，将单集群支持规模从 15,000 节点扩展至 65,000 节点（单集群管理逾 250,000 块加速器，标准模式单节点最高 512 Pods）[[16]](https://cloud.google.com/kubernetes-engine/quotas)[[17]](https://cloud.google.com/blog/products/containers-kubernetes/gke-65k-nodes-and-counting)——但超过 15,000 节点需区域级标准集群、人工配额评审与单节点单 Pod 的 AI 训练负载形态。通用在线微服务并不具备这一低换手画像，仍需在数百至千节点区间规划拆分。

### 1.2 API Server WATCH 平方级扇出与 EndpointSlice 线性压缩

单大集群里隐蔽性最强的非线性放大器，来自全集群 `WATCH` 的平方级广播。每台节点的 `kube-proxy`（或 eBPF 代理）均监听 Service 后端变化；对于覆盖全部节点的 Service（如 `kubelet`、`node-exporter` 或全集群 DaemonSet 入口），任意 1 台节点上下线都会向全部 $`N`$ 台节点推送更新。

采用传统单一 `Endpoints` 对象时，单次变动需将含全部 $`N`$ 个端点的完整对象推给全部 $`N`$ 个订阅者。取单端点序列化体积 $`s = 150\text{ B}`$（示意基准），单次广播字节数为 $`B_{\text{legacy}}(N) = s \cdot N^2`$。Kubernetes v1.21 稳定的 `discovery.k8s.io/v1` `EndpointSlice` 默认每片最多容纳 100 个端点（可通过 `kube-controller-manager` 的 `--max-endpoints-per-slice` 调至最高 1,000）[[5]](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)[[7]](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-controller-manager/)，单次变动只推送受影响的 1 张切片，广播量降回线性：

$$B_{\text{slice}}(N) = N \times (\min(N, 100) \cdot s)$$

运行 `python3 calc/09.py`（设全节点 Service 变更频次 0.5 次/s），对比两种机制在不同节点规模下的推送开销：

| 集群节点数 $`N`$ | 传统 `Endpoints` 单次推送 | 传统带宽（0.5 次/s） | `EndpointSlice` 单次推送 | 分片带宽（0.5 次/s） | 带宽压低倍数 |
|---:|---:|---:|---:|---:|---:|
| 200 | 5.72 MiB | 2.86 MiB/s | 2.86 MiB | 1.43 MiB/s | 2.0× |
| 500 | 35.76 MiB | 17.88 MiB/s | 7.15 MiB | 3.58 MiB/s | 5.0× |
| 1,000 | 143.05 MiB | 71.53 MiB/s | 14.31 MiB | 7.15 MiB/s | 10.0× |
| 2,000 | 572.20 MiB | 286.10 MiB/s | 28.61 MiB | 14.31 MiB/s | 20.0× |
| 5,000 | 3,576.28 MiB | 1,788.14 MiB/s | 71.53 MiB | 35.76 MiB/s | 50.0× |

![传统 Endpoints 平方放大，EndpointSlice 降为线性](assets/09-multi-cluster-fleet-architecture/fig-02.svg)

节点数从 500 涨到 5,000（10 倍），传统 `Endpoints` 带宽放大 100 倍至 1,788.14 MiB/s，单次变动即冲出 3,576.28 MiB；OpenAI 在 7,500 节点实录中同样观测到全节点 `Endpoints` 推送曾突破 1 GB/s，切换 `EndpointSlice` 后该类负载下降约 1,000 倍[[22]](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)。即便切换分片，API Server 堆内存与线性广播仍随节点增长（OpenAI 7,500 节点集群单台 API Server 堆内存最高达 70 GB[[22]](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)），任何在全节点发起全集群 `LIST` 的错误 DaemonSet 仍可瞬间重演平方级雪崩[[23]](https://status.openai.com/incidents/ctrsv3lwd797)。

### 1.3 etcd 8 GiB 空间配额、NOSPACE 锁死与 Event/CRD 膨胀

API Server 可水平扩容，etcd 却是单集群难以横向扩展的强一致状态瓶颈（底层 Raft、BoltDB 碎片与 Watch 内存风暴参见兄弟书 `DATA-08`）。etcd v3.5 官方文档明确三项硬参数[[3]](https://etcd.io/docs/v3.5/dev-guide/limit/)：单次请求默认上限 1.5 MiB（`--max-request-bytes`），默认后端空间配额 2 GiB（`--quota-backend-bytes`），常规环境建议最大配额 8 GiB（超出即启动告警）。触顶后 etcd 触发 `NOSPACE` 告警并拒绝全部写入，直至完成压缩（Compaction）、逐节点在线碎片整理（`defrag`）并执行 `ETCDCTL_API=3 etcdctl alarm disarm` 方可解除[[4]](https://etcd.io/docs/v3.5/op-guide/maintenance/)。

用 `calc/09.py` 建立工程估算基线（示意参数：每节点 30 Pods、每 Pod 关联元数据 12 KiB、每节点基线 80 KiB；5 分钟即 300 s 自动压缩窗内核心对象写入 0.08 次/s/节点×10 KiB、Event 写入 0.20 次/s/节点×4 KiB；BoltDB 页填充与 freelist 放大 2.2 倍 + 0.25 GiB 固定开销），算得三类工况体积：

| 集群节点数 | 活跃 Pods（30/节点） | Event 拆分（独立 etcd） | Event 混布（同 etcd） | 叠加重度 CRD 膨胀（2.4×） | 相对 2 GiB / 8 GiB 状态 |
|---:|---:|---:|---:|---:|---|
| 200 | 6,000 | 0.54 GiB | 0.64 GiB | 1.53 GiB | 低于 2 GiB 默认配额 |
| 500 | 15,000 | 0.96 GiB | 1.22 GiB | 2.92 GiB | CRD 膨胀越过 2 GiB 默认值 |
| 1,000 | 30,000 | 1.68 GiB | 2.18 GiB | 5.23 GiB | Event 混布越过 2 GiB 默认值 |
| 2,000 | 60,000 | 3.10 GiB | 4.11 GiB | 9.87 GiB | CRD 膨胀突破 8 GiB 上限 |
| 5,000 | 150,000 | 7.38 GiB | 9.90 GiB | 23.76 GiB | 混布与膨胀均触发 `NOSPACE` |

![Event 混布与 CRD 膨胀提前突破 etcd 8 GiB 上限](assets/09-multi-cluster-fleet-architecture/fig-03.svg)

结果指向两条硬措施：其一，千节点以上按 Kubernetes 官方建议将 `Event` 拆至独立 etcd 实例[[1]](https://kubernetes.io/docs/setup/best-practices/cluster-large/)（OpenAI 7,500 节点集群拆分 Events 后显著消除 etcd 故障[[22]](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)），可将 5,000 节点体积从 9.90 GiB 压回 7.38 GiB；其二，一旦策略报告或大规模 CRD 让活键翻倍，2,000 节点就会膨胀到 9.87 GiB 提前撞墙，此时唯有拆分集群建立独立 etcd 故障域才能根治。

### 1.4 CNI 与 IP 地址池硬上限：VPC /16 配 /24 的 256 节点陷阱与前缀碎片化

在控制面吃紧前，大量集群先撞上二进制掩码上限。`kube-controller-manager` 启用 `--allocate-node-cidrs=true` 时，`--node-cidr-mask-size` 在 IPv4 下默认值为 `24`（IPv6 为 `64`）[[7]](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-controller-manager/)。每节点独占整段 `/24`（256 IP，254 可用），因此一个 `/16`（65,536 IP）Pod 网段的最大节点数被锁定为：

$$N_{\max}(/16,\; /m) = 2^{m - 16}$$

当 $`m = 24`$ 时，$`N_{\max} = 2^8 = 256`$ 个节点。即便每节点仅跑 30 个 Pod（全集群 7,680 Pods，`/16` 利用率仅 11.72%），第 257 台节点仍会因分不到 Pod CIDR 而无法就绪（`/24` 仅配 110 Pods/节点安全上限是为了预留约 2 倍滚动更新 IP 缓冲）。`calc/09.py` 给出 `/16` 下各掩码对比：

| 每节点掩码 | 单节点独占 IP | 单节点可用 IP | 最大节点数 $`N_{\max}`$ | 安全上限（Pods/节点） | 全集群最大 Pods | 30 Pods/节点利用率 |
|---|---:|---:|---:|---:|---:|---:|
| `/24`（默认） | 256 | 254 | 256 | 110 | 28,160 | 11.72% |
| `/25` | 128 | 126 | 512 | 64 | 32,768 | 23.44% |
| `/26` | 64 | 62 | 1,024 | 32 | 32,768 | 46.88% |
| `/27` | 32 | 30 | 2,048 | 16 | 32,768 | 50.00% |

![/16 网段配默认 /24 掩码把集群上限锁死在 256 个节点](assets/09-multi-cluster-fleet-architecture/fig-04.svg)

在云原生 VPC 路由型 CNI（如 Amazon EKS 默认 AWS VPC CNI，底层见兄弟书 `NET-14`）中，热池预占与子网碎片化会让地址耗尽来得更早：

- **子网保留 IP 与热池预占**：AWS 每个子网（允许 `/16` 到 `/28`）固定保留前 4 个与最后 1 个共 5 个 IP[[13]](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)。三可用区每区 1 个 `/20`（4,096 IP）扣除保留后共 12,273 个可用 IP。在 Secondary IP 模式下，以 `m6i.2xlarge`（最多 4 块 ENI，每 ENI 15 个私有 IP = 1 个主 IP + 14 个可分配 Pod 的辅助 IP）且默认 `WARM_ENI_TARGET=1` 计，30 Pods 需跨 3 块 ENI（42 个辅助 IP，余 12 < 14），触发挂满第 4 块热 ENI，单节点实占 `4 × 15 = 60` 个子网 IP，三 AZ `/20` 上限仅 `12,273 // 60 = 204` 节点。
- **前缀委派的连续 `/28` 碎片陷阱**：开启 `ENABLE_PREFIX_DELEGATION=true` 改为向 ENI 分配 `/28`（16 个连续 IP）前缀[[11]](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)。30 Pods 占 2 个活跃 `/28` 加默认 `WARM_PREFIX_TARGET=1` 与 1 主 IP 共 49 IP/节点，三 AZ `/20` 理论上限 250 节点。一旦子网混布零散单 IP 资源导致缺少对齐的 16 连续地址，EC2 即报 `InsufficientCidrBlocks`[[11]](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)，并在缺失退避冷却时演变为第 5.3 节所述的 EC2 API 重试风暴[[25]](https://github.com/aws/amazon-vpc-cni-k8s/issues/3941)[[26]](https://github.com/aws/amazon-vpc-cni-k8s/issues/3943)。
- **二次网段隔离方案**：EKS 自定义网络（Custom Networking）推荐挂载 RFC 6598 共享地址空间（`100.64.0.0/10`）作为辅助 CIDR（例如 `100.64.0.0/16` 切为 3×`/18`，共 49,137 个可用 IP），经 `ENIConfig` 专供 Pod 使用[[12]](https://docs.aws.amazon.com/eks/latest/best-practices/custom-networking.html)，将前缀模式承载上限拉升至 1,023 节点，同时避免消耗企业私网 RFC 1918 地址。若未来需跨集群直连（如 Cilium Cluster Mesh），互通集群的 Pod CIDR 不可重叠[[19]](https://docs.cilium.io/en/v1.16/network/clustermesh/clustermesh/)，前期 IPAM 规划至关重要。

---

## 第 2 章 · 多集群拆分范式与最小集群数算术：从故障域隔离到 Cell 单元化

拆集群不能只拆逻辑名不拆故障域。若把同一交易服务拆进同一 VPC、同一云账号、同一条推送流水线下的 8 个集群，单次共享 NAT 故障或全推误配置仍会一锅端。有效拆分需兼顾定性故障域对齐与定量最小集群数推导。

### 2.1 三种拆分维度对比：按区域/AZ、按 Cell 单元化与按业务线/合规

生产多集群舰队由三种基础维度组合而成（物理故障域相关性见兄弟书 `FAC-11`，多活单元化方法论见 `SRE-12`）：

1. **按区域 / 可用区（Region / AZ）拆分**：最基础的地理容灾边界，跨 Region 至少每区独立建群（区域撤离见 `PLT-19`）；对跨 AZ 流量费敏感的高吞吐场景可进一步下沉至单 AZ 集群。短板在于热点区域本身动辄数千节点，单区单集群依然过胖。
2. **按 Cell（单元化）拆分**：AWS Well-Architected 白皮书《Reducing the Scope of Impact with Cell-Based Architecture》借船舶水密隔舱（Bulkhead）概念，将业务复制为多个固定最大规模、无共享状态的独立 Cell[[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)。每个 Cell 自带独立控制面、etcd、Worker、Ingress 与数据分片；业务扩容靠横向增加同构 Cell 而非做大单集群，将代码毒丸、配置失误与控制面故障的影响面锁死在 $`1/K`$ 以内[[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)。
3. **按业务线 / 合规敏感度拆分**：Kubernetes Namespace 属软隔离（共享 API Server、etcd 与云账号配额）。AWS EKS 多账户指南对比了集中式共享集群与去中心化多账户多集群：后者将支付合规、核心在线与研发测试隔离到独立 AWS 账号（配合 AWS Organizations），同步切开 IAM、VPC 与云 API 令牌桶配额[[10]](https://docs.aws.amazon.com/eks/latest/best-practices/multi-account-strategy.html)（集群内软隔离见 `PLT-11`）。

![区域、Cell 与业务线三种拆分对应不同故障域与路由成本](assets/09-multi-cluster-fleet-architecture/fig-06.svg)

成熟平台常叠加三层正交边界：外层按合规与环境分云账号，中层按 Region/AZ 铺开，热点区域内按 Cell 复制同构集群，再通过 GKE Fleet 类逻辑分组与团队作用域统一治理[[15]](https://cloud.google.com/kubernetes-engine/docs/fleets-overview)。

### 2.2 最小集群数与 N+1 冗余算术：80% 水位与 ≤10% 爆炸半径的精确推导

设单区域峰值有效需求为 $`D = 1{,}600`$ 台 Worker 等效算力（示意），单集群安全调度水位上限为 $`u_{\max} = 0.80`$（80%），则无故障冗余基线总节点为 $`N_{\text{base}} = D / u_{\max} = 2{,}000`$ 台。若 SLO 规定单次集群故障允许波及的最大流量比例为 $`b_{\max}`$，在均分流量的 $`K`$ 个同构集群中，瞬时爆炸半径为 $`1/K`$，故最小集群数为：

$$K_{\min} = \left\lceil \frac{1}{b_{\max}} \right\rceil$$

当 $`b_{\max} = 10\%`$ 时，$`K_{\min} = 10`$。两种容灾模式的容量代价截然不同：

- **严格分区 Cell（无跨 Cell 溢出）**：单 Cell 宕机仅影响其绑定的 $`1/K`$ 租户，其余 Cell 无需预留接管算力，总预置维持 2,000 节点（10 Cell 时每 Cell 200 节点）。
- **N+1 无状态可切流舰队**：任一集群故障后，其余 $`K-1`$ 个集群接管全部流量且水位不超过 $`u_{\max} = 0.80`$，倒推平时最大运行水位为 $`u_{\text{normal}}(K) = u_{\max} \cdot (K - 1) / K`$，N+1 预置总节点与相对有效峰值的冗余倍数为：

$$N_{\text{N+1}}(K) = K \cdot \left\lceil \frac{D}{K \cdot u_{\text{normal}}(K)} \right\rceil, \qquad M(K) = \frac{N_{\text{N+1}}(K)}{D} \approx \frac{K}{u_{\max} \cdot (K - 1)}$$

`calc/09.py` 给出 $`K = 1`$ 至 $`K = 40`$ 的精确推演：

| 集群数 $`K`$ | 单集群故障半径 $`1/K`$ | 静态 Cell 单群节点 | N+1 平时水位 $`u_{\text{normal}}`$ | N+1 预置总节点 | N+1 单群节点 | N+1 总算力 / 峰值 $`D`$ | 相对 2,000 基线额外冗余 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 100.00% | 2,000.0 | 80.00% | 不满足 N+1 | — | — | — |
| 2 | 50.00% | 1,000.0 | 40.00% | 4,000 | 2,000 | 2.500× | +100.00% |
| 3 | 33.33% | 666.7 | 53.33% | 3,000 | 1,000 | 1.875× | +50.00% |
| 4 | 25.00% | 500.0 | 60.00% | 2,668 | 667 | 1.667× | +33.40% |
| 6 | 16.67% | 333.3 | 66.67% | 2,400 | 400 | 1.500× | +20.00% |
| 8 | 12.50% | 250.0 | 70.00% | 2,288 | 286 | 1.430× | +14.40% |
| 10 | 10.00% | 200.0 | 72.00% | 2,230 | 223 | 1.394× | +11.50% |
| 16 | 6.25% | 125.0 | 75.00% | 2,144 | 134 | 1.340× | +7.20% |
| 20 | 5.00% | 100.0 | 76.00% | 2,120 | 106 | 1.325× | +6.00% |
| 40 | 2.50% | 50.0 | 78.00% | 2,080 | 52 | 1.300× | +4.00% |

![10 集群半径 10%，N+1 节点从 4,000 降至 2,230](assets/09-multi-cluster-fleet-architecture/fig-05.svg)

在 N+1 容灾下，双集群（`K=2`）最耗算力：平时水位只能压到 40.00%，需预置 4,000 节点（+100.00% 冗余）。拆到 `K=10` 后，爆炸半径压至 10.00%，平时水位升至 72.00%，N+1 预置总节点降至 2,230 台（每集群 223 台，相对基线仅 +11.50%），比双集群节省 1,770 台机器（44.25% 冗余算力）。超过 `K=10` 后边际收益迅速收窄：再翻倍到 `K=20`（`b_max <= 5.0%`）仅再省 110 台（2,120 台），拆到 `K=40` 仅再省 40 台（2,080 台）。常见目标档位汇总如下：

| 目标爆炸半径 $`b_{\max}`$ | 最小集群数 $`K_{\min}`$ | N+1 平时水位 $`u_{\text{normal}}`$ | N+1 预置总节点 | 单集群节点数 |
|---:|---:|---:|---:|---:|
| $`\le 25.0\%`$ | 4 | 60.00% | 2,668 | 667 |
| $`\le 20.0\%`$ | 5 | 64.00% | 2,500 | 500 |
| $`\le 10.0\%`$ | 10 | 72.00% | 2,230 | 223 |
| $`\le 5.0\%`$ | 20 | 76.00% | 2,120 | 106 |

### 2.3 Cell Router 极薄化、分区键选择与租户在线迁移边界

Cell 化将单集群风险压到 $`1/K`$，但也引入了全部 Cell 之上的全局入口——Cell Router。AWS 白皮书将其定义为「尽可能极薄的一层」，只负责按分区键（如 `tenant_id`、`account_id` 或 `resource_id`）查表转发，不承担业务逻辑与重型写状态[[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)。落地需守住四条工程边界：

- **分区键贴合业务粒度**：力争 95% 以上请求在单个 Cell 内闭环（工程经验目标），避免高扇出跨 Cell RPC 穿透隔舱。
- **路由映射静态稳定**：路由实例本地内存缓存体量小、低频变更的分区映射表，即使控制面失联，数据面仍可照旧转发（见 `PLT-18`）。
- **第 1 天即备在线迁移通道**：大租户热点增长触及单 Cell 固定容量上限时，经「目标 Cell 克隆副本（Clone）→ 追平翻转权威（Flip）→ 切换路由（Redirect）→ 延迟清理源数据（Forget）」平滑迁出[[27]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-migration.html)。
- **以 Cell 为发布最小波次**：任何平台与业务变更先入金丝雀 Cell 观察完整周期，再按 1 → 2 → 4 → 全量推进。

---

## 第 3 章 · 成本与韧性的 U 型权衡：单大集群 vs 中型舰队 vs 过度拆分陷阱

多集群到底多花多少钱？只盯 EKS 73 USD/month 托管费会低估过度拆分的隐性成本，只盯单集群省事又会掩盖 100% 爆炸半径的尾部风险。下面用 2,000 基线 Worker 的五档可复算模型量化 U 型拐点。

### 3.1 2,000 节点舰队的五档成本拆解：托管控制面、自建控制面与平台附加税

基准设定：2,000 台 Worker 节点（`m6i.2xlarge` 8 vCPU / 32 GiB，示意混合单价 220.00 USD/month，基线算力月费 440,000.00 USD/month，2026 年 12 月核对）。`calc/09.py` 逐项核算 `1×2,000`、`4×500`、`10×200`、`20×100`、`40×50` 五档拓扑的附加税：

- **AWS EKS 官方控制面托管费（2026 年 12 月核对）**：标准支持期（前 14 个月）0.10 USD/cluster/hour（按 730 h 计 73.00 USD/month）；逾期滑入 12 个月扩展支持（Extended Support）后跳涨 6 倍至 0.60 USD/cluster/hour（438.00 USD/month）[[14]](https://aws.amazon.com/eks/pricing/)。
- **自建控制面节点（对照项）**：参照 OpenAI 大集群模式[[22]](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)，2,000 节点单大集群配 5 API/Master + 5 etcd（10 节点，2,200.00 USD/month）；500 节点及以下每集群配 3 Master + 3 etcd（6 节点，1,320.00 USD/month）。
- **每集群固定平台 Add-on**：CoreDNS HA、Ingress/Gateway、cert-manager、GitOps Agent、本地 Prometheus + Thanos Sidecar、Metrics Server 与 Autoscaler。`≤500` 节点集群按 4 等效节点（880.00 USD/month；`≤100` 节点精简为 3 节点 = 660.00 USD/month），`2,000` 节点单大集群按 12 等效节点（2,640.00 USD/month）。
- **每节点 DaemonSet 基线**：CNI、`kube-proxy`、日志与监控探针共占 0.6 vCPU / 2.4 GiB（7.5%，折合 33,000.00 USD/month），在同等总 Worker 数下跨拓扑基本恒定。
- **调度装箱碎片惩罚（示意）**：小集群池尾数空洞与最小副本冗余推高额外节点率，五档依次取 `2.0%`（40 节点）、`3.5%`（70 节点）、`5.5%`（110 节点）、`8.0%`（160 节点）、`11.0%`（220 节点）。
- **SRE 运维工时税（示意）**：月固定 24.0 h + 每集群 3.5 h（升级、证书、漂移与路由维护），按 120.00 USD/hour 折算。

运行 `python3 calc/09.py` 得出五档完整对照：

| 拆分拓扑 | 单次故障半径 | EKS 标准费 | EKS 扩展费 | 自建控制面（节点） | 固定 Add-on（节点） | 装箱碎片（节点） | SRE 工时税 | EKS 标准月平台税（占算力） | EKS 扩展月平台税 | 自建月平台税 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `1×2,000` | 100.00% | 73.00 | 438.00 | 2,200.00 (10) | 2,640.00 (12) | 8,800.00 (40) | 3,300.00 (27.5h) | 14,813.00 (3.37%) | 15,178.00 | 16,940.00 |
| `4×500` | 25.00% | 292.00 | 1,752.00 | 5,280.00 (24) | 3,520.00 (16) | 15,400.00 (70) | 4,560.00 (38.0h) | 23,772.00 (5.40%) | 25,232.00 | 28,760.00 |
| `10×200` | 10.00% | 730.00 | 4,380.00 | 13,200.00 (60) | 8,800.00 (40) | 24,200.00 (110) | 7,080.00 (59.0h) | 40,810.00 (9.28%) | 44,460.00 | 53,280.00 |
| `20×100` | 5.00% | 1,460.00 | 8,760.00 | 26,400.00 (120) | 13,200.00 (60) | 35,200.00 (160) | 11,280.00 (94.0h) | 61,140.00 (13.90%) | 68,440.00 | 86,080.00 |
| `40×50` | 2.50% | 2,920.00 | 17,520.00 | 52,800.00 (240) | 26,400.00 (120) | 48,400.00 (220) | 19,680.00 (164.0h) | 97,400.00 (22.14%) | 112,000.00 | 147,280.00 |

![4×500 集群平台税仅占算力 5.40%，却把爆炸半径压低 75%](assets/09-multi-cluster-fleet-architecture/fig-07.svg)

### 3.2 为什么 4×500 与 10×200 落在甜蜜区，而 40×50 会被管理面反噬

- **`1×2,000` → `4×500` 是性价比最高的第一步拆分**：EKS 标准月平台税仅增 8,959.00 USD（占 440,000 USD 算力基线的 2.04%；自建也仅多 11,820.00 USD / 2.69%），却将控制面故障半径压低 75%（100.00% → 25.00%），传统 `Endpoints` 平方级负载降 16 倍，etcd 混布体积由 4.11 GiB 回落到 1.22 GiB。
- **`10×200` 守在 10% 平台税警戒线内且兑现 10% Cell 韧性**：月平台税 40,810.00 USD（9.28%），叠加第 2.2 节 N+1 相比双集群省下的 1,770 台机器，综合 TCO 远优于双集群。
- **`40×50` 揭示过度拆分的三重反噬**：真正吞噬预算的是 48,400.00 USD 装箱碎片（220 节点）、26,400.00 USD 重复 Add-on（120 节点）与 19,680.00 USD SRE 工时（164.0 h/月），令 EKS 标准平台税达 97,400.00 USD/month（22.14%）。一旦升级协调拖延跌入 EKS Extended Support，仅控制面账单即增加 14,600.00 USD 推高总税至 112,000.00 USD[[14]](https://aws.amazon.com/eks/pricing/)；自建控制面（240 节点）更将平台税推至 147,280.00 USD/month（33.47%）。Google Cloud 多集群用例指南倡导「使用尽可能少的集群」[[28]](https://docs.cloud.google.com/kubernetes-engine/fleet-management/docs/multi-cluster-use-cases)，直指这条右半支陡峭成本曲线。

### 3.3 何时保留超大单集群：AI 批量训练与 Gang Scheduling 例外

200–500 节点甜蜜区面向高密度、高频发布微服务；分布式 AI 训练与 HPC 存在明确例外：

- **OpenAI 7,500 节点单集群（2021）**：为满足 GPT-3/CLIP/DALL·E 等大规模 MPI 作业的 Gang Scheduling（Coscheduling）并避免 GPU 池跨集群碎片化，OpenAI 运行 5 API Server + 5 etcd（Events 独立）与原生 Azure VMSS 别名 IP 网络（支撑约 200,000 个活跃 IP）。其关键减压条件在于训练作业常以单 Pod 独占整台多卡节点（直通 NVLink/GPUDirect），节点虽多但 Pod 密度与常态换手远低于同规模微服务集群[[22]](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)。
- **GKE 65,000 节点单集群（2024）**：Google Cloud 以 Spanner 存储替换开源 etcd，使单集群可管理逾 250,000 块加速器（如每节点 4 芯片的 Cloud TPU v5e），同样明确面向单节点单 Pod 的超大规模 AI/HPC 场景[[16]](https://cloud.google.com/kubernetes-engine/quotas)[[17]](https://cloud.google.com/blog/products/containers-kubernetes/gke-65k-nodes-and-counting)。

普通在线业务既享受不到单节点单 Pod 的低换手红利，又承受不了 100% 爆炸半径，不宜盲目追逐数千节点超大单集群。

---

## 第 4 章 · 多集群的新增运维面：全局流量、服务发现、配置分发与可观测聚合

拆分出 4–10 个集群后，单集群风险显著缩小，但平台立刻长出三个跨集群耦合面：全局流量与服务发现、跨集群配置分发一致性、跨集群可观测聚合。这三层的架构目标一致——提供统一抽象，同时防止自身演变为新的全局单点。

![跨集群流量治理、配置分发与可观测聚合构成舰队三大新面](assets/09-multi-cluster-fleet-architecture/fig-08.svg)

### 4.1 跨集群服务发现与网络互联：MCS API（KEP-1645）、Cilium Cluster Mesh 与 Istio 模型

- **南北向全局入口**：外部流量经 Global DNS / Anycast GSLB 或极薄 Cell Router 导向各集群 Gateway API 入口（切流速率、缓存预热与防抖迟滞见兄弟书 `CTL-20`）。
- **东西向标准：Kubernetes MCS API（KEP-1645）**：SIG-Multicluster 定义了基于 ClusterSet 与 Namespace Sameness（同名命名空间在全部成员集群中归属同一权威）的厂商中立规范[[18]](https://github.com/kubernetes/enhancements/blob/master/keps/sig-multicluster/1645-multi-cluster-services-api/README.md)。提供方通过 `ServiceExport` 显式导出服务，消费集群自动生成 `ServiceImport`，经独立域名 `<service>.<ns>.svc.clusterset.local` 访问跨集群后端。配合同区优先的 Topology Aware Routing（Service 注解 `service.kubernetes.io/topology-mode: Auto`），可借 EndpointSlice 拓扑提示减少跨 AZ 流量，并在端点占比失衡时触发 Safeguards 自动回退全群均衡[[6]](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/)。
- **L3/L4 直连：Cilium Cluster Mesh**：基于 eBPF 实现无额外七层代理的跨集群 Pod 直连与 L3–L7 策略（eBPF 数据面见兄弟书 `NET-15`），但受三条官方硬限制约束[[19]](https://docs.cilium.io/en/v1.16/network/clustermesh/clustermesh/)：默认最多互联 255 个集群（`maxConnectedClusters` 最高 511，代价是收窄本地安全身份上限）；所有集群与节点的 Pod CIDR 不可重叠且节点 `InternalIP` 互通；互联集群共处同一安全信任域，且建议保持 Cilium v1.16 默认开启的 `KVStoreMesh` 本地缓存同步，避免全节点直连远端引发连接风暴。
- **L7 网格互联：Istio 多集群模型**：官方按单/多控制面与单/多网络划出四象限，并以 SPIFFE Trust Domain Federation 管理跨信任域身份[[20]](https://istio.io/latest/docs/ops/deployment/deployment-models/)。高韧性 Cell 舰队宜选 Multi-Primary（每集群独立 `istiod`），避免用 Primary-Remote 共享单控制面重新焊回跨集群单点。

| 互联方案 | 协议与层次 | CIDR 与信任域约束 | 控制面爆炸半径 | 典型适用场景 |
|---|---|---|---|---|
| Global DNS + Gateway / Cell Router | L4/L7 南北向入口 | 允许 Pod CIDR 重叠；各集群完全独立 | 极低（静态稳定映射） | 严格隔离的 Cell 单元化、跨 Region 灾备 |
| KEP-1645 MCS API | `clusterset.local` + 跨群 EndpointSlice | 依赖 Namespace Sameness | 低–中（集群集同步控制器） | 同组织跨集群主动容灾与平滑迁流 |
| Cilium Cluster Mesh / Istio Multi-Primary | eBPF 直连或 mTLS L7 网格 | Cluster Mesh 要求 CIDR 非重叠、单信任域 | 中（需防跨群状态同步风暴） | 高频东西向调用、跨集群统一策略 |

### 4.2 跨集群配置分发与防共因雪崩：Fleet Hub、GitOps 波次门禁与集群漂移

多集群配置治理（如 GKE Fleet Config Sync 配合 Kubernetes 原生 `ValidatingAdmissionPolicy` 或自托管 OPA Gatekeeper——原 GKE Policy Controller 已于 2026 年 11 月弃用[[29]](https://docs.cloud.google.com/kubernetes-engine/docs/deprecations/policy-controller)，或分层 Argo CD / Flux，见 `PLT-07`）需靠四项机制兼顾一致性与隔离性：

1. **拉模式优先**：各集群本地 Agent 主动拉取 Git/OCI 期望状态，避免中央 Hub 故障波及数据面，也避免在中心 CI 堆积全舰队高权限 `kubeconfig`。
2. **分波次 + 长于缓存 TTL 的浸泡窗**：集群级组件变更依次推进 Wave 0（大尺寸压测群）→ Wave 1（金丝雀 Cell，浸泡 `>= 60 min`）→ Wave 2（20%）→ Wave 3（全量）。观察窗需显著长于节点 DNS 缓存周期（如 20 分钟），防止缓存遮蔽早期失稳[[23]](https://status.openai.com/incidents/ctrsv3lwd797)。
3. **封堵绕过分波的后门通道**：将宿主机 OS 安全补丁（如 `unattended-upgrades`）与节点 Agent 更新全部收口进不可变镜像与蓝绿波次（见 `PLT-04` 与 `PLT-10`），消除隐形全舰队同步通道。
4. **控制面健康进入自动中止门禁**：波次校验除业务错误率外，直接绑定 API Server p99、etcd fsync/空间占用与 CoreDNS 失败率。

### 4.3 跨集群可观测性聚合与查询扇出保护：Thanos 架构、全局去重与独立观测域

多集群监控既要避免值班人员逐群盲查，也要防止全量原始指标压垮中心单点（分布式时序底座见兄弟书 `OBS-08`）。Thanos 架构给出了标准化分层解法[[21]](https://thanos.io/tip/thanos/design.md/)：

- **本地采集抗断**：每个业务集群保留高可用本地 Prometheus，负责本地抓取、热块查询与本地兜底告警。
- **对象存储块与无状态全局查询**：Thanos Sidecar 将 Prometheus 每 2 小时生成的压缩块上传对象存储[[30]](https://thanos.io/tip/components/sidecar.md/)；中心无状态 Thanos Query 按时间窗并发查询各集群 Sidecar 与 Store Gateway，依据 `external_labels`（`cluster`/`cell`/`region`）自动对高可用副本去重，输出统一全局视图[[21]](https://thanos.io/tip/thanos/design.md/)[[31]](https://thanos.io/tip/components/query.md/)。
- **高基数与自依赖防线**：在成员集群侧用 Recording Rules 预聚合以限制跨群 `pod` 级宽查询扇出；并将 Thanos Query、Store Gateway 与全局 Alertmanager 部署在独立云账号的专属管理集群中，避免业务集群崩溃时监控随之致盲（见 `PLT-05` 与 `PLT-08`）。

---

## 第 5 章 · 典型故障与公开事故：大集群控制面雪崩、多云共因断网与前缀碎片风暴

以下结合两起运营方一手公开事故复盘、一组 2026 年社区实证缺陷调查与一组机制推演，展示前四章机制在生产现场的真实联动。

### 5.1 【公开事故】OpenAI 全球 Kubernetes 舰队控制面中断（2024 年 12 月 11 日）：按节点规模放大的 API 风暴与 20 分钟 DNS 缓存盲区

2024 年 12 月 11 日 15:16—19:38 PST（共 4 小时 22 分钟），OpenAI 遭遇波及 ChatGPT、API 与 Sora 的全球严重降级与中断；官方状态页随后披露了完整一手复盘[[23]](https://status.openai.com/incidents/ctrsv3lwd797)。

OpenAI 在全球运维数百个 Kubernetes 集群。12 月 11 日 15:12 PST，团队向全舰队推送了一套采集 Kubernetes 控制面指标的新遥测服务。缺陷配置导致集群中每台节点都并发执行高开销 Kubernetes API 查询，且查询成本随集群节点数放大；在生产大型集群上，数千节点同时发压瞬间打垮 API Server，摧毁了绝大多数大集群的控制面[[23]](https://status.openai.com/incidents/ctrsv3lwd797)。

![OpenAI 2024 事故：DNS 缓存延后 20 分钟暴露](assets/09-multi-cluster-fleet-architecture/fig-09.svg)

事故暴露了四条典型失稳链[[23]](https://status.openai.com/incidents/ctrsv3lwd797)：第一，前一日在小型 Staging 集群验证通过，因为负载随集群规模非线性放大，且发布前只校验了遥测进程自身 CPU/内存，未校验 API Server 负载；第二，虽有数据面独立于控制面的设计，但微服务依赖基于控制面的 Kubernetes DNS，各节点本地 DNS 缓存靠陈旧记录撑了约 20 分钟，反倒延后了故障暴露，使流水线继续把错误推向全舰队，待缓存陆续过期（15:40 PST 影响见顶），空缓存查询进一步反压控制面；第三，尽管 15:13 PST 已触发告警，但常规回滚需经已打死的 API Server 卸载遥测服务，运维人员被反锁在控制面之外；第四，团队最终通过缩小集群节点规模、在网络层阻断管理 API 流量及扩容 API Server 三路并举才逐步脱困——16:36 PST 首个集群恢复，17:36 PST API 主体恢复，17:45 PST ChatGPT 主体恢复，19:01 PST ChatGPT 与 Sora 全量恢复，19:38 PST 全部 API 模型恢复[[23]](https://status.openai.com/incidents/ctrsv3lwd797)。

### 5.2 【公开事故】Datadog 多区域多云 Kubernetes 舰队断网（2023 年 3 月 8 日）：绕过分波发布通道的共因 OS 补丁击穿 Cilium 路由

2023 年 3 月 8 日，Datadog 发生首次跨越 5 个独立区域（US1、EU1、US3、US4、US5）、数十个可用区与 3 家云厂商的全球基础设施连通性中断，官方于 2023 年 5 月 16 日发布一手复盘[[24]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

复盘查明，3 月 8 日 06:00 UTC 一条遗留自动安全更新通道在数万台节点上同步推送了 Ubuntu 22.04 的 `systemd`（v249）安全补丁。补丁触发 `systemd-networkd` 在线重启时，唤醒了网络栈潜伏交互缺陷：`systemd-networkd` 强制清除了 Cilium CNI 插件写入的容器网络路由规则，令受影响节点瞬间失联[[24]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。新装或完整重启节点均不会复现该问题（正常开机时 `systemd-networkd` 先于 CNI 启动），唯有在线热重启才会触发。06:03 UTC 内部监控首先告警，06:00—07:00 UTC 间数万台节点陆续掉线，06:31 UTC 客户全面感知平台与告警不可用；直至 3 月 9 日 08:58 UTC 全区域服务才恢复运行，3 月 10 日 06:25 UTC 完成历史数据回填后关闭事件[[24]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

Datadog 常规发布严格按区域、集群、节点蓝绿替换，但这条被遗忘的 OS 自动补丁通道绕开了全部波次编排，证明多区域多云的物理边界若存在统一共因变更后门，仍会在一小时内坍缩为单一全局故障域。

### 5.3 【公开事件·审计报告】Amazon VPC CNI 前缀碎片化重试风暴（aws/amazon-vpc-cni-k8s#3941 与 #3943，2026 年 10–11 月）

2026 年 10–11 月，`aws/amazon-vpc-cni-k8s` 社区连续披露了两起把子网 `/28` 碎片化放大为 AWS 账号级 EC2 限流风暴的一手工程缺陷：

- **`aws/amazon-vpc-cni-k8s#3941`（2026 年 10 月 29 日提交，已于 2026 年 11 月 23 日随合入 PR `#3942` 修复关闭）**：在开启 Prefix Delegation 且 `ENABLE_SUBNET_DISCOVERY=true`（默认）时，若节点子网耗尽全部连续 `/28` 地址块且子网发现跳过全部 ENI，`ipamd` 未能启动 120 s `insufficientCidrErrorCooldown` 冷却[[25]](https://github.com/aws/amazon-vpc-cni-k8s/issues/3941)。CloudTrail 观测到每台受影响节点以 6 s 中位间隔持续重试，每分钟发出 20 次失败 `AssignPrivateIpAddresses`（`Client.InsufficientCidrBlocks`）与 10 次失败 `CreateNetworkInterface`（`Client.InvalidParameterValue`），合计 30 次失败 EC2 调用/分钟/节点。社区 PR `#3942` 于 2026 年 11 月 23 日合入修复了该路径[[25]](https://github.com/aws/amazon-vpc-cni-k8s/issues/3941)。
- **`aws/amazon-vpc-cni-k8s#3943`（2026 年 10 月 30 日提交，截至 2026 年 12 月仍为 `open` 状态）**：在关闭子网发现（`ENABLE_SUBNET_DISCOVERY=false`）的 `us-east-1` 集群中，3 天内累计发起 98,352 次 `CreateNetworkInterface` 调用，其中 81,759 次报 `InvalidParameterValue` 失败，11,796 次触发账号级限流 `RequestLimitExceeded`[[26]](https://github.com/aws/amazon-vpc-cni-k8s/issues/3943)。源码定位显示 `ipamd` 仅对 `InsufficientCidrBlocks` 与 `InsufficientFreeAddressesInSubnet` 两个错误码执行冷却，其余失败均每 5 s 无条件重试[[26]](https://github.com/aws/amazon-vpc-cni-k8s/issues/3943)。

这一调查直接印证了第 1.4 节与第 2.1 节的隔离原则：多集群若共享同一 AWS 账号与混布子网，单个集群的子网碎片耗尽就会靠 `RequestLimitExceeded` 拖垮同账号内全部健康集群的弹性伸缩；采用独立云账号加专用 RFC 6598 辅助子网，可将跨集群的账号级 API 限流与子网地址碎片风险有效隔离[[10]](https://docs.aws.amazon.com/eks/latest/best-practices/multi-account-strategy.html)[[12]](https://docs.aws.amazon.com/eks/latest/best-practices/custom-networking.html)。

### 5.4 【示意】/16 默认 /24 锁死 256 节点叠加单集群升级失控的拆分演进推演

以下为按机制构造的示意场景，数字为算例。

设某在线平台起步时采用单一集群、`/16`（65,536 IP）Pod 网段与默认 `/24` 节点掩码。日常 150 节点（30 Pods/节点，4,500 Pods）运行平稳；大促扩容至 320 节点时，第 257 台节点全部卡在 `NotReady` 报错无可用 Pod CIDR——此时集群仅占用 7,680 IP（利用率 11.72%），却被 `/24` 硬锁死在 256 节点墙上。

次年该平台峰值升至 1,600 节点等效需求（80% 水位对应 2,000 基线节点）。若继续沿用 `1×2,000` 单集群，除升级爆炸半径高达 100.00% 外，混布 Event 与策略 CRD 报告亦使 etcd 涨至 9.87 GiB 触发 `NOSPACE`。按本文模型分两步拆分：第一步迁往 `4×500`（独立云账号与 `100.64.0.0/16` 专用辅助网段），EKS 标准月平台税仅由 14,813.00 USD（3.37%）升至 23,772.00 USD（5.40%），单次故障半径即刻压缩 75%（降至 25.00%），etcd 降至 0.96–1.22 GiB；第二步按租户分区键演进至 `10×200` Cell（N+1 接管池共 2,230 节点、每群 223 节点、平时水位 72.00%），单点半径锁死 10.00%，月平台税 40,810.00 USD（9.28%），叠加 60 分钟金丝雀浸泡窗与独立 Thanos 观测账号，将单集群规模拐点与共因失稳风险收敛在 Cell 边界内。

---

## 第 6 章 · Runbook：多集群规模拐点审计、IP 容量体检与 Cell 拆分上线清单

值班排障或季度架构审计按以下 12 项逐条执行，算例复算统一运行 `python3 calc/09.py`。

- [ ] **核查单集群四维规模水位与 EKS 预警线**：执行 `kubectl get nodes --no-headers | wc -l` 与 `kubectl get pods -A --no-headers | wc -l`。阈值：超过 300 节点或 5,000 Pods 启动多集群规划；超过 2,000 节点、60,000 Pods 或单节点常驻 >85 Pods（逼近 110 上限）时冻结该集群扩容，改为新增 Cell 分流。
- [ ] **体检 API Server 延迟与官方 SLO 合规度**：在 Prometheus/Thanos 查询 `histogram_quantile(0.99, sum(rate(apiserver_request_duration_seconds_bucket{verb=~"POST|PUT|PATCH|DELETE",subresource!~"proxy|exec|attach"}[5m])) by (le, verb))` 与 `verb="LIST"` 分位数。阈值：变更 p99 > `1.0 s`、全集群 `LIST` p99 > `15 s`（半数官方 30 s 阈值）或单副本堆内存超限 75% 时，立即排查高开销 DaemonSet 或失控 Informer（见 `CTL-11`）。
- [ ] **审计 etcd 体积、配额余量与碎片率**：查询 `etcd_mvcc_db_total_size_in_bytes` 与 `etcd_mvcc_db_total_size_in_use_in_bytes`，并执行 `etcdctl --endpoints=https://127.0.0.1:2379 alarm list` 检查 `NOSPACE`。阈值：总占用超配额（建议 8 GiB）60%（4.8 GiB）告警，超 75%（6.0 GiB）拆分 Event etcd 或拆群；碎片率 `(total - in_use) / total > 0.35` 时维护窗逐节点 `etcdctl defrag`。
- [ ] **排查超大 Service 与 legacy `Endpoints` 残留**：执行 `kubectl get endpointslices -A -o json | jq '[.items[] | {ns:.metadata.namespace, svc:.metadata.labels["kubernetes.io/service-name"], cnt:(.endpoints|length)}] | group_by(.ns+"/"+.svc) | map({svc:(.[0].ns+"/"+.[0].svc), slices:length, total:(map(.cnt)|add)}) | sort_by(-.total)[:10]'`。阈值：单 Service 超过 1,000 Pods 时确认全链路已切 `discovery.k8s.io/v1` `EndpointSlice`，全节点采集改用本地或分片抓取而非单一全节点 ClusterIP。
- [ ] **复算 Pod CIDR 掩码节点上限与 `/24` 陷阱**：执行 `kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.podCIDR}{"\n"}{end}' | head -n 20` 并运行 `python3 calc/09.py` 核对 `N_max`。阈值：现网节点数达到 `N_max` 的 70%（`/16` + `/24` 下超 179 节点）即立项扩容辅助 CIDR 或建新群迁流。
- [ ] **审计 AWS 子网空闲 IP、连续 `/28` 与 `ipamd` 重试风暴**：执行 `aws ec2 describe-subnets --subnet-ids <SUBNET_IDS> --query 'Subnets[*].[SubnetId,AvailabilityZone,CidrBlock,AvailableIpAddressCount]'` 与 `kubectl -n kube-system logs -l k8s-app=aws-node --since=15m | grep -E "InsufficientCidrBlocks|InvalidParameterValue|RequestLimitExceeded" | wc -l`。阈值：可用 IP <25% 或出现任意 `InsufficientCidrBlocks` 时停用该子网单 IP 混布，升级含 PR `#3942` 修复的 VPC CNI 并迁至 RFC 6598（`100.64.0.0/10`）专用 `ENIConfig` 子网。
- [ ] **复算最小集群数与 N+1 安全水位**：代入当前区域峰值 $`D`$、上限 $`u_{\max}`$（80%）与目标半径 $`b_{\max}`$ 运行 `python3 calc/09.py`。阈值：若现网 $`K < \lceil 1/b_{\max} \rceil`$ 或常规峰值水位超 `u_normal`（4 群超 60.00%、10 群超 72.00%），即判定丧失 N+1 接管余量，立即补齐集群或节点。
- [ ] **季度核算平台附加税与 EKS Extended Support 倒计时**：汇总集群数、版本支持到期日与 Add-on/碎片节点，运行 `python3 calc/09.py` 核验平台税。阈值：平台税超基线算力 10% 时合并 `<100` 节点非合规微集群；距 EKS Extended Support（438.00 USD/month）不足 60 天的集群纳入强制升级波次。
- [ ] **校验跨集群服务发现契约与非重叠地址规划**：MCS API 架构执行 `kubectl get serviceexports,serviceimports -A` 并核对全舰队 Namespace 归属清单，消除跨团队重名冲突；Cilium Cluster Mesh 执行 `cilium clustermesh status`，核验集群数低于上限（默认 255）、Pod CIDR 全局无重叠且 `KVStoreMesh` 已启用。
- [ ] **审计底层与集群级变更通道波次门禁及浸泡窗**：盘点 GitOps、DaemonSet 与宿主机 OS 补丁通道，节点侧抽查确认无绕过蓝绿替换的 `unattended-upgrades` 或 `systemd` 自动原地重启。阈值：金丝雀 Cell 浸泡窗不少于节点 DNS 缓存 TTL 的 3 倍（建议 `>= 60 min`），门禁同时覆盖 API p99 与 CoreDNS 失败率。
- [ ] **验证跨集群可观测聚合独立性与查询限流**：核对 Thanos Query、Store Gateway 与全局 Alertmanager 部署在独立云账号的专属管理集群，业务集群保留本地告警；校验 Thanos Query 已配置 `--query.timeout`、`--query.max-concurrent` 与单查询序列上限，防止跨群大查询打爆聚合层。
- [ ] **演练单集群摘流接管与离线控制面降载 Break-Glass**：每季度非高峰期对 1 个生产 Cell 实操全局摘流与存活集群接管，并验证不依赖目标集群 API Server 的网络 ACL/安全组封堵管理 API 降载脚本。阈值：接管后存活集群水位 `<= 80%`，离线降载可在 5 分钟内切断失控节点对控制面的冲击。

---

## 延伸阅读

本书相邻与进阶篇目：

- 跨集群 GitOps 同步与防全局误删：[PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
- 控制面被锁死时的离线降载与应急旁路：[PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md)
- 多集群舰队的分波升级与排空治理：[PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md)
- 单集群内部多租户 APF 公平性与噪声邻居隔离：[PLT-11｜多集群平台｜多租户平台隔离与噪声邻居治理：APF 优先级公平、配额超卖、Namespace 边界与虚拟集群](./11-multi-tenancy-noisy-neighbors.md)
- 区域级云故障撤离与跨区容量预置：[PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)

兄弟书相关深潜章节：

- 多活与 Cell 单元化基础方法论：[SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](https://zyaochen.github.io/sre-runbook/12-multi-active-cells/)
- Kubernetes 控制循环与 SRE 导论：[SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](https://zyaochen.github.io/sre-runbook/18-kubernetes-sre/)
- etcd BoltDB 配额、碎片整理与 Watch 内存风暴底层机制：[DATA-08｜共识与协调｜元数据控制面高可用：etcd BoltDB 配额锁死、碎片压缩、Watch 内存风暴与 ZooKeeper 会话闪断](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)
- Kubernetes 控制面 Informer 重新 List 风暴与队列限速数学：[CTL-11｜伸缩与编排｜Kubernetes 控制面过载：Informer 重新 List 风暴、API 优先级与公平性、工作队列限速](https://zyaochen.github.io/sre-control/11-k8s-control-plane-overload/)
- 全局流量切换控制器与缓存冷启动迟滞：[CTL-20｜算力与流量护栏｜全局切流作为控制器：切流速率、缓存冷启动、惊群与切回的迟滞](https://zyaochen.github.io/sre-control/20-global-traffic-shift-control/)
- 容器 CNI 网络底座与 VPC 路由数据面：[NET-14｜云原生｜容器网络底座：Netns、veth、IPVLAN 与 CNI 数据面选型](https://zyaochen.github.io/sre-network/14-container-cni/)
- Kubernetes 服务转发与 eBPF Socket 负载均衡：[NET-15｜云原生｜Kubernetes 服务转发：从 iptables、IPVS、nftables 到 eBPF Socket LB](https://zyaochen.github.io/sre-network/15-k8s-service-ebpf/)
- 物理机房、园区与可用区的相关故障域分析：[FAC-11｜灾害与故障域｜物理故障域：机房、楼、园区与可用区的距离、共享基础设施与相关故障](https://zyaochen.github.io/sre-facility/11-physical-fault-domains/)
- 跨集群分布式时序聚合与防查询扇出保护：[OBS-08｜时序与高基数｜分布式时序底座架构：Thanos/Mimir/VictoriaMetrics 读写分片、对象存储块去重、查询扇出保护与预聚合](https://zyaochen.github.io/sre-observability/08-distributed-tsdb-ha/)

---

## 参考文献

[1] Kubernetes Documentation. Considerations for large clusters (2026) [https://kubernetes.io/docs/setup/best-practices/cluster-large/](https://kubernetes.io/docs/setup/best-practices/cluster-large/)

[2] Kubernetes SIG Scalability. Kubernetes scalability and performance SLIs/SLOs (2026) [https://github.com/kubernetes/community/blob/master/sig-scalability/slos/slos.md](https://github.com/kubernetes/community/blob/master/sig-scalability/slos/slos.md)

[3] etcd Documentation. System limits (v3.5) (2026) [https://etcd.io/docs/v3.5/dev-guide/limit/](https://etcd.io/docs/v3.5/dev-guide/limit/)

[4] etcd Documentation. Maintenance (v3.5) (2026) [https://etcd.io/docs/v3.5/op-guide/maintenance/](https://etcd.io/docs/v3.5/op-guide/maintenance/)

[5] Kubernetes Documentation. EndpointSlices (2026) [https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)

[6] Kubernetes Documentation. Topology Aware Routing (2026) [https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/)

[7] Kubernetes Documentation. kube-controller-manager Command Line Reference (2026) [https://kubernetes.io/docs/reference/command-line-tools-reference/kube-controller-manager/](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-controller-manager/)

[8] AWS Well-Architected. Reducing the Scope of Impact with Cell-Based Architecture: What is a cell-based architecture? (2023) [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)

[9] Amazon Web Services. Amazon EKS Scalability Best Practices (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/scalability.html](https://docs.aws.amazon.com/eks/latest/best-practices/scalability.html)

[10] Amazon Web Services. Amazon EKS Multi Account Strategy (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/multi-account-strategy.html](https://docs.aws.amazon.com/eks/latest/best-practices/multi-account-strategy.html)

[11] Amazon Web Services. Amazon EKS Prefix Mode for Linux (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)

[12] Amazon Web Services. Amazon EKS Custom Networking (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/custom-networking.html](https://docs.aws.amazon.com/eks/latest/best-practices/custom-networking.html)

[13] Amazon Web Services. Amazon VPC Subnet Sizing (2026) [https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)

[14] Amazon Web Services. Amazon EKS Pricing (2026) [https://aws.amazon.com/eks/pricing/](https://aws.amazon.com/eks/pricing/)

[15] Google Cloud Documentation. Fleet management overview | Google Kubernetes Engine (2026) [https://cloud.google.com/kubernetes-engine/docs/fleets-overview](https://cloud.google.com/kubernetes-engine/docs/fleets-overview)

[16] Google Cloud Documentation. Quotas and limits | Google Kubernetes Engine (2026) [https://cloud.google.com/kubernetes-engine/quotas](https://cloud.google.com/kubernetes-engine/quotas)

[17] Google Cloud Blog. 65,000 nodes and counting: Google Kubernetes Engine is ready for trillion-parameter AI models (2024) [https://cloud.google.com/blog/products/containers-kubernetes/gke-65k-nodes-and-counting](https://cloud.google.com/blog/products/containers-kubernetes/gke-65k-nodes-and-counting)

[18] Kubernetes SIG-Multicluster. KEP-1645: Multi-Cluster Services API (2026) [https://github.com/kubernetes/enhancements/blob/master/keps/sig-multicluster/1645-multi-cluster-services-api/README.md](https://github.com/kubernetes/enhancements/blob/master/keps/sig-multicluster/1645-multi-cluster-services-api/README.md)

[19] Cilium Documentation. Setting up Cluster Mesh (v1.16) (2026) [https://docs.cilium.io/en/v1.16/network/clustermesh/clustermesh/](https://docs.cilium.io/en/v1.16/network/clustermesh/clustermesh/)

[20] Istio Documentation. Multicluster Deployment Models (2026) [https://istio.io/latest/docs/ops/deployment/deployment-models/](https://istio.io/latest/docs/ops/deployment/deployment-models/)

[21] Thanos Documentation. Thanos Architecture Design (2026) [https://thanos.io/tip/thanos/design.md/](https://thanos.io/tip/thanos/design.md/)

[22] OpenAI. Scaling Kubernetes to 7,500 nodes (2021) [https://openai.com/index/scaling-kubernetes-to-7500-nodes/](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)

[23] OpenAI Status. API, ChatGPT & Sora Facing Issues — December 11, 2024 Post-Mortem (2024) [https://status.openai.com/incidents/ctrsv3lwd797](https://status.openai.com/incidents/ctrsv3lwd797)

[24] Datadog. 2023-03-08 Incident: Infrastructure connectivity issue affecting multiple regions (2023) [https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)

[25] AWS Amazon VPC CNI (`aws/amazon-vpc-cni-k8s`). Issue #3941 & PR #3942: ipamd retries every 5 s without cooldown when subnet discovery is enabled and the subnet has no free /28 (2026) [https://github.com/aws/amazon-vpc-cni-k8s/issues/3941](https://github.com/aws/amazon-vpc-cni-k8s/issues/3941)

[26] AWS Amazon VPC CNI (`aws/amazon-vpc-cni-k8s`). Issue #3943: ipamd retries a failed pool increase every 5 s unless EC2 returns one of two error codes (2026) [https://github.com/aws/amazon-vpc-cni-k8s/issues/3943](https://github.com/aws/amazon-vpc-cni-k8s/issues/3943)

[27] AWS Well-Architected. Reducing the Scope of Impact with Cell-Based Architecture: Cell migration (2023) [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-migration.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-migration.html)

[28] Google Cloud Documentation. Multi-cluster use cases | Fleet management (2026) [https://docs.cloud.google.com/kubernetes-engine/fleet-management/docs/multi-cluster-use-cases](https://docs.cloud.google.com/kubernetes-engine/fleet-management/docs/multi-cluster-use-cases)

[29] Google Cloud Documentation. Migrate from Policy Controller | Google Kubernetes Engine (2026) [https://docs.cloud.google.com/kubernetes-engine/docs/deprecations/policy-controller](https://docs.cloud.google.com/kubernetes-engine/docs/deprecations/policy-controller)

[30] Thanos Documentation. Sidecar (2026) [https://thanos.io/tip/components/sidecar.md/](https://thanos.io/tip/components/sidecar.md/)

[31] Thanos Documentation. Query (2026) [https://thanos.io/tip/components/query.md/](https://thanos.io/tip/components/query.md/)

---

上一篇：[PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md) · [目录](./README.md) · 下一篇：[PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md)
