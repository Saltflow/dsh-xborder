/** Offline UI/PDF replay against an explicitly supplied local acceptance host. */
const fs = require('node:fs')
const path = require('node:path')
const { execFileSync } = require('node:child_process')
const assert = require('node:assert/strict')

async function main() {
  const args = Object.fromEntries(process.argv.slice(2).reduce((pairs, value, i, all) => i % 2 ? pairs : [...pairs, [value, all[i + 1]]], []))
  if (!args['--log']) throw Error('Provide --log for the isolated DSH CLI launch log; never paste its login token.')
  const { chromium } = require(process.env.XBORDER_PLAYWRIGHT || 'playwright')
  const { summarizeResearch } = await import('../research.js')
  const root = path.resolve(__dirname, '..')
  const output = path.resolve(args['--out'] || path.join(root, '.tmp/panel-check'))
  fs.mkdirSync(path.dirname(output), { recursive: true })
  let payload
  if (args['--receipt']) {
    const receipt = JSON.parse(fs.readFileSync(args['--receipt'], 'utf8'))
    payload = receipt.response || receipt.body || receipt
  } else {
    const fixture = JSON.parse(execFileSync(args['--python'] || 'python', ['-X', 'utf8', '-c',
      'import json; from tests.research_fixtures import context; from xborder.simulation import run_context; from xborder.research_report import render; c=context("bank",7); c["identity"]["canonical_name"]="Synthetic UI test - not company research"; r=run_context(c); print(json.dumps({"bundle":r,"report":render(r)}))'],
      { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'engine') }, encoding: 'utf8' }))
    payload = { ok: true, summary: summarizeResearch(fixture.bundle), report: fixture.report }
  }
  const symbol = payload.summary.symbol
  const log = fs.readFileSync(args['--log'], 'utf8')
  const url = log.match(/https?:\/\/127\.0\.0\.1:\d+[^\s]*/)?.[0]
  if (!url) throw Error('No loopback acceptance URL in launch log')
  const browser = await chromium.launch({ headless: true, ...(args['--browser'] ? { executablePath: args['--browser'] } : {}) })
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
    const errors = []
    let submitted
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/xborder/research', async route => {
      if (route.request().method() !== 'POST') return route.continue()
      submitted = route.request().postDataJSON().symbol
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) })
    })
    await page.goto(url, { waitUntil: 'domcontentloaded' })
    const nav = page.getByRole('button', { name: '跨市场投研', exact: true })
    await nav.waitFor({ timeout: 30000 })
    const intro = page.getByRole('button', { name: '继续', exact: true })
    if (await intro.isVisible()) await intro.click()
    await nav.click()
    await page.getByRole('textbox', { name: '公司代码', exact: true }).fill(symbol)
    await page.getByRole('button', { name: '开始研究', exact: true }).click()
    await page.locator('.xb-print-area').waitFor()
    assert.equal(submitted, symbol, 'The actual POST must preserve the selected security')
    assert.deepEqual(errors, [])
    await page.screenshot({ path: output + '.png', fullPage: true })
    await page.pdf({ path: output + '.pdf', format: 'A4', printBackground: true })
    const result = { kind: 'offline UI replay; no new research or model call', submitted, researchStatus: payload.summary.research.status, browserErrors: errors }
    fs.writeFileSync(output + '.json', JSON.stringify(result, null, 2))
    console.log(JSON.stringify(result))
  } finally { await browser.close() }
}

main().catch(error => { console.error(error.message.replace(/https?:\/\/[^\s]+/g, '[url]')); process.exitCode = 1 })
