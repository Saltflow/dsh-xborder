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

function summarize(bundle) {
  if (bundle?.instrument_type === 'reit') {
    const hurdles = bundle.hurdles
    if (!hurdles || !['buy', 'sell', 'sensitivity'].every(role =>
      typeof hurdles[role] === 'number' && Number.isFinite(hurdles[role]) && hurdles[role] > 0 && hurdles[role] < 1)) {
      throw new Error('REIT 引擎结果缺少有效门槛配置，请重新计算')
    }
    const frozen = bundle.workbench?.recipe?.snapshot?.data?.reit_data || {}
    return { caveats: bundle.caveats || [], instrumentType: 'reit', symbol: bundle.code, name: bundle.fund.name,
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
  const modes = ['holding', 'perpetual', 'equity_reinvestment', 'finite_explicit_zero', 'exhaustible', 'coal_finite', 'nuclear_lifecycle']
  const basisLabels = { fcff: 'FCFF 代理', fcfe: 'FCFE 代理', dps: 'DPS' }
  const validTerminal = bundle?.valuation_basis !== 'unavailable' &&
    modes.includes(base.terminal_mode) && Object.hasOwn(basisLabels, base.cash_flow_basis) &&
    (!['nuclear_lifecycle','holding'].includes(base.terminal_mode) || base.cash_flow_basis === 'fcfe') &&
    (base.terminal_mode !== 'finite_explicit_zero' || base.cash_flow_basis === 'dps')
  const mode = validTerminal ? base.terminal_mode : null
  const basis = validTerminal ? base.cash_flow_basis : null
  const model = bundle?.workbench?.recipe?.model_id ?? bundle?.driver_model?.profile
  const fixedDividends = model === 'insurance_sotp' && mode === 'perpetual' && basis === 'dps' && base.perpetual_growth === 0
  let terminalBasis = null
  if (mode === 'holding' && basis === 'fcfe') {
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
  const zone = !fixedDividends && ['buy', 'hold', 'sell'].includes(base.zone) ? base.zone : 'unknown'
  const distance = fixedDividends ? null : number(base.distance)
  const distanceKind = !fixedDividends && ['drop', 'margin'].includes(base.distance_kind)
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
    schemaVersion: bundle?.schema_version ?? null,
    engineVersion: bundle?.engine_version ?? null,
    finiteDistributions: mode === 'coal_finite' && basis === 'dps',
    fixedDividends,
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
    if (bundle.ok === false && bundle.code && bundle.message) return bundle
    if (bundle.defaults) {
      if (!object(bundle.defaults.recipe)) throw Error('defaults.recipe')
    } else if (bundle.instrument_type === 'reit') {
      for (const key of ['fund', 'rights', 'income', 'lifecycle', 'five_year', 'residual_sensitivity']) {
        if (!object(bundle[key])) throw Error(`REIT ${key}`)
      }
      if (!bundle.fund.name || !bundle.code || typeof bundle.status !== 'string') throw Error('REIT identity/status')
    } else if (!object(bundle.target) || typeof bundle.target.company !== 'string' || !bundle.target.company || !object(bundle.valuations) ||
               (bundle.instrument_type && !['stock', 'etf'].includes(bundle.instrument_type))) {
      throw Error('unknown bundle schema')
    }
    return {ok: true, summary: bundle.defaults ? null : summarize(bundle),
      workbench: bundle.defaults || bundle.workbench || null, report: markdown,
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
