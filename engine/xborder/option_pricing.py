"""European pricing with same-expiry synthetic forwards, in CNY per ETF share."""
from collections import defaultdict
from datetime import date
from math import erfc, exp, log, pi, sqrt
from statistics import median

from .option_market import require

GREEKS = ("delta", "gamma", "theta", "vega", "rho")


def cdf(x):
    return erfc(-x / sqrt(2)) / 2


def bs(spot, strike, t, r, q, sigma, side):
    sign = 1 if side == "C" else -1
    root = sqrt(t)
    d1 = (log(spot / strike) + (r - q + sigma**2 / 2) * t) / (sigma * root)
    d2 = d1 - sigma * root
    density = exp(-d1*d1/2) / sqrt(2*pi)
    disc = exp(-q*t)
    delta = sign * disc * cdf(sign*d1)
    bond = sign * strike * exp(-r*t) * cdf(sign*d2)
    theta = -spot * disc * density * sigma / (2*root) + q * spot * delta - r * bond
    return dict(price=spot*delta - bond, delta=delta, gamma=disc*density/(spot*sigma*root),
                theta=theta/365, vega=spot*disc*density*root/100, rho=t*bond/100)


def implied(spot, leg, t, r, forward):
    q = r - log(forward / spot) / t
    k, market, side = leg["strike"], leg["close"], leg["side"]
    sign = 1 if side == "C" else -1
    low = max(0, sign*(forward - k)) * exp(-r*t)
    high = (forward if side == "C" else k) * exp(-r*t)
    require(low < market < high, "收盘价超出可反解区间或落在边界")
    left, right = 0., 8.
    for _ in range(56):
        mid = (left + right) / 2
        result = bs(spot, k, t, r, q, mid, side)
        if result["price"] < market:
            left = mid
        else:
            right = mid
    require(abs(result.pop("price") - market) < 1e-9 and result["vega"] > 1e-9, "IV 不稳定")
    return dict(iv=mid, **result)


def enrich(day, spot, legs, rate):
    groups = defaultdict(list)
    for leg in legs:
        groups[leg["expiry"], leg["unit"]].append(leg)
    for (expiry, _), group in groups.items():
        days = (date.fromisoformat(expiry) - date.fromisoformat(day)).days
        t = days / 365
        if not days or rate is None:
            for leg in group:
                leg["unpriced"] = "已到期" if not days else "当日 Shibor 不可用"
            continue
        r = log(1 + rate * days / 360) / t
        pairs = defaultdict(dict)
        for x in group:
            pairs[x["strike"]][x["side"]] = x["close"]
        values = [k + exp(r*t) * (p["C"] - p["P"]) for k, p in
                  sorted(pairs.items(), key=lambda item: abs(item[0] - spot)) if len(p) == 2][:5]
        for leg in group:
            try:
                require(len(values) >= 3 and min(values) > 0 and max(values)-min(values) <= .02*spot,
                        "平价配对不足三组或远期分歧超过现价 2%")
                leg["forward"] = median(values)
                leg.update(implied(spot, leg, t, r, leg["forward"]))
            except ValueError as exc:
                leg["unpriced"] = str(exc)
