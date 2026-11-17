import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
import { spawnSync } from 'node:child_process'
import { test } from 'node:test'
import { __test as host, apply } from '../index.js'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'

const python = process.env.XBORDER_TEST_PYTHON || (process.platform === 'win32' ? '.venv/Scripts/python.exe' : 'python')
const fixture = spawnSync(python, ['-B', '-c', `import json
from tests.test_workbench import bundle
from xborder.cli import _bundle_json
print(json.dumps(_bundle_json(bundle())))`], {
  encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
})
assert.equal(fixture.status, 0, fixture.stderr)
const payload = JSON.parse(fixture.stdout)
const workspace = payload.workbench
const summary = host.summarize(payload)
const source = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8')

function harness(fetcher = async () => { throw Error('unexpected request') }) {
  const state = [], refs = [], deps = []
  let cursor = 0, effects = [], client
  const react = {
    createElement: (type, props, ...children) => ({ type, props: props || {}, children: children.flat(Infinity) }),
    useState: initial => {
      const i = cursor++; if (!(i in state)) state[i] = typeof initial === 'function' ? initial() : initial
      return [state[i], value => { state[i] = typeof value === 'function' ? value(state[i]) : value }]
    },
    useRef: initial => { const i = cursor++; return refs[i] ||= { current: initial } },
    useEffect: (effect, next = []) => {
      const i = cursor++
      if (!deps[i] || next.some((v,j) => v !== deps[i][j])) { deps[i] = next; effects.push(effect) }
    },
    useMemo: f => f(), useCallback: f => f,
  }
  vm.runInNewContext(source, { window: { __ModuleLoader__: { load: ({ factory }) => { client = factory(() => react) } } },
    fetch: fetcher, AbortController, console, Blob, URL })
  return { client, render: (name, props) => {
    cursor = 0; effects = []
    let tree = client.__test[name](props)
    const pending = effects; effects = []; pending.forEach(f => f())
    cursor = 0; tree = client.__test[name](props)
    return tree
  } }
}
function nodes(tree) {
  if (!tree || typeof tree !== 'object') return []
  return [tree, ...(tree.children || []).flatMap(nodes)]
}
const text = n => (n?.children || []).map(c => typeof c === 'object' ? text(c) : String(c ?? '')).join('')
const find = (tree, predicate) => nodes(tree).find(predicate)
const tick = () => new Promise(resolve => setImmediate(resolve))

test('controls display active parameters and Python hurdle values', () => {
  const h = harness()
  const tree = h.render('ValuationWorkbench', { workspace, summary, onResult() {}, onDirty() {} })
  assert.ok(text(tree).includes('估值工作台'))
  assert.ok(nodes(tree).some(n => n.props['aria-label'] === '基准 净利率'))
  assert.ok(!nodes(tree).some(n => n.props['aria-label'] === '基准 派息率'))
  assert.ok(text(tree).includes(workspace.prices.base['0.07'].toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })))
  assert.ok(!h.client.__test.HeatmapChart)
})

test('edited inputs go to snapshot replay; stale responses cannot replace results', async () => {
  const calls = [], results = [], dirty = []
  const h = harness((url, options) => new Promise(resolve => calls.push({ url, options, resolve })))
  const props = { workspace, summary, onResult: r => results.push(r), onDirty: d => dirty.push(d) }
  let tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.props['aria-label'] === '基准 净利率').props.onChange({ target: { value: '17' } })
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  const sent = JSON.parse(calls[0].options.body)
  assert.equal(calls[0].url, '/xborder/recalculate')
  assert.equal(sent.parameters.base.net_margin, .17)
  assert.equal(sent.snapshot.id, workspace.recipe.snapshot.id)
  find(tree, n => n.props['aria-label'] === '基准 净利率').props.onChange({ target: { value: '19' } })
  assert.equal(calls[0].options.signal.aborted, true)
  calls[0].resolve({ ok: true, json: async () => ({ ok: true, summary, workbench: workspace }) })
  await tick(); assert.equal(results.length, 0)
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  calls[1].resolve({ ok: false, json: async () => ({ ok: false, message: '公式不适用' }) })
  await tick(); tree = h.render('ValuationWorkbench', props)
  assert.equal(results.length, 0)
  assert.ok(dirty.includes(true)); assert.ok(text(tree).includes('公式不适用'))
})

test('missing history points create separate curve segments and no zero dot', () => {
  const h = harness()
  const tree = h.render('KpiLineChart', { label: 'fixture', unit: 'CNY', points: [
    { period: '1', value: 10 }, { period: '2', value: null }, { period: '3', value: 20 },
  ] })
  const path = find(tree, n => n.type === 'path').props.d
  assert.equal((path.match(/M/g) || []).length, 2)
  assert.equal(nodes(tree).filter(n => n.type === 'circle').length, 2)
})


test('Host -> Python -> report/summary replay uses the same fixed snapshot', async () => {
  const routes = new Map()
  const cache = fs.mkdtempSync(path.join(os.tmpdir(), 'xborder-replay-test-'))
  const server = http.createServer((req, res) => {
    const handler = routes.get(req.url)
    if (!handler) { res.writeHead(404); res.end(); return }
    void handler(req, res)
  })
  const ctx = { webServer: { register: route => { routes.set(route.path, route.handler); return () => {} } },
    effect: f => f(), logger: { info() {}, warn() {} } }
  apply(ctx, { pythonCommand: path.resolve(python), cacheDir: cache })
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
  try {
    const response = await fetch(`http://127.0.0.1:${server.address().port}/xborder/recalculate`, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-xborder-client': 'web' },
      body: JSON.stringify(workspace.recipe),
    })
    const result = await response.json()
    assert.equal(response.status, 200, JSON.stringify(result))
    assert.equal(result.ok, true)
    assert.equal(result.workbench.recipe.snapshot.id, workspace.recipe.snapshot.id)
    assert.equal(result.summary.buyPrice, result.workbench.prices.base['0.07'])
    assert.ok(result.report.includes(result.workbench.result_id))
    assert.equal(fs.existsSync(path.join(cache, 'research-index.json')), false)
  } finally {
    await new Promise(resolve => server.close(resolve))
    assert.ok(path.resolve(cache).startsWith(path.resolve(os.tmpdir()) + path.sep))
    fs.rmSync(cache, { recursive: true })
  }
})


test('hurdle curve places unequal rate intervals on a numeric axis', () => {
  const h = harness()
  const tree = h.render('KpiLineChart', { label: 'hurdles', unit: 'CNY', points: [
    { x: .05, period: '5%', value: 30 }, { x: .07, period: '7%', value: 20 }, { x: .15, period: '15%', value: 10 },
  ] })
  const dots = nodes(tree).filter(n => n.type === 'circle').map(n => n.props.cx)
  assert.ok(Math.abs((dots[1] - dots[0]) / (dots[2] - dots[0]) - .2) < 1e-10)
})

test('physical units roundtrip and unrestricted slider travel', () => {
  const c = harness().client.__test
  const summary = { industry: { tier2: { metrics: [
    { key: 'realized_oil_price_usd_bbl', latest: 66.47 },
    { key: 'net_production_mmboe', latest: 777.3 },
  ] } } }
  const oil = c.parameterView({key:'price_factor',unit:'倍'}, 'oil_gas', summary)
  assert.equal(oil.unit, 'USD/bbl')
  assert.equal(c.toDisplay(1, oil), 66.47)
  assert.ok(Math.abs(c.fromDisplay(50, oil) * 66.47 - 50) < 1e-12)
  const volume = c.parameterView({key:'volume_growth',unit:'%'}, 'oil_gas', summary)
  assert.equal(c.fromDisplay(777.3, volume), 0)
  assert.equal(c.toDisplay(0, volume), 777.3)
  assert.equal(c.sliderTravel([40,60,80], 250).max, 250)
  assert.equal(c.sliderTravel([40,60,80], -100).min, -100)
})

test('scenario tabs preserve edits; unchanged rounded defaults retain exact recipe values', () => {
  const calls = []
  const h = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const props = { workspace, summary, onResult() {}, onDirty() {} }
  let tree = h.render('ValuationWorkbench', props)
  assert.ok(!nodes(tree).some(n => n.props['aria-label'] === '悲观 净利率'))
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  assert.deepEqual(calls[0].parameters, workspace.recipe.parameters)
  find(tree, n => n.props.role === 'tab' && text(n) === '悲观').props.onClick()
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.props['aria-label'] === '悲观 净利率').props.onChange({target:{value:'-3'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.props.role === 'tab' && text(n) === '基准').props.onClick()
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  assert.equal(calls[1].parameters.low.net_margin, -.03)
  assert.deepEqual(calls[1].parameters.base, workspace.recipe.parameters.base)
  assert.ok(!text(tree).includes('7.000000000000001'))
  assert.ok(!text(tree).includes('企业现金流代理折现率'))
})

test('project and trace siblings have unique keys across repeated edits', () => {
  const nuclear = JSON.parse(JSON.stringify(workspace))
  nuclear.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(sc =>
    [sc,{ units:[{id:'unit',commercial_date:'2027-04'}], transaction:{} }]))
  const h = harness(), props = { workspace:nuclear, summary, onResult() {}, onDirty() {} }
  for (let i=0; i<5; i++) {
    const tree = h.render('ValuationWorkbench', props)
    const keys = tree.children.filter(n => n?.props?.key != null).map(n => n.props.key)
    assert.equal(new Set(keys).size, keys.length)
    assert.equal(nodes(tree).filter(n => n.type === 'details' && n.props.className === 'xb-project-editor').length,1)
    find(tree, n => n.props['aria-label'] === '基准 unit commercial_date').props.onChange({target:{value:`202${i+7}-04`}})
  }
})


test('annual editor uses real years and collapses without discarding values', () => {
  const calls = [], h = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const props = {workspace,summary,onResult(){},onDirty(){}}
  let tree = h.render('ValuationWorkbench',props)
  find(tree,n=>n.type==='button' && text(n)==='编辑逐年路径').props.onClick()
  tree=h.render('ValuationWorkbench',props)
  const field=nodes(tree).find(n=>n.type==='input' && /^基准 收入增速 \d{4}$/.test(n.props['aria-label'] || ''))
  assert.ok(field)
  field.props.onChange({target:{value:'-5'}})
  tree=h.render('ValuationWorkbench',props)
  find(tree,n=>n.type==='button' && text(n)==='收起逐年输入').props.onClick()
  tree=h.render('ValuationWorkbench',props)
  assert.ok(text(tree).includes('已配置 7 年路径'))
  find(tree,n=>n.type==='button' && text(n)==='计算并更新全部图表').props.onClick()
  assert.equal(calls[0].parameters.base.revenue_growth[0],-.05)
  assert.equal(calls[0].parameters.base.revenue_growth.length,7)
})
