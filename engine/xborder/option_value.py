"""SSE single-trade option values. Conditional entry hurdles, not execution forecasts."""

import gzip
import json
import re
from datetime import date, datetime, timedelta
from itertools import combinations, product
from math import isfinite

import numpy as np

from .config import PROJECT_ROOT
from .option_history import attach_history, history_text
from .option_live import CN, MAX_AGE, check_book, listed, quote_note, spot_quote
from .option_market import positive, require, sessions
from .option_sessions import NOTICE

RULE = "https://www.sse.com.cn/lawandrules/sselawsrules2025/option/c/c_20250610_10781452.shtml"
SPEC = "https://www.sse.com.cn/lawandrules/sselawsrules2025/option/c/c_20250611_10781547.shtml"
UNIT = 10000  # SSE standard M only. CXSJC unlocks after T-2 close.
UNLOCK = 2
# ETF inception years bound the same unadjusted history as the 2026-12-27 replay.
START = {"510300": "2012-05-28", "588000": "2020-11-16"}
METHODS = dict(history="长期历史", rv20="20日波动调整", rv60="60日波动调整",
               pair_max="长期与60日取大", three_max="三者取大")
VERTICALS = {"bear_call": "认购熊市价差", "bull_call": "认购牛市价差"}
HOLDINGS = {"covered_call": "备兑", "protective_put": "保护性认沽", "collar": "领口"}
# Example moves affect only the payoff display. Preserve CLI's original spread default.
DEFAULT = dict(capital=25000, hurdle=0.05, markup=0.20,
               fee=2, slip=0.0001, first=30, last=60, method="three_max",
               strategy="bear_call", moves=[-.2, -.1, -.05, 0, .05, .1, .2])


def policy(raw):
    require(isinstance(raw, dict) and raw.keys() <= DEFAULT.keys(), "估值参数未知")
    p = DEFAULT | raw
    require(
        all(type(v) in (float, int) and isfinite(v) and v >= 0
            for k, v in p.items() if k not in ("method", "strategy", "moves"))
        and isinstance(p["strategy"], str)
        and p["strategy"] in (*HOLDINGS, "holdings", *VERTICALS)
        and isinstance(p["moves"], list) and p["moves"]
        and all(type(x) in (float, int) and isfinite(x) and x >= -1 for x in p["moves"])
        and isinstance(p["method"], str) and p["method"] in METHODS
        and all(type(p[k]) is int for k in ("first", "last"))
        and p["capital"] > 0 and 1 <= p["first"] <= p["last"],
        "检查策略、情景涨跌幅（不低于 -100%）、估计方法、本金、天数或费率",
    )
    return p


def inventory(m, ids, day, out):
    strategy = out.get("policy", {}).get("strategy", "bear_call")
    sides = "P" if strategy == "protective_put" else "C" if strategy in ("covered_call", *VERTICALS) else "CP"
    contracts = {k: v for k, v in ids.items() if v[6] in sides and v[11] == "M"}
    out["omitted"] = [v for v in ids.values() if v[6] in sides and v[11] != "M"]
    if not contracts:
        return
    url = "https://hq.sinajs.cn/list=" + ",".join("CON_OP_" + c for c in ids)
    live = bool(getattr(m, "live_day", None))
    if live:
        url = url.replace("list=", f"list=sh{m.symbol},")
    if live and getattr(m, "quote_raw", None):
        raw = m.quote_raw
    else:
        raw = m.fetch(url, "https://stock.finance.sina.com.cn/", lambda x: x.decode("gb18030"),
                  **({"live": True} if live else {}))
        if live:
            m.quote_raw, m.quote_received = raw, datetime.now(CN)
    ref = datetime.fromisoformat(day + " 15:00:00").replace(tzinfo=CN)
    if live:
        out.update(spot_quote(raw, m.symbol, day, m.quote_received))
        ref = datetime.fromisoformat(out["quote_time"])
    received = m.quote_received if live else ref
    out.update(max_age_seconds=MAX_AGE.seconds, reference_time=ref.isoformat())
    out["quote_policy"] = (f"同批期权逐腿核对，距{'采样' if live else '15:00 收盘'}不超过 "
                           f"{MAX_AGE.seconds // 60} 分钟，双边至少一张。各腿时间可能不同，成交前须复核。")
    out.setdefault("notes", []).append(out["quote_policy"])
    rows = re.findall(r'var hq_str_CON_OP_(\d+)="([^"]*)"', raw)
    require(len(rows) == len(dict(rows)) and rows, "盘口缺失或重复")
    by_code = dict(rows)
    for code, name in contracts.items():
        a = by_code.get(code, "").split(",")
        k = int(name[12:]) / 1000
        leg = dict(code=code, name=name, side=name[6], strike=k)
        out["chain"].append(leg)
        if len(a) < 47:
            leg["reason"] = "缺合约条款"
            continue
        expiry = date.fromisoformat(a[46])
        require(
            a[36] == m.symbol
            and a[43] == "M"
            and a[45] == name[6]
            and positive(a[7]) == k
            and expiry.strftime("%y%m") == name[7:11]
            and (expiry >= m.live_day if live else expiry > m.today),
            f"合约身份或到期月冲突 {code}",
        )
        first = expiry.replace(day=1)
        fourth_wed = first + timedelta(days=(2 - first.weekday()) % 7 + 21)
        require(
            expiry >= fourth_wed and sessions(fourth_wed, expiry) == [a[46]],
            f"到期日与第四个周三顺延规则冲突 {code}",
        )
        leg.update(expiry=a[46], stamp=a[32])
        try:
            check_book(leg, a, ref, received)
        except ValueError as exc:
            leg["reason"] = str(exc)


def margin(s, k, premium, p):
    # SSE ETF short call formula, substitute short call close for unknown settlement.
    return (
        UNIT
        * (1 + p["markup"])
        * (premium + np.maximum(0.12 * s - np.maximum(k - s, 0), 0.07 * s))
    )


def history(m, day):
    start = START[m.symbol]
    dates = sessions(date.fromisoformat(start), m.today)
    px = m.spot(start, day)
    div = m.dividends(start, day)
    require(set(px) == set(dates) and dates[-1] == day
            and all(d in px for d in div if start < d <= day), "上市以来日线或分红缺失")
    returns = [np.log((px[d] + div.get(d, 0)) / px[prev]) for prev, d in zip(dates, dates[1:])]
    return px[day], dates, np.array(returns)


def paths(returns, horizon):
    # Match the common sample of the five OOS methods. Each historical volatility
    # uses only observations up to that window's start, never its subsequent move.
    starts = np.arange(60, len(returns) - horizon + 1)
    require(starts.size, "历史不足以计算同期限赔付")
    curve = np.r_[0., returns.cumsum()]
    move = curve[starts + horizon] - curve[starts]
    samples = {"history": np.exp(move)}
    for n in (20, 60):
        vol = np.lib.stride_tricks.sliding_window_view(returns, n).std(axis=1, ddof=1)
        require(np.all(vol > 0), "历史波动率为零，无法比较五种方法")
        samples[f"rv{n}"] = np.exp(move * vol[-1] / vol[starts - n])
    return samples


def price(p, spot, sell, buy, paths_by_method, dte):
    bull = p["strategy"] == "bull_call"
    k, high = sorted((sell["strike"], buy["strike"]))
    require(sell["strike"] == (high if bull else k), "认购价差方向冲突")
    width = round((high-k) * UNIT, 6)
    credit = round((sell["bid"] - buy["ask"]) * UNIT, 6)
    if not 0 < (-credit if bull else credit) < width:
        return None
    paid = {name: np.clip(spot * path - k, 0, high-k) * UNIT
            for name, path in paths_by_method.items()}
    estimates = {name: float(x.mean()) for name, x in paid.items()}
    pool = {"pair_max": ["history", "rv60"], "three_max": list(paid)}
    method = p["method"]
    conservative = min if bull else max
    chosen = conservative(pool.get(method, [method]), key=estimates.get)
    for name, keys in pool.items():
        estimates[name] = conservative(estimates[x] for x in keys)
    payout = estimates[chosen]
    # Keep new premium segregated. Estimate the unlock reserve at today's close.
    solo = float(margin(spot, sell["strike"], sell["close"], p))
    locked = 0. if bull else width * (1+p["markup"])
    reserve = max(0., solo-locked)
    opening = solo + buy["ask"]*UNIT + 2*(p["fee"]+p["slip"]*UNIT)
    peak = max(opening, locked+reserve)
    # One group's current funding requirement, not idle capital or future peak margin.
    target = peak * p["hurdle"] * dte / 365
    cost = 4 * (p["fee"] + UNIT * p["slip"])
    profits = {key: credit + (amount if bull else -amount) - cost for key, amount in estimates.items()}
    annual = {key: profit / peak * 365 / dte for key, profit in profits.items()}
    required = {key: amount + cost + target for key, amount in estimates.items()}
    alternatives = {key: x-target for key, x in profits.items()}
    if bull:
        # Hold short bid and its margin fixed. Vary the low call ask: increasing
        # the debit increases both entry cost and the capital earning the hurdle.
        required = {key: -credit + edge/(1+p["hurdle"]*dte/365)
                    for key, edge in alternatives.items()}
    # Quantiles of net P&L, not of the underlying or of pooled methods.
    # Keep the very same distribution that produced the selected mean.
    outcomes = credit - cost + (paid[chosen] if bull else -paid[chosen])
    p10, p90 = np.quantile(outcomes, [.1, .9])
    return dict(sell=sell["code"], buy=buy["code"], low=k, high=high, credit=credit,
                sell_premium=round(sell["bid"] * UNIT, 6), buy_premium=round(buy["ask"] * UNIT, 6),
                short_margin_estimate=solo, p10=float(p10), p90=float(p90),
                bid=sell["bid"], ask=buy["ask"],
                depth=min(sell["lots"][0], buy["lots"][1]) if sell["lots"] and buy["lots"] else None,
                method_edges=alternatives, passing_methods=sum(x >= 0 for x in alternatives.values()),
                payout=payout, estimates=estimates, chosen=chosen, samples=len(paid[chosen]),
                required=required[method], allowed=target+cost-credit if bull else credit-cost-target, edge=alternatives[method],
                locked=locked, reserve=reserve, opening=opening, peak=peak,
                funded=peak <= p["capital"], target=target, cost=cost,
                method_net=profits, method_annual=annual, method_required=required,
                holding_return=profits[method] / peak, annual_return=annual[method],
                option_limit=(0 if bull else width)-credit+cost, net=profits[method],
                loss=float((outcomes < 0).mean()))


def holding_price(p, spot, call, put, samples, dte):
    """One existing lot; lock the entire lot when writing a call. No premium recycling."""
    stock = spot * UNIT
    legs = [x for x in (call, put) if x]
    cost = 2 * len(legs) * (p["fee"] + UNIT * p["slip"])
    premium = put["ask"] * UNIT if put else 0.
    credit = (call["bid"] * UNIT if call else 0.) - premium
    opening = premium + cost / 2
    peak = stock + opening
    rate = p["hurdle"] * dte / 365

    def payoff(move):
        end = spot * (1 + move)
        short = np.maximum(end - call["strike"], 0) if call else 0.
        long = np.maximum(put["strike"] - end, 0) if put else 0.
        return stock * move + (long - short) * UNIT + credit - cost

    profits = {k: payoff(x-1) for k, x in samples.items()}
    means = {k: float(x.mean()) for k, x in profits.items()}
    chosen = {k: k for k in profits}
    chosen["pair_max"] = min(("history", "rv60"), key=means.get)
    chosen["three_max"] = min(means, key=means.get)
    method = p["method"]
    key = chosen[method]
    net = {k: means[v] for k, v in chosen.items()}
    edges = {k: v - peak * rate for k, v in net.items()}
    # Change the call bid with put ask fixed. Put alone: each extra yuan paid
    # costs one yuan of profit AND raises the capital base by one yuan.
    required = {k: credit - v / (1 if call else 1 + rate) for k, v in edges.items()}
    annual = {k: v / peak * 365 / dte for k, v in net.items()}
    bare = {k: stock * float((samples[v]-1).mean()) for k, v in chosen.items()}
    scenarios = []
    for x in p["moves"]:
        total = float(payoff(x))
        scenarios.append(dict(change=x, spot=spot*(1+x), stock=stock*x,
                              overlay=total-stock*x, net=total))
    return dict(sell=call["code"] if call else None, buy=put["code"] if put else None,
                bid=call["bid"] if call else None, ask=put["ask"] if put else None,
                call=call["strike"] if call else None, put=put["strike"] if put else None,
                upside=call["strike"]/spot-1 if call else None,
                downside=put["strike"]/spot-1 if put else None,
                depth=min(x["lots"][0 if x is call else 1] for x in legs) if all(x["lots"] for x in legs) else None,
                shares=UNIT, stock_value=stock, pledged=UNIT if call else 0,
                opening=opening, peak=peak, funded=opening <= p["capital"],
                cost=cost, credit=credit, required=required[method], target=peak*rate,
                net=net[method], stock_net=bare[method], overlay=net[method]-bare[method],
                annual_return=annual[method], holding_return=net[method]/peak,
                edge=edges[method], method_edges=edges, method_required=required,
                method_annual=annual, method_net=net, method_stock=bare, chosen=key,
                samples=len(profits[key]), loss=float((profits[key] < 0).mean()),
                max_loss=max(0., -float(payoff(-1))), drawdown=None, scenarios=scenarios)


def grid(out, legs, days, returns):
    expiry = legs[0]["expiry"]
    exp = date.fromisoformat(expiry)
    p, spot = out["policy"], out["spot"]
    dte = (exp-days[0]).days
    if not p["first"] <= dte <= p["last"]:
        return
    require(exp in days, "到期日未核实")
    horizon = days.index(exp)+1
    samples = paths(returns, horizon)
    calls = [x for x in legs if x.get("side", "C") == "C" and x["strike"] >= spot]
    puts = [x for x in legs if x.get("side") == "P" and x["strike"] <= spot]
    choices = {"bull_call": ((b, a) for a, b in combinations(calls, 2)), "bear_call": combinations(calls, 2), "covered_call": product(calls, [None]),
               "protective_put": product([None], puts), "collar": product(calls, puts)}
    for strategy in out["strategies"]:
        count = len(out["priced"])
        pairs = 0
        for sell, buy in choices[strategy]:
            pairs += 1
            if (sell and "bid" not in sell) or (buy and "ask" not in buy):
                continue
            if strategy in VERTICALS:
                require(horizon > UNLOCK+1, "期限不足")
                row = price(p, spot, sell, buy, samples, dte)
                if not row:
                    continue
                row["unlock"] = str(days[horizon-1-UNLOCK])
            else:
                row = holding_price(p, spot, sell, buy, samples, dte)
            out["priced"].append(dict(row, strategy=strategy, expiry=expiry, exit=expiry,
                                      entry=str(days[0]), horizon=horizon, dte=dte))
        out["months"].append(dict(expiry=expiry, strategy=strategy, pairs=pairs,
                                  synchronized=len(out["priced"])-count))
        out["evaluated"] += pairs


def attach_drawdowns(out, source=PROJECT_ROOT / "data/spread_risk.json.gz"):
    """Match before excluding invalid paths. The risk archive never ranks trades."""
    try:
        book = json.loads(gzip.decompress(source.read_bytes()))[out["symbol"]]
        through = book["through"]
        if through > out["end"]:
            raise ValueError("future sample")
        out["risk_through"] = through
        for trade in out["priced"]:
            low, high = (trade[k] / out["spot"] for k in ("low", "high"))
            samples = book.get(str(trade["dte"]), {})
            valid = []
            for day, group in samples.items():
                def distance(row):
                    return (row[0]-low)**2 + (row[1]-high)**2

                path = min(group, key=distance)[3 if trade.get("strategy") == "bull_call" else 2]
                if path is not None:
                    valid.append(path)
            worst = max(valid, default=None, key=lambda path: path[0])
            trade["drawdown"] = dict(count=len(valid), excluded=len(samples)-len(valid),
                                     fraction=worst[0] if worst else None,
                                     peak=worst[1] if worst else None, trough=worst[2] if worst else None)
        out["risk_note"] = (
            f"认购垂直价差按买卖方向分别计算历史回撤，样本截至 {through}，据上交所合约、腾讯标的与新浪期权日线离线统计。"
            "同期限按两腿相对行权价最近匹配，剔除缺价或异常，日终毛回撤除以当时行权价差宽度。"
            "仅供参照，不是未来亏损上限。"
        )
    except (OSError, EOFError, KeyError, ValueError, IndexError, TypeError):
        out["risk_through"] = None
        out["risk_note"] = "回撤资料缺失、格式异常或超出报价日期，暂停回撤展示，不影响单笔估值。"
        for trade in out["priced"]:
            trade["drawdown"] = None


def risk_text(row):
    risk = row["drawdown"]
    if risk is None:
        return "历史回撤不可用"
    value = f'{risk["fraction"]:.2%}（{risk["peak"]} 至 {risk["trough"]}）' if risk["count"] else "无有效窗口"
    return f'历史最大毛回撤占宽度 {value}，有效 {risk["count"]}，排除 {risk["excluded"]}'


def value(req, m, *, chain_only=False):
    require(
        req["symbol"] == m.symbol
        and m.symbol in START
        and set(req) <= {"symbol", "operation", "params", "action", "refresh"},
        "仅支持两只指定ETF单笔估值",
    )
    p = policy(req.get("params", {}))
    live_day = getattr(m, "live_day", None)
    day = str(live_day or m.today)
    if not hasattr(m, "trade_ids"):
        ids = m.ids(str(m.today), inventory=True)
        m.trade_ids = listed(m, ids) if live_day else ids
    ids = m.trade_ids
    out = dict(
        operation="value",
        symbol=m.symbol,
        status="no_solution",
        end=day,
        policy=p,
        receipts=m.receipts,
        listed=len(ids),
        gaps=[],
        chain=[],
        months=[],
        strategies=list(HOLDINGS) if p["strategy"] == "holdings" else [p["strategy"]],
        model="option-trade/3", methods=METHODS if p["strategy"] == "bear_call" else
        METHODS | dict(pair_max="长期与60日取低", three_max="三者取低"), passing=0,
        evaluated=0,
        funded=0,
        priced=[],
        candidate=None,
        notes=[SPEC if m.symbol == "510300" else
               "https://www.sse.com.cn/assortment/options/contract/c/c_20230602_5722081.shtml", RULE, NOTICE],
    )
    if not ids:
        return dict(
            out, reason="no_contracts", summary="当日上交所风险指标全表未列该标的合约"
        )
    if live_day:
        out.update(sampling="intraday", history_end=str(m.today))
        out["notes"].append(f"盘中估值，合约按 {m.today} 清单及当日调整和新挂，"
                            f"历史截至 {m.today}。ETF 和期权同批采样，按当日开仓至到期估算。")
    inventory(m, ids, day, out)
    legs = [leg for leg in out["chain"] if "expiry" in leg]
    if len(legs) != len(out["chain"]) or not legs:
        return dict(
            out,
            status="incomplete",
            reason="terms",
            summary="期权条款不完整",
            gaps=["缺少标准合约或到期日"],
        )
    if not hasattr(m, "trade_history"):
        m.trade_history = history(m, str(m.today))
    s, dates, returns = m.trade_history
    out["start"] = dates[0]
    if not live_day:
        out["spot"] = s
    else:
        out["notes"].append(f'{out["source"]} {out["quote_time"]}。卖腿最新成交价代理结算价。')
    expiries = sorted({leg["expiry"] for leg in legs})
    days = [
        date.fromisoformat(d)
        for d in sessions(m.today + timedelta(days=1), date.fromisoformat(expiries[-1]))
    ]
    require(days, "没有可用交易日")
    out["next"] = str(days[0])
    if chain_only:
        return out
    for expiry in expiries:
        group = sorted((x for x in legs if x["expiry"] == expiry), key=lambda x: x["strike"])
        require(len({(x.get("side", "C"), x["strike"]) for x in group}) == len(group), "标准行权价重复")
        grid(out, group, days, returns)
    out["coverage"] = {}
    for key in out["strategies"]:
        selected = [x for x in out["priced"] if x["strategy"] == key]
        out["coverage"][key] = dict(label=(HOLDINGS | VERTICALS)[key], priced=len(selected),
            evaluated=sum(m["pairs"] for m in out["months"] if m["strategy"] == key),
            passing=sum(r["funded"] and r["edge"] >= 0 for r in selected))
    out["priced"].sort(key=lambda x: (x["funded"], x["annual_return"], x["edge"]), reverse=True)
    out["funded"] = sum(x["funded"] for x in out["priced"])
    if not out["priced"]:
        if out["evaluated"]:
            return dict(
                out,
                status="incomplete",
                reason="quotes",
                summary="无可比组合",
                gaps=["缺有效双边报价或净收付异常"],
            )
        return dict(out, reason="dates", summary="拟开仓日无符合期限和行权价的组合")
    if p["strategy"] in VERTICALS:
        attach_drawdowns(out)
    else:
        out["notes"].append("https://www.sse.com.cn/lawandrules/sselawsrules2025/option/c/c_20250610_10781448.shtml")
        out["risk_note"] = "按已有 10,000 份、足额锁券估算，现货计入占用。预测按到期计损，未模拟未来调约、盘中交易或交割资金。" + attach_history(out)

    passing = [r for r in out["priced"] if r["funded"] and r["edge"] >= 0]
    out["passing"] = len(passing)
    if not passing:
        return dict(
            out, reason="hurdle", summary="可核对组合均未同时满足资金和收益要求"
        )
    pick = passing[0]
    pick["quote_note"] = quote_note(out, [pick["sell"], pick["buy"]])
    out["notes"].append(pick["quote_note"])
    return dict(
        out,
        status="ok",
        reason="conditional",
        candidate=passing[0],
        summary="有条件达标的观察项，开仓前须按新盘口和实际保证金复核",
    )


def quote_label(o):
    return "盘中 " + o["quote_time"][11:19] if o.get("sampling") == "intraday" else "收盘"


def holding_report(o):
    p = o["policy"]
    lines = [f"# {o['symbol']} 已持有 10,000 份 · {o['end']} {quote_label(o)}", o["summary"]]
    if o.get("next"):
        lines.extend([
            f"ETF {o['spot']} · 拟开仓 {o['next']} · {p['first']}–{p['last']} 天。每腿一张非实值标准合约，同批盘口卖取买一、买取卖一。持有至到期。",
            f"目标年化 {p['hurdle']:.2%} · 新增现金上限 {p['capital']} 元。占用 = 现货市值 + 买沽支出 + 开仓摩擦，卖购款不抵预留。每腿每次 {p['fee']} 元及每份滑点 {p['slip']} 元，计双边。",
            f"{o['start']} 起滚动同期限含息涨跌代理到期价格变化。20/60日法按当前与窗口起点波动比缩放对数收益。{o['methods'][p['method']]}按组合净利选择，同一路径比较裸持。",
            "单笔年化 = (裸持盈亏 + 期权净增益) ÷ 占用 × 365 ÷ 天数。门槛按卖购报价变化、买沽报价固定反解，单买沽时联动占用。正数为最低净收，负数为最多净付。达标不代表跑赢裸持。",
            o.get("risk_note", "无可比组合。")])
        for v in o["coverage"].values():
            lines.append(f"{v['label']} · 可比 {v['priced']}/{v['evaluated']}，达标 {v['passing']}")
        for r in o["priced"]:
            legs = (f"卖购 {r['call']}（{r['sell']}）" if r["sell"] else "") + (f"买沽 {r['put']}（{r['buy']}）" if r["buy"] else "")
            cases = "，".join(f"{a['change']:+.2%} 时 {a['net']:+.2f}" for a in r["scenarios"])
            lines.append(
                f"- {HOLDINGS[r['strategy']]} {r['expiry']} {legs} · 净收付 {r['credit']:+.2f}，门槛 {r['required']:+.2f} 元。"
                f"裸持 {r['stock_net']:+.2f}，期权增益 {r['overlay']:+.2f}，组合 {r['net']:+.2f}，年化 {r['annual_return']:.2%}。"
                f"新增现金 {r['opening']:.2f}，总占用 {r['peak']:.2f}，最大亏损 {r['max_loss']:.2f}。{history_text(r)} 到期组合净利（元） {cases}")
    return "\n\n".join(lines + o["gaps"] + o["notes"])


def render(o):
    if o["policy"]["strategy"] not in VERTICALS:
        return holding_report(o)
    p = o["policy"]
    bull = p["strategy"] == "bull_call"
    lines = [f"# {o['symbol']} {VERTICALS[p['strategy']]} · {o['end']} {quote_label(o)}", o["summary"]]
    if o.get("next"):
        lines.extend([
            f"ETF {o['spot']} · 拟开仓 {o['next']} · 可比 {len(o['priced'])}/{o['evaluated']} · 资金可覆盖 {o['funded']} · 达标 {o['passing']}。",
            f"单笔估值 v3（2026-12-27 研究假设）· 可用上限 {p['capital']} 元，目标年化 {p['hurdle']:.2%}，保证金上浮 {p['markup']:.1%}。",
            f"拟开仓距到期 {p['first']}–{p['last']} 天，标准非实值认购一组，无现货。卖取买一，买取卖一，两腿均须有双边深度。其余组合不评价。",
            f"{o['methods'][p['method']]} · {o['start']} 起含息历史，预留前60日计算波动。按收盘至到期的交易日数滚动，等权平均到期内在价差。保守口径取较低净利。历史频率不保证未来。",
            "20日和60日法按近期波动率与历史窗口起点波动率之比缩放对数收益。两种合并估计复用这些估计，不是独立信号。",
            "买低卖高按预计到期收入扣净付和摩擦，最高可付固定卖腿报价并联动买腿资金反解。" if bull else
            "卖低买高按净收扣赔付和摩擦。最低应收 = 预计赔付 + 摩擦 + 目标净利。",
            "单笔占用取开仓需求与组合保证金加预留中的较大者。单笔期望年化 = 净利 / 单笔占用 × 365 / 天数。",
            f"每腿每次 {p['fee']} 元及每份 {p['slip']} 元滑点。可用上限只检查资金是否足够。",
            o.get("risk_note", "无可比组合，未计算回撤。"),
            "到期前第二个交易日日终解除，按卖腿最新成交价代理结算价，预留其保证金超出组合部分。未模拟盘中追保、未来调约及实物交收。开仓须重核价格与资金。",
        ])
        lines.extend(f"{m['expiry']} 可比 {m['synchronized']}/{m['pairs']}" for m in o["months"])
        for r in o["priced"]:
            detail = (f"卖收 {r['sell_premium']:.2f}，买付 {r['buy_premium']:.2f}，"
                      f"卖腿保证金估计 {r['short_margin_estimate']:.2f}，"
                      f"到期净利 P10 / P90 为 {r['p10']:.2f} / {r['p90']:.2f}。")
            if bull:
                lines.append(
                    f"- {r['expiry']} 买 {r['low']}（{r['buy']}）卖 {r['high']}（{r['sell']}）"
                    f"{detail}净付 {-r['credit']:.2f}，最高可付 {r['required']:.2f}（非正则无可接受正价），"
                    f"预计到期收入 {r['payout']:.2f}，摩擦 {r['cost']:.2f}，净利 {r['net']:.2f}，"
                    f"年化 {r['annual_return']:.2%}，占用 {r['peak']:.2f}，组合保证金 {r['locked']:.2f}，"
                    f"解除预留 {r['reserve']:.2f}，最大亏损 {r['option_limit']:.2f}。{risk_text(r)}。")
                continue
            lines.append(
                f"- {r['expiry']} 卖 {r['low']}（{r['sell']}）买 {r['high']}（{r['buy']}）· 收 {r['credit']:.2f}，最低 {r['required']:.2f}，差 {r['edge']:+.2f} 元。"
                f"{detail}五种口径中有 {r['passing_methods']} 种过收益线。允许赔付 {r['allowed']:.2f}，估计 {r['payout']:.2f}，摩擦 {r['cost']:.2f}，目标 {r['target']:.2f}。"
                f"持有 {r['dte']} 天，预计净利 {r['net']:.2f}，持有收益 {r['holding_return']:.2%}，单笔期望年化 {r['annual_return']:.2%}。"
                f"长期年化 {r['method_annual']['history']:.2%}，保守年化 {r['method_annual']['three_max']:.2%}，保守最低应收 {r['method_required']['three_max']:.2f}。"
                f"{risk_text(r)}。开仓需 {r['opening']:.2f}，单笔占用 {r['peak']:.2f}，"
                f"保证金 {r['locked']:.2f}，预留 {r['reserve']:.2f}，含摩擦最大期权亏损 {r['option_limit']:.2f}，"
                + ("资金可覆盖" if r['funded'] else "资金不足")
            )
    return "\n\n".join(lines + o["gaps"] + o["notes"])
