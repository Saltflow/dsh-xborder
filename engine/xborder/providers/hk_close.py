"""Opt-in HK ordinary equity closes and dated single-class share evidence."""

import calendar
import os
import re
from datetime import date

from ..ah_quotes import KLINE as KLINE
from ..ah_quotes import closed_prices, tencent_symbol
from ..cache import DataUnavailable
from ..share_documents import english_date, require, triple
from .yahoo import Bar, Chart


def cutoff(symbol):
    target, _, day = os.getenv("XBORDER_HK_CLOSED_SESSION", "").partition(":")
    if target == symbol and re.fullmatch(r"\d{4,5}\.HK", target):
        return date.fromisoformat(day)
    return None


def closing_chart(cache, symbol, day):
    """No interpolation, no adjusted-close or dividend claims."""
    try:
        code = tencent_symbol(symbol)
        price, bars = closed_prices(code, day, cache.get_json)
        return Chart(symbol, "HKD" if code.startswith("hk") else "CNY", price, day,
                     [Bar(k, bars[k], None) for k in sorted(bars)])
    except (ValueError, TypeError, LookupError, DataUnavailable) as exc:
        raise DataUnavailable(str(exc)) from exc


def monthly_ordinary(pages, identity):
    """HKEX FF301, section II, only one listed ordinary class, including treasury reconciliation."""
    text = re.sub(r"\s+", " ", " ".join(pages))
    code = identity["STR_CODEH"].split(".")[0]
    if text.startswith("Monthly Confirmation on Movements in Securities"):
        return ordinary_confirmation(pages, code)
    dates = re.search(r"For the month ended: (\d+ \w+ \d{4}) .*?Name of Issuer: (.+?) Date Submitted: (\d+ \w+ \d{4})", text)
    require(dates and "FF301" in text, "月报模板或日期不符")
    end, sent = english_date(dates[1]), english_date(dates[3])
    require(end.day == calendar.monthrange(end.year, end.month)[1] and end <= sent, "月末日期不符")
    section = re.search(r"II\. Movements in Issued Shares (.+?) III\. Details of Movements", text)
    require(section, "缺已发行股本表")
    body = section[1]
    require(body.count("Class of shares") == body.count("Balance at close of the month") == 1
            and re.search(r"Class of shares Ordinary shares Type of shares Not applicable "
                          r"Listed on the Exchange \(Note 1\) Yes Stock code \(if listed\) "
                          + re.escape(code) + r"\b", body), "非单一普通股或证券代码不符")
    match = re.search(r"Number of issued shares \(excluding treasury shares\) Number of treasury shares "
                      r"Total number of issued shares .*?Balance at close of the month "
                      r"([\d,]+) ([\d,]+) ([\d,]+)\b", body)
    require(match, "缺股数或库存字段")
    balance = triple(match.groups())
    return dict(observed_at=end.isoformat(), submitted_at=sent.isoformat(),
                issuer=dates[2], code=code, **balance)


def verified_shares(cache, evidence, day, listing):
    from ..share_source import acquire

    result = acquire(cache, {"STR_CODEH": listing}, day, single=True)
    month = result.get("monthly") or {}
    latest = result.get("latest_balance", month)
    if result["status"] != "single_verified" or latest["net"] != evidence["value"]:
        raise DataUnavailable("[hk_shares] " + result.get("reason", "股本不一致"))
    stamp = latest["observed_at"]
    table = "月报" if latest is month else "股份变动表"
    basis = f"已发行 {latest['issued']:,} 股，扣库存 {latest['treasury']:,} 股后净额 {latest['net']:,} 股"
    evidence["annual_reports"] = result.get("annual_reports", [])
    evidence.update(source=latest["source_url"], latest_balance=latest, record_period=stamp, as_of=stamp,
                    monthly=month, reason="港交所普通股净额与公司概况一致",
                    disclosure=f"采用港交所 {stamp} {table}，{basis}，与东方财富 HK_SHARES 一致。"
                               "未将股本观察日当作报价日，不回填历史股数。")
    return evidence


def ordinary_confirmation(pages, code, movement=False):
    """HKEX single ordinary counter. Reconcile section B, excluding authorised capital."""
    text = re.sub(r"\s+", " ", " ".join(pages))
    title = "Share Capital Movement" if movement else "Monthly Confirmation on Movements in Securities"
    headers = re.findall(rf"{title} (.+?) Stock code: (\d+)(?: and (\d+))? ", text)
    require(headers and len(set(headers)) == 1 and headers[0][1] == code
            and headers[0][2] in ("", "8" + code[1:]), "股本表发行人或柜台不一致")
    require(text.count("Class of shares") == 1 and
            f"Class of shares Ordinary shares Type of shares Not applicable Stock code (if listed) {code} Listed on the exchange Yes" in text,
            "非单一上市普通股")
    sent, = re.findall(r"Submission date: (\d+ \w+ \d{4})", text)
    submitted = english_date(sent)
    _, sep, body = text.partition("B. Issued shares and / or treasury shares")
    require(sep and "Number of issued shares (excluding treasury shares) Number of treasury shares Total number of issued shares" in body,
            "缺已发行股本表")
    numbers = r"(\d[\d,]*) (\d[\d,]*) (\d[\d,]*)(?![\d,.])"
    ends = re.findall("Closing balance " + numbers, body)
    require(ends, "缺股本期末行")
    close = triple(ends[-1])

    if not movement:
        month, = re.findall(r"Monthly balance of (\w+ \d{4})", text)
        first = english_date("1 " + month)
        end = first.replace(day=calendar.monthrange(first.year, first.month)[1])
        starts = re.findall("Opening balance " + numbers, body)
        require(len(ends) == len(starts) == 1 and end <= submitted, "期初期末或日期冲突")
        return dict(code=code, issuer=headers[0][0], submitted_at=submitted.isoformat(),
                    observed_at=end.isoformat(), opening=triple(starts[0]), **close)
    starts = re.findall(r"(\d+ \w+ \d{4}) Opening balance Closing balance as at (\d+ \w+ \d{4}) " + numbers, body)
    require(len(starts) == len(ends) == body.count("Opening balance"), "变动日与余额行数不符")
    previous, opening = english_date(starts[0][1]), triple(starts[0][2:])
    balance = opening
    for (day, prior, *amounts), final in zip(starts, ends):
        require(previous == english_date(prior) < english_date(day) <= submitted
                and triple(amounts) == balance, "变动表日期或股本不衔接")
        previous, balance = english_date(day), triple(final)
    totals = re.findall(r"as of today ([\d,]+) Share\(s\)", body)
    require(len(totals) == 3 and triple(totals) == close, "变动表总额不符")
    buybacks = re.findall(r"Repurchase of shares \(shares held as treasury shares\) -([\d,]+) \+([\d,]+) 0 New\b", body)
    require(len(buybacks) == body.count("Repurchase of shares (shares held as treasury shares)"),
            "库存股回购增减列不完整")
    if buybacks:
        require(all(a == b for a, b in buybacks) and opening["issued"] == close["issued"]
                and opening["net"] - close["net"] == sum(int(a.replace(",", "")) for a, _ in buybacks) > 0,
                "库存股回购不衔接")
    return dict(code=code, issuer=headers[0][0], submitted_at=submitted.isoformat(),
                repurchase=bool(buybacks), observed_at=previous.isoformat(), start=english_date(starts[0][1]).isoformat(),
                opening=opening, **close)
