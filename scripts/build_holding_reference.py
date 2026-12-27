"""Derive matched ETF and option P&L paths from an offline exchange replay."""
import csv
import gzip
import json
import sys
from pathlib import Path


def build(src):
    bars = json.loads((src / "bars.json").read_bytes())
    result = {}
    for t in ("510300", "588000"):
        with (src / f"{t}-daily.csv").open(encoding="utf-8-sig") as f:
            prices = {x["date"]: (float(x["close"]), float(x["div"])) for x in csv.DictReader(f)}
        days = sorted(prices)
        adjustments = {}
        for file in src.glob(f"adj-{t}-*.gz"):
            for row in json.loads(gzip.decompress(file.read_bytes()))["result"]:
                adjustments[row["ADJUST_DATE"].replace("-", ""), row["SECURITY_ID"]] = row
        opens = {}
        for file in src.glob(f"{t}-????.gz"):
            raw = json.loads(gzip.decompress(file.read_bytes()))
            for d, op, close, *_ in raw["data"]["sh"+t]["day"]:
                if d in prices and float(close) == prices[d][0]:
                    opens[d] = float(op)
        windows = []
        result[t] = dict(through=days[-1], windows=windows, daily=prices)
        for r in json.loads((src / "schedule.json").read_bytes()):
            if r["t"] != t:
                continue
            s, e = r["s"], r["e"]
            dates = days[days.index(s):days.index(e)+1]
            spot = prices[s][0]
            if spot != r["spot"] or len(dates) < 3:
                raise ValueError(s)
            stock, div = [], 0.
            for d in dates[1:]:
                div += prices[d][1]
                stock.append(round((prices[d][0]+div-spot)*10000, 6))
            w = dict(open=opens[dates[1]], dates=dates, stock=stock, spot=spot, C=[], P=[], band=r["n"])
            windows.append(w)
            for code, name in r["legs"].items():
                side, k, unit = name[6], int(name[12:])/1000, 10000
                if name[:6] != t or name[7:12] != e[2:4]+e[5:7]+"M":
                    raise ValueError(code)
                leg = dict(code=code, strike=k, path=None)
                w[side].append(leg)
                series = bars.get(code, {})
                if s not in series:
                    continue
                leg["signal_close"] = series[s][1] if min(series[s][1:3]) > 0 else None
                first = series.get(dates[1])
                if first and first[0] > 0 and not prices[dates[1]][1]:
                    leg["entry"] = first[0]
                if max(series) != e:
                    continue
                path = []
                for d in dates[1:]:
                    if prices[d][1]:
                        adj = adjustments[d.replace("-", ""), code]
                        if adj["ORG_CONTRACT_ID"] != name or int(adj["ORG_CONTRACT_UNIT"]) != unit:
                            raise ValueError(code)
                        leg["adjusted"] = [d, float(adj["EXERCISE_PRICE"])*int(adj["CONTRACT_UNIT"])]
                        k, unit, name = float(adj["EXERCISE_PRICE"]), int(adj["CONTRACT_UNIT"]), adj["CONTRACT_ID"]
                    if d == e:
                        mark = max(0, (prices[e][0]-k)*(1 if side == "C" else -1))
                    else:
                        bar = series.get(d)
                        if not bar or min(bar[1:3]) <= 0:
                            if not path:
                                break
                            path.append(None)
                            continue
                        if not path:
                            if bar[0] <= 0 or unit != 10000:
                                break
                            entry = bar[0]*unit
                        mark = bar[1]
                    path.append(round((mark*unit-entry)*(1 if side == "P" else -1), 6))
                else:
                    leg.update(units=unit, premium=entry)
                    leg["partial" if None in path else "path"] = path
    return gzip.compress(json.dumps(result, separators=(",", ":"), allow_nan=False).encode(), mtime=0)


if __name__ == "__main__":
    Path(sys.argv[2]).write_bytes(build(Path(sys.argv[1])))
