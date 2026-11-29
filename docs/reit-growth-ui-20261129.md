# REIT 手动采用季报增长趋势

- 顶部结论与第八张 KPI 卡展示当前实际采用的现金增长率，同时列示季报趋势、样本数、置信度与来源。
- “采用季报趋势”只填入增长编辑值并标记待重算；未完成重算前，顶部/KPI 仍展示上次计算结果。
- 3 个环比也可手动采用，旁边明确提示仅作实验假设、不建议作为基准。自动采用的 ≥4 个环比门槛未改。
- 手工改写增长输入会删除季报来源标记；修改其他参数保留标记。导入快照后须先重算，避免采用另一份结果的趋势。
- 来源元信息位于请求和回放 recipe 顶层：`growth_source=quarterly_trend_manual`、`growth_sample_size`，不进入估值参数。
- CLI 重算接口将元信息与本次算出的趋势值/样本数核对，再透传到结果 JSON、Host summary 与 Markdown。来源失配显式拒绝；不改变公式、模型指纹或自动门槛。
- 报告区分默认、用户输入、自动季报趋势、用户手动采用季报趋势；手动样本不足在报告中保留实验提示。

## 508091 缓存资料复核

估值日 2026-11-29；离线读取已缓存资料，并非重新联网采集。

| 结果 | 实际增长率 | 环比数 | 7% 对应价（元/份） |
|---|---:|---:|---:|
| 默认 | 0.00% | 3 | 2.830345460619206 |
| 手动采用趋势 | 9.145888412273129% | 3 | 6.649604398622821 |

两次模型版本均为 `reit-workbench-44f3f1d1f8c327fd`，快照 ID 均为 `39de0f2ed0f1f2e16ea1b9440c4c3bfbc36e8157e1ae9f887b9314744ed334a6`，自动采用资格均为 false。

- 默认静态快照：`.tmp/reit-panel-508091.html`。
- 手动采用后的静态快照：`.tmp/reit-panel-508091-trend.html`。
- 输入/结果/报告：`.tmp/reit-growth-request.json`、`.tmp/reit-growth-manual.json`、`.tmp/reit-growth-manual.md`。
- 默认命令：`python -X utf8 -m xborder report 508091 --offline --out .tmp/reit-growth-current.md --json .tmp/reit-growth-current.json`，运行时 `PYTHONPATH=engine`。
- 重算命令：`python -X utf8 -m xborder recalculate --input .tmp/reit-growth-request.json --out .tmp/reit-growth-manual.md --json .tmp/reit-growth-manual.json`。

## 回归

- Node 91 passed，含按钮点击 → Host → Python → JSON/报告 → 面板的真实本地离线链路。
- 新增 5 项 Python 测试通过，验证来源保留、默认/用户/自动/手动报告、手动采用不改变自动门槛，以及错误来源或样本数被拒绝。
- 原目录全量 pytest：865 passed、68 setup errors（既有 `.tmp/pytest` 的 WinError 5）；合计 933 项。未换目录，不能宣称本环境全绿。
- `check`、`pack:check`、差异格式检查通过。未 commit。静态快照供用户截图验收，不代表已做 DSH 视觉验收。
