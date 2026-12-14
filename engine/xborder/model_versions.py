"""Reviewed replay dependency manifests; acquisition/report-only files are excluded."""
from hashlib import sha256
from pathlib import Path

# Include shared arithmetic and the serializers used by each replay path.
STOCK_MODULES = """workbench model_specs valuation paths drivers cashflow models config caveats history shares bank_capital bank_operating
business holding coal_business coal_reserves coal_succession nuclear nuclear_business
oil_reserves mineral unit_sales funding insurance_parts insurance_data diagnostics growth_basis providers/hk_statements providers/debt
events policy util fx roic investor_tax history_status tech_cycle tech_business tech_research tech_output""".split()
REIT_MODULES = """reit_workbench reit_valuation reit_math reit_metrics reit_assumptions caveats
reit_adjustments reit_growth reit_residual reit_data config workbench""".split()


def fingerprint(model, root=None):
    root = Path(root) if root is not None else Path(__file__).parent.parent
    modules = {"stock": STOCK_MODULES, "reit": REIT_MODULES}[model]
    files = [f"xborder/{name}.py" for name in modules]
    if model == "stock":
        files.append("data/valuation_fx.yaml")
    digest = sha256(model.encode())
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + (root / name).read_bytes() + b"\0")
    return digest.hexdigest()[:16]
