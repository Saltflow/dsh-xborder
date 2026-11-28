"""Terminal asset scenarios; observations and future realization assumptions stay separate."""
import csv
from copy import deepcopy

from .config import MANUAL_DIR
from .reit_math import evaluate_path, number
from .reit_metrics import plus_years


def appraisal_evidence(data):
    path = MANUAL_DIR / "reit_appraisals.csv"
    if not path.exists():
        return None
    with path.open(encoding="utf-8", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["code"] == data.fund.code
                and r["disclosed"] <= data.as_of and r["observed"] <= data.as_of]
    if not rows or not data.fund.shares:
        return None
    row = max(rows, key=lambda r: (r["observed"], r["disclosed"]))
    if any(b["date"] > row["observed"] for b in data.breakpoints if b["kind"] == "asset_consolidation"):
        return None
    return {**row, "per_unit": number(row["asset_value"]) / data.fund.shares,
            "shares": data.fund.shares, "basis": "official_asset_appraisal"}


def residual_sensitivity(data, result, evidence, overrides):
    observed = evidence.get("asset_appraisal") if "asset_appraisal" in evidence else appraisal_evidence(data)
    supplied = overrides.get("residual_per_unit")
    amount = number(supplied) if supplied is not None else (observed or {}).get("per_unit")
    if amount is not None and (not number(amount) >= 0):
        raise ValueError("residual_per_unit must be nonnegative")
    note = ("官方历史资产评估值静态延用到期末，非官方期末预测；未核续期及处置权利" if observed else
            "未取得官方评估值；可用 --residual-per-unit 提供研究假设")
    if result["residual"]["kind"] == "zero_asset_recovery":
        note += "；正残值档与无偿受让条款冲突，仅作假定续期/可处置情景，不代表已取得该权利"
    note += "；资产评估并非净清算价值，未核期末债务及税费；留存现金独立结算"
    block = {"status": "assumption", "label": "研究假设", "official_appraisal": observed,
             "reference_per_unit": amount, "origin": "user_override" if supplied is not None else "official_observation" if observed else "missing",
             "note": note, "cost_warning": result["residual"]["warning"],
             "terminal_date": result["lifecycle"].get("horizon"), "scenarios": {}}
    baseline = result["lifecycle"]
    for fraction in (1.0, 0.5, 0.0):
        key = str(int(fraction * 100))
        item = {"status": "assumption", "fraction": fraction, "lifecycle": None, "five_year": None}
        block["scenarios"][key] = item
        if not baseline.get("cash_inflows") or (amount is None and fraction):
            item.update(availability="unavailable", reason=result.get("refusal") or note)
            continue
        recovery = (amount or 0) * fraction
        flows = deepcopy(baseline["cash_inflows"])
        old = number(result["residual"]["bridge"]["asset_recovery_per_unit"])
        for flow in flows:
            if flow["kind"] == "net_liquidation":
                flow["amount"] += recovery - old
        terms = result["assumptions"]
        path = evaluate_path(result["price"], data.as_of, flows, terms["buy_fee"], terms["buy_fixed_fee"], result["hurdles"]["grid"])
        path.update(horizon=baseline["horizon"], solver_status=path["status"], status="conditional", estimated=True)
        item.update(availability="conditional", terminal_asset_per_unit=recovery, lifecycle=path)
        early = baseline["horizon"] <= plus_years(data.as_of, 5)
        item["five_year"] = deepcopy(path if early else result["five_year"])
        item["five_year_note"] = ("五年内到期：按实际提前清算日计算，不是完整五年持有" if early else
                                 "仅改变到期清算敏感性；五年出售价值固定为零资产残值基准，不传导期末回收假设")
    return block
