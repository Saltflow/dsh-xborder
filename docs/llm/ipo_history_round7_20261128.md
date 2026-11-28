# 第 7 轮：IPO 与短历史降级

2026-11-28；承接第 6 轮。未新增数据来源、估值模型或公式；未改同行选择、前端结构、包配置；未提交或发布。

## 行为

- 两个独立标记：`is_recent_listing` 判断所选证券上市未满 3 周年；`history_insufficient` 判断实际完整可比年度不足 7 年。IPO 前已披露的完整财年仍计入历史。
- 上市日期仅使用已接入 StockAnalysis 公司页 IPO 字段。未知/无效/未来日期显示“上市日期未知”，不以首份财报、SEC 申报或首笔行情代替。恰满 3 周年不再标次新。
- 实际可比年数按当前窗口内已结束的独立年度计算，要求年度收入和净利润均为有效数字；零收入/亏损不因此剔除。缺少核心字段的行继续展示，但不增加完整年数；不把重复年度或 TTM 当作额外年度。
- `7+`：沿用现有窗口；`5-6`：历史缩短；`3-4`：低置信度，指标仍依有效观测计算，估值必须通过原有模型门槛；`<3`：保留已取得资料与财务，不自动建立模型情景或输出三情景估值。
- 报告头部、第 8.1 节均显示上市日期、可比年数、分档和降级原因；来源节补充计数依据和上市日期来源。
- `data`/报告 JSON 的 target 及其 identity 带有 `ipo_date`、`is_recent_listing`、`history_years_available`、`history_insufficient`、`history_tier`、`listing_age_note`、`history_note`。仅查身份的 `identity` 不取财务，故年数/历史分档为 null，并明确“身份查询未加载年度财务”。
- ETF 原路径不应用个股短历史估值门槛；其他公司 report 在调用模型之前执行门槛。少于 3 年也不自动准备 workbench 三情景，未改 UI 结构。

## 本轮文件

- `engine/xborder/history_status.py`：独立日期、年数、分档与显示文本。
- `engine/xborder/providers/us.py`：只从同次公司页响应补充 IPO 日期及来源；原证券身份/行业解析保持原路径，没有额外网络请求。
- `engine/xborder/identity.py`、`models.py`：序列化上述字段；身份查询不虚构财务年数。
- `engine/xborder/pipeline.py`、`cli.py`：短历史前置门槛及停止自动准备情景；其他模型门槛与公式保留。
- `engine/xborder/report.py`：报告头部与来源节说明。
- `tests/test_history_status.py`：26 个离线用例，覆盖全部年数分档、独立标记、未知/无效日期、三周年边界、缺失/重复年度、数据/身份 JSON、模型禁入和报告文字、缺样本指标、US 内嵌/表格 IPO 解析。
- `tests/test_sg_financials.py`、`tests/test_sg_round6.py`：将用于验证旧银行/现金门槛的单年 fixture 改为三个独立年度，让测试继续命中原本测试的门槛；未削弱断言。
- 本文为验收记录；完整运行结果放包内 `.tmp/`。

## 真实复核

命令使用既有缓存，回执含 URL/HTTP/抓取时间/SHA-256；没有将缓存命中表述为重新下载。复核于 2026-11-28 04:14:45–50 UTC 完成。

| 命令 | 实际结果 | 耗时 |
| --- | --- | --- |
| `identity RDDT` | `ipo_date=2024-03-21`、`is_recent_listing=true`；`history_years_available=null`（身份查询不加载财务） | 0.09 秒 |
| `report RDDT --out .tmp/ipo7-RDDT.md --json .tmp/ipo7-RDDT.json` | 2022–2025，共 4 年；次新=true、历史不足=true、3–4 年档、低置信度 | 1.14 秒 |
| `report AAPL --out .tmp/ipo7-AAPL.md --json .tmp/ipo7-AAPL.json` | 上市日期 1980-12-12；2020–2026，共 7 年；次新=false、历史不足=false、7+ 档 | 4.09 秒 |

IPO 来源：[RDDT 公司页](https://stockanalysis.com/stocks/rddt/company/)、[AAPL 公司页](https://stockanalysis.com/stocks/aapl/company/)。缓存回执 HTTP 均 200，取得时间分别为 2026-11-28 03:02:28、03:02:26 UTC；使用内嵌公司资料的 IPO 日期字段。

RDDT 报告头部/来源节均显示：“上市日期：2024-03-21；次新：所选证券上市未满 3 周年；实际可比年度：4 年；分档 3-4；历史不足：低置信度”。
AAPL 对应显示已满 3 周年、实际 7 年、7+、沿用现有窗口，没有次新/历史不足标记。

RDDT 本次仍未估值，具体原因是既有 low 情景 DCF 终年现金流为 0、永续 g=0.025 的适用条件未通过；不是 `<3` 年门槛，也没有为生成价格修改模型。AAPL 沿用模型成功估值。其候选 ANT 因 SEC 无完整年度财务被排除，现有同行警告原样保留。

身份 JSON：`.tmp/ipo7-RDDT-identity.json`；完整命令输出与耗时：`.tmp/ipo7-live.json`。

## 验证结果

- 新分档用例及 SG 银行/现金门槛相关测试：59 passed，其中本轮新增 26 项。
- 包内 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`：683 passed、66 errors，总计 749 项；66 errors 仍为原 `.tmp/pytest` 的 WinError 5。未换目录，不能宣称全量通过；日志 `.tmp/ipo7-pytest.log`。
- 根目录 `npm test` 执行 check 后同样停于 Python 权限错误；独立 Node 测试 44 passed；`npm run check`、`npm run pack:check`、`git diff --check` 通过。
- 本轮不承诺 IPO 申购或发行定价预测。完成后停下等待验收；整体回归与收尾留下一轮。
