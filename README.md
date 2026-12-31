# 跨市场投研 · XBorder — DSH 插件

本仓库维护两个独立安装的 DSH 插件。根目录为跨市场投研，监控行情请单独安装 [日 K 看板](kline-board/README.md)。看板读取外部数据项目的缓存，不参与 XBorder 估值。根目录的 `npm run check`、`npm test` 和 `npm run pack:check` 覆盖两个插件，各自打包。

**1.8.0 营业额增量**　七年常规财务代理默认使用滚动收入和归母利润。首年新增收入和成熟净利率来自历史分布，第六年达到成熟净利率，第七年新增收入归零。默认期后零增长，工作台可修改逐年路径。资料不足时说明原因并保留原财务代理。原报告按保存参数重算。

A/H 普通股使用 TEK 共享的交易日历和腾讯行情解析。目标、同行和 A/H 对照按所选证券分别核对。腾讯失败后核对 Yahoo，再失败时从东方财富不复权日线同时取收盘价、汇总已结束月份的月末价。每个来源须通过证券、币种、收盘日、价格和历史数据核对。切换会在报告中注明。主行情缺失会停止估值，同行或另一上市地缺失只省略相应比较。腾讯和东方财富不复权月线用于历史倍数，缺复权序列时不提供历史全收益。

共享源码来自 TEK 的 `src/ah_quotes`。在 TEK 根目录运行 `python scripts/sync_ah_quotes.py ../dsh-xborder --write` 更新随包快照，去掉 `--write` 可校验一致性。安装 `engine/requirements.txt` 后可独立运行，无需 TEK 服务。

**1.7.3 行情与停价**　每只 A/H 普通股的报价链共用 30 秒、8 次网络请求预算。全链失败且仍有可重试的瞬时故障时，等待 3–5 秒，仅重试合格来源一轮。锁等待和退避占用预算，财务资料、同行及另一上市地各自取数，整份研究可能超过 30 秒。同缓存目录的进程按源协调限速、冷却和试探。冷却跳过不计入请求失败。

行情缓存最长 15 分钟，须通过内容哈希和收盘时点校验。盘中、未来或过期回执不得用于收盘价。离线不等待调度锁、不联网。强刷失败不会沿用旧价格，离线与强刷不能同时满足。报告会列出所用来源、报价日、缓存取数时间及历史全收益限制。

主行情缺失时，先看退出码和 `ah_quote_unavailable` 错误。CLI 用停价说明覆盖指定报告和 JSON，面板撤下上次结果，导出返回 `published=false`，不会覆盖已有导出目录。比较缺项查 `AH_SKIP`，报价过程查 `AH_SOURCE`。完整记录在原件 `caveats` 和导出回执中，旧版导出快照保留精简提示。详见 [1.7.3 发布说明](docs/llm/release_1_7_3.md)。

在 DSH Web UI 左侧栏打开 **跨市场投研**，输入证券代码并开始研究。普通股票报告按以下步骤生成。

1. 核验并选择最多 5 家可比同行，不足 3 家时如实说明；
2. 拉取最近最多 7 个完整财年的经营、估值与股东回报数据，缺项留空；
3. 按专用行业模型、明确标注的财务代理或保守核心字段路径做三情景预测，仅四类硬条件停止公司股票估值；
4. 计算 5% / 7% / 9% hurdle 对应的买入价；
5. 在面板中展示结论、价格纪律、情景表和完整 Markdown 报告。

面板研究无需 CLI。需要将同一次计算的结果交给其他程序时，可使用下面的导出接口。

## 期权对冲研究

面板在「组合研究」旁。支持沪深300（510300）、中证500（510500）和创业板（159915）的场内 ETF 期权。持有同一只 ETF，按实际单位部分备兑卖购、等张买沽组成领口，再等张买高行权价沽、卖低行权价沽组成熊市价差。两组分开记账，另列合并张数。没有下单、定时抓取或自动换仓。

「历史回测」按所选 ETF 独立运行，默认和最长均为最近五年。结束日须为已收盘交易日。510300 期权于 2019-12-23 上市，510500 和 159915 期权于 2022-09-19 上市。请求起点早于上市日时，只回放上市后的实际交易日，标记不完整。完整 ETF 日线不能证明期权历史完整。查看 `coverage` 的请求日数、上市前日数、真实盯市起止日和交易所公告。

只用市场数据和合约结构选仓，不读取企业财报或基本面估值。在「策略筛选」和「收益模拟」查看同一组候选。标的技术指标包括 MA20、MA60、20 日年化历史波动率和距 60 日高点的涨跌幅。每笔信号按当日可见的收盘和除息计算，遇折算或不足 60 个连续交易日暂停相应指标。均线只作观察，未引入择时阈值。到期时间价值归零，实值期权保留内在价值。

首根日线可能晚于挂牌。若当日缺挂牌条目，按交易所清单和早期挂牌记录核实。沪市未调整标准合约可用相邻交易日清单、标准交易代码和同月已核实的购沽条款交叉核对；结果在 `listing_checks` 和可见说明中列出。无法核实或发生冲突时停止相应计算。持有期间份额折算会暂停回测，上市前折算不影响上市后的固定份额。

净收益的分母为 ETF 底仓市值。手续费和滑点必须填写，显式填零会标注影响。以下为研究示例，不是券商费率。

在 `engine/` 目录使用 Python CLI。输出目录应已存在。

```powershell
python -m xborder options chain 510300 --json chain.json --out chain.md
$inputJson = '{"params":{"shares":100000,"fee":2,"slip":0.0001}}'
$inputJson | python -m xborder options screen 159915 --input - --json screen.json --out screen.md
$inputJson | python -m xborder options backtest 510300 --input - --json history.json --out history.md
$inputJson | python -m xborder options backtest 510500 --input - --json csi500.json --out csi500.md
$inputJson | python -m xborder options backtest 159915 --input - --json chinext.json --out chinext.md
```

- 输入接受 `--input 文件.json` 或标准输入。面板的 `POST /xborder/options` 用同一 JSON，另传 `operation` 和 `symbol`。可传日期 `start`（仅回测）、`end`，格式 YYYY-MM-DD。指定 `refresh: true` 重新取数。仅使用最近已收盘时刻之后取得且通过校验的缓存。强刷失败不使用旧值。
- `params` 要求 `shares` 整数份额、`fee` 单边元/张、`slip` 单边元/份。比例用小数。默认 `up=0.10`、`down=0.10`、`target=0.07`、`budget=0.01`、`spread_cap=0.50`、`spread_floor=0`、`excess_floor=0`，即上涨时组合收益至少 7%，从现价向上每个行权价区间的组合到期收益均不得倒退。下跌时，价差扣费净收益和相对持平的收益增量均须超过 `spread_floor` 乘底仓市值，组合超额须超过 `excess_floor` 乘底仓市值。组合仍可能亏损，价差跌穿低行权价后收益封顶。
- 默认 `min_days=25`、`max_days=50` 选区间内最近到期日，`roll=5` 按交易日计。每日收盘检查，建仓或换仓信号次日开盘模拟成交。按下跌保护、成本、上涨参与、编码、张数排序。无解时仅持 ETF，下一收盘再筛。开仓前遇合约调整导致比例超限时取消新组合，记录原因。信号预算不保证次日成交价，超支信号单列。
- 使用年度净开仓支出衡量保险成本，另计平仓摩擦。现金不复投，分红按除息日确认。期末按收盘盯市，不虚拟平仓。各单策略对照保留组合内对应腿，不另行优化。双倍摩擦不重选合约。未验证盘口、融资、保证金及交收能力。
- 定价使用同期 [1M Shibor](https://www.chinamoney.com.cn/chinese/llshibor/) 作利率代理，以近期平值附近同到期同单位购沽平价估计远期。IV 和希腊值的缺项保留原因，不用来替换真实报价。交易条款以[上交所](https://www.sse.com.cn/lawandrules/sselawsrules2025/option/c/c_20250611_10781547.shtml)及[深交所](https://www.szse.cn/disclosure/notice/general/t20220916_595887.html)挂牌与调整数据为准。
- 筛选及回测仅排除条款已核实、当日无日线或无成交的候选合约。按日列出已核实数量与 `exclusions` 明细，筛选可能遗漏更优组合。持仓盯市、开平仓缺价、整日清单缺失、最近月全部缺价或合约身份无法核实均中断。期权链仍单独披露全部缺口。
- 成功或无解返回 0，读取 `options.status` 区分 `ok`、`no_solution`。缺口返回 3 和 `incomplete`，仅展示已核实的链行或中断前的连续区间。其余失败返回 2，指定结果文件写入失败说明。检查 `gaps`、`notes`、`coverage`、`receipts` 和 `signals`。全链与筛选的月份范围不同，远月缺口不等于当月缺口。

## 组合研究

在搜索框下打开「组合研究」，逐只研究、修改假设并计算后点「加入」。同一证券再次加入时可更新快照，已有股数和风险组保留。输入股数或人民币市值，选当前、手动调权或约束优化。报价日期不同会提示。组合仅留在本页，离开前可导出 JSON 和 Markdown。

按各自路径和固定汇率折现，组合现值等于各笔投入乘以该股估值与报价之比后求和。组合隐含折现率使合计现值等于已投入市值。混合企业现金流、股东现金流和分红路径时只作统一折现试算。含负现金流或在共同适用的非负区间内不能确认唯一解时显示原因，指定折现率下的金额仍保留。

- 仅纳入有完整三场景现金流的股票。财务代理保留标注。基金、仅参考区间、不可估值项不自动折为零。比较限所选股票仓位，不含账户场外现金。
- 合并同一发行人的多地上市份额看集中度，各自报价仍保留。每个发行人归入一个可编辑的主要风险组。权重是市值占比，不代表统计相关性或外汇敞口。
- 手动目标权重须合计 100%。优化按所选情景的每元现值从高到低分配，在单发行人和单风险组上限内投入全部资金。同一发行人只能归到一组，因此上限嵌套，优先填入组内更高价值的证券不会挤占其他组的限额。目标可能高度集中，对照其他情景和换手后再解读。无杠杆、无手数约束，不执行交易。

导入界面导出的组合文件，也可以离线重算。

```powershell
python -m xborder portfolio --input xborder-portfolio.json --json comparison.json --out comparison.md
```

每条 positions 记录的 leg 来自单股 JSON 的 position，配 shares 或 amount（人民币市值），可设置 group。hurdle、target 和 limits.issuer、limits.group 用小数。优化通过 optimize 选择 low、base 或 high。快照指纹或固定汇率不匹配时应重新研究。

## 1.7.2 基金与参考估值导出

在插件的 `engine/` 目录运行以下命令。目标包目录必须尚不存在，父目录必须已经存在。

```powershell
python -m xborder export 159655 --json spx/envelope.json --out spx/report.md
```

Python API 与 CLI 使用同一入口。下例另写一个目录。

```python
from xborder.export import ExportRequest, export

result = export(ExportRequest("C38U.SI", "cict/envelope.json", "cict/report.md"))
print(result.exit_code, result.receipt)
```

| 契约 | 默认导出范围 |
| --- | --- |
| [xborder.export/3](docs/xborder_export_v3.schema.json) · 正常 B | 159655、VOO、520650、C38U.SI |
| xborder.export/3 · 参考 B | 520550、588510、G3B.SI、508091 的默认生命周期参考报告 |
| [xborder.reference/1](docs/xborder_reference_v1.schema.json) | 518660、BRK.B（规范代码 BRK-B） |
| xborder.export/1、/2 | 512810、510300、510500、515180 继续 v1。原合规 508091 双路径原件仍可投影 v1。固定实现油价股票配方沿用 v2。 |

159655 保留 SPX 与数据源代码 SPX.GI。v1 要求六位数字指数代码，故该基金使用 v3。所有路由均按身份与原件校验，拒绝时不会自动切换契约。

读取前检查退出码 0、`published=true` 和包内 `schema`。基金快照还需检查 `status="ok"`、`quality.grade`、`reference`、单位与限制。根字段 `price` 是报价，`scenarios` 给出情景值。v3 的 `hurdles` 给出敏感性、买入和卖出门槛。参考门槛不是交易建议。C38U.SI 的门槛固定中档经营假设。

本地写包包含 LF 换行的 `report.md`、原件 `bundle.json` 和快照 `envelope.json`。使用前核对两份原件的 SHA-256 和二级标题行号。详见 [1.7.2 发布说明](docs/llm/release_1_7_2.md)。

## 1.7.0 覆盖评级和参考估值

面板在结果顶部显示股票、ETF 和 REIT 的覆盖评级。A、B 说明该路径在当前证据下的可用程度，C 提示存在缺口。旧报告没有评级时显示“未评级”。普通报告保留引擎给出的买卖门槛。仅提供三档情景的 520650（港股持仓穿透）和 C38U.SI（新加坡 REIT 单位分派与净值）单列情景值，不推算买卖门槛。

**参考估值 B（非完整内在价值）** 仅供研究，不构成交易建议。面板按原币和单位列出低、中、高三档、证据日期与限制。参考区间不产生买卖信号、折溢价买点或目标价。缺少可用评级、三档不全或单位冲突时暂停展示区间。

2026-12-13 的[监控清单](docs/monitored-coverage-20261213.md)资料覆盖 26/26，评级为 7 A、19 B。6 项参考 B 包含 5 项参考估值和 1 项黄金净值参考。估值覆盖 25/25，其中 20 项非参考估值、5 项参考估值。黄金排除在估值统计之外，估值失败 0 项。

| 证券 | 参考依据 | 使用限制 |
| --- | --- | --- |
| 520550 | 9 月末港股持仓穿透 | 披露权重 26.4835%，计价权重 23.5117%。未计价部分按零贡献，已计价部分不放大。 |
| 588510 | 9 月末前十持仓 | 覆盖 63.3629%，其余按零贡献。缺同日完整持仓，遗漏部分也可能亏损。 |
| 518660 | **不估值，仅净值参考** | 保留官方 NAV、折溢价、金价 ±5% 敏感性。未独立复算持仓和负债，不提供买卖门槛或交易区。 |
| G3B.SI | STI 股息率和基金分派 | 缺七年 PE、PB 和 EPS，假设分派不增长，分派可能减少或停止。 |
| 508091 | 生命周期分派折现 | 费用与清算成本未核，按零费用、零期末回收比较。A08 备用报价未经交易有效性核验。 |
| BRK.B | 调整后集团盈利、账面权益与三年平均股东回报 | 固定 Class B 等价股本，净回购扣除非现金发行。回购可停止，子公司持续上划能力未证。 |

TEK 仍只按原 v1/v2 契约验收，不接收基金 v3 包或 reference/1 参考包。

## 1.6.0 固定实现油价导出

在 `engine/` 运行。第一条命令只输出能力清单及两份 JSON Schema，不取行情。第二条使用包外的 UTF-8 JSON 文件，输出目录须不存在。

```text
python -m xborder export-capabilities
python -m xborder export 00883 --profile oil50.json --json fixed/envelope.json --out fixed/report.md
```

`oil50.json` 的完整示例

```json
{
  "schema": "xborder.profile/1",
  "symbol": "00883",
  "product": "stock",
  "model_profile": "oil_gas",
  "overrides": [{
    "field": "realized_oil_price_usd_bbl", "mode": "absolute",
    "value": 50, "unit": "USD/bbl", "scenarios": ["low", "base", "high"],
    "period": "explicit_forecast", "source": "user_explicit"
  }],
  "tail_policy": "model_default"
}
```

这是公司未来实现油价的用户假设。显式期逐期生效，剩余储量按末年上游单位现金采至耗尽，继续受油价影响。成功时回执的 `profile_hash` 须与 `xborder.export/2` 快照和原件的 `profile_audit.profile_hash` 一致。实际结果以 `status`、警告和逐期证据为准。无配方仍导出 v1。详见[配方契约与验收](docs/export-profile-v2.md)。

## 1.5.1 数据导出与公募 REIT 修复

在包内 `engine/` 目录，用已安装 `engine/requirements.txt` 依赖的 Python 运行以下示例。目标目录 `export-01088` 必须尚不存在。

```text
python -m xborder export 01088 --json export-01088/envelope.json --out export-01088/report.md
```

股票、A 股 ETF 和公募 REIT 共用此命令和 Python 入口 `xborder.export.export(ExportRequest(...))`。校验通过后一次写出 `envelope.json`（快照）、`report.md`（全文）和 `bundle.json`（原始数据）。`--offline` 与 `--refresh` 互斥。导出依赖 `jsonschema[format]`，缺少校验能力时会拒绝导出。

退出码为 0 且单行 JSON 回执中 `published=true` 才可读取本次结果。还须检查 `status` 和 `warnings`，已导出的结果也可能没有可用估值。分享前请检查原始数据和报告中的本机路径及第三方数据。详见源码中的[导出契约与示例](docs/export-interface-v1-implementation.md)和[版本说明](docs/llm/release_1_5_1.md)。

## 1.5.0：证据、分红与可用性

- A/H 结构化识别覆盖不同注册地；官方月报及月末后变动证明当前合并净股数，区分已发行与库存。历史 EPS/BVPS 保留各期口径，不能以当前股数回填历史。
- 原币现金流逐期核验币种、期间与准则，补数后同步派生 FCF；合并现金支付不能冒充普通股 DPS。普通股分红只用合格证据，A06 区分“已取得”“未取得（不等于零）”“有证据零分红”。
- 公司股票依次尝试专用模型、statement 财务代理、可得核心字段的保守估计。所有替代保留原因、来源日期、假设、影响和 JSON 证据；不把缺失字段填零。
- **A**：专用模型且核心齐全；**B**：代理或部分降级；**C**：代理且多项缺失，或核心字段保守估计。报告头部、面板与 JSON 显示等级，详细 caveat 可展开；等级不是可信度百分比。
- 硬拒绝仅保留：没有有效价格；没有可用股本或身份冲突；收入/归母净利/权益三者全缺；币种或财务期间不能成立。股数身份、币种和期间门不因降级放松。ETF/REIT 使用各自独立规则。
- 保守代理是明确的研究假设，不代表专用模型缺口已经补齐，也不保证真实估值下界；不同代理假设下的 A/H 价格不能直接当作同假设套利比较。

开发基线为 Python 3.12、Node 20。详见[独立安装与检查](PUBLISHING.md)、[可用性验收](docs/llm/usability_fallback_r23_20261211.md)和[发布检查](docs/llm/release_1_8_0.md)。

## 安装前提

- DSH（DeepSeek Harness）宿主提供 Web UI、Host 路由及 bundle 安装能力；此插件不能独立启动完整 DSH 界面。
- Python 3.10+，安装 `engine/requirements.txt`；源码测试、打包及可选 Codex 工作台需要 Node.js 18+ 和 npm。
- 安装位置应为包含 `package.json` 的 XBorder 包目录。安装命令及绝对路径获取方法见 [PUBLISHING.md](PUBLISHING.md)。

## 使用

1. 打开 DSH Web UI。
2. 点击左侧栏的 **跨市场投研** 图标（在日K看板下方）。
3. 输入 `601088`、`00700`、`AAPL`、`RDDT`、`O39.SI`、`C6L.SI`、`8306.T` 等代码。
   A 股/港股、美股及显式 `.SI` 新加坡代码支持动态身份与行业识别；日本仍仅支持内置池。
4. 点击“开始研究”；耗时取决于数据接口，可复用本地缓存。
   首页会列出最近研究过的公司（24 小时内且无 stale 标记的显示为“缓存有效”），点击即可重跑。
5. 普通股票面板按数据和模型提供以下内容。
   - 当前价 / 7% 买入价 / 5% 卖出价 / 当前价 IRR；
   - 是否满足 7% hurdle，以及还需下跌多少或安全边际；
   - 股价 vs 滚动估值中枢 vs 5%/7%/9% hurdle；
   - ROE（或 EPS/FCF）历史 + 三情景预测；
   - 金融股的 BVPS/DPS 历史 + 预测；
   - 过去 7 年 TSR 拆解（增长 / 股息 / 估值变化）；
   - 同行散点（增长 vs 估值，点大小 = ROE）；
   - 可编辑的估值假设、逐年现金推导、单变量敏感性及完整 Markdown 报告；
   - 可选的投资者股息税情景及 ROIC/FCFF 对照；不再提供热力图。

图表控制：可切换基准/悲观/乐观、三情景/仅选中、含预测/仅历史，
以及同行市场（全部/A/H/US/SG/JP）。情景与时间范围只影响预测图；同行市场只影响同行对比表/散点；
价格图始终是历史价格与当前 hurdle。所有图表数据同时写入 Markdown 报告第 9 节。

## 有限储量、投资者税与 ROIC

- 中国神华 A/H 共用重组后合并披露。模型把期末 JORC 可售储量按报价日前的采量滚动扣减，
  以归母现金代理分摊至自产煤和其他业务，按报价日起每满 12 个月折现。基准用前三季度年化值；
  低/高分别取半年、单三季和前三季年化样本中各经营变量的低/高值。
- 工作台可逐情景调整采量、储量变化、单位采矿现金、已含和计划开发支出，以及其他业务现金。神华新街投产只调整产能、现金支出与权益份额。
- 金属和非金属矿按矿体分别使用地质可采量，或以披露的许可期限和产能估算可生产商品量。多金属伴生产品如已计入同一矿的收益，仅扣一次原矿。仅有分红依据的结果标为有限期股息现值。
  神华默认的其他资产价值按利润占比分摊账面权益，是研究假设。手工计划也支持公司 FCFF、FCFE 或每股股息；
  缺少生成依据且没有完整手工计划时，该专用路径不可用；公司股票按上述阶梯降级并披露。
- 港股用户可选择沪/深港通、H 股/非 H 股和内地个人持有情景。国内股息扣税适用
  [财税〔2014〕81号](https://fgk.chinatax.gov.cn/zcfgk/c102416/c5204006/content.html)或
  [财税〔2016〕127号](https://fgk.chinatax.gov.cn/zcfgk/c102416/c5203646/content.html)；
  税率适用日期按模型核验快照确定。需明确采用预测派息假设，仅对 DPS 路径计算税后价值。
  FCFF/FCFE 可分配能力不是实际分红，不能机械扣税；有来源的历史每股股息可按选定日期政策显示参考扣税，
  但其可能是财报代理值，不是实际到账凭证。境外预提和退税未知时不称最终到账。
- 核电项目分别标明投产日期、工期、造价的披露或估计依据；期前均摊推算不是实际已付。
  只有完整、有来源的项目独立现金流才计算项目 IRR；公司股价隐含收益率不可冒充项目 IRR。
- 财务代理工作台可填写同币种同期间的经营利润、经营税、期初期末经营投入资本，
  分解 ROIC＝税后经营利润率×平均投入资本周转；另可输入明确增长及增量 ROIC 假设做
  独立 FCFF 对照。基期数据及情景需标注来源，缺失不以 ROE 或零代替；对照不替换现有股东现金主估值。
- 改参数后须点击“计算并更新全部图表”；未计算或失败时仍显示上次成功结果。

## 自动识别（A 股 / 港股）

- 不在内置 `COMPANIES` 里的 A 股/港股代码会走自动 provision：
  - A 股：Eastmoney 公司资料 → `EM2016` 行业 → 同行业板块成分股。
  - 港股：`RPT_HKF10_INFO_ORGPROFILE` → `INDUSTRY_TYPE` → 同行业港股列表 →
    批量行情按市值筛选，过滤 8xxxx 人民币柜台和微盘重复项。
- `600900` 长江电力：自动识别“公用事业-电力-水电”，同行包括华能水电、国投电力等。
- `00700` 腾讯控股：自动识别“互动媒体与服务”，同行包括百度、快手、哔哩哔哩。
- `00939` 建设银行：自动识别“综合性银行”，同行包括工行、农行、中行、招行、交行；
  港股银行没有主指标表时，用利润表/资产负债表/现金流推导 EPS/BVPS/DPS。
- 已识别但没有专用经营 driver 的行业保留原版明确标注的财务代理；行业本身无法识别时显式报错。
- 美股与新加坡支持范围、同行策略和限制见下一节；日本仍为内置池。
- 未知或不支持的代码会返回可读原因，不再显示进程退出码。

## 美股 / 新加坡与短历史（自 1.3.0 起）

- **美股**：支持任意 NYSE / Nasdaq / CBOE / TXSE 普通股代码的身份与行业解析，含 `BRK.B` / `BRK-B` 股类别名；实际可用性取决于来源覆盖。OTC、来源明确标注的 ADR、优先股、SPAC 等不受支持。来源未披露 Stock Type 时留空并显示“按普通股继续”的说明。
- **新加坡**：支持任意显式 `.SI` 代码；不猜裸代码市场，非普通股/信托等明确拒绝。逐证券确认报价币种、报告币种、财年与金额单位，冲突明确报错。日本仍为内置池，未扩展任意代码识别。
- **来源**：美股身份与 SIC 来自 SEC 名单/submissions，财务来自 companyfacts；StockAnalysis 公司页提供补充行业、证券及 IPO 信息，美股行业/sector 页提供同行候选。SG 身份和财务使用已有 StockAnalysis 页面。全部由用户研究操作触发、走现有 Cache，无全市场扫描或后台刷新。
- SEC 联系标识通过运行环境变量 `XBORDER_SEC_CONTACT` 注入，仓库只保留占位值；未配置时来源说明显示“联系标识未配置”。实际联系信息不要写入源码或提交到仓库。
- 美股同行最多核验 20 个候选、保留最多 5 家；同细分行业不足 3 家，或最大候选市值小于目标的 1/20 时，放宽至同 sector，并逐家标注“跨细分行业”。
- SG 同行候选来自内置池 SG 证券及手工维护的有限补充清单（当前为 U11），仅用于同市场核验；待可靠的 SGX 行业来源落地后替换。最多核验 12 家 SGX 公司页，通常不足 3 家。`Banks` 与 `Banks - Regional` 仅按有限同族表归一，保留来源标注，不把保险归入银行。

“次新”与“历史不足”是独立标记：所选证券上市未满 **3 周年**为次新；实际可比完整年度少于 **7 年**为历史不足。上市日期未知时明确显示未知，不以最早财报、申报或行情代替；IPO 发行价不是估值必需项。

| 实际完整可比年度 | 处理 |
| --- | --- |
| ≥7 | 沿用现有窗口 |
| 5–6 | 标注“历史缩短”，按实际窗口计算 |
| 3–4 | 标注“低置信度”，只计算有效样本支持的指标，仍需满足既有模型必需字段 |
| <3 | 专用模型窗口不足；核心可用时降级出价，列明实际期间和研究假设 |

报告头部和来源节展示上市日期、年数、分档及降级原因；`data` JSON 带实际年数，`identity` 不加载财务，年数为 `null` 并说明未判定。

### 已知限制

- 美股历史年末行情缺失时，年末 PE/PB 和区间 TSR 为空；内置 KO 同样可能受影响。这是既有取数问题，本次没有修复，不补造价格或回报。
- SG 同行仅限上述可核验候选，数量不足会显示 `peers_insufficient`，不拿美股行业页补齐。
- SG 同行候选目前依赖手工清单，不等于 SGX 全市场同行发现；补充清单不是行业来源，后续应由可靠的 SGX 行业来源替换。
- 银行缺 NIM 等经营 KPI 时专用模型不可用；核心可用时以明确标注的财务代理出价，不声称银行经营模型已验证。
- StockAnalysis 页面结构变化可能触发内嵌解析回退到表格或明确失败，需要人工复核；403/429/超时不代表证券不存在，404 表示该来源没有此页面。
- 财务代理不是行业专用模型；短历史和来源缺项会影响等级、期间与假设，只有上述硬条件阻断公司股票估值。SG 财务按来源 fiscal year/millions 归一，DBS 手工年报补充只作用于 D05。

### CLI 示例

从包目录运行；Windows 可用包内虚拟环境（其他环境改用对应 Python）：

```powershell
$env:PYTHONPATH = "engine"
.venv/Scripts/python.exe -X utf8 -m xborder identity RDDT
.venv/Scripts/python.exe -X utf8 -m xborder peers AAPL
.venv/Scripts/python.exe -X utf8 -m xborder report AAPL --out .tmp/AAPL.md
.venv/Scripts/python.exe -X utf8 -m xborder identity O39.SI
.venv/Scripts/python.exe -X utf8 -m xborder peers O39.SI
.venv/Scripts/python.exe -X utf8 -m xborder report C6L.SI --out .tmp/C6L.md
```

## 公募 REIT（自 1.4.0 引入）

支持沪市 `508xxx`、深市 `180xxx` 公募 REIT。代码前缀只用于筛选候选，最终通过基金元数据核验证券类型、名称及交易所；身份无法核实就报错，不按前缀直接认定，也不回退成 ETF 或普通企业。
取数由用户操作触发，复用缓存。基金资料与公告来自东方财富，季报只读取已定位的分配及调整表，保留 URL、PDF SHA256 和抓取时间。

报价优先使用东方财富。主源不可用时可改用通过校验的 Yahoo 报价，报告会说明原因、来源、观察时间及影响。按北京时间拒用晚于估值日或超过四个自然日的报价。同一时刻报价冲突时拒绝自动选价。无可用报价时，三项分派率和两条估值路径暂停。

### 三种分派率

三种口径均以对应的每份金额除以当前价格。报告主口径优先展示年化可供分配率，并区分四季实绩与年化估算。该口径不可用时，说明原因并列示可用的未来 12 个月条件预测。两者均不可用时不提供主口径，历史实派仅作补充。

| 口径 | 含义与限制 |
| --- | --- |
| 历史实派率 | 已披露的观察区间实际分配；不够完整 12 个月就标注观察区间。只有支付日、现金与全年覆盖都核实后才称实派 TTM，不把待支付公告算作已到账。 |
| 年化可供分配率 | 四个连续同资产范围的完整单季合计；不足四季时，满足条件的已实现现金按实际天数年化并标注估计、低置信度。可供分配能力不等于已支付现金，YTD 不能直接相加。 |
| 未来 12 个月预测分派率 | 在可重复现金、分派比例、增长和支付日历假设下，对估值日后 12 个月现金流的预测；待核假设显式列出，不承诺派息或收益。 |

### 双 IRR、期限与残值

- **生命周期 IRR**：从当前买入成本到有限权利期限结束，按实际日期折算持有期分派及终点结算现金。
- **五年退出 IRR**：五年内分派加第五年出售基金份额的价值；出售价值用独立退出折现率折算剩余有限期现金，不反推自待求 IRR 或买入门槛。存续不足五年时明确不适用。
- **期限三种对照**：合同期整体现金流；有来源项目权重支持的分段退出；按最早已知到期日截断整体的压力情景。部分项目期限未核实则默认用合同期并列出 gaps；只有全部项目期限已核实且都早于合同，才允许按最晚项目到期截断。已知日期集合不代表全部资产期限。
- **残值敏感性**：以有来源的历史资产评估值，或明确标注的用户研究假设，列示 100% / 50% / 0% 回收档。缺评估依据的正回收档不可用，基准不计正资产回收；留存现金独立结算。评估值不是净清算价值，债务、税费和处置权利仍需核实；不假设免费续期，无偿受让条款下的正回收仅是假设性对照。
- 门槛默认 5% / 7% / 9%，标注“默认对照，非个人要求”；可用 `--sell-hurdle` / `--buy-hurdle` / `--sensitivity-hurdle` 指定三档，JSON、报告、Host 对应价和页面标签统一使用本次参数。退出折现率是另一个独立假设。

### 季度外推与分类

以调整后每份可供分配现金的连续可比季度环比为样本；剔除扩募、资产范围、份额、会计口径及已分类非经常项目导致的结构性环比，不跨缺季拼接。年化趋势为 `(1 + 有效季度环比中位数)^4 - 1`；几何平均年化仅用于诊断，尚未去季节性。

| 有效环比样本数 | 当前实现 |
| --- | --- |
| <3 | 不生成季度增长估计 |
| 3 | 可展示趋势；不能自动作基准 |
| ≥4 | 可通过 `--growth-from-quarters` 申请作为基准，仍受异常值门槛约束 |
| ≥6 | 基础置信度进入 medium；可用环比包含未分类调整项时再降一档 |

以上是当前源码的 **3 / 4 / 6** 门槛，统计单位为有效环比数量；年化绝对值超过 30% 时仅展示，不自动作基准。不传 `--growth-from-quarters` 时默认采用零增长研究假设。
调整科目按同一分类结果驱动现金归一化和环比筛选。H01 修复后，系统推断的科目保留 `system_inferred`、`pending_verification` 及原始金额/来源，有效分类仍为待核，不能冒充用户确认；未知金额保留原桥净额、不据此扣款或排除环比，置信度降档并展示分类覆盖率。

### REIT 命令示例与已知限制

以下以 `xborder` 作为命令简写；包内实际执行时替换为 `.venv/Scripts/python.exe -X utf8 -m xborder`，并设置 `PYTHONPATH=engine`：

```text
xborder reit 508091
xborder report 508091 --out .tmp/508091.md --json .tmp/508091.json
xborder data 508091
xborder report 508091 --growth-from-quarters --out .tmp/508091-growth.md
xborder report 508091 --sell-hurdle 0.06 --buy-hurdle 0.08 --sensitivity-hurdle 0.10
```

- 没有完整季度就拒绝估值，保留身份、合同资料及缺口；508081 在已验收资料快照中属于此情况，后续新披露需重新取数核验。
- REIT 不套用股票的 3/7 年历史门槛，也不做企业利润/PE/PB 或股票同行模型；完整季度、现金来源、调整桥、份额、期限和报价各有独立约束。
- 历史评估值、项目权重及补充分类目前来自有来源的静态手工 CSV，不能代表自动更新或现金贡献权重已获核实；面积/评估值等权重只是代理。
- 缺调整桥会指出具体季度和缺失字段；部分现金可持续性、债务及清算成本仍以显式研究假设处理，条件估值不等于全部资料核验通过。来源页/PDF 排版变化或网络失败可能导致缺项。
- 股票与 REIT 使用各自计算依赖的版本指纹。旧股票哈希经完整性和结构校验后可按当前公式重算，标记 `legacy_recomputed` 及新旧版本；旧无指纹 REIT 配方明确拒绝，不静默套用新公式。

## A 股 ETF 的七年指数路径

以下规则适用于指数盈利模型。持仓穿透、商品净值与分派参考路径的适用范围见上文 1.7.0。

- 支持任意 A 股 ETF 代码：沪市 `51/52/56/58` 开头、深市 `159` 开头，例如
  `510880`（红利ETF）、`512810`（军工ETF）、`510300`（沪深300ETF）、
  `159915`（创业板ETF）。
- ETF 不做个股同行比较，也不走企业财务/行业驱动模型；估值按跟踪指数的
  **7 个完整年度历史**做三情景：
  - 历史年度 ROE 的**最低 2 年平均、中间 3 年中位数、最高 2 年平均** × 留存率；
  - 低情景终值增长 1% 模拟 ROE 下行/估值缓慢压缩，中/高情景终值增长 2.5%；
  - PE/PB 按最低 2 年/中间 3 年/最高 2 年展示，仅作历史估值位置校验；
  - EPS0 = ETF 当前价 / 指数当前 PE；可分配利润 = EPS0 × 估算派息率；
    第 7 年后按 g=2.5% 永续增长；
  - 利润增长取 min(ROE×留存率, 历史 EPS 增长)；5%/7%/9% 买入价为可分配利润的折现值，无退出 PE/PB，也没有
    7 年退出目标价；
  - 报告同时展示 7 年年度 PE/PB/ROE/EPS，并把价格变化拆成 PE 变化（估值扩张/
    收缩）与 EPS 变化（利润改善/恶化），避免把估值扩张当成利润增长。
- 指数 PE/PB/ROE 历史来自韭圈儿 `index-data`（指数收盘/PE/PB/ROE 日度）；
  跟踪指数代码通过中证指数列表解析，非中证指数回退韭圈儿估值列表。
- 历史不足 7 个完整年度、或指数无 PE/PB 数据时，明确“ETF 指数估值数据不可用”，
  不回退企业 generic 模型，也不用单点当前 PE 猜价格。
- 企业 generic 对照（原 `--cross-check`）已停用；股票默认只保留业务驱动/财务代理模型。

## 增长质量与事件层

- 报告新增“增长质量与假设桥”、EPS bridge、并购/股本事件表。
- 7 年收入 CAGR 为正但最近 2 年/最新报告期同比为负时，基准增长降为 0%，
  不把历史 CAGR 直接外推。
- 利润率/FCF 转化率使用 7 年去极值均值；第 7 年后按 g=2.5% 永续增长，无退出 PE/PB。
- 增速统一由 growth_diagnostics 生成：行业 KPI 模型用经营驱动，无 KPI 的 statement 模型用近期+去极值锚；statement 不再自算历史分位。
- 油气把披露的探明储量、产量、资金衔接至报价日。预测期可编辑新增储量与每桶勘探预算；期后停止补储，按余额开采。综合油企的非上游现金及退出假设独立计算。
- 煤炭以储量、分部现金和一次性其他资产尾值估值。工作台保留每个情景的输入、来源与手工调整。
- 不再使用 growth/利润率/派息率/转化率/ROE 的硬 cap/floor 截断估值；原始值直接进入模型，异常值只做报告警告；净现金按有符号净债务加回股权价值。
- 事件文件位于 `engine/data/events/`；`600750.SS` 已登记江中饮片/精诚徽药事件。
- Agent 可把事件候选写成 JSON，再执行
  `python -m xborder events-import 600750.SS candidates.json` 导入并校验。
  导入默认按 event_id 合并到用户目录 `~/.cache/xborder-research/events`，不覆盖安装包种子；
  `--replace` 才整体替换，全部非法时非零退出且保留旧文件。
- 行情缓存 TTL 15 分钟，财报 1 天；`--refresh` 强制刷新，失败回退会标记 stale。
  UI 顶部会出现“数据过期/刷新失败”提示，并新增“刷新数据”按钮。

## 运行边界

- `/xborder/auth` 签发 5 分钟 HttpOnly HMAC cookie，作为 bootstrap/CSRF token；
  `/xborder/research` 接受有效 token 或浏览器同源请求，非浏览器脚本无 token 返回 401。
  真正的身份边界仍由 DSH 宿主负责。
- 报告有 Tier1 7 年毛利率/同行中位数；Tier2 覆盖煤炭、油气、保险、银行、核电：
  可切换指标折线图、项目表分页、来源/覆盖/口径提示。
- 五个行业用业务 KPI 驱动模型（价格/成本/COR/NIM/利用小时）做主估值；企业 generic
  对照已停用；其余已识别但缺少专用 KPI 的行业使用既有财务驱动代理，并在 UI/报告标注限制；
  油气链显式包含产量、特别收益金、派息与终值。
- 核电三家统一为机组级投产表：601985/003816 按机组商运月份累计；
  000958 叠加资产置换、11.990 bn 股发行、配套融资、3.19 评估锚与 3.36 发行价。
- 同标的请求共享 in-flight 任务；每个请求独立退订，最后一个退订才取消 Python 子进程。
- 最多两个研究任务并发，超限返回 429。
- 投资比较统一按 `engine/data/valuation_fx.yaml` 固定折算人民币。行情缓存 15 分钟、财报 1 天；面板“刷新数据”强制刷新，失败回退会标记 stale。

## 依赖

插件包已内含 Python 引擎（`engine/`），不再依赖工作区绝对路径。运行前需要：

```bash
python --version                 # 3.10+
python -m pip install -r engine/requirements.txt
```

ETF 指数估值历史需要 `pandas`、`openpyxl`（中证指数代码列表，已写入
`engine/requirements.txt`）；股票报告不依赖这些库，缺少时 ETF 会明确返回
“指数估值数据不可用”。

数据缓存默认写到 `~/.cache/xborder-research`，不写进插件包。

## 源码分发 / 本地安装

通过 Git 源码或本地 tarball 分发，不需要注册或登录 npm。
仓库自有源码与原创文档按根及各包 MIT 许可提供。`private: true` 保留，禁止发布到 npm registry；它与源码许可及远端仓库可见性是独立事项。

```bash
cd dsh-xborder                  # 进入独立仓库
npm pack --dry-run               # 先检查打包内容
npm run pack                    # 生成 dist/dsh-xborder-1.8.0.tgz
```

- `npm pack` 生成的是可安装的 npm tarball，内含 `index.js`、`client.js`、`engine/`、
  locale、icon 和 README。
- 包名为 `dsh-xborder`，仅用于 Git 或本地安装。
- 源码与打包根为 [Saltflow/dsh-xborder](https://github.com/Saltflow/dsh-xborder)。
- DSH 本地开发链接到本仓库根目录。需要固定版本时安装该提交打出的归档。
- 本地开发使用仓库内的 `.venv`，测试脚本优先使用该环境。

## 配置

`cordis.patch.yml` 的 `config`：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `engineDir` | 包内 `engine/` 的绝对路径（自动解析） | xborder Python 引擎目录（含 `xborder/` 包） |
| `cacheDir` | `~/.cache/xborder-research` | 运行时数据与缓存目录 |
| `pythonCommand` | `python` | 调用 Python 的命令 |
| `timeoutMs` | `300000` | 单次研究超时（毫秒） |

Host 通过 `/xborder/research` 接收 `POST {"symbol":"601088"}`，在临时目录运行：

```bash
python -m xborder report 601088 --out <tmp>/report.md --json <tmp>/bundle.json
```

业务驱动模型可由 CLI 覆盖或改用 10 年回看：

```bash
python -m xborder report 601088 --driver base.price_factor=1.0 --driver volume_growth=0.02
python -m xborder report 0883 --history-years 10
```

然后把 JSON 摘要和 Markdown 报告返回给面板。数据缓存、URL 与检索时间仍由
包内引擎维护在配置的缓存目录中。

## 文件

- `index.js` — Host 半：HTTP 路由、Python 进程、JSON/Markdown 解析，并把
  history/forecast/central/peerMetrics/heatmap 整理成图表数据。
- `client.js` — Client 半：侧栏入口、主面板、表单、结果卡片、5–6 张内联 SVG 图表、
  参数论证和完整报告预览。没有引入图表库，全部用 React + SVG 绘制。
- `cordis.patch.yml` — 插件行与配置。
- `locale/zh.json`、`locale/en.json` — 插件管理页的标题与描述。
- `icon.svg` — 侧栏与插件管理页图标。

## 边界

- 研究结果来自 `xborder_research` 引擎，模型输出不构成投资建议。
- 首次运行需要联网抓取公开数据；之后可离线走缓存。
- 面板只负责输入与呈现，不做自动交易、实时行情监控或定时任务。
- Host 端会校验代码格式，不接受任意命令注入；只调用固定的 Python 模块入口。

## 研究范围边界

保留结构化财务接口、缓存、本地已整理 KPI 和原版 Python 估值。
每次研究不默认搜索年报、中报、季报或重组报告，不调用文本模型抽取。
保留 A/H 所选证券、发行人资料复用及行业分类修复；这不是自动重研最新主营。
2026-11-12 撤回的整套报告研究和 20 类新模拟路径仍不启用。1.4.0 在既有美股/SG 接入、财务字段与短历史规则上增加公募 REIT 有限期现金流研究及审计修复，不恢复该重型方案。
开发新增行每累计 300 行必须向用户报告；删除行不限且不能抵消新增行。

## Codex 插件

要求 Python 及 `engine/requirements.txt` 中的依赖。交互工作台还需 Node.js 18 或更新版本。在本仓库运行：

```powershell
python -m pip install -r engine/requirements.txt
python scripts/build_codex_plugin.py
codex plugin marketplace add ./dist/codex-marketplace
codex plugin add xborder@saltflow-local
```

新对话中选择 **XBorder 跨市场投研**，例如输入「研究 00883.HK」或「打开 XBorder 估值工作台」。聊天交付 Markdown 和 JSON，工作台在本机浏览器提供三情景参数、逐年推导、图表和打印。用 `XBORDER_PYTHON` 指定工作台的 Python 解释器。工作台进程可用 Ctrl+C 关闭。

构建阶段下载并校验固定版本的 React 运行库。生成的 marketplace 目录可整体移动到其他机器安装，运行时从本地加载页面资产。重新构建时使用 `--out <新目录>`。市场资料按研究请求读取，已有 recipe 可离线重算。

本机双端调试可用 `python scripts/build_codex_plugin.py --dev --out dist/codex-dev` 生成绑定当前源码目录的 Codex 包，DSH 使用同一目录的 link 依赖。Python 改动在下次研究或重算时读取，前端修改后刷新页面，Host 修改后重启对应工作台。对外分发使用默认构建。

## 开发与测试

以下命令在 XBorder 包根执行；Windows 用 `.venv/Scripts/python.exe`，其他平台改为 `.venv/bin/python`：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r engine/requirements.txt
New-Item -ItemType Directory -Force .tmp | Out-Null
$env:XBORDER_TEST_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q
node --check index.js
node --check client.js
node --test tests/workbench.test.mjs
npm pack --dry-run
```

在本仓库根目录执行 `npm run check`、`npm test`、`npm run pack:check`。
根测试脚本默认使用包内虚拟环境，也接受 `XBORDER_TEST_PYTHON`。离线回归及打包检查不等于在线数据、真实 DSH 或 UI 验收。

## 示例组合配置

固定配比回测默认读取 `engine/data/portfolio_sample_kpis.yaml`，名称为“示例组合”：**示例配置，非用户真实持仓**。证券、权重、本金和股息提款比例用于复现示例，不代表投资建议。文件名沿用既有 `engine/data/*_kpis.yaml` 打包范围，包名、private 和 files 清单不变。

在包根复制该文件为已忽略的 `engine/data/portfolio.local.yaml` 后编辑；证券代码与上市日期须保留引号，权重合计为 1。命令示例：

```powershell
$env:PYTHONPATH = 'engine'
.venv/Scripts/python.exe -m xborder.portfolio_report --portfolio-config engine/data/portfolio.local.yaml --out .tmp/portfolio-local
```

也可设置 `XBORDER_PORTFOLIO_CONFIG`。选择顺序为 CLI `--portfolio-config` > 环境变量 > 默认示例；路径相对当前工作目录。自定义配置必须完整，文件缺失、格式错误或权重不合法会报错，不回退到示例。Python 调用方在单次回测/探测前调用 `configure_portfolio(path)`（省略路径时同样读取环境变量）；不要在并发回测中切换进程级配置。

上述无行情输入的命令只生成缺口报告并返回 2；加入已核验的 `--input` 才可评价。输出目录保存实际配置、配置哈希及研究结果，个人输出应留在已忽略目录。文档取消跟踪不清除既有 Git 历史。

## 数据来源与免责声明

XBorder 代码按 [MIT License](LICENSE) 提供。第三方公告、行情数字、财务数据、手工数据摘录、商标及品牌标识不随 MIT 授权；依赖仍遵循各自许可证。**仅供研究**，使用与再分发须遵守数据提供方条款并自行核实授权。项目不授予这些数据的再分发权。

现有数据来源包括东方财富、Yahoo Finance、SEC、SGX/发行人披露，以及指数资料中的中证指数和韭圈儿；具体来源、日期及口径以输出证据字段和种子文件中的 URL / 注释为准。公开可访问不等于允许任意抓取、商用或转发。接口、覆盖和条款可能变化；数据可能缺失、延迟或过期。

`engine/data/manual/` 的 CSV / YAML 为研究摘录或标注；其旁的 README 记录逐文件来源。当前 CSV 来源包括 DBS 2020 年报（SGX 托管）、华夏基金披露及东方财富托管的基金报告；系统推断分类仍需核实。此许可边界同样适用于安装归档中的数据。缓存和完整原始报告不属于源码交付。

情景估值和研究输出不构成投资建议，不保证准确性、完整性或收益；使用者须独立核实资料、假设和适用性，并自行作出投资决策。

数据来自东方财富、SEC、Yahoo 等公开接口及公开披露，仅用于研究示例，不构成投资建议，也不构成对上游数据的再分发授权。统一说明见仓库 [DATA_NOTICE.md](docs/DATA_NOTICE.md)（安装归档可查阅[在线版本](https://github.com/Saltflow/dsh-xborder/blob/main/docs/DATA_NOTICE.md)）；本节同时保留归档内可读的完整边界。

### 期权单笔估值

在期权对冲研究中选「期权单笔估值」。也可从 engine 运行
`python -m xborder options value 588000 --json options.json --out options.md`（或 510300）。
界面默认比较已有 10,000 份现货的备兑、保护性认沽、领口。CLI 保留无现货价差默认值。
输入文件示例 `{"params":{"strategy":"holdings","moves":[-0.1,0,0.1]}}` 通过 --input 传入。
单独选 covered_call、protective_put、collar 或 bear_call。涨跌情景只改变展示。
持仓组枚举到期日相同、认购行权价不低于现价及认沽行权价不高于现价的标准合约，每腿一张。
以现货市值加买沽及开仓摩擦为占用，capital 只检查新增现金。足额备兑锁券，不假定卖购款能即时抵扣。
按同一批含息历史变化代理到期价格，三者取组合净利最低值，再在同一口径下比较裸持。
组合达标与跑赢裸持分别展示。估计到期损失，不套用熊市价差回撤。未模拟调约、交割资金或券商额外要求。

无现货的认购熊市价差按下一交易日到期剩余 30–60 天筛选，一组标准合约，无现货。作价依据为最近收盘双腿盘口。
按上市以来同期限含息涨跌估计赔付。params.method 可选 history、rv20、rv60、pair_max 或 three_max。
v3 沿用 2026-12-27 试算，单笔可用上限 25000 元、单笔目标年化 5%、保证金上浮 20%。
只评估单笔，报价、历史赔付与资金估计均不保证未来成交或账户全年收益。没有自动交易。

单笔净利扣预计赔付与双边摩擦，以开仓需求与组合保证金加预留的较大值为分母，按 365 天简单年化。
默认三者取大，资金上限只校验可行性。按可覆盖优先、所选口径期望年化降序展示。
历史毛回撤只作对照。用 2026-12-25 截止的回放资料，取同剩余自然日、两腿行权价相对标的价格的平方距离最小组合，
计算收盘回购成本较此前最低值的最大涨幅金额，除以初始价差宽度。收盘不同步、调约和可选档位会影响可比性。
用上交所条款、腾讯 ETF 日线、东方财富分红和新浪期权日线的离线回放目录重建派生数据：
`python scripts/build_spread_reference.py <回放目录> engine/data/spread_risk.json.gz`。

### 持仓回撤与双向认购价差

五种单笔策略沿用两只 ETF 和每腿一张。bear_call 卖低买高，bull_call 买低卖高。
买方取低行权价卖一、高行权价买一，组合锁定保证金按零估，开仓及解除预留仍按高行权价卖腿估。
改变净付价时固定卖腿，对买腿支出与占用联动反解。保守取最低净利。卖方按回购成本自低位上升、买方按价差市值自峰值下跌分别统计回撤。

持仓回撤按当前天数最近的 30/45/60 自然日历史组，取每月合约最近的非实值相对行权价。
原始档位缺失、日线缺价或零成交均不换档。以期初持有一万份 ETF 市值为基准，次日模拟开盘，
按日收盘计峰谷，到期按内在价值，计入现金分红和合约调整，扣用户设定的双边摩擦。
单笔平均和最差回撤只比较同一批完整窗口。窗口可能重叠，不代表连续账户收益。
来源为上交所合约表及调整公告、腾讯 ETF 日线、东方财富分红和新浪期权日线。日线不证明同步成交。
离线构建命令为 python scripts/build_holding_reference.py <含 schedule.json、bars.json、ETF 日线及调整表的目录> engine/data/holding_risk.json.gz。

### 五策略门槛回测

界面选择「估值门槛回测」或在 engine 运行 python -m xborder options roll 510300 --json results.json --out results.md。
复用 45 天离线档位及现有单笔模型。每组目标独立回放，不跨策略选优。默认目标为单笔简单年化 5%。
信号日仅使用截至收盘的同期限历史，次日以开盘权利金复核同一组历史分布和占用，未过线保留现货或现金。
机械组、仅收盘筛选组和双重检查组分别记入 mechanical、screened、gated。实际盘口深度不可追溯，日线仅作代理。
资料构建沿用 build_holding_reference.py。交易台账保留越界日期及缺口，缺失路径不换档，暂停该组比较。

### 敞口保护

在期权页选择「敞口保护」，或在 engine 目录运行 `python -m xborder options protect 510300 --out protect.md --json protect.json`。支持 510300 和 588000。可用 `--input request.json` 覆盖场景，例如
`{"mode":"history","params":{"exposure":200000,"shock":0.10,"loss":0.05}}`。
最近收盘估值用 `{"mode":"quote","locked":0}`，按实际可锁定的同标的 ETF 份额填写 locked。不能用等效指数敞口充当备兑券。

在指定到期跌幅下，期权净赔付扣除净权利金、双边手续费与滑点后需覆盖敞口 ×（跌幅 − 允许亏损率）。五种策略均叠加在相同 ETF 上，按整组选择，对称上涨时让利最少的达标组合优先。历史回测假设直接持有 ETF，约 45 天到期，收盘选档、次日开盘复核原单，未通过则裸持。单笔均值含重叠窗口，不年化。连续路径以期初敞口固定份额，按单、双数到期月分别滚动。开盘价无法验证同步成交，保护目标不保证全程最大回撤。

### 领口保护报价
在敞口保护中选择保护报价，填写同标的可锁份额。每个到期日的领口行附带三档 `plans`，主表沿用当前盘口。
当前盘口（book）只选一对合约，混合行权价（mixed）用整数张分配且每个合约仅用一次一档深度。目标挂单（target）按单对一档价试算所需数量，数量不足标记等待成交。
三档均先满足到期跌幅预算，再尽量保留同幅上涨的组合收益。无解时仅展示最小缺口。净付上限已扣手续费和滑点，须核对所有腿的实际合计价格。历史回测未引入当前深度。
