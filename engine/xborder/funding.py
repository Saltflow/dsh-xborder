"""Funding policy agreed 2026-11-14: cash reserve, then external issuance.

Project borrowing is supplied by the nuclear model before this bridge.
No assumed owner capital call, asset sale or extra borrowing is hidden here.
"""

from math import isfinite


def fund_cash(flow, available_cash, issue_price):
    if not all(isfinite(x) for x in (flow, available_cash, issue_price)):
        raise ValueError("融资输入必须是有限数值")
    if available_cash < 0 or issue_price <= 0:
        raise ValueError("可用现金须非负，假设发行价须为正（财报币/股）")
    deficit = max(-flow, 0.0)
    used = min(available_cash, deficit)
    issuance = deficit - used
    return dict(
        cash_before_funding=flow,
        opening_cash=available_cash,
        cash_used=used,
        closing_cash=available_cash - used,
        equity_raised=issuance,
        issue_price_fin=issue_price,
        new_shares=issuance / issue_price,
        distribution=max(flow, 0.0),
    )
