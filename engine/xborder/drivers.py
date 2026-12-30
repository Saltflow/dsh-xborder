"""Single business projection chain shared by valuation and sensitivity.

Specialised KPI models, explicit statement/insurance proxies, and nuclear
lifecycle cash flows have distinct contracts. A failed contract is unavailable,
never silently replaced with another valuation model.
"""

from __future__ import annotations

from copy import deepcopy
import math
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from statistics import median
from typing import Any

from .cashflow import (
    anniversary_period,
    cash_flow_value,
    cash_period,
    discount_year,
    resolve_cash_flow,
    steady_equity_cash,
    terminal_value_at_horizon,
    valuation_years,
)
from .insurance_parts import insurance_defaults, project_insurance_parts
from .model_specs import annual
from .models import (
    PERPETUAL_GROWTH,
    Assumptions,
    CompanyHistory,
    Projection,
    ProjectionYear,
)
from .nuclear import (
    NuclearCashModel,
    balance_anchor,
    month_boundary,
    nuclear_periods,
    references,
)
from .oil_reserves import annual_capacity_reference, project_oil, replacement_cost
from .paths import statement_path
from .unit_sales import sales_cases, sales_projection

FINITE_MINES = {"coal", "mineral_mining"}
SUPPORTED = {*FINITE_MINES, "holding", "unit_sales", "oil_gas", "insurance_sotp", "insurance", "bank", "nuclear", "nuclear_platform"}
PROFILE_DRIVER_LABELS = {
    "holding": "投资控股 · 净现金与剩余持股回款",
    "coal": "煤炭业务驱动",
    "mineral_mining": "矿产分矿储量与现金流",
    "unit_sales": "售酒量价与归母现金估计",
    "oil_gas": "油气业务驱动",
    "insurance_sotp": "财险、寿险、健康险和集团对账项的30年股息贡献归因（终值0）",
    "insurance": "保险集团ROE/分红代理",
    "bank": "银行业务驱动",
    "nuclear": "核电业务驱动（机组投产）",
    "nuclear_platform": "核电平台（机组投产 + 交易桥）",
    "statement": "财务驱动代理（无行业 KPI）",
}
TAX_RATE = 0.25
# Drivers whose pessimistic scenario is the *higher* parameter value.  Their
# cross-scenario labels must follow the number, not the scenario nickname.
INVERSE_CROSS_DRIVERS = {"cost_factor", "credit_cost", "cor"}
CROSS_LEVEL_LABEL = {"low": "低", "base": "中", "high": "高"}
CROSS_INVERSE_LEVEL = {"low": "high", "base": "base", "high": "low"}
CROSS_DIMENSIONS = {
    "coal": (("price_factor", "售价"), ("cost_factor", "成本"), ("volume_growth", "销量")),
    "oil_gas": (("price_factor", "油价"), ("cost_factor", "成本"), ("volume_growth", "产量")),
    "insurance": (("roe", "集团ROE"), ("payout", "派息率")),
    "bank": (("nim", "NIM"), ("credit_cost", "信用成本率"), ("asset_growth", "资产增速")),
    "nuclear": (("utilization_factor", "利用小时"), ("tariff_factor", "电价")),
    "nuclear_platform": (("utilization_factor", "利用小时"), ("tariff_factor", "电价")),
    "statement": (("revenue_growth", "收入增速"), ("net_margin", "净利率"), ("reinvestment_roe", "再投资ROE")),
}


def special_levy_per_bbl(price: float) -> float:
    """China oil special levy, 5-level progressive, threshold USD 65/bbl.

    The MOF table uses a rate plus a quick deduction.  The levy base is the
    excess over USD 65, so at USD 70 the levy is 5 × 25% − 0.25 = USD 1.00.
    """
    if price <= 65:
        return 0.0
    brackets = (
        (70.0, 0.20, 0.0),
        (75.0, 0.25, 0.25),
        (80.0, 0.30, 0.75),
        (85.0, 0.35, 1.5),
        (float("inf"), 0.40, 2.5),
    )
    for ceiling, rate, deduction in brackets:
        if price <= ceiling:
            return max(0.0, (price - 65.0) * rate - deduction)
    return 0.0


@dataclass
class DriverScenario:
    label: str
    drivers: dict[str, float]
    assumptions: dict[str, str]


def _points(panel: dict[str, Any], key: str) -> list[dict[str, Any]]:
    tier2 = panel.get("tier2") or {}
    for metric in tier2.get("metrics") or []:
        if metric.get("key") == key:
            return [
                point
                for point in metric.get("points") or []
                if point.get("value") is not None
            ]
    return []


def _latest(panel: dict[str, Any], key: str) -> float | None:
    points = _points(panel, key)
    return float(points[-1]["value"]) if points else None


def _median(panel: dict[str, Any], key: str) -> float | None:
    values = [float(point["value"]) for point in _points(panel, key)]
    return median(values) if values else None


def _pct_changes(points: list[dict[str, Any]]) -> list[float]:
    values = [float(point["value"]) for point in points]
    return [
        (current / previous - 1.0)
        for previous, current in zip(values, values[1:])
        if previous not in (0, None)
    ]


def _quantile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _growth_range(points: list[dict[str, Any]]) -> tuple[float, float, float]:
    changes = _pct_changes(points)
    if not changes:
        return 0.0, 0.0, 0.0
    return (
        _quantile(changes, 0.20),
        median(changes),
        _quantile(changes, 0.80),
    )


def _level_range(points: list[dict[str, Any]]) -> tuple[float, float, float]:
    values = [float(point["value"]) for point in points]
    if not values:
        return 0.0, 0.0, 0.0
    return (
        _quantile(values, 0.20),
        median(values),
        _quantile(values, 0.80),
    )


def _level_factors(points: list[dict[str, Any]]) -> tuple[float, float, float]:
    """Scenario levels relative to the latest actual, not compounded growth."""
    latest = float(points[-1]["value"]) if points else 0.0
    if latest <= 0:
        return 1.0, 1.0, 1.0
    low, base, high = _level_range(points)
    return low / latest, base / latest, high / latest


def _revenue_growth(history: CompanyHistory) -> list[float]:
    from .growth_basis import annual_sample
    return annual_sample(history)["values"]


def _volume_proxy(history: CompanyHistory, price_points: list[dict[str, Any]]) -> tuple[float, float, float]:
    revenues = _revenue_growth(history)
    prices = _pct_changes(price_points)
    count = min(len(revenues), len(prices))
    if count < 2:
        return 0.0, 0.0, 0.0
    proxy = [revenues[-count + index] - prices[-count + index] for index in range(count)]
    return (
        _quantile(proxy, 0.20),
        median(proxy),
        _quantile(proxy, 0.80),
    )


def _range_summary(points: list[dict[str, Any]]) -> dict[str, float | int | None]:
    values = [float(point["value"]) for point in points]
    if not values:
        return {"p20": None, "median": None, "p80": None, "latest": None, "count": 0}
    return {
        "p20": _quantile(values, 0.20),
        "median": median(values),
        "p80": _quantile(values, 0.80),
        "latest": values[-1],
        "count": len(values),
    }


def _history_summary(
    profile: str,
    panel: dict[str, Any],
    history: CompanyHistory | None = None,
) -> dict[str, Any]:
    if profile == "bank" and history is not None:
        from .bank_operating import operating_context
        operating = operating_context(history, panel)
        return {"nim": {**_range_summary(operating["nim_window"]), "basis": operating["nim_basis"]},
                "credit_cost": _range_summary(operating["annual"])}
    if profile == "statement" and history is not None:
        margins = [
            {"value": float(year.net_income) / float(year.revenue)}
            for year in history.years
            if year.net_income is not None and year.revenue not in (None, 0)
        ]
        growth = [{"value": value} for value in _revenue_growth(history)]
        payouts = [
            {"value": float(year.dps) / float(year.eps)}
            for year in history.years
            if year.dps is not None and year.eps not in (None, 0)
        ]
        return {
            "revenue_growth": _range_summary(growth),
            "net_margin": _range_summary(margins),
            "payout": _range_summary(payouts),
        }
    keys = {
        "coal": {
            "price_cny_t": "comprehensive_price_cny_t",
            "cost_cny_t": "self_produced_cost_cny_t",
        },
        "oil_gas": {
            "price_usd_bbl": "realized_oil_price_usd_bbl",
            "cost_usd_boe": "lifting_cost_usd_boe",
            "production_mmboe": "net_production_mmboe",
        },
        "insurance": {"combined_ratio": "combined_ratio"},
        "bank": {
            "nim": "nim_quarter_proxy",
            "credit_cost": "credit_cost",
        },
        "nuclear": {
            "utilization_hours": "utilization_hours",
            "tariff_cny_kwh": "average_tariff",
        },
    }.get(profile, {})
    return {
        label: _range_summary(_points(panel, key))
        for label, key in keys.items()
    }


def _split_ym(raw: Any) -> tuple[int, int] | None:
    """Parse a ``YYYY-MM`` month key; return ``None`` when missing or invalid.

    Month keys are validated (month in 1..12) instead of being trusted, because
    a bad key such as ``2026-00`` used to produce 13 production months.
    """
    if raw in (None, ""):
        return None
    parts = str(raw).strip().split("-")
    if len(parts) < 2:
        return None
    try:
        year = int(parts[0])
        month = int(parts[1])
    except (TypeError, ValueError):
        return None
    if not (1900 <= year <= 2200) or not (1 <= month <= 12):
        return None
    return year, month


_OPERATING_DATE_MARKERS = ("已商运", "已投产", "已运营", "运行中", "operating", "in service")


def _is_operating_date_marker(raw: Any) -> bool:
    """True when a non-date commercial-date field says the unit is in service.

    Curated nuclear data uses ``commercial_date: 已商运`` for long-running
    units.  That is a recognised in-service marker, not a malformed date, so an
    operating unit with such a marker keeps a full-year assumption without a
    spurious "invalid date" warning.
    """
    if raw in (None, "") or _split_ym(raw) is not None:
        return False
    text = str(raw).strip().casefold()
    return any(marker in text for marker in _OPERATING_DATE_MARKERS)


def _date_or_month(raw: Any) -> date | None:
    """Parse a disclosure date (``YYYY-MM-DD``) or month key (``YYYY-MM``)."""

    if raw in (None, ""):
        return None
    text = str(raw).strip()
    if len(text) >= 10:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            pass
    ym = _split_ym(text)
    if ym is None:
        return None
    return date(ym[0], ym[1], 1)


def nuclear_timing_conflict(history, panel, project_overrides=None):
    """Check input structure, fiscal calendar and absence of future disclosures."""
    nuclear_profiles = {"nuclear", "nuclear_platform"}
    if panel.get("profile") not in nuclear_profiles and panel.get("research_profile") not in nuclear_profiles:
        return None
    base = history.latest.period_end
    quoted = history.current_price_date
    if (base.month, base.day) != (12, 31):
        return f"核电按自然年预测，但财报基准日{base}并非12月31日；缺少跨期现金流衔接"
    if quoted < base:
        return f"报价日{quoted}早于财报基准日{base}，无法以事后财务数据估值"
    filed = history.latest.filing_date
    if filed and quoted < filed:
        return f"报价日{quoted}早于财报披露日{filed}，无法以事后财务数据估值"

    tier2 = panel.get("tier2", {})
    if not isinstance(tier2, dict):
        return "核电项目资料格式错误：行业资料必须为对象，已停止估值"
    if project_overrides is not None and not isinstance(project_overrides, dict):
        return "核电项目资料格式错误：情景覆盖必须为对象，已停止估值"
    tiers = [tier2]
    for item in (project_overrides or {}).values():
        if not isinstance(item, dict):
            return "核电项目资料格式错误：情景项目资料必须为对象，已停止估值"
        tiers.append(item)
    for tier in tiers:
        transaction = tier.get("transaction", {})
        if not isinstance(transaction, dict):
            return "核电项目资料格式错误：交易资料必须为对象，已停止估值"
        for field in ("units", "projects"):
            units = tier.get(field, [])
            if not isinstance(units, list):
                return f"核电项目资料格式错误：{field}必须为数组，已停止估值"
            for unit in units:
                if not isinstance(unit, dict):
                    return "核电项目资料格式错误：每个机组必须为对象，已停止估值"
    return None


def _shares_for_year(
    year: int, pre_shares: float, segments: list[tuple[date, float]],
    period_start: date | None = None, period_end: date | None = None
) -> float:
    """Day-weighted average share count for ``year``.

    ``segments`` are (start_date, shares_active_from_that_date) pairs, sorted;
    they let the purchase-issue and placement-issue listings arrive on separate
    dates instead of being collapsed into one closing month.
    """

    year_start = date(year, 1, 1)
    year_end = date(year + 1, 1, 1)
    year_start = period_start or year_start
    year_end = period_end or year_end
    boundaries: list[tuple[date, float]] = [(date.min, pre_shares), *segments]
    total_days = 0
    weighted = 0.0
    for index, (start, share_count) in enumerate(boundaries):
        next_start = (
            boundaries[index + 1][0] if index + 1 < len(boundaries) else date.max
        )
        segment_start = max(start, year_start)
        segment_end = min(next_start, year_end)
        if segment_end <= segment_start:
            continue
        days = (segment_end - segment_start).days
        total_days += days
        weighted += share_count * days
    return weighted / total_days if total_days else pre_shares


def _nuclear_units(panel: dict[str, Any]) -> list[dict[str, Any]]:
    tier2 = panel.get("tier2") or {}
    raw_units = tier2.get("units") or tier2.get("projects") or []
    units = []
    for raw in raw_units:
        capacity = raw.get("capacity_mw")
        tariff = raw.get("tariff_cny_kwh")
        if capacity in (None, 0) or tariff in (None, 0):
            continue
        raw_ownership = raw.get("ownership_pct")
        # ``ownership_pct=0`` is a real zero economic interest; it must not be
        # coerced to 100%.  Only a genuinely missing value defaults to 100%.
        ownership_pct = (
            100.0
            if raw_ownership in (None, "")
            else float(raw_ownership)
        )
        units.append(
            {
                **raw,
                "id": raw.get("id") or raw.get("unit"),
                "plant": raw.get("plant") or raw.get("project") or "",
                "unit": raw.get("unit") or raw.get("project") or "",
                "capacity_mw": float(capacity),
                "ownership_pct": ownership_pct,
                "status": str(raw.get("status") or "operating").strip().lower(),
                # Keep the raw value: a missing date must stay missing so the
                # month helper can decide whether the unit can be assumed to
                # operate, instead of silently inventing 2019-01.
                "commercial_date": raw.get("commercial_date"),
                "tariff_cny_kwh": float(tariff),
                "utilization_hours": float(raw.get("utilization_hours") or 0.0),
            }
        )
    return units


def _statement_scenarios(
    assumptions: Assumptions,
) -> dict[str, DriverScenario] | None:
    """Build statement scenarios only from the derived assumptions.

    Growth, margin and reinvestment ROE are produced once by
    `growth_diagnostics` + `derive_assumptions`.  This function must not
    re-estimate them from historical quantiles.
    """

    required = ("revenue_growth", "net_margin", "reinvestment_roe")
    values: dict[str, dict[str, float]] = {}
    for scenario in ("low", "base", "high"):
        drivers = assumptions.scenario(scenario)
        missing = [key for key in required if key not in drivers]
        if missing:
            raise ValueError(
                "statement driver requires derived assumptions; missing "
                + ", ".join(missing)
            )
        values[scenario] = {key: float(drivers[key]) for key in required}
    return {
        scenario: DriverScenario(
            label,
            values[scenario],
            {
                "growth": "诊断低/基准/高",
                "margin": "诊断低/基准/高",
                "reinvestment_roe": "归母ROE再投资代理；未拆分项目回报",
            },
        )
        for scenario, label in (("low", "悲观"), ("base", "基准"), ("high", "乐观"))
    }


def _scenario_dict(
    profile: str,
    panel: dict[str, Any],
    history: CompanyHistory,
    assumptions: Assumptions,
) -> dict[str, DriverScenario] | None:
    """Build low/base/high drivers from the available 7/10-year panel."""
    if profile == "holding":
        from .holding import defaults
        return {s: DriverScenario(label, *defaults(panel["tier2"], s))
                for s, label in (("low", "悲观"), ("base", "基准"), ("high", "乐观"))}
    if profile in FINITE_MINES:
        # No synthetic split of consolidated earnings into mining and other
        # businesses. Each scenario supplies its own documented cash plan.
        return {
            key: DriverScenario(label, {}, {"basis": "逐年分部储量、产量与现金计划"})
            for key, label in (("low", "悲观"), ("base", "基准"), ("high", "乐观"))
        }

    if profile == "oil_gas":
        price_points = _points(panel, "realized_oil_price_usd_bbl")
        gas_points = _points(panel, "realized_gas_price_usd_mcf")
        cost_points = _points(panel, "lifting_cost_usd_boe")
        if not price_points or not gas_points or not cost_points:
            return None
        prices, gases, costs = map(_level_factors, (price_points, gas_points, cost_points))
        volumes = _growth_range(_points(panel, "net_production_mmboe"))
        return {key: DriverScenario(label, {
            "price_factor": prices[i], "gas_price_factor": gases[i],
            "cost_factor": costs[2-i], "volume_growth": volumes[i],
            "incremental_tax_rate": TAX_RATE,
        }, {"price": "历史油价水平", "gas": "历史气价水平", "cost": "历史成本水平",
            "volume": "历史产量变化的一次性首年情景，此后持平；不是年份指引"})
            for i, (key, label) in enumerate((("low", "悲观"), ("base", "基准"), ("high", "乐观")))}

    if profile == "unit_sales":
        facts = panel.get("tier2", {}).get("unit_sales_facts") or {}
        cases = sales_cases(history, facts)
        return {s: DriverScenario(label, cases[s][0], {"basis": f"同年度实销量价和归母现金估计，参考 {cases[s][1]}；未来维持情景单位现金"})
                for s, label in (("low", "悲观"), ("base", "基准"), ("high", "乐观"))}
    if profile == "insurance_sotp":
        return {s: DriverScenario(label, values, origins)
                for s, (label, values, origins) in insurance_defaults(panel["tier2"], history).items()}
    if profile == "insurance":
        return {
            key: DriverScenario(label, {
                "roe": float(assumptions.scenario(key)["roe"]),
                "payout": float(assumptions.scenario(key)["payout"]),
            }, {"roe": "集团归母ROE代理", "payout": "当前股东分配政策"})
            for key, label in (("low", "悲观"), ("base", "基准"), ("high", "乐观"))
        }

    if profile == "bank":
        from .bank_operating import operating_context
        operating = operating_context(history, panel)
        if operating["status"] == "unavailable":
            raise ValueError(operating["reason"])
        nim_points = operating["nim_window"]
        credit_points = operating["annual"]
        nim_low, nim_base, nim_high = _level_range(nim_points)
        cost_low, cost_base, cost_high = _level_range(credit_points)
        asset_changes = _revenue_growth(history)
        if not asset_changes:
            raise ValueError("银行模型已暂停估价：缺少收入年度增速，不能校准资产增长代理")
        asset_low = _quantile(asset_changes, 0.20)
        asset_base = median(asset_changes)
        asset_high = _quantile(asset_changes, 0.80)

        def calibration(points, statistic):
            width = len(points)
            unit = {"semiannual": "个H1/FY累计观测（半年频）", "annual": "个年度NIM观测", "quarterly_approx": "季等权单季近似"}[operating["nim_basis"]] if points is nim_points else "年集团信用成本代理"
            return f"{width}{unit}{statistic}"

        def growth_calibration(statistic):
            from .growth_basis import annual_sample
            return f"{len(asset_changes)}个收入增速{statistic}；basis={annual_sample(history)['basis']}（跨年缺口按实际年数年化）"

        return {
            "low": DriverScenario("悲观", {
                "nim": nim_low,
                "credit_cost": cost_high,
                "asset_growth": asset_low,
            }, {"nim": calibration(nim_points, "P20"),
                "credit_cost": calibration(credit_points, "P80（更差）"),
                "asset": growth_calibration("P20")}),
            "base": DriverScenario("基准", {
                "nim": nim_base,
                "credit_cost": cost_base,
                "asset_growth": asset_base,
            }, {"nim": calibration(nim_points, "中位数"),
                "credit_cost": calibration(credit_points, "中位数"),
                "asset": growth_calibration("中位数")}),
            "high": DriverScenario("乐观", {
                "nim": nim_high,
                "credit_cost": cost_low,
                "asset_growth": asset_high,
            }, {"nim": calibration(nim_points, "P80"),
                "credit_cost": calibration(credit_points, "P20（更好）"),
                "asset": growth_calibration("P80")}),
        }

    if profile in ("nuclear", "nuclear_platform"):
        defaults = references()["scenario_defaults"]
        cases = {s: DriverScenario(label, {}, {}) for s, label in
                 (("low", "悲观"), ("base", "基准"), ("high", "乐观"))}
        for key, metric in (("utilization_factor", "utilization_hours"), ("tariff_factor", "average_tariff")):
            points = _points(panel, metric)
            observed = bool(points and float(points[-1]["value"]) > 0)
            factors = _level_factors(points) if observed else None
            for i, (scenario, case) in enumerate(cases.items()):
                factor = factors[i] if observed else defaults[key][scenario]
                statistic = ("P20", "中位数", "P80")[i]
                case.drivers[key] = factor
                case.assumptions[key] = (
                    f"{len(points)}期历史观测的{statistic} / 最近观测值"
                    if observed else f"缺少可用历史基准。{defaults['basis']} 系数 {factor:g} 倍。"
                )
        return cases

    if profile == "statement":
        return _statement_scenarios(assumptions)

    return None


def dcf_path(projection: Projection, rate: float) -> list[dict[str, float | int | str]]:
    """Ex-payment value at each forecast date, including the model's terminal value."""
    years = valuation_years(projection)
    count = len(years)
    if projection.cash_flow_basis == "fcff" and (projection.net_debt is None or not math.isfinite(projection.net_debt)):
        return []
    if count == 0 or rate <= -1:
        return []
    terminal = terminal_value_at_horizon(projection, rate)
    if terminal is None:
        return []
    flows = [cash_flow_value(projection, year) for year in years]
    if any(flow is None for flow in flows):
        return []
    if projection.cash_flow_basis == "fcff" and (not years[-1].shares or years[-1].shares <= 0):
        return []
    start_year = years[0].year - 1
    points: list[dict[str, float | int | str]] = []
    for horizon in range(0, len(projection.years) + 1):
        origin = discount_year(projection, horizon)
        present = 0.0
        for index in range(horizon, count):
            cash = flows[index]
            present += (cash or 0.0) / ((1.0 + rate) ** (discount_year(projection,index+1) - origin))
        present += terminal / ((1.0 + rate) ** (discount_year(projection,count) - origin))
        if projection.cash_flow_basis == "fcff":
            shares = years[-1].shares
            present = (present - projection.net_debt) / shares if shares else 0.0
        if horizon == 0 and projection.bridge.get("profile") == "holding":
            present += projection.bridge["opening_cash_per_share"]
        point_date = (cash_period(projection, horizon).get("period_end") if horizon
                      else projection.bridge.get("valuation_date"))
        points.append(
            {
                "horizon": horizon,
                "year": int(point_date[:4]) if point_date else start_year + horizon,
                **({"date": point_date} if point_date else {}),
                "value": present,
            }
        )
    return points


def _parameter_level_label(driver_key: str, choice: str) -> str:
    """Describe a cross-scenario combo by its parameter level, not its nickname.

    ``low``/``high`` name the pessimistic/optimistic scenario.  For drivers
    where the pessimistic case is the *higher* parameter (cost, COR, provision
    ratio) the label must read 高 for that combo, otherwise the chart is
    labelled backwards even though the projection is right.
    """
    if driver_key in INVERSE_CROSS_DRIVERS:
        choice = CROSS_INVERSE_LEVEL[choice]
    return CROSS_LEVEL_LABEL[choice]


def _cross_specs(
    profile: str,
    scenarios: dict[str, DriverScenario],
) -> list[tuple[str, str, dict[str, float], dict[str, str]]]:
    dimensions = CROSS_DIMENSIONS.get(profile)
    if not dimensions:
        return []
    levels = {
        key: {name: float(value.drivers[key]) for name, value in scenarios.items()}
        for key, _ in dimensions
    }
    if len(dimensions) == 3:
        combos = (
            ("high", "base", "base"),
            ("high", "base", "low"),
            ("base", "low", "base"),
            ("base", "high", "base"),
            ("low", "base", "base"),
            ("base", "base", "low"),
            ("base", "base", "high"),
        )
    else:
        combos = (
            ("high", "base"),
            ("low", "base"),
            ("base", "low"),
            ("base", "high"),
            ("high", "high"),
            ("low", "low"),
        )
    specs: list[tuple[str, str, dict[str, float], dict[str, str]]] = []
    for combo in combos:
        name = "_".join(
            f"{choice}_{key.replace('_factor', '').replace('_growth', '')}"
            for (key, _), choice in zip(dimensions, combo)
        )
        label = " / ".join(
            f"{text}{_parameter_level_label(key, choice)}"
            for (key, text), choice in zip(dimensions, combo)
        )
        drivers = {**scenarios["base"].drivers, **{
            key: levels[key][choice]
            for (key, _), choice in zip(dimensions, combo)
        }}
        calibration = {
            text: f"交叉：{_parameter_level_label(key, choice)}"
            for (key, text), choice in zip(dimensions, combo)
        }
        specs.append((name, label, drivers, calibration))
    return specs


def _nuclear_unit_months(unit: dict[str, Any], year: int) -> int:
    """Count production months for one unit in one year, always within 0..12.

    * a valid commercial date wins over the status field: a future date means
      the unit is not yet producing even when ``status == "operating"``;
    * a missing/unreadable date is only assumed to be full-year for units that
      are already marked operating; construction units are not assumed to be
      commissioned (the old 12-month default silently created output);
    * invalid month keys such as ``2026-00`` never produce 13 months.
    """
    if unit.get("retirement_year") is not None and year >= unit["retirement_year"]:
        return 0
    status = str(unit.get("status") or "operating").strip().lower()
    parsed = _split_ym(unit.get("commercial_date"))
    if parsed is None:
        return 12 if status == "operating" else 0
    cod_year, cod_month = parsed
    if year < cod_year:
        return 0
    if year == cod_year:
        return max(0, min(12, 13 - cod_month))
    return 12


def _nuclear_unit_notes(unit: dict[str, Any], first_forecast_year: int) -> list[str]:
    """Explain any unit-date or ownership assumption that affects production."""
    label = unit.get("id") or unit.get("unit") or "?"
    status = str(unit.get("status") or "operating").strip().lower()
    raw = unit.get("commercial_date")
    notes: list[str] = []
    parsed = _split_ym(raw)
    recognized_marker = status == "operating" and _is_operating_date_marker(raw)
    if parsed is None and not recognized_marker:
        if raw in (None, ""):
            notes.append(
                f"核电机组 {label} 缺少 commercial_date；"
                f"按 status={status} 推断（operating 按全年，其他按 0 个月），需补齐投产日期。"
            )
        else:
            notes.append(
                f"核电机组 {label} 的 commercial_date={raw!r} 非法（需 YYYY-MM 且月份 1..12）；"
                f"按 status={status} 推断（operating 按全年，其他按 0 个月）。"
            )
    elif parsed is not None:
        cod_year, _cod_month = parsed
        if status == "operating" and cod_year > first_forecast_year:
            notes.append(
                f"核电机组 {label} 状态为 operating，但 commercial_date={raw} 在未来；"
                "按投产日期逐月计算，不提前计入全年。"
            )
    raw_ownership = unit.get("ownership_pct")
    if raw_ownership not in (None, ""):
        ownership_pct = float(raw_ownership)
        if not (0.0 <= ownership_pct <= 100.0):
            notes.append(
                f"核电机组 {label} 的 ownership_pct={ownership_pct:g} 超出 0..100，"
                "已截断到有效区间。"
            )
    return notes


def _nuclear_unit_revenue_detail(
    unit: dict[str, Any],
    year: int,
    utilization_factor: float,
    tariff_factor: float,
) -> tuple[float, float]:
    months = _nuclear_unit_months(unit, year)
    if months <= 0:
        return 0.0, 0.0
    capacity = float(unit["capacity_mw"])
    hours = float(unit.get("utilization_hours") or 0.0) * utilization_factor
    tariff = float(unit["tariff_cny_kwh"]) * tariff_factor
    raw_ownership = unit.get("ownership_pct")
    if raw_ownership in (None, ""):
        ownership = 1.0
    else:
        # Zero ownership is a real zero share, not a missing value.
        ownership = _clip(float(raw_ownership) / 100.0, 0.0, 1.0)
    fraction = months / 12.0
    generation_twh = capacity * hours * fraction / 1e6
    revenue_cny = generation_twh * 1e9 * tariff * ownership
    return revenue_cny, generation_twh


def _unit_period_fraction(unit, year, active, end):
    """Share of the unit's annual output inside the consolidated interval."""
    months = _nuclear_unit_months(unit, year)
    if not months:
        return 0.0
    cod = _date_or_month(unit.get("commercial_date"))
    start = max(active, cod) if cod else active
    return max(0, month_boundary(end) - month_boundary(start)) / months


def _nuclear_unit_revenue(
    unit: dict[str, Any],
    year: int,
    utilization_factor: float,
    tariff_factor: float,
) -> float:
    return _nuclear_unit_revenue_detail(
        unit, year, utilization_factor, tariff_factor
    )[0]


def _platform_share_schedule(
    transaction: dict[str, Any],
    fallback_shares: float,
    warnings: list[str],
) -> dict[str, Any]:
    """Resolve the three share tranches and their separate listing dates.

    Disclosure order is: shares before the asset-purchase issuance -> plus
    purchase shares -> post-purchase count (before placement) -> plus placement
    shares -> final count.  The old code treated the post-issuance count as the
    pre-deal count and added both issuances again (``18.323 + 11.99 + 0.95 =
    31.263bn`` double dilution).  Here the component totals are authoritative and
    the declared tranche counts are only consistency checks.
    """

    def _shares(key: str) -> float | None:
        raw = transaction.get(key)
        if raw in (None, ""):
            return None
        try:
            return float(raw) * 1e9
        except (TypeError, ValueError):
            warnings.append(f"交易桥字段 {key}={raw!r} 无法解析为股本，已忽略。")
            return None

    current = _shares("current_shares_bn")
    purchase = _shares("purchase_shares_bn")
    placement = _shares("placement_shares_bn")
    declared_purchase = _shares("post_deal_shares_bn")
    declared_placement = _shares("post_placement_shares_bn")
    if current is None or current <= 0:
        warnings.append("交易桥缺少有效 current_shares_bn，股数沿用历史当前股本。")
        current = fallback_shares
    if purchase is None:
        purchase = 0.0
        warnings.append("交易桥缺少 purchase_shares_bn，按 0 处理并请核对。")
    if placement is None:
        placement = 0.0
        warnings.append("交易桥缺少 placement_shares_bn，按 0 处理并请核对。")

    post_purchase = current + purchase
    if declared_purchase and declared_purchase > 0:
        deviation = abs(declared_purchase - post_purchase) / declared_purchase
        if deviation > 0.005:
            warnings.append(
                f"披露购买资产发行后股本 {declared_purchase / 1e9:g} bn 与 "
                f"当前股本 {current / 1e9:g} + 购买资产发行 {purchase / 1e9:g} = "
                f"{post_purchase / 1e9:g} bn 相差 {deviation:.1%}；以分项合计为准。"
            )
    post_placement = post_purchase + placement
    if declared_placement and declared_placement > 0:
        deviation = abs(declared_placement - post_placement) / declared_placement
        if deviation > 0.005:
            warnings.append(
                f"披露配套融资后股本 {declared_placement / 1e9:g} bn 与 "
                f"购买资产发行后 {post_purchase / 1e9:g} + 配套融资 "
                f"{placement / 1e9:g} = {post_placement / 1e9:g} bn 相差 "
                f"{deviation:.1%}；以分项合计为准。"
            )

    closing_date = _date_or_month(transaction.get("closing_date"))
    purchase_date = _date_or_month(transaction.get("purchase_listing_date"))
    placement_date = _date_or_month(transaction.get("placement_listing_date"))
    if purchase_date is None:
        purchase_date = closing_date
        if closing_date is not None:
            warnings.append(
                "交易桥缺少购买资产股份上市日，按资产交割日计入股数；"
                "若披露有独立上市日请补充 purchase_listing_date。"
            )
    if placement_date is None:
        placement_date = purchase_date
        if purchase_date is not None:
            warnings.append(
                "交易桥缺少配套融资股份上市日，按购买资产股份上市日计入股数；"
                "若披露有独立上市日请补充 placement_listing_date。"
            )
    if purchase_date is not None and placement_date is not None and placement_date < purchase_date:
        warnings.append("配套融资上市日早于购买资产股份上市日，已按日期先后排序。")
        purchase_date, placement_date = placement_date, purchase_date
    segments: list[tuple[date, float]] = []
    if purchase_date is not None:
        segments.append((purchase_date, post_purchase))
    if placement_date is not None:
        segments.append((placement_date, post_placement))
    segments.sort(key=lambda item: item[0])
    return {
        "pre_shares": current,
        "post_purchase_shares": post_purchase,
        "post_placement_shares": post_placement,
        "closing_date": closing_date,
        "purchase_listing_date": purchase_date,
        "placement_listing_date": placement_date,
        "segments": segments,
    }


def _coal_projection(history, scenario, driver, forecast_years, panel):
    """Value only an explicit coal/non-coal cash plan, never a made-up split."""
    from math import isfinite

    from .coal_reserves import (
        disclosed_coal_plan,
        project_coal_reserves,
        project_deposits,
    )

    tier = panel.get("tier2") or {}
    mineral = panel["profile"] == "mineral_mining"
    inputs_key = "mineral_reserve_inputs" if mineral else "coal_reserve_inputs"
    inputs = tier.get(inputs_key)
    if inputs_key not in tier:
        if mineral and tier.get("mineral_disclosures"):
            from .mineral import disclosed_mineral_plan
            inputs = disclosed_mineral_plan(tier["mineral_disclosures"], history.current_price_date, scenario, forecast_years)
        elif not mineral and tier.get("coal_disclosures"):
            inputs = disclosed_coal_plan(tier["coal_disclosures"], history.current_price_date, scenario, forecast_years, history)
    if not isinstance(inputs, dict):
        label = "矿产" if mineral else "煤炭"
        raise ValueError(f"{label}估值缺少可采储量、产量、采掘与其他业务现金及尾值的有来源分拆；已暂停估值，不使用永续代替")
    original_inputs = inputs
    inputs = deepcopy(inputs)
    as_of = inputs.pop("reserves_as_of", None)
    quoted = history.current_price_date
    if quoted is None or as_of != quoted.isoformat():
        raise ValueError("储量或许可预算基准日须衔接至当前报价日；请扣除已开采量并填写报价日后完整年度的现金流")
    anchor = quoted
    if inputs.get("currency") != history.company.financial_currency:
        raise ValueError("采掘和其他业务现金流必须以财报币提供")
    try:
        project = project_deposits if "deposits" in inputs else project_coal_reserves
        data = project(**inputs, anchor=anchor)
    except TypeError as error:
        raise ValueError(f"分部输入不完整：{error}") from error
    rows_data = data["rows"]
    expected = list(range(anchor.year + 1, anchor.year + forecast_years + 1))
    if [row["year"] for row in rows_data] != expected:
        raise ValueError("采掘年度现金计划须从储量基准日起按完整年度连续预测")
    for index, row in enumerate(rows_data, 1):
        row.update(anniversary_period(quoted, index))
    shares = history.valuation_shares
    if isinstance(shares, bool) or not isinstance(shares, (int, float)) or not isfinite(shares) or shares <= 0:
        raise ValueError("采掘业务估值缺少有效股本")
    basis = {"fcff_total": "fcff", "fcfe_total": "fcfe", "dps_per_share": "dps"}[data["basis"]]
    from .cashflow import balance_net_debt
    net_debt = balance_net_debt(history)
    if basis == "fcff":
        debt, cash = history.latest.debt, history.latest.cash
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0 for v in (debt, cash)):
            raise ValueError("企业现金流需有息负债和现金，不能将缺失填零")
        net_debt = debt - cash
    if basis == "dps":
        mine_paths = data.get("deposits", [data])
        # A scheduled mine loss can use the other segment's cash before the group distributes.
        negative_dps = (any(row["total_cash"] < 0 for row in rows_data) if inputs.get("mine_schedule")
                        else any(row["coal_cash"] < 0 or row["noncoal_cash"] < 0 for row in rows_data))
        tails = [mine for part in mine_paths for mine in part["coal_tail"].get("mines", [part["coal_tail"]])]
        if negative_dps or data["noncoal_tail_value"] < 0 or any(
                (t.get("coal_cash_per_tonne") or 0) < 0 and t["full_years"] + t["final_fraction"] > 0 for t in tails):
            raise ValueError("每股股息及尾期分配不得为负；融资需求不应标记为股息")
    rows = [ProjectionYear(year=item["year"], revenue=None, net_income=None, eps=None,
        dps=item["total_cash"] if basis == "dps" else None, bvps=None,
        fcf=item["total_cash"] if basis != "dps" else None, shares=shares, equity=None)
        for item in rows_data]
    warnings = [
        "采掘及其他业务现金的分配依据见各情景资料；按利润分摊的现金属于研究估计。",
        "采掘单位现金按实际产量线性缩放；固定成本、停产和修复费用需包含在输入中。",
        {"continue": "其他业务按末期年度分配持平持续经营。", "none": "其他业务在预测期后不再分配。"}.get(data.get("noncoal_tail_mode"), "其他业务按约定期末一次性回收。"),
    ]
    if basis == "fcff":
        warnings.append("企业现金流的隐含折现率不代表股东 IRR；净债务仅扣除一次。")
    return Projection(scenario=scenario, label=driver.label, years=rows, assumptions={},
        bridge={"valuation_date": as_of, "coal_reserves": {**data, "reserves_as_of": as_of},
                inputs_key: original_inputs}, warnings=warnings,
        cash_flow_basis=basis, net_debt=net_debt, terminal_mode="coal_finite")


def _project(
    history: CompanyHistory,
    profile: str,
    scenario: str,
    driver: DriverScenario,
    assumptions: Assumptions,
    forecast_years: int,
    panel: dict[str, Any],
    quote_opening: dict | None = None,
) -> Projection:
    if profile == "holding":
        from .holding import project
        return project(history, scenario, driver, forecast_years, panel["tier2"])
    if profile == "unit_sales":
        return sales_projection(history, scenario, driver, forecast_years)
    if profile == "insurance_sotp":
        return project_insurance_parts(history, scenario, driver, forecast_years, panel["tier2"])
    if profile in FINITE_MINES:
        return _coal_projection(history, scenario, driver, forecast_years, panel)
    latest = history.latest
    revenue0 = latest.revenue
    net_income0 = latest.net_income
    if (revenue0 is None and profile != "insurance") or net_income0 is None:
        raise ValueError("driver model needs revenue and net income")
    equity0 = latest.equity or (latest.bvps or 0.0) * (latest.shares or 0.0)
    balance = None
    if profile in ("bank", "insurance", "statement"):
        quote = history.current_price_date
        if quote is None or latest.period_end > quote or (latest.filing_date and latest.filing_date > quote):
            raise ValueError("全年经营代理需要报价日及当时可用的年度报表")
        balance = balance_anchor(history, require_debt=False) or dict(period_end=latest.period_end.isoformat(),
                                                  equity=latest.equity, cash=latest.cash)
        if balance["equity"] is not None:
            equity0 = balance["equity"]
    shares = history.valuation_shares
    if shares <= 0:
        raise ValueError("driver model needs shares")
    payout = float(assumptions.scenario(scenario).get("payout", 0.0))
    fcf_conversion = float(assumptions.scenario(scenario).get("fcf_conversion", 1.0))
    rows: list[ProjectionYear] = []
    equity = equity0
    warnings: list[str] = []
    bridge: dict[str, Any] = {}
    operating_path = []
    source_values = driver.drivers
    driver_values = annual(source_values, 0)
    payout = driver_values.get("payout", payout)
    fcf_conversion = driver_values.get("fcf_conversion", fcf_conversion)
    terminal_mode = "perpetual"
    reserve_start_mmboe: float | None = None
    reserve_life_years: float | None = None
    reserve_end_mmboe: float | None = None
    reserve_tail_years = 0.0
    reserve_tail_cash_flow = 0.0
    nuclear_cash = None

    # The branches are kept explicit for auditability.
    if profile == "oil_gas" and (oil_data := panel.get("tier2", {}).get("oil_disclosures")):
        reference = tuple(_latest(panel,k) for k in (
            "realized_oil_price_usd_bbl", "realized_gas_price_usd_mcf", "lifting_cost_usd_boe"))
        if any(x is None or x <= 0 for x in reference):
            raise ValueError("油气模型缺少油价、气价或成本锚")
        return project_oil(history, scenario, driver, forecast_years, oil_data, reference, special_levy_per_bbl)
    if profile == "oil_gas":
        if history.current_price_date != latest.period_end:
            raise ValueError("缺少按报价日衔接的油气储量、实际产量与现金余额，无法使用上一年全年现金代替")
        price0 = _latest(panel, "realized_oil_price_usd_bbl") or 0.0
        cost0 = _latest(panel, "lifting_cost_usd_boe") or 0.0
        production0 = _latest(panel, "net_production_mmboe") or 0.0
        reserves0 = _latest(panel, "proved_reserves_mmboe") or 0.0
        if price0 <= 0 or cost0 <= 0 or price0 <= cost0 or production0 <= 0:
            raise ValueError("oil model needs price, cost and production")
        if reserves0 <= 0:
            raise ValueError(
                "oil model needs proved reserves (mmboe); refusing perpetual growth"
            )
        terminal_mode = "exhaustible"
        reserve_start_mmboe = float(reserves0)
        reserve_life_years = float(reserves0) / production0
        if driver_values["volume_growth"] < -1:
            raise ValueError("产量变化不能低于-100%")
        remaining_reserves = float(reserves0)
        last_production = 0.0
        required = ("oil_sales_mmbbl", "oil_sales_cny_mm", "gas_sales_cny_mm",
                    "domestic_oil_production_mmbbl", "oil_production_mmbbl")
        disclosed = {key: _latest(panel, key) for key in required}
        if any(value is None or value <= 0 for value in disclosed.values()):
            raise ValueError("油气分拆缺少同年披露字段：" + ", ".join(required))
        periods = {str(_points(panel, key)[-1].get("period")).removeprefix("FY")
                   for key in (*required, "net_production_mmboe", "realized_oil_price_usd_bbl",
                               "realized_gas_price_usd_mcf", "lifting_cost_usd_boe", "proved_reserves_mmboe")}
        if periods != {str(latest.year)}:
            raise ValueError("油气经营字段与财务基期不同年，不能混合校准")
        oil_sales = disclosed["oil_sales_mmbbl"]
        oil_revenue, gas_revenue = disclosed["oil_sales_cny_mm"], disclosed["gas_sales_cny_mm"]
        fx = oil_revenue / (oil_sales * price0)
        domestic_share = disclosed["domestic_oil_production_mmbbl"] / disclosed["oil_production_mmbbl"]
        if domestic_share > 1:
            raise ValueError("国内石油产量大于总石油产量")
        tax_rate = driver_values["incremental_tax_rate"]
        if not 0 <= tax_rate <= 1:
            raise ValueError("增量所得税率须在0–100%内")
        base_levy = special_levy_per_bbl(price0)
        bridge_year = None
        volume_scale = 1.0
        for index in range(1, forecast_years + 1):
            driver_values = annual(source_values, index - 1)
            payout = driver_values.get("payout", payout)
            fcf_conversion = driver_values.get("fcf_conversion", fcf_conversion)
            price = price0 * driver_values["price_factor"]
            cost = cost0 * driver_values["cost_factor"]
            desired_production = (
                production0 * (1.0 + driver_values["volume_growth"])
            )
            production = min(desired_production, max(0.0, remaining_reserves))
            remaining_reserves -= production
            last_production = production
            tax_rate = driver_values["incremental_tax_rate"]
            levy = special_levy_per_bbl(price)
            scale = production / production0
            oil_delta = oil_revenue * (driver_values["price_factor"] - 1)
            gas_delta = gas_revenue * (driver_values["gas_price_factor"] - 1)
            cost_delta = production0 * (cost - cost0) * fx
            levy_delta = (levy - base_levy) * oil_sales * domestic_share * fx
            net_income_cny_mm = scale * (
                net_income0 / 1e6 + (oil_delta + gas_delta - cost_delta - levy_delta) * (1-tax_rate)
            )
            net_income = net_income_cny_mm * 1e6
            operating_path.append(dict(**anniversary_period(history.current_price_date, index), price=price, cost=cost, production=production, remaining_reserves=remaining_reserves, oil_delta=oil_delta, gas_delta=gas_delta, cost_delta=cost_delta, levy_delta=levy_delta, tax_rate=tax_rate, usd_cny=fx, net_income=net_income, fcf_conversion=fcf_conversion))
            revenue = scale * (revenue0 + (oil_delta + gas_delta) * 1e6)
            if bridge_year is None:
                bridge_year = {
                    "year": latest.year + index,
                    "price_usd_bbl": price,
                    "lifting_cost_usd_boe": cost,
                    "production_mmboe": production,
                    "special_levy_per_bbl": levy,
                    "oil_sales_mmbbl": oil_sales * scale,
                    "oil_revenue_cny_mm": oil_revenue * driver_values["price_factor"] * scale,
                    "gas_revenue_cny_mm": gas_revenue * driver_values["gas_price_factor"] * scale,
                    "domestic_oil_share": domestic_share,
                    "usd_cny": fx,
                    "fx_period": latest.year,
                    "net_income_cny_mm": net_income_cny_mm,
                    "payout": payout,
                    "fcff_cny_mm": net_income_cny_mm * fcf_conversion,
                }
            rows.append(
                ProjectionYear(
                    year=latest.year + index,
                    revenue=revenue,
                    net_income=net_income,
                    eps=net_income / shares,
                    dps=max(0.0, net_income * payout / shares),
                    bvps=(equity + net_income * (1.0 - payout)) / shares,
                    fcf=net_income * fcf_conversion,
                    shares=shares,
                    equity=equity + net_income * (1.0 - payout),
                )
            )
            equity += net_income * (1.0 - payout)
        bridge = bridge_year or {}
        bridge["valuation_date"] = history.current_price_date.isoformat()
        reserve_end_mmboe = max(0.0, remaining_reserves)
        # last_production is tracked on the actual (reserve-constrained) path.
        if remaining_reserves > 0 and last_production > 0:
            reserve_tail_years = remaining_reserves / last_production
            reserve_tail_cash_flow = float(rows[-1].fcf or 0.0)
        warnings.append(
            "存量储量消耗代理：油/气销售收入分别受对应价格影响，产量只在首年变动，之后持平；"
            "不是全公司持续经营价值（未预测勘探新增储量，现金转换仍含历史勘探支出）。"
            "特别收益金仅增量计入，国内适用比例以国内/总石油产量代理；未建海外税制模型。"
            f"USD/CNY={fx:.4f}为{latest.year}油销收入/销量/实现油价的隐含结算汇率，非当前汇率；"
            f"增量税率采用可覆盖研究假设{tax_rate:.0%}；成本含折旧等，现金仍为历史转换代理。"
        )

    elif profile == "insurance":
        payout = driver_values["payout"]
        roe = driver_values["roe"]
        if payout < 0:
            raise ValueError("派息率不能为负；资本追加须单独建模")
        path = []
        for index in range(1, forecast_years + 1):
            period = anniversary_period(quote, index)
            driver_values = annual(source_values, index - 1)
            payout = driver_values.get("payout", payout)
            fcf_conversion = driver_values.get("fcf_conversion", fcf_conversion)
            if equity <= 0:
                raise ValueError("保险集团资本耗尽，缺少增资方案，不能继续外推盈利")
            roe = driver_values["roe"]
            opening = equity
            net_income = opening * roe
            dividend = max(net_income, 0.0) * payout
            equity += net_income - dividend
            rows.append(ProjectionYear(
                year=period["year"], revenue=None, net_income=net_income,
                eps=net_income / shares, dps=dividend / shares,
                bvps=equity / shares, fcf=None, shares=shares, equity=equity,
            ))
            path.append(dict(**period, opening_equity=opening,
                             net_income=net_income, dividends=dividend,
                             closing_equity=equity, roe=roe, payout=payout))
        bridge = dict(roe=roe, payout=payout, annual_path=path,
                      net_income_cny_mm=rows[0].net_income / 1e6)
        terminal_mode = "equity_reinvestment"
        driver_values = {**driver_values, "reinvestment_roe": roe}
        warnings.append(
            "保险集团ROE/分红代理：归母利润=期初归母权益×ROE，留存利润进入次年权益；"
            "未逐项建立投资资产/偿付能力模型，不把子公司财险COR用于集团。"
            "终值分配能力=利润×(1−g/ROE)，不在派息后无成本永续增长。"
        )

    elif profile == "bank":
        from .bank_capital import capital_context, constrain_growth, share_receipt
        from .bank_operating import operating_context
        operating = operating_context(history, panel)
        if operating["status"] == "unavailable":
            raise ValueError(operating["reason"])
        capital = capital_context(history, panel)
        warnings.extend([capital["caveat"]["user_text"], share_receipt(history, panel)["user_text"]])
        nim0 = operating["anchor_nim"]["value"]
        cost0 = operating["baseline"]["value"]
        if nim0 is None or nim0 <= 0:
            raise ValueError("bank model needs a positive NIM to scale earning assets")
        if equity0 <= 0:
            raise ValueError("bank model needs positive equity")
        average_loans0 = operating["baseline"]["average_loans"]
        volume_scale = 1.0
        for index in range(1, forecast_years + 1):
            period = anniversary_period(quote, index)
            driver_values = annual(source_values, index - 1)
            payout = driver_values.get("payout", payout)
            fcf_conversion = driver_values.get("fcf_conversion", fcf_conversion)
            requested_growth = driver_values["asset_growth"]
            trend_growth = min(requested_growth, 0.0) if operating["declining"] else requested_growth
            constraint = constrain_growth(capital, trend_growth, payout)
            constraint.update(before_nim_growth=requested_growth, nim_consecutive_decline=operating["declining"])
            asset_growth = constraint["effective_growth"]
            if asset_growth <= -1.0:
                raise ValueError("bank asset_growth must be greater than -100%")
            nim = driver_values["nim"]
            credit_cost = driver_values["credit_cost"]
            volume_scale *= 1.0 + asset_growth
            scale = volume_scale
            revenue = revenue0 * (nim / nim0) * scale
            # Remove the embedded baseline loss before applying the scenario loss.
            # Both are group credit-loss proxies, not loan-only impairment.
            base_after_tax = net_income0 * (nim / nim0) * scale
            base_pretax = base_after_tax / (1.0 - TAX_RATE)
            average_loans = average_loans0 * scale
            embedded_loss_addback = cost0 * (nim / nim0) * average_loans
            scenario_credit_loss = credit_cost * average_loans
            incremental_credit_loss = (credit_cost - cost0 * (nim / nim0)) * average_loans
            pretax = base_pretax - incremental_credit_loss
            net_income = pretax * (1.0 - TAX_RATE)
            operating_path.append(dict(**period, nim=nim, credit_cost=credit_cost, asset_scale=scale, average_loans=average_loans,
                scaled_baseline_net_income=base_after_tax, embedded_loss_addback=embedded_loss_addback,
                scenario_credit_loss=scenario_credit_loss, incremental_credit_loss=incremental_credit_loss,
                tax_rate=TAX_RATE, net_income=net_income, payout=payout, capital_constraint=constraint))
            roe = net_income / equity if equity > 0 else None
            if not bridge:
                bridge = {
                    "capital_constraint": capital,
                    "ordinary_shares": share_receipt(history, panel),
                    "year": period["year"],
                    "nim": nim,
                    "nim_basis": operating["nim_basis"],
                    "credit_cost": credit_cost,
                    "credit_baseline": operating["baseline"],
                    "base_nim": nim0,
                    "reported_base_net_income_cny_mm": net_income0 / 1e6,
                    "embedded_loss_addback_cny_mm": embedded_loss_addback / 1e6,
                    "scenario_credit_loss_cny_mm": scenario_credit_loss / 1e6,
                    "asset_growth": asset_growth,
                    "roe": roe,
                    "equity_cny_mm": equity / 1e6,
                    "average_loans_cny_mm": average_loans / 1e6,
                    "base_net_income_cny_mm": base_after_tax / 1e6,
                    "base_pretax_profit_cny_mm": base_pretax / 1e6,
                    "incremental_credit_loss_cny_mm": incremental_credit_loss / 1e6,
                    "pretax_profit_cny_mm": pretax / 1e6,
                    "tax_cny_mm": pretax * TAX_RATE / 1e6,
                    "revenue_cny_mm": revenue / 1e6,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "fcff_cny_mm": net_income * fcf_conversion / 1e6,
                }
            rows.append(
                ProjectionYear(
                    year=period["year"],
                    revenue=revenue,
                    net_income=net_income,
                    eps=net_income / shares,
                    dps=max(0.0, net_income * payout / shares),
                    bvps=(equity + net_income * (1.0 - payout)) / shares,
                    fcf=net_income * fcf_conversion,
                    shares=shares,
                    equity=equity + net_income * (1.0 - payout),
                )
            )
            equity += net_income * (1.0 - payout)
        warnings.append(
            "银行链为简化代理，不是完整银行经营链：以历史净利润（已含信用成本与税）为基线，"
            "按 NIM 与规模缩放后，加回其中同比例缩放的基期信用减值，再扣情景信用减值，避免重复扣除。"
            "贷款使用基期期初期末平均余额×累计规模；集团信用减值仍是代理，未分离非贷款减值、核销及回收。"
            f"增量税率沿用研究假设{TAX_RATE:.0%}（非逐行有效税率；亏损税盾亦为假设），最后统一计税；允许亏损。"
        )

    elif profile in ("nuclear", "nuclear_platform"):
        units = _nuclear_units(panel)
        if not units:
            raise ValueError("nuclear model needs unit-level capacity/tariff")
        def gross_revenue(unit, year, utilization, tariff):
            # CFO/debt are consolidated. Ownership is applied once to cash at
            # the financing bridge, not once per plant and a second time there.
            return _nuclear_unit_revenue({**unit, "ownership_pct": 100 if unit.get("ownership_pct", 100) > 0 else 0}, year, utilization, tariff)
        financing_panel = deepcopy(panel)
        policy = financing_panel.setdefault("tier2", {}).setdefault("cashflow_policy", {})
        policy.update({k: driver_values[k] for k in ("loan_rate", "debt_fraction", "available_cash_fin") if k in driver_values})
        nuclear_cash = NuclearCashModel(history, units, financing_panel, gross_revenue)
        issued_shares = 0.0
        units = nuclear_cash.units
        transaction = (panel.get("tier2") or {}).get("transaction") or {}
        commitments = transaction.get("commitments_cny_bn") or {}
        target_margin = net_income0 / revenue0 if revenue0 else 0.0
        if profile == "nuclear_platform" and commitments:
            first_commit = float(next(iter(commitments.values())))
            base_year = int(next(iter(commitments)))
            # Use the first commitment year to calibrate target economics.
            commitment_revenue = 0.0
            for unit in units:
                commitment_revenue += _nuclear_unit_revenue(
                    unit, base_year, 1.0, 1.0
                )
            if commitment_revenue > 0:
                # Commitments are in CNY 100m (亿元); revenue is CNY.
                target_margin = first_commit * 1e8 / commitment_revenue
        closing_date: date | None = None
        share_schedule: dict[str, Any] | None = None
        if profile == "nuclear_platform":
            share_schedule = _platform_share_schedule(transaction, shares, warnings)
            closing_date = share_schedule["closing_date"]
            if closing_date is None:
                warnings.append(
                    "交易桥缺少资产交割日，预测期内按全年并表处理；请补充 closing_date。"
                )
        for unit in units:
            warnings.extend(_nuclear_unit_notes(unit, latest.year + 1))
        quote = history.current_price_date
        anchor = balance_anchor(history)
        if anchor:
            equity = anchor["equity"]
        elapsed_rows = []
        share_shift = 0.0
        if share_schedule and anchor:
            count_at_anchor = share_schedule["pre_shares"]
            for listed, count in share_schedule["segments"]:
                if listed <= nuclear_cash.anchor_date:
                    count_at_anchor = count
            share_shift = anchor["shares"] - count_at_anchor
        first_year = (quote + timedelta(days=1)).year
        bridge_date = dict(valuation_date=quote.isoformat(), statement_date=nuclear_cash.anchor_date.isoformat(),
            source=anchor["source"] if anchor else "最新完整财年合并资产负债表", elapsed_periods=elapsed_rows)
        period_anchor = nuclear_cash.anchor_date
        if quote_opening:
            # A scenario starts with exactly the balances estimated using the frozen snapshot.
            bridge_date = deepcopy(quote_opening)
            period_anchor = quote
            nuclear_cash.debt = quote_opening["opening_debt"]
            nuclear_cash.new_loans = list(quote_opening["loan_schedule"])
            nuclear_cash.cash = quote_opening["opening_consolidated_cash"]
            reference_cash = anchor["cash"] if anchor else latest.cash
            if driver_values.get("available_cash_fin", reference_cash) != reference_cash:
                nuclear_cash.cash = driver_values["available_cash_fin"]
            equity = quote_opening["opening_equity"]
            scheduled_shares = anchor["shares"] if anchor else shares
            if share_schedule:
                scheduled_shares = share_schedule["pre_shares"] + share_shift
                for listed, count in share_schedule["segments"]:
                    if listed <= quote:
                        scheduled_shares = count + share_shift
            issued_shares = quote_opening["opening_shares"] - scheduled_shares
        for start, end, elapsed in nuclear_periods(period_anchor, quote, nuclear_cash.end_year):
            year = start.year
            driver_values = annual(source_values, max(0, year-first_year))
            active = max(start, closing_date) if closing_date else start
            # Commissioning is month-based. A month-only date acts from month start.
            consolidation = max(0,(end-active).days)/(date(year+1,1,1)-date(year,1,1)).days
            utilization_factor = driver_values["utilization_factor"]
            tariff_factor = driver_values["tariff_factor"]
            if elapsed:
                utilization_factor = tariff_factor = 1.0
            full_revenue = 0.0
            full_generation_twh = 0.0
            for unit in units:
                unit_revenue, unit_generation = _nuclear_unit_revenue_detail(
                    unit, year, utilization_factor, tariff_factor
                )
                weight = _unit_period_fraction(unit, year, active, end)
                full_revenue += unit_revenue * weight
                full_generation_twh += unit_generation * weight
            revenue = full_revenue
            net_income = revenue * target_margin
            maintenance_revenue = sum(gross_revenue(u, year, 1.0, 1.0)
                * _unit_period_fraction(u, year, active, end) for u in units)
            cash_revenue = maintenance_revenue * utilization_factor * tariff_factor
            if not elapsed and not rows:
                if not quote_opening:
                    bridge_date.update(loan_schedule=list(nuclear_cash.new_loans), opening_consolidated_cash=nuclear_cash.cash)
                bridge_date["forecast_opening_parent_cash"] = nuclear_cash.cash * nuclear_cash.parent_fraction
            equity_cash = nuclear_cash.year(year, cash_revenue, maintenance_revenue, consolidation, utilization_factor,
                issue_price=driver_values.get("issue_price_fin",history.current_price_fin),
                start=start, end=end, consolidated_from=active)
            generation_twh = full_generation_twh
            if not rows and not elapsed and elapsed_rows and shares:
                # Roll-forward gap issues are estimates. Replace the quoted share base
                # with reported current shares; only subsequent issues dilute the buyer.
                issued_shares += shares - elapsed_rows[-1]["closing_shares"]
            quote_shares = (anchor["shares"] if anchor else shares) + issued_shares
            if share_schedule:
                initial = share_schedule["pre_shares"]
                for listed, count in share_schedule["segments"]:
                    if listed < start:
                        initial = count
                quote_shares = initial + share_shift + issued_shares
            if share_schedule is not None:
                period_shares = _shares_for_year(
                    year,
                    share_schedule["pre_shares"],
                    share_schedule["segments"], start, end,
                ) + share_shift
            else:
                period_shares = anchor["shares"] if anchor else shares
            # EPS uses date-weighted disclosed tranches; year-end cash belongs
            # to all shares outstanding at distribution. Assumed gap issuance
            # is booked at year start (annual convention disclosed in report).
            end_shares = anchor["shares"] if anchor else shares
            if share_schedule is not None:
                end_shares = share_schedule["pre_shares"]
                for listing, count in share_schedule["segments"]:
                    if listing < end:
                        end_shares = count
                end_shares += share_shift
            issued_shares += nuclear_cash.rows[-1]["new_shares"]
            period_shares += issued_shares
            end_shares += issued_shares
            nuclear_cash.rows[-1]["closing_shares"] = end_shares
            nuclear_cash.rows[-1]["eps_weighted_shares"] = period_shares
            if not bridge and not elapsed:
                bridge = {
                    "year": year,
                    "capacity_mw": sum(unit["capacity_mw"] for unit in units),
                    "generation_twh": generation_twh,
                    "revenue_cny_mm": revenue / 1e6,
                    "net_margin": target_margin,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "equity_cash_cny_mm": equity_cash / 1e6,
                }
                if profile == "nuclear_platform":
                    bridge.update(
                        {
                            "purchase_shares_bn": transaction.get("purchase_shares_bn"),
                            "placement_shares_bn": transaction.get("placement_shares_bn"),
                            "post_deal_shares_bn": transaction.get("post_deal_shares_bn"),
                            "post_placement_shares_bn": transaction.get(
                                "post_placement_shares_bn"
                            ),
                            "current_shares_bn": transaction.get("current_shares_bn"),
                            "closing_date": transaction.get("closing_date"),
                            "purchase_listing_date": transaction.get(
                                "purchase_listing_date"
                            ),
                            "placement_listing_date": transaction.get(
                                "placement_listing_date"
                            ),
                            "consolidation_fraction": round(consolidation, 4),
                            "period_shares_bn": period_shares / 1e9,
                        }
                    )
            cash_row = nuclear_cash.rows[-1]
            cash_row["opening_equity"] = equity
            equity += net_income - equity_cash + cash_row["equity_raised"] + cash_row["placement_cash"]
            cash_row["closing_equity"] = equity
            if elapsed:
                elapsed_rows.append(nuclear_cash.rows.pop())
                continue
            if not rows and not quote_opening:
                bridge_date.update(opening_parent_cash=cash_row["opening_cash"], opening_debt=cash_row["opening_debt"],
                    opening_equity=cash_row["opening_equity"], opening_shares=quote_shares, disclosed_anchor=anchor)
            cash_row["discount_years"] = (year-first_year) + (
                date(first_year,12,31) - quote).days / (date(first_year+1,1,1)-date(first_year,1,1)).days
            rows.append(
                ProjectionYear(
                    year=year,
                    revenue=revenue,
                    net_income=net_income,
                    eps=net_income / period_shares,
                    dps=equity_cash / end_shares,
                    bvps=equity / end_shares,
                    fcf=equity_cash,
                    shares=end_shares,
                    equity=equity,
                )
            )
        warnings.append(
            "核电按现有项目表累计（归并项目不是逐台审计）；利用小时/电价为公司级或机组级披露，"
            "成本、折旧、利息尚未逐台拆分，净利率为校准代理。"
        )
        if profile == "nuclear_platform":
            warnings.append(
                "000958 股数按披露分段：购买资产发行前股本→购买资产股份上市日"
                f"（{share_schedule['purchase_listing_date']}）计入购买资产发行股份→"
                f"配套融资股份上市日（{share_schedule['placement_listing_date']}）计入配套股份；"
                "资产交割按交割日折算并表收入与利润，三个时点不再绑定同一交割月份。"
            )
            covered = sum(unit["capacity_mw"] for unit in units)
            if covered < 7500:
                warnings.append(
                    f"项目表覆盖 {covered:.0f} MW，低于披露的 7,500 MW；"
                    f"差额 {7500 - covered:.0f} MW 未进入当前机组模型。"
                )

        if not rows:
            raise ValueError("报价日后项目表已无剩余预测期")
        filing = anchor["filed"] if anchor else latest.filing_date or "未提供"
        bridge_date["basis_note"] = (
            f"余额来源为{bridge_date['source']}，报告期末 {bridge_date['statement_date']}，披露或修订日 {filing}。"
            f"按固定项目表及基准融资假设推算至报价日 {quote} 收盘，过渡期可分配现金假定已支付。"
            f"估算归母可用资金 {bridge_date['opening_parent_cash']/1e6:,.2f} 百万元，合并债务 "
            f"{bridge_date['opening_debt']/1e6:,.2f} 百万元，股数 {bridge_date['opening_shares']/1e6:,.2f} 百万股。"
        )
        if bridge_date["forecast_opening_parent_cash"] != bridge_date["opening_parent_cash"]:
            bridge_date["basis_note"] += f"手工调整后预测期初归母可用资金 {bridge_date['forecast_opening_parent_cash']/1e6:,.2f} 百万元。"
        bridge["quote_bridge"] = bridge_date
        bridge["valuation_date"] = quote.isoformat()
        warnings.append(f"报价日桥：从{nuclear_cash.anchor_date}账面余额按项目表推算至{quote}收盘。"
                        "过渡期采用基期利用小时和电价，有正可分配现金假设已付，未来仅折现报价日后的现金。"
                        "月份日期按月初，建设额按月均摊；短首期按剩余天数折现，过渡期余额是估计。")
        bridge["cash_flow_schedule"] = nuclear_cash.rows
        bridge["cashflow_policy"] = nuclear_cash.policy
        bridge["construction_inputs"] = nuclear_cash.disclosures
        from .nuclear import project_return
        bridge["project_returns"] = [{"id": unit.get("id"), **project_return(unit)} for unit in nuclear_cash.units]
        bridge["valuation_end_year"] = nuclear_cash.end_year
        warnings.extend(nuclear_cash.notes)
        warnings.append("融资缺口按情景发行价增发，不要求原股东补资；假设缺口当年年初融资，年末现金按期末股数分配。EPS仍按披露交易日期加权。")
    elif profile == "statement":
        rows, bridge, path_warnings = statement_path(
            history, source_values, assumptions, forecast_years, shares, balance
        )
        warnings.extend(path_warnings)
        driver_values = annual(source_values, forecast_years - 1)
        terminal_mode = "equity_reinvestment"


    if balance:
        timing_note = (f"自报价日 {quote} 收盘后逐个完整十二个月预测，假设每期末收到该期现金。"
                       f"历史经营数据只作全年水平参照；{balance['period_end']} 披露余额代理期初，"
                       "报告期末至报价日的余额变动未经重构。")
        bridge.update(valuation_date=quote.isoformat(), balance_reference_date=balance["period_end"],
                      cash_timing_basis=timing_note)
        warnings.append(timing_note)
    if operating_path:
        bridge["operating_path"] = operating_path
    bridge["parameter_path"] = [dict(year=row.year, **annual(source_values, i)) for i, row in enumerate(rows)]
    if not rows:
        raise ValueError("driver model produced no rows")
    if terminal_mode == "equity_reinvestment":
        g = float(driver_values.get("perpetual_growth", assumptions.scenario(scenario).get("perpetual_growth", PERPETUAL_GROWTH)))
        roe = driver_values["reinvestment_roe"]
        bridge["steady_retention"] = (g / roe if profile == "insurance" else max(g, 0) / (roe * (1 + g))) if roe > 0 and g > -1 else None
        bridge["steady_cash_per_share"] = steady_equity_cash(
            rows[-1], roe, g, financial=profile == "insurance"
        )
        warnings.append(
            f"终值假设 g={g:.2%}，再投资 ROE={roe:.2%}。稳态不再新增融资，"
            "要求盈利非负且 g≤ROE，剩余盈利全部可分配。实际分红由公司决定。"
        )
    if bridge:
        bridge = {
            key: value
            for key, value in bridge.items()
            if not str(key).startswith("terminal_")
        }
        bridge.update(
            {
                "perpetual_growth": float(
                    driver_values.get("perpetual_growth", assumptions.scenario(scenario).get("perpetual_growth", PERPETUAL_GROWTH))
                ),
            }
        )
    if profile in ("statement", "nuclear", "nuclear_platform"):
        funding_rows = bridge.get("annual_path") or bridge.get("cash_flow_schedule")
        bridge["funding_summary"] = dict(
            issue_price_fin=driver_values.get("issue_price_fin", history.current_price_fin),
            equity_raised=sum(r["equity_raised"] for r in funding_rows),
            new_shares=sum(r["new_shares"] for r in funding_rows),
            closing_shares=rows[-1].shares,
            end_year=rows[-1].year,
        )
        if bridge["funding_summary"]["issue_price_fin"] is not None:
            warnings.append(f"融资假设发行价={bridge['funding_summary']['issue_price_fin']:g}财报币/股（默认调用时所选证券现价，可覆盖；非估值反推价）。不同A/H报价作融资价时可能产生不同摊薄，应使用相同发行价比较业务价值。")
    from .cashflow import balance_net_debt
    if nuclear_cash is not None:
        bridge.pop("perpetual_growth", None)
        cash_flow_basis, net_debt, terminal_mode = "fcfe", balance_net_debt(history), "nuclear_lifecycle"
    elif profile == "statement":
        cash_flow_basis, net_debt = "fcfe", balance_net_debt(history)
    else:
        cash_flow_basis, net_debt, basis_warnings = resolve_cash_flow(history, profile)
        warnings.extend(basis_warnings)
    if terminal_mode == "exhaustible" and cash_flow_basis == "dps":
        # Tail and explicit flows must both be per-share dividends.
        reserve_tail_cash_flow = rows[-1].dps if reserve_tail_years > 0 else 0.0
    return Projection(
        scenario=scenario,
        label=driver.label,
        years=rows[:forecast_years],
        cash_flow_tail=rows[forecast_years:],
        assumptions=({**driver_values} if nuclear_cash is not None or profile in ("statement", "insurance") else
                     {**driver_values, "payout": payout, "fcf_conversion": fcf_conversion}),
        bridge=bridge,
        warnings=warnings,
        perpetual_growth=float(
            driver_values.get("perpetual_growth", assumptions.scenario(scenario).get("perpetual_growth", PERPETUAL_GROWTH))
        ),
        cash_flow_basis=cash_flow_basis,
        net_debt=net_debt,
        terminal_mode=terminal_mode,
        reserve_start_mmboe=reserve_start_mmboe,
        reserve_life_years=reserve_life_years,
        reserve_end_mmboe=reserve_end_mmboe,
        reserve_tail_years=reserve_tail_years,
        reserve_tail_cash_flow=reserve_tail_cash_flow,
    )


def _apply_overrides(
    scenarios: dict[str, DriverScenario],
    overrides: dict[str, float] | None,
) -> tuple[dict[str, DriverScenario], list[str]]:
    if not overrides:
        return scenarios, []
    applied: list[str] = []
    for raw_key, value in overrides.items():
        parts = raw_key.split(".")
        if len(parts) == 2:
            scenario_key, driver_key = parts
            targets = [scenario_key] if scenario_key in scenarios else []
        elif len(parts) == 1:
            driver_key = parts[0]
            targets = list(scenarios)
        else:
            raise ValueError(f"driver override expects [scenario.]key=value, got {raw_key!r}")
        if not targets:
            raise ValueError(f"unknown driver scenario in override {raw_key!r}")
        for scenario_key in targets:
            if driver_key not in scenarios[scenario_key].drivers:
                raise ValueError(
                    f"unknown driver {driver_key!r} for {scenario_key}; "
                    f"valid: {', '.join(scenarios[scenario_key].drivers)}"
                )
            scenarios[scenario_key].drivers[driver_key] = value if isinstance(value, list) else float(value)
            text = str(value) if isinstance(value, list) else f"{value:g}"
            applied.append(f"{scenario_key}.{driver_key}={text}")
    return scenarios, applied


def build_driver_model(
    history: CompanyHistory,
    panel: dict[str, Any],
    assumptions: Assumptions,
    forecast_years: int,
    overrides: dict[str, float] | None = None,
    project_overrides: dict | None = None,
) -> dict[str, Any] | None:
    requested_profile = panel["profile"]
    from .caveats import input_caveats
    cash_receipts = []
    if history.latest.cash is None and requested_profile == "statement" and "available_cash_fin" in (overrides or {}):
        cash = overrides["available_cash_fin"]
        if not isinstance(cash, (int, float)) or not math.isfinite(cash) or cash < 0:
            raise ValueError("可用现金假设必须是非负有限数值")
        cash_receipts = [c for c in input_caveats(history) if c["code"] == "A03"]
        for c in cash_receipts:
            c.update(action="assume_cash", status="assumed", severity="warning", replacement_input=cash,
                     reason="现金余额缺失；用户显式传入替代假设",
                     user_text=f"用户显式假设可用现金为 {cash}，据此计算股权价值；不是已核实现金或净债务。",
                     source="用户输入（假设）", as_of=date.today().isoformat())
        history = deepcopy(history)
        history.latest.cash = cash
    from .providers.debt import debt_used_by_model
    debt_used = debt_used_by_model(panel=panel, project_overrides=project_overrides)
    refusals = [c for c in input_caveats(history, debt_used) if c["action"] == "pause_valuation"]
    if refusals:
        return dict(profile=requested_profile, status="unavailable", scenarios={}, debt_used_by_model=debt_used,
                    reason=" ".join(c["user_text"] for c in refusals), caveats=refusals)
    from . import tech_cycle
    if tech_cycle.applies(history.company, panel):
        from .cashflow import balance_net_debt
        model = tech_cycle.build(history, tech_cycle.HORIZON, overrides,lookback=panel.get('tech_calibration_window',3))
        from .tech_usability import choose
        model = choose(history,panel,assumptions,forecast_years,overrides,model)
        for projection in model.get("projections", {}).values():
            projection.net_debt = balance_net_debt(history)
        return model
    if requested_profile == "baijiu" and panel.get("tier2", {}).get("unit_sales_facts") and not panel.get("research_profile"):
        requested_profile = "unit_sales"
    if requested_profile == "insurance" and "insurance_disclosures" in panel.get("tier2", {}) and not panel.get("research_profile"):
        requested_profile = "insurance_sotp"
    if requested_profile == "bank":
        from .bank_capital import capital_context, share_receipt
        from .bank_operating import operating_context
        capital = capital_context(history, panel)
        cash_receipts += [capital["caveat"], share_receipt(history, panel)] + operating_context(history, panel)["caveats"]
    profile = requested_profile if requested_profile in SUPPORTED else "statement"
    projections: dict[str, Projection] = {}
    projection_context = "输入与默认参数"
    try:
        timing_conflict = nuclear_timing_conflict(history, panel, project_overrides)
        if timing_conflict:
            raise ValueError(timing_conflict)
        scenarios = _scenario_dict(profile, panel, history, assumptions)
        if profile == "bank" and capital["status"] == "unavailable":
            raise ValueError(capital["caveat"]["user_text"])
        if not scenarios:
            return None
        if profile in ("statement", "nuclear", "nuclear_platform"):
            for item in scenarios.values():
                item.drivers["issue_price_fin"] = history.current_price_fin
                anchor = balance_anchor(history, require_debt=profile != "statement") if history.current_price_date else None
                item.drivers["available_cash_fin"] = anchor["cash"] if anchor else history.latest.cash
                if profile != "statement":
                    policy = {**references()["policy"], **(panel.get("tier2", {}).get("cashflow_policy") or {})}
                    item.drivers.update(loan_rate=policy["loan_rate"], debt_fraction=policy["debt_fraction"])
                item.assumptions["funding"] = "2026-11-14研究假设：可用现金后缺口增发，发行价默认现价；可按情景覆盖"
        for name, item in scenarios.items():
            assumption = assumptions.scenario(name)
            if profile == "oil_gas":
                basis, _, _ = resolve_cash_flow(history, profile)
                key = "fcf_conversion" if basis == "fcff" else "payout"
                item.drivers[key] = assumption[key]
                if oil_data := panel.get("tier2", {}).get("oil_disclosures"):
                    item.drivers.pop("payout", None)
                    item.drivers.update(reserve_replacement=0.0 if name == "low" else 1.0, finding_cost_cny_boe=replacement_cost(oil_data),
                        fcf_conversion=(oil_data["cfo_mm"]-oil_data["cash_capex_mm"])/oil_data["group_profit_mm"])
                    guidance = oil_data["production_target"]
                    target = dict(zip(("low","base","high"),guidance["mmboe"]))[name]
                    first_year = (history.current_price_date+timedelta(days=1)).year
                    first = target/annual_capacity_reference(oil_data)-1 if first_year == guidance["year"] else 0
                    item.drivers["volume_growth"] = [first] + [0.]*(forecast_years-1)
                    if oil_data.get("segment_profit_mm"):
                        item.drivers.update(other_cash_scale=1., other_exit_years=0.)
                    item.assumptions.update(volume="2026全年公司产量目标扣除报价日已产；后期使用九个月日均年化产能，属于研究假设",reserve_replacement="低情景开发存量；基准及高情景假设显式期等量补库并支付预算，窗口后停止。实际增储有失败风险",
                        finding_cost_cny_boe="最近期勘探现金预算代理除实际产量，非已证实的新增桶成本",
                        fcf_conversion="同一季度集团经营现金减购建支出/集团净利润")
            if profile == "bank":
                item.drivers["payout"] = assumption["payout"]
            if profile not in (*FINITE_MINES, "holding", "unit_sales", "insurance_sotp", "oil_gas", "nuclear", "nuclear_platform"):
                item.drivers["perpetual_growth"] = assumption.get("perpetual_growth", PERPETUAL_GROWTH)
            if profile == "statement":
                item.drivers["transition_years"] = assumptions.fixed.get("transition_years", 3)
                sales = panel.get("sales_path", {})
                if sales.get("status") == "ok":
                    item.drivers.update(deepcopy(sales["defaults"][name]))
                    item.assumptions.update(sales=sales["message"], reinvestment_roe=sales["policy"])
        quote_opening = None
        if profile in ("nuclear", "nuclear_platform") and (overrides or project_overrides):
            baseline = _project(history, profile, "base", scenarios["base"], assumptions, forecast_years, panel)
            quote_opening = baseline.bridge["quote_bridge"]
        project = partial(_project, quote_opening=quote_opening) if quote_opening else _project
        scenarios, applied_overrides = _apply_overrides(scenarios, overrides)
        if profile == "statement":
            for item in scenarios.values():
                for key, name in (("revenue_growth", "growth"), ("net_margin", "margin")):
                    item.assumptions[name] = ("逐年指定" if isinstance(item.drivers[key], list)
                                              else "按过渡期从起点向指定参数过渡")
        failures = []
        for scenario, driver in scenarios.items():
            projection_context = f"{scenario} 情景，参数={driver.drivers}"
            scenario_panel = deepcopy(panel)
            scenario_panel.setdefault("tier2", {}).update((project_overrides or {}).get(scenario, {}))
            try:
                projections[scenario] = project(
                    history, profile, scenario, driver, assumptions, forecast_years, scenario_panel,
                )
                if profile != "holding" and projections[scenario].cash_flow_basis != "fcff":
                    from .cashflow import balance_net_debt
                    projections[scenario].net_debt = balance_net_debt(history)
            except (ValueError, TypeError, KeyError, ZeroDivisionError) as error:
                if profile != "insurance_sotp":
                    raise
                failures.append(dict(scenario=scenario, inputs=driver.drivers,
                                     reason=f"{projection_context}：{type(error).__name__}: {error}"))
        if failures:
            return dict(profile=profile, profile_label=PROFILE_DRIVER_LABELS[profile], status="unavailable",
                        reason="；".join(f["reason"] for f in failures), failed_scenarios=failures, scenarios={})
    except (ValueError, TypeError, KeyError, ZeroDivisionError) as error:
        if profile == "bank":
            for receipt in cash_receipts:
                if receipt["code"] == "B01":
                    receipt.update(action="pause_valuation", status="unavailable", severity="error",
                                   reason=str(error), replacement_input=None,
                                   user_text=f"银行模型已暂停估价：{error}；未保留旧价格或改用其他模型。")
        return {
            "profile": profile,
            "debt_used_by_model": debt_used,
            "profile_label": PROFILE_DRIVER_LABELS.get(profile, profile),
            "status": "unavailable",
            "reason": (f"{projection_context}：{type(error).__name__}: {error}"
                       if profile == "insurance_sotp" else str(error)),
            "scenarios": {},
            "caveats": cash_receipts,
        }
    cross: dict[str, dict[str, Any]] = {}
    cross_skipped: list[str] = []
    for name, label, drivers, calibration in ([] if profile in FINITE_MINES or any(isinstance(v, list) for item in scenarios.values() for v in item.drivers.values()) else _cross_specs(profile, scenarios)):
        driver = DriverScenario(label, drivers, calibration)
        try:
            projection = project(
                history,
                profile,
                "base",
                driver,
                assumptions,
                forecast_years,
                panel,
            )
        except (ValueError, TypeError, KeyError, ZeroDivisionError) as error:
            # A failed auxiliary cross scenario must not take the whole report
            # down; only that scenario is dropped and reported.
            cross_skipped.append(f"交叉情景「{label}」计算失败，已跳过：{error}")
            continue
        if projection.cash_flow_basis != "fcff":
            from .cashflow import balance_net_debt
            projection.net_debt = balance_net_debt(history)
        cross[name] = {
            "label": label,
            "drivers": driver.drivers,
            "projection": projection,
        }
    metric_lengths = [
        len(metric.get("points") or [])
        for metric in (panel.get("tier2") or {}).get("metrics") or []
    ]
    if profile == "holding":
        lookback = sum(y.cfo is not None and y.investment_income_cash is not None for y in history.years)
    elif profile == "unit_sales":
        lookback = sum(str(y.year) in panel["tier2"]["unit_sales_facts"] and y.filing_date is not None
                       and y.filing_date <= history.current_price_date for y in history.years)
    else:
        lookback = min(len(history.years), max(metric_lengths) if metric_lengths else 0)
    return {
        "profile": profile,
        "project_overrides": project_overrides or {},
        "caveats": cash_receipts,
        "profile_label": PROFILE_DRIVER_LABELS.get(profile, profile),
        "status": "ok",
        "lookback_years": lookback,
        "overrides": applied_overrides,
        "history": _history_summary(profile, panel, history),
        "scenarios": {
            key: {
                "label": value.label,
                "drivers": value.drivers,
                "calibration": value.assumptions,
            }
            for key, value in scenarios.items()
        },
        "projections": projections,
        "cross": cross,
        "warnings": sorted(
            {warning for item in projections.values() for warning in item.warnings}
            | set(cross_skipped)
            | (
                {
                    f"请求 {len(history.years)} 年历史，但 Tier2 关键项只有 {lookback} 年；"
                    f"按 {lookback} 年校准。"
                }
                if lookback and len(history.years) > lookback
                else set()
            )
        ),
    }
