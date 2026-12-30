"""Source-reviewed ETF share classes. Recheck the selected exchange quote at use."""
import hashlib
import re
from datetime import date, datetime, timedelta
from math import isclose, isfinite
from zoneinfo import ZoneInfo

from ..cache import DataUnavailable
from ..fx import cny_per_unit
from ..models import Company
from .sg_close import supplied
from .yahoo import CHART, Bar, Chart

VOO = "https://advisors.vanguard.com/investments/products/voo/vanguard-s-and-p-500-etf"
G3B = "https://sg.amova-am.com/general/funds/detail/amova-singapore-sti-etf-sgd-dist-class"
STI = "https://www.lseg.com/content/dam/ftse-russell/en_us/documents/ground-rules/straits-times-index-ground-rules.pdf"
FUNDS = {
    "VOO": dict(name="Vanguard S&P 500 ETF", market="US", exchange="NYSE Arca", venue="PCX",
                currency="USD", zone="America/New_York", close_hour=16, share_class="ETF Shares",
                identifier="CUSIP 922908363", index_code="SPX", index_name="S&P 500", fund_url=VOO,
                benchmark="S&P 500 Index (SPTR)", frequency=4),
    "G3B.SI": dict(name="Amova Singapore STI ETF SGD (Dist) Class", market="SG", exchange="SGX",
                   venue="SES", currency="SGD", zone="Asia/Singapore", close_hour=17, share_class="SGD (Dist)",
                   identifier="ISIN SG1X52941694", index_code="STI", index_name="Straits Times Index",
                   benchmark="Straits Times Index", fund_url=G3B, frequency=2, lot_size=1,
                   former_name="Nikko AM Singapore STI ETF", fee=.002, fee_date="2026-06-30",
                   listing_url="https://links.sgx.com/FileOpen/Amova%20STI%20ETF%20S%24A%20.ashx?App=Announcement&FileID=859174"),
}


def check(ok, reason):
    if not ok:
        raise DataUnavailable(reason)


# https://www.sgx.com/securities/trading — half days end at 12:16 SGT.
# Historical sessions remain applicable after Yahoo rolls currentTradingPeriod
# to the next trading day. Calendar records, not a recurring holiday assumption.
SGX_HOLIDAY_NOTICE = "https://uobkh.com.sg/en/online_stock_market_trading_hours_holiday"
SGX_HALF_DAYS = {"2026-12-24", "2026-12-31"}


def sg_session(meta, stamp):
    period = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    scheduled = stamp.replace(hour=12, minute=16, second=0, microsecond=0)
    if period.get("end"):
        end = datetime.fromtimestamp(period["end"], ZoneInfo("Asia/Singapore"))
        if end.date() == stamp.date():
            if end == scheduled:
                return {"half_day_end": end.isoformat(), "session_source": "currentTradingPeriod"}
            check(str(stamp.date()) not in SGX_HALF_DAYS, "SGX 日历与行情时段冲突")
            if end == stamp.replace(hour=FUNDS["G3B.SI"]["close_hour"], minute=0, second=0, microsecond=0):
                return {"regular_end": end.isoformat(), "session_source": "currentTradingPeriod"}
            return {}
    if str(stamp.date()) in SGX_HALF_DAYS:
        return {"half_day_end": scheduled.isoformat(), "session_source": SGX_HOLIDAY_NOTICE}
    return {}


def sg_daily_session(meta, stamp, cache):
    """After midnight the current session can be one day ahead of the last trade."""
    session = sg_session(meta, stamp)
    end = (meta.get("currentTradingPeriod") or {}).get("regular", {}).get("end")
    zone = ZoneInfo("Asia/Singapore")
    if (session or stamp.hour >= FUNDS["G3B.SI"]["close_hour"] or not end
            or datetime.fromtimestamp(end, zone).date() <= stamp.date()):
        return session
    # Query only the exchange timetable. Keep every price and timestamp on the daily receipt.
    symbol = meta["symbol"]
    schedule = cache.get_json(CHART.format(symbol=symbol), params=dict(range="5d", interval="5m"))
    data, = schedule.payload["chart"]["result"]
    market = data["meta"]
    check(not schedule.stale and not schedule.refresh_failed and all(
        market[key] == meta[key] for key in
        ("symbol", "exchangeName", "currency", "exchangeTimezoneName", "instrumentType")
    ), "SGX 历史时段来源与日线不一致")
    windows = [(datetime.fromtimestamp(w["start"], zone), datetime.fromtimestamp(w["end"], zone))
               for group in market["tradingPeriods"] for w in group
               if datetime.fromtimestamp(w["start"], zone).date() == stamp.date()]
    check(len(windows) == 1 and windows[0][0] <= stamp <= windows[0][1], "SGX 成交日交易时段无法确认")
    return dict(regular_end=windows[0][1].isoformat(), session_source="tradingPeriods",
                session_sha256=schedule.sha256, session_retrieved=schedule.retrieved_at)


def sg_closed(stamp, retrieved, session):
    if not session.get("half_day_end"):
        # A last trade can precede the source's session end (G3B, 2026-12-28).
        # Require post-session retrieval and a matching daily close in both callers.
        hour = FUNDS["G3B.SI"]["close_hour"]
        end = stamp.replace(hour=hour, minute=0, second=0, microsecond=0)
        if not session.get("regular_end"):
            return stamp >= end
        source = session.get("session_source")
        if source == "tradingPeriods":
            if not re.fullmatch("[a-f0-9]{64}", session.get("session_sha256", "")):
                return False
            observed = datetime.fromisoformat(session.get("session_retrieved", "1970-01-01").replace("Z", "+00:00"))
            if observed.tzinfo is None or not end <= observed <= datetime.now(ZoneInfo("Asia/Singapore")):
                return False
        if (source not in ("currentTradingPeriod", "tradingPeriods")
                or session["regular_end"] != end.isoformat() or str(stamp.date()) in SGX_HALF_DAYS):
            return False
        fetched = datetime.fromisoformat(retrieved.replace("Z", "+00:00"))
        return (stamp.hour >= 9 and fetched.tzinfo is not None
                and max(stamp, end) <= fetched <= datetime.now(ZoneInfo("Asia/Singapore")))
    end = stamp.replace(hour=12, minute=16, second=0, microsecond=0)
    fetched = datetime.fromisoformat(retrieved.replace("Z", "+00:00"))
    source = session.get("session_source")
    verified = source == "currentTradingPeriod" or (
        source == SGX_HOLIDAY_NOTICE and str(stamp.date()) in SGX_HALF_DAYS)
    return (verified and session["half_day_end"] == end.isoformat() and fetched.tzinfo is not None
            and stamp.hour >= 9 and max(stamp, end) <= fetched <= datetime.now(ZoneInfo("Asia/Singapore")))


def quote(symbol, cache):
    f = FUNDS[symbol]
    zone = ZoneInfo(f["zone"])
    official = supplied(symbol) if f["exchange"] == "SGX" else None
    try:
        response = cache.get_json(CHART.format(symbol=symbol), params=dict(range="10y", interval="1d", events="div,splits"))
        check(not response.stale and not response.refresh_failed, "Yahoo 日线过期或刷新失败")
    except DataUnavailable as exc:
        if not official or cache.offline:
            raise
        day = date.fromisoformat(official["row"]["date"])
        session = sg_session({}, datetime.fromisoformat(official["cutoff"]))
        return None, [day], dict(symbol=symbol, price=official["row"]["close"], observed=str(day), **session,
            close_time=official["cutoff"], source=official["url"], retrieved=official["retrieved"],
            sha256=official["sha256"], sgx_close=official, fallback="sgx_amova_sina",
            reason="Yahoo HTTP 403" if "403" in str(exc) else "Yahoo 日线不可用或刷新失败")
    result, = response.payload["chart"]["result"]
    meta = result["meta"]
    check(meta["symbol"] == symbol and meta["instrumentType"] == "ETF" and meta["exchangeName"] == f["venue"]
          and meta["currency"] == f["currency"] and meta["exchangeTimezoneName"] == f["zone"]
          and str(meta["longName"]).casefold() == f["name"].casefold(), f"{symbol} 份额、交易所、币种或时区冲突")
    now = datetime.now(zone)
    stamp = datetime.fromtimestamp(meta["regularMarketTime"], zone)
    day, price = stamp.date(), meta["regularMarketPrice"]
    dates = [datetime.fromtimestamp(v, zone).date() for v in result["timestamp"]]
    closes = result["indicators"]["quote"][0]["close"]
    singapore = f["exchange"] == "SGX"
    if official:
        target = date.fromisoformat(official["row"]["date"])
        check(target <= day == dates[-1] and stamp <= now and now.date() - target <= timedelta(days=4)
              and len(dates) == len(closes) and dates == sorted(set(dates)) and target in dates,
              "SGX 收盘日未在基金日线覆盖范围")
        last = dates.index(target)
        price = official["row"]["close"]
        check(closes[last] is None or isclose(closes[last], price, rel_tol=1e-6), "SGX 与基金日线价格冲突")
        session = sg_session({}, datetime.fromisoformat(official["cutoff"]))
        return result, dates[:last+1], dict(symbol=symbol, price=price, observed=str(target), **session,
            close_time=official["cutoff"], source=official["url"], retrieved=official["retrieved"],
            sha256=official["sha256"], sgx_close=official, distribution_history_sha256=response.sha256)
    session = sg_daily_session(meta, stamp, cache) if singapore else {}
    closed = sg_closed(stamp, response.retrieved_at, session) if singapore else stamp.hour >= f["close_hour"]
    check(day == dates[-1] and stamp <= now and day.weekday() < 5 and closed
          and now.date() - day <= timedelta(days=4) and len(dates) == len(closes)
          and 0 < price and isclose(price, closes[-1], rel_tol=1e-6), "本地收盘时点、日线或报价冲突")
    evidence = dict(symbol=symbol, price=price, observed=day.isoformat(), close_time=stamp.isoformat(),
                    source=response.url, retrieved=response.retrieved_at, sha256=response.sha256, **session)
    return result, dates, evidence


def resolve(raw, cache):
    from .us import USResolutionError
    symbol = raw.strip().upper()
    f = FUNDS[symbol]
    try:
        _, _, snapshot = quote(symbol, cache)
    except (DataUnavailable, KeyError, TypeError, ValueError, IndexError, OverflowError, OSError) as exc:
        raise USResolutionError("etf_identity_unverified", f"{symbol} 无法核验基金份额或报价，{exc}") from exc
    listing = dict(ticker=symbol, quote_currency=f["currency"], unit="份", **f)
    return Company(key=symbol, name=f["name"], name_en=f["name"], market=f["market"], exchange=f["exchange"],
                   sector="fund", subsector="index_etf", financial_currency=f["currency"], price_currency=f["currency"],
                   yahoo=symbol, fiscal_year_end="12-31" if symbol == "VOO" else "06-30", instrument_type="etf",
                   description=f["benchmark"], identity_metadata=dict(listing=listing, canonical_name=f["name"],
                   quote=snapshot, reviewed="2026-12-13", issuer_id=f["identifier"], listings=[symbol]))


def chart(company, cache):
    tick = (company.identity_metadata or {}).get("quote", {})
    if company.key == "G3B.SI" and tick.get("fallback") == "sgx_amova_sina":
        return Chart(company.key, "SGD", tick["price"], date.fromisoformat(tick["observed"]), [])
    data, days, tick = quote(company.key, cache)
    adj = data["indicators"]["adjclose"][0]["adjclose"]
    closes = data["indicators"]["quote"][0]["close"]
    check(len(closes) == len(adj), "基金日线长度不符")
    bars = [Bar(d, c, a) for d, c, a in zip(days, closes[:len(days)], adj[:len(days)], strict=True) if c]
    return Chart(company.key, FUNDS[company.key]["currency"], tick["price"], days[-1], bars)


def distributions(events, f, day):
    check(not events.get("splits"), "出现份额拆分，须核对分派单位")
    payments = {}
    start = day.replace(year=day.year - 1, day=28 if day.month == 2 and day.day == 29 else day.day)
    for row in events.get("dividends", {}).values():
        ex = datetime.fromtimestamp(row["date"], ZoneInfo(f["zone"])).date()
        if start < ex <= day:
            check(ex.isoformat() not in payments and isfinite(row["amount"]) and row["amount"] > 0,
                  "派发金额或日期冲突")
            payments[ex.isoformat()] = row["amount"]
    periods = {(d[:4], (int(d[5:7])-1) // (12 // f["frequency"])) for d in payments}
    check(len(payments) == len(periods) == f["frequency"], "近一年实际分派缺失或重复")
    return payments


SHEET = "https://fund-docs.vanguard.com/F0968.pdf"


def sheet_data(text, day):
    text = " ".join(text.split())
    check(all(s in text for s in ("Vanguard S&P 500 ETF", "Ticker symbol VOO", "CUSIP number 922908363",
              "Exchange NYSE Arca", "Dividend schedule Quarterly", "Index ticker (Bloomberg) SPTR",
              "Year to date 1 year 3 years 5 years 10 years")), "Vanguard 份额、基准、交易所或回报列冲突")

    def one(pattern):
        matches = re.findall(pattern, text)
        check(len(matches) == 1, "Vanguard 费率、日期或一年回报未唯一核实")
        return matches[0]

    end = one(r"for period ended ([A-Z][a-z]+) (\d+), (\d{4})")
    quarter = {"March": 3, "June": 6, "September": 9, "December": 12}
    observed = date(int(end[2]), quarter[end[0]], int(end[1]))
    check((observed + timedelta(days=1)).day == 1 and 0 <= (day-observed).days <= 123,
          "Vanguard 一年跟踪观察期与报价日不符或已过期")
    fee = float(one(r"Expense ratio \d+ ([\d.]+)%")) / 100
    returns = r"(?: -?[\d.]+%?){2} (-?[\d.]+)%?(?= )"
    nav = float(one(r"Net asset value \(NAV\) return \d+" + returns)) / 100
    benchmark = float(one("S&P 500 Index" + returns)) / 100
    check(0 < fee < 1 and min(nav, benchmark) > -1, "产品费率或基准回报异常")
    return dict(source=SHEET, tracking_end=observed.isoformat(), fee=fee, nav_return_1y=nav, benchmark_return_1y=benchmark)


def vanguard(cache, day):
    from io import BytesIO

    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    check(not cache.offline, "离线无法核实 Vanguard 最新基金资料")
    r = cache.session.get(SHEET, timeout=20)
    r.raise_for_status()
    try:
        data = sheet_data(PdfReader(BytesIO(r.content)).pages[0].extract_text(), day)
    except PyPdfError as exc:
        raise DataUnavailable("Vanguard 基金资料无法解析") from exc
    return dict(data, retrieved=date.today().isoformat(), sha256=hashlib.sha256(r.content).hexdigest())


# FTSE Russell, page 2, Index Characteristics, STI column (not FTSE ST All-Share).
STI_YIELD = dict(source="https://research.ftserussell.com/Analytics/FactSheets/Home/DownloadSingleIssue?issueName=STI&isManual=False",
                 sha256="ff500e79452529d9393132c5674dfaad79142e47edc9cbdb15ac26a67447700a",
                 observed="2026-11-30", retrieved="2026-12-13", page=2, index="STI", dividend_yield=.0433)
SGX = "https://links.sgx.com/1.0.0/corporate-announcements/"
PAYMENTS = {
    "2026-01-02": dict(amount=.0932, source=SGX+"C6YCWKLYTU0K7TFM/", reviewed="2026-12-13"),
    "2026-07-01": dict(amount=.0967, source=SGX+"O41MSC7AZI8W4J2S/a9799fe3c6e0f01c760ed8f38772dc092cd50dbffd58e410efe6dfa32f5d9af6",
                       reviewed="2026-12-13"),
}


def amova(cache, include_sheet=False):
    from bs4 import BeautifulSoup
    r = cache.get_text(G3B)
    text = " ".join(BeautifulSoup(r.payload, "html.parser").stripped_strings)
    check(not r.stale and not r.refresh_failed and all(s in text for s in (
        "SG1X52941694", "G3B SGX Code", "SGD (Dist) Class", "Amova STI ETF S$D",
        "Straits Times Index (STI)", "1 unit per lot", "Listing Singapore Exchange")),
        "Amova 管理人页面未核实派息柜台、单位或跟踪指数")
    check("Total Expense Ratio 0.20% p.a. (Audited as of financial period ended 30 June 2026)" in text
          and "assuming all dividends and distributions are reinvested" in text, "管理人费率或再投资口径待核")
    prefix = "Return (%)* 1m 3m 6m 1yr 3yr 5yr Since Inception NAV-NAV "
    row = r"([0-9. -]+)"
    match, = re.findall(re.escape(prefix)+row+r" Benchmark \^ "+row+
                        r" Source: Amova Asset Management Asia Limited as of (\d+ [A-Za-z]+ \d{4})", text)
    nav, benchmark, end = match
    check(len(nav.split()) == len(benchmark.split()) == 7, "Amova 回报列错位")
    extra = {}
    if include_sheet:
        from urllib.parse import urljoin
        link, = BeautifulSoup(r.payload, "html.parser").select('a[title="Distribution Summary"][href]')
        extra["distribution_url"] = urljoin(r.url, link["href"])
    return dict(source=r.url, retrieved=r.retrieved_at, sha256=r.sha256, fee=.002, fee_date="2026-06-30", **extra,
                tracking_end=datetime.strptime(end, "%d %b %Y").date().isoformat(),
                nav_return_1y=float(nav.split()[3])/100, benchmark_return_1y=float(benchmark.split()[3])/100)


def sti_close(cache, meta, day, daily):
    if daily is not None:
        return daily, {}
    # After rollover the daily slot may exist with null OHLC. Only a bar at
    # the exchange's exact close, matching the final index tick, can confirm it.
    r = cache.get_json(CHART.format(symbol="^STI"), params=dict(range="5d", interval="5m"))
    data, = r.payload["chart"]["result"]
    m = data["meta"]
    check(not r.stale and not r.refresh_failed and m["dataGranularity"] == "5m"
          and all(m[key] == meta[key] for key in ("symbol", "exchangeName", "currency",
                  "exchangeTimezoneName", "instrumentType", "regularMarketTime")),
          "STI 收市柱与日线身份或末笔时刻不符")
    zone = ZoneInfo("Asia/Singapore")
    tick = datetime.fromtimestamp(meta["regularMarketTime"], zone)
    ends = [datetime.fromtimestamp(w["end"], zone) for group in m["tradingPeriods"] for w in group
            if datetime.fromtimestamp(w["end"], zone).date() == day]
    times, values = data["timestamp"], data["indicators"]["quote"][0]["close"]
    check(len(ends) == 1 and len(times) == len(values) and times and times[-1] == ends[0].timestamp()
          and tick.date() == day and tick >= ends[0] and str(day) not in SGX_HALF_DAYS
          and ends[0] == tick.replace(hour=FUNDS["G3B.SI"]["close_hour"], minute=0, second=0, microsecond=0)
          and tick <= datetime.fromisoformat(r.retrieved_at.replace("Z", "+00:00"))
          and values[-1] and values[-1] > 0 and meta["regularMarketPrice"] == m["regularMarketPrice"]
          and isclose(meta["regularMarketPrice"], values[-1], rel_tol=1e-6),
          "STI 收市柱缺失或与收盘终值冲突")
    return values[-1], dict(closing_bar=dict(source=r.url, sha256=r.sha256, retrieved=r.retrieved_at,
                            end=ends[0].isoformat(), close=values[-1], final=meta["regularMarketPrice"]))


def inputs(cache, company, e):
    f = FUNDS[company.key]
    snapshot = company.identity_metadata.get("quote", {})
    alternate = company.key == "G3B.SI" and snapshot.get("fallback") == "sgx_amova_sina"
    if alternate:
        tick = snapshot
    else:
        data, days, tick = quote(company.key, cache)
        alternate = tick.get("fallback") == "sgx_amova_sina"
    listing = company.identity_metadata.get("listing", {})
    check(all(listing.get(k) == v for k, v in f.items()) and listing.get("ticker") == company.key
          and listing.get("unit") == "份" and listing.get("quote_currency") == f["currency"]
          and (company.yahoo, company.exchange, company.market, company.price_currency, company.financial_currency)
          == (company.key, f["exchange"], f["market"], f["currency"], f["currency"]),
          "报价、上市柜台、指数或计价单位冲突")
    e.update(quote=tick, profile_verified=True, local_fx=1, max_quote_days=4, cny_comparison=cny_per_unit()[f["currency"]],
             fx_policy="valuation_fx.yaml 2026-11-12 固定比较假设", splits=[])
    if alternate:
        from .sg_income import inputs as sg_inputs
        sg_inputs(cache, e, amova(cache, include_sheet=True), STI_YIELD.copy())
        return
    e["distributions"] = distributions(data.get("events", {}), f, days[-1])
    e["ttm"] = sum(e["distributions"].values())
    if company.key == "VOO":
        e["manager"] = vanguard(cache, days[-1])
    else:
        r = cache.get_json(CHART.format(symbol="^STI"), params=dict(range="10y", interval="1d"))
        idx, = r.payload["chart"]["result"]
        meta = idx["meta"]
        check(not r.stale and not r.refresh_failed and meta["symbol"] == "^STI" and meta["instrumentType"] == "INDEX"
              and meta["currency"] == "SGD" and meta["exchangeTimezoneName"] == f["zone"], "STI 日线身份或时区冲突")
        dates = [datetime.fromtimestamp(d, ZoneInfo(f["zone"])).date() for d in idx["timestamp"]]
        last_tick = datetime.fromtimestamp(meta["regularMarketTime"], ZoneInfo(f["zone"]))
        prior = "sgx_close" in tick and days[-1] < last_tick.date()
        check(meta["exchangeName"] == f["venue"] and dates[-1] == last_tick.date()
              and dates == sorted(set(dates)) and days[-1] in dates, "STI 与 G3B 收盘日不一致")
        closes = idx["indicators"]["quote"][0]["close"]
        check(len(dates) == len(closes), "STI 日线长度不符")
        if prior:
            end = dates.index(days[-1]) + 1
            dates, closes = dates[:end], closes[:end]
            close, proof = closes[-1], {"next_session_tick": last_tick.isoformat()}
        else:
            check(dates[-1] == days[-1], "STI 与 G3B 收盘日不一致")
            close, proof = sti_close(cache, meta, dates[-1], closes[-1])
        check(close is not None and close > 0, "STI 缺有效当日收盘")
        e.update(observed=dates[-1].isoformat(), close=close, history_sha256=r.sha256, retrieved=r.retrieved_at,
                 close_days={str(y): len({d for d, c in zip(dates, closes, strict=True) if d.year == y and c and c > 0})
                             for y in range(days[-1].year - 7, days[-1].year)})
        check(min(e["close_days"].values()) >= 60 and dates == sorted(set(dates)), "STI 缺七年合格收盘历史")
        stamp = datetime.fromisoformat(tick["close_time"]) if prior else last_tick
        session = sg_session({}, stamp) if prior else sg_daily_session(meta, stamp, cache)
        check(stamp.date() == dates[-1] and sg_closed(stamp, r.retrieved_at, session)
              and session.get("half_day_end") == tick.get("half_day_end")
              and stamp <= datetime.now(ZoneInfo(f["zone"]))
              and (last_tick <= datetime.fromisoformat(r.retrieved_at.replace("Z", "+00:00")) if prior
                   else isclose(meta["regularMarketPrice"], close, rel_tol=1e-6)), "STI 收盘时点或价格无效")
        e.update(manager=amova(cache), yield_sheet=STI_YIELD.copy(), payments={d: v.copy() for d, v in PAYMENTS.items()},
                 index_quote=dict(source=r.url, retrieved=r.retrieved_at, sha256=r.sha256, close_time=stamp.isoformat(),
                                  symbol=meta["symbol"], zone=meta["exchangeTimezoneName"], currency=meta["currency"], **session, **proof),
                 year_ends={}, yield_url=STI_YIELD["source"])
        for d, value in zip(dates, closes, strict=True):
            if value and value > 0:
                if str(d.year) in e["close_days"]:
                    e["year_ends"][str(d.year)] = [d.isoformat(), value]
                if d.isoformat() == STI_YIELD["observed"]:
                    e["yield_close"] = value


def cash(e):
    """Cap net fund distributions once. NAV underperformance already includes the fee."""
    f = e["manager"]
    check(f["source"] == SHEET and f["sha256"] and f["retrieved"] and 0 < f["fee"] < 1, "Vanguard 费用依据缺失")
    end = date.fromisoformat(f["tracking_end"])
    check(0 <= (date.fromisoformat(e["observed"]) - end).days <= 123, "Vanguard 一年跟踪数据缺失或待更新")
    drag = max(f["fee"], f["benchmark_return_1y"] - f["nav_return_1y"])
    net = e["quote"]["price"] * (e["dividend_yield"] - drag)
    check(net > 0 and isfinite(net), "扣除跟踪损耗后分派代理无效")
    return dict(drag=drag, net_cap=net, cf0=min(e["ttm"], net), policy="XBorder 海外 ETF 2026-12-13 假设")


def validate(t, m, e):
    c, tick = t.company, e["quote"]
    f = FUNDS[c.key]
    listing = c.identity_metadata["listing"]
    stamp = datetime.fromisoformat(tick["close_time"])
    check(all(listing.get(k) == v for k, v in f.items()) and listing["unit"] == "份"
          and listing["quote_currency"] == f["currency"] and listing["ticker"] == c.key
          and e["fund_close_zone"] == e["index_close_zone"] == f["zone"]
          and stamp.date().isoformat() == tick["observed"] and stamp.hour >= f["close_hour"]
          and stamp.utcoffset() == stamp.astimezone(ZoneInfo(f["zone"])).utcoffset()
          and tick["sha256"] and tick["retrieved"], "海外 ETF 柜台、币种、时区或时点冲突")
    check(c.key == m["profile_code"] == "VOO" and m["fund_type"] == "ETF" and c.is_etf and c.key == c.yahoo == tick["symbol"] and c.exchange == f["exchange"]
          and c.market == f["market"] and c.name == f["name"] and e["listing"] == f
          and c.price_currency == c.financial_currency == f["currency"] and t.fx_current == e["local_fx"] == 1
          and e["cny_comparison"] == cny_per_unit()[c.price_currency]
          and tick["source"] == CHART.format(symbol=c.key) and tick["price"] == t.current_price == t.current_price_fin
          and tick["observed"] == str(t.current_price_date) and e["splits"] == m["splits"] == [],
          "海外 ETF 身份、报价来源、拆分或汇率冲突")
    check(all(0 <= (stamp.date() - date.fromisoformat(d)).days < 366 for d in e["distributions"])
          and len(e["distributions"]) == f["frequency"] and all(v > 0 for v in e["distributions"].values())
          and e["ttm"] == sum(e["distributions"].values()) and e["cash"] == cash(e), "实际分派与净现金不一致")


def summary(e):
    f = e["listing"]
    text = (f"{e['symbol']} {f['exchange']} {f['share_class']}，{f['identifier']}，{f['benchmark']}，"
            f"{e['unit']}，{f['zone']}。管理人资料核对 {e['reviewed']}，取数 {e['attempted_on']}。")
    if "quote" in e:
        text += (f"Yahoo 收盘（最多距取数日 4 个自然日） {e['quote']['close_time']} 报 {e['quote']['price']}，本币汇率 1，"
                 f"人民币仅按 {e['fx_policy']} × {e['cny_comparison']} 比较。")
    if "ttm" in e:
        text += f"近一年每份分派 {e['ttm']:.4f}（除息日 {', '.join(sorted(e['distributions']))}），不保证延续。"
    if e["symbol"] == "G3B.SI":
        days = "、".join(f"{y} 年 {n} 日" for y, n in e.get("close_days", {}).items())
        if days:
            text += f"Amova 派息类每手 1 份，STI 收盘 {e['observed']} 为 {e['close']:.2f}，仅收盘样本 {days}。"
        return text + "未取得合格估值年度"
    if "cash" in e:
        a, f = e["cash"], e["manager"]
        text += (f"SPX.GI 美元价格指数，韭圈儿 {e['observed']} 股息率 {e['dividend_yield']:.2%}，"
                 f"样本 {e['years']}，有效日 {e['sample_days']}。Vanguard 基金资料（{f['retrieved']} 抓取）费率 {f['fee']:.2%}，"
                 f"截至 {f['tracking_end']} 一年 NAV {f['nav_return_1y']:.2%}、SPTR {f['benchmark_return_1y']:.2%}。"
                 f"{a['policy']}，跟踪数据限季末后 123 天内使用。费率与跑输幅度取较大值 {a['drag']:.2%}，从指数股息率扣一次，"
                 f"乘美元报价得到上限 {a['net_cap']:.4f}，与实派取低得每份起点 {a['cf0']:.4f}，不再扣费。")
    return text.rstrip("。")
