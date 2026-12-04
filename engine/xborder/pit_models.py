"""Explicit historical model selection; valuation formulas remain unchanged."""
from copy import deepcopy
from dataclasses import replace

from .drivers import build_driver_model
from .tech_cycle import TECH_TERMS
from .valuation import derive_assumptions


def intended_model(industry):
    profile = industry.get("profile")
    if profile == "generic" and any(t in industry.get("subsector", "") for t in TECH_TERMS):
        return "tech_cycle"
    return profile if profile in {"coal", "bank", "insurance", "nuclear", "nuclear_platform", "tech_cycle"} else "statement"


def reconstruction_gaps(snapshot):
    current = snapshot["current"]
    intended = intended_model(current.get("industry", {}).get("value", {}))
    panel = current.get("panel", {}).get("value", {})
    tier = panel.get("tier2", {})
    gaps = list(snapshot.get("model_gaps", []))
    if intended == "coal" and not tier.get("coal_reserve_inputs"):
        gaps.append("coal: 缺PIT分矿储量/接续及三情景现金计划 coal_reserve_inputs")
    if intended == "bank":
        metrics = {m.get("key"): m.get("points", []) for m in tier.get("metrics", [])}
        for name in ("net_interest_margin", "provision_ratio"):
            if not metrics.get(name) or any(p.get("value") is None for p in metrics[name]):
                gaps.append(f"bank: 缺PIT经营字段 {name}，不按0替代")
    for metric in tier.get("metrics", []):
        for point in metric.get("points", []):
            period = str(point.get("period", "")).removeprefix("FY")
            if period[:4].isdigit() and int(period[:4]) > int(snapshot["anchor"][:4]):
                gaps.append(f"{intended}: 经营历史含锚点后期间 {period}")
    if intended in {"nuclear", "nuclear_platform"}:
        # Current nuclear defaults must not stand in for historical financing policy.
        for name in ("units", "cashflow_policy"):
            if not tier.get(name):
                gaps.append(f"{intended}: 缺PIT {name}")
        policy = {"loan_rate", "debt_fraction", "repayment_years", "maintenance_to_depreciation", "basis", "source", "maintenance_basis"}
        if not policy <= tier.get("cashflow_policy", {}).keys():
            gaps.append(f"{intended}: 缺完整历史融资/维护政策，不能用当前默认值")
        for unit in tier.get("units", []):
            required = {"capacity_mw", "ownership_pct", "commercial_date", "operating_life_years", "tariff_cny_kwh", "utilization_hours"}
            if unit.get("status") != "operating":
                required |= {"construction_months", "static_cost_cny"}
            if any(unit.get(k) is None for k in required):
                gaps.append(f"{intended}/{unit.get('id')}: 机组关键字段不全，禁止继承当前技术参考值")
    if intended == "tech_cycle":
        for row in snapshot["annual"]:
            if row.get("value", {}).get("depreciation") is None:
                gaps.append(f"tech_cycle/{row['period_end']}: 缺折旧摊销")
    if intended not in {"statement", "tech_cycle", "insurance"} and panel.get("profile") != intended:
        gaps.append(f"{intended}: 缺匹配行业的PIT模型面板")
    return intended, gaps


def select_model(history, snapshot, settings):
    intended, gaps = reconstruction_gaps(snapshot)
    attempts = []
    if intended != "statement" and not gaps:
        panel = deepcopy(snapshot["current"].get("panel", {}).get("value") or
                         dict(profile="generic" if intended == "tech_cycle" else intended, tier2={}))
        try:
            assumptions = derive_assumptions(history, settings)
            model = build_driver_model(history, panel, assumptions, settings.forecast_years)
            attempts.append(dict(model=intended, status=(model or {}).get("status", "unavailable"),
                                 reason=(model or {}).get("reason")))
            allowed = {intended, "insurance_sotp"} if intended == "insurance" else {intended}
            if intended == "bank" and any(c.get("code") == "B01" and c.get("action") == "pause_valuation"
                                          for c in (model or {}).get("caveats", [])):
                return history, assumptions, panel, model, dict(model_used="bank", model_kind="specialized",
                    downgrade_reason=None, model_attempts=attempts)
            if model and model.get("profile") not in allowed:
                gaps.append(f"{intended}: 专用入口实际返回{model.get('profile')}，不得静默改称专用模型")
            elif model and model.get("status") in {"ok", "growth_unmodelled"}:
                return history, assumptions, panel, model, dict(model_used=model["profile"], model_kind="specialized",
                                                               downgrade_reason=None, model_attempts=attempts)
            gaps.append(f"{intended}: " + ((model or {}).get("reason") or "专用模型输入无法重建"))
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            gaps.append(f"{intended}: {exc}")
    # Preserve the historical portrait. Only this calculation copy enters the
    # existing non-financial statement calibration, including banks/insurers.
    proxy = replace(history, company=replace(history.company, sector="generic"))
    assumptions = derive_assumptions(proxy, settings)
    panel = dict(profile="statement", tier2={})
    model = build_driver_model(proxy, panel, assumptions, settings.forecast_years)
    reason = "；".join(gaps) if intended != "statement" else None
    if reason:
        reason += "；按用户授权降级为通用statement财务代理，原行业画像保留"
    attempts.append(dict(model="statement", status=(model or {}).get("status", "unavailable"), reason=(model or {}).get("reason")))
    return proxy, assumptions, panel, model, dict(model_used="statement", model_kind="proxy", downgrade_reason=reason,
                                                model_attempts=attempts)
