# SRE-Platform

平台工程与云交付 SRE 专著：面向 IaC 状态与漂移、CI/CD 与控制面自依赖、多集群多租户与有状态平台、容量压测与 FinOps、混沌工程、区域冷启动与大规模迁移退服的机制拆解、可复算算术、公开案例与值班 Runbook。全书 24 篇（22 篇正文 + 2 篇索引卷），约 99.0 万字符、218 张配图、288 项 Runbook 检查、67 篇次公开一手案例（32 起公开事故、1 起公开事故·媒体报道、13 则厂商公告、21 起公开事件·审计报告，按独立事件计 66 组）与 22 组机制示意推演。

正文在 [`book/`](book/README.md)，从总览 PLT-00 读起。在线阅读：<https://zyaochen.github.io/sre-platform/>，推送到 `main` 后自动发布；本地预览：`pip install -r docs-site/requirements.txt && mkdocs serve`。

交互游乐场：<https://zyaochen.github.io/sre-platform/playground/>，纯浏览器绘制的手绘风格交互演示，共 9 个交互模块与 9 枚通关徽章：覆盖错误预算与不可变回滚、镜像拉取风暴 P2P、IaC 爆炸半径隔离、串行级联 SLA、容量三类构成、云承诺与 Spot 阶梯、双写迁移 90/10、平台时间剧场，以及 PLT-24/23 有状态 Local PV 与长尾迁移前沿实验台；附单幅图存图、深浅色手账与分享链接直达具体实验。

## 目录结构

| 路径 | 内容 |
|---|---|
| `book/README.md` | PLT-00 总览：地图、篇目与阅读路径 |
| `book/NN-slug.md` | 第 NN 篇正文，文件名编号与标题里的 `PLT-NN` 一致 |
| `book/assets/NN-slug/fig-KK.svg` | 配图 SVG，提交在仓库中，直接可用 |
| `figures/NN-slug/KK.json` | 配图 spec：一句判断标题、要素、数字与来源，版式由排版引擎生成 |
| `calc/NN.py` | 各篇正文对应的纯标准库可复算脚本（22 篇正文各 1 份），改动正文算例同步改脚本 |
| `tools/arith.py` | 汇总全书五组 32 个公式子命令与 `run NN` 章节脚本入口（对应 PLT-22） |
| `book.json` | 篇号前缀、阶段名与校验机制阈值 |
| `tools/check_book.py` | 全书校验机制：标题格式、引用与参考文献一一对应、配图标题对账、Runbook 清单、篇幅与禁用词 |
| `tools/build_figures.py` | 从 spec 生成 SVG；`--check` 校验已提交的 SVG 是否与 spec 一致 |
| `mkdocs.yml`、`docs-site/` | 在线阅读站配置、构建钩子与锁定依赖 |

## 怎么检查

```bash
python3 -m unittest discover -s tools     # check_book 单测
python3 -m unittest discover -s docs-site # MkDocs 构建钩子单测
python3 tools/check_book.py --all         # 全部 Markdown 门禁检查
python3 tools/arith.py --selftest         # 全书算术速查自检
```

## 限制

- 事实只用公开来源；案例章节按五类标签区分信息源：`【公开事故】`（运营方一手复盘）、`【公开事故·媒体报道】`（媒体或监管公开文件）、`【厂商公告】`（厂商安全公告或官方工程实践）、`【公开事件·审计报告】`（社区 Issue/PR 或独立缺陷调查）、`【示意】`（按机制构造的推演，不出现具名组织）。
- 算例是理论模型与示意参数，不替代真实云配额核验与真实流量压测；正文与配图中的计算均由 `calc/NN.py` 与 `tools/arith.py` 可复算脚本产出。
- 公开云定价、配额默认值与开源控制器行为随版本与时间演变，文中均注明核对日期（2026 年 12 月）。
- 配图排版引擎不在本仓库里，渲染好的 SVG 已全部提交。

## 许可

[MIT](LICENSE)。正文引用的标准文档、论文与公开技术报告，版权归原作者所有。
