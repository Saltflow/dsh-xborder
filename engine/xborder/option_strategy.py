"""Partial covered collar plus a separate bear put spread."""
from collections import Counter, defaultdict
from datetime import date
from itertools import combinations
from math import isfinite

from .option_market import require
from .option_pricing import GREEKS

DEFAULTS = dict(up=.10, down=.10, target=.07, budget=.01, spread_cap=.50, min_days=25,
                max_days=50, roll=5, spread_floor=0., excess_floor=0.)
LABELS = ("下跌保护最佳", "上涨参与最高", "成本最低")


def policy(raw):
    require(isinstance(raw, dict) and set(raw) <= set(DEFAULTS) | {"shares", "fee", "slip"}, "策略参数未知")
    p = {**DEFAULTS, **raw}
    require(all(type(x) in (int, float) and isfinite(x) for x in p.values()), "参数必须为有限数字")
    require(all(type(p.get(k)) is int for k in ("shares", "min_days", "max_days", "roll")), "份额和天数须为整数")
    require(0 < p["shares"] and 1 <= p["roll"] < p["min_days"] <= p["max_days"] <= 365,
            "份额或期限错误，展期天数须小于最短期限")
    require("fee" in p and "slip" in p and p["fee"] >= 0 and p["slip"] >= 0, "须填写单边每张手续费及每份滑点")
    require(0 < p["up"] <= 2 and 0 < p["down"] <= 1 and 0 < p["spread_cap"] <= 1 and
            0 <= p["budget"] <= 1, "涨跌幅、预算或价差上限不合法")
    require(p["spread_floor"] >= 0, "价差收益门槛不能为负")
    return p


def friction(p, unit):
    return p["fee"] + unit*p["slip"]


def intrinsic(leg, spot):
    return max(0, (spot-leg["strike"]) * (1 if leg["side"] == "C" else -1))


def payoff(leg, spot):
    return (intrinsic(leg, spot)-leg["close"])*leg["unit"]*leg["qty"]-leg["cost"]


def summary(legs, spot, p):
    shares = p["shares"]
    def point(s):
        parts = [payoff(x, s) for x in legs]
        base = shares * (s-spot)
        return dict(spot=s, change=s/spot-1, base=base, legs=parts, collar=sum(parts[:2]),
                    spread=sum(parts[2:]), total=base+sum(parts), excess=sum(parts))
    grid = {0., spot, *[x["strike"] for x in legs]}
    grid.update(spot*(1+i) for i in (-.3, -.2, -.1, -.05, .05, .1, .2, .3, p["up"], -p["down"]))
    points = [point(x) for x in sorted(grid)]
    roots = {x["spot"] for x in points if x["total"] == 0}
    for a, b in zip(points, points[1:]):
        if a["total"] * b["total"] < 0:
            roots.add(a["spot"]-a["total"]*(b["spot"]-a["spot"])/(b["total"]-a["total"]))
    covered = legs[0]["qty"] * legs[0]["unit"]
    if points[-1]["total"] < 0:
        roots.add(points[-1]["spot"] - points[-1]["total"]/(shares-covered))
    greeks = None
    if all("iv" in leg for leg in legs):
        greeks = {k: sum(x[k]*x["qty"]*x["unit"] for x in legs) for k in GREEKS}
        greeks["delta"] += shares
    actual = Counter()
    for x in legs:
        actual[x["code"]] += x["qty"]
    flat, down = point(spot), point(spot*(1-p["down"]))
    return dict(flat=flat, spread_gain=down["spread"]-flat["spread"],
                legs=legs, holdings=dict(actual), curve=points, breakeven=sorted(roots),
                worst=min(x["total"] for x in points), covered=covered,
                put_cash=legs[3]["strike"]*legs[3]["unit"]*abs(legs[3]["qty"]),
                net_premium=sum(x["close"]*x["unit"]*x["qty"] for x in legs),
                greeks=greeks, up=point(spot*(1+p["up"])), down=down)


def pairs(long, short, lots, spot, p):
    unit = long["unit"]
    cost = (long["close"]-short["close"])*unit + 2*friction(p, unit)
    def move(r):
        s = spot*(1+r)
        return (intrinsic(long, s)-intrinsic(short, s))*unit-cost
    down, up = move(-p["down"]), move(p["up"])
    for qty in range(1, lots+1):
        yield cost*qty, down*qty, up*qty, long, short, qty


def materialize(pair, group, p):
    return [dict(x, qty=n, group=group, cost=abs(n)*friction(p, x["unit"]))
            for x, n in zip(pair[3:5], (pair[5], -pair[5]))]


def upside_reverses(spot, shares, unit, collar, spread):
    """Above spot the ETF offsets either overlay alone. Check their overlap exactly."""
    if (collar[5]+spread[5])*unit <= shares:
        return False
    # Spread slope is negative only between put strikes. The collar subtracts
    # shares below its put or above its call. Test open intervals, not a price grid.
    left, right = max(spot, spread[4]["strike"]), spread[3]["strike"]
    return left < right and (left < collar[3]["strike"] or right > collar[4]["strike"])


def screen(day, spot, chain, p):
    groups = defaultdict(list)
    for leg in chain:
        days = (date.fromisoformat(leg["expiry"]) - date.fromisoformat(day)).days
        if p["min_days"] <= days <= p["max_days"]:
            groups[leg["expiry"], leg["unit"]].append(leg)
    if not groups:
        return dict(candidates=[], rejected={"期限内无到期月": 1}, eligible=0)
    expiry = min(groups)[0]
    shares, best = p["shares"], {}
    base = spot * shares
    rejected, eligible = Counter(), 0
    for (month, unit), group in groups.items():
        if month != expiry:
            continue
        calls = [x for x in group if x["side"] == "C" and x["close"] > p["slip"]]
        puts = sorted((x for x in group if x["side"] == "P"), key=lambda x: x["strike"])
        n, m = (shares-1)//unit, int(shares*p["spread_cap"]/unit + 1e-12)
        require(n*m*len(calls)*len(puts)**3 <= 120_000_000, "枚举规模过大，请缩小底仓或价差比例")
        if not n or not m or len(puts) < 2 or not calls:
            rejected["份额或合约不足，不能配出整数张"] += 1
            continue
        spreads = []
        for lo, hi in combinations(puts, 2):
            if lo["close"] <= p["slip"]:
                rejected["卖沽权利金不超过滑点"] += 1
                continue
            # Net incremental payout vs flat. Premium and fees cancel.
            width = min(spot, hi["strike"])-max(spot*(1-p["down"]), lo["strike"])
            for pair in pairs(hi, lo, m, spot, p):
                if pair[1] <= base*p["spread_floor"]:
                    rejected["看跌价差下跌净收益不足"] += 1
                elif width*unit*pair[5] <= base*p["spread_floor"]:
                    rejected["价差相对持平的下跌增量不足"] += 1
                else:
                    spreads.append(pair)
        for put in puts:
            for call in calls:
                if put["strike"] >= call["strike"]:
                    continue
                for c in pairs(put, call, n, spot, p):
                    for b in spreads:
                        cost, excess, up = c[0]+b[0], c[1]+b[1], c[2]+b[2]
                        if cost > base*p["budget"] + 1e-9:
                            rejected["净支出超预算"] += 1
                        elif up < base*(p["target"]-p["up"])-1e-9:
                            rejected["上涨净收益不足"] += 1
                        elif excess <= base*p["excess_floor"]:
                            rejected["下跌未跑赢底仓"] += 1
                        elif upside_reverses(spot, shares, unit, c, b):
                            rejected["上涨区间组合损益倒退"] += 1
                        else:
                            eligible += 1
                            scores = ((-excess, cost, -up), (-up, cost, -excess), (cost, -excess, -up))
                            for label, score in zip(LABELS, scores):
                                if label in best and score > best[label][0][:3]:
                                    continue
                                key = score + (put["code"], call["code"], b[3]["code"], b[4]["code"], c[5], b[5])
                                if label not in best or key < best[label][0]:
                                    best[label] = key, c, b
    candidates = []
    for label, (_, c, b) in best.items():
        legs = materialize(c, "collar", p) + materialize(b, "spread", p)
        candidates.append(dict(label=label, cost=c[0]+b[0], participation=1+(c[2]+b[2])/(base*p["up"]),
                               **summary(legs, spot, p)))
    if not candidates and not rejected:
        rejected["无合法领口行权价组合"] += 1
    return dict(expiry=expiry, eligible=eligible, candidates=candidates, rejected=dict(rejected))
