/**
 * xborder — Host half.
 *
 * The browser panel posts a ticker to /xborder/research.  This Host route runs
 * the local Python research engine (`python -m xborder report ... --json ...`)
 * in a temporary directory, reads the generated JSON + Markdown, and returns a
 * compact summary plus the full report.  No market data is hardcoded here.
 */
import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'xborder'
export const inject = ['webServer']

const PACKAGE_DIR = dirname(fileURLToPath(import.meta.url))
const RESEARCH_PATH = '/xborder/research'
const MAX_BODY_BYTES = 16 * 1024
const STDERR_TAIL_BYTES = 5000
const DEFAULT_TIMEOUT_MS = 300_000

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
    points.push({
      year: year.year,
      price: number(point.price),
      multiple: round(multiple, 3),
      rollingMultiple: round(rolling, 3),
      centralPrice: round(rolling && perShare ? rolling * perShare : null, 2),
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
      centralPrice: round(lastRolling && perShare ? lastRolling * perShare : null, 2),
    },
  }
}

function forecastSeries(bundle, key, financial) {
  const result = bundle?.valuations?.[key]
  if (!result) return []
  const scenarioRoe = number(result.assumptions?.roe)
  return (result.years || []).map((year) => ({
    year: year.year,
    revenue: number(year.revenue),
    netIncome: number(year.net_income),
    eps: number(year.eps),
    dps: number(year.dps),
    bvps: number(year.bvps),
    fcf: number(year.fcf),
    roe: financial ? scenarioRoe : null,
  }))
}

function summarize(bundle) {
  const target = bundle?.target ?? {}
  const base = bundle?.valuations?.base ?? {}
  const prices = base.hurdle_prices ?? {}
  const current = number(target.current_price)
  const buy = number(prices['0.07'])
  const sell = number(prices['0.05'])
  const sensitivity = number(prices['0.09'])
  const financial = bundle?.assumptions?.sector === 'financial'
  const zone =
    current !== null && buy !== null
      ? current <= buy
        ? 'buy'
        : current <= sell
          ? 'hold'
          : 'sell'
      : 'unknown'
  const distance =
    current !== null && buy !== null && current > 0 && buy > 0
      ? current > buy
        ? 1 - buy / current
        : 1 - current / buy
      : null
  const scenarios = ['low', 'base', 'high']
    .map((key) => {
      const result = bundle?.valuations?.[key]
      if (!result) return null
      const scenarioPrices = result.hurdle_prices ?? {}
      return {
        key,
        label: result.label,
        buy7: number(scenarioPrices['0.07']),
        sell5: number(scenarioPrices['0.05']),
        sensitivity9: number(scenarioPrices['0.09']),
        irr: number(result.current_irr),
      }
    })
    .filter(Boolean)
  const targetMetrics = metricsFor(target)
  const peerMetrics = (bundle?.peers || []).map(metricsFor).filter(Boolean)
  return {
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
    zone,
    distance,
    distanceKind: distance === null ? 'unknown' : current > buy ? 'drop' : 'margin',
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
    central: centralSeries(target, financial),
    heatmap: bundle?.heatmap ?? null,
    assumptions: bundle?.assumptions?.base ?? {},
    rationale: bundle?.assumptions?.rationale ?? {},
    fixed: bundle?.assumptions?.fixed ?? {},
    diagnostics: bundle?.diagnostics ?? {},
    events: bundle?.events ?? {},
    implied: {
      growth: number(base.implied_growth),
      exitMultiple: number(base.implied_exit_multiple),
      roe: number(base.implied_roe),
    },
    terminalBasis: base.terminal_basis ?? null,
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

function runResearch(settings, symbol) {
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

    let child
    try {
      child = spawn(settings.pythonCommand, args, {
        cwd: settings.engineDir,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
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
          error: 'research-failed',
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
        finish({
          ok: true,
          summary: summarize(bundle),
          report: markdown,
          generatedAt: new Date().toISOString(),
        })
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
  })
}

/** Pure helpers exposed for local smoke tests. */
export const __test = {
  summarize,
  metricsFor,
  centralSeries,
  historySeries,
  forecastSeries,
}

export function apply(ctx, config) {
  const settings = normalizeConfig(config)
  const webServer = ctx.webServer
  const logger = ctx.logger ?? console

  ctx.effect(
    () =>
      webServer.register({
        kind: 'exact',
        path: RESEARCH_PATH,
        handler: async (request, response) => {
          if (!trusted(request, hostOrigin(webServer))) {
            sendJson(response, 403, { ok: false, error: 'forbidden' })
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
          const symbol = String(body?.symbol ?? '').trim()
          if (!/^[A-Za-z0-9.\-]{1,20}$/.test(symbol)) {
            sendJson(response, 400, {
              ok: false,
              error: 'bad-symbol',
              message: '请输入公司代码，如 601088、600036、D05.SI、8306.T',
            })
            return
          }
          logger.info?.(`xborder: researching ${symbol}`)
          const result = await runResearch(settings, symbol)
          if (!result.ok) {
            logger.warn?.(`xborder: ${symbol} failed: ${result.message || result.error}`)
            sendJson(response, result.error === 'engine-missing' ? 503 : 500, result)
            return
          }
          sendJson(response, 200, result)
        },
      }),
    'xborder.research-route',
  )
}
