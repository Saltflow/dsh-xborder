"""Sector models, seven-year projections and hurdle-rate price solver.

The economic identity is deliberately simple:

* Energy / consumer: revenue growth x normalized net margin -> net income;
  payout gives dividends; capex/working capital is captured by a normalized
  FCF conversion check; terminal value is a Gordon perpetuity of final DPS.
* Financial: ROE x opening book value -> net income; retained earnings grow
  book value; terminal value is the same Gordon perpetuity of final DPS.

Buybacks are modelled as a reduction in share count, which raises per-share
EPS/BVPS.  They are *not* added again as a cash flow, avoiding double counting.
"""

from __future__ import annotations

from copy import deepcopy
from statistics import median
from typing import Callable

from .config import Settings
from .diagnostics import growth_diagnostics
from .drivers import build_driver_model
from .events import EventSet
from .models import (
    PERPETUAL_BASIS,
    PERPETUAL_GROWTH,
    SHARE_ANOMALY_MARKER,
    Assumptions,
    CompanyHistory,
    Projection,
    ProjectionYear,
    ValuationResult,
)
from .util import clip
from .util import median as median_or_none


def _share_change(history: CompanyHistory) -> float:
    changes: list[float] = []
    for previous, current in zip(history.years, history.years[1:]):
        flagged = any(
            SHARE_ANOMALY_MARKER in flag
            for flag in (*previous.flags, *current.flags)
        )
        if flagged:
            # Suspended: the original share field is preserved but unreliable.
            continue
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
        terminal_value = 0.0
        terminal_multiple = 0.0
        basis = PERPETUAL_BASIS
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
        terminal_value = 0.0
        terminal_multiple = 0.0
        basis = PERPETUAL_BASIS

    financial = history.company.sector == "financial"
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
        if cash_flow_basis == "fcff":
            final_fcf = rows[-1].fcf
            growth = float(drivers.get("perpetual_growth", PERPETUAL_GROWTH))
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
                    "FCFF 扣净债务后的股权价值为负，改用 DPS 永续；需人工复核净债务与资本开支"
                )
    return Projection(
        scenario=scenario,
        label={"low": "悲观", "base": "基准", "high": "乐观"}.get(scenario, scenario),
        years=rows,
        terminal_value=terminal_value,
        terminal_multiple=terminal_multiple,
        terminal_basis=basis,
        assumptions={
            **drivers,
            "buyback": buyback,
            "buyback_price_fin": buyback_price,
        },
        warnings=warnings,
        perpetual_growth=float(
            drivers.get("perpetual_growth", PERPETUAL_GROWTH)
        ),
        cash_flow_basis=cash_flow_basis,
        net_debt=net_debt,
    )


def perpetual_terminal_value(projection: Projection, hurdle: float) -> float | None:
    """Gordon terminal value of the final projected cash flow."""

    if not projection.years:
        return None
    final = projection.years[-1]
    cash = final.fcf if projection.cash_flow_basis == "fcff" else final.dps
    growth = projection.perpetual_growth
    if not cash or cash <= 0 or hurdle <= growth or growth <= -1:
        return None
    return cash * (1.0 + growth) / (hurdle - growth)


def price_for_hurdle(projection: Projection, hurdle: float) -> float:
    """Two-stage perpetual DCF on FCFF or DPS.

    FCFF mode values the enterprise, deducts net debt and divides by final
    shares.  DPS mode values equity directly.  There is no exit P/E or P/B.
    """

    if hurdle <= -1:
        raise ValueError("hurdle must be greater than -100%")
    years = projection.years
    if not years:
        return 0.0
    if projection.cash_flow_basis == "fcff":
        pv = sum(
            (year.fcf or 0.0) / ((1.0 + hurdle) ** index)
            for index, year in enumerate(years, start=1)
        )
        terminal = perpetual_terminal_value(projection, hurdle)
        if terminal is None:
            return 0.0
        pv += terminal / ((1.0 + hurdle) ** len(years))
        equity = pv - projection.net_debt
        shares = years[-1].shares
        return max(0.0, equity / shares) if shares else 0.0

    pv = sum(
        (year.dps or 0.0) / ((1.0 + hurdle) ** index)
        for index, year in enumerate(years, start=1)
    )
    terminal = perpetual_terminal_value(projection, hurdle)
    if terminal is None:
        return 0.0
    pv += terminal / ((1.0 + hurdle) ** len(years))
    return pv


def solve_irr(price: float, projection: Projection) -> float | None:
    if price <= 0:
        return None

    def f(rate: float) -> float:
        return price_for_hurdle(projection, rate) - price

    low, high = max(-0.95, projection.perpetual_growth + 1e-6), 1.50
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


# --- One projection chain ---------------------------------------------------
#
# The headline 7% price, the heatmap, the sensitivity table and the
# current-price-implied metrics must all be computed from the *same* projection
# chain.  When the specialised business-driver model is available it is that
# chain: rebuilding a driver projection for a scenario override needs the
# industry panel plus the same assumptions, which are passed explicitly below.
# The factory never falls back to the generic projection on its own; callers
# decide the basis (pipeline marks a failed driver model as unavailable).

_GROWTH_LIKE_DRIVERS: dict[str, str | None] = {
    "statement": "revenue_growth",
    "coal": "volume_growth",
    "oil_gas": "volume_growth",
    # The bank bridge currently does not give every asset-growth override a
    # meaningful price root; when the solve has no root the implied rate is
    # left empty instead of borrowing the generic model.
    "bank": "asset_growth",
    "insurance": "premium_growth",
    "nuclear": None,
    "nuclear_platform": None,
}

_GROWTH_DRIVER_BOUNDS: dict[str, tuple[float, float]] = {
    "statement": (-0.25, 0.35),
    "coal": (-0.20, 0.25),
    "oil_gas": (-0.20, 0.25),
    "bank": (-0.20, 0.25),
    "insurance": (-0.25, 0.30),
}

_GROWTH_DRIVER_LABELS: dict[str, str] = {
    "statement": "收入增速",
    "coal": "销量增速",
    "oil_gas": "产量增速",
    "bank": "资产增速",
    "insurance": "保费增速",
}

# drivers._terminal reads the generic assumptions dict for these profiles, so
# an assumptions override moves the same chain's terminal value without
# changing the drivers.py API.
_TERMINAL_ASSUMPTION_KEYS: dict[str, str | None] = {
    "statement": "terminal_pe",
    "coal": "terminal_pe",
    "oil_gas": "terminal_pe",
    "bank": "terminal_pb",
    "insurance": "terminal_pb",
    "nuclear": None,
    "nuclear_platform": None,
}

_TERMINAL_BOUNDS: dict[str, tuple[float, float]] = {
    "terminal_pe": (3.0, 50.0),
    "terminal_pb": (0.20, 5.0),
}

# x key, y key, x step, y step for the driver-chain heatmap / sensitivity.
_HEATMAP_AXES: dict[str, tuple[str, str, float, float]] = {
    "statement": ("net_margin", "revenue_growth", 0.01, 0.02),
    "coal": ("price_factor", "cost_factor", 0.05, 0.05),
    "oil_gas": ("price_factor", "cost_factor", 0.05, 0.05),
    "bank": ("nim", "provision_ratio", 0.002, 0.002),
    "insurance": ("investment_yield", "cor", 0.01, 0.01),
    "nuclear": ("tariff_factor", "utilization_factor", 0.05, 0.05),
    "nuclear_platform": ("tariff_factor", "utilization_factor", 0.05, 0.05),
}

_AXIS_LABELS: dict[str, str] = {
    "price_factor": "售价因子",
    "cost_factor": "成本因子",
    "volume_growth": "销量/产量增速",
    "net_margin": "净利率",
    "revenue_growth": "收入增速",
    "nim": "净息差（NIM）",
    "provision_ratio": "拨贷比",
    "investment_yield": "投资收益率",
    "cor": "综合成本率（COR）",
    "tariff_factor": "电价因子",
    "utilization_factor": "利用小时因子",
}

_AXIS_FLOORS: dict[str, float] = {
    "price_factor": 0.01,
    "cost_factor": 0.01,
    "utilization_factor": 0.01,
    "tariff_factor": 0.01,
    "provision_ratio": 0.0,
    "nim": 0.0,
    "cor": 0.0,
    "investment_yield": 0.0,
}


class _UnavailableProjection(Exception):
    """Raised internally when a same-chain projection cannot be rebuilt."""


class ProjectionChain:
    """Single projection factory for headline, heatmap, sensitivity and implies.

    ``driver_model`` is the primary chain when its status is ``ok``; the generic
    projection is only used when no driver model was requested at all (legacy
    callers).  A caller that explicitly passes an ``ok`` driver model always
    gets that chain, and a failed driver model never falls back silently.
    """

    def __init__(
        self,
        history: CompanyHistory,
        assumptions: Assumptions,
        settings: Settings,
        driver_model: dict[str, object] | None = None,
        industry_panel: dict[str, object] | None = None,
    ) -> None:
        self.history = history
        self.assumptions = assumptions
        for scenario in ("low", "base", "high"):
            self.assumptions.scenario(scenario).setdefault(
                "perpetual_growth", PERPETUAL_GROWTH
            )
        self.settings = settings
        self.driver_model: dict[str, object] = dict(driver_model or {})
        self.industry_panel = industry_panel
        projections = self.driver_model.get("projections")
        self.driver_active = (
            self.driver_model.get("status") == "ok"
            and isinstance(projections, dict)
            and bool(projections)
        )
        self.profile = (
            str(self.driver_model.get("profile") or "")
            if self.driver_active
            else None
        )
        self._projections: dict[str, Projection] = (
            projections if self.driver_active else {}
        )

    def base_drivers(self) -> dict[str, float]:
        scenarios = self.driver_model.get("scenarios") or {}
        base = (scenarios.get("base") or {}).get("drivers") or {}
        return {str(key): float(value) for key, value in base.items()}

    def projections(self) -> dict[str, Projection]:
        if self.driver_active:
            return self._projections
        return {
            scenario: project(
                self.history,
                self.assumptions,
                scenario,
                forecast_years=self.settings.forecast_years,
            )
            for scenario in ("low", "base", "high")
        }

    def projection(
        self,
        scenario: str = "base",
        *,
        driver_overrides: dict[str, float] | None = None,
        assumptions_overrides: dict[str, float] | None = None,
    ) -> Projection | None:
        if self.driver_active:
            if not driver_overrides and not assumptions_overrides:
                return self._projections.get(scenario)
            return self._rebuild_driver(
                scenario, driver_overrides, assumptions_overrides
            )
        return project(
            self.history,
            self.assumptions,
            scenario,
            forecast_years=self.settings.forecast_years,
            overrides=assumptions_overrides,
        )

    def hurdle_price(
        self,
        *,
        hurdle: float | None = None,
        scenario: str = "base",
        driver_overrides: dict[str, float] | None = None,
        assumptions_overrides: dict[str, float] | None = None,
    ) -> float | None:
        projection = self.projection(
            scenario,
            driver_overrides=driver_overrides,
            assumptions_overrides=assumptions_overrides,
        )
        if projection is None:
            return None
        rate = self.settings.buy_hurdle if hurdle is None else hurdle
        return price_for_hurdle(projection, rate)

    def _rebuild_driver(
        self,
        scenario: str,
        driver_overrides: dict[str, float] | None,
        assumptions_overrides: dict[str, float] | None,
    ) -> Projection | None:
        if self.industry_panel is None:
            return None
        chain_assumptions = self.assumptions
        if assumptions_overrides:
            chain_assumptions = deepcopy(self.assumptions)
            apply_overrides(chain_assumptions, assumptions_overrides)
        rebuilt = build_driver_model(
            self.history,
            self.industry_panel,
            chain_assumptions,
            self.settings.forecast_years,
            overrides=driver_overrides,
        )
        if not rebuilt or rebuilt.get("status") != "ok":
            return None
        return (rebuilt.get("projections") or {}).get(scenario)


def _axis_values(base: float, step: float, floor: float | None = None) -> list[float]:
    values: list[float] = []
    for offset in (-3, -2, -1, 0, 1, 2, 3):
        value = round(base + offset * step, 6)
        if floor is not None:
            value = max(floor, value)
        values.append(value)
    return values


def _solve_price(
    target: float,
    price_at: Callable[[float], float | None],
    low: float,
    high: float,
) -> float | None:
    """Solve a same-chain price target, returning None when unsolvable."""

    def guarded(value: float) -> float:
        price = price_at(value)
        if price is None:
            raise _UnavailableProjection
        return price

    try:
        return _solve_monotone(target, guarded, low, high)
    except (_UnavailableProjection, ValueError, KeyError, ZeroDivisionError):
        return None


def _implied_metrics(
    chain: ProjectionChain,
    current: float,
) -> tuple[float | None, float | None, float | None, list[str]]:
    """Current-price-implied growth/multiple/ROE on the chain's own model."""

    hurdle = chain.settings.buy_hurdle
    notes: list[str] = []
    if chain.driver_active:
        profile = chain.profile or ""
        growth_key = _GROWTH_LIKE_DRIVERS.get(profile)
        implied_growth: float | None = None
        if growth_key is None:
            notes.append(
                "隐含增长率：核电收入由机组投产、利用小时与电价驱动，"
                "无法用单一增长变量反解，已置空（未使用通用模型）。"
            )
        elif chain.industry_panel is None:
            notes.append(
                "隐含增长率：当前调用未提供行业 panel，无法在同一驱动链上反解，"
                "已置空（未使用通用模型）。"
            )
        else:
            bounds = _GROWTH_DRIVER_BOUNDS.get(profile, (-0.25, 0.35))
            implied_growth = _solve_price(
                current,
                lambda value: chain.hurdle_price(
                    hurdle=hurdle, driver_overrides={growth_key: value}
                ),
                bounds[0],
                bounds[1],
            )
            if implied_growth is None:
                notes.append(
                    "隐含增长率：同链驱动"
                    f"「{_GROWTH_DRIVER_LABELS.get(profile, growth_key)}」"
                    "无法在合理区间反解（该驱动不直接进入利润或超出区间），"
                    "已置空（未使用通用模型）。"
                )
        implied_multiple: float | None = None
        notes.append("隐含终值倍数：永续 DCF 无退出 PE/PB，不反解该字段。")
        implied_roe: float | None = None
        if profile in ("bank", "insurance"):
            notes.append(
                "隐含ROE：业务驱动模型由经营驱动（NIM/拨贷比/COR 等）生成 ROE，"
                "不反解单变量隐含ROE，已置空（未使用通用模型）。"
            )
        return implied_growth, implied_multiple, implied_roe, notes

    # Generic chain: legacy behaviour, kept for the direct valuation API.
    if chain.assumptions.sector == "financial":
        implied_roe = _solve_price(
            current,
            lambda roe: chain.hurdle_price(
                hurdle=hurdle, assumptions_overrides={"roe": roe}
            ),
            0.0,
            0.30,
        )
        implied_growth = None
        implied_multiple = None
    else:
        implied_growth = _solve_price(
            current,
            lambda growth: chain.hurdle_price(
                hurdle=hurdle, assumptions_overrides={"revenue_growth": growth}
            ),
            -0.25,
            0.35,
        )
        implied_roe = None
        implied_multiple = None
    if implied_multiple is None:
        notes.append("隐含终值倍数：永续 DCF 无退出 PE/PB，不反解该字段。")
    return implied_growth, implied_multiple, implied_roe, notes


def evaluate(
    history: CompanyHistory,
    assumptions: Assumptions,
    settings: Settings,
    driver_model: dict[str, object] | None = None,
    *,
    industry_panel: dict[str, object] | None = None,
) -> dict[str, ValuationResult]:
    """Value the company on one single projection chain.

    When ``driver_model`` is an ``ok`` business-driver model it is the primary
    and only chain; heatmap, sensitivity and the current-price-implied metrics
    use it too.  An explicitly supplied driver model whose status is not ``ok``
    yields an empty result instead of silently falling back to the generic
    projection.  Omitting ``driver_model`` keeps the legacy generic API.
    """
    if driver_model is not None and (driver_model or {}).get("status") != "ok":
        return {}
    chain = ProjectionChain(
        history, assumptions, settings, driver_model, industry_panel
    )
    projections = chain.projections()
    if not projections.get("base"):
        return {}
    results: dict[str, ValuationResult] = {}
    current = history.current_price_fin
    fx_current = history.fx_current if history.fx_current and history.fx_current > 0 else 1.0
    for scenario in ("low", "base", "high"):
        projection = projections.get(scenario)
        if projection is None:
            return {}
        hurdle_prices = {
            hurdle: price_for_hurdle(projection, hurdle)
            for hurdle in settings.hurdle_grid
        }
        irr = solve_irr(current, projection)
        implied_growth = None
        implied_multiple = None
        implied_roe = None
        warnings = list(projection.warnings)
        if scenario == "base":
            (
                implied_growth,
                implied_multiple,
                implied_roe,
                implied_notes,
            ) = _implied_metrics(chain, current)
            warnings.extend(implied_notes)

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
            warnings=warnings,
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


def _generic_heatmap(
    chain: ProjectionChain,
) -> dict[str, object] | None:
    """Legacy seven-by-seven grid on the generic projection chain."""

    assumptions = chain.assumptions
    settings = chain.settings
    if assumptions.sector == "financial":
        x_key, y_key = "perpetual_growth", "roe"
        x_label, y_label = "永续增长 g", "正常化ROE"
        base_x = assumptions.base.get("perpetual_growth", PERPETUAL_GROWTH)
        base_y = assumptions.base["roe"]
        x_values = [round(base_x + delta, 4) for delta in (-0.015, -0.010, -0.005, 0.0, 0.005, 0.010, 0.015)]
        y_values = [round(base_y + delta, 4) for delta in (-0.040, -0.0267, -0.0133, 0.0, 0.0133, 0.0267, 0.040)]
    else:
        x_key, y_key = "perpetual_growth", "net_margin"
        x_label, y_label = "永续增长 g", "净利率"
        base_x = assumptions.base.get("perpetual_growth", PERPETUAL_GROWTH)
        base_y = assumptions.base["net_margin"]
        x_values = [round(base_x + delta, 4) for delta in (-0.015, -0.010, -0.005, 0.0, 0.005, 0.010, 0.015)]
        y_values = [round(base_y + delta, 4) for delta in (-0.030, -0.020, -0.010, 0.0, 0.010, 0.020, 0.030)]

    values: list[list[float]] = []
    for y_value in y_values:
        row: list[float] = []
        for x_value in x_values:
            price = chain.hurdle_price(
                assumptions_overrides={x_key: x_value, y_key: y_value}
            )
            if price is None:
                return None
            row.append(price)
        values.append(row)

    # The highlighted base cell is the headline price of the *same* chain.
    base_price = chain.hurdle_price()
    if base_price is None:
        return None
    values[3][3] = base_price

    return {
        "sector": assumptions.sector,
        "chain": "generic",
        "profile": None,
        "x_key": x_key,
        "x_label": x_label,
        "x_kind": "multiple",
        "x_values": x_values,
        "y_key": y_key,
        "y_label": y_label,
        "y_kind": "pct",
        "y_values": y_values,
        "values": values,
        "base_x": round(base_x, 4),
        "base_y": round(base_y, 4),
        "base_price": base_price,
        "current_price": round(chain.history.current_price_fin, 2),
        "hurdle": settings.buy_hurdle,
        "unit": chain.history.company.financial_currency,
    }


def _driver_heatmap(
    chain: ProjectionChain, profile: str | None = None
) -> dict[str, object] | None:
    """Seven-by-seven grid rebuilt from the same business-driver chain."""

    profile = profile or chain.profile or ""
    axis = _HEATMAP_AXES.get(profile, _HEATMAP_AXES["statement"])
    x_key, y_key, x_step, y_step = axis
    base_drivers = chain.base_drivers()
    if x_key not in base_drivers or y_key not in base_drivers:
        return None
    base_x = base_drivers[x_key]
    base_y = base_drivers[y_key]
    x_values = _axis_values(base_x, x_step, _AXIS_FLOORS.get(x_key))
    y_values = _axis_values(base_y, y_step, _AXIS_FLOORS.get(y_key))

    values: list[list[float]] = []
    for y_value in y_values:
        row: list[float] = []
        for x_value in x_values:
            price = chain.hurdle_price(
                driver_overrides={x_key: x_value, y_key: y_value}
            )
            if price is None:
                return None
            row.append(price)
        values.append(row)

    # Strict single-chain contract: the centre cell is the headline 7% price.
    base_price = chain.hurdle_price()
    if base_price is None:
        return None
    values[3][3] = base_price

    return {
        "sector": chain.assumptions.sector,
        "chain": "driver",
        "profile": profile,
        "x_key": x_key,
        "x_label": _AXIS_LABELS.get(x_key, x_key),
        "x_kind": "pct",
        "x_values": x_values,
        "y_key": y_key,
        "y_label": _AXIS_LABELS.get(y_key, y_key),
        "y_kind": "pct",
        "y_values": y_values,
        "values": values,
        "base_x": round(base_x, 4),
        "base_y": round(base_y, 4),
        "base_price": base_price,
        "current_price": round(chain.history.current_price_fin, 2),
        "hurdle": chain.settings.buy_hurdle,
        "unit": chain.history.company.financial_currency,
    }


def build_heatmap(
    history: CompanyHistory,
    assumptions: Assumptions,
    settings: Settings,
    *,
    driver_model: dict[str, object] | None = None,
    industry_panel: dict[str, object] | None = None,
) -> dict[str, object]:
    """Seven-by-seven 7% hurdle price grid on the headline valuation chain."""

    chain = ProjectionChain(history, assumptions, settings, driver_model, industry_panel)
    if chain.driver_active:
        heatmap = _driver_heatmap(chain)
        if heatmap is not None:
            return heatmap
        # Do not mix chains: if the driver grid cannot be rebuilt, report empty.
        return {}
    heatmap = _generic_heatmap(chain)
    return heatmap or {}


def _sensitivity_row(
    history: CompanyHistory,
    label: str,
    change: str,
    price: float,
    base_price: float,
) -> dict[str, object]:
    return {
        "driver": label,
        "change": change,
        "price": price,
        "price_quote": price / history.fx_current
        if history.fx_current
        else None,
        "delta": price / base_price - 1.0 if base_price else None,
    }


def _generic_sensitivity_rows(
    chain: ProjectionChain, base_price: float
) -> list[dict[str, object]]:
    assumptions = chain.assumptions
    base = assumptions.base
    if assumptions.sector == "financial":
        tests = [
            ("ROE", "roe", -0.01, "-1pp ROE"),
            ("ROE", "roe", 0.01, "+1pp ROE"),
            ("永续增长 g", "perpetual_growth", -0.005, "-0.5pp g"),
            ("永续增长 g", "perpetual_growth", 0.005, "+0.5pp g"),
        ]
    else:
        tests = [
            ("净利率", "net_margin", -0.01, "-1pp margin"),
            ("净利率", "net_margin", 0.01, "+1pp margin"),
            ("永续增长 g", "perpetual_growth", -0.005, "-0.5pp g"),
            ("永续增长 g", "perpetual_growth", 0.005, "+0.5pp g"),
        ]
    rows: list[dict[str, object]] = []
    for label, key, delta, description in tests:
        price = chain.hurdle_price(
            assumptions_overrides={
                key: float(base.get(key, PERPETUAL_GROWTH)) + delta
            }
        )
        if price is None:
            continue
        rows.append(
            _sensitivity_row(chain.history, label, description, price, base_price)
        )
    return rows


def _driver_sensitivity_rows(
    chain: ProjectionChain, base_price: float
) -> list[dict[str, object]]:
    profile = chain.profile or ""
    axis = _HEATMAP_AXES.get(profile, _HEATMAP_AXES["statement"])
    x_key, y_key, x_step, y_step = axis
    base_drivers = chain.base_drivers()
    tests: list[tuple[str, str, float, str]] = []
    for key, step in ((x_key, x_step), (y_key, y_step)):
        if key not in base_drivers:
            continue
        label = _AXIS_LABELS.get(key, key)
        size = int(round(step * 100))
        tests.append((label, key, -step, f"-{size}pp {label}"))
        tests.append((label, key, step, f"+{size}pp {label}"))
    terminal_key = "perpetual_growth"
    if terminal_key in chain.assumptions.base:
        tests.append(("永续增长 g", terminal_key, -0.005, "-0.5pp g"))
        tests.append(("永续增长 g", terminal_key, 0.005, "+0.5pp g"))

    rows: list[dict[str, object]] = []
    for label, key, delta, description in tests:
        if key in base_drivers:
            price = chain.hurdle_price(
                driver_overrides={key: base_drivers[key] + delta}
            )
        else:
            price = chain.hurdle_price(
                assumptions_overrides={
                    key: float(chain.assumptions.base.get(key, PERPETUAL_GROWTH))
                    + delta
                }
            )
        if price is None:
            continue
        rows.append(
            _sensitivity_row(chain.history, label, description, price, base_price)
        )
    return rows


def sensitivity(
    history: CompanyHistory,
    assumptions: Assumptions,
    settings: Settings,
    *,
    driver_model: dict[str, object] | None = None,
    industry_panel: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    """One-at-a-time sensitivity of the base-case 7% hurdle price.

    The first row is the chain's base case, so the table baseline is provably
    the same price as the headline valuation; every later row moves one driver
    of that same chain.
    """

    chain = ProjectionChain(history, assumptions, settings, driver_model, industry_panel)
    base_price = chain.hurdle_price()
    if base_price is None:
        return []
    rows = [_sensitivity_row(history, "基准", "基准情形", base_price, base_price)]
    if chain.driver_active:
        rows.extend(_driver_sensitivity_rows(chain, base_price))
    else:
        rows.extend(_generic_sensitivity_rows(chain, base_price))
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
