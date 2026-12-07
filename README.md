# 跨市场投研 · XBorder — DSH 插件

在 DSH Web UI 左侧栏新增 **跨市场投研** 面板。输入公司代码后，插件自动：

1. 核验并选择最多 5 家可比同行，不足 3 家时如实说明；
2. 拉取最近最多 7 个完整财年的经营、估值与股东回报数据，缺项留空；
3. 按已有行业模型或明确标注的通用财务代理做三情景预测，历史或必需字段不足时停止估值；
4. 计算 5% / 7% / 9% hurdle 对应的买入价；
5. 在面板中展示结论、价格纪律、情景表和完整 Markdown 报告。

**不需要使用 CLI。** CLI 只是 Host 半内部调用的研究引擎入口。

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
5. 面板会显示：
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
  缺少生成依据且没有完整手工计划时，报告列出缺项并停止估值。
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
| <3 | 保留公司资料与已取得财务，不自动生成三情景估值 |

报告头部和来源节展示上市日期、年数、分档及降级原因；`data` JSON 带实际年数，`identity` 不加载财务，年数为 `null` 并说明未判定。

### 已知限制

- 美股历史年末行情缺失时，年末 PE/PB 和区间 TSR 为空；内置 KO 同样可能受影响。这是既有取数问题，本次没有修复，不补造价格或回报。
- SG 同行仅限上述可核验候选，数量不足会显示 `peers_insufficient`，不拿美股行业页补齐。
- SG 同行候选目前依赖手工清单，不等于 SGX 全市场同行发现；补充清单不是行业来源，后续应由可靠的 SGX 行业来源替换。
- 银行缺 NIM 等经营 KPI 时停止估值；D05、O39 当前均有此限制，不改用工业模型绕过门槛。
- StockAnalysis 页面结构变化可能触发内嵌解析回退到表格或明确失败，需要人工复核；403/429/超时不代表证券不存在，404 表示该来源没有此页面。
- 财务代理不是行业专用模型；短历史和来源缺项可能使估值不可用。SG 财务按来源 fiscal year/millions 归一，DBS 手工年报补充只作用于 D05。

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

## 公募 REIT（1.4.0）

支持沪市 `508xxx`、深市 `180xxx` 公募 REIT。代码前缀只用于筛选候选，最终通过基金元数据核验证券类型、名称及交易所；身份无法核实就报错，不按前缀直接认定，也不回退成 ETF 或普通企业。
取数由用户操作触发，复用缓存：基金资料、行情与公告来自已有 Eastmoney 接口，季报只读取已定位的分配及调整表，保留 URL、PDF SHA256 和抓取时间。

### 三种分派率

三种口径均以对应的每份金额除以当前价格，不能相互替代：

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

## A 股 ETF（指数基金）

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
本次开源范围仅为 XBorder，不包含 monorepo 的其他插件。`private: true` 保留，禁止发布到 npm registry；它与源码许可及远端仓库可见性是独立事项。

```bash
cd packages/xborder             # 从 dsh-plugins 仓库根目录进入包
npm pack --dry-run               # 先检查打包内容
npm run pack                    # 生成 dist/dsh-xborder-1.4.0.tgz
```

- `npm pack` 生成的是可安装的 npm tarball，内含 `index.js`、`client.js`、`engine/`、
  locale、icon 和 README。
- 包名为 `dsh-xborder`，仅用于 Git 或本地安装。
- monorepo 源码位于 [dsh-plugins/packages/xborder](https://github.com/Saltflow/dsh-plugins/tree/main/packages/xborder)；远端访问仍取决于仓库权限，本准备工作不改变远端可见性。
- DSH 安装目录应指向 `packages/xborder` 的绝对路径，或安装该包生成的 tarball；monorepo 根目录不是插件包。
- 本地开发 Python 环境为本包 `.venv`；运行仓库根目录测试时会自动选用它。原 standalone 不再作为安装、打包或测试根。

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

在 monorepo 根目录另执行 `npm run check`、`npm test`、`npm run pack:check`。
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

数据来自东方财富、SEC、Yahoo 等公开接口及公开披露，仅用于研究示例，不构成投资建议，也不构成对上游数据的再分发授权。统一说明见仓库 [DATA_NOTICE.md](../../docs/DATA_NOTICE.md)（安装归档可查阅[在线版本](https://github.com/Saltflow/dsh-plugins/blob/main/docs/DATA_NOTICE.md)）；本节同时保留归档内可读的完整边界。
