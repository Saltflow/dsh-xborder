import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { collectResearch, summarizeResearch } from '../research.js'

const fixture = JSON.parse(execFileSync('python', ['-X', 'utf8', '-c',
  'import json; from tests.research_fixtures import context; print(json.dumps(context("bank")))'],
  { cwd: new URL('..', import.meta.url), env: { ...process.env, PYTHONPATH: 'engine' }, encoding: 'utf8' }))

const extractionContract = JSON.parse(execFileSync('python', ['-X','utf8','-c','import json; from xborder.contract import contract; print(json.dumps(contract()))'], {cwd:new URL('..',import.meta.url),env:{...process.env,PYTHONPATH:'engine'},encoding:'utf8'}))

function harness({marketFailure=false, modelFailure=false, truncated=false, toolCall=false, staged=false, streamFailure=false}={}) {
  const extracted = structuredClone(fixture)
  extracted.opening.date = new Date().toISOString().slice(0,10)
  extracted.evidence.forEach(e => e.source_id='source-1')
  extracted.source_metadata = {'source-1': {primary_source:true,published_at:fixture.as_of,reason:'synthetic primary fixture'}}
  let searches=0, calls=0
  const services = {
    web: {
      async search() { searches++; return {sources:[{url:'https://example.com/report',title:'fixture'}]} },
      async fetch() { return {statusCode:200,url:'https://example.com/report',truncated:false,body:{kind:'text',content:fixture.sources[0].text}} },
    },
    agentDefaultModel: { currentSelection() { return {provider:'synthetic',model:'test'} } },
    llm: { async prepareCall(config) {
      calls++
      return {config:{...config,maxTokens:42000}, async *stream(request) {
        assert.equal(request.maxTokens,42000,'Host must preserve the DSH model output configuration')
        if(modelFailure) {yield {type:'finish',reason:{kind:'error',failure:{message:'provider failed'}}};return}
        if(streamFailure) {yield {type:'tool-call-delta',argumentsDelta:'{\"gaps\":['};throw new Error('provider stream failed')}
        if(truncated) {yield {type:'text-delta',text:'{"gaps":['};yield {type:'finish',reason:{kind:'max-tokens'}};return}
        if(toolCall) {yield {type:'block-end',block:{type:'tool-call',name:'submit_research',arguments:JSON.stringify(extracted)}};yield {type:'finish',reason:{kind:'tool-calls'}};return}
        let response=extracted
        if(staged) {
          const stage=JSON.parse(request.messages[0].content[0].text).stage
          if(stage==='evidence') response={identity:extracted.identity,evidence:extracted.evidence,source_metadata:extracted.source_metadata,segments:[{id:extracted.segments[0].id,profile:'bank',evidence_ids:extracted.segments[0].evidence_ids}],numerical_ready:true,gaps:[]}
          else if(stage==='foundation') {response={...extracted,evidence:extracted.evidence.map(e=>Object.fromEntries(Object.entries(e).reverse()))};delete response.segments}
          else if(stage.startsWith('segment:')) response={segment:extracted.segments[0],evidence:[],gaps:[]}
          else throw Error('unexpected stage')
        }
        yield {type:'text-delta',text:JSON.stringify(response)}
        yield {type:'finish',reason:{kind:'stop'}}
      }}
    }},
  }
  const runner = async (_settings,args) => {
    if(args[0]==='identity') return fixture.identity
    if(args[0]==='research-contract') return extractionContract
    if(args[0]==='market') {
      if(marketFailure) throw new Error('quote unavailable')
      return {ticker:'TEST',price:10,date:fixture.as_of,fx_quote_to_fin:1,url:'https://example.com/quote'}
    }
    throw new Error('unexpected command')
  }
  return {ctx:{get:name=>services[name]},runner,counts:()=>({searches,calls})}
}

test('DSH services feed source-bound context; Python is not replaced by model code', async () => {
  const h=harness()
  const result=await collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner)
  assert.equal(result.identity.listing.ticker,'TEST')
  assert.equal(result.sources.length,2)
  assert.equal(result.quote.price,10)
  assert.ok(result.sources.every(s=>s.text_sha256.length===64))
  assert.equal(h.counts().calls,1)
  const computed=JSON.parse(execFileSync('python',['-X','utf8','-c',
    'import json,sys; from xborder.simulation import run_context; print(json.dumps(run_context(json.load(sys.stdin))))'],
    {cwd:new URL('..',import.meta.url),input:JSON.stringify(result),encoding:'utf8',env:{...process.env,PYTHONPATH:'engine'}}))
  const summary=summarizeResearch(computed)
  assert.equal(summary.schemaVersion,3)
  assert.equal(summary.buyPrice,computed.scenarios.base.hurdle_prices_quote['0.07'])
})

test('missing framework capability fails explicitly', async () => {
  await assert.rejects(collectResearch({get:()=>undefined},{timeoutMs:100},'TEST'),/unavailable/)
})

test('deadline and caller cancellation have distinct errors and retain diagnostics', async () => {
  const h = harness()
  const waitingRunner = (_settings, _args, signal) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), {once:true})
  })
  await assert.rejects(collectResearch(h.ctx,{timeoutMs:10},'TEST',undefined,waitingRunner), error => {
    assert.equal(error.code,'research-timeout')
    assert.match(error.message,/超过本次调用/)
    assert.equal(error.researchAttempt.symbol,'TEST')
    return true
  })
  const controller = new AbortController()
  const pending = collectResearch(h.ctx,{timeoutMs:1000},'TEST',controller.signal,waitingRunner)
  controller.abort()
  await assert.rejects(pending, error => {
    assert.equal(error.code,'aborted')
    assert.match(error.message,/已取消/)
    assert.equal(error.researchAttempt.symbol,'TEST')
    return true
  })
})

test('already cancelled requests never start Python or model work', async () => {
  const controller = new AbortController()
  controller.abort()
  let calls = 0
  await assert.rejects(collectResearch(harness().ctx,{timeoutMs:1000},'TEST',controller.signal,async()=>{calls++}), error => error.code==='aborted')
  assert.equal(calls,0)
})

test('failed quote is a gap and never an invented current price', async () => {
  const h=harness({marketFailure:true})
  const result=await collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner)
  assert.ok(result.gaps.some(g=>g.includes('quote')))
})

test('provider errors are not treated as successful extraction', async () => {
  const h=harness({modelFailure:true})
  await assert.rejects(collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner),/provider failed/)
})

test('truncated model output is retained and never parsed as a valid report', async () => {
  const h=harness({truncated:true})
  await assert.rejects(collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner),error=>{
    assert.match(error.message,/输出上限/)
    assert.equal(error.researchAttempt.attempts[0].raw_response,'{"gaps":[')
    assert.equal(h.counts().calls,1)
    return true
  })
})

test('structured submission collects data without invoking an executable tool', async () => {
  const h=harness({toolCall:true})
  const result=await collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner)
  assert.equal(result.segments.length,1)
  assert.equal(result.extraction.attempts[0].finish.kind,'tool-calls')
})

test('an unavailable result has no valuation or misleading zero IRR', () => {
  const summary=summarizeResearch({schema_version:3,status:'unavailable',research_context:{identity:fixture.identity},scenarios:{}})
  assert.equal(summary.buyPrice,null)
  assert.equal(summary.currentIrr,null)
  assert.equal(summary.zone,'unknown')
})

// Report budgets must not let many small web pages crowd out statement pages.
import { sourceViews, disclosureQueries, linkedPdfs, listingCheck } from '../evidence.js'
test('PDF excerpts retain substantive statement pages after a long contents section', () => {
  const pages = ['[page 1]\nAnnual report 2025', ...Array.from({length:20},(_,i)=>`[page ${i+2}]\nTable of contents segment cash flow balance sheet `+'index '.repeat(300)), '[page 22]\nConsolidated balance sheet\nCash 100 Debt 20 Equity 80', '[page 23]\nConsolidated cash flows\nOperating cash flow 50']
  const report = {id:'report',title:'Annual report 2025',url:'https://issuer.example/report.pdf',text:pages.join('\n'),raw_sha256:'abc'}
  const news = Array.from({length:20},(_,i)=>({id:'news'+i,title:'news',url:'https://news.example/'+i,text:'news '.repeat(500)}))
  const views=sourceViews([...news,report])
  const pdf=views.find(s=>s.id==='report')
  assert.ok(pdf.pages_included.includes(22))
  assert.ok(pdf.text.includes('Cash 100 Debt 20 Equity 80'))
  assert.equal(views.filter(s=>!s.raw_sha256).length,3)
})

test('explicit page requests are prioritized and preserve literal source quotes', () => {
  const report={id:'audit',title:'Acquired asset audit',url:'https://issuer.example/audit.pdf',raw_sha256:'abc',text:Array.from({length:35},(_,i)=>`[page ${i+1}]\n`+'boring '.repeat(300)).join('\n')}
  const view=sourceViews([report],[{source_id:'audit',pages:[35]}])[0]
  assert.ok(view.pages_included.includes(35))
  assert.equal(view.excerpt_truncated,true)
  assert.ok(report.text.includes(view.text.split('\n')[1]))
})


test('evidence, financial foundation and segment paths are extracted separately', async()=>{
 const h=harness({staged:true})
 const result=await collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner)
 assert.equal(h.counts().calls,3)
 assert.deepEqual(result.extraction.attempts.map(a=>a.stage),['evidence','foundation','segment:operating'])
 assert.deepEqual(result.segments[0].paths,fixture.segments[0].paths)
 assert.equal(result.evidence.length,fixture.evidence.length+1)
})

test('provider stream exceptions retain partial tool arguments', async()=>{
 const h=harness({streamFailure:true})
 await assert.rejects(collectResearch(h.ctx,{timeoutMs:10000},'TEST',undefined,h.runner),error=>{
  assert.equal(error.researchAttempt.attempts[0].raw_arguments,'{"gaps":[')
  assert.equal(error.researchAttempt.attempts[0].error,'provider stream failed')
  return true
 })
})


test('issuer disclosure discovery covers both A and H venues without changing the selected listing',()=>{
 const identity={canonical_name:'中国海洋石油',name_en:'CNOOC',listing:{ticker:'600938.SS'},listings:['600938.SS','0883.HK']}
 const queries=disclosureQueries(identity,2026)
 assert.ok(queries.some(q=>q.includes('site:hkexnews.hk')))
 assert.ok(queries.some(q=>q.includes('site:static.cninfo.com.cn')))
 assert.equal(identity.listing.ticker,'600938.SS')
})

test('report landing pages yield bounded HTTPS PDF locations rather than becoming report evidence',()=>{
 assert.deepEqual(linkedPdfs('<a href="../2026/report.pdf#page=1">report</a><iframe src="http://example.com/no.pdf"></iframe>', 'https://issuer.example/reports/index.html'),['https://issuer.example/2026/report.pdf'])
})


test('a misleading search title cannot override a different stock code printed on the report',()=>{
 const id={listing:{ticker:'000958.SZ'},listings:['000958.SZ']}
 assert.equal(listingCheck('[page 1] 江西赣粤高速公路 公司代码：600269 公司简称：赣粤高速',id).listing_match,false)
 assert.equal(listingCheck('公司代码：000958',id).listing_match,true)
 assert.equal(listingCheck('股票代號：00883', {listing:{ticker:'600938.SS'},listings:['600938.SS','0883.HK']}).listing_match,true)
})

test('traditional Chinese financial statement pages participate in report page selection',()=>{
 const report={id:'r',title:'annual',url:'https://issuer.example/r.pdf',raw_sha256:'abc',text:Array.from({length:25},(_,i)=>`[page ${i+1}]\n`+'普通文字 '.repeat(500)).join('\n')+'\n[page 26]\n綜合財務狀況表 現金流量表 資產負債表 總股本 儲量 產量'}
 assert.ok(sourceViews([report])[0].pages_included.includes(26))
})
