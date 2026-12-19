# PLT-23｜混沌与冷启动｜计划内大规模迁移与退服工程：整机房搬迁、双写对账、僵尸流量清理与下线验收

> 计划内整机房搬迁、跨云迁徙与跨代集群替换极少死在「把新机房搭起来」的前半程，而多半在两处失血：一是在线双写期因增量追平发散、对账误报或过早关闭回切窗口触发数据分叉，二是前 90% 业务切完后，最后 10% 由硬编码 IP、长缓存 DNS 与孤儿定时任务构成的僵尸流量把老机房钉死在双跑账单上，甚至在草率下电时引发跨区中断与告警风暴。计划内大规模迁移与退服需以带宽收敛算术、双向同步状态机、主动黑洞清理与五层逆向合规下线构成完整链路。

## 核心结论

- **迁移追平受制于有效带宽与写增速之差，源库 IOPS 限流常先于专线触顶**：在线总收敛耗时服从 $`T_{\text{total}} = D_0 / (\text{BW}_{\text{mig}} - \lambda_{\text{write}}) = T_{\text{bulk}} / (1 - \rho)`$，收敛前提是 $`\text{BW}_{\text{mig}} > \lambda_{\text{write}}`$。500 TB 基线（40 Gbps 专线有效 4.0 GB/s、目标写 3.0 GB/s、源库 IOPS 限流 2.0 GB/s、写增速 0.40 GB/s 即 $`\rho = 0.20`$）下，瓶颈在源库限流，全量 69.44 h 加追平 17.36 h 共 86.81 h（3.62 天）；$`\rho`$ 升至 0.90 时耗时放大 10 倍至 694.44 h（28.94 天），$`\rho \ge 1.0`$ 发散。
- **最后 10% 退服拖延直接吞噬迁移财务收益**：稳态月节余只在老环境彻底关停后才开始兑现。老区 40 万美元/月、新区 30 万美元/月（稳态月省 10 万美元）、迁移 4 个月、一次性迁移费 15 万美元基线下，按期零尾延关停需重叠投入 105 万美元、Day 0 起 14.5 个月回本；长尾拖延 6 个月则重叠投入升至 285 万美元、回本周期拉长到 38.5 个月（超 3 年），拖延 12 个月达 465 万美元与 62.5 个月。
- **1 ppm 静默漏写无法靠小样本抽查发现，过不归点前须跑全量快照比对**：1 亿行、5 万写/秒基线下，2.0 秒复制延迟在热点键（10% 键占 80% 写）单遍比对产生 0.7968% 误报（每百万次 7,968 条噪声），两遍复核压至 63 条，快照比对压至 0 条。抽样 1 万条对 100 ppm 缺陷漏检率 36.79%，对 1 ppm 缺陷（漏 100 行）漏检率高达 99.00%；99% 检出 1 ppm 需抽样 4,605,168 行，切流前须以离线快照或 Merkle 树全量备用保障[[1]](https://sre.google/sre-book/data-integrity/)[[21]](https://stripe.com/blog/online-migrations)[[22]](https://stripe.dev/blog/how-stripes-document-databases-supported-99.999-uptime-with-zero-downtime-data-migrations)。
- **主动 eBPF 画像叠加分级黑洞预演把长尾退服压缩 68%**：1,000 服务整机房退服，前 90%（700 无状态 + 200 有状态）仅需 18.0 周；剩下 100 项长尾（硬编码 IP、长缓存 DNS、未登记 Cron、外部白名单）若靠被动工单催办（4 项/周）需 25.0 周（占总工期 43.0 周的 58.1%）。改用 eBPF/NetFlow 画像配三轮分级黑洞预演（15 min → 1 h → 24 h）与租约强切，长尾清零压至 8.0 周，总工期降为 26.0 周（省 17.0 周 / 39.5%）[[11]](https://docs.cilium.io/en/stable/observability/hubble/)[[12]](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs.html)。
- **五层逆向摘除防告警风暴，合规销毁靠加密擦除与等待期保护机制解耦速度与风险**：500 台服务器（4,000 块 16 TB 盘，64.0 PB）若先下电再清监控，6,080 条告警源会淹没真实跨区误伤，且 IaC 会自动重建已删实例。按「72 h 零流冻结 → 摘除 IaC `removed`/监控/CMDB/IAM → 计算排空 → 存储归档与 NIST SP 800-88 Rev. 2 加密擦除 → 撤 BGP 与碎盘」五层执行，误告警归零，64 PB 擦除从单遍覆写 22.22 h（另约 60 块坏盘）压至秒级毁密配 7–30 天 KMS 等待期[[15]](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-88r2.pdf)[[16]](https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html)[[17]](https://developer.hashicorp.com/terraform/language/block/removed)。

在全书体系中，本篇填补三处分工空白：兄弟书 `DATA-11` 聚焦单库在线 DDL 与分片扩容，`PLT-19` 解决故障态单区撤离（分钟级止血），`PLT-20` 解决断电或归零冷启动；本篇则覆盖跨度数月的「计划内大规模迁移与彻底退服」——既要在 100% 在线、零丢数下搬走整机房或跨云基础设施，又要顶住长尾阻力完成逻辑销号与物理合规销毁。

![大规模迁移与退服是五阶段完整链路，最后 10% 退服决定真实收益](assets/23-large-scale-migration-decommissioning/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具与算术 |
|---|---|---|---|
| 第 1 章 | PB 级搬迁要跑多久？双跑拖延多烧多少钱？ | $`\text{BW}_{\text{mig}} > \lambda_{\text{write}}`$ 收敛边界、源库限流、离线设备对比、重叠成本模型 | `calc/23.py` Model 1–2、Storage Transfer / DataSync |
| 第 2 章 | 如何在零停机与可回切前提下保证双库一致？ | Expand-Contract 五态状态机、B-tree 排序灌入、双向防环同步、对账误报与漏报算术 | `calc/23.py` Model 3、Scientist、版本门控代理 |
| 第 3 章 | 为何迁完 90% 只花一半时间，清完最后 10% 花掉另一半？ | 90/10 长尾模型、DNS 残留衰减、eBPF/NetFlow 画像、分级黑洞预演（Scream Test） | `calc/23.py` Model 4、Cilium Hubble、VPC Flow Logs |
| 第 4 章 | 下线老机房怎样避免误拔跨区依赖、告警风暴与数据泄露？ | 五层逆向退服次序、Terraform `removed` 解绑、IAM 清理、NIST SP 800-88 Rev. 2 加密擦除 | `calc/23.py` Model 5、`kubectl drain`、KMS 等待期 |
| 第 5 章 | 真实世界里的 PB 级退云、在线搬迁与机房拆机怎样落地？ | Dropbox Magic Pocket、Stripe 双写与 DocDB、Stack Overflow 退服、GitHub/Slack 对照、示意推演 | 官方技术博文与事故复盘核验 |
| 第 6 章 | 执行整机房搬迁与退服验收时按什么强制校验放行？ | 12 项量化验收检查清单（覆盖追平、对账、黑洞、解绑、销毁与留证） | `calc/23.py`、`terraform`、`hubble`、`aws kms` |

---

## 第 1 章 · 迁移拓扑与带宽、时间窗口及双跑成本算术

启动整机房搬迁或跨云迁移前，常见误区是拿「数据总量 ÷ 专线带宽」估算工期，并默认「切流当天老机房费用归零」。前者忽略了源库保护限流与持续写入造成的追平放大，后者忽略了重叠期与长尾退服产生的双倍固定开支[[2]](https://docs.cloud.google.com/architecture/migration-to-gcp-getting-started)。

### 1.1 PB 级离线基线与增量追平收敛公式

设初始存量数据集规模为 $`D_0`$（十进制 1 TB = 1,000 GB、1 GB/s = 8 Gbps）。搬运链路穿越三条串行瓶颈：跨机房网络协议有效吞吐 $`\eta_{\text{net}} \cdot \text{BW}_{\text{net}}`$（常规 $`\eta_{\text{net}} \approx 0.75\text{–}0.85`$）、源端为护在线 P99 施加的迁移读限流 $`\text{BW}_{\text{src}}`$，以及目标端稳定写入上限 $`\text{BW}_{\text{dst}}`$。有效迁移带宽取三者木桶短板：

$$\text{BW}_{\text{mig}} = \min\left(\eta_{\text{net}} \cdot \text{BW}_{\text{net}},\; \text{BW}_{\text{src}},\; \text{BW}_{\text{dst}}\right)$$

在线迁移分两阶段：先对源端快照执行全量拷贝，耗时 $`T_{\text{bulk}} = D_0 / \text{BW}_{\text{mig}}`$；期间业务仍以速率 $`\lambda_{\text{write}}`$ 写入变更（经 CDC / Binlog / Oplog 暂存），全量结束时积压 $`D_{\Delta} = \lambda_{\text{write}} \cdot T_{\text{bulk}}`$。随后增量追平的净追平速率为 $`\text{BW}_{\text{mig}} - \lambda_{\text{write}}`$，收敛充要条件与总耗时闭式解为：

$$\text{BW}_{\text{mig}} > \lambda_{\text{write}}, \qquad \rho = \frac{\lambda_{\text{write}}}{\text{BW}_{\text{mig}}} < 1$$

$$T_{\text{catchup}} = \frac{\lambda_{\text{write}} \cdot T_{\text{bulk}}}{\text{BW}_{\text{mig}} - \lambda_{\text{write}}} = \frac{\rho}{1 - \rho} T_{\text{bulk}}, \qquad T_{\text{total}} = T_{\text{bulk}} + T_{\text{catchup}} = \frac{D_0}{\text{BW}_{\text{mig}} - \lambda_{\text{write}}} = \frac{T_{\text{bulk}}}{1 - \rho}$$

取示意基线（`calc/23.py` Model 1）：$`D_0 = 500\text{ TB}`$；40 Gbps 专线在 $`\eta_{\text{net}} = 0.80`$ 下有效 4.0 GB/s；目标端经排序批量写优化达 3.0 GB/s；但源端生产存储总读池为 10.0 GB/s，SRE 将迁移读限流锁在 20% 即 $`\text{BW}_{\text{src}} = 2.0\text{ GB/s}`$。此时 $`\text{BW}_{\text{mig}} = 2.0\text{ GB/s}`$，瓶颈落在源库限流而非网络链路。在基线写增速 $`\lambda_{\text{write}} = 0.40\text{ GB/s}`$（34.56 TB/天，$`\rho = 0.20`$）下，全量耗时 69.44 h、积压增量 100.0 TB、追平耗时 17.36 h，共 86.81 h（3.62 天）收敛。扫描 $`\rho`$ 从 0.10 至 1.00：

| 写带宽占比 $`\rho = \lambda_{\text{write}} / \text{BW}_{\text{mig}}`$ | 写入增速 $`\lambda_{\text{write}}`$ | 总耗时放大倍数 $`1/(1-\rho)`$ | 纯基线耗时 $`T_{\text{bulk}}`$ | 增量追平耗时 $`T_{\text{catchup}}`$ | 总收敛耗时 $`T_{\text{total}}`$ | 折合天数 |
|---:|---:|---:|---:|---:|---:|---:|
| 0.10 | 0.20 GB/s | 1.11× | 69.44 h | 7.72 h | 77.16 h | 3.22 天 |
| 0.20（主基线） | 0.40 GB/s | 1.25× | 69.44 h | 17.36 h | 86.81 h | 3.62 天 |
| 0.40 | 0.80 GB/s | 1.67× | 69.44 h | 46.30 h | 115.74 h | 4.82 天 |
| 0.50 | 1.00 GB/s | 2.00× | 69.44 h | 69.44 h | 138.89 h | 5.79 天 |
| 0.75 | 1.50 GB/s | 4.00× | 69.44 h | 208.33 h | 277.78 h | 11.57 天 |
| 0.90 | 1.80 GB/s | 10.00× | 69.44 h | 625.00 h | 694.44 h | 28.94 天 |
| 1.00 | 2.00 GB/s | 发散（$`\infty`$） | 69.44 h | 永不收敛 | 永不收敛 | 永不收敛 |

![写入增速逼近迁移带宽上限时，增量追平耗时呈非线性发散](assets/23-large-scale-migration-decommissioning/fig-02.svg)

据此在评审期立下两条硬性保护：一是强制 $`\rho \le 0.50`$ 为绿灯、$`\rho > 0.70`$ 阻断启动，写增速过高时须把全量快照卸载到独立只读从库或离线备份（释放 $`\text{BW}_{\text{src}}`$），并对增量流热点键做合并压缩，避免大促写峰撑爆 Binlog / Oplog 保留窗口；二是同步解除目标端写入瓶颈，如 Stripe DocDB 将源快照按 B-tree 主索引键预排序后再批量灌入，使目标写吞吐提升 10 倍[[22]](https://stripe.dev/blog/how-stripes-document-databases-supported-99.999-uptime-with-zero-downtime-data-migrations)。

### 1.2 大对象跨区、跨云搬运与在线专线 vs 离线设备选型

对象与文件存储的大规模搬迁还受制于海量小文件 LIST 开销与「专线 vs 物理搬运设备」拐点。Google Cloud Storage Transfer Service[[3]](https://docs.cloud.google.com/storage-transfer/docs/overview)、AWS DataSync[[4]](https://docs.aws.amazon.com/datasync/latest/userguide/what-is-datasync.html) 与 Amazon S3 跨区复制[[5]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication.html) 均用清单文件或事件驱动复制替代全桶遍历，并内置限速与校验和。按 `calc/23.py` Model 1 对 500 TB 纯基线种子搬运对比五种方案：

| 搬运链路方案 | 有效灌入速率 | 纯拷贝耗时 | 固定物流与装机耗时 | 基线种子总耗时 | 适用边界 |
|---|---:|---:|---:|---:|---|
| 1 Gbps 常规公网专线（80% 有效） | 0.10 GB/s | 1,388.89 h | 0.0 h | 1,388.89 h（57.87 天） | 不可用于 500 TB 在线迁移，增量早已失控 |
| 10 Gbps 跨区专线（80% 有效） | 1.00 GB/s | 138.89 h | 0.0 h | 138.89 h（5.79 天） | 适合 $`\lambda_{\text{write}} \le 0.4\text{ GB/s}`$ 的中等搬迁 |
| 40 Gbps 专线（受源库 2.0 GB/s 限流） | 2.00 GB/s | 69.44 h | 0.0 h | 69.44 h（2.89 天） | 兼顾源库安全与收敛速度的推荐基线 |
| 100 Gbps 专线（放宽只读副本至 5.0 GB/s） | 5.00 GB/s | 27.78 h | 0.0 h | 27.78 h（1.16 天） | 适合高写增速或要求 48 h 收口的大库 |
| 5 台 100 TB 离线设备（2.5 GB/s + 7 天物流） | 2.50 GB/s | 55.56 h | 168.0 h | 223.56 h（9.31 天） | 仅在专线 ≤ 5 Gbps 或公网出口费极高时胜出 |

已有 10 Gbps 以上稳定专线时，5 台 100 TB 离线设备计入 7 天装盘运输物流（总 9.31 天）反而慢于 10 Gbps 专线（5.79 天），且 9 天增量仍需走网络追平。此外 500 TB 走常规公网出口（约 0.09 美元/GB 示意档）流量费达 4.5 万美元，而走云专线私网（约 0.02 美元/GB）仅 1.0 万美元（计费细则见 `PLT-16`）。

### 1.3 双跑期重叠成本（Overlap Cost）与财务回本拐点模型

老环境的固定月度开支 $`C_{\text{old}}`$（机柜租约、专线月租与预留承诺）具有阶跃不可切分性——只要还有 3% 依赖或 1 个僵尸库留在老机房，整座机笼便无法退租。按 `calc/23.py` Model 2 示意基线：老区 $`C_{\text{old}} = 40`$ 万美元/月、新区 $`C_{\text{new}} = 30`$ 万美元/月（退服后月省 $`\Delta C = 10`$ 万美元）、主动迁移期 $`T_{\text{mig}} = 4.0`$ 个月（新区容量爬坡均值 $`\alpha = 0.75`$）、一次性搬迁与校验费 $`C_{\text{xfer}} = 15`$ 万美元。若最后 10% 长尾滞留导致延迟关停 $`T_{\text{tail}}`$ 个月，额外重叠投入 $`I_{\text{ov}}`$、退服后回本月数 $`T_{\text{payback}}`$ 与 Day 0 总回本周期 $`T_{\text{be}}`$ 为：

$$I_{\text{ov}} = \alpha \cdot C_{\text{new}} \cdot T_{\text{mig}} + 1.0 \cdot C_{\text{new}} \cdot T_{\text{tail}} + C_{\text{xfer}}, \qquad T_{\text{payback}} = \frac{I_{\text{ov}}}{\Delta C}, \qquad T_{\text{be}} = T_{\text{mig}} + T_{\text{tail}} + T_{\text{payback}}$$

| 退服收尾场景 | 长尾拖延 $`T_{\text{tail}}`$ | 主动迁移重叠费 | 长尾双跑纯烧费 | 额外总重叠投入 $`I_{\text{ov}}`$ | 退服后回本月数 | Day 0 起总回本 | 24 个月净收益 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 严格按期关停（零尾延） | 0 个月 | 90 万美元 | 0 万美元 | 105 万美元 | 10.5 个月 | 14.5 个月 | +95 万美元 |
| 常规收尾（拖延 2 月） | 2 个月 | 90 万美元 | 60 万美元 | 165 万美元 | 16.5 个月 | 22.5 个月 | +15 万美元 |
| 长尾停滞（拖延 6 月） | 6 个月 | 90 万美元 | 180 万美元 | 285 万美元 | 28.5 个月 | 38.5 个月 | -145 万美元 |
| 放弃清理（拖延 12 月） | 12 个月 | 90 万美元 | 360 万美元 | 465 万美元 | 46.5 个月 | 62.5 个月 | -385 万美元 |

![长尾退服拖延 6 个月，双跑重叠成本会把回收期拉长至 3 年以上](assets/23-large-scale-migration-decommissioning/fig-03.svg)

在 24 个月核算窗口内，按期关停可净赚 95 万美元；长尾拖延 6 个月仅双跑就多烧 180 万美元，净收益反转成 -145 万美元。立项时应把「老环境清零退服日期」而非「新环境上线日期」写进验收单，并按月披露双跑损耗曲线。

---

## 第 2 章 · 五态在线迁移状态机与双写对账工程

对于 7×24 在线生产基础设施，缺少状态机约束的直接切流轻则丢写脏读，重则像 GitHub 2018-10-21 事故那样制造不可逆跨区双主脑裂[[25]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。成熟范式是将 Parallel Change（Expand-Contract）[[6]](https://martinfowler.com/bliki/ParallelChange.html) 与绞杀者模式（Strangler Fig）[[7]](https://martinfowler.com/bliki/StranglerFigApplication.html)[[8]](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/strangler-fig.html) 固化为可验证、可回切的五态在线迁移状态机。

### 2.1 五态在线迁移状态机：从 Expand 到不归点（PONR）

![五态在线迁移状态机须保留双向同步回切窗口，验完对账再跨不归点](assets/23-large-scale-migration-decommissioning/fig-04.svg)

1. **态 1 · Expand（扩展目标，零影响）**：在目标存储初始化 Schema、分区与索引，并在代理路由或元数据服务（如 Stripe DocDB 的 Chunk Metadata Service[[22]](https://stripe.dev/blog/how-stripes-document-databases-supported-99.999-uptime-with-zero-downtime-data-migrations)）注册迁移意图，旧读写完全无感。
2. **态 2 · Dual-Write + Offline Backfill（双写与离线回填）**：新旧双库并行同步。既可在应用/代理层灰度双写配惰性搬迁、再用离线 Hadoop/Scalding 扫快照并行回填（Stripe 2017[[21]](https://stripe.com/blog/online-migrations)）；也可在存储层将 CDC / Oplog 经 Kafka 与 S3 异步投递目标分片，规避源库读压力与本地 Oplog 容积限制（Stripe 2024）。
3. **态 3 · Shadow Read & Full Reconcile（影子读与全量对账）**：复制滞后收敛至秒级后，在读路径接入 Scientist 类双读实验框架[[9]](https://github.com/github/scientist)——主响应仍取老库，后台实时比对新库结果并记录延迟与差异。待实时差异归零并跑通点时间快照全量对账，再灰度切读流量。
4. **态 4 · Cutover & Reverse-Sync（原子切主与反向同步窗口）**：切主前须建短时写栅栏——如 Stripe DocDB 的版本门控协议：协调器递增源分片版本令牌短暂拒流，排空最后在途增量后再原子更新代理路由，全过程不到 2 秒，少量失败请求由客户端重试吸收。切流后立即开启「新主 → 老库」反向异步同步，保留 7–14 天安全回切窗口。
5. **态 5 · Contract & Point of No Return（越过不归点与约定收口）**：新环境平稳覆盖完整峰值周期后签署关闭反向同步（PONR）。随即在旧读取入口部署硬异常保护机制（如 Stripe 的 `Opus::Error.hard`），下线旧写入路径、冻结老库只读快照并转入退服流程。

### 2.2 幂等写入、冲突消解与防环反向同步

- **单调版本戳条件写（Versioned LWW）**：全量回填与实时 CDC 并发重叠时，旧快照记录可能晚于实时增量到达目标库。须为每条记录绑定源端单调递增版本戳（GTID / LSN），目标端以 `WHERE target.version < incoming.version` 条件更新，杜绝旧数据覆盖新写入。
- **双写部分失败的死信补偿**：应用同步双写时，老库仍是单一事实源；新库写入超时或失败不拖垮主链路，而是记录告警并将主键写入持久化死信队列（DLQ），由后台修复器按主键从老库回灌最新状态。
- **双向同步防环标签（Origin Tagging）**：开启 Reverse-Sync 时，复制器发出的同步写入必须附带来源标签（如专用账号或元数据标记），双向复制服务消费变更流时自动跳过带标签条目，彻底阻断 A↔B 乒乓复制环路。

```python
# 1. 幂等防乱序写入：仅当传入逻辑版本号严格大于目标端现有版本时覆盖
UPSERT_SQL = """
INSERT INTO target_orders (order_id, payload, version_lsn, updated_at)
VALUES (%s, %s, %s, %s)
ON CONFLICT (order_id) DO UPDATE
SET payload = EXCLUDED.payload, version_lsn = EXCLUDED.version_lsn, updated_at = EXCLUDED.updated_at
WHERE target_orders.version_lsn < EXCLUDED.version_lsn;
"""

# 2. 影子读双库比对器：候选库超时或差异绝不影响主链路返回
def shadow_read_compare(key, fetch_old, fetch_new, metrics, timeout_ms=80):
    control = fetch_old(key)
    try:
        candidate = fetch_new(key, timeout_ms=timeout_ms)
        if canonicalize(control) != canonicalize(candidate):
            metrics.inc("migration_reconcile_mismatch_total", labels={"phase": "first_pass"})
            enqueue_two_pass_recheck(key, delay_sec=5)
    except TimeoutError:
        metrics.inc("migration_shadow_timeout_total")
    return control
```

### 2.3 对账误报与漏报算术：为何小样本抽查拦不住 1 ppm 漏写

开启在线对账常遇两难：单遍实时比对因复制滞后刷爆误报，降级为「随机抽查 1 万条」又放过静默漏写。Google SRE Book 第 26 章强调数据完整性必须量化检出概率[[1]](https://sre.google/sre-book/data-integrity/)。在 `calc/23.py` Model 3 中，设数据集 $`N = 10^8`$ 行、全库写速率 $`\Lambda_w = 50{,}000\text{ 写/秒}`$，其中 10% 热点键（$`10^7`$ 行）承载 80% 写入（单键更新率 $`\lambda_h = 4.0 \times 10^{-3}\text{ /s}`$，均匀键为 $`5.0 \times 10^{-4}\text{ /s}`$）。复制滞后为 $`\tau_{\text{lag}}`$ 时，热点键单遍比对瞬态误报率为 $`p_{\text{fp}} = 1 - e^{-\lambda_h \tau_{\text{lag}}}`$，等待 $`W > 2\tau_{\text{lag}}`$ 两遍复核后降至 $`p_{\text{fp}}^2`$：

| 异步复制滞后 $`\tau_{\text{lag}}`$ | 均匀键单遍误报率 | 热点键单遍误报率 | 热点键每百万次单遍误告警 | 热点键两遍复核误报率 | 热点键每百万次两遍误告警 | 点时间快照比对误报 |
|---:|---:|---:|---:|---:|---:|---:|
| 0.1 s | 0.0050% | 0.0400% | 400 条 | 0.00002% | 0 条 | 0 条 |
| 0.5 s | 0.0250% | 0.1998% | 1,998 条 | 0.00040% | 4 条 | 0 条 |
| 2.0 s | 0.1000% | 0.7968% | 7,968 条 | 0.00635% | 63 条 | 0 条 |
| 10.0 s | 0.4988% | 3.9211% | 39,211 条 | 0.15375% | 1,537 条 | 0 条 |
| 30.0 s | 1.4888% | 11.3080% | 113,080 条 | 1.27870% | 12,787 条 | 0 条 |

2.0 秒滞后即可让单遍热点比对产生 7,968 条/百万次噪声；两遍延迟复核压低 99.2% 至 63 条，而点时间快照离线比对直接归零且不耗源库 IOPS。另一端，面对真实静默缺损率 $`p_d`$，独立随机抽样 $`n`$ 条全部漏检的概率为 $`P_{\text{miss}} = (1 - p_d)^n \approx e^{-n p_d}`$，达到置信度 $`1 - \alpha`$ 所需最小样本量为：

$$n_{\min}(p_d, \alpha) = \left\lceil \frac{\ln \alpha}{\ln(1 - p_d)} \right\rceil \approx \left\lceil \frac{-\ln \alpha}{p_d} \right\rceil$$

![百万分之一级漏写无法靠小样本抽查发现，须用全量快照比对备用保障](assets/23-large-scale-migration-decommissioning/fig-05.svg)

抽查 1 万条对 100 ppm 缺陷漏检率达 36.79%，对金融与计费绝不可容忍的 1 ppm 缺陷（1 亿行漏 100 行）漏检率高达 99.00%；99% 检出 1 ppm 需抽样 4,605,168 行，99.9% 需 6,907,752 行。因此在线阶段用两遍复核抓 $`p_d \ge 10^{-4}`$ 管线缺陷，切主前与过不归点前必须跑通全量快照 Diff 或分片 Merkle 树校验，确认差异严格归零。

### 2.4 何时关闭回切窗口：不归点（PONR）四项准入标准

长期挂着反向同步既锁死老机房固定账单，又会因新架构演进导致回切链路静默失效。反向同步窗口应收敛在 7–14 天内，凭四项硬门槛签署 PONR：

- **业务周期完整覆盖**：目标端独立承载 100% 读写并安然度过完整高峰、日终对账与定时批处理周期。
- **全量校验严格归零**：切主后在目标主库与反向同步老库间完成一次全量比对，校验和与行数差异为 0，且无复制死信积压。
- **旧读保护机制 72 小时零触发**：代码层旧读取拦截断言连续 72 小时无任何生产调用命中。
- **Schema 兼容束缚解封**：签发 PONR 变更单关闭反向同步、将老库切为只读冻结态并转入合规归档流程。

---

## 第 3 章 · 「最后 10%」退服黑洞：隐蔽依赖、僵尸流量与硬编码治理

几乎所有主持过整机房退租或跨云迁徙的 SRE 都经历过同一种挫败感：前六个月战报频传，90% 的核心业务流量浩浩荡荡切进了新机房；可到了最后 10%，整个项目仿佛掉进沥青坑——老机房的入口监控图上始终挂着一条怎么也清不掉的几百 QPS 低矮曲线，发了三轮全员邮件无人认领，机房退租期限一延再延，双跑账单越滚越大。

### 3.1 为何前 90% 用一半时间，最后 10% 吞掉另一半时间

前 90% 与后 10% 本质上是两类工程问题。前 90% 属于「标准托管资产」：它们纳入了统一的 CI/CD 流水线、服务发现与平台黄金路径（见 `PLT-12`），归属团队清晰、有现成监控与压测脚本，能够通过平台自动化波次批量迁移。而沉淀在最后 10% 的资产，恰恰是在多年业务演进中被层层过滤下来的「反模式浓缩液」，可归为四类顽疾：

- **静态配置与硬编码 IP**：老旧网关规则、第三方 Webhook 回调配置、早年脚本里的内嵌 IPv4 地址、或者从未迁移到服务发现的固定 VIP，彻底绕开了 DNS 与 GSLB 切流。
- **违反规范的长周期 DNS 缓存**：RFC 1035 定义了资源记录的 TTL 缓存过期机制[[10]](https://datatracker.ietf.org/doc/html/rfc1035)，但现实生产中大量老版本 JVM（早期默认或误配 `networkaddress.cache.ttl=-1` 永久缓存）、长连接 gRPC/HTTP Keep-Alive 连接池与部分运营商递归解析器无视 60 秒低 TTL，进程不重启就永远咬着老机房 IP 不放。
- **未登记的幽灵 Cron 与低频批处理**：跑在某台孤岛跳板机上的月结脚本、季度合规导出任务或数据科学家的临时拉数作业，平时连续 29 天流量为 0，唯独在每月 1 号凌晨或季度末突然向老库发起全表扫描。
- **外部合作方白名单与孤儿服务**：外部银行、支付通道或上游合作伙伴防火墙只放行了老机房的固定出口 NAT IP，修改白名单需走数周跨组织商务审批；或者原业务线早已撤销、负责人离职，但下游仍有上游监控探活或边缘路由在静默依赖它。

在 `calc/23.py` Model 4 中，以一座承载 1,000 个服务与依赖边的待退服机房建立三队列退服模型：队列 1 为 700 个标准无状态服务（70%，平台批迁移速率 70 项/周，耗时 10.0 周）；队列 2 为 200 个有状态数据库与消息队列（20%，双写对账波次 25 项/周，耗时 8.0 周），前 90% 合计仅用 18.0 周。剩余队列 3 为 100 项长尾隐蔽依赖（硬编码 IP 35 项、长缓存 DNS 25 项、未登记 Cron 20 项、外部白名单与孤儿服务 20 项）。若沿用传统的「发工单 + 周会催办」被动治理，平均每周仅能艰难收敛 4 项，清零这 100 项竟需 25.0 周，把总工期拉长到 43.0 周——最后 10% 独吞了 58.1% 的项目时长。

![主动黑洞预演把最后 10% 长尾清零周期从 25 周压缩到 8 周](assets/23-large-scale-migration-decommissioning/fig-06.svg)

同时，Model 4 对「只靠调低 DNS TTL 至 60 秒等待旧流量自然衰减」做了混合客户端衰减推演。设老机房切流前客户端分布为：70% 严格遵守 60 秒 TTL、18% 受粘性递归解析器影响等效 TTL 为 3,600 秒、8% 属于旧版 JVM/长连接池等效衰减周期 86,400 秒、4% 为硬编码 IP 永不衰减：

| 切流后经过时长 | 残留在老机房的旧流量占比 | 主要残留成分拆解 | 工程结论 |
|---|---:|---|---|
| 切流后 5 分钟 | 29.00% | 粘性递归 DNS + 长连接池 + 硬编码 IP | 60 秒 TTL 仅清掉合规客户端，近三成流量仍在老区 |
| 切流后 1 小时 | 18.30% | 粘性递归（6.6%）+ 长连接（7.7%）+ 硬编码（4.0%） | 不能在切 DNS 后 1 小时内做下线判断 |
| 切流后 6 小时 | 10.28% | 长连接池（6.2%）+ 硬编码（4.0%） | 必须对上游网关/长连接服务发起滚动重启或优雅断连 |
| 切流后 24 小时 | 6.94% | 长连接尾（2.9%）+ 硬编码（4.0%） | 剩余流量主体已转向硬编码与顽固进程 |
| 切流后 72 小时 | 4.40% | 极长缓存（0.4%）+ 硬编码（4.0%） | 被动等待边际收益归零 |
| 切流后 168 小时（7 天） | 4.01% | 硬编码 IP 底噪（4.00%） | 永不会自动归零，必须转入主动探测与黑洞治理 |

### 3.2 内核态与网络层流量画像：eBPF / NetFlow 零盲区摸底

打破被动催办僵局的第一步，是不再相信过期的 CMDB 与架构文档，改从网络与内核数据面直接读取客观事实（与 `PLT-18` 的隐蔽依赖发现一脉相承）：

- **主机与集群侧 eBPF 进程级归因**：在 Kubernetes 集群与宿主机侧部署 Cilium Hubble 等 eBPF 可观测基础设施[[11]](https://docs.cilium.io/en/stable/observability/hubble/)，无需修改任何业务代码即可在内核态捕获指向老机房网段（CIDR）或旧域名 IP 的全部 L3/L4/L7 连接，直接反查到精确的源 Pod、Namespace、宿主机进程 PID、启动命令行与 HTTP `Host`/`User-Agent` 头。哪怕某段硬编码 IP 藏在十年前打包的二进制脚本里，只要它发过一个 SYN 包就会立刻现形。
- **VPC Flow Logs 与交换机 NetFlow/sFlow 备用保障**：针对非容器宿主机、遗留硬件网关或外部合作方入站流量，在云上开启 Amazon VPC Flow Logs[[12]](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs.html) 或在物理机房汇聚交换机开启全量 NetFlow 采样，按五元组聚合过去 30 天（覆盖月结任务）所有仍有数据包往来的源地址清单，将原本无主的长尾流量直接映射到具体子网、NAT 出口与业务账号。

下面给出一条可直接用于退服摸底的 Cilium Hubble 与 VPC Flow Logs 排查指令：

```bash
# 1. 在新集群用 Hubble 实时捕获仍发往老机房网段 10.42.0.0/16 的硬编码或旧缓存调用（含源 Pod 与域名）
hubble observe --to-ip 10.42.0.0/16 --verdict FORWARDED -o json \
  | jq -r '[.flow.time, .flow.source.namespace, .flow.source.pod_name, .flow.IP.destination, .flow.l4.TCP.destination_port] | @tsv'

# 2. 在老机房边界网关用 tcpdump / conntrack 统计仍在活跃的远端源 IP Top 20（零侵入排查孤儿调用方）
conntrack -L -d 10.42.0.0/16 2>/dev/null \
  | awk '{for(i=1;i<=NF;i++) if($i~/^src=/) {print $i; break}}' \
  | sort | uniq -c | sort -nr | head -n 20
```

在我们的 1,000 服务算例中，仅靠 eBPF 与 NetFlow 连续 30 天画像即可自动锁定约 75% 僵尸流量的真实归属方，让「找不到是谁在调」不再成为拖延借口。

### 3.3 分级黑洞预演（Scream Test）与租约强约束收口

即便流量画像抓出了源 IP，仍常遇到两类僵局：一是源地址属于无人认领的孤儿服务或外部黑盒系统，查不到活人负责；二是业务方嘴上承诺「下个季度排期改」，却因为老机房一直能通而永远把改造排在需求池最底端。打破这两类僵局的行业通用利器，是带严格安全保护的分级黑洞预演（Scream Test）——通过有计划、可秒级撤销的短时限流或断流，在可控低峰窗口把真正依赖老机房的调用方「逼出水面」，再通过到期强切机制终结无限期拖延。

![清零隐蔽僵尸依赖需三类探测手段联动，不能只靠改低 DNS TTL](assets/23-large-scale-migration-decommissioning/fig-07.svg)

分级黑洞预演绝不是「直接拔网线听谁叫」，必须遵循四条工程纪律：

1. **三阶递增断流节奏**：在提前 7 天向全员公示公告并开通一键应急回滚通道后，依次执行三轮黑洞预演——第 1 轮在工作日上午低峰实施 15 分钟部分限流/返回显式自定义错误头（如 `HTTP 503` + `X-Decom-Warning: dc-old-retiring-2026-10`）或四层防火墙拒绝（TCP `RST` 而非静默 `DROP`，让调用方快速失败暴露报错日志而非卡死线程池）；第 2 轮在一周后延长至 1 小时全量阻断；第 3 轮在终态前两周执行覆盖完整日批周期的 24 小时全量黑洞。每轮一有真实业务报障，5 分钟内放行白名单并立即建单锁定该团队的迁移截止日。
2. **明确区分「拒绝」与「丢弃」**：网络层实施 Scream Test 优先采用 `REJECT`（回 ICMP Unreachable / TCP RST）而非静默黑洞 `DROP`，因为静默丢包会让调用方客户端陷入 30–60 秒连接超时并拖垮上游连接池，可能引发超出预期的级联雪崩；快速拒绝既能立刻点亮上游错误率监控逼出调用方，又把爆炸半径压到最小。
3. **配额冻结与租约到期强约束**：对老机房所有计算、存储与网络配额实施「只减不增」的只读锁定（禁止新建实例、禁止续签 TLS 证书、禁止新开防火墙策略），同时为极少数确需延期的外部合作方白名单签发带硬到期日的短期豁免租约（最长 30 天，且需总监级审批并在双跑费用上直接分摊计入申请方部门预算）。
4. **72 小时零流量冻结验收校验机制**：全部三轮黑洞预演无新增报障且所有豁免租约到期清零后，老机房入口进入连续 72 小时零业务流量冻结观察期（仅允许带外管理网探活），确认无任何业务请求包命中后，方可签发进入物理与逻辑退服阶段的放行令。

回到 `calc/23.py` Model 4：将 eBPF/NetFlow 画像、三轮分级黑洞预演与租约强切联动后，最后 100 项长尾依赖的收敛速率从被动模式的 4 项/周提升至 12.5 项/周，清零耗时从 25.0 周大幅压至 8.0 周，整座机房退服总工期由 43.0 周缩短至 26.0 周（直接节省 17.0 周即 39.5%，折合 3.91 个月，按 Model 2 每月 30 万美元纯双跑计可避开约 117 万美元的无谓双跑重叠成本）。

---

## 第 4 章 · 物理退服、数据留存与合规销毁完整链路

通过 72 小时零流量冻结后，最后一公里仍暗藏三类高频事故：顺序颠倒引爆数千条告警淹没跨区误伤、退役节点残留 IAM 角色与悬空域名（Subdomain Takeover）形成幽灵权限，以及退租硬盘擦除流于形式引发 PII 泄露。

### 4.1 五层逆向退服次序：防告警风暴与防误拔跨区依赖

如果说 `PLT-20` 的区域冷启动是自底向上逐层点亮，整机房退服则是严格镜像的「自顶向下五层逆向拆解」：

![整机房退服须按五层逆向次序逐级摘除，先解绑控制面再物理下电](assets/23-large-scale-migration-decommissioning/fig-08.svg)

- **L5 · 入口与路由冻结层**：确认 GSLB/DNS 权重归零并清除历史记录，网关通过 72 小时零入流冻结验收。
- **L4 · 控制面、IaC、监控与身份摘除层**：物理下电前必过闸门。直接删机器或断电会触发 Terraform/GitOps 自动重建漂移资源（见 `PLT-01`、`PLT-02`、`PLT-07`）；Terraform v1.7+ 原生提供声明式 `removed` 块[[17]](https://developer.hashicorp.com/terraform/language/block/removed)，可经 PR 评审精确选择仅脱离状态管控（`destroy = false`）或受控销毁（`destroy = true`）。同时将退服目标从 Prometheus/Alertmanager 与 CMDB 正式下架（而非仅设临时 Silence），并借助 AWS IAM Last Accessed Information[[18]](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_last-accessed.html) 核实零调用后吊销旧 IAM 角色、Token 与 TLS 证书。
- **L3 · 计算层优雅排空层**：容器节点按波次执行 `kubectl cordon` 与 `kubectl drain` 并尊重 PodDisruptionBudget[[13]](https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/)[[14]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)（见 `PLT-10`），宿主机软关机后保留 7 天待机冷停缓冲，突发孤儿依赖时仍可半小时内 IPMI 拉起。
- **L2 · 存储归档与合规擦除层**：冷停无异常后，将法定留存数据转入 WORM 不可变归档并验 SHA-256，随后对在线与备份介质实施合规净化。
- **L1 · 网络拆线与物理下架层**：防误拔跨区过境依赖（老机房常兼任 BGP Transit Hub 或专线落地），须先在核心路由器执行 Graceful BGP Shutdown 并确认零过境流量，再撤专线、断 PDU、拆线与下架。

在 `calc/23.py` Model 5 中，500 台服务器各挂 12 条主机规则叠加 80 条全局规则共 6,080 个告警源：倒序下电会瞬间引爆 6,080 条误告警淹没真实跨区故障，而先过 L4 解绑再下电可将退服噪声告警压至 0 条（100% 抑制）。

```hcl
# Terraform v1.7+ 声明式退服块：经 PR 评审脱离 State 管控或受控销毁老区模块
removed {
  from = module.legacy_dc_us_nj_compute
  lifecycle {
    destroy = false # 物理机交接销毁流设为 false；云资源直接退服设为 true
  }
}
```

### 4.2 NIST SP 800-88 Rev. 2 介质擦除、加密销毁与销毁凭证完整链路

美国国家标准与技术研究院 2025 年 9 月发布的 NIST SP 800-88 Revision 2《Guidelines for Media Sanitization》定义了三类介质净化等级[[15]](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-88r2.pdf)：

- **Clear（逻辑清除）**：单遍逻辑覆写或恢复出厂设置清除可寻址空间（Rev. 2 明确无需多遍覆写），无法覆盖已屏蔽坏道与预留扇区。
- **Purge（深度净化）**：令前沿实验室亦无法复原且介质可复用。加密擦除（Cryptographic Erase，CE）是 Rev. 2 第 3.2 节正文唯一详述的特定技术净化手段（其余按介质细分的 Purge 技术如 Block Erase、专用 Sanitize 指令等委托 IEEE 2883 规范）——前提是数据从落盘起即全程强加密（≥128-bit，高安全场景经 FIPS 140 验证）且从未明文落盘，通过清零（Zeroization）全部 DEK 密钥副本使海量密文瞬间失效；对多租户云存储而言，CE 常是唯一可行的 Purge 方案。
- **Destroy（物理销毁）**：通过工业碎盘、粉碎或熔炼使介质不可再用且数据不可复原（Rev. 2 明确消磁 Degaussing 本身不构成 Destroy，且对 SSD 无效）。

在 `calc/23.py` Model 5 中对 500 台服务器（4,000 块 16 TB 盘、64.0 PB）对比三种方案：

| 净化方式与 NIST 等级 | 500 台（4,000 盘 / 64 PB）执行耗时 | 介质可复用性 | 工程痛点与合规留证要点 |
|---|---:|---|---|
| Clear（单遍全盘覆写，200 MB/s） | 22.22 h（单盘并行下限） | 可复用 | 约 1.5%（约 60 块）坏盘中途失败须拔出转物理 Destroy |
| Purge（NIST 800-88 加密擦除 CE） | < 0.05 h（秒级毁密） | 可复用 | 须满足全程加密前提，并配 KMS 强制等待期防误删 |
| Destroy（工业碎盘机 150 块/小时） | 26.67 h（纯碎盘运行） | 不可复用 | 50 台规模约 2.67 h；须附监管链、盘序核销与销毁证明 |

为防秒级毁密误伤仍在服役的共享密文，AWS KMS 强制客户托管密钥调用 `ScheduleKeyDeletion` 时设置 7–30 天等待期（默认 30 天），等待期内密钥处于 `PendingDeletion` 不可用状态并在 CloudTrail 记录所有解密报错，相当于加密层的终极 Scream Test，到期后才不可逆抹除密钥材料[[16]](https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html)。退服终态须归档五项凭证：72 h 零流冻结汇总、IaC `removed` PR 记录、IAM/证书吊销清单、KMS 删密 CloudTrail 日志，以及逐盘序列号核销的第三方销毁证书。

---

## 第 5 章 · 公开一手案例与示意推演

以下四组公开工程与事故案例均直接核验自官方博文与事故复盘原文（复盘未披露的数字不补），最后附与 `calc/23.py` 对应的示意推演。

### 5.1 【厂商公告】Dropbox Project Magic Pocket（2013–2015）：逾 90% 约 500 PB 数据迁离 AWS S3 与双跑验证工程

Dropbox 将核心文件块存储从 AWS S3 迁入自研多 EB 级存储系统 Magic Pocket 的两年半战役，是大规模下云迁移的经典样本[[19]](https://dropbox.tech/infrastructure/magic-pocket-infrastructure)[[20]](https://dropbox.tech/infrastructure/inside-the-magic-pocket)。截至 2016 年 3 月公告时，Dropbox 已超 5 亿注册用户、约 500 PB 用户数据（较 2012 年约 40 PB 增长逾 12 倍）。2013 年夏立项的 Magic Pocket 将文件切分为最大 4 MB 的压缩加密不可变块、组织成 1 GB 桶落盘多区域机械硬盘（热数据多副本、冷数据后台纠删码），目标年持久性超 12 个 9、可用性超 4 个 9。

- **半年暗发射双跑**：2014 年 8 月启动 Dark Launch 跨两区镜像真实用户数据，同时额外保留冗余备份 6 个月，直至 2015 年 2 月 27 日（D-Day）才首次由自建系统独占存读。
- **BASE Jump 扩容与物理瓶颈**：2015 年 4 月 30 日启动 6 个月冲刺至 500 PB 以上，专建高速迁移网峰值突破 0.5 Tbps，硬件甚至触及机房卸货码头单次机柜吞吐上限；流量激增打满集群间路由后，团队随即重构了数据放置与集群亲和路由。
- **理性划定最后 10% 边界**：2015 年 10 月 7 日（提前近一月）达成逾 90% 用户数据自建托管且无重大中断或丢数，但未教条清退 100% AWS，而是保留约 10% 适合公有云的局部负载（如 AWS 德国区域满足欧洲企业客户本地合规）。

### 5.2 【厂商公告】Stripe 在线迁移与 DocDB 数据搬运平台（2017 / 2023–2024）：四步双写、排序灌入与两秒版本门控切流

Stripe 2017 年与 2024 年两篇官方架构长文完整呈现了应用层与平台层两代零停机迁移演进[[21]](https://stripe.com/blog/online-migrations)[[22]](https://stripe.dev/blog/how-stripes-document-databases-supported-99.999-uptime-with-zero-downtime-data-migrations)。2017 年搬迁数亿在线 `Subscriptions` 对象出 `Customers` 表时（若按单条 1 秒串行回填 1 亿条需超 3 年），团队遵循四步双写：灰度双写配惰性搬迁 → Hadoop/Scalding 离线扫快照多线程回填 → GitHub Scientist 生产双读实时比对[[9]](https://github.com/github/scientist) → 切读写后在旧数组路径植入 `Opus::Error.hard` 阻断漏网调用并终态清理。

2024 年披露的自研基础设施 DocDB（基于 MongoDB Community 扩展，支撑超 500 万 QPS、5,000+ 集合、2,000+ 分片，2023 年以 99.999% 可用性处理 1 万亿美元支付流水）将迁移抽象为通用 Data Movement Platform（DMP）：注册元数据预建索引 → 按 B-tree 常用索引预排序灌入快照使写入吞吐提升 10 倍 → 从 Kafka/S3 的 CDC Oplog 异步执行带防环标签的双向同步 → 比对点时间快照验完备性 → 通过 Go 数据库代理执行版本门控（Versioned Gating）原子切主，全程不到 2 秒且短暂拒流由重试自动恢复 → 清理源分片。2023 年 DMP 在业务完全无感下搬运 1.5 PB 数据完成分片装箱合并，削减底层分片约四分之三，并以搬运替代了高危跨大版本原地升级。

### 5.3 【厂商公告】Stack Overflow 物理机房彻底退服（2025 年 7 月）：近 15 年自建机房拆机下架与全量碎盘合规销毁

Stack Overflow 2025 年 7 月官方博文《The Great Unracking》记录了运行近 15 年物理机房（2010 年 10 月至 2025 年 7 月）的彻底退服完整链路[[23]](https://stackoverflow.blog/2025/07/16/the-great-unracking-saying-goodbye-to-the-servers-at-our-physical-datacenter/)。在 2023 年将 Teams 迁至 Azure、随后将公开站点迁至 Google Cloud，且新泽西托管商宣布 2025 年年中关停园区后，SRE 团队先于 2025 年 6 月退服科罗拉多州 DR 机房，再于 2025 年 7 月 2 日亲赴新泽西机房下架全部约 50 台物理服务器（每台后端 8 根及以上线缆，含管理/业务网线、KVM 与双路电源线，全部拆下服务器与网络设备在地面堆出七大堆）。为彻底杜绝用户 PII 泄露风险，团队未对任何退役硬件做搬迁复用或转售，全部交由合规处置商碎盘与物理销毁（NIST SP 800-88 Destroy 级），彻底清零全部物理机房与双跑负担。

### 5.4 【公开事故】GitHub 2018-10-21 跨区切主脑裂与 Slack 2021–2023 单元化迁移对照

GitHub 2018 年 10 月 21 日持续 24 小时 11 分钟的降级复盘揭示了「无写栅栏跨区切主」的回切死局[[25]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)：当日 22:52 UTC 更换 100G 光模块引发美东枢纽与主数据中心断链，物理网络仅 43 秒即恢复，但 Orchestrator 已由美西与公有云 Raft 多数派将核心 MySQL 集群切主至美西。网络恢复后新写立即落入美西，而美东原主库内留有断链期未复制的写入，东西岸双主分叉导致完全无法直接回切美东，被迫从备份缓慢重建并保留美东 Binlog 于事后逐类核对与自动化修复。

与之形成正向对照的是 Slack 历时 1.5 年的单元化架构迁移[[24]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)：受 2021 年 6 月 30 日 AWS `us-east-1` 单 AZ 网络灰故障（单 API 扇出数百跨 AZ RPC 导致全区波及）驱动，团队通过 18 个月渐进迁移把核心服务隔离进 AZ 细胞，配边缘 Envoy 与自研 xDS 控制面 Rotor 的加权集群及 RTDS 动态调权（1% 粒度）实现 5 分钟目标内无感排空受损 AZ，把大规模架构迁徙风险分解进可控波次。

![公开工程实践印证大规模迁移成败系于验证流程与彻底下线](assets/23-large-scale-migration-decommissioning/fig-09.svg)

### 5.5 【示意】500 TB 整机房搬迁与长尾退服推演：忽视源库限流与跳过黑洞预演的双重代价

以下为按机制构造的示意场景，数字为算例（与 `calc/23.py` Model 1–5 严格对应）。

某平台需将 1,000 个微服务与 500 TB 数据从老机房（40 万美元/月）迁入新云区（30 万美元/月，稳态月省 10 万美元），计划 4 个月迁完退租。粗放推进会连踩四雷：

1. **带宽错估**：按 40 Gbps 专线（有效 4.0 GB/s）误算 35 小时搬完，忽略源库 2.0 GB/s 限流；大促写增速飙至 1.80 GB/s（$`\rho = 0.90`$），总收敛耗时暴涨至 694.44 小时（28.94 天），第 5 天撑爆源端 Binlog 被迫重来。
2. **小样本漏检**：单遍热点比对刷出近 8,000 条/百万次复制滞后误报后，改用随机抽查 1 万条草率切主并关闭反向同步；10 ppm 静默漏写（漏 1,000 行）以 90.48% 漏检率逃过抽查，月末对账才暴雷。
3. **长尾吞噬收益**：前 90% 在 18 周切完后解散专项组，剩余 100 项长尾靠工单催办拖延 25 周（5.75 个月，约 6 个月，对应 Model 2 的 6 个月尾延档），单长尾期白烧 180 万美元，总回本从 14.5 个月推迟至 38.5 个月，24 个月净亏 145 万美元。
4. **倒序下电风暴**：未解绑监控与 Terraform 就对 500 台服务器下电，6,080 条误告警瞬间淹没一条真实跨区 BGP 过境路由中断，致健康新区丢包 20 分钟；临时做单遍覆写又耗超 22 小时并卡在 60 块坏盘上。

若严格按本文五阶段体系执行：只读副本快照拷贝把 $`\rho`$ 控在 0.20，86.81 小时收敛；两遍复核加点时间全量快照比对归零误漏报，带标签反向同步保留 7 天回切窗；Hubble/Flow Logs 叠加三轮分级黑洞预演与租约强切将长尾压至 8 周（若紧跟 18 周串行收尾对应约 2 个月收尾档、回本 22.5 个月；若与前 90% 窗口并行清零则守住 14.5 个月基线）；五层逆向摘除把退服误告警压至 0 条，最终凭 NIST SP 800-88 Rev. 2 加密擦除与 7–30 天等待期及碎盘凭证干净收口。

---

## 第 6 章 · Runbook：计划内大规模迁移与退服 12 项验收清单

- [ ] **1. 复算迁移有效带宽、写入收敛比 $`\rho`$ 与双跑财务基线**：运行 `python3 calc/23.py --selftest && python3 calc/23.py`，核对目标数据集 $`D_0`$、木桶短板 $`\text{BW}_{\text{mig}}`$、峰值写增速 $`\lambda_{\text{write}}`$ 及双跑重叠预算。阈值：写占比 $`\rho = \lambda_{\text{write}} / \text{BW}_{\text{mig}} > 0.70`$，或计划长尾拖延致 Day 0 回本周期超 24 个月。处置：卸载全量快照至只读从库释放 $`\text{BW}_{\text{src}}`$、启用目标端 B-tree 排序灌入，并在立项书锁定老环境关停死线与月度双跑烧钱看板。
- [ ] **2. 锁定源端迁移保护限流与 CDC 保留窗口**：配置搬运工具带宽上限（如 AWS DataSync 限速或数据库读取并发闸门）并核查 Binlog / Oplog / Kafka 保留时长。阈值：迁移读取致源库线上查询 P99 升幅 > 15%，或 CDC 日志保留窗口 < $`2 \times T_{\text{total}}`$。处置：下调源端并发限流并把变更日志转储至持久化消息队列或对象存储，防止全量未完日志先被截断。
- [ ] **3. 校验离线回填与实时增量并发下的幂等防乱序逻辑**：在预发环境注入「旧快照记录晚于新实时写到达」与「同一变更重放 3 次」用例，核验目标端条件写入逻辑版本号单调性。阈值：任意 1 条测试记录发生旧数据覆盖新数据或重复累计。处置：阻断上线，强制补齐基于 LSN/GTID 的条件更新与死信补偿队列。
- [ ] **4. 核验双向同步防环标签与秒级回切演练**：切流前在影子或预发集群开启「目标 → 源」反向同步，写入测试记录检查是否出现源/目标乒乓循环，并实测一次版本门控切主与回切。阈值：出现任意循环复制事件，或切主写栅栏阻塞时长超过客户端重试预算（> 5 秒）。处置：补全复制来源标记过滤逻辑，调优代理元数据推送延迟至 2 秒以内。
- [ ] **5. 执行点时间全量快照对账，严禁仅凭小样本抽查跨不归点**：切流前与关闭反向同步前分别运行一次全量离线快照 Diff 或分片 Merkle 树校验，在线期实时差异检查启用两遍延迟复核。阈值：全量快照差异条数 > 0，或两遍复核后真实差异率 > 0 ppm。处置：冻结切流与 PONR 签字，定位丢写代码路径并从主事实源全量重灌修复后再验。
- [ ] **6. 切主后激活旧读取路径硬拦截并严控回切窗口期限**：越过不归点（PONR）时，在应用代码旧读分支启用硬异常保护机制（类似 `Opus::Error.hard`），同时关闭反向同步并把老库切为只读。阈值：保护机制开启后 72 小时内仍捕获 ≥ 1 次旧读调用，或反向同步无故延展超 14 天。处置：立即按调用栈定位漏网服务发版清理；严禁长期挂着反向同步形成事实双活。
- [ ] **7. 提前 48 小时下调 DNS TTL 并排查长连接客户端粘性**：执行 `dig +nocmd api.example.com A +noall +answer` 核验目标记录 TTL ≤ 60 s，并审计 JVM `networkaddress.cache.ttl` 及长连接网关配置。阈值：切流后 6 小时老区仍留存 > 15% 旧流量，或存在永久缓存 DNS 的上游服务。处置：对长连接客户端与网关执行优雅滚动重启，释放旧连接池缓存。
- [ ] **8. 部署 eBPF / NetFlow 连续 30 天摸底僵尸流量与硬编码 IP**：在集群侧跑 `hubble observe --to-ip <old-cidr>` 并联合 VPC Flow Logs / 交换机 NetFlow 拉取过去 30 天（覆盖月结 Cron）全部活跃源 IP 清单。阈值：仍有未归属到明确团队与负责人的活跃源地址。处置：按源 IP 反查 Pod/主机 PID、NAT 出口与安全组归属，将无主流量纳入黑洞预演目标清单。
- [ ] **9. 按 15 min → 1 h → 24 h 节奏执行三轮分级黑洞预演（Scream Test）**：在低峰期用边界策略返回快速拒绝（TCP `RST` / `HTTP 503` 带退服提示头）而非静默丢包，备好一键放行脚本；全部三轮通过后进入 72 小时零流量冻结期。阈值：72 小时冻结期内老机房业务网口仍命中 ≥ 1 个真实业务包。处置：中止下电排期，按包头溯源定位漏网月度/季度批处理或外部伙伴白名单，签发限时租约直至归零。
- [ ] **10. 下电前先完成 IaC `removed` 剥离、监控/CMDB 下架与 IAM/证书吊销**：提交含 Terraform `removed` 块的 PR 并完成评审应用，删除老区 Prometheus/Alertmanager 抓取目标，先运行 `aws iam generate-service-last-accessed-details --arn <role-arn>` 再经 `aws iam get-service-last-accessed-details --job-id <id>` 审计并吊销零调用角色与旧 TLS 证书，同步清理悬空 DNS 记录。阈值：下电时仍有退服节点触发监控告警（> 0 条），或 GitOps/IaC 报错尝试重建已下线资源。处置：立刻补齐 L4 控制面解绑清单，确认控制面零漂移后再进入 L3 计算层下线。
- [ ] **11. 优雅排空计算节点、核查跨区 BGP 过境路由并保留 7 天冷停缓冲**：运行 `kubectl cordon <node> && kubectl drain <node> --ignore-daemonsets --delete-emptydir-data` 排空集群，在边界路由器检查是否有健康邻区把老机房当作 BGP 过境跳点，软关机后保持 7 天待机冷停。阈值：存在非零跨区过境流量，或冷停期出现跨区依赖异常报错。处置：先执行 BGP Graceful Shutdown 切走过境流量；若冷停期爆发突发依赖，立即带外开机恢复并补做迁移。
- [ ] **12. 按 NIST SP 800-88 Rev. 2 执行加密擦除或碎盘销毁并归档全套凭证**：冷归档数据校验 SHA-256 落入 WORM 不可变存储后，对云盘/加密存储调用 `aws kms schedule-key-deletion --key-id <id> --pending-window-in-days 14` 执行 Purge 级加密擦除，对物理退租磁盘按序列号交由合规机构物理碎盘（Destroy）。阈值：存在未加密明文落盘却仅做加密擦除的介质、坏盘覆写失败未转碎盘，或缺失销毁证明。处置：凡无法证明从始至终全盘加密的物理盘一律强制物理碎盘，收齐五项销毁凭证后方可正式签署机房退租销号单。

---

## 延伸阅读

本书相关篇章：
- [PLT-01｜声明式基础设施｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md)
- [PLT-02｜声明式基础设施｜基础设施漂移、手动急救与状态对账：Drift 检测、盲目回写灾难与导入治理](./02-config-drift-reconciliation.md)
- [PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md)
- [PLT-16｜容量与经济性｜云平台 FinOps 与可靠性成本权衡：跨 AZ 流量费、预留承诺优化与单位业务成本](./16-cloud-finops-unit-economics.md)
- [PLT-18｜混沌与冷启动｜隐蔽依赖发现与控制面隔离：静态稳定性、强弱依赖降级与隐性单点审计](./18-dependency-mapping-hidden-couplings.md)
- [PLT-19｜混沌与冷启动｜云厂商区域故障与逃生工程：单区撤离 RTO 算术、跨区容量预置与多云现实边界](./19-cloud-provider-outage-evacuation.md)
- [PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md)

兄弟书稿相关篇章：
- [DATA-11｜数据库与多活｜水平分片与无锁变更：一致性哈希与双写迁移、gh-ost 在线 DDL 与元数据锁（MDL）阻塞链](https://zyaochen.github.io/sre-data/11-sharding-online-ddl/)
- [CTL-20｜算力与流量保护｜全局切流作为控制器：切流速率、缓存冷启动、惊群与切回的迟滞](https://zyaochen.github.io/sre-control/20-global-traffic-shift-control/)
- [SEC-07｜身份与机密｜零信任网络与工作负载身份：BeyondCorp 去边界架构、SPIFFE/SPIRE 短周期签发与跨集群身份联邦](https://zyaochen.github.io/sre-security/07-spiffe-zero-trust/)
- [FAC-02｜供电｜UPS 与柴油发电机：电池放电时长、柴发启动带载、燃料储备与切换失败](https://zyaochen.github.io/sre-facility/02-ups-generator/)

---

## 参考文献

[1] Raymond Blum, Rhandeev Singh (ed. Betsy Beyer, Google SRE). Site Reliability Engineering, Chapter 26: Data Integrity: What You Read Is What You Wrote (2016) [https://sre.google/sre-book/data-integrity/](https://sre.google/sre-book/data-integrity/)

[2] Google Cloud Architecture Center. Migrate to Google Cloud: Get started (2026) [https://docs.cloud.google.com/architecture/migration-to-gcp-getting-started](https://docs.cloud.google.com/architecture/migration-to-gcp-getting-started)

[3] Google Cloud Documentation. Storage Transfer Service Overview (2026) [https://docs.cloud.google.com/storage-transfer/docs/overview](https://docs.cloud.google.com/storage-transfer/docs/overview)

[4] Amazon Web Services. What is AWS DataSync? (2026) [https://docs.aws.amazon.com/datasync/latest/userguide/what-is-datasync.html](https://docs.aws.amazon.com/datasync/latest/userguide/what-is-datasync.html)

[5] Amazon Web Services. Amazon S3: Replicating objects within and across Regions (2026) [https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication.html](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication.html)

[6] Danilo Sato, Martin Fowler. Parallel Change (Expand and Contract) (2014) [https://martinfowler.com/bliki/ParallelChange.html](https://martinfowler.com/bliki/ParallelChange.html)

[7] Martin Fowler. Strangler Fig Application (2004 / rev. 2024) [https://martinfowler.com/bliki/StranglerFigApplication.html](https://martinfowler.com/bliki/StranglerFigApplication.html)

[8] AWS Prescriptive Guidance. Strangler fig pattern (2026) [https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/strangler-fig.html](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/strangler-fig.html)

[9] GitHub Open Source. Scientist: A Ruby library for carefully refactoring critical paths (2026) [https://github.com/github/scientist](https://github.com/github/scientist)

[10] P. Mockapetris (IETF). RFC 1035: Domain Names - Implementation and Specification (1987) [https://datatracker.ietf.org/doc/html/rfc1035](https://datatracker.ietf.org/doc/html/rfc1035)

[11] Cilium Documentation. Network Observability with Hubble (2026) [https://docs.cilium.io/en/stable/observability/hubble/](https://docs.cilium.io/en/stable/observability/hubble/)

[12] Amazon Web Services. Logging IP traffic using Amazon VPC Flow Logs (2026) [https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs.html](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs.html)

[13] Kubernetes Documentation. Safely Drain a Node (2026) [https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/](https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/)

[14] Kubernetes Documentation. Disruptions (PodDisruptionBudget) (2026) [https://kubernetes.io/docs/concepts/workloads/pods/disruptions/](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)

[15] National Institute of Standards and Technology (NIST). Special Publication 800-88 Revision 2: Guidelines for Media Sanitization (2025) [https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-88r2.pdf](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-88r2.pdf)

[16] Amazon Web Services. Delete an AWS KMS key (2026) [https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html](https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html)

[17] HashiCorp Developer Documentation. Terraform removed block reference (2026) [https://developer.hashicorp.com/terraform/language/block/removed](https://developer.hashicorp.com/terraform/language/block/removed)

[18] Amazon Web Services. Refine permissions in AWS using last accessed information (2026) [https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_last-accessed.html](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_last-accessed.html)

[19] Akhil Gupta (Dropbox Tech). Scaling to exabytes and beyond (2016) [https://dropbox.tech/infrastructure/magic-pocket-infrastructure](https://dropbox.tech/infrastructure/magic-pocket-infrastructure)

[20] James Cowling (Dropbox Tech). Inside the Magic Pocket (2016) [https://dropbox.tech/infrastructure/inside-the-magic-pocket](https://dropbox.tech/infrastructure/inside-the-magic-pocket)

[21] Jacqueline Xu (Stripe Engineering). Online migrations at scale (2017) [https://stripe.com/blog/online-migrations](https://stripe.com/blog/online-migrations)

[22] Jimmy Morzaria, Suraj Narkhede (Stripe Engineering). How Stripe's document databases supported 99.999% uptime with zero-downtime data migrations (2024) [https://stripe.dev/blog/how-stripes-document-databases-supported-99.999-uptime-with-zero-downtime-data-migrations](https://stripe.dev/blog/how-stripes-document-databases-supported-99.999-uptime-with-zero-downtime-data-migrations)

[23] Ryan Donovan (Stack Overflow Blog). The Great Unracking: Saying goodbye to the servers at our physical datacenter (2025) [https://stackoverflow.blog/2025/07/16/the-great-unracking-saying-goodbye-to-the-servers-at-our-physical-datacenter/](https://stackoverflow.blog/2025/07/16/the-great-unracking-saying-goodbye-to-the-servers-at-our-physical-datacenter/)

[24] Cooper Bethea (Slack Engineering). Slack's Migration to a Cellular Architecture (2023) [https://slack.engineering/slacks-migration-to-a-cellular-architecture/](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)

[25] Jason Warner (GitHub Blog). October 21 post-incident analysis (2018) [https://github.blog/news-insights/company-news/oct21-post-incident-analysis/](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)

---

上一篇：[PLT-20｜混沌与冷启动｜区域级冷启动与零依赖 Bootstrap：Tier-0 依赖破环、启动顺序编排与从零恢复演练](./20-regional-cold-start-bootstrap.md) · [目录](./README.md) · 下一篇：[PLT-21｜索引｜平台工程 Runbook 总表与公开事故案例库](./21-platform-runbook-index.md)
