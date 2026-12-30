"""Server-only domestic common shares. No synthetic monthly or adjusted prices."""
import csv
import ftplib
import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from math import isfinite

from ..cache import CachedResponse, DataUnavailable
from .hk_close import KLINE
from .sec import SEC_FACTS
from .yahoo import Chart

DIRECTORY = "https://www.nasdaqtrader.com/dynamic/symdir/{}listed.txt"


def directory_file(cache, nasdaq):
    # Fixed public files listed at https://www.nasdaqtrader.com/trader.aspx?id=symboldirdefs
    # Only a transport substitution. Do not retry disputed or expired directory rows.
    if cache.offline:
        raise DataUnavailable("离线模式缺有效 Nasdaq 名录")
    host = "ftp.nasdaqtrader.com"
    path = "/symboldirectory/" + ("nasdaqlisted.txt" if nasdaq else "otherlisted.txt")
    raw = bytearray()
    try:
        with ftplib.FTP(host, timeout=15) as conn:
            conn.login()
            reply = conn.retrbinary("RETR " + path, raw.extend)
    except ftplib.all_errors as exc:
        raise DataUnavailable("Nasdaq 官方目录不可用") from exc
    _require(reply.startswith("226"))
    response = CachedResponse(url="ftp://" + host + path, payload=raw.decode("utf-8-sig"),
        retrieved_at=datetime.now(timezone.utc).isoformat(), status=226, from_cache=False,
        sha256=hashlib.sha256(raw).hexdigest())
    return cache._text_receipt(response, {}, "HTTPS 目录返回 HTML，使用 Nasdaq 官方 FTP 名录")


def requested(ticker):
    symbol, _, day = os.getenv("XBORDER_US_CLOSED_SESSION", "").partition(":")
    return day if ticker == symbol and (ticker.isalpha() or ticker == "BRK-B") else None


def _require(condition):
    if not condition:
        raise ValueError("unverified listing or currency")


def server_fields(cache, identity, submission, day):
    """Reconcile the SEC registrant, primary listing, latest 10-K and session."""
    ticker = identity["listing"]["ticker"]
    exchange = identity["listing"]["exchange"].upper()
    stage = "us_listing"

    def read(response):
        _require(not response.stale and not response.refresh_failed)
        identity["sources"].append(dict(url=response.url, retrieved_at=response.retrieved_at,
            from_cache=response.from_cache, stale=False, refresh_failed=False,
            status=response.status, sha256=response.sha256))
        return response.payload

    try:
        _require(date.fromisoformat(day) <= date.today())
        _require(not any(s["stale"] or s["refresh_failed"] for s in identity["sources"]))
        dual = ticker == "BRK-B"
        if dual:
            from .brk_cover import CIK, _latest, parse_cover
            from ..cache import sec_user_agent
            _require(identity["cik"] == CIK and exchange == "NYSE" and
                     submission["tickers"].count(ticker) == 1 and "BRK-A" in submission["tickers"])
            cover = _latest(submission)
            directory = cover["url"]
            body = read(cache.get_text(directory, headers={"User-Agent": sec_user_agent()}))
            parse_cover(body.encode("ascii"), cover["form"], cover["period"], with_rights=True)
            nasdaq, name, stamp = False, "Class B Common Stock", date.fromisoformat(cover["filed"])
            _require(stamp <= date.fromisoformat(day))
        else:
            _require(submission["entityType"] == "operating" and submission["tickers"] == [ticker])
            _require(exchange in ("NASDAQ", "NYSE"))
            nasdaq = exchange == "NASDAQ"
            directory = DIRECTORY.format("nasdaq" if nasdaq else "other")
            text = read(cache.get_text(directory))
            if text.lstrip().lower().startswith(("<html", "<!doctype html")):
                response = directory_file(cache, nasdaq)
                directory, text = response.url, read(response)
            lines = text.splitlines()
            created = next(s for s in lines if s.startswith("File Creation Time:"))
            stamp = datetime.strptime(created.split("|")[0].split(": ")[1].strip(), "%m%d%Y%H:%M")
            _require(date.fromisoformat(day) <= stamp.date() <= date.today())
            rows = csv.DictReader(lines, delimiter="|")
            row, = [r for r in rows if r["Symbol" if nasdaq else "ACT Symbol"] == ticker]
            _require(nasdaq or row["Exchange"] == "N")
            _require(row["Test Issue"] == row["ETF"] == "N")
            name = row["Security Name"].strip()
            _require(re.search(r"\bCommon Stock$", name, re.I) and not re.search(
                r"\b(class|depositary|warrant|preferred|units?|rights?)\b", name, re.I))
        stage = "us_currency"
        recent = submission["filings"]["recent"]
        filing = recent["form"].index("10-K")
        accession = recent["accessionNumber"][filing]
        end = recent["reportDate"][filing]
        facts_url = SEC_FACTS.format(cik=identity["cik"])
        facts = read(cache.get_json(facts_url, sec=True))
        _require(str(facts["cik"]).zfill(10) == identity["cik"])
        gaap = facts["facts"]["us-gaap"]
        for tag in ("Assets", "NetIncomeLoss"):
            units = {unit for unit, observations in gaap[tag]["units"].items()
                     for obs in observations if obs.get("accn") == accession
                     and obs.get("form") == "10-K" and obs.get("end") == end}
            _require(units == {"USD"})

        stage = "us_shares"
        if not dual:
            idx = next(i for i, form in enumerate(recent["form"]) if form in ("10-K", "10-Q"))
            observations = facts["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"]
            observed, = [r for r in observations if r.get("accn") == recent["accessionNumber"][idx]
                         and r.get("form") == recent["form"][idx]]
            count = observed["val"]
            _require(type(count) is int and count > 0)
            _require(observed["filed"] == recent["filingDate"][idx])
            _require(date.fromisoformat(recent["reportDate"][idx]) <= date.fromisoformat(observed["end"])
                     <= date.fromisoformat(observed["filed"]) <= date.today())
            _require(observed["end"] <= day)
            identity["source_notes"].update(current_shares=str(count), shares_as_of=observed["end"],
                current_shares_evidence=json.dumps(dict(
                    status="ok", authority="direct_disclosure", field="EntityCommonStockSharesOutstanding",
                    record_period=observed["end"], source="SEC DEI EntityCommonStockSharesOutstanding",
                    value=count, filing=observed, url=facts_url,
                    disclosure=f"股数采用 SEC {observed['form']} 封面截至 {observed['end']} 的流通在外普通股，"
                               "年报加权平均股数仅供核对。"), ensure_ascii=False))

        stage = "us_close"
        code = "us" + ticker.replace("-", ".") + (".OQ" if nasdaq else ".N")
        params = {"param": f"{code},day,,,10,"}
        payload = read(cache.get_json(KLINE, params=params))
        _require(payload["code"] == 0)
        data = payload["data"][code]
        quote = data["qt"][code]
        _require(quote[2] == code[2:] and quote[35] == "USD")
        bar, = [r for r in data["day"] if r[0] == day]
        price = float(bar[2])
        _require(not isinstance(bar[2], bool) and isfinite(price) and price > 0)
        if quote[30].split()[0] == day:
            _require(float(quote[3]) == price)
        identity["us_close"] = dict(receipts=cache.manifest(), day=day, price=price, code=code, directory=directory,
                                    security=name, listed_at=stamp.isoformat(), filing=accession, period=end, facts=facts_url)
        return {"Ticker Symbol": ticker, "Exchange": exchange, "CIK Code": identity["cik"],
                **({"Share Class": "Class B Shares"} if dual else {}),
                "Stock Type": "Common Stock", "Reporting Currency": "USD", "Quote Currency": quote[35]}
    except (DataUnavailable, StopIteration, ValueError, TypeError, AttributeError, IndexError, KeyError, csv.Error) as exc:
        from .us import USResolutionError
        raise USResolutionError(stage, "美股上市证券、财报币种或指定交易日收盘证据不足", identity) from exc


def chart_for(company):
    evidence = company.identity_metadata["us_close"]
    return Chart(company.yahoo, company.price_currency, evidence["price"],
                 date.fromisoformat(evidence["day"]), [])
