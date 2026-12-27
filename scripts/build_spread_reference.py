"""Build derived risk references from the historical replay directory, offline."""
import csv
import gzip
import json
import sys
from pathlib import Path


def drawdown(pair, dates, dividends, bars, bull=False):
    # Short spread drawdown is the rise in its buyback cost since the prior low.
    unit, width = 10000, float(pair["width"])
    lowest, worst = float("inf"), 0
    peak = trough = dates[0]
    for day in dates:
        if day > dates[0] and day in dividends:
            unit = int(pair["units"])
            width = (float(pair["final_high"]) - float(pair["final_low"])) * unit
        if day == pair["expiry"]:
            debit = float(pair["actual"])
        else:
            a, b = (bars[code].get(day) for code in [pair["sell"], pair["buy"]])
            if not a or not b or min(a[1], a[2], b[1], b[2]) <= 0:
                return None
            debit = round((a[1] - b[1]) * unit, 7)
        if not 0 <= debit <= round(width, 7) or (day == dates[0] and not debit):
            return None
        # Bull spread loses when its market value falls from a previous peak.
        if bull:
            debit = -debit
        if debit < lowest:
            lowest, low_date = debit, day
        if debit - lowest > worst:
            worst, peak, trough = debit - lowest, low_date, day
    return [worst / float(pair["width"]), peak, trough]


def build(src):
    bars = json.loads((src / "income/pool.json").read_bytes())
    result = {}
    for symbol in ("510300", "588000"):
        with (src / f"{symbol}-daily.csv").open(encoding="utf-8-sig") as stream:
            prices = {r["date"]: r for r in csv.DictReader(stream)}
        days = sorted(prices)
        index = {day: i for i, day in enumerate(days)}
        dividends = {day for day in days if float(prices[day]["div"]) > 0}
        data = result[symbol] = {}
        with (src / f"income/{symbol}-grid.csv").open(encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                start, end = row["signal"], row["expiry"]
                dates = days[index[start]:index[end]+1]
                if row["symbol"] != symbol or len(dates) != int(row["trading_days"])+1:
                    raise ValueError(f"Invalid calendar or identity {start} {symbol}")
                ratios = [float(row[k])/float(row["spot"]) for k in ("low", "high")]
                group = data.setdefault(row["days"], {}).setdefault(start, [])
                group.append([*ratios, drawdown(row, dates, dividends, bars),
                              drawdown(row, dates, dividends, bars, bull=True)])
        data["through"] = days[-1]
    return gzip.compress(json.dumps(result, separators=(",", ":"), allow_nan=False).encode(), mtime=0)


if __name__ == "__main__":
    Path(sys.argv[2]).write_bytes(build(Path(sys.argv[1])))
