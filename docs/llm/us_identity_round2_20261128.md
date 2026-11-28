# 第 2 轮：美股身份与行业识别

范围：按用户验收后的决定沿用 StockAnalysis 公开公司页和现有 Cache；SEC 联系值只从 `XBORDER_SEC_CONTACT` 读取。没有同行发现、SG接入、次新分档、估值公式/模型新增、前端结构变更或内置池数据修改。
本轮基于 main / `420eb286c124732754e1a2213a2f38a1a01c242d` 的未提交工作区；第1轮来源文档和包外 `.acl-reports/` 原有未跟踪项保留。

## 行为与入口

- 新增 `python -m xborder identity AAPL [--offline] [--refresh]`，输出JSON，仅获取证券名单、目标submissions和目标公司页，不请求同行、财务或估值。失败退出码2，成功0；失败JSON仍保留已确认的发行人、所选证券和来源。
- 普通 `resolve_target` 对内置池外美股进入新路径，返回空自动同行列表；内置KO、SG、JP及A/H路径沿用原行为。`identity` 命令则对所有输入美股使用动态来源验证。
- 来源为SEC `company_tickers_exchange.json`（包含ticker/CIK/交易所）、SEC submissions、StockAnalysis公司页。BRK.B/BRK-B规范为BRK-B；不同股类保留不同证券key，而同CIK共用 `sec:<CIK>` 发行人ID。证券/CIK/交易所跨来源冲突明确失败。
- 所选证券保存ticker、exchange、quote_currency、stock_type、share_class；发行人保存CIK、名称、tickers、SIC/说明、财年、entityType。报价币种读取页面独立的 `curr.price` / 明确报价提示，不拿报告币种替代；冲突、缺失不默认USD。
- SIC规则优先映射到既有financial/energy/consumer/generic及subsector；公司页Sector/Industry保留为补充，仅在SIC不足时作分类依据。没有ticker→模型表。占位行业文字不算证据。
- 识别行业与专用模型适用性分开：本轮不取经营KPI，新动态公司进入明确标注的generic财务代理入口，仍受现有模型必需字段门槛限制；不宣称已有可用估值。金融公司的现有statement入口并不具备工业公司式收入/利润率假设，本轮不修改这类估值门槛；后续估值接通必须独立验收，不套用工业模型或伪称银行专用模型。
- 失败码：`invalid_format`、`ticker_not_found`、`source_unavailable`、`source_invalid`、`source_conflict`、`industry_unknown`、`unsupported_security`、`security_type_unknown`、`source_data_missing`。名单内未找到不声称证券不存在；403/429/超时保留原始原因。OTC、ADR、优先股、SPAC及未支持交易所拒绝普通股路径。
- 公司页缺少Stock Type时，保留身份与股类但返回 `security_type_unknown`；不把Class B Shares本身当作普通股类型证明。
- UA每次发请求读取环境变量，缺省沿用仓库占位，来源注明“联系标识未配置”；标注只记录配置状态，不输出真实联系值。控制字符/非ASCII拒绝进入HTTP头。原Cache连续429丢失错误原因的问题同时修正。

## 修改文件

| 文件 | 改动 |
|---|---|
| `engine/xborder/providers/us.py`（新增） | 动态身份、来源校验、类型门槛、SIC规则、部分身份失败结果。 |
| `engine/xborder/autoprovider.py` | 内置池外US分支；不发现同行。 |
| `engine/xborder/cache.py` | SEC环境UA、联系状态、保留429原因。 |
| `engine/xborder/cli.py` | 独立identity JSON入口。 |
| `engine/xborder/identity.py` | CIK发行人ID及完整身份载荷。 |
| `engine/xborder/models.py` | 可选身份元数据和历史JSON透传。 |
| `engine/xborder/industry.py` | 有明确来源的generic分类与代理标注，未知行业仍报错。 |
| `engine/xborder/providers/sec.py` | 复用已确认CIK、附身份来源与联系状态；不改变财务计算。 |
| `tests/test_us_identity.py`（新增） | 47项离线fixture检查，使用真实Cache读写协议，禁止测试联网。 |
| `docs/llm/us_identity_round2_20261128.md`（新增） | 本轮行为、证据、失败与验收限制。 |

## 验证记录

- 包内 `.venv/Scripts/python.exe`；先创建 `.tmp`。最终完整执行 `python -X utf8 -m pytest --basetemp=.tmp/pytest-us-round2-final -o addopts= -q --tb=short`：**617 passed，9.29秒**。其中新增47项，原有570项均在同一次执行中通过。
- 规定的 `--basetemp=.tmp/pytest` 首次执行失败：WinError 5，pytest无法读取/清理该既有目录；Get-Acl及目录枚举同样被拒绝。保留该目录，未修改ACL；替代目录也完全位于本包内。
- 根目录 `npm test` 已尝试（末两项边界检查加入前）：check通过，pytest为 **562 passed / 53 errors**，错误为上述临时目录权限；因此根脚本未全绿，不把替代目录的成功冒充原命令成功。原始输出在本地 `.tmp/us-round2-npm-test.log`，未作为发布文件。
- `npm run check`（根test脚本实际执行）通过：三个包private/清单和JS语法检查。单独执行 `node --test tests/workbench.test.mjs`：**44 passed**。未做桌面/UI实机验收。
- `npm run pack:check`通过；dry-run清单包含新provider，使用既有 `engine/xborder/**/*.py` 分发规则；package.json及private状态未变。未实际发布/安装。
- 两次测试构造错误已修复：首次漏传既有make_history的margins参数；过期缓存测试改为写入真实旧时间戳，而非仅mock缓存新鲜度函数。最终全量结果如上。

## 真实来源复核与仍有缺口

- 2026-11-28 02:26:04–02:26:08 UTC，通过新resolver和现有Cache取数：SEC名单、AAPL/BRK submissions及两家公司页均HTTP 200；缓存位于包内 `.tmp/us-identity-live`，没有新增业务资料文件。
- AAPL：CIK 0000320193、Nasdaq、Common Stock、报价/报告USD、SIC3571 Electronic Computers；来源有Company页Consumer Electronics补充。完整身份解析成功，不代表估值成功。
- BRK.B与BRK-B：均归入CIK0001067983、NYSE、Class B Shares、报价USD、SIC6331；公司页当前Stock Type为空，两个输入均返回 `security_type_unknown`，保留相同发行人和证券资料。第二种输入命中全部三份缓存。此缺口没有用硬编码补齐。
- 来源链接：[SEC名单](https://www.sec.gov/files/company_tickers_exchange.json)、[AAPL submissions](https://data.sec.gov/submissions/CIK0000320193.json)、[BRK submissions](https://data.sec.gov/submissions/CIK0001067983.json)、[AAPL公司页](https://stockanalysis.com/stocks/aapl/company/)、[BRK公司页](https://stockanalysis.com/stocks/brk-b/company/)。
- 覆盖仍受SEC名单和公司页资料限制；没有验证所有交易所证券、所有类型/币种或长期访问稳定性。公司页必需身份字段缺失会明确失败，即使SIC已取得也不猜测其证券类型。
- 本轮没有新增同行发现、真实估值、SG任意代码、IPO日期/发行价解析或短历史分档；后续轮次尚未开始。根npm test还需既有临时目录权限恢复后按原命令复验。

状态：第2轮实现及替代临时目录下的完整回归已完成；规定路径的运行环境阻塞单列，待用户验收。未git commit、未发布、未修改包外文件。
