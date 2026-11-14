"""One cash-flow-basis policy for every equity valuation path.

Non-financial companies with interest-bearing debt data use FCFF; financials
and companies without debt data use DPS.  The helper is shared by drivers and
valuation so the basis cannot diverge between the projection and the DCF.
"""

from __future__ import annotations

from .models import CompanyHistory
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
