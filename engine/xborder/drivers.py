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
from datetime import date
from statistics import median
from typing import Any

from .models import (
    PERPETUAL_BASIS,
    PERPETUAL_GROWTH,
    Assumptions,
    CompanyHistory,
    Projection,
    ProjectionYear,
)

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
# Bank balance-sheet proxy.  拨贷比 is a stock ratio (provision balance /
# loans), so a change in that stock only becomes a current-period credit-cost
# flow once it is multiplied by a loan book.  The loan book is not in the Tier2
# panel; listed Chinese banks run roughly seven times shareholders' equity in
# loans, so this single, explicit multiple is used instead of an unobservable
# balance sheet.  It is a proxy and is stated as such in the model warnings.
BANK_LOANS_TO_EQUITY = 7.0
# Drivers whose pessimistic scenario is the *higher* parameter value.  Their
# cross-scenario labels must follow the number, not the scenario nickname.
INVERSE_CROSS_DRIVERS = {"cost_factor", "provision_ratio", "cor"}
CROSS_LEVEL_LABEL = {"low": "低", "base": "中", "high": "高"}
CROSS_INVERSE_LEVEL = {"low": "high", "base": "base", "high": "low"}
CROSS_DIMENSIONS = {
    "coal": (("price_factor", "售价"), ("cost_factor", "成本"), ("volume_growth", "销量")),
    "oil_gas": (("price_factor", "油价"), ("cost_factor", "成本"), ("volume_growth", "产量")),
    "insurance": (("cor", "COR"), ("premium_growth", "保费增长"), ("investment_yield", "权益投资贡献率")),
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


def _year_fraction(year: int, start: date | None) -> float:
    """Fraction of ``year`` from ``start`` to year end (0..1, day-weighted)."""

    if start is None:
        return 1.0
    year_start = date(year, 1, 1)
    year_end = date(year + 1, 1, 1)
    if start <= year_start:
        return 1.0
    if start >= year_end:
        return 0.0
    return (year_end - start).days / (year_end - year_start).days


def _shares_for_year(
    year: int, pre_shares: float, segments: list[tuple[date, float]]
) -> float:
    """Day-weighted average share count for ``year``.

    ``segments`` are (start_date, shares_active_from_that_date) pairs, sorted;
    they let the purchase-issue and placement-issue listings arrive on separate
    dates instead of being collapsed into one closing month.
    """

    year_start = date(year, 1, 1)
    year_end = date(year + 1, 1, 1)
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


def _insurance_implied_yield(
    history: CompanyHistory, panel: dict[str, Any]
) -> float | None:
    """Pre-tax investment yield implied by the latest reported net income.

    Calibration is done entirely on a pre-tax basis: the underwriting result is
    ``premium × (1 - COR)`` in pre-tax terms, so the investment result must be
    ``net_income / (1 - tax) - underwriting``.  The previous version subtracted
    a pre-tax underwriting result from an after-tax net income and then applied
    tax again, which made a flat base case reproduce only 75% of itself.
    """
    cor0 = _latest(panel, "combined_ratio")
    latest = history.latest
    revenue0 = latest.revenue
    net_income0 = latest.net_income
    equity0 = latest.equity or (latest.bvps or 0.0) * (latest.shares or 0.0)
    if cor0 is None or revenue0 is None or net_income0 is None or equity0 <= 0:
        return None
    underwriting_pre_tax = revenue0 * (1.0 - cor0)
    investment_pre_tax = net_income0 / (1.0 - TAX_RATE) - underwriting_pre_tax
    return investment_pre_tax / equity0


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
        cor0 = float(cor_points[-1]["value"])
        cor_low, _, cor_high = _level_range(cor_points, 0.85, 1.15)
        premium_changes = _revenue_growth(history)
        premium_low = _clip(_quantile(premium_changes, 0.20), -0.10, 0.15)
        premium_high = _clip(_quantile(premium_changes, 0.80), -0.10, 0.15)
        implied_yield = _insurance_implied_yield(history, panel)
        base_yield = implied_yield if implied_yield is not None else 0.04
        # The base case is calibrated to the latest reported year (current COR,
        # flat premium, implied pre-tax investment yield) so its first forecast
        # year reproduces the base net income instead of moving it by a hidden
        # tax-rate step.  Low/high keep the historical P20/P80 band.
        return {
            "low": DriverScenario("悲观", {
                "cor": cor_high,
                "premium_growth": premium_low,
                "investment_yield": base_yield - 0.01,
            }, {"cor": "7年P80（更差）", "premium": "7年P20", "investment_yield": "权益隐含贡献率-1pp"}),
            "base": DriverScenario("基准", {
                "cor": cor0,
                "premium_growth": 0.0,
                "investment_yield": base_yield,
            }, {"cor": "最新实际值（校准基期）", "premium": "基期保费持平", "investment_yield": "基期权益隐含贡献率（税前反解）"}),
            "high": DriverScenario("乐观", {
                "cor": cor_low,
                "premium_growth": premium_high,
                "investment_yield": base_yield + 0.01,
            }, {"cor": "7年P20（更好）", "premium": "7年P80", "investment_yield": "权益隐含贡献率+1pp"}),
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
    # Terminal value is rebuilt inside price_for_hurdle as a Gordon perpetuity
    # of the final projected DPS.  No exit P/E or P/B is used.
    return 0.0, 0.0, PERPETUAL_BASIS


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
    terminal = 0.0
    final = years[-1]
    cash_final = final.fcf if projection.cash_flow_basis == "fcff" else final.dps
    growth = projection.perpetual_growth
    if cash_final and cash_final > 0 and rate > growth and growth > -1:
        terminal = cash_final * (1.0 + growth) / (rate - growth)
    start_year = years[0].year - 1
    points: list[dict[str, float | int]] = []
    for horizon in range(0, count + 1):
        present = 0.0
        for index in range(horizon, count):
            cash = (
                years[index].fcf
                if projection.cash_flow_basis == "fcff"
                else years[index].dps
            )
            present += (cash or 0.0) / ((1.0 + rate) ** (index + 1 - horizon))
        present += terminal / ((1.0 + rate) ** (count - horizon))
        if projection.cash_flow_basis == "fcff":
            shares = years[-1].shares
            present = (present - projection.net_debt) / shares if shares else 0.0
        points.append(
            {
                "horizon": horizon,
                "year": start_year + horizon,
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
        drivers = {
            key: levels[key][choice]
            for (key, _), choice in zip(dimensions, combo)
        }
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
        implied_yield = _insurance_implied_yield(history, panel)
        for index in range(1, forecast_years + 1):
            premium = premium0 * (1.0 + driver_values["premium_growth"]) ** index
            cor = driver_values["cor"]
            underwriting = premium * (1.0 - cor)
            # Both legs are pre-tax, and the scenario yield is used as entered:
            # the old max(implied, driver) made downside yield scenarios inert.
            investment = equity * driver_values["investment_yield"]
            net_income = (underwriting + investment) * (1.0 - TAX_RATE)
            if not bridge:
                bridge = {
                    "year": latest.year + index,
                    "premium_cny_mm": premium / 1e6,
                    "combined_ratio": cor,
                    "underwriting_profit_cny_mm": underwriting / 1e6,
                    "investment_income_cny_mm": investment / 1e6,
                    "investment_rate_on_equity": driver_values["investment_yield"],
                    "investment_base": "equity",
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
        implied_text = (
            f"基期税前反解的权益隐含投资贡献率 {implied_yield:.2%}；"
            if implied_yield is not None
            else ""
        )
        warnings.append(
            "保险链为简化代理：收入以“保费”为代理（历史总营收，未拆分承保/投资）；"
            "投资收益=期初股东权益×权益隐含投资贡献率（分母是股东权益，不是投资资产，"
            "不可直接填入公司披露的投资资产收益率）；不再与隐含值取高，可表达下行情景；"
            "承保与投资均为税前口径，合计后统一乘(1-25%)所得税；"
            + implied_text
            + "默认参数下首年还原基期净利润只能说明校准公式闭合，"
            "不能证明承保/投资拆分正确；投资资产未逐项建模。"
        )

    elif profile == "bank":
        nim0 = _latest(panel, "net_interest_margin")
        prov0 = _latest(panel, "provision_ratio") or 0.0
        if nim0 is None or nim0 <= 0:
            raise ValueError("bank model needs a positive NIM to scale earning assets")
        if equity0 <= 0:
            raise ValueError("bank model needs positive equity")
        loan_proxy0 = equity0 * BANK_LOANS_TO_EQUITY
        for index in range(1, forecast_years + 1):
            asset_growth = driver_values["asset_growth"]
            if asset_growth <= -1.0:
                raise ValueError("bank asset_growth must be greater than -100%")
            nim = driver_values["nim"]
            provision = driver_values["provision_ratio"]
            scale = (1.0 + asset_growth) ** index
            revenue = revenue0 * (nim / nim0) * scale
            # The historical net income is already after credit cost and tax.
            # Scale it with NIM and asset growth as an after-tax baseline,
            # convert to pre-tax, then subtract an explicit *extra* provision
            # stress for the provision-ratio excess over its base level.  This
            # is a labelled proxy, not a full bank operating chain, and the tax
            # treatment is consistent (pre-tax stress, then tax once).
            base_after_tax = net_income0 * (nim / nim0) * scale
            base_pretax = base_after_tax / (1.0 - TAX_RATE)
            loan_proxy = loan_proxy0 * scale
            extra_provision_pretax = max(0.0, provision - prov0) * loan_proxy
            pretax = base_pretax - extra_provision_pretax
            net_income = pretax * (1.0 - TAX_RATE)
            roe = net_income / equity if equity > 0 else None
            if not bridge:
                bridge = {
                    "year": latest.year + index,
                    "nim": nim,
                    "provision_ratio": provision,
                    "asset_growth": asset_growth,
                    "roe": roe,
                    "equity_cny_mm": equity / 1e6,
                    "loan_proxy_cny_mm": loan_proxy / 1e6,
                    "base_net_income_cny_mm": base_after_tax / 1e6,
                    "base_pretax_profit_cny_mm": base_pretax / 1e6,
                    "extra_provision_pretax_cny_mm": extra_provision_pretax / 1e6,
                    "pretax_profit_cny_mm": pretax / 1e6,
                    "tax_cny_mm": pretax * TAX_RATE / 1e6,
                    "revenue_cny_mm": revenue / 1e6,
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
            "按 NIM 与资产增速缩放，换算为税前；再按 (拨贷比−基期拨贷比)×贷款代理"
            f"（贷款代理=基期权益×{BANK_LOANS_TO_EQUITY:g}×资产增速累计，不含核销与回收）"
            "扣减税前'额外拨备压力'，最后统一计税。拨贷比高于基期时会持续计入额外压力，"
            "仅近似额外拨备冲击，未建贷款/存款/信用成本流量模型；允许亏损。"
        )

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
        for index in range(1, forecast_years + 1):
            year = latest.year + index
            utilization_factor = driver_values["utilization_factor"]
            tariff_factor = driver_values["tariff_factor"]
            full_revenue = 0.0
            full_generation_twh = 0.0
            for unit in units:
                unit_revenue, unit_generation = _nuclear_unit_revenue_detail(
                    unit, year, utilization_factor, tariff_factor
                )
                full_revenue += unit_revenue
                full_generation_twh += unit_generation
            consolidation = (
                _year_fraction(year, closing_date)
                if profile == "nuclear_platform"
                else 1.0
            )
            # Revenue/profit follow the asset-closing date; the share count
            # follows each issuance's own listing date (see share_schedule).
            revenue = full_revenue * consolidation
            net_income = full_revenue * target_margin * consolidation
            generation_twh = full_generation_twh * consolidation
            if share_schedule is not None:
                period_shares = _shares_for_year(
                    year,
                    share_schedule["pre_shares"],
                    share_schedule["segments"],
                )
            else:
                period_shares = shares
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
            rows.append(
                ProjectionYear(
                    year=year,
                    revenue=revenue,
                    net_income=net_income,
                    eps=net_income / period_shares,
                    dps=max(0.0, net_income * payout / period_shares),
                    bvps=(equity + net_income * (1.0 - payout)) / period_shares,
                    fcf=net_income * fcf_conversion,
                    shares=period_shares,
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
        bridge = {
            key: value
            for key, value in bridge.items()
            if not str(key).startswith("terminal_")
        }
        bridge.update(
            {
                "perpetual_growth": float(
                    assumptions.base.get("perpetual_growth", PERPETUAL_GROWTH)
                ),
            }
        )
    financial = profile in ("bank", "insurance")
    cash_flow_basis = "dps"
    net_debt = 0.0
    if not financial:
        debt = history.latest.debt
        cash = history.latest.cash or 0.0
        if debt is None:
            warnings.append(
                "有息负债不可得，无法把 FCFF 企业价值调整为股权价值；改用 DPS 永续"
            )
        else:
            cash_flow_basis = "fcff"
            net_debt = max(0.0, float(debt) - float(cash))
        if profile in ("nuclear", "nuclear_platform"):
            warnings.append(
                "核电项目资本开支使报告 FCFF 常为负；模型使用正常化 FCF 转化率，"
                "若扣净债务后股权价值为负则改用 DPS 永续，机组投产节奏仍需人工复核"
            )
        if cash_flow_basis == "fcff":
            final_fcf = rows[-1].fcf
            growth = float(assumptions.base.get("perpetual_growth", PERPETUAL_GROWTH))
            pv_fcff = sum(
                (row.fcf or 0.0) / (1.07**index)
                for index, row in enumerate(rows, start=1)
            )
            terminal_fcff = (
                final_fcf * (1.0 + growth) / (0.07 - growth)
                if final_fcf and final_fcf > 0 and 0.07 > growth
                else 0.0
            )
            equity_value = pv_fcff + terminal_fcff / (1.07 ** len(rows)) - net_debt
            if equity_value <= 0:
                cash_flow_basis = "dps"
                net_debt = 0.0
                warnings.append(
                    "FCFF 扣净债务后的股权价值为负（常见于核电项目资本开支/净债务异常），"
                    "改用 DPS 永续；需人工复核项目资本开支与净债务口径"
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
        perpetual_growth=float(
            assumptions.base.get("perpetual_growth", PERPETUAL_GROWTH)
        ),
        cash_flow_basis=cash_flow_basis,
        net_debt=net_debt,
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
    requested_profile = panel["profile"]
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
    cross_skipped: list[str] = []
    for name, label, drivers, calibration in _cross_specs(profile, scenarios):
        driver = DriverScenario(label, drivers, calibration)
        try:
            projection = _project(
                history,
                profile,
                "base",
                driver,
                assumptions,
                forecast_years,
                panel,
            )
        except (ValueError, KeyError, ZeroDivisionError) as error:
            # A failed auxiliary cross scenario must not take the whole report
            # down; only that scenario is dropped and reported.
            cross_skipped.append(f"交叉情景「{label}」计算失败，已跳过：{error}")
            continue
        cross[name] = {
            "label": label,
            "drivers": driver.drivers,
            "projection": projection,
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
