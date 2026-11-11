# XBorder development rules

This independent repository is the source of truth for the DSH plugin and Python engine. Do not hand-maintain another engine copy in trade_eyes_keeper. Preserve the old checkout as a rollback reference until independent acceptance is complete.

- Research is an explicit on-demand call. Do not introduce background refresh, scheduling, stop-loss or trade execution.
- A listing identifies a security, not an operating model. Preserve the selected listing, currency and per-share rights. Select each business model exactly once from sourced business evidence.
- Use DSH public retrieval, default-model selection and call preparation. Do not read or embed provider credentials. Text models extract evidence and assumptions; they do not generate or execute valuation code.
- Retain report bodies, raw-file/text hashes, dates, periods and locations. Search snippets never substitute for a report. Prefer structured financial observations where available, but label provider normalization and require primary business/restructuring evidence.
- Missing facts are not zero. Unresolved identity, ambiguous business, malformed extraction or incomplete transaction bridges must fail explicitly. No silent generic/financial-proxy fallback.
- Keep listed-company, acquired-asset and pro-forma histories separate. Completed transactions belong in opening balances; pending transactions belong in separate scenarios. Reconcile consideration, cash, debt, goodwill, equity and share issuance.
- Annual assumptions require units, evidence, basis and rationale. Short-term guidance cannot become seven years of guidance. Future values are not actuals. Retain losses, negative cash flow and capital constraints.
- Main valuation, sensitivities and heatmaps use the same Python model. Recompute dependent stocks after parameter shocks. Balance-sheet identity alone does not establish economic correctness.
- UI, Markdown and PDF consume the same schema 3 result. Display unavailable values as missing, not zero, and preserve source/assumption and current/pro-forma distinctions.
- Real-case acceptance is distinct from synthetic unit tests. Every declared business coverage claim requires a primary-disclosure numerical case. A correct data-gap failure does not count as a completed industry case.
- Keep private Git/local-tarball distribution. Do not publish npm packages unless explicitly requested.

Validate changes with `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`, `node --test tests/research_host.test.mjs`, and JS syntax checks. Create `.tmp` before tests. Document material changes and acceptance limitations in `docs/llm/proj4llm.md` and the linked implementation ledger.
