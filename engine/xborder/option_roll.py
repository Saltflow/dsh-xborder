"""Paired, fixed-strike, next-open replay using the single-trade pricing functions."""
import gzip
import json
from datetime import date
from itertools import combinations, product

import numpy as np

from .config import PROJECT_ROOT
from .option_history import drawdown
from .option_market import require
from .option_value import HOLDINGS, UNIT, VERTICALS, holding_price, paths, policy, price

# Same target grid as the December 2026 comparison. Each target is a separate
# experiment, never an instruction to pick the best-performing historical row.
DISTANCES = (0., .025, .05, .075, .10)


def targets():
    for k in HOLDINGS:
        for a, b in product(DISTANCES if k != "protective_put" else [None],
                            DISTANCES if k != "covered_call" else [None]):
            yield k, a, b
    for k in VERTICALS:
        for a, b in combinations(DISTANCES, 2):
            yield k, a, b


def select(w, k, a, b):
    calls = sorted(w["C"], key=lambda x: x["strike"])

    def distance(x, target):
        return abs(x["strike"]/w["spot"]-1-target)

    if k in VERTICALS:
        low, high = min(combinations(calls, 2), key=lambda pair:
                        distance(pair[0], a)**2 + distance(pair[1], b)**2)
        return (low, high) if k == "bear_call" else (high, low)

    def nearest(items, d):
        return min(items, key=lambda x: (distance(x, d), x["code"]))

    return nearest(calls, a) if a is not None else None, nearest(w["P"], -b) if b is not None else None


def signal(w, legs, samples, p, at_open=False):
    # Daily prints are proxies. Do not inspect future marks when deciding.
    def quote(x):
        if x is None:
            return None
        mark = x["premium"]/UNIT if at_open else x["signal_close"]
        return dict(code=x["code"], strike=x["strike"], close=x["signal_close"],
                    bid=mark, ask=mark, lots=None)

    dte = (date.fromisoformat(w["dates"][-1])-date.fromisoformat(w["dates"][1])).days
    fn = price if p["strategy"] in VERTICALS else holding_price
    return fn(p, w["spot"], *map(quote, legs), samples, dte)


def trade(w, samples, k, a, b, p):
    dates = w["dates"]
    record = dict(signal=dates[0], entry=dates[1], expiry=dates[-1])
    if (a is not None and not w["C"]) or (b is not None and k in HOLDINGS and not w["P"]) or (
            k in VERTICALS and len(w["C"]) < 2):
        return dict(record, gap="缺挂牌档位"), None
    legs = select(w, k, a, b)
    used = [x for x in legs if x]
    record.update(codes=[x["code"] for x in used], strikes=[x["strike"] for x in used])
    if any(not x.get("signal_close") for x in used):
        return dict(record, gap="信号日缺成交"), None
    first = signal(w, legs, samples, p)
    if any(x["path"] is None for x in used):
        return dict(record, gap="缺开盘或盯市路径"), None
    second = signal(w, legs, samples, p, True)
    if second is None or not second["funded"]:
        return dict(record, gap="开盘价差越界或超资金上限"), None
    # Both aligned portfolios use the identical opening fill. Recheck the
    # hurdle at the modeled fill without changing spot or the forecast sample.
    passed = first is not None and first["funded"] and first["annual_return"] >= p["hurdle"]
    enter = passed and second["annual_return"] >= p["hurdle"]
    cash = np.zeros(len(w["stock"]))
    for j, x in enumerate(legs):
        if x is None:
            continue
        # Archive stores a short call and a long put. Reverse calls as needed.
        sign = -1 if k in VERTICALS and j == 1 else 1
        cash += sign*np.array(x["path"]) - (p["fee"]+UNIT*p["slip"])
        cash[-1] -= p["fee"]+x["units"]*p["slip"]
    if k in VERTICALS:
        # Independently traded closes can invert a spread. Keep and flag raw marks.
        low, high = sorted(legs, key=lambda x: x["strike"])

        def notional(x, d):
            adj = x.get("adjusted")
            return adj[1] if adj and d >= adj[0] else UNIT*x["strike"]

        record["suspect"] = []
        for i, day in enumerate(dates[1:-1]):
            mark = low["premium"]-low["path"][i]-high["premium"]+high["path"][i]
            if not 0 <= round(mark, 6) <= round(notional(high, day)-notional(low, day), 6):
                record["suspect"].append(day)
    record.update(close_rate=first["annual_return"] if first else None,
                  fill_rate=second["annual_return"], passed=passed, enter=enter,
                  open_need=second["peak"], option_net=float(cash[-1]),
                  close_marks=[x["signal_close"] for x in used],
                  open_marks=[x["premium"]/UNIT for x in used])
    return record, cash


def paired(book, params, band=45):
    daily = book["daily"]
    days = sorted(daily)
    idx = {d: i for i, d in enumerate(days)}
    ws = sorted((w for w in book["windows"] if w["band"] == band), key=lambda w: w["dates"][0])
    require(ws and days[-1] == book["through"], "历史资料不完整")
    start, end = ws[0]["dates"][0], ws[-1]["dates"][-1]
    calendar = days[idx[start]:idx[end]+1]
    close, div = np.array([daily[d] for d in days]).T
    changes = np.log((close[1:]+div[1:])/close[:-1])
    base = UNIT*(close[idx[start]:idx[end]+1] + np.r_[0., div[idx[start]+1:idx[end]+1].cumsum()])
    forecasts = []
    for w in ws:
        dates = w["dates"]
        cut = idx[dates[0]]
        require(days[cut:cut+len(dates)] == dates and close[cut] == w["spot"], "日历或现价冲突")
        forecasts.append(paths(changes[:cut], len(dates)-1))
    for k, a, b in targets():
        p = policy(dict(params, strategy=k))
        trials = [trade(w, samples, k, a, b, p) for w, samples in zip(ws, forecasts)]
        for phase in (0, 1):
            baseline = base if k in HOLDINGS else np.full(len(calendar), float(p["capital"]))
            curves = {name: baseline.copy() for name in ("mechanical", "screened", "gated")}
            ledger = []
            last = -1
            for record, cash in trials:
                if int(record["expiry"][5:7]) % 2 != phase:
                    continue
                ledger.append(record)
                if cash is None:
                    continue
                i = idx[record["entry"]]-idx[start]
                j = i+len(cash)
                require(i >= last, "持仓重叠")
                last = j
                for mode, flag in zip(curves, (True, record["passed"], record["enter"])):
                    if not flag:
                        continue
                    nav = curves[mode]
                    if k in VERTICALS and nav[i-1] < record["open_need"]:
                        record["gap"] = "账户资金不足"
                        break
                    nav[i:j] += cash
                    nav[j:] += cash[-1]
            result = dict(strategy=k, name=(HOLDINGS | VERTICALS)[k], a=a, b=b, phase=phase,
                          start=start, end=end, ledger=ledger, count=len(ledger),
                          gaps=sum("gap" in r for r in ledger),
                          suspect=sum(len(r.get("suspect", [])) for r in ledger),
                          passed=sum(bool(r.get("passed")) for r in ledger),
                          entered=sum(bool(r.get("enter")) for r in ledger))
            if not result["gaps"] and ledger:
                for name, nav in curves.items():
                    result[name] = dict(gain=float(nav[-1]/nav[0]-1), dd=drawdown(nav))
                result["gain_delta"] = result["gated"]["gain"]-result["mechanical"]["gain"]
                result["relief"] = result["mechanical"]["dd"]-result["gated"]["dd"]
            yield result, calendar, curves


def compare(req, source=PROJECT_ROOT / "data/holding_risk.json.gz"):
    t, raw = req["symbol"], req.get("params", {})
    require(set(req) <= {"operation", "action", "params", "symbol"} and t in ("510300", "588000")
            and isinstance(raw, dict) and set(raw) <= {"hurdle", "capital", "fee", "slip", "markup", "method"},
            "仅支持两只 ETF 的离线估值门槛回测")
    p = policy(raw)
    book = json.loads(gzip.decompress(source.read_bytes()))[t]
    rows = [r for r, _, _ in paired(book, raw)]
    missing = sum(bool(r["gaps"]) for r in rows)
    notes = [
        f"约 45 天，单、双数到期月独立滚动。单笔年化门槛 {p['hurdle']:.2%}，估计 {dict(three_max='三者取最低净利', pair_max='长期与60日取低', history='长期', rv20='20日调整', rv60='60日调整')[p['method']]}。"
        "按信号日收盘选档，次日开盘按原预测复核门槛，不达标保留现货或现金。日线代理不保证同步成交。",
        f"固定 1 万份现货，价差本金 {p['capital']} 元，现金不计息。每腿每边 {p['fee']} 元，滑点 {p['slip']} 元/份，保证金上浮 {p['markup']:.1%}。"
        "不模拟融资、追保、补券或实物交割。上交所合约、腾讯标的、东方财富分红、新浪期权日线。",
        "价差两腿收盘未必同步。越界日仍按原始报价盯市，回撤仅作参考。",
        "A/B 为非实值目标距离。持仓组为卖购/买沽，价差为低/高认购。取最近挂牌档，近档为 0%。",
    ]
    return dict(operation="roll", symbol=t, params=raw, rows=rows, start=rows[0]["start"], end=rows[0]["end"],
                notes=notes, status="incomplete" if missing else "ok",
                gaps=[f"{missing} 组存在缺口，未计算该组全程收益"] if missing else [])


def render(o):
    def label(x):
        return "—" if x is None else f"{x:.1%}"

    lines = [f"# {o['symbol']} 门槛回测 {o['start']} 至 {o['end']}", *o["notes"], *o["gaps"]]
    for r in o["rows"]:
        tag = f"{r['name']} A/B {label(r['a'])}/{label(r['b'])} · " + ("单数月" if r["phase"] else "双数月")
        if r["gaps"]:
            lines.append(f"{tag} 缺口 {r['gaps']} 笔，暂停比较")
            continue
        lines.append(f"{tag} 交易 {r['entered']}/{r['count']}，累计收益 机械 {r['mechanical']['gain']:.2%} → 门槛 {r['gated']['gain']:.2%}，"
                     f"最大回撤 {r['mechanical']['dd']:.2%} → {r['gated']['dd']:.2%}")
    return "\n\n".join(lines)
