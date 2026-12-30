"""Reviewed replay dependency manifests; acquisition/report-only files are excluded."""
from hashlib import sha256
from pathlib import Path

# Include shared arithmetic and the serializers used by each replay path.
STOCK_MODULES = """workbench model_specs valuation paths sales drivers cashflow models config caveats history shares share_bridge payout_bridge bank_capital bank_operating
business holding coal_business coal_reserves coal_succession nuclear nuclear_business
oil_reserves mineral unit_sales funding insurance_parts insurance_data diagnostics growth_basis providers/hk_statements providers/sales_interim providers/debt providers/brk_cover
events policy util fx roic investor_tax history_status tech_cycle tech_business tech_research tech_output usability""".split()
REIT_MODULES = """reit_workbench reit_valuation reit_math reit_metrics reit_assumptions caveats reit_coverage fund_coverage
reit_adjustments reit_growth reit_residual reit_data config workbench""".split()


def fingerprint(model, root=None):
    root = Path(root) if root is not None else Path(__file__).parent.parent
    modules = {"stock": STOCK_MODULES, "reit": REIT_MODULES,
               "index": ["index_math", "index_workbench", "config", "providers/etf", "fund_coverage", "workbench"]}[model]
    files = [f"xborder/{name}.py" for name in modules]
    if model == "stock":
        files.extend(["data/valuation_fx.yaml", "data/manual/split_basis.csv", "data/manual/sales_interim.csv"])
    digest = sha256(model.encode())
    for name in sorted(files):
        # Git checks out text with CRLF on some Windows development machines.
        # Match the LF archive used by DSH and the server; keep all other bytes.
        content = (root / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + content + b"\0")
    return digest.hexdigest()[:16]
