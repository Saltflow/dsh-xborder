import test from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { runInNewContext } from 'node:vm'
import { setTimeout as wait } from 'node:timers/promises'
import { apply, buildBoardPayload, normalizeConfig, parseCsvCandles, resolvePaths } from '../kline-board/index.js'

const header = 'date,open,high,low,close,volume,stock_code'
const row = '2024-01-03,10,12,10,11,,00700'
const csv = [header, row, '2024-01-02,10,10,9,10,0,00700'].join('\n')

test('sorted daily bars keep unknown volume distinct from zero and use adjacent closes', () => {
  const data = parseCsvCandles(csv, 20, '00700')
  assert.equal(data.lastDate, '2024-01-03')
  assert.equal(data.lastVolume, null)
  assert.equal(data.candles[0][5], 0)
  assert.ok(Math.abs(data.changePct - 10) < 1e-8)
  assert.equal(parseCsvCandles(csv, 1).changePct, null)
  for (const bad of [row, row.replace('03,10', '04,'), row.replace('03,10', '33,10'),
    row.replace('03,10,12', '04,10,9'), row.replace('03,', '04,').replace('00700', '12345')]) {
    assert.throws(() => parseCsvCandles(csv + '\n' + bad, 20, '00700'))
  }
})

function fixture(t) {
  mkdirSync('.tmp', { recursive: true })
  const root = mkdtempSync(resolve('.tmp/kline-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  for (const dir of ['config', 'cache/data', 'src/data']) mkdirSync(join(root, dir), { recursive: true })
  writeFileSync(join(root, 'config/config.yaml'), "stocks: ['00700', 'TEST']\n")
  writeFileSync(join(root, 'cache/data/00700.csv'), csv)
  return root
}

test('missing configuration and missing or future bars never borrow another quote', t => {
  const projectRoot = fixture(t)
  const s = normalizeConfig({ projectRoot, configPath: join(projectRoot, 'missing') })
  assert.equal(buildBoardPayload(s, resolvePaths(s)).ok, false)
  const settings = normalizeConfig({ projectRoot })
  const load = () => buildBoardPayload(settings, resolvePaths(settings))
  const [cached, missing] = load().charts
  assert.equal(cached.stale, true)
  assert.equal(cached.lastClose, 11)
  assert.equal(missing.error, 'no-cache')
  writeFileSync(cached.csvPath, csv.replace('2024-01-03', '2999-01-03'))
  assert.equal(load().charts[0].error, 'read-failed')
  assert.equal(load().charts[0].lastClose, undefined)
})

function render(data) {
  let panel
  const react = {
    createElement: (type, props, ...children) => typeof type === 'function' ? type(props) : children.flat().join(' '),
    useMemo: fn => fn(), useEffect() {}, useCallback: fn => fn, useRef: current => ({ current }),
    useState: v => [v?.status === 'loading' ? { data, status: 'ok' } : typeof v === 'function' ? v() : v],
  }
  const slots = { inject: (_, fn) => fn(), register(meta, view) { if (meta.name === 'main') panel = view } }
  const load = mod => mod.factory(() => react).apply({ slots, effect() {} })
  runInNewContext(readFileSync(new URL('../kline-board/client.js', import.meta.url), 'utf8'),
    { window: { __ModuleLoader__: { load } } })
  return panel({})
}

test('partial refresh rejects cache-only responses in the host JSON and the panel', async t => {
  const projectRoot = fixture(t)
  writeFileSync(join(projectRoot, 'src/data/data_source.py'), `
from pathlib import Path
class DataSource:
    def __init__(self, config):
        self.cache_dir = Path("cache/data")
    def fetch_stock_data(self, code, days):
        if code == "TEST":
            (self.cache_dir / "TEST.csv").write_text("date,open,high,low,close,volume\\n2024-02-01,21,23,19,22,7")
        return [1]
`)
  const routes = {}
  const python = resolve(process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
  const pythonCommand = process.env.XBORDER_TEST_PYTHON || (existsSync(python) ? python : 'python')
  apply({ webServer: { register: r => { routes[r.path] = r.handler } }, logger: {},
    effect(fn) { const stop = fn(); if (stop) t.after(stop) } }, { projectRoot, pythonCommand })
  async function call(path, method = 'GET') {
    let body
    await routes['/kline-board/' + path]({ method, headers: {} },
      { writeHead() {}, end(text) { body = JSON.parse(text) } })
    return body
  }
  assert.equal((await call('refresh', 'POST')).ok, true)
  let job
  for (let i = 0; i < 150; i++) {
    job = (await call('refresh')).job
    if (job.state !== 'running') break
    await wait(50)
  }
  assert.equal(job.state, 'done', job.message)
  assert.equal(job.failed.length, 1)
  const data = await call('board')
  const [failed, fresh] = data.charts
  assert.equal(failed.error, 'refresh-failed')
  assert.equal(failed.stale, true)
  assert.equal(failed.lastClose, undefined)
  assert.equal(failed.candles, undefined)
  assert.equal(fresh.lastClose, 22)
  const panel = render(data)
  assert.match(panel, /刷新失败，暂停展示。缓存截至 2024-01-03/)
  assert.match(panel, /未确认缓存写入/)
  assert.doesNotMatch(panel, /11\.00/)
  assert.match(panel, /22\.00/)
})
