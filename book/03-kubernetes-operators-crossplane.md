# PLT-03｜声明式底座｜声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价

> **一句话**：把云基础设施从 Terraform/OpenTofu 的推模式迁到 Crossplane、AWS ACK 或 GCP Config Connector 的持续协调循环，换来了漂移自动收敛与统一控制面抽象，也同步引入三笔隐性代价：数百至上千个 CRD 挤占 `kube-apiserver` 内存与客户端发现、常驻轮询打穿账号级共享云 API 令牌桶，以及级联删除与 Finalizer 死锁放大误删或控制面卡死半径；工程落地的核心在于选择性激活 CRD、拉长轮询并按账号分桶，再以留存策略、Usage 依赖锁与准入策略组成防删闭环。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何装上全量 AWS/GCP Provider 后还没建一个云资源，`kube-apiserver` 内存就跃升超 2 GiB、`kubectl` 频繁触发限流，甚至在托管集群上拖入反复修复状态？
> - 为何 2,000 个托管资源里仅含 400 个 RDS 对象，按 Crossplane 默认 1 分钟轮询不到 1 分钟便打穿 AWS 账号共享令牌桶，连在线业务查询也一起返回 `ThrottlingException`？
> - 为何接入 GitOps 后一次误删 Namespace 能在秒级清空生产数据库，而即便配置了 `Orphan` 或 `Usage` 依赖锁，遇上 `Foreground` 删除或 Provider 失联仍会让 Namespace 永久卡死在 `Terminating`？
> - Crossplane v2（Namespaced MR、MRD/MRAP、`managementPolicies`）、AWS ACK 与 GCP Config Connector 的默认周期与防删语义有何实质差异，团队该如何定量选型？
>
> 使用方式：第 1 章拆解推模式到持续协调的范式权衡与三类控制器对比；第 2 章量化 CRD 规模化对 API Server、聚合发现与 etcd 的控制面代价；第 3 章给出 2,000 资源轮询 QPS 与云 API 配额算术；第 4 章构建防删与解卡防线；第 5 章对照三起开源社区一手缺陷调查与一组示意推演；值班排障直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **持续协调把离线状态锁换成常驻控制面税**：推模式 IaC 仅在 CI 运行 `plan`/`apply` 时调用云 API；迁入 Kubernetes 控制器后，状态迁进 etcd，控制器周期轮询云端。三类方案默认漂移周期跨度达两数量级：Crossplane 核心 `--poll-interval=1m`（60 s），Upjet AWS `--poll=10m`（600 s），GCP Config Connector 典型平均 600 s，AWS ACK 默认 10 小时（36,000 s）[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)[[10]](https://aws-controllers-k8s.github.io/community/docs/user-docs/drift-recovery/)[[13]](https://docs.cloud.google.com/config-connector/docs/concepts/reconciliation)[[27]](https://docs.crossplane.io/latest/guides/pods/)。
- **CRD 规模比实例数更早撞上控制面天花板**：Crossplane 官方估算每活跃 CRD 占约 3 MiB `kube-apiserver` 内存[[3]](https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/)。在 450 MiB 基础内存之上装 600 个 CRD，总内存即达 2,250 MiB（CRD 占 1,800 MiB、80.0%）；1,500 个 CRD 达 4,950 MiB（4.83 GiB）。启用 Crossplane v2 MRD + MRAP，从 1,200 个 MRD 仅激活 45 个生产 CRD，可将 CRD 内存从 3,600.0 MiB 压至 135.0 MiB（降 96.25%）[[4]](https://docs.crossplane.io/latest/managed-resources/managed-resource-activation-policies/)。
- **单账号高频轮询会连坐打死正常业务 API**：Amazon RDS 按单账号×单区域维护唯一共享令牌桶（突发 300 req、稳态 12 req/s）[[19]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html)。2,000 个资源（含 400 个 RDS、业务基线 4.0 req/s）在 1 分钟轮询下产生 83.33 req/s 总读 QPS 与 13.33 req/s RDS QPS，叠加业务达 17.33 req/s（144.4%），56.25 s 打空突发桶并报 `ThrottlingException`；调至 30 分钟后降至 4.44 req/s（37.0%），单账号安全上限从 132 个升至 3,960 个。
- **物理防删与防卡死需四道纵深防线协同**：Crossplane v2 命名空间级 MR（`.m.`）移除 `deletionPolicy`，改为 `managementPolicies` 省略 `Delete`[[8]](https://github.com/crossplane/crossplane/releases/tag/v2.0.0)；ACK 用三级 `retain`[[9]](https://aws-controllers-k8s.github.io/docs/guides/deletion-policy/)；Config Connector 用 `abandon`[[12]](https://docs.cloud.google.com/config-connector/docs/how-to/managing-deleting-resources)。80 资源生产 Namespace 误删时，默认 `Delete` 留存 0/80（0.0%），分层留存保住 36/80（核心 12 库 100.0%），叠加 `Usage` 与 CEL VAP 守住 80/80（100.0%），但 Provider 宕机仍会致 Finalizer 卡死。
- **三起社区缺陷揭示控制面真实失效路径**：2021 年 700+ CRD 引发 OpenAPI v2 20 分钟 CPU 饱和与 GKE 反复修复[[22]](https://github.com/kubernetes/kubernetes/issues/105932)；2026 年 `provider-kubernetes` 在 1,572 CRD 集群因每轮重建客户端触发 614 + 614 次聚合发现与 2.8 倍内存回归[[24]](https://github.com/crossplane-contrib/provider-kubernetes/issues/541)；2026 年 Crossplane v2.4.2 仍存在自引用 `Usage` 遇 `Foreground` 删除双向死锁的开放议题[[26]](https://github.com/crossplane/crossplane/issues/7943)。

本篇承接 `PLT-01` 与 `PLT-02`，位于「状态与漂移」维度的架构转折点。将云资源纳入 Kubernetes 控制循环虽支撑起 `PLT-07` GitOps 与 `PLT-12` 内部开发者平台，却把云 API 配额、CRD 发现与删除拓扑绑进了集群控制面核心故障域，算清这三笔代价并装上护栏方能生产落地。

![声明式云资源控制器把状态迁入集群并叠加三道控制面防线](assets/03-kubernetes-operators-crossplane/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 从 Terraform 迁到持续协调换来了什么、付出了什么？ | Push vs Pull 协调闭环、三类控制器架构与 v2 演进 | Crossplane v2、ACK、Config Connector |
| 第 2 章 | 为何装满 CRD 还没建资源，API Server 就内存告警？ | 单 CRD 3 MiB 内存、OpenAPI/聚合发现、etcd 写放大、MRAP | `kubectl get mrd/mrap`、APF、`calc/03.py` |
| 第 3 章 | 持续轮询怎样打穿云 API 限流？如何定量核算周期与分账号？ | 共享令牌桶、RDS 12 req/s 边界、多账号分桶、分级轮询 | `DeploymentRuntimeConfig`、ACK CARM |
| 第 4 章 | 误删 XR/Namespace 怎么防删库？Finalizer 卡死怎么解？ | `managementPolicies`、`retain`/`abandon`、`Usage`、CEL VAP | `kubectl`、VAP、`calc/03.py` |
| 第 5 章 | 真实社区里 CRD 过载、发现风暴与删除死锁如何引爆？ | OpenAPI 饱和、每轮全量发现回归、Foreground×Usage 死锁 | GitHub 一手 Issue/PR 证据链 |
| 第 6 章 | 值班遇 CRD 内存高、限流或 Namespace 卡死怎么按步止血？ | 12 项量化阈值、降载命令与无损摘除 Finalizer 流程 | `kubectl`、`jq`、PromQL、`calc/03.py` |

---

## 第 1 章 · 从一次性执行到持续协调：范式转移的收益与隐性成本

将云资源交由 Kubernetes Custom Controller 管理，底层完成的是控制范式的根本切换：从 CI 触发的开环批处理（Push-based IaC），转为 7×24 小时常驻的闭环反馈控制（Continuous Reconciliation）。这套机制大幅压缩了手工漂移潜伏期并统一了平台自助界面，但在规模跨过数百资源后，其隐性代价会沿 API Server、etcd 与云 API 限流墙同步显现。

### 1.1 Push-based IaC 与声明式控制器的本质分水岭

在 `PLT-01` 的 Terraform/OpenTofu 模式下，期望配置在 Git，映射状态在远端对象存储文件。无 CI 触发时引擎彻底休眠：常驻内存与云 API 读 QPS 均为 0。其短板在于两次 `plan` 之间存在漂移盲区，并发变更受制于单状态文件互斥锁，且 HCL Module 难以直接作为运行期自助 API 暴露给应用研发。

Kubernetes 云资源控制器通过 CustomResourceDefinition（CRD）把云端对象注册为原生 Kubernetes REST 端点[[14]](https://kubernetes.io/docs/concepts/extend-kubernetes/api-extension/custom-resources/)。研发提交 YAML 清单后，常驻集群的控制器通过 Informer Watch 监听变更、翻译为云厂商 API 调用，并将云端 ARN、连接端点与就绪条件回写到对象的 `status` 字段。

![持续协调把离线状态锁换成常驻轮询与集群控制面负载](assets/03-kubernetes-operators-crossplane/fig-02.svg)

二者的工程置换清晰直观：持续协调以「常驻控制面算力 + etcd 存储 + 持续云 API 读配额」，换取「漂移自动收敛 + 原生 Namespace/RBAC 隔离 + 应用与底座统一 GitOps 交付」。代价在于，原本仅在发布窗口短暂运行的 IaC 引擎，从此成为与生产集群和生产云账号强耦合的常驻关键服务。

### 1.2 持续协调循环解剖：Watch、Observe、Diff、Act 与 Requeue

单个 Managed Resource（MR）在控制器内沿六步闭环运转（单控制器工作队列限速与振荡数学见兄弟书 `CTL-11` 与 `CTL-12`）：

1. **Watch 或定时入队**：集群内 `spec` 变更与删除由 Informer Watch 秒级触发；即使集群无变更，定时器到期后对象也会重新入队以探测云端外部漂移。
2. **Observe 读云端真实态**：向云厂商发出 `Describe*`/`Get*`/`ListTags*` 请求拉取真实属性。为捕获云控制台的手工改动，每次 Observe 均实打实消耗云 API 配额。
3. **Diff 比对漂移**：逐字段比对期望 `spec` 与云端返回态；Crossplane 若开启 `LateInitialize`，会将云端默认值回填至未显式声明的 `spec.forProvider` 字段[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)。
4. **Act 执行云端写操作**：按差异调用 `Create*`、`Update*` 或 `Delete*`。
5. **Patch Status 写回 etcd**：将最新 `status.atProvider` 与就绪条件（如 `Ready`、`Synced`、`ACK.ResourceSynced`）落盘至 etcd。
6. **Requeue 等待下一轮**：成功后按 `1m`、`10m` 或 `10h` 重新入队；遇限流或错误则进入指数退避队列高频重试。

![持续协调循环把一次状态刷新变成永不停歇的云 API 轮询](assets/03-kubernetes-operators-crossplane/fig-03.svg)

第 2 步「Observe 读云端」与第 5 步「Patch Status 写回 etcd」构成了规模化后的双重放大器：即便一周零发布，2,000 个托管资源按单次 2.5 次读调用、1 分钟轮询运转，每天就会稳定发出 720 万次云 API 请求（83.33 req/s）；若 `status` 存在非幂等抖动，etcd 也会同步承受每天数百万次无效写入。

### 1.3 三大主流路线对比：Crossplane v2、AWS ACK 与 GCP Config Connector

生产落地声明式云资源控制器主要汇聚于三条路线，三者在 CRD 组织、默认轮询激进程度与删除保护语义上存在显著分化：

- **Crossplane v2（含 Upjet Provider Families）**：CNCF 毕业级多云控制面，核心壁垒在于 `Composition` 与 Function 流水线[[6]](https://docs.crossplane.io/latest/composition/compositions/)——平台团队可将 RDS、子网组、KMS 与安全组封装为单一业务语义 Composite Resource（XR）。2025 年 8 月 14 日发布的 Crossplane v2.0.0 带来三项关键演进[[8]](https://github.com/crossplane/crossplane/releases/tag/v2.0.0)：原生推出命名空间级 MR（`.m.` API 组如 `rds.aws.m.upbound.io/v1beta1`）与命名空间级 XR，消除了 v1 时代 Claim/XR 双对象割裂；推出 `ManagedResourceDefinition`（MRD）与 `ManagedResourceActivationPolicy`（MRAP）按需激活 CRD[[3]](https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/)[[4]](https://docs.crossplane.io/latest/managed-resources/managed-resource-activation-policies/)；在 v2 命名空间级 MR 中移除 `deletionPolicy`，收敛至 `managementPolicies`[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)。默认参数上，Crossplane 核心控制面为 `--poll-interval=1m`、`--sync-interval=1h`、`--max-concurrent-reconciles=100`（别名 `--max-reconcile-rate`，v2 核心源码默认值），Upjet AWS Provider Families 默认 `--poll=10m`（带 5% 抖动），单资源可用 `crossplane.io/poll-interval` 注解覆盖[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)[[5]](https://docs.crossplane.io/latest/packages/providers/)[[27]](https://docs.crossplane.io/latest/guides/pods/)。
- **AWS Controllers for Kubernetes（ACK）**：AWS 官方单云原生控制器，按单个 AWS 服务拆为独立 Helm Chart（如 `rds-controller`、`s3-controller`），只装所需服务故 CRD 极轻。漂移策略最克制：资源达到 `ACK.ResourceSynced = true` 后默认每 10 小时（36,000 s）才重新对账一次，可通过 `reconcile.defaultResyncPeriod` 或按 Kind 细分的 `reconcile.resourceResyncPeriods` 调整[[10]](https://aws-controllers-k8s.github.io/community/docs/user-docs/drift-recovery/)。同时原生支持 Cross-Account Resource Management（CARM），按 Namespace 映射不同 AWS 账号 IAM Role 切分限流桶[[11]](https://aws-controllers-k8s.github.io/docs/guides/cross-account/)。
- **GCP Config Connector**：Google Cloud 官方控制器，默认按资源类型设定平均协调间隔（典型约 600 s = 10 min 带抖动），支持单资源注解 `cnrm.cloud.google.com/reconcile-interval-in-seconds` 覆盖；设为 `"0"` 时资源达到 `UpToDate` 即停止周期轮询，仅响应 `spec` 变更[[13]](https://docs.cloud.google.com/config-connector/docs/concepts/reconciliation)。失败重试独立采用指数退避（250 ms 起步至默认上限 2 分钟，v1.160.0+ 直连控制器可用 `cnrm.cloud.google.com/backoff-max-delay-in-seconds` 覆写）[[13]](https://docs.cloud.google.com/config-connector/docs/concepts/reconciliation)。

| 对比维度 | Terraform / OpenTofu | Crossplane v2（含 Upjet Families） | AWS ACK | GCP Config Connector |
|---|---|---|---|---|
| 覆盖云厂商 | 多云 / 任意 Provider | 多云 / 任意 Provider | 仅 AWS | 仅 Google Cloud |
| 平台组合抽象 | 静态 Module | Composition + Function 流水线 | 无原生组合层 | 无原生组合层 |
| CRD 规模特征 | 0 个 | 全装 600–1,500+；MRAP 可压至 <100 | 按服务装，通常 10–80 个 | 全量数百个，支持命名空间模式 |
| 默认漂移周期 | 无常驻轮询 | Core `1m` / Upjet `10m` | `10h`（36,000 s） | 典型平均 `600s`（可设 `0`） |
| 物理防删机制 | Plan 审批 + OPA | v2 `managementPolicies` + `Usage` | `deletion-policy: retain`（三级） | `deletion-policy: abandon` |
| 跨账号/项目隔离 | 独立 State + Role | 多 `ProviderConfig` | Namespace 级 IAM 映射（CARM） | Namespaced Mode 绑 Project |

选型边界随之明朗：单云团队若仅需应用就近申领云服务而不构建跨云抽象 API，直接采用 ACK 或 Config Connector 可省去大量 CRD 与组合层运维负担；需要统一多云黄金路径的内部开发者平台（IDP）适合采用 Crossplane v2，但立项之初便需将 CRD 白名单裁剪、轮询配额与删除护栏作为强制基线。

---

## 第 2 章 · CRD 爆炸的控制面代价：API Server 内存、发现风暴与 etcd 写放大

将云厂商全线资源搬入 Kubernetes，最先击穿的往往不是云端限流，而是集群自身控制面。普通业务集群仅含 20–50 个 CRD；装入全量多云 Provider 后，CRD 总量会陡增 15–30 倍，直接改变 `kube-apiserver` 内存占用、客户端发现延迟与 etcd 写入曲线。

### 2.1 为何单 CRD 消耗约 3 MiB 内存：600 与 1,500 CRD 算例

每注册一个 CustomResourceDefinition，控制面就会在运行期动态分配 REST 路由、存储编解码器、Watch Cache 反射器与结构化 OpenAPI v3 Schema 校验树[[14]](https://kubernetes.io/docs/concepts/extend-kubernetes/api-extension/custom-resources/)[[15]](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/)。Crossplane 官方在 `ManagedResourceDefinition` 文档中给出了明确基线：每个活跃 CRD 约消耗 3 MiB `kube-apiserver` 内存，大型 Provider 轻易吞掉 300 MiB 以上并显著拖慢 `kubectl get managed` 等命令[[3]](https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/)。

在 `calc/03.py` 模型 2 中量化 CRD 从 50 增至 1,500 的逐级开销（单 CRD 3 MiB 锚定 Crossplane 官方文档，其余基础参数为工程示意基线）：设内置 API 基础内存 $`M_{\text{base}} = 450\text{ MiB}`$，单 CRD 内存 $`m_{\text{crd}} = 3.0\text{ MiB}`$；聚合发现 `/apis` 基础体积 $`D_{\text{base}} = 0.35\text{ MiB}`$、单 CRD 元数据示意 $`d_{\text{crd}} = 1.8\text{ KiB}`$；OpenAPI Schema 基础规模 $`O_{\text{base}} = 4.2\text{ MiB}`$、单 CRD 示意 $`o_{\text{crd}} = 28.0\text{ KiB}`$：

$$M_{\text{apiserver}}(N_{\text{crd}}) = 450 + 3.0 \cdot N_{\text{crd}}, \quad D_{\text{agg}}(N_{\text{crd}}) = 0.35 + \frac{1.8 \cdot N_{\text{crd}}}{1024}, \quad O_{\text{schema}}(N_{\text{crd}}) = 4.2 + \frac{28.0 \cdot N_{\text{crd}}}{1024}$$

若控制器存在每轮协调重建客户端缺陷（参照真实缺陷 `#541` 的 300 对象规模），单轮重复发现拉取流量放大至 $`300 \times D_{\text{agg}}(N_{\text{crd}})`$。运行 `python3 calc/03.py` 结果如下：

| 活跃 CRD 数 | CRD 独占内存 | `kube-apiserver` 总内存 | CRD 内存占比 | 聚合发现 `/apis` 体积（示意） | OpenAPI Schema 规模（示意） | 300 对象每轮重拉流量（示意） |
|---:|---:|---:|---:|---:|---:|---:|
| 50 | 150.0 MiB | 600.0 MiB（0.59 GiB） | 25.0% | 0.44 MiB | 5.57 MiB | 131.4 MiB |
| 150 | 450.0 MiB | 900.0 MiB（0.88 GiB） | 50.0% | 0.61 MiB | 8.30 MiB | 184.1 MiB |
| 300 | 900.0 MiB | 1,350.0 MiB（1.32 GiB） | 66.7% | 0.88 MiB | 12.40 MiB | 263.2 MiB |
| 600 | 1,800.0 MiB | 2,250.0 MiB（2.20 GiB） | 80.0% | 1.40 MiB | 20.61 MiB | 421.4 MiB |
| 1,000 | 3,000.0 MiB | 3,450.0 MiB（3.37 GiB） | 87.0% | 2.11 MiB | 31.54 MiB | 632.3 MiB |
| 1,500 | 4,500.0 MiB | 4,950.0 MiB（4.83 GiB） | 90.9% | 2.99 MiB | 45.22 MiB | 896.0 MiB |

![600 个 CRD 让 API Server 内存升至 2250 MiB 且占比达 80%](assets/03-kubernetes-operators-crossplane/fig-04.svg)

安装 600 个 CRD 时，`kube-apiserver` 稳态内存即升至 2,250 MiB（2.20 GiB），其中 80.0% 被大量零实例空 CRD 占据；装满多云 1,500 个 CRD 时单副本静态内存冲上 4,950 MiB（4.83 GiB），中小规格托管控制面一旦叠加 List 峰值便极易触发 OOM 重启循环。

### 2.2 OpenAPI 聚合与 Aggregated Discovery 的演进与反噬

CRD 膨胀同步拖慢所有客户端的 API 发现。传统发现流程需先 `GET /apis` 再逐个 GroupVersion 串行探测，数百个云 API 组会直接触发 `kubectl` 客户端限流；早期 `/openapi/v2` 在每次注册 CRD 时全量重算 Swagger 文档，更在并发安装 700+ CRD 时引发长时间 CPU 饱和，直至 `kubernetes/kube-openapi#251`（2021 年 11 月 4 日合入）落地懒序列化才得以缓解[[22]](https://github.com/kubernetes/kubernetes/issues/105932)[[23]](https://github.com/kubernetes/kube-openapi/pull/251)。

为消除上百次往返，Kubernetes 通过 KEP-3352 引入 Aggregated Discovery（自 1.27 Beta 默认开启），将发现合并为两次大包请求（`GET /api` 与 `GET /apis`）[[18]](https://github.com/kubernetes/enhancements/tree/master/keps/sig-api-machinery/3352-aggregated-discovery)。对启动期查询一次并复用缓存的控制器，这带来了极大加速；但若控制器在每次 reconcile 中误重建客户端与 `RESTMapper`，聚合发现反而会演变为反向放大器——每次调用都下载并反序列化全部上千个 CRD 的多 MB 载荷。

![每次协调重建客户端会把聚合发现放大为数百次全量拉取](assets/03-kubernetes-operators-crossplane/fig-05.svg)

2026 年 8 月 `crossplane-contrib/provider-kubernetes#541` 实证了这一路径：`controller-runtime >= v0.20.0` 将 `RESTMapper` 切至全量聚合发现后，每轮 `Connect` 重建客户端的 `provider-kubernetes` 在 1,572 个 CRD 集群上，300 个 `Object` 单轮协调触发 614 + 614 次聚合发现 `GET`（对比 `v1.2.1` 仅 3 + 3 次），`heap_sys` 峰值达 2,276 MiB，稳态内存增至 2.8 倍、CPU 约 5 倍，直到 2026 年 9 月 2 日合入 PR `#543` 缓存客户端才彻底修复[[24]](https://github.com/crossplane-contrib/provider-kubernetes/issues/541)[[25]](https://github.com/crossplane-contrib/provider-kubernetes/pull/543)。

### 2.3 持续协调的 etcd 写放大：状态抖动如何耗尽 MVCC 配额

健康协调循环在云端无漂移时仅做只读 Observe，不写 etcd。但生产中三类反模式会把纯读轮询变成高频写放大（etcd 存储与压缩机制见兄弟书 `DATA-08`）：每次 Observe 强行刷新 `status` 时间戳或未排序标签列表、GitOps 与 `LateInitialize`/Mutating Webhook 争夺同一字段形成 Fight Loop、以及限流报错导致 `Ready`/`Synced` 条件高频翻转。

按 `calc/03.py` 模型 3，设 $`N = 2{,}000`$ 个 MR、单对象 etcd 序列化体积示意 $`s_{\text{obj}} = 6.0\text{ KiB}`$、auto-compaction 窗口 5 分钟（300 s），状态抖动写回率 $`\gamma`$ 决定 etcd 写入速率与日写入量：

$$W_{\text{etcd}} = \frac{N \cdot \gamma}{T_{\text{poll}}}, \quad V_{\text{day}} = \frac{W_{\text{etcd}} \cdot 86{,}400 \cdot s_{\text{obj}}}{1024^2}\text{ (GiB/day)}$$

| 协调健康状态（N=2,000 MR，6 KiB 示意） | 轮询间隔 | 写回率 $`\gamma`$ | etcd 写速率 | 每日写入次数 | 每日写入量 | 5 分钟未压缩增量 |
|---|---:|---:|---:|---:|---:|---:|
| 健康稳态（仅真实变更写回） | 10m（600 s） | 1.0% | 0.03 writes/s | 2,880 次/天 | 0.02 GiB/day | 0.06 MiB |
| 轻度状态抖动 | 1m（60 s） | 5.0% | 1.67 writes/s | 144,000 次/天 | 0.82 GiB/day | 2.93 MiB |
| 中度状态抖动 | 1m（60 s） | 20.0% | 6.67 writes/s | 576,000 次/天 | 3.30 GiB/day | 11.72 MiB |
| 时间戳全量刷新反模式 | 1m（60 s） | 100.0% | 33.33 writes/s | 2,880,000 次/天 | 16.48 GiB/day | 58.59 MiB |

全量时间戳写回让 etcd 日写入量放大 1,000 倍至 16.48 GiB/day（按未舍入精确值 0.0165 GiB/day 对比 16.48 GiB/day，288 万次/天）；若集群压缩任务暂停或受阻，不到 3 小时即可击穿默认 2 GiB 存储配额，触发全集群只读 `NOSPACE` 锁死。

### 2.4 CRD 规模化三步治理：Provider Families、MRD/MRAP 与 APF 隔离

压低控制面税遵循三条可落地路径：

1. **按服务拆分 Provider**：淘汰 700–900+ CRD 的单体包，使用 Crossplane Provider Families 子包（如 `provider-aws-rds` 共享 `provider-family-aws`）或天然按服务分装的 AWS ACK[[5]](https://docs.crossplane.io/latest/packages/providers/)。
2. **Crossplane v2 MRD + MRAP 选择性激活**：Crossplane v2.0+ 将 Provider CRD 自动转为轻量 `ManagedResourceDefinition`（默认 `Inactive` 不向 API Server 注册 CRD）[[3]](https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/)。生产安装先传 `--set provider.defaultActivations={}` 禁用全量 `default` MRAP，再用显式白名单按需激活[[4]](https://docs.crossplane.io/latest/managed-resources/managed-resource-activation-policies/)。按 `calc/03.py` 复算，1,200 个多云 MRD 仅激活 45 个生产所需 CRD 时，API Server CRD 内存从 3,600.0 MiB 降至 135.0 MiB，直降 96.25%（MRD 从 `Inactive` 转 `Active` 为单向，上线前收紧白名单）。

```yaml
# Crossplane v2：禁用 default 全量激活后，仅激活生产白名单内的命名空间级 MRD
apiVersion: apiextensions.crossplane.io/v1alpha1
kind: ManagedResourceActivationPolicy
metadata:
  name: prod-aws-core-allowlist
spec:
  activate:
    - "instances.rds.aws.m.upbound.io"
    - "subnetgroups.rds.aws.m.upbound.io"
    - "parametergroups.rds.aws.m.upbound.io"
    - "buckets.s3.aws.m.upbound.io"
    - "*.kms.aws.m.upbound.io"
```

3. **APF 并发隔离**：通过 Kubernetes `FlowSchema` 与 `PriorityLevelConfiguration` 将 Provider ServiceAccount 划入独立低优先级配额（占总并发席位 10%–15%）[[17]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)，保证 Provider 重启 Relist 时不抢占节点心跳与调度器席位。

---

## 第 3 章 · 持续轮询与云 API 配额算术：当控制器把业务一起限死

化解集群内部开销后，声明式控制器很快会撞上云厂商的 Account/Project 级共享 API 限流墙。其最大破坏力在于「跨面连坐」：云平台不区分读请求来自后台控制器还是在线故障切换脚本，一旦控制器打空共享桶，同账号同区域所有业务管理面调用都会一并陷入 `ThrottlingException` 或 `403 rateLimitExceeded`。

### 3.1 AWS 与 GCP 账号级共享配额的真实规则

- **Amazon RDS API（单账号×单区域单共享令牌桶）**：AWS 官方限流文档规定，每个 AWS 账号在每个 Region 仅有一个所有 RDS API 动作共享的令牌桶，涵盖 SDK、CLI、控制台与三方控制器；默认突发容量 300 req、稳态速率 12 req/s，超限返回 `ThrottlingException: Rate exceeded`[[19]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html)。
- **Amazon EC2 API（单账号×单区域分类令牌桶）**：EC2 按非变更读、变更写与资源密集型拆桶，超限返回 `RequestLimitExceeded`[[20]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。高频轮询上千个 VPC/安全组/子网同样会挤占同区 Cluster Autoscaler 与负载均衡控制器的读桶余量。
- **Google Cloud Compute Engine API（单 Project×分钟同步重置窗口）**：按 Project 与方法组统计速率配额，在每分钟整点同步重置（如 `10:00:15` 耗尽需等到 `10:01:00` 恢复），超限返回 HTTP `403` 与 `rateLimitExceeded`；在 `list`/`aggregatedList` 过滤掉超 10,000 资源时还会触发额外配额扣减[[21]](https://docs.cloud.google.com/compute/api-quota)。

### 3.2 算例 1：2,000 个托管资源持续轮询 QPS 与 56.25 秒打穿 RDS 桶

用 `calc/03.py` 模型 1 量化单 AWS 账号×单 Region 下托管 $`N = 2{,}000`$ 个 MR 的持续读税（示意构成：400 个 RDS 相关 MR + 1,000 个 EC2/VPC/SG MR + 600 个 S3/IAM/KMS MR）。设全量平均每次 Observe 发起 $`k_{\text{avg}} = 2.5`$ 次读调用，RDS 专属每次 Observe 发起 $`k_{\text{rds}} = 2.0`$ 次 `Describe*` 调用，正常业务探活与监控 Exporter 基线占 RDS 桶 $`Q_{\text{biz}} = 4.0\text{ req/s}`$，锚定 AWS 官方配额 $`R_{\text{rds}} = 12.0\text{ req/s}`$、突发 $`B = 300\text{ req}`$：

$$Q_{\text{ctrl}} = \frac{N \cdot k_{\text{avg}}}{T_{\text{poll}}}, \quad Q_{\text{rds,ctrl}} = \frac{N_{\text{rds}} \cdot k_{\text{rds}}}{T_{\text{poll}}}, \quad T_{\text{exhaust}} = \frac{B}{Q_{\text{rds,ctrl}} + Q_{\text{biz}} - R_{\text{rds}}}$$

运行 `python3 calc/03.py` 得出五档周期对比：

| 轮询档位与代表方案 | 轮询间隔 $`T_{\text{poll}}`$ | 2,000 MR 总读 QPS | 400 RDS 控制器 QPS | 账号 RDS 总 QPS（含 4.0 业务） | 占 12 req/s 稳态配额 | 300 突发桶耗尽耗时 |
|---|---:|---:|---:|---:|---:|---:|
| Crossplane 原生默认（1m） | 60 s | 83.33 req/s | 13.33 req/s | 17.33 req/s | 144.4% | 56.25 s |
| 激进高频巡检（3m） | 180 s | 27.78 req/s | 4.44 req/s | 8.44 req/s | 70.4% | 常态未打穿 |
| Upjet / Config Connector 默认（10m） | 600 s | 8.33 req/s | 1.33 req/s | 5.33 req/s | 44.4% | 常态未打穿 |
| 生产稳态调优（30m） | 1,800 s | 2.78 req/s | 0.44 req/s | 4.44 req/s | 37.0% | 常态未打穿 |
| AWS ACK 默认（10h） | 36,000 s | 0.14 req/s | 0.02 req/s | 4.02 req/s | 33.5% | 常态未打穿 |

![1 分钟轮询 400 个 RDS 资源会在 56.25 秒内打穿账号配额](assets/03-kubernetes-operators-crossplane/fig-06.svg)

结果给出三项硬判断：第一，1 分钟轮询下仅 400 个 RDS 对象就耗去 13.33 req/s，叠加 4.0 req/s 业务达 17.33 req/s（144.4%），控制器启动 56.25 秒即打空 300 突发桶，随后 SDK 与退避重试形成雪崩；第二，3 分钟轮询看似未超标（70.4%），但缺乏应对 Pod 重启冷同步与大促扩库的突发余量；第三，10–30 分钟是漂移收敛的甜点区——拉长 `--poll` 仅延后发现「云控制台人工越权改动」的时间，并不拖慢集群内 YAML 变更的 Watch 秒级响应。

### 3.3 四把工程手术刀：分级轮询、多账号分桶、清僵尸与事件驱动

1. **按资源易变性分级设周期**：Crossplane Provider 在 `DeploymentRuntimeConfig` 中设 `--poll=30m` 与 `--max-reconcile-rate=10`（防重启惊群）[[5]](https://docs.crossplane.io/latest/packages/providers/)，极少数高频对象单独加注解 `crossplane.io/poll-interval: "2m"`[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)；ACK 保留 10 小时默认基线并按 Kind 在 `reconcile.resourceResyncPeriods` 局部收紧[[10]](https://aws-controllers-k8s.github.io/community/docs/user-docs/drift-recovery/)；Config Connector 可将静态资源注解 `cnrm.cloud.google.com/reconcile-interval-in-seconds` 调至 `"3600"` 或 `"0"`（注意从 `"0"` 恢复周期对账时单改注解无效，需同时修改 `spec` 或先 `abandon` 再重建）[[13]](https://docs.cloud.google.com/config-connector/docs/concepts/reconciliation)。

```yaml
# Crossplane v2 DeploymentRuntimeConfig：限制 Upjet AWS RDS Provider 轮询周期与并发速率
apiVersion: pkg.crossplane.io/v1beta1
kind: DeploymentRuntimeConfig
metadata:
  name: aws-rds-tuned-runtime
spec:
  deploymentTemplate:
    spec:
      selector: {}
      template:
        spec:
          containers:
            - name: package-runtime
              args:
                - --poll=30m
                - --sync=2h
                - --max-reconcile-rate=10
              resources:
                requests: { cpu: 100m, memory: 256Mi }
                limits: { memory: 1Gi }
```

2. **多 AWS Account / GCP Project 拆分令牌桶**：利用 Crossplane 多 `ProviderConfig`、ACK 的 Namespace 级 CARM[[11]](https://aws-controllers-k8s.github.io/docs/guides/cross-account/) 或 Config Connector Namespaced Mode 按业务线拆账号。以保留 30% 突发余量（上限 8.4 req/s，扣 4.0 req/s 业务基线后控制器净预算 4.4 req/s）为安全红线，`calc/03.py` 给出拆分与调优的组合矩阵：

| 治理策略 | 单账号 RDS 数 | RDS 控制器 QPS | 单账号总 QPS | 占 12 req/s 比例 | 单账号安全上限（70% 红线，4.4 req/s） |
|---|---:|---:|---:|---:|---:|
| 1 账号 · 1m 轮询 | 400 | 13.33 req/s | 17.33 req/s | 144.4% | 132 个 |
| 2 账号 · 1m 轮询 | 200 | 6.67 req/s | 10.67 req/s | 88.9% | 132 个/账号 |
| 4 账号 · 1m 轮询 | 100 | 3.33 req/s | 7.33 req/s | 61.1% | 132 个/账号 |
| 8 账号 · 1m 轮询 | 50 | 1.67 req/s | 5.67 req/s | 47.2% | 132 个/账号 |
| 1 账号 · 10m 轮询 | 400 | 1.33 req/s | 5.33 req/s | 44.4% | 1,320 个 |
| 1 账号 · 30m 轮询 | 400 | 0.44 req/s | 4.44 req/s | 37.0% | 3,960 个 |

![多账号拆分与调大轮询间隔可把单账号 RDS 占用压至 37%](assets/03-kubernetes-operators-crossplane/fig-07.svg)

可见调大轮询的杠杆远高于单纯堆账号：8 账号跑 1 分钟轮询单账号仍占 47.2%，而调至 30 分钟后单账号即可压到 37.0% 并将安全上限扩至 3,960 个（为 1 分钟轮询的 30 倍）。生产基线为双管齐下：按业务故障域拆账号（详见 `PLT-15`），并将常驻控制器占比压在单账号限额的 15% 以下。

3. **清理高频重试的僵尸报错对象**：长期 `Synced=False` 或 `ACK.Terminal=True` 的坏对象会持续落在指数退避重试队列里消耗配额，对一时无法修复的对象先设 Crossplane `managementPolicies: []` 暂停协调[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)。
4. **用事件驱动替代盲目短轮询**：用 AWS CloudTrail + EventBridge（或 GCP Audit Logs）实时捕捉人工控制台修改，再对受影响对象打 `crossplane.io/reconcile-requested-at` 注解触发单点即时对账[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)[[19]](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html)。

---

## 第 4 章 · 级联删除、Finalizer 卡死与云资源防删防线

声明式控制器接入 GitOps 后，删除动作从「多步人工审批」退化成了「删目录、改 Helm Release 名或误敲 `kubectl delete ns`」。Kubernetes 垃圾回收器（GC）会在数秒内把逻辑删除翻译成物理 `DeleteDBInstance`；而用于保序清理的 Finalizer 与依赖锁，又在另一端埋下了 Namespace 永久卡死 `Terminating` 的风险。

### 4.1 级联删除传导链：Finalizer、`ownerReferences` 与 Namespace 扫荡

Kubernetes 删除托管云资源遵循三条底层语义[[15]](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/)[[16]](https://kubernetes.io/docs/concepts/architecture/garbage-collection/)：

- **Finalizer 拦截回收**：创建 MR 时控制器写入专属 Finalizer（如 `finalizer.managedresource.crossplane.io`）。`kubectl delete` 仅写入 `metadata.deletionTimestamp`，控制器 Watch 到时间戳后依据留存策略决定是否调用云端 `Delete*`，执行完毕才剥离 Finalizer 释放 etcd 对象。
- **三种级联传播语义**：父 XR 通过 `ownerReferences` 关联子 MR。`Background`（kubectl/Helm 默认）立即删父 XR 并在后台异步删子 MR，子对象报错容易被掩盖；`Foreground` 给父 XR 挂 `foregroundDeletion` Finalizer，等待所有 `blockOwnerDeletion: true` 的子对象彻底消失后再删父对象；`Orphan` 仅删父 XR 并保留子 MR（仅限 K8s 对象层面，不改变子 MR 自身的云端删除策略）[[16]](https://kubernetes.io/docs/concepts/architecture/garbage-collection/)。
- **Namespace 删除的全局扫荡**：在 Crossplane v2（`.m.` 命名空间级 MR）、ACK 与 Config Connector Namespaced Mode 下，执行 `kubectl delete namespace <ns>` 会由 Namespace 控制器批量删除该命名空间内所有命名空间级资源，无护栏时等价于一键清空整条业务线的云底座。

### 4.2 三家控制器防删原语对照与 80 资源 Namespace 误删算例

三大控制器的物理留存字段各不相同，跨平台混用极易遗漏：

- **Crossplane v1 → v2 关键切换**：v1 集群级 MR 使用 `spec.deletionPolicy: Orphan`（默认 `Delete`）[[2]](https://docs.crossplane.io/v1.20/concepts/managed-resources/)；Crossplane v2 命名空间级（`.m.`）MR 已移除 `deletionPolicy`，完全由 `spec.managementPolicies`（默认 `["*"]`）控制[[1]](https://docs.crossplane.io/latest/managed-resources/managed-resources/)[[8]](https://github.com/crossplane/crossplane/releases/tag/v2.0.0)。实现 `Orphan` 需显式省略 `"Delete"`（如 `["Create", "Observe", "Update", "LateInitialize"]`，配 `initProvider` 时同步省略 `"LateInitialize"`），只读纳管则写 `["Observe"]`。旧版集群级资源上，非默认 `managementPolicies` 优先于 `deletionPolicy`。
- **AWS ACK 三级优先级**：注解 `services.k8s.aws/deletion-policy: "retain"`（默认 `"delete"`）按「单资源注解 → Namespace 级注解（支持单服务 `{service}.services.k8s.aws/deletion-policy` 或全服务） → 控制器 Helm 默认」依次匹配，先命中者生效[[9]](https://aws-controllers-k8s.github.io/docs/guides/deletion-policy/)。
- **GCP Config Connector**：通过单资源注解 `cnrm.cloud.google.com/deletion-policy: "abandon"`（未设置或 `"delete"` 时默认删除底层资源）保留底层 GCP 资源，也常用于跨 Namespace 无损迁移[[12]](https://docs.cloud.google.com/config-connector/docs/how-to/managing-deleting-resources)。

以 `calc/03.py` 模型 4 评估生产命名空间 `prod-payments`（含 80 个云资源：12 个核心有状态存储 RDS/S3/KMS、24 个网络与身份基座 VPC/Subnet/IAM、44 个无状态外围 SQS/Alarm/TargetGroup）遭遇误删的留存边界：

| 防线组合 | 物理云资源留存 | 总留存率 | 12 核心存储留存率 | 物理误删数 | Namespace 卡死 `Terminating` |
|---|---:|---:|---:|---:|---|
| A. 默认 `Delete`（无额外护栏） | 0 / 80 | 0.0% | 0.0% | 80 | 否（全删完即回收） |
| B. 分层 `Orphan`/`retain`（核心+网络留存） | 36 / 80 | 45.0% | 100.0% | 44 | 否（44 外围需重建） |
| C. 全量 `Orphan` + `Usage` + VAP 拦截 | 80 / 80 | 100.0% | 100.0% | 0 | 否（准入层直接拒绝） |
| D. 配了 `Orphan` 但 Provider 宕机/失权 | 80 / 80 | 100.0% | 100.0% | 0 | 是（Finalizer 无人摘除） |

![误删 Namespace 时仅靠单点策略无法同时保住数据与防卡死](assets/03-kubernetes-operators-crossplane/fig-08.svg)

方案 D 揭示了最常被忽视的边界：所有留存策略均依赖活跃的控制器进程读取策略并主动剥离 Finalizer[[16]](https://kubernetes.io/docs/concepts/architecture/garbage-collection/)。一旦误删恰逢 Provider 宕机、升级期旧 ServiceAccount 权限吊销，或 `ProviderConfig`/凭据 Secret 先一步被删，80 个云资源虽物理幸存，整个命名空间却会永久滞留 `Terminating`，阻断同名恢复。

### 4.3 四道纵深防删架构与无损解卡流程

参照 `PLT-01` 的纵深思路，将防删铺成四道正交防线（准入护栏详见兄弟书 `SEC-15`）：

1. **Kubernetes 原生 CEL `ValidatingAdmissionPolicy`（事前阻断）**：不依赖易自锁的外部 Webhook，直接对带 `platform.example.io/protected: "true"` 标签的 Namespace、XR 与核心 MR 拦截 `DELETE` 操作，要求经审批流程摘除标签后再执行退服。

```yaml
# CEL ValidatingAdmissionPolicy：拦截带保护标签的生产 Namespace 与核心云资源 DELETE
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicy
metadata:
  name: block-protected-cloud-resource-delete
spec:
  failurePolicy: Fail
  matchConstraints:
    resourceRules:
      - apiGroups: [""]
        apiVersions: ["v1"]
        operations: ["DELETE"]
        resources: ["namespaces"]
      - apiGroups: ["rds.aws.m.upbound.io", "s3.aws.m.upbound.io", "rds.services.k8s.aws"]
        apiVersions: ["*"]
        operations: ["DELETE"]
        resources: ["*"]
  validations:
    - expression: "!has(oldObject.metadata.labels) || !('platform.example.io/protected' in oldObject.metadata.labels) || oldObject.metadata.labels['platform.example.io/protected'] != 'true'"
      message: "Refusing DELETE on protected production resource; remove label via approved change first."
```

2. **控制器留存策略与 `Usage` 依赖锁（事中兜底）**：Composition 模板为所有核心存储与网络层默认注入无 `Delete` 的 `managementPolicies`（或 ACK Namespace 级 `retain` / Config Connector `abandon`）；对跨资源拓扑依赖（如应用依赖集群、RDS 依赖子网组）使用 Crossplane `protection.crossplane.io/v1beta1` `Usage`（配合 `spec.reason` 或 `spec.by` + `spec.of` + `replayDeletion: true`）保序防误删[[7]](https://docs.crossplane.io/latest/managed-resources/usages/)，同时避开第 5.3 节的自引用 `Foreground` 死锁拓扑。
3. **Provider IAM 最小权限禁删**：日常协调角色显式 `Deny rds:DeleteDBInstance`、`rds:DeleteDBCluster`、`ec2:DeleteVpc`，计划内退服走受审计 Break-Glass 临时角色（参见 `PLT-08`）。
4. **云端原生保护与正交备份**：数据库开启 `DeletionProtection`，最终可恢复快照落入脱离控制器生命周期的独立 Backup Vault（开启 Vault Lock）或跨账号归档桶。

一旦遭遇 Namespace 或 XR 卡死 `Terminating`，切忌直接循环清空全部 Finalizer。标准无损解卡严格按三步推进：先核查卡死 MR 关联的在线 `Connection Secret`，若存在指向该 MR 的 `ownerReferences` 则先用 JSON Patch 移除，防止 GC 连带删掉生产正在使用的数据库密码或私钥；再查明云端状态与卡死根因，优先恢复控制器自愈；确认需物理留存且无法自愈时，先确保留存策略生效，再精准 Patch 摘除目标 Finalizer 并复核 Namespace `status.conditions` 归零释放。

---

## 第 5 章 · 典型故障与公开事故：CRD 过载、发现风暴与级联删除死锁

声明式云资源控制器领域最富警示价值的一手公开记录，集中于开源社区与上游 Kubernetes 协同演进中暴露出的真实控制面缺陷。以下三起案例均经 GitHub 接口逐条核实状态与合入日期，末节附一组按本文四套模型构造的连环雪崩示意推演。

### 5.1 【公开事件·审计报告】Crossplane 安装 700+ CRD 触发 kube-apiserver OpenAPI 饱和与 GKE 反复修复（2021 年 9–11 月）

2021 年 9–10 月，Crossplane 与 Terrajet（后演进为 Upjet）维护者在批量生成全量云厂商 CRD 时，系统复现并披露了控制面过载瓶颈（见上游 `kubernetes/kubernetes#105932` 及关联实验记录）[[22]](https://github.com/kubernetes/kubernetes/issues/105932)。

实测记录显示：全量生成的 `provider-tf-aws` 含 765 个 CRD，`provider-tf-azure` 含 658 个 CRD。在 8 核 arm64 本地控制面上集中提交 750+ 个 CRD 时，`kube-apiserver` 因后台 `/openapi/v2` 聚合发布任务进入长达约 20 分钟的高 CPU 饱和；在已有 765 个 AWS CRD 的集群上追加 658 个 Azure CRD 时，发布总耗时进一步拖长至约 74 分钟，呈明显超线性退化。在托管 GKE 集群上安装 650+ 个 CRD（总计 685 个）后，即便不再做任何写操作、仅运行只读 `kubectl get`，该 GKE 集群仍在 `repairing` 与 `available` 之间反复震荡了很长时间[[22]](https://github.com/kubernetes/kubernetes/issues/105932)。

上游随后在 `kubernetes/kube-openapi#251`（已于 2021 年 11 月 4 日正式合入）落地 `/openapi/v2` 懒序列化修复[[23]](https://github.com/kubernetes/kube-openapi/pull/251)，并将 `kubectl` 发现突发限额提升至 300。Crossplane 生态由此转向 Provider Families 拆分，并最终在 2025 年 8 月发布的 v2.0.0 以 MRD + MRAP 选择性激活从源头控制活跃 CRD 数量[[3]](https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/)[[8]](https://github.com/crossplane/crossplane/releases/tag/v2.0.0)。

### 5.2 【公开事件·审计报告】provider-kubernetes Aggregated Discovery 每轮重拉回归：1,572 CRD 触发 2.8 倍内存与 614 次发现风暴（2026 年 8–9 月）

2026 年 8 月 18 日，开发者 jonasz-lasut 在 `crossplane-contrib/provider-kubernetes#541` 中提交了一份包含源码定位、API Server 指标差值与实时堆采样的一手调查报告[[24]](https://github.com/crossplane-contrib/provider-kubernetes/issues/541)。

在注册了 1,572 个 CRD、运行 300 个 `watch: true` 的 `Object` 资源且凭据来自 `Secret` 的集群上，`provider-kubernetes` 主干分支（`controller-runtime v0.23.1`）较发布版 `v1.2.1`（`controller-runtime v0.19.0`）稳态内存升至约 2.8 倍、CPU 约 5 倍。根因并非对象泄漏，而是 `controller-runtime >= v0.20.0` 将 `RESTMapper` 初始化切至全量 Aggregated Discovery，而 `provider-kubernetes` 在每次协调 `Connect` 时都调用 `client.New(...)` 重建客户端，导致每轮 300 次协调都重复拉取并解码全部 1,572 个 CRD 的多 MB 聚合发现载荷[[24]](https://github.com/crossplane-contrib/provider-kubernetes/issues/541)。

实测指标坐实了放大倍数：`apiserver_request_total` 显示单轮 300 次协调在主干分支发出 614 + 614 次聚合发现 `GET`（对比 `v1.2.1` 仅 3 + 3 次，写操作 `APPLY` 完全一致）；单轮期间 `heap_sys` 达 2,031–2,276 MiB（`heap_inuse` 峰值 1,964 MiB），对比 `v1.2.1` 的 538–586 MiB / 445 MiB；闲置 Pod 仍停在 `heap_sys 2.15 GiB`（仅 285 MiB 存活，1.54 GiB 经 `MADV_FREE` 延迟归还操作系统）。该缺陷由 `crossplane-contrib/provider-kubernetes#543`（按凭据缓存客户端，已于 2026 年 9 月 2 日合入）[[25]](https://github.com/crossplane-contrib/provider-kubernetes/pull/543) 及后续 PR `#560`（2026 年 9 月 9 日合入）彻底修复。此事证明，大 CRD 集群上的控制器热路径不可无缓存重建 `RESTMapper`，准生产压测也需纳入 1,000+ CRD 拓扑以暴露空集群中完全隐形的退化。

### 5.3 【公开事件·审计报告】Crossplane v2 自引用 Usage 与 Foreground 级联删除双向死锁（2024–2026）

继 2024 年 9 月的 `crossplane/crossplane#5962` 后，社区于 2026 年 10 月 19 日提交跟进议题 `crossplane/crossplane#7943`（截至 2026 年 12 月仍处于 `open` 状态），复现了 Crossplane v2.4.2 中 `Usage` 与 `Foreground` 删除的双向死锁[[26]](https://github.com/crossplane/crossplane/issues/7943)。

在 v2 函数流水线中，命名空间级消费方 XR（`XConsumer`）组合出一个 `protection.crossplane.io/v1beta1` `Usage`（设 `replayDeletion: true`），以 `by: XConsumer` 保护底层 `of: XProducer`。

![Foreground 级联删除与自引用 Usage 形成无法自解的双向死锁](assets/03-kubernetes-operators-crossplane/fig-09.svg)

采用默认 `Background` 删除时流程正常收敛；一旦客户端使用 `Foreground`（如 `kubectl delete --cascade=foreground` 或 `helm uninstall --cascade foreground`），死锁立即形成[[26]](https://github.com/crossplane/crossplane/issues/7943)：Kubernetes GC 为 `XConsumer` 写入 `foregroundDeletion` Finalizer，等待带 `blockOwnerDeletion: true` 的子 `Usage` 消失；而 `Usage` 控制器在 `meta.WasDeleted` 分支中只等待 `by` 资源返回 `NotFound`、未检查其 `deletionTimestamp`，于是持着 `usage.apiextensions.crossplane.io` Finalizer 每 30 s 输出一次 `Waiting for the using resource ... to be deleted.`。复现等待约 1 小时 40 分钟（100 分钟）仍无进展，且下游 `XProducer` 的 `replayDeletion` 永不触发。官方合入修复前，凡组合自引用 `Usage` 的 XR 需统一采用 `Background` 删除策略；若已锁死，按第 4.3 节受控摘除 `Usage` Finalizer 后再以 `Background` 重删受保护资源。

### 5.4 【示意】单账号 2,000 资源 1 分钟轮询叠加误删 Namespace 的连环雪崩推演

以下为按机制构造的示意场景，数字为算例。

设某 SaaS 平台将 2,000 个 AWS 资源（含 400 个 RDS 对象）集中迁入单管理集群与单生产 AWS Account，全量安装多云 Provider 激活 1,000 个 CRD（仅 CRD 内存占 3,000.0 MiB，`kube-apiserver` 总内存 3,450.0 MiB），且沿用 1 分钟轮询默认配置。上线次日早高峰，业务基线 4.0 req/s 叠加 400 个 RDS 轮询产生的 13.33 req/s，账号总请求达 17.33 req/s（占 12 req/s 配额 144.4%）；仅 56.25 s 即打空 300 突发桶，全账号抛出 `ThrottlingException`，连线上数据库主从切换探活脚本一并超时。值班人员见报错密集，试图清理测试环境却误对含 80 个资源的 `prod-payments` 执行 `kubectl delete ns prod-payments`：默认 `Delete` 下 12 个核心存储与 68 个其余资源全部触发物理删除（留存 0.0%）；即便提前配了分层 `Orphan`，若此时 Provider 因 3.37 GiB 内存压力重启失联，80 条 Finalizer 无人摘除也会把命名空间锁死在 `Terminating`。

切回本文防线基线后，雪崩逐层消解：MRAP 将 1,200 个 MRD 裁剪至 45 个活跃 CRD（内存压至 135.0 MiB）；`--poll=30m` 叠加多账号拆分把单账号 RDS 占用压至 37.0%（安全上限 3,960 个）；CEL VAP 直接拒绝受保护 Namespace 删除；`managementPolicies` 省略 `Delete`、IAM 禁删与云端 `DeletionProtection` 守住最终数据底线。

---

## 第 6 章 · Runbook：声明式云资源控制器健康审计、限流止血与防删处置

值班排障或月度体检按以下 12 项逐条执行，算例复算统一运行 `python3 calc/03.py`。

- [ ] **盘点活跃 CRD 数量与 API Server 内存占比**：执行 `kubectl get crd --no-headers | wc -l` 与 PromQL `process_resident_memory_bytes{job="apiserver"} / 1024 / 1024`。阈值：活跃 CRD >300 列入裁剪名单，>600（约 1,800 MiB）或占控制面内存上限 >70% 时立即拆分 Provider 或启用 Crossplane v2 MRAP。
- [ ] **审计 Crossplane v2 默认全量 MRAP 与白名单激活**：执行 `kubectl get managedresourceactivationpolicies,managedresourcedefinitions -o wide` 检查是否残留全量 `default` MRAP。处置：新建集群统一以 `--set provider.defaultActivations={}` 部署并声明最小白名单 MRAP，存量集群清退零实例 Provider 子包。
- [ ] **排查每轮全量聚合发现回归与客户端缓存**：查询 API Server 侧 `sum by (component) (rate(apiserver_request_total{resource="",subresource="",verb="GET",group=""}[5m]))` 观测整体聚合发现速率，并结合 Provider Pod 暴露的 `rest_client_requests_total`（或审计日志 `userAgent`）与 `go_memstats_heap_sys_bytes` 定位具体 Provider。阈值：单 Provider 发现请求持续 >1 req/s 或空闲 `heap_sys` 超存活堆 1 GiB 时，核验 Provider 版本已包含 `provider-kubernetes#543`/`#560` 类客户端缓存修复。
- [ ] **定量复算托管资源轮询 QPS 与账号配额余量**：统计 `kubectl get managed -A --no-headers | wc -l` 及各服务对象数，代入 `python3 calc/03.py` 复算账号占比。阈值：任一云账号单服务「控制器 + 业务基线 QPS」超过稳态限额 70%（AWS RDS >8.4 req/s），立即调大轮询周期或拆分云账号。
- [ ] **核验全量 Provider 轮询周期与并发限速基线**：检查 Crossplane `DeploymentRuntimeConfig`（`--poll`、`--max-reconcile-rate`）、ACK Helm（`reconcile.defaultResyncPeriod`）及 Config Connector 注解（`cnrm.cloud.google.com/reconcile-interval-in-seconds`）。阈值：单账号超过 100 个同类有状态资源时不使用 `1m` 全局轮询，静态基座设为 `30m–10h`，并发限速 `10–20` 防重启惊群。
- [ ] **清理触发高频退避重试的僵尸报错资源**：执行 `kubectl get managed -A -o json | jq -r '.items[] | select(any(.status.conditions[]?; .type=="Synced" and .status=="False")) | [.metadata.namespace // "cluster", .kind, .metadata.name] | @tsv'`（ACK 查 `ACK.Terminal=True`）。阈值：持续报错超 1 小时的对象及时修复，暂无法修复的先设 `managementPolicies: []` 暂停协调止血。
- [ ] **监控 etcd 写速率排查 `status` 字段抖动**：查 PromQL `rate(etcd_mvcc_put_total[5m])` 与 `sum by (resource) (rate(apiserver_request_total{verb=~"PUT|PATCH|APPLY",subresource="status"}[5m]))`。阈值：无发布窗口内云资源 `status` Patch 持续 >2 writes/s 或 etcd 1 小时增长 >200 MiB 时，抓 Diff 定位非幂等时间戳或控制器字段争夺。
- [ ] **核查 APF 流控隔离配置**：执行 `kubectl get flowschemas,prioritylevelconfigurations` 确认已为云资源 Provider ServiceAccount 配置独立低优先级流控（并发席位占集群总席位 10%–15%），演练 Provider 重启确认不影响节点心跳。
- [ ] **全量审计核心有状态资源物理留存覆盖率**：批量校验 RDS/S3/KMS/VPC/Cloud SQL 资源：Crossplane v2 `.spec.managementPolicies` 省略 `"Delete"`（v1 `deletionPolicy == "Orphan"`）、ACK 具备 `services.k8s.aws/deletion-policy: retain`、Config Connector 具备 `cnrm.cloud.google.com/deletion-policy: abandon`。阈值：核心层覆盖率低于 100% 定为 P1，24 小时内补齐。
- [ ] **验证 CEL 准入拦截、IAM 禁删与云端删除保护**：执行 `kubectl get validatingadmissionpolicies,validatingadmissionpolicybindings` 确认保护标签删除拦截处于 `Fail` 模式；抽查 Provider IAM 显式拒绝 `rds:Delete*`/`ec2:DeleteVpc`，核对生产库开启 `DeletionProtection` 且存在独立异域备份。
- [ ] **云 API 突发 `ThrottlingException` / `403 rateLimitExceeded` 应急止血**：确认限流波及业务后 2 分钟内执行降载——将对应 Provider Deployment 临时缩容至 `0`（`kubectl -n crossplane-system scale deploy <provider> --replicas=0`）或调至 `--poll=1h --max-reconcile-rate=2`（云端数据面不受影响），待令牌桶恢复后再按分桶/拉长周期方案逐步拉起。
- [ ] **Namespace 或 XR 卡死 `Terminating`（含 `Usage` 死锁）无损解卡**：用 `kubectl get <kind> <name> -o jsonpath='{.metadata.finalizers}'` 与 `kubectl describe usage` 定位阻塞点；严格按三步处置——先移除在线 `Connection Secret` 的 `ownerReferences` 护住生产凭据，再确认云端留存策略已生效，最后精准 Patch 摘除僵死 `Usage`/MR 的 Finalizer；后续退服受保护对象统一改用 `Background` 传播策略并复核云端无残留计费孤儿。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇漂移对账与手工急救治理：[PLT-02｜声明式底座｜基础设施漂移、手动急救与状态对账：Drift 检测、盲目回写灾难与导入治理](./02-config-drift-reconciliation.md)
- 静态 IaC 状态切分与四道误删防线：[PLT-01｜声明式底座｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md)
- 大规模 GitOps 协调同步瓶颈治理：[PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
- 多集群舰队架构与单集群规模拐点：[PLT-09｜多集群平台｜多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理](./09-multi-cluster-fleet-architecture.md)
- 云厂商配额、API 限流与多账号隔离：[PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md)

兄弟书目交叉对照：

- Kubernetes 控制面过载、Informer Relist 与 APF 流控：[CTL-11｜伸缩与编排｜Kubernetes 控制面过载：Informer 重新 List 风暴、API 优先级与公平性、工作队列限速](https://zyaochen.github.io/sre-control/11-k8s-control-plane-overload/)
- 协调循环的自动化爆炸半径数学与速率护栏：[CTL-12｜伸缩与编排｜协调循环与自动化爆炸半径：选主、reconcile 风暴、级联驱逐与速率护栏](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/)
- etcd BoltDB 配额锁死、压缩与 Watch 内存风暴：[DATA-08｜共识与协调｜元数据控制面高可用：etcd BoltDB 配额锁死、碎片压缩、Watch 内存风暴与 ZooKeeper 会话闪断](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)
- CEL 原生准入护栏与防 Webhook 集群自锁：[SEC-15｜云原生与供应链｜准入控制护栏与防死锁设计：CEL 原生准入、Kyverno/Gatekeeper failurePolicy 抉择与集群自锁复盘](https://zyaochen.github.io/sre-security/15-admission-webhook-resilience/)
- Kubernetes 控制循环与一切即代码方法论：[SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](https://zyaochen.github.io/sre-runbook/18-kubernetes-sre/) 与 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](https://zyaochen.github.io/sre-runbook/20-everything-as-code/)

---

## 参考文献

[1] Crossplane. Managed Resources and Management Policies (2026) [https://docs.crossplane.io/latest/managed-resources/managed-resources/](https://docs.crossplane.io/latest/managed-resources/managed-resources/)

[2] Crossplane. v1.20 Managed Resources and deletionPolicy (2025) [https://docs.crossplane.io/v1.20/concepts/managed-resources/](https://docs.crossplane.io/v1.20/concepts/managed-resources/)

[3] Crossplane. Managed Resource Definitions (MRDs) (2026) [https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/](https://docs.crossplane.io/latest/managed-resources/managed-resource-definitions/)

[4] Crossplane. Managed Resource Activation Policies (MRAPs) (2026) [https://docs.crossplane.io/latest/managed-resources/managed-resource-activation-policies/](https://docs.crossplane.io/latest/managed-resources/managed-resource-activation-policies/)

[5] Crossplane. Providers and DeploymentRuntimeConfigs (2026) [https://docs.crossplane.io/latest/packages/providers/](https://docs.crossplane.io/latest/packages/providers/)

[6] Crossplane. Compositions and Function Pipelines (2026) [https://docs.crossplane.io/latest/composition/compositions/](https://docs.crossplane.io/latest/composition/compositions/)

[7] Crossplane. Usages for Deletion Protection and Ordering (2026) [https://docs.crossplane.io/latest/managed-resources/usages/](https://docs.crossplane.io/latest/managed-resources/usages/)

[8] Crossplane. Release v2.0.0 (2025) [https://github.com/crossplane/crossplane/releases/tag/v2.0.0](https://github.com/crossplane/crossplane/releases/tag/v2.0.0)

[9] Amazon Web Services. ACK Documentation: Deletion Policy (2026) [https://aws-controllers-k8s.github.io/docs/guides/deletion-policy/](https://aws-controllers-k8s.github.io/docs/guides/deletion-policy/)

[10] Amazon Web Services. ACK Documentation: Drift Recovery (2025) [https://aws-controllers-k8s.github.io/community/docs/user-docs/drift-recovery/](https://aws-controllers-k8s.github.io/community/docs/user-docs/drift-recovery/)

[11] Amazon Web Services. ACK Documentation: Cross-Account Resource Management (2026) [https://aws-controllers-k8s.github.io/docs/guides/cross-account/](https://aws-controllers-k8s.github.io/docs/guides/cross-account/)

[12] Google Cloud. Config Connector: Managing and Deleting Resources (2026) [https://docs.cloud.google.com/config-connector/docs/how-to/managing-deleting-resources](https://docs.cloud.google.com/config-connector/docs/how-to/managing-deleting-resources)

[13] Google Cloud. Config Connector: Reconciliation Strategy (2026) [https://docs.cloud.google.com/config-connector/docs/concepts/reconciliation](https://docs.cloud.google.com/config-connector/docs/concepts/reconciliation)

[14] Kubernetes. Custom Resources (2026) [https://kubernetes.io/docs/concepts/extend-kubernetes/api-extension/custom-resources/](https://kubernetes.io/docs/concepts/extend-kubernetes/api-extension/custom-resources/)

[15] Kubernetes. Extend the Kubernetes API with CustomResourceDefinitions (2026) [https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/)

[16] Kubernetes. Garbage Collection (2026) [https://kubernetes.io/docs/concepts/architecture/garbage-collection/](https://kubernetes.io/docs/concepts/architecture/garbage-collection/)

[17] Kubernetes. API Priority and Fairness (2026) [https://kubernetes.io/docs/concepts/cluster-administration/flow-control/](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)

[18] Kubernetes SIG API Machinery. KEP-3352: Aggregated Discovery (2023) [https://github.com/kubernetes/enhancements/tree/master/keps/sig-api-machinery/3352-aggregated-discovery](https://github.com/kubernetes/enhancements/tree/master/keps/sig-api-machinery/3352-aggregated-discovery)

[19] Amazon Web Services. Request Throttling for the Amazon RDS API (2026) [https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-api-throttling.html)

[20] Amazon Web Services. Request Throttling for the Amazon EC2 API (2026) [https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)

[21] Google Cloud. Compute Engine API Rate Limits (2026) [https://docs.cloud.google.com/compute/api-quota](https://docs.cloud.google.com/compute/api-quota)

[22] Kubernetes & Crossplane Community (ulucinar). Issue #105932: High CPU Utilization in kube-apiserver with CRDs (2021) [https://github.com/kubernetes/kubernetes/issues/105932](https://github.com/kubernetes/kubernetes/issues/105932)

[23] Kubernetes Community (DangerOnTheRanger). PR kube-openapi#251: Lazy marshaling for OpenAPI v2 spec (2021) [https://github.com/kubernetes/kube-openapi/pull/251](https://github.com/kubernetes/kube-openapi/pull/251)

[24] Crossplane Community (jonasz-lasut). Issue provider-kubernetes#541: Full aggregated discovery runs on every reconcile (2026) [https://github.com/crossplane-contrib/provider-kubernetes/issues/541](https://github.com/crossplane-contrib/provider-kubernetes/issues/541)

[25] Crossplane Community (jonasz-lasut). PR provider-kubernetes#543: Fix per reconcile discovery (2026) [https://github.com/crossplane-contrib/provider-kubernetes/pull/543](https://github.com/crossplane-contrib/provider-kubernetes/pull/543)

[26] Crossplane Community. Issue crossplane#7943: Foreground deletion deadlock with self-referencing Usage (2026) [https://github.com/crossplane/crossplane/issues/7943](https://github.com/crossplane/crossplane/issues/7943)

[27] Crossplane. Crossplane Pods and Reconcile Loop Arguments (2026) [https://docs.crossplane.io/latest/guides/pods/](https://docs.crossplane.io/latest/guides/pods/)

---

上一篇：[PLT-02｜声明式底座｜基础设施漂移、手动急救与状态对账：Drift 检测、盲目回写灾难与导入治理](./02-config-drift-reconciliation.md) · [目录](./README.md) · 下一篇：[PLT-04｜声明式底座｜不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡](./04-immutable-infra-image-factory.md)
