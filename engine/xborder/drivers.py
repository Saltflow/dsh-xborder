"""Business-driver earnings model for the five specialised profiles.

This is deliberately separate from the legacy generic/financial projections.
It does not treat the Tier2 panel as decoration: coal, oil, insurance, bank and
nuclear forecasts are built from their operating drivers, while generic P/E or
P/B is only a terminal cross-check.

The first version is intentionally conservative about data quality:

* scenario ranges come from the available 7/10-year history;
* missing drivers fall back to ``None`` and the caller uses the generic model;
* proxy volumes/assets are labelled in warnings;
* 000958 is excluded here because it needs a pre-listing transaction bridge.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

from .industry import profile_for
from .models import Assumptions, CompanyHistory, Projection, ProjectionYear

SUPPORTED = {"coal", "oil_gas", "insurance", "bank", "nuclear", "nuclear_platform"}
PROFILE_DRIVER_LABELS = {
    "coal": "煤炭业务驱动",
    "oil_gas": "油气业务驱动",
    "insurance": "保险业务驱动",
    "bank": "银行业务驱动",
    "nuclear": "核电业务驱动（机组投产）",
    "nuclear_platform": "核电平台（机组投产 + 交易桥）",
    "statement": "财务驱动代理（无行业 KPI）",
}
TAX_RATE = 0.25
NUCLEAR_TERMINAL_PE = {"low": 12.0, "base": 15.0, "high": 18.0}
CROSS_DIMENSIONS = {
    "coal": (("price_factor", "售价"), ("cost_factor", "成本"), ("volume_growth", "销量")),
    "oil_gas": (("price_factor", "油价"), ("cost_factor", "成本"), ("volume_growth", "产量")),
    "insurance": (("cor", "COR"), ("premium_growth", "保费增长"), ("investment_yield", "投资收益率")),
    "bank": (("nim", "NIM"), ("provision_ratio", "拨贷比"), ("asset_growth", "资产增速")),
    "nuclear": (("utilization_factor", "利用小时"), ("tariff_factor", "电价")),
    "nuclear_platform": (("utilization_factor", "利用小时"), ("tariff_factor", "电价")),
    "statement": (("revenue_growth", "收入增速"), ("net_margin", "净利率"), ("payout", "派息率")),
}
# CNOOC reports in CNY while oil prices are USD.  Keep this explicit instead
# of hiding a currency conversion inside a margin ratio.
USD_CNY = 7.10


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


def _growth_range(points: list[dict[str, Any]], low: float = -0.25, high: float = 0.25) -> tuple[float, float, float]:
    changes = _pct_changes(points)
    if not changes:
        return 0.0, 0.0, 0.0
    return (
        _clip(_quantile(changes, 0.20), low, high),
        _clip(median(changes), low, high),
        _clip(_quantile(changes, 0.80), low, high),
    )


def _level_range(points: list[dict[str, Any]], low: float, high: float) -> tuple[float, float, float]:
    values = [float(point["value"]) for point in points]
    if not values:
        return 0.0, 0.0, 0.0
    return (
        _clip(_quantile(values, 0.20), low, high),
        _clip(median(values), low, high),
        _clip(_quantile(values, 0.80), low, high),
    )


def _level_factors(points: list[dict[str, Any]]) -> tuple[float, float, float]:
    """Scenario levels relative to the latest actual, not compounded growth."""
    latest = float(points[-1]["value"]) if points else 0.0
    if latest <= 0:
        return 1.0, 1.0, 1.0
    low, base, high = _level_range(points, 0.01, 1e9)
    return low / latest, base / latest, high / latest


def _revenue_growth(history: CompanyHistory) -> list[float]:
    values = [year.revenue for year in history.years if year.revenue]
    return [
        (current / previous - 1.0)
        for previous, current in zip(values, values[1:])
        if previous
    ]


def _volume_proxy(history: CompanyHistory, price_points: list[dict[str, Any]]) -> tuple[float, float, float]:
    revenues = _revenue_growth(history)
    prices = _pct_changes(price_points)
    count = min(len(revenues), len(prices))
    if count < 2:
        return 0.0, 0.0, 0.0
    proxy = [revenues[-count + index] - prices[-count + index] for index in range(count)]
    return (
        _clip(_quantile(proxy, 0.20), -0.10, 0.10),
        _clip(median(proxy), -0.10, 0.10),
        _clip(_quantile(proxy, 0.80), -0.10, 0.10),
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
            "gross_margin": _range_summary(margins),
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
            "nim": "net_interest_margin",
            "provision_ratio": "provision_ratio",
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


def _nuclear_units(panel: dict[str, Any]) -> list[dict[str, Any]]:
    tier2 = panel.get("tier2") or {}
    raw_units = tier2.get("units") or tier2.get("projects") or []
    units = []
    for raw in raw_units:
        capacity = raw.get("capacity_mw")
        tariff = raw.get("tariff_cny_kwh")
        if capacity in (None, 0) or tariff in (None, 0):
            continue
        units.append(
            {
                "id": raw.get("id") or raw.get("unit"),
                "plant": raw.get("plant") or raw.get("project") or "",
                "unit": raw.get("unit") or raw.get("project") or "",
                "capacity_mw": float(capacity),
                "ownership_pct": float(raw.get("ownership_pct") or 100.0),
                "status": raw.get("status") or "operating",
                "commercial_date": str(raw.get("commercial_date") or "2019-01"),
                "tariff_cny_kwh": float(tariff),
                "utilization_hours": float(raw.get("utilization_hours") or 0.0),
            }
        )
    return units


def _statement_scenarios(history: CompanyHistory) -> dict[str, DriverScenario] | None:
    margins = [
        float(year.net_income) / float(year.revenue)
        for year in history.years
        if year.net_income is not None and year.revenue not in (None, 0)
    ]
    growth = _revenue_growth(history)
    payouts = [
        float(year.dps) / float(year.eps)
        for year in history.years
        if year.dps is not None and year.eps not in (None, 0)
    ]
    if not margins or not growth:
        return None
    margin_low = _quantile(margins, 0.20)
    margin_base = median(margins)
    margin_high = _quantile(margins, 0.80)
    growth_low = _quantile(growth, 0.20)
    growth_base = median(growth)
    growth_high = _quantile(growth, 0.80)
    payout_low = _quantile(payouts, 0.20) if payouts else 0.3
    payout_base = median(payouts) if payouts else 0.4
    payout_high = _quantile(payouts, 0.80) if payouts else 0.5
    return {
        "low": DriverScenario("悲观", {
            "revenue_growth": growth_low,
            "net_margin": margin_low,
            "payout": _clip(payout_low, 0.0, 0.9),
        }, {"growth": "7年P20", "margin": "7年P20", "payout": "7年P20"}),
        "base": DriverScenario("基准", {
            "revenue_growth": growth_base,
            "net_margin": margin_base,
            "payout": _clip(payout_base, 0.0, 0.9),
        }, {"growth": "7年中位数", "margin": "7年中位数", "payout": "7年中位数"}),
        "high": DriverScenario("乐观", {
            "revenue_growth": growth_high,
            "net_margin": margin_high,
            "payout": _clip(payout_high, 0.0, 0.9),
        }, {"growth": "7年P80", "margin": "7年P80", "payout": "7年P80"}),
    }


def _scenario_dict(
    profile: str,
    panel: dict[str, Any],
    history: CompanyHistory,
) -> dict[str, DriverScenario] | None:
    """Build low/base/high drivers from the available 7/10-year panel."""
    if profile == "coal":
        price_points = _points(panel, "comprehensive_price_cny_t")
        cost_points = _points(panel, "self_produced_cost_cny_t")
        if not price_points or not cost_points:
            return None
        price_low, price_base, price_high = _level_factors(price_points)
        cost_low, cost_base, cost_high = _level_factors(cost_points)
        volume_low, volume_base, volume_high = _volume_proxy(history, price_points)
        return {
            "low": DriverScenario("悲观", {
                "price_factor": price_low,
                "cost_factor": cost_high,
                "volume_growth": volume_low,
            }, {"price": "7年P20水平", "cost": "7年P80水平", "volume": "收入-价格代理"}),
            "base": DriverScenario("基准", {
                "price_factor": price_base,
                "cost_factor": cost_base,
                "volume_growth": volume_base,
            }, {"price": "7年中位数水平", "cost": "7年中位数水平", "volume": "收入-价格代理"}),
            "high": DriverScenario("乐观", {
                "price_factor": price_high,
                "cost_factor": cost_low,
                "volume_growth": volume_high,
            }, {"price": "7年P80水平", "cost": "7年P20水平", "volume": "收入-价格代理"}),
        }

    if profile == "oil_gas":
        price_points = _points(panel, "realized_oil_price_usd_bbl")
        cost_points = _points(panel, "lifting_cost_usd_boe")
        if not price_points or not cost_points:
            return None
        price_low, price_base, price_high = _level_factors(price_points)
        cost_low, cost_base, cost_high = _level_factors(cost_points)
        return {
            "low": DriverScenario("悲观", {
                "price_factor": price_low,
                "cost_factor": cost_high,
                "volume_growth": 0.0,
            }, {"price": "7年P20水平", "cost": "7年P80水平", "volume": "2025产量持平"}),
            "base": DriverScenario("基准", {
                "price_factor": price_base,
                "cost_factor": cost_base,
                "volume_growth": 0.02,
            }, {"price": "7年中位数水平", "cost": "7年中位数水平", "volume": "2026指引中点约+2%"}),
            "high": DriverScenario("乐观", {
                "price_factor": price_high,
                "cost_factor": cost_low,
                "volume_growth": 0.03,
            }, {"price": "7年P80水平", "cost": "7年P20水平", "volume": "2026指引上限约+3%"}),
        }

    if profile == "insurance":
        cor_points = _points(panel, "combined_ratio")
        if not cor_points:
            return None
        cor_low, cor_base, cor_high = _level_range(cor_points, 0.85, 1.15)
        premium_changes = _revenue_growth(history)
        premium_low = _clip(_quantile(premium_changes, 0.20), -0.10, 0.15)
        premium_base = _clip(median(premium_changes), -0.10, 0.15)
        premium_high = _clip(_quantile(premium_changes, 0.80), -0.10, 0.15)
        return {
            "low": DriverScenario("悲观", {
                "cor": cor_high,
                "premium_growth": premium_low,
                "investment_yield": 0.03,
            }, {"cor": "7年P80（更差）", "premium": "7年P20"}),
            "base": DriverScenario("基准", {
                "cor": cor_base,
                "premium_growth": premium_base,
                "investment_yield": 0.04,
            }, {"cor": "7年中位数", "premium": "7年中位数"}),
            "high": DriverScenario("乐观", {
                "cor": cor_low,
                "premium_growth": premium_high,
                "investment_yield": 0.05,
            }, {"cor": "7年P20（更好）", "premium": "7年P80"}),
        }

    if profile == "bank":
        nim_points = _points(panel, "net_interest_margin")
        provision_points = _points(panel, "provision_ratio")
        if not nim_points:
            return None
        nim_low, nim_base, nim_high = _level_range(nim_points, 0.005, 0.05)
        if provision_points:
            prov_low, prov_base, prov_high = _level_range(provision_points, 0.001, 0.10)
        else:
            prov_low = prov_base = prov_high = 0.0
        asset_changes = _revenue_growth(history)
        asset_low = _clip(_quantile(asset_changes, 0.20), -0.05, 0.15)
        asset_base = _clip(median(asset_changes), -0.05, 0.15)
        asset_high = _clip(_quantile(asset_changes, 0.80), -0.05, 0.15)
        return {
            "low": DriverScenario("悲观", {
                "nim": nim_low,
                "provision_ratio": prov_high,
                "asset_growth": asset_low,
            }, {"nim": "7年P20", "provision": "7年P80（更差）", "asset": "7年P20"}),
            "base": DriverScenario("基准", {
                "nim": nim_base,
                "provision_ratio": prov_base,
                "asset_growth": asset_base,
            }, {"nim": "7年中位数", "provision": "7年中位数", "asset": "7年中位数"}),
            "high": DriverScenario("乐观", {
                "nim": nim_high,
                "provision_ratio": prov_low,
                "asset_growth": asset_high,
            }, {"nim": "7年P80", "provision": "7年P20（更好）", "asset": "7年P80"}),
        }

    if profile in ("nuclear", "nuclear_platform"):
        util_points = _points(panel, "utilization_hours")
        tariff_points = _points(panel, "average_tariff")
        if util_points:
            util_low, util_base, util_high = _level_factors(util_points)
        else:
            util_low, util_base, util_high = 0.92, 1.0, 1.05
        if tariff_points:
            tariff_low, tariff_base, tariff_high = _level_factors(tariff_points)
        else:
            tariff_low, tariff_base, tariff_high = 0.97, 1.0, 1.03
        return {
            "low": DriverScenario("悲观", {
                "utilization_factor": util_low,
                "tariff_factor": tariff_low,
            }, {"utilization": "7年P20水平", "tariff": "7年P20水平"}),
            "base": DriverScenario("基准", {
                "utilization_factor": util_base,
                "tariff_factor": tariff_base,
            }, {"utilization": "7年中位数水平", "tariff": "7年中位数水平"}),
            "high": DriverScenario("乐观", {
                "utilization_factor": util_high,
                "tariff_factor": tariff_high,
            }, {"utilization": "7年P80水平", "tariff": "7年P80水平"}),
        }

    if profile == "statement":
        return _statement_scenarios(history)

    return None


def _terminal(
    profile: str,
    final: ProjectionYear,
    assumptions: Assumptions,
    scenario: str,
) -> tuple[float, float, str]:
    drivers = assumptions.scenario(scenario)
    if profile in ("bank", "insurance"):
        multiple = float(drivers.get("terminal_pb", 1.0))
        return (final.bvps or 0.0) * multiple, multiple, "exit P/B × final BVPS"
    if profile in ("nuclear", "nuclear_platform"):
        multiple = NUCLEAR_TERMINAL_PE.get(scenario, 15.0)
        return (final.eps or 0.0) * multiple, multiple, "exit P/E × final EPS (nuclear)"
    multiple = float(drivers.get("terminal_pe", 8.0))
    return (final.eps or 0.0) * multiple, multiple, "exit P/E × final EPS"


def dcf_path(projection: Projection, rate: float) -> list[dict[str, float | int]]:
    """Equity DCF value path: PV of remaining dividends + terminal value.

    At horizon 0 this is the 7% hurdle price; at the final horizon it is the
    terminal exit value.  The path is a true discounted cash-flow beam, not
    EPS × PE path.
    """
    years = projection.years
    count = len(years)
    if count == 0 or rate <= -1:
        return []
    start_year = years[0].year - 1
    points: list[dict[str, float | int]] = []
    for horizon in range(0, count + 1):
        present = 0.0
        for index in range(horizon, count):
            present += (years[index].dps or 0.0) / (
                (1.0 + rate) ** (index + 1 - horizon)
            )
        present += projection.terminal_value / ((1.0 + rate) ** (count - horizon))
        points.append(
            {
                "horizon": horizon,
                "year": start_year + horizon,
                "value": present,
            }
        )
    return points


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
    level_label = {"low": "低", "base": "中", "high": "高"}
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
            f"{text}{level_label[choice]}" for (_, text), choice in zip(dimensions, combo)
        )
        drivers = {
            key: levels[key][choice]
            for (key, _), choice in zip(dimensions, combo)
        }
        calibration = {
            text: f"交叉：{level_label[choice]}"
            for (_, text), choice in zip(dimensions, combo)
        }
        specs.append((name, label, drivers, calibration))
    return specs


def _nuclear_unit_months(unit: dict[str, Any], year: int) -> int:
    raw = str(unit.get("commercial_date") or "")
    if len(raw) < 7 or unit.get("status") == "operating":
        return 12
    try:
        cod_year = int(raw[:4])
        cod_month = int(raw[5:7])
    except ValueError:
        return 12
    if year < cod_year:
        return 0
    if year == cod_year:
        return max(0, 13 - cod_month)
    return 12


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
    ownership = float(unit.get("ownership_pct") or 100.0) / 100.0
    fraction = months / 12.0
    generation_twh = capacity * hours * fraction / 1e6
    revenue_cny = generation_twh * 1e9 * tariff * ownership
    return revenue_cny, generation_twh


def _nuclear_unit_revenue(
    unit: dict[str, Any],
    year: int,
    utilization_factor: float,
    tariff_factor: float,
) -> float:
    return _nuclear_unit_revenue_detail(
        unit, year, utilization_factor, tariff_factor
    )[0]


def _project(
    history: CompanyHistory,
    profile: str,
    scenario: str,
    driver: DriverScenario,
    assumptions: Assumptions,
    forecast_years: int,
    panel: dict[str, Any],
) -> Projection:
    latest = history.latest
    revenue0 = latest.revenue
    net_income0 = latest.net_income
    if revenue0 is None or net_income0 is None:
        raise ValueError("driver model needs revenue and net income")
    equity0 = latest.equity or (latest.bvps or 0.0) * (latest.shares or 0.0)
    shares = history.current_shares or latest.shares or 0.0
    if shares <= 0:
        raise ValueError("driver model needs shares")
    payout = float(assumptions.scenario(scenario).get("payout", 0.0))
    fcf_conversion = float(assumptions.scenario(scenario).get("fcf_conversion", 1.0))
    rows: list[ProjectionYear] = []
    equity = equity0
    warnings: list[str] = []
    bridge: dict[str, Any] = {}
    driver_values = driver.drivers

    # The branches are kept explicit for auditability.
    if profile == "coal":
        price0 = _latest(panel, "comprehensive_price_cny_t") or 0.0
        cost0 = _latest(panel, "self_produced_cost_cny_t") or 0.0
        if price0 <= 0 or cost0 <= 0:
            raise ValueError("coal model needs price and unit cost")
        base_spread = price0 - cost0
        if base_spread <= 0:
            raise ValueError("coal model needs positive price-cost spread")
        for index in range(1, forecast_years + 1):
            price = (
                price0
                * driver_values["price_factor"]
                * (1.02 ** max(0, index - 1))
            )
            cost = (
                cost0
                * driver_values["cost_factor"]
                * (1.02 ** max(0, index - 1))
            )
            revenue = (
                revenue0
                * (1.0 + driver_values["volume_growth"]) ** index
                * (price / price0)
            )
            margin_ratio = (price - cost) / base_spread
            net_income = net_income0 * (revenue / revenue0) * margin_ratio
            if not bridge:
                bridge = {
                    "year": latest.year + index,
                    "price_cny_t": price,
                    "unit_cost_cny_t": cost,
                    "revenue_cny_mm": revenue / 1e6,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "dividend_cny_mm": net_income * payout / 1e6,
                    "terminal_pe": float(
                        assumptions.scenario(scenario).get("terminal_pe", 0)
                    ),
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
        warnings.append("煤炭收入含电力/铁路等分部；销量用收入增长代理，毛利弹性按价差比缩放。")

    elif profile == "oil_gas":
        price0 = _latest(panel, "realized_oil_price_usd_bbl") or 0.0
        cost0 = _latest(panel, "lifting_cost_usd_boe") or 0.0
        production0 = _latest(panel, "net_production_mmboe") or 0.0
        if price0 <= 0 or cost0 <= 0 or price0 <= cost0 or production0 <= 0:
            raise ValueError("oil model needs price, cost and production")
        base_levy = special_levy_per_bbl(price0)
        base_gross_cny_mm = (
            production0 * (price0 - cost0 - base_levy) * USD_CNY
        )
        other_income_cny_mm = net_income0 / 1e6 - base_gross_cny_mm * (1.0 - TAX_RATE)
        bridge_year = None
        for index in range(1, forecast_years + 1):
            price = (
                price0
                * driver_values["price_factor"]
                * (1.02 ** max(0, index - 1))
            )
            cost = (
                cost0
                * driver_values["cost_factor"]
                * (1.02 ** max(0, index - 1))
            )
            production = production0 * (1.0 + driver_values["volume_growth"]) ** index
            levy = special_levy_per_bbl(price)
            gross_profit_usd_mm = production * (price - cost - levy)
            gross_profit_cny_mm = gross_profit_usd_mm * USD_CNY
            net_income_cny_mm = (
                gross_profit_cny_mm * (1.0 - TAX_RATE) + other_income_cny_mm
            )
            net_income = net_income_cny_mm * 1e6
            revenue = production * price * USD_CNY * 1e6
            if bridge_year is None:
                bridge_year = {
                    "year": latest.year + index,
                    "price_usd_bbl": price,
                    "lifting_cost_usd_boe": cost,
                    "production_mmboe": production,
                    "special_levy_per_bbl": levy,
                    "gross_profit_usd_mm": gross_profit_usd_mm,
                    "gross_profit_cny_mm": gross_profit_cny_mm,
                    "usd_cny": USD_CNY,
                    "net_income_cny_mm": net_income_cny_mm,
                    "payout": payout,
                    "dividend_cny_mm": net_income_cny_mm * payout,
                    "terminal_pe": float(assumptions.scenario(scenario).get("terminal_pe", 0)),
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
        warnings.append(
            "油气链：产量来自年报净产量；油价/成本为 7 年水平；"
            "特别收益金按 65 美元起征、5 级超额累进（含速算扣除数）计算；"
            f"USD/CNY 使用 {USD_CNY:.2f}，需手工复核。"
        )

    elif profile == "insurance":
        cor0 = _latest(panel, "combined_ratio")
        if cor0 is None:
            raise ValueError("insurance model needs COR")
        premium0 = revenue0
        underwriting0 = premium0 * (1.0 - cor0)
        investment0 = net_income0 - underwriting0
        investment_yield = (
            investment0 / equity0 if equity0 and investment0 else 0.04
        )
        for index in range(1, forecast_years + 1):
            premium = premium0 * (1.0 + driver_values["premium_growth"]) ** index
            cor = driver_values["cor"]
            underwriting = premium * (1.0 - cor)
            investment = equity * max(
                investment_yield, driver_values["investment_yield"]
            )
            net_income = (underwriting + investment) * (1.0 - TAX_RATE)
            if not bridge:
                bridge = {
                    "year": latest.year + index,
                    "premium_cny_mm": premium / 1e6,
                    "combined_ratio": cor,
                    "underwriting_profit_cny_mm": underwriting / 1e6,
                    "investment_income_cny_mm": investment / 1e6,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "dividend_cny_mm": net_income * payout / 1e6,
                    "terminal_pb": float(
                        assumptions.scenario(scenario).get("terminal_pb", 0)
                    ),
                }
            rows.append(
                ProjectionYear(
                    year=latest.year + index,
                    revenue=premium,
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
        warnings.append("投资资产未逐项建模；投资收益率用当前隐含值与情景值取较高者，属代理。")

    elif profile == "bank":
        nim0 = _latest(panel, "net_interest_margin")
        prov0 = _latest(panel, "provision_ratio") or 0.0
        if nim0 is None:
            raise ValueError("bank model needs NIM")
        roe0 = latest.roe or 0.12
        for index in range(1, forecast_years + 1):
            nim = driver_values["nim"]
            provision = driver_values["provision_ratio"]
            # A transparent ROE bridge: NIM and provision changes are the only
            # drivers; the coefficients are explicit, not hidden margin fudge.
            roe = roe0 + (nim - nim0) * 2.0 - (provision - prov0) * 1.0
            roe = _clip(roe, 0.02, 0.35)
            net_income = equity * roe
            if not bridge:
                bridge = {
                    "year": latest.year + index,
                    "nim": nim,
                    "provision_ratio": provision,
                    "roe": roe,
                    "equity_cny_mm": equity / 1e6,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "dividend_cny_mm": net_income * payout / 1e6,
                    "terminal_pb": float(
                        assumptions.scenario(scenario).get("terminal_pb", 0)
                    ),
                }
            rows.append(
                ProjectionYear(
                    year=latest.year + index,
                    revenue=revenue0 * (1.0 + driver_values["asset_growth"]) ** index,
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
        warnings.append("银行资产/贷款余额未直接进入预测；ROE 用 NIM/拨贷比桥接，属代理。")

    elif profile in ("nuclear", "nuclear_platform"):
        units = _nuclear_units(panel)
        if not units:
            raise ValueError("nuclear model needs unit-level capacity/tariff")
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
        closing_year = latest.year
        closing_month = 1
        if profile == "nuclear_platform":
            raw_close = str(transaction.get("closing_date") or "")
            if len(raw_close) >= 7:
                try:
                    closing_year = int(raw_close[:4])
                    closing_month = int(raw_close[5:7])
                except ValueError:
                    pass
        for index in range(1, forecast_years + 1):
            year = latest.year + index
            utilization_factor = driver_values["utilization_factor"]
            tariff_factor = driver_values["tariff_factor"]
            revenue = 0.0
            generation_twh = 0.0
            for unit in units:
                unit_revenue, unit_generation = _nuclear_unit_revenue_detail(
                    unit, year, utilization_factor, tariff_factor
                )
                revenue += unit_revenue
                generation_twh += unit_generation
            net_income = revenue * target_margin
            if profile == "nuclear_platform":
                if year < closing_year:
                    net_income = 0.0
                elif year == closing_year:
                    net_income *= max(0.0, (13 - closing_month) / 12.0)
                shares = (
                    float(transaction.get("current_shares_bn") or 0) * 1e9
                    or shares
                )
            if not bridge:
                bridge = {
                    "year": year,
                    "capacity_mw": sum(unit["capacity_mw"] for unit in units),
                    "generation_twh": generation_twh,
                    "revenue_cny_mm": revenue / 1e6,
                    "net_margin": target_margin,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "dividend_cny_mm": net_income * payout / 1e6,
                    "terminal_pe": NUCLEAR_TERMINAL_PE.get(scenario, 15.0),
                }
                if profile == "nuclear_platform":
                    bridge.update(
                        {
                            "purchase_shares_bn": transaction.get("purchase_shares_bn"),
                            "placement_shares_bn": transaction.get("placement_shares_bn"),
                            "post_deal_shares_bn": transaction.get("post_deal_shares_bn"),
                            "closing_date": transaction.get("closing_date"),
                        }
                    )
            rows.append(
                ProjectionYear(
                    year=year,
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
            "核电机组按项目表逐台累计；利用小时/电价为公司级或机组级披露，"
            "成本、折旧、利息尚未逐台拆分，净利率为校准代理。"
        )
        if profile == "nuclear_platform":
            warnings.append(
                "000958 使用交易后股本与交割月份；交割日、购买资产发行、配套融资"
                "是 EPS 的关键敏感项。"
            )
            covered = sum(unit["capacity_mw"] for unit in units)
            if covered < 7500:
                warnings.append(
                    f"项目表覆盖 {covered:.0f} MW，低于披露的 7,500 MW；"
                    f"差额 {7500 - covered:.0f} MW 未进入当前机组模型。"
                )

    elif profile == "statement":
        net_margin0 = net_income0 / revenue0
        if net_margin0 <= 0:
            raise ValueError("statement driver needs positive net margin")
        payout = float(driver_values.get("payout", payout))
        for index in range(1, forecast_years + 1):
            revenue = revenue0 * (1.0 + driver_values["revenue_growth"]) ** index
            net_margin = driver_values["net_margin"]
            net_income = revenue * net_margin
            if not bridge:
                bridge = {
                    "year": latest.year + index,
                    "revenue_cny_mm": revenue / 1e6,
                    "revenue_growth": driver_values["revenue_growth"],
                    "net_margin": net_margin,
                    "net_income_cny_mm": net_income / 1e6,
                    "payout": payout,
                    "dividend_cny_mm": net_income * payout / 1e6,
                    "terminal_pe": float(
                        assumptions.scenario(scenario).get("terminal_pe", 0)
                    ),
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
        warnings.append(
            "该行业暂无完整的 7 年业务 KPI；使用收入增速、净利率、派息率的"
            "财务驱动代理，不等同于量价/产能模型。"
        )


    if not rows:
        raise ValueError("driver model produced no rows")
    terminal_value, terminal_multiple, terminal_basis = _terminal(
        profile, rows[-1], assumptions, scenario
    )
    if bridge:
        bridge.update(
            {
                "terminal_eps": rows[-1].eps,
                "terminal_value_fin": terminal_value,
                "terminal_multiple": terminal_multiple,
            }
        )
    return Projection(
        scenario=scenario,
        label=driver.label,
        years=rows,
        terminal_value=terminal_value,
        terminal_multiple=terminal_multiple,
        terminal_basis=terminal_basis,
        assumptions={**driver_values, "payout": payout, "fcf_conversion": fcf_conversion},
        bridge=bridge,
        warnings=warnings,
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
            scenarios[scenario_key].drivers[driver_key] = float(value)
            applied.append(f"{scenario_key}.{driver_key}={float(value):g}")
    return scenarios, applied


def build_driver_model(
    history: CompanyHistory,
    panel: dict[str, Any],
    assumptions: Assumptions,
    forecast_years: int,
    overrides: dict[str, float] | None = None,
) -> dict[str, Any] | None:
    requested_profile = profile_for(history.company)
    profile = requested_profile if requested_profile in SUPPORTED else "statement"
    scenarios = _scenario_dict(profile, panel, history)
    if not scenarios:
        return None
    scenarios, applied_overrides = _apply_overrides(scenarios, overrides)
    projections: dict[str, Projection] = {}
    try:
        for scenario, driver in scenarios.items():
            projections[scenario] = _project(
                history,
                profile,
                scenario,
                driver,
                assumptions,
                forecast_years,
                panel,
            )
    except (ValueError, KeyError, ZeroDivisionError) as error:
        return {
            "profile": profile,
            "profile_label": PROFILE_DRIVER_LABELS.get(profile, profile),
            "status": "unavailable",
            "reason": str(error),
            "scenarios": {},
        }
    cross: dict[str, dict[str, Any]] = {}
    for name, label, drivers, calibration in _cross_specs(profile, scenarios):
        driver = DriverScenario(label, drivers, calibration)
        cross[name] = {
            "label": label,
            "drivers": driver.drivers,
            "projection": _project(
                history,
                profile,
                "base",
                driver,
                assumptions,
                forecast_years,
                panel,
            ),
        }
    metric_lengths = [
        len(metric.get("points") or [])
        for metric in (panel.get("tier2") or {}).get("metrics") or []
    ]
    lookback = min(len(history.years), max(metric_lengths) if metric_lengths else 0)
    return {
        "profile": profile,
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
