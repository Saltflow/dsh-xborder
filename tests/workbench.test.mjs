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

for (const scope of ['parent', 'consolidated', 'rejected']) {
test(`SEC ROE scope survives report, summary and panel: ${scope}`, () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from tests.test_sec_roe_scope import scope_bundle
from xborder.cli import _bundle_json
from xborder.report import render_report
b = scope_bundle('${scope}')
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout), view = host.summarize(data.payload)
  const c = data.payload.caveats.find(c => c.code === 'SEC_ROE_SCOPE')
  const rendered = text(harness().render('CaveatBanner', { caveats: view.caveats }))
  assert.ok(rendered.includes(c.user_text) && data.report.includes(c.user_text))
  assert.ok(c.reason && c.source && c.as_of)
  assert.equal(view.buyPrice !== null, scope === 'parent')
  assert.equal(Object.keys(data.payload.workbench.prices || {}).length > 0, scope === 'parent')
})
}

for (const [missing, kind, stopped, excluded] of [[false, "statement", false], [true, "statement", false], [true, "coal", true], [false, "statement", false, true], [false, "coal", false, true]]) {
test(`debt receipt agrees in JSON report summary and panel: missing=${missing}, model=${kind}, excluded=${!!excluded}`, () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from tests.test_debt_evidence import debt_bundle
from xborder.cli import _bundle_json
from xborder.report import render_report
b = debt_bundle(${missing ? 'True' : 'False'}, '${kind}', excluded=${excluded ? 'True' : 'False'})
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout), view = host.summarize(data.payload)
  const c = data.payload.caveats.find(c => c.code === 'D01')
  const rendered = text(harness().render('CaveatBanner', { caveats: view.caveats }))
  assert.ok(rendered.includes(c.user_text) && data.report.includes(c.user_text))
  assert.ok(c.reason && c.source && c.as_of && c.replacement_input === null)
  assert.equal(data.payload.debt_used_by_model, kind === "coal")
  assert.equal(data.payload.debt_status, missing ? "unavailable" : "known")
  if (excluded) {
    assert.ok(c.original_input.excluded.some(x => x.name === '应付票据' && x.amount === 20 && x.reason))
    assert.ok(rendered.includes('排除科目：应付票据[004011001]=20') && rendered.includes('低估债务'))
  }
  assert.equal(view.buyPrice !== null, !stopped)
  assert.equal(Object.keys(data.payload.workbench.prices || {}).length > 0, !stopped)
})
}

for (const fault of ['', 'missing', 'conflict', 'partial', 'stale', 'source_failed']) {
test(`HK_SHARES disclosure agrees in JSON report and panel: ${fault || 'direct'}`, () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from tests.test_hk_shares import hk_bundle
from xborder.cli import _bundle_json
from xborder.report import render_report
b = hk_bundle('${fault}')
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout), view = host.summarize(data.payload)
  const c = data.payload.caveats.find(c => c.code === 'A02')
  const rendered = text(harness().render('CaveatBanner', { caveats: view.caveats }))
  assert.ok(rendered.includes(c.user_text) && data.report.includes(c.user_text))
  assert.ok(rendered.includes('HK_SHARES') && rendered.includes('观察日期未知'))
  assert.equal(view.buyPrice !== null, !fault)
  assert.equal(Object.keys(data.payload.workbench.prices || {}).length > 0, !fault)
})
}

for (const missing of [null, 'credit', 'nim', 'semiannual']) {
test(`bank operating disclosure agrees in JSON report and panel: ${missing}`, () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from tests.test_bank_operating import receipt_bundle
from xborder.cli import _bundle_json
from xborder.report import render_report
b = receipt_bundle(${missing ? `'${missing}'` : 'None'})
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout), view = host.summarize(data.payload)
  const rendered = text(harness().render('CaveatBanner', { caveats: view.caveats }))
  for (const code of ['B03', 'B04']) {
    const c = data.payload.caveats.find(c => c.code === code)
    assert.ok(rendered.includes(c.user_text) && data.report.includes(c.user_text))
    assert.ok(c.reason && c.source && c.as_of && c.policy)
  }
  assert.equal(view.buyPrice !== null, missing === null || missing === 'semiannual')
  if (missing === 'semiannual') {
    assert.equal(data.payload.caveats.find(c => c.code === 'B04').basis, 'semiannual')
    assert.ok(rendered.includes('NIM 为半年频，趋势粒度较粗'))
  } else if (missing) assert.equal(Object.keys(data.payload.workbench.prices || {}).length, 0)
})
}

for (const missing of [false, true]) {
test(`bank capital and dilution disclosure in report and panel, missing CET1=${missing}`, () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from tests.test_bank_capital import receipt_bundle
from xborder.cli import _bundle_json
from xborder.report import render_report
b = receipt_bundle(${missing ? 'True' : 'False'})
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout), summary = host.summarize(data.payload)
  const rendered = text(harness().render('CaveatBanner', { caveats: summary.caveats }))
  if (!missing) {
    assert.ok(rendered.includes('RWA 未披露，资本约束按内生资本增速近似'))
    assert.equal(data.payload.caveats.find(c => c.code === 'B01').status, 'approximated')
    assert.ok(data.payload.driver_model.projections.base.bridge.operating_path[0].capital_constraint.effective_growth > 0)
  }
  for (const code of ['B01', 'B02']) {
    const c = data.payload.caveats.find(c => c.code === code)
    assert.ok(rendered.includes(c.user_text) && data.report.includes(c.user_text))
    assert.ok(rendered.includes(c.source) && rendered.includes(c.as_of))
  }
  assert.equal(summary.buyPrice !== null, !missing)
  if (missing) assert.equal(Object.keys(data.payload.workbench.prices || {}).length, 0)
})
}

for (const mode of ['derived', 'conflict', 'missing']) {
test(`R03 ${mode} and R05 reuse agree in JSON, report and panel`, () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from dataclasses import replace
from datetime import date
from tests.test_report_batch2 import BankSource
from tests.test_workbench import bundle
from xborder.identity import known_company
from xborder.industry import bank_panel
from xborder.cli import _bundle_json
from xborder.report import render_report
b = bundle('bank', 'financial', True)
_bundle_json(b)
b.target.company = known_company('03968.HK')
b.industry['tier2'] = bank_panel(BankSource(), b.target.company, date(2026,12,2))
b.target.current_shares = b.target.latest.shares * 1.3
b.target.latest.sources['shares'] = 'eastmoney:TOTAL_SHARE' if '${mode}' == 'conflict' else 'derived:equity/BPS'
b.target.source_notes['shares_as_of'] = b.target.latest.period_end.isoformat()
if '${mode}' == 'missing':
    b.target.current_shares = None
    for y in b.target.years: y.sources['shares'] = 'derived:equity/BPS'
b = replace(b)
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout), s = host.summarize(data.payload)
  assert.equal(s.buyPrice !== null, mode === 'derived')
  assert.equal(data.payload.central !== null, mode === 'derived')
  assert.equal(Object.keys(data.payload.workbench.prices || {}).length > 0, mode === 'derived')
  const share = data.payload.caveats.find(c => c.code === 'A02')
  assert.equal(share.status, mode === 'derived' ? 'cross_check_unreliable' : mode)
  const banner = harness().render('CaveatBanner', { caveats: s.caveats })
  for (const code of ['A02', 'R05']) {
    const c = data.payload.caveats.find(c => c.code === code)
    assert.ok(text(banner).includes(c.user_text) && data.report.includes(c.user_text))
    if (c.source_detail?.display_text) {
      const detail = find(banner, n => n.type === 'details' && text(n).includes(c.source_detail.display_text))
      assert.ok(detail && data.report.includes(c.source_detail.display_text.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll("'", '&#x27;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')))
      assert.ok(!detail.props.open)
      assert.ok(!c.user_text.includes('http'))
    } else assert.ok(text(banner).includes(c.source) && text(banner).includes(c.as_of))
  }
})
}

test('bank tax policy remains visible in report and panel from the real JSON receipt', () => {
  const result = spawnSync(python, ['-B', '-c', `import json
from tests.test_workbench import bundle
from xborder.cli import _bundle_json
from xborder.report import render_report
b = bundle('bank', 'financial', True)
print(json.dumps(dict(payload=_bundle_json(b), report=render_report(b))))`], {
    encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
  })
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout)
  const receipt = data.payload.caveats.find(c => c.code === 'R04')
  const mapped = host.summarize(data.payload)
  const banner = harness().render('CaveatBanner', { caveats: mapped.caveats })
  for (const value of [receipt.user_text, receipt.source, receipt.as_of]) {
    assert.ok(text(banner).includes(value))
    assert.ok(data.report.includes(value))
  }
  assert.ok(receipt.user_text.includes('按 25% 税率假设估算'))
  assert.equal(data.payload.workbench.traces.base.years[0].calculation.tax_rate, .25)
})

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

test('caveats survive host mapping and render above report with three visible rows', () => {
  const caveats = Array.from({length: 4}, (_, i) => ({code: i ? 'A01' : 'A04', severity: 'warning',
    user_text: i ? '来源刷新失败，使用缓存；影响相关资料和估值。' : '缺少长期收入增长锚；已暂停估价。',
    action: i ? 'use_cache' : 'pause_valuation', affected: ['估价'], source: 'fixture://source', as_of: '2026-12-01'}))
  const summary = host.summarize({...payload, caveats, valuations: {}, valuation_basis: 'unavailable'})
  assert.deepEqual(summary.caveats, caveats)
  assert.equal(summary.buyPrice, null)
  const app = harness()
  const banner = app.render('CaveatBanner', {caveats: summary.caveats})
  assert.equal(banner.props.className, 'xb-caveats')
  assert.equal(banner.children.find(n => n.type === 'ul').children.length, 3)
  assert.equal(find(banner, n => n.type === 'details').props.open, undefined)
  for (const item of caveats) assert.ok(text(banner).includes(item.user_text))
  const report = app.render('MarkdownReport', {caveats, t: key => key,
    markdown: '<!-- xborder-caveats:start --><aside>duplicate</aside><!-- xborder-caveats:end -->\n# 正文'})
  assert.ok(find(report, n => n.type?.name === 'CaveatBanner'))
  assert.ok(!text(report).includes('duplicate'))
  assert.match(app.client.__test.CSS, /background:#fff4cc/)
  assert.match(app.client.__test.CSS, /details::details-content/)
  assert.equal(app.render('CaveatBanner', {caveats: []}), null)
})

test('A02 A03 A05 A06 engine receipts reach the panel without old prices', () => {
  const result = spawnSync(python, ['-X', 'utf8', '-c', `import json
from dataclasses import replace
from tests.test_workbench import bundle
from xborder.models import SHARE_ANOMALY_MARKER
from xborder.valuation import derive_assumptions
from xborder.config import Settings
from xborder.cli import _bundle_json
b = bundle()
b.target.current_shares = None
for y in b.target.years: y.flags.append(SHARE_ANOMALY_MARKER)
b.target.latest.cash = None
b.assumptions = derive_assumptions(b.target, Settings())
print(json.dumps(_bundle_json(replace(b))))`], {
    encoding: 'utf8', env: {...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1'},
  })
  assert.equal(result.status, 0, result.stderr)
  const p = JSON.parse(result.stdout), s = host.summarize(p)
  assert.equal(p.central, null)
  assert.equal(s.buyPrice, null)
  const banner = harness().render('CaveatBanner', {caveats: s.caveats})
  for (const code of ['A02', 'A03', 'A05', 'A06']) {
    const c = p.caveats.find(c => c.code === code)
    assert.ok(c && text(banner).includes(c.user_text))
    assert.ok(text(banner).includes(c.source) && text(banner).includes(c.as_of))
  }
})

test('A07 empty industry statement reaches panel and clears old prices', () => {
  const result = spawnSync(python, ['-X', 'utf8', '-c', `import json
from dataclasses import replace
from tests.test_workbench import bundle
from xborder.cli import _bundle_json
b = bundle()
b.target.source_notes['balance_sheet'] = json.dumps(dict(template='RPT_F10_FINANCE_BBALANCE',
    periods={b.target.latest.period_end.isoformat(): dict(status='empty', reason='接口返回空模板', notice_date='未知')}))
print(json.dumps(_bundle_json(replace(b))))`], {
    encoding: 'utf8', env: {...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1'},
  })
  assert.equal(result.status, 0, result.stderr)
  const p = JSON.parse(result.stdout), s = host.summarize(p)
  assert.equal(p.central, null)
  assert.equal(s.buyPrice, null)
  assert.deepEqual(p.valuations, {})
  const c = p.caveats.find(c => c.code === 'A07')
  const banner = harness().render('CaveatBanner', {caveats: s.caveats})
  assert.ok(text(banner).includes(c.user_text) && text(banner).includes(c.source))
  assert.ok(text(banner).includes(c.as_of) && c.user_text.includes('该行业资产负债表接口不可用'))
})

test('info caveats default to folded explanations and never displace warnings', () => {
  const info={code:'note',severity:'info',user_text:'普通说明',source:'来源',as_of:'未知'}
  const warning={...info,severity:'warning',user_text:'累计值覆盖不全'}
  const error={...info,severity:'error',user_text:'已暂停估价'}
  const tree=harness().render('CaveatBanner',{caveats:[info,warning,error]})
  const visible=tree.children.find(n=>n.type==='ul'), folded=find(tree,n=>n.type==='details')
  assert.ok(!text(visible).includes(info.user_text))
  assert.ok(text(visible).includes(warning.user_text) && text(visible).includes(error.user_text))
  assert.equal(folded.props.open,undefined)
  assert.ok(text(folded).includes('另有 1 条说明') && text(folded).includes(info.user_text))
  const only=harness().render('CaveatBanner',{caveats:[info]})
  assert.equal(only.children.find(n=>n.type==='ul').children.length,0)
})

test('failed source refresh removes the previous successful price', async () => {
  let fail = false
  const app = harness(async url => ({ok: !fail, json: async () => url.includes('/cached') ?
    {ok: true, entries: []} : fail ? {ok: false, message: '文本缓存不可用，已停止取数'} :
    {ok: true, summary: host.summarize(payload), report: 'report'}}))
  const submit = () => find(app.render('Page', {locale:'zh-CN'}), n => n.type === 'form').props.onSubmit({preventDefault(){}})
  submit(); await tick()
  const successful = app.render('Page', {locale:'zh-CN'})
  assert.ok(find(successful, n => n.type?.name === 'Metric'))
  const printArea = find(successful, n => n.props.className === 'xb-result xb-print-area')
  assert.equal(printArea.children[0].type.name, 'CaveatBanner')
  fail = true; submit(); await tick()
  const page = app.render('Page', {locale:'zh-CN'})
  assert.ok(text(page).includes('已停止取数'))
  assert.ok(!find(page, n => n.type?.name === 'Metric'))
})

test('growth_unmodelled has its own page and no blank price components', async () => {
  const implied={assumed_g1:1.79,implied_g1:-.7867,conclusion:'现价隐含 g1 = -78.67%（模型假设 179%）；模型无法为该增速提供可解释价格'}
  const mapped=host.summarize({...payload,valuations:{},valuation_basis:'growth_unmodelled',
    tech_implied_growth:implied,price_range:{status:'growth_unmodelled'},
    driver_model:{profile:'tech_cycle',status:'growth_unmodelled',growth_guard:{triggers:['隐含θ超出[-20%,150%]（g2联动）'],required_data:['出货量与ASP','产能与客户结构']}}})
  const app=harness(async url=>({ok:true,json:async()=>url.includes('/cached')?{ok:true,entries:[]}:{ok:true,summary:mapped,report:'参数来源'}}))
  find(app.render('Page',{locale:'zh-CN'}),n=>n.type==='form').props.onSubmit({preventDefault(){}})
  await tick()
  const page=app.render('Page',{locale:'zh-CN'})
  const component=find(page,n=>n.type?.name==='GrowthUnmodelledPanel')
  assert.ok(component)
  const panel=component.type(component.props)
  assert.equal(panel.props['data-status'],'growth_unmodelled')
  assert.ok(panel.props.className.includes('xb-growth-unmodelled'))
  assert.ok(text(panel).includes(implied.conclusion) && text(panel).includes('出货量与ASP'))
  assert.doesNotMatch(text(panel),/买入价|卖出价|对应价区间|单点值|—/)
  for(const name of ['Metric','TechMetrics','Verdict','ChartSection','DriverPanel','ValuationWorkbench'])
    assert.ok(!nodes(page).some(n=>n.type?.name===name),name)
  assert.equal(app.render('TechMetrics',{summary:mapped}),null)
})

test('technology conclusion uses REIT style and preserves reverse DCF status', () => {
  for (const reverse of [
    {status:'ok',assumed_g1:.2,implied_g1:.4,delta_pp:20,reason:'固定其余参数，仅作对照'},
    {status:'no_root',assumed_g1:.2,implied_g1:null,reason:'搜索区间内无解'},
  ]) {
    const implied={...reverse,conclusion:`现价隐含 g1 = ${reverse.status==='ok'?'40.00%':'—'}（模型假设 20.00%）；7% 要求下对应价区间 ¥8.00–¥12.00（假设 ±20%）`,judgment:reverse.reason}
    const band={status:'ok',display:'¥8.00–¥12.00',low:8,base:10,high:12}
    const s=host.summarize({...payload,tech_implied_growth:implied,price_range:band,driver_model:{profile:'tech_cycle',reverse_dcf:reverse}})
    assert.deepEqual(s.driverModel.reverseDcf,reverse)
    const tree=harness().render('Verdict',{summary:s,t:key=>key,language:'zh'})
    assert.ok(find(tree,n=>n.props.className==='xb-reit-conclusion' && n.props.role==='status'))
    assert.ok(text(tree).includes(implied.conclusion))
    assert.ok(text(tree).includes(reverse.reason))
    const cards=harness().render('TechMetrics',{summary:s})
    const growth=find(cards,n=>n.props.label==='现价隐含增长')
    assert.equal(growth.props.value,reverse.status==='ok'?'40.00%':'—')
    assert.ok(growth.props.hint.includes('你的假设 20.00%'))
    const range=find(cards,n=>n.props.label==='7%对应价区间').props.value
    assert.equal(range.props.className,'xb-tech-range')
    assert.match(text(range),/下界.*8\.00.*上界.*12\.00/)
  }
})

const reitFixture = spawnSync(python, ['-B', '-c', `import json
from tests.test_reit_report import fixture
from tests.test_reit_growth import quarters
from xborder.reit_workbench import build
data, evidence = fixture()
conditional = build(data, evidence)
data.periods = []
trend_data, trend_evidence = quarters([1, 1.02, 1.04, 1.06])
print(json.dumps({'conditional':conditional, 'unavailable':build(data, evidence), 'trend':build(trend_data, trend_evidence)}))`], {
  encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1' },
})
assert.equal(reitFixture.status, 0, reitFixture.stderr)
const {conditional: reitPayload, unavailable: reitUnavailable, trend: reitTrendPayload} = JSON.parse(reitFixture.stdout)

test('Host returns structured errors for unknown or incomplete engine output', () => {
  for (const broken of [null, {}, [], {instrument_type:'alien'},
    {...reitPayload, fund:null}, {...reitPayload, income:null}, {...reitPayload, lifecycle:null},
    {...reitPayload, hurdles:null}, {instrumentType:'reit', reit:undefined}]) {
    const response = host.engineResponse(broken, 'fixture')
    assert.equal(response.ok, false)
    assert.equal(response.code, 'bundle_invalid')
    assert.equal(response.status, 'error')
    assert.ok(response.message.includes('重启 DSH'))
    assert.doesNotThrow(() => JSON.stringify(response))
  }
  const dependency = {ok:false,status:'error',code:'dependency_missing',error:'dependency_missing',message:'install pypdf',installation_hint:'python -m pip install pypdf'}
  assert.deepEqual(host.engineResponse(dependency, ''), dependency)
  assert.equal(host.engineResponse(reitPayload, 'fixture').ok, true)
  assert.equal(host.engineResponse(payload, 'fixture').ok, true)
})

test('REIT component renders a recovery message when Host versions or fields differ', () => {
  const valid = host.summarize(reitPayload)
  for (const locale of ['zh-CN', 'en-US']) {
    for (const broken of [{...valid,reit:undefined}, {...valid,reit:{status:'conditional'}},
      {...valid,hurdles:undefined}, null]) {
      const view=harness(), t=key=>view.client.__test.translate(locale.split('-')[0],key)
      const tree=view.render('ReitPanel',{summary:broken,result:null,t})
      assert.ok(find(tree,n=>n.props.role==='alert'))
      assert.ok(text(tree).includes(locale==='zh-CN'?'重启 DSH':'Restart DSH'))
      assert.equal(nodes(tree).filter(n=>n.type?.name==='Metric').length,0)
    }
  }
})

test('Host child-process boundary preserves dependency errors and rejects malformed bundles', async () => {
  const base = path.resolve('.tmp')
  fs.mkdirSync(base, {recursive:true})
  const root = fs.mkdtempSync(path.join(base, 'reit-host-errors-'))
  try {
    fs.mkdirSync(path.join(root, 'xborder'))
    fs.writeFileSync(path.join(root, 'xborder', '__init__.py'), '')
    const script = path.join(root, 'xborder', '__main__.py')
    const settings = {engineDir:root,pythonCommand:path.resolve(python),cacheDir:root,timeoutMs:15000}
    for (const failure of [null, {ok:false,status:'error',code:'dependency_missing',error:'dependency_missing',
      message:'缺少 pypdf，请安装',installation_hint:'python -m pip install pypdf'}]) {
      const body = JSON.stringify(failure || {instrument_type:'reit',fund:{name:'fixture'}})
      fs.writeFileSync(script, `import sys\nfrom pathlib import Path\nPath(sys.argv[sys.argv.index('--json')+1]).write_text(${JSON.stringify(body)},encoding='utf-8')\nPath(sys.argv[sys.argv.index('--out')+1]).write_text('fixture',encoding='utf-8')\nsys.exit(${failure?1:0})\n`)
      const result = await host.runResearch(settings, '508091')
      assert.equal(result.ok, false)
      assert.equal(result.code, failure ? 'dependency_missing' : 'bundle_invalid')
      assert.equal(result.status, 'error')
      if (failure) assert.equal(result.installation_hint, failure.installation_hint)
    }
  } finally {
    assert.ok(path.resolve(root).startsWith(base + path.sep))
    fs.rmSync(root, {recursive:true,force:true})
  }
})

test('REIT Host refuses missing hurdle roles instead of inventing 7 percent', () => {
  const missing = structuredClone(reitPayload)
  delete missing.hurdles
  assert.throws(() => host.summarize(missing), /门槛配置/)
})

test('REIT Host mapping and bilingual component show fund yields and both IRRs', () => {
  const summary = host.summarize(reitPayload)
  assert.equal(summary.instrumentType, 'reit')
  assert.equal(summary.buyPrice, reitPayload.lifecycle.hurdle_prices['0.07'].price)
  assert.equal(summary.currentPrice, 10)
  assert.equal(summary.reit.residualSensitivity.status, 'assumption')
  for (const locale of ['zh-CN', 'en-US']) {
    const view = harness(), t = key => view.client.__test.translate(locale, key)
    const tree = view.render('ReitPanel', {summary, result:{workbench:reitPayload.workbench,report:'REIT report'}, t})
    assert.ok(text(tree).includes('REIT'))
    assert.ok(text(tree).includes('conditional'))
    const metrics = nodes(tree).filter(n => typeof n.type === 'function' && n.type.name === 'Metric')
    assert.equal(metrics.length, 8)
    for (const [key, label] of [['historical_paid','reitPaid'], ['annual_available','reitAvailable'], ['forward_12m','reitForward']]) {
      const metric = metrics.find(n => n.props.label === t(label))
      assert.equal(metric.props.value, `${(reitPayload.income[key].rate * 100).toFixed(2)}%`)
      assert.ok(metric.props.hint.includes(reitPayload.income[key].period_end))
    }
    assert.equal(metrics.find(n=>n.props.label===t('reitLife')).props.value, `${(reitPayload.lifecycle.irr*100).toFixed(2)}%`)
    assert.notEqual(t('reitHurdle'), 'reitHurdle')
  }
})

test('REIT Page branch hides corporate workbench, peers and PE components', async () => {
  const mapped = host.summarize(reitPayload)
  const view = harness(async url=>({ok:true,json:async()=>url.includes('/cached')
    ? {ok:true,entries:[]} : {ok:true,summary:mapped,workbench:reitPayload.workbench,report:'REIT'}}))
  find(view.render('Page',{locale:'zh-CN'}), n=>n.type==='form').props.onSubmit({preventDefault(){}})
  await tick()
  const page = view.render('Page',{locale:'zh-CN'})
  const components = nodes(page).filter(n=>typeof n.type==='function').map(n=>n.type.name)
  assert.ok(components.includes('ReitPanel'))
  for (const name of ['ValuationWorkbench','PeerComparison','DriverPanel','PriceChart','PeerScatter']) assert.ok(!components.includes(name),name)
})

test('REIT unavailable retains every section and explains missing valuation without invented numbers', () => {
  for (const language of ['zh', 'en']) {
    const view = harness(), t = key => view.client.__test.translate(language, key)
    const tree = view.render('ReitPanel',{summary:host.summarize(reitUnavailable),result:{workbench:reitUnavailable.workbench},t})
    assert.ok(text(tree).includes(reitUnavailable.refusal))
    assert.ok(text(tree).includes(reitUnavailable.error_code))
    assert.ok(text(tree).includes(reitUnavailable.fund.name))
    for (const key of ['reitOverview','reitMetrics','reitTermTable','reitResidualTable','reitHurdleTable','reitCash','reitEditor','reitEvidence']) {
      assert.ok(find(tree,n=>n.type==='section'&&n.props['aria-label']===t(key)),key)
    }
    const metrics = nodes(tree).filter(n=>n.type?.name==='Metric')
    assert.equal(metrics.length,2)
    for (const label of ['reitLife','reitFive','reitPaid','reitAvailable','reitForward']) {
      assert.equal(metrics.find(n=>n.props.label===t(label)),undefined)
    }
    assert.equal(find(tree,n=>n.type==='textarea'),undefined)
  }
})

test('REIT manual trend selection stages an experiment and clears provenance after a typed override', async () => {
  const calls=[], view=harness(async(url,options)=>{calls.push(JSON.parse(options.body));return {ok:false,json:async()=>({message:'fixture: staged'})}})
  const mapped=host.summarize(reitTrendPayload), t=k=>view.client.__test.translate('zh',k)
  const props={summary:mapped,result:{workbench:reitTrendPayload.workbench},t}
  const render=()=>view.render('ReitPanel',props)
  const rate=mapped.reit.growthEstimate.growth_value
  assert.equal(mapped.reit.growthEstimate.sample_size,3)
  assert.equal(mapped.reit.growthEstimate.usable_for_baseline,false)
  assert.ok(text(render()).includes('样本 3 < 4'))
  const button=find(render(),n=>n.props['data-reit-adopt-trend'])
  assert.equal(button.props.disabled,false); button.props.onClick()
  let tree=render()
  assert.equal(Number(find(tree,n=>n.type==='input'&&n.props.name==='growth').props.value),rate*100)
  assert.ok(text(tree).includes(t('reitPending')))
  assert.equal(nodes(tree).find(n=>n.type?.name==='Metric'&&n.props.key==='reitGrowthMetric').props.value,'0.00%')
  await find(tree,n=>n.type==='button'&&text(n)===t('reitRecalculate')).props.onClick()
  assert.ok(Math.abs(calls[0].assumptions.growth-rate)<1e-12)
  assert.equal(calls[0].growth_source,'quarterly_trend_manual'); assert.equal(calls[0].growth_sample_size,3)
  assert.equal(calls[0].assumptions.growth_from_quarters,undefined)
  find(render(),n=>n.type==='input'&&n.props.name==='growth').props.onChange({target:{value:'2'}})
  await find(render(),n=>n.type==='button'&&text(n)===t('reitRecalculate')).props.onClick()
  assert.equal(calls[1].assumptions.growth,.02); assert.equal(calls[1].growth_source,undefined)
  find(render(),n=>n.props['data-reit-adopt-trend']).props.onClick()
  find(render(),n=>n.type==='button'&&text(n)===t('reitReset')).props.onClick()
  assert.equal(find(render(),n=>n.type==='input'&&n.props.name==='growth').props.value,0)
})

test('REIT trend adoption is disabled without a trend or while a different snapshot is imported', async () => {
  const view=harness(), props={summary:host.summarize(reitTrendPayload),result:{workbench:reitTrendPayload.workbench},t:k=>k}
  const render=()=>view.render('ReitPanel',props)
  await find(render(),n=>n.type==='input'&&n.props.type==='file').props.onChange({target:{files:[{text:async()=>JSON.stringify(reitPayload.workbench.recipe)}]}})
  assert.equal(find(render(),n=>n.props['data-reit-adopt-trend']).props.disabled,true)
  const empty=host.summarize(structuredClone(reitUnavailable))
  empty.reit.growthEstimate={growth_value:null}
  assert.equal(find(harness().render('ReitPanel',{summary:empty,t:k=>k}),n=>n.props['data-reit-adopt-trend']).props.disabled,true)
})

test('REIT numeric editor recalculates through the existing route and preserves result on error', async () => {
  const requests=[], results=[]
  const response = {ok:true,summary:host.summarize(reitPayload),workbench:reitPayload.workbench,report:'REIT'}
  const view = harness(async (url,options)=>{
    requests.push({url,options});return {ok:true,json:async()=>response}
  })
  const props={summary:response.summary,result:response,t:k=>k,onResult:r=>results.push(r)}
  let tree=view.render('ReitPanel',props)
  const changed=structuredClone(reitPayload.workbench.recipe);changed.assumptions.residual_per_unit=7
  find(tree,n=>n.type==='input'&&n.props.name==='residual_per_unit').props.onChange({target:{value:'7'}})
  tree=view.render('ReitPanel',props)
  await find(tree,n=>n.type==='button'&&text(n)==='reitRecalculate').props.onClick()
  assert.equal(requests[0].url,'/xborder/recalculate')
  assert.equal(requests[0].options.headers['x-xborder-client'],'web')
  assert.deepEqual(JSON.parse(requests[0].options.body),changed)
  assert.equal(results[0],response)
  tree=view.render('ReitPanel',props)
  find(tree,n=>n.type==='input'&&n.props.name==='payout').props.onChange({target:{value:'101'}})
  await find(view.render('ReitPanel',props),n=>n.type==='button'&&text(n)==='reitRecalculate').props.onClick()
  assert.equal(requests.length,1)
  assert.ok(find(view.render('ReitPanel',props),n=>n.props.role==='alert'))
})

test('REIT Host forwards complete evidence and compacts all scenario cash ledgers without mutation', () => {
  const before = JSON.stringify(reitPayload), r = host.summarize(reitPayload).reit
  for (const [target, original] of [['income','income'],['assumptions','assumptions'],['cashBasis','cash_basis'],
    ['gaps','gaps'],['sources','input_sources'],['hurdleNote','hurdle_note']]) assert.deepEqual(r[target],reitPayload[original])
  assert.deepEqual(r.distributions,reitPayload.workbench.recipe.snapshot.data.reit_data.distributions)
  assert.deepEqual(r.periods,reitPayload.workbench.recipe.snapshot.data.reit_data.periods)
  assert.deepEqual(r.residualSensitivity.official_appraisal,reitPayload.residual_sensitivity.official_appraisal)
  assert.deepEqual(r.lifecycle.cash_summary,reitPayload.lifecycle.cash_summary)
  const visit = value => {
    if (!value || typeof value !== 'object') return
    assert.ok(!Object.hasOwn(value,'cash_inflows')); assert.ok(!Object.hasOwn(value,'cash_flows'))
    Object.values(value).forEach(visit)
  }
  for (const key of ['lifecycle','fiveYear','termScenarios','residualSensitivity','growthEstimate','sensitivity']) visit(r[key])
  assert.ok(r.residualSensitivity.scenarios['100'].lifecycle.cash_summary.payments > 0)
  for (const key of ['lifecycle','fiveYear']) {
    for (const field of ['distributions_per_unit','exit_per_unit']) {
      assert.ok(Math.abs(r.annualCash[key].reduce((sum,row)=>sum+row[field],0)-r[key].cash_summary[field])<1e-10)
    }
  }
  assert.equal(JSON.stringify(reitPayload),before)
})

test('REIT bilingual tables render actual prices, periods, appraisal and safe source links', () => {
  const mapped = host.summarize(structuredClone(reitPayload))
  mapped.reit.sources.push({url:'https://example.com/reit-source',title:'Source receipt'}, {url:'javascript:alert(1)'})
  for (const language of ['zh','en']) {
    const view = harness(), t = key => view.client.__test.translate(language,key)
    const tree = view.render('ReitPanel',{summary:mapped,result:{workbench:reitPayload.workbench},t})
    for (const key of ['reitTermTable','reitResidualTable','reitHurdleTable']) {
      const table = find(tree,n=>n.type==='table'&&n.props['aria-label']===t(key))
      const headings = nodes(table).filter(n=>n.type==='th'&&n.props.scope==='col').map(text)
      assert.equal(headings.length,9)
      assert.deepEqual(headings.slice(3,6),[5,7,9].map(rate=>t('reitPriceShort').replace('{rate}',rate)))
      assert.ok(text(table).includes('2044-01-01'))
    }
    const terms=find(tree,n=>n.type==='table'&&n.props['aria-label']===t('reitTermTable'))
    assert.ok(text(terms).includes(t('reitBaseline')))
    assert.ok(!text(terms).includes(t('reitWeighted')))
    assert.ok(text(terms).includes(reitPayload.lifecycle.hurdle_prices['0.07'].price.toFixed(2)))
    const quarters=find(tree,n=>n.type==='table'&&n.props['aria-label']===t('reitQuarters'))
    assert.ok(text(quarters).includes('0.2500')); assert.ok(text(quarters).includes('2026-09-30'))
    assert.ok(text(tree).includes('2025-12-31')); assert.ok(text(tree).includes('fixture://appraisal'))
    assert.equal(nodes(tree).filter(n=>n.type==='input'&&n.props.type==='number').length,8)
    assert.equal(find(tree,n=>n.type==='textarea'),undefined)
    assert.equal(nodes(tree).filter(n=>n.type==='svg').length,6)
    assert.equal(nodes(tree).filter(n=>n.type==='a'&&n.props.href.startsWith('javascript:')).length,0)
    assert.ok(find(tree,n=>n.type==='a'&&n.props.href==='https://example.com/reit-source'))
    assert.ok(!text(tree).includes('NaN')); assert.ok(!text(tree).includes('undefined'))
  }
})

test('REIT import and numeric edits preserve snapshot, convert percentages and remove conflicting growth mode', async () => {
  const requests=[], results=[]
  const view=harness(async(url,options)=>{requests.push(JSON.parse(options.body));return {ok:false,json:async()=>({message:'engine rejected'})}})
  const props={summary:host.summarize(reitPayload),result:{workbench:reitPayload.workbench},t:k=>k,onResult:r=>results.push(r)}
  const render=()=>view.render('ReitPanel',props)
  const imported=structuredClone(reitPayload.workbench.recipe)
  imported.assumptions={growth_from_quarters:true,residual_per_unit:3,buy_hurdle:.08}
  await find(render(),n=>n.type==='input'&&n.props.type==='file').props.onChange({target:{files:[{text:async()=>JSON.stringify(imported)}]}})
  for (const [key,value] of Object.entries({payout:'95',growth:'2',exit_discount_rate:'7',buy_fee:'0.1',sell_fee:'0.2',buy_fixed_fee:'0.02',sell_fixed_fee:'0.03',residual_per_unit:''})) {
    find(render(),n=>n.type==='input'&&n.props.name===key).props.onChange({target:{value}})
  }
  await find(render(),n=>n.type==='button'&&text(n)==='reitRecalculate').props.onClick()
  assert.deepEqual(requests[0].snapshot,imported.snapshot)
  assert.deepEqual(requests[0].assumptions,{buy_hurdle:.08,payout:.95,growth:.02,exit_discount_rate:.07,buy_fee:.001,sell_fee:.002,buy_fixed_fee:.02,sell_fixed_fee:.03})
  assert.equal(results.length,0); assert.ok(text(render()).includes('engine rejected'))
  const file=find(render(),n=>n.type==='input'&&n.props.type==='file')
  await file.props.onChange({target:{files:[{text:async()=>'{invalid'}]}})
  assert.ok(find(render(),n=>n.props.role==='alert'))
  assert.equal(find(render(),n=>n.type==='input'&&n.props.name==='payout').props.value,'95')
  find(render(),n=>n.type==='button'&&text(n)==='reitReset').props.onClick()
  assert.equal(find(render(),n=>n.type==='input'&&n.props.name==='payout').props.value,90)
})

test('REIT distribution dates stay distinct and quarterly rows exclude YTD and future disclosures', () => {
  const mapped=host.summarize(structuredClone(reitPayload))
  mapped.reit.distributions=[{announced:'2026-10-01',record_date:'2026-10-08',ex_date_exchange:'2026-10-09',
    paid_date_exchange:'2026-10-12',per_unit:'0.1234',status:'announced',status_basis:'scheduled, not account receipt'},
    {announced:'2026-12-01',per_unit:'999',status:'future'}]
  const quarter=mapped.reit.periods.at(-1)
  mapped.reit.periods.push({...quarter,basis:'ytd',available:'99999'}, {...quarter,disclosed:'2027-01-01',available:'88888'})
  const tree=harness().render('ReitPanel',{summary:mapped,result:{},t:k=>k})
  const distribution=find(tree,n=>n.type==='table'&&n.props['aria-label']==='reitLatest')
  for (const value of ['2026-10-01','2026-10-08','2026-10-09','2026-10-12','0.1234','scheduled, not account receipt']) assert.ok(text(distribution).includes(value))
  assert.ok(!text(distribution).includes('999'))
  const quarters=find(tree,n=>n.type==='table'&&n.props['aria-label']==='reitQuarters')
  assert.equal(nodes(quarters).filter(n=>n.type==='tr'&&n.props['data-reit-row']!==undefined).length,4)
  assert.ok(!text(quarters).includes('999.9900')); assert.ok(!text(quarters).includes('888.8800'))
})

test('REIT charts retain actual scenario values, current price, quarterly dates and annual stacks', () => {
  const view=harness(), mapped=host.summarize(reitPayload), before=JSON.stringify(mapped)
  const tree=view.render('ReitPanel',{summary:mapped,t:k=>k})
  const chart=id=>find(tree,n=>n.props['data-reit-chart']===id)
  const values=id=>nodes(chart(id)).filter(n=>Object.hasOwn(n.props,'data-value')).map(n=>n.props['data-value'])
  assert.deepEqual(values('terms'),[mapped.reit.termScenarios.contract_reference.lifecycle,mapped.reit.lifecycle,
    mapped.reit.termScenarios.asset_expiry_stress.lifecycle].flatMap(p=>[.05,.07,.09].map(r=>p.hurdle_prices[String(r)].price)))
  assert.equal(find(chart('terms'),n=>n.props['data-current-price']!=null).props['data-current-price'],mapped.currentPrice)
  for (const [id,field] of [['residual-irr','irr'],['residual-price','price']]) {
    assert.deepEqual(values(id),['0','50','100'].map(key=>{
      const p=mapped.reit.residualSensitivity.scenarios[key].lifecycle
      return field==='irr'?p.irr*100:p.hurdle_prices['0.07'].price
    }))
  }
  const quarters=mapped.reit.periods.slice(-4)
  assert.deepEqual(values('quarters'),quarters.map(p=>Number(p.available)/Number(p.shares)))
  for (const p of quarters) for (const date of [p.start,p.end,p.disclosed]) assert.ok(text(chart('quarters')).includes(date))
  for (const key of ['lifecycle','fiveYear']) assert.deepEqual(values('annual-'+key),mapped.reit.annualCash[key].flatMap(p=>[p.distributions_per_unit,p.exit_per_unit]))
  for (const figure of nodes(tree).filter(n=>n.type==='figure')) {
    assert.ok(find(figure,n=>n.type==='figcaption')); assert.ok(find(figure,n=>n.type==='svg'&&n.props.role==='img'))
    for (const mark of nodes(figure).filter(n=>Object.hasOwn(n.props,'data-value'))) assert.ok(find(mark,n=>n.type==='title'))
  }
  assert.equal(JSON.stringify(mapped),before)
  assert.equal(tree.children[0].type.name, 'CaveatBanner')
  assert.ok(text(find(tree, n=>n.props.className==='xb-reit-conclusion')).includes('reitNotMeets'))
})

test('REIT empty charts, unavailable evidence and numeric tables remain readable', () => {
  const view=harness(), mapped=host.summarize(structuredClone(reitUnavailable))
  mapped.reit.residualSensitivity={}; mapped.reit.annualCash={}; mapped.reit.periods=[]
  const tree=view.render('ReitPanel',{summary:mapped,t:k=>k})
  const charts=nodes(tree).filter(n=>n.type==='figure')
  assert.equal(charts.length,6)
  for (const chart of charts) { assert.equal(find(chart,n=>n.type==='svg'),undefined); assert.ok(text(chart).includes('reitNoData')) }
  assert.ok(text(find(tree, n=>n.props.className==='xb-reit-conclusion')).includes(mapped.reit.refusal))
  assert.ok(text(tree).includes('reitObtained'))
  assert.ok(!nodes(tree).filter(n=>n.type?.name==='Metric').some(n=>n.props.value==='—'))
  const wrappers=nodes(tree).filter(n=>n.props.className?.includes('xb-reit-table-scroll'))
  assert.ok(wrappers.length>=6); assert.ok(wrappers.every(n=>n.props.tabIndex===0&&n.props.role==='region'))
  assert.match(view.client.__test.CSS, /@media \(max-width: 900px\)/)
  assert.match(view.client.__test.CSS, /th:first-child \{ white-space: nowrap/)
  mapped.currentPrice=12345.6
  assert.ok(text(view.render('ReitPanel',{summary:mapped,t:k=>k})).includes('12,345.60'))
})

test('REIT chart missing values are not zeros and custom hurdle labels follow the result', () => {
  const view=harness(), base={id:'edge',title:'Edge',unit:'%',series:['IRR'],t:k=>k,line:true}
  const tree=view.render('ReitPlot',{...base,groups:[{label:'0%',values:[0]},{label:'50%',values:[null]},{label:'100%',values:[-5]}]})
  const marks=nodes(tree).filter(n=>Object.hasOwn(n.props,'data-value'))
  assert.deepEqual(marks.map(n=>n.props['data-value']),[0,-5])
  assert.equal(nodes(tree).filter(n=>n.type==='line'&&n.props.strokeWidth===2).length,0)
  assert.ok(text(tree).includes('0.00%')); assert.ok(text(tree).includes('-5.00%'))
  assert.ok(!text(tree).includes('NaN'))
  const mapped=host.summarize(structuredClone(reitPayload))
  mapped.hurdles={sell:.06,buy:.08,sensitivity:.10}; mapped.buyPrice=3
  const walk=v=>{ if(!v||typeof v!=='object') return
    if(v.hurdle_prices) v.hurdle_prices={'0.06':{price:4},'0.08':{price:3},'0.1':{price:2}}
    Object.values(v).forEach(walk)
  }; walk(mapped.reit)
  const panel=view.render('ReitPanel',{summary:mapped,t:k=>view.client.__test.translate('en',k)})
  const terms=find(panel,n=>n.props['data-reit-chart']==='terms')
  for (const label of ['6.00%','8.00%','10.00%']) assert.ok(text(terms).includes(label))
  assert.ok(text(find(panel,n=>n.props['data-reit-chart']==='residual-price')).includes('8.00%'))
})

test('REIT presentation uses price/amount precision, short quarter labels and screen/print fills', () => {
  const view=harness(), mapped=host.summarize(structuredClone(reitPayload))
  const tree=view.render('ReitPanel',{summary:mapped,t:k=>view.client.__test.translate('zh',k)})
  const metrics=nodes(tree).filter(n=>n.type?.name==='Metric')
  assert.equal(metrics.find(n=>n.props.key==='reitCurrent').props.value,Number(mapped.currentPrice).toFixed(2))
  assert.equal(metrics.find(n=>n.props.key==='reitHurdle').props.value,Number(mapped.buyPrice).toFixed(2))
  const quarter=find(tree,n=>n.props['data-reit-chart']==='quarters')
  const ticks=nodes(quarter).filter(n=>n.type==='text').map(text)
  for(const row of mapped.reit.periods.slice(-4)) {
    assert.ok(ticks.includes(row.end.slice(2,4)+'Q'+Math.ceil(Number(row.end.slice(5,7))/3)))
    assert.ok(!ticks.includes(`${row.start} → ${row.end}`))
    assert.ok(text(quarter).includes(`${row.start} → ${row.end}`))
  }
  const axis=nodes(quarter).filter(n=>String(n.props.key).startsWith('tick-')).map(text)
  assert.ok(axis.every(label=>/^[-\d,]+\.\d{2}$/.test(label)))
  const marks=nodes(quarter).filter(n=>n.props.className==='xb-reit-fill')
  assert.ok(marks.length>0)
  for(const mark of marks) {
    assert.match(mark.props.fill,/^#/); assert.equal(mark.props.fillOpacity,.25)
    assert.match(mark.props.style['--reit-print-fill'],/^url\(#xb-reit-/)
  }
  assert.match(view.client.__test.CSS,/\.xb-reit \.xb-metrics \{ grid-template-columns: repeat\(4/)
  assert.match(view.client.__test.CSS,/\.xb-reit \.xb-table th, \.xb-reit \.xb-table td \{ font-size: 13px/)
  assert.match(view.client.__test.CSS,/@media print \{\s*\.xb-reit-fill \{ fill: var\(--reit-print-fill\)/)
})

// Serialize the same test DOM, including function components, without a browser or React dependency.
// The language/table/state matrix protects dates and row-specific evidence during responsive relocation.
for(const language of ['zh','en']) for(const key of ['reitTermTable','reitResidualTable','reitHurdleTable','reitQuarters']) {
  for(const state of ['conditional','long-evidence','unavailable']) {
    test(`REIT responsive evidence: ${language} / ${key} / ${state}`, () => {
      const view=harness(), t=k=>view.client.__test.translate(language,k)
      const mapped=host.summarize(structuredClone(state==='unavailable'?reitUnavailable:reitPayload))
      const full='contract_weighted: source explanation with complete dates 2052-09-16. '.repeat(20)
      if(state==='long-evidence') {
        const visit=value=>{if(!value||typeof value!=='object')return
          if(Object.hasOwn(value,'hurdle_prices')) {value.basis=full;value.reason=full}
          Object.values(value).forEach(visit)
        }; visit(mapped.reit)
        mapped.reit.periods.forEach(row=>{row.gaps=[full]})
      }
      const tree=view.render('ReitPanel',{summary:mapped,t})
      const table=find(tree,n=>n.type==='table'&&n.props['aria-label']===t(key))
      assert.ok(table.props.className.includes('xb-reit-with-basis'))
      const columns=nodes(table).filter(n=>n.type==='col')
      assert.equal(columns.at(-1).props.className,'xb-reit-basis-col')
      assert.equal(columns.at(-1).props.style.width,'25%')
      const rows=nodes(table).filter(n=>n.props['data-reit-row']!==undefined)
      const notes=nodes(table).filter(n=>n.props['data-reit-note-for']!==undefined)
      assert.equal(rows.length,notes.length)
      for(const row of rows) {
        const original=find(row,n=>n.props.className==='xb-reit-basis-text')
        assert.equal(original.props.title,text(original))
        const below=notes.find(n=>n.props['data-reit-note-for']===row.props['data-reit-row'])
        const details=find(below,n=>n.type==='details')
        assert.equal(details.props.open,undefined)
        assert.equal(text(find(details,n=>n.type==='p')),text(original))
        assert.equal(text(find(details,n=>n.type==='summary')),t('reitBasis'))
        assert.equal(find(below,n=>n.type==='td').props.colSpan,columns.length-1)
        if(state==='long-evidence') assert.ok(text(original).includes(full))
        for(const cell of row.children.filter(n=>n&&/^\d{4}-\d{2}-\d{2}/.test(text(n)))) {
          assert.equal(cell.props.className,'xb-reit-date')
          assert.ok(!find(cell,n=>n.type==='br'))
        }
      }
      if(key!=='reitQuarters') {
        const headers=nodes(table).filter(n=>n.type==='th'&&n.props.scope==='col')
        for(const [i,rate] of [5,7,9].entries()) {
          assert.equal(text(headers[i+3]),t('reitPriceShort').replace('{rate}',rate))
          assert.equal(headers[i+3].props.title,t('reitHurdle').replace('{rate}',rate))
        }
      } else if(state==='unavailable') {
        assert.equal(rows.length,0); assert.ok(text(table).includes(t('reitNoData')))
      }
    })
  }
}

test('REIT responsive rules preserve font sizes and balance eight KPI cards', () => {
  const view=harness(), tree=view.render('ReitPanel',{summary:host.summarize(reitPayload),t:k=>k})
  assert.equal(find(tree,n=>n.props.className==='xb-metrics').props['data-count'],8)
  const css=view.client.__test.CSS
  assert.match(css,/\.xb-reit \.xb-table \.xb-reit-date \{ white-space: nowrap; overflow-wrap: normal; word-break: normal/)
  assert.match(css,/@media \(max-width: 900px\) \{\s*\.xb-reit \.xb-reit-table-scroll table \{ min-width: 900px/)
  assert.match(css,/\.xb-reit \.xb-reit-basis-col \{ display: none/)
  assert.match(css,/\.xb-reit \.xb-reit-row-note \{ display: table-row/)
  assert.match(css,/text-overflow: ellipsis; white-space: nowrap/)
  assert.match(css,/@media \(min-width: 901px\) and \(max-width: 1199px\)/)
  assert.match(css,/\[data-count="7"\] > \.xb-metric:nth-child\(n\+4\) \{ grid-column: span 3/)
  assert.match(css,/\[data-count="7"\] > \.xb-metric:last-child \{ grid-column: 1 \/ -1/)
  assert.match(css,/\[data-count="8"\] > \.xb-metric:nth-child\(n\+7\) \{ grid-column: span 3/)
  assert.match(css,/\.xb-reit \.xb-table th, \.xb-reit \.xb-table td \{ font-size: 13px; line-height: 1.65/)
})

function staticHtml(node) {
  const escape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
  if(node==null||typeof node==='boolean') return ''
  if(Array.isArray(node)) return node.map(staticHtml).join('')
  if(typeof node!=='object') return escape(node)
  if(typeof node.type==='function') return staticHtml(node.type({...node.props,children:node.children}))
  const svgAttributes={textAnchor:'text-anchor',fontSize:'font-size',strokeWidth:'stroke-width',strokeDasharray:'stroke-dasharray',fillOpacity:'fill-opacity'}
  const props={...node.props}
  if(['button','input','select'].includes(node.type)) props.disabled=true
  const attrs=Object.entries(props).filter(([k,v])=>!['key','ref','children'].includes(k)&&!k.startsWith('on')&&v!=null&&v!==false)
    .map(([k,v])=>{
      if(k==='style') v=Object.entries(v).map(([s,val])=>`${s.replace(/[A-Z]/g,c=>'-'+c.toLowerCase())}:${val}`).join(';')
      return ` ${k==='className'?'class':k==='tabIndex'?'tabindex':svgAttributes[k]||k}="${escape(v)}"`
    }).join('')
  return `<${node.type}${attrs}>`+(['input','br','hr','img','meta','link','col'].includes(node.type)?'':staticHtml(node.children)+`</${node.type}>`)
}

test('REIT static DOM snapshot contains charts, values and readable evidence without scripts', () => {
  const view=harness(), file=process.env.XBORDER_REIT_PREVIEW_BUNDLE
  const bundle=file?JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,'')):reitPayload
  if(file) assert.equal(bundle.code,'508091')
  const reportFile=process.env.XBORDER_REIT_PREVIEW_REPORT
  const report=reportFile?fs.readFileSync(reportFile,'utf8'):''
  const mapped=host.summarize(bundle)
  if(report) {
    const row=report.split('\n').find(line=>line.startsWith('| 基准生命周期 |'))
    const cells=row.split('|').map(c=>c.trim())
    assert.equal(cells[4+bundle.hurdles.grid.indexOf(bundle.hurdles.buy)],mapped.buyPrice.toFixed(4))
  }
  const tree=view.render('ReitPanel',{summary:mapped,result:{workbench:bundle.workbench,report},t:k=>view.client.__test.translate('zh',k)})
  const body=staticHtml(tree), css=view.client.__test.CSS
  assert.equal((body.match(/<svg /g)||[]).length,6); assert.ok(!body.includes('<script'))
  assert.ok(body.includes('patternUnits="userSpaceOnUse"')); assert.ok(body.includes('stroke-dasharray="7 4"'))
  fs.mkdirSync('.tmp',{recursive:true})
  const name=file?'508091':'fixture'
  fs.writeFileSync(`.tmp/reit-panel-${name}.html`,`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>REIT ${name} 静态验收快照</title><style>${css}
html{height:auto;min-height:0}body{height:auto;min-height:0;margin:24px auto;padding:0 24px;max-width:1200px;font:14px/1.6 system-ui,sans-serif;color:#1f2329;background:#fff}
@media(prefers-color-scheme:dark){body{background:#161b22;color:#e3e8ef;--dsw-alias-label-primary:#e3e8ef;--dsw-alias-label-secondary:#aab6c5;--dsw-alias-border-l1:#48505c}}
@media print{body{margin:0;color:#111;background:white}}</style><body><p>${file?'已保存的真实数据，数据时点 '+bundle.as_of+'；非本轮联网取数。':'合成测试数据；不代表 508091 的真实估值。'} 静态只读快照，编辑与重算已禁用。</p>${body}</body></html>`,'utf8')
})

test('technology static snapshots reuse the real panel and REIT serializer', async () => {
  const directory=process.env.XBORDER_TECH_PREVIEW_DIR
  const synthetic=spawnSync(python,['-B','-c',`import json
from tests.test_tech_cycle import fixture
from xborder.repository import ResearchRepository
from xborder.pipeline import build_bundle
from xborder.config import Settings
from xborder.cli import _bundle_json
from xborder.report import render_report
from dataclasses import replace
from xborder.tech_cycle import defaults, project
from xborder.valuation import price_for_hurdle
h,_=fixture()
h.company=replace(h.company,identity_metadata={})
for year,revenue in zip(h.years[-4:],[100,120,180,300]): year.revenue=revenue
h.current_price=h.current_price_fin=price_for_hurdle(project(h,'base',defaults(h)['base']),.07)
ResearchRepository.load_bundle=lambda *a:(h,[],[])
ResearchRepository.dual_listing_snapshot=lambda *a:None
b=build_bundle(h.company,Settings(offline=True))
print(json.dumps(dict(bundle=_bundle_json(b),report=render_report(b))))`],{encoding:'utf8',env:{...process.env,PYTHONPATH:'engine',PYTHONUTF8:'1'}})
  assert.equal(synthetic.status,0,synthetic.stderr)
  const fallback=JSON.parse(synthetic.stdout)
  for(const code of directory?['300308','300502','688825']:['fixture','unavailable-fixture']) {
    const bundle=directory?JSON.parse(fs.readFileSync(path.join(directory,code+'.json'),'utf8')):structuredClone(fallback.bundle)
    const report=directory?fs.readFileSync(path.join(directory,code+'.md'),'utf8'):fallback.report
    if(code==='unavailable-fixture') { bundle.driver_model.status='unavailable'; bundle.valuations={}; bundle.price_range={status:'unavailable'} }
    const original=JSON.stringify(bundle), mapped=host.summarize(bundle)
    const view=harness(async url=>({ok:true,json:async()=>url.includes('/cached')?{ok:true,entries:[]}:{ok:true,summary:mapped,report}}))
    find(view.render('Page',{locale:'zh-CN'}),n=>n.type==='form').props.onSubmit({preventDefault(){}})
    await tick()
    const page=view.render('Page',{locale:'zh-CN'}), panel=find(page,n=>n.type?.name==='TechPanel')
    assert.ok(panel,'real Page must route to the shared TechPanel')
    const tree=panel.type(panel.props), body=staticHtml(tree)
    for(const key of ['metrics','prices','peers','scenarios','assumptions','report']) assert.ok(body.includes(`data-tech-section="${key}"`),key)
    assert.ok(body.includes('现价隐含增长')); assert.ok(!body.includes('<script'))
    if(mapped.driverModel.status==='ok') {
      assert.ok(body.includes('xb-tech-range')); assert.ok((body.match(/<svg /g)||[]).length>=2)
      const assumptions=staticHtml(find(tree,n=>n.props?.['data-tech-section']==='assumptions'))
      const scenarios=staticHtml(find(tree,n=>n.props?.['data-tech-section']==='scenarios'))
      const charts=staticHtml(find(tree,n=>n.props?.['data-tech-section']==='prices'))
      const growth=['low','base','high'].map(s=>mapped.driverModel.scenarios[s].drivers.g1)
      assert.ok(growth[0]<growth[1] && growth[1]<growth[2] && growth[1]-growth[0]>=.05-1e-12)
      for(const row of mapped.scenarios) {
        const chart=mapped.charts.valuation.scenarios[row.key].values
        const value=Object.entries(chart).find(([rate])=>Number(rate)===.07)[1].quote
        assert.equal(row.buyPrice,value)
        const formatted=value.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})
        assert.ok(scenarios.includes(formatted)); assert.ok(charts.includes(formatted))
        assert.ok(assumptions.includes((mapped.driverModel.scenarios[row.key].drivers.g1*100).toFixed(2)+'%'))
      }
      const prices=mapped.scenarios.map(row=>row.buyPrice)
      assert.equal(new Set(prices).size,3)
    }
    else { assert.ok(!body.includes('xb-tech-range')); assert.ok(body.includes('现金与融资依据')) }
    assert.equal(JSON.stringify(bundle),original)
    const css=view.client.__test.CSS
    assert.match(css,/\.xb-tech \.xb-table th, \.xb-tech \.xb-table td \{ font-size: 13px/)
    fs.mkdirSync('.tmp',{recursive:true})
    const snapshotDirectory = fs.mkdtempSync('.tmp/tech-panel-run-')
    fs.writeFileSync(path.join(snapshotDirectory, `tech-panel-${code}.html`),`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${mapped.name} 科技面板静态验收快照</title><style>${css}
html{height:auto;min-height:0}body{box-sizing:border-box;margin:24px auto;padding:0 24px;max-width:1200px;font:14px/1.6 system-ui,sans-serif;color:#1f2329;background:#fff}
@media(max-width:480px){body{padding:0 12px;margin:12px auto}}@media print{body{margin:0;color:#111;background:white}}</style><body><p>${directory?'已保存的真实数据':'合成测试数据'}；报价 ${mapped.asOf}。静态只读快照，编辑与重算已禁用。</p>${body}</body></html>`,'utf8')
  }
})

test('REIT overview keeps only structured projects and dates with complete source text collapsed', () => {
  for(const language of ['zh','en']) {
    const view=harness(), mapped=host.summarize(structuredClone(reitPayload)), t=k=>view.client.__test.translate(language,k)
    const raw='Contract source text: '.repeat(60)
    mapped.reit.rights.projects=['Project A','Project B']; mapped.reit.rights.terms=[raw]
    mapped.reit.assumptions._disclosure.term_rule={asset_dates:['2044-03-03','not a date'],known_rights:[{rights_end:'2051-03-30'},{rights_end:'2061-03-30'}]}
    const tree=view.render('ReitPanel',{summary:mapped,t})
    const overview=find(tree,n=>n.props['aria-label']===t('reitOverview'))
    const facts=find(overview,n=>n.type==='dl'), detail=find(overview,n=>n.props['data-reit-contract-text'])
    assert.ok(!text(facts).includes(raw)); assert.ok(text(facts).includes('Project A / Project B'))
    for(const date of ['2044-03-03','2051-03-30','2061-03-30']) assert.ok(text(facts).includes(date))
    assert.ok(!text(facts).includes('not a date')); assert.equal(detail.props.open,undefined)
    assert.ok(text(detail).includes(raw)); assert.ok(text(detail).includes(t('reitVendorText')))
    assert.equal(text(find(detail,n=>n.type==='summary')),t('reitContractText'))
  }
})

test('REIT KPI hints are concise while full explanations remain accessible and unchanged', () => {
  const view=harness(), mapped=host.summarize(structuredClone(reitPayload)), raw='Long explanatory detail. '.repeat(40)
  mapped.hurdleNote=raw
  for(const key of ['historical_paid','annual_available','forward_12m']) {
    mapped.reit.income[key].basis=raw; mapped.reit.income[key].reason=raw
  }
  mapped.reit.lifecycle.basis=raw; mapped.reit.fiveYear.reason=raw
  const before=JSON.stringify(mapped)
  for(const language of ['zh','en']) {
    const tree=view.render('ReitPanel',{summary:mapped,t:k=>view.client.__test.translate(language,k)})
    const metrics=nodes(tree).filter(n=>n.type?.name==='Metric')
    for(const metric of metrics) {assert.ok(!metric.props.hint.includes(raw)); assert.ok(metric.props.hint.length<105)}
    const details=find(tree,n=>n.props['data-reit-metric-notes'])
    assert.equal(details.props.open,undefined); assert.ok(text(details).includes(raw))
    assert.equal(nodes(find(details,n=>n.type==='tbody')).filter(n=>n.type==='tr'&&n.props['data-reit-row']!==undefined).length,6)
    assert.ok(metrics.find(n=>n.props.key==='reitPaid').props.hint.includes(mapped.reit.income.historical_paid.period_start))
  }
  assert.equal(JSON.stringify(mapped),before)
})

test('US and SG market controls preserve Host markets and filter peer tables and plots', async () => {
  const metrics = (key, market) => ({key, name:`Fixture ${key}`, market, eps_cagr:.1,
    revenue_cagr:.08, avg_roe:.15, current_pe:12, current_pb:2, tsr:null})
  const mapped = host.summarize({...payload, target_metrics:metrics('TARGET', 'A'),
    peer_metrics:[metrics('USPEER', 'US'), metrics('SGPEER', 'SG')],
    industry:{...payload.industry}, driver_model:null})
  assert.deepEqual(mapped.peerMetrics.map(p => p.market), ['US', 'SG'])
  const view = harness(async url => ({ok:true,json:async()=>url.includes('/xborder/cached')
    ? {ok:true,entries:[]} : {ok:true,summary:mapped}}))
  let page = view.render('Page', {locale:'zh-CN'})
  find(page, n => n.type === 'form' && n.props.className === 'xb-form').props.onSubmit({preventDefault(){}})
  await tick()
  for (const market of ['US', 'SG', 'ALL']) {
    page = view.render('Page', {locale:'zh-CN'})
    const button = find(page, n => n.type === 'button' && n.props.key === market)
    assert.ok(button, `market control ${market}`)
    button.props.onClick()
    page = view.render('Page', {locale:'zh-CN'})
    const comparison = find(page, n => typeof n.type === 'function' && n.type.name === 'PeerComparison')
    assert.equal(comparison.props.marketFilter, market)
    for (const component of ['PeerComparison', 'PeerScatter']) {
      const tree = view.render(component, {summary:{...mapped,sector:'generic'}, t:k=>k, marketFilter:market})
      for (const [symbol, listing] of [['USPEER','US'], ['SGPEER','SG']]) {
        assert.equal(text(tree).includes(`Fixture ${symbol}`), market === 'ALL' || market === listing)
      }
    }
  }
})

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

test('Host leaves a missing centre or cross-currency valuation blank and preserves actual payouts', () => {
  const target = {...payload.target, financial_currency:'CNY', price_currency:'HKD', current_price_fin:null,
    years:[{year:2023, payout:-0.3}, {year:2024, payout:1.8}, {year:2025, payout:2.2, eps:3, bvps:4}]}
  const base = {...payload.valuations.base, buy_price_quote:null, hurdle_prices:{'0.07':123}}
  const out = host.summarize({...payload, central:null, target, target_metrics:null, valuations:{base}})
  assert.equal(out.central, null)
  assert.equal(out.buyPrice, null)
  assert.equal(out.scenarios[0].buyPrice, null)
  assert.equal(out.targetMetrics, null)
  assert.equal(host.summarize({...payload, target_metrics:{avg_payout:1.8}}).targetMetrics.avgPayout, 1.8)
  assert.deepEqual(host.summarize({...payload, peer_metrics:null}).peerMetrics, [])
  const historical = {label:'PE', points:[{year:2025,central_price:15}], current:null}
  assert.equal(host.summarize({...payload,central:historical}).central.current, null)
})

test('Host uses the same fixed CNY amounts calculated by Python', () => {
  const fx = '固定换算：1 HKD = 0.85 CNY'
  const target = {...payload.target, source_notes:{fx}}
  const base = {...payload.valuations.base, hurdle_prices_cny:{'0.07': 3.2, '0.05': 4}}
  const result = host.summarize({...payload, current_price_cny: 2.8815, target, valuations:{base}})
  assert.equal(result.fxSource, fx)
  assert.equal(result.currentPriceCny, 2.8815)
  assert.equal(result.buyPriceCny, 3.2)
  assert.equal(result.sellPriceCny, 4)
})

test('insurance payouts at a flat terminal dividend carry no whole-company trading verdict', async () => {
  const fixed = host.summarize({...payload,workbench:{recipe:{model_id:'insurance_sotp'}},valuations:{base:{
    terminal_mode:'perpetual',cash_flow_basis:'dps',perpetual_growth:0,buy_price_quote:3,zone:'sell',distance:.4,distance_kind:'drop'}}})
  assert.equal(fixed.fixedDividends,true)
  assert.equal(fixed.finiteDistributions,false)
  assert.equal(fixed.zone,'unknown')
  assert.equal(fixed.distance,null)
  const app = harness(async url=>({ok:true,json:async()=>url.includes('/cached')?{ok:true,entries:[]}:{ok:true,summary:fixed}}))
  const page = () => app.render('Page',{locale:'zh-CN'})
  find(page(),n=>n.type==='form').props.onSubmit({preventDefault(){}})
  await tick()
  const verdict = find(page(),n=>n.type?.name==='Verdict')
  const content = text(verdict.type(verdict.props))
  assert.match(content,/固定派息现值/)
  assert.doesNotMatch(content,/有限期|卖出|买入|需下跌/)
  const panel = harness().render('ValuationWorkbench',{workspace,summary:fixed,onResult(){},onDirty(){}})
  assert.match(text(panel),/固定派息现值/)
  assert.doesNotMatch(text(panel),/有限期股息现值/)
})

test('insurance finite horizon sensitivity and zero terminal reach the workbench and page', async () => {
  const fixture = spawnSync(python, ['-B', '-c', `import json
from tests.test_insurance_parts import insurance_bundle
from xborder.cli import _bundle_json
print(json.dumps(_bundle_json(insurance_bundle())))`], {
    encoding:'utf8', env:{...process.env, PYTHONPATH:'engine', PYTHONUTF8:'1'},
  })
  assert.equal(fixture.status, 0, fixture.stderr)
  const data = JSON.parse(fixture.stdout)
  const summary = host.summarize(data)
  assert.equal(summary.fixedDividends, false)
  assert.match(summary.terminalBasis, /显式期 30 年、终值 0、期后账面不计/)
  assert.equal(summary.zone, 'buy')
  assert.equal(summary.forecastYears, 30)
  assert.ok(Math.abs(summary.distance - (1 - 4.2415 / 4.8747964894)) < .00001)
  assert.equal(data.charts.operating.metrics[0].forecast.base.length, 30)
  assert.equal(summary.driverModel.trajectories.base.terminalMultiple, 0)
  const panel = harness().render('ValuationWorkbench', {workspace:data.workbench,summary,onResult(){},onDirty(){}})
  assert.match(text(panel), /显式期长度敏感性.*7%.*当前价隐含折现率/)
  assert.deepEqual(Array.from(summary.horizonSensitivity.cases, row => row.years), [15,20,25,30])
  assert.doesNotMatch(text(panel), /1×|退出 P\/B|基准账面现值/)
  for (const lang of ['zh', 'en']) {
    const app = harness(async url => ({ok:true, json:async () => url.includes('/cached') ? {ok:true,entries:[]} : {ok:true,summary}}))
    const page = () => app.render('Page', {locale:{getSnapshot:() => ({active:lang})}})
    find(page(), n => n.type === 'form').props.onSubmit({preventDefault(){}})
    await tick()
    const implied = text(find(page(), n => n.props.className === 'xb-implied'))
    assert.match(implied, lang === 'zh' ? /显式期 30 年、终值 0、期后账面不计/ : /30 explicit years; terminal value 0; post-horizon book value excluded/)
    assert.doesNotMatch(implied, /ROE|超出|growth/i)
    const verdict = find(page(), n => typeof n.type === 'function' && n.type.name === 'Verdict')
    assert.match(text(verdict.type(verdict.props)), lang === 'zh' ? /终值 0/ : /terminal value 0/)
    const chart = app.render('OperatingChart', {summary, t:k=>k, scenario:'base', showForecast:true})
    assert.match(chart.props.note, /finiteBasis/)
  }
})

test('insurance horizon table follows custom buy hurdles through replay and host summary', () => {
  const fixture = spawnSync(python, ['-B', '-c', `import json
from tests.test_insurance_parts import insurance_bundle
from xborder.cli import _bundle_json
from xborder.workbench import calculate, prepare
print(json.dumps([_bundle_json(calculate(prepare(insurance_bundle(r))["recipe"])) for r in (.06,.07,.0825)]))`], {
    maxBuffer: 8 * 1024 * 1024, // Three complete 30-year replay payloads exceed spawnSync's default buffer.
    encoding:'utf8', env:{...process.env, PYTHONPATH:'engine', PYTHONUTF8:'1'},
  })
  assert.equal(fixture.status, 0, fixture.stderr)
  const results = JSON.parse(fixture.stdout)
  for (const data of results) {
    const summary = host.summarize(data), rate = data.hurdles.buy
    const label = {0.06:'6%', 0.07:'7%', 0.0825:'8.25%'}[rate]
    assert.equal(summary.horizonSensitivity.hurdle, rate)
    assert.equal(data.workbench.business.hurdle, rate)
    const panel = harness().render('ValuationWorkbench', {workspace:data.workbench,summary,onResult(){},onDirty(){}})
    const content = text(panel)
    assert.ok(content.includes(`显式期长度敏感性 · ${label}`))
    assert.ok(content.includes(`${label} CNY/股`) && content.includes(`${label} HKD/股`))
    const base = data.valuations.base
    summary.horizonSensitivity.cases.forEach((row, i) => {
      const expected = base.years.slice(0,row.years).reduce((total,y,j) => total + y.dps / (1+rate)**(j+1),0)
      assert.ok(Math.abs(row.price_fin - expected) < 1e-10)
      assert.equal(row.current_irr, results[1].valuations.base.horizon_sensitivity.cases[i].current_irr)
    })
    assert.equal(summary.horizonSensitivity.cases[3].price_quote, summary.buyPrice)
  }
})

test('custom role rates drive the verdict, KPI colour, price legend and dated DCF table in both languages', async () => {
  const hurdles = {sell:0.06, buy:0.0825, sensitivity:0.105, grid:[0.06,0.0825,0.105]}
  const base = {...payload.valuations.base, buy_price_quote:12, sell_price_quote:14,
    sensitivity_price_quote:10, implied_discount_rate:0.075, zone:'hold'}
  const mapped = host.summarize({...payload, hurdles, forecast_years:3,
    target:{...payload.target, financial_currency:'CNY', price_currency:'HKD', current_price_fin:null},
    central:null, valuations:{...payload.valuations,base}})
  assert.deepEqual(mapped.hurdles, hurdles)
  assert.equal(mapped.forecastYears, 3)
  for (const language of ['zh','en']) {
    const props = {locale:{getSnapshot:() => ({active:language})}}
    const view = harness(async url => ({ok:true, json:async () => url.includes('/cached')
      ? {ok:true,entries:[]} : {ok:true,summary:mapped}}))
    let page = view.render('Page', props)
    find(page, n => n.type === 'form' && n.props.className === 'xb-form').props.onSubmit({preventDefault(){}})
    await tick()
    page = view.render('Page', props)
    const verdict = find(page, n => n.type?.name === 'Verdict')
    const {t} = verdict.props
    assert.match(text(verdict.type(verdict.props)), /6%.*8\.25%/)
    assert.equal(find(page, n => n.props.label === t('irr')).props.tone, 'hold')
    assert.ok(find(page, n => n.props.label === t('buyPriceLabel') && /8\.25%/.test(n.props.label)))
    assert.ok(find(page, n => n.props.label === t('sellPriceLabel') && /6%/.test(n.props.label)))
    assert.doesNotMatch(t('disclaimer'), /±|15%|20%/)
    const chart = view.render('PriceChart', {summary:mapped,t})
    assert.equal(chart.props.note, t('centralMissing'))
    for (const rate of ['6%', '8.25%', '10.5%']) assert.ok(text(chart).includes(rate))
    const points = [{year:2030,date:'2030-11-23',value:5}, {year:2033,date:'2033-11-23',value:null}]
    const beam = harness().render('DriverDcfBeamChart', {t, summary:{
      ...mapped, asOf:points[0].date, history:[], driverModel:{dcfPaths:{hurdle:{base:points}}}}})
    assert.ok(text(beam).includes('8.25% DCF'))
    assert.ok(find(beam, n => n.type === 'th' && text(n).includes('2033-11-23') && !text(n).includes('2032')))
    assert.equal(find(beam, n => n.type === 'tr' && n.props.key === 'base').children.at(-1).children[0], '—')
    assert.equal(find(beam, n => n.props.className === 'xb-beam-current'), undefined)
  }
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
    const reitResponse = await fetch(`http://127.0.0.1:${server.address().port}/xborder/recalculate`, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-xborder-client': 'web' },
      body: JSON.stringify(reitPayload.workbench.recipe),
    })
    const reitResult = await reitResponse.json()
    assert.equal(reitResponse.status, 200, JSON.stringify(reitResult))
    assert.equal(reitResult.summary.instrumentType, 'reit')
    assert.equal(reitResult.summary.buyPrice, reitPayload.lifecycle.hurdle_prices['0.07'].price)
    assert.equal(reitResult.workbench.recipe.snapshot.id, reitPayload.workbench.recipe.snapshot.id)
    assert.ok(reitResult.report.includes('residual_sensitivity'))
    const recalculated = []
    const editor = harness((url, options) => fetch(`http://127.0.0.1:${server.address().port}${url}`, options))
    const editorProps = {summary:reitResult.summary,result:reitResult,t:k=>k,onResult:body=>recalculated.push(body)}
    const editTree = () => editor.render('ReitPanel',editorProps)
    find(editTree(),n=>n.type==='input'&&n.props.name==='growth').props.onChange({target:{value:'2'}})
    await find(editTree(),n=>n.type==='button'&&text(n)==='reitRecalculate').props.onClick()
    assert.equal(recalculated.length,1)
    assert.equal(recalculated[0].workbench.recipe.assumptions.growth,.02)
    assert.deepEqual(recalculated[0].workbench.recipe.snapshot,reitResult.workbench.recipe.snapshot)
    assert.ok(recalculated[0].summary.buyPrice > reitResult.summary.buyPrice)
    assert.equal(recalculated[0].summary.reit.assumptions._disclosure.growth.origin,'user_override')
    assert.equal(recalculated[0].summary.reit.assumptions._disclosure.payout.origin,'default')
    const trendResults=[], trendEditor=harness((url,options)=>fetch(`http://127.0.0.1:${server.address().port}${url}`,options))
    const trendProps={summary:host.summarize(reitTrendPayload),result:{workbench:reitTrendPayload.workbench},t:k=>k,onResult:r=>trendResults.push(r)}
    const trendTree=()=>trendEditor.render('ReitPanel',trendProps)
    find(trendTree(),n=>n.props['data-reit-adopt-trend']).props.onClick()
    await find(trendTree(),n=>n.type==='button'&&text(n)==='reitRecalculate').props.onClick()
    assert.equal(trendResults.length,1)
    const applied=trendResults[0]
    assert.equal(applied.summary.reit.growthSource,'quarterly_trend_manual')
    assert.equal(applied.summary.reit.growthSampleSize,3)
    assert.equal(applied.workbench.recipe.growth_source,'quarterly_trend_manual')
    assert.equal(applied.summary.reit.growthEstimate.usable_for_baseline,false)
    assert.ok(applied.summary.buyPrice>trendProps.summary.buyPrice)
    assert.ok(applied.report.includes('季报趋势（用户手动采用，3 个环比）'))
    assert.ok(applied.report.includes('仅作实验假设'))
    const appliedTree=trendEditor.render('ReitPanel',{...trendProps,summary:applied.summary,result:applied})
    assert.ok(text(appliedTree).includes('reitTrendManual'))
    assert.ok(nodes(appliedTree).find(n=>n.type?.name==='Metric'&&n.props.key==='reitGrowthMetric').props.hint.includes('reitTrendApplied'))
    const customRecipe = structuredClone(reitPayload.workbench.recipe)
    Object.assign(customRecipe.assumptions, {buy_hurdle: .08, sell_hurdle: .06, sensitivity_hurdle: .1})
    const customResponse = await fetch(`http://127.0.0.1:${server.address().port}/xborder/recalculate`, {
      method: 'POST', headers: {'content-type': 'application/json', 'x-xborder-client': 'web'},
      body: JSON.stringify(customRecipe),
    })
    const custom = await customResponse.json()
    assert.equal(customResponse.status, 200, JSON.stringify(custom))
    assert.deepEqual(custom.summary.hurdles.grid, [.06, .08, .1])
    assert.equal(custom.summary.buyPrice, custom.summary.reit.lifecycle.hurdle_prices['0.08'].price)
    assert.notEqual(custom.summary.buyPrice, reitResult.summary.buyPrice)
    assert.ok(custom.report.includes('6% / 8% / 10%'))
    const view = harness(), t = key => view.client.__test.translate('zh-CN', key)
    const tree = view.render('ReitPanel', {summary: custom.summary, result: custom, t})
    assert.ok(nodes(tree).some(n => n.type?.name === 'Metric' && n.props.label === '8% 对应价（元/份）'))
    const legacyResponse = await fetch(`http://127.0.0.1:${server.address().port}/xborder/recalculate`, {
      method: 'POST', headers: {'content-type': 'application/json', 'x-xborder-client': 'web'},
      body: JSON.stringify({...workspace.recipe, model_version: '45b9a324ababb463'}),
    })
    const legacy = await legacyResponse.json()
    assert.equal(legacyResponse.status, 200, JSON.stringify(legacy))
    assert.equal(legacy.workbench.version_compatibility.status, 'legacy_recomputed')
    assert.equal(legacy.summary.buyPrice, result.summary.buyPrice)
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

test('business card and advanced controls edit the same assumptions and keep the computed prices until success', () => {
  const sent = [], app = harness((url, opt) => { sent.push(JSON.parse(opt.body)); return new Promise(() => {}) })
  const editor = structuredClone(workspace)
  const amounts = {low:12, base:24, high:36}
  editor.business = {description:'出售产品', scenarios:{low:'价格承压',base:'维持价格',high:'价格上涨'},
    controls:[{key:'net_margin',label:'销售净利率',unit:'%',reference:'历史财报'},
      {project_path:['division','*','overrides','cash'],label:'分部现金',unit:'亿元',factor:1e-8,
        defaults:{base:3,low:2,high:4}},
      {project_path:['exit'],label:'收尾',options:[{value:'stop',label:'结束'},{value:'stay',label:'持续'}]}],
    parts:[{label:'业务一',basis:'归母现金',values:amounts}], prices:amounts,quote_prices:amounts,hurdle:.07,
    current_price:25,price_currency:'CNY',financial_currency:'CNY'}
  editor.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(s => [s, {
    exit:'stop',division:[{year:2027,overrides:{cash:2e8}},{year:2028}]}]))
  const render = () => app.render('ValuationWorkbench',{workspace:editor,summary,dirty:true,onResult(){},onDirty(){}})
  const field = label => find(render(), n => n.props['aria-label'] === label)
  const change = (label,value) => field(label).props.onChange({target:{value}})
  const priceText = () => text(find(render(),n=>n.props.className==='xb-business-values'))
  const baseValues = priceText()
  const detail = find(render(),n=>n.props.className==='xb-research-details xb-model-details')
  assert.equal(detail.type,'details')
  assert.ok(text(find(render(),n=>n.props.className==='xb-business-sentence')).includes('维持价格'))
  assert.equal(field('生意假设 基准 分部现金 2').props.value,'3')
  change('生意假设 基准 分部现金 2','4.5')
  change('生意假设 基准 销售净利率','21')
  assert.equal(field('基准 净利率').props.value,'21')
  change('基准 净利率','19')
  assert.equal(field('生意假设 基准 销售净利率').props.value,'19')
  change('生意假设 基准 收尾','stay')
  assert.equal(priceText(),baseValues)
  assert.match(text(find(render(),n=>n.props.className==='xb-business-action')),/待计算/)
  find(render(),n=>n.type==='button'&&text(n)==='计算估值').props.onClick()
  assert.equal(sent[0].parameters.base.net_margin,.19)
  assert.deepEqual(sent[0].project_inputs.base.division,[{year:2027,overrides:{cash:2e8}},{year:2028,overrides:{cash:4.5e8}}])
  assert.equal(sent[0].project_inputs.base.exit,'stay')
  assert.deepEqual(sent[0].project_inputs.low,editor.recipe.project_inputs.low)
  assert.deepEqual(sent[0].project_inputs.high,editor.recipe.project_inputs.high)
  assert.equal(editor.recipe.project_inputs.base.division[1].overrides,undefined)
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

test('coal succession controls edit one scenario and keep the previous engine result until recalculation', () => {
  const calls = [], view = harness((url, opt) => { calls.push(JSON.parse(opt.body)); return new Promise(() => {}) })
  const editor = structuredClone(workspace)
  editor.recipe.model_id = 'coal'
  editor.model = {name:'煤炭',parameters:[],formulas:[],required:'储量'}
  editor.recipe.parameters = editor.defaults = {low:{},base:{},high:{}}
  const plan = {basis:'dps_per_share',currency:'CNY',annual_plan:[{year:2027,price:500,noncoal_cash:.2}],
    mine_schedule:{ref_price:500,cost:200,elasticity:.25,capacity_mt:150,
      projects:[{name:'新井',start:'2026-12-01',online:'2028-01-01',ramp_months:12,remaining_bn:1.2,raw_mt:4,yield_ratio:.75,ownership:.5}],
      exits:[{name:'旧井',date:'2030-09-01',capacity_mt:2}]}, sources:{}}
  editor.recipe.project_inputs = Object.fromEntries(['low','base','high'].map(s => [s,{coal_reserve_inputs:structuredClone(plan)}]))
  const rows = [{year:2027,price:499,closed_mt:1,new_mt:2,production_tonnes:123450000,utilization:.8765,parent_spend_bn:1.3}]
  const props = {workspace:editor,summary:{...summary,driverModel:{bridges:{base:{coal_reserves:{rows}}}}},onResult(){},onDirty(){}}
  const render = () => view.render('ValuationWorkbench', props)
  const input = label => find(render(), n => n.props['aria-label'] === '基准 ' + label)
  assert.equal(input('新井 剩余投入（亿元）').props.value, 12)
  assert.equal(input('旧井 退出日期').props.type, 'date')
  assert.ok(!input('2027 产量（百万吨）'))
  for (const [label, value] of [['2027 实现煤价','450'],['新井 剩余投入（亿元）','18'],
      ['新井 首产日期','2029-05-01'],['旧井 退出日期','2031-04-01'],['产量对煤价的响应系数','.45']]) {
    input(label).props.onChange({target:{value}})
  }
  const last = find(render(), n => n.type === 'details' && text(n).includes('上次计算的产量和投资'))
  assert.match(text(last), /123\.45/); assert.match(text(last), /87\.65/)
  find(render(), n => n.type === 'button' && text(n) === '计算并更新全部图表').props.onClick()
  const {low, base, high} = calls[0].project_inputs
  const schedule = base.coal_reserve_inputs.mine_schedule
  assert.equal(base.coal_reserve_inputs.annual_plan[0].price, 450)
  assert.equal(schedule.projects[0].remaining_bn, 1.8); assert.equal(schedule.projects[0].online, '2029-05-01')
  assert.equal(schedule.exits[0].date, '2031-04-01'); assert.equal(schedule.elasticity, .45)
  assert.deepEqual(low.coal_reserve_inputs, plan); assert.deepEqual(high.coal_reserve_inputs, plan)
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

test('contract-driven charts render value, operating and composition data', () => {
  const t = key => key
  const view = harness()
  const value = view.render('ValueChart', { summary, t, activeScenario: 'base' })
  assert.equal(value.props.title, 'chartValueTitle')
  assert.ok(String(value.props.note).includes('chartValueKindEquity'))
  assert.ok(text(value).includes('5.00%'))
  assert.ok(/9\.41/.test(text(value)))
  const operating = view.render('OperatingChart', {
    summary, t, scenario: 'base', showAllScenarios: false, showForecast: true,
  })
  assert.equal(operating.props.title, 'chartOperatingTitle')
  assert.ok(text(operating).includes('归母净利润'))
  const composition = JSON.parse(JSON.stringify(summary))
  composition.charts.composition = {
    available: true, scenario: 'base', rate: 0.07, currency: 'CNY',
    parts: [{ key: 'A', label: 'A', value: 120 }, { key: 'B', label: 'B', value: 30 }],
    total: 150, reported_total: 150, difference: 0, reconciled: true, note: null,
  }
  const parts = view.render('CompositionChart', { summary: composition, t })
  assert.equal(parts.props.title, 'chartCompositionTitle')
  assert.ok(text(parts).includes('chartCompositionTotal'))
  assert.ok(text(parts).includes('150.00'))
})

test('value chart never labels distribution PV as a buy or sell price', () => {
  const t = key => key
  const dividend = JSON.parse(JSON.stringify(summary))
  dividend.charts.semantics = { value_kind: 'dividend_pv', label: '每股分配现值', comparable: true }
  const tree = harness().render('ValueChart', { summary: dividend, t, activeScenario: 'base' })
  const note = String(tree.props.note)
  assert.ok(note.includes('chartValueKindDividend'))
  assert.ok(!note.includes('buyPriceLabel'))
  assert.ok(!note.includes('sellPriceLabel'))
})

test('Markdown report rendering supports headings and tables without raw HTML', () => {
  const t = key => key
  const markdown = '## 标题\n\n| 指标 | 数值 |\n| --- | --- |\n| A | 1 |\n\n<script>alert(1)</script>'
  const tree = harness().render('MarkdownReport', { markdown, t, onDownload() {} })
  assert.ok(text(tree).includes('标题'))
  assert.ok(text(tree).includes('指标'))
  assert.ok(text(tree).includes('A'))
  assert.ok(text(tree).includes('<script>alert(1)</script>'))
  assert.ok(!find(tree, node => node.type === 'script'))
})
test('value chart keeps computed rate controls when the default rate is empty', () => {
  const t = key => key
  const charts = JSON.parse(JSON.stringify(summary.charts))
  const valuation = charts.valuation
  for (const scenario of Object.values(valuation.scenarios)) {
    scenario.values[String(valuation.default_rate)].quote = null
  }
  valuation.default_available = false
  const tree = harness().render('ValueChart', { summary: { charts }, t, activeScenario: 'base' })
  assert.ok(nodes(tree).filter(node => node.type === 'button').length >= 2)
  assert.ok(text(tree).includes('chartValueDefaultMissing'))
})

test('value chart matches numeric rate keys including zero', () => {
  const t = key => key
  const charts = JSON.parse(JSON.stringify(summary.charts))
  const valuation = charts.valuation
  valuation.rates = [0, 0.05]
  valuation.default_rate = 0
  valuation.default_available = true
  for (const [index, scenario] of Object.values(valuation.scenarios).entries()) {
    scenario.values['0.0'] = { quote: 5 + index, status: 'ok' }
  }
  const tree = harness().render('ValueChart', { summary: { charts }, t, activeScenario: 'base' })
  assert.ok(text(tree).includes('0.00%'))
  assert.ok(text(tree).includes('6.00'))
})

test('mixed value bases are listed instead of plotted on one axis', () => {
  const t = key => key
  const charts = JSON.parse(JSON.stringify(summary.charts))
  charts.semantics.comparable = false
  charts.valuation.scenarios.low.value_kind = 'dividend_pv'
  charts.valuation.scenarios.low.value_label = '每股分配现值'
  const tree = harness().render('ValueChart', { summary: { charts }, t, activeScenario: 'base' })
  assert.ok(text(tree).includes('每股分配现值'))
  assert.equal(find(tree, node => node.type === 'svg'), undefined)
})

test('operating chart sorts periods and derives the y axis only from visible series', () => {
  const t = key => key
  const charts = { operating: { available: true, metrics: [{
    key: 'x', label: 'x', unit: 'CNY bn', scale: 1, percent: false,
    history: [],
    forecast: {
      base: [{ period: '2028', value: 3 }, { period: '2026', value: 1 }, { period: '2027', value: 2 }],
      low: [{ period: '2026', value: 1000 }],
      high: [],
    },
  }] } }
  const tree = harness().render('OperatingChart', {
    summary: { charts }, t, scenario: 'base', showAllScenarios: false, showForecast: true,
  })
  const path = find(tree, node => node.type === 'path')
  const xs = Array.from(path.props.d.matchAll(/[ML]([\d.]+) ([\d.]+)/g), match => Number(match[1]))
  assert.ok(xs[0] < xs[1] && xs[1] < xs[2])
  assert.ok(!text(tree).includes('1,000'))
})



test('composition without a same-rate reference renders the Python note', () => {
  const t = key => key
  const charts = JSON.parse(JSON.stringify(summary.charts))
  charts.composition = {
    available: true, scenario: 'base', rate: 0.07, currency: 'CNY',
    parts: [{ key: 'A', label: 'A', value: 2 }], total: 2,
    reported_total: null, card_total: 2, difference: null, reconciled: null,
    note: '缺少同情景、同利率的主估值参照',
  }
  const tree = harness().render('CompositionChart', { summary: { charts }, t })
  assert.ok(String(tree.props.note).includes('缺少同情景'))
  assert.ok(find(tree, node => node.props.className === 'xb-composition'))
})

test('markdown renderer keeps escaped table pipes inside one cell', () => {
  const t = key => key
  const markdown = '| A | B |\n| --- | --- |\n| x\\|y | LAST_CELL |'
  const tree = harness().render('MarkdownReport', { markdown, t, onDownload() {} })
  const cells = nodes(tree).filter(node => node.type === 'td').map(text)
  assert.deepEqual(cells, ['x|y', 'LAST_CELL'])
})

test('undo aborts an in-flight recalculation before restoring the previous draft', async () => {
  let signal, finish
  const app = harness((url, options) => {
    signal = options.signal
    return new Promise(resolve => { finish = resolve })
  })
  const editor = structuredClone(workspace)
  const results = []
  const props = { workspace: editor, summary, dirty: true, onResult: result => results.push(result), onDirty() {} }
  let tree = app.render('ValuationWorkbench', props)
  const input = find(tree, node => node.props['aria-label'] === '基准 净利率')
  input.props.onChange({ target: { value: '19' } })
  tree = app.render('ValuationWorkbench', props)
  find(tree, node => node.type === 'button' && text(node) === '计算并更新全部图表').props.onClick()
  tree = app.render('ValuationWorkbench', props)
  const undo = find(tree, node => node.type === 'button' && text(node) === '撤销待算修改')
  assert.ok(!undo.props.disabled)
  undo.props.onClick()
  finish({ ok: true, json: async () => ({ ok: true, summary }) })
  await tick()
  assert.equal(signal.aborted, true)
  assert.equal(results.length, 0)
})
test('operating chart follows the Python selected metric after a result change', () => {
  const t = key => key
  const history = [{ period: '2026', value: 0 }]
  const metric = (key, hist, forecast = {}) => ({ key, label: key, unit: 'CNY', scale: 1, percent: false, history: hist, forecast })
  const view = harness()
  view.render('OperatingChart', {
    t, summary: { charts: { operating: { available: true, selected: 'revenue',
      metrics: [metric('revenue', history)] } } },
    scenario: 'base', showAllScenarios: false, showForecast: true,
  })
  const tree = view.render('OperatingChart', {
    t, summary: { charts: { operating: { available: true, selected: 'roe',
      metrics: [metric('net_income', history), metric('roe', [], { base: history })] } } },
    scenario: 'base', showAllScenarios: false, showForecast: true,
  })
  assert.ok(String(find(tree, node => node.type === 'svg').props['aria-label']).includes('roe'))
  const pressed = nodes(tree).filter(node => node.type === 'button' && node.props['aria-pressed'])
  assert.deepEqual(pressed.map(text), ['roe'])
})

test('operating chart centers a zero-only series and shows one period label', () => {
  const t = key => key
  const metric = {
    key: 'x', label: 'x', unit: 'CNY', scale: 1, percent: false,
    history: [{ period: '2026', value: 0 }], forecast: {},
  }
  const tree = harness().render('OperatingChart', {
    t, summary: { charts: { operating: { available: true, selected: 'x', metrics: [metric] } } },
    scenario: 'base', showAllScenarios: false, showForecast: true,
  })
  const dot = find(tree, node => node.type === 'circle')
  assert.ok(Math.abs(Number(dot.props.cy) - 143) < 2)
  assert.equal(nodes(tree).filter(node => node.type === 'text' && text(node) === '2026').length, 1)
})
test('markdown renderer turns table line breaks into br elements', () => {
  const t = key => key
  const markdown = '| A | B |\n| --- | --- |\n| line1<br>line2 | x |'
  const tree = harness().render('MarkdownReport', { markdown, t, onDownload() {} })
  assert.equal(nodes(tree).filter(node => node.type === 'br').length, 1)
})

test('availability template and frequency receipts survive Host and actual panel rendering', () => {
  const result = spawnSync(python, ['-X', 'utf8', '-c', `import json
from tests.test_availability_sweep import exchange_bundle, annual_nim_bundle, interval_bundle
from xborder.cli import _bundle_json
print(json.dumps([_bundle_json(f()) for f in (exchange_bundle,annual_nim_bundle,interval_bundle)]))`], {
    encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
    env: {...process.env, PYTHONPATH: 'engine', PYTHONUTF8: '1'},
  })
  assert.equal(result.status, 0, result.stderr)
  for (const [i, payload] of JSON.parse(result.stdout).entries()) {
    const code = ['H01', 'B04', 'G01'][i]
    const expected = payload.caveats.find(c => c.code === code)
    assert.ok(expected)
    const summary = host.summarize(payload)
    assert.deepEqual(summary.caveats.find(c => c.code === code), expected)
    const panel = harness().render('CaveatBanner', {caveats: summary.caveats})
    assert.ok(text(panel).includes(expected.user_text))
  }
})

test('holding cash and received dividends are visible on the same valuation path', () => {
  const run = spawnSync(python, ['-B','-c',`import json
from tests.test_holding import holding
from xborder.cli import _bundle_json
print(json.dumps(_bundle_json(holding())))`], {encoding:'utf8',env:{...process.env,PYTHONPATH:'engine',PYTHONUTF8:'1'}})
  assert.equal(run.status,0,run.stderr)
  const data = JSON.parse(run.stdout)
  const summary = host.summarize(data)
  assert.equal(summary.terminalMode,'holding')
  assert.match(summary.terminalBasis,/期初/)
  const panel = harness().render('ValuationWorkbench',{workspace:data.workbench,summary,onResult(){},onDirty(){}})
  for (const label of ['应占合营利润','投资活动收到股息','首年剩余持股净回款','期初净现金','38.86','55.63'])
    assert.ok(text(panel).includes(label),label)
  assert.equal(data.charts.composition.reconciled,true)
  assert.equal(data.charts.valuation.scenarios.base.values['0.07'].quote,data.workbench.prices.base['0.07'])
  const op = harness().render('OperatingChart', {summary,t:k=>k,scenario:'base',showForecast:true})
  assert.match(text(op),/持股净回款/)
})
