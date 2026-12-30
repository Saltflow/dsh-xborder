"""Dated finite REIT cash flows; independent of corporate valuation models."""
from __future__ import annotations

from datetime import date
import math
from .config import Settings

HURDLE_KEYS = ("buy_hurdle", "sell_hurdle", "sensitivity_hurdle")


def hurdle_settings(assumptions):
    return Settings(**{key: number(assumptions[key]) for key in HURDLE_KEYS if key in assumptions})


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("cash-flow inputs must be finite")
    return result


def grouped(flows):
    totals = {}
    for flow in flows:
        day = date.fromisoformat(flow["date"]).isoformat()
        totals[day] = totals.get(day, 0.0) + number(flow["amount"])
    return [{"date": day, "amount": amount} for day, amount in sorted(totals.items())]


def npv(flows, as_of, rate):
    rate = number(rate)
    if rate <= -1:
        raise ValueError("discount rate must exceed -100%")
    origin = date.fromisoformat(as_of)
    terms = []
    for row in flows:
        years = (date.fromisoformat(row["date"]) - origin).days / 365
        terms.append(number(row["amount"]) * math.exp(-math.log1p(rate) * years))
    return math.fsum(terms)


def dated_irr(flows):
    """A conventional dated investment has one root; multiple sign changes refuse."""
    rows = [r for r in grouped(flows) if r["amount"]]
    result = {"irr": None, "status": "unreliable", "cash_flows": rows, "npv_table": {}}
    if not rows:
        result["reason"] = "no nonzero cash flows"
        return result
    start = rows[0]["date"]
    result["npv_table"] = {str(r): npv(rows, start, r) for r in (-0.5, 0, 0.05, 0.07, 0.09, 0.2, 0.5)}
    signs = [r["amount"] > 0 for r in rows]
    changes = sum(a != b for a, b in zip(signs, signs[1:]))
    if changes > 1:
        result.update(status="multiple_roots_possible", reason="multiple sign changes; no favourable root selected")
        return result
    if not (rows[0]["amount"] < 0 and any(signs) and all(r["amount"] >= 0 for r in rows[1:])):
        result["reason"] = "no conventional finite IRR (including total capital loss)"
        return result
    origin = date.fromisoformat(start)
    terms = [(r["amount"], (date.fromisoformat(r["date"]) - origin).days / 365) for r in rows]
    def scaled(log_rate):
        powers = [-log_rate * t for _, t in terms]
        scale = max(powers)
        return math.fsum(a * math.exp(p - scale) for (a, _), p in zip(terms, powers))
    low, high = -20.0, 20.0
    if scaled(low) * scaled(high) > 0:
        result["reason"] = "root not reliably bracketed"
        return result
    for _ in range(160):
        middle = (low + high) / 2
        if scaled(middle) > 0:
            low = middle
        else:
            high = middle
    rate = math.expm1((low + high) / 2)
    residual = npv(rows, start, rate)
    if abs(residual) > max(1e-8, abs(rows[0]["amount"]) * 1e-8):
        result["reason"] = "NPV residual failed"
        return result
    result.update(irr=rate, status="unique", npv_residual=residual)
    return result


def hurdle_prices(inflows, as_of, fee=0.0, fixed=0.0, rates=None):
    fee, fixed = number(fee), number(fixed)
    if fee < 0 or fixed < 0:
        raise ValueError("buy fees cannot be negative")
    return {str(h): {"price": (npv(inflows, as_of, h) - fixed) / (1 + fee) if npv(inflows, as_of, h) >= fixed else None,
                    "formula_price": (npv(inflows, as_of, h) - fixed) / (1 + fee),
                    "present_value": npv(inflows, as_of, h),
                    "cost_exceeds_value": npv(inflows, as_of, h) < fixed}
            for h in (rates if rates is not None else Settings().hurdle_grid)}


def evaluate_path(price, as_of, inflows, fee=0.0, fixed=0.0, rates=None):
    if price is None and all(r["date"] >= as_of for r in inflows):
        return dict(irr=None, status="unreliable", buy_cost_per_unit=None, cash_inflows=inflows,
                    hurdle_prices=hurdle_prices(inflows, as_of, fee, fixed, rates))
    cost = number(price) * (1 + number(fee)) + number(fixed)
    if cost <= 0 or any(r["date"] < as_of for r in inflows):
        raise ValueError("invalid investment cost or past future-cash-flow date")
    irr = dated_irr([{"date": as_of, "amount": -cost}, *inflows])
    irr["hurdle_prices"] = hurdle_prices(inflows, as_of, fee, fixed, rates)
    irr["buy_cost_per_unit"] = cost
    irr["cash_inflows"] = inflows
    return irr
