"""Shared cash-flow and terminal calculations.

Statement proxies and nuclear lifecycle models use explicit equity cash;
financials use dividends. Commodity proxies retain their labelled FCFF/DPS
basis. Every headline, sensitivity and DCF path uses these same helpers.
"""

from __future__ import annotations

from datetime import date, timedelta
from math import exp, expm1, isfinite, log1p

from .models import CompanyHistory, Projection, ProjectionYear
from .util import anniversary

FINANCIAL_PROFILES = frozenset({"bank", "insurance"})


def balance_net_debt(history):
    debt, cash = history.latest.debt, history.latest.cash
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0 for v in (debt, cash)):
        return None
    return debt - cash


def resolve_cash_flow(
    history: CompanyHistory, profile: str
) -> tuple[str, float | None, list[str]]:
    """Return ``(cash_flow_basis, net_debt, warnings)``."""

    warnings: list[str] = []
    if profile in FINANCIAL_PROFILES:
        return "dps", balance_net_debt(history), warnings
    debt = history.latest.debt
    cash = history.latest.cash
    if debt is not None and cash is None:
        raise ValueError("缺少现金余额，已暂停股权估值及净债务计算；未假设可用现金为0")
    if debt is None:
        raise ValueError("有息负债不可得，已暂停估价及净债务计算；未假设为0或切换DPS")
    if balance_net_debt(history) is None:
        raise ValueError("现金或有息负债无效，已暂停估价及净债务计算")
    # Signed: a net-cash balance sheet must increase equity value, not be
    # silently floored to zero.  Negative values are shown as net cash.
    net_debt = float(debt) - float(cash)
    warnings.append(
        "FCFF 代理：净利润×历史[(CFO−资本开支)/净利润]，未完成利息/税项去杠杆调整；"
        "各指定折现率用于折现企业现金流代理；"
        "当前价反解值为隐含折现率，不代表股东 IRR"
    )
    return "fcff", net_debt, warnings


def reserve_tail_value(projection: Projection, hurdle: float) -> float:
    """PV at the forecast horizon of the remaining finite reserve tail.

    The tail is an annuity of the last projected annual cash flow for the
    remaining reserve life, with no growth; the final partial year is
    included.  This replaces the Gordon perpetuity for exhaustible assets.
    """

    annual = float(projection.reserve_tail_cash_flow or 0.0)
    years = float(projection.reserve_tail_years or 0.0)
    other_exit = projection.bridge.get("oil_reserves", {}).get("other_exit_value", 0.0)
    if years <= 0:
        return other_exit
    full_years = int(years)
    fraction = years - full_years
    # Closed-form payment series stays bounded in runtime for very small last-year capacity.
    try:
        value = annual * (full_years if hurdle == 0 else -expm1(-full_years * log1p(hurdle)) / hurdle)
        if fraction > 0:
            value += annual * fraction * exp(-(full_years+1) * log1p(hurdle))
    except OverflowError:
        return float("inf") if annual > 0 else float("-inf")
    return value + other_exit


def valuation_years(projection: Projection) -> list[ProjectionYear]:
    return [*projection.years, *projection.cash_flow_tail]


def anniversary_period(quote: date, index: int) -> dict:
    """A full forecast year starts after quote close and pays at its anniversary."""
    prior = anniversary(quote, quote.year + index - 1)
    end = anniversary(quote, quote.year + index)
    return dict(year=end.year, period_start=(prior + timedelta(days=1)).isoformat(),
                period_end=end.isoformat(), discount_years=index)


def cash_period(projection: Projection, index: int) -> dict:
    bridge = projection.bridge
    timing = (bridge.get("cash_flow_schedule") or bridge.get("annual_path")
              or bridge.get("operating_path") or bridge.get("coal_reserves", {}).get("rows"))
    return timing[index - 1] if timing and 0 < index <= len(timing) else {}


def discount_year(projection: Projection, index: int) -> float:
    """Time from quote close to the payment for this one-based period."""
    return cash_period(projection, index).get("discount_years", index)


def cash_flow_value(projection: Projection, year: ProjectionYear) -> float | None:
    if projection.cash_flow_basis == "fcfe":
        return year.fcf / year.shares if year.fcf is not None and year.shares and year.shares > 0 else None
    return year.fcf if projection.cash_flow_basis == "fcff" else year.dps


def steady_equity_cash(final, roe, growth, *, financial=False):
    """First steady-year capacity; financial earnings use closing book equity."""
    anchor = final.equity if financial else final.net_income
    values = (roe, growth, final.shares, anchor)
    if any(x is None or not isfinite(x) for x in values):
        return None
    # Closed steady state funds growth from earnings, without perpetual new
    # issuance. g > ROE violates that stated contract; g == ROE permits zero
    # distribution. Losses cannot be turned into positive terminal cash.
    if roe <= 0 or final.shares <= 0 or growth <= -1 or growth > roe or anchor < 0:
        return None
    income = anchor * roe if financial else anchor * (1 + growth)
    cash = (income * (1 - growth / roe) if financial else
            income - max(income - anchor, 0.0) / roe)
    return cash / final.shares


def terminal_value_at_horizon(projection: Projection, hurdle: float) -> float | None:
    """Terminal value at the end of the explicit forecast."""

    if projection.terminal_mode == "coal_finite":
        from .coal_reserves import coal_tail_value, noncoal_terminal_value
        coal = projection.bridge.get("coal_reserves")
        if not isinstance(coal, dict):
            return None
        try:
            value = coal_tail_value(coal, hurdle) + noncoal_terminal_value(coal, hurdle)
        except (ValueError, TypeError, KeyError, OverflowError):
            return None
        if projection.cash_flow_basis == "fcfe":
            shares = projection.years[-1].shares if projection.years else None
            if shares is None or not isfinite(shares) or shares <= 0:
                return None
            value /= shares
        return value if isfinite(value) else None
    if projection.terminal_mode == "nuclear_lifecycle":
        return 0.0  # all operating/financing years are explicitly discounted
    if projection.terminal_mode == "exhaustible":
        return reserve_tail_value(projection, hurdle)
    if not projection.years:
        return None
    final = projection.years[-1]
    if projection.terminal_mode == "finite_explicit_zero":
        if projection.cash_flow_basis != "dps" or projection.cash_flow_tail:
            return None
        return 0.0  # User-approved finite window; no book recovery or perpetuity.
    growth = projection.perpetual_growth
    if projection.terminal_mode == "perpetual" and projection.bridge.get("profile") == "holding":
        recurring = projection.bridge["next_cash_per_share"]
        return recurring / (hurdle - growth) if hurdle > growth and recurring >= 0 else None
    if projection.terminal_mode == "tech_cycle":
        row = projection.bridge["terminal_year"]
        if hurdle <= growth or growth <= -1 or row["fcfe"] < 0:
            return None
        return row["fcfe"] / row["closing_shares"] / (hurdle - growth)
    if projection.terminal_mode == "equity_reinvestment":
        roe = projection.assumptions.get("reinvestment_roe")
        if roe is None or roe <= 0 or not final.shares or hurdle <= growth or growth <= -1:
            return None
        # Steady growth requires retention g/ROE. Negative cash remains a
        # funding requirement, never clipped into a positive terminal price.
        cash = steady_equity_cash(final, roe, growth, financial=projection.cash_flow_basis == "dps")
        return cash / (hurdle - growth) if cash is not None else None
    cash = cash_flow_value(projection, final)
    if cash is None or cash < 0 or hurdle <= growth or growth <= -1:
        return None
    return cash * (1.0 + growth) / (hurdle - growth)
