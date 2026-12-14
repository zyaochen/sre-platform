# PLT-11｜多集群平台｜多租户平台隔离与噪声邻居治理：APF 优先级公平、配额超卖、Namespace 边界与虚拟集群

> **一句话**：共享 Kubernetes 集群能压缩节点碎片与控制面固定开销，但默认 Namespace 只隔离对象名称而不隔离控制面座椅、节点内存峰值或本地根盘；把噪声邻居锁在单租户边界内，需要以 APF 优先级公平与借用上限守护 600 席控制面、以配额与超卖红线封堵内存和临时盘连坐，并按单租户体量在四级隔离梯度间定量选型。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何单一命名空间里一个死循环执行 `LIST Pods` 的控制器，能打满 `kube-apiserver` 并发槽位并拖垮全集群调度与节点心跳？
> - 为何 64 GiB 节点严格满足 `sum(Requests) <= Allocatable`（承诺率 80%），内存超卖比升至 1.50× 或 2.00× 后，30 节点集群在一个月内仍几乎必然爆发 OOM 驱逐？
> - 为何单容器以 25 MiB/s 写日志在 54.61 分钟击穿 `nodefs.available < 10%` 阈值，kubelet 忽略 PDB 强制驱逐，甚至在文件被删仍保持打开句柄时率先清退无辜邻居？
> - 为何 10 租户独立建 10 个小集群比共享大集群贵 54.75%（扩展支持期贵 84.66%），而 vCluster 虚拟控制面仅增 2.82% 月费，且单租户超 96 vCPU 后溢价又如何收敛？
>
> 使用方式：第 1 章建立 APF 座椅、借用延迟与流式 LIST 模型；第 2 章量化节点内存超卖 OOM 概率与本地盘级联雪崩；第 3 章梳理 Namespace 四类原生护栏与 Capsule 治理；第 4 章给出四级隔离梯度与 TCO 拐点；第 5 章对照公开复盘、上游缺陷调查与示意推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **控制面隔离靠 APF 分池、系统零出借与借用上限**：默认 `kube-apiserver` 总并发预算 `ServerCL = 600` 席（`--max-requests-inflight=400` 加 `--max-mutating-requests-inflight=200`）[[4]](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-apiserver/)。默认配置下业务 ServiceAccount 全归入 `workload-low`（标称 245 席、借用无上限），空闲期可借走他层 123 席、最高占 368 席（61.3%）；锁死 `node-high`/`system`/`leader-election` 零出借并为独立租户层 `tenant-standard`（标称 147 席）设 `borrowingLimitPercent: 25`（最多借 37 席），配合 128 选 6 Shuffle Sharding（单噪声租户全撞概率 $`1.844 \times 10^{-10}`$），可把未加固 `system` 层突发尾延迟从 9.00 s 压至 6.62 s，加固后系统层额外延迟归零[[1]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。
- **APF 管并发不管大 LIST 堆内存，需叠加流式传输与体量估席**：WatchList 把基准内存从 20 GB 压至 2 GB（10 倍），v1.33 流式编码把 10 并发 1 GB 列表从 70–80 GB 压至 3 GB（20 倍），v1.34 默认开启 `SizeBasedListCostEstimate` 并经 PR #133034 把大 `LIST` 座椅上限从 10 提至 100[[5]](https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/)[[6]](https://kubernetes.io/blog/2024/12/17/kube-apiserver-api-streaming/)[[7]](https://kubernetes.io/blog/2025/05/09/kubernetes-v1-33-streaming-list-responses/)。
- **内存超卖 1.50× 与峰值相关性是 OOM 驱逐拐点**：64 GiB 节点（硬驱逐点 63.90 GiB）混部 20 个 `Requests = 2.56 GiB` 的 Pod（承诺率 80%），单 Pod 以 P95 概率 5% 冲顶时，超卖比从 1.25× 升至 1.50×，30 节点月度驱逐概率从 0.43% 跳至 99.92%（月均 7.11 次），2.00× 达 100.00%（月均 343.47 次）；叠加相关性 $`\rho = 0.30`$，2.00× 下单窗口驱逐率达 9.87%（月均 2,131.2 次）[[12]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。
- **本地临时盘（`ephemeral-storage`）驱逐绕过 PDB 且存在句柄漏计盲区**：200 GiB 根盘在余量 80 GiB 时，25 MiB/s 失控写日志只需 54.61 分钟即击穿 `nodefs.available < 10%`[[11]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)；受未关闭 Issue #83107 影响，已删但保持打开句柄的文件对 kubelet 不可见，会率先清退同机无辜邻居[[25]](https://github.com/kubernetes/kubernetes/issues/83107)。
- **四级隔离梯度存在清晰的单租户经济拐点**：按 2026 年 12 月 AWS EKS / GKE 定价（标准 0.10 USD/cluster/hour = 73.00 USD/month，扩展支持 0.60 USD/cluster/hour = 438.00 USD/month），10 个中等租户（24 vCPU / 96 GiB）共享大集群月费 9,949.20 USD，vCluster 共享节点仅 10,229.52 USD（+2.82%），独立节点池 14,714.64 USD（+47.90%），独立 10 集群标准支持 15,396.00 USD（+54.75%）、扩展支持 19,046.00 USD（+84.66%）；单租户达 96–144 vCPU 后，独立集群标准溢价收窄至 17.82%–9.94%[[19]](https://aws.amazon.com/eks/pricing/)[[20]](https://cloud.google.com/kubernetes-engine/pricing)。

本篇衔接全书「多集群平台」爆炸半径与「容量与经济性」主线。[PLT-09](./09-multi-cluster-fleet-architecture.md) 与 [PLT-10](./10-k8s-fleet-upgrades-lifecycle.md) 讨论集群舰队拆分与升级，本篇深入单集群内部的多租户隔离边界。单机内核 cgroup/RDT 隔离见 `SYS-16`，认证鉴权与安全加固见 `SEC-14`，本篇聚焦平台层的 APF 控制面隔离、配额超卖概率与虚拟集群选型。

![共享集群多租户隔离须按控制面、数据面与账单分层设防](assets/11-multi-tenancy-noisy-neighbors/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 单租户 `LIST Pods` 死循环为何打死全集群？APF 怎么配？ | `ServerCL=600`、APF 借还周期、Shuffle Sharding、流式 LIST | `FlowSchema`、`PriorityLevelConfiguration`、`calc/11.py` |
| 第 2 章 | 承诺率 80% 为何仍频发 OOM？日志盘写满怎样触发级联雪崩？ | 二项/Beta-Binomial 超卖模型、`nodefs.available<10%` 硬驱逐 | `LimitRange`、`ResourceQuota`、`kubelet` 指标 |
| 第 3 章 | Namespace 到底隔了什么？多命名空间租户靠什么统一治理？ | 四类原生策略边界、PriorityClass 限额、Capsule、HNC 归档 | `ResourceQuota`、`NetworkPolicy`、Project Capsule |
| 第 4 章 | 共享集群、专池、vCluster 与独立集群在什么体量下切换？ | 四级隔离梯度、vCluster Syncer、EKS/GKE 控制面 TCO 拐点 | vCluster、Taint/Toleration、`calc/11.py` |
| 第 5 章 | 真实 API 轮询风暴、APF 估错与磁盘误杀如何跨租户传导？ | Zalando Route Server、APF `#109106/#133034`、盲区 `#83107` | HTTP ETag 代理、PromQL、`lsof +L1` |
| 第 6 章 | 值班遇 429 限流、节点连环驱逐或租户越界怎么动手核查？ | 12 项量化检查阈值、APF 指标分流与驱逐根因定界 | `kubectl`、PromQL、`python3 calc/11.py` |

---

## 第 1 章 · 控制面噪声邻居：API 风暴、APF 座椅算术与流式 LIST 防线

共享集群中跨命名空间传导最快、影响面最广的故障通道是 `kube-apiserver` 与底层 `etcd`。宿主机 CPU 或内存争用通常先困在单节点内，而控制面是全集群所有租户、kubelet 心跳与控制器选主租约的唯一汇聚点[[8]](https://kubernetes.io/docs/concepts/security/multi-tenancy/)。只要任一租户上线未做 Informer 缓存的轮询脚本或无分页全量 `LIST Pods` 控制器，全集群调度与管控就会在数十秒内停摆。

### 1.1 全局并发上限的失灵与 APF 五步隔离管线

在 API Priority and Fairness（APF，自 v1.29 在 `flowcontrol.apiserver.k8s.io/v1` 稳定）普及前，`kube-apiserver` 仅用 `--max-requests-inflight`（默认 `400`）和 `--max-mutating-requests-inflight`（默认 `200`）做全局计数，不区分请求来源与优先级。一旦失控客户端打满 400 个只读槽位，kubelet 心跳超时致节点 `NotReady`、控制器续约失败触发选主重列，运维人员连执行 `kubectl scale --replicas=0` 止损也会被挡在门外。

启用 APF 后，两个参数相加构成总并发座椅预算 `ServerCL = 400 + 200 = 600` 席。APF 通过 `FlowSchema` 与 `PriorityLevelConfiguration` 两类集群对象处理每条请求：

1. **FlowSchema 分类**：按 `matchingPrecedence` 从小到大匹配，首个命中规则把请求送入对应优先级层（如 `exempt`、`node-high`、`leader-election` 或业务层）。
2. **Distinguisher 切流**：通过 `ByUser` 或 `ByNamespace` 把同层不同租户拆成独立逻辑流。
3. **Shuffle Sharding 选队列**：每个有限队列层维护 `queues` 条队列（业务层默认 128 条），按流哈希随机抽取 `handSize` 条（默认 6 条）手牌，请求入队其中最短的一条（单队长度上限 `queueLengthLimit` 默认 50）。
4. **座椅计费（Seats）**：常规 `GET`/`PATCH` 占 1 席，大 `LIST` 与高扇出写请求按估算工作量占多席。
5. **公平出队与 429 拒载**：按公平排队出队；队列满载或超时返回 HTTP `429` 并递增 `apiserver_flowcontrol_rejected_requests_total`。

![APF 靠分类与洗牌分片队列隔绝单租户 API 风暴](assets/11-multi-tenancy-noisy-neighbors/fig-02.svg)

Shuffle Sharding 依赖组合空间把噪声租户关进局部队列。设层内有 $`Q`$ 条队列、每流抽 $`h`$ 条手牌，当 1 个噪声租户塞满其名下 $`h`$ 条队列时，健康租户全部 $`h`$ 条手牌恰好撞死（全碰撞）与至少撞 1 条队列的概率为：

$$P_{\text{full}}(1) = \frac{1}{\binom{Q}{h}}, \qquad P_{\text{any}}(1) = 1 - \frac{\binom{Q - h}{h}}{\binom{Q}{h}}$$

多个噪声租户同时作乱时，通过动态规划追踪受污染队列并集大小分布可求得精确全碰撞概率（`python3 calc/11.py`）：

| 队列参数 `(Q, h)` | 典型对应层 | 手牌组合数 $`\binom{Q}{h}`$ | 1 噪声租户全撞概率 | 1 噪声租户至少撞 1 队 | 3 噪声租户全撞概率 | 5 噪声租户全撞概率 |
|---|---|---:|---:|---:|---:|---:|
| `(16, 4)` | `leader-election` | 1,820 | $`5.495 \times 10^{-4}`$ | 72.80% | $`8.834 \times 10^{-2}`$ | $`3.168 \times 10^{-1}`$ |
| `(64, 6)` | `node-high` / `system` | 74,974,368 | $`1.334 \times 10^{-8}`$ | 46.01% | $`1.374 \times 10^{-4}`$ | $`2.485 \times 10^{-3}`$ |
| `(128, 6)` | `workload-low` / 租户层 | 5,423,611,200 | $`1.844 \times 10^{-10}`$ | 25.47% | $`2.567 \times 10^{-6}`$ | $`6.184 \times 10^{-5}`$ |
| `(128, 8)` | 高并发自定义层 | 1,429,702,652,400 | $`6.994 \times 10^{-13}`$ | 41.23% | $`3.070 \times 10^{-7}`$ | $`1.937 \times 10^{-5}`$ |

可见 `(128, 6)` 下单个噪声租户虽有 25.47% 概率与健康租户重叠 1 条队列，但健康租户永远选择 6 条中最短队列，全撞饿死概率低至 $`1.844 \times 10^{-10}`$；而若将多租户放进 `(16, 4)` 小池，3 个租户失控就会带来 8.83% 的全撞风险。同时，`queues * queueLengthLimit` 不宜盲目调大，否则排队请求长期驻留堆内存会诱发 `kube-apiserver` OOM[[1]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。

### 1.2 600 席控制面算例：座椅借用重平衡与 `borrowingLimitPercent` 延迟边界

跨优先级层的座椅借用与归还滞后是默认配置最隐蔽的连坐缺口。按 Kubernetes 上游源码 `bootstrap/default.go` 与 `apf_controller.go`，各层座椅配额严格按以下公式计算[[2]](https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/apis/flowcontrol/bootstrap/default.go)[[3]](https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/util/flowcontrol/apf_controller.go)：

$$\text{NominalCL}_i = \left\lceil \text{ServerCL} \cdot \frac{\text{NCS}_i}{\sum_k \text{NCS}_k} \right\rceil, \qquad \text{LendableCL}_i = \operatorname{round}\!\left(\text{NominalCL}_i \cdot \frac{\text{lendablePercent}_i}{100}\right)$$

$$\text{minCL}_i = \text{NominalCL}_i - \text{LendableCL}_i, \qquad \text{BorrowingCL}_i = \begin{cases} \operatorname{round}\!\left(\text{NominalCL}_i \cdot \dfrac{\text{borrowingLimitPercent}_i}{100}\right), & \text{已配置} \\ \text{ServerCL}, & \text{未配置 (nil)} \end{cases}$$

后台重平衡协程每 `borrowingAdjustmentPeriod = 10 s` 调整一次当前可用座椅（平滑衰减系数 `seatDemandSmoothingCoefficient = 0.977`）[[3]](https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/util/flowcontrol/apf_controller.go)。在 `ServerCL = 600` 下，默认 8 层配置（总份数 $`\sum \text{NCS} = 245`$）的精确展开如下（`calc/11.py`）：

| 优先级层 | 默认份数 `NCS` | 默认 `lendablePercent` | 标称 `NominalCL` | 可借出 `LendableCL` | 保底 `minCL` | 默认 `borrowingLimitPercent` |
|---|---:|---:|---:|---:|---:|---|
| `exempt` | 0 | 0% | 0（不限流） | 0 | 0 | 隐式不限 |
| `node-high` | 40 | 25% | 98 | 25 | 73 | 未设（无上限） |
| `system` | 30 | 33% | 74 | 24 | 50 | 未设（无上限） |
| `leader-election` | 10 | 0% | 25 | 0 | 25 | 未设（无上限） |
| `workload-high` | 40 | 50% | 98 | 49 | 49 | 未设（无上限） |
| `workload-low` | 100 | 90% | 245 | 221 | 24 | 未设（无上限） |
| `global-default` | 20 | 50% | 49 | 25 | 24 | 未设（无上限） |
| `catch-all` | 5 | 0% | 13 | 0 | 13 | 未设（Reject） |

默认配置有两个结构隐患：一是所有未匹配自定义 `FlowSchema` 的租户 ServiceAccount 全部挤进 `workload-low`（245 席），且因未设 `borrowingLimitPercent`，空闲时可把其余层的 123 个可借座椅（25 + 24 + 49 + 25）全数借空，膨胀至 368 席（61.3%）；二是 `node-high` 出借 25%（25 席）、`system` 出借 33%（24 席），租户风暴长期借走这些席位后，一旦节点心跳或系统同步突发脉冲撞进 10 秒归还窗口，系统层被迫先压在 `minCL` 上排队。

加固方案保持总份数 245 不变：将 `node-high`、`system`、`leader-election` 的 `lendablePercent` 锁为 `0%`（编辑内建对象前需设注解 `apf.kubernetes.io/autoupdate-spec: "false"` 防止被覆盖[[1]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)），`workload-high` 出借降至 25%（25 席），原 `workload-low` 拆为平台池 `workload-low`（40 份，98 席）与业务租户池 `tenant-standard`（60 份，标称 147 席，`lendablePercent: 50%`，128 队×6 手牌×50 长度）。

构造示意突发算例（`calc/11.py`）：租户风暴期，某噪声租户打满其 6 条队列共 300 个 `LIST` 请求（10 席 × 1.5 s = 4,500 seat-seconds），同时 `node-high` 与 `workload-high` 突遇 1,200 次 0.50 s 脉冲（600 seat-seconds），`system` 突遇 900 次 0.50 s 脉冲（450 seat-seconds）。扫描 `tenant-standard` 的 `borrowingLimitPercent` 得到：

| `borrowingLimitPercent` | 借用额度 `BorrowingCL` | 加固后实借（池 99 席） | 租户有效并发 | 加固后 `workload-high` 借出 / 尾延迟（增幅） | 未加固 `node-high` 借出 / 尾延迟（增幅） | 未加固 `system` 借出 / 尾延迟（增幅） | 噪声租户 300 队满排水 |
|---|---:|---:|---:|---|---|---|---|
| `0%` | 0 | 0 | 147 | 0 席 / 6.12 s（+0.00 s） | 0 席 / 6.12 s（+0.00 s） | 0 席 / 6.08 s（+0.00 s） | 30.6 s |
| `25%`（推荐） | 37 | 37 | 184 | 9 席 / 6.74 s（+0.62 s） | 6 席 / 6.52 s（+0.40 s） | 6 席 / 6.62 s（+0.54 s） | 24.5 s |
| `50%` | 74 | 74 | 221 | 19 席 / 7.59 s（+1.47 s） | 12 席 / 6.98 s（+0.85 s） | 12 席 / 7.26 s（+1.18 s） | 20.4 s |
| `100%` | 147 | 99 | 246 | 25 席 / 8.22 s（+2.10 s） | 25 席 / 8.22 s（+2.10 s） | 24 席 / 9.00 s（+2.92 s） | 18.3 s |
| 无上限（`nil`） | 600 | 99 | 246 | 25 席 / 8.22 s（+2.10 s） | 25 席 / 8.22 s（+2.10 s） | 24 席 / 9.00 s（+2.92 s） | 18.3 s |

![收紧 APF 借用上限把系统突发尾延迟从 9.00s 压到 6.62s](assets/11-multi-tenancy-noisy-neighbors/fig-03.svg)

未加固且不设借用上限时，`system` 突发尾延迟从 6.08 s 升至 9.00 s（+2.92 s，增幅 48.0%），`node-high` 从 6.12 s 升至 8.22 s（+2.10 s）。锁死系统三层零出借后，系统层额外延迟归零；再给 `tenant-standard` 设 `borrowingLimitPercent: 25`（上限 37 席、总并发 184 席），既把常规发版峰值排水从 30.6 s 缩至 24.5 s，又把对 `workload-high` 的最坏延迟增幅封顶在 0.62 s（基线 5.5 s 以上的对比清晰可见）。

以下是 `flowcontrol.apiserver.k8s.io/v1` 多租户配置样例（使用 `ByNamespace` 而非 `ByUser`，防止单租户内建几十个微服务 ServiceAccount 拿到多副手牌污染队列）：

```yaml
apiVersion: flowcontrol.apiserver.k8s.io/v1
kind: PriorityLevelConfiguration
metadata:
  name: tenant-standard
spec:
  type: Limited
  limited:
    nominalConcurrencyShares: 60
    lendablePercent: 50
    borrowingLimitPercent: 25
    limitResponse:
      type: Queue
      queuing:
        queues: 128
        handSize: 6
        queueLengthLimit: 50
---
apiVersion: flowcontrol.apiserver.k8s.io/v1
kind: FlowSchema
metadata:
  name: tenant-standard-workloads
spec:
  matchingPrecedence: 5000
  priorityLevelConfiguration:
    name: tenant-standard
  distinguisherMethod:
    type: ByNamespace
  rules:
    - subjects:
        - kind: Group
          group:
            name: system:serviceaccounts
      resourceRules:
        - verbs: ["*"]
          apiGroups: ["*"]
          resources: ["*"]
          namespaces: ["tenant-*"]
```

配置时需规避优先级反转死锁：如果某个准入 Webhook 或聚合 `APIService` 在处理请求时反过来回调 `kube-apiserver`，且两者共享同一限流优先级层，高负载下可能互等锁死[[1]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)（Webhook 防自锁见 [SEC-15](https://zyaochen.github.io/sre-security/15-admission-webhook-resilience/)）。

### 1.3 APF 拦不住的内存暗礁：WatchList、流式编码与大 LIST 估席

并发座椅限制 CPU 与并发槽位，却挡不住大体积 `LIST` 引发的堆内存尖峰。传统路径先把整批对象在堆上组装并一次性序列化，客户端慢读会把数百 MB 响应钉在内存里；一台 `kube-apiserver` OOM 崩溃后，同样的大列表请求与客户端重连涌向高可用架构中的其他存活副本，可能触发多副本连续雪崩[[6]](https://kubernetes.io/blog/2024/12/17/kube-apiserver-api-streaming/)。Kubernetes 上游通过三项机制堵上了这条缺口：

- **WatchList 流式拉取（KEP-3157）**：将全量 `LIST` 转为基于 Watch 缓存的逐条流式推送。2024 年 12 月官方测试显示内存从约 20 GB 降至 2 GB（10 倍）[[6]](https://kubernetes.io/blog/2024/12/17/kube-apiserver-api-streaming/)；特性门控 `WatchList` 自 v1.34 起 Beta 默认开启，`WatchListClient` 自 v1.35 起默认开启[[5]](https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/)。
- **服务端流式集合编码（v1.33）**：无须客户端改造，对 `*List` 与 `UnstructuredList` 逐项编码并流式写出；2025 年 5 月官方基准（10 并发 × 1 GB 列表）将堆内存从 70–80 GB 压至 3 GB（20 倍）[[7]](https://kubernetes.io/blog/2025/05/09/kubernetes-v1-33-streaming-list-responses/)。
- **按对象体量估席与 100 席上限（v1.34）**：`SizeBasedListCostEstimate` 在 v1.34 默认开启，结合 2025 年 7 月 17 日合入的 PR #133034 将大 `LIST` 座椅上限从 10 提至 100（指标直方图分桶同步扩至 `{1, 2, 4, 8, 16, 32, 64, 100}`），让昂贵全量列表在准入层付出对等席位[[5]](https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/)[[24]](https://github.com/kubernetes/kubernetes/pull/133034)。

---

## 第 2 章 · 数据面噪声邻居：配额超卖的 OOM 概率模型与本地盘连坐雪崩

控制面隔离完成后，同节点混部的租户依然共享物理内存、CPU 时间片、本地根盘、PID 表与网络 conntrack 表[[8]](https://kubernetes.io/docs/concepts/security/multi-tenancy/)。调度器仅在准入瞬间检查 `sum(Requests) <= Allocatable`，不限制 `Limits` 超卖，也不在运行时为突增的内存或本地磁盘兜底。

### 2.1 CPU 与内存的不对称及 kubelet 驱逐排序

CPU 属于可压缩资源，触达 `Limits` 只会被内核节流；内存属于不可压缩资源，耗尽后只能由 `kubelet` 驱逐或 Linux OOM Killer 强杀[[11]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。Kubernetes 按资源声明将 Pod 分为 Guaranteed（每容器 CPU/内存 `Requests == Limits`）、Burstable（部分声明或 `Requests < Limits`）与 BestEffort（均未声明）三档 QoS[[13]](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/)。

当节点可用内存逼近硬驱逐阈值（Linux 默认 `memory.available < 100 MiB`，其中 `memory.available := node.status.capacity[memory] - node.stats.memory.workingSet`），`kubelet` 立即发起节点压力驱逐：硬驱逐既不遵守 `PodDisruptionBudget`（PDB），也不等待 `terminationGracePeriodSeconds`，而是 0 秒立即终止[[12]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。排序分两档：第一档优先清退「实际用量超出 `Requests`」的 BestEffort 与 Burstable Pod，先按较低 `Priority`、再按超出幅度从大到小排序；仅当第一档清空仍不足时，才按 `Priority` 从低到高驱逐 Guaranteed 及未超 `Requests` 的 Burstable Pod[[12]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)（容器 OOM 归因细则见 [SYS-15](https://zyaochen.github.io/sre-system/15-kubelet-qos-eviction/)）。

### 2.2 节点内存超卖比算例：独立二项分布与相关性 Beta-Binomial 模型

在 `calc/11.py` 模型 2 中建立可复算概率模型（节点规格为示意基线，驱逐阈值锚定 kubelet 默认 `100 MiB`）：单节点 `Allocatable = 64.0 GiB`，硬驱逐触发点 $`M_{\text{trig}} = 63.90\text{ GiB}`$；混部 $`n = 20`$ 个 Pod，每个 `Requests = 2.56 GiB`，承诺基线 $`51.20\text{ GiB}`$（80% 承诺率），安全垫 $`H = 12.70\text{ GiB}`$。令超卖比 $`R_{\text{oc}} = \sum \text{Limits} / \text{Allocatable} \in \{1.00, 1.25, 1.50, 1.75, 2.00\}`$，单 Pod 上限增量 $`\Delta m = 3.2 R_{\text{oc}} - 2.56`$，触发驱逐的最小并发峰值 Pod 数为：

$$k^* = \left\lceil \frac{12.7023}{3.2 R_{\text{oc}} - 2.56} \right\rceil$$

设单 Pod 在任意高峰窗口触达 P95 峰值（冲至 `Limit`）的概率为 $`p = 0.05`$；30 节点集群按每日 24 个高峰窗口 × 30 天 = 720 窗口/月，全集群每月共 $`21{,}600`$ 个节点-窗口。同时对比独立突发（二项分布）与共因相关突发（Beta-Binomial，成对相关系数 $`\rho \in \{0.15, 0.30\}`$，$`M=(1-\rho)/\rho`$、$`\alpha=pM`$、$`\beta=(1-p)M`$）：

$$P_{\text{win}}^{\text{corr}}(\rho) = \sum_{k=k^*}^{n} \binom{n}{k} \frac{\mathrm{B}(k+\alpha,\; n-k+\beta)}{\mathrm{B}(\alpha,\; \beta)}, \qquad P_{\text{month}} = 1 - (1 - P_{\text{win}})^{21600}$$

| 节点超卖比 $`R_{\text{oc}}`$ | 节点 `Limits` 总额 | 单 Pod `Limit`（`Lim/Req`） | 最小并发数 $`k^*`$ | 独立突发：单窗口 / 月度 / 月均次数 | 中等相关 $`\rho=0.15`$：单窗口 / 月度 / 月均次数 | 强相关 $`\rho=0.30`$：单窗口 / 月度 / 月均次数 |
|---|---:|---|---:|---|---|---|
| `1.00×` | 64.0 GiB | 3.20 GiB（1.25） | 20 | 0.00%（$`9.54 \times 10^{-27}`$）/ 0.00% / 0.00 次 | 0.00%（$`1.16 \times 10^{-6}`$）/ 2.47% / 0.0 次 | 0.02%（$`1.78 \times 10^{-4}`$）/ 97.84% / 3.8 次 |
| `1.25×` | 80.0 GiB | 4.00 GiB（1.56） | 9 | 0.00%（$`1.98 \times 10^{-7}`$）/ 0.43% / 0.00 次 | 1.21% / 100.00% / 260.6 次 | 3.13% / 100.00% / 676.6 次 |
| `1.50×` | 96.0 GiB | 4.80 GiB（1.88） | 6 | 0.03%（$`3.29 \times 10^{-4}`$）/ 99.92% / 7.11 次 | 4.23% / 100.00% / 914.0 次 | 6.21% / 100.00% / 1,340.8 次 |
| `1.75×` | 112.0 GiB | 5.60 GiB（2.19） | 5 | 0.26%（$`2.57 \times 10^{-3}`$）/ 100.00% / 55.60 次 | 6.30% / 100.00% / 1,360.3 次 | 7.79% / 100.00% / 1,683.4 次 |
| `2.00×` | 128.0 GiB | 6.40 GiB（2.50） | 4 | 1.59%（$`1.59 \times 10^{-2}`$）/ 100.00% / 343.47 次 | 9.37% / 100.00% / 2,023.8 次 | 9.87% / 100.00% / 2,131.2 次 |

![内存超卖升至 2.0 倍且峰值相关时单窗口驱逐率达 9.87%](assets/11-multi-tenancy-noisy-neighbors/fig-04.svg)

结果指向三条硬结论：第一，独立模型下 `1.25× → 1.50×` 是陡坡拐点，月度驱逐概率从 0.43% 跳至 99.92%（月均 7.11 次），`2.00×` 时仅需 4 个 Pod 并发冲顶即爆节点（月均 343.47 次）；第二，一旦同节点业务共享整点批处理或大促高峰（$`\rho = 0.15\text{–}0.30`$），大数定律迅速失效，`2.00×` 单窗口驱逐概率达 9.87%（月均 2,131.2 次）；第三，即使 `1.00×`，由于硬驱逐线在 63.90 GiB 而非 64.0 GiB，强相关全满仍会触线（3.8 次/月）。通用共享池宜通过 `LimitRange` 的 `maxLimitRequestRatio` 约束单容器倍数，并把节点池总超卖比压在 `1.25×` 以内，核心在线交易租户采用 Guaranteed[[10]](https://kubernetes.io/docs/concepts/policy/limit-range/)。

### 2.3 本地临时存储写满与多节点级联 OOM 扩散

节点本地临时存储（`ephemeral-storage`）同时承载容器可写层、`/var/log/pods` 标准输出日志与磁盘型 `emptyDir`（`tmpfs` 内存型 `emptyDir` 计入容器内存）[[11]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。默认 `kubelet` 依赖周期性扫描目录计量，基于 XFS/ext4 project quota 监控 `emptyDir` 卷的内核计量特性 `LocalStorageCapacityIsolationFSQuotaMonitoring` 在 v1.31 升为 Beta 后默认仍为 `false`（且不覆盖容器可写层与标准输出日志）[[5]](https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/)。

沿用 30 节点集群基线：每节点 200 GiB 本地根盘、OS 与镜像已占 100 GiB，默认硬驱逐阈值为 `nodefs.available < 10%`（剩余 20 GiB；另含 `imagefs.available < 15%` 与 `nodefs.inodesFree < 5%`）[[12]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。可用写入缓冲仅 80.0 GiB（81,920 MiB）。一个未设限额、以 25 MiB/s 狂写 debug 日志的 Pod 击穿阈值只需：

$$T_{\text{DiskPressure}} = \frac{80.0 \times 1024}{25.0} = 3{,}276.8\text{ s} \approx 54.61\text{ min}$$

触线后节点被打上 `node.kubernetes.io/disk-pressure:NoSchedule` 污点，kubelet 忽略 PDB 且不按 QoS 分级，而是优先驱逐实际磁盘用量超出 `requests.ephemeral-storage` 的 Pod（先按低优先级、再按超额量降序；未声明 `requests.ephemeral-storage` 等价于请求为 0，只要有盘占用就会落入首批被逐的无辜邻居）[[12]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。若失控多副本拖垮 $`d`$ 台节点，全集群 1,536 GiB 承诺内存涌向剩余 $`30 - d`$ 台存活节点（`calc/11.py`）：

| 失活节点数 $`d`$ | 存活节点数 | 存活节点平均内存承诺率 | 距 63.90 GiB 驱逐水位余量 | 集群状态 |
|---:|---:|---:|---:|---|
| 0 台 | 30 台 | 80.00% | 12.70 GiB | 稳态可承接波动 |
| 1 台 | 29 台 | 82.76% | 10.94 GiB | 轻度收紧 |
| 2 台 | 28 台 | 85.71% | 9.05 GiB | 突发容错下降 |
| 4 台 | 26 台 | 92.31% | 4.83 GiB | 极易触发次生内存 OOM |
| 6 台 | 24 台 | 100.00% | -0.10 GiB | 突破硬驱逐线，全集群级联雪崩 |

![日志盘 54.61 分钟写满即触发磁盘驱逐与级联 OOM](assets/11-multi-tenancy-noisy-neighbors/fig-05.svg)

只需 6 台节点（20%）失活，原本 80% 承诺率的集群就会瞬间满载至 100.00%（余量 `-0.10 GiB`）。工程封堵需三管齐下：在 `kubelet` 配置日志轮转（`containerLogMaxSize: 50Mi`、`containerLogMaxFiles: 3`）、用 `LimitRange` 强制注入 `ephemeral-storage` 默认值与上限、大体积临时数据外置独立块盘或 PVC。

---

## 第 3 章 · Namespace 边界真相：原生配额护栏、盲区与多命名空间治理

裸 Namespace 只隔离对象命名空间与 RBAC 视图，不含算力、网络、对象量或 API QPS 限制[[8]](https://kubernetes.io/docs/concepts/security/multi-tenancy/)。将 Namespace 建设为可用的软多租户防线，需组合四类原生对象并补齐多命名空间治理工具。

### 3.1 四类原生护栏的能力边界与落地顺序

- **`ResourceQuota`（聚合配额）**：在准入时校验命名空间内 CPU、内存、`ephemeral-storage`、PVC 与对象总数（`count/pods`、`count/secrets`、`services.loadbalancers`），保护计算配额与 `etcd` 空间（见 [DATA-08](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)）；但既不驱逐存量 Pod 也不限 API QPS，且启用后要求所有新 Pod 显式申报对应资源，否则准入报错[[9]](https://kubernetes.io/docs/concepts/policy/resource-quotas/)。
- **`LimitRange`（单容器默认值与超卖锁）**：为未填资源的容器注入 `defaultRequest`/`default`，并以 `maxLimitRequestRatio` 封顶单容器 `Limit/Request` 倍数[[10]](https://kubernetes.io/docs/concepts/policy/limit-range/)。新建命名空间时需先下发 `LimitRange` 再下发 `ResourceQuota`，避免存量清单瞬间 `FailedCreate`。
- **`PriorityClass` 作用域配额（防抢占越权）**：高优先级 Pod 在资源不足时可抢占踢出同机低优邻居[[14]](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)。官方文档要求通过带 `scopeSelector` 的 `ResourceQuota` 将普通租户使用系统级或平台高优类的 Pod 配额锁为 `0`[[14]](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)。
- **`NetworkPolicy`（东西向默认拒绝）**：Kubernetes 默认允许跨命名空间任意互通；需自动注入默认拒绝 Ingress/Egress 的基线策略，再按白名单放行 DNS 与授权依赖[[15]](https://kubernetes.io/docs/concepts/services-networking/network-policies/)（CNI 需具备执行能力，排障见 [NET-17](https://zyaochen.github.io/sre-network/17-netpol-ebpf-observability/)）。

![Namespace 仅隔离名称，须叠加四类原生护栏才封住数据面](assets/11-multi-tenancy-noisy-neighbors/fig-06.svg)

以下模板组合了单容器默认限额、命名空间 `1.25×` 聚合超卖上限与高优先级抢占封堵：

```yaml
apiVersion: v1
kind: LimitRange
metadata:
  name: tenant-container-defaults
  namespace: tenant-alpha
spec:
  limits:
    - type: Container
      defaultRequest: { cpu: "250m", memory: "512Mi", ephemeral-storage: "1Gi" }
      default: { cpu: "1000m", memory: "1Gi", ephemeral-storage: "4Gi" }
      max: { cpu: "4", memory: "8Gi", ephemeral-storage: "20Gi" }
      maxLimitRequestRatio: { memory: "1.5" }
---
apiVersion: v1
kind: ResourceQuota
metadata:
  name: tenant-compute-and-objects
  namespace: tenant-alpha
spec:
  hard:
    requests.cpu: "24"
    limits.cpu: "36"
    requests.memory: "96Gi"
    limits.memory: "120Gi"
    requests.ephemeral-storage: "80Gi"
    limits.ephemeral-storage: "160Gi"
    count/pods: "150"
    count/secrets: "200"
    services.loadbalancers: "2"
---
apiVersion: v1
kind: ResourceQuota
metadata:
  name: deny-high-priority-preemption
  namespace: tenant-alpha
spec:
  hard: { pods: "0" }
  scopeSelector:
    matchExpressions:
      - operator: In
        scopeName: PriorityClass
        values: ["system-cluster-critical", "system-node-critical", "platform-high"]
```

另外，宿主机 PID 空间不在 `ResourceQuota` 管辖内，需在 `kubelet` 开启 `podPidsLimit`（如 `4096`）防止单容器 Fork 炸弹打满整机进程表。

### 3.2 多命名空间租户治理：HNC 退场与 Project Capsule

业务团队通常需要按微服务域或环境自助创建多个 Namespace，但原生 `ResourceQuota` 无法跨命名空间汇总预算。早年的 Hierarchical Namespace Controller（HNC，`kubernetes-retired/hierarchical-namespaces`）已于 2025 年 4 月 17 日被官方正式归档为只读仓库[[18]](https://github.com/kubernetes-retired/hierarchical-namespaces)，新平台不宜继续采用。

CNCF 沙箱项目 Project Capsule 成为当前软多租户治理的主流底座：它通过集群级 `Tenant` CRD 把一个租户下辖的多个 Namespace 绑定在同一总预算下，租户 Owner 无须 `cluster-admin` 即可自助创建命名空间，Capsule Admission Webhook 实时校验总配额与命名空间数量上限，并自动继承 `LimitRange`、默认拒绝 `NetworkPolicy`、镜像白名单与节点选择器，辅以 Capsule Proxy 隔离 `kubectl get ns` 的集群列表视图[[17]](https://projectcapsule.dev/)。但 Capsule 仍共享宿主 `kube-apiserver`、etcd 与集群级 CRD；当租户需要独立 CRD 版本、租户级 Operator 或强合规边界时，需要沿隔离梯度继续升级。

---

## 第 4 章 · 多租户隔离梯度模型与 10 租户经济性拐点

把所有租户塞进单一大集群容易引发全局连坐，一刀切给每个团队建独立云集群又会被控制面固定费、节点碎片和舰队升级压垮（升级成本见 [PLT-10](./10-k8s-fleet-upgrades-lifecycle.md)）。合理的架构是以控制面与数据面两根正交轴划分四级梯度，按爆炸半径与 TCO 拐点分层承接[[8]](https://kubernetes.io/docs/concepts/security/multi-tenancy/)。

### 4.1 四级隔离梯度：从软隔离到虚拟控制面与硬集群

1. **L1 软隔离（共享控制面 + 共享节点 + Namespace/APF/Capsule）**：成本最低、利用率最高，适用于同一组织内高度互信的无状态微服务、测试环境及小体量长尾租户（<12 vCPU）；无法解决同名 CRD 版本冲突、Webhook 全局波及或内核级干扰。
2. **L2 强数据面隔离（共享控制面 + 独立节点池 + Taint/Toleration + NetworkPolicy）**：通过租户专属节点池与准入注入的 `nodeSelector`/容忍度彻底切断同机内存 OOM、磁盘写满与内核 cgroup 噪声（需更强沙箱可叠加 Kata/gVisor，见 [SYS-13](https://zyaochen.github.io/sre-system/13-sandbox-microvm/)），并天然支持按节点池分摊云账单；代价是仍共享 API/etcd/CRD，且每个专池独立凑整与 N+1 冗余带来显著碎片税。
3. **L3 虚拟控制面隔离（vCluster：`L3a` 共享宿主节点 / `L3b` 独立节点池）**：Loft Labs 开源的 vCluster 在宿主集群租户命名空间内运行独立 `kube-apiserver`、Controller Manager 与存储，由 Syncer 把底层 Pod、PVC、Service 同步到宿主调度，而把 CRD、RBAC、Namespace 留在虚拟控制面内消化[[16]](https://www.vcluster.com/docs/vcluster/overview/architecture)。租户获得虚拟 `cluster-admin` 并隔离 API/CRD 爆炸半径；工作节点可选默认 Shared Nodes（L3a）或 Private Nodes（L3b，独立节点与独立 CNI/CSI）。宿主侧仍需为每个 Syncer ServiceAccount 配专属 APF `FlowSchema` 与宿主 `ResourceQuota`，防海量 Pod 同步反压宿主调度器。
4. **L4 硬隔离（每租户独立云集群 / 独立云账户 / VPC）**：控制面、etcd、节点、网络、云配额与账单完全物理分离，面向金融/医疗合规、外部不可信 SaaS 客户、核心 Tier-0 业务及体量足以摊薄固定费用的大租户。

![四级隔离梯度在爆炸半径与节点碎片成本之间逐级折中](assets/11-multi-tenancy-noisy-neighbors/fig-07.svg)

### 4.2 10 租户 TCO 算例与单租户规模拐点

云托管控制面定价锚定 2026 年 12 月官方文档：AWS EKS 与 Google GKE 标准支持管理费均为 `0.10 USD/cluster/hour`（730 h 折合 73.00 USD/month），版本过期进入扩展支持（Extended Support）后跃升 6 倍至 `0.60 USD/cluster/hour`（438.00 USD/month）[[19]](https://aws.amazon.com/eks/pricing/)[[20]](https://cloud.google.com/kubernetes-engine/pricing)。示意算例参数（以下单价与开销为示意）：8 vCPU / 32 GiB 节点按 `0.384 USD/hour`（280.32 USD/month）计，扣除单节点 DaemonSet（0.5 vCPU / 2 GiB）后净可用 7.5 vCPU / 30 GiB；每集群基础系统组件占 4 vCPU / 12 GiB，专属 NAT/LB 固定费示意 65.00 USD/cluster/month；每套 vCluster 控制面占 1.0 vCPU / 2.5 GiB。

在基准场景（10 个租户，每租户 24 vCPU / 96 GiB，共享集群留 N+2 冗余、独立池与独立集群各自留 N+1 冗余）下，运行 `python3 calc/11.py` 得出五档月费明细：

| 隔离方案 | 节点总数 | 控制面月费（标准 / 扩展） | 网络固定费（示意） | 节点计算费（示意） | 标准支持总月费（溢价） | 扩展支持总月费（溢价） | 爆炸半径 |
|---|---:|---|---:|---:|---|---|---|
| L1 共享大集群（Namespace+APF） | 35 台 | 73.00 / 438.00 USD | 65.00 USD | 9,811.20 USD | 9,949.20 USD（+0.00%） | 10,314.20 USD（+0.00%） | 控制面 10/10，节点共享 |
| L3a vCluster（共享节点） | 36 台 | 73.00 / 438.00 USD | 65.00 USD | 10,091.52 USD | 10,229.52 USD（+2.82%） | 10,594.52 USD（+2.72%） | 控制面 1/10，节点共享 |
| L2 共享控制面 + 独立节点池 | 52 台 | 73.00 / 438.00 USD | 65.00 USD | 14,576.64 USD | 14,714.64 USD（+47.90%） | 15,079.64 USD（+46.20%） | 控制面 10/10，节点 1/10 |
| L3b vCluster（独立节点池） | 53 台 | 73.00 / 438.00 USD | 65.00 USD | 14,856.96 USD | 14,994.96 USD（+50.72%） | 15,359.96 USD（+48.92%） | 控制面 1/10，节点 1/10 |
| L4 独立 10 个小集群 | 50 台 | 730.00 / 4,380.00 USD | 650.00 USD | 14,016.00 USD | 15,396.00 USD（+54.75%） | 19,046.00 USD（+84.66%） | 控制面 1/10，物理与账户 1/10 |

![10 租户场景下 vCluster 比共享集群仅增 2.82% 月费](assets/11-multi-tenancy-noisy-neighbors/fig-08.svg)

对照表揭示了两个关键反直觉事实：第一，数据面碎片税远贵于控制面隔离——用 vCluster 拆开 10 套 API/CRD 控制面（L1 → L3a）只多 1 台宿主节点（+280.32 USD，+2.82%），而切分 10 个独立节点池（L1 → L2）因独立凑整与 N+1 冗余加 2 台系统池，节点从 35 台增至 52 台（+4,765.44 USD，+47.90%）；第二，独立集群若升级滞后落入云厂商扩展支持期，10 套控制面月费从 730.00 USD 跳至 4,380.00 USD，相对 L1 的溢价从 +54.75% 扩大到 +84.66%。

进一步扫描单租户净体量从 6 vCPU 到 144 vCPU（`calc/11.py`），隔离选型的经济拐点十分清晰：

| 单租户净规模（10 租户） | L1 共享大集群 | L3a vCluster（溢价） | L4 独立 10 集群·标准（溢价） | L4 扩展支持溢价 | 建议梯度 |
|---|---:|---|---|---:|---|
| 6 vCPU / 24 GiB | 3,221.52 USD | 3,501.84 USD（+8.70%） | 9,789.60 USD（+203.88%） | +274.73% | L1 或 L3a |
| 12 vCPU / 48 GiB | 5,464.08 USD | 5,744.40 USD（+5.13%） | 12,592.80 USD（+130.47%） | +178.65% | L1 或 L3a |
| 24 vCPU / 96 GiB | 9,949.20 USD | 10,229.52 USD（+2.82%） | 15,396.00 USD（+54.75%） | +84.66% | L3a（敏感升 L3b） |
| 48 vCPU / 192 GiB | 18,919.44 USD | 19,199.76 USD（+1.48%） | 23,805.60 USD（+25.83%） | +42.37% | L3b 或按合规 L4 |
| 96 vCPU / 384 GiB | 36,859.92 USD | 37,140.24 USD（+0.76%） | 43,428.00 USD（+17.82%） | +26.47% | 优先 L4 独立集群 |
| 144 vCPU / 576 GiB | 54,800.40 USD | 55,080.72 USD（+0.51%） | 60,247.20 USD（+9.94%） | +15.83% | 坚决 L4 独立集群 |

小租户（6–12 vCPU）独立建集群要付 130%–204% 的碎片与固定费溢价；但单租户成长至 96–144 vCPU 后，L4 标准溢价收敛至 17.82%–9.94%，此时切出独立集群既买断物理与控制面故障域，又不必付出高昂碎片代价（Cell 拆分见 [PLT-09](./09-multi-cluster-fleet-architecture.md)，成本分摊见 [PLT-16](./16-cloud-finops-unit-economics.md)）。

---

## 第 5 章 · 典型故障与公开事故：当共享控制面与本地盘防线被击穿

本章呈现一起大规模多租户平台的一手公开工程复盘、两组经 GitHub 上游核实真实合入状态的社区缺陷调查，以及一组复合连坐示意推演。OpenAI 2024 年 12 月 11 日节点遥测全局压垮大型集群控制面的 4 小时 22 分钟事故已在 [PLT-09](./09-multi-cluster-fleet-architecture.md) 5.1 节完整复盘，此处不重复展开。

![API 轮询风暴与本地盘漏计都会跨越命名空间连坐全集群](assets/11-multi-tenancy-noisy-neighbors/fig-09.svg)

### 5.1 【公开事故】Zalando 大规模多租户集群 Skipper Ingress 轮询压垮 etcd 与 API 控制面（2025-02 公开工程实践复盘）

- **背景与规模**：Zalando 在约 200 个 Kubernetes 集群上用自研 HTTP 代理 Skipper 承载多租户 Ingress 与 RouteGroup 流量，管理 15,000 个 Ingress 与 5,000 个 RouteGroup，峰值达 2,000,000 req/s（80%–90% 为服务间调用，日常 500,000–1,000,000 req/s）[[21]](https://engineering.zalando.com/posts/2025/02/scaling-beyond-limits-harnessing-route-server-for-a-stable-cluster.html)。
- **故障传导**：改造前每个 Skipper 实例直接向 `kube-apiserver` 轮询全量 Ingress 与 RouteGroup 并本地解析 Eskip 路由表。单集群 Skipper 增至约 180 实例时，并发轮询压垮底层 `etcd` 并引发严重 API CPU 节流，导致全集群无法正常调度新 Pod，存量 Pod 管理操作同步失败。
- **架构治理与效果**：Zalando 在 Skipper 与 API Server 间引入聚合缓存代理 Route Server（RouteSRV），以 3 秒周期统一轮询 API 并预编译路由表与 HTTP `ETag`，Skipper 无变更时仅收 `HTTP 304 Not Modified`。经 Pre-Processing 模式逐集群比对 `skipper_routes.eskip` 与 `routesrv_routes.eskip` 一致后零停机切换、零 GMV 损失，单组 Route Server 稳承 100 req/s（约 300 个 Skipper 实例），HPA 上限扩至 300 副本。
- **启示**：共享集群里最具破坏力的 API 噪声源常是随业务线性扩容的边缘代理或 DaemonSet；50+ 副本且读取全集群对象的组件应通过缓存代理或 WatchList 把 `O(N)` 轮询收敛为 `O(1)`。

### 5.2 【公开事件·审计报告】Kubernetes APF 座椅估算失真链：委托聚合 API 误计上限（#109106/#109188）与大 LIST 扩容（#98423/#133034）

- **高估堵死同层容量（#109106 → #109188）**：2022 年 3 月报告（Issue #109106），客户端对聚合指标 API（`external.metrics.k8s.io/v1beta1`）发起 `LIST` 时，APF `listWorkEstimator` 因缺本地对象计数跌入异常分支，按 `maximumSeats`（10 席）顶格计费；重入阻塞 10 秒即霸占 10 席挤压同层邻居[[22]](https://github.com/kubernetes/kubernetes/issues/109106)。核实 GitHub 状态，早期 PR `#109187` 未合入（`merged=false`），真正修复由 `wojtek-t` 于 2022 年 3 月 31 日合入的 PR #109188 完成[[23]](https://github.com/kubernetes/kubernetes/pull/109188)。
- **低估放任大 LIST 诱发 OOM（#98423 → #133034）**：2021 年 1 月 Issue #98423 记录集群积压数千 Pending Pod 时扩容 +400 节点，诱发大量列表同步致 `kube-apiserver` 内存冲高至约 90 GB 并 OOMKill[[26]](https://github.com/kubernetes/kubernetes/issues/98423)。旧版 APF 每 100 对象计 1 席且封顶 10 席，拦不住大体积响应；直至 2025 年 7 月 17 日 `serathius` 合入 PR #133034 将 `MaximumListSeatsLimit` 从 10 提至 100，配合 v1.34 默认开启的 `SizeBasedListCostEstimate` 才拉开计费梯度[[24]](https://github.com/kubernetes/kubernetes/pull/133034)。
- **启示**：升级 v1.34+ 前需核查 `apiserver_flowcontrol_work_estimated_seats_bucket` 高分桶分布，防止合法大 `LIST` 在 100 席新上限下突遇 `429`。

### 5.3 【公开事件·审计报告】Kubernetes `ephemeral-storage` 漏计已删打开文件句柄缺陷（#83107，至今未关闭）

- **缺陷现状**：2019 年 9 月 25 日由 Zalando 工程师 `aermakov-zalando` 报告的 Issue #83107，截至 2026 年 12 月仍为 `open` 状态。
- **误杀机制**：Pod 在 `emptyDir` 或容器层写出大文件后删除但进程仍持打开文件描述符（fd），磁盘块不会释放；而 `kubelet`/cAdvisor 默认靠目录遍历统计 `ephemeral-storage`，看不见已 `unlink` 句柄。宿主机 `statfs` 击穿 `nodefs.available < 10%` 触发 `DiskPressure` 时，肇事 Pod 计量近乎为 0，kubelet 于是先杀光同机计量清晰的正常邻居，肇事 Pod 继续写满整机。
- **启示**：由于基于 XFS/ext4 project quota 的 `LocalStorageCapacityIsolationFSQuotaMonitoring`（v1.31 Beta 默认关闭）目前仅覆盖 `emptyDir` 卷而不覆盖容器可写层，`DiskPressure` 排障需默认查 `lsof +L1`，并将高风险日志/批处理租户迁往独立节点池。

### 5.4 【示意】30 节点 10 租户共享集群的控制面与数据面复合连坐推演

以下为按机制构造的示意场景，数字为算例（复算自 `python3 calc/11.py`）。

- **基线环境**：10 租户共享 30 节点 L1 集群（单节点 64 GiB 内存 / 200 GiB 根盘，内存承诺率 80.00% 即 51.20 GiB，未设 `maxLimitRequestRatio`，实际超卖比 2.00× 即 Limits 128.0 GiB；APF 保持默认 8 层配置，`ServerCL = 600`、`workload-low` 无借用上限、`node-high`/`system` 分别出借 25%/33%）。
- **T+0 min（控制面拥堵）**：租户 A 上线缺陷控制器循环执行无分页 `LIST Pods`（10 席 × 1.5 s），`workload-low` 在 10 秒重平衡窗口内借走他层 123 席、总占 368 席（61.3%）；此时 `system` 层突发 900 次同步请求，因 24 席外借，尾延迟由 6.08 s 升至 9.00 s。
- **T+20 min → T+74.6 min（磁盘击穿）**：租户 B 的 4 个副本误开 debug 日志以 25 MiB/s 写盘，54.61 分钟耗尽 80.0 GiB 缓冲、击穿 `nodefs.available < 10%`；4 台节点进入 `DiskPressure` 并忽略 PDB 驱逐 80 个跨租户邻居 Pod。
- **T+78 min（次生 OOM 雪崩）**：被逐 Pod 涌向其余 26 台节点，存活节点内存承诺率跳至 92.31%，距 63.90 GiB 硬驱逐水位的余量缩至 4.83 GiB。叠加整点业务相关性（$`\rho = 0.30`$，常态 2.00× 超卖下单窗口驱逐率已达 9.87%），次生 OOM 再拖垮 2 台以上节点，剩余 24 台承诺率触及 100.00%（余量 `-0.10 GiB`），全集群陷入持续驱逐与调度僵局。
- **前置防线对照**：若系统三层 `lendablePercent=0` 且 `tenant-standard` 设 `borrowingLimitPercent: 25`，租户 A 被锁在 6 条队列内且系统层零附加延迟；若配置日志轮转与 `ephemeral-storage` 上限，租户 B 只触发单容器驱逐；若将节点池超卖比控在 1.25× 内，单次故障不会跨出租户边界。

---

## 第 6 章 · Runbook：多租户隔离巡检、APF 调优与噪声邻居应急止损

值班排障或季度平台体检按以下 12 项逐条执行，算例复算统一运行 `python3 calc/11.py`。

- [ ] **核验 `kube-apiserver` 总座椅与 APF API 版本**：执行 `kubectl get --raw /metrics | grep -E 'apiserver_flowcontrol_(nominal|current)_limit_seats'` 与 `kubectl get prioritylevelconfigurations.flowcontrol.apiserver.k8s.io`。阈值：确认全部清单已迁至 `flowcontrol.apiserver.k8s.io/v1`，且 `node-high`/`system`/`leader-election` 的 `nominal_limit_seats` 未因新增自定义层而被过度稀释。
- [ ] **审计系统关键层零出借与租户借用上限**：执行 `kubectl get prioritylevelconfigurations -o 'custom-columns=NAME:.metadata.name,SHARES:.spec.limited.nominalConcurrencyShares,LEND:.spec.limited.lendablePercent,BORROW:.spec.limited.borrowingLimitPercent,AUTO:.metadata.annotations.apf\.kubernetes\.io/autoupdate-spec'`。阈值：`node-high`/`system`/`leader-election` 的 `LEND > 0` 或业务租户层 `BORROW` 为 `<none>` 即定为 P1 加固项；修改内建对象前先将 `apf.kubernetes.io/autoupdate-spec` 置为 `"false"`。
- [ ] **按 PromQL 定位 APF 429 拒载与大 LIST 席位热点**：查询 Counter `sum by (priority_level, flow_schema) (rate(apiserver_flowcontrol_rejected_requests_total[5m]))`，并用 Histogram `histogram_quantile(0.99, sum by (le, priority_level) (rate(apiserver_flowcontrol_work_estimated_seats_bucket[5m])))` 与 `apiserver_flowcontrol_request_wait_duration_seconds_bucket` 核查高席位列表与尾延迟。阈值：非 `catch-all` 层连续 5 分钟 `rejected > 0` 或 `p99` 排队超 `1.0 s`，立即从审计日志按 `user.username` / `userAgent` 锁定肇事租户。
- [ ] **排查 50+ 副本组件直连 API 轮询风险**：执行 `kubectl get deploy,ds -A -o json | jq -r '.items[] | select((.spec.replicas // 1) >= 50 or .kind=="DaemonSet") | "\(.kind)\t\(.metadata.namespace)/\(.metadata.name)"'`，结合 `sum by (resource, group, scope) (rate(apiserver_request_total{verb="LIST"}[5m]))` 并从审计日志按 `userAgent` 反查高频轮询客户端。阈值：单组件在 50+ 副本下持续 `LIST > 10 req/s` 且未启用 WatchList 或缓存代理的，限期整改（参照第 5.1 节 ETag 代理）。
- [ ] **核查 `SizeBasedListCostEstimate` 与流式 LIST 特性状态**：执行 `kubectl get --raw /metrics | grep -E 'kubernetes_feature_enabled.*(SizeBasedListCostEstimate|WatchList)'`。阈值：超 100 节点的多租户集群仍低于 v1.34 或缺少流式编码保护的，列入优先升级清单；升级前先核查 32/64/100 席高分桶调用方。
- [ ] **巡检租户命名空间 `LimitRange` 与 `ResourceQuota` 覆盖率**：执行 `for ns in $(kubectl get ns -l tenant=true -o jsonpath='{.items[*].metadata.name}'); do printf "%s\tLR=%d\tRQ=%d\n" "$ns" "$(kubectl -n "$ns" get limitrange --no-headers 2>/dev/null | wc -l)" "$(kubectl -n "$ns" get resourcequota --no-headers 2>/dev/null | wc -l)"; done`。阈值：任一计数为 `0` 即按「先 `LimitRange` 后 `ResourceQuota`」顺序补齐。
- [ ] **核算节点内存超卖比并复算月度 OOM 驱逐概率**：在 Prometheus 执行 `sum by (node) (kube_pod_container_resource_limits{resource="memory"}) / on(node) kube_node_status_allocatable{resource="memory"}`，并将超卖比与业务相关性代入 `python3 calc/11.py` 复算。阈值：通用共享池单节点超卖比超过 `1.25` 预警、超过 `1.50` 立即收紧 `maxLimitRequestRatio` 或扩容；核心交易租户要求 Guaranteed。
- [ ] **审计 `ephemeral-storage` 限额、日志轮转与僵尸打开句柄**：检查租户 `LimitRange` 已注入 `ephemeral-storage` 默认值，确认节点 `kubelet` 已配 `containerLogMaxSize: 50Mi` 与 `containerLogMaxFiles: 3`；遇到 `DiskPressure`（`nodefs.available < 10%`）而 cAdvisor 未现大户时，登录节点执行 `lsof +L1 | sort -k7 -n | tail -n 20` 定位已删打开句柄（Issue #83107）并重启肇事容器。
- [ ] **封堵普通租户高优先级 `PriorityClass` 抢占路径**：执行 `kubectl get resourcequota -A -o json | jq -r '.items[] | select(.spec.scopeSelector != null) | "\(.metadata.namespace)/\(.metadata.name)\t\(.spec.scopeSelector.matchExpressions)"'`。阈值：任一普通租户命名空间缺少针对 `system-cluster-critical`/`system-node-critical`/平台高优类的 `pods: "0"` 配额时，24 小时内补齐。
- [ ] **抽检默认拒绝 `NetworkPolicy` 与节点 `podPidsLimit`**：核查每个租户命名空间均存在 `podSelector: {}` 默认拒绝 Ingress/Egress 的 `NetworkPolicy`，并在节点核查 `kubelet` 的 `podPidsLimit`（推荐 `4096`）。阈值：跨租户默认互通或 `podPidsLimit=-1` 定为数据面隔离缺陷。
- [ ] **审计多命名空间框架与 vCluster 宿主隔离**：排查集群是否残留 2025 年 4 月归档的 HNC 并规划迁至 Project Capsule；对 L3 vCluster 租户，核验宿主侧已为每个虚拟集群命名空间配置宿主 `ResourceQuota` 及 Syncer 专属 APF `FlowSchema`。
- [ ] **季度复算隔离梯度 TCO 拐点与云控制面扩展支持费**：按实测租户 vCPU/内存规模与云控定价（0.10 vs 0.60 USD/h）运行 `python3 calc/11.py`。阈值：任一独立集群触发扩展支持费（月增 365 USD/集群）立即排期升级；单租户稳态超 `96 vCPU` 且隔离摩擦频发时启动 L4 独立集群迁移评审；低于 `12 vCPU` 的非合规租户避免单独建集群。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇舰队版本升级与滚动排空：[PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md)
- 下一篇内部开发者平台自助护栏：[PLT-12｜多集群平台｜内部开发者平台（IDP）的可靠性边界：黄金路径抽象泄漏、模板升级爆炸与自助护栏](./12-internal-developer-platform-golden-paths.md)
- 单大集群规模上限与 Cell 化拆分：[PLT-09｜多集群平台｜多集群舰队架构与规模拐点：单大集群上限、Cell 化拆分与跨集群流量治理](./09-multi-cluster-fleet-architecture.md)
- CRD 膨胀对控制面的压力核算：[PLT-03｜声明式底座｜声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价](./03-kubernetes-operators-crossplane.md)
- 多租户云账单分摊与 FinOps 经济性：[PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)

兄弟书目交叉对照：

- Kubernetes 控制循环与工作负载生命周期总览：[SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](https://zyaochen.github.io/sre-runbook/18-kubernetes-sre/)
- 单集群控制面过载数学、Informer 重新 List 风暴与工作队列限速：[CTL-11｜伸缩与编排｜Kubernetes 控制面过载：Informer 重新 List 风暴、API 优先级与公平性、工作队列限速](https://zyaochen.github.io/sre-control/11-k8s-control-plane-overload/)
- 单机 kubelet QoS 驱逐水线与容器 OOM 归因：[SYS-15｜集群与混部｜Kubelet 资源治理：QoS 分级、WorkingSet 口径、驱逐水线与容器 OOM 归因](https://zyaochen.github.io/sre-system/15-kubelet-qos-eviction/)
- 单机 Linux cgroup 混部、L3 Cache 与内存带宽隔离：[SYS-16｜集群与混部｜在离线混部与干扰治理：L3 Cache/内存带宽隔离（RDT）、BPF 调度器与算力回收](https://zyaochen.github.io/sre-system/16-colocation-isolation/)
- 强隔离微虚机与沙箱运行时：[SYS-13｜容器运行时｜强隔离与安全沙箱：seccomp/Landlock、gVisor、Kata 与 Firecracker 微虚机](https://zyaochen.github.io/sre-system/13-sandbox-microvm/)
- 控制面安全加固与准入 Webhook 防自锁：[SEC-14｜云原生与供应链｜Kubernetes 控制面安全加固：API Server 认证鉴权链、etcd 静态加密、Pod 安全标准与元数据 SSRF 封堵](https://zyaochen.github.io/sre-security/14-k8s-controlplane-security/) 与 [SEC-15｜云原生与供应链｜准入控制护栏与防死锁设计：CEL 原生准入、Kyverno/Gatekeeper failurePolicy 抉择与集群自锁复盘](https://zyaochen.github.io/sre-security/15-admission-webhook-resilience/)
- NetworkPolicy 数据面执行与 DNS/eBPF 排障：[NET-17｜云原生｜云原生网络安全与可观测：NetworkPolicy、DNS 竞态与 eBPF 丢包追踪](https://zyaochen.github.io/sre-network/17-netpol-ebpf-observability/)
- etcd BoltDB 存储配额锁死与 Watch 内存风暴：[DATA-08｜共识与协调｜元数据控制面高可用：etcd BoltDB 配额锁死、碎片压缩、Watch 内存风暴与 ZooKeeper 会话闪断](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)

---

## 参考文献

[1] Kubernetes Authors. Kubernetes Documentation: API Priority and Fairness (2026) [https://kubernetes.io/docs/concepts/cluster-administration/flow-control/](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)

[2] Kubernetes Authors. Kubernetes Source Code: APF Default PriorityLevelConfigurations — bootstrap/default.go (2026) [https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/apis/flowcontrol/bootstrap/default.go](https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/apis/flowcontrol/bootstrap/default.go)

[3] Kubernetes Authors. Kubernetes Source Code: APF Borrowing Rebalancing Controller — apf_controller.go (2026) [https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/util/flowcontrol/apf_controller.go](https://github.com/kubernetes/kubernetes/blob/master/staging/src/k8s.io/apiserver/pkg/util/flowcontrol/apf_controller.go)

[4] Kubernetes Authors. Kubernetes Reference: kube-apiserver Command-Line Tools Reference (2026) [https://kubernetes.io/docs/reference/command-line-tools-reference/kube-apiserver/](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-apiserver/)

[5] Kubernetes Authors. Kubernetes Reference: Feature Gates (2026) [https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/](https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/)

[6] Stefan Schimanski, Wojciech Tyczynski, Lukasz Szaszkiewicz (Kubernetes Blog). Enhancing Kubernetes API Server Efficiency with API Streaming (2024) [https://kubernetes.io/blog/2024/12/17/kube-apiserver-api-streaming/](https://kubernetes.io/blog/2024/12/17/kube-apiserver-api-streaming/)

[7] Marek Siarkowicz, Wei Fu (Kubernetes Blog). Kubernetes v1.33: Streaming List responses (2025) [https://kubernetes.io/blog/2025/05/09/kubernetes-v1-33-streaming-list-responses/](https://kubernetes.io/blog/2025/05/09/kubernetes-v1-33-streaming-list-responses/)

[8] Kubernetes Authors. Kubernetes Documentation: Multi-tenancy (2026) [https://kubernetes.io/docs/concepts/security/multi-tenancy/](https://kubernetes.io/docs/concepts/security/multi-tenancy/)

[9] Kubernetes Authors. Kubernetes Documentation: Resource Quotas (2026) [https://kubernetes.io/docs/concepts/policy/resource-quotas/](https://kubernetes.io/docs/concepts/policy/resource-quotas/)

[10] Kubernetes Authors. Kubernetes Documentation: Limit Ranges (2026) [https://kubernetes.io/docs/concepts/policy/limit-range/](https://kubernetes.io/docs/concepts/policy/limit-range/)

[11] Kubernetes Authors. Kubernetes Documentation: Resource Management for Pods and Containers (2026) [https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)

[12] Kubernetes Authors. Kubernetes Documentation: Node-pressure Eviction (2026) [https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)

[13] Kubernetes Authors. Kubernetes Documentation: Pod Quality of Service Classes (2026) [https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/)

[14] Kubernetes Authors. Kubernetes Documentation: Pod Priority and Preemption (2026) [https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)

[15] Kubernetes Authors. Kubernetes Documentation: Network Policies (2026) [https://kubernetes.io/docs/concepts/services-networking/network-policies/](https://kubernetes.io/docs/concepts/services-networking/network-policies/)

[16] Loft Labs. vCluster Official Documentation: Architecture Overview (2026) [https://www.vcluster.com/docs/vcluster/overview/architecture](https://www.vcluster.com/docs/vcluster/overview/architecture)

[17] Project Capsule (CNCF Sandbox). Capsule: Multi-Tenancy and Policy-Based Framework for Kubernetes (2026) [https://projectcapsule.dev/](https://projectcapsule.dev/)

[18] Kubernetes SIG Multicluster. Hierarchical Namespace Controller (HNC) Repository — Archived Read-Only on Apr 17, 2025 (2025) [https://github.com/kubernetes-retired/hierarchical-namespaces](https://github.com/kubernetes-retired/hierarchical-namespaces)

[19] Amazon Web Services. Amazon EKS Pricing (2026) [https://aws.amazon.com/eks/pricing/](https://aws.amazon.com/eks/pricing/)

[20] Google Cloud. Google Kubernetes Engine (GKE) Pricing (2026) [https://cloud.google.com/kubernetes-engine/pricing](https://cloud.google.com/kubernetes-engine/pricing)

[21] Mustafa Abdelrahman (Zalando Engineering). Scaling Beyond Limits: Harnessing Route Server for a Stable Cluster (2025) [https://engineering.zalando.com/posts/2025/02/scaling-beyond-limits-harnessing-route-server-for-a-stable-cluster.html](https://engineering.zalando.com/posts/2025/02/scaling-beyond-limits-harnessing-route-server-for-a-stable-cluster.html)

[22] Kubernetes Community (mborsz). Issue #109106: APF improperly estimates cost for LIST aggregated calls (2022) [https://github.com/kubernetes/kubernetes/issues/109106](https://github.com/kubernetes/kubernetes/issues/109106)

[23] Kubernetes Contributors (wojtek-t). Pull Request #109188: Fix the overestimated cost of delegated API requests in P&F (merged 2022-03-31) (2022) [https://github.com/kubernetes/kubernetes/pull/109188](https://github.com/kubernetes/kubernetes/pull/109188)

[24] Kubernetes Contributors (serathius). Pull Request #133034: Increase maxSeats for List requests (merged 2025-07-17) (2025) [https://github.com/kubernetes/kubernetes/pull/133034](https://github.com/kubernetes/kubernetes/pull/133034)

[25] Kubernetes Community (aermakov-zalando). Issue #83107: Ephemeral storage doesn't account for deleted files with open handles (open) (2019) [https://github.com/kubernetes/kubernetes/issues/83107](https://github.com/kubernetes/kubernetes/issues/83107)

[26] Kubernetes Community (alexcristi). Issue #98423: Kube-apiserver high memory usage on pending pods storm (2021) [https://github.com/kubernetes/kubernetes/issues/98423](https://github.com/kubernetes/kubernetes/issues/98423)

---

上一篇：[PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md) · [目录](./README.md) · 下一篇：[PLT-12｜多集群平台｜内部开发者平台（IDP）的可靠性边界：黄金路径抽象泄漏、模板升级爆炸与自助护栏](./12-internal-developer-platform-golden-paths.md)
