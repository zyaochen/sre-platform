# PLT-02｜声明式底座｜基础设施漂移、手动急救与状态对账：Drift 检测、盲目回写灾难与导入治理

> **一句话**：线上值班时绕过 IaC 在云控制台手工修改安全组、WAF 或路由止血（ClickOps），若未及时回填代码与状态，会在数天或数周后与下一次例行 `terraform apply` 正面碰撞，把急救规则无声抹除并触发旧故障复发；可落地的解法是以「事件驱动增量 + 低频兜底」的只读巡检、基于合法急救占比阈值的分级裁决，以及 `import` / `moved` / `removed` 声明式纳管链路，系统性封死盲目回写通道。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何故障夜在云控制台手改一条安全组或 WAF 规则几分钟就止血，两周后一次毫无关联的常规发布却让同一事故原地复发？
> - 为何每周一次定时漂移扫描听起来已经做到定期审计，实际上却让 72.29% 的手工急救规则在巡检发现前就被例行 `apply` 无声覆盖？
> - 为何不少巡检脚本仅判断 `tofu plan -refresh-only -detailed-exitcode` 的退出码是否等于 `2`，却在带外变更真实发生时长期静默报绿？
> - 为何对网络入口、WAF 与数据库开启自动纠偏会把平台变成故障放大器，以及如何用 `import` / `moved` / `removed` 块零重建纳管存量资源？
>
> 使用方式：第 1 章建立漂移三态模型、盲目回写链与泊松碰撞算术；第 2 章拆解只读巡检、Plan JSON 解析、OpenTofu 退出码盲区与云 API 配额预算；第 3 章给出四级自动纠偏期望损失决策模型与 `ignore_changes` 所有权边界；第 4 章落地 `import` / `moved` / `removed` 声明式纳管；第 5 章对照公开事故、引擎缺陷审计与示意推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **周检拦不住盲目回写，高频发现与变更前门禁缺一不可**：在急救漂移速率 $`\lambda_d = 0.10\text{ 次/天}`$（年均 36.5 次）、例行发布速率 $`\lambda_{\text{rel}} = 0.50\text{ 次/天}`$ 下，周检（168 h）平均潜伏期达 84.0 h，单次漂移在巡检前被例行发布无声覆盖的碰撞概率高达 72.29%（年均 26.39 次回归）；提速至日检（24 h）降至 21.31%（7.78 次/年），叠加每 1 小时事件驱动检测与 85% 拦截率的变更前 `resource_drift` 门禁，年均盲目回写压低至 0.06 次（年度概率 5.51%）。
- **高频全量轮询撞穿云 API 限流墙，事件驱动混合模式降耗 93.8%**：锚定 Amazon EC2 单账户单区域令牌桶稳态读速率 20 req/s（日上限 1,728,000 次/天，即 172.8 万次/天）[[22]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)，大型 15,000 资源（60 State）平台跑每小时全量扫描日耗 1,440,000 次（144.0 万次/天，占日配额 83.33%），整点惊群峰值 200.0 req/s 会把单次扫描拉长至 69.90 min 导致追尾；改用「CloudTrail 事件增量触发（每小时重扫 2% 变动资源）+ 每日 1 次全量兜底」，日调用降至 88,800 次（8.88 万次/天），直降 93.8%。
- **只读巡检不可单靠退出码 `2`，直接解析 Plan JSON 的 `resource_drift` 才可靠**：Terraform v0.15.4 引入 `-refresh-only` 替代已弃用的 `terraform refresh`[[6]](https://developer.hashicorp.com/terraform/cli/commands/refresh)[[10]](https://github.com/hashicorp/terraform/releases/tag/v0.15.4)，配合 `-detailed-exitcode` 区分无变更（`0`）、错误（`1`）与有变更（`2`）[[5]](https://developer.hashicorp.com/terraform/cli/commands/plan)。但社区议题 `opentofu/opentofu#3107` 实证，`-refresh-only` 模式下部分版本对真实带外漂移仍返回退出码 `0`[[20]](https://github.com/opentofu/opentofu/issues/3107)；生产巡检需以 `show -json` 解析 `resource_drift` 非空作为判据[[8]](https://developer.hashicorp.com/terraform/internals/json-format)。
- **自动纠偏的净收益边界由合法急救占比 $`q`$ 决定**：仅当 $`q < q^*`$ 时自动回写优于人工审批。合规基线（Tier A，$`q = 2.0\% < q^* = 82.40\%`$）自动纠偏期望损失 10.0 USD，适合白名单自动恢复；网络入口（Tier C，$`q = 45.0\% > q^* = 5.89\%`$）与有状态/身份根基（Tier D，$`q = 30.0\% > q^* = 4.16\%`$）开启自动回写会将单次期望损失推高至 22,500.0 USD 与 36,000.0 USD，只适合告警转人工审批；动态弹性参数（Tier B，$`q = 90.0\%`$）经 `lifecycle { ignore_changes }` 移交外部控制器[[7]](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)。
- **声明式 `import`、`moved` 与 `removed` 块取代命令式 State 手术**：Terraform v1.1 `moved`、v1.5 `import` 与 `-generate-config-out`、v1.7 `removed`（OpenTofu v1.7 同版本落地）把存量纳管与跨状态迁移纳入 PR 评审[[1]](https://developer.hashicorp.com/terraform/language/import)[[3]](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)[[4]](https://developer.hashicorp.com/terraform/language/state/remove)[[19]](https://github.com/opentofu/opentofu/releases/tag/v1.7.0)。对 120 个存量 ClickOps 资源分 6 批纳管，工时从 40.80 h 压缩至 7.40 h（提速 5.51 倍、省时 81.86%），并在 Plan 阶段验收零 `ForceNew` 重建。

本篇承接 [PLT-01](./01-iac-state-blast-radius.md) 的状态切分底座，继续深入全书「状态与漂移」维度的第二根支柱——状态文件切分完毕后，如何确保 Git 期望配置、远端 State 与云端真实基础设施三者持续对齐。缺少对账与分级回填机制的声明式底座，会在每一次深夜应急止血之后退化为潜伏的回归触发器，并向后续的持续协调控制器（[PLT-03](./03-kubernetes-operators-crossplane.md)）与 Break-Glass 旁路（[PLT-08](./08-break-glass-emergency-delivery.md)）传递结构性隐患。

![漂移治理用检测、分级决策与声明式纳管封住盲目回写链路](assets/02-config-drift-reconciliation/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何急救止血两周后复发？日检与周检的碰撞风险差多少？ | 三态分离模型、盲目回写链、泊松巡检碰撞闭式解 | `calc/02.py`、Plan Diff |
| 第 2 章 | 只读巡检怎样既不静默失明，又不打爆云 API 配额？ | `-refresh-only`、Plan JSON `resource_drift`、事件增量巡检 | `terraform`/`tofu`、`jq`、CloudTrail |
| 第 3 章 | 哪些资源能自动纠偏、哪些只能告警、哪些该交出所有权？ | 期望损失临界值 $`q^*`$、四级资产矩阵、`ignore_changes` | OPA、CloudFormation Drift、HCP Health |
| 第 4 章 | 存量手工资源与跨状态搬迁如何零停机、零重建纳管？ | `import` + `-generate-config-out`、`moved`、`removed` 块 | Terraform v1.7+ / OpenTofu v1.7+ |
| 第 5 章 | 真实生产中漂移与过期计划怎样演变成全站中断？ | 过期计划叠加三周漂移、带外 WAF 手改、引擎退出码缺陷 | GitLab/CircleCI 复盘、GitHub Issue |
| 第 6 章 | 值班发现漂移或需要安全回填急救规则时怎么按步动手？ | 12 项量化检查阈值、零破坏回填与批量纳管 SOP | `terraform`/`tofu`、`aws`、`jq` |

---

## 第 1 章 · 配置漂移的生命周期、盲目回写灾难与巡检碰撞算术

声明式基础设施常给人一种错觉：只要 Git 仓库里的 `.tf` 文件无人提交，线上生产环境就静止不变。真实生产恰恰相反——突发故障不会等待 PR 审完，弹性控制器每分钟都在调副本，云平台也会在后台更新默认属性。只要云端真实状态绕过 IaC 流水线发生变动，配置漂移（Configuration Drift）就已经产生，而它最具破坏力的阶段是后续某次毫不相关的例行发布将合法急救改动无声抹除。

### 1.1 三态分离模型：配置漂移、状态漂移与未纳管影子

拆解漂移治理，先要区分声明式平台同时存在的三个世界：Git 中的期望配置（Desired Configuration）、上次落盘的远端状态（Prior State，`terraform.tfstate`），以及云厂商控制面中实际承载流量的真实基础设施（Live Cloud Reality）。HCP Terraform 官方健康评估文档明确区分了前两类差异，结合云端审计构成三类分流对象[[9]](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health)：

- **配置漂移（Configuration Drift）**：带外修改触及 HCL 中显式声明的属性，导致真实世界与期望配置冲突。下一次常规 `apply` 会生成反向修改计划，把云端强行拉回 Git 旧值。
- **状态漂移（State Drift）**：云端发生了外部变动（如次级元数据更新或未在 HCL 中显式声明的可选字段变化），使 `tfstate` 与云端不一致，但并未使当前 HCL 失效[[9]](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health)。执行 `apply -refresh-only` 即可对齐状态而不改云端对象。
- **未纳管影子资源（Unmanaged Resources）**：运维人员在控制台直接新建的临时弹性 IP、调试安全组或旁路 S3 桶。因既不在 HCL 也不在 State 中，常规 `terraform plan` 与 HCP Health 对其完全不可见[[9]](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health)，需依靠 CloudTrail 写事件或云资产盘点发现。

三者对应不同处置路径：状态漂移只需安全刷新状态；配置漂移先判别合法性再决定回填代码或撤销改动；影子资源则需先核查归属，再清理或经 `import` 块纳管。

### 1.2 盲目回写灾难的因果链：深夜急救如何变成两周后的定时炸弹

生产中高危配置漂移大多源于善意的应急止血。典型事故链分四步展开：

1. **T0（深夜 P0 止血）**：核心支付网关因上游合作方出口 IP 切换或突发恶意流量引发 5xx 告警。走标准 Git PR 与双人审批链路耗时 15–30 分钟，值班 SRE 直接在 AWS 控制台向入口安全组追加放行 CIDR、调整 WAF 规则或放宽 ALB 健康检查阈值。3 分钟后指标恢复，值班者在群里留下一句「已手改止血，明日补 PR」便结束值守。
2. **T0+1 至 T0+14 天（潜伏与遗忘）**：白班排满高优需求，补填 HCL 的待办沉底；团队其他成员对深夜控制台改动毫不知情，Git 与 `tfstate` 仍停留在 T0 之前的旧基线。
3. **T0+14 天（无害例行发布）**：另一名开发提交一个极小的 PR，例如给同一状态域内某服务调大日志保留天数或新增标签，CI 触发常规 `terraform plan`。
4. **盲目回写复发**：刷新阶段读到 T0 手改的安全组或 WAF 规则，发现其不在 Git 期望配置中，于是在上百行正常 Diff 的夹缝里静默生成一条删除或原地回滚动作。评审人扫过 PR 标题便批准合入；`terraform apply` 落下瞬间，两周前已平息的 P0 故障原地复发。

![手工急救未回填会在例行发布时被无声覆盖引发复发](assets/02-config-drift-reconciliation/fig-02.svg)

更危险的变体是「过期 Plan 复用」或无审核 `-auto-approve`：若审批通过的计划搁置数天乃至数周后才被重新触发（见第 5 章 GitLab.com 事故），评审人连夹缝里的反向 Diff 都看不到。盲目回写之所以排障耗时极长，正是因为最近一次 Git Commit 看起来完全无害，值班人员很难在第一时间联想到它顺带抹掉了两周前别人手点的应急补丁。

### 1.3 漂移潜伏期与发布碰撞算术：为何周检等于放任 72.29% 的急救被覆盖

不少团队复盘后会增设「每周五跑一次定时 Drift 检查」，直觉认为周检已算稳妥。泊松过程算术可以定量测算周检在常规发布频率下的真实拦截率。

建立以下可复算模型（脚本 `calc/02.py` 的 `drift_latency_and_collision` 函数，参数为中型生产核心状态域示意基线）：

- 未回填配置漂移以泊松速率 $`\lambda_d = 0.10\text{ 次/天}`$（0.70 次/周，年均 36.5 次）到达；
- 同一状态域的例行 `terraform apply` 独立以泊松速率 $`\lambda_{\text{rel}} = 0.50\text{ 次/天}`$（每 2 天 1 次，每周 3.5 次）到达；
- 只读 Drift 巡检每 $`T_c`$ 小时（折合 $`T_d = T_c / 24`$ 天）执行一次，发现即建单回填并清零积压。

在单个周期 $`[0, T_d)`$ 内，四个关键指标有精确封闭解：

1. **平均潜伏期（MTTD）**：泊松事件在固定周期内的到达时刻服从均匀分布，条件期望检测延迟为 $`\text{MTTD} = T_c / 2`$。
2. **任意时刻存在未察觉漂移的稳态概率 $`P_{\text{avg}}`$**：窗口末最坏概率为 $`P_{\text{end}} = 1 - e^{-\lambda_d T_d}`$；对周期内随机时刻 $`t \in [0, T_d]`$ 积分平均得：
   $$P_{\text{avg}}(\lambda_d, T_d) = \frac{1}{T_d} \int_0^{T_d} \left(1 - e^{-\lambda_d t}\right) dt = 1 - \frac{1 - e^{-\lambda_d T_d}}{\lambda_d T_d}$$
3. **巡检前发布碰撞概率 $`P_{\text{collide}}`$**：某急救漂移距下一次巡检的剩余等待时间 $`R \sim \text{Uniform}(0, T_d)`$，期间至少到达一次例行发布的条件概率为 $`1 - e^{-\lambda_{\text{rel}} R}`$，求期望得：
   $$P_{\text{collide}}(\lambda_{\text{rel}}, T_d) = \frac{1}{T_d} \int_0^{T_d} \left(1 - e^{-\lambda_{\text{rel}} r}\right) dr = 1 - \frac{1 - e^{-\lambda_{\text{rel}} T_d}}{\lambda_{\text{rel}} T_d}$$
4. **年均回归次数与年度故障概率**：无门禁时期望回归 $`\Lambda_{\text{reg}} = 365\lambda_d \cdot P_{\text{collide}}`$；叠加变更前 `resource_drift` 拦截门禁（拦截率 $`\eta_{\text{gate}} = 85\%`$）后降至 $`\Lambda_{\text{gated}} = \Lambda_{\text{reg}}(1 - \eta_{\text{gate}})`$；年度至少发生一次回归的概率为 $`P_{\text{yr}} = 1 - e^{-\Lambda}`$。

运行 `python3 calc/02.py` 得到 7 档巡检周期的对照结果：

| 巡检周期 | 周期 $`T_c`$ | 平均潜伏期 $`T_c/2`$ | 窗口末漂移概率 $`P_{\text{end}}`$ | 任意时刻漂移概率 $`P_{\text{avg}}`$ | 发布碰撞概率 $`P_{\text{collide}}`$ | 无门禁年均回归 | 无门禁年度概率 | 叠加 85% 门禁年均回归 | 叠加 85% 门禁年度概率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 每 1 小时 | 1 h | 0.5 h | 0.42% | 0.21% | 1.03% | 0.38 次/年 | 31.45% | 0.06 次/年 | 5.51% |
| 每 4 小时 | 4 h | 2.0 h | 1.65% | 0.83% | 4.05% | 1.48 次/年 | 77.22% | 0.22 次/年 | 19.90% |
| 每 12 小时 | 12 h | 6.0 h | 4.88% | 2.46% | 11.52% | 4.20 次/年 | 98.51% | 0.63 次/年 | 46.78% |
| 日检（24 h） | 24 h | 12.0 h | 9.52% | 4.84% | 21.31% | 7.78 次/年 | 99.96% | 1.17 次/年 | 68.85% |
| 3 日检（72 h） | 72 h | 36.0 h | 25.92% | 13.61% | 48.21% | 17.60 次/年 | 100.00% | 2.64 次/年 | 92.86% |
| 周检（168 h） | 168 h | 84.0 h | 50.34% | 28.08% | 72.29% | 26.39 次/年 | 100.00% | 3.96 次/年 | 98.09% |
| 月检（720 h） | 720 h | 360.0 h | 95.02% | 68.33% | 93.33% | 34.07 次/年 | 100.00% | 5.11 次/年 | 99.40% |

![周检让单次急救漂移的发布碰撞概率高达 72.29%](assets/02-config-drift-reconciliation/fig-03.svg)

对照表打破了两个常见误判：第一，周检 84.0 h（3.5 天）的平均潜伏期远超 48 h 的平均发布间隔，导致 72.29% 的带外急救根本等不到周五巡检就被例行发布冲毁，月检碰撞率更是高达 93.33%；第二，即便提速至行业常见的日检（24 h，也是 HCP Terraform 默认健康检查的典型间隔[[9]](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health)），碰撞率仍有 21.31%（无门禁年均 7.78 次回归，年度概率 99.96%）。只有把缩短发现周期（≤1–4 h 或事件驱动）与变更前 `resource_drift` 85% 拦截门禁串联起来，年均盲目回写才能压低到 0.06–0.22 次。

### 1.4 灵敏度分析：放任 ClickOps 频次会让高频巡检失效

保持例行发布速率 $`\lambda_{\text{rel}} = 0.50\text{ 次/天}`$ 不变，`calc/02.py` 给出 5 档不同 ClickOps 频率下（无门禁）的年均盲目回写次数：

| 漂移产生速率 $`\lambda_d`$ | 年均漂移总数 | 每 4 小时巡检（年均回归） | 日检 24 h（年均回归） | 周检 168 h（年均回归） |
|---|---:|---:|---:|---:|
| 0.25 次/周（严格 IAM 收口） | 13.0 次/年 | 0.53 次/年 | 2.77 次/年 | 9.40 次/年 |
| 0.50 次/周（受控应急审批） | 26.0 次/年 | 1.05 次/年 | 5.54 次/年 | 18.80 次/年 |
| 0.70 次/周（中型团队基准） | 36.4 次/年 | 1.48 次/年 | 7.76 次/年 | 26.31 次/年 |
| 1.50 次/周（宽松控制台权限） | 78.0 次/年 | 3.16 次/年 | 16.62 次/年 | 56.39 次/年 |
| 3.00 次/周（频繁 ClickOps） | 156.0 次/年 | 6.32 次/年 | 33.24 次/年 | 112.77 次/年 |

当生产控制台长期敞开导致每周出现 3.00 次手改（156.0 次/年），哪怕每 4 小时扫一次，年均依然会撞出 6.32 次盲目回写。压低风险需同时收紧入口：以 IAM 与 AWS SCP 回收日常写权限，仅经带工单与时效的 Break-Glass 通道放行急救（详见 [PLT-08](./08-break-glass-emergency-delivery.md)），再由高频巡检兜底。

---

## 第 2 章 · 只读 Drift 巡检工程：Refresh-Only 模式、Plan JSON 解析与云 API 配额预算

把检测周期压进小时级会立刻碰到两类硬工程难题：一是引擎退出码与只读语义的隐蔽陷阱，二是上万资源高频刷新触碰云厂商账户级 API 令牌桶上限。

### 2.1 从已弃用的 `terraform refresh` 到 `-refresh-only` 与 Plan JSON 解析

早期运维常直接跑 `terraform refresh` 检查差异。HashiCorp 官方文档已将该命令正式标为弃用（deprecated），因其未经评审就直接把远端读取结果覆盖写入 State，一旦凭证错配或资源被外部误删，会立即把损坏状态落盘[[6]](https://developer.hashicorp.com/terraform/cli/commands/refresh)。

2021 年 5 月发布的 Terraform v0.15.4 引入了专用规划模式 `-refresh-only`[[10]](https://github.com/hashicorp/terraform/releases/tag/v0.15.4)，OpenTofu 完整沿用同一语义[[18]](https://opentofu.org/docs/cli/commands/plan/)：

- **`plan -refresh-only`**：仅向云 API 发起只读查询，比对 Prior State 与 Live Reality，既不提议修改云端对象也不改写 State。巡检作业常加 `-lock=false` 避免抢锁阻塞业务发布，但告警去重逻辑需静默过滤近 10 分钟内有活跃 CI `apply` 的状态域[[5]](https://developer.hashicorp.com/terraform/cli/commands/plan)。
- **`apply -refresh-only`**：仅在人工审阅确认「接受带外变更入 State」后执行，只更新状态文件与根模块输出，不向云端发送写请求；它不会改写 `.tf` 源码，仍需配套提交 HCL PR 对齐配置。
- **禁用 `-refresh=false` 提速反模式**：官方 `plan` 文档明确指出，关闭刷新会跳过远端校验，令引擎对带外漂移彻底失明；提速正途是按 [PLT-01](./01-iac-state-blast-radius.md) 切分状态域。

把 `-refresh-only` 接入 CI 定时告警时，有一个极易踩中的退出码盲区。按 CLI 文档，`-detailed-exitcode` 将退出码分为 `0`（无差异）、`1`（报错）、`2`（非空 Diff）。许多模板据此仅靠 `$? -eq 2` 触发告警。但开源社区 `opentofu/opentofu#3107`（2025 年 8 月 6 日在 OpenTofu v1.10.5 报告，截至 2026 年 12 月仍为 `open`）记录了 `-refresh-only -detailed-exitcode` 在部分场景下面对带外漂移仍静默返回 `0` 的问题[[20]](https://github.com/opentofu/opentofu/issues/3107)（维护者已于 2026 年 2 月 17 日接受该改进需求，但复核源码发现 `Plan.CanApply` 已尝试比对刷新前后状态，疑因特定路径返回空计划等边界条件未触发退出码 `2`，且 `#3595` 退出码层重构仅标为潜在代码冲突提示而非硬阻塞，截至 2026 年 12 月仍在排查复现、尚未合入修复）。

工程上更可靠的判据是直接导出并解析稳定的 Plan JSON 格式[[8]](https://developer.hashicorp.com/terraform/internals/json-format)。规范在顶层明确分离了 `resource_drift`（最新远端状态与上次保存状态的带外差异）与 `resource_changes`（为对齐 HCL 而拟议的变更动作）两个数组。

![只读巡检解析 Plan JSON 的漂移字段可避免退出码静默失明](assets/02-config-drift-reconciliation/fig-05.svg)

以下是可直接接入 CI 的只读巡检脚本（以纯只读 IAM 角色运行，退出时用 `trap` 擦除含明文属性的计划文件）：

```bash
#!/usr/bin/env bash
set -Eeuo pipefail

PLAN_BIN="drift.tfplan"
PLAN_JSON="drift.json"
trap 'rm -f "${PLAN_BIN}" "${PLAN_JSON}"' EXIT

set +e
tofu plan -refresh-only -lock=false -input=false -out="${PLAN_BIN}"
RC=$?
set -e

if [[ "${RC}" -eq 1 ]]; then
  echo "ERROR: drift scan failed due to provider/auth/API error" >&2
  exit 1
fi

tofu show -json "${PLAN_BIN}" > "${PLAN_JSON}"

DRIFT_COUNT=$(jq '[.resource_drift // [] | .[] | select(.change.actions != ["no-op"])] | length' "${PLAN_JSON}")
if [[ "${DRIFT_COUNT}" -gt 0 ]]; then
  echo "DRIFT DETECTED: ${DRIFT_COUNT} resources diverged outside IaC"
  jq -r '.resource_drift[] | select(.change.actions != ["no-op"]) | "\(.address)\t\(.type)\t\(.change.actions | join(","))"' "${PLAN_JSON}"
  exit 2
fi

echo "IN_SYNC: 0 drifted resources"
```

巡检角色仅授予云端 `Describe*`/`Get*`/`List*` 与状态桶 `s3:GetObject`，从 IAM 边界物理阻断误写；同时 `drift.tfplan` 与 `drift.json` 不作为 CI Artifact 持久化留存。

### 2.2 多工具漂移引擎能力与盲区对照

不同漂移工具的覆盖面差异显著，选型前需核清各自边界：

| 引擎 / 方案 | 检测原理 | 发现未纳管影子 | 已知盲区与现状 |
|---|---|---|---|
| Terraform / OpenTofu CLI（`-refresh-only` + JSON） | 对比 `tfstate` 与云 API 实时属性 | 否（仅限 State 内） | 需自行错峰调度；OpenTofu 需防 `#3107` 退出码返回 0 盲区 |
| HCP Terraform Health Assessments | 后台约每 24 小时自动执行只读评估[[9]](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health) | 否（仅限显式配置属性） | 不报未使配置失效的状态漂移；要求远程/Agent 模式且上次 Run 成功 |
| AWS CloudFormation Drift Detection | 异步 `DetectStackDrift` 对比模板与线上属性[[21]](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-stack-drift.html) | 否（仅限受支持资源） | 仅检查模板/参数显式设置的属性（忽略默认值）；不自动覆盖嵌套栈；不支持类型报 `NOT_CHECKED` |
| Snyk `driftctl` | 云 SDK 枚举全账户资源并比对 State[[23]](https://github.com/snyk/driftctl) | 是（可算 IaC 覆盖率） | 自 2023 年 6 月进入维护模式，README 声明不承诺审 PR，不宜作新平台主链路 |
| CloudTrail + AWS Config + 自定义对账服务 | 实时监听写事件 + 连续配置历史比对 | 是（捕获带外新建） | 需维护合法 CI 角色白名单与分级工单 SLA 编排 |

AWS CloudFormation Drift Detection 的两条文档约束尤为关键：若某项安全属性依赖云端默认值而未显式写入模板，即便被带外改坏也不会报 `DRIFTED`；对父栈触发 `DetectStackDrift` 不会递归扫描嵌套栈（Nested Stacks），脚本需枚举全部子栈逐一发起检测。行业规模化落地可参考 Cloudflare Customer Zero 团队 2025 年 12 月的实践：治理数百个内部生产账户时，他们搭建了自定义持续漂移检测服务，不断经 Cloudflare API 比对 Terraform 声明状态与线上实际配置，一旦检出带外变动便自动向归属团队创建带分级 SLA 的内部工单[[26]](https://blog.cloudflare.com/shift-left-enterprise-scale/)。

### 2.3 云 API 配额预算算术：从 500 资源到 200,000 资源的限流拐点与事件驱动降耗

第 1 章证明高频检测能大幅压低碰撞风险，但资源规模放大后，高频全量轮询会直接击穿云厂商账户级 API 令牌桶，把正常发布与弹性扩容拖入 `RequestLimitExceeded`。

沿用 [PLT-01](./01-iac-state-blast-radius.md) 与 AWS EC2 官方限流文档一致的令牌桶算例基线[[22]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)（源码见 `calc/02.py` 的 `api_quota_budget` 函数）：单资源刷新平均发出 $`k = 4`$ 次读调用；单账户单区域稳态读补充速率 $`R = 20\text{ req/s}`$（如 `DescribeHosts` 桶容量 $`B = 100\text{ tokens}`$、补充速率 20 tokens/s[[22]](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)），对应理论日上限 $`C_{\text{ceiling}} = 20 \times 86{,}400 = 1{,}728{,}000\text{ 次/天}`$（172.8 万次/天）。若全部状态域在同一整点 5 分钟（300 s）内并发触发，整点惊群需求为 $`r_{\text{herd}} = kN / 300`$，在退避开销系数 $`\alpha = 0.40`$ 下单次并发扫描被拉长至 $`T_{\text{wall}}`$。对照方案「CloudTrail 事件驱动增量（每小时仅重扫 2% 变动资源）+ 每日 1 次错峰全量兜底」的日消耗为 $`C_{\text{hybrid}} = 1.48\,kN`$。

运行 `python3 calc/02.py` 得出 5 档规模的预算表：

| 平台规模（250 资源/State） | 总资源数 $`N`$ | 单次全量调用 | 每日 1 次全量（占日上限） | 每 4 小时全量（6 次/天） | 每小时全量（24 次/天，占日上限） | 事件增量+日兜底（较小时全量降幅） | 整点 5 min 惊群峰值（倍 $`R`$） | 单区整点限流耗时 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 小型（2 State） | 500 | 2,000 | 2,000（0.12%） | 12,000 | 48,000（2.78%） | 2,960（-93.8%） | 6.7 req/s（0.3x） | 2.24 min |
| 中型（12 State） | 3,000 | 12,000 | 12,000（0.69%） | 72,000 | 288,000（16.67%） | 17,760（-93.8%） | 40.0 req/s（2.0x） | 13.90 min |
| 大型（60 State） | 15,000 | 60,000 | 60,000（3.47%） | 360,000 | 1,440,000（83.33%） | 88,800（-93.8%） | 200.0 req/s（10.0x） | 69.90 min |
| 超大型（200 State） | 50,000 | 200,000 | 200,000（11.57%） | 1,200,000 | 4,800,000（277.78%） | 296,000（-93.8%） | 666.7 req/s（33.3x） | 233.24 min |
| 舰队级（800 State） | 200,000 | 800,000 | 800,000（46.30%） | 4,800,000 | 19,200,000（1,111.11%） | 1,184,000（-93.8%） | 2,666.7 req/s（133.3x） | 933.24 min |

![事件驱动增量巡检把大型集群日 API 消耗压降 93.8%](assets/02-config-drift-reconciliation/fig-04.svg)

表格标出两条清晰的规模拐点：

1. **中型（3,000 资源）即触发整点惊群限流**：虽然日检仅占日上限 0.69%，每小时全量占 16.67%，但 12 个 State 若共用 `0 * * * *` 整点 Cron，5 分钟内瞬时峰值达 40.0 req/s（2.0 倍桶速），实际执行被限流拉长至 13.90 min 并挤压同区发布。所有定时巡检需配置确定性哈希抖动（Jitter）与单区并发信号量（≤3 State）。
2. **大型（15,000 资源）起，每小时全量轮询不可持续**：每小时全量日耗 144.0 万次（1,440,000 次），吞掉单区 172.8 万次日上限的 83.33%（即便退回到每 4 小时全量，36.0 万次/天也占掉单区日上限的 20.83%）；整点并发 200.0 req/s（10.0 倍桶速）会把单次扫描拖成 69.90 min，超过 60 分钟周期本身并形成无限追尾。超大型（277.78%）与舰队级（1,111.11%）则物理不可行，这也印证了多账户多区域隔离的配额价值（详见 [PLT-15](./15-cloud-quotas-capacity-exhaustion.md)）。

切换到「CloudTrail 事件驱动增量 + 每日低峰 1 次错峰全量兜底」后，15,000 资源平台的日消耗从 144.0 万次降至 8.88 万次（88,800 次，较小时全量压缩 93.8%，仅比 6.0 万次/天的纯日检多出 2.88 万次），同时把告警延迟压进分钟级。

### 2.4 事件驱动增量检测的四个轻量构件

构建事件驱动增量巡检无需重型自研系统，四块组件即可跑通：

1. **EventBridge 写事件过滤**：订阅 CloudTrail Management Events，排除只读动作，仅放行 `userIdentity.arn` 不在受信任 CI 执行角色白名单中的写操作，5 秒内捕获人工 ClickOps 或未知脚本改动。
2. **标准状态标签反查**：借助 Provider `default_tags` 为所有受管资源注入 `iac_state_key` 标签，事件处理器按资源 ARN/Tag 精准定位单个受影响 State，避免误扫无关目录。
3. **180 秒防抖合批**：值班急救常在 3–5 分钟内连续调整多条安全组或 WAF 规则；按 `iac_state_key` 做 180 秒聚合窗口，窗口闭合后仅触发 1 次定向只读 `plan -refresh-only`。
4. **低峰错峰兜底日检**：针对不产生用户写事件的后台属性变更（如托管证书自动续期、云端小版本升级）与未贴标影子资源，保留每日凌晨 03:00–05:00 错峰全量只读扫描兜底。

---

## 第 3 章 · 自动纠偏的危险边界：四级资产决策矩阵、期望损失算术与所有权切分

发现漂移只是前半程，真正决定平台韧性的是检出后的处置策略。刚搭完 Drift 巡检的团队常萌生「顺手开启自动纠偏（Auto-remediation）」的念头——只要看到差异就自动跑 `terraform apply -auto-approve` 把云端强行改回 Git。在网络与核心有状态层上，这等于把「两周后才爆发的盲目回写」加速成了「几分钟内必爆的自动回写」。

### 3.1 自动纠偏为何会演变为「人机控制拉锯战」

凌晨 02:10，遭遇突发攻击或合作方出口切换，值班 SRE 通过 Break-Glass 临时调整了 WAF 速率阈值或安全组白名单，02:14 业务恢复。若该状态域开启了每 15 分钟一次的自动纠偏，02:15 巡检 Runner 发现线上与 Git 不符便自动回滚急救规则；02:18 告警复响，SRE 重新手改；02:30 自动化再次抹除——人与控制器陷入振荡拉锯（单控制器冲突与速率护栏见 [CTL-12](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/)）。

根源在于语义缺失：IaC 引擎只能判别「云端与 Git 不一致」，无法分辨「是云端错了（误操作/越权），还是 Git 过时了（合法急救/外部控制器动态调优）」。HCP Terraform 官方文档同样明确坚持只读上报原则——展示漂移与建议差异，但不替用户自动执行回写，始终把撤销漂移还是更新代码的决定权交给人[[9]](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health)。

### 3.2 期望损失决策模型：自动纠偏的数学临界点 $`q^*`$

对任意一类资源的单次漂移告警，建立一阶期望损失模型（脚本 `calc/02.py` 的 `auto_remediation_boundary` 函数，金额为用于标定数量级关系的示意 USD 参数）：

- $`q`$：该类资源漂移中属于合法急救或外部控制器正当变更的概率；$`1 - q`$ 为误操作、越权或合规退化的概率；
- $`L_{\text{outage}}`$：自动纠偏误覆写一条合法急救规则导致故障复发的期望中断损失；
- $`L_{\text{exposure}}`$：只读告警待人工审阅期间（如 2–8 小时），异常漂移持续暴露的期望安全/合规损失；
- $`L_{\text{ops}}`$：人工核查 CloudTrail 与提 PR 对账的运维成本。

两种动作的期望损失分别为：

$$E_{\text{auto}} = q \cdot L_{\text{outage}}, \qquad E_{\text{alert}} = (1 - q) \cdot L_{\text{exposure}} + L_{\text{ops}}$$

令 $`E_{\text{auto}} = E_{\text{alert}}`$，解得允许开启自动纠偏的临界急救占比 $`q^*`$：

$$q^* = \frac{L_{\text{exposure}} + L_{\text{ops}}}{L_{\text{outage}} + L_{\text{exposure}}}$$

仅当 $`q < q^*`$ 时自动纠偏才具净收益。运行 `python3 calc/02.py` 验算四类生产资产：

| 资源分层 | 典型资源示例 | 合法急救占比 $`q`$ | 误回写损失 $`L_{\text{outage}}`$（示意） | 暴露损失 $`L_{\text{exposure}}`$（示意） | 审阅成本 $`L_{\text{ops}}`$（示意） | 临界值 $`q^*`$ | 自动纠偏损失 $`E_{\text{auto}}`$ | 只读告警损失 $`E_{\text{alert}}`$ | 治理策略 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Tier A 合规基线 | S3 禁公网、CloudTrail 开关、强制标签 | 2.0% | 500.0 USD | 2,000.0 USD | 60.0 USD | 82.40% | 10.0 USD | 2,020.0 USD | 受限自动纠偏 |
| Tier B 动态弹性 | ASG `desired_capacity`、HPA 副本、RDS 扩盘 | 90.0% | 8,000.0 USD | 100.0 USD | 40.0 USD | 1.73% | 7,200.0 USD | 50.0 USD | `ignore_changes` 移交 |
| Tier C 网络入口 | 安全组规则、AWS WAF、ALB 权重、Route 53 | 45.0% | 50,000.0 USD | 3,000.0 USD | 120.0 USD | 5.89% | 22,500.0 USD | 1,770.0 USD | 只读告警 + 人工审批 |
| Tier D 有状态/身份 | RDS 规格参数、IAM 策略、KMS、VPC 路由 | 30.0% | 120,000.0 USD | 5,000.0 USD | 200.0 USD | 4.16% | 36,000.0 USD | 3,700.0 USD | 只读告警 + 双人审批 |

![按合法急救占比与误覆盖代价划定自动纠偏四象限边界](assets/02-config-drift-reconciliation/fig-06.svg)

![只有合法急救占比低于临界值时自动纠偏才具净收益](assets/02-config-drift-reconciliation/fig-07.svg)

算例划出了清晰红线：Tier A 安全不变量（如关闭 S3 Public Access Block 或停掉审计日志）几乎不存在合法急救理由（$`q = 2.0\% \ll q^* = 82.40\%`$），自动纠偏期望损失仅 10.0 USD，远低于等待人工处理的 2,020.0 USD（落地时也宜走独立窄权限的合规模块或 AWS Config 规则，而非整库盲跑 `apply`）。反观 Tier C 与 Tier D，因误覆盖代价高达 50,000.0–120,000.0 USD，临界值被压到 5.89% 与 4.16%，现实中这两类恰是高频急救区（$`q = 30.0\%\text{–}45.0\%`$），开启自动回写会让单次期望损失高达 22,500.0 USD 与 36,000.0 USD，比只读告警高出十倍以上，因而一律禁用自动回写。

### 3.3 动态属性所有权切分：`lifecycle { ignore_changes }` 的精准用法与红线

Tier B（ASG 期望实例数、HPA 副本数、RDS 自动扩容后的 `allocated_storage`、应用发布流水线刷新的镜像 Tag）暴露的是另一类伪漂移：同一属性同时被两个声明式控制器争抢所有权。若不切分所有权，不仅每天刷屏制造告警疲劳，常规 `apply` 还会把高峰期已扩容的 32 个副本瞬间缩回初始值 10，直接打断业务。

Terraform 与 OpenTofu 通过 `lifecycle { ignore_changes }` 明确声明「创建时设初值、运行期交权」[[7]](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)：

```hcl
resource "aws_autoscaling_group" "api_fleet" {
  name                = "prod-api-fleet"
  min_size            = 6
  max_size            = 60
  desired_capacity    = 10
  vpc_zone_identifier = var.private_subnet_ids

  launch_template {
    id      = aws_launch_template.api.id
    version = "$Latest"
  }

  lifecycle {
    # 仅交出由外部弹性策略维护的动态字段，保留对上下限与子网的强管控
    ignore_changes = [
      desired_capacity,
      tag,
    ]
  }
}
```

工程落地守住三条纪律[[7]](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)：其一，避免写 `ignore_changes = all`，文档明确说明 `all` 会在首次创建后屏蔽该资源的全部属性比对，对安全组、RDS 或 IAM 写 `all` 等同拔掉漂移监控电源；其二，只精确列出外部控制器合法接管的子字段（如 RDS 仅忽略 `allocated_storage`，仍强管控 `max_allocated_storage` 与 `deletion_protection`）；其三，按季度审计仓库中所有 `ignore_changes`，及时清理已下线控制器的陈旧豁免。

### 3.4 变更前 `resource_drift` 门禁与急救回填 SLA 闭环

把巡检真正变成防复发防线，还需在 CI 合并前与值班流程里补上两环：

- **Pre-Apply 漂移交集门禁**：每次常规业务 PR 生成 `tfplan.json` 后，计算 `resource_drift` 非 `no-op` 地址集合 $`D`$ 与 `resource_changes` 非 `no-op` 地址集合 $`C`$ 的交集。只要 $`D \cap C \neq \emptyset`$，说明本次业务发布将顺手覆盖一条尚未回填的带外漂移，CI 直接阻断自动放行，要求发版人先核对 CloudTrail 操作者记录并完成对账。这正是第 1 章算例中 85% 碰撞拦截率的落地形态。
- **Break-Glass 绑定回填 SLA**：参考 Cloudflare 检出漂移即自动向归属团队创建带分级 SLA 工单的实践[[26]](https://blog.cloudflare.com/shift-left-enterprise-scale/)，可在申请生产控制台 Break-Glass 临时写权限时同步生成回填工单（建议常规 24 小时 SLA，高危网络/WAF 8 小时 SLA）；事件驱动巡检捕到带外变动后，把 `resource_drift` 明细自动贴进工单并生成草稿 PR（提供「固化进 HCL」或「确认撤销」二选一），由值班者审阅合入后方能结单，从流程上封堵「明天再补 PR」的遗忘漏洞。

---

## 第 4 章 · 声明式纳管与状态重构治理：`import`、`moved`、`removed` 块的零重建实战

存量平台落地 IaC 对账最常见的阻碍，是线上早已堆积了大量早年在控制台手工点出来的网络、存储与急救资源。旧时代只能靠本地敲命令式 `terraform import`、`state mv` 与 `state rm`——绕过评审直接改写远端状态，一旦漏抄不可变属性就会在下一次 `apply` 触发 `ForceNew` 原地重建。

2021–2024 年间，Terraform 与 OpenTofu 先后补齐 `moved`（v1.1）、`import`（v1.5）与 `removed`（v1.7）三块声明式重构原语[[11]](https://github.com/hashicorp/terraform/releases/tag/v1.1.0)[[12]](https://github.com/hashicorp/terraform/releases/tag/v1.5.0)[[13]](https://github.com/hashicorp/terraform/releases/tag/v1.7.0)[[19]](https://github.com/opentofu/opentofu/releases/tag/v1.7.0)，把高危本地 State 手术改造成了可 Plan 预览、可 PR 双审的标准代码变更。

### 4.1 声明式 `import` 块与 `-generate-config-out`：存量资源的批量安全收编

Terraform v1.5.0（2023 年 6 月 12 日）推出配置驱动的 `import` 块与实验性配置生成参数 `-generate-config-out`[[1]](https://developer.hashicorp.com/terraform/language/import)[[2]](https://developer.hashicorp.com/terraform/language/import/generating-configuration)[[12]](https://github.com/hashicorp/terraform/releases/tag/v1.5.0)；v1.7.0（2024 年 1 月 17 日）加入 `for_each` 循环导入[[13]](https://github.com/hashicorp/terraform/releases/tag/v1.7.0)；OpenTofu v1.7.0（2024 年 4 月 30 日）同样落地 `for_each` 循环导入，并进一步支持在 `import.to` 地址索引键中使用动态表达式[[17]](https://opentofu.org/docs/language/import/)[[19]](https://github.com/opentofu/opentofu/releases/tag/v1.7.0)。

```hcl
# 方式 A：单资源导入并配合 terraform plan -generate-config-out=generated_import.tf 生成初稿
import {
  to = aws_security_group.emergency_partner_ingress
  id = "sg-0a1b2c3d4e5f67890"
}

# 方式 B：Terraform 1.7+ / OpenTofu 1.7+ 使用 for_each 批量纳管同类存量资源
locals {
  legacy_sgs = {
    partner_a = "sg-01111111111111111"
    partner_b = "sg-02222222222222222"
    partner_c = "sg-03333333333333333"
  }
}

import {
  for_each = local.legacy_sgs
  to       = aws_security_group.legacy[each.key]
  id       = each.value
}
```

使用 `import` 块与配置生成需要提前绕开四条官方与源码级边界：

- **实验性输出与防覆盖**：`-generate-config-out=PATH` 仍为 Experimental，要求目标文件事先不存在以免覆盖已有源码[[2]](https://developer.hashicorp.com/terraform/language/import/generating-configuration)[[5]](https://developer.hashicorp.com/terraform/cli/commands/plan)。
- **不支持 `for_each`/`count` 自动生成**：配置生成当前无法作用于带 `for_each` 的 `import` 块，也无法生成使用 `count` 或 `for_each` 的目标资源块（Terraform 校验器 `node_resource_validate.go` 直接报错拦截，OpenTofu 导入文档亦明示此限）[[2]](https://developer.hashicorp.com/terraform/language/import/generating-configuration)[[17]](https://opentofu.org/docs/language/import/)。
- **清理冗余与互斥属性**：自动生成的初稿常混入只读默认值、空值或互斥字段（如安全组行内 `ingress` 与独立规则资源冲突），合入前需人工精简并反复验证 `plan` 达到零修改、零销毁（`0 to add, 0 to change, 0 to destroy`）。
- **拦截空字符串 ID（`#33505`）**：Terraform v1.5–v1.7.2 曾存在 `id = ""` 引发规划期异常（配合 `-generate-config-out` 时触发 Panic）的真实缺陷（`hashicorp/terraform#33505`），后经 PR `#34625`（2024 年 2 月 7 日合入并回迁 v1.7 分支）随 v1.7.3 修复[[14]](https://github.com/hashicorp/terraform/issues/33505)[[15]](https://github.com/hashicorp/terraform/pull/34625)。批量生成导入块前应对所有外部 ID 做非空校验。

导入完成后，`import` 块在后续运行中变为幂等空操作，可在一个发布周期后安全删除[[1]](https://developer.hashicorp.com/terraform/language/import)[[17]](https://opentofu.org/docs/language/import/)。

### 4.2 `moved` 块：同一状态域内的无损重构与 `count` 转 `for_each`

模块重命名、目录拆分或将整数下标 `count` 改造为键控 `for_each`（根治 [PLT-01](./01-iac-state-blast-radius.md) 的下标漂移问题）时，Terraform v1.1.0 引入的 `moved` 块可在同一状态文件内完成零重建地址重映射[[3]](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)[[11]](https://github.com/hashicorp/terraform/releases/tag/v1.1.0)：

```hcl
moved {
  from = aws_subnet.core[0]
  to   = aws_subnet.core["us-east-1a"]
}

moved {
  from = aws_subnet.core[1]
  to   = aws_subnet.core["us-east-1b"]
}
```

两条使用边界需牢记[[3]](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)：`moved` 仅在单一状态文件内生效，既无法跨状态搬迁，也不能把 `resource` 转为 `data`；对于跨团队复用的共享模块，官方文档建议长期保留历史 `moved` 链（引擎支持 `A -> B -> C` 链式追溯），避免过早删除导致尚未升级的下游消费者在跨版本升级时误触重建。

### 4.3 `removed` 块与跨状态零停机迁移：先新态纳管、再旧态遗忘

跨状态拆库或把资源管理权移交至外部控制器（如 Crossplane，见 [PLT-03](./03-kubernetes-operators-crossplane.md)）时，Terraform v1.7.0 与 OpenTofu v1.7.0 同步引入的 `removed` 块可替代命令式 `state rm`[[4]](https://developer.hashicorp.com/terraform/language/state/remove)[[13]](https://github.com/hashicorp/terraform/releases/tag/v1.7.0)[[19]](https://github.com/opentofu/opentofu/releases/tag/v1.7.0)：

```hcl
removed {
  from = aws_db_instance.orders

  lifecycle {
    destroy = false # 仅从旧 State 移出管理记录，保留真实云端数据库
  }
}
```

跨状态搬迁严格遵循「先新态纳管、再旧态遗忘」顺序：先在新状态域配置 `import` 块并验收 `1 to import, 0 to add, 0 to change, 0 to destroy` 执行 `apply`；确认接管稳妥后，再在旧状态域移除原资源块并提交 `removed { lifecycle { destroy = false } }`，核实 Plan 明确提示不销毁远端对象后执行；最后对双边各跑一次 `plan -refresh-only` 确认零漂移。

实战中需留意两条限制：第一，`removed.from` 不允许写单实例键（如 `aws_s3_bucket.data["legacy"]` 或 `[0]`），`hashicorp/terraform#34439`（2023 年 12 月提出，2026 年 7 月 17 日关闭）记录了这一长期痛点[[16]](https://github.com/hashicorp/terraform/issues/34439)；如需在未升级至资源级 `lifecycle { destroy = false }` 的环境里仅移出 `for_each` 中单个实例，声明式绕法是先用 `moved` 将该单实例迁至临时独立地址，再对该地址写 `removed`（或经受审窗口执行 `state rm`）。第二，`removed` 运行于标准 `plan` 刷新周期，若远端 API 已不可达或账户已注销导致刷新报错，仍需降级用 `state rm` 清理僵尸记录。

### 4.4 纳管工时与批量护栏算术：120 个存量 ClickOps 资源的收编对比

针对 120 个存量 ClickOps 资源的纳管项目，`calc/02.py` 的 `legacy_import_effort` 函数给出两种路径的示意工程算例对比：

- **命令式 CLI 路径（`terraform import` + 手工反抄 HCL）**：单资源均值 18.0 min（基础 36.00 h），手工誊抄漏写属性导致 8.0% 返工率（每处 30 min，计 4.80 h），总投入 40.80 h，且无 Plan 评审护栏。
- **声明式块级路径（`import` 块 + `-generate-config-out` + 分批 PR）**：按每批 20 个拆为 6 批推进，单资源精简审核降至 3.5 min（基础 7.00 h），返工率压至 1.0%（每处 20 min，计 0.40 h），总投入仅 7.40 h——提速 5.51 倍，节省 33.40 h（压缩 81.86%）。

![声明式 Import 块把 120 个存量资源的纳管工时压缩 81.86%](assets/02-config-drift-reconciliation/fig-08.svg)

分批纳管的底线硬验收门禁，是在 `apply` 前对 Plan JSON 运行机械断言：`resource_changes` 中任何包含 `"delete"`（含 `ForceNew` `["delete", "create"]`）的条目计数严格为 `0`。

---

## 第 5 章 · 典型故障与公开事故：带外手改、过期计划与引擎检测盲区

以下对照两起一手公开事故、一组开源引擎缺陷审计与一组机制示意推演，观察前四章机理如何在真实生产中引爆。已在 [PLT-01](./01-iac-state-blast-radius.md) 详述的 DataTalks.Club 本地状态覆盖误删与 Google Cloud GCVE 空白参数自动清理事故，此处不再重复展开。

### 5.1 【公开事故】CircleCI AWS WAF 带外手改与 Terraform Drift Detection 排障复盘（2025 年 4 月）

2025 年 5 月 2 日，CircleCI 在官方社区发布一手事故复盘《Post Incident Report: April 4, 2025 - CircleCI UI Loading & build triggering issues》，披露了 2025 年 4 月 4 日 00:16–01:49 UTC（历时 1 小时 33 分钟）全站 UI 无法加载、无法触发构建的中断始末[[24]](https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208)。

CircleCI 几乎所有基础设施（含前端 AWS WAF）均由 Terraform 托管，但一项 IAM 权限边界配置错误使某个角色保留了绕过 IaC 直接改动 WAF 的权限。00:16 UTC，一名操作员在进行常规安全监控排查时，误以为在执行只读动作，无意间手动修改了 WAF 配置，写入的规则直接阻断了发往 `api.circleci.com` 与 `circleci.com` 两处 CloudFront 分配的正常流量。

事故时间线生动展现了「IaC 完美假设」造成的排障盲区与漂移巡检的决定性作用：

- **00:26–00:52 UTC**：监控报多服务退化与 GitHub Webhook 下跌；因恰逢另一场独立事故收尾，团队耗费二十余分钟排除余波干扰，00:52 UTC 正式立项新事故。
- **00:52–01:35 UTC**：01:15 UTC 定位到前后端大面积连通失败与 CORS 报错，但团队排查近期部署与基础设施记录毫无头绪。复盘坦承：响应人员默认「所有 WAF 改动都经由 Terraform 且近期无记录」，因而没有优先怀疑 WAF。
- **01:35 UTC**：在错误规则生效 79 分钟（复盘称「nearly 80 minutes」）后，自动化 Terraform Drift Detection 周期运行，精确报出定义配置与线上生效 WAF 设置的差异，一举锁定根因。
- **01:41–01:55 UTC**：6 分钟内（01:41 UTC）团队从两处 CloudFront 移除问题规则；01:49 UTC 错误率全面回落，01:55 UTC 确认全面恢复，02:59 UTC 关闭事故[[24]](https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208)。

![CircleCI 事故中漂移巡检在 79 分钟后定位带外 WAF 变更](assets/02-config-drift-reconciliation/fig-09.svg)

事后 CircleCI 收紧了 IAM 策略、推进组织级 AWS SCP 硬边界以阻断带外写入口，并着手提升 Terraform Drift Detection 告警时效与 WAF 流量专项监控。这起事故以真实秒表印证了第 1 章模型：当团队被「Git 无记录」的先入为主蒙蔽时，漂移巡检周期 $`T_c`$ 直接决定了带外变更事故的 MTTR 上限；若叠加 CloudTrail 事件驱动增量检测，这 79 分钟定位窗口本可压进 5 分钟内。

### 5.2 【公开事故】GitLab.com 过期 Terraform 计划叠加三周环境漂移致全站中断（2023 年 7 月）

2023 年 7 月 7 日，GitLab.com 遭遇全站 S1 中断（公开事故单 `#15997` 与官方事故评审 `#15999`），以真实代价展示了「累积环境漂移 × 过时配置计划回写」的破坏力[[25]](https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999)。

据 GitLab Infrastructure 团队公开的事故评审 `#15999`：

- **根因**：2023 年 7 月 7 日 16:10 UTC，一条 3 周前为生产数据库升级准备的过时 Terraform 流水线（`config-mgmt` pipeline `2020162`）被重启执行。评审明确指出，在这 3 周间隔内生产环境持续积累了环境漂移（environmental drifts），使这份旧配置计划与线上真实环境严重失步；执行过时计划后，引擎判定多项现役生产服务不在旧蓝图预期内，开始批量移除并替换生产资源。
- **爆发与处置**：16:15 UTC（开跑仅 5 分钟）值班工程师（EOC）收到黑盒探测告警；16:18 UTC 声明 S2，16:20 UTC 因大面积 5xx 升为 S1。直到 18:25 UTC，一名 DBRE 注意到运行中的 Terraform apply 作业——18:28 UTC 初看关联 Merge Request 看似无害，但 18:30 UTC 检查流水线实际 Plan 才赫然发现其中列出了 617 个待销毁的生产资源。18:31 UTC 紧急中止作业，18:34 UTC 跑本地 Plan 盘点丢失资产。
- **影响与自依赖阻力**：GitLab.com Web 与 API 自 16:25 UTC 至 18:42 UTC 返回 503（2 小时 17 分钟不可用），关联事故单 `#15997` 另记录 Sidekiq 降级至 19:00 UTC，Container Registry 对无本地 DNS 缓存用户不可用至 19:36 UTC（`16:15–19:36 UTC` 实际历时 201 分钟，原事故单 `#15997` 摘要笔误记为 231 分钟）；15:55–16:17 UTC 少量 git push 需由客户本地重推。由于 Rails Console 与 Teleport 等排障工具本身也依赖恢复干净的 Terraform 状态，团队被迫拆成两个会议室并行抢修——一路绕过 Terraform 恢复业务，一路修复状态与云资源[[25]](https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999)（控制面自依赖详见 [PLT-05](./05-cicd-pipeline-resilience.md) 与 [PLT-08](./08-break-glass-emergency-delivery.md)）。

GitLab `#15999` 留下两条硬教训：Plan 与流水线的时效性需要强门禁锁死，禁止重启超过短窗口的旧计划且执行前强校验当前 Git HEAD 与最新 State Serial；同时，表面无害的 MR 绝不等同无害的 Apply，在累积数周漂移后唯有第 3.4 节的 `resource_drift` 交集拦截与 [PLT-01](./01-iac-state-blast-radius.md) 的 OPA 爆炸半径门禁才能拦住 617 个 `delete` 动作。

### 5.3 【公开事件·审计报告】OpenTofu `#3107` 退出码盲区与 Terraform `import`/`removed` 真实边界（2023–2026）

以下三条经 GitHub API 核实的开源一手记录说明，引擎自身语义边界同样需要脚本层主动兜底：

- **OpenTofu `#3107`（2025 年 8 月提出，截至 2026 年 12 月仍为 `open`）**：用户在 OpenTofu v1.10.5 报告运行 `tofu plan -refresh-only -detailed-exitcode` 检测带外漂移时静默返回 `0` 而非 `2`[[20]](https://github.com/opentofu/opentofu/issues/3107)。维护者 `@apparentlymart` 于 2026 年 2 月 17 日正式接受该需求，进一步复核源码后指出 `Plan.CanApply` 已尝试在刷新前后状态存在差异时返回 `2`，问题可能出在特定场景返回 `nil` 计划或特定 Provider 行为（贡献者在主干常规路径测得可返回 `2`，维护者另标注与 `#3595` 退出码层重构存在潜在合并冲突而非硬阻塞），目前仍待复现闭环。生产巡检需统一解析 Plan JSON 的 `resource_drift` 数组。
- **Terraform `#33505` 与 PR `#34625`（2024 年 2 月 7 日合入，随 v1.7.3 修复）**：当声明式 `import` 块传入空字符串 `id = ""` 时，v1.5–v1.7.2 规划期未给出友好报错而触发未定义行为（配合 `-generate-config-out` 时发生 Panic）；PR `#34625` 在求值阶段补齐空 ID 校验，经回迁 PR `#34631` 随 v1.7.3 修复[[14]](https://github.com/hashicorp/terraform/issues/33505)[[15]](https://github.com/hashicorp/terraform/pull/34625)。
- **Terraform `#34439`（2023 年 12 月提出，2026 年 7 月 17 日关闭）**：`removed` 块不允许在 `from` 中填写 `for_each`/`count` 实例键，需用「`moved` 至独立地址 + `removed`」或升级后使用资源级 `lifecycle { destroy = false }` 规避[[16]](https://github.com/hashicorp/terraform/issues/34439)。

### 5.4 【示意】安全组急救规则未回填触发盲目回写复发推演

以下为按机制构造的示意场景，数字为算例。

设某电商平台在 `us-east-1` 运行 12 个切分后的状态域（共 3,000 资源），其中 `l0-edge-security` 托管全站入口安全组与 WAF，例行发布速率 $`\lambda_{\text{rel}} = 0.50\text{ 次/天}`$，团队仅配置每周五 02:00 的全量周检（$`T_c = 168\text{ h}`$），未设变更前 `resource_drift` 拦截门禁。

周二凌晨 01:40，支付清算网关割接至备用网段 `203.0.113.0/24`，回调被入口安全组拒绝，支付成功率跌破 65%。值班 SRE 在控制台手工放行 `203.0.113.0/24:443`，01:46 业务恢复 99.98%，次日因忙于压测忘记回填 HCL。按第 1.3 节公式，周检下该条急救规则在周五巡检前被例行发布撞上的概率为 72.29%。果然，周四 15:00（距急救仅 61 小时），合规工程师在同一状态域提交仅新增 1 条内部监控端口的小 PR；CI 刷新出的 180 行输出中夹杂了 `- ingress 203.0.113.0/24:443`，评审扫过便合入。15:08 `apply` 落盘，支付回调再度中断，值班组排查新端口 35 分钟后才倒查出两天前的控制台手改记录。

若部署本篇防线，链路在三个节点被截断：周二 01:40 手改触发 CloudTrail 规则，180 秒聚合后 01:43 定向跑只读 `plan -refresh-only` 并自动为值班 SRE 建出回填工单与草稿 PR（较周检 84.0 h 平均潜伏期压缩上千倍）；即便 PR 尚未合入，周四 15:00 Pre-Apply 门禁检出 `resource_drift` 与 `resource_changes` 在入口安全组存在非空交集，直接阻断合并并关联操作者 ARN；且安全组归属 Tier C（$`q = 45.0\% > q^* = 5.89\%`$），系统只告警、不自动纠偏，保障急救规则在人工裁决前不被抹除。

---

## 第 6 章 · Runbook：漂移巡检搭建、带外急救回填与存量声明式纳管

值班处置带外漂移或季度审计按以下 12 项逐条执行，本篇定量算例统一运行 `python3 calc/02.py` 复算。

- [ ] **复算核心状态域碰撞概率并校准巡检周期**：统计近 90 天带外漂移速率 $`\lambda_d`$ 与例行发布速率 $`\lambda_{\text{rel}}`$，运行 `python3 calc/02.py` 核对 $`P_{\text{collide}}`$。阈值：核心状态域仍用周检（168 h）或 $`P_{\text{collide}} > 25\%`$ 时，立即切换为日检（24 h）兜底 + CloudTrail 事件驱动增量触发。
- [ ] **核验只读巡检脚本已放弃脆弱退出码 `2` 依赖**：审计所有 Drift CI 作业，确认不再单靠 `$? -eq 2` 告警，改为 `show -json` 解析 `.resource_drift` 非 `no-op` 数组长度（绕过 `opentofu/opentofu#3107` 静默返回 `0` 盲区），并通过 `trap` 退出擦除本地计划文件。
- [ ] **审计巡检执行角色最小权限与无锁运行参数**：执行 `aws iam list-attached-role-policies --role-name <DRIFT_SCANNER_ROLE>`。阈值：巡检角色含任何云写权限或状态桶 `s3:PutObject` 权限即定为 P1 缺陷立即收口；命令统一携带 `-refresh-only -lock=false` 并对近 10 分钟活跃 `apply` 域静默去重。
- [ ] **核对云 API 巡检配额占比与消除整点惊群**：运行 `python3 calc/02.py` 估算日调用量与峰值速率。阈值：单区巡检日消耗超过稳态读配额上限 15%（20 req/s 基准下超 26 万次/天）或存在多 State 同整点触发的，立即加确定性哈希抖动、单区并发信号量 ≤3，并在 ≥15,000 资源规模强制切入事件驱动增量模式。
- [ ] **检查 CloudTrail 事件过滤白名单与 `iac_state_key` 标签覆盖率**：执行 `aws resourcegroupstaggingapi get-resources --tag-filters Key=iac_state_key` 抽检。阈值：标签覆盖率低于 98% 或 EventBridge 未排除合法 CI 角色 ARN 引发误报风暴的，当周经 Provider `default_tags` 补齐。
- [ ] **启用常规业务 CI 的 Pre-Apply `resource_drift` 交集拦截门禁**：在业务 PR 生成 `tfplan.json` 后执行断言：
  ```bash
  jq -e '
    ([.resource_drift // [] | .[] | select(.change.actions != ["no-op"]) | .address]) as $d |
    ([.resource_changes // [] | .[] | select(.change.actions != ["no-op"]) | .address]) as $c |
    (($d - ($d - $c)) | length) == 0
  ' tfplan.json
  ```
  阈值：返回非 0（本次发布将覆盖未回填漂移）时硬阻断自动合入，要求先溯源 CloudTrail 并完成对账。
- [ ] **审计自动纠偏白名单并封堵 Tier C/D 自动回写**：盘点全部自动 `apply` 任务与 AWS Config Remediation 规则。阈值：凡作用于 Tier C（安全组、WAF、ALB、Route 53）或 Tier D（RDS、VPC、IAM、KMS）的自动纠偏任务立即禁用，仅保留经 $`q < q^*`$ 校验的 Tier A 合规基线。
- [ ] **季度审计全仓 `lifecycle { ignore_changes }` 豁免清单**：执行 `grep -rn "ignore_changes" live/ modules/`。阈值：发现无评审记录的 `ignore_changes = all` 或忽略安全组/IAM/删除保护字段的，7 天内收窄至精确动态属性（如 `desired_capacity`、`allocated_storage`）。
- [ ] **紧急 ClickOps 后的标准化零破坏回填流程**：止血后 8–24 小时 SLA 内，先跑只读 `terraform plan -refresh-only -out=chk.plan && terraform show -json chk.plan | jq '.resource_drift'` 确认手改明细；保留改动则先改 HCL 至与线上一致、跑常规 `plan` 确认 `0 to add, 0 to change, 0 to destroy` 后再执行 `apply -refresh-only` 对齐 State 并合入 PR；撤销改动则走标准 PR 审阅后执行 `apply`。
- [ ] **建立过期 Plan 与重跑历史流水线的硬性时效门禁**：核查 GitLab CI / GitHub Actions / Atlantis 配置。阈值：超过 60 分钟或提交 SHA 落后主干的 Plan 自动作废；禁止对历史 Pipeline 直接点击「Retry Apply Job」跳过重算 Plan 与 OPA 爆炸半径评分（杜绝 GitLab `#15999` 复现）。
- [ ] **存量 ClickOps 资源的声明式分批纳管验收**：每批 ≤20 个资源，前置校验 `import.id` 非空（防 `#33505`），跑 `plan -generate-config-out=gen_batch.tf` 生成初稿并人工精简；合入前用 `jq '[.resource_changes[] | select(.change.actions | index("delete"))] | length'` 校验严格等于 `0`（零 `ForceNew`、零销毁）方可 `apply`。
- [ ] **跨状态迁移与单实例移交的零停机验收**：先记录新旧两份 S3 状态桶基线 `VersionId`；新状态经 `import` 块零改动接管后，旧状态再提交 `removed { lifecycle { destroy = false } }`（单实例受限于 `#34439` 时先 `moved` 至独立地址再 `removed`）；双边 `plan -refresh-only` 均为 `0` 漂移后关闭迁移工单。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇状态切分与误删防线：[PLT-01｜声明式底座｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md)
- 从周期巡检演进到连续控制循环的代价：[PLT-03｜声明式底座｜声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价](./03-kubernetes-operators-crossplane.md)
- GitOps 持续协调与大规模漂移收敛：[PLT-07｜交付与自依赖｜大规模 GitOps 协调运维：ArgoCD/Flux 同步瓶颈、仓库结构与防全局错配](./07-gitops-at-scale.md)
- 受审计应急变更通道与事后状态回填闭环：[PLT-08｜交付与自依赖｜应急变更通道与 Break-Glass 工程：离线回滚、静态配置逃生与事后状态回填](./08-break-glass-emergency-delivery.md)
- 云厂商限流令牌桶与多账户配额体系：[PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md)

兄弟书目交叉对照：

- 变更治理与 IaC 方法论总览：[SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](https://zyaochen.github.io/sre-runbook/09-change-management/) 与 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](https://zyaochen.github.io/sre-runbook/20-everything-as-code/)
- 自动纠偏振荡、控制冲突与协调爆炸半径：[CTL-12｜伸缩与编排｜协调循环与自动化爆炸半径：选主、reconcile 风暴、级联驱逐与速率护栏](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/) 与 [CTL-13｜变更控制｜配置秒级推送与毒丸防护：分阶段推送、配置校验、最后已知良好版本与全局开关](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/)
- 封堵带外控制台写权限的云 IAM 与 SCP 最小权限模型：[SEC-08｜身份与机密｜细粒度授权与策略引擎：RBAC/ABAC/Zanzibar 关系模型、云 IAM 提权路径收敛与 OPA 评估延迟治理](https://zyaochen.github.io/sre-security/08-iam-rbac-policy/)

---

## 参考文献

[1] HashiCorp. Terraform Documentation: Import Resources Overview (2025) [https://developer.hashicorp.com/terraform/language/import](https://developer.hashicorp.com/terraform/language/import)

[2] HashiCorp. Terraform Documentation: Import — Generating Configuration (2025) [https://developer.hashicorp.com/terraform/language/import/generating-configuration](https://developer.hashicorp.com/terraform/language/import/generating-configuration)

[3] HashiCorp. Terraform Documentation: Refactor Modules with moved Blocks (2025) [https://developer.hashicorp.com/terraform/language/modules/develop/refactoring](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)

[4] HashiCorp. Terraform Documentation: Remove a Resource from Terraform State (removed Blocks) (2025) [https://developer.hashicorp.com/terraform/language/state/remove](https://developer.hashicorp.com/terraform/language/state/remove)

[5] HashiCorp. Terraform CLI Documentation: terraform plan Command Reference (2025) [https://developer.hashicorp.com/terraform/cli/commands/plan](https://developer.hashicorp.com/terraform/cli/commands/plan)

[6] HashiCorp. Terraform CLI Documentation: terraform refresh Command Reference (2025) [https://developer.hashicorp.com/terraform/cli/commands/refresh](https://developer.hashicorp.com/terraform/cli/commands/refresh)

[7] HashiCorp. Terraform Documentation: The lifecycle Meta-Argument (2025) [https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)

[8] HashiCorp. Terraform Internals Documentation: JSON Output Format (2025) [https://developer.hashicorp.com/terraform/internals/json-format](https://developer.hashicorp.com/terraform/internals/json-format)

[9] HashiCorp. HCP Terraform Documentation: Health Assessments and Drift Detection (2025) [https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health)

[10] HashiCorp. Terraform CLI Release v0.15.4 — Refresh-Only Planning Mode (2021) [https://github.com/hashicorp/terraform/releases/tag/v0.15.4](https://github.com/hashicorp/terraform/releases/tag/v0.15.4)

[11] HashiCorp. Terraform CLI Release v1.1.0 — Declarative moved Blocks (2021) [https://github.com/hashicorp/terraform/releases/tag/v1.1.0](https://github.com/hashicorp/terraform/releases/tag/v1.1.0)

[12] HashiCorp. Terraform CLI Release v1.5.0 — Config-Driven Import and Configuration Generation (2023) [https://github.com/hashicorp/terraform/releases/tag/v1.5.0](https://github.com/hashicorp/terraform/releases/tag/v1.5.0)

[13] HashiCorp. Terraform CLI Release v1.7.0 — Declarative removed Blocks and for_each in Import Blocks (2024) [https://github.com/hashicorp/terraform/releases/tag/v1.7.0](https://github.com/hashicorp/terraform/releases/tag/v1.7.0)

[14] HashiCorp Terraform Contributors. Issue #33505: Import Block with Empty id Causes Plan Error/Panic (2023) [https://github.com/hashicorp/terraform/issues/33505](https://github.com/hashicorp/terraform/issues/33505)

[15] HashiCorp Terraform Contributors. Pull Request #34625: Fix Panic When Import ID Is Empty String (Merged 2024-02-07) (2024) [https://github.com/hashicorp/terraform/pull/34625](https://github.com/hashicorp/terraform/pull/34625)

[16] HashiCorp Terraform Contributors. Issue #34439: Removed Block — Instance Support Limitation (2023) [https://github.com/hashicorp/terraform/issues/34439](https://github.com/hashicorp/terraform/issues/34439)

[17] OpenTofu. Language Documentation: Declarative import Blocks (2025) [https://opentofu.org/docs/language/import/](https://opentofu.org/docs/language/import/)

[18] OpenTofu. CLI Documentation: tofu plan (-refresh-only and -detailed-exitcode) (2025) [https://opentofu.org/docs/cli/commands/plan/](https://opentofu.org/docs/cli/commands/plan/)

[19] OpenTofu. Release v1.7.0 — Declarative removed Blocks and Loopable Import Blocks (2024) [https://github.com/opentofu/opentofu/releases/tag/v1.7.0](https://github.com/opentofu/opentofu/releases/tag/v1.7.0)

[20] OpenTofu Contributors. Issue #3107: -detailed-exitcode Should Exit with Status 2 When -refresh-only Mode Detects Changes Outside of OpenTofu (2025) [https://github.com/opentofu/opentofu/issues/3107](https://github.com/opentofu/opentofu/issues/3107)

[21] Amazon Web Services. AWS CloudFormation User Guide: Detect Unmanaged Configuration Changes to Stacks and Resources with Drift Detection (2025) [https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-stack-drift.html](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-stack-drift.html)

[22] Amazon Web Services. Amazon EC2 User Guide: Request Throttling for the Amazon EC2 API (2025) [https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)

[23] Snyk. driftctl: Detect, Track and Alert on Infrastructure Drift (Maintenance Mode Notice) (2023) [https://github.com/snyk/driftctl](https://github.com/snyk/driftctl)

[24] CircleCI. Post Incident Report: April 4, 2025 — CircleCI UI Loading & Build Triggering Issues (2025) [https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208](https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208)

[25] GitLab Infrastructure. Incident Review #15999: Site-Wide Outage for GitLab.com — Stale Terraform Pipeline #15997 (2023) [https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999](https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999)

[26] Chase Catelli, Ryan Pesek, Derek Pitts (Cloudflare). Shifting Left at Enterprise Scale: How We Manage Cloudflare with Infrastructure as Code (2025) [https://blog.cloudflare.com/shift-left-enterprise-scale/](https://blog.cloudflare.com/shift-left-enterprise-scale/)

---

上一篇：[PLT-01｜声明式底座｜IaC 状态管理、锁与爆炸半径：Terraform/OpenTofu State 切分与误删防线](./01-iac-state-blast-radius.md) · [目录](./README.md) · 下一篇：[PLT-03｜声明式底座｜声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价](./03-kubernetes-operators-crossplane.md)
