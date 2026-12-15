"""Formal export-only assumptions. Frozen workbench copies carry parameters, never an export receipt."""

from datetime import date, timedelta
from math import isclose, isfinite

from .drivers import _level_factors, special_levy_per_bbl
from .export import ExportError, _same_json
from .export_contract import (
    CONVERSION,
    FIELD,
    PERIOD,
    PROFILE,
    SCENARIOS,
    TAIL,
    UNIT,
    export_validator,
)
from .identity import normalize_listing
from .model_specs import annual, version
from .workbench import digest

TAIL_NOTE = ("仅覆盖显式预测期，含首个不足整年的期间（如有）。残余储量期沿用模型默认规则，"
             "停止补库，按末年产能和上游单位现金流采至耗尽，继承末年油价影响，不另设永续增长。")


def validate(profile, symbol):
    if profile.get("schema") != PROFILE:
        raise ExportError("unsupported", "profile_unsupported", f"仅支持 {PROFILE}")
    try:
        error = next(export_validator(PROFILE).iter_errors(profile), None)
    except RuntimeError as exc:
        raise ExportError("error", "dependency_error", str(exc)) from exc
    if error:
        key = error.path[-1] if error.path else None
        if key in ("model_profile", "product", "field"):
            code = "driver_unsupported" if key == "field" else "profile_unsupported"
            raise ExportError("unsupported", code, f"{error.json_path} 不支持该值")
        code = "unit_mismatch" if key == "unit" else "invalid_profile"
        raise ExportError("error", code, f"{error.json_path}: {error.message}")
    try:
        value = profile["overrides"][0]["value"]
        if not isfinite(value) or float(value) != value:
            raise ValueError("须为可表示的有限数")
        if normalize_listing(profile["symbol"]) != normalize_listing(symbol):
            raise ValueError("配方证券与请求不符")
    except (ValueError, OverflowError) as exc:
        raise ExportError("error", "invalid_profile", str(exc)) from exc


def _check(ok, message):
    if not ok:
        raise ExportError("error", "override_not_applied", message)


def _positive(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def _anchor(panel):
    if panel.get("profile") != "oil_gas" or panel.get("profile_conflict"):
        raise ExportError("unsupported", "profile_unsupported", "标的未确认使用油气模型")
    tier = panel.get("tier2") or {}
    data = tier.get("oil_disclosures") or {}
    _check(_positive(data.get("oil_price")) and (data.get("sources") or {}).get("quarterly"),
           "缺少有来源的油气现金桥或比较油价")
    matches = [(i, m) for i, m in enumerate(tier.get("metrics") or []) if m.get("key") == FIELD]
    _check(len(matches) == 1, "实现油价锚缺失或重复")
    index, metric = matches[0]
    points = metric.get("points")
    _check(metric.get("unit") == UNIT and points, "实现油价锚单位或序列无效")
    point = points[-1]
    _check(_positive(point.get("value")) and metric.get("latest") == point["value"]
           and all(isinstance(point.get(k), str) and point[k].strip() for k in ("period", "source")),
           "最新实现油价锚、日期或来源缺失或冲突")
    return points, f"/industry/tier2/metrics/{index}/points/{len(points)-1}", data


def driver_inputs(profile, panel):
    points, _, _ = _anchor(panel)
    target = profile["overrides"][0]["value"]
    anchor = points[-1]["value"]
    factor = target / anchor
    _check(isfinite(factor) and isclose(factor * anchor, target, rel_tol=1e-14), "目标价无法转换为有效系数")
    return {"price_factor": factor}


def _records(raw, profile):
    panel, model, bench = raw["industry"], raw["driver_model"], raw["workbench"]
    points, ref, data = _anchor(panel)
    point = points[-1]
    factor = driver_inputs(profile, panel)["price_factor"]
    target = profile["overrides"][0]["value"]
    _check(model.get("status") == "ok" and model["profile"] == "oil_gas"
           and raw["valuation_basis"] in ("model", "unavailable"),
           model.get("reason") or "未进入油气模型")
    recipe = bench["recipe"]
    years = raw["forecast_years"]
    snapshot = recipe["snapshot"]
    frozen = snapshot["data"]["bundle"]["fields"]
    _check(recipe["model_id"] == "oil_gas" and recipe["model_version"] == version()
           and digest(recipe) == bench["result_id"] and digest(snapshot["data"]) == snapshot["id"]
           and snapshot["data"]["forecast_years"] == years > 0
           and frozen["target"]["fields"]["company"]["fields"]["key"] == raw["target"]["company"]
           and frozen["industry"] == panel, "快照、模型版本或原始资料不一致")
    _check(set(model["projections"]) == set(model["scenarios"]) == set(SCENARIOS)
           and model["overrides"] == [f"{s}.price_factor={factor:g}" for s in SCENARIOS]
           and (not raw["valuations"] or set(raw["valuations"]) == set(SCENARIOS)), "情景覆盖不完整")
    reference = data["oil_price"]
    exposure = (data["oil_mmbbl"] * reference * data["usd_cny"]
                if data.get("segment_profit_mm") else data["oil_revenue_mm"])
    _check(_positive(exposure), "缺少原油价格敞口")
    for name, original in zip(SCENARIOS, _level_factors(points)):
        defaults = bench["defaults"][name]
        projection = model["projections"][name]
        bridge = projection["bridge"]
        oil = bridge["oil_reserves"]
        params = {**defaults, "price_factor": factor}
        _check(defaults["price_factor"] == original and params == recipe["parameters"][name]
               == model["scenarios"][name]["drivers"] == projection["assumptions"]
               and projection["terminal_mode"] == "exhaustible" and projection["cash_flow_basis"] == "fcff"
               and oil["source_data"] == data and oil["rows"] == bridge["operating_path"],
               f"{name} 非指定储量路径或参数不符")
        start = date.fromisoformat(raw["target"]["current_price_date"]) + timedelta(days=1)
        paths = [bridge["operating_path"], bridge["parameter_path"], projection["years"]]
        valuation = raw["valuations"].get(name)
        if valuation:
            _check(valuation["assumptions"] == params and valuation["terminal_mode"] == "exhaustible"
                   and valuation["hurdle_prices_quote"] == bench["prices"][name], f"{name} 估值与工作台冲突")
            paths.extend([valuation["years"], bench["traces"][name]["years"]])
        _check(all(len(rows) == years for rows in paths), f"{name} 显式期不完整")
        for i, (row, inputs, cash, *outputs) in enumerate(zip(*paths)):
            end = date(start.year, 12, 31)
            price = row["price"]
            _check((row["period_start"], row["period_end"]) == (str(start), str(end))
                   and inputs == dict(year=start.year, **annual(params, i))
                   and price == point["value"] * factor and isclose(price, target, rel_tol=1e-14)
                   and row["oil_delta"] == exposure * (price / reference - 1)
                   and row["levy_delta"] == data["domestic_oil_mmbbl"] * data["usd_cny"] * (
                       special_levy_per_bbl(price) - special_levy_per_bbl(reference)),
                   f"{name} {start.year} 实现油价、期间或收入传导不符")
            if outputs:
                trace = outputs[1]
                _check(trace["inputs"] == inputs and trace["calculation"] == row, "工作台逐期驱动不符")
            _check(all(x["year"] == start.year and x["fcf"] == row["fcf"]
                       and x["net_income"] == row["net_income"] for x in [cash, *outputs[:1]]),
                   f"{name} {start.year} 现金流未进入估值")
            yield dict(field=FIELD, scenario=name, period=PERIOD, period_start=str(start), period_end=str(end),
                       unit=UNIT, original_value=point["value"] * original, requested_value=target,
                       effective_value=price, anchor_value=point["value"], anchor_period=point["period"],
                       anchor_source=point["source"], anchor_ref=ref, conversion_factor=inputs["price_factor"],
                       conversion_basis=CONVERSION, cash_reference_price=reference,
                       raw_ref=f"/driver_model/projections/{name}/bridge/operating_path/{i}")
            start = end + timedelta(days=1)


def audit(raw, profile):
    try:
        records = list(_records(raw, profile))
        return dict(profile_schema=PROFILE, profile_hash=digest(profile), requested=profile,
                    model_id="oil_gas", model_version=version(), effective_overrides=records,
                    tail_policy=TAIL, warnings=[TAIL_NOTE])
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, ArithmeticError) as exc:
        raise ExportError("error", "override_not_applied", f"配方生效证据不足：{exc}") from exc


def disclosure(result):
    rows = result["effective_overrides"]
    first = rows[0]
    before = "、".join(f"{r['scenario']} {r['original_value']:g}" for r in rows
                      if r["period_start"] == first["period_start"])
    return (f"## 用户指定的实现油价\n\n{first['period_start']} 至 {rows[-1]['period_end']}，"
            f"默认实现油价（{UNIT}）为 {before}，三情景均改为 {first['requested_value']} {UNIT}。"
            f"按 {first['anchor_period']} 披露的实现油价 {first['anchor_value']} 折算系数 {first['conversion_factor']}。"
            f"现金桥比较价 {first['cash_reference_price']}，差额通过原油收入和特别收益金影响税后现金流。"
            f"这是用户假设，历史披露不变。{TAIL_NOTE}\n\n配方 SHA-256 `{result['profile_hash']}`\n")


def verify(raw, report):
    result = raw["profile_audit"]
    profile = result["requested"]
    validate(profile, raw["target"]["company"])
    _check(_same_json(result, audit(raw, profile)), "配方摘要或生效审计与原件不符")
    _check(disclosure(result).encode() in report, "报告未披露本次配方")
    return result
