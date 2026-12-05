# 五家互联网公司的股东回报对照：披露股数近似重算
研究日：2026-12-05；返工版本v2。快手01024、百度09888、知乎02390，腾讯00700、网易09999作参照。金额除另注外均为亿元人民币。仅更新本文，不commit。

**按用户授权的HK_SHARES近似口径，FY2025快手的分红加回购约占归母净利23.95%，腾讯51.57%，网易43.30%（回购字段有异常，条件计算）；百度仅已识别回购即占99.05%，知乎亏损，比例不适用。统一截至2026-06-30的TTM，快手约38.51%、腾讯46.06%、网易50.75%（条件计算）；百度、知乎该窗口归母亏损，比例不适用。** 数字的近似、已识别范围和异常标签见表下注释，不能解读为已逐笔核实的完整普通股回报。

## 1. 本次允许的近似、分期与计算规则
- **近似：未核实除净日有权收息股数，未剔除库存股。** 使用2026-12-05抓取的公司概况HK_SHARES，统一近似各次派息股数；字段观察日期未知，并非已取得2025/2026各登记日总股本。快手A/B股类别覆盖仍未核实。按用户本轮授权，取消上一版“缺逐次收息股数就停止近似计算”的限制。
- 每笔分红近似=`HK_SHARES×原币每股股息×除净日人民币/原币汇率÷1亿`，各笔求和。汇率仅作比较折算，不是实际付款汇率；不估计税费，不宣称投资者净到手金额。
- FY2025：2025-01-01至2025-12-31，分红按除净日归年。快手“2025末期”0.69港元在2026-06-29除净，不能纳入FY2025。
- **TTM主表截至2026-06-30：2025-07-01至2026-06-30。** 这是五家均有007008回购明细的共同截止日；利润、分红、回购全部同窗。利润及回购各用`FY2025+2026H1−2025H1`，不是以年化或9月利润替代。
- **保留上一版截至2026-09-30的TTM补充表**（2025-10-01至2026-09-30）。前四家该窗口回购明细仍缺；股份近似授权不能补出缺失回购，不跨窗口拼接。“TTM”后均明确写截止日。
- 回购沿用现金流007008；原数负号表示现金流出，比较表转为支出正数。**现金流出不等于注销股数**，也未证明全部用于母公司普通股、已注销或净减少股份；不计入购买子公司少数股权007013。
- 股东回报近似=分红近似+同期007008现金流出。分母用归母净利004025002；分母≤0时所有利润支付比例标“不适用”，不输出负比例。不使用调整后净利。
- `*` **百度、知乎接口无分红记录：已识别事件的每股分红及金额记0，实际完整分红仍未知。** 带星合计及比例只代表已识别回购小计，不把“未见记录”认定为实际没有派息，也不称完整总回报。单列的仅回购比例可独立阅读。
- `†` **网易按用户指定007008原字段作条件算术，累计额异常尚未消除。** 表中回购、合计及相关比例带†；不是经核实的毛回购支出，不凭此做精确回购强度排名。分红近似及其利润占比不依赖异常回购字段。
- 无有效股数/汇率时停止相应分红计算；无回购期数时合计及总比例保持不可得；不使用库存股补回购、不默认0.85、不替未知观察日期编造时点。上述近似仅用于本文，不改生产模型或UI。

## 2. FY2025五家公司对照
所有分红总额及其下游合计/比例均受上述股数近似影响；金额展示5位小数便于复算，不代表测量精度。
| 公司 | 每股分红（原币） | 分红总额近似 | 回购现金流出 | 合计≈（已识别回报） | 归母净利 | 合计/净利≈ | 仅回购/净利 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 快手 | HKD 0.46 | 15.32518≈ | 29.27000 | 44.59518 | 186.17000 | 23.95% | 15.72% |
| 百度* | 0*（无记录） | 0.00000* | 55.36000 | 55.36000* | 55.89000 | 99.05%* | 99.05% |
| 知乎* | 0*（无记录） | 0.00000* | 1.67060 | 1.67060* | -1.92901 | 不适用 | 不适用 |
| 腾讯 | HKD 4.5 | 377.67493≈ | 781.81000 | 1,159.48493 | 2,248.42000 | 51.57% | 34.77% |
| 网易† | USD 0.60705 | 139.77132≈ | 6.39335† | 146.16467† | 337.59800 | 43.30%† | 1.89%† |

快手、腾讯、网易的**仅分红/归母净利**分别为8.23%、16.80%、41.40%。百度、知乎实际派息率未知，不把表中“已识别0”扩展为实际派息率0。

## 3. TTM至2026-06-30五家公司对照
本表为一致期间的完整字段比较；*是已识别回购小计，†是存在来源异常的条件值。
| 公司 | 每股分红（原币） | 分红总额近似 | 回购现金流出 | 合计≈（已识别回报） | 归母净利 | 合计/净利≈ | 仅回购/净利 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 快手 | HKD 1.15 | 37.10824≈ | 23.60000 | 60.70824 | 157.66000 | 38.51% | 14.97% |
| 百度* | 0*（无记录） | 0.00000* | 16.93000 | 16.93000* | -36.86000 | 不适用 | 不适用 |
| 知乎* | 0*（无记录） | 0.00000* | 1.72841 | 1.72841* | -3.01215 | 不适用 | 不适用 |
| 腾讯 | HKD 5.3 | 417.36321≈ | 667.28000 | 1,084.64321 | 2,355.08000 | 46.06% | 28.33% |
| 网易† | USD 0.604 | 134.09875≈ | 30.89770† | 164.99645† | 325.12395 | 50.75%† | 9.50%† |

快手、腾讯、网易的**仅分红/归母净利**分别为23.54%、17.72%、41.25%。百度本窗口归母净利为`55.89+57.64−150.39=−36.86`亿元；它在截至9月的TTM利润转正，不能为得到正支付率而换用9月分母。

## 4. 最新TTM至2026-09-30：另列，不混用中期回购
| 公司 | 每股分红 | 分红总额近似 | 归母净利 | 仅分红/净利≈ | 同期回购现金流出 | 合计≈ / 合计净利比 / 仅回购净利比 |
|---|---:|---:|---:|---:|---|---|
| 快手 | HKD 0.69 | 21.78306 | 103.17000 | 21.11% | 不可得：缺两年9月明细 | 不可得 / 不可得 / 不可得 |
| 百度* | 0* | 0* | 89.41000 | 实际未知 | 不可得：缺两年9月明细 | 不可得 / 不可得 / 不可得 |
| 知乎* | 0* | 0* | −3.04143 | 不适用 | 不可得：现金流表仅至中期 | 不可得 / 不适用 / 不适用 |
| 腾讯 | HKD 5.30 | 417.36321 | 2,359.87000 | 17.69% | 不可得：缺两年9月明细 | 不可得 / 不可得 / 不可得 |
| 网易† | USD 0.586 | 128.65055 | 322.98941 | 39.83% | 30.99715† | 159.64770† / 49.43%† / 9.60%† |

前四家“不可得”的原因是该窗口回购数据缺失，不再是收息股数不精确。不得把主表6月TTM回购23.60/16.93/1.72841/667.28搬到本表。

## 5. 股数、逐笔派息和汇率证据
| 公司 | HK_SHARES（股） | 来源与观察日期 |
|---|---:|---|
| 快手 | 3,641,802,195 | 东财RPT_HKF10_INFO_ORGPROFILE，2026-12-05抓取；股数观察日期未知，A/B股覆盖未核实 |
| 百度 | 2,211,718,042 | 同接口、同抓取日，观察日期未知 |
| 知乎 | 244,789,786 | 同接口、同抓取日，观察日期未知 |
| 腾讯 | 9,090,558,139 | 同接口、同抓取日，观察日期未知 |
| 网易 | 3,201,266,506 | 同接口、同抓取日，观察日期未知；按普通股每股股息，未叠加ADS股息 |

这些数字是**本次获准的替代股数**，不是已验证历史有权收息股数；后一字段仍为null。未用旧报告快手43.19亿/43.26907654亿股，也未从EPS或股息总额倒推股数。以当前快照近似历史股数，误差可能来自发行、回购、库存股和股份类别，不能断言只会高估或只会低估。

分红来源为东财RPT_HKF10_INFO_DIVIDEND的EX_DIVIDEND_DATE与PLAN_EXPLAIN；记录状态均为“实施分配”。汇率按下表日期分别折算，计算使用JSON中的未舍入值。
| 公司 | 除净日 | 原币每股股息 | 人民币/原币日线close |
|---|---|---:|---:|
| 快手 | 2025-09-09 | HKD 0.46 | 0.914811015 |
| 快手 | 2026-06-29 | HKD 0.69 | 0.866868973 |
| 腾讯 | 2025-05-16 | HKD 4.5 | 0.923241019 |
| 腾讯 | 2026-05-15 | HKD 5.3 | 0.866258979 |
| 网易 | 2025-03-05 | USD 0.24405 | 7.265100002 |
| 网易 | 2025-05-29 | USD 0.135 | 7.203700066 |
| 网易 | 2025-08-27 | USD 0.114 | 7.151999950 |
| 网易 | 2025-12-04 | USD 0.114 | 7.063600063 |
| 网易 | 2026-03-13 | USD 0.232 | 6.868899822 |
| 网易 | 2026-06-04 | USD 0.144 | 6.769199848 |
| 网易 | 2026-09-02 | USD 0.096 | 6.720200062 |

**更正上一版汇率日期错误：** Yahoo返回的exchangeTimezoneName是Europe/London；夏令时日线时间戳常为前一天23:00 UTC，必须先转来源时区再取日期。上一版直接按UTC日历日匹配，使腾讯两次汇率被误判缺失，快手及部分网易事件错用下一日记录。本版腾讯2025-05-16、2026-05-15分别采用0.9232410192489624、0.866258978843689；不是借用前一交易日的价格。上述受影响汇率与分红计算全部按来源日重算。
汇率来源：[HKDCNY=X日线接口](https://query1.finance.yahoo.com/v8/finance/chart/HKDCNY=X)、[USDCNY=X日线接口](https://query1.finance.yahoo.com/v8/finance/chart/USDCNY=X)。沿用上一版2026-12-05T12:23:08.789406Z抓取快照，symbol及currency=CNY已核对；参数interval=1d、period1=1735689600、period2=1796515200。本轮未刷新这两份快照，非实时汇率；没有因网络失败换用旧缓存。
网易FY每股合计0.60705美元、6月TTM0.604美元、9月TTM0.586美元；跨窗口不同，不能直接相加。2026-12-02除净的0.117美元不在上述窗口，付款日2026-12-14也晚于研究日，未称其已付款。未采用接口给出的港元“计算值”。

## 6. 回购与利润桥；异常和库存股的影响
下表回购均为007008现金流出的正数。三期列同时保留，便于检查TTM算式。
| 公司 | FY2025回购 | 2025H1回购 | 2026H1回购 | 6月TTM回购 |
|---|---:|---:|---:|---:|
| 快手 | 29.27 | 18.96 | 13.29 | 23.60 |
| 百度 | 55.36 | 52.38 | 13.95 | 16.93 |
| 知乎 | 1.67060 | 0.72496 | 0.78277 | 1.72841 |
| 腾讯 | 781.81 | 356.47 | 241.94 | 667.28 |
| 网易† | 6.39335 | 6.59164 | 31.09599 | 30.89770† |

网易2025H1→前9月→全年累计流出6.59164→6.23937→6.39335，2026H1→前9月31.09599→30.84317，均出现后一期累计额减少。可能涉及标准化映射、净额或重述，但原因未知。按本轮“沿用007008”要求列出的6月TTM30.89770和9月TTM30.99715，以及合计比例，均只是**带来源冲突标记的条件计算**；“经核实毛回购现金支出”仍为null。没有用库存股余额消除这个冲突。
库存股004030012是权益抵减的时点余额，变动可能含注销、授予/交付、汇率及重分类。快手2024年末−3.41、2025年末−6.02，差−2.61，与FY现金回购−29.27不等；腾讯同期−86.90→−105.74，差−18.84，与现金回购−781.81不等。百度−62.36（2024年末）→−6.98（2026年中）、知乎−1.12057→−3.02491为跨18个月余额，均未作回购代理。

| 归母净利（亿元） | FY2025 | 2025H1 | 2026H1 | TTM至2026-06-30 | TTM至2026-09-30 |
|---|---:|---:|---:|---:|---:|
| 快手 | 186.17000 | 89.00000 | 60.49000 | 157.66000 | 103.17000 |
| 百度 | 55.89000 | 150.39000 | 57.64000 | −36.86000 | 89.41000 |
| 知乎 | −1.92901 | 0.62388 | −0.45926 | −3.01215 | −3.04143 |
| 腾讯 | 2,248.42000 | 1,034.49000 | 1,141.15000 | 2,355.08000 | 2,359.87000 |
| 网易 | 337.59800 | 189.02167 | 176.54762 | 325.12395 | 322.98941 |

净利来自INCOME.004025002，与GMAININDICATOR.HOLDER_PROFITACTUAL核对；不是HOLDER_PROFIT合并利润。9月TTM同样使用FY+当年前9月−上年前9月，输入见JSON。知乎给定约−0.9亿元是2026年前9月累计值，不能称TTM；百度54.57/85.64为FY/9月TTM合并利润，与归母55.89/89.41不同。
旧版现金流007004“已付股息”属于支付日及可能包含少数股东的口径，不拿来覆盖本次按除净日、HK_SHARES计算的近似；因此本版快手FY合计44.59518与旧版两现金流小计47.27不同，腾讯1,159.48493与旧版1,180.88不同。这是指标定义变化，不是把差额隐去。

## 7. 结论：回报支持与快手“41%”的核对
**需要修正笼统的“快手股东回报有限”判断：快手有实质回报，不能被描述为只有账面现金、没有兑现行为。** FY近似合计44.60亿元、占归母23.95%；同窗6月TTM60.71亿元、占38.51%，其中分红23.54%、回购14.97%。这个强度已具有实质意义，虽仍低于腾讯同窗46.06%，也不能自动外推为永久支付承诺或账面现金全额分配。
**但本次不能确认“快手派息率约41%”。** 按授权股数及同窗利润，快手仅分红支付率为FY8.23%、6月TTM23.54%、9月TTM21.11%。38.51%是6月TTM“分红加回购”比例，不是派息率。本次约41%的仅分红比例出现在网易（FY41.40%、6月TTM41.25%），不能错归快手。
一个可复现约41%的算式是`43.19亿股×(0.46+0.69)港元×0.85÷103.17亿元=40.92%`。这只是对该说法的可能来源核对，并未确认用户原算式：它同时使用旧股数、研究汇率，并把6月TTM包含的两次分红除以9月TTM利润；2025-09-09的0.46已落在9月TTM窗口之外。因此不能凭40.92%改写同口径派息率结论。
**腾讯的回报支持最清楚：** FY总比例51.57%、6月TTM46.06%，其中仅回购34.77%/28.33%，分红16.80%/17.72%，两条路径均可见。这是回报行为参照，不是本次已证明其市场估值偏低。
**网易的分红支持突出：** 近似分红约占归母41.40%/41.25%，这部分不依赖回购异常；总比例43.30%/50.75%仅为带†的条件值，不能用后者作精确排名。
**百度有回购支持，不能归为纯账面：** FY仅回购55.36亿元、占归母99.05%；分红接口无记录不影响这条独立证据。6月TTM回购16.93亿元但归母亏损，比例不适用；9月TTM利润转正也不能证明缺失的同期回购。单年高比例可能受利润低位影响，不说明未来仍可维持。
**知乎也有回购，但净现金折价兑现仍主要是待验证命题：** FY1.67060亿元、6月TTM1.72841亿元，两个窗口都亏损，不能算负支付率。它不是零回报；回购金额不能证明经营现金不会被消耗，净亏损也不等于现金烧损。
因此，“低估值有股东回报支持”可用于描述快手、腾讯、网易的分红/回购行为及百度的回购行为；知乎的支持较弱，账面折价能否兑现仍待验证。**没有一家可以因缺精确股数就直接判为只有账面，也没有一家因此被证明一定低估。** 本次不新增风险溢价、beta、波动率、股价预测或未来支付率假设。

## 8. 机器记录、验收与交付范围
来源：[东财分红示例](https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_HKF10_INFO_DIVIDEND&columns=ALL&filter=%28SECUCODE%3D%2201024.HK%22%29&pageSize=500&pageNumber=1)、[东财现金流示例](https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_HKF10_FN_CASHFLOW_PC&columns=ALL&filter=%28SECURITY_CODE%3D%2200700%22%29&pageSize=500&pageNumber=1)。财务、分红、公司概况均沿用上一版2026-12-05抓取的同轮快照；未重新抓取，不宣称是新增实时核验。原始回执位于[既有临时证据目录](../../.tmp/shareholder_return_20261205/)，不提交缓存。本文保留复算输入；动态接口重查可能变化。
JSON金额亿元、比例单位百分数；profit_bridge和repurchase_signed_bridge依次为FY、当前YTD、上年同窗YTD（FY只一项），回购保留原始负号。eligible_shares保持未知，shares为获准近似输入；无分红记录的0是已识别集合之和，dividend_actual_verified仍为null。conditional_source_anomaly与verified毛额的区别适用于网易全部回购下游。
```json
{
  "policy": {"name":"用户授权披露股数近似","version":"v2","date":"2026-12-05","kind":"research_assumption","trigger":"eligible_record_date_shares_missing","original_eligible_shares":null,"replacement":"Eastmoney RPT_HKF10_INFO_ORGPROFILE.HK_SHARES snapshot","retrieved_date":"2026-12-05","share_observation_date":null,"reason":"user_authorized_comparison_using_disclosed_HK_SHARES","visible_message":"近似：未核实除净日有权收息股数，未剔除库存股；使用2026-12-05抓取、观察日期未知的HK_SHARES统一近似各期。","affected_outputs":["dividend_observed_approx","identified_return_approx","dividend_to_profit_pct","return_to_profit_pct"],"scope":"this_document_only_FY2025_TTM06_TTM09","invalidates_previous_share_gate":true},
  "source": {"financial":"Eastmoney F10 structured snapshots retrieved 2026-12-05; same files as v1; no refresh in v2","profit":"RPT_HKF10_FN_INCOME.004025002; crosscheck GMAININDICATOR.HOLDER_PROFITACTUAL","repurchase":"RPT_HKF10_FN_CASHFLOW_PC.007008; signed raw cash outflow; not cancelled shares","dividends":"RPT_HKF10_INFO_DIVIDEND; ex_date allocation","fx":"Yahoo HKDCNY=X and USDCNY=X daily close; retrieved 2026-12-05T12:23:08.789406+00:00","fx_date_rule":"timestamp converted to meta.exchangeTimezoneName Europe/London before date extraction; fixed v1 UTC-date error"},
  "boundaries": {"no_record_dividend":"observed sum=0; actual dividend=null; return is identified subtotal only, not verified complete total","source_anomaly":"09999 raw field retained for user-requested conditional arithmetic; verified_gross_repurchase=null","missing_repurchase":"do not substitute June TTM for September; full return and ratios=null","nonpositive_profit":"all payout ratios=null/not_applicable","missing_shares_or_fx":"refuse impacted dividend calculation","ui_connected":false,"silent_fallback_used":false},
  "companies": [
    {"code":"01024","shares":3641802195,"share_observation_date":null,"eligible_shares":null,"currency":"HKD","events":[{"ex_date":"2025-09-09","dps":0.46,"fx_cny":0.9148110151290894},{"ex_date":"2026-06-29","dps":0.69,"fx_cny":0.8668689727783203}],"dividend_completeness":"events_observed","repurchase_status":"standardized_cf_scope_unverified","periods":[
      {"name":"FY2025","start":"2025-01-01","end":"2025-12-31","dps":0.46,"dividend_observed_approx":15.325179509373562,"dividend_actual_verified":null,"profit_bridge":[186.17],"profit_parent":186.17,"repurchase_signed_bridge":[-29.27],"repurchase_cf":29.27,"identified_return_approx":44.595179509373565,"dividend_to_profit_pct":8.231820115686503,"return_to_profit_pct":23.95400951247439,"repurchase_to_profit_pct":15.722189396787883,"ratio_status":"approximate_shares"},
      {"name":"TTM06","start":"2025-07-01","end":"2026-06-30","dps":1.15,"dividend_observed_approx":37.10824027147979,"dividend_actual_verified":null,"profit_bridge":[186.17,60.49,89],"profit_parent":157.66,"repurchase_signed_bridge":[-29.27,-13.29,-18.96],"repurchase_cf":23.6,"identified_return_approx":60.70824027147979,"dividend_to_profit_pct":23.53687699573753,"return_to_profit_pct":38.50579745749067,"repurchase_to_profit_pct":14.96892046175314,"ratio_status":"approximate_shares"},
      {"name":"TTM09","start":"2025-10-01","end":"2026-09-30","dps":0.69,"dividend_observed_approx":21.783060762106224,"dividend_actual_verified":null,"profit_bridge":[186.17,50.88,133.88],"profit_parent":103.16999999999999,"repurchase_signed_bridge":[-29.27,null,null],"repurchase_cf":null,"identified_return_approx":null,"dividend_to_profit_pct":21.11375473694507,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"missing_repurchase"}
    ]},
    {"code":"09888","shares":2211718042,"share_observation_date":null,"eligible_shares":null,"currency":"HKD","events":[],"dividend_completeness":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","periods":[
      {"name":"FY2025","start":"2025-01-01","end":"2025-12-31","dps":0,"dividend_observed_approx":0,"dividend_actual_verified":null,"profit_bridge":[55.89],"profit_parent":55.89,"repurchase_signed_bridge":[-55.36],"repurchase_cf":55.36,"identified_return_approx":55.36,"dividend_to_profit_pct":null,"return_to_profit_pct":99.05170871354446,"repurchase_to_profit_pct":99.05170871354446,"ratio_status":"observed_only_actual_dividend_unknown"},
      {"name":"TTM06","start":"2025-07-01","end":"2026-06-30","dps":0,"dividend_observed_approx":0,"dividend_actual_verified":null,"profit_bridge":[55.89,57.64,150.39],"profit_parent":-36.859999999999985,"repurchase_signed_bridge":[-55.36,-13.95,-52.38],"repurchase_cf":16.93,"identified_return_approx":16.93,"dividend_to_profit_pct":null,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"not_applicable_nonpositive_profit"},
      {"name":"TTM09","start":"2025-10-01","end":"2026-09-30","dps":0,"dividend_observed_approx":0,"dividend_actual_verified":null,"profit_bridge":[55.89,71.59,38.07],"profit_parent":89.41,"repurchase_signed_bridge":[-55.36,null,null],"repurchase_cf":null,"identified_return_approx":null,"dividend_to_profit_pct":null,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"missing_repurchase"}
    ]},
    {"code":"02390","shares":244789786,"share_observation_date":null,"eligible_shares":null,"currency":"HKD","events":[],"dividend_completeness":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","periods":[
      {"name":"FY2025","start":"2025-01-01","end":"2025-12-31","dps":0,"dividend_observed_approx":0,"dividend_actual_verified":null,"profit_bridge":[-1.92901],"profit_parent":-1.92901,"repurchase_signed_bridge":[-1.6706],"repurchase_cf":1.6706,"identified_return_approx":1.6706,"dividend_to_profit_pct":null,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"not_applicable_nonpositive_profit"},
      {"name":"TTM06","start":"2025-07-01","end":"2026-06-30","dps":0,"dividend_observed_approx":0,"dividend_actual_verified":null,"profit_bridge":[-1.92901,-0.45926,0.62388],"profit_parent":-3.01215,"repurchase_signed_bridge":[-1.6706,-0.78277,-0.72496],"repurchase_cf":1.72841,"identified_return_approx":1.72841,"dividend_to_profit_pct":null,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"not_applicable_nonpositive_profit"},
      {"name":"TTM09","start":"2025-10-01","end":"2026-09-30","dps":0,"dividend_observed_approx":0,"dividend_actual_verified":null,"profit_bridge":[-1.92901,-0.95509,0.15733],"profit_parent":-3.04143,"repurchase_signed_bridge":[-1.6706,null,null],"repurchase_cf":null,"identified_return_approx":null,"dividend_to_profit_pct":null,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"not_applicable_nonpositive_profit"}
    ]},
    {"code":"00700","shares":9090558139,"share_observation_date":null,"eligible_shares":null,"currency":"HKD","events":[{"ex_date":"2025-05-16","dps":4.5,"fx_cny":0.9232410192489624},{"ex_date":"2026-05-15","dps":5.3,"fx_cny":0.866258978843689}],"dividend_completeness":"events_observed","repurchase_status":"standardized_cf_scope_unverified","periods":[
      {"name":"FY2025","start":"2025-01-01","end":"2025-12-31","dps":4.5,"dividend_observed_approx":377.674927280654,"dividend_actual_verified":null,"profit_bridge":[2248.42],"profit_parent":2248.42,"repurchase_signed_bridge":[-781.81],"repurchase_cf":781.81,"identified_return_approx":1159.484927280654,"dividend_to_profit_pct":16.797347794480302,"return_to_profit_pct":51.568876245570394,"repurchase_to_profit_pct":34.7715284510901,"ratio_status":"approximate_shares"},
      {"name":"TTM06","start":"2025-07-01","end":"2026-06-30","dps":5.3,"dividend_observed_approx":417.36321336229423,"dividend_actual_verified":null,"profit_bridge":[2248.42,1141.15,1034.49],"profit_parent":2355.08,"repurchase_signed_bridge":[-781.81,-241.94,-356.47],"repurchase_cf":667.28,"identified_return_approx":1084.6432133622943,"dividend_to_profit_pct":17.721827426766577,"return_to_profit_pct":46.05547214371887,"repurchase_to_profit_pct":28.333644716952293,"ratio_status":"approximate_shares"},
      {"name":"TTM09","start":"2025-10-01","end":"2026-09-30","dps":5.3,"dividend_observed_approx":417.36321336229423,"dividend_actual_verified":null,"profit_bridge":[2248.42,1777.27,1665.82],"profit_parent":2359.87,"repurchase_signed_bridge":[-781.81,null,null],"repurchase_cf":null,"identified_return_approx":null,"dividend_to_profit_pct":17.68585614302035,"return_to_profit_pct":null,"repurchase_to_profit_pct":null,"ratio_status":"missing_repurchase"}
    ]},
    {"code":"09999","shares":3201266506,"share_observation_date":null,"eligible_shares":null,"currency":"USD","events":[{"ex_date":"2025-03-05","dps":0.24405,"fx_cny":7.265100002288818},{"ex_date":"2025-05-29","dps":0.135,"fx_cny":7.203700065612793},{"ex_date":"2025-08-27","dps":0.114,"fx_cny":7.1519999504089355},{"ex_date":"2025-12-04","dps":0.114,"fx_cny":7.063600063323975},{"ex_date":"2026-03-13","dps":0.232,"fx_cny":6.868899822235107},{"ex_date":"2026-06-04","dps":0.144,"fx_cny":6.769199848175049},{"ex_date":"2026-09-02","dps":0.096,"fx_cny":6.720200061798096}],"dividend_completeness":"events_observed","repurchase_status":"conditional_source_anomaly","periods":[
      {"name":"FY2025","start":"2025-01-01","end":"2025-12-31","dps":0.60705,"dividend_observed_approx":139.77131535368036,"dividend_actual_verified":null,"profit_bridge":[337.598],"profit_parent":337.598,"repurchase_signed_bridge":[-6.39335],"repurchase_cf":6.39335,"identified_return_approx":146.16466535368036,"dividend_to_profit_pct":41.401701240433994,"return_to_profit_pct":43.29547726991284,"repurchase_to_profit_pct":1.8937760294788477,"ratio_status":"conditional_source_anomaly"},
      {"name":"TTM06","start":"2025-07-01","end":"2026-06-30","dps":0.604,"dividend_observed_approx":134.098747054438,"dividend_actual_verified":null,"profit_bridge":[337.598,176.54762,189.02167],"profit_parent":325.12395000000004,"repurchase_signed_bridge":[-6.39335,-31.09599,-6.59164],"repurchase_cf":30.8977,"identified_return_approx":164.99644705443802,"dividend_to_profit_pct":41.245422570203765,"return_to_profit_pct":50.74878275022127,"repurchase_to_profit_pct":9.503360180017497,"ratio_status":"conditional_source_anomaly"},
      {"name":"TTM09","start":"2025-10-01","end":"2026-09-30","dps":0.586,"dividend_observed_approx":128.65055037397337,"dividend_actual_verified":null,"profit_bridge":[337.598,260.56985,275.17844],"profit_parent":322.98941,"repurchase_signed_bridge":[-6.39335,-30.84317,-6.23937],"repurchase_cf":30.997149999999998,"identified_return_approx":159.64770037397338,"dividend_to_profit_pct":39.83119767733975,"return_to_profit_pct":49.428153193621235,"repurchase_to_profit_pct":9.596955516281476,"ratio_status":"conditional_source_anomaly"}
    ]}
  ]
}
```
验收覆盖：①正常事件按来源时区匹配汇率；②触发收息股数缺失时采用已披露HK_SHARES，并在表格、结论和JSON标明近似；③无有效股数/当日汇率拒绝金额、缺9月回购拒绝完整合计；④无分红记录区分已识别0与实际未知；⑤非正利润不生成支付比；⑥网易异常不被近似标签掩盖；⑦三窗口单独归集且利润桥一致。UI未接入，本次只核对文档与内嵌JSON，不声称面板验收。
静默兜底检查：历史股数替代已按用户授权公开披露，原始缺口、替代值、来源/日期、原因、影响输出均保留；没有隐去零记录、异常累计额或混合TTM。来源日期未知明确写未知；时区错误已纠正，未以相邻日价格掩盖缺失。结论仅适用于本文，未审计或改造存量模型。
工作目录E:/CodeBases/dsh-plugins/packages/xborder，分支main，HEAD 271b999b814e8b484783f97cbd9e8b7de1196ce1。本轮只更新本文件，原有根目录.acl-reports/保持不动，未暂存/commit/push。

本轮验证：npm run check（由npm test调用）、npm test、npm run pack:check均退出0，Node 124项通过、0失败；Python阶段亦退出0。继续使用包内Python、XBORDER_TEST_PYTHON和上一版已有的临时basetemp插件，没有新增或修改测试代码。26组逐笔事件/期间复算、10行主表数值/比例、3种缺失输入拒绝探针及文档/JSON状态一致性检查通过；修正的汇率逐笔与London日期核对。发行文件109个，名称、private和发行清单未改；文档及缓存不入包。离线通过不等于真实付款、登记股数、网易异常解除或UI验收。
