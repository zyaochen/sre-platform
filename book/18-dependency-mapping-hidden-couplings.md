# PLT-18｜混沌与冷启动｜隐蔽依赖发现与控制面隔离：静态稳定性、强弱依赖降级与隐性单点审计

> **一句话**：多可用区双活在真实断网时同时瘫痪，根源往往不在应用副本数不足，而在同步主链路里藏着未建档的跨区共享强依赖与实时控制面调用；把依赖测绘推进到 Trace 叠加 eBPF 与灰度黑洞验证，并用本地快照、预置余量与恒定工作建立数据面静态稳定性，才能把控制面失联冻结在变更层而不波及现存流量。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何架构图上画满双活与三可用区冗余的 5 跳核心链路，仅因混入 1 个可用性 99.5% 的非关键同步调用，年度停机就从 262.75 分钟放大到 2,889.43 分钟（11.0 倍）？
> - 为何 10% 采样率的分布式链路追踪看似覆盖完整，对每日仅触发 20 次的证书刷新、令牌签发或第三方 Webhook 仍有 12.16% 的单日漏检率，1% 采样下漏检率高达 81.79%？
> - 为何给数据面加上 `TTL = 24 h` 的本地缓存后，在控制面完全宕机 2 小时期间依然会损失 4.17% 可用性，只有叠加 `serve_stale` 续服才能把现存流量可用率维持在 100.00%？
> - 为何三可用区集群在断掉单个机房后，应用副本仍能承压，却会因 1 个未接入高可用集群的日志管道或全局策略服务把整体年停机从 1.58 分钟拉高到 527.17 分钟（334.6 倍）？
>
> 使用方式：第 1 章建立隐蔽强依赖的串联可用性、Little 定律线程池饱和与健康检查反作用模型；第 2 章拆解 OTel `service_graph`、Cilium Hubble eBPF 与灰度黑洞验证三层漏斗；第 3 章推导控制面宕机期间的静态稳定快照与多 AZ 预置余量算术；第 4 章落地 Envoy xDS、CoreDNS RFC 8767 `serve_stale` 与分级降级工程；第 5 章对照两起运营方一手公开事故、开源社区缺陷调查与完整示意推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **单个低等级隐蔽强依赖足以击穿整条核心链路**：5 个单点可用率 99.99% 的核心微服务串联基线为 99.95001%（年停机 262.75 min）；混入 1 个 99.5% 的非关键同步强依赖后，可用率跌至 99.45026%（年停机 2,889.43 min，放大 11.0 倍）；改为 50 ms 超时叠加熔断与持续演练降级（缺陷率 0.2%）可将年停机收回至 268.00 min（恢复 99.80% 新增停机），彻底异步 Outbox 解耦则恢复至 262.75 min（100.00%）[[3]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-dependencies.html)[[8]](https://sre.google/sre-book/availability-table/)。
- **静态架构图与单一 Trace 无法暴露冷路径与未插桩依赖**：在 200 条运行时依赖边（含 60 条隐蔽边）的审计模型中，静态 CMDB 仅覆盖 70.0%（140/200），10% 头采样的 OpenTelemetry `service_graph` 提升至 79.0%（158/200），叠加 Cilium Hubble 内核 eBPF 流图谱跃升至 95.0%（190/200），配合 Envoy/Istio 灰度黑洞故障注入证伪降级开关，综合覆盖率可达 99.0%（198/200）[[10]](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/main/connector/servicegraphconnector/README.md)[[11]](https://docs.cilium.io/en/stable/observability/hubble/)[[14]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)。
- **本地长 TTL 快照叠加 `serve_stale` 才是完整静态稳定**：控制面宕机 2 h（120 min）期间，实时查控制面（`TTL = 0`）的数据面可用率为 0.00%（30 天跌至 99.7222%）；硬过期缓存即便 `TTL = 24 h`，受刷新相位均匀分布影响仍损失 4.17%（窗口可用率 95.83%，等效停机 5.00 min）；采用本地持久化 LKG 快照并启用 RFC 8767 `serve_stale` 或 xDS 断联续服，现存流量维持 100.00%（计入 0.05% 新变更冻结仍达 99.95%）[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)[[13]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)[[18]](https://www.rfc-editor.org/rfc/rfc8767)。
- **三可用区预置余量最划算，但容不下单一共享单点**：承接 120 单位峰值负载并满足单 AZ 失联零控制面调用，2 AZ 需预置 100.0% 冗余（240 单位），3 AZ 降至 50.0%（180 单位），4 AZ 为 33.3%（160 单位）；在各区 99.9% 可用率下，纯 3 AZ 年停机仅 1.58 min（99.99970%），背后若藏 1 个 99.9% 共享单点，年停机立刻反弹至 527.17 min（放大 334.6 倍）[[2]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-redundancy.html)。
- **未经整站断连与常态化演练的隔离设计容易在事故中失效**：Google Cloud 2025 年 6 月 12 日 Service Control 全球中断暴露了全局同步策略强耦合、无特性开关与状态页自依赖导致通告延迟约 1 h[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)；Cloudflare 2023 年 11 月 2 日 PDX-04 断电则呈现双向对照——边缘数据面凭静态稳定实现客户流量零中断，而从未整站断电演练的三活控制面因日志与新产品单机房依赖陷入逾 6 小时主力恢复[[21]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。

本篇落在全书「验证与冷启动」维度的关键节点。前篇 `PLT-17` 建立了混沌实验的稳态假说与中止护栏，本篇将实验刀口对准平台最难察觉的失效根因——架构图之外的隐蔽强依赖与控制面运行时耦合；只有先在本篇完成依赖分层、断联续服与单点清零，后续 `PLT-19` 的云区域逃生撤离与 `PLT-20` 的区域级零依赖冷启动 DAG 才不会在切流或冷启时陷入循环死锁。

![隐蔽依赖审计与静态稳定隔离把控制面失联冻结在变更层](assets/18-dependency-mapping-hidden-couplings/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何双活一断网就同挂？50 ms 超时能救回多少可用性？ | 串联可用性乘法、Little 定律线程池饱和、健康检查与 Fallback 反作用 | `calc/18.py`、熔断器 |
| 第 2 章 | 如何找到架构图漏画的边，并证伪「纸面弱依赖」？ | 头采样漏检算术、Trace 拓扑聚合、eBPF 全抓流、灰度黑洞注入 | OTel `service_graph`、Hubble、Envoy |
| 第 3 章 | 控制面全挂 2 h 时，数据面如何靠快照与余量维持 100%？ | 静态稳定性、单模态与恒定工作、`TTL = 24 h` 硬过期损耗、N-1 预置 | 本地 LKG 快照、多 AZ 预置 |
| 第 4 章 | 代理、DNS、开关与状态页各自如何实现断联续服？ | xDS 最后有效配置、CoreDNS RFC 8767 四计时器、Defcon 分级旋钮 | Envoy、CoreDNS、NodeLocalDNS |
| 第 5 章 | 头部云厂与开源组件在隐蔽依赖与缓存上踩过哪些坑？ | 全局策略空指针惊群、单机房隐性耦合、TTL=0 放大与 ADS 静默死锁 | 公开复盘、GitHub Issue/PR |
| 第 6 章 | 值班与季度审计如何按量化阈值落地隐蔽依赖清零？ | 12 项可执行命令、PromQL 指标与静态稳定验收门禁 | `hubble`、`kubectl`、`curl` |

---

## 第 1 章 · 假双活的数学解剖：隐蔽强依赖如何拖垮 5 跳主链路与多区冗余

架构评审图上工整的多可用区双活，在真实断网或单区断电时成片失灵，根源往往不在负载均衡切流，而在应用层之下悄悄汇入了同一个未建档的同步强依赖。只要这条隐藏边位于请求的同步关键路径上，它的可用率上限就锁死了整个多活集群的天花板[[3]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-dependencies.html)。

### 1.1 五类藏在双活架构图之外的隐蔽强依赖

AWS 白皮书《Availability with dependencies》把依赖严格划分为强依赖（Hard Dependency）与弱依赖（Soft Dependency）：一旦某组件故障会直接导致调用方拒服或报错，它就是运行时的强依赖，与架构文档如何命名无关[[3]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-dependencies.html)。多集群平台中最常把双活退化为单点的隐蔽强依赖有五类：

1. **全局单一配置中心与策略引擎**：业务在请求热路径或短轮询周期内同步查询全局配置中心（集中式 Feature Flag、全局配额/策略服务、未落盘的 Consul/Etcd），缓存过期即 Fail-Closed。一旦配置中心失联或推入损坏策略，所有可用区同步拒服或崩溃循环。
2. **跨区同步调用的鉴权、风控与计费服务**：交易网关虽按多 AZ 部署，但令牌校验（OIDC Introspection）、设备指纹风控或实时计费仅部署在单主区，且 SDK 保留默认 30 s 超时。跨区专线抖动即瞬间拖垮全部从区网关。
3. **第三方 SaaS Webhook 与外部身份提供方**：反欺诈评分、税务/支付回调或外部 KMS 被放进同步 HTTP 处理器。这类边既不在 CMDB 清册中，又普遍缺少链路插桩，常在外部限流或证书过期时以 504 形式集中暴露。
4. **共用根 DNS 解析器与未隔离的集群 DNS**：双活集群共享同一组递归 DNS 或权威解析控制面，节点侧无本地缓存与过期续服。上游权威失联后，即便同机房后端 IP 完全健康，新建连接仍会在 `getaddrinfo` 阶段大面积失败[[18]](https://www.rfc-editor.org/rfc/rfc8767)[[19]](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/)。
5. **单区日志、审计与监控采集阻塞**：同步审计写库、阻塞式容器 `stdout` 管道或直连单区日志接收端的客户端 SDK 落入请求热路径。下游磁盘满或跨区断链产生背压时，业务工作线程在写锁或有界缓冲上直接挂死（采集背压机制见《SRE-Observability》的 `OBS-03` 与 `OBS-10`）。

![双活应用层背后往往藏着五类跨区共享隐蔽强依赖](assets/18-dependency-mapping-hidden-couplings/fig-03.svg)

### 1.2 串联可用性算术：单个 99.5% 隐蔽强依赖怎样把年停机放大 11.0 倍

串联系统的理论可用率上限等于各独立强依赖可用率的乘积[[3]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-dependencies.html)。按 Google SRE Book 附录 A 的换算（365 天 = 525,600 min，30 天 = 43,200 min），99.99% 对应每年 52.56 min 停机，99.9% 对应每月 43.20 min[[8]](https://sre.google/sre-book/availability-table/)。

以下构造可复算算例（`calc/18.py` 模型 1A，参数为工程示意基线）：核心主链路同步经过 $`k = 5`$ 个多活微服务（边缘网关 → 订单路由 → 库存锁定 → 账务核心 → 支付清算），每个服务独立年度可用率 $`A_{\text{core}} = 99.99\%`$。无隐蔽依赖时，5 跳串联基线可用率为：

$$A_{\text{base}} = A_{\text{core}}^{5} = 0.9999^{5} \approx 99.95001\%$$

对应年停机 262.75 min（4.38 h），30 天停机 21.60 min。若第 3 跳顺手串联了 1 个按单区运维的非关键同步服务（如实时推荐或合规审计，独立可用率 $`A_{\text{hid}} = 99.5\%`$，年停机 2,628.00 min），未设短超时与兜底，整条主链路立刻坍塌为：

$$A_{\text{serial}} = A_{\text{base}} \times A_{\text{hid}} = 0.9999^{5} \times 0.995 \approx 99.45026\%$$

年停机从 262.75 min 跃升至 2,889.43 min（30 天 237.49 min），净增 2,626.69 min/年，放大 **11.0 倍**；混入 2 个同类依赖则跌至 98.95301%，年停机达 5,502.99 min（20.9 倍基线）。

若将其改造为带降级路径的弱依赖，设降级分支在下游失效时自身仍存在缺陷概率 $`\delta_{\text{fb}}`$，则该边的等效串联可用率为 $`A_{\text{eff}} = 1 - (1 - A_{\text{hid}})\cdot\delta_{\text{fb}}`$。运行 `python3 calc/18.py` 得到六种形态对照：

| 主链路依赖形态 | 理论可用率 | 年停机（min） | 30 天停机（min） | 新增停机恢复率 |
|---|---:|---:|---:|---:|
| 5 核心服务串联基线（无隐蔽强依赖） | 99.95001% | 262.75 | 21.60 | 100.00% |
| 混入 1 个 99.5% 隐蔽强依赖（同步无降级） | 99.45026% | 2,889.43 | 237.49 | 0.00% |
| 混入 2 个 99.5% 隐蔽强依赖（同步无降级） | 98.95301% | 5,502.99 | 452.30 | 0.00% |
| 50 ms 超时 + 未演练降级路径（缺陷率 10%） | 99.90003% | 525.42 | 43.18 | 90.00% |
| 50 ms 超时 + 熔断 + 持续演练降级（缺陷率 0.2%） | 99.94901% | 268.00 | 22.03 | 99.80% |
| 异步解耦（消息队列/Outbox，脱离同步主链路） | 99.95001% | 262.75 | 21.60 | 100.00% |

![混入单个 99.5% 隐蔽强依赖让 5 跳主链路年停机放大 11 倍](assets/18-dependency-mapping-hidden-couplings/fig-02.svg)

对照揭示两点：其一，未经过生产演练、存在 10% 缺陷率的降级分支仍会让年停机停在 525.42 min（基线的 2.0 倍），只有持续演练把缺陷率压至 0.2%，才能收回 99.80% 新增停机（268.00 min）；其二，对审计、曝光上报、异步计费这类无需即时返回结果的调用，通过本地事务 Outbox 或消息队列移出同步树即可 100.00% 恢复基线。

### 1.3 慢故障的排队放大：从 Little 定律看 50 ms 超时与 30 s 默认超时的线程池雪崩

真实线上更致命的往往不是下游立刻报错，而是 TCP 半开或锁表造成的慢悬挂。此时按 Little 定律，上游工作线程池会被迅速榨干并诱发全接口 503 级联雪崩[[7]](https://sre.google/sre-book/addressing-cascading-failures/)。

设单实例稳态吞吐 $`\lambda = 500\text{ req/s}`$，线程池容量 $`C_{\text{pool}} = 200`$，正常 5 跳耗时 $`T_{\text{base}} = 45.0\text{ ms}`$。慢悬挂下的并发占用线程数 $`N = \lambda \cdot (T_{\text{base}} + T_{\text{timeout}})/1000`$（`calc/18.py` 模型 1B）：

| 故障注入与超时配置 | 单请求总耗时 $`T`$ | 并发占用线程数 $`N`$ | 200 线程池利用率 | 相对池容量倍数 |
|---|---:|---:|---:|---:|
| 正常基线（无故障） | 45.0 ms | 22.5 | 11.25% | 0.11× |
| 50 ms 超时优雅降级 | 95.0 ms | 47.5 | 23.75% | 0.24× |
| 200 ms 超时降级 | 245.0 ms | 122.5 | 61.25% | 0.61× |
| 500 ms 超时（越过饱和线） | 545.0 ms | 272.5 | 136.25% | 1.36× |
| 2,000 ms 同步超时 | 2,045.0 ms | 1,022.5 | 511.25% | 5.11× |
| 30,000 ms 默认超时 | 30,045.0 ms | 15,022.5 | 7,511.25% | 75.11× |

稳态下线程池仅占 11.25%（22.5 线程）；使用 50 ms 超时降级时，最坏占用仅增至 47.5 线程（23.75%），熔断器跳闸后迅速回落。相反，保留 2,000 ms 或 30,000 ms 默认超时，并发需求瞬间冲到池容量的 5.11 倍乃至 75.11 倍，请求在触及 `catch` 降级分支前就已被排队溢出和网关 504 全面吞噬（超时与重试预算理论详见《SRE-RunBook》的 `SRE-15`）。

### 1.4 深度健康检查与未演练 Fallback 的反作用

两项本意用于增强高可用的手段，配置失当时反而会凭空制造隐蔽强依赖。

第一是负载均衡器绑定共享外部依赖做深度健康检查。AWS Builders' Library《Implementing health checks》区分了存活检查（Liveness）、本地浅检查（Local）与依赖深检查（Dependency）：若入口负载均衡通过 `/healthz` 探测共享缓存或弱依赖，该共享组件短时抖动会让全部可用区的健康实例同时报 500，导致负载均衡一次性摘光所有后端[[6]](https://aws.amazon.com/builders-library/implementing-health-checks/)。安全基线是自动摘除仅依据存活与本地浅检查，负载均衡自身具备全机群失败 Fail-Open 保护，依赖深检查交由带全局阈值的外部监控系统处理[[6]](https://aws.amazon.com/builders-library/implementing-health-checks/)。

第二是编写复杂且常年未触发的 Fallback 分支。AWS Builders' Library《Avoiding fallback in distributed systems》指出，罕见的回退代码极易在迭代中腐烂，且往往把失败流量突然导向未按峰值扩容的备选后端（如缓存失效直击数据库）[[4]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。更稳健的做法是用主动推送本地快照消除请求期远程调用，对非核心字段采取零外部调用的 Fail-Silent（直接返空或静态默认值），或把双路径改造成平时就持续按比例分流的 Failover[[4]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。

---

## 第 2 章 · 运行时依赖发现与主动黑洞验证：从静态清册走向真效度审计

手绘架构图与人工 CMDB 上线 30 天后便会与生产拓扑漂移：新 SDK 的隐式外连、跨区日志上报、底层 C 库的 DNS 查询不会自动更新文档。把未知的强耦合变成经过证伪的弱依赖，需要按四级漏斗把被动观测与主动黑洞串联起来。

### 2.1 头采样盲区算术与四级发现漏斗

单靠分布式 Tracing 构建服务依赖图存在两处结构性盲区：其一，宿主机 DNS、云元数据接口、第三方 SaaS 与未插桩代理不产生应用层 Span；其二，高吞吐集群通常开启 0.1%–10% 头部采样，而最隐蔽的强依赖往往是每日仅触发数十次的低频周期边（如策略刷新、证书/令牌续期、批结算 Webhook）。

对一条每日仅调用 $`n = 20`$ 次的边，在独立头采样率 $`p`$ 下，连续 $`d`$ 天一次都未被采样到的漏检概率为 $`P_{\text{miss}}(d) = (1 - p)^{n\cdot d}`$（`calc/18.py` 模型 4）：

| Trace 头采样率 $`p`$ | 单日（20 次调用）漏检率 | 7 天（140 次调用）漏检率 | 工程判定 |
|---:|---:|---:|---|
| 0.10% | 98.02% | 86.93% | 低频隐蔽边几乎不可见 |
| 1.00% | 81.79% | 24.49% | 周级审计仍有近四分之一盲区 |
| 5.00% | 35.85% | 0.08% | 单日排查不可靠，需跨周聚合 |
| 10.00% | 12.16% | 0.00% | 跨周可见已插桩边，仍漏未插桩边 |
| 25.00% | 0.32% | 0.00% | 存储开销高，仍漏内核与 DNS 边 |
| 100.00%（eBPF 全量流） | 0.00% | 0.00% | 零采样盲区，需叠加黑洞证伪强弱 |

代入包含 200 条运行时边（140 条已登记、60 条隐蔽边）的示意审计模型（`calc/18.py`），四级漏斗的检出覆盖率呈台阶跃升：
- **静态 CMDB 清册**：覆盖 140/200（70.0%），隐蔽边 0/60。
- **分布式 Trace（10% 采样）**：覆盖 158/200（79.0%），挖出 18 条已插桩未建档 RPC 边。
- **Trace + eBPF 连接图谱**：覆盖 190/200（95.0%），累计挖出 50/60 条隐蔽边，捕齐活跃 Socket、DNS、公网 SaaS 与跨 AZ 采集流，仅漏 10 条故障时才唤醒的冷路径。
- **叠加灰度黑洞故障注入**：通过 1%–5% 断连与延迟注入唤醒并检验降级分支，检出 58/60 条隐蔽边（总覆盖率 99.0%，198/200），并给出因果级强弱判定。

![Trace 叠加 eBPF 与灰度黑洞把依赖发现覆盖率推至 99%](assets/18-dependency-mapping-hidden-couplings/fig-04.svg)

### 2.2 分布式 Trace 拓扑提取：OpenTelemetry `service_graph` 连接器

应用层依赖提取的首选组件是 OpenTelemetry Collector Contrib 的 Service Graph Connector，其组件类型名已从旧版 `servicegraph` 正式更名为 `service_graph`（旧名已弃用）[[10]](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/main/connector/servicegraphconnector/README.md)。它在内存 `store` 中配对客户端与服务端父子 Span，持续导出 `traces_service_graph_request_total` 计数器及延迟直方图（默认桶 `[2ms, 4ms, 6ms, 8ms, 10ms, 50ms, 100ms, 200ms, 400ms, 800ms, 1s, 1400ms, 2s, 5s, 10s, 15s]`），并可通过 `virtual_node_peer_attributes` 为未插桩的数据库与外部域名构造虚拟节点[[10]](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/main/connector/servicegraphconnector/README.md)：

```yaml
connectors:
  service_graph:
    latency_histogram_buckets: [10ms, 50ms, 100ms, 250ms, 1s, 5s]
    dimensions: [db.system, messaging.system, cloud.availability_zone]
    virtual_node_peer_attributes: [db.name, server.address]
    store:
      ttl: 2s
      max_items: 10000
service:
  pipelines:
    traces:
      receivers: [otlp]
      exporters: [service_graph]
    metrics/servicegraph:
      receivers: [service_graph]
      exporters: [prometheus/servicegraph]
```

多副本 Collector 部署时需前置按 `traceID` 一致性哈希分片的 `loadbalancing` Exporter，否则父子 Span 落入不同实例会造成边指标静默丢失（尾采样与 Trace 路由详见《SRE-Observability》的 `OBS-12`）。

### 2.3 内核级零侵入测绘：Cilium Hubble eBPF 连接图谱

补齐采样盲区与未插桩外部边需要把观测下沉到内核。Cilium Hubble 挂接在节点 eBPF 数据路径上，零代码改动即可在节点、集群乃至多集群范围捕获 L3/L4、DNS、HTTP 与 Kafka 流，并自动关联 Kubernetes 身份标签[[11]](https://docs.cilium.io/en/stable/observability/hubble/)。通过 Hubble CLI 可直接定位绕过网关的公网 SaaS 出口、异常 DNS 解析与策略丢弃[[12]](https://docs.cilium.io/en/stable/observability/hubble/hubble-cli/)：

```bash
# 抓出核心结算命名空间所有直连集群外（world）的未建档出口边
hubble observe --namespace checkout-prod --to-identity world --last 5000 -o json \
  | jq -r '[.flow.source.pod_name, .flow.destination_names[0] // .flow.IP.destination, .flow.l4.TCP.destination_port // .flow.l4.UDP.destination_port, .flow.verdict] | @tsv' \
  | sort | uniq -c | sort -nr | head -n 30

# 抓出 DNS 解析与 HTTP 策略丢弃，核查外部域名与跨区调用
hubble observe --namespace checkout-prod --protocol dns --last 2000
hubble observe --namespace checkout-prod --protocol http --verdict DROPPED --last 500
```

eBPF 全量流图谱（开销与 RingBuf 边界详见《SRE-Observability》的 `OBS-04`）把漏检率压至 0.00%，但它只能证明「连接存在」，无法证明「断开后主业务是否存活」。

![单一手段均有盲区，三层互补才能区分活连接与真强依赖](assets/18-dependency-mapping-hidden-couplings/fig-05.svg)

### 2.4 灰度黑洞测试：用 Envoy/Istio 故障注入与 Defcon 模式证伪伪弱依赖

未经生产断连验证的降级开关只是纸面承诺：一次 SDK 升级改回 30 s 超时，或降级分支漏判空字段，都足以让声明的「弱依赖」在故障瞬间变成强依赖。灰度黑洞测试在代理层对 1%–5% 流量精准注入 503 中止与慢悬挂延迟，在不伤及全局的前提下验证真实降级表现。

Envoy Fault Injection 过滤器（需配置在 `router` 之前）通过 `aborts_injected`、`delays_injected` 与 `aborts_dry_run` 指标量化注入结果[[14]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)。在 Istio 中可用 `VirtualService` 对推荐服务 `reco-svc` 实施 2% 灰度黑洞对照（1% 5 s 慢悬挂检超时 + 1% 503 检降级）[[16]](https://istio.io/latest/docs/tasks/traffic-management/fault-injection/)：

```yaml
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: reco-svc-blackhole-audit
  namespace: checkout-prod
spec:
  hosts: [reco-svc]
  http:
    - fault:
        delay: { percentage: { value: 1.0 }, fixedDelay: 5s }
        abort: { percentage: { value: 1.0 }, httpStatus: 503 }
      route:
        - destination: { host: reco-svc }
```

对绕过网格的公网 Webhook 或单区日志端，可在单个金丝雀 Pod 上施加 Kubernetes `NetworkPolicy` 出口黑洞检验零阻塞。将这套验证制度化的工业界标杆是 Meta 在 USENIX OSDI '23 发表的 Defcon 系统[[9]](https://www.usenix.org/conference/osdi23/presentation/meza)：Defcon 在 Facebook、Instagram 与 Messenger 三个产品中按业务关键度定义特性降级旋钮，并定期将流量导入受控过载的数据中心，逐级关闭低关键度旋钮以实测其在 Memcache 与 TAO 等共享下游上释放的真实资源量及对主链路的影响[[9]](https://www.usenix.org/conference/osdi23/presentation/meza)。凡关闭旋钮后主路径报错越限的边，一律重标为强依赖并限期重构。

---

## 第 3 章 · 静态稳定性架构：切断数据面对控制面的运行时耦合

挖出业务层隐蔽依赖后，平台层还横着一道更大的单点：数据面对控制面的运行时耦合。若路由下发、配置中心、策略引擎或扩容控制器故障会直接阻断现存请求或卡死恢复流程，控制面本身就是最大的隐蔽强依赖。破局原则即静态稳定性（Static Stability）[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。

### 3.1 单模态运行、恒定工作与无恢复期控制面调用

AWS Builders' Library《Static stability using Availability Zones》定义：静态稳定系统在某个可用区或控制面受损时，虽无法应用新变更，但受损前已在服务的全部存量流量按既定状态继续运行[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。这一原则依托三条机制：

1. **数据面与控制面可用性分层**：控制面状态复杂、变更频繁，故障概率天然高于精简高吞吐的数据面[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。数据面的稳态转发与应急恢复均脱离控制面，把控制面失联的影响严格限定为「冻结变更」。
2. **消除双模态行为（Bimodal Behavior）**：平时不留余量、指望单 AZ 宕机时调用 Auto Scaling 或 EC2/K8s 控制面临时拉新机器，属于典型的双模态设计——恰在控制面最拥塞的故障窗口里重度依赖控制面[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。预置余量让集群在平时与灾时运行于同一单模态。
3. **恒定工作模式（Constant Work）**：AWS Builders' Library《Reliability, constant work, and a good cup of coffee》指出，事件驱动的增量推送在大面积故障时会因事件量骤增而自我压垮；恒定工作模式（如 Route 53 每周期发送固定大小的全量健康快照、Network Load Balancer 基于 S3 的定周期配置环）无论 0 台还是 10,000 台后端故障都做等量工作，以可预测的常态开销换取灾时零尖峰[[5]](https://aws.amazon.com/builders-library/reliability-and-constant-work/)。

### 3.2 本地配置快照算术：控制面宕机 2 h 期间 `TTL = 24 h` vs 实时查询对比

给客户端加上内存缓存并不自动获得静态稳定，关键分水岭在于缓存到期后是硬过期拒服（Hard Expiration / Fail-Closed），还是允许过期续服（Serve Stale）。

设全球控制面完全宕机 $`D_{\text{cp}} = 2\text{ h}`$（120 min）。对刷新相位均匀分布、过期即拒服的硬过期缓存（周期 $`T`$），时刻 $`t \in [0, D_{\text{cp}}]`$ 仍有效的节点比例为 $`\max(0, 1 - t/T)`$，积分得宕机窗口内的数据面平均可用率（`calc/18.py` 模型 2A）：

$$A_{\text{win}}(T, D_{\text{cp}}) = \begin{cases} 1 - \dfrac{D_{\text{cp}}}{2T}, & D_{\text{cp}} \le T \\[10pt] \dfrac{T}{2 D_{\text{cp}}}, & D_{\text{cp}} > T \end{cases}$$

将 6 种策略代入 2 h 宕机窗口及 30 天（43,200 min）总周期：

| 数据面控制面交互模式 | 2 h 宕机窗口可用率 | 窗口等效停机（min） | 30 天整体可用率 | 工程本质 |
|---|---:|---:|---:|---|
| 实时同步查控制面（无本地缓存，`TTL = 0`） | 0.00% | 120.00 | 99.7222% | 控制面沦为数据面同步强单点 |
| 短缓存硬过期（`TTL = 5 min`，无 `serve_stale`） | 2.08% | 117.50 | 99.7280% | 5 min 内线性失效，几近无缓存 |
| 中缓存硬过期（`TTL = 1 h`，无 `serve_stale`） | 25.00% | 90.00 | 99.7917% | 第 1 h 耗尽，后 1 h 全断 |
| 长缓存硬过期（`TTL = 24 h`，无 `serve_stale`） | 95.83% | 5.00 | 99.9884% | 相位均匀到期仍损 4.17%，破 99.99% |
| 静态稳定（`TTL = 24 h` + `serve_stale`，含 0.05% 新变更冻结） | 99.95% | 0.06 | 99.9999% | 仅 2 h 内新增路由/租户暂缓 |
| 静态稳定（`TTL = 24 h` + `serve_stale`，现存流量） | 100.00% | 0.00 | 100.0000% | 零传导，控制面失联仅冻变更 |

即便 `TTL = 24 h`，硬过期在 2 h 宕机结束时仍有 $`2/24 = 8.33\%`$ 的节点到期拒服，窗口平均损失 4.17%（等效停机 5.00 min），一次事故即耗尽 99.99% 月预算（4.32 min）。将宕机时长从 0.5 h 扫描至 36 h（`calc/18.py` 模型 2B），剪刀差更直观：

| 控制面宕机时长 | 实时查控制面 | 硬过期 `TTL = 5 m` | 硬过期 `TTL = 1 h` | 硬过期 `TTL = 24 h` | 静态稳定（`24 h` + `serve_stale`） |
|---:|---:|---:|---:|---:|---:|
| 0.5 h | 0.00% | 8.33% | 75.00% | 98.96% | 100.00% |
| 1.0 h | 0.00% | 4.17% | 50.00% | 97.92% | 100.00% |
| 2.0 h | 0.00% | 2.08% | 25.00% | 95.83% | 100.00% |
| 4.0 h | 0.00% | 1.04% | 12.50% | 91.67% | 100.00% |
| 8.0 h | 0.00% | 0.52% | 6.25% | 83.33% | 100.00% |
| 12.0 h | 0.00% | 0.35% | 4.17% | 75.00% | 100.00% |
| 24.0 h | 0.00% | 0.17% | 2.08% | 50.00% | 100.00% |
| 36.0 h | 0.00% | 0.12% | 1.39% | 33.33% | 100.00% |

![本地 24 h 快照叠加 serve_stale 在控制面宕机期间维持 100% 服务](assets/18-dependency-mapping-hidden-couplings/fig-06.svg)

只有同时具备本地磁盘持久化最后已知良好（LKG）快照、控制面失联 `serve_stale` 续服以及冷启动优先加载本地快照三条契约，数据面才能在长时控制面中断中守住 100.00% 现存流量可用率。

### 3.3 多 AZ 静态稳定冗余与隐性单点天花板崩塌

物理可用区失联时的静态稳定取决于预置余量与零共享单点[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)[[2]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-redundancy.html)。AWS 白皮书《Availability with redundancy》指出，满足单 AZ 失联零扩容，3 AZ 所需额外余量比 2 AZ 减半（50% vs 100%）[[2]](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-redundancy.html)。

以峰值需求 $`C_{\text{peak}} = 120`$ 单位的生产集群为例（各独立 AZ 年可用率 99.9%，物理故障域边界见《SRE-Facility》的 `FAC-11`）：若 3 AZ 不留余量（每区 40 单位），单区断电瞬间存活 2 区仅有 80 单位，立刻承受 150.0% 过载（33.3% 容量缺口）。按 $`N_{\text{az}} - 1`$ 静态稳定预置容量，再对照背后潜伏 1 个 99.9% 共享单点时的可用性崩塌（`calc/18.py` 模型 3）：

| 可用区数 | 每区预置容量 | 总容量（冗余比） | 纯多 AZ 可用率 | 纯多 AZ 年停机 | 叠加 99.9% 单点后可用率 | 叠加单点年停机 | 停机放大 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2 AZ | 120 单位 | 240（+100.0%） | 99.99990% | 0.53 min | 99.89990% | 526.13 min | 1,001.0× |
| 3 AZ（推荐） | 60 单位 | 180（+50.0%） | 99.99970% | 1.58 min | 99.89970% | 527.17 min | 334.6× |
| 4 AZ | 40 单位 | 160（+33.3%） | 99.99940% | 3.15 min | 99.89940% | 528.75 min | 167.9× |
| 5 AZ | 30 单位 | 150（+25.0%） | 99.99900% | 5.25 min | 99.89900% | 530.84 min | 101.2× |
| 6 AZ | 24 单位 | 144（+20.0%） | 99.99850% | 7.86 min | 99.89851% | 533.46 min | 67.8× |

![单个 99.9% 隐性单点让 3 AZ 静态稳定集群年停机放大 334.6 倍](assets/18-dependency-mapping-hidden-couplings/fig-07.svg)

结果一目了然：3 AZ 是成本与可靠性的甜蜜点（+50.0% 冗余换取 1.58 min/年），但未清零隐蔽强依赖前，哪怕多付 50.0% 算力预算，背后漏掉 1 个 99.9% 单点仍会把整站年停机打回 527.17 min，放大 334.6 倍。

---

## 第 4 章 · 平台核心层的静态稳定工程：Envoy xDS、CoreDNS 与强弱分级降级治理

将静态稳定性落到基础设施，需要逐层封闭代理、域名解析、应用降级与观测平面四个断联缺口。

### 4.1 流量代理层：Envoy xDS 最后有效配置、熔断边界与静默停更监控

Envoy 通过 xDS（LDS/RDS/CDS/EDS）订阅控制面配置，协议层采用版本化 ACK/NACK 事务：遇到校验拒绝（NACK）或 gRPC 订阅断开时，Envoy 继续沿用最后一次生效的合法配置（Last Valid Configuration）转发流量，不清空路由表[[13]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。生产落地还需补齐三环：

1. **冷启动本地 LKG 兜底**：运行中实例靠内存延续，但控制面失联期间新拉起的 Pod 若只配远端 xDS 会陷入空路由。边缘网关宜挂载经版本校验的本地文件快照（`path_config_source`）或启动只读快照边车，保障冷启动仍可加载存量路由。
2. **网络层熔断兜底应用超时漏配**：在 Envoy `Cluster` 中配置 `circuit_breakers`（`max_connections`、`max_pending_requests`、`max_requests`、`max_retries`），下游慢悬挂积压越限时由代理层直接快速失败返回 503，防止上游线程池耗尽[[15]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)。
3. **监控静默冻结**：静态稳定最大的副作用是控制面断联时业务 200 指标完全无感。需持续监控 `update_rejected`、`update_failure`、`connected_state`，并将 `/config_dump` 版本戳与控制面最新版本对账，确保 60 秒内暴露同步停滞（配置毒丸防护与 LKG 校验机制详见《SRE-Control》的 `CTL-13`）。

### 4.2 解析层静态稳定：NodeLocal DNSCache 与 CoreDNS RFC 8767 `serve_stale` 四计时器协同

DNS 是破坏面最广的底层隐蔽单点。上游权威失联时，5–30 s 的短 TTL 会在数十秒内引发全集群解析雪崩。Kubernetes 解析层静态稳定由两级本地化构成：一是每节点 DaemonSet 运行 **NodeLocal DNSCache**，将查询拦截在节点本地链路地址（如 IPv4 link-local `169.254.0.0/16` 或 IPv6 ULA `fd00::/8`），跳过 iptables DNAT 并消除 UDP conntrack 竞争，同时将上连 CoreDNS 的查询升级为 TCP[[19]](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/)；二是在 CoreDNS `cache` 插件（默认 256 分片 × 39 条 = 9,984 条，最低 `MINTTL` 5 s）中配置符合 **IETF RFC 8767** 的 `serve_stale`[[17]](https://coredns.io/plugins/cache/)[[18]](https://www.rfc-editor.org/rfc/rfc8767)。

结合 CoreDNS PR `#5131`、`#8070`、`#8411` 补齐的参数[[23]](https://github.com/coredns/coredns/pull/5131)[[24]](https://github.com/coredns/coredns/pull/8070)[[25]](https://github.com/coredns/coredns/pull/8411)，推荐配置如下：

```corefile
.:53 {
    errors
    health { lameduck 5s }
    ready
    kubernetes cluster.local in-addr.arpa ip6.arpa {
        pods insecure
        fallthrough in-addr.arpa ip6.arpa
        ttl 30
    }
    prometheus :9153
    forward . /etc/resolv.conf { max_concurrent 1000 }
    cache 3600 {
        success 9984 3600 30
        denial  9984 60 5
        prefetch 10 1m 10%
        # 24h 陈旧宽限 + verify 上限 100ms + 陈旧响应 TTL 30s + 失败重查冷却 30s
        serve_stale 24h verify 100ms 30s 30s
    }
    loop
    reload
    loadbalance
}
```

四个参数各自堵死一类真实放大：`24h` 决定上游失联最大续服窗口；`verify 100ms`（PR `#5131` + `#8070`）在常态先用 100 ms 探测最新 IP，超时即返陈旧记录并在后台继续刷新，避免 `immediate` 模式常态返回旧值，也避免无超时 `verify` 阻塞 1–2 s；首个 `30s`（PR `#8411`）按 RFC 8767 返回 30 s 正数 TTL，替代旧版硬编码 `TTL = 0` 引发的客户端高频轰炸；末尾 `30s`（PR `#8411`）按条目实施 `FAILURE_RECHECK` 冷却，压制后台无限重试风暴[[18]](https://www.rfc-editor.org/rfc/rfc8767)[[24]](https://github.com/coredns/coredns/pull/8070)[[25]](https://github.com/coredns/coredns/pull/8411)。

![控制面失联时数据面凭本地快照与 serve_stale 保持单模态服务](assets/18-dependency-mapping-hidden-couplings/fig-08.svg)

### 4.3 强弱依赖分级治理与特性降级矩阵

平台可将全部依赖纳入四级契约门禁[[7]](https://sre.google/sre-book/addressing-cascading-failures/)[[9]](https://www.usenix.org/conference/osdi23/presentation/meza)：

| 依赖等级 | 典型组件 | 调用形态 | 超时与熔断基线 | 控制面失联行为 | 黑洞演练频次 |
|---|---|---|---|---|---|
| Tier-0 强核心 | 主账务库、本地公钥验签 | 同 AZ 优先、多 AZ 预置静态冗余 | 严控 Deadline 传播，禁无界重试 | 凭本地快照与预置节点 100% 续服 | 季度单 AZ 切流 |
| Tier-1 可降级 | 个性化推荐、增强风控 | 短超时同步或本地预推快照 | 超时 ≤50 ms + Envoy 熔断 + 静态兜底 | Fail-Open 切静态默认值，主链路 200 | 每月 1%–5% 灰度黑洞 |
| Tier-2 异步旁路 | 合规审计、营销积分、三方 Webhook | 仅允许本地事务 Outbox / 消息队列 | 主链路 0 ms 同步阻塞 | 本地队列缓冲，恢复后限速追平 | 每月出口黑洞验零阻塞 |
| Tier-3 控制观测 | 配置下发、策略推送、日志/Trace | 异步拉推 + 磁盘 LKG + 有界缓冲 | 缓冲满丢弃遥测，绝不反压主线程 | 冻结变更与遥测，现存流量零影响 | 季度控制面断连演练 |

功能开关与熔断旋钮自身一旦部署在强耦合路径上也会成为二级单点（开关评估一致性与自身故障应对见《SRE-Control》的 `CTL-16`）。客户端侧需内置静态默认值与磁盘缓存，确保开关控制面失联时数据面仍保持最后有效态且可由本地应急配置切换[[1]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)[[9]](https://www.usenix.org/conference/osdi23/presentation/meza)。

### 4.4 观测面与状态页的正交独立故障域

公开事故反复提醒：告警引擎、值班通告与公开状态页不宜托管在与被监控业务共享同一控制面或 IAM 的主生产账号下，否则主平台故障瞬间会同步失明并锁死通告入口（观测独立故障域与 Dead Man's Switch 心跳详见《SRE-Observability》的 `OBS-05` 及本书 `PLT-05`/`PLT-08`）。硬验收标准是季度演练阻断主账号控制面后，带外告警在 2 分钟内触达且状态页可独立发布首条公告。

---

## 第 5 章 · 典型故障与公开事故：同步强依赖、未演练单点与静态缓存实现边界

以下对照两起运营方一手公开复盘、一组开源社区源码级缺陷审计，以及一组可由 `calc/18.py` 完整复算的示意推演。

![公开事故共同指向同步强依赖、未验证全站断连与静默停更](assets/18-dependency-mapping-hidden-couplings/fig-09.svg)

### 5.1 【公开事故】Google Cloud 2025-06-12 Service Control 全球中断：同步全局策略强依赖与状态页自锁

2025 年 6 月 12 日，Google Cloud、Google Workspace 与 Google Security Operations 发生全球 API 大面积 503 中断，核心中断持续 3 小时（10:49 PDT 至 13:49 PDT，状态页含部分产品残余积压的整体事件窗为 10:51 至 18:18 PDT）[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。这份一手复盘集中暴露了四重机制：

- **区域部署却共享全局秒级同步强依赖**：Google 外部 API 的鉴权与配额策略校验由按区域部署的核心二进制 `Service Control` 执行，其读取的区域 Spanner 策略元数据会在全球近乎实时同步。2025 年 5 月 29 日，一项新增配额校验逻辑随二进制逐区上线，因当时缺乏触发该分支的策略数据而在灰度期从未执行；代码既缺少空值错误处理，也未受默认关闭的特性开关保护[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。
- **空字段秒级全球扩散击穿多区隔离**：6 月 12 日约 10:45 PDT，一条含意外空字段（unintended blank fields）的自动化策略变更写入 Spanner 并在数秒内复制至全球所有区域。各区 `Service Control` 读入空字段后触发空指针进入崩溃循环，数十款 GCP 产品与 Workspace 的外部 API 同步返回 503。复盘中一条细节尤为发人深省：「Existing streaming and IaaS resources were not impacted」——既有流式连接与 IaaS 实例凭借静态存续保持运行，而被迫每次请求同步查 `Service Control` 的外部 API 入口全线瘫痪[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。
- **40 分钟完成旁路，大区撞上无退避惊群**：SRE 2 分钟介入、10 分钟定位根因，约 25 分钟准备好内置「red-button」旁路并在 40 分钟内完成全网推送，除 `us-central1` 外全部区域于 12:48 PDT 缓解。但 `us-central1` 任务集中重启缺乏随机指数退避，对底层 Spanner 表形成惊群（herd effect），团队限流任务创建并切往多区域数据库，历时约 2 小时 40 分钟才彻底恢复[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。
- **状态页与监控平面同船自锁**：Cloud Service Health 自身受本次中断波及，导致首条公开故障报告延迟约 1 小时才发出，部分托管在 GCP 上的客户监控也同步失明[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

Google 事后提出的七项整改中，五项核心架构措施——将 `Service Control` 模块化并支持 Fail-Open、对全局复制数据改为渐进式分批传播校验、关键二进制强制默认关闭特性开关、补齐随机指数退避、以及把状态通告与监控解耦到独立故障域——逐条印证了控制面隔离的核心红线[[20]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

### 5.2 【公开事故】Cloudflare 2023-11-02 PDX-04 断电中断：边缘数据面静态稳定与三活控制面隐蔽单点

2023 年 11 月 2 日 11:44 UTC 至 11 月 4 日 04:25 UTC，Cloudflare 控制面（仪表盘与 API）及日志分析服务发生严重中断，主力控制面至 11 月 2 日 17:57 UTC 方在欧洲灾备站恢复（逾 6 小时）[[21]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。该一手复盘同时提供了静态稳定的正面样板与隐蔽依赖的反面教材：

- **物理诱因与隐蔽外部盲区**：Cloudflare 控制面主要部署在俄勒冈州 Hillsboro 周边三座独立数据中心，耗时四年建成跨三座机房的主动-主动高可用集群。11 月 2 日 08:50 UTC，电力公司 PGE 计划外维护切断了 Flexential PDX-04 的一路市电；机房方启动 10 台发电机并同时保留另一路市电，未通知 Cloudflare。约 11:40 UTC，12,470 V 高压变压器发生接地故障，保护机制同时切断市电与全部 10 台发电机；标称 10 分钟的 UPS 蓄电池仅撑 4 分钟便失效，11:44 UTC 机房断电。12:48 UTC 发电机重启又遇多路断路器损坏且备件不足，Cloudflare 于 13:40 UTC 决定切往欧洲灾备站点[[21]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。
- **正面样板——边缘数据面零断流**：复盘确认「Throughout the incident, Cloudflare's network and security services continued to work as expected. While there were periods where customers were unable to make changes to those services, traffic through our network was not impacted.」控制面瘫痪逾 6 小时期间，全球边缘数据面依靠本地配置状态持续转发，客户业务流量未受影响[[21]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。
- **反面教材——从未整站断连漏掉的单机房隐蔽依赖**：尽管已建三机房高可用集群，日志系统被刻意排除在高可用集群之外，且新产品 GA 前未强制接入高可用集群，导致多个控制面服务暗中依赖位于 PDX-04 的非高可用组件。正如复盘坦承：此前只测试过下线 PDX-04 中的高可用部分，从未测试过将整座 PDX-04 机房完整离线，因而漏掉了这些隐藏在边界之外的关键依赖[[21]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)（Cloudflare 随后启动 Code Orange 并在 2025 年配置故障后演进为 Fail Small 体系，见本书 `PLT-08`）。

### 5.3 【公开事件·审计报告】CoreDNS RFC 8767 `serve_stale` 缺陷补齐与 Envoy ADS 静默死锁调查

以下社区缺陷均经 GitHub API 核实真实 `state`、`merged` 状态与合入日期，说明静态缓存并非打开开关即可高枕无忧。

- **CoreDNS `serve_stale` 六年补全（`#4309` / `#5131` / `#8070` / `#8411`）**：2020 年 11 月 24 日 Issue `#4309`（`irlevesque`，`closed`）提出按 RFC 8767 完善 `serve_stale`，指出当时的 `serve_stale`（后在 `#5131` 命名为默认 `immediate` 模式）会在向上游请求更新之前直接返回陈旧缓存，而非先向权威源查询最新记录[[22]](https://github.com/coredns/coredns/issues/4309)。2022 年 5 月 2 日 PR `#5131`（`atollena`，`merged`）新增 `REFRESH_MODE` 与 `verify` 模式[[23]](https://github.com/coredns/coredns/pull/5131)。由于 `verify` 在上游真失联时会卡住客户端直至 `forward` 的 1–2 s 超时，2026 年 5 月 6 日 PR `#8070`（`syedazeez337`，`merged`）新增 `VERIFY_TIMEOUT`（`serve_stale 1h verify 100ms`），超时即返旧值并在后台以 `prefetch=true` 续查[[24]](https://github.com/coredns/coredns/pull/8070)。2026 年 8 月 14 日 PR `#8411`（`houyuwushang`，`merged`）补齐最后两项控制：把硬编码的 `TTL = 0` 改为可配正数 TTL（RFC 8767 建议 30 s）并引入按条目冷却的 `FAILURE_RECHECK`（`serve_stale 1h verify 100ms 30s 30s`），显著压制陈旧查询与后台失败重试放大[[25]](https://github.com/coredns/coredns/pull/8411)。
- **Envoy ADS 指标过滤触发的静默更新死锁（`envoyproxy/envoy#9856`）**：2020 年 1 月 28 日提交的 Issue `#9856`（`dfjones`，截至 2026 年 12 月仍处于 `open` 状态）报告，在使用 ADS 协议配合 `envoyproxy/go-control-plane` 且配置 `stats_matcher` `inclusion_list` 时，Envoy 收到初始 Cluster 列表后停止接收后续 Cluster 更新，导致新增集群的 EDS 端点停滞[[26]](https://github.com/envoyproxy/envoy/issues/9856)。该缺陷凸显了静态稳定特有的观测风险：Envoy 不崩溃、存量流量继续 200，若无 `/config_dump` 版本戳对账监控，静默冻结会在紧要切流时刻才暴露。

### 5.4 【示意】双活电商结算链路的隐蔽依赖审计、灰度黑洞验证与静态稳定改造推演

以下为按机制构造的示意场景，数字为算例（全部可由 `python3 calc/18.py` 复算）。

某 3 AZ 在线结算平台主链路串联 5 个目标 99.99% 的核心微服务，峰值需求 120 单位，单实例稳态 500 req/s（200 线程池，基础耗时 45.0 ms）。季度演练前平台启动四级审计：
1. **清册与 Trace 对账**：CMDB 仅录 140 条边；接入 10% 采样 OTel `service_graph` 一周检出 158/200 条（79.0%），暴露订单路由同步调用仅部署在单 AZ、可用率 99.5% 的推荐评分服务 `risk-reco`。
2. **eBPF 全量抓流**：Cilium Hubble 抓流 48 小时将覆盖率推至 190/200（95.0%），新揪出 32 条未插桩边——含网关每请求同步查单区策略控制面（`TTL = 0`）、每日触发 20 次的外部税务 SaaS Webhook（旧 1% 采样 Trace 单日漏检率 81.79%）以及未开启陈旧续服的跨区 DNS 边。
3. **灰度黑洞证伪**：对 `risk-reco` 施加 1% 5 s 延迟与 1% 503 中止后 18 秒即触发中止护栏：SDK 默认 30,000 ms 超时按 Little 定律产生 15,022.5 线程并发需求（75.11× 池容量），且 503 降级分支因空字段缺陷出现 10% 失败（对应年停机 525.42 min）。
4. **静态稳定收口**：将 `risk-reco` 改为 50 ms 超时 + Envoy 熔断 + 常态演练静态默认值（缺陷率 0.2%，最坏线程占 47.5 / 23.75%，主链路可用率从 99.45026% 升至 99.94901%，年停机由 2,889.43 min 压至 268.00 min）；税务 Webhook 迁入 Outbox 异步解耦（100.00% 恢复至 262.75 min）；策略控制面改为本地磁盘 24 h LKG 快照 + `serve_stale` 并配 CoreDNS `serve_stale 24h verify 100ms 30s 30s`，后续 2 小时控制面全断演练中现存流量可用率从 0.00%（120.00 min 停机）跃升至 100.00%（计入 0.05% 新策略冻结为 99.95%）；3 AZ 预置由每区 40 单位（单区断连 150.0% 过载）扩至每区 60 单位（共 180 单位，+50.0% 冗余）并移除最后 1 个 99.9% 单区日志阻塞边，多 AZ 理论年停机由 527.17 min 兑现至 1.58 min（降低 334.6 倍）。

---

## 第 6 章 · Runbook：隐蔽依赖审计与控制面静态稳定自检清单

本清单用于季度容灾审计、新服务 GA 准入及控制面失联排障，所有阈值均可通过 `python3 calc/18.py` 复算。

- [ ] **复算主链路串联可用性与静态稳定基线**：运行 `python3 calc/18.py` 核算当前跳数、各依赖 SLA 与控制面缓存 TTL 的停机预算；任一非核心同步边拉低可用率 > 0.01 个百分点（或年停机增幅 > 50 min）即立项降级或异步化。
- [ ] **校验 OpenTelemetry `service_graph` 拓扑差集**：确认 Collector 使用新版 `service_graph` 并前置 `traceID` 一致性路由；查询 `sum by (client, server, connection_type) (rate(traces_service_graph_request_total[15m])) > 0` 并与 CMDB 清册求差集，出现未入档活跃边在 72 小时内补齐等级与降级策略。
- [ ] **用 Cilium Hubble 巡检未插桩公网与跨区边**：执行 `hubble observe --namespace <core-ns> --to-identity world --last 5000 -o json` 统计外部目的地并结合节点 `topology.kubernetes.io/zone` 核算跨 AZ 流量；未入白名单公网 SaaS 或非复制类跨 AZ 同步流占比 > 5% 标记为高危隐蔽耦合。
- [ ] **审计弱依赖超时上限与线程池余量**：扫描客户端配置，确认同步弱依赖超时 ≤ 50 ms（且不保留默认 30 s）；按 `QPS * (base_ms + timeout_ms) / 1000 / pool_size` 核算慢悬挂并发占比，超过 50% 即收紧超时或迁入 Outbox 异步队列。
- [ ] **按月执行 1%–5% 灰度黑洞测试**：对每条 Tier-1 弱依赖施加 Istio `VirtualService`（1% 5 s 延迟 + 1% 503 中止）或 Envoy Fault Filter，核验 `aborts_injected`/`delays_injected` 增长期间核心业务 5xx 增幅 < 0.05%、P99 增幅 < 60 ms；超限则撤回弱依赖认证。
- [ ] **核验负载均衡健康检查不含共享外部依赖且开启 Fail-Open**：审查 `/healthz` 与 Readiness 探针，剥离所有对共享数据库、配置中心或下游弱依赖的深探测；确认入口负载均衡已开启全机群失败 Fail-Open 保护。
- [ ] **验证数据面配置缓存禁用硬过期并落盘 LKG 快照**：核对网关、配置客户端、鉴权公钥与开关 SDK 同时满足三项——磁盘持久化 LKG 快照、`TTL ≥ 24 h` 叠加 `serve_stale`、冷启动优先加载本地快照；缺任一项按 `TTL = 0` 高危整改。
- [ ] **检查 CoreDNS RFC 8767 参数与 NodeLocal DNSCache 覆盖**：核对 `Corefile` 已配 `serve_stale 24h verify 100ms 30s 30s`（核实版本包含 PR `#5131`/`#8070`/`#8411`）且节点 `node-local-dns` 全覆盖；阻断上游权威 DNS 10 分钟验收既有域名解析成功率 100.00% 且无重试放大。
- [ ] **监控 Envoy xDS 静默停更与配置版本漂移**：执行 `kubectl exec -n <ns> <pod> -c istio-proxy -- curl -s localhost:15000/stats/prometheus | grep -E 'update_rejected|update_failure|connected_state'` 并对账 `/config_dump` 版本戳；`connected_state == 0` 持续 > 3 分钟或版本滞后 > 5 分钟立即告警并排查类似 `envoy#9856` 的 ADS 死锁。
- [ ] **核对代理层熔断上限与重连随机指数退避**：审查 Envoy `circuit_breakers`（`max_connections`、`max_pending_requests`、`max_retries`）及控制面重连客户端的 Jittered Exponential Backoff；存在无界并发或无抖动固定重试的组件暂缓进入主链路。
- [ ] **审计 3 AZ 静态稳定预置容量与整区断连演练**：核算单 AZ 失联存活容量比 `surviving_capacity / peak_demand ≥ 100%`（3 AZ 每区 ≥ 50% 峰值、总冗余 +50.0%）；季度执行覆盖高可用与日志/分析边车的整 AZ 出口黑洞，验收零云扩容调用、核心业务零 5xx。
- [ ] **验证观测告警与公开状态页的独立故障域**：确认告警引擎、Dead Man's Switch 心跳与状态页后台不依赖主生产集群、主区域 IAM 或主 API 网关；每半年演练主控制面断连，验收带外告警 ≤ 2 分钟触达、状态页首条通告 ≤ 10 分钟发出。

---

## 延伸阅读

### 本书相关篇章
- [PLT-05｜交付与自依赖｜CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上](./05-cicd-pipeline-resilience.md)
- [PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md)
- [PLT-17｜混沌与冷启动｜混沌工程实验设计与安全护栏：稳态假说、故障注入层次、自动中止与演练真效度](./17-chaos-engineering-game-days.md)
- [PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)
- [PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md)

### 兄弟书相关篇章
- [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](https://zyaochen.github.io/sre-runbook/15-dependency-governance/)
- [CTL-13｜变更控制｜配置秒级推送与毒丸防护：分阶段推送、配置校验、最后已知良好版本与全局开关](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/)
- [CTL-16｜变更控制｜功能开关与熔断开关：评估一致性、开关依赖、过期开关清理与开关系统自身故障](https://zyaochen.github.io/sre-control/16-feature-flags-kill-switch/)
- [OBS-04｜信号与采集｜eBPF 零侵入遥测工程：Socket/uprobe 协议解析、RingBuf 吞吐边界、TLS 明文捕获与探针开销门禁](https://zyaochen.github.io/sre-observability/04-ebpf-zero-code-telemetry/)
- [OBS-05｜信号与采集｜观测系统自身的独立故障域：Dead Man's Switch 心跳、带外控制面解耦、断网逃生通道与公开监控失明复盘](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)
- [OBS-12｜日志与链路｜分布式链路追踪与尾部采样：Head vs Tail Sampling 架构、按 TraceID 哈希汇聚与慢错请求 100% 留存算术](https://zyaochen.github.io/sre-observability/12-distributed-tracing-sampling/)
- [FAC-11｜灾害与故障域｜物理故障域：机房、楼、园区与可用区的距离、共享基础设施与相关故障](https://zyaochen.github.io/sre-facility/11-physical-fault-domains/)

---

## 参考文献

[1] Mike Furr (Amazon Builders' Library). Static stability using Availability Zones (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[2] Amazon Web Services. Availability with redundancy — Availability and Beyond: Understanding and Improving the Resilience of Distributed Systems on AWS (2021) [https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-redundancy.html](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-redundancy.html)

[3] Amazon Web Services. Availability with dependencies — Availability and Beyond: Understanding and Improving the Resilience of Distributed Systems on AWS (2021) [https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-dependencies.html](https://docs.aws.amazon.com/whitepapers/latest/availability-and-beyond-improving-resilience/availability-with-dependencies.html)

[4] Jacob Gabrielson (Amazon Builders' Library). Avoiding fallback in distributed systems (2019) [https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)

[5] Colm MacCárthaigh (Amazon Builders' Library). Reliability, constant work, and a good cup of coffee (2021) [https://aws.amazon.com/builders-library/reliability-and-constant-work/](https://aws.amazon.com/builders-library/reliability-and-constant-work/)

[6] David Yanacek (Amazon Builders' Library). Implementing health checks (2019) [https://aws.amazon.com/builders-library/implementing-health-checks/](https://aws.amazon.com/builders-library/implementing-health-checks/)

[7] Mike Ulrich (Google SRE Book). Chapter 22: Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[8] Google SRE Book. Appendix A: Availability Table (2016) [https://sre.google/sre-book/availability-table/](https://sre.google/sre-book/availability-table/)

[9] Justin J. Meza, Thote Gowda, Ahmed Eid et al. (Meta Platforms, USENIX OSDI '23). Defcon: Preventing Overload with Graceful Feature Degradation (2023) [https://www.usenix.org/conference/osdi23/presentation/meza](https://www.usenix.org/conference/osdi23/presentation/meza)

[10] OpenTelemetry Collector Contrib. Service Graph Connector (`service_graph`) README (2026) [https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/main/connector/servicegraphconnector/README.md](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/main/connector/servicegraphconnector/README.md)

[11] Cilium Documentation. Network Observability with Hubble (2026) [https://docs.cilium.io/en/stable/observability/hubble/](https://docs.cilium.io/en/stable/observability/hubble/)

[12] Cilium Documentation. Inspecting Network Flows with the CLI (`hubble observe`) (2026) [https://docs.cilium.io/en/stable/observability/hubble/hubble-cli/](https://docs.cilium.io/en/stable/observability/hubble/hubble-cli/)

[13] Envoy Proxy Documentation. xDS REST and gRPC protocol (2026) [https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)

[14] Envoy Proxy Documentation. Fault Injection HTTP Filter (2026) [https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/fault_filter)

[15] Envoy Proxy Documentation. Circuit breaking Architecture Overview (2026) [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)

[16] Istio Documentation. Traffic Management Tasks: Fault Injection (2026) [https://istio.io/latest/docs/tasks/traffic-management/fault-injection/](https://istio.io/latest/docs/tasks/traffic-management/fault-injection/)

[17] CoreDNS Documentation. `cache` Plugin (`serve_stale`) (2026) [https://coredns.io/plugins/cache/](https://coredns.io/plugins/cache/)

[18] D. Lawrence, W. Kumari, P. Sood (IETF). RFC 8767: Serving Stale Data to Improve DNS Resiliency (2020) [https://www.rfc-editor.org/rfc/rfc8767](https://www.rfc-editor.org/rfc/rfc8767)

[19] Kubernetes Documentation. Using NodeLocal DNSCache in Kubernetes Clusters (2026) [https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/)

[20] Google Cloud Service Health. Incident Report `ow5i3PPK96RduMcb1SsW`: Multiple GCP products are experiencing Service issues (2025) [https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)

[21] Cloudflare Blog. Post mortem on the Cloudflare Control Plane and Analytics Outage (2023) [https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)

[22] CoreDNS GitHub Issue `#4309` (`irlevesque`). [Cache] Add support for serving stale data according to RFC 8767 (2020) [https://github.com/coredns/coredns/issues/4309](https://github.com/coredns/coredns/issues/4309)

[23] CoreDNS GitHub Pull Request `#5131` (`atollena`). plugin/cache: Add refresh mode setting to serve_stale (2022) [https://github.com/coredns/coredns/pull/5131](https://github.com/coredns/coredns/pull/5131)

[24] CoreDNS GitHub Pull Request `#8070` (`syedazeez337`). feat(cache): add optional verify timeout to serve_stale (2026) [https://github.com/coredns/coredns/pull/8070](https://github.com/coredns/coredns/pull/8070)

[25] CoreDNS GitHub Pull Request `#8411` (`houyuwushang`). plugin/cache: configure stale TTL and failure recheck (2026) [https://github.com/coredns/coredns/pull/8411](https://github.com/coredns/coredns/pull/8411)

[26] Envoy Proxy GitHub Issue `#9856` (`dfjones`). Envoy and control-plane xDS over ADS protocol deadlock when filtering stats (2020) [https://github.com/envoyproxy/envoy/issues/9856](https://github.com/envoyproxy/envoy/issues/9856)

---

上一篇：[PLT-17｜混沌与冷启动｜混沌工程实验设计与安全护栏：稳态假说、故障注入层次、自动中止与演练真效度](./17-chaos-engineering-game-days.md) · [目录](./README.md) · 下一篇：[PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)
