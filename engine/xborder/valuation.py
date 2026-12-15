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
from dataclasses import replace
from math import isfinite
from statistics import median
from typing import Callable

from .cashflow import (
    cash_flow_value,
    discount_year,
    resolve_cash_flow,
    terminal_value_at_horizon,
    valuation_years,
)
from .config import Settings
from .diagnostics import growth_diagnostics
from .drivers import build_driver_model
from .events import EventSet
from .model_specs import LABELS, SPECS
from .models import (
    PERPETUAL_GROWTH,
    SHARE_ANOMALY_MARKER,
    Assumptions,
    CompanyHistory,
    Projection,
    ProjectionYear,
    ValuationResult,
)
from .paths import TRANSITION_YEARS
from .util import median as median_or_none

OVERLAPPING_PRICES = "买入门槛对应价格高于卖出门槛价格，买卖区间重叠。两档估值分别列示。"


def _first_available(*values: float | None) -> float:
    """Missing values may use a default; measured zero must survive."""
    return next(value for value in values if value is not None)


def _share_change(history: CompanyHistory) -> float | None:
    changes: list[float] = []
    for previous, current in zip(history.years, history.years[1:]):
        flagged = any(
            SHARE_ANOMALY_MARKER in flag
            for flag in (*previous.flags, *current.flags)
        )
        if flagged:
            # Suspended: the original share field is preserved but unreliable.
            continue
        if (current.year == previous.year + 1 and previous.shares and current.shares
                and isfinite(previous.shares) and isfinite(current.shares)
                and previous.shares > 0 and current.shares > 0):
            changes.append(current.shares / previous.shares - 1.0)
    if not changes:
        return None
    return median(changes)


def derive_assumptions(
    history: CompanyHistory,
    settings: Settings,
    events: EventSet | None = None,
) -> Assumptions:
    company = history.company
    from .industry import profile_for
    # Exchanges/brokers can be classified as financial by the provider while
    # using the existing statement proxy. Generate that proxy's inputs too.
    statement_financial = company.sector == "financial" and profile_for(company) not in ("bank", "insurance")
    growth_required = company.sector != "financial" or statement_financial
    assumption_sector = "generic" if statement_financial else company.sector
    shares_change = _share_change(history)
    buyback = -shares_change if shares_change is not None else None
    diagnostics = growth_diagnostics(
        history,
        events,
        require_revenue=growth_required,
    )

    from .caveats import input_caveats, share_change_caveat
    diagnostics["caveats"] = [*diagnostics.get("caveats", []), *input_caveats(history)]
    if any(c["code"] == "SEC_ROE_SCOPE" and c["action"] == "pause_valuation" for c in diagnostics["caveats"]):
        diagnostics["normalized_roe"] = None
        return Assumptions(sector=assumption_sector, base={}, low={}, high={}, diagnostics=diagnostics)
    diagnostics["share_change_observed"] = shares_change
    if shares_change is None:
        diagnostics["caveats"].append(share_change_caveat(history))

    if growth_required and diagnostics.get("base_growth") is None:
        from .caveats import growth_caveat
        diagnostics["caveats"].append(growth_caveat(history, diagnostics))
        return Assumptions(sector=assumption_sector, base={}, low={}, high={}, diagnostics=diagnostics)

    if growth_required:
        raw_growth = history.cagr("revenue")
        growth_reference = f"{raw_growth:.1%}" if raw_growth is not None else "缺失"
        growth = float(diagnostics["base_growth"])
        low_growth = float(diagnostics["low_growth"])
        high_growth = float(diagnostics["high_growth"])
        historical_margin = median_or_none(history.series("net_margin"))
        historical_conversion = median_or_none(history.series("fcf_conversion"))
        margin = _first_available(diagnostics.get("normalized_margin"), historical_margin, 0.08)
        conversion = _first_available(diagnostics.get("normalized_fcf_conversion"), historical_conversion, 0.75)
        payout_series = history.series("payout")
        # Current capital-return policy matters more than a seven-year median,
        # especially after a deliberate dividend increase.
        payout = _first_available(median_or_none(payout_series[-3:]), 0.45)
        margin_delta = 0.02 if company.sector in ("energy", "consumer") else 0.015
        base = {
            "revenue_growth": growth,
            "net_margin": margin,
            "fcf_conversion": conversion,
            "payout": payout,
        }
        low = {
            "revenue_growth": low_growth,
            "net_margin": margin - margin_delta,
            "fcf_conversion": conversion - 0.10,
            "payout": payout - 0.10,
        }
        high = {
            "revenue_growth": high_growth,
            "net_margin": margin + margin_delta,
            "fcf_conversion": conversion + 0.10,
            "payout": payout + 0.10,
        }
        rationale = {
            "revenue_growth": (
                f"{diagnostics.get('rationale', '')} "
                f"基准 {growth * 100:.1f}%（悲观 {low_growth * 100:.1f}%，"
                f"乐观 {high_growth * 100:.1f}%）。历史首尾CAGR {growth_reference}，"
                "未直接外推。"
            ),
            "net_margin": f"路径目标净利率 {margin:.1%}（历史不可比时采用当期口径）。",
            "fcf_conversion": (
                f"{len(history.years)}年去极值(CFO-Capex)/净利润 {conversion * 100:.0f}%，"
                "用于检验分红可持续性"
            ),
            "payout": f"最近3年派息率中位数 {payout * 100:.0f}%（反映当前资本分配政策）",
        }
        if diagnostics.get("normalized_margin") is None:
            rationale["net_margin"] = (f"历史净利率中位数 {margin:.1%}" if historical_margin is not None
                                       else f"缺少净利率资料，使用默认研究假设 {margin:.1%}")
        if diagnostics.get("normalized_fcf_conversion") is None:
            rationale["fcf_conversion"] = (f"历史现金转化率中位数 {conversion:.0%}" if historical_conversion is not None
                                           else f"缺少现金转化率资料，使用默认研究假设 {conversion:.0%}")
        if not payout_series:
            rationale["payout"] = f"缺少历史派息率，使用默认研究假设 {payout:.0%}"
        if history.source_notes.get("hk_statement_evidence"):
            # The statement proxy does not consume these ancillary ratios.
            # Do not expose invented defaults after rejecting unverified cashflow.
            for key, missing in (("fcf_conversion", not history.series("fcf_conversion")),
                                 ("payout", not payout_series)):
                if missing:
                    for scenario in (base, low, high):
                        scenario.pop(key, None)
                    rationale[key] = "原币现金流不可得，该指标不可得；财务代理不使用该指标，未补默认值"
        reinvestment_roe = diagnostics.get("normalized_roe")
        if reinvestment_roe is None and history.latest.equity:
            reinvestment_roe = history.latest.net_income / history.latest.equity
        for scenario in (base, low, high):
            scenario["reinvestment_roe"] = reinvestment_roe
            scenario["perpetual_growth"] = PERPETUAL_GROWTH
        rationale["perpetual_growth"] = "沿用2026-11-13插件策略的2.5%长期假设，可显式覆盖；非公司指引"
        return Assumptions(
            sector=assumption_sector,
            base=base,
            low=low,
            high=high,
            rationale=rationale,
            fixed={
                "transition_years": float(TRANSITION_YEARS),
                "buyback": buyback,
                "buyback_price_fin": history.current_price_fin,
                "buy_hurdle": settings.buy_hurdle,
                "forecast_years": float(settings.forecast_years),
            },
            diagnostics=diagnostics,
        )

    # Financials: ROE / BVPS framework.  Use the latest three years for ROE
    # (regulatory/rate regimes shift faster than a seven-year median) and the
    # company's actual payout policy.  Do not force a theoretical payout.
    recent_roe = history.series("roe")[-3:]
    roe = sum(recent_roe) / len(recent_roe) if recent_roe else 0.09
    payout_series = history.series("payout")
    payout = _first_available(median_or_none(payout_series[-3:]), 0.40)
    base = {"roe": roe, "payout": payout}
    low = {
        "roe": roe - 0.04,
        "payout": payout - 0.10,
    }
    high = {
        "roe": roe + 0.02,
        "payout": payout + 0.10,
    }
    rationale = {
        "roe": f"最近3年ROE均值 {roe * 100:.1f}%，作为正常化ROE（比{len(history.years)}年中位数更贴近当前监管/利率环境）",
        "payout": f"最近3年派息率中位数 {payout * 100:.0f}%，保留公司当前资本分配政策",
    }
    if not recent_roe:
        rationale["roe"] = f"缺少历史ROE，使用默认研究假设 {roe:.1%}"
    if not payout_series:
        rationale["payout"] = f"缺少历史派息率，使用默认研究假设 {payout:.0%}"
        from .industry import profile_for
        if profile_for(company) == "insurance" and history.source_notes.get("hk_statement_evidence"):
            for scenario in (base, low, high):
                scenario.pop("payout", None)
            rationale["payout"] = "缺少合格派息依据，H01 暂停估价；未使用默认40%或历史中位数替代缺项"
    elif history.source_notes.get("payout_bridge"):
        rationale["payout"] = (f"最近3个完整财年 A 股已实施税前DPS/H股原币基本EPS计算值的中位数 {payout:.2%}；"
                               "由合格序列校准，不是公司直接披露的payout；三表现金流仍缺失")
    for scenario in (base, low, high):
        scenario["perpetual_growth"] = PERPETUAL_GROWTH
    rationale["perpetual_growth"] = "沿用2026-11-13插件策略的2.5%长期假设，可显式覆盖；非公司指引"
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
    if history.valuation_shares:
        return history.valuation_shares
    raise ValueError("无可用股数，已暂停估价")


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
        value = float(value)
        if key in assumptions.base:
            delta = value - assumptions.base[key]
            assumptions.base[key] = value
            if key in assumptions.low:
                assumptions.low[key] = assumptions.low[key] + delta
            if key in assumptions.high:
                assumptions.high[key] = assumptions.high[key] + delta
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
    buyback = assumptions.fixed.get("buyback")
    if buyback is None:
        buyback = 0.0  # A05 explicit policy; the observation remains None.
    buyback_price = assumptions.fixed.get(
        "buyback_price_fin", history.current_price_fin
    )
    latest = history.latest
    shares0 = _safe_shares(history)
    warnings: list[str] = []
    rows: list[ProjectionYear] = []
    if assumptions.fixed.get("buyback") is None:
        from .caveats import share_change_caveat
        receipt = share_change_caveat(history)
        receipts = assumptions.diagnostics.setdefault("caveats", [])
        if receipt not in receipts:
            receipts.append(receipt)
        warnings.append(f"{receipt['user_text']} 来源：{receipt['source']}；日期：{receipt['as_of']}")

    if assumptions.sector == "financial":
        bvps0 = latest.bvps or (latest.equity / shares0 if latest.equity else None)
        if not bvps0:
            raise ValueError("financial model requires BVPS or equity/shares")
        equity = bvps0 * shares0
        roe = drivers["roe"]
        payout = drivers["payout"]
        if roe <= 0.02:
            warnings.append("正常化ROE低于2%，银行盈利能力假设偏弱")
        if payout > 0.9:
            warnings.append("派息率高于90%，资本留存可能不足")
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
    else:
        revenue0 = history.ttm_revenue or latest.revenue
        if not revenue0:
            raise ValueError("energy/consumer model requires revenue")
        growth = drivers["revenue_growth"]
        margin = drivers["net_margin"]
        conversion = drivers["fcf_conversion"]
        payout = drivers["payout"]
        if margin <= 0:
            warnings.append("正常化净利率为负，模型不适用")
        if payout > conversion:
            warnings.append(
                f"派息率 {payout * 100:.0f}% 高于正常化FCF转化率 {conversion * 100:.0f}%；"
                "分红可能依赖存量现金或负债"
            )

        equity = latest.equity or (latest.bvps * shares0 if latest.bvps else 0.0)
        if latest.cash is None:
            raise ValueError("缺少现金余额，已暂停股权估值")
        cash = latest.cash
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
    financial = assumptions.sector == "financial"
    cash_flow_basis, net_debt, basis_warnings = resolve_cash_flow(
        history, "bank" if financial else "statement"
    )
    warnings.extend(basis_warnings)
    return Projection(
        scenario=scenario,
        label={"low": "悲观", "base": "基准", "high": "乐观"}.get(scenario, scenario),
        years=rows,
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
    """Terminal value: Gordon for going concerns, finite reserve tail otherwise."""

    return terminal_value_at_horizon(projection, hurdle)


def price_for_hurdle(projection: Projection, hurdle: float) -> float | None:
    """Return raw model value; None means an inapplicable/incomplete DCF."""
    if not isfinite(hurdle) or hurdle <= -1:
        raise ValueError("hurdle must be finite and greater than -100%")
    years = valuation_years(projection)
    if not years:
        return None
    fcff = projection.cash_flow_basis == "fcff"
    if fcff and (projection.net_debt is None or not isfinite(projection.net_debt)):
        return None
    flows = [cash_flow_value(projection, year) for year in years]
    if any(flow is None or not isfinite(flow) for flow in flows):
        return None
    terminal = perpetual_terminal_value(projection, hurdle)
    if terminal is None or not isfinite(terminal):
        return None
    pv = sum(flow / ((1.0 + hurdle) ** discount_year(projection,index))
             for index, flow in enumerate(flows, start=1))
    pv += terminal / ((1.0 + hurdle) ** discount_year(projection,len(years)))
    if projection.bridge.get("profile") == "holding":
        pv += projection.bridge["opening_cash_per_share"]
    if fcff:
        shares = years[-1].shares
        if shares is None or not isfinite(shares) or shares <= 0:
            return None
        pv = (pv - projection.net_debt) / shares
    return pv if isfinite(pv) else None


def solve_irr(price: float | None, projection: Projection) -> float | None:
    if price is None or not isfinite(price) or price <= 0:
        return None
    if projection.terminal_mode == "coal_finite":
        coal = projection.bridge.get("coal_reserves") or {}
        if coal.get("noncoal_tail_mode") == "continue" and coal["rows"][-1]["noncoal_cash"] < 0:
            return None  # A negative perpetual business can reverse the cash stream.
        tails = [(d.get("coal_tail") or {}) for d in (coal.get("deposits") or [coal])]
        tails = [mine for t in tails for mine in t.get("mines", [t])]
        if coal.get("noncoal_tail_value", 0) < 0 or any((t.get("coal_cash_per_tonne") or 0) < 0 for t in tails):
            return None  # a negative later cash component can create multiple roots
    if projection.cash_flow_basis in ("fcfe", "dps"):
        # A positive distribution followed by another capital call produces
        # multiple sign changes; do not present an arbitrary bisection root.
        positive_seen = False
        for row in valuation_years(projection):
            flow = cash_flow_value(projection, row)
            if flow is None or (positive_seen and flow < 0):
                return None
            positive_seen = positive_seen or flow > 0

    def f(rate: float) -> float | None:
        value = price_for_hurdle(projection, rate)
        return value - price if value is not None else None

    low = (
        -0.95
        if projection.terminal_mode in ("exhaustible", "coal_finite", "nuclear_lifecycle", "finite_explicit_zero")
        else max(-0.95, projection.perpetual_growth + 1e-6)
    )
    if projection.terminal_mode == "coal_finite" and coal.get("noncoal_tail_mode") == "continue":
        if coal["rows"][-1]["noncoal_cash"] != 0:
            low = 1e-6  # A non-zero stream at zero perpetual growth requires r > 0.
    high = 1.50
    f_low, f_high = f(low), f(high)
    if f_low is None or f_high is None:
        return None
    if f_low == 0:
        return low
    if f_high == 0:
        return high
    if f_low * f_high > 0:
        return None
    for _ in range(120):
        mid = (low + high) / 2.0
        value = f(mid)
        if value is None:
            return None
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
    "coal": None,
    "oil_gas": "volume_growth",
    # The bank bridge currently does not give every asset-growth override a
    # meaningful price root; when the solve has no root the implied rate is
    # left empty instead of borrowing the generic model.
    "bank": "asset_growth",
    "insurance": None,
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

# x key, y key, x step, y step for the driver-chain heatmap / sensitivity.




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
        return {str(key): value for key, value in base.items()}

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
        saved = {
            f"{name}.{key}": value
            for name, item in (self.driver_model.get("scenarios") or {}).items()
            for key, value in item["drivers"].items()
        }
        saved.update({f"{scenario}.{k}": v for k, v in (driver_overrides or {}).items()})
        saved.update({f"{scenario}.{k}": v for k, v in (assumptions_overrides or {}).items() if f"{scenario}.{k}" in saved})
        rebuilt = build_driver_model(
            self.history,
            self.industry_panel,
            chain_assumptions,
            self.settings.forecast_years,
            overrides=saved,
            project_overrides=self.driver_model.get("project_overrides"),
        )
        if not rebuilt or rebuilt.get("status") != "ok":
            return None
        return (rebuilt.get("projections") or {}).get(scenario)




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

    if chain.profile == "tech_cycle":
        return None, None, None, ["科技有来源路径不以当前价反推端点。"]

    hurdle = chain.settings.buy_hurdle
    notes: list[str] = []
    if chain.profile == "holding":
        p = chain.projection()
        balance = current - p.bridge["opening_cash_per_share"] if current is not None else None
        if balance and balance > 0:
            calls = sum(r["extra_investment"] * 1e8 / p.years[0].shares / (1+hurdle)**r["discount_years"]
                        for r in p.bridge["operating_path"])
            first = p.bridge["operating_path"][0]["remittance"] * 1e8 / p.years[0].shares
            if first > 0:
                required = hurdle - first / (balance + calls)
                if required > -1:
                    return required, None, None, []
                return None, None, None, ["隐含回款增速不高于 -100%，超出该模型的适用范围。"]
        return None, None, None, ["现价扣净现金后或首年净回款非正，未反推增长。"]
    if chain.driver_active:
        profile = chain.profile or ""
        growth_key = _GROWTH_LIKE_DRIVERS.get(profile)
        implied_growth: float | None = None
        if growth_key is None:
            notes.append(
                "隐含增长率：当前模型无独立的统一收入增长变量，"
                "无法用单一增长变量反解，已置空（未使用通用模型）。"
            )
        elif isinstance(chain.base_drivers().get(growth_key), list):
            notes.append("逐年增长路径不反解单一增长率；保留当前路径计算的各折现率价格。")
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
                    "在声明的求解区间内未找到价格根，"
                    "已置空（未使用通用模型）。"
                )
        implied_multiple: float | None = None
        if profile in ("coal", "mineral_mining", "oil_gas", "nuclear", "nuclear_platform"):
            notes.append("隐含终值倍数：当前有限储量或生命周期现金模型不使用退出 PE/PB，不反解该字段。")
        else:
            notes.append("隐含终值倍数：永续 DCF 无退出 PE/PB，不反解该字段。")
        implied_roe: float | None = None
        if profile == "insurance" and chain.industry_panel is not None:
            implied_roe = _solve_price(current, lambda value: chain.hurdle_price(
                hurdle=hurdle, driver_overrides={"roe": value}
            ), 0.001, 1.0)
        elif profile == "bank":
            notes.append(
                "隐含ROE：业务驱动模型由经营驱动（季度NIM/信用成本代理等）生成 ROE，"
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
    from .caveats import input_caveats
    from .providers.debt import debt_used_by_model
    debt_used = (debt_used_by_model(driver_model, industry_panel) if driver_model is not None
                 else assumptions.sector != "financial")
    cash_assumed = any(c.get("action") == "assume_cash" for c in (driver_model or {}).get("caveats", []))
    if any(item.get("action") == "pause_valuation"
           and not (item.get("code") == "A03" and cash_assumed)
           for item in [*input_caveats(history, debt_used),
                        *[c for c in assumptions.diagnostics.get("caveats", []) if c.get("code") != "D01"]]):
        return {}
    if driver_model is not None and (driver_model or {}).get("status") != "ok":
        return {}
    chain = ProjectionChain(
        history, assumptions, settings, driver_model, industry_panel
    )
    projections = chain.projections()
    if not projections.get("base"):
        return {}
    if (projections["base"].terminal_mode == "finite_explicit_zero" and history.company.price_currency != history.company.financial_currency
            and (not history.fx_current or not isfinite(history.fx_current) or history.fx_current <= 0)):
        if driver_model is not None:
            driver_model["valuation_error"] = "缺少有效的报价币与财报币换算率"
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
        invalid = [rate for rate, value in hurdle_prices.items() if value is None]
        if invalid:
            final = projection.years[-1] if projection.years else None
            last_cash = cash_flow_value(projection, final) if final else None
            if ((driver_model or {}).get("profile") == "statement"
                    and projection.terminal_mode == "equity_reinvestment"
                    and final and final.net_income is not None and final.net_income < 0):
                # Preserve the operating path, including losses. No perpetuity, IRR or signal.
                reason = "期末亏损，无法建立稳定期，本情景不定价"
                projection.bridge["valuation_gap"] = reason
                results[scenario] = ValuationResult(
                    scenario=scenario, label=projection.label, projection=projection,
                    hurdle_prices=hurdle_prices, hurdle_prices_quote=dict(hurdle_prices),
                    current_price=history.current_price, current_price_fin=current,
                    current_irr=None, implied_growth=None, implied_exit_multiple=None,
                    implied_roe=None, warnings=[*projection.warnings, reason],
                    financial_currency=history.company.financial_currency,
                    price_currency=history.company.price_currency, fx_current=fx_current,
                )
                continue
            terminal_input = (f"显式期 {len(projection.years)} 年、终值 0、期后账面不计"
                              if projection.terminal_mode == "finite_explicit_zero" else f"永续 g={projection.perpetual_growth}")
            reason = (
                f"{scenario} 情景 DCF 不适用：折现率 {invalid}，"
                f"终年现金流 {last_cash}，"
                f"{terminal_input}；请核对现金流、股本及终值适用条件"
            )
            if driver_model is not None:
                driver_model["valuation_error"] = reason
            return {}
        irr = solve_irr(current, projection)
        implied_growth = None
        implied_multiple = None
        implied_roe = None
        warnings = list(projection.warnings)
        warnings.append("当前价反解折现率仅作辅助：在声明区间内二分，不保证所有路径有唯一解；不影响指定折现率估值。")
        if irr is None:
            warnings.append("当前价反解未给出单值（区间无解、非单调现金路径或公式不适用）；各指定折现率的价格独立计算。")
        if any(value <= 0 for value in hurdle_prices.values()):
            warnings.append("模型股权价值非正：保留原始值，未换模型；不生成买卖区间结论")
        horizon_sensitivity = None
        if projection.terminal_mode == "finite_explicit_zero" and (driver_model or {}).get('profile') == 'insurance_sotp':
            from .insurance_parts import HORIZON_CASES
            rate = settings.buy_hurdle
            cases = []
            for years in HORIZON_CASES:
                truncated = replace(projection, years=projection.years[:years])
                value = price_for_hurdle(truncated, rate)
                cases.append(dict(years=years, price_fin=value, price_quote=value / fx_current,
                                  current_irr=solve_irr(current, truncated)))
            horizon_sensitivity = dict(hurdle=rate, cases=cases,
                                       basis=projection.bridge["insurance_parts"]["terminal_basis"])
        elif scenario == "base" and not (driver_model or {}).get('core_only'):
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
            hurdle_prices[settings.buy_hurdle],
            hurdle_prices[settings.sell_hurdle],
        )
        if distance_kind == "overlap":
            warnings.append(OVERLAPPING_PRICES)
        if projection.terminal_mode == "coal_finite" and projection.cash_flow_basis == "dps":
            zone, distance, distance_kind = "unknown", None, "unknown"
            warnings.append("股息现值仅包含计划分配及单列期末价值。留存部分未完整计价。")
        results[scenario] = ValuationResult(
            scenario=scenario,
            label=projection.label,
            projection=projection,
            hurdle_prices=hurdle_prices,
            current_irr=irr if projection.cash_flow_basis in ("dps", "fcfe") else None,
            implied_discount_rate=irr,
            current_price=history.current_price,
            current_price_fin=history.current_price_fin,
            implied_growth=implied_growth,
            implied_exit_multiple=implied_multiple,
            horizon_sensitivity=horizon_sensitivity,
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
    from .share_tolerance import price_sensitivity
    price_sensitivity(history, assumptions, settings, driver_model, industry_panel, results)
    return results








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
    axis = SPECS[profile]["axes"]
    x_key, y_key, x_step, y_step = axis
    base_drivers = chain.base_drivers()
    tests: list[tuple[str, str, float, str]] = []
    for key, step in ((x_key, x_step), (y_key, y_step)):
        if key not in base_drivers or isinstance(base_drivers[key], list):
            continue
        label = LABELS.get(key, key)
        change = f"{step:g}万元/吨" if profile == "unit_sales" else f"{step*100:g}pp"
        if key == "first_remittance":
            change = f"{step:g}亿财报币"
        tests.append((label, key, -step, f"-{change} {label}"))
        tests.append((label, key, step, f"+{change} {label}"))
    # Explicit perturbations, not caps: expose the new capital-efficiency and
    # gas-price inputs on the same projection chain as the headline.
    for key, label in (("reinvestment_roe", "再投资ROE"), ("gas_price_factor", "气价因子")):
        if key in base_drivers and not isinstance(base_drivers[key], list):
            step = abs(base_drivers[key]) * .1
            tests.extend([(label, key, -step, "-10% " + label),
                          (label, key, step, "+10% " + label)])
    terminal_key = "perpetual_growth"
    if terminal_key in base_drivers:
        tests.append(("永续增长 g", terminal_key, -0.005, "-0.5pp g"))
        tests.append(("永续增长 g", terminal_key, 0.005, "+0.5pp g"))

    rows: list[dict[str, object]] = []
    if profile == "statement" and (start := chain.projection().bridge.get("opening")):
        for key, level, label in (("revenue_growth", 0.0, "收入"), ("net_margin", start["net_margin"], "净利率")):
            price = chain.hurdle_price(driver_overrides={key: [level] * chain.settings.forecast_years})
            if price is not None:
                row = _sensitivity_row(chain.history, label, "预测期维持起点", price, base_price)
                rows.append(dict(row, constant_path=key))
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

    from .caveats import input_caveats
    from .providers.debt import debt_used_by_model
    debt_used = (debt_used_by_model(driver_model, industry_panel) if driver_model is not None
                 else assumptions.sector != "financial")
    cash_assumed = any(c.get("action") == "assume_cash" for c in (driver_model or {}).get("caveats", []))
    if any(c["action"] == "pause_valuation" and not (c["code"] == "A03" and cash_assumed)
           for c in input_caveats(history, debt_used)):
        return []
    if (driver_model or {}).get("profile") == "tech_cycle":
        return []  # Sourced scenarios cannot be silently perturbed as statement drivers.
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
    current_price: float | None,
    buy_price: float | None,
    sell_price: float | None,
) -> tuple[str, float | None, str]:
    """Return zone, positive distance and whether distance is drop/margin.

    All three prices must be in the same currency.  The caller is responsible
    for choosing quote or financial currency; this function never converts.
    """

    if current_price is None or not isfinite(current_price) or current_price <= 0 or buy_price is None or buy_price <= 0 or sell_price is None or sell_price <= 0:
        return "unknown", None, "unknown"
    if buy_price > sell_price:
        return "unknown", None, "overlap"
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
        "buy": "满足买入门槛（可买区）",
        "hold": "位于买入与卖出门槛之间（持有/等待区）",
        "sell": "低于卖出回报门槛（高估/卖出区）",
        "unknown": "—",
    }
    return labels.get(zone, "—"), distance
