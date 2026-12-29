"""Opt-in HK ordinary equity closes and dated single-class share evidence."""

import calendar
import os
import re
from datetime import date

from ..ah_quotes import KLINE as KLINE
from ..ah_quotes import closed_prices, tencent_symbol
from ..cache import DataUnavailable
from ..share_documents import english_date, require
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
    """HKEX FF301, section II, only one listed ordinary class, no treasury."""
    text = re.sub(r"\s+", " ", " ".join(pages))
    code = identity["STR_CODEH"].split(".")[0]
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
    net, treasury, gross = (int(v.replace(",", "")) for v in match.groups())
    require(net == gross > 0 and treasury == 0, "库存或股数不符")
    return dict(observed_at=end.isoformat(), submitted_at=sent.isoformat(),
                issuer=dates[2], code=code, net=net, treasury=treasury, issued=gross)


def verified_shares(cache, evidence, day, listing):
    from ..share_source import acquire

    result = acquire(cache, {"STR_CODEH": listing}, day, single=True)
    month = result.get("monthly") or {}
    if result["status"] != "single_verified" or month["net"] != evidence["value"]:
        raise DataUnavailable("[hk_shares] " + result.get("reason", "股本不一致"))
    stamp = month["observed_at"]
    evidence["annual_reports"] = result.get("annual_reports", [])
    evidence.update(source=month["source_url"], record_period=stamp, as_of=stamp,
                    monthly=month, reason="港交所月末普通股净额与公司概况一致",
                    disclosure=f"采用港交所 {stamp} 月报普通股净额，与东方财富 HK_SHARES 一致。"
                               "未将月报观察日当作报价日，不回填历史股数。")
    return evidence
