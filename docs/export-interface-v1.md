# XBorder 数据导出接口 v1

设计稿 · 2026-12-12 · 面向 XBorder CLI、计算引擎和契约测试的实现者

## 1. 目标与边界

一次导出绑定**一只上市证券、一次计算、一份生效配方**。机器先读 `xborder.export/1` 快照，再按需核对同包原始 JSON 和 Markdown。稳定字段以用户能看到的研究结果为上限。内部 bundle、图表和工作台结构可以演进，不整体复制进快照。未提交的改动、市场筛选、悬停、撤销等会话状态不导出，也不生成 PDF、图片或浏览器快照。

源码基线为本仓库 `main` 的 `5f3bc5b2fb4ed1bb0cddf2f1e6b5ee6e0c3edb63`，包和引擎均为 1.4.0。[现有 CLI](../engine/xborder/cli.py) 的 `report` 能生成两份原件，尚无 `export`。第 9 节的 REIT 样例来自已安装的 1.5.0，沿用 1.4 的 `xborder.export/1` 字段契约。仓库 1.4.0 尚无该报价备源修复，须实现或移植后才能复现相同的切换行为。

- **现行格式**以 TEK 的 `docs/design/xborder_export_v1.schema.json` 为完整字段字典（JSON Schema Draft 2020-12）。共 94 个叶字段模板，公共 25、股基共用 19、股票另 8、ETF 另 11、REIT 另 31。字段来源和展示映射见同目录 `xborder_export_v1.md`。
- **拟新增 CLI** 见第 2 节。通用调用状态放在命令回执，产品业务状态仍按现行格式表达。
- **待双方扩展**的计算配方和精确生成时刻见第 6 节。现行 Schema 封闭根对象，禁止直接追加 `profile`、`produced_at` 或 `status`。

## 2. 命令和交付结果

从仓库的 `engine/` 运行，或让 Python 能导入该目录下的 `xborder`。拟新增命令如下，两个输出参数都必填。

```text
python -m xborder export <symbol> --json <envelope.json> --out <report.md> [--offline | --refresh] [--profile <profile.json>]
```

`report` 继续供人阅读，原有 `--json` 写原始载荷。`export` 供集成调用，`--json` 写快照，`--out` 写同次计算的报告，另存原始载荷。独立的 `reit --json-out` 缺报告，不能单独交付。参数 `--offline` 禁止联网，`--refresh` 请求刷新，二者互斥。均省略时沿用引擎缓存策略。刷新失败遵守第 5 节。

建议 stdout 仅写一行 UTF-8 JSON 回执，例如 `{"status":"ok","product":"stock","symbol":"1088.HK"}`。诊断、日志及错误详情写 stderr。调用者检查退出码和本次回执后再打开包。

| 退出码 | 回执 status | 结果 |
|---|---|---|
| 0 | `ok` | 股基生成有效基准估值。仍须逐字段判断可用性 |
| 0 | `unvalued` | 股基只有资料和拒估依据，快照与原件完整 |
| 0 | `conditional`、`partial_output`、`unavailable` | 直接沿用 `reit.status`，保留限制与拒绝原因 |
| 2 | `unsupported` | 已识别但不支持的产品、能力或配方，未发布 |
| 2 | `error` | 参数、路径或配方格式错误，未发布 |
| 1 | `error` | 身份冲突、计算异常、无法形成合规包、校验或写入失败，未发布 |

退出码 0 表示交付完整，不能据此推定行情新鲜或允许比较。失败时不输出成功回执、不暴露半包、不把旧文件当本次结果。发布顺序见第 7 节。

## 3. 公共 envelope

以下根键全部必填，另有且仅有一个与 `product` 同名的对象。`J` 指同包原始 JSON 根，`?` 表示允许 null，缺键另行注明。字符串须非空，数字须有限。

| 键 | 类型与单位 | 写入依据 |
|---|---|---|
| `schema`、`product` | 字符串 | 固定 `xborder.export/1`，分型为 `stock`、`etf`、`reit` |
| `producer_version` | 字符串 | 实际运行的 XBorder 包版本。股基再核对 `J.engine_version`，REIT 从运行环境取证 |
| `symbol`、`name` | 字符串 | 股基取 `J.target.company`、`J.target.name`，REIT 取 `J.code`、`J.fund.name` |
| `currency`、`price` | 三位大写报价币、正数? | 股基取 `J.target.price_currency`、`J.target.current_price`。REIT 取 `J.quote.currency`、`J.price`。股票每股，ETF 和 REIT 均为 CNY/份 |
| `quote_as_of` | 股基 date?，REIT timestamp? | `J.target.current_price_date` 或 `J.quote.timestamp`。可保留被拒报价的观察时刻，缺时钟不得比较 |
| `hurdles` | 对象，年率 | 原样取 `J.hurdles`。角色 `buy`、`sell`、`sensitivity` 均在 (0,1)，均须在非空去重数值数组 `grid` 内。额外折现率须大于 −1 |
| `sources` | 对象数组 | 依原序投影股基 `J.cache_manifest` 或 REIT `J.input_sources`。每行含 `url` 字符串、`retrieved_at` timestamp?、`sha256` 字符串?、`stale` 布尔?，另可有 `refresh_failed` 布尔? |
| `caveats` | 对象数组 | 按序保留 `J.caveats[]` 的 `code`、`severity`、`user_text` 三个字符串，包括可见提示原文 |
| `artifacts` | 对象 | `markdown` 和 `raw` 均须有相对路径和摘要，前者还须有 `sections`，详见第 7 节 |

先解析上市证券，再交叉核对产品分支、交易所和载荷。股基原件为 `schema_version=2`，没有可靠的统一根级 `instrument_type`。REIT 要核实 `instrument_type=reit`、`schema_version="reit-valuation-3"` 和 `fund.exchange`。代码保留解析结果，例如输入 `01088` 输出 `1088.HK`。不凭名称合并 A/H，不凭前缀或 `unavailable` 单独分型。

## 4. 产品字段与报告追溯

### 4.1 股票与 ETF 共用的情景

从 [计算管线](../engine/xborder/pipeline.py) 的同一次结果写入 `stock` 或 `etf`。两者都有生成日期 `generated_at`、显式预测年数 `forecast_years`（正整数）、`valuation_basis`、`scenarios`、风险 `risks[]` 和模型失效条件 `model_failure[]`。失效条件清单非空不代表本次计算失败。

可估必须有 `scenarios.base`，另收实际生成的 `low`、`high`。拒估或增长未建模时写 `scenarios: {}`，保留原因。每个情景从 `J.valuations[k]` 取下列字段，禁止用显示值反算。

| 情景字段组 | 解释和约束 |
|---|---|
| `label`、`warnings[]` | 情景名和该档局限，随结果展示 |
| `hurdle_prices_quote` | 非空映射，键是年率字符串，如 `"0.07"`，值为报价币单位价格或 null。未计算的档位可缺，不插值 |
| `buy_price_quote`、`sell_price_quote`、`sensitivity_price_quote` | 各自可空，与本次三个角色对应的映射值核对。利率键按十进制数值匹配，拒绝数值重复的不同拼法 |
| `current_irr`、`implied_discount_rate` | 可空年率，分别为现价股东现金路径 IRR 和隐含折现率。不得互填 |
| `zone`、`distance_kind`、`distance` | [价格分类](../engine/xborder/valuation.py) 给出 `buy` 对应 `margin`，`hold/sell` 对应 `drop`，距离为非负比例。买价高于卖价为 `overlap`，缺有效价格为 `unknown`，两者区间均为 `unknown`、距离为 null |
| `cash_flow_basis`、`terminal_mode`、`perpetual_growth` | 现金流口径、期后模式、可空年增长率。只有模型实际采用时才解释为永续增长，显式预测年数不决定现金流终点 |

### 4.2 股票 stock

- `valuation_basis` 取 `model`、`pro_forma_nuclear`、`growth_unmodelled`、`unavailable`。后两者拒估。行业未知应失败，财务代理保留标注，核电上市前评估锚不能充作买入价。
- `financial_currency` 和 `fx_current` 来自 `J.target`。后者是每单位报价币对应的财报币数，须为正或 null。每股财报币现值除以该汇率可复核报价币现值。固定研究汇率不得当实时价，禁止以 `hurdle_prices` 或人民币对照列替换 `hurdle_prices_quote`。
- `stock.profile` 是 `J.driver_model.profile` 的字符串或 null。`value_kind` 取 `J.charts.semantics.value_kind`，区分 `equity/dividend_pv/mixed/unavailable`。只计分配的现值不能当作完整股权估值。`fcfe/dps` 可有股东 IRR，`fcff` 的 `current_irr` 必须为 null。有限储量、核电生命周期等照录实际期后模式。
- 可选 `tsr`、`price_return`、`dividend_contribution` 取 `J.target_metrics` 中实际财年端点的年化值，保留 null。股息贡献按回报因子拆解，不能直接相加。同行按证券键关联 `J.peers`、`peer_metrics`，选样与不足看 `selection_notes`。
- 假设、驱动和年表查 `J.assumptions`、`driver_model.scenarios[k]`、`driver_model.projections[k].bridge`、`valuations[k].years`。股数冲突及选用依据查 `J.target.share_basis`，资金缺口、增发和摊薄按实际模型追溯。同行可比性、终值解释和最终回答定位报告原文。以上明细不增加根键。

### 4.3 A 股 ETF etf

- `valuation_basis=etf_index` 必须有 `etf.index`，从 `J.etf_metrics` 取 `index_code`（保留前导零）、可空 `index_name`、数据日 `as_of`、年度数组 `years`、`source`。仅剩错误时用 `unavailable`，省略无依据的指数块，保留错误。不得借用企业指标。
- `pe/pb` 是倍数，`roe/dividend_yield/payout` 是比例，均可空。可选 `total_return_cagr` 是 ETF 复权全收益年率。指数数据日独立于基金报价日。历史分组、估值与盈利拆解查 `J.etf_metrics.annual/bands/decomposition`。
- 现金口径固定 `dps`，期后模式固定 `perpetual`。每份利润代理取现价除以指数 PE，再乘估算派息率得到起始分配，依据见 `J.valuations[k].assumptions`。门槛价不能作 NAV 或退出目标价。
- **所有情景的 `current_irr`、`implied_discount_rate` 都是 null**。只给基准情景分类。低、高档即便有价格也保持 `zone=unknown`、`distance_kind=unknown`、`distance=null`，报告里的相对行情文字不回填。

### 4.4 公募 REIT reit

按 [有限期估值](../engine/xborder/reit_valuation.py) 和 [现金流求解](../engine/xborder/reit_math.py) 输出，金额均为元/份，原件中的资产总值为元。保留估值日 `as_of`、交易所 `exchange`（SSE/SZSE）、可空合同期限 `contract_term`、精确份额 `shares`（正整数或 null）、份额日期 `shares_as_of`（可空）和缺口 `gaps[]`。

| `reit.status` | `income` | `lifecycle` 与 `five_year` |
|---|---|---|
| `conditional` | 三行齐全 | 生命周期为条件估算。五年出售可为 `conditional`、`blocked` 或 `not_applicable` |
| `partial_output` | 三行齐全，按行披露缺口 | 两条路径均 `blocked`，保留阻断原因 |
| `unavailable` | 空对象，另须有 `reit.refusal` | 两条路径均 `blocked` |

**分派率主口径为 `income.annual_available`。** 508091 的**年化可供分配率（TTM）5.59%** 来自四季披露，每份 0.2651 元，期间 2025-10-01 至 2026-09-30，`status=reported_ttm`，`estimated=false`。年化估计和参照值须按原状态标明，不能标为已披露 TTM。TEK 的 overlay 和摘要按此约定取值，字段契约不变，不新增 `primary` 字段。

- `income.historical_paid` 仅补充实际支付情况，区分 `paid_ttm` 与 `observed_interval_not_ttm`。本例 2026 年 1–9 月实派率 4.40%（非 TTM、未年化），不得年化或与可供分配率并列比较。
- `income.forward_12m` 为未来十二个月条件预测，本例为 5.03%（`conditional_calendar_estimate`）。实派和预测都不能替代缺失的主口径。
- 每行保留 `per_unit`、`rate`、`period_start`、`period_end`（均可空）、`status`、布尔 `estimated`，有据时附 `basis` 和 `reason`。收益率为对应期间金额除以有效现价，不能一律年化。行不可用则金额为空，金额或有效现价缺失则率为空。
- `lifecycle` 按有限权利到期清算，`five_year` 按第五年出售份额，须有独立退出折现及可转让依据。两者不互填。路径 `status=conditional` 须有终点 `horizon`、`solver_status` 和非空 `hurdle_prices`。仅 `unique` 可有年率 `irr`，`unreliable/multiple_roots_possible` 不选根。阻断或不适用时 `irr`、`hurdle_prices` 均为 null，可给 `reason`。
- `hurdle_prices[r].price` 已扣买入费用，`cost_exceeds_value=true` 时必须为 null。禁止用原件 `formula_price` 替代。角色利率仅供折现对照，不构造股票区间。
- `assumptions` 保留有效 `growth/payout/exit_discount_rate` 和 `payment_schedule`（`quarter_end/report_lag`）。核对 `J.assumptions._disclosure`、`fee_basis`、`cash_basis`、`growth_estimate`、`term_scenarios` 和路径现金流，明确成本未核、代理权重、趋势可用性与实际采用值。
- `reference_per_unit` 取 `J.residual_sensitivity` 的敏感性基数，`origin` 区分 `user_override/official_observation/missing`，缺失即 null。可选 `appraisal_per_unit` 取其 `official_appraisal.per_unit`，保留原件观察日和出处。用户覆盖不改历史评估。分派、评估值及残值假设都不能冒充 NAV 或现价。

## 5. 单位、时点和缺失处理

1. 年率、收益率、增长率和距离写小数，7% 写 `0.07`。保留原精度，只在展示时舍入。日期用 `YYYY-MM-DD`，时刻用带 `Z` 或明确偏移的 RFC 3339 时间。区分观察日、财务期间、披露日、抓取时刻和生成时刻。不得将日期补成午夜，或将估值日当行情日。
2. `null` 表示字段有槽位但无值，缺键表示可选项未提供或不适用，空数组和空对象仅表示没有记录。保留真实的 0、负收益、`false`、`unknown`。禁止填 0、空串或用布尔值冒充数字。原件中的十进制字符串仅按已知字段定义解析，原件不改。
3. 来源摘要是请求响应的 SHA-256。缓存命中、TTL、请求参数回查同序原件。缺 `refresh_failed` 不能推定刷新成功，缺来源不能推定新鲜。ETF 指数直接请求未必在 manifest 中。REIT 按北京时间拒绝未来或超过四个自然日的报价，顶层无有效价时不得取旧 `J.quote.price`，三项率均空，不能给 `conditional`。
4. **禁止静默兜底。** 区分缺失、冲突、过期、刷新失败和不适用。沿用缓存、代理或政策假设时，在报告、摘要及相关面板说明动作、原因、来源日期与影响，快照保留提示与来源，原件通过 `J.caveats[]` 的原输入、替代输入、原因、来源、日期和受影响项或相应产品披露供核查。政策须标明名称、版本或日期及“假设”。未知明确写未知。关键证据不足就停止对应计算，不能用披露替代准入。

## 6. 计算配方 profile 与生成时刻

以下为拟议输入，**并非现行快照示例**。

```json
{"scenario":"base","hurdle":0.07,"overrides":[]}
```

- `scenario` 取 `low/base/high/all`。股基按所选情景执行估值，`all` 计算所有可用档。单选低或高仍须计算并保留真实 `base`，不得把选中档改名为基准。指定档无法计算时明确拒绝该请求。REIT 期限路径不映射成股基情景，未定义的选择返回 `unsupported`。
- `hurdle` 取 `0.05/0.07/0.09`，拟作为本次 `buy_hurdle` 传入计算，REIT 为比较门槛。其余角色按有效设置记录。[1.4 默认角色](../engine/xborder/config.py) 依次为买入 7%、卖出 5%、敏感性 9%，不能把默认值称为用户要求。
- `overrides` 只接收模型已支持的输入，逐项核对参数路径、作用情景、值、单位、理由、来源与日期，记录原值和生效值。拒绝未知、冲突或无法审计的覆盖。配方必须先进入计算，再由同一结果生成报告、原件和快照。不得先算默认再换标签。
- 拟与 TEK 协同增加可选根键 `profile`（请求、实际情景和门槛、覆盖审计记录）及 `produced_at`（本次生成的带偏移时刻）。启用后，传入配方必须在 envelope 留下生效记录，且能与原件、报告互证。`stock.profile` 仍专指业务模型。当前严格 Schema 下不写扩展键，无法记录配方时拒绝 `--profile`，不得静默忽略。历史样例不补造生成时刻。

## 7. 产物、校验和与报告索引

以 envelope 所在目录为包根。建议每次使用独立新目录，在同一文件系统的临时目录生成并验证全部文件，再原子发布目录。输出越界、文件冲突或发布失败即终止，保留先前完整包。

| 产物 | 约定 |
|---|---|
| `envelope.json` | UTF-8 JSON 快照，引用以下两份同源原件 |
| `report.md` | `artifacts.markdown.path`。按 UTF-8、LF 换行的原文计算 SHA-256 |
| `bundle.json` 或 `bundle.json.gz` | `artifacts.raw.path`。若 gzip 压缩，先解压，再对 CLI 原始 JSON 字节计算 SHA-256，不重新序列化 |

两份 checksums 写在各自的 `sha256`，均为 64 位小写十六进制，独立于 `sources[].sha256`。路径用 `/` 分隔，目录名和文件主名只用 ASCII 字母、数字、下划线和连字符。拒绝绝对路径、外链、父目录和解析后越界的链接，不写入本机路径。

`artifacts.markdown.sections` **键必填，索引内容可选**，无索引写 `{}`。以行首 `## ` 后的完整标题为键，值为从 1 开始的行号。先验哈希再核标题，范围至下一二级标题前或文件末尾。重复、缺失或定位不符时只打开完整原文，不猜行号。按标题查原话，不从报告提取数值覆盖 JSON。

## 8. 版本与兼容

`schema` 标识导出主版本，独立于包版本、原始 `schema_version` 及股票和 REIT 可选的 `model_version`（取 `J.workbench.recipe.model_version` 计算指纹）。1.x 只增加可选字段。变更单位、语义、必填性或既有枚举含义须升 2.0，使用 `xborder.export/2`。

写入按双方已识别的精确 Schema 严格校验。读取较新 1.x 先按对应版本验证，再投影已知字段。不删未知键或冲突分支来绕过验证。缺必填、身份不符、币种冲突、跨型混填、原件不同源或哈希不符时整包不可用。未知主版本拒收。单一求解失败、可选明细缺失只停用受影响能力，不牵连其他产品。导出成功不授予交易日准入或自动执行权限。

## 9. 验收与真实 fixtures

固定输入位于 TEK 仓库 `E:\CodeBases\trade_eyes_keeper\docs\design\fixtures\xborder_export\`。三份快照均投影自 2026-12-12 的真实报告，每份配同次运行的 `raw/<产品>.json.gz` 和 `raw/<产品>.md`。股票和 ETF 的 `producer_version` 为 `1.4.0`，REIT 为 `1.5.0`。下表仅展示舍入值，断言使用原精度。

| 样例 | 必查结果 | 报告定位示例 |
|---|---|---|
| `stock.json` · 中国神华 `1088.HK` | 12 月 11 日 39.30 HKD/股，财报币 CNY。基准 7% 为 36.02996 HKD，`hold`，需跌约 8.32%，IRR 约 6.37% | 第 40 行“0. 价格纪律” |
| `etf.json` · `510880.SS` | 12 月 11 日 3.412 元/份，指数 `000015`，基准 7% 为 3.27230 元，`hold`。三档无 IRR，低高档无分类 | 第 17 行“1. 指数当前估值与现金流” |
| `reit.json` · `508091` | **主口径为年化可供分配率（TTM）5.59%**（2025-10-01 至 2026-09-30，`reported_ttm`）。历史实派 4.40% 仅补充（非 TTM、未年化）。未来十二个月条件预测为 5.03%。本次使用已过期的 Yahoo 缓存报价 | 第 59 行“三口径分派率”下第 61 行“分派率主口径”，第 110 行“双 IRR 与 hurdle 价格（条件估算）”，第 122 行“现金流摘要” |

先核对固定样例，再验证拒绝路径、披露和实际运行结果。

1. 用 Draft 2020-12 和日期格式检查器校验 Schema 与三包。解压原件逐项核对证券、版本、币种、角色、情景或期限、来源和提示。逐文件验摘要，逐条核对标题行。重跑实时数据不能代替固定原件回放。
2. 反例覆盖缺基准、混入第二产品、ETF 填 IRR、FCFF 填股东 IRR、无价 REIT 填分派率、成本超值仍出价、旧价复活、跨币比较、利率键重复、路径越界、原件篡改及错行索引。区分结构拒绝、语义拒绝和仅停用索引。
3. 检查正常、显式替代及不可替代三类结果。逐项对照 JSON、报告、面板和摘要中的原因、来源日期及影响。模拟中断写入，确认无半包和误读旧包。配方扩展启用后，用同一输入改变门槛及一项有效驱动，对照计算输入、角色价格和报告，拒绝只改标签。
4. 检查 508091 报告“分派率主口径”标题下的“年化可供分配率（TTM）”标注，按 `reit.income.annual_available` 核对每份 0.2651 元、5.59%、起止日 2025-10-01 和 2026-09-30、`reported_ttm` 及 `estimated=false`。若将非 TTM 实派 4.40% 标为主分派率、年化或与主口径并列比较，验收失败。5.03% 须标为条件预测。
5. 核对 `A08` 备源和 `A01` 过期提示。东方财富无缓存，改用 Yahoo 缓存观察价 4.746 元/份（2026-12-11 14:56:41 北京时间，未经交易有效性核验）。Yahoo 来源为 `stale=true`、`refresh_failed=false`，仅作样例回放，不据此触发。
6. 508091 的两条路径均为 `conditional`、`solver_status=unique`，生命周期 / 五年出售 IRR 为 1.37% / −4.91%。按 5%、7%、9% 顺序，生命周期（2051-03-30）费后门槛价为 3.2892、2.7702、2.3765 元/份，五年出售（2031-12-12）为 3.1300、2.8985、2.6902 元/份。分别回查清算与出售回款 0.5567、2.6391 元/份。ETF 无 IRR 属于模型边界，UI 临时状态无原件可导。离线回放不能替代新命令、真实来源或 DSH 面板验收。

## 10. XBorder 实现清单

- [ ] 在 CLI 增加 `export`，复用证券解析、原计算与报告渲染，保持 `report` 接口不变。
- [ ] 增加独立的导出契约模块，处理版本、公共字段、数字与时钟、来源披露和语义校验。
- [ ] 分别适配股票、ETF 与 [REIT 工作台](../engine/xborder/reit_workbench.py)，核对同源原件，禁止跨产品填值。
- [ ] 实现包内路径、双摘要、报告索引、原子发布及失败回执。与 TEK 确认配方扩展和版本识别后再启用配方。
- [ ] 纳入三产品 fixtures、反例与命令契约测试。用现有 REIT 样例回放双路径，另测报价不可用时的阻断，分开记录离线与实际运行结果。
