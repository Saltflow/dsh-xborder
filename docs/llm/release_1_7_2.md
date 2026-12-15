# XBorder 1.7.2 发布说明

2026-12-13 · 待发布 · 私有 DSH 插件

## 导出范围

CLI `python -m xborder export` 和 Python API `xborder.export.export` 共用路由。原 v1、v2 和 reference/1 的 Schema 与 TEK 消费边界冻结。旧包仍按包内版本读取，新导出拒绝跨契约原件。TEK v1/v2 消费者应拒绝 v3 和 reference/1。

| 输入 | 契约 | 原币口径 |
| --- | --- | --- |
| 512810、510300、510500、515180 | xborder.export/1 | 原境内指数 ETF |
| 159655、VOO | xborder.export/3，正常 B | SPX 指数情景，分别为 CNY/份、USD/份 |
| 520650 | xborder.export/3，正常 B | 持仓穿透，CNY/份 |
| C38U.SI | xborder.export/3，正常 B | 分派与除分派 NAV，SGD/信托单位 |
| 520550、588510 | xborder.export/3，参考 B | 部分持仓，CNY/份 |
| G3B.SI | xborder.export/3，参考 B | STI 派息资本化，SGD/份 |
| 508091 | xborder.export/3，参考 B | 默认生命周期分派，CNY/份 |
| 518660 | xborder.reference/1 | 不估值，仅净值参考，CNY/份 |
| BRK.B | xborder.reference/1 | 股东回报参考，USD/股 |

**Q11 路由修正**　159655 的真实指数是 SPX，数据源使用 SPX.GI。旧 v1 投影要求六位数字指数代码，159655 因此改走 v3。保留原指数身份、人民币每份折算及评级，不伪造数字代码，不回退 v1。原合规的 508091 境内双路径 `reit-valuation-3` 原件仍可投影 v1。默认导出不调用该路径兜底。股票原 v1 及固定实现油价配方 v2 保持不变。

## 518660 与覆盖统计

资料覆盖 26/26，含黄金在内共 6 项参考 B。518660 排除在估值分子和分母之外，估值覆盖 25/25，其中 20 项非参考估值、5 项参考估值，估值失败 0 项。详见[覆盖清单](../monitored-coverage-20261213.md)与 [JSON 的 coverage_summary](../monitored-coverage-20261213.json)。

黄金报告和中英文面板显示“不估值，仅净值参考”。原件 `bundle.json` 的根字段和 `quality.valuation_status` 均为 `not_valued`，保留 `quality.reference=true`。冻结的 reference/1 快照通过 `quality.limitations` 披露用途。三项数值分别表示金价下跌 5%、官方 NAV 和金价上涨 5% 对应的净值，折现率均为 null。折溢价用同日基金收盘价除以相应净值减一。无买卖门槛或交易区。缺净值、金价、来源或标记冲突时停止展示相关数值并拒绝出包。

## 读取基金 v3 快照

1. 核验退出码 0、`published=true`、`status="ok"` 及 `schema="xborder.export/3"`。这是本机目录写入回执。标的代码采用规范形式，如 `159655.SZ`、`520650.SS` 和 `508091`。
2. 使用 [Draft 2020-12 Schema](../xborder_export_v3.schema.json) 和日期格式检查器。安装包内可调用 `xborder.export_contract.export_validator("xborder.export/3")`，无需访问源码目录。快照对象封闭，仅接受八只指定基金的有效 B 级结果。
3. 核对 `artifacts.raw` 对应的原始 `bundle.json` 和 `artifacts.markdown` 对应的 LF 版 `report.md` 的 SHA-256。章节索引为二级标题到从 1 开始的行号。发布前从两份原件重新投影并比对整份快照。目标已存在时拒绝覆盖，写入或校验失败时清理本次暂存文件。
4. 按 `currency` 和 `unit` 读数。根字段 `price`、`quote_as_of` 表示观测报价及时间，`as_of` 表示估值依据日期，持仓日可早于报价日。保留 `quality.sources` 的抓取或核验日期，缺少独立摘要的核验记录显式保留 null。
5. 展示 `quality.grade`、`reference`、`quality.reference_basis`、`quality.limitations`、`quality.reject_if`。根和质量对象中的参考标记必须一致。参考门槛不是交易建议。快照不提供交易区、交易距离或目标价，原报告及原始 JSON 保留各模型自身字段。

## 情景与门槛

`scenarios.low/base/high` 和 `hurdles.sensitivity/buy/sell` 都给出原币每份 `price` 和小数形式的 `rate`。按 `hurdle_basis` 区分三种计算口径。

- `discount_only` 的三档仅改变折现率，默认 9%、7%、5% 对应敏感性、买入、卖出门槛。持仓类的 `coverage` 表示披露权重，`verified_weight` 为实际计价权重，`unpriced_weight` 按零贡献处理。G3B.SI 保留分派上限与跟踪损耗。508091 的期末残值及留存回收取零，五年出售不参与。A08 备用报价仅核对分派率。
- `scenario_grid` 的三档是三个经营情景在买入门槛率下的价值。每个情景的三种原有门槛见 `inputs.grid`，顶层门槛取中档一行。指数基金没有持仓穿透权重。
- `fixed_base` 的 C38U.SI 三情景同时改变利率压力、净退出比例和折现率。顶层门槛固定中档的 +50 bp 和 90% 净退出比例，按三笔年末分派及第三年退出款分别折现。每档实际分派、分派率和退出假设见 `inputs.distributions`。

## 复验边界

离线核验已有包可直接对两份原件调用 `xborder.export_fund.project_fund(raw_bytes, markdown_bytes)` 并逐字段比较结果。重新执行 `export --offline` 还受原取数与时效门槛约束。159655 缺基金资料或 VOO 无法核实最新 Vanguard 资料时拒绝生成新包。详见 [使用示例](../../README.md) 和 [分发检查](../../PUBLISHING.md)。
