# SRE-Platform

平台工程与云交付 SRE 专著：面向 IaC 状态与漂移、CI/CD 与控制面自依赖、多集群多租户平台、容量压测与 FinOps、混沌工程与区域冷启动的机制拆解、可复算算术、公开案例与值班 Runbook。全书 22 篇（20 篇正文 + 2 篇索引卷），约 94.4 万字符、200 张配图、264 项 Runbook 检查、60 篇次公开一手案例（31 起公开事故、1 起公开事故·媒体报道、7 则厂商公告、21 起公开事件·审计报告，按独立事件计 59 组）与 20 组机制示意推演。

正文在 [`book/`](book/README.md)，从总览 PLT-00 读起。在线阅读：<https://zyaochen.github.io/sre-platform/>，推送到 `main` 后自动发布；本地预览：`pip install -r docs-site/requirements.txt && mkdocs serve`。

## 目录结构

| 路径 | 内容 |
|---|---|
| `book/README.md` | PLT-00 总览：地图、篇目与阅读路径 |
| `book/NN-slug.md` | 第 NN 篇正文，文件名编号与标题里的 `PLT-NN` 一致 |
| `book/assets/NN-slug/fig-KK.svg` | 配图 SVG，提交在仓库中，直接可用 |
| `figures/NN-slug/KK.json` | 配图 spec：一句判断标题、要素、数字与来源，版式由排版引擎生成 |
| `calc/NN.py` | 各篇正文对应的纯标准库可复算脚本（20 篇正文各 1 份），改动正文算例同步改脚本 |
| `tools/arith.py` | 汇总全书五组 28 个公式子命令与 `run NN` 章节脚本入口（对应 PLT-22） |
| `book.json` | 篇号前缀、阶段名与门禁阈值 |
| `tools/check_book.py` | 全书门禁：标题格式、引用与参考文献一一对应、配图标题对账、Runbook 清单、篇幅与禁用词 |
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
