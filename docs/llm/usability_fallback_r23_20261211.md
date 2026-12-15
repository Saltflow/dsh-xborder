# r23：可用性降级与质量分级验收（2026-12-11）

> 文中 codex-jobs/ 及运行产物为本地证据，不随仓库发布；路径仅作追溯说明，非公共下载链接。

## 结果

最终采用 `after-release/` 同批次独立空缓存结果：15/15 出价；停价 **1→0**，降级 **5→6**，正常 **9→9**。A 级 9 只、B 级 6 只；本批没有 C 级或硬拒绝。原有 14 只三情景买卖价和隐含折现率逐值不变，688981 是唯一新增恢复出价。
基线中的“降级”按原有 statement/insurance 财务代理或已标注代理识别，不把原本已经出价的 00981、601319 算成本轮新增恢复。评级是模型与输入质量分类，不是预测准确率或成功概率。

|证券|修前→修后|最终模型/等级|base 买/卖（报价币种）|隐含折现率|耗时秒|
|---|---|---|---|---|---|
|01088.HK|正常→正常|coal / A|36.029960 / 48.585357 HKD|6.3654%|27.2|
|00883.HK|正常→正常|oil_gas / A|30.707149 / 34.813201 HKD|14.1477%|25.1|
|01339.HK|正常→正常|insurance_sotp / A|5.237047 / 7.152442 HKD|7.2613%|62.7|
|600036.SS|正常→正常|bank / A|38.576787 / 69.332418 CNY|6.5824%|28.7|
|01816.HK|正常→正常|nuclear / A|3.732516 / 5.110476 HKD|7.7680%|20.0|
|600519.SS|正常→正常|unit_sales / A|784.239573 / 1097.935402 CNY|3.5601%|14.4|
|00981.HK|降级→降级|statement / B|16.024056 / 32.308531 HKD|4.1923%|73.0|
|00728.HK|降级→降级|statement / B|6.098637 / 10.828643 HKD|8.9261%|60.6|
|000333.SZ|降级→降级|statement / B|125.419171 / 226.743254 CNY|8.5339%|59.7|
|601319.SS|降级→降级|insurance / B|27.325290 / 54.521456 CNY|14.5244%|55.4|
|601728.SS|降级→降级|statement / B|4.508980 / 7.884452 CNY|5.4265%|36.5|
|688981.SS|停价→降级|statement / B|6.307505 / 8.830507 CNY|0.3700%|63.0|
|600938.SS|正常→正常|oil_gas / A|26.101076 / 29.591221 CNY|5.4085%|23.2|
|003816.SZ|正常→正常|nuclear / A|3.172639 / 4.343905 CNY|4.3291%|18.4|
|601088.SS|正常→正常|coal / A|30.625466 / 41.297553 CNY|3.9264%|36.8|

覆盖：煤炭、油气、保险、银行、核电、白酒量价、科技、通信；包含 A/H 双入口。报价日均为本批 JSON 的实际日期，命令起止时间见各证券 `run.json`，不使用文件名日期冒充观察日。

## 决策与五要素

本轮用户政策优先于旧的“次要字段缺失即停止整份估值”。四类硬拒绝保留；股数身份、币种和财务期间门不放松。改动针对公司股票的实时报告与含新策略的离线回放；ETF/REIT 专用入口未扩充，不宣称其完成本轮验收。

|触发|动作和可见措辞|机器证据|影响/不得继续的边界|
|---|---|---|---|
|无有效价格；无通过身份口径门的股本；收入/归母净利/权益全缺；币种或期间不能成立|U01“已暂停估价”|quality.hard_conditions 的 price / shares_identity / core_financials / currency_period、原证据、来源日期|清空价格、敏感性和交叉估值，不保留旧价；不把技术故障伪装成已识别的身份|
|原专用模型、历史长度、增长/现金/债务等门阻断，但硬条件通过|D02“降级：原模型输入不足；财务代理”，保留具体原原因|original_model / original_reason / original_caveats / original_diagnostics、anchor、assumptions、policy、affected|改用 statement；原缺项仍为 null，不伪造三表或融资证据|
|statement 不能完成，但有一个同期间可得核心字段|D02“核心字段保守估计”，C 级|core_input / assumed_earnings / assumed_cash_conversion / terminal_basis|复用现有有限期分派折现；是研究假设，不是观测数据、公司派息承诺或可验证估值下界|
|原本已出价的代理|D02“保留原已出价路径”|existing_proxy、原 profile、政策和报价日|只改标注；保留原已验收假设及价格|
|任一已计算结果|Q01 报告头部、面板、JSON 同义|quality.grade / summary / missing_core_fields / missing_secondary_fields|A=专用且核心完整；B=代理/部分降级；C=代理且至少两项核心或次要字段缺失，或核心字段估计|

## 保守选择与披露

1. 新降级路径只取报价日前、财报币种一致且存在核心字段的最近年度。若退到较早期间，D02 明写 FY 和币种；不把后期 TTM 与旧年度混配，不回填原历史。
2. 新 statement 路径假设收入不扩张、永续增长为零；正利润率取观测的 50%/75%/100%，亏损取 150%/125%/100%。不动用未经核验现金，净利润已含融资成本，不额外假设零债务。再投资参数取正 ROE 与 5% 较低者；不可得时仅使用标明研究假设的 1%，不写入历史 ROE。
3. 核心字段估计优先归母利润，其次权益、收入；后两者以金额的 1% 假设年度盈利，再以 10%/20%/30% 形成三情景分派。只计配置预测期（本轮 7 年），期后价值不计。观测亏损或负权益对应的模型分派可为零；这与“缺失字段填零”严格分开。
4. 折现计算公式没有修改；新增的是输入选择、显式假设与现有公式调用。原始收入、利润、权益、CFO、capex、债务、现金和 payout 的缺失状态保持不变。没有补齐的净支付比率等指标仍不可计算，不因报告能出价就伪造指标。
5. 688981 原科技路径首年资金缺口约 393.1 亿元且缺融资发行价/额度证据；此门仍不被绕过。最终是 FY2025 CNY 的 statement 代理，不代表科技扩产资金已经解决。旧增长诊断移入 D02 原因证据；G01 明写不用于本次代理定价。
6. 00981 仍走既有代理，601319 仍走既有保险财务代理；均未新增恢复。00981 与新降级的 688981 参数不同，不可把两组 A/H 价格当作同假设套利比较。本轮为满足原已出价路径逐值不变，没有统一已有代理参数。

## 修复位置与验证

核心策略：`engine/xborder/usability.py`（四类门、statement/核心字段阶梯、Q01/D02）；接入 `pipeline.py`、`models.py`、`repository.py`；回放 `workbench.py`；导出/显示 `cli.py`、`caveats.py`、`report.py`、`history_status.py`、`client.js`。`valuation.py` 仅限制保险专用辅助指标对核心字段路径的误用，未改折现公式。
全套：Python **1718**、Node **135** 通过；`npm run check`、`npm test`、`npm run pack:check` 均 exit 0。原工作区 `.tmp` 不可用，采用字节校验的隔离 monorepo 副本；检查后副本源码未变。91 条既有 bs4/lxml 弃用警告不影响测试。
专项：专用失败→代理、代理失败→核心字段估计、现金/债务/payout/CFO/capex缺失、单年窗口、退旧年度披露、缺价格/股本/核心/币种/可得期间拒绝、身份查询失败拒绝、零/负观测与缺失区别、重复刷新一致、旧价格清空、JSON/报告/面板一致。C 级与硬拒绝是明确合成用例；本批实跑未出现这些类别。
冻结输入：`frozen-regression.json` 的 14 个原有出价快照，旧策略回放、新策略附着均与原三情景买卖价/隐含折现率完全相等；最终 15 个新快照也全部原值回放。原 9 只已出价证券均包含其中。面板为实际组件渲染测试，不冒称桌面人工点击验收。

|本轮文件（相对基线快照）|新增|删除|
|---|---:|---:|
|engine/xborder/caveats.py|10|2|
|engine/xborder/cli.py|2|1|
|engine/xborder/history_status.py|1|1|
|engine/xborder/models.py|5|1|
|engine/xborder/model_versions.py|1|1|
|engine/xborder/pipeline.py|4|1|
|engine/xborder/report.py|14|7|
|engine/xborder/repository.py|1|1|
|engine/xborder/usability.py|199|0|
|engine/xborder/valuation.py|2|2|
|engine/xborder/workbench.py|15|4|
|tests/test_cashflow_regressions.py|4|4|
|tests/test_caveats.py|5|3|
|tests/test_history_status.py|3|4|
|tests/test_sg_financials.py|5|4|
|tests/test_sg_round6.py|2|1|
|tests/test_tech_growth_guard.py|5|9|
|tests/test_tech_industry.py|3|2|
|tests/test_usability_policy.py|137|0|
|tests/test_valuation_consistency.py|6|19|
|tests/workbench.test.mjs|27|0|
|client.js|9|3|

源码与测试合计新增 460 行、删除 70 行；不包含此前未提交改动。验收脚本与本文另计；旧运行/检查脚本复用与新增实现分别记录。

## 证据与限制

证据根：`codex-jobs/20261207-2045-xborder-logic-loop/evidence/r23-usability/`。

- `before/`：修改前 15 只；`after/`、`after-final/`：中间完整复测；`after-release/`：纳入降级模块版本指纹后的最终 15 只完整复测，不拼表。每只独立空缓存，`--refresh`，无外层失败重试。
- 每只 `run.json` 保存完整命令、UTC 起止时间、退出码、缓存路径/首次抓取时间、报告与 JSON 路径/哈希；`stdout.log`、`stderr.log`、`cache/` 保存原始输出与响应。
- `*-source_before.json`、`*-source_check.json` 证明批次期间源码未改；`baseline-source/` 及清单保留本轮修改前字节。
- `comparison-after-release.json` 为最终 before/after 数字；`compare.py` 可离线重放并写出比较收据；`full-verification.json`/三个检查日志保留命令、退出码和隔离副本 SHA。`model_versions.py` 将 usability 纳入快照版本指纹。
- 运行示例：`$env:PYTHONPATH="engine"; $env:XBORDER_CACHE_DIR="<该证券空目录>"; .venv/Scripts/python.exe -B -X utf8 -m xborder report 688981.SS --refresh --verbose --out <报告> --json <JSON>`；准确执行参数以收据为准。
- 本批没有剩余停价证券；不表示全市场不会遇到四类硬条件或来源中断。缺失资料没有被本轮补齐，代理价格不是专用模型的验证结果，保守假设也不保证真实估值下界。
- 旧快照保留其显式原策略，不自动联网迁移；新报告快照记录新策略与证据。未新增付费源、后台任务或定时刷新，未 commit。
- 静默兜底检查：新增替代均有 D02/Q01、原因、输入、来源日期和影响范围；未把缺项改成零。硬条件仍清价。原模型校准信息和本次代理假设分开显示。
