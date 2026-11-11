"""Sector models, seven-year projections and hurdle-rate price solver.

The economic identity is deliberately simple:

* Energy / consumer: revenue growth x normalized net margin -> net income;
  payout gives dividends; capex/working capital is captured by a normalized
  FCF conversion check; terminal value is an exit P/E on year-7 EPS.
* Financial: ROE x opening book value -> net income; retained earnings grow
  book value; terminal value is an exit P/B on year-7 BVPS.

Buybacks are modelled as a reduction in share count, which raises per-share
EPS/BVPS.  They are *not* added again as a cash flow, avoiding double counting.
"""

from __future__ import annotations

from statistics import median
from typing import Callable

from .config import Settings
from .diagnostics import growth_diagnostics
from .events import EventSet
from .models import (
    Assumptions,
    CompanyHistory,
    Projection,
    ProjectionYear,
    ValuationResult,
)
from .util import clip, median as median_or_none


def _share_change(history: CompanyHistory) -> float:
    changes: list[float] = []
    for previous, current in zip(history.years, history.years[1:]):
        if previous.shares and current.shares and previous.shares > 0:
            changes.append(current.shares / previous.shares - 1.0)
    if not changes:
        return 0.0
    return median(changes)


def _market_median(history: CompanyHistory, field: str) -> float | None:
    values = [
        getattr(point, field)
        for point in history.market.values()
        if getattr(point, field) is not None and getattr(point, field) > 0
    ]
    return median_or_none(values)


def derive_assumptions(
    history: CompanyHistory,
    settings: Settings,
    events: EventSet | None = None,
) -> Assumptions:
    company = history.company
    shares_change = _share_change(history)
    buyback = clip(-shares_change, -0.01, 0.03)
    if company.sector in ("energy", "consumer", "generic") and not history.series("revenue"):
        raise ValueError(
            "不适用：非金融模型需要收入数据；当前历史缺少 revenue，"
            "无法给出可解释的估值。"
        )
    diagnostics = growth_diagnostics(
        history,
        events,
        require_revenue=company.sector != "financial",
    )

    if company.sector in ("energy", "consumer", "generic"):
        raw_growth = history.cagr("revenue") or 0.0
        growth_cap = (
            0.10
            if company.sector == "consumer"
            else 0.06
            if company.sector == "energy"
            else 0.08
        )
        growth = clip(
            float(diagnostics.get("base_growth") or 0.0), -0.05, growth_cap
        )
        low_growth = clip(
            float(diagnostics.get("low_growth") or 0.0), -0.20, growth_cap
        )
        high_growth = clip(
            float(diagnostics.get("high_growth") or 0.0), growth, 0.15
        )
        margin_cap = (
            0.55
            if company.sector == "consumer"
            else 0.35
            if company.sector == "energy"
            else 0.45
        )
        margin = clip(
            float(
                diagnostics.get("normalized_margin")
                or median_or_none(history.series("net_margin"))
                or 0.08
            ),
            0.02,
            margin_cap,
        )
        conversion = clip(
            float(
                diagnostics.get("normalized_fcf_conversion")
                or median_or_none(history.series("fcf_conversion"))
                or 0.75
            ),
            0.35,
            1.30,
        )
        payout_series = [
            value for value in history.series("payout") if 0.0 <= value <= 1.5
        ]
        # Current capital-return policy matters more than a seven-year median,
        # especially after a deliberate dividend increase.
        payout = clip(
            median_or_none(payout_series[-3:]) or 0.45,
            0.15,
            0.90,
        )
        market_pe = _market_median(history, "pe")
        if company.sector == "energy":
            terminal_pe = clip(market_pe or 8.0, 6.0, 14.0)
            margin_delta, pe_delta = 0.02, 2.0
        elif company.sector == "consumer":
            terminal_pe = clip(market_pe or 20.0, 12.0, 26.0)
            margin_delta, pe_delta = 0.02, 3.0
        else:
            terminal_pe = clip(market_pe or 12.0, 6.0, 20.0)
            margin_delta, pe_delta = 0.015, 1.5
        if diagnostics.get("trend_break"):
            # Do not carry a high-growth multiple into a no-growth base.
            terminal_pe = max(5.0, terminal_pe - pe_delta * 0.75)
        # A terminal multiple must be consistent with the growth anchor.  This
        # is a coarse guardrail, not a precise fair-multiple model.
        if growth < 0.05:
            ceiling = (
                7.0 + growth * 100
                if company.sector == "energy"
                else 18.0 + growth * 100
                if company.sector == "consumer"
                else 12.0 + growth * 100
            )
            terminal_pe = min(terminal_pe, max(5.0, ceiling))

        base = {
            "revenue_growth": growth,
            "net_margin": margin,
            "fcf_conversion": conversion,
            "payout": payout,
            "terminal_pe": terminal_pe,
        }
        low = {
            "revenue_growth": low_growth,
            "net_margin": max(0.005, margin - margin_delta),
            "fcf_conversion": max(0.2, conversion - 0.10),
            "payout": max(0.10, payout - 0.10),
            "terminal_pe": max(4.0, terminal_pe - pe_delta),
        }
        high = {
            "revenue_growth": high_growth,
            "net_margin": margin + margin_delta,
            "fcf_conversion": conversion + 0.10,
            "payout": min(0.95, payout + 0.10),
            "terminal_pe": terminal_pe + pe_delta,
        }
        rationale = {
            "revenue_growth": (
                f"{diagnostics.get('rationale', '')} "
                f"基准 {growth * 100:.1f}%（悲观 {low_growth * 100:.1f}%，"
                f"乐观 {high_growth * 100:.1f}%）。7年首尾CAGR {raw_growth * 100:.1f}%，"
                "未直接外推。"
            ),
            "net_margin": (
                f"7年去极值净利率 {margin * 100:.1f}%，作为正常化利润率；"
                f"最新报告期 {float(diagnostics.get('latest_margin') or 0) * 100:.1f}%。"
            ),
            "fcf_conversion": (
                f"7年去极值(CFO-Capex)/净利润 {conversion * 100:.0f}%，"
                "用于检验分红可持续性"
            ),
            "payout": f"最近3年派息率中位数 {payout * 100:.0f}%（反映当前资本分配政策）",
            "terminal_pe": (
                f"7年历史PE中位数 {market_pe:.1f}x，"
                f"{'趋势断裂/低增长约束后取' if diagnostics.get('trend_break') or growth < 0.05 else '截断后取'} "
                f"{terminal_pe:.1f}x"
                if market_pe is not None
                else f"历史PE不足，按行业区间与增长一致性取 {terminal_pe:.1f}x"
            ),
        }
        return Assumptions(
            sector=company.sector,
            base=base,
            low=low,
            high=high,
            rationale=rationale,
            fixed={
                "buyback": buyback,
                "buyback_price_fin": history.current_price_fin,
                "forecast_years": float(settings.forecast_years),
            },
            diagnostics=diagnostics,
        )

    # Financials: ROE / BVPS framework.  Use the latest three years for ROE
    # (regulatory/rate regimes shift faster than a seven-year median) and the
    # company's actual payout policy.  Do not force a theoretical payout.
    recent_roe = history.series("roe")[-3:]
    roe = clip(
        sum(recent_roe) / len(recent_roe) if recent_roe else 0.09,
        0.03,
        0.20,
    )
    payout_series = [
        value for value in history.series("payout") if 0.0 <= value <= 1.5
    ]
    historical_payout = clip(
        median_or_none(payout_series[-3:]) or 0.40, 0.15, 0.85
    )
    payout = historical_payout
    market_pb = _market_median(history, "pb")
    sustainable_growth = roe * (1.0 - payout)
    justified_pb = (
        (roe - sustainable_growth) / (0.07 - sustainable_growth)
        if sustainable_growth < 0.07
        else None
    )
    terminal_pb = clip(
        market_pb if market_pb is not None else (justified_pb or 1.0),
        0.40,
        2.60,
    )
    base = {"roe": roe, "payout": payout, "terminal_pb": terminal_pb}
    low = {
        "roe": max(0.02, roe - 0.04),
        "payout": max(0.10, payout - 0.10),
        "terminal_pb": max(0.30, terminal_pb - 0.30),
    }
    high = {
        "roe": min(0.24, roe + 0.02),
        "payout": min(0.90, payout + 0.10),
        "terminal_pb": terminal_pb + 0.20,
    }
    rationale = {
        "roe": f"最近3年ROE均值 {roe * 100:.1f}%，作为正常化ROE（比7年中位数更贴近当前监管/利率环境）",
        "payout": f"最近3年派息率中位数 {payout * 100:.0f}%，保留公司当前资本分配政策",
        "terminal_pb": (
            f"7年PB中位数 {market_pb:.2f}x；" if market_pb is not None else "历史PB不足；"
        )
        + (
            f"Gordon隐含PB {justified_pb:.2f}x；"
            if justified_pb is not None
            else "长期增速≥7%，Gordon PB不适用；"
        )
        + f"取 {terminal_pb:.2f}x 作为周期中枢",
    }
    return Assumptions(
        sector="financial",
        base=base,
        low=low,
        high=high,
        rationale=rationale,
        fixed={
            "buyback": buyback,
            "buyback_price_fin": history.current_price_fin,
            "forecast_years": float(settings.forecast_years),
        },
        diagnostics=diagnostics,
    )


def _safe_shares(history: CompanyHistory) -> float:
    latest = history.latest
    if history.current_shares:
        return history.current_shares
    if latest.shares:
        return latest.shares
    if latest.net_income and latest.eps and latest.eps > 0:
        return latest.net_income / latest.eps
    raise ValueError("cannot derive share count")


_OVERRIDE_BOUNDS = {
    "revenue_growth": (-0.30, 0.40),
    "net_margin": (0.01, 0.60),
    "fcf_conversion": (0.10, 2.00),
    "payout": (0.05, 0.95),
    "terminal_pe": (3.0, 50.0),
    "roe": (0.00, 0.30),
    "terminal_pb": (0.20, 5.00),
    "buyback": (-0.05, 0.10),
}


def apply_overrides(
    assumptions: Assumptions, overrides: dict[str, float]
) -> Assumptions:
    """Apply user overrides to the base case and shift scenarios by the delta."""

    for key, value in overrides.items():
        if key not in assumptions.base and key not in assumptions.fixed:
            raise ValueError(
                f"unknown assumption {key!r}; choose from "
                f"{sorted(set(assumptions.base) | set(assumptions.fixed))}"
            )
        low_bound, high_bound = _OVERRIDE_BOUNDS.get(key, (-1e9, 1e9))
        value = clip(float(value), low_bound, high_bound)
        if key in assumptions.base:
            delta = value - assumptions.base[key]
            assumptions.base[key] = value
            if key in assumptions.low:
                assumptions.low[key] = clip(
                    assumptions.low[key] + delta, low_bound, high_bound
                )
            if key in assumptions.high:
                assumptions.high[key] = clip(
                    assumptions.high[key] + delta, low_bound, high_bound
                )
        else:
            assumptions.fixed[key] = value
        assumptions.rationale[key] = (
            assumptions.rationale.get(key, "") + f"（用户覆盖为 {value}）"
        )
    return assumptions


def project(
    history: CompanyHistory,
    assumptions: Assumptions,
    scenario: str,
    *,
    forecast_years: int | None = None,
    overrides: dict[str, float] | None = None,
) -> Projection:
    drivers = assumptions.scenario(scenario)
    if overrides:
        drivers.update(overrides)
    years = int(forecast_years or assumptions.fixed.get("forecast_years", 7))
    buyback = assumptions.fixed.get("buyback", 0.0)
    buyback_price = assumptions.fixed.get(
        "buyback_price_fin", history.current_price_fin
    )
    latest = history.latest
    shares0 = _safe_shares(history)
    warnings: list[str] = []
    rows: list[ProjectionYear] = []

    if assumptions.sector == "financial":
        bvps0 = latest.bvps or (latest.equity / shares0 if latest.equity else None)
        if not bvps0:
            raise ValueError("financial model requires BVPS or equity/shares")
        equity = bvps0 * shares0
        roe = drivers["roe"]
        payout = drivers["payout"]
        terminal_pb = drivers["terminal_pb"]
        if roe <= 0.02:
            warnings.append("正常化ROE低于2%，银行盈利能力假设偏弱")
        if payout > 0.9:
            warnings.append("派息率高于90%，资本留存可能不足")
        if terminal_pb > 2.5:
            warnings.append("终值PB高于2.5x，对长期ROE与风险溢价要求很高")
        book_growth = roe * (1.0 - payout)
        if book_growth > 0.07:
            warnings.append(
                f"ROE×(1-派息率)={book_growth * 100:.1f}%，高于名义GDP参考增速；"
                "若资本回报不能持续，需提高分红/回购或降低风险加权资产扩张"
            )
        if buyback >= 0.02:
            warnings.append("回购率假设较高，需确认资本充足率约束")

        for t in range(1, years + 1):
            net_income = equity * roe
            shares_previous = shares0 if t == 1 else rows[-1].shares
            shares = shares_previous
            buyback_cost = 0.0
            if buyback > 0:
                requested_shares = shares_previous * buyback
                requested_cost = requested_shares * buyback_price
                # A bank buyback must consume capital; cap annual cash use at
                # 5% of opening equity rather than creating free BVPS.
                capacity = max(0.0, equity * 0.05)
                if requested_cost > capacity:
                    requested_shares = capacity / buyback_price if buyback_price else 0.0
                    requested_cost = requested_shares * buyback_price
                    warnings.append(
                        f"FY{latest.year + t}: 回购受资本约束，实际回购 "
                        f"{requested_shares / shares_previous * 100:.1f}% 而非 "
                        f"{buyback * 100:.1f}%"
                    )
                shares = shares_previous - requested_shares
                buyback_cost = requested_cost
            elif buyback < 0:
                issued = shares_previous * (-buyback)
                shares = shares_previous + issued
                equity += issued * buyback_price
            equity = equity + net_income * (1.0 - payout) - buyback_cost
            eps = net_income / shares
            bvps = equity / shares
            dps = eps * payout
            rows.append(
                ProjectionYear(
                    year=latest.year + t,
                    revenue=None,
                    net_income=net_income,
                    eps=eps,
                    dps=dps,
                    bvps=bvps,
                    fcf=None,
                    shares=shares,
                    equity=equity,
                )
            )
        terminal_value = rows[-1].bvps * terminal_pb
        basis = "exit P/B × FY+{} BVPS".format(years)
    else:
        revenue0 = history.ttm_revenue or latest.revenue
        if not revenue0:
            raise ValueError("energy/consumer model requires revenue")
        growth = drivers["revenue_growth"]
        margin = drivers["net_margin"]
        conversion = drivers["fcf_conversion"]
        payout = drivers["payout"]
        terminal_pe = drivers["terminal_pe"]
        if margin <= 0:
            warnings.append("正常化净利率为负，模型不适用")
        if payout > conversion:
            warnings.append(
                f"派息率 {payout * 100:.0f}% 高于正常化FCF转化率 {conversion * 100:.0f}%；"
                "分红可能依赖存量现金或负债"
            )
        if terminal_pe <= 4:
            warnings.append("终值PE低于4x，已接近清算/极度悲观假设")

        equity = latest.equity or (latest.bvps * shares0 if latest.bvps else 0.0)
        cash = latest.cash or 0.0
        for t in range(1, years + 1):
            revenue = revenue0 * ((1.0 + growth) ** t)
            net_income = revenue * margin
            shares_previous = shares0 if t == 1 else rows[-1].shares
            shares = shares_previous
            fcf = net_income * conversion
            dividends = net_income * payout
            buyback_cost = 0.0
            if buyback > 0:
                requested_shares = shares_previous * buyback
                requested_cost = requested_shares * buyback_price
                capacity = max(0.0, cash + fcf - dividends)
                if requested_cost > capacity:
                    requested_shares = capacity / buyback_price if buyback_price else 0.0
                    requested_cost = requested_shares * buyback_price
                    warnings.append(
                        f"FY{latest.year + t}: 回购受现金约束，实际回购 "
                        f"{requested_shares / shares_previous * 100:.1f}% 而非 "
                        f"{buyback * 100:.1f}%"
                    )
                shares = shares_previous - requested_shares
                buyback_cost = requested_cost
            elif buyback < 0:
                issued = shares_previous * (-buyback)
                shares = shares_previous + issued
                equity += issued * buyback_price
                cash += issued * buyback_price
            cash = cash + fcf - dividends - buyback_cost
            eps = net_income / shares
            dps = eps * payout
            equity = equity + net_income * (1.0 - payout) - buyback_cost
            bvps = equity / shares if equity else None
            rows.append(
                ProjectionYear(
                    year=latest.year + t,
                    revenue=revenue,
                    net_income=net_income,
                    eps=eps,
                    dps=dps,
                    bvps=bvps,
                    fcf=fcf,
                    shares=shares,
                    equity=equity,
                )
            )
        terminal_value = rows[-1].eps * terminal_pe
        basis = "exit P/E × FY+{} EPS".format(years)

    return Projection(
        scenario=scenario,
        label={"low": "悲观", "base": "基准", "high": "乐观"}.get(scenario, scenario),
        years=rows,
        terminal_value=terminal_value,
        terminal_multiple=drivers.get("terminal_pb", drivers.get("terminal_pe", 0.0)),
        terminal_basis=basis,
        assumptions={
            **drivers,
            "buyback": buyback,
            "buyback_price_fin": buyback_price,
        },
        warnings=warnings,
    )


def price_for_hurdle(projection: Projection, hurdle: float) -> float:
    if hurdle <= -1:
        raise ValueError("hurdle must be greater than -100%")
    pv = 0.0
    for index, year in enumerate(projection.years, start=1):
        pv += (year.dps or 0.0) / ((1.0 + hurdle) ** index)
    pv += projection.terminal_value / ((1.0 + hurdle) ** len(projection.years))
    return pv


def solve_irr(price: float, projection: Projection) -> float | None:
    if price <= 0:
        return None

    def f(rate: float) -> float:
        return price_for_hurdle(projection, rate) - price

    low, high = -0.95, 1.50
    f_low, f_high = f(low), f(high)
    if f_low == 0:
        return low
    if f_high == 0:
        return high
    if f_low * f_high > 0:
        return None
    for _ in range(120):
        mid = (low + high) / 2.0
        value = f(mid)
        if abs(value) < 1e-10:
            return mid
        if f_low * value <= 0:
            high = mid
            f_high = value
        else:
            low = mid
            f_low = value
    return (low + high) / 2.0


def _solve_monotone(
    target: float,
    function: Callable[[float], float],
    low: float,
    high: float,
    *,
    tolerance: float = 1e-8,
) -> float | None:
    f_low = function(low) - target
    f_high = function(high) - target
    if f_low == 0:
        return low
    if f_high == 0:
        return high
    if f_low * f_high > 0:
        return None
    for _ in range(100):
        mid = (low + high) / 2.0
        value = function(mid) - target
        if abs(value) < tolerance or (high - low) < 1e-7:
            return mid
        if f_low * value <= 0:
            high = mid
            f_high = value
        else:
            low = mid
            f_low = value
    return (low + high) / 2.0


def evaluate(
    history: CompanyHistory,
    assumptions: Assumptions,
    settings: Settings,
    driver_model: dict[str, object] | None = None,
) -> dict[str, ValuationResult]:
    results: dict[str, ValuationResult] = {}
    current = history.current_price_fin
    fx_current = history.fx_current if history.fx_current and history.fx_current > 0 else 1.0
    driver_projections = (
        (driver_model or {}).get("projections")
        if (driver_model or {}).get("status") == "ok"
        else None
    )
    for scenario in ("low", "base", "high"):
        projection = (
            driver_projections.get(scenario)
            if driver_projections
            else None
        )
        if projection is None:
            projection = project(
                history,
                assumptions,
                scenario,
                forecast_years=settings.forecast_years,
            )
        hurdle_prices = {
            hurdle: price_for_hurdle(projection, hurdle)
            for hurdle in settings.hurdle_grid
        }
        irr = solve_irr(current, projection)
        implied_growth = None
        implied_multiple = None
        implied_roe = None
        if scenario == "base":
            if assumptions.sector == "financial":
                implied_roe = _solve_monotone(
                    current,
                    lambda roe: price_for_hurdle(
                        project(
                            history,
                            assumptions,
                            "base",
                            forecast_years=settings.forecast_years,
                            overrides={"roe": roe},
                        ),
                        settings.buy_hurdle,
                    ),
                    0.0,
                    0.30,
                )
            else:
                implied_growth = _solve_monotone(
                    current,
                    lambda growth: price_for_hurdle(
                        project(
                            history,
                            assumptions,
                            "base",
                            forecast_years=settings.forecast_years,
                            overrides={"revenue_growth": growth},
                        ),
                        settings.buy_hurdle,
                    ),
                    -0.25,
                    0.35,
                )
            multiple_key = "terminal_pb" if assumptions.sector == "financial" else "terminal_pe"
            multiple_low, multiple_high = (0.20, 5.0) if assumptions.sector == "financial" else (3.0, 50.0)
            implied_multiple = _solve_monotone(
                current,
                lambda multiple: price_for_hurdle(
                    project(
                        history,
                        assumptions,
                        "base",
                        forecast_years=settings.forecast_years,
                        overrides={multiple_key: multiple},
                    ),
                    settings.buy_hurdle,
                ),
                multiple_low,
                multiple_high,
            )

        hurdle_prices_quote = {
            hurdle: price / fx_current if fx_current else None
            for hurdle, price in hurdle_prices.items()
        }
        zone, distance, distance_kind = classify_price(
            current,
            hurdle_prices.get(settings.buy_hurdle, 0.0),
            hurdle_prices.get(settings.sell_hurdle, 0.0),
        )
        results[scenario] = ValuationResult(
            scenario=scenario,
            label=projection.label,
            projection=projection,
            hurdle_prices=hurdle_prices,
            current_irr=irr,
            current_price=history.current_price,
            current_price_fin=history.current_price_fin,
            implied_growth=implied_growth,
            implied_exit_multiple=implied_multiple,
            implied_roe=implied_roe,
            warnings=list(projection.warnings),
            price_currency=history.company.price_currency,
            financial_currency=history.company.financial_currency,
            fx_current=fx_current,
            hurdle_prices_quote={
                key: value for key, value in hurdle_prices_quote.items() if value is not None
            },
            buy_price_quote=hurdle_prices_quote.get(settings.buy_hurdle),
            sell_price_quote=hurdle_prices_quote.get(settings.sell_hurdle),
            sensitivity_price_quote=hurdle_prices_quote.get(settings.sensitivity_hurdle),
            zone=zone,
            distance=distance,
            distance_kind=distance_kind,
        )
    return results


def build_heatmap(
    history: CompanyHistory,
    assumptions: Assumptions,
    settings: Settings,
) -> dict[str, object]:
    """Seven-by-seven 7% hurdle price grid for the two key assumptions."""

    if assumptions.sector == "financial":
        x_key, y_key = "terminal_pb", "roe"
        x_label, y_label = "终值PB", "正常化ROE"
        base_x = assumptions.base["terminal_pb"]
        base_y = assumptions.base["roe"]
        x_values = [round(base_x + delta, 3) for delta in (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30)]
        y_values = [round(base_y + delta, 4) for delta in (-0.040, -0.0267, -0.0133, 0.0, 0.0133, 0.0267, 0.040)]
    else:
        x_key, y_key = "terminal_pe", "net_margin"
        x_label, y_label = "终值PE", "净利率"
        base_x = assumptions.base["terminal_pe"]
        base_y = assumptions.base["net_margin"]
        x_values = [round(base_x + delta, 2) for delta in (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)]
        y_values = [round(base_y + delta, 4) for delta in (-0.030, -0.020, -0.010, 0.0, 0.010, 0.020, 0.030)]

    values: list[list[float]] = []
    for y_value in y_values:
        row: list[float] = []
        for x_value in x_values:
            projection = project(
                history,
                assumptions,
                "base",
                forecast_years=settings.forecast_years,
                overrides={x_key: x_value, y_key: y_value},
            )
            row.append(round(price_for_hurdle(projection, settings.buy_hurdle), 2))
        values.append(row)

    # Keep the highlighted base cell exactly equal to the headline 7% price,
    # even when the axis label rounds 1.26x to 1.3x.
    base_price = price_for_hurdle(
        project(
            history,
            assumptions,
            "base",
            forecast_years=settings.forecast_years,
        ),
        settings.buy_hurdle,
    )
    values[3][3] = round(base_price, 2)

    return {
        "sector": assumptions.sector,
        "x_key": x_key,
        "x_label": x_label,
        "x_values": x_values,
        "y_key": y_key,
        "y_label": y_label,
        "y_values": y_values,
        "values": values,
        "base_x": round(base_x, 4),
        "base_y": round(base_y, 4),
        "current_price": round(history.current_price_fin, 2),
        "hurdle": settings.buy_hurdle,
        "unit": history.company.financial_currency,
    }


def sensitivity(
    history: CompanyHistory,
    assumptions: Assumptions,
    settings: Settings,
) -> list[dict[str, object]]:
    """One-at-a-time sensitivity of the base-case 7% hurdle price."""

    base = assumptions.base
    base_price = price_for_hurdle(
        project(history, assumptions, "base", forecast_years=settings.forecast_years),
        settings.buy_hurdle,
    )
    rows: list[dict[str, object]] = []
    if assumptions.sector == "financial":
        tests = [
            ("ROE", "roe", -0.01, "-1pp ROE"),
            ("ROE", "roe", 0.01, "+1pp ROE"),
            ("终值PB", "terminal_pb", -0.10, "-0.1x PB"),
            ("终值PB", "terminal_pb", 0.10, "+0.1x PB"),
        ]
    else:
        tests = [
            ("净利率", "net_margin", -0.01, "-1pp margin"),
            ("净利率", "net_margin", 0.01, "+1pp margin"),
            ("终值PE", "terminal_pe", -1.0, "-1x PE"),
            ("终值PE", "terminal_pe", 1.0, "+1x PE"),
        ]
    for label, key, delta, description in tests:
        override = {key: base[key] + delta}
        price = price_for_hurdle(
            project(
                history,
                assumptions,
                "base",
                forecast_years=settings.forecast_years,
                overrides=override,
            ),
            settings.buy_hurdle,
        )
        rows.append(
            {
                "driver": label,
                "change": description,
                "price": price,
                "price_quote": price / history.fx_current
                if history.fx_current
                else None,
                "delta": price / base_price - 1.0 if base_price else None,
            }
        )
    return rows


def classify_price(
    current_price: float,
    buy_price: float,
    sell_price: float,
) -> tuple[str, float | None, str]:
    """Return zone, positive distance and whether distance is drop/margin.

    All three prices must be in the same currency.  The caller is responsible
    for choosing quote or financial currency; this function never converts.
    """

    if not current_price or not buy_price:
        return "unknown", None, "unknown"
    if current_price <= buy_price:
        return "buy", 1.0 - current_price / buy_price, "margin"
    if current_price <= sell_price:
        return "hold", 1.0 - buy_price / current_price, "drop"
    return "sell", 1.0 - buy_price / current_price, "drop"


def price_discipline(
    current_price: float,
    buy_price: float,
    sell_price: float,
) -> tuple[str, float | None]:
    """Backward-compatible Chinese label wrapper around classify_price."""

    zone, distance, _ = classify_price(current_price, buy_price, sell_price)
    labels = {
        "buy": "满足7% hurdle（可买区）",
        "hold": "仅满足5% hurdle，不满足7%（持有/等待区）",
        "sell": "不满足5% hurdle（高估/卖出区）",
        "unknown": "—",
    }
    return labels.get(zone, "—"), distance
