"""Historical mainland-individual cash taxes, separate from valuation taxes."""
from calendar import monthrange
from datetime import date
from math import ceil, exp, expm1


def anniversary(day, months):
    value = date.fromisoformat(day)
    index = value.year * 12 + value.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(value.day, monthrange(year, month + 1)[1])).isoformat()


def dividend_rate(market, acquired, disposal_or_today, entitlement):
    """Use only holding duration known today; never a future disposal date.

The one-month/year boundaries are calendar anniversaries, not 30/365 days.
2012/85 and 2015/101 govern the historical A-share policy changes.
"""
    if market == "H":
        return .20
    if entitlement < "2013-01-01":
        return .10
    if disposal_or_today <= anniversary(acquired, 1):
        return .20
    if disposal_or_today <= anniversary(acquired, 12):
        return .10
    return .05 if entitlement < "2015-09-08" else 0.


def stamp(market, day, side, notional):
    if market == "A":
        return 0. if side == "buy" else notional * (.001 if day < "2023-08-28" else .0005)
    rate = .0013 if "2021-08-01" <= day < "2023-11-17" else .001
    return float(ceil(notional * rate - 1e-10))


def charges(market, day, side, shares, price, quote):
    """0.1% commission/friction plus stamp and explicitly sourced other fees."""
    local = shares * price
    commission = local * .001
    duty = stamp(market, day, side, local)
    other = local * quote[f"other_{side}_rate"]
    clearing = max(local * quote.get("clearing_rate", 0.), quote.get("clearing_min", 0.))
    if quote.get("clearing_max") is not None:
        clearing = min(clearing, quote["clearing_max"])
    other += clearing + shares * quote.get("fee_per_share", 0.)
    fx = quote["fx_buy" if side == "buy" else "fx_sell"]
    converted = (local + commission + duty + other) * fx if side == "buy" else (local - commission - duty - other) * fx
    return dict(cash=converted, commission=commission * fx, stamp=duty * fx, other=other * fx,
                fx_cost=local * abs(fx - quote["fx"]), notional=local * quote["fx"])


def performance(rows, initial=1., start=None):
    """Unit NAV already removes withdrawals; retain negative CAGR and zero NAV."""
    if not rows:
        return dict(cagr=None, mdd=None, calmar=None)
    elapsed = (date.fromisoformat(rows[-1]["date"]) - date.fromisoformat(start or rows[0]["date"])).days / 365.25
    peak, mdd = initial, 0.
    for row in rows:
        peak = max(peak, row["nav"])
        mdd = max(mdd, 1 - row["nav"] / peak)
    cagr = (rows[-1]["nav"] / initial) ** (1 / elapsed) - 1 if elapsed > 0 else None
    return dict(cagr=cagr, mdd=mdd, calmar=cagr / mdd if cagr is not None and mdd > 0 else None)


def investor_return(rows, capital):
    """Conventional XIRR: initial outlay, actual withdrawals, marked terminal assets.

There are no subsequent contributions, hence at most one finite root. The
terminal amount is marked wealth, not a claim that liquidation was executed.
"""
    start = date.fromisoformat(rows[0]["date"])
    flows = [((date.fromisoformat(r["date"]) - start).days / 365.25, r["withdrawal"]) for r in rows if r["withdrawal"] > 0]
    flows.append(((date.fromisoformat(rows[-1]["date"]) - start).days / 365.25, rows[-1]["assets"]))
    if not any(amount > 0 for _, amount in flows):
        return -1.
    if flows[-1][0] <= 0:
        return None

    def value(log_rate):
        return sum(amount * exp(max(-700., min(700., -log_rate * time))) for time, amount in flows) - capital

    low, high = -100., 100.
    if value(low) < 0 or value(high) > 0:
        return None
    for _ in range(160):
        mid = (low + high) / 2
        if value(mid) > 0:
            low = mid
        else:
            high = mid
    return expm1((low + high) / 2)
