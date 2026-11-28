# 第 3 轮：美股同行、年度财务与报告接通

日期：2026-11-28。仅实现 US；没有改 SG、IPO 分档、估值公式、内置池、前端结构或包发布配置。
第 2 轮的用户验收记录：原 pytest 629 passed；根 npm test（check + 629 + 44）通过。

## 行为与边界

- 从公司资料表 Industry 单元格的链接获取行业页，不从导航栏或行业名猜 URL。
- 使用行业页 Symbol / Market Cap 与 SEC 证券名单交叉核验。同交易所优先，其次市值比值的对数距离；目标市值缺失时明确说明只按交易所和代码排序。
- 最多核验 20 个候选、保留 5 个发行人；按 CIK 去重，排除目标其他股类、明确 ADR/优先股/SPAC/OTC、公司页行业不一致的候选。不扫描全市场、不翻页补齐、不落回内置池凑数。
- 每家同行保留行业页、公司页、SEC SIC、公司页 Industry 与市值快照依据；identity JSON、peers 输出、报告选择说明可追踪。
- 沿用第 2 轮规则：Stock Type 缺失仍继续，保持 null 并显式标注。此规则不能保证排除所有未披露类型的 ADR；未将“类型未知”冒充“已验证普通股”。
- 行业页 404 为 industry_page_not_found；403/429/超时为 industry_source_unavailable，保留具体错误；无有效表格为 industry_page_invalid；同行少于 3 家为 peers_insufficient。
- US 财务仍使用 SecProvider。过滤 10-K/20-F FY 中的季度/半年度区间，仅保留 300–380 天年度区间与财年末附近 7 天内的时点数据；货币单位必须与报告币种一致。
- 财务标签更名时按年度合并优先概念，保留缺失字段。非 US 保留原有取数行为。
- 历史窗口以最近实际财年向前取请求年数，缺年不补齐；financial_history 与 financial_insufficient 显示实际年份和缺年。不据此认定 IPO 日期或执行 IPO 分档。
- 单家同行财务失败会被剔除并说明，不妨碍目标或其他同行展示。US peers 的缺失指标显示“—”，不显示伪造的零。

## 真实复核

通过 CLI main 执行实际 peers / report 命令；网络为只读请求，使用现有 Cache。
表中为首次完整命令耗时；此前身份与行业页格式探测已暖缓存，因此不是全冷缓存基准。
逐 URL 的 UTC 时间、HTTP 状态、最终同行身份与年份见 [请求收据](../../.tmp/us-round3-live.json)。

| 命令 | 完成时间（北京时间） | 秒 | 新网络请求 | 最终加载同行 |
|---|---|---:|---:|---|
| peers AAPL | 11:06:46 | 14.599 | 22 | SONO、TBCH、FXHO、GPRO、VUZI（5） |
| peers JPM | 11:06:58 | 12.670 | 21 | BAC、HSBC、WFC、MUFG（4） |
| peers RDDT | 11:07:09 | 10.629 | 24 | TME、PINS、SNAP、SPOT、STUB（5） |
| report AAPL | 11:07:11 | 1.798 | 0，复用刚取得的缓存 | 同 AAPL peers |

- 上述命令全部退出 0；请求记录中没有 403、404 或 429。不能据此保证以后不会限频。
- AAPL：[公司页](https://stockanalysis.com/stocks/aapl/company/)、[行业页](https://stockanalysis.com/stocks/industry/consumer-electronics/)、[SEC 财务](https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json)。实际财年 2020–2026。
- JPM：[公司页](https://stockanalysis.com/stocks/jpm/company/)、[行业页](https://stockanalysis.com/stocks/industry/banks-diversified/)、[SEC 财务](https://data.sec.gov/api/xbrl/companyfacts/CIK0000019617.json)。实际财年 2019–2025；候选 RY 的 SEC 数据未形成可用完整年度，输出 financial_insufficient 后剔除。
- RDDT：[公司页](https://stockanalysis.com/stocks/rddt/company/)、[行业页](https://stockanalysis.com/stocks/industry/internet-content-and-information/)。实际财年 2022、2023、2024、2025，七年窗口缺 2019、2020、2021；保留上市前结构化比较数据，不把财务起始年当上市年。
- AAPL [Markdown](../../.tmp/us-round3-AAPL.md) 与 [JSON](../../.tmp/us-round3-AAPL.json) 均生成。沿用 generic 对应的 statement 财务代理，标签“财务驱动代理（无行业 KPI）”，status=ok；low/base/high 三情景均产生估值，没有新增专用模型或补造 KPI。
- 行情历史存在缺年，报告保留原有行情缺口提示；同业的财年末与规模也不完全一致，行业页归类不等于经营结构相同。
- 原始/最终 CLI 输出：[AAPL](../../.tmp/us-round3-peers-AAPL.txt)、[JPM](../../.tmp/us-round3-peers-JPM.txt)、[RDDT](../../.tmp/us-round3-peers-RDDT.txt)、[report](../../.tmp/us-round3-report-AAPL.txt)。这些本地验收文件与缓存不进入分发包。

## 测试与验证限度

- 新增 10 个无网络、内存来源 fixture 用例：同业过滤、CIK 股类去重、交易所/市值顺序、5 家与 20 个候选上限、行业页 HTTP/结构/超时失败、年度区间与货币筛选、标签更名、短历史及缺年、无可用年度。
- 包内 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`：573 passed、66 errors；这 66 项均在原 `.tmp/pytest` fixture 初始化时发生 WinError 5，未使用替代目录。现收集 639 项，新增 10 项均通过。
- 根 npm test：check 通过，Python 阶段同样受上述权限阻塞，不能称全绿。[原命令日志](../../.tmp/us-round3-pytest.log)、[npm test 日志](../../.tmp/us-round3-npm-test.log)。
- 根 npm run check、npm run pack:check 通过；独立 node 工作台测试 44 passed。包仍 private，分发清单未改，新增 provider 正常进入 dry-run 包。
- 尚需验收方在普通用户上下文复验原命令全部 639 项；离线测试与这三个证券的真实复核不代表全市场覆盖。

本轮没有 git commit、发布、付费订阅或包外文件修改。到此停止，等待验收。
