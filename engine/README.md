# Cross-Market Investment Research — MVP

一个**独立运行**的跨市场投研插件：输入一家上市公司，核验最多 5 家可比同行，
拉取最近最多 7 个完整财年的经营/估值数据，按已有行业模型或通用财务代理做预测，
并反推 5% / 7% / 9% hurdle 对应的最高买入价。

它不是交易系统，不接券商，不做实时行情监控，也不依赖本仓库 `src/` 的任何实现。

## 增长质量与事件层

- 收入增长不再直接使用 7 年首尾 CAGR。若 7 年 CAGR 为正、但最近 2 年或最新报告期同比为负，
  标记 `trend_break`，基准增长降为 0%，不自动假设均值回归。
- 利润率/FCF 转化率使用 7 年去极值均值（7 年以上去 2 高 2 低；5–6 年去 1 高 1 低）。
- 并购/追溯调整/股本事件放在 `data/events/<company>.yaml`，每个事件带来源、置信度和复核状态。
  未披露的并表收入保留 `null`，不按 0 处理。
- Agent/研究员可以输出同样 JSON schema 的事件候选，然后导入：
  `python -m xborder events-import 600750.SS candidates.json`
- 导入默认**按 event_id 合并**到用户事件目录（`~/.cache/xborder-research/events`），
  不覆盖安装包里的只读种子；`--replace` 才整体替换。全部候选非法时非零退出且不改旧文件。
- 行情缓存 TTL 15 分钟、财报 1 天；`--refresh` 强制刷新，失败回退会标记 `stale`。
  报告和 UI 会显示数据新鲜度警告。
- `600750.SS` 已登记江中饮片 51% 同一控制下并购（2023 追溯调整）和精诚徽药并购；
  报告会显示增长质量桥、EPS bridge 和并购事件表；动态同行包括云南白药、片仔癀、
  华润三九、同仁堂、白云山。
- UI 中情景/时间范围只影响预测图；同行市场只影响同行对比表和散点。

## 快速开始

```bash
cd xborder_research
python -m pip install -r requirements.txt

# 中国神华（能源）
python -m xborder report 601088 --out reports/601088.md --json data/snapshots/601088.json

# 招商银行（金融）
python -m xborder report 600036 --out reports/600036.md

# 贵州茅台（消费）
python -m xborder report 600519 --out reports/600519.md

# 只看同行选择与 headline metrics
python -m xborder peers 600036

# 列出内置公司
python -m xborder list
```

输入支持：`601088`、`601088.SH`、`601088.SS`、`01088.HK`（自动映射到 A 股主研究对象）、
`D05.SI`、`8306.T`、`KO`。港股/美股/SG/JP 代码按 Yahoo 习惯书写。

**任意 A 股/港股代码**会自动 provision：
- A 股：Eastmoney 公司资料 → `EM2016` 行业 → 同行业板块动态同行。
- 港股：`RPT_HKF10_INFO_ORGPROFILE` → `INDUSTRY_TYPE` → 同行业港股列表 →
  批量行情按市值筛选，过滤 8xxxx 人民币柜台与微盘重复项。
- 港股银行无主指标表时，用利润表/资产负债表/现金流推导 EPS/BVPS/DPS。
- `600900`、`00700`、`00939` 分别是 A 股、港股科技、港股银行的自动识别验收样例。
- 美股支持任意 NYSE/Nasdaq/CBOE/TXSE 普通股代码；新加坡支持显式 `.SI`，日本仍仅支持内置池。
- US/SG 来源、证券拒绝规则、有限候选范围与已知缺项见 [包 README](../README.md)。SEC 联系标识由 `XBORDER_SEC_CONTACT` 注入。
- 次新（上市未满 3 周年）与历史不足（完整可比年度 <7）独立标注；5–6 年缩短窗口、3–4 年低置信度、<3 年不自动估值；未知上市日期不推测。

默认参数：

| 参数 | 默认值 |
| --- | --- |
| 历史窗口 | 最近 7 个财年 |
| 预测期 | 7 年 |
| 买入 hurdle | 7% |
| 卖出 hurdle | 5% |
| 敏感性 hurdle | 9% |

可覆盖：

```bash
python -m xborder report 601088 \
  --history-years 7 --forecast-years 7 \
  --buy-hurdle 0.07 --sell-hurdle 0.05 \
  --out reports/601088.md

# 调整关键假设（会同步平移悲观/乐观情景）
python -m xborder report 601088 --set perpetual_growth=0.02 --set payout=0.70
```

## 输出

每份 Markdown 报告包含：

1. 价格纪律结论：当前价、5%/7%/9% hurdle 价格、当前价 IRR、还需下跌/安全边际。
2. 公司概况、模型选择、A/H 双重上市交叉检验。
3. 3–5 家跨市场同行的 7 年经营与估值比较。
4. 目标公司年度基本面、年末估值、资本配置、TSR 分解。
5. 悲观/基准/乐观三情景（每个情景 3–5 个关键变量）。
6. 7% hurdle 价格、永续增长假设与当前价 IRR 的交叉检验、单变量敏感性。
7. 当前价隐含的增长与永续 DCF 隐含 IRR。
8. 三项主要风险、模型失效条件、数据来源、估算项与缺失信息。
9. 可视化数据表：股价/滚动估值中枢、TSR 拆解、7% 买入价敏感性矩阵。

DSH 插件使用第 9 节同一组数据绘制 5–6 张内联 SVG 图表。
报告中的价格会四舍五入；**不要把合理买入价当成精确目标价**。

## 三个模型

### 煤炭

每年自产煤现金 = min(计划产量, 期初可售储量) × 每吨采矿现金。储量逐期扣减；
七年内逐年加上其他业务现金。七年末的剩余价值包括有限采矿尾期现金的现值和一次性其他资产价值。
FCFE 总额按股本换算；输入为企业现金流时另扣净债务，每股股息计划直接使用每股金额。

神华默认使用重组后合并的半年报、三季报与报价日前已披露的产量，储量滚动到报价日，
首笔现金发生在之后满 12 个月时。按归母利润占比分配集团现金，再用煤炭分部税前利润和
自产/外购煤毛利拆分自产采矿现金，其他业务包括煤炭贸易、发电、运输及抵销。
基准取前三季年化，低/高取半年、前三季和单三季的各变量年化极值。其他资产尾值按利润占比
分摊归母账面权益，出售价格、关闭成本和未来产量属于可调整假设。

### 金融

```text
EPS_t = BVPS_{t-1} × 正常化ROE
BVPS_t = BVPS_{t-1} + EPS_t × (1 − 派息率)
DPS_t = EPS_t × 派息率
TV_7 = DPS_7 × (1+g)/(h-g)   # 金融业用 DPS 永续，g=2.5%
```

ROE 取最近 3 年（比 7 年中位数更贴近当前监管/利率环境），派息率保留公司实际政策。
永续 DCF 固定 g=2.5%，不通过调 Ke/g 拟合当前股价。

### 消费

```text
收入 ≈ 销量 × 单价 × 产品结构
净利润 = 收入 × 正常化净利率
FCFF ≈ 净利润 × 正常化 FCF 转化率
TV_7 = FCFF_7 × (1+g)/(h-g)   # g=2.5%，无退出 PE
```

区分行业增长、份额提升和短期景气；短期景气放在悲观/乐观情景，不把周期高点当永续增长。

## 数据来源

| 数据 | 来源 | 说明 |
| --- | --- | --- |
| A 股 / 港股基本面 | Eastmoney F10（公司年报/交易所披露汇总） | 年度损益、资产负债、现金流、股息历史 |
| 美股 / 日本 20-F | SEC EDGAR companyfacts（XBRL） | 10-K/20-F 年度 frame |
| 新加坡 DBS | StockAnalysis.com + DBS Annual Report 2020 p.188 | 2021–2025 聚合器；2019–2020 年报五年摘要 |
| 价格/股息 | Yahoo Finance chart API | 月度 close/adj close、分红事件 |
| 投资现金换算 | `data/valuation_fx.yaml` | 同币种的买入、股息和退出使用同一个人民币换算率 |
| DBS 补充 | `data/manual/dbs_2019_2020.csv` | 可核查的年报页码 |

所有 HTTP 响应带 URL、参数、检索时间和 SHA-256 缓存在 `data/cache/*.meta.json`。
`--offline` 只读缓存，缓存缺失会直接报错，不会静默编造数据。
需要先联网运行一次生成缓存；`--refresh` 强制重新拉取。

## 目录

```text
xborder_research/
  xborder/
    cache.py          # HTTP 缓存 + provenance
    universe.py       # 公司元数据、同行候选、A/H 映射
    providers/        # Eastmoney / SEC / StockAnalysis / Yahoo / manual
    repository.py     # 合并、校验、价格与汇率、同行选择
    valuation.py      # 三模型、7年投影、hurdle/IRR 求解
    history.py        # CAGR、资本配置、TSR 分解
    report.py         # Markdown 报告
    cli.py            # python -m xborder
  data/manual/        # 可核查的人工补充（仅 DBS 2019–2020）
  data/snapshots/     # 生成的标准化 JSON（可选）
  reports/            # 生成的 Markdown 报告
  tests/
```

## 扩展

在 `xborder/universe.py` 的 `COMPANIES` 中增加公司，并在 `PEER_GROUPS` 中加入候选即可。
需要新市场数据源时，实现 `fetch(company) -> (list[FiscalYear], notes)`，在
`ResearchRepository._primary_fundamentals` 中分派。

## 测试

```bash
python -m pytest -q
```

测试覆盖：代码解析、A/H 双重上市映射、三种投影、hurdle 定价、IRR 反解、
价格纪律方向、同行选择。

## 已知边界

- 标准结构化财报不完整提供煤炭/油气产量、价格、单位成本及可采储量；已整理的 KPI 以来源及期间为准。有足够披露时生成煤炭三情景默认计划，也可提供带来源的完整手工计划。缺少两者时停止估值。
- A 股标准 F10 不单列回购现金支出；回购通过股本变化进入每股指标。
- 港股有息债务明细不完整，未把“总负债”当作有息债务。
- DBS 2019–2020 只有五年摘要，无完整现金流/分部。
- 中国神华历史年度表保留各期披露口径。估值使用注入后的合并现金、储量、产量及报价对应的股本；注入前历史不参与默认三情景校准。
- 银行用最新 BVPS/ROE 与最近 3 年派息率，不用 TTM 收入，因为收入不是银行估值的主驱动。
- 永续增长率、正常化利润率/ROE 是假设而非公司指引；未估计统计误差，应查看输入敏感性。
- 本报告不构成投资建议。
## 科技路径研究政策（2026-11-29，第5轮）

仅 `tech_cycle` 采用10年预测，第3至10期按 `(t-2)/8` 从g2衰减至gN；其他行业期数不变。
集中规则见 `xborder/tech_research.py::SECTOR_POLICY`：PCB 6%、光模块7%、存储5%、国产算力8%、其他电子5%。
这是长期名义增长与产业周期的研究政策，非公司指引。依据已有主营/公司介绍匹配业务关键词，保留命中依据，不按ticker设值。
gN是第10期增长；永续增长独立保持2%。第11期沿用同一现金桥生成终值现金。
可用 `--tech-inputs FILE` 覆盖，如 `{"base":{"gN":{"value":0.04,"source":"用户研究情景","basis":"user_assumption"}}}`；低/高情景分别覆盖。
完整自定义debt_cash需11期含终值现金桥，旧8期输入报错；不自动补零。
反向DCF仅展示：按7%折现，固定g2等其余参数，只反解首期g1，搜索[-99.9%,10000%]；不改变主估值。
现金缺口/融资或非单调路径不强行反解；无解、多解和不可计算保留状态及原因。
报告及JSON并列假设g1、隐含g1和百分点差；它不是十年恒定增长或公司增长预测。
完整政策理由、11只对账和验收限制见 `docs/llm/tech_reverse_acceptance_20261129.md`（源码仓库文档）。

第6轮呈现：科技以隐含首期g1为主，7%价格显示基准g1乘0.8/1/1.2、固定g2等其余参数的同模型区间；不是价格直接±20%或统计置信区间。
科技JSON新增 `tech_implied_growth`、`price_range`，保留原 `hurdle_prices`；无解/缺资料明确置空。差额绝对值小于5个百分点判基本一致。
报告与面板结论共用输出文本，单点价格仅作参考；11只对账见 `docs/llm/tech_range_acceptance_20261129.md`。

第7轮护栏：仅科技，假设g1>100%或已求得隐含g1<0、>500%时为 `growth_unmodelled`，不输出估值与区间；等于边界不触发。
保留g1诊断与原计算缺口，需出货量/ASP、产能与客户结构或行业可比正常期资料。报告和面板采用独立状态，不显示空价格行。
阈值集中于 `tech_output.py::GROWTH_LIMITS`；验收见 `docs/llm/tech_growth_guard_acceptance_20261129.md`。

第8轮覆盖上述旧增长选取/反解/护栏：base g1取三年CAGR，low/high取两次年度同比与CAGR三项候选的最小/最大；候选值与年份保留。
反解首期θ时联动 `g2=(θ+gN)/2`，其后同路径衰减到gN；`implied_theta`与兼容字段`implied_g1`均表示该θ。
`tech_research.py::THETA_BOUNDS=[-0.2,1.5]`为可出价边界（包含端点），不再用假设g1>100%拦截；宽数值搜索仅用于诊断，合理区间外继续growth_unmodelled。
前轮±20%区间仍为固定g2的单参数敏感性，区别于联动反解。对账与资料年份差异见 `docs/llm/tech_linked_growth_acceptance_20261129.md`。
