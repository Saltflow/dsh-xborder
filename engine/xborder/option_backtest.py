"""Daily ETF overlay attribution. Signals only use a completed session."""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date
from statistics import mean, stdev

from .option_market import SHIBOR, positive, require
from .option_strategy import friction, screen

BOOKS = ("base", "collar", "spread", "total")


def metrics(curve, key, rates):
    first, last = curve[0], curve[-1]
    span = (date.fromisoformat(last["day"]) - date.fromisoformat(first["day"])).days
    peak, drawdown = first[key], 0.
    daily, months = [], {}
    for row in curve:
        peak = max(peak, row[key])
        drawdown = min(drawdown, row[key]/peak-1)
        months[row["day"][:7]] = row
    for a, b in zip(curve, curve[1:]):
        if a["day"] not in rates or a[key] <= 0:
            daily = []
            break
        days = (date.fromisoformat(b["day"])-date.fromisoformat(a["day"])).days
        daily.append(b[key]/a[key]-1-rates[a["day"]]*days/360)
    vol = stdev(daily) if len(daily) > 1 else None
    buckets = {"up": [], "down": []}
    prev = first
    for row in months.values():
        if row["base"] != prev["base"] and prev[key] > 0:
            sign = "up" if row["base"] > prev["base"] else "down"
            buckets[sign].append((row[key]/prev[key]-1, row["base"]/prev["base"]-1))
        prev = row
    return dict(annual=(last[key]/first[key])**(365/span)-1 if span and last[key] > 0 else None,
                drawdown=drawdown, sharpe=mean(daily)/vol*252**.5 if vol else None,
                **{k: dict(months=len(v), mean=mean(a for a, _ in v) if v else None,
                           capture=sum(a for a, _ in v)/sum(b for _, b in v) if v else None)
                   for k, v in buckets.items()})


def replay(market, days, calendar, spot, dividends, p):
    positions, pending, curve, trades, signals, gaps = [], None, [], [], [], []
    exclusions = []
    shares = p["shares"]
    cash, fees, premiums = Counter(), Counter(), defaultdict(float)
    income, unhedged = 0., 0
    for i, day in enumerate(days):
        try:
            require(day in spot, f"{day} ETF 日线缺失")
            opening = pending["legs"] if pending else []
            actions = []
            if day in dividends and i:
                income += dividends[day]*shares
                for index, leg in enumerate(positions + opening):
                    updated = market.adjust(leg, day)
                    if index < len(positions):
                        actions.append(dict(event="调整", day=day, code=leg["code"], unit=updated["unit"],
                                            strike=updated["strike"], qty=leg["qty"]))
                    leg.update(updated)
            if positions:
                require(positions[0]["qty"] * positions[0]["unit"] <= shares, "调整后备兑底仓不足")
                require(len({x["unit"] for x in positions}) == 1, "调整后持仓单位冲突")
            if pending:
                if opening and (opening[0]["qty"]*opening[0]["unit"] >= shares or
                                opening[2]["qty"]*opening[2]["unit"] > shares*p["spread_cap"]+1e-8):
                    signals[-1]["cancelled"] = f"{day} 合约调整后超出覆盖或价差上限，取消新组合，原组合按计划平仓，仅持 ETF"
                    opening = []
                for event, book, direction in (("平仓", positions, -1), ("开仓", opening, 1)):
                    if book:
                        require(len({x["unit"] for x in book}) == 1, "合约调整后单位冲突")
                        require(book[0]["unit"] * book[0]["qty"] <= shares, "调整后备兑底仓不足")
                        require(day < book[0]["expiry"], "无法在到期前平仓")
                    for x in book:
                        price, volume = market.quote(day, x["code"], True)
                        n = direction*x["qty"]
                        require(n > 0 or price > p["slip"], "滑点不低于卖出价")
                        actions.append(dict(event=event, signal=pending["day"], day=day, code=x["code"],
                                            group=x["group"], qty=n, unit=x["unit"], price=price,
                                            strike=x["strike"], expiry=x["expiry"], volume=volume,
                                            cost=abs(n)*friction(p, x["unit"])))
                if opening:
                    actual = sum(a["qty"]*a["unit"]*a["price"] + a["cost"] for a in actions if a["event"] == "开仓")
                    signals[-1].update(filled_cost=actual, over_budget=actual > signals[-1]["budget"] + 1e-9)
                positions = opening
                pending = None
            marked = Counter()
            for x in positions:
                price, _ = market.quote(day, x["code"])
                marked[x["group"]] += x["qty"]*x["unit"]*price
            for trade in actions:
                if trade["event"] == "调整":
                    continue
                group = trade["group"]
                amount = trade["qty"]*trade["unit"]*trade["price"] + trade["cost"]
                cash[group] -= amount
                fees[group] += trade["cost"]
                if trade["event"] == "开仓":
                    premiums[day[:4]] += amount
            trades.extend(actions)
            base = shares*spot[day]+income
            c, b = (marked[k]+cash[k] for k in ("collar", "spread"))
            nav = dict(base=base, collar=base+c, spread=base+b, total=base+c+b)
            stress = dict(base=base, collar=base+c-fees["collar"], spread=base+b-fees["spread"],
                          total=base+c+b-sum(fees.values()))
            curve.append(dict(day=day, **nav, stress=stress, income=income, spread_pnl=b,
                              covered=positions[0]["unit"]*positions[0]["qty"] if positions else 0,
                              put_cash=positions[3]["strike"]*positions[3]["unit"]*abs(positions[3]["qty"]) if positions else 0))
            unhedged += int(not positions)
            if i == len(days)-1:
                break
            if positions:
                expiry = positions[0]["expiry"]
                left = bisect_right(calendar, expiry)-bisect_right(calendar, day)
                if expiry > calendar[-1]:
                    require(left+1 > p["roll"], "交易日历未覆盖展期窗口")
                    continue
                if left > p["roll"]:
                    continue
            chain, missing, skipped = market.chain(day, dividends, (p["min_days"], p["max_days"]))
            exclusions.extend(skipped)
            if missing:
                gaps.extend(f"{day} {item}" for item in missing)
                break
            selection = screen(day, spot[day], chain, p)
            winners = selection.pop("candidates")
            legs = winners[0]["legs"] if winners else []
            signals.append(dict(day=day, verified=len(chain), excluded=len(skipped),
                                **selection, codes=[x["code"] for x in legs],
                                budget=p["budget"]*shares*spot[day], estimated_cost=winners[0]["cost"] if winners else None))
            pending = dict(day=day, legs=legs)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            gaps.append(f"{day} · {exc}")
            break
    return dict(curve=curve, trades=trades, signals=signals, gaps=gaps, unhedged=unhedged,
                exclusions=exclusions,
                annual_cost=dict(premiums), fees=sum(fees.values()))


def evaluate(market, result):
    rows = result["curve"]
    if len(rows) < 2:
        return
    rates = {}
    try:
        for offset in range(0, len(rows)-1, 20):
            chunk = rows[offset:offset+20]
            start, end = chunk[0]["day"], chunk[-1]["day"]
            url = f"{SHIBOR}?startDate={start}&endDate={end}&pageSize=30"
            values = market.fetch(url, "https://www.chinamoney.com.cn/chinese/llshibor/")["records"]
            for x in values:
                d = x["showDateCN"]
                require(start <= d <= end and d not in rates, "Shibor 日期冲突")
                rates[d] = positive(x["1M"])/100
        require(all(x["day"] in rates for x in rows[:-1]), "Shibor 序列不完整")
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        result["rate_error"] = f"Shibor 缺失或冲突，暂停夏普比率 · {exc}"
        rates = {}
    result["rates"] = rates
    result["metrics"] = {k: metrics(rows, k, rates) for k in BOOKS}
    stress = [dict(day=r["day"], **r["stress"]) for r in rows]
    result["stress_metrics"] = {k: metrics(stress, k, rates) for k in BOOKS}
