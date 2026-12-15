# XBorder 1.7.1 发布说明

2026-12-13 · 待发布 · 私有 DSH 插件

## 导出边界

同一个 `export` 命令和 Python API 根据报告类型选择契约。普通股票、ETF、REIT 继续使用原有出口，固定实现油价配方仍受 v2 限制。TEK v1/v2 消费者必须拒绝 `xborder.reference/1`。本次没有升级 TEK 或变更其 Schema。

[参考包 Schema](../xborder_reference_v1.schema.json) 使用 Draft 2020-12。安装包通过 `xborder.export_reference.reference_schema()` 提供同一份定义，无需访问源码目录。读取参考值前应核验契约、来源、评级、时点和原件一致性。只接受明确的 `quality.reference=true`、B 级与三档完整的参考报告。

| 输入代码 | 包内代码 | 参考口径及主要限制 |
| --- | --- | --- |
| BRK.B 或 BRK-B | BRK-B | 固定 Class B 等价股本。回购可停止，子公司上划可持续性未证。 |
| 508091 | 508091 | 生命周期分派折现。费用与清算成本未核，A08 仅用于分派率核对。 |
| 520550、588510 | 520550.SS、588510.SS | 部分持仓穿透。披露及计价权重分列，未计价部分按零贡献。 |
| 518660 | 518660.SS | 官方净值与金价敏感性，未独立复算持仓及负债。 |
| G3B.SI | G3B.SI | STI 与基金分派资本化，分派可能减少或停止。 |

## 读取与复核

1. 用新目录导出。要求退出码为 0，回执含 `status="ok"`、`published=true` 和 `reference=true`。失败时不要读取其他目录的旧包。
2. 读取 `envelope.json`，确认 `schema="xborder.reference/1"`。按 `artifacts` 对 `bundle.json` 与 `report.md` 的原始字节分别计算 SHA-256。原始 JSON 保留报告写出时的换行，Markdown 统一为 LF。二级标题行号从 1 开始。
3. 对本版本包，调用 `project_reference(raw_bytes, markdown_bytes)` 可重新投影并与快照比较，不请求行情、不重算模型。摘要用于检查文件一致性，不具备来源签名的作用。
4. 根字段 `price` 与 `quote_as_of` 表示观测报价及时间，`as_of` 表示估值证据日期。持仓日可以早于报价日。来源日期区分抓取、核验和披露，部分核验记录无独立摘要，明示为 null。
5. 按 `unit` 读取 `scenarios` 的 low、base、high。每档的 `price` 是参考值，`basis` 是对应口径，`rate` 为小数形式的折现率或要求收益率。黄金情景不使用折现率，值为 null。
6. 展示时保留 `quality.limitations` 和 `reject_if`。参考区间不代表完整内在价值，不构成交易建议。原件中的引擎配置不能解释成买卖信号。

## 本地交付

- 包名保持 `dsh-xborder`，三个版本入口均为 1.7.1。打包清单沿用原白名单，新增运行模块 `engine/xborder/export_reference.py`。Schema 文件和测试随源码维护。
- 先在目标父目录暂存并回读验证，再以不覆盖的方式改名。目录已存在、写入失败或校验冲突时拒绝发布。请保留失败回执中的原因。
- 详见 [命令示例](../../README.md) 及 [分发检查](../../PUBLISHING.md)。本次准备不包含 Git 提交、安装或对外发布。
