# A02 / A03 / A05 / A06 修复与验收

日期：2026-12-01。基线：`5c0a2f3`；权威根：`packages/xborder`。未 commit。
任务原文存在乱码，先按 grilling 核对唯一阻塞对比的问题：第一家公司名称；未收到回答，按已说明的推荐选择中国海油，其余为神华、美的、招行。

## 行为与范围

| 项 | 触发与处理 | JSON / 可见披露 | 不允许继续的边界 |
|---|---|---|---|
| A02 | 当前股数缺失/解析无效时不再写入年报股数；取报价日以前、未标异常的有日期期末股数。无可用股数则拒绝 | `current_shares` 保留原输入，`valuation_shares` 为采用值；`caveats` 给原值、替代值、期末日期、来源、原因及影响；措辞“使用 YYYY-MM-DD 期末股本，未核实至报价日” | 无有效股数暂停每股估价、市值和当前PE/PB，不再由利润/EPS反推股数；历史年度事实保留为历史数据 |
| A03 | 非金融公司缺现金余额时拒绝股权估值；已观察到的零现金仍为零 | `A03/pause_valuation`，股权估值与净债务不可用；statement 旧接口显式 `available_cash_fin` 输入可用，标 `assume_cash/assumed`，来源“用户输入（假设）”，日期为本次输入日 | 未传假设不得补零；银行/保险 DPS 路径不需要企业净债务，不因该字段不适用被拒绝 |
| A05 | 没有相邻可信年度股数变化时返回 None；不跨缺年计算年度变化 | `fixed.buyback=null`、`diagnostics.share_change_observed=null`；`A05/assume_no_share_change` 将模型零变化独立标为“XBorder 股数缺失政策 v1（假设）”，日期2026-12-01 | 不得将该政策称为观测到“无回购”；真实观测为零不触发缺失政策 |
| A06 | 仅合计已取得年度；真实零保留0，全缺为null | `capital_allocation.coverage` 逐指标给参与/缺失年份、覆盖率、complete/partial/missing；`A06` 措辞“已取得年度合计”；报告表后与面板顶部共用 caveats | 分红、回购、FCF 任一覆盖不全，净支付比率为空，不将不同期间合计相除 |

`caveats` 均携带中文 `user_text`、`reason`、`source`、`as_of`、`original_input`、`replacement_input`、`affected`、`action/status`。无法核实的来源/日期明说未知。
东方财富原名为 current_shares 的年度来源增加 `shares_as_of`，结果明确标期末股本；其他现存来源提供当前股数字段但没有日期时标“观察日期未知，未核实至报价日”，不捏造报价日观察证据。此项不代表完成了所有来源的股本时点审计。

影响入口：普通研究、data JSON、底层估值、工作台旧快照、敏感性、报告、面板。统一股数用于专用模型、市场价值及当前PE/PB。财务累计指标仍使用原七年窗口，缺少整年也计入覆盖率分母。
拒绝时清空 valuations、敏感性、热力图、交叉估值及模型场景；JSON 不输出 central 参考价，报告不列估值中枢表中的旧参考价。实际市场报价及明确的历史事实不当作模型估价删除。
工作台缺关键事实时返回拒绝结果；本次未新增现金假设 UI。既有 statement 底层/CLI 全局现金假设路径保留并披露；不扩展到其他行业模型。
模型版本指纹新增 history 依赖，避免资本配置披露变化却仍复用旧版本。

## 修复前后影响（真实旧资料、同输入离线重算）

比较方式：将基线引擎从 Git archive 解出到包内 `.tmp/a02-baseline`，与工作区引擎分别恢复同一份快照/同一缓存，重建 assumptions、driver model、evaluate 及 capital_allocation。没有拿不同版本旧报告中保存的估值直接比较。
价格为基准情景 7% 买入门槛对应价，单位人民币元；不是当前报价或投资建议。

| 公司 / 证券 | 输入报价日 | 基线价格 | 修复后价格 | 其他变化 |
|---|---|---:|---:|---|
| 中国海油 600938.SS | 2026-11-17 | 26.0061998309 | 26.0061998309 | 净支付比率71.0626% → 空；回购资料0/7年，明确列出缺失年份 |
| 中国神华 601088.SS | 2026-11-20 | 暂停 | 暂停 | 原因仍为缺少有来源的煤炭储量/业务现金与尾值分拆；净支付比率95.6882% → 空，回购0/7年 |
| 美的集团 000333.SZ | 2026-11-20 | 121.9062058909 | 121.9062058909 | 净支付比率48.1000% → 空；回购0/7年 |
| 招商银行 600036.SS | 2026-11-20 | 暂停 | 暂停 | 原因仍为缓存缺正权益；股数变化0 → 未知；资本配置各项0/7年，合计空 |

四例中没有新增“有价→暂停”。故障注入则证明：移除所有有效股数、或移除非金融公司现金后，原有正常估值会被清空，并在 JSON/报告/面板披露拒绝。
神华、美的、中国海油的 CFO、Capex、FCF、分红均覆盖2019—2025年7/7，合计数值不变；回购均缺2019—2025年。这不是当前公司实际回购为零的结论。

可复核本地输入：

- 神华、美的：`.tmp/business-acceptance/runtime/601088-report.json`、`000333-report.json` 的 workbench recipe snapshot。
- 招行：`.tmp/business-acceptance/runtime/cache`，ResearchRepository offline 加载。
- 中国海油：`.tmp/business-acceptance/nuclear/cache`，Eastmoney/Yahoo 来源、抓取日期与hash留在缓存元数据；未联网拉取年报。
- 比较脚本与原始结果：`.tmp/a02-impact.py`、`.tmp/a02-before.json`、`.tmp/a02-after.json`。临时基线和缓存不纳入打包/提交。

## 验收与限制

- `tests/test_input_caveats.py`：期末替代、股数全缺/标异常、原价格清空与旧快照拒绝；现金未知/真实零/金融不适用/显式用户假设；股数变化未知与观测零；部分、全缺、真实零及整年缺口。
- `tests/workbench.test.mjs` 新增 A02/A03/A05/A06 实际 Python JSON → host → 面板文案、来源日期、无旧参考价验证。既有报告/打印及旧结果清理测试保留。
- 正常算术测试补明确合成现金余额；旧“未知股数变化必须为0”断言改为None。没有通过弱化拒绝规则维持旧测试。
- 全量 Python：1171 passed，60条现存 BeautifulSoup/lxml deprecation warnings；使用包内 `.venv`、独立 `.tmp/pytest-a02-delivery-final`。
- 全量 Node：97 passed；`npm run check`、`npm run pack:check` 通过（monorepo入口，npm缓存设包内）。
- **标准 `npm test` 未通过**：固定 `.tmp/pytest` 在既存目录清理时 `PermissionError/WinError 5`；最近标准运行1034 passed、136 errors，Node阶段未执行。没有改ACL、测试入口或伪装成标准命令通过；上述Python/Node成功来自独立完整运行。日志 `.tmp/a02-npm-test.log` 保留。
- 未做真实桌面/UI人工验收；Node为组件/宿主测试。四股为旧资料重算，不是最新真实资料验收。
- 静默兜底复查：本次四项及受影响的股数、当前PE/PB、净支付比率、拒绝后旧参考价链路已按上述测试检查。审计中未触及的 A07—A10、B/D 项仍待处理，不宣称全库零静默兜底。
