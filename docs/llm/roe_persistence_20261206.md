# 历史 ROE 持续性检验与 RI 路径重定

> 历史记录，路径已迁移。工作区及用户目录已泛化为占位符；原结论、日期、提交与证据引用保留。旧安装命令不作为当前指引；当前包根为 `<repo>/packages/xborder`。

研究日期：2026-12-06；仅文档研究，不改生产模型、API、面板、依赖或测试，不 commit。价格单位港元/股；财务金额亿元人民币、股数亿股。政策名称：**ROE 持续性研究 v1，2026-12-06（显式假设）**。

## 1. 结论先行

**撤回把三家公司统一“10年线性收敛到7%”称为数据支持基准的建议。** 腾讯存在下降证据，可采用历史斜率作条件外推；网易没有检出下降，按用户规则采用“不衰减”作研究参照；快手只有3个盈利年度，必须标记**样本不足，不选定长期基准、不出正式价格**。不能因快手情景价格很高就选择它。

但也不能把“没有检出下降”写成“证明永不下降”。腾讯的10年收敛斜率落在历史斜率95%区间内，现有数据不能排除它；网易区间也较宽，不能统计拒绝所有衰减路径。准确结论是：**统一10年归零缺少实证支持，不是三家的数据都证明10年归零错误。** 历史 ROE 不代表未来；长期留存资本仍能取得同样回报、终端7%回报及账面价值可实现性均需独立证据。

方案 B 最贴近本次“检出下降才延续下降”的规则。腾讯采用 B 的7%终端边界版本为264.7332，低于旧比较价334.40约20.83%；网易 B 为292.2537，高于旧比较价162.80约79.52%。这不是已验证的目标价：腾讯7%下限、网易20年无衰减及第21年制度切换仍是政策假设。A两档是持续性压力情景，其10/15年平台期和10/5年衰减期不能由这些短样本估计出来。C保留为对照，不再统一默认。

## 2. 数据、窗口与统计定义

年度数据仅来自用户本次提供并声明已核实的东方财富 HK 主指标 `ROE_AVG`，单位%。本轮没有重新抓取或修改它们；原始抓取日、发布日期、是否重述均未知，不能冒充历史时点可得数据。腾讯标题乱码似含2011，但实际没有2011数值；不补。近10年固定为2016—2025，不按价格结果挑窗口。

| 公司 | 主样本 | 年度 ROE（年份: %） |
|---|---|---|
| 腾讯00700 | 2016—2025，10年 | 2016:27.9 / 2017:33.2 / 2018:27.2 / 2019:24.7 / 2020:28.1 / 2021:29.8 / 2022:24.6 / 2023:15.1 / 2024:21.8 / 2025:21.1 |
| 网易09999 | 2017—2025，9年，缺2016 | 2017:23.4 / 2018:13.5 / 2019:39.8 / 2020:16.8 / 2021:19.0 / 2022:20.3 / 2023:25.7 / 2024:22.6 / 2025:22.6 |
| 快手01024 | 2023—2025，仅3年，样本不足 | 2023:14.4 / 2024:27.6 / 2025:26.3 |

腾讯另有2012:36.5 / 2013:31.2 / 2014:34.5 / 2015:28.8，纳入14年稳健性检查，不混入主窗口。快手2017—2021为无有效值，不写零；2022数值受原消息乱码影响（显示“鈭?2.2”），准确值未确认，保留null。本次按用户明确“样本仅3年”使用2023—2025；2022未参与斜率、比例、中位数、半衰期或估值，不能把3年结果称作全上市史。已请求确认，未凭猜测修复数值。

OLS：`ROE_y = a + b × (y−首年) + ε_y`，b单位pp/年，R²为原ROE尺度。以双侧斜率检验 `H0:b=0`、α=5%预先定义规则；仅 `b<0 且 p_value<0.05` 采用下降斜率，否则按用户要求把预测斜率设0。统计显著性用 `p_value`，与支付比例p区分。使用t分布、n−2自由度的95%区间；方法见 [SciPy linregress 官方文档](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.linregress.html)。本地SciPy版本1.13.1。

这些是逐公司探索性检验，未作多重检验校正；年度误差独立、同方差及正态近似未获验证，样本不足以识别结构突变和长期因果。回购、会计项目及净资产分母变化也可能影响ROE，不能把时间斜率直接解释为竞争优势消退速度。高于7%的频率只描述样本，不是未来维持超额收益的概率。

## 3. 统计结果与10年假设检验

| 公司 | n | 斜率pp/年 | R² | p_value | 斜率95%区间 | ROE>7% | 主窗口中位数 |
|---|---:|---:|---:|---:|---|---:|---:|
| 腾讯 | 10 | −1.212727 | 0.514943 | 0.019462 | [−2.172339, −0.253116] | 10/10=100% | 25.95% |
| 网易 | 9 | −0.010000 | 0.000014 | 0.992484 | [−2.432398, +2.412398] | 9/9=100% | 22.60% |
| 快手：样本不足 | 3 | +5.950000 | 0.668939 | 0.390291 | [−47.235498, +59.135498] | 3/3=100% | 26.30% |

指数主规格拟合**超额ROE**：`ln(ROE−7)=a+k×时间`，即`ROE=7+exp(a+k×时间)`，半衰期`h=−ln(2)/k`仅在k<0时有意义。这里R²在对数尺度，不能与线性R²直接比较优劣。所有主样本均大于7%，不需要删负数或取绝对值；若纳入小于等于7%的观测，该对数规格必须拒绝，不准悄悄删点。固定7%渐近线来自研究门槛，不是本次估计出的长期均值。

| 公司 | 超额ROE对数斜率k/年 | 对数R² | p_value | 超额ROE半衰期 | 直接拟合ln(ROE)的半衰期 |
|---|---:|---:|---:|---|---|
| 腾讯 | −0.073022 | 0.445196 | 0.035054 | 9.4923年；95%区间4.9694—105.6358年 | 13.6892年（趋向0%，非7%） |
| 网易 | +0.026799 | 0.027007 | 0.672654 | 无有限衰减半衰期；点估计为增长 | 无有限衰减半衰期 |
| 快手：样本不足 | +0.479313 | 0.699220 | 0.369552 | 无有限衰减半衰期；3年不能识别 | 无有限衰减半衰期 |

腾讯超额ROE约9.49年减半，并不在9.49年或10年变零；指数式只渐近7%。半衰期区间极宽，不应当作精确持续年限。网易与快手不报告负的“半衰期”，也不把估计不出写成已经证明无穷长。

上一稿C保持首年ROE₀，第10年达到7%，因此实际上含9个年度下降间隔：`b_C=(7−ROE₀)/9`。按旧盈利锚，腾讯/网易/快手分别为−1.494120/−1.461066/−0.663482 pp/年。三者都落入各自宽阔的历史95%区间；将b_C视作给定常数检验`b=b_C`的双侧p_value分别为0.517979/0.199568/0.359227。这只是斜率相容性检查，**不验证ROE₀的可比口径、不验证7%终点，更不识别未来恰好10年**。

若改从最近历史年度ROE 21.1/22.6/26.3出发，9个间隔降到7%需要−1.566667/−1.733333/−2.144444 pp/年；不要与NI₀/B₀预测锚混用。若定义“今天到十年后”则除以10，属于另一条路径，本篇为复现C不改其定义。

稳健性：腾讯2012—2025全14年斜率−1.133846、R²0.684614、p_value0.000260，中位数28.0%，超额半衰期11.3238年；与近10年下降方向一致。近10年逐一删点斜率均负（约−1.455至−0.947），但删2017后p_value约0.059，说明5%门槛存在样本敏感性。网易逐一删点斜率约−0.630至+0.685，均不显著；单列去除2019高值后斜率+0.685135、p_value0.219529，主分析仍保留2019，不能为取悦结论删点。快手不做仅剩2点的显著性检验。

## 4. 统一RI框架与三套路径

沿用[最终RI定稿](final_five_20261206.md)的标准RI恒等式及[最新输入修订第6节](gap_fill_and_model_20261206.md)的p与ROE锚，不外乘p，不另加缩股收益，不引入风险溢价、beta或波动率。标准RI概念可核对 [CFA Institute](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/residual-income-valuation)；以下期限及路径都是本篇政策，不是该资料背书。

| 公司 | B₀ | NI₀ | p | S | 预测锚NI₀/B₀ | 旧比较价 |
|---|---:|---:|---:|---:|---:|---:|
| 腾讯 | 11541.50 | 2359.90 | 57.5% | 90.91 | 20.447082% | 334.40 |
| 网易 | 1602.96 | 322.99 | 40.0% | 32.01 | 20.149598% | 162.80 |
| 快手† | 795.60 | 103.20 | 23.1% | 43.19 | 12.971342% | 20.82 |

**报价是沿用文档标为2026-12-04的比较快照，本轮未验真、未刷新，不是2026-12-06实时现价。** 实际报价观察时刻未知。汇率统一0.85人民币/港元，来源[valuation_fx.yaml](../../engine/data/valuation_fx.yaml)，日期2026-11-12，为研究换算假设，不是当日现汇。B₀/NI₀/S原始观察日未独立核实。腾讯p为未计实物分派的现金回报近似；网易p为40%股息近似，不能恢复为旧44.3%或称已核实现金回购；快手p为旧回报近似。

†快手NI窗口“2026-06”与“2025Q4—2026Q3”、股数43.19与43.26907654/36.41802195冲突继续存在。沿用NI=103.2、S=43.19仅为与前稿一致的条件算术，不能越过正式估值门槛；本次ROE检验没有解决该冲突。

```text
r=7%，f=0.85；年末分配和折现；p恒定、固定股数，无融资/OCI/其他权益变化。
NI_t = rho_t × B_(t−1)；D_t = p × NI_t
B_t = B_(t−1) + NI_t − D_t；RI_t = (rho_t−r) × B_(t−1)
V = B0 + Σ RI_t/(1+r)^t；价格=V/(S×f)；TV_RI=0
独立交叉式：V = Σ D_t/(1+r)^t + B_H/(1+r)^H
A：m=主窗口历史中位数；t=1…N，rho_t=m；j=1…M，rho_(N+j)=r+(m−r)(M−j)/M。
A10/10：N=10,M=10；A15/5：N=15,M=5；H=20。第20年达到7%，之后RI=0。
B原始：rho_t=rho0+b_selected×(t−1)，H=20；不显著或非负斜率按用户规则取0。
B7：明确增加7%终端边界，rho_t=max(r,rho0+b_selected×(t−1))，H=20。
C：rho_t=r+(rho0−r)(10−t)/9，t=1…10；第10年达到7%，之后RI=0。
```

A的10/15年平台均包括第1年，后续10/5个下降步骤各占一年，端点没有重复计年。历史中位数按主样本取25.95%/22.60%/26.30%，没有把腾讯14年中位数28%拿来抬价。

**平均净资产口径不能伪装成期初净资产口径。** A按用户要求将`ROE_AVG`中位数作为未来期初净资产收益率的研究代理，未完成会计分母桥；因此A首年NI分别为2995.01925/362.26896/209.24280，明显不同于给定TTM。若强行假设clean surplus和期初期末简单平均，可推导期初收益率`rho=ROE_AVG/[1−(1−p)×ROE_AVG/2]`，但实际历史权益变动与分配不足以验证该桥，本篇不自动采用。B把ROE_AVG的历史时间斜率移植到旧预测锚也是代理，不是已核实的同口径估计。相关全部结果仅供条件研究。

B原始在腾讯第18年开始预测亏损，第20年ROE=−2.594736%。继续机械用D=p×NI会变成负分配、隐含股东注资，违反本次无新增融资边界；**腾讯B原始20年正式计算拒绝，价格null**，不能截亏损为零或偷偷转亏损模型。B7是另列的、有名称的终端政策情景：历史斜率本身不保证ROE止于7%。腾讯连续交点为预测年12.0883，即从第1年锚起11.0883年；按整年路径第13年取7%，前12年保留正RI。采用B7不是宣称历史数据已识别7%的地板。

网易及快手b_selected=0，B原始与B7数值相同。网易20年无衰减是有限研究参照，第21年仍被政策切换到RI=0；**不是数据证明20年后归零**。快手因样本不足，将斜率设0只能作用户规则的机械情景，不能升级为长期模型。无论哪一档，零RI终值不等于零终端权益：终端账面价值已包含在恒等式中，不能重复加回。

## 5. 价格、起点桥与比较

表内括号为`条件模型价/旧比较价−1`，不是预期收益。三家均有上述口径与日期限制；快手†所有数值另受**样本不足、期间/股数冲突**限制，正式价格始终null。

| 公司 | A10/10：历史中位数 | A15/5：历史中位数 | B7：斜率规则＋7%边界 | C：原10年收敛 | 旧比较价 |
|---|---:|---:|---:|---:|---:|
| 腾讯 | 643.6931（+92.49%） | 763.3652（+128.28%） | 264.7332（−20.83%） | 244.5691（−26.86%） | 334.40 |
| 网易 | 250.2232（+53.70%） | 304.2690（+86.90%） | 292.2537（+79.52%） | 98.4665（−39.52%） | 162.80 |
| 快手†：仅情景 | 162.4662（+680.34%） | 220.3846（+958.52%） | 53.4531（+156.74%） | 28.0408（+34.68%） | 20.82 |

严格不加7%边界的B原始：腾讯**不可计算（负分配违反无融资政策）**；网易292.2537、快手†53.4531。表中腾讯264.7332来自明确的B7，绝不能在JSON或摘要中冒充未加约束的B原始。

为分离“提高ROE起点”和“延长持续期”，把A的m换回同一NI₀/B₀锚，其他规则不变：

| 公司 | 固定起点A10/10 | 固定起点A15/5 | 固定起点C | A中位数−固定起点A10/10 | A中位数−固定起点A15/5 |
|---|---:|---:|---:|---:|---:|
| 腾讯 | 450.0753 | 511.7590 | 244.5691 | +193.6178 | +251.6062 |
| 网易 | 204.7144 | 242.1359 | 98.4665 | +45.5088 | +62.1330 |
| 快手†：仅情景 | 42.8685 | 47.5115 | 28.0408 | +119.5977 | +172.8731 |

快手高价主要依赖把预测ROE从12.97%提升至26.30%，再让76.9%的利润留存多年按该回报复利；不能用3年ROE给这个假设背书。A10/10和A15/5均终止于20年，后者只是更久停留高ROE，所以更贵，并不意味着更符合证据。网易在A15/5与B7之间价格次序改变也来自起点不同，不能把A/B/C视为天然低中高档。

终端账面价值折现占总价值：A10/10分别32.27%/48.52%/67.42%，A15/5为32.76%/49.32%/68.59%，B7为36.43%/51.06%/70.17%，C为54.64%/66.37%/82.26%。B7占比按统一20年展示；腾讯在第13年后零RI，延长这种尾部不改变总价值，但会改变分配现值与终端现值的拆分。所有终端资产可实现性仍未验证。

## 6. 重定建议及适用边界

1. **腾讯：优先历史斜率的B方向，B7为可算的有限研究版本。** 有衰减证据，不宜把未来10/15年先维持高于最近水平的历史中位数作为基准。用−1.212727 pp/年、保留旧盈利锚的B7更贴近观测方向，但不能把估计精确化到“必在第13年达到7%”。C的速度更快却与历史区间相容，保留为对照有理由；无证据断言它一定错误。
2. **网易：B不衰减比默认10年衰减更符合当前点估计。** A的平台方向也与未检出下降相容，但N/M无从统计识别；不选更贵的A15/5。B只是一条20年恒定ROE情景，未检出衰减不等于证实永久超额回报，资本再投资和支付能力未得到本次时间回归验证。
3. **快手：不选定A/B/C为长期基准。** 3年中位数、斜率和100%超额比例均不足以外推10—20年；B零斜率只是按要求列示，不能说“历史证明不衰减”。先解决股数/期间冲突、取得更长有效历史及同口径盈利桥，再讨论正式估值。

因此没有一个被历史数据完整验证的“通用最优方案”。本次选择依据是预先定义的窗口、5%检验规则和已知口径边界，未根据哪个价格更好看选择参数。7%为用户研究门槛，不是从ROE历史估计的均衡收益率；保留它便保留了一项需显式披露的政策假设。

## 7. 机器记录、拒绝与静默兜底检查

以下JSON是文档研究记录，未接入生产或面板；`executable_prices=null`适用于整篇，数值仅为条件情景，不是通过生产数据门槛的正式估值。

```json
{
  "policy":{"name":"roe-persistence","version":"v1","date":"2026-12-06","kind":"explicit_research_assumption","alpha":0.05,"test":"two_sided_OLS_slope","main_window":"2016-2025_available_only","r":0.07,"outer_p":false,"terminal_RI":0,"B_horizon":20},
  "scope":{"document_only":true,"runtime_changed":false,"ui_connected":false,"executable_prices":null},
  "source":{"roe":"user supplied Eastmoney HK ROE_AVG","received_date":"2026-12-06","retrieved_at":null,"published_at":null,"independently_refetched":false,"financial_inputs":"gap_fill_and_model_20261206.md section6","financial_observed_at":null,"quotes":"carried comparison snapshots","quote_date_in_prior_document":"2026-12-04","quote_observed_at_verified":null,"refresh_attempted":false,"fx":0.85,"fx_source":"engine/data/valuation_fx.yaml","fx_date":"2026-11-12","fx_status":"research_assumption_not_spot"},
  "companies":[
    {"name":"腾讯","n":10,"historical_median_pct":25.95,"slope_pp":-1.2127272727,"selected_slope_pp":-1.2127272727,"payout":0.575,"quote":334.4,"A10_10":643.6931,"A15_5":763.3652,"B_raw":null,"B7":264.7332,"C":244.5691,"status":"conditional_proxy_with_terminal_floor"},
    {"name":"网易","n":9,"historical_median_pct":22.6,"slope_pp":-0.01,"selected_slope_pp":0,"payout":0.4,"quote":162.8,"A10_10":250.2232,"A15_5":304.2690,"B_raw":292.2537,"B7":292.2537,"C":98.4665,"status":"conditional_no_detected_decline_not_proof_of_persistence"},
    {"name":"快手","n":3,"historical_median_pct":26.3,"slope_pp":5.95,"selected_slope_pp":0,"payout":0.231,"quote":20.82,"A10_10":162.4662,"A15_5":220.3846,"B_raw":53.4531,"B7":53.4531,"C":28.0408,"status":"insufficient_sample_and_unresolved_input_conflict","official_price":null,"roe2022":null}
  ],
  "disclosures":[
    {"trigger":"nonsignificant_or_nonnegative_slope","original_input":{"网易":-0.01,"快手":5.95},"selected_input":{"slope_pp":0},"status":"explicit_scenario_not_observed_zero","reason":"user_requested_significance_rule","source":"user instruction; roe-persistence v1","source_date":"2026-12-06","visible_message":"未检出下降，按用户规则以不衰减情景估算；快手样本不足，不能选为长期基准","affected_outputs":["B_raw","B7","comparisons"]},
    {"trigger":"unconstrained_tencent_path_reaches_negative_profit","original_input":{"B_raw_roe20":-0.0259473591},"selected_input":{"B_raw_price":null,"separate_B7_floor":0.07},"status":"raw_rejected_separate_policy_scenario","reason":"negative_distribution_would_imply_new_equity_financing","source":"final RI no financing boundary; roe-persistence v1","source_date":"2026-12-06","visible_message":"腾讯原始B拒绝计算；B7另加7%终端边界，仅为政策情景，不是统计识别的下限","affected_outputs":["tencent_B_raw","tencent_B7","recommendation"]},
    {"trigger":"historical_average_equity_vs_forecast_opening_equity","original_input":"annual ROE_AVG median and slope","selected_input":"A uses median as opening return proxy; B transfers slope onto NI0/B0","status":"unreconciled_basis_research_proxy","reason":"requested_historical_ROE_experiment","source":"user ROE_AVG; gap_fill_and_model_20261206.md; roe-persistence v1","source_date":"2026-12-06","observed_at":null,"visible_message":"A按历史中位数代理未来期初净资产回报，B移植历史斜率；口径桥未核实，不能视为正式价格","affected_outputs":["all_A","all_B","ranking"]},
    {"trigger":"kuaishou_short_sample_garbled_value_and_conflict","original_input":{"roe2022_raw":"鈭?2.2","NI_periods":["2026-06","2025Q4-2026Q3"],"share_snapshots":[43.26907654,36.41802195]},"selected_input":{"years":[2023,2024,2025],"roe2022":null,"NI0":103.2,"S":43.19},"status":"insufficient_sample_official_valuation_blocked","reason":"explicit_three_year_scope_and_preserve_comparison_inputs_without_claiming_reconciliation","source":"user instruction; gap_fill_and_model_20261206.md","source_date":"2026-12-06","observed_at":null,"visible_message":"快手仅3年、2022数值待确认，期间与股数冲突未解除；所有价格仅条件情景，正式出价暂停","affected_outputs":["all_kuaishou_statistics","all_kuaishou_prices"]}
  ],
  "boundaries":{"missing_required_input":"reject_no_substitute","unknown_date":"null_not_report_date","nonpositive_excess_roe":"reject_excess_log_fit_no_drop_no_abs","nonnegative_log_slope":"half_life_null_not_negative","sample3":"descriptive_only_no_long_horizon_selection","negative_RI_with_positive_profit":"retain_signed_RI","negative_profit_under_fixed_p_no_financing":"reject_requires_separate_policy","nonpositive_B_S_fx":"reject","p_outside_0_1":"reject","unresolved_scope_conflict":"no_official_price","new_quote_failure":"no_old_quote_as_live","terminal_7pct_and_20y":"policy_not_empirical_estimate"}
}
```

本次新增或调整路径逐项核对：触发条件区分不显著、样本不足、口径冲突与缺值；可见说明、JSON、原因、来源/日期及受影响输出齐全。不把未检出下降写成已观测零斜率；不把平均净资产ROE包装为同口径预测；不隐去B原始拒绝；不以旧正常价格填补失败；不把比较快照当实时价。7%下限及20年截断为政策而非事实，快手正式估值仍停止。生产存量未触及，不能宣称已修复或已验收；面板未接入，UI一致性测试不适用。

## 8. 复算与交付验收

计算证据位于忽略目录[calculate.py](../../.tmp/roe_persistence_20261206/calculate.py)、[calculation.json](../../.tmp/roe_persistence_20261206/calculation.json)；正文保留全部输入、公式、窗口、路径端点和价格，提交本篇即可独立重建，不依赖忽略目录才能理解结果。

`npm.cmd --prefix ../.. run check`、`npm.cmd --prefix ../.. test`、`npm.cmd --prefix ../.. run pack:check`均退出0。Python **1396 passed / 60 warnings**，Node **124 passed / 0 failed / 0 skipped**，与前稿基线一致。未改测试集合、断言或依赖；其他board检查仅证明语法和包完整性，不代表运行/UI验收。

`XBORDER_TEST_PYTHON`指定包内`.venv/Scripts/python.exe`；npm缓存放在本次忽略目录。沿用前稿的4行临时pytest插件，将有效basetemp指向新目录`.tmp/roe_persistence_20261206/pytest-full`，避免既有目录的已知权限清理问题；全量入口仍为`python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`，仅临时目录重定向，不删除旧目录或改权限。

独立矩阵最小二乘复核斜率、R²、标准误差、t检验、区间及半衰期；45位Decimal独立构造路径，用分配现值＋末期账面净资产复核RI。共**842项数值比较、7项无效输入拒绝检查通过**，另检查负RI不截零、7%路径等于账面价值、C追加零RI尾部价格不变、无有限半衰期时null、正文/JSON价格及拒绝状态一致。初次复核中四位小数展示值与全精度结果的比较阈值误用相对容差而失败，已改为四位小数正确的绝对舍入界限0.00005；原始计算结果和报告价格未改。

109个XBorder发行文件逐一与当前HEAD比较一致，仅归一化CRLF/LF；包名、private与发行清单未改。本篇及忽略目录证据不进入发行包；`git diff --check`通过，本地链接可解析。证据：[独立复核脚本](../../.tmp/roe_persistence_20261206/verify.py)、[复核回执](../../.tmp/roe_persistence_20261206/verification.json)、[语法检查](../../.tmp/roe_persistence_20261206/check.log)、[全量测试](../../.tmp/roe_persistence_20261206/test.log)、[打包清单](../../.tmp/roe_persistence_20261206/pack.log)。离线通过只证明指定输入下算术、披露、回归与包装完整性，不能代替实时行情、财务口径及未来经营验收。

实际目录`<repo>/packages/xborder`，分支`main`，基准HEAD=`60307f4dbeff316f24bbc27734a1dcd011618463`。仅新增本报告；生产源码0改动、恢复旧代码0行、删除0行；保留根目录既有`.acl-reports/`。未暂存、commit或push，由用户提交。最终文档158行，忽略目录内手写Python165行，共323行；统计JSON与测试日志为自动生成证据，非生产改动。
