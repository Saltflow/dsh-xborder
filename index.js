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

export const name = 'xborder'
export const inject = ['webServer']

const PACKAGE_DIR = dirname(fileURLToPath(import.meta.url))
const RESEARCH_PATH = '/xborder/research'
const RECALCULATE_PATH = '/xborder/recalculate'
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

function round(value, digits = 2) {
  return Number.isFinite(value) ? Number(value.toFixed(digits)) : null
}

function mean(values) {
  const clean = values.filter((value) => Number.isFinite(value))
  return clean.length ? clean.reduce((sum, value) => sum + value, 0) / clean.length : null
}

function median(values) {
  const clean = values.filter((value) => Number.isFinite(value)).sort((a, b) => a - b)
  if (!clean.length) return null
  const middle = Math.floor(clean.length / 2)
  return clean.length % 2 ? clean[middle] : (clean[middle - 1] + clean[middle]) / 2
}

function cagr(first, last, periods) {
  if (!Number.isFinite(first) || !Number.isFinite(last) || first <= 0 || last <= 0 || !(periods > 0)) {
    return null
  }
  return (last / first) ** (1 / periods) - 1
}

function marketOf(key) {
  const value = String(key || '')
  if (/\.(SS|SZ|BJ)$/.test(value)) return 'A'
  if (/\.HK$/.test(value)) return 'HK'
  if (/\.SI$/.test(value)) return 'SG'
  if (/\.T$/.test(value)) return 'JP'
  return 'US'
}

function yearsBetween(first, last) {
  const start = Date.parse(first)
  const end = Date.parse(last)
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return 0
  return (end - start) / (365.25 * 86_400_000)
}

function metricsFor(history) {
  const years = Array.isArray(history?.years) ? history.years : []
  const markets = new Map((history?.market || []).map((point) => [point.year, point]))
  const first = years[0]
  const last = years[years.length - 1]
  if (!first || !last) return null
  const firstMarket = markets.get(first.year) || {}
  const lastMarket = markets.get(last.year) || {}
  const periods = yearsBetween(first.period_end, last.period_end)
  const tsr = number(history.tsr)
  const priceReturn = cagr(firstMarket.price, lastMarket.price, periods)
  const dividend =
    tsr !== null && priceReturn !== null && priceReturn > -1
      ? (1 + tsr) / (1 + priceReturn) - 1
      : null
  const epsCagr = cagr(first.eps, last.eps, periods)
  const bvpsCagr = cagr(first.bvps, last.bvps, periods)
  const peChange = cagr(firstMarket.pe, lastMarket.pe, periods)
  const pbChange = cagr(firstMarket.pb, lastMarket.pb, periods)
  const key = history.company ?? null
  return {
    name: history.name ?? null,
    key,
    market: marketOf(key),
    tsr: round(tsr, 4),
    priceReturn: round(priceReturn, 4),
    epsCagr: round(epsCagr, 4),
    bvpsCagr: round(bvpsCagr, 4),
    peChange: round(peChange, 4),
    pbChange: round(pbChange, 4),
    dividend: round(dividend, 4),
    avgRoe: round(mean(years.map((year) => number(year.roe))), 4),
    currentPe: round(
      number(history.current_price_fin) / last.eps,
      2,
    ),
    currentPb: round(
      number(history.current_price_fin) / last.bvps,
      2,
    ),
    currentDivYield:
      Number.isFinite(last.dps) && Number.isFinite(history.current_price_fin)
        ? round(last.dps / history.current_price_fin, 4)
        : null,
    revenueCagr: round(cagr(first.revenue, last.revenue, periods), 4),
    netIncomeCagr: round(cagr(first.net_income, last.net_income, periods), 4),
    fcfCagr: round(cagr(first.fcf, last.fcf, periods), 4),
    avgNetMargin: round(mean(years.map((year) => number(year.net_margin))), 4),
    avgPayout: round(
      median(years.map((year) => number(year.payout)).filter((value) => value >= 0 && value <= 1.5)),
      4,
    ),
  }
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
    return {
      year: year.year,
      periodEnd: year.period_end,
      revenue: number(year.revenue),
      netIncome: number(year.net_income),
      eps: number(year.eps),
      bvps: number(year.bvps),
      dps: number(year.dps),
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

function rollingMedian(values, window = 5) {
  const clean = values.slice(-window).filter((value) => Number.isFinite(value) && value > 0)
  return median(clean)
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
  const last = points[points.length - 1]
  const current = raw.current
    ? {
        year: raw.current.year ?? null,
        price: number(raw.current.price),
        multiple: number(raw.current.multiple),
        rollingMultiple: number(raw.current.rollingMultiple),
        centralPrice: number(raw.current.centralPrice),
        centralPriceFin: number(raw.current.centralPriceFin),
      }
    : last
      ? {
          year: null,
          price: null,
          multiple: null,
          rollingMultiple: last.rollingMultiple,
          centralPrice: last.centralPrice,
          centralPriceFin: last.centralPriceFin,
        }
      : null
  return {
    label: raw.label || null,
    points,
    current,
  }
}

function centralSeries(history, financial) {
  const markets = new Map((history?.market || []).map((point) => [point.year, point]))
  const multiples = []
  const points = []
  for (const year of history?.years || []) {
    const point = markets.get(year.year)
    if (!point) continue
    const multiple = financial ? point.pb : point.pe
    const perShare = financial ? year.bvps : year.eps
    if (Number.isFinite(multiple) && multiple > 0) multiples.push(multiple)
    const rolling = rollingMedian(multiples, 5)
    const fx = number(point.fx) || 1
    points.push({
      year: year.year,
      price: number(point.price),
      multiple: round(multiple, 3),
      rollingMultiple: round(rolling, 3),
      centralPrice: round(rolling && perShare ? (rolling * perShare) / fx : null, 2),
      centralPriceFin: round(rolling && perShare ? rolling * perShare : null, 2),
    })
  }
  const last = history?.years?.[history.years.length - 1]
  const lastRolling = points.length ? points[points.length - 1].rollingMultiple : null
  const perShare = last ? (financial ? last.bvps : last.eps) : null
  return {
    label: financial ? 'PB' : 'PE',
    points,
    current: {
      year: history?.current_price_date ?? null,
      price: number(history?.current_price),
      multiple: perShare
        ? round(number(history?.current_price_fin) / perShare, 2)
        : null,
      rollingMultiple: lastRolling,
      centralPrice: round(
        lastRolling && perShare
          ? (lastRolling * perShare) / (number(history?.fx_current) || 1)
          : null,
        2,
      ),
      centralPriceFin: round(lastRolling && perShare ? lastRolling * perShare : null, 2),
    },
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

function summarize(bundle) {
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
  const modes = ['perpetual', 'equity_reinvestment', 'exhaustible', 'coal_finite', 'nuclear_lifecycle']
  const basisLabels = { fcff: 'FCFF 代理', fcfe: 'FCFE 代理', dps: 'DPS' }
  const validTerminal = bundle?.valuation_basis !== 'unavailable' &&
    modes.includes(base.terminal_mode) && Object.hasOwn(basisLabels, base.cash_flow_basis) &&
    (base.terminal_mode !== 'nuclear_lifecycle' || base.cash_flow_basis === 'fcfe')
  const mode = validTerminal ? base.terminal_mode : null
  const basis = validTerminal ? base.cash_flow_basis : null
  let terminalBasis = null
  if (mode === 'nuclear_lifecycle' && basis === 'fcfe') {
    terminalBasis = '核电投产表 · 有限期股东现金流（含融资估算）'
  } else if (mode === 'coal_finite') {
    terminalBasis = bundle?.driver_model?.profile === 'mineral_mining'
      ? `${basisLabels[basis]} 分矿种有限储量 DCF（含其他业务约定尾值）`
      : `${basisLabels[basis]} 煤炭有限储量 DCF（含非煤约定尾值）`
  } else if (mode === 'exhaustible') {
    terminalBasis = `${basisLabels[basis]} 有限储量 DCF`
  } else if (mode === 'perpetual' || mode === 'equity_reinvestment') {
    const growth = typeof base.perpetual_growth === 'number' && Number.isFinite(base.perpetual_growth)
      ? `g=${base.perpetual_growth * 100}%` : 'g 未提供'
    terminalBasis = `${basisLabels[basis]} 永续 DCF（${growth}）`
  }
  const prices = base.hurdle_prices ?? {}
  const sameCurrency =
    target.price_currency && target.price_currency === target.financial_currency
  const fallbackPrice = (hurdle) => (sameCurrency ? number(prices[hurdle]) : null)
  const current = number(base.current_price ?? target.current_price)
  const buy = number(base.buy_price_quote ?? fallbackPrice('0.07'))
  const sell = number(base.sell_price_quote ?? fallbackPrice('0.05'))
  const sensitivity = number(
    base.sensitivity_price_quote ?? fallbackPrice('0.09'),
  )
  const financial = bundle?.assumptions?.sector === 'financial'
  const zone = ['buy', 'hold', 'sell'].includes(base.zone) ? base.zone : 'unknown'
  const distance = number(base.distance)
  const distanceKind = ['drop', 'margin'].includes(base.distance_kind)
    ? base.distance_kind
    : 'unknown'
  const scenarios = ['low', 'base', 'high']
    .map((key) => {
      const result = bundle?.valuations?.[key]
      if (!result) return null
      return {
        key,
        label: result.label,
        buy7: number(result.buy_price_quote),
        sell5: number(result.sell_price_quote),
        sensitivity9: number(result.sensitivity_price_quote),
        irr: number(result.current_irr),
        impliedDiscountRate: number(result.implied_discount_rate ?? result.current_irr),
      }
    })
    .filter(Boolean)
  const targetMetrics = hostMetrics(bundle?.target_metrics) ?? metricsFor(target)
  const peerMetrics = Array.isArray(bundle?.peer_metrics)
    ? bundle.peer_metrics.map(hostMetrics).filter(Boolean)
    : (bundle?.peers || []).map(metricsFor).filter(Boolean)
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
    schemaVersion: bundle?.schema_version ?? null,
    engineVersion: bundle?.engine_version ?? null,
    finiteDistributions: mode === 'coal_finite' && basis === 'dps',
    generatedAt: bundle?.generated_at ?? null,
    symbol: target.company ?? null,
    name: target.name ?? null,
    asOf: target.current_price_date ?? null,
    currency: target.financial_currency ?? null,
    priceCurrency: target.price_currency ?? null,
    sector: bundle?.assumptions?.sector ?? null,
    currentPrice: current,
    currentPriceFin: number(target.current_price_fin),
    buyPrice: buy,
    sellPrice: sell,
    sensitivityPrice: sensitivity,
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
    central: hostCentral(bundle?.central) ?? centralSeries(target, financial),
    assumptions: bundle?.assumptions?.base ?? {},
    rationale: bundle?.assumptions?.rationale ?? {},
    fixed: bundle?.assumptions?.fixed ?? {},
    diagnostics: bundle?.diagnostics ?? {},
    ttmProvenance,
    industry: bundle?.industry ?? null,
    driverModel: bundle?.driver_model
      ? {
          profile: bundle.driver_model.profile,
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
                const financial = ['bank', 'insurance'].includes(
                  bundle.driver_model.profile,
                )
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
    },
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
    if (experiment) args.splice(2, 2, 'recalculate', '--input', '-')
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
        },
      })
    } catch (error) {
      rmSync(tempDir, { recursive: true, force: true })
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
      if (timer) clearTimeout(timer)
      rmSync(tempDir, { recursive: true, force: true })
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
        const success = {
          ok: true,
          summary: bundle.defaults ? null : summarize(bundle),
          workbench: bundle.defaults || bundle.workbench || null,
          report: markdown,
          generatedAt: new Date().toISOString(),
        }
        if (!experiment) recordResearch(settings, success)
        finish(success)
      } catch (error) {
        finish({
          ok: false,
          error: 'bad-output',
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
  summarize,
  metricsFor,
  hostMetrics,
  issueAuthToken,
  authTokenValid,
  centralSeries,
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

  for (const routePath of [RESEARCH_PATH, RECALCULATE_PATH]) {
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
          const experiment = routePath === RECALCULATE_PATH ? body : null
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
