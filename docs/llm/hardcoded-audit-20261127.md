# XBorder 硬编码与常量架构审计（2026-11-27）

> 历史审计记录：2026-11-28 路径已迁移，当前源码/安装/打包根为 `E:/CodeBases/dsh-plugins/packages/xborder`，Python 为该包 `.venv/Scripts/python.exe`。下文旧目录和旧安装命令仅记录当时状态，不应继续执行；见 [收拢记录](../../../../docs/xborder-standalone-retirement-20261128.md)。

> 范围：`packages/xborder`（主插件：engine 38 个 Python 源文件、Host `index.js`、前端 `client.js`、`codex/`、`scripts/`、`engine/data/*.yaml`、`locale/`）。
> 不含：`tests/` 夹具常量、`docs/` 文档数字、`node_modules`、`.tmp` 缓存、仓库内另外两个插件。
> 方法：Python AST 全量字面量扫描 + JS 命名常量/数字正则扫描 + YAML compose 逐叶子清点 + 两组独立只读人工复核（引擎核心、数据/专题、Host/前端由 lead 交叉核对）。
> 本文只读审计；未修改产品源码、未安装、未改 profile。文中数字均可按第 8 节命令复现。

---

## 0. 结论摘要

**硬编码不是“没有”，而是“分层不均”：**

- **好的部分**：2026-11-14 的硬截断（增长/派息/转化率上下限）确实已删除；`policy.py` 提供了带 source/rationale/review_by 的规则注册样式；`model_specs.py` 集中声明参数与敏感性轴；业务数据大量外置到带 `source` 的 YAML；`version()` 以源码+YAML 哈希保证快照可复现。
- **主要问题**：
  1. **可配置项与展示/报告断链**：自定义 `--buy-hurdle` 不会进入 `hurdle_grid`，导致 `zone=unknown`、买入价为空；报告表格、CLI 标签、前端文案仍写死 5/7/9 与 7%。
  2. **“门槛可见性”机制是空壳**：`diagnostics.gates` 永远是 `[]`，报告却据此输出“本次估值没有触发硬编码截断/上限”；回购 5% 封顶、情景默认值等均未记录。
  3. **估值默认值与情景差是内联魔数且无来源/无测试**：净利率 8%、FCF 转化率 75%、派息率 45%/40%、ROE 9%、情景差 ±10pp/±2pp/±1.5pp、金融 ROE −4pp/+2pp；核电回退 0.92/1.05、0.97/1.03；ETF 终值增长 1%/2.5%。
  4. **同值多源**：5/7/9、7 年、2.5%、20%、1.5（派息过滤）、365.25、1e6/1e8/1e9 在多文件重复；Python/JS/YAML/文档之间没有单一来源。
  5. **UI 仍有误导性硬编码**：`±15%–20%` 误差声明在 `client.js` 中英文文案里仍存在（验收文档此前已删除该说法）；`2032 终点`、`7% DCF`、`5%–9% 区间`、`满足 7%` 等固定数字；428 条 i18n 词条中大量数字写死。
  6. **公司/行业数据仍部分写在代码里**：`universe.py` 14 家公司、`PEER_GROUPS`、`DUAL_LISTINGS`、`scale_hint`；`risk.py` 13 家风险文本（含不在 universe 的 600900）；`identity.py` 中广核特例与交易所后缀规则。
  7. **数据源契约硬编码且分散**：东财/雅虎/SEC/ETF 的 URL、reportName、字段名、分页、TTL、超时、重试、容差（0.5pp/3%/20%/5pp）；`EM_BASE` 在 `autoprovider.py` 与 `providers/eastmoney.py` 重复；SEC UA 使用占位邮箱。

**统计（扫描口径）**

| 对象 | 数量 |
|---|---|
| Python 源文件 / 字面量 | 38 / **12,923**（int 1,327、float 590、str 9,377、None 1,492、bool 133） |
| Python 模块级简单常量 | **109**（24 个文件） |
| JS `const/let/var` 命名赋值 | **606**（index 157、client 438、codex 11）；其中 UPPER_SNAKE 行为常量 25 |
| JS 数字字面量 | **1,213**（client 1,066、index 135、codex/workbench 12） |
| YAML 叶子常量 | **1,263**（industry 1,083、mineral 127、events 42+11） |
| 人工归类的问题条目 | **约 410**：A 政策/估值门槛 ~110、B 模型默认/情景 ~120、C 数据源/清洗 ~90、D 展示/标签 ~60、E 纯技术 ~30 |

---

## 1. P0：可复现的高风险问题（含验证）

### P0-1 自定义 hurdle 与计算网格断链（已实测复现）

- `config.py:20-23`：`buy_hurdle=0.07`、`sell_hurdle=0.05`、`sensitivity_hurdle=0.09`，但 `hurdle_grid` 固定 `(0.05, 0.07, 0.09)`；`settings_for()` 不接收 `hurdle_grid`（`config.py:61-72`）。
- `pipeline.py:142` 只对 `settings.hurdle_grid` 计算价格；`valuation.py:886-887,911-913` 用 `hurdle_prices.get(settings.buy_hurdle, 0.0)` / `.get(..., None)` 取自定义门槛。
- 实测（隔离缓存，000333，离线）：`--buy-hurdle 0.06` → `buy_price_quote = null`、`zone = "unknown"`、`hurdle_prices` 仅含 `0.05/0.07/0.09`，CLI 仍打印 `7%_buy=0.00`（标签写死）。收据：`.tmp/audit/custom-hurdle.json`。
- 影响：配置项存在但不可用；报告/CLI/前端都会给出错误或空白结论。`workbench.py:490` 自行补 `[.05,.07,.09,*rates]`，说明作者知道该缺口，但 CLI/离线路径没有修。
- 建议：`Settings.__post_init__` 把 buy/sell/sensitivity 并入 grid；所有展示从实际 grid/配置渲染，禁止字面量 5/7/9。

### P0-2 “门槛可见性”是空壳

- `diagnostics.py:219` 创建 `gates: list[dict] = []`，`diagnostics.py:329` 原样返回；全文件没有任何 append（除初始 `:172` 的空列表）。
- `report.py:578-580`：无 gates 时输出“本次估值没有触发硬编码截断/上限；未使用退出倍数。”——这不等于“没有硬编码”，只等于“没有登记”。
- 未登记但真实改变输出的：`valuation.py:295` 回购现金上限=期初权益 5%；`valuation.py:96/102/108/172/174` 历史缺失默认；`valuation.py:109/119-126/177-182` 情景差；`drivers.py:540/544` 核电回退；`valuation.py:551-557` 隐含增速求解区间。
- 建议：`gates` 记录“默认值替换/情景差/封顶/求解区间”；报告区分“已登记门槛”与“无”。或删除该断言文案，避免误导。

### P0-3 UI 仍宣称“±15%–20% 误差”（与已更正的报告/验收文档冲突）

- `client.js:154`（中文）、`client.js:371`（英文）`disclaimer: '模型输出，不构成投资建议。误差边界约 ±15%–20%。'`，渲染于 `client.js:4131`。
- `docs/llm/business-acceptance-20261122.md:37` 明确记录“删除报告中没有统计依据的 ±15%–20% 误差……”，`tests/test_report_smoke.py` 断言报告 markdown 不含该串；**但页面仍显示**。
- 影响：对用户给出无来源量化精度承诺；与报告口径不一致。属于「硬编码门控/声称」直接违规。
- 建议：删除该数字或改为“无统计误差估计”；同时把 `client.js` i18n 文案纳入 report 同源校验测试。

### P0-4 报告/前端按写死的 hurdle 与年份渲染

- `report.py:812-832`：表头固定“5% hurdle / 7% hurdle / 9% hurdle”，`prices.get(0.05/0.07/0.09)`，对照列固定 `prices.get(0.07)`。
- `report.py:844/874/878/902-903/948-949/1028`：终值交叉核对直接以 `0.07` 折现并写“7%”。
- `client.js:51/268` `'7% DCF'`、`client.js:57/274` `'2032 终点'`（实际日期另附，但标签固定）、`client.js:94-99/168/311-317/385` “7% 买入价/5% 卖出价/5%–9% 区间/仅满足 5%，不满足 7%”。
- `client.js:3952-3954`：隐含折现率上色仍以 `>= 0.07`（买）/`>= 0.05`（持有）判定，不读配置或 summary 的 buy/sell。
- `cli.py:319`：`7%_buy` 标签固定。
- 影响：用户改门槛后，报告数字、颜色、标签互相矛盾；`2032` 在 2027 年后变为错误年份。
- 建议：summary 下发 `hurdles/buyHurdle/sellHurdle/lastForecastYear`，前端/报告全部动态化；删掉 DICT 中带数字的固定标签，改为模板占位。

### P0-5 `gates_20261114.md` 声称已删除的硬 bound，仍有等价物

- `history.py:25`：`payouts = [v for v in history.series("payout") if 0.0 <= v <= 1.5]` 静默剔除 >150%/负值的派息率；`index.js:266` 同样过滤 `<=1.5`。`docs/llm/proj4llm.md:270` 声称“移除历史派息率 0～150% 过滤”，与实际不符。
- `valuation.py:295`：金融回购上限 5% 权益（仅注释与报告一句说明，无命名常量/来源/复核日/测试）。
- 建议：恢复不过滤的展示（异常值应显示），或将其登记为 `policy` 规则并在报告可见；回购上限提为 `policy` 常量并补测试。

### P0-6 核电情景回退与 rationale 文案不一致

- `drivers.py:540`：`util_low, util_base, util_high = 0.92, 1.0, 1.05`；`drivers.py:544`：`tariff_low, tariff_base, tariff_high = 0.97, 1.0, 1.03`。仅在 panel 无 KPI 点位时触发，无来源/注释/文档/测试。
- 同函数 `rationale` 仍写“7年P20水平/中位数/P80水平”（`drivers.py:549-557`）——在没有历史分位、使用固定回退时，文案会误导为“基于历史分位”。
- 建议：回退值提为命名规则的 `policy`（含 rationale），并在触发时把 rationale 改为“无历史数据，使用固定研究情景假设”。

### P0-7 ETF 参数多源/写死

- `pipeline.py:128`：`horizon = 7` 写死，不读 `settings.forecast_years`（CLI `--forecast-years` 对 ETF 静默无效）。
- `providers/etf.py:638`：`terminal_growth = {"low": 0.01, "base": 0.025, "high": 0.025}`，未 import `models.PERPETUAL_GROWTH`；`pipeline.py:344-346` 文案又重复 1%/2.5%/5%/7%/9%。
- `providers/etf.py:48-49` `MIN_HISTORY_YEARS=7`、`MIN_TRADING_DAYS=60`（命名但 60 天来源未记）；`etf.py:283` 股息率接受区间 `0<dy<0.30`；`etf.py:592` PE 偏离 `>50%` 仅 warning；`etf.py:249/301` 6 类×10 页、`timeout=20`。
- 建议：ETF 与个股共用 `PERPETUAL_GROWTH` 与 `forecast_years`；把“低情景 1%”登记为具名政策假设并给出处；分页/阈值提为常量。

---

## 2. A 类：估值/政策门槛（会改变价格、结论或通过/拒绝）

> 状态：命名 = 是否有具名常量；来源 = 代码注释或 docs/llm 是否有依据；测试 = 是否有锁定数值/行为的回归。

| 位置 | 值 | 作用 | 命名 | 来源 | 测试 | 判定 |
|---|---|---|---|---|---|---|
| `config.py:20-23` | 0.07/0.05/0.09、(0.05,0.07,0.09) | 主门槛与价格网格 | 字段 | docs 多处 | 部分 | 与自定义断链（P0-1） |
| `config.py:61-72` | 同值再写一遍 | `settings_for` 默认 | — | — | — | 双源 |
| `cli.py:456-458` | 同值再写一遍 | CLI 默认 | — | — | — | 双源 |
| `workbench.py:357/490` | `[.05,.07,.09]` | 工作台兜底/补格 | — | — | — | 双源 |
| `index.js:470-473` | '0.07'/'0.05'/'0.09' | 摘要兜底键 | — | — | JS 测试？ | 双源 |
| `client.js:3952-3954` | 0.07/0.05 | 隐含 IRR 上色 | — | — | — | 未随配置 |
| `report.py:812-832` | 0.05/0.07/0.09/0.07 | Hurdle 表/对照 | — | — | 未覆盖自定义 | 未随配置 |
| `report.py:844/874/878/902-903/948-949/1028` | 0.07 | 终值交叉核对 | — | — | 未覆盖自定义 | 未随配置 |
| `models.py:22` | 0.025 | 永续增长默认 | ✅ | 注释仅“two-stage DDM”；docs 2.5% 政策 | `test_valuation.py:106` | 可接受，但需 review 日期 |
| `paths.py:10` | 3 | 过渡期观察数 | ✅ | 注释“Research policy 2026-11-14” | `test_projection_paths.py:83` | 合格样式 |
| `drivers.py:1630` | 3 | 过渡期回退 | ❌ 字面量 | — | — | 未 import 常量（P1） |
| `valuation.py:255` | 7 | forecast 二次默认 | ❌ | — | — | 与 config 双源 |
| `drivers.py:49` | 0.25 | 银行/油气税 | ✅ 命名 | 无注释；docs 仅油气增量税 | 公式测试 | 来源不足 |
| `drivers.py:50-56` | 7.0 | 银行拨贷比→贷款代理 | ✅ 命名 | 4 行注释 | 公式测试 | 可接受，需敏感性 |
| `drivers.py:73-91` | 65；70/75/80/85；20/25/30/35/40%；0/.25/.75/1.5/2.5 | 石油特别收益金 | 函数内联 bracket | docstring 引 MOF | `test_driver_models.py:211-217` | 合格但建议规则化 |
| `valuation.py:272-283` | 2%/90%/7%/2% | 银行风险告警 | ❌ | 7% 注释称“名义GDP参考增速”，无引用 | 无 | 需命名/来源 |
| `valuation.py:295` | 0.05 | 回购现金上限 | ❌ | 仅注释；报告一句说明 | 无（仅测消耗） | 需 policy 规则 |
| `valuation.py:551-557` | -0.25..0.35 等 | 隐含增速求解区间 | ✅ 常量映射 | 无 docs | 仅正例 | 输出 None vs 数字，需补边界测试 |
| `valuation.py:778/793-794/804-805` | 0.001..1.0 / 0..0.30 / -0.25..0.35 | 隐含 ROE/增速求解 | 部分 | 无 | 仅正例 | 同上 |
| `diagnostics.py:219,329` | `[]` | gates 永不登记 | — | — | — | P0-2 |
| `diagnostics.py:260-263` | 50/50、min/max | 基准/低/高增速构造 | ❌ | docs gates:10-12 有文字 | `test_diagnostics.py` 仅断裂场景 | 有文档、无命名/无 gate 记录 |
| `investor_tax.py:25` | "2026-11-22" | 政策核验截止 | ✅ | 法规 URL/文号 | `test_investor_tax.py` | 过期需手工改；当前日期已过，默认拒绝并需显式延续（设计如此） |
| `investor_tax.py:26` | 0.20 | 内地个人港股通预提 | ✅ | 两份税文 | 测试 | 合格；但无到期建模（`stated_expiry=None`） |
| `investor_tax.py:13-24` | 文号/URL/生效日 | 政策注册 | ✅ dict | 代码内 | 测试 | 合格样式 |
| `drivers.py:326` | 12-31 | 核电自然年校验 | ❌ | — | 有 | 可提为常量 |
| `pipeline.py:128` | 7 | ETF 显式期 | ❌ | docs 7 年 | `test_etf` 假设 7 | 应读 settings |
| `pipeline.py:426-437` | 币种白名单 | 未知币种停止估值 | ✅ 集合 | docs fixes:50 | 无枚举测试 | 建议测试 |
| `identity.py:24-32` vs `autoprovider.py:56-58` | 4/8→BJ vs 只认 6/9/0/3 | 交易所后缀规则 | 两套 | — | 无 | 北交所自动识别被拒（规则不一致） |
| `util.py:73-84` | 6 月/次年 2 月规则 | 财年标签 | ❌ | — | — | 仅对 12/3 月财年正确 |
| `industry.py:61` | 7 | 行业面板年限 | ✅ | — | — | 与 config 双源 |
| `providers/etf.py:48-49` | 7 / 60 | ETF 最小历史/交易日 | ✅ | — | `test_etf` | 60 天来源未记 |
| `providers/etf.py:283/592` | 0.30 / 0.5 | 股息率接受/PE 偏离告警 | ❌ | — | — | 需命名/来源 |
| `providers/eastmoney.py:429/484/462/890` | 0.20/0.03/0.005/0.05 | 股数 20%、EPS 3%、毛利 0.5pp、派息 5pp 容差 | ❌ | — | 部分 | 数据质量门槛应集中 |
| `cache.py:84-100/286/372/288/320` | 15m/1h/24h；45s；429；0.8×n | 缓存新鲜度/网络策略 | 部分命名 | — | 无 | 已影响“当日价格”可信度 |

（同组：`drivers.py` 各 profile 的参数默认、`industry.py` 百分比启发式、`valuation.py:1065` 分类保护、`report.py:167/182/2561/2580` 3% 告警、`repository.py:158/168/415` 20%/3% 口径容差。完整清单见附录 A。）

---

## 3. B 类：模型默认值与情景假设（不阻断运行，但直接改估值）

| 位置 | 值 | 作用 | 问题 |
|---|---|---|---|
| `valuation.py:96/102/108` | 0.08 / 0.75 / 0.45 | 非金融历史缺失默认净利率/FCF 转化/派息 | 无名、无来源、无测试；报告 rationale 会把默认写成“历史中位数” |
| `valuation.py:172/174` | 0.09 / 0.40 | 金融默认 ROE/派息 | 同上 |
| `valuation.py:109` | 0.02（energy/consumer）/0.015（其他） | 净利率情景差 | 无名、无 docs、无测试 |
| `valuation.py:119-126` | ±0.10 | 低/高 FCF 转化率、派息率 | 同上 |
| `valuation.py:177-182` | -0.04/+0.02、±0.10 | 金融低/高 ROE、派息 | 同上 |
| `drivers.py:975-976` | 0.0 / 1.0 | 缺 payout/fcf_conversion 时默认 | 静默；100% 现金转化 |
| `drivers.py:540/544` | 0.92/1.0/1.05；0.97/1.0/1.03 | 核电情景回退 | P0-6 |
| `drivers.py:511` | 0.0 | 无拨贷比历史→0 | 银行额外拨备偏低 |
| `drivers.py:1613-1621` | 0/1、0/1.0、1.0 | 油气低/高 reserve_replacement 等 | 有 assumptions 文本，无来源 |
| `models.py:360-372` | g=0.025、basis=dps、net_debt=0、mode=perpetual、tail=0 | Projection 默认 | 未显式赋值时“失败开放” |
| `models.py:390` | fx_current=1.0 | 汇率默认 | 直接构造 API 时可能静默 1:1 |
| `coal_reserves.py:144-146` | 0（`.get(key, 0)`） | additions/retirements/development 缺省 | 缺失=0 的静默语义 |
| `coal_reserves.py:299-310` | 12/9、12/10 | 前三季/10 月年化 | 季节性/停产不调整 |
| `mineral.py:62-65` | min/median/max；12/months | 矿种情景/年化 | 学理说明缺 |
| `coal_succession.py:118/140` | elasticity、单位盈利线性外推 | 煤价→利用率/单位现金 | YAML 注明弹性为研究假设；线性外推未明示 |
| `oil_reserves.py:32-34/56/58` | CNY 限定；fx=data["usd_cny"]；upstream=1.0 | 油气模型币种/汇率/分部默认 | 历史固定汇率 7.1429；非 CNY 直接拒绝；无分部时全部归上游 |
| `providers/etf.py:638` | 0.01/0.025/0.025 | ETF 终值 g | 与 PERPETUAL_GROWTH 双源 |
| `providers/sec.py:217` | -8 | SEC 年数 | 与 7 年窗口不一致 |
| `providers/eastmoney.py:380-584` | main[-10:]、/10、6 列债务 | A 股取数/债务近似 | 10/8/7 窗口不一致；债务为近似 |
| `providers/stockanalysis.py:109-183` | ×1e6、`period_end=f"{year}-12-31"` | 新加坡/日本 | 假定时点、5 年窗口 |
| `industry_kpis.yaml:386` | displaced_existing_fraction 0.5 | 神华新街替代比例 | 无来源说明（见 YAML 节） |
| `industry_kpis.yaml:763-789` | 2.23%/0.8/15/30/6.53%、56/60/12.64M 等 | 核电融资/建设假设 | 单一公司代理全行业；来源齐但耦合未提示 |
| `industry_kpis.yaml:208-212,297-301` | 弹性 1.0、价格/成本/产能 | 中煤/陕煤接续表 | 来源含“研究假设”，但情景只由价格驱动（盈利锚固定）需明示 |

---

## 4. C 类：数据源、接口、缓存（架构集中度最差）

### 4.1 硬编码的 URL 与上游契约

| 文件 | 常量 |
|---|---|
| `providers/eastmoney.py:27-39` | EM_BASE、EM_REFERER、A_MAIN/A_INCOME/A_BALANCE/A_CASHFLOW/A_DIVIDEND、HK_MAIN/HK_INCOME/HK_BALANCE/HK_CASHFLOW |
| `autoprovider.py:26-32` | EM_BASE（**重复**）、PUSH_BASE、PUSH_BATCH、PROFILE_REPORT、BOARD_REPORT、HK_PROFILE_REPORT、HK_MAIN_REPORT |
| `providers/etf.py:26-31` | FUND_BASIC、FUND_F10、INDEX_LIST、INDEX_DATA、GROUP_LIST + 完整 POST payload |
| `providers/sec.py:20-28` | SEC_FACTS、SEC_TICKERS、KNOWN_CIK（KO/MUFG）、FORM_TYPES |
| `providers/yahoo.py:14` | CHART 模板 |
| `providers/stockanalysis.py:85-108` | 4 个页面 URL |
| `cache.py:37-42` | Chrome/124 UA、SEC UA（**占位邮箱**）、CACHE_SCHEMA_VERSION |

### 4.2 分页/字段/窗口/容差

- 东财 A：`pageSize=500`（`eastmoney.py:308`）、`main[-10:]`（:380）、`cash_per_10/10`（:371）、6 列有息负债（:65）。
- 东财 HK：`pageSize=100`（:589）、HK 银行/保险兜底按 `12-31` 逐年回查 `current_year-7..-1`（:651-652）。
- 字段名契约：A/H 收入/净利/EPS/权益/CFO/Capex/派息/ROE 的 fallback 顺序（`eastmoney.py`、`sec.py:101-110`、`stockanalysis.py:72-78`）。
- 容差：股数字段差 20%、EPS 隐含股本 3%、毛利率 0.5pp、ROE 差 3%、派息差 5pp、A/H 毛利率 0.5pp（`eastmoney.py:429/484/462/804/845/865/890`）。
- Yahoo：月度 bar 最近邻 ±45 天（`yahoo.py:39`）、`10y`/`1mo`、`date.today()`、`USD{ccy}=X`。
- ETF：6 类×10 页、`timeout=20s`；指数代码规则 `399→SZ / 930,931,932,950,H→CSI / 其余 SH`（`etf.py:376-383`）。
- autoprovider：港股报表币种兜底 **`REPORT_DATE='2025-12-31'`**（:317，永远不会自动更新）；同行市值 `<目标×1%` 剔除（:465/634）；描述截断 260/320。
- 缓存：TTL 15m/1h/24h（`cache.py:84-100`）；`timeout=45`（:286/372）；重试 3 次、429 与普通错误使用**两套**退避（`2+2n` vs `0.8(n+1)`）；`allow_stale=True` 默认返回旧数据。

### 4.3 公司/身份数据写在代码里

- `universe.py:47-303`：14 家公司静态元数据（含 `scale_hint_usd_bn` 无 as-of、D05 手工 CSV 指针、MUFG sec_ticker）。
- `universe.py:305-332`：3 组 `PEER_GROUPS`、3 组 `DUAL_LISTINGS`（HK key 5 位 vs yahoo 4 位）。
- `risk.py:7-229`：13 家公司 39 条风险文本；其中 **600900.SS 不在 `universe.COMPANIES`**（陈旧条目），部分 universe 公司无风险条目。
- `identity.py:18,62-79`：中广核 003816/1816 特例；`normalize_listing` 的交易所推断与 `autoprovider` 不一致（北交所）。
- `events/` 仅 2 个种子文件（000858、600750），事件数据在 YAML（较好）。

---

## 5. D 类：单位/日期/精度（容易一错就是数量级）

- 1e6/1e8/1e9 换算散落：`coal_reserves.py` 7 处 1e6 + 2 处 1e8、`coal_succession.py` 6 处、`oil_reserves.py` 11 处、`nuclear.py:373`、`etf/stockanalysis`、`drivers.py` 多处；无共享单位函数。
- `365.25` 年化：`diagnostics.py:59/185`、`history.py:19`、`models.py:237/266/281`、`index.js:214`；`365` 与 `365.25` 混用。
- 月份换算 12/9、12/10、12/months、`divmod(year*12+month-1+months, 12)`、`index//12` 分散在 coal/mineral/nuclear/oil。
- 百分数归一化启发式：`industry.py:433-434` `unit=="%" & abs>1 → /100`（1.0 边界歧义）；东财/stockanalysis 固定 /100。
- 日期切片 `[:10]`、`[:7]+"-01"`、`min(day, monthrange)`、`date(year,12,31)` 假定时点等。
- 展示精度：`client.js:506`（JPY 0 位、其他 2 位）、`:545`（≥1000 用整数）、`:553-563`、`:1059`、`:1281`、`:1395`、`:1516`、`:2136`、`:2178`、`:2776`、`:2926`；`report.py` 中大量 `:.1%`/`:.2f`。

---

## 6. E 类：展示与字符串（数量最大，风险集中在误导/漂移）

- `client.js:26-464` **428 条 i18n 词条**（zh+en），其中约 60 条含写死数字：`subtitle`（3–5 家/7 年）、`placeholder`（601088/600036/D05.SI/8306.T）、`buy7`/`sell5`/`verdict*`/`hurdleBand`/`chartHeat*`/`meetsHurdle`、`dcfEnd: '2032 终点'`、`disclaimer ±15%–20%`、`emptyHint 20–60 秒`。
- `client.js:494-535`：`CURRENCY_SYMBOL`（与 `util.py:9` 重复）、`MARKET_COLORS`、`SCENARIO_COLORS`。
- `client.js:4138+`：整段 CSS（尺寸/颜色/字体），属展示常量；不计入行为审计。
- 图表几何常量：`width/height/pad/0.10 边距/0.02 ROE 边距/1.10/1.12/0.5/0.001 Tick` 等约 900 个数字（`client.js` 1,066 数字的绝大多数）。
- `index.js`：`MAX_BODY_BYTES=4MB`、`STDERR_TAIL_BYTES=5000`、`DEFAULT_TIMEOUT_MS=300s`、`AUTH_TTL_MS=5min`、`CACHED_RESULT_TTL_MS=24h`、HTTP 405/422/500/503、并发 2 个研究。
- `report.py`：2,164 条字符串字面量（表头、来源文本、风险/边界说明、数字模板），其中夹杂 `7%/5%/9%`、`七年`、`±` 等；`risk.py:231-237` 的“7年中位数”与实际 `diagnostics` 去极值均值/金融最近 3 年不一致。
- `locale/zh.json`、`locale/en.json` 与 `client.js:DICT` 是否存在重复需要单独核对（本次未逐条比对）。

---

## 7. YAML 数据常量（业务数据外置，质量分层）

| 文件 | 叶子 | 数字 | URL | 日期 | 评价 |
|---|---|---|---|---|---|
| `engine/data/industry_kpis.yaml` | 1,083 | 466 | 177 | 50 | 大部分 KPI 有 source；机组行/交易字段有缺口 |
| `engine/data/mineral_kpis.yaml` | 127 | 49 | 5 | 25 | 有 source；`calibration_earnings` 同名异义/异单位 |
| `engine/data/events/000858.SZ.yaml` | 11 | 5 | 1 | 3 | 事件快照，状态 reviewed |
| `engine/data/events/600750.SS.yaml` | 42 | 14 | 1 | 2 | 部分 needs_review / consideration null |

**来源缺口（重要）**

- 核电 `units`（`industry_kpis.yaml:537-547,580-588`）：18 行机组中多数**无行级 source**；7600/7300 小时是模型假设，只在父级 notes 提一句；仅漳州 ZZ1/ZZ2 有行级来源。
- `development_project`（`industry_kpis.yaml:377-387`）：`displaced_existing_fraction` 0.5/1.0/0.0、`ramp_years`、`mine_reserve_mt_already_in_group=940` **无逐项文字依据**；0.5 是神华估值最敏感的替代假设之一。
- `000958 transaction`（`:733-754`）：仅交割日有 `closing_date_source`，其余靠注释。
- `mineral_kpis.yaml`：`allocation` 1/3、2/3 为假设（notes 提及）；`calibration_earnings` 在 2099.HK 是分部利润（千美元级），在 000893 是 EPS，同名异义。
- `nuclear_estimation`（`:763-789`）：loan_rate 2.23%、debt_fraction 0.8、repayment 15、existing_remaining_years 30、maintenance/depreciation 6.53%、三种技术造价/工期/寿命——**来源完整**，但是单一公司（山东核电）参数被用作全核电代理；`existing_remaining_years` 同时控制在运寿命与投资收益窗口，YAML 未提示耦合。
- 煤炭 succession（`:206-273,295-360`）：来源=policy 文本+项目 PDF，弹性 1.0 与研究性 ramp 已注明；但“情景仅由价格驱动、盈利锚固定为 2026 前三季年化 EPS”未在 YAML/报告明示。

**YAML 中不存在** `hurdle/perpetual_growth/forecast_years/transition_years/ttm` 等模型常量——这些仍全部在 Python，说明“数据外置”只完成了公司/KPI 层，模型策略层没有配置化。

---

## 8. 复现与原始产物

```powershell
# 全量扫描（只读，产物在 .tmp/audit/）
cd E:\CodeBases\dsh-plugins\packages\xborder
$env:PYTHONUTF8='1'
E:\CodeBases\dsh-xborder\.venv\Scripts\python.exe -X utf8 .tmp\audit\scan.py
```

原始清单（未提交、被 .gitignore 忽略）：

| 文件 | 内容 |
|---|---|
| `.tmp/audit/python_literals.json` | 12,923 条 Python 字面量（file/line/kind/value/context/source） |
| `.tmp/audit/python_module_constants.json` | 109 条模块级常量 |
| `.tmp/audit/js_constants.json` | 606 条 JS 命名赋值 |
| `.tmp/audit/js_numbers.json` | 1,213 条 JS 数字 |
| `.tmp/audit/js_urls.json` / `js_dates.json` | JS 中的 URL / ISO 日期 |
| `.tmp/audit/yaml_leaves.json` | 1,263 条 YAML 叶子 |
| `.tmp/audit/custom-hurdle.json` | P0-1 自定义 hurdle 复现收据 |

人工复核范围：`engine/xborder/` 15 个核心文件 + 20 个数据/专题文件 + `index.js`/`client.js`/`codex`/`scripts` + 4 个 YAML。约 410 条按 A–E 归类；本文列出高风险与代表性条目，完整逐文件行号清单见 `.tmp/audit` 原始 JSON 与下列文件行号索引。

---

## 9. 建议（按优先级）

**P0（先修，影响结论正确性）**

1. 修 `hurdle_grid ↔ buy/sell/sensitivity` 断链；所有标签/表格/颜色从实际配置或 summary 下发值渲染（消除 5/7/9、7%、2032 字面量）。
2. 删除 UI `±15%–20%` 误差声称，并给 `client.js` i18n 加“报告同源”测试。
3. 让 `gates` 真正记录默认值替换/情景差/封顶/求解区间；否则删除报告“没有触发硬编码截断”的断言。

**P1（模型可信度）**

4. 建 `engine/xborder/policy.py`（或 `consts.py`）统一登记：情景差、历史缺失默认、核电回退、ETF 终值/增长、回购上限、求解区间、敏感性步长——沿用 `RuleSpec(key,value,source,rationale,review_by)`，并在 summary/report 输出中暴露。
5. 清掉双源：`transition=3`、`forecast=7`、`PERPETUAL_GROWTH`、`0.07/0.05/0.09`、`1.5` payout 过滤；`history.py` 与 `index.js` 的 1.5 过滤需与 docs 对齐。
6. 数据/身份层外置：`universe.COMPANIES/PEER_GROUPS/DUAL_LISTINGS/risk.RISKS` 迁到 YAML；补 600900 陈旧条目；统一 A/H key 与交易所后缀规则（含北交所）。
7. 数据源集中：`sources.py` 存放 URL/reportName/分页/TTL/timeout/容差；SEC UA 改真实联系方式；港股币种兜底改为按最新报告期而非 2025-12-31；`EM_BASE` 去重。

**P2（治理与防回归）**

8. 把扫描器固化为 `scripts/audit_constants.py`，CI 对 `engine/xborder` 与 `client.js/index.js` 做“新增数字门控必须登记”的 diff 检查（白名单：几何/格式化）。
9. 给 A 类每个门槛补“去掉它会发生什么”的回归/敏感性用例；敏感表、隐含指标、报告交叉核对都走同一配置源。
10. 清理发现的小缺陷：ETF `continue` 无效语句；`risk.py` 600900；`models.Projection` 默认“失败开放”；`manual.py` 默认 SGD；`dcfEnd` 固定年份。

---

## 附录 A：按文件的行号索引（A–E 汇总，节选）

> 完整机读清单见 `.tmp/audit/*.json`；下列为人工归类后的关键行号。格式：`文件:行 值 分类`。

**config** 18-19 7/7 A；20-23 0.07/0.05/0.09/grid A；30/32/35 校验 E；61-72 重复默认 B。
**policy** 34-51 0.05×3 A（合格样式）；24 review_by 不可见 A。
**paths** 10 3 A；26 回退 B；36-37 默认现金/发行价 A；48 线性过渡 B。
**model_specs** 37/48/57/67/74/81/89 敏感性步长 B；110-129 单位/文案 E。
**valuation** 96/102/108/172/174 默认 B；109/119-126/177-182 情景差 B；150/189 0.025 A；255 7 B；272-283 告警 D；295 5% A；468-517 求解 E；551-557/753/778/793/804 区间 B；886-887/911-913 缺格 A；952-1004 敏感性 B；1083-1087 标签 D。
**cashflow** 14 金融集合 E；22-140 终值/适用性 A（有文档/测试）；37 文案 D。
**drivers** 49 0.25 A；50-56 7.0 B；73-91 特别收益金 A；152-168/171 分位 B；403/415/421 核电默认 B；511 拨备默认 B；540/544 回退 B；975-976 默认 B；1008-1013 油锚 A；1102-1104 尾期 A；1176-1181 税 A；1434 7500 D；1479/1496/1531 g A；1604 政策文本 A；1613-1621 油气 B；1630 3 B。
**diagnostics** 33/194/251 去极值与窗口 A；219/329 gates A；223-239 0.05 A；260-263 50/50 A；292-304 置信度 D。
**events** 25-45 目录 C；99-101/117-126 事件门槛 A；263/269 月数 E。
**history** 25 1.5 B/D；92/104/117 5 年中枢 D；173 100 D。
**repository** 60-61 D05 特判 C；158/168/415 20%/3% C；346 7 年 A；488-506 同行评分 B；641-667 5/3/4 选择 B。
**pipeline** 128 7 A；142 grid A；426-437 币种 A；544 驱动失败停 A。
**cli** 454-458 7/7/0.07/0.05/0.09 A；319 7% D。
**risk** 7-229 公司文本 C；231-237 “7年中位数” D。
**investor_tax** 13-26 政策/20%/核验日 A；148 无到期 A；245-266 恒定税率 B。
**nuclear** 21-28 缓存 C；78-85 二分 E；128-139 参数 A/B；179/205-256/310-311/360/396-398 融资/寿命 B；441 归母换算 D。
**coal_reserves** 48-55 尾期 A；144-146 缺省0 B；152-157 许可期 A；246-257 二井外推 B；299-310 年化 D；337/424 CNY C；381-389 现金代理 B。
**coal_succession** 33-49 接续表 A/B；93-105 窗口 E；107-111 储量分配 B；118/140 弹性/单位 B；149-166 尾期 B。
**mineral** 11-41 关键词 C；62-68 情景/分配 B；84-94 储量桥 B。
**oil_reserves** 10-34 代理/CNY/fx C；49-147 换算 D；58 upstream=1 B；91-105 接续/税 B；123 折现年 B。
**industry** 28/53-59/61/66/75-124/331-344/359-372/423-458 数据与口径 C/D；589 000958 文案 E。
**identity** 18/22-39/51-79/83-90 身份规则 C。
**universe** 21-23 ETF 前缀 A；47-303 公司表 C；305-332 组 C；338-348 映射 E；351-387 默认币种 C。
**autoprovider** 26-36/46-66/117-192/194-237/262-390/392-521/530-663 接口与分类 C；317 2025-12-31 C。
**cache** 37-42 UA A/C；84-100 TTL C；242-394 重试/超时 C。
**util** 9-27 币种 E；61-70 日期 C；73-84 财年 B；113-130 CNY 默认 C。
**models** 20-22 g A；204-207 7 年 B；225-281 365.25 D；360-372 默认 B/E；390 fx E。
**providers/eastmoney** 27-39/65/120-127/269-293/303-332/334-376/589-644/646-744 契约 C；380-584/746-954 容差与 fallback C/D。
**providers/etf** 26-49/77-383 接口 C；391/442-488/620-638 窗口/情景 B；650-655 精度 E。
**providers/sec** 20-28/43-110/204-237/251-301 CIK/字段/窗口 C。
**providers/manual** 21-53 字段/默认 SGD/来源 C。
**providers/yahoo** 14/37-40/59-129/140-167 接口/最近邻/汇率 C。
**client.js** 15-19 路由 C；26-464 DICT 428 条 D；494-535 币种/颜色 E；506/545-563/570-573 精度/刻度 D；630-1017/1199-1468/2120-2601 图表几何 E；3952-3954 门槛 D；4138+ CSS E。
**index.js** 27-42 路径/限制/超时/TTL C；214 365.25 D；266 1.5 B；444-445 模式/口径 D；470-473 0.07/0.05/0.09 A；1052 并发2 E；1085 状态码 E。
**codex/workbench.mjs** 12 个数字（协议/超时）E。
**YAML** 见第 7 节。

---

## 附录 B：与既有文档的关系

- `docs/llm/gates_20261114.md`：记录了增长/派息硬 bound 的删除；**本次发现与之不符的残留**：`history.py:25`/`index.js:266` 的 1.5 过滤、`valuation.py:295` 的回购 5% 封顶、`valuation.py` 的默认值/情景差（从未被登记为 gate）。
- `docs/llm/perpetual_20261113.md`、`etf_20261113.md`、`terminal_reserve_20261114.md`：解释了 2.5%/7 年/有限尾期，是 `PERPETUAL_GROWTH` 与 ETF 1%/2.5% 的依据；建议在代码中引用这些文档路径或 review 日期。
- `docs/llm/business-acceptance-20261122.md:37`：已声明删除 ±15%–20%；**UI 未同步**（P0-3）。
- `docs/llm/proj4llm.md:270`：已声明移除派息率 0–150% 过滤；**代码未同步**（P0-5）。

---

## 10. 最新版本（2026-11-27 晚）状态更新

工作区在本文完成后又有一次大改（未提交：42 改 + 15 个未跟踪文件）。对本文 P0 的复核结果：

| 项 | 状态 | 证据 |
|---|---|---|
| P0-1 自定义 hurdle 断链 | **已修** | `config.py:24-48` 自动把 buy/sell/sensitivity 并入 `hurdle_grid`；`report.py:794-814` 按 `bundle.hurdles["grid"]` 渲染；`cli.py:279-292` 标签动态；实测 `--buy-hurdle 0.06` → grid 0.05/0.06/0.09、buy 157.05、zone=buy |
| P0-2 gates 空壳 | **部分**：误导文案已删（`_gate_table` 空时返回空），但 `diagnostics.gates` 仍未填充 | `diagnostics.py:219,329`；`report.py:559-570` |
| P0-3 UI ±15–20% | **已删** | `client.js` 检索无 ±15/2032/5%–9%/7% DCF |
| P0-4 固定 hurdle/年份渲染 | **已修**（自定义利率测试覆盖判色、图例、DCF 表） | `tests/workbench.test.mjs`「custom role rates drive…」；`report.py` 动态 hurdle 表 |
| P0-5 默认值/门控残留 | **部分**：1.5 派息过滤已删；默认净利率/转化率/派息率、情景差、回购 5% 封顶仍是内联魔数 | `valuation.py:96-103,172-174,299` |
| P0-6 核电回退与文案 | **已修**：回退系数外置 YAML 并注明「缺少可用历史基准…系数」 | `drivers.py:554-570`；`industry_kpis.yaml:815-819` |
| P0-7 ETF 参数 | **已修**：`horizon=settings.forecast_years`；低情景增长提为 `LOW_TERMINAL_GROWTH`，其余用 `PERPETUAL_GROWTH` | `pipeline.py:128`；`providers/etf.py:49,638-641` |

其他变化与遗留：

- 新增统一固定人民币折算表 `engine/data/valuation_fx.yaml`（来源：Yahoo 2026-11-12，注释说明）；`repository.py` 历史/当前价格统一按固定表折算，不再取 Yahoo 历史 FX。油气的 `industry_kpis.yaml:42,171 usd_cny=7.1429` 仍按披露期均值用于公司现金流，两套口径需明确区分。
- `index.js` 删除 JS 侧自算（metrics/central/FX），改为信任 Python 输出；旧缓存结果（24h）若缺 `hurdles/current_price_cny/central` 会显示空白直到刷新。
- 新增未跟踪模块：`business.py`、`coal_business.py`、`coal_succession.py`、`fx.py`、`insurance_parts.py`、`nuclear_business.py`、`unit_sales.py`、`valuation_fx.yaml` 及 6 个测试文件——提交时必须 `git add -A`。
- 核电时点保护改为「最新已披露中期余额 → 报价日」的 pro forma 桥（`nuclear.py:96-100`、`drivers.py:1296-1330`），`nuclear_timing_conflict` 只保留结构/自然年/报价早于披露的检查；000958/601985 因此恢复出价。对没有可用中报余额或事件不在项目表内的情形，仍需确认不会回到「旧财年 + 全年前瞻」错配（建议补一条针对性回归）。
- 实测（当前源码、隔离缓存，非页面验收）：000958 基准 7% 买入 3.19（pro_forma_nuclear）；601985 8.68（model）；601088 30.88；601898 5.57；600519 784.24（unit_sales）；01339 2.51（insurance_sotp，zone unknown）。这些是新模型输出，不等于业务验收通过。
