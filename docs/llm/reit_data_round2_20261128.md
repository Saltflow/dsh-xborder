# REIT 第 2 轮验收：身份、数据记录与提前分流
日期：2026-11-28；状态：实现与本轮核验完成，待用户验收，未提交。
范围仅为 REIT 数据层；不计算分派率、IRR、残值或买入价，不生成投资报告，不改 report.py / 前端 / 美股 / 科技及既有行业模型。

## 入口与分流
选择复用 `xborder data <code>`，沿用 --refresh、--offline、--json-out；不新增另一套命令参数。
本次真实执行采用包内 Python 环境：设置 PYTHONPATH=engine、XBORDER_CACHE_DIR=.tmp/reit-round2/cache 后，执行 `python -B -X utf8 -m xborder data <code> --refresh --json-out .tmp/reit-round2/<code>.json`。
508/180 只作候选检索；RPT_REITS_BS_BASICINFO 的代码、SECUCODE、名称及 SECURITY_TYPE 证明身份，后缀与来源交易所冲突则拒绝。空结果或未知类型不降级 ETF。
Company 增加 is_reit；pipeline.load_data 在企业历史取数前调用独立提供器。ResearchRepository.load_company 拒绝直接将 REIT 当企业加载。
build_bundle 对已确认的 REIT 在股票历史门槛和 ETF 路径前拒绝报告/估值，并提示 data 入口；字符串候选先核实元数据，不凭前缀确认类型。
非 REIT 的 data 调用仍走原 load_company；原有股票、ETF、行业数据/估值路径不改。

## 数据语义
- A：基金身份、成立/上市日、合同期限、精确份额及来源时点、最新观测报价与源时间；不是交易可执行性判断。
- B：每份季报的单季起止、累计起点、可供分配/实际分配（单季＋累计）、披露日、份额、资产范围、原始表格片段和 URL。金额用十进制字符串（元），份额用整数。
- 缺单季但有相邻同口径 YTD 时才差分；未配对/跨资产范围/缺金额则留空。不同资产范围不得标成可比四季；只判断期间齐备，不计算 TTM 金额。
- C：公告日、登记日、场内/场外除息日、场内/场外发放日、每份金额、状态。元/10份明确除以10；不拿场外日期替代所选场内份额。
- 公告未来发放＝待支付；日期经过但未有支付证据＝已过公告支付日，到账未核实；有确认依据才可标已到账。不会仅因日期经过自动加入实际分派。
- 本轮 C 取定向列表最近一次收益分配公告；B 的已实现分配来自季报，不与 C 相加。不是全历史分派账本，也不是个人账户到账核验。
- D：项目清单、资产类别、权利/期限/无偿受让条款摘录与披露日；source_kind=vendor_summary_not_original_contract，逐项目权证尚未完成核验。
精确份额取 TOTAL_SHARE＋TOTAL_SHARE_KM，并与最新季报份额交叉核对；NEW_SHARE 只用于舍入范围一致性检查，不作为份额数。冲突留空。
份额时点明确保留：有季报时为报告期末，煤电为成立时点；基础资料为本次抓取观察值，不声称完整检查了全部期后股份事件。
季报最多读取5份各前8页有关身份/扩募/分配表，分派公告前3页；公告按代码最多3页×30条，找到5份季报或列表结束即停。缺字段显式留空，不让模型通读报告。
PDF 定向解析新增 pypdf>=6.0,<8；仅在 REIT PDF路径导入，已有包名/private/分发清单不改。缓存位于包内且不打包，不新增后台任务。

## 五只真实复核
以下金额均为人民币元，未年化；4份最新季报均于2026-10-27披露。每个 JSON 包含请求 URL、HTTP、抓取时间、SHA、缓存状态及原表片段。
| 代码/JSON | 精确份额 | 最新单季 | 单季可供分配 | 累计可供分配 | 单季/累计实际分配 | 期间结论 |
| --- | --- | --- | --- | --- | --- | --- |
| [508091](../../.tmp/reit-round2/508091.json) | 400,000,000 | 2026-07-01—2026-09-30 | 26755877.44 | 79793382.41 | 53031999.48 / 83472002.19 | 四季资料齐备；本轮不计算TTM金额 |
| [180603](../../.tmp/reit-round2/180603.json) | 1,000,000,000 | 2026-07-01—2026-09-30 | 46569341.31 | 138738402.35 | 45979991.20 / 138189989.45 | 四季资料齐备；本轮不计算TTM金额 |
| [508081](../../.tmp/reit-round2/508081.json) | 1,000,000,000 | 无 | 缺 | 缺 | 缺 / 缺 | 无完整季度 |
| [508030](../../.tmp/reit-round2/508030.json) | 200,000,000 | 2026-07-01—2026-09-30 | 65953692.29 | 78750090.98 | 0 / 0 | 不足四季 |
| [508077](../../.tmp/reit-round2/508077.json) | 947,803,412 | 2026-07-01—2026-09-30 | 23045667.76 | 68350222.69 | 22766227.04 / 59161868.05 | 扩募/资产范围断点 |
508030 累计期间为2026-05-28—2026-09-30（成立日次日），其余最新累计期间为2026-01-01—2026-09-30。508081 不存在成立后完整季度，本轮没有套用募集预测或伪造季报。
508077：扩募完成2025-12-18、资产并表2025-12-25、新份额上市2026-01-12；2025Q4标mixed，之前标initial，之后标after:2025-12-25。最近四季虽齐，范围不具备直接可比性。
180603 的2025Q3实际单季分派原表为“—”，保留null与缺口；没有擅自改成0。508030季报明确写“无”的实际分配才记录0。
| 代码 | 公告日 | 登记日 | 场内除息日 | 场外除息日 | 场内发放日 | 场外发放日 | 元/份 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 508091 | 2026-11-26 | 2026-11-30 | 2026-12-01 | 2026-11-30 | 2026-12-04 | 2026-12-02 | 0.0669 | 待支付 |
| 180603 | 2026-11-25 | 2026-11-27 | 2026-11-30 | 2026-11-27 | 2026-12-02 | 2026-12-01 | 0.04656 | 待支付 |
| 508077 | 2026-11-25 | 2026-11-27 | 2026-11-30 | 2026-11-27 | 2026-12-03 | 2026-12-01 | 0.02431 | 待支付 |
508081、508030 本次定向列表未取得可解析的收益分配公告，因此 C 为空并写明缺口，不补假日期；508030 的季报实际分派为0与“没有取到公告”是两个独立事实。
最新季报及公告原始来源：
- 508091：[2026Q3季报](https://pdf.dfcfw.com/pdf/H2_AN202610261830939423_1.pdf)；[最近分派公告](https://pdf.dfcfw.com/pdf/H2_AN202611251832025133_1.pdf)；[基金基础资料](https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_REITS_BS_BASICINFO&columns=ALL&filter=%28SECURITY_CODE%3D%22508091%22%29&pageSize=5&pageNumber=1)。
- 180603：[2026Q3季报](https://pdf.dfcfw.com/pdf/H2_AN202610261830940996_1.pdf)；[最近分派公告](https://pdf.dfcfw.com/pdf/H2_AN202611241831994088_1.pdf)；[基金基础资料](https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_REITS_BS_BASICINFO&columns=ALL&filter=%28SECURITY_CODE%3D%22180603%22%29&pageSize=5&pageNumber=1)。
- 508081：[基金基础资料](https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_REITS_BS_BASICINFO&columns=ALL&filter=%28SECURITY_CODE%3D%22508081%22%29&pageSize=5&pageNumber=1)。
- 508030：[2026Q3季报](https://pdf.dfcfw.com/pdf/H2_AN202610261830931691_1.pdf)；[基金基础资料](https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_REITS_BS_BASICINFO&columns=ALL&filter=%28SECURITY_CODE%3D%22508030%22%29&pageSize=5&pageNumber=1)。
- 508077：[2026Q3季报](https://pdf.dfcfw.com/pdf/H2_AN202610261830939428_1.pdf)；[最近分派公告](https://pdf.dfcfw.com/pdf/H2_AN202611241831987293_1.pdf)；[基金基础资料](https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_REITS_BS_BASICINFO&columns=ALL&filter=%28SECURITY_CODE%3D%22508077%22%29&pageSize=5&pageNumber=1)。
## 验收与限制
离线新增24项检查：YTD差分与不配对拒绝、扩募前/过渡/后分段、待支付不当实派、不足四季、未知类型拒绝ETF、代码/交易所冲突、金额与元/10份解析、企业取数/报告路径保护和CLI JSON输出。
原有749项未修改；最终全量 Python：773 passed，60项已有 BeautifulSoup/lxml DeprecationWarning；前端既有 Node 检查：45 passed。
仓库 npm run check 已由 npm test 执行并通过；npm run pack:check 退出0，包中包含3个新增 REIT 模块，不含生成数据/缓存；分发清单与private不变。
npm 包装命令本次未全绿：首次 npm.ps1 被系统脚本签名策略拒绝，改用 npm.cmd 后固定 .tmp/pytest 的清理触发 WinError 5（707 passed、66 setup errors）。未改系统策略/ACL或仓库根脚本。
随后用同一包内Python、全套测试及新的包内临时目录重跑通过：`python -X utf8 -m pytest --basetemp=.tmp/pytest-reit2-final-20261128 -o addopts= -q --tb=short`；Node测试单独运行通过。没有把环境错误隐去或删测试换通过。
真实复核使用实际网络数据，5只各执行了 --refresh；中核汇能修正累计起点后从同一有来源缓存离线重放。份额、最新单季/累计金额、场内付款日期另与人工记录的原表值对照，5/5一致。
原始参考：pypdf 官方说明 https://pypdf.readthedocs.io/en/stable/user/extract-text.html；PDF表格无语义保证，因此本轮只支持已核验版式，未知版式报缺口，不声称任意REIT报告均可解析。
本轮未做收益率、估值或报告/UI验收；没有个人账户到账事实、完整历史分派扫描、所有期后扩募排查或逐项目原合同法律核验。
本轮累计新增 788 行（含改写时重复新增；恢复0）；最终差异新增 778 行。达到300/600行时已即时报告。生成的5份JSON、按需缓存和打包日志另列于 .tmp/reit-round2，不计源码行，不纳入包或提交。

