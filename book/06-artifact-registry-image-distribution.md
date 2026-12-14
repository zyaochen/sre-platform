# PLT-06｜交付与自依赖｜制品库、镜像分发与大规模拉取风暴：OCI Registry 高可用、限流熔断与 P2P 加速

> **一句话**：容器集群在突发扩容或节点重建时，数百至上千台工作节点并发向中心化 OCI Registry 拉取数 GiB 镜像，会沿鉴权、元数据查询、对象存储出口与共享 NAT 逐级放大为拉取风暴（Pull Storm），叠加公网限流后把集群锁死在 `ImagePullBackOff`；工程解法是以多阶段瘦身与 Digest 寻址源头减量、区域 Pull-Through Cache 切断公网直连、P2P 分片树状分发横向卸压，并在节点侧以惰性加载与并发护栏收口尾延迟。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何 500 台节点冷拉取 2 GiB 镜像（总流量 1,000 GiB / 0.977 TiB）时，10 Gbps 单中心 Registry 耗时 17.04 min、单节点分摊带宽被压到 17.0 Mbps 并诱发超时重试？
> - 为何共享单公网 NAT 匿名拉取 Docker Hub 时，单节点 8 镜像下第 11 台即报 `429` (`TOOMANYREQUESTS`)，而切到单一免费认证账号后临界值反低于 3 个匿名 NAT IP？
> - 为何把镜像从 1.8 GiB 瘦身到 220 MiB 后，单节点 1 Gbps 扩容从 29.25 s 降到 4.81 s，月均 60,000 次冷拉取可省 1,361.64 至 9,191.06 USD/month 流量费？
> - 为何 eStargz / SOCI 惰性加载在启动读 15% 时把冷启动从 29.25 s 压至 7.20 s，而读 85% 时因 260 次随机 HTTP Range 往返反超全量拉取至 32.24 s？
>
> 使用方式：第 1 章建立 OCI 拉取风暴、限流临界数与并发流放大算术；第 2 章拆解区域 Pull-Through Cache、Digest 锁定与瘦身经济性；第 3 章对比 Dragonfly、Kraken 与 Spegel 架构及树深分片模型；第 4 章核定惰性加载拐点与 kubelet/containerd 并发护栏；第 5 章复盘公开事故、社区缺陷与示意推演；值班排障直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **单中心耗时随节点线性发散，分片 P2P 把全员拉完压在 35 s 内**：500 节点并发拉取 2 GiB 镜像共传输 1,000 GiB（0.977 TiB、8,589.93 Gbit）。计入 0.85 协议有效效率与 12.0 s 本地解压后，10 Gbps 单中心需 1,022.58 s（17.04 min，理论下界 858.99 s / 14.32 min），40 Gbps 需 264.65 s（4.41 min）；采用分片二叉树 P2P（256 片 × 8.0 MiB、$`k=2`$、树深 8 跳、单节点限速 2 Gbps 保护业务），全员仅需 34.76 s（提速 29.4 倍），3 个种子节点回源仅 6 GiB，出口流量削减 99.4%[[17]](https://www.cncf.io/announcements/2026/01/14/cloud-native-computing-foundation-announces-dragonflys-graduation/)[[18]](https://github.com/uber/kraken)。
- **共享 NAT 直连公网在十余台扩容时即撞穿限流**：Docker Hub 对匿名用户按每 IPv4 / IPv6 `/64` 每 6 小时限 100 次，免费 Personal 账号按账号每 6 小时限 200 次，付费 Pro/Team/Business 在合理使用下不限次[[3]](https://docs.docker.com/docker-hub/usage/pulls/)。单 NAT 扣去 20 次背景消耗仅余 80 次，单节点拉 8 个镜像时临界数仅 10 台，第 11 台即报 `429` 进入 `ImagePullBackOff`[[1]](https://github.com/opencontainers/distribution-spec/blob/v1.1.1/spec.md)[[5]](https://kubernetes.io/docs/concepts/containers/images/)。
- **内部 Pull-Through Cache 与 `@sha256` Digest 是生产交付底线**：AWS ECR Pull Through Cache（至少每 24h 回源校验）[[12]](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)、Google Artifact Registry 远程仓[[15]](https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-repo)与 CNCF Harbor Proxy Cache（默认 7 天留存策略）[[16]](https://goharbor.io/docs/2.12.0/administration/configure-proxy-cache/)配合 containerd `hosts.toml` 无重启路由[[10]](https://github.com/containerd/containerd/blob/main/docs/hosts.md)，既隔离公网单点故障又把拉取留在同区对象存储内；不可变 Digest 搭配 `IfNotPresent` 同步消除 `:latest` 漂移与冗余回源[[2]](https://github.com/opencontainers/image-spec/blob/v1.1.1/spec.md)[[5]](https://kubernetes.io/docs/concepts/containers/images/)。
- **对可精简镜像而言，源头瘦身往往带来最高的综合回报**：多阶段构建把镜像从 1.8 GiB 压至 220 MiB（缩减 88.1%、缩小 8.38 倍）[[4]](https://docs.docker.com/build/building/multi-stage/)，单节点 1 Gbps 扩容从 29.25 s 缩至 4.81 s（快 6.1 倍），100 Mbps 拥塞链路下从 168.41 s 降至 21.42 s（快 7.9 倍）；月均 60,000 次冷拉取少传 95,109.4 GiB（102,122.9 GB），可省跨 AZ 费 1,361.64 USD/month、NAT 费 4,595.53 USD/month 或公网出网费 9,191.06 USD/month[[13]](https://aws.amazon.com/ecr/pricing/)[[14]](https://aws.amazon.com/vpc/pricing/)。
- **惰性加载与节点并发参数均有硬拐点**：FAST '16 Slacker 论文测得拉取占启动耗时 76% 但仅读 6.4% 数据[[22]](https://www.usenix.org/conference/fast16/technical-sessions/presentation/harter)，eStargz / AWS SOCI 在 15% 启动读取下把 1.8 GiB 冷启动压至 7.20 s（快 4.1 倍）[[23]](https://github.com/containerd/stargz-snapshotter)[[24]](https://aws.amazon.com/blogs/containers/under-the-hood-lazy-loading-container-images-with-seekable-oci-and-aws-fargate/)，但读 85% 时反慢至 32.24 s。节点打开并行拉取却漏设 `maxParallelImagePulls`[[6]](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/)[[7]](https://github.com/kubernetes/kubernetes/pull/115220)时，500 节点并发流从 1,500 条放大到 9,000 条，极易击穿内部 Registry 元数据层。

本篇承接 `PLT-05` 的「交付与自依赖」维度，从流水线控制面下沉到制品库与镜像分发数据面。如果制品库挂在受影响故障域、直连公网受限流约束或缺乏横向分发能力，事故期间的自动扩容与应急回滚都会被整批锁死在 `ImagePullBackOff`。本篇聚焦通用微服务与平台 OCI 镜像分发；百 GB 级大模型权重分发与 GPU 预热详见兄弟书 `AI-12`。

![制品分发四层防线把大规模拉取风暴消化在集群本地](assets/06-artifact-registry-image-distribution/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何 500 节点扩容打垮制品库并触发 `ImagePullBackOff`？ | OCI v2 链路、带宽下界、限流临界数、并发流放大 | `calc/06.py`、`crictl`、`curl` |
| 第 2 章 | 如何切断公网直连、防标签漂移并把流量账单压低近九成？ | Pull-Through Cache、`hosts.toml`、Digest、多阶段瘦身 | AWS ECR PTC、Harbor、Buildx |
| 第 3 章 | 千节点规模如何让全员拉完收敛在数十秒且回源降 99%？ | 分片树状 P2P、Dragonfly / Kraken / Spegel 选型与熔断 | Dragonfly、Spegel、`ctr` |
| 第 4 章 | 惰性加载何时反慢于全量？kubelet 并发护栏怎么设？ | eStargz / SOCI 拐点、`maxParallelImagePulls` 护栏 | `soci-snapshotter`、kubelet |
| 第 5 章 | 公网与自建 Registry 停服以及 P2P 死锁在线上如何发生？ | 单区级联自依赖、DB 连接风暴、陈旧 DHT、NAT 限流 | 状态页、连接池上限、Race Dial |
| 第 6 章 | 值班遇大规模拉取故障或季度体检如何按步骤动手？ | 12 项量化阈值、配额头核验、回源告警与应急切换 | `kubectl`、`crictl`、PromQL |

---

## 第 1 章 · 拉取风暴的物理与协议解剖：为什么 500 节点扩容会打垮制品库

日常滚动发布每次只变更 5%–10% 的 Pod，很少暴露分发瓶颈。真正引爆拉取风暴的时刻几乎都发生在最脆弱的窗口：流量激增触发数百台新节点扩容、单可用区故障引发 Pod 跨区重建，或内核补丁驱动节点池集中轮换。此时数百台空缓存节点在同一秒发起冷拉取，把协议交互、出口带宽、限流配额与连接池并发四重压力叠在一起。

### 1.1 OCI Distribution v2 协议链路：一次 `pull` 如何把压力拆向控制面与数据面

OCI Distribution Specification v1.1.1 定义了基于 `/v2/` 路径的 HTTP 分发协议[[1]](https://github.com/opencontainers/distribution-spec/blob/v1.1.1/spec.md)，与 OCI Image Format Specification v1.1.1 的清单、多架构索引及内容寻址文件层配合工作[[2]](https://github.com/opencontainers/image-spec/blob/v1.1.1/spec.md)。一次 `pull` 在底层包含四步控制面与数据面交互：

1. **版本探测与鉴权**：`containerd` 请求 `GET /v2/` 收到 `401 Unauthorized` 与 `WWW-Authenticate` 头后，向鉴权端点换取短期 Bearer Token（如 AWS ECR 静态密码令牌 12 小时过期）。
2. **清单与架构索引解析**：客户端拉取 `GET /v2/<name>/manifests/<reference>`；多架构镜像先取 Image Index 匹配 `os/architecture`，再二次获取目标架构 Image Manifest，拿到配置对象与各层 `sha256` Digest[[2]](https://github.com/opencontainers/image-spec/blob/v1.1.1/spec.md)。
3. **预签名 302 重定向与并发拉取**：客户端对本地缺失层请求 `GET /v2/<name>/blobs/sha256:<digest>`。主流 Registry 鉴权后返回 `HTTP 302` 重定向至 S3 / GCS / OSS 预签名地址，由工作节点直连对象存储下载。
4. **流式校验与本地解压**：`containerd` CRI 默认按 `max_concurrent_downloads = 3` 并发拉取 3 层 Blob[[9]](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)，边验 SHA-256 边流式解压到 OverlayFS；若超过 `image_pull_progress_timeout = '5m0s'` 无进展则主动中止报错[[9]](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)。

![一次 OCI 拉取经鉴权与 302 重定向把流量压向对象存储与 NAT](assets/06-artifact-registry-image-distribution/fig-02.svg)

这条链路把瓶颈分成两半。控制面窄口在鉴权服务与元数据数据库——每个多架构镜像至少触发 3–5 次元数据查询，数据库连接池一旦被洪峰锁死（见第 5.2 节 Quay.io 事故[[26]](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)），即便对象存储完全空闲，所有拉取也会停在 `302` 之前。数据面窄口在对象存储出口、跨 AZ 链路、自建负载均衡器与共享公网 NAT；一旦缓存未命中回源公网，带宽拥塞与 429 限流会同时落下。

### 1.2 带宽守恒算术：500 节点拉取 2 GiB 镜像的 10 Gbps vs 40 Gbps vs P2P 耗时下界

用带宽守恒即可算出单中心 Registry 的物理天花板。以下算例全部由 `calc/06.py` 复算（有效协议利用率 $`\eta = 0.85`$ 与单节点 NVMe 本地解压 $`t_{\text{unpack}} = 12.0\text{ s}`$ 为工程示意参数，理论下界取 $`\eta = 1.0`$、$`t_{\text{unpack}} = 0`$）。

设 $`N = 500`$ 台空缓存节点并发拉取压缩体积 $`S = 2.0\text{ GiB}`$ 的镜像。按 $`1\text{ GiB} = 1024^3 \times 8 / 10^9 \approx 8.5899\text{ Gbit}`$ 换算，总传输量为：

$$V_{\text{total}} = N \cdot S = 500 \times 2.0 = 1{,}000\text{ GiB} \approx 0.977\text{ TiB} = 8{,}589.93\text{ Gbit}$$

出口带宽为 $`B_{\text{reg}}`$（Gbps）的单中心 Registry，理论下界与工程有效耗时分别为：

$$T_{\text{theory}} = \frac{N \cdot S_{\text{gbit}}}{B_{\text{reg}}}, \qquad T_{\text{eff}} = \frac{N \cdot S_{\text{gbit}}}{B_{\text{reg}} \cdot \eta} + t_{\text{unpack}}$$

改用集群内分片树状 P2P（第 3 章展开）时，镜像切为 $`M = 256`$ 个 $`8.0\text{ MiB}`$ 数据片，节点以 10 Gbps 网卡互联并按扇出 $`k`$ 构成深度 $`D = \lceil \log_k(N(k-1)+1) \rceil - 1`$ 的流水线树（500 节点 $`k=2`$ 树深 8 跳，$`k=4`$ 树深 5 跳）。父节点将分配给 P2P 的上行带宽 $`B_{\text{up}}`$ 均分给 $`k`$ 个子节点，含调度建链 $`t_{\text{sched}} = 2.0\text{ s}`$ 与 $`12.0\text{ s}`$ 解压的理论下界与工程耗时为：

$$T_{\text{p2p,theory}} = \frac{k \cdot S_{\text{gbit}}}{B_{\text{up}}} \left(1 + \frac{D - 1}{M}\right), \qquad T_{\text{p2p,eff}} = \frac{k \cdot S_{\text{gbit}}}{B_{\text{up}} \cdot \eta} \left(1 + \frac{D - 1}{M}\right) + t_{\text{sched}} + t_{\text{unpack}}$$

运行 `python3 calc/06.py` 得到 500 节点拉取 2 GiB 镜像的完整对比：

| 分发模式 | 关键参数 | 理论下界 $`T_{\text{theory}}`$ | 工程有效耗时 $`T_{\text{eff}}`$ | 单节点吞吐 / 树深 | 上游回源（削减比） |
|---|---|---:|---:|---:|---:|
| 单中心 Registry（10 Gbps） | $`B_{\text{reg}} = 10\text{ Gbps}`$ | 858.99 s（14.32 min） | 1,022.58 s（17.04 min） | 17.0 Mbps | 1,000 GiB（0.0%） |
| 单中心 Registry（40 Gbps） | $`B_{\text{reg}} = 40\text{ Gbps}`$ | 214.75 s（3.58 min） | 264.65 s（4.41 min） | 68.0 Mbps | 1,000 GiB（0.0%） |
| 单中心 Registry（100 Gbps） | $`B_{\text{reg}} = 100\text{ Gbps}`$ | 85.90 s（1.43 min） | 113.06 s（1.88 min） | 170.0 Mbps | 1,000 GiB（0.0%） |
| P2P 生产限速 2 Gbps（$`k=2`$） | $`B_{\text{up}}=2\text{ Gbps}, M=256`$ | 17.65 s | 34.76 s（0.58 min） | 树深 8 跳 | 6 GiB（-99.4%） |
| P2P 生产限速 4 Gbps（$`k=2`$） | $`B_{\text{up}}=4\text{ Gbps}, M=256`$ | 8.82 s | 24.38 s（0.41 min） | 树深 8 跳 | 6 GiB（-99.4%） |
| P2P 满网卡 10 Gbps（$`k=2`$） | $`B_{\text{up}}=10\text{ Gbps}, M=256`$ | 3.53 s | 18.15 s（0.30 min） | 树深 8 跳 | 6 GiB（-99.4%） |
| P2P 满网卡 10 Gbps（$`k=4`$） | $`B_{\text{up}}=10\text{ Gbps}, M=256`$ | 6.98 s | 22.21 s（0.37 min） | 树深 5 跳 | 6 GiB（-99.4%） |

10 Gbps 出口在 500 节点下把单节点吞吐压低到 17.0 Mbps，17.04 min 的耗时极易因丢包停顿撞上 `containerd` 5 分钟无进度超时；即便扩至 40 Gbps，500 节点仍需 4.41 min，2,000 节点又会回到 17.04 min。而分片 P2P 随节点从 50 扩至 2,000 台呈 $`O(\log N)`$ 增长，耗时仅波动 0.4 s：

| 并发节点数 $`N`$ | 单中心 10 Gbps（工程） | 单中心 40 Gbps（工程） | P2P 2 Gbps 限速 | P2P 10 Gbps 满速 | 树深 $`D`$ | 相对 10G 提速 |
|---:|---:|---:|---:|---:|---:|---:|
| 50 | 113.1 s（1.88 min） | 37.3 s（0.62 min） | 34.5 s（34.53 s） | 18.11 s | 5 跳 | 3.3× |
| 100 | 214.1 s（3.57 min） | 62.5 s（1.04 min） | 34.6 s（34.61 s） | 18.12 s | 6 跳 | 6.2× |
| 250 | 517.3 s（8.62 min） | 138.3 s（2.31 min） | 34.7 s（34.69 s） | 18.14 s | 7 跳 | 14.9× |
| 500 | 1,022.6 s（17.04 min） | 264.6 s（4.41 min） | 34.8 s（34.76 s） | 18.15 s | 8 跳 | 29.4× |
| 1,000 | 2,033.2 s（33.89 min） | 517.3 s（8.62 min） | 34.8 s（34.84 s） | 18.17 s | 9 跳 | 58.4× |
| 2,000 | 4,054.3 s（67.57 min） | 1,022.6 s（17.04 min） | 34.9 s（34.92 s） | 18.18 s | 10 跳 | 116.1× |

![节点增至 2000 台时单中心耗时线性放大，P2P 收敛在 35 秒内](assets/06-artifact-registry-image-distribution/fig-03.svg)

若不做分片流水线（存储转发 $`M = 1`$），500 节点在 2 Gbps 限速下的理论耗时就会从 17.65 s 退化到 137.44 s（满速 10 Gbps 下从 3.53 s 退化到 27.49 s）。切为 256 个 8.0 MiB 分片把树深系数 $`(D-1)/M`$ 压到 2.7%，使 2 Gbps 限速 P2P（仅占网卡 20%）就能以 34.76 s 击败 100 Gbps 单中心（113.06 s）。

### 1.3 公网 Registry 限流算术：共享 NAT 出口与 `ImagePullBackOff` 的临界节点数

比起带宽饱和，更突然的事故是公网拉取配额见底触发 OCI `code-14` `TOOMANYREQUESTS`（`HTTP 429`）[[1]](https://github.com/opencontainers/distribution-spec/blob/v1.1.1/spec.md)。核对 Docker 官方《Docker Hub pull usage and limits》文档（2026 年 12 月）[[3]](https://docs.docker.com/docker-hub/usage/pulls/)：

- **匿名用户**：每 IPv4 地址或每 IPv6 `/64` 网段每 6 小时（21,600 秒）100 次拉取。
- **免费认证（Docker Personal）**：每认证账号每 6 小时 200 次拉取，不随出口 IP 数量倍增。
- **付费订阅（Pro / Team / Business）**：合理使用下不限次；所有层级另受 Docker Hub Usage 文档中跨产品 Abuse Rate Limit（每 IPv4 或 IPv6 `/64` 每分钟数千次请求）约束，超限同样返回 `429`。
- **计次口径**：单架构 Manifest `GET` 计 1 次，多架构按架构计次，`HEAD` 版本探测不计次；余量见响应头 `ratelimit-limit` 与 `ratelimit-remaining`[[3]](https://docs.docker.com/docker-hub/usage/pulls/)。

私有子网集群通常共享 $`G`$ 个 NAT 公网 IP。新节点冷启动需拉起 CNI、日志、监控、网格代理与业务容器，单节点公网镜像数 $`I`$ 常为 3–10 个。扣除 6 小时窗口内 CI 背景消耗 $`R_{\text{bg}}`$ 后，触发首例 `429` 的临界并发节点数为：

$$N_{\text{crit}} = \left\lfloor \frac{Q_{\text{eff}} - R_{\text{bg}}}{I \cdot m_{\text{arch}}} \right\rfloor, \qquad Q_{\text{eff}} = \begin{cases} G \cdot Q, & \text{按出口 IP 计次（匿名）} \\ Q, & \text{按单账号计次（免费认证）} \end{cases}$$

由 `calc/06.py` 算得三种拓扑的临界值：

| 出口与鉴权模式 | 6 小时总额度 | 背景消耗 $`R_{\text{bg}}`$ | 剩余额度 | 1 镜像 | 3 镜像 | 5 镜像 | 8 镜像 | 10 镜像 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 匿名 + 单 NAT IP（$`G=1`$） | 100 | 20 | 80 | 80 台 | 26 台 | 16 台 | 10 台 | 8 台 |
| 匿名 + 3 AZ NAT IP（$`G=3`$） | 300 | 60 | 240 | 240 台 | 80 台 | 48 台 | 30 台 | 24 台 |
| 免费认证 Personal（单账号共享） | 200 | 20 | 180 | 180 台 | 60 台 | 36 台 | 22 台 | 18 台 |

![共享单 NAT 匿名拉取时，每节点 8 镜像第 11 台即触发 429](assets/06-artifact-registry-image-distribution/fig-04.svg)

两个反直觉事实直接浮现：第一，单 NAT 匿名拉 8 个镜像时第 11 台即报 `429`；即便 3 个可用区各配独立 NAT，8 镜像/节点临界值也只有 30 台，一次 50 节点常规扩容就会把后 20 台打入 `ImagePullBackOff`。第二，全集群共用单个免费 Personal 账号（余 180 次）比 3 个匿名 NAT（余 240 次）更早限流，8 镜像下临界值反跌至 22 台（第 23 台报 `429`）。再叠加 Kubernetes 对省略标签或 `:latest` 默认采用 `imagePullPolicy: Always` 的规则[[5]](https://kubernetes.io/docs/concepts/containers/images/)，高频 `CrashLoopBackOff` 会在几分钟内抽干配额。

### 1.4 重试退避与并发流放大：为何拉取失败会把故障转成持续高压

拉取失败后，kubelet 将 Pod 置入 `ImagePullBackOff`，以源码默认初始 10 s 步长（`imageBackOffPeriod = 10s`）按 `10 s → 20 s → 40 s → 80 s → 160 s → 300 s` 指数退避，并在官方文档说明的 300 秒（5 分钟）封顶后持续重试[[5]](https://kubernetes.io/docs/concepts/containers/images/)。由 `calc/06.py` 算得，500 个受阻 Pod 在前 30 秒内（$`t=0,10,30\text{ s}`$）会连续轰出 1,500 次失败请求；封顶后稳态仍保持 1.67 req/s（100 req/min）背景冲击，不断拖慢故障中内部 Registry 的恢复（重试预算控制论分析见 `CTL-07`）。

节点并发乘法同样危险。集群总活跃 Blob 流等于「节点数 × 单节点并行镜像数 × 单镜像并发层数」。kubelet 默认 `serializeImagePulls: true`[[6]](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/)，containerd 默认 `max_concurrent_downloads = 3`[[9]](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)。若仅将 `serializeImagePulls` 改为 `false` 而未设 `maxParallelImagePulls`（默认 `nil` 不设限），500 节点的并发流就会急剧放大：

| kubelet 与 containerd 并发配置 | 并行镜像/节点 | 并发层/镜像 | 单节点流 | 500 节点总流 | 首波元数据突发 |
|---|---:|---:|---:|---:|---:|
| 默认串行（`serializeImagePulls: true`, `dl=3`） | 1 | 3 | 3 | 1,500 | 1,500 req |
| 受控并行（`maxParallelImagePulls: 3`, `dl=3`） | 3 | 3 | 9 | 4,500 | 4,500 req |
| 无界并行（`maxParallelImagePulls: nil`, 6 Pod） | 6 | 3 | 18 | 9,000 | 9,000 req |
| 历史缺陷 `containerd#6054`（26 层, 串行） | 1 | 26 | 26 | 13,000 | 1,500 req |
| 历史缺陷 `containerd#6054` + 3 并行 Pod | 3 | 26 | 78 | 39,000 | 4,500 req |

无界并行把并发流放大 6 倍到 9,000 条；叠加第 5.3 节 `containerd#6109` 修复前的并发失效缺陷[[11]](https://github.com/containerd/containerd/pull/6109)，26 层镜像在 500 节点下可达 13,000–39,000 条并发连接，足以直接打垮缺少连接限流的自建 Registry 前端与元数据数据库。

---

## 第 2 章 · 架构治理基线：内部 Pull-Through Cache、不可变寻址与镜像瘦身算术

压制拉取风暴的起点在于三项高杠杆基线：切断生产节点直连公网 Registry、用不可变内容寻址消除漂移与多余校验，以及在构建阶段把镜像体积压缩近九成。

### 2.1 禁止生产直连公网：区域 Pull-Through Cache 与 containerd `hosts.toml` 透明路由

生产 Pod 直连 `docker.io`、`ghcr.io` 或 `quay.io`，等同把本企业可用性绑定在外部单区 Registry 与公网 NAT 带宽上。2022 年 Kubernetes 将官方镜像域从 `k8s.gcr.io` 迁往多云重定向架构 `registry.k8s.io` 时，Google 与 AWS 各自承诺 300 万美元级别的基础设施捐赠以分担跨云出网带宽，并明确提示严格白名单与生产环境将关键镜像同步至私有 Registry[[8]](https://kubernetes.io/blog/2022/11/28/registry-k8s-io-faster-cheaper-ga/)。

标准解法是在业务同区域部署 Pull-Through Cache（代理缓存仓库），首次拉取受控回源并落盘同区对象存储，后续成百上千次拉取全部在私有网络命中。三大主流方案核对如下：

- **AWS ECR Pull Through Cache**：支持 Docker Hub、GHCR、Quay、`registry.k8s.io`、ACR、GitLab SaaS、Chainguard 与跨账号私有 ECR，需认证上游凭据存放在 AWS Secrets Manager，至少每 24h 校验一次标签更新；同区拉取私有 ECR 免流量费，仅收存储费 0.10 USD/GB-month[[12]](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)[[13]](https://aws.amazon.com/ecr/pricing/)。
- **Google Cloud Artifact Registry Remote Repositories**：作为上游受管代理缓存，首次请求某版本即持久化至同区仓库，隔离上游限流与抖动[[15]](https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-repo)。
- **CNCF Harbor Proxy Cache**：面向自建与多云场景，支持对接 Docker Hub、ECR、GCR、ACR、Quay 与 GHCR；自 v2.1.1 起适配 Docker Hub 限流策略，新建代理项目默认创建 7 天标签留存规则且禁止人工直接 `push`，同步支持扫描与审计[[16]](https://goharbor.io/docs/2.12.0/administration/configure-proxy-cache/)。

![生产节点经 hosts.toml 汇入区域代理缓存，切断公网直连依赖](assets/06-artifact-registry-image-distribution/fig-05.svg)

接入缓存无需批量修改业务 Helm Chart：`containerd` 在 `/etc/containerd/config.toml` 配置 `config_path = '/etc/containerd/certs.d'`[[9]](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)后，可通过 `hosts.toml` 透明重写上游地址，且官方说明更新该目录文件无需重启 `containerd`[[10]](https://github.com/containerd/containerd/blob/main/docs/hosts.md)：

```toml
# /etc/containerd/certs.d/docker.io/hosts.toml
# 省略顶层 server 字段，防止内部缓存异常时静默回退公网 registry-1.docker.io
[host."https://registry-cache.internal.example/v2/dockerhub-proxy"]
  capabilities = ["pull", "resolve"]
  override_path = true
```

去掉公网 `server` 并在出口安全组封禁节点直连 `registry-1.docker.io`，可杜绝「平时走缓存、故障时悄然穿透打爆公网 NAT」的隐性退化。对 CNI、CoreDNS、Ingress、Pause 等 Tier-0 核心镜像，则在 CI 侧用 `skopeo copy --all` 或 Harbor Replication 主动双写至两个物理隔离区域，彻底摆脱被动缓存过期风险（衔接 `PLT-20` 区域冷启动）。

### 2.2 不可变内容寻址（Digest `@sha256:...`）与标签漂移防线

OCI Image Spec 将清单、配置与层定义为基于 SHA-256 的内容寻址对象[[2]](https://github.com/opencontainers/image-spec/blob/v1.1.1/spec.md)，而 `:latest`、`:1.24` 只是可变指针。Kubernetes 文档明确指出 Digest 唯一标识镜像版本，避免标签覆写导致同集群运行不一致代码[[5]](https://kubernetes.io/docs/concepts/containers/images/)。依赖可变标签会同时诱发三类问题：

- **扩容漂移**：白天发布的旧 Pod 与晚间扩容的新 Pod 拉到被重跑覆盖的同名标签，同一 ReplicaSet 悄然分裂为两套二进制。
- **回滚失效**：目标回滚标签被覆盖或被 GC 清理，导致紧急回滚触发 `ImagePullBackOff`。
- **多余校验风暴**：`:latest` 默认 `imagePullPolicy: Always`，每次容器重启都触发远端校验；改为 `registry.internal/team/app:v2.3.1@sha256:9f86d0...` 与 `IfNotPresent` 后，本地已存在的 Digest 零网络请求直接启动[[5]](https://kubernetes.io/docs/concepts/containers/images/)。

配套需在制品库开启 Tag Immutability（禁止覆盖生产语义版本标签）与基于「集群在线 Digest 白名单 + 最近 N 个版本」的留存策略，防垃圾回收误删正在运行或待回滚镜像（镜像签名与 SBOM 验签详见 `SEC-16`）。

### 2.3 镜像分层瘦身与经济性算术：1.8 GiB 到 220 MiB 的延迟与月度账单对照

把 1.8 GiB 臃肿镜像塞进高速网络，本质是在反复传输编译工具链、包管理缓存与无用系统库。Docker 多阶段构建在单一 `Dockerfile` 中声明多个 `FROM` 阶段，仅用 `COPY --from` 将最终产物拷入无 shell / 无包管理器的精简运行时基底[[4]](https://docs.docker.com/build/building/multi-stage/)，并遵循「低频变动层在下、高频代码在最顶层」以最大化集群层复用：

```dockerfile
# syntax=docker/dockerfile:1.7
FROM golang:1.23-bookworm AS builder
WORKDIR /src
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY . .
RUN --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
    go build -trimpath -ldflags="-s -w" -o /out/ordersvc ./cmd/ordersvc

FROM gcr.io/distroless/static-debian12:nonroot@sha256:REPLACE_WITH_PINNED_DIGEST
COPY --from=builder /out/ordersvc /ordersvc
USER nonroot:nonroot
ENTRYPOINT ["/ordersvc"]
```

在 `calc/06.py`（模型 2）中，对比 1.8 GiB（1,843.2 MiB）未优化镜像与 220 MiB（0.2148 GiB）瘦身镜像（体积减 88.1%、缩小 8.38 倍）。单节点计算取 1.5 s 鉴权 RTT、150 MiB/s 解压吞吐（示意参数），考察 1.0 Gbps 与 100 Mbps 两种带宽；月度账单按 200 服务、月均 60,000 次冷拉取、10,000 留存标签（40% 独立层体积）及 2026 年 12 月核对的 AWS 官方定价计算：ECR 存储 `$0.10/GB-month`[[13]](https://aws.amazon.com/ecr/pricing/)、NAT 网关数据处理 `$0.045/GB`[[14]](https://aws.amazon.com/vpc/pricing/)、公网出网 `$0.09/GB`[[13]](https://aws.amazon.com/ecr/pricing/)、3-AZ 跨区双边传输 `$0.02/GB`（2/3 流量跨 AZ，按 $`1\text{ GiB} = 1.07374\text{ GB}`$ 换算）：

| 评估维度 | 臃肿（1.8 GiB / 1,843.2 MiB） | 瘦身（220 MiB / 0.2148 GiB） | 改善 / 月省 | 年省 |
|---|---:|---:|---:|---:|
| 单节点扩容（1.0 Gbps） | 29.25 s（拉 15.46 s + 解 12.29 s） | 4.81 s（拉 1.85 s + 解 1.47 s） | 快 6.1 倍 | — |
| 拥塞扩容（100 Mbps） | 168.41 s（拉 154.62 s + 解 12.29 s） | 21.42 s（拉 18.45 s + 解 1.47 s） | 快 7.9 倍 | — |
| 月均拉取流量（60,000 次） | 108,000.0 GiB（115,964.1 GB） | 12,890.6 GiB（13,841.2 GB） | -88.1%（省 95,109.4 GiB） | 省 1.09 PiB（1.23 PB） |
| 3-AZ 跨区（`$0.02/GB` × 2/3） | 1,546.19 USD/month | 184.55 USD/month | 省 1,361.64 USD/month | 16,339.67 USD |
| NAT 网关（`$0.045/GB`） | 5,218.39 USD/month | 622.85 USD/month | 省 4,595.53 USD/month | 55,146.37 USD |
| 公网出网（`$0.09/GB`） | 10,436.77 USD/month | 1,245.71 USD/month | 省 9,191.06 USD/month | 110,292.75 USD |
| ECR 存储（`$0.10/GB`，10,000 标签） | 773.09 USD/month（7,730.9 GB） | 92.27 USD/month（922.7 GB） | 省 680.82 USD/month | 8,169.84 USD |

![镜像从 1.8 GiB 瘦身到 220 MiB，月省最高 9,191 USD](assets/06-artifact-registry-image-distribution/fig-06.svg)

经 NAT 直连公网拉取 1.8 GiB 镜像时，仅 NAT 数据处理费就达 5,218.39 USD/month，远超私有 ECR 自身存储费（773.09 USD/month）。将同区 ECR Pull-Through Cache（配合 S3 VPC Gateway Endpoint 绕过 NAT 下载层对象，以及 ECR Interface Endpoint 承接私网 API）与瘦身至 220 MiB 组合落地后，公网与 NAT 镜像层流量费归零、存储费降至 92.27 USD/month、扩容延迟缩至 4.81 s，同时收割可靠性、延迟与 FinOps 三重收益（云网络成本全貌见 `PLT-16`）。

---

## 第 3 章 · 横向卸压：P2P 镜像分发的架构选型、树深控制与降级熔断

瘦身与区域缓存解决中小集群大部分拉取痛点，但面对大型 JVM/Python/工具链镜像，或 500–2,000 节点整池重建时，单桶前缀限速、AZ 交换机收敛比与缓存代理网卡仍会在数秒内被打满。此时需把星型中心拉取转为集群内多对多 P2P 树状共享。

### 3.1 分片调度与带宽治理：为什么树深、扇出与限速决定 P2P 线上成败

第 1.2 节算例表明，把 2 GiB 镜像切为 256 片 × 8.0 MiB 并按二叉树（$`k = 2`$）流水线分发，500 节点全员拉完可从 17.04 min 降至 34.76 s，3 个种子回源仅 6 GiB（卸压 99.4%）。线上平稳运行 P2P 需守住四条工程红线：

1. **单节点 P2P 上行限速**：在 10 Gbps 网卡上，未限速的 P2P 突发转发会拉爆同机业务 RPC P99。将上行封顶在 2 Gbps（20% 网卡带宽），500 节点全员耗时仅比 10 Gbps 满速多 16.61 s（34.76 s vs 18.15 s），却保护了业务队列。
2. **扇出 $`k`$ 宁小勿大**：对比 $`k = 2`$ 与 $`k = 4`$，后者虽把树深从 8 跳压到 5 跳，但父节点需把上行均分给 4 个子节点，反而使理论耗时从 3.53 s 增至 6.98 s（工程耗时 22.21 s vs 18.15 s）。数据中心低时延网络下，高分片数 $`M`$ 配小扇出 $`k = 2`$ 优于压扁树深。
3. **机架 / AZ 亲和调度**：调度器优先在同一 AZ 与同 ToR 机架内匹配父子节点，避免跨 AZ 产生 `$0.02/GB` 流量费与 Spine 链路微突发。
4. **私有镜像鉴权透传**：多租户集群共享 P2P 缓存前，需校验上游轻量 `HEAD` 鉴权许可或按租户隔离调度域，防止无权命名空间从本地 Peer 拉走私有镜像层。

### 3.2 三类主流 P2P 方案深度对比：CNCF Dragonfly、Uber Kraken 与 Spegel

开源生态沉淀出三种定位分明的 P2P 路线，选型取决于集群规模、运维人力与是否接受独立控制面：

![三类 P2P 分发方案在控制面复杂度与无状态部署上各有取舍](assets/06-artifact-registry-image-distribution/fig-07.svg)

- **CNCF Dragonfly**：阿里巴巴于 2017 年 11 月开源，2018 年 10 月入 CNCF Sandbox，2020 年 4 月晋升 Incubation，2026 年 1 月 14 日由 CNCF 宣布毕业（Graduated）[[17]](https://www.cncf.io/announcements/2026/01/14/cloud-native-computing-foundation-announces-dragonflys-graduation/)。官方毕业公告披露其在蚂蚁集团、阿里巴巴、Datadog、滴滴、快手等生产环境中支撑每日数千万次容器启动，最高节省 90% 存储带宽并将启动时间从分钟级压至秒级，同时扩展至 AI 模型权重分发与镜像布局优化（子项目 Nydus 于 2020 年 1 月开源）[[17]](https://www.cncf.io/announcements/2026/01/14/cloud-native-computing-foundation-announces-dragonflys-graduation/)。架构包含 Manager、Scheduler、Seed Peer 与宿主机 `dfdaemon`，精细调度能力强，代价是需独立运维高可用控制面与数据库。
- **Uber Kraken**：Uber 开源的 P2P 驱动 Docker Registry，面向大规模混合云多数据中心异步复制与高速分发[[18]](https://github.com/uber/kraken)。它由可插拔存储后端（S3、HDFS 或上游 Registry）的 Origin 种子、把节点编织成高连通伪随机正则图的 Tracker 及主机 Agent 组成[[18]](https://github.com/uber/kraken)，适合自建超大规模专有 Registry 的团队，在云托管 ECR/GAR 体系下替换门槛偏高。
- **Spegel**：官方定位为「无状态、集群本地的 OCI Registry Mirror」[[19]](https://github.com/spegel-org/spegel)。它仅以 Kubernetes DaemonSet 运行，通过 DHT 彼此宣告各节点 `containerd` 内容库中已有的镜像层，零独立控制面数据库、零额外磁盘缓存，集群内未命中时自动回退上游 Registry[[19]](https://github.com/spegel-org/spegel)。部署前提是节点保持 `discard_unpacked_layers = false`（`containerd` 当前 CRI 默认即为 `false`[[9]](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)，精简节点镜像启用前需逐池复核）。

| 对比维度 | CNCF Dragonfly | Uber Kraken | Spegel |
|---|---|---|---|
| 控制面依赖 | Manager + Scheduler + DB + Seed Peer | Origin + Tracker + Proxy + Agent | 无中心控制面（DaemonSet + DHT） |
| 磁盘缓存 | 独立 Seed / Peer 缓存盘 | Agent 本地分片缓存 | 零额外磁盘（复用 containerd 内容库） |
| 调度粒度 | Piece 级动态调度 + 主机限速 | Piece 级伪随机正则图 | 完整 OCI Layer 级流式镜像代理 |
| 懒加载协同 | 原生集成 Nydus 块级懒加载 | 不内置懒加载 | 透明兼容标准 OCI / SOCI / eStargz |
| 动态扩容风险 | Scheduler 选主与 Seed 容灾 | Tracker 收敛与自建维护 | 陈旧 DHT IP 拨号超时（需 v0.7+ 修复） |
| 适用场景 | >500 节点、多集群或含重型镜像 | 自建混合云专有 Registry | 50–500 节点标准云托管 K8s 快速落地 |

### 3.3 P2P 故障域隔离与熔断回退：不让加速层变成新单点

最危险的反模式是把 P2P 放在拉取硬依赖链上，加速组件自身异常反而锁死全集群拉取（见第 5.3 节 `spegel#1159`[[20]](https://github.com/spegel-org/spegel/issues/1159)）。健全接入需要三层熔断：

1. **短超时竞速拨号跳过死 Peer**：弹性缩容后旧节点 IP 可能在 DHT 短暂残留；客户端对候选 Peer 采用 1–2 s 短超时与并发竞速拨号（Race Dials），避免把 `containerd` 拖入 5 分钟进度超时僵死[[21]](https://github.com/spegel-org/spegel/pull/1227)。
2. **`hosts.toml` 顺序降级链**：在 `hosts.toml` 中将本地 P2P 排在首位、同区 Pull-Through Cache 排在次位[[10]](https://github.com/containerd/containerd/blob/main/docs/hosts.md)；本地 P2P 崩溃或返回 5xx 时毫秒级降级直连区域缓存。
3. **优雅退网与回源限流**：节点 `drain` 前经 `preStop` 主动从 DHT / Scheduler 注销记录；区域缓存入口同步配置分级限流，防止 P2P 集体失效时全量直连冲垮缓存节点。

---

## 第 4 章 · 节点运行时优化：惰性按需加载的拐点算术与 kubelet 并发护栏

镜像高速送达节点后，启动延迟的最后两道关口在节点内部：单线程 gzip 全量解压写入 OverlayFS，以及多 Pod 争抢节点磁盘与网卡。

### 4.1 惰性加载（eStargz vs SOCI）的机制差异与 80% 读取率反转拐点

2016 年 Tyler Harter 等人在 USENIX FAST '16 发表的《Slacker: Fast Distribution with Lazy Docker Containers》评估了 57 个容器化应用，证实拉取镜像占启动耗时的 76%，但启动过程仅读取其中 6.4% 的数据[[22]](https://www.usenix.org/conference/fast16/technical-sessions/presentation/harter)。据此演化出两条主流 `containerd` Snapshotter 按需加载路线，均通过 FUSE 挂载远端层并在进程缺页时发起 HTTP Range 按块抓取：

- **eStargz（`containerd/stargz-snapshotter`）**：提出与 OCI/Docker 兼容的 eStargz 格式，在保留 gzip 兼容前提下重组层内文件 chunk 并在层尾嵌入目录索引，客户端按需抓取必要 chunk，旧运行时仍可全量解压[[23]](https://github.com/containerd/stargz-snapshotter)。代价是构建期需转换镜像格式，改变原镜像 Digest。
- **AWS SOCI（Seekable OCI，`awslabs/soci-snapshotter`）**：不修改原镜像一字节。`soci create` 为每层生成独立 `zTOC`（含文件名偏移 TOC 与 gzip 随机解压检查点 `zInfo`），作为独立 OCI Index / Referrer 制品推送到 Registry，原镜像 Digest 与签名完好无损[[24]](https://aws.amazon.com/blogs/containers/under-the-hood-lazy-loading-container-images-with-seekable-oci-and-aws-fargate/)。启动时仅先拉取 SOCI Index 与 `zTOC` 并挂载 FUSE 立即启动进程，同时后台异步将完整镜像回填到本地存储[[24]](https://aws.amazon.com/blogs/containers/under-the-hood-lazy-loading-container-images-with-seekable-oci-and-aws-fargate/)。

然而惰性加载并非无条件提速。在 `calc/06.py`（模型 2）中，将 1.8 GiB 镜像分别置于 15% 低启动读取（276.5 MiB、30 次 Range 请求 × 45 ms RTT + 1.2 s FUSE/zTOC 初始化，示意参数）与 85% 高启动读取（260 次随机 Range 请求）下对比全量与瘦身基线：

| 加载方式（1.0 Gbps 带宽） | 启动前拉取 | 传输 + Range 耗时 | 解压 / 初始化 | 鉴权 RTT | 可启动总耗时 | 相对 1.8 GiB 全量 |
|---|---:|---:|---:|---:|---:|---:|
| 瘦身 220 MiB（全量） | 220.0 MiB | 1.85 s | 1.47 s | 1.50 s | 4.81 s | 快 6.1 倍（最优） |
| SOCI / eStargz（读 15%） | 276.5 MiB | 3.67 s（30 次 Range） | 0.83 s + 1.20 s FUSE | 1.50 s | 7.20 s | 快 4.1 倍 |
| 原始 1.8 GiB（全量） | 1,843.2 MiB | 15.46 s | 12.29 s | 1.50 s | 29.25 s | 1.0×（基线） |
| SOCI / eStargz（读 85%） | 1,566.7 MiB | 24.84 s（260 次 Range） | 4.70 s + 1.20 s FUSE | 1.50 s | 32.24 s | 慢 10.2%（反超） |

![惰性加载在启动读 15% 时快 4.1 倍，读 85% 时反慢于全量](assets/06-artifact-registry-image-distribution/fig-08.svg)

在 100 Mbps 拥塞链路上，读 15% 的懒加载将耗时从 168.41 s 压至 28.07 s（快 6.0 倍），仍略慢于 220 MiB 瘦身的 21.42 s。决策边界因此清晰：凡能瘦身至 300 MiB 以下的通用微服务优先瘦身；大于 1 GiB 且启动读取率低于 75%–80% 的重型基底适合 SOCI / eStargz；启动顺序读完 >80% 内容的负载应改用 P2P 或 Parallel Pull 并行分块全量拉取。此外，FUSE 按需读取在后台回填完成前持续依赖远端可读与 CRI 凭据有效，长生命周期容器需保证凭据自动刷新与后台全量预取（底层 OverlayFS 与 Snapshotter 详见 `SYS-12`）。

### 4.2 kubelet 与 containerd 并发护栏：精确配置 `maxParallelImagePulls` 与压缩解压预算

协调好 kubelet 与 `containerd` 两级开关，才能既消除「大镜像堵死小镜像」的队头阻塞，又不把并发流放大失控：

- **kubelet 侧**：`serializeImagePulls` 默认 `true`（节点逐个串行拉镜像）[[6]](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/)。2023 年 3 月 2 日合入的 `kubernetes/kubernetes#115220`（作者 `ruiwen-zhao`，对应 KEP-3673，v1.27 引入）新增 `maxParallelImagePulls`，仅在 `serializeImagePulls: false` 时生效，设为 `nil` 表示不设限[[6]](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/)[[7]](https://github.com/kubernetes/kubernetes/pull/115220)。生产推荐 `serializeImagePulls: false` 配 `maxParallelImagePulls: 2` 或 `3`，将 500 节点总并发流严控在 3,000–4,500 条以内。
- **containerd 侧**：默认 `max_concurrent_downloads = 3`、`discard_unpacked_layers = false`、`image_pull_progress_timeout = '5m0s'`[[9]](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)。自建 Harbor 后端偏紧时保留 `3` 或下调为 `2`；启用 Spegel 保持 `discard_unpacked_layers = false` 时，镜像同时占用压缩 Blob 与解压快照约 2.5–3 倍磁盘空间，需给 `/var/lib/containerd` 留足容量并关注 kubelet `imageGCHighThresholdPercent`（默认 85%）与 `imageGCLowThresholdPercent`（默认 80%），防止频繁 GC 把热基础层清掉诱发持续冷拉。

生产节点推荐配置基线如下（含 kubelet 默认请求令牌桶 `registryPullQPS: 5`、`registryBurst: 10`）：

```yaml
# KubeletConfiguration (kubelet.config.k8s.io/v1beta1)
apiVersion: kubelet.config.k8s.io/v1beta1
kind: KubeletConfiguration
serializeImagePulls: false
maxParallelImagePulls: 3
registryPullQPS: 5
registryBurst: 10
imageGCHighThresholdPercent: 80
imageGCLowThresholdPercent: 65
```

```toml
# /etc/containerd/config.toml (containerd 2.x CRI 片段)
[plugins.'io.containerd.cri.v1.images']
  snapshotter = 'overlayfs'
  discard_unpacked_layers = false
  max_concurrent_downloads = 3
  image_pull_progress_timeout = '5m0s'

[plugins.'io.containerd.cri.v1.images'.registry]
  config_path = '/etc/containerd/certs.d'
```

---

## 第 5 章 · 典型故障与公开事故：公网级联停服、元数据锁死与 P2P 僵死

以下对照两起一手公开事故、两组经 GitHub API 核实的开源社区缺陷调查，以及一组按机制构造的示意风暴推演，还原制品分发脆弱点如何在线上串联引爆。

### 5.1 【公开事故】Docker Hub 2025 年 10 月 20 日跨区级联中断（约 12 小时）：直连单区公网 Registry 的全域自依赖

2025 年 10 月 24 日，Docker 官方发布一手报告《Docker Hub Incident Report – October 20, 2025》（作者 Tushar Jain），披露了 2025 年 10 月 20 日 AWS `US-East-1` 大范围底层故障（波及 DynamoDB、EC2、Network Load Balancer 等核心服务）引发 Docker Hub、Hardened Images、Scout、Build Cloud、Automated Builds 与 Testcontainers Cloud 级联中断的完整时间线[[25]](https://www.docker.com/blog/docker-hub-incident-report-october-20-2025/)：

- **2025-10-20 06:48 UTC**：AWS DynamoDB 与 EC2 API 开始报错，Docker Hub 及关联服务失败率上升并降级。
- **2025-10-20 08:01 UTC**：上述受影响 Docker 服务进入完全中断，全球直连 `docker.io` 的 CI/CD 与新扩容节点同步停摆。
- **2025-10-20 09:40 UTC**：AWS DynamoDB 启动恢复，Docker Hub 与 Hardened Images 开始部分恢复，错误率降至 20% 以下。
- **2025-10-20 18:52 UTC**：Docker Hub 与 Scout 完全恢复（从 06:48 计历时约 12 小时）；Build Cloud 与 Testcontainers Cloud 当时错误率仍约 50%。
- **2025-10-21 09:42 UTC**：全部受影响服务完成全线恢复[[25]](https://www.docker.com/blog/docker-hub-incident-report-october-20-2025/)。

![AWS 单区故障引发 Docker Hub 12 小时级联中断](assets/06-artifact-registry-image-distribution/fig-09.svg)

Docker 官方事后将两项措施置顶：一是扩展缓存层（Caching Strategies）以缩小上游故障爆炸半径；二是推进多区域韧性改造（Multi-region Resilience），优先为镜像拉取读路径提供区域冗余[[25]](https://www.docker.com/blog/docker-hub-incident-report-october-20-2025/)。对使用方而言，这起 12 小时中断揭示了隐蔽的跨云单点耦合——即便业务完全运行在其他区域或另一家云厂商上，只要运行时未切断对 `docker.io` 的直连，外部单区故障仍会直接锁死扩容与发布。提前落地第 2.1 节的区域 Pull-Through Cache 与 Tier-0 镜像私有双写，是把外部长时中断降格为无感知告警的根本解法。

### 5.2 【公开事故】Red Hat Quay.io 2020 年 5 月数据库连接风暴停服：元数据层无连接上限打垮拉取面

2020 年 8 月 7 日，Red Hat 发布一手复盘《About the Quay.io Outage: Post Mortem》（作者 Bill Dettelback，Quay / OpenShift 资深工程经理），解剖了自建与托管 OCI Registry 内部最典型的有状态窄口：对象存储完好，但元数据数据库被连接风暴彻底锁死[[26]](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)。

事故先后出现三次波峰：2020 年 5 月 19 日美东清晨 `quay.io` 首次大面积停服，推送失败、拉取间歇中断，首要表象是数万个并发数据库连接将后端 AWS RDS MySQL 锁死；5 月 28 日正午前同一症状复发，重启 RDS 与 Quay Pod 均未立即缓解；团队随后加装最大客户端连接数硬上限与分路径观测面板，6 月 9 日上午连接数再度冲高时，硬上限拦住了数据库锁死，仅出现约 30 分钟变慢而零停服，完整捕获了根因流量[[26]](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)。

根因链条对自建 Harbor / Registry 极具警示：Quay 使用 Python `gunicorn` + `gevent` 协程模型处理 API 与 Registry 请求，并沿用了默认数据库连接配置。常态下 Quay 维持约 5,000 req/s 与相近连接数，处于 RDS 承受范围内；但高开销接口（如列出仓库全部包、返回包内全部 Blob 且在每次读取调用外部 `tar` 进程）遭遇洪峰时，海量 Pod 内的 `gevent` 协程把总连接数推至数万级，锁死 MySQL[[26]](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)。事后整改围绕设定数据库最大连接封顶、重构低效 SQL、移除外部 `tar` 调用与强化缓存展开。这直接印证：Registry 高可用不能只扩无状态前端 Pod，还需同步约束单 Pod 数据库连接池上限（配合 PgBouncer 与只读副本），防止前端扩容反变成压垮数据库的放大器。

### 5.3 【公开事件·审计报告】Spegel 陈旧 DHT 致 `ImagePullBackOff`（#1159 / PR #1227）与 containerd 并发失控（#6109）

以下两组开源社区缺陷调查均经 GitHub API 核实 `state`、`merged` 状态、作者与合入日期：

- **Spegel v0.6.0 动态节点扩缩容与升级期陈旧 DHT 挂死（2026 年 1 月—4 月）**：2026 年 1 月 7 日，`Starttoaster` 提交 `spegel-org/spegel#1159`（《Image pull backoff until Spegel restart》，2026 年 4 月 18 日关闭）[[20]](https://github.com/spegel-org/spegel/issues/1159)，报告 Amazon EKS 从 v1.33 升至 v1.34.2（containerd v2）后 Pod 卡在 `ImagePullBackOff` 直至重启 Spegel DaemonSet。多位 EKS 与 AKS 动态扩缩容用户复现了同一机制：旧节点下线后动态 Pod IP 仍留在 DHT 中，新节点拨号已消失 Peer IP 时缺少严格超时控制，长悬停最终触发上层取消而非快速回退上游[[20]](https://github.com/spegel-org/spegel/issues/1159)。维护者 `phillebaba` 关闭了未合入的试探补丁，转而合入系统修复，核心包括 `spegel-org/spegel#1227`（《Race dials when making mirror requests》，`state=closed`、`merged=True`，合入日期 `2026-03-01`）以并发竞速拨号快速越过死节点[[21]](https://github.com/spegel-org/spegel/pull/1227)，辅以 TTL 校验与 Peer ID 持久化补丁。凡在高频轮换节点池部署 P2P，需先在预发实测 Peer 失联时的秒级超时与自动回退。
- **containerd `MaxConcurrentDownloads` 开启 `Unpack` 时静默失效（#6054 / PR #6109）**：2021 年 10 月，`timchenxiaoyu` 报告 `#6054` 并提交修复 PR `containerd/containerd#6109`（《fix #6054 MaxConcurrentDownloads is not effect when Unpack is true》，`state=closed`、`merged=True`，合入日期 `2021-10-19`）[[11]](https://github.com/containerd/containerd/pull/6109)。用户在 `MaxConcurrentDownloads = 3` 下拉取 26 层镜像，却因 `Unpack=true` 路径绕过并发信号量同时拉起 26 个下载协程。按第 1.4 节算术，500 节点下会把并发流从 1,500 条放大到 13,000 条（叠加 3 并行达 39,000 条）。配置完并发护栏后，仍需在压测时用 Registry 连接数与 `ss -tan` 实测验证生效。

### 5.4 【示意】500 节点跨 AZ 紧急扩容叠加共享 NAT 限流与无界并发的级联风暴推演

以下为按机制构造的示意场景，数字为算例。

设某线上电商集群跨 3 AZ 运行 200 个微服务，经 1 个共享公网 NAT 匿名拉取外部基础镜像，主镜像未瘦身（1.8 GiB，另含 7 个公网 Sidecar / DaemonSet 镜像，单节点共 8 镜像），自建内部单中心 Registry 出口 10 Gbps，且节点配置为 `serializeImagePulls: false` 但未设 `maxParallelImagePulls`。大促峰值触发 500 台零缓存新节点在 90 秒内同时就绪：

1. **T+0 s 至 T+30 s（公网限流击穿）**：6 小时窗口内已有 20 次 CI 消耗，单 NAT 仅余 80 次额度；第 10 台节点用尽额度，第 11 台起 490 台节点全部收到 `HTTP 429` 跌入 `ImagePullBackOff`，前 30 秒初期重试再轰出约 1,500 次失败请求。
2. **T+30 s 至 T+18 min（内部带宽与连接双饱和）**：紧急将公网基础镜像切入内部缓存后，500 节点按无界并行（6 Pod × 3 层 = 18 流/节点）向 10 Gbps 单中心轰出 9,000 条并发 Blob 流与 9,000 次首波元数据查询。按 2.0 GiB 级镜像算，1,000 GiB 总流量把单节点吞吐压到 17.0 Mbps、全员耗时 17.04 min；大量连接因排队撞上 5 分钟 `image_pull_progress_timeout` 半途作废重拉，扩容节点迟迟无法接流。若月累计 60,000 次冷拉取，1.8 GiB 镜像经 NAT 的处理费高达 5,218.39 USD/month。

套入本篇四层防线后链条彻底切断：公网基础镜像进入同区 Pull-Through Cache 并用 `@sha256` 锁定，公网 `429` 与 NAT 费归零；业务镜像瘦身至 220 MiB，单节点冷启动缩至 4.81 s；`maxParallelImagePulls: 3` 将 500 节点流数锁在 4,500 条内；叠加 2 Gbps 限速分片 P2P 后，即便面对 2.0 GiB 重型镜像，500 节点也在 34.76 s 内全员拉完且回源仅 6 GiB（卸压 99.4%）。

---

## 第 6 章 · Runbook：制品库高可用体检、拉取风暴应急处置与 P2P 巡检

值班排查大规模 `ImagePullBackOff` 或季度体检时按以下 12 项逐条执行，算例复算统一运行 `python3 calc/06.py`。

- [ ] **盘点生产集群公网直连与可变标签暴露面**：执行 `kubectl get pods -A -o jsonpath='{range .items[*]}{range .spec.containers[*]}{.image}{"\n"}{end}{end}' | sort | uniq -c | sort -rn | head -n 40`。阈值：生产命名空间直连 `docker.io` / `ghcr.io` / `quay.io` 超过 0%，或核心负载使用 `:latest` 且未锁定 `@sha256:` Digest 的列为 P1，限期迁入区域 Pull-Through Cache 并开启标签不可变。
- [ ] **核验 `containerd` `hosts.toml` 路由与切断公网静默回退**：抽样节点执行 `grep -rn "config_path" /etc/containerd/config.toml` 与 `cat /etc/containerd/certs.d/docker.io/hosts.toml`。阈值：`config_path` 未指向 `/etc/containerd/certs.d` 或保留公网 `server = "https://registry-1.docker.io"` 回退的，经 DaemonSet 下发无重启配置修正并配合安全组拦截直连。
- [ ] **用零计次 `HEAD` 探测上游 Docker Hub 剩余配额**：在代理出口机执行 `TOKEN=$(curl -s "https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/alpine:pull" | jq -r .token) && curl -sI -H "Authorization: Bearer $TOKEN" https://registry-1.docker.io/v2/library/alpine/manifests/latest | grep -i ratelimit`。阈值：`ratelimit-remaining` 低于总额 20%（匿名 <20、Personal <40）立即告警并追查绕过缓存的直连客户端或共享免费账号。
- [ ] **复算集群最大扩容波次的拉取耗时与限流临界数**：结合最大单波扩容节点数、Top-5 镜像体积与区域出口带宽，运行 `python3 calc/06.py`。阈值：估算全员拉完超过 180 s 或逼近 `image_pull_progress_timeout`（300 s）时，立项接入分片 P2P 或推进镜像瘦身。
- [ ] **审计高频镜像体积红线与多阶段构建覆盖率**：对生产 Top-20 镜像执行 `crictl images --digests` 或查仓库 API 压缩体积与层数。阈值：通用微服务（非 AI 权重）压缩体积超过 500 MiB 或层数超过 15 层纳入瘦身整改，目标压至 250 MiB 以内并清理包管理缓存层。
- [ ] **核查 kubelet 与 `containerd` 并发护栏与内容库开关**：抽检 `kubectl get --raw /api/v1/nodes/<NODE>/proxy/configz | jq '.kubeletconfig | {serializeImagePulls, maxParallelImagePulls, registryPullQPS, registryBurst, imageGCHighThresholdPercent, imageGCLowThresholdPercent}'` 与 `/etc/containerd/config.toml`。阈值：`serializeImagePulls=false` 且 `maxParallelImagePulls=null` 属高危，立即补为 `2`–`3`；启用 Spegel 的节点若 `discard_unpacked_layers=true` 立即改为 `false` 并核对 `/var/lib/containerd` 容量。
- [ ] **检查自建 Registry（Harbor / Quay）元数据连接池与只读分流**：核对 Registry Pod 副本数 × 单 Pod 最大 DB 连接数是否低于 DB `max_connections` 的 70%，监控 `rate(registry_http_requests_total{code=~"429|5.."}[5m])`。阈值：DB 活跃连接超 70% 或 `5xx`/`429` 错误率超 0.5% 持续 2 分钟，立即限流降级、暂停非紧急 CI 推送并扩容只读副本与 Redis。
- [ ] **审计区域 Pull-Through Cache 命中率与 NAT 镜像流量**：统计仓库 `cache_hit_ratio` 并查 AWS VPC Flow Logs 中发往公网 Registry 443 端口的字节量。阈值：稳态命中率低于 95% 检查留存策略（默认 7 天）是否过短或标签未固定；NAT 日镜像流量超过 50 GiB/day 立即定位逃逸负载，并核验同区 S3 VPC Gateway Endpoint 与 ECR Interface Endpoint 配置。
- [ ] **演练 P2P 失效自动回退与陈旧 Peer 驱逐**：在预发环境停掉单节点 P2P DaemonSet 并强杀持有热镜像的节点，观测新 Pod 是否在 5 s 内跳过死 Peer 回退区域缓存。阈值：出现 `context canceled` 或拨号卡顿超 10 s 时，核验 Spegel 是否包含 `PR #1227` 竞速拨号修复，或在 `hosts.toml` 临时摘除 P2P 端点。
- [ ] **实测 SOCI / eStargz 启动读取率拐点**：为 >1 GiB 镜像生成 SOCI Index（`soci create`）前，用 `soci-snapshotter` 指标与 FUSE 日志统计启动至 Ready 的字节读取占比与 Range 次数。阈值：读取率低于 50% 且延迟明显下降时推广；高于 75%–80% 或出现冷文件读超时时改用 P2P 或 Parallel Pull。
- [ ] **核验 Tier-0 系统镜像跨区主动双写与离线冷启动能力**：核对 CNI、CoreDNS、kube-proxy、CSI、Ingress 与 Pause 镜像清单是否全部经 `skopeo copy --all` 主动同步至两个独立区域私有仓库。阈值：任一 Tier-0 镜像仅存单区或依赖公网被动回源的，48 小时内补齐双写。
- [ ] **全集群突发 `ImagePullBackOff` 5 分钟应急止血**：执行 `kubectl get events -A --field-selector reason=Failed --sort-by=.lastTimestamp | grep -iE "pull|429|timeout|unauthorized" | tail -n 30` 分流处置——见 `429` / `toomanyrequests` 时经白名单中转机 `skopeo copy` 灌入内部仓；见 `401` / `unauthorized` 核查 ECR 12h Token 或 IRSA 刷新；见指向本地 P2P 端口的 `i/o timeout` / `context canceled` 立即通过 DaemonSet 去掉 `hosts.toml` P2P 首选行直连区域缓存，同时暂缓非核心扩容与 CI 推送。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇交付控制面韧性：[PLT-05｜交付与自依赖｜CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上](./05-cicd-pipeline-resilience.md)
- 下一篇大规模 GitOps 协调：[PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
- 上游镜像工厂与不可变基底：[PLT-04｜声明式底座｜不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡](./04-immutable-infra-image-factory.md)
- 控制面或制品库失灵时的应急旁路：[PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md)
- 跨 AZ 与 NAT 流量费用的 FinOps 建模：[PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
- 区域级零依赖冷启动与 Tier-0 制品破环：[PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md)

兄弟书目交叉对照：

- 数十至数百 GiB 大模型权重分发与 RDMA/GPU 预热边界：[AI-12｜在线推理集群｜大模型冷启动、权重分发与推理自动伸缩：数十 GB 镜像拉取、P2P/RDMA 加载与队列信号扩缩](https://zyaochen.github.io/sre-ai-infra/12-model-weight-distribution-scaling/)
- 宿主机 OverlayFS、Snapshotter 与 CRI 拉取底层链路：[SYS-12｜容器运行时｜镜像存储与运行时链路：OverlayFS、按需拉取、containerd、runc 与 PLEG](https://zyaochen.github.io/sre-system/12-overlayfs-oci-cri/)
- 镜像签名、SLSA 构建等级与 SBOM 部署验签：[SEC-16｜云原生与供应链｜软件供应链安全：依赖投毒路径、SLSA 构建等级、SBOM 漏洞定界、Sigstore 无密钥签名与部署验签](https://zyaochen.github.io/sre-security/16-supply-chain-slsa-sigstore/)
- 重试放大算术与客户端自适应限流：[CTL-07｜过载与准入｜重试预算与截止时间传播：重试放大算术、客户端自适应限流与 deadline 透传](https://zyaochen.github.io/sre-control/07-retry-budget-deadline/)
- Kubernetes 工作负载生命周期与声明式导论：[SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](https://zyaochen.github.io/sre-runbook/18-kubernetes-sre/)

---

## 参考文献

[1] Open Container Initiative. OCI Distribution Specification v1.1.1 (2025) [https://github.com/opencontainers/distribution-spec/blob/v1.1.1/spec.md](https://github.com/opencontainers/distribution-spec/blob/v1.1.1/spec.md)

[2] Open Container Initiative. OCI Image Format Specification v1.1.1 (2025) [https://github.com/opencontainers/image-spec/blob/v1.1.1/spec.md](https://github.com/opencontainers/image-spec/blob/v1.1.1/spec.md)

[3] Docker. Docker Hub Pull Usage and Limits Documentation (2025) [https://docs.docker.com/docker-hub/usage/pulls/](https://docs.docker.com/docker-hub/usage/pulls/)

[4] Docker. Multi-stage Builds Documentation (2025) [https://docs.docker.com/build/building/multi-stage/](https://docs.docker.com/build/building/multi-stage/)

[5] Kubernetes. Official Documentation: Container Images and ImagePullBackOff (2025) [https://kubernetes.io/docs/concepts/containers/images/](https://kubernetes.io/docs/concepts/containers/images/)

[6] Kubernetes. Official Documentation: Kubelet Configuration (v1beta1) — serializeImagePulls & maxParallelImagePulls (2025) [https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/)

[7] Kubernetes Contributors (ruiwen-zhao). Pull Request #115220: Add MaxParallelImagePulls support (2023) [https://github.com/kubernetes/kubernetes/pull/115220](https://github.com/kubernetes/kubernetes/pull/115220)

[8] Kubernetes Blog. registry.k8s.io: faster, cheaper and Generally Available (GA) (2022) [https://kubernetes.io/blog/2022/11/28/registry-k8s-io-faster-cheaper-ga/](https://kubernetes.io/blog/2022/11/28/registry-k8s-io-faster-cheaper-ga/)

[9] containerd. CRI Plugin Configuration Documentation (2025) [https://github.com/containerd/containerd/blob/main/docs/cri/config.md](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)

[10] containerd. Registry Configuration — hosts.toml Documentation (2025) [https://github.com/containerd/containerd/blob/main/docs/hosts.md](https://github.com/containerd/containerd/blob/main/docs/hosts.md)

[11] containerd Contributors (timchenxiaoyu). Pull Request #6109: fix #6054 MaxConcurrentDownloads is not effect when Unpack is true (2021) [https://github.com/containerd/containerd/pull/6109](https://github.com/containerd/containerd/pull/6109)

[12] Amazon Web Services. Amazon ECR User Guide: Sync an upstream registry with an Amazon ECR private registry (Pull Through Cache) (2025) [https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html](https://docs.aws.amazon.com/AmazonECR/latest/userguide/pull-through-cache.html)

[13] Amazon Web Services. Amazon ECR Pricing (2025) [https://aws.amazon.com/ecr/pricing/](https://aws.amazon.com/ecr/pricing/)

[14] Amazon Web Services. Amazon VPC Pricing — NAT Gateway (2025) [https://aws.amazon.com/vpc/pricing/](https://aws.amazon.com/vpc/pricing/)

[15] Google Cloud. Artifact Registry Documentation: Create Remote Repositories (2025) [https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-repo](https://docs.cloud.google.com/artifact-registry/docs/repositories/remote-repo)

[16] CNCF Harbor. Harbor v2.12 Documentation: Configure Proxy Cache (2024) [https://goharbor.io/docs/2.12.0/administration/configure-proxy-cache/](https://goharbor.io/docs/2.12.0/administration/configure-proxy-cache/)

[17] Cloud Native Computing Foundation (CNCF). CNCF Announces Dragonfly's Graduation (2026) [https://www.cncf.io/announcements/2026/01/14/cloud-native-computing-foundation-announces-dragonflys-graduation/](https://www.cncf.io/announcements/2026/01/14/cloud-native-computing-foundation-announces-dragonflys-graduation/)

[18] Uber. Kraken — P2P Docker Registry Capable of Distributing TBs of Data in Seconds (2019) [https://github.com/uber/kraken](https://github.com/uber/kraken)

[19] Spegel Contributors. Spegel — Stateless Cluster Local OCI Registry Mirror (2026) [https://github.com/spegel-org/spegel](https://github.com/spegel-org/spegel)

[20] Spegel Community (Starttoaster). Issue #1159: Image pull backoff until Spegel restart (2026) [https://github.com/spegel-org/spegel/issues/1159](https://github.com/spegel-org/spegel/issues/1159)

[21] Spegel Contributors (phillebaba). Pull Request #1227: Race dials when making mirror requests (2026) [https://github.com/spegel-org/spegel/pull/1227](https://github.com/spegel-org/spegel/pull/1227)

[22] Tyler Harter et al. (USENIX FAST '16). Slacker: Fast Distribution with Lazy Docker Containers (2016) [https://www.usenix.org/conference/fast16/technical-sessions/presentation/harter](https://www.usenix.org/conference/fast16/technical-sessions/presentation/harter)

[23] containerd. stargz-snapshotter — Fast Container Image Distribution Plugin with Lazy Pulling (eStargz) (2025) [https://github.com/containerd/stargz-snapshotter](https://github.com/containerd/stargz-snapshotter)

[24] Amazon Web Services. Under the hood: Lazy Loading Container Images with Seekable OCI (SOCI) and AWS Fargate (2023) [https://aws.amazon.com/blogs/containers/under-the-hood-lazy-loading-container-images-with-seekable-oci-and-aws-fargate/](https://aws.amazon.com/blogs/containers/under-the-hood-lazy-loading-container-images-with-seekable-oci-and-aws-fargate/)

[25] Docker (Tushar Jain). Docker Hub Incident Report — October 20, 2025 (2025) [https://www.docker.com/blog/docker-hub-incident-report-october-20-2025/](https://www.docker.com/blog/docker-hub-incident-report-october-20-2025/)

[26] Red Hat (Bill Dettelback). About the Quay.io Outage: Post Mortem (2020) [https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)

---

上一篇：[PLT-05｜交付与自依赖｜CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上](./05-cicd-pipeline-resilience.md) · [目录](./README.md) · 下一篇：[PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
