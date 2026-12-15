# r7：01339 保险派息依据补接与真实验收

> 文中 codex-jobs/ 及运行产物为本地证据，不随仓库发布；路径仅作追溯说明，非公共下载链接。

日期：2026-12-07；范围：仅保险 profile、H01 因 payout 缺失停算、且 r6 A/H 身份及股数桥接已通过的实时加载路径。
结果：01339 已输出三情景买卖价与隐含折现率；H01 降为警告。00728、01088、600036 的完整 valuation 对象与 r6 逐值相同。
证据根目录：`codex-jobs/20261207-2045-xborder-logic-loop/evidence/r7-payout/`，下称 E7。
最终实跑采用 E7/accepted-live；该目录名仅用于区分运行批次，本交付仍待用户验收。

## 1. 五次分配的官方证据

以下金额均为税前、每股人民币权益；H 股默认以港币结算，换汇不改变人民币 DPS/EPS。
所有事件的 A 股记录均须在实时 `RPT_SHAREBONUS_DET` 中为“实施分配”，并与官方 H 股事件逐项匹配。

| 财年／事件 | CNY/股 | H 股 HKD/股 | 批准日 | H 除净日／记录日／派发日 | 官方表格及页码（E7） |
|---|---:|---:|---|---|---|
| 2023 末期 | 0.156 | 0.17097314 | 2024-06-28 | 2024-07-05／07-14／08-09 | `2023-final.pdf` 第1页 |
| 2024 中期 | 0.063 | 0.06816913 | 2024-11-26 | 2024-11-29／12-08／2025-01-10 | `2024-interim.pdf` 第1页 |
| 2024 末期 | 0.117 | 0.12814335 | 2025-06-27 | 2025-07-04／07-13／08-08 | `2024-final.pdf` 第1页 |
| 2025 中期 | 0.075 | 0.08220241 | 2025-10-30 | 2025-11-04／11-11／12-12 | `2025-interim.pdf` 第1页 |
| 2025 末期 | 0.145 | 0.16674765 | 2026-06-25 | 2026-07-02／07-09／07-31 | `2025-final-june25.pdf` 第1页 |

- 指定的两份公告均已取得：[6月4日表格](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0604/2026060400953.pdf)、[6月25日更新](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0625/2026062501680.pdf)。前者正文公告日期为6月5日，网站发布日为6月4日；两日期均保留，前者当时尚未给出港币金额。
- [6月25日股东会决议](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0625/2026062501590.pdf)第1、3页核实批准、税前金额、港币结算与汇率；沪深港通人民币结算说明单独保留。
- [2025年 H 股财报](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0428/2026042800674.pdf) PDF第248页逐项列出前四次已分配股息，明确2025中期与2024末期的实际派发日；[2026年 H 股中报](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0923/2026092300316.pdf) PDF第108页列出2025末期分配。附注中的 distributions/paid 按其会计语义保存，不宣称核对了每个股东的银行到账。
- 官方年度总额核对页：`2025-dividend-review.pdf` PDF第88页；其中2025末期在该文件发布时尚属建议，必须联合后续批准、实施记录使用，不能单独视为已实施。
- 独立总股本及年度无变动证据：`2023-hk-shares-review.pdf` 第132页、`2024-dividend-review.pdf` 第100页、`2025-hk-dividend-review.pdf` 第127页，分别覆盖2023、2024、2025年度，均为44,223,990,583股。
- 每份 PDF 的 URL、请求起止时间、HTTP状态、SHA256、响应路径保存在同名 `.pdf.request.json`；原文分页面保存在 `.pages.json`。中文字体映射有缺失的两页另保存 PNG 并人工核对数字。
- 五个事件无缺件。仅定点核对分红和股本页，原件完整留存；运行时不抓公告全文、不让模型重读报告。

## 2. 计算与消费链

| 财年 | 合计 DPS（CNY） | 保留的 H 股基本 EPS（CNY） | 计算 payout |
|---|---:|---:|---:|
| 2023 | 0.156 | 0.50 | 0.3120000000000000 |
| 2024 | 0.180 | 0.95 | 0.1894736842105263 |
| 2025 | 0.220 | 1.04 | 0.2115384615384615 |

A 股基本 EPS 为0.51／0.97／1.05，未用于替换 H 股历史；计算使用同发行人、同财年、同 CNY 的原 H 股 EPS。
交叉核对使用原 H 股归母利润／独立官方总股本；容差为基本EPS两位小数的半个舍入单位0.005，加归母利润百万元披露的半单位误差／股数。这是核验政策，不是公司披露的容差（`engine/xborder/payout_bridge.py:120`）。
只向合格年度写入 `FiscalYear.payout` 及来源；不写入历史 DPS、现金流、EPS、BVPS或其他三表数值（`engine/xborder/payout_bridge.py:173`）。
原保险分支继续用三年合格计算序列的中位数校准 base，low/high 沿用既有情景规则；不是在证据缺失时用历史中位数兜底（`engine/xborder/valuation.py:225`）。
数据读取复用现有 Cache 的24小时规则；过期或刷新失败不沿用旧资料。固定官方历史回执不是当天股息观测，原公告日期与本次抓取时间分别保留（`engine/xborder/payout_bridge.py:140`）。
`engine/data/manual/ah_payout_receipts.csv` 保存发行人、五个事件、完整原文证据、股本及年度总额；已通过既有 `engine/data/manual/*.csv` 打包范围，无包清单修改。

## 3. 拒绝边界与可见披露

- 实时入口在港股历史构造完毕、进入仓库缓存之前调用补接；profile 非 insurance、已有 payout 或无对应 H01 时不触发（`engine/xborder/repository.py:515`、`engine/xborder/payout_bridge.py:173`）。
- 缺记录、未实施、重复中期/同次分配、归属不明、币种冲突、EPS非正、比率不在[0,1.5]、不足三个连续完整财年、身份不符、来源失败、过期、官方金额/股本/汇率冲突，整组拒绝，不挑选剩余年份凑数（`engine/xborder/payout_bridge.py:30`）。
- 三个完整财年之外的记录保留于原始响应，不把2026中期并入2025全年。事件集与官方年度总额共同核验，重复事件拒绝，不重复计息。
- 正常 H01：`severity=warning`、`action=use_calculated_payout`、`status=partial_calculated_payout`；失败保持 `pause_valuation`，具体原因与 trigger 可见。股数证据未过不误标为网络失败。
- 价格旁说明采用 A 股已实施分红计算 DPS/EPS、不是公司直接披露 payout；报告、面板和JSON同义（`engine/xborder/report.py:2438`、`client.js:4418`、`engine/xborder/providers/hk_statements.py:79`）。
- JSON保留原输入、替代序列、年度、每股金额、EPS、来源、日期、SHA、页码、身份、政策、影响范围；展开区显示完整证据（`engine/xborder/payout_bridge.py:199`）。
- `cfo/capex/dividends_paid` 仍缺失且继续披露；不声称补齐现金流三表。失败时不保留旧买卖价、中枢或隐含折现率，不输出默认40%派息率。

## 4. 真实运行与回归

最终命令模式：`python -B -X utf8 -m xborder report <symbol> --refresh --verbose --out <report.md> --json <report.json>`。
四只各用新建空缓存，`XBORDER_CACHE_DIR=E7/accepted-live/<symbol>/cache`；逐条完整命令、UTC时间、退出码及文件哈希见各目录 `run.json`，汇总见 `accepted-live/runs.json`。
报价日均为2026-12-07；以下是本轮真实报告数值，不是人工示例；买卖价单位 HKD。

| 01339 情景 | 买价 | 卖价 | 隐含折现率 |
|---|---:|---:|---:|
| low | 4.962151187599426 | 6.759577266180274 | 0.06914306452108580 |
| base | 5.237047300870040 | 7.152441934559919 | 0.07281734629950734 |
| high | 8.669040358214271 | 12.132709645020759 | 0.10744173320849772 |

四只退出码均为0；01339实际仍走 `insurance`，状态 `ok`，H01为上述警告，无暂停估值项。
00728／01088／600036 与 `r6-shares/final-live-v2` 的完整 `valuations` 对象相同，涵盖三个情景全部价格、折现率及相关字段，非仅四舍五入后相同。
01339历史字段除 payout/来源外不变；来源回执的 `retrieved_at` 随真实刷新更新，核对时仅排除此抓取时间，未排除内容哈希或原始财务字段。
完整逐值、历史字段及源码哈希断言见 `audit_delivery.py` 和 `delivery.json`；实际 client.js 组件以最终JSON生成 `disclosure-render.html`，这是组件渲染证据，不是已安装 DSH 的现场UI验收。

## 5. 验证、文件范围与边界

隔离副本执行 `npm run check`、`npm test`、`npm run pack:check`，均 exit 0；Python 1472通过、60条既有弃用警告，Node 127通过。原工作目录的 `.tmp` 未用于测试。
测试覆盖拒绝分支、显式零分配、旧价格清除、JSON/报告/面板、实际 repository 加载入口及原HK股数边界；来源哈希与被测副本一致，实跑期间源码未变化。
原失败证据保留：首轮缩进错误、首次真实报告入口未接入、US测试仓库兼容错误均有日志；之后修复并重新验证，不把早期结果冒充最终通过。
不实施 A7：旧r6快照离线回放仍因缺 payout 停算，未自动抓新证据或迁移旧报告。未改 CLI 退出码，未 commit，未新增付费源、后台刷新或交易。

| 文件（相对包根；相对 r6 增量） | 新增／删除行 |
|---|---:|
| `engine/xborder/payout_bridge.py` | +212 / -0 |
| `engine/data/manual/ah_payout_receipts.csv` | +2 / -0 |
| `engine/xborder/repository.py` | +3 / -0 |
| `engine/xborder/providers/hk_statements.py` | +3 / -2 |
| `engine/xborder/caveats.py` | +1 / -1 |
| `engine/xborder/valuation.py` | +8 / -0 |
| `engine/xborder/model_versions.py` | +1 / -1 |
| `engine/xborder/report.py` | +3 / -0 |
| `client.js` | +9 / -5 |
| `tests/test_payout_bridge.py` | +192 / -0 |
| `tests/test_versions_hurdles.py` | +1 / -1 |
| `tests/workbench.test.mjs` | +21 / -0 |

源码、测试及打包回执合计 +456/-10；E7证据脚本339行（其中验证/实跑/渲染脚本154行为沿用r6并调整路径），本文行数另列交付消息。机器生成的原文、JSON、缓存及PDF不混入手写代码行数。
本次触及链路的静默兜底检查：合格替代有触发、可见措辞、JSON、原因、来源/日期、测试和影响范围；不合格时拒绝。剩余边界为三表现金流缺项、仅有01339定点回执、A7未实现及未做安装态UI验收。
