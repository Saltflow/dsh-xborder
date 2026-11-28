# 第 3 轮返工：按规模放宽至同 sector

日期：2026-11-28。仅改 US 同行来源解析、筛选和相关测试；未改估值公式、财务取数、SG、IPO 分档或前端结构。

## 规则与证据

- 触发条件写入代码、identity.peer_discovery 和输出：核验过滤后的同行少于 3 家，或最大市值严格小于目标市值 / 20；等于 1/20 不触发。
- 比较使用来源页一致口径的市值快照，不混用报告中的 CNY 显示金额。未知市值不用于断言“小于阈值”。
- 原行业页、原行业候选、最大市值、阈值与触发原因均保留。输出明确写“同细分行业无规模可比，改取同 sector”；未触发也明确说明。
- 仅使用公司页 Sector 单元格的真实链接；没有 ticker 表或猜测 slug。缺少链接返回 sector_link_missing。
- sector 候选同交易所优先，其次按市值比值距离排序；按 CIK 排除同一发行人股类，保持明确 ADR/优先股/OTC/SPAC 拒绝规则。
- 对 sector 候选再获取公司页给出的 Industry 链接，只有所属行业页确实收录其 ticker 才可进入；无法核验即排除。
- 两阶段共用最多 20 个候选核验预算，最终最多 5 家。候选核验数不等于 HTTP 请求数；一个候选可能需要发行人、公司页、行业页等多份证据。
- 每家同行标注“同细分行业”或“跨细分行业 + sector=…”；peers 和报告第 2 节均通过选择说明显示，保留公司页、行业页和 SIC。
- industry_page_not_found / sector_page_not_found 分别表示 404；industry_rate_limited / sector_rate_limited 分别表示 429；403/超时分别保留 *_source_unavailable。放宽失败不重新用小盘候选凑数。
- 证券类型缺失沿用已验收的显式标注放行规则，不承诺识别所有未披露类型的 ADR。行业页未返回的证券不会通过全市场扫描补齐。

## 真实页面与命令复核

11:16:22–11:16:24 北京时间，从 AAPL/JPM/RDDT 公司页取得的链接全部返回 HTTP 200：
[Technology](https://stockanalysis.com/stocks/sector/technology/)、[Financials](https://stockanalysis.com/stocks/sector/financials/)、[Communication Services](https://stockanalysis.com/stocks/sector/communication-services/)。
来源链接、时间、状态、表头与前五行见 [页面探测收据](../../.tmp/us-sector-probe.json)。Technology 实际包含 AAPL、MSFT、NVDA、TSM、AVGO。

| 调用 | 完成时间（北京时间） | 耗时 | 放宽 | 最大同业市值 / 目标阈值（来源页 bn） | 最终加载 |
|---|---|---:|---|---|---|
| peers AAPL | 11:20:54 | 9.233 秒 | 是，规模条件 | 2.10 / 260.50 | MSFT、NVDA、AVGO、MU，4 家 |
| peers JPM | 11:21:03 | 8.222 秒 | 否 | 338.59 / 42.883 | BAC、HSBC、WFC、MUFG，4 家 |
| peers RDDT | 11:21:08 | 5.775 秒 | 否 | 127.50 / 0.906 | TME、PINS、SNAP、SPOT、STUB，5 家 |
| report AAPL | 11:21:11 | 2.795 秒 | 是 | 同上 | 同 AAPL peers |

- 三次 peers 分别核验 10、5、6 个候选，新增网络请求 34、22、25 次；探测已暖部分缓存，不是完全冷缓存基准。全部退出 0，没有 403/404/429；report 复用缓存，新增网络请求 0 次。
- AAPL sector 选出的 ANT 因 financial_insufficient 被剔除；JPM 的 RY 同样因财务不足剔除，原因在输出中保留。没有为达到 5 家另外补造数据或替换公司。
- [逐 URL 请求及筛选收据](../../.tmp/us-sector-live.json)、[AAPL peers](../../.tmp/us-sector-peers-AAPL.txt)、[JPM peers](../../.tmp/us-sector-peers-JPM.txt)、[RDDT peers](../../.tmp/us-sector-peers-RDDT.txt)。
- [AAPL Markdown](../../.tmp/us-sector-AAPL.md) 与 [JSON](../../.tmp/us-sector-AAPL.json) 已生成；实查第 2 节包含触发说明、四家跨细分行业标签和各自公司页链接。

## 测试

- 新增 8 个离线参数化用例：规模触发、sector 404/429、行业页无法核验导致 sector 仍不足 3 家、JPM 型足够同业、精确 1/20 边界、共享核验预算、不猜 Sector 链接；原不足 3 家用例也明确断言触发。
- 原命令 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`：581 passed、66 errors，现收集 647 项。新增 8 项均通过；66 项仍在原 `.tmp/pytest` 初始化时发生 WinError 5，未改目录。[日志](../../.tmp/us-sector-pytest.log)。
- 根 npm test 同样被该权限问题阻塞；check、pack:check、独立 JS 44 项通过；未宣称完整测试全绿。[npm 日志](../../.tmp/us-sector-npm-test.log)。
- 没有 commit、发布、包外文件修改。真实资料、缓存与报告位于忽略的 `.tmp` 中，不进入分发包。到此停止等待验收。
