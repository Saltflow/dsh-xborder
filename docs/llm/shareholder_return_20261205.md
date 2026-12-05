# 五家互联网公司的股东回报：FY2019–FY2025七年窗口
研究日：2026-12-05；版本v3。金额除另注外均为亿元人民币。仅更新本文，不commit。

**腾讯七年现金分红加007008回购近似累计4,013.68265亿元，盈利年累计比例33.44%；网易FY2020–2025六年条件比例66.66%，FY2019回购方向异常，不能给完整七年总比例；百度七年仅回购/归母净利47.99%。快手FY2023–2025三个盈利年已识别回报小计/归母净利26.38%，完整累计比例仍缺证；知乎上市后五年均归母亏损，支付比例不适用。** 不将不同可比年数、仅回购、部分小计和完整合计混排。

## 1. 范围、分组与计算规则
- 窗口固定为FY2019–FY2025，各年1月1日至12月31日；分红按除净日归年，利润和回购用同年全年字段。FY2025/TTM只留作前版对照，不混入七年合计。
- 上市事实按本轮用户核实：腾讯2004、网易2000、百度2005（香港二次上市2021）；快手2021-02、知乎2021-03。百度和网易不从香港上市年重新截断发行人历史。
- **“完整7年”组是上市覆盖分组：腾讯、网易、百度；“仅上市后”组为快手、知乎，FY2021–FY2025五个年度。** 组名不保证所有输入齐全。另列回购可用年数、分红可用年数和合计可比年数。2021为上市所在财年，并非完整上市交易年；年度财务未拆分上市日前后。
- 快手、知乎FY2019–FY2020的公开股本/分红不可得，回购比较不适用；不补零，不纳入A/B。结构化接口能给上市前利润，逐年表仅作背景，不把利润存在当作回报可比。
- **现金分红近似：未核实除净日有权收息股数，未剔除库存股。** 统一使用2026-12-05抓取的HK_SHARES快照，实际股数观察日未知；快手A/B股类别覆盖未核实。当前股数近似历史股数可能双向偏差，不能称历史实际支付总额。
- 单笔现金分红≈`HK_SHARES×原币每股股息×除净日人民币/原币close÷1亿`。逐笔求和，不使用平均汇率，不估计税费，不代表净到手。缺有效股数或当日汇率就停止该项计算。
- 回购为`−现金流007008原值`，仅对原值≤0且实际有记录的年份采用；原值>0不能取绝对值变成回购，缺记录不能写0。**现金流出不代表注销股数**，母公司普通股范围仍未逐笔核实；不用库存股余额或007013代替。
- 归母净利采用INCOME.004025002，不用调整后利润。年度比例=`(分红近似+回购)/当年归母净利`；净利≤0标“不适用”，不输出负支付率。缺任一分子输入则完整年度比例不可得，仍展示独立已知项目。
- **A（全部可比上市年度）**：分别直接加总分红、回购、合计及归母净利，包含亏损年；只报告金额，不以净额利润产生混合盈亏的支付率。
- **B（只用盈利年度）**：先逐公司逐年筛选`归母净利>0`，再同时加总这些年份的分子和分母；比例=`Σ盈利年(分红+回购)/Σ盈利年归母净利`，不是年度比例的平均数。亏损年回报不得留在B分子；无盈利年则B为空、比例不适用，不写0%。
- **缺失不补零**：无分红事件不等于实际分红为零。完整A/B金额或比例只在所需输入齐全时输出；“已识别小计”仅相加有值的项目，并列出覆盖范围，不能充当完整合计。已知部分/B利润只是部分贡献比，不是完整支付率，也不宣称严格下界。
- **†网易条件值**：沿用前版007008来源异常标记；FY2025累计流出H1→9月→全年6.59164→6.23937→6.39335，无法视为已核实毛回购。FY2019原值另为正向流入+0.10638，拒绝回购及总比例；不得用−0.10638抵减分红冒充毛回报。其余年度保留原字段条件算术，不作精确回购排名。
- **现金范围不含实物分派**：腾讯2022-01-20每21股分派1股京东A类股、2023-01-05每10股分派1股美团B类股另列；不把美团“相当于每股18.13港元”混成现金股息。因此本文合计是现金口径，不是含实物分派的全经济回报。

## 2. 逐年表：完整7年组
金额保留5位小数便于复算，不表示精度。“已知”列只用于披露缺口，绝不替代“完整现金合计”。†影响网易回购及其合计/比例，现金分红本身不依赖回购字段。

### 腾讯（00700）
| FY | 现金分红近似 | 007008回购流出 | 完整现金合计≈ | 归母净利 | 当年完整比例 | 独立已知项目/缺口 |
|---|---:|---:|---:|---:|---|---|
| 2019 | 79.62965 | 24.52000 | 104.14965 | 933.10000 | 11.16% | 两项有值 |
| 2020 | 99.73328 | 18.65000 | 118.38328 | 1,598.47000 | 7.41% | 两项有值 |
| 2021 | 120.38968 | 49.97000 | 170.35968 | 2,248.22000 | 7.58% | 两项有值 |
| 2022 | 124.23971 | 321.89000 | 446.12971 | 1,882.43000 | 23.70% | 两项有值 |
| 2023 | 195.85513 | 481.45000 | 677.30513 | 1,152.16000 | 58.79% | 两项有值 |
| 2024 | 280.36028 | 1,057.51000 | 1,337.87028 | 1,940.73000 | 68.94% | 两项有值 |
| 2025 | 377.67493 | 781.81000 | 1,159.48493 | 2,248.42000 | 51.57% | 两项有值 |

### 网易（09999）
| FY | 现金分红近似 | 007008回购流出 | 完整现金合计≈ | 归母净利 | 当年完整比例 | 独立已知项目/缺口 |
|---|---:|---:|---:|---:|---|---|
| 2019 | 88.14691 | 不可得（原值+0.10638流入） | 不可得 | 212.37516 | 不可得 | 仅现金分红；回购方向冲突 |
| 2020 | 40.86200 | 114.90988† | 155.77188† | 120.62754 | 129.13%† | 两项有值；条件计算 |
| 2021 | 33.85656 | 129.10533† | 162.96189† | 168.56842 | 96.67%† | 两项有值；条件计算 |
| 2022 | 65.73155 | 83.28124† | 149.01279† | 203.37600 | 73.27%† | 两项有值；条件计算 |
| 2023 | 80.28375 | 52.34294† | 132.62669† | 294.16552 | 45.09%† | 两项有值；条件计算 |
| 2024 | 112.58833 | 88.30115† | 200.88948† | 296.97609 | 67.65%† | 两项有值；条件计算 |
| 2025 | 139.77132 | 6.39335† | 146.16467† | 337.59800 | 43.30%† | 两项有值；条件计算 |

### 百度（09888）
| FY | 现金分红近似 | 007008回购流出 | 完整现金合计≈ | 归母净利 | 当年完整比例 | 独立已知项目/缺口 |
|---|---:|---:|---:|---:|---|---|
| 2019 | 不可得 | 49.58000 | 不可得 | 20.57000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2020 | 不可得 | 130.54000 | 不可得 | 224.72000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2021 | 不可得 | 75.81000 | 不可得 | 102.26000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2022 | 不可得 | 19.25000 | 不可得 | 75.59000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2023 | 不可得 | 47.64000 | 不可得 | 203.15000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2024 | 不可得 | 63.24000 | 不可得 | 237.60000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2025 | 不可得 | 55.36000 | 不可得 | 55.89000 | 不可得 | 仅回购；分红无记录、实际未知 |
百度独立的仅回购/归母比例：FY2019–FY2025依次为241.03%、58.09%、74.13%、25.47%、23.45%、26.62%、99.05%；这组比例不要求假定分红为0。

## 3. 逐年表：仅上市后组
FY2019–FY2020明确排除；上市年度2021并非完整上市交易年。
### 快手（01024）
| FY | 现金分红近似 | 007008回购流出 | 完整现金合计≈ | 归母净利 | 当年完整比例 | 独立已知项目/缺口 |
|---|---:|---:|---:|---:|---|---|
| 2019 | 不可得（上市前） | 不可得（上市前） | 不可得（上市前） | -196.51534 | 不可比 | 排除A/B；利润仅背景 |
| 2020 | 不可得（上市前） | 不可得（上市前） | 不可得（上市前） | -1,166.35242 | 不可比 | 排除A/B；利润仅背景 |
| 2021 | 不可得 | 不可得 | 不可得 | -780.73643 | 不适用（亏损） | 回购字段缺失；分红无记录、实际未知 |
| 2022 | 不可得 | 不可得 | 不可得 | -136.90000 | 不适用（亏损） | 回购字段缺失；分红无记录、实际未知 |
| 2023 | 不可得 | 13.00000 | 不可得 | 63.96000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2024 | 不可得 | 48.84000 | 不可得 | 153.35000 | 不可得 | 仅回购；分红无记录、实际未知 |
| 2025 | 15.32518 | 29.27000 | 44.59518 | 186.17000 | 23.95% | 两项有值 |

### 知乎（02390）
| FY | 现金分红近似 | 007008回购流出 | 完整现金合计≈ | 归母净利 | 当年完整比例 | 独立已知项目/缺口 |
|---|---:|---:|---:|---:|---|---|
| 2019 | 不可得（上市前） | 不可得（上市前） | 不可得（上市前） | -14.31001 | 不可比 | 排除A/B；利润仅背景 |
| 2020 | 不可得（上市前） | 不可得（上市前） | 不可得（上市前） | -11.98284 | 不可比 | 排除A/B；利润仅背景 |
| 2021 | 不可得 | 不可得 | 不可得 | -14.69465 | 不适用（亏损） | 回购字段缺失；分红无记录、实际未知 |
| 2022 | 不可得 | 1.27962 | 不可得 | -15.81157 | 不适用（亏损） | 仅回购；分红无记录、实际未知 |
| 2023 | 不可得 | 3.69569 | 不可得 | -8.43641 | 不适用（亏损） | 仅回购；分红无记录、实际未知 |
| 2024 | 不可得 | 4.00707 | 不可得 | -1.71802 | 不适用（亏损） | 仅回购；分红无记录、实际未知 |
| 2025 | 不可得 | 1.67060 | 不可得 | -1.92901 | 不适用（亏损） | 仅回购；分红无记录、实际未知 |

## 4. A/B累计与分组统计
“上市覆盖/合计可比”分别为纳入年度数/两项现金输入均有值的年度数；网易的可比仍是†条件口径。组名“完整7年”不是资料齐全承诺。

### A：全部上市年度金额直接相加（含亏损年）
| 分组 | 公司 | 上市覆盖/合计可比年数 | 已知分红和（覆盖年数） | 已知回购和（覆盖年数） | 已识别小计 | 完整现金合计 | 全部年度归母净利和 |
|---|---|---|---:|---:|---:|---:|---:|
| 完整7年 | 腾讯 | 7/7 | 1,277.88265（7） | 2,735.80000（7） | 4,013.68265 | 4,013.68265 | 12,003.53000 |
| 完整7年 | 网易† | 7/6 | 561.24042（7） | 474.33389（6） | 1,035.57431† | 不可得 | 1,633.68673 |
| 完整7年 | 百度 | 7/0 | 不可得（0） | 441.42000（7） | 441.42000 | 不可得 | 919.78000 |
| 仅上市后 | 快手 | 5/1 | 15.32518（1） | 91.11000（3） | 106.43518 | 不可得 | -514.15643 |
| 仅上市后 | 知乎 | 5/0 | 不可得（0） | 10.65298（4） | 10.65298 | 不可得 | -42.58966 |

### B：只用归母净利为正的年度
“已知部分/B利润”仍缺分子的公司不得称完整累计支付率。亏损年已知回购不会进入本表；知乎B空集用“不适用”。
| 分组 | 公司 | 盈利年数/合计可比 | 盈利年份 | 已知分红和 | 已知回购和 | 已识别小计 | 正利润和 | 完整现金合计 | 完整合计/正利润 | 已知部分/正利润 |
|---|---|---|---|---:|---:|---:|---:|---:|---|---|
| 完整7年 | 腾讯 | 7/7 | 2019、2020、2021、2022、2023、2024、2025 | 1,277.88265 | 2,735.80000 | 4,013.68265 | 12,003.53000 | 4,013.68265 | 33.44% | 33.44% |
| 完整7年 | 网易† | 7/6 | 2019、2020、2021、2022、2023、2024、2025 | 561.24042 | 474.33389 | 1,035.57431† | 1,633.68673 | 不可得 | 不可得 | 63.39%† |
| 完整7年 | 百度 | 7/0 | 2019、2020、2021、2022、2023、2024、2025 | 不可得 | 441.42000 | 441.42000 | 919.78000 | 不可得 | 不可得 | 47.99% |
| 仅上市后 | 快手 | 3/1 | 2023、2024、2025 | 15.32518 | 91.11000 | 106.43518 | 403.48000 | 不可得 | 不可得 | 26.38% |
| 仅上市后 | 知乎 | 0/0 | 无 | 不可得 | 不可得 | 不可得 | 不可得 | 不适用 | 不适用 | 不适用 |

网易FY2020–FY2025六年两项输入齐全的条件合计947.42740亿元、同六年归母净利1,421.31157亿元，比值66.66%†；这是**六年子窗口**，不是七年B。七年现金分红单项561.24042亿元/七年归母净利1,633.68673亿元=34.35%，不受007008异常影响。
百度B的47.99%是七年仅回购比；快手B的26.38%只计FY2023–FY2025已知回购91.11和FY2025已知分红15.32518，FY2023–FY2024分红仍未知。两者均不把缺失分红记0。

### 亏损年份单列
| 公司 | 上市后亏损年 | 归母净利合计 | 这些年份已知回报 | 对B的处理 |
|---|---|---:|---|---|
| 腾讯、网易、百度 | 无 | 不适用（空集） | 不适用 | 七年全部盈利 |
| 快手 | FY2021、FY2022 | -917.63643 | 不可得；两年回购字段及分红均缺 | 两年分子、分母同时排除 |
| 知乎 | FY2021–FY2025 | -42.58966 | 仅FY2022–FY2025回购10.65298；FY2021及分红未知 | 全部排除；B无盈利年份 |

### 组级汇总（不合并排名）
| 分组 | 公司数 | A上市公司年 / 合计可比公司年 | A已识别小计 | A归母净利和 | B盈利公司年 | B已识别小计 | B正利润和 | 完整组级A/B合计及B比例 |
|---|---:|---|---:|---:|---:|---:|---:|---|
| 完整7年组 | 3 | 21 / 13（含网易6年†） | 5,490.67696† | 14,556.99673 | 21 | 5,490.67696† | 14,556.99673 | 不可得：网易2019回购及百度分红缺口 |
| 仅上市后组 | 2 | 10 / 1 | 117.08816 | -556.74609 | 3 | 106.43518 | 403.48000 | 不可得：多年度回购/分红缺口 |

公司年用于覆盖统计，不是独立公司数或可互换的观察期。两组均未用缺失输入补零，未计算混合排名。

## 5. 七年结论与上一版FY2025/TTM的关系
- **持续现金分红：腾讯、网易都有七个年份的现金分红事件。** 腾讯现金分红逐年增加，七年现金合计比例33.44%低于FY2025的51.57%及截至2026-06-30的TTM46.06%；这反映后期回购增强，不与单年结果冲突。腾讯还有未计入本文金额的京东、美团实物分派。
- **回购明显集中于若干年份：腾讯FY2022–FY2025占七年回购额96.60%，FY2024最高；持续派息并不等于七年回购强度均匀。** 百度七年均有回购，FY2020最高130.54亿元，FY2020–FY2021合计占七年46.75%。FY2025仅回购比99.05%高于七年47.99%，与该年利润较低有关，不能外推成长期全额支付。
- **网易持续分红，并非FY2025突然开始回报。** FY2019现金分红含特别股息；FY2020–FY2021的007008流出条件值较突出，FY2025仅6.39335亿元，但原字段异常未解除，不能把条件序列当作已核实的回购趋势。六年条件比例66.66%与FY2025的43.30%†、截至2026-06-30的TTM50.75%†可以并存；七年完整比例暂不可得。
- **快手是近年已见回报，不能推称上市后一直同强度。** FY2023–FY2025连续有回购，FY2024最高48.84亿元，FY2025有现金分红15.32518亿元；FY2021–FY2022输入缺失不能说未回报。三个盈利年已知部分贡献26.38%，与FY2025完整近似23.95%、截至2026-06-30的TTM38.51%不冲突。A净亏损为-514.15643，不生成负支付率；B不得混入早年亏损。
- **知乎不能归为“从未回报”。** FY2022–FY2025有回购，已知累计10.65298亿元，FY2024最高4.00707亿元；上市后五年均归母亏损，年度和B支付率不适用。FY2025回购1.67060、截至2026-06-30的TTM1.72841与此前结论一致，不能把回购存在推成未来现金兑现保证。
- **五家公司中没有一家可由本次证据判定“从未回报”。** 百度、知乎分红接口无记录只能写实际分红未知；缺失不是零回报。七年窗口修正的是持续性与集中度判断，没有推翻“快手/百度/知乎已有回购或分红证据”，也没有证明任何公司必然低估。

前版截至2026-06-30的TTM按`FY2025+2026H1−2025H1`计算，保留对照：快手60.70824/157.66=38.51%；腾讯1,084.64321/2,355.08=46.06%；网易164.99645/325.12395=50.75%†；百度仅回购16.93、归母-36.86，知乎仅回购1.72841、归母-3.01215，亏损比例不适用。上述金额来源仍为前版快照，未在本轮刷新TTM输入。
前版截至2026-09-30的TTM仍有前四家同期回购缺口，不能搬用6月TTM。快手“派息率约41%”仍不成立：FY2025仅现金分红比8.23%、6月TTM23.54%、9月TTM21.11%；混用旧股数、0.85汇率及不同TTM窗口得到的40.92%不沿用。

## 6. 股数、来源与复算输入

| 公司 | HK_SHARES（股） | 股数观察日 |
|---|---:|---|
| 腾讯 | 9,090,558,139 | 未知；2026-12-05抓取，非历史登记日股数 |
| 网易 | 3,201,266,506 | 未知；2026-12-05抓取，非历史登记日股数 |
| 百度 | 2,211,718,042 | 未知；2026-12-05抓取，非历史登记日股数 |
| 快手 | 3,641,802,195 | 未知；2026-12-05抓取，非历史登记日股数 |
| 知乎 | 244,789,786 | 未知；2026-12-05抓取，非历史登记日股数 |

财务新取[东财现金流007008接口](https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_HKF10_FN_CASHFLOW_PC&columns=ALL&filter=%28SECURITY_CODE%3D%2200700%22%29%28STD_ITEM_CODE%3D%22007008%22%29&pageSize=500&pageNumber=1)及[归母净利004025002接口](https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_HKF10_FN_INCOME&columns=ALL&filter=%28SECURITY_CODE%3D%2200700%22%29%28STD_ITEM_CODE%3D%22004025002%22%29&pageSize=500&pageNumber=1)，过滤2019-01-01至2025-12-31、读取12月31日全年数据，10个请求均1页，无漏页。不是回放当年可见版本，不声称无后续重述。
[东财现金分红接口](https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_HKF10_INFO_DIVIDEND&columns=ALL&filter=%28SECUCODE%3D%2209999.HK%22%29&pageSize=500&pageNumber=1)与公司概况沿用2026-12-05前版快照。网易该接口只到2020-06，不能据此判2019或2020一季度没分红：补用[Yahoo NTES历史事件](https://query1.finance.yahoo.com/v8/finance/chart/NTES?period1=1546300800&period2=1735689600&interval=1d&events=div%2Csplits)的2019四笔及2020-03-12一笔，未重复叠加ADS与普通股分红。
[网易ADS换算公告（2020-09-18）](https://ir.netease.com/news-releases/news-release-details/netease-announces-ads-ratio-change)说明ADS从1:25改为1:5，普通股不变。Yahoo早期金额已按拆分后ADS调整，除5得到普通股DPS；与发行人原ADS金额除25一致：2019为0.48、0.69、1.04、7.59美元，2020-03为1.02美元。分别核对[2019Q1派息段](https://ir.netease.com/node/11691)、[2019Q3派息段](https://ir.netease.com/news-releases/news-release-details/netease-reports-third-quarter-2019-unaudited-financial-results)、[2019Q4派息段](https://ir.netease.com/news-releases/news-release-details/netease-reports-fourth-quarter-and-fiscal-year-2019-unaudited)。仅核对这些事件/换算，不新增整套报告研究链。
汇率为[HKDCNY=X](https://query1.finance.yahoo.com/v8/finance/chart/HKDCNY=X?period1=1546300800&period2=1735689600&interval=1d)、[USDCNY=X](https://query1.finance.yahoo.com/v8/finance/chart/USDCNY=X?period1=1546300800&period2=1735689600&interval=1d)当日close。2019–2024本轮补取；USDCNY=X请求返回symbol=CNY=X，已按longName=USD/CNY及currency=CNY确认是同一汇率别名，并非换用另一币对。2025沿用前版2026-12-05T12:23:08.789406Z快照；两类均非实时汇率。时间戳先转Europe/London再取日期，NTES除息事件用America/New_York；所有36笔现金事件均有同日汇率，不借相邻日。香港上市后网易沿用香港除净日，之前使用ADS除息日，市场日期差别明确披露。
原始回执及计算临时证据位于[既有临时目录](../../.tmp/shareholder_return_20261205/)，不纳入发行/提交。下方JSON保留全部35个年度、36笔现金事件、原始带符号回购、缺口及A/B；金额亿元、比例百分数，日期是报告期/事件日，抓取日期另记。机器记录与表格均无历史收息股数实测值。

## 7. 机器记录与验收
```json
{
  "policy":{"name":"用户授权HK_SHARES历史现金分红近似","version":"v3","date":"2026-12-05","kind":"research_assumption","trigger":"historical_eligible_shares_missing","original_eligible_shares":null,"replacement_field":"RPT_HKF10_INFO_ORGPROFILE.HK_SHARES","replacement_retrieved_date":"2026-12-05","share_observation_date":null,"reason":"user_authorized_7year_comparison","visible_message":"近似：未核实除净日有权收息股数，未剔除库存股；使用当前HK_SHARES快照近似历史各期。","affected_outputs":["dividend","return_total","known_subtotal","ratio_pct","A","B"],"scope":"this_document_only_FY2019_FY2025","ui_connected":false},
  "rules":{"A":"sum all eligible listing fiscal years, including losses; no payout ratio","B":"filter profit>0 before summing both numerator and denominator","null":"unavailable, never zero-filled","empty_B":"not_applicable, no zero percent","positive_007008":"reject gross repurchase and full total; retain raw signed input","no_dividend_records":"actual_unknown, not zero","netease_status":"all repurchase downstream conditional_source_anomaly; FY2019 inflow rejected","known_subtotal":"sum only available components; incomplete scope disclosed; not complete total","in_kind":"excluded from CASH scope; separately disclosed","missing_fx_or_shares":"refuse dividend and complete total","fallback_reason":"only disclosed HK_SHARES historical proxy; no model, period or FX replacement","input_dates":"financial year-end and event ex_date; fetched timestamps separate"},
  "source":{"financial":"Eastmoney structured fields 007008 and 004025002; date filter 2019-01-01..2025-12-31; choose annual Dec31","dividend":"Eastmoney cached full event history retrieved 2026-12-05; supplement NTES five pre-HK events via Yahoo","profile":"Eastmoney HK_SHARES retrieved 2026-12-05; observation date unknown","fx_date_rule":"Europe/London local date; NTES events America/New_York","fx_alias":{"requested":"USDCNY=X","returned":"CNY=X","longName":"USD/CNY","currency":"CNY","status":"source_alias_verified"},"supplemental_snapshots":{"HKDCNY_X_7y.json":"2026-12-05T13:52:19.588713+00:00","USDCNY_X_7y.json":"2026-12-05T13:52:19.445060+00:00","NTES_7y.json":"2026-12-05T13:52:19.681702+00:00"},"fx_2025_snapshot_retrieved_at":"2026-12-05T12:23:08.789406Z","cache_refresh_failed":false,"known_subtotal_is_complete":false},
  "companies":[
    {"code":"00700","name":"腾讯","group":"完整7年","shares":9090558139,"eligible_shares":null,"share_observation_date":null,
     "financial_retrieved_at":{"007008":"2026-12-05T13:52:04.425018+00:00","004025002":"2026-12-05T13:52:04.031095+00:00"},"in_kind_excluded":[{"date":"2023-01-05","text":"特殊说明:每10股分派1股美团B类普通股股份(相当于每股派18.13港元)"},{"date":"2022-01-20","text":"特殊说明:每21股腾讯股份分派1股京东集团A类普通股股份"}],
     "events":[
      {"ex_date":"2019-05-17","dps":1.0,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.8759599924087524,"dividend_approx":79.62965238429763},
      {"ex_date":"2020-05-15","dps":1.2,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.9142569899559021,"dividend_approx":99.7332758541752},
      {"ex_date":"2021-05-24","dps":1.6,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.8277109861373901,"dividend_approx":120.38967746833549},
      {"ex_date":"2022-05-20","dps":1.6,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.8541809916496277,"dividend_approx":124.23971145311384},
      {"ex_date":"2023-05-19","dps":2.4,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.897704005241394,"dividend_approx":195.85513083024128},
      {"ex_date":"2024-05-17","dps":3.4,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.9070829749107361,"dividend_approx":280.3602776909862},
      {"ex_date":"2025-05-16","dps":4.5,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.9232410192489624,"dividend_approx":377.674927280654}
     ],"rows":[
      {"year":2019,"eligible":true,"dividend":79.62965238429763,"repurchase_raw":-24.52,"repurchase":24.52,"return_total":104.14965238429762,"known_subtotal":104.14965238429762,"profit":933.1,"ratio_pct":11.161681747325863,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"},
      {"year":2020,"eligible":true,"dividend":99.7332758541752,"repurchase_raw":-18.65,"repurchase":18.65,"return_total":118.3832758541752,"known_subtotal":118.3832758541752,"profit":1598.47,"ratio_pct":7.406036763541086,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"},
      {"year":2021,"eligible":true,"dividend":120.38967746833549,"repurchase_raw":-49.97,"repurchase":49.97,"return_total":170.3596774683355,"known_subtotal":170.3596774683355,"profit":2248.22,"ratio_pct":7.5775358936552255,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"},
      {"year":2022,"eligible":true,"dividend":124.23971145311384,"repurchase_raw":-321.89,"repurchase":321.89,"return_total":446.1297114531138,"known_subtotal":446.1297114531138,"profit":1882.43,"ratio_pct":23.69967071567675,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"},
      {"year":2023,"eligible":true,"dividend":195.85513083024128,"repurchase_raw":-481.45,"repurchase":481.45,"return_total":677.3051308302413,"known_subtotal":677.3051308302413,"profit":1152.16,"ratio_pct":58.785683484085645,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"},
      {"year":2024,"eligible":true,"dividend":280.3602776909862,"repurchase_raw":-1057.51,"repurchase":1057.51,"return_total":1337.8702776909863,"known_subtotal":1337.8702776909863,"profit":1940.73,"ratio_pct":68.93644544532143,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"},
      {"year":2025,"eligible":true,"dividend":377.674927280654,"repurchase_raw":-781.81,"repurchase":781.81,"return_total":1159.484927280654,"known_subtotal":1159.484927280654,"profit":2248.42,"ratio_pct":51.568876245570394,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"}
     ],"A":{"years":[2019,2020,2021,2022,2023,2024,2025],"n":7,"dividend_years":[2019,2020,2021,2022,2023,2024,2025],"repurchase_years":[2019,2020,2021,2022,2023,2024,2025],"complete_years":[2019,2020,2021,2022,2023,2024,2025],"dividend_known":1277.8826529618036,"repurchase_known":2735.7999999999997,"known_subtotal":4013.682652961804,"profit":12003.53,"return_total":4013.682652961804,"ratio_pct":null,"ratio_status":"not_reported_A_includes_loss_years"},"B":{"years":[2019,2020,2021,2022,2023,2024,2025],"n":7,"dividend_years":[2019,2020,2021,2022,2023,2024,2025],"repurchase_years":[2019,2020,2021,2022,2023,2024,2025],"complete_years":[2019,2020,2021,2022,2023,2024,2025],"dividend_known":1277.8826529618036,"repurchase_known":2735.7999999999997,"known_subtotal":4013.682652961804,"profit":12003.53,"return_total":4013.682652961804,"ratio_pct":33.437519237772584},"loss":{"years":[],"n":0,"dividend_years":[],"repurchase_years":[],"complete_years":[],"dividend_known":null,"repurchase_known":null,"known_subtotal":null,"profit":null,"return_total":null,"ratio_pct":null}},
    {"code":"09999","name":"网易","group":"完整7年","shares":3201266506,"eligible_shares":null,"share_observation_date":null,
     "financial_retrieved_at":{"007008":"2026-12-05T13:52:04.253879+00:00","004025002":"2026-12-05T13:52:04.233872+00:00"},"in_kind_excluded":[],
     "events":[
      {"ex_date":"2019-03-07","dps":0.019200000000000002,"currency":"USD","source":"Yahoo NTES adjusted ADS /5; issuer original ADS /25 crosscheck","ads_adjusted_dps":0.096,"fx_cny":6.710899829864502,"dividend_approx":4.124808739289535},
      {"ex_date":"2019-05-30","dps":0.027600000000000003,"currency":"USD","source":"Yahoo NTES adjusted ADS /5; issuer original ADS /25 crosscheck","ads_adjusted_dps":0.138,"fx_cny":6.913400173187256,"dividend_approx":6.108331651091714},
      {"ex_date":"2019-08-22","dps":0.0416,"currency":"USD","source":"Yahoo NTES adjusted ADS /5; issuer original ADS /25 crosscheck","ads_adjusted_dps":0.208,"fx_cny":7.062399864196777,"dividend_approx":9.40518764108855},
      {"ex_date":"2019-12-05","dps":0.3036,"currency":"USD","source":"Yahoo NTES adjusted ADS /5; issuer original ADS /25 crosscheck","ads_adjusted_dps":1.518,"fx_cny":7.048900127410889,"dividend_approx":68.50857832981154},
      {"ex_date":"2020-03-12","dps":0.040799999999999996,"currency":"USD","source":"Yahoo NTES adjusted ADS /5; issuer original ADS /25 crosscheck","ads_adjusted_dps":0.204,"fx_cny":6.95959997177124,"dividend_approx":9.090049988194245},
      {"ex_date":"2020-06-11","dps":0.0464,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.059999942779541,"dividend_approx":10.486836786020477},
      {"ex_date":"2020-08-27","dps":0.0594,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.884900093078613,"dividend_approx":13.091997638686536},
      {"ex_date":"2020-12-03","dps":0.039,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.562399864196777,"dividend_approx":8.193116444850515},
      {"ex_date":"2021-03-11","dps":0.012,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.504899978637695,"dividend_approx":2.4988702111791565},
      {"ex_date":"2021-06-02","dps":0.06,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.38070011138916,"dividend_approx":12.255792930852351},
      {"ex_date":"2021-09-13","dps":0.048,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.443399906158447,"dividend_approx":9.90097934608732},
      {"ex_date":"2021-11-30","dps":0.045,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.38700008392334,"dividend_approx":9.200920249117338},
      {"ex_date":"2022-03-10","dps":0.081,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.3165998458862305,"dividend_approx":16.379106809936687},
      {"ex_date":"2022-06-07","dps":0.0644,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.652900218963623,"dividend_approx":13.715723075341034},
      {"ex_date":"2022-08-31","dps":0.072,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.910799980163574,"dividend_approx":15.928785004437442},
      {"ex_date":"2022-12-01","dps":0.087,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.076200008392334,"dividend_approx":19.707937806662265},
      {"ex_date":"2023-03-08","dps":0.054,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":6.961400032043457,"dividend_approx":12.034060249021945},
      {"ex_date":"2023-06-08","dps":0.093,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.128799915313721,"dividend_approx":21.22370520908859},
      {"ex_date":"2023-09-07","dps":0.105,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.315899848937988,"dividend_approx":24.591152405038425},
      {"ex_date":"2023-11-30","dps":0.099,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.07889986038208,"dividend_approx":22.43483057214554},
      {"ex_date":"2024-03-13","dps":0.21597,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.181000232696533,"dividend_approx":49.64782184428342},
      {"ex_date":"2024-06-05","dps":0.099,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.242000102996826,"dividend_approx":22.95173664251057},
      {"ex_date":"2024-09-05","dps":0.087,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.1118998527526855,"dividend_approx":19.807365509599844},
      {"ex_date":"2024-11-28","dps":0.087,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.246200084686279,"dividend_approx":20.181405335386074},
      {"ex_date":"2025-03-05","dps":0.24405,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.265100002288818,"dividend_approx":56.759980732815265},
      {"ex_date":"2025-05-29","dps":0.135,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.203700065612793,"dividend_approx":31.132301048076922},
      {"ex_date":"2025-08-27","dps":0.114,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.1519999504089355,"dividend_approx":26.100821997059878},
      {"ex_date":"2025-12-04","dps":0.114,"currency":"USD","source":"Eastmoney dividend","status":"实施分配","fx_cny":7.063600063323975,"dividend_approx":25.77821157572831}
     ],"rows":[
      {"year":2019,"eligible":true,"dividend":88.14690636128134,"repurchase_raw":0.10638,"repurchase":null,"return_total":null,"known_subtotal":88.14690636128134,"profit":212.37516,"ratio_pct":null,"dividend_status":"approximate_HK_SHARES","repurchase_status":"positive_inflow_rejected","ratio_status":"missing_component"},
      {"year":2020,"eligible":true,"dividend":40.862000857751774,"repurchase_raw":-114.90988,"repurchase":114.90988,"return_total":155.77188085775177,"known_subtotal":155.77188085775177,"profit":120.62754,"ratio_pct":129.13459136922776,"dividend_status":"approximate_HK_SHARES","repurchase_status":"conditional_source_anomaly","ratio_status":"conditional_source_anomaly"},
      {"year":2021,"eligible":true,"dividend":33.85656273723617,"repurchase_raw":-129.10533,"repurchase":129.10533,"return_total":162.96189273723618,"known_subtotal":162.96189273723618,"profit":168.56842,"ratio_pct":96.67403463663963,"dividend_status":"approximate_HK_SHARES","repurchase_status":"conditional_source_anomaly","ratio_status":"conditional_source_anomaly"},
      {"year":2022,"eligible":true,"dividend":65.73155269637743,"repurchase_raw":-83.28124,"repurchase":83.28124,"return_total":149.01279269637743,"known_subtotal":149.01279269637743,"profit":203.376,"ratio_pct":73.2696054088867,"dividend_status":"approximate_HK_SHARES","repurchase_status":"conditional_source_anomaly","ratio_status":"conditional_source_anomaly"},
      {"year":2023,"eligible":true,"dividend":80.2837484352945,"repurchase_raw":-52.34294,"repurchase":52.34294,"return_total":132.6266884352945,"known_subtotal":132.6266884352945,"profit":294.16552,"ratio_pct":45.085735552995644,"dividend_status":"approximate_HK_SHARES","repurchase_status":"conditional_source_anomaly","ratio_status":"conditional_source_anomaly"},
      {"year":2024,"eligible":true,"dividend":112.5883293317799,"repurchase_raw":-88.30115,"repurchase":88.30115,"return_total":200.8894793317799,"known_subtotal":200.8894793317799,"profit":296.97609,"ratio_pct":67.64500109479518,"dividend_status":"approximate_HK_SHARES","repurchase_status":"conditional_source_anomaly","ratio_status":"conditional_source_anomaly"},
      {"year":2025,"eligible":true,"dividend":139.77131535368036,"repurchase_raw":-6.39335,"repurchase":6.39335,"return_total":146.16466535368036,"known_subtotal":146.16466535368036,"profit":337.598,"ratio_pct":43.29547726991284,"dividend_status":"approximate_HK_SHARES","repurchase_status":"conditional_source_anomaly","ratio_status":"conditional_source_anomaly"}
     ],"A":{"years":[2019,2020,2021,2022,2023,2024,2025],"n":7,"dividend_years":[2019,2020,2021,2022,2023,2024,2025],"repurchase_years":[2020,2021,2022,2023,2024,2025],"complete_years":[2020,2021,2022,2023,2024,2025],"dividend_known":561.2404157734015,"repurchase_known":474.33389,"known_subtotal":1035.5743057734014,"profit":1633.6867300000001,"return_total":null,"ratio_pct":null,"ratio_status":"not_reported_A_includes_loss_years"},"B":{"years":[2019,2020,2021,2022,2023,2024,2025],"n":7,"dividend_years":[2019,2020,2021,2022,2023,2024,2025],"repurchase_years":[2020,2021,2022,2023,2024,2025],"complete_years":[2020,2021,2022,2023,2024,2025],"dividend_known":561.2404157734015,"repurchase_known":474.33389,"known_subtotal":1035.5743057734014,"profit":1633.6867300000001,"return_total":null,"ratio_pct":null},"loss":{"years":[],"n":0,"dividend_years":[],"repurchase_years":[],"complete_years":[],"dividend_known":null,"repurchase_known":null,"known_subtotal":null,"profit":null,"return_total":null,"ratio_pct":null}},
    {"code":"09888","name":"百度","group":"完整7年","shares":2211718042,"eligible_shares":null,"share_observation_date":null,
     "financial_retrieved_at":{"007008":"2026-12-05T13:52:04.258859+00:00","004025002":"2026-12-05T13:52:04.401455+00:00"},"in_kind_excluded":[],
     "events":[
     ],"rows":[
      {"year":2019,"eligible":true,"dividend":null,"repurchase_raw":-49.58,"repurchase":49.58,"return_total":null,"known_subtotal":49.58,"profit":20.57,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2020,"eligible":true,"dividend":null,"repurchase_raw":-130.54,"repurchase":130.54,"return_total":null,"known_subtotal":130.54,"profit":224.72,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2021,"eligible":true,"dividend":null,"repurchase_raw":-75.81,"repurchase":75.81,"return_total":null,"known_subtotal":75.81,"profit":102.26,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2022,"eligible":true,"dividend":null,"repurchase_raw":-19.25,"repurchase":19.25,"return_total":null,"known_subtotal":19.25,"profit":75.59,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2023,"eligible":true,"dividend":null,"repurchase_raw":-47.64,"repurchase":47.64,"return_total":null,"known_subtotal":47.64,"profit":203.15,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2024,"eligible":true,"dividend":null,"repurchase_raw":-63.24,"repurchase":63.24,"return_total":null,"known_subtotal":63.24,"profit":237.6,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2025,"eligible":true,"dividend":null,"repurchase_raw":-55.36,"repurchase":55.36,"return_total":null,"known_subtotal":55.36,"profit":55.89,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"}
     ],"A":{"years":[2019,2020,2021,2022,2023,2024,2025],"n":7,"dividend_years":[],"repurchase_years":[2019,2020,2021,2022,2023,2024,2025],"complete_years":[],"dividend_known":null,"repurchase_known":441.42,"known_subtotal":441.42,"profit":919.78,"return_total":null,"ratio_pct":null,"ratio_status":"not_reported_A_includes_loss_years"},"B":{"years":[2019,2020,2021,2022,2023,2024,2025],"n":7,"dividend_years":[],"repurchase_years":[2019,2020,2021,2022,2023,2024,2025],"complete_years":[],"dividend_known":null,"repurchase_known":441.42,"known_subtotal":441.42,"profit":919.78,"return_total":null,"ratio_pct":null},"loss":{"years":[],"n":0,"dividend_years":[],"repurchase_years":[],"complete_years":[],"dividend_known":null,"repurchase_known":null,"known_subtotal":null,"profit":null,"return_total":null,"ratio_pct":null}},
    {"code":"01024","name":"快手","group":"仅上市后","shares":3641802195,"eligible_shares":null,"share_observation_date":null,
     "financial_retrieved_at":{"007008":"2026-12-05T13:52:05.378981+00:00","004025002":"2026-12-05T13:52:04.815186+00:00"},"in_kind_excluded":[],
     "events":[
      {"ex_date":"2025-09-09","dps":0.46,"currency":"HKD","source":"Eastmoney dividend","status":"实施分配","fx_cny":0.9148110151290894,"dividend_approx":15.325179509373562}
     ],"rows":[
      {"year":2019,"eligible":false,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-196.51534,"ratio_pct":null,"dividend_status":"prelisting_unavailable","repurchase_status":"prelisting_unavailable","ratio_status":"prelisting_unavailable"},
      {"year":2020,"eligible":false,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-1166.35242,"ratio_pct":null,"dividend_status":"prelisting_unavailable","repurchase_status":"prelisting_unavailable","ratio_status":"prelisting_unavailable"},
      {"year":2021,"eligible":true,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-780.73643,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"missing_field","ratio_status":"nonpositive_profit"},
      {"year":2022,"eligible":true,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-136.9,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"missing_field","ratio_status":"nonpositive_profit"},
      {"year":2023,"eligible":true,"dividend":null,"repurchase_raw":-13.0,"repurchase":13.0,"return_total":null,"known_subtotal":13.0,"profit":63.96,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2024,"eligible":true,"dividend":null,"repurchase_raw":-48.84,"repurchase":48.84,"return_total":null,"known_subtotal":48.84,"profit":153.35,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"missing_component"},
      {"year":2025,"eligible":true,"dividend":15.325179509373562,"repurchase_raw":-29.27,"repurchase":29.27,"return_total":44.595179509373565,"known_subtotal":44.595179509373565,"profit":186.17,"ratio_pct":23.95400951247439,"dividend_status":"approximate_HK_SHARES","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"approximate_HK_SHARES"}
     ],"A":{"years":[2021,2022,2023,2024,2025],"n":5,"dividend_years":[2025],"repurchase_years":[2023,2024,2025],"complete_years":[2025],"dividend_known":15.325179509373562,"repurchase_known":91.11,"known_subtotal":106.43517950937357,"profit":-514.1564300000001,"return_total":null,"ratio_pct":null,"ratio_status":"not_reported_A_includes_loss_years"},"B":{"years":[2023,2024,2025],"n":3,"dividend_years":[2025],"repurchase_years":[2023,2024,2025],"complete_years":[2025],"dividend_known":15.325179509373562,"repurchase_known":91.11,"known_subtotal":106.43517950937357,"profit":403.47999999999996,"return_total":null,"ratio_pct":null},"loss":{"years":[2021,2022],"n":2,"dividend_years":[],"repurchase_years":[],"complete_years":[],"dividend_known":null,"repurchase_known":null,"known_subtotal":null,"profit":-917.63643,"return_total":null,"ratio_pct":null}},
    {"code":"02390","name":"知乎","group":"仅上市后","shares":244789786,"eligible_shares":null,"share_observation_date":null,
     "financial_retrieved_at":{"007008":"2026-12-05T13:52:05.139608+00:00","004025002":"2026-12-05T13:52:04.893824+00:00"},"in_kind_excluded":[],
     "events":[
     ],"rows":[
      {"year":2019,"eligible":false,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-14.31001,"ratio_pct":null,"dividend_status":"prelisting_unavailable","repurchase_status":"prelisting_unavailable","ratio_status":"prelisting_unavailable"},
      {"year":2020,"eligible":false,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-11.98284,"ratio_pct":null,"dividend_status":"prelisting_unavailable","repurchase_status":"prelisting_unavailable","ratio_status":"prelisting_unavailable"},
      {"year":2021,"eligible":true,"dividend":null,"repurchase_raw":null,"repurchase":null,"return_total":null,"known_subtotal":null,"profit":-14.69465,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"missing_field","ratio_status":"nonpositive_profit"},
      {"year":2022,"eligible":true,"dividend":null,"repurchase_raw":-1.27962,"repurchase":1.27962,"return_total":null,"known_subtotal":1.27962,"profit":-15.81157,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"nonpositive_profit"},
      {"year":2023,"eligible":true,"dividend":null,"repurchase_raw":-3.69569,"repurchase":3.69569,"return_total":null,"known_subtotal":3.69569,"profit":-8.43641,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"nonpositive_profit"},
      {"year":2024,"eligible":true,"dividend":null,"repurchase_raw":-4.00707,"repurchase":4.00707,"return_total":null,"known_subtotal":4.00707,"profit":-1.71802,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"nonpositive_profit"},
      {"year":2025,"eligible":true,"dividend":null,"repurchase_raw":-1.6706,"repurchase":1.6706,"return_total":null,"known_subtotal":1.6706,"profit":-1.92901,"ratio_pct":null,"dividend_status":"no_records_actual_unknown","repurchase_status":"standardized_cf_scope_unverified","ratio_status":"nonpositive_profit"}
     ],"A":{"years":[2021,2022,2023,2024,2025],"n":5,"dividend_years":[],"repurchase_years":[2022,2023,2024,2025],"complete_years":[],"dividend_known":null,"repurchase_known":10.65298,"known_subtotal":10.65298,"profit":-42.58966,"return_total":null,"ratio_pct":null,"ratio_status":"not_reported_A_includes_loss_years"},"B":{"years":[],"n":0,"dividend_years":[],"repurchase_years":[],"complete_years":[],"dividend_known":null,"repurchase_known":null,"known_subtotal":null,"profit":null,"return_total":null,"ratio_pct":null},"loss":{"years":[2021,2022,2023,2024,2025],"n":5,"dividend_years":[],"repurchase_years":[2022,2023,2024,2025],"complete_years":[],"dividend_known":null,"repurchase_known":10.65298,"known_subtotal":10.65298,"profit":-42.58966,"return_total":null,"ratio_pct":null}}
  ]
}
```

验收边界：正常事件逐笔DPS×股数×同日FX复算；HK_SHARES触发、原输入未知、政策日期及影响输出同步披露；缺失分红/回购、正向007008、无有效股数/FX均拒绝对应完整合计；亏损年B分子分母同时剔除；空B无比例；上市前不进入A/B；†贯穿表格、结论与JSON。没有连接面板，本次不声称UI验收。
静默兜底检查：本次文档链路未把无记录补零、未取正向流入的绝对值、未跨期借回购或汇率、未将实物分派计为现金。前版“无分红记录的0*”改为不可得，独立回购仍展示；网易既有异常仍未解决，新增2019方向冲突亦未被隐去。本文不修改生产模型，不宣称存量实现已通过审计。
工作目录E:/CodeBases/dsh-plugins/packages/xborder，分支main，基准HEAD c3f4fdc3145bbdeb906f47d567287669cfee7176。仅此文档为交付修改；既有根目录.acl-reports/保留，未暂存、commit或push。
本轮验证：npm run check（由npm test执行）、npm test及npm run pack:check均通过，实际使用npm.cmd入口。Python 1,396项通过（原日志保留60条warnings），Node 124项通过、0失败；继续使用包内Python、XBORDER_TEST_PYTHON及既有pytest_local临时basetemp插件，不改测试文件。独立核对35个年度原字段、36笔事件的同日FX与股数乘积、15组A/B/亏损汇总、35行可见年度表及JSON，缺失/正向流入/上市前/非正利润边界通过；美元汇率返回别名已核对并披露。发行109文件，名称、private、发行清单不变，文档及临时证据不入包；git diff --check通过。以上不代表历史收息股数、实际付款、网易异常解除或UI运行验收。
