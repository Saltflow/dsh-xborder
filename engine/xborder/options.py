"""CLI and workbench share this closed-session research contract."""
import json
import sys
from bisect import bisect_left
from datetime import date, timedelta
from math import log, sqrt
from pathlib import Path
from statistics import mean, stdev

from .option_backtest import BOOKS, evaluate, replay
from .option_market import LISTINGS, Market, require, sessions
from .option_pricing import enrich
from .option_strategy import policy, screen

NAMES = dict(base="裸持", collar="领口", spread="认沽价差", total="完整组合")
NOTE = ("研究假设 ETF 对冲 v1（2026-12-26）。同日收盘，人民币，合约按交易所实际单位。"
        "买卖价差和成交深度未验证，日线成交量为新浪原始 v 值，单位未核实。"
        "按实际可核验的收盘或开盘价格研究，不能保证成交。")
MODEL = ("以中国货币网同期 1M Shibor 单利 ACT/360 代理无风险利率，非无风险观测。"
         "定价按实际天数/365，近现价最多五组购沽平价远期中位数，隐含持有成本不变。"
         "Theta 每日，Vega、Rho 每变动 1 个百分点。IV 仅解释市价。")
RISK = ("部分备兑限制上涨，价差收益封顶。认沽资金按毛行权额列示，不假定保证金减免。"
        "未模拟券商保证金、强平、融资、税务及实物交收，资金占用未计入收益分母。")
LIMITS = ("以首日 ETF 市值为本金，分红于除息日确认应收，不复投。收盘筛选，下一交易日开盘换仓。"
          "开仓预算为信号时估计，实际成交可超预算。单策略沿用组合各腿，双倍摩擦沿用相同交易。"
          "年化按自然日，夏普按 252 日，捕获率按月均收益之比，首尾含不完整月份。")


def technical(day, calendar, prices, dividends, splits):
    i = bisect_left(calendar, day)
    window = calendar[max(0, i-59):i+1]
    if len(window) != 60 or window[-1] != day or any(d not in prices for d in window):
        return dict(day=day, reason="缺少连续 60 个交易日行情，暂停趋势和波动率")
    if any(window[0] <= d <= day for d in splits):
        return dict(day=day, reason="60 日窗口含份额折算，暂停趋势和波动率")
    # Rebase total-return history to this close. Only ex-dates through day are visible.
    series = [prices[day]]
    for d, prev in zip(window[:0:-1], window[-2::-1]):
        series.append(series[-1]*prices[prev]/(prices[d]+dividends.get(d, 0)))
    returns = [log(a/b) for a, b in zip(series[:20], series[1:21])]
    return dict(day=day, close=prices[day], ma20=mean(series[:20]), ma60=mean(series),
                hv20=stdev(returns)*sqrt(252), drawdown60=series[0]/max(series)-1)


def describe_exclusions(result):
    count = len(result["exclusions"])
    result["coverage"]["excluded"] = count
    if count:
        result["notes"].append(f"候选缺日线或无成交，排除 {count} 个合约日，仅筛选已核实报价，"
                               "可能遗漏更优组合。持仓、成交或整日清单缺失仍停止。详见排除明细。")


def batch(req, market):
    """One instrument per call, one immutable book for every rule in this sample."""
    require(set(req) <= {"operation", "symbol", "requests", "sampling"}
            and isinstance(req.get("requests"), list) and req["requests"], "检查批量参数")
    if "sampling" in req:
        from .option_live import prepare
        prepare(market, req["sampling"])
    results = []
    for entry in req["requests"]:
        require(isinstance(entry, dict) and set(entry) <= {"operation", "mode", "params", "locked"}
                and (entry["operation"] == "value" or
                     (entry["operation"] == "protect" and entry.get("mode") == "quote")),
                "仅允许单笔和保护报价")
        try:
            results.append(research(dict(entry, symbol=market.symbol), market))
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            results.append(dict(status="error", reason=str(exc)))
    return dict(operation="batch", symbol=market.symbol, results=results, notes=[],
                status="incomplete" if any(x["status"] in ("error", "incomplete")
                                           for x in results) else "ok")


def research(req, market):
    op, symbol = req["operation"], req["symbol"]
    if op == "batch":
        return batch(req, market)
    if "sampling" in req:
        from .option_live import prepare
        require(op == "value" or (op == "protect" and req.get("mode") == "quote"),
                "自选采样仅用于单笔估值和保护报价")
        req = req.copy()
        prepare(market, req.pop("sampling"))
    if op == "protect":
        from .option_protection import protect
        return protect(req, market)
    if op == "roll":
        from .option_roll import compare
        return compare(req)
    if op == "value":
        from .option_value import value
        return value(req, market)
    require(symbol in LISTINGS, "此标的仅支持认购熊市价差估值")
    require(op in ("chain", "screen", "backtest") and symbol == market.symbol, "操作或标的错误")
    require(not set(req)-{"action","operation","symbol","params","refresh","start","end"}, "存在未知参数")
    require("start" not in req or op == "backtest", "仅回测接受开始日")
    end = date.fromisoformat(req["end"]) if "end" in req else market.today
    require(end <= market.today, "尚未完成的交易日")
    default = end.replace(year=end.year-5, day=28 if (end.month, end.day) == (2, 29) else end.day)
    start = date.fromisoformat(req.get("start", default.isoformat())) if op == "backtest" else end
    require(default <= start <= end, "起止日期有误或超过五年")
    listed, notice = LISTINGS[symbol]
    require(end.isoformat() >= listed, f"{symbol} 期权 {listed} 上市，所选期间尚未上市 · {notice}")
    calendar = sessions(start, date(min(market.today.year, end.year+1), 12, 31))
    day = end.isoformat()
    requested = [x for x in calendar if x <= day]
    days = [x for x in requested if x >= listed]
    require(days and day == days[-1], "结束日非交易日")
    p = policy(req.get("params", {})) if op != "chain" else None
    result = dict(symbol=symbol, operation=op, start=start.isoformat(), end=day, policy=p,
                  rate_policy=dict(input="无风险利率", proxy="Shibor 1M ACT/360", source="中国货币网",
                                   start=days[0], end=day, reason="按月滚动，以短期资金成本作研究假设",
                                   affected=["sharpe"] if op=="backtest" else ["iv","greeks"],
                                   version="ETF 对冲 v1 · 2026-12-26"),
                  status="ok", notes=[NOTE, MODEL], gaps=[], receipts=market.receipts)
    if p:
        result["notes"].append(RISK)
        result["notes"].append("ETF 对冲筛选假设（2026-12-26）：现价以上到期组合损益逐段不下降。"
                               "下跌价差净收益、相对持平的增量均须超过价差门槛，避免把持平已有收益当作保护。")
        if p["fee"] == 0 or p["slip"] == 0:
            result["notes"].append("用户显式假设手续费或滑点为零，可能高估净收益。")
    if end < market.today:
        result["notes"].append(f"历史研究，仅截至 {day}，非当前报价。")
    recent = end.replace(year=end.year-3, day=28 if day.endswith("02-29") else end.day)
    prices = market.spot(default.isoformat() if op == "backtest" else recent.isoformat(), day)
    dividends = market.dividends(days[0], day)
    history = sessions(default if op == "backtest" else recent, end)
    if op == "backtest" and bisect_left(history, days[0]) < 59:
        # Warm-up observations never enter the requested P&L interval.
        warm_start, warm_end = default-timedelta(days=120), default-timedelta(days=1)
        try:
            prior = market.spot(warm_start.isoformat(), warm_end.isoformat())
            require(not prior.keys() & prices.keys(), "预热行情与请求区间重叠")
            history = sessions(warm_start, end)
            prices.update(prior)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            result["notes"].append(f"回测前 120 个自然日行情未通过核验，未满 60 日的技术指标暂停 · {exc}")
    def snapshot(d):
        return technical(d, history, prices, dividends, market.splits)
    result["technical"] = snapshot(day)
    result["notes"].append("技术指标只描述行情，不改变筛选排序。均线及距高点按截至当日收盘的分红再投资序列计算，"
                           "HV20 为最近 20 个对数收益的样本标准差按 252 日年化。")
    result["dividends"] = {d: v for d, v in dividends.items() if days[0] <= d <= day}
    result["coverage"] = dict(expected=len(requested), spot=sum(d in prices for d in requested),
                              missing_spot=[d for d in requested if d not in prices], listed=listed,
                              listing_source=notice, prelisting=len(requested)-len(days), eligible_start=days[0])
    if op == "backtest":
        require(len(days) > 1, "回测至少需要两个交易日")
        result["notes"].append(LIMITS)
        result["notes"].append("仅按行情、合约和到期损益选仓，不引入基本面预测。到期时间价值归零，实值部分按内在价值计算。")
        result.update(replay(market, days, calendar, prices, dividends, p))
        describe_exclusions(result)
        for signal in result["signals"]:
            signal["technical"] = snapshot(signal["day"])
        result["coverage"]["marked"] = len(result["curve"])
        result["coverage"]["marked_end"] = result["curve"][-1]["day"] if result["curve"] else None
        coverage = result["coverage"]
        result["notes"].append(f"请求 {coverage['expected']} 个交易日，ETF 收盘核验 {coverage['spot']} 日。"
                               f"期权自 {listed} 上市，逐日记录 {coverage['marked']} 个收盘点，"
                               f"完成 {max(coverage['marked']-1, 0)} 个收益区间。末日技术指标独立于回测覆盖。")
        if len(days) != len(requested):
            result["gaps"].insert(0, f"{symbol} 期权于 {listed} 上市，上市前 {len(requested)-len(days)} 个交易日"
                                     f"无真实合约，未填补。仅从 {days[0]} 回放 · {notice}")
        result["notes"].extend(s["cancelled"] for s in result["signals"] if "cancelled" in s)
        over = [s["day"] for s in result["signals"] if s.get("over_budget")]
        if over:
            result["notes"].append(f"按次日开盘成交后净支出超过信号预算，已计入实际模拟费用。信号日 {'、'.join(over)}。")
        evaluate(market, result)
        if result.get("rate_error"):
            result["notes"].append(result["rate_error"])
        if result["gaps"]:
            result["status"] = "incomplete"
            result["notes"].append("请求区间未完整覆盖。仅展示上市后核实的连续区间，未回放部分不计入收益。")
        return result
    require(day in prices, "ETF 同日收盘价缺失")
    window = (p["min_days"], p["max_days"]) if p else None
    legs, gaps, skipped = market.chain(day, dividends, window)
    result["exclusions"] = skipped
    result["coverage"]["verified"] = len(legs)
    describe_exclusions(result)
    rate = None
    try:
        rate = market.rate(day)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        result["notes"].append(f"{day} Shibor 缺失，暂停 IV 和希腊值 · {exc}")
    enrich(day, prices[day], legs, rate)
    result.update(spot=prices[day], rate=rate, chain=legs, gaps=gaps)
    if gaps:
        result["status"] = "incomplete"
        result["notes"].append("存在合约缺口，仅列已核实行情，暂停本次筛选。")
    elif p:
        result["notes"].append("到期损益按收盘权利金扣开仓摩擦，未计到期交收费及未来分红。")
        result.update(screen(day, prices[day], legs, p))
        if not result["candidates"]:
            result["status"] = "no_solution"
            result["notes"].append("无合格组合，保留 ETF 底仓，未放宽约束。")
    return result


def fmt(x):
    return "不可评价" if x is None else f"{x:.6g}" if isinstance(x, float) else str(x)


def table(header, rows):
    return ["| " + " | ".join(map(fmt, row)) + " |" for row in
            (header.split(), ["---"]*len(header.split()), *rows)]


def report(r):
    if r["operation"] == "protect":
        from .option_protection import render
        return render(r)
    if r["operation"] == "roll":
        from .option_roll import render
        return render(r)
    if r["operation"] == "value":
        from .option_value import render
        return render(r)
    lines = [f"# {r['symbol']} ETF 期权对冲 · {r['status']}", f"{r['start']} 至 {r['end']}", *r["notes"]]
    snapshots = [s["technical"] for s in r.get("signals", [])] + [r["technical"]]
    lines.extend(table("观测日 ETF收盘 MA20 MA60 HV20 距60日高点 限制",
                       ([x.get(k, "—") for k in "day close ma20 ma60 hv20 drawdown60 reason".split()] for x in snapshots)))
    if r.get("policy"):
        lines.append("研究参数（比例为小数，单边手续费元/张，滑点元/份） " + json.dumps(r["policy"]))
    lines.extend(f"缺口 · {x}" for x in r["gaps"])
    if r.get("exclusions"):
        lines.extend(table("日期 排除合约 到期日 原因",
                           ([x["day"], x["code"], x["expiry"], x["reason"]] for x in r["exclusions"])))
    if "chain" in r:
        lines.append(f"ETF 收盘 {r['spot']} · 1M Shibor {fmt(r['rate'])}（小数）")
        lines.extend(table("合约 交易代码 到期日 行权价 单位 收盘 成交量 IV Delta Gamma Theta Vega Rho 限制",
                           ([x.get(k) for k in "code name expiry strike unit close volume iv delta gamma theta vega rho".split()]
                            + [x.get("unpriced", "—")] for x in r["chain"])))
    if "eligible" in r:
        lines.append(f"合格 {r['eligible']} · 排除 {r['rejected']}")
    for c in r.get("candidates", []):
        lines += [f"## {c['label']}", f"净权利金 {c['net_premium']:.2f} · 含摩擦 {c['cost']:.2f} · 上涨参与 {c['participation']:.2%}",
                  f"持平价差净损益 {c['flat']['spread']:.2f} · 下跌增量 {c['spread_gain']:.2f}",
                  f"最差损益 {c['worst']:.2f} · 平衡点 {c['breakeven']} · 备兑 {c['covered']} 份 · 认沽资金 {c['put_cash']:.2f}",
                  f"四腿 {[(x['code'], x['qty']) for x in c['legs']]} · 净持仓 {c['holdings']}",
                  f"组合敏感性 {fmt(c['greeks'])}"]
        lines.extend(table("ETF到期价 裸持 保护性买沽 卖购 买沽 卖沽 价差净收益 超额 组合总损益",
                           ([x["spot"], x["base"], *x["legs"], x["spread"], x["excess"], x["total"]] for x in c["curve"])))
    if "curve" in r and len(r["curve"]) < 2:
        lines.append("未形成可回测的连续区间，暂停收益及风险指标。")
    if len(r.get("curve", [])) >= 2:
        rows = r["curve"]
        lines += [f"## 已回放 {rows[0]['day']} 至 {rows[-1]['day']} · {len(rows)} 日",
                  f"未对冲 {r['unhedged']} 日 · 价差累计净收益 {rows[-1]['spread_pnl']:.2f} · 年度净开仓支出 {r['annual_cost']}",
                  f"累计交易摩擦 {r['fees']:.2f} · 最大备兑份额 {max(x['covered'] for x in rows)} · 最大认沽资金 {max(x['put_cash'] for x in rows):.2f}"]
        for title, key in (("基准摩擦", "metrics"), ("双倍摩擦", "stress_metrics")):
            lines.append("### " + title)
            lines.extend(table("持仓 年化 最大回撤 夏普 上涨月数 月均收益 上涨捕获 下跌月数 月均收益 下跌捕获",
                               ([NAMES[k], v["annual"], v["drawdown"], v["sharpe"], *v["up"].values(), *v["down"].values()]
                                for k, v in r[key].items())))
        lines.extend(table("日期 裸持 领口 认沽价差 完整组合", ([x["day"], *[x[k] for k in BOOKS]] for x in rows)))
        lines.extend(table("信号 核实合约 缺价排除 合格数 入选合约 预算 估计支出 实际支出 排除统计",
                           ([s["day"], s["verified"], s["excluded"], s["eligible"],
                           ",".join(s["codes"]), s["budget"], s["estimated_cost"], s.get("filled_cost"), s["rejected"]]
                           for s in r["signals"])))
        lines.extend(table("日期 事件 编码 张数 单位 行权价 开盘 摩擦", ([x.get(k, "—") for k in
                           "day event code qty unit strike price cost".split()] for x in r["trades"])))
    lines.append("行情来源为交易所合约记录、腾讯 ETF 日线、天天基金分红、新浪期权日线。缓存和抓取时间见 JSON receipts。")
    return "\n\n".join(lines).replace("|\n\n|", "|\n|") + "\n"


def command(args):
    try:
        req = {}
        if args.input:
            req = json.loads(sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8-sig"))
        require(isinstance(req, dict), "须输入 JSON 对象")
        if args.operation:
            require(req.get("operation", args.operation) == args.operation, "操作参数冲突")
            req["operation"] = args.operation
        if args.symbol:
            require(req.get("symbol", args.symbol) == args.symbol, "标的参数冲突")
            req["symbol"] = args.symbol
        require(type(req.get("refresh", False)) is bool, "刷新标记错误")
        market = Market(req["symbol"], req.get("refresh", False))
        try:
            result = research(req, market)
            result["listing_checks"] = market.verifications
            result["expiry_checks"] = market.expiry_checks
            for code, check in market.expiry_checks.items():
                result["notes"].append(f"{check['day']} 按{check['source']}核实 {code} "
                                       f"到期日由 {check['original']} 顺延至 {check['revised']}。")
            for code, check in market.verifications.items():
                leg = check["terms"]
                result["notes"].append(f"{code} 在首根日线 {check['first_bar']} 当天缺挂牌条目。"
                                       f"据{check['source']}核对挂牌日 {leg['listed']}、行权价 {leg['strike']}、"
                                       f"单位 {leg['unit']} 和到期日 {leg['expiry']}，用于筛选及持仓计算。")
            stamps = sorted(v["at"] for v in market.receipts.values())
            if stamps:
                count = sum(v["cache"] for v in market.receipts.values())
                result["notes"].append(f"取数时间 {stamps[0]} 至 {stamps[-1]}，共 {len(stamps)} 份回执，"
                                       f"其中 {count} 份使用最近收盘后缓存。")
        finally:
            market.pool.shutdown()
        bundle = dict(options=result)
        if result["operation"] == "batch":
            markdown = "\n\n".join(report(x) if x["status"] != "error" else
                                    "期权估值不可用 · " + x["reason"] for x in result["results"])
        else:
            markdown = report(result)
        json.dumps(bundle, allow_nan=False)
        code = 3 if result["status"] == "incomplete" else 0
    except Exception as exc:
        markdown = f"期权研究已停止 · {exc}"
        bundle = dict(ok=False, status="error", code="option_unavailable", message=markdown)
        code = 2
    Path(args.json).write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    Path(args.out).write_text(markdown, encoding="utf-8")
    print(markdown if code == 2 else f"{result['status']} · {args.out}")
    return code
