# PLT-00｜索引｜SRE-Platform：地图、篇目与阅读路径

> 🎯 **这本书解决什么问题**：大型线上事故里破坏力最广的，往往不是单个业务漏洞，而是平台层把一次配置错误、状态漂移、镜像失效或循环依赖同步放大到全部集群与区域。一行 IaC 变更误删共享网络与数据库，本地状态覆盖叠加自动审批把全栈连同快照一起清空；生产故障要紧急回滚，却发现 CI/CD、镜像库、GitOps 控制器或 SSO/IAM 就部署在受影响的故障域里（控制面自依赖）；多租户共享集群因单租户 API 轮询风暴打垮所有业务，节点滚动升级又被 PDB 和弃用 API 锁死；容量规划没有真实生产压测和 FinOps 约束，平时跨 AZ 流量与闲置机器白烧账单，大促或单区故障时却在子网 IP、云配额和实例库存前撞墙；而从未演练过的区域级冷启动，会在最黑暗的时刻暴露出隐藏的循环启动死锁与冷缓存雪崩。这本书把声明式基础设施、交付与自依赖、多集群平台、容量经济性与混沌冷启动放进同一套可复算的 SRE 工程语言，每篇讲清机制、算术、公开案例与值班 Runbook。
>
> 使用方式：想系统建立云原生平台工程与交付体系，按 PLT-01 至 PLT-20 与 PLT-23 顺序读；带着线上故障或评审问题来的，按下方阅读路径表跳读，或直接翻 PLT-21 的 276 项清单总表与 64 篇次公开一手案例库、PLT-22 的五组 30 条公式速查。文中公开资料核对于 2026 年 12 月。

## 一句话主张

声明式基础设施、CI/CD 与 GitOps 交付、多集群多租户平台、容量与云成本工程以及区域级混沌与冷启动，表面分属不同平台团队，背后受制于同四类工程约束：声明状态切分粒度与漂移累积决定的爆炸半径、控制面与数据面耦合引发的自依赖死锁、N+1 冗余和跨 AZ 成本叠加云库存限制形成的容量经济性边界，以及缺乏静态稳定与冷启动 DAG 验证潜伏的全局级联风险。全书用四个维度审视每一层平台设计：状态与漂移、交付与自依赖、容量与经济性、验证与冷启动。

![从声明式基础设施到区域冷启动，平台故障多坏在跨层放大而非单点漏洞](assets/00-overview/fig-01.svg)

图里从下往上是全书六个阶段，按篇号排列：声明式基础设施 01–04、交付与自依赖 05–08、多集群平台 09–12、容量与经济性 13–16 各 4 篇，混沌与冷启动 17–20 与 23 共 5 篇；索引 21–22 共 2 篇，收全书 276 项检查、64 篇次公开一手案例（按独立事件体系计 63 组独立事件/缺陷族，加 21 组示意推演）与五组 30 条可复算公式。

| 维度 | 回答的问题 | 典型量与工具 | 首次重点展开 |
|---|---|---|---|
| 状态与漂移 | 声明式基础设施状态如何切分、加锁、对齐真实世界并限制变更爆炸半径 | State 粒度、Drift Rate、Plan/Apply 审批、Terraform / OpenTofu / Crossplane | PLT-01、PLT-02、PLT-03、PLT-04 |
| 交付与自依赖 | 构建、制品、GitOps 与变更控制面如何在目标集群故障时仍可独立恢复 | 镜像分发耗时、控制面依赖深度、Break-Glass 路径、ArgoCD / Flux / OCI Registry | PLT-05、PLT-06、PLT-07、PLT-08 |
| 容量与经济性 | 业务峰值、多区冗余与云账单如何在满足 SLO 的前提下收敛到最优成本 | N+1 / N+2 冗余度、安全库存、承诺覆盖率、单位业务成本（Unit Economics） | PLT-13、PLT-14、PLT-15、PLT-16 |
| 验证与冷启动 | 混沌实验、零依赖冷启动与大规模迁移退服怎样暴露隐藏耦合、循环死锁与僵尸流量 | 稳态假说、爆炸半径保护机制、Bootstrap DAG、RTO 关键路径、黑洞预演与合规擦除 | PLT-17、PLT-18、PLT-19、PLT-20、PLT-23 |

## 篇目

全书 23 篇：21 篇正文分五个阶段，外加 PLT-21、PLT-22 两篇索引卷，合计约 97.1 万字符（23 篇正索引合 970,915 字符；其中正文 21 篇 878,644 字符）、207 张章节配图，加上本篇 2 张共 209 张配图。每篇都有一份 12 项的 Runbook 清单：21 篇正文共 252 项检查，两篇索引卷 24 项，全书 276 项。PLT-21 按阶段、场景与根因模式重排全部清单，并收录 64 篇次公开一手案例（32 起公开事故、1 起公开事故·媒体报道、10 则厂商公告、21 起公开事件·审计报告；注：Google Cloud 2025-06-12 Service Control 全球中断在 PLT-18 与 PLT-19 错位剖析两种机制，按独立事件计 63 组）与 21 组示意推演；PLT-22 汇总五组 30 条核心公式，配套 `tools/arith.py` 与各篇 `calc/01.py`–`calc/20.py` 及 `calc/23.py` 只依赖 Python 标准库，均可逐条复算。

| # | 阶段 | 篇目 | 图 | 字符 |
|---|---|---|---|---|
| 01 | 声明式基础设施 | [IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md) | 9 | 4.2 万 |
| 02 | 声明式基础设施 | [基础设施漂移、手动急救与状态对账：Drift 检测、盲目回写灾难与导入治理](./02-config-drift-reconciliation.md) | 9 | 4.4 万 |
| 03 | 声明式基础设施 | [声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价](./03-kubernetes-operators-crossplane.md) | 9 | 4.3 万 |
| 04 | 声明式基础设施 | [不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡](./04-immutable-infra-image-factory.md) | 9 | 4.5 万 |
| 05 | 交付与自依赖 | [CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上](./05-cicd-pipeline-resilience.md) | 9 | 4.0 万 |
| 06 | 交付与自依赖 | [制品库、镜像分发与大规模拉取风暴：OCI Registry 高可用、限流熔断与 P2P 加速](./06-artifact-registry-image-distribution.md) | 9 | 4.3 万 |
| 07 | 交付与自依赖 | [大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md) | 9 | 4.5 万 |
| 08 | 交付与自依赖 | [应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md) | 9 | 4.4 万 |
| 09 | 多集群平台 | [多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理](./09-multi-cluster-fleet-architecture.md) | 9 | 4.2 万 |
| 10 | 多集群平台 | [Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md) | 9 | 4.2 万 |
| 11 | 多集群平台 | [多租户平台隔离与噪声邻居治理：APF 优先级公平、配额超卖、Namespace 边界与虚拟集群](./11-multi-tenancy-noisy-neighbors.md) | 9 | 4.4 万 |
| 12 | 多集群平台 | [内部开发者平台（IDP）的可靠性边界：黄金路径抽象泄漏、模板升级爆炸与自助保护机制](./12-internal-developer-platform-golden-paths.md) | 9 | 4.2 万 |
| 13 | 容量与经济性 | [容量建模与需求预测：业务指标映射、季节性高峰、提前期安全库存与瓶颈木桶](./13-capacity-modeling-demand-forecast.md) | 9 | 4.2 万 |
| 14 | 容量与经济性 | [全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md) | 9 | 4.1 万 |
| 15 | 容量与经济性 | [云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md) | 9 | 4.8 万 |
| 16 | 容量与经济性 | [云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md) | 9 | 4.5 万 |
| 17 | 混沌与冷启动 | [混沌工程实验设计与安全保护：稳态假说、故障注入层次、自动中止与演练真效度](./17-chaos-engineering-game-days.md) | 9 | 4.1 万 |
| 18 | 混沌与冷启动 | [隐蔽依赖发现与控制面隔离：静态稳定性、强弱依赖降级与隐性单点审计](./18-dependency-mapping-hidden-couplings.md) | 9 | 4.0 万 |
| 19 | 混沌与冷启动 | [云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md) | 9 | 4.1 万 |
| 20 | 混沌与冷启动 | [区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md) | 9 | 4.1 万 |
| 23 | 混沌与冷启动 | [计划内大规模迁移与退服工程：整机房搬迁、双写对账、僵尸流量清理与下线验收](./23-large-scale-migration-decommissioning.md) | 9 | 3.7 万 |
| 21 | 索引 | [平台工程 Runbook 总表与公开事故案例库](./21-platform-runbook-index.md) | 9 | 4.6 万 |
| 22 | 索引 | [平台工程可靠性算术速查：爆炸半径、镜像分发、容量冗余与冷启动公式](./22-platform-arithmetic.md) | 9 | 4.6 万 |

## 阅读路径

![按平台层线上异常定位维度，再直达对应篇目](assets/00-overview/fig-02.svg)

先判断故障是状态误删与漂移、交付与控制面自依赖、多集群容量与成本失控，还是隐蔽依赖与冷启动死锁，再按下表直接翻到对应篇目。

| 你手上的问题 | 先读 | 再读 |
|---|---|---|
| 大 State 跑一次 Plan 要十几分钟、并发锁排成队，或者担心一次手误删光 VPC 和数据库 | PLT-01 | PLT-02、PLT-22 第 2 章 |
| 线上救急手动改过防火墙或安全组，怕下次自动 Apply 把急救配置静默覆盖回去 | PLT-02 | PLT-01、PLT-08 |
| 装了上千个 Crossplane/ACK CRD 后 kube-apiserver 内存暴涨、发现风暴压垮云 API 配额 | PLT-03 | PLT-11、PLT-15 |
| 机群里混着跑了两年的雪花服务器，或者内核/OS 安全补丁一滚就拖垮生产 | PLT-04 | PLT-10、PLT-06 |
| 线上出 Sev-1 急着发回滚，却发现 CI/CD、SSO 或构建集群就挂在同一个故障域里 | PLT-05 | PLT-08、PLT-18 |
| 大促扩容或节点重建时几百台机器同时拉数 GB 镜像把 Registry 压垮，或公网镜像源限流断链 | PLT-06 | PLT-04、PLT-15 |
| ArgoCD/Flux 接管几百个集群后同步卡慢，或者一次 Helm/Generator 空输出把全群资源 Prune 光 | PLT-07 | PLT-08、PLT-09 |
| 常规 GitOps 与审批通道已瘫痪，需要一套可审计、能事后状态回填的离线破窗回滚方案 | PLT-08 | PLT-05、PLT-02 |
| 单集群逼近节点、Pod 或 etcd 拐点，需要设计 Cell 化多集群拆分与跨集群流量治理 | PLT-09 | PLT-10、PLT-19 |
| K8s 跨版本升级反复卡在 PDB 死锁与弃用 API，在原地升级与蓝绿重建之间犹豫 | PLT-10 | PLT-09、PLT-04 |
| 多租户共享集群被单个租户的大 LIST 或未关闭日志句柄拖垮，需要配 APF 与隔离边界 | PLT-11 | PLT-03、PLT-09 |
| 平台团队维护的黄金路径模板一升级就炸一片服务，或自助脚手架悄悄暴露凭据 | PLT-12 | PLT-07、PLT-01 |
| 大促/回归高峰前要做业务指标到机群资源的容量映射与提前期安全库存测算 | PLT-13 | PLT-14、PLT-15 |
| 想用真实生产流量测出真实瓶颈拐点，又怕影子写流量污染数据库或反拖垮线上 | PLT-14 | PLT-13、PLT-17 |
| 扩容时撞上子网 IP 耗尽、云 API 限流或区域库存不足（InsufficientInstanceCapacity） | PLT-15 | PLT-13、PLT-19 |
| 跨 AZ 流量费占了大头、RI/Savings Plan 买多买少拿不准，要权衡高可用冗余与单位成本 | PLT-16 | PLT-13、PLT-22 第 5 章 |
| 混沌演练怕弄假成真打挂生产，或演练了半年却没发现任何真实故障模式 | PLT-17 | PLT-18、PLT-19 |
| 系统表面按区域部署却在单机房或全局控制面故障时一起挂，要排查隐蔽耦合与静态稳定 | PLT-18 | PLT-05、PLT-19 |
| 单云区域出大规模故障要跨区撤离，要算清 RTO、跨区容量预置与多云现实边界 | PLT-19 | PLT-18、PLT-20 |
| 区域彻底失电或全集群清零后如何按 Tier-0 无环依赖顺序拉起，避免冷启动死锁与缓存雪崩 | PLT-20 | PLT-08、PLT-18 |
| 计划内整机房搬迁或跨云迁徙卡在双写对账、最后 10% 僵尸流量退服拖延与合规碎盘销毁 | PLT-23 | PLT-18、PLT-19、PLT-22 第 5 章 |
| 值班定界要查现成命令与同类公开事故，或容量与架构评审要一键复算公式 | PLT-21、PLT-22 | 对应正文第 6 章与 `calc/NN.py` |

## 与系列其他书的分工

本书专注通用云原生与基础设施平台工程：声明式 IaC 状态与漂移、CI/CD 与制品供应链、GitOps 与 Break-Glass、多集群多租户平台、容量压测与 FinOps，以及混沌演练与区域级冷启动。下表是正文中外链交给兄弟书展开的部分。

| 主题 | 在这里 | 在别处 |
|---|---|---|
| 变更管理、容量与过载、混沌演练、K8s SRE、Everything as Code 与云容灾方法论导论 | 引用 SRE-09、SRE-10、SRE-16、SRE-18、SRE-20、SRE-22 的原则，展开为平台机制、算术与 Runbook | [SRE-RunBook](https://zyaochen.github.io/sre-runbook/) |
| 协议栈、Clos 机房、跨区骨干、CNI/eBPF 与万卡 RDMA 网络 | PLT-09、PLT-16、PLT-19 只关注多集群逻辑互联、跨 AZ 流量计费与区域撤离，底层传输协议与物理网络外链 | [SRE-Network](https://zyaochen.github.io/sre-network/) |
| Linux 内核调度、虚拟内存、容器运行时与单机 GPU 节点硬件自愈 | PLT-04、PLT-10、PLT-11 聚焦镜像工厂、节点滚动升级与多租户控制面隔离，单机内核与容器运行时外链 | [SRE-System](https://zyaochen.github.io/sre-system/) |
| etcd / ZooKeeper 分布式共识存储引擎与数据库内核一致性 | PLT-09、PLT-10 聚焦多集群控制面切分、CRD 膨胀与舰队升级编排 | [SRE-Data](https://zyaochen.github.io/sre-data/) DATA-08 |
| IAM/RBAC 攻防、K8s 安全加固、Admission Webhook 策略与 SLSA/Sigstore 加密签名 | 本书聚焦交付可用性、构建/制品分发瓶颈、多租户资源隔离与离线应急逃生 | [SRE-Security](https://zyaochen.github.io/sre-security/) SEC-08、SEC-14 至 SEC-16 |
| 遥测采集背压、高基数 TSDB、列式日志、尾部采样、持续剖析与可观测 FinOps | PLT-14、PLT-17 聚焦生产压测与混沌稳态校验，可观测数据管线与监控基础设施工程外链 | [SRE-Observability](https://zyaochen.github.io/sre-observability/) |
| 单闭环控制器动力学、HPA/VPA 振荡、K8s API 过载数学、异常配置与金丝雀序贯检验 | 本书聚焦集群之上的 IaC 状态架构、交付供应链、多集群舰队与区域冷启动 | [SRE-Control](https://zyaochen.github.io/sre-control/) CTL-09 至 CTL-16 |
| 物理机房供电、制冷与底层物理故障域划分 | PLT-09、PLT-19、PLT-20 聚焦云账户/VPC/区域逻辑故障域、云控制面逃生与软件栈冷启动 | [SRE-Facility](https://zyaochen.github.io/sre-facility/) FAC-11 |
| 单服务语言运行时（JVM/Go/Python/Node.js）与 GPU/LLM 专属 AI 基础设施 | 本书聚焦通用云与 Kubernetes 平台工程、交付供应链与容量经济性 | [SRE-Runtime](https://zyaochen.github.io/sre-runtime/)、[SRE-AI Infra](https://zyaochen.github.io/sre-ai-infra/) |
| 全球边缘接入、Anycast/DNS/多 CDN 编排、多级缓存护源、移动端弱网韧性与 95 计费 FinOps | 本书聚焦云内 IaC/CI-CD/多集群平台与区域冷启动，全球边缘分发与端侧韧性外链 | [SRE-Edge](https://zyaochen.github.io/sre-edge/) |
| 分布式算法演进史、22 起跨层大停机逐分钟解剖、50 道开放架构推演题与 TLA+/DES 形式化仿真 | 本书聚焦一线值班排障、定量算术与 Runbook，协议理论、跨层全栈事故、评审推演与形式化仿真外链五卷编外体系 | [分布式算法演进录](https://zyaochen.github.io/distributed-algorithms/)、[世界级生产事故解剖录](https://zyaochen.github.io/outage-anatomy/)、[SRE 架构评审与故障推演](https://zyaochen.github.io/sre-review-drills/)、[可靠性形式化验证与故障仿真](https://zyaochen.github.io/reliability-verification/)、[生产故障现场取证与排障实录](https://zyaochen.github.io/sre-debugging-labs/) |

## 限制

- 事实与数字只取公开来源：云厂商官方事故复盘（AWS、Google Cloud、Cloudflare、GitHub、Fastly、Slack、Discord、Datadog、OpenAI、CircleCI、GitLab、Neon 等）、开源平台项目文档与 GitHub 一手 Issue/PR（Terraform、OpenTofu、Crossplane、Kubernetes、Argo CD、Flux、Spegel、containerd、Envoy、Karpenter、Cilium、Calico、Chaos Mesh、CoreDNS、Vault、etcd 等）、安全公告与监管公开文件。正文每个事实附内联引用，可逐条核对。
- 案例小节标题严格按五类标签区分信息源：`【公开事故】`（运营方一手复盘或实证）、`【公开事故·媒体报道】`（媒体或监管公开文件）、`【厂商公告】`（官方安全公告或官方工程实践）、`【公开事件·审计报告】`（社区 Issue/PR 或独立缺陷调查）、`【示意】`（按机制构造的推演，不出现具名组织）。
- 算例是理论模型加示意参数，正文写明了口径、前提与失效边界，均可通过 `calc/NN.py` 与 `tools/arith.py` 复算；它们不替代真实云账号配额核验与真实生产压测。
- 云厂商定价（跨 AZ 流量、预留折扣、NAT 网关等）、配额默认值与开源控制器行为随版本迭代变化，文中公开资料与定价均核对于 2026 年 12 月。状态迁移、破窗回滚、节点排空、故障注入与区域撤离等写操作，上线前先在隔离环境与自动中止保护机制下演练。

---

[目录](./README.md) · 下一篇：[PLT-01｜声明式基础设施｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md)
