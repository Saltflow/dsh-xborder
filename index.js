/**
 * xborder — Host half.
 *
 * The browser panel posts a ticker to /xborder/research.  This Host route runs
 * the local Python research engine (`python -m xborder report ... --json ...`)
 * in a temporary directory, reads the generated JSON + Markdown, and returns a
 * compact summary plus the full report.  No market data is hardcoded here.
 */
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto'
import { spawn } from 'node:child_process'
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  writeFileSync,
  rmSync,
} from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { isDeepStrictEqual } from 'node:util'

export const name = 'xborder'
export const inject = ['webServer']

const PACKAGE_DIR = dirname(fileURLToPath(import.meta.url))
const RESEARCH_PATH = '/xborder/research'
const RECALCULATE_PATH = '/xborder/recalculate'
const OPTIONS_PATH = '/xborder/options'
// Portable fixed snapshots include financial histories and project tables.
const MAX_BODY_BYTES = 4 * 1024 * 1024
const STDERR_TAIL_BYTES = 5000
const DEFAULT_TIMEOUT_MS = 300_000
const activeResearch = new Map()
const AUTH_PATH = '/xborder/auth'
const AUTH_COOKIE = 'xborder_auth'
const AUTH_CLIENT_HEADER = 'x-xborder-client'
const AUTH_TTL_MS = 5 * 60 * 1000
const AUTH_SECRET = randomBytes(32)
const CACHED_PATH = '/xborder/cached'
const RESEARCH_INDEX_FILE = 'research-index.json'
const CACHED_RESULT_TTL_MS = 24 * 60 * 60 * 1000

function text(value) {
  return typeof value === 'string' && value.trim() ? value.trim() : undefined
}

function normalizeConfig(raw) {
  const config = raw && typeof raw === 'object' ? raw : {}
  const timeout = Number(config.timeoutMs)
  return {
    engineDir: text(config.engineDir) ?? resolve(PACKAGE_DIR, 'engine'),
    pythonCommand: text(config.pythonCommand) ?? 'python',
    timeoutMs: Number.isFinite(timeout)
      ? Math.min(Math.max(Math.trunc(timeout), 15_000), 900_000)
      : DEFAULT_TIMEOUT_MS,
    cacheDir:
      text(config.cacheDir) ??
      process.env.XBORDER_CACHE_DIR ??
      join(homedir(), '.cache', 'xborder-research'),
  }
}

function sendJson(response, status, body) {
  const payload = JSON.stringify(body)
  try {
    response.writeHead(status, {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store',
      'content-length': Buffer.byteLength(payload),
    })
    response.end(payload)
  } catch {
    /* the peer may have aborted */
  }
}

/** Reject cross-site requests; a missing Origin is same-origin / IPC. */
function trusted(request, origin) {
  const header = request.headers.origin
  if (header === undefined) return true
  if (origin && header === origin) return true
  const host = request.headers.host
  if (typeof host !== 'string' || !host) return false
  return header === `http://${host}` || header === `https://${host}`
}

function hostOrigin(webServer) {
  try {
    return webServer.getOrigin()
  } catch {
    return undefined
  }
}

function parseCookies(header) {
  const cookies = {}
  for (const part of String(header || '').split(';')) {
    const index = part.indexOf('=')
    if (index < 0) continue
    cookies[part.slice(0, index).trim()] = part.slice(index + 1).trim()
  }
  return cookies
}

function issueAuthToken() {
  const issued = String(Date.now())
  const nonce = randomBytes(8).toString('hex')
  const payload = `${issued}.${nonce}`
  const signature = createHmac('sha256', AUTH_SECRET)
    .update(payload)
    .digest('base64url')
  return `${payload}.${signature}`
}

function authTokenValid(token) {
  const parts = String(token || '').split('.')
  if (parts.length !== 3) return false
  const [issued, nonce, signature] = parts
  const age = Date.now() - Number(issued)
  if (!Number.isFinite(age) || age < 0 || age > AUTH_TTL_MS) return false
  const expected = createHmac('sha256', AUTH_SECRET)
    .update(`${issued}.${nonce}`)
    .digest()
  let actual
  try {
    actual = Buffer.from(signature, 'base64url')
  } catch {
    return false
  }
  return actual.length === expected.length && timingSafeEqual(actual, expected)
}

function requestAuthorized(request) {
  const cookies = parseCookies(request.headers.cookie)
  return authTokenValid(cookies[AUTH_COOKIE])
}

function browserRequest(request, origin) {
  if (request.headers[AUTH_CLIENT_HEADER] === 'web') return true
  const userAgent = String(request.headers['user-agent'] || '')
  if (!/Mozilla|Electron|DeepSeek/i.test(userAgent)) return false
  const site = request.headers['sec-fetch-site']
  if (site === 'same-origin' || site === 'same-site') return true
  const header = request.headers.origin
  if (header && origin && (header === origin || header === `http://${request.headers.host}` || header === `https://${request.headers.host}`)) {
    return true
  }
  // Embedded desktop webviews often omit both Origin and Sec-Fetch-Site.
  return header === undefined && site === undefined
}

function readBody(request) {
  return new Promise((resolvePromise, reject) => {
    let body = ''
    let size = 0
    request.setEncoding('utf8')
    request.on('data', (chunk) => {
      size += Buffer.byteLength(chunk)
      if (size > MAX_BODY_BYTES) {
        reject(new Error('request body too large'))
        request.destroy()
        return
      }
      body += chunk
    })
    request.on('end', () => resolvePromise(body))
    request.on('error', reject)
  })
}

function number(value, fallback = null) {
  if (value === null || value === undefined || value === '') return fallback
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function hostMetrics(raw) {
  if (!raw) return null
  return {
    name: raw.name ?? null,
    key: raw.key ?? null,
    market: raw.market ?? null,
    tsr: number(raw.tsr),
    priceReturn: number(raw.price_return),
    epsCagr: number(raw.eps_cagr),
    bvpsCagr: number(raw.bvps_cagr),
    peChange: number(raw.pe_change),
    pbChange: number(raw.pb_change),
    dividend: number(raw.dividend_contribution),
    avgRoe: number(raw.avg_roe),
    currentPe: number(raw.current_pe),
    currentPb: number(raw.current_pb),
    currentDivYield: number(raw.current_div_yield),
    revenueCagr: number(raw.revenue_cagr),
    netIncomeCagr: number(raw.net_income_cagr),
    fcfCagr: number(raw.fcf_cagr),
    avgNetMargin: number(raw.avg_net_margin),
    avgPayout: number(raw.avg_payout),
    currentEps: number(raw.current_eps),
    basis: raw.basis ?? null,
    asOf: raw.as_of ?? null,
  }
}

function historySeries(history) {
  const markets = new Map((history?.market || []).map((point) => [point.year, point]))
  return (history?.years || []).map((year) => {
    const point = markets.get(year.year) || {}
    const comparable = history?.comparable_per_share?.[String(year.year)] || year
    return {
      year: year.year,
      periodEnd: year.period_end,
      revenue: number(year.revenue),
      netIncome: number(year.net_income),
      eps: number(comparable.eps),
      bvps: number(comparable.bvps),
      dps: number(comparable.dps),
      roe: number(year.roe),
      fcf: number(year.fcf),
      price: number(point.price),
      priceFin: number(point.price_fin),
      pe: number(point.pe),
      pb: number(point.pb),
      divYield: number(point.dividend_yield),
    }
  })
}

function hostCentral(raw) {
  if (!raw || !Array.isArray(raw.points)) return null
  const points = raw.points.map((point) => ({
    year: point.year,
    price: number(point.price),
    multiple: number(point.multiple),
    rollingMultiple: number(point.rolling_multiple),
    centralPrice: number(point.central_price),
    centralPriceFin: number(point.central_price_fin),
  }))
  const current = raw.current
    ? {
        year: raw.current.year ?? null,
        price: number(raw.current.price),
        multiple: number(raw.current.multiple),
        rollingMultiple: number(raw.current.rollingMultiple),
        centralPrice: number(raw.current.centralPrice),
        centralPriceFin: number(raw.current.centralPriceFin),
      }
    : null
  return {
    label: raw.label || null,
    points,
    current,
  }
}

function forecastSeries(bundle, key, financial) {
  const result = bundle?.valuations?.[key]
  if (!result) return []
  return (result.years || []).map((year) => ({
    year: year.year,
    revenue: number(year.revenue),
    netIncome: number(year.net_income),
    eps: number(year.eps),
    dps: number(year.dps),
    bvps: number(year.bvps),
    fcf: number(year.fcf),
    roe: financial ? number(year.roe) : null,
  }))
}

// Keep dated cash ledgers in the portable snapshot; the panel receives summaries.
function compactReit(value) {
  if (Array.isArray(value)) return value.map(compactReit)
  if (!value || typeof value !== 'object') return value
  if (Array.isArray(value.cash_inflows) && !value.cash_summary) {
    const rows = value.cash_inflows, totals = annualReitCash(value)
    value = {...value, cash_summary: {payments: rows.length, first_date: rows[0]?.date ?? null,
      last_date: rows.at(-1)?.date ?? null,
      distributions_per_unit: totals.reduce((sum, row) => sum + row.distributions_per_unit, 0),
      exit_per_unit: totals.reduce((sum, row) => sum + row.exit_per_unit, 0)}}
  }
  return Object.fromEntries(Object.entries(value)
    .filter(([key]) => !['cash_inflows', 'cash_flows'].includes(key))
    .map(([key, item]) => [key, compactReit(item)]))
}

function annualReitCash(path) {
  if (!Array.isArray(path?.cash_inflows)) return []
  const years = new Map()
  for (const row of path.cash_inflows) {
    const year = row.date.slice(0, 4)
    const total = years.get(year) || { year, distributions_per_unit: 0, exit_per_unit: 0 }
    total[['net_liquidation', 'fund_units_sale'].includes(row.kind) ? 'exit_per_unit' : 'distributions_per_unit'] += row.amount
    years.set(year, total)
  }
  return [...years.values()].sort((a, b) => a.year.localeCompare(b.year))
}

function coverageInfo(bundle) {
  const coverage = bundle?.coverage ?? bundle?.quality?.coverage ?? null
  const quality = bundle?.quality ?? (coverage && typeof coverage === 'object' ? coverage : null)
  const reference = quality?.reference === true || quality?.reference_basis === 'partial_holdings' || coverage?.reference === true ||
    bundle?.target?.company === 'G3B.SI' ||
    bundle?.reference === true || bundle?.etf_metrics?.reference === true ||
    bundle?.schema_version === 'reference-report-1' ||
    ['partial_holdings', 'official_nav', 'sti_distribution', 'group_shareholder_return',
      'lifecycle_distributions'].includes(bundle?.valuation_basis)
  return { quality, coverage, reference }
}

// Only accept thresholds attached to the same verified holdings and discount rates.
function holdingsThresholds(bundle, q, range) {
  const m = bundle.etf_metrics
  const calc = q?.evidence?.calculation
  const sources = q?.sources
  const roles = {low:'sensitivity', base:'buy', high:'sell'}
  const fresh = s => s?.sha256 && s.retrieved && s.stale === false && s.refresh_failed === false
  const components = Object.values(sources?.components ?? {})
  if (!range || q.grade !== 'B' || q.status !== 'qualified' || q.reference !== true ||
      q.reference_basis !== 'partial_holdings' || q.selected_route !== q.reference_basis ||
      bundle.valuation_basis !== q.reference_basis || bundle.target.price_currency !== 'CNY' ||
      bundle.target.company !== m?.fund_code + '.SS' || m.reference !== true || m.index_code ||
      bundle.model_failure?.length || !m.reference_note || m.zone !== 'unknown' ||
      !q.as_of || q.as_of !== q.evidence?.inputs?.book?.as_of || !q.evidence.policy || calc?.growth !== 0 ||
      !q.limitations?.length || !q.residual_treatment || !sources?.portfolio?.sha256 ||
      !fresh(sources.fees) || !fresh(sources.reports) || components.length !== 10 ||
      !components.every(c => fresh(c?.market) && fresh(c?.financial)) ||
      !(q.verified_weight > 0 && q.verified_weight <= q.coverage && q.coverage <= 1) ||
      calc?.coverage !== q.coverage || calc.verified_weight !== q.verified_weight ||
      calc.zero_weight !== 1 - q.verified_weight || calc.residual_contribution !== 0) return null
  const rows = {}
  let previous = 1
  for (const [key, role] of Object.entries(roles)) {
    const row = m.scenarios?.[key]
    if (row?.role !== role || !Number.isFinite(row.rate) || !(previous > row.rate && row.rate > 0) ||
        row.rate !== bundle.hurdles?.[role] || row.value_cny !== range[key] ||
        row.value_cny !== calc.scenarios?.[key]?.value_cny || row.value_cny !== m[role + '_price_reference'] ||
        row.coverage !== q.verified_weight || row.unpriced_weight !== calc.zero_weight ||
        row.residual_treatment !== q.residual_treatment) return null
    rows[key] = {role, rate:row.rate}
    previous = row.rate
  }
  return {rows, unpricedWeight:calc.zero_weight, note:m.reference_note}
}

function stiThresholds(bundle, q, range) {
  const {target, etf_metrics:m} = bundle
  const series = q?.evidence?.series
  const cash = m?.distribution
  const sources = q?.sources
  const dates = Object.keys(series?.distributions ?? {})
  const validSource = s => (s?.url || s?.source) && s.sha256 && s.retrieved && !s.stale && !s.refresh_failed
  const records = ['quote','index_quote','manager','yield_sheet']
  if (!series || !sources || !records.every(k => validSource(sources[k]) && isDeepStrictEqual(sources[k],series[k])) ||
      series.failure || series.request_code !== '^STI' || series.index_currency !== 'SGD' ||
      !series.manager.tracking_end || !series.yield_sheet.observed ||
      series.observed !== q.as_of || series.yield_sheet.index !== 'STI' ||
      dates.length !== 2 || Object.keys(series.payments ?? {}).length !== dates.length ||
      dates.some(d => !sources[d]?.source || !sources[d].reviewed || !isDeepStrictEqual(series.payments[d],sources[d]) ||
        sources[d].amount !== series.distributions[d] || !Number.isFinite(sources[d].amount) || !(sources[d].amount > 0))) return null

  if (!range || q?.grade !== 'B' || q.status !== 'qualified' || q.reference !== true ||
      q.reference_basis !== 'sti_distribution' || q.selected_route !== q.reference_basis ||
      bundle.valuation_basis !== q.reference_basis || bundle.model_failure?.length ||
      Object.keys(bundle.valuations ?? {}).length || Object.keys(bundle.workbench ?? {}).length ||
      target.company !== 'G3B.SI' || target.price_currency !== 'SGD' || target.financial_currency !== 'SGD' ||
      m?.reference !== true || !m.reference_note || m.zone !== 'unknown' || m.unit !== 'SGD/份' ||
      m.index_code !== 'STI' || series?.index_code !== 'STI' || series.unit !== m.unit ||
      sources?.index_quote?.symbol !== '^STI' || sources.quote?.symbol !== target.company ||
      ['target_price','distance','buy_price','sell_price'].some(k => k in m) ||
      !q.as_of || q.as_of !== target.current_price_date || q.as_of !== sources.quote.observed ||
      !(target.current_price > 0) || target.current_price !== sources.quote.price ||
      !q.evidence.policy || !q.limitations?.length || m.missing_indicators?.join('/') !== 'PE/PB/EPS' ||
      !isDeepStrictEqual(cash,q.evidence.calculation) ||
      cash?.growth !== 0 || cash.ttm_sgd !== series.ttm || cash.ttm_sgd !== dates.reduce((a,d) => a+sources[d].amount,0) ||
      cash.net_sgd !== Math.min(cash.ttm_sgd,cash.cap_sgd) ||
      !['ttm_sgd','drag','cap_sgd','net_sgd'].every(k => Number.isFinite(cash[k]) && cash[k] > 0)) return null
  const rows = {}
  let previous = 1
  for (const [key,role] of Object.entries({low:'sensitivity',base:'buy',high:'sell'})) {
    const row = m.scenarios?.[key]
    if (row?.role !== role || !(previous > row.rate && row.rate > 0) || row.rate !== bundle.hurdles?.[role] ||
        row.value_sgd !== range[key] || row.value_sgd !== m[role+'_price_reference'] ||
        row.value_sgd !== cash.net_sgd / row.rate) return null
    rows[key] = {role, rate:row.rate}
    previous = row.rate
  }
  return {rows, cash, note:m.reference_note, indicators:m.missing_indicators}
}

function lifecycleThresholds(bundle, q, range) {
  const {inputs:i, target, caveats, as_of:day} = bundle
  if (!range || bundle.code !== '508091' || target.company !== bundle.code || bundle.unit !== 'CNY/份' ||
      bundle.schema_version !== 'reference-report-1' || bundle.valuation_basis !== 'lifecycle_distributions' ||
      q.selected_route !== bundle.valuation_basis || q.grade !== 'B' || q.status !== 'reference' ||
      bundle.status !== q.status || q.as_of !== day || !q.policy || !q.limitations?.length ||
      !bundle.reference_note || bundle.zone !== 'unknown' || Object.keys(bundle.valuations ?? {}).length ||
      !Array.isArray(caveats) || typeof q.policy !== 'string' || !q.reference_basis ||
      ['target_price','distance','five_year','workbench'].some(k => k in bundle)) return null
  const source = i?.quote_source
  const backup = i?.quote_status === 'fallback_yahoo_observed_quote_not_trade_validation'
  const receipts = caveats.filter(c => c.code === 'A08')
  const verified = (record, observed) => record?.sha256 && !record.stale && !record.refresh_failed &&
    q.sources?.some(s => s.url === (record.url || record.source_url) && s.sha256 === record.sha256 && s.observed === observed)
  const age = Date.parse(day) - Date.parse(i?.quote_date?.slice(0,10))
  if (!source?.sha256 || !source.url?.includes('508091') || source.stale || source.refresh_failed ||
      !verified(source,i.quote_date.slice(0,10)) ||
      i.quote_use !== 'distribution_rates_only' || !(i.quote > 0) || i.quote !== target.current_price ||
      i.quote_date !== target.current_price_date || !(age >= 0 && age <= 4*86400000) ||
      caveats.some(c => c.code === 'A01' && (c.action !== 'reject_cache' || c.status !== 'rejected' ||
        !c.reason || !c.source || !c.as_of || c.replacement_input))) return null
  if (backup) {
    const [a] = receipts
    if (source.provider !== 'yahoo' || receipts.length !== 1 || a.action !== 'use_backup_quote' || !a.reason ||
        ('status' in a && a.status !== 'substituted') || ('trigger' in a && a.trigger !== 'primary_unavailable') ||
        a.source !== source.url || a.as_of !== i.quote_date || Number(a.replacement_input?.price) !== i.quote ||
        !isDeepStrictEqual(a.replacement_input,{...source,price:a.replacement_input.price,timestamp:i.quote_date})) return null
  } else if (receipts.length || source.provider !== 'eastmoney' || i.quote_status !== 'observed_quote_not_trade_validation') return null

  const flows = i.cash_flows
  const bridge = i.cash_basis?.adjustments
  if (bridge?.length !== 4 || bridge.some(r => !verified(r.source,r.end) || !r.adjustment_items?.length ||
      r.adjustment_coverage?.unclassified_rows !== r.adjustment_items.filter(x => x.unclassified_adjustment).length) ||
      bridge.reduce((n,r) => n+r.adjustment_coverage.unclassified_rows,0) !== i.unclassified_rows ||
      i.payment_schedule !== 'quarter_end') return null
  const annual = bridge.reduce((sum,r) => sum + r.adjusted/r.shares,0)
  if (!(annual > 0 && [i.cash_basis.adjusted_annual_per_unit, i.cash_basis.effective_annual_per_unit,
      i.income?.recurring_annual_reference?.per_unit].every(v => Math.abs(v-annual) < 1e-9))) return null
  if (!flows?.length || flows.at(-1).date !== i.horizon || i.projects?.length !== 2 ||
      i.projects.some(p => !(p.weight > 0 && p.weight < 1) || p.weight_basis !== 'rentable_area_sqm' ||
        !verified(p.source,p.source?.observed)) || Math.abs(i.projects[0].weight+i.projects[1].weight-1) > 1e-9 ||
      !i.projects.some(p => p.rights_end === i.horizon) || i.projects.some(p => !(p.rights_end > day && p.rights_end <= i.horizon)) ||
      flows.some(f => f.kind !== 'forecast_distribution' || !(f.amount > 0) || !(f.date > day && f.date <= i.horizon)) ||
      i.growth !== 0 || i.payout !== .9 || i.terminal !== 0 || i.retained_recovery !== 0 || i.residual !== 0 ||
      i.fees !== 0 || i.fees_verified !== false || i.liquidation_cost_verified !== false ||
      i.adjustment_treatment !== 'original_bridge_net' || !Number.isInteger(i.unclassified_rows)) return null
  for (const key of ['historical_paid','annual_available','forward_12m']) {
    const d = i.income?.[key]
    if (!(d?.per_unit > 0 && d.rate > 0 && Math.abs(d.rate*i.quote-d.per_unit) < 1e-9)) return null
  }
  const rows = {}
  let previous = 1
  for (const [key,role] of Object.entries({low:'sensitivity',base:'buy',high:'sell'})) {
    const {rate,price,role:actual} = bundle.scenarios[key]
    if (actual !== role || !(previous > rate && rate > 0) || price !== bundle[role+'_price_reference']) return null
    const pv = flows.reduce((v,f) => v + f.amount / (1+rate)**((Date.parse(f.date)-Date.parse(day))/31536000000),0)
    if (!Number.isFinite(pv) || Math.abs(pv-price) > 1e-9) return null
    rows[key] = {role, rate}
    previous = rate
  }
  return {rows, note:bundle.reference_note, lifecycle:{horizon:i.horizon, count:flows.length,
    unclassified:i.unclassified_rows, annual, backup, source:source.url}}
}

// Never merge legacy valuations, workbench recipes or trading signals into this projection.
function rangeSummary(bundle, info) {
  const {quality, reference} = info
  const target = bundle.target ?? {}
  const currency = target.price_currency ?? bundle.currency
  const scenarios = bundle.scenarios ?? bundle.etf_metrics?.scenarios ?? bundle.model?.scenarios
  const values = ['low', 'base', 'high'].map(key => {
    const row = scenarios?.[key]
    return row?.price ?? row?.[`value_${currency?.toLowerCase()}`] ?? (currency === 'CNY' ? row?.nav_cny : null)
  })
  const [low, base, high] = values
  const valid = ['A', 'B'].includes(quality?.grade) && !quality.missing?.length &&
    (quality.status == null || ['qualified', 'reference'].includes(quality.status)) &&
    (!reference || quality.reference === true) && values.every(x => Number.isFinite(x) && x > 0) &&
    low <= base && base <= high && currency && (!bundle.unit || bundle.unit.startsWith(currency + '/'))
  const range = valid ? {low, base, high} : null
  let thresholds = null
  if ((bundle.valuation_basis === 'lifecycle_distributions' || bundle.code === '508091') &&
      (bundle.reference_note || bundle.scenarios?.base?.role || bundle.inputs?.quote_use ||
       Object.keys(bundle).some(k => k.endsWith('_price_reference')))) {
    thresholds = lifecycleThresholds(bundle, quality, range)
    if (!thresholds) return {...info, rangeOnly:true, referenceRange:null, zone:'unknown', invalidThresholds:true}
  }
  const metrics = bundle.etf_metrics
  const sti = target.company === 'G3B.SI' || bundle.valuation_basis === 'sti_distribution'
  if (reference && (sti || quality?.reference_basis === 'partial_holdings' || bundle.valuation_basis === 'partial_holdings') &&
      (metrics?.index_code || metrics?.reference_note || metrics?.scenarios?.base?.role ||
       Object.keys(metrics ?? {}).some(k => k.endsWith('_price_reference')))) {
    thresholds = sti ? stiThresholds(bundle, quality, range) : holdingsThresholds(bundle, quality, range)
    if (!thresholds) return {...info, rangeOnly:true, referenceRange:null, zone:'unknown', invalidThresholds:true}
  }
  return {
    ...(thresholds ? {referenceThresholds: thresholds} : {}),
    ...info, rangeOnly: true, referenceRange: reference ? range : null, scenarioRange: reference ? null : range,
    symbol: target.company ?? bundle.code, name: target.name ?? bundle.name,
    currency, priceCurrency: currency, unit: bundle.unit ?? (currency ? `${currency}/份` : ''),
    asOf: target.current_price_date ?? quality?.evidence?.inputs?.quote?.observed ?? null,
    currentPrice: number(target.current_price ?? bundle.price),
    valuationBasis: bundle.valuation_basis, caveats: bundle.caveats ?? [],
    buyPrice: null, sellPrice: null, sensitivityPrice: null, buyPriceCny: null, sellPriceCny: null,
    zone: 'unknown', distance: null, distanceKind: 'unknown', scenarios: [],
  }
}

// Normal B funds keep their own scenario values. Only CICT needs a separate fixed-base grid.
function qualifiedFund(bundle, info) {
  const summary = rangeSummary(bundle, info)
  const q = info.quality
  const {inputs:i, calculation:c, unit, policy} = q.evidence
  const b = i.book
  const etf = bundle.valuation_basis === 'etf_holdings'
  const {scenarioRange:values, currentPrice, asOf} = summary
  const positive = v => Number.isFinite(v) && v > 0
  const near = (a,b) => Number.isFinite(a) && Number.isFinite(b) && Math.abs(a-b) < 1e-9
  const fresh = s => s?.url && s.sha256 && s.retrieved && s.stale === false && s.refresh_failed === false
  const age = Date.parse((i.checked || i.checked_at)?.slice(0,10)) - Date.parse(asOf?.slice(0,10))
  if (!values || info.reference || q.reference_basis || q.status !== 'qualified' || q.grade !== 'B' ||
      q.selected_route !== bundle.valuation_basis || !policy || !positive(currentPrice) || !(age >= 0 && age <= 4*86400000) ||
      Object.keys(bundle.valuations ?? {}).length || bundle.model_failure?.length) return null
  const rows = []
  const roles = ['sensitivity','buy','sell']
  let previous = 1
  for (const [n,key] of ['low','base','high'].entries()) {
    const role = roles[n]
    const rate = etf ? bundle.hurdles[role] : bundle.discount_rates[n]
    if (!positive(rate) || rate >= previous) return null
    rows.push({key, role, rate, value:values[key]})
    previous = rate
  }
  if (etf) {
    const m = bundle.etf_metrics
    if (bundle.target.company !== '520650.SS' || m.fund_code !== '520650' || m.reference_note || m.index_code ||
        b.symbol !== bundle.target.company || unit !== 'CNY/份' || b.unit !== unit || summary.currency !== 'CNY' ||
        !b.sha256 || !b.as_of || !(b.history?.years > 0 && b.history.years < 7) ||
        b.currency !== 'HKD' || !b.fx?.sha256 || b.fx.date !== b.as_of || b.fx.currency !== 'HKD' ||
        !positive(b.fx.cny_per_100) || i.errors.length || !fresh(i.fees) || !fresh(i.reports) ||
        i.components.length !== 10 || i.components.some(x => !fresh(x.market) || !fresh(x.financial)) ||
        !(c.coverage >= b.threshold && b.threshold === .7 && c.coverage <= 1) || c.verified.length !== 10 ||
        !near(c.coverage,c.verified_weight) || !near(c.residual,1-c.coverage) || c.residual_contribution !== 0 ||
        !near(c.coverage,c.verified.reduce((sum,x) => sum+x.weight,0)) || c.growth !== 0 ||
        !near(c.earnings_cny,c.verified.reduce((sum,x) => sum+x.contribution,0)) ||
        !positive(i.management) || !positive(i.custody) || !near(c.annual_fee_cny,b.nav*(i.management+i.custody)) ||
        !isDeepStrictEqual(m.scenarios,c.scenarios) || rows.some(({key,rate,value}) =>
          m.scenarios[key].rate !== rate || m.scenarios[key].value_cny !== value ||
          !near(value*rate,c.earnings_cny-c.annual_fee_cny))) return null
    summary.coverage = c.coverage
    summary.buyPriceCny = values.base
    summary.sellPriceCny = values.high
    summary.holdings = {date:b.as_of, years:b.history.years, residual:c.residual, fx:b.fx.cny_per_100,
      management:i.management, custody:i.custody, fee:c.annual_fee_cny}
  } else {
    const {model, price} = bundle
    const {group, latest, risk} = b
    const base = model.scenarios.base
    if (bundle.code !== 'C38U.SI' || bundle.exchange !== 'SGX' || bundle.currency !== 'SGD' || bundle.status !== 'ok' ||
        unit !== 'SGD/trust_unit' || b.currency !== 'SGD' || b.unit !== 'trust_unit' || i.quote.counter !== 'C38U' ||
        i.quote.currency !== 'SGD' || i.quote.unit !== b.unit || i.quote.price !== price || i.failure ||
        ['exchange','quote','distributions','notices'].some(k => !fresh(i.sources[k])) ||
        model.horizon_years !== 3 || model.growth !== 0 || !positive(group.nav_sgd) || !group.as_of ||
        !latest.as_of || !risk.as_of || !near(group.nav_sgd,Math.round(group.nav*100000/group.issued)/100) ||
        !positive(group.ex_distribution_sgd) || !near(model.exit_anchor,group.ex_distribution_sgd*group.issued/latest.issued) ||
        !(risk.icr >= risk.stressed_icr && risk.stressed_icr > 1) || !positive(model.loss_100bp)) return null
    const pv = (s,r) => [1,2,3].reduce((sum,y) => sum+s.dpu/(1+r)**y,0) + s.exit_sgd/(1+r)**3
    for (const [n,row] of rows.entries()) {
      const s = model.scenarios[row.key]
      if (s.discount !== row.rate || s.rate_shock_bp !== [100,50,0][n] || s.net_exit_ratio !== [.8,.9,1][n] ||
          !positive(s.dpu) || !near(s.dpu,model.annual_dpu-model.loss_100bp*s.rate_shock_bp/100) ||
          !near(s.distribution_yield,s.dpu/price) || !near(s.exit_sgd,model.exit_anchor*s.net_exit_ratio) ||
          !near(s.value_sgd,row.value) || !near(row.value,pv(s,row.rate))) return null
      Object.assign(row,{shock:s.rate_shock_bp, exit:s.net_exit_ratio, yield:s.distribution_yield,
        threshold:row.key === 'base' ? base.value_sgd : pv(base,row.rate)})
    }
    summary.trust = {date:group.as_of, unitsDate:latest.as_of, riskDate:risk.as_of,
      nav:group.nav_sgd, exNav:group.ex_distribution_sgd, anchor:model.exit_anchor,
      dpu:base.dpu, icr:risk.icr, stressed:risk.stressed_icr}
  }
  const [sensitivityPrice,buyPrice,sellPrice] = rows.map(r => etf ? r.value : r.threshold)
  return {...summary, rangeOnly:false, fundThresholds:rows, sensitivityPrice, buyPrice, sellPrice,
    hurdles:Object.fromEntries(rows.map(r => [r.role,r.rate]))}
}

function sgReitReport(bundle) {
  return bundle?.valuation_basis === 'sg_reit_dpu_nav' ||
    (bundle?.instrument_type === 'reit' && bundle.exchange === 'SGX' && bundle.valuation_basis === 'unavailable')
}

function goldSummary(bundle, info) {
  const {quality:q, target:t, etf_metrics:m, valuation_basis:basis} = bundle
  const invalid = {invalidGold:true}
  if (t?.company !== '518660.SS' || t.price_currency !== 'CNY' || t.financial_currency !== 'CNY' ||
      q?.valuation_status !== 'not_valued' || bundle.valuation_status !== q.valuation_status ||
      Object.keys(bundle.valuations ?? {}).length || bundle.scenarios || bundle.model?.scenarios ||
      ['zone','distance','target_price','reference_note'].some(k => k in bundle)) return invalid
  const summary = {...rangeSummary(bundle,info), valuation_status:q.valuation_status,
    referenceRange:null, scenarioRange:null, goldNav:null}
  if (q.grade === 'C' && basis === 'unavailable' && !m?.scenarios) return summary
  const {inputs:i, calculation:c, comparison} = q.evidence
  const archive = basis === 'commodity_nav'
  const day = t.current_price_date
  const near = (a,b) => Number.isFinite(a) && Number.isFinite(b) && Math.abs(a-b)<1e-10
  if (q.grade !== 'B' || q.status !== 'qualified' || q.missing?.length || q.selected_route !== basis ||
      !day || day !== i.date || day !== i.gold.date || t.current_price !== i.price || !(i.price>0) ||
      i.gold.contract !== 'Au99.99' || i.gold.unit !== 'CNY/g' || !(i.gold.close>0) ||
      Object.keys(m.scenarios).length !== 3 || Object.keys(m).length !== 2) return invalid
  if (archive) {
    if (m.fund_code !== '518660' || !near(comparison.disclosed_nav,Number(i.nav_history[day]))) return invalid
  } else {
    const nav = i.official
    if (basis !== 'official_nav' || q.reference_basis !== basis || q.reference !== true || m.reference !== true ||
        q.as_of !== day || nav.date !== day || nav.code !== '518660' || nav.field !== 'unitNetValue' ||
        nav.currency !== '156' || nav.value !== c.disclosed_nav || c.gold_cny_g !== i.gold.close ||
        !near(c.premium,i.price/nav.value-1) || !q.limitations.includes('不估值，仅净值参考') ||
        ['identity','quote_source','nav_source','gold_source'].some(k => !i[k]?.sha256 || !i[k].url ||
          !i[k].retrieved || i[k].stale || i[k].refresh_failed || !isDeepStrictEqual(i[k],q.sources[k]))) return invalid
  }
  const rows = ['low','base','high'].map(k => m.scenarios[k])
  for (const [n,r] of rows.entries()) {
    const factor = [.95,1,1.05][n]
    const value = archive ? (i.portfolio.net_assets+(factor-1)*i.portfolio.gold_value)/i.portfolio.shares
      : c.disclosed_nav*factor
    if (Object.keys(r).length !== 3 || !(r.nav_cny>0) || !near(r.nav_cny,value) ||
        !near(r.gold_cny_g,i.gold.close*factor) || !near(r.premium,i.price/value-1)) return invalid
  }
  return {...summary, goldNav:{rows,archive}}
}

function summarize(bundle) {
  const info = coverageInfo(bundle)
  if (bundle.target?.company === '518660.SS' || bundle.valuation_basis === 'official_nav') return goldSummary(bundle,info)
  const normalFund = (bundle.valuation_basis === 'etf_holdings' && bundle.target?.company === '520650.SS') ||
    (bundle.valuation_basis === 'sg_reit_dpu_nav' && bundle.code === 'C38U.SI')
  if (normalFund && info.quality?.grade === 'B' && (info.quality.evidence || info.quality.status ||
      bundle.hurdles || bundle.discount_rates)) {
    return qualifiedFund(bundle,info) ?? {invalidFund:true}
  }
  if (info.reference || sgReitReport(bundle) || bundle?.valuation_basis === 'etf_holdings') {
    return rangeSummary(bundle, info)
  }
  if (bundle?.instrument_type === 'reit') {
    const hurdles = bundle.hurdles
    if (!hurdles || !['buy', 'sell', 'sensitivity'].every(role =>
      typeof hurdles[role] === 'number' && Number.isFinite(hurdles[role]) && hurdles[role] > 0 && hurdles[role] < 1)) {
      throw new Error('REIT 引擎结果缺少有效门槛配置，请重新计算')
    }
    const frozen = bundle.workbench?.recipe?.snapshot?.data?.reit_data || {}
    return { ...info, caveats: bundle.caveats || [], instrumentType: 'reit', symbol: bundle.code, name: bundle.fund.name,
      market: bundle.fund.exchange, sector: 'reit', valuationBasis: 'reit',
      currentPrice: bundle.price, priceCurrency: 'CNY', currency: 'CNY', asOf: bundle.as_of,
      buyPrice: bundle.lifecycle?.hurdle_prices?.[String(hurdles.buy)]?.price ?? null,
      hurdles, hurdleNote: bundle.hurdle_note, zone: 'unknown', peers: [],
      reit: { status: bundle.status, code: bundle.error_code, errorCode: bundle.error_code,
        message: bundle.message, dataErrors: bundle.data_errors || [], income: bundle.income,
        lifecycle: compactReit(bundle.lifecycle), fiveYear: compactReit(bundle.five_year),
        termScenarios: compactReit(bundle.term_scenarios), residualSensitivity: compactReit(bundle.residual_sensitivity),
        residual: bundle.residual, growthEstimate: compactReit(bundle.growth_estimate),
        growthSource: bundle.growth_source, growthSampleSize: bundle.growth_sample_size,
        assumptions: bundle.assumptions, gaps: bundle.gaps || [], cashBasis: bundle.cash_basis,
        sensitivity: compactReit(bundle.sensitivity), hurdleNote: bundle.hurdle_note,
        distributions: bundle.distributions ?? frozen.distributions ?? [], periods: frozen.periods || [],
        sources: bundle.input_sources || [], breakpoints: bundle.breakpoints || [],
        annualCash: { lifecycle: annualReitCash(bundle.lifecycle), fiveYear: annualReitCash(bundle.five_year) },
        refusal: bundle.refusal, fund: bundle.fund, rights: bundle.rights } }
  }
  const target = bundle?.target ?? {}
  const base = bundle?.valuations?.base ?? {}
  const sourceNotes = target.source_notes && typeof target.source_notes === 'object'
    ? target.source_notes : {}
  const sourceText = key => {
    const value = sourceNotes[key]
    if (typeof value !== 'string' || !value.trim() || value.trim() === '未知') return null
    return value.trim()
  }
  const ttmFields = {
    periodEnd: sourceText('ttm_period_end'),
    noticeDate: sourceText('ttm_notice_date'),
    updateDate: sourceText('ttm_update_date'),
    basis: sourceText('ttm_basis'),
    components: sourceText('ttm_components'),
    pointInTimeWarning: sourceText('ttm_point_in_time_warning'),
  }
  const ttmProvenance = Object.values(ttmFields).some(value => value !== null) ? ttmFields : null
  const modes = ['index_pe', 'index_pb', 'index_ddm', 'perpetual', 'equity_reinvestment', 'finite_explicit_zero', 'exhaustible', 'coal_finite', 'nuclear_lifecycle']
  const basisLabels = { fcff: 'FCFF 代理', fcfe: 'FCFE 代理', dps: 'DPS' }
  const validTerminal = bundle?.valuation_basis !== 'unavailable' &&
    modes.includes(base.terminal_mode) && Object.hasOwn(basisLabels, base.cash_flow_basis) &&
    (base.terminal_mode !== 'nuclear_lifecycle' || base.cash_flow_basis === 'fcfe') &&
    (base.terminal_mode !== 'finite_explicit_zero' || base.cash_flow_basis === 'dps')
  const mode = validTerminal ? base.terminal_mode : null
  const basis = validTerminal ? base.cash_flow_basis : null
  const model = bundle?.workbench?.recipe?.model_id ?? bundle?.driver_model?.profile
  const fixedDividends = model === 'insurance_sotp' && mode === 'perpetual' && basis === 'dps' && base.perpetual_growth === 0
  let terminalBasis = null
  if (mode?.startsWith('index_') && model === mode && bundle.valuation_basis === 'etf_index') {
    terminalBasis = bundle.workbench.model.name
  } else if (model === 'holding' && mode === 'perpetual' && basis === 'fcfe') {
    terminalBasis = '控股净现金仅在期初计入一次，剩余持股回款按情景增速延续'
  } else if (mode === 'nuclear_lifecycle' && basis === 'fcfe') {
    terminalBasis = '核电投产表 · 有限期股东现金流（含融资估算）'
  } else if (mode === 'coal_finite') {
    terminalBasis = bundle?.driver_model?.profile === 'mineral_mining'
      ? `${basisLabels[basis]} 分矿种有限储量 DCF（含其他业务约定尾值）`
      : `${basisLabels[basis]} 煤炭有限储量 DCF（含非煤约定尾值）`
  } else if (mode === 'exhaustible') {
    terminalBasis = `${basisLabels[basis]} 有限储量 DCF`
  } else if (mode === 'finite_explicit_zero') {
    terminalBasis = '显式期 30 年、终值 0、期后账面不计；只计期内股息现值'
  } else if (fixedDividends) {
    terminalBasis = '固定派息现值（末年每股分配持平）'
  } else if (mode === 'perpetual' || mode === 'equity_reinvestment') {
    const growth = typeof base.perpetual_growth === 'number' && Number.isFinite(base.perpetual_growth)
      ? `g=${base.perpetual_growth * 100}%` : 'g 未提供'
    terminalBasis = `${basisLabels[basis]} 永续 DCF（${growth}）`
  }
  const hurdles = bundle?.hurdles ?? {}
  const current = number(base.current_price ?? target.current_price)
  const financial = bundle?.assumptions?.sector === 'financial'
  const referenceOnly = ['statement_proxy', 'core_estimate'].includes(bundle.valuation_basis) ||
    ['statement_proxy', 'core_estimate'].includes(info.quality?.selected_route)
  const zone = !fixedDividends && !referenceOnly && ['buy', 'hold', 'sell'].includes(base.zone) ? base.zone : 'unknown'
  const distance = fixedDividends || referenceOnly ? null : number(base.distance)
  const distanceKind = !fixedDividends && !referenceOnly && ['drop', 'margin'].includes(base.distance_kind)
    ? base.distance_kind
    : 'unknown'
  const scenarios = ['low', 'base', 'high']
    .map((key) => {
      const result = bundle?.valuations?.[key]
      if (!result) return null
      return {
        key,
        label: result.label,
        buyPrice: number(result.buy_price_quote),
        sellPrice: number(result.sell_price_quote),
        sensitivityPrice: number(result.sensitivity_price_quote),
        irr: number(result.current_irr),
        impliedDiscountRate: number(result.implied_discount_rate ?? result.current_irr),
      }
    })
    .filter(Boolean)
  const targetMetrics = hostMetrics(bundle?.target_metrics)
  const peerMetrics = Array.isArray(bundle?.peer_metrics)
    ? bundle.peer_metrics.map(hostMetrics).filter(Boolean)
    : []
  const cacheEntries = Array.isArray(bundle?.cache_manifest)
    ? bundle.cache_manifest
    : []
  const staleEntries = cacheEntries.filter((entry) => entry?.stale)
  const refreshFailed = cacheEntries.some((entry) => entry?.refresh_failed)
  const oldestAge = cacheEntries.reduce((oldest, entry) => {
    const age = number(entry?.age_seconds)
    return age === null ? oldest : Math.max(oldest, age)
  }, 0)
  return {
    caveats: bundle?.caveats || [],
    ...info,
    schemaVersion: bundle?.schema_version ?? null,
    engineVersion: bundle?.engine_version ?? null,
    finiteDistributions: mode === 'coal_finite' && basis === 'dps',
    fixedDividends,
    referenceOnly,
    generatedAt: bundle?.generated_at ?? null,
    symbol: target.company ?? null,
    name: target.name ?? null,
    asOf: target.current_price_date ?? null,
    currency: target.financial_currency ?? null,
    priceCurrency: target.price_currency ?? null,
    sector: bundle?.assumptions?.sector ?? null,
    currentPrice: current,
    currentPriceFin: number(target.current_price_fin),
    currentPriceCny: number(bundle?.current_price_cny),
    buyPriceCny: number(base.hurdle_prices_cny?.[hurdles?.buy]),
    sellPriceCny: number(base.hurdle_prices_cny?.[hurdles?.sell]),
    fxSource: sourceText('fx'),
    hurdles,
    forecastYears: bundle?.forecast_years ?? null,
    buyPrice: number(base.buy_price_quote),
    sellPrice: number(base.sell_price_quote),
    sensitivityPrice: number(base.sensitivity_price_quote),
    currentIrr: number(base.current_irr),
    impliedDiscountRate: number(base.implied_discount_rate ?? base.current_irr),
    zone,
    distance,
    distanceKind,
    scenarios,
    peers: (bundle?.peers || []).map((peer) => peer.name).filter(Boolean),
    peerMetrics,
    targetMetrics,
    history: historySeries(target),
    forecast: {
      low: forecastSeries(bundle, 'low', financial),
      base: forecastSeries(bundle, 'base', financial),
      high: forecastSeries(bundle, 'high', financial),
    },
    central: hostCentral(bundle?.central),
    assumptions: bundle?.assumptions?.base ?? {},
    rationale: bundle?.assumptions?.rationale ?? {},
    fixed: bundle?.assumptions?.fixed ?? {},
    diagnostics: bundle?.diagnostics ?? {},
    ttmProvenance,
    charts: bundle?.charts ?? null,
    industry: bundle?.industry ?? null,
    driverModel: bundle?.driver_model
      ? {
          profile: bundle.driver_model.profile,
          reverseDcf: bundle.driver_model.reverse_dcf || {},
          ...(bundle.driver_model.profile === 'tech_cycle' ? {
            techImpliedGrowth: bundle.tech_implied_growth || {}, priceRange: bundle.price_range || {},
            growthGuard: bundle.driver_model.growth_guard || {},
          } : {}),
          profileLabel: bundle.driver_model.profile_label,
          status: bundle.driver_model.status,
          lookbackYears: bundle.driver_model.lookback_years,
          overrides: bundle.driver_model.overrides,
          history: bundle.driver_model.history,
          scenarios: bundle.driver_model.scenarios,
          bridges: Object.fromEntries(
            Object.entries(bundle.driver_model.projections || {}).map(
              ([key, projection]) => [key, projection.bridge || {}],
            ),
          ),
          dcfPaths: bundle.driver_model.dcf_paths || {},
          trajectories: Object.fromEntries(
            Object.entries(bundle.driver_model.projections || {}).map(
              ([key, projection]) => {
                return [
                  key,
                  {
                    terminalMultiple: 0,
                    points: (projection.years || []).map((row) => ({
                      year: row.year,
                      eps: row.eps,
                      bvps: row.bvps,
                      fairValue: null,
                    })),
                  },
                ]
              },
            ),
          ),
          warnings: bundle.driver_model.warnings,
        }
      : null,
    crossCheck: bundle?.cross_check ?? null,
    valuationBasis: bundle?.valuation_basis ?? 'model',
    etf: bundle?.etf_metrics ?? null,
    events: bundle?.events ?? {},
    trajectories: bundle?.trajectories ?? null,
    cache: {
      entries: cacheEntries.length,
      stale: staleEntries.length,
      refreshFailed,
      oldestAgeSeconds: cacheEntries.length ? Math.round(oldestAge) : null,
    },
    implied: {
      growth: number(base.implied_growth),
      roe: number(base.implied_roe),
      exitMultiple: null,
    },
    horizonSensitivity: mode === 'finite_explicit_zero' ? base.horizon_sensitivity ?? null : null,
    terminalBasis,
    cashFlowBasis: basis,
    terminalMode: mode,
    warnings: base.warnings ?? [],
  }
}

function readableError(stderr, fallback) {
  const lines = String(stderr || '')
    .replace(/\x1b\[[0-9;]*m/g, '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  const preferred =
    [...lines].reverse().find((line) => /^ERROR:/i.test(line)) ||
    [...lines].reverse().find((line) => /(无法识别|未找到|没有找到|缺失|不支持|请检查)/.test(line)) ||
    lines[lines.length - 1]
  if (!preferred) return fallback
  return preferred.replace(/^ERROR:\s*/i, '').slice(0, 500)
}

function outputError(error, code = 'bundle_invalid') {
  return {ok: false, status: 'error', error: code, code,
    message: `引擎输出不兼容或缺少字段，请重启 DSH 后重试：${String(error?.message || error)}`}
}

function engineResponse(bundle, markdown) {
  const object = value => value && typeof value === 'object' && !Array.isArray(value)
  try {
    if (!object(bundle)) throw Error('bundle')
    if (object(bundle.options)) {
      const o = bundle.options
      const valid = o.operation === 'protect'
        ? ['510300','588000'].includes(o.symbol) && ['quote','history'].includes(o.mode) &&
          object(o.params) && Array.isArray(o.rows) && o.rows.length>0 && o.rows.every(r=>object(r) &&
          (o.mode==='quote'?Number.isInteger(r.tested):Array.isArray(r.trades)&&Array.isArray(r.phases)))
        : o.operation === 'roll'
        ? ['510300','588000'].includes(o.symbol) && Array.isArray(o.rows) && o.rows.length>0 &&
          o.rows.every(x=>object(x) && Array.isArray(x.ledger) && (x.gaps>0 ||
            [x.mechanical,x.gated,x.screened].every(m=>object(m)&&Number.isFinite(m.gain)&&Number.isFinite(m.dd))))
        : o.operation === 'value'
        ? ['510300','588000'].includes(o.symbol) && o.summary && o.end && Array.isArray(o.priced) &&
          o.model==='option-trade/3' && o.priced.every(x=>object(x) && (['bear_call','bull_call'].includes(x.strategy) || (Array.isArray(x.scenarios) && Number.isFinite(x.overlay) && x.shares===10000)) && Number.isFinite(x.annual_return) &&
            Number.isFinite(x.holding_return) && x.peak>0 && object(x.method_annual) && object(x.method_required)) && object(o.methods) && object(o.policy) && (o.status === 'ok' ? object(o.candidate) && o.candidate.funded &&
            Number.isFinite(o.candidate.edge) && o.candidate.edge >= 0 : o.candidate === null)
        : ['510300','510500','159915'].includes(o.symbol) && ['chain','screen','backtest'].includes(o.operation)
      if (!valid ||
          !['incomplete','ok','no_solution'].includes(o.status) || !Array.isArray(o.notes) ||
          !Array.isArray(o.gaps) || !markdown || (o.status === 'incomplete') !== Boolean(o.gaps.length) ||
          !Array.isArray(o.operation === 'backtest' ? o.curve : ['roll','protect'].includes(o.operation) ? o.rows : o.chain)) throw Error('期权结果不完整')
      return {ok:true, options:o, report:markdown}
    }
    if (object(bundle.portfolio) && Array.isArray(bundle.portfolio.positions) && bundle.portfolio.current)
      return {ok:true, portfolio:bundle.portfolio, report:markdown}
    if (bundle.ok === false && bundle.code && bundle.message) return bundle
    if (bundle.defaults) {
      if (!object(bundle.defaults.recipe)) throw Error('defaults.recipe')
    } else if (coverageInfo(bundle).reference) {
      if (!object(bundle.target) || !bundle.target.company) throw Error('reference identity')
    } else if (sgReitReport(bundle)) {
      if (bundle.instrument_type !== 'reit' || !bundle.code || !bundle.name || !bundle.quality) throw Error('SG REIT identity')
    } else if (bundle.instrument_type === 'reit') {
      for (const key of ['fund', 'rights', 'income', 'lifecycle', 'five_year', 'residual_sensitivity']) {
        if (!object(bundle[key])) throw Error(`REIT ${key}`)
      }
      if (!bundle.fund.name || !bundle.code || typeof bundle.status !== 'string') throw Error('REIT identity/status')
    } else if (!object(bundle.target) || typeof bundle.target.company !== 'string' || !bundle.target.company || !object(bundle.valuations) ||
               (bundle.instrument_type && !['stock', 'etf'].includes(bundle.instrument_type))) {
      throw Error('unknown bundle schema')
    }
    const summary = bundle.defaults ? null : summarize(bundle)
    if (summary?.invalidGold) return outputError('黄金不估值标记或净值参考数据冲突，已暂停展示。')
    if (summary?.invalidFund) return outputError('基金估值与门槛依据不一致，已暂停展示。')
    if (summary?.invalidThresholds) return outputError('基金参考门槛与证据不一致，已暂停展示。')
    return {ok: true, summary, position:bundle.position ?? null, positionReason:bundle.position_reason,
      workbench: summary?.rangeOnly || summary?.fundThresholds ? null : bundle.defaults || bundle.workbench || null, report: markdown,
      generatedAt: new Date().toISOString()}
  } catch (error) { return outputError(error) }
}

function runResearch(settings, symbol, refresh = false, signal = null, experiment = null) {
  return new Promise((resolvePromise) => {
    const enginePackage = join(settings.engineDir, 'xborder', '__main__.py')
    if (!existsSync(enginePackage)) {
      resolvePromise({
        ok: false,
        error: 'engine-missing',
        message: `找不到研究引擎: ${enginePackage}`,
      })
      return
    }

    const tempDir = mkdtempSync(join(tmpdir(), 'xborder-'))
    const markdownPath = join(tempDir, 'report.md')
    const jsonPath = join(tempDir, 'bundle.json')
    const args = [
      '-m',
      'xborder',
      'report',
      symbol,
      '--out',
      markdownPath,
      '--json',
      jsonPath,
    ]
    if (experiment) args.splice(2, 2, experiment.action === 'options' ? 'options' : 'recalculate', '--input', '-')
    if (refresh && !experiment) args.push('--refresh')

    let child
    try {
      child = spawn(settings.pythonCommand, args, {
        cwd: settings.engineDir,
        windowsHide: true,
        stdio: [experiment ? 'pipe' : 'ignore', 'pipe', 'pipe'],
        env: {
          ...process.env,
          PYTHONUTF8: '1',
          PYTHONIOENCODING: 'utf-8',
          XBORDER_CACHE_DIR: settings.cacheDir,
          ...(experiment?.action === 'options' ? {XBORDER_OPTION_SECONDS:String(Math.max(1, settings.timeoutMs/1000-25))} : {}),
        },
      })
    } catch (error) {
      try { rmSync(tempDir, { recursive: true, force: true }) } catch { /* preserve the spawn error */ }
      resolvePromise({
        ok: false,
        error: 'spawn-failed',
        message: String(error?.message || error),
      })
      return
    }

    let stdout = ''
    let stderr = ''
    let settled = false
    let timer = null
    const finish = (value) => {
      if (settled) return
      settled = true
      if (!experiment && value?.code === 'ah_quote_unavailable') {
        const failed = new Set([symbol, value.target?.company, value.caveats?.[0]?.original_input])
        writeResearchIndex(settings, readResearchIndex(settings).filter(item => !failed.has(item?.symbol)))
      }
      if (timer) clearTimeout(timer)
      try { rmSync(tempDir, { recursive: true, force: true }) } catch { /* cleanup must not swallow a response */ }
      resolvePromise(value)
    }

    if (experiment) {
      child.stdin.on('error', () => {})
      child.stdin.end(JSON.stringify(experiment))
    }
    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk) => {
      stdout = (stdout + chunk).slice(-STDERR_TAIL_BYTES)
    })
    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk) => {
      stderr = (stderr + chunk).slice(-STDERR_TAIL_BYTES)
    })
    child.on('error', (error) => {
      finish({
        ok: false,
        error: 'spawn-failed',
        message: String(error?.message || error),
      })
    })
    child.on('close', (code) => {
      if (settled) return
      if (code !== 0) {
        try {
          const failure = JSON.parse(readFileSync(jsonPath, 'utf8'))
          if (code === 3 && experiment?.action === 'options' && failure.options?.status === 'incomplete')
            return finish(engineResponse(failure, readFileSync(markdownPath, 'utf8')))
          if (failure.schema_version === 'reference-report-1' && failure.quality?.grade === 'C') {
            finish(engineResponse(failure, readFileSync(markdownPath, 'utf8')))
            return
          }
          if (failure.ok === false && failure.status === 'error' && failure.code && failure.message) {
            finish(failure)
            return
          }
        } catch { /* legacy engine: use stderr below */ }
        finish({
          ok: false,
          error: experiment && code === 2 ? 'invalid-experiment' : 'research-failed',
          message: readableError(stderr, `研究进程退出码 ${code}`),
          detail: stderr.trim().slice(-3000),
          stderr: stderr.trim(),
          stdout: stdout.trim(),
        })
        return
      }
      try {
        const bundle = JSON.parse(readFileSync(jsonPath, 'utf8'))
        const markdown = readFileSync(markdownPath, 'utf8')
        const success = engineResponse(bundle, markdown)
        if (success.ok && !experiment) recordResearch(settings, success)
        finish(success)
      } catch (error) {
        finish({
          ok: false,
          error: 'bad-output', code: 'bundle_invalid', status: 'error',
          message: String(error?.message || error),
          stderr: stderr.trim(),
        })
      }
    })

    timer = setTimeout(() => {
      try {
        child.kill()
      } catch {
        /* already gone */
      }
      finish({
        ok: false,
        error: 'timeout',
        message: `研究超时（${Math.round(settings.timeoutMs / 1000)} 秒）`,
        stderr: stderr.trim(),
      })
    }, settings.timeoutMs)
    timer.unref?.()

    if (signal) {
      const abort = () => {
        try {
          child.kill()
        } catch {
          /* already gone */
        }
        finish({ ok: false, error: 'aborted', message: '请求已取消' })
      }
      if (signal.aborted) abort()
      else signal.addEventListener('abort', abort, { once: true })
    }
  })
}

/** Pure helpers exposed for local smoke tests. */
export const __test = {
  runResearch,
  engineResponse,
  summarize,
  hostMetrics,
  issueAuthToken,
  authTokenValid,
  historySeries,
  forecastSeries,
}

function webTrusted(request, origin) {
  const header = request.headers.get('origin')
  if (header === null) return true
  if (origin && header === origin) return true
  try {
    const host = new URL(request.url).host
    return header === `http://${host}` || header === `https://${host}`
  } catch {
    return false
  }
}

function jsonResponse(status, payload) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store',
    },
  })
}

async function readWebBody(request) {
  const declared = Number(request.headers.get('content-length') || 0)
  if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) {
    throw new Error('request body too large')
  }
  if (!request.body) return ''
  const reader = request.body.getReader()
  const chunks = []
  let size = 0
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    size += value.byteLength
    if (size > MAX_BODY_BYTES) {
      try {
        await reader.cancel()
      } catch {
        /* already closed */
      }
      throw new Error('request body too large')
    }
    chunks.push(value)
  }
  const merged = new Uint8Array(size)
  let offset = 0
  for (const chunk of chunks) {
    merged.set(chunk, offset)
    offset += chunk.byteLength
  }
  return new TextDecoder().decode(merged)
}

function createResearchJob(settings, symbol, refresh, experiment = null, jobKey = symbol) {
  const controller = new AbortController()
  const job = {
    subscribers: 0,
    controller,
    promise: null,
  }
  job.promise = runResearch(settings, symbol, refresh, controller.signal, experiment)
    .catch(error => outputError(error, 'host_error'))
  job.promise.finally(() => {
    if (activeResearch.get(jobKey) === job) activeResearch.delete(jobKey)
  })
  return job
}

function researchIndexPath(settings) {
  return join(settings.cacheDir, RESEARCH_INDEX_FILE)
}

function readResearchIndex(settings) {
  try {
    const path = researchIndexPath(settings)
    if (!existsSync(path)) return []
    const payload = JSON.parse(readFileSync(path, 'utf8'))
    return Array.isArray(payload?.entries) ? payload.entries : []
  } catch {
    return []
  }
}

function writeResearchIndex(settings, entries) {
  try {
    const path = researchIndexPath(settings)
    mkdirSync(settings.cacheDir, { recursive: true })
    const temp = `${path}.${process.pid}.tmp`
    writeFileSync(
      temp,
      JSON.stringify({ version: 1, entries }, null, 2),
      'utf8',
    )
    renameSync(temp, path)
  } catch {
    /* a cache index must never fail the research run */
  }
}

function recordResearch(settings, result) {
  const summary = result?.summary
  if (!summary?.symbol) return
  const entry = {
    symbol: summary.symbol,
    grade: summary.quality?.grade ?? null, reference: summary.reference === true,
    name: summary.name ?? summary.symbol,
    generatedAt: result.generatedAt || new Date().toISOString(),
    currentPrice: summary.currentPrice ?? null,
    buyPrice: summary.buyPrice ?? null,
    zone: summary.zone ?? 'unknown',
    currency: summary.currency ?? null,
    priceCurrency: summary.priceCurrency ?? null,
    cache: summary.cache ?? null,
  }
  const entries = readResearchIndex(settings).filter(
    (item) => item?.symbol !== entry.symbol,
  )
  entries.unshift(entry)
  writeResearchIndex(settings, entries.slice(0, 30))
}

function cachedResearchEntries(settings) {
  const now = Date.now()
  return readResearchIndex(settings)
    .map((entry) => {
      const generated = Date.parse(entry?.generatedAt || '')
      const ageSeconds = Number.isFinite(generated)
        ? Math.max(0, Math.round((now - generated) / 1000))
        : null
      const stale = Boolean(entry?.cache?.stale) || Boolean(entry?.cache?.refreshFailed)
      const valid =
        ageSeconds !== null &&
        ageSeconds <= CACHED_RESULT_TTL_MS / 1000 &&
        !stale
      return { ...entry, ageSeconds, stale, valid }
    })
    .filter((entry) => entry.symbol)
}

export function apply(ctx, config) {
  const settings = normalizeConfig(config)
  const webServer = ctx.webServer
  const logger = typeof ctx.logger === 'function' ? ctx.logger('xborder') : ctx.logger ?? console

  ctx.effect(
    () =>
      webServer.register({
        kind: 'exact',
        path: AUTH_PATH,
        handler: async (request, response) => {
          if (!trusted(request, hostOrigin(webServer))) {
            sendJson(response, 403, { ok: false, error: 'forbidden' })
            return
          }
          // The auth endpoint is a bootstrap/CSRF token source, not the
          // identity boundary.  Do not reject cached/embedded clients here;
          // DSH host authentication and Origin checks remain the boundary.
          // Keeping this endpoint permissive also lets an older cached client
          // recover without a hard browser reload.
          if (request.method !== 'GET' && request.method !== 'HEAD') {
            sendJson(response, 405, { ok: false, error: 'method-not-allowed' })
            return
          }
          const token = issueAuthToken()
          const payload = JSON.stringify({ ok: true })
          response.writeHead(200, {
            'content-type': 'application/json; charset=utf-8',
            'cache-control': 'no-store',
            'content-length': Buffer.byteLength(payload),
            'set-cookie': `${AUTH_COOKIE}=${token}; Path=/xborder; HttpOnly; SameSite=Strict; Max-Age=${Math.floor(
              AUTH_TTL_MS / 1000,
            )}`,
          })
          response.end(request.method === 'HEAD' ? undefined : payload)
        },
      }),
    'xborder.auth-route',
  )

  ctx.effect(
    () =>
      webServer.register({
        kind: 'exact',
        path: CACHED_PATH,
        handler: async (request, response) => {
          if (!trusted(request, hostOrigin(webServer))) {
            sendJson(response, 403, { ok: false, error: 'forbidden' })
            return
          }
          if (
            !requestAuthorized(request) &&
            !browserRequest(request, hostOrigin(webServer))
          ) {
            sendJson(response, 401, { ok: false, error: 'unauthorized' })
            return
          }
          if (request.method !== 'GET' && request.method !== 'HEAD') {
            sendJson(response, 405, { ok: false, error: 'method-not-allowed' })
            return
          }
          sendJson(response, 200, {
            ok: true,
            entries: cachedResearchEntries(settings),
          })
        },
      }),
    'xborder.cached-route',
  )

  for (const routePath of [RESEARCH_PATH, RECALCULATE_PATH, OPTIONS_PATH]) {
  ctx.effect(
    () =>
      webServer.register({
        kind: 'exact',
        path: routePath,
        handler: async (request, response) => {
          if (!trusted(request, hostOrigin(webServer))) {
            sendJson(response, 403, { ok: false, error: 'forbidden' })
            return
          }
          if (
            !requestAuthorized(request) &&
            !browserRequest(request, hostOrigin(webServer))
          ) {
            sendJson(response, 401, {
              ok: false,
              error: 'unauthorized',
              message: '缺少或过期的研究授权，请刷新页面后重试',
            })
            return
          }
          if (request.method === 'GET' || request.method === 'HEAD') {
            sendJson(response, 200, {
              ok: true,
              engineDir: settings.engineDir,
              pythonCommand: settings.pythonCommand,
            })
            return
          }
          if (request.method !== 'POST') {
            sendJson(response, 405, { ok: false, error: 'method-not-allowed' })
            return
          }
          let body
          try {
            body = JSON.parse((await readBody(request)) || '{}')
          } catch (error) {
            sendJson(response, 400, {
              ok: false,
              error: 'bad-json',
              message: String(error?.message || error),
            })
            return
          }
          if (routePath === RECALCULATE_PATH && body?.action === 'options') {
            sendJson(response, 400, {ok:false, message:'请使用期权研究入口'})
            return
          }
          const experiment = routePath === OPTIONS_PATH ? {...body, action:'options'} : routePath === RECALCULATE_PATH ? body : null
          const symbol = experiment ? 'snapshot' : String(body?.symbol ?? '').trim()
          const jobKey = experiment
            ? `experiment:${createHash('sha256').update(JSON.stringify(body)).digest('hex')}`
            : `${symbol}:${body?.refresh === true}`
          if (!/^[A-Za-z0-9.\-]{1,20}$/.test(symbol)) {
            sendJson(response, 400, {
              ok: false,
              error: 'bad-symbol',
              message: '请输入公司代码，如 601088、600036、D05.SI、8306.T',
            })
            return
          }
          const refresh = body?.refresh === true
          logger.info?.(
            `xborder: researching ${symbol}${refresh ? ' (refresh)' : ''}`,
          )
          let job = activeResearch.get(jobKey)
          if (!job && activeResearch.size >= 2) {
            sendJson(response, 429, {
              ok: false,
              error: 'busy',
              message: '已有两个研究任务在运行，请稍后重试',
            })
            return
          }
          if (!job) {
            job = createResearchJob(settings, symbol, refresh, experiment, jobKey)
            activeResearch.set(jobKey, job)
          }
          job.subscribers += 1
          let aborted = false
          const onAbort = () => {
            if (aborted) return
            aborted = true
            job.subscribers -= 1
            if (job.subscribers <= 0) job.controller.abort()
          }
          request.on('aborted', onAbort)
          response.on('close', () => {
            if (!response.writableEnded) onAbort()
          })
          try {
            const result = await job.promise
            if (aborted) return
            if (!result.ok) {
              logger.warn?.(
                `xborder: ${symbol} failed: ${result.message || result.error}`,
              )
              sendJson(
                response,
                result.error === 'engine-missing' ? 503 : result.error === 'invalid-experiment' ? 422 : 500,
                result,
              )
              return
            }
            sendJson(response, 200, result)
          } finally {
            request.off('aborted', onAbort)
            if (!aborted) job.subscribers -= 1
            if (job.subscribers <= 0) job.controller.abort()
          }
        },
      }),
    `xborder.route.${routePath}`,
  )
  }
}
