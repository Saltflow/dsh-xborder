# XBorder 数据导出接口 v1 实施与验收约定

2026-12-12 · 第 10 轮 · 适用基线为 `dsh-plugins` 的 `packages/xborder`，`main@3004ecb`，引擎 1.5.0。三产品投影、原子发布、Python API 和 CLI 已实现，验收进度见第 8、10 节。

## 1. 目标、读者与边界

一次请求只处理一只上市证券。一次计算生成一份机器快照、同源原始 JSON 和完整 Markdown 报告。调用方先判本次回执，再读快照，最后按需查证原件。发布成功不保证报价新鲜、估值可比或具备交易资格。

- **调用方**按第 3、4 节构造请求、判断失败和定位文件。Python 脚本无需启动子进程。
- **实现者**按第 5 至 7 节核对原件、版本及披露。字段字典以固定的 TEK Schema 为准。
- **验收方**按第 8 至 10 节分别记录固定回放、当前实写、打包和真实运行的证据。
- 沿用既有取数、缓存、计算和报告路径。不新增模型、报告搜索、后台刷新、服务、交易、PDF、交互状态导出或 DSH 按钮。不改变既有命令、安装路径或其他插件。

## 2. 已确认的决定

表中“待协商”只标记未来需要 TEK 确认的契约变化。本期按表中结论执行。

| 编号 | 本期结论 | TEK 待协商 |
|---|---|---|
| Q1 | 只改权威包，冻结上述基线，保留已有工作。standalone 和 TEK 只读。 | — |
| Q2 | 后续将 `pyproject.toml` 对齐 1.5.0，按运行引擎取证，不升 1.6.0，不重装环境。 | — |
| Q3 | 股票 `valuation_basis` 为 `statement_proxy` 或 `core_estimate` 时拒绝发布。 | 枚举及兼容版本 |
| Q4 | 质量和证据保留在原件，用既有提示与报告披露，不加快照根键。 | 结构化质量字段 |
| Q5 | CLI 与 `xborder.export` 公开 Python API 共用一次请求处理。 | — |
| Q6 | 接受命令参数或 Python 请求对象，不接收完整请求文件或 stdin。 | — |
| Q7 | 对外只承诺完整导出，原件投影、读取、校验可独立测试。 | — |
| Q8 | 识别 `profile`，在取数前拒绝。不写生成时刻扩展。 | 配方与精确时刻 |
| Q9 | 禁用独立覆盖入口，记录引擎真实生效值。 | 覆盖审计 |
| Q10 | 按股票、A 股 ETF、公募 REIT 顺序交付。股票覆盖现有可识别市场。 | — |
| Q11 | 复用同次结果，保留 `report`、`reit`、`recalculate` 的参数、输出和语义。 | — |
| Q12 | 不接入新面板。受影响的已有摘要和面板仍须验证披露一致。 | — |
| Q13 | 固定收录原版 Schema，登记提交与摘要，运行时无需外部仓库。 | — |
| Q14 | 沿用 npm 分发清单，Python 资源与原版逐字节核对。 | — |
| Q15 | 两处声明正式校验依赖，缺依赖或格式能力即失败。 | — |
| Q16 | 授权收录九份固定测试资料，排除缓存及 npm 分发，缺件不得算通过。 | — |
| Q17 | 1.4.0 回放全字段一致，包括历史版本和原件引用。 | — |
| Q18 | 1.5.0 实跑另存验收包，不覆盖历史样例，新增长期样例另评。 | — |
| Q19 | 受控样例验证 REIT 分支，真实双路径单列验收。 | — |
| Q20 | 两个必填路径指向同一全新目录，三个文件名固定。 | — |
| Q21 | 新写未压缩 JSON，历史校验兼容 gzip。 | — |
| Q22 | 同文件系统暂存，整目录原子发布，不覆盖、不合并、不自动改名。 | — |
| Q23 | 校验包内路径、Windows 名称碰撞、链接和目录联接。 | — |
| Q24 | 仅定位异常时停用索引，结构、摘要或同源性错误拒绝整包。 | — |
| Q25 | 采用第 4 节退出码和业务状态，隔离旧 CLI 错误写入。 | — |
| Q26 | 包含参数错误在内，每次调用仅一行 UTF-8 JSON 回执，帮助和版本查询除外。 | — |
| Q27 | 离线禁网，刷新与离线互斥，披露缓存来源及覆盖缺口。 | — |
| Q28 | 同时校验结构、跨字段语义、文件与来源。 | — |
| Q29 | 受影响链路只做必要的最小修复。若改变原命令语义，阻断并提请决定。 | — |
| Q30 | 独立测试各类失败，先记录基线，再完整回归和离包验证。 | — |
| Q31 | 全量累计新增，逢 300 行报告，删除不抵扣，外部引入和恢复单列。 | — |
| Q32 | 首轮仅交付本文，验收前不写实现。 | — |
| Q33 | 每轮各验收一个目标，完成即停。第 8 轮将原第 9 轮拆分为真实运行与剩余验收两轮。 | — |
| Q34 | Q1–Q34 已全部确认。若代码事实使决定不可行，先停下报告冲突。 | — |

## 3. 输入契约

从包的 `engine/` 目录运行，或确保该目录在 Python 导入路径中。命令形态沿用 `dsh-xborder/docs/export-interface-v1.md` 第 2 节。

```text
python -m xborder export <symbol> --json <dir>/envelope.json --out <dir>/report.md [--offline | --refresh] [--profile <file>]
```

Python 入口为 `xborder.export.export(request: ExportRequest) -> ExportResult`。返回值含 `exit_code` 和结构化 `receipt`，不打印、不退出进程。调用方用请求中的包根解析回执位置。下表定义两入口的对应关系。

| Python 请求字段 | CLI | 验证和含义 |
|---|---|---|
| `symbol` | 位置参数 | 必填非空字符串，保留前导零。交给 `resolve_target`，按选中证券核对市场、交易所与分型。如 `01088` 解析为 `1088.HK`，不合并 A/H。 |
| `json_path` | `--json` | 必填路径，快照目的地。与 `report --json` 的原始载荷含义不同。 |
| `out_path` | `--out` | 必填路径，完整报告目的地。两个路径均接受字符串或 Python 路径对象，遵守第 4 节。 |
| `offline` | `--offline` | 布尔，默认 false。身份解析、同行、直接请求及数据源全程禁网。 |
| `refresh` | `--refresh` | 布尔，默认 false。请求强制刷新，与离线不能同真。均省略时沿用引擎缓存策略。 |
| `profile` | `--profile` | 可省略。Python 传 JSON 对象，CLI 接受带或不带 BOM 的 UTF-8 JSON 文件。合法对象仍在取数前返回 `profile_unsupported`，非法文件返回 `invalid_profile`。 |

先核对必填项、类型、重复或未知参数、互斥和路径，再处理配方。错误在证券解析、联网、读取行情缓存、计算及创建包目录之前返回。布尔字段不接受数字或字符串。不得把显式空配方当作省略。

| 配方输入 | 退出码 / 状态 / 错误码 |
|---|---|
| 参数缺值、不可读文件、非法 JSON、重复键、非对象或非有限数 | `2 / error / invalid_profile` |
| 可解析的 JSON 对象，包括 `{}` 和第 6 节提案示例 | `2 / unsupported / profile_unsupported`，说明现行快照无法记录配方，不承诺提案字段语义 |
| 未传入 | 执行当前默认设置。默认买入、卖出、敏感性分别为 7%、5%、9%，以同次原件为准，不称为用户要求。 |

不开放 `--input`、`--peers`、`--set`、`--driver`、`--tech-inputs`、`--assumptions`、`--growth-from-quarters`、`--residual-per-unit`、`--history-years`、`--forecast-years`、三种 `--*-hurdle`、`--json-out` 或请求对象中的等价额外字段。未知选项按参数错误处理。冻结快照重算有自己的版本、完整性和覆盖规则，不能代替本次请求。独立覆盖会绕过配方审计。

## 4. 输出、发布与回执

包根是 `--json` 的父目录。新包只有 `envelope.json`、`report.md`、`bundle.json` 三个同级文件，均为 UTF-8。新包的两个引用分别为 `report.md` 和 `bundle.json`。历史样例允许 `raw/stock.md` 和 `raw/stock.json.gz` 等原有布局。

### 4.1 从同一次计算到发布

1. 核对包根和文件名。调用者可用本机绝对或相对目的地，两个文件的实际父目录必须相同且尚不存在。已有空目录也拒绝。本机包目录名允许中文、中间空格和中间点，包内仍使用固定 ASCII 文件名，出于防止重定向的保守限制，任一祖先为符号链接或 Windows 目录联接均拒绝。
2. 本机目的地允许相对路径及中间的 `.`、`..`，按规范化后的绝对路径执行上述校验，原路径经过的祖先链接仍拒绝。包内引用只用 `/`，各级目录名和文件主名仅含 ASCII 字母、数字、下划线或连字符，后缀按类型限定。拒绝绝对路径、盘符、UNC、URL、反斜杠、空段、点段、父目录（`..`）、设备名、尾点尾空格、大小写碰撞及解析后越界的链接。不得把本机路径写入引用。
3. 股基依次使用 `pipeline.build_bundle`、`cli._bundle_json` 和 `render_report`。先生成载荷，确保工作台准备后再渲染。REIT 使用 `reit_workbench.load` 和 `reit_report.render_reit_report`。不得再跑一次命令拼接原件，也不得用独立 `reit --json-out` 代替完整交付。
4. 在最终目录同一文件系统的独立临时目录写两份原件，计算摘要和索引，再写快照。严格校验 Schema、语义、证券及计算来源，回读文件复核。摘要只能证明字节一致，还须核对请求身份、原件产品、日期、口径及同次渲染关系。
5. 采用不覆盖目标的原子目录发布。并发时最多一个成功，不能仅依靠事前存在性检查。若平台无法保证此语义，拒绝发布。发布成功后才发成功回执。失败仅清理本次临时目录，强制中断留下的暂存物不得当成已发布包。

### 4.2 双摘要与定位

- `artifacts.raw.sha256` 对原始 JSON 字节计算 SHA-256。gzip 先解压，保留原换行、空白和精度，禁止重序列化。三份历史原件解压后均为 CRLF。
- `artifacts.markdown.sha256` 对 UTF-8、LF 原文计算。两项均为 64 位小写十六进制，与 `sources[].sha256` 的请求响应摘要分开。
- 先验摘要，再逐行匹配行首 `## ` 后的完整原题，首行为 1，范围至下一二级标题前或文件末尾。`artifacts.markdown.sections` 必填，无索引写 `{}`。
- 重题、无法唯一定位、已有索引指错行或缺标题时，停用整个索引，提示“章节定位不可用，请打开完整报告”，回执列出原因。新写使用 `{}`，只读校验不改历史文件。缺少 `sections` 键、行号为 0 等结构错误或摘要错误均拒绝整包。

### 4.3 调用方判断顺序

stdout 仅一行 UTF-8 JSON，末尾换行。日志、诊断及错误详情写 stderr。帮助和版本查询除外。解析器错误也须产生回执。隔离现有 `cli.main` 的 `ReitError` 写文件分支，禁止将错误对象写入 `--json`。

```json
{"status":"ok","product":"stock","symbol":"1088.HK","producer_version":"1.5.0","published":true,"artifacts":{"envelope":"envelope.json","markdown":"report.md","raw":"bundle.json"},"warnings":[],"error_code":null,"message":null}
```

```json
{"status":"unsupported","product":null,"symbol":null,"producer_version":"1.5.0","published":false,"artifacts":null,"warnings":[],"error_code":"profile_unsupported","message":"现行契约无法记录配方，未取数、未发布。"}
```

固定保留示例中的所有字段。`product`、规范化 `symbol` 未核实时为 null。`warnings` 为字符串数组，包含定位失效、来源限制及影响解读的提示。失败时 `error_code` 为稳定短码，`message` 说明具体原因。回执不混入 envelope。

| 退出码 | `status` | 触发条件 | 发布与错误码 |
|---|---|---|---|
| 0 | `ok` | 股基有符合原始口径的有效基准，有些指标仍可为空 | 是，错误码为空 |
| 0 | `unvalued` | 股基明确拒估，资料和拒估依据完整 | 是，错误码为空 |
| 0 | `conditional`、`partial_output`、`unavailable` | 与 `reit.status` 相同，限制和原因完整 | 是，错误码为空 |
| 2 | `unsupported` | 产品、配方或估值口径已识别但契约不支持 | 否，`product_unsupported`、`profile_unsupported`、`basis_unsupported` |
| 2 | `error` | 传参、配方格式、目的地不合法，事前发现目标已存在 | 否，`invalid_request`、`invalid_profile`、`invalid_path` |
| 1 | `error` | 身份冲突、取数或计算失败且不能形成合规结果、依赖缺失 | 否，`identity_error`、`calculation_error`、`dependency_error` |
| 1 | `error` | 契约、披露、原件校验失败，写入中断或发布时被抢占 | 否，`validation_error`、`write_error`、`publish_error` |

仅在退出码为 0、回执可解析且 `published=true`、状态与产品匹配时打开本次包。若进程在原子发布后、回执送达前被终止，可能已存在完整目录。缺回执时结果未获确认，禁止以目录存在推断成功，也不得覆盖重试。

## 5. 三种产品的字段来源与拒绝边界

`J` 表示同包原始 JSON。字段定义引用 TEK `docs/design/xborder_export_v1.md` 第 2、3 节。下列核对在 Schema 之外执行，任一关键矛盾均拒绝发布，不能删掉冲突证据。

### 5.1 公共字段

- `schema=xborder.export/1`，根对象只含公共键和唯一的同名产品对象。`product` 由解析身份、实际计算分支和原件共同确认。未知行业报错，身份未核实或分型冲突拒绝。股基无可靠统一的根级类型，不能凭名称、前缀、空估值或错误块猜测。
- 股基 `symbol/name/currency/price/quote_as_of` 取 `J.target` 的 `company/name/price_currency/current_price/current_price_date`。REIT 分别取 `J.code`、`J.fund.name`、`J.quote.currency`、`J.price`、`J.quote.timestamp`。报价为正数或 null，股票按报价币/股，ETF 和 REIT 按 CNY/份。
- 日期为真实的 `YYYY-MM-DD`，时间戳须含 `Z` 或明确偏移。股基行情用日期，REIT 用时刻。缺时钟不得比较。观察、披露、抓取、估值和生成日期不互填，不补午夜。
- `hurdles` 取 `J.hurdles`。三角色各在 (0,1) 且都在非空、去重的 `grid` 中，额外利率大于 −1。映射键按十进制数值配对，保留原键，拒绝 `0.07` 与 `0.070` 并存、重复 JSON 键或未注册档位。未计算的档位不插值。
- `sources` 按序投影股基 `J.cache_manifest` 或 REIT `J.input_sources` 的 `url/retrieved_at/sha256/stale` 和存在时的 `refresh_failed`。`caveats` 按序取 `J.caveats` 的 `code/severity/user_text` 原文。完整证据留 J。
- 比例写小数，保留原精度、合法的 0、负收益、false 和 `unknown`。null 表示槽位无值，缺键只用于可选或不适用项，空容器只表示无记录。拒绝非有限数、数字槽中的布尔、无依据的空串或类型强转。原件中的十进制字符串仅按已知字段定义解析。

### 5.2 股票与 ETF

两者从 J 取 `generated_at/forecast_years/valuation_basis/risks/model_failure`。预测年数为实际正整数，失效条件非空不自动判失败。`scenarios[k]` 仅从 `J.valuations[k]` 提取下列同名字段。

| 字段 | 可验收的结果 |
|---|---|
| `label/warnings`、`cash_flow_basis/terminal_mode/perpetual_growth` | 保留实际现金口径、期后模式及局限。有限期路径中即使有增长数值也不能解释为永续。 |
| `hurdle_prices_quote`、`buy_price_quote/sell_price_quote/sensitivity_price_quote` | 映射非空，对应角色与报价币映射逐项核对。缺档只允许相应角色为空，禁止借财报币或人民币对照列。 |
| `current_irr/implied_discount_rate` | 两项分别保留原值或 null，不互填。FCFF 的股东 IRR 必须为 null。 |
| `zone/distance_kind/distance` | 按 `valuation.classify_price` 核对同币值。买区对应 margin，持有或卖区对应 drop，距离非负。买价高于卖价为 unknown/overlap/null，缺有效价格为 unknown/unknown/null。保留模型明确禁用分类的情形。 |

**股票。** `model/pro_forma_nuclear` 必须有 `base`，另收实际生成的 `low/high`。`unavailable/growth_unmodelled` 必须有拒估依据且情景为空。缺基准不能自行改成拒估。核电上市前评估只作背景。

- `financial_currency/fx_current` 取 `J.target`，汇率为每单位报价币对应的财报币。核对情景币种、现价及财报币价格除以有效汇率的关系。未知必填币种不能填默认币种。
- `profile` 取 `J.driver_model.profile` 或 null，`value_kind` 取 `J.charts.semantics.value_kind`。区分 `equity/dividend_pv/mixed/unavailable`，不将分配现值当完整股权。`tsr/price_return/dividend_contribution` 按 `J.target_metrics` 实际财年端点取可选值，保留 null。
- 1.5.0 的 `J.valuation_basis` 若为 `statement_proxy/core_estimate`，返回 `2 / unsupported` 并指出实际值。不得改标 `model` 或 `unavailable`。合法 `model` 内部的代理按实际提示审查，不能只凭内部路由名拒绝。`J.quality` 及完整证据留原件。

**A 股 ETF。** `etf_index` 要求基准和 `index`。从 `J.etf_metrics` 取 `index_code/index_name/as_of/years/source`、倍数 `pe/pb`、比例 `roe/dividend_yield/payout` 及可选 `total_return_cagr`。前导零保留，指数空名称按 TEK 映射为 null。指数日独立于报价日。

- `unavailable` 时情景为空，已有合规指数资料可保留，仅有 `error` 时省略指数块并保留原因。不得借企业数据。所有情景固定 `dps/perpetual`，两个收益率求解字段均为 null。仅基准有分类，低高档即使有价格也保持 unknown/unknown/null。门槛价不作 NAV。

### 5.3 公募 REIT

`J.instrument_type=reit`。`as_of/status/gaps/refusal` 取 J 同名字段，`exchange/contract_term/shares/shares_as_of` 来自 `J.fund`。精确份额为正整数或 null。

- 先核对所选 A 股 REIT、基金基础资料、六位代码、交易所和 CNY 报价币种（`508` 开头对应 SSE / `.SS`，`180` 开头对应 SZSE / `.SZ`）。主源东方财富 push2 按交易所构造 `secid`，核对 `f57`，取 `f43/f86`。基础资料身份冲突或主源返回不同代码时以 `identity_error` 停止，禁止改用备源。
- 主源可用时仅比对 Yahoo 本地缓存，不向 Yahoo 发请求。主源不可用时查 Yahoo Chart 备源。要求唯一有效结果，`meta.symbol` 含正确后缀，`currency=CNY`，若有 `exchangeName` 须匹配 SHH / SHZ，`exchangeTimezoneName` 须可解析。只取 `regularMarketPrice` 与 `regularMarketTime`，不取 K 线或前收盘价。
- 两源及缓存均要求正有限价格和有效观察时刻。按北京时间计算估值日减观察日，允许 0 至 4 个自然日（含第 4 日），拒绝未来时刻。缓存有效期与观察日门槛分别判断。已读有效报价同一时刻异价时拒绝自动选价。
- 同刻冲突，或主备均失败且无可用缓存时，`J.quote.status=unavailable`，现价和报价时刻为 null，保留失败或冲突证据。三项率不计算，双路径阻断。有完整季度时为 `partial_output`，无完整季度时为 `unavailable`，见下表及第 7 节。

| `status` | `income` | `lifecycle` 与 `five_year` |
|---|---|---|
| `conditional` | 三行齐全，有有效现价 | 生命周期为 conditional。五年可为 conditional、blocked 或 not_applicable。 |
| `partial_output` | 三行齐全，保留各行缺口 | 两条均 blocked，保留原因。 |
| `unavailable` | 空对象，必须有 `refusal` | 两条均 blocked。 |

- 只取 `J.income` 的 `historical_paid/annual_available/forward_12m`，逐行保留 `per_unit/rate/period_start/period_end/status/estimated` 及有据的 `basis/reason`。区分非 TTM 实派、四季披露、年化与预测。不可用行金额为空。金额或有效现价缺失则率为空，否则按该期间金额除以现价核对。
- **分派率主口径**由报告和消费者从 `reit.income` 派生，不新增 JSON 字段，不重算比率。按以下顺序选择，0 是有效值。展示选中行的百分比、每份金额、起止日、状态、是否估算和依据。
  1. `annual_available.rate` 非 null 且状态为 `reported_ttm`、`annualized_estimate` 或 `annualized_reference` 时，取该行。前者对应四个同范围单季，后两者须标明年化估算、实际观测期间及外推依据，不能声称有四季实绩。`estimated=true` 必须明示估算。
  2. 否则若 `forward_12m.rate` 非 null，说明可供分配率缺失或状态不适用的原因，改列未来12个月预测分派率（条件估算，非已实现）。
  3. 两者均不可用时不提供主口径分派率。`historical_paid` 只作补充，不能代替 TTM 可供分配率或预测。对 `observed_interval_not_ttm` 明示“非 TTM、未年化”，不倍乘，不改变已核实的 `paid_ttm` 语义。
- 两条路径分别从 J 同名对象取 `status/reason/horizon/solver_status/irr/hurdle_prices`。条件路径要求终点、求解状态、非空门槛映射。仅 `unique` 可有 IRR，多根或不可靠时保持 null，独立核对门槛价。阻断或不适用时 IRR 与映射均为 null。
- 每档只取费后 `price` 和 `cost_exceeds_value`。成本超值时价格为 null，禁用 `formula_price`。生命周期清算与五年出售分别核对现金流，五年路径须有独立退出折现和可转让依据。不得生成股票区间。
- `J.assumptions` 取生效的 `growth/payout/exit_discount_rate/payment_schedule`。`J.residual_sensitivity` 提供 `reference_per_unit/origin`，来源为 `missing` 时基数为空。可选 `appraisal_per_unit` 只取 `official_appraisal.per_unit`。用户覆盖不改历史评估，评估和残值均不能代替现价或 NAV。

## 6. 版本取证与外部契约

路径均相对各自仓库根。外部文件只作只读参照。第 2 轮固定契约和测试输入，后续轮次再接入导出入口。

| 对象 | 来源与核对规则 |
|---|---|
| 设计稿 | `dsh-xborder/docs/export-interface-v1.md`（`14e8688`），计算基线 `5f3bc5b` 为 1.4.0。采用第 2 至 5、7 至 9 节，第 6 节留待协商。 |
| 字段字典 | `trade_eyes_keeper/docs/design/xborder_export_v1.schema.json`，提交 `22ca8ef398abbe3c9372636ef0da00667a742a65`，SHA-256 为 `e16a0cfc6a4dcb18cbab14880ab515281609d20d3a887be3e5c711316810faae`。同目录 `xborder_export_v1.md` 说明字段来源和展示。 |
| 收录及分发 | `docs/xborder_export_v1.schema.json` 原样只读，共 21,384 字节、572 行。来源登记见 `docs/xborder_export_v1.source.json`。`engine/xborder/export_contract.py` 的 `schema_bytes()` 从随包的 zlib 和 Base64 常量还原并验摘要。测试与原文件逐字节比较，保持 npm 分发清单、包名和 private 属性不变。 |
| 固定资料 | 同一 TEK 提交的 `docs/design/fixtures/xborder_export/` 原样收录到包内 `tests/fixtures/xborder_export/`。三份快照与 `raw/` 下三对 `.json.gz`、`.md` 共九件，312,502 字节。目录中仅另含 `source.json`，清单按落盘字节验摘要和大小，快照引用则按解压后的 JSON 验摘要。测试资料不随 npm 分发。 |
| 写入与回放 | 导出主版本独立于生产者、原始结构和模型版本。股基原件 `schema_version=2`，REIT 为 `reit-valuation-3`。仅股、REIT 有可选 `model_version`，取各自 `J.workbench.recipe.model_version`，不要用当前指纹覆盖历史值。 |
| 版本差异 | 运行时取 `xborder.__version__`，与包版本核对，股基另核 `J.engine_version`。REIT 无此根键，保留生成环境证据。历史回放使用固定来源记录中的 1.4.0。第 2 轮已将 `pyproject.toml` 与 `package.json`、引擎对齐至 1.5.0。本地可编辑安装元数据仍为 1.3.0，不用于取证。 |
| 依赖 | `engine/requirements.txt` 与 `pyproject.toml` 同步声明 `jsonschema[format]>=4.23,<5`。仅 `export_validator()` 惰性导入该库，检查 Schema 并启用 Draft 2020-12 和 FormatChecker，先验证 date 和 date-time 的正反例。缺库、格式检查无效均显式失败，后续导出入口须返回 `1 / error / dependency_error`，资源损坏按 `validation_error` 拒绝发布。`report`、`reit`、`recalculate` 不依赖此校验器。 |

运行时只用随包资源，不联网下载 Schema。写入严格按已识别版本，不能删未知键或冲突分支过关。新版 1.x 须先按已识别的对应 Schema 验证后方可投影。未知主版本、未知原始结构拒绝。单位、含义、必填性或既有枚举语义变更须升级主版本。

## 7. 静默兜底审查清单

以下为待验证的准入要求。适用于两个入口、各情景或期限、快照、原件、报告及受影响的现有摘要和面板。表中措辞为验收示意，实际须带具体值、受影响期间和来源。不得改写历史提示来通过回放。

**统一证据要求。** 缺失、冲突、过期、来源失败和不适用分别记录。表中 `C` 指 `J.caveats[]`，按 `code/action/status/trigger/original_input/replacement_input/reason/source/as_of/affected/user_text` 或等价产品字段定位原输入、替代及影响。快照只投影允许的提示和来源字段，详细依据可由同包原件查到。未发布时回执给出错误码和具体原因，不提供旧价格。

**每行都测三种结果。** 正常证据不触发替代，触发时核对可见措辞与机器证据，证据不足时停止对应计算或拒绝发布。检验报告、摘要、面板与 JSON 的动作、原因、来源日期和影响一致。来源或日期无法核实须明说未知。政策假设须有名称和可查的版本或日期，不能把抓取日当政策日期。披露不豁免硬门槛。

| 触发与影响范围 | 可见措辞及原因示例 | 原件证据、来源与日期 | 具体反例与停止边界 |
|---|---|---|---|
| 刷新失败或缓存过期，影响所有依赖指标 | “刷新失败，沿用某日抓取的缓存，相关估值使用该期资料。”离线过期单列 | `C.A01`、`cache_manifest/input_sources` 的 URL、`retrieved_at/stale/refresh_failed` 和原观察日 | 模拟刷新失败但 TTL 未过、离线过期及无缓存。两种标志独立。未披露不得发布，离线缺件不得联网。 |
| 股基旧行情、财务期间不足或沿用旧期，影响现价、增长和价格 | “报价观察日为某日，财务使用截至某期的资料，缺期未补。” | `target.current_price_date/years`、披露日、`diagnostics`、`C.G01/D01/U01`、来源记录 | 错配未来财报、无合规期间、缺时钟时禁止相关比较或估价。不得推定交易日准入。 |
| 固定汇率、缺失换算，影响所有跨币价格 | “按固定研究汇率换算，非实时汇率。” | `currency_basis/target.fx_current`，`engine/data/valuation_fx.yaml` 记载 2026-11-12 收盘参考及研究取整 | 测同币 1、跨币有效值和缺失时误用 1。缺有效汇率不得跨币出价，币种冲突拒包。 |
| 股数或财务口径冲突，影响每股值、摊薄和可比性 | “采用某日披露股数，列示推算差异、选择依据及价格影响。” | `target.share_basis`、`C.A02`、`source_detail`、`share_sensitivity` 和财报期间 | 测合法选择、口径不一致及无法确定股本。身份或股本硬门槛未过不得出价。 |
| 核心字段、现金、债务或增长依据缺失，影响股票三档 | “现金可用性未核，按不动用现金假设估算”或“缺核心证据，已暂停估价”。 | `C.A03/D01/G01/U01`、`quality.hard_conditions`、财报日、驱动假设及政策版本 | 测真实 0 与未知、未明确债务、缺增长率。不得默认零现金、零负债或零增长继续出价。 |
| 行业模型不足、科技补数或缩短窗口，影响模型名、三档价格和 IRR | “采用财务代理，原模型因某项缺失停用，校准期间为某年到某年。” | `C.Q01/D02/T01`、`quality.selected_route`、`driver_model.usability`。可用性保守降级 v1（2026-12-11）、科技补数与显式降级 v1（2026-12-09）及对应财年 | 测合法代理、两年窗口、两种不支持的估值枚举和未知行业。原路径失败不得静默换模型，枚举冲突按第 5 节拒绝。 |
| ETF 指数直接取数未全入清单、ROE 或派息依据不足，影响三档分配 | “指数资料截至某日，来源清单未覆盖全部请求。ROE 不足，改用历史 EPS 增长。” | `etf_metrics.source/as_of/years/bands/scenarios/warnings`、估值假设与指数政策依据 | 测足量历史、退用 EPS、缺 PE 或派息、缺情景增长或终值依据。禁补 100% 派息、零增长或无来源永续率，不能形成基准则拒估。 |
| REIT 主口径选择，仅影响报告及消费者展示 | 四季披露与年化估算分开标注。可供分配率不可用时说明原因和改用的预测期间，标注条件估算、非已实现。两者均缺则明确不提供主值。 | 按第 5.3 节核对 `reit.income` 的原行与选中行、状态、金额、比率、期间、`estimated`、`basis/reason` 和同包来源。缺依据标未知。 | 测零值、不可用状态、缺率和两种年化估算。不得用历史实派补主值、将短期实派年化或从金额另算缺失率。 |
| REIT 主源不可用，采用备源（A08） | 说明主源失败原因、改用 Yahoo 的观察时刻、每份价格及对三项率和两条路径的影响，注明未经交易有效性核验 | `C.A08` 的 `action/status` 为 `use_backup_quote/substituted`，`original_input` 记请求及缓存读取，`replacement_input` 记选定报价、来源和时刻 | 测主源 502、备源身份或时区不符。不得用无效备源补价或解除其他估值阻断。 |
| REIT 主源重试恢复（A08） | 说明东方财富首次失败原因、重试恢复、实际观察时刻、价格和用途 | `disclose_quote_retry/recovered`，`quote.attempts[]` 保留失败及成功请求，`C.A08.source/as_of` 为主源 URL 和观察时刻 | 测首次成功、重试恢复和重试耗尽。首次成功不报恢复，重试恢复不报换源。 |
| REIT 无合格报价或同刻异价（A08） | 列明两源失败原因或冲突，说明截至估值日现价不可用，三项率不计算，两条路径已暂停 | `pause_valuation/unavailable`，`original_input` 保留报价证据，`replacement_input=null`，核对 `source/as_of`、`price` 和路径 `reason` | 测北京日期相差 4 天、5 天、未来、缺时钟及冲突。无价不得 conditional，IRR 与门槛价均空。 |
| REIT 读取缓存后拒用（A01） | 列明来源、抓取及观察时刻、旧价和拒因，说明仅供审计，未用于现价、分派率或估值 | `reject_cache/rejected`，核对 `quote.cache_reads[]`、`C.A01.original_input/reason/source/as_of` 及刷新失败标志 | 测过期旧价与备源并存、冲突及禁止沿用。仅比对或被新价取代不算拒用。实际沿用过期或刷新失败的报价缓存另记 `use_cache/substituted`。 |
| REIT 趋势不足、默认支付及现金日程，影响未来分派和估值 | “趋势不足，按零增长、90% 支付、季末支付作条件估算。”按实际采用值显示 | `assumptions._disclosure`、`growth_estimate.baseline_selection`、`cash_basis`、样本期间及研究政策版本 | 测真实零、默认零和无法核实政策。不得把未采用趋势或年化估计写成已披露四季，不满足证据要求则拦截。 |
| REIT 费用、税务、清算成本未核，影响费后价格和 IRR | “费用未核，按零费用作税前比较。未计清算成本可能高估。” | `fee_basis`、`assumptions._disclosure`、`residual.costs_known`、费用证据日期或政策版本 | 测有据费用、零费假设、固定费超值。禁把税前当税后、未知成本当已核零值，超值档不出价。 |
| REIT 权利期限、现金权重、退出或评估依据有限，影响两条路径和残值 | “使用合同期参照或项目权重代理，五年出售按独立假设估算。”列明实际限制 | `term_rule/projects` 见 `assumptions._disclosure`，另查 `gaps/term_scenarios/residual_sensitivity`、官方评估日及政策版本 | 测无期限、五年不适用、缺可转让或独立折现依据、缺评估值。受影响路径阻断或不适用，不借另一条路径或历史评估。 |
| 标题定位不可靠，仅影响章节跳转 | “章节定位不可用，请打开完整报告。” | `artifacts.markdown.sections/sha256`、回执 `warnings`，报告来源及同次生成日或估值日，精确生成时刻未知 | 测重题、错行与正文篡改。仅索引失效可打开全文，摘要失败拒包。 |

`C.A01` 等简写表示按提示码查找数组项。上述报价决策的 `user_text` 在报告、快照 `caveats` 和回执 `warnings` 中一致。完整动作和证据留在 J。历史样例的 A01 按原件原文投影，不回写新动作或补造 A08。

既有默认值分支及 REIT 政策版本披露须逐项验证，不能据源代码中的常量认定已披露。受影响链路不合格即返工。若必须改变原命令语义才能满足要求，先阻断相应导出并报告冲突。未触及的存量问题单列待处理。

## 8. 验收矩阵

结果按证据逐项记录。负例中的预期拒绝属于通过。发现违反契约的输出即失败，不能改报未完成。未执行、缺样本或环境不足记未完成，skip 不算通过。固定资料缺失必须使必跑测试失败。

| 验收项 | 通过 | 失败 | 未完成 |
|---|---|---|---|
| 1.4.0 三包回放 | 固定原件独立投影，逐字段、类型、原精度、数组顺序、版本、可选键和引用全等，六摘要及 13/6/8 条索引正确 | 缺件、变更版本、重算行情、读取期望值回填或任一差异 | 尚未执行投影回放 |
| 当前引擎实写 | 三类请求用 1.5.0 实际计算、写盘及回读，通过结构、语义、原件与版本核验 | 伪造旧版本、二次计算拼包、漏字段或回执不符 | 只验旧样例或仅测内存 |
| 结构拒绝 | 缺基准、混入第二产品、非法日期、FCFF 或 ETF 填股东 IRR、无价填率、成本超值有价格均拒包 | 任一通过、删键后通过或只记日志 | 未覆盖全部分支 |
| 语义拒绝 | 利率重复、角色错配、跨币、身份冲突、旧价复活、错版本、原件被替换均拒包，两种新增枚举为 unsupported | 产生包、换值或错误分类 | 只运行 Schema |
| 索引仅停用 | 摘要正确但定位失败，全文可读、空索引、明确警告 | 猜行号、误拒全文或放过正文篡改 | 未分别注入索引和内容错误 |
| 发布、中断和并发 | 模拟每个写入阶段和发布前中断，最终目录无半包，旧包逐字节不变，并发仅一方成功，越界拒绝 | 误报成功、覆盖、泄漏半包或旧包被当成本次包 | 未测并发、中断或 Windows 路径 |
| CLI 与 Python | 同一受控输入的回执、退出码、包内容一致。参数错误仍单行，配方零取数，离线零网络 | stdout 污染、错误写入快照、忽略覆盖或多次计算 | 只测一个入口或未监测网络 |
| 披露及旧入口 | 第 7 节各行三类结果均核对，旧命令回归通过，受影响展示与证据一致 | 隐藏替代、保留旧价、既有行为回退 | 只核 JSON 或未验受影响面板 |
| 分发独立运行 | 解包真实私有包，在无源码路径、无 TEK 的隔离目录加载契约，离线完成受控导出，缺依赖明确失败 | 缺资源、依赖外部路径、携带测试资料或跳过校验 | 只有 dry-run、语法检查或无隔离环境 |
| 真实运行 | 逐产品留存命令、来源时点、版本、回执、原件、摘要与限制，按实际证据判定 | 已发布结果违反契约或替代未披露 | 未实跑、上游不可用或仅有受控输入 |
| REIT 分派率主口径（离线） | 按第 5.3 节，508091 受控价 4.746 元时主值为 5.59%（2025-10-01 至 2026-09-30，`reported_ttm`）。九个月实派 4.40% 仅列明细。缺主值时改列预测 5.03%，再缺则停。两种年化估算有标注。固定原件投影仍全字段相等。 | 错选实派、隐藏估算、改动原始三行或新增快照字段 | 未覆盖任一分支或未核对报告与快照 |
| REIT 真实 conditional | **已完成**。2026-12-12 的 508091 双路径均为 conditional，已核对清算和出售现金流、IRR 与三档费后价，见第 8.1 节 | 使用改价、改日期或模拟样例冒充，或数字不符 | 仅有 partial_output 或受控样例 |

固定断言从对应 envelope 直接取原精度期望值。股票 `1088.HK` 报价 39.3 HKD，基准 7% 为 36.029959557439064 HKD，hold。ETF `510880.SS` 指数 `000015`，基准 7% 为 3.2723034345841215 CNY，三档无 IRR。REIT `508091` 在 2026-12-12 拒用 2026-11-27 的 5.0 元旧价，刷新失败与过期均为真，实派 0.2087 元、历史评估 6.3925 元，三项率和双路径价格、IRR 均空。

受控 REIT 测试另含双路径可估、五年阻断或不适用、无完整季度、求解不可靠和多根。固定回放、受控实写、真实来源和 DSH 操作各自出结论，不相互替代。

### 8.1 第 9、10 轮真实包独立验收

**第 9 轮**　2026-12-12 用第 6 节固定 Schema、Draft 2020-12 和 FormatChecker 只读复核四包，均通过。逐包核对单行回执、版本 1.5.0、证券身份、原件报价及观察时点、来源顺序、提示原文和唯一产品对象。每包仅有三个固定 ASCII 文件名，快照无本机路径，引用均为相对名，无暂存残留。两个 SHA-256 均与文件字节一致，原件按入口编码可逐字节复现，报告为 LF，全部 `## ` 标题与索引逐行一致。股基原件与报告来自同一次构建，按发布前摘要、回读和正文交叉核验。两份 REIT 报告另由各自原件重渲染，字节全等。

| 目录（相对 `.tmp/`） | 证券、报价及观察日 | 来源数 / 缓存 / 过期 | 标题数 | 本机路径（原件字段 / 报告处数） | 真实结果 |
|---|---|---|---|---|---|
| live-stock | 1088.HK · HKD 39.3 · 12-11 | 23 / 2 / 0 | 13 | 216 / 7 | model，低中高依次 sell / hold / buy |
| live-etf | 510880.SS · CNY 3.412 · 12-11 | 2 / 1 / 0 | 6 | 0 / 0 | etf_index，unknown / hold / unknown，三档 IRR 和隐含折现率均空 |
| live-reit | 508091 · CNY 空 · 11-27 | 15 / 6 / 1 | 8 | 0 / 0 | partial_output，双路径 blocked |
| live-reit-refresh | 508091 · CNY 空 · 11-27 | 15 / 1 / 1 | 8 | 0 / 0 | partial_output，双路径仍 blocked |

**提示与替代核查**　各包全部 caveats 的 user_text 在报告和回执中可见。未发现导出层静默换值。

- 股票 Q01 专用模型质量 A，G01 截至 09-30 同期累计收入同比校准、缺年按端点年化，A02 港交所 12-01 净股数 21,866,434,304 不回填历史，D01 仅统计 2025 年末可确认融资项且本次定价不用净债务，A06 分红仅 2/7 年、回购 0/7 年，暂停净支付率，C01 集团支付不替代普通股分红，2019–2023 缺失不补零。
- ETF 无 caveats。来源清单仅含东方财富和 Yahoo，指数来源另见 `etf_metrics.source`（韭圈儿 index-data，000015，2026-12-11）。原件两条 warnings 与正文一致，披露拆分复权、增长取留存收益增速与历史 EPS 增速较低值、低档 1% 研究假设。消费者不能仅靠回执读取这些说明。
- REIT 两次均有 A01，东方财富刷新失败，使用 11-28 13:56:56 UTC 抓取的缓存，`stale` 与 `refresh_failed` 均为真。报价 5.0 的观察时刻为 11-27 08:11:53 UTC，北京观察日距估值日 15 天，超过四天，正文明确拒用。实派、四季可供分配和未来十二个月每份金额依次为 0.2087、0.265118721825、0.23860684964249998 元，三项率均空。七条 gaps 覆盖四期未分类调整、现金权重代理、项目期限及清算成本和债务缺口。

**第 10 轮 · 真实 REIT conditional 已完成**　2026-12-12，`508091`（SSE）真实包 `.tmp/reit-fix-d/`，回执 `.tmp/reit-fix-c-checks/receipt-d.json`。验收方独立复跑包为 `.tmp/reit-verify-final/`。两次结果均为 `conditional`。下列精度取自前一包，独立复跑结论据验收方记录。

东方财富 push2 两次 HTTP 502。A08 披露改用 Yahoo `508091.SS` 于 `2026-12-11T14:56:41+08:00` 观察的 **4.746 元/份**。A01 披露拒用 11-27 的 5.000 元旧价。历史实派率（非 TTM）、四季可供分配率、未来十二个月预测分派率依次约为 `0.04397 / 0.05586 / 0.05028`。报告、快照与回执两条提示一致，未泄漏 `ConnectionError` 或 `RemoteDisconnected`，双摘要、8 条标题索引和 Schema 通过。

| 基准路径（均为 conditional，IRR 唯一解） | 终点及退出回款（元/份） | IRR | 5% 费后价 | 7% 费后价 | 9% 费后价 |
|---|---|---:|---:|---:|---:|
| 生命周期清算 | 2051-03-30，0.5567 | 1.3717% | 3.2892 | 2.7702 | 2.3765 |
| 五年出售份额 | 2031-12-12，2.6391 | −4.9071% | 3.1300 | 2.8985 | 2.6902 |

按两条路径各自的逐笔现金流复核 IRR 与门槛价（元/份）。本包按零增长、90% 支付、季末分派、五年退出独立折现率 6% 作条件估算。费用未核，按零费用作税前比较，未计清算成本，剩余债务未核。

**深市备源身份验证**　据 2026-12-12 独立取价记录，`180101.SZ`（SZSE）主源两次 HTTP 502，Yahoo 报价 1.405 元/份，观察于 2026-12-11 15:04（北京时间）。该项仅验证报价与身份，未验收该基金的完整估值包。

**已知限制，待上游单独立项**　1.5.0 股份证据在本次股票 `bundle.json` 的 216 个字符串字段（含 200 个 `original_path`）及 `report.md` 第 2 行 7 处披露本机缓存路径。这些路径不属于 envelope 契约引用，跨机无法可靠定位，还可能暴露目录信息。导出层保留原件、工作台快照与报告，未清洗，未修改 `share_source.py`。建议上游单独评估将 `original_path` 相对化或移除，回归检查快照摘要、恢复和报告后再交付。交接前检查原件和报告的可分享范围。

## 9. TEK 待协商项

1. 根级 `profile` 与 `produced_at` 是否加入、如何识别精确 Schema 版本，何时允许写入。须确认情景选择与保留真实 base、REIT 适用性、买入与比较门槛、覆盖路径和单位、原值与生效值、理由和来源日期、带偏移生成时刻。当前禁止这些扩展，`stock.profile` 仍指业务模型。
2. `statement_proxy/core_estimate` 能否加入股票枚举、各自允许的比较范围、旧消费者如何拒收及何时切换版本。不得单方重解释 `model`。
3. 若 TEK 需要机器判定质量、代理路径、来源覆盖或章节定位状态，双方须确认字段位置、缺失语义、版本和消费门槛。现阶段仅使用已定义的提示、原件和独立回执，不加 `quality/status` 等根键。

## 10. 分轮交付和验证命令

**第 8 轮结果**　2026-12-12 完成 Python 全量 2,081 项、工作台 135 项、根仓检查及打包预检，全部通过。新增本机目录名和 BOM 正反例。导出入口、投影、契约资源和发布层未发现静默替代。上游政策披露与实机展示须按第 7、8 节另验。

实际私有包 `.tmp/dsh-xborder-1.5.0.tgz` 含 128 个文件，无测试、样例及设计文档。隔离导入、Schema 加载、帮助、无参单行错误回执、离线受控股票导出和缺依赖拒绝均通过。第 8 轮受控数据来自历史样例，第 9 轮真实结果见第 8.1 节。

下表路径相对 `packages/xborder/`。每轮只执行相应验证，完成后停下等待验收。不能为通过检查删除测试或放宽断言。

Python 验证先在包根执行 `New-Item -ItemType Directory -Force .tmp`。下表各 `pytest` 命令均使用已核实的同一解释器。`tests/conftest.py` 会为标准临时目录分配独立运行目录。复用外部 Python 时为 monorepo 脚本设置 `XBORDER_TEST_PYTHON`。

| 轮次 | 单一验收目标 | 验证命令与核对点 |
|---|---|---|
| 1 | 设计文档与契约差异确认 | `git status --short --untracked-files=all` 和 `(Get-Content -Encoding utf8 docs/export-interface-v1-implementation.md).Count`。对照初始状态，仅新增本文，核对 Q1–Q34。 |
| 2 | Schema 固定、依赖声明与历史样例基线 | `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_contract.py`，核实资源、版本、九件和格式检查。 |
| 3 | 公共契约及股票投影 | `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_common.py tests/test_export_stock.py`，含代理路径和跨币反例。 |
| 4 | ETF 投影 | `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_etf.py`，含指数缺口和分类限制。 |
| 5 | REIT 投影 | `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_reit.py`，区分真实旧价拒用和受控条件路径。 |
| 6 | 产物完整性与原子发布 | `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_artifacts.py tests/test_export_publish.py`，分开注入定位、摘要、中断和竞争错误。 |
| 7 | Python API 与 CLI 入口 | `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_api.py tests/test_export_cli.py`，核对回执、禁网和取数次数。 |
| 8 | 全量回归、打包与静默兜底审查 | 执行下列命令，结合第 7、8 节核对结果和分发内容。 |
| 9 | 当前版本真实运行 | 在 `engine/` 执行下列三条命令，逐产品留存回执、三件产物、日期、来源、摘要及限制。未能取数或被拒绝时记录实际原因。 |
| 10 | REIT 报价与真实双路径验收、文档结项 | 第 8.1 节记录真实结果。终检执行下列前四条命令，复核 `caveats.py`、股票与 REIT 指纹，保留未覆盖项。 |

第 8 轮先在包根执行完整 Python 回归，再用 `--prefix ../..` 调用 monorepo 根的三项 npm 检查。根脚本包含 JS 语法和 Node 工作台测试。实际私有包在包内临时目录生成，不发布。隔离验证须检查导入位置确实来自解包目录，排除本机可编辑安装造成的假通过。

```powershell
python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q
npm --prefix ../.. run check
npm --prefix ../.. test
npm --prefix ../.. run pack:check
npm pack --workspaces=false --pack-destination .tmp
$env:XBORDER_TEST_TARBALL = (Resolve-Path .tmp/dsh-xborder-1.5.0.tgz).Path
python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q tests/test_export_pack.py
Remove-Item Env:XBORDER_TEST_TARBALL
```

第 9 轮的目的目录仅作示例。再次执行前显式指定新目录，禁止覆盖原包。当前实跑不得以重现 2026-12-12 的行情为通过条件。

```powershell
python -m xborder export 01088 --json ../.tmp/live-stock/envelope.json --out ../.tmp/live-stock/report.md
python -m xborder export 510880 --json ../.tmp/live-etf/envelope.json --out ../.tmp/live-etf/report.md
python -m xborder export 508091 --json ../.tmp/live-reit/envelope.json --out ../.tmp/live-reit/report.md
python -m xborder export 508091 --json ../.tmp/live-reit-refresh/envelope.json --out ../.tmp/live-reit-refresh/report.md --refresh
```

**第 9 轮执行记录**　使用包内 `.venv`，下表为 2026-12-12 北京时间。首次股票预检于 13:24:57.464–13:24:58.308（0.844 秒）误拒本机 `..`，退出 2，`error / invalid_path`，无包、无 stderr。按第 4.1 节区分本机目的地与包内引用后，原命令通过。

| 目录 | 开始至结束 | 耗时（秒） | 退出码 / status / warnings 数 | stderr |
|---|---|---:|---|---|
| live-stock | 13:26:55.242–13:27:15.868 | 20.625 | 0 / ok / 11 | 空 |
| live-etf | 13:27:19.408–13:28:27.858 | 68.453 | 0 / ok / 0 | openpyxl 工作簿缺默认样式，使用库默认样式 |
| live-reit | 13:30:58.321–13:31:17.505 | 19.187 | 0 / partial_output / 8 | 东方财富报价 HTTP 502 三次，读取过期缓存 |
| live-reit-refresh | 13:32:58.829–13:33:27.276 | 28.438 | 0 / partial_output / 8 | 唯一一次刷新重试仍为三次 502，读取过期缓存 |

四次发布均为 `published=true`，`error_code` 和 `message` 均空。包根下 `.tmp/live-evidence-kxg7pk7p/` 以目录名为前缀保存命令与计时（.json）、单行回执原文（.stdout）及诊断（.stderr），仅作本机验收证据。回执的 artifacts 给出包内相对文件名。读取前先核实本次发布成功，再按产品状态决定可展示内容，不能把退出 0 当作已有估值。

同一工作目录的 Python 调用示例，须使用尚不存在的目标目录。

```python
from xborder.export import ExportRequest, export

result = export(ExportRequest("01088", "../.tmp/new-stock/envelope.json", "../.tmp/new-stock/report.md"))
print(result.exit_code, result.receipt)
```

**第 10 轮终检**　2026-12-12，包内全量 pytest 和根仓 `npm test` 的 Python 回归均为 2,184 项通过、92 条依赖弃用警告，工作台 135 项通过。根仓 `npm run check` 与 `npm run pack:check` 通过。隔离测试的 XBorder 私有包共 129 个文件，与当前工作区逐字节一致。`caveats.py` 与第 8 轮留存包逐字节一致。

**剩余项**　第 7 节其余上游政策披露仍待逐项核验。DSH UI、实机与桌面交互不在本轮范围，TEK 尚未接入，第 9 节待协商项未启用。工作台自动化测试不覆盖实机验收。

每轮按工作区实际变更累计新增，包含未跟踪文本、源码、测试、配置、文档及资源。每满 300 行立即报告范围和行数。新写、恢复、原样引入分别统计，二进制按件数与字节数报告，删除不抵扣新增。保留基线失败和本轮失败原文，验收记录区分未执行与失败。

## 11. 风险、限制与回滚

- 东方财富 push2 在本次实跑中返回 HTTP 502，主源恢复情况未知。Yahoo 为非官方备源，可用性、字段及延迟可能变化。通过身份和时点校验只表明报价可作研究观察，未经交易有效性核验。
- 引擎仍为 1.5.0，股票指纹保持 `5ee31be4ef5ed60f`。REIT 指纹从第 9 轮的 `c9b9e1f4346cdfd4` 变为 `92259abd6fbf3dcf`。旧 1.5.0 REIT 工作台快照与当前模型版本不匹配，须用当前版本重新生成并计算，不能改写旧指纹复用。历史导出包仍按原版本只读核验。
- 1.5.0 某些代理路径在现行 Schema 下无法交付。上游失败、缺缓存或缺少可验证的政策依据都可能阻断真实验收。不能以旧包、模拟行情或静默替代绕过。离线检查不能证明 DSH 实机展示或 TEK 已接入。
- Windows 文件占用、权限与目录竞争可能阻止原子发布。以本次回执判定，保留原有完整包。契约文件和引擎指纹可能受换行影响，按各自字节规则核验，不批量转换历史资料。
- 按每轮变更清单逐项撤销自有变更，恢复该轮开始时的内容。保留无关工作、外部仓库和已发布包，不执行全仓重置。发现既定决定不可行即停下报告。
- 全程不提交或推送 Git，不更改安装和配置路径，不发布 npm，不修改其他插件。
