# US / SG / IPO 来源可行性实测（第 1 轮）

日期：2026-11-28。联网取证窗口：02:01:49–02:08:39 UTC，即北京时间 10:01:49–10:08:39。
范围：只读来源验证；仅新增本文档，不修改 engine、测试、依赖、安装配置或其他包，不提交、不发布。
基线：main，HEAD `420eb286c124732754e1a2213a2f38a1a01c242d`。开始时存在包外未跟踪 `.acl-reports/`，未触碰。

判定：**部分 GO，整体 NO-GO**。SEC 动态身份、SIC、财务的技术入口可用；不能据此承诺全市场完整覆盖、任意证券 3–5 家可比同行或完整 IPO 元数据。SG 有可读取的样本，但默认自动使用许可、覆盖分母、上市日期和部分字段冲突尚未解决。
GO 仅指所列来源/样本通过本轮可行性验证，不是实现、稳定性、全量覆盖或真实估值验收。条件 GO 的条件未满足前不进入对应接入实现。NO-GO 指当前约束及本轮证据不足以放行，不声称互联网上绝不存在其他来源。

取证方法：Python 标准库 urllib 在内存中发起 GET/HEAD，记录请求起始 UTC、真实 HTTP 状态、耗时、字节数及字段；未调用插件 Cache，未保存原始行情/财务缓存。请求间隔 0.6–1 秒、顺序执行、无自动重试、无登录、无关闭 TLS 验证、无代理轮换。Web 工具只用于规则/公开页面核验；其搜索索引内容与直接请求结果分别记载，未将索引命中当作本机成功。
以下时间均为当日 UTC，秒数是单次网络请求测量，非 SLA。Web 工具未提供 HTTP 状态时记“未提供”，不补写 200。证券字段仅为取证摘录，不构成完整财务校验。

## 一、美股

### 1. 身份、行业、财务实测

| ID | 起始 UTC | 实际请求 URL | HTTP / 耗时 / 大小 | 看到的字段与结论 |
|---|---|---|---|---|
| U1 | 02:01:51.839 | [company_tickers.json](https://www.sec.gov/files/company_tickers.json) | 200 / 4.714s / 796151 B | 10400 条；AAPL→320193；BRK-B→1067983；KO→21344；RDDT→1713445。实际键为 `cik_str,ticker,title`，不含行业、交易所、证券类型或上市日期。未发现 BRK.B 键；BRK-B 为来源规范写法。 |
| U2 | 02:01:57.154 | [company_tickers_exchange.json](https://www.sec.gov/files/company_tickers_exchange.json) | 200 / 1.641s / 521932 B | `fields=[cik,name,ticker,exchange]`；AAPL/Nasdaq、BRK-B/NYSE、RDDT/NYSE。 |
| U3 | 02:05:09.312 | [交易所名单复查](https://www.sec.gov/files/company_tickers_exchange.json) | 200 / 0.756s / 521932 B | 10400 行、7988 个不同 CIK；Nasdaq 4353、NYSE 3258、OTC 2574、CBOE 44、TXSE 14、exchange=null 157。含多证券/发行人，不是普通股数量。 |
| U4 | 02:01:59.396 | [Berkshire submissions](https://data.sec.gov/submissions/CIK0001067983.json) | 200 / 0.473s / 164079 B | `sic=6331`、`sicDescription=Fire, Marine & Casualty Insurance`、`tickers=[BRK-B,BRK-A]`、`exchanges=[NYSE,NYSE]`、`fiscalYearEnd=1231`、`entityType=operating`。 |
| U5 | 02:02:00.470 | [Apple submissions](https://data.sec.gov/submissions/CIK0000320193.json) | 200 / 1.119s / 164799 B | `sic=3571`、`sicDescription=Electronic Computers`、`tickers=[AAPL]`、`exchanges=[Nasdaq]`、`fiscalYearEnd=0925`。 |
| U6 | 02:03:06.325 | [KO submissions](https://data.sec.gov/submissions/CIK0000021344.json) | 200 / 0.719s / 158857 B | `sic=2080`、`sicDescription=Beverages`、`fiscalYearEnd=1231`。 |
| U7 | 02:03:07.644 | [Reddit submissions](https://data.sec.gov/submissions/CIK0001713445.json) | 200 / 0.714s / 82478 B | `sic=7374`、计算机处理/数据准备类；`fiscalYearEnd=1231`。四个 submissions 样本均有 SIC；未证明所有发行人均有值或长期稳定。 |
| U8 | 02:03:08.959 | [Apple companyfacts](https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json) | 200 / 1.503s / 3859564 B | `facts` 含 `dei,us-gaap,ffd`；512 个 us-gaap concept；收入、净利、权益均存在 `units.USD`，行含 `start/end,val,form,filed,fy,fp,accn`。某年度收入期间为 2025-09-28–2026-09-26，不能把 submissions 的 0925 固定套给所有年份。 |
| U9 | 02:03:11.063 | [Reddit companyfacts](https://data.sec.gov/api/xbrl/companyfacts/CIK0001713445.json) | 200 / 0.817s / 606050 B | 222 个 us-gaap concept；收入、净利、权益具 USD 单位；观测到 2024、2025 完整年度记录。未做完整年度数/所有模型字段验收。 |
| U10 | 02:02:31.534 | [SEC Webmaster FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions) | 200 / 0.239s / 96576 B | ticker 文件说明明确不保证准确性或覆盖范围；不支持“覆盖全部交易所普通股”的保证。另说明免费访问、自动访问限频及 User-Agent 要求。 |

U1 的 SHA256：`a312b31e2a7da0f9f4ada166e915f32c5114f44da74df2f4ab2a05d45ff44ce6`；U2/U3：`a4549a73d027584e90490c5b8ff207de3e6a607768c7de416144ef52e6474c84`。
判定：SEC 名单内 ticker→CIK、经来源确认的 BRK.B/BRK-B 别名关系、SIC 与结构化财务为技术 GO；投入默认使用前补真实联系标识。普通股类型筛选仍缺少该名单本身的类型字段；不能仅凭“在名单内”就认定普通股，也不能把找不到等同于证券不存在。
SIC 是粗分类证据，Berkshire 的保险 SIC、KO 的宽泛饮料 SIC 都不直接证明经营可比；本轮未建设行业映射或 ticker 模型表。

### 2. 同行入口、请求量与耗时

| ID | 起始 UTC | 实际请求 URL | HTTP / 耗时 | 真实结果 |
|---|---|---|---|---|
| U11 | 02:04:37.439 | [SIC 2080，40条 Atom](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC=2080&owner=exclude&count=40&output=atom) | 200 / 0.617s | XML 中有 company-info/cik/name/sic，包含旧公司及曾用名。**后来读到完整 robots 规则后排除该自动抓取路线，不再继续请求。** |
| U12 | 02:05:11.079 | [SIC 2080，100条](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC=2080&owner=exclude&count=100&output=atom) | 200 / 0.591s | 100 个 entry，有 next 分页；与 U3 的指定交易所名单相交得16个证券候选，包括 KO、KDP、ABEV、BF-A/B、STZ、DEO、BRCC 等。包含酒类和重复股类，不能称为16家可比公司。 |
| U13 | 02:05:12.673 | [SIC 3571，100条](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC=3571&owner=exclude&count=100&output=atom) | 200 / 1.125s | 首100条有 next；相交仅 AAPL、DELL、OMCL、OSS 四个证券。目标之外三个候选不等于三个业务可比同行。 |
| U14 | 02:05:14.799 | [SIC 6331，100条](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC=6331&owner=exclude&count=100&output=atom) | 200 / 4.189s | 首100条相交31个证券，包含 ALL 与 ALL-PH/PB/PI/PJ、AFG 与 AFGB/AFGC 等；名单缺类型字段，不能混算普通股与其他证券。 |
| U15 | 02:04:39.056 | [KO 公司页](https://stockanalysis.com/stocks/ko/company/) | 200 / 0.766s | `Industry=Beverages - Non-Alcoholic`，指向下一行行业页。 |
| U16 | 02:04:40.823 | [非酒精饮料行业页](https://stockanalysis.com/stocks/industry/beverages-non-alcoholic/) | 200 / 0.754s | 19个股票；看到 KO、PEP、MNST、CCEP、KDP、KOF、COKE 等链接。可以产生多于5个候选，但未完成逐家公司财务、规模、ADR/股类及业务可比性核验。 |
| U17 | 02:07:22.183 | [SEC submissions 批量包](https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip) | **HEAD 403** / 0.276s | `HTTP Error 403: Forbidden`；未改用其他方式绕过、未下载，不知道本次包大小及完整下载耗时。 |
| U18 | 02:07:23.459 | [SEC API 官方说明](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | 200 / 0.203s | 官方确有无需 key 的 submissions/companyfacts 和批量 ZIP 说明；文档存在不等于 U17 实测成功。 |

请求预算（区分实测与估算）：
- SEC 的目标识别+SIC：冷启动1次名单+1次目标 submissions；已有有效名单时1次 submissions。上述样本网络总和约 1.2–5.8 秒，不含本地计算/调度，不是批量稳定性测试。
- SIC Atom 的候选阶段若不考虑访问限制，需1次交易所名单+1次目标 submissions+P次分页；核验N家再加N次资料请求；财务、报价请求另计。U3、U12–U14 共4次实际请求、网络合计6.661秒，含三次1秒间隔的整段约9.9秒；这不是单家公司端到端可比同行验收。
- **该 Atom 路线不放行**：robots 明确 `Disallow: /cgi-bin`（A1）。此前只看到规则前半部分就做了少量探测；完整规则确认后停止并保留记录，不把200当许可。
- 不走 Atom、只逐个取 submissions，当前名单涉及7988个不同CIK。按1次/秒发起，光取全名单行业至少约2.22小时；即使用官方10次/秒上限也至少约13.3分钟，尚未计传输、失败及财务。均为请求数推算，**没有实际全市场扫描**，不满足约60秒冷启动预算。
- StockAnalysis 的 KO“公司页→行业页”2次请求合计1.520秒；核验3–5家需要再取3–5份资料，具体耗时未测，且插件自动采集许可未确认（A3）。不把页面候选数当最终同行数。
判定：免费且低限制的**任意代码3–5家可比同行保障 NO-GO**；少量候选发现技术可行，但许可、数据类型和业务可比性不能省略。可接受明确的不足3家状态，不以假同行填满。

### 3. 上市日期 / IPO

- U4–U7 的 submissions 顶层均未发现名称包含 date/ipo/listing 的字段；ticker名单也没有上市日期。SEC申报日期不是上市日期。
- U7 的 `filings.recent` 有 S-1（2024-02-22）、8-A12B（2024-03-20）、424B4（2024-03-21）；这些只是申报元数据。本轮未打开招股书。U6 的 KO 在2019、2020、2021、2024均有8-A12B，说明不能取这种表单日期直接判为新上市。
- U19：02:03:46.451，[Reddit 公司页](https://stockanalysis.com/stocks/rddt/company/)，200、0.531秒、93904B；明确看到 `IPO Date=Mar 21, 2024`、`IPO Price=$34.00`、`Stock Type=Common Stock`、`Share Class=Class A Shares`。U15也有KO IPO日期。证明有免费可见的字段化HTML样本，**不是已验证免费JSON API或全市场覆盖**。
- 判定：SEC-only 通用上市日期/发行价 NO-GO；StockAnalysis 样本技术可行但默认采集许可待确认。可继续采用“上市日期未知”和独立“财务历史不足”状态，不能以最早财报/股价/申报代替。

## 二、新加坡

### 1. 证券身份、行业、币种与财年样本

下表每个公司页都真实 GET 成功；`.SI` 是本任务输入形式，来源使用 SGX 裸代码，本轮未实现转换器，也没有验证全部 `.SI`。

| ID | 起始 UTC | URL | HTTP / 秒 | 字段证据 |
|---|---|---|---|---|
| S1 | 02:03:36.226 | [O39 公司](https://stockanalysis.com/quote/sgx/O39/company/) | 200 / 0.252 | `Ticker Symbol=O39`、Singapore Exchange、ISIN SG1S04926220、Banks - Regional / Financials、报价SGD、报告SGD、January–December。未见IPO日期字段。 |
| S2 | 02:03:37.478 | [C6L 公司](https://stockanalysis.com/quote/sgx/C6L/company/) | 200 / 0.517 | Singapore Airlines、ISIN SG1V61937297、Airlines / Industrials、报价SGD、报告SGD、April–March。未见IPO日期字段。 |
| S3 | 02:03:38.995 | [D01 公司](https://stockanalysis.com/quote/sgx/D01/company/) | 200 / 0.566 | DFI Retail、ISIN BMG2624N1535、Grocery Stores / Consumer Staples、报告USD、January–December；页面同时出现“Currency is SGD”和“Price in USD”，报价字段有冲突，不能只读第一个币种。 |
| S4 | 02:04:45.848 | [D05 公司](https://stockanalysis.com/quote/sgx/D05/company/) | 200 / 0.567 | DBS、Banks / Financials、报告SGD、January–December、ISIN SG1L01001701；行业只链接行业总页，未见专属Banks列表或IPO日期字段。 |
| S5 | 02:04:47.416 | [U11 公司](https://stockanalysis.com/quote/sgx/U11/company/) | 200 / 0.853 | UOB、Banks - Regional / Financials、报告SGD、January–December、ISIN SG1M31001969；未见IPO日期字段。 |
| S6 | 02:04:44.422 | [SGX 股票列表](https://stockanalysis.com/list/singapore-exchange/) | 200 / 0.425 / 393387B | 标题623 Stocks，说明为活跃交易列表且汇总值为SGD；本次HTML提取到397个不同SGX证券链接，不能把标题数量当已提取记录数或普通股分母。 |
| S7 | 02:06:49.853 | [同一列表字段核查](https://stockanalysis.com/list/singapore-exchange/) | 200 / 0.392 | HTML未展示Industry列；内嵌脚本的 `industry` 命中是列定义，不是已验证的全市场行业数据。未调用未公开接口或批量拉取全部公司页。 |
| S8 | 02:06:05.193 | [Twelve Data SGX stocks](https://api.twelvedata.com/stocks?exchange=SGX) | 200 / 1.316 / 167058B | JSON `status=ok`，625条；五个样本均有 `symbol,name,currency,exchange=SGX,mic_code=XSES,type=Common Stock`。D01明确USD，其余四个SGD；`isin/cusip=request_access_via_add_ons`不是实际标识。没有行业、报告币种、上市日期。 |
| S9 | 02:06:48.355 | [无效代码页](https://stockanalysis.com/quote/sgx/ZZZZZZINVALID/company/) | **404** / 0.497 | `HTTP Error 404: Not Found`，页面标题404 - Page not found。仅证明该来源路径无页面，不等于独立核实所有市场不存在该证券。 |

覆盖结论：有银行、航空、零售共5个成功公司页和625条第三方身份记录；未取得当前SGX官方普通股全量基准，因此**不能报“覆盖率100%”或计算准确覆盖比例**。S6标题623与S8记录625口径未对齐。Web搜索索引另显示同一StockAnalysis列表624，进一步说明索引快照不能替代此次GET。
报价币种可在S8逐证券读取；报告币种、金额单位、财年由S1–S5及下面财务表读取。D01的来源内冲突必须保留并核对，不能宣称仅靠一个页面所有字段都可靠。会计准则、合并范围和全模型字段完整性本轮未验证。

### 2. 财务原始页面是否可用

| ID | 起始 UTC | URL | HTTP / 秒 | 字段证据 |
|---|---|---|---|---|
| S10 | 02:03:40.562 | [O39 财务](https://stockanalysis.com/quote/sgx/O39/financials/) | 200 / 1.021 | 金额million SGD；Jan–Dec；FY2021–2025五个完整年度列，另有TTM；FY2025实际截止2025-12-31。不同表的TTM日期不一致，不能按同一年度拼接。 |
| S11 | 02:03:42.583 | [C6L 财务](https://stockanalysis.com/quote/sgx/C6L/financials/) | 200 / 0.970 | million SGD；Apr–Mar；FY2022–2026五个完整年度列，FY2026截止2026-03-31，另有TTM。固定12-31错误。 |
| S12 | 02:03:44.553 | [D01 财务](https://stockanalysis.com/quote/sgx/D01/financials/) | 200 / 0.897 | million USD；Jan–Dec；FY2021–2025；报告USD不应随SG市场默认改为SGD。 |
| S13 | 02:08:02.168 | [D05 财务](https://stockanalysis.com/quote/sgx/D05/financials/) | 200 / 1.123 | million SGD；FY2021–2025；净利行有完整数字，另有TTM。 |
| S14 | 02:08:04.291 | [O39 资产负债表](https://stockanalysis.com/quote/sgx/O39/financials/balance-sheet/) | 200 / 0.481 | FY2025 Total Assets=675688（million SGD）；不同股数字段并存；TTM Total Assets为“-”，不能填0。 |
| S15 | 02:08:07.257 | [C6L 资产负债表](https://stockanalysis.com/quote/sgx/C6L/financials/balance-sheet/) | 200 / 0.466 | FY2026截止3月31日；FY2026 Total Assets=43413（million SGD）；历史股数变化明显，未做拆股/增发完整核对。 |
| S16 | 02:08:05.773 | [试探cash-flow路径](https://stockanalysis.com/quote/sgx/O39/financials/cash-flow/) | **404** / 0.484 | 路径不正确，不能据此断言无现金流数据。只读检查现有provider后发现其使用下一行路径。 |
| S17 | 02:08:37.468 | [O39 现金流](https://stockanalysis.com/quote/sgx/O39/financials/cash-flow-statement/) | 200 / 0.313 | million SGD；FY2021–2025；FY2025 Operating Cash Flow=-32156、Free Cash Flow=-33139。银行现金流不可机械套工业公司FCF估值。 |
| S18 | 02:08:38.781 | [O39 比率](https://stockanalysis.com/quote/sgx/O39/financials/ratios/) | 200 / 0.252 | FY2025 ROE=12.20%；Current为“-”；百分比和每股值不能随金额列统一乘百万。 |
| S19 | 02:06:45.645 | [Twelve Data O39 profile](https://api.twelvedata.com/profile?symbol=O39&exchange=SGX) | **403** / 0.362 | JSON `code=403,status=error`，message指出该接口仅grow/pro/ultra/venture/enterprise计划可用。没有取得实际profile字段。 |
| S20 | 02:06:47.007 | [Twelve Data O39 income_statement](https://api.twelvedata.com/income_statement?symbol=O39&exchange=SGX&period=annual) | **403** / 0.347 | JSON `code=403,status=error`，message指出该接口仅pro/ultra/venture/enterprise计划可用。没有取得报表；不能断言付款后该证券所有字段必定齐全。 |

判定：StockAnalysis 的SG财务样本技术条件GO，但这是字段化HTML，不是已验证的公开JSON API；默认插件自动采集许可未确认，现有provider固定年末/单位/补充来源标注也不能直接扩用。免费页面观测到五年，不是公司仅存在五年，更不能标成次新股。Twelve Data财务在本轮“免费、无新账号”约束下NO-GO。

### 3. 同行与上市日期

- S1/S5的Banks - Regional链接实际指向[美股行业页](https://stockanalysis.com/stocks/industry/banks-regional/)：02:04:42.577 GET 200、0.844秒、282239B，324只证券，前列HDB、IBN、MFG、USB等，未提取到SGX证券链接；**它不是SG银行同行表**。
- S4的DBS标签只有Banks，S1/S5为Banks - Regional，说明精确字符串相等会漏掉本地银行候选；S6/S7未验证全市场行业列，无法用一次列表请求可靠构建SG细分行业索引。3家样本银行也只有目标外2家，不应虚称3–5家同市场同行。
- 逐公司取行业需要额外请求；按S8的625条候选、1次/秒发起，理论至少10.4分钟，未计网络和失败，且未验证授权和记录类型筛选。没有做全量扫描，此耗时为算术估算。
- SGX官方[Singapore Airlines公司资料](https://links.sgx.com/1.0.0/corporate-information/2128)的搜索索引显示ISIN和1985-12-18主板上市，但随后直接Web打开为**403 Forbidden**（02:04:37–02:05:09调用窗口）。这是候选线索，不是本轮可自动读取的上市日期来源。
- [SGX corporate-information](https://www.sgx.com/securities/corporate-information)直接Web打开只返回浏览器不受支持页面，未获得证券表；S1–S5也未见IPO字段。判定：SG全市场同行/通用上市日期默认自动接入NO-GO，日期可未知。未打开年报、研究报告或招股书补齐。

## 三、访问条件

“允许/需许可/禁止/未知”是对本任务自动访问用途的保守工程分类，不是法律意见。robots不等于数据许可证；200不等于许可；文档中的API使用许可也不能扩张成网站任意抓取授权。

| ID / 来源 | 实测规则证据、抓取时间（UTC） | 分类及限制 | 限频 / User-Agent |
|---|---|---|---|
| A1 SEC | [www robots](https://www.sec.gov/robots.txt)：02:01:49.507 GET 200，0.485秒，2736B；02:02:30.565第二次GET **403**，0.368秒。Web于02:06:42–02:07:22窗口取得完整规则，含 `Disallow: /cgi-bin`。U10/U18规则正文GET成功。 | **允许**官方公开JSON API及名单按公平访问使用；**禁止爬取**robots排除的/cgi-bin路线，本报告不放行Atom自动同行。初次规则输出截断导致较晚才确认该路径限制，已停止并保留探测记录。 | 官方上限10请求/秒；应声明组织/应用与真实联系信息。此次使用明确研究UA，未伪装浏览器；没有配置真实联系邮箱，不视作生产UA合规验收。 |
| A2 data.sec.gov | [robots](https://data.sec.gov/robots.txt)：02:01:50.592 **404**，0.647秒，XML `NoSuchKey`、`Key=robots.txt`；U4–U9均200。 | API使用依据U18明确授权，而不是用robots 404推导无限制；**允许**按SEC规则使用。 | 与SEC公平访问限制合并考虑，不能多机器/域名各算上限。未压测限频。 |
| A3 StockAnalysis | [ToS](https://stockanalysis.com/terms-of-use/)：02:02:34.577 200，0.190秒，73976B；[robots](https://stockanalysis.com/robots.txt)：02:02:33.756 200，0.221秒，247B。 | **允许（附条件）**遵守robots的AI agent/爬虫例外用于本轮少量研究；**未知/需澄清许可**：普通插件脚本是否符合例外及数据用途。条款另禁止一般自动采集、竞争数据库/产品及训练用途；不自动把AI研究例外延伸到插件长期取数。 | robots通配组禁/e/、/p/；dotbot/BLEXBot/mj12bot禁全站。本文所测公开页面不在通配禁区。未找到公布的固定RPS或强制UA格式；未知不等于无限制。本轮使用识别为AI-agent研究的UA。 |
| A4 SGX网站 | [robots](https://www.sgx.com/robots.txt) Web读取为 `User-agent:*; Allow:/`；本机02:02:32.373 TLS失败。[现行terms](https://www.sgx.com/terms-use)本机02:02:33.092 TLS失败，Web只返回不支持浏览器提示。 | **未知**：没有成功获得本轮现行条款正文，不能依robots Allow判为可复用数据。搜索索引关于个人非商业用途/需许可的文字仅为线索，未作为已核实许可。 | 公布限频、自动访问UA要求本轮未确认。 |
| A5 SGX links/集团站 | [links robots](https://links.sgx.com/robots.txt)本机02:06:02.642 TLS失败；Web不可访问；公司页直接Web403。[集团terms](https://www.sgxgroup.com/terms-use)02:06:03.773 TLS失败，Web也仅浏览器提示。 | **未知**自动抓取许可；公司资料当前路径**技术NO-GO**。收到403后未用其他UA/代理/浏览器绕过。 | 未确认。 |
| A6 Yahoo | [ToS](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)02:02:35.368本机200，1.990秒，171656B；Web相同URL曾报999 Unknown Status Code。[Finance robots](https://finance.yahoo.com/robots.txt)02:02:37.958 200，0.260秒。 | **需许可**：条款要求自动收集获得事先明确许可。robots对ChatGPT-User、GPTBot等明确禁全站；本轮没有请求股票资料或隐藏行情接口。 | 本轮未确认获授权Finance API配额/UA要求；不提供猜测数字，不把yfinance可调用当许可。 |
| A7 Twelve Data | [ToS](https://twelvedata.com/terms)02:06:07.510 200，1.177秒；[www robots](https://twelvedata.com/robots.txt)02:06:42.874 200、0.173秒；[api robots](https://api.twelvedata.com/robots.txt)02:06:44.047 200、0.596秒，通配组禁全站。 | 正式API按套餐/条款授权使用，与搜索爬虫抓取区分；**需确认许可范围**：无key公共stocks用于插件的缓存/展示权限。明确禁止超配额、未授权外部分发及免费层商业使用。S19/S20付费权限403，不绕过。 | [价格页](https://twelvedata.com/pricing)02:06:09.687 200、1.672秒：Basic 8 credits/min、800/day；这是套餐额度，不证明无key stocks实际额度。未找到额外UA要求。 |

访问失败原样分类补充：
- Python访问SGX的错误均为 `SSL: CERTIFICATE_VERIFY_FAILED` / `unable to get local issuer certificate (_ssl.c:1018)`，没有HTTP响应状态，不能写为403，也不能据此断言SGX服务器故障。未关闭证书校验。
- PowerShell Invoke-WebRequest复核www.sgx.com的robots（02:04:04.864）、terms（02:04:05.091）、reference-data-feed（02:04:05.142）均报“基础连接已经关闭: 接收时发生错误。”；没有HTTP状态。
- Web的[SGX参考数据产品页](https://www.sgx.com/data-connectivity/reference-data-feed)直接打开只有浏览器不支持提示，状态未提供；搜索索引有Issuer Master/Security Master/Financial Statements、XML/SFTP/订阅用户资料，但没有拿到实际数据或报价，不能以产品文案代替数据验收。
- [旧SGX条款下载链接](https://www.datadirect.sgx.com/LinkClick.aspx?fileticket=BOhAdVqTUVQ%3D&portalid=0)于02:04:37–02:05:09的Web调用窗口返回404，不作为现行条款。
- Twelve Data robots的Web读取曾报“not accessible via this tool”，随后本机GET真实取得200；两者是不同通道观察，不删除失败记录。API接口仅作正常产品访问探测，没有伪装身份或解除403。
- 所有403均没有触发绕过或自动重试；SEC robots的第二次请求原意是补取被输出截断的全文，发生403后该本机URL未再请求。全文限制由Web规则核验获知；没有继续请求被排除的/cgi-bin。

## 四、缺口与替代

| 缺口 | 当前约束下结论 | 替代及成本（不是实施承诺） |
|---|---|---|
| SEC真实联系标识 | 当前provider的SEC_UA还使用research@example.com占位，本轮探测UA明确写contact not configured；不能当作生产标识。 | 用户提供可用于SEC请求的真实联系邮箱/应用标识；金钱成本0。本文不写入或修改配置。 |
| US完整普通股名单 | U1–U3缺类型字段，U10不保证范围，不能承诺任意有效代码全覆盖。 | 名单内动态识别、名单外明确“来源未覆盖/待核实”；若需全量证券主数据，另验证授权交易所/供应商来源，价格与工作量尚未知。 |
| US同行 | SIC Atom虽技术200但robots排除；StockAnalysis许可未确认；逐CIK扫描无法满足60秒冷启动。 | 接受同行不足；或另行批准一次性合法来源行业索引。免费SEC逐CIK索引至少7988次请求，按1次/秒至少2.22小时；批量ZIP本机HEAD403，下载成本/大小未知。不能擅自新增后台刷新或服务。 |
| SG行业、财务和IPO信息 | StockAnalysis样本有字段但插件许可未确认；SGX直接访问失败；Twelve Data profile/financials明确付费403。 | 先保留SG自动接入阻塞；申请StockAnalysis针对具体插件用途的书面许可，费用未知，本轮不联系他人。用户已有合法结构化资料可另作输入，但本轮不扩建导入架构。 |
| 商业API备选 | S19/S20证实当前权限不够；未验证付费后SG具体覆盖。 | Twelve Data价格页：Grow最低$29/月（年付折算$24/月），Pro最低$99/月（年付折算$82/月）；profile错误指向Grow以上、income_statement指向Pro以上。**这些不是SG完整覆盖/分发许可的报价**，还需套餐、交易所、数据用途确认。当前不购买、不注册。 |
| SGX官方Reference Data Feed | 仅取得索引产品说明，正式页面/数据未成功读取。 | 可列为待询价授权来源；金额、许可范围、接入工作量未知，不声称免费，也不编造价格。 |
| 上市日期与财务历史混淆 | SEC无直接IPO字段；SG样本未见IPO日期；五年网页窗口不是上市年龄。 | 上市日期未知时保持未知；历史按实际可比财年数量降级，IPO价格可缺失。现有明确次新分档规则无需改变。 |
| 财务口径/来源冲突 | C6L三月年末、D01报价提示冲突、O39 TTM缺值及跨表日期差异。 | 在后续授权轮次逐字段处理并保留来源；需要解析与核验工作，未估算开发天数，不扩展经营模型。 |

待用户决定的是：是否接受美股身份/SIC先行、同行及IPO字段可缺失；SG是否继续保持阻塞等待许可/授权源，或允许另行评估付费来源；以及SEC正式请求联系标识。建议保持免费边界，美股按已有通过项推进，SG不以未获确认的抓取许可强行接通。**这些决定不在本轮自动执行。**

## 五、结论表

| 环节 | 市场 | GO / NO-GO | 实测依据与放行边界 |
|---|---|---|---|
| 动态身份/股类别名 | US | **条件GO** | U1–U4返回CIK与BRK-A/B；BRK.B是待实现的输入规范化。补真实SEC联系标识；仅对名单覆盖范围承诺。 |
| 全交易所普通股完整覆盖 | US | **NO-GO** | U3有多证券、OTC、空交易所且无类型；U10官方不保证范围，未有全量基准。 |
| 行业/SIC | US | **条件GO** | U4–U7四样本200；仅粗分类证据，不能推断所有公司稳定可取或自动选择专用模型。 |
| 结构化年度财务 | US | **条件GO** | U8/U9 companyfacts200，有单位、实际期间和申报来源；未验收所有taxonomy/模型字段。 |
| 任意证券3–5家可比同行 | US | **NO-GO** | U11–U16仅证明候选技术入口；A1排除Atom默认抓取；A3许可待确认；60秒内免费可比性保障未成立。 |
| 上市日期/IPO发行价 | US | **NO-GO（默认通用来源）** | SEC无直接字段；U19仅StockAnalysis样本可见，A3许可未确认。允许字段未知。 |
| 动态身份/报价币种 | SG | **条件GO（技术）；许可待确认** | S1–S8五样本/625记录；D01的USD有JSON依据，但无官方全量对账及默认使用许可结论。 |
| 行业 | SG | **条件GO（样本）；默认接入暂不放行** | S1–S5有行业，DBS标签粒度不同；A3/A4许可缺口仍在。 |
| 同行 | SG | **NO-GO** | 行业链接实际为美股列表；SG全量行业列未验证，不足3家不能填满。 |
| 财务/报告币种/单位/财年 | SG | **条件GO（样本）；默认接入暂不放行** | S10–S18页面可读并暴露五年和非12月年末；S19/S20付费403，自动访问许可未确认。 |
| 上市日期/IPO | SG | **NO-GO** | SGX公司页直接403；其他直接页面未见日期；搜索索引日期不算成功取数。 |
| US+SG+IPO完整默认接入 | 两者 | **NO-GO** | 没有满足免费、低限制、覆盖可证明、无需新账号的完整来源组合；不是“所有环节都失败”。 |

交付边界：新增本证据文档；没有实现、测试修改、模型/服务扩展、安装、git commit或npm发布。本轮为文档与联网取证，未运行会产生缓存/打包产物的pytest/npm测试或打包；不将本文当作代码回归、打包或真实UI验收。已停在第1轮，等待验收，不进入第2轮。
