"""Offline experiments over a fixed, portable research snapshot.

No repository/provider is constructed here. Models, plots and reports all use
build_driver_model -> evaluate and the same ProjectionChain for perturbations.
"""
import json
from copy import deepcopy
from dataclasses import fields, is_dataclass
from datetime import date
from hashlib import sha256
from math import isfinite

from . import models
from .cashflow import cash_flow_value, terminal_value_at_horizon, valuation_years
from .config import Settings
from .drivers import build_driver_model, dcf_path
from .model_specs import SCENARIOS, SPECS, catalog, version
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
    count = len(next(iter(bundle.valuations.values())).projection.years) if bundle.valuations else 7
    for key in ("valuations", "driver_model", "workbench", "cross_check", "heatmap"):
        setattr(base, key, {})
    base.sensitivity = []
    data = dict(bundle=encode(base), forecast_years=count)
    return dict(id=digest(data), data=data)


def restore(snapshot):
    if snapshot["id"] != digest(snapshot["data"]):
        raise ValueError("资料快照校验失败，请重新导入完整文件")
    bundle = decode(snapshot["data"]["bundle"])
    if not isinstance(bundle, models.ReportBundle):
        raise ValueError("缺少研究快照")
    return bundle


def selected_panel(bundle, model):
    panel = deepcopy(bundle.industry)
    panel["profile"] = model
    return panel


def default_model(bundle, model, years):
    if model not in SPECS:
        raise ValueError("未知模型：" + str(model))
    result = build_driver_model(bundle.target, selected_panel(bundle, model), bundle.assumptions, years)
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
    details = {r["year"]: r for r in schedule}
    inputs = {r["year"]: r for r in projection.bridge.get("parameter_path", [])}
    result = []
    for i, row in enumerate(rows, 1):
        cash = cash_flow_value(projection, row)
        cash = cash / scale if cash is not None and scale else None
        result.append(dict(year=row.year, inputs=inputs.get(row.year, {}), calculation=details.get(row.year, {}),
            revenue=row.revenue, net_income=row.net_income, shares=row.shares,
            cash_per_share=cash, equity=row.equity,
            pv={str(r): cash/(1+r)**i if cash is not None else None for r in hurdles}))
    terminals = {}
    for rate in hurdles:
        terminal = terminal_value_at_horizon(projection, rate)
        # Lifecycle has no terminal; reserve tail is valued at explicit horizon.
        horizon = len(projection.years)
        terminals[str(rate)] = terminal / scale / (1+rate)**horizon if terminal is not None and scale else None
    return dict(years=result, terminal_pv=terminals,
        net_cash_per_share=-projection.net_debt/shares if projection.cash_flow_basis == "fcff" else 0,
        fx=fx, basis=projection.cash_flow_basis, terminal_mode=projection.terminal_mode,
        equation="今日财报币价值=逐年每股现金现值之和+期后价值现值+净现金调整；报价币价值=财报币价值/汇率")


def prepare(bundle, snapshot=None, request=None):
    snapshot = snapshot or make_snapshot(bundle)
    original = restore(snapshot)
    model = (request or {}).get("model_id") or bundle.driver_model.get("profile")
    if model not in SPECS:
        return {}
    years = snapshot["data"]["forecast_years"]
    missing = None
    try:
        defaults = default_model(original, model, years)
    except ValueError as error:
        missing = str(error)
        defaults = {"scenarios": {s: {"drivers": {}, "calibration": {"missing": missing}} for s in SCENARIOS}}
    spec = catalog()[model]
    # Debt-unavailable commodity models explicitly use dividends, not FCFF.
    active = defaults["scenarios"]["base"]["drivers"]
    spec["parameters"] = [p for p in spec["parameters"] if p["key"] in active]
    if "payout" in active and not any(p["key"] == "payout" for p in spec["parameters"]):
        spec["parameters"].append(dict(key="payout", label="派息率", unit="%", path=False))
        spec["formulas"] = spec["formulas"][:2] + ["本快照缺少债务：每股分红=max(利润,0)×派息率÷股本；只折现分红，不作净现金调整", "油气沿剩余储量有限期延续；煤炭按末年每股分红进入永续终值"]
    parameters = {s: deepcopy((bundle.driver_model.get("scenarios", {}).get(s) or {}).get("drivers", {})) for s in SCENARIOS}
    rates = list(next(iter(bundle.valuations.values())).hurdle_prices) if bundle.valuations else [.05, .07, .09]
    project_inputs = {}
    if model in ("nuclear", "nuclear_platform"):
        tier = original.industry.get("tier2", {})
        project_inputs = {s: dict(units=deepcopy(tier.get("units") or tier.get("projects") or []),
                                 transaction=deepcopy(tier.get("transaction") or {})) for s in SCENARIOS}
        project_inputs.update((request or {}).get("project_inputs") or {})
    recipe = dict(snapshot=snapshot, model_id=model, model_version=version(), parameters=parameters, hurdles=rates, project_inputs=project_inputs)
    return dict(recipe=recipe, result_id=digest(recipe), catalog=catalog(), model=spec, missing=missing,
        defaults={s: defaults["scenarios"][s]["drivers"] for s in SCENARIOS},
        origins={s: defaults["scenarios"][s]["calibration"] for s in SCENARIOS},
        history=defaults.get("history", {}),
        traces={s: trace(v.projection, rates, bundle.target.fx_current) for s, v in bundle.valuations.items()},
        prices={s: {str(r): p for r, p in v.hurdle_prices_quote.items()} for s,v in bundle.valuations.items()},
        chart_notes=["历史实际值保持原样；所有预测使用当前已计算假设。",
            "DCF图仅展示预测窗口，末点包含后续现金价值，不是寿命末终值。"])


def calculate(request):
    if request.get("model_version") != version():
        raise ValueError("模型版本已变化，请重新研究；旧公式结果不能混入新图")
    bundle = restore(request["snapshot"])
    model = request["model_id"]
    years = request["snapshot"]["data"]["forecast_years"]
    defaults = default_model(bundle, model, years)
    if request.get("action") == "defaults":
        bundle.driver_model = defaults
        return prepare(bundle, request["snapshot"], request)
    overrides = validated_parameters(model, request["parameters"], defaults, years)
    rates = request["hurdles"]
    if not isinstance(rates, list) or not rates or len(set(rates)) != len(rates) or any(
        isinstance(r, bool) or not isinstance(r, (int, float)) or not isfinite(r) or r <= -1 for r in rates):
        raise ValueError("hurdle须为不重复、有限且大于-100%的折现率")
    # Keep existing 5/7/9 headline anchors; the custom grid adds independent rates.
    settings = Settings(offline=True, forecast_years=years, hurdle_grid=tuple(sorted(set([.05, .07, .09, *rates]))))
    panel = selected_panel(bundle, model)
    projects = request.get("project_inputs") or {}
    if projects and model not in ("nuclear", "nuclear_platform"):
        raise ValueError("当前模型不接受核电项目时间表")
    for name, item in projects.items():
        if name not in SCENARIOS or set(item) != {"units", "transaction"}:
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
    driver = build_driver_model(bundle.target, panel, bundle.assumptions, years,
        overrides=overrides, project_overrides=projects)
    if not driver or driver.get("status") != "ok":
        raise ValueError((driver or {}).get("reason") or "模型未产生结果")
    for scenario, parameters in request["parameters"].items():
        current = getattr(bundle.assumptions, scenario)
        current.update({k: v for k, v in parameters.items() if k in current and not isinstance(v, list)})
    values = evaluate(bundle.target, bundle.assumptions, settings, driver, industry_panel=panel)
    if not values:
        raise ValueError(driver.get("valuation_error") or "估值不适用")
    driver["dcf_paths"] = {"hurdle": {s: dcf_path(v.projection, settings.buy_hurdle) for s,v in values.items()}}
    bundle.valuations, bundle.driver_model = values, driver
    bundle.data_notes = [n for n in bundle.data_notes if not n.startswith("行业模型不可用：")]
    bundle.model_failure = [n for n in bundle.model_failure if not n.startswith("行业模型不可用：")]
    bundle.valuation_basis = "pro_forma_nuclear" if model == "nuclear_platform" else "model"
    bundle.heatmap = {}
    bundle.sensitivity = sensitivity(bundle.target, bundle.assumptions, settings, driver_model=driver, industry_panel=panel)
    bundle.cross_check = {}
    bundle.workbench = prepare(bundle, request["snapshot"], request)
    bundle.workbench["recipe"]["hurdles"] = rates
    bundle.workbench["result_id"] = digest(bundle.workbench["recipe"])
    return bundle
