# REIT panel, round 1 — 2026-11-29

> 历史记录，路径已迁移。工作区及用户目录已泛化为占位符；原结论、日期、提交与证据引用保留。旧安装命令不作为当前指引；当前包根为 `<repo>/packages/xborder`。

Source: `<repo>/packages/xborder`, branch `main`, base commit `12cb03c`.
These changes are uncommitted. No installation path, profile, calculation engine, model version, hurdle, package name, private flag or distribution file list changed.

## Delivered

- Host forwards income unchanged and includes term scenarios, residual appraisal evidence, distributions and periods from the frozen snapshot, assumptions/disclosure, growth, gaps, cash basis, sensitivities and refusal diagnostics.
- Nested dated cash ledgers are compacted into cash summaries; baseline annual distributions and exit proceeds are grouped for display. Full recipe/snapshot data remains available for replay.
- The bilingual panel contains overview, seven KPI cards, term/residual/hurdle tables, distribution dates, quarterly DPU, cash summaries, eight numeric assumption controls, gaps/sources and a collapsed report.
- Unavailable results retain the same sections, source evidence and refusal reason; absent valuation values remain missing.
- JSON textarea removed. Advanced snapshot controls import/export files; recalculation still uses `/xborder/recalculate`.
- The baseline is labelled project weighted only when the engine actually uses that rule. Residual input explicitly affects sensitivity only. Percent inputs convert to ratios, and edits preserve untouched assumptions and the frozen snapshot.
- Charts and visual/interaction refinement remain in round 2, pending user acceptance.

## Verification

- `npm run check` passed for all three monorepo packages (also run by `npm test`).
- `npm test` was attempted unchanged: 859 Python tests passed; 68 setup errors arose because the pre-existing `.tmp/pytest` directory denied access. Original log: `.tmp/reit-full-test.log`. No ACLs or assertions changed.
- Full rerun: `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/reit-panel-pytest -o addopts= -q`: **927 passed**, 60 dependency deprecation warnings. Log: `.tmp/reit-pytest.log`.
- `node --test tests/workbench.test.mjs`: **57 passed** (previously 53). Log: `.tmp/reit-node-final.log`.
- Component coverage includes both languages/states, table headings and values, absence of textarea, scoped percentage edits, import failure, reset, source link safety, date distinctions and exclusion of YTD/future disclosures.
- The integration test edits growth through the actual component callback, calls the existing Host route and Python engine, and verifies changed valuation, unchanged snapshot, and default provenance for untouched payout.
- `npm run pack:check` and `git diff --check` passed. A local private-package archive was built; all **89 packaged files** matched working-tree bytes. No publish/install/commit was performed.
- Packaged source SHA-256: `index.js` = `f54cc232602473f611f819c2192b1cf1125789ea42402eed05af0af11f4d1557`; `client.js` = `57fee476aca995b14476151ae56ce3909f0edb62d752e3273aef476b15245ca0`.

## Acceptance limits

Tests use explicit synthetic frozen data. They establish forwarding, rendering structure and real local replay, not current market-data completeness or DSH visual acceptance. **Restart DSH to load the frontend changes**, then research/recalculate a conditional REIT and an unavailable REIT such as 508081 for user acceptance. No desktop restart or live acquisition was performed in this round.
