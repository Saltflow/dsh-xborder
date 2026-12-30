"""SGX / Amova evidence for the distributing class, independent of Yahoo."""
import hashlib
import json
import os
import re
from datetime import date, datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from ..cache import DataUnavailable

SINA = "https://stock.finance.sina.com.cn/usstock/api/json_v2.php/Global_IndexService.getDayLine?symbol=STI"
SHEET = "https://sg.amova-am.com/docs/default-source/sg-library/fund/distribution-summary/DISTRIBUTION-SUMMARY_ETFS.xlsx"
ZONE = ZoneInfo("Asia/Singapore")


def check(condition, message):
    if not condition:
        raise DataUnavailable(message)


def amounts(content):
    from openpyxl import load_workbook
    from openpyxl.utils.datetime import from_excel

    book = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        rows = list(book.worksheets[0].values)
        start, = [i for i, row in enumerate(rows) if "SG1X52941694" in str(row[0]) and "STI ETF" in str(row[0])]
        header = next(r for r in reversed(rows[:start]) if r[:2] == ("Currency", "Payment frequency"))
        check(header[3:6] == ("Ex-date", "Payment Date", "Distribution per unit"), "Amova 分派表列名变化")
        payments = {}
        for row in rows[start+1:]:
            if row[0] != "SGD":
                break
            ex = row[3] if isinstance(row[3], datetime) else from_excel(row[3], book.epoch)
            day = ex.date().isoformat()
            check(day not in payments and row[1] == "Semi annually", "Amova 除息日重复或派息频率改变")
            payments[day] = row[5]
        return payments
    finally:
        book.close()


def announcement(cache, url):
    from bs4 import BeautifulSoup

    check(re.fullmatch(r"https://links\.sgx\.com/1\.0\.0/corporate-announcements/[A-Z0-9]+(?:/[a-f0-9]*)?", url),
          "SGX 公告链接无效")
    r = cache.get_text(url)
    text = " ".join(BeautifulSoup(r.payload, "html.parser").stripped_strings)
    check(not r.stale and not r.refresh_failed and "SG1X52941694 - G3B" in text
          and "Status New" in text and "Gross Rate Status Actual Rate" in text, "SGX 派息正文或状态未核实")
    ex, = re.findall(r"Ex Date (\d\d/\d\d/\d{4})", text)
    cash, = re.findall(r"Net Rate \(Per Share\) SGD ([\d.]+)", text)
    return dict(source=url, sha256=r.sha256, retrieved=r.retrieved_at, amount=float(cash),
                ex_date=str(datetime.strptime(ex, "%d/%m/%Y").date()))


def verify_actions(events, day, payments=None, cache=None):
    stamp = datetime.fromisoformat(events["retrieved"])
    check(events["symbol"] == "G3B.SI" and (day - date.fromisoformat(events["start"])).days >= 365
          and day <= date.fromisoformat(events["end"]) <= stamp.astimezone(ZONE).date()
          and stamp.tzinfo and stamp <= datetime.now(ZONE), "SGX 份额变动核对期不足")
    matched = {}
    for row in events["rows"]:
        check(row["isin"] == "SG1X52941694", "SGX 分派柜台 ISIN 冲突")
        check(not re.search(r"\b(split|consolidation|sub[- ]?division)\b", row["type"]+" "+row["title"], re.I),
              "存在拆合公告，须核实分派单位")
        if re.search("dividend|distribution", row["type"]+" "+row["title"], re.I):
            if cache is not None:
                row["receipt"] = announcement(cache, row["url"])
            doc = row["receipt"]
            ex = doc["ex_date"]
            check(doc["source"] == row["url"] and doc["sha256"] and row["date"] <= ex and doc["amount"] > 0,
                  "SGX 除息记录无效")
            if 0 <= (day-date.fromisoformat(ex)).days < 365:
                check(ex not in matched and row["url"].startswith("https://links.sgx.com/1.0.0/corporate-announcements/"),
                      "SGX 除息公告重复或不符")
                matched[ex] = doc
    # One payment in each half, on the exchange's ex-date, never on the announcement date.
    check(len(matched) == 2 and {date.fromisoformat(d).month <= 6 for d in matched} == {True, False},
          "SGX 近一年半年度派息缺失或重复")
    if payments is not None:
        check(set(matched) == set(payments) and all(
            v["source"].split("/")[:6] == payments[d]["source"].split("/")[:6]
            and v["amount"] == payments[d]["amount"] for d, v in matched.items()), "SGX 公告未覆盖全部实派")
    return matched


def trailing(payments, day):
    return {d: v for d, v in payments.items() if 0 <= (day - date.fromisoformat(d)).days < 365}


def manager_sheet(cache, url):
    check(not cache.offline and url.split("?")[0] == SHEET, "Amova 分派表地址未核实或处于离线状态")
    r = cache.session.get(url, timeout=15, allow_redirects=False)
    check(r.status_code == 200, f"Amova 分派表下载失败 HTTP {r.status_code}")
    try:
        amounts_by_date = amounts(r.content)
    except Exception as exc:
        raise DataUnavailable("无法核实 Amova 分派表的柜台、除息日和每份金额") from exc
    return dict(source=url, retrieved=datetime.now(ZONE).isoformat(),
                sha256=hashlib.sha256(r.content).hexdigest(), payments=amounts_by_date)


def inputs(cache, e, manager, sheet):
    """Only the two index closes enter the constant-distribution reference."""
    tick = e["quote"]
    day = date.fromisoformat(tick["observed"])
    events = json.loads(os.environ.get("XBORDER_G3B_EVENTS", "{}"))
    check(events, "未取得 SGX 份额和派息公告目录")
    payments = verify_actions(events, day, cache=cache)
    manager["distribution_sheet"] = payout = manager_sheet(cache, manager.pop("distribution_url"))
    payout["payments"] = trailing(payout["payments"], day)
    manager["actions"] = events
    r = cache.get_json(SINA)
    stamp = datetime.fromisoformat(tick["close_time"])
    check(not r.stale and not r.refresh_failed
          and stamp <= datetime.fromisoformat(r.retrieved_at) <= datetime.now(ZONE), "新浪 STI 日线未在收市后核实")
    closes = {}
    for row in r.payload:
        d = date.fromisoformat(row["d"])
        if d <= day:
            c = float(row["c"])
            check(d not in closes and 0 < float(row["l"]) <= c <= float(row["h"]), "新浪 STI 日线重复或价格冲突")
            closes[d] = c
    base = date.fromisoformat(sheet["observed"])
    check(day in closes and base in closes and list(closes) == sorted(closes), "新浪 STI 缺少月报日或基金收盘日")
    idx = dict(source=SINA, retrieved=r.retrieved_at, sha256=r.sha256, close_time=tick["close_time"],
               symbol="^STI", zone="Asia/Singapore", currency="SGD", first_day=str(min(closes)),
               observations={d.isoformat(): closes[d] for d in (base, day)})
    if "half_day_end" in tick:
        idx.update(half_day_end=tick["half_day_end"], session_source=tick["session_source"])
    e.update(manager=manager, payments=payments, distributions=payout["payments"], ttm=sum(payout["payments"].values()),
             yield_sheet=sheet, yield_url=sheet["source"], yield_close=closes[base], observed=str(day), close=closes[day],
             index_quote=idx, history_url=SINA, history_sha256=r.sha256, retrieved=r.retrieved_at,
             close_days={}, year_ends={})
    first = min(closes)
    for d, c in closes.items():
        if day.year-7 <= d.year < day.year and (d.year != first.year or first.month == 1):
            y = str(d.year)
            e["close_days"][y] = e["close_days"].get(y, 0) + 1
            e["year_ends"][y] = [str(d), c]
