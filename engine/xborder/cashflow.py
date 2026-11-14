"""One cash-flow-basis policy for every equity valuation path.

Non-financial companies with interest-bearing debt data use FCFF; financials
and companies without debt data use DPS.  The helper is shared by drivers and
valuation so the basis cannot diverge between the projection and the DCF.
"""

from __future__ import annotations

from .models import CompanyHistory, Projection
from .policy import FCF_FALLBACK_HURDLE

FINANCIAL_PROFILES = frozenset({"bank", "insurance"})


def resolve_cash_flow(
    history: CompanyHistory, profile: str
) -> tuple[str, float, list[str]]:
    """Return ``(cash_flow_basis, net_debt, warnings)``."""

    warnings: list[str] = []
    if profile in FINANCIAL_PROFILES:
        return "dps", 0.0, warnings
    debt = history.latest.debt
    cash = history.latest.cash or 0.0
    if debt is None:
        warnings.append(
            "有息负债不可得，无法把 FCFF 企业价值调整为股权价值；改用 DPS 永续"
        )
        return "dps", 0.0, warnings
    # Signed: a net-cash balance sheet must increase equity value, not be
    # silently floored to zero.  Negative values are shown as net cash.
    net_debt = float(debt) - float(cash)
    return "fcff", net_debt, warnings


def equity_value_after_net_debt(
    *,
    cash_flows: list[float],
    terminal_cash_flow: float,
    growth: float,
    hurdle: float,
    net_debt: float,
) -> float | None:
    """Enterprise value -> equity value for a Gordon terminal FCFF."""

    if hurdle <= growth or growth <= -1:
        return None
    pv = sum(
        flow / ((1.0 + hurdle) ** index)
        for index, flow in enumerate(cash_flows, start=1)
    )
    terminal = terminal_cash_flow * (1.0 + growth) / (hurdle - growth)
    pv += terminal / ((1.0 + hurdle) ** len(cash_flows))
    return pv - net_debt


def should_fallback_to_dps(
    *,
    cash_flows: list[float],
    growth: float,
    net_debt: float,
    hurdle: float = float(FCF_FALLBACK_HURDLE.value),
) -> bool:
    """Return True when FCFF equity value is non-positive at a 7% hurdle."""

    equity = equity_value_after_net_debt(
        cash_flows=cash_flows,
        terminal_cash_flow=cash_flows[-1] if cash_flows else 0.0,
        growth=growth,
        hurdle=hurdle,
        net_debt=net_debt,
    )
    return equity is None or equity <= 0


def reserve_tail_value(projection: Projection, hurdle: float) -> float:
    """PV at the forecast horizon of the remaining finite reserve tail.

    The tail is an annuity of the last projected annual cash flow for the
    remaining reserve life, with no growth; the final partial year is
    included.  This replaces the Gordon perpetuity for exhaustible assets.
    """

    annual = float(projection.reserve_tail_cash_flow or 0.0)
    years = float(projection.reserve_tail_years or 0.0)
    if annual <= 0 or years <= 0 or hurdle <= -1:
        return 0.0
    full_years = int(years)
    fraction = years - full_years
    value = sum(annual / ((1.0 + hurdle) ** index) for index in range(1, full_years + 1))
    if fraction > 0:
        value += (
            annual
            * fraction
            / ((1.0 + hurdle) ** (full_years + 1))
        )
    return value


def terminal_value_at_horizon(projection: Projection, hurdle: float) -> float | None:
    """Terminal value at the end of the explicit forecast."""

    if projection.terminal_mode == "exhaustible":
        return reserve_tail_value(projection, hurdle)
    if not projection.years:
        return None
    final = projection.years[-1]
    cash = final.fcf if projection.cash_flow_basis == "fcff" else final.dps
    growth = projection.perpetual_growth
    if not cash or cash <= 0 or hurdle <= growth or growth <= -1:
        return None
    return cash * (1.0 + growth) / (hurdle - growth)
