# XBorder 1.3.0：美股、SG 与短历史交付汇总

交付日期：2026-11-28。权威源码为 `packages/xborder`；包名 `dsh-xborder`、`private: true` 和分发白名单保持不变。本轮更新用户文档、版本与回归验证；未提交、发布 npm 或安装到宿主。

## 支持矩阵

| 市场 | 身份与行业 | 同行 | 财务与估值 |
| --- | --- | --- | --- |
| A 股 / 港股 | 保留既有动态识别 | 保留既有路径 | 既有模型及门槛 |
| US | 任意 NYSE/Nasdaq/CBOE/TXSE 普通股代码，含点号/连字符股类别名；受来源名单覆盖约束 | StockAnalysis 行业页；数量/规模不匹配时同 sector 放宽，逐家标注依据 | SEC 年度财务；使用既有模型/明确标注的财务代理 |
| SG | 任意显式 `.SI`；所选证券、币种、财年与行业均经公司页核验 | 内置池 SG 证券＋手工维护的有限补充清单（当前为 U11）；仅 SGX 核验通过者，待可靠 SGX 行业来源落地后替换 | StockAnalysis 年度财务按来源财年与 millions 归一；现金等字段存在才映射 |
| JP | 仍为内置池 | 保留既有范围 | 本次未扩展任意代码接入 |

来源明确标注的 ADR、优先股、OTC、SPAC 等美股证券拒绝；SG 非普通股/信托等拒绝。Stock Type 未披露时留空并显示“按普通股继续”，不伪称类型已核验。

## 来源与运行方式

- SEC `company_tickers_exchange.json`、submissions 用于代码/CIK、SIC、交易所及发行人资料；companyfacts 用于可比完整年度财务。实际联系标识由宿主/CLI 环境变量 `XBORDER_SEC_CONTACT` 注入；缺省使用仓库占位值并显示“联系标识未配置”，不在仓库保存真实邮箱。
- StockAnalysis 公司页用于补充身份、Sector/Industry、IPO Date、ISIN 等。内嵌 details/profile 为主，解析失败保留原因并回退表格；美股身份旧字段解析路径保持原规则。
- 美股同行使用 StockAnalysis 行业/sector 页；SG 同行逐证券核验公司页，不能从美股行业页凑数。Yahoo 沿用现有行情接口。
- 全部由用户研究操作触发并使用现有 Cache；无新增后台任务、全市场扫描、付费源或登录。403/429/超时是来源失败，不等同于证券不存在；页面 404 单独说明该来源没有页面。
- SG 报价币种与报告币种独立核验，冲突明确失败（如已验收的 D01 样本）；Fiscal Year 决定年末，不能默认 12-31。DBS 手工 CSV 只用于 D05。

## 判定规则

次新：所选证券上市未满 3 周年。历史不足：当前窗口内实际完整可比年度不足 7 年。两者独立，IPO 前完整年度可以计入历史；上市日期未知时不从财报、申报或行情猜测。IPO 发行价不是估值必需项。

| 可比年度 | 输出与估值规则 |
| --- | --- |
| ≥7 | 沿用现有窗口 |
| 5–6 | 历史缩短，按实际窗口计算 |
| 3–4 | 低置信度，仅计算有效样本支持的指标，仍须满足模型必需字段 |
| <3 | 保留资料和已有财务，不自动生成三情景估值 |

年数按已结束、具有年度收入与净利润的独立年度计数；亏损不因此剔除。报告头部和来源节展示上市日期、分档及降级原因；`data` JSON 带实际年数，纯 `identity` 查询不加载财务，年数为 null 并明确未判定。

US 同行最多核验 20 个候选、输出最多 5 家；同细分行业少于 3 家，或最大候选市值小于目标的 1/20 时，放宽到同 sector 并标注“跨细分行业”。SG 最多核验 12 家、输出最多 5 家；有限同族表只有 `Banks` / `Banks - Regional`，不采用模糊包含匹配，不归并保险。两市场不足 3 家均明确提示。

## 七轮能力验收结论

| 轮次 | 交付结论 |
| --- | --- |
| 1 | 来源可行性与访问边界完成核验；沿用 StockAnalysis、SEC 环境联系标识方案获确认 |
| 2 | US 任意代码身份、股类别名、SIC 行业与显式失败语义通过；Stock Type 缺失可见放行，BRK.A 点号页面回退通过 |
| 3 | US 同行与 SEC 财务/报告接通；AAPL 规模不匹配触发同 sector，JPM/RDDT 不触发，来源与股类去重可追溯 |
| 4 | SG 身份与嵌入式数据解析通过；ISIN/SIC/IPO 字段可取则取，D01 币种冲突保留 |
| 5 | SG 财年/单位生效，C6L 03-31；DBS 补充限定 D05；缺 KPI 明确停止估值 |
| 6 | C6L 现金字段接通既有模型，验收样本基准 7% 门槛价 12.92 SGD；O39 同行 D05/U11 两家并标同族；财年未回归 |
| 7 | RDDT 2024-03-21 上市、4 年历史，次新＋低置信度同时成立；AAPL 1980-12-12、7 年历史，两项不足标记均为否；用户本机验收 749 pytest passed |

以上价格与结果是相应日期验收样本，不是固定输出或未来价格承诺。详细证据见本目录各轮验收记录。

## 已知限制与未做项

- 美股历史年末行情缺失时，年末 PE/PB 与区间 TSR 为空；内置 KO 同样受此既有问题影响，本次未修复，不填造行情。
- SG 候选范围有限，通常不足 3 家；O39 当前仅两家，保留 `peers_insufficient`，不是全 SGX 同行发现。
- SG 同行候选目前依赖手工清单，不等于 SGX 全市场同行发现。U11 是第 6 轮实现时手工补入的临时候选，并非用户指定；补充清单不是行业来源，后续应由可靠的 SGX 行业来源替换。
- D05/O39 缺 NIM 等银行经营 KPI 时仍停止估值；不会用工业模型绕过。RDDT 验收样本仍因既有 DCF 终值条件不适用而未估值，短历史标记不保证能生成价格。
- StockAnalysis 页面结构变化可能导致解析回退或失败，需人工复核；缺失现金/FCF 等字段不补零。通用财务代理仍包含报告中列出的研究假设。
- 未扩展日本任意代码、未新增估值公式/专用模型、未做 IPO 申购或发行定价预测；不恢复已撤回的整套报告研究方案，不新增后台刷新或交易执行。

## 复现命令

从包目录执行，联系标识由运行环境配置：

```powershell
$env:PYTHONPATH = "engine"
.venv/Scripts/python.exe -X utf8 -m xborder identity RDDT
.venv/Scripts/python.exe -X utf8 -m xborder peers AAPL
.venv/Scripts/python.exe -X utf8 -m xborder report RDDT --out .tmp/RDDT.md --json .tmp/RDDT.json
.venv/Scripts/python.exe -X utf8 -m xborder identity O39.SI
.venv/Scripts/python.exe -X utf8 -m xborder peers O39.SI
.venv/Scripts/python.exe -X utf8 -m xborder data C6L.SI --json-out .tmp/C6L-data.json
.venv/Scripts/python.exe -X utf8 -m xborder report C6L.SI --out .tmp/C6L.md --json .tmp/C6L.json
```

## 1.3.0 整体回归与分发审计

版本已同步至 `package.json`、`pyproject.toml`、Python `__version__` 和当前安装示例；历史验收文档的旧版本号保留。Codex 独立插件清单为其自身版本，本次未构建或发布该分发包。

| 检查 | 本轮实际结果 |
| --- | --- |
| 包内 Python 原命令 `-X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q` | 683 passed、66 errors；66 项仍为沙箱访问原 `.tmp/pytest` 的 WinError 5，未换目录；用户上一轮同机普通上下文已确认 749 passed |
| `node --test tests/workbench.test.mjs` | 45 passed，含新增 US/SG/全部筛选组件回归 |
| 根目录 `npm run check` | 通过，含 Host/Client JS 语法与包配置检查 |
| 根目录 `npm run pack:check` | 通过；另在包目录运行 `npm pack --dry-run --json` 并逐文件审计 |

根目录 `npm test` 已执行，check 通过后被相同 Python 权限错误阻断；没有把它记为通过。当前没有新增 Python 用例或修改公式。

XBorder dry-run 实际归档名 `dsh-xborder-1.3.0.tgz`，**71 个文件**；白名单未改变，未发现意外文件。包含 Host/Client、引擎、既有手工数据/KPI、locale、icon、许可证和包说明；不含 `.tmp/`、tests、日志、缓存、虚拟环境、node_modules、旧归档或 `docs/llm/*.md`（交付记录仅留源码仓库）。本轮只 dry-run，未生成或发布 tarball。

前端无须修改：Host 保留 `market`，`client.js` 已有 US/SG 按钮，同行表和散点按市场筛选；组件测试实际点击 US、SG、全部并验证对应证券可见性。此为组件/数据路径验证，不冒充 DSH 宿主重装或人工 UI 验收。

审计明细及日志位于包内 `.tmp/delivery8-package-audit.json`、`.tmp/delivery8-pack.json`、`.tmp/delivery8-pytest.log`、`.tmp/delivery8-node.log`、`.tmp/delivery8-npm-test.log`。最终验收后再决定任何提交、安装或发布动作。
