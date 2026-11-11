# XBorder 1.3.0 implementation and acceptance ledger

This is an implementation candidate. Offline checks are not real-disclosure or DSH UI acceptance. Do not describe the approved plan as fully accepted until every business row below has a real report case and the installed click-to-report path is verified.

## Architecture

```mermaid
flowchart TD
    A[Explicit research request] --> B[Issuer and selected listing]
    B --> C[DSH search and fetch]
    C --> D[Primary report bodies and page-preserving PDF adapter]
    D --> E[Default DSH model extracts evidence and missing-report queries]
    E -->|Acquired asset names and audit reports| C
    E --> F[ResearchContext validation]
    F --> G[One evidence-based ModelSelection]
    G --> H[Python annual business paths]
    F --> I[Separate actual and pending transaction bridges]
    I --> H
    H --> J[Cash debt equity shares dividends and terminal value]
    J --> K[Same-model sensitivity and transaction matrix]
    J --> L[Schema 3 JSON]
    K --> L
    L --> M[UI Markdown and browser-print PDF]
```

## Design rules

1. Security aliases only identify the issuer and selected listing. They never select an operating model. Disclosed business descriptions select models; ambiguous descriptions stop with a gap.
2. The Host owns a single call's downloaded source bodies and SHA256 hashes. Literal quotations, dates, periods and locations accompany evidence. Search snippets are discovery only.
3. No executable valuation code from the text model. Python uses explicit input contracts, units and deterministic calculations.
4. Missing is not zero. Unsupported business, incomplete transaction, inconsistent units or failed evidence validation cannot fall back to generic valuation.
5. Actuals, guidance, estimates and assumptions are distinct. Forecast inputs are annual paths; no implicit seven-year extrapolation.
6. Opening balances must be bridged to the research date with a stated actual/estimate basis. The first projected period excludes elapsed days. Discounting uses dates, not an unconditional one-year first interval.
7. Current operations and pending acquisitions remain separate. Listed, acquired-asset and pro-forma histories stay separate. Cash acquired, cash consideration, debt, goodwill, equity consideration and retained earnings must reconcile.
8. Parent-attributable, proportionate modelling is explicit; it is not a statutory consolidated statement. Segment equity allocation, minority ownership and internal transactions cannot be counted twice.
9. Main valuation, sensitivities and matrices call the same simulation. Losses and funding gaps remain visible. Profit is not automatically distributable cash.
10. Research occurs only on demand. No background refresh, scheduler, stop-loss, execution service or npm publication is added.

## Baseline and independent delivery

- Original plugin and parent worktree were preserved; baseline file hashes are in `baseline_20261111.json`.
- Baseline commit: `03f887ee4a5e9e4e7c01e4cc6408f0dc125e71c3`.
- Original package SHA256: `9e1e85ab0bee067c4ec45be58823e25eb6fd5446d5f28575611641d1f48f4dd3`.
- New independent project: `E:/CodeBases/dsh-xborder`, branch `codex/business-research`.
- Repository includes the engine, plugin, fixtures and tests. No parent-project runtime, Bot or scheduler dependency is introduced.
- Legacy numeric helpers remain for regression comparison; the public report pipeline requires a ResearchContext and cannot call the old generic report path.

## Implemented contracts

`identity.py` preserves selected A/H listings and known issuer pairs. `research.js` uses DSH web and default-model services, retains failed retrievals, follows up missing asset report searches with bounded rounds, and preserves model responses. `documents.py` extracts PDF pages or rejects unreadable scans. `research_context.py` validates sources, evidence, paths and bridges. `simulation.py` calculates operating paths, financing, dividends and terminal values. `research_report.py` and `client.js` render schema 3.

The terminal method is explicitly shareholder dividends plus a sum-of-parts terminal equity value. Financial segments use segment PB; operating segments use segment PE; remaining corporate net assets and capitalized corporate costs are separate. Multiples are assumptions, not independently researched fair values.

## Coverage and acceptance

| Business path | Offline calculation / ledger case | Real disclosure numerical case |
|---|---|---|
| Coal | Covered | Pending |
| Oil and gas | Covered | Pending |
| Thermal power | Covered | Pending |
| Hydro | Covered | Pending |
| Wind | Covered | Pending |
| Solar | Covered | Pending |
| Nuclear | Covered | Pending |
| Banking | Covered | Pending |
| P&C insurance | Covered | Pending |
| Life insurance | Covered | Pending |
| Shipping | Covered | Pending |
| Telecom | Covered | Pending |
| Internet | Covered | Pending |
| Gaming | Covered | Pending |
| Pharmaceuticals | Covered | Pending |
| Beverages, including beer and spirits | Covered shared quantity/price contract | Pending each business subtype |
| Appliances | Covered | Pending |
| Railway freight | Covered | Pending |
| Ports | Covered | Pending |
| Coal chemicals | Covered | Pending |

Additional tests cover A/H identity, changing tickers while keeping business evidence, business changes, unknown business rejection, negative earnings, construction without operating revenue, CSM versus cash, bank asset growth, same-model heatmaps, closing-date/placement-share matrices and actual-period discounting.

Real PDF adapter receipt: CNOOC annual report, HKEX `https://www1.hkexnews.hk/listedco/listconews/sehk/2025/0408/2025040800614_c.pdf`, 163 pages, 152456 extracted characters, raw SHA256 `2ab0405a98fc4827f56858ca3b6a0971c862793b8708b27a144221673c736bda`. This proves PDF retrieval and parsing only. It is neither a latest-report completeness claim nor a completed investment model case.

## Remaining acceptance risks

- Known A/H issuer pairs are covered. New issuers still require provider resolution and report evidence; universal source-derived A/H linkage is not yet proven.
- Report retrieval and model extraction may produce explicit gaps. Literal quote/hash validation does not prove that the model interpreted every table correctly.
- The operating contracts are first implementations, not audited industry models. Fleet/project granularity is retained; grouped nuclear assets are not represented as individual reactors. Specialized product/channel and liability assumptions need real-case scrutiny.
- Life insurance CSM and investment cash are separated, but this is not a full actuarial liability model. Financial capital constraints use the stated modelling perimeter.
- Full real-case coverage, source completeness, installed DSH UI and PDF output require separate receipts before calling the release complete.

## Reproducible checks

```powershell
.venv/Scripts/python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q
node --test tests/research_host.test.mjs
node --check index.js
node --check research.js
node --check client.js
npm run pack
```

Synthetic fixtures are identified as such in both source and evidence. They must never be used as production company data.


## Background CLI acceptance on 2026-11-11

The working Desktop installation supplies DSH **0.2.2-rc.1** at
`C:/Users/one/AppData/Local/Programs/DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd`.
The default PATH shim is **0.1.1-rc.2** and was not used for acceptance.
The `xborder-acceptance` profile was launched with `--no-open`, a loopback listener and a hidden process. The ordinary Desktop process was not restarted. Its temporary candidate dependency/configuration was restored to the original plugin while acceptance remains incomplete.

Actual request receipts are retained under the independent project's `.tmp/acceptance/` directory. These are not synthetic financial cases:

- Earlier attempts exposed a plugin-imposed 16000-token cap, invalid structured tool JSON, and one 600-second timeout. The cap was removed; DSH's configured provider/model limits are preserved. Responses and stream failures are retained. Extraction now separates evidence, shared financial/transaction inputs and individual segment paths.
- Fourth-round CNOOC request: HTTP 200 in 346.91 seconds, research `unavailable`. Missing latest usable interim report, segment numerical detail and material transaction evidence. No valuation produced.
- Fourth-round 000958 request: HTTP 200 in 475.94 seconds, research `unavailable`. Missing latest post-transaction statements, acquired/disposed asset audits, referenced pro forma report and placement funding proof. No valuation produced.
- Reviewing those receipts exposed a misleading search hit: the downloaded half-year filing identified 600269 on its cover, not 000958. Cover-code checks now flag such reports; a different listed asset needs a separately sourced transaction relationship.
- One CNOOC annual-report PDF had 230 pages of broken font-mapped text. The adapter now rejects this condition explicitly rather than treating nonempty gibberish as usable financial evidence.
- A/H report discovery now searches both issuer listing venues while preserving the selected price/security. Linked PDF discovery follows report landing pages. Page ranking recognizes traditional Chinese financial headings.
- Headless Edge loaded the installed plugin successfully. A clearly labelled synthetic seven-year report rendered with no browser errors. Printing initially clipped at one page; fixing ancestor layout/overflow produced five complete pages with the final assumptions/source section retained. This is UI/PDF acceptance only, not real financial acceptance.

The full 20-row primary-disclosure numerical acceptance matrix is still pending. Do not promote this candidate as a completed release based on the passing offline suite or the successful explicit-gap responses.

Package provenance can be checked after a scoped commit with:

```powershell
python scripts/verify_release.py dist/dsh-xborder-1.3.0.tgz --out dist/release-receipt.json
```

This verifies every archive member byte-for-byte against the selected Git commit. It does not claim live research acceptance.

Independent-directory verification: 113 Python tests and 15 Host tests passed. The parent validation suite passed 7 tests. Credential-pattern scanning found no private keys or common provider/GitHub token literals in the 76 scoped source files. These checks do not replace the pending real numerical cases.


The Shenhua disclosure review additionally identified railway, ports and coal chemicals. These now have separate input contracts, capacity constraints and numerical price/cost paths; they are not mapped to oil/gas or a generic model. Their real disclosure numerical cases are also pending. Oil/gas trade is separate from owned production and reserves. Consumer shipments are sell-through plus channel inventory movement, with an inventory constraint. Intersegment profit and cash eliminations are separate ledger inputs.


Fifth-round live UI receipt: HTTP 200 in 586.728 seconds with no browser errors. The test initially addressed the workspace search input instead of the company-code textbox, so the actual submitted symbol was **601088.SS (Shenhua)**, not the intended CNOOC. The receipt is explicitly annotated and must not be counted as CNOOC UI acceptance. `scripts/check_panel.cjs` now selects the labelled company textbox and asserts the actual POST symbol; its synthetic replay submitted TEST correctly with zero model calls.

The Shenhua result was initially rejected because an extracted quotation removed a Chinese line break. Source-span validation now maps only layout whitespace back to the exact original substring, retains `extracted_quote` and the matching basis, and never joins numeric columns or changes letters/digits. Offline replay verified all 19 quotations and then returned the actual report-chain gaps. This remains an incomplete real numerical case.

Additional cash, inventory, trading and report-discovered business tests bring the current Python suite to 124 cases; Host remains 15. Real-case acceptance is still pending regardless of these test counts.


Sixth-round live UI receipt: the company-code textbox submitted **600938.SS**, verified from the actual POST. HTTP 200 in 652.041 seconds, zero browser errors, research `unavailable`. Evidence `ev-040` references `source-20`, which the extraction itself identified as a third-party annual-report mirror and which was excluded from accepted sources. The original generic quotation error was misleading; validation now identifies an absent/excluded source explicitly. The unaccepted evidence is not silently dropped or promoted. Latest primary annual/Q3 filings, acquisition ownership/closing evidence and full segment inputs remain gaps. No numerical valuation was produced.

Deadline expiry now returns `research-timeout` (HTTP 504) separately from caller cancellation (`aborted`). Both preserve the diagnostic attempt. Already-cancelled calls do not start Python or model work. Offline regression checks passed **125 Python tests and 17 Host tests** using the independent project's Python environment. A preliminary run with the global Python failed three PDF tests because that interpreter lacked pypdf; the declared project environment passed all tests. No additional paid model retry was made for these error-message fixes.

The final package is a candidate installed only in the isolated acceptance profile. The ordinary Desktop plugin remains on its original source. The isolated Host is stopped after verification; this task does not create a persistent research worker or background refresh. Architecture, operating formulas and offline checks are implemented, but the approved plan is **not fully accepted**: all twenty numerical real-disclosure cases, complete latest-report acquisition and the successful real numerical click-to-report path remain outstanding.
