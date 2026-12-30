"""Funding policy agreed 2026-11-14: cash reserve, then external issuance.

Project borrowing is supplied by the nuclear model before this bridge.
No assumed owner capital call, asset sale or extra borrowing is hidden here.
"""

from math import isfinite


def fund_cash(flow, available_cash, issue_price):
    if not all(isfinite(x) for x in (flow, available_cash)):
        raise ValueError("融资输入必须是有限数值")
    if available_cash < 0 or issue_price is not None and (not isfinite(issue_price) or issue_price <= 0):
        raise ValueError("可用现金须非负，假设发行价须为正（财报币/股）")
    deficit = max(-flow, 0.0)
    used = min(available_cash, deficit)
    issuance = deficit - used
    if issuance and issue_price is None:
        raise ValueError("资金缺口需增发，缺发行价格假设，暂停每股估值")
    return dict(
        cash_before_funding=flow,
        opening_cash=available_cash,
        cash_used=used,
        closing_cash=available_cash - used,
        equity_raised=issuance,
        issue_price_fin=issue_price,
        new_shares=issuance / issue_price if issuance else 0.0,
        distribution=max(flow, 0.0),
    )
