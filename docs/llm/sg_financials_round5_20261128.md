# 第 5 轮：SG 财务口径与报告接通

日期：2026-11-28；范围仅 SG。未修改估值公式、美股逻辑、前端、内置池或包配置；未提交、发布或编辑包外文件。

## 行为与改动文件

- `engine/xborder/providers/sg.py`：复用来源 Fiscal Year 月份范围解析，非法或缺失明确失败。
- `engine/xborder/providers/stockanalysis.py`：SG 逐页核对 millions、报告币种与 Fiscal Year；年末按来源结束月计算，含闰年；金额/股数乘 1e6，每股值不放大、百分比转小数。其他市场路径保留。
- `engine/xborder/autoprovider.py`：显式 `.SI` 动态接入；来源 Banks 行业进入既有 bank profile，不按代码映射模型。
- `engine/xborder/repository.py`：DBS CSV 仍只作用于 D05；说明仅在实际合并时加入。SG 仅从现有本地池选 SG 候选，最多核验 12 家公司页；严格核对 Sector/Industry，按名称/ISIN 去重，保留最多 5 家，不抓美股行业页。
- `engine/xborder/pipeline.py`：SG 不向 Eastmoney 请求 A 股银行指标；银行缺关键 KPI 时停止；其他 SG 金融公司没有金融模型时也不套工业 statement 路径。
- `engine/xborder/cli.py`：SG peers 展示财务历史、来源及缺失原因。
- `engine/xborder/report.py`：SG 来源表展示财年、单位、URL、抓取时间；取消通用的 DBS 年报补充说法。
- `tests/test_sg_identity.py`、`tests/test_sg_financials.py`：更新阶段入口预期，新增 16 个离线用例，覆盖月份/闰年、单位、冲突、DBS 隔离、同行上限/去重/行业证据、禁止美股同行、金融模型门槛及 Markdown 来源说明。

## 实测与来源

以下均使用既有 Cache；本轮取得真实页面后复用缓存，没有登录或绕过限制。时间为 UTC。

| 来源 | HTTP / 抓取时间 | 直接证据 |
| --- | --- | --- |
| [O39 财务](https://stockanalysis.com/quote/sgx/O39/financials) | 200 / 03:44:48 | `Financials in millions SGD`；`Fiscal year is January - December` |
| [C6L 财务](https://stockanalysis.com/quote/sgx/C6L/financials) | 200 / 03:44:48 | `Financials in millions SGD`；`Fiscal year is April - March` |
| 两公司财务 URL 下 `balance-sheet/`、`cash-flow-statement/`、`ratios/` | 六页均 200 / 03:45:51–52 | 每页单位、币种与财年一致；完整 URL、时间、SHA-256 见报告 JSON 的 `cache_manifest` |
| Yahoo C6L.SI / O39.SI chart | 均 200 / 03:54:05–06 | 月度行情；当前收盘日期 2026-11-27 |

公司页 O39 的 Industry URL 为 `/stocks/industry/banks-regional`，C6L 为 `/stocks/industry/airlines`；这些是美股候选页，未将其用于 SGX 同行。该结论不等于 SGX 不存在同行。
补查 [D05 公司页](https://stockanalysis.com/quote/sgx/D05/company/)：200 / 03:59:11，Sector=Financials，Industry=Banks，SIC=6020；与 O39 的 Banks - Regional 不完全一致，保守排除并展示原因。O39 实际核验 1/12，C6L 本地 SG 候选为 0，核验 0/12。

## 命令结果与产物

| 命令 | 首次耗时 | 结果 |
| --- | --- | --- |
| `data C6L.SI --json-out .tmp/sg5-C6L-data.json` | 2.69 秒 | exit 0；FY2022–FY2026；`2022-03-31, 2023-03-31, 2024-03-31, 2025-03-31, 2026-03-31`；currency=SGD |
| `peers O39.SI` | 0.75 秒（最终路径首次） | exit 0；0 家，`peers_insufficient`；核验 1/12，明确拒绝以美股候选补齐 |
| `report O39.SI --out .tmp/sg5-O39.md --json .tmp/sg5-O39.json` | 0.58 秒（最终路径首次） | exit 0；FY2021–FY2025，12-31；报价/报告均 SGD；bank 门槛缺 NIM 年度序列，停止估值 |
| `report C6L.SI --out .tmp/sg5-C6L.md --json .tmp/sg5-C6L.json` | 0.52 秒（最终路径首次） | exit 0；FY2022–FY2026，03-31；报价/报告均 SGD；既有 generic 模型缺 available_cash_fin，停止估值 |

两份最终 Markdown 已在来源表和候选核验修正后重新生成；`valuation_basis=unavailable`、`valuations={}`。第 1 节含实际期末，第 2 节含同行不足解释，第 8 节含单位、财年与来源。命令耗时/请求回执：`.tmp/sg5-live.json`、`.tmp/sg5-live-final.json`。

## 验证与仍存缺口

- 包内 `.venv/Scripts/python.exe` 原命令 `-X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`：640 passed，66 errors；全部 66 项为 `.tmp/pytest` 的 `PermissionError: [WinError 5]`，未换目录，不能宣称全绿。日志 `.tmp/sg5-pytest.log`。
- SG 专项 59 passed（含新增 16 项）；总收集数 706。`npm run check` 与 `npm run pack:check` 通过。
- 根目录 `npm test` 执行后停于相同 Python 权限错误；单独 `node --test tests/workbench.test.mjs` 为 44 passed。日志 `.tmp/sg5-npm-test.log`、`.tmp/sg5-node.log`。
- O39 尚无已核验 NIM/拨贷比等经营序列；C6L 现有 provider 没有映射现金字段，不能据此断言来源没有披露现金。本轮不填造 KPI 或覆盖可用资金来生成价格。
- SG 自动同行目前仅核验本地池的 SG 候选，行业标签要求完全一致；缺少更广的可靠 SGX 候选名单，未自动合并 Banks 与 Banks - Regional，未宣称完成广泛 SG 同行发现。后续工作等待验收。
