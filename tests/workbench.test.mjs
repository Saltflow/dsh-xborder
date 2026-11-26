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

test('DCF chart separates the quotation and the short first period on the time axis', () => {
  const points = [
    {year: 2026, date: '2026-11-23', value: 3},
    {year: 2026, date: '2026-12-31', value: 2},
    {year: 2027, date: '2027-12-31', value: 1},
  ]
  const tree = harness().render('DriverDcfBeamChart', {t: k => k, summary: {
    asOf: points[0].date, driverModel: {dcfPaths: {hurdle: {base: points}}},
  }})
  const line = find(tree, node => node.props.className === 'xb-beam-line xb-beam-base')
  const x = Array.from(line.props.d.matchAll(/[ML]([\d.]+),/g), match => Number(match[1]))
  assert.equal(x.length, 3)
  assert.ok(Math.abs((x[1]-x[0])/(x[2]-x[1]) - 38/365) < 0.001)
  assert.ok(text(tree).includes('2026-11-23'))
  assert.ok(text(tree).includes('2027-12-31'))
})

test('Host summary preserves paired TTM provenance without inventing missing fields', () => {
  const notes = {
    ttm_period_end: '2026-09-30',
    ttm_notice_date: '2026-10-30',
    ttm_update_date: '2026-10-30 09:00:00',
    ttm_basis: '滚动十二个月：上年完整年报 + 本年同期累计 − 上年同期累计',
    ttm_components: 'FY2025；2026Q3；2025Q3',
    ttm_point_in_time_warning: '报告期不等于披露日，也不代表报价日现金余额。',
  }
  const run = source_notes => host.summarize({ ...payload, target: { ...payload.target, source_notes } })
  assert.deepEqual(run(notes).ttmProvenance, {
    periodEnd: notes.ttm_period_end, noticeDate: notes.ttm_notice_date,
    updateDate: notes.ttm_update_date, basis: notes.ttm_basis,
    components: notes.ttm_components, pointInTimeWarning: notes.ttm_point_in_time_warning,
  })
  for (const missing of [undefined, null, {}, {ttm_period_end: '未知', ttm_notice_date: '  ', ttm_update_date: 123}]) {
    assert.equal(run(missing).ttmProvenance, null)
  }
  assert.deepEqual(run({ttm_period_end:'未知', ttm_notice_date:'', ttm_update_date:0,
    ttm_basis:'完整年报回退'}).ttmProvenance, {
      periodEnd:null, noticeDate:null, updateDate:null, basis:'完整年报回退',
      components:null, pointInTimeWarning:null,
    })
})

test('Page and parameter section show TTM provenance in the component harness', async () => {
  const notes = {ttm_period_end:'2026-09-30', ttm_notice_date:'2026-10-30',
    ttm_update_date:'2026-10-30', ttm_basis:'完整年报回退',
    ttm_components:'FY2025 年报', ttm_point_in_time_warning:'报告期不等于报价日现金余额'}
  const mapped = {...host.summarize({...payload, target:{...payload.target, source_notes:notes}}),
    driverModel:null, buyPrice:1, valuationBasis:'model'}
  const h = harness(async (url) => url.includes('/xborder/cached')
    ? {ok:true, json:async()=>({ok:true,entries:[]})}
    : {ok:true, json:async()=>({ok:true,summary:mapped})})
  let tree = h.render('Page', {locale:'zh-CN'})
  find(tree, n => n.type === 'form' && n.props.className === 'xb-form').props.onSubmit({preventDefault(){}})
  await tick()
  tree = h.render('Page', {locale:'zh-CN'})
  assert.ok(text(tree).includes('TTM 时点提示'))
  assert.ok(text(tree).includes(notes.ttm_point_in_time_warning))
  const panel = find(tree, n => typeof n.type === 'function' && n.type.name === 'ParamsPanel')
  assert.ok(panel, 'Page should include its real parameter panel element')
  const renderedPanel = panel.type(panel.props)
  assert.ok(text(renderedPanel).includes('报告期截止日：2026-09-30'))
  assert.ok(text(renderedPanel).includes('披露日期：2026-10-30'))
  assert.ok(text(renderedPanel).includes('完整年报回退'))
  assert.ok(text(renderedPanel).includes(notes.ttm_point_in_time_warning))
})

test('Page keeps the TTM warning visible when the driver model is active', async () => {
  const notes = {ttm_period_end:'2026-09-30', ttm_notice_date:'2026-10-30',
    ttm_update_date:'2026-10-31', ttm_basis:'滚动十二个月',
    ttm_components:'FY2025 + 2026Q3 − 2025Q3',
    ttm_point_in_time_warning:'报告期不等于报价日现金余额'}
  const mapped = host.summarize({...payload, target:{...payload.target,source_notes:notes}})
  assert.equal(mapped.driverModel.status, 'ok')
  const h = harness(async url => url.includes('/xborder/cached')
    ? {ok:true,json:async()=>({ok:true,entries:[]})}
    : {ok:true,json:async()=>({ok:true,summary:mapped})})
  let tree = h.render('Page', {locale:'zh-CN'})
  find(tree, n => n.type === 'form' && n.props.className === 'xb-form').props.onSubmit({preventDefault(){}})
  await tick(); tree = h.render('Page', {locale:'zh-CN'})
  const warning = find(tree, n => n.type === 'section' && n.props.role === 'note' && text(n).includes('TTM 时点提示'))
  assert.ok(warning)
  assert.ok(text(warning).includes(notes.ttm_point_in_time_warning))
  assert.ok(text(warning).includes(notes.ttm_period_end))
  assert.ok(text(warning).includes(notes.ttm_notice_date))
  assert.ok(text(warning).includes(notes.ttm_update_date))
  const detail = find(warning, n => n.type === 'details' && text(n).includes(notes.ttm_components))
  assert.ok(detail, 'component provenance should be available in expandable details')
  assert.ok(find(detail, n => n.type === 'summary'), 'details should have a visible expansion label')
})

test('terminal summary only describes valid explicit valuation modes', () => {
  const summarize = (base, valuationBasis = 'model') => host.summarize({
    valuation_basis: valuationBasis,
    valuations: base === undefined ? {} : { base },
    target: {},
  })
  for (const value of [summarize(undefined), summarize({}),
    summarize({ terminal_mode: 'mystery', cash_flow_basis: 'dps', perpetual_growth: .025 }),
    summarize({ terminal_mode: 'perpetual', cash_flow_basis: 'other', perpetual_growth: .025 }),
    summarize({ terminal_mode: 'nuclear_lifecycle', cash_flow_basis: 'fcff' }),
    summarize({ terminal_mode: 'perpetual', cash_flow_basis: 'dps', perpetual_growth: .025 }, 'unavailable')]) {
    assert.equal(value.terminalBasis, null)
    assert.equal(value.terminalMode, null)
    assert.equal(value.cashFlowBasis, null)
  }
  const bank = summarize({ terminal_mode: 'perpetual', cash_flow_basis: 'dps', perpetual_growth: .025 })
  assert.equal(bank.terminalBasis, 'DPS 永续 DCF（g=2.5%）')
  assert.equal(bank.terminalMode, 'perpetual')
  const noGrowth = summarize({ terminal_mode: 'perpetual', cash_flow_basis: 'dps' })
  assert.equal(noGrowth.terminalBasis, 'DPS 永续 DCF（g 未提供）')
  assert.ok(!noGrowth.terminalBasis.includes('2.5%'))
  assert.equal(summarize({ terminal_mode: 'perpetual', cash_flow_basis: 'dps', perpetual_growth: true }).terminalBasis, noGrowth.terminalBasis)
  assert.equal(summarize({ terminal_mode: 'perpetual', cash_flow_basis: 'dps', perpetual_growth: 0 }).terminalBasis, 'DPS 永续 DCF（g=0%）')
  assert.equal(summarize({ terminal_mode: 'equity_reinvestment', cash_flow_basis: 'fcfe', perpetual_growth: .02 }).terminalBasis, 'FCFE 代理 永续 DCF（g=2%）')
  assert.equal(summarize({ terminal_mode: 'exhaustible', cash_flow_basis: 'fcff' }).terminalBasis, 'FCFF 代理 有限储量 DCF')
  assert.equal(summarize({ terminal_mode: 'nuclear_lifecycle', cash_flow_basis: 'fcfe' }).terminalBasis, '核电投产表 · 有限期股东现金流（含融资估算）')
  for (const basis of ['fcff', 'fcfe', 'dps']) {
    const coal = summarize({ terminal_mode: 'coal_finite', cash_flow_basis: basis, perpetual_growth: .025 })
    assert.match(coal.terminalBasis, /煤炭有限储量 DCF（含非煤约定尾值）/)
    assert.ok(!coal.terminalBasis.includes('永续'))
    assert.ok(!coal.terminalBasis.includes('g='))
    assert.equal(coal.finiteDistributions, basis === 'dps')
  }
})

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
    const invalid = await fetch(`http://127.0.0.1:${server.address().port}/xborder/recalculate`, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-xborder-client': 'web' },
      body: JSON.stringify({ ...workspace.recipe, hurdles: [-1] }),
    })
    assert.equal(invalid.status, 422)
    assert.equal((await invalid.json()).error, 'invalid-experiment')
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
  const anchored = c.parameterView({key:'volume_growth',unit:'%',display:{label:'年化开采能力',unit:'百万桶油当量/年',scale:790,offset:1}}, 'oil_gas', summary)
  assert.equal(anchored.scale, 790)
  assert.equal(anchored.unit, '百万桶油当量/年')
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

test('coal plan editor sends per-scenario input without inserting amounts', () => {
  const calls = [], h = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const coal = JSON.parse(JSON.stringify(workspace))
  coal.recipe.model_id = 'coal'
  coal.recipe.parameters = { low: {}, base: {}, high: {} }
  coal.recipe.project_inputs = {}
  coal.model = { name: '煤炭有限储量', parameters: [], formulas: [], required: '资料' }
  coal.defaults = { low: {}, base: {}, high: {} }
  coal.coal_template = Object.fromEntries(['low','base','high'].map(s => [s, { coal_reserve_inputs: { reserves_tonnes: null } }]))
  const props = { workspace: coal, summary, onResult() {}, onDirty() {} }
  let tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '生成空白煤炭输入模板').props.onClick()
  tree = h.render('ValuationWorkbench', props)
  const editor = find(tree, n => n.props['aria-label'] === '煤炭分部资料 JSON')
  const data = JSON.parse(editor.props.value)
  assert.equal(data.base.coal_reserve_inputs.reserves_tonnes, null)
  data.base.coal_reserve_inputs.reserves_tonnes = 100
  editor.props.onChange({ target: { value: JSON.stringify(data) } })
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  assert.equal(calls[0].project_inputs.base.coal_reserve_inputs.reserves_tonnes, 100)
  assert.equal(calls[0].project_inputs.low.coal_reserve_inputs.reserves_tonnes, null)
})

test('default coal plan can be edited in real units without changing other scenarios', () => {
  const calls = [], view = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const editor = JSON.parse(JSON.stringify(workspace))
  editor.recipe.model_id = 'coal'
  editor.model = { name: '煤炭', parameters: [], formulas: [], required: '储量' }
  editor.recipe.parameters = editor.defaults = {low:{}, base:{}, high:{}}
  const initial = {basis:'fcfe_total', currency:'CNY', reserves_as_of:'2026-09-30', reserves_tonnes:9e6,
    annual_plan:[{year:2027, production_tonnes:4e6, coal_cash_per_tonne:85, noncoal_cash:5e8}],
    noncoal_tail_value:2e9, sources:{noncoal_cash:'分部现金估计'}}
  editor.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(sc => [sc, {coal_reserve_inputs:structuredClone(initial)}]))
  const props = {workspace:editor,summary,onResult(){},onDirty(){}}
  let tree = view.render('ValuationWorkbench', props)
  const cash = find(tree, n => n.props['aria-label'] === '基准 2027 非煤现金')
  assert.equal(cash.props.value, 5)
  cash.props.onChange({target:{value:'4.25'}})
  tree = view.render('ValuationWorkbench', props)
  find(tree, n => n.type==='button' && text(n)==='计算并更新全部图表').props.onClick()
  const edited = calls[0].project_inputs
  assert.equal(edited.base.coal_reserve_inputs.annual_plan[0].noncoal_cash, 4.25e8)
  assert.match(edited.base.coal_reserve_inputs.sources.noncoal_cash,/用户调整.*分部现金估计/)
  assert.deepEqual(edited.low.coal_reserve_inputs, initial)
})

test('mineral reserve edits keep physical units and isolate deposits and scenarios', () => {
  const calls = [], view = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const editor = structuredClone(workspace)
  editor.recipe.model_id = 'mineral_mining'
  editor.model = { name: '分矿种', parameters: [], formulas: [], required: '资料' }
  editor.recipe.parameters = editor.defaults = {low:{}, base:{}, high:{}}
  const plan = {basis:'fcfe_total', currency:'CNY', sources:{}, annual_plan:[{year:2027,noncoal_cash:17}],
    deposits:['铜矿原矿吨','金矿原矿吨'].map((unit_label,i) => ({id:'矿'+i, unit_label, reserves_tonnes:10, sources:{},
      annual_plan:[{year:2027,production_tonnes:2,coal_cash_per_tonne:3}]}))}
  editor.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(s => [s,{mineral_reserve_inputs:structuredClone(plan)}]))
  const props = {workspace:editor,summary,onResult(){},onDirty(){}}
  let tree = view.render('ValuationWorkbench', props)
  find(tree, n => n.props['aria-label'] === '基准 2027 采量 金矿原矿吨').props.onChange({target:{value:'1.25'}})
  tree = view.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  const edited = calls[0].project_inputs
  assert.equal(edited.base.mineral_reserve_inputs.deposits[1].annual_plan[0].production_tonnes, 1.25)
  assert.deepEqual(edited.base.mineral_reserve_inputs.deposits[0],plan.deposits[0])
  assert.deepEqual(edited.high.mineral_reserve_inputs,plan)
})

test('investor tax and ROIC inputs replay without changing gross assumptions', () => {
  const calls = [], h = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const props = { workspace, summary: { ...summary, symbol: '00883.HK', generatedAt: '2026-11-22' }, onResult() {}, onDirty() {} }
  let tree = h.render('ValuationWorkbench', props)
  const select = nodes(tree).find(n => n.type === 'select' && nodes(n).some(x => x.type === 'option' && x.props.value === 'sh_connect/h_share'))
  select.props.onChange({target:{value:'sh_connect/h_share'}})
  tree = h.render('ValuationWorkbench', props)
  nodes(tree).find(n => n.type === 'input' && n.props.type === 'checkbox').props.onChange({target:{checked:true}})
  find(tree, n => n.props['aria-label'] === 'ROIC 数据及来源 JSON').props.onChange({target:{value:'{"currency":"CNY"}'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  assert.deepEqual(calls[0].investor_tax, {channel:'sh_connect',security_type:'h_share',as_of:'2026-11-22',assume_forecast_dividends:true})
  assert.deepEqual(calls[0].roic_inputs, {currency:'CNY'})
  assert.deepEqual(calls[0].parameters, workspace.recipe.parameters)
})

test('historical tax reference can run without replacing main valuation', async () => {
  const calls = [], results = [], h = harness((url, options) => new Promise(resolve => calls.push({body:JSON.parse(options.body), resolve})))
  const props = {workspace, summary:{...summary,symbol:'0939.HK',generatedAt:'2026-11-22'}, onResult:r => results.push(r), onDirty(){}}
  let tree = h.render('ValuationWorkbench', props)
  const select = nodes(tree).find(n => n.type === 'select' && nodes(n).some(x => x.type === 'option' && x.props.value === 'sh_connect/h_share'))
  select.props.onChange({target:{value:'sh_connect/h_share'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree,n => n.type === 'button' && text(n) === '只计算历史股息扣税参考').props.onClick()
  assert.equal(calls[0].body.action, 'tax_reference')
  calls[0].resolve({ok:true,json:async()=>({ok:true,workbench:{tax_reference:{available:false,reason:'无预测',historical:{available:true,year:2025,dividend_basis:'historical_dividend_proxy',gross_dividend:.5,domestic_withholding:.1,after_domestic_withholding:.4,gross_dividend_quote:.5,after_domestic_withholding_quote:.4,source:'test'}}}})})
  await tick()
  tree = h.render('ValuationWorkbench', props)
  assert.ok(text(tree).includes('历史财报每股股息代理'))
  assert.equal(results.length,0)
  find(tree,n => n.props['aria-label'] === '公告每股股息').props.onChange({target:{value:'0.3887'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree,n => n.props['aria-label'] === '公告期间').props.onChange({target:{value:'2025年度'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree,n => n.props['aria-label'] === '公告来源').props.onChange({target:{value:'official source'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree,n => n.type === 'button' && text(n) === '只计算历史股息扣税参考').props.onClick()
  assert.equal(calls[1].body.dividend_input.gross_dividend,.3887)
  assert.equal(calls[1].body.dividend_input.dividend_basis,'paid_dividend')
  assert.equal(calls[1].body.dividend_input.source,'official source')
})

test('standalone project IRR keeps unavailable company valuation untouched', async () => {
  const calls = [], results = [], dirty = []
  const h = harness((url, options) => new Promise(resolve => calls.push({body: JSON.parse(options.body), signal: options.signal, resolve})))
  const nuclear = JSON.parse(JSON.stringify(workspace))
  nuclear.recipe.model_id = 'nuclear'
  nuclear.recipe.parameters = { low: {}, base: {}, high: {} }
  nuclear.model = { name: '核电', parameters: [], formulas: [], required: '资料' }
  nuclear.defaults = { low: {}, base: {}, high: {} }
  nuclear.prices = {}; nuclear.traces = {}
  nuclear.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(sc =>
    [sc, { units: [{id: 'unit', commercial_date: '2027-04'}], transaction: {} }]))
  const props = {workspace: nuclear, summary: {...summary, valuationBasis: 'unavailable', buyPrice: null},
    onResult: result => results.push(result), onDirty: value => dirty.push(value)}
  let tree = h.render('ValuationWorkbench', props)
  assert.ok(text(tree).includes('尚无可用公司估值'))
  assert.ok(!text(tree).includes('已计算的今日价值'))
  const cash = { source: 'synthetic probe', basis: 'equity', currency: 'CNY', complete_lifecycle: true,
    annual_cashflows: [{year: 2025, amount: -100}, {year: 2026, amount: 110}] }
  find(tree, n => n.props['aria-label'] === '基准 unit 独立项目现金流 JSON').props.onChange({target:{value:JSON.stringify(cash)}})
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '独立计算项目收益率').props.onClick()
  assert.equal(calls[0].body.action, 'project_returns')
  assert.equal(calls[0].body.snapshot.id, nuclear.recipe.snapshot.id)
  assert.deepEqual(calls[0].body.project_inputs.base.units[0].project_cashflows, cash)
  assert.deepEqual(Object.keys(calls[0].body.project_inputs).sort(), ['base','high','low'])
  calls[0].resolve({ok:true,json:async()=>({ok:true,workbench:{project_returns:{base:[{id:'unit',status:'ok',irr:.1,basis:'equity',currency:'CNY',source:'synthetic probe'}],low:[],high:[]},note:'项目收益不等于公司收益'}})})
  await tick(); tree = h.render('ValuationWorkbench', props)
  assert.ok(text(tree).includes('10.00%'))
  assert.ok(text(tree).includes('synthetic probe'))
  assert.equal(results.length, 0)
  assert.equal(dirty.at(-1), true)
  find(tree, n => n.props['aria-label'] === '基准 unit 独立项目现金流 JSON').props.onChange({target:{value:'{invalid'}})
  tree = h.render('ValuationWorkbench', props)
  assert.ok(!text(tree).includes('10.00%'))
  find(tree, n => n.type === 'button' && text(n) === '独立计算项目收益率').props.onClick()
  tree = h.render('ValuationWorkbench', props)
  assert.equal(calls.length, 1)
  assert.ok(text(tree).includes('现金流 JSON 格式不正确'))
  find(tree, n => n.props['aria-label'] === '基准 unit 独立项目现金流 JSON').props.onChange({target:{value:JSON.stringify(cash)}})
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '独立计算项目收益率').props.onClick()
  find(tree, n => n.props['aria-label'] === '基准 unit 独立项目现金流 JSON').props.onChange({target:{value:''}})
  assert.equal(calls[1].signal.aborted, true)
  calls[1].resolve({ok:true,json:async()=>({ok:true,workbench:{project_returns:{base:[{id:'unit',status:'ok',irr:.1}],low:[],high:[]}}})})
  await tick(); tree = h.render('ValuationWorkbench', props)
  assert.ok(!text(tree).includes('10.00%'))
  assert.equal(results.length, 0)
})

test('zero company valuation remains a valid displayed value', () => {
  const h = harness()
  const zero = JSON.parse(JSON.stringify(workspace))
  zero.prices = { low: {}, base: { '0.07': 0 }, high: {} }
  zero.traces = {}
  const tree = h.render('ValuationWorkbench', { workspace: zero, summary: { ...summary, valuationBasis: 'model', buyPrice: 0 }, onResult() {}, onDirty() {} })
  assert.ok(text(tree).includes('已计算的今日价值'))
  assert.ok(!text(tree).includes('尚无可用公司估值'))
  assert.ok(text(tree).includes('0.00'))
})

test('model switch does not reuse incompatible source inputs', () => {
  const calls = [], h = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const prior = JSON.parse(JSON.stringify(workspace))
  prior.recipe.roic_inputs = {currency:'CNY'}
  prior.recipe.project_inputs = {base:{coal_reserve_inputs:{}}}
  const tree = h.render('ValuationWorkbench', {workspace:prior, summary, onResult(){}, onDirty(){}})
  find(tree, n => n.props['aria-label'] === '估值模型').props.onChange({target:{value:'nuclear'}})
  assert.deepEqual(calls[0].project_inputs, {})
  assert.equal(calls[0].roic_inputs, null)
})

test('nuclear manual cost does not reuse source and standalone cashflow is submitted', () => {
  const calls = [], h = harness((url, options) => { calls.push(JSON.parse(options.body)); return new Promise(() => {}) })
  const nuclear = JSON.parse(JSON.stringify(workspace))
  nuclear.recipe.model_id = 'nuclear'
  nuclear.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(sc =>
    [sc,{ units:[{id:'unit',commercial_date:'2027-04',remaining_capex_cny:10,cost_source:'old source'}], transaction:{} }]))
  const props = {workspace:nuclear,summary,onResult(){},onDirty(){}}
  let tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.props['aria-label'] === '基准 unit remaining_capex_cny').props.onChange({target:{value:'12'}})
  tree = h.render('ValuationWorkbench', props)
  assert.equal(find(tree, n => n.props['aria-label'] === '基准 unit cost_source').props.value, '')
  find(tree, n => n.props['aria-label'] === '基准 unit 独立项目现金流 JSON').props.onChange({target:{value:'{"source":"user assumptions","basis":"equity","currency":"CNY","complete_lifecycle":true,"annual_cashflows":[{"year":2026,"amount":-100},{"year":2027,"amount":110}]}'}})
  tree = h.render('ValuationWorkbench', props)
  find(tree, n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  const unit = calls[0].project_inputs.base.units[0]
  assert.equal(unit.remaining_capex_cny, 12)
  assert.equal(unit.cost_source, undefined)
  assert.ok(unit.manual_override_fields.includes('remaining_capex_cny'))
  assert.equal(unit.project_cashflows.basis, 'equity')
})
