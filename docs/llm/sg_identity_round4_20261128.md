# 第 4 轮：SG 身份与行业

2026-11-28。仅扩展 identity 的 SG 分支；SG peers/report 保留原内置行为。未修改 US 来源逻辑、财务 provider、估值公式、前端或内置池。

## 行为

- SG 解析器要求显式 `.SI`，输入先去首尾空白并大写。通用 identity 的非 `.SI` 输入继续走原 US 路由，不根据裸代码猜测 SG。
- 公司页路由为 `https://stockanalysis.com/quote/sgx/<SYM>/company/`，复用 Cache 与来源收据/HTTP 错误处理。
- 主解析脚本的 details / profile 数据对象，兼容 JSON、SvelteKit 未加引号的键与 void 0，不执行脚本；保留两个原始数据对象与 sector/industry URL。解析失败回退表格并记录 profile_parsing.fallback_reason，表格支持 ISIN Number、SIC Code 的真实标签。
- 提取 Ticker Symbol、Exchange、ISIN、SIC、Sector、Industry、Reporting Currency、Fiscal Year、Stock Type、Share Class、IPO Date/Price；identity 顶层输出 isin、sic、ipo_date、ipo_price。内嵌与表格的身份/币种字段不一致时报 source_conflict。字段未取得时保留 null，注明来源未披露及当前解析范围；解析异常另保留具体原因，不断言“页面没有”。
- 报价证据分别保留 Currency is、Price in、嵌入 curr.price；报告币种独立保留并与 curr.financial 核对。报价证据冲突即 source_conflict，报价留空，不选择第一项或默认 SGD。
- SIC 复用已有规则映射 financial / energy / consumer / generic（6020/6200 → financial）；无可用 SIC 时才回退 Sector / Industry。依据明确标注 StockAnalysis SIC，不冒称 SEC 来源。已识别行业使用现有 generic 财务代理；行业未知显式失败，没有 ticker 模型表。
- 普通股类型缺失沿用已验收口径：null + “来源未披露证券类型，按普通股继续”。明确非普通股、REIT、信托、Units 等拒绝；名称明确以 Trust/REIT/ETF 结尾也不会因 Stock Type 缺失放行。
- Fiscal Year 的月份区间转换为结束月末，例如 April - March → 03-31；来源说明明确这是月份范围推导，未独立核验具体结账日。
- 错误码包括 invalid_format、profile_not_found（404，不代表证券不存在）、source_unavailable（403/429/超时）、source_conflict、unsupported_security、industry_unknown；必需字段不足另报 source_data_missing。

## 四只证券真实复核

返工后执行 `identity <code> --refresh`；2026-11-28 11:38:52–11:38:53 北京时间，四次公司页请求均 HTTP 200，没有 403/404/429，全部走 embedded 主解析，未发生表格回退。

| 证券 | identity 状态 | 来源 Sector / Industry | 报价 / 报告币种 | 财年末 |
|---|---|---|---|---|
| [D05.SI](https://stockanalysis.com/quote/sgx/D05/company/) | ok | Financials / Banks | SGD / SGD | 12-31 |
| [O39.SI](https://stockanalysis.com/quote/sgx/O39/company/) | ok | Financials / Banks - Regional | SGD / SGD | 12-31 |
| [C6L.SI](https://stockanalysis.com/quote/sgx/C6L/company/) | ok | Industrials / Airlines | SGD / SGD | 03-31 |
| [D01.SI](https://stockanalysis.com/quote/sgx/D01/company/) | error: source_conflict | Consumer Staples / Grocery Stores，保留在部分身份中 | null / USD | 12-31 |

**事实纠正**：此前“未披露 ISIN”的结论错误，原因是解析白名单漏掉 ISIN Number / SIC Code 标签，不是来源缺失；“SG 无 SIC”也已纠正。返工实测如下：

| 证券 | isin | sic | ipo_date | ipo_price |
|---|---|---|---|---|
| D05.SI | SG1L01001701 | 6020 | null | null |
| O39.SI | SG1S04926220 | 6200 | null | null |
| C6L.SI | SG1V61937297 | 4512 | null | null |
| D01.SI | BMG2624N1535 | 5411 | null | null |

四页脚本 details.isin / details.sic 均取得上述值；details.stockType / shareClass、profile.ipoDate 为 null，details.ipoPrice 为 void 0，规范化为空并标注来源未披露。D01 仍同时出现 Currency is SGD、Price in USD、嵌入 price=USD / financial=USD；错误 JSON 保留这些身份字段，报价冲突未被静默消解。本轮只铺设 IPO 字段，没有进行次新股分档。
完整 URL、UTC 时间、HTTP 状态及真实 JSON 见 [返工请求收据](../../.tmp/sg-rework-live.json)；单证券输出：[D05](../../.tmp/sg-rework-D05.SI.json)、[O39](../../.tmp/sg-rework-O39.SI.json)、[C6L](../../.tmp/sg-rework-C6L.SI.json)、[D01](../../.tmp/sg-rework-D01.SI.json)。

## 兼容性、测试与缺口

- 动态 Company.stockanalysis 按所选 SYM 生成原有 `/quote/sgx/<SYM>/financials/` 路由；离线测试实际调用 StockAnalysisProvider.fetch，验证 financials、balance-sheet、cash-flow-statement、ratios 四页请求与数值解析，没有写死 D05 地址。
- 此项仅确认调用兼容：现有 provider 仍固定 period_end=12-31、绝对金额按 million 解析，并保留 DBS 手工补充历史的旧说明。非 12 月年末、逐证券金额单位与来源说明仍需下一轮财务接入修正；本轮没有宣称 SG 财务口径验收通过。
- 返工新增 12 项离线参数化用例：JSON/SvelteKit 主解析、转义字符串、真实表格标签兜底与 IPO 日期/价格、null/void 0 缺项、SIC 分类与无效 SIC 回退、D01 冲突、表格币种冲突、行业文本未知但 SIC 有效。SG 测试共 43 项，全仓现收集 690 项。
- 原命令 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`：624 passed、66 errors。66 项仍在原 `.tmp/pytest` 初始化时发生 WinError 5，未换目录；SG 43 项均通过。[返工 pytest 日志](../../.tmp/sg-rework-pytest.log)。
- 根 npm test 的 Python 阶段同样受权限阻塞；check、pack:check、独立 JS 44 项通过，未宣称全绿。[返工 npm test 日志](../../.tmp/sg-rework-npm-test.log)。
- 缺少独立发行人标识，尚不能跨 SG 股类归并；类型缺失时按已定口径放行，不保证识别所有未披露类型的非普通股。D01 报价冲突尚未解决。
- 不做 SG 同行或估值；未 commit、发布或修改包外文件。到此停止等待验收。
