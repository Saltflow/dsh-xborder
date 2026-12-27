"""Offline matched-window comparisons. Never select another strike after a gap."""
import gzip
import json
from datetime import date

import numpy as np

from .config import PROJECT_ROOT


def drawdown(nav):
    return float(np.max(1 - nav / np.maximum.accumulate(nav)))


def overlay(w, call, put, p):
    legs = []
    for side, target in (("C", call), ("P", put)):
        if target is None:
            continue
        if not w[side]:
            return None
        leg = min(w[side], key=lambda x: (abs(x["strike"]/w["spot"]-1-target), x["code"]))
        if leg["path"] is None:
            return None
        legs.append(leg)
    delta = np.zeros(len(w["stock"]))
    for leg in legs:
        delta += np.array(leg["path"]) - (p["fee"]+10000*p["slip"])
        delta[-1] -= p["fee"] + leg["units"]*p["slip"]
    return delta, legs


def matched(w, call, put, p):
    pair = overlay(w, call, put, p)
    if pair is None:
        return None
    delta, legs = pair
    start = w["spot"]*10000
    stock = start + np.r_[0., w["stock"]]
    hedged = stock + np.r_[0., delta]
    return dict(signal=w["dates"][0], expiry=w["dates"][-1],
                codes=[x["code"] for x in legs], strikes=[x["strike"] for x in legs],
                spot=w["spot"], bare=stock[-1]/start-1, total=hedged[-1]/start-1,
                bare_dd=drawdown(stock), dd=drawdown(hedged))


def summarize(rows):
    valid = [r for r in rows if r]
    result = dict(count=len(valid), excluded=len(rows)-len(valid))
    if valid:
        for key in ("total", "bare", "dd", "bare_dd"):
            result[key] = sum(r[key] for r in valid)/len(valid)
        result.update(worst=max(r["dd"] for r in valid), bare_worst=max(r["bare_dd"] for r in valid),
                      cost=result["bare"]-result["total"], relief=result["bare_dd"]-result["dd"])
    return result


def attach_history(out, source=PROJECT_ROOT / "data/holding_risk.json.gz"):
    try:
        book = json.loads(gzip.decompress(source.read_bytes()))[out["symbol"]]
        if book["through"] > out["end"]:
            raise ValueError("future reference")
        for r in out["priced"]:
            # One preselected monthly observation per expiry. Match the nominal
            # 30/45/60 day research grid before checking quote availability.
            band = min((30, 45, 60), key=lambda n: abs(n-r["dte"]))
            windows = [w for w in book["windows"] if w["band"] == band and
                       date.fromisoformat(w["dates"][-1]) <= date.fromisoformat(book["through"])]
            rows = [matched(w, r["upside"], r["downside"], out["policy"]) for w in windows]
            r["drawdown"] = dict(summarize(rows), band=band)
        out["risk_through"] = book["through"]
        return (f"回放截至 {book['through']}。按最近的 30/45/60 天组、相对行权价最近档匹配，"
                "次日开盘模拟，缺价或零量路径排除。以期初现货市值为基准，含息扣双边摩擦。"
                "窗口可重叠，按日收盘盯市，不保证两腿同步成交。")
    except (OSError, EOFError, KeyError, ValueError, IndexError, TypeError):
        for r in out["priced"]:
            r["drawdown"] = None
        return "历史回放缺失、异常或晚于研究日，暂停回撤对照。"


def history_text(r):
    d = r["drawdown"]
    if not d or not d["count"]:
        return "无有效回撤样本"
    return (f"约 {d['band']} 天有效 {d['count']}，排除 {d['excluded']}。"
            f"单笔平均收益（裸持 / 组合）{d['bare']:.2%} / {d['total']:.2%}，"
            f"平均最大回撤 {d['bare_dd']:.2%} / {d['dd']:.2%}，"
            f"最差最大回撤 {d['bare_worst']:.2%} / {d['worst']:.2%}。")
