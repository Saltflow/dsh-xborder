/**
 * xborder — Client half.
 *
 * Registers a sidebar entry and a full-page panel.  The panel asks the Host
 * route for a research run, then renders the verdict, hurdle prices, scenarios
 * and the complete Markdown report.
 */
window.__ModuleLoader__.load({
  id: 'dsh-xborder',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useCallback, useEffect, useMemo, useRef, useState } = React

    const MODULE_NAME = 'xborder-client'
    const PANEL_ID = 'xborder'
    const RESEARCH_PATH = '/xborder/research'
    const AUTH_PATH = '/xborder/auth'
    const CACHED_PATH = '/xborder/cached'
    const EXAMPLES = [
      { symbol: '601088', zh: '中国神华', en: 'China Shenhua' },
      { symbol: '600036', zh: '招商银行', en: 'China Merchants Bank' },
      { symbol: '600519', zh: '贵州茅台', en: 'Kweichow Moutai' },
    ]

    const DICT = {
      zh: {
        coverageGrade: '覆盖评级 {grade}', referenceGrade: '参考估值 {grade}（非完整内在价值）', ungraded: '未评级',
        coverageDate: '证据日期 {date}', quoteDate: '报价日期 {date}', coverageBasis: '估值依据 · {basis}',
        coverageLimits: '适用限制', coverageGaps: '缺项 · {gaps}', coverageEvidence: '来源与口径',
        weightCoverage: '披露权重 {weight}%', verifiedWeight: '计价权重 {weight}%',
        referenceRange: '参考区间（{unit}）', scenarioRange: '情景估值（{unit}）',
        navOnly:'不估值，仅净值参考', navGrade:'净值参考 · 资料评级 {grade}', navOfficial:'官方净值',
        navArchive:'历史净值复核', navShock:'金价 {change}%', navMissing:'净值参考资料缺失或冲突，已暂停展示。',
        navQuote:'基金收盘 {price} 元/份。金价 ±5% 为敏感性假设，不预测长期金价。',
        navPremium:'折溢价 {premium}%', navSpot:'Au99.99 {spot} 元/克',
        navLimit:'使用基金披露的官方单位净值，未独立复算持仓与负债。',
        noTradingAdvice: '仅供研究，不构成交易建议。', rangeUnavailable: '评级或三档数据不足，已暂停展示区间。',
        range_low: '低档', range_base: '中档', range_high: '高档',
        fund_sensitivity: '敏感性门槛', fund_buy: '买入门槛', fund_sell: '卖出门槛',
        fundHolding: '{date} 前十持仓覆盖率 {weight}%，未覆盖 {rest}% 按零贡献处理。按费后盈利零增长估算，保留亏损，不放大持仓权重。',
        fundCost: '年管理费 {management}%，托管费 {custody}%，每份合计 {fee} 元。持仓日外汇局中间价为每 100 港元 {fx} 元，仅核对市值。人民币 EPS 不重复换汇。',
        fundTrust: '{date} 每单位 NAV {nav} SGD，除分派后 {exNav}，按最新单位数折算退出基准 {anchor} SGD。持仓覆盖率不适用。利息覆盖倍数 {icr} 倍，压力下 {stressed} 倍。',
        fundCase: '利率压力 +{shock} bp · 净退出 {exit}% · 分派率 {yield}%',
        fundFixed: '固定中档经营假设的门槛（{unit}）',
        fundBasis: '利率压力 +{shock} bp，每年末分派 {dpu} SGD，零增长，第 3 年按退出基准的 {exit}% 退出。仅改变折现率。',
        fundRisk: '浮息压力不含合营借款，退出折让含交易摩擦。管理人最新公告列表变动即暂停重核。',
        ref_sensitivity: '参考敏感性门槛', ref_buy: '参考买入门槛', ref_sell: '参考卖出门槛',
        refUnpriced: '未计价权重 {weight}%，按零贡献处理，不放大已计价部分。',
        refPolicy: '{policy}，按盈利不增长估算。',
        lifecycle_distributions: '按项目可租面积分摊，逐季折现至各项目到期',
        lifeIncome: '四季可分配 {annual} 元/份，按季末分派 90%、零增长估算。共 {count} 期，至 {end}。{rows} 行未分类调整保留原桥净额。',
        lifeQuote: '观测报价 {price} 元/份，仅核对分派率，未核验可成交性。',
        lifeBackup: 'A08 · 主源不可用，改用 Yahoo',
        lifeRejected: 'A01 · 缓存已拒用，不参与分派率或估值',
        lifeNoReject: 'A01 · 本次无拒用缓存记录',
        stiCash: '近一年实派 {ttm}，分派上限 {cap}，取低值 {net} SGD/份。跟踪损耗 {drag}%，不重复扣费。',
        stiLimits: '{policy}，按分派零增长估算。缺七年 {indicators}，分派可能减少或停止。',
        stiSource: 'SGX 除息日与每份实派（SGD） {payments}。STI 股息率观察日 {yieldDate}，基金跟踪期末 {trackingEnd}。',
        partial_holdings: '部分持仓穿透', official_nav: '官方单位净值', sti_distribution: 'STI 股息率与基金分派',
        specialized: '专用模型', existing_proxy: '财务代理', etf_index: '指数估值', etf_holdings: '持仓穿透',
        sg_reit_dpu_nav: '单位分派与资产净值', lifecycle: '生命周期', five_year: '五年退出',
        reitOverview: '基金概览', reitMetrics: '核心指标', reitTermTable: '期限三档',
        reitResidualTable: '残值敏感性', reitHurdleTable: 'Hurdle 价格', reitCash: '分派与现金流',
        reitEditor: '假设编辑器', reitEvidence: '缺口与来源', reitAdvanced: '高级：快照',
        reitContract: '合同期参照', reitBaseline: '基准期限', reitWeighted: '项目加权', reitStress: '最早到期压力',
        reitHorizon: '终点', reitPath: '口径 / 情景', reitPayments: '笔数', reitDistributionTotal: '期间分派（元/份）',
        reitExitTotal: '退出回款（元/份）', reitPeriod: '期间', reitBasis: '口径与说明',
        reitNoData: '资料缺失或不足，未计算；参见原因与缺口。', reitNoGaps: '未列出额外缺口。',
        reitTermChart: '期限 × 门槛对应价', reitResidualChart: '残值敏感性', reitIrrChart: '生命周期 IRR',
        reitUnit: '元/份（CNY）', reitDisclosed: '披露', reitMeets: '当前满足价格门槛（仍受证据条件约束）',
        reitNotMeets: '当前不满足价格门槛', reitNoValuation: '不可估值', reitObtained: '已取得资料',
        reitPeriodCount: '财务期间', reitDistributionCount: '分派记录', reitSourceCount: '来源链接',
        reitContractText: '基金合同条款（原文）', reitTermDates: '已披露期限', reitMetricNotes: '指标口径与完整说明',
        reitPriceShort: '{rate}% 价', reitDistributionShort: '分派（元/份）', reitExitShort: '退出（元/份）',
        reitGrowthMetric: '现金增长率', reitBaselineGrowth: '基准现金增长率', reitQuarterTrend: '季报趋势',
        reitAdoptTrend: '采用季报趋势（{rate}）', reitTrendSample: '{n} 个环比，{confidence}',
        reitTrendWarning: '样本 {n} < 4，仅作实验假设，不建议作为基准；自动采用门槛不变。',
        reitTrendApplied: '已采用', reitTrendNotApplied: '未采用', reitTrendInsufficient: '样本不足',
        reitTrendManual: '季报趋势（用户手动采用）', reitGrowthDefault: '默认', reitGrowthUser: '用户',
        reitTrendImport: '已导入其他快照，请先重算后再采用该快照的季报趋势。',
        reitVendorText: '以下为来源收录文本；不代表原始合同已核实。', reitPaidBasis: '按披露实派，不倍乘',
        reitAvailableBasis: '可供分配金额口径', reitForwardBasis: '未来现金流预测', reitDcfBasis: '现金流折现',
        reitExchange: '交易所', reitFounded: '成立日', reitContractTerm: '存续期', reitShares: '份额 / 时点',
        reitLatest: '最近一次公告分派', reitAnnounced: '公告日', reitRecord: '登记日', reitExDate: '场内除息日',
        reitPaidDate: '场内发放日', reitStatus: '状态', reitPerUnit: '每份金额（元）',
        reitQuarters: '最近四个已披露完整季度', reitDpu: '每份可供分配（元）', reitAnnualCash: '年度现金流摘要（元/份）',
        reitPayout: '支付比例（%）', reitGrowth: '现金增长率（%）', reitExitRate: '退出折现率（%）',
        reitResidualInput: '残值敏感性基数（元/份）', reitBuyFee: '买入费率（%）', reitSellFee: '卖出费率（%）',
        reitBuyFixed: '固定买入费（元/份）', reitSellFixed: '固定卖出费（元/份）',
        reitResidualHelp: '残值基数仅改变敏感性三档，不改变基准估值；留空使用官方评估值（若有）。',
        reitPending: '假设已修改或快照已导入；展示仍为上次计算结果。', reitInvalid: '请输入有效数字并检查取值范围。',
        reitImportInvalid: '不是有效的 REIT 计算快照。', reitReset: '恢复本次计算假设', reitSource: '来源',
        reitAppraisal: '官方评估值', reitObservedDate: '评估时点', reitAssetValue: '资产评估总额（元）',
        reitReference: '敏感性基数（元/份）', reitCashBasis: '经常性现金口径', reitUnadjusted: '调整前年化（元/份）',
        reitAdjusted: '调整后年化（元/份）', reitDifference: '调整差额（元/份）', reitGrowthEvidence: '增长估计',
        reitSample: '有效样本数', reitConfidence: '置信度', reitDisclosure: '假设口径', reitProjects: '项目 / 权利摘要',
        reitOtherSensitivity: '其他敏感性', reitYear: '年份', reitWorking: '重算中…', reitImported: '已载入快照',
        reit: 'REIT', reitConditional: 'conditional · 条件估算', reitUnavailable: '拒绝估值',
        reitPaid: '历史实派率', reitAvailable: '年化可供分配率', reitForward: '未来12个月预测分派率',
        reitLife: '生命周期 IRR', reitFive: '五年出售份额 IRR', reitHurdle: '{rate}% 对应价（元/份）',
        reitCurrent: '现价（元/份）', reitEstimated: '估计', reitObserved: '观察值',
        reitVersionMismatch: 'REIT 数据版本不匹配或字段缺失，请重启 DSH 后重新研究。',
        reitShort: '不足12个月，观察区间实派', reitSnapshot: 'REIT 快照 JSON',
        reitRecalculate: '重算', reitExport: '导出快照', reitImport: '导入快照',
        reitFailed: 'REIT 重算失败', reitTerms: '成立日 / 存续期 / 份额',
        navLabel: '跨市场投研',
        title: '跨市场投研',
        subtitle: '输入证券代码，查看跨市场经营数据、估值区间与覆盖评级。',
        inputLabel: '证券代码',
        placeholder: '601088 / 600036 / D05.SI / 8306.T',
        run: '开始研究',
        refresh: '刷新数据',
        running: '正在拉取数据并估值…',
        examples: '快速开始',
        cachedTitle: '已研究 · 缓存有效',
        cachedEmpty: '还没有研究记录',
        cachedValid: '缓存有效',
        cachedStale: '缓存已过期',
        cachedAge: '{n} 分钟前',
        cachedHours: '{n} 小时前',
        industryTitle: '行业经营指标',
        driverTitle: '业务驱动模型',
        driverCross: '驱动 / generic {buy} 买入价',
        driverStep: '盈利链环节',
        driverBeamTitle: '情景价值轨迹（现价 → 未来）',
        driverBeamNote: '按各情景现金流模型折算的每股价值；阴影为悲观—乐观区间，不是价格预测',
        driverDcfTitle: '逐期折现 DCF beam',
        driverDcfNote: '按所示现金流口径及终值模型逐期折现；灰线为历史股价，右侧为情景外推',
        dcfAtHurdle: '{buy} DCF',
        dcfAtCurrent: '现价隐含',
        dcfValueAxis: '每股 DCF 价值',
        driverPath: '路径',
        driverScenarioDriver: '关键驱动',
        dcfStart: '起点',
        dcfEnd: '预测期末剩余价值',
        historyPrice: '历史股价',
        historyForecast: '历史 | 预测',
        crossScenario: '交叉情景',
        driverCurrent: '现价',
        financialCurrency: '财报币种',
        low: '悲观',
        base: '基准',
        high: '乐观',
        lookback: '回看',
        years: '年',
        overrides: '手工覆盖',
        industryTier2: '行业关键项',
        industryMissing: '该行业关键指标暂未形成可用序列。',
        transactionAnchors: '上市前/交易锚点',
        year: '期间',
        target: '目标公司',
        peerMedian: '同行中位数',
        median: '中位数',
        trimmedMean: '去极值均值',
        metric: '指标',
        latest: '最新',
        coverage: '覆盖',
        nuclearProjects: '核电机组项目表',
        project: '项目',
        unit: '机组',
        capacity: '装机',
        status: '状态',
        commercialDate: '投产',
        tariff: '电价/性质',
        loadFactor: '负载因子',
        prev: '上一页',
        next: '下一页',
        operating: '在运',
        construction: '在建',
        approved: '核准',
        current: '当前价',
        buyDps: '{buy} 股息现值',
        sellDps: '{sell} 股息现值',
        buyPriceLabel: '{buy} 买入价',
        sellPriceLabel: '{sell} 卖出价',
        irr: '当前价隐含折现率',
        proxyRate: '企业现金流代理；非股东回报率',
        verdictBuy: '满足 {buy} hurdle，处于可买区',
        verdictHold: '仅满足 {sell}，不满足 {buy}',
        verdictSell: '不满足 {sell} hurdle',
        drop: '需下跌 {n}% 才到 {buy} 买入价',
        margin: '低于 {buy} 买入价 {n}%（安全边际）',
        scenarios: '三情景折现价格',
        scenario: '情景',
        buy: '{buy} 买入',
        sell: '{sell} 卖出',
        sensitivity: '{sensitivity} 价格',
        peers: '同行',
        exportPdf: '导出 PDF',
        peerComparison: '同行对比与行业位置',
        peerEmpty: '没有符合当前市场筛选的同行；请切换到“全部”或检查行业数据。',
        peerIndustry: '行业竞争力',
        peerRelative: '相对估值',
        peerRevenue: '收入CAGR',
        peerRoe: '平均ROE',
        peerPe: '当前PE',
        peerPb: '当前PB',
        peerTsr: 'TSR',
        peerTarget: '目标公司',
        peerMedian: '同行中位',
        peerAbove: '高于',
        peerBelow: '低于',
        peerPremium: '溢价',
        peerDiscount: '折价',
        peerScopeHint: '同行市场只影响同行表/散点；情景与时间范围只影响预测图。',
        assumptions: '基准假设',
        growthQuality: '增长质量',
        growthWarning: '增长质量警告',
        growth7y: '历史收入 CAGR',
        growth2y: '近2年收入CAGR',
        growthTtm: '最新报告期同比',
        growthBase: '基准增长',
        growthLow: '悲观增长',
        growthHigh: '乐观增长',
        growthTrendBreak: '趋势断裂',
        growthConfidence: '数据置信度',
        growthEpsBridge: 'EPS桥',
        growthEvents: '并购/事件',
        growthRevenue: '收入',
        cacheStale: '部分行情/财务数据已过期，请点“刷新数据”后重新判断。',
        cacheRefreshFailed: '刷新失败，当前显示的是旧缓存；不要据此下单。',
        growthYes: '是',
        growthNo: '否',
        report: '完整 Markdown 报告',
        reportHint: '包含同行表、历史归因、终值交叉检验、风险和数据来源。',
        downloadReport: '下载 Markdown',
        asOf: '数据截至 {date}',
        currency: '财报币种 {currency}',
        empty: '输入一个公司代码，或点击上面的示例。',
        emptyHint: '研究进程首次运行需要抓取公开数据，通常 20–60 秒；之后会走本地缓存。',
        failed: '研究失败',
        retry: '重试',
        reload: '重载页面',
        engineMissing: 'Host 端找不到 xborder 研究引擎，请检查插件配置 engineDir。',
        disclaimer: '模型输出，不构成投资建议。',
        assumptionRevenue: '收入增速',
        assumptionMargin: '净利率',
        assumptionPayout: '派息率',
        assumptionPe: '终值PE',
        assumptionRoe: 'ROE',
        assumptionPb: '终值PB',
        assumptionFcf: 'FCF转化率',
        unit: 'x',
        chartPriceTitle: '股价 vs 历史估值中枢 vs hurdle 价格',
        chartPriceQuestion: '当前价在历史和模型 hurdle 之间处于什么位置？',
        chartPriceNote: '历史股价为年末收盘；中枢为滚动5年{multiple}中位数×当年每股指标；hurdle 为当前基准情景。',
        historyPrice: '历史股价',
        centralMissing: '历史估值中枢缺少可用数据。',
        centralPrice: '滚动{multiple}中枢',
        hurdleBand: '{sell}–{sensitivity} 区间',
        chartRoeTitle: 'ROE：历史与未来预测',
        chartFcfTitle: '自由现金流：历史与未来预测',
        chartEpsTitle: 'EPS：历史与未来预测',
        chartForecastQuestion: '模型是假设均值回归，还是景气延续？',
        chartForecastNote: '实线为年报实际值；虚线为模型预测，不是公司指引。竖线左侧为历史，右侧为预测。',
        actual: '历史实际',
        bear: '悲观',
        bull: '乐观',
        chartBvpsTitle: 'BVPS 与每股股息：历史 + 预测',
        chartBvpsQuestion: '预测期总回报如何由 BVPS 增长、分红和永续增长构成？',
        chartBvpsNote: 'BVPS/DPS 均为每股口径；实线历史、虚线预测；预测路径随情景切换。',
        base: '基准',
        tsrBvps: 'BVPS增长',
        tsrEps: 'EPS增长',
        tsrDividend: '股息',
        tsrPb: 'PB变化',
        tsrPe: 'PE变化',
        tsrResidual: '残差',
        tsrTotal: 'TSR',
        chartTsrTitle: '历史股东回报拆解',
        chartTsrQuestion: '过去涨，是靠企业赚钱，还是靠市场给更高倍数？',
        chartTsrNote: '瀑布图为加法近似；残差为交互与四舍五入。下表对比目标公司与同行。',
        company: '公司',
        chartPeerTitle: '同行横比：增长 vs 估值',
        chartPeerQuestion: '目标公司的溢价/折价能否由增长和 ROE 解释？',
        chartPeerNote: '横轴为历史增长，纵轴为当前估值；点大小=平均ROE，颜色=市场。',
        peerXBvps: '历史 BVPS CAGR',
        peerXEps: '历史 EPS CAGR',
        peerYPb: '当前 PB',
        peerYPe: '当前 PE',
        all: '全部',
        chartPeerTrajectoryTitle: '同行历史轨迹：{metric}指数',
        chartPeerTrajectoryQuestion: '同行是持续增长，还是只有一年高增长？',
        chartPeerTrajectoryNote: '首年=100；目标公司为粗线，其他为同行；不同财年按各自年份对齐。',
        peerTrajectoryEmpty: '当前市场筛选下没有足够同行轨迹。',
        lower: '低',
        higher: '高',
        chartSection: '估值依据：从历史、预测到敏感性',
        chartSectionHint: '每张图回答一个估值问题；实线=历史，虚线=预测，橙框=基准假设。',
        chartValueTitle: '三情景现值 vs 现价',
        chartValueQuestion: '按当前折现率，三情景分别值多少？',
        chartValueNote: '现价是市场参照，不是目标价；不同口径不画买卖区间。',
        chartValueKindEquity: '每股股权价值',
        chartValueKindDividend: '每股分配现值',
        chartValueKindEtf: '每份可分配利润的折现值',
        chartValueKindMixed: '情景口径不一致，不能直接比较',
        chartRateLabel: '折现率',
        chartValueDefaultMissing: '基准情景在默认折现率下没有可用现值，请切换已算档位。',
        chartOperatingTitle: '经营路径：历史与预测',
        chartOperatingQuestion: '收入、利润或分配是怎样走到预测值的？',
        chartOperatingNote: '历史与预测分线；口径不可比时不连成一条曲线。',
        chartMetric: '指标',
        chartHistoryOnly: '仅历史（该指标没有预测值）',
        chartForecastOnly: '仅预测（历史口径不可比）',
        chartCompositionTitle: '价值构成',
        chartCompositionQuestion: '基准情景的价值由哪些业务分项组成？',
        chartCompositionNote: '分项来自 Python 模型；合计与主估值对不上时只提示差额，不伪造“其他”。',
        chartCompositionTotal: '分项合计',
        chartCompositionMismatch: '分项合计与主估值差 {amount}；请以报告表格为准。',
        chartCompositionUnavailable: '该模型没有可加的业务分项，本图不显示。',
        chartNoData: '此结果没有图表数据；请重新研究或刷新结果。',
        chartUnavailable: '暂不可用：{reason}',
        chartPriceRef: '现价',
        chartSelectRate: '选择已算折现率',
        chartSelectMetric: '选择指标',
        controlScenario: '预测情景',
        controlLines: '预测线',
        controlTime: '时间范围',
        controlMarket: '同行市场',
        allScenarios: '三情景',
        selectedScenario: '仅选中',
        withForecast: '含预测',
        historyOnly: '仅历史',
        impliedTitle: '当前价隐含的关键假设',
        impliedGrowth: '预测期收入增速',
        impliedExit: '终值倍数',
        finiteBasis: '显式期 30 年、终值 0、期后账面不计；买卖判断仅基于这30年股息。',
        finiteEnd: '显式期 30 年、终值 0、期后账面不计；DCF末点为最后一次派息后的剩余现金流现值0。',
        impliedRoe: '正常化ROE',
        impliedNone: '超出模型合理区间',
        verdictUnavailable: '未估值（行业模型不可用）',
        valuationUnavailable:
          '未估值：行业模型不可用，已停止估值，未用通用模型替代；不输出买入价/卖出价/IRR。',
        valuationUnavailableReason: '原因：{reason}',
        driverUnavailable: '业务驱动模型不可用',
        paramsTitle: '参数与论证',
        paramsTerminal: '现金流口径',
        paramsWarnings: '模型警告',
        paramsPeers: '同行指标',
        peerTableName: '公司',
        peerTableMarket: '市场',
        peerTableRoe: 'ROE',
        peerTableGrowth: '增长',
        peerTablePe: 'PE',
        peerTablePb: 'PB',
        peerTableTsr: 'TSR',
      },
      en: {
        coverageGrade: 'Coverage grade {grade}', referenceGrade: 'Reference valuation {grade} (not full intrinsic value)', ungraded: 'Unrated',
        coverageDate: 'Evidence date {date}', quoteDate: 'Quote date {date}', coverageBasis: 'Basis · {basis}',
        coverageLimits: 'Limitations', coverageGaps: 'Missing · {gaps}', coverageEvidence: 'Sources and method',
        weightCoverage: 'Disclosed weight {weight}%', verifiedWeight: 'Valued weight {weight}%',
        referenceRange: 'Reference range ({unit})', scenarioRange: 'Scenario values ({unit})',
        navOnly:'Not valued · NAV reference only', navGrade:'NAV reference · Data grade {grade}', navOfficial:'Official NAV',
        navArchive:'Historical NAV check', navShock:'Gold {change}%', navMissing:'NAV reference withheld due to missing or conflicting data.',
        navQuote:'Fund close {price} CNY per unit. The ±5% gold price shocks are sensitivity assumptions, not forecasts.',
        navPremium:'Premium/discount {premium}%', navSpot:'Au99.99 {spot} CNY/g',
        navLimit:'The fund discloses NAV per unit. Holdings and liabilities have not been independently reconciled.',
        noTradingAdvice: 'For research only. This is not trading advice.', rangeUnavailable: 'Range withheld. Check the grade and all three scenarios.',
        range_low: 'Low', range_base: 'Base', range_high: 'High',
        fund_sensitivity: 'Sensitivity threshold', fund_buy: 'Buy threshold', fund_sell: 'Sell threshold',
        holdingsSource: 'Only {years} qualifying years of index history. The top ten holdings on {date} are used with a 70% coverage requirement. Holdings may have changed.',
        trustSource: 'SGX C38U · Delayed manager quote {price} SGD per unit. Two half-years through {date}, risk update {riskDate}, unit count as of {unitsDate}.',
        fundHolding: 'Top ten holdings as of {date} cover {weight}%. The uncovered {rest}% contributes zero. Net earnings assume zero growth, retain losses and use original weights.',
        fundCost: 'Annual management fee {management}%, custody fee {custody}%, total {fee} CNY per unit. The SAFE rate of {fx} CNY per HKD 100 on the holdings date checks market values only. EPS is already in CNY.',
        fundTrust: 'NAV on {date} was {nav} SGD per unit, {exNav} after distributions. Exit anchor adjusted for latest unit count is {anchor} SGD. Holdings coverage is inapplicable. Interest coverage is {icr}×, falling to {stressed}× under stress.',
        fundCase: 'Rate shock +{shock} bp · Net exit {exit}% · Yield {yield}%',
        fundFixed: 'Thresholds at fixed base assumptions ({unit})',
        fundBasis: 'Rate shock +{shock} bp, year-end distribution {dpu} SGD, zero growth and a year-three exit at {exit}% of the anchor. Only the discount rate changes.',
        fundRisk: 'Floating-rate stress excludes joint venture debt. The exit discount includes trading costs. New manager notices require review before valuation resumes.',
        ref_sensitivity: 'Reference sensitivity threshold', ref_buy: 'Reference buy threshold', ref_sell: 'Reference sell threshold',
        refUnpriced: 'Unpriced weight {weight}%. Assumed zero contribution. Valued holdings are not scaled up.',
        refPolicy: 'Zero earnings growth assumed under {policy}.',
        lifecycle_distributions: 'Quarterly distributions weighted by rentable area through each project expiry',
        lifeIncome: 'Four-quarter distributable amount {annual} CNY per unit. Assumed 90% payout at quarter-end and zero growth over {count} payments through {end}. Original net adjustments retained for {rows} unclassified entries.',
        lifeQuote: 'Observed {price} CNY per unit for yield checks only. Tradability has not been verified.',
        lifeBackup: 'A08 · Primary quote unavailable. Yahoo observation used',
        lifeRejected: 'A01 · Cached quote excluded from yields and valuation',
        lifeNoReject: 'A01 · No cache rejection recorded for this run',
        lifeNote: 'Only the discount rate varies. These reference thresholds are not trading advice.',
        stiCash: 'Paid over 12 months {ttm} SGD per unit, capped at {cap}. The calculation uses {net} SGD per unit. Tracking drag of {drag}% includes fees.',
        stiSource: 'SGX ex-dividend dates and distributions per unit (SGD) {payments}. STI yield observed on {yieldDate}. Tracking period ended {trackingEnd}.',
        stiLimits: '{policy} assumes zero distribution growth. Seven years of {indicators} are unavailable. Payments may fall or stop.',
        stiNote: 'Only the discount rate varies. Reference thresholds are not trading advice.',
        refNote: 'Only the discount rate varies. All three thresholds use the same after-fee earnings and are for research only.',
        partial_holdings: 'Partial holdings', official_nav: 'Official NAV', sti_distribution: 'STI yield and fund distributions',
        specialized: 'Specialized model', existing_proxy: 'Financial proxy', etf_index: 'Index valuation', etf_holdings: 'Holdings valuation',
        sg_reit_dpu_nav: 'Distributions and NAV per unit', lifecycle: 'Life cycle', five_year: 'Five-year exit',
        reitOverview: 'Fund overview', reitMetrics: 'Key metrics', reitTermTable: 'Three term scenarios',
        reitResidualTable: 'Residual sensitivity', reitHurdleTable: 'Hurdle prices', reitCash: 'Distributions and cash flows',
        reitEditor: 'Assumptions', reitEvidence: 'Gaps and sources', reitAdvanced: 'Advanced: snapshot',
        reitContract: 'Contract reference', reitBaseline: 'Baseline term', reitWeighted: 'Project weighted', reitStress: 'Earliest expiry stress',
        reitHorizon: 'Horizon', reitPath: 'Basis / Scenario', reitPayments: 'Payments', reitDistributionTotal: 'Distributions (CNY/unit)',
        reitExitTotal: 'Exit proceeds (CNY/unit)', reitPeriod: 'Period', reitBasis: 'Basis and notes',
        reitNoData: 'Missing or insufficient evidence; not calculated. See reasons and gaps.', reitNoGaps: 'No additional gaps listed.',
        reitTermChart: 'Term × hurdle prices', reitResidualChart: 'Residual sensitivity', reitIrrChart: 'Lifecycle IRR',
        reitUnit: 'CNY/unit', reitDisclosed: 'Disclosed', reitMeets: 'Meets price hurdle (subject to evidence conditions)',
        reitNotMeets: 'Does not meet price hurdle', reitNoValuation: 'Valuation unavailable', reitObtained: 'Evidence obtained',
        reitPeriodCount: 'Financial periods', reitDistributionCount: 'Distribution records', reitSourceCount: 'Source links',
        reitContractText: 'Fund contract clauses (source text)', reitTermDates: 'Disclosed expiry dates', reitMetricNotes: 'Metric basis and full notes',
        reitPriceShort: '{rate}% price', reitDistributionShort: 'Distributions (CNY/unit)', reitExitShort: 'Exit (CNY/unit)',
        reitGrowthMetric: 'Cash growth rate', reitBaselineGrowth: 'Baseline cash growth', reitQuarterTrend: 'Quarterly trend',
        reitAdoptTrend: 'Use quarterly trend ({rate})', reitTrendSample: '{n} ratios, {confidence}',
        reitTrendWarning: 'Sample {n} < 4: experimental assumption only, not recommended as baseline; automatic threshold unchanged.',
        reitTrendApplied: 'Applied', reitTrendNotApplied: 'Not applied', reitTrendInsufficient: 'Insufficient sample',
        reitTrendManual: 'Quarterly trend (manually selected)', reitGrowthDefault: 'Default', reitGrowthUser: 'User',
        reitTrendImport: 'Recalculate the imported snapshot before selecting its quarterly trend.',
        reitVendorText: 'Text as collected by the source; original contract verification is not implied.', reitPaidBasis: 'Reported payments, no annualization',
        reitAvailableBasis: 'Distributable amount basis', reitForwardBasis: 'Forecast cash distributions', reitDcfBasis: 'Discounted cash flows',
        reitExchange: 'Exchange', reitFounded: 'Founded', reitContractTerm: 'Contract term', reitShares: 'Units / As of',
        reitLatest: 'Latest announced distribution', reitAnnounced: 'Announced', reitRecord: 'Record date', reitExDate: 'Exchange ex-date',
        reitPaidDate: 'Exchange payment date', reitStatus: 'Status', reitPerUnit: 'Amount (CNY/unit)',
        reitQuarters: 'Latest four disclosed complete quarters', reitDpu: 'Distributable per unit (CNY)', reitAnnualCash: 'Annual cash summary (CNY/unit)',
        reitPayout: 'Payout (%)', reitGrowth: 'Cash growth (%)', reitExitRate: 'Exit discount rate (%)',
        reitResidualInput: 'Residual sensitivity base (CNY/unit)', reitBuyFee: 'Buy fee (%)', reitSellFee: 'Sell fee (%)',
        reitBuyFixed: 'Fixed buy fee (CNY/unit)', reitSellFixed: 'Fixed sell fee (CNY/unit)',
        reitResidualHelp: 'The residual base affects sensitivity only, not baseline valuation. Leave blank to use official appraisal, if available.',
        reitPending: 'Assumptions changed or snapshot imported; displayed values still reflect the last calculation.', reitInvalid: 'Enter valid numbers within the permitted ranges.',
        reitImportInvalid: 'Not a valid REIT calculation snapshot.', reitReset: 'Reset to calculated assumptions', reitSource: 'Source',
        reitAppraisal: 'Official appraisal', reitObservedDate: 'Appraisal date', reitAssetValue: 'Appraised asset value (CNY)',
        reitReference: 'Sensitivity base (CNY/unit)', reitCashBasis: 'Recurring cash basis', reitUnadjusted: 'Unadjusted annual (CNY/unit)',
        reitAdjusted: 'Adjusted annual (CNY/unit)', reitDifference: 'Adjustment (CNY/unit)', reitGrowthEvidence: 'Growth estimate',
        reitSample: 'Usable samples', reitConfidence: 'Confidence', reitDisclosure: 'Assumption basis', reitProjects: 'Projects / Rights summary',
        reitOtherSensitivity: 'Other sensitivities', reitYear: 'Year', reitWorking: 'Recalculating…', reitImported: 'Snapshot loaded',
        reit: 'REIT', reitConditional: 'conditional · Research assumptions', reitUnavailable: 'Valuation unavailable',
        reitPaid: 'Historical paid yield', reitAvailable: 'Annual distributable yield', reitForward: 'Forward 12-month distribution yield',
        reitLife: 'Lifecycle IRR', reitFive: 'Five-year unit-sale IRR', reitHurdle: 'Price at {rate}% (CNY/unit)',
        reitCurrent: 'Current price (CNY/unit)', reitEstimated: 'Estimated', reitObserved: 'Observed',
        reitVersionMismatch: 'REIT data version mismatch or missing fields. Restart DSH and research again.',
        reitShort: 'Observed interval, less than 12 months', reitSnapshot: 'REIT snapshot JSON',
        reitRecalculate: 'Recalculate', reitExport: 'Export snapshot', reitImport: 'Import snapshot',
        reitFailed: 'REIT recalculation failed', reitTerms: 'Founded / Contract term / Units',
        navLabel: 'Cross-market research',
        title: 'Cross-market research',
        subtitle: 'Enter a ticker to explore operating data, valuation ranges and coverage grades across markets.',
        inputLabel: 'Ticker',
        placeholder: '601088 / 600036 / D05.SI / 8306.T',
        run: 'Run research',
        refresh: 'Refresh data',
        running: 'Fetching data and valuing…',
        examples: 'Quick start',
        cachedTitle: 'Researched · cached',
        cachedEmpty: 'No research history yet',
        cachedValid: 'Cached',
        cachedStale: 'Cache expired',
        cachedAge: '{n} min ago',
        cachedHours: '{n} h ago',
        industryTitle: 'Industry KPIs',
        driverTitle: 'Business driver model',
        driverCross: 'Driver / generic {buy} buy price',
        driverStep: 'Earnings bridge',
        driverBeamTitle: 'Scenario value beam (today → future)',
        driverBeamNote: 'Per-share value from each scenario cash-flow model; band is bear–bull, not a price forecast',
        driverDcfTitle: 'DCF beam by forecast year',
        driverDcfNote: 'Cash flows and the stated terminal model discounted period by period; grey line is historical price, right side is scenario extrapolation',
        dcfAtHurdle: '{buy} DCF',
        dcfAtCurrent: 'Current-implied',
        dcfValueAxis: 'DCF value / share',
        driverPath: 'Path',
        driverScenarioDriver: 'Key drivers',
        dcfStart: 'Start',
        dcfEnd: 'Remaining value at forecast end',
        historyPrice: 'Historical price',
        historyForecast: 'History | Forecast',
        crossScenario: 'Cross scenario',
        driverCurrent: 'Current',
        financialCurrency: 'Financial ccy',
        low: 'Bear',
        base: 'Base',
        high: 'Bull',
        lookback: 'Lookback',
        years: 'y',
        overrides: 'Overrides',
        industryTier2: 'Key sector metrics',
        industryMissing: 'No usable series for this sector metric yet.',
        transactionAnchors: 'Pre-listing / transaction anchors',
        year: 'Period',
        target: 'Target',
        peerMedian: 'Peer median',
        median: 'Median',
        trimmedMean: 'Trimmed mean',
        metric: 'Metric',
        latest: 'Latest',
        coverage: 'Coverage',
        nuclearProjects: 'Nuclear project table',
        project: 'Project',
        unit: 'Unit',
        capacity: 'Capacity',
        status: 'Status',
        commercialDate: 'COD',
        tariff: 'Tariff / basis',
        loadFactor: 'Load factor',
        prev: 'Prev',
        next: 'Next',
        operating: 'Operating',
        construction: 'Under construction',
        approved: 'Approved',
        current: 'Current',
        buyDps: '{buy} dividend PV',
        sellDps: '{sell} dividend PV',
        buyPriceLabel: '{buy} buy price',
        sellPriceLabel: '{sell} sell price',
        irr: 'Implied discount rate',
        proxyRate: 'Enterprise cash-flow proxy; not shareholder return',
        verdictBuy: 'Meets the {buy} hurdle — buy zone',
        verdictHold: 'Meets {sell} but not {buy}',
        verdictSell: 'Below the {sell} hurdle',
        drop: 'Needs to fall {n}% to reach the {buy} buy price',
        margin: '{n}% below the {buy} buy price (margin of safety)',
        scenarios: 'Scenario present values',
        scenario: 'Scenario',
        buy: '{buy} buy',
        sell: '{sell} sell',
        sensitivity: '{sensitivity} price',
        peers: 'Peers',
        exportPdf: 'Export PDF',
        peerComparison: 'Peer comparison and industry position',
        peerEmpty: 'No peer matches the current market filter; switch to All or check the industry data.',
        peerIndustry: 'Industry competitiveness',
        peerRelative: 'Relative valuation',
        peerRevenue: 'Revenue CAGR',
        peerRoe: 'Average ROE',
        peerPe: 'Current PE',
        peerPb: 'Current PB',
        peerTsr: 'TSR',
        peerTarget: 'Target',
        peerMedian: 'Peer median',
        peerAbove: 'above',
        peerBelow: 'below',
        peerPremium: 'premium',
        peerDiscount: 'discount',
        peerScopeHint: 'The peer market filter only affects the peer table/scatter; scenario and time range only affect forecast charts.',
        assumptions: 'Base assumptions',
        growthQuality: 'Growth quality',
        growthWarning: 'Growth-quality warning',
        growth7y: 'Historical revenue CAGR',
        growth2y: 'Last 2Y revenue CAGR',
        growthTtm: 'Latest reported YoY',
        growthBase: 'Base growth',
        growthLow: 'Bear growth',
        growthHigh: 'Bull growth',
        growthTrendBreak: 'Trend break',
        growthConfidence: 'Data confidence',
        growthEpsBridge: 'EPS bridge',
        growthEvents: 'M&A / events',
        growthRevenue: 'Revenue',
        cacheStale: 'Some market/fundamental data is stale. Refresh before acting on it.',
        cacheRefreshFailed: 'Refresh failed; showing stale cache. Do not trade from this view.',
        growthYes: 'Yes',
        growthNo: 'No',
        report: 'Full Markdown report',
        reportHint: 'Peer table, historical attribution, terminal cross-check, risks and sources.',
        downloadReport: 'Download Markdown',
        asOf: 'Data as of {date}',
        currency: 'Reporting currency {currency}',
        empty: 'Enter a ticker, or pick one of the examples above.',
        emptyHint: 'The first run fetches public data and usually takes 20–60 seconds; later runs use the local cache.',
        failed: 'Research failed',
        retry: 'Retry',
        reload: 'Reload page',
        engineMissing: 'The Host could not find the xborder engine. Check engineDir in the plugin config.',
        disclaimer: 'Model output, not investment advice.',
        assumptionRevenue: 'Revenue growth',
        assumptionMargin: 'Net margin',
        assumptionPayout: 'Payout',
        assumptionPe: 'Terminal PE',
        assumptionRoe: 'ROE',
        assumptionPb: 'Terminal PB',
        assumptionFcf: 'FCF conversion',
        unit: 'x',
        chartPriceTitle: 'Price vs historical valuation centre vs hurdle prices',
        chartPriceQuestion: 'Where does the current price sit versus history and the model hurdle?',
        chartPriceNote: 'Year-end prices; centre = rolling five-year {multiple} median × per-share metric; hurdles are the base case.',
        historyPrice: 'Historical price',
        centralMissing: 'Historical valuation centre unavailable.',
        centralPrice: 'Rolling {multiple} centre',
        hurdleBand: '{sell}–{sensitivity} band',
        chartRoeTitle: 'ROE: history and forecast',
        chartFcfTitle: 'Free cash flow: history and forecast',
        chartEpsTitle: 'EPS: history and forecast',
        chartForecastQuestion: 'Does the model assume mean reversion or continuation?',
        chartForecastNote: 'Solid lines are reported history; dashed lines are model forecasts, not guidance. The divider separates history and forecast.',
        actual: 'Actual',
        bear: 'Bear',
        bull: 'Bull',
        chartBvpsTitle: 'BVPS and DPS: history + forecast',
        chartBvpsQuestion: 'How do BVPS growth, dividends and perpetual growth build the forecast return?',
        chartBvpsNote: 'Per-share values; solid history, dashed forecasts; the forecast path follows the selected scenario.',
        base: 'Base',
        tsrBvps: 'BVPS growth',
        tsrEps: 'EPS growth',
        tsrDividend: 'Dividend',
        tsrPb: 'PB change',
        tsrPe: 'PE change',
        tsrResidual: 'Residual',
        tsrTotal: 'TSR',
        chartTsrTitle: 'Historical shareholder return decomposition',
        chartTsrQuestion: 'Was the past return earned by the business or by a higher multiple?',
        chartTsrNote: 'Waterfall is additive; residual captures interaction and rounding. The table compares the target with peers.',
        company: 'Company',
        chartPeerTitle: 'Peer comparison: growth vs valuation',
        chartPeerQuestion: 'Can the premium/discount be explained by growth and ROE?',
        chartPeerNote: 'X = historical growth; Y = current valuation; size = average ROE; colour = market.',
        peerXBvps: 'Historical BVPS CAGR',
        peerXEps: 'Historical EPS CAGR',
        peerYPb: 'Current PB',
        peerYPe: 'Current PE',
        all: 'All',
        chartPeerTrajectoryTitle: 'Historical peer trajectory: {metric} index',
        chartPeerTrajectoryQuestion: 'Is the peer growing steadily, or only in one year?',
        chartPeerTrajectoryNote: 'First year = 100; target is the thick line, peers are thin; fiscal years align by each company year.',
        peerTrajectoryEmpty: 'Not enough peer trajectory data under this market filter.',
        lower: 'Low',
        higher: 'High',
        chartSection: 'Valuation evidence: history, forecast, sensitivity',
        chartSectionHint: 'Each chart answers one valuation question. Solid = history, dashed = forecast, orange box = base assumption.',
        chartValueTitle: 'Scenario present values vs price',
        chartValueQuestion: 'What is each scenario worth at the selected discount rate?',
        chartValueNote: 'Price is a market reference, not a target. Distribution PV is not labelled as a buy/sell zone.',
        chartValueKindEquity: 'Equity value per share',
        chartValueKindDividend: 'Distribution PV per share',
        chartValueKindEtf: 'PV of distributable profit per unit',
        chartValueKindMixed: 'Scenario bases differ; not directly comparable',
        chartRateLabel: 'Discount rate',
        chartValueDefaultMissing: 'The base case has no value at the default rate; choose a calculated rate.',
        chartOperatingTitle: 'Operating path: history and forecast',
        chartOperatingQuestion: 'How do revenue, profit or distributions reach the forecast?',
        chartOperatingNote: 'History and forecast are separate lines; incomparable bases are not connected.',
        chartMetric: 'Metric',
        chartHistoryOnly: 'History only (no forecast for this metric)',
        chartForecastOnly: 'Forecast only (history basis is not comparable)',
        chartCompositionTitle: 'Value composition',
        chartCompositionQuestion: 'Which business parts make up the base-case value?',
        chartCompositionNote: 'Parts come from the Python model; a mismatch is reported, never replaced with a plug.',
        chartCompositionTotal: 'Parts total',
        chartCompositionMismatch: 'Parts total differs from the main value by {amount}; use the report table.',
        chartCompositionUnavailable: 'This model has no additive business parts; this chart is omitted.',
        chartNoData: 'No chart data in this result; research again or refresh.',
        chartUnavailable: 'Unavailable: {reason}',
        chartPriceRef: 'Price',
        chartSelectRate: 'Select a calculated discount rate',
        chartSelectMetric: 'Select a metric',
        controlScenario: 'Forecast case',
        controlLines: 'Forecast lines',
        controlTime: 'Time range',
        controlMarket: 'Peer market',
        allScenarios: 'All cases',
        selectedScenario: 'Selected only',
        withForecast: 'With forecast',
        historyOnly: 'History only',
        impliedTitle: 'What the current price implies',
        impliedGrowth: 'Forecast revenue growth',
        impliedExit: 'Exit multiple',
        finiteBasis: '30 explicit years; terminal value 0; post-horizon book value excluded. Buy/hold/sell uses only these dividends.',
        finiteEnd: '30 explicit years; terminal value 0; post-horizon book excluded. The DCF endpoint after the last dividend is zero.',
        impliedRoe: 'Normalized ROE',
        impliedNone: 'Outside the plausible range',
        verdictUnavailable: 'Not valued (sector model unavailable)',
        valuationUnavailable:
          'Not valued: the sector model is unavailable, so valuation stopped. The generic model was not used as a substitute; no buy/sell price or IRR is shown.',
        valuationUnavailableReason: 'Reason: {reason}',
        driverUnavailable: 'Business-driver model unavailable',
        paramsTitle: 'Assumptions and rationale',
        paramsTerminal: 'Cash-flow basis',
        paramsWarnings: 'Model warnings',
        paramsPeers: 'Peer metrics',
        peerTableName: 'Company',
        peerTableMarket: 'Market',
        peerTableRoe: 'ROE',
        peerTableGrowth: 'Growth',
        peerTablePe: 'PE',
        peerTablePb: 'PB',
        peerTableTsr: 'TSR',
      },
    }

    function translate(language, key, params) {
      const table = DICT[language] || DICT.zh
      const raw = table[key] ?? DICT.zh[key] ?? key
      if (!params) return raw
      return raw.replace(/\{(\w+)\}/g, (match, name) =>
        params[name] === undefined || params[name] === null ? match : String(params[name]),
      )
    }

    function activeLanguage(locale) {
      try {
        const snapshot = locale?.getSnapshot?.() ?? locale?.getLocale?.()
        const active = String(snapshot?.active || 'zh').toLowerCase()
        return active.startsWith('zh') ? 'zh' : 'en'
      } catch {
        return 'zh'
      }
    }

    function hurdlePercent(value) {
      return Number.isFinite(value) ? Number((value * 100).toPrecision(12)) + '%' : '—'
    }

    function useI18n(locale, hurdles) {
      const [language, setLanguage] = useState(() => activeLanguage(locale))
      useEffect(() => {
        if (!locale || typeof locale.subscribe !== 'function') return undefined
        return locale.subscribe(() => setLanguage(activeLanguage(locale)))
      }, [locale])
      return useMemo(
        () => (key, params) => translate(language, key, {
          buy: hurdlePercent(hurdles?.buy),
          sell: hurdlePercent(hurdles?.sell),
          sensitivity: hurdlePercent(hurdles?.sensitivity),
          ...params,
        }),
        [language, hurdles],
      )
    }

    const CURRENCY_SYMBOL = {
      CNY: '¥',
      HKD: 'HK$',
      USD: '$',
      SGD: 'S$',
      JPY: '¥',
      EUR: '€',
    }

    function price(value, currency) {
      if (!Number.isFinite(value)) return '—'
      const symbol = CURRENCY_SYMBOL[currency] || ''
      const digits = currency === 'JPY' ? 0 : 2
      return `${symbol}${value.toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      })}`
    }

    function pct(value, digits = 1) {
      if (!Number.isFinite(value)) return '—'
      return `${(value * 100).toFixed(digits)}%`
    }

    function multiple(value, digits = 1) {
      if (!Number.isFinite(value)) return '—'
      return `${value.toFixed(digits)}x`
    }

    const MARKET_COLORS = {
      A: '#d9534f',
      HK: '#c47f17',
      US: '#4d6bfe',
      SG: '#22a06b',
      JP: '#8b5cf6',
    }
    const SCENARIO_COLORS = {
      low: '#d9534f',
      base: '#4d6bfe',
      high: '#22a06b',
    }

    function finite(value) {
      if (value === null || value === undefined || value === '') return null
      const parsed = Number(value)
      return Number.isFinite(parsed) ? parsed : null
    }

    function compact(value, digits = 1) {
      const parsed = finite(value)
      if (parsed === null) return '—'
      return Math.abs(parsed) >= 1000
        ? parsed.toLocaleString('en-US', { maximumFractionDigits: 0 })
        : parsed.toFixed(digits)
    }

    function metricText(value, kind) {
      const parsed = finite(value)
      if (parsed === null) return '—'
      if (kind === 'roe') return `${(parsed * 100).toFixed(1)}%`
      if (kind === 'fcf') return `${(parsed / 1e9).toFixed(0)} bn`
      return parsed.toFixed(1)
    }

    function metricAxis(value, kind) {
      const parsed = finite(value)
      if (parsed === null) return '—'
      if (kind === 'roe') return `${(parsed * 100).toFixed(0)}%`
      if (kind === 'fcf') return `${(parsed / 1e9).toFixed(0)}`
      return parsed.toFixed(parsed >= 10 ? 0 : 1)
    }

    function niceTicks(min, max, count = 4) {
      if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return [min || 0]
      const raw = (max - min) / Math.max(1, count)
      const magnitude = 10 ** Math.floor(Math.log10(Math.abs(raw) || 1))
      const step = [1, 2, 2.5, 5, 10].map((factor) => factor * magnitude).find((value) => value >= raw) || raw
      const start = Math.ceil(min / step) * step
      const ticks = []
      for (let value = start; value <= max + step * 0.001; value += step) ticks.push(value)
      return ticks.length ? ticks : [min, max]
    }

    function linePath(points, xOf, yOf) {
      let path = ''
      let started = false
      for (const point of points) {
        if (!Number.isFinite(point.y)) {
          started = false
          continue
        }
        path += `${started ? 'L' : 'M'}${point.x.toFixed(1)} ${point.y.toFixed(1)}`
        started = true
      }
      return path
    }

    function Legend({ items }) {
      return h(
        'div',
        { className: 'xb-legend' },
        items.map((item) =>
          h(
            'span',
            { className: 'xb-legend-item', key: item.label },
            h('span', {
              className: `xb-legend-swatch${item.dashed ? ' xb-dashed' : ''}`,
              style: { color: item.color, background: item.color },
            }),
            item.label,
          ),
        ),
      )
    }

    function ChartFrame({ title, question, note, children, wide }) {
      return h(
        'section',
        { className: `xb-chart${wide ? ' xb-chart-wide' : ''}` },
        h(
          'div',
          { className: 'xb-chart-head' },
          h('h3', { className: 'xb-chart-title' }, title),
          h('p', { className: 'xb-chart-question' }, question),
        ),
        h('div', { className: 'xb-chart-body' }, children),
        note ? h('p', { className: 'xb-chart-note' }, note) : null,
      )
    }

    function chartValueKind(charts, t) {
      const kind = charts?.semantics?.value_kind
      if (kind === 'etf_pv') return t('chartValueKindEtf')
      if (kind === 'dividend_pv') return t('chartValueKindDividend')
      if (kind === 'mixed') return t('chartValueKindMixed')
      if (kind === 'equity') return t('chartValueKindEquity')
      return t('chartUnavailable').replace('{reason}', charts?.semantics?.label || '—')
    }

    function metricTick(metric, value) {
      const parsed = finite(value)
      if (parsed === null) return '—'
      if (metric?.percent) return `${(parsed * 100).toFixed(0)}%`
      const scaled = parsed / (metric?.scale || 1)
      if (Math.abs(scaled) >= 1000) return scaled.toLocaleString('en-US', { maximumFractionDigits: 0 })
      return scaled.toFixed(Math.abs(scaled) >= 10 ? 0 : 1)
    }

    function ValueChart({ summary, t, activeScenario }) {
      const charts = summary?.charts
      const valuation = charts?.valuation
      const [rate, setRate] = useState(valuation?.default_rate ?? null)
      if (!charts || !valuation) return null
      const availableRates = Array.isArray(valuation.rates) ? valuation.rates : []
      const selected = availableRates.includes(rate) ? rate : valuation.default_rate
      const rateButtons = availableRates.map((value) =>
        h('button', {
          key: String(value), type: 'button', className: 'xb-control',
          'aria-pressed': Number(selected) === Number(value),
          onClick: () => setRate(value),
        }, pct(value, 2)))
      const valueAt = (scenario) => {
        const entries = Object.entries(scenario?.values || {})
        const hit = entries.find(([key]) => Number(key) === Number(selected))
        return finite(hit?.[1]?.quote)
      }
      if (!valuation.available) {
        return h(ChartFrame, {
          title: t('chartValueTitle'),
          question: t('chartValueQuestion'),
          note: t('chartUnavailable').replace('{reason}', valuation.reason || '—'),
        },
          rateButtons.length ? h('div', { className: 'xb-chart-controls' },
            h('span', { className: 'xb-control-label' }, t('chartSelectRate')), ...rateButtons) : null,
          h('p', { className: 'xb-chart-note' }, valuation.reason || '—'))
      }
      const current = finite(valuation.current_price)
      const rows = ['low', 'base', 'high'].map((key) => {
        const scenario = valuation.scenarios?.[key]
        return { key, label: t(key === 'low' ? 'bear' : key === 'high' ? 'bull' : 'base'),
                 valueKind: scenario?.value_kind, valueLabel: scenario?.value_label,
                 value: valueAt(scenario), active: key === activeScenario }
      }).filter((row) => row.value !== null)
      const controls = rateButtons.length
        ? h('div', { className: 'xb-chart-controls' },
          h('span', { className: 'xb-control-label' }, t('chartSelectRate')), ...rateButtons)
        : null
      if (!rows.length) {
        return h(ChartFrame, {
          title: t('chartValueTitle'),
          question: t('chartValueQuestion'),
          note: t('chartValueDefaultMissing'),
        }, controls, h('p', { className: 'xb-chart-note' }, t('chartValueDefaultMissing')))
      }
      const mixed = charts.semantics?.comparable === false ||
        rows.some((row) => row.valueKind && row.valueKind !== rows[0].valueKind)
      if (mixed) {
        return h(ChartFrame, {
          title: t('chartValueTitle'),
          question: t('chartValueQuestion'),
          note: t('chartValueKindMixed'),
          wide: true,
        }, controls,
          h('div', { className: 'xb-value-list' },
            ...rows.map((row) => h('p', { key: row.key },
              `${row.label} · ${row.valueLabel || row.valueKind || '—'}：${price(row.value, valuation.currency)}`,
              current !== null ? `（${t('chartPriceRef')} ${price(current, valuation.currency)}）` : '')),
            h('p', { className: 'xb-chart-note' }, t('chartValueNote'))))
      }
      const values = rows.map((row) => row.value).concat(current === null ? [] : [current])
      const min = Math.min(...values)
      const max = Math.max(...values)
      const span = Math.max(max - min, Math.abs(max) * 1e-6, 1e-9)
      const width = 680
      const rowHeight = 34
      const height = rows.length * rowHeight + 44
      const pad = { left: 64, right: 76, top: 10, bottom: 28 }
      const xOf = (value) => pad.left + ((value - min) / span) * (width - pad.left - pad.right)
      return h(ChartFrame, {
        title: t('chartValueTitle'),
        question: t('chartValueQuestion'),
        note: `${chartValueKind(charts, t)} · ${t('chartValueNote')}`,
        wide: true,
      },
        controls,
        h('svg', {
          className: 'xb-svg',
          viewBox: `0 0 ${width} ${height}`,
          role: 'img',
          'aria-label': `${t('chartValueTitle')} ${pct(selected, 2)}`,
        },
          h('line', { x1: pad.left, x2: width - pad.right, y1: height - pad.bottom, y2: height - pad.bottom,
                      stroke: 'currentColor', opacity: 0.25 }),
          ...rows.map((row, index) => {
            const y = pad.top + index * rowHeight + rowHeight / 2
            const x = xOf(row.value)
            return h('g', { key: row.key },
              h('text', { x: 0, y: y + 4, fontSize: 12, fill: 'currentColor', opacity: row.active ? 1 : 0.7 }, row.label),
              h('line', { x1: pad.left, x2: x, y1: y, y2: y, stroke: 'currentColor', opacity: 0.18 }),
              h('circle', { cx: x, cy: y, r: 5, fill: SCENARIO_COLORS[row.key] || '#4d6bfe',
                            'aria-label': `${row.label} ${price(row.value, valuation.currency)}` }),
              h('text', { x: x + 8, y: y + 4, fontSize: 12, fill: 'currentColor' },
                price(row.value, valuation.currency)),
            )
          }),
          current === null ? null : h('g', null,
            h('line', { x1: xOf(current), x2: xOf(current), y1: pad.top, y2: height - pad.bottom,
                        stroke: '#745716', strokeDasharray: '4 3' }),
            h('text', { x: xOf(current), y: height - 8, fontSize: 11, textAnchor: 'middle',
                        fill: '#745716' }, `${t('chartPriceRef')} ${price(current, valuation.currency)}`)),
        ),
        !valuation.default_available
          ? h('p', { className: 'xb-chart-note' }, t('chartValueDefaultMissing'))
          : null,
      )
    }

    function OperatingChart({ summary, t, scenario, showAllScenarios, showForecast }) {
      const charts = summary?.charts
      const operating = charts?.operating
      const metrics = Array.isArray(operating?.metrics) ? operating.metrics : []
      const [key, setKey] = useState(operating?.selected ?? metrics[0]?.key ?? null)
      if (!charts || !operating) return null
      const activeKey = metrics.some((item) => item.key === key)
        ? key
        : (operating.selected ?? metrics[0]?.key ?? null)
      const metric = metrics.find((item) => item.key === activeKey) || metrics[0]
      const selector = metrics.length
        ? h('div', { className: 'xb-chart-controls' },
          h('span', { className: 'xb-control-label' }, t('chartSelectMetric')),
          metrics.map((item) => h('button', {
            key: item.key, type: 'button', className: 'xb-control',
            'aria-pressed': item.key === activeKey,
            onClick: () => setKey(item.key),
          }, item.label)))
        : null
      if (!operating.available || !metrics.length) {
        return h(ChartFrame, {
          title: t('chartOperatingTitle'),
          question: t('chartOperatingQuestion'),
          note: t('chartUnavailable').replace('{reason}', operating?.reason || '—'),
        }, selector, h('p', { className: 'xb-chart-note' }, operating?.reason || '—'))
      }
      const forecastKeys = showAllScenarios ? ['low', 'base', 'high'] : [scenario || 'base']
      const forecastPoints = {}
      for (const scenarioKey of ['low', 'base', 'high']) {
        forecastPoints[scenarioKey] = (metric.forecast?.[scenarioKey] || [])
          .filter((point) => finite(point.value) !== null)
          .map((point) => ({ ...point, value: finite(point.value) }))
      }
      const historyPoints = (metric.history || [])
        .filter((point) => finite(point.value) !== null)
        .map((point) => ({ ...point, value: finite(point.value) }))
      const visibleForecast = (showForecast ? forecastKeys : [])
        .flatMap((scenarioKey) => forecastPoints[scenarioKey] || [])
      const periods = []
      for (const point of [...historyPoints, ...visibleForecast]) {
        if (!periods.some((period) => String(period) === String(point.period))) periods.push(String(point.period))
      }
      periods.sort((left, right) => {
        const a = Number(left), b = Number(right)
        if (Number.isFinite(a) && Number.isFinite(b)) return a - b
        const da = Date.parse(left), db = Date.parse(right)
        if (Number.isFinite(da) && Number.isFinite(db)) return da - db
        return String(left).localeCompare(String(right))
      })
      if (!periods.length) {
        return h(ChartFrame, {
          title: t('chartOperatingTitle'),
          question: t('chartOperatingQuestion'),
          note: t('chartUnavailable').replace('{reason}', operating.reason || '—'),
        }, selector, h('p', { className: 'xb-chart-note' },
          metric.forecast?.[scenario || 'base']?.length ? t('chartForecastOnly') : t('chartHistoryOnly')))
      }
      const width = 720
      const height = 300
      const pad = { left: 60, right: 24, top: 20, bottom: 34 }
      const xOf = (period) => {
        if (periods.length === 1) return (pad.left + width - pad.right) / 2
        const index = periods.indexOf(String(period))
        return pad.left + (index / Math.max(1, periods.length - 1)) * (width - pad.left - pad.right)
      }
      const rawValues = [...historyPoints, ...visibleForecast].map((point) => point.value)
      const display = (value) => metric.percent ? value : value / (metric.scale || 1)
      const values = rawValues.map(display)
      const rawMax = Math.max(...values, 0)
      const rawMin = Math.min(...values, 0)
      const spread = rawMax - rawMin
      let min
      let max
      if (spread <= 1e-12) {
        const center = rawMax
        const padding = Math.max(1, Math.abs(center) * 0.1)
        min = center - padding
        max = center + padding
      } else {
        min = rawMin - spread * 0.08
        max = rawMax + spread * 0.08
      }
      const yOf = (value) => pad.top + (1 - (display(value) - min) / Math.max(1e-9, max - min)) * (height - pad.top - pad.bottom)
      const pointsFor = (points) => points.slice()
        .sort((left, right) => periods.indexOf(String(left.period)) - periods.indexOf(String(right.period)))
        .map((point) => ({ x: xOf(point.period), y: yOf(point.value) }))
      const historyPath = linePath(pointsFor(historyPoints))
      const ticksText = []
      for (let index = 0; index < 4; index += 1) {
        const value = min + ((max - min) * index) / 3
        ticksText.push({ value, y: pad.top + (1 - index / 3) * (height - pad.top - pad.bottom) })
      }
      const legend = [
        historyPoints.length ? { label: t('actual'), color: '#334155', dashed: false } : null,
        ...(showForecast ? forecastKeys.filter((scenarioKey) =>
          (forecastPoints[scenarioKey] || []).length).map((scenarioKey) => ({
          label: t(scenarioKey === 'low' ? 'bear' : scenarioKey === 'high' ? 'bull' : 'base'),
          color: SCENARIO_COLORS[scenarioKey], dashed: true,
        })) : []),
      ].filter(Boolean)
      const onlyHistory = !Object.values(forecastPoints).some((points) => points.length)
      const onlyForecast = !historyPoints.length && Object.values(forecastPoints).some((points) => points.length)
      return h(ChartFrame, {
        title: t('chartOperatingTitle'),
        question: t('chartOperatingQuestion'),
        note: [
          `${metric.label} · ${metric.unit}`,
          metric.history_note,
          onlyHistory ? t('chartHistoryOnly') : null,
          onlyForecast ? t('chartForecastOnly') : null,
          t('chartOperatingNote'),
          summary.terminalMode === 'finite_explicit_zero' ? t('finiteBasis') : null,
        ].filter(Boolean).join(' '),
        wide: true,
      },
        selector,
        h('svg', {
          className: 'xb-svg', viewBox: `0 0 ${width} ${height}`, role: 'img',
          'aria-label': `${t('chartOperatingTitle')} ${metric.label}`,
        },
          ...ticksText.map((tick) => h('g', { key: tick.y },
            h('line', { x1: pad.left, x2: width - pad.right, y1: tick.y, y2: tick.y, stroke: 'currentColor', opacity: 0.12 }),
            h('text', { x: 0, y: tick.y + 4, fontSize: 10, fill: 'currentColor', opacity: 0.7 }, metricTick(metric, tick.value * (metric.scale || 1))),
          )),
          historyPoints.length ? h('path', { d: historyPath, fill: 'none', stroke: '#334155', strokeWidth: 2,
            'aria-label': t('actual') }) : null,
          ...(showForecast ? forecastKeys.map((scenarioKey) => {
            const points = forecastPoints[scenarioKey] || []
            if (!points.length) return null
            const projected = pointsFor(points)
            return h('g', { key: scenarioKey },
              h('path', { d: linePath(projected), fill: 'none',
                stroke: SCENARIO_COLORS[scenarioKey], strokeWidth: 2, strokeDasharray: '5 4',
                'aria-label': `${t(scenarioKey === 'low' ? 'bear' : scenarioKey === 'high' ? 'bull' : 'base')} ${metric.label}` }),
              projected.map((point, index) => h('circle', {
                key: index, cx: point.x, cy: point.y, r: 2.6,
                fill: SCENARIO_COLORS[scenarioKey],
              })))
          }) : []),
          historyPoints.length ? h('g', null, pointsFor(historyPoints).map((point, index) =>
            h('circle', { key: index, cx: point.x, cy: point.y, r: 2.6, fill: '#334155' }))) : null,
          periods.length === 1
            ? h('text', { x: (pad.left + width - pad.right) / 2, y: height - 10, fontSize: 11, textAnchor: 'middle',
                          fill: 'currentColor', opacity: 0.7 }, periods[0])
            : h('g', null,
              h('text', { x: pad.left, y: height - 10, fontSize: 11, fill: 'currentColor', opacity: 0.7 }, periods[0]),
              h('text', { x: width - pad.right, y: height - 10, fontSize: 11, textAnchor: 'end', fill: 'currentColor', opacity: 0.7 }, periods[periods.length - 1])),
        ),
        h(Legend, { items: legend }),
      )
    }

    function CompositionChart({ summary, t }) {
      const charts = summary?.charts
      const composition = charts?.composition
      if (!charts || !composition?.available) return null
      const currency = composition.currency || charts.currency?.financial
      const rows = Array.isArray(composition.parts) ? composition.parts : []
      const maxAbs = Math.max(...rows.map((row) => Math.abs(finite(row.value) || 0)), 1e-9)
      const note = composition.reconciled === false && Number.isFinite(composition.difference)
        ? t('chartCompositionMismatch').replace('{amount}', price(composition.difference, currency))
        : (composition.reconciled === null && composition.note
          ? composition.note
          : t('chartCompositionNote'))
      return h(ChartFrame, {
        title: t('chartCompositionTitle'),
        question: t('chartCompositionQuestion'),
        note,
        wide: true,
      },
        h('div', { className: 'xb-composition' },
          ...rows.map((row) => {
            const value = finite(row.value) || 0
            const width = Math.abs(value) / maxAbs * 50
            return h('div', { className: 'xb-composition-row', key: row.key },
              h('span', { className: 'xb-composition-label' }, row.label),
              h('span', { className: 'xb-composition-track' },
                h('span', { className: `xb-composition-bar${value < 0 ? ' xb-negative' : ''}`,
                           style: { width: `${width}%` } })),
              h('span', { className: 'xb-composition-value' }, price(value, currency)),
            )
          }),
          h('div', { className: 'xb-composition-row xb-total' },
            h('span', { className: 'xb-composition-label' }, t('chartCompositionTotal')),
            h('span', { className: 'xb-composition-track' }),
            h('span', { className: 'xb-composition-value' }, price(composition.total, currency)),
          ),
        ),
      )
    }

    function ChartSection({ summary, t, scenario, showAllScenarios, showForecast, marketFilter }) {
      const charts = summary?.charts
      if (!charts) {
        return h('div', { className: 'xb-charts' },
          h('p', { className: 'xb-chart-note' }, t('chartNoData')))
      }
      return h('div', { className: 'xb-charts' },
        h(ValueChart, { summary, t, activeScenario: scenario }),
        h(OperatingChart, { summary, t, scenario, showAllScenarios, showForecast }),
        h(CompositionChart, { summary, t }),
        charts.composition && charts.composition.available !== true && charts.composition.reason &&
        !String(charts.composition.reason).includes('没有可加的业务分项')
          ? h('p', { className: 'xb-chart-note', key: 'composition-reason' }, charts.composition.reason)
          : null,
        h('details', { className: 'xb-research-details xb-chart-aux' },
          h('summary', null, t('chartPeerTitle')),
          h(PeerScatter, { summary, t, marketFilter }),
        ),
      )
    }

    function PriceChart({ summary, t }) {
      const history = Array.isArray(summary.history) ? summary.history : []
      const central = summary.central || {}
      const centralByYear = new Map((central.points || []).map((point) => [point.year, point]))
      const current = finite(summary.currentPrice)
      if (!history.length || current === null) return null
      const width = 760
      const height = 300
      const pad = { left: 48, right: 30, top: 18, bottom: 34 }
      const count = history.length + 1
      const xOf = (index) => pad.left + (index / Math.max(1, count - 1)) * (width - pad.left - pad.right)
      const points = history.map((row, index) => ({
        index,
        label: String(row.year),
        price: finite(row.price),
        central: finite(centralByYear.get(row.year)?.centralPrice),
      }))
      points.push({
        index: history.length,
        label: '当前',
        price: current,
        central: finite(central.current?.centralPrice),
      })
      const allValues = [
        ...points.flatMap((point) => [point.price, point.central]),
        finite(summary.sellPrice),
        finite(summary.buyPrice),
        finite(summary.sensitivityPrice),
      ].filter((value) => value !== null)
      const rawMin = Math.min(...allValues)
      const rawMax = Math.max(...allValues)
      const min = rawMin - (rawMax - rawMin) * 0.10
      const max = rawMax + (rawMax - rawMin) * 0.10
      const yOf = (value) =>
        pad.top + (1 - (value - min) / Math.max(1e-9, max - min)) * (height - pad.top - pad.bottom)
      const pricePoints = points.map((point) => ({
        x: xOf(point.index),
        y: Number.isFinite(point.price) ? yOf(point.price) : NaN,
      }))
      const centralPoints = points.map((point) => ({
        x: xOf(point.index),
        y: Number.isFinite(point.central) ? yOf(point.central) : NaN,
      }))
      const sellPrice = finite(summary.sellPrice)
      const buyPrice = finite(summary.buyPrice)
      const sensitivityPrice = finite(summary.sensitivityPrice)
      const ySell = sellPrice === null ? null : yOf(sellPrice)
      const yBuy = buyPrice === null ? null : yOf(buyPrice)
      const ySensitivity = sensitivityPrice === null ? null : yOf(sensitivityPrice)
      const hasBand = ySell !== null && ySensitivity !== null
      const bandTop = hasBand ? Math.min(ySell, ySensitivity) : null
      const bandHeight = hasBand ? Math.abs(ySell - ySensitivity) : null
      const ticks = niceTicks(min, max, 4)
      return h(
        ChartFrame,
        {
          title: t('chartPriceTitle'),
          question: t('chartPriceQuestion'),
          note: central.label ? t('chartPriceNote', { multiple: central.label }) : t('centralMissing'),
          wide: true,
        },
        h(Legend, {
          items: [
            { label: t('historyPrice'), color: '#4d6bfe' },
            ...(central.label ? [{ label: t('centralPrice', { multiple: central.label }), color: '#c47f17', dashed: true }] : []),
            ...(hasBand
              ? [{ label: t('hurdleBand'), color: 'rgba(77,107,254,.18)' }]
              : []),
          ],
        }),
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img', 'aria-label': t('chartPriceTitle') },
          ticks.map((tick) =>
            h(
              'g',
              { key: `ytick-${tick}` },
              h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: yOf(tick),
                y2: yOf(tick),
                stroke: 'currentColor',
                strokeOpacity: 0.08,
              }),
              h(
                'text',
                {
                  x: pad.left - 7,
                  y: yOf(tick),
                  textAnchor: 'end',
                  dominantBaseline: 'middle',
                  className: 'xb-axis-text',
                },
                price(tick, summary.priceCurrency),
              ),
            ),
          ),
          hasBand
            ? h('rect', {
                x: pad.left,
                y: bandTop,
                width: width - pad.left - pad.right,
                height: bandHeight,
                fill: 'rgba(77,107,254,.07)',
              })
            : null,
          ySell === null
            ? null
            : h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: ySell,
                y2: ySell,
                stroke: '#22a06b',
                strokeDasharray: '5 4',
                strokeOpacity: 0.8,
              }),
          yBuy === null
            ? null
            : h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: yBuy,
                y2: yBuy,
                stroke: '#4d6bfe',
                strokeWidth: 1.6,
              }),
          ySensitivity === null
            ? null
            : h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: ySensitivity,
                y2: ySensitivity,
                stroke: '#c47f17',
                strokeDasharray: '5 4',
                strokeOpacity: 0.8,
              }),
          h('path', {
            d: linePath(pricePoints, (point) => point.x, (point) => point.y),
            fill: 'none',
            stroke: '#4d6bfe',
            strokeWidth: 2,
          }),
          h('path', {
            d: linePath(centralPoints, (point) => point.x, (point) => point.y),
            fill: 'none',
            stroke: '#c47f17',
            strokeWidth: 1.5,
            strokeDasharray: '6 4',
          }),
          points.map((point) =>
            point.index === history.length
              ? h(
                  'g',
                  { key: 'current' },
                  h('circle', {
                    cx: xOf(point.index),
                    cy: yOf(point.price),
                    r: 5,
                    fill: '#d9534f',
                    stroke: 'var(--dsw-alias-bg-layer-1, #fff)',
                    strokeWidth: 2,
                  }),
                  h(
                    'text',
                    {
                      x: xOf(point.index) - 8,
                      y: yOf(point.price) - 10,
                      textAnchor: 'end',
                      className: 'xb-point-label xb-point-target',
                    },
                    `${t('current')} ${price(point.price, summary.priceCurrency)}`,
                  ),
                )
              : null,
          ),
          points.map((point) =>
            h(
              'text',
              {
                key: `x-${point.index}`,
                x: xOf(point.index),
                y: height - 10,
                textAnchor: point.index === 0 ? 'start' : point.index === history.length ? 'end' : 'middle',
                className: 'xb-axis-text',
              },
              point.label,
            ),
          ),
        ),
        h(
          'div',
          { className: 'xb-inline-legend' },
          ...[
            ['sell', summary.sellPrice],
            ['buy', summary.buyPrice],
            ['sensitivity', summary.sensitivityPrice],
          ]
            .filter(([, value]) => finite(value) !== null)
            .map(([label, value]) =>
              h('span', { key: label }, `${hurdlePercent(summary.hurdles?.[label])} ${price(value, summary.priceCurrency)}`),
            ),
        ),
      )
    }

    function MetricForecastChart({ summary, t, scenario, showAllScenarios, showForecast }) {
      const kind = summary.sector === 'financial' ? 'roe' : summary.sector === 'energy' ? 'fcf' : 'eps'
      const history = Array.isArray(summary.history) ? summary.history : []
      const forecast = summary.forecast || {}
      if (!history.length) return null
      const keys = showAllScenarios ? ['low', 'base', 'high'] : [scenario]
      const baseForecast = forecast.base || []
      const hasForecast = showForecast && baseForecast.length > 0
      const count = history.length + (hasForecast ? baseForecast.length : 0)
      const width = 720
      const height = 280
      const pad = { left: 48, right: 20, top: 20, bottom: 34 }
      const xOf = (index) => pad.left + (index / Math.max(1, count - 1)) * (width - pad.left - pad.right)
      const allValues = [
        ...history.map((row) => finite(row[kind])),
        ...(hasForecast
          ? keys.flatMap((key) => (forecast[key] || []).map((row) => finite(row[kind])))
          : []),
      ].filter((value) => value !== null)
      if (!allValues.length) return null
      const rawMin = Math.min(...allValues)
      const rawMax = Math.max(...allValues)
      const min = kind === 'roe' ? rawMin - 0.02 : rawMin - (rawMax - rawMin) * 0.10
      const max = kind === 'roe' ? rawMax + 0.02 : rawMax + (rawMax - rawMin) * 0.10
      const yOf = (value) =>
        pad.top + (1 - (value - min) / Math.max(1e-9, max - min)) * (height - pad.top - pad.bottom)
      const historyPoints = history.map((row, index) => ({
        x: xOf(index),
        y: Number.isFinite(finite(row[kind])) ? yOf(finite(row[kind])) : NaN,
      }))
      const forecastPoints = {}
      for (const key of keys) {
        forecastPoints[key] = (forecast[key] || []).map((row, index) => ({
          x: xOf(history.length + index),
          y: Number.isFinite(finite(row[kind])) ? yOf(finite(row[kind])) : NaN,
        }))
      }
      const ticks = niceTicks(min, max, 4)
      const labelEvery = count > 11 ? 2 : 1
      return h(
        ChartFrame,
        {
          title: kind === 'roe' ? t('chartRoeTitle') : kind === 'fcf' ? t('chartFcfTitle') : t('chartEpsTitle'),
          question: t('chartForecastQuestion'),
          note: t('chartForecastNote'),
        },
        h(Legend, {
          items: [
            { label: t('actual'), color: '#334155' },
            ...(showForecast
              ? [
                  { label: t('base'), color: SCENARIO_COLORS.base, dashed: true },
                  ...(showAllScenarios
                    ? [
                        { label: t('bear'), color: SCENARIO_COLORS.low, dashed: true },
                        { label: t('bull'), color: SCENARIO_COLORS.high, dashed: true },
                      ]
                    : []),
                ]
              : []),
          ],
        }),
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img', 'aria-label': t('chartForecastQuestion') },
          ticks.map((tick) =>
            h(
              'g',
              { key: `ytick-${tick}` },
              h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: yOf(tick),
                y2: yOf(tick),
                stroke: 'currentColor',
                strokeOpacity: 0.08,
              }),
              h(
                'text',
                {
                  x: pad.left - 7,
                  y: yOf(tick),
                  textAnchor: 'end',
                  dominantBaseline: 'middle',
                  className: 'xb-axis-text',
                },
                metricAxis(tick, kind),
              ),
            ),
          ),
          hasForecast
            ? h('rect', {
                x: xOf(history.length - 0.5),
                y: pad.top,
                width: width - pad.right - xOf(history.length - 0.5),
                height: height - pad.top - pad.bottom,
                fill: 'currentColor',
                fillOpacity: 0.025,
              })
            : null,
          hasForecast
            ? h('line', {
                x1: xOf(history.length - 0.5),
                x2: xOf(history.length - 0.5),
                y1: pad.top,
                y2: height - pad.bottom,
                stroke: 'currentColor',
                strokeOpacity: 0.28,
                strokeDasharray: '4 4',
              })
            : null,
          h('path', {
            d: linePath(historyPoints, (point) => point.x, (point) => point.y),
            fill: 'none',
            stroke: '#334155',
            strokeWidth: 2.2,
          }),
          hasForecast
            ? Object.entries(forecastPoints).map(([key, points]) =>
                h('path', {
                  key,
                  d: linePath(points, (point) => point.x, (point) => point.y),
                  fill: 'none',
                  stroke: SCENARIO_COLORS[key] || '#4d6bfe',
                  strokeWidth: key === scenario ? 2.4 : 1.4,
                  strokeDasharray: '6 4',
                  strokeOpacity: key === scenario ? 0.95 : 0.55,
                }),
              )
            : null,
          history.map((row, index) =>
            index % labelEvery === 0 || index === history.length - 1
              ? h(
                  'text',
                  {
                    key: `x-${row.year}`,
                    x: xOf(index),
                    y: height - 10,
                    textAnchor: 'middle',
                    className: 'xb-axis-text',
                  },
                  String(row.year),
                )
              : null,
          ),
          hasForecast
            ? baseForecast.map((row, index) =>
                index % labelEvery === 0 || index === baseForecast.length - 1
                  ? h(
                      'text',
                      {
                        key: `f-${row.year}`,
                        x: xOf(history.length + index),
                        y: height - 10,
                        textAnchor: 'middle',
                        className: 'xb-axis-text',
                      },
                      `${row.year}E`,
                    )
                  : null,
              )
            : null,
        ),
      )
    }

    function BvpsDpsPanel({ summary, field, label, t, scenario, showAllScenarios, showForecast, color }) {
      const history = Array.isArray(summary.history) ? summary.history : []
      const forecast = summary.forecast || {}
      const keys = showAllScenarios ? ['low', 'base', 'high'] : [scenario]
      const baseForecast = forecast.base || []
      const hasForecast = showForecast && baseForecast.length > 0
      const count = history.length + (hasForecast ? baseForecast.length : 0)
      const width = 350
      const height = 230
      const pad = { left: 40, right: 12, top: 20, bottom: 28 }
      const xOf = (index) => pad.left + (index / Math.max(1, count - 1)) * (width - pad.left - pad.right)
      const allValues = [
        ...history.map((row) => finite(row[field])),
        ...(hasForecast
          ? keys.flatMap((key) => (forecast[key] || []).map((row) => finite(row[field])))
          : []),
      ].filter((value) => value !== null)
      if (!allValues.length) return null
      const max = Math.max(...allValues) * 1.10
      const min = 0
      const yOf = (value) =>
        pad.top + (1 - (value - min) / Math.max(1e-9, max - min)) * (height - pad.top - pad.bottom)
      const historyPoints = history.map((row, index) => ({
        x: xOf(index),
        y: Number.isFinite(finite(row[field])) ? yOf(finite(row[field])) : NaN,
      }))
      const forecastPoints = {}
      for (const key of keys) {
        forecastPoints[key] = (forecast[key] || []).map((row, index) => ({
          x: xOf(history.length + index),
          y: Number.isFinite(finite(row[field])) ? yOf(finite(row[field])) : NaN,
        }))
      }
      return h(
        'div',
        { className: 'xb-subchart' },
        h('div', { className: 'xb-subchart-title' }, label),
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img', 'aria-label': label },
          niceTicks(min, max, 4).map((tick) =>
            h(
              'g',
              { key: `ytick-${tick}` },
              h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: yOf(tick),
                y2: yOf(tick),
                stroke: 'currentColor',
                strokeOpacity: 0.08,
              }),
              h(
                'text',
                {
                  x: pad.left - 6,
                  y: yOf(tick),
                  textAnchor: 'end',
                  dominantBaseline: 'middle',
                  className: 'xb-axis-text',
                },
                tick.toFixed(tick >= 10 ? 0 : 1),
              ),
            ),
          ),
          hasForecast
            ? h('line', {
                x1: xOf(history.length - 0.5),
                x2: xOf(history.length - 0.5),
                y1: pad.top,
                y2: height - pad.bottom,
                stroke: 'currentColor',
                strokeOpacity: 0.28,
                strokeDasharray: '4 4',
              })
            : null,
          h('path', {
            d: linePath(historyPoints, (point) => point.x, (point) => point.y),
            fill: 'none',
            stroke: color,
            strokeWidth: 2.2,
          }),
          hasForecast
            ? Object.entries(forecastPoints).map(([key, points]) =>
                h('path', {
                  key,
                  d: linePath(points, (point) => point.x, (point) => point.y),
                  fill: 'none',
                  stroke: SCENARIO_COLORS[key] || color,
                  strokeWidth: key === scenario ? 2.2 : 1.2,
                  strokeDasharray: '5 4',
                  strokeOpacity: key === scenario ? 0.95 : 0.5,
                }),
              )
            : null,
          history.map((row, index) =>
            index % 2 === 0 || index === history.length - 1
              ? h(
                  'text',
                  {
                    key: `x-${row.year}`,
                    x: xOf(index),
                    y: height - 9,
                    textAnchor: 'middle',
                    className: 'xb-axis-text',
                  },
                  String(row.year).slice(2),
                )
              : null,
          ),
          hasForecast
            ? baseForecast.map((row, index) =>
                index % 2 === 0 || index === baseForecast.length - 1
                  ? h(
                      'text',
                      {
                        key: `f-${row.year}`,
                        x: xOf(history.length + index),
                        y: height - 9,
                        textAnchor: 'middle',
                        className: 'xb-axis-text',
                      },
                      `${String(row.year).slice(2)}E`,
                    )
                  : null,
              )
            : null,
        ),
      )
    }

    function BvpsDpsChart({ summary, t, scenario, showAllScenarios, showForecast }) {
      return h(
        ChartFrame,
        {
          title: t('chartBvpsTitle'),
          question: summary.terminalMode === 'finite_explicit_zero' ? t('finiteBasis') : t('chartBvpsQuestion'),
          note: t('chartBvpsNote'),
          wide: true,
        },
        h(Legend, {
          items: [
            { label: t('actual'), color: '#4d6bfe' },
            ...(showForecast
              ? [
                  { label: t('base'), color: SCENARIO_COLORS.base, dashed: true },
                  ...(showAllScenarios
                    ? [
                        { label: t('bear'), color: SCENARIO_COLORS.low, dashed: true },
                        { label: t('bull'), color: SCENARIO_COLORS.high, dashed: true },
                      ]
                    : []),
                ]
              : []),
          ],
        }),
        h(
          'div',
          { className: 'xb-subcharts' },
          h(BvpsDpsPanel, {
            summary,
            field: 'bvps',
            label: 'BVPS',
            t,
            scenario,
            showAllScenarios,
            showForecast,
            color: '#4d6bfe',
          }),
          h(BvpsDpsPanel, {
            summary,
            field: 'dps',
            label: 'DPS',
            t,
            scenario,
            showAllScenarios,
            showForecast,
            color: '#c47f17',
          }),
        ),
      )
    }

    function TsrWaterfall({ summary, t }) {
      const target = summary.targetMetrics
      if (!target) return null
      const financial = summary.sector === 'financial'
      const growth = finite(financial ? target.bvpsCagr : target.epsCagr)
      const dividend = finite(target.dividend)
      const multiple = finite(financial ? target.pbChange : target.peChange)
      const total = finite(target.tsr)
      if ([growth, dividend, multiple, total].some((value) => value === null)) return null
      const residual = total - (growth + dividend + multiple)
      const items = [
        { label: financial ? t('tsrBvps') : t('tsrEps'), value: growth, color: '#4d6bfe' },
        { label: t('tsrDividend'), value: dividend, color: '#22a06b' },
        { label: financial ? t('tsrPb') : t('tsrPe'), value: multiple, color: multiple >= 0 ? '#c47f17' : '#d9534f' },
      ]
      if (Math.abs(residual) > 0.005) {
        items.push({ label: t('tsrResidual'), value: residual, color: '#8a8f99' })
      }
      const width = 720
      const height = 250
      const pad = { left: 44, right: 18, top: 20, bottom: 40 }
      let cumulative = 0
      const levels = [0]
      for (const item of items) {
        cumulative += item.value
        levels.push(cumulative)
      }
      levels.push(total)
      const min = Math.min(...levels, 0)
      const max = Math.max(...levels, 0)
      const span = Math.max(0.01, max - min)
      const yOf = (value) =>
        pad.top + (1 - (value - (min - span * 0.08)) / (span * 1.16)) * (height - pad.top - pad.bottom)
      const categories = [...items, { label: t('tsrTotal'), value: total, color: '#12305a', total: true }]
      const slot = (width - pad.left - pad.right) / categories.length
      const barWidth = Math.min(58, slot * 0.55)
      let running = 0
      const zeroY = yOf(0)
      return h(
        ChartFrame,
        {
          title: t('chartTsrTitle'),
          question: t('chartTsrQuestion'),
          note: t('chartTsrNote'),
          wide: true,
        },
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img', 'aria-label': t('chartTsrTitle') },
          h('line', {
            x1: pad.left,
            x2: width - pad.right,
            y1: zeroY,
            y2: zeroY,
            stroke: 'currentColor',
            strokeOpacity: 0.3,
          }),
          categories.map((item, index) => {
            const center = pad.left + slot * (index + 0.5)
            let start = 0
            let end = item.value
            if (!item.total) {
              start = running
              end = running + item.value
              running = end
            }
            const top = yOf(Math.max(start, end))
            const bottom = yOf(Math.min(start, end))
            const heightValue = Math.max(1.5, bottom - top)
            return h(
              'g',
              { key: item.label },
              index > 0 && !item.total
                ? h('line', {
                    x1: pad.left + slot * (index - 0.5) + barWidth * 0.3,
                    x2: center - barWidth / 2,
                    y1: yOf(running - item.value),
                    y2: yOf(running - item.value),
                    stroke: 'currentColor',
                    strokeOpacity: 0.2,
                    strokeDasharray: '3 3',
                  })
                : null,
              h('rect', {
                x: center - barWidth / 2,
                y: top,
                width: barWidth,
                height: heightValue,
                rx: 3,
                fill: item.color,
                fillOpacity: item.total ? 1 : 0.82,
              }),
              h(
                'text',
                {
                  x: center,
                  y: item.value >= 0 ? top - 5 : bottom + 12,
                  textAnchor: 'middle',
                  className: 'xb-bar-label',
                },
                `${item.value >= 0 ? '+' : ''}${(item.value * 100).toFixed(1)}%`,
              ),
              h(
                'text',
                {
                  x: center,
                  y: height - 22,
                  textAnchor: 'middle',
                  className: 'xb-axis-text',
                },
                item.label,
              ),
            )
          }),
        ),
        h(
          'div',
          { className: 'xb-peer-table' },
          h(
            'table',
            { className: 'xb-table xb-table-compact' },
            h(
              'thead',
              null,
              h(
                'tr',
                null,
                h('th', null, t('company')),
                h('th', { className: 'xb-num' }, financial ? t('tsrBvps') : t('tsrEps')),
                h('th', { className: 'xb-num' }, t('tsrDividend')),
                h('th', { className: 'xb-num' }, financial ? t('tsrPb') : t('tsrPe')),
                h('th', { className: 'xb-num' }, 'TSR'),
              ),
            ),
            h(
              'tbody',
              null,
              [summary.targetMetrics, ...(summary.peerMetrics || []).slice(0, 3)].filter(Boolean).map((row) =>
                h(
                  'tr',
                  { key: row.key, className: row.key === summary.symbol ? 'xb-row-base' : '' },
                  h('td', null, row.name),
                  h('td', { className: 'xb-num' }, pct(financial ? row.bvpsCagr : row.epsCagr)),
                  h('td', { className: 'xb-num' }, pct(row.dividend)),
                  h('td', { className: 'xb-num' }, pct(financial ? row.pbChange : row.peChange)),
                  h('td', { className: 'xb-num' }, pct(row.tsr)),
                ),
              ),
            ),
          ),
        ),
      )
    }

    function PeerComparison({ summary, t, marketFilter }) {
      const digits = summary.driverModel?.profile === 'tech_cycle' ? 2 : 1
      const target = summary.targetMetrics
      if (!target) return null
      const peers = (summary.peerMetrics || []).filter(
        (peer) => marketFilter === 'ALL' || peer.market === marketFilter,
      )
      const medianOf = (key) => {
        const values = peers.map((peer) => Number(peer[key])).filter(Number.isFinite).sort((a, b) => a - b)
        if (!values.length) return null
        const mid = Math.floor(values.length / 2)
        return values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2
      }
      const relative = (key, premiumLabel) => {
        const peerMedian = medianOf(key)
        const own = Number(target[key])
        if (!Number.isFinite(own) || peerMedian === null || peerMedian === 0) return null
        const delta = own / peerMedian - 1
        const word =
          premiumLabel
            ? delta >= 0
              ? t('peerPremium')
              : t('peerDiscount')
            : delta >= 0
              ? t('peerAbove')
              : t('peerBelow')
        return { own, peerMedian, delta, word }
      }
      if (!peers.length) {
        return h(
          'section',
          { className: 'xb-section xb-peer-comparison' },
          h('h2', { className: 'xb-section-title' }, t('peerComparison')),
          h('p', { className: 'xb-peer-empty' }, t('peerEmpty')),
          h('p', { className: 'xb-param-line' }, t('peerScopeHint')),
        )
      }
      const cards = [
        ['peerIndustry', 'revenueCagr', t('peerRevenue'), false],
        ['peerIndustry', 'avgRoe', t('peerRoe'), false],
        ['peerRelative', 'currentPe', t('peerPe'), true],
        ['peerRelative', 'currentPb', t('peerPb'), true],
      ]
      return h(
        'section',
        { className: 'xb-section xb-peer-comparison' },
        h('h2', { className: 'xb-section-title' }, t('peerComparison')),
        h(
          'div',
          { className: 'xb-peer-cards' },
          cards.map(([, key, label, premium]) => {
            const rel = relative(key, premium)
            return h(
              'div',
              { key, className: 'xb-peer-card' },
              h('span', null, label),
              h('strong', null, key === 'currentPe' || key === 'currentPb' ? multiple(rel?.own,digits) : pct(rel?.own,digits)),
              h(
                'small',
                null,
                rel
                  ? `${rel.word} ${Math.abs(rel.delta * 100).toFixed(digits===2?2:0)}% · ${t('peerMedian')} ${
                      key === 'currentPe' || key === 'currentPb' ? multiple(rel.peerMedian,digits) : pct(rel.peerMedian,digits)
                    }`
                  : '—',
              ),
            )
          }),
        ),
        h(
          'div',
          { className: 'xb-table-wrap' },
          h(
            'table',
            { className: 'xb-table xb-table-compact' },
            h(
              'thead',
              null,
              h(
                'tr',
                null,
                h('th', null, t('company')),
                h('th', null, t('peerTableMarket')),
                h('th', { className: 'xb-num' }, t('peerRevenue')),
                h('th', { className: 'xb-num' }, t('peerRoe')),
                h('th', { className: 'xb-num' }, t('peerPe')),
                h('th', { className: 'xb-num' }, t('peerPb')),
                h('th', { className: 'xb-num' }, t('peerTsr')),
              ),
            ),
            h(
              'tbody',
              null,
              [target, ...peers].map((row) =>
                h(
                  'tr',
                  { key: row.key, className: row.key === target.key ? 'xb-row-base' : '' },
                  h('td', null, row.name),
                  h('td', null, row.market || '—'),
                  h('td', { className: 'xb-num' }, pct(row.revenueCagr,digits)),
                  h('td', { className: 'xb-num' }, pct(row.avgRoe,digits)),
                  h('td', { className: 'xb-num' }, multiple(row.currentPe,digits)),
                  h('td', { className: 'xb-num' }, multiple(row.currentPb,digits)),
                  h('td', { className: 'xb-num' }, pct(row.tsr,digits)),
                ),
              ),
            ),
          ),
        ),
        h('p', { className: 'xb-param-line' }, t('peerScopeHint')),
      )
    }

    function PeerScatter({ summary, t, marketFilter }) {
      const target = summary.targetMetrics
      if (!target) return null
      const financial = summary.sector === 'financial'
      const xKey = financial ? 'bvpsCagr' : 'epsCagr'
      const yKey = financial ? 'currentPb' : 'currentPe'
      const peers = (summary.peerMetrics || []).filter(
        (peer) => marketFilter === 'ALL' || peer.market === marketFilter,
      )
      const points = [target, ...peers].filter(
        (point) => finite(point[xKey]) !== null && finite(point[yKey]) !== null,
      )
      if (!points.length) return null
      const width = 640
      const height = 340
      const pad = { left: 52, right: 24, top: 24, bottom: 46 }
      const xs = points.map((point) => finite(point[xKey]))
      const ys = points.map((point) => finite(point[yKey]))
      const xMin = Math.min(...xs, 0) - 0.01
      const xMax = Math.max(...xs) + 0.01
      const yMin = 0
      const yMax = Math.max(...ys) * 1.12
      const xOf = (value) =>
        pad.left + ((value - xMin) / Math.max(1e-9, xMax - xMin)) * (width - pad.left - pad.right)
      const yOf = (value) =>
        pad.top + (1 - (value - yMin) / Math.max(1e-9, yMax - yMin)) * (height - pad.top - pad.bottom)
      const xticks = niceTicks(xMin, xMax, 4)
      const yticks = niceTicks(yMin, yMax, 4)
      return h(
        ChartFrame,
        {
          title: t('chartPeerTitle'),
          question: t('chartPeerQuestion'),
          note: t('chartPeerNote'),
        },
        h(
          'div',
          { className: 'xb-chart-tools' },
          ['ALL', 'A', 'HK', 'US', 'SG', 'JP'].map((market) =>
            h(
              'span',
              { key: market, className: `xb-legend-market${market === marketFilter ? ' xb-legend-market-on' : ''}` },
              market === 'ALL' ? t('all') : market,
            ),
          ),
        ),
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img', 'aria-label': t('chartPeerTitle') },
          xticks.map((tick) =>
            h(
              'g',
              { key: `xtick-${tick}` },
              h('line', {
                x1: xOf(tick),
                x2: xOf(tick),
                y1: pad.top,
                y2: height - pad.bottom,
                stroke: 'currentColor',
                strokeOpacity: 0.07,
              }),
              h(
                'text',
                {
                  x: xOf(tick),
                  y: height - 24,
                  textAnchor: 'middle',
                  className: 'xb-axis-text',
                },
                `${(tick * 100).toFixed(1)}%`,
              ),
            ),
          ),
          yticks.map((tick) =>
            h(
              'g',
              { key: `ytick-${tick}` },
              h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: yOf(tick),
                y2: yOf(tick),
                stroke: 'currentColor',
                strokeOpacity: 0.07,
              }),
              h(
                'text',
                {
                  x: pad.left - 8,
                  y: yOf(tick),
                  textAnchor: 'end',
                  dominantBaseline: 'middle',
                  className: 'xb-axis-text',
                },
                tick.toFixed(1),
              ),
            ),
          ),
          h(
            'text',
            {
              x: width / 2,
              y: height - 5,
              textAnchor: 'middle',
              className: 'xb-axis-label',
            },
            financial ? t('peerXBvps') : t('peerXEps'),
          ),
          h(
            'text',
            {
              x: 12,
              y: height / 2,
              textAnchor: 'middle',
              transform: `rotate(-90 12 ${height / 2})`,
              className: 'xb-axis-label',
            },
            financial ? t('peerYPb') : t('peerYPe'),
          ),
          points.map((point, index) => {
            const x = xOf(finite(point[xKey]))
            const y = yOf(finite(point[yKey]))
            const radius = Math.max(4.5, Math.min(11, 4.5 + (finite(point.avgRoe) || 0) * 35))
            const isTarget = point.key === summary.symbol
            return h(
              'g',
              { key: point.key || index },
              isTarget
                ? h('circle', {
                    cx: x,
                    cy: y,
                    r: radius + 4,
                    fill: 'none',
                    stroke: '#d9534f',
                    strokeWidth: 2,
                    strokeDasharray: '3 2',
                  })
                : null,
              h('circle', {
                cx: x,
                cy: y,
                r: radius,
                fill: MARKET_COLORS[point.market] || '#4d6bfe',
                fillOpacity: isTarget ? 0.95 : 0.72,
                stroke: 'var(--dsw-alias-bg-layer-1, #fff)',
                strokeWidth: 1.5,
              }),
              h(
                'text',
                {
                  x: x + radius + 3,
                  y: y + 3,
                  className: `xb-point-label${isTarget ? ' xb-point-target' : ''}`,
                },
                point.name,
              ),
            )
          }),
        ),
        h(Legend, {
          items: ['A', 'HK', 'US', 'SG', 'JP'].map((market) => ({
            label: market,
            color: MARKET_COLORS[market],
          })),
        }),
      )
    }

    function PeerTrajectoryChart({ summary, t, marketFilter }) {
      const data = summary.trajectories
      if (!data || !Array.isArray(data.companies) || !data.companies.length) return null
      const targetKey = summary.symbol
      const companies = data.companies.filter(
        (company) =>
          company.key === targetKey ||
          marketFilter === 'ALL' ||
          company.market === marketFilter,
      )
      if (!companies.length) {
        return h(
          'section',
          { className: 'xb-section xb-peer-comparison' },
          h('h2', { className: 'xb-section-title' }, t('chartPeerTrajectoryTitle', { metric: data.metric })),
          h('p', { className: 'xb-peer-empty' }, t('peerTrajectoryEmpty')),
        )
      }
      const years = [...new Set(companies.flatMap((company) => (company.points || []).map((point) => point.year)))].sort(
        (a, b) => a - b,
      )
      const values = companies.flatMap((company) =>
        (company.points || []).map((point) => finite(point.index)).filter((value) => value !== null),
      )
      if (!years.length || !values.length) return null
      const min = Math.max(0, Math.min(...values) - 5)
      const max = Math.max(...values) + 5
      const width = 760
      const height = 300
      const pad = { left: 46, right: 22, top: 22, bottom: 42 }
      const xOf = (index) =>
        pad.left + (index / Math.max(1, years.length - 1)) * (width - pad.left - pad.right)
      const yOf = (value) =>
        pad.top + (1 - (value - min) / Math.max(1e-9, max - min)) * (height - pad.top - pad.bottom)
      const colors = ['#4d6bfe', '#c47f17', '#22a06b', '#b24b8f', '#7a5af8', '#0e8f9e', '#d9534f']
      const series = companies.map((company, index) => {
        const byYear = new Map((company.points || []).map((point) => [point.year, finite(point.index)]))
        const path = years
          .map((year, yearIndex) => {
            const value = byYear.get(year)
            return value === null || value === undefined ? null : `${xOf(yearIndex)},${yOf(value)}`
          })
          .filter(Boolean)
        return {
          key: company.key,
          name: company.name,
          color: colors[index % colors.length],
          target: company.key === targetKey,
          path: path.join(' '),
          points: path.join(' '),
        }
      })
      const tickYears = years.filter((_, index) => index % Math.max(1, Math.ceil(years.length / 7)) === 0)
      return h(
        ChartFrame,
        {
          title: t('chartPeerTrajectoryTitle', { metric: data.metric }),
          question: t('chartPeerTrajectoryQuestion'),
          note: t('chartPeerTrajectoryNote'),
          wide: true,
        },
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img' },
          [0, 25, 50, 75, 100].map((ratio) => {
            const value = min + ((max - min) * ratio) / 100
            return h(
              'g',
              { key: ratio },
              h('line', {
                x1: pad.left,
                x2: width - pad.right,
                y1: yOf(value),
                y2: yOf(value),
                stroke: 'currentColor',
                strokeOpacity: 0.12,
              }),
              h(
                'text',
                { x: 4, y: yOf(value) + 3, className: 'xb-axis-text' },
                value.toFixed(0),
              ),
            )
          }),
          tickYears.map((year, index) =>
            h(
              'text',
              {
                key: year,
                x: xOf(years.indexOf(year)),
                y: height - 18,
                textAnchor: 'middle',
                className: 'xb-axis-text',
              },
              String(year),
            ),
          ),
          series.map((line) =>
            line.path
              ? h('polyline', {
                  key: line.key,
                  points: line.path,
                  fill: 'none',
                  stroke: line.color,
                  strokeWidth: line.target ? 3.2 : 1.8,
                  strokeOpacity: line.target ? 1 : 0.78,
                  strokeLinejoin: 'round',
                  strokeLinecap: 'round',
                })
              : null,
          ),
          series.map((line) => {
            const last = line.points.split(' ').filter(Boolean).at(-1)
            if (!last) return null
            const [x, y] = last.split(',').map(Number)
            return h(
              'g',
              { key: `${line.key}-label` },
              h('circle', { cx: x, cy: y, r: 3, fill: line.color }),
              h(
                'text',
                {
                  x: x + 4,
                  y: y - 4,
                  className: 'xb-point-label',
                  fill: line.color,
                },
                line.name,
              ),
            )
          }),
        ),
        h(
          'div',
          { className: 'xb-legend' },
          series.map((line) =>
            h(
              'span',
              { key: line.key, className: 'xb-legend-item' },
              h('span', {
                className: 'xb-legend-swatch',
                style: { background: line.color, height: line.target ? '4px' : '2px' },
              }),
              line.name,
            ),
          ),
        ),
      )
    }

    function NavIcon({ size = 16 }) {
      return h(
        'svg',
        { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('path', {
          d: 'M4 19.5V5.5M4 19.5h16',
          stroke: 'currentColor',
          strokeWidth: 1.5,
          strokeLinecap: 'round',
          strokeOpacity: 0.65,
        }),
        h('rect', { x: 7, y: 11, width: 3.2, height: 5.2, rx: 0.8, fill: 'currentColor' }),
        h('path', { d: 'M8.6 8.4v2.6M8.6 16.2v2.1', stroke: 'currentColor', strokeWidth: 1.4, strokeLinecap: 'round' }),
        h('rect', { x: 12.4, y: 7.8, width: 3.2, height: 8.4, rx: 0.8, fill: 'currentColor', fillOpacity: 0.7 }),
        h('path', { d: 'M14 5.2v2.6M14 16.2v2.2', stroke: 'currentColor', strokeWidth: 1.4, strokeLinecap: 'round' }),
        h('rect', { x: 17.8, y: 10.2, width: 3.2, height: 4.2, rx: 0.8, fill: 'currentColor', fillOpacity: 0.45 }),
        h('path', { d: 'M19.4 7.6v2.6M19.4 14.4v2.2', stroke: 'currentColor', strokeWidth: 1.4, strokeLinecap: 'round' }),
      )
    }

    function Metric({ label, value, hint, tone }) {
      return h(
        'div',
        { className: `xb-metric${tone ? ` xb-metric-${tone}` : ''}` },
        h('span', { className: 'xb-metric-label' }, label),
        h('strong', { className: 'xb-metric-value' }, value),
        hint ? h('span', { className: 'xb-metric-hint' }, hint) : null,
      )
    }

    function scenarioLabel(item, language) {
      if (item.key === 'low') return language === 'zh' ? '悲观' : 'Bear'
      if (item.key === 'high') return language === 'zh' ? '乐观' : 'Bull'
      return language === 'zh' ? '基准' : 'Base'
    }

    function assumptionLabel(key, t) {
      const map = {
        revenue_growth: 'assumptionRevenue',
        net_margin: 'assumptionMargin',
        payout: 'assumptionPayout',
        roe: 'assumptionRoe',
        fcf_conversion: 'assumptionFcf',
      }
      if (key === 'perpetual_growth') return '永续增长 g'
      return map[key] ? t(map[key]) : key
    }

    function assumptionValue(key, value) {
      if (!Number.isFinite(value)) return '—'
      return pct(value)
    }

    const dividendLabel = summary => summary.fixedDividends ? '固定派息现值' : summary.finiteDistributions ? '有限期股息现值' : null

    function GrowthUnmodelledPanel({ summary, result }) {
      const model = summary.driverModel, implied = model.techImpliedGrowth || {}, guard = model.growthGuard || {}
      return h('section', { className: 'xb-result xb-print-area xb-growth-unmodelled', 'data-status': 'growth_unmodelled' },
        h(CaveatBanner, { caveats: summary.caveats }),
        h('h2', null, `${summary.name || summary.symbol} · 增长路径尚未建模`),
        h('strong', { role: 'status' }, implied.conclusion),
        h('p', null, `当前行情：${price(summary.currentPrice, summary.priceCurrency)}；仅作市场参考`),
        h('p', null, `触发条件：${(guard.triggers || []).join('；')}`),
        h('p', null, `需要补充：${(guard.required_data || []).join('、')}`),
        guard.calculation_reason ? h('p', null, `原计算缺口：${guard.calculation_reason}`) : null,
        h('p', null, '隐含θ是g2联动的首期反解，作为诊断保留，不构成可定价结论。'),
        result?.report ? h('details', null, h('summary', null, '参数来源与报告'), ...renderMarkdown(result.report)) : null)
    }

    function TechMetrics({ summary }) {
      if (summary.driverModel.status === 'growth_unmodelled') return null
      const implied = summary.driverModel.techImpliedGrowth || {}, band = summary.driverModel.priceRange || {}
      const percent = value => Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : '—'
      return h('div', { style: { display: 'contents' } },
        h(Metric, { label: '现价隐含增长', value: percent(implied.implied_g1),
          hint: `你的假设 ${percent(implied.assumed_g1)} · g2联动` }),
        band.status === 'ok' ? h(Metric, { label: '7%对应价区间',
          value: h('span', { className: 'xb-tech-range' }, ...['low','high'].map((key,i)=>
            h('span', { key }, h('small', null, i ? '上界' : '下界'), price(band[key], summary.priceCurrency)))),
          hint: 'g1 ±20% · 固定g2' }) : null)
    }

    function TechPanel({ summary, result, t, language = 'zh' }) {
      const model = summary.driverModel, band = model.priceRange || {}, inputs = model.scenarios || {}
      const base = inputs.base?.calibration?.[0] || {}, valid = model.status === 'ok'
      const percent = v => Number.isFinite(v) ? `${(v*100).toFixed(2)}%` : '未提供'
      const fields = [['g1','首期增长 g1'],['g2','次期增长 g2'],['gN','归一化增长 gN'],['marginN','稳态净利率'],
        ['cfo_ratio','CFO / 收入'],['capex_ratio','capex / 收入'],['perpetual_growth','永续增长']]
      const section = (key,title,...content) => h('section', { className: 'xb-reit-section', 'data-tech-section': key }, h('h3', null, title), ...content)
      const values = summary.charts?.valuation?.scenarios?.base?.values || {}
      const gap = model.techImpliedGrowth?.reason || '缺少同口径现金消耗路径与融资依据'
      return h('div', { className: 'xb-result xb-print-area xb-tech', 'data-status': model.status },
        h(CaveatBanner, { caveats: summary.caveats }),
        h('header', { className: 'xb-company' }, h('div', null,
          h('h2', { className: 'xb-company-name' }, summary.name),
          h('p', { className: 'xb-company-meta' }, `${summary.symbol} · ${summary.priceCurrency} · 报价 `,
            h('time', { className: 'xb-tech-date', dateTime: summary.asOf }, summary.asOf))),
          h('button', { type: 'button', className: 'xb-print-button xb-no-print', onClick: ()=>window.print() }, '导出 PDF')),
        h(Verdict, { summary, t, language }),
        h(ShareBridgeNote, { caveats: summary.caveats }),
        !valid ? h('aside', { className: 'xb-growth-warning', role: 'status' }, h('strong', null, '未估值 · 缺少现金与融资依据'), h('p', null, gap)) : null,
        section('metrics','核心指标', h('div', { className: 'xb-metrics' },
          h(Metric, { label: '当前价', value: price(summary.currentPrice,summary.priceCurrency), hint: summary.asOf }),
          h(TechMetrics, { summary }),
          valid ? h(Metric, { label: '7%基准参考价', value: price(band.base,summary.priceCurrency), hint: '单点值仅作参考' }) : null,
          ...[['g1','模型假设 g1','默认锚为三年收入CAGR'],['marginN','稳态净利率','最近三年中位数'],
            ['cfo_ratio','CFO / 收入','最近三年中位数'],['capex_ratio','capex / 收入','按经营模式校准']].map(([key,label,hint])=>
              h(Metric, { key, label, value: percent(base[key]?.value), hint })))),
        section('prices','价格与 hurdle', valid ? h('div', { className: 'xb-tech-charts' },
          h(ValueChart, { summary, t, activeScenario: 'base' }),
          h('div', { className: 'xb-chart' }, h('h4', null, '基准情景 · 折现率与每股现值'),
            h(KpiLineChart, { label: '基准 hurdle 价格', unit: summary.priceCurrency,
              points: Object.entries(values).map(([rate,value])=>({ x:Number(rate),period:percent(Number(rate)),value:value.quote })) }),
            h('p', { className: 'xb-chart-note' }, '采用已保存的同一模型价格；折现率越高，对应现值越低。')))
          : h('p', null, '现金路径尚未成立，不生成 hurdle 价格与估值图。')),
        section('peers','同行对照', h(PeerComparison, { summary, t, marketFilter: 'ALL' })),
        section('scenarios','三情景参考', valid ? h(ScenarioTable, { summary, t, language }) : h('p', null, '三情景价格未生成；下方保留各情景假设。')),
        section('assumptions','假设与来源', h('p', null, '反解θ时g2联动；±20%价格区间仍固定g2。研究假设不代表公司指引。'),
          h('div', { className: 'xb-table-wrap', tabIndex: 0, 'aria-label': '科技假设表，可横向滚动' },
            h('table', { className: 'xb-table xb-tech-assumptions' },
              h('thead', null, h('tr', null, ...['参数','悲观','基准','乐观','基准来源'].map(label=>h('th', { key:label },label)))),
              h('tbody', null, ...fields.map(([key,label])=>h('tr', { key }, h('td', null,label),
                ...['low','base','high'].map(s=>h('td', { key:s, className:'xb-num' },percent(inputs[s]?.drivers?.[key]))),
                h('td', { className:'xb-tech-evidence' }, h('details', null, h('summary', null, ({data:'数据',default:'默认研究假设',user:'用户输入'})[base[key]?.origin] || '来源'),
                  h('p', null,base[key]?.source || '未提供')))))))),
          h('p', { className:'xb-tech-candidates' }, '增长候选（两次年度同比 / 三年CAGR）：', (base.g1?.candidates || []).map(percent).join(' / '))),
        section('report','完整报告', h('details', { className: 'xb-report' }, h('summary', null, '展开报告与逐年现金路径'),
          h('div', { className: 'xb-report-content' }, ...renderMarkdown(result?.report || '报告未提供')))))
    }

    function Verdict({ summary, t, language }) {
      if (summary.referenceOnly) {
        return h('section', { className: 'xb-verdict' }, h('strong', null, '降级参考'),
          h('span', null, '原模型输入不足，代理现值只供核查，不形成交易区间。'))
      }
      if (summary.driverModel?.profile === 'tech_cycle') {
        const implied = summary.driverModel.techImpliedGrowth || {}
        return h('section', { className: 'xb-verdict' },
          h('p', { className: 'xb-reit-conclusion', role: 'status' },
            implied.conclusion || '科技结果缺少区间，请重新生成报告',
            h('span', { className: 'xb-reit-growth-line' }, implied.judgment || '隐含增长不可用'),
            h('span', { className: 'xb-reit-growth-line' }, '反解首期θ时g2联动；±20%价格区间仍固定g2，不是统计置信区间')))
      }
      const valuationUnavailable =
        summary.valuationBasis === 'unavailable' || summary.buyPrice == null
      const zone = summary.zone || 'unknown'
      const label = dividendLabel(summary) || (valuationUnavailable
        ? t('verdictUnavailable')
        : zone === 'buy'
          ? t('verdictBuy')
          : zone === 'hold'
            ? t('verdictHold')
            : zone === 'sell'
              ? t('verdictSell')
              : '—')
      const distance = Number(summary.distance)
      const distanceText = summary.fixedDividends ? '只折现普通股分红，末年每股分配持平，留存权益未另行计价。' : summary.finiteDistributions ? '仅计入情景中的股息和期末分配；其余留存资产未计价。' :
        !valuationUnavailable && summary.distance != null && Number.isFinite(distance)
          ? summary.distanceKind === 'drop'
            ? t('drop', { n: (distance * 100).toFixed(1) })
            : t('margin', { n: (distance * 100).toFixed(1) })
          : ''
      return h(
        'section',
        { className: `xb-verdict xb-verdict-${zone}` },
        h(
          'div',
          { className: 'xb-verdict-copy' },
          h('span', { className: 'xb-verdict-eyebrow' }, summary.symbol || ''),
          h('strong', { className: 'xb-verdict-title' }, label),
          h('span', { className: 'xb-verdict-sub' }, distanceText),
          summary.terminalMode === 'finite_explicit_zero' && h('span', { className: 'xb-verdict-sub' }, t('finiteBasis')),
        ),
        h(
          'div',
          { className: 'xb-verdict-price' },
          h('span', null, dividendLabel(summary) ? t('buyDps') : t('buyPriceLabel')),
          h('strong', null, price(summary.buyPrice, summary.priceCurrency)),
        ),
      )
    }

    function GrowthWarning({ summary, t }) {
      const diagnostics = summary.diagnostics || {}
      if (!diagnostics.trend_break) return null
      const reasons = Array.isArray(diagnostics.trend_break_reasons)
        ? diagnostics.trend_break_reasons.join('；')
        : ''
      return h(
        'section',
        { className: 'xb-growth-warning' },
        h('strong', null, `${t('growthWarning')}（历史默认诊断；当前参数见工作台）`),
        h('p', null, reasons),
      )
    }

    function GrowthQuality({ summary, t }) {
      const diagnostics = summary.diagnostics || {}
      if (['not_applicable', 'missing_revenue', 'missing_growth', 'insufficient_history'].includes(diagnostics.status)) {
        return h(
          'p',
          { className: 'xb-param-line' },
          `${t('growthQuality')}: ${diagnostics.reason || '—'}`,
        )
      }
      const rows = [
        [t('growth7y'), pct(diagnostics.reported_cagr)],
        ...(diagnostics.organic_available
          ? [['organic CAGR', pct(diagnostics.organic_cagr)]]
          : []),
        [t('growth2y'), pct(diagnostics.recent_2y_cagr)],
        [t('growthTtm'), pct(diagnostics.latest_yoy)],
        [t('growthTrendBreak'), diagnostics.trend_break ? t('growthYes') : t('growthNo')],
        [t('growthConfidence'), diagnostics.confidence || '—'],
      ]
      const bridge = diagnostics.eps_bridge || {}
      const bridgeRows = Object.keys(bridge).length
        ? [
            [t('growthRevenue'), pct(bridge.revenue_growth)],
            [t('assumptionMargin'), pct(bridge.margin_growth)],
            [t('growthEpsBridge'), pct(bridge.eps_growth)],
          ]
        : []
      const events = summary.events?.events || []
      return h(
        'div',
        { className: 'xb-growth' },
        h('h3', null, t('growthQuality')),
        h(
          'div',
          { className: 'xb-growth-grid' },
          rows.map(([label, value]) =>
            h(
              'div',
              { key: label, className: 'xb-growth-cell' },
              h('span', null, label),
              h('strong', null, value),
            ),
          ),
        ),
        events.length
          ? h(
              'p',
              { className: 'xb-param-line' },
              `${t('growthEvents')}: ${events
                .map((event) => `${event.target || event.type}（${event.status || '—'}）`)
                .join('、')}`,
            )
          : null,
        bridgeRows.length
          ? h(
              'div',
              { className: 'xb-rationale' },
              bridgeRows.map(([label, value]) =>
                h('p', { key: label }, h('strong', null, `${label}: `), value),
              ),
            )
          : null,
      )
    }

    function ScenarioTable({ summary, t, language }) {
      const rows = Array.isArray(summary.scenarios) ? summary.scenarios : []
      if (!rows.length) return null
      return h(
        'section',
        { className: 'xb-section' },
        h('h2', { className: 'xb-section-title' }, t('scenarios')),
        h(
          'div',
          { className: 'xb-table-wrap' },
          h(
            'table',
            { className: 'xb-table' },
            h(
              'thead',
              null,
              h(
                'tr',
                null,
                h('th', null, t('scenario')),
                h('th', { className: 'xb-num' }, dividendLabel(summary) ? t('buyDps') : t('buy')),
                h('th', { className: 'xb-num' }, dividendLabel(summary) ? t('sellDps') : t('sell')),
                h('th', { className: 'xb-num' }, t('sensitivity')),
              ),
            ),
            h(
              'tbody',
              null,
              rows.map((row) =>
                h(
                  'tr',
                  { key: row.key, className: row.key === 'base' ? 'xb-row-base' : '' },
                  h('td', null, scenarioLabel(row, language)),
                  h('td', { className: 'xb-num' }, price(row.buyPrice, summary.priceCurrency)),
                  h('td', { className: 'xb-num xb-muted' }, price(row.sellPrice, summary.priceCurrency)),
                  h('td', { className: 'xb-num xb-muted' }, price(row.sensitivityPrice, summary.priceCurrency)),
                ),
              ),
            ),
          ),
        ),
      )
    }

    function Assumptions({ summary, t }) {
      const base = summary.assumptions || {}
      const entries = Object.entries(base).filter(
        ([key, value]) =>
          Number.isFinite(Number(value)),
      )
      if (!entries.length) return null
      return h(
        'section',
        { className: 'xb-section' },
        h('h2', { className: 'xb-section-title' }, t('assumptions')),
        h(
          'div',
          { className: 'xb-chips' },
          entries.map(([key, value]) =>
            h(
              'span',
              { className: 'xb-assumption', key },
              h('span', { className: 'xb-assumption-key' }, assumptionLabel(key, t)),
              h('strong', null, assumptionValue(key, Number(value))),
            ),
          ),
        ),
      )
    }

    function ParamsPanel({ summary, t }) {
      const financial = summary.sector === 'financial'
      const peers = Array.isArray(summary.peerMetrics) ? summary.peerMetrics : []
      const warnings = Array.isArray(summary.warnings) ? summary.warnings : []
      const rationale = summary.rationale || {}
      return h(
        'details',
        { className: 'xb-params' },
        h('summary', null, t('paramsTitle')),
        h(GrowthQuality, { summary, t }),
        summary.priceCurrency !== 'CNY' && summary.fxSource
          ? h('p', { className: 'xb-muted' }, summary.fxSource) : null,
        summary.ttmProvenance ? h(
          'div', { className: 'xb-rationale', 'aria-label': 'TTM来源与时点' },
          h('strong', null, 'TTM 来源与时点'),
          ...[
            ['计算方法', summary.ttmProvenance.basis],
            ['报告期截止日', summary.ttmProvenance.periodEnd],
            ['披露日期', summary.ttmProvenance.noticeDate],
            ['更新日期', summary.ttmProvenance.updateDate],
            ['来源成分', summary.ttmProvenance.components],
          ].map(([label, value]) => h('p', { key: label }, `${label}：${value ?? '未提供'}`)),
          summary.ttmProvenance.pointInTimeWarning
            ? h('p', { className: 'xb-warning' }, summary.ttmProvenance.pointInTimeWarning) : null,
        ) : null,
        h(Assumptions, { summary, t }),
        summary.terminalBasis
          ? h('p', { className: 'xb-param-line' }, `${t('paramsTerminal')}: ${summary.terminalBasis}`)
          : null,
        Object.keys(rationale).length
          ? h(
              'div',
              { className: 'xb-rationale' },
              Object.entries(rationale).map(([key, text]) =>
                h(
                  'p',
                  { key },
                  h('strong', null, `${assumptionLabel(key, t)}：`),
                  String(text),
                ),
              ),
            )
          : null,
        warnings.length
          ? h(
              'div',
              { className: 'xb-warnings' },
              h('strong', null, t('paramsWarnings')),
              h('ul', null, warnings.map((warning) => h('li', { key: warning }, String(warning)))),
            )
          : null,
        peers.length
          ? h(
              'div',
              { className: 'xb-peer-table' },
              h(
                'table',
                { className: 'xb-table xb-table-compact' },
                h(
                  'thead',
                  null,
                  h(
                    'tr',
                    null,
                    h('th', null, t('peerTableName')),
                    h('th', null, t('peerTableMarket')),
                    h('th', { className: 'xb-num' }, t('peerTableRoe')),
                    h('th', { className: 'xb-num' }, financial ? t('peerXBvps') : t('peerXEps')),
                    h('th', { className: 'xb-num' }, financial ? t('peerYPb') : t('peerYPe')),
                    h('th', { className: 'xb-num' }, t('peerTableTsr')),
                  ),
                ),
                h(
                  'tbody',
                  null,
                  [summary.targetMetrics, ...peers].filter(Boolean).map((row) =>
                    h(
                      'tr',
                      { key: row.key, className: row.key === summary.symbol ? 'xb-row-base' : '' },
                      h('td', null, row.name),
                      h('td', null, row.market),
                      h('td', { className: 'xb-num' }, pct(row.avgRoe)),
                      h(
                        'td',
                        { className: 'xb-num' },
                        pct(financial ? row.bvpsCagr : row.epsCagr),
                      ),
                      h(
                        'td',
                        { className: 'xb-num' },
                        multiple(financial ? row.currentPb : row.currentPe),
                      ),
                      h('td', { className: 'xb-num' }, pct(row.tsr)),
                    ),
                  ),
                ),
              ),
            )
          : null,
      )
    }

    function KpiLineChart({ points, unit, label, digits = 2 }) {
      const clean = points || []
      const valid = clean.filter(point => finite(point.value) !== null)
      if (valid.length < 2) return null
      const width = 720
      const height = 170
      const pad = { left: 52, right: 30, top: 18, bottom: 34 }
      const values = valid.map((point) => Number(point.value))
      const min = Math.min(...values)
      const max = Math.max(...values)
      const span = max - min || Math.abs(max) || 1
      const numericX = clean.every(point => finite(point.x) !== null)
      const xs = clean.map((point, index) => numericX ? point.x : index)
      const xmin = Math.min(...xs), xmax = Math.max(...xs)
      const x = index => pad.left + (xs[index] - xmin) * (width - pad.left - pad.right) / (xmax - xmin || 1)
      const y = (value) =>
        pad.top + ((max - value) / span) * (height - pad.top - pad.bottom)
      const path = linePath(clean.map((point, index) => ({ x: x(index), y: finite(point.value) === null ? NaN : y(Number(point.value)) })))
      const display = (value) =>
        finite(value) === null ? '—' : unit === '%' ? `${(Number(value) * 100).toFixed(1)}%` : Number(value).toFixed(digits)
      return h(
        'svg',
        {
          className: 'xb-kpi-chart',
          viewBox: `0 0 ${width} ${height}`,
          role: 'img',
          'aria-label': label,
        },
        h('line', { x1: pad.left, y1: height - pad.bottom, x2: width - pad.right, y2: height - pad.bottom }),
        h('line', { x1: pad.left, y1: pad.top, x2: pad.left, y2: height - pad.bottom }),
        h('path', { d: path, className: 'xb-kpi-line' }),
        clean.map((point, index) =>
          finite(point.value) === null ? null : h('circle', {
            key: `${point.period}-${index}`,
            cx: x(index),
            cy: y(Number(point.value)),
            r: 3,
            className: 'xb-kpi-dot',
          }),
        ),
        h('text', { x: pad.left, y: 12, className: 'xb-kpi-axis' }, display(max)),
        h('text', { x: pad.left, y: height - pad.bottom - 6, className: 'xb-kpi-axis' }, display(min)),
        numericX ? clean.map((point, index) => h('text', { key: index, x: x(index), y: height - 8, textAnchor: 'middle', className: 'xb-kpi-axis' }, point.period)) : h('text', { x: width - pad.right, y: height - 8, className: 'xb-kpi-axis', textAnchor: 'end' }, clean[clean.length - 1].period),
        h(
          'text',
          {
            x: x(clean.length - 1),
            y: finite(clean[clean.length - 1].value) === null ? 12 : Math.max(12, y(Number(clean[clean.length - 1].value)) - 7),
            className: 'xb-kpi-last',
            textAnchor: 'end',
          },
          display(clean[clean.length - 1].value),
        ),
      )
    }

    function IndustryPanel({ summary, t }) {
      const [activeMetric, setActiveMetric] = useState(null)
      const [projectPage, setProjectPage] = useState(0)
      const panel = summary?.industry
      if (!panel) return null
      const pct = (value) => (value == null ? '—' : `${(value * 100).toFixed(1)}%`)
      const valueText = (value, unit) => {
        if (value == null) return '—'
        if (unit === '%') return pct(value)
        if (unit === 'CNY/kWh') return `${Number(value).toFixed(4)} ${unit}`
        return `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })} ${unit || ''}`.trim()
      }
      const tier1 = panel.tier1 || {}
      const tier2 = panel.tier2 || {}
      const periods = Array.from(
        new Set((tier1.points || []).map((point) => point.period)),
      )
      const peerByPeriod = Object.fromEntries(
        (tier1.peer_median || []).map((point) => [point.period, point.value]),
      )
      const metrics = tier2.metrics || []
      const selectedMetric =
        metrics.find((metric) => metric.key === activeMetric) || metrics[0]
      const projects = tier2.projects || tier2.units || []
      const pageSize = 6
      const projectPages = Math.max(1, Math.ceil(projects.length / pageSize))
      const currentPage = Math.min(projectPage, projectPages - 1)
      const visibleProjects = projects.slice(
        currentPage * pageSize,
        currentPage * pageSize + pageSize,
      )
      return h(
        'div',
        { className: 'xb-industry' },
        h(
          'div',
          { className: 'xb-industry-head' },
          h('strong', null, t('industryTitle')),
          h('span', null, `${panel.profile_label || panel.profile || ''}`),
        ),
        tier1.points?.length
          ? h(
              'div',
              { className: 'xb-industry-block' },
              h('div', { className: 'xb-industry-label' }, `${tier1.label} · ${tier1.coverage}`),
              h(
                'table',
                { className: 'xb-table xb-table-compact' },
                h('thead', null, h('tr', null, h('th', null, t('year')), h('th', null, t('target')), h('th', null, t('peerMedian')))),
                h(
                  'tbody',
                  null,
                  periods.map((period) => {
                    const point = (tier1.points || []).find((item) => item.period === period)
                    return h(
                      'tr',
                      { key: period },
                      h('td', null, period),
                      h('td', null, pct(point?.value)),
                      h('td', null, pct(peerByPeriod[period])),
                    )
                  }),
                ),
              ),
              h(KpiLineChart, {
                points: tier1.points,
                unit: tier1.unit,
                label: tier1.label,
              }),
              h(
                'p',
                { className: 'xb-industry-note' },
                `${t('median')}: ${pct(tier1.median)} · ${t('trimmedMean')}: ${pct(tier1.trimmed_mean)}`,
              ),
            )
          : h(
              'p',
              { className: 'xb-industry-note' },
              tier1.reason || t('industryMissing'),
            ),
        tier2.anchors?.length
          ? h(
              'div',
              { className: 'xb-industry-block' },
              h('div', { className: 'xb-industry-label' }, t('transactionAnchors')),
              h(
                'table',
                { className: 'xb-table xb-table-compact' },
                h('tbody', null,
                  tier2.anchors.map((item) =>
                    h('tr', { key: item.key },
                      h('td', null, item.label),
                      h('td', null, valueText(item.value, item.unit)),
                      h('td', null, item.source ? `来源：${item.source}` : '来源未提供'),
                    ),
                  ),
                ),
              ),
            )
          : null,
        metrics.length
          ? h(
              'div',
              { className: 'xb-industry-block' },
              h('div', { className: 'xb-industry-label' }, t('industryTier2')),
              h(
                'div',
                { className: 'xb-kpi-tabs' },
                metrics.map((metric) =>
                  h(
                    'button',
                    {
                      key: metric.key,
                      type: 'button',
                      className: `xb-chip${selectedMetric?.key === metric.key ? ' xb-chip-active' : ''}`,
                      onClick: () => setActiveMetric(metric.key),
                    },
                    `${metric.label} · ${metric.latest == null ? '—' : valueText(metric.latest, metric.unit)}`,
                  ),
                ),
              ),
              selectedMetric
                ? h(KpiLineChart, {
                    points: selectedMetric.points || [],
                    unit: selectedMetric.unit,
                    label: selectedMetric.label,
                  })
                : null,
              selectedMetric
                ? h(
                    'p',
                    { className: 'xb-industry-note' },
                    `${selectedMetric.label} · ${selectedMetric.coverage} · ${selectedMetric.source || ''}`,
                  )
                : null,
            )
          : null,
        projects.length
          ? h(
              'div',
              { className: 'xb-industry-block' },
              h('div', { className: 'xb-industry-label' }, t('nuclearProjects')),
              h(
                'table',
                { className: 'xb-table xb-table-compact' },
                h('thead', null, h('tr', null,
                  h('th', null, t('project')),
                  h('th', null, t('unit')),
                  h('th', null, t('capacity')),
                  h('th', null, t('status')),
                  h('th', null, t('commercialDate')),
                  h('th', null, t('tariff')),
                  h('th', null, t('loadFactor')),
                )),
                h('tbody', null,
                  visibleProjects.map((project) =>
                    h('tr', { key: project.id },
                      h('td', null, project.project || project.plant || '—'),
                      h('td', null, project.unit || '—'),
                      h('td', null, project.capacity_mw == null ? '—' : `${project.capacity_mw} MW`),
                      h('td', null, project.status ? t(project.status) : '—'),
                      h('td', null, project.commercial_date || '—'),
                      h('td', null, project.tariff_cny_kwh == null ? '—' : `${Number(project.tariff_cny_kwh).toFixed(4)} (${project.tariff_basis === 'disclosed_benchmark' ? '披露执行标杆' : (project.tariff_basis || '—')})`),
                      h('td', null, pct(
                        project.load_factor != null
                          ? project.load_factor
                          : project.utilization_hours
                            ? Number(project.utilization_hours) / 8760
                            : null,
                      )),
                    ),
                  ),
                ),
              ),
              projectPages > 1
                ? h(
                    'div',
                    { className: 'xb-pagination' },
                    h('button', {
                      type: 'button',
                      className: 'xb-chip',
                      disabled: currentPage <= 0,
                      onClick: () => setProjectPage(currentPage - 1),
                    }, t('prev')),
                    h('span', null, `${currentPage + 1} / ${projectPages}`),
                    h('button', {
                      type: 'button',
                      className: 'xb-chip',
                      disabled: currentPage >= projectPages - 1,
                      onClick: () => setProjectPage(currentPage + 1),
                    }, t('next')),
                  )
                : null,
            )
          : null,
        (panel.notes || []).length
          ? h('ul', { className: 'xb-industry-notes' }, panel.notes.map((note) => h('li', { key: note }, note)))
          : null,
      )
    }

    function DriverBeamChart({ summary, t }) {
      const model = summary?.driverModel
      const paths = model?.trajectories
      if (!paths?.base?.points?.length) return null
      const scenarios = ['low', 'base', 'high']
      const current = finite(summary.currentPriceFin ?? (summary.currency && summary.currency === summary.priceCurrency ? summary.currentPrice : null))
      const points = scenarios.map((key) => paths[key]?.points || [])
      const years = Array.from(
        new Set(points.flatMap((items) => items.map((item) => item.year))),
      ).sort((a, b) => a - b)
      if (!years.length) return null
      const values = points.flatMap((items) =>
        items.map((item) => finite(item.fairValue)).filter((value) => value != null),
      )
      if (current != null) values.push(current)
      if (!values.length) return null
      const width = 860
      const height = 300
      const pad = { left: 72, right: 210, top: 34, bottom: 52 }
      const min = Math.min(...values)
      const max = Math.max(...values)
      const span = max - min || Math.abs(max) || 1
      const anchorYear = years[0] - 1
      const allYears = [anchorYear, ...years]
      const x = (year) =>
        pad.left +
        ((year - anchorYear) / Math.max(1, allYears.length - 1)) *
          (width - pad.left - pad.right)
      const y = (value) =>
        pad.top + ((max - value) / span) * (height - pad.top - pad.bottom)
      const line = (items, anchor = false) => {
        const coords = items
          .filter((item) => finite(item.fairValue) != null)
          .map((item) => [x(item.year), y(finite(item.fairValue))])
        if (anchor && current != null) coords.unshift([x(anchorYear), y(current)])
        return coords.map(([px, py], index) => `${index ? 'L' : 'M'}${px.toFixed(1)},${py.toFixed(1)}`).join(' ')
      }
      const low = paths.low?.points || []
      const high = paths.high?.points || []
      const band = []
      low.forEach((item) => {
        if (finite(item.fairValue) != null) band.push([x(item.year), y(finite(item.fairValue))])
      })
      for (let index = high.length - 1; index >= 0; index -= 1) {
        const item = high[index]
        if (finite(item.fairValue) != null) band.push([x(item.year), y(finite(item.fairValue))])
      }
      const bandPath = band
        .map(([px, py], index) => `${index ? 'L' : 'M'}${px.toFixed(1)},${py.toFixed(1)}`)
        .join(' ')
      return h(
        'div',
        { className: 'xb-beam' },
        h('div', { className: 'xb-industry-label' }, t('driverBeamTitle')),
        h(
          'svg',
          {
            className: 'xb-beam-chart',
            viewBox: `0 0 ${width} ${height}`,
            role: 'img',
            'aria-label': t('driverBeamTitle'),
          },
          h('line', { x1: pad.left, y1: height - pad.bottom, x2: width - pad.right, y2: height - pad.bottom, className: 'xb-beam-axis' }),
          h('line', { x1: pad.left, y1: pad.top, x2: pad.left, y2: height - pad.bottom, className: 'xb-beam-axis' }),
          bandPath
            ? h('path', { d: `${bandPath}Z`, className: 'xb-beam-band' })
            : null,
          current != null
            ? h('line', {
                x1: pad.left,
                y1: y(current),
                x2: width - pad.right,
                y2: y(current),
                className: 'xb-beam-current',
              })
            : null,
          ...scenarios.map((key) =>
            h('path', {
              key,
              d: line(paths[key]?.points || [], true),
              className: `xb-beam-line xb-beam-${key}`,
            }),
          ),
          h('text', { x: pad.left, y: 12, className: 'xb-kpi-axis' }, `${t('financialCurrency')} ${max.toFixed(2)}`),
          h('text', { x: pad.left, y: height - 8, className: 'xb-kpi-axis' }, `${t('financialCurrency')} ${min.toFixed(2)}`),
          h('text', { x: width - pad.right, y: height - 8, className: 'xb-kpi-axis', textAnchor: 'end' }, String(years[years.length - 1])),
          h('text', { x: pad.left, y: height - 8, className: 'xb-kpi-axis' }, String(anchorYear)),
        ),
        h(
          'p',
          { className: 'xb-industry-note' },
          `${summary.driverModel?.profile === 'holding' ? '期初净现金按面值单列，后续曲线只含剩余持股回款价值' : summary.terminalMode === 'nuclear_lifecycle' ? '核电有限运营期现金流现值；显式预测期后继续按投产及还贷表折现' : t('driverBeamNote')} · ${t('driverCurrent')} ${current == null ? '—' : current.toFixed(2)}`,
        ),
      )
    }

    function DriverDcfBeamChart({ summary, t }) {
      const model = summary?.driverModel
      const [mode, setMode] = useState('hurdle')
      const impliedAvailable = Boolean(model?.dcfPaths?.implied?.base?.length)
      const effectiveMode = mode === 'implied' && !impliedAvailable ? 'hurdle' : mode
      const source = model?.dcfPaths?.[effectiveMode] || {}
      // Fiscal year-end is the integer tick. A quote during the year lies before it.
      const dateAxis = (iso, fallback) => {
        if (!iso) return fallback
        const day = Date.parse(iso)
        if (!Number.isFinite(day)) return fallback
        const year = new Date(day).getUTCFullYear()
        const end = Date.UTC(year, 11, 31)
        return year + (day - end) / (end - Date.UTC(year - 1, 11, 31))
      }
      const dated = Boolean(source.base?.[0]?.date)
      const pointData = point => ({ year: dateAxis(point.date, point.year), value: finite(point.value) })
      const scenarios = ['low', 'base', 'high']
      const series = Object.fromEntries(
        scenarios.map((key) => [
          key,
          (source[key] || []).map(pointData),
        ]),
      )
      if (!series.base?.length) return null
      const current = finite(summary.currentPriceFin ?? (summary.currency && summary.currency === summary.priceCurrency ? summary.currentPrice : null))
      const crossPaths = model?.dcfPaths?.cross || {}
      const crossSeries = Object.entries(crossPaths).map(([key, item]) => ({
        key,
        label: item.label || key,
        points: (item.points || []).map(pointData),
      }))
      const bridges = model?.bridges || {}
      const profile = model?.profile || ''
      const driverLabel = (key, scenario) => {
        const bridge = bridges[scenario] || {}
        if (profile === 'holding') {
          return `${key} · 首年每股净回款 ${bridge.operating_path?.[0]?.cash_per_share?.toFixed(2) ?? '—'}`
        }
        if (profile === 'oil_gas') {
          return `${key} · 油价 ${bridge.price_usd_bbl?.toFixed?.(2) ?? '—'} / 成本 ${bridge.lifting_cost_usd_boe?.toFixed?.(2) ?? '—'} / 产量 ${bridge.production_mmboe?.toFixed?.(1) ?? '—'}`
        }
        if (profile === 'coal') {
          const row = bridge.coal_reserves?.rows?.[0]
          return bridge.coal_reserves?.basis === 'dps_per_share' ? `${key} · 首年每股分配 ${row?.total_cash?.toFixed(3) ?? '—'}`
            : `${key} · 首年煤炭现金 ${row?.coal_cash_per_tonne?.toFixed(2) ?? '—'} 元/吨`
        }
        if (profile === 'insurance') {
          return `${key} · 集团ROE ${(bridge.roe * 100)?.toFixed?.(1) ?? '—'}% / 派息 ${(bridge.payout * 100)?.toFixed?.(1) ?? '—'}%`
        }
        if (profile === 'bank') {
          return `${key} · NIM ${(bridge.nim * 100)?.toFixed?.(2) ?? '—'}% / 信用成本率（代理） ${(bridge.credit_cost * 100)?.toFixed?.(1) ?? '—'}%`
        }
        if (profile === 'nuclear') {
          return `${key} · 利用小时 ${bridge.utilization_hours?.toFixed?.(0) ?? '—'} / 电价 ${bridge.tariff_cny_kwh?.toFixed?.(3) ?? '—'}`
        }
        if (profile === 'statement') {
          const growth =
            bridge.revenue_growth == null ? '—' : `${(bridge.revenue_growth * 100).toFixed(1)}%`
          const margin =
            bridge.net_margin == null ? '—' : `${(bridge.net_margin * 100).toFixed(1)}%`
          return `${key} · 收入 ${growth} / 净利率 ${margin}`
        }
        return key
      }
      const years = Array.from(
        new Set(scenarios.flatMap((key) => (series[key] || []).map((item) => item.year))),
      ).sort((a, b) => a - b)
      if (!years.length) return null
      const history = (summary.history || [])
        .map((item) => ({
          year: Number(item.year),
          value: finite(item.priceFin),
        }))
        .filter((item) => Number.isFinite(item.year) && item.value != null)
      const currentYear =
        dateAxis(dated && summary.asOf, Number(String(summary.asOf || '').slice(0, 4)) || years[years.length - 1])
      const allYears = Array.from(
        new Set([
          ...history.map((item) => item.year),
          ...years,
          ...crossSeries.flatMap((item) => item.points.map((point) => point.year)),
          currentYear,
        ]),
      ).sort((a, b) => a - b)
      const values = [
        ...scenarios.flatMap((key) =>
          (series[key] || []).map((item) => item.value).filter((value) => value != null),
        ),
        ...crossSeries.flatMap((item) =>
          item.points.map((point) => point.value).filter((value) => value != null),
        ),
        ...history.map((item) => item.value),
      ]
      if (current != null) values.push(current)
      if (!values.length) return null
      const width = 860
      const height = 300
      const pad = { left: 72, right: 210, top: 34, bottom: 52 }
      const min = Math.min(...values)
      const max = Math.max(...values)
      const span = max - min || Math.abs(max) || 1
      const x = (year) =>
        pad.left +
        ((year - allYears[0]) / (allYears[allYears.length - 1] - allYears[0] || 1)) *
          (width - pad.left - pad.right)
      const y = (value) =>
        pad.top + ((max - value) / span) * (height - pad.top - pad.bottom)
      const ticks = Array.from({ length: 5 }, (_, index) => {
        const ratio = index / 4
        return {
          value: max - span * ratio,
          y: pad.top + (height - pad.top - pad.bottom) * ratio,
        }
      })
      const line = (items) => {
        const coords = items
          .filter((item) => item.value != null)
          .map((item) => [x(item.year), y(item.value)])
        return coords
          .map(([px, py], index) => `${index ? 'L' : 'M'}${px.toFixed(1)},${py.toFixed(1)}`)
          .join(' ')
      }
      const historyPath = history
        .map((item, index) => `${index ? 'L' : 'M'}${x(item.year).toFixed(1)},${y(item.value).toFixed(1)}`)
        .join(' ')
      const band = []
      ;(series.low || []).forEach((item) => {
        if (item.value != null) band.push([x(item.year), y(item.value)])
      })
      for (let index = (series.high || []).length - 1; index >= 0; index -= 1) {
        const item = series.high[index]
        if (item.value != null) band.push([x(item.year), y(item.value)])
      }
      const bandPath = band
        .map(([px, py], index) => `${index ? 'L' : 'M'}${px.toFixed(1)},${py.toFixed(1)}`)
        .join(' ')
      return h(
        'div',
        { className: 'xb-beam' },
        h(
          'div',
          { className: 'xb-industry-head' },
          h('div', { className: 'xb-industry-label' }, t('driverDcfTitle')),
          h(
            'div',
            { className: 'xb-kpi-tabs' },
            h(
              'button',
              {
                type: 'button',
                className: `xb-chip${mode === 'hurdle' ? ' xb-chip-active' : ''}`,
                onClick: () => setMode('hurdle'),
              },
              t('dcfAtHurdle'),
            ),
            h(
              'button',
              {
                type: 'button',
                className: `xb-chip${effectiveMode === 'implied' ? ' xb-chip-active' : ''}`,
                disabled: !impliedAvailable,
                onClick: () => setMode('implied'),
              },
              t('dcfAtCurrent'),
            ),
          ),
        ),
        h(
          'svg',
          {
            className: 'xb-beam-chart',
            viewBox: `0 0 ${width} ${height}`,
            role: 'img',
            'aria-label': t('driverDcfTitle'),
          },
          h('line', { x1: pad.left, y1: height - pad.bottom, x2: width - pad.right, y2: height - pad.bottom, className: 'xb-beam-axis' }),
          h('line', { x1: pad.left, y1: pad.top, x2: pad.left, y2: height - pad.bottom, className: 'xb-beam-axis' }),
          ...ticks.map((tick, index) => [
            h('line', {
              key: `grid-${index}`,
              x1: pad.left,
              y1: tick.y,
              x2: width - pad.right,
              y2: tick.y,
              className: 'xb-beam-grid',
            }),
            h('text', {
              key: `tick-${index}`,
              x: pad.left - 8,
              y: tick.y + 3,
              className: 'xb-kpi-axis',
              textAnchor: 'end',
            }, tick.value.toFixed(2)),
          ]),
          h('line', {
            x1: x(years[0]),
            y1: pad.top,
            x2: x(years[0]),
            y2: height - pad.bottom,
            className: 'xb-beam-forecast-line',
          }),
          h('text', {
            x: x(years[0]) + 5,
            y: pad.top - 6,
            className: 'xb-kpi-axis',
          }, t('historyForecast')),
          historyPath
            ? h('path', { d: historyPath, className: 'xb-beam-history' })
            : null,
          bandPath ? h('path', { d: `${bandPath}Z`, className: 'xb-beam-band' }) : null,
          current != null
            ? h('line', {
                x1: pad.left,
                y1: y(current),
                x2: width - pad.right,
                y2: y(current),
                className: 'xb-beam-current',
              })
            : null,
          ...crossSeries.map((item) =>
            h(
              'path',
              {
                key: `cross-${item.key}`,
                d: line(item.points),
                className: 'xb-beam-cross',
              },
              h('title', null, `${item.label} · ${t('crossScenario')}`),
            ),
          ),
          ...scenarios.map((key) =>
            h('path', {
              key,
              d: line(series[key] || []),
              className: `xb-beam-line xb-beam-${key}`,
            }),
          ),
          current != null
            ? h('text', {
                x: width - pad.right + 8,
                y: y(current) + 4,
                className: 'xb-beam-current-label',
              }, `${t('driverCurrent')} ${current.toFixed(2)}`)
            : null,
          ...scenarios.map((key) => {
            const last = (series[key] || []).filter((item) => item.value != null).slice(-1)[0]
            return last
              ? h('text', {
                  key: `label-${key}`,
                  x: width - pad.right + 8,
                  y: y(last.value) + 4,
                  className: `xb-beam-line-label xb-beam-${key}`,
                }, `${t(key)} ${last.value.toFixed(1)}`)
              : null
          }),
          h('text', { x: pad.left, y: 12, className: 'xb-kpi-axis' }, `${t('dcfValueAxis')} · ${t('financialCurrency')}`),
          ...Array.from({ length: Math.floor(allYears.at(-1)) - Math.ceil(allYears[0]) + 1 }, (_, i) => Math.ceil(allYears[0]) + i).map((year) =>
            h('text', {
              key: `year-${year}`,
              x: x(year),
              y: height - 24,
              className: 'xb-kpi-axis',
              textAnchor: 'middle',
            }, String(year)),
          ),
        ),
        h(
          'table',
          { className: 'xb-table xb-table-compact' },
          h('thead', null, h('tr', null,
            h('th', null, t('driverPath')),
            h('th', null, t('driverScenarioDriver')),
            h('th', null, [t('dcfStart'), source.base?.[0]?.date ?? source.base?.[0]?.year].filter(Boolean).join(' · ')),
            h('th', null, [t('dcfEnd'), source.base?.at(-1)?.date ?? source.base?.at(-1)?.year].filter(Boolean).join(' · ')),
          )),
          h('tbody', null,
            scenarios.map((key) => {
              const first = series[key]?.[0]?.value
              const last = series[key]?.at(-1)?.value
              return h('tr', { key },
                h('td', null, t(key)),
                h('td', null, driverLabel(t(key), key)),
                h('td', null, first == null ? '—' : first.toFixed(2)),
                h('td', null, last == null ? '—' : last.toFixed(2)),
              )
            }),
          ),
        ),
        crossSeries.length
          ? h(
              'p',
              { className: 'xb-industry-note' },
              `${t('crossScenario')}: ${crossSeries.map((item) => item.label).join(' · ')}`,
            )
          : null,
        h(
          'p',
          { className: 'xb-industry-note' },
          `${summary.driverModel?.profile === 'holding' ? '期初净现金按面值单列，后续曲线只含剩余持股回款价值' : summary.terminalMode === 'nuclear_lifecycle' ? '投产表→经营现金→建设/维护→融资→归母现金；包含显式预测期后的现金流' : t(summary.terminalMode === 'finite_explicit_zero' ? 'finiteEnd' : 'driverDcfNote')} · ${t('driverCurrent')} ${current == null ? '—' : current.toFixed(2)}`,
        ),
      )
    }

    function EtfPanel({ summary }) {
      const metrics = summary?.etf
      if (summary?.valuationBasis !== 'etf_index' || !metrics) return null
      const percent = (value) =>
        value == null ? '—' : `${(Number(value) * 100).toFixed(1)}%`
      const bands = metrics.bands || {}
      const peBand = bands.pe || {}
      const pbBand = bands.pb || {}
      const growthBand = bands.eps_growth || {}
      const scenarios = metrics.scenarios || {}
      const historyLabel = metrics.years?.length ? metrics.years.length + ' 年历史' : '历史'
      const rows = [
        ['跟踪指数', metrics.index_name || metrics.index_code || '—'],
        ['指数代码', metrics.index_code || '—'],
        ['当前 PE / PB', `${metrics.pe == null ? '—' : Number(metrics.pe).toFixed(2)} / ${metrics.pb == null ? '—' : Number(metrics.pb).toFixed(2)}`],
        ['当前 ROE', percent(metrics.roe)],
        [
          historyLabel + ' PE（低 / 中 / 高）',
          `${peBand.low == null ? '—' : Number(peBand.low).toFixed(2)} / ${peBand.mid == null ? '—' : Number(peBand.mid).toFixed(2)} / ${peBand.high == null ? '—' : Number(peBand.high).toFixed(2)}`,
        ],
        [
          historyLabel + ' PB（低 / 中 / 高）',
          `${pbBand.low == null ? '—' : Number(pbBand.low).toFixed(2)} / ${pbBand.mid == null ? '—' : Number(pbBand.mid).toFixed(2)} / ${pbBand.high == null ? '—' : Number(pbBand.high).toFixed(2)}`,
        ],
        [
          '历史 EPS 年增长（低 / 中 / 高）',
          `${percent(growthBand.low)} / ${percent(growthBand.mid)} / ${percent(growthBand.high)}`,
        ],
        ['数据日期', metrics.as_of || '—'],
      ]
      const scenarioRows = ['low', 'base', 'high']
        .map((key) => {
          const scenario = scenarios[key]
          if (!scenario) return null
          return [
            key === 'low' ? '悲观' : key === 'high' ? '乐观' : '基准',
            scenario.pe == null ? '—' : Number(scenario.pe).toFixed(2),
            percent(scenario.eps_growth),
          ]
        })
        .filter(Boolean)
      return h(
        'section',
        { className: 'xb-section' },
        h(
          'div',
          { className: 'xb-industry-head' },
          h('strong', null, 'ETF 指数估值'),
          h('span', null, historyLabel + '三情景；拆分估值扩张与利润改善'),
        ),
        h(
          'table',
          { className: 'xb-table xb-table-compact' },
          h(
            'tbody',
            null,
            rows.map(([label, value]) =>
              h(
                'tr',
                { key: label },
                h('th', null, label),
                h('td', null, value),
              ),
            ),
          ),
        ),
        scenarioRows.length
          ? h(
              'table',
              { className: 'xb-table xb-table-compact' },
              h(
                'thead',
                null,
                h(
                  'tr',
                  null,
                  h('th', null, '情景'),
                  h('th', null, '情景 PE'),
                  h('th', null, 'EPS 年增长'),
                ),
              ),
              h(
                'tbody',
                null,
                scenarioRows.map(([label, pe, growth]) =>
                  h(
                    'tr',
                    { key: label },
                    h('td', null, label),
                    h('td', null, pe),
                    h('td', null, growth),
                  ),
                ),
              ),
            )
          : null,
      )
    }

    function DriverPanel({ summary, t }) {
      const model = summary?.driverModel
      if (!model) return null
      const statement = model.profile === 'statement'
      const metricLabels = {
        revenue_growth: statement ? '首年收入增速' : '收入增速',
        net_margin: statement ? '首年归母净利率' : '净利率',
        gross_margin: '毛利率',
        payout: '派息率',
        price_usd_bbl: '实现油价',
        lifting_cost_usd_boe: '桶油成本',
        production_mmboe: '产量',
        special_levy_per_bbl: '特别收益金/桶',
        gross_profit_usd_mm: '毛利 USD mm',
        gross_profit_cny_mm: '毛利 CNY mm',
        usd_cny: 'USD/CNY',
        net_income_cny_mm: statement ? `首年归母利润（百万 ${summary.currency}）` : '净利润 CNY mm',
        fcff_cny_mm: 'FCFF CNY mm',
        reinvestment_roe: '再投资ROE',
        steady_retention: '终值再投资占下一期盈利比例',
        steady_cash_per_share: '稳态每股可分配现金',
        transition_years: '过渡期（年）',
        price_cny_t: '综合售价',
        unit_cost_cny_t: '单位成本',
        revenue_cny_mm: statement ? `首年收入（百万 ${summary.currency}）` : '收入 CNY mm',
        premium_cny_mm: '保费 CNY mm',
        combined_ratio: 'COR',
        underwriting_profit_cny_mm: '承保利润 CNY mm',
        investment_income_cny_mm: '投资收益 CNY mm',
        nim: 'NIM',
        credit_cost: '信用成本率（代理）',
        roe: 'ROE',
        equity_cny_mm: '权益 CNY mm',
        utilization_hours: '利用小时',
        tariff_cny_kwh: '电价',
        capacity_mw: '装机 MW',
        generation_twh: '发电量 TWh',
        purchase_shares_bn: '购买资产发行 bn 股',
        placement_shares_bn: '配套融资 bn 股',
        post_deal_shares_bn: '交易后股本 bn 股',
        closing_date: '交割日',
      }
      const percentKeys = new Set([
        'revenue_growth',
        'net_margin',
        'gross_margin',
        'reinvestment_roe',
        'steady_retention',
        'payout',
        'combined_ratio',
        'nim',
        'credit_cost',
        'roe',
      ])
      const metricValue = (key, value) => {
        if (value == null || Number.isNaN(Number(value))) return '—'
        const numeric = Number(value)
        if (percentKeys.has(key)) return `${(numeric * 100).toFixed(statement ? 2 : 1)}%`
        return numeric.toLocaleString(undefined, { maximumFractionDigits: 3 })
      }
      const bridges = model.bridges || {}
      const bridgeKeys = Array.from(
        new Set(Object.values(bridges).flatMap((bridge) => Object.keys(bridge || {}))),
      ).filter((key) => key !== 'year' && Object.values(bridges).some((bridge) => typeof bridge[key] === 'number'))
      const cross = summary.crossCheck || {}
      return h(
        'div',
        { className: 'xb-driver' },
        h(
          'div',
          { className: 'xb-industry-head' },
          h('strong', null, t('driverTitle')),
          h('span', null, `${model.profileLabel || model.profile || ''} · ${model.status || ''} · ${t('lookback')} ${model.lookbackYears || '—'}${t('years')}`),
        ),
          (model.status || '') !== 'ok'
            ? h(
                'p',
                { className: 'xb-industry-note' },
                `${t('driverUnavailable')}${model.profileLabel ? `（${model.profileLabel}）` : ''}：${t('valuationUnavailable')}`,
              )
            : null,
        !statement && (model.overrides || []).length
          ? h('p', { className: 'xb-industry-note' }, `${t('overrides')}: ${model.overrides.join(', ')}`)
          : null,
        model.history
          ? h(
              'table',
              { className: 'xb-table xb-table-compact' },
              h('thead', null, h('tr', null,
                h('th', null, t('driverStep')),
                h('th', null, 'P20'),
                h('th', null, t('median')),
                h('th', null, 'P80'),
                h('th', null, t('latest')),
              )),
              h('tbody', null,
                Object.entries(model.history).map(([key, item]) =>
                  h('tr', { key },
                    h('td', null, metricLabels[key] || key),
                    h('td', null, metricValue(key, item.p20)),
                    h('td', null, metricValue(key, item.median)),
                    h('td', null, metricValue(key, item.p80)),
                    h('td', null, metricValue(key, item.latest)),
                  ),
                ),
              ),
            )
          : null,
        cross && Object.keys(cross).length
          ? h(
              'p',
              { className: 'xb-industry-note' },
              `${t('driverCross')}: ${cross.driver_buy_quote == null ? '—' : Number(cross.driver_buy_quote).toFixed(2)} / ${cross.generic_buy_quote == null ? '—' : Number(cross.generic_buy_quote).toFixed(2)}`,
            )
          : null,
        bridgeKeys.length
          ? h(
              'table',
              { className: 'xb-table xb-table-compact' },
              h('thead', null, h('tr', null,
                h('th', null, t('driverStep')),
                h('th', null, t('low')),
                h('th', null, t('base')),
                h('th', null, t('high')),
              )),
              h('tbody', null,
                bridgeKeys.map((key) =>
                  h('tr', { key },
                    h('td', null, metricLabels[key] || key),
                    ...['low', 'base', 'high'].map((scenario) => {
                      const value = (bridges[scenario] || {})[key]
                      return h(
                        'td',
                        { key: `${key}-${scenario}` },
                        metricValue(key, value),
                      )
                    }),
                  ),
                ),
              ),
            )
          : null,
        bridges.base?.funding_summary ? h('details', { className: 'xb-industry-note' },
          h('summary', null, '三情景融资假设（全路径；财报币/股）'),
          ...['low', 'base', 'high'].map((key) => {
            const f = bridges[key]?.funding_summary
            return f ? h('p', { key }, `${t(key)}：发行价 ${f.issue_price_fin.toFixed(3)}；增发 ${(f.equity_raised / 1e6).toFixed(2)} 百万；新增 ${(f.new_shares / 1e6).toFixed(2)} 百万股；${f.end_year} 年末 ${(f.closing_shares / 1e6).toFixed(2)} 百万股。`) : null
          }),
        ) : null,
        bridges.base?.annual_path?.length ? h('details', { className: 'xb-industry-note' },
          h('summary', null, '逐年盈利、再投资与现金桥（财报币百万）'),
          h('p', null, `首年起点：${bridges.base.anchor || '归母权益'}；终值再投资比例：${metricValue('payout', bridges.base.steady_retention)}；稳态剩余盈利可分配是研究假设，非分红指引。`),
          h('div', { style: { overflowX: 'auto' } }, h('table', { className: 'xb-table xb-table-compact' },
            h('thead', null, h('tr', null, ...['年', '收入增速', '净利率', '归母利润', '再投资', '融资前现金', '使用储备', '增发金额', '新增百万股', '期末百万股', '可分配现金', '股息', '期初权益', '期末权益'].map((x) => h('th', { key: x }, x)))),
            h('tbody', null, ...bridges.base.annual_path.map((r) => h('tr', { key: r.year },
              h('td', null, r.year), ...['revenue_growth', 'net_margin'].map((k) => h('td', { key: k }, metricValue(k, r[k]))),
              ...['net_income', 'reinvestment', 'cash_before_funding', 'cash_used', 'equity_raised', 'new_shares', 'closing_shares', 'fcfe', 'dividends', 'opening_equity', 'closing_equity'].map((k) => h('td', { key: k }, r[k] == null ? '—' : (r[k] / 1e6).toFixed(1)))))))),
        ) : null,
        bridges.base?.oil_reserves ? h('details', { className: 'xb-industry-note' },
          h('summary', null, '报价日油气储量、增储投入与其他业务现金'),
          h('pre', null, JSON.stringify(bridges.base.oil_reserves, null, 2))) : null,
        bridges.base?.mineral_reserve_inputs ? h('details', { className: 'xb-industry-note' },
          h('summary', null, '各矿种储量与现金推导'),
          h('pre', null, JSON.stringify(bridges.base.coal_reserves, null, 2))) : bridges.base?.coal_reserves ? h('details', { className: 'xb-industry-note' },
          h('summary', null, '煤炭有限储量与非煤现金推导（基准情景）'),
          h('p', null, `基准日 ${bridges.base.coal_reserves.reserves_as_of} · 可采储量 ${bridges.base.coal_reserves.reserves_tonnes} 吨 · 基期产量 ${bridges.base.coal_reserves.base_production_tonnes} 吨 · 现金口径 ${bridges.base.coal_reserves.basis} · ${bridges.base.coal_reserves.currency}`),
          h('p', null, '煤炭现金按实际采量推算。其他业务预测期后的价值取决于本情景选用的收尾假设。'),
          h('pre', null, JSON.stringify({ rows: bridges.base.coal_reserves.rows, coal_tail: bridges.base.coal_reserves.coal_tail,
            noncoal_tail_value: bridges.base.coal_reserves.noncoal_tail_value, sources: bridges.base.coal_reserves.sources }, null, 2))) : null,
        bridges.base?.cash_flow_schedule?.length ? h('details' , { className: 'xb-industry-note' },
          h('summary', null, '核电逐年现金流与融资桥（百万 CNY/股；缺口增发摊薄）'),
          h('p', null, bridges.base.cashflow_policy?.basis),
          bridges.base.quote_bridge?.basis_note ? h('p', null, bridges.base.quote_bridge.basis_note) : null,
          h('p', null, bridges.base.cashflow_policy?.maintenance_basis),
          h('p', null, `归母现金比例代理：${(bridges.base.cashflow_policy.parent_cash_fraction * 100).toFixed(1)}%`),
          h('p', null, bridges.base.cashflow_policy?.source),
          h('p', null, '项目独立 IRR 与公司当前股价隐含收益率不是同一口径；估算不是已披露事实。'),
          ...(bridges.base.project_returns || []).map((u, i) => h('p', { key: `project-irr-${i}` },
            `${u.id || '项目'} · 项目IRR ${u.status === 'ok' ? pct(u.irr) + ' · ' + u.basis + ' · ' + u.source : '不可用：' + (u.reason || '缺少独立现金流')}`)),
          ...(bridges.base.construction_inputs || []).map((u) => h('p', { key: u.id },
            `${u.id} · ${u.type} · 投产 ${u.commercial_date}（${u.commercial_date_basis || '—'}） · 开工 ${u.construction_start || '—'}（${u.construction_start_basis || '—'}） · ${u.basis} · 剩余合并支出 ${(u.remaining_capex_cny / 1e6).toFixed(1)} · 期前投入推算 ${u.estimated_pre_forecast_capex_cny == null ? '—' : (u.estimated_pre_forecast_capex_cny / 1e6).toFixed(1)}（非实际已付） · ${u.source} · 项目IRR ${u.project_return?.status === 'ok' ? pct(u.project_return.irr) : '不可用：' + (u.project_return?.reason || '无独立项目现金流')}`)),
          h('div', { style: { overflowX: 'auto' } }, h('table', { className: 'xb-table xb-table-compact' },
            h('thead', null, h('tr', null, ...['现金流期间', '距报价日（年）', '经营现金', '投资现金收益', '维护投资', '建设支出', '借款', '利息', '还本', '期初现金', '配套融资', '缺口增发', '新增百万股', '期末百万股', '剩余储备', '归母现金', '期末债务'].map((x) => h('th', { key: x }, x)))),
            h('tbody', null, ...bridges.base.cash_flow_schedule.map((r) => h('tr', { key: r.year },
              h('td', null, r.period_start ? `${r.period_start} 至 ${r.period_end}` : r.year),
              h('td', null, r.discount_years == null ? '—' : r.discount_years.toFixed(4)), ...['operating_cash', 'investment_cash', 'maintenance_capex', 'construction_capex', 'new_borrowing', 'interest', 'debt_repayment', 'opening_cash', 'placement_cash', 'equity_raised', 'new_shares', 'closing_shares', 'closing_cash', 'equity_cash_flow', 'closing_debt'].map((k) => h('td', { key: k }, r[k] == null ? '—' : (r[k] / 1e6).toFixed(1)))))))),
        ) : null,
        h(DriverDcfBeamChart, { summary, t }),
        (model.warnings || []).length
          ? h('ul', { className: 'xb-industry-notes' }, model.warnings.map((note) => h('li', { key: note }, note)))
          : null,
      )
    }

    const editNumber = value => Number.isFinite(Number(value)) ? String(Number(Number(value).toPrecision(6))) : ''
    // Presentation conversion only; the Python recipe retains its original units.
    function parameterView(spec, model, summary) {
      if (spec.display && Number.isFinite(spec.display.scale) && spec.display.scale > 0) {
        const { label, unit, scale, offset, reference } = spec.display
        return { ...spec, label, unit, scale, offset, reference: { latest: scale, unit, period: reference } }
      }
      const units = model === 'oil_gas' ? {
        price_factor: ['realized_oil_price_usd_bbl', '原油实现价', 'USD/bbl', 0],
        gas_price_factor: ['realized_gas_price_usd_mcf', '天然气实现价', 'USD/mcf', 0],
        cost_factor: ['lifting_cost_usd_boe', '桶油主要成本', 'USD/boe', 0],
        volume_growth: ['net_production_mmboe', '油气总产量', '百万 boe', 1],
      } : model === 'coal' ? {
        price_factor: ['comprehensive_price_cny_t', '煤炭综合售价', 'CNY/吨', 0],
        cost_factor: ['self_produced_cost_cny_t', '自产煤单位成本', 'CNY/吨', 0],
      } : {}
      const binding = units[spec.key]
      const metric = summary?.industry?.tier2?.metrics?.find(m => m.key === binding?.[0])
      if (binding && finite(metric?.latest) > 0) return { ...spec, label: binding[1], unit: binding[2],
        scale: Number(metric.latest), offset: binding[3], reference: metric }
      return { ...spec, scale: spec.unit === '%' ? 100 : 1, offset: 0 }
    }
    const toDisplay = (value, view) => Number.isFinite(value) ? (value + view.offset) * view.scale : NaN
    const fromDisplay = (value, view) => value / view.scale - view.offset
    // UI travel only: extend one default-span on each side. No calculator bound;
    // exact inputs remain unrestricted and out-of-range values expand the track.
    function sliderTravel(values, current) {
      const low = Math.min(...values), high = Math.max(...values)
      const span = high - low || Math.abs(low) || 1
      return { min: Math.min(low - span, current), max: Math.max(high + span, current) }
    }

    function projectCells(project, path, optional = false, create = false) {
      let cells = [{ value: project }]
      for (const segment of path) {
        cells = cells.flatMap(cell => {
          let value = cell.value
          if (value == null && optional && cell.owner && segment !== '*') {
            value = {}
            if (create) cell.owner[cell.key] = value
          }
          if (!value || typeof value !== 'object') return []
          const keys = segment === '*' ? Object.keys(value) : [segment]
          return keys.map(key => ({ owner: value, key, value: value[key], label: value.year || value.id || cell.label }))
        })
      }
      return cells
    }

    // The editor never evaluates formulas; it sends a fixed-snapshot recipe.
    function ValuationWorkbench({ workspace, summary, onResult, onDirty, disabled = false, dirty = false }) {
      const [editor, setEditor] = useState(workspace)
      const [inputs, setInputs] = useState({})
      const [active, setActive] = useState('base')
      const [pathModes, setPathModes] = useState({})
      const [rates, setRates] = useState('5, 7, 9')
      const [pending, setPending] = useState(null)
      const [projects, setProjects] = useState(workspace.recipe.project_inputs || {})
      const [coalDraft, setCoalDraft] = useState(JSON.stringify(workspace.recipe.project_inputs || {}, null, 2))
      const [projectReturnDrafts, setProjectReturnDrafts] = useState({})
      const [projectReturnReference, setProjectReturnReference] = useState(null)
      const [investorTax, setInvestorTax] = useState(workspace.recipe.investor_tax || null)
      const [taxReference, setTaxReference] = useState(null)
      const [dividendInput, setDividendInput] = useState({ amount: '', period: '', source: '', basis: 'paid_dividend' })
      const [roicDraft, setRoicDraft] = useState(workspace.recipe.roic_inputs ? JSON.stringify(workspace.recipe.roic_inputs, null, 2) : '')
      const [message, setMessage] = useState('')
      const [working, setWorking] = useState(false)
      const request = useRef(null)
      const sequence = useRef(0)
      const scenarios = ['low', 'base', 'high']
      const names = { low: '悲观', base: '基准', high: '乐观' }
      const format = (value, spec) => (Array.isArray(value) ? value : [value])
        .map(v => editNumber(toDisplay(v, parameterView(spec, editor.recipe.model_id, summary)))).join(', ')
      const load = (next, parameters = next.recipe.parameters) => {
        setEditor(next)
        setProjects(next.recipe.project_inputs || {})
        setCoalDraft(JSON.stringify(next.recipe.project_inputs || {}, null, 2))
        setProjectReturnDrafts({})
        setProjectReturnReference(null)
        setInvestorTax(next.recipe.investor_tax || null)
        setTaxReference(null)
        setDividendInput({ amount: '', period: '', source: '', basis: 'paid_dividend' })
        setRoicDraft(next.recipe.roic_inputs ? JSON.stringify(next.recipe.roic_inputs, null, 2) : '')
        setInputs(Object.fromEntries(scenarios.map(sc => [sc, Object.fromEntries(
          next.model.parameters.map(p => [p.key, (Array.isArray(parameters[sc][p.key]) ? parameters[sc][p.key] : [parameters[sc][p.key]]).map(v => editNumber(toDisplay(v, parameterView(p, next.recipe.model_id, summary)))).join(', ')]))])))
        setRates(next.recipe.hurdles.map(r => editNumber(r * 100)).join(', '))
        setPathModes({})
      }
      useEffect(() => { load(workspace); setPending(null); onDirty(false) }, [workspace.result_id])
      useEffect(() => () => { sequence.current++; request.current?.abort() }, [])
      const changed = () => {
        sequence.current++; request.current?.abort(); setWorking(false); setMessage(''); setTaxReference(null); setProjectReturnReference(null); onDirty(true)
      }
      const undoDraft = () => {
        sequence.current += 1
        request.current?.abort()
        request.current = null
        setWorking(false)
        setPending(null)
        setMessage('')
        setTaxReference(null)
        setProjectReturnReference(null)
        load(workspace)
        onDirty(false)
      }
      const projectInputsWithReturns = () => {
        const projectInputs = JSON.parse(JSON.stringify(projects))
        for (const [key, value] of Object.entries(projectReturnDrafts)) {
          const [scenario, index] = key.split(':')
          const unit = projectInputs[scenario]?.units?.[Number(index)]
          if (!unit) throw new Error('项目收益率输入对应的机组不存在')
          if (!value.trim()) delete unit.project_cashflows
          else { try { unit.project_cashflows = JSON.parse(value) } catch { throw new Error(`${names[scenario] || scenario} ${unit.id || '项目'} 现金流 JSON 格式不正确`) } }
        }
        return projectInputs
      }
      const recipe = () => {
        const parameters = Object.fromEntries(scenarios.map(sc => [sc, Object.fromEntries(
          editor.model.parameters.map(p => {
            const parts = String(inputs[sc]?.[p.key] ?? '').split(/[,，]/).map(x => x.trim())
            if (parts.some(x => x === '' || !Number.isFinite(Number(x)))) throw new Error(`${names[sc]} ${p.label} 缺少有效数值`)
            const original = editor.recipe.parameters[sc][p.key]
            if (inputs[sc]?.[p.key] === format(original, p)) return [p.key, original]
            if (inputs[sc]?.[p.key] === format(editor.defaults[sc][p.key], p)) return [p.key, editor.defaults[sc][p.key]]
            const view = parameterView(p, editor.recipe.model_id, summary)
            const values = parts.map(x => fromDisplay(Number(x), view))
            return [p.key, values.length === 1 ? values[0] : values]
          }))]))
        const parts = rates.split(/[,，]/).map(x => x.trim())
        if (parts.some(x => !x || !Number.isFinite(Number(x)))) throw new Error('请填写有效折现率')
        let roicInputs = null
        if (roicDraft.trim() && editor.recipe.model_id === 'statement') {
          try { roicInputs = JSON.parse(roicDraft) } catch { throw new Error('ROIC 数据 JSON 格式不正确') }
        }
        let projectInputs = JSON.parse(JSON.stringify(projects))
        if (solid) {
          try { projectInputs = JSON.parse(coalDraft) } catch { throw new Error(solidLabel + '分部输入 JSON 格式不正确') }
        } else if (['nuclear', 'nuclear_platform'].includes(editor.recipe.model_id)) {
          projectInputs = projectInputsWithReturns()
        }
        return { ...editor.recipe, project_inputs: projectInputs, parameters, investor_tax: investorTax,
          roic_inputs: roicInputs, hurdles: parts.map(x => Number(x) / 100) }
      }
      const send = async payload => {
        request.current?.abort()
        const controller = new AbortController(); request.current = controller
        const id = ++sequence.current
        setWorking(true); setMessage('')
        try {
          const response = await fetch('/xborder/recalculate', {
            method: 'POST', credentials: 'same-origin', cache: 'no-store',
            headers: { 'content-type': 'application/json', 'x-xborder-client': 'web' },
            body: JSON.stringify(payload), signal: controller.signal,
          })
          const body = await response.json()
          if (!response.ok || !body.ok) throw new Error(body.message || body.error)
          if (id !== sequence.current) return
          if (payload.action === 'defaults') {
            setPending(body.workbench)
            setMessage('默认假设已生成。点击“采用这组默认值”才会替换编辑区；现有结果不变。')
          } else if (payload.action === 'tax_reference') {
            setTaxReference(body.workbench?.tax_reference || null)
            setMessage('历史股息扣税参考已计算；主估值和图表没有改变。')
          } else if (payload.action === 'project_returns') {
            const reference = body.workbench?.project_returns
            if (!reference || typeof reference !== 'object' || Array.isArray(reference)) throw new Error('项目收益返回格式不正确')
            setProjectReturnReference({ results: reference, note: body.workbench?.note })
            setMessage('项目收益率检查完成；可用性见项目列表，公司估值和图表没有改变。')
          } else {
            onResult(body); onDirty(false); setMessage('全部价格、图表与报告已更新到本次计算。')
          }
        } catch (error) {
          if (id === sequence.current && error.name !== 'AbortError') setMessage(`未更新结果：${error.message}`)
        } finally { if (id === sequence.current) setWorking(false) }
      }
      const calculate = () => { try { void send(recipe()) } catch (e) { setMessage(e.message) } }
      const calculateProjectReturns = () => {
        setProjectReturnReference(null)
        try { void send({ ...editor.recipe, project_inputs: projectInputsWithReturns(), action: 'project_returns' }) }
        catch (error) { setMessage(error.message) }
      }
      const calculateTaxReference = () => {
        const { amount, period, source, basis } = dividendInput
        const anyInput = !!(amount.trim() || period.trim() || source.trim())
        if (anyInput && (!amount.trim() || !Number.isFinite(Number(amount)) || !period.trim() || !source.trim())) {
          setMessage('公告股息须填写有效每股金额、期间和来源；全部留空则使用财报代理。'); return
        }
        const dividend_input = anyInput ? { gross_dividend: Number(amount), currency: summary.currency,
          period: period.trim(), source: source.trim(), dividend_basis: basis } : null
        void send({ ...editor.recipe, investor_tax: investorTax, dividend_input, action: 'tax_reference' })
      }
      const defaults = model => {
        const sameModel = model === editor.recipe.model_id
        void send({ ...editor.recipe, model_id: model, action: 'defaults',
          project_inputs: sameModel && !['coal', 'mineral_mining'].includes(model) ? editor.recipe.project_inputs : {},
          roic_inputs: sameModel && model === 'statement' ? editor.recipe.roic_inputs : null })
      }
      const download = () => {
        try {
          const blob = new Blob([JSON.stringify(recipe(), null, 2)], { type: 'application/json' })
          const url = URL.createObjectURL(blob); const a = document.createElement('a')
          a.href = url; a.download = `${summary.symbol}-valuation.json`; a.click(); URL.revokeObjectURL(url)
        } catch (e) { setMessage(e.message) }
      }
      const importFile = async event => {
        try {
          const file = event.target.files?.[0]; if (!file) return
          const imported = JSON.parse(await file.text())
          if (output.index_start && imported.snapshot?.data?.target?.company !== summary.symbol)
            throw new Error('基金代码不一致，请先选择对应基金')
          if (imported.model_version !== editor.recipe.model_version) throw new Error('模型版本不一致，请重新研究')
          if (imported.action === 'project_returns') throw new Error('独立项目收益预览不能导入为当前估值；请在当前快照输入项目资料')
          // Server validation before adoption; importing computes the exported experiment.
          changed(); await send(imported)
        } catch (e) { setMessage(`导入失败：${e.message}`) }
      }
      const editProject = (scenario, unitIndex, key, text) => {
        changed()
        setProjects(old => {
          const next = JSON.parse(JSON.stringify(old))
          const target = unitIndex === null ? next[scenario].transaction : next[scenario].units[unitIndex]
          const isText = key.includes('date') || key === 'construction_start' || key === 'capex_as_of' || key.endsWith('_source')
          if (unitIndex !== null) {
            target.manual_override_fields = [...new Set([...(target.manual_override_fields || []), key])]
            if (key === 'remaining_capex_cny' || key === 'static_cost_cny') delete target.cost_source
          }
          if (text === '') delete target[key]
          else target[key] = isText ? text : (Number.isFinite(Number(text)) ? Number(text) : text)
          return next
        })
      }
      const projectFields = [
        ['commercial_date', '投产日期'], ['construction_start', '开工日期'],
        ['remaining_capex_cny', '剩余建设支出 CNY'], ['static_cost_cny', '静态投资 CNY'],
        ['capex_as_of', '支出基准月'], ['cost_source', '金额来源或手工假设说明'],
        ['construction_months', '建设工期（月）'], ['operating_life_years', '运营寿命（年）'],
        ['ownership_pct', '权益比例（%）'], ['tariff_cny_kwh', '电价 CNY/kWh'], ['utilization_hours', '利用小时'],
      ]
      const transactionFields = [
        ['closing_date', '交割日期'], ['purchase_listing_date', '购买资产股份上市日'],
        ['placement_listing_date', '配套融资上市日'], ['purchase_shares_bn', '购买资产发行十亿股'],
        ['placement_shares_bn', '配套发行十亿股'], ['placement_raise_cny_bn', '配套融资十亿CNY'],
      ]
      const output = workspace
      const hasCompanyPrices = Object.values(output.prices || {}).some(values =>
        values && typeof values === 'object' && Object.values(values).some(Number.isFinite))
      const taxResult = taxReference || output.investor_tax
      const currency = summary.priceCurrency
      const displayedRates = output.recipe.hurdles
      const table = (headers, rows) => h('div', { style: { overflowX: 'auto' } },
        h('table', { className: 'xb-table' },
          h('thead', null, h('tr', null, ...headers.map((x,i) => h('th', { key: i }, x)))),
          h('tbody', null, ...rows.map((row,i) => h('tr', { key: i }, ...row.map((x,j) => h('td', { key: j }, x)))))))
      const index = output.index_start && output.recipe.snapshot.data.index
      const money = v => Number.isFinite(v) ? v.toFixed(4) : '—'
      const percent = v => editNumber(Number((v * 100).toFixed(4))) + '%'
      function indexHeader() {
        const discount = output.hurdle
        const years = output.traces[active].years
        const last = years.at(-1)
        const v = output.traces[active].discounts[String(discount)]
        const ddm = output.model.id === 'index_ddm'
        const byBook = output.model.id === 'index_pb'
        const exit = byBook ? '净资产 ' + money(last.book) + ' × PB ' + money(v.pb)
          : '盈利 ' + money(last.eps) + ' × PE ' + money(v.pe)
        return h('section', { className: 'xb-business xb-index', 'aria-label':'指数估值' },
          h('div', { className:'xb-business-heading' }, h('h2', null, index.index_name + ' · ' + output.model.name),
            h('span', null, '现价 ¥' + money(summary.currentPrice) + ' · ' + summary.asOf)),
          h('p', {className:'xb-business-lead'}, names[active] + '情景下，第' + years.length + '年每份' +
            (ddm ? '分红 ' + money(last.cash_per_share) + ' 元，此后分红按 ' + percent(output.recipe.parameters[active].terminal_growth) + ' 永续增长。'
              : exit + '，预计卖出价 ' + money(v.residual) + ' 元。')),
          dirty && h('p', {className:'xb-assumption-pending'}, '尚未计算，当前结果和报告仍对应上次已计算假设。'),
          h('h3', {className:'xb-business-rate'}, '按 ' + percent(discount) + ' 折现的每份现值（元）'),
          h('div', {className:'xb-business-values'}, ...scenarios.map(sc => h('button', {key:sc, type:'button',
            'aria-pressed': active === sc, onClick: () => setActive(sc)}, h('small',null,names[sc]),
            h('strong', null, '¥' + money(output.prices[sc][String(discount)]))))),
          h('p', {className:'xb-index-sum'}, names[active] + ' · 分红现值 ' + money(v.dividends) +
            (ddm ? ' + 后续分红现值 ' : ' + 卖出现值 ') + money(v.terminal_pv) + ' ≈ ' + money(v.price) + ' 元/份'),
          h('details', null, h('summary',null,'起点与七年历史 · ' + index.as_of + ' 配对价 ¥' + money(index.anchor)
            + ' · PE ' + index.pe + ' · PB ' + index.pb + ' · 股息率 ' + percent(index.dividend_yield)),
            h('p',null,'起点每份盈利 ' + money(output.index_start.eps) + '，每份净资产 ' + money(output.index_start.book) +
              '。指数盈利按年均点位除以年均 PE 估计，历史 ROE 为 PB/PE。'),
            table(['年度','样本日','指数盈利','PE','PB','ROE'], index.annual.map(y =>
              [y.year, y.sample_days, money(y.eps), money(y.pe), money(y.pb), percent(y.roe)])),
            h('p',null,output.recipe.snapshot.data.quality.evidence.summary)),
          h('small',null,'分红采用成分股派息代理，未扣费税和跟踪误差。缺少历史派息率和自由现金流序列。'))
      }
      function indexDetails() {
        const tr = output.traces[active]
        const v = tr.discounts[String(output.hurdle)]
        const ddm = output.model.id === 'index_ddm'
        const rates = Object.keys(tr.discounts).map(Number).sort((a,b) => a-b)
        return h('div', {className:'xb-index-details'},
          h('h3',null,output.model.name + ' · 已计算的今日价值（元/份）'),
          table(['情景',...rates.map(percent)],scenarios.map(sc => [names[sc],...rates.map(r => money(output.prices[sc][String(r)]))])),
          h('h3',null,names[active] + ' · ' + percent(output.hurdle) + ' 逐年推导（元/份）'),
          table(['期间','期初净资产','盈利','增速','期初 ROE','派息率','分红','分红现值','期末净资产'],tr.years.map((y,i) =>
            [y.year,money(y.opening),money(y.eps),percent(y.growth),percent(y.roe),percent(y.payout),money(y.cash_per_share),money(v.pv[i]),money(y.book)])),
          h('p',null,(ddm ? '后续分红在期末的价值 ' : '期末售价 ') + money(v.residual) + ' 元，折现后 ' + money(v.terminal_pv) +
            ' 元。对应 PE ' + money(v.pe) + ' 倍，PB ' + money(v.pb) + ' 倍，末年盈利 / 期末净资产 ' + percent(v.end_roe) + '。'),
          h('div',{className:'xb-index-plots'},
            ...[['折现率与今日价值', rates.map(r=>({x:r,period:percent(r),value:tr.discounts[String(r)].price}))],
              ['逐年分红', tr.years.map(y=>({period:y.year,value:y.cash_per_share}))]].map(([label,points]) =>
              h('div',{key:label},h('h3',null,label + '（元/份）'),h(KpiLineChart,{label,points,digits:5,unit:'元/份'})))))
      }
      const mineral = editor.recipe.model_id === 'mineral_mining'
      const solid = mineral || editor.recipe.model_id === 'coal'
      const reserveKey = mineral ? 'mineral_reserve_inputs' : 'coal_reserve_inputs'
      const solidLabel = mineral ? '矿产' : '煤炭'
      const coalFields = () => {
        let plans
        try { plans = JSON.parse(coalDraft) } catch { return null }
        const plan = plans?.[active]?.[reserveKey]
        if (!Array.isArray(plan?.annual_plan) || plan.annual_plan.some(row => !row || typeof row !== 'object')) return null
        const perShare = plan.basis === 'dps_per_share'
        const currency = plan.currency || summary.currency
        const cashUnit = perShare ? `${currency}/股` : `亿 ${currency}`
        const cashScale = perShare ? 1 : 1e8
        const unitCash = perShare ? `${currency}/股/吨` : `${currency}/吨`
        const field = (row, key, label, scale, provenance, owner = plan, type = 'number') => h('input', {
          type, step: type === 'number' ? 'any' : undefined, className: 'xb-exact-input',
          'aria-label': `${names[active]} ${label}`,
          value: row[key] == null ? '' : type === 'date' ? row[key] : Number((row[key] / scale).toPrecision(15)),
          onChange: e => {
            const raw = e.target.value
            row[key] = raw === '' ? null : type === 'date' ? raw : Number(raw) * scale
            const note = '用户调整；原依据：'
            if (provenance === 'development_source') {
              if (!String(row[provenance] || '').startsWith(note))
                row[provenance] = note + (row[provenance] || '手工情景')
            } else {
              owner.sources ||= {}
              if (!String(owner.sources[provenance] || '').startsWith(note))
                owner.sources[provenance] = note + (owner.sources[provenance] || '未提供')
            }
            changed(); setCoalDraft(JSON.stringify(plans, null, 2))
          },
        })
        const development = (deposit, unit, scale) => h('details', null,
          h('summary', null, '储量变动和开发支出'),
          table(['年', '新增储量（' + unit + '）', '核减储量（' + unit + '）', '计划开发支出（' + cashUnit + '）', '单位现金已含开发款（' + cashUnit + '）'],
            deposit.annual_plan.map(row => [row.year,
              field(row, 'reserve_additions_tonnes', row.year + ' 新增储量', scale, 'development_source', deposit),
              field(row, 'reserve_retirements_tonnes', row.year + ' 核减储量', scale, 'development_source', deposit),
              field(row, 'development_cash', row.year + ' 计划开发支出', cashScale, 'development_source', deposit),
              field(row, 'embedded_development_cash', row.year + ' 已含开发款', cashScale, 'development_source', deposit)])))
        if (mineral) {
          const deposits = Array.isArray(plan.deposits) ? plan.deposits : [plan]
          const unitCashBasis = perShare ? currency + '/股' : currency
          return h('div', null, ...deposits.map((deposit, i) => {
            if (!deposit || !Array.isArray(deposit.annual_plan) || deposit.annual_plan.some(r => !r || typeof r !== 'object')) return null
            const unit = deposit.unit_label || '待填单位'
            const licensed = deposit.reserve_basis === 'license_capacity'
            const stockLabel = licensed ? '许可证期内估计可产量' : '可采储量'
            return h('section', { key: i }, h('h5', null, deposit.id || '采矿分部'),
              licensed ? h('div', null,
                h('p', null, '许可有效期内的产量预算。年度预算和截止日期均参与计算。'),
                h('label', null, '有效期至', h('input', {type:'date', value:deposit.expiry || '', onChange:e => {
                  deposit.expiry = e.target.value
                  deposit.capacity_basis = '用户调整到期日；' + (deposit.capacity_basis || '')
                  changed(); setCoalDraft(JSON.stringify(plans, null, 2))
                }})),
                h('label', null, '年产能力（' + unit + '/年）', field(deposit, 'licensed_annual_capacity', '许可年产能力 ' + unit, 1, 'base_production', deposit)))
                : h('label', null, stockLabel + '（' + unit + '）', field(deposit, 'reserves_tonnes', stockLabel + ' ' + unit, 1, 'reserves', deposit)),
              table(['年', '采量（' + unit + '）', '单位现金（' + unitCashBasis + '/' + unit + '）'],
                deposit.annual_plan.map(row => [row.year, field(row, 'production_tonnes', row.year + ' 采量 ' + unit, 1, 'base_production', deposit),
                  field(row, 'coal_cash_per_tonne', row.year + ' 单位采矿现金', 1, 'coal_cash', deposit)])),
              development(deposit, unit, 1))
          }), table(['年', '其他分部现金（' + cashUnit + '）'], plan.annual_plan.map(row =>
            [row.year, field(row, 'noncoal_cash', row.year + ' 其他分部现金', cashScale, 'noncoal_cash')])),
          h('label', null, '其他分部期末价值（' + cashUnit + '）', field(plan, 'noncoal_tail_value', '其他分部期末价值', cashScale, 'noncoal_tail')))
        }
        if (plan.mine_schedule) {
          const schedule = plan.mine_schedule
          const setting = (owner, key, label, scale = 1) => field(owner, key, label, scale, 'coal_cash')
          const day = (mine, key, label) => field(mine, key, mine.name + ' ' + label, 1, 'base_production', plan, 'date')
          const rows = summary.driverModel?.bridges?.[active]?.coal_reserves?.rows || []
          const displayed = (value, scale = 1) => Number.isFinite(value)
            ? (value * scale).toLocaleString('zh-CN', {maximumFractionDigits: 2}) : '—'
          return h('div', null,
            table(['参考实现煤价（元/吨）', '预测吨煤成本（元/吨）', '产量对煤价的响应系数', '存量产能上限（百万吨/年）'], [[
              setting(schedule, 'ref_price', '参考实现煤价'), setting(schedule, 'cost', '参考吨煤成本'),
              setting(schedule, 'elasticity', '产量对煤价的响应系数'), setting(schedule, 'capacity_mt', '存量产能上限')]]),
            table(['年', '实现煤价（元/吨）', `其他分部现金（${cashUnit}）`], plan.annual_plan.map(row => [
              row.year, setting(row, 'price', row.year + ' 实现煤价'),
              field(row, 'noncoal_cash', row.year + ' 非煤现金', cashScale, 'noncoal_cash')])),
            (schedule.projects || []).length > 0 && table(['新矿', '剩余投入起日', '首产日期', '达产用时（月）', '剩余投入（亿元）',
              '原煤产能（百万吨/年）', '商品煤产出率（%）', '持股（%）', '满产可采年数'], schedule.projects.map(mine => [
              mine.name, day(mine, 'start', '剩余投入起日'), day(mine, 'online', '首产日期'),
              setting(mine, 'ramp_months', mine.name + ' 达产用时'), setting(mine, 'remaining_bn', mine.name + ' 剩余投入（亿元）', .1),
              setting(mine, 'raw_mt', mine.name + ' 原煤产能'), setting(mine, 'yield_ratio', mine.name + ' 商品煤产出率', .01),
              setting(mine, 'ownership', mine.name + ' 持股', .01),
              mine.raw_mt > 0 ? setting(mine, 'service_years', mine.name + ' 满产可采年数') : '仅投入'])),
            (schedule.exits || []).length > 0 && table(['旧矿', '退出日期', '退出年产能（百万吨）', '预计复产'], schedule.exits.map(mine => [
              mine.name, day(mine, 'date', '退出日期'), setting(mine, 'capacity_mt', mine.name + ' 退出年产能'),
              mine.resume ? day(mine, 'resume', '复产日期') : '永久退出'])),
            h('label', null, '可采储量（百万吨）', field(plan, 'reserves_tonnes', '可采储量', 1e6, 'reserves')),
            h('label', null, `其他分部期末价值（${cashUnit}）`, field(plan, 'noncoal_tail_value', '其他分部期末价值', cashScale, 'noncoal_tail')),
            rows.length > 0 && h('details', { open: true }, h('summary', null, `${names[active]} · 上次计算的产量和投资`),
              table(['年', '实现煤价（元/吨）', '利用率（%）', '退出年产能（百万吨）', '新矿可用年产能（百万吨）',
                '实际产量（百万吨）', '归属建设支出（亿元）'], rows.map(row => [row.year, displayed(row.price), displayed(row.utilization, 100),
                displayed(row.closed_mt), displayed(row.new_mt), displayed(row.production_tonnes, 1e-6), displayed(row.parent_spend_bn, 10)]))),
            h('details', null, h('summary', null, '数据和情景依据'),
              ...Object.entries(plan.sources || {}).map(([key, value]) => h('p', {key}, String(value))),
              ...[...schedule.projects, ...schedule.exits].map(mine => h('p', {key: mine.name}, mine.name + ' · ' + mine.source))))
        }
        return h('div', null,
          development(plan, '百万吨', 1e6),
          h('p', null, `${names[active]} · 储量基准日 ${plan.reserves_as_of} · 现金口径 ${plan.basis}`),
          h('label', null, '可采储量（百万吨）', field(plan, 'reserves_tonnes', '可采储量（百万吨）', 1e6, 'reserves')),
          table(['预测期', '产量（百万吨）', `单位煤炭现金（${unitCash}）`, `非煤现金（${cashUnit}）`],
            plan.annual_plan.map((r, i) => [`第${i+1}期 · ${r.year}`,
              field(r, 'production_tonnes', `${r.year} 产量（百万吨）`, 1e6, 'coal_cash'),
              field(r, 'coal_cash_per_tonne', `${r.year} 单位煤炭现金`, 1, 'coal_cash'),
              field(r, 'noncoal_cash', `${r.year} 非煤现金`, cashScale, 'noncoal_cash')])),
          h('details', null, h('summary', null, '尾期产量、现金与估算依据'),
            plan.coal_tail && table(['尾期年产量（百万吨）', `单位煤炭现金（${unitCash}）`], [[
              field(plan.coal_tail, 'annual_production_tonnes', '尾期年产量', 1e6, 'coal_tail'),
              field(plan.coal_tail, 'coal_cash_per_tonne', '尾期单位煤炭现金', 1, 'coal_tail')]]),
            h('label', null, `非煤期末价值（${cashUnit}）`, field(plan, 'noncoal_tail_value', '非煤期末价值', cashScale, 'noncoal_tail')),
            ...Object.entries(plan.sources || {}).map(([key, value]) => h('p', {key}, String(value)))))
      }
      const advanced = new Set(['incremental_tax_rate','fcf_conversion','issue_price_fin','available_cash_fin','transition_years','perpetual_growth','loan_rate','debt_fraction'])
      const business = hasCompanyPrices ? output.business : null
      const draftCard = editor.business || (editor.recipe.model_id === workspace.recipe.model_id ? business : null)
      let projectDraft = projects
      if (solid) {
        try { projectDraft = JSON.parse(coalDraft) } catch { projectDraft = null }
      }
      const assumptionField = control => {
        const p = editor.model.parameters.find(item => item.key === control.key)
        const isProject = Array.isArray(control.project_path)
        if (!isProject && !p) return null
        const view = p && parameterView(p, editor.recipe.model_id, summary)
        const unit = control.unit || view?.unit || ''
        const label = control.label || view?.label
        const defaultValue = control.defaults?.[active]
        const optional = defaultValue != null
        const cells = isProject ? projectCells(projectDraft?.[active], control.project_path, optional) : []
        const original = p && editor.recipe.parameters[active][p.key]
        const raw = p ? (inputs[active]?.[p.key] ?? format(original, p)) : ''
        const preset = p && raw === format(original, p) && JSON.stringify(original) === JSON.stringify(editor.defaults[active][p.key])
        const factor = control.factor || 1
        const values = isProject ? cells.map((cell, i) => {
          const fallback = Array.isArray(defaultValue) ? defaultValue[i] : defaultValue
          return cell.value ?? (Number.isFinite(fallback) ? fallback / factor : null)
        }) : raw.split(/[,，]/).map(x => x.trim())
        const multiple = isProject ? values.some(x => x !== values[0]) : values.length > 1
        const textType = ['date', 'month', 'text'].includes(control.type) ? control.type : null
        const edit = (value, index) => {
          changed()
          if (isProject) {
            const next = JSON.parse(JSON.stringify(projectDraft))
            const updated = projectCells(next[active], control.project_path, optional, true)
            for (const cell of index == null ? updated : [updated[index]]) {
              if (value === '' && optional) delete cell.owner[cell.key]
              else cell.owner[cell.key] = control.options || textType ? value : value === '' ? null : Number(value) / factor
              if (control.project_path[0] === 'units') {
                cell.owner.manual_override_fields = [...new Set([...(cell.owner.manual_override_fields || []), cell.key])]
                if (['static_cost_cny', 'remaining_capex_cny'].includes(cell.key)) delete cell.owner.cost_source
              }
            }
            if (solid) setCoalDraft(JSON.stringify(next, null, 2))
            else setProjects(next)
          } else {
            const next = index == null ? value : values.map((v,i) => i === index ? value : v).join(', ')
            setInputs(old => ({ ...old, [active]: { ...old[active], [p.key]: next } }))
          }
        }
        const field = (value, index = null) => {
          const aria = `生意假设 ${names[active]} ${label}${index == null ? '' : ' ' + (index + 1)}`
          if (control.options) return h('select', { value: value ?? '', 'aria-label': aria,
            disabled: !values.length, onChange: e => edit(control.options.find(o => String(o.value) === e.target.value)?.value, index) },
            ...control.options.map(o => h('option', { key: o.value, value: o.value }, o.label)))
          const displayed = preset && value !== '' && Number.isFinite(Number(value)) ? String(Number(Number(value).toPrecision(4))) : value
          return h('input', { type: textType || (isProject ? 'number' : 'text'), inputMode: textType ? undefined : 'decimal', step: 'any',
            'aria-label': aria, disabled: !values.length,
            value: isProject && value != null && !textType ? editNumber(value * factor) : displayed ?? '',
            onChange: e => edit(e.target.value, index) })
        }
        return h('div', { className: 'xb-business-field', key: control.key || JSON.stringify(control.project_path) },
          h('span', { className: 'xb-assumption-name' }, label, unit && h('small', null, unit)),
          multiple ? h('details', { className: 'xb-business-path' }, h('summary', null, `逐项假设 · ${values.length} 项`),
            values.map((v,i) => h('label', { key: i }, isProject && cells[i].label || (!isProject && output.traces[active]?.years[i]?.year) || i+1, field(v,i)))) : field(values[0]),
          !multiple && cells.length > 1 ? h('small', null, `一并调整 ${cells.length} 项`) : null,
          control.reference && h('details', { className: 'xb-source' }, h('summary', null, '参考依据'), h('p', null, control.reference)))
      }
      const parameterCard = p => {
          const view = parameterView(p, editor.recipe.model_id, summary)
          const value = inputs[active]?.[p.key] ?? ''
          const pathMode = pathModes[`${active}.${p.key}`] ?? value.includes(',')
          const update = value => { changed(); setInputs(old => ({ ...old, [active]: { ...old[active], [p.key]: value } })) }
          const defaults = scenarios.flatMap(sc => {
            const v = editor.defaults[sc][p.key]; return (Array.isArray(v) ? v : [v]).map(x => toDisplay(x, view))
          }).filter(Number.isFinite)
          const travel = sliderTravel(defaults, Number(value) || 0)
          const years = editor.recipe.snapshot.data.forecast_years
          return h('div', { className: 'xb-parameter', key: p.key },
            h('div', { className: 'xb-param-title' }, h('strong', null, view.label), h('span', null, view.unit),
              h('small', null, value === format(editor.defaults[active][p.key], p) ? '默认' : '手工')),
            h('div', { className: 'xb-param-control' },
              !pathMode && !value.includes(',') ? h('input', { type: 'range', ...travel, step: p.key === 'transition_years' ? 1 : 'any',
                value: Number(value) || 0, 'aria-label': `${names[active]} ${view.label} 滑块`,
                onChange: e => update(editNumber(e.target.value)) }) : null,
              !value.includes(',') ? h('input', { type: 'text', inputMode: 'decimal', value, className: 'xb-exact-input',
                'aria-label': `${names[active]} ${view.label}`, onChange: e => update(e.target.value) }) : h('span', null, `已配置 ${years} 年路径`),
              h('button', { onClick: () => update(format(editor.defaults[active][p.key], p)) }, '恢复默认')),
            p.path ? h('button', { className: 'xb-path-toggle', 'aria-pressed': pathMode,
              onClick: () => { setPathModes(old => ({ ...old, [`${active}.${p.key}`]: !pathMode }));
                if (!pathMode && !value.includes(',')) update(Array(years).fill(value).join(', ')) } },
              pathMode ? '收起逐年输入' : '编辑逐年路径') : null,
            pathMode ? h('div', { className: 'xb-annual-grid' }, ...Array.from({ length: years }, (_, i) => {
              const year = workspace.traces[active]?.years[i]?.year ?? `第${i+1}期`
              const values = value.split(',').map(v => v.trim())
              return h('label', { key: i }, String(year), h('input', { inputMode: 'decimal',
                value: values[i] ?? '', 'aria-label': `${names[active]} ${view.label} ${year}`,
                onChange: e => { const next = [...values]; next[i] = e.target.value; update(next.join(', ')) } }))
            })) : null,
            pathMode ? h('p', { className: 'xb-industry-note' }, `按预测期顺序填写 ${years} 年；尾部延续末年条件。收起保留路径；恢复默认可恢复原假设。`) : null,
            view.reference ? h('p', { className: 'xb-reference' }, `基期实际 ${editNumber(view.reference.latest)} ${view.unit} · ${view.reference.points?.at(-1)?.period || ''}`) : null,
            h('details', { className: 'xb-reference' }, h('summary', null, '历史参考与默认依据'),
              ...scenarios.map(sc => h('p', { key: `default-${sc}` }, `${names[sc]}：${format(editor.defaults[sc][p.key], p)} ${view.unit}`)),
              index ? h('p',null,editor.origins[p.key]) : h('pre', null, JSON.stringify(editor.origins, null, 2))),
          )
      }
      return h('fieldset', { className: 'xb-section xb-workbench', disabled, style: { border: 0, padding: 0, minWidth: 0 } },
        index && indexHeader(),
        business ? h('section', { className: 'xb-business', 'aria-label': '这门生意' },
          h('div', { className: 'xb-business-heading' }, h('h2', null, '这门生意'),
            h('span', null, `现价 ${price(business.current_price, business.price_currency)}`,
              business.price_currency !== 'CNY' && summary.currentPriceCny != null ? `（${price(summary.currentPriceCny, 'CNY')}）` : '',
              business.price_date ? ` · ${business.price_date}` : '')),
          h('p', { className: 'xb-business-lead' }, business.description),
          business.reconciliation && h('details', null, h('summary', null, '核对应占利润、实际回款与净现金'),
            table(['亿 ' + business.financial_currency, '基期全年', '最新报告期'], business.reconciliation),
            h('p', null, '出售收益不外推，处置款已在存款中。中报现金不翻倍。')),
          dirty && h('p', { className: 'xb-assumption-pending' }, '假设已修改，现值仍为上次计算结果。'),
          h('h3', { className: 'xb-business-rate' }, `按 ${hurdlePercent(business.hurdle)} 折现的${summary.fixedDividends ? '每股普通股分红' : '每股现值'}`),
          h('div', { className: 'xb-business-values', 'aria-label': `${hurdlePercent(business.hurdle)} 每股现值` },
            ...scenarios.map(sc => h('button', { type: 'button', key: sc, 'aria-pressed': active === sc,
              onClick: () => setActive(sc) }, h('small', null, names[sc]),
              h('strong', null, price(business.quote_prices[sc], business.price_currency)),
              business.price_currency !== 'CNY' && output.prices_cny?.[sc]?.[String(business.hurdle)] != null
                ? h('span', null, price(output.prices_cny[sc][String(business.hurdle)], 'CNY')) : null))),
          h('p', { className: 'xb-business-sentence' }, h('strong', null, names[active] + '情景　'), business.scenarios[active]),
          summary.horizonSensitivity && h('div', { className: 'xb-business-sentence' },
            h('strong', null, `基准显式期长度敏感性 · ${hurdlePercent(summary.horizonSensitivity.hurdle)} · 各档终值0、期后账面不计`),
            table(['显式期（年）', `${hurdlePercent(summary.horizonSensitivity.hurdle)} ${business.financial_currency}/股`, `${hurdlePercent(summary.horizonSensitivity.hurdle)} ${business.price_currency}/股`, '当前价隐含折现率'],
              summary.horizonSensitivity.cases.map(row => [row.years, price(row.price_fin, business.financial_currency),
                price(row.price_quote, business.price_currency), pct(row.current_irr)]))),
          h('div', { className: 'xb-print-business' }, ...scenarios.map(sc =>
            h('p', { key: sc }, `${names[sc]} · ${price(business.quote_prices[sc], business.price_currency)}　${business.scenarios[sc]}`))),
          draftCard && h('div', { className: 'xb-assumptions', 'aria-label': names[active] + '经营假设' },
            ...(draftCard.controls || []).filter(c => !c.secondary).map(assumptionField)),
          business.parts?.length ? h('div', { className: 'xb-business-parts' },
            h('h3', null, business.parts_title || `分部估值（${business.financial_currency}/股）`),
            table(['业务', ...scenarios.map(sc => names[sc])], [...business.parts.map(part => [
              part.basis ? h('details', null, h('summary', null, part.label), h('p', null, part.basis)) : part.label,
              ...scenarios.map(sc => price(part.values[sc], business.financial_currency))]),
              ['合计', ...scenarios.map(sc => price(business.prices[sc], business.financial_currency))]])) : null,
          draftCard?.controls?.some(c => c.secondary) && h('details', { className: 'xb-other-assumptions' },
            h('summary', null, '更多经营假设'),
            h('div', { className: 'xb-assumptions' }, ...draftCard.controls.filter(c => c.secondary).map(assumptionField))),
          h('div', { className: 'xb-business-action' },
            h('button', { type: 'button', className: 'xb-run', disabled: working, onClick: calculate },
              working ? '计算中…' : '计算估值'),
            dirty ? h('button', { type: 'button', onClick: undoDraft },
              '撤销待算修改') : null,
            h('span', { role: 'status' }, message || (dirty ? '有改动待计算。上方现值和情景说明对应上次计算。' : '')))) : null,
        h(business ? 'details' : 'div', { className: business ? 'xb-research-details xb-model-details' : index ? 'xb-index-editor' : '' },
        business ? h('summary', null, '估值工作台 · 模型、逐年假设与折现明细') : h('h2', null, '估值工作台'),
        business?.sources && h('details', null, h('summary', null, '经营假设的原始资料'),
          ...Object.values(business.sources).filter(s => typeof s === 'string').map((source,i) => {
            const url = source.match(/https?:\/\/[^\s，；）]+/u)?.[0]
            return h('p', { key:i }, url ? h('a', { href:url, target:'_blank', rel:'noreferrer' }, source.replace(url, '').trim() || url) : source)
          })),
        editor.missing ? h('p', { role: 'alert' }, `当前模型缺少输入：${editor.missing}；可以手工选择其他模型，未自动替换。`) : null,
        h('p', null, `已计算：${workspace.model.name} · 版本 ${workspace.recipe.model_version} · 资料 ${workspace.recipe.snapshot.id.slice(0, 12)}`),
        h('div', { className: 'xb-toolbar' },
          h('select', { value: editor.recipe.model_id, onChange: e => defaults(e.target.value), 'aria-label': '估值模型' },
            ...Object.values(editor.catalog).map(m => h('option', { key: m.id, value: m.id }, m.name))),
          h('button', { onClick: () => defaults(editor.recipe.model_id), disabled: working }, '生成三场景默认假设'),
          h('button', { onClick: calculate, disabled: working }, working ? '计算中…' : '计算并更新全部图表'),
          dirty ? h('button', { onClick: undoDraft }, '撤销待算修改') : null,
          h('button', { onClick: download }, '导出假设 JSON'),
          h('label', null, '导入并计算 ', h('input', { type: 'file', accept: '.json', onChange: importFile }))),
        pending ? h('div', { className: 'xb-industry-note' },
          h('strong', null, `待采用：${pending.model.name}`),
          table(['参数', ...scenarios.map(sc => names[sc])], pending.model.parameters.map(p =>
            [p.label, ...scenarios.map(sc => format(pending.defaults[sc][p.key], p))])),
          h('button', { onClick: () => { changed(); load(pending, pending.defaults); setPending(null) } }, '采用这组默认值'),
          h('button', { onClick: () => setPending(null) }, '保留原编辑')) : null,
        business ? null : h('p', { role: 'status' }, message),
        h('details', { className: 'xb-formulas' }, h('summary', null, `${editor.model.name}：公式与口径`),
          ...editor.model.formulas.map((formula,i) => h('p', { key: i }, formula)),
          h('p', null, `所需输入：${editor.model.required}`)),
        index && h('p',{className:'xb-industry-note'},editor.origins[editor.model.parameters[0].key]),
        h('div', { className: 'xb-scenario-tabs', role: 'tablist', 'aria-label': '编辑情景' },
          ...scenarios.map(sc => h('button', { key: `edit-${sc}`, role: 'tab', 'aria-selected': active === sc,
            onClick: () => setActive(sc) }, names[sc]))),
        h('p', { className: 'xb-industry-note' }, '滑块用于快速调整，数值框可输入范围外的假设。修改后点击计算；不会自动排序或改变其他情景。'),
        h('div', { className: 'xb-parameter-list' }, ...editor.model.parameters.filter(p => !advanced.has(p.key)).map(parameterCard)),
        !index && h('details', { className: 'xb-advanced' }, h('summary', null, '高级假设 · 税费、融资与终值'),
          h('div', { className: 'xb-parameter-list' }, ...editor.model.parameters.filter(p => advanced.has(p.key)).map(parameterCard))),
        solid ? h('details', { className: 'xb-project-editor', open: true },
          h('summary', null, solidLabel + '有限储量与其他分部现金计划'),
          coalFields(),
          h('details', null, h('summary', null, '完整分部输入与来源 JSON'),
            !editor.recipe.project_inputs?.base?.[reserveKey] && h('button', { onClick: () => { changed(); setCoalDraft(JSON.stringify(editor.coal_template, null, 2)) } }, '生成空白' + solidLabel + '输入模板'),
            h('textarea', { value: coalDraft, rows: 12, style: { width: '100%' }, 'aria-label': solidLabel + '分部资料 JSON',
              onChange: e => { changed(); setCoalDraft(e.target.value) } }))) : null,
        ...Object.entries(projects).filter(([sc, data]) => sc === active && Array.isArray(data.units)).map(([sc, data]) => h('details', { key: `project-${sc}`, className: 'xb-project-editor' },
          h('summary', null, `${names[sc]}：项目投产与融资时间表（修改值作为研究假设）`),
          table(['项目', ...projectFields.map(([,label]) => label)], data.units.map((unit, i) =>
            [unit.id || unit.project || i, ...projectFields.map(([key]) => h('input', {
              value: unit[key] ?? '', 'aria-label': `${names[sc]} ${unit.id} ${key}`,
              onChange: e => editProject(sc, i, key, e.target.value),
            }))])),
          h('p', null, '金额修改后须重新填写金额来源；剩余建设支出与静态投资同时存在时优先使用剩余支出。'),
          table(['交易字段', '假设值'], transactionFields.filter(([key]) => key in data.transaction).map(([key, label]) =>
            [label, h('input', { value: data.transaction[key] ?? '', 'aria-label': `${names[sc]} ${key}`,
              onChange: e => editProject(sc, null, key, e.target.value) })])),
          h('details', null, h('summary', null, '各项目独立现金流与 IRR（可选）'),
            h('p', null, '需要完整生命周期、连续年度、来源、币种和无杠杆或股权口径；公司现金流不能代替项目现金流。'),
            ...data.units.map((unit, i) => h('label', { key: `project-return-${i}` }, unit.id || unit.project || String(i),
              h('textarea', { rows: 4, style: { width: '100%' },
                'aria-label': `${names[sc]} ${unit.id} 独立项目现金流 JSON`,
                placeholder: '{"source":"来源","basis":"unlevered 或 equity","currency":"CNY","complete_lifecycle":true,"annual_cashflows":[{"year":2026,"amount":-1},{"year":2027,"amount":1}]}',
                value: projectReturnDrafts[`${sc}:${i}`] ?? (unit.project_cashflows ? JSON.stringify(unit.project_cashflows, null, 2) : ''),
                onChange: e => { changed(); setProjectReturnDrafts(old => ({ ...old, [`${sc}:${i}`]: e.target.value })) } }))),
            h('p', null, '项目收益率仅由输入的完整项目现金流估算，不代表实际收益或公司股价隐含回报；不需要公司估值可用。'),
            h('button', { disabled: working, onClick: calculateProjectReturns }, '独立计算项目收益率'),
            projectReturnReference ? h('div', { role: 'status' },
              projectReturnReference.note ? h('p', null, projectReturnReference.note) : null,
              Array.isArray(projectReturnReference.results[sc]) && projectReturnReference.results[sc].length
                ? table(['项目', '独立项目 IRR', '口径', '币种', '来源'], projectReturnReference.results[sc].map(result => [
                  result.id || '—', result.status === 'ok' ? pct(result.irr, 2) : `不可用：${result.reason || '缺少项目现金流'}`,
                  result.basis || '—', result.currency || '—', result.source || '—']))
                : h('p', null, '当前情景没有可展示的项目收益结果。')) : null,
          ),
        )),
        index && h('p',{className:'xb-industry-note'}, '可追加比较折现率，保留 ' + [summary.hurdles.sell, output.hurdle, summary.hurdles.sensitivity].map(percent).join('、') + ' 作为参照。'),
        h('label', null, index ? '折现率（%，逗号分隔） ' : '折现率 hurdle（%，逗号分隔） ', h('input', { value: rates, onChange: e => { changed(); setRates(e.target.value) } })),
        editor.recipe.model_id === 'statement' ? h('details', { className: 'xb-advanced' },
          h('summary', null, '经营 ROIC 拆解与 FCFF 估值对照'),
          h('p', null, '历史 ROIC = 税后经营利润 ÷ 平均经营投入资本 = 税后经营利润率 × 投入资本周转。请填写同币种、同期间、同合并范围的真实数据及来源；不能把归母 ROE 当 ROIC。此对照不替换主估值。'),
          h('button', { onClick: () => { changed(); const n = editor.recipe.snapshot.data.forecast_years;
            const historical = { revenue: null, operating_profit: null, operating_tax: null, opening_invested_capital: null, closing_invested_capital: null };
            setRoicDraft(JSON.stringify({ currency: summary.currency, historical,
              historical_sources: Object.fromEntries(Object.keys(historical).map(k => [k, ''])),
              valuation: { revenue: null, nopat: null, invested_capital: null,
                revenue_growth: Array(n).fill(null), nopat_growth: Array(n).fill(null), incremental_roic: Array(n).fill(null),
                terminal_growth: null, terminal_roic: null, net_debt: null, shares: null,
                scenario_source: '', input_sources: { revenue: '', nopat: '', invested_capital: '', net_debt: '', shares: '' } } }, null, 2)) } }, '生成空白 ROIC 输入模板'),
          h('p', null, '金额使用财报币原单位；增长和回报率用小数。空项不是零，数据和假设来源必须填写。修改后点击计算。'),
          h('textarea', { value: roicDraft, rows: 12, style: { width: '100%' }, 'aria-label': 'ROIC 数据及来源 JSON',
            onChange: e => { changed(); setRoicDraft(e.target.value) } }),
          output.roic_comparison?.historical?.status === 'ok' ? h('p', null,
            `历史 ROIC ${pct(output.roic_comparison.historical.roic)} = 税后经营利润率 ${pct(output.roic_comparison.historical.nopat_margin)} × 资本周转 ${output.roic_comparison.historical.invested_capital_turnover.toFixed(2)}。`)
            : output.roic_comparison?.historical ? h('p', { role: 'status' }, `历史 ROIC 不可用：${output.roic_comparison.historical.reason}`) : null,
          output.roic_comparison?.valuation ? table(['折现率', 'ROIC 法每股价值（报价币）', '状态'],
            displayedRates.map(r => { const v = output.roic_comparison.valuation[String(r)];
              return [pct(r), price(v?.equity_value_per_share_quote, currency), v?.status === 'ok' ? '独立假设对照' : (v?.reason || '不可用')] })) : null) : null,
        String(summary.symbol || '').endsWith('.HK') ? h('details', { className: 'xb-advanced' },
          h('summary', null, '港股通：投资者股息税情景'),
          h('p', null, '仅适用于内地个人；税前公司估值不变。只有股息模型且明确采用预测派息时，才计算股息扣税后的价值；不把可分配现金当作实际股息。'),
          h('label', null, '渠道及证券类型 ', h('select', {
            value: investorTax ? `${investorTax.channel}/${investorTax.security_type}` : '',
            onChange: e => { changed(); const value = e.target.value.split('/');
              setInvestorTax(e.target.value ? { channel: value[0], security_type: value[1],
                as_of: summary.generatedAt, assume_forecast_dividends: false } : null) },
          }, h('option', { value: '' }, '不计算'),
            h('option', { value: 'sh_connect/h_share' }, '沪港通 · H股'),
            h('option', { value: 'sz_connect/h_share' }, '深港通 · H股'),
            h('option', { value: 'sh_connect/non_h_share' }, '沪港通 · 非H股'),
            h('option', { value: 'sz_connect/non_h_share' }, '深港通 · 非H股'))),
          investorTax ? h('label', null, '税收政策适用日期 ', h('input', { type: 'date', value: investorTax.as_of,
            onChange: e => { changed(); setInvestorTax({ ...investorTax, as_of: e.target.value }) } })) : null,
          investorTax ? h('label', null, h('input', { type: 'checkbox',
            checked: investorTax.assume_forecast_dividends,
            onChange: e => { changed(); setInvestorTax({ ...investorTax, assume_forecast_dividends: e.target.checked }) } }),
            '将预测股息及终值分配作为情景假设（不是公司派息承诺）') : null,
          investorTax ? h('label', null, h('input', { type: 'checkbox',
            checked: !!investorTax.allow_unverified_policy,
            onChange: e => { changed(); setInvestorTax({ ...investorTax, allow_unverified_policy: e.target.checked }) } }),
            '政策核验至 2026-11-22；超出核验日期时明确假设旧规则延续（不是现行政策确认）') : null,
          h('p', null, '暂显示国内扣税后结果；其他地区预提税及退税未知，不声称为最终到账。修改后需重新计算。'),
          investorTax ? h('details', null, h('summary', null, '输入公告股息（可选）'),
            h('p', null, `若留空将使用财报代理；填写时使用财报币 ${summary.currency}、每股金额，并注明公告期间和来源。多次派息应按各自派息日分别核验；报价币金额仅按固定研究汇率参考，并非支付日换汇金额。`),
            ...[['amount','公告每股股息'], ['period','公告期间'], ['source','公告来源']].map(([key, label]) => h('label', { key }, label,
              h('input', { value: dividendInput[key], 'aria-label': label,
                onChange: e => { changed(); setDividendInput({ ...dividendInput, [key]: e.target.value }) } }))),
            h('label', null, '派息状态 ', h('select', { value: dividendInput.basis, 'aria-label': '派息状态',
              onChange: e => { changed(); setDividendInput({ ...dividendInput, basis: e.target.value }) } },
              h('option', { value: 'paid_dividend' }, '公告已派发'), h('option', { value: 'declared_dividend' }, '公告已宣派')))) : null,
          investorTax ? h('button', { disabled: working, onClick: calculateTaxReference }, '只计算历史股息扣税参考') : null,
          taxResult?.historical?.available ? h('p', null,
            `${taxResult.historical.year} ${taxResult.historical.dividend_basis === 'historical_dividend_proxy' ? '历史财报每股股息代理' : '公告每股股息'} ${taxResult.historical.gross_dividend} ${summary.currency}，国内扣税 ${taxResult.historical.domestic_withholding} ${summary.currency}，扣税后 ${taxResult.historical.after_domestic_withholding} ${summary.currency}；按固定研究汇率折合报价币 ${price(taxResult.historical.after_domestic_withholding_quote, currency)}（非支付日汇率）；来源：${taxResult.historical.source}。这不是实际到账凭证。`)
            : taxReference ? h('p', { role: 'status' }, `历史股息参考不可用：${taxReference.historical?.reason || taxReference.reason}`) : null,
          taxResult?.available ? table(['情景', ...displayedRates.map(r => `${(r*100).toFixed(2)}%`), '扣国内税后隐含收益率'],
            scenarios.map(sc => { const v = taxResult.scenarios?.[sc];
              return [names[sc], ...displayedRates.map(r => price(v?.after_domestic_prices_quote?.[String(r)], currency)), pct(v?.after_domestic_irr)] }))
            : h('p', null, taxResult?.reason || '尚未计算税后情景。')) : null,
        index ? indexDetails() : hasCompanyPrices ? h('div', { className: 'xb-company-valuation' },
        h('h3', null, `${dividendLabel(summary) || '已计算的今日价值'}（${currency}）`),
        h('p', null, `市场现价 ${price(summary.currentPrice, currency)}。所有下方结果对应上次成功计算。${dividendLabel(summary) ? '仅折现计划分配的现金；未计其余留存资产。' : output.traces.base?.basis === 'fcff' ? '企业现金流代理折现率，不是股东IRR。' : '按模型每股股东现金流折现。'}`),
        table(['情景', ...displayedRates.map(r => `${(r*100).toFixed(2)}%`)], scenarios.map(sc =>
          [names[sc], ...displayedRates.map(r => {
            const key = String(r)
            if (output.traces?.[sc]?.valuation_gap) return '不适用'
            const quote = price(output.prices?.[sc]?.[key], currency)
            const cny = output.prices_cny?.[sc]?.[key]
            return currency !== 'CNY' && cny != null ? `${quote}（${price(cny, 'CNY')}）` : quote
          })])),
        ...output.chart_notes.map((note,i) => h('p', { key: `note-${i}`, className: 'xb-industry-note' }, note)),
        ...scenarios.map(sc => h('details', { key: `trace-${sc}` }, h('summary', null, `${names[sc]}：折现率曲线与逐年推导`),
          output.traces[sc]?.valuation_gap && h('p', {role: 'status'}, output.traces[sc].valuation_gap),
          h(KpiLineChart, { label: `${names[sc]} hurdle / 今日价值`, unit: currency,
            points: [...displayedRates].sort((a,b) => a-b).map(r => ({ x: r, period: `${editNumber(r*100)}%`, value: output.prices?.[sc]?.[String(r)] })) }),
          h('h4', null, summary.terminalMode === 'finite_explicit_zero' ? '逐年每股分红（财报币）' : '逐年每股现金（财报币，含生命周期尾部）'),
          h(KpiLineChart, { label: `${names[sc]} 每股现金`, unit: summary.currency, points: (output.traces[sc]?.years || []).map(row => ({ period: row.period_end ?? row.year, value: row.cash_per_share })) }),
          summary.driverModel?.profile === 'holding'
            ? table(['期间末', '持股回款（亿）', '另投（亿）', '每股净回款'], output.traces[sc].years.map(r =>
                [r.period_end, editNumber(r.calculation.remittance), editNumber(r.calculation.extra_investment), editNumber(r.cash_per_share)]))
            : table(['现金流期间', '收入', '利润', '股本', '每股现金'], (output.traces[sc]?.years || []).map(r =>
            [r.period_start && r.period_end ? `${r.period_start} 至 ${r.period_end}` : r.period_end ?? r.year, ...['revenue','net_income','shares','cash_per_share'].map(k => r[k] == null ? '—' : Number(r[k]).toLocaleString(undefined, { maximumFractionDigits: 3 }))])),
          h('p', null, output.traces[sc]?.equation),
          h('details', null, h('summary', null, '实际代入参数及计算明细'), h('pre', null, JSON.stringify(output.traces[sc]?.years.map(row => ({ year: row.year, inputs: row.inputs, calculation: row.calculation })), null, 2))),
          h('pre', null, JSON.stringify({ terminal_pv: output.traces[sc]?.terminal_pv, net_cash_per_share: output.traces[sc]?.net_cash_per_share }, null, 2))))
        ) : h('p', { role: 'status', className: 'xb-warning' }, '尚无可用公司估值，项目独立结果不代表公司估值。')),
      )
    }

    function inlineMarkdown(text, keyPrefix) {
      const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|<br\s*\/?>)/g
      const parts = String(text || '').split(pattern).filter((part) => part !== '')
      return parts.map((part, index) => {
        const key = `${keyPrefix}-${index}`
        if (part.startsWith('**') && part.endsWith('**')) {
          return h('strong', { key }, part.slice(2, -2))
        }
        if (part.startsWith('`') && part.endsWith('`')) {
          return h('code', { key }, part.slice(1, -1))
        }
        if (/^<br\s*\/?>$/.test(part)) {
          return h('br', { key })
        }
        const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/)
        if (link) {
          return h('a', { key, href: link[2], target: '_blank', rel: 'noreferrer' }, link[1])
        }
        return part
      })
    }

    function renderMarkdown(markdown) {
      const lines = String(markdown || '').replace(/\r\n?/g, '\n').split('\n')
      const output = []
      let index = 0
      const tableRow = (line) => {
        const text = line.trim().replace(/^\|/, '').replace(/\|$/, '')
        const cells = []
        let cell = ''
        let escaped = false
        for (const character of text) {
          if (escaped) { cell += character; escaped = false; continue }
          if (character === '\\') { escaped = true; continue }
          if (character === '|') { cells.push(cell.trim()); cell = ''; continue }
          cell += character
        }
        cells.push(cell.trim())
        return cells
      }
      while (index < lines.length) {
        const line = lines[index]
        if (!line.trim()) { index += 1; continue }
        const heading = line.match(/^(#{1,6})\s+(.*)$/)
        if (heading) {
          output.push(h(`h${heading[1].length}`, { key: `h-${index}` }, ...inlineMarkdown(heading[2], `h-${index}`)))
          index += 1
          continue
        }
        if (line.startsWith('```')) {
          const code = []
          index += 1
          while (index < lines.length && !lines[index].startsWith('```')) { code.push(lines[index]); index += 1 }
          index += 1
          output.push(h('pre', { key: `code-${index}` }, code.join('\n')))
          continue
        }
        if (line.trim().startsWith('|') && index + 1 < lines.length &&
            /^\|?\s*:?-{3,}/.test(lines[index + 1].trim())) {
          const header = tableRow(line)
          index += 2
          const rows = []
          while (index < lines.length && lines[index].trim().startsWith('|')) {
            rows.push(tableRow(lines[index])); index += 1
          }
          output.push(h('div', { className: 'xb-report-table-wrap', key: `table-${index}` },
            h('table', { className: 'xb-table' },
              h('thead', null, h('tr', null, ...header.map((cell, cellIndex) =>
                h('th', { key: cellIndex }, ...inlineMarkdown(cell, `th-${index}-${cellIndex}`))))),
              h('tbody', null, ...rows.map((row, rowIndex) =>
                h('tr', { key: rowIndex }, ...header.map((_, cellIndex) =>
                  h('td', { key: cellIndex }, ...inlineMarkdown(row[cellIndex] ?? '', `td-${index}-${rowIndex}-${cellIndex}`)))))))),
          )
          continue
        }
        const bullet = line.match(/^\s*[-*]\s+(.*)$/)
        if (bullet) {
          const items = []
          while (index < lines.length && /^\s*[-*]\s+/.test(lines[index])) {
            items.push(lines[index].replace(/^\s*[-*]\s+/, '')); index += 1
          }
          output.push(h('ul', { key: `ul-${index}` }, ...items.map((item, itemIndex) =>
            h('li', { key: itemIndex }, ...inlineMarkdown(item, `li-${index}-${itemIndex}`)))))
          continue
        }
        const numbered = line.match(/^\s*\d+\.\s+(.*)$/)
        if (numbered) {
          const items = []
          while (index < lines.length && /^\s*\d+\.\s+/.test(lines[index])) {
            items.push(lines[index].replace(/^\s*\d+\.\s+/, '')); index += 1
          }
          output.push(h('ol', { key: `ol-${index}` }, ...items.map((item, itemIndex) =>
            h('li', { key: itemIndex }, ...inlineMarkdown(item, `oli-${index}-${itemIndex}`)))))
          continue
        }
        if (/^\s*---+\s*$/.test(line)) {
          output.push(h('hr', { key: `hr-${index}` })); index += 1; continue
        }
        const paragraph = [line.trim()]
        index += 1
        while (index < lines.length && lines[index].trim() &&
               !/^(#{1,6})\s+|^\s*[-*]\s+|^\s*\d+\.\s+|^\|/.test(lines[index]) &&
               !lines[index].startsWith('```')) {
          paragraph.push(lines[index].trim()); index += 1
        }
        output.push(h('p', { key: `p-${index}` }, ...inlineMarkdown(paragraph.join(' '), `p-${index}`)))
      }
      return output
    }

    function ShareBridgeNote({ caveats = [] }) {
      const bridge = caveats.find(c => c.code === 'A02' && c.bridge)
      const payout = caveats.find(c => c.code === 'H01' && c.payout_bridge)
      const tech = caveats.find(c => c.code === 'T01')
      const cash = caveats.find(c => c.code === 'C01')
      const downgrade = caveats.find(c => c.code === 'D02')
      if (!bridge && !payout && !tech && !cash && !downgrade) return null
      const stops = caveats.filter(c => c.action === 'pause_valuation' && c !== bridge)
      return h('p', { className: 'xb-share-bridge', role: 'status' }, bridge?.user_text || '',
        payout ? ' ' + payout.payout_bridge.user_text : '',
        tech ? ' ' + tech.user_text : '',
        cash ? ' ' + cash.price_text : '',
        downgrade ? ' ' + downgrade.user_text : '',
        stops.length ? ' 仍暂停估值：' + stops.map(c => `${c.code}：${c.user_text}`).join('；') : '')
    }

    function CaveatBanner({ caveats = [] }) {
      if (!caveats.length) return null
      const important = caveats.filter(item => item.severity !== 'info')
      const info = caveats.filter(item => item.severity === 'info')
      const row = (item, i) => h('li', { key: `${item.code}-${i}` },
        ['A02', 'H01', 'C01', 'D02'].includes(item.code) && item.source_detail?.display_text
          ? [item.user_text, h('details', null, h('summary', null,
              item.code === 'D02' ? '展开降级依据与研究假设' : item.code === 'C01' ? '展开现金流逐期来源与口径' : item.code === 'H01' ? '展开派息计算与证据' : '展开股数来源与口径'),
              item.source_detail.display_text,
              ['H01', 'C01'].includes(item.code) ? h('pre', null, JSON.stringify(item.source_detail.evidence, null, 2)) : null)]
          : `${item.user_text} 来源：${item.source || '未知'}；日期：${item.as_of || '未知'}`)
      const quality = caveats.find(item => item.code === 'Q01')
      const alerts = important.filter(c => c.code === 'AH_SKIP' || c.code === 'AH_SOURCE')
      if (quality) return h('aside', { className: 'xb-caveats', role: 'note' },
        h('strong', null, quality.user_text),
        alerts.length > 0 && h('ul', null, alerts.map(row)),
        h('details', null,
          h('summary', null, '展开缺项、降级与来源证据'), h('ul', null, caveats.filter(c => c !== quality && !alerts.includes(c)).map(row))))
      return h('aside', { className: 'xb-caveats', role: 'note' },
        h('strong', null, '提示'), h('ul', null, important.slice(0, 3).map(row)),
        important.length > 3 ? h('details', null,
          h('summary', null, `展开其余 ${important.length - 3} 条提示`),
          h('ul', null, important.slice(3).map(row))) : null,
        info.length ? h('details', null, h('summary', null, `另有 ${info.length} 条说明`),
          h('ul', null, info.map(row))) : null)
    }

    function MarkdownReport({ markdown, caveats = [], t, onDownload }) {
      return h('div', { className: 'xb-report-content' },
        h('div', { className: 'xb-report-toolbar' },
          h('button', { type: 'button', className: 'xb-print-button', onClick: onDownload }, t('downloadReport'))),
        h(CaveatBanner, { caveats }),
        ...renderMarkdown(markdown.replace(/<!-- xborder-caveats:start -->[\s\S]*?<!-- xborder-caveats:end -->\s*/g, '')),
      )
    }

    // Display-only geometry: missing observations stay missing, including gaps in lines.
    function ReitPlot({ id, title, unit, groups, series, t, line = false, stacked = false, current = null }) {
      const digits = unit === '%' || ['terms', 'residual-price'].includes(id) ? 2 : 4
      const format = (value, precision = digits) => finite(value) === null ? '—' : Number(value).toLocaleString('en-US',
        {minimumFractionDigits: precision, maximumFractionDigits: precision}) + (unit === '%' ? '%' : '')
      const values = groups.flatMap(row => row.values.map(finite)).filter(value => value !== null)
      const colors = [SCENARIO_COLORS.base, SCENARIO_COLORS.high, SCENARIO_COLORS.low]
      const width = Math.max(680, groups.length * 54 + 90), height = 300
      const left = 82, right = width - 20, top = 32, bottom = 220
      const extrema = stacked ? groups.flatMap(row => [
        row.values.map(finite).filter(v => v !== null && v > 0).reduce((a, b) => a + b, 0),
        row.values.map(finite).filter(v => v !== null && v < 0).reduce((a, b) => a + b, 0)]) : values
      const lo = Math.min(0, ...extrema, finite(current) ?? 0)
      const hi = Math.max(0, ...extrema, finite(current) ?? 0)
      const span = hi - lo || 1, y = value => bottom - (value - lo) / span * (bottom - top)
      const band = (right - left) / Math.max(1, groups.length), x = i => left + band * (i + .5)
      const pattern = j => `xb-reit-${id}-${j}`
      const fill = j => `url(#${pattern(j)})`
      const screenFill = j => ({className: 'xb-reit-fill', fill: colors[j % 3], fillOpacity: .25, style: {'--reit-print-fill': fill(j)}})
      const pointTitle = (row, j, value) => `${row.detail || row.label} · ${series[j]}: ${format(value)} ${unit === '%' ? '' : unit}${row.note ? ' · ' + row.note : ''}`
      return h('figure', {className: 'xb-chart xb-reit-plot', 'data-reit-chart': id},
        h('figcaption', {className: 'xb-chart-head'}, h('h4', {className: 'xb-chart-title'}, title),
          h('p', {className: 'xb-chart-note'}, unit)),
        values.length ? h('div', {className: 'xb-reit-chart-scroll'}, h('svg', {
          className: 'xb-svg', viewBox: `0 0 ${width} ${height}`, style: {minWidth: `${width}px`}, role: 'img', 'aria-label': `${title} · ${unit}`,
        }, h('title', null, `${title} · ${unit}`),
          h('defs', null, ...series.map((_, j) => h('pattern', {key: j, id: pattern(j), width: 8, height: 8, patternUnits: 'userSpaceOnUse'},
            h('rect', {width: 8, height: 8, fill: colors[j % 3], opacity: .18}),
            j % 3 === 0 ? h('path', {d: 'M-2 2L2 -2M0 8L8 0M6 10L10 6', stroke: 'currentColor', opacity: .55})
              : j % 3 === 1 ? h('circle', {cx: 4, cy: 4, r: 1.4, fill: 'currentColor', opacity: .6})
                : h('path', {d: 'M0 4H8M4 0V8', stroke: 'currentColor', opacity: .45})))),
          ...[0, 1, 2, 3, 4].map(i => {
            const value = lo + span * i / 4
            return h('g', {key: `tick-${i}`},
              h('line', {x1: left, x2: right, y1: y(value), y2: y(value), stroke: 'currentColor', opacity: .15}),
              h('text', {x: left - 8, y: y(value) + 4, textAnchor: 'end', fontSize: 12, fill: 'currentColor'}, format(value, 2)))
          }),
          ...groups.map((row, i) => {
            let positive = 0, negative = 0
            return h('g', {key: row.label}, ...row.values.map((raw, j) => {
              const value = finite(raw), center = x(i)
              if (value === null) return h('text', {key: j, x: center + (j - (series.length - 1) / 2) * 16, y: bottom - 5,
                fill: 'currentColor', textAnchor: 'middle', fontSize: 12}, h('title', null, pointTitle(row, j, null)), '—')
              if (line) return h('g', {key: j},
                i > 0 && finite(groups[i - 1].values[j]) !== null ? h('line', {x1: x(i - 1), y1: y(Number(groups[i - 1].values[j])),
                  x2: center, y2: y(value), stroke: colors[j % 3], strokeWidth: 2}) : null,
                h('circle', {cx: center, cy: y(value), r: 4, fill: 'currentColor', 'data-value': value}, h('title', null, pointTitle(row, j, value))),
                h('text', {x: center, y: y(value) - 9, textAnchor: 'middle', fill: 'currentColor', fontSize: 12}, format(value)))
              const start = stacked ? value < 0 ? negative : positive : 0
              if (stacked) { if (value < 0) negative += value; else positive += value }
              const w = Math.min(40, band * .7 / (stacked ? 1 : series.length))
              const bx = center - (stacked ? w / 2 : w * series.length / 2 - j * w)
              return h('rect', {key: j, x: bx, y: Math.min(y(start), y(start + value)), width: w - 2,
                height: Math.max(.8, Math.abs(y(start + value) - y(start))), ...screenFill(j), stroke: 'currentColor', strokeWidth: .7,
                'data-value': value}, h('title', null, pointTitle(row, j, value)))
            }), h('text', {x: x(i), y: bottom + 22, textAnchor: 'middle', fontSize: 12, fill: 'currentColor'}, row.label),
              row.note ? h('text', {x: x(i), y: bottom + 40, textAnchor: 'middle', fontSize: 12, fill: 'currentColor'}, row.note) : null)
          }),
          finite(current) !== null ? h('g', {'data-current-price': current},
            h('line', {x1: left, x2: right, y1: y(current), y2: y(current), stroke: 'currentColor', strokeWidth: 2, strokeDasharray: '7 4'}),
            h('text', {x: right, y: y(current) - 7, textAnchor: 'end', fontSize: 12, fill: 'currentColor'}, `${t('reitCurrent')} ${format(current)}`)) : null,
          ...series.map((name, j) => h('g', {key: name, transform: `translate(${left + j * (right - left) / series.length},280)`},
            h('rect', {width: 13, height: 10, ...screenFill(j), stroke: 'currentColor'}),
            h('text', {x: 19, y: 9, fontSize: 12, fill: 'currentColor'}, name))),
        )) : h('p', {className: 'xb-chart-note', role: 'status'}, t('reitNoData')))
    }

    function ReitPanel({ summary, result = {}, t, onResult }) {
      result = result || {}
      const [recipe, setRecipe] = useState(() => result.workbench?.recipe)
      const [edits, setEdits] = useState({})
      const [selectedTrend, setSelectedTrend] = useState(null)
      const [working, setWorking] = useState(false)
      const [error, setError] = useState('')
      const controller = useRef(null)
      const fileInput = useRef(null)
      useEffect(() => () => controller.current?.abort(), [])
      useEffect(() => {
        controller.current?.abort(); setWorking(false); setError('')
        setRecipe(result.workbench?.recipe); setEdits({}); setSelectedTrend(null)
      }, [result.workbench])
      const reit = summary?.reit
      if (!reit || !reit.fund || !reit.income || !reit.lifecycle || !reit.fiveYear ||
          typeof reit.status !== 'string' || !Number.isFinite(summary?.hurdles?.buy)) {
        return h('section', {className: 'xb-result', role: 'alert'}, t('reitVersionMismatch'))
      }
      const fmt = (v, percent = false, digits = 4) => v == null || v === '' || !Number.isFinite(Number(v)) ? '—'
        : percent ? `${(v * 100).toFixed(2)}%` : Number(v).toLocaleString('en-US', {minimumFractionDigits: digits, maximumFractionDigits: digits})
      const fmtPrice = v => fmt(v, false, 2)
      const period = row => `${row?.period_start || row?.first_date || '—'} → ${row?.period_end || row?.last_date || '—'}`
      const note = (...items) => items.filter(Boolean).join(' · ')
      const section = (key, ...children) => h('section', {className: `xb-reit-section${key === 'reitEvidence' ? ' xb-reit-secondary' : ''}`, 'aria-label': t(key)}, h('h3', null, t(key)), ...children)
      const table = (key, headers, rows) => {
        const headings = headers.map(value => typeof value === 'string' ? {label: value, title: value} : value)
        const basis = headings.findIndex(value => value.title === t('reitBasis'))
        const dateValue = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}(?:$|\s|T)/.test(value)
        const dateHeaders = ['reitPeriod', 'reitHorizon', 'reitAnnounced', 'reitRecord', 'reitExDate', 'reitPaidDate', 'reitDisclosed'].map(t)
        const dateColumns = headings.map((heading, i) => dateHeaders.includes(heading.title) || rows.some(cells => dateValue(cells[i])))
        return h('div', {className: 'xb-table-wrap xb-reit-table-scroll', tabIndex: 0, role: 'region', 'aria-label': t(key)},
          h('table', {className: `xb-table xb-table-compact${basis >= 0 ? ' xb-reit-with-basis' : ''}`, 'aria-label': t(key)},
            h('colgroup', null, ...headings.map((heading, i) => h('col', {key: i,
              className: i === basis ? 'xb-reit-basis-col' : undefined,
              style: i === basis ? {width: '25%'} : dateColumns[i] ? {width: heading.title === t('reitPeriod') ? '240px' : '116px'}
                : i === 0 && headings.length > 4 ? {width: '180px'} : undefined}))),
            h('thead', null, h('tr', null, ...headings.map((heading, i) => h('th', {key: i, scope: 'col', title: heading.title,
              className: i === basis ? 'xb-reit-basis-col' : undefined}, heading.label)))),
            h('tbody', null, ...(rows.length ? rows.flatMap((cells, i) => [
              h('tr', {key: `data-${i}`, 'data-reit-row': i}, ...cells.map((value, j) => h(j === 0 ? 'th' : 'td', {
                key: j, scope: j === 0 ? 'row' : undefined,
                className: j === basis ? 'xb-reit-basis-col' : dateColumns[j] ? 'xb-reit-date'
                  : /^[−-]?[\d,]+(?:\.\d+)?%?$/.test(String(value)) ? 'xb-reit-number' : undefined,
              }, j === basis ? h('span', {className: 'xb-reit-basis-text', title: String(value ?? '—')}, value ?? '—') : value ?? '—'))),
              basis >= 0 ? h('tr', {key: `note-${i}`, className: 'xb-reit-row-note', 'data-reit-note-for': i},
                h('td', {colSpan: headings.length - 1}, h('details', null,
                  h('summary', {'aria-label': `${cells[0]} · ${t('reitBasis')}`}, t('reitBasis')),
                  h('p', null, cells[basis] ?? '—')))) : null,
            ]) : [h('tr', {key: 'empty'}, h('td', {colSpan: headings.length}, t('reitNoData')))]))))
      }
      const facts = rows => h('dl', {className: 'xb-reit-facts'}, ...rows.map(([label, value]) =>
        h('div', {key: label}, h('dt', null, t(label)), h('dd', null, value ?? '—'))))
      const save = (content, extension) => {
        const url = URL.createObjectURL(new Blob([content], {type: 'text/plain;charset=utf-8'}))
        const a = document.createElement('a'); a.href = url; a.download = `${summary.symbol}-reit.${extension}`
        a.click(); URL.revokeObjectURL(url)
      }
      const controls = [
        ['payout', 'reitPayout', true, 0, 100], ['growth', 'reitGrowth', true, -100],
        ['exit_discount_rate', 'reitExitRate', true, -100], ['residual_per_unit', 'reitResidualInput', false, 0],
        ['buy_fee', 'reitBuyFee', true, 0], ['sell_fee', 'reitSellFee', true, 0, 100],
        ['buy_fixed_fee', 'reitBuyFixed', false, 0], ['sell_fixed_fee', 'reitSellFixed', false, 0],
      ]
      const preparedRecipe = () => {
        if (recipe?.model_id !== 'reit') throw Error(t('reitImportInvalid'))
        const assumptions = {...recipe.assumptions}
        for (const [key, label, percent, min, max] of controls) {
          if (!Object.hasOwn(edits, key)) continue
          if (key === 'residual_per_unit' && edits[key] === '') { delete assumptions[key]; continue }
          const value = Number(edits[key])
          if (edits[key].trim() === '' || !Number.isFinite(value) || value < min || (max != null && value > max) ||
              (['growth', 'exit_discount_rate'].includes(key) && value <= -100) || (key === 'sell_fee' && value >= 100)) {
            throw Error(`${t(label)}: ${t('reitInvalid')}`)
          }
          assumptions[key] = percent ? value / 100 : value
          if (key === 'growth') delete assumptions.growth_from_quarters
        }
        const next = {...recipe, assumptions}
        if (Object.hasOwn(edits, 'growth')) {
          delete next.growth_source; delete next.growth_sample_size
          if (selectedTrend) Object.assign(next, {growth_source: 'quarterly_trend_manual', growth_sample_size: selectedTrend.sample})
        }
        return next
      }
      const recalculate = async () => {
        setError(''); setWorking(true)
        controller.current?.abort(); const active = new AbortController(); controller.current = active
        try {
          const response = await fetch('/xborder/recalculate', {
            method: 'POST', credentials: 'same-origin', cache: 'no-store', signal: active.signal,
            headers: {'content-type': 'application/json', 'x-xborder-client': 'web'}, body: JSON.stringify(preparedRecipe()),
          })
          const body = await response.json()
          if (!response.ok || !body.ok) throw Error(body.message || body.error || t('reitFailed'))
          if (!active.signal.aborted) onResult(body)
        } catch (e) { if (!active.signal.aborted) setError(e.message) }
        finally { if (!active.signal.aborted) setWorking(false) }
      }
      const imported = recipe !== result.workbench?.recipe
      const pending = imported || Object.keys(edits).length > 0
      const rules = reit.assumptions?._disclosure || {}
      const growth = reit.growthEstimate || {}
      const trendValue = finite(growth.growth_value)
      const trendRate = trendValue === null ? '—' : `${trendValue > 0 ? '+' : ''}${fmt(trendValue, true)}`
      const trendApplied = reit.growthSource === 'quarterly_trend_manual' || rules.growth?.origin === 'quarterly_trend'
      const growthOrigin = t(reit.growthSource === 'quarterly_trend_manual' ? 'reitTrendManual' :
        rules.growth?.origin === 'quarterly_trend' ? 'reitQuarterTrend' : rules.growth?.origin === 'user_override' ? 'reitGrowthUser' : 'reitGrowthDefault')
      const trendSummary = `${t('reitQuarterTrend')} ${trendRate} (${t('reitTrendSample').replace('{n}', growth.sample_size ?? '—').replace('{confidence}', growth.confidence || '—')})`
      const trendWarning = finite(growth.sample_size) !== null && growth.sample_size < 4 ? t('reitTrendWarning').replace('{n}', growth.sample_size) : growth.baseline_block_reason
      const residual = reit.residualSensitivity || {}, appraisal = residual.official_appraisal || {}
      const rates = [...new Set(['buy', 'sell', 'sensitivity'].map(role => summary.hurdles[role]))].sort((a, b) => a - b)
      const priceHeaders = rates.map(rate => ({label: t('reitPriceShort').replace('{rate}', String(Number((rate * 100).toFixed(8)))),
        title: t('reitHurdle').replace('{rate}', String(Number((rate * 100).toFixed(8))))}))
      const pathHeaders = [t('reitPath'), t('reitHorizon'), 'IRR', ...priceHeaders,
        {label: t('reitDistributionShort'), title: t('reitDistributionTotal')}, {label: t('reitExitShort'), title: t('reitExitTotal')}, t('reitBasis')]
      const pathRow = (label, path, reason) => [label, path?.horizon, fmt(path?.irr, true),
        ...rates.map(rate => fmtPrice(path?.hurdle_prices?.[String(rate)]?.price)),
        fmt(path?.cash_summary?.distributions_per_unit), fmt(path?.cash_summary?.exit_per_unit),
        note(reason, path?.reason, path?.basis, path?.solver_status, path?.status) || t('reitNoData')]
      const paths = [[t('reitLife'), reit.lifecycle], [t('reitFive'), reit.fiveYear]]
      const incomeLabels = [['historical_paid', 'reitPaid', 'reitPaidBasis'], ['annual_available', 'reitAvailable', 'reitAvailableBasis'], ['forward_12m', 'reitForward', 'reitForwardBasis']]
      const metrics = [
        ['reitCurrent', summary.currentPrice, false, note(reit.fund.quote?.timestamp || summary.asOf, t('reitObserved'))],
        ['reitHurdle', summary.buyPrice, false, note(summary.asOf, t('reitEstimated'), t('reitDcfBasis'))],
        ['reitGrowthMetric', reit.assumptions?.growth, true, note(`${t('reitQuarterTrend')} ${trendRate}`,
          growth.sample_size < 4 && t('reitTrendInsufficient'), t(trendApplied ? 'reitTrendApplied' : 'reitTrendNotApplied'), growthOrigin)],
        ...incomeLabels.map(([key, label, basis]) => {
          const row = reit.income[key] || {}
          return [label, row.rate, true, note(period(row), t(row.estimated ? 'reitEstimated' : 'reitObserved'),
            t(row.status === 'observed_interval_not_ttm' ? 'reitShort' : basis))]
        }), ...paths.map(([label, path], i) => [i ? 'reitFive' : 'reitLife', path.irr, true,
          note(`${summary.asOf} → ${path.horizon || '—'}`, t('reitEstimated'), t('reitDcfBasis'))]),
      ]
      // Only structured disclosed dates belong in the overview, never prose extraction.
      const disclosedDates = [...new Set([...(rules.term_rule?.asset_dates || []),
        ...(rules.term_rule?.known_rights || []).map(row => row.rights_end)])]
        .filter(value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)).sort()
      const visibleMetrics = metrics.filter(([, amount]) => reit.status !== 'unavailable' || finite(amount) !== null)
      const latest = [...(reit.distributions || [])].filter(row => row.announced && row.announced <= summary.asOf)
        .sort((a, b) => b.announced.localeCompare(a.announced))[0]
      const quarters = [...(reit.periods || [])].filter(row => row.complete_quarter && row.basis === 'single_quarter' &&
        row.end <= summary.asOf && row.disclosed && row.disclosed <= summary.asOf).sort((a, b) => b.end.localeCompare(a.end)).slice(0, 4).reverse()
      const cash = reit.cashBasis || {}
      const sources = new Map()
      const collectSources = value => {
        if (!value || typeof value !== 'object') return
        const url = value.source_url || value.url
        if (typeof url === 'string') sources.set(url, note(value.title || value.label, url, value.observed, value.disclosed, value.page))
        Object.values(value).forEach(collectSources)
      }
      collectSources(reit)
      const sourceLink = (url, label) => /^https?:\/\//i.test(url)
        ? h('a', {href: url, target: '_blank', rel: 'noopener noreferrer'}, label) : label
      const termPaths = [
        [t('reitContract'), reit.termScenarios?.contract_reference?.lifecycle],
        [t(rules.term_rule?.rule === 'project_weighted' ? 'reitWeighted' : 'reitBaseline'), reit.lifecycle],
        [t('reitStress'), reit.termScenarios?.asset_expiry_stress?.lifecycle],
      ]
      const residualPaths = ['0', '50', '100'].map(key => [key + '%', residual.scenarios?.[key]?.lifecycle])
      const quarterDpu = row => finite(row.available) !== null && finite(row.shares) > 0 ? Number(row.available) / Number(row.shares) : null
      const plot = (id, title, groups, series, options = {}) => ReitPlot({id, title, groups, series, t, unit: t('reitUnit'), ...options})
      const hurdleLabel = t('reitHurdle').replace('{rate}', (summary.hurdles.buy * 100).toFixed(2))
      const canCompare = finite(summary.currentPrice) !== null && finite(summary.buyPrice) !== null && reit.status !== 'unavailable'
      return h('section', {className: 'xb-result xb-print-area xb-reit', 'data-instrument-type': 'reit'},
        h(CaveatBanner, { caveats: summary.caveats }),
        h('p', {className: 'xb-reit-conclusion', role: 'status'},
          `${t('reitCurrent')} ${fmtPrice(summary.currentPrice)} · ${hurdleLabel} ${fmtPrice(summary.buyPrice)} · `,
          canCompare ? t(Number(summary.currentPrice) <= Number(summary.buyPrice) ? 'reitMeets' : 'reitNotMeets') : t('reitNoValuation'),
          reit.status === 'unavailable' ? `：${note(reit.errorCode || reit.code, reit.refusal, reit.message) || t('reitNoData')}` : null,
          h('span', {className: 'xb-reit-growth-line'}, `${t('reitBaselineGrowth')} ${fmt(reit.assumptions?.growth, true)} · ${growthOrigin} ｜ ${trendSummary}`)),
        reit.status === 'unavailable' ? h('div', {className: 'xb-reit-obtained'},
          h('strong', null, t('reitObtained')), ` · ${summary.name} (${summary.symbol}) · `,
          `${t('reitPeriodCount')}: ${reit.periods?.length || 0} · ${t('reitDistributionCount')}: ${reit.distributions?.length || 0} · ${t('reitSourceCount')}: ${sources.size}`) : null,
        section('reitOverview', h('div', {className: 'xb-company'}, h('h2', null, `${t('reit')} · ${summary.name} (${summary.symbol})`)),
          h('p', null, t(reit.status === 'conditional' ? 'reitConditional' : reit.status === 'unavailable' ? 'reitUnavailable' : 'reitStatus'),
            ` · ${reit.status} · ${summary.asOf}`),
          facts([['reitExchange', summary.market], ['reitFounded', reit.fund.founded], ['reitContractTerm', reit.fund.contract_term],
            ['reitShares', `${finite(reit.fund.shares)?.toLocaleString('en-US') ?? '—'} / ${reit.fund.shares_as_of || '—'}`], ['reitCurrent', fmtPrice(summary.currentPrice)],
            ['reitProjects', (reit.rights?.projects || []).join(' / ') || '—'], ['reitTermDates', disclosedDates.join(' / ') || '—']]),
          h('details', {className: 'xb-research-details', 'data-reit-contract-text': true}, h('summary', null, t('reitContractText')),
            h('p', {className: 'xb-source'}, note(t('reitVendorText'), reit.rights?.source_kind)),
            ...(reit.rights?.terms?.length ? reit.rights.terms.map((term, i) => h('p', {key: i}, term)) : [h('p', {key: 'empty'}, t('reitNoData'))])),
          reit.refusal || reit.message ? h('p', {role: 'status'}, note(reit.errorCode || reit.code, reit.refusal, reit.message !== reit.refusal && reit.message)) : null),
        section('reitMetrics', h('div', {className: 'xb-metrics', 'data-count': visibleMetrics.length}, ...visibleMetrics.map(([label, amount, percent, hint]) =>
          h(Metric, {key: label, label: label === 'reitHurdle' ? t(label).replace('{rate}', String(Number((summary.hurdles.buy * 100).toFixed(8)))) : t(label), value: percent ? fmt(amount, true) : fmtPrice(amount), hint}))),
          h('details', {className: 'xb-research-details', 'data-reit-metric-notes': true}, h('summary', null, t('reitMetricNotes')),
            table('reitMetricNotes', [t('reitPath'), t('reitPeriod'), t('reitBasis')], [
              [hurdleLabel, summary.asOf, summary.hurdleNote],
              ...incomeLabels.map(([key, label]) => { const row = reit.income[key] || {}
                return [t(label), period(row), note(row.status, row.basis, row.reason || reit.refusal)] }),
              ...paths.map(([label, path]) => [label, `${summary.asOf} → ${path.horizon || '—'}`, note(path.status, path.basis, path.reason || reit.refusal)]),
            ]))),
        section('reitTermTable', plot('terms', t('reitTermChart'), termPaths.map(([label, path]) =>
          ({label, values: rates.map(rate => path?.hurdle_prices?.[String(rate)]?.price)})), rates.map(rate => (rate * 100).toFixed(2) + '%'), {current: summary.currentPrice}),
          table('reitTermTable', pathHeaders, [
          pathRow(t('reitContract'), reit.termScenarios?.contract_reference?.lifecycle, reit.termScenarios?.contract_reference?.reason),
          pathRow(t(rules.term_rule?.rule === 'project_weighted' ? 'reitWeighted' : 'reitBaseline'), reit.lifecycle, note(rules.term_rule?.rule, rules.term_rule?.reason)),
          pathRow(t('reitStress'), reit.termScenarios?.asset_expiry_stress?.lifecycle, reit.termScenarios?.asset_expiry_stress?.reason)])),
        section('reitResidualTable', h('p', null, note(residual.note, residual.cost_warning)),
          h('div', {'data-reit-chart-group': 'residual'},
            plot('residual-irr', `${t('reitResidualChart')} · ${t('reitIrrChart')}`, residualPaths.map(([label, path]) =>
              ({label, values: [finite(path?.irr) === null ? null : Number(path.irr) * 100]})), ['IRR'], {line: true, unit: '%'}),
            plot('residual-price', `${t('reitResidualChart')} · ${hurdleLabel}`, residualPaths.map(([label, path]) =>
              ({label, values: [path?.hurdle_prices?.[String(summary.hurdles.buy)]?.price]})), [hurdleLabel])),
          facts([['reitReference', fmt(residual.reference_per_unit)], ['reitStatus', residual.origin],
            ['reitAppraisal', fmt(appraisal.per_unit)], ['reitObservedDate', appraisal.observed], ['reitAssetValue', fmtPrice(appraisal.asset_value)],
            ['reitSource', appraisal.source_url ? sourceLink(appraisal.source_url, note(appraisal.source_url, appraisal.page)) : '—']]),
          table('reitResidualTable', pathHeaders, ['100', '50', '0'].map(key => {
            const row = residual.scenarios?.[key]
            return pathRow(`${key}%`, row?.lifecycle, note(row?.reason, row?.five_year_note))
          }))),
        section('reitHurdleTable', h('p', null, summary.hurdleNote), table('reitHurdleTable', pathHeaders, paths.map(([label, path]) => pathRow(label, path)))),
        section('reitCash', h('h4', null, t('reitLatest')),
          table('reitLatest', ['reitAnnounced', 'reitRecord', 'reitExDate', 'reitPaidDate', 'reitPerUnit', 'reitStatus'].map(t), latest ? [[
            latest.announced, latest.record_date, latest.ex_date_exchange, latest.paid_date_exchange, fmt(latest.per_unit), note(latest.status, latest.status_basis)]] : []),
          plot('quarters', t('reitQuarters'), quarters.map(row => ({label: `${row.end.slice(2, 4)}Q${Math.ceil(Number(row.end.slice(5, 7)) / 3)}`, detail: `${row.start} → ${row.end}`,
            note: `${t('reitDisclosed')} ${row.disclosed}`, values: [quarterDpu(row)]})), [t('reitDpu')]),
          h('h4', null, t('reitQuarters')), table('reitQuarters', ['reitPeriod', 'reitDpu', 'reitDisclosed', 'reitBasis'].map(t),
            quarters.map(row => [`${row.start} → ${row.end}`, fmt(quarterDpu(row)), row.disclosed, note(row.derivation, row.asset_scope, ...(row.gaps || []))])),
          h('div', {'data-reit-chart-group': 'annual'}, ...['lifecycle', 'fiveYear'].map((key, i) =>
            plot(`annual-${key}`, `${t('reitAnnualCash')} · ${paths[i][0]}`, (reit.annualCash?.[key] || []).map(row =>
              ({label: row.year, values: [row.distributions_per_unit, row.exit_per_unit]})), [t('reitDistributionTotal'), t('reitExitTotal')], {stacked: true}))),
          table('reitCash', ['reitPath', 'reitPayments', 'reitPeriod', 'reitDistributionTotal', 'reitExitTotal'].map(t), paths.map(([label, path]) =>
            [label, path.cash_summary?.payments, period(path.cash_summary), fmt(path.cash_summary?.distributions_per_unit), fmt(path.cash_summary?.exit_per_unit)])),
          h('details', {className: 'xb-research-details'}, h('summary', null, t('reitAnnualCash')),
            table('reitAnnualCash', ['reitPath', 'reitYear', 'reitDistributionTotal', 'reitExitTotal'].map(t),
              ['lifecycle', 'fiveYear'].flatMap((key, i) => (reit.annualCash?.[key] || []).map(row =>
                [paths[i][0], row.year, fmt(row.distributions_per_unit), fmt(row.exit_per_unit)])))),
          h('h4', null, t('reitCashBasis')), facts([['reitPeriod', period(cash)], ['reitUnadjusted', fmt(cash.unadjusted_annual_per_unit)],
            ['reitAdjusted', fmt(cash.adjusted_annual_per_unit)], ['reitDifference', fmt(cash.difference_per_unit)], ['reitConfidence', cash.confidence]]),
          h('p', null, note(cash.reason, rules.cash_calendar?.rule))),
        section('reitEditor', h('p', null, t('reitResidualHelp')),
          recipe ? h('div', {className: 'xb-workbench'},
            imported ? h('p', null, t('reitImported'), ': ', recipe.snapshot?.data?.reit_data?.fund?.name) : null,
            h('div', {className: 'xb-assumptions'}, ...controls.map(([key, label, percent, min, max]) => {
              const baseline = recipe.assumptions?.[key] ?? (!imported ? reit.assumptions?.[key] : null)
              const value = Object.hasOwn(edits, key) ? edits[key] : baseline == null ? '' : percent ? Number((baseline * 100).toFixed(8)) : baseline
              return h('label', {key, className: 'xb-business-field'}, h('span', {className: 'xb-assumption-name'}, t(label)),
                h('input', {type: 'number', name: key, 'aria-label': t(label), value, min, max, step: 'any', disabled: working,
                  onChange: e => {setEdits(previous => ({...previous, [key]: e.target.value})); if (key === 'growth') setSelectedTrend(null)}}),
                !imported ? h('small', {className: 'xb-source'}, note(rules[key]?.origin, rules[key]?.label)) : null)
            })),
            pending ? h('p', {className: 'xb-assumption-pending', role: 'status'}, t('reitPending')) : null,
            h('div', {className: 'xb-toolbar'}, h('button', {type: 'button', disabled: working, onClick: recalculate}, t(working ? 'reitWorking' : 'reitRecalculate')),
              h('button', {type: 'button', disabled: working, onClick: () => {setRecipe(result.workbench?.recipe); setEdits({}); setSelectedTrend(null); setError('')}}, t('reitReset'))))
            : h('p', null, t('reitNoData')),
          error ? h('p', {role: 'alert'}, error) : null,
          h('h4', null, t('reitGrowthEvidence')), facts([['reitGrowth', fmt(growth.growth_value, true)], ['reitSample', growth.sample_size],
            ['reitConfidence', growth.confidence], ['reitPeriod', period(growth)]]), h('p', null, note(growth.reason, growth.baseline_block_reason, growth.limitations)),
          h('div', {className: 'xb-toolbar'}, h('button', {type: 'button', 'data-reit-adopt-trend': true,
            disabled: working || !recipe || imported || trendValue === null, onClick: () => {
              setEdits(previous => ({...previous, growth: String(trendValue * 100)}))
              setSelectedTrend({sample: growth.sample_size}); setError('')
            }}, t('reitAdoptTrend').replace('{rate}', trendRate)),
            h('span', {className: 'xb-source', role: 'status'}, imported ? t('reitTrendImport') : trendWarning)),
          h('details', {className: 'xb-research-details'}, h('summary', null, t('reitOtherSensitivity')),
            table('reitOtherSensitivity', [t('reitPath'), t('reitLife'), t('reitFive')],
              [['growth', 'reitGrowth'], ['exit_discount_rate', 'reitExitRate'], ['payout', 'reitPayout']].flatMap(([key, label]) =>
                Object.entries(reit.sensitivity?.[key] || {}).map(([rate, row]) => [t(label) + ' ' + fmt(rate, true), fmt(row.lifecycle?.irr, true), fmt(row.five_year?.irr, true)]))))),
        section('reitEvidence', h('ul', null, ...(reit.gaps?.length ? reit.gaps : [t('reitNoGaps')]).map((gap, i) => h('li', {key: i}, gap))),
          ...(reit.dataErrors || []).map((item, i) => h('p', {key: i, role: 'alert'}, typeof item === 'string' ? item : note(item.code, item.message, item.reason))),
          h('p', null, note(reit.rights?.source_kind, reit.residual?.rule, reit.residual?.warning)),
          h('details', {className: 'xb-research-details'}, h('summary', null, `${t('reitSource')} (${sources.size})`),
            sources.size ? h('ul', null, ...[...sources].map(([url, label]) => h('li', {key: url}, sourceLink(url, label)))) : h('p', null, t('reitNoData')))),
        h('details', {className: 'xb-report'}, h('summary', null, t('report')),
          h(MarkdownReport, {caveats: summary.caveats, markdown: result.report || '', t, onDownload: () => save(result.report || '', 'md')})),
        h('details', {className: 'xb-research-details'}, h('summary', null, t('reitAdvanced')),
          h('button', {type: 'button', disabled: working || !recipe, onClick: () => {
            try {save(JSON.stringify(preparedRecipe(), null, 2), 'json'); setError('')} catch (e) {setError(e.message)}
          }}, t('reitExport')),
          h('button', {type: 'button', disabled: working, onClick: () => fileInput.current?.click()}, t('reitImport')),
          h('input', {ref: fileInput, type: 'file', hidden: true, accept: '.json,application/json', disabled: working, 'aria-label': t('reitImport'), onChange: async e => {
            const file = e.target.files?.[0]; e.target.value = ''; if (!file) return
            try {
              const next = JSON.parse(await file.text())
              if (next?.model_id !== 'reit' || typeof next.model_version !== 'string' || !next.snapshot?.id || !next.snapshot?.data?.reit_data ||
                  !next.assumptions || typeof next.assumptions !== 'object' || Array.isArray(next.assumptions)) throw Error(t('reitImportInvalid'))
              controller.current?.abort(); setWorking(false); setRecipe(next); setEdits({}); setSelectedTrend(null); setError('')
            } catch (e) {setError(e.message)}
          }})),
      )
    }


    function Coverage({ summary, t, language }) {
      const q = summary.quality
      const reference = summary.reference
      const label = q?.grade || t('ungraded')
      const date = q?.as_of || q?.evidence?.as_of || q?.evidence?.inputs?.checked_at || q?.evidence?.inputs?.checked
      const gold = summary.valuation_status === 'not_valued'
      const limits = gold ? (summary.goldNav && !summary.goldNav.archive ? [t('navLimit')] : []) : summary.trust ? [t('fundRisk')] :
        [q?.limitations ?? q?.evidence?.limitations].flat().filter(value => typeof value === 'string')
      const missing = [...(q?.missing || []), ...(q?.missing_core_fields || []), ...(q?.missing_secondary_fields || [])]
      const life = summary.referenceThresholds?.lifecycle
      const basis = life ? q.selected_route : q?.reference_basis || q?.selected_route
      const sti = summary.referenceThresholds?.cash
      const localLimit = value => {
        if (life && language === 'en') return ({
          '未分类调整保留原桥净额，延续性未证。面积代理现金权重，季末分派率 90%，增长假设 0%。':'Cash is allocated by area. Unclassified adjustments may not recur.',
          '费用与清算成本未核，按零费用税前比较，成本可能压低价值。':'Fees and liquidation costs are unverified. Zero fees are assumed before tax. Costs may reduce value.',
          '退出/残值为研究假设，期末残值及留存回收均取零，不采用五年出售价格。':'Residual value and recovery of retained cash are assumed zero. A five-year sale is excluded.',
          '参考估值非完整内在价值或交易保证。':'This reference does not establish intrinsic value or guarantee returns.',
          'A08 备用报价未经交易有效性核验，仅用于分派率核对。':'A08 backup quote is for checking yields only. Tradability is unverified.',
        })[value] || value
        if (!sti || language !== 'en') return value
        if (value === '缺七年 PE/PB、EPS，按分派不增长估算，分派可能减少或停止')
          return 'Seven years of PE/PB/EPS are unavailable. Distributions may fall or stop despite the zero-growth assumption.'
        if (value === '仅供参考，不能代表完整内在价值或保证交易收益')
          return 'This reference does not establish intrinsic value or guarantee returns.'
        return value
      }
      const evidence = language === 'en' && summary.holdings ? t('holdingsSource',summary.holdings)
        : language === 'en' && summary.trust ? t('trustSource',{...summary.trust,price:summary.currentPrice.toFixed(3)})
        : sti ? t('stiSource', {
        payments:Object.entries(q.evidence.series.distributions).map(([day,amount]) => day+' · '+amount.toFixed(4)).join(' / '),
        yieldDate:q.sources.yield_sheet.observed, trackingEnd:q.sources.manager.tracking_end,
      }) : life ? null : q?.evidence?.summary
      return h('section', { className: 'xb-coverage', 'data-reference': summary.fundThresholds ? String(reference) : Boolean(reference), 'data-grade': q?.grade || '' },
        h('div', { className: 'xb-coverage-title' },
          h('strong', null, t(gold ? 'navGrade' : reference ? 'referenceGrade' : 'coverageGrade', { grade: label })),
          date ? h('span', null, t('coverageDate', { date })) : null,
          summary.asOf ? h('span', null, t('quoteDate', { date: summary.asOf })) : null),
        gold ? h('b', null, t('navOnly')) : reference ? h('b', null, t('noTradingAdvice')) : null,
        basis ? h('span', null, t('coverageBasis', { basis: Object.hasOwn(DICT.zh, basis) ? t(basis) : basis })) : null,
        Number.isFinite(q?.coverage) ? h('span', null, t('weightCoverage', { weight: (q.coverage * 100).toFixed(4) })) : null,
        Number.isFinite(q?.verified_weight) ? h('span', null, t('verifiedWeight', { weight: (q.verified_weight * 100).toFixed(4) })) : null,
        q?.reason && (q.grade === 'C' || !q.grade) ? h('div', null, q.reason) : null,
        missing.length ? h('div', null, t('coverageGaps', { gaps: missing.join(' · ') })) : null,
        limits.length ? h('div', null, h('strong', null, t('coverageLimits')),
          h('ul', null, limits.map((value, i) => h('li', { key: i }, localLimit(value))))) : null,
        evidence && !gold ? h('details', null, h('summary', null, t('coverageEvidence')), evidence) : null)
    }

    function FundValues({ summary, t, unit }) {
      const {fundThresholds:rows, holdings, trust} = summary
      const pct = (v,n=2) => (v*100).toFixed(n)
      const grid = fixed => h('dl', { className: 'xb-range-values' }, rows.map(r =>
        h('div', { key:r.key },
          h('dt', null, fixed ? t('fund_'+r.role) : t('range_'+r.key), ' · ', pct(r.rate),'%',
            holdings && ' · '+t('fund_'+r.role)),
          h('dd', null, (fixed ? r.threshold : r.value).toFixed(6)),
          trust && !fixed && h('small', null, t('fundCase', {
            shock:r.shock, exit:pct(r.exit,0), yield:pct(r.yield,3),
          })))))
      if (holdings) return h('div', null,
        h('p', null, t('fundHolding', {date:holdings.date, weight:pct(summary.coverage,4), rest:pct(holdings.residual,4)})),
        h('p', null, t('fundCost', {management:pct(holdings.management), custody:pct(holdings.custody),
          fee:holdings.fee.toFixed(6), fx:holdings.fx})), grid(false))
      const base = rows[1]
      return h('div', null,
        h('p', null, t('fundTrust', {...trust, anchor:trust.anchor.toFixed(6)})), grid(false),
        h('h3', null, t('fundFixed', {unit})),
        h('p', null, t('fundBasis', {shock:base.shock, exit:pct(base.exit,0), dpu:trust.dpu.toFixed(6)})),
        grid(true))
    }

    function GoldNav({ summary, unit, t }) {
      if (!summary.goldNav) return h('p', {role:'status'}, t('navMissing'))
      const {rows, archive} = summary.goldNav
      return h('div', null,
        h('p', null, t('navQuote', {price:summary.currentPrice})),
        h('dl', {className:'xb-range-values'}, rows.map((r,n) =>
          h('div', {key:n},
            h('dt', null, n===1 ? t(archive ? 'navArchive' : 'navOfficial') : t('navShock',{change:n ? '+5' : '−5'})),
            h('dd', null, r.nav_cny.toFixed(4), ' ', unit),
            h('p', null, t('navPremium',{premium:(r.premium>0 ? '+' : '')+(r.premium*100).toFixed(4)})),
            h('small', null, t('navSpot',{spot:r.gold_cny_g.toFixed(4)}))))))
    }

    function RangePanel({ summary, result, t, language, onDownload }) {
      const range = summary.reference ? summary.referenceRange : summary.scenarioRange
      const thresholds = summary.referenceThresholds
      const cash = thresholds?.cash
      const life = thresholds?.lifecycle
      const rejected = life && summary.caveats.filter(c => c.code === 'A01')
      const policy = cash && summary.quality.evidence.policy
      const localPolicy = cash && language === 'en'
        ? policy.replace(/^XBorder 参考估值 (\d{4}-\d{2}-\d{2}) 假设$/, 'XBorder reference policy ($1)') : policy
      const unit = language === 'zh'
        ? summary.unit.replace('CNY/', '元/')
        : summary.unit.replace('/份', ' per unit').replace('/股', ' per share')
      return h('section', { className: 'xb-result xb-print-area xb-range' },
        h('h2', { className: 'xb-company-name' }, [summary.symbol, summary.name].filter(Boolean).join(' · ')),
        h(Coverage, { summary, t, language }),
        summary.valuation_status === 'not_valued' ? h(GoldNav, {summary, unit, t}) : range ? h('div', null,
          h('h3', null, t(summary.reference ? 'referenceRange' : 'scenarioRange', { unit })),
          life ? h('div', null,
            h('p', null, t('lifeIncome', {annual:life.annual.toFixed(8), count:life.count,
              end:life.horizon, rows:life.unclassified}), ' ', language === 'zh' ? thresholds.note : t('lifeNote')),
            h('p', null, life.backup ? t('lifeBackup') : 'Eastmoney', ' · ', summary.asOf, ' · ',
              t('lifeQuote', {price:summary.currentPrice})),
            rejected.length ? rejected.map((c,n) => h('p',{key:n},t('lifeRejected'),' · ',c.as_of,' · ',c.reason))
              : h('p',null,t('lifeNoReject')))
          : cash ? h('div', null,
            h('p', null, t('stiCash', {
              ttm:cash.ttm_sgd.toFixed(4),
              cap:cash.cap_sgd.toFixed(4),
              net:cash.net_sgd.toFixed(4),
              drag:(cash.drag * 100).toFixed(2),
            })),
            h('p', null, t('stiLimits', {
              policy:localPolicy,
              indicators:thresholds.indicators.join('/'),
            }), ' ', language === 'zh' ? thresholds.note : t('stiNote')))
          : thresholds && h('p', null, t('refPolicy', {policy:summary.quality.evidence.policy}), ' ',
            t('refUnpriced', {weight:(thresholds.unpricedWeight * 100).toFixed(4)}),
            ' ', language === 'zh' ? thresholds.note : t('refNote')),
          summary.fundThresholds ? h(FundValues, {summary, t, unit}) :
          h('dl', { className: 'xb-range-values' }, ['low','base','high'].map(key =>
            h('div', { key }, h('dt', null, t('range_' + key), thresholds &&
              ` · ${(thresholds.rows[key].rate * 100).toFixed(2)}% · ${t('ref_' + thresholds.rows[key].role)}`),
              h('dd', null, range[key].toLocaleString('en-US', { minimumFractionDigits: 4, maximumFractionDigits: cash ? 4 : 6 }))))))
          : h('p', { role: 'status' }, t('rangeUnavailable')),
        life ? h('details', null, h('summary', null, t('coverageEvidence')),
          h('p', null, language === 'en' ? summary.quality.policy.replace(/^参考估值 (.+)（(.+) 研究假设）$/, 'Reference policy $1 ($2 research assumptions)') : summary.quality.policy),
          h('p', null, life.source),
          h(CaveatBanner, { caveats: summary.caveats })) : h(CaveatBanner, { caveats: summary.caveats }),
        h('details', { className: 'xb-report' }, h('summary', null, t('report')),
          h(MarkdownReport, { markdown: result.report || '', t, onDownload })))
    }

    const books = {base:'裸持 ETF', collar:'ETF ＋ 领口', spread:'ETF ＋ 价差', total:'完整组合'}
    const opNum = x => Number.isFinite(x) ? Number(x.toPrecision(6)).toLocaleString('zh-CN',{maximumFractionDigits:7}) : '不可评价'
    const opPct = x => Number.isFinite(x) ? (100*x).toFixed(2)+'%' : '不可评价'
    function opTable(labels, rows) {
      return h('div',{className:'xb-op-scroll'},h('table',null,
        h('thead',null,h('tr',null,labels.split(' ').map(k=>h('th',{key:k},k)))),
        h('tbody',null,rows.map((row,i)=>h('tr',{key:i},row.map((v,j)=>
          h('td',{key:j},typeof v==='number'?opNum(v):v)))))))
    }

    function optionPlot(rows, series, payoff=false) {
      if (rows.length < 2) return null
      const colors=series.total&&Object.keys(series).length===2?['#8291a6','var(--dsw-alias-brand-primary,#435caa)']:['#929eae','#c18932','#9775da','#149889']
      const values=rows.flatMap(r=>Object.keys(series).map(k=>r[k])).filter(Number.isFinite)
      if(!values.length) return null
      const low=Math.min(...values), high=Math.max(...values)
      const y=v=>202-(v-low)*180/(high-low || 1)
      const x=(r,i)=>92+622*(payoff?r.spot/rows[rows.length-1].spot:i/(rows.length-1))
      const label=r=>payoff?opNum(r.spot):r.day
      const names=Object.entries(series)
      return h('figure',{style:{margin:'14px 0'}},
        h('figcaption',null,payoff?'到期损益（元） / ETF 到期价':'组合净资产（元） / 交易日',
          names.map(([k,name],i)=>h('strong',{key:k,style:{color:colors[i],marginLeft:12}},name))),
        h('svg',{viewBox:'0 0 736 238',width:'100%',role:'img','aria-label':payoff?'到期盈亏曲线':names.length===2?'裸持与组合净资产':'四组历史净资产'},
          [low,(low+high)/2,high,...(low<0&&high>0?[0]:[])].map((v,i)=>h('g',{key:i},
            h('line',{x1:92,x2:714,y1:y(v),y2:y(v),stroke:'currentColor',opacity:v===0?.5:.12}),
            h('text',{x:84,y:y(v)+4,textAnchor:'end',fill:'currentColor',fontSize:12},opNum(v)))),
          names.map(([k],i)=>h('path',{key:k,stroke:colors[i],strokeWidth:k==='total'?2.2:1.6,
            fill:'none',strokeDasharray:k==='base'?'4 3':undefined,
            d:linePath(rows.map((r,j)=>({x:x(r,j),y:Number.isFinite(r[k])?y(r[k]):NaN})))})),
          h('text',{x:92,y:226,fontSize:12,fill:'currentColor'},label(rows[0])),
          h('text',{x:714,y:226,fontSize:12,textAnchor:'end',fill:'currentColor'},label(rows[rows.length-1]))))
    }

    function optionResults(o, view, choice, select) {
      if (view==='chain') return opTable('合约 类型 到期日 行权价 单位 收盘 成交量 IV Delta Gamma Theta Vega Rho 限制',
        o.chain.map(x=>[x.code,x.side==='P'?'沽':'购',x.expiry,x.strike,x.unit,x.close,x.volume,opPct(x.iv),
          ...['delta','gamma','theta','vega','rho'].map(k=>opNum(x[k])),x.unpriced || '—']))
      if (view==='backtest') {
        const first=o.curve[0], last=o.curve[o.curve.length-1]
        if (!first || o.curve.length<2) return h('p',null,'未形成可回测的连续区间。')
        const stats=data=>opTable('持仓 年化 最大回撤 夏普 上涨月数 上涨月均 上涨捕获 下跌月数 下跌月均 下跌捕获',
          Object.entries(data).map(([k,v])=>[books[k],opPct(v.annual),opPct(v.drawdown),opNum(v.sharpe),
            v.up.months,opPct(v.up.mean),opPct(v.up.capture),v.down.months,opPct(v.down.mean),opPct(v.down.capture)]))
        return h('section',null,
          h('strong',null,first.day+' 至 '+last.day+' · '+o.curve.length+' 日 · 未对冲 '+o.unhedged+' 日'),
          h('p',null,'认沽价差累计 '+opNum(last.spread_pnl)+' 元 · 交易摩擦 '+opNum(o.fees)+' 元 · 年度净开仓支出 '+
            Object.entries(o.annual_cost).map(([y,x])=>y+' 年 '+opNum(x)+' 元').join(' / ')),
          h('p',null,'最大备兑 '+opNum(Math.max(...o.curve.map(x=>x.covered)))+' 份 · 最大认沽资金 '+
            opNum(Math.max(...o.curve.map(x=>x.put_cash)))+' 元'),
          optionPlot(o.curve,books),stats(o.metrics),
          h('details',null,h('summary',null,'双倍交易摩擦'),stats(o.stress_metrics)),
          h('details',null,h('summary',null,'信号及无解原因'),
            opTable('日期 核实合约 缺价排除 合格数 入选编码 预算 估计支出 实际支出 MA20 MA60 HV20 距60日高点 限制 排除',o.signals.map(s=>
              [s.day,s.verified,s.excluded,s.eligible,s.codes.join(' / '),s.budget,s.estimated_cost,s.filled_cost,
               opNum(s.technical?.ma20),opNum(s.technical?.ma60),opPct(s.technical?.hv20),opPct(s.technical?.drawdown60),
               s.technical?.reason || '—',JSON.stringify(s.rejected)]))),
          h('details',null,h('summary',null,'开平仓与条款调整 · '+o.trades.length),
            opTable('信号 日期 动作 编码 张数 单位 行权价 开盘 摩擦',o.trades.map(t=>
              [t.signal,t.day,t.event,t.code,t.qty,t.unit,t.strike,t.price,t.cost]))))
      }
      if (!o.candidates?.length) return null
      const c=o.candidates[choice]
      return h('section',null,
        h('strong',null,o.expiry+' 到期 · '+o.eligible+' 个合格组合'),
        h('div',{className:'xb-toolbar'},o.candidates.map((x,i)=>h('button',{key:i,type:'button',
          disabled:i===choice,onClick:()=>select(i)},x.label))),
        h('p',null,'净权利金 '+opNum(c.net_premium)+' 元 · 含摩擦 '+opNum(c.cost)+' 元 · 上涨参与 '+opPct(c.participation)),
        h('p',null,'备兑 '+opNum(c.covered)+' 份 · 认沽资金 '+opNum(c.put_cash)+' 元 · 最差损益 '+opNum(c.worst)+
          ' 元 · 平衡点 '+(c.breakeven.map(opNum).join(' / ')||'无')),
        h('p',null,'相对持平，价差下跌增量 '+opNum(c.spread_gain)+' 元'),
        opTable('情景 裸持损益 领口损益 价差净收益 超额 组合总损益', [c.up,c.flat,c.down].map(x=>
          [opPct(x.change),x.base,x.collar,x.spread,x.excess,x.total])),
        view==='screen' ? h('div',null,
          opTable('分组 编码 方向 张数 行权价 单位 收盘 摩擦', c.legs.map(x=>[x.group==='collar'?'领口':'价差',x.code,
            (x.qty>0?'买':'卖')+(x.side==='C'?'购':'沽'),Math.abs(x.qty),x.strike,x.unit,x.close,x.cost])),
          h('p',null,'合并张数 '+Object.entries(c.holdings).map(([k,v])=>k+' × '+v).join(' / ')),
          c.greeks ? opTable('Delta Gamma Theta Vega Rho',[Object.values(c.greeks)]) :
            h('p',{className:'xb-warning'},'组合敏感性暂停 · '+c.legs.map(x=>x.unpriced).filter(Boolean).join(' / '))) :
          h('div',null,optionPlot(c.curve,{base:'裸持',spread:'价差净收益',total:'完整组合'},true),
            opTable('到期价 涨跌 裸持 保护沽 备兑购 买沽 卖沽 超额 总损益',c.curve.map(x=>
              [x.spot,opPct(x.change),x.base,...x.legs,x.excess,x.total]))))
    }
    function spreadQuote(o, choice, select, report) {
      const r=o.priced[choice], p=o.policy
      const money=x=>'¥'+x.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
      const diff=x=>(x<0?'−':'+')+money(Math.abs(x))
      const notes=h('details',null,h('summary',null,'计算口径、行情来源和完整报告'),h('pre',null,report))
      if (!r) return h('section',{role:'status'},o.end+' · '+o.summary,notes)
      const pass=r.funded && r.edge>=0
      const risk=r.drawdown
      const dd=x=>x.drawdown?.count ? opPct(x.drawdown.fraction) : '无样本'
      const method=o.methods[p.method]
      const signed=x=>(x>0?'+':'')+opPct(x)
      const metric=(label,x,hint)=>h('div',{key:label},h('span',null,label),h('b',null,x),h('small',null,hint))
      const line=(label,v)=>h('div',{key:label,className:'xb-sp-line'},label,h('b',null,v))
      const title=r.funded?(pass?'达到门槛，待复核':'未达到门槛'):'资金不足'
      const bull=p.strategy==='bull_call'
      if (!bull && p.strategy!=='bear_call') {
        const names=o.coverage
        const points=x=>(x>0?'+':'')+(x*100).toFixed(2)+' 个百分点'
        const cash=x=>(x>=0?'收 ':'付 ')+money(Math.abs(x))
        const limit=x=>!x.sell && x.required>0?'免费也不达标':(x.required>=0?'至少收 ':'最多付 ')+money(Math.abs(x.required))
        const leg=x=>[x.put?'买沽 '+x.put:'',x.call?'卖购 '+x.call:''].filter(Boolean).join('　')
        const jump=(x,n)=>h('button',{type:'button','aria-pressed':n===choice,onClick:()=>select(n)},leg(x))
        const distance=x=>x==null?'—':signed(x)
        return h('section',{className:'xb-sp'},
          h('div',{className:'xb-sp-title'},h('strong',null,o.symbol+'　¥'+o.spot.toFixed(3)),
            h('span',null,(o.quote_time?o.quote_time.slice(0,19).replace('T',' ')+' 盘中':o.end+' 15:00 收盘')+' · 拟 '+o.next+' 开仓'),
            h('small',null,'可比 '+o.priced.length+' / '+o.evaluated+'　达标 '+o.passing)),
          h('div',{className:'xb-toolbar'},Object.entries(names).map(([k,v])=>
            h('button',{type:'button',key:k,disabled:!v.priced,'aria-pressed':r.strategy===k,
              onClick:()=>select(o.priced.findIndex(x=>x.strategy===k))},v.label+'　'+v.passing+' 达标 / '+v.priced+' 可比'))),
          h('div',{className:'xb-sp-card'},
            h('div',{className:'xb-sp-title'},h('strong',null,names[r.strategy].label+'　'+leg(r)),
              h('span',null,r.expiry+' 到期 · '+r.dte+' 天'),
              h('b',{className:pass?'xb-sp-pos':'xb-sp-neg'},(r.funded?title:'新增现金不足')+'　收益差 '+diff(r.edge))),
            h('div',{className:'xb-sp-metrics'},
              metric('组合期望年化',signed(r.annual_return),method+' · 目标 '+opPct(p.hurdle)),
              metric('持有期组合净利',diff(r.net),'裸持 '+diff(r.stock_net)),
              metric('期权相对裸持增益',diff(r.overlay),'已扣双边摩擦 '+money(r.cost)),
              metric('到期最大亏损',money(r.max_loss),'样本亏损占比 '+opPct(r.loss))),
            h('div',{className:'xb-sp-eq'},'盘口净'+cash(r.credit),'　／　达标需 ',h('b',null,limit(r)),
              '　·　现货 '+money(r.stock_value)+' ＋ 新增现金 '+money(r.opening)+' ＝ 占用 '+money(r.peak))),
          h('strong',null,'到期涨跌对照 · 元'),
          opTable('情景 '+r.scenarios.map(x=>signed(x.change)).join(' '),
            [['裸持','stock'],['期权增益','overlay'],['组合净利','net']].map(([name,k])=>[name,...r.scenarios.map(x=>diff(x[k]))])),
          h('p',{className:'xb-sp-note'},'同一批 '+r.samples+' 个历史窗口 · 实取'+o.methods[r.chosen]+'。'+o.risk_note),
          risk?.count ? h('div',null,
            h('strong',null,'历史单笔对照 · 约 '+risk.band+' 天 · 有效 '+risk.count+' / 排除 '+risk.excluded),
            opTable('持仓 平均收益 平均最大回撤 最差最大回撤',[
              ['裸持',opPct(risk.bare),opPct(risk.bare_dd),opPct(risk.bare_worst)],
              ['当前策略',opPct(risk.total),opPct(risk.dd),opPct(risk.worst)]]),
            h('p',null,'相对裸持收益 '+points(-risk.cost)+'　平均回撤改善 '+points(risk.relief)))
            : h('p',null,'暂无有效历史回撤样本'),
          h('details',null,h('summary',null,'查看盘口、资金与五种估计'),
            h('p',null,(r.sell?'卖购 '+r.sell+' 买一 '+r.bid.toFixed(4)+' · 锁券 10,000 份　':'')+
              (r.buy?'买沽 '+r.buy+' 卖一 '+r.ask.toFixed(4)+'　':'')+'可见深度 '+r.depth+' 张。'),
            h('p',null,'按现货市值、买沽支出及开仓摩擦计算占用，卖购款不抵预留。单买沽变价联动占用，领口固定买沽价反推卖购门槛。'),
            opTable('方法 裸持 组合净利 组合年化 收益差',Object.entries(o.methods).map(([k,v])=>
              [v,diff(r.method_stock[k]),diff(r.method_net[k]),signed(r.method_annual[k]),diff(r.method_edges[k])]))),
          h('strong',null,'各档行权价 · 点击查看推导'),
          h('p',{className:'xb-sp-note'},'跌幅与涨幅均为行权价相对现价的距离。按新增现金是否足够、组合年化排序。仅列同刻有深度的非实值合约。'),
          opTable('到期日 行权价 下方距 上方距 权利金 达标门槛 期权增益 组合年化 最大亏损',o.priced.map((x,n)=>
            [x.expiry,jump(x,n),distance(x.downside),distance(x.upside),cash(x.credit),limit(x),diff(x.overlay),signed(x.annual_return),money(x.max_loss)])),
          notes)
      }
      const threshold=x=>bull && x<=0?'无正价':money(x)
      const toggle=(row,n)=>h('button',{type:'button','aria-pressed':n===choice,onClick:()=>select(n)},row.low.toFixed(2)+' / '+row.high.toFixed(2))
      return h('section',{className:'xb-sp'},
        h('div',{className:'xb-sp-title'},h('strong',null,o.symbol+'　¥'+o.spot.toFixed(3)),
          h('span',null,(o.quote_time?o.quote_time.slice(0,19).replace('T',' ')+' 盘中':o.end+' 15:00 收盘')+' · 拟 '+o.next+' 开仓'),
          h('small',null,o.priced.length+' / '+o.evaluated+' 组可比　'+o.passing+' 组达标')),
        h('div',{className:'xb-sp-card'},
          h('div',{className:'xb-sp-title'},h('strong',null,(bull?'买购 ':'卖购 ')+r.low.toFixed(2)+(bull?'　卖购 ':'　买购 ')+r.high.toFixed(2)),
            h('span',null,r.expiry+' 到期 · '+r.dte+' 天 · 一组'),
            h('b',{className:pass?'xb-sp-pos':'xb-sp-neg'},title+'　'+diff(r.edge))),
          h('div',{className:'xb-sp-metrics'},
            metric('单笔期望年化',h('span',{className:pass?'xb-sp-pos':'xb-sp-neg'},signed(r.annual_return)),method+' · 目标 '+opPct(p.hurdle)),
            metric('持有期收益率',signed(r.holding_return),'预计净利 '+diff(r.net)),
            metric('单笔资金占用',money(r.peak),'保证金 '+money(r.locked)),
            metric('最大合同亏损',money(r.option_limit),'含摩擦 · 持有至到期')),
          bull ? h('div',{className:'xb-sp-eq'},'盘口净付 '+money(-r.credit)+'　／　最高可付 '+threshold(r.required),
            '　·　预计到期收入 '+money(r.payout)+' − 摩擦 '+money(r.cost)+' − 净付 '+money(-r.credit))
          : h('div',{className:'xb-sp-eq'},'盘口净收 ',h('b',null,money(r.credit)),'　／　最低应收 ',h('b',null,money(r.required)),
            '　≈ 赔付 '+money(r.payout)+' ＋ 摩擦 '+money(r.cost)+' ＋ 目标净利 '+money(r.target))),
        h('div',{className:'xb-sp-grid'},
          h('div',null,h('strong',null,'资金与定价'),line('开仓瞬时需求',money(r.opening)),
            line('组合保证金 ＋ 追保预留',money(r.locked)+' ＋ '+money(r.reserve)),
            line(bull?'按目标收益所需到期收入':'按目标收益允许的赔付',money(r.allowed)),line((bull?'到期收入 · ':'预计赔付 · ')+r.samples+' 个窗口',money(r.payout))),
          h('div',null,h('strong',null,'持仓风险'),line('历史最大毛回撤 / 价差宽度',dd(r)),
            line('同期限相近合约',risk?'有效 '+risk.count+' · 排除 '+risk.excluded:'资料不可用'),
            line('期权亏损样本占比',opPct(r.loss)),line('自动解除日',r.unlock))),
        h('p',{className:'xb-sp-note'},o.risk_note),
        h('strong',null,'同一组行权价 · 五种估计'),
        opTable(bull?'方法 到期收入 最高可付 期望净利 单笔年化 距门槛':'方法 预计赔付 最低应收 期望净利 单笔年化 距门槛',Object.entries(o.methods).map(([k,v])=>[
          h('span',{className:k===p.method?'xb-sp-active':''},v),money(r.estimates[k]),threshold(r.method_required[k]),
          diff(r.method_net[k]),signed(r.method_annual[k]),diff(r.method_edges[k])])),
        h('small',null,'单笔年化 = 期望净利 ÷ 单笔占用 × 365 ÷ 持有天数。保守口径取前三项最低净利。'),
        h('details',null,h('summary',null,'查看盘口与资金假设'),
          h('p',null,'卖 '+r.sell+' 买一 '+r.bid.toFixed(4)+'　买 '+r.buy+' 卖一 '+r.ask.toFixed(4)+'　两腿可见深度取小 '+r.depth+' 张'),
          h('p',null,'单笔占用取开仓需求与保证金加预留中的较大值。按卖腿最新成交价估保证金，开仓前须复核盘口、追保及实物交收资金。')),
        h('strong',null,'可比组合 · 按资金可覆盖、单笔期望年化排序'),
        h('p',{className:'xb-sp-note'},'点击行权价查看推导。只评价同刻有深度的组合，报价不保证成交。'),
        opTable((bull?'到期日 买购／卖购 净付 最高可付 占用 ':'到期日 卖购／买购 净收 最低应收 占用 ')+(p.method==='three_max'?'长期年化':'所选年化')+' 保守年化 最大亏损 资金',
          o.priced.map((x,n)=>[x.expiry,toggle(x,n),money(Math.abs(x.credit)),threshold(x.required),money(x.peak),signed(p.method==='three_max'?x.method_annual.history:x.annual_return),
            signed(x.method_annual.three_max),money(x.option_limit),x.funded?'可覆盖':'不足'])),
        notes)
    }


    function protectionResult(o,choice,select,phase,setPhase) {
      const quote=o.mode==='quote', row=o.rows[choice]||o.rows[0], account=row.phases?.[phase]
      const amount=x=>Number.isFinite(x)?'¥'+x.toLocaleString('zh-CN',{maximumFractionDigits:2}):'—'
      const change=x=>Number.isFinite(x)?h('span',{className:x>0?'xb-sp-pos':x<0?'xb-sp-neg':''},
        (x>0?'+':'')+(100*x).toFixed(2),h('span',{className:'xb-op-unit'},' 个百分点')):'—'
      const pick=(r,i)=>h('button',{type:'button','aria-pressed':r===row,onClick:()=>select(i),
        title:quote?r.name+' · '+r.expiry:r.name},r.name)
      const caption=quote?'选择策略查看报价。金额按全部组数合计，负净付代表收款。':'选择策略查看连续持有结果。均值含未开仓窗口，回撤取单笔最大回撤均值。差值单位为百分点。'
      const legs=r=>[r.sold?'卖购 '+r.sold:'',r.bought?(r.strategy==='collar'||r.strategy==='protective_put'?'买沽 ':'买购 ')+r.bought:''].filter(Boolean).join(' · ')
      const phaseName=['双数月到期','单数月到期']
      const metric=(label,v,hint)=>h('div',{key:label},h('span',null,label),h('b',null,v),h('small',null,hint))
      return h('section',{className:'xb-sp xb-business '+(quote?'xb-op-quotes':'xb-op-history')},
        h('div',{className:'xb-business-heading'},h('h2',null,quote?(o.quote_time?'盘中估值':'最近收盘估值'):'单笔保护对比'),
          h('span',null,o.symbol+'　'+(quote?(o.quote_time||o.end+' 收盘')+' ¥'+o.spot:o.start+' 至 '+o.end))),
        h('p',{className:'xb-business-lead'},'敞口 '+amount(o.params.exposure)+'　到期跌 '+opPct(o.params.shock)+'，最多亏 '+opPct(o.params.loss),
          quote?'　可锁定 '+opNum(o.locked)+' 份':''),
        o.gaps.length>0 && h('p',{className:'xb-warning',role:'alert'},'资料缺口 · '+o.gaps.join('，')+'。缺价日未计入观察回撤，可能低估风险。'),
        h('p',{className:'xb-sub'},caption),
        h('label',{className:'xb-all-cols'},h('input',{type:'checkbox'}),'展开全部列'),
        quote?opTable('策略 到期 卖出 买入 组数 覆盖 净付 上限 压力盈亏 上涨让利 结果',o.rows.map((r,i)=>
          [pick(r,i),r.expiry,...(r.tested?[r.sold??'—',r.bought??'—',r.n,opPct(r.coverage),amount(r.debit),amount(r.limit),amount(r.stress),amount(r.upside_cost),r.meets?'达标':'未达标']:
            ['—','—','—','—','—','—','—','—','无可用组合'])])):
          opTable('策略 开仓/机会 裸持收益 组合收益 收益差 裸持回撤 组合回撤 回撤改善',o.rows.map((r,i)=>
            [pick(r,i),r.entered+'/'+r.trades.length,...(r.valid?[opPct(r.bare_gain),opPct(r.gain),change(r.gain-r.bare_gain),opPct(r.bare_dd),opPct(r.dd),change(r.bare_dd-r.dd)]:Array(6).fill('—'))])),
        quote && o.rows.filter(r=>r.strategy==='collar' && r.plans).map(r=>
          h('div',{className:'xb-sp-card',key:r.expiry},
            h('strong',null,'领口三档 · '+r.expiry),
            h('p',{className:'xb-sub'},'主表按当前盘口。目标挂单允许超过一档数量，混合档可拆分行权价。上限已预留摩擦，盈亏含摩擦。一档数量不保证成交。'),
            r.tested?opTable('方案 每腿张数/可见量 净付 上限 摩擦 余量 跌'+opPct(o.params.shock)+'盈亏 涨'+opPct(o.params.shock)+'盈亏 结果',
              Object.values(r.plans).map(t=>[t.label,
                h('div',null,t.legs.map(l=>h('div',{key:l.code,title:l.code+' · '+l.stamp},
                  (l.side==='C'?'卖购 ':'买沽 ')+l.strike+' × '+l.n+'/'+l.depth+' @ '+l.price.toFixed(4)))),
                amount(t.debit),amount(t.limit),amount(t.cost),amount(t.buffer),amount(t.stress),amount(t.upside),
                (t.meets?(t.waiting?'仅理论达标':'达标'):'未达标')+(t.waiting?' · 深度不足，等待成交':'')])):
              h('p',null,'无可比领口，请检查有效双边报价、敞口和可锁份额。'))),
        quote?h('div',{className:'xb-sp-card'},
          h('strong',null,row.name+'　'+row.expiry+'　'+(row.tested?legs(row):'无可用组合')),
          row.tested>0 && h('div',{className:'xb-sp-metrics'},
            metric('到期压力盈亏',amount(row.stress),row.meets?'达到保护目标':'未达到保护目标'),
            metric('净权利金',amount(row.debit),'净付上限 '+amount(row.limit)),
            metric('期权净补偿',amount(row.relief),'扣除双边摩擦 '+amount(row.cost)),
            metric('对称上涨时让利',amount(row.upside_cost),row.codes.join(' / '))),
          row.tested>0 && h('div',{className:'xb-sp-eq'},'净补偿 = 到期赔付 '+amount(row.payout)+' − 净付权利金 '+amount(row.debit)+' − 双边摩擦 '+amount(row.cost))):
        h('div',null,
          h('div',{className:'xb-business-heading'},h('h2',null,'连续持有 · '+row.name),
            h('div',{className:'xb-toolbar'},phaseName.map((label,i)=>h('button',{key:i,type:'button','aria-pressed':phase===i,onClick:()=>setPhase(i)},label)))),
          account?.nav?h('div',null,
            h('div',{className:'xb-sp-metrics'},
              metric('累计收益',opPct(account.gain),'裸持 '+opPct(o.gain)),
              metric('收益差',change(account.gain-o.gain),'组合减裸持'),
              metric('最大回撤',opPct(account.dd),'裸持 '+opPct(o.dd)),
              metric('回撤改善',change(o.dd-account.dd),'裸持减组合')),
            h('p',{className:'xb-sub'},'期初等值 ETF 固定份额 · 开仓 '+account.entered+' / '+account.ledger.length+' 次 · 两条路径分别滚动，间隔裸持。'),
            optionPlot(o.dates.map((day,i)=>({day,base:o.bare[i],total:account.nav[i]})),{base:'裸持',total:row.name})):
            h('p',{className:'xb-warning'},'连续路径资料不完整，暂停该组比较。'),
          h('details',{className:'xb-research-details'},h('summary',null,'全部策略 · 连续持有对比'),
            opTable('策略 到期月 开仓/机会 累计收益 收益差 最大回撤 回撤改善',o.rows.flatMap(r=>r.phases.map(a=>
              [r.name,a.phase?'单':'双',a.entered+'/'+a.ledger.length,...(a.nav?[opPct(a.gain),change(a.gain-o.gain),opPct(a.dd),change(o.dd-a.dd)]:['缺口','—','—','—'])])))),
          h('details',{className:'xb-research-details'},h('summary',null,row.name+' · 单笔开仓和到期记录'),
            opTable('开盘日 到期日 结果 候选合约 组数 压力盈亏 期权盈亏 裸持收益 组合收益',row.trades.map(x=>
              [x.date,x.expiry,x.reason,x.order.codes?.join(' / ')||'—',x.order.n??'—',amount(x.fill?.stress),amount(x.net),opPct(x.bare_gain),opPct(x.gain)])))),
        h('details',{className:'xb-research-details'},h('summary',null,'计算口径与资料来源'),o.notes.map((v,i)=>h('p',{key:i},v))))
    }


    function OptionsPanel({initialView='chain'}={}) {
      const [form,setForm]=useState({symbol:'510300',shares:'100000',fee:'',slip:'',up:'10',down:'10',target:'7',
        spread_cap:'50',budget:'1',min_days:'25',max_days:'50',roll:'5',start:'',end:'',spread_floor:'0',excess_floor:'0'})
      const [values,setValues]=useState({strategy:'holdings',moves:'-20,-10,-5,0,5,10,20',method:'three_max',capital:'25000',hurdle:'5',markup:'20',
        fee:'2',slip:'0.0001',first:'30',last:'60'})
      const held=!['bear_call','bull_call'].includes(values.strategy)
      const valueFields={capital:held?'新增现金上限 元':'资金上限 元',hurdle:'目标年化 %',markup:'保证金上浮 %',
        fee:'单边手续费 元/张',slip:'单边滑点 元/份',first:'最短自然日',last:'最长自然日'}
      const [view,setView]=useState(initialView)
      const [phase,setPhase]=useState(0)
      const [choice,setChoice]=useState(0)
      const [data,setData]=useState(null)
      const [error,setError]=useState('')
      const [pending,setPending]=useState(false)
      const request=useRef(null)
      useEffect(()=>()=>{ request.current?.abort(); request.current=null },[])
      const operation=view==='payoff'?'screen':view
      const protect=operation==='protect',roll=operation==='roll',valuation=roll || protect || operation==='value'
      const [sampling,setSampling]=useState('close')
      const protectionFields={exposure:'等效敞口 元',shock:'到期跌幅 %',loss:'最多亏损 %',fee:valueFields.fee,slip:valueFields.slip}
      const [shield,setShield]=useState({mode:'history',exposure:'200000',shock:'10',loss:'5',locked:'0',fee:'2',slip:'0.0001'})
      const timed=operation==='value'||(protect&&shield.mode==='quote')
      const adjust=(k,v)=>{stop();setShield({...shield,[k]:v})}
      const stop=()=>{
        request.current?.abort(); request.current=null
        setPending(false); setError('')
      }
      const reset=()=>{
        stop(); setData(null); setChoice(0); setPhase(0)
      }
      const update=(k,v)=>{reset();setForm({...form,[k]:v})}
      const fields={shares:'底仓份额',fee:'单边手续费 元/张',slip:'单边滑点 元/份',up:'上涨情景 %',target:'组合最低涨幅 %',
        down:'下跌幅度 %',budget:'净支出上限 %',spread_cap:'价差规模上限 %',min_days:'最短自然日',max_days:'最长自然日',
        roll:'提前展期交易日',spread_floor:'价差净收益和下跌增量均须超过 %',excess_floor:'下跌超额须超过 %'}
      const run=async()=>{
        if(valuation) stop(); else reset()
        const controller=new AbortController()
        request.current=controller
        setPending(true)
        try {
          const query={symbol:form.symbol,operation}
          if(timed&&sampling==='intraday') query.sampling=sampling
          if (!valuation && form.end) query.end=form.end
          if (operation==='backtest' && form.start) query.start=form.start
          if (operation!=='chain') {
            query.params=valuation&&!protect?{method:values.method}:{}
            if (protect) {
              query.mode=shield.mode
              if(shield.mode==='quote'){
                if(!shield.locked.trim() || !Number.isSafeInteger(+shield.locked))throw Error('请填写可锁定份额')
                query.locked=+shield.locked
              }
            }
            if (operation==='value') {
              query.params.strategy=values.strategy
              if (held) {
                const parts=values.moves.split(/[,，]/)
                if (parts.some(v=>!v.trim() || !Number.isFinite(Number(v)) || Number(v)<-100))
                  throw Error('请用逗号分隔涨跌幅，最低为 -100%')
                query.params.moves=[...new Set(parts.map(v=>Number(v)/100))].sort((a,b)=>a-b)
              }
            }
            const inputs=protect?shield:valuation?values:form
            for (const [k,label] of Object.entries(protect?protectionFields:valuation?valueFields:fields)) {
              if (roll && ['first','last'].includes(k)) continue
              if (operation==='value' && held && k==='markup') continue
              if (!inputs[k].trim() || !Number.isFinite(Number(inputs[k]))) throw Error('请填写'+label)
              query.params[k]=Number(inputs[k])/(label.endsWith('%')?100:1)
            }
          }
          const res=await fetch('/xborder/options',{method:'POST',credentials:'same-origin',cache:'no-store',
            headers:{'content-type':'application/json','x-xborder-client':'web'},signal:controller.signal,body:JSON.stringify(query)})
          const body=await res.json()
          if (!res.ok || !body.ok || !body.options) throw Error(body.message || '期权研究失败')
          if(query.sampling && (body.options.sampling!==query.sampling || !body.options.quote_time))
            throw Error('未返回盘中同批报价')
          if (request.current===controller) {
            const prior=protect&&data?.options.rows[choice]
            const next=prior?body.options.rows.findIndex(r=>r.strategy===prior.strategy&&r.expiry===prior.expiry):-1
            setChoice(next>=0?next:0)
            setData({...body,submitted:{values,shield,form}})
          }
        } catch(e) {
          if (request.current===controller) setError(e.message)
        } finally {
          if (request.current===controller) {request.current=null;setPending(false)}
        }
      }
      const save=ext=>{
        const a=document.createElement('a')
        a.href=URL.createObjectURL(new Blob([ext==='md'?data.report:JSON.stringify({options:data.options})],{type:'text/plain;charset=utf-8'}))
        a.download='xborder-'+form.symbol+'-'+operation+'.'+ext
        a.click(); URL.revokeObjectURL(a.href)
      }
      const o=data?.options
      const input=(k,label,type='number')=>h('label',{key:k},label,h('input',{type,step:'any',value:form[k],
        placeholder:k==='fee'||k==='slip'?'必填':undefined,onChange:e=>update(k,e.target.value)}))
      const trail=data?.submitted
      const dirty=!!trail && JSON.stringify(trail)!==JSON.stringify({values,shield,form})
      const undo=()=>{stop();setShield(trail.shield);setValues(trail.values);setForm(trail.form)}
      const change=(k,v)=>{stop();setValues({...values,[k]:v})}
      const field=(k,label,source,edit,range)=>{
        const value=source[k]
        return h('div',{className:'xb-business-field',key:k},
          h('label',null,h('span',{className:'xb-assumption-name'},label),
            h('input',{type:'number',step:'any',value,onChange:e=>edit(k,e.target.value)})),
          range && h('input',{type:'range','aria-label':label+' 滑块',min:Math.min(0,+value),max:Math.max(range[0],+value),step:range[1],
            value:value||0,onChange:e=>edit(k,e.target.value)}))
      }
      const actions={value:'期权单笔估值',protect:'敞口保护',roll:'估值门槛回测',chain:'期权链',screen:'策略筛选',payoff:'收益模拟',backtest:'历史回测'}
      const tab=k=>h('button',{type:'button',key:k,'aria-pressed':view===k,onClick:()=>{
        if ((k==='payoff'?'screen':k)!==operation) reset()
        if (['roll','value','protect'].includes(k) ? !['510300','588000'].includes(form.symbol) : form.symbol==='588000')
          setForm({...form,symbol:''})
        setView(k)
      }},actions[k])
      const hint=protect?'输入需要保护的 ETF 市值和可承受的到期损失。比较五种策略的成本与上涨空间。':
        roll?'按同一批合约，对照机械滚动和达到年化门槛才开仓的结果。':
        valuation?'按所选时点的盘口估计单笔收益、资金占用和到期盈亏。':'查看历史行情，模拟现货、领口和认沽价差。'
      return h('section',{className:'xb-workbench xb-options'},
        h('header',{className:'xb-header'},h('div',null,h('h1',{className:'xb-title'},'ETF 期权研究'),
          h('p',{className:'xb-sub'},hint)),h('span',{className:'xb-header-meta'},o?'数据截至 '+(o.quote_time||o.end):'人民币 · 按需计算')),
        h('nav',{className:'xb-toolbar xb-op-nav','aria-label':'期权研究工具'},Object.keys(actions).map(tab)),
        h('section',{className:'xb-business'},
        h('div',{className:'xb-business-heading'},h('h2',null,actions[view]),h('span',null,protect?
          (shield.mode==='history'?'约 45 天 · 持有至到期 · 未达标则裸持':'30–60 天 · 同批双边报价'):operation==='value'?
          (held?'已有 10,000 份 · 每腿一张 · 持有至到期':'一组 · 无现货 · 持有至到期'):'')),
        h('div',{className:'xb-assumptions xb-op-main'},
          h('label',{className:'xb-business-field'},'期权标的',
          h('select',{'aria-label':'期权标的',value:form.symbol,onChange:e=>{update('symbol',e.target.value);setShield({...shield,locked:'0'})}},
            !form.symbol && h('option',{value:'',disabled:true},'请重新选择支持的标的'),
            h('option',{value:'510300'},'510300 · 沪深300'),valuation
              ? h('option',{value:'588000'},'588000 · 科创50')
              : h('option',{value:'510500'},'510500 · 中证 500 ETF'),
            !valuation && h('option',{value:'159915'},'159915 · 创业板 ETF'))),
          timed && h('label',null,'报价时点',h('select',{'aria-label':'报价时点',value:sampling,
            onChange:e=>{reset();setSampling(e.target.value)}},
            h('option',{value:'close'},'最近收盘'),h('option',{value:'intraday'},'盘中同批盘口'))),
          operation==='value' && h('label',null,'估值策略',h('select',{'aria-label':'估值策略',value:values.strategy,onChange:e=>change('strategy',e.target.value)},
            Object.entries({holdings:'现货 · 三策略比较',covered_call:'备兑',protective_put:'保护性认沽',collar:'领口',bear_call:'认购熊市价差 · 卖低买高',bull_call:'认购牛市价差 · 买低卖高'})
              .map(([key,v])=>h('option',{value:key,key},v)))),
          (roll||operation==='value') && h('label',null,'赔付估计',
            h('select',{'aria-label':'赔付估计',value:values.method,onChange:e=>change('method',e.target.value)},
              Object.entries({three_max:'保守 · 组合净利取低',history:'长期历史',rv20:'20日波动调整',rv60:'60日波动调整',pair_max:roll||values.strategy!=='bear_call'?'长期与60日取低':'长期与60日取大'})
                .map(([key,v])=>h('option',{value:key,key},v)))),
          (roll||operation==='value') && field('hurdle',valueFields.hurdle,values,change,[15,.1]),
          roll && field('capital','价差本金 / 新增现金上限 元',values,change,[100000,1000]),
          protect && h('label',null,'保护模式',h('select',{value:shield.mode,onChange:e=>{reset();setShield({...shield,mode:e.target.value})}},
              h('option',{value:'history'},'历史回测'),h('option',{value:'quote'},'保护报价'))),
          protect && ['exposure','shock','loss'].map(k=>field(k,protectionFields[k],shield,adjust,k==='exposure'?[500000,5000]:[k==='shock'?30:15,.5])),
          protect && shield.mode==='quote' && field('locked','可锁定 ETF 份额',shield,adjust),
          operation==='backtest' && input('start','开始日（默认近五年）','date'),
          !valuation && input('end','截至日（默认最近收盘）','date')),
        protect && h('p',{className:'xb-sub'},shield.mode==='quote'?'只有可锁定的同标的 ETF 能用于备兑和领口。切换标的后需重新填写份额。':'假设足额持有对应 ETF。只检验指定到期跌幅，期间回撤和更深跌幅可能超过目标。'),
        (protect||roll) && h('details',{className:'xb-other-assumptions'},
          h('summary',null,roll?'费用与保证金':'手续费与滑点'),
          h('div',{className:'xb-assumptions'},(roll?['fee','slip','markup']:['fee','slip']).map(k=>field(k,valueFields[k],protect?shield:values,protect?adjust:change)))),

        operation==='value' && h('details',{className:'xb-sp-form'},
          h('summary',null,(held?'涨跌情景与费用　·　新增现金上限 ¥'+values.capital:'资金与费用设置　·　上限 ¥'+values.capital+'　·　保证金上浮 '+values.markup+'%')+'　·　'+values.first+'–'+values.last+' 天'),
          held && h('label',null,'到期涨跌 %（逗号分隔）',h('input',{style:{width:'min(100%,300px)'},value:values.moves,
            onChange:e=>change('moves',e.target.value)})),
          h('p',null,held?'情景只用于到期对照。已持有现货按市值计入年化，现金上限只检查买沽和开仓费用。':'资金上限只判断能否开仓。年化按单笔资金占用计算。'),
          h('div',{className:'xb-op-inputs'},Object.entries(valueFields).filter(([k])=>k!=='hurdle' && (!held || k!=='markup')).map(([k,label])=>
            h('label',{key:k},label,h('input',{type:'number',step:'any',value:values[k],
              onChange:e=>change(k,e.target.value)}))))),
        operation!=='chain' && !valuation && h('div',null,
          h('p',null,'部分领口 ＋ 熊市认沽价差 · 研究假设可修改。各收益门槛以底仓市值为分母，费用与滑点需填写。'),
          h('div',{className:'xb-op-inputs'},Object.entries(fields).map(([k,label])=>input(k,label)))),
        h('div',{className:'xb-business-action'},
          h('button',{type:'button',className:'xb-run',disabled:pending||!form.symbol,onClick:run},pending?'计算中…':operation==='chain'?'读取期权链':
            protect?'计算保护方案':roll?'对照五种策略':operation==='backtest'?'回放历史':'计算组合'),
          pending && h('button',{type:'button',onClick:stop},'取消'),
          dirty && h('button',{type:'button',onClick:undo},'撤销待算修改'),
          !form.symbol && h('span',{role:'status'},'原标的不支持此功能，请重新选取。'),
          dirty && h('span',{role:'status',className:'xb-assumption-pending'},'假设已修改，尚未计算。下方仍为上次结果。'),
          o && !pending && !dirty && ['json','md'].map(ext=>h('button',{key:ext,type:'button',onClick:()=>save(ext)},'导出 '+ext.toUpperCase()))),
        o?.quote_policy && h('details',null,
          h('summary',null,'ETF '+o.reference_time+' · 查看逐腿报价和排除原因'),
          h('p',null,o.quote_policy,o.history_end?' 历史截至 '+o.history_end+'，盘中按当日开仓。':''),
          opTable('合约 时间 相对ETF(秒) 买一/张 卖一/张 状态',o.chain.map(x=>[
            x.code,x.stamp||'—',x.offset_seconds??'—',
            x.book?x.book.bid+'/'+x.book.bid_size:'—',x.book?x.book.ask+'/'+x.book.ask_size:'—',x.reason||'有效']))),
        error && h('p',{className:'xb-warning',role:'alert'},error+(o?'。下方仍为上次结果。':''))),
        o && operation==='value' && spreadQuote(o,choice,setChoice,data.report),
        o && protect && protectionResult(o,choice,setChoice,phase,setPhase),
        o && roll && h('section',{className:'xb-sp'},
          h('h3',null,o.symbol+'　'+o.start+' 至 '+o.end+' · 单笔门槛 '+opPct(o.params.hurdle)),
          o.gaps.map((x,i)=>h('p',{className:'xb-warning',key:i},x)),
          h('details',null,h('summary',null,'计算口径与资料来源'),o.notes.map((x,i)=>h('p',{key:i},x))),
          h('strong',null,'累计收益差 = 门槛 − 机械　·　回撤改善 = 机械 − 门槛'),
          opTable('策略 A B 到期月 开仓/机会 机械收益 门槛收益 收益差 机械回撤 门槛回撤 回撤改善 越界日',o.rows.map(r=>
            [r.name,r.a==null?'—':opPct(r.a),r.b==null?'—':opPct(r.b),r.phase?'单':'双',r.entered+'/'+r.count,
             ...(r.gaps?['有缺口','—','—','—','—','—']:[r.mechanical.gain,r.gated.gain,r.gain_delta,r.mechanical.dd,r.gated.dd,r.relief].map(x=>opPct(x))),String(r.suspect)]))),
        o && !valuation && h('div',null,
          h('h3',null,o.symbol+' · '+o.start+' 至 '+o.end+(o.spot?' · ETF 收盘 '+opNum(o.spot)+' · 1M Shibor '+opPct(o.rate):'')),
          o.status!=='ok' && h('p',{role:'alert',className:'xb-warning'},
            o.status==='incomplete'?'数据不完整，计算已暂停':'没有合格组合'),
          o.notes.map((n,i)=>h('p',{key:i},n)),
          o.technical && h('p',null,'标的行情 · '+o.technical.day+' · '+(o.technical.reason ||
            'MA20 '+opNum(o.technical.ma20)+' · MA60 '+opNum(o.technical.ma60)+' · HV20 '+opPct(o.technical.hv20)+
            ' · 距 60 日高点 '+opPct(o.technical.drawdown60))),
          o.gaps.length>0 && h('details',{open:o.gaps.length<4},h('summary',null,'数据缺口 · '+o.gaps.length+' 项 · '+o.gaps[0]),
            o.gaps.slice(1).map((n,i)=>h('div',{key:i,className:'xb-warning'},n))),
          o.exclusions?.length>0 && h('details',null,h('summary',{className:'xb-warning'},'候选缺价排除 · '+o.exclusions.length+' 个合约日'),
            opTable('日期 合约 到期日 原因',o.exclusions.map(x=>[x.day,x.code,x.expiry,x.reason]))),
          o.rejected && h('p',null,'排除统计 · '+JSON.stringify(o.rejected)),
          optionResults(o,view,choice,setChoice),
          h('details',null,h('summary',null,'来源、日期与完整报告'),h('pre',null,data.report))))
    }
    function BasketPanel({ leg, blocked, problem }) {
      const [form, setForm] = useState({ rows: [], rate:'7', mode:'current', issuer:'', group:'', objective:'base' })
      const [last, setLast] = useState(null)
      const [error, setError] = useState('')
      const [pending, setPending] = useState(false)
      const request = useRef(null)
      useEffect(() => () => { request.current?.abort(); request.current = null }, [])
      const { rows, mode } = form
      const active = leg && rows.find(row => row.leg.data.code === leg.data.code)
      const update = change => {
        request.current?.abort(); request.current = null
        setError(''); setPending(false); setForm({ ...form, ...change })
      }
      const modify = (i, change) => update({ rows:rows.map((row, j) => i === j ? { ...row, ...change } : row) })
      const add = () => {
        if (active) modify(rows.indexOf(active), {leg})
        else update({rows: [...rows, {leg, group:leg.data.exposure, unit:'shares', amount:'', target:''}]})
      }
      const numeric = (value, title) => {
        if (String(value).trim() === '' || !Number.isFinite(Number(value))) throw Error('请填写' + title)
        return Number(value)
      }
      const calculate = async () => {
        const controller = new AbortController()
        request.current?.abort(); request.current = controller
        setPending(true); setError('')
        try {
          const data = {action:'portfolio', hurdle:numeric(form.rate, '折现率') / 100,
            positions:rows.map(r => ({leg:r.leg, group:r.group, [r.unit]:numeric(r.amount, r.leg.data.code + ' 数量或市值'),
              ...(mode === 'manual' ? {target:numeric(r.target, '目标权重')/100} : {})}))}
          if (mode === 'optimize') {
            data.optimize = form.objective
            data.limits = Object.fromEntries(['issuer','group'].filter(k => form[k] !== '')
              .map(k => [k, numeric(form[k], '上限')/100]))
          }
          const response = await fetch('/xborder/recalculate', {method:'POST', credentials:'same-origin',
            headers:{'content-type':'application/json','x-xborder-client':'web'},
            cache:'no-store', signal:controller.signal, body:JSON.stringify(data)})
          const body = await response.json()
          if (!response.ok || !body.ok || !body.portfolio) throw Error(body.message || '组合计算失败')
          if (request.current === controller) setLast({form, data, result:body.portfolio, report:body.report})
        } catch (e) {
          if (request.current === controller) setError(e.message)
        } finally {
          if (request.current === controller) { request.current = null; setPending(false) }
        }
      }
      const save = (content, format) => {
        const url = URL.createObjectURL(new Blob([content], {type:'text/plain;charset=utf-8'}))
        const a = document.createElement('a')
        a.href = url; a.download = 'xborder-portfolio.' + format; a.click(); URL.revokeObjectURL(url)
      }
      const load = async e => {
        const file = e.target.files?.[0]; e.target.value = ''
        if (!file) return
        try {
          const data = JSON.parse(await file.text())
          if (data.action !== 'portfolio' || !data.positions?.length) throw Error('请选择组合 JSON')
          const asPct = value => Number((100 * value).toPrecision(15))
          const restored = data.positions.map(p => {
            if (!p.leg?.data?.code || (p.amount == null) === (p.shares == null)) throw Error('持仓格式错误')
            return {leg:p.leg, group:p.group ?? p.leg.data.exposure, unit:p.amount == null ? 'shares' : 'amount',
              amount:p.amount ?? p.shares, target:p.target == null ? '' : asPct(p.target)}
          })
          const limit = k => data.limits?.[k] == null ? '' : asPct(data.limits[k])
          update({rows:restored,rate:asPct(data.hurdle),issuer:limit('issuer'),group:limit('group'),
            mode:data.optimize ? 'optimize' : restored.some(r => r.target !== '') ? 'manual' : 'current',
            objective:data.optimize || 'base'})
        } catch (e) { setError(e.message) }
      }
      const input = (title, value, change, type='number') => h('input', {type, value, 'aria-label':title,
        ...(type === 'number' ? {min:0, step:'any'} : {}), onChange:e=>change(e.target.value)})
      const choose = (title, opt, value, change) => h('select', {'aria-label':title,value,onChange:e=>change(e.target.value)},
        Object.entries(opt).map(([k,v])=>h('option',{key:k,value:k},v)))
      const button = (text, onClick, disabled=false) => h('button',{type:'button',onClick,disabled},text)
      const table = (headers, body) => h('div',{className:'xb-table-wrap'},
        h('table',{className:'xb-table'}, h('thead',null,h('tr',null,...headers.map((v,i)=>h('th',{key:i},v)))),
          h('tbody',null,...body.map((r,i)=>h('tr',{key:i},...r.map((v,j)=>h('td',{key:j},v)))))))
      const money = n => '¥' + n.toLocaleString('zh-CN',{maximumFractionDigits:2})
      const percent = n => (100*n).toFixed(2)+'%'
      const cases = {low:'悲观',base:'基准',high:'乐观'}
      const result = last?.result
      const view = (label, summary) => summary && h('div', {className:'xb-basket-view'},
        h('strong',null,label + ' · 最大发行人 ' + percent(summary.top1)+' · 前五 '+percent(summary.top5)),
        table(['情景','组合现值','相对市值','隐含折现率'],Object.entries(cases).map(([k,name])=>{
          const c = summary.cases[k]
          return [name,money(c.value),percent(c.gap),c.reason || percent(c.implied)]
        })),
        Object.keys(result.current.exposure.group).map(g=>h('div',{key:g,className:'xb-risk'},
          h('span',null,g),h('span',{className:'xb-track'},h('i',{style:{width:percent(summary.exposure.group[g])}})),
          percent(summary.exposure.group[g]))),
        h('small',null,'报价币种 · '+Object.entries(summary.exposure.currency).map(([k,w])=>k+' '+percent(w)).join(' / ')))
      return h('details',{className:'xb-workbench xb-basket'},
        h('summary',null,'组合研究 · '+rows.length+' 只'+(last && last.form !== form ? ' · 尚未计算' : '')),
        h('p',null,'逐只研究后加入组合。调权只比较已投入的资金，退出页面前可导出 JSON。'),
        h('div',{className:'xb-toolbar'},
          button(leg ? (active ? '更新 ' : '加入 ')+leg.data.name : '加入当前标的',add,blocked || !leg),
          h('label',null,'导入组合 ',h('input',{type:'file',accept:'.json',onChange:load}))),
        !leg && problem && h('p',{className:'xb-warning'},problem),
        active && active.leg.digest !== leg.digest && h('p',null,'已有持仓使用上次加入的假设，点更新可替换。'),
        rows.length>0 && table(['证券 / 报价日','风险组','口径','数量 / 市值',...(mode==='manual'?['目标 %']:[]),''],
          rows.map((r,i)=>{
            const d=r.leg.data
            return [d.name+' '+d.code+' · '+d.date,input(d.code+' 风险组',r.group,group=>modify(i,{group}),'text'),
              choose(d.code+' 口径',{shares:'股数',amount:'市值 ¥'},r.unit,unit=>modify(i,{unit,amount:''})),
              input(d.code+' 数量',r.amount,amount=>modify(i,{amount})),
              ...(mode==='manual'?[input(d.code+' 目标',r.target,target=>modify(i,{target}))]:[]),
              button('移除',()=>update({rows:rows.filter((_,j)=>i!==j)}))]
          })),
        rows.length>0 && h('div',{className:'xb-toolbar'},
          h('label',null,'折现率 % ',input('组合折现率',form.rate,rate=>update({rate}))),
          choose('比较方式',{current:'当前持仓',manual:'手动调权',optimize:'约束优化'},mode,m=>update({mode:m})),
          mode==='optimize' && h('label',null,'最大化现值 ',choose('目标情景',cases,form.objective,objective=>update({objective}))),
          mode==='optimize' && h('label',null,'单发行人上限 % ',input('发行人上限',form.issuer,issuer=>update({issuer}))),
          mode==='optimize' && h('label',null,'单组上限 % ',input('风险组上限',form.group,group=>update({group}))),
          button(pending?'计算中…':'计算组合',calculate,pending)),
        error && h('p',{role:'alert',className:'xb-warning'},error),
        last && h('section',null,
          last.form !== form && h('p',{className:'xb-warning'},'尚未计算，下方结果和导出对应上次成功的配置。'),
          h('div',{className:'xb-toolbar'},h('strong',null,'已投入 '+money(result.budget)+' · '+percent(result.hurdle)+' 折现'),
            button('导出组合 JSON',()=>save(JSON.stringify(last.data),'json')),
            button('导出组合报告',()=>save(last.report,'md'))),
          h('p',null,result.policy),
          h('div',{className:'xb-basket-grid'},view('当前',result.current),view('调权后',result.proposed)),
          h('details',null,h('summary',null,'按发行人合并查看 A/H 暴露'),
            table(['发行人','上市证券','当前','调权后'],Object.entries(result.current.exposure.issuer).map(([key,w])=>{
              const stocks = result.positions.filter(p=>p.issuer===key)
              return [stocks[0].name,stocks.map(s=>s.code).join(' / '),percent(w),
                result.proposed ? percent(result.proposed.exposure.issuer[key]) : '—']
            }))),
          result.proposed && h('p',null,'单边换手 '+percent(result.turnover)),
          table(['证券','市值','当前权重','目标权重','市值变化','风险组','估值依据'],result.positions.map(p=>[
            p.code,money(p.amount),percent(p.weight),p.target==null?'—':percent(p.target),
            p.delta==null?'—':money(p.delta),p.group,h('details',null,
              h('summary',null,(p.profile==='statement'?'财务代理':p.model_label||p.profile)+' · '+p.basis),
              p.date+' '+p.currency+' '+p.quote+' × '+p.fx,
              p.notes.map((note,i)=>h('p',{key:i},note)))]))))
    }
    function Page(props) {
      const [options,setOptions]=useState(false)
      const { locale } = props || {}
      const language = activeLanguage(locale)
      useEffect(() => {
        if (!window.addEventListener) return
        let opened = []
        const expand = () => {
          opened = [...document.querySelectorAll('.xb-print-area .xb-research-details:not([open]), .xb-print-area .xb-report:not([open]), .xb-print-area .xb-caveats details:not([open])')]
          opened.forEach(detail => { detail.open = true })
        }
        const restore = () => { opened.forEach(detail => { detail.open = false }); opened = [] }
        window.addEventListener('beforeprint', expand)
        window.addEventListener('afterprint', restore)
        return () => { window.removeEventListener('beforeprint', expand); window.removeEventListener('afterprint', restore) }
      }, [])
      const [symbol, setSymbol] = useState('601088')
      const [status, setStatus] = useState('idle')
      const [result, setResult] = useState(null)
      const t = useI18n(locale, result?.summary?.hurdles)
      const [error, setError] = useState(null)
      const [errorDetail, setErrorDetail] = useState(null)
      const [scenario, setScenario] = useState('base')
      const [showAllScenarios, setShowAllScenarios] = useState(true)
      const [showForecast, setShowForecast] = useState(true)
      const [peerMarket, setPeerMarket] = useState('ALL')
      const [cached, setCached] = useState([])
      const [experimentDirty, setExperimentDirty] = useState(false)
      const [researchEpoch, setResearchEpoch] = useState(0)
      const aliveRef = useRef(true)
      const requestRef = useRef(null)

      useEffect(() => {
        aliveRef.current = true
        return () => {
          aliveRef.current = false
          requestRef.current?.abort?.()
        }
      }, [])

      const loadCached = useCallback(async () => {
        try {
          const response = await fetch(CACHED_PATH, {
            method: 'GET',
            cache: 'no-store',
            credentials: 'same-origin',
            headers: { 'x-xborder-client': 'web' },
          })
          const body = await response.json().catch(() => null)
          if (aliveRef.current && response.ok && body?.ok) {
            setCached(Array.isArray(body.entries) ? body.entries.slice(0, 8) : [])
          }
        } catch {
          /* cached list is optional */
        }
      }, [])

      useEffect(() => {
        void loadCached()
      }, [loadCached])

      const run = useCallback(
        async (nextSymbol, refresh = false) => {
          const value = String(nextSymbol ?? symbol).trim()
          if (!value || status === 'running') return
          requestRef.current?.abort?.()
          const controller = new AbortController()
          requestRef.current = controller
          setSymbol(value)
          setResearchEpoch(old => old + 1)
          setStatus('running')
          setResult(null)
          setError(null)
          setErrorDetail(null)
          try {
            const response = await fetch(RESEARCH_PATH, {
              method: 'POST',
              headers: {
                'content-type': 'application/json',
                'x-xborder-client': 'web',
              },
              body: JSON.stringify({ symbol: value, refresh }),
              signal: controller.signal,
              cache: 'no-store',
              credentials: 'same-origin',
            })
            const body = await response.json().catch(() => null)
            if (!aliveRef.current || requestRef.current !== controller) return
            if (!response.ok || !body?.ok) {
              if (body?.code === 'ah_quote_unavailable') {
                const failed = new Set([value, body.target?.company, body.caveats?.[0]?.original_input])
                setCached(old => old.filter(item => !failed.has(item.symbol)))
              }
              const failure = new Error(
                body?.message || body?.error || `HTTP ${response.status}`,
              )
              failure.detail = body?.detail || null
              throw failure
            }
            setExperimentDirty(false)
            setResult(body)
            setStatus('done')
            void loadCached()
          } catch (caught) {
            if (!aliveRef.current || requestRef.current !== controller || caught?.name === 'AbortError') return
            setResult(null)
            setError(String(caught?.message || caught))
            setErrorDetail(caught?.detail || null)
            setStatus('error')
          }
        },
        [status, symbol, loadCached],
      )

      const downloadReport = () => {
        if (!result.report) return
        const stamp = (result.generatedAt || new Date().toISOString()).slice(0, 10)
        const blob = new Blob([result.report], { type: 'text/markdown;charset=utf-8' })
        const url = URL.createObjectURL(blob)
        const anchor = document.createElement('a')
        anchor.href = url
        anchor.download = `${result.summary?.symbol || 'xborder'}-${stamp}.md`
        anchor.click()
        URL.revokeObjectURL(url)
      }
      const summary = result?.summary
      const ttmSource = summary?.ttmProvenance
      const hasTtmText = value => typeof value === 'string' && Boolean(value.trim())
      const hasTtmSource = ttmSource && ['periodEnd', 'noticeDate', 'updateDate', 'basis', 'components', 'pointInTimeWarning']
        .some(key => hasTtmText(ttmSource[key]))
      const busy = status === 'running'
      const financial = summary?.sector === 'financial'
      const valuationUnavailable =
        Boolean(summary) &&
        (summary.valuationBasis === 'unavailable' || summary.buyPrice == null)
      const implied = summary?.implied || {}
      const impliedText = summary?.terminalMode === 'finite_explicit_zero'
        ? t('finiteBasis')
        : financial
        ? `${t('impliedRoe')}: ${implied.roe == null ? t('impliedNone') : pct(implied.roe)} · ${t('impliedExit')}: ${implied.exitMultiple == null ? t('impliedNone') : multiple(implied.exitMultiple)}`
        : `${t('impliedGrowth')}: ${implied.growth == null ? t('impliedNone') : pct(implied.growth)} · ${t('impliedExit')}: ${implied.exitMultiple == null ? t('impliedNone') : multiple(implied.exitMultiple)}`

      return h(
        'div',
        { className: 'xb-page' },
        h('style', null, CSS),
        h(
          'div',
          { className: 'xb-inner' },
          h('nav',{className:'xb-market xb-workbench','aria-label':language==='zh'?'研究类型':'Research'},
            (language==='zh'?['股票研究','期权研究']:['Stocks','Options']).map((label,i)=>
              h('button',{type:'button',key:i,'aria-pressed':options===!!i,onClick:()=>setOptions(!!i)},label))),
          h('div',{hidden:!options},h(OptionsPanel,{initialView:'protect'})),
          h('div',{hidden:options,className:'xb-stock-area'},
          h(
            'header',
            { className: 'xb-header' },
            h(
              'div',
              null,
              h('h1', { className: 'xb-title' }, t('title')),
              h('p', { className: 'xb-sub' }, t('subtitle')),
            ),
            h(
              'div',
              { className: 'xb-header-meta' },
              summary?.asOf
                ? h('span', null, t('asOf', { date: summary.asOf }))
                : h('span', { className: 'xb-muted' }, t('currency', { currency: 'CNY / HKD / USD / SGD / JPY' })),
            ),
          ),
          h(
            'form',
            {
              className: 'xb-form',
              onSubmit: (event) => {
                event.preventDefault()
                run(symbol)
              },
            },
            h(
              'label',
              { className: 'xb-field' },
              h('span', { className: 'xb-field-label' }, t('inputLabel')),
              h('input', {
                className: 'xb-input',
                value: symbol,
                onChange: (event) => setSymbol(event.target.value),
                placeholder: t('placeholder'),
                autoComplete: 'off',
                spellCheck: false,
                disabled: busy,
                'aria-label': t('inputLabel'),
              }),
            ),
            h(
              'button',
              { type: 'submit', className: 'xb-run', disabled: busy || !symbol.trim() },
              busy ? t('running') : t('run'),
            ),
            h(
              'button',
              {
                type: 'button',
                className: 'xb-chip',
                disabled: busy || !symbol.trim(),
                title: t('refresh'),
                onClick: () => run(symbol, true),
              },
              t('refresh'),
            ),
          ),
          h(
            'div',
            { className: 'xb-examples' },
            h('span', { className: 'xb-examples-label' }, t('examples')),
            EXAMPLES.map((example) =>
              h(
                'button',
                {
                  key: example.symbol,
                  type: 'button',
                  className: 'xb-chip',
                  onClick: () => run(example.symbol),
                  disabled: busy,
                },
                `${example.symbol} ${language === 'zh' ? example.zh : example.en}`,
              ),
            ),
          ),
          h(
            'div',
            { className: 'xb-examples xb-cached' },
            h('span', { className: 'xb-examples-label' }, t('cachedTitle')),
            cached.length
              ? cached.map((entry) => {
                  const age = Number(entry.ageSeconds)
                  const ageText = Number.isFinite(age)
                    ? age < 3600
                      ? t('cachedAge', { n: Math.max(1, Math.round(age / 60)) })
                      : t('cachedHours', { n: Math.round(age / 3600) })
                    : ''
                  return h(
                    'button',
                    {
                      key: entry.symbol,
                      type: 'button',
                      className: `xb-chip xb-cached-chip${entry.valid ? '' : ' xb-cached-expired'}`,
                      onClick: () => run(entry.symbol),
                      disabled: busy,
                      title: `${entry.name || entry.symbol} · ${
                        entry.valid ? t('cachedValid') : t('cachedStale')
                      }${ageText ? ` · ${ageText}` : ''}`,
                    },
                    `${entry.symbol} ${entry.name || ''}`,
                  )
                })
              : h('span', { className: 'xb-cached-empty' }, t('cachedEmpty')),
          ),
          busy
            ? h(
                'div',
                { className: 'xb-loading' },
                h('span', { className: 'xb-dot' }),
                h('span', null, t('running')),
              )
            : null,
          status === 'error'
            ? h(
                'div',
                { className: 'xb-error' },
                h('strong', null, t('failed')),
                h('span', null, error || '—'),
                errorDetail
                  ? h('code', { className: 'xb-error-detail' }, errorDetail)
                  : null,
                h(
                  'button',
                  { type: 'button', className: 'xb-chip', onClick: () => run(symbol) },
                  t('retry'),
                ),
                h(
                  'button',
                  {
                    type: 'button',
                    className: 'xb-chip',
                    onClick: () => window.location.reload(),
                  },
                  t('reload'),
                ),
              )
            : null,
          h(BasketPanel,{key:'basket',leg:result?.position, blocked:busy || experimentDirty,
            problem:summary && !busy ? result?.positionReason || '仅支持可用的股票三情景现金流。参考值、基金净值和缺资料标的不能加入。' : null}),
          !summary && status !== 'running' && status !== 'error'
            ? h(
                'div',
                { className: 'xb-empty' },
                h('div', { className: 'xb-empty-icon' }, h(NavIcon, { size: 30 })),
                h('strong', null, t('empty')),
                h('span', null, t('emptyHint')),
              )
            : null,
          summary && !summary.rangeOnly && !summary.fundThresholds ? h(Coverage, { summary, t }) : null,
          summary?.rangeOnly || summary?.fundThresholds
            ? h(RangePanel, { summary, result, t, language, onDownload: downloadReport })
            : summary?.instrumentType === 'reit'
            ? h(ReitPanel, { key: researchEpoch, summary, result, t, onResult: setResult })
            : summary?.driverModel?.profile === 'tech_cycle' && summary.driverModel.status === 'growth_unmodelled'
            ? h(GrowthUnmodelledPanel, { summary, result })
            : summary?.driverModel?.profile === 'tech_cycle'
            ? h(TechPanel, { summary, result, t, language })
            : summary
            ? h(
                'div',
                { className: 'xb-result xb-print-area' },
                h(CaveatBanner, { caveats: summary.caveats }),
                h(
                  'div',
                  { className: 'xb-company' },
                  h(
                    'div',
                    null,
                    h('h2', { className: 'xb-company-name' }, summary.name || summary.symbol || '—'),
                    h(
                      'p',
                      { className: 'xb-company-meta' },
                      result.workbench?.index_start ? summary.symbol + ' · 人民币 / 份' : `${summary.symbol || ''} · ${t('currency', { currency: summary.currency || '—' })}`,
                    ),
                  ),
                  h(
                    'div',
                    { className: 'xb-company-actions' },
                    !result.workbench?.index_start && h(
                      'div',
                      { className: 'xb-peer-count' },
                      h('strong', null, String(summary.peers?.length || 0)),
                      h('span', null, t('peers')),
                    ),
                    h(
                      'button',
                      {
                        type: 'button',
                        className: 'xb-print-button xb-no-print',
                        onClick: () => window.print(),
                      },
                      t('exportPdf'),
                    ),
                  ),
                ),
                result.workbench?.recipe ? h(ValuationWorkbench, {
                  key: `${result.workbench.recipe.snapshot.id}:${researchEpoch}`, workspace: result.workbench, summary, disabled: busy, dirty: experimentDirty,
                  onResult: setResult, onDirty: setExperimentDirty,
                }) : null,
                experimentDirty && !result.workbench?.business && !result.workbench?.index_start ? h('p', { role: 'status', className: 'xb-warning' }, '尚未计算：下方价格、图表、PDF仍对应上次成功计算的假设。') : null,
                !result.workbench?.index_start && h(result.workbench?.business ? 'details' : 'div', {
                  className: result.workbench?.business ? 'xb-research-details xb-charts-details' : 'xb-analysis' },
                result.workbench?.business ? h('summary', null, '历史、同行与估值图表') : null,
                h(Verdict, { summary, t, language }),
                hasTtmSource
                  ? h('section', { className: 'xb-growth-warning', role: 'note' },
                      h('strong', null, 'TTM 时点提示'),
                      hasTtmText(ttmSource.pointInTimeWarning) ? h('p', null, ttmSource.pointInTimeWarning) : null,
                      ...[['报告期截止日', ttmSource.periodEnd], ['披露日期', ttmSource.noticeDate], ['更新日期', ttmSource.updateDate]]
                        .filter(([, value]) => hasTtmText(value))
                        .map(([label, value]) => h('p', { key: label }, `${label}：${value}`)),
                      hasTtmText(ttmSource.basis) || hasTtmText(ttmSource.components)
                        ? h('details', null, h('summary', null, 'TTM 计算方法与来源成分'),
                            hasTtmText(ttmSource.basis) ? h('p', null, `计算方法：${ttmSource.basis}`) : null,
                            hasTtmText(ttmSource.components) ? h('p', null, `来源成分：${ttmSource.components}`) : null)
                        : null)
                  : null,
                valuationUnavailable
                  ? h(
                      'section',
                      { className: 'xb-growth-warning' },
                      h('strong', null, t('valuationUnavailable')),
                    )
                  : null,
                h(GrowthWarning, { summary, t }),
                h(ShareBridgeNote, { caveats: summary.caveats }),
                summary.cache?.stale || summary.cache?.refreshFailed
                  ? h(
                      'div',
                      { className: 'xb-growth-warning' },
                      h('strong', null, t('cacheStale')),
                      summary.cache.refreshFailed
                        ? h('p', null, t('cacheRefreshFailed'))
                        : null,
                    )
                  : null,
                h(
                  'div',
                  { className: 'xb-metrics' },
                  h(Metric, {
                    label: t('current'),
                    value: price(summary.currentPrice, summary.priceCurrency),
                    hint: summary.priceCurrency !== 'CNY' && summary.currentPriceCny != null
                      ? price(summary.currentPriceCny, 'CNY')
                      : undefined,
                  }),
                  summary.driverModel?.profile === 'tech_cycle' ? h(TechMetrics, { summary }) : h(Metric, {
                    label: summary.referenceOnly ? hurdlePercent(summary.hurdles.buy) + ' 参考现值' : dividendLabel(summary) ? t('buyDps') : t('buyPriceLabel'),
                    value: price(summary.buyPrice, summary.priceCurrency),
                    hint: summary.priceCurrency !== 'CNY' && summary.buyPriceCny != null ? price(summary.buyPriceCny, 'CNY') : undefined,
                    tone: valuationUnavailable || summary.referenceOnly || dividendLabel(summary) ? undefined : 'buy',
                  }),
                  h(Metric, {
                    label: summary.referenceOnly ? hurdlePercent(summary.hurdles.sell) + ' 参考现值' : dividendLabel(summary) ? t('sellDps') : t('sellPriceLabel'),
                    value: price(summary.sellPrice, summary.priceCurrency),
                    hint: summary.priceCurrency !== 'CNY' && summary.sellPriceCny != null ? price(summary.sellPriceCny, 'CNY') : undefined,
                    tone: valuationUnavailable || summary.referenceOnly || dividendLabel(summary) ? undefined : 'sell',
                  }),
                  h(Metric, {
                    label: dividendLabel(summary) ? '仅按计划股息反解的折现率' : t('irr'),
                    value: pct(summary.impliedDiscountRate),
                    hint: summary.cashFlowBasis === 'fcff' ? t('proxyRate') : undefined,
                    tone:
                      summary.referenceOnly || summary.impliedDiscountRate == null || dividendLabel(summary) ||
                      !Number.isFinite(summary.hurdles?.buy) || !Number.isFinite(summary.hurdles?.sell)
                        ? undefined
                        : Number(summary.impliedDiscountRate) >= summary.hurdles.buy
                          ? 'buy'
                          : Number(summary.impliedDiscountRate) >= summary.hurdles.sell
                            ? 'hold'
                            : 'sell',
                  }),
                ),
                valuationUnavailable || summary.referenceOnly || summary.driverModel?.profile === 'tech_cycle' || summary.fixedDividends || summary.driverModel?.profile === 'holding' || ['coal_finite','exhaustible'].includes(summary.terminalMode)
                  ? null
                  : h('p', { className: 'xb-implied' }, impliedText),
                h(
                  'section',
                  { className: 'xb-chart-section' },
                  h(
                    'div',
                    { className: 'xb-section-head' },
                    h('h2', { className: 'xb-section-title' }, t('chartSection')),
                    h('p', { className: 'xb-section-hint' }, t('chartSectionHint')),
                  ),
                  h(
                    'div',
                    { className: 'xb-controls' },
                    h(
                      'div',
                      { className: 'xb-control-group' },
                      h('span', { className: 'xb-control-label' }, t('controlScenario')),
                      ['low', 'base', 'high'].map((key) =>
                        h(
                          'button',
                          {
                            key,
                            type: 'button',
                            className: 'xb-control',
                            'aria-pressed': scenario === key,
                            disabled: !showForecast,
                            onClick: () => setScenario(key),
                          },
                          scenarioLabel({ key }, language),
                        ),
                      ),
                    ),
                    h(
                      'div',
                      { className: 'xb-control-group' },
                      h('span', { className: 'xb-control-label' }, t('controlLines')),
                      h(
                        'button',
                        {
                          type: 'button',
                          className: 'xb-control',
                          'aria-pressed': showAllScenarios,
                          disabled: !showForecast,
                          onClick: () => setShowAllScenarios(true),
                        },
                        t('allScenarios'),
                      ),
                      h(
                        'button',
                        {
                          type: 'button',
                          className: 'xb-control',
                          'aria-pressed': !showAllScenarios,
                          disabled: !showForecast,
                          onClick: () => setShowAllScenarios(false),
                        },
                        t('selectedScenario'),
                      ),
                    ),
                    h(
                      'div',
                      { className: 'xb-control-group' },
                      h('span', { className: 'xb-control-label' }, t('controlTime')),
                      h(
                        'button',
                        {
                          type: 'button',
                          className: 'xb-control',
                          'aria-pressed': showForecast,
                          onClick: () => setShowForecast(true),
                        },
                        t('withForecast'),
                      ),
                      h(
                        'button',
                        {
                          type: 'button',
                          className: 'xb-control',
                          'aria-pressed': !showForecast,
                          onClick: () => setShowForecast(false),
                        },
                        t('historyOnly'),
                      ),
                    ),
                    h(
                      'div',
                      { className: 'xb-control-group' },
                      h('span', { className: 'xb-control-label' }, t('controlMarket')),
                      ['ALL', 'A', 'HK', 'US', 'SG', 'JP'].map((market) =>
                        h(
                          'button',
                          {
                            key: market,
                            type: 'button',
                            className: 'xb-control',
                            'aria-pressed': peerMarket === market,
                            onClick: () => setPeerMarket(market),
                          },
                          market === 'ALL' ? t('all') : market,
                        ),
                      ),
                    ),
                  ),
                  h('p', { className: 'xb-control-hint' }, t('peerScopeHint')),
                  h(ChartSection, {
                    summary,
                    t,
                    scenario,
                    showAllScenarios,
                    showForecast,
                    marketFilter: peerMarket,
                  }),
                ),
                h(PeerComparison, { summary, t, marketFilter: peerMarket }),
                h(EtfPanel, { summary }),
                summary.valuationBasis === 'etf_index'
                  ? null
                  : h(IndustryPanel, { summary, t }),
                summary.valuationBasis === 'etf_index'
                  ? null
                  : h(DriverPanel, { summary, t }),
                summary.driverModel?.status === 'ok' ||
                valuationUnavailable ||
                summary.valuationBasis === 'etf_index'
                  ? null
                  : h(ScenarioTable, { summary, t, language }),
                summary.driverModel?.status === 'ok' ||
                valuationUnavailable ||
                summary.valuationBasis === 'etf_index'
                  ? null
                  : h(ParamsPanel, { summary, t }),
                summary.peers?.length
                  ? h(
                      'section',
                      { className: 'xb-section' },
                      h('h2', { className: 'xb-section-title' }, t('peers')),
                      h(
                        'div',
                        { className: 'xb-peer-list' },
                        summary.peers.map((peer) => h('span', { key: peer, className: 'xb-peer' }, peer)),
                      ),
                    )
                  : null,
                ),
                h(
                  'details',
                  { className: 'xb-report' },
                  h('summary', null, t('report')),
                  h('p', { className: 'xb-report-hint' }, t('reportHint')),
                  h(MarkdownReport, {
                    caveats: summary.caveats,
                    markdown: result.report,
                    t,
                    onDownload: downloadReport,
                  }),
                ),
                h('p', { className: 'xb-disclaimer' }, t('disclaimer')),
              )
            : null),
        ),
      )
    }

    const CSS = `
.xb-coverage { border: 1px solid var(--dsw-alias-border-l1, #c9d5dd); border-inline-start: 4px solid #428688; border-radius: 12px; margin: 14px 0; padding: 14px 18px; line-height: 1.65; font-size: 13px; overflow-wrap: anywhere; }
.xb-coverage[data-reference=true], .xb-coverage[data-grade=C] { border-inline-start-color: #ca8925; background: rgba(220,157,42,.07); }
.xb-coverage-title { display: flex; gap: 4px 18px; flex-wrap: wrap; align-items: baseline; }
.xb-coverage-title strong { font-size: 16px; }
.xb-coverage > span, .xb-coverage > b { margin-inline-end: 14px; }
.xb-coverage ul { padding-inline-start: 1.4em; margin: 2px 0 6px; }
.xb-coverage summary { cursor: pointer; }
.xb-range-values { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); gap: 10px; }
.xb-range-values div { border-radius: 10px; padding: 12px 16px; background: rgba(121,134,151,.09); }
.xb-range-values dd { margin: 4px 0 0; font-size: 21px; font-weight: 650; font-variant-numeric: tabular-nums; }
.xb-workbench { color: inherit; }
.xb-business { padding: clamp(14px, 3vw, 26px); border: 1px solid var(--dsw-alias-border-l1, #d5dbe1); border-radius: 15px; }
.xb-business-heading, .xb-business-action { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.xb-business-heading { justify-content: space-between; }
.xb-business h2, .xb-index-sum { font-weight:600; font-variant-numeric:tabular-nums; }
.xb-index-plots { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr)); gap:16px; }
.xb-index-details h3 { margin:20px 0 8px; }
.xb-index-details td { font-variant-numeric:tabular-nums; }
.xb-index small { color:var(--dsw-alias-text-secondary,#62718c); }
.xb-business h3 { margin: 0; }
.xb-business h2 { font-size: 18px; }
.xb-business h3 { font-size: 13px; }
.xb-business h3.xb-business-rate { margin-bottom: 6px; font-size: 12px; }
.xb-business-heading span, .xb-source, .xb-assumption-name small { font-size: 11px; color: var(--dsw-alias-label-secondary, #647184); }
.xb-business-lead, .xb-business-sentence { font-size: 14px; line-height: 1.65; }
.xb-business-values { display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: 6px; }
.xb-business-values button { min-width: 0; display: grid; justify-items: start; gap: 4px; padding: 10px; font-variant-numeric: tabular-nums; }
.xb-business-values button[aria-pressed="true"] { border-color: var(--dsw-alias-brand-primary, #435caa); background: var(--dsw-alias-brand-primary-soft, rgba(67,92,170,.1)); }
.xb-business-values button strong { font-size: clamp(15px, 2vw, 21px); }
.xb-business-values button span { font-size: 11px; }
.xb-assumptions { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(165px, 100%), 1fr)); gap: 12px; }
.xb-reit-section { padding: 24px 0; border-bottom: 1px solid var(--dsw-alias-border-l1, #dce1e8); min-width: 0; }
.xb-reit-section h3 { margin: 0 0 12px; font-size: 16px; }
.xb-reit-section h4 { margin: 20px 0 12px; font-size: 14px; }
.xb-reit .xb-metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.xb-reit .xb-metric { padding: 16px; min-width: 0; gap: 8px; }
.xb-reit .xb-metric-label { font-size: 13px; line-height: 1.5; }
.xb-reit .xb-metric-hint { font-size: 12px; line-height: 1.6; }
.xb-reit .xb-table th, .xb-reit .xb-table td { font-size: 13px; line-height: 1.65; padding: 10px 12px; white-space: normal; }
.xb-reit .xb-table th { font-weight: 650; }
.xb-reit .xb-research-details > summary { font-size: 14px; padding: 12px 0; }
.xb-reit-secondary { font-size: 12px; color: var(--dsw-alias-label-secondary, #647184); padding: 16px 0; }
.xb-reit-secondary h3, .xb-reit-secondary .xb-research-details > summary { font-size: 14px; }
.xb-reit-facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr)); gap: 12px; }
.xb-reit-facts dt { font-size: 12px; color: var(--dsw-alias-label-secondary, #647184); }
.xb-reit-facts dd { margin: 4px 0 0; overflow-wrap: anywhere; }
.xb-reit td { max-width: 360px; white-space: normal; overflow-wrap: anywhere; }
.xb-reit p, .xb-reit li { overflow-wrap: anywhere; line-height: 1.6; }
.xb-reit-conclusion { margin: 0; padding: 14px 16px; border-left: 4px solid var(--dsw-alias-brand-primary, #4d6bfe); background: var(--dsw-alias-brand-primary-soft, rgba(77,107,254,.08)); font-size: 16px; font-weight: 600; }
.xb-reit-obtained { padding: 12px 16px; line-height: 1.7; }
.xb-reit-growth-line { display: block; margin-top: 8px; font-size: 14px; font-weight: 500; }
.xb-reit-table-scroll, .xb-reit-chart-scroll { max-width: 100%; overflow-x: auto; }
.xb-reit-table-scroll:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary, #4d6bfe); }
.xb-reit-table-scroll th:first-child { white-space: nowrap; }
.xb-reit .xb-table .xb-reit-date { white-space: nowrap; overflow-wrap: normal; word-break: normal; }
.xb-reit .xb-table th { word-break: normal; overflow-wrap: normal; }
.xb-reit .xb-reit-with-basis { table-layout: fixed; min-width: 1100px; }
.xb-reit-basis-text { display: block; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.xb-reit .xb-reit-row-note { display: none; }
.xb-reit .xb-reit-row-note p { white-space: normal; overflow-wrap: break-word; word-break: normal; margin: 12px 0; }
.xb-reit-row-note summary { cursor: pointer; font-weight: 600; }
.xb-reit td.xb-reit-number { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.xb-reit-plot { margin: 16px 0; min-width: 0; break-inside: avoid; }
.xb-reit-plot .xb-chart-head { padding: 12px 14px 0; }
.xb-reit-plot h4 { margin: 0; }
.xb-reit-chart-scroll { padding: 6px 8px; }
@media (min-width: 901px) and (max-width: 1199px) {
  .xb-reit .xb-metrics { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  .xb-reit .xb-metrics > .xb-metric { grid-column: span 2; }
  .xb-reit .xb-metrics[data-count="7"] > .xb-metric:nth-child(n+4) { grid-column: span 3; }
  .xb-reit .xb-metrics[data-count="8"] > .xb-metric:nth-child(n+7) { grid-column: span 3; }
}
@media (max-width: 900px) {
  .xb-reit .xb-reit-table-scroll table { min-width: 900px; }
  .xb-reit .xb-reit-basis-col { display: none; }
  .xb-reit .xb-reit-row-note { display: table-row; }
  .xb-reit .xb-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .xb-reit .xb-metrics[data-count="7"] > .xb-metric:last-child { grid-column: 1 / -1; }
}
.xb-reit .xb-metrics[data-count="1"] > .xb-metric { grid-column: 1 / -1; }
@media print {
  .xb-reit-fill { fill: var(--reit-print-fill); fill-opacity: 1; }
  .xb-reit-chart-scroll, .xb-reit-table-scroll { overflow: visible; }
  .xb-reit-chart-scroll .xb-svg { min-width: 0 !important; width: 100%; color: #111; }
  .xb-reit-plot { border: 1px solid #777; background: white; color: #111; }
  .xb-reit-plot svg line, .xb-reit-plot svg path { stroke: #222; }
  .xb-reit-table-scroll table { min-width: 0; }
}
.xb-business-field { display: grid; min-width: 0; align-content: start; gap: 5px; }
.xb-assumption-name { display: flex; gap: 5px; align-items: baseline; font-weight: 600; font-size: 12px; }
.xb-business-field input, .xb-business-field select { box-sizing: border-box; width: 100%; color: inherit; }
.xb-business-field .xb-source, .xb-business-field .xb-business-path, .xb-business-parts td details { margin: 0; }
.xb-source p, .xb-business-parts td p { overflow-wrap: anywhere; line-height: 1.5; }
.xb-business-path label { display: block; margin-top: 4px; }
.xb-business-action, .xb-business-parts { margin-top: 16px; }
.xb-business-action span { font-size: 12px; }
.xb-other-assumptions { margin-top: 12px; }
.xb-assumption-pending { color: var(--dsw-alias-label-secondary, #745716); font-size: 12px; }
.xb-workbench .xb-run { background: var(--dsw-alias-brand-primary, #435caa); color: white; padding: 6px 12px; }
.xb-research-details > summary { cursor: pointer; padding: 7px 0; font-size: 13px; font-weight: 600; }
.xb-analysis, .xb-charts-details[open] { display: grid; gap: 12px; }
.xb-print-business { display: none; }

.xb-basket { margin:14px 0; border:1px solid var(--border-color,#dce1e8); padding:12px; border-radius:12px; font-size:13px; }
.xb-basket > summary { font-weight:600; cursor:pointer; }
.xb-sp { font-variant-numeric:tabular-nums; line-height:1.55; }
.xb-sp-title { display:flex; flex-wrap:wrap; gap:6px 16px; align-items:center; }
.xb-sp-title strong { font-size:17px; }
.xb-sp-title > :last-child { margin-left:auto; font-size:14px; font-weight:600; }
.xb-sp-pos,.xb-sp-title small { color:var(--xb-teal,#08796e); }
.xb-sp-neg { color:#bf5b27; }
.xb-sp-card { border:1px solid #258d803b; background:#258d8009; border-radius:14px; padding:16px 20px; margin:14px 0; }
.xb-sp-metrics,.xb-sp-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,175px),1fr)); gap:14px; margin:16px 0; }
.xb-sp-metrics b { display:block; font-size:clamp(18px,2vw,25px); letter-spacing:-.5px; }
.xb-sp-active { color:#0b8276; font-weight:700; }
.xb-sp .xb-op-scroll tr:has(.xb-sp-active) { background:#178c8010; }
.xb-sp-form .xb-op-inputs { gap:9px 15px; }
.xb-sp-grid strong { display:block; margin-bottom:5px; }
.xb-sp-eq { border-top:1px solid #258d8038; padding-top:12px; }
.xb-sp-grid { grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr)); gap:16px 32px; padding:0 8px; }
.xb-sp-line { display:flex; justify-content:space-between; gap:12px; border-bottom:1px solid #8992a327; padding:5px 0; }
.xb-sp-note,.xb-sp-metrics small,.xb-sp-title span { opacity:.8; font-size:12px; }
.xb-sp-form .xb-op-inputs { grid-template-columns:repeat(3,minmax(0,1fr)); }
.xb-sp .xb-op-scroll button { padding:4px 9px; }

@media(max-width:620px){.xb-sp-form .xb-op-inputs{grid-template-columns:repeat(2,minmax(0,1fr))}.xb-sp-title > :last-child{margin-left:0}}
.xb-options { min-width:0; overflow-wrap:anywhere; font-size:13px; }
.xb-options .xb-toolbar { flex-wrap:wrap; gap:10px; margin:14px 0; }
.xb-stock-area:not([hidden]) { display:contents; }
.xb-market { display:flex; align-self:flex-start; padding:4px; border-radius:12px; gap:4px; background:var(--background-secondary,#f3f5f8); }
.xb-market button { border:0; background:transparent; padding:7px 20px; font-weight:600; font-size:14px; }
.xb-market button[aria-pressed=true] { background:var(--dsw-alias-label-primary,#21242c); color:var(--dsw-alias-bg-layer-1,#fff); }
.xb-options button[aria-pressed=true] { color:var(--dsw-alias-brand-primary,#435caa); background:var(--dsw-alias-brand-primary-soft,#435caa10); border-color:currentColor; }
.xb-options .xb-op-nav button { border-radius:18px; padding:6px 12px; }
.xb-options .xb-run { color:white; background:var(--dsw-alias-brand-primary,#435caa); }
.xb-options .xb-warning,.xb-options .xb-assumption-pending { color:var(--dsw-alias-state-warn-primary,#a35312); font-weight:600; }
.xb-options>.xb-sp,.xb-options .xb-op-main,.xb-options .xb-assumptions+.xb-sub { margin-top:16px; }
.xb-options .xb-assumptions label { align-content:start; min-width:0; font-weight:600; }
.xb-options .xb-assumptions :is(select,input) { font-weight:400; width:100%; min-width:0; font-size:13px; }
.xb-options input[type=range] { margin:3px 0; accent-color:var(--dsw-alias-brand-primary,#435caa); cursor:pointer; }
.xb-options .xb-op-scroll tr:has(button[aria-pressed=true]) { background:var(--dsw-alias-brand-primary-soft,#435caa09); }
.xb-options .xb-op-scroll :is(td,th):first-child { text-align:left; }
.xb-options .xb-sp-metrics b { font-size:clamp(17px,1.8vw,22px); }
.xb-options .xb-sp .xb-toolbar { margin:4px 0; }
.xb-options .xb-op-quotes>.xb-op-scroll { max-height:none; }
.xb-options .xb-op-main label :is(input,select) { height:35px; }
.xb-options .xb-business-action span { overflow-wrap:anywhere; }
.xb-options label.xb-all-cols { display:none; }
.xb-options .xb-op-main select { padding-inline:6px; }
.xb-options>.xb-sp:not(.xb-business) { margin-top:20px; }
@media(max-width:650px){
 .xb-options .xb-op-main,.xb-options .xb-sp-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .xb-options .xb-op-nav { padding-bottom:2px; }
 .xb-options .xb-op-main select { font-size:12px; }
 .xb-options .xb-op-main:has(select[aria-label='估值策略']) label:has(select:is([aria-label='估值策略'],[aria-label='期权标的'])) { grid-column:1/-1; }
 .xb-options .xb-op-nav button { flex:none; }
 .xb-options .xb-op-scroll :is(td,th):first-child { position:sticky; left:0; background:var(--background-color,Canvas); }
 .xb-options .xb-op-scroll th:first-child { z-index:1; }
 .xb-options .xb-business .xb-op-scroll { margin-inline:-6px; }
 .xb-options .xb-business .xb-op-scroll :is(th,td) { padding:7px 4px; }
 .xb-options .xb-business>.xb-op-scroll button { padding-inline:4px; }
 .xb-options .xb-business>.xb-op-scroll .xb-op-unit { display:none; }
 .xb-options label.xb-all-cols { display:flex; gap:4px; align-items:center; margin-top:10px; }
 .xb-op-history:not(:has(.xb-all-cols :checked))>.xb-op-scroll :is(td,th):is(:nth-child(3),:nth-child(4),:nth-child(6),:nth-child(7)),
 .xb-op-quotes:not(:has(.xb-all-cols :checked))>.xb-op-scroll :is(td,th):not(:is(:first-child,:nth-child(2),:nth-child(9),:last-child)) { display:none; }
 .xb-options .xb-sp figure { overflow:auto; }
 .xb-options .xb-sp figure svg text { font-size:20px; }
}


.xb-op-inputs { display:grid; grid-template-columns:repeat(auto-fit,minmax(155px,1fr)); gap:10px 16px; }
.xb-options label { display:grid; gap:4px; font-size:12px; }
.xb-options .xb-op-inputs input[type=number] { width:100%; min-width:0; box-sizing:border-box; }
.xb-options pre, .xb-op-scroll { max-height:380px; overflow:auto; margin:12px 0; }
.xb-op-scroll table { min-width:100%; font-size:12px; font-variant-numeric:tabular-nums; border-spacing:0; }
.xb-op-scroll th,.xb-op-scroll td { padding:7px 10px; white-space:nowrap; text-align:right; border-bottom:1px solid #8992a333; }
.xb-op-scroll th { position:sticky; top:0; background:var(--background-color,Canvas); }
.xb-basket .xb-table-wrap { overflow:auto; max-height:380px; margin:10px 0; }
.xb-basket input[type=number] { width:100px; }
.xb-basket input[type=text] { width:122px; }
.xb-basket input[type=file] { max-width:100%; }
.xb-basket-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr)); gap:16px; }
.xb-basket-view { min-width:0; }
.xb-risk { display:grid; grid-template-columns:minmax(80px,1fr) 2fr 64px; gap:8px; margin:6px 0; align-items:center; overflow-wrap:anywhere; }
.xb-track { height:7px; background:rgba(120,130,155,.15); border-radius:8px; }
.xb-track i { display:block; height:100%; border-radius:8px; background:var(--dsw-alias-brand-primary,#5063d8); }
.xb-basket-view:nth-child(2) .xb-track i { background:#179885; }
.xb-workbench .xb-toolbar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:16px 0; }
.xb-workbench button, .xb-workbench select, .xb-workbench input:not([type=range]) {
  font:inherit; color:inherit; border:1px solid var(--border-color,#dce1e8); border-radius:8px; padding:8px 10px; background:var(--background-color,#fff); box-sizing:border-box;
}
.xb-workbench button { cursor:pointer; }
.xb-workbench button:disabled { opacity:.5; cursor:wait; }
.xb-workbench button:focus-visible, .xb-workbench input:focus-visible { outline:2px solid #5969e8; outline-offset:2px; }
.xb-scenario-tabs { display:flex; gap:6px; padding:5px; background:var(--background-secondary,#f3f5f8); border-radius:12px; margin-top:18px; }
.xb-scenario-tabs button { flex:1; border:0; }
.xb-scenario-tabs button[aria-selected=true] { background:#21242c; color:#fff; }
.xb-parameter-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr)); gap:12px; }
.xb-parameter { border:1px solid var(--border-color,#e3e7ed); border-radius:12px; padding:14px; min-width:0; }
.xb-param-title { display:flex; flex-wrap:wrap; align-items:baseline; gap:8px; margin-bottom:12px; }
.xb-param-title span, .xb-reference, .xb-param-title small { font-size:12px; color:var(--text-secondary,#667085); }
.xb-param-title small { margin-left:auto; }
.xb-param-control { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
.xb-param-control input[type=range] { flex:1; min-width:90px; accent-color:#5969e8; cursor:pointer; }
.xb-exact-input { width:130px; }
.xb-annual-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(100px,1fr)); gap:8px; margin-top:10px; }
.xb-annual-grid label { font-size:12px; color:#667085; }
.xb-annual-grid input { width:100%; display:block; margin-top:4px; }
.xb-workbench .xb-path-toggle { border:0; background:transparent; color:#5262d4; font-size:12px; padding-left:0; margin-top:8px; }
.xb-workbench details { margin:12px 0; }
.xb-workbench summary { cursor:pointer; }
.xb-workbench pre { max-height:240px; overflow:auto; white-space:pre-wrap; overflow-wrap:anywhere; font-size:12px; }
.xb-project-editor { padding:12px; border:1px solid var(--border-color,#e3e7ed); border-radius:12px; }
.xb-workbench input[type=file] { max-width:220px; font-size:12px; }

.xb-page {
  height: 100%; min-height: 0; overflow: auto; overflow-x: hidden; box-sizing: border-box;
  padding: 20px clamp(14px, 3vw, 32px) 36px;
  color: var(--dsw-alias-label-primary, #1f2329);
}
.xb-inner { width: 100%; max-width: 1120px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; box-sizing: border-box; }
.xb-header { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.xb-title { margin: 0; font-size: 20px; font-weight: 650; letter-spacing: .01em; }
.xb-sub { margin: 6px 0 0; max-width: 68ch; font-size: 12px; line-height: 1.6; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-header-meta { font-size: 12px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); max-width: 100%; overflow-wrap: anywhere; text-align: right; }
.xb-form { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; width: 100%; max-width: 100%; }
.xb-field { display: flex; flex-direction: column; gap: 6px; flex: 1 1 360px; min-width: 0; max-width: 100%; }
.xb-field-label { font-size: 11px; font-weight: 600; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-input {
  width: 100%; box-sizing: border-box; font: inherit; font-size: 14px; line-height: 20px;
  color: var(--dsw-alias-label-primary, inherit); background: var(--dsw-alias-bg-layer-1, transparent);
  border: 1px solid var(--dsw-alias-border-l2, rgba(128,128,128,.4)); border-radius: 9px;
  padding: 9px 12px; outline: none; transition: border-color .15s ease, box-shadow .15s ease;
}
.xb-input:focus { border-color: var(--dsw-alias-brand-primary, #4d6bfe); box-shadow: 0 0 0 3px var(--dsw-alias-brand-primary-soft, rgba(77,107,254,.14)); }
.xb-input:disabled { opacity: .6; }
.xb-run {
  font: inherit; font-size: 13px; font-weight: 600; white-space: nowrap; cursor: pointer;
  flex: 0 0 auto;
  color: #fff; background: var(--dsw-alias-brand-primary, #4d6bfe);
  border: 1px solid transparent; border-radius: 9px; padding: 10px 18px;
  transition: opacity .15s ease, transform .15s ease;
}
.xb-run:hover:not(:disabled) { opacity: .9; }
.xb-run:disabled { opacity: .55; cursor: default; }
.xb-run:focus-visible, .xb-chip:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary, #4d6bfe); outline-offset: 2px; }
.xb-examples { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
.xb-examples-label { color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-cached { margin-top: -4px; }
.xb-cached-chip { border-style: dashed; }
.xb-cached-expired { opacity: .62; }
.xb-cached-empty { color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-industry { margin-top: 14px; border-top: 1px solid var(--dsw-alias-border-l2, rgba(128,128,128,.25)); padding-top: 12px; }
.xb-industry-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
.xb-industry-head span { color: var(--dsw-alias-label-secondary, #6b7280); font-size: 12px; }
.xb-industry-block { margin: 10px 0; overflow-x: auto; }
.xb-industry-label { font-size: 12px; font-weight: 600; margin-bottom: 5px; }
.xb-industry-note { margin: 4px 0; color: var(--dsw-alias-label-secondary, #6b7280); font-size: 12px; line-height: 1.5; }
.xb-industry-notes { margin: 6px 0 0; padding-left: 18px; color: var(--dsw-alias-label-secondary, #6b7280); font-size: 12px; line-height: 1.5; }
.xb-kpi-chart { display: block; width: 100%; height: auto; max-height: 190px; margin: 8px 0 2px; overflow: visible; }
.xb-kpi-chart line { stroke: var(--dsw-alias-border-l2, rgba(128,128,128,.35)); stroke-width: 1; }
.xb-kpi-line { fill: none; stroke: var(--dsw-alias-brand-primary, #4d6bfe); stroke-width: 2; }
.xb-kpi-dot { fill: var(--dsw-alias-brand-primary, #4d6bfe); }
.xb-kpi-axis { fill: var(--dsw-alias-label-secondary, #6b7280); font-size: 10px; }
.xb-kpi-last { fill: var(--dsw-alias-label-primary, #1f2329); font-size: 11px; font-weight: 600; }
.xb-kpi-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 8px; }
.xb-chip-active { border-color: var(--dsw-alias-brand-primary, #4d6bfe); color: var(--dsw-alias-brand-primary, #4d6bfe); }
.xb-pagination { display: flex; align-items: center; gap: 8px; justify-content: flex-end; margin-top: 8px; font-size: 12px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-driver { margin-top: 12px; border-top: 1px dashed var(--dsw-alias-border-l2, rgba(128,128,128,.25)); padding-top: 10px; }
.xb-beam { margin-top: 12px; }
.xb-beam-chart { display: block; width: 100%; height: auto; max-height: 250px; margin: 6px 0 2px; overflow: visible; }
.xb-beam-axis { stroke: var(--dsw-alias-border-l2, rgba(128,128,128,.35)); stroke-width: 1; }
.xb-beam-band { fill: var(--dsw-alias-brand-primary-soft, rgba(77,107,254,.12)); }
.xb-beam-current { stroke: var(--dsw-alias-label-secondary, #6b7280); stroke-width: 1.5; stroke-dasharray: 5 4; }
.xb-beam-history { fill: none; stroke: #4b5563; stroke-width: 2.5; }
.xb-beam-cross { fill: none; stroke: #8b95a7; stroke-width: 1.2; stroke-dasharray: 3 4; opacity: .75; }
.xb-beam-cross:hover { stroke: #4d6bfe; opacity: 1; }
.xb-beam-forecast-line { stroke: var(--dsw-alias-label-secondary, #6b7280); stroke-width: 1; stroke-dasharray: 3 4; opacity: .65; }
.xb-beam-grid { stroke: var(--dsw-alias-border-l2, rgba(128,128,128,.18)); stroke-width: 1; }
.xb-beam-line { fill: none; stroke-width: 2.2; }
.xb-beam-current-label { fill: var(--dsw-alias-label-secondary, #6b7280); font-size: 10px; }
.xb-beam-line-label { font-size: 10px; font-weight: 600; }
.xb-beam-line-label.xb-beam-low { fill: #d97706; }
.xb-beam-line-label.xb-beam-base { fill: var(--dsw-alias-brand-primary, #4d6bfe); }
.xb-beam-line-label.xb-beam-high { fill: #059669; }
.xb-beam-low { stroke: #d97706; }
.xb-beam-base { stroke: var(--dsw-alias-brand-primary, #4d6bfe); }
.xb-beam-high { stroke: #059669; }
.xb-chip {
  font: inherit; font-size: 12px; cursor: pointer; color: inherit;
  background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.08));
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); border-radius: 999px;
  padding: 5px 11px; white-space: nowrap;
}
.xb-chip:hover:not(:disabled) { background: var(--dsw-alias-bg-layer-1, rgba(128,128,128,.14)); }
.xb-chip:disabled { opacity: .5; cursor: default; }
.xb-loading { display: flex; align-items: center; gap: 9px; font-size: 12px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--dsw-alias-brand-primary, #4d6bfe); animation: xb-pulse 1s ease-in-out infinite; }
@keyframes xb-pulse { 0%,100% { opacity: .25; transform: scale(.8); } 50% { opacity: 1; transform: scale(1); } }
.xb-error { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 14px; border-radius: 10px;
  border: 1px solid var(--dsw-alias-state-error-primary, #d9534f);
  background: var(--dsw-alias-state-error-soft, rgba(217,83,79,.08)); font-size: 12px; }
.xb-error strong { color: var(--dsw-alias-state-error-primary, #d9534f); }
.xb-error-detail { flex: 1 1 100%; max-height: 110px; overflow: auto; padding: 6px 8px; border-radius: 6px;
  background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.06)); font: 10px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  white-space: pre-wrap; word-break: break-word; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-empty { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px;
  min-height: 260px; padding: 24px; text-align: center; border: 1px dashed var(--dsw-alias-border-l1, rgba(128,128,128,.3));
  border-radius: 14px; color: var(--dsw-alias-label-secondary, #6b7280); font-size: 12px; line-height: 1.6; }
.xb-empty strong { font-size: 14px; color: var(--dsw-alias-label-primary, inherit); }
.xb-empty-icon { color: var(--dsw-alias-brand-primary, #4d6bfe); opacity: .8; }
.xb-result { display: flex; flex-direction: column; gap: 16px; }
.xb-tech { min-width: 0; }
.xb-tech .xb-reit-section { padding: 20px 0; }
.xb-tech .xb-metrics { grid-template-columns: repeat(4,minmax(0,1fr)); gap: 14px; }
.xb-tech .xb-metric { min-width: 0; padding: 16px; gap: 8px; }
.xb-tech .xb-metric-label { font-size: 13px; }
.xb-tech .xb-metric-value { font-size: 26px; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.xb-tech .xb-metric-hint { font-size: 12px; line-height: 1.6; }
.xb-tech-range { display: grid; gap: 6px; font-size: 18px; }
.xb-tech-range > span { display: flex; gap: 8px; align-items: baseline; white-space: nowrap; }
.xb-tech-range small { font-size: 12px; font-weight: 400; }
.xb-tech-charts { display: grid; grid-template-columns: minmax(0,1fr); gap: 18px; }
.xb-tech .xb-chart { min-width: 0; padding: 16px; overflow-x: auto; }
.xb-tech .xb-section-title { font-size: 15px; }
.xb-tech .xb-table th, .xb-tech .xb-table td { font-size: 13px; line-height: 1.65; }
.xb-tech .xb-table th { font-weight: 650; }
.xb-tech .xb-table-wrap { max-width: 100%; overflow-x: auto; }
.xb-tech .xb-table { min-width: 680px; }
.xb-tech .xb-tech-date, .xb-tech .xb-metric-hint, .xb-tech .xb-table td:not(.xb-tech-evidence) { white-space: nowrap; }
.xb-tech .xb-metric-hint { white-space: normal; }
.xb-tech .xb-tech-evidence { min-width: 180px; max-width: 360px; white-space: normal; overflow-wrap: anywhere; }
.xb-tech .xb-report th, .xb-tech .xb-report td { white-space: nowrap; }
.xb-tech .xb-report p, .xb-tech .xb-report li, .xb-tech-candidates { overflow-wrap: anywhere; }
.xb-tech .xb-report, .xb-tech .xb-report-content { min-width: 0; max-width: 100%; }
.xb-tech .xb-report-table-wrap { max-width: 100%; max-height: 700px; overflow: auto; }
.xb-tech .xb-peer-card small, .xb-tech .xb-chart-note, .xb-tech .xb-param-line { font-size: 12px; line-height: 1.6; }
@media (min-width: 901px) and (max-width: 1199px) { .xb-tech .xb-metrics { grid-template-columns: repeat(3,minmax(0,1fr)); } }
@media (max-width: 900px) { .xb-tech .xb-metrics { grid-template-columns: repeat(2,minmax(0,1fr)); } .xb-tech .xb-chart svg { min-width: 680px; } }
@media (max-width: 480px) { .xb-tech .xb-metric { padding: 12px; } .xb-tech .xb-metric-value { font-size: 22px; } .xb-tech-range { font-size: 16px; } }
.xb-growth-unmodelled { border: 2px solid #b7791f; border-radius: 12px; padding: 20px; background: rgba(183,121,31,.08); }
.xb-company { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.xb-company-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.xb-print-button { font: inherit; font-size: 12px; cursor: pointer; color: inherit; background: transparent;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.25)); border-radius: 8px; padding: 7px 12px; }
.xb-print-button:hover { border-color: var(--dsw-alias-brand-primary, #4d6bfe); color: var(--dsw-alias-brand-primary, #4d6bfe); }
.xb-company-name { margin: 0; font-size: 18px; font-weight: 650; }
.xb-company-meta { margin: 4px 0 0; font-size: 12px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-peer-count { display: flex; align-items: baseline; gap: 6px; font-size: 12px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-peer-count strong { font-size: 18px; color: var(--dsw-alias-label-primary, inherit); }
.xb-verdict { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  padding: 16px 18px; border-radius: 13px; border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); }
.xb-verdict-buy { background: color-mix(in srgb, var(--dsw-alias-state-success-primary, #22a06b) 9%, transparent); border-color: color-mix(in srgb, var(--dsw-alias-state-success-primary, #22a06b) 30%, transparent); }
.xb-verdict-hold { background: color-mix(in srgb, var(--dsw-alias-state-warn-primary, #c47f17) 9%, transparent); border-color: color-mix(in srgb, var(--dsw-alias-state-warn-primary, #c47f17) 30%, transparent); }
.xb-verdict-sell { background: color-mix(in srgb, var(--dsw-alias-state-error-primary, #d9534f) 8%, transparent); border-color: color-mix(in srgb, var(--dsw-alias-state-error-primary, #d9534f) 28%, transparent); }
.xb-verdict-copy { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.xb-verdict-eyebrow { font: 600 11px/1.3 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: .04em; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-verdict-title { font-size: 16px; font-weight: 650; }
.xb-verdict-sub { font-size: 12px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-verdict-price { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; font-size: 11px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-verdict-price strong { font-size: 20px; color: var(--dsw-alias-label-primary, inherit); font-variant-numeric: tabular-nums; }
.xb-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.xb-metric { display: flex; flex-direction: column; gap: 3px; padding: 12px 14px; border-radius: 11px;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); background: var(--dsw-alias-bg-layer-1, transparent); }
.xb-metric-label { font-size: 11px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-metric-value { font-size: 20px; font-weight: 650; font-variant-numeric: tabular-nums; }
.xb-metric-hint { font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-metric-buy .xb-metric-value { color: var(--dsw-alias-state-success-primary, #22a06b); }
.xb-metric-sell .xb-metric-value { color: var(--dsw-alias-state-error-primary, #d9534f); }
.xb-metric-hold .xb-metric-value { color: var(--dsw-alias-state-warn-primary, #c47f17); }
.xb-section { display: flex; flex-direction: column; gap: 8px; }
.xb-section-title { margin: 0; font-size: 13px; font-weight: 650; }
.xb-table-wrap { overflow-x: auto; border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); border-radius: 11px; }
.xb-table { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.xb-table th, .xb-table td { padding: 9px 12px; text-align: left; border-bottom: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.18)); white-space: nowrap; }
.xb-table th { font-size: 11px; font-weight: 600; color: var(--dsw-alias-label-secondary, #6b7280); background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.05)); }
.xb-table tr:last-child td { border-bottom: none; }
.xb-table .xb-num { text-align: right; }
.xb-row-base td { font-weight: 600; background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.04)); }
.xb-muted { color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-chips { display: flex; flex-wrap: wrap; gap: 7px; }
.xb-assumption { display: inline-flex; align-items: baseline; gap: 6px; padding: 5px 10px; border-radius: 999px;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.05)); font-size: 11px; }
.xb-assumption-key { color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-assumption strong { font-weight: 650; }
.xb-peer-list { display: flex; flex-wrap: wrap; gap: 6px; }
.xb-peer { font-size: 11px; padding: 4px 9px; border-radius: 999px; background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.08)); }
.xb-report { border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); border-radius: 11px; padding: 10px 12px; }
.xb-report summary { cursor: pointer; font-size: 12px; font-weight: 600; }
.xb-report-hint { margin: 6px 0 0; font-size: 11px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-report-body { margin: 10px 0 0; max-height: 520px; overflow: auto; padding: 12px; border-radius: 8px;
  background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.06)); font: 11px/1.55 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  white-space: pre-wrap; word-break: break-word; }
.xb-report-content { margin-top: 10px; font-size: 12px; line-height: 1.65; }
.xb-report-content h1 { font-size: 18px; margin: 10px 0 8px; }
.xb-report-content h2 { font-size: 16px; margin: 14px 0 6px; }
.xb-report-content h3 { font-size: 13px; margin: 12px 0 5px; }
.xb-report-content h4, .xb-report-content h5, .xb-report-content h6 { font-size: 12px; margin: 10px 0 4px; }
.xb-report-content p, .xb-report-content ul, .xb-report-content ol { margin: 5px 0; }
.xb-report-content li { margin: 2px 0 2px 18px; }
.xb-report-content code { font-size: 11px; }
.xb-report-content .xb-report-table-wrap { overflow-x: auto; margin: 8px 0; }
.xb-report-toolbar { display: flex; justify-content: flex-end; margin: 4px 0; }
.xb-report-toolbar button { font-size: 11px; padding: 4px 10px; }
.xb-disclaimer { margin: 0; font-size: 10px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-implied { margin: -4px 0 0; font-size: 12px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-chart-section { display: flex; flex-direction: column; gap: 12px; }
.xb-section-head { display: flex; flex-direction: column; gap: 4px; }
.xb-section-hint { margin: 0; font-size: 11px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-controls { display: flex; flex-wrap: wrap; gap: 8px 14px; padding: 9px 10px; border-radius: 10px;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.04)); }
.xb-control-hint { margin: 0; font-size: 10px; line-height: 1.45; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-control:disabled { opacity: .42; cursor: not-allowed; }
.xb-control-group { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.xb-control-label { font-size: 10px; font-weight: 600; color: var(--dsw-alias-label-secondary, #6b7280); margin-right: 2px; }
.xb-control { font: inherit; font-size: 11px; cursor: pointer; color: inherit; padding: 4px 9px; border-radius: 999px;
  border: 1px solid transparent; background: transparent; white-space: nowrap; }
.xb-control:hover { background: var(--dsw-alias-bg-layer-1, rgba(128,128,128,.12)); }
.xb-control[aria-pressed="true"] { background: var(--dsw-alias-brand-primary, #4d6bfe); color: #fff; }
.xb-control:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary, #4d6bfe); outline-offset: 2px; }
.xb-charts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.xb-chart { display: flex; flex-direction: column; gap: 7px; min-width: 0; padding: 12px 13px;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); border-radius: 12px;
  background: var(--dsw-alias-bg-layer-1, transparent); }
.xb-chart-wide { grid-column: 1 / -1; }
.xb-chart-head { display: flex; flex-direction: column; gap: 3px; }
.xb-chart-title { margin: 0; font-size: 13px; font-weight: 650; }
.xb-chart-question { margin: 0; font-size: 11px; line-height: 1.45; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-chart-body { min-width: 0; }
.xb-chart-note { margin: 0; font-size: 10px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-chart-controls { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 0 0 8px; }
.xb-chart-controls .xb-control-label { font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-chart-controls button.xb-control { border: 1px solid var(--border-color, #dce1e8); border-radius: 999px;
  padding: 3px 9px; font-size: 10px; background: transparent; color: inherit; cursor: pointer; }
.xb-chart-controls button.xb-control[aria-pressed="true"] { border-color: var(--dsw-alias-brand-primary, #435caa);
  background: var(--dsw-alias-brand-primary-soft, rgba(67,92,170,.1)); font-weight: 650; }
.xb-chart-aux { margin: 0; }
.xb-composition { display: grid; gap: 7px; margin-top: 4px; }
.xb-composition-row { display: grid; grid-template-columns: minmax(90px, 1.2fr) minmax(80px, 2fr) minmax(80px, .8fr);
  gap: 10px; align-items: center; font-size: 11px; }
.xb-composition-label { overflow-wrap: anywhere; }
.xb-composition-track { position: relative; display: block; height: 10px; border-radius: 999px; background: color-mix(in srgb, currentColor 8%, transparent); overflow: hidden; }
.xb-composition-track::before { content: ''; position: absolute; left: 50%; top: 0; bottom: 0; width: 1px; background: currentColor; opacity: .28; }
.xb-composition-bar { position: absolute; left: 50%; top: 0; height: 100%; background: #4d6bfe; }
.xb-composition-bar.xb-negative { left: auto; right: 50%; background: #d9534f; }
.xb-value-list { display: grid; gap: 6px; font-size: 12px; }
.xb-value-list p { margin: 0; }
.xb-composition-value { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.xb-composition-row.xb-total { border-top: 1px solid var(--border-color, #e3e7ed); padding-top: 6px; font-weight: 650; }
.xb-svg { display: block; width: 100%; height: auto; overflow: visible; color: var(--dsw-alias-label-primary, #1f2329); }
.xb-axis-text { font-size: 9px; fill: currentColor; fill-opacity: .55; }
.xb-axis-label { font-size: 10px; fill: currentColor; fill-opacity: .65; font-weight: 600; }
.xb-point-label { font-size: 9px; fill: currentColor; fill-opacity: .7; }
.xb-point-target { fill: var(--dsw-alias-state-error-primary, #d9534f); fill-opacity: 1; font-weight: 650; }
.xb-bar-label { font-size: 9px; fill: currentColor; font-weight: 650; }
.xb-legend { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-legend-item { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
.xb-legend-swatch { width: 14px; height: 3px; border-radius: 2px; display: inline-block; }
.xb-legend-swatch.xb-dashed { background: repeating-linear-gradient(90deg, currentColor 0 4px, transparent 4px 7px) !important; }
.xb-inline-legend { display: flex; gap: 12px; flex-wrap: wrap; font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-subcharts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.xb-subchart { min-width: 0; }
.xb-subchart-title { font-size: 10px; font-weight: 650; color: var(--dsw-alias-label-secondary, #6b7280); margin-bottom: 2px; }
.xb-chart-tools { display: flex; gap: 8px; flex-wrap: wrap; font-size: 9px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-legend-market { opacity: .45; }
.xb-legend-market-on { opacity: 1; font-weight: 650; color: var(--dsw-alias-label-primary, inherit); }
.xb-heat-value { font-size: 9px; font-weight: 600; }
.xb-heat-legend { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-heat-gradient { width: 90px; height: 6px; border-radius: 999px;
  background: linear-gradient(90deg, rgba(77,107,254,.12), rgba(77,107,254,.65)); }
.xb-peer-table { margin-top: 8px; }
.xb-table-compact th, .xb-table-compact td { padding: 6px 8px; font-size: 11px; }
.xb-params { border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); border-radius: 11px; padding: 10px 12px; }
.xb-params > summary { cursor: pointer; font-size: 12px; font-weight: 650; }
.xb-param-line { margin: 8px 0 0; font-size: 11px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-rationale { margin-top: 8px; display: flex; flex-direction: column; gap: 4px; }
.xb-rationale p { margin: 0; font-size: 11px; line-height: 1.55; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-rationale strong { color: var(--dsw-alias-label-primary, inherit); }
.xb-growth-warning { padding: 11px 14px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--dsw-alias-state-warn-primary, #c47f17) 34%, transparent);
  background: color-mix(in srgb, var(--dsw-alias-state-warn-primary, #c47f17) 9%, transparent); font-size: 11px; line-height: 1.55; }
.xb-growth-warning strong { display: block; margin-bottom: 3px; color: var(--dsw-alias-state-warn-primary, #c47f17); }
.xb-growth-warning p { margin: 0 0 3px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-growth-warning p:last-child { margin-bottom: 0; }
.xb-growth { margin: 10px 0 4px; }
.xb-growth h3 { margin: 0 0 7px; font-size: 12px; font-weight: 650; }
.xb-growth-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 6px; }
.xb-growth-cell { padding: 7px 9px; border-radius: 8px; background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.06)); display: flex; flex-direction: column; gap: 2px; }
.xb-growth-cell span { font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-growth-cell strong { font-size: 12px; font-variant-numeric: tabular-nums; }
.xb-peer-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; margin-bottom: 10px; }
.xb-peer-card { display: flex; flex-direction: column; gap: 2px; padding: 9px 11px; border-radius: 9px;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.06)); }
.xb-peer-card span { font-size: 10px; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-peer-card strong { font-size: 15px; font-variant-numeric: tabular-nums; }
.xb-peer-card small { font-size: 10px; line-height: 1.4; color: var(--dsw-alias-label-secondary, #6b7280); }
.xb-peer-empty { margin: 0 0 4px; font-size: 12px; color: var(--dsw-alias-state-warn-primary, #c47f17); }
.xb-caveats { background:#fff4cc; color:#513b00; border:2px solid #b78400; border-left-width:6px; padding:12px 16px; margin:16px 0; font-size:14px; line-height:1.6; overflow-wrap:anywhere; }
.xb-caveats ul { margin:6px 0; padding-left:22px; }
.xb-caveats li { margin:6px 0; }
.xb-caveats summary { cursor:pointer; text-decoration:underline; }
@media print { .xb-caveats { color:#000!important; border-color:#665000!important; break-inside:avoid; print-color-adjust:exact; } .xb-caveats details > * { display:block!important; } .xb-caveats details::details-content { display:block!important; content-visibility:visible!important; } }
.xb-warnings { margin-top: 8px; font-size: 11px; line-height: 1.5; color: var(--dsw-alias-state-warn-primary, #c47f17); }
.xb-warnings ul { margin: 4px 0 0; padding-left: 18px; }
@media (max-width: 900px) { .xb-charts { grid-template-columns: 1fr; } .xb-chart-wide { grid-column: auto; } }
@media (max-width: 640px) { .xb-header { align-items: flex-start; } .xb-verdict-price { align-items: flex-start; } .xb-subcharts { grid-template-columns: 1fr; } }
@media (pointer: coarse) { .xb-chip, .xb-run { min-height: 34px; } }
@media print {
  @page { size: A4 portrait; margin: 12mm; }
  html, body { background: #fff !important; }
  body * { visibility: hidden !important; }
  .xb-print-area, .xb-print-area * { visibility: visible !important; }
  .xb-print-area { display: block; position: absolute; left: 0; top: 0; width: 100%; max-width: none; padding: 0; }
  .xb-print-area .xb-print-business { display: block; }
  .xb-print-area .xb-index-editor > :not(.xb-index-details) { display: none !important; }
  .xb-print-area .xb-index-details .xb-table :is(td, th) { padding:4px; font-size:10px; white-space:normal; }
  .xb-print-area .xb-index-plots { break-inside:avoid; }
  .xb-print-area .xb-business-action, .xb-print-area .xb-business-sentence,
  .xb-print-area .xb-business-values, .xb-print-area .xb-assumptions, .xb-print-area .xb-assumption-pending, .xb-print-area .xb-other-assumptions,
  .xb-print-area .xb-model-details > :not(.xb-company-valuation), .xb-print-area .xb-research-details > summary { display: none !important; }
  .xb-print-area .xb-workbench.xb-section, .xb-print-area .xb-model-details, .xb-print-area .xb-charts-details[open] { display: block; break-inside: auto; }
  .xb-print-area .xb-business { margin: 8px 0; break-inside: avoid; }
  .xb-print-area .xb-print-button,
  .xb-print-area .xb-controls,
  .xb-print-area .xb-chips,
  .xb-print-area .xb-chip,
  .xb-print-area button { display: none !important; }
  .xb-print-area .xb-report { display: block !important; border: 0; padding: 0; break-inside: auto; }
  .xb-print-area .xb-report > summary,
  .xb-print-area .xb-report-hint,
  .xb-print-area .xb-report-toolbar { display: none !important; }
  .xb-print-area .xb-report-content { max-height: none; overflow: visible; }
  .xb-print-area .xb-report-table-wrap { overflow: visible; }
  .xb-print-area .xb-report .xb-table th,
  .xb-print-area .xb-report .xb-table td { white-space: normal; }
  .xb-print-area .xb-chart-section,
  .xb-print-area .xb-beam,
  .xb-print-area .xb-section { break-inside: avoid; }
  .xb-print-area .xb-beam-chart,
  .xb-print-area .xb-kpi-chart,
  .xb-print-area .xb-svg { max-height: none !important; }
  .xb-print-area .xb-table-wrap,
  .xb-print-area .xb-industry-block { overflow: visible !important; }
  .xb-page { overflow: visible !important; height: auto !important; }
}
`

    function apply(ctx) {
      const slots = ctx.slots
      if (!slots) {
        console.error('[xborder] slots service unavailable; panel not registered')
        return
      }
      const locale = typeof ctx.get === 'function' ? ctx.get('locale') : ctx.locale
      const disposers = []
      const install = (label, factory) => {
        try {
          const dispose = factory()
          if (typeof dispose === 'function') disposers.push(dispose)
        } catch (error) {
          console.error(`[xborder] ${label} registration failed`, error)
        }
      }

      install('sidebar.panellist', () =>
        slots.inject('sidebar.panellist', () =>
          slots.register(
            {
              name: 'sidebar.panellist',
              id: PANEL_ID,
              order: 32,
              label: () => translate(activeLanguage(locale), 'navLabel'),
            },
            NavIcon,
          ),
        ),
      )

      install('main', () =>
        slots.inject('main', () =>
          slots.register(
            {
              name: 'main',
              key: PANEL_ID,
              inject: () => ({ locale }),
            },
            Page,
          ),
        ),
      )

      ctx.effect(
        () => () => {
          for (const dispose of disposers.reverse()) dispose()
        },
        'xborder.client',
      )
    }

    return {
      name: MODULE_NAME,
      inject: ['slots'],
      apply,
      __test: {
        TechPanel,
        GrowthUnmodelledPanel,
        TechMetrics,
        Verdict,
        ReitPlot, CSS,
        ReitPanel,
        BasketPanel,
        OptionsPanel,
        optionResults,
        Page,
        parameterView, toDisplay, fromDisplay, sliderTravel,
        ValuationWorkbench,
        KpiLineChart,
        DriverPanel,
        DriverDcfBeamChart,
        DriverDcfBeamChart,
        ChartFrame,
        PriceChart,
        MetricForecastChart,
        ValueChart,
        OperatingChart,
        CompositionChart,
        ChartSection,
        MarkdownReport,
        CaveatBanner,
        ShareBridgeNote,
        renderMarkdown,
        BvpsDpsChart,
        TsrWaterfall,
        PeerScatter,
        GrowthWarning,
        GrowthQuality,
        PeerComparison,
        PeerTrajectoryChart,
        translate,
      },
    }
  },
})
