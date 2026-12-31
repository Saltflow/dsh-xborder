/**
 * kline-board — Host half of the daily-K candlestick board.
 *
 * Responsibilities:
 *   1. Read the monitored symbol list from the project's config/config.yaml.
 *   2. Read each symbol's daily OHLCV from the project data interface's cache
 *      (cache/data/<code>.csv, written by src/data/data_source.py).
 *   3. Serve that as JSON on /kline-board/board for the Client panel.
 *   4. Optionally run the project's own DataSource (sync_kline.py) to refetch
 *      the cache, reported as a single-flight background job on
 *      /kline-board/refresh.
 *
 * No market data is hardcoded here: every candle comes from the project cache
 * or from a refetch performed by the project's data layer.
 */
import { spawn } from 'node:child_process'
import { existsSync, readFileSync, realpathSync, statSync } from 'node:fs'
import { dirname, isAbsolute, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'kline-board'
export const inject = ['webServer']

const PACKAGE_DIR = dirname(fileURLToPath(import.meta.url))
const BOARD_PATH = '/kline-board/board'
const REFRESH_PATH = '/kline-board/refresh'
const DEFAULT_MAX_DAYS = 250
const MAX_MAX_DAYS = 1000
const DEFAULT_FETCH_DAYS = 400
const DEFAULT_TIMEOUT_MS = 15 * 60 * 1000
const STDERR_TAIL_BYTES = 4000
const MAX_SYMBOLS = 200

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

/**
 * Normalise the plugin row's config into a predictable shape.
 *
 * @param {unknown} raw
 * @returns {{projectRoot: string|undefined, configPath: string|undefined,
 *   symbols: string[]|undefined, maxDays: number, refreshEnabled: boolean,
 *   pythonCommand: string, fetchDays: number, timeoutMs: number}}
 */
export function normalizeConfig(raw) {
  const config = raw && typeof raw === 'object' ? raw : {}

  const integer = (value, fallback, min, max) => {
    const parsed = Number(value)
    if (!Number.isFinite(parsed)) return fallback
    return Math.min(Math.max(Math.trunc(parsed), min), max)
  }
  const text = (value) =>
    typeof value === 'string' && value.trim() ? value.trim() : undefined
  const flag = (value, fallback) => {
    if (typeof value === 'boolean') return value
    if (value === 'true') return true
    if (value === 'false') return false
    return fallback
  }

  const symbols = Array.isArray(config.symbols)
    ? config.symbols
        .map((item) => String(item).trim())
        .filter(Boolean)
        .slice(0, MAX_SYMBOLS)
    : undefined

  return {
    projectRoot: text(config.projectRoot),
    configPath: text(config.configPath),
    symbols: symbols && symbols.length ? symbols : undefined,
    maxDays: integer(config.maxDays, DEFAULT_MAX_DAYS, 20, MAX_MAX_DAYS),
    refreshEnabled: flag(config.refreshEnabled, true),
    pythonCommand: text(config.pythonCommand) ?? 'python',
    fetchDays: integer(config.fetchDays, DEFAULT_FETCH_DAYS, 60, 2000),
    timeoutMs: integer(config.timeoutMs, DEFAULT_TIMEOUT_MS, 10_000, 3_600_000),
  }
}

/**
 * Locate config/config.yaml and the project root that owns it.
 *
 * Resolution order: explicit configPath, explicit projectRoot, then a walk up
 * from the working directory and from this package's own directory (through
 * symlinks, so a linked bundle still finds the checkout it lives in).
 *
 * @param {ReturnType<typeof normalizeConfig>} settings
 * @returns {{configPath: string, projectRoot: string, found: boolean}}
 */
export function resolvePaths(settings) {
  const candidates = []
  const seen = new Set()
  const push = (candidate) => {
    if (!candidate || seen.has(candidate)) return
    seen.add(candidate)
    candidates.push(candidate)
  }

  const absolute = (value) => (isAbsolute(value) ? value : resolve(value))

  if (settings.configPath) push(absolute(settings.configPath))
  else if (settings.projectRoot) {
    push(absolute(join(settings.projectRoot, 'config', 'config.yaml')))
    push(absolute(join(settings.projectRoot, 'config.yaml')))
  }

  const starts = [process.cwd(), PACKAGE_DIR]
  try {
    starts.push(realpathSync(PACKAGE_DIR))
  } catch {
    /* the package directory is readable through its own path */
  }
  for (const start of settings.configPath || settings.projectRoot ? [] : starts) {
    let current = start
    for (let depth = 0; depth < 8; depth += 1) {
      push(join(current, 'config', 'config.yaml'))
      const parent = dirname(current)
      if (parent === current) break
      current = parent
    }
  }

  const configPath = candidates.find((candidate) => existsSync(candidate))
  if (!configPath) {
    return {
      configPath: candidates[0],
      projectRoot: settings.projectRoot
        ? absolute(settings.projectRoot)
        : process.cwd(),
      found: false,
    }
  }
  return {
    configPath,
    projectRoot: !settings.configPath && settings.projectRoot
      ? absolute(settings.projectRoot) : dirname(dirname(configPath)),
    found: true,
  }
}

// ---------------------------------------------------------------------------
// A tiny YAML subset reader
// ---------------------------------------------------------------------------

/** Remove a trailing `#` comment that is not inside a quoted scalar. */
function stripComment(value) {
  let quote = null
  for (let index = 0; index < value.length; index += 1) {
    const character = value[index]
    if (quote) {
      if (character === quote) quote = null
      else if (character === '\\' && quote === '"') index += 1
      continue
    }
    if (character === '"' || character === "'") {
      quote = character
      continue
    }
    if (character === '#' && (index === 0 || /\s/.test(value[index - 1]))) {
      return value.slice(0, index)
    }
  }
  return value
}

/** Normalise one YAML scalar enough for symbol lists and paths. */
function cleanScalar(value) {
  let text = stripComment(value).trim()
  if (text.length >= 2) {
    const first = text[0]
    const last = text[text.length - 1]
    if ((first === "'" && last === "'") || (first === '"' && last === '"')) {
      text = text.slice(1, -1)
      if (first === "'") text = text.replace(/''/g, "'")
    }
  }
  return text.trim()
}

/**
 * Parse a YAML flow sequence such as `[510300, VOO, '00700']`.
 * @param {string} text
 * @returns {string[]}
 */
export function parseFlowSequence(text) {
  const inner = text.trim().replace(/^\[/, '').replace(/\]$/, '')
  if (!inner.trim()) return []
  const items = []
  let current = ''
  let quote = null
  for (const character of inner) {
    if (quote) {
      if (character === quote) quote = null
      current += character
      continue
    }
    if (character === '"' || character === "'") {
      quote = character
      current += character
      continue
    }
    if (character === ',') {
      items.push(cleanScalar(current))
      current = ''
      continue
    }
    current += character
  }
  items.push(cleanScalar(current))
  return items.filter(Boolean)
}

/**
 * Read the top-level `stocks:` sequence from the project config.
 *
 * Supports both the block form the repository uses and the flow form. Scalars
 * are kept verbatim so `'00700'`, `00700` and `BRK.B` survive unchanged.
 *
 * @param {string} text
 * @returns {string[]}
 */
export function parseStockList(text) {
  const lines = String(text ?? '').split(/\r?\n/)
  const symbols = []
  let blockIndent = null

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    if (blockIndent === null) {
      const match = /^stocks:[ \t]*(.*)$/.exec(line)
      if (!match) continue
      const rest = cleanScalar(match[1])
      if (rest.startsWith('[')) return parseFlowSequence(rest)
      if (rest && rest !== '~' && rest !== 'null') symbols.push(rest)
      blockIndent = -1 // discovered, but not known until the first item
      continue
    }

    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('#')) continue

    const indent = line.length - line.replace(/^[ \t]+/, '').length
    const item = /^[ \t]*-[ \t]+(.*)$/.exec(line)
    if (item) {
      if (blockIndent === -1) blockIndent = indent
      if (indent !== blockIndent) continue
      const raw = item[1]
      // A nested mapping item (`- code: 600036`) is not a symbol; skip it.
      if (/^[A-Za-z0-9_.-]+:([ \t]|$)/.test(raw)) continue
      const value = cleanScalar(raw)
      if (value && value !== '~' && value !== 'null') symbols.push(value)
      continue
    }

    // Any other key at or above the sequence indentation ends the block.
    if (blockIndent === -1 || indent <= blockIndent) break
  }

  return symbols
}

/**
 * Read `storage.cache_dir` from the project config, defaulting to `./cache`.
 * @param {string} text
 * @returns {string}
 */
export function parseCacheDir(text) {
  const lines = String(text ?? '').split(/\r?\n/)
  let inStorage = false
  let storageIndent = 0

  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('#')) continue
    const indent = line.length - line.replace(/^[ \t]+/, '').length

    if (!inStorage) {
      if (/^storage:[ \t]*$/.test(line)) {
        inStorage = true
        storageIndent = indent
      }
      continue
    }
    if (indent <= storageIndent) break
    const match = /^[ \t]*cache_dir:[ \t]*(.*)$/.exec(line)
    if (match) {
      const value = cleanScalar(match[1])
      if (value) return value
      throw new Error('cache_dir 无效')
    }
  }
  return './cache'
}

// ---------------------------------------------------------------------------
// Project config / cache reading
// ---------------------------------------------------------------------------

/**
 * Read the project config, memoised on (path, mtime, size).
 * @param {string} configPath
 */
function readProjectConfig(configPath) {
  let stat = null
  try {
    stat = statSync(configPath)
  } catch {
    stat = null
  }
  if (!stat) throw new Error(`找不到配置文件: ${configPath}`)

  const key = `${configPath}|${stat.mtimeMs}|${stat.size}`
  if (configMemo.key === key) return configMemo.value

  const text = readFileSync(configPath, 'utf8')
  const value = {
    text,
    stocks: parseStockList(text),
    cacheDir: parseCacheDir(text),
  }
  configMemo.key = key
  configMemo.value = value
  return value
}

let configMemo = { key: undefined, value: undefined }

/**
 * Some cache rows carry a placeholder in `stock_name` (BRK.B is stored as
 * ";"); keep only labels that actually read as a name.
 * @param {string} value
 * @returns {string}
 */
function sanitizeName(value) {
  const text = String(value ?? '').trim()
  if (!text) return ''
  // Require at least one letter or CJK character; reject ";" and friends.
  if (!/[\p{L}]/u.test(text)) return ''
  return text
}

/** Parse a cache CSV into compact candle tuples `[date, open, high, low, close, volume]`. */
export function parseCsvCandles(text, limit, code) {
  const [header, ...lines] = text.trim().split(/\r?\n/)
  if (!lines.length) return null
  const labels = header.split(',').map(s => s.trim())
  const col = Object.fromEntries(labels.map((label, i) => [label, i]))
  if (new Set(labels).size !== labels.length || !['date','open','high','low','close'].every(k => k in col)) {
    throw new Error('行情列缺失或重复，暂停展示')
  }
  const rows = lines.filter(s => s.trim()).map(s => s.split(','))
  for (const row of rows) {
    const date = row[col.date]
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(date)) ||
        new Date(date).toISOString().slice(0, 10) !== date) throw new Error('交易日无效，暂停展示')
  }
  rows.sort((a, b) => a[col.date].localeCompare(b[col.date]))
  const kept = limit > 0 ? rows.slice(-limit) : rows
  const candles = kept.map((row, i) => {
    const date = row[col.date]
    if (row.length !== labels.length || rows[rows.length - kept.length + i - 1]?.[col.date] === date) {
      throw new Error(date + ' 列数异常或交易日重复，暂停展示')
    }
    const id = row[col.stock_code]?.trim()
    if (id && code && id !== code && !(/^\d+(\.0)?$/.test(id) && /^\d+$/.test(code) && +id === +code)) {
      throw new Error(date + ' 证券代码冲突，暂停展示')
    }
    const [o, h, l, c] = ['open','high','low','close'].map(k => Number(row[col[k]]))
    if (![o,h,l,c].every(x => Number.isFinite(x) && x > 0) || h < Math.max(o,c) || l > Math.min(o,c)) {
      throw new Error(date + ' 开高低收缺失或冲突，暂停展示')
    }
    const raw = row[col.volume]?.trim()
    const volume = raw && Number.isFinite(+raw) && +raw >= 0 ? +raw : null
    return [date, o, h, l, c, volume]
  })
  const last = candles.at(-1)
  const before = candles.at(-2)
  return {
    candles, rows: rows.length, name: sanitizeName(kept.at(-1)[col.stock_name]),
    firstDate: candles[0][0], lastDate: last[0], lastClose: last[4],
    lastOpen: last[1], lastHigh: last[2], lastLow: last[3], lastVolume: last[5],
    changePct: before ? (last[4] / before[4] - 1) * 100 : null,
  }
}

/** Local (host timezone) ISO date, matching the trading calendar the cache uses. */
export function localDateIso(date = new Date()) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function daysBetween(fromIso, toIso) {
  const from = Date.parse(`${fromIso}T00:00:00Z`)
  const to = Date.parse(`${toIso}T00:00:00Z`)
  if (!Number.isFinite(from) || !Number.isFinite(to)) return null
  return Math.max(0, Math.round((to - from) / 86_400_000))
}

/**
 * Build one chart entry for a symbol.
 * @returns {object}
 */
export function buildChartEntry(code, cacheDir, maxDays, today) {
  if (!/^[a-zA-Z0-9_^][a-zA-Z0-9_.^-]*$/.test(code)) return { code, error: 'invalid-code' }
  const csvPath = join(cacheDir, `${code}.csv`)
  const entry = { code }

  if (!existsSync(csvPath)) {
    return { ...entry, error: 'no-cache', csvPath }
  }

  try {
    const parsed = parseCsvCandles(readFileSync(csvPath, 'utf8'), maxDays, code)
    if (parsed?.lastDate > today) throw new Error('缓存日期晚于今天，暂停展示')
    if (!parsed) {
      return { ...entry, error: 'empty-cache', csvPath }
    }
    return {
      code,
      name: parsed.name,
      rows: parsed.rows,
      candles: parsed.candles,
      firstDate: parsed.firstDate,
      lastDate: parsed.lastDate,
      lastClose: parsed.lastClose,
      changePct: parsed.changePct,
      stale: parsed.lastDate < today,
      staleDays: daysBetween(parsed.lastDate, today),
      csvPath,
    }
  } catch (error) {
    return {
      code,
      error: 'read-failed',
      message: String((error && error.message) || error),
      csvPath,
    }
  }
}

/**
 * Assemble the whole board payload.
 * @param {ReturnType<typeof normalizeConfig>} settings
 * @param {{configPath: string, projectRoot: string, found: boolean}} paths
 */
export function buildBoardPayload(settings, paths, extra = {}) {
  const today = localDateIso()
  const payload = {
    ok: true,
    generatedAt: new Date().toISOString(),
    today,
    projectRoot: paths.projectRoot,
    configPath: paths.configPath,
    configFound: paths.found,
    maxDays: settings.maxDays,
    symbols: [],
    cacheDir: join(paths.projectRoot, 'cache', 'data'),
    charts: [],
    refreshEnabled: settings.refreshEnabled,
    ...extra,
  }

  let projectConfig
  try {
    projectConfig = readProjectConfig(paths.configPath)
  } catch (error) {
    return {
      ...payload,
      ok: false,
      error: 'config-unreadable',
      message: String((error && error.message) || error),
    }
  }

  const cacheDirSetting = projectConfig.cacheDir
  const cacheDir = isAbsolute(cacheDirSetting)
    ? cacheDirSetting
    : join(paths.projectRoot, cacheDirSetting)
  const dataCacheDir = join(cacheDir, 'data')

  const symbols = (settings.symbols ?? projectConfig.stocks).slice(0, MAX_SYMBOLS)
  const charts = symbols.map((code) =>
    buildChartEntry(code, dataCacheDir, settings.maxDays, today),
  )

  const job = extra.refresh
  if (job && job.state !== 'idle') {
    for (const [index, chart] of charts.entries()) {
      const failure = job.failed?.find(item => item.code === chart.code)
      if (job.state === 'done' && !failure && job.symbols?.includes(chart.code)) continue
      const pending = job.state === 'running'
      charts[index] = {
        code: chart.code, csvPath: chart.csvPath, lastDate: chart.lastDate ?? null,
        stale: pending ? chart.stale ?? null : true, error: pending ? 'refresh-running' : 'refresh-failed',
        message: failure?.message || (pending ? '正在刷新' : job.state === 'error' ? job.message : '未取得该标的的刷新回执'),
      }
    }
  }
  const lastDates = charts.filter(chart => !chart.error)
    .map((chart) => chart.lastDate)
    .filter((value) => typeof value === 'string')
    .sort()

  return {
    ...payload,
    symbols,
    cacheDir: dataCacheDir,
    cacheExists: existsSync(dataCacheDir),
    charts,
    dataDate: lastDates.length ? lastDates[lastDates.length - 1] : null,
    staleDays: lastDates.length
      ? daysBetween(lastDates[lastDates.length - 1], today)
      : null,
  }
}

// ---------------------------------------------------------------------------
// Refresh job (runs the project's own DataSource)
// ---------------------------------------------------------------------------

/**
 * Single-flight background refetch driven by `sync_kline.py`.
 * @param {object} options
 */
function createRefreshManager(options) {
  const { settings, paths, logger } = options
  const state = {
    state: 'idle',
    startedAt: null,
    finishedAt: null,
    total: 0,
    done: 0,
    current: null,
    message: null,
    failed: [],
  }

  let completed = false
  let child = null
  let timer = null
  let stderrTail = ''

  const snapshot = () => ({
    ...state,
    failed: [...state.failed],
  })

  const finish = (next, message) => {
    if (timer) {
      clearTimeout(timer)
      timer = null
    }
    state.state = next
    state.finishedAt = new Date().toISOString()
    state.current = null
    if (message) state.message = message
    child = null
  }

  const stop = (reason) => {
    if (child && child.exitCode === null) {
      try {
        child.kill()
      } catch {
        /* the process may already be gone */
      }
    }
    if (state.state === 'running') finish('error', reason)
  }

  const handleLine = (line) => {
    const text = line.trim()
    if (!text) return
    if (!text.startsWith('{')) {
      if (text.length < 400) logger?.info?.(`kline-board: ${text}`)
      return
    }
    let message
    try {
      message = JSON.parse(text)
    } catch {
      return
    }
    if (message.type === 'progress') {
      state.done = Number(message.done) || 0
      state.total = Number(message.total) || state.total
      state.current = message.code ? String(message.code) : null
      return
    }
    if (message.type === 'failed' && message.code) {
      state.failed.push({
        code: String(message.code),
        message: String(message.message || ''),
      })
      return
    }
    if (message.type === 'done') {
      completed = Number.isInteger(message.ok) && message.total === state.symbols.length &&
        Array.isArray(message.failed) && message.ok + message.failed.length === message.total
      if (!completed) return
      state.failed = []
      state.done = message.ok
      state.total = message.total
      if (Array.isArray(message.failed)) {
        for (const item of message.failed) {
          if (item && item.code) {
            state.failed.push({
              code: String(item.code),
              message: String(item.message || item.error || ''),
            })
          }
        }
      }
    }
  }

  const start = async (symbols) => {
    if (!settings.refreshEnabled) {
      return { ok: false, reason: 'disabled', job: snapshot() }
    }
    if (state.state === 'running') {
      return { ok: false, reason: 'running', job: snapshot() }
    }

    const script = join(PACKAGE_DIR, 'sync_kline.py')
    if (!existsSync(script)) {
      return {
        ok: false,
        reason: 'missing-script',
        error: `缺少抓取脚本: ${script}`,
        job: snapshot(),
      }
    }

    state.state = 'running'
    state.startedAt = new Date().toISOString()
    state.finishedAt = null
    completed = false
    state.symbols = [...symbols]
    state.total = symbols.length
    state.done = 0
    state.current = null
    state.message = null
    state.failed = []
    stderrTail = ''

    const args = [
      script,
      '--project-root',
      paths.projectRoot,
      '--config',
      paths.configPath,
      '--days',
      String(settings.fetchDays),
      '--symbols',
      symbols.join(','),
    ]

    try {
      child = spawn(settings.pythonCommand, args, {
        cwd: paths.projectRoot,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      })
    } catch (error) {
      finish('error', `无法启动 ${settings.pythonCommand}: ${String(error && error.message)}`)
      return { ok: false, reason: 'spawn-failed', error: state.message, job: snapshot() }
    }

    const current = child
    let buffer = ''
    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk) => {
      if (child !== current) return
      buffer += chunk
      let newline = buffer.indexOf('\n')
      while (newline >= 0) {
        handleLine(buffer.slice(0, newline))
        buffer = buffer.slice(newline + 1)
        newline = buffer.indexOf('\n')
      }
    })
    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk) => {
      if (child !== current) return
      stderrTail = (stderrTail + chunk).slice(-STDERR_TAIL_BYTES)
    })

    child.on('error', (error) => {
      if (child !== current) return
      finish('error', `抓取进程启动失败: ${String(error && error.message)}`)
    })
    child.on('close', (code) => {
      if (child !== current) return
      if (buffer.trim()) handleLine(buffer)
      if (state.state !== 'running') return
      if (code === 0 && !completed) return finish('error', '刷新回执不完整')
      if (code === 0) {
        finish(
          'done',
          state.failed.length
            ? `${state.done}/${state.total} 成功，${state.failed.length} 个失败`
            : `${state.done}/${state.total} 个缓存已写入`,
        )
        return
      }
      finish(
        'error',
        `抓取进程退出码 ${code}${stderrTail ? `: ${stderrTail.trim().slice(-600)}` : ''}`,
      )
    })

    timer = setTimeout(() => {
      finish('error', `抓取超时（${Math.round(settings.timeoutMs / 1000)} 秒）`)
      try {
        current.kill()
      } catch {
        /* ignore */
      }
    }, settings.timeoutMs)
    timer.unref?.()

    return { ok: true, job: snapshot() }
  }

  return { start, snapshot, stop }
}

// ---------------------------------------------------------------------------
// HTTP helpers
// ---------------------------------------------------------------------------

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

/** Reject cross-site requests; a missing Origin is a same-origin or IPC request. */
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

// ---------------------------------------------------------------------------
// Plugin
// ---------------------------------------------------------------------------

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {unknown} config
 */
export function apply(ctx, config) {
  const settings = normalizeConfig(config)
  const webServer = ctx.webServer
  const logger = ctx.logger ?? console
  const paths = resolvePaths(settings)
  const refresh = createRefreshManager({ settings, paths, logger })

  if (!paths.found) {
    logger.warn?.(
      `kline-board: 未找到 config/config.yaml（尝试 ${paths.configPath}），可在插件 config 里设置 projectRoot`,
    )
  } else {
    logger.info?.(`kline-board: 监控标的来自 ${paths.configPath}`)
  }

  ctx.effect(
    () =>
      webServer.register({
        kind: 'exact',
        path: BOARD_PATH,
        handler: (request, response) => {
          if (request.method !== 'GET' && request.method !== 'HEAD') {
            sendJson(response, 405, { ok: false, error: 'method-not-allowed' })
            return
          }
          if (!trusted(request, hostOrigin(webServer))) {
            sendJson(response, 403, { ok: false, error: 'forbidden' })
            return
          }
          let payload
          try {
            payload = buildBoardPayload(settings, paths, {
              refresh: refresh.snapshot(),
            })
          } catch (error) {
            logger.error?.(`kline-board: 组装看板数据失败 ${error}`)
            sendJson(response, 500, {
              ok: false,
              error: 'board-failed',
              message: String((error && error.message) || error),
            })
            return
          }
          sendJson(response, 200, payload)
        },
      }),
    'kline-board.board-route',
  )

  ctx.effect(
    () =>
      webServer.register({
        kind: 'exact',
        path: REFRESH_PATH,
        handler: async (request, response) => {
          if (!trusted(request, hostOrigin(webServer))) {
            sendJson(response, 403, { ok: false, error: 'forbidden' })
            return
          }
          if (request.method === 'GET' || request.method === 'HEAD') {
            sendJson(response, 200, { ok: true, job: refresh.snapshot() })
            return
          }
          if (request.method !== 'POST') {
            sendJson(response, 405, { ok: false, error: 'method-not-allowed' })
            return
          }
          if (!settings.refreshEnabled) {
            sendJson(response, 403, { ok: false, error: 'disabled', job: refresh.snapshot() })
            return
          }

          let symbols
          try {
            const payload = buildBoardPayload(settings, paths)
            if (!payload.ok) throw new Error(payload.message)
            if (payload.charts.some(chart => chart.error === 'invalid-code')) throw new Error('证券代码无效')
            symbols = payload.symbols
          } catch (error) {
            sendJson(response, 500, {
              ok: false,
              error: 'config-unreadable',
              message: String((error && error.message) || error),
            })
            return
          }
          if (!symbols.length) {
            sendJson(response, 400, { ok: false, error: 'no-symbols' })
            return
          }

          const result = await refresh.start(symbols)
          const status = result.ok ? 202 : result.reason === 'running' ? 409 : 500
          sendJson(response, status, result)
        },
      }),
    'kline-board.refresh-route',
  )

  ctx.effect(
    () => () => {
      refresh.stop('插件已卸载')
    },
    'kline-board.refresh-lifecycle',
  )
}

/** Pure helpers exposed for the local smoke test. */
export const __test = {
  resolvePaths,
  parseCsvCandles,
  buildBoardPayload,
  buildChartEntry,
  daysBetween,
}
