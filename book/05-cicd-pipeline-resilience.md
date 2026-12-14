# PLT-05｜交付与自依赖｜CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上

> **一句话**：把 CI Runner、身份认证、制品库或 CD 控制器与生产业务放进同一集群、云账号或网络故障域，会让修复路径在事故期同步瘫痪；破局方案是将交付控制面迁入物理正交的独立账号与管理区域，用本地代理缓存切断公网包源单点，并让紧急止损直接指向已验证的不可变 `@sha256:` 制品，把回滚执行时间从 25 分钟压至 2 分钟。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何 6 个交付组件各自标称 99.9% 可用性，串联起来却让团队每年有 52.43 小时无法发版，且一旦其中 2 个组件与生产共故障域，共享基础设施事故期无法发版的条件概率高达 99.00%–100.00%？
> - 为何线上突发故障后，工程师 5 分钟写好回滚 PR，却卡在 SSO 不可登录、CI 工作流排队挂起或 Docker Hub 返回 429，把单次止损拖成 75 分钟的错误预算事故？
> - 为何面对 99.95% 年度可用性 SLO（全年 262.80 分钟错误预算），「改代码重跑 CI 构建+测试+发布」（25 分钟）单次吞掉 9.51% 预算，而「直接回滚已存不可变制品」（2 分钟）仅消耗 0.76%，纯执行快 12.5 倍？
> - 为何部署了 95% 单包命中率的本地镜像缓存，在公网包源断网期间，一个含 20 个传递依赖的构建仍有 64.15% 的概率直接失败？
>
> 使用方式：第 1 章拆解七跳硬依赖图与串联衰减、自依赖条件失效率模型；第 2 章落地独立账号、正交区域与静态稳定交付架构；第 3 章量化重编发布与不可变回滚的错误预算差距及防回写边界；第 4 章用限流与存活率算术设计容器与语言包代理缓存；第 5 章对照三起一手公开事故与一组机制推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **串联衰减叠加共故障域会把发布系统变成事故放大器**：6 个各自 99.90% 可用性的交付控制面组件独立串联，联合可用性降至 99.40%（年不可发版 52.43 h）；一旦其中 2 个组件与生产共故障域，在共因耦合度 $`c = 0.90`$ 的共享基础设施故障中，发版被阻断的条件概率高达 99.00%（$`c = 1.00`$ 时为 100.00%）。即便共享域事故只占总生产事故的 30%，综合发版阻塞率仍达 30.12%，比完全隔离基线（0.60%）高 50.3 倍（见 `calc/05.py`）。
- **交付控制面按静态稳定性原则实现账号与区域双正交**：AWS 将依赖受损时无需动态变更即可持续服务的能力定义为静态稳定性，并把控制面与数据面解耦[[4]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；独立云账号提供默认拒绝的 IAM 与 API 配额边界[[7]](https://docs.aws.amazon.com/whitepapers/latest/organizing-your-aws-environment/organizing-your-aws-environment.html)。把 Git 热备、独立应急身份、短生命周期隔离 CI Runner（如 ARC 或独立 GitLab Runner）与制品主库迁入独立交付账号和正交管理区域，并由各生产区本地分片 CD（如高可用 Argo CD）消费同区只读镜像副本，可将故障同船风险清零[[15]](https://docs.github.com/en/actions/concepts/runners/actions-runner-controller)[[16]](https://docs.gitlab.com/runner/)[[24]](https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/)。
- **紧急止损绕开代码编译与外网拉取单次省下 8.75% 年度预算**：99.95% SLO 对应 262.80 min/yr 错误预算；改代码重跑 CI 发布（执行 25.0 min，含 5.0 min 发现耗时后 MTTR 30.0 min）单次消耗 9.51% 纯执行预算与 11.42% 总预算；直接回滚已验证的不可变 OCI `@sha256:` 制品（执行 2.0 min，MTTR 7.0 min）仅耗 0.76% 纯执行预算与 2.66% 总预算，纯执行快 12.5 倍。年均 6 次事故累计净省 138.0 min（52.51% 年度预算）[[3]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)[[21]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)[[22]](https://github.com/opencontainers/image-spec/blob/main/descriptor.md)。
- **本地代理缓存消除公网限流，但无法替代预存不可变制品**：Docker Hub 未认证拉取限每 6 小时每 IPv4 地址 100 次（Personal 为 200 次）[[25]](https://docs.docker.com/docker-hub/usage/pulls/)；单一 NAT 出口 6 小时跑 120 作业（共 240 次拉取）时，直连公网阻塞 58.33% 作业，95% 命中代理缓存仅发 12 次上游请求并留出 88.0% 余量[[17]](https://goharbor.io/docs/latest/administration/configure-proxy-cache/)[[18]](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)。但上游完全断网时，含 20 个传递依赖的构建在 95% 单包命中率下存活率仅为 $`0.95^{20} = 35.85\%`$，唯有锁文件预热至 99.9%（存活 98.02%）服务日常构建、紧急回滚保持零构建，才能守住恢复底线[[19]](https://docs.aws.amazon.com/codeartifact/latest/ug/repos-upstream.html)[[20]](https://cloud.google.com/artifact-registry/docs/repositories/remote-repo)。
- **公开事故反复印证控制面自依赖会在最黑暗时刻封死入口**：2021 年 AWS 美东事故因内部部署系统与监控同网拥塞耗时逾 7 小时[[10]](https://aws.amazon.com/message/12721/)；2021 年 Meta 骨干网中断使主用、带外与内部工具同步失灵[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)；2026 年 11 月 GitHub Actions 区域数据库故障留下约 340 万条卡在 pending 且无法取消的工作流并阻塞 PR 合入[[13]](https://github.blog/news-insights/company-news/github-availability-report-november-2026/)。

本篇落在全书「交付与自依赖」维度的开篇位置。前四篇完成了基础设施的状态切分、漂移对账、声明式云控制器与不可变基础镜像工厂；从本篇起，视角转向承载线上日常变更与紧急止损的交付流水线本身。若交付控制面、依赖缓存与回滚通道未先与生产故障域完成物理切割，后续的大规模镜像分发（`PLT-06`）、多集群 GitOps 协调（`PLT-07`）与 Break-Glass 离线逃生（`PLT-08`）都会在区域级故障中同步失灵。

![打破交付自依赖需隔离控制面、固化制品并缓存外源](assets/05-cicd-pipeline-resilience/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何 6 个 99.9% 组件串联只有 99.40%，混部会让事故期发版卡死？ | 七跳硬依赖图、串联衰减、条件阻塞率模型 | `calc/05.py`、依赖审计 |
| 第 2 章 | 如何把交付控制面与生产物理切开而不落入「纸面兜底」？ | 静态稳定性、独立交付账号、跨区副本、隔离 Runner | AWS Organizations、ARC、Argo CD HA |
| 第 3 章 | 紧急止损为何不能重跑 CI？不可变回滚怎样 2 分钟落地？ | 错误预算算术、OCI `@sha256:`、封闭构建、前后向兼容 | `kubectl rollout undo`、Bazel |
| 第 4 章 | 怎样消除 Docker Hub 限流与公网包源断网导致的构建雪崩？ | `HEAD` 免配额代理、多格式上游缓存、$`h^{20}`$ 悬崖 | Harbor、ECR PTC、CodeArtifact、Artifact Registry |
| 第 5 章 | 真实云厂商与大厂的发布自依赖怎样把事故拉长至数小时？ | 内部网络同船拥塞、DNS/BGP 锁死入口、托管 CI 阻塞 PR | 正交控制面、离线旁路、Storm 演练 |
| 第 6 章 | 值班排障与季度演练怎样逐项审计交付链路的隐蔽自依赖？ | 12 项量化检查阈值、断网构建与 2 分钟回滚演练 | `kubectl`、`aws`、`argocd`、`calc/05.py` |

---

## 第 1 章 · 交付链路的硬依赖图与控制面自依赖算术

大型生产事故里最棘手的场面往往并非找不到根因，而是值班工程师 5 分钟就定位了缺陷提交并写好回滚补丁，却发现 Git 托管页打不开、企业 SSO 返回 503、CI Runner 所在的生产集群正经历控制面过载，或构建容器因连不上公网镜像库而卡在拉取阶段。根源在于团队常把 CI/CD 当作普通研发工具搭建，未将其视为一套独立于生产数据面的高可用分布式系统做故障树建模。

### 1.1 七跳硬依赖图：一次常规代码发布踩中了多少个单点

当团队将「改代码 → 提 PR → 跑 CI → 发版」当作唯一止损通道时，一次紧急修复抵达目标集群前，需串联经过 6 个交付控制面环节（含目标集群控制面共 7 跳）：

1. **Git 代码平台**：承载源码拉取、分支保护、PR 合入与 Webhook 触发。若依赖单区数据库或与生产共享集群，写入阻塞会直接拦住回滚 PR。
2. **身份认证与权限签发（SSO / OIDC / IAM）**：工程师登录控制台依赖企业 SSO/IdP，CI Runner 访问制品库与目标集群依赖 OIDC 换取短期云 IAM 凭证（如 AWS STS）。认证层若与故障区域网络耦合，人工与自动化入口会同步锁死[[10]](https://aws.amazon.com/message/12721/)。
3. **CI Runner 构建执行器**：执行代码拉取、编译、单测与镜像打包。外部托管 Runner 依赖厂商单区调度器[[12]](https://github.blog/news-insights/company-news/github-availability-report-august-2026/)；自建 Runner 常被直接混部在生产 Kubernetes 集群或共享 VPC。
4. **公网外部依赖源（npm / PyPI / Maven / Docker Hub）**：非封闭构建每次都会向公网拉取数十个传递依赖与基础镜像层，暴露在源站中断、撤包与共享 NAT 出口限流之下[[14]](https://docs.npmjs.com/policies/unpublish)[[25]](https://docs.docker.com/docker-hub/usage/pulls/)。
5. **制品与镜像库（OCI Registry）**：接收新镜像清单与二进制层，并向生产节点提供拉取。单区部署或挂在故障对象存储上会导致新旧版本一并无法下发。
6. **CD 编排控制器**：读取目标声明并驱动滚动更新或金丝雀切流（渐进交付控制器内部的序贯检验与自动回滚数学见兄弟书 [CTL-14](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/)）。若控制器单实例运行或与目标同集群，业务过载会先打垮控制器。
7. **目标生产集群控制面**：接收变更并调度 Pod。当目标集群整区失联时，前 6 跳完好也无法在故障区内写入，需由静态稳定性与跨区切流接管。

前 6 个控制面组件构成严格的逻辑「与」串联结构，任一环节失灵即阻断基于重新构建的止损路径。

![单次发版串联 6 个控制面组件将联合可用性拉低至 99.40%](assets/05-cicd-pipeline-resilience/fig-02.svg)

### 1.2 串联交付链路的可用性衰减：为何 6 个 99.9% 组件只剩 99.40%

在最乐观的组件统计独立假设下，$`n`$ 个串联组件各自可用性为 $`A_i`$ 时，整条链路的联合可用性为连乘积：

$$A_{\text{chain}} = \prod_{i=1}^{n} A_i = A_i^{n}$$

按全年 365 天（$`8{,}760\text{ h} = 525{,}600\text{ min}`$）折算，年不可发版时长为 $`D_{\text{yr}} = (1 - A_{\text{chain}}) \times 8{,}760\text{ h}`$。代入常见 6 组件串联、单组件 99.90% 可用性（单组件年停机 8.76 h），运行 `python3 calc/05.py` 得：

$$A_{\text{chain}} = 0.999^{6} = 0.99401498 \approx 99.40\%$$

年不可用概率升至 0.5985%（约 0.60%），折合全年 52.43 小时（3,145.7 分钟）无法发版——平均每周约 1 小时发布黑洞。计入目标集群控制面作为第 7 跳后，联合可用性进一步跌至 99.30%（61.14 h/yr）。

下表汇总 `calc/05.py` 对不同跳数 $`n`$ 与单跳可用性档位的对照结果：

| 串联跳数 $`n`$ | 典型交付或止损形态 | 单跳 99.50%（年停发） | 单跳 99.90%（年停发） | 单跳 99.95%（年停发） | 单跳 99.99%（年停发） |
|---:|---|---:|---:|---:|---:|
| 2 | 不可变回滚（同区镜像副本 + 独立 CD） | 99.00%（87.38 h） | 99.80%（17.51 h） | 99.90%（8.76 h） | 99.98%（1.75 h） |
| 3 | 含独立身份校验的预存制品回滚 | 98.51%（130.74 h） | 99.70%（26.25 h） | 99.85%（13.13 h） | 99.97%（2.63 h） |
| 4 | 去外网缓存的纯私有网络构建发布 | 98.01%（173.89 h） | 99.60%（34.99 h） | 99.80%（17.51 h） | 99.96%（3.50 h） |
| 6 | 常规 6 组件控制面完整发版路径 | 97.04%（259.54 h） | 99.40%（52.43 h） | 99.70%（26.25 h） | 99.94%（5.25 h） |
| 7 | 含目标集群控制面的完整发版路径 | 96.55%（302.04 h） | 99.30%（61.14 h） | 99.65%（30.61 h） | 99.93%（6.13 h） |

把 6 个异构组件（含第三方 SaaS 与公网包源）全部推到 99.99% 既昂贵又不现实；反之，只要将应急回滚裁剪为 2 跳（区域只读镜像副本 + 独立 CD 控制器），单跳 99.95% 即可把应急路径联合可用性从 99.40% 提升至 99.90%（年停发 8.76 h），不可止损窗口压缩 6 倍。

### 1.3 控制面自依赖条件失效率：当 2 个组件与生产共故障域

99.40% 仅适用于交付与生产完全隔离的理想态。当发生控制面自依赖（Control-Plane Circular Dependency）——即用于修复生产的交付组件运行在受影响的生产集群、同一可用区、同一内部 DNS 或同一云账号限流池内——独立假设失效，工程上更关心生产故障期间无法发布修复的条件概率。

设 $`n = 6`$ 个串联组件单跳独立可用性 $`A = 0.999`$，其中 $`m`$ 个组件与生产业务共故障域（以下为机制算例，完整复算见 `calc/05.py`）：

1. **共享故障域基础设施事故条件下的发版阻塞概率**：每个混部组件以共因耦合概率 $`c \in [0, 1]`$ 随生产同步受损（硬同集群/断电 $`c = 1.00`$；区域拥塞或部分降级 $`c \in [0.50, 0.90]`$），其余 $`n - m`$ 个隔离组件独立存活概率为 $`A`$：

$$P(\text{Block} \mid \text{Domain Outage}) = 1 - (1 - c)^{m} \cdot A^{n - m}$$

2. **任意生产事故条件下的综合发版阻塞概率**：设全部生产 P0/P1 事故中占比 $`\gamma`$ 涉及底层共享故障域，其余 $`1 - \gamma`$ 为纯应用/配置缺陷（底层完好，仅受独立失效率 $`1 - A^{n}`$ 影响）：

$$P(\text{Block} \mid E_{\text{prod}}) = \gamma \cdot \left[1 - (1 - c)^{m} A^{n - m}\right] + (1 - \gamma) \cdot \left(1 - A^{n}\right)$$

固定 $`n = 6, A = 0.999, \gamma = 30\%`$，`calc/05.py` 输出各 $`(m, c)`$ 组合：

| 混部组件数 $`m`$ | $`c = 0.50`$（共享域 / 全部事故） | $`c = 0.80`$（共享域 / 全部事故） | $`c = 0.90`$（共享域 / 全部事故） | $`c = 1.00`$（共享域 / 全部事故） |
|---:|---:|---:|---:|---:|
| $`m = 0`$（完全隔离） | 0.60% / 0.60% | 0.60% / 0.60% | 0.60% / 0.60% | 0.60% / 0.60% |
| $`m = 1`$（1 组件同船） | 50.25% / 15.49% | 80.10% / 24.45% | 90.05% / 27.43% | 100.00% / 30.42% |
| $`m = 2`$（2 组件同船） | 75.10% / 22.95% | 96.02% / 29.22% | 99.00% / 30.12% | 100.00% / 30.42% |
| $`m = 3`$（3 组件同船） | 87.54% / 26.68% | 99.20% / 30.18% | 99.90% / 30.39% | 100.00% / 30.42% |

![2 个组件与生产共故障域可让事故期发版阻塞率达 99.00%](assets/05-cicd-pipeline-resilience/fig-03.svg)

串联结构会迅速放大共因耦合：在 $`c = 0.50`$ 的半降级场景里，混部 1 个组件阻塞率为 50.25%，混部 2 个组件（如 SSO 与 CI Runner 同驻生产区）立刻升至 75.10%；到 $`c = 0.80`$ 和 $`c = 0.90`$，2 个混部组件分别对应 96.02% 与 99.00% 的近乎必然锁死。下表进一步给出不同共享域事故占比 $`\gamma`$ 下的敏感性对比（固定 $`n = 6, m = 2, A = 0.999, c = 0.90`$）：

| 共享故障域事故占比 $`\gamma`$ | $`m = 2`$ 混部阻塞率 | $`m = 0`$ 隔离阻塞率 | 风险放大倍数 |
|---:|---:|---:|---:|
| 10.0%（业务迭代主导期） | 10.44% | 0.60% | 17.4× |
| 20.0%（常规云原生平台） | 20.28% | 0.60% | 33.9× |
| 30.0%（标准中大型生产基线） | 30.12% | 0.60% | 50.3× |
| 50.0%（高等级 P0 事故集） | 49.80% | 0.60% | 83.2× |
| 100.0%（区域/网络/集群级故障） | 99.00% | 0.60% | 165.4× |

哪怕共享基础设施故障仅占全年事故的 10.0%，2 个混部组件依然把事故期发版失败率放大 17.4 倍；在 30.0% 标准基线下放大 50.3 倍（30.12% 对比 0.60%）；在区域级或集群级 P0 事故中差距拉大到 165.4 倍。

### 1.4 隐蔽同船依赖：架构图常漏掉的四类耦合边

很多团队将 CI 与业务拆分在不同命名空间甚至不同集群，却仍隐含 $`m \ge 1`$ 的耦合边：

- **通告与控制面依赖数据面存储**：2017 年 2 月 28 日 AWS US-EAST-1 S3 中断中，09:37 至 11:37 PST 整整两小时 AWS 无法更新 Service Health Dashboard（SHD）单项服务状态，原因在于 SHD 管理控制台依赖本区 S3，事后 AWS 将 SHD 重构为跨多区域运行[[9]](https://aws.amazon.com/message/41926/)。发布工单、审批流或日志若挂在生产主库上，同样会在事故期失灵。
- **高可用多机房中的非显性单区依赖**：2023 年 11 月 2 日 Cloudflare 控制面中断复盘披露，尽管控制面部署在俄勒冈州 Hillsboro 周边三座独立数据中心，租用机房 `PDX-04` 电力全失后，部分关键系统仍因非显性依赖（non-obvious dependencies）整体不可用，当日 17:57 UTC 才在灾备机房恢复大部分控制面（全量恢复至 11 月 4 日 04:25 UTC），且切灾备时遭遇重试惊群效应[[11]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。
- **同云账号共享 API 令牌桶与 NAT 出口**：CI 节点池若与生产集群同属一个云账号与同一区域，大规模重建引发的 EC2/STS 限流（见 `PLT-01`、`PLT-15`）或共享 NAT 端口耗尽会直接阻塞构建与凭证换签。
- **企业 SSO、内部 DNS 与动态准入 Webhook 环路**：回滚动作若需经过生产网络内的企业 IdP，或目标集群 Admission Webhook 指向故障中的业务服务，`kubectl apply` 会在入站校验期超时被拒（详见 `PLT-08` 与 [SEC-16](https://zyaochen.github.io/sre-security/16-supply-chain-slsa-sigstore/)）。

---

## 第 2 章 · 控制面与数据面物理正交：独立账号、独立区域与静态稳定性

破除自依赖的工程目标是把第 1 章公式里的共享域混部数 $`m`$ 清零（$`m = 0`$），同时让数据面在交付控制面失联时维持稳定服务。这需要在静态稳定性、多账号区域拓扑、执行器/身份解耦与演练机制四个层面同时落实。

### 2.1 静态稳定性与控制面/数据面分离

AWS Builders' Library《Static stability using Availability Zones》将静态稳定性（Static Stability）定义为：即使依赖（如可用区或控制面）受损，系统无需执行动态变更或新建资源，仍能以受损前状态持续正常运转；新配置变更会暂停，但既有流量不受干扰[[4]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。AWS 强调控制面负责创建、修改与删除资源，部件繁多且失效率更高；数据面承载高出数个量级的实时流量，需与控制面彻底解耦[[4]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。

落到交付工程，构成三条双向正交约束：

1. **控制面失灵不伤数据面**：Git、CI、镜像主库或 Argo CD 全挂时，线上 Pod 照常服务、本地已拉镜像的节点照常拉起容器，既有流量与路由不因连不上 CD 而被清空。
2. **数据面失灵不伤控制面**：生产集群 API 过载、生产 VPC 路由错误、单 AZ 断电或生产账号触发云 API 限流时，交付控制面毫发无损，可随时向健康区发版或向受损区发起回滚。
3. **跨区单向无环数据流**：交付控制面向生产区域推送不可变制品或由生产区只读拉取，绝不反向依赖生产集群提供的 DNS、内部网关、日志检索或企业 SSO。

### 2.2 独立账号、正交管理区域与分片 CD 拓扑

AWS 多账号白皮书《Organizing Your AWS Environment Using Multiple Accounts》指出，资源被封装在 AWS Account 中，账号是天然的身份与访问管理（IAM）隔离边界；默认情况下跨账号零访问，一切跨账号交互需显式授权[[7]](https://docs.aws.amazon.com/whitepapers/latest/organizing-your-aws-environment/organizing-your-aws-environment.html)。同时，云 API 速率令牌桶与服务配额大多按「账号 × 区域」独立计算，将交付平台放入独立交付账号（Deployments OU）可天然隔绝生产区的配额挤兑。

![交付控制面迁入独立账号与正交区域可彻底切断故障同船](assets/05-cicd-pipeline-resilience/fig-04.svg)

图 4 展示了四段式正交交付拓扑：

- **独立交付账号与正交管理区域（Deployments Account / `Region-Ctl`）**：托管受保护的内部 Git 只读热备镜像（与外部 SaaS Git 定时单向同步）、独立应急身份、隔离 CI Runner 集群与不可变制品主库。管理区域避开核心生产主区（例如生产主区在 `us-east-1` 时，管理主区选在 `us-west-2`）。
- **中心主库向各生产区异步复制只读副本**：CI 产出的不可变 OCI 镜像推送至中心主库后，经跨区复制（ECR Cross-Region Replication 或 Harbor Replication）落盘至每个生产区域的只读镜像副本。生产节点拉取与回滚只访问同区副本，不跨区回源主库也不触碰公网。
- **按区域独立部署的高可用分片 CD 控制器**：Argo CD 高可用文档说明，Argo CD 高度无状态，所有核心数据以 Kubernetes 对象存入 etcd，Redis 仅作可随时重建的临时缓存；规模扩张时可通过增加 `argocd-application-controller` StatefulSet 副本并设置 `ARGOCD_CONTROLLER_REPLICAS` 启用集群分片[[24]](https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/)。进一步按生产区域各自部署独立 CD 实例，使单区故障不牵连其他区域的发布与切流（大规模 GitOps 治理详见 `PLT-07`）。

跨账号部署角色采用最小权限短期凭证，生产账号 Trust Policy 显式限定组织 ID 与加密传输，避免单点失陷横向扩散：

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowIsolatedDeploymentAccountAssumeRole",
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::222233334444:role/ci-cd-deployer-prod-r1"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "aws:PrincipalOrgID": "o-exampleorgid"
        },
        "Bool": {
          "aws:SecureTransport": "true"
        }
      }
    }
  ]
}
```

### 2.3 短生命周期隔离 Runner 与脱离生产 SSO 的应急身份

CI Runner 与身份入口是最常悄然回流到生产故障域的两类组件（$`m = 2`$）：

- **独立集群运行短生命周期 Runner**：GitHub 官方文档说明，Actions Runner Controller（ARC）作为 Kubernetes Operator 编排与自动扩缩自托管 Runner，依托短生命周期（ephemeral）容器快速、干净地启停，消除长驻宿主机污染与脏状态[[15]](https://docs.github.com/en/actions/concepts/runners/actions-runner-controller)；GitLab Runner 官方同样支持 Docker、`docker-autoscaler` 与 Kubernetes 执行器[[16]](https://docs.gitlab.com/runner/)。将 Runner 集群放在独立交付账号的专用 VPC 中，既防止构建突发成为生产微服务的噪声邻居（见 `PLT-11`），又避免生产集群失稳反噬构建能力。若日常使用外部托管 SaaS CI，则应急回滚路径不能强依赖外部 CI 排队或 PR 必过检查（见第 5 章 5.3 节复盘）[[12]](https://github.blog/news-insights/company-news/github-availability-report-august-2026/)[[13]](https://github.blog/news-insights/company-news/github-availability-report-november-2026/)。
- **预置脱离企业 SSO 的独立应急身份**：2021 年 AWS US-EAST-1 事故期间，STS 经 OIDC 为第三方 IdP 签发凭证的高延迟直接造成联合登录与控制台失灵[[10]](https://aws.amazon.com/message/12721/)。交付控制面需为值班 SRE 预留存于独立硬件密钥/保险库中的受审计应急身份，在常规 SSO 故障时直连独立 CD 控制器或目标集群执行回滚（Break-Glass 细则见 `PLT-08`，最小权限收敛见 [SEC-08](https://zyaochen.github.io/sre-security/08-iam-rbac-policy/)）。

### 2.4 避免「纸面兜底」：把灾备交付路径变成日常在用路径

AWS Builders' Library《Avoiding fallback in distributed systems》警示：平时从不执行的 fallback 兜底路径往往隐藏更高风险——权限过期、配置漂移与未经峰值验证的容量，会在主路径失效切流瞬间触发连环报错或被重试流量打垮[[6]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。Cloudflare 2023 年切换灾备控制面时的重试惊群效应正是现实案例[[11]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。

防「纸面兜底」靠两条机制：其一，两套可用区域 Runner 池与只读镜像副本平时按比例（如 50%/50% 或 80%/20%）双活分担常规发布，让证书、网络策略与权限每天自然保鲜；其二，每季度执行一次屏蔽主 Git 与 CI 出口的实操演练，验证值班人员能否仅靠应急身份、同区只读副本与 CD 控制器在 2 分钟内回滚。

---

## 第 3 章 · 不可变制品与秒级回滚：用 2 分钟止损取代 25 分钟重编

控制面物理隔离后，决定事故 MTTR 的第二道分水岭是「止损是否需要重跑构建」。把回滚等同于 `git revert` 提 PR、等 CI 重走编译、单测、镜像构建与推送，既把止损时间拉长一个量级，又把最脆弱的 4 个构建环节重新拉回救火关键路径。

### 3.1 25 分钟重编 vs 2 分钟不可变回滚：99.95% 年度错误预算算术

全年 365 天共计 525,600 分钟，三档常见年度可用性 SLO 的错误预算为：99.90% 对应 525.60 min/yr，99.95% 对应 262.80 min/yr，99.99% 对应 52.56 min/yr。以下固定告警发现与定界耗时 $`T_{\text{detect}} = 5.0\text{ min}`$、年均 6 起发布诱发事故，用 `calc/05.py` 对比三条止损路径：

1. **不可变制品直接回滚**：直接切换至上一已验证 `@sha256:` 镜像或存量历史 ReplicaSet，纯执行 2.0 min，端到端 MTTR 7.0 min。
2. **改代码重跑 CI 构建+测试+发布**：走完代码回退、PR 合入、依赖拉取、编译测试与发布，纯执行 25.0 min，端到端 MTTR 30.0 min。
3. **自依赖卡死场景**：混部 CI/SSO 或外源受阻先等 45.0 min 恢复或绕行，再跑 25.0 min 重编发布，端到端 MTTR 达 75.0 min。

针对 99.95% SLO（全年预算 262.80 min），`calc/05.py` 给出精确对账表：

| 应急止损路径 | 纯执行耗时 | 纯执行预算占比 | 端到端 MTTR（含 5 min 发现） | 单次 MTTR 预算占比 | 全年容忍上限 | 年均 6 次纯执行累计 | 年均 6 次 MTTR 累计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 不可变制品直接回滚 | 2.0 min | 0.76% | 7.0 min | 2.66% | 37.54 次 | 12.0 min（4.57%） | 42.0 min（15.98%） |
| 改代码重跑 CI 构建+测试+发布 | 25.0 min | 9.51% | 30.0 min | 11.42% | 8.76 次 | 150.0 min（57.08%） | 180.0 min（68.49%） |
| 自依赖卡死（等 CI 45 min + 重编） | 25.0 min | 9.51% | 75.0 min | 28.54% | 3.50 次 | 150.0 min（57.08%） | 450.0 min（171.23%） |

![不可变制品 2 分钟回滚单次省下 8.75% 年度错误预算](assets/05-cicd-pipeline-resilience/fig-05.svg)

三项核心差值直接决定年度 SLO 成败：

- **单次纯执行省 23.0 分钟（提速 12.5 倍）**：纯执行预算占比从 9.51% 降至 0.76%，单次省下 8.75 个百分点年度预算；计入 5.0 min 发现耗时后，MTTR 提速 4.29 倍（30.0 min 降至 7.0 min），全年可容忍事故次数从 8.76 次增至 37.54 次。
- **年均 6 次发布事故的预算分水岭**：重编路径 6 次事故吃掉 180.0 min（68.49% 年度预算，其中纯构建等待 150.0 min 占 57.08%），几乎耗尽底层基础设施故障余量；不可变回滚仅耗 42.0 min（15.98%），累计净省 138.0 min（52.51% 年度预算）。
- **自依赖卡死直接击穿 SLO**：叠加 45 分钟等待后，单次消耗 28.54% 预算（全年仅容忍 3.50 次），6 次达 450.0 min（171.23%），彻底失守 99.95% 目标。

扩展至 99.90% 与 99.99% 两端 SLO 对照（输出自 `calc/05.py`）：

| SLO 档位（年错误预算） | 不可变回滚单次 MTTR 占比 | 重跑 CI 单次 MTTR 占比 | 自依赖卡死单次 MTTR 占比 | 年均 6 次净省预算占比 |
|---|---:|---:|---:|---:|
| 99.90%（525.60 min/yr） | 1.33%（容忍 75.09 次） | 5.71%（容忍 17.52 次） | 14.27%（容忍 7.01 次） | 26.26%（138.0 min） |
| 99.95%（262.80 min/yr） | 2.66%（容忍 37.54 次） | 11.42%（容忍 8.76 次） | 28.54%（容忍 3.50 次） | 52.51%（138.0 min） |
| 99.99%（52.56 min/yr） | 13.32%（容忍 7.51 次） | 57.08%（容忍 1.75 次） | 142.69%（容忍 0.70 次） | 262.56%（138.0 min） |

在 99.99% 核心链路上，全年仅有 52.56 分钟预算：一次 25 分钟重编叠加 5 分钟发现就消耗 57.08%（纯执行即占 47.56%），全年连 2 次都扛不住，自依赖卡死更是一次超支 142.69%。

### 3.2 内容寻址与封闭构建：OCI `@sha256:` 摘要固化与 Bazel Hermeticity

AWS Builders' Library《Automating safe, hands-off deployments》强调，安全免值守流水线交付的部署包与容器镜像均为不可变对象，并附带校验和验证完整性；高优告警触发自动回滚时直接切回上一不可变制品[[3]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)。工程落地需消除两类破坏不可变性的做法：

- **用内容摘要替代可变标签**：标签（如 `:latest`、`:v1.4`）只是可变指针，被覆写后会导致节点新旧层混跑或回滚失效。OCI Image Specification Content Descriptors 规范定义了包含媒体类型、内容标识符（`digest`，注册算法含 `sha256`、`sha512`）与字节长度的内容描述符，建议将其嵌入引用以保证确定性[[22]](https://github.com/opencontainers/image-spec/blob/main/descriptor.md)。生产声明统一固化为 `registry.delivery.internal/orders/api@sha256:<digest>`，并在制品库开启 Tag Immutability。
- **用封闭构建（Hermetic Builds）守住源码可复现性**：Google SRE Book 第 8 章《Release Engineering》指出，封闭构建确保两人在不同机器针对同一源码修订执行构建得到完全一致的结果，不受构建机宿主环境干扰，避免出现「独一无二的雪花版本（unique snowflakes）」[[1]](https://sre.google/sre-book/release-engineering/)。Bazel《Hermeticity》文档进一步说明，封闭构建通过将构建工具纳入受管文件树隔离宿主环境、以源码哈希标识输入变更，并在逐动作级别开启严格沙箱来保障确定性输出[[23]](https://bazel.build/basics/hermeticity)。即便遇到无法直接回退、需在旧分支 cherry-pick 的安全热修，封闭构建也能防止上游小版本漂移编坏补丁。

### 3.3 集群内秒级回滚与 GitOps 防回写边界

![不可变回滚绕开代码编译与外源拉取把止损压缩至 2 分钟](assets/05-cicd-pipeline-resilience/fig-06.svg)

Kubernetes Deployments 官方文档规定，每次更新 Pod 模板都会创建新 ReplicaSet 并将旧 ReplicaSet 缩容至 0 副本保留，保留份数由 `.spec.revisionHistoryLimit` 控制，默认值为 `10`；若显式设为 `0`，Deployment 完成后会清光历史 ReplicaSet，彻底丧失回滚能力[[21]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。

标准 2 分钟应急回滚流程如下（全程零编译、零公网访问）：

```bash
# 1. 核对历史修订号与对应不可变 @sha256: 镜像摘要（<10 s）
kubectl -n prod-orders rollout history deployment/checkout-api
kubectl -n prod-orders rollout history deployment/checkout-api --revision=41

# 2. 若由 Argo CD 自动同步，先暂停该应用 auto-sync 防止下一协调周期回写故障版本
argocd app set prod-orders-checkout --sync-policy none

# 3. 执行历史修订秒级回滚并等待旧版 Pod 探针就绪（<90 s）
kubectl -n prod-orders rollout undo deployment/checkout-api --to-revision=41
kubectl -n prod-orders rollout status deployment/checkout-api --timeout=120s
```

在开启 Argo CD / Flux `selfHeal` 的集群里，直接敲 `kubectl rollout undo` 而不暂停自动同步，控制器会在下一轮协调中把刚恢复的旧版重新「纠正」回报错新版。标准双拍是「先暂停自动同步并秒级切换止血，待线上错误率归零后，再提交一份指向同一稳定 `@sha256:` 摘要的 Git 修订恢复声明一致并重开自动同步」（大规模 GitOps 协调与漂移回填详见 `PLT-07` 与 `PLT-08`）。

### 3.4 回滚安全的前提：前后向兼容与拒绝「单向门」

保留旧 `@sha256:` 镜像并不自动等于回滚安全。如果新版本删掉了数据库旧列或切换了旧版无法反序列化的缓存格式，2 分钟切回旧版反而会造成全站读写报错。

AWS Builders' Library《Ensuring rollback safety during deployments》提出核心准则——避免走入单向门（Avoid walking through one-way doors）：每个软件修订都需要规划并验证前后向兼容（backwards compatible），保证升级（roll-forward）、降级（rollback）以及滚动发布新旧版本共存期间都能互读数据与协议[[5]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。不可单步回退的结构变更需拆成两阶段 Expand-and-Contract 发布：先上线兼容新旧双读、仅做无损增列/增表的过渡版本（随时可回退），待全集群稳定运行双读版本并过观察窗后再切写格式与清理旧字段。配合自动化升级-降级测试（在多节点预发环境把「升级再降级」作为门禁）与 Google SRE Workbook 第 16 章《Canarying Releases》定义的限时部分流量 A/B 检验，团队才能在最小爆炸半径内放心触发 2 分钟回滚[[2]](https://sre.google/workbook/canarying-releases/)[[5]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。

---

## 第 4 章 · 消除公网包源与镜像库单点：本地代理缓存与离线构建防线

日常发布与 0-day 安全热修仍离不开 CI 构建。若构建容器每次裸连公网拉取基础镜像与语言依赖包，公网包源限流、上游撤包与出口抖动就会成为整条流水线最难控制的外部单点。

### 4.1 公网包源的两类硬风险：共享 NAT 限流与传递依赖撤包

- **Docker Hub 拉取速率限制（HTTP 429）**：Docker 官方《Docker Hub pull usage and limits》明确，未认证用户受每 6 小时每 IPv4 地址或 IPv6 `/64` 网段 100 次拉取限制，Personal 认证用户每 6 小时限 200 次，Pro/Team/Business 认证订阅不限次（受合理使用约束）；多架构镜像按架构分别计数，而仅查版本存在性的 `HEAD` 请求不计入配额[[25]](https://docs.docker.com/docker-hub/usage/pulls/)。企业 VPC 内多台 CI Runner 共用一组 NAT 出口 IPv4 时，6 小时 120 个作业各拉 2 次基础镜像（共 240 次）会在第 51 个作业击穿未认证 100 次上限，导致 58.33% 的作业失败（见 `calc/05.py`）。
- **包撤回与源站中断**：2016 年 3 月 `left-pad` 撤包引发全球构建失败后，npm 收紧了现行《npm Unpublish Policy》：发布不足 72 小时的新包在无其他公共包依赖时可撤回；超过 72 小时的包需同时满足无公共包依赖、过去一周下载量低于 300 次且仅有一名维护者才可撤回，且用过的 `package@version` 永不可复用[[14]](https://docs.npmjs.com/policies/unpublish)。但上游源站故障、CDN 抖动及 72 小时窗口内新发依赖撤回仍客观存在，应急构建不能押注公网实时可达。

### 4.2 四类主流代理缓存方案选型与收口配置

在独立交付账号内部署本地依赖代理缓存（Pull-Through Proxy Cache / Remote Repository），并将所有构建机包源收口至私有代理，是切断公网单点的标准工程实践：

- **Harbor Proxy Cache**：自 Harbor v2.1.1 起，代理缓存项目向 Docker Hub 发送 `HEAD` 请求检查层变更，避免扣减拉取配额；项目呈只读形态，客户端加代理前缀透明拉取[[17]](https://goharbor.io/docs/latest/administration/configure-proxy-cache/)。
- **Amazon ECR Pull Through Cache**：首次拉取自动同步上游镜像入自有私有 ECR，后续拉取同标签镜像时至少每 24 小时检查一次上游更新[[18]](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)。
- **AWS CodeArtifact Upstream Repositories**：通过上游仓库链与外部连接聚合私有库与 npm、PyPI、Maven Central，按声明顺序深度优先解析并将已拉取版本落盘留存[[19]](https://docs.aws.amazon.com/codeartifact/latest/ug/repos-upstream.html)。
- **Google Cloud Artifact Registry Remote + Virtual Repositories**：Remote 仓库同时覆盖 OCI 镜像与 npm/PyPI/Maven，官方明确其在减少延迟外可在上游中断（upstream outages）期间保持缓存制品可用[[20]](https://cloud.google.com/artifact-registry/docs/repositories/remote-repo)；生产中还可搭配 Virtual 仓库为私有库设置更高解析优先级。

![代理缓存须同时覆盖容器镜像与语言包并启用元数据校验](assets/05-cicd-pipeline-resilience/fig-07.svg)

回到 6 小时 120 作业 × 2 次拉取（共 240 次）的算例，`calc/05.py` 给出不同缓存命中率对未认证 100 次/6h 上限的影响：

| 镜像拉取策略（6h 共 240 次需求） | 缓存命中率 | 发往上游拉取次数 | 未认证 NAT 作业阻塞率 | 相对 100 次/6h 余量 |
|---|---:|---:|---:|---:|
| 直连公网（无代理缓存） | 0.0% | 240.0 次 | 58.33% | 0.0%（超限） |
| 冷启/低命中缓存 | 50.0% | 120.0 次 | 16.67% | 0.0%（超限） |
| 常规本地代理缓存 | 95.0% | 12.0 次 | 0.00% | 88.0% |
| 锁定基镜像 + 预热镜像 | 99.0% | 2.4 次 | 0.00% | 97.6% |

95.0% 命中率把上游拉取从 240 次压至 12 次，阻塞率归零并留出 88.0% 余量（更大规模集群冷拉风暴与 P2P 加速见 `PLT-06`）。工程上在隔离 CI Runner 基础环境中预烘焙包管理器配置，并配合 Egress 网络策略阻断直连公网仓库：

```ini
# /etc/npmrc 与 /etc/pip.conf 收口至私有代理端点
# /etc/npmrc
registry=https://artifacts.delivery.internal/repository/npm-virtual/
strict-ssl=true
prefer-offline=true

# /etc/pip.conf
[global]
index-url = https://artifacts.delivery.internal/repository/pypi-virtual/simple
timeout = 15
```

```xml
<!-- ~/.m2/settings.xml：mirrorOf="*" 强制接管全部 Maven 远端源 -->
<settings>
  <mirrors>
    <mirror>
      <id>internal-maven-proxy</id>
      <mirrorOf>*</mirrorOf>
      <url>https://artifacts.delivery.internal/repository/maven-virtual/</url>
    </mirror>
  </mirrors>
</settings>
```

### 4.3 多传递依赖缓存命中悬崖：为何 95% 单包命中断网时仅保住 35.85% 构建

日常 95% 命中率容易给人「公网全断也能照常编包」的错觉。设单次构建需从外部包源拉取 $`n_{\text{deps}} = 20`$ 个直接与传递依赖，每包命中本地缓存的独立概率为 $`h`$。上游完全中断时，构建成功的条件是全部 20 个包无一漏网：

$$P(\text{Build OK} \mid \text{Upstream Down}) = h^{n_{\text{deps}}} = h^{20}$$

由 `calc/05.py` 算得悬崖曲线如下：

| 单包缓存命中率 $`h`$ | 断网时 20 依赖构建存活率 $`h^{20}`$ | 断网时构建失败率 $`1 - h^{20}`$ | 典型工程状态 |
|---:|---:|---:|---|
| 0.0% | 0.00% | 100.00% | 无本地代理，裸连公网 |
| 80.0% | 1.15% | 98.85% | 新建代理或频繁清理缓存 |
| 90.0% | 12.16% | 87.84% | 允许浮动小版本（`^` / `~`） |
| 95.0% | 35.85% | 64.15% | 常规高命中代理但未锁文件预热 |
| 99.0% | 81.79% | 18.21% | 锁文件 + 近期构过但存冷分支 |
| 99.9% | 98.02% | 1.98% | 严格锁文件 + 周期离线预热 |
| 100.0% | 100.00% | 0.00% | 全量 Vendoring / 封闭仓 / 不可变回滚 |

![20 个传递依赖下 95% 缓存命中率断网时仅保住 35.85% 构建](assets/05-cicd-pipeline-resilience/fig-08.svg)

这组结果导出两条互补举措：针对日常与热修构建，强制提交锁文件（`npm ci`、`uv sync --frozen`、`go build -mod=readonly`），把生产活跃版本依赖的代理保留期拉长至 ≥90 天并做夜间预热，将 $`h`$ 推上 99.9%（存活 98.02%）乃至 100.0%；针对紧急止损，继续坚持零构建的不可变 `@sha256:` 回滚，绕开 $`h^{20}`$ 指数悬崖。

### 4.4 代理缓存自身的高可用与回源熔断

为避免代理缓存退化为新的内部单点，生产部署落实三点：上游 5xx 或超时时对已落盘不可变版本强制执行只读降级（Stale-If-Error），不因上游不可达拒绝命中请求；回源元数据校验设置 3–5 s 短超时与并发熔断，复用 Harbor `HEAD` 或 ECR 24h 异步同步机制[[17]](https://goharbor.io/docs/latest/administration/configure-proxy-cache/)[[18]](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)；底层对象存储落跨 AZ 持久化桶，前端无状态多副本并按生产区就近部署只读缓存节点。

---

## 第 5 章 · 典型故障与公开事故：当交付与排障工具挂在事故同一条船上

以下三起一手公开事故与一组按机制构造的示意推演，还原控制面自依赖、内部部署系统拥塞与外部托管 CI 故障如何串联放大 MTTR。

### 5.1 【公开事故】AWS US-EAST-1 控制面与内部部署系统拥塞事故（2021 年 12 月 7 日）：监控失明叠加部署通路受阻

2021 年 12 月 10 日，AWS 发布一手官方事件总结《Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region》，还原了 2021 年 12 月 7 日持续逾 7 小时的控制面与网络边界拥塞[[10]](https://aws.amazon.com/message/12721/)。

AWS 将多数服务与客户业务运行在主网络（main AWS network），同时维护承载监控、内部 DNS、授权、部分 EC2 控制面与内部部署系统（internal deployment systems）的内部网络（internal network），两网经多组地理隔离的边界设备互联[[10]](https://aws.amazon.com/message/12721/)。12 月 7 日 07:30 PST，主网某项服务的自动扩缩容动作触发内部网络大量客户端异常行为，连接激增打满两网边界设备；延迟与错误又驱动持续重试，形成自我维持的拥塞[[10]](https://aws.amazon.com/message/12721/)。

![2021 年 AWS 美东事故因内部部署与监控同网拥塞耗时逾 7 小时](assets/05-cicd-pipeline-resilience/fig-09.svg)

官方复盘点出的三层自依赖链条高度清晰：

1. **实时监控率先失明**：边界拥塞立即切断内部实时监控可见性，团队只能退回翻查原始日志才识别出内部 DNS 报错；09:28 PST 将内部 DNS 流量迁离拥塞路径恢复解析后，实时监控依然不可见，全程处于降级视野排障[[10]](https://aws.amazon.com/message/12721/)。
2. **内部部署系统同网受阻**：复盘明言「our internal deployment systems, which run in our internal network, were impacted, which further slowed our remediation efforts」——跑在内部网络上的部署系统同样陷入拥塞，直接拖慢修复动作[[10]](https://aws.amazon.com/message/12721/)。
3. **身份登录与状态页切换同步受牵连**：故障区 AWS 控制台登录中断至 14:22 PST，Amazon STS 为第三方 IdP 经 OIDC 签发凭证出现高延迟；边界拥塞还一度阻碍 Service Health Dashboard（SHD）工具切换至备用区域（直至 08:22 PST 恢复状态更新），与 2017 年 S3 事故中 SHD 依赖本区 S3 的教训如出一辙[[9]](https://aws.amazon.com/message/41926/)[[10]](https://aws.amazon.com/message/12721/)。EC2 API 错误率与延迟自 07:33 PST 起攀升，拥塞缓解后于 13:15 PST 回稳，新实例启动于 14:40 PST 恢复。

这说明仅把部署系统挪出客户业务网仍不够；只要部署系统、监控、认证与高并发控制面客户端共享同一网络边界，局部重试风暴即可同步掐断诊断与修复通道。

### 5.2 【公开事故】Meta 全球骨干网与 DNS/BGP 自依赖中断（2021 年 10 月 4 日）：主用、带外与内部工具同步锁死

2021 年 10 月 5 日，Meta 基础设施副总裁 Santosh Janardhan 在 Engineering at Meta 发布一手复盘《More details about the October 4 outage》，解析了 2021 年 10 月 4 日全球中断的自依赖死结[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

常规维护中一条用于评估全球骨干网容量的命令意外切断所有骨干连接，令 Meta 全球数据中心彼此及对外失联，而本应拦下该命令的审计工具因缺陷失效[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。随后，边缘权威 DNS 服务器的健康保护逻辑因无法连通后端数据中心，自动撤回对外 BGP 路由通告（BGP 与 DNS 机制详见 [NET-11](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/) 与 [NET-04](https://zyaochen.github.io/sre-network/04-udp-quic-dns-tls/)），使全球互联网彻底丢失可达路径[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

恢复阶段暴露出极端形态的自依赖：第一，网络全断令常规远程与带外（out-of-band）管理通道同时失效；第二，DNS 完全失联直接击垮了平时用于调查和处置事故的大批内部工具[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。团队不得不派遣工程师亲赴机房，但高强度物理门禁与硬件/路由器防篡改加固反过来拉长了激活现场应急接入的时间[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。骨干网连通后，面对单座机房数十兆瓦（tens of megawatts）级别的功耗回落，团队凭借长期「storm」断服演练经验分步恢复流量，避免了二次全站崩溃[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

### 5.3 【公开事故】GitHub Actions 区域数据库中断与多起长时中断（2026 年 8 月与 11 月）：外部 SaaS CI 卡死 PR 合入

托管 SaaS CI 并不自动免疫交付单点。GitHub 2026 年 9 月与 12 月发布的两份一手月度可用性报告给出了具体量化记录[[12]](https://github.blog/news-insights/company-news/github-availability-report-august-2026/)[[13]](https://github.blog/news-insights/company-news/github-availability-report-november-2026/)：

- **2026 年 11 月 11 日区域数据库崩溃与 340 万条卡死工作流**：11 月 11 日 20:48 UTC 起（影响约 57 分钟），Azure Cosmos DB 单区域网关配置变更触发高负载竞态崩溃，GitHub Actions 与 Webhooks 无法完成新建工作流的数据库写入[[13]](https://github.blog/news-insights/company-news/github-availability-report-november-2026/)。事故期间几乎所有新工作流延迟或启动失败，约 340 万条启动失败的运行记录滞留在 `pending` 状态且无法取消，在部分仓库直接阻塞了 Pull Request 合入；同月 11 月 9 日另一起 47 分钟（影响约 52 分钟、峰值波及 65% 工作流）的事件还在恢复后留下占用并发组的僵尸作业[[13]](https://github.blog/news-insights/company-news/github-availability-report-november-2026/)。
- **2026 年 8 月多起跨小时中断**：2026 年 8 月报告披露 5 起降级事件，其中 8 月 6 日 15:22 UTC 起的 GitHub Actions 事件持续 10 小时 42 分钟，起因是例行部署短暂缩减单站点 Pod 容量引发服务网格过载，恢复阶段又因 Runner 卡死重试已撤销作业拖慢队列排空；同一月度报告还披露，GitHub 靠路由调整将 33% 作业迁往富余集群，把峰值缓存 CPU 从 98% 压至 80% 作为近期容量缓解[[12]](https://github.blog/news-insights/company-news/github-availability-report-august-2026/)。

只要团队把「分支保护必过托管 CI → 托管 CI 构建推送」设成唯一止损路径，外部 SaaS 的一次单区数据库故障或长时排队就会同步冻结自家线上回滚。保留内部 Git 镜像与预存不可变 `@sha256:` 制品、让回滚绕开 PR 必过检查，是应对托管 CI 不可用的现实解。

### 5.4 【示意】生产集群混部 CI Runner 与直连公网包源导致的 75 分钟止损阻塞推演

以下为按机制构造的示意场景，数字为算例。

设某中型电商平台核心交易服务承诺 99.95% 年度可用性（年错误预算 262.80 min）。团队将自托管 CI Runner 与企业 SSO 网关直接部署在主生产区 `Region-A` 的共享 Kubernetes 集群（6 跳交付链路中 $`m = 2`$ 个组件与生产共故障域），构建任务裸连公网 Docker Hub 与 npm（$`h = 0\%`$），并要求回滚一律走 `git revert` 提 PR 后跑完 25.0 min 完整 CI 发布。

某大促晚间，新版结算服务在 `Region-A` 触发内存泄漏与重试风暴，5 分钟内打满共享集群控制面 API 与 NAT 网关连接池（耦合度 $`c = 0.90`$）。工程师 5 分钟定位问题后遭遇三重锁死：

1. **SSO 与 CI Runner 同船失联**：在 $`m = 2, c = 0.90`$ 条件下发版阻塞概率达 99.00%，值班团队耗费 30 分钟手动腾挪节点才让 Runner 恢复调度。
2. **共享 NAT 触发 Docker Hub 429 限流**：故障重启叠加构建爆发在 6 小时内产生 240 次基础镜像拉取，突破未认证 100 次/6h 上限（58.33% 作业受阻），切换凭证再耗 15 分钟。
3. **重编链路耗尽预算**：恢复拉取后完成 20 个传递依赖安装、编译测试与发布又用 25.0 min，计入 5.0 min 发现定位，单次 MTTR 达 75.0 min，一次消耗全年预算的 28.54%。

若事前完成本篇改造——交付控制面迁入独立 Deployments 账号与正交区域 `Region-Ctl`（$`m = 0`$，共享域阻塞率从 99.00% 降至 0.60%）、部署 95% 命中本地代理缓存（上游请求降至 12 次/6h、零 429）并采用同区只读副本 2 分钟不可变 `@sha256:` 回滚——5 分钟定位后暂停自动同步并执行 `kubectl rollout undo`，2.0 分钟即止血，端到端 MTTR 压至 7.0 min（仅耗 2.66% 年度预算），单次挽回 68.0 分钟停服与 25.88 个百分点年度预算。

---

## 第 6 章 · Runbook：CI/CD 交付链路自依赖审计与应急止损检查清单

值班排障或季度容灾体检按以下 12 项逐条执行，算例复算统一运行 `python3 calc/05.py`。

- [ ] **盘点全链路交付拓扑并清零共享故障域组件数 $`m`$**：逐一核对 Git、SSO/OIDC、CI Runner、包代理缓存、制品主库与 CD 控制器所在的云账号、Region、AZ、VPC 与 Kubernetes 集群。阈值：任一组件与生产工作负载落在同一生产集群、同一 VPC 或同一云账号（$`m \ge 1`$）即定为 P1 缺陷，立项迁入独立交付账号与正交管理区域。
- [ ] **复算当前交付链路联合可用性与条件阻塞率**：将近 90 天各组件真实可用性、串联跳数与混部数代入 `python3 calc/05.py` 核算 $`A_{\text{chain}}`$ 与 $`P(\text{Block} \mid \text{Domain Outage})`$。阈值：常规发版联合可用性低于 99.40%，或应急回滚路径超过 3 跳、条件阻塞率高于 1.00% 时，优先把回滚链路裁剪至「同区只读镜像副本 + 独立 CD」。
- [ ] **核验云账号边界与跨账号短期凭证策略**：执行 `aws sts get-caller-identity` 与 `aws iam get-role --role-name <DEPLOYER_ROLE>` 确认交付账号与生产账号分离，检查 Trust Policy 是否限定 `aws:PrincipalOrgID` 与短期会话。阈值：CI Runner 持有生产长期 AK/SK 或与生产共用云账号的，24 小时内整改。
- [ ] **审计短生命周期隔离 Runner 与外部 SaaS 断联预案**：执行 `kubectl -n actions-runner-system get autoscalingrunnersets`（ARC）或 `kubectl -n gitlab-runner get deploy,pods` 验证 Runner 跑在独立交付集群且单作业后销毁；对依赖托管 SaaS CI 的核心服务，确认已建内部只读 Git 热备镜像与绕开 PR 必过检查的受控回滚通道。
- [ ] **巡检生产工作负载不可变 `@sha256:` 镜像固化率**：执行 `kubectl get deploy,statefulset -A -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{"\t"}{range .spec.template.spec.containers[*]}{.image}{" "}{end}{"\n"}{end}' | grep -v '@sha256:'`。阈值：核心生产命名空间出现 `:latest` 或未带 `@sha256:` 摘要的可变标签超过 0 个时拦截发布，并在制品库开启 Tag Immutability。
- [ ] **检查 Deployment 历史版本保留上限 `revisionHistoryLimit`**：执行 `kubectl get deploy -A -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{"\t"}{.spec.revisionHistoryLimit}{"\n"}{end}' | awk '$2 == 0'`。阈值：任一生产 Deployment 的 `revisionHistoryLimit` 为 `0` 即定为 P1 缺陷，立即恢复至默认值 `10`（至少 `>= 5`）。
- [ ] **核查各生产区域只读镜像副本与跨区复制延迟**：用 `aws ecr describe-registry` 核对跨区复制规则配置、用目标区 `aws ecr describe-images`（或 Harbor Replication 任务状态）抽查近 5 个生产版本 `@sha256:` 摘要是否已在全部生产区只读副本就绪。阈值：跨区同步延迟持续超过 5 分钟或生产节点跨区回源交付主区的，立即修复复制通道与拉取端点。
- [ ] **验证 GitOps 应急回滚防回写双拍流程**：执行 `argocd app list -o wide` 确认核心应用自动同步状态，核对值班手册已写明「先 `argocd app set <app> --sync-policy none` → 再 `kubectl rollout undo` 或切换上版 `@sha256:` → 止血后补交 Git 修订并恢复同步」。阈值：缺失暂停同步步骤或值班角色无暂停权限的，判定演练不通过。
- [ ] **审计代理缓存覆盖率与 Docker Hub 6 小时配额余量**：检查 Harbor Proxy Cache（确认版本 ≥ v2.1.1 启用 `HEAD` 免配额校验）、ECR Pull Through Cache 或 Artifact Registry Remote Repo 指标，统计经共享 NAT 发往 Docker Hub 的 6 小时上游拉取量。阈值：上游拉取超过未认证上限 50%（>50 次/6h）或发现裸连公网仓库的作业，立即用 Egress 策略强制收口。
- [ ] **开展锁文件校验与「断网沙箱构建」命中率体检**：在阻断 `registry.npmjs.org`、`pypi.org`、`repo.maven.apache.org` 与 `registry-1.docker.io` 出口的沙箱内试跑 P0 服务构建，记录单包命中率 $`h`$ 并运行 `python3 calc/05.py` 核算 20 依赖存活率 $`h^{20}`$。阈值：断网构建失败或 $`h < 99.5\%`$ 时，锁定浮动版本、延长代理保留期至 ≥90 天并补齐夜间预热。
- [ ] **抽检前后向兼容拆分与升级-降级门禁**：抽查近 30 天涉及数据库 Schema 或序列化格式变更的 PR，核实均按 Expand-and-Contract 拆为双步发布并在预发跑通「升级 → 写数据 → 回滚 → 校验读写」。阈值：存在单步删列、删字段或破坏旧版反序列化的变更未拆分即合入的，直接拦截发布。
- [ ] **按季度实操演练独立应急身份与 2 分钟回滚 SLA**：每季度模拟常规 SSO 不可用、Git 只读与 CI 失联场景，由值班 SRE 持独立应急身份登录隔离 CD 或目标集群，对准生产服务完成真实不可变制品回滚并计时。阈值：回滚纯执行耗时超过 2.0 分钟，或因凭证过期、网络策略阻断导致流程卡顿的，48 小时内闭环修复并复测。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇不可变基础镜像工厂：[PLT-04｜声明式底座｜不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡](./04-immutable-infra-image-factory.md)
- 下一篇制品库高可用与镜像拉取风暴：[PLT-06｜交付与自依赖｜制品库、镜像分发与大规模拉取风暴：OCI Registry 高可用、限流熔断与 P2P 加速](./06-artifact-registry-image-distribution.md)
- 大规模 GitOps 协调与防全局错配：[PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
- 控制面彻底失灵时的离线应急旁路：[PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md)
- 隐蔽依赖发现与系统级控制面隔离：[PLT-18｜混沌与冷启动｜隐蔽依赖发现与控制面隔离：静态稳定性、强弱依赖降级与隐性单点审计](./18-dependency-mapping-hidden-couplings.md)
- 区域级完全失电后的零依赖冷启动：[PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md)

兄弟书目交叉对照：

- 变更管理与公有云容灾原则：[SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](https://zyaochen.github.io/sre-runbook/09-change-management/) 与 [SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](https://zyaochen.github.io/sre-runbook/22-cloud-also-fails/)
- 渐进发布控制器判据与配置毒丸防护：[CTL-14｜变更控制｜渐进发布控制器：Argo Rollouts 与 Flagger 分析阶段、自动回滚判据与回滚本身的风险](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/) 与 [CTL-13｜变更控制｜配置秒级推送与毒丸防护：分阶段推送、配置校验、最后已知良好版本与全局开关](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/)
- 供应链签名验签与最小权限 IAM 收敛：[SEC-16｜云原生与供应链｜软件供应链安全：依赖投毒路径、SLSA 构建等级、SBOM 漏洞定界、Sigstore 无密钥签名与部署验签](https://zyaochen.github.io/sre-security/16-supply-chain-slsa-sigstore/) 与 [SEC-08｜身份与机密｜细粒度授权与策略引擎：RBAC/ABAC/Zanzibar 关系模型、云 IAM 提权路径收敛与 OPA 评估延迟治理](https://zyaochen.github.io/sre-security/08-iam-rbac-policy/)
- BGP 边界路由、DNS 全链路与物理故障域：[NET-11｜多数据中心｜互联网边界与全局调度：自治系统、Peering、BGP 劫持泄露、Anycast 与 GSLB](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/)、[NET-04｜基础｜UDP、QUIC 与应用层握手：DNS 全链路、TLS 1.3 与 HTTP/3](https://zyaochen.github.io/sre-network/04-udp-quic-dns-tls/) 与 [FAC-11｜灾害与故障域｜物理故障域：机房、楼、园区与可用区的距离、共享基础设施与相关故障](https://zyaochen.github.io/sre-facility/11-physical-fault-domains/)

---

## 参考文献

[1] Dinah McNutt (Google). Site Reliability Engineering — Chapter 8: Release Engineering (2016) [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

[2] Google SRE. The Site Reliability Workbook — Chapter 16: Canarying Releases (2018) [https://sre.google/workbook/canarying-releases/](https://sre.google/workbook/canarying-releases/)

[3] Clare Liguori (AWS). The Amazon Builders' Library: Automating safe, hands-off deployments (2020) [https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)

[4] Mike Furr (AWS). The Amazon Builders' Library: Static stability using Availability Zones (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[5] Sandeep Pokkunuri (AWS). The Amazon Builders' Library: Ensuring rollback safety during deployments (2019) [https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)

[6] Jacob Gabrielson (AWS). The Amazon Builders' Library: Avoiding fallback in distributed systems (2019) [https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)

[7] AWS. AWS Whitepaper: Organizing Your AWS Environment Using Multiple Accounts (2025) [https://docs.aws.amazon.com/whitepapers/latest/organizing-your-aws-environment/organizing-your-aws-environment.html](https://docs.aws.amazon.com/whitepapers/latest/organizing-your-aws-environment/organizing-your-aws-environment.html)

[8] Santosh Janardhan (Meta). Engineering at Meta: More details about the October 4 outage (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[9] AWS. Summary of the Amazon S3 Service Disruption in the Northern Virginia (US-EAST-1) Region (2017) [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[10] AWS. Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region (2021) [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[11] Matthew Prince (Cloudflare). Post mortem on the Cloudflare Control Plane and Analytics Outage (2023) [https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)

[12] GitHub. GitHub availability report: August 2026 (2026) [https://github.blog/news-insights/company-news/github-availability-report-august-2026/](https://github.blog/news-insights/company-news/github-availability-report-august-2026/)

[13] GitHub. GitHub availability report: November 2026 (2026) [https://github.blog/news-insights/company-news/github-availability-report-november-2026/](https://github.blog/news-insights/company-news/github-availability-report-november-2026/)

[14] npm. npm Docs: npm Unpublish Policy (2025) [https://docs.npmjs.com/policies/unpublish](https://docs.npmjs.com/policies/unpublish)

[15] GitHub. GitHub Docs: Actions Runner Controller (2026) [https://docs.github.com/en/actions/concepts/runners/actions-runner-controller](https://docs.github.com/en/actions/concepts/runners/actions-runner-controller)

[16] GitLab. GitLab Docs: GitLab Runner (2026) [https://docs.gitlab.com/runner/](https://docs.gitlab.com/runner/)

[17] Harbor. Harbor Documentation: Configure Proxy Cache (2026) [https://goharbor.io/docs/latest/administration/configure-proxy-cache/](https://goharbor.io/docs/latest/administration/configure-proxy-cache/)

[18] AWS. Amazon ECR User Guide: Sync an upstream registry with an Amazon ECR private registry (Pull Through Cache) (2026) [https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)

[19] AWS. AWS CodeArtifact User Guide: Working with upstream repositories (2026) [https://docs.aws.amazon.com/codeartifact/latest/ug/repos-upstream.html](https://docs.aws.amazon.com/codeartifact/latest/ug/repos-upstream.html)

[20] Google Cloud. Artifact Registry Documentation: Create remote repositories (2026) [https://cloud.google.com/artifact-registry/docs/repositories/remote-repo](https://cloud.google.com/artifact-registry/docs/repositories/remote-repo)

[21] Kubernetes. Kubernetes Documentation: Deployments (2026) [https://kubernetes.io/docs/concepts/workloads/controllers/deployment/](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)

[22] Open Container Initiative (OCI). OCI Image Specification: Content Descriptors (2025) [https://github.com/opencontainers/image-spec/blob/main/descriptor.md](https://github.com/opencontainers/image-spec/blob/main/descriptor.md)

[23] Bazel. Bazel Documentation: Hermeticity (2026) [https://bazel.build/basics/hermeticity](https://bazel.build/basics/hermeticity)

[24] Argo Project. Argo CD Operator Manual: High Availability (2026) [https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/](https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/)

[25] Docker. Docker Docs: Docker Hub pull usage and limits (2026) [https://docs.docker.com/docker-hub/usage/pulls/](https://docs.docker.com/docker-hub/usage/pulls/)

---

上一篇：[PLT-04｜声明式底座｜不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡](./04-immutable-infra-image-factory.md) · [目录](./README.md) · 下一篇：[PLT-06｜交付与自依赖｜制品库、镜像分发与大规模拉取风暴：OCI Registry 高可用、限流熔断与 P2P 加速](./06-artifact-registry-image-distribution.md)
