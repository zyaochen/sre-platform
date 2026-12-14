# PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本

> **一句话**：SRE 若不把云成本纳入工程模型，财务就会在缺乏容灾上下文的情况下直接削减冗余容量；可行的解法是把跨 AZ 流量税、报童分位计算承诺、存储生命周期与孤儿回收，以及 3-AZ N+1 容灾余量统一折算为每万单基础设施成本，用单位业务经济学同时守住 SLO 与毛利空间。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何 100 Gbps 内部微服务按默认 3-AZ 随机路由每月产生 432,000 USD 跨区网费（双跳 LB 达 864,000 USD），启用 `PreferSameZone` 将 90% 流量留在本区可压至 64,800 USD，却会放大单 AZ 流量偏斜过载风险？
> - 为何追求「100% 预留承诺利用率」反而多花钱，按报童分位数 $`P(D > C^*) = 1 - d`$ 刻意允许 8.5% 谷底空转，有效节省率（ESR）反从 15.68% 升至 28.77%？
> - 为何给 1 PB 数据湖盲目开启 S3 Intelligent-Tiering 后，对象均值 150 KB 时月费反比 S3 Standard 贵 17.5%，而小于 128 KB 的小对象则既不被监控也不会自动降冷？
> - 为何订单翻倍时月总账单涨 65.0% 并不代表效率劣化，而砍掉每月 480,000 USD 的 3-AZ N+1 容灾余量后，一次 4 小时单 AZ 高峰故障就会造成 3,200,000 USD 利润损失？
>
> 使用方式：第 1 章拆解跨 AZ 双向计费、同区优先路由与 Kafka 就近消费；第 2 章推导并验证报童最优承诺与三层计算组合；第 3 章量化 EBS 切换、孤儿回收与 S3 小对象盈亏线；第 4 章建立多 AZ 边际可用性与单位业务成本模型；第 5 章复盘 Grab、Grafana Loki/S3、Cilium 与 Calico 真实案例及机制推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **跨 AZ 流量费是云平台最隐蔽的可靠性税**：AWS 对同区域跨可用区传输按双向各 0.01 USD/GB 计费，有效单价 0.02 USD/GB[[4]](https://aws.amazon.com/ec2/pricing/on-demand/)[[6]](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)。100 Gbps 持续流量（30 天 32.4 PB）在 3-AZ 随机路由（2/3 跨区）下月费 432,000 USD（年费 5,184,000 USD），双跳跨区 LB 达 864,000 USD/month。改用 `trafficDistribution: PreferSameZone`（90% 本区）可降至 64,800 USD/month（-85.0%，年省 4,406,400 USD），但单 AZ 流量偏斜至 45% 时本地利用率会从 65% 跳至 87.75%（延迟 2.86×）[[8]](https://kubernetes.io/docs/reference/networking/virtual-ips/)[[11]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/locality_weight)。
- **最优预留承诺由报童分位数 $`P(D > C^*) = 1 - d`$ 确定**：在 8,760 小时年度负荷曲线（纯按需 614,583 USD/year）与 1 年期 40% 折扣下，最优承诺落在 $`C^* = 1{,}282.9\text{ vCPU}`$（约 1,283 vCPU），覆盖率 83.6%、利用率 91.5%、ESR 达 28.77%（年费 437,794 USD），较 100% 利用率谷底策略（550.0 vCPU、518,223 USD、ESR 15.68%）多省 80,429 USD/year[[2]](https://www.finops.org/framework/capabilities/rate-optimization/)[[14]](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)。叠加 35% 峰值容错流量切往 Spot（65% 折扣+3% 重算损耗），总年费降至 415,266 USD，ESR 达 32.43%[[15]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)。
- **存储分层与孤儿回收是最先落地的零风险红利，但 S3 智能分层存在 198 KB 反转线**：500 TB EBS 从 `gp2`（0.10 USD/GB）迁至 `gp3`（0.08 USD/GB，含 3,000 IOPS/125 MB/s）月省 10,000 USD（-20.0%）[[16]](https://aws.amazon.com/ebs/pricing/)；清理孤儿卷、超 90 天快照、僵尸 LB 与空闲 EIP 可释放 36,988 USD/month（443,856 USD/year）。1 PB 数据湖启用 S3 Intelligent-Tiering 的监控费盈亏线为 197.63 KB（约 198 KB）：均值 2,000 KB 省 49.6%（11,600 USD/month），均值 150 KB 反贵 17.5%（27,017 USD/month），均值 64 KB 则低于 128 KB 门槛不监控不分层[[17]](https://aws.amazon.com/s3/pricing/)[[18]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intelligent-tiering-overview.html)。
- **3-AZ N+1 是多区容灾的性价比拐点**：400 节点峰值基线（单 AZ 99.90%、区域共因 $`\beta = 5\%`$）下，2-AZ 无余量伪多活年停机恶化至 1,024.45 min（99.8051%）；3-AZ N+1（600 节点、2.04M USD/year）将可用性提至 99.9947%（停机 27.70 min，1,687 USD/min），比 2-AZ N+1（2.58M USD）年省 540,000 USD；4-AZ N+2 受限于 26.28 min 共因底线，增量单价达 464,671 USD/min；双区域双活（4.56M USD，停机 2.63 min）增量单价 100,508 USD/min。
- **单位业务成本才是 SRE 与财务的共同语言**：遵循 FinOps Foundation 单位经济学与 FOCUS 规范[[1]](https://www.finops.org/framework/capabilities/unit-economics/)[[3]](https://focus.finops.org/)，月订单从 Q1 的 1.2 亿单涨至 Q4 的 2.4 亿单、总账单从 1.20M 升至 1.98M USD（+65.0%）时，每万单成本从 100.00 USD 降至 82.50 USD（-17.5%）。若砍掉 480,000 USD/month 的 N+1 余量，单次 4 小时高峰 AZ 故障损失 200 万单（3,200,000 USD），抹平 6.67 个月节约。

本篇落在全书「容量与经济性」维度的收口位置。前序 [PLT-13](./13-capacity-modeling-demand-forecast.md)、[PLT-14](./14-production-load-testing-shadowing.md) 与 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md) 解决了需求预测、压测拐点与云库存限流；本篇聚焦通用云平台网络、计算、存储的 FinOps 与容灾权衡。GPU 与每百万 Token 成本见 [AI-19](https://zyaochen.github.io/sre-ai-infra/19-ai-finops-unit-economics/)，可观测性遥测降本见 [OBS-20](https://zyaochen.github.io/sre-observability/20-observability-finops/)。

![云平台 FinOps 用四层闭环把可靠性与单位成本放进同一套算术](assets/16-cloud-finops-unit-economics/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何跨 AZ 网费有时比计算更贵？同区路由为何会引爆单区过载？ | 双向跨 AZ 计费、KEP-4444/3015、Envoy 溢出因子、Kafka KIP-392 | EKS CNO、`kubectl`、`calc/16.py` |
| 第 2 章 | Savings Plans 该买多少？为何 100% 承诺利用率反而多花钱？ | 报童分位 $`P(D>C^*)=1-d`$、ESR 曲线、SP+OD+Spot 三层组合 | Cost Explorer、Karpenter、`calc/16.py` |
| 第 3 章 | 哪些存储优化零风险？为何 S3 智能分层在小对象场景会反亏？ | `gp2→gp3`、四阶段孤儿 GC、128 KB 门槛与 198 KB 盈亏线 | `aws ec2/s3api`、Storage Lens |
| 第 4 章 | 多 AZ 冗余买到哪一层最划算？如何用单位成本与财务对齐？ | 共因可用性边际曲线、FOCUS、OpenCost、停机损失对冲 | OpenCost、FOCUS、`calc/16.py` |
| 第 5 章 | 跨区降本与云计费缺陷在真实线上如何触发账单失控或断流？ | Grab Kafka、Loki/S3 403 计费、Cilium/Calico 同区路由缺陷 | CloudTrail、Budget Alerts |
| 第 6 章 | 值班与季度 FinOps 评审如何按量化阈值逐项巡检并安全执行？ | 12 项量化阈值、dry-run 核验与防误删冷静期流程 | `aws ce`、`kubectl`、PromQL |

---

## 第 1 章 · 云账单最隐蔽的可靠性税：跨 AZ 流量费与同区优先路由的过载权衡

多可用区部署为无状态微服务、消息队列与数据库提供了单区容灾底座，但也把每一次随机跨区 RPC、每一次跨区消费拉取和每一次绕道 NAT Gateway 的对象存储访问变成了持续计费的流量税。

### 1.1 双向计费与双跳陷阱：100 Gbps 持续流量为何每月吃掉 43.2 万至 86.4 万美元

依据 AWS 公开定价与 2026 年 5 月发布的 Amazon EKS 容器网络可观测性文档（核对于 2026 年 12 月），同一 AWS Region 内不同可用区之间的 EC2、RDS、ElastiCache 及弹性网卡私网传输，在发送端（`InterZone-Out`）与接收端（`InterZone-In`）各收 0.01 USD/GB，单次跨区交换有效单价为 0.02 USD/GB[[4]](https://aws.amazon.com/ec2/pricing/on-demand/)[[5]](https://aws.amazon.com/blogs/architecture/overview-of-data-transfer-costs-for-common-architectures/)[[6]](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)。此外存在两条常见陷阱：即使源与目标位于同一 AZ，若误经公网 IP 或 Elastic IPv4 互通，仍按双向 0.01 USD/GB 收费[[4]](https://aws.amazon.com/ec2/pricing/on-demand/)；若内部调用穿过开启跨区均衡的 NLB 或 `NodePort`（Instance 模式目标组），请求从 AZ-A 跳至 AZ-B 节点再转发回 AZ-A 后端，会触发两跳计费，单次交换达到 0.04 USD/GB（同 VPC 内经私网 IP 在 ALB 与 EC2 间跨区传输免费，但经 `NodePort` 转发至异区 Pod 仍触发 EC2 间跨区计费）。

按十进制网络口径（$`1\text{ GB} = 10^9\text{ B}`$），100 Gbps 持续流量（12.5 GB/s）在 30 天（2,592,000 s）内的总传输量为：

$$V_{\text{total}} = \frac{100\text{ Gbps}}{8} \times 30 \times 86{,}400\text{ s} = 32{,}400{,}000\text{ GB/month} = 32.4\text{ PB/month}$$

在 3 个等权 AZ 中，默认随机路由跨 AZ 比例为 $`2/3 \approx 66.67\%`$；两跳独立跨区 LB 的期望跨区因子为 $`4/3 \approx 133.33\%`$。下表汇总 `calc/16.py` 五种路由策略的费用对比：

| 路由策略 | 跨 AZ 流量比例 | 月跨 AZ 流量（百万 GB） | 月度跨 AZ 费用（USD） | 年度跨 AZ 费用（USD） | 较随机路由变化 |
|---|---:|---:|---:|---:|---:|
| 3-AZ 双跳跨区 LB（4/3 跨区因子） | 133.33% | 43.20 | 864,000 | 10,368,000 | +100.0% |
| 3-AZ 默认随机路由（2/3 跨区） | 66.67% | 21.60 | 432,000 | 5,184,000 | +0.0% |
| TAR 启发式半退化（35% 跨区） | 35.00% | 11.34 | 226,800 | 2,721,600 | -47.5% |
| `PreferSameZone` 同区优先（90% 本区） | 10.00% | 3.24 | 64,800 | 777,600 | -85.0% |
| 严格同区隔离（98% 本区） | 2.00% | 0.65 | 12,960 | 155,520 | -97.0% |

![同区优先路由把 100 Gbps 月跨区网费从 43.2 万压到 6.48 万美元](assets/16-cloud-finops-unit-economics/fig-02.svg)

按单台通用节点月均 250 USD 换算，默认随机路由每年 5,184,000 USD（约 5.18M USD，月 432.0k USD）的跨区网费等价于 1,728 台计算节点的全年租金，确会出现网费高于算力账单的倒挂；双跳跨区 LB 更达月 864.0k USD（年约 10.37M USD），TAR 启发式半退化仍需月 226.8k USD（年约 2.72M USD）。切换为 `PreferSameZone`（留 10% 跨区余量承接滚动发布与局部溢出）后，月费降至 64,800 USD（64.8k USD），单月省 367,200 USD（367.2k USD）、年省 4,406,400 USD（-85.0%）。继续压至 98% 同区虽可降至 12,960 USD（12.96k USD），但边际多省仅 51,840 USD/month，却会显著放大单区过载风险。

另一隐蔽出血点是 NAT Gateway。按 AWS VPC 公开定价（US-East-1，2026-12），单个 NAT Gateway 小时费 0.045 USD/h、数据处理费 0.045 USD/GB[[19]](https://aws.amazon.com/vpc/pricing/)。私有子网节点若未配置免费 VPC Gateway Endpoint，而是经 3 个 AZ 的 NAT Gateway 访问同区域 S3 拉取 100 TB/month（100,000 GB），月费为 97.20 USD 小时费加 4,500.00 USD 处理费，合计 4,597.20 USD/month；若路由表还跨 AZ 指向异区 NAT Gateway，单价再叠加 0.02 USD/GB 至 0.065 USD/GB。改走 S3 Gateway Endpoint 的月度处理费为 0.00 USD/month[[5]](https://aws.amazon.com/blogs/architecture/overview-of-data-transfer-costs-for-common-architectures/)[[19]](https://aws.amazon.com/vpc/pricing/)。

### 1.2 从 Topology Aware Routing 到 `trafficDistribution: PreferSameZone`：启发式退化与单 AZ 偏斜过载

Kubernetes 社区迭代了两代拓扑路由原语。第一代 Topology Aware Routing（TAR）通过注解 `service.kubernetes.io/topology-mode: Auto` 启用，EndpointSlice 控制器按各 AZ 可分配 CPU（allocatable CPU）占比写入 `hints.forZones`[[7]](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/)。但其内置保守护栏：只要端点数少于可用区数、副本分布无法在过载阈值内对齐各区 CPU 占比，或任一端点缺少 hint，控制面或 `kube-proxy` 就会静默退回全集群随机转发，且无显式告警[[7]](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/)。

第二代原语是 Service 字段 `spec.trafficDistribution`。KEP-4444 在 Kubernetes v1.30 引入 Alpha、v1.31 晋升 Beta、v1.33 达到 Stable（GA），提供初始值 `PreferClose`[[9]](https://github.com/kubernetes/enhancements/blob/master/keps/sig-network/4444-service-traffic-distribution/README.md)；随后 KEP-3015（v1.33 Alpha、v1.34 Beta、v1.35 Stable）将其重命名/明确为 `PreferSameZone`，将 `PreferClose` 标记为已弃用别名，并新增可安全回退的 `PreferSameNode`[[8]](https://kubernetes.io/docs/reference/networking/virtual-ips/)[[10]](https://github.com/kubernetes/enhancements/blob/master/keps/sig-network/3015-prefer-same-node/README.md)。`PreferSameZone` 语义简单确定：本 AZ 有健康端点则全部发往本 AZ，无健康端点则回退其他 AZ；但若同一 Service 同时残留旧注解 `service.kubernetes.io/topology-mode: Auto`，旧注解优先生效并屏蔽 `trafficDistribution`[[8]](https://kubernetes.io/docs/reference/networking/virtual-ips/)。上线时需删除旧注解并配合 `topologySpreadConstraints`（`maxSkew: 1`）约束三区均衡调度：

```yaml
apiVersion: v1
kind: Service
metadata:
  name: order-pricing
  namespace: commerce
spec:
  selector: { app: order-pricing }
  trafficDistribution: PreferSameZone   # 需同步移除 topology-mode 旧注解
  ports: [{ name: grpc, port: 8080, targetPort: 8080 }]
---
# Deployment template.spec 内配套三区均匀分布约束
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: topology.kubernetes.io/zone
    whenUnsatisfiable: DoNotSchedule
    labelSelector: { matchLabels: { app: order-pricing } }
```

确定性同区路由把单 AZ 偏斜过载风险交给了平台侧。假设 3-AZ 服务稳态均值利用率 $`u_0 = 65\%`$、三区 Pod 严格等分（33.33%），当入口不均或本区长连接调用方导致 AZ-A 流量占比 $`s_A`$ 抬升时，本地利用率 $`u_{\text{local}} = 3 u_0 s_A`$ 与 M/M/1 排队延迟倍数 $`(1-u_0)/(1-u_{\text{local}})`$ 如下（`calc/16.py` 输出）：

| AZ-A 承接流量占比 $`s_A`$ | AZ-A 本地利用率 $`u_{\text{local}}`$ | M/M/1 排队延迟倍数 | 线上风险状态 |
|---:|---:|---:|---|
| 33.3%（均衡） | 65.00% | 1.00× | 正常稳态 |
| 38.0%（轻度偏斜） | 74.10% | 1.35× | p99 抬头，观察 HPA |
| 42.0%（中度偏斜） | 81.90% | 1.93× | 延迟近翻倍，逼近饱和 |
| 45.0%（显著偏斜） | 87.75% | 2.86× | 重试放大与超时级联 |
| 48.0%（重度偏斜） | 93.60% | 5.47× | 排队积压，SLO 违约 |
| 50.0%（半数入单区） | 97.50% | 14.00× | 本地崩溃，另两 AZ 仅 48.75% |

![跨区 LB 双跳让单次调用付 0.04 美元，同区优先须防单区偏斜过载](assets/16-cloud-finops-unit-economics/fig-03.svg)

要避免「本区亚健康闷死、邻区闲置」的极端工况，需要在服务网格或 L7 代理侧叠加带健康度感知的平滑溢出。以 Envoy Locality Weighted Load Balancing 为例，Envoy 按可用度 $`\text{availability}(L_X) = 100 \times \text{overprovisioning\_factor} \times (\text{available}_X / \text{total}_X)`$ 动态折算权重[[11]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/locality_weight)：

$$\text{effective\_weight}(L_X) = \text{locality\_weight}_X \times \min\!\bigl(100,\; \text{availability}(L_X)\bigr), \quad \text{load}(L_X) = \frac{\text{effective\_weight}(L_X)}{\sum_{c} \text{effective\_weight}(L_c)}$$

默认 `overprovisioning_factor` 为 1.4（配置值 `140`）[[11]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/locality_weight)：只要本区健康端点维持在 $`100/1.4 \approx 71.43\%`$ 以上就保持零跨区溢出；一旦跌破 71.43%（如滚动更新叠加异常摘除），Envoy 即按缺口平滑把超额请求溢流到 Priority 1 邻区。

```yaml
common_lb_config:
  locality_weighted_lb_config: {}
load_assignment:
  cluster_name: order_pricing
  policy: { overprovisioning_factor: 140 }  # 健康度 < 71.43% 触发平滑跨区溢出
  endpoints:
    - { locality: { zone: use1-az1 }, priority: 0, load_balancing_weight: 100 }
    - { locality: { zone: use1-az2 }, priority: 1, load_balancing_weight: 50 }
    - { locality: { zone: use1-az3 }, priority: 1, load_balancing_weight: 50 }
outlier_detection: { consecutive_5xx: 5, interval: 10s, base_ejection_time: 30s, max_ejection_percent: 35 }
```

关于 Kubernetes 服务转发与东西向网格底层实现，参见 [NET-15](https://zyaochen.github.io/sre-network/15-k8s-service-ebpf/) 与 [NET-16](https://zyaochen.github.io/sre-network/16-gateway-service-mesh/)。

### 1.3 有状态中间件的跨区大户：Kafka KIP-392 就近消费与 VPC 端点排障

在 3-AZ、$`\text{RF}=3`$ 的 Kafka 集群中，每写入 1 GB 消息默认产生三段跨 AZ 流量：生产写 Leader（$`2/3\text{ GB}`$）、Leader 向另外两区 Follower 复制（固定 $`2.00\text{ GB}`$ 物理底线），以及 $`F`$ 个消费组从 Leader 拉取（$`\frac{2}{3}F\text{ GB}`$）。Apache Kafka 自 KIP-392 起允许消费者从同 AZ 的 ISR Follower 拉取不超过 High Watermark 的已提交数据：Broker 配置 `broker.rack` 与 `replica.selector.class=org.apache.kafka.common.replica.RackAwareReplicaSelector`，消费者配置 `client.rack`，即可将消费跨区流量压向零[[12]](https://cwiki.apache.org/confluence/display/KAFKA/KIP-392%3A+Allow+consumers+to+fetch+from+closest+replica)[[13]](https://engineering.grab.com/zero-traffic-cost)。下表为 `calc/16.py` 按扇出度 $`F`$ 的对账：

| 消费组扇出度 $`F`$ | 默认 Leader 消费跨 AZ（GB / 1 GB 写入） | 开启 KIP-392 跨 AZ（GB / 1 GB 写入） | 跨 AZ 流量降幅 |
|---:|---:|---:|---:|
| 1 | 3.33 | 2.67 | 20.00% |
| 2 | 4.00 | 2.67 | 33.33% |
| 3 | 4.67 | 2.67 | 42.86% |
| 5 | 6.00 | 2.67 | 55.56% |
| 8 | 8.00 | 2.67 | 66.67% |

启用 KIP-392 需把握三项边界：一是端到端延迟会增加一轮副本同步耗时（第 5.1 节实测最高 +500 ms）；二是机架标识需统一取 AWS 跨账号一致的物理 AZ ID（如 `use1-az1`），而非账户随机映射的逻辑 AZ Name；三是维护 Broker 前单靠迁走 Leader 不再清空读流量，还需驱逐其 Follower[[13]](https://engineering.grab.com/zero-traffic-cost)。机制细节另见 [DATA-16](https://zyaochen.github.io/sre-data/16-kafka-pulsar-log-stream/)。

排障定位方面，除 Cost Explorer 过滤 `DataTransfer-Regional-Bytes` 联合 VPC Flow Logs 离线关联外，Kubernetes 1.35+ 的 Amazon EKS 已支持基于 CloudWatch Network Flow Monitor 的 Container Network Observability，通过 eBPF 探针在 Flow Table 按 `Local AZ`、`Remote AZ` 与 Pod 维度近实时锁定 Top 跨 AZ 对话方与 NAT Gateway 流量来源[[6]](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)。

---

## 第 2 章 · 计算付费组合与承诺覆盖率算术：从报童分位数到三层弹性架构

FinOps Foundation 的 Rate Optimization 规范将成本拆为「用量优化（工程主导）」与「单价优化（中央池化采购）」[[2]](https://www.finops.org/framework/capabilities/rate-optimization/)。在计算承诺采购中，最常见也最昂贵的误区是把「承诺利用率 100%」当成考核指标。

### 2.1 为何「100% 承诺利用率」是伪最优：报童模型与 $`P(D > C^*) = 1 - d`$ 精确推导

AWS Savings Plans 要求承诺 1 年或 3 年的每小时固定支出，水位内享受折扣、超出按需补差、低于水位则空转作废[[2]](https://www.finops.org/framework/capabilities/rate-optimization/)[[14]](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)。令随机变量 $`D \ge 0`$ 表示小时计算需求，密度为 $`f(x)`$、累积分布 $`F(x) = P(D \le x)`$，按需单价 $`p_{\text{OD}}`$、折扣率 $`d \in (0, 1)`$，则采购承诺水位 $`C`$ 的期望小时总成本为：

$$E[\text{Cost}(C)] = p_{\text{OD}}(1 - d)C + p_{\text{OD}} \int_{C}^{\infty} (x - C) f(x)\,dx$$

按莱布尼茨法则对 $`C`$ 求一阶与二阶导数（下界被积项 $`(C - C)f(C) = 0`$）：

$$\frac{d\,E[\text{Cost}(C)]}{dC} = p_{\text{OD}}\!\left[(1 - d) - P(D > C)\right], \qquad \frac{d^2\,E[\text{Cost}(C)]}{dC^2} = p_{\text{OD}}\,f(C) \ge 0$$

目标函数全局为凸，令一阶导数为零即得报童（Newsvendor）最优承诺覆盖分位数公式：

$$P(D > C^*) = 1 - d \iff F(C^*) = d$$

直觉十分清晰：每追加 1 单位承诺，每小时多付 $`1 - d`$ 的确定成本，而在需求超过 $`C`$ 的小时（概率 $`P(D > C)`$）可省下 1 单位按需费；两者相等时总成本严格触底。校验边界：$`d \to 0`$ 时 $`P(D > C^*) \to 1 \Rightarrow C^* \to D_{\min}`$（无折扣不买承诺）；$`d \to 1`$ 时 $`P(D > C^*) \to 0 \Rightarrow C^* \to D_{\max}`$（近免费则买满峰值）；常见 1 年期 40% 折扣下 $`P(D > C^*) = 0.60`$，最优点允许全年 40% 的谷底小时出现部分空转。

FinOps Foundation 用有效节省率（Effective Savings Rate, ESR）同时惩罚低覆盖（按需暴露）与低利用（空转浪费）[[2]](https://www.finops.org/framework/capabilities/rate-optimization/)：

$$\text{ESR} = \frac{\text{All-On-Demand Cost} - \text{Actual Blended Cost}}{\text{All-On-Demand Cost}} \times 100\%$$

### 2.2 8,760 小时年度负荷曲线验证：Compute SP、EC2 Instance SP 与超买反亏拐点

用 `calc/16.py` 构造含昼夜、周末、季节与 12 天大促尖峰的 8,760 小时负荷曲线：$`D_{\min} = 550.0\text{ vCPU}`$、均值 $`\bar{D} = 1{,}403.2\text{ vCPU}`$、峰值 $`D_{\max} = 2{,}676.6\text{ vCPU}`$，按示意按需单价 0.05 USD/vCPU-hour 计，全按需年费 614,583 USD。AWS Compute Savings Plans 最高省 66% 且跨实例族/区域/Fargate/Lambda 通用，EC2 Instance Savings Plans 最高省 72% 但限定区域与实例族[[27]](https://docs.aws.amazon.com/savingsplans/latest/userguide/plan-types.html)。四档示意折扣的理论分位与网格穷举对账如下：

| 承诺方案（示意折扣 $`d`$） | 溢出概率 $`1-d`$ | 理论 $`C^*`$（vCPU） | 网格验证（vCPU） | 最优年费（USD） | 覆盖率 | 利用率 | 最优 ESR | 谷底 ESR | 较谷底多省（USD/年） |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 年 Compute SP ($`d=28\%`$) | 72% | 1,142.2 | 1,140 | 501,668 | 77.0% | 94.6% | 18.37% | 10.98% | 45,463 |
| 1 年 EC2 Instance SP ($`d=40\%`$) | 60% | 1,282.9 | 1,285 | 437,794 | 83.6% | 91.5% | 28.77% | 15.68% | 80,429 |
| 3 年 Compute SP ($`d=52\%`$) | 48% | 1,413.2 | 1,415 | 367,048 | 88.6% | 88.0% | 40.28% | 20.38% | 122,266 |
| 3 年 EC2 Instance SP ($`d=62\%`$) | 38% | 1,539.3 | 1,540 | 302,437 | 92.5% | 84.3% | 50.79% | 24.30% | 162,788 |

以 1 年期 EC2 Instance SP（$`d = 40\%`$）为例，保守只买谷底 550.0 vCPU（覆盖率 39.2%、利用率 100.0%）年费为 518,223 USD、ESR 仅 15.68%；买到报童最优点 1,282.9 vCPU（约 1,283 vCPU）后，虽然利用率降至 91.5%，覆盖率跃升至 83.6%，年费压至 437,794 USD、ESR 达 28.77%，净多省 80,429 USD/year。完整扫描曲线如下：

| 承诺水位 $`C`$（vCPU） | 0 | 600 | 800 | 1,000 | 1,150 | 1,283 | 1,400 | 1,600 | 1,800 | 2,000 | 2,400 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 年度总费（USD） | 614,583 | 509,675 | 477,329 | 452,278 | 441,234 | 437,794 | 440,666 | 457,238 | 488,057 | 530,360 | 631,236 |
| 覆盖率（%） | 0.0% | 42.7% | 56.5% | 69.2% | 77.4% | 83.6% | 88.2% | 94.0% | 97.6% | 99.2% | 99.9% |
| 承诺利用率（%） | 0.0% | 99.9% | 99.2% | 97.1% | 94.4% | 91.5% | 88.4% | 82.5% | 76.0% | 69.6% | 58.4% |
| 有效节省率 ESR | 0.00% | 17.07% | 22.33% | 26.41% | 28.21% | 28.77% | 28.30% | 25.60% | 20.59% | 13.70% | -2.71% |

![预留覆盖在报童分位达最优 ESR，超买至 2400 vCPU 反亏 2.71%](assets/16-cloud-finops-unit-economics/fig-04.svg)

曲线不对称性说明两点：第一，$`C \in [1{,}150, 1{,}400]`$ 区间 ESR 稳定在 28.21%–28.77%，工程采购取 $`0.95\,C^*`$ 即可兼顾收益与安全边际；但盲目追 99.9% 覆盖率超买至 2,400 vCPU 时，利用率跌到 58.4%、年费 631,236 USD，ESR 反亏 -2.71%（多花 16,653 USD）。第二，为防 3 年锁定阻碍 x86 向 ARM Graviton 迁移，成熟团队采用阶梯滚动采购（Laddering）：半数底盘买 3 年 Compute SP 保架构自由度，中段买按季度到期的 1 年 EC2 Instance SP 随需求回调。

### 2.3 基线预留 + 按需缓冲 + 容错 Spot 三层组合与中断护栏

在 $`C^*`$ 之上的突发波峰，可将延迟敏感的在线核心交由按需（或 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md) 的 ODCR）兜底，把无状态弹性副本、离线批处理与 CI 切往 Spot。AWS EC2 在回收前通过 IMDS 与 EventBridge 提供 2 分钟中断通知[[15]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)。在 `calc/16.py` 中，将高于 $`C^* = 1{,}282.9\text{ vCPU}`$ 突发算力的 35% 交由 Spot（示意 65% 折扣+3% 检查点重算与摘流损耗）：承诺层 337,144 USD + Spot 层 12,700 USD + 按需层 65,422 USD = 415,266 USD/year，较纯按需年省 199,317 USD，综合 ESR 达 32.43%。

![基线预留、稳态按需与容错 Spot 分层把 ESR 推升至 32.43%](assets/16-cloud-finops-unit-economics/fig-05.svg)

```yaml
apiVersion: karpenter.sh/v1
kind: NodePool
metadata: { name: stateless-spot-burst }
spec:
  weight: 20   # 低于 On-Demand/SP 基线池 (weight: 80)，仅承接无状态波峰
  template:
    spec:
      requirements:
        - { key: karpenter.sh/capacity-type, operator: In, values: ["spot", "on-demand"] }
        - { key: karpenter.k8s.aws/instance-family, operator: In, values: ["m6i", "m6a", "m7i", "m7a", "c6i", "c7i"] }
      taints: [{ key: finops.platform/spot-only, value: "true", effect: PreferNoSchedule }]
  disruption: { consolidationPolicy: WhenEmptyOrUnderutilized, consolidateAfter: 3m, budgets: [{ nodes: "10%" }] }
```

落地护栏包含三条：Spot 池跨 ≥6 个实例族防同批回收（并校验 Spot→OD 回退链路，避开 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md) 所述限流缺陷）；监听 2 分钟通知后 5 秒内 `cordon`、90 秒内排空连接；数据库主从、etcd 与单副本有状态组件不入 Spot 池。扩缩容控制环时延与缓冲模型见 [CTL-09](https://zyaochen.github.io/sre-control/09-autoscaling-loops/) 与 [CTL-10](https://zyaochen.github.io/sre-control/10-predictive-scaling-headroom/)。

---

## 第 3 章 · 存储生命周期分层与孤儿资源自动回收：消灭零可靠性价值的静默漏水

存储代际升级与孤儿资源清理是零可靠性风险的优先降本项，但对象存储智能分层暗藏按对象计数的监控费反转线，需先算清对象体积分布再开启。

### 3.1 EBS 代际切换与零风险孤儿资源盘点

依据 AWS EBS 公开定价（US-East-1，2026-12），`gp2` 为 0.10 USD/GB-month 且 IOPS 与容量绑定（3 IOPS/GB）；现行 `gp3` 降至 0.08 USD/GB-month（-20.0%），每卷免费附带 3,000 IOPS 与 125 MB/s 吞吐，超额再独立加购[[16]](https://aws.amazon.com/ebs/pricing/)。500 TB（500,000 GB）存量 `gp2` 在线执行 `modify-volume` 迁至 `gp3`，月费从 50,000 USD 降至 40,000 USD，年省 120,000 USD 且零停机。

同时，未挂载 EBS 卷（按分配容量照常计费）、超 90 天过期快照（0.05 USD/GB-month）、零后端僵尸 LB 与未绑定公网 IPv4（0.005 USD/hour）不提供任何可靠性收益[[16]](https://aws.amazon.com/ebs/pricing/)[[19]](https://aws.amazon.com/vpc/pricing/)。`calc/16.py` 示意孤儿审计汇总如下：

| 孤儿资源类型 | 盘点规模（示意） | 公开计费基准（2026-12） | 月度浪费（USD） | 年度浪费（USD） |
|---|---|---|---:|---:|
| 未挂载 EBS `gp3` 孤儿卷 | 180 TB（180,000 GB） | 0.08 USD/GB-month | 14,400.00 | 172,800.00 |
| 超 90 天过期 EBS 快照 | 420 TB（420,000 GB） | 0.05 USD/GB-month | 21,000.00 | 252,000.00 |
| 零健康后端僵尸 ALB/NLB | 65 个 | 示意 20 USD/个·月基础费 | 1,300.00 | 15,600.00 |
| 未绑定空闲 Elastic IPv4 | 80 个 | 0.005 USD/h × 720 h | 288.00 | 3,456.00 |
| 合计零可靠性价值浪费 | — | — | 36,988.00 | 443,856.00 |

每年 443,856 USD 的纯浪费甚至超过第 2 章整套 1,400 vCPU 集群的报童最优年计算费（437,794 USD）。

### 3.2 S3 Intelligent-Tiering 的 128 KB 门槛与 198 KB 小对象陷阱

Amazon S3 Intelligent-Tiering 在对象连续 30 天未访问时自动转入 Infrequent Access（0.0125 USD/GB-month），90 天未访问转入 Archive Instant Access（0.004 USD/GB-month，无取回与转换费），并可选深冷归档至 Deep Archive（0.00099 USD/GB-month）[[17]](https://aws.amazon.com/s3/pricing/)[[18]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intelligent-tiering-overview.html)。但该服务收取 0.0025 USD / 1,000 对象·月的监控自动化费，且官方文档规定：小于 128 KB 的对象既不监控也不分层，始终停留在 Frequent Access（0.023 USD/GB-month）并免收监控费[[18]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intelligent-tiering-overview.html)。

以 1 PB（1,000,000 GB）数据湖（20% 热 / 30% 温 / 50% 冷）按 US-East-1 首档公开单价（0.023 USD/GB-month，未计入超 50 TB 阶梯降价）简化核算，每 GB 纯存储单价节省为：

$$\Delta p_{\text{storage}} = 0.023 - (0.20 \times 0.023 + 0.30 \times 0.0125 + 0.50 \times 0.004) = 0.01265\text{ USD/GB-month}$$

当对象均值 $`s \ge 128\text{ KB}`$ 时，每 GB 监控费为 $`(10^6 / s) \times (0.0025 / 1{,}000) = 2.5 / s`$，令两者相等得精确盈亏平衡体积：

$$s_{\text{breakeven}} = \frac{2.5}{0.01265} \approx 197.63\text{ KB}$$

因此均值落在 128–197.63 KB 的日志切片或小文件开启 Intelligent-Tiering 反而亏钱。下表为 `calc/16.py` 完整对账：

| 策略与对象平均体积 | 对象总数（百万） | 月分层存储费（USD） | 月监控费（USD） | 月总费用（USD） | 较 S3 Standard 变化 |
|---|---:|---:|---:|---:|---:|
| 全量 S3 Standard（对照组） | — | 23,000 | 0 | 23,000 | +0.0% |
| IT 分层 · 均值 2,000 KB（2 MB） | 500.0 | 10,350 | 1,250 | 11,600 | -49.6% |
| IT 分层 · 均值 500 KB | 2,000.0 | 10,350 | 5,000 | 15,350 | -33.3% |
| IT 分层 · 盈亏平衡点 198 KB（197.63 KB） | 5,060.0 | 10,350 | 12,650 | 23,000 | +0.0% |
| IT 分层 · 均值 150 KB（小对象陷阱） | 6,666.7 | 10,350 | 16,667 | 27,017 | +17.5% |
| IT 分层 · 均值 64 KB（<128 KB 不监控不分层） | 15,625.0 | 23,000 | 0 | 23,000 | +0.0% |

![对象均值低于 198 KB 时 S3 智能分层监控费反超存储省费](assets/16-cloud-finops-unit-economics/fig-06.svg)

工程对策：均值低于 512 KB 的桶先通过上游缓冲或离线 Compaction 合并为 ≥16 MB Parquet 块再分层；冷热规律明确的日志桶直接用确定性 Lifecycle 规则并配置 `ObjectSizeGreaterThan` 与未完成分段上传清理：

```json
{
  "Rules": [
    {
      "ID": "logs-lifecycle-tiering", "Status": "Enabled",
      "Filter": { "And": { "Prefix": "prod-logs/", "ObjectSizeGreaterThan": 262144 } },
      "Transitions": [{ "Days": 30, "StorageClass": "STANDARD_IA" }, { "Days": 90, "StorageClass": "GLACIER_IR" }],
      "Expiration": { "Days": 365 }
    },
    {
      "ID": "logs-mpu-gc", "Status": "Enabled",
      "Filter": { "Prefix": "prod-logs/" },
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    }
  ]
}
```

对象存储纠删码与元数据成本见 [DATA-18](https://zyaochen.github.io/sre-data/18-object-storage-ec-cache/)。

### 3.3 防误删的自动回收状态机：标记、冷静期、快照归档与 IaC 状态同步

孤儿清理不可直接硬删，否则会误伤冷备卷或引发 IaC 重建漂移（见 [PLT-02](./02-config-drift-reconciliation.md)）。生产回收器采用四阶段状态机：1）白名单过滤，跳过 `finops/keep=true`、`dr/role=cold-standby` 及近 7 天有卸载记录的卷；2）软标记与通知，写入 `finops/scheduled-gc=<date+14d>` 进入 14 天冷静期并通知 `owner`；3）归档再销毁，EBS 卷先创建 30 天自动过期最终快照确认 `completed` 后再删卷，LB 核验 14 天零流量再释放；4）对 `managed-by=terraform/opentofu` 资源自动提移除或 `removed` 块 PR，防下次 `apply` 复原。

---

## 第 4 章 · 多 AZ 冗余的边际可用性算术与单位业务成本治理

挤干无风险浪费后，SRE 需要用边际可用性与单位业务成本定量回答：多 AZ 冗余留到哪一层最划算，以及何时值得建设跨区域双活。

### 4.1 N+1 与 N+2 冗余的边际可用性收益：为何 3-AZ N+1 是甜点而 2-AZ 满载是伪多活

沿用 `calc/16.py` 示意基线：峰值需 $`N = 400`$ 台节点（3,000 USD/node-year，纯算力 1.20M USD/year）；单 AZ 年不可用率 $`u_{\text{AZ}} = 10^{-3}`$（99.90%，525.60 min/year）；区域级共因占比 $`\beta_{\text{reg}} = 5\%`$，给出区域共因底线 $`u_{\text{reg,cc}} = 5 \times 10^{-5}`$（26.28 min/year）与单区独立失效率 $`u_{\text{ind}} = 9.5 \times 10^{-4}`$；跨区域全球共因底线取 $`u_{\text{glob,cc}} = 5 \times 10^{-6}`$（2.63 min/year）。六种拓扑的满载可用性与成本对账如下：

| 容灾拓扑 | 总节点数 | 年网络/复制费（USD） | 年总成本（USD） | 满载可用性 | 年停机（min） | 较 1-AZ 省停机（min） | 相对 1-AZ 单价（USD/min） |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1-AZ 单区部署（无容灾） | 400 | 0 | 1,200,000 | 99.90000% | 525.60 | 0.00 | 基线 |
| 2-AZ 满载无余量（伪多活） | 400 | 120,000 | 1,320,000 | 99.80509% | 1,024.45 | -498.85 | 恶化（多花钱更不可用） |
| 3-AZ N+1（50% 冗余，推荐） | 600 | 240,000 | 2,040,000 | 99.99473% | 27.70 | 497.90 | 1,687 |
| 2-AZ N+1（100% 冗余） | 800 | 180,000 | 2,580,000 | 99.99491% | 26.75 | 498.85 | 2,766 |
| 4-AZ N+2（抗双 AZ 并发故障） | 800 | 300,000 | 2,700,000 | 99.99500% | 26.28 | 499.32 | 3,004（增量 464,671） |
| 双区域 3-AZ N+1 双活 | 1,200 | 960,000 | 4,560,000 | 99.99950% | 2.63 | 522.97 | 6,425（增量 100,508） |

![3-AZ N+1 性价比最优，跨区双活每省 1 分钟停机需 10 万美元](assets/16-cloud-finops-unit-economics/fig-07.svg)

四条定量判断清晰浮现：1）2-AZ 满载无余量任一区宕机即 200% 过载，串联不可用率把停机拉长至 1,024.45 min（99.8051%），属于花钱买劣化；2）3-AZ N+1 仅用 50% 冗余（600 节点）就把年停机压到 27.70 min（1,687 USD/min），比 2-AZ N+1（800 节点、2.58M USD）年省 540,000 USD；3）4-AZ N+2 撞上 26.28 min 区域共因天花板，多花 660,000 USD/year 只省 1.42 min（增量 464,671 USD/min，约 464.7k USD/min）；4）双区域双活多花 2,520,000 USD/year 省下 25.07 min（增量 100,508 USD/min，约 100.5k USD/min），仅当每分钟全站停机损失高于约 100,000 USD/min 时才具备正向 ROI。物理设施可用性见 [FAC-04](https://zyaochen.github.io/sre-facility/04-tier-availability-math/)，单区撤离 RTO 算术见 [PLT-19](./19-cloud-provider-outage-evacuation.md)。

### 4.2 单位业务成本（Unit Economics）与 FOCUS/OpenCost 分摊闭环

FinOps Foundation Unit Economics 规范主张用「每万单 / 每百万活跃用户基础设施成本」替代裸总账单评估效率[[1]](https://www.finops.org/framework/capabilities/unit-economics/)。数据闭环依赖两个开源底座：一是 FinOps Foundation 的 **FOCUS** 规范，将多云账单统一到 `EffectiveCost`（含预留摊销）与 `CommitmentDiscountStatus` 等标准列，消除财务现金流与工程标价的口径打架[[3]](https://focus.finops.org/)；二是 CNCF **OpenCost**，在多租户 Kubernetes 集群（[PLT-11](./11-multi-tenancy-noisy-neighbors.md)）中按 `namespace`/`app`/`cost-center` 将节点、存储、负载均衡与空闲成本分摊回业务线[[20]](https://www.opencost.io/docs/)。

```sql
-- 基于 FOCUS EffectiveCost 关联订单表输出月度分项每万单成本
WITH infra AS (
  SELECT DATE_TRUNC('month', ChargePeriodStart) AS m,
         CASE WHEN Tags['finops/role'] = 'dr-headroom' THEN 'n1_headroom'
              WHEN ServiceCategory = 'Networking' AND ChargeDescription LIKE '%InterZone%' THEN 'cross_az'
              WHEN ServiceCategory = 'Storage' THEN 'storage' ELSE 'compute' END AS bucket,
         SUM(EffectiveCost) AS usd
  FROM focus_billing_export WHERE ChargeCategory = 'Usage' GROUP BY 1, 2
), orders AS (
  SELECT DATE_TRUNC('month', order_ts) AS m, COUNT(*) / 10000.0 AS orders_10k
  FROM dw_completed_orders GROUP BY 1
)
SELECT i.m, i.bucket, ROUND(i.usd, 2) AS monthly_usd, ROUND(i.usd / o.orders_10k, 2) AS usd_per_10k
FROM infra i JOIN orders o ON i.m = o.m ORDER BY 1, 2;
```

下表展示 `calc/16.py` 中订单量从 Q1（1.2 亿单）翻倍至 Q4（2.4 亿单）的单位成本演变（示意算例）：月总账单从 1.20M 涨至 1.98M USD（+65.0%），但每万单成本从 100.00 USD 降至 82.50 USD（-17.5%）：

| 成本分项 | Q1 月支出（USD） | Q1 每万单（USD） | Q4 月支出（USD） | Q4 每万单（USD） | 单价变化 | 核心驱动动作 |
|---|---:|---:|---:|---:|---:|---|
| 基础计算 | 540,000 | 45.00 | 960,000 | 40.00 | -11.1% | 按需为主 → 报童 SP + 峰值 Spot |
| 跨 AZ 网络传输 | 288,000 | 24.00 | 240,000 | 10.00 | -58.3% | 随机路由 → `PreferSameZone` + KIP-392 |
| 存储与孤儿浪费 | 192,000 | 16.00 | 300,000 | 12.50 | -21.9% | 清孤儿卷/快照 + `gp2→gp3` + S3 分层 |
| 3-AZ N+1 容灾余量 | 180,000 | 15.00 | 480,000 | 20.00 | +33.3% | 补齐早期 2-AZ 缺口，筑牢 3-AZ N+1 |
| 合计 | 1,200,000 | 100.00 | 1,980,000 | 82.50 | -17.5% | 总量 +65.0%，单位成本 -17.5% |

![订单翻倍时总账单涨 65%，但每万单成本从 100 降至 82.50 美元](assets/16-cloud-finops-unit-economics/fig-08.svg)

平台在 Q4 每万单 82.50 USD 的成本结构中，基础计算 40.00 USD（月 960k USD，占 48.5%）、跨 AZ 网络 10.00 USD（月 240k USD，占 12.1%）、存储与分层 12.50 USD（月 300k USD，占 15.2%）、3-AZ N+1 容灾余量 20.00 USD（月 480k USD，占 24.2%，守住 4h 故障免亏 3.2M USD）。将网络与存储的结构性浪费压出 17.50 USD/万单后，拿出 5.00 USD/万单反哺补齐完整 3-AZ N+1，最终同时实现可用性跃升与单位成本净降 17.5%。

### 4.3 用业务停机损失守住容灾红线：为何一刀切砍 N+1 属于伪节约

若预算评审提出砍掉 Q4 这 480,000 USD/month 的 N+1 容灾余量，只需对照业务停机损失：月 2.4 亿单在高峰时段（1.5× 均值）每小时成交 500,000 单；按示意单笔净贡献毛利 1.60 USD 核算，失去 N+1 后一次 4 小时单 AZ 高峰故障直接流失 200 万单：

$$\text{单次故障直接毛利损失} = 500{,}000\text{ 单/h} \times 4\text{ h} \times 1.60\text{ USD/单} = 3{,}200{,}000\text{ USD}$$

一次 4 小时事故即抹平 $`3{,}200{,}000 / 480{,}000 \approx 6.67\text{ 个月}`$ 的名义节约。把容灾余量单列科目、并与期望停机损失直接对冲，才能阻止把容灾缓冲区当成「空闲浪费」砍掉。容量过载与公有云失效基础另见 [SRE-10](https://zyaochen.github.io/sre-runbook/10-capacity-overload/) 与 [SRE-22](https://zyaochen.github.io/sre-runbook/22-cloud-also-fails/)。

---

## 第 5 章 · 典型故障与公开事故：跨区流量、云计费陷阱与同区路由实现缺陷

云平台 FinOps 事故分两类：一类是默认配置与计费模型引发账单失控，另一类是开启同区路由降本后触发数据面插件缺陷导致断流或降本静默失效。

### 5.1 【厂商公告】Grab 3-AZ Kafka 跨区费用占半壁与 KIP-392 就近消费实战（2023-07）

- **来源与时间**：Grab 实时流团队（Coban）工程师 Fabrice Harbulot 与 Quang Minh Tran 于 2023 年 7 月 7 日发布的官方工程实践《Zero traffic cost for Kafka consumers》[[13]](https://engineering.grab.com/zero-traffic-cost)。
- **问题与改造**：Grab 在 AWS 上以 3-AZ、3 副本（`1 rack = 1 AZ`）运行 Kafka，默认消费仅读 Leader 导致 67% 概率跨 AZ，跨 AZ 网费占其整个 Kafka 平台总成本的一半（主力为消费扇出）。团队升级至 Kafka 3.1 并落地 KIP-392 就近拉取：为避免不同 AWS 账户间逻辑 AZ Name 映射不一致，Broker 与内部 Golang SDK（以及 Flink、Kafka Connect）在启动时统一从 EC2 元数据读取物理 AZ ID 写入 `broker.rack` 与 `client.rack`，Broker 启用 `RackAwareReplicaSelector`[[13]](https://engineering.grab.com/zero-traffic-cost)。
- **结果与三条代价**：由于 AWS 双向计费，3 个月渐进灰度后在消费总量稳定的前提下全平台 Kafka 跨 AZ 流量下降 25%。团队同时披露三项权衡：端到端延迟增加最高 500 ms（延迟敏感流水线保留读 Leader）；Broker CPU 随消费 Pod 三区分布不均而倾斜；传统仅迁走分区 Leader 不再隔离维护节点的读流量[[13]](https://engineering.grab.com/zero-traffic-cost)。

### 5.2 【公开事故】Grafana Loki 默认桶名碰撞触发空 S3 桶 1,300 美元 403 账单与 AWS 计费修复（2024-04～08）

- **来源与时间**：Grafana Labs 2024 年 6 月 28 日安全公告[[21]](https://grafana.com/blog/2024/06/27/grafana-security-update-grafana-loki-and-unintended-data-write-attempts-to-amazon-s3-buckets/)与 AWS 2024 年 8 月 19 日完工公告[[22]](https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-no-charges-several-http-error-codes/)。
- **经过与根因**：2024 年 4 月，一名开发者新建私有空 S3 桶后两天内收到 1,300 USD 账单，源于外部账户海量未授权写入返回 `HTTP 403` 仍被计费。Grafana Labs 确认根因为 Loki Helm Chart 曾为本地 MinIO 测试把默认桶名硬编码为 `chunks`（及 `ruler`、`admin`），而 S3 桶名全局唯一，导致全球未改默认值的误配 Loki 集群集体冲击该桶（报告者临时放开公网写 30 秒即收到约 10 GB 数据）[[21]](https://grafana.com/blog/2024/06/27/grafana-security-update-grafana-loki-and-unintended-data-write-attempts-to-amazon-s3-buckets/)。
- **双边修复与启示**：Grafana 于 2024 年 4 月 9 日收到漏洞上报当日发布 Helm Chart `v6.1.0` 并在 5 月 6 日回移 `v5.48.0` 移除非 MinIO 默认桶名[[21]](https://grafana.com/blog/2024/06/27/grafana-security-update-grafana-loki-and-unintended-data-write-attempts-to-amazon-s3-buckets/)；AWS 于 5 月 13 日启动、8 月 19 日全面完成变更，来自个体 AWS 账户或 AWS Organization 外部的未授权 HTTP 403 请求不再计费[[22]](https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-no-charges-several-http-error-codes/)。该事件证明云计费本身构成「财务拒绝服务」攻击面：桶名需注入组织前缀与随机后缀，且账户需开启日级费用异常告警（防范同账户内 `CrashLoopBackOff` 写爆账单）。

### 5.3 【公开事件·审计报告】Cilium #41022/#47960 与 Calico #10430：`trafficDistribution` 降本配置如何反过来触发断流或静默失效（2025–2026）

通过 GitHub API 核验实时状态与合入日期（2026 年 12 月），下游 CNI / eBPF 代理对 `trafficDistribution` 的实现偏差暴露出两类典型故障：

1. **Cilium v1.18 缺失跨区回退致断流（`cilium/cilium#41022`，已修复）**：2025 年 8 月 8 日报告在 Cilium `v1.18.x` 启用 `trafficDistribution: PreferClose` 后，当本 AZ 无健康端点时连接直接失败而非回退全区[[23]](https://github.com/cilium/cilium/issues/41022)。维护者 `joamaki` 定位其遗漏了无匹配后端回退与缺失 hint 回退两条护栏，提交 `PR #41024` 于 2025 年 8 月 11 日合入（`merged`）并回移 `v1.18`[[24]](https://github.com/cilium/cilium/pull/41024)。
2. **Cilium 滚动发布期新 Pod 击穿全服务同区路由（`cilium/cilium#47960`，仍为 `open`）**：2026 年 8 月 14 日社区报告开启 `PreferClose/PreferSameZone` + `serviceTopology: true` 后，只要滚动发布中任意新 Pod 处于 `BackendStateMaintenance` 且无 zone hint，就会触发整条 Service 的 missing-hints 护栏，使全集群所有 AZ 瞬间退回跨区随机转发[[25]](https://github.com/cilium/cilium/issues/47960)。截至 2026 年 12 月该 Issue 仍处 `open` 未合入状态。
3. **Calico eBPF 代理因 Kubernetes 1.33 移除旧注解导致降本静默归零（`projectcalico/calico#10430`，已修复）**：2025 年 5 月 19 日报告 Kubernetes v1.33 移除 `ServicePort.HintsAnnotation()` 后，Calico `felix/bpf/proxy/topology.go::ShouldAppendTopologyAwareEndpoint()` 仍校验旧注解，导致新字段 `spec.trafficDistribution` 被完全忽略，直到 `PR #11751` 于 2026 年 2 月 13 日合入并回移 `release-v3.31` 才修复[[26]](https://github.com/projectcalico/calico/issues/10430)。

上线 `PreferSameZone` 前需做两项实测：排空单 AZ 后端验证零 `ECONNREFUSED` 回退，以及触发滚动发布观察跨区字节计数器不异常反弹。

### 5.4 【示意】大促前财务一刀切砍掉 N+1 余量与盲目全开 S3 智能分层引发的双重事故

以下为按机制构造的示意场景，数字为算例（与 `calc/16.py` 模型 3、模型 5 一致）。

某在线交易平台因订单翻倍致月总账单上涨 65.0%（1.20M → 1.98M USD），管理层在无单位成本看板情况下要求两周直降 25% 账单。平台团队匆忙执行两项动作：一是将 1 PB 日志快照桶（均值 150 KB、6,666.7M 对象）全量开启 S3 Intelligent-Tiering，次月存储费虽降至 10,350 USD，监控费却高达 16,667 USD，总费反升至 27,017 USD（+17.5%）；二是砍掉每月 480,000 USD 的 3-AZ N+1 容灾余量，把 600 节点缩为 2-AZ 满载 400 节点。两周后促销晚高峰（500,000 单/h），单 AZ 发生 4 小时网络抖动，幸存区瞬间承受 200% 流量全面过载，流失 200 万单（按 1.60 USD/单净毛利计直接损失 3,200,000 USD），一次事故抹平 6.67 个月节约。事后团队按图 9 矩阵重构治理次序：先清孤儿与跨区税、再按报童分位买 SP、小对象合块后分层，并将每万单成本（82.50 USD）与独立 N+1 容灾科目（20.00 USD/万单）纳入联合预算评审。

![先清孤儿与跨区税再调承诺分位，严守 N+1 容灾余量红线](assets/16-cloud-finops-unit-economics/fig-09.svg)

---

## 第 6 章 · Runbook：云平台 FinOps 巡检、跨区降本与承诺优化操作清单

所有定量模型均可在仓库根目录执行 `python3 calc/16.py` 复算校准。

- [ ] **1. 核查月度跨 AZ 传输费占比**：运行 Cost Explorer 聚合 `Inter AZ` 费用；若占计算账单比例超过 10% 或周环比涨超 20%，转入第 2 项下钻定位。
  ```bash
  aws ce get-cost-and-usage --time-period Start=$(date -u -v-30d +%Y-%m-%d),End=$(date -u +%Y-%m-%d) \
    --granularity MONTHLY --metrics UnblendedCost UsageQuantity \
    --filter '{"Dimensions":{"Key":"USAGE_TYPE_GROUP","Values":["EC2: Data Transfer - Inter AZ"]}}'
  ```

- [ ] **2. Pod 级定位跨 AZ 与 NAT Gateway 头号对话方**：在 Kubernetes 1.35+ EKS 启用 Container Network Observability（或关联 VPC Flow Logs），导出 `Local AZ != Remote AZ` Top 20 服务对；若同区域 S3/DynamoDB 走 NAT 超过 1 TB/month（处理费 > 45 USD），立即补配免费 Gateway Endpoint。
  ```bash
  aws ec2 describe-vpc-endpoints --filters "Name=vpc-endpoint-type,Values=Gateway" \
    --query 'VpcEndpoints[].{Id:VpcEndpointId,Service:ServiceName,State:State,RTs:RouteTableIds}' --output table
  ```

- [ ] **3. 排查双跳跨区负载均衡与 `instance` 模式目标组**：将面向 EKS Pod 的 `instance` 目标组切换为 `ip` 模式，核验内部调用是否误经公网/Elastic IP。
  ```bash
  aws elbv2 describe-target-groups \
    --query 'TargetGroups[?TargetType==`instance`].{Name:TargetGroupName,Proto:Protocol,Port:Port}' --output table
  ```

- [ ] **4. 灰度 `trafficDistribution: PreferSameZone` 并清除旧注解冲突**：确认 CNI 版本包含 Cilium `PR #41024` 或 Calico `PR #11751` 修复，移除冲突旧注解 `topology-mode`，并在预发演练单 AZ 排空回退与滚动发布流量验证。
  ```bash
  kubectl get svc -A -o json | jq -r '.items[] | select(.spec.trafficDistribution!=null and .metadata.annotations["service.kubernetes.io/topology-mode"]!=null) | "\(.metadata.namespace)/\(.metadata.name): conflict"'
  ```

- [ ] **5. 配置单 AZ 流量偏斜与 Envoy 溢出前预警**：任意 AZ 请求占比超 42%（稳态 65% 利用率下本地达 81.90%）持续 5 min，或 Envoy 本地健康度跌破 75%（逼近 71.43% 溢出点）即触发告警。
  ```promql
  sum by (service, topology_zone) (rate(http_requests_total[5m]))
    / ignoring(topology_zone) group_left
  sum by (service) (rate(http_requests_total[5m])) > 0.42
  ```

- [ ] **6. 对高扇出异步 Kafka 启用 KIP-392 就近消费**：对 $`F \ge 2`$ 且可接受 500 ms 延迟增量的消费组，统一以物理 AZ ID 配置 `broker.rack`、`RackAwareReplicaSelector` 与 `client.rack`。
  ```bash
  TOKEN=$(curl -s -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
  curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/placement/availability-zone-id
  ```

- [ ] **7. 按报童分位数重算季度 Savings Plans 水位**：拉取近 90–365 天小时需求曲线运行 `python3 calc/16.py` 校验 $`P(D > C^*) = 1 - d`$；覆盖率低于理论值 10 个百分点以上按季阶梯滚买，利用率低于 80% 且 ESR 下滑时冻结新增承诺。
  ```bash
  python3 calc/16.py | grep -E "C\*_theory|3-Tier Portfolio|ESR="
  ```

- [ ] **8. 核验 Spot 三层算力边界与 2 分钟摘流耗时**：确认 Karpenter Spot 池覆盖 ≥6 个实例族、核心有状态组件锁定按需/SP 池，实测收到 2 分钟通知后连接排空 p99 低于 90 秒。
  ```bash
  kubectl get nodepools.karpenter.sh -o json | jq -r '.items[] | {name:.metadata.name, families:(.spec.template.spec.requirements[]|select(.key=="karpenter.k8s.aws/instance-family")|.values|length)}'
  ```

- [ ] **9. 批量在线迁移存量 EBS `gp2` 至 `gp3`**：扫描全区 `gp2` 卷，分批在线切换 `gp3` 立省 20.0%；单卷 > 1 TB 时保留原 IOPS 目标并复核额外 IOPS 费用。
  ```bash
  aws ec2 describe-volumes --filters "Name=volume-type,Values=gp2" \
    --query 'Volumes[].{Id:VolumeId,SizeGB:Size,State:State,AZ:AvailabilityZone}' --output table
  ```

- [ ] **10. 运行四阶段孤儿资源扫描与 14 天冷静期回收**：识别未挂载超 7 天 EBS 卷、超 90 天无 AMI 关联快照、14 天零请求 LB 与闲置 EIP，按「白名单过滤 → 打标冷静期 → 先最终快照再删 → 提 IaC 清理 PR」执行。
  ```bash
  aws ec2 describe-volumes --filters "Name=status,Values=available" \
    --query 'Volumes[?!Tags[?Key==`finops/keep` && Value==`true`]].{Id:VolumeId,SizeGB:Size,Type:VolumeType}' --output table
  ```

- [ ] **11. 审计 S3 平均对象大小，拦截 128–198 KB 智能分层陷阱**：均值低于 512 KB 先合块再分层；核查桶名不含 `chunks`/`logs` 等公共默认名，并补齐 `AbortIncompleteMultipartUpload`。
  ```bash
  aws s3api get-bucket-lifecycle-configuration --bucket <bucket-name> \
    --query 'Rules[].{Id:ID,Status:Status,Transitions:Transitions,AbortMPU:AbortIncompleteMultipartUpload}'
  ```

- [ ] **12. 维护单位业务成本看板、FOCUS 口径与日级费用异常告警**：经 OpenCost 与 FOCUS 按周产出每万单四分项成本（单列 N+1 容灾科目），并配置单日费用偏差 > 20% 告警值班 SRE 与 FinOps。
  ```bash
  curl -s "http://opencost.opencost.svc:9003/allocation/compute?window=7d&aggregate=namespace&includeIdle=true" \
    | jq '.data[0] | to_entries | map({ns:.key, usd:(.value.totalCost|round)}) | sort_by(-.usd)[:10]'
  ```

---

## 延伸阅读

**本书相邻章节**
- [PLT-13｜容量与经济性｜容量建模与需求预测：业务指标映射、季节性高峰、提前期安全库存与瓶颈木桶](./13-capacity-modeling-demand-forecast.md)
- [PLT-14｜容量与经济性｜全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md)
- [PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md)
- [PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)

**兄弟书相关章节**
- [AI-19｜Agent 与 AI 经济性｜AI 平台 FinOps 与单位经济学：每百万 Token 成本拆解、利用率陷阱与硬件选型拐点](https://zyaochen.github.io/sre-ai-infra/19-ai-finops-unit-economics/)
- [OBS-20｜AI 遥测与成本｜可观测性 FinOps 与价值治理：采集/跨区流量/存储全链路单价、零查询僵尸指标清退、动态降采样与 ROI 核算](https://zyaochen.github.io/sre-observability/20-observability-finops/)
- [SRE-10｜地基｜容量与过载：排队论、利用率与压测](https://zyaochen.github.io/sre-runbook/10-capacity-overload/)
- [SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](https://zyaochen.github.io/sre-runbook/22-cloud-also-fails/)
- [NET-15｜云原生｜Kubernetes 服务转发：从 iptables、IPVS、nftables 到 eBPF Socket LB](https://zyaochen.github.io/sre-network/15-k8s-service-ebpf/)
- [NET-16｜云原生｜南北网关与东西网格：Gateway API、Envoy、Sidecar 与 Ambient Mesh](https://zyaochen.github.io/sre-network/16-gateway-service-mesh/)
- [CTL-09｜伸缩与编排｜自动扩缩控制环：HPA 算法与稳定窗口、KEDA 事件驱动、节点扩缩时延与冷启动](https://zyaochen.github.io/sre-control/09-autoscaling-loops/)
- [CTL-10｜伸缩与编排｜预测式扩缩与容量缓冲：预测误差、提前量、缓冲量算术与预测失效时的回退](https://zyaochen.github.io/sre-control/10-predictive-scaling-headroom/)
- [DATA-16｜缓存与流存储｜分布式消息与流存储：Kafka ISR 水位与 Unclean 选主、页缓存污染、Rebalance 风暴与积压追赶](https://zyaochen.github.io/sre-data/16-kafka-pulsar-log-stream/)
- [DATA-18｜AI 数据底座｜超大规模对象存储与缓存加速：纠删码重建带宽、强一致元数据、前缀限流与 JuiceFS/Alluxio 预热](https://zyaochen.github.io/sre-data/18-object-storage-ec-cache/)
- [FAC-04｜供电｜设施等级与可用性算术：Tier I–IV、并行维护与容错、单路径负载与组合可用性](https://zyaochen.github.io/sre-facility/04-tier-availability-math/)

---

## 参考文献

[1] FinOps Foundation. Capability: Unit Economics (2026) [https://www.finops.org/framework/capabilities/unit-economics/](https://www.finops.org/framework/capabilities/unit-economics/)

[2] FinOps Foundation. Capability: Rate Optimization (2026) [https://www.finops.org/framework/capabilities/rate-optimization/](https://www.finops.org/framework/capabilities/rate-optimization/)

[3] FinOps Foundation. FOCUS: FinOps Open Cost and Usage Specification (2026) [https://focus.finops.org/](https://focus.finops.org/)

[4] Amazon Web Services. Amazon EC2 On-Demand Pricing (Data Transfer) (2026) [https://aws.amazon.com/ec2/pricing/on-demand/](https://aws.amazon.com/ec2/pricing/on-demand/)

[5] Amazon Web Services. Overview of Data Transfer Costs for Common Architectures (2021) [https://aws.amazon.com/blogs/architecture/overview-of-data-transfer-costs-for-common-architectures/](https://aws.amazon.com/blogs/architecture/overview-of-data-transfer-costs-for-common-architectures/)

[6] Arik Porat (AWS). Track inter-AZ and NAT gateway traffic with EKS Container Network Observability (2026) [https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/](https://aws.amazon.com/blogs/containers/track-inter-az-and-nat-gateway-traffic-with-eks-container-network-observability/)

[7] Kubernetes Documentation. Topology Aware Routing (2026) [https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/)

[8] Kubernetes Documentation. Virtual IPs and Service Proxies: Traffic distribution control (2026) [https://kubernetes.io/docs/reference/networking/virtual-ips/](https://kubernetes.io/docs/reference/networking/virtual-ips/)

[9] Kubernetes SIG Network. KEP-4444: Traffic Distribution for Services (2025) [https://github.com/kubernetes/enhancements/blob/master/keps/sig-network/4444-service-traffic-distribution/README.md](https://github.com/kubernetes/enhancements/blob/master/keps/sig-network/4444-service-traffic-distribution/README.md)

[10] Kubernetes SIG Network. KEP-3015: PreferSameZone and PreferSameNode Traffic Distribution (2026) [https://github.com/kubernetes/enhancements/blob/master/keps/sig-network/3015-prefer-same-node/README.md](https://github.com/kubernetes/enhancements/blob/master/keps/sig-network/3015-prefer-same-node/README.md)

[11] Envoy Proxy Documentation. Locality weighted load balancing (2026) [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/locality_weight](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/locality_weight)

[12] Apache Kafka. KIP-392: Allow consumers to fetch from closest replica (2019) [https://cwiki.apache.org/confluence/display/KAFKA/KIP-392%3A+Allow+consumers+to+fetch+from+closest+replica](https://cwiki.apache.org/confluence/display/KAFKA/KIP-392%3A+Allow+consumers+to+fetch+from+closest+replica)

[13] Fabrice Harbulot & Quang Minh Tran (Grab Engineering). Zero traffic cost for Kafka consumers (2023) [https://engineering.grab.com/zero-traffic-cost](https://engineering.grab.com/zero-traffic-cost)

[14] Amazon Web Services. What are Savings Plans? (2026) [https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)

[15] Amazon Web Services. Spot Instance interruption notices (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)

[16] Amazon Web Services. Amazon EBS Pricing (2026) [https://aws.amazon.com/ebs/pricing/](https://aws.amazon.com/ebs/pricing/)

[17] Amazon Web Services. Amazon S3 Pricing (2026) [https://aws.amazon.com/s3/pricing/](https://aws.amazon.com/s3/pricing/)

[18] Amazon Web Services. How S3 Intelligent-Tiering works (2026) [https://docs.aws.amazon.com/AmazonS3/latest/userguide/intelligent-tiering-overview.html](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intelligent-tiering-overview.html)

[19] Amazon Web Services. Amazon VPC Pricing (NAT Gateway) (2026) [https://aws.amazon.com/vpc/pricing/](https://aws.amazon.com/vpc/pricing/)

[20] OpenCost (CNCF). OpenCost Documentation Overview (2026) [https://www.opencost.io/docs/](https://www.opencost.io/docs/)

[21] Richard Hartmann (Grafana Labs). Grafana security update: Grafana Loki and unintended data write attempts to Amazon S3 buckets (2024) [https://grafana.com/blog/2024/06/27/grafana-security-update-grafana-loki-and-unintended-data-write-attempts-to-amazon-s3-buckets/](https://grafana.com/blog/2024/06/27/grafana-security-update-grafana-loki-and-unintended-data-write-attempts-to-amazon-s3-buckets/)

[22] Amazon Web Services. Amazon S3 no longer charges for several HTTP error codes (2024) [https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-no-charges-several-http-error-codes/](https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-no-charges-several-http-error-codes/)

[23] Cilium. Issue #41022: trafficDistribution failing when no endpoint in current zone (2025) [https://github.com/cilium/cilium/issues/41022](https://github.com/cilium/cilium/issues/41022)

[24] Jussi Maki (Cilium). PR #41024: loadbalancer: Fix topology-aware routing safe-guards (2025) [https://github.com/cilium/cilium/pull/41024](https://github.com/cilium/cilium/pull/41024)

[25] Cilium. Issue #47960: PreferClose/PreferSameZone: starting-up Pod (BackendStateMaintenance, no hint) still trips the missing-hints safeguard for the whole Service (2026) [https://github.com/cilium/cilium/issues/47960](https://github.com/cilium/cilium/issues/47960)

[26] Project Calico. Issue #10430: Traffic Distribution feature (kubernetes 1.33) (2025) [https://github.com/projectcalico/calico/issues/10430](https://github.com/projectcalico/calico/issues/10430)

[27] Amazon Web Services. Savings Plans types (2026) [https://docs.aws.amazon.com/savingsplans/latest/userguide/plan-types.html](https://docs.aws.amazon.com/savingsplans/latest/userguide/plan-types.html)

---

上一篇：[PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md) · [目录](./README.md) · 下一篇：[PLT-17｜混沌与冷启动｜混沌工程实验设计与安全护栏：稳态假说、故障注入层次、自动中止与演练真效度](./17-chaos-engineering-game-days.md)
