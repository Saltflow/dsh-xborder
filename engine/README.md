# XBorder Python engine 1.3.0

Current report entry: `python -m xborder report TICKER --research-input context.json --out report.md --json result.json`.

The report requires source-bound ResearchContext and executes `simulation.py`. Ticker-selected generic models and the old report CLI are not a fallback. Read the root README and `docs/llm/implementation_20261111.md` for current contracts, limitations and acceptance status.

## Archived 1.2 behavior (reference only)

The following records the baseline implementation and is not the 1.3 report contract.

# Cross-Market Investment Research — MVP

一个**独立运行**的跨市场投研插件：输入一家上市公司，自动选择 3–5 家跨市场同行，
拉取最近 7 个财年的经营/估值数据，按能源、金融、消费三类模型做 7 年预测，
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
- 美股/新加坡/日本暂只支持内置池。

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
python -m xborder report 601088 --set terminal_pe=10 --set payout=0.70
```

## 输出

每份 Markdown 报告包含：

1. 价格纪律结论：当前价、5%/7%/9% hurdle 价格、当前价 IRR、还需下跌/安全边际。
2. 公司概况、模型选择、A/H 双重上市交叉检验。
3. 3–5 家跨市场同行的 7 年经营与估值比较。
4. 目标公司年度基本面、年末估值、资本配置、TSR 分解。
5. 悲观/基准/乐观三情景（每个情景 3–5 个关键变量）。
6. 7% hurdle 价格、终值倍数的经济交叉检验、单变量敏感性。
7. 当前价隐含的增长/终值倍数。
8. 三项主要风险、模型失效条件、数据来源、估算项与缺失信息。
9. 可视化数据表：股价/滚动估值中枢、TSR 拆解、7% 买入价敏感性矩阵。

DSH 插件使用第 9 节同一组数据绘制 5–6 张内联 SVG 图表。
报告中的价格会四舍五入；**不要把合理买入价当成精确目标价**。

## 三个模型

### 能源

```text
收入 ≈ 产量 × 实现价格
净利润 = 收入 × 正常化净利率
DPS = EPS × 派息率
终值 = EPS_7 × 退出PE
```

用 7 年 `(CFO − Capex) / 净利润` 中位数检验分红可持续性。没有分部产量/价格时，
不做煤炭/电力/铁路/煤化工的伪 SOTP，而是用收入与净利率作为合并代理，并在缺失信息中说明。

### 金融

```text
EPS_t = BVPS_{t-1} × 正常化ROE
BVPS_t = BVPS_{t-1} + EPS_t × (1 − 派息率)
DPS_t = EPS_t × 派息率
终值 = BVPS_7 × 退出PB
```

ROE 取最近 3 年（比 7 年中位数更贴近当前监管/利率环境），派息率保留公司实际政策。
DDM/GGM 只作为终值倍数的交叉检验，不通过调 Ke/g 拟合当前股价。

### 消费

```text
收入 ≈ 销量 × 单价 × 产品结构
净利润 = 收入 × 正常化净利率
DPS = EPS × 派息率
终值 = EPS_7 × 退出PE
```

区分行业增长、份额提升和短期景气；短期景气放在悲观/乐观情景，不把周期高点当永续增长。

## 数据来源

| 数据 | 来源 | 说明 |
| --- | --- | --- |
| A 股 / 港股基本面 | Eastmoney F10（公司年报/交易所披露汇总） | 年度损益、资产负债、现金流、股息历史 |
| 美股 / 日本 20-F | SEC EDGAR companyfacts（XBRL） | 10-K/20-F 年度 frame |
| 新加坡 DBS | StockAnalysis.com + DBS Annual Report 2020 p.188 | 2021–2025 聚合器；2019–2020 年报五年摘要 |
| 价格/股息/汇率 | Yahoo Finance chart API | 月度 close/adj close、分红事件、USD 交叉汇率 |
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

- 结构化数据不含煤炭/油气的产量、实现价格、单位成本、储量；能源模型用收入/净利率代理。
- A 股标准 F10 不单列回购现金支出；回购通过股本变化进入每股指标。
- 港股有息债务明细不完整，未把“总负债”当作有息债务。
- DBS 2019–2020 只有五年摘要，无完整现金流/分部。
- 中国神华 2025–2026 年资产注入未做完整 pro forma 重述；报告用当前股本计算前瞻 EPS，
  并优先用最新季度滚动 12 个月（TTM）收入作为能源/消费模型的起点，历史表仍为年报口径。
- 银行用最新 BVPS/ROE 与最近 3 年派息率，不用 TTM 收入，因为收入不是银行估值的主驱动。
- 终值倍数、正常化利润率/ROE 是假设而非公司指引；误差边界约 ±15%–20%。
- 本报告不构成投资建议。
