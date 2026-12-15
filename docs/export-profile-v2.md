# 固定实现油价导出

2026-12-13 · XBorder 1.6.0 · P4a。适用于包内 Python 引擎。以 [README](../README.md) 的 `oil50.json` 为例，`00883` 和 `0883.HK` 指同一上市证券，A 股同一发行人不能替代该港股。

## 调用与兼容

在已解包的 `engine/` 下运行 `python -m xborder export-capabilities`，可读出能力版本、生产者与模型版本、参数、来源约束、两份内联 Schema 和规范化摘要。该命令不解析证券、不取数、不计算估值。调用方还须在执行时核对实际证券、产品、行业与模型。原有 `export` 参数仍有效，不能传入 `--set`、`--driver` 等交互试算参数。

```python
import json
from pathlib import Path
from xborder.export import ExportRequest, export
from xborder.export_contract import capabilities

caps = capabilities()
profile = json.loads(Path("oil50.json").read_text(encoding="utf-8"))
result = export(ExportRequest("00883", "fixed/envelope.json", "fixed/report.md", profile=profile))
print(result.exit_code, result.receipt)
```

Python API 接收已解析且键唯一的字典。从文件执行请用 CLI 的 `--profile`，它在 JSON 解析时拒绝重复键。输出文件名和全新目录要求见 [v1 契约](export-interface-v1-implementation.md)。未传配方仍按 v1 导出股票、ETF 或 REIT，回执结构不变。

| 结构 | 规范化 SHA-256 |
| --- | --- |
| [xborder.profile/1](xborder_profile_v1.schema.json) | `9e0134c6a5028121c30f589ab351a076efea81541a4e06f877e8b9c2de8b47c9` |
| [xborder.export/2](xborder_export_v2.schema.json) | `7114e3aeffdffc1c2cee7199dfd761d63767c4b25e76e887f29cef6fecc6af8f` |
| README 中的 50 配方 | `bd7b66dc8bbde8468949cd802625c85540522c88152998224c6d28c0cdb82d2c` |

规范化沿用 `xborder.workbench.digest`。有限浮点整值转整数（含负零），其余有限浮点按 Python JSON 最短往返表示。对象键按 Unicode 码点排序，数组保持顺序，使用 `json.dumps(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)`，UTF-8 无 BOM、无末尾换行，再取 SHA-256 小写十六进制。保留请求中的证券拼写。原件与 Markdown 摘要仍按 v1 的文件字节规则计算。

## 证据链

- 只接受 `stock` 的 `oil_gas` 专用储量路径。唯一覆盖字段为 `realized_oil_price_usd_bbl`，值必须是可表示的非负有限数。绝对价格、USD/bbl、用户明确输入、显式预测期和全部三个情景均必需。历史资料不变。
- `profile_audit.requested` 保留完整请求。回执 `profile_hash`、快照和原件 `profile_audit.profile_hash`、报告中的摘要应一致。股票模型指纹同时核对 `stock.model_version` 与原件 `workbench.recipe.model_version`。
- 以实际报价日次日为首期起点，每期截至年末。`effective_overrides` 每情景每期一条，`anchor_ref` 和 `raw_ref` 为相对于 `bundle.json` 的 JSON Pointer。原值来自同一组历史观测的默认情景。用目标价除以最新有效实现油价得到系数，透过现有 `price_factor` 进入储量模型。逐期对照 `parameter_path`、`operating_path`、现金流、估值及工作台轨迹。核对价格时只容许浮点运算误差（相对误差不超过 1e-14）。
- 现金流用 `industry.tier2.oil_disclosures.oil_price` 比较收入与特别收益金，其来源见同对象 `sources.quarterly`。天然气、成本、产量、税率和补库沿用各自情景。残余期沿用末年上游单位现金和产能，停止补库，计至耗尽。原件定位为 `driver_model.projections.<情景>.bridge.oil_reserves`。工作台 `recalculate` 仅重算冻结资料，不提供正式导出审计或回执。
- 只在退出码 0、`published=true` 且文件校验通过后使用新包。已核实生效而模型拒估时保留 `unvalued`、空情景价格及失败原因。无有效锚、路径不明、覆盖不完整或证据冲突时不发布。参数错误退出 2，见 `invalid_profile`、`unit_mismatch`、`profile_unsupported`、`driver_unsupported`。生效核查失败退出 1，见 `override_not_applied`。不退回默认估价或财务代理。

## 本地验收

工作区基线为 `main@3236a192`。旧离线缓存股本证据不足，初次默认导出拒估。在包内隔离缓存按正常路径取得资料后，用解包的 1.6.0 离线执行默认、50、再次默认。模型指纹 `f4b0c06a44113ed7`。实际港股 `0883.HK`，报价日 2026-12-11，18 条来源内容摘要相同，读取年龄随运行变化。两次默认估值和 1.5.1 同源默认结果一致。

| 情景 | 默认实现油价 USD/bbl | 7% 默认 HKD/股 | 7% 固定 50 HKD/股 |
| --- | ---: | ---: | ---: |
| low | 63.966 | 20.5597 | 13.7937 |
| base | 67.890 | 30.7071 | 18.7588 |
| high | 77.718 | 37.2875 | 19.8187 |

2026-12-12 至 2032-12-31 共三情景各七期。转换锚 66.47 USD/bbl（2025），系数 0.7522190461862495，现金桥比较价 86.32 USD/bbl（2026 年前三季度）。三情景的剩余储量现值均有变化。测试对照的是本次引擎输入与输出，未验证行情交易适用性。

原件留在未跟踪的 `.tmp/p4a/{v1,v2-50,v1-again}/`，旁有对应回执。包内 `tests/test_export_profile.py::test_00883_roundtrip` 默认使用受控财务输入及本地 KPI。设置 `XBORDER_ACCEPT_00883=1` 并将 `XBORDER_CACHE_DIR` 指向同源真实缓存的绝对路径可执行离线验收。缓存过期或来源不足时须重新取证。此处未验证 TEK 消费、DSH 实机或部署。

| 本次留存文件 | 文件字节 SHA-256 |
| --- | --- |
| dsh-xborder-1.6.0.tgz | `7731ec56b34f0bcbcd2bf0df724bff85ebb8bd5b67f99c33c34bdfbcac9fedab` |
| v1/envelope.json | `6b54b0f22a47b29ee169d01e60b9ad3c94626d236022ad38d6be4436ba9e4a79` |
| v2-50/envelope.json | `3940de701fe198122bd962eea367ad76ee2aeb27f4107011fd7e70bd09ec2f16` |
| v1-again/envelope.json | `80632d2143249ff33dc5cfa55196a86a9ccdbeaff005fd19b105f1e5a01d2919` |

另用源码 CLI 不加 `--offline` 运行默认与固定值，均命中 18 条未过期缓存，与解包运行的估值和审计相同。用原件的收入敞口、累进特别收益金、增量税率、现金转换率与储量补库支出复核 42 期现金流，按每期时间和残余储量年限逐笔折现，计入净现金和汇率，5%、7%、9% 共 18 个结果在相对误差 1e-12 内一致。基准情景 7% 剩余储量现值由 14.376572 降至 8.750567 港元/股。
