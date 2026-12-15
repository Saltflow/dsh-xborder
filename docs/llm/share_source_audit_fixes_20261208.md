# 股本取证五项审计修复交付（r11，2026-12-08）

> 文中 codex-jobs/ 及运行产物为本地证据，不随仓库发布；路径仅作追溯说明，非公共下载链接。

本记录只说明修复与验证，不代写独立架构审计文档。未 commit；未改估值公式、派息率计算、CLI 退出码或新增后台任务/OCR。前轮工作区改动保留。

## 1. 五项修复与反例

| 项目、位置 | 触发与结果 | 可见措辞 / JSON | 反例测试与影响范围 |
|---|---|---|---|
| 高1：`engine/xborder/payout_bridge.py:30` | 只选最新三个历史财年；任何一年缺证即拒绝，不再尝试旧窗口，无新增开关 | H01 写明校验年份、未退选旧窗口及停算；`requested_years`、`older_window_fallback=false`、`reason`、空 `series` | `test_latest_payout_window_never_rolls_back`：新增 FY2026 且最新窗口缺证时 H01 停算、无价格；完整三年通过。作用于保险 payout 校准；不修改经济公式 |
| 高2：`engine/xborder/share_documents.py:28`、`:60`；`share_source.py` 调用链 | 完成公告须有同发行人、唯一类别、实际完成日、成功配售数量、类别及总股本前后数；与翌日披露逐事件匹配。类别/数量/方向/唯一性不符返回 conflict | A02 写明无法唯一关联及缺少的证据；`official.completions` 保存原文、页码、URL/SHA、kind/before/after/delta、`matched_event_url` | `test_completion_requires_event_identity_not_publication_day` 覆盖错误类别、数量、缺项、重复、方向；`test_acquire_never_collects_unmatched_same_day_completion` 在完整 acquire 入口复现 A 配售＋同日 H 变动，确认不返回 collected |
| 中3：`engine/xborder/shares.py:23`、`:77` | 同观察期历史股数先辨识 gross/net/weighted_average；gross 比当前 issued，net 比当前 net；未知或加权平均只限制历史校验，真实同口径冲突仍拒绝 | 价格旁说明“未与当前净分母强行比较；仅限制该历史校验”；`bridge.historical_checks` 包含 scope/value/compared_value/status/source/period | `test_same_day_historical_basis_with_treasury`：已发行 91,507,138,699、库存100，当前净分母保留 91,507,138,599；gross/net 正常、未知、加权平均和真实冲突均覆盖，历史 EPS/BVPS 不回填 |
| 中4：`engine/xborder/share_bridge.py:26`、`share_live.py:10` | 回退时重新读取 `ah_share_receipts.csv`；此前自动取得的 official 不能当人工回执。原有技术失败、日期、身份、数值门槛继续适用 | `manual_official` / `manual_registry` 与 `automatic` 分开；回退价格旁明确“自动列表未取得，月末后股份变动未核实”；不复用自动成功的变动链声明 | `test_prior_automatic_never_becomes_manual`：只有旧自动结果无人工 CSV 时拒绝；有效人工回执技术失败时允许；冲突、新文件失败不允许。原有回退边界测试保留 |
| 中5：`engine/xborder/share_source.py:28`、`:31`、`:81` | 网络请求前后、每个数据块读取前后、每页 PDF 抽取前后及 PDF 语义解析前后检查预算；越界立即 technical，不继续解析后续页 | 自动 JSON `budget` 记录60秒、检查边界、非硬墙钟、不可中断单页及大小上限；A02 可见文案同样说明，超时原因不伪装成功 | `test_chunk_budget_stops_before_consuming_remaining_stream`：慢流第二块越界即停；`test_pdf_budget_checked_after_each_page`：第二页越界后第三页和后续语义解析不执行，未越界正常通过 |

反例均在 `tests/test_share_audit.py`；另调整 `tests/test_share_source.py` 对派息拒绝字段的断言。报告与面板沿用同一 A02/H01 披露对象。

## 2. 真实运行与冻结回归

证据目录 `E11 = codex-jobs/20261207-2045-xborder-logic-loop/evidence/r11-audit-fixes/`。
四只各用独立空缓存执行 `python -B -X utf8 -m xborder report <symbol> --refresh --verbose --out <report.md> --json <report.json>`，本次无外层重试。
精确命令、开始/结束时间、首次抓取时间、退出码、缓存和报告路径见 `E11/live-first/<symbol>/run.json`；约北京时间 2026-12-08 09:42 起运行。

| 证券 | low 买 / 卖 | base 买 / 卖 | high 买 / 卖 | 状态 |
|---|---:|---:|---:|---|
| 01339.HK（HKD） | 4.962151 / 6.759577 | 5.237047 / 7.152442 | 8.669040 / 12.132710 | 三情景出价，H01 use_calculated_payout 警告；仍披露 cfo/capex/dividends_paid 缺失 |
| 00728.HK（HKD） | 4.562347 / 7.745171 | 6.098637 / 10.828643 | 6.835225 / 13.360561 | 三情景出价，H01 use_original_currency_statements |
| 01088.HK（HKD） | 28.251649 / 38.213571 | 36.030407 / 48.586649 | 51.747637 / 69.427740 | 三情景出价，H 股增加177,000,000的完成公告与翌日披露成功关联 |
| 600036.SS（CNY） | 19.823727 / 35.305795 | 38.576787 / 69.332418 | 79.358752 / 144.966004 | 三情景出价，无 H01 |

- 表中为六位小数展示，完整精度和隐含折现率见 `delivery.json` 及各 `report.json`；四只退出码均0、automatic、人工回退0次，未冒充发生过真实故障回退。
- 01088 完成公告原件 `2026120102076.pdf` p.2：H 股 3,377,482,000→3,554,482,000，A 股18,311,952,304不变，总额21,689,434,304→21,866,434,304。与 `2026120102178.pdf` 翌日披露逐项相符；原件/请求/SHA 已保存并核对。
- 四份 r10 冻结输入在禁止网络情况下重算，完整 `valuations` 全部逐值相等。实测期间源码未变，被测副本与交付源码哈希一致，见 `delivery.json` 与 `live-first/source_check.json`。
- 实时买卖价：01339、01088、600036 与 r10 不变；00728 high 小幅变化，low/base 不变。刷新输入 `issue_price_fin` 为3.74，r10为3.7315；隔离实验只恢复此输入，六个买卖价全部恢复，见 `00728-input-attribution.json`。该实验是合成反事实，不是新市场观测。
- 不声称实时完整估值对象不变：当前报价及现价相关折现率等字段会刷新。冻结回归与实时刷新分别记录。

## 3. 检查与行数

- `.tmp` 原目录不可用，沿用字节相同的隔离副本运行：`npm run check`、`npm test`、`npm run pack:check` 均退出0。
- Python **1533 passed**（68条依赖弃用警告），Node **127 passed**；定向测试 **130 passed**。日志在 `all-*.log`、`focused-focused.log`，命令与源码哈希在相应 `*-verification.json`。
- `audit.py` 退出0，核对冻结回归、四只实际状态、采用的月报/翌日披露/完成公告原件哈希及源码一致性。`disclosure-render.html` 是实际 client 组件渲染，非已安装 DSH 现场验收。
- 以下相对本轮 `baseline.json`，不将前轮已有改动重新计入；生成 JSON/PDF/日志不计入手写代码行数。

| 文件 | 新增 | 删除 |
|---|---:|---:|
| engine/xborder/payout_bridge.py | 5 | 15 |
| engine/xborder/share_bridge.py | 14 | 9 |
| engine/xborder/share_documents.py | 53 | 0 |
| engine/xborder/share_live.py | 9 | 2 |
| engine/xborder/share_source.py | 42 | 12 |
| engine/xborder/shares.py | 35 | 5 |
| tests/test_share_audit.py | 170 | 0 |
| tests/test_share_source.py | 1 | 1 |
| **源码与测试合计** | **329** | **44** |

验证脚本另229行，均复用并调整前轮：verify.py 43、run_reports.py 78、render_evidence.mjs 33、audit.py 75；本交付记录另计。

## 4. 剩余限制

- 60秒是可检查边界上的预算，不是硬墙钟保证。单次同步网络调用及单页 `extract_text()` 无法强制中断；返回边界检查发现超时即停。文件限制12MB、30页，不把这些限制说成绝对CPU耗时上限。
- 完成公告解析目前限于可明确核对的英文配售完成叙述；其他格式、类别或多事件歧义保守拒绝，不按同日发布假定成功关联。
- 非零库存测试仍为合成样本；本轮四只真实库存均0。公告列表不能覆盖月末时仍拒绝，未新增自动翻页、公司官网备用定位或 OCR。
- 人工回退不能证明自动公告列表完整，已在相关价格旁明示月末后变动未核实；不是自动链核验成功。
- 本轮修改路径已核对五要素与价格清除行为；未触及的模块不宣称完成运行验收。独立架构审计文档由审计会话另行处理。停止等待用户验收。
