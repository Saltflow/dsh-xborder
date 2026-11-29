# REIT 面板可读性收尾与价格一致性

## 展示修改

- 概览只列项目名和 `term_rule.asset_dates / known_rights.rights_end` 已披露日期，不从长文本猜测日期，也不把日期强行对应到项目。
- 本次 508091：广州云尚项目 / 长沙雨花亭项目；2044-03-03 / 2051-03-30 / 2061-03-30。
- 原始来源文本完整保留在默认折叠的“基金合同条款（原文）”中，并提示它是来源收录文本，不代表原始合同已核实。
- KPI 提示仅保留期间、观察/估计和短口径。完整 basis、status、reason 和门槛说明放入默认折叠的“指标口径与完整说明”。
- 未改计算、门槛、来源、Host 映射或其他已验收行为；未 commit。

## 同一结果核对

实际执行（本地 Python，`PYTHONPATH=engine`）：

```powershell
.venv/Scripts/python.exe -X utf8 -m xborder report 508091 --offline --out .tmp/reit-readable-508091.md --json .tmp/reit-readable-508091.json
$env:XBORDER_REIT_PREVIEW_BUNDLE='.tmp/reit-readable-508091.json'
$env:XBORDER_REIT_PREVIEW_REPORT='.tmp/reit-readable-508091.md'
node --test tests/workbench.test.mjs
```

本次为离线缓存验证，估值日为 2026-11-29，资料仍使用缓存并保留其来源/陈旧标记，不代表重新抓取。

| 输出 | 7% 基准生命周期对应价（元/份） | 依据 |
|---|---:|---|
| CLI JSON | 2.830345460619206 | `lifecycle.hurdle_prices["0.07"].price` |
| Host / 面板 | 2.830345460619206 | 同一 JSON 经 `host.summarize` 映射为 `buyPrice` |
| CLI Markdown | 2.8303 | “基准生命周期”行的 7% 列 |
| HTML 快照 | 2.8303 | `.tmp/reit-panel-508091.html`，由上述同一 JSON 与 Markdown 直接渲染 |

- 上轮快照 2.829820858972324（显示 2.8298）的估值日为 2026-11-28。保持当前输入和假设不变，只把估值日恢复为该日，当前引擎重建结果精确回到 2.829820858972324，证明此差异来自一天的折现时点变化。
- 历史文档 2.782305923580074（显示 2.7823）对应 `.tmp/reit-round4/508091.json` 的旧调整结果，年度每份现金基数为 0.260559503325；当前基数为 0.265118721825。旧版本扣除了 2025Q4 的 1,823,687.4 元，当前已验收的分类修复保留未证实为期初现金的项目，因此这些历史报告不代表当前结果。

## 验证结果

- 新增 Python 测试验证 CLI Markdown/JSON 共用结果，覆盖默认 7% 与自定义 8% 买入门槛，单独执行通过。
- Node：63 passed。新增中英双语概览/折叠全文、KPI 短提示/完整说明保留测试；生成真实快照时额外逐值断言 CLI Markdown 的买入价等于面板值。
- 全量 `npm test` 内部执行原始 `--basetemp=.tmp/pytest`：860 passed、68 setup errors；仍为既有目录的 WinError 5。总计 928 项，未换目录，不能声称本环境全量通过。日志 `.tmp/reit-readable-npm-test.log`。
- `npm run check`、`npm run pack:check`、`git diff --check` 通过。快照不进入打包清单。
- 这是静态 DOM 与真实缓存数据一致性验证，不替代 DSH 中的实际视觉验收。
