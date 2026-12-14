# PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略

> **一句话**：「云弹性无限」是常见误判——线上扩容须依次穿过账号/区域硬配额、云控制面 API 令牌桶与可用区物理库存三堵硬墙；唯有 70% 配额前瞻申额、精细子网 IP 预算、本地缓存解耦轮询、低相关跨代实例族替代矩阵与分层填槽 ODCR 协同布防，才能在单 AZ 切流与大促下真正拉出算力。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何 vCPU 水位不足 40%、子网 Pod 占用仅 29.4%，单 AZ 切流 1.5 倍扩容却撞 `VcpuLimitExceeded` 与 `InsufficientFreeAddressesInSubnet`？
> - 为何 12 个 15 秒轮询端与 4 个扩缩控制器共用 EC2 令牌桶，会整分钟丢弃 80 次请求、把扩容余量压到 7.60 req/s？
> - 为何同族 4 规格（`m6i.2xlarge` 至 `16xlarge`）抢货成功率止步 84.59%，跨代跨芯片 4 族替代却能跃升至 96.27%？
> - 为何全量空置 30 台 ODCR 年耗 201,830.40 USD（叠 SP 仍达 145,317.89 USD），分层预留加 80% 批处理填槽可压到 16,396.29 USD？
>
> 使用方式：第 1 章讲配额与 `/22` 子网算术；第 2 章讲 EC2 双令牌桶与轮询缓存；第 3 章讲相关性模型与替代矩阵；第 4 章讲 ODCR/GCP 预留与成本权衡；第 5 章讲 Neon、AWS `us-east-1`、Karpenter 缺陷与示意推演；第 6 章为 12 项 Runbook。公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **默认按 ENI 预热让 `/22` 子网节点上限减半**：AWS 在每个子网保留前 4 个与最后 1 个地址，`/22`（1,024 地址）实际仅有 1,019 个可用 IP[[9]](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)。单节点平均 30 个业务 Pod、单 ENI 支持 15 IP 时，理论上限 32 节点（960 Pod）；Amazon VPC CNI 默认 `WARM_ENI_TARGET=1` 会为每节点锁定 60 个 IP，上限跌至 16 节点（480 Pod），保留 1.5 倍切流余量时常态仅容 10 节点（真实 Pod 占子网 29.4%）[[11]](https://docs.aws.amazon.com/eks/latest/best-practices/ip-opt.html)。精调 `WARM_IP_TARGET=5` 可拉回 26 节点，但高周转负载叠加 30 秒 IP 冷却期仍会额外锁址[[23]](https://neon.com/blog/aws-cni-lessons-from-a-production-outage)。
- **账号硬配额存在隐性占位与审批滞后**：AWS EC2 按账户与区域以 vCPU 分桶计量配额，标准族新账户默认仅 5 vCPU，且闲置的 On-Demand Capacity Reservations（ODCR）同样占用 On-Demand vCPU 配额[[2]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html)。GCP 共享预留更在属主建预留与消费建 VM 时两阶段扣减[[15]](https://docs.cloud.google.com/compute/docs/instances/reservations-overview)。水位超 70% 未提前申额，大额申请需转 AWS Support 人工复核[[1]](https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html)，工程经验常耗时 1–5 个工作日，故障现场远水难救近火。
- **监控轮询与扩缩共享令牌桶会扼杀控制面速率**：EC2 按账户与区域实施请求桶与资源桶双重限流，非变更读 `DescribeHosts` 容量 100 tokens、补充 20 req/s，`RunInstances` 资源桶容量 1,000 tokens、补充 2 台/s[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。将 12 个采集端轮询间隔从 15 s 改为 60 s 并加 85% 命中率本地共享缓存，释放 11.55 req/s（57.75%），把扩容余量从 7.60 扩至 19.15 req/s（2.52 倍）；拉起 1,600 台仅靠 `RunInstances` 资源桶即至少排队 300.0 s（5.00 min）。
- **实例族替代矩阵的有效性取决于跨池相关性 $`\rho`$ 而非规格数**：单族可用概率 $`p = 0.70`$ 时，4 种独立规格（$`\rho = 0`$）成功率达 99.19%；同族跨尺寸使 $`\rho = 0.50`$ 时，4–6 种候选仍被锁在 84.59%–84.96%。唯有跨代、跨芯片与跨 AZ 把 $`\rho`$ 压至 0.10 以下，4 族回退才迎来 96.27% 拐点[[7]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-fleet-allocation-strategy.html)[[17]](https://karpenter.sh/docs/concepts/nodepools/)。
- **分层 ODCR 加批处理填槽兼得硬保障与经济性**：3 AZ 共 90 台 `m6i.4xlarge` 覆盖 30 台单 AZ 切流缺口的示意基线下，全量空置 ODCR 按需年耗 201,830.40 USD（约 20.18 万 USD；叠 1 年 SP 28% 示意折仍达 145,317.89 USD，约 14.5 万 USD）；改用「15 台 P0 ODCR 加 80% 批处理填槽 + 15 台 P1 走 4 族回退」后，年度综合成本（净预留 14,531.79 + 期望损失 1,864.50）降至 16,396.29 USD，较全量空置 ODCR+SP 年省 88.7%[[5]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-reservations.html)。

本篇落在全书「容量与经济性」供给侧节点：[PLT-13](./13-capacity-modeling-demand-forecast.md) 与 [PLT-14](./14-production-load-testing-shadowing.md) 解决需求建模与拐点压测，本篇直面云供给侧配额、限流与库存天花板，[PLT-16](./16-cloud-finops-unit-economics.md) 收口为 FinOps 经济体系。GPU 专属供应链与训练配额由 [AI-20｜Agent 与 AI 经济性｜GPU 机群容量规划与多区域容灾：交付周期、配额枯竭、跨区流量切换与架构演进](https://zyaochen.github.io/sre-ai-infra/20-gpu-fleet-capacity-planning/) 展开，本篇聚焦通用计算、VPC 子网、云 API 与通用实例族治理。

![云弹性受配额、令牌桶与物理库存三堵硬墙分层约束](assets/15-cloud-quotas-capacity-exhaustion/fig-01.svg)

| 章节 | 回答的问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 水位低为何撞配额与子网 IP 墙？ | 逻辑配额、`/22` 保留地址、CNI 预热与 30 s 冷却 | `aws service-quotas`、`calc/15.py` |
| 第 2 章 | 轮询为何打成 `RequestLimitExceeded`？ | EC2 双令牌桶、整分钟惊群、退避与缓存代理 | `aws_sdk_go_request_total`、EventBridge |
| 第 3 章 | 多规格为何仍缺机？怎么破相关性？ | 库存枯竭错误码、共同冲击 $`\rho`$ | Karpenter `NodePool`、EC2 Fleet |
| 第 4 章 | 如何给 P0 做分级容量保障？ | AWS ODCR/Fleet、GCP 预留、批处理填槽 | `aws ec2 create-capacity-reservation` |
| 第 5 章 | 真实 IP 耗尽、控制面坍塌如何联动？ | Neon 死锁、AWS DWFM、Karpenter 缺陷 | CloudTrail、Karpenter 日志 |
| 第 6 章 | 值班扩容卡死如何按序处置？ | 12 项巡检阈值、错误码分流与预留核查 | `aws` CLI、`gcloud`、`kubectl` |

---

## 第 1 章 · 第一堵墙：账号/区域硬配额、子网 IP 枯竭与隐性占位

云上第一堵硬墙是云厂商隔离爆炸半径的逻辑配额与网络地址边界[[1]](https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html)[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html)。日常 30%–40% 平均水位常掩盖未用预留占位、CNI 预热、IP 冷却、滚动 Surge 与审批滞后五重叠加。

### 1.1 账户/区域配额体系：软配额、硬上限与双云隐性扣减陷阱

AWS 与 GCP 均按「账户/项目 × 区域（Account/Project × Region）」隔离计量资源上限，并区分为可申请调高的分配配额（Adjustable / Allocation Quotas）与不可突破的系统硬上限（Non-Adjustable / System Limits）[[1]](https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html)[[14]](https://docs.cloud.google.com/compute/resource-usage)。三项隐蔽规则直接决定扩容能否迈出第一步：

- **AWS EC2 vCPU 分桶计量与 ODCR 占位**：AWS 按单账户单区域内运行中 On-Demand 实例消耗的 vCPU 总量划分配额，按族分桶管理——Standard 桶覆盖 `A、C、D、H、I、M、R、T、Z` 通用族，新账户默认仅 5 vCPU；`G/VT`、`P`、`X`、`Inf`、`Trn`、`HPC`、`F`、`DL` 等专用桶默认均为 0 vCPU[[2]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html)。处于 `pending`、`stopping`、`stopped`、`hibernated` 状态的实例不计入 On-Demand 配额，但已创建的 On-Demand Capacity Reservations（ODCR）即便完全闲置也会持续占用 On-Demand vCPU 配额[[2]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html)。越限时 EC2 拒绝启动并返回 `VcpuLimitExceeded` 或 `InstanceLimitExceeded`[[28]](https://docs.aws.amazon.com/ec2/latest/devguide/errors-overview.html)[[8]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/troubleshooting-launch.html)；独立的 Spot 实例/vCPU 桶越限则报 `MaxSpotInstanceCountExceeded`[[28]](https://docs.aws.amazon.com/ec2/latest/devguide/errors-overview.html)。
- **外围控制面对象的木桶短板**：即便 vCPU 配额留足 3 倍余量，单区域 Elastic IP、ENI 总数、VPC 安全组数量及单组规则条数、ALB/NLB 与目标组注册上限，以及账户级 EC2 Launch Template 总数都可能成为短板[[3]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-resource-limits.html)[[29]](https://docs.aws.amazon.com/vpc/latest/userguide/amazon-vpc-limits.html)。其中 Launch Template 上限在常态几乎无人关注，但控制器异常重试期会在数小时内将其打穿并抛出 `MaxTemplateLimitExceeded`（见第 5 章 `#8686`）[[25]](https://github.com/aws/karpenter-provider-aws/issues/8686)。
- **GCP 分配配额与共享预留双阶段扣减**：GCP Compute Engine 的区域 CPU 配额同时计入运行中 VM 与 VM Reservations，常规 VM 实例数配额默认自动设为区域 CPU 配额的 10 倍且同时计入关机 VM[[14]](https://docs.cloud.google.com/compute/resource-usage)。共享预留（Shared Reservations）则实行两阶段扣减：创建时先在属主项目按预留总量扣 CPU 配额，消费项目建 VM 使用该预留时再扣一次；若属主项目自身消费自己的共享预留，则会在属主项目二次扣减，全量自用需备足 2 倍 CPU 配额[[15]](https://docs.cloud.google.com/compute/docs/instances/reservations-overview)。任意配额越限时返回 HTTP 429 与 `QUOTA_EXCEEDED`[[16]](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-vm-creation)。

| 配额维度 | AWS 计量口径与默认约束 | GCP 计量口径与默认约束 | 典型越限错误码 | 隐性占用来源 |
|---|---|---|---|---|
| 通用计算配额 | Account × Region 按族桶计 vCPU（Standard 默认 5） | Project × Region 计 CPU 与 `10×CPU` 实例数（含关机） | `VcpuLimitExceeded` / `QUOTA_EXCEEDED` | 闲置 ODCR 占位；GCP 共享预留自用双扣 |
| 抢占/竞价配额 | 独立 Spot vCPU 桶（与 On-Demand 隔离） | 独立 Preemptible/Spot CPU 配额桶 | `MaxSpotInstanceCountExceeded` | 未配按需回退时整池卡死 |
| 子网 IP 地址 | 每子网保留前 4 后 1 共 5 个 IPv4 | GKE Alias IP 按 ≥2×`maxPods` 切 `/24` 段 | `InsufficientFreeAddressesInSubnet` | `WARM_ENI_TARGET=1` 预热 + 30 s 冷却 |
| 网络与模板对象 | VPC ENI、EIP、Security Group、Launch Template | VPC 路由数、内部转发规则、Alias IP 范围 | `MaxTemplateLimitExceeded` | 故障期循环建模板、孤儿 ENI 泄漏 |

### 1.2 子网 `/22` 与 Amazon VPC CNI 算术：为何 1,019 个可用 IP 只能托起 16 台默认节点

在 Kubernetes 平台上，比 vCPU 配额更早耗尽的往往是 VPC 子网 IPv4 地址（数据面机制见 [NET-14｜云原生｜容器网络底座：Netns、veth、IPVLAN 与 CNI 数据面选型](https://zyaochen.github.io/sre-network/14-container-cni/)）。Amazon VPC CNI（`aws-node` / `ipamd`）为每个非 `hostNetwork` Pod 分配真实 VPC 子网 IPv4，免去 Overlay 封装开销，却把 Pod 密度与子网 CIDR 深度耦合[[10]](https://docs.aws.amazon.com/eks/latest/userguide/cni-increase-ip-addresses.html)[[11]](https://docs.aws.amazon.com/eks/latest/best-practices/ip-opt.html)。

按 AWS VPC 规范，每个 IPv4 子网保留前 4 个与最后 1 个地址，`/22` 子网（1,024 地址）实际可用地址数为[[9]](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)：

$$N_{\text{usable}} = 2^{32-22} - 5 = 1{,}024 - 5 = 1{,}019$$

标准次级 IP 模式下，每块 ENI 主 IP 保留给宿主机接口，加 `kube-proxy` 与 `aws-node` 两个 `hostNetwork` 系统 Pod，单节点理论最大 Pod 数为：

$$\text{maxPods} = E_{\max} \times (I_{\text{eni}} - 1) + 2$$

以下以 `calc/15.py` 建立可复算算例（示意基线，锚定常见 AWS Nitro 机型如 `m6i.2xlarge`：$`E_{\max} = 4`$、$`I_{\text{eni}} = 15`$，每 ENI 14 个次 IP），计算单节点平均 30 个业务 Pod 时，`/22` 子网（1,019 可用 IP）在五种 VPC CNI 策略下的极限承载力与保留 1.5 倍切流余量（3 AZ N+1）时的常态上限：

1. **理想无预热理论上限**：每节点占 1 主 IP + 30 Pod IP = 31 IP/节点，极限 32 台（960 Pod，Pod 占 94.2%）；留 1.5× 切流余量常态 21 台（61.8%）。
2. **默认 `WARM_ENI_TARGET=1`（按整块 ENI 预热）**：30 个 Pod 需 3 块活跃 ENI（2 块仅 28 次 IP 不够），整块分配领走 45 IP，再加 1 块预热 ENI（15 IP），每节点锁死 60 IP。极限直接减半至 16 台（480 Pod，已分配 960 IP 占 94.2%，真实 Pod 仅 47.1%）；留 1.5× 切流余量常态仅 10 台（Pod 仅占 29.4%）。
3. **精调 `WARM_IP_TARGET=5` + `MINIMUM_IP_TARGET=35`**：按 IP 粒度预热，3 块 ENI 仅占 3 主 IP + 35 次 IP = 38 IP/节点，极限回升至 26 台（780 Pod，+62.5%），1.5× 常态上限 17 台（50.0%）。
4. **前缀委派（Prefix Delegation，`/28` = 16 IP，`WARM_PREFIX_TARGET=1`）**：Nitro 机型配合 VPC CNI v1.9.0+ 为主 ENI 委派 `/28` 前缀（IPv6 为 v1.10.1+ `/80`）[[10]](https://docs.aws.amazon.com/eks/latest/userguide/cni-increase-ip-addresses.html)[[30]](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)，单节点占 1 主 IP + 2 活跃 `/28` + 1 预热 `/28` = 49 IP/节点，极限 20 台（600 Pod），常态安全线 13 台（38.3%）。单次 API 批领 16 地址使网络 API 压力降 16 倍，Managed Node Group 将 `maxPods` 上限设为 110（<30 vCPU）或 250（≥30 vCPU）[[31]](https://docs.aws.amazon.com/eks/latest/userguide/choosing-instance-type.html)；但碎片化会诱发 [PLT-09](./09-multi-cluster-fleet-architecture.md) 剖析的 IPAMD 重试风暴，需配合 Subnet CIDR Reservations 锁定连续 `/28` 块。
5. **精调叠加高周转 30 秒冷却期**：Pod 退出后 IP 进入 30 s 冷却队列[[23]](https://neon.com/blog/aws-cni-lessons-from-a-production-outage)；单节点销毁重建 $`0.2\text{ Pod/s}`$ 时冷却池平均锁定 6 IP，每节点升至 44 IP，极限跌回 23 台（690 Pod），常态安全线 15 台（44.2%）。

运行 `python3 calc/15.py` 汇总五种配置在 `/22` 子网（1,019 可用 IP）下的精确对账表：

| VPC CNI 分配策略 | 单节点锁 IP | 子网极限节点 | 极限 Pod 数 | 已分配 IP（占比） | 真实 Pod 利用率 | 保留 1.5× 切流常态节点 | 常态 Pod 占用率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 理想无预热理论上限 | 31 | 32 台 | 960 | 992（97.4%） | 94.2% | 21 台 | 61.8% |
| 默认 `WARM_ENI_TARGET=1` | 60 | 16 台 | 480 | 960（94.2%） | 47.1% | 10 台 | 29.4% |
| 精调 `WARM_IP_TARGET=5` | 38 | 26 台 | 780 | 988（97.0%） | 76.5% | 17 台 | 50.0% |
| 前缀委派 `/28` + `WARM_PREFIX=1` | 49 | 20 台 | 600 | 980（96.2%） | 58.9% | 13 台 | 38.3% |
| 精调 + 高周转 30 s 冷却（0.2 Pod/s） | 44 | 23 台 | 690 | 1,012（99.3%） | 67.7% | 15 台 | 44.2% |

![默认按 ENI 预热让 /22 子网节点上限从 32 台跌至 16 台](assets/15-cloud-quotas-capacity-exhaustion/fig-02.svg)

GCP GKE 的 VPC-native 集群同样存在地址放大效应：每个节点从 Pod 辅助段划走不小于 `2 × maxPods` 的 2 次幂 Alias IP 块——默认 `maxPods = 110` 固定切走一个 `/24`（256 IP），看似宽裕的 `/20`（4,096 IP）仅容 16 台节点，第 17 台即报 `IP_SPACE_EXHAUSTED`。因此集群建网初期将工作子网划至 `/19`（AWS 8,187 可用 IP）以上，或挂载 RFC 6598 共享段 `100.64.0.0/10` 做 CNI 自定义网络（乃至直接采用 IPv6 集群），才能大幅缓解乃至从根源规避子网地址瓶颈[[11]](https://docs.aws.amazon.com/eks/latest/best-practices/ip-opt.html)。

### 1.3 为何平时不到 40% 水位、切流瞬间却卡死在审批流里

逻辑配额触顶破坏力巨大的根源，在于瞬时扩容脉冲与异步人工审批之间相差数个数量级。AWS Service Quotas 官方说明提额申请需要审核、处理与批准时间，AWS Support 可能批准、部分批准或拒绝[[1]](https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html)；小额增幅通常可自动审批，但大幅跳级（如 5×–10×）或热门区域大额计算申请会转入人工复核且不享加急支持，工程经验常需 1–5 个工作日。

![常态低水位叠加预热锁定与审批延迟在故障瞬间触顶](assets/15-cloud-quotas-capacity-exhaustion/fig-03.svg)

同时推高瞬时需求的三重叠加因素包括：不可变节点镜像轮换（见 [PLT-04](./04-immutable-infra-image-factory.md) 与 [PLT-10](./10-k8s-fleet-upgrades-lifecycle.md)）的 25% Surge 与单 AZ 故障 1.5 倍切流碰撞，把瞬时峰值放大到常态的 $`1.50 \times 1.25 = 1.875`$ 倍；实例终止后的后台配额回收滞后（裸金属与重型节点可达数十秒至数分钟）；以及开发、压测（[PLT-14](./14-production-load-testing-shadowing.md)）与离线数仓共享生产云账户导致的隐性互挤。

遵照 AWS Well-Architected Reliability Pillar（REL01）的配额治理实践[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html)，平台落地采用两道量化红线：其一为静态 70% 预警线，每 15 分钟巡检账户×区域配额与子网已分配 IP，越过 70% 即自动提单扩至当前峰值的 2.0 倍；其二为大促与容灾演练前的 N+1 切流准入不等式校验：

$$Q_{\text{limit}} \ge \frac{U_{\text{steady}} \times M_{\text{failover}} \times (1 + S_{\text{surge}}) + U_{\text{odcr,unused}}}{0.85}$$

其中 $`U_{\text{steady}}`$ 为常态峰值用量，$`M_{\text{failover}}`$ 取 1.5（3 AZ）或 2.0（2 AZ），$`S_{\text{surge}}`$ 取 0.25，$`U_{\text{odcr,unused}}`$ 为未消耗 ODCR 占位，分母 0.85 留出 15% 缓冲抵御释放滞后。

---

## 第 2 章 · 第二堵墙：云控制面 API 令牌桶与监控轮询的隐性互杀

跨过了逻辑配额与子网地址后，扩容指令撞上第二堵硬墙——云控制面 API 速率限制。多集群共享云账户的环境中，最常打爆限流桶的往往不是扩缩控制器，而是平时默默吃掉大半令牌余量的监控服务发现、资产盘点与定时巡检。

### 2.1 双维度令牌桶机制：请求速率桶 vs 资源速率桶

Amazon EC2 对同账户同区域的所有 API 调用（SDK、Kubernetes 控制器、Terraform、CLI 与控制台）统一实施令牌桶限流，越限返回 HTTP 503 `RequestLimitExceeded`[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。限流拆分为两个独立维度：

1. **请求速率限制（Request Rate Limiting）**：按单个 API 动作分别维护突发桶容量 $`B`$ 与每秒补充速率 $`R`$，每次调用扣 1 令牌且各动作独立隔离。非变更读动作（`Describe*`、`List*`、`Search*`、`Get*`）上限最高——文档基准 `DescribeHosts` 桶容量 100 tokens、稳态补充 20 tokens/s，打空后需 5.0 s 静默才能回满；变更动作（Mutating）与高资源开销动作（Resource-intensive）限流依次收紧[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。`Describe*` 单次最多支持 1,000 个精确 ID 或过滤值（不含通配符 `*`/`?`），配合 `MaxResults` 分页可有效压缩调用次数[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。
2. **资源速率限制（Resource Rate Limiting）**：`RunInstances`、`StartInstances`、`StopInstances`、`TerminateInstances` 另设按「受影响实例个数」扣减的资源令牌桶[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。官方文档基准为：`RunInstances` 资源桶容量 1,000 tokens，补充速率 2 tokens/s[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。即便合并为 1 次调用启动 1,000 台（或 4 次各 250 台），桶空之后稳态速率也被硬锁在 2 台/s（120 台/min）。AWS 可通过 Service Quotas 查看各 EC2 动作的桶容量与补充速率静态上限，但不暴露桶内实时剩余令牌数（亦不显示动态限流临时提额）；通过工单申提限流上限时，官方建议单次申请不超过当前值 3 倍并优先提高稳态补充速率 $`R`$[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。

### 2.2 监控轮询间隔算术：从 15 s 改为 60 s 加本地缓存释放多少令牌余量

设同一 AWS 账户与区域内托管 6 套 EKS 集群，共 $`M = 12`$ 个独立读客户端（6 套 Prometheus `ec2_sd_configs` + 3 个 FinOps/CMDB 采集器 + 3 个巡检脚本），账户存量约 1,500 台实例，每端每轮分页消耗 $`q = 15`$ 次 `DescribeInstances`（全员每轮 180 次）；另有 4 个自动扩缩控制器稳态共耗 $`r_{\text{ctrl}} = 0.40\text{ req/s}`$。在 `calc/15.py` 中以标准非变更读桶（$`B = 100`$、$`R = 20.0\text{ req/s}`$，如仅按标签过滤或通用 `Describe*`）作示意基线（注：对 `DescribeInstances` 显式携带 `MaxResults` 分页可进入独立的 100/100 过滤读桶，而未过滤且未分页则会跌入 50/10 桶），设轮询间隔为 $`T`$ 秒、本地共享缓存命中率为 $`h`$，监控消耗与扩容可用余量为：

$$r_{\text{poll}} = \frac{M \cdot q}{T} \cdot (1 - h), \qquad r_{\text{headroom}} = R - \left(r_{\text{poll}} + r_{\text{ctrl}}\right)$$

运行 `python3 calc/15.py` 得出四档治理策略的精确量化结果：

![轮询改 60 秒加 85% 缓存将扩容令牌余量扩至 2.52 倍](assets/15-cloud-quotas-capacity-exhaustion/fig-04.svg)

| 监控与缓存治理配置 | 轮询间隔 | 缓存命中率 | 监控轮询消耗 | 常态总消耗 | 扩容可用余量（占比） | 相比基线释放 | 余量提升 | 整分丢弃 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 基线：15 s 同步轮询（无缓存） | 15 s | 0% | 12.00 req/s | 12.40 req/s | 7.60 req/s（38.00%） | +0.00 req/s | 1.00× | 80 次 |
| 优化一：60 s 轮询 + 随机抖动 | 60 s | 0% | 3.00 req/s | 3.40 req/s | 16.60 req/s（83.00%） | +9.00 req/s | 2.18× | 0 次 |
| 优化二：60 s 轮询 + 70% 本地缓存 | 60 s | 70% | 0.90 req/s | 1.30 req/s | 18.70 req/s（93.50%） | +11.10 req/s | 2.46× | 0 次 |
| 优化三：60 s 轮询 + 85% 本地缓存 | 60 s | 85% | 0.45 req/s | 0.85 req/s | 19.15 req/s（95.75%） | +11.55 req/s | 2.52× | 0 次 |

15 s 无缓存基线下，监控轮询独占 12.00 req/s（60.00%），扩容余量仅 7.60 req/s（38.00%）；改 60 s 加抖动释放 9.00 req/s，余量升至 16.60 req/s（83.00%，2.18 倍）；前置 70% 缓存达 18.70 req/s（93.50%）；提升至 85% 命中率后穿透云端跌至 0.45 req/s（2.25%），共释放 11.55 req/s（57.75%），余量扩至 19.15 req/s（95.75%，2.52 倍）。若 12 端无抖动在整分钟齐射 180 次，瞬间超出 $`B = 100`$ 当场丢弃 80 次并拖垮随后 5.0 s 的扩容查询。

同步核算写路径 `RunInstances` 资源桶（$`B_{\text{run}} = 1{,}000`$、$`R_{\text{run}} = 2\text{ 台/s}`$）在单 AZ 紧急切流时的纯 API 排队耗时下限 $`T_{\text{wait}} = \max(0, N - 1000) / 2`$：

| 紧急扩容目标台数 | 超出资源桶突发量 | 纯资源桶最低排队耗时 | 工程含义 |
|---:|---:|---:|---|
| 500 台 | 0 台 | 0.0 s（0.00 min） | 全部落入 1,000 突发桶，零资源限流排队 |
| 1,000 台 | 0 台 | 0.0 s（0.00 min） | 刚好打空突发桶，后续请求立刻进 2 台/s 稳态段 |
| 1,200 台 | 200 台 | 100.0 s（1.67 min） | 尾部 200 台单靠令牌补充多耗 1.67 分钟 |
| 1,600 台 | 600 台 | 300.0 s（5.00 min） | 仅 API 发机排队即占 5 分钟，挤压切流 RTO |
| 2,200 台 | 1,200 台 | 600.0 s（10.00 min） | 单账户发机速率成硬瓶颈，需大规格降台数或拆多账户 |

这组算术提示了一项高杠杆选型技巧：同样补齐 12,800 vCPU，用 8 vCPU 的 `2xlarge` 需启动 1,600 台（资源桶纯排队 300.0 s），而换用 32 vCPU 的 `8xlarge` 只需 400 台（全落入 1,000 突发桶，排队 0.0 s）——适度提升基准节点规格能把 `RunInstances` 资源限流等待直接清零。

### 2.3 重试风暴放大、退避抖动与云 API 隔离架构

比高频轮询更致命的是同步重试放大。AWS Builders' Library 指出：下游趋近饱和时，同步固定重试会把合法流量成倍放大并锁死为持久拥塞；稳健客户端需同时具备指数退避（Exponential Backoff）、全抖动（Full Jitter，将第 $`n`$ 次重试均匀打散在 $`[0, \min(\text{cap}, \text{base}\cdot 2^n)]`$）以及本地令牌桶重试配额上限（Retry Budget）[[13]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)。

![监控轮询与扩缩控制面共享令牌桶会引发同步重试风暴](assets/15-cloud-quotas-capacity-exhaustion/fig-05.svg)

平台侧切断限流互杀的四项架构措施：
- **读路径改事件驱动加共享缓存**：资产盘点、FinOps 标签与服务发现订阅 AWS EventBridge `EC2 Instance State-change Notification` 增量更新本地缓存，配合单个后台协程每 5–10 分钟做低频全量对账；对 Karpenter 等控制器监测 `aws_sdk_go_request_attempt_total{service="EC2",code="503"}`、`aws_sdk_go_request_total` 与重试计数；放宽 `SUBNET_REFRESH_INTERVAL` 等元信息刷新周期仅作限流期临时止血（官方明示其以牺牲可用 IP 等数据新鲜度为代价，不宜作常态配置）[[27]](https://karpenter.sh/docs/tasks/monitoring-ec2-api-usage/)。
- **批处理防连坐与隔离错误语义**：Karpenter 将多个 `NodeClaim` 打包为单次 `CreateFleet` 虽节约了常态调用，但遇 `RequestLimitExceeded` 时若缺批处理层退避会把单次限流放大为全批失败；同时控制器需将瞬态限流与物理缺货严格剥离，防止污染 ODCR 缓存（第 5 章 PR `#8936`）[[24]](https://github.com/aws/karpenter-provider-aws/pull/8936)。
- **按业务域与 Cell 切分独立云账户**：既然令牌桶按「账户 × 区域」独立授予，将核心生产集群拆分到独立云账户（Account Isolation），即可让每套核心集群独享一套 100/20 req/s 读桶与 1,000/2 台/s 资源桶。
- **精简分页与精确过滤**：对 `DescribeInstances` 等读接口启用 `MaxResults` 分页（如 `MaxResults=1000` 将 1,500 台实例压至 2 页）或精确资源 ID 过滤（单次最多 1,000 个 ID 且不含 `*`/`?` 通配符），既减少调用次数，又可避开 50/10 未过滤桶并切入独立的高配过滤读桶（仅按标签过滤仍走标准桶）[[4]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)。

---

## 第 3 章 · 第三堵墙：区域物理库存枯竭与实例族替代矩阵

穿越了逻辑配额与 API 令牌桶后，扩容指令抵达数据中心物理调度层，直面最难靠工单救急的第三堵硬墙——可用区物理硬件库存枯竭。在 AWS 上它返回 `InsufficientInstanceCapacity`[[8]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/troubleshooting-launch.html)，在 GCP 上返回 `ZONE_RESOURCE_POOL_EXHAUSTED`（含 `ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS` 与 `POOL_CAPACITY_INSUFFICIENT`）[[16]](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-vm-creation)。

### 3.1 库存枯竭 vs 配额不足：为何状态页全绿却扩不出机

GCP 官方 VM 排障文档明确划分了两者边界：提高项目配额无法解决 `ZONE_RESOURCE_POOL_EXHAUSTED`；配额只是行政用量天花板（越限报 HTTP 429 `QUOTA_EXCEEDED`），剩余配额不等于物理留槽，而资源可用性错误反映目标可用区当下确实没有空闲物理 CPU、内存或本地 SSD 满足该请求[[16]](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-vm-creation)。

物理库存枯竭在线上呈现三大特征：其一为单 AZ 故障期的全城抢占共振——物理故障域相关性分析见 [FAC-11｜灾害与故障域｜物理故障域：机房、楼、园区与可用区的距离、共享基础设施与相关故障](https://zyaochen.github.io/sre-facility/11-physical-fault-domains/)，区域内数千租户在单 AZ 异常的同一分钟涌向邻近健康 AZ 抢同款主流机型，迅速抽干物理母机池；其二为停机重启失容——未绑预留的实例执行 Stop→Start 会释放原宿主机，AWS 明确指出重启已停止实例同样可能触发 `InsufficientInstanceCapacity`[[8]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/troubleshooting-launch.html)；其三为状态页盲区——局部机型短缺常被云厂商归类为供需波动，公开状态页维持全绿，运维只能依赖集群内 `Pending` Pod 时长、Karpenter `NoCompatibleInstanceTypes`[[19]](https://karpenter.sh/docs/troubleshooting/) 或 GCP MIG 实例错误列表及 `AVAILABLE_ZONES` 提示主动感知[[16]](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-vm-creation)。

### 3.2 单实例族 vs 四族回退的概率模型：相关性 $`\rho`$ 如何决定天花板

应对库存波动最经济的一线防线，是在扩缩层构建多实例族替代矩阵（Instance Type Flexibility / Diversification）。但工程中常出现两类误区：盲目套用独立假设 $`1 - (1-p)^4`$，或把同族 4 个尺寸（如 `m6i.2xlarge` 到 `m6i.16xlarge`）写进列表便以为实现四路冗余。

为严格刻画同 AZ 抢占潮与物理母机共享带来的正相关性，下面在 `calc/15.py` 建立等相关共同冲击模型（Equicorrelated Common-Shock Bernoulli Model）：设单实例族边际可用概率为 $`p`$（枯竭概率 $`q = 1 - p`$），任意两族库存枯竭事件的相关系数为 $`\rho \in [0, 1]`$。系统以概率 $`\rho`$ 进入共同冲击态（全部 $`k`$ 个族整体以概率 $`q`$ 同步枯竭、以概率 $`p`$ 同步可用），以概率 $`1 - \rho`$ 进入各池独立态（$`k`$ 个族各自独立以概率 $`q`$ 枯竭）。容易验证任意单族边际枯竭概率恒为 $`\rho q + (1-\rho)q = q`$，且两族协方差精确为 $`\text{Cov}(X_i, X_j) = \rho q(1-q)`$，即皮尔逊相关系数严格等于 $`\rho`$。由此得到允许 $`k`$ 种等价实例族回退时的失败与成功概率精确闭式解：

$$P_{\text{fail}}(k, p, \rho) = \rho(1 - p) + (1 - \rho)(1 - p)^k, \qquad P_{\text{succ}}(k, p, \rho) = 1 - P_{\text{fail}}(k, p, \rho)$$

运行 `python3 calc/15.py`，下表汇总不同边际概率 $`p`$ 下，单族（$`k = 1`$）与四族回退（$`k = 4`$）在五档相关性 $`\rho`$ 下的扩容成功概率：

| 单族边际可用概率 $`p`$ | 单族 $`k=1`$ | 四族 $`\rho=0.00`$（完全独立） | 四族 $`\rho=0.10`$（跨代跨架构） | 四族 $`\rho=0.25`$（同代多族） | 四族 $`\rho=0.50`$（同族跨规格） | 四族 $`\rho=0.80`$（极端区域断货） |
|---:|---:|---:|---:|---:|---:|---:|
| 50.00% | 50.00% | 93.75% | 89.38% | 82.81% | 71.88% | 58.75% |
| 70.00% | 70.00% | 99.19% | 96.27% | 91.89% | 84.59% | 75.84% |
| 80.00% | 80.00% | 99.84% | 97.86% | 94.88% | 89.92% | 83.97% |
| 90.00% | 90.00% | 99.99% | 98.99% | 97.49% | 94.99% | 92.00% |
| 95.00% | 95.00% | 100.00% | 99.50% | 98.75% | 97.50% | 96.00% |

固定紧张期边际可用概率 $`p = 0.70`$，扫描候选族数 $`k = 1 \dots 6`$ 的边际收益曲线：

| 候选族数 $`k`$ | $`\rho=0.00`$ | $`\rho=0.10`$ | $`\rho=0.25`$ | $`\rho=0.50`$ |
|---:|---:|---:|---:|---:|
| $`k=1`$ | 70.00% | 70.00% | 70.00% | 70.00% |
| $`k=2`$ | 91.00% | 88.90% | 85.75% | 80.50% |
| $`k=3`$ | 97.30% | 94.57% | 90.47% | 83.65% |
| $`k=4`$ | 99.19% | 96.27% | 91.89% | 84.59% |
| $`k=5`$ | 99.76% | 96.78% | 92.32% | 84.88% |
| $`k=6`$ | 99.93% | 96.93% | 92.45% | 84.96% |

![四族回退在低相关下成功达 96.27%，高相关止步 84.59%](assets/15-cloud-quotas-capacity-exhaustion/fig-06.svg)

三条定量洞察直接决定矩阵设计：
1. **$`k = 4`$ 是性价比拐点**：在低相关 $`\rho = 0.10`$ 下，从 1 族扩到 4 族把失败率从 30.00% 压至 3.73%（下降 8.0 倍），而增至 5 族、6 族仅再挤出 0.51% 与 0.15% 边际收益，却拉高镜像验证与性能基线维护成本。
2. **「同族跨规格」属于伪多样性陷阱**：同族不同尺寸（如 `m6i.2xlarge` 到 `m6i.16xlarge`）共享同一物理母机池，相关性常达 $`\rho \approx 0.50`$ 以上，即使列满 6 个尺寸仍被共同冲击硬底线锁在 84.59%–84.96%。压低 $`\rho`$ 依赖三个正交轴——跨世代（6 代 `m6i` / 7 代 `m7i`）、跨芯片架构（Intel `m6i/m7i`、AMD `m6a/m7a` 与多架构镜像支持的 Graviton `m7g`）、以及跨配比族（`m`/`c`/`r` 适度超配替代）与跨 AZ 解除硬绑定。
3. **软件回退存在不可消除的硬底线**：$`\lim_{k\to\infty} P_{\text{fail}}(k, p, \rho) = \rho(1 - p)`$。当极端区域断货把 $`\rho`$ 推至 0.80 时，4 族在 $`p = 0.70`$ 下也仅能将成功率由 70.00% 抬至 75.84%，此时只能由第 4 章预留容量兜底。

### 3.3 落地替代矩阵：Karpenter `NodePool`、EC2 Fleet 与 Cluster Autoscaler 选型

按候选池相关性 $`\rho`$ 与业务 SLA 刚性划分四象限治理，可直观定位存量风险与目标态：

![实例族替代矩阵须按硬件相关性与业务约束分象限治理](assets/15-cloud-quotas-capacity-exhaustion/fig-07.svg)

在 AWS EKS 中，Karpenter 直接通过声明式 `NodePool` 对接多机型与多容量类型[[17]](https://karpenter.sh/docs/concepts/nodepools/)。Karpenter 官方排障文档指出：若 `NodePool` 仅配置单机型（如 `g6.xlarge`），EC2 在全部配置 AZ 报 `InsufficientInstanceCapacity` 后，Karpenter 会将该供给标为不可用并输出 `skipping, nodepool requirements filtered out all instance types` / `NoCompatibleInstanceTypes`[[19]](https://karpenter.sh/docs/troubleshooting/)。生产 `NodePool` 需声明 ≥4 个跨代跨芯片族、用 `minValues: 4` 防止业务 `nodeAffinity` 将候选重新窄化[[17]](https://karpenter.sh/docs/concepts/nodepools/)，并以 `spec.limits` 守住账户配额护栏：

```yaml
apiVersion: karpenter.sh/v1
kind: NodePool
metadata:
  name: general-diversified
spec:
  weight: 50
  limits:
    cpu: "1600"                 # 截断单 NodePool 消费，保留账户配额护栏
    memory: 6400Gi
  template:
    spec:
      nodeClassRef:
        group: karpenter.k8s.aws
        kind: EC2NodeClass
        name: prod-general
      requirements:
        - key: kubernetes.io/arch
          operator: In
          values: ["amd64"]
        - key: karpenter.sh/capacity-type
          operator: In
          values: ["reserved", "on-demand"]
        - key: karpenter.k8s.aws/instance-family
          operator: In
          values: ["m6i", "m7i", "m6a", "m7a", "c6i", "c7i"]
          minValues: 4          # 强制保留 ≥4 个跨代跨芯片候选族
        - key: karpenter.k8s.aws/instance-size
          operator: In
          values: ["2xlarge", "4xlarge", "8xlarge"]
        - key: topology.kubernetes.io/zone
          operator: In
          values: ["us-east-1a", "us-east-1b", "us-east-1c"]
```

在非 Kubernetes 的 AWS EC2 Fleet / Auto Scaling Group 场景，首选 `price-capacity-optimized` 分配策略（先筛最深厚的物理空闲池再择优价格）或纯保供型 `capacity-optimized`，避开旧式 `lowest-price` 扎堆热门断货池的问题[[7]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-fleet-allocation-strategy.html)。在 Kubernetes Cluster Autoscaler（CA）集群中，宜按跨代跨芯片拆建 4 个同 CPU/内存配比的独立节点组并启用 `--expander=priority`，当首选组因库存枯竭进入扩容退避期时自动顺延至备选组（扩缩控制环退避机制见 [CTL-09｜伸缩与编排｜自动扩缩控制环：HPA 算法与稳定窗口、KEDA 事件驱动、节点扩缩时延与冷启动](https://zyaochen.github.io/sre-control/09-autoscaling-loops/)）[[20]](https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/FAQ.md)。

---

## 第 4 章 · 关键容量预留策略：ODCR、GCP Reservations 与分级成本权衡

对于交易下单、支付鉴权与单 AZ 撤离 P0 底座，96.27% 四族概率回退意味着平均每 27 次危机仍有 1 次扩不出机。在单区域内将物理供给转化为确定性保障的核心手段，是在危机前锁定按需容量预留（辅以常驻热节点或跨区容灾兜底），而能否长期维持这套防线取决于成本工程。

### 4.1 AWS ODCR / Capacity Reservation Fleets 与 GCP 预留机制对照

比对两大云平台容量预留的计费、匹配与降级边界，可避开「付费预留却在事故中用不上」的常见失误：

- **AWS On-Demand Capacity Reservations（ODCR）与容量预留车队**：ODCR 在指定 AZ 为特定实例类型与平台锁定物理容量，无 1/3 年锁定期，支持即时启停与面向未来的定期预约（Future-dated）[[5]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-reservations.html)。生效即按按需价计费（无论是否运行实例），可叠加 Regional RI 或 Savings Plans 折扣，从而把「省钱承诺」与「物理留槽」解耦；匹配分 `open`（默认，同 AZ 同属性自动匹配）与 `targeted`（仅显式指定预留 ID 或资源组 ARN 的请求可用）。多规格按总权重预留可采用 Capacity Reservation Fleets——即使创建瞬间库存不足，Fleet 也会异步持续补齐目标容量[[6]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/cr-fleets.html)；已有 ODCR 还支持 Split、Move 与跨账户共享。
- **Karpenter 编排 ODCR 的关键边界**：在 `EC2NodeClass` 中通过 `spec.capacityReservationSelectorTerms` 选中 ODCR，并在 `NodePool` 允许 `karpenter.sh/capacity-type: reserved` 后，Karpenter 优先消耗 `reserved` 再回退 `spot` 或 `on-demand`，并在 Consolidation 阶段将已付费 ODCR 视作零边际成本主动迁入负载[[18]](https://karpenter.sh/docs/concepts/nodeclasses/)[[32]](https://karpenter.sh/docs/tasks/odcrs/)。满载 ODCR 下需留出 1–2 个滚动替换余量槽位或开启先删后建策略（`TerminateFirstDrift` / `TerminateFirstRepair`），否则默认先启后删的 Drift 与节点修复会被满载预留卡死[[32]](https://karpenter.sh/docs/tasks/odcrs/)。
- **GCP Compute Engine Zonal Reservations**：单条预留上限 1,000 台 VM，同样划分自动消费（`automatically consumed`）与指定消费（`specifically targeted`）[[15]](https://docs.cloud.google.com/compute/docs/instances/reservations-overview)。除共享预留属主自用双扣 CPU 配额外，需关注属性精确对齐（差一个字段即无法命中指定预留）与降级状态 `DEGRADED`——底层硬件异常时受保障槽位缩至 `assuredCount`（计费同步折算），需及时核查并补建替代预留[[33]](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-reservation-consumption)。

| 对比项 | AWS ODCR / CR Fleet | GCP Compute Engine Reservations | 生产运维要点 |
|---|---|---|---|
| 锁定粒度 | 单 AZ × 规格 × 平台（Fleet 支持多规格权重） | 单 Zone × 机器类型（单条上限 1,000 VM） | 不跨 AZ/Zone 迁移，预留建在承接目标区 |
| 匹配策略 | `open`（默认） vs `targeted` | `automatically consumed` vs `specifically targeted` | P0 逃生池采用 `targeted` 防非核心任务偷吃 |
| 配额关系 | 闲置 ODCR 仍占 On-Demand vCPU 配额 | 建预留扣 CPU 配额；共享预留消费二次扣减 | 建预留前先核配额余量 |
| 折扣叠加 | 可叠加 Regional RI / Savings Plans | 可叠加 Committed Use Discounts（CUD） | 财务承诺与物理锁定解耦 |
| 危机现买 | 断货期建 ODCR 同报 `InsufficientInstanceCapacity` | 断货期建预留同报 `ZONE_RESOURCE_POOL_EXHAUSTED` | 平时或大促前 ≥72 h 提前锁槽 |

### 4.2 成本与中断损失定量算术：全量空置 ODCR vs 分层填槽混合策略

把中断期望损失与预留净支出放进同一张年度模型（全局 FinOps 权衡见 [PLT-16](./16-cloud-finops-unit-economics.md)），就能用数字终结安全与财务的拉锯。

运行 `calc/15.py` 建立示意基线（锚定 2026 年 12 月 AWS `us-east-1` Linux On-Demand `m6i.4xlarge` 公开目录价量级，注明「示意」）：某核心业务在 3 AZ 共运行 90 台稳态 `m6i.4xlarge`（每 AZ 30 台），单台按需 `0.768 USD/h`，叠加 1 年无预付 SP 28% 示意折扣为 `0.55296 USD/h`。单 AZ 故障 N+1 切流需在另两 AZ 补足 30 台缺口。假设全年 8,760 小时内遭遇 2 次切流/大促叠加库存紧张事件（单族 $`p = 0.70`$，失败率 30%），每次扩容卡死 2 小时按 `25,000 USD/h` 示意损失计为 `50,000 USD`。五种策略的年度综合成本对比如下：

| 容量保障策略 | 年度预留净成本 | 年度期望中断损失 | 年度综合总成本 | 核心保障特征 |
|---|---:|---:|---:|---|
| 1. 纯按需单族（无预留） | 0.00 USD/yr | 30,000.00 USD/yr | 30,000.00 USD/yr | 无硬保障，每次危机 30.0% 概率卡死 |
| 2. 全量空置 ODCR（30 台按需价） | 201,830.40 USD/yr | 0.00 USD/yr | 201,830.40 USD/yr | 100% 确定性，但 24×7 空置年耗约 20.18 万 USD |
| 3. 全量空置 ODCR + 1 年 SP（28% 折） | 145,317.89 USD/yr | 0.00 USD/yr | 145,317.89 USD/yr | 仍为纯空置，年耗约 14.5 万 USD，为分层填槽方案的 8.9 倍 |
| 4. 大促窗口按期 ODCR（6 次×96 h = 576 h/年） | 13,271.04 USD/yr | 932.25 USD/yr | 14,203.29 USD/yr | 仅覆可预测大促（提前 ≥72 h 锁槽）；突发靠 4 族回退 |
| 5. 分层 ODCR（15 台 80% 填槽复用）+ 15 台 4 族回退 | 14,531.79 USD/yr | 1,864.50 USD/yr | 16,396.29 USD/yr | P0 24×7 物理锁死 + P1 享 96.27% 回退，较方案 3 省 88.7% |

![分层 ODCR 加批处理填槽比全量空置预留年省 88.7%](assets/15-cloud-quotas-capacity-exhaustion/fig-08.svg)

方案 5 较方案 3（全量空置 ODCR+SP）年省 88.7%、较方案 2（按需空置）年省 91.9%，且综合成本显著低于裸奔（16,396.29 vs 30,000.00 USD/yr），依靠两根杠杆：
1. **服务分级切刀**：将 30 台缺口拆为 15 台 P0 刚性核心底座（鉴权、订单、支付、网关）与 15 台 P1 弹性服务（推荐、精排、报表，走跨代 4 族回退在 $`\rho = 0.10`$ 下享 96.27% 成功率），直接减半预留基数。
2. **可驱逐批处理填槽（Bin-Packing Preemption）**：15 台 `targeted` ODCR 平时作为已就绪热节点承载低优（`PriorityClass value: 100`）可中断作业——CI Runner、离线回填、压测发压或日志归档，实现 80% 有效算力复用抵扣，把容灾净支出压缩至原预留费的 20%（14,531.79 USD/yr）。单 AZ 故障发生时，P0 Pod（`value: 1000000`）秒级驱逐低优作业，零库存风险且免去 60–90 秒 EC2 冷启动耗时。

### 4.3 预留容量治理的反模式与演练闭环

日常运维需避开三类让预留失效的反模式：第一，逃生 ODCR 误用默认 `open` 匹配会被普通业务悄悄吃光，逃生槽位一律设为 `targeted` 并仅绑定带专用 Taint 的逃生 `EC2NodeClass`；第二，大促当天才现买 ODCR 会与按需发机一同报缺货，可预测大促采用按期 ODCR（如全年 6 次、每次提前 72 h 锁槽并覆盖 24 h 峰值、共 576 h 仅耗 13,271.04 USD，为全年空置的 6.58%）或 Future-dated 预约[[5]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-reservations.html)；第三，填槽批处理若设了阻塞驱逐的 `PodDisruptionBudget` 或过长 `terminationGracePeriodSeconds` 会在危机时卡死 P0 抢占，需每季度结合 [PLT-19](./19-cloud-provider-outage-evacuation.md) 单区撤离演练实测驱逐耗时（目标 ≤30 s）与 P0 就绪耗时（目标 ≤60 s）。

---

## 第 5 章 · 典型故障与公开事故：当三堵墙在生产线上联动合围

生产中的云容量事故极少只撞上一堵墙，而是子网预热冷却死锁、云控制面租约拥塞与控制器错误码误判的复合放大。本节选取两起运营方一手公开事故、一组经 `gh api` 核实的 Karpenter 开源社区缺陷链，以及一组机制推演场景。（Slack 2021-01-04 假期回归配额触顶见 [PLT-13](./13-capacity-modeling-demand-forecast.md) 5.1 节；Amazon VPC CNI 前缀碎片化重试风暴 `#3941/#3942/#3943` 见 [PLT-09](./09-multi-cluster-fleet-architecture.md) 5.3 节，此处不重复。）

### 5.1 【公开事故】Neon AWS `us-east-1` VPC 子网 IP 耗尽与 `WARM_IP_TARGET=1` 冷却死锁（2025-05-16 / 2025-05-19）

2025 年 5 月 16 日与 5 月 19 日，Serverless Postgres 厂商 Neon 在 AWS `us-east-1` 连续发生两起 Kubernetes Pod IP 分配故障，导致客户无法新建或唤醒休眠数据库，累计影响约 5.5 小时（已运行数据库不受影响）[[22]](https://neon.com/blog/postmortem-delayed-start-compute-operations)[[23]](https://neon.com/blog/aws-cni-lessons-from-a-production-outage)。Neon 在 5 月 21 日顶层复盘与 6 月 6 日 AWS CNI 深度剖析中完整公开了根因链：

- **5 月 16 日子网地址耗尽（14:13 UTC 触发，约 2 小时缓解，16:50 UTC 起多数客户恢复，约 3.5 小时全量恢复）**：控制面底层 Postgres 因一条昂贵查询执行计划退化而过载（耗时放大 10×–100×），令平时以约 10 个/s 速率休眠闲置计算节点的任务停摆，活跃 Pod 冲至约 8,000 个（超过 6,000 规划容量；团队虽测过 10,000 静态规模却未覆盖同级高频动态周转）。该区 3 个子网总计仅 12k IPv4（其他区域为 24k）；事故前沿用默认 VPC CNI（`WARM_ENI_TARGET=1`、`WARM_IP_TARGET` 未设），单节点每 ENI 最多挂 49 IPv4 并额外预占 1–2 块 ENI。脉冲期间约 3.4k–4k 已分配 IP 滞留在 CPU/内存已满的节点上，导致实际分配给全部 Pod 的地址仅占可用总量约 71%–72%（约 8.8k/12,273；其中业务计算 Pod 约 8k）时，3 个子网已有 2 个耗尽空闲地址。
- **5 月 19 日 `WARM_IP_TARGET=1` 触发 30 秒冷却死锁（13:17 UTC 触发，15:30 UTC 缓解，17:10 UTC 解决）**：5 月 16 日应急时团队先后把 `WARM_IP_TARGET` 改为 `1`（短期推高至约 10k 上限）再将 `WARM_IP_TARGET` 与 `WARM_ENI_TARGET` 同置为 `0` 才恢复。5 月 19 日团队担心 `0` 属未定义行为而回退至 `WARM_IP_TARGET=1`，却在子网明明存在大量空闲 IP 的情况下重演全线分配失败。审计 `aws/amazon-vpc-cni-k8s` v1.18.6 源码发现：Pod 退出释放的 IP 进入 30 秒不可复用冷却期（Cooldown），而 `ipamd` 却把冷却中 IP 计入 `WARM_IP_TARGET` 可用计数——于是只要最近 30 秒内有任意 1 个 Pod 退出，`ipamd` 就误判已满足目标=1 而拒绝向 EC2 申请新 IP，把节点上全部新 Pod 启动阻塞整整 30 秒。事后 Neon 将 `us-east-1` 子网翻倍并分流至他区，其针对默认 `WARM_ENI_TARGET` 下随机 ENI 分配难释放问题提交的上游改进 PR（`aws/amazon-vpc-cni-k8s#3300`）经核实后续以未合入状态关闭，提醒平台侧务必通过大子网加压测自证 CNI 参数安全下界。

![WARM_IP_TARGET=1 叠加 30 秒冷却在 Neon 引发分配死锁](assets/15-cloud-quotas-capacity-exhaustion/fig-09.svg)

### 5.2 【公开事故】AWS `us-east-1` 控制面租约拥塞坍塌触发 EC2 容量与限流双重错误（2025-10-19～20）

2025 年 10 月 19 日 23:48 PDT 至 10 月 20 日 14:20 PDT，AWS `us-east-1` 区域发生约 14.5 小时多服务中断（[PLT-06](./06-artifact-registry-image-distribution.md) 5.1 节已复盘下游 Docker Hub 镜像拉取受灾；本节依据 AWS 官方事后总结 `aws.amazon.com/message/101925/`[[21]](https://aws.amazon.com/message/101925/) 剖析其对云弹性供给层的底层启示）。

事件起于 DynamoDB 自动化 DNS 系统（Planner 与多 DNS Enactor）的竞态缺陷，导致区域端点 `dynamodb.us-east-1.amazonaws.com` 成为空 DNS 记录（23:48 PDT–02:40 PDT）。DynamoDB 恢复后，负责维护 EC2 物理宿主机（Droplet）状态租约的 DropletWorkflow Manager（DWFM）集中重连海量超时租约，排队积压把 DWFM 拖入拥塞坍塌（Congestive Collapse，02:25 PDT–05:28 PDT；叠加后续 Network Manager 积压与限流，EC2 新实例启动持续受损至 10:36 PDT，完全恢复于 13:50 PDT）。外部客户看到的新 EC2 实例启动失败，返回的正是 `"request limit exceeded"` 与 `"insufficient capacity"` 两类错误——即便物理宿主机硬件完好、既有运行实例完全健康。随后 AWS 通过入口限流与分批重启打破拥塞，而 Network Manager 积压令新启实例短时失联并诱发 NLB 健康检查抖动与自动 AZ 切流（05:30 PDT–14:09 PDT）。

这起事故给出两条硬结论：第一，「物理硬件空闲」不等于「云控制面此刻发得出机」，完全依赖故障时临时调 `RunInstances` 扩容的架构在控制面坍塌期间束手无策，单区域内需依靠第 4 章中常驻运行、网络已就绪的可驱逐热节点借本地优先级抢占绕开发机失效（或跨区域切流逃生）；第二，在外部返回混合限流与缺货错误期间，缺少配额护栏的扩缩器会把外部故障反向放大为自账户配额耗尽（见下节 `#8686`）。

### 5.3 【公开事件·审计报告】Karpenter `CreateFleet` 限流误伤 ODCR 缓存与 API 级故障绕过回退链（`#8936`、`#8686` 与 `#9616`）

经 `gh api` 逐条核实 `aws/karpenter-provider-aws` 三起真实记录（严格区分已合入、未计划关闭与开放状态），可见控制器对云错误码语义处理的一处偏差就会瓦解替代矩阵与预留防线：

1. **已合入修复：PR `#8936`（`merged: true`，`2026-03-02` 合入）——限流误将付费 ODCR 标为零可用**[[24]](https://github.com/aws/karpenter-provider-aws/pull/8936)：此前 `updateUnavailableOfferingsCache()` 遍历 `CreateFleet` 局部错误时未把瞬态 `RequestLimitExceeded` 与物理缺货分开，一次短暂限流即可把已付费 ODCR 的本地可用计数清零，迫使调度器放弃预留转抢按需。PR `#8936` 修改 `pkg/providers/instance/instance.go` 并补齐单测，防止限流误伤 ODCR 可用性。
2. **故障期配额自毁：Issue `#8686`（`2025-10-27` 提交，`2026-02-05` 以 `not_planned` 关闭）——循环建模板打穿账户配额**[[25]](https://github.com/aws/karpenter-provider-aws/issues/8686)：用户在 2025-10-20 AWS `us-east-1` 中断窗口内（Karpenter 1.5.0 升级至 1.5.5 与 1.8.0 均复现）遭遇 `nodeclaim.lifecycle` 循环调用 `CreateLaunchTemplate`，最终报 HTTP 400 `MaxTemplateLimitExceeded` 打满账户模板上限，致使中断期间即便是偶发可用的发机尝试也被阻断，运维不得不在故障窗口内运行脚本边删边与控制器争抢配额（报告者后续复现确认，仅当底层异常或缺货条件解除后，Karpenter 才会在约刻钟内自行清理残留模板）。
3. **当前开放敞口：Issue `#9616`（`state: open`，`2026-09-22` 提交；关联 PR `#9829` 关闭且 `merged: false`）——API 级错误阻断 Spot→On-Demand 回退**[[26]](https://github.com/aws/karpenter-provider-aws/issues/9616)：当 EC2 `CreateFleet` 在 SDK 层直接返回非空 API 级错误（如 `InternalError`）而非在成功响应体的 `createFleetOutput.Errors` 携带单机型失败时，`instance.go` 提前返回、完全绕过 `updateUnavailableOfferingsCache()`，导致 `["spot", "on-demand"]` 的 `NodePool` 死循环重试 Spot 而不切向按需。在最终修复合入前，P0 业务宜隔离至纯 `["reserved", "on-demand"]` 独立 `NodePool`。

### 5.4 【示意】区域单 AZ 故障叠加默认 `WARM_ENI` 与 15 s 同步轮询的三重撞墙推演

以下为按机制构造的示意场景，数字为算例。设某电商平台在单账户单区域托管 6 套 EKS 集群，核心交易集群跨 3 AZ，每 AZ 使用 `/22` 工作子网（1,019 可用 IP），平时每 AZ 运行 10 台 `m6i.2xlarge`（每台 30 业务 Pod，常态 300 Pod，占子网 29.4%）；VPC CNI 沿用默认 `WARM_ENI_TARGET=1`；同账户 12 个监控与巡检端以 15 s 周期同步轮询 `DescribeInstances`；业务 `NodePool` 仅配同族 4 规格（`m6i.2xlarge` 至 `m6i.16xlarge`，$`\rho = 0.50`$）且无 ODCR。

- **T+0 min**：AZ-c 网络退服，单 AZ 1.5 倍切流叠加发布 25% Surge，将 AZ-a 与 AZ-b 单区节点需求推向 18 台。
- **T+1 min（第一堵墙）**：默认 `WARM_ENI_TARGET=1` 令每节点锁死 60 IP，`/22` 极限仅 16 台（分配率 94.2%）；越过第 16 台即成片报 `InsufficientFreeAddressesInSubnet`，叠加 0.2 Pod/s 重启风暴再由 30 s 冷却池锁死 6 IP/节点。
- **T+3 min（第二堵墙）**：扩容重扫与 12 个无抖动 15 s 监控端在整分钟撞车（齐射 180 次 > 桶容量 100），当场丢弃 80 次，稳态余量仅 7.60 req/s，6 套集群同时触发 `RequestLimitExceeded`。
- **T+8 min（第三堵墙）**：手动释放部分测试 Pod 后，邻区抢购潮将 `m6i` 单族可用率压至 $`p = 0.70`$；同族高相关（$`\rho = 0.50`$）使 4 规格成功率止步 84.59%（低于跨代 4 族的 96.27%），多批核心节点报 `InsufficientInstanceCapacity` 卡死。
- **整改对照**：工作子网迁 `/19`（或 `/22` 精调 `WARM_IP_TARGET=5` 上限升至 26 台）、轮询改 60 s 加 85% 缓存代理（释放 11.55 req/s，余量扩至 19.15 req/s）、弹性池改 `m6i/m7i/m6a/c6i` 跨代 4 族（$`\rho = 0.10`$，成功率 96.27%），并配 15 台带 80% 批处理填槽的 `targeted` ODCR（净年耗 14,531.79 USD）——同等单 AZ 故障下 P0 秒级驱逐热节点接管，P1 在 90 秒内平稳扩齐。

---

## 第 6 章 · Runbook：云配额巡检、API 限流隔离与库存枯竭应急手册

本清单提供 12 项可直接执行的检查命令、量化阈值与处置步骤，全部算术基线可通过 `python3 calc/15.py` 复算对账。

- [ ] **1. 核查区域 EC2 On-Demand 与 Spot vCPU 配额水位**：运行 `aws service-quotas list-service-quotas --service-code ec2 --query 'Quotas[?contains(QuotaName, \`On-Demand\`) || contains(QuotaName, \`Spot\`)].[QuotaCode,QuotaName,Value]' --output table`，按「运行 vCPU + 全部 ODCR vCPU」核对；静态超过 70% 或按单 AZ 故障折算（3 AZ × 1.5、2 AZ × 2.0，叠 25% Surge）超过 85% 时，立即执行 `aws service-quotas request-service-quota-increase` 申额至峰值 2.0 倍，规避 1–5 工作日审批窗口。
- [ ] **2. 审计外围控制面对象配额（ENI、EIP、Launch Template、安全组）**：采集 `aws ec2 describe-launch-templates --query 'length(LaunchTemplates)'`、`describe-network-interfaces` 与 `describe-addresses`；任意维度超上限 70% 或存在超 24 小时 `available` 孤儿 ENI / 泄漏模板时立即清理并排查 `#8686` 类创建循环。
- [ ] **3. 核验 VPC 子网空闲 IP 与 VPC CNI 真实承载上限**：执行 `aws ec2 describe-subnets --subnet-ids <SUBNET_ID> --query 'Subnets[].[SubnetId,AvailabilityZone,CidrBlock,AvailableIpAddressCount]'` 与 `kubectl -n kube-system get ds aws-node -o jsonpath='{.spec.template.spec.containers[0].env}'`，对照 `python3 calc/15.py`；子网空闲 IP 低于 35% 或默认 `WARM_ENI_TARGET=1` 致分配率超 75% 时，结合周转率精调 `WARM_IP_TARGET`/`MINIMUM_IP_TARGET`（避免直接设 `WARM_IP_TARGET=1` 撞 30 s 冷却死锁），并规划挂载 `100.64.0.0/10` 辅助段或 `/19` 子网。
- [ ] **4. 巡检前缀委派（Prefix Delegation）连续 `/28` 碎片化率**：对开启 `ENABLE_PREFIX_DELEGATION=true` 的子网运行 `aws ec2 get-subnet-cidr-reservations --subnet-id <SUBNET_ID>`；空闲单 IP 高于 20% 却出现 `InsufficientFreeAddressesInSubnet` 时，立即预留连续 `/28` 前缀段或切换独立干净子网阻断 IPAMD 重试风暴。
- [ ] **5. 校验 GCP 区域 CPU/实例配额与共享预留双扣余量**：执行 `gcloud compute regions describe <REGION> --format='table(quotas.metric,quotas.usage,quotas.limit)'` 与 `gcloud compute reservations list --format='table(name,zone,status,specificReservation.count,specificReservation.inUseCount)'`；CPU 超 70% 即申额，共享预留属主自用按 2.0× 核验，任何 `DEGRADED` 状态立即核查 `assuredCount` 并跨 Zone 补建。
- [ ] **6. 监控云控制面 API 503 限流率与 SDK 重试放大**：查询 PromQL `sum(rate(aws_sdk_go_request_attempt_total{service="EC2",code="503"}[5m])) by (action)`（或终态 `aws_sdk_go_request_total{service="EC2",code="503"}`）与 `sum(rate(aws_sdk_go_request_retry_count_sum[5m]))`（辅以 CloudTrail `errorCode=RequestLimitExceeded`）；非变更读 5 分钟限流率超 1% 或重试占比超 10% 时，立即转第 7 项定位轮询源与整分钟惊群。
- [ ] **7. 收敛监控轮询间隔并部署本地共享缓存代理**：清点同账户同区域全部 `Describe*` 客户端（Prometheus `ec2_sd_configs`、Exporter、CMDB 巡检），轮询周期放宽至 ≥60 s 并加 0–20% 随机抖动，前置本地共享缓存代理（命中率 ≥85%）或切 EventBridge 增量事件；验收常态读消耗低于 20 req/s 基准桶的 15%（释放 ≥17 req/s 余量）。
- [ ] **8. 核验 `RunInstances` 突发台数上限与大规格折算**：用 `python3 calc/15.py` 测算单 AZ 切流补齐台数；单账户单次发机超 1,000 台（落入 2 台/s 资源桶排队）时，通过提升基准规格（如 `2xlarge` 升 `8xlarge` 将台数缩至 1/4）或拆独立账户隔离桶，将发机 API 排队压在 ≤60 s。
- [ ] **9. 审计 Karpenter `NodePool` 多样性与相关性防退化**：运行 `kubectl get nodepool -o yaml` 核验 `instance-family`、`minValues`、`topology.kubernetes.io/zone` 与 `spec.limits`；非 P0 弹性池覆 ≥4 个跨代跨芯片族且 `minValues >= 4`、覆 ≥3 个 AZ；P0 池仅配 `["reserved", "on-demand"]` 规避 `#9616` 敞口；EC2 Fleet 分配策略设为 `price-capacity-optimized` 或 `capacity-optimized`。
- [ ] **10. 校验 `targeted` ODCR 命中率、有效期与满载替换策略**：运行 `aws ec2 describe-capacity-reservations --filters Name=state,Values=active --query 'CapacityReservations[].[CapacityReservationId,AvailabilityZone,InstanceType,InstanceMatchCriteria,TotalInstanceCount,AvailableInstanceCount,EndDate]' --output table`；确认 P0 预留全为 `targeted`、剩余有效期 >14 天、Karpenter 已含 PR `#8936` 修复（2026-03-02 后发布），并为满载预留保留 1–2 个滚动替换余量槽位。
- [ ] **11. 验证可驱逐批处理填槽的秒级抢占能力**：审计 P0 预留热节点池内低优批处理的 `PriorityClass`（低于 P0 ≥2 个数量级）、无阻塞 `PodDisruptionBudget`、`terminationGracePeriodSeconds` ≤30 s；每季度注入 P0 占位 Pod 演练，验收驱逐 ≤30 s、P0 就绪 ≤60 s，平日算力复用率保持 ≥70%。
- [ ] **12. 故障现场错误码快速分流与止血决策树**：集群 `Pending` Pod 持续超 2 分钟时按错误码分流——`VcpuLimitExceeded`/`QUOTA_EXCEEDED` 立刻缩减非核心节点腾配额并提急单；`InsufficientFreeAddressesInSubnet` 核查 `ipamd` 预热与空节点回收，不盲目改 `WARM_IP_TARGET=1`；`RequestLimitExceeded` 暂停非关键巡检并查云健康面板确认是否区域控制面退化；`InsufficientInstanceCapacity`/`ZONE_RESOURCE_POOL_EXHAUSTED` 放宽实例族与跨 AZ 约束或切备用区域（详见 [PLT-19](./19-cloud-provider-outage-evacuation.md)），不重启健康运行中的未预留实例。

---

## 延伸阅读

- [PLT-09｜多集群平台｜多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理](./09-multi-cluster-fleet-architecture.md)
- [PLT-13｜容量与经济性｜容量建模与需求预测：业务指标映射、季节性高峰、提前期安全库存与瓶颈木桶](./13-capacity-modeling-demand-forecast.md)
- [PLT-14｜容量与经济性｜全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md)
- [PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
- [PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)
- [SRE-10｜地基｜容量与过载：排队论、利用率与压测](https://zyaochen.github.io/sre-runbook/10-capacity-overload/)
- [SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](https://zyaochen.github.io/sre-runbook/22-cloud-also-fails/)
- [CTL-09｜伸缩与编排｜自动扩缩控制环：HPA 算法与稳定窗口、KEDA 事件驱动、节点扩缩时延与冷启动](https://zyaochen.github.io/sre-control/09-autoscaling-loops/)
- [NET-14｜云原生｜容器网络底座：Netns、veth、IPVLAN 与 CNI 数据面选型](https://zyaochen.github.io/sre-network/14-container-cni/)
- [FAC-11｜灾害与故障域｜物理故障域：机房、楼、园区与可用区的距离、共享基础设施与相关故障](https://zyaochen.github.io/sre-facility/11-physical-fault-domains/)
- [AI-20｜Agent 与 AI 经济性｜GPU 机群容量规划与多区域容灾：交付周期、配额枯竭、跨区流量切换与架构演进](https://zyaochen.github.io/sre-ai-infra/20-gpu-fleet-capacity-planning/)

---

## 参考文献

[1] Amazon Web Services. What is Service Quotas? — AWS Service Quotas User Guide (2026) [https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html](https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html)

[2] Amazon Web Services. On-Demand Instances and On-Demand Instance Quotas — Amazon EC2 User Guide (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html)

[3] Amazon Web Services. Amazon EC2 Service Quotas — Amazon EC2 User Guide (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-resource-limits.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-resource-limits.html)

[4] Amazon Web Services. Request Throttling for Amazon EC2 APIs — Amazon EC2 API Developer Guide (2026) [https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)

[5] Amazon Web Services. Reserve Compute Capacity with EC2 On-Demand Capacity Reservations — Amazon EC2 User Guide (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-reservations.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-reservations.html)

[6] Amazon Web Services. Capacity Reservation Fleets — Amazon EC2 User Guide (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/cr-fleets.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/cr-fleets.html)

[7] Amazon Web Services. Allocation Strategies for EC2 Fleet — Amazon EC2 User Guide (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-fleet-allocation-strategy.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-fleet-allocation-strategy.html)

[8] Amazon Web Services. Troubleshoot Amazon EC2 Instance Launch Issues — Amazon EC2 User Guide (2026) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/troubleshooting-launch.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/troubleshooting-launch.html)

[9] Amazon Web Services. Subnet CIDR Blocks and Subnet Sizing — Amazon VPC User Guide (2026) [https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)

[10] Amazon Web Services. Increase Available IP Addresses for Nodes with Prefix Delegation — Amazon EKS User Guide (2026) [https://docs.aws.amazon.com/eks/latest/userguide/cni-increase-ip-addresses.html](https://docs.aws.amazon.com/eks/latest/userguide/cni-increase-ip-addresses.html)

[11] Amazon Web Services. Optimize IP Address Utilization — Amazon EKS Best Practices Guides (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/ip-opt.html](https://docs.aws.amazon.com/eks/latest/best-practices/ip-opt.html)

[12] Amazon Web Services. REL01: Manage Service Quotas and Constraints — AWS Well-Architected Framework Reliability Pillar (2026) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/manage-service-quotas-and-constraints.html)

[13] Marc Brooker (Amazon Web Services). Timeouts, retries, and backoff with jitter — AWS Builders' Library (2019) [https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)

[14] Google Cloud. Compute Engine Resource Quotas and Usage — Google Cloud Documentation (2026) [https://docs.cloud.google.com/compute/resource-usage](https://docs.cloud.google.com/compute/resource-usage)

[15] Google Cloud. Reservations of Compute Engine Zonal Resources — Google Cloud Documentation (2026) [https://docs.cloud.google.com/compute/docs/instances/reservations-overview](https://docs.cloud.google.com/compute/docs/instances/reservations-overview)

[16] Google Cloud. Troubleshoot VM Creation and Availability Errors (ZONE_RESOURCE_POOL_EXHAUSTED) — Google Cloud Documentation (2026) [https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-vm-creation](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-vm-creation)

[17] Karpenter Authors. NodePools — Karpenter Documentation (2026) [https://karpenter.sh/docs/concepts/nodepools/](https://karpenter.sh/docs/concepts/nodepools/)

[18] Karpenter Authors. NodeClasses (EC2NodeClass & Capacity Reservations) — Karpenter Documentation (2026) [https://karpenter.sh/docs/concepts/nodeclasses/](https://karpenter.sh/docs/concepts/nodeclasses/)

[19] Karpenter Authors. Troubleshooting — Karpenter Documentation (2026) [https://karpenter.sh/docs/troubleshooting/](https://karpenter.sh/docs/troubleshooting/)

[20] Kubernetes SIG Autoscaling. Cluster Autoscaler Frequently Asked Questions (FAQ) (2026) [https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/FAQ.md](https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/FAQ.md)

[21] Amazon Web Services. Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region (2025) [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

[22] Em Sharnoff, Mihai Bojin (Neon). Post-Mortem: Delayed Start Compute Operations in AWS us-east-1 (2025) [https://neon.com/blog/postmortem-delayed-start-compute-operations](https://neon.com/blog/postmortem-delayed-start-compute-operations)

[23] Em Sharnoff, Mihai Bojin (Neon). AWS CNI lessons from a Production Outage (2025) [https://neon.com/blog/aws-cni-lessons-from-a-production-outage](https://neon.com/blog/aws-cni-lessons-from-a-production-outage)

[24] aws/karpenter-provider-aws. PR #8936: fix: prevent RequestLimitExceeded CreateFleet error from marking ODCRs unavailable (merged 2026-03-02) [https://github.com/aws/karpenter-provider-aws/pull/8936](https://github.com/aws/karpenter-provider-aws/pull/8936)

[25] aws/karpenter-provider-aws. Issue #8686: Karpenter repeatedly creating launch templates, exhausting quota, during AWS outage scenario (2025–2026) [https://github.com/aws/karpenter-provider-aws/issues/8686](https://github.com/aws/karpenter-provider-aws/issues/8686)

[26] aws/karpenter-provider-aws. Issue #9616: CreateFleet API-level failures bypass updateUnavailableOfferingsCache, so spot→on-demand fallback never engages (2026) [https://github.com/aws/karpenter-provider-aws/issues/9616](https://github.com/aws/karpenter-provider-aws/issues/9616)

[27] Karpenter Authors. Monitoring Amazon EC2 API Usage — Karpenter Documentation (2026) [https://karpenter.sh/docs/tasks/monitoring-ec2-api-usage/](https://karpenter.sh/docs/tasks/monitoring-ec2-api-usage/)

[28] Amazon Web Services. Error codes for the Amazon EC2 API — Amazon EC2 API Developer Guide (2026) [https://docs.aws.amazon.com/ec2/latest/devguide/errors-overview.html](https://docs.aws.amazon.com/ec2/latest/devguide/errors-overview.html)

[29] Amazon Web Services. Amazon VPC quotas — Amazon VPC User Guide (2026) [https://docs.aws.amazon.com/vpc/latest/userguide/amazon-vpc-limits.html](https://docs.aws.amazon.com/vpc/latest/userguide/amazon-vpc-limits.html)

[30] Amazon Web Services. Prefix Mode for Linux — Amazon EKS Best Practices Guides (2026) [https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)

[31] Amazon Web Services. Choose an optimal Amazon EC2 node instance type — Amazon EKS User Guide (2026) [https://docs.aws.amazon.com/eks/latest/userguide/choosing-instance-type.html](https://docs.aws.amazon.com/eks/latest/userguide/choosing-instance-type.html)

[32] Karpenter Authors. Utilizing On-Demand Capacity Reservations and Capacity Blocks — Karpenter Documentation (2026) [https://karpenter.sh/docs/tasks/odcrs/](https://karpenter.sh/docs/tasks/odcrs/)

[33] Google Cloud. Troubleshoot reservation consumption — Google Cloud Documentation (2026) [https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-reservation-consumption](https://docs.cloud.google.com/compute/docs/troubleshooting/troubleshooting-reservation-consumption)

---

上一篇：[PLT-14｜容量与经济性｜全链路生产压测与流量回放：影子流量隔离、写操作染色防污染与真实拐点探测](./14-production-load-testing-shadowing.md) · [目录](./README.md) · 下一篇：[PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
