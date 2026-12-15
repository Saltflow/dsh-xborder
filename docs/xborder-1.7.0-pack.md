# XBorder 1.7.0 打包清单

2026-12-13 在工作区执行 `npm run pack:check`，以下为 `dsh-xborder` 的预览。共 143 个文件，解包后 2,430,421 字节。文件路径和大小已与本地逐项比对。未生成分发归档，未安装或发布。

## 提交前核对

预检时以下 12 个模块已进入本地打包清单，Git 尚未跟踪。仅提交已跟踪文件会造成引擎缺件。提交后应从干净检出再次核对文件清单和测试结果。

- `engine/xborder/etf_lookthrough.py`
- `engine/xborder/etf_reference.py`
- `engine/xborder/fund_coverage.py`
- `engine/xborder/providers/etf_actions.py`
- `engine/xborder/providers/etf_holdings.py`
- `engine/xborder/providers/etf_series.py`
- `engine/xborder/providers/gold_etf.py`
- `engine/xborder/providers/overseas_etf.py`
- `engine/xborder/providers/sg_reit.py`
- `engine/xborder/reference_report.py`
- `engine/xborder/reit_coverage.py`
- `engine/xborder/sg_reit.py`

## 按目录列出全部文件

路径相对于插件根目录。归档按现有白名单生成。仓库内的变更记录、测试及本清单保留在源码侧。

### 插件根目录（8）

- `LICENSE`、`PUBLISHING.md`、`README.md`、`client.js`、`cordis.patch.yml`
- `icon.svg`、`index.js`、`package.json`

### `engine/`（2）

- `README.md`、`requirements.txt`

### `engine/data/`（4）

- `industry_kpis.yaml`、`mineral_kpis.yaml`、`portfolio_sample_kpis.yaml`、`valuation_fx.yaml`

### `engine/data/events/`（2）

- `000858.SZ.yaml`、`600750.SS.yaml`

### `engine/data/manual/`（8）

- `README.md`、`ah_payout_receipts.csv`、`ah_share_receipts.csv`、`dbs_2019_2020.csv`、`hk_basis_receipts.csv`
- `reit_adjustment_classifications.csv`、`reit_appraisals.csv`、`reit_project_weights.csv`

### `engine/xborder/`（92）

- `__init__.py`、`__main__.py`、`autoprovider.py`、`bank_capital.py`、`bank_operating.py`
- `business.py`、`cache.py`、`cashflow.py`、`caveats.py`、`charts.py`
- `cli.py`、`coal_business.py`、`coal_reserves.py`、`coal_succession.py`、`config.py`
- `diagnostics.py`、`drivers.py`、`etf_lookthrough.py`、`etf_reference.py`、`events.py`
- `export.py`、`export_contract.py`、`export_profile.py`、`export_publish.py`、`fund_coverage.py`
- `funding.py`、`fx.py`、`growth_basis.py`、`history.py`、`history_status.py`
- `identity.py`、`industry.py`、`insurance_data.py`、`insurance_parts.py`、`investor_tax.py`
- `mineral.py`、`model_specs.py`、`model_versions.py`、`models.py`、`nuclear.py`
- `nuclear_business.py`、`oil_reserves.py`、`paths.py`、`payout_bridge.py`、`pipeline.py`
- `pit.py`、`pit_models.py`、`pit_reconstruction.py`、`pit_report.py`、`policy.py`
- `portfolio.py`、`portfolio_data.py`、`portfolio_history.py`、`portfolio_report.py`、`portfolio_tax.py`
- `reference_report.py`、`reit_adjustments.py`、`reit_assumptions.py`、`reit_coverage.py`、`reit_data.py`
- `reit_errors.py`、`reit_evidence.py`、`reit_growth.py`、`reit_math.py`、`reit_metrics.py`
- `reit_report.py`、`reit_residual.py`、`reit_valuation.py`、`reit_workbench.py`、`report.py`
- `repository.py`、`risk.py`、`roic.py`、`sg_reit.py`、`share_bridge.py`
- `share_documents.py`、`share_live.py`、`share_source.py`、`share_tolerance.py`、`shares.py`
- `tech_business.py`、`tech_cash_source.py`、`tech_cycle.py`、`tech_output.py`、`tech_research.py`
- `tech_usability.py`、`unit_sales.py`、`universe.py`、`usability.py`、`util.py`
- `valuation.py`、`workbench.py`

### `engine/xborder/providers/`（25）

- `__init__.py`、`brk_cover.py`、`company_profile.py`、`debt.py`、`eastmoney.py`
- `etf.py`、`etf_actions.py`、`etf_holdings.py`、`etf_series.py`、`gold_etf.py`
- `hk_basis.py`、`hk_cashflow.py`、`hk_statements.py`、`manual.py`、`overseas_etf.py`
- `reit.py`、`reit_quote.py`、`reit_tables.py`、`sec.py`、`sg.py`
- `sg_reit.py`、`stockanalysis.py`、`us.py`、`us_peers.py`、`yahoo.py`

### `locale/`（2）

- `en.json`、`zh.json`
