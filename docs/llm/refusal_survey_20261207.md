# 当前拒绝估值清单（2026-12-07）

> 文中 codex-jobs/ 及运行产物为本地证据，不随仓库发布；路径仅作追溯说明，非公共下载链接。

**结论：限定的 8 只证券中，2 只拒绝估值（01339、00728），6 只披露限制后继续出价；目标报告取数失败、状态未知为 0 只。**

## 范围、时点与证据

- 范围：`engine/data/portfolio_sample_kpis.yaml:8` 起的示例七票，加 00728；不是实际持仓确认，也不是全市场清单。
- 本次实跑：北京时间 **2026-12-07 22:34:08—22:36:09**；每只执行一次真实 `report <symbol> --refresh --verbose --out … --json …`，8 次退出码均为 0。退出成功不代表估值成功。
- 证据根目录 E：`codex-jobs/20261207-2045-xborder-logic-loop/evidence/refusal-20261207/`；每只目录使用完整 CLI 符号，如 `01339.HK/`。
- 每只的 `run.json` 保存完整命令、工作目录、UTC 起止时间、首次抓取时间、退出码、缓存及报告路径、报告哈希；`report.md/json` 与 `stdout.log/stderr.log` 保留原始结果。
- 每只使用新建空 `E/<symbol>/cache/`，没有复制旧缓存；首次抓取按缓存 `meta.retrieved_at` 最小值记录。命令未作外层重跑；HTTP 内部最多两次重试（`engine/xborder/cache.py:295`）。
- 保留标准 report 的自动同行取数，但未对同行另跑目标报告或扩展调查名单；同行不是本清单的额外样本。
- 完整字段表 (`../../codex-jobs/20261207-2045-xborder-logic-loop/evidence/refusal-20261207/report_fields.md`)逐只保留模型、报价日、状态、**全部 37 条 caveats 的 code/action/status/trigger/user_text**、三情景价格与隐含折现率；`summary.json` 同时保留字段路径，`verification.json` 保存校验结果和文件哈希。

## 汇总表（实测）

所有报价日期均为 **2026-12-07**，只是来源报价日，不等于已核验盘中实时报价。JSON 没有独立的 `valuation.status` 字段，不能编造；下表记录真实 `valuation_basis / driver_model.status`，并核对 `valuations` 和输出字段（序列化位置：`engine/xborder/cli.py:144`）。

| 证券 | 行业 profile → driver profile | basis / driver.status | 本次判定 | 买价/卖价/隐含折现率 | 全部 caveat 代码（动作解释见下文） |
|---|---|---|---|---|---|
| 01088 中国神华 | coal → coal | model / ok | 披露限制后继续 | 三情景均有/有/有 | G01、A02、D01、A06 |
| 600036 招商银行 | bank → bank | model / ok | 披露限制后继续 | 三情景均有/有/有 | G01、A02、D01、A06、R04、B01、B02、B03、B04 |
| **01339 中国人保** | insurance → insurance | unavailable / unavailable | **拒绝估值** | 无/无/无；`valuations={}` | **A02、H01 均 pause_valuation**；D01、A06 |
| 600519 贵州茅台 | baijiu → unit_sales | model / ok | 披露限制后继续 | 三情景均有/有/有 | G01、A02、D01、A06 |
| 000333 美的集团 | appliances → statement | model / ok | 披露限制后继续 | 三情景均有/有/有 | G01、A02、D01、A06 |
| 01816 中广核电力 | nuclear → nuclear | model / ok | 披露限制后继续 | 三情景均有/有/有 | G01、A02、D01、A06 |
| 300394 天孚通信 | generic → tech_cycle | model / ok | 披露限制后继续 | 三情景均有/有/有 | G01、A02、D01、A06 |
| **00728 中国电信** | telecom → telecom（停算状态） | unavailable / unavailable | **拒绝估值** | 无/无/无；`valuations={}` | **A02 pause_valuation**；H01、D01、A06 |

拒绝同时满足：存在 `action=pause_valuation`，且报告 JSON（含嵌套对象）没有数值买价、卖价或隐含折现率/current_irr。两份 Markdown 的基准买价均显示“—（未估值）”（各自 `report.md:19`）；历史收益率及现价不作为估值输出。继续组不是无条件通过，而是存在代理、假设或局部指标缺失但实际仍出价。

## 拒绝原因：结构性与时点性分别列出

| 证券/代码 | 实际 action / status / trigger | 结构性原因 | 时点性问题与恢复条件 |
|---|---|---|---|
| 01339 / A02 | pause_valuation / missing / authoritative_missing | HK_SHARES 仅覆盖 H 股或全公司口径未核实，不能作为合并财务分母；注册资本金额、利润/EPS 推算均不能替代权威总股数 | 股数观察日期未知；本次抓取为 22:34:33。须补权威全公司总股数、适用日期及口径证据；单纯刷新同一字段不能保证恢复 |
| 01339 / H01 | pause_valuation / missing_core / unverified_date | 分红模型缺披露派息依据；本期 CFO、Capex、dividends_paid 不可得，现金流 PC 接口币种未披露，未使用换算金额 | 财报截至 2025-12-31，接口缺失的公告日期未知。须补可核验原币现金流/派息数据和公告日期；仅补公告日不能解除核心字段缺失 |
| 00728 / A02 | pause_valuation / missing / authoritative_missing | 同样是 H 股口径不能充当合并分母；未以推算股数替代 | 股数观察日期未知；本次抓取为 22:35:37。须补权威全公司总股数及其日期；本次刷新后仍拒绝 |

00728 的 H01 为 `use_original_currency_statements / partial / unverified_date`，披露原币三表缺项及公告日未知，**本次不是第二条 pause_valuation**。01339 的 D01 为债务不可得，但动作是 `disclose_debt`，亦不是额外拒绝触发；所有并存问题均保留于完整字段表。

## 其余代码的正确读法

- **A02 不等于拒绝**：继续组均为 `use_disclosed_shares`；神华、招行、天孚为 `cross_check_unreliable / derived_discrepancy`，采用披露值、忽略不可靠推算校验；茅台、美的、中广核为 `selected / authority_priority`。后者明确未核实至报价日，不能说股数已实时验证。
- **D01**：均为 `disclose_debt`。人保、美的 `debt_unavailable`；其余 `debt_known`。美的当前模型不使用债务计算价格，继续出价不等于债务已补齐；中广核实际使用已列融资科目，排除项若有息会影响融资现金流或估值。补债务明细、属性及勾稽是数据工作，不保证刷新即解决。
- **A06**：全部为 `sum_available_years / missing / missing`，局部累计覆盖不足、暂停净支付比率；不是暂停整份估值，也没有把缺失当零。
- **G01**：继续组为 `use_observed_growth_interval / proxy / growth_frequency_selection`，按季度累计收入同比校准；不是已观测单季增长。
- **R04（招行）**：`disclose_tax_policy / assumed / bank_fixed_tax_policy`，固定 25% 研究税率假设，不是公司实际税率。
- **B01—B04（招行）**：分别为 `constrain_bank_growth / approximated / rwa_missing`、`retain_disclosed_common_shares / conversion_status_unknown / share_denominator`、`replace_provision_stress / proxy / bank_operating_evidence`、`frequency_aware_nim / proxy / bank_operating_evidence`；资本、潜在稀释、信用成本、单季 NIM 均有明确适用边界，不构成 pause_valuation。
- 本次未出现 A01、A03、A04、A05、A07、SEC_ROE_SCOPE；不能把任务举例代码当作已发生拒绝，也不能据此断言其他输入或其他证券不会触发。

## 网络失败、旧记录与披露缺口

- 美的 22:34:42—22:34:46、天孚 22:35:26—22:35:29 的东方财富 `push2.eastmoney.com/api/qt/clist/get`（BK1450/BK1591）各发生 3 次 HTTP 502 尝试，即首次加两次重试；完整 URL、时间和日志行号见 `network_events.json`。失败的是同行列表支路，两份目标报告仍有有效输出，因此不归“取数失败、状态未知”。
- **存量静默替换缺口，未修复**：该支路失败返回空列表，再转 F10 行业分类补同行（`engine/xborder/autoprovider.py:229`、`:631`）；两份报告的 `selection_notes` 只称动态发现 5 家，没有说明来源失败与替换。本清单显式披露，原始报告保留原样；不能宣称完整链路已满足禁止静默兜底规则。
- 本次 8 份 `cache_manifest` 均未标记 stale/refresh_failed；这不等于没有网络失败，上述未成功请求需由日志核对。没有拿旧缓存冒充本次刷新。
- 01339 的 D01 原文有“继续按原股东现金流/股息模型出价”，与全局 A02/H01 停算并存，属于局部披露措辞冲突；本清单按空估值和实际停算判拒绝，未替它宣称成功，也未改原文或修源码。
- 00728 此前 **21:02:17—21:03:00** 的 `../00728-run.json`、`../00728-current.json` 保留；本次 **22:35:25—22:36:09** 仍为 A02 拒绝。`00728-comparison.json` 分列两次记录并校验旧 JSON 哈希，不覆盖旧记录，不把两次运行视为同一快照。

## 不得声称与验收边界

- 这是单次当前时点、8 个指定上市证券的运行结果；不是全市场、全部行业、历史成功率或永久拒绝名单。运行窗口内价格与数据仍可能变化。
- 结构性口径问题需补资料；时点性问题可能经刷新或补公告日恢复，但本次没有“只靠刷新就解除拒绝”的实证，也没有实施修复后复跑。
- 未知字段仍为未知；报告 exit 0、HTTP 200、driver ok 都不等于估值正确、投资可行或无数据风险。原始来源真实性、所有模型假设和未来收益准确性未在本轮独立验收。
- 本轮仅新增此文档和 E 下证据；未改 engine/tests/前端/包清单、未 commit。校验覆盖八份真实报告、全部 caveats、价格输出、旧记录不变及 tracked 文件哈希；没有把此前软件测试冒充本轮资料验收。
