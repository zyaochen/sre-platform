# PLT-21｜索引｜平台工程 Runbook 总表与公开事故案例库

[上一篇：PLT-23｜混沌与冷启动｜计划内大规模迁移与退服工程：整机房搬迁、双写对账、僵尸流量清理与下线验收](23-large-scale-migration-decommissioning.md) ｜ [目录](README.md) ｜ [下一篇：PLT-22｜索引｜平台工程可靠性算术速查：爆炸半径、镜像分发、容量冗余与冷启动公式](22-platform-arithmetic.md)

> 本篇将《SRE-Platform》22 篇正文（`PLT-01..20` 与 `PLT-23..24`）收束为两座可现场检索的索引库：覆盖五阶段、264 项正文检查（加索引卷 `PLT-21`/`PLT-22` 各 12 项，全书 288 项）的 Runbook 总表，以及按五类标签与六大根因归档的 89 个案例库（67 起公开一手案例与 22 组示意）。结合四类值班反查表与 4 条跨阶段平台故障链，可将纸面检查项转化为 CI 自动校验与季度实测演练。

## 核心结论

- **全书 24 篇合计 288 项 Runbook 与 218 张矢量图**：正文 22 篇（`PLT-01..20, 23..24`）共 895,257 字符（单篇 36,680–47,272）、198 张图、264 项 Runbook（声明式、交付与容量各 48 项，多集群平台与混沌冷启动各 60 项）与 580 条引用。计入 `PLT-00` 概览 2 图及 `PLT-21`/`PLT-22` 各 9 图与各 12 项清单，全书共 288 项与 218 张 SVG。
- **89 个案例含 67 起公开一手来源，双口径对账**：正文第 5 章共收录 32 起【公开事故】、1 起【公开事故·媒体报道】、13 起【厂商公告】、21 起【公开事件·审计报告】与 22 组【示意】，其中公开事故与审计报告合占 59.6%（53/89）。Google Cloud 2025-06-12 Service Control 全球中断跨 `PLT-18`（5.1）与 `PLT-19`（5.3）错位切入[[1]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，按篇节计 67 篇次、按独立事件计 66 组。
- **六大根因分布清晰**：爆炸半径失控 16 起（23.9%）、漂移与状态损毁 13 起（19.4%）、控制面自依赖 11 起（16.4%）、多租户与 API 饱和 10 起（14.9%）、容量与配额枯竭 10 起（14.9%）、冷启动与级联雪崩 7 起（10.4%）。
- **真正放大平台故障的是自依赖与未演练的冷启动**：单次误删只在发布与身份工具同处故障域时锁死全局[[2]](https://alexeyondata.substack.com/p/how-i-dropped-our-production-database)[[3]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)[[4]](https://aws.amazon.com/message/12721/)；多年未冷启子系统加空缓存直开则会锁入亚稳态雪崩[[5]](https://aws.amazon.com/message/41926/)。纸面清单守不住 MTTR，必须落成 `check_book.py`、`arith.py`（32 公式）与季度实测演练。

![五大正文阶段含264项Runbook，加两篇索引共288项](assets/21-platform-runbook-index/fig-01.svg)

| 章节 | 核心产出 | 适用角色 |
|---|---|---|
| 第 1 章 · 统计对账 | 五阶段对账表 + 仓库实时复算脚本 | 全体读者 |
| 第 2 章 · 场景反查 | P0 止血、评审、容量复盘、演练四张反查表 | 值班 SRE / 评审 / FinOps |
| 第 3 章 · 264 项总表 | `PLT-01..20, 23..24` 全量 264 项阈值与动作表 | 平台工程与值班团队 |
| 第 4 章 · 案例库 | 67 起公开案例（双视角）+ 22 组示意表 | 架构师 / 复盘负责人 |
| 第 5 章 · 跨篇故障链 | 4 条端到端故障链与四道截断闸门 | 平台架构师 / 灾备总控 |
| 第 6 章 · 治理 Runbook | 本篇 12 项机械化巡检与演练清单（`- [ ]`） | 平台负责人 / SRE |
| 第 7 章 · 延伸与参考 | 25 条精选一手引用 | 深度学习与查源 |

---

## 第 1 章 · 索引设计原则与全书统计对账

本索引坚持三条原则：统计口径可由仓库代码实时复算；全部 264 项正文 Runbook 忠实映射原篇不篡改（第 3 章以紧凑表格呈现，第 6 章用 `- [ ]` 保留本篇 12 项治理清单）；跨篇复用事故明示篇次与独立事件双口径。

### 1.1 全书五阶段与索引卷规模对账

| 阶段 | 篇目 | 篇数 | 正文字符数 | 图 | Runbook | 引用 | 公开(篇次) | 示意 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 声明式基础设施 | `PLT-01..04` | 4 | 167,289 | 36 | 48 | 105 | 12 | 4 |
| 交付与自依赖 | `PLT-05..08` | 4 | 163,748 | 36 | 48 | 103 | 12 | 4 |
| 多集群平台 | `PLT-09..12, 24` | 5 | 204,761 | 45 | 60 | 131 | 15 | 5 |
| 容量与经济性 | `PLT-13..16` | 4 | 166,684 | 36 | 48 | 112 | 12 | 4 |
| 混沌与冷启动 | `PLT-17..20, 23` | 5 | 192,775 | 45 | 60 | 129 | 16 | 5 |
| 正文小计 | `PLT-01..20, 23..24` | 22 | 895,257 | 198 | 264 | 580 | 67(66独立) | 22 |
| 索引与总览 | `PLT-00,21,22` | 3 | 见脚本 | 20 | 24 | 见末章 | — | — |
| 全书合计 | `PLT-00..24` | 25 | 见脚本 | 218 | 288 | 见脚本 | 67(66独立) | 22 |

单篇正文字符数 36,680（`PLT-23`）至 47,272（`PLT-15`）；正文各篇 22–33 条引用，合计 580 条一手来源。

### 1.2 仓库根目录实时复算验证命令

```bash
python3 - <<'EOF'
import collections, pathlib, re
sr, tg, ch, fg, rb, rf = collections.Counter(), collections.Counter(), 0, 0, 0, 0
for p in sorted(pathlib.Path("book").glob("[0-9][0-9]-*.md")):
    t = p.read_text(encoding="utf-8")
    st = t.splitlines()[0].split("｜")[1]
    hs = list(re.finditer(r"^## [^\n]*Runbook[^\n]*$", t, re.M))
    sec = re.split(r"^## ", t[hs[-1].end():], 1, flags=re.M)[0] if hs else ""
    n = len(re.findall(r"^\s*- \[ \] ", sec, re.M))
    sr[st] += n
    if st != "索引":
        ch += len(t); rb += n; fg += len(re.findall(r"!\[[^\]]*\]\(assets/[^)]+\)", t))
        rp = re.split(r"^## 参考文献\s*$", t, 1, flags=re.M)
        rf += len(re.findall(r"^\[\d+\]\s+", rp[1], re.M)) if len(rp) > 1 else 0
        c5 = re.search(r"^## 第 5 章.*?(?=^## 第 6 章|\Z)", t, re.M | re.S)
        if c5: tg.update(re.findall(r"^### 5\.\d+\s+(【[^】]+】)", c5.group(0), re.M))
print("Runbook:", dict(sr), "总计:", sum(sr.values()))
print(f"正文22篇: {ch:,}字|{fg}图|{rb}项|{rf}引|{sum(tg.values())}案", dict(tg))
EOF
```

全书收口后的实测输出：

```text
Runbook: {'声明式基础设施': 48, '交付与自依赖': 48, '多集群平台': 60, '容量与经济性': 48, '混沌与冷启动': 60, '索引': 24} 总计: 288
正文22篇: 895,257字|198图|264项|580引|89案 {'【公开事故】': 32, '【厂商公告】': 13, '【示意】': 22, '【公开事件·审计报告】': 21, '【公开事故·媒体报道】': 1}
```

---

## 第 2 章 · 按故障场景与值班角色反查表

下图按操作紧迫度与执行频次将 264 项正文 Runbook 划入四类场景，随后四张反查表供值班 SRE、评审人、容量与 FinOps 团队以及灾备总控直接查表执行。

![按紧迫度与变更频率把264项清单映射到四类值班场景](assets/21-platform-runbook-index/fig-02.svg)

### 2.1 P0 故障紧急止血反查表（值班 SRE / 事故指挥官）

| P0 症状 | 首选条目 | 黄金窗口首动作与量化红线 |
|---|---|---|
| IaC 状态归零/误覆盖 | `PLT-01 #12, #10` | 冻结 CI，拉事故前正常 S3 `VersionId` 并 `state push`（恢复前禁 `apply`）；持锁 >30 min 先证死再破锁 |
| 云 API 限流波及业务 | `PLT-03 #11`、`PLT-15 #12` | 2 min 内缩云控制器至 0 或 `--poll=1h`，停非急轮询；数据面不受影响，禁重启健康未预留机 |
| GitOps 大面积 Prune | `PLT-07 #1`、`PLT-08 #7` | 30 s 内 patch `create-only`、关自动同步或 `flux suspend`；DELETE 超基线 5× 或误删 >3 负载即冻结 |
| 爆发 `ImagePullBackOff` | `PLT-06 #12, #3` | 按 429/401/P2P 超时分流，5 min 止血；P2P 卡顿即摘 `hosts.toml` 首选行，429 经白名单补灌 |
| CI/SSO 瘫痪无法回滚 | `PLT-05 #8, #12`、`PLT-08 #6, #8` | 预计常规 >15 min 或 SSO 重试 >3 min 切破窗；Tier-1 8.0 min、Tier-0 11.5 min、离线回滚 ≤2.0 min |
| 黄金路径批量 502/OOM | `PLT-12 #2, #4` | 30 min ≥3 服务异常或 Ring 0 错误升 >0.5% 即 5 min 冻结同步，回切上版签名 Digest，禁急推热修 |
| 排空卡死或噪声打垮 | `PLT-10 #11`、`PLT-11 #3, #8`、`PLT-24 #3, #6` | 坏 Pod 补 `AlwaysAllow`，NodeLost 先断电 Fencing 打 `out-of-service`；磁盘满查 `lsof +L1` |
| 单 AZ 或整区紧急撤离 | `PLT-19 #1–2, #6–8` | 单 AZ 5xx >5% 走 Zonal Shift；≥2 AZ 失败 ≥3 min 切区（关键路径 ≤15.0 min，Aurora ≤60 s） |
| 混沌演练撞真实告警 | `PLT-17 #11, #10` | 30 s 拉 FIS Safety Lever/删 Chaos CRD → 清内核规则 → 退 BGP；事后验 `tc`/`iptables`/`ipset` 零残留 |

### 2.2 变更评审前检查表（平台工程师 / 发布评审人）

| 变更类型 | 首选条目 | 必跑工具与 NO-GO 硬阻断线 |
|---|---|---|
| Terraform / OpenTofu | `PLT-01 #7–9`、`PLT-02 #6, #10` | `plan -out`+OPA+漂移交集+SHA256；`score>=30` 转双审，交集 >0、Plan >60 min 或 `-auto-approve` 阻断 |
| 存量纳管与跨状态拆分 | `PLT-01 #11`、`PLT-02 #11–12` | 记基线 `VersionId`，每批 ≤20，验 `import.id` 非空；存在物理销毁或 `ForceNew` 硬阻断 |
| 云资源 Operator / CRD | `PLT-03 #1–2, #9–10` | 活跃 CRD >600 强制裁剪；有状态物理留存覆盖 <100% 定 P1 阻断；CEL 必处 `Fail` 模式 |
| Golden Image 与 OS | `PLT-04 #2, #5–6, #9` | `user-data` >12 KB、含外源安装、存未阻 Critical CVE 或 ASG 绑 `$Latest`/`$Default` 阻断 |
| GitOps 与 Schema 发布 | `PLT-05 #5, #11`、`PLT-07 #8, #10` | 出现 `:latest`、单步删列、>5 群仍用 `AllAtOnce` 或 `allowEmpty: true` 直接拦截 |
| K8s 舰队次版本升级 | `PLT-10 #2–4, #6, #8` | 跨 ≥2 版原地升级、`pluto` 命中 `REMOVED: true`、弃用 API 非零或非特批 `allowed==0` PDB 阻断 |
| IDP 模板与脚手架发版 | `PLT-12 #1, #3, #5–7, #9` | 浮动引用 >0、外部 `$ref` >0、Renovate 冷静期 <72 h 或非产 DB >200 USD/m 阻断 |
| 生产压测与镜像准入 | `PLT-14 #2–6, #8` | 验 `baggage` 剥离、主表 Fail-Closed、60 s 探针；主表写 >0 行、外呼 >0 或丢迭代 >0 停测 |
| 整机房迁移与退服 | `PLT-23 #1, #5, #8–10, #12` | `calc/23.py` 验 $`\rho\le0.50`$、全量快照零差、三轮黑洞 72 h 零流、`removed`+800-88 留证 |
| 有状态与 Operator 变更 | `PLT-24 #1, #6, #8–9, #12` | `calc/24.py` 验失多数派 <1%、非重叠排空+切主、Operator `Pause` 四波次与快照预热 RTO |

### 2.3 季度容量与 FinOps 复盘表（容量规划 / FinOps / 平台负责人）

| 复盘主题 | 首选条目 | 必跑算术与触发红线 |
|---|---|---|
| 预测、库存与多 AZ 稳定 | `PLT-13 #1–2, #5–6` | `calc/13.py` 验 99%（$`z=2.326`$）；3 AZ 单区 >66.67%（4 AZ >75%）或 `1.5×L` 触 65% 扩容 |
| 微服务扇出与硬配额 | `PLT-13 #4, #7–10` | 线程 >OS 上限 60%、RDS 连接 >70%、NAT 端口错 >0、ALB >700 或子网 IP <新增 2× 治理 |
| 云配额、子网 IP 与弹性 | `PLT-15 #1–4, #8–11` | 静态 vCPU >70%/折算 >85% 提额至 2×；空闲 IP <35% 扩段；非 P0 池覆 ≥4 族 |
| 多集群拐点与平台税 | `PLT-09 #1, #5, #7–8`、`PLT-11 #12` | 单群 >2,000 节点或 CIDR 70% 拆 Cell；平台税 >10% 合微群；距扩展支持 <60 天升级 |
| 跨 AZ 流量税与就近路由 | `PLT-16 #1–6` | 跨 AZ 占计算 >10% 或周涨 >20% 下钻；同区 S3/DDB 走 NAT >1 TB/m 补免费 Endpoint |
| 预留承诺、存储与孤儿 | `PLT-16 #7–12` | `calc/16.py` 报童模型核 SP；利用率 <80% 冻结新购；S3 均值 <512 KB 禁直开智能分层 |
| 平台 Toil 与逃生舱回收 | `PLT-07 #12`、`PLT-12 #11–12` | 僵尸 >15%、逃生 >15% 或连续 4 周 Toil >40%（红线 50%）停新需求转产品化 |

### 2.4 年度混沌与区域冷启动演练表（灾备架构师 / 演练总控）

| 演练环节 | 首选条目 | 实操验证与过关门槛 |
|---|---|---|
| 混沌预算与中止校验机制 | `PLT-17 #1–3, #6–9` | 最坏耗 ≤ 月预算 0.5%、余 ≥20%；假阈值中止负测撤回 ≤1.5× 设计值且零残留 |
| 隐蔽依赖与静态稳定 | `PLT-18 #2–5, #7–8, #11` | 弱依赖 ≤50 ms；断权威 DNS 10 min 解析 100.00%；整 AZ 黑洞零云扩容、核心零 5xx |
| 断网构建与破窗实操 | `PLT-05 #10, #12`、`PLT-08 #1, #5, #9–12` | 断网命中 $`h\ge99.5\%`$；带外告警 ≤60 s；回滚 ≤2.0 min；24 h 完成轮换与回填 |
| 活流量切换与回切校验机制 | `PLT-19 #3–5, #9–12` | 每 90 天实操 Switchover（RTO 不超标 20%）；追平 15 min <1 s 且缓存 ≥85% 方回切 |
| 冷启动验环与渐进放量 | `PLT-20 #1–6, #8–12` | Kahn/Tarjan 强连通分量 = 0；Webhook 排自身；5 步放量（10%→100%）DB ≤85% |
| 真效度评分与缺陷收口 | `PLT-17 #12`、`PLT-20 #12` | 5 维真效度 ≥6 分；新边 72 h 写回 CI，缺陷 14 天合 PR 同参重跑绿灯后关单 |

---

## 第 3 章 · 全书 264 项正文 Runbook 分阶段总表

本章按五层防线完整收录 `PLT-01` 至 `PLT-20` 与 `PLT-23..24` 共 264 项正文 Runbook。每篇开头给出正文相对链接，表内按 `PLT-XX #N` 精准保留全部条目主题、核心触发阈值与处置要点。

![264项正文Runbook构成从声明式基础设施到迁移退服的五层防线](assets/21-platform-runbook-index/fig-03.svg)

### 3.1 声明式基础设施（PLT-01..04，48 项）

原文：[PLT-01](01-iac-state-blast-radius.md)｜[PLT-02](02-config-drift-reconciliation.md)｜[PLT-03](03-kubernetes-operators-crossplane.md)｜[PLT-04](04-immutable-infra-image-factory.md)

|项|检查主题与红线阈值|
|---|---|
|01#1|单状态规模：`state list` >250 观察、>500 或跨 2 层拆分|
|01#2|S3 版本与加密：缺 Versioning/KMS 定 P1，旧版留 90–365 天|
|01#3|S3 条件锁：升 TF v1.11+/Tofu v1.10+ 开 `use_lockfile`，14 天清旧表|
|01#4|锁排队与刷新：`calc/01.py` 验 $`\rho>0.30`$ 或 `plan` >3m 拆状态|
|01#5|跨层状态越权：L2/L3 禁读 L0/L1 全量状态，改读 SSM/Data Source|
|01#6|状态明文敏感：迁 `ephemeral`/`*_wo` 或开 OpenTofu AES-GCM|
|01#7|OPA 爆炸半径：`score>=30` 或改 IAM 双审，评后删明文 JSON|
|01#8|Plan 哈希绑定：验 `sha256sum` 后 `apply`，清零生产 `-auto-approve`|
|01#9|云端删保与备份：缺 `DeletionProtection` 或独立跨账号备份 24h 补齐|
|01#10|死锁先证死再破：持锁 >30m 验 CI 终止+CloudTrail 静默 5m 破锁|
|01#11|跨状态零停机：记 `VersionId`，新 `import` 零改，旧 `removed` 禁删|
|01#12|空状态 S3 回滚：冻 CI 拉正常 `VersionId` 验 `serial` 后 `state push`|
|02#1|漂移碰撞周期：周检(168h)或碰撞 >25% 切日检(24h)+事件驱动|
|02#2|弃退出码 2：改解 `show -json` `.resource_drift` 绕 `#3107` 盲区|
|02#3|巡检最小权限：含云写/`PutObject` 定 P1，固定 `-refresh-only -lock=false`|
|02#4|巡检配额防惊群：日耗 >15%(>26 万/天)加抖动并发 ≤3，≥15k 切事件|
|02#5|CloudTrail 白名单：`iac_state_key` <98% 或漏排 CI ARN 当周补齐|
|02#6|Pre-Apply 交集拦截：`jq` 断言漂移与变更交集为 0，否则阻断|
|02#7|封堵 Tier C/D 回写：禁安全组/WAF/RDS/VPC/IAM 自动回写，仅留 Tier A|
|02#8|审 `ignore_changes`：无评审 `all` 或忽略安全组/IAM/删保 7 天收窄|
|02#9|ClickOps 回填：8–24h 先 `-refresh-only`，改 HCL 验零改再对齐|
|02#10|过期 Plan 校验机制：>60m 或落后主干作废，禁旧流水线 Retry Apply|
|02#11|存量声明纳管：每批 ≤20，验 `import.id` 非空防 `#33505`，零销毁放行|
|02#12|单实例移交：记双边 `VersionId`，受限 `#34439` 先 `moved` 再 `removed`|
|03#1|CRD 与内存：CRD >300 裁、>600(1,800 MiB)或内存 >70% 拆或启 MRAP|
|03#2|Crossplane v2 MRAP：设 `defaultActivations={}` 白名单，清零实例包|
|03#3|聚合发现回归：发现 >1 req/s 或空闲堆 >1 GiB 核含 `#543`/`#560` 修复|
|03#4|托管轮询 QPS：单服务总 QPS >70%(RDS >8.4)拉长周期或拆账号|
|03#5|轮询并发基线：>100 有状态禁 1m，静态 30m–10h，并发 10–20|
|03#6|僵尸报错对象：`Synced=False`/`Terminal=True` >1h 修，暂设 `policies:[]`|
|03#7|etcd `status` 抖动：Patch >2/s 或 etcd 1h 增 >200 MiB 查字段争夺|
|03#8|Provider APF 隔离：配低优 APF(10%–15% 席位)，演练重启不伤心跳|
|03#9|有状态物理留存：RDS/S3/KMS/VPC 缺 `Orphan`/`retain` 24h 补齐|
|03#10|CEL 与 IAM 禁删：CEL `Fail`、IAM 拒删库/VPC、开删保与异域备份|
|03#11|API 限流止血：2m 内缩 Provider 至 0 或 `--poll=1h --max-reconcile-rate=2`|
|03#12|`Terminating` 解卡：先剥 Secret `ownerReferences`，验留存摘 Finalizer|
|04#1|SSH 与雪花漂移：常开 22 口或同池内核 >2 种，7 天切 Golden Image|
|04#2|`user-data` 零外源：>12 KB(限 16 KB)或含 `apt`/`yum`/`curl sh` 迁烘焙|
|04#3|200 台突发扩容：单机 >120 s 或依赖外源，大促前完成全烘焙|
|04#4|根卷与 EBS FSR：根快照 >64 GiB 瘦身，FSR 4/5 清旧，齐扩 >30 配 Warm Pool|
|04#5|CVE 校验机制锁定：锁官方基础镜像账号，未阻 Critical CVE 暂停生产分发|
|04#6|ASG 版本回滚：禁绑 `$Latest`/`$Default`，锁整数版启 `AutoRollback`|
|04#7|Bottlerocket 冲突：MNG 与 Brupop 停其一，数据盘 >75% 走新 AMI 替换|
|04#8|`cloud-init` 首启慢：>120 s 查 `blame`，单模块 >30 s 或 `degraded` 剥离|
|04#9|1,000 节点波次：`[1%,5%,20%,50%,100%]`，PDB=0 超 10m 或 NotReady >1% 回滚|
|04#10|镜像年龄与过期：AMI >35 天或缺 `terminationGracePeriod` 补漂移预算|
|04#11|8.42h CVE 重建：季演 2.00h 烘焙到首波，超 3h 查私有缓存与快照复制|
|04#12|安全注销旧 AMI：确实例与模板引用归零后废弃观察 7 天，最后注销|

### 3.2 交付与自依赖（PLT-05..08，48 项）

原文：[PLT-05](05-cicd-pipeline-resilience.md)｜[PLT-06](06-artifact-registry-image-distribution.md)｜[PLT-07](07-gitops-at-scale.md)｜[PLT-08](08-break-glass-emergency-delivery.md)

|项|检查主题与红线阈值|
|---|---|
|05#1|清零共享域 $`m`$：交付与生产共群/共 VPC/共账号($`m\ge1`$)定 P1 迁移|
|05#2|链路联合可用性：常规 <99.40% 或回滚 >3 跳、阻塞 >1.00% 裁剪回滚链|
|05#3|账号与短期凭证：交付与生产分账号，限 `PrincipalOrgID`，24h 清长期 AK|
|05#4|隔离 Runner/SaaS：单作业销毁 Runner，SaaS CI 配只读 Git 热备与回滚通道|
|05#5|`@sha256:` 固化：生产 `:latest` 或缺 Digest >0 拦截，开 Tag Immutability|
|05#6|`revisionHistoryLimit`：生产为 0 定 P1，恢复至默认 10(至少 ≥5)|
|05#7|区域镜像副本延迟：同步 >5m 或生产跨区回源交付主区立即修复|
|05#8|GitOps 回滚双拍：先 `--sync-policy none` → 回滚 → 补 Git，缺权限判未过|
|05#9|缓存与 Hub 配额：Harbor 启 `HEAD`，6h 拉取 >50 次用 Egress 收口|
|05#10|断网沙箱构建：失败或命中 $`h<99.5\%`$ 锁版本、缓 ≥90 天并夜间预热|
|05#11|前后向兼容校验机制：Schema 按 Expand-and-Contract 拆分，单步删列拦截|
|05#12|季演 2m 独立回滚：SSO/Git/CI 失联实测回滚，超 2.0m 48h 整改复测|
|06#1|公网直连暴露面：直连 >0% 或核心未锁 Digest 定 P1，迁区域缓存|
|06#2|`hosts.toml` 切回退：缺 `config_path` 或留公网回退修正，安全组禁直连|
|06#3|`HEAD` 探 Hub 配额：剩余 <20%(匿名 <20、Personal <40)告警查逃逸|
|06#4|波次拉取耗时：`calc/06.py` 估 >180 s 或逼近 300 s，上 P2P 或瘦身|
|06#5|镜像体积与层数：微服务 >500 MiB 或 >15 层整改，压至 250 MiB 内|
|06#6|kubelet/containerd：关串行缺上限补 2–3；Spegel 关 `discard_unpacked_layers`|
|06#7|自建库 DB 连接池：连接 >70% 或 5xx/429 >0.5% 限流、停推并扩读库|
|06#8|缓存命中与 NAT：命中 <95% 查留存，NAT 日镜像 >50 GiB 启 Gateway Endpoint|
|06#9|P2P 失效回退：停单点须 5 s 回退，卡 >10 s 验 PR `#1227` 或摘除|
|06#10|SOCI 读取率拐点：>1 GiB 读率 <50% 推广，>75%–80% 改 P2P/并行|
|06#11|Tier-0 跨区双写：CNI/CoreDNS/Pause 仅单区或被动回源 48h 内双写|
|06#12|突发拉取 5m 止血：按 429/401/P2P 超时分流补灌、刷 Token 或摘 P2P|
|07#1|误删 Prune 冻结：1m DELETE 超 5× 或误删 >3 负载 30 s 内关同步/`suspend`|
|07#2|Git 轮询与限流：超 GitHub 50%(2,500/7,500/h)或错 >1% 核 Webhook 设 3600s|
|07#3|Repo 锁与 OOM：队列 >10、P99 >10 s 或 OOM 补路径过滤、并发 10 挂 PVC|
|07#4|Controller 缓存：单群 >5,000 或分片 >50,000 致 RSS >70% 补 `exclusions`|
|07#5|分片防孤儿集群：`count by (server)(argocd_cluster_info)!=1` 重启并固定 `shard`|
|07#6|协调积压拐点：P95 >15 s 或 `kubectl` 待执行 >20 算分片，>8–10 拆 Hub|
|07#7|Flux 并发与标签：P95 >30 s、Helm miss >30% 或标签失配设并发 10 与内存盘|
|07#8|防误删基线巡检：禁 `allowEmpty: true`，必配 `preserveResourcesOnDeletion` 与 `Orphan`|
|07#9|AppSet 报错防空：报错同现删即冻结验 PR `#18781`，CI 启 <10% 删减校验机制|
|07#10|三波次与 SLO：>5 群禁 `AllAtOnce`、间隔 ≥15m，验逃逸 $`P_{\text{escape}}\le3\%`$|
|07#11|HPA Sync Fight：10m 无提交同步 >3 次移出 `replicas` 或配 `ignoreDifferences`|
|07#12|僵尸清理与复算：僵尸 >15%、分片内存 >65% 或同步 >5m 清理并 OCI 化|
|08#1|Tier-0 MFA/Shamir：MFA <2 台(锁定 >0.25%)或门限 <`2-of-5` 补异地密钥分持|
|08#2|JIT TTL 清超管：常驻 `cluster-admin` >0 或 JIT TTL >1h(续上限 4h)收敛|
|08#3|Webhook 破窗豁免：`Fail` 未排 `kube-system` 或 `timeoutSeconds > 5` 整改|
|08#4|离线回滚包新鲜度：LKG 滞后 >24h 或 `revisionHistoryLimit < 3` 触发重打包|
|08#5|带外告警与审计：季演破窗，独立带外告警 >60 s 或缺 `RequestResponse` 判未过|
|08#6|3m 定级破窗通道：常规 >15m 切 Tier-1(8.0m)/Tier-0(11.5m)，禁等 SSO >3m|
|08#7|手改先停 GitOps：防 5–90 s 覆写；Flux 禁 `suspend: false`，Argo 先 `terminate-op`|
|08#8|静态开关优先：单 AZ 走 Zonal Shift(2h)，应用推 LKG，5m 无效查 Webhook|
|08#9|24h 回填 PR：超 24h 碰撞 32.97%、超 72h 69.88%，含临时豁免一并回填|
|08#10|先拉源验 Diff：合入先 `reconcile source`/`--hard-refresh` 避 40 s 旧缓存|
|08#11|清扫僵尸暂停：超 24h 升级主管，超 72h 禁一键恢复改双人逐行审 Diff|
|08#12|凭据轮换与回放：JIT 归 0，动用 Tier-0 24h 轮换铅封，周会沉淀窄权 API|

### 3.3 多集群平台（PLT-09..12, 24，60 项）

原文：[PLT-09](09-multi-cluster-fleet-architecture.md)｜[PLT-10](10-k8s-fleet-upgrades-lifecycle.md)｜[PLT-11](11-multi-tenancy-noisy-neighbors.md)｜[PLT-12](12-internal-developer-platform-golden-paths.md)｜[PLT-24](24-stateful-workloads-k8s-operators-local-pv.md)

|项|检查主题与红线阈值|
|---|---|
|09#1|四维规模水位：>300 机/5k Pods 规划；>2,000 机/60k Pods/单机 >85 拆 Cell|
|09#2|API 延迟与 SLO：变更 p99 >1.0 s、LIST p99 >15 s 或堆内存 >75% 查 Informer|
|09#3|etcd 体积与碎片：超 8 GiB 60%(4.8G)告、75%(6G)拆，碎片 >35% 维护窗 `defrag`|
|09#4|超大 Service：单 Service >1,000 Pods 核切 `EndpointSlice` 并分片抓取|
|09#5|Pod CIDR 上限：达 `N_max` 70%(`/16`+`/24` 超 179 机)扩辅助 CIDR 或建新群|
|09#6|子网 IP 与 `/28`：可用 <25% 或见 `InsufficientCidrBlocks` 升 `#3942` 迁 100.64/10|
|09#7|最小集群与 N+1：$`K<\lceil1/b_{\max}\rceil`$ 或超水位(4 群 60%/10 群 72%)补群补机|
|09#8|平台税与扩展费：平台税 >10% 合 <100 机微群，距扩展支持(438 USD/m)<60 天升|
|09#9|跨群发现与地址：MCS 防重名；Cluster Mesh <255 群、CIDR 无重叠开 `KVStoreMesh`|
|09#10|底层波次与浸泡：禁 `unattended-upgrades` 绕通道，金丝雀浸泡 ≥3×DNS TTL(≥60m)|
|09#11|跨群可观测独立：Thanos/Alertmanager 落独立账号，业务留本地告警并限并发|
|09#12|单群摘流降载：季摘 1 Cell 存活水位 ≤80%，离线 ACL 5m 切断失控节点|
|10#1|版本周期与账单：距到期 <90 天排四波次避 0.60 USD/h，GKE 2027-06-14 前入频道|
|10#2|Version Skew：原地单步限 1 版，节点落后 ≤1 版，跨 ≥2 版评估蓝绿重建|
|10#3|静态与 Helm 扫描：`pluto` 命中目标版任意 `REMOVED: true` 硬阻断升级|
|10#4|弃用 API 与 CRD：查 `apiserver_requested_deprecated_apis` 与弃用 CRD，30 天归零|
|10#5|卡死 Helm 改写：`mapkubeapis --dry-run` 核映射改写后升新版，禁回滚旧版|
|10#6|异常载荷 PDB 治理：非特批 `allowed==0` 为 0，常规配 `AlwaysAllow`，禁空选择器|
|10#7|长停机与僵尸机：停机 >300 s 迁长尾池，补 `safe-to-evict`，清无 Pod 僵尸机|
|10#8|Webhook 高可用：`Fail` 后端 ≥2 副本跨 AZ+PDB，排除 `kube-system` 与平台空间|
|10#9|撤回与 CNI/CSI：核未撤回，VPC CNI 单步 ≤1 版，CSI Wave 0 验建卷排空重挂|
|10#10|500 机并发与 IP：核 $`k`$ 与 IP，优先 `maxSurge=k`，零 Surge 水位 ≤85%|
|10#11|排空卡死止血：坏 Pod 补 `AlwaysAllow`，零容忍 PDB 扩容或暂调，禁整组 `--force`|
|10#12|烘焙与降级备用保障：每波烘焙 5–7 天含网关重建，双 RS >30m 告警，退化触发切回|
|11#1|APF 座椅与版本：迁至 `flowcontrol.apiserver.k8s.io/v1`，防系统关键层席位稀释|
|11#2|系统层零出借：关键层 `LEND>0` 或业务缺 `BORROW` 定 P1，改前关 `autoupdate-spec`|
|11#3|APF 429 与大 LIST：非 `catch-all` 5m 拒载 >0 或 p99 >1.0 s 按审计锁肇事租户|
|11#4|50+ 副本轮询：持续 `LIST>10 req/s` 缺 WatchList/缓存代理限期改 ETag 代理|
|11#5|流式 LIST 特性：>100 机低于 v1.34 或缺流式保护优先升，升级前查高分桶调用方|
|11#6|租户双配额覆盖：任一计数为 0 按「先 `LimitRange` 后 `ResourceQuota`」补齐|
|11#7|内存超卖 OOM：超卖 >1.25 预警、>1.50 收紧比值或扩容；核心交易 Guaranteed|
|11#8|临时盘与僵尸句柄：日志 `50Mi`×3，`DiskPressure` 无大户查 `lsof +L1` 重启|
|11#9|封堵高优抢占：普通租户缺 `system-*-critical` `pods:"0"` 配额 24h 内补齐|
|11#10|默认拒绝与 PID：跨空间默认互通或 `podPidsLimit=-1`(荐 4096)立即整改|
|11#11|多空间与 vCluster：清 HNC 迁 Capsule，vCluster 宿主配 Quota 与 Syncer APF|
|11#12|隔离 TCO 拐点：>96 vCPU 评估 L4 独群，<12 vCPU 禁独建，触发扩展费即升级|
|12#1|浮动模板与锁：浮动引用 >0 或缺 `Chart.lock` 阻断，改精确 SemVer+Digest|
|12#2|模板 5m 熔断：30m ≥3 服务异常或 Ring 0 升 >0.5% 冻同步回切签名 Digest|
|12#3|Renovate 冷静期：Ring 1–3 <72h、并发 >10/时 >5 或 >14 天无扫描告警|
|12#4|穿透 Library Chart：停机 <30 s 或 `preStop` <5 s 判泄漏，走 Tier-2 压 MTTR ≤35m|
|12#5|Schema 外部 `$ref`：外部 `$ref` >0 或 `helm lint` 败阻断，内联并锁 CI CLI|
|12#6|零公网目录直连：直连 >0 或未锁 `@sha256:` 标红，准入仅放内部 OCI 前缀|
|12#7|CEL 准入验收：Tier-1 未启 `Deny` 或误拒 >1% 介入，先观察 7 天排系统空间|
|12#8|Tier-1 PDB/3-AZ：缺 PDB、单 AZ >50% 或 `minAvailable>=replicas` 阻断，补硬散布|
|12#9|OPA FinOps 校验机制：非产 DB >200 USD/m 无豁免拦截，降配并绑 14 天 TTL|
|12#10|Backstage 隔离：<4.1.0、缺 `isTaskOwner` 或存长效 PAT 整改，切短效 OIDC|
|12#11|Tier-2 逃生回收：逃生 >15%、超期 >0 或同字段 ≥5 服务重复升入 Tier-1|
|12#12|月算 Toil 红线：连续 4 周 Toil >40%(红线 50%)、自助 >30m 或逃逸 >2% 停新插件|
|24#1|Local PV 重建与限速：3 副本单盘 >4 TB 或年失多数派 >1%/总利用率 >0.70 升 5 副本限 ≤500 MB/s|
|24#2|延迟绑定与 AZ 槽位：禁 `Immediate`，切 `WaitForFirstConsumer`，每 AZ 独留 ≥1–2 备机|
|24#3|断电 Fencing 恢复：禁无核验 `--force`，先带外证断电再打 `out-of-service` Taint|
|24#4|租约与驱逐解耦：切主 RTO ≤60 s、原主自杀降只读，禁盲缩 K8s 300 s 容忍|
|24#5|PDB 死锁预清理：升级前清零 `replicas==1` 阻塞 PDB 并追平全部 2/3 降级群|
|24#6|五步非重叠维护：先 Switchover→滞后=0→维护窗复用 PVC→非重叠 `K≤3` 驱逐→验签|
|24#7|Local PV 维护熔断：云盘单批 >15m、2 TB Local PV >150m 暂停，物理机优先原地重启|
|24#8|Operator 哈希预演：Staging 验 CRD/Spec 哈希零意外重启，启实例管理器原地热更新|
|24#9|Operator 四波次：升前预置 `Pause`、限并发 ≤4，2→10→36→72 分波且金丝雀 ≥24h|
|24#10|Webhook 与静态稳定：排 `kube-system`、≥2 副本，演练缩 0 不伤读写，>50 群分片部署|
|24#11|快照应用一致性：多卷库必用 `pg_backup_start/stop` 对齐 LSN，备库优先快照|
|24#12|实测快照 SLO RTO：季跑 `snapshot_rto`+实测预热/FSR，超 SLA 20% 缩至 1h+FSR/1000 MB/s|

### 3.4 容量与经济性（PLT-13..16，48 项）

原文：[PLT-13](13-capacity-modeling-demand-forecast.md)｜[PLT-14](14-production-load-testing-shadowing.md)｜[PLT-15](15-cloud-quotas-capacity-exhaustion.md)｜[PLT-16](16-cloud-finops-unit-economics.md)

|项|检查主题与红线阈值|
|---|---|
|13#1|安全库存与多 AZ：低于 99%($`z=2.326`$)3-AZ 目标或 $`\sigma_{\text{LT}}>0.25L`$ 追采|
|13#2|去噪峰值与耗尽：`1.5×L` 内 `predict_linear` 触上限(65%/55%)提前扩，叠 Prophet|
|13#3|USE 单实例拐点：高峰 CPU >65%、PSI >5% 或 P99/P50 >4× 重测下调 $`C_{\text{unit}}`$|
|13#4|全互联 USL 负扩：线程 >OS 60% 或扩 20% 后吞吐降 >10% 改 Subsetting/Cell|
|13#5|多 AZ 静态稳定：3 AZ 单区 >66.67%(4 AZ >75%)补静态预置与 `maxSkew: 1`|
|13#6|多 AZ 经济拐点：验 $`B_{\text{base}}>K(K-1)F_{\text{az}}`$ 与同 AZ 路由，不达守 3 AZ|
|13#7|调用链扇出表：P95 扇出代入 `calc/13.py`，下游低于目标或 1.5× 暂缓大促|
|13#8|RDS 连接池复用：目标连接超可用 70% 前置 PgBouncer/RDS Proxy 避重启主库|
|13#9|NAT EIP 与端口：`ErrorPortAllocation` >0 或并发超 70% 增绑 EIP(至 8)并复用|
|13#10|ALB 与子网 IPv4：单 ALB >700(限 1,000)或子网 IP <新增 2× 提额拆 ALB|
|13#11|HPA 指标与防误缩：仅绑裸 CPU 或稳定窗 <300 s 补复合指标，大促前 30m 冻缩|
|13#12|冷启与重试预算：冷扩 >180 s 或需 >25% 引预热池，下游全配 ≤10% 重试预算|
|14#1|镜像账单与预算：估源代理 CPU >70% 或跨 AZ 超预算切同 AZ 影子或采样 ≤5%|
|14#2|开环发压零丢迭代：预留 1.2× VUs；`dropped_iterations>0` 或发压 CPU >70% 重跑|
|14#3|公网 `baggage` 剥离：外部 `shadow=true` 必清洗，内部成员 ≤32 且 ≤2,048 B|
|14#4|主表 Fail-Closed：号段约束须 `convalidated=true` 且写凭据隔离，缺约束缓压|
|14#5|影子 Schema 零漂：压前 2h `pg_dump --schema-only` 比对 diff，先同步 DDL|
|14#6|60 s 染色探针：300 条须主表增 0 行、外呼 0 次、拦截 0 次，任一泄漏停测|
|14#7|外呼挡板延迟保真：P50/P99 与真实偏差 ±20% 内，禁 0 ms 瞬返掩盖线程瓶颈|
|14#8|镜像缓冲与统计：采样 ≤5% 起、`trace_sampled: false`、配 `stat_prefix`、关大上传体|
|14#9|源代理 CPU 背压：源 CPU >75%、内存增 >20% 或主路 P99 升 >10% 归零采样|
|14#10|排流对照与熔断：三区偏 ≤2%、锁 C 区，验 `5xx>1.5%` 或 `P99_B/C>1.8` 60 s 回切|
|14#11|三段步长与驻留：10%/5%/2% 步进驻留 ≥5m，两档斜率 >3× 或下游 80% 定拐点|
|14#12|清理与回填基线：停压归零均分并 `TRUNCATE` 影子表，拐点回填 `PLT-13`/15|
|15#1|EC2 vCPU 水位：静态 >70% 或单 AZ 折算 >85% 提额至 2.0× 避 1–5 日审批窗|
|15#2|外围对象配额：ENI/EIP/模板/SG >70% 或 >24h 孤儿清理并查 `#8686` 泄漏|
|15#3|子网 IP 与 CNI：空闲 <35% 精调 `WARM_IP_TARGET`(禁直设 1)，规划 100.64/10|
|15#4|前缀 `/28` 碎片：单 IP >20% 却报地址不足预留连续 `/28` 或切干净子网止风暴|
|15#5|GCP 配额与预留：CPU >70% 申额，属主按 2.0× 核，遇 `DEGRADED` 跨 Zone 补建|
|15#6|API 503 与重试：非变更读 5m 限流 >1% 或重试 >10% 排查轮询与整分钟惊群|
|15#7|收敛轮询建缓存：`Describe*` ≥60 s+抖动，前置 ≥85% 缓存，常态读 <20 req/s 的 15%|
|15#8|`RunInstances` 突发：单次 >1,000 台(2 台/s 排队)升 `8xl` 缩台数或拆账号控 ≤60 s|
|15#9|Karpenter 多样性：非 P0 ≥4 跨代族、`minValues>=4`、≥3 AZ；P0 禁 Spot 避 `#9616`|
|15#10|`targeted` ODCR：P0 全 `targeted`、余期 >14 天、含 `#8936`，保 1–2 替换槽|
|15#11|批处理秒级抢占：低 ≥2 级、无阻 PDB、停机 ≤30 s；季演驱逐 ≤30 s、复用 ≥70%|
|15#12|错误码现场分流：Pending >2m 按配额/IP/限流/库存分流，禁重启健康未预留机|
|16#1|跨 AZ 费用占比：`Inter AZ` 占计算 >10% 或周涨 >20% 下钻定位头号对话方|
|16#2|Pod 级跨 AZ/NAT：同区 S3/DDB 走 NAT >1 TB/m(>45 USD)补免费 Gateway Endpoint|
|16#3|双跳 LB 排查：EKS 目标组切 `ip` 模式，核内部调用无误走公网或 Elastic IP|
|16#4|灰度就近路由：确含 Cilium `#41024`/Calico `#11751`，清旧注解演练单 AZ 排空|
|16#5|单 AZ 偏斜预警：单 AZ >42%(本地 81.90%)或 Envoy 健康 <75%(近 71.43% 溢出)告警|
|16#6|Kafka KIP-392：$`F\ge2`$ 且容 500 ms 延迟增量，以物理 AZ ID 配 `broker/client.rack`|
|16#7|报童重算 SP 水位：`calc/16.py` 验低 >10pp 滚买，利用率 <80% 且 ESR 降停购|
|16#8|Spot 三层与摘流：覆 ≥6 族、有状态锁按需/SP，2m 通知后排空 p99 <90 s|
|16#9|EBS `gp2` 迁 `gp3`：分批切换立省 20.0%，单卷 >1 TB 核原 IOPS 目标与费用|
|16#10|孤儿 14 天冷静期：>7 天卷/>90 天快照/14 天零请求 LB 经冷静期与快照清理|
|16#11|S3 对象防陷阱：均值 <512 KB 先合块防 128–198 KB 陷阱，禁默认桶名清分片|
|16#12|单位成本与日告警：OpenCost+FOCUS 周出每万单(单列 N+1)，单日偏 >20% 告警|

### 3.5 混沌与冷启动（PLT-17..20, 23，60 项）

原文：[PLT-17](17-chaos-engineering-game-days.md)｜[PLT-18](18-dependency-mapping-hidden-couplings.md)｜[PLT-19](19-cloud-provider-outage-evacuation.md)｜[PLT-20](20-regional-cold-start-bootstrap.md)｜[PLT-23](23-large-scale-migration-decommissioning.md)

|项|检查主题与红线阈值|
|---|---|
|17#1|错误预算上限：最坏耗 >月预算 0.5%(6.48 s)或余 <20% 驳回准入并缩切片|
|17#2|假说样本量时长：短于 80% 功效 $`T_{\text{obs}}`$ 调大切片或延窗，禁假阴性记过|
|17#3|裕量边界检查：余量 <`TCP_RTO_MIN`(200 ms)切片 ≤1%，前置验 Retry Budget|
|17#4|选择器最小权限：未排 `kube-system`/观测/控制面或云模板缺标签上限驳回|
|17#5|Envoy 故障头部：缺 `max_active_faults` 或边缘未剥 `x-envoy-fault-*` 定 P1|
|17#6|自动中止自洽：`TreatMissingData=breaching`、10 s 指标，历史上限 ≥ 阈值|
|17#7|中止开关负测：假阈值(>1 ms)预演，未停、超设计 1.5× 或有残留暂停正式演练|
|17#8|带外硬超时拉闸：`tc netem` 挂 `systemd-run` 120 s 清规则，FIS 备 `safety-lever`|
|17#9|观测域物理隔离：中止组件落爆炸半径内迁独立管理群或补区外黑盒探针|
|17#10|三层零残留验收：验 `tc`/`iptables`/`ipset`/CRD/FIS 清零，卡死进 sandbox 清并升 `#4829`|
|17#11|30 s 失控止损：真实事故优先，拉 Safety Lever/删 CRD → 清内核 → 退 BGP 盯 5m|
|17#12|5 维真效度收口：总分 <6 判低效度整改，缺陷 14 天合 PR 同参重跑绿灯关单|
|18#1|串联可用性基线：非核心同步边降可用 >0.01pp(年增停 >50m)立项降级或异步|
|18#2|OTel 拓扑差集：前置 `traceID` 路由与 CMDB 求差，未入档活跃边 72h 补齐|
|18#3|Hubble 公网边：白名单外 SaaS 或非复制跨 AZ 同步流 >5% 标高危耦合收口|
|18#4|弱依赖超时上限：超时 ≤50 ms(禁 30 s)，慢悬挂占池 >50% 收紧或迁 Outbox|
|18#5|灰度黑洞测试：月度 1% 5 s+1% 503，核心 5xx 增 ≥0.05% 或 P99 ≥60 ms 撤认证|
|18#6|LB 探针 Fail-Open：`/healthz` 剥离共享 DB/配置深探测，入口 LB 开启 Fail-Open|
|18#7|LKG 落盘防过期：磁盘 LKG + TTL ≥24h `serve_stale` + 冷启读本地缺一不可|
|18#8|CoreDNS RFC 8767：配 `serve_stale 24h`(含 `#5131/#8070/#8411`)，断上游 10m 100%|
|18#9|Envoy xDS 监控：`connected_state==0` >3m 或滞后 >5m 告警，查 `#9856` 死锁|
|18#10|熔断与退避审核：审 `circuit_breakers` 与 Jittered Backoff，无界或固定重试禁入|
|18#11|3 AZ 静态预置：存活 ≥100%(冗余 +50.0%)，季演整 AZ 黑洞零扩容、核心零 5xx|
|18#12|告警状态页隔离：不依赖主群/主区 IAM，半年演练告警 ≤2m、状态页 ≤10m|
|19#1|外部探活定性：单 AZ 5xx >5% 走单区切，≥2 AZ 或控面失败 ≥3m 启整区撤离|
|19#2|单 AZ Zonal Shift：ALB/NLB/EKS 启 Zonal Shift(初 3h)，5m 验余区水位 <80%|
|19#3|目标区 STS 独立：强制目标区 STS 端点，验 `get-caller-identity` 200 且 <2 s|
|19#4|目标区 ODCR 预留：Targeted ODCR 须 `active`，可用 <90% 先启 Tier-2 降级|
|19#5|跨区复制 RPO：Aurora <1,000 ms 放行，>5,000 ms 记位点补偿不死等|
|19#6|ARC Region Switch：演练 `graceful`、失联 `ungraceful`，关键路径 ≤15.0m|
|19#7|Aurora 独立切换：备库区发起，非计划加 `--allow-data-loss`，可写就绪 ≤60 s|
|19#8|ARC 路由开关：先确目标区 `On` 再关主区，2m 内主区入口 QPS 降 >90%|
|19#9|DNS 与 Anycast：Global Accelerator 拨 0%，超 180 s 仍 >10% 残流断主区长连|
|19#10|备区缓存放量：<80%(4×)维持降级，<50%(10×)限读 50%+Singleflight，≥90% 全开|
|19#11|安全回切四校验机制：追平 15m <1 s → 主控 STS 60m 零错 → 缓存 ≥85% → `switchover`|
|19#12|成本与 90 天切换：核 20–30 TB 专线拐点，90 天 ≥1 次切换，超标 20% 整改|
|20#1|冷启 CPM 复算：CPM >SLA 85% 或预热 >85% 拆 Slack=0 耦合边或 Step-0 预热|
|20#2|CI Kahn/Tarjan：`len(sccs)>0` 或阻塞 >0 阻断合入，反向边降级本地缓冲|
|20#3|Webhook 防自锁：`Fail` 未排控制面与自身补选择器，Tier-0 内置离线清理脚本|
|20#4|根存储无循环：Vault/SPIRE 挂自身管控存储迁宿主 NVMe 或云盘断 `#46392`|
|20#5|Tier-0 离线鲜度：镜像落后 >1 版、根 CA <180 天或持有人 <$`t+1`$ 重建离线包|
|20#6|`etcd` 快照还原：滞后 >30m 或还原 >5m 修跨区正交备份并重测 `etcdutl`|
|20#7|供电与入口黑洞：核供电单，GSLB 权重 0%、BGP 撤销且渗入 ≤1% 再亮 `T0-NET`|
|20#8|Static Pod 日志：核控制面为 Static Pod 且日志非阻塞(防 `#22326`)，`crictl` 验起|
|20#9|本地探针验收：本机 `/healthz`/`vault status` 验收，超时 1.5× 查反向边或跳启动|
|20#10|冻结异步预热：缩异步消费至 0，命中 <85% 禁消费、预热连接 >70% 保在线读|
|20#11|5 步放量校验机制：10%→20%→40%→70%→100%，DB >85%(10,200)/P99 >150 ms 冻退|
|20#12|积压旁路收口：命中 >93% 后 15m TTL 剪枝、独立池回放(≤60m)，72h 写 CI|
|23#1|迁移带宽与回本：$`\rho>0.70`$ 或回本 >24 月卸载快照至从库并锁退服死线|
|23#2|源库限流与 CDC：源 P99 升 >15% 或日志留存 <$`2T_{\text{total}}`$ 降速转储|
|23#3|幂等防乱序写：旧快照覆盖新写或重放重复即阻断，补 LSN 条件写与死信|
|23#4|防环双向同步：现循环复制或切主栅栏 >5 s 补来源标签并压代理延迟 ≤2 s|
|23#5|全量快照对账：禁靠小样本跨不归点，快照/Merkle 差异 >0 冻结切流修复|
|23#6|旧读硬性保护与窗：PONR 后 72h 旧读 >0 清理，反向同步严控 ≤14 天防双活|
|23#7|DNS 粘性排查：提前 48h 调 TTL ≤60 s，6h 残流 >15% 滚动重启长连接池|
|23#8|eBPF 30 天画像：`hubble observe --to-ip` 叠 Flow Logs 清查无主活跃源|
|23#9|三轮黑洞预演：15m→1h→24h 快速拒绝(RST/503)，72h 零流验收不过中止|
|23#10|L4 控制面先摘：TF `removed`+下架监控 CMDB+IAM 审计吊销，下电误告=0|
|23#11|排空与 BGP 过境：排空节点并核跨区过境流量归零，软关机留 7 天冷停缓冲|
|23#12|800-88 销毁留证：KMS 7–30 天等待期毁密或物理碎盘，收齐五项凭证销号|

---

## 第 4 章 · 67 起公开一手案例与 22 组示意案例库

正文 `PLT-01..20, 23..24` 第 5 章共收录 89 个案例：32 起【公开事故】（35.96%）、1 起【公开事故·媒体报道】（1.12%）、13 起【厂商公告】（14.61%）、21 起【公开事件·审计报告】（23.60%）以及 22 组配套 `calc/NN.py` 的【示意】推演（24.72%）。其中公开事故与社区审计报告合计 53 起，占全书 59.6%。

需要明确双口径：Google Cloud 2025-06-12 Service Control 全球中断同时在 [PLT-18](./18-dependency-mapping-hidden-couplings.md)（5.1 隐蔽全局控制面依赖）与 [PLT-19](./19-cloud-provider-outage-evacuation.md)（5.3 同云跨区撤离失效）两篇错位引用[[1]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，因此按篇节计 67 篇次、按独立事件体系计 66 组独立事件或缺陷族。

![89个案例含67起公开一手来源，公开事故与审计报告占59.6%](assets/21-platform-runbook-index/fig-04.svg)

![六大根因模式覆盖全部67起公开案例，爆炸半径与漂移居首](assets/21-platform-runbook-index/fig-05.svg)

### 4.1 67 起公开一手案例按六大根因模式归类

下表类别简写对应：`事故`=【公开事故】（32）、`媒体`=【公开事故·媒体报道】（1）、`公告`=【厂商公告】（13）、`审计`=【公开事件·审计报告】（21）。

#### 爆炸半径失控（16 起，23.9%）

|篇节|类|案例与核心失效机制|
|---|---|---|
|[01·5.1](01-iac-state-blast-radius.md)|事故|DataTalks.Club(2026-02)：本地状态覆盖+`-auto-approve` 误删全栈与 RDS(24h)|
|[01·5.2](01-iac-state-blast-radius.md)|事故|Google Cloud GCVE/UniSuper(2024-05)：参数留空触发 1 年销毁，靠独立备份救回[[6]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)|
|[04·5.1](04-immutable-infra-image-factory.md)|媒体|Knight Capital SMARS(2012-08，SEC 3-15570)：漏布第 8 台雪花机 45m 损 4.6 亿美元|
|[07·5.1](07-gitops-at-scale.md)|审计|Argo CD v2.11 AppSet(2024-05)：多生成器报错批量误删(PR `#18781`)|
|[07·5.2](07-gitops-at-scale.md)|审计|Argo CD `#3473`/`#3484` 与 Flux `#3148`(2020)：空输出驱动全量 Prune 误删|
|[08·5.1](08-break-glass-emergency-delivery.md)|事故|Cloudflare(2025-11/12)：全球配置中断，落地 Fail Small 18 项备用通道|
|[09·5.2](09-multi-cluster-fleet-architecture.md)|事故|Datadog(2023-03)：绕过分波 `systemd v249` 补丁清空 5 区域 Cilium 路由|
|[10·5.1](10-k8s-fleet-upgrades-lifecycle.md)|事故|loveholidays(2019-03)：GKE 1.10→1.12 跨版原地升级大面积中断|
|[10·5.2](10-k8s-fleet-upgrades-lifecycle.md)|事故|Monzo(2017-10)：K8s/etcd 升级重配叠 Linkerd API 失配致支付中断|
|[12·5.1](12-internal-developer-platform-golden-paths.md)|事故|Fastly(2021-06-08)：单租户合法自助配置引爆潜伏缺陷致 85% 报错|
|[12·5.2](12-internal-developer-platform-golden-paths.md)|公告|Bitnami `#35164`、ingress-nginx `#12622` 与 Helm GHSA-93vf：目录退场断链|
|[12·5.3](12-internal-developer-platform-golden-paths.md)|公告|Backstage Scaffolder(CVE-2026-106501/GHSA-pwpw)：凭据暴露与策略绕过|
|[19·5.3](19-cloud-provider-outage-evacuation.md)|事故|Google Cloud Service Control(2025-06，复用)：空字段秒级复制波及同云多区|
|[23·5.3](23-large-scale-migration-decommissioning.md)|公告|Stack Overflow(2025-07)：近 15 年机房下架约 50 台机并全量碎盘护 PII|
|[24·5.4](24-stateful-workloads-k8s-operators-local-pv.md)|公告|CloudNativePG Fencing/维护窗：注解停写、PVC 复用与原地热更新免重启|
|[24·5.5](24-stateful-workloads-k8s-operators-local-pv.md)|公告|Strimzi `StrimziPodSet`：替代裸 StatefulSet 控序与暂停调谐阻断升级风暴|

#### 漂移与状态损毁（13 起，19.4%）

|篇节|类|案例与核心失效机制|
|---|---|---|
|[01·5.3](01-iac-state-blast-radius.md)|公告|Terraform v1.1.0/1.1.1(`#30199`)与 `#17599`：写空状态及删块绕过删保|
|[02·5.1](02-config-drift-reconciliation.md)|事故|CircleCI(2025-04)：IAM 越权改 WAF 致 1h33m 中断，靠漂移检测 79m 定位|
|[02·5.2](02-config-drift-reconciliation.md)|事故|GitLab.com(2023-07，`#15999`)：过期 Plan 撞三周漂移拟删 617 资源(201m)|
|[02·5.3](02-config-drift-reconciliation.md)|审计|OpenTofu `#3107` 与 Terraform `#33505`/`#34439`：退出码返 0 与纳管边界|
|[03·5.3](03-kubernetes-operators-crossplane.md)|审计|Crossplane v2 `#7943`：自引用 Usage 叠 Foreground 删除形成双向死锁|
|[04·5.2](04-immutable-infra-image-factory.md)|审计|Bottlerocket `#4135`/`#2589` 与 Brupop `#705`：序列化、迁盘满与机制冲突|
|[04·5.3](04-immutable-infra-image-factory.md)|审计|CentOS Linux 7 停服(2024-06)与 Karpenter `#1750`：外源退役与硬过期争议|
|[07·5.3](07-gitops-at-scale.md)|审计|Argo CD v3.4.3 `#28558`(2026-07，未合入)：重平衡后集群静默孤儿化|
|[08·5.3](08-break-glass-emergency-delivery.md)|审计|Argo CD `#25719`/`#5351` 与 Flux `#6168`：回滚遭覆写与 40 s 旧源竞态|
|[10·5.3](10-k8s-fleet-upgrades-lifecycle.md)|审计|K8s `#72320`/`#123428` 与 Helm `#7219`：坏 Pod 锁排空与旧 API 锁发布|
|[17·5.2](17-chaos-engineering-game-days.md)|审计|Chaos Mesh `#4827`/`#4829` 与 `#5306`/`#5307`：规则残留死锁与中止失效|
|[23·5.2](23-large-scale-migration-decommissioning.md)|公告|Stripe(2017/2024)：双写对账与 DocDB 1.5 PB 排序灌入+<2 s 版本门控切主|
|[24·5.3](24-stateful-workloads-k8s-operators-local-pv.md)|公告|K8s KEP-2268 与 v1.32 PVC 保留策略：`out-of-service` 破除永久 Terminating|

#### 控制面自依赖（11 起，16.4%）

|篇节|类|案例与核心失效机制|
|---|---|---|
|[05·5.1](05-cicd-pipeline-resilience.md)|事故|AWS US-EAST-1(2021-12-07)：内部网络拥塞致盲监控并反锁内部部署修复系统|
|[05·5.2](05-cicd-pipeline-resilience.md)|事故|Meta(2021-10-04)：骨干网撤销 BGP/DNS，锁死主用、带外与内部工具|
|[05·5.3](05-cicd-pipeline-resilience.md)|事故|GitHub Actions(2026-08/11)：外部 SaaS CI 中断阻塞全线发布与回滚|
|[06·5.1](06-artifact-registry-image-distribution.md)|事故|Docker Hub(2025-10-20，12h)：单区云中断拖垮公网镜像库，直连扩容停摆|
|[08·5.2](08-break-glass-emergency-delivery.md)|事故|Google Cloud(2019-06-02，`#19009`)：美东网络控制面退服令常规工具失灵|
|[18·5.1](18-dependency-mapping-hidden-couplings.md)|事故|Google Cloud Service Control(2025-06，复用)：同步全局策略并反锁状态页|
|[18·5.2](18-dependency-mapping-hidden-couplings.md)|事故|Cloudflare PDX-04(2023-11-02)：边缘静态稳定存活，控制面现单机房单点|
|[18·5.3](18-dependency-mapping-hidden-couplings.md)|审计|CoreDNS `#4309/#5131/#8070/#8411` 与 Envoy `#9856`：过期回退与 xDS 死锁|
|[19·5.1](19-cloud-provider-outage-evacuation.md)|事故|Google Cloud `europe-west9`(2023-04-25)：巴黎断电致 Spanner 失多数派与 IAM 中断|
|[19·5.2](19-cloud-provider-outage-evacuation.md)|事故|AWS Lambda(2023-06-13)：单单元扩容缺陷级联波及 STS、SAML 与控制台[[7]](https://aws.amazon.com/message/061323/)|
|[23·5.4](23-large-scale-migration-decommissioning.md)|事故|GitHub(2018-10)与 Slack(2021–2023)：43 s 断链切主双主分叉 vs 5m AZ 排空|

#### 多租户与 API 饱和（10 起，14.9%）

|篇节|类|案例与核心失效机制|
|---|---|---|
|[03·5.1](03-kubernetes-operators-crossplane.md)|审计|K8s `#105932`(2021)：Crossplane 700+ CRD 压垮 API OpenAPI 触发 GKE 修复[[8]](https://github.com/kubernetes/kubernetes/issues/105932)|
|[03·5.2](03-kubernetes-operators-crossplane.md)|审计|`provider-kubernetes` `#541`/`#543`(2026)：1,572 CRD 触发 2.8× 内存与 614 次风暴|
|[06·5.2](06-artifact-registry-image-distribution.md)|事故|Red Hat Quay.io(2020-05)：元数据层无连接上限引爆数万 MySQL 连接风暴|
|[06·5.3](06-artifact-registry-image-distribution.md)|审计|Spegel `#1159`/PR `#1227` 与 containerd `#6109`：陈旧 DHT 挂死与并发失控|
|[09·5.1](09-multi-cluster-fleet-architecture.md)|事故|OpenAI(2024-12-11，4h22m)：遥测按节点放大打垮控制面，20m DNS 缓存掩症状|
|[09·5.3](09-multi-cluster-fleet-architecture.md)|审计|Amazon VPC CNI `#3941`/`#3943`(2026)：缺连续 `/28` 触发 `ipamd` 5 s 重试风暴|
|[11·5.1](11-multi-tenancy-noisy-neighbors.md)|事故|Zalando(2025-02)：180 个 Skipper 副本压垮 etcd，改 Route Server ETag 根治|
|[11·5.2](11-multi-tenancy-noisy-neighbors.md)|审计|K8s APF `#109106`/`#109188` 与 `#98423`/`#133034`：座椅失真与大 LIST 90G OOM|
|[11·5.3](11-multi-tenancy-noisy-neighbors.md)|审计|K8s `#83107`(open)：`ephemeral-storage` 漏计已删打开句柄静默打满盘|
|[14·5.3](14-production-load-testing-shadowing.md)|审计|Envoy 流量镜像 `#26342`/`#24365`/`#31930`/`#48470`：Redis 崩服与流式背压|

#### 容量与配额枯竭（10 起，14.9%）

|篇节|类|案例与核心失效机制|
|---|---|---|
|[13·5.2](13-capacity-modeling-demand-forecast.md)|事故|Amazon Kinesis(2020-11-25)：常规扩容触及全互联 OS 线程上限致全区中断[[9]](https://aws.amazon.com/message/11201/)|
|[13·5.3](13-capacity-modeling-demand-forecast.md)|公告|Google Cloud/Pokémon GO(2016-07)：峰值超预测 50× 靠弹性与在线切 LB 顶住|
|[14·5.2](14-production-load-testing-shadowing.md)|公告|Stripe Envoy 压测与 Meta Kraken/Storm：生产回放与活流量排流探拐点|
|[15·5.1](15-cloud-quotas-capacity-exhaustion.md)|事故|Neon(2025-05)：2/3 子网 IP 耗尽，盲设 `WARM_IP_TARGET=1` 撞冷却死锁|
|[15·5.2](15-cloud-quotas-capacity-exhaustion.md)|事故|AWS `us-east-1`(2025-10)：控制面租约拥塞坍塌齐抛限流与容量不足|
|[15·5.3](15-cloud-quotas-capacity-exhaustion.md)|审计|Karpenter `#8936`/`#8686`/`#9616`：限流误伤 ODCR、模板泄漏与绕过回退|
|[16·5.1](16-cloud-finops-unit-economics.md)|公告|Grab(2023-07)：Kafka 跨区费占半壁，KIP-392 降跨区 25%(延迟 ≤500ms)[[10]](https://engineering.grab.com/zero-traffic-cost)|
|[16·5.2](16-cloud-finops-unit-economics.md)|事故|Grafana Loki(2024)：默认桶名碰撞致空 S3 桶 1,300 美元 403 账单|
|[16·5.3](16-cloud-finops-unit-economics.md)|审计|Cilium `#41022`/`#47960` 与 Calico `#10430`：就近路由降本反致断流|
|[23·5.1](23-large-scale-migration-decommissioning.md)|公告|Dropbox Magic Pocket(2013–2015)：逾 90% 约 500 PB 迁离 S3 叠 0.5 Tbps 双跑|

#### 冷启动与级联雪崩（7 起，10.4%）

|篇节|类|案例与核心失效机制|
|---|---|---|
|[13·5.1](13-capacity-modeling-demand-forecast.md)|事故|Slack(2021-01-04)：假期冷缓存叠 Transit Gateway 瓶颈与 CPU 误缩容|
|[14·5.1](14-production-load-testing-shadowing.md)|事故|Discord(2026-03-25，3h17m)：17% 语音断连触发邮箱拥塞与压测验证[[11]](https://discord.com/blog/behind-the-scenes-of-the-3-25-26-voice-outage)|
|[17·5.1](17-chaos-engineering-game-days.md)|事故|GitHub(2023-06，32m)：边缘活流量切流演练暴露备侧缺陷与 BGP 拖长[[12]](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)|
|[17·5.3](17-chaos-engineering-game-days.md)|公告|Wikimedia Switch_Datacenter 与 Google DiRT：半年无预告真实切换防腐烂|
|[20·5.1](20-regional-cold-start-bootstrap.md)|事故|AWS S3 US-EAST-1(2017-02-28)：多年未冷启子系统慢恢复反锁健康面板|
|[20·5.2](20-regional-cold-start-bootstrap.md)|事故|Slack(2022-02-22)：25% 空缓存触发 Vitess 放大与限流过早放宽二次过载|
|[20·5.3](20-regional-cold-start-bootstrap.md)|审计|Cilium `#46392`、Vault `#258`/`#736`、etcd `#22326`：SPIRE/Webhook/日志死锁|

### 4.2 全书 22 组定量示意推演速查表（`【示意】`）

|篇节|示意场景与 `calc/NN.py` 定量验证|
|---|---|
|[01·5.4](01-iac-state-blast-radius.md)|共享模块漂移 ForceNew：4 防线压年误删率 63.21%→0.045%|
|[02·5.4](02-config-drift-reconciliation.md)|安全组急救未回填回写：周/日检碰撞率与自动纠偏四象限|
|[03·5.4](03-kubernetes-operators-crossplane.md)|2,000 资源 1m 轮询叠误删 NS：83.33 req/s 与分级 Orphan|
|[04·5.4](04-immutable-infra-image-factory.md)|大促 200 台扩容外源抖动：全烘焙与 1,000 节点渐进波次|
|[05·5.4](05-cicd-pipeline-resilience.md)|混部 CI 叠直连公网 75m 阻塞：串联可用性与 20 依赖断网|
|[06·5.4](06-artifact-registry-image-distribution.md)|500 节点扩容叠 NAT 限流：中心超时 vs 区域缓存+P2P|
|[07·5.4](07-gitops-at-scale.md)|单仓网策扩散 200 群：全量同步 vs 三波次期望爆炸半径|
|[08·5.4](08-break-glass-emergency-delivery.md)|200 服务 Sev-1 破窗与 72h 遗忘：8m vs 66m 与回填碰撞|
|[09·5.4](09-multi-cluster-fleet-architecture.md)|`/16`+`/24` 锁 256 节点拆群：CIDR、Cell、N+1 与平台税|
|[10·5.4](10-k8s-fleet-upgrades-lifecycle.md)|10 群延迟 16 月跨版升级：500 节点排空、Surge 与扩展费|
|[11·5.4](11-multi-tenancy-noisy-neighbors.md)|30 节点 10 租户复合连带受波及：APF、内存超卖 OOM 与 L4 拐点|
|[12·5.4](12-internal-developer-platform-golden-paths.md)|200 服务浮动黄金路径中断：模板爆炸、逃生与 50% Toil|
|[13·5.4](13-capacity-modeling-demand-forecast.md)|大促漏算 1:3:5 扇出与硬配额：99% 库存与多 AZ 静态冗余|
|[14·5.4](14-production-load-testing-shadowing.md)|异步队列漏透传污染主表：三区排流、代理 CPU 与跨 AZ 费|
|[15·5.4](15-cloud-quotas-capacity-exhaustion.md)|单 AZ 故障叠 `WARM_ENI` 与 15 s 轮询：IP、读配额与多族回退|
|[16·5.4](16-cloud-finops-unit-economics.md)|硬砍 N+1 与盲开 S3 分层：跨 AZ 税、报童 SP 与对象拐点|
|[17·5.4](17-chaos-engineering-game-days.md)|3 层 RPC 注入叠监控自依赖：预算、80% 功效与 200ms 阈值|
|[18·5.4](18-dependency-mapping-hidden-couplings.md)|双活结算隐蔽依赖黑洞验证：串联可用性、慢悬挂与 3 AZ|
|[19·5.4](19-cloud-provider-outage-evacuation.md)|支付单区撤离：临阵 104.0m vs 温备 14.0m 与 20–30 TB 专线|
|[20·5.4](20-regional-cold-start-bootstrap.md)|全区失电反向边与全冷直开：Kahn 阻塞、54.0m CPM 与 5 步放量|
|[23·5.5](23-large-scale-migration-decommissioning.md)|500 TB 搬迁与长尾退服：$`\rho=0.90`$ 放大、25w→8w 清零与 6,080→0 误告|
|[24·5.6](24-stateful-workloads-k8s-operators-local-pv.md)|90 机/120 租户有状态池：5 副本压失多数派 14.3%→0.003%、四波次降 96.2% 与 14.8m FSR|

---

## 第 5 章 · 全书跨篇因果链与代表性故障解剖

把全书 67 起公开案例连成线，破坏力最广的平台大事故都沿着四条跨阶段因果链逐级放大。

![IaC误删与镜像拉取风暴沿控制面依赖链放大为全区瘫痪](assets/21-platform-runbook-index/fig-06.svg)

### 5.1 因果链 A：IaC 误删 → 漂移碰撞 → 交付自依赖卡死 → 离线破窗重建

起点常是未回填的带外急救或状态错配：三周漂移撞上重跑的过期流水线（GitLab `#15999` 计划列出 617 资源待销毁[[13]](https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999)），本地旧状态叠 `-auto-approve` 清空 VPC 与 RDS（DataTalks.Club[[2]](https://alexeyondata.substack.com/p/how-i-dropped-our-production-database)），或缺乏监测令 WAF 手改耗时 79 min 才定位（CircleCI[[14]](https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208)）。一旦 CI、Git 或 SSO 混部在同一故障域，就会陷入控制面自依赖，例如 Meta 2021 同步锁死主用、带外与内部工具[[3]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)，AWS 2021-12 阻塞内部部署[[4]](https://aws.amazon.com/message/12721/)。核心解法是物理正交的 Tier-0 离线破窗、S3 版本化秒级回滚与跨账号独立备份（`PLT-01/05/08`）。

### 5.2 因果链 B：镜像拉取风暴 → 子网 IP 耗尽 → 共享控制面坍塌 → 单区撤离

百节点突发扩容时，直连公网仓、无连接上限的自建库（Quay.io 数万连接打死 MySQL[[15]](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)）或陈旧 P2P DHT（Spegel PR `#1227`[[16]](https://github.com/spegel-org/spegel/pull/1227)）会令 Pod 持续重试。重试耗尽子网 IP（Neon 2/3 子网耗尽且 `WARM_IP_TARGET=1` 撞死锁[[17]](https://neon.com/blog/postmortem-delayed-start-compute-operations)），叠云控租约拥塞齐抛限流与容量不足（AWS 2025-10[[18]](https://aws.amazon.com/message/101925/)）。高频轮询继而压垮 API Server 与 etcd（OpenAI 2024-12[[19]](https://status.openai.com/incidents/ctrsv3lwd797)；Zalando 180 副本 Skipper[[20]](https://engineering.zalando.com/posts/2025/02/scaling-beyond-limits-harnessing-route-server-for-a-stable-cluster.html)）。止损靠区域缓存加 P2P、APF 隔离与 15 min 温备单区撤离（`PLT-06/09/15/19`）。

### 5.3 因果链 C：异常配置 → 多集群共因扩散 → 同云跨区失效

![异常配置跨区共因扩散须由四道闸门逐层截断](assets/21-platform-runbook-index/fig-07.svg)

全球同步分发让单条配置错误具备 100% 爆炸半径。Fastly 单条自助配置致 85% 全球网络报错[[21]](https://www.fastly.com/blog/summary-of-june-8-outage)；Argo CD AppSet 报错触发批量误删[[22]](https://github.com/argoproj/argo-cd/pull/18781)；Datadog 绕过通道的 OS 补丁清空 5 区域 Cilium 路由[[23]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。Cloudflare 两次配置中断倒逼其建成 Code Orange: Fail Small 体系[[24]](https://blog.cloudflare.com/18-november-2025-outage/)[[25]](https://blog.cloudflare.com/code-orange-fail-small-complete/)；Google Cloud 2025-06-12 Service Control 空字段秒级全球复制更划清同云容灾边界[[1]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。截断须串联四道闸门：闸门 1 静态锁定 SemVer/Digest 禁空 Prune；闸门 2 三波次（`1% → 10% → 100%`）且金丝雀浸泡 ≥60 min；闸门 3 数据面落盘 LKG 与 CoreDNS 24 h `serve_stale`；闸门 4 预置离线静态开关并为核心链路评估异云退路。

### 5.4 因果链 D：冷启动循环死锁 → 空缓存 20 倍回源 → 亚稳态恢复死循环

![冷启动反向依赖与空缓存直开会形成亚稳态恢复死锁](assets/21-platform-runbook-index/fig-08.svg)

稳态热缓存与存量令牌会掩盖反向依赖边。全区失电或多年未冷启子系统重启时（AWS S3 2017 大重启反锁健康面板[[5]](https://aws.amazon.com/message/41926/)），Tier-1 密钥库与 Webhook 反向互锁会卡死引导链。即便拉起应用，全冷直开入口令 95% 命中率迅速归 0%，源库负载立即放大 20x 远超 85% 红线；叠加超时重试与异步积压，系统被迫反复重启陷入亚稳态死循环。破环核心路径是 CI 固化 Kahn/Tarjan 无环校验、按 Tier 0→3 无环 DAG 拉起、冻结异步消费做热键预热，并以 5 步放量（`10% → 20% → 40% → 70% → 100%`）绑定自动校验平稳收口（`PLT-20`）。

---

## 第 6 章 · 本篇 12 项平台治理与演练索引 Runbook

以下 12 项治理检查用于将全书 288 项清单从纸面文档转化为自动校验与季度真演练体系。

![将288项清单落为自动校验与季度真演练才能守住MTTR](assets/21-platform-runbook-index/fig-09.svg)

- [ ] **1. 校验全书 288 项 Runbook、218 张图与链接**：运行 `python3 tools/check_book.py --all` 与 `LARK_FIGURE=~/.claude/skills/lark-figure/scripts/figure.py python3 tools/build_figures.py --check`；任一 ERROR、`STALE` 或死链即阻断。
- [ ] **2. 运行全书 32 条算术公式自检并刷新参数**：执行 `python3 tools/arith.py --selftest` 与 `python3 tools/arith.py run all`；未返回 `arith.py selftest OK (32 formulas + chapter runner)` 或季度评审用旧参数即暂停。
- [ ] **3. 核查核心 IaC 粒度、S3 条件锁与零 `-auto-approve`**：对照 `PLT-01`/02 审计根模块；单状态 >500 资源、存生产 `-auto-approve` 或核心域仍用周检(168 h)定 P1 当月清零。
- [ ] **4. 季度审计控制面自依赖，清零共享组件 $`m = 0`$**：对照 `PLT-05`/18 盘点 Git、CI、制品库、GitOps Hub、告警与状态页；任一组件与生产共群/共 VPC/共主区 IAM($`m\ge1`$)立项隔离。
- [ ] **5. 核验不可变镜像、零公网直连与 Tier-0 双写**：对照 `PLT-06`/12 扫描运行 Pod；生产出现 `:latest`、直连公网 >0% 或 Tier-0 仅单区存储 48 h 内整改。
- [ ] **6. 巡检 GitOps 防空 Prune、三波次与孤儿分片**：按 `PLT-07` 校验 `allowEmpty: false`、`preserveResourcesOnDeletion: true` 与 `count by (server)(argocd_cluster_info)!=1`；>5 群用 `AllAtOnce` 或存孤儿即修补。
- [ ] **7. 季演无预告 Break-Glass 离线回滚与带外告警**：按 `PLT-05 #12` 与 `PLT-08 #5` 模拟 SSO/Git/CI 失联实操回滚；纯执行 >2.0 min、带外告警 >60 s 或 24 h 未轮换回填 48 h 复测。
- [ ] **8. 月度审计多集群水位、版本到期与异常载荷 PDB**：对照 `PLT-09..11` 核单群节点、CIDR、扩展支持与 PDB；>2,000 节点、CIDR 达 70%、距扩展支持 <60 天或非特批 `allowed==0` PDB >0 排入整改。
- [ ] **9. 季度联合复盘容量、云配额与 FinOps 单位成本**：调用 `calc/13.py`/`15.py`/`16.py` 核 3 AZ 静态水位、子网 IP、跨 AZ 费与 SP；3 AZ >66.67%、空闲 IP <35%、跨 AZ >10% 或 S3 <512 KB 误开分层当季调优。
- [ ] **10. 大促前跑通染色生产压测与真实拐点回填**：按 `PLT-14` 过 60 s 染色探针零污染验收并三段加压回填容量基线；主表脏写、丢迭代 >0 或未回填不予放行。
- [ ] **11. 每 90 天实操真实区域切换与混沌零残留演练**：按 `PLT-17`/19 做中止开关负测并实操 Zonal Shift 或跨区 Switchover，机械验 `tc`/`iptables`/CRD 零残留；真效度 <6 分或 RTO 超标 20% 限 14 天复测。
- [ ] **12. CI 固化冷启动无环校验并年演区域归零引导**：接入 `PLT-20` Kahn/Tarjan 验环与 Webhook 自锁检查，每年实测 Tier 0→3 拉起与 5 步放量(10%→100%)；强连通分量 >0 阻断合入，新边 72 h 写回 CI。

---

## 第 7 章 · 延伸阅读


## 参考文献

以下精选全书五阶段代表性一手公开复盘与修复记录 25 条（均经 2026 年 12 月 HTTP 200 复验；完整 580 条正文引用见 `PLT-01..20, 23..24` 末章）。

[1] Google Cloud Service Health. Incident `ow5i3PPK96RduMcb1SsW`: Service Control Global Outage (2025-06-12) [https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)

[2] Alexey Grigorev (DataTalks.Club). How I Dropped Our Production Database and Now Pay 10% More for AWS (2026) [https://alexeyondata.substack.com/p/how-i-dropped-our-production-database](https://alexeyondata.substack.com/p/how-i-dropped-our-production-database)

[3] Santosh Janardhan (Meta). More details about the October 4 outage (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[4] AWS. Summary of the AWS Service Event in US-EAST-1 (2021-12-07) [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[5] AWS. Summary of the Amazon S3 Service Disruption in US-EAST-1 (2017-02-28) [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[6] Google Cloud. Sharing details on a recent incident impacting one of our customers (2024) [https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)

[7] AWS. Summary of the AWS Lambda Service Event in US-EAST-1 (2023-06-13) [https://aws.amazon.com/message/061323/](https://aws.amazon.com/message/061323/)

[8] Kubernetes Community. Issue #105932: High CPU Utilization in kube-apiserver when a large number of CRDs are created (2021) [https://github.com/kubernetes/kubernetes/issues/105932](https://github.com/kubernetes/kubernetes/issues/105932)

[9] AWS. Summary of the Amazon Kinesis Event in US-EAST-1 (2020-11-25) [https://aws.amazon.com/message/11201/](https://aws.amazon.com/message/11201/)

[10] Grab Engineering. Zero traffic cost for Kafka consumers (2023) [https://engineering.grab.com/zero-traffic-cost](https://engineering.grab.com/zero-traffic-cost)

[11] Discord Engineering. You've Got (Too Much) Mail: Behind the Scenes of the 3/25/26 Voice Outage (2026) [https://discord.com/blog/behind-the-scenes-of-the-3-25-26-voice-outage](https://discord.com/blog/behind-the-scenes-of-the-3-25-26-voice-outage)

[12] GitHub. GitHub Availability Report: June 2023 (2023) [https://github.blog/news-insights/company-news/github-availability-report-june-2023/](https://github.blog/news-insights/company-news/github-availability-report-june-2023/)

[13] GitLab Infrastructure. Incident Review #15999: Site-Wide Outage — Stale Terraform Pipeline (2023) [https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999](https://gitlab.com/gitlab-com/gl-infra/production/-/issues/15999)

[14] CircleCI. Post Incident Report: April 4, 2025 — CircleCI UI Loading & Build Triggering Issues (2025) [https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208](https://discuss.circleci.com/t/post-incident-report-april-4-2025-circleci-ui-loading-build-triggering-issues/53208)

[15] Red Hat. About the Quay.io Outage: Post Mortem (2020) [https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem](https://www.redhat.com/en/blog/about-the-quay.io-outage-post-mortem)

[16] Spegel Contributors. PR #1227: Race dials when making mirror requests (2026) [https://github.com/spegel-org/spegel/pull/1227](https://github.com/spegel-org/spegel/pull/1227)

[17] Neon. Post-Mortem: Delayed Start Compute Operations in AWS us-east-1 (2025) [https://neon.com/blog/postmortem-delayed-start-compute-operations](https://neon.com/blog/postmortem-delayed-start-compute-operations)

[18] AWS. Summary of the Amazon DynamoDB Service Disruption in US-EAST-1 (2025-10) [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

[19] OpenAI Status. API, ChatGPT & Sora December 11, 2024 Post-Mortem (2024) [https://status.openai.com/incidents/ctrsv3lwd797](https://status.openai.com/incidents/ctrsv3lwd797)

[20] Zalando Engineering. Scaling Beyond Limits: Harnessing Route Server for a Stable Cluster (2025) [https://engineering.zalando.com/posts/2025/02/scaling-beyond-limits-harnessing-route-server-for-a-stable-cluster.html](https://engineering.zalando.com/posts/2025/02/scaling-beyond-limits-harnessing-route-server-for-a-stable-cluster.html)

[21] Fastly. Summary of June 8 Outage (2021) [https://www.fastly.com/blog/summary-of-june-8-outage](https://www.fastly.com/blog/summary-of-june-8-outage)

[22] Argo Project. PR #18781: fix(appset): revert "keep reconciling even when params error occurred" (#18212) (2024) [https://github.com/argoproj/argo-cd/pull/18781](https://github.com/argoproj/argo-cd/pull/18781)

[23] Datadog. 2023-03-08 Multi-Region Infrastructure Connectivity Incident (2023) [https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)

[24] Cloudflare. Cloudflare outage on November 18, 2025 (2025) [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[25] Cloudflare. Code Orange: Fail Small is complete (2026) [https://blog.cloudflare.com/code-orange-fail-small-complete/](https://blog.cloudflare.com/code-orange-fail-small-complete/)

---

上一篇：[PLT-23｜混沌与冷启动｜计划内大规模迁移与退服工程：整机房搬迁、双写对账、僵尸流量清理与下线验收](./23-large-scale-migration-decommissioning.md) · [目录](./README.md) · 下一篇：[PLT-22｜索引｜平台工程可靠性算术速查：爆炸半径、镜像分发、容量冗余与冷启动公式](./22-platform-arithmetic.md)
