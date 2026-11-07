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
    const EXAMPLES = [
      { symbol: '601088', zh: '中国神华', en: 'China Shenhua' },
      { symbol: '600036', zh: '招商银行', en: 'China Merchants Bank' },
      { symbol: '600519', zh: '贵州茅台', en: 'Kweichow Moutai' },
    ]

    const DICT = {
      zh: {
        navLabel: '跨市场投研',
        title: '跨市场投研',
        subtitle: '输入公司代码，自动选择 3–5 家跨市场同行，比较 7 年经营与估值，并计算 hurdle 买入价。',
        inputLabel: '公司代码',
        placeholder: '601088 / 600036 / D05.SI / 8306.T',
        run: '开始研究',
        running: '正在拉取数据并估值…',
        examples: '快速开始',
        current: '当前价',
        buy7: '7% 买入价',
        sell5: '5% 卖出价',
        irr: '当前价 IRR',
        verdictBuy: '满足 7% hurdle，处于可买区',
        verdictHold: '仅满足 5%，不满足 7%',
        verdictSell: '不满足 5% hurdle',
        drop: '需下跌 {n}% 才到 7% 买入价',
        margin: '低于 7% 买入价 {n}%（安全边际）',
        scenarios: '三情景 7% 买入价',
        scenario: '情景',
        buy: '7% 买入',
        sell: '5% 卖出',
        sensitivity: '9% 价格',
        peers: '同行',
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
        growth7y: '7年收入CAGR',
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
        growthYes: '是',
        growthNo: '否',
        report: '完整 Markdown 报告',
        reportHint: '包含同行表、历史归因、终值交叉检验、风险和数据来源。',
        asOf: '数据截至 {date}',
        currency: '财报币种 {currency}',
        empty: '输入一个公司代码，或点击上面的示例。',
        emptyHint: '研究进程首次运行需要抓取公开数据，通常 20–60 秒；之后会走本地缓存。',
        failed: '研究失败',
        retry: '重试',
        engineMissing: 'Host 端找不到 xborder 研究引擎，请检查插件配置 engineDir。',
        disclaimer: '模型输出，不构成投资建议。误差边界约 ±15%–20%。',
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
        centralPrice: '滚动{multiple}中枢',
        hurdleBand: '5%–9% 区间',
        chartRoeTitle: 'ROE：历史与未来预测',
        chartFcfTitle: '自由现金流：历史与未来预测',
        chartEpsTitle: 'EPS：历史与未来预测',
        chartForecastQuestion: '模型是假设均值回归，还是景气延续？',
        chartForecastNote: '实线为年报实际值；虚线为模型预测，不是公司指引。竖线左侧为历史，右侧为预测。',
        actual: '历史实际',
        bear: '悲观',
        bull: '乐观',
        chartBvpsTitle: 'BVPS 与每股股息：历史 + 预测',
        chartBvpsQuestion: '7年总回报如何由 BVPS 增长、分红和终值 PB 构成？',
        chartBvpsNote: 'BVPS/DPS 均为每股口径；实线历史、虚线预测；预测路径随情景切换。',
        base: '基准',
        tsrBvps: 'BVPS增长',
        tsrEps: 'EPS增长',
        tsrDividend: '股息',
        tsrPb: 'PB变化',
        tsrPe: 'PE变化',
        tsrResidual: '残差',
        tsrTotal: 'TSR',
        chartTsrTitle: '过去7年股东回报拆解',
        chartTsrQuestion: '过去涨，是靠企业赚钱，还是靠市场给更高倍数？',
        chartTsrNote: '瀑布图为加法近似；残差为交互与四舍五入。下表对比目标公司与同行。',
        company: '公司',
        chartPeerTitle: '同行横比：增长 vs 估值',
        chartPeerQuestion: '目标公司的溢价/折价能否由增长和 ROE 解释？',
        chartPeerNote: '横轴为7年增长，纵轴为当前估值；点大小=平均ROE，颜色=市场。',
        peerXBvps: '7年 BVPS CAGR',
        peerXEps: '7年 EPS CAGR',
        peerYPb: '当前 PB',
        peerYPe: '当前 PE',
        all: '全部',
        chartHeatTitle: '敏感性热力图：7% 买入价',
        chartHeatQuestion: '模型最怕哪个参数错？80元买入价到底依赖哪一格？',
        chartHeatNote: '单元格=7% hurdle 买入价；橙框=基准（{x} / {y}）；绿点=高于当前价 {current}，红点=低于当前价。',
        lower: '低',
        higher: '高',
        heatDots: '绿点=满足7%，红点=不满足',
        meetsHurdle: '高于当前价，满足7%',
        belowHurdle: '低于当前价，不满足7%',
        chartSection: '估值依据：从历史、预测到敏感性',
        chartSectionHint: '每张图回答一个估值问题；实线=历史，虚线=预测，橙框=基准假设。',
        controlScenario: '预测情景',
        controlLines: '预测线',
        controlTime: '时间范围',
        controlMarket: '同行市场',
        allScenarios: '三情景',
        selectedScenario: '仅选中',
        withForecast: '含预测',
        historyOnly: '仅历史',
        impliedTitle: '当前价隐含的关键假设',
        impliedGrowth: '7年收入增速',
        impliedExit: '终值倍数',
        impliedRoe: '正常化ROE',
        impliedNone: '超出模型合理区间',
        paramsTitle: '参数与论证',
        paramsTerminal: '终值口径',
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
        navLabel: 'Cross-market research',
        title: 'Cross-market research',
        subtitle: 'Enter a ticker to auto-select 3–5 cross-market peers, compare seven years, and calculate hurdle buy prices.',
        inputLabel: 'Ticker',
        placeholder: '601088 / 600036 / D05.SI / 8306.T',
        run: 'Run research',
        running: 'Fetching data and valuing…',
        examples: 'Quick start',
        current: 'Current',
        buy7: '7% buy price',
        sell5: '5% sell price',
        irr: 'Current IRR',
        verdictBuy: 'Meets the 7% hurdle — buy zone',
        verdictHold: 'Meets 5% but not 7%',
        verdictSell: 'Below the 5% hurdle',
        drop: 'Needs to fall {n}% to reach the 7% buy price',
        margin: '{n}% below the 7% buy price (margin of safety)',
        scenarios: 'Scenario 7% buy prices',
        scenario: 'Scenario',
        buy: '7% buy',
        sell: '5% sell',
        sensitivity: '9% price',
        peers: 'Peers',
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
        growth7y: '7Y revenue CAGR',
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
        growthYes: 'Yes',
        growthNo: 'No',
        report: 'Full Markdown report',
        reportHint: 'Peer table, historical attribution, terminal cross-check, risks and sources.',
        asOf: 'Data as of {date}',
        currency: 'Reporting currency {currency}',
        empty: 'Enter a ticker, or pick one of the examples above.',
        emptyHint: 'The first run fetches public data and usually takes 20–60 seconds; later runs use the local cache.',
        failed: 'Research failed',
        retry: 'Retry',
        engineMissing: 'The Host could not find the xborder engine. Check engineDir in the plugin config.',
        disclaimer: 'Model output, not investment advice. Error band roughly ±15%–20%.',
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
        centralPrice: 'Rolling {multiple} centre',
        hurdleBand: '5%–9% band',
        chartRoeTitle: 'ROE: history and forecast',
        chartFcfTitle: 'Free cash flow: history and forecast',
        chartEpsTitle: 'EPS: history and forecast',
        chartForecastQuestion: 'Does the model assume mean reversion or continuation?',
        chartForecastNote: 'Solid lines are reported history; dashed lines are model forecasts, not guidance. The divider separates history and forecast.',
        actual: 'Actual',
        bear: 'Bear',
        bull: 'Bull',
        chartBvpsTitle: 'BVPS and DPS: history + forecast',
        chartBvpsQuestion: 'How do BVPS growth, dividends and terminal PB build the seven-year return?',
        chartBvpsNote: 'Per-share values; solid history, dashed forecasts; the forecast path follows the selected scenario.',
        base: 'Base',
        tsrBvps: 'BVPS growth',
        tsrEps: 'EPS growth',
        tsrDividend: 'Dividend',
        tsrPb: 'PB change',
        tsrPe: 'PE change',
        tsrResidual: 'Residual',
        tsrTotal: 'TSR',
        chartTsrTitle: 'Seven-year shareholder return decomposition',
        chartTsrQuestion: 'Was the past return earned by the business or by a higher multiple?',
        chartTsrNote: 'Waterfall is additive; residual captures interaction and rounding. The table compares the target with peers.',
        company: 'Company',
        chartPeerTitle: 'Peer comparison: growth vs valuation',
        chartPeerQuestion: 'Can the premium/discount be explained by growth and ROE?',
        chartPeerNote: 'X = seven-year growth; Y = current valuation; size = average ROE; colour = market.',
        peerXBvps: '7Y BVPS CAGR',
        peerXEps: '7Y EPS CAGR',
        peerYPb: 'Current PB',
        peerYPe: 'Current PE',
        all: 'All',
        chartHeatTitle: 'Sensitivity heatmap: 7% buy price',
        chartHeatQuestion: 'Which assumption matters most? Where does the 80 buy price come from?',
        chartHeatNote: 'Cell = 7% hurdle buy price; orange box = base ({x} / {y}); green dot = above current {current}, red = below.',
        lower: 'Low',
        higher: 'High',
        heatDots: 'Green = meets 7%, red = below',
        meetsHurdle: 'Above current price; meets 7%',
        belowHurdle: 'Below current price; fails 7%',
        chartSection: 'Valuation evidence: history, forecast, sensitivity',
        chartSectionHint: 'Each chart answers one valuation question. Solid = history, dashed = forecast, orange box = base assumption.',
        controlScenario: 'Forecast case',
        controlLines: 'Forecast lines',
        controlTime: 'Time range',
        controlMarket: 'Peer market',
        allScenarios: 'All cases',
        selectedScenario: 'Selected only',
        withForecast: 'With forecast',
        historyOnly: 'History only',
        impliedTitle: 'What the current price implies',
        impliedGrowth: '7Y revenue growth',
        impliedExit: 'Exit multiple',
        impliedRoe: 'Normalized ROE',
        impliedNone: 'Outside the plausible range',
        paramsTitle: 'Assumptions and rationale',
        paramsTerminal: 'Terminal basis',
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

    function useI18n(locale) {
      const [language, setLanguage] = useState(() => activeLanguage(locale))
      useEffect(() => {
        if (!locale || typeof locale.subscribe !== 'function') return undefined
        return locale.subscribe(() => setLanguage(activeLanguage(locale)))
      }, [locale])
      return useMemo(
        () => (key, params) => translate(language, key, params),
        [language],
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
      const min = Math.max(0, rawMin - (rawMax - rawMin) * 0.10)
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
      const y5 = yOf(finite(summary.sellPrice))
      const y7 = yOf(finite(summary.buyPrice))
      const y9 = yOf(finite(summary.sensitivityPrice))
      const bandTop = Math.min(y5, y9)
      const bandHeight = Math.abs(y5 - y9)
      const ticks = niceTicks(min, max, 4)
      return h(
        ChartFrame,
        {
          title: t('chartPriceTitle'),
          question: t('chartPriceQuestion'),
          note: t('chartPriceNote', { multiple: central.label || 'PE/PB' }),
          wide: true,
        },
        h(Legend, {
          items: [
            { label: t('historyPrice'), color: '#4d6bfe' },
            { label: t('centralPrice', { multiple: central.label || 'PE/PB' }), color: '#c47f17', dashed: true },
            { label: t('hurdleBand'), color: 'rgba(77,107,254,.18)' },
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
          h('rect', {
            x: pad.left,
            y: bandTop,
            width: width - pad.left - pad.right,
            height: bandHeight,
            fill: 'rgba(77,107,254,.07)',
          }),
          h('line', {
            x1: pad.left,
            x2: width - pad.right,
            y1: y5,
            y2: y5,
            stroke: '#22a06b',
            strokeDasharray: '5 4',
            strokeOpacity: 0.8,
          }),
          h('line', {
            x1: pad.left,
            x2: width - pad.right,
            y1: y7,
            y2: y7,
            stroke: '#4d6bfe',
            strokeWidth: 1.6,
          }),
          h('line', {
            x1: pad.left,
            x2: width - pad.right,
            y1: y9,
            y2: y9,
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
          h('span', null, `5% ${price(summary.sellPrice, summary.priceCurrency)}`),
          h('span', null, `7% ${price(summary.buyPrice, summary.priceCurrency)}`),
          h('span', null, `9% ${price(summary.sensitivityPrice, summary.priceCurrency)}`),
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
      const min = kind === 'roe' ? Math.max(0, rawMin - 0.02) : rawMin - (rawMax - rawMin) * 0.10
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
          question: t('chartBvpsQuestion'),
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
              h('strong', null, key === 'currentPe' || key === 'currentPb' ? multiple(rel?.own) : pct(rel?.own)),
              h(
                'small',
                null,
                rel
                  ? `${rel.word} ${Math.abs(rel.delta * 100).toFixed(0)}% · ${t('peerMedian')} ${
                      key === 'currentPe' || key === 'currentPb' ? multiple(rel.peerMedian) : pct(rel.peerMedian)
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
                  h('td', { className: 'xb-num' }, pct(row.revenueCagr)),
                  h('td', { className: 'xb-num' }, pct(row.avgRoe)),
                  h('td', { className: 'xb-num' }, multiple(row.currentPe)),
                  h('td', { className: 'xb-num' }, multiple(row.currentPb)),
                  h('td', { className: 'xb-num' }, pct(row.tsr)),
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

    function HeatmapChart({ summary, t }) {
      const heat = summary.heatmap
      if (!heat || !Array.isArray(heat.values) || !heat.values.length) return null
      const xValues = (heat.x_values || []).map(finite)
      const yValues = (heat.y_values || []).map(finite)
      const rows = heat.values.map((row) => row.map(finite))
      const all = rows.flat().filter((value) => value !== null)
      if (!all.length) return null
      const min = Math.min(...all)
      const max = Math.max(...all)
      const current = finite(summary.currentPriceFin)
      const baseX = finite(heat.base_x)
      const baseY = finite(heat.base_y)
      const nearestIndex = (values, target) => {
        let best = 0
        let distance = Infinity
        values.forEach((value, index) => {
          const next = Math.abs(value - target)
          if (next < distance) {
            best = index
            distance = next
          }
        })
        return best
      }
      const baseXi = nearestIndex(xValues, baseX)
      const baseYi = nearestIndex(yValues, baseY)
      const cell = 58
      const cellH = 34
      const pad = { left: 62, right: 18, top: 20, bottom: 42 }
      const width = pad.left + xValues.length * cell + pad.right
      const height = pad.top + yValues.length * cellH + pad.bottom
      const colorFor = (value) => {
        const ratio = (value - min) / Math.max(1e-9, max - min)
        return `rgba(77,107,254,${0.08 + ratio * 0.55})`
      }
      return h(
        ChartFrame,
        {
          title: t('chartHeatTitle'),
          question: t('chartHeatQuestion'),
          note: t('chartHeatNote', {
            current: price(current, heat.unit),
            x: `${heat.x_label} ${multiple(baseX)}`,
            y: `${heat.y_label} ${pct(baseY)}`,
          }),
          wide: true,
        },
        h(
          'svg',
          { viewBox: `0 0 ${width} ${height}`, className: 'xb-svg', role: 'img', 'aria-label': t('chartHeatTitle') },
          yValues
            .slice()
            .reverse()
            .map((yValue, displayIndex) => {
              const sourceIndex = yValues.length - 1 - displayIndex
              return h(
                'text',
                {
                  key: `y-${yValue}`,
                  x: pad.left - 8,
                  y: pad.top + displayIndex * cellH + cellH / 2,
                  textAnchor: 'end',
                  dominantBaseline: 'middle',
                  className: 'xb-axis-text',
                },
                pct(yValue),
              )
            }),
          xValues.map((xValue, index) =>
            h(
              'text',
              {
                key: `x-${xValue}`,
                x: pad.left + index * cell + cell / 2,
                y: height - 22,
                textAnchor: 'middle',
                className: 'xb-axis-text',
              },
              multiple(xValue),
            ),
          ),
          rows
            .slice()
            .reverse()
            .map((row, displayIndex) =>
              row.map((value, xIndex) => {
                const sourceY = yValues.length - 1 - displayIndex
                const isBase = xIndex === baseXi && sourceY === baseYi
                const meets = current !== null && value >= current
                return h(
                  'g',
                  { key: `cell-${displayIndex}-${xIndex}` },
                  h('rect', {
                    x: pad.left + xIndex * cell + 1,
                    y: pad.top + displayIndex * cellH + 1,
                    width: cell - 2,
                    height: cellH - 2,
                    rx: 3,
                    fill: colorFor(value),
                    stroke: isBase ? '#f2b45c' : 'transparent',
                    strokeWidth: isBase ? 2.5 : 0,
                  }),
                  h('title', null, `${heat.x_label} ${multiple(xValues[xIndex])} / ${heat.y_label} ${pct(yValues[sourceY])}: ${price(value, heat.unit)}；${meets ? t('meetsHurdle') : t('belowHurdle')}`),
                  h(
                    'text',
                    {
                      x: pad.left + xIndex * cell + cell / 2,
                      y: pad.top + displayIndex * cellH + cellH / 2 + 3,
                      textAnchor: 'middle',
                      className: 'xb-heat-value',
                      fill: (value - min) / Math.max(1e-9, max - min) > 0.62 ? '#fff' : 'currentColor',
                    },
                    compact(value, 1),
                  ),
                  h('circle', {
                    cx: pad.left + xIndex * cell + cell - 8,
                    cy: pad.top + displayIndex * cellH + 8,
                    r: 2.6,
                    fill: meets ? '#22a06b' : '#d9534f',
                  }),
                )
              }),
            ),
          h(
            'text',
            {
              x: width / 2,
              y: height - 5,
              textAnchor: 'middle',
              className: 'xb-axis-label',
            },
            heat.x_label,
          ),
        ),
        h(
          'div',
          { className: 'xb-heat-legend' },
          h('span', null, `${t('lower')} ${price(min, heat.unit)}`),
          h('span', { className: 'xb-heat-gradient' }),
          h('span', null, `${t('higher')} ${price(max, heat.unit)}`),
          h('span', { className: 'xb-muted' }, t('heatDots')),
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
        terminal_pe: 'assumptionPe',
        roe: 'assumptionRoe',
        terminal_pb: 'assumptionPb',
        fcf_conversion: 'assumptionFcf',
      }
      return map[key] ? t(map[key]) : key
    }

    function assumptionValue(key, value) {
      if (!Number.isFinite(value)) return '—'
      if (key === 'terminal_pe' || key === 'terminal_pb') return multiple(value)
      return pct(value)
    }

    function Verdict({ summary, t, language }) {
      const zone = summary.zone || 'unknown'
      const label =
        zone === 'buy'
          ? t('verdictBuy')
          : zone === 'hold'
            ? t('verdictHold')
            : zone === 'sell'
              ? t('verdictSell')
              : '—'
      const distance = Number(summary.distance)
      const distanceText = Number.isFinite(distance)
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
        ),
        h(
          'div',
          { className: 'xb-verdict-price' },
          h('span', null, t('buy7')),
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
        h('strong', null, t('growthWarning')),
        h('p', null, reasons),
        h(
          'p',
          null,
          `${t('growthBase')}: ${pct(diagnostics.base_growth)} · ${t('growthLow')}: ${pct(
            diagnostics.low_growth,
          )} · ${t('growthHigh')}: ${pct(diagnostics.high_growth)}`,
        ),
      )
    }

    function GrowthQuality({ summary, t }) {
      const diagnostics = summary.diagnostics || {}
      if (diagnostics.base_growth === undefined || diagnostics.base_growth === null) return null
      const rows = [
        [t('growth7y'), pct(diagnostics.reported_cagr)],
        [t('growth2y'), pct(diagnostics.recent_2y_cagr)],
        [t('growthTtm'), pct(diagnostics.latest_yoy)],
        [t('growthBase'), pct(diagnostics.base_growth)],
        [t('growthLow'), pct(diagnostics.low_growth)],
        [t('growthHigh'), pct(diagnostics.high_growth)],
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
                h('th', { className: 'xb-num' }, t('buy')),
                h('th', { className: 'xb-num' }, t('sell')),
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
                  h('td', { className: 'xb-num' }, price(row.buy7, summary.priceCurrency)),
                  h('td', { className: 'xb-num xb-muted' }, price(row.sell5, summary.priceCurrency)),
                  h('td', { className: 'xb-num xb-muted' }, price(row.sensitivity9, summary.priceCurrency)),
                ),
              ),
            ),
          ),
        ),
      )
    }

    function Assumptions({ summary, t }) {
      const base = summary.assumptions || {}
      const entries = Object.entries(base).filter(([, value]) => Number.isFinite(Number(value)))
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

    function Page(props) {
      const { locale } = props || {}
      const t = useI18n(locale)
      const language = activeLanguage(locale)
      const [symbol, setSymbol] = useState('601088')
      const [status, setStatus] = useState('idle')
      const [result, setResult] = useState(null)
      const [error, setError] = useState(null)
      const [errorDetail, setErrorDetail] = useState(null)
      const [scenario, setScenario] = useState('base')
      const [showAllScenarios, setShowAllScenarios] = useState(true)
      const [showForecast, setShowForecast] = useState(true)
      const [peerMarket, setPeerMarket] = useState('ALL')
      const aliveRef = useRef(true)
      const requestRef = useRef(null)

      useEffect(() => {
        aliveRef.current = true
        return () => {
          aliveRef.current = false
          requestRef.current?.abort?.()
        }
      }, [])

      const run = useCallback(
        async (nextSymbol) => {
          const value = String(nextSymbol ?? symbol).trim()
          if (!value || status === 'running') return
          requestRef.current?.abort?.()
          const controller = new AbortController()
          requestRef.current = controller
          setSymbol(value)
          setStatus('running')
          setError(null)
          setErrorDetail(null)
          setResult(null)
          try {
            const response = await fetch(RESEARCH_PATH, {
              method: 'POST',
              headers: { 'content-type': 'application/json' },
              body: JSON.stringify({ symbol: value }),
              signal: controller.signal,
              cache: 'no-store',
            })
            const body = await response.json().catch(() => null)
            if (!response.ok || !body?.ok) {
              const failure = new Error(
                body?.message || body?.error || `HTTP ${response.status}`,
              )
              failure.detail = body?.detail || null
              throw failure
            }
            if (!aliveRef.current) return
            setResult(body)
            setStatus('done')
          } catch (caught) {
            if (!aliveRef.current || caught?.name === 'AbortError') return
            setError(String(caught?.message || caught))
            setErrorDetail(caught?.detail || null)
            setStatus('error')
          }
        },
        [status, symbol],
      )

      const summary = result?.summary
      const busy = status === 'running'
      const financial = summary?.sector === 'financial'
      const implied = summary?.implied || {}
      const impliedText = financial
        ? `${t('impliedRoe')}: ${implied.roe == null ? t('impliedNone') : pct(implied.roe)} · ${t('impliedExit')}: ${implied.exitMultiple == null ? t('impliedNone') : multiple(implied.exitMultiple)}`
        : `${t('impliedGrowth')}: ${implied.growth == null ? t('impliedNone') : pct(implied.growth)} · ${t('impliedExit')}: ${implied.exitMultiple == null ? t('impliedNone') : multiple(implied.exitMultiple)}`

      return h(
        'div',
        { className: 'xb-page' },
        h('style', null, CSS),
        h(
          'div',
          { className: 'xb-inner' },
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
              )
            : null,
          !summary && status !== 'running' && status !== 'error'
            ? h(
                'div',
                { className: 'xb-empty' },
                h('div', { className: 'xb-empty-icon' }, h(NavIcon, { size: 30 })),
                h('strong', null, t('empty')),
                h('span', null, t('emptyHint')),
              )
            : null,
          summary
            ? h(
                'div',
                { className: 'xb-result' },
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
                      `${summary.symbol || ''} · ${t('currency', { currency: summary.currency || '—' })}`,
                    ),
                  ),
                  h(
                    'div',
                    { className: 'xb-peer-count' },
                    h('strong', null, String(summary.peers?.length || 0)),
                    h('span', null, t('peers')),
                  ),
                ),
                h(Verdict, { summary, t, language }),
                h(GrowthWarning, { summary, t }),
                h(
                  'div',
                  { className: 'xb-metrics' },
                  h(Metric, {
                    label: t('current'),
                    value: price(summary.currentPrice, summary.priceCurrency),
                    hint: summary.priceCurrency !== summary.currency
                      ? price(summary.currentPriceFin, summary.currency)
                      : undefined,
                  }),
                  h(Metric, {
                    label: t('buy7'),
                    value: price(summary.buyPrice, summary.priceCurrency),
                    tone: 'buy',
                  }),
                  h(Metric, {
                    label: t('sell5'),
                    value: price(summary.sellPrice, summary.priceCurrency),
                    tone: 'sell',
                  }),
                  h(Metric, {
                    label: t('irr'),
                    value: pct(summary.currentIrr),
                    tone: Number(summary.currentIrr) >= 0.07 ? 'buy' : Number(summary.currentIrr) >= 0.05 ? 'hold' : 'sell',
                  }),
                ),
                h('p', { className: 'xb-implied' }, impliedText),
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
                  h(
                    'div',
                    { className: 'xb-charts' },
                    h(PriceChart, { summary, t }),
                    h(MetricForecastChart, {
                      summary,
                      t,
                      scenario,
                      showAllScenarios,
                      showForecast,
                    }),
                    h(PeerScatter, { summary, t, marketFilter: peerMarket }),
                    financial
                      ? h(BvpsDpsChart, {
                          summary,
                          t,
                          scenario,
                          showAllScenarios,
                          showForecast,
                        })
                      : null,
                    h(TsrWaterfall, { summary, t }),
                    h(HeatmapChart, { summary, t }),
                  ),
                ),
                h(PeerComparison, { summary, t, marketFilter: peerMarket }),
                h(ScenarioTable, { summary, t, language }),
                h(ParamsPanel, { summary, t }),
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
                h(
                  'details',
                  { className: 'xb-report' },
                  h('summary', null, t('report')),
                  h('p', { className: 'xb-report-hint' }, t('reportHint')),
                  h('pre', { className: 'xb-report-body' }, result.report || ''),
                ),
                h('p', { className: 'xb-disclaimer' }, t('disclaimer')),
              )
            : null,
        ),
      )
    }

    const CSS = `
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
.xb-company { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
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
.xb-warnings { margin-top: 8px; font-size: 11px; line-height: 1.5; color: var(--dsw-alias-state-warn-primary, #c47f17); }
.xb-warnings ul { margin: 4px 0 0; padding-left: 18px; }
@media (max-width: 900px) { .xb-charts { grid-template-columns: 1fr; } .xb-chart-wide { grid-column: auto; } }
@media (max-width: 640px) { .xb-header { align-items: flex-start; } .xb-verdict-price { align-items: flex-start; } .xb-subcharts { grid-template-columns: 1fr; } }
@media (pointer: coarse) { .xb-chip, .xb-run { min-height: 34px; } }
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
        Page,
        ChartFrame,
        PriceChart,
        MetricForecastChart,
        BvpsDpsChart,
        TsrWaterfall,
        PeerScatter,
        HeatmapChart,
        GrowthWarning,
        GrowthQuality,
        PeerComparison,
        translate,
      },
    }
  },
})
