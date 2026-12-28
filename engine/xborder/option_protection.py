"""ETF protection priced against one specified expiry shock, independent of annual hurdles."""
import gzip
import json
from datetime import date
from itertools import combinations, product
from math import isfinite

import numpy as np

from .config import PROJECT_ROOT
from .option_history import drawdown
from .option_live import quote_note
from .option_market import require
from .option_value import DEFAULT, HOLDINGS, UNIT, VERTICALS, value

NAMES = HOLDINGS | VERTICALS
# User's stress case. Reuse the ordinary per-side cost defaults.
DEFAULTS = dict(exposure=200000, shock=.10, loss=.05, fee=DEFAULT["fee"], slip=DEFAULT["slip"])


def terms(raw):
    require(isinstance(raw, dict) and raw.keys() <= DEFAULTS.keys(), "未知保护参数")
    p = DEFAULTS | raw
    require(all(type(v) in (int, float) and isfinite(v) and v >= 0 for v in p.values())
            and p["exposure"] > 0 and 0 <= p["loss"] < p["shock"] <= 1, "检查敞口、跌幅、允许亏损或费用")
    return p


def pairs(k, calls, puts):
    # Short first, long second. Standard non-ITM strikes in the same expiry.
    if k in VERTICALS:
        for lo, hi in combinations(sorted(calls, key=lambda x: x["strike"]), 2):
            yield (lo, hi) if k == "bear_call" else (hi, lo)
    else:
        yield from product([None] if k == "protective_put" else calls,
                           [None] if k == "covered_call" else puts)


def assess(k, legs, spot, exposure, n, p, field):
    short, long = legs
    put = k in ("protective_put", "collar")
    bid = short[field or "bid"] if short else 0.
    ask = long[field or "ask"] if long else 0.
    if k in VERTICALS:
        width = abs(short["strike"]-long["strike"])
        if not 0 < (bid-ask if k == "bear_call" else ask-bid) < width:
            return None
    cost = 2*n*sum(bool(x) for x in legs)*(p["fee"]+UNIT*p["slip"])
    debit = (ask-bid)*UNIT*n

    def intrinsic(change):
        end = spot*(1+change)
        sold = max(end-short["strike"], 0.) if short else 0.
        held = max((long["strike"]-end)*(1 if put else -1), 0.) if long else 0.
        return (held-sold)*n*UNIT

    shock = p["shock"]
    return settlement(n, spot, exposure, p, debit, cost, intrinsic(-shock),
                      debit+cost-intrinsic(shock), intrinsic(0)-cost-debit)


def settlement(n, spot, exposure, p, debit, cost, payout, upside_cost, flat):
    shock = p["shock"]
    limit = payout-cost-exposure*(shock-p["loss"])
    return dict(n=n, coverage=n*UNIT*spot/exposure, debit=debit, cost=cost, payout=payout,
                limit=limit, stress=-shock*exposure+payout-cost-debit,
                upside_cost=upside_cost, flat=flat,
                relief=payout-cost-debit, meets=debit <= limit)


def choose(k, w, exposure, p, live=False, locked=None, *, respect_depth=True):
    top, pick, tested = None, None, 0
    spot = w["spot"]
    maximum = int(exposure/(spot*UNIT))
    if k in ("covered_call", "collar") and locked is not None:
        maximum = min(maximum, locked//UNIT)
    eligible = comparable = 0
    for legs in pairs(k, w["C"], w["P"]):
        eligible += 1
        if live and any(x and "lots" not in x for x in legs):
            continue
        cap = maximum
        if live and respect_depth:
            for j, leg in enumerate(legs):
                if leg:
                    cap = min(cap, leg["lots"][j])
        elif not live and any(x and not x.get("signal_close") for x in legs):
            continue
        # For fixed strikes both relief and upside cost are linear in lots.
        # Only endpoints and the two integers around the target can win.
        if cap < 1:
            continue
        base = assess(k, legs, spot, exposure, 1, p, None if live else "signal_close")
        if base is None:
            continue
        comparable += 1
        tested += cap
        sizes = {1, cap}
        if base["relief"] > 0:
            threshold = exposure*(p["shock"]-p["loss"])/base["relief"]
            if 0 < threshold <= cap:
                sizes.update(n for n in (int(threshold), int(threshold)+1) if 1 <= n <= cap)
        for n in sorted(sizes):
            row = assess(k, legs, spot, exposure, n, p, None if live else "signal_close")
            # Meet downside first. Of qualifying offers give up the least on an
            # equal rally. Otherwise show the smallest shortfall without trading.
            rank = (not row["meets"], max(0., row["debit"]-row["limit"]), row["upside_cost"], n)
            if top is None or rank < top:
                top, pick = rank, (row, legs)
    counts = dict(eligible=eligible, comparable=comparable) if live else {}
    if pick is None:
        return dict(tested=0, meets=False, **counts), None
    row, legs = pick
    row.update(**counts, tested=tested, codes=[x["code"] for x in legs if x],
               sold=legs[0]["strike"] if legs[0] else None, bought=legs[1]["strike"] if legs[1] else None)
    return row, legs


def replay_one(k, w, p, fixed_shares=None):
    spot, entry, dates = w["spot"], w["open"], w["dates"]
    exposure = p["exposure"] if fixed_shares is None else spot*fixed_shares
    signal, legs = choose(k, w, exposure, p)
    at_open = p["exposure"] if fixed_shares is None else entry*fixed_shares
    record = dict(signal=dates[0], date=dates[1], expiry=dates[-1], spot=spot, entry=entry,
                  exposure=at_open, order=signal, entered=False, reason="收盘未达标")
    delta = np.zeros(len(dates)-1)
    if signal["meets"]:
        n = signal["n"]
        if any(x and not x.get("entry") for x in legs):
            return dict(record, reason="缺开盘价或遇调约", gap=True), None
        fill = assess(k, legs, entry, at_open, n, p, "entry")
        record.update(fill=fill, reason="开盘未达标或价差异常")
        if fill and fill["meets"] and n*UNIT <= (fixed_shares if fixed_shares is not None else at_open/entry):
            record.update(entered=True, reason="已开仓")
            for j, x in enumerate(legs):
                if not x:
                    continue
                path = x["path"] or x.get("partial")
                if path is None:
                    return dict(record, reason="已选合约缺完整盯市路径", gap=True), None
                direction = -1 if k in VERTICALS and j == 1 else 1
                delta += n*(direction*np.array(path, dtype=float)-p["fee"]-UNIT*p["slip"])
                delta[-1] -= n*(p["fee"]+x["units"]*p["slip"])
    record["missing"] = [d for d, x in zip(dates[1:], delta) if np.isnan(x)]
    record.update(net=float(delta[-1]))
    return record, delta


def replay(book, p, band=45):
    daily = book["daily"]
    ws = sorted((w for w in book["windows"] if w["band"] == band), key=lambda x: x["dates"][0])
    first, last = ws[0]["dates"][0], ws[-1]["dates"][-1]
    days = sorted(d for d in daily if first <= d <= last)
    prices, div = np.array([daily[d] for d in days]).T
    shares = p["exposure"]/float(prices[0])
    bare = shares*(prices+np.r_[0., div[1:].cumsum()])
    results = []
    for k, label in NAMES.items():
        trades = []
        for w in ws:
            r, delta = replay_one(k, w, p)
            if delta is not None:
                # Price changes from the entry open, including subsequent distributions.
                size = p["exposure"]/w["open"]
                stock = size*(w["spot"]+np.array(w["stock"])/UNIT)
                base = np.r_[p["exposure"], stock]
                nav = base+np.r_[0., delta]
                r.update(bare_gain=float(base[-1]/base[0]-1), gain=float(nav[-1]/nav[0]-1),
                         bare_dd=drawdown(base[np.isfinite(nav)]), dd=drawdown(nav[np.isfinite(nav)]))
            trades.append(r)
        rows = [x for x in trades if not x.get("gap")]
        summary = {key: float(np.mean([x[key] for x in rows]))
                   for key in ("gain","bare_gain","dd","bare_dd")} if rows else {}
        phases = []
        for phase in (0, 1):
            nav, ledger, end = bare.copy(), [], -1
            for w in ws:
                if int(w["dates"][-1][5:7]) % 2 != phase:
                    continue
                r, delta = replay_one(k, w, p, shares)
                ledger.append(r)
                if delta is None:
                    continue
                start = days.index(r["date"])
                require(start >= end, "持仓重叠")
                end = start+len(delta)
                nav[start:end] += delta
                nav[end:] += delta[-1]
            account = dict(phase=phase, ledger=ledger, entered=sum(r["entered"] for r in ledger))
            if not any(r.get("gap") for r in ledger):
                account.update(gain=float(nav[-1]/bare[0]-1), dd=drawdown(nav[np.isfinite(nav)]),
                               nav=[float(x) if np.isfinite(x) else None for x in nav])
            phases.append(account)
        results.append(dict(strategy=k, name=label, trades=trades, phases=phases,
                            entered=sum(r["entered"] for r in trades), valid=len(rows), **summary))
    return dict(rows=results, dates=days, bare=bare.tolist(), gain=float(bare[-1]/bare[0]-1),
                dd=drawdown(bare), start=first, end=last)


TIERS = {"book": "当前盘口", "target": "目标挂单", "mixed": "混合行权价"}


def mixed_collar(w, p, locked):
    """One integer per contract. Legs share the same depth across all allocations."""
    from scipy.optimize import Bounds, LinearConstraint, milp

    spot, exposure = w["spot"], p["exposure"]
    cap = min(locked // UNIT, int(exposure / (spot * UNIT)))
    legs = [x for side in "CP" for x in w[side] if "lots" in x]
    calls = np.array([x["side"] == "C" for x in legs], dtype=float)
    depth = [x["lots"][0 if x["side"] == "C" else 1] for x in legs]
    # Each single leg contributes its own premium, round-trip friction and payoff.
    parts = [assess("collar", (x, None) if call else (None, x), spot, exposure, 1, p, None)
             for call, x in zip(calls, legs)]
    relief = np.array([a["relief"] for a in parts])
    cost = np.array([a["upside_cost"] for a in parts])
    need = exposure * (p["shock"] - p["loss"])
    constraints = [LinearConstraint(2*calls-1, 0, 0), LinearConstraint(calls, 1, cap)]

    def solve(objective, extra):
        return milp(objective, integrality=1, bounds=Bounds(0, depth),
                    constraints=constraints + extra, options={"mip_rel_gap": 0.0})

    result = solve(cost, [LinearConstraint(relief, need)])
    if result.status == 2:  # infeasible: label the smallest shortfall, never signal a hit
        result = solve(-relief, [])
    require(result.success, "混合领口求解未完成")
    qty = np.rint(result.x).astype(int)
    n = int(calls @ qty)
    require(1 <= n <= cap and sum(qty) == 2*n and np.all((qty >= 0) & (qty <= depth)),
            "混合领口张数或深度不符")
    used = [(leg, int(count)) for leg, count in zip(legs, qty) if count]
    def total(key):
        return sum(int(count) * part[key] for part, count in zip(parts, qty))
    row = settlement(n, spot, exposure, p, total("debit"), total("cost"), total("payout"),
                     total("upside_cost"), total("flat"))
    return row, used


def collar_plans(w, p, locked, book, pick):
    if not pick:
        return {}
    target, pair = choose("collar", w, p["exposure"], p, True, locked, respect_depth=False)
    mixed, used = mixed_collar(w, p, locked)
    plans = {}
    for tier, row, allocation in (
        ("book", book, [(leg, book["n"]) for leg in pick]),
        ("target", target, [(leg, target["n"]) for leg in pair]),
        ("mixed", mixed, used),
    ):
        legs = []
        for x, qty in allocation:
            short = x["side"] == "C"
            legs.append(dict(code=x["code"], side=x["side"], strike=x["strike"], n=qty,
                             price=x["bid" if short else "ask"], depth=x["lots"][0 if short else 1],
                             stamp=x["stamp"]))
        waiting = any(x["n"] > x["depth"] for x in legs)
        plans[tier] = dict(row, tier=tier, label=TIERS[tier], legs=legs, waiting=waiting,
                           upside=p["exposure"]*p["shock"]-row["upside_cost"],
                           buffer=row["limit"]-row["debit"])
    return plans


def plan_text(plan):
    legs = "，".join(f"{'卖购' if x['side']=='C' else '买沽'} {x['strike']} ×{x['n']}张"
                    f"（{x['code']}，{x['price']:.4f}，一档 {x['depth']} 张，{x['stamp'][11:]}）"
                    for x in plan["legs"])
    result = "达标" if plan["meets"] else "未达标"
    if plan["waiting"]:
        result += "，深度不足，须等待成交"
    return (f"**{plan['label']}** · {result} · {legs}。净付 {plan['debit']:.2f}，上限 {plan['limit']:.2f}，"
            f"摩擦 {plan['cost']:.2f}，余量 {plan['buffer']:.2f}，"
            f"下跌盈亏 {plan['stress']:.2f}，上涨盈亏 {plan['upside']:.2f} 元。")


def quotes(market, p, locked):
    snap = value(dict(symbol=market.symbol, params={"strategy": "holdings"}), market, chain_only=True)
    require("spot" in snap and snap.get("next"), "缺少标准合约或标的价格")
    rows = []
    omitted = []
    spot = snap["spot"]
    for expiry in sorted({x["expiry"] for x in snap["chain"]}):
        days = (date.fromisoformat(expiry)-date.fromisoformat(snap["next"])).days
        if not DEFAULT["first"] <= days <= DEFAULT["last"]:
            continue
        group = dict(spot=spot, C=[], P=[])
        for x in snap["chain"]:
            if x["expiry"] == expiry and (x["strike"] >= spot if x["side"] == "C" else x["strike"] <= spot):
                group[x["side"]].append(x)
                if "reason" in x:
                    omitted.append(x["code"])
        for k, name in NAMES.items():
            row, pick = choose(k, group, p["exposure"], p, True, locked)
            if k == "collar":
                row["plans"] = collar_plans(group, p, locked, row, pick)
            if row["tested"]:
                row["quote_note"] = quote_note(snap, row["codes"])
            rows.append(dict(row, name=name, strategy=k, expiry=expiry))
    require(rows, "期限内缺合约")
    details = {k: snap[k] for k in ("sampling", "history_end", "quote_time", "observed_at", "source", "max_age_seconds", "chain", "reference_time", "quote_policy") if k in snap}
    return dict(end=snap["end"], spot=spot, rows=rows, locked=locked, omitted=omitted, **details)


def protect(req, market, source=PROJECT_ROOT / "data/holding_risk.json.gz"):
    t, mode = req["symbol"], req.get("mode", "history")
    require(t in ("510300", "588000") and mode in ("history", "quote") and
            set(req) <= {"action", "operation", "params", "symbol", "mode", "locked"}, "检查保护标的和模式")
    p = terms(req.get("params", {}))
    notes = ["每腿一张起，名义覆盖不超过敞口。同到期日标准非实值合约，达标后优先选对称上涨时让利最少者。",
             "到期压力目标不限制期间回撤或更深跌幅。等效敞口另有跟踪偏差。净付上限为负表示至少要收取相应权利金。",
             f"每张每边手续费 {p['fee']} 元，滑点每份 {p['slip']} 元，计双边。"]
    if mode == "quote":
        locked = req.get("locked", 0)
        require(type(locked) is int and locked >= 0 and market.symbol == t, "检查标的和可锁定份额")
        out = quotes(market, p, locked)
        if out.get("sampling") == "intraday":
            notes.append(f'盘中 {out["source"]} {out["quote_time"]}，按当天开仓。')
        notes.append(f"可锁定 {locked} 份。30–60 天，卖取买一、买取卖一，逐腿检查深度。主表按当前盘口。")
        notes.append("领口三档均受敞口及可锁份额约束。目标挂单按一档价估算，可超过挂单量；"
                     "混合档可拆分行权价，同一合约只计一次深度。余量为净付上限减报价，未保证成交。")
        notes.append(out["quote_policy"])
        if out["omitted"]:
            notes.append(f"排除 {len(out['omitted'])} 个缺有效双边报价的标准合约，详见 JSON omitted。")
        gaps = [] if any(r["tested"] for r in out["rows"]) else ["无可比保护组合，请检查盘口、敞口和可锁定份额"]
    else:
        require("locked" not in req, "历史回放按足额持有对应 ETF 建模")
        book = json.loads(gzip.decompress(source.read_bytes()))[t]
        out = replay(book, p)
        notes.extend(["约 45 天。单笔每次按输入敞口，连续组按期初等值 ETF 份额持有。到期月单双分开，无合格单则裸持。",
                      "以上交所合约表、腾讯 ETF 日线、东方财富分红、新浪期权日线回放。收盘选档，次日开盘原单复核，计分红及调约。",
                      "假设足额持有 ETF，期权盈亏单列。未验证多张同步成交、授信、追保和调约补券。现金不计息。缺报价日不补价，观察回撤可能低估。"])
        gaps = sorted({d for row in out["rows"] for r in row["trades"]+[x for a in row["phases"] for x in a["ledger"]]
                       for d in r.get("missing", [])})
        if any(r.get("gap") for row in out["rows"] for r in row["trades"]+[x for a in row["phases"] for x in a["ledger"]]):
            gaps.append("存在缺开盘或结算路径，暂停受影响的连续组")
    return dict(out, symbol=t, mode=mode, operation="protect", params=p, notes=notes,
                gaps=gaps, status="incomplete" if gaps else "ok")


def render(o):
    p = o["params"]
    lines = [f"# {o['symbol']} 保护估值 · {o['end']} · 敞口 {p['exposure']} 元，跌 {p['shock']:.1%} 最多亏 {p['loss']:.1%}",
             *o["notes"], *(f"资料缺口 {g}" for g in o["gaps"])]
    for r in o["rows"]:
        if o["mode"] == "quote":
            line = f"{r['expiry']} {r['name']} "
            if r["tested"]:
                line += (f"{r['n']} 组 {r['codes']} 净付 {r['debit']:.2f}，上限 {r['limit']:.2f}，"
                         f"压力盈亏 {r['stress']:.2f}，上涨让利 {r['upside_cost']:.2f}，达标 {r['meets']}")
            lines.append(line + " " + r.get("quote_note", "") if r["tested"] else line+"无可用组合")
            lines.extend(plan_text(plan) for plan in r.get("plans", {}).values())
        else:
            lines.append(f"## {r['name']} · 开仓 {r['entered']}/{len(r['trades'])}")
            if r["valid"]:
                lines.append(f"平均收益 {r['bare_gain']:.2%} → {r['gain']:.2%}，平均最大回撤 {r['bare_dd']:.2%} → {r['dd']:.2%}")
            for a in r["phases"]:
                if "gain" in a:
                    lines.append(("单" if a["phase"] else "双")+f"数月累计收益 {o['gain']:.2%} → {a['gain']:.2%}，回撤 {o['dd']:.2%} → {a['dd']:.2%}")
    return "\n\n".join(lines)
