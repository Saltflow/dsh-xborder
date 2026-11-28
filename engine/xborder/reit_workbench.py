"""Portable REIT snapshots: recalculate frozen data without providers or manual-file reads."""
from copy import deepcopy

from .reit_data import ReitData, ReitFund, ReitPeriod, ReitDistribution, ReitRights
from .reit_valuation import compute_reit
from .workbench import digest
from .model_versions import fingerprint

VERSION = "reit-workbench-" + fingerprint("reit")


def build(data, evidence, assumptions=None):
    from .reit_assumptions import project_weight_evidence
    from .reit_residual import appraisal_evidence
    frozen = deepcopy(evidence)
    if "project_weights" not in frozen:
        frozen["project_weights"] = project_weight_evidence(data)
    if "asset_appraisal" not in frozen:
        frozen["asset_appraisal"] = appraisal_evidence(data)
    result = compute_reit(data, frozen, assumptions)
    snapshot_data = {"reit_data": data.to_dict(), "evidence": frozen}
    result["calculation_evidence"] = frozen
    result["workbench"] = {"recipe": {"model_id": "reit", "model_version": VERSION,
        "snapshot": {"id": digest(snapshot_data), "data": snapshot_data}, "assumptions": deepcopy(assumptions or {})}}
    return result


def calculate(request):
    if request.get("model_version") != VERSION:
        raise ValueError("REIT snapshot model version mismatch")
    snapshot = request["snapshot"]
    if snapshot["id"] != digest(snapshot["data"]):
        raise ValueError("REIT snapshot integrity check failed")
    raw = deepcopy(snapshot["data"]["reit_data"])
    raw["fund"], raw["rights"] = ReitFund(**raw["fund"]), ReitRights(**raw["rights"])
    raw["periods"] = [ReitPeriod(**p) for p in raw["periods"]]
    raw["distributions"] = [ReitDistribution(**p) for p in raw["distributions"]]
    return build(ReitData(**raw), snapshot["data"]["evidence"], request.get("assumptions"))


def load(args, company=None):
    import json
    from pathlib import Path
    from .cache import Cache
    from .providers.reit import ReitProvider
    from .reit_evidence import valuation_evidence
    assumptions = json.loads(Path(args.assumptions).read_text(encoding="utf-8")) if args.assumptions else {}
    if not isinstance(assumptions, dict):
        raise ValueError("REIT assumptions must be a JSON object")
    assumptions.update(getattr(args, "hurdle_overrides", {}))
    if args.residual_per_unit is not None:
        assumptions["residual_per_unit"] = args.residual_per_unit
    if args.growth_from_quarters:
        assumptions["growth_from_quarters"] = True
    provider = ReitProvider(Cache(offline=args.offline, force=args.refresh))
    company = company or provider.resolve(args.company)
    if company is None:
        raise ValueError("REIT identity not verified by basic information")
    from .reit_data import MEDIUM_TREND_RATIOS
    data = provider.load(company, quarter_limit=MEDIUM_TREND_RATIOS + 1)
    return build(data, valuation_evidence(provider, data), assumptions)
