# XBorder 硬编码与架构审计（2026-11-28，第7轮）

## 结论与范围

**本轮只审计、未修改任何代码。** 唯一新增文件为本文；不修改 engine、tests、前端、数据CSV、旧审计或缓存，不提交。
审计基线与当前 HEAD 均为 `420eb286c124732754e1a2213a2f38a1a01c242d`；对象是该提交之后包内全部工作区变更，含未跟踪文件。
审计开始时：22个已跟踪文件发生变化（678新增、57删除）；另有52个未跟踪文件、6710行，其中运行代码18、测试12、手工CSV3、文档19。
这些是此前工作区存量，不是本轮新增行数。包外脚本仅为验证测试入口而只读查看，不纳入本轮修改。
方法：Git差异和未跟踪文件清点、代码/测试分支检查、真实结果JSON与资料收据核对、禁止字节码写入的内存探针；未发起市场请求。

**问题总数28项：P0 0、P1 6、P2 19、P3 3。** 统计以以下编号为单位，包含计算、维护和交付问题；测试缺口与其对应缺陷有交叉，不代表28个独立根因。
P1：已证实影响来源真实性、计算含义或承诺的兼容性；P2：行为策略、分层、失败语义或交付缺口；P3：集中声明/文案一致性问题。
未发现把12.89%、2.66%等标的增长结果写死进新增算法的代码；**不能据此宣称插件没有硬编码，也不能保证时间越久越准确**。
增长读取上限是7季、最多6个环比；增长DPU仍受旧现金桥归一化影响；项目权重和评估值来自静态CSV，均不会因新季报自动完整更新。
最先应处理：错误的 user_confirmed 归因、分类与现金归一化分裂、未知聚合项漏标、部分权利被当作全部权利、YTD来源结构断链、旧股票快照失配。

## A. 硬编码、策略与来源标签问题

以下路径以包根为起点；行号是本轮只读检查时的位置。

| 编号 | 位置 | 问题 / 类型 | 证据 | 严重度 | 建议 |
|---|---|---|---|---|---|
| H01 | `engine/data/manual/reit_adjustment_classifications.csv:2`；`engine/xborder/reit_adjustments.py:70`；`docs/llm/reit_adjustment_nature_20261128.md:24` | 将系统推断误标用户确认；来源真实性 | CSV写 `user_confirmed` 和“用户明确…认定”；该标签经金额/URL匹配进入结果。原始桥是合并行；用户本轮明确否认曾确认科目性质。上一轮实现将引用推断错误归因于用户，责任不在用户。 | P1 | 改为 `system_inferred` / `assumption`，保留推断链及待核状态；不能仅改显示文字而保留“已确认”排除效力；更正相关文档和已生成结果的标记。 |
| H02 | `engine/xborder/reit_assumptions.py:35`、`:38`；`engine/xborder/reit_growth.py:45` | 分类和DPU归一化使用两套真相 | 分类器把180603 2025Q2的2,246,000元标 unclassified；cash_reference仍按聚合行中的“期初现金余额”扣掉它，DPU为0.04315392945，原始可供分配45,399,929.45元。新增分类没有控制金额归一化。 | P1 | 科目证据统一驱动保留/扣除/排除；未知金额保持原桥净额或明确并列情景，不能在一处未知、另一处当作已识别期初现金。 |
| H03 | `engine/xborder/reit_adjustments.py:41`、`:53`；`engine/xborder/reit_growth.py:88` | 未匹配的聚合项静默变成“无未知项” | 只识别含“其他可能的调整项…期初现金余额”的聚合行；内存输入“其他调整项：10”返回空分类，7季得到6个环比、medium、未降档，违反未知项默认保留但降档的要求。 | P1 | 对已取得的调整桥建立行级识别覆盖率；未分类金额进入unclassified，不能把正则未命中当作无调整。 |
| H04 | `engine/xborder/providers/sg.py:18`；`engine/xborder/repository.py:626` | SG候选ticker进入运行逻辑 | `SG_PEER_CANDIDATES=("U11.SI",)` 与内置池合并后参与筛选。来源核验限制了误选，但候选覆盖被固定证券清单限制。 | P2 | 外置带来源、维护人和日期的候选数据；或接入已验证的SG候选来源。保留逐证券行业核验，不将清单伪装为行业发现。 |
| H05 | `engine/xborder/universe.py:47`、`:305`；`identity.py:18`、`:62`；`providers/sec.py:23`；`repository.py:60`；`risk.py:7` | 原有证券/公司专用逻辑仍存在 | 内置公司/同行组/规模提示；003816↔1816特例；KO/MUFG的KNOWN_CIK；仅D05.SI加载DBS CSV；公司风险文本。它们已在基线存在，并非本轮US/REIT新增。 | P2 | 区分证券主数据、别名、披露补充和模型分支；外置可核数据，禁止以ticker直接决定经营模型。不要把旧问题算作新增。 |
| H06 | `engine/xborder/reit_workbench.py:57`；`providers/reit.py:97`、`:145`；`reit_data.py:11` | 取样上限绑在置信度门槛上 | `quarter_limit=MEDIUM_TREND_RATIOS+1=7`，最多6个环比；data入口默认5季。新季报进入时旧季报被挤出，样本不会持续增长。 | P2 | 将研究窗口、最多抓取季度数、显示/基准/置信度门槛分开配置；描述为滚动窗口更新，不能保证单调提高准确度。 |
| H07 | `engine/xborder/reit_assumptions.py:121`；`reit_metrics.py:83`、`:98`；`reit_valuation.py:124`、`:237`；`reit_residual.py:42` | 研究默认值及敏感性多处定义 | payout=.9重复三处，lag=60/7重复两处且默认研究路径用0/0；growth=0、exit=.06、零费用、±.02、退出5/7/8%、残值100/50/0写在不同模块。数值主要来自用户授权，不是未经授权收益预测，但默认来源分散。 | P2 | 研究政策配置集中声明并保留授权/假设说明；显式传参到计算层，避免多套默认值。 |
| H08 | `engine/xborder/cli.py:234`、`:244`、`:540`；`reit_math.py:85`；`reit_report.py:23`；`index.js:276`；`client.js:30` | REIT固定hurdle与通用CLI配置断开 | REIT按需求固定5/7/9，7%比较锚合理；但report接受 `--buy-hurdle` 等通用参数后提前走REIT load，未传入这些参数，Host仍固定取0.07。 | P2 | 保留用户指定三档时，REIT入口明确拒绝不适用的通用参数或解释忽略；若开放配置则计算、JSON、报告、UI同源。 |
| H09 | `engine/xborder/history_status.py:25`、`:41`；`pipeline.py:447`；`config.py:19`、`:31` | 上市周年、历史分档与停止估值门槛分散 | 3周年、3/5/7年度分档以及pipeline `<3`分别内联；它们不是同一个语义，不能只因数值相同合成一个常量。 | P3 | 分别命名上市年龄、最小财务样本和完整窗口；文案由规则生成，pipeline引用最小样本常量。 |
| H10 | `engine/xborder/providers/us_peers.py:11`、`:95`；`repository.py:627`、`:652`；`providers/reit.py:42`、`:100`、`:151`、`:175`；`providers/sec.py:49`、`:58` | 筛选/取数/容差硬边界散落 | US20候选、1/20规模、最多5；SG12候选、5结果、3最低；REIT3页×30公告、5条元数据、8/3页PDF、份额容差500000；SEC300–380天/±7天/最多8年度。都有实际拒绝或截断效果。 | P2 | 以来源适配策略或研究政策命名；记录触顶/覆盖不足；不能把预算不足标成来源没有资料。详见常量清单。 |
| H11 | `engine/xborder/autoprovider.py:27`；`providers/eastmoney.py:27`；`providers/reit.py:16`；`providers/us.py:12`；`providers/sec.py:21` | 来源契约重复与分散 | EM_BASE确实两处完全相同；REIT的datacenter-web接口与前两者不是同一URL；SEC两个名单URL也不同，返回结构不同。 | P3 | 相同端点集中；不同契约保留独立命名适配器；reportName、字段名、章节标识属上游契约常量，不应当作任意用户配置。 |
| H12 | `engine/xborder/reit_growth.py:97`、`:123`；`reit_data.py:144`；`pipeline.py:437`；`providers/us_peers.py:65`；`client.js:26` | 计算文案、阈值展示和阶段文案漂移 | engine直接生成中英描述；3/20在US说明再次写死；pipeline仍称REIT未实现报告/估值；coverage仍称“本轮不计算TTM金额”，而估值路径已计算。Client保留DICT双语但透传engine中文status/reason。 | P3 | 稳定原因码+结构化参数；报告模板/locale渲染用户文案。保留原始源表文字，不对源证据做翻译替换。删除过期阶段描述。 |
| H13 | `engine/xborder/autoprovider.py:318` | 港股币种补查日期固定 | fallback查询明确写 `REPORT_DATE='2025-12-31'`；该行基线已有，未来不会随日期自动滚动。 | P2 | 选择最新可用且可核报告期，输出所选期间；不要用“运行日期变化”推定该查询会更新。 |
| H14 | `engine/data/manual/reit_appraisals.csv:2`；`reit_project_weights.csv:2`；`engine/xborder/reit_residual.py:15`；`reit_assumptions.py:76` | 评估值/项目权重只有手工版本，无自动更新链 | 四笔评估值和两条面积权重有历史来源；函数只读CSV、选日期，不搜索新披露。扩募会失效旧记录，但普通新报告不会刷新记录。 | P2 | 保持有来源观察数据与算法分离；显示observed/disclosed、更新时间及失效规则。是否定向更新由产品范围决定，不引入默认通读报告。 |
| H15 | `engine/xborder/reit_residual.py:29`、`:32`、`:38` | 用户残值覆盖时说明仍称采用官方评估值 | 内存探针同时提供official记录和 `residual_per_unit=3`，origin为user_override、金额3，但note仍是“官方历史资产评估值静态延用到期末”。 | P2 | 按实际选中的来源生成note；官方记录仅作参照，不能给用户金额贴官方依据。 |
| H16 | `engine/xborder/reit_assumptions.py:100`、`:111`、`:159` | 已知日期集合被标成全部资产期限 | 两项目只提供一个2036到期日，探针仍返回 `all_assets_before_contract=True`、latest_asset_expiry，并把整个基金截到2036。没有逐项目覆盖校验。 | P1 | 分开“已知日期均早于合同”与“所有项目均已核实”；只有完整覆盖才使用全资产例外，否则保留合同研究假设及缺口。 |
| H17 | `engine/xborder/valuation.py:99`、`:104`、`:175`、`:300` | 原有默认值/回购封顶仍内联 | 8%净利率、75%转化、45%/40%派息、5%权益回购上限仍存在；此次未修改valuation.py。属于11月27日晚审计遗留，不是新REIT增长常量。 | P2 | 延续原审计建议：具名研究政策、来源和触发记录；本轮只登记不扩修其他行业。 |
| H18 | `engine/xborder/diagnostics.py:219`、`:329` | 原有gates仍未登记实际规则 | gates初始化为空后返回；旧误导报告断言已删，但空列表仍不能证明未触发默认值或封顶。 | P2 | 登记规则触发；明确“未登记”与“无触发”区别。不要恢复“没有硬编码”的断言。 |

## B. 架构与交付问题

| 编号 | 位置 | 问题 / 类型 | 证据 | 严重度 | 建议 |
|---|---|---|---|---|---|
| A01 | `engine/xborder/autoprovider.py:525`；`pipeline.py:414`、`:432`；`repository.py:342`；`cli.py:244`；`reit_workbench.py:40` | REIT多入口分流且绕过repository | 身份类型由ReitProvider元数据确立是正确的；但data直接构造provider，report/新reit命令走workbench.load，build_bundle仅拒绝。后续缓存/错误/证据政策需要在多个入口保持一致。 | P2 | 设置单一应用服务入口处理身份和数据；repository暴露REIT加载边界。is_reit作为已识别类型的消费判断可多处出现，不等于每处重复识别。 |
| A02 | `engine/xborder/reit_workbench.py:6`；`workbench.py:471`；`providers/company_profile.py:9`；`providers/us.py:208`；`providers/sg.py:11`；`reit_evidence.py:7` | 依赖环和跨层耦合 | workbench↔reit_workbench、us↔company_profile由局部import避开初始化问题；SG直接复用US错误类/取数/行业分类；证据层依赖provider表格实现；workbench同时承担联网编排。当前不是已证实的import崩溃。 | P2 | 通用摘要哈希、profile解析、错误契约下沉；联网编排移至应用层；不为解决局部依赖引入大型新服务。 |
| A03 | `engine/xborder/model_specs.py:115`；`workbench.py:474` | REIT新增文件使旧股票快照失配 | version遍历全部engine Python。只读计算420eb28版本为45b9a324ababb463，当前为1ffcefe9d9dc6ead；旧版本请求被拒绝。“股票布局没改”不等于旧快照兼容。 | P1 | 明确兼容承诺；按模型依赖计算版本，或提供旧版本只读回放/迁移。不能把拒绝重算描述为不受影响。 |
| A04 | `engine/xborder/reit_workbench.py:8`、`:28`；`providers/reit.py:73` | REIT版本依赖人工改字符串 | REIT为reit-workbench-3，PDF解析为reit-tables-1；不像股票自动哈希源码。快照数据hash校验有效，但不校验当前公式是否仍对应该手动版本。v1/v2主动拒绝，无迁移。 | P2 | 使用模型限定的公式指纹或强制版本变更检查；分别定义数据、公式、PDF解析版本及旧配方策略。 |
| A05 | `engine/xborder/providers/reit.py:71`；`cache.py:179`、`:294`、`:411` | PDF取数旁路Cache公共契约 | 直接调用_key/_read/_write/session.get；共享写入仍有锁和原子替换，但PDF路径没有JSON重试/陈旧回退/统一manifest登记。全量下载PDF后才限制提取页数，无体积上限。 | P2 | Cache增加受控二进制/分页文本适配入口，统一receipt/失败语义和预算；不宣称只下载了前8页。175,803,112字节的508030留存PDF证明下载体积与提取页数不同。 |
| A06 | `engine/xborder/providers/us.py:16`、`:97`；`providers/sg.py:11`；`providers/reit.py:49`、`:159`；`reit_valuation.py:74`；`cli.py:444`、`:605` | 错误契约不统一，来源失败与数据不足混在REIT降级里 | US/SG身份有code/identity；REIT是DataUnavailable/ValueError/字符串gaps；所有季度PDF失败后periods为空，估值统一说“无完整季度”。identity输出JSON错误，report/reit异常输出stderr和1/2。 | P2 | 统一source_unavailable、source_invalid、coverage_insufficient、unsupported等原因码；保留HTTP/URL。当前US/SG明确说明404/403/429不等于证券不存在，未发现将其直接判为不存在的分支。 |
| A07 | `engine/xborder/reit_data.py:121`、`:162`；`reit_evidence.py:23`、`:34` | YTD还原与下游证据结构断链 | 还原source变为current/previous；valuation_evidence直接取顶层raw表和url。内存复现 `adjustment table unavailable: 'url'`，bridge为空，增长门槛再将季度排除。 | P1 | 定义来源链结构，调整桥取当前报告URL并保留差分两期；补YTD恢复到增长/估值的集成测试。 |
| A08 | `tests/test_reit_data.py:113`；`test_reit_adjustments.py:54`；`test_reit_report.py:87`；`test_reit_conditional.py:156` | 现有通过测试未拦截关键组合分支 | 已有恢复单季、限定聚合标签、快照当前版本、全部资产日期正例；本轮H03/H15/H16/A03/A07的只读探针仍复现问题。测试机械验证user_confirmed匹配，不验证用户是否真确认。 | P2 | 以本轮探针补端到端反例和来源审阅规则；覆盖清单见下。不能用880 passed替代资料真实性或全部分支覆盖。 |
| A09 | `../../scripts/test-xborder.mjs:16`；`.tmp/reit-classification/npm-test.log` | 标准测试入口与实际验收命令存在执行差异 | npm test固定复用.tmp/pytest；上一轮遇WinError5，最终880通过使用另一个basetemp。测试集合相同，但不能报告npm test成功。 | P2 | 为测试运行设置独立目录或可配置basetemp；本轮不改包外脚本、不删旧目录、不改权限。 |
| A10 | `engine/requirements.txt:8`；`pyproject.toml:10`；`package.json:23`、`:28`；`providers/reit.py:83`；`index.js:513` | 新增pypdf未随npm包携带，离线安装不闭合 | 两份Python依赖一致为pypdf>=6.0,<8；npm白名单含requirements与代码/CSV，没有Python wheel或环境。Host直接使用配置Python，缺pypdf会在PDF路径报错并进入A06降级。 | P2 | 发行说明列明Python依赖准备方式；离线安装需预装依赖或独立wheel包并验收。现有pack:check只证明清单完整，不证明离线环境可运行。 |

## C. 常量清单：不是所有字面量都应配置化

| 分类 | 值及位置 | 判定 / 重复关系 |
|---|---|---|
| 研究参数 | payout90%、growth0、exit6%、买卖费0、残值0：reit_assumptions.py:121–129 | 用户授权的条件假设，应集中配置且可覆盖；零残值不等于清算成本已核为零。 |
| 研究情景 | 增长-2%/+2%、退出5%/7%/8%、payout100%：reit_valuation.py:237；残值100/50/0：reit_residual.py:42 | 集中情景表；目前增长敏感性是绝对-2/+2，不是选定趋势值上下各2个百分点，输出changed_assumption已能辨别，应在界面说清。 |
| 比较门槛 | REIT5/7/9与7%锚：reit_math.py:43、:85；reit_valuation.py:72、:172、:290；reit_report.py:18、:23；index.js:276；client.js:30、:279 | 同值多模块重复。按本次产品决策固定并非未经授权；配置修改需要统一来源，通用CLI参数不能静默无效。 |
| 时间假设 | 五年持有：reit_valuation.py:147、reit_residual.py:59；支付滞后60/7：reit_metrics.py:98、reit_valuation.py:125；季度路径默认0/0：reit_assumptions.py:122 | 持有期/支付安排属于参数；相同数字不同含义不能机械合并。 |
| 增长策略 | 3显示、4基准、6原始medium、±30%异常：reit_data.py:9–12；confidence降档：reit_adjustments.py:13 | 已集中且有测试；本次实际代码是6，不是乱码中无法确认的8。应保留政策说明和阈值测试。 |
| 同行策略 | US20候选/1÷20规模/3最低：us_peers.py:11–13；5结果：:95/:161/:164；SG12/5/3：repository.py:627/:652/:657 | 候选预算和规模政策应独立命名；1/20不是数学恒等式。显示文本:65/:151/:155仍重复3/20。 |
| 历史策略 | 3周年，3/5/7年档：history_status.py:25/:41；pipeline.py:447；Settings历史/预测7：config.py:19–20；SEC最后8年：sec.py:250 | 配置窗口和充分性不是一回事；历史7、预测7、REIT7季必须分开。 |
| 数据预算 | REIT元数据5条、公告最多90条、季报5/7份、PDF8/3页：providers/reit.py:42/:100/:145/:151；题头900字符与扩募80字符：reit_tables.py:38/:77 | 来源适配常量，可按来源配置；触顶应明确，不能静默把截断当不存在。 |
| 数据质量 | SEC年度300–380天、财年末±7天：sec.py:49/:58；份额容差500000：reit.py:175；报价最长4自然日：reit_valuation.py:36 | 应命名并解释；4天不等于交易日新鲜度，节假日与停牌政策尚未统一。 |
| 数值求解 | log-rate区间±20、160次二分、NPV相对/绝对1e-8：reit_math.py:58–70；权重1e-9：reit_valuation.py:99 | 集中数值容差，不应当作经济增长/收益限制；保留不可靠求解诊断。 |
| 日历/单位 | 4季、3月、12月、1e6金额单位、1e8份额显示、Decimal精确份额 | 真正的日历/单位定义可保持常量；统一单位转换接口有益，无须全部暴露用户配置。 |
| 年化约定 | REIT ACT/365：reit_math.py:30/:53、reit_metrics.py:70/:162/:193、reit_assumptions.py:51；股票365.25：history.py:20 | 属计息约定而非随意魔数；应声明各自口径，不能为“去重复”强改同一数。 |
| 币种/交易所 | REIT的CNY/SSE/SZSE：reit.py:61–68；Host/UI CNY：index.js:275、client.js:279；US交易所白名单：us.py:140、us_peers.py:87 | 国内REIT范围内CNY有边界依据；交易所支持表应同源。US/SG报告与报价币种取来源并校验，不是按市场填USD/SGD。 |
| 行业编码/别名 | SIC段01–89、60/63、6770/6799：us.py:44–66；Banks同族：sg.py:19；银行入口正则：autoprovider.py:533 | SIC是分类契约，Banks同族及模型适配是研究映射，需版本/依据；不是ticker硬编码，但仍属于可审计的策略。 |
| 接口契约 | RPT_REITS_BS_BASICINFO/…NCLOB、SEC字段、SG_CASH_FIELDS、季报3.3.1/2/3/4、日期标签及正则 | 保留适配器内具名常量与解析fixture；外部表格变更需要显式失败/覆盖诊断。不能把所有字段名搬成用户参数。 |
| 缓存策略 | cache.py:95–111的15m/1h/24h；超时45s/重试3次；PDF另用30s | 来源预算应集中。datacenter-web未命中datacenter.eastmoney分支，使用1h兜底，而旧东财财务为24h；这是实际差异。 |

新增算法中未发现以508091/180603等ticker决定增长率或经营模型的分支。证券样例出现在错误提示/README不等于运行分支。
新增手工CSV按code选择记录是“数据记录定位”，不是证券专用算法；但错误标签（H01）和静态更新边界（H14）仍需纠正。

## D. 标签真实性逐类核对与更正清单

| 标签 / 记录 | 核对结果 | 应采取的标注 |
|---|---|---|
| 508091 2025Q4 `user_confirmed` | 不成立。原表聚合项1,823,687.40元；该金额存在不等于性质被用户确认。源URL `H2_AN202601211818218461_1.pdf` 只支持原始合并金额。 | 应为系统推断/研究假设、科目待核；撤回用户确认措辞与确认带来的排除依据。 |
| `official_observation` / `official_asset_appraisal` 四笔 | 已核本地原始PDF SHA256与CSV一致，并核指定页金额；这是官方文件披露的历史估值，不是官方期末预测。 | 保留历史观察标签；静态延续和100/50/0回收必须继续标assumption。 |
| 508091评估值2,557,000,000元 | 年报第98页：756,000,000 + 1,801,000,000，时点2025-12-31。 | 历史资产评估观察；不能标未来净清算收入。 |
| 180603评估值3,248,000,000元 | 年报第102–103页及价值时点与CSV相符。 | 同上。 |
| 508077评估值2,105,000,000元 | 年报第113页总价及584,000,000+530,000,000+991,000,000相符，包含马桥项目。 | 同上；扩募范围改变后当前代码会使旧记录失效。 |
| 508030评估值1,216,552,700元 | 招募书镜像第405/419页：66,771.82+54,883.45万元，包含应收等资产组内容；文件哈希相符。 | 官方文件的聚合器镜像观察，不是纯设备残值或净清算价值；保留镜像及含应收说明。 |
| 508091面积权重 | `.tmp/reit-terms/508091-weight-source.json` 保留来源URL/HTTP200/hash/第2页，43,214.10及44,220.81平方米、2044/2051/2061权利日期与CSV一致。 | 面积、日期为来源观察；面积比例代替现金贡献仍是proxy/assumption，不能标已核现金权重。 |
| `vendor_summary_not_original_contract` | 与REIT权利来源 `OTHER_INVEST_STRATEGY` 一致，代码默认project_rights_verified=False。 | 正确，继续保留；日期提取不因此升级成完整合同核验。 |
| `conditional` / `assumption` / `default` | 真实五只结果中估值为conditional、残值敏感性为assumption；未见facts状态。payout90%、零增长、6%退出等有此前用户授权。 | 保留；“来源存在”不能使假设升级为事实。 |
| `user_override` | 字段是用户参数覆盖，但H15中note仍错误引用官方；costs_known=True只表示传入成本参数。 | 按实际来源描述；成本应写“用户提供成本假设”，不表示已核成本。 |
| `quarterly_trend` | 由当前数据计算、附方法/样本；未发现固定增长值。 | 属估计，不是事实；仍受H02/H03/H06影响。 |
| 分派“已到账” | distribution_status仅在confirmed=True时用“已到账”；provider默认未确认，过支付日不当作账户到账。 | 正确保留来源安排与实际支付的区别。 |

需更正的落点：上述CSV第2行、`docs/llm/reit_adjustment_nature_20261128.md`首季说明及表格解释、五只结果中受该记录影响的classification_basis/排除理由、此前答复的“用户确认”措辞。
已有快照保留旧证据不可悄悄重写；应增加更正说明并重建新版本结果。本轮仅列清单，没有执行修改。
四份PDF复核使用 `.tmp/reit-round4/sources/*-appraisal.txt` 的指定页摘录及原PDF哈希，未通读整份报告，也未重新联网验证公开URL是否更新。

## E. 分层、缓存与失败语义结论

当前股票主路径是 `resolve_target → ResearchRepository.load_bundle → pipeline.build_bundle → report/workbench`。
REIT实际路径是 `resolve_target/ReitProvider.resolve → cli分支 → reit_workbench.load → ReitProvider.load → valuation_evidence → compute_reit → reit_report`；data另走pipeline.load_data。
instrument_type不是仅在identity一处赋值：Company默认equity、ETF专用构造、ReitProvider凭基础资料构造reit；前缀只作为候选，未知REIT不降级ETF，这一点已有测试保护。
需要统一的是身份解析和应用编排边界，而不是禁止任何下游is_reit判断。repository的拒绝保护避免REIT误读企业年度报表，不能简单删除。
普通JSON缓存键为URL+排序参数hash；文本加-text；REIT PDF参数含pages/parser。未发现同URL/参数与股票请求的实际键冲突。
REIT快照冻结数据、分类、权重和评估值；digest对1.0/1表示归一，能检出数据篡改；假设独立可编辑是设计用途，不属于完整性缺陷。
但公式版本人工维护、旧REIT主动拒绝、股票全源码指纹变化带来的兼容边界分别见A03/A04，不能统称“旧快照兼容”。
US/SG已有invalid_format、source_unavailable、profile_not_found、source_conflict、source_data_missing、industry_unknown、unsupported_security等；REIT尚未采用同一契约。
US ticker_not_found仅表示SEC名单未覆盖，文字明确不等于证券不存在；SG404同理。未发现来源HTTP失败被直接升级为“证券不存在”的证据。
REIT可用性降级还需区分“确无报告”“请求失败”“解析失败”“读取预算不足”；目前这些原因可在gaps找到，但顶层状态不区分。

## F. 测试覆盖与本轮复现

| 路径 | 已有覆盖依据 | 未覆盖或未拦截的具体输入 |
|---|---|---|
| REIT身份/数据 | test_reit_data.py:37/:51/:78/:91/:169/:185 | YTD恢复后继续进入证据/增长（A07）；固定PDF页数外的表格；公告翻页上限、PDF下载错误及缺pypdf与“无报告”的区分。 |
| 科目/增长 | test_reit_adjustments.py:17/:37/:54/:62；test_reit_growth.py:128/:156/:173 | “其他调整项：10”未知聚合标签（H03）；用户确认的语义来源；分类与现金归一化一致性（H02）。 |
| 期限/残值 | test_reit_conditional.py:156/:167；test_reit_report.py:24/:51/:114 | 多项目仅一个已知期限（H16）；官方观察存在且用户覆盖金额时note来源（H15）。 |
| 快照/UI | test_reit_report.py:87/:122；tests/workbench.test.mjs:80/:111/:509 | 420eb28真实版本的股票快照兼容（A03）；同一REIT版本字符串下公式变化识别（A04）。当前版本重算、篡改拒绝、REIT标签/指标和隐藏股票模块已有覆盖。 |
| US | test_us_identity.py:119/:144/:182/:223/:251；test_us_peers.py:92/:153/:192/:243 | SEC年度边界和source异常有fixture；未提供全量上游schema变更覆盖率或真实市场全覆盖证据，不外推为所有美股可估值。 |
| SG/次新 | test_sg_identity.py:103/:163/:216；test_sg_financials.py:30/:69/:93；test_sg_round6.py:36/:72；test_history_status.py:34/:68/:78 | 有币种/财年/字段/门槛/同行族测试；手工同行清单覆盖不足仍存在，测试通过不改变候选来源局限。 |

本轮只读内存探针（`python -B`，禁写字节码，无网络/文件输出）实际结果：

1. 7季桥文字为“其他调整项：10”：sample_size=6、confidence=medium、confidence_downgraded=False、unclassified_adjustments=[]。
2. YTD恢复季度：derivation=ytd_difference，source键为current/previous；证据bridge=None，gaps含 `adjustment table unavailable: 'url'`。
3. 两项目仅一个2036-06-30期限：all_assets_before_contract=True、latest_asset_expiry、基金整体截断到2036-06-30。
4. 官方评估参照20同时用户残值覆盖3：origin=user_override、reference_per_unit=3，但note仍称“官方历史资产评估值静态延用”。
5. 旧股票模型版本45b9a324ababb463与当前1ffcefe9d9dc6ead不同；calculate明确拒绝旧版本请求。
6. 读取真实180603结果：2025Q2类别unclassified，但opening_cash_removed=2246000.0、adjusted_dpu=0.04315392945。

本轮没有重跑会写临时目录的全量测试。核对上一轮留存日志：pytest-final.log为880 passed，node.log为49 passed，check.log与pack-final.log通过；这是上一轮执行结果，不伪称本轮新跑。
npm test先跑check，再用同一包目录/同一Python运行全量pytest，之后Node；与包内pytest测试集合一致，但固定basetemp产生A09问题，上一轮标准入口未通过。
现有npm分发清单能包含全部新增Python模块和3份CSV；pypdf依赖声明进入包，但依赖本体不在包内。全新离线环境安装尚未验收，标“待核实”，不以pack:check代替。

## G. 与2026-11-27审计的增量比较

比较基准是 `hardcoded-audit-20261127.md` 第10节晚间状态更新，不是把该文早期P0结论全部沿用。

| 原项 / 类别 | 当前状态 | 增量判断 |
|---|---|---|
| 原P0-1 自定义hurdle断链 | 股票Settings并入grid、动态报告/CLI仍在；config.py:41、tests/workbench.test.mjs:290 | 已消除的股票问题未复发；新增REIT固定档位与通用CLI参数冲突另列H08。 |
| 原P0-2 gates | 误导断言已删除，diagnostics空登记仍在 | 部分消除；H18仍存在。 |
| 原P0-3 ±15–20%精度承诺 | 当前client无旧数字承诺 | 已消除；不能以本轮“更多季报”再作无统计依据的准确率承诺。 |
| 原P0-4 股票固定hurdle/2032展示 | 当前股票按hurdles动态，相关UI测试仍在 | 已消除；REIT的7%由本轮产品要求固定，但应处理H08。 |
| 原P0-5 派息过滤/默认值 | history.py:26已不过滤1.5；内联估值默认与回购5%仍在 | 部分消除；H17仍存在。 |
| 原P0-6 核电回退文案 | 11月27日晚外置与标注修复在基线内，此次drivers/YAML无改动 | 保持已修；本轮不重新验收核电经济参数。 |
| 原P0-7 ETF参数 | Settings预测年限与LOW_TERMINAL_GROWTH修复保留；此次ETF provider无改动 | 保持已修；未将REIT送入ETF。 |
| 原公司表/别名/风险文本/DBS/KNOWN_CIK | 基线遗留仍在 | H05仍存在；SG U11候选为新增H04。 |
| 原EM_BASE重复、港股固定2025-12-31 | 仍存在 | H11/H13延续；新增REIT端点是不同契约，不应误报为同一URL重复。 |
| 原SEC占位联系标识 | 已增加环境变量注入与未配置提示，仍保留占位fallback | 部分改善；不认定已经强制有效联系信息或解决全部SEC限流问题。 |
| 新增REIT/US/SG/次新问题 | H01–H04、H06–H10、H12/H14–H16、A01–A10 | 新增或由扩展暴露的项；其中A03的全源码版本设计原已存在，但新增REIT代码造成兼容影响。 |

原审计“约410条”是全库字面量人工分类概数，本轮28项是变化范围内的合并问题清单，统计单位不同，不能用410减28声称消除382项。

## 验收边界

本轮只写本审计文档。没有纠正CSV标签、现金桥、公式、入口、测试或UI；没有提交、安装依赖或改变profile。
源码/测试/手工数据哈希与审计开始时逐文件比对；差异仅应为本文件。审计建议须由后续修复轮落实，不能把本次列出建议算作已经修复。
