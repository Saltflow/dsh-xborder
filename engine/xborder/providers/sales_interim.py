"""Pair cumulative revenue and parent profit from the existing structured responses."""
import csv
from datetime import date, timedelta
from pathlib import Path


def interim(rows, response, symbol, currency, annual, source, *, sec=False):
    # Supplemental data only. Failure never replaces the existing annual observations.
    try:
        if getattr(response, "stale", False) or getattr(response, "refresh_failed", False):
            raise ValueError("中期来源已过期或刷新失败")
        first = (date.fromisoformat(annual) + timedelta(days=1)).isoformat()
        pair = _sec(rows, first) if sec else _hk(rows, first, symbol, currency)
        return dict(pair=[*pair, dict(url=source, sha256=response.sha256)], annual_end=annual,
                    symbol=symbol, currency=currency)
    except (AttributeError, TypeError, KeyError, ValueError, IndexError) as exc:
        return dict(reason=str(exc) or "中期数据未配对")


def _one(rows):
    if len(rows) != 1:
        raise ValueError("中期数据缺失或存在多种口径")
    return rows[0]


def _sec(facts, first):
    def observations(tag):
        return [r for r in facts.get(tag, {}).get("units", {}).get("USD", [])
                if r.get("form") == "10-Q" and r.get("accn") and r.get("start")]

    sales = observations("Revenues")
    recent = max((r for r in sales if r["start"] == first),
                 key=lambda r: (r["end"], r["filed"]), default=None)
    if not recent:
        raise ValueError("SEC 缺少对应年度累计收入")
    profits = observations("NetIncomeLoss")
    result = []
    for year in (int(recent["end"][:4]), int(recent["end"][:4]) - 1):
        group = [r for r in sales if r["accn"] == recent["accn"] and r["end"][:4] == str(year)]
        start = min((r["start"] for r in group), default=None)
        row = _one([r for r in group if r["start"] == start])
        ni = _one([r for r in profits if all(r[k] == row[k] for k in ("start", "end", "accn", "filed"))])
        result.append(dict(start=start, end=row["end"], notice=row["filed"], accession=row["accn"],
                           revenue=row["val"], profit=ni["val"]))
    return result


def _hk(rows, first, symbol, currency):
    code = symbol.split(".")[0].zfill(5)
    issuer = [r for r in rows if r.get("SECURITY_CODE") == code and r.get("CURRENCY_ABBR") == currency]
    end = max((r["REPORT_DATE"][:10] for r in issuer if str(r.get("START_DATE"))[:10] == first), default=None)
    if not end:
        raise ValueError("港股中期数据缺失或原币不符")
    result = []
    for offset in (0, 1):
        row = _one([r for r in issuer if r["REPORT_DATE"][:10] == str(int(end[:4])-offset) + end[4:]
                    and str(r.get("START_DATE"))[:10] == str(int(first[:4])-offset) + first[4:]])
        # HOLDER_PROFIT is consolidated income, not attributable earnings.
        result.append(dict(end=row["REPORT_DATE"][:10], notice=row["NOTICE_DATE"][:10],
                           revenue=row["OPERATE_INCOME"], profit=row["HOLDER_PROFITACTUAL"]))
    return result


def paired(t):
    supplied = t.source_notes.get("sales_interim") or {}
    if "pair" in supplied:
        return supplied
    if t.source_notes.get("provider") == "eastmoney_hk_statements":
        # Dated original-currency supplement for layouts without a notice date.
        with (Path(__file__).parents[2] / "data/manual/sales_interim.csv").open(encoding="utf8") as stream:
            for row in csv.DictReader(stream):
                if (row["symbol"] == t.company.key and row["annual_end"] == t.latest.period_end.isoformat()
                        and row["currency"] == t.company.financial_currency):
                    pair = [dict(end=row[p+"end"], notice=row["notice"], revenue=float(row[p+"revenue"]),
                                 profit=float(row[p+"profit"])) for p in ("", "prior_")]
                    return dict(symbol=row["symbol"], currency=row["currency"], annual_end=row["annual_end"],
                                pair=[*pair, dict(url=row["source"], sha256=row["sha256"], notice=row["notice_url"])])
    raise ValueError(supplied.get("reason") or "缺少同期间的滚动收入和归母利润")
