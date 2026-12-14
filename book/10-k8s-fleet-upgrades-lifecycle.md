# PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁

> **一句话**：Kubernetes 每年 3 个次版本与 14 个月标准支持窗口决定了舰队无法靠「稳定就不动」维持安全；拖延会让 10 集群控制面管理费放大 6 倍并触发强制跨版险跳，按边界切分原地滚动与蓝绿重建、以四层漏斗清零旧版 API 与 Helm 元数据、将 Surge 并发与 PDB `AlwaysAllow` 纳入量化门禁，才能把升级收敛为可复算的常态工程。
>
> 🎯 **这篇文档解决什么问题**：
> - 500 节点集群把并发从 `k=1` 提到 `k=20`，数据面耗时从 66.67 小时压至 3.33 小时，额外 Surge 核时为何恒定在 66.67 节点小时（约 12.80 美元，示意）？
> - 控制面升级通过后线上 Pod 照常运行，下一次 `helm upgrade` 为何报 `no matches for kind` 锁死，且云端预检仍漏报 CRD 弃用？
> - 单个 `CrashLoopBackOff` 坏 Pod 或 `minAvailable: 100%` PDB 为何触发 `HTTP 429` 并把 500 节点升级拉长 2.30 倍乃至死锁？
> - 10 集群单轮升级拖至 115 天为何与上游 120 天周期相撞，滑入 0.60 USD/h 扩展支持悬崖？
>
> 使用方式：第 1 章建生命周期、偏斜、账单与四波次余量模型；第 2 章对比原地滚动、蓝绿节点池与蓝绿集群重建；第 3 章拆解 500 节点排空、Surge 与 PDB 死锁算术；第 4 章给四层 API 弃用漏斗、Helm 改写与插件偏斜治理；第 5 章复盘两起公开事故、两组社区缺陷与一组示意推演；值班排障翻第 6 章。公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **版本生命周期是硬时钟，拖延触发 6 倍管理费与强制跨版险跳**：上游 Kubernetes 每年发布约 3 个次版本、维护最近 3 个活跃分支（1.37、1.36、1.35）并提供约 1 年补丁支持[[1]](https://kubernetes.io/releases/)；EKS 与 GKE 标准支持期均为 14 个月（0.10 USD/h），超期进入扩展支持（EKS +12 个月，GKE +约 10 个月）后均升至 0.60 USD/h[[9]](https://aws.amazon.com/blogs/containers/amazon-eks-extended-support-for-kubernetes-versions-pricing/)[[10]](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html)[[15]](https://cloud.google.com/kubernetes-engine/pricing)。10 集群年控制面费从 8,760 美元升至 52,560 美元（净增 43,800 美元/年），100 集群年增 438,000 美元。
- **10 集群四波次宜控在 45 天内，超 115 天即陷入永动泥潭**：对照 120 天上游周期（季度目标 90 天），10 集群按四波次推进，稳健模式耗时 45 天（距 90 天余 45 天、距 120 天余 75 天）；叠加 2 次返工与 21 天封网即拉长至 115 天（周期占用率 95.8%）。
- **原地 Surge 提速不增额外核时，蓝绿集群以 360 倍算力换可逆回滚**：500 节点按单节点 8 分钟算，并发 $`k=1 \to 20`$ 将数据面耗时从 66.67 小时压至 3.33 小时，额外 Surge 算力恒为 66.67 节点小时（示意 12.80 美元）；4 小时蓝绿节点池需 2,000 节点小时（384.00 美元，30.0 倍），48 小时蓝绿集群重建需 24,000 节点小时（4,608.00 美元，360.0 倍）[[13]](https://docs.aws.amazon.com/eks/latest/best-practices/cluster-upgrades.html)[[17]](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies)。
- **毒丸 PDB 让整组升级拉长 2.30 倍，占满槽位即死锁**：500 节点 $`k=10`$（基线 400 分钟 / 6.67 小时）下，10 台毒丸 PDB 节点使 60 分钟超时栅栏升至 920 分钟（2.30 倍）、EKS 15 分钟中断重入升至 900 分钟（2.25 倍），无超时手工排空则有效并发归零停摆[[6]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)[[12]](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html)[[24]](https://github.com/kubernetes/kubernetes/issues/72320)。
- **API 弃用与插件偏斜无法靠单一工具兜底**：Beta API 弃用后仅保留 9 个月或 3 个次版本[[3]](https://kubernetes.io/docs/reference/deprecation-policy/)；存量 Helm Secret 残留旧 `apiVersion` 会锁死升级[[21]](https://github.com/helm/helm-mapkubeapis)[[26]](https://github.com/helm/helm/issues/7219)，而 EKS Upgrade Insights 不检测 CRD 弃用版本[[11]](https://docs.aws.amazon.com/eks/latest/userguide/cluster-insights.html)，需由 Pluto、`apiserver_requested_deprecated_apis` Gauge 与 CRD 核验构成四层漏斗[[5]](https://kubernetes.io/docs/reference/instrumentation/metrics/)[[20]](https://pluto.docs.fairwinds.com/)。

本篇横跨全书「状态与漂移」「交付与自依赖」与「容量与经济性」三个维度，紧承 [PLT-09](./09-multi-cluster-fleet-architecture.md) 拆出的 Cell 化舰队架构，将多集群版本升级转化为可复算、可门禁、可回退的季度流水线。

![舰队升级由版本生命周期、API 弃用、排空预算与插件偏斜四层构成](assets/10-k8s-fleet-upgrades-lifecycle/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 不升级多花多少钱？10 集群如何排波次不撞下版？ | Version Skew、14+12 月周期、四波次余量 | `kubectl version`、`calc/10.py` |
| 第 2 章 | 何时原地滚动、何时蓝绿节点池、何时新建集群？ | 控制面不可原地降级、两步烘焙、双倍算力拐点 | EKS/GKE 策略、全局 DNS/Gateway |
| 第 3 章 | 500 节点升多久、留多少 Surge？PDB 为何锁死队列？ | 批次/滑动窗口排队、Eviction 429、`AlwaysAllow` | `kubectl drain`、Karpenter Drift |
| 第 4 章 | 升级后为何 Helm 报错？CNI/CSI 与 Webhook 为何翻车？ | Rule #4a、四层漏斗、Helm 改写、插件偏斜 | `pluto`、`helm mapkubeapis`、PromQL |
| 第 5 章 | 真实 K8s 升级事故与社区缺陷怎样引爆？ | 僵尸 MIG、撤回版、etcd/Linkerd 失配、PDB 劫持 | GKE/EKS 日志、GitHub 实证 |
| 第 6 章 | 值班升级前怎么检、排空卡死或 Helm 锁死怎么处置？ | 12 项量化阈值、429 排障分流与逃生清单 | `kubectl`、`pluto`、`aws eks`、`gcloud` |

---

## 第 1 章 · 版本生命周期、版本偏斜与 Extended Support 账单算术

多集群平台最常见的慢性病是「线上没出事就不升版本」。在 10 到 100 个集群的舰队里，每拖过一次次版本升级，都在同时累积三笔隐性债务：失去安全补丁的 CVE 暴露面、跳涨至 6 倍的扩展支持账单，以及强制升级前夕连续跨 3–4 个次版本迁移的叠加爆炸半径。

### 1.1 发布周期与 Version Skew Policy：为何不能跳版本，也不能先升节点

上游 Kubernetes 每年发布约 3 个次版本（每 4 个月、约 120 天一版），仅对最近 3 个分支提供活跃维护（2026 年 12 月为 1.37、1.36、1.35），1.19 及以后各版本提供约 1 年补丁支持（含维护过渡窗约 14 个月）[[1]](https://kubernetes.io/releases/)。连续 14 个月不推进次版本的集群，已脱离上游安全修复轨道。

升级顺序的第一道机制红线是官方 Version Skew Policy（版本偏斜策略）[[2]](https://kubernetes.io/releases/version-skew-policy/)，所有组件的合法版本差均以 `kube-apiserver` 为基准：

| 核心组件 | 相对 `kube-apiserver` 允许范围 | 说明与 HA 收窄 | 违背后果 |
|---|---|---|---|
| `kube-apiserver`（HA） | 对等实例相差 ≤1 版（$`n`$ 与 $`n-1`$） | 不可从 $`n-2`$ 直接跳至 $`n`$ | etcd 存储转换与 API 聚合不一致 |
| 控制面控制器（cm/scheduler/ccm） | 不新于 `apiserver`，最多旧 1 版 | HA 混合期保持 $`n-1`$ | 字段校验失败、协调报错 |
| `kubelet` | 不新于 `apiserver`，最多旧 3 版 | 1.28 起放宽至 $`n-3`$（<1.25 限 $`n-2`$） | 新节点上报旧控制面不识别字段 |
| `kube-proxy` | 不新于 `apiserver`，最多旧 3 版 | 与同节点 `kubelet` 差亦 ≤3 版 | Service/EndpointSlice 转发异常 |
| `kubectl` | 比 `apiserver` 新或旧 1 版 | HA 混合期仅 $`n`$ 与 $`n-1`$ 受支持 | OpenAPI 校验或 dry-run 报错 |

原地升级顺序因此锁死为单向链条[[2]](https://kubernetes.io/releases/version-skew-policy/)：先逐台滚动 `kube-apiserver`（每次跨 1 个次版本），再对齐控制面控制器，最后推进 `kubelet` 与 `kube-proxy`。`kubelet` 最多允许落后 3 个次版本，便于把控制面升级与节点排空解耦在不同窗口；托管云仍建议节点组与控制面相差 ≤1 版。由于控制面不可原地跳升也无通用降级通道，落后 3 版的集群走原地升级需串行跑完 3 轮全流程（控制面过载与 etcd 约束见 [CTL-11｜伸缩与编排｜Kubernetes 控制面过载：Informer 重新 List 风暴、API 优先级与公平性、工作队列限速](https://zyaochen.github.io/sre-control/11-k8s-control-plane-overload/) 与 [DATA-08｜共识与协调｜元数据控制面高可用：etcd BoltDB 配额锁死、碎片压缩、Watch 内存风暴与 ZooKeeper 会话闪断](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)）。

### 1.2 Extended Support 账单悬崖：EKS 与 GKE 定价对比及舰队成本算术

主流托管 Kubernetes 已将超期版本的维护代价直接转化为显性账单（以下核对于 2026 年 12 月）：

- **Amazon EKS（26 个月支持，默认退出式计费）**：每版 14 个月标准支持（0.10 USD/cluster/h），到期自动转入 12 个月扩展支持，自 2024 年 4 月计费周期起按 0.60 USD/cluster/h 收费（+0.50 USD/h，6 倍）[[9]](https://aws.amazon.com/blogs/containers/amazon-eks-extended-support-for-kubernetes-versions-pricing/)[[10]](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html)。默认策略为 `EXTENDED`：未在标准期结束前改为 `STANDARD` 即刻按 0.60 USD/h 扣费，且进入后无法切回 `STANDARD` 停费；满 26 个月仍未升级将被强制推进 1 个次版本。
- **Google GKE（最长 24 个月支持，需加入 Extended 频道）**：标准管理费同为 0.10 USD/cluster/h（每结算账户每月 74.40 美元免费额度，仅抵扣 1 个可用区 Zonal Standard 或 Autopilot 集群，不可抵扣区域 Regional 集群）[[15]](https://cloud.google.com/kubernetes-engine/pricing)。Standard 集群可加入 Extended 频道获 14 个月标准 + 约 10 个月扩展支持，超期以独立 SKU 加收 0.50 USD/cluster/h（合计 0.60 USD/cluster/h，74.40 美元免费额度不可抵扣）[[16]](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/release-channels)。「No Channel」已弃用，2027 年 6 月 14 日移除。

运行 `python3 calc/10.py`（按月均 730 小时、年计 8,760 小时，不含工作节点算力），各规模舰队的控制面管理费对照如下：

| 舰队集群数 | 标准月费（0.10 USD/h） | 扩展月费（0.60 USD/h） | 每月纯附加费 | 标准年费 | 扩展年费 | 每年纯附加费 |
|---|---:|---:|---:|---:|---:|---:|
| 1 集群 | 73.00 USD | 438.00 USD | +365.00 USD | 876.00 USD | 5,256.00 USD | +4,380.00 USD |
| 10 集群 | 730.00 USD | 4,380.00 USD | +3,650.00 USD | 8,760.00 USD | 52,560.00 USD | +43,800.00 USD |
| 25 集群 | 1,825.00 USD | 10,950.00 USD | +9,125.00 USD | 21,900.00 USD | 131,400.00 USD | +109,500.00 USD |
| 50 集群 | 3,650.00 USD | 21,900.00 USD | +18,250.00 USD | 43,800.00 USD | 262,800.00 USD | +219,000.00 USD |
| 100 集群 | 7,300.00 USD | 43,800.00 USD | +36,500.00 USD | 87,600.00 USD | 525,600.00 USD | +438,000.00 USD |

![10 集群掉入扩展支持让年管理费放大 6 倍至 52,560 美元](assets/10-k8s-fleet-upgrades-lifecycle/fig-02.svg)

扩展支持附加费只按集群个数计费，与节点规模无关。一个仅运行 3 台小规格机器的遗留测试集群或按 Cell 拆分的微型集群，过期后照样每年多付 4,380 美元。在 [PLT-09](./09-multi-cluster-fleet-architecture.md) 推行多集群 Cell 化后，舰队集群数涨至 25–100 台，把版本升级流水线化直接关系到每年 10.95 万至 43.80 万美元的无谓支出。

### 1.3 10 集群四波次编排与每季一次发布节奏的时间余量算术

上游每 120 天左右发 1 个次版本，平台工程通常把「每季度（90 天）完成全舰队一轮次版本升级」设为内部红线，留出 30 天应对上游补丁延迟与业务大促封网。以 10 集群舰队按风险梯度切分四个波次为例：

- **Wave 0（金丝雀，1 集群）**：承载平台工具与合成探针，率先验证控制面、CNI、CSI 与监控链路。
- **Wave 1（预发/影子，2 集群）**：与生产同构，验证业务 Helm Chart 与 Operator 在新版 API 下的协调行为。
- **Wave 2（非核心/单区生产，3 集群）**：验证真实流量下的排空耗时、PDB 约束与 HPA 稳定性。
- **Wave 3（核心多区生产，4 集群）**：按区域错峰推进，双活 Cell 不在同一天操作，并配最长烘焙期。

单轮全舰队日历天数由预检准备、四波次执行、观察烘焙与额外冻结/返工四部分构成：

$$T_{\text{fleet}} = T_{\text{prep}} + \sum_{w=0}^{3} \left( T_{\text{exec},w} + T_{\text{soak},w} \right) + T_{\text{extra}}$$

运行 `python3 calc/10.py` 对四种成熟度模式核算结果如下：

| 舰队波次模式 | 预检 $`T_{\text{prep}}`$ | 执行 $`\sum T_{\text{exec}}`$ | 烘焙 $`\sum T_{\text{soak}}`$ | 冻结/返工 $`T_{\text{extra}}`$ | 总天数 $`T_{\text{fleet}}`$ | 距 90 天余量 | 距 120 天余量 | 120 天占用率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 敏捷自动（GitOps + 自动预检） | 5 天 | 6 天（1+1+2+2） | 15 天（3+3+4+5） | 0 天 | 26 天 | +64 天 | +94 天 | 21.7% |
| 稳健生产（工作日执行 + 周末冻结） | 7 天 | 8 天（1+1+2+4） | 24 天（5+5+7+7） | 6 天 | 45 天 | +45 天 | +75 天 | 37.5% |
| 保守人工（含 1 次 API/PDB 返工） | 14 天 | 14 天（2+2+4+6） | 38 天（7+7+10+14） | 14 天 | 80 天 | +10 天 | +40 天 | 66.7% |
| 拖延雪崩（2 次返工 + 21 天冻结） | 14 天 | 14 天（2+2+4+6） | 38 天（7+7+10+14） | 49 天 | 115 天 | -25 天 | +5 天 | 95.8% |

![10 集群四波次需控在 45 天内，超 115 天即陷入永动升级泥潭](assets/10-k8s-fleet-upgrades-lifecycle/fig-03.svg)

真正耗光日历的并非集群执行本身（稳健生产模式 10 台集群纯执行仅占 8 天），而是手工预检拖延与在生产波次才暴露旧版 API 或坏 PDB 引发的 14 天返工循环。稳健生产模式（45 天，周期占用率 37.5%）距离 90 天季度目标留有 45 天缓冲；保守模式遇 1 次返工即升至 80 天（仅余 10 天）；一旦叠加 2 次返工（28 天）与 21 天业务变更冻结，总耗时冲至 115 天（周期占用率 95.8%），不仅击穿 90 天线 25 天，距上游 120 天发新版仅余 5 天——舰队彻底陷入全年无休的永动升级泥潭，或被迫滑向 0.60 USD/h 扩展支持悬崖。

---

## 第 2 章 · 原地升级 vs 蓝绿集群重建：容量、回滚与有状态边界

升级范式选错的风险常大于版本本身。盲目原地跨多版升级容易把控制面推进无法降级的死胡同；盲目对每次小版本都重建新集群，则会在 500 节点规模上撞上云配额上限、有状态迁移复杂度与数百倍的临时算力账单。

### 2.1 原地升级（In-Place Upgrade）的状态机与不可逆边界

原地升级是在既有集群上按 Version Skew 顺序逐层推进：先将控制面升级 1 个次版本，再把核心 Add-on（CoreDNS、`kube-proxy`、CNI、CSI）升级至目标兼容版本，最后通过托管节点组滚动更新或 Karpenter Drift 逐批 Cordon、Drain 并以新 AMI/OS 替换工作节点[[13]](https://docs.aws.amazon.com/eks/latest/best-practices/cluster-upgrades.html)[[19]](https://karpenter.sh/docs/concepts/disruption/)。

原地升级的核心红线是控制面不可原地降级。新版 `kube-apiserver` 启动并写入新版 etcd 存储格式后，直接回退旧二进制极易引发反序列化失败或控制器分裂；传统兜底只能恢复升级前的 etcd 快照，而快照回滚会丢失该时间点之后的全部调度、配置变更与 Helm 历史。

云厂商与社区近年推出了有限窗口的缓解手段：GKE 升级至 1.33 及以上次版本时采用两步控制面升级流程，在最终固化前提供带回滚安全保护的烘焙期[[18]](https://cloud.google.com/kubernetes-engine/docs/concepts/cluster-upgrades)；Amazon EKS 亦提供短期版本回滚与回滚就绪洞察（回滚到扩展支持版本会恢复 0.60 USD/h 计费）；社区则通过 KEP-4330 探索 Compatibility/Emulated Version，将二进制升级与新行为启用解耦。尽管如此，生产原地升级仍宜坚持「事前门禁 + 向前修复（Fix-Forward）」，不把控制面降级当成常规保险。

### 2.2 蓝绿节点池与蓝绿集群重建：把「不可逆」转为「流量切回」

当变更涉及高风险内核/运行时替换或跨多版本跳升时，业界采用两档蓝绿范式：

- **蓝绿节点池（Blue-Green Node Pools）**：控制面原地升级后，按新镜像一次性创建等规模「绿节点池」，确认基础 DaemonSet 就绪后对旧「蓝节点池」执行 Cordon 与分批排空，并在排空后将蓝节点保留一段可配置的烘焙期（Soaking Time）[[17]](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies)。一旦业务在新内核或新 containerd 上出现尾延迟退化，解封蓝池即可在数分钟内切回。为压低双倍闲置成本，GKE Standard 还推出处于 Preview 阶段的 Autoscaled Blue-Green（要求控制面 `1.34.0-gke.2201000` 及以上）：创建初始 0 节点的空绿池、Cordon 蓝池，等待 0–7 天（默认 3 天）让发布和弹性伸缩自然把 Pod 迁往绿池，期满后再以最多 20 节点并发排空剩余蓝节点（尊重 PDB 最多 1 小时、`terminationGracePeriodSeconds` 最多 24 小时），跳过整池烘焙直接删除蓝池[[17]](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies)。
- **蓝绿集群重建（Blue-Green Cluster Replacement）**：跨越 ≥2 个次版本、更换底层 CNI（如迁移 Cilium eBPF）、切换不可变 OS（见 [PLT-04](./04-immutable-infra-image-factory.md)）或清扫历史雪花配置与孤儿 CRD 时，AWS EKS 官方最佳实践明确建议评估蓝绿集群替代原地升级[[13]](https://docs.aws.amazon.com/eks/latest/best-practices/cluster-upgrades.html)。

![蓝绿集群重建以 48 小时双倍容量换取可逆流量切回路径](assets/10-k8s-fleet-upgrades-lifecycle/fig-05.svg)

蓝绿集群重建分三段推进：阶段 1（0–12h）经声明式 IaC（见 [PLT-01](./01-iac-state-blast-radius.md)）拉起目标版本绿集群与 500 节点池，由 GitOps（见 [PLT-07](./07-gitops-at-scale.md)）同步无旧版 API 的全套清单，并建立有状态从库与配置只读同步；阶段 2（12–48h）在全局 DNS/Gateway 层按 `5% -> 25% -> 50% -> 100%` 灰度切流并采集 SLO 指标，切满后保留蓝集群热备直至 48 小时总双跑窗口结束完成烘焙；阶段 3 若出现异常则一键切回蓝集群，完全绕过控制面不可降级死结，全绿后排空销毁旧群。

### 2.3 三种范式的定量成本拐点与选型矩阵

以 500 节点规模、单节点周转 8 分钟、示意单价 0.192 USD/h（典型 4 vCPU / 16 GiB 按需实例基线）运行 `python3 calc/10.py`，三种方案的额外算力与工程特征如下：

| 对比维度 | 原地滚动（Surge $`k=20`$） | 蓝绿节点池（4h 切换+烘焙） | 蓝绿集群重建（48h 预热+烘焙） |
|---|---:|---:|---:|
| 峰值额外节点数 | 20 台（+4.0%） | 500 台（+100.0%） | 500 台（+100.0%） |
| 额外节点持续时长 | 3.33 h | 4.00 h | 48.00 h |
| 额外计算核时 | 66.67 节点小时 | 2,000.00 节点小时 | 24,000.00 节点小时 |
| 额外算力费用（示意） | 12.80 USD（1.0×） | 384.00 USD（30.0×） | 4,608.00 USD（360.0×） |
| 控制面回滚能力 | 不可原地降级 | 仅节点池可回切 | 全栈秒级切回旧群 |
| VPC IP 与云配额压力 | 极低（+4% 余量） | 极高（双倍算力与 IP） | 极高（可跨新 VPC 缓解） |
| 雪花配置与孤儿 CRD | 随集群继承 | 仅清节点层 | 彻底清零，验证可重建性 |
| 有状态迁移代价 | 极低（就地挂卷） | 低（同 AZ 跨池重挂） | 高（跨集群复制与切换） |

![常规小版本选原地滚动，跨两版或架构换代选蓝绿集群重建](assets/10-k8s-fleet-upgrades-lifecycle/fig-04.svg)

选型边界随之明晰：常规连续小版本（$`n \to n+1`$）优先原地滚动，额外算力仅 12.80 美元且不动有状态卷；伴随内核/容器运行时大改且对数据面退化极度敏感的集群采用蓝绿节点池，以 384.00 美元换取分钟级回切（需提前核验配额，见 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md)）；跨 ≥2 个次版本、底层 CNI/OS 换代或雪花集群清扫采用蓝绿集群重建，4,608.00 美元虽为原地 360 倍，但远低于 10 集群每年 43,800 美元的扩展支持附加费与一次跨版停服损失，同时直接检验了全栈冷启动能力（见 [PLT-20](./20-regional-cold-start-bootstrap.md)）。

---

## 第 3 章 · 节点滚动排空算术、Surge 缓冲与 PDB 死锁机制

原地升级中控制面耗时通常仅 15–30 分钟，真正占据数小时维护窗、也最容易在凌晨把值班工程师拖进死胡同的，是数据面节点滚动排空（Cordon + Eviction/Drain + Replace）。

### 3.1 500 节点原地滚动升级时长、并发度与 Surge 缓冲恒等式

设集群规模 $`N = 500`$ 节点，每次同时并发处理 $`k`$ 台，单节点完整周转耗时 $`t_{\text{node}} = 8.0\text{ min}`$（算例基线：新实例引导就绪约 4–5 分钟 + 业务 `SIGTERM` 优雅停机与端点摘除约 3–4 分钟；单 Pod 优雅停机与探针竞态详见 [RT-17｜韧性与诊断｜优雅启动、预热与零中断停机：JIT 预热、端点收敛竞态、SIGTERM 排空预算与探针陷阱](https://zyaochen.github.io/sre-runtime/17-graceful-shutdown-startup-probes/)），控制面升级 $`t_{\text{cp}} = 25.0\text{ min}`$。批次与总耗时为：

$$B(k) = \left\lceil \frac{N}{k} \right\rceil, \qquad T_{\text{dataplane}}(k) = B(k) \cdot t_{\text{node}}, \qquad T_{\text{total}}(k) = t_{\text{cp}} + T_{\text{dataplane}}(k)$$

节点滚动分为两种容量模型：

- **Surge 优先（`maxSurge = k, maxUnavailable = 0`）**：先拉起 $`S = k`$ 台新缓冲节点待其 `Ready` 后再排空 $`k`$ 台旧节点，全程维持 100% 在线容量。其额外节点小时满足：

$$E_{\text{surge}}(k) = k \cdot \frac{T_{\text{dataplane}}(k)}{60} = k \cdot \left\lceil \frac{N}{k} \right\rceil \cdot \frac{t_{\text{node}}}{60}$$

当 $`k`$ 整除 $`N`$ 时，$`k`$ 与 $`1/k`$ 精确抵消，$`E_{\text{surge}} = 500 \times 8 / 60 = 66.67\text{ 节点小时}`$——一个与并发度 $`k`$ 无关的守恒量。

- **零 Surge 缩容排空（`maxSurge = 0, maxUnavailable = k`）**：不预留缓冲节点，旧节点负载全部压向剩余 $`N - k`$ 台节点。若升级前集群平均负载为 $`u_{\text{avg}}`$，排空期剩余节点负载抬升为：

$$u_{\text{after}}(k) = u_{\text{avg}} \cdot \frac{N}{N - k}$$

一旦 $`u_{\text{after}}(k)`$ 越过 85% 安全水位，被驱逐 Pod 会卡在 `Pending` 或触发剩余节点连续 OOMKill（底层 Kubelet 驱逐机制见 [SYS-15｜集群与混部｜Kubelet 资源治理：QoS 分级、WorkingSet 口径、驱逐水线与容器 OOM 归因](https://zyaochen.github.io/sre-system/15-kubelet-qos-eviction/)）。

运行 `python3 calc/10.py` 得出 $`N=500, t_{\text{node}}=8\text{ min}, t_{\text{cp}}=25\text{ min}`$ 全量对照：

| 并发节点数 $`k`$ | 并发占比 | 批次数 $`B`$ | 数据面耗时 | 含控制面总耗时 | 保容需 Surge | 零 Surge 负载（70%） | 零 Surge 负载（78%） | Surge 额外核时 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.20% | 500 | 4,000.0 min（66.67 h） | 4,025.0 min（67.08 h） | 1 台 | 70.14% | 78.16% | 66.67 节点小时 |
| 2 | 0.40% | 250 | 2,000.0 min（33.33 h） | 2,025.0 min（33.75 h） | 2 台 | 70.28% | 78.31% | 66.67 节点小时 |
| 5 | 1.00% | 100 | 800.0 min（13.33 h） | 825.0 min（13.75 h） | 5 台 | 70.71% | 78.79% | 66.67 节点小时 |
| 10 | 2.00% | 50 | 400.0 min（6.67 h） | 425.0 min（7.08 h） | 10 台 | 71.43% | 79.59% | 66.67 节点小时 |
| 20 | 4.00% | 25 | 200.0 min（3.33 h） | 225.0 min（3.75 h） | 20 台 | 72.92% | 81.25% | 66.67 节点小时 |
| 25 | 5.00% | 20 | 160.0 min（2.67 h） | 185.0 min（3.08 h） | 25 台 | 73.68% | 82.11% | 66.67 节点小时 |
| 50 | 10.00% | 10 | 80.0 min（1.33 h） | 105.0 min（1.75 h） | 50 台 | 77.78% | 86.67%（超 85%） | 66.67 节点小时 |

![500 节点升级并发从 1 提至 20 让耗时降 20 倍且额外核时恒定](assets/10-k8s-fleet-upgrades-lifecycle/fig-06.svg)

这组算术打破了「串行 `k=1` 更安全」的直觉：500 节点串行需 66.67 小时（近 3 天），横跨多个白天高峰；Surge 并发提至 $`k=20`$（4.0%），数据面压至 3.33 小时且额外算力恒为 66.67 节点小时（12.80 美元）。并发上限受高水位负载与平台硬规则约束：基线 78% 集群零 Surge 跑 `k=50` 会使负载冲至 86.67% 越过 85% 红线；各平台排空边界如下：

- **AWS EKS Managed Node Group**：单轮扩容启动 `max(2 × AZ 数, maxUnavailable)` 台新节点（5 AZ 下 `maxUnavailable=1` 拉 10 台、`20` 拉 20 台）；节点引导与单节点排空超时均为 15 分钟，排空超时且无 Force 标志即抛 `PodEvictionFailure` 中止[[12]](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html)。
- **Google GKE Surge Upgrades**：默认 `maxSurge=1, maxUnavailable=0`，并发上限为 Standard 100 台、Autopilot 20 台，多区按区推进；排空最长尊重 PDB 1 小时，超时强杀阻塞 Pod[[17]](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies)。
- **Karpenter Drift**：AMI 漂移后按 NodePool Disruption Budgets 限速，依 Node Auto Repair → Drift → Consolidation 顺序优雅驱逐[[19]](https://karpenter.sh/docs/concepts/disruption/)。

### 3.2 PodDisruptionBudget（PDB）的 Eviction API 机制与四类死锁陷阱

节点排空工具驱逐 Pod 时调用的是 Eviction 子资源 API（`POST .../pods/{name}/eviction`）而非裸删除[[6]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)[[8]](https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/)。当所有匹配 PDB 的 `.status.disruptionsAllowed >= 1` 时放行返回 `201`；任一 PDB 允许中断数为 0 则返回 `HTTP 429 Too Many Requests`（`Cannot evict pod as it would violate the pod's disruption budget`）；同一 Pod 被多个 PDB 重叠匹配则返回 `HTTP 500`。

线上排空死锁集中源自四类配置陷阱：

1. **零容忍配置（`minAvailable: 100%`、`maxUnavailable: 0` 或单副本配 `minAvailable: 1`）**：官方文档仅将 `maxUnavailable: 0` 视作需线下人工确认的极少数单实例有状态特例[[7]](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)，它会把 `disruptionsAllowed` 永久锁死在 0，直接卡停自动化升级。
2. **百分比向上取整陷阱**：Kubernetes 对 `minAvailable` 百分比采用向上取整（ceil）。2 副本配置 `minAvailable: 60%` 会算出 $`\lceil 2 \times 0.6 \rceil = 2`$（允许中断为 0），3 副本配置 `minAvailable: 70%` 向上取整为 3，同样等效于 `100%` 零容忍。
3. **`CrashLoopBackOff` 坏 Pod 劫持健康节点**：在默认策略 `IfHealthyBudget` 下，只要健康副本低于 `desiredHealthy`，处于 `Running` 阶段但非 `Ready` 的崩溃 Pod 仍受 PDB 保护且连 `kubectl drain --force` 都无法驱逐[[24]](https://github.com/kubernetes/kubernetes/issues/72320)。Kubernetes 1.26 引入、1.31 正式 GA 的 `.spec.unhealthyPodEvictionPolicy: AlwaysAllow` 才允许直接驱逐不健康 Pod 同时继续保护健康副本，官方文档现明确建议将其设为常规 PDB 推荐配置[[6]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)[[8]](https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/)[[25]](https://github.com/kubernetes/kubernetes/pull/123428)。
4. **`policy/v1beta1` 迁 `policy/v1` 的空选择器语义反转**：Kubernetes 1.25 移除 `policy/v1beta1` PDB；官方迁移指南强调，旧版中空选择器 `spec.selector: {}` 匹配 0 个 Pod，而 `policy/v1` 中空的 `spec.selector: {}` 改为匹配命名空间内全部 Pod[[4]](https://kubernetes.io/docs/reference/using-api/deprecation-guide/)。机械替换 `apiVersion` 而不校验空选择器，会把历史失效 PDB 变成全命名空间排空黑洞，并因与其他 PDB 重叠触发 `HTTP 500`。

另一面，Deployment 的 `strategy.rollingUpdate.maxUnavailable` 仅约束应用自身滚动发布，对节点排空完全无效。高并发排空下若核心多副本服务缺失 PDB 或缺少跨节点反亲和性，单批排空可能同时驱逐全部副本造成停服。

### 3.3 毒丸 PDB 卡死单节点对 500 节点升级队列的耗时放大算术

以 500 节点、$`k=10`$、单节点 8 分钟（无死锁基线 400.0 分钟 / 6.67 小时）为基准，在 `calc/10.py` 中对存在 $`m \in \{0, 1, 3, 5, 8, 9, 10\}`$ 台毒丸 PDB 节点的四种编排行为进行仿真与解析核算：

- **滑动窗口 + 60 分钟超时强杀（对应 GKE Surge）**：10 个槽位独立推进，坏节点占满 1 槽 60 分钟后强杀放行；均匀分布时其余 9 槽继续消化队列，尾部集中时末尾统一等待 60 分钟（452.0 分钟）。
- **批次同步栅栏 + 60 分钟超时（Batch Barrier）**：每批 10 台全完工才开下一批；每批只要混入 1 台坏节点，其余 9 台空等 52 分钟，耗时 $`T_{\text{barrier}}(m) = 400 + 52m`$ 分钟。
- **EKS 15 分钟失败中断重入（Fail-Stop）**：单节点 15 分钟排空超时即抛 `PodEvictionFailure` 中止更新[[12]](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html)；计入 30 分钟人工定位修 PDB 与 5 分钟重入冷却，每遇 1 台未预检坏节点付出 `+50 min` 中断代价，$`T_{\text{eks-fs}}(m) = 400 + 50m`$ 分钟。
- **无超时手工并发排空（Unbounded Deadlock）**：$`m`$ 台永久卡死节点把有效并发槽位永久压缩至 $`k - m`$，剩余节点耗时放大 $`\frac{k}{k - m}`$ 倍；$`m = 10`$ 时有效并发归零彻底停摆。

| 毒丸节点 $`m`$ | 滑动窗口（均匀 60m） | 滑动窗口（尾部 60m） | 批次同步栅栏（60m） | 栅栏倍率 | EKS 15m 中断重入 | EKS 倍率 | 无超时有效并发 | 无超时放大 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 400.0 min | 400.0 min | 400.0 min | 1.00× | 400.0 min | 1.00× | 10 | 1.00× |
| 1 | 408.0 min | 452.0 min | 452.0 min | 1.13× | 450.0 min | 1.12× | 9 | 1.11× |
| 3 | 420.0 min | 452.0 min | 556.0 min | 1.39× | 550.0 min | 1.38× | 7 | 1.43× |
| 5 | 432.0 min | 452.0 min | 660.0 min | 1.65× | 650.0 min | 1.62× | 5 | 2.00× |
| 8 | 444.0 min | 452.0 min | 816.0 min | 2.04× | 800.0 min | 2.00× | 2 | 5.00× |
| 9 | 448.0 min | 452.0 min | 868.0 min | 2.17× | 850.0 min | 2.12× | 1 | 10.00× |
| 10 | 460.0 min | 452.0 min | 920.0 min | 2.30× | 900.0 min | 2.25× | 0 | INF（死锁） |

![10 节点 PDB 死锁让栅栏排队拉长 2.3 倍且无超时队列彻底停摆](assets/10-k8s-fleet-upgrades-lifecycle/fig-07.svg)

因此排空编排器宜采用滑动窗口加显式单节点超时，避免批次栅栏与无超时脚本；事前清零全集群 `disruptionsAllowed == 0` 的 PDB 与 `CrashLoopBackOff` 节点，比事后在 EKS 15 分钟中断循环里半夜救火可节省一半以上维护时间。长连接或 600 秒长优雅停机业务则宜拆入专属节点池，避免拖慢通用节点池的 8 分钟周转节拍。

---

## 第 4 章 · API 弃用治理与 CNI/CSI 插件版本偏斜防线

数据面排空防线之外，被移除的旧版 API 与底座插件（CNI、CSI、Admission Webhook）版本偏斜，是控制面升级后引爆发布全线报错或集群断网的另一大高频诱因。

### 4.1 Rule #4a 弃用规则与「运行中无感、升级后发布全挂」的机制

Kubernetes Deprecation Policy 的 Rule #4a 按稳定级别规定了 API 寿命[[3]](https://kubernetes.io/docs/reference/deprecation-policy/)：GA（Stable，如 `v1`）可在同一主版本内标为弃用但永不移除；Beta（如 `v1beta1`、`v1beta3`）引入后至多 9 个月或 3 个次版本（取较长者）进入弃用，弃用后至少保留 9 个月或 3 个次版本即停止提供服务；Alpha 可在任意后续版本无预告移除[[3]](https://kubernetes.io/docs/reference/deprecation-policy/)。

旧版 API 最具欺骗性的特征在于：Kubernetes 在 etcd 中仅按单一存储版本落盘并动态转换，因此移除某个 `v1beta1` 后，集群内既有存活对象会继续正常运行，但下一次 CI/GitOps `apply`、三方 Operator Watch、低频 CronJob 脚本，以及最致命的存量 Helm Release 升级都会立刻报错 `no matches for kind`[[4]](https://kubernetes.io/docs/reference/using-api/deprecation-guide/)[[26]](https://github.com/helm/helm/issues/7219)。Helm v3 将每次发布的完整清单存在集群 Secret（`sh.helm.release.v1.<name>.v<rev>`）中，执行 `helm upgrade` 时会先反序列化当前存量元数据做三方 Diff；只要历史元数据里留有一条已被移除的旧 API 对象，即便新 Chart 全量改成了 `v1`，`helm upgrade` 依然崩溃锁死[[21]](https://github.com/helm/helm-mapkubeapis)[[26]](https://github.com/helm/helm/issues/7219)。

历代高发移除波次与典型破坏点如下[[4]](https://kubernetes.io/docs/reference/using-api/deprecation-guide/)：

| 移除版本 | 停止服务的典型高危 API | 替代版本 | 常见破坏点 |
|---|---|---|---|
| v1.16 | `extensions/v1beta1`、`apps/v1beta1`、`apps/v1beta2` | `apps/v1` | `spec.selector` 必填不可变，大批存量 Helm Release 锁死[[26]](https://github.com/helm/helm/issues/7219) |
| v1.22 | `extensions/v1beta1` & `networking.k8s.io/v1beta1`（Ingress）、`apiextensions.k8s.io/v1beta1`（CRD）、`admissionregistration.k8s.io/v1beta1` | 对应 `v1` | Ingress 必填 `pathType`；CRD 强制 OpenAPI v3 Schema |
| v1.25 | `policy/v1beta1`（PDB、PSP）、`batch/v1beta1`（CronJob）、`events.k8s.io/v1beta1` | `policy/v1`、PSA、`batch/v1` | PSP 退场；`policy/v1` 空选择器语义反转[[4]](https://kubernetes.io/docs/reference/using-api/deprecation-guide/) |
| v1.26 / v1.27 | `autoscaling/v2beta2`（HPA，v1.26）、`flowcontrol.apiserver.k8s.io/v1beta1`（v1.26）、`storage.k8s.io/v1beta1`（v1.27） | `v2` / `v1beta2`（v1.29 起 `v1`）/ `v1` | 多指标 HPA 与 APF 模板报错 |
| v1.32 | `flowcontrol.apiserver.k8s.io/v1beta3`（FlowSchema、PriorityLevelConfiguration） | `flowcontrol.apiserver.k8s.io/v1`（自 v1.29） | 自定义多租户 APF 公平调度规则失效（见 [PLT-11](./11-multi-tenancy-noisy-neighbors.md)）[[4]](https://kubernetes.io/docs/reference/using-api/deprecation-guide/) |

### 4.2 四层 API 弃用治理漏斗与 Helm Release 修复闭环

任何单点工具都有盲区，升级前需串联四层检查并配齐修复闭环：

![四层 API 弃用治理漏斗在升级前拦截旧版清单与残留 Helm 元数据](assets/10-k8s-fleet-upgrades-lifecycle/fig-08.svg)

1. **第 1 层 · CI 静态门禁（Fairwinds Pluto）**：在 PR 流水线运行 `pluto detect-files -d ./manifests --target-versions k8s=v1.36.0`（或 `helm template | pluto detect -`）[[20]](https://pluto.docs.fairwinds.com/)，发现目标版本弃用或移除的 `apiVersion` 即以非零码阻断合入，杜绝一边清理旧清单、一边合入旧模板。
2. **第 2 层 · 集群存量扫描（Pluto + kubent）**：运行 `pluto detect-helm -o wide --target-versions k8s=v1.36.0` 扫描线上 Helm Secret 元数据[[20]](https://pluto.docs.fairwinds.com/)，辅以 `kubent` 排查非 Helm 资源的 `last-applied-configuration` 残留。
3. **第 3 层 · 控制面实时指标与审计日志**：`kube-apiserver` 原生暴露 STABLE 级 Gauge 指标 `apiserver_requested_deprecated_apis`（标签为 `group`、`version`、`resource`、`subresource`、`removed_release`）[[5]](https://kubernetes.io/docs/reference/instrumentation/metrics/)。因其类型为 Gauge 而非 Counter，PromQL 需直接筛值而非套 `rate()`：

```promql
sum by (group, version, resource, removed_release) (
  apiserver_requested_deprecated_apis{removed_release="1.32"}
) > 0
```

结合审计日志 `k8s.io/deprecated: "true"` 与 `userAgent` / `user.username`，可精准定位外部 CI、CronJob 与第三方 Operator。

4. **第 4 层 · 云端预检与 CRD 盲区补齐**：AWS EKS Cluster Insights 免费提供 Upgrade Insights，每 24 小时扫描最近 30 天审计日志并支持手工刷新，通过 `aws eks list-insights --cluster-name <name> --filter categories=UPGRADE_READINESS` 区分 `ERROR`（影响 $`N+1`$）与 `WARNING`（影响 $`N+2`$+）[[11]](https://docs.aws.amazon.com/eks/latest/userguide/cluster-insights.html)；GKE Recommender 检测到即将移除的 API 调用时会自动暂停次版本升级，连续 30 天零调用才恢复放行[[18]](https://cloud.google.com/kubernetes-engine/docs/concepts/cluster-upgrades)。需特别注意 AWS 官方明示的盲区：EKS Upgrade Insights 仅评估内置 Kubernetes API，不检测 CRD 自定义资源的弃用版本[[11]](https://docs.aws.amazon.com/eks/latest/userguide/cluster-insights.html)，因此 cert-manager、Argo CD、Crossplane 与 Istio 等 CRD 生态需另行巡检 `spec.versions[].deprecated`。
5. **事后救援闭环（`helm mapkubeapis`）**：最优做法是在控制面升级前先升级业务 Chart；若存量 Release 已因先升控制面而报 `no matches for kind` 锁死，可用 `helm-mapkubeapis` 插件原地改写集群 Secret 中的旧版元数据，使其重新可升级[[21]](https://github.com/helm/helm-mapkubeapis)。改写完成后切勿将 Release 回滚到改写之前的旧 revision，否则会重新激活旧版 API 元数据。

### 4.3 CNI / CSI 插件偏斜与 `failurePolicy: Fail` Webhook 自锁

内置 API 归零后，仍有三类底座组件会在升级中引发数据面与控制面故障：

- **CNI 版本阶跃约束**：CNI 掌控 Pod IP 分配与节点路由（原理见 [NET-14｜云原生｜容器网络底座：Netns、veth、IPVLAN 与 CNI 数据面选型](https://zyaochen.github.io/sre-network/14-container-cni/)）。Amazon VPC CNI 官方明确建议每次只向上更新一个次版本，并对照 `major.minor.patch-eksbuild.build` 兼容表与控制面/节点组协同推进[[14]](https://docs.aws.amazon.com/eks/latest/userguide/managing-vpc-cni.html)。跨多版跳升或旧版 CNI 跑在新节点上，极易诱发 IPAMD 分配失败、前缀碎片重试（见 [PLT-09](./09-multi-cluster-fleet-architecture.md) 案例 5.3）或路由丢失。
- **CSI 驱动与 Sidecar 偏斜**：EBS/PD/Ceph CSI 依赖 `csi-provisioner`、`csi-attacher`、`csi-resizer` 等 Sidecar 监听 Storage API。控制面移除旧接口而 CSI Controller 未同步升级时，节点排空迁移有状态 Pod 会卡在 `Multi-Attach error` 或挂卷超时。
- **单副本 `failurePolicy: Fail` Webhook 自锁**：Kyverno、Gatekeeper 或业务准入 Webhook 若设为 `failurePolicy: Fail` 且仅 1 副本或全部副本恰好落在同批排空节点上，排空终止 Webhook Pod 后 API Server 会拒绝所有新建 Pod 请求——连替换 Webhook 自身的新 Pod 也过不了校验，整集群瞬间自锁。高可用防死锁与原生 CEL 准入替代见 [SEC-15｜云原生与供应链｜准入控制护栏与防死锁设计：CEL 原生准入、Kyverno/Gatekeeper failurePolicy 抉择与集群自锁复盘](https://zyaochen.github.io/sre-security/15-admission-webhook-resilience/) 与 [SEC-14｜云原生与供应链｜Kubernetes 控制面安全加固：API Server 认证鉴权链、etcd 静态加密、Pod 安全标准与元数据 SSRF 封堵](https://zyaochen.github.io/sre-security/14-k8s-controlplane-security/)。

---

## 第 5 章 · 典型故障与公开事故：从跨版排空失控、API 失配到 PDB 社区缺陷

本章严格区分五类来源标签：5.1 与 5.2 为运营方一手公开事故复盘，5.3 为经 GitHub API 核实合入状态的社区缺陷调查，5.4 为按前文模型构造的无具名示意推演。

### 5.1 【公开事故】loveholidays GKE 1.10 至 1.12 跨版升级事故（2019 年 3 月）

2019 年 3 月，loveholidays 工程师 Dmitri Lerko 公开复盘了一次 GKE 1.10.X 至 1.12.5-gke.10 的生产集群升级事故[[22]](https://deploy.live/blog/the-shipwreck-of-gke-cluster-upgrade/)。前期专注迁云导致节点池滞后两个次版本；原估 2–2.5 小时的维护最终演变为跨夜连环排障（复盘未公布总耗时，卡死节点升级记录始于次日 02:23 UTC），期间暴露出五类典型问题[[22]](https://deploy.live/blog/the-shipwreck-of-gke-cluster-upgrade/)：

1. **误选已撤回版本**：GKE 3 月 14 日已公告 `1.12.5-gke.10` 因控制面错误率升高下线，3 月 19 日操作时控制台仍允许选中并触发升级。
2. **`emptyDir` 与 600 秒停机拖垮串行排空**：首批 14 节点（5 分钟/台）即耗逾 1 小时；进入百节点池后单节点排空超 15 分钟，根因是 `emptyDir` Pod 缺 `cluster-autoscaler.kubernetes.io/safe-to-evict: "true"` 注解，且遗留应用设了 `terminationGracePeriodSeconds: 600`（10 分钟），迫使值班人员深夜手工 `kubectl drain --ignore-daemonsets --delete-local-data` 预排空。
3. **6 台僵尸 MIG 节点与 `UPGRADE_NODES` 锁死 UI**：旧节点池滞留 6 台无 Pod 却不回收、不调度的僵尸实例；另一节点池停在 `Done with 1 out of 20 nodes (5.0%)` 且无法在 UI 取消，只能经 `gcloud beta container operations cancel` 强停并留下混版节点。
4. **3 字符命名差掩盖 44–47 字符 Ingress 缺陷**：升级后内部 Ingress 失效，命中仅在 `namespace + name` 长度 44–47 字符触发的已知缺陷（`1.12.6-gke.7` 修复）；测试环境因名称少 3 个字符未能拦住。
5. **次日 HPA 失控与双活跃 ReplicaSet**：次日 CPU HPA 停止上报负载并将副本顶满上限（复盘以 10 副本增至 100 副本为例说明下游连接压力），部分 Deployment 残留两个活跃 ReplicaSet 数小时。

该案例印证了 Wave 0 核查云版本撤回公告、事前治理 `emptyDir` 与长优雅停机、保持预发与生产命名同构的必要性。

### 5.2 【公开事故】Monzo Kubernetes/etcd 升级重配与 Linkerd API 失配全站中断（2017 年 10 月）

2017 年 10 月 27 日，Monzo 发生约 81 分钟（14:10–15:31 英国当地时间，复盘描述约 1.5 小时）重大中断，最初仅影响活期支付，后升级为波及预付卡、活期支付与 App 刷新的全平台中断；工程负责人于 10 月 30 日发表一手复盘[[23]](https://community.monzo.com/t/resolved-current-account-payments-may-fail-major-outage-27-10-2017/26296/95)。两周前平台将 etcd 升级并从 3 节点扩至 9 节点（3 AZ 各 3 台），当日无中断却埋下 Kubernetes/etcd 客户端请求超时缺陷；前一天业务将异常服务缩至 0 副本但保留了空 `Service`。14:10 支付发布后，超时缺陷导致 Linkerd 未收到新 Endpoint 更新（14:12 回滚无效）；14:26 全量重启数百个 Linkerd 实例（14:37 同步重启 3 个 `kube-apiserver`）后，15:13 全站流量归零。15:27 日志确认 Linkerd 解析 `kube-apiserver` 服务发现响应抛 `NullPointerException`——生产 Kubernetes 与 Linkerd 存在 API 兼容失配，无法解析 0 副本空 Service（修复版尚在预发测试）。15:31 删除该空 Service 后全站恢复[[23]](https://community.monzo.com/t/resolved-current-account-payments-may-fail-major-outage-27-10-2017/26296/95)。底座升级引发的 API 失配常呈「冷启动毒丸」形态潜伏，直到数周后节点排空或重启迫使代理全量 List/Watch 才引爆，因此 Wave 0/1 烘焙宜包含核心代理重建验证。

### 5.3 【公开事件·审计报告】Kubernetes #72320 / PR #123428 与 Helm #7219：PDB 排空死锁与旧版 API 锁死发布

两组经 GitHub API 核实状态与合入时间的社区缺陷调查，塑造了当前 K8s 升级治理的两项核心工具：

- **PDB 排空死锁与 `AlwaysAllow` 演进（`kubernetes/kubernetes#72320` → `PR #123428`）**：2018 年 12 月 25 日 `tatsuhiro-t` 提交 `#72320`，复现 3 副本 StatefulSet 同节点陷入 `CrashLoopBackOff` 时 PDB 允许中断归零、连 `kubectl drain --force` 都无法驱逐的死锁[[24]](https://github.com/kubernetes/kubernetes/issues/72320)。社区经 KEP-3017 引入 `unhealthyPodEvictionPolicy`（`#72320` 于 2022 年 12 月 19 日关闭），经 `PR #115363`（2023 年 2 月 16 日合入，Beta）及 `atiratree` 的 `PR #123428`（2024 年 6 月 26 日已合入 `merged=true`），于 Kubernetes 1.31 推进至 GA[[25]](https://github.com/kubernetes/kubernetes/pull/123428)。
- **旧版 API 移除后 Helm Release 锁死（`helm/helm#7219` → `helm-mapkubeapis`）**：2019 年 12 月 12 日 `curtisr7` 提交 `#7219`（58 条讨论，2020 年 10 月 14 日关闭），揭示集群移除 `apps/v1beta1` 后既有 Helm Release 因存储元数据残留旧 API 而使 `helm upgrade` 持续报 `no matches for kind`[[26]](https://github.com/helm/helm/issues/7219)，直接催生官方 `helm-mapkubeapis` 元数据原地改写插件[[21]](https://github.com/helm/helm-mapkubeapis)。

### 5.4 【示意】10 集群多区平台延迟 16 个月跨版升级与毒丸 PDB 级联推演

以下为按机制构造的示意场景，数字为算例，不涉及任何具名组织。某平台运维 10 个集群（核心生产集群 500 节点，常规负载 70%，峰值节点池 78%）。因连续三次封网推迟 3 个次版本，10 个集群超期滑入扩展支持，控制面月费从 730.00 USD 升至 4,380.00 USD（年多付 43,800.00 USD）。在强制升级倒计时下，团队在凌晨 4 小时窗口内对 500 节点核心集群以 $`k=10`$（理论数据面即需 400.0 分钟 / 6.67 小时）启动原地滚动，连踩三雷：控制面升完 20 分钟核心网关因 14 个月未发布的旧 Helm Secret 报 `no matches for kind` 锁死紧急发布（事前漏跑 `pluto detect-helm` 且漏检 CRD 弃用）；随后 6 个单副本 `minAvailable: 100%` 与 4 个未设 `AlwaysAllow` 的 `CrashLoopBackOff` 坏 Pod 分散在 10 台节点上，连续触发 10 次 EKS 15 分钟 `PodEvictionFailure` 中断与人工 50 分钟处置重入，把 400.0 分钟排空拉长至 900.0 分钟（15.00 小时，2.25 倍）并拖入白天高峰；值班慌乱切零 Surge 并把并发拉到 `k=50`，使 78% 高密池负载跳至 86.67% 引发 `Pending` 与 OOMKill。

止血与重构动作精准对应前文算术：冻结零 Surge 并切回 Surge `k=20`（20 台缓冲节点、总额外核时恒定 66.67 节点小时），批量为无状态 PDB 补齐 `AlwaysAllow` 并临时调松零容忍 PDB，用 `helm mapkubeapis` 改写卡死网关元数据；对其余 9 台落后 3 版的集群停用多跳原地路线，改走蓝绿集群重建直达最新标准支持版（单 500 节点群 48 小时双群算力 4,608.00 USD，约相当于该单群 1 年扩展附加费 4,380.00 USD，或 10 集群全舰队 1.26 个月的扩展附加费 3,650.00 USD/月），随后固化 45 天四波次与四层弃用门禁。

![升级卡死按 API 报错、429 排空拒绝与 CNI 失配三条分支处置](assets/10-k8s-fleet-upgrades-lifecycle/fig-09.svg)

---

## 第 6 章 · Runbook：Kubernetes 舰队升级预检、排空卡死处置与蓝绿逃生

以下 12 项检查与处置清单覆盖升级前预检、排空执行与值班止血。所有算术可通过 `python3 calc/10.py` 复算。

- [ ] **检查项 1 · 全舰队版本生命周期与扩展支持账单审计**：每月 1 日执行 `aws eks describe-cluster --name <cluster> --query 'cluster.{ver:version,policy:upgradePolicy.supportType}'` 或 `gcloud container clusters get-upgrade-info <cluster> --region <region>`。阈值：距标准支持到期不足 90 天立即排入下轮四波次；无豁免单的 EKS 集群在到期前切换 `STANDARD` 或完成升级避免 0.60 USD/h 扣费；GKE「No Channel」集群在 2027-06-14 前迁入 Regular/Stable 频道。
- [ ] **检查项 2 · Version Skew 与组件顺序强校验**：运行 `kubectl version` 与 `kubectl get nodes -o custom-columns=NAME:.metadata.name,KUBELET:.status.nodeInfo.kubeletVersion,OS:.status.nodeInfo.osImage`。阈值：原地控制面单步仅跨 1 个次版本；任意 `kubelet` 不新于 `kube-apiserver`，托管节点组落后 ≤ 1 个次版本（上游上限 `n-3`）；跨度 ≥ 2 个次版本直接启动蓝绿集群重建评估。
- [ ] **检查项 3 · CI 静态与集群存量 Helm 旧版 API 扫描**：运行 `pluto detect-files -d ./manifests --target-versions k8s=v1.36.0` 与 `pluto detect-helm -o wide --target-versions k8s=v1.36.0`（辅以 `kubent`）。阈值：命中目标版任意 `REMOVED: true` 条目即为硬阻断（NO-GO），更新 Chart 并升级 Release 后再放行。
- [ ] **检查项 4 · 控制面 Gauge 指标、云端洞察与 CRD 盲区补查**：在 Prometheus 查 `sum by (group, version, resource, removed_release) (apiserver_requested_deprecated_apis{removed_release="<target>"}) > 0`（Gauge 不套 `rate()`）；拉取 `aws eks list-insights --cluster-name <cluster> --filter categories=UPGRADE_READINESS`；补跑 `kubectl get crd -o json | jq -r '.items[] | select(.spec.versions[]? | .deprecated==true) | .metadata.name'` 补齐 EKS 不检 CRD 弃用的盲区。阈值：近 30 天存在命中目标移除版本的内置或 CRD 活跃调用时，定位 `userAgent` 升级调用方并观测归零再升级。
- [ ] **检查项 5 · 卡死 Helm Release 的 `mapkubeapis` 干跑与改写**：遇 `no matches for kind` 先跑 `helm mapkubeapis <release> --namespace <ns> --dry-run` 核对映射，再去掉 `--dry-run` 原地改写 Secret 元数据，随后用新版 `v1` Chart 执行 `helm upgrade` 固化新 revision，并标记改写前的旧 revision 禁止回滚。
- [ ] **检查项 6 · 全集群毒丸 PDB 巡检与 `AlwaysAllow` 批量治理**：运行以下巡检命令揪出零允许中断、缺 `AlwaysAllow` 与空选择器 PDB：
  ```bash
  kubectl get pdb -A -o json | jq -r '
    .items[] | {
      ns: .metadata.namespace, name: .metadata.name,
      allowed: .status.disruptionsAllowed,
      policy: (.spec.unhealthyPodEvictionPolicy // "IfHealthyBudget"),
      emptySel: ((.spec.selector.matchLabels // {} | length) == 0 and (.spec.selector.matchExpressions // [] | length) == 0)
    } | select(.allowed == 0 or .policy != "AlwaysAllow" or .emptySel == true)
    | "\(.ns)/\(.name)\tallowed=\(.allowed)\tpolicy=\(.policy)\temptySel=\(.emptySel)"'
  ```
  阈值：非特批的 `allowed == 0` PDB 数为 0；常规服务统一配置 `unhealthyPodEvictionPolicy: AlwaysAllow`；发现 `emptySel=true` 立即阻断并补齐 `matchLabels`；同步核查核心多副本服务无「零 PDB」裸奔。
- [ ] **检查项 7 · 长优雅停机、`emptyDir` 与僵尸 MIG/ASG 实例清理**：扫描 `terminationGracePeriodSeconds > 120` 的 Pod 与缺 `cluster-autoscaler.kubernetes.io/safe-to-evict: "true"` 的 `emptyDir` Pod，核对底层 MIG/ASG 是否存在无 Pod 僵尸实例。阈值：优雅停机超 300 秒的服务迁入独立长尾节点池；僵尸实例清理完毕后再启动节点池滚动。
- [ ] **检查项 8 · Admission Webhook 高可用与 `kube-system` 豁免校验**：查全集群 `failurePolicy: Fail` 的 `ValidatingWebhookConfiguration` / `MutatingWebhookConfiguration`。阈值：后端 Deployment 副本 ≥ 2、配置跨节点/AZ 反亲和与合理 PDB（`minAvailable: 1`），且 `namespaceSelector` 显式排除 `kube-system` 与核心平台命名空间。
- [ ] **检查项 9 · 目标版本撤回核查与 CNI / CSI 逐版兼容验证**：升级前核对云厂商 Release Notes 确认目标补丁未被撤回；用 `aws eks describe-addon --cluster-name <c> --addon-name vpc-cni` 核对 CNI/CSI 版本兼容矩阵。阈值：Amazon VPC CNI 单步升级 ≤ 1 个次版本；CSI 在 Wave 0 完成「建卷 → 写入 → 排空重挂 → 读校验」端到端验证。
- [ ] **检查项 10 · 500 节点并发度、Surge 缓冲与子网 IP 核算**：运行 `python3 calc/10.py` 核算并发 $`k`$、耗时与缓冲节点数，核验子网空闲 IP ≥ $`k \times (\text{单节点最大 Pod 数} + 1)`$ 与云账号 vCPU 配额。阈值：核心节点组优先 `maxSurge=k, maxUnavailable=0`；若改用零 Surge，严格控制 $`u_{\text{avg}} \cdot N / (N - k) \le 85\%`$。
- [ ] **检查项 11 · 排空卡死值班止血（429 与 `PodEvictionFailure`）**：查排空日志中的 `429 Too Many Requests`、`kubectl get pdb -A`（筛 `ALLOWED DISRUPTIONS=0`）与卡死节点上的 Pod（Karpenter 集群可查 `kubectl get events --field-selector reason=DisruptionBlocked -A`）；坏 Pod 劫持补 `AlwaysAllow`，错误零容忍 PDB 经业务确认扩容至 2 副本或短暂下调 `minAvailable`；仅针对单阻塞 Pod 受控处置，不以整组全局 `--force` 盲目绕过全部 PDB。
- [ ] **检查项 12 · 升级后烘焙验收与不可逆降级兜底**：每波次按 5–7 天稳健烘焙窗完成至少一轮常规发布、一次核心代理/网关 Pod 重建测试（防冷启动 API 失配潜伏），并配告警监控「单 Deployment 双活跃 ReplicaSet 持续 > 30 min」与「HPA 达 100% 上限」。自建集群升级前落盘并演练恢复 etcd 快照；托管集群出现控制面不可恢复退化时触发两步烘焙回滚（GKE 1.33+）或蓝绿全局切回。

---

## 延伸阅读

### 本书相关篇目
- [PLT-01｜声明式底座｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md)
- [PLT-04｜声明式底座｜不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡](./04-immutable-infra-image-factory.md)
- [PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
- [PLT-09｜多集群平台｜多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理](./09-multi-cluster-fleet-architecture.md)
- [PLT-11｜多集群平台｜多租户平台隔离与噪声邻居治理：APF 优先级公平、配额超卖、Namespace 边界与虚拟集群](./11-multi-tenancy-noisy-neighbors.md)
- [PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md)

### 兄弟书稿相关篇目
- [RT-17｜韧性与诊断｜优雅启动、预热与零中断停机：JIT 预热、端点收敛竞态、SIGTERM 排空预算与探针陷阱](https://zyaochen.github.io/sre-runtime/17-graceful-shutdown-startup-probes/)
- [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](https://zyaochen.github.io/sre-runbook/18-kubernetes-sre/)
- [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](https://zyaochen.github.io/sre-runbook/09-change-management/)
- [CTL-11｜伸缩与编排｜Kubernetes 控制面过载：Informer 重新 List 风暴、API 优先级与公平性、工作队列限速](https://zyaochen.github.io/sre-control/11-k8s-control-plane-overload/)
- [DATA-08｜共识与协调｜元数据控制面高可用：etcd BoltDB 配额锁死、碎片压缩、Watch 内存风暴与 ZooKeeper 会话闪断](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)
- [SEC-15｜云原生与供应链｜准入控制护栏与防死锁设计：CEL 原生准入、Kyverno/Gatekeeper failurePolicy 抉择与集群自锁复盘](https://zyaochen.github.io/sre-security/15-admission-webhook-resilience/)
- [NET-14｜云原生｜容器网络底座：Netns、veth、IPVLAN 与 CNI 数据面选型](https://zyaochen.github.io/sre-network/14-container-cni/)
- [SYS-15｜集群与混部｜Kubelet 资源治理：QoS 分级、WorkingSet 口径、驱逐水线与容器 OOM 归因](https://zyaochen.github.io/sre-system/15-kubelet-qos-eviction/)

## 参考文献

[1] Kubernetes Project. Releases: Release History and Patch Support Cadence (2026) [https://kubernetes.io/releases/](https://kubernetes.io/releases/)

[2] Kubernetes Project. Version Skew Policy (2026) [https://kubernetes.io/releases/version-skew-policy/](https://kubernetes.io/releases/version-skew-policy/)

[3] Kubernetes Project. Kubernetes Deprecation Policy (2026) [https://kubernetes.io/docs/reference/deprecation-policy/](https://kubernetes.io/docs/reference/deprecation-policy/)

[4] Kubernetes Project. Deprecated API Migration Guide (2026) [https://kubernetes.io/docs/reference/using-api/deprecation-guide/](https://kubernetes.io/docs/reference/using-api/deprecation-guide/)

[5] Kubernetes Project. Kubernetes Metrics Reference: apiserver_requested_deprecated_apis (2026) [https://kubernetes.io/docs/reference/instrumentation/metrics/](https://kubernetes.io/docs/reference/instrumentation/metrics/)

[6] Kubernetes Project. Disruptions and Unhealthy Pod Eviction Policy for PDBs (2026) [https://kubernetes.io/docs/concepts/workloads/pods/disruptions/](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)

[7] Kubernetes Project. Specifying a Disruption Budget for Your Application (2026) [https://kubernetes.io/docs/tasks/run-application/configure-pdb/](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)

[8] Kubernetes Project. Safely Drain a Node (2026) [https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/](https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/)

[9] Amazon Web Services. Amazon EKS Extended Support for Kubernetes Versions Pricing (2024) [https://aws.amazon.com/blogs/containers/amazon-eks-extended-support-for-kubernetes-versions-pricing/](https://aws.amazon.com/blogs/containers/amazon-eks-extended-support-for-kubernetes-versions-pricing/)

[10] Amazon Web Services. Understand the Kubernetes Version Lifecycle on EKS (2026) [https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html)

[11] Amazon Web Services. Prepare for Kubernetes Version Upgrades with Amazon EKS Cluster Insights (2026) [https://docs.aws.amazon.com/eks/latest/userguide/cluster-insights.html](https://docs.aws.amazon.com/eks/latest/userguide/cluster-insights.html)

[12] Amazon Web Services. Understand Each Phase of Managed Node Group Updates (2026) [https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html)

[13] Amazon Web Services. Amazon EKS Best Practices for Cluster Upgrades (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/cluster-upgrades.html](https://docs.aws.amazon.com/eks/latest/best-practices/cluster-upgrades.html)

[14] Amazon Web Services. Assign IPs to Pods with the Amazon VPC CNI (2026) [https://docs.aws.amazon.com/eks/latest/userguide/managing-vpc-cni.html](https://docs.aws.amazon.com/eks/latest/userguide/managing-vpc-cni.html)

[15] Google Cloud. Google Kubernetes Engine Pricing (2026) [https://cloud.google.com/kubernetes-engine/pricing](https://cloud.google.com/kubernetes-engine/pricing)

[16] Google Cloud. About GKE Release Channels (2026) [https://docs.cloud.google.com/kubernetes-engine/docs/concepts/release-channels](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/release-channels)

[17] Google Cloud. GKE Node Upgrade Strategies: Surge and Blue-Green Upgrades (2026) [https://docs.cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies)

[18] Google Cloud. GKE Standard Cluster Upgrades (2026) [https://cloud.google.com/kubernetes-engine/docs/concepts/cluster-upgrades](https://cloud.google.com/kubernetes-engine/docs/concepts/cluster-upgrades)

[19] Karpenter Project. Disruption, Drift and NodePool Disruption Budgets (2026) [https://karpenter.sh/docs/concepts/disruption/](https://karpenter.sh/docs/concepts/disruption/)

[20] Fairwinds. Pluto Documentation: Find Deprecated Kubernetes apiVersions (2026) [https://pluto.docs.fairwinds.com/](https://pluto.docs.fairwinds.com/)

[21] Helm Project. helm-mapkubeapis: Map Deprecated or Removed Kubernetes APIs in a Release (2026) [https://github.com/helm/helm-mapkubeapis](https://github.com/helm/helm-mapkubeapis)

[22] Dmitri Lerko (loveholidays). The Shipwreck of GKE Cluster Upgrade (2019) [https://deploy.live/blog/the-shipwreck-of-gke-cluster-upgrade/](https://deploy.live/blog/the-shipwreck-of-gke-cluster-upgrade/)

[23] Monzo Engineering. RESOLVED: Current Account Payments May Fail — Major Outage Postmortem (2017) [https://community.monzo.com/t/resolved-current-account-payments-may-fail-major-outage-27-10-2017/26296/95](https://community.monzo.com/t/resolved-current-account-payments-may-fail-major-outage-27-10-2017/26296/95)

[24] Kubernetes Project. Issue #72320: CrashLoopBackoff Pod Cannot Be Evicted Because of PodDisruptionBudget (2018–2022) [https://github.com/kubernetes/kubernetes/issues/72320](https://github.com/kubernetes/kubernetes/issues/72320)

[25] Kubernetes Project. Pull Request #123428: Promote PDBUnhealthyPodEvictionPolicy to GA (2024) [https://github.com/kubernetes/kubernetes/pull/123428](https://github.com/kubernetes/kubernetes/pull/123428)

[26] Helm Project. Issue #7219: No Matches for Kind "Deployment" in Version "apps/v1beta1" (2019–2020) [https://github.com/helm/helm/issues/7219](https://github.com/helm/helm/issues/7219)

---

上一篇：[PLT-09｜多集群平台｜多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理](./09-multi-cluster-fleet-architecture.md) · [目录](./README.md) · 下一篇：[PLT-11｜多集群平台｜多租户平台隔离与噪声邻居治理：APF 优先级公平、配额超卖、Namespace 边界与虚拟集群](./11-multi-tenancy-noisy-neighbors.md)
