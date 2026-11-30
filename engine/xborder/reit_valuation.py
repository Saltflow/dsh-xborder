"""Finite-rights REIT valuation. Missing economic evidence blocks only its outputs."""
from __future__ import annotations

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .reit_math import evaluate_path, npv, number, hurdle_settings, HURDLE_KEYS
from .reit_metrics import forecast_flows, grow_flows, income_metrics, plus_years, quarterly_flows

ALLOWED = {"payout", "payment_lag_days", "record_lag_days", "buy_fee", "buy_fixed_fee",
           "sell_fee", "sell_fixed_fee", "fee_source", "recurring_cash", "projects",
           "cash_sustainability_source", "liquidation", "exit_discount_rate",
           "exit_discount_source", "sale_allowed_source", "growth", "payment_schedule", "term_basis", "residual_per_unit"}
ALLOWED.update(HURDLE_KEYS)


def residual_policy(data):
    text = "".join(data.rights.terms)
    zero = "无偿受让" in text
    return {"positive_asset_recovery_default": 0,
            "kind": "zero_asset_recovery" if zero else "restricted_realization" if "租赁住房" in (data.rights.asset_type or "") else "finite_rights_only",
            "rule": "无偿受让：到期不计正资产回收，退役及清算成本另核" if zero else "缺合法可实现回收证据不计正残值；中途退出只能用有限剩余权利现金",
            "contract_term": data.fund.contract_term, "projects": data.rights.projects,
            "rights_summary": data.rights.terms, "source": data.rights.source,
            "source_kind": data.rights.source_kind, "costs_known": False,
            "warning": "零正残值不是零清算/退役成本，也不证明经营权期限已核实"}


def quote_price(data):
    quote = data.fund.quote
    price = number(quote["price"]) if quote.get("price") is not None else None
    if price is None or price <= 0 or not quote.get("timestamp"):
        return None, "报价或时间缺失"
    stamp = datetime.fromisoformat(quote["timestamp"]).astimezone(ZoneInfo("Asia/Shanghai")).date()
    age = (date.fromisoformat(data.as_of) - stamp).days
    if age < 0 or age > 4:
        return None, "报价晚于估值日或超过4个自然日；未用陈旧报价计算"
    return price, None


def validate(assumptions):
    hurdle_settings(assumptions)
    if assumptions.get("term_basis", "auto") not in ("auto", "contract"):
        raise ValueError("term_basis must be auto or contract")
    if number(assumptions.get("growth", 0)) <= -1:
        raise ValueError("growth must exceed -100%")
    if assumptions.get("payment_schedule", "report_lag") not in ("quarter_end", "report_lag"):
        raise ValueError("unknown payment_schedule")
    unknown = set(assumptions) - ALLOWED
    if unknown:
        raise ValueError(f"unknown REIT assumptions: {sorted(unknown)}")
    for key in ("buy_fee", "buy_fixed_fee", "sell_fee", "sell_fixed_fee"):
        if number(assumptions.get(key, 0)) < 0:
            raise ValueError(f"{key} cannot be negative")
    if number(assumptions.get("sell_fee", 0)) >= 1:
        raise ValueError("sell_fee must be below 100%")


def _compute_reit(data, evidence=None, assumptions=None):
    assumptions = assumptions or {}
    evidence = evidence or {"periods": []}
    validate(assumptions)
    settings = hurdle_settings(assumptions)
    price, quote_error = quote_price(data)
    result = {"schema_version": "reit-valuation-1", "code": data.fund.code,
              "as_of": data.as_of, "price": price, "quote": data.fund.quote,
              "fund": data.to_dict()["fund"], "rights": data.to_dict()["rights"],
              "breakpoints": data.breakpoints, "input_sources": data.sources,
              "status": "partial_output", "income": {},
              "lifecycle": {"status": "blocked", "irr": None, "hurdle_prices": None},
              "five_year": {"status": "blocked", "irr": None, "hurdle_prices": None},
              "residual": residual_policy(data), "assumptions": assumptions,
              "fee_basis": assumptions.get("fee_source") or "未核交易费用；缺省f=k=0仅作税前比较口径",
              "hurdles": settings.hurdles,
              "hurdle_note": "本次使用指定门槛" if any(k in assumptions for k in HURDLE_KEYS) else "默认对照，非个人要求",
              "comparison_hurdle": settings.buy_hurdle, "gaps": list(data.gaps),
              "data_errors": data.coverage.get("errors", [])}
    complete = [p for p in data.periods if p.complete_quarter and p.available is not None]
    if not complete:
        result.update(status="unavailable", refusal="无完整季度：拒绝估值，仅输出身份与合同资料")
        result.update(error_code="sample_insufficient", message=result["refusal"])
        result["lifecycle"]["reason"] = result["five_year"]["reason"] = result["refusal"]
        return result
    result["income"] = income_metrics(data, evidence, price, assumptions)
    reasons = []
    if quote_error:
        reasons.append(quote_error)
    if not data.fund.shares:
        reasons.append("当前精确份额未知")
    annual = result["income"]["recurring_annual_reference"]["per_unit"]
    if annual is None or annual <= 0:
        reasons.append("缺可重复/可解释的正年度可供分配基准")
    if not assumptions.get("cash_sustainability_source"):
        reasons.append("缺现金可持续性、维护/费用/偿债已含范围的校准依据")
    projects = assumptions.get("projects") or []
    if not projects:
        reasons.append("缺逐项目已核权利终点及现金分配权重；不按基金合同期限猜土地/机组期限")
    else:
        for project in projects:
            if not all(project.get(k) for k in ("name", "rights_end", "source")):
                raise ValueError("projects require name, rights_end and source")
            date.fromisoformat(project["rights_end"])
            if number(project["weight"]) <= 0 or project["rights_end"] <= data.as_of:
                raise ValueError("project weight/right horizon invalid")
        if abs(sum(number(p["weight"]) for p in projects) - 1) > 1e-9:
            raise ValueError("project cash weights must sum to one")
    liquidation = assumptions.get("liquidation")
    fields = ("asset_recovery_per_unit", "opening_distributable_cash_per_unit", "debt_and_cost_per_unit")
    if not liquidation or not liquidation.get("source") or any(liquidation.get(k) is None for k in fields):
        reasons.append("缺有依据的到期资产回收/期初可分配现金/剩余债务与清算成本桥")
    else:
        if any(number(liquidation[k]) < 0 for k in fields):
            raise ValueError("liquidation bridge components must be nonnegative")
        if number(liquidation["asset_recovery_per_unit"]) > 0:
            if not liquidation.get("legal_realization_source"):
                raise ValueError("positive residual requires lawful realization evidence")
    contract = re.fullmatch(r"(\d+)年", data.fund.contract_term or "")
    if not contract or not data.fund.founded:
        reasons.append("基金合同终止日未核实")
    if reasons:
        result["lifecycle"]["reason"] = "；".join(reasons)
        result["five_year"]["reason"] = result["lifecycle"]["reason"] + "；五年出售还需独立退出折现率和可转让依据"
        return result
    contract_end = plus_years(data.fund.founded, int(contract.group(1)))
    projects = [{**p, "weight": number(p["weight"]), "rights_end": min(p["rights_end"], contract_end)} for p in projects]
    horizon = max(p["rights_end"] for p in projects)
    if horizon <= data.as_of:
        result["lifecycle"]["reason"] = result["five_year"]["reason"] = "可证明存续期已结束"
        return result
    payout = number(assumptions.get("payout", 0.9))
    lag, record_lag = assumptions.get("payment_lag_days", 60), assumptions.get("record_lag_days", 7)
    flows = (quarterly_flows(data, annual, horizon, payout, number(assumptions.get("growth", 0)), projects, settle=True)
             if assumptions.get("payment_schedule") == "quarter_end" else
             forecast_flows(data, annual, horizon, payout, lag, record_lag, projects, settle_at_end=True))
    retained = sum(r.get("available", 0) - r["amount"] for r in flows if r["kind"] == "forecast_distribution")
    if assumptions.get("payment_schedule") != "quarter_end":
        flows = grow_flows(flows, data.as_of, number(assumptions.get("growth", 0)))
        retained = sum(r.get("available", 0) - r["amount"] for r in flows if r["kind"] == "forecast_distribution")
    net = number(liquidation["asset_recovery_per_unit"]) + number(liquidation["opening_distributable_cash_per_unit"]) + retained - number(liquidation["debt_and_cost_per_unit"])
    if net < 0:
        result["lifecycle"]["reason"] = result["five_year"]["reason"] = "到期现金不足以覆盖已知债务/处置义务；未假设原持有人追加出资"
        result["residual"]["unfunded_cost_per_unit"] = -net
        return result
    flows.append({"date": horizon, "amount": net, "kind": "net_liquidation"})
    fee, fixed = number(assumptions.get("buy_fee", 0)), number(assumptions.get("buy_fixed_fee", 0))
    result["lifecycle"] = evaluate_path(price, data.as_of, flows, fee, fixed, settings.hurdle_grid)
    result["lifecycle"].update(horizon=horizon, basis="finite_rights_cash_flows", estimated=True)
    result["residual"].update(costs_known=True, bridge=liquidation, retained_future_cash=retained,
                              net_liquidation_per_unit=net, horizon=horizon,
                              retained_policy="未来未分配余额不计利息，终点释放一次；已支付和退出不重复计",
                              terminal_calendar="终点所在季度按剩余权利天数计提；最后收益在终点清算，不延长权利")
    result["status"] = "conditional_simulation"
    exit_day = plus_years(data.as_of, 5)
    if horizon <= exit_day:
        result["five_year"].update(status="not_applicable", reason="可证明存续期不满五年")
    elif not all(assumptions.get(k) for k in ("exit_discount_source", "sale_allowed_source")) or assumptions.get("exit_discount_rate") is None:
        result["five_year"]["reason"] = "缺独立退出折现率或基金份额可转让依据；不从待求IRR或7%门槛反推"
    else:
        rate = number(assumptions["exit_discount_rate"])
        if rate <= -1:
            raise ValueError("exit discount rate must exceed -100%")
        remaining = [r for r in flows if r["date"] > exit_day]
        exit_value = npv(remaining, exit_day, rate)
        net_sale = exit_value * (1 - number(assumptions.get("sell_fee", 0))) - number(assumptions.get("sell_fixed_fee", 0))
        if net_sale < 0:
            result["five_year"]["reason"] = "卖出费用超过可实现退出价值"
        else:
            five_flows = [r for r in flows if r["date"] <= exit_day]
            five_flows.append({"date": exit_day, "amount": net_sale, "kind": "fund_units_sale"})
            result["five_year"] = evaluate_path(price, data.as_of, five_flows, fee, fixed, settings.hurdle_grid)
            result["five_year"].update(horizon=exit_day, gross_sale_value=exit_value,
                exit_discount_rate=rate, exit_source=assumptions["exit_discount_source"],
                basis="出售基金份额；剩余权利现金有限期现值，不是永续cap；未重复扣底层处置费用")
    for key in ("lifecycle", "five_year"):
        path = result[key]
        if path.get("cash_inflows"):
            exit_flows = [r for r in path["cash_inflows"] if r["kind"] in ("net_liquidation", "fund_units_sale")]
            total = npv(path["cash_inflows"], data.as_of, settings.buy_hurdle)
            exit_pv = npv(exit_flows, data.as_of, settings.buy_hurdle)
            path["pv_bridge_at_hurdle"] = {"hurdle": settings.buy_hurdle, "distributions": total - exit_pv, "exit": exit_pv,
                                         "exit_share": exit_pv / total if total > 0 else None}
            if settings.buy_hurdle == 0.07:
                path["pv_bridge_at_7pct"] = {k: v for k, v in path["pv_bridge_at_hurdle"].items() if k != "hurdle"}
    return result


def path_summary(path):
    rows = path.get("cash_inflows", [])
    return {"irr": path.get("irr"), "solver_status": path.get("status"),
            "hurdle_prices": path.get("hurdle_prices"), "horizon": path.get("horizon"),
            "cash_summary": {"payments": len(rows),
                "first_date": rows[0]["date"] if rows else None,
                "last_date": rows[-1]["date"] if rows else None,
                "distributions_per_unit": sum(r["amount"] for r in rows if r["kind"] not in ("net_liquidation", "fund_units_sale")),
                "exit_per_unit": sum(r["amount"] for r in rows if r["kind"] in ("net_liquidation", "fund_units_sale"))}}


def compute_reit(data, evidence=None, assumptions=None):
    """Public conditional path: research assumptions supplement facts, never replace them."""
    from .reit_assumptions import research_defaults

    from .reit_growth import estimate_growth
    evidence, overrides = evidence or {"periods": []}, dict(assumptions or {})
    use_trend = overrides.pop("growth_from_quarters", False)
    if not isinstance(use_trend, bool):
        raise ValueError("growth_from_quarters must be boolean")
    if use_trend and "growth" in overrides:
        raise ValueError("growth_from_quarters conflicts with explicit growth")
    trend = estimate_growth(data, evidence)
    if use_trend and trend["usable_for_baseline"]:
        overrides["growth"] = trend["growth_value"]
    if overrides.get("term_basis") == "contract" and "projects" in overrides:
        raise ValueError("explicit projects conflict with term_basis=contract")
    validate(overrides)
    effective, disclosure, comparison, gaps = research_defaults(data, evidence, overrides)
    if use_trend and trend["usable_for_baseline"]:
        disclosure["growth"]["origin"] = "quarterly_trend"
        disclosure["growth"]["evidence"] = {k: trend[k] for k in ("method", "sample_size", "period_start", "period_end")}
    result = _compute_reit(data, evidence, effective)
    from .caveats import cache_caveats
    result["caveats"] = cache_caveats(data.sources)
    result["schema_version"] = "reit-valuation-3"
    result["assumptions"] = {**effective, "_disclosure": disclosure}
    result["gaps"] = list(dict.fromkeys([*result["gaps"], *gaps]))
    result["cash_basis"] = comparison
    if result["income"]:
        reference = result["income"]["recurring_annual_reference"]
        comparison["effective_annual_per_unit"] = reference["per_unit"]
        for key in ("unadjusted_annual_per_unit", "adjusted_annual_per_unit", "difference_per_unit"):
            comparison[key.replace("per_unit", "rate")] = comparison.get(key, 0) / result["price"] if result["price"] else None
        future = result["income"]["forward_12m"]
        future["basis"] = "研究假设：季度均匀支付，首笔下一季末，已公告有权领取现金另列" if effective["payment_schedule"] == "quarter_end" else future.get("basis")
        future["payment_schedule"] = effective["payment_schedule"]
        if effective["payment_schedule"] == "quarter_end":
            future["horizon_cap"] = [p["rights_end"] for p in effective.get("projects", [])]
    result["residual"]["costs_known"] = "debt_and_cost_per_unit" in overrides.get("liquidation", {})
    result["residual"]["warning"] = "未计清算成本，可能高估" if not result["residual"]["costs_known"] else "用户提供的成本假设；仍为条件估算"
    result["sensitivity"] = {"growth": {}, "exit_discount_rate": {}, "payout": {}}
    if result["lifecycle"].get("cash_inflows"):
        result["status"] = "conditional"
        for name in ("lifecycle", "five_year"):
            path = result[name]
            path["cash_summary"] = path_summary(path)["cash_summary"]
            if path.get("cash_inflows"):
                path["solver_status"], path["status"] = path["status"], "conditional"
                path["estimated"] = True
        for key, values in (("growth", (-0.02, 0.02)), ("exit_discount_rate", (0.05, 0.07, 0.08)), ("payout", (1.0,))):
            for value in values:
                scenario = _compute_reit(data, evidence, {**effective, key: value})
                result["sensitivity"][key][str(value)] = {
                    "status": "conditional", "changed_assumption": {key: value},
                    "lifecycle": path_summary(scenario["lifecycle"]), "five_year": path_summary(scenario["five_year"]),
                    "forward_12m": scenario["income"].get("forward_12m")}
    result["term_scenarios"] = term_scenarios(data, evidence, effective, disclosure["term_rule"], result)
    from .reit_residual import residual_sensitivity
    result["instrument_type"] = "reit"
    result["residual_sensitivity"] = residual_sensitivity(data, result, evidence, overrides)
    trend["baseline_selection"] = {"requested": use_trend, "applied": use_trend and trend["usable_for_baseline"],
                                   "effective_growth": effective["growth"], "reason": trend["baseline_block_reason"] if use_trend else None}
    trend["scenarios"] = {}
    for key, growth in (("zero_growth", 0.0), ("quarterly_trend", trend["growth_value"])):
        if growth is None:
            trend["scenarios"][key] = {"status": "insufficient", "reason": trend["reason"], "lifecycle": None}
            continue
        scenario = _compute_reit(data, evidence, {**effective, "growth": growth})
        trend["scenarios"][key] = {"status": "conditional" if scenario["lifecycle"].get("cash_inflows") else scenario["status"],
            "growth_value": growth, "lifecycle": path_summary(scenario["lifecycle"]),
            "five_year": path_summary(scenario["five_year"]), "reason": scenario["lifecycle"].get("reason")}
    result["growth_estimate"] = trend
    return result


def term_scenarios(data, evidence, effective, rule, baseline):
    result = {}
    for name, end in (("contract_reference", rule["contract_end"]), ("asset_expiry_stress", rule["stress_horizon"])):
        if not end:
            result[name] = {"status": "unavailable", "reason": "缺期限，未捏造"}
            continue
        terms = {**effective, "term_basis": "auto", "projects": [
            {"name": "基金整体现金流", "rights_end": end, "weight": 1, "source": rule}]}
        if name == "asset_expiry_stress":
            terms["liquidation"] = {**effective["liquidation"], "asset_recovery_per_unit": 0}
        scenario = _compute_reit(data, evidence, terms)
        reason = ("最早已知资产期限截断整个基金；资产回收为0，留存现金仍单独结清"
                  if rule["stress_has_asset_evidence"] else "缺资产到期日期，沿用合同期；不是独立资产压力估计")
        if name == "contract_reference":
            reason = "合同期整体现金参照；不证明底层权利可免费续期"
        item = {"status": "conditional" if scenario["lifecycle"].get("cash_inflows") else scenario["status"],
                "horizon": end, "reason": reason, "assumptions": terms,
                "lifecycle": scenario["lifecycle"], "five_year": scenario["five_year"], "delta_from_base": {}}
        for key in ("lifecycle", "five_year"):
            path = item[key]
            path["cash_summary"] = path_summary(path)["cash_summary"]
            if path.get("cash_inflows"):
                path["solver_status"], path["status"] = path["status"], "conditional"
            base = baseline[key]
            item["delta_from_base"][key] = {
                "irr": path["irr"] - base["irr"] if path["irr"] is not None and base["irr"] is not None else None,
                "hurdle_prices": {h: (path["hurdle_prices"][h]["price"] - base["hurdle_prices"][h]["price"]
                    if path["hurdle_prices"][h]["price"] is not None and base["hurdle_prices"][h]["price"] is not None else None)
                    for h in base["hurdle_prices"]} if path.get("hurdle_prices") and base.get("hurdle_prices") else None}
        result[name] = item
    return result
