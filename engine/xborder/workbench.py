"""Offline experiments over a fixed, portable research snapshot.

No repository/provider is constructed here. Models, plots and reports all use
build_driver_model -> evaluate and the same ProjectionChain for perturbations.
"""
import json
import re
from copy import deepcopy
from dataclasses import fields, is_dataclass
from datetime import date
from hashlib import sha256
from math import isfinite

from . import models
from .business import overview
from .cashflow import (
    cash_flow_value,
    cash_period,
    discount_year,
    terminal_value_at_horizon,
    valuation_years,
)
from .config import Settings
from .drivers import build_driver_model, dcf_path, nuclear_timing_conflict
from .fx import in_cny
from .investor_tax import dividend_tax_quote, investor_dividend_valuation
from .model_specs import SCENARIOS, SPECS, catalog, version
from .roic import enterprise_dcf, historical_roic
from .valuation import evaluate, sensitivity


def encode(value):
    if is_dataclass(value):
        return {"type": type(value).__name__, "fields": {
            field.name: encode(getattr(value, field.name)) for field in fields(value)}}
    if isinstance(value, date):
        return {"type": "date", "value": value.isoformat()}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    return value


def decode(value):
    if isinstance(value, list):
        return [decode(v) for v in value]
    if not isinstance(value, dict):
        return value
    if value.get("type") == "date":
        return date.fromisoformat(value["value"])
    allowed = {c.__name__: c for c in (models.Company, models.FiscalYear,
        models.MarketYear, models.CompanyHistory, models.Assumptions, models.ReportBundle)}
    if "type" in value and "fields" in value:
        cls = allowed.get(value["type"])
        if cls is None:
            raise ValueError("不支持的快照类型")
        data = {k: decode(v) for k, v in value["fields"].items()}
        if cls is models.CompanyHistory:
            data["market"] = {int(k): v for k, v in data["market"].items()}
            data["adjusted_close"] = {date.fromisoformat(k): v for k, v in data["adjusted_close"].items()}
        return cls(**data)
    return {k: decode(v) for k, v in value.items()}


def digest(value):
    # JSON numbers have one type in browsers: 1.0 is re-emitted as 1.
    # Normalize numeric representation, never round the financial value.
    def canonical(item):
        if isinstance(item, float) and isfinite(item) and item.is_integer():
            return int(item)
        if isinstance(item, dict):
            return {k: canonical(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [canonical(v) for v in item]
        return item
    return sha256(json.dumps(canonical(value), ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def make_snapshot(bundle):
    base = deepcopy(bundle)
    count = len(next(iter(bundle.valuations.values())).projection.years) if bundle.valuations else 0
    for key in ("valuations", "driver_model", "workbench", "cross_check", "heatmap"):
        setattr(base, key, {})
    base.sensitivity = []
    data = dict(bundle=encode(base), forecast_years=count or bundle.forecast_years)
    return dict(id=digest(data), data=data)


def restore(snapshot):
    if snapshot["id"] != digest(snapshot["data"]):
        raise ValueError("资料快照校验失败，请重新导入完整文件")
    bundle = decode(snapshot["data"]["bundle"])
    if not isinstance(bundle, models.ReportBundle):
        raise ValueError("缺少研究快照")
    bundle.forecast_years = snapshot["data"]["forecast_years"]
    if bundle.diagnostics and any(bundle.target.split_basis(y) for y in bundle.target.years):
        from .diagnostics import _growth_series, eps_bridge
        bundle.diagnostics.update(eps_cagr=bundle.target.cagr("eps"), annual_eps_growth=_growth_series(bundle.target, "eps"),
                                  eps_bridge=eps_bridge(bundle.target))
    if "hurdles" not in snapshot["data"]["bundle"]["fields"]:
        buy = bundle.assumptions.fixed.get("buy_hurdle", Settings.buy_hurdle)
        bundle.hurdles = Settings(buy_hurdle=buy).hurdles
    return bundle


def selected_panel(bundle, model):
    if bundle.industry.get("profile") == "holding" and model != "holding":
        raise ValueError("权益法持股不能套用其他行业的营收或盈利模型")
    panel = deepcopy(bundle.industry)
    panel["research_profile"] = panel.get("profile")
    panel["profile"] = model
    return panel


def default_model(bundle, model, years, projects=None):
    if model not in SPECS:
        raise ValueError("未知模型：" + str(model))
    if bundle.availability_policy and bundle.quality.get('selected_route') in ('statement_proxy','core_estimate') and model == 'statement':
        from .usability import build_fallback, settings_for
        return build_fallback(bundle, settings_for(bundle), route=bundle.quality['selected_route'])[0]
    result = build_driver_model(bundle.target, selected_panel(bundle, model), bundle.assumptions, years,
                                project_overrides=projects)
    if not result or result.get("status") != "ok":
        raise ValueError((result or {}).get("reason") or ("模型缺少输入：" + SPECS[model]["required"]))
    return result


def validated_parameters(model, supplied, defaults, years):
    if set(supplied) != set(SCENARIOS):
        raise ValueError("必须提供low/base/high三组假设")
    result = {}
    for scenario in SCENARIOS:
        expected = defaults["scenarios"][scenario]["drivers"]
        values = supplied[scenario]
        if set(values) != set(expected):
            raise ValueError(f"{scenario} 参数与模型不一致；需要 {list(expected)}")
        for key, raw in values.items():
            seq = raw if isinstance(raw, list) else [raw]
            if isinstance(raw, list) and (key not in SPECS[model]["paths"] or len(raw) != years):
                raise ValueError(f"{key} 不支持逐年路径或路径长度不是{years}")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) for v in seq):
                raise ValueError(f"{key} 必须填写有限数值，缺失不能补零")
            if key in ("price_factor", "gas_price_factor", "cost_factor", "tariff_factor",
                       "utilization_factor", "available_cash_fin", "payout", "loan_rate") and min(seq) < 0:
                raise ValueError(f"{key} 不得为负")
            if key in ("issue_price_fin", "reinvestment_roe") and min(seq) <= 0:
                raise ValueError(f"{key} 须为正")
            if key in ("debt_fraction", "incremental_tax_rate") and not all(0 <= x <= 1 for x in seq):
                raise ValueError(f"{key} 必须在0..1")
            if key in ("revenue_growth", "volume_growth", "asset_growth") and min(seq) < -1:
                raise ValueError(f"{key} 不得低于-100%")
            result[f"{scenario}.{key}"] = raw
    return result


def trace(projection, hurdles, fx):
    rows = valuation_years(projection)
    shares = rows[-1].shares
    scale = shares if projection.cash_flow_basis == "fcff" else 1
    schedule = projection.bridge.get("annual_path") or projection.bridge.get("cash_flow_schedule") or projection.bridge.get("operating_path") or []
    reserve_bridge = projection.bridge.get("coal_reserves") or projection.bridge.get("oil_reserves") or {}
    details = {r["year"]: dict(r) for r in schedule}
    for balance in reserve_bridge.get("rows", []):
        details.setdefault(balance["year"], {}).update(balance)
    for deposit in reserve_bridge.get("deposits", []):
        for row in deposit["rows"]:
            details.setdefault(row["year"], {}).setdefault("deposits", []).append(
                {"id": deposit["id"], "unit_label": deposit["unit_label"], **row})
    inputs = {r["year"]: r for r in projection.bridge.get("parameter_path", [])}
    solid_inputs = projection.bridge.get("mineral_reserve_inputs") or projection.bridge.get("coal_reserve_inputs") or {}
    for row in solid_inputs.get("annual_plan", []):
        inputs[row["year"]] = dict(row)
    for deposit in solid_inputs.get("deposits", []):
        for row in deposit["annual_plan"]:
            inputs.setdefault(row["year"], {}).setdefault("deposits", []).append(
                {"id": deposit["id"], "unit_label": deposit["unit_label"], **row})
    result = []
    for i, row in enumerate(rows, 1):
        period = cash_period(projection, i)
        cash = cash_flow_value(projection, row)
        cash = cash / scale if cash is not None and scale else None
        result.append(dict(year=row.year, inputs=inputs.get(row.year, {}), calculation=details.get(row.year, {}),
            revenue=row.revenue, net_income=row.net_income, shares=row.shares,
            cash_per_share=cash, equity=row.equity, period_start=period.get("period_start"), period_end=period.get("period_end"),
            discount_years=discount_year(projection,i),
            pv={str(r): cash/(1+r)**discount_year(projection,i) if cash is not None else None for r in hurdles}))
    terminals = {}
    for rate in hurdles:
        terminal = terminal_value_at_horizon(projection, rate)
        # Lifecycle has no terminal; reserve tail is valued at explicit horizon.
        horizon = len(projection.years)
        terminals[str(rate)] = terminal / scale / (1+rate)**discount_year(projection,horizon) if terminal is not None and scale else None
    return dict(years=result, terminal_pv=terminals, valuation_gap=projection.bridge.get("valuation_gap"),
        net_cash_per_share=-projection.net_debt/shares if projection.cash_flow_basis == "fcff" else projection.bridge.get("opening_cash_per_share", 0),
        fx=fx, basis=projection.cash_flow_basis, terminal_mode=projection.terminal_mode,
        equation="今日财报币价值=逐年每股现金现值之和+期后价值现值+净现金调整；报价币价值=财报币价值/汇率")


def investor_tax_summary(bundle, request, rates):
    """Keep investor tax separate from company valuation and the gross charts."""
    context = (request or {}).get("investor_tax")
    if context is None:
        return {"available": False, "reason": "未选择投资者及持股渠道；当前结果为税前。"}
    if not isinstance(context, dict):
        raise ValueError("投资者税务假设必须是对象")
    if bundle.target.company.market != "HK":
        raise ValueError("港股通税务情景仅适用于香港上市证券")
    required = {"channel", "security_type", "as_of", "assume_forecast_dividends"}
    if not required <= set(context) or set(context) - (required | {"allow_unverified_policy"}):
        raise ValueError("请完整选择港股通渠道、证券类型、政策日期及预测股息假设")
    assumed = context["assume_forecast_dividends"]
    continuation = context.get("allow_unverified_policy", False)
    if not isinstance(assumed, bool) or not isinstance(continuation, bool):
        raise ValueError("预测股息和政策延续假设必须为布尔值")
    policy = dict(channel=context["channel"], investor="mainland_individual",
                  security_type=context["security_type"], as_of=context["as_of"],
                  allow_unverified_policy=continuation)
    latest = bundle.target.latest
    manual = (request or {}).get("dividend_input")
    if manual is not None:
        fields = {"gross_dividend", "currency", "period", "source", "dividend_basis"}
        if not isinstance(manual, dict) or set(manual) != fields:
            raise ValueError("公告股息输入必须包含数值、币种、期间、来源及派息状态")
        if manual["currency"] != bundle.target.company.financial_currency:
            raise ValueError("公告股息必须先换算为财报币，不能使用不明汇率")
        if any(not isinstance(manual[k], str) or not manual[k].strip() for k in ("period", "source")):
            raise ValueError("公告股息必须填写期间和来源")
        if manual["dividend_basis"] not in ("paid_dividend", "declared_dividend"):
            raise ValueError("公告股息须明确为已派发或已宣派")
        source, amount, period, basis = manual["source"], manual["gross_dividend"], manual["period"], manual["dividend_basis"]
    else:
        source, amount, period, basis = (latest.sources or {}).get("dps"), latest.dps, latest.year, "historical_dividend_proxy"
    historical = {"available": False, "reason": "缺少有来源的公告股息或历史每股股息代理"}
    if amount is not None and isinstance(source, str) and source.strip():
        try:
            quote = dividend_tax_quote(amount, dividend_basis=basis, **policy)
            historical = {"available": True, "year": period, "source": source, **quote}
            fx = bundle.target.fx_current
            if fx is not None and fx > 0:
                historical["gross_dividend_quote"] = quote["gross_dividend"] / fx
                historical["after_domestic_withholding_quote"] = quote["after_domestic_withholding"] / fx
        except ValueError as error:
            historical = {"available": False, "reason": str(error)}
    results = {}
    for name, valuation in bundle.valuations.items():
        try:
            result = investor_dividend_valuation(
                valuation.projection, hurdles=rates,
                current_price_fin=bundle.target.current_price_fin,
                tax_context=policy, assume_forecast_dividends=assumed)
        except ValueError as error:
            result = {"available": False, "reason": str(error)}
        if result.get("available"):
            fx = bundle.target.fx_current
            if fx is None or fx <= 0:
                raise ValueError("缺少有效汇率，无法计算报价币税后结果")
            for key in ("gross_prices", "after_domestic_prices", "net_prices"):
                result[key + "_quote"] = {rate: value / fx if value is not None else None
                                          for rate, value in result[key].items()}
        results[name] = result
    reason = next((r.get("reason") for r in results.values() if r.get("reason")),
                  "仅对明确采用预测派息的 DPS 模型计算；FCFF/FCFE 不是派息。")
    if "after last verification" in reason:
        reason = "税收政策已超过核验日期；请重新核验，或明确选择假设旧规则延续。"
    return {"available": any(r.get("available") for r in results.values()),
            "historical": historical, "scenarios": results, "reason": reason}


def roic_comparison(bundle, request, rates):
    """Sourced operating-capital comparison; it never replaces the FCFE headline."""
    inputs = (request or {}).get("roic_inputs")
    if inputs is None:
        return {"available": False, "reason": "尚未提供同币种同期间的经营资本与税后经营利润。"}
    if not isinstance(inputs, dict) or set(inputs) - {"currency", "historical", "historical_sources", "valuation"}:
        raise ValueError("ROIC 输入格式不正确")
    if inputs.get("currency") != bundle.target.company.financial_currency:
        raise ValueError("ROIC 输入币种必须与财报币一致")
    if (request or {}).get("model_id") != "statement":
        raise ValueError("ROIC 对照仅适用于财务代理模型，不用于金融或资源专用模型")
    historical = inputs.get("historical")
    comparison = {"available": False, "basis": "独立 ROIC/FCFF 对照，不替换原股东现金估值"}
    if historical is not None:
        keys = {"revenue", "operating_profit", "operating_tax", "opening_invested_capital", "closing_invested_capital"}
        sources = inputs.get("historical_sources")
        if not isinstance(historical, dict) or set(historical) != keys:
            raise ValueError("历史 ROIC 必须提供收入、经营利润、经营税及期初期末经营投入资本")
        if not isinstance(sources, dict) or any(not isinstance(sources.get(k), str) or not sources[k].strip() for k in keys):
            raise ValueError("历史 ROIC 每项数据均须提供来源或明确研究假设")
        comparison["historical"] = historical_roic(**historical)
        comparison["historical_sources"] = sources
        comparison["available"] = comparison["historical"]["status"] == "ok"
    valuation = inputs.get("valuation")
    if valuation is not None:
        keys = {"revenue", "nopat", "invested_capital", "revenue_growth", "nopat_growth",
                "incremental_roic", "terminal_growth", "terminal_roic", "net_debt", "shares", "input_sources", "working_capital_change", "scenario_source"}
        if not isinstance(valuation, dict) or set(valuation) - keys:
            raise ValueError("ROIC 估值输入格式不正确")
        if not isinstance(valuation.get("scenario_source"), str) or not valuation["scenario_source"].strip():
            raise ValueError("ROIC 增长、回报与终值路径须注明选择者及依据")
        assumptions = {k: v for k, v in valuation.items() if k != "scenario_source"}
        comparison["scenario_source"] = valuation["scenario_source"]
        if bundle.target.fx_current is None or bundle.target.fx_current <= 0:
            raise ValueError("ROIC 报价币估值缺少有效汇率")
        results = {}
        for rate in rates:
            result = enterprise_dcf(**assumptions, discount_rate=rate)
            if result.get("status") == "ok":
                result["equity_value_per_share_quote"] = result["equity_value_per_share"] / bundle.target.fx_current
                comparison["available"] = True
            results[str(rate)] = result
        comparison["valuation"] = results
    return comparison


SOLID_INPUT = {"coal": "coal_reserve_inputs", "mineral_mining": "mineral_reserve_inputs"}


def coal_input_template(bundle, years, model="coal"):
    """Skeleton contains dates and labels, never fabricated production or cash."""
    anchor = bundle.target.current_price_date or bundle.target.latest.period_end
    start = anchor.year + 1
    template = {
        "reserves_as_of": anchor.isoformat(),
        "reserves_tonnes": None, "base_production_tonnes": None,
        "annual_plan": [{"year": start + i, "production_tonnes": None,
                         "coal_cash_per_tonne": None, "noncoal_cash": None} for i in range(years)],
        "coal_tail": {"annual_production_tonnes": None, "coal_cash_per_tonne": None},
        "noncoal_tail_value": None, "basis": "", "currency": bundle.target.company.financial_currency,
        "sources": {key: "" for key in ("reserves", "base_production", "coal_cash", "noncoal_cash", "coal_tail", "noncoal_tail")},
    }
    if model == "mineral_mining":
        deposit = {k: template[k] for k in ("reserves_tonnes", "base_production_tonnes", "coal_tail")}
        deposit.update(id="", unit_label="", sources={k: "" for k in ("reserves", "base_production", "coal_cash", "coal_tail")},
                       annual_plan=[{k: v for k, v in row.items() if k != "noncoal_cash"} for row in template["annual_plan"]])
        template = {k: template[k] for k in ("reserves_as_of", "basis", "currency", "noncoal_tail_value")}
        template.update(deposits=[deposit], annual_plan=[{"year": start + i, "noncoal_cash": None} for i in range(years)],
                        sources={"noncoal_cash": "", "noncoal_tail": ""})
    return {s: {SOLID_INPUT[model]: deepcopy(template)} for s in SCENARIOS}


def prepare(bundle, snapshot=None, request=None):
    base = (bundle.valuations or {}).get("base")
    if base and base.projection.terminal_mode == "finite_explicit_zero":
        bundle.forecast_years = len(base.projection.years)
    snapshot = snapshot or make_snapshot(bundle)
    original = restore(snapshot)
    model = (request or {}).get("model_id") or bundle.driver_model.get("profile")
    if model not in SPECS:
        return {}
    years = snapshot["data"]["forecast_years"]
    requested_projects = (request or {}).get("project_inputs") or {}
    missing = None
    try:
        defaults = default_model(original, model, years, requested_projects)
    except ValueError as error:
        missing = str(error)
        defaults = {"scenarios": {s: {"drivers": {}, "calibration": {"missing": missing}} for s in SCENARIOS}}
    spec = catalog()[model]
    # Debt-unavailable commodity models explicitly use dividends, not FCFF.
    active = defaults["scenarios"]["base"]["drivers"]
    spec["parameters"] = [p for p in spec["parameters"] if p["key"] in active]
    base_projection = defaults.get("projections", {}).get("base")
    if model == "oil_gas" and base_projection:
        oil = base_projection.bridge.get("oil_reserves", {})
        capacity = oil.get("annual_capacity_reference_mmboe")
        if capacity is not None:
            for parameter in spec["parameters"]:
                if parameter["key"] == "volume_growth":
                    parameter["display"] = dict(label="年化开采能力", unit="百万桶油当量/年",
                                                scale=capacity, offset=1,
                                                reference=oil.get("operations_date"))
        row = base_projection.bridge.get("operating_path", [{}])[0]
        baseline = base_projection.bridge.get("parameter_path", [{}])[0]
        for p in spec["parameters"]:
            for key, field, label, unit in (("price_factor", "price", "原油实现价", "美元/桶"),
                                            ("gas_price_factor", "gas_price", "天然气实现价", "美元/千立方英尺"),
                                            ("cost_factor", "cost", "桶油当量成本", "美元/桶油当量")):
                if p["key"] == key and row.get(field) is not None and baseline.get(key):
                    p["display"] = dict(label=label, unit=unit, scale=row[field]/baseline[key], offset=0)
    if model in ("nuclear", "nuclear_platform") and base_projection:
        from .nuclear_business import nuclear_displays
        mappings = nuclear_displays(original.industry)
        for p in spec["parameters"]:
            if p["key"] in mappings:
                p["display"] = mappings[p["key"]]
    if "payout" in active and not any(p["key"] == "payout" for p in spec["parameters"]):
        spec["parameters"].append(dict(key="payout", label="派息率", unit="%", path=False))
        spec["formulas"] = spec["formulas"][:2] + ["本快照缺少债务：每股分红=max(利润,0)×派息率÷股本；只折现分红，不作净现金调整", "油气沿剩余储量有限期延续，不按煤炭永续处理"]
    parameters = {s: deepcopy((bundle.driver_model.get("scenarios", {}).get(s) or {}).get("drivers", {})) for s in SCENARIOS}
    rates = bundle.hurdles["grid"]
    display_rates = (request or {}).get("hurdles") or rates
    project_inputs = {}
    if model in ("nuclear", "nuclear_platform"):
        tier = original.industry.get("tier2", {})
        project_inputs = {s: dict(units=deepcopy(tier.get("units") or tier.get("projects") or []),
                                 transaction=deepcopy(tier.get("transaction") or {})) for s in SCENARIOS}
        project_inputs.update(requested_projects)
    elif model in SOLID_INPUT:
        key = SOLID_INPUT[model]
        existing = original.industry.get("tier2", {}).get(key)
        for scenario in SCENARIOS:
            projection = defaults.get("projections", {}).get(scenario)
            plan = projection.bridge.get(key, existing) if projection else existing
            if plan:
                project_inputs[scenario] = {key: deepcopy(plan)}
        project_inputs.update(requested_projects)
    tax_context = deepcopy((request or {}).get("investor_tax"))
    roic_inputs = deepcopy((request or {}).get("roic_inputs"))
    recipe = dict(snapshot=snapshot, model_id=model, model_version=version(), parameters=parameters, hurdles=display_rates, project_inputs=project_inputs, investor_tax=tax_context, roic_inputs=roic_inputs)
    return dict(recipe=recipe, result_id=digest(recipe), catalog=({"holding": spec} if model == "holding" else catalog()), model=spec, missing=missing,
        business=overview(bundle, model) if not (request or {}).get("action") else None,
        investor_tax=investor_tax_summary(bundle, request, rates),
        roic_comparison=roic_comparison(bundle, request, rates),
        coal_template=coal_input_template(original, years, model) if model in SOLID_INPUT else None,
        defaults={s: defaults["scenarios"][s]["drivers"] for s in SCENARIOS},
        origins={s: defaults["scenarios"][s]["calibration"] for s in SCENARIOS},
        history=defaults.get("history", {}),
        traces={s: trace(v.projection, rates, bundle.target.fx_current) for s, v in bundle.valuations.items()},
        prices={s: {str(r): p for r, p in v.hurdle_prices_quote.items()} for s,v in bundle.valuations.items()},
        prices_cny={s: {str(r): in_cny(p, v.price_currency) for r, p in v.hurdle_prices_quote.items()}
                    for s, v in bundle.valuations.items()},
        chart_notes=["历史实际值保持原样；所有预测使用当前已计算假设。",
            "显式期 30 年、终值 0、期后账面不计；DCF 图末点为最后一次派息后剩余现金流现值0。" if base_projection and base_projection.terminal_mode == "finite_explicit_zero" else
            "DCF图仅展示预测窗口，末点包含后续现金价值，不是寿命末终值。"])


def independent_project_returns(bundle, request):
    """Replay sourced project IRRs without using or modifying company valuation."""
    from .nuclear import project_return

    profiles = {"nuclear", "nuclear_platform"}
    if request.get("model_id") not in profiles and bundle.industry.get("profile") not in profiles:
        raise ValueError("项目收益率仅适用于明确选择核电模型或核电行业的快照")
    tier = bundle.industry.get("tier2") or {}
    if not isinstance(tier, dict):
        raise ValueError("核电行业项目资料必须是对象")
    original = tier.get("units") or tier.get("projects") or []
    if not isinstance(original, list):
        raise ValueError("核电项目清单必须是数组")

    def unique_ids(units, allowed=None):
        ids = set()
        for unit in units:
            if not isinstance(unit, dict):
                raise ValueError("项目条目必须是对象")
            key = unit.get("id")
            if not isinstance(key, str) or not key.strip() or key != key.strip():
                raise ValueError("项目 id 必须是非空字符串")
            if key in ids:
                raise ValueError("项目 id 不得重复")
            if allowed is not None and key not in allowed:
                raise ValueError("项目 id 不在原始研究快照中：" + key)
            ids.add(key)
        return ids

    known_ids = unique_ids(original)
    supplied = request.get("project_inputs")
    if supplied is None:
        supplied = {}
    if not isinstance(supplied, dict) or set(supplied) - set(SCENARIOS):
        raise ValueError("项目现金流需要有效的场景对象")
    result = {}
    for scenario in SCENARIOS:
        item = supplied.get(scenario)
        if item is None:
            units = original
        else:
            if not isinstance(item, dict) or not isinstance(item.get("units"), list):
                raise ValueError(f"{scenario} 场景项目须包含机组数组")
            units = item["units"]
        unique_ids(units, known_ids)
        result[scenario] = [{"id": unit["id"], **project_return(unit)} for unit in units]
    return {"project_returns": result,
            "note": "项目收益率仅由输入的完整项目现金流估算，不代表实际收益或公司股价隐含回报。"}


def calculate(request):
    if str(request.get("model_id")).startswith("index_"):
        from .index_workbench import calculate as calculate_index
        return calculate_index(request)
    if request.get("model_id") == "reit":
        from .reit_workbench import calculate as calculate_reit
        return calculate_reit(request)
    original, current = request.get("model_version"), version()
    if not isinstance(original, str) or not re.fullmatch(r"[0-9a-f]{16}", original):
        raise ValueError("不支持的模型版本")
    try:
        result = _calculate_stock(request)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"不支持的快照结构：{exc}") from exc
    if original != current:
        disclosure = {"status": "legacy_recomputed", "original_version": original,
                      "current_version": current,
                      "note": "旧快照资料经校验，使用当前公式重新计算；非旧公式结果复现"}
        if isinstance(result, models.ReportBundle):
            result.workbench["version_compatibility"] = disclosure
            result.data_notes.append(disclosure["note"] + f"（{original} → {current}）")
        else:
            result["version_compatibility"] = disclosure
    return result


def _calculate_stock(request):
    bundle = restore(request["snapshot"])
    target = bundle.target
    from .holding import holding_evidence
    if request["model_id"] == "statement" and holding_evidence(target):
        raise ValueError("权益法持股不能按营业收入估值，缺少应占利润和处置资料的旧快照请重新研究")
    if bundle.target.company.key == "BRK-B":
        if request["model_version"] != version():
            raise ValueError("BRK.B 快照模型版本不匹配，请重新取证")
        if bundle.target.valuation_shares is None:
            raise ValueError("BRK.B 快照缺少有效的 Class B 等价股本，请重新取证")
    from .caveats import input_caveats
    from .providers.debt import debt_used_by_model
    selected_debt_used = debt_used_by_model(panel=selected_panel(bundle, request["model_id"]),
                                           project_overrides=request.get("project_inputs"))
    from .usability import hard_reasons
    if (hard_reasons(bundle.target) if bundle.availability_policy else
            any(c["action"] == "pause_valuation" for c in input_caveats(bundle.target, selected_debt_used))):
        bundle.driver_model = {"profile": request["model_id"], "debt_used_by_model": selected_debt_used}
        bundle.__post_init__()
        bundle.workbench = prepare(bundle, request["snapshot"], request)
        return bundle
    if request.get("dividend_input") is not None and request.get("action") != "tax_reference":
        raise ValueError("公告股息只用于独立扣税参考，不能替换预测现金流")
    if request.get("action") == "tax_reference":
        if request.get("investor_tax") is None:
            raise ValueError("请先选择港股通渠道和证券类型")
        return {"tax_reference": investor_tax_summary(bundle, request, [])}
    if request.get("action") == "project_returns":
        return independent_project_returns(bundle, request)
    model = request["model_id"]
    years = request["snapshot"]["data"]["forecast_years"]
    projects = request.get("project_inputs") or {}
    if not isinstance(projects, dict):
        raise ValueError("项目或分部输入必须是对象")
    if request.get("action") == "defaults":
        if model in SOLID_INPUT:
            projects = {s: item for s, item in projects.items() if s in SCENARIOS and isinstance(item, dict) and set(item) == {SOLID_INPUT[model]}}
        elif model in ("nuclear", "nuclear_platform"):
            projects = {s: item for s, item in projects.items() if s in SCENARIOS and isinstance(item, dict) and set(item) == {"units", "transaction"}}
        else:
            projects = {}
        request = {**request, "project_inputs": projects,
                   "roic_inputs": request.get("roic_inputs") if model == "statement" else None}
        try:
            bundle.driver_model = default_model(bundle, model, years, projects)
        except ValueError as error:
            bundle.driver_model = {"profile": model, "status": "unavailable",
                                   "reason": str(error), "scenarios": {}}
        return prepare(bundle, request["snapshot"], request)
    rates = request["hurdles"]
    if not isinstance(rates, list) or not rates or any(
        isinstance(r, bool) or not isinstance(r, (int, float)) or not isfinite(r) or r <= -1 for r in rates
    ) or len(set(rates)) != len(rates):
        raise ValueError("hurdle须为不重复、有限且大于-100%的折现率")
    roles = bundle.hurdles
    settings = Settings(offline=True, forecast_years=years, hurdle_grid=tuple(rates),
                        buy_hurdle=roles["buy"], sell_hurdle=roles["sell"],
                        sensitivity_hurdle=roles["sensitivity"])
    bundle.hurdles = settings.hurdles
    timing_conflict = nuclear_timing_conflict(bundle.target, selected_panel(bundle, model), projects)
    if timing_conflict:
        note = f"行业模型不可用：{timing_conflict}；已停止估值，未用通用模型替代"
        bundle.driver_model = {"profile": model, "status": "unavailable", "reason": timing_conflict, "scenarios": {}}
        bundle.valuations = {}
        bundle.valuation_basis = "unavailable"
        bundle.data_notes = [n for n in bundle.data_notes if not n.startswith("行业模型不可用：")] + [note]
        bundle.model_failure = [n for n in bundle.model_failure if not n.startswith("行业模型不可用：")] + [note]
        bundle.sensitivity, bundle.heatmap, bundle.cross_check = [], {}, {}
        bundle.workbench = prepare(bundle, request["snapshot"], request)
        return bundle
    defaults = default_model(bundle, model, years, projects)
    overrides = validated_parameters(model, request["parameters"], defaults, years)
    panel = selected_panel(bundle, model)
    if projects and model not in SOLID_INPUT and model not in ("nuclear", "nuclear_platform"):
        raise ValueError("当前模型不接受项目或煤炭分部输入")
    for name, item in projects.items():
        if name not in SCENARIOS or not isinstance(item, dict):
            raise ValueError("项目或煤炭分部输入需要有效的情景")
        if model in SOLID_INPUT:
            key = SOLID_INPUT[model]
            if set(item) != {key} or not isinstance(item[key], dict):
                raise ValueError("采掘情景必须提供对应的分部资料对象")
            continue
        if set(item) != {"units", "transaction"}:
            raise ValueError("项目时间表需要units和transaction")
        if not isinstance(item["units"], list) or not isinstance(item["transaction"], dict):
            raise ValueError("项目或交易表格式无效")
        numeric_unit_fields = ("capacity_mw", "ownership_pct", "remaining_capex_cny", "static_cost_cny", "tariff_cny_kwh", "utilization_hours")
        for unit in item["units"]:
            for key in numeric_unit_fields:
                value = unit.get(key)
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value)):
                    raise ValueError(f"项目{unit.get('id')}的{key}必须是有限数值")
        for key, value in item["transaction"].items():
            if key.endswith("_bn") and value is not None:
                values = value.values() if key == "commitments_cny_bn" and isinstance(value, dict) else [value]
                if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) for v in values):
                    raise ValueError(f"交易字段{key}必须是有限数值或按年填写的数值表")
    fallback = bundle.availability_policy and bundle.quality.get('selected_route') in ('statement_proxy','core_estimate') and model == 'statement'
    if fallback:
        from .usability import build_fallback
        driver = build_fallback(bundle, settings, route=bundle.quality['selected_route'], overrides=overrides)[0]
    else:
        driver = build_driver_model(bundle.target, panel, bundle.assumptions, years,
            overrides=overrides, project_overrides=projects)
    if not driver or driver.get("status") != "ok":
        raise ValueError((driver or {}).get("reason") or "模型未产生结果")
    if model == "holding":
        for scenario, inputs in driver["scenarios"].items():
            setattr(bundle.assumptions, scenario, dict(inputs["drivers"]))
    for scenario, parameters in request["parameters"].items():
        current = getattr(bundle.assumptions, scenario)
        current.update({k: v for k, v in parameters.items() if k in current and not isinstance(v, list)})
    from .usability import view
    values = evaluate(view(bundle.target) if fallback else bundle.target, bundle.assumptions, settings, driver, industry_panel=panel)
    if not values:
        raise ValueError(driver.get("valuation_error") or "估值不适用")
    driver["dcf_paths"] = {"hurdle": {s: dcf_path(v.projection, settings.buy_hurdle) for s,v in values.items()}}
    bundle.valuations, bundle.driver_model = values, driver
    bundle.__post_init__()
    from .caveats import bank_tax_caveat
    bundle.caveats = [c for c in bundle.caveats if c.get("code") != "R04"] + bank_tax_caveat(bundle)
    bundle.caveats = [c for c in bundle.caveats if c.get("code") not in ("B01", "B02", "B03", "B04")] + [
        c for c in driver.get("caveats", []) if c.get("code") in ("B01", "B02", "B03", "B04")]
    bundle.data_notes = [n for n in bundle.data_notes if not n.startswith("行业模型不可用：")]
    bundle.model_failure = [n for n in bundle.model_failure if not n.startswith("行业模型不可用：")]
    if not fallback:
        bundle.valuation_basis = "pro_forma_nuclear" if model == "nuclear_platform" else "model"
    bundle.heatmap = {}
    bundle.sensitivity = sensitivity(bundle.target, bundle.assumptions, settings, driver_model=driver, industry_panel=panel)
    bundle.cross_check = {}
    bundle.workbench = prepare(bundle, request["snapshot"], request)
    bundle.workbench["recipe"]["hurdles"] = rates
    bundle.workbench["result_id"] = digest(bundle.workbench["recipe"])
    return bundle
