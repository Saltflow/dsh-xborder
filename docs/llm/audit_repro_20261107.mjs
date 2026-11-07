// Offline cross-language contract probes. Input is the Python audit JSON.
import { readFileSync } from 'node:fs'
import { __test } from '../../index.js'

const evidence = JSON.parse(readFileSync(process.argv[2], 'utf8').replace(/^\uFEFF/, ''))
const summary = __test.summarize(evidence.cross_language_bundle)
const metrics = __test.metricsFor(evidence.python_peer_metric.history)
console.log(JSON.stringify({
  currency: {
    actualZone: summary.zone,
    expectedZone: 'buy',
    currentQuote: summary.currentPrice,
    displayedHurdleQuote: summary.buyPrice,
    expectedHurdleQuote: evidence.currency.expected_hurdle_quote,
    currentIrr: summary.currentIrr,
  },
  peerPe: {
    python: evidence.python_peer_metric.current_pe,
    javascript: metrics.currentPe,
  },
}, null, 2))
