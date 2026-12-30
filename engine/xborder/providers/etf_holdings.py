"""Reviewed quarterly holdings. Never combine different portfolios to fill a coverage gap."""
import re
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from ..ah_quotes import KLINE, exchange_calendar, tencent_rows, tencent_symbol
from ..cache import DataUnavailable
from ..models import Company, CompanyHistory
from .eastmoney import A_MAIN, EM_BASE, EM_REFERER, HK_MAIN
from .etf import FUND_F10_URL, INDEX_DATA_URL, MIN_TRADING_DAYS
from .etf_series import SAFE, SERIES, require

AS_OF = "2026-09-30"
REVIEW = "2026-12-13"
PUBLISHED = "2026-10-27"
ZONE = ZoneInfo("Asia/Shanghai")
NOTICES = "https://api.fund.eastmoney.com/f10/JJGG"
SSE = "https://yunhq.sse.com.cn:32042/v1/sh1/dayk/"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/"
FUNDS = {"520550.SS": ("港股红利低波ETF招商", "招商恒生港股通红利低波动", "HSHYLV", .70),
         "588510.SS": ("科创创业人工智能ETF华夏", "华夏中证科创创业人工智能", "932456", .70),
         "520650.SS": ("港股通互联网ETF南方", "南方中证港股通互联网", "931637", .70)}
FX = dict(url=SAFE, retrieved=REVIEW, date=AS_OF, currency="HKD", cny_per_100=85.842,
          sha256="d117aca130d4186c325301e00ffd98330a7308abd3e4c499a61ce0e6438cdc97")


def uses_holdings(c):
    # Explicit index_etf records retain the separately validated seven-year series route.
    return c.key in FUNDS and (c.key != "520550.SS" or c.subsector != "index_etf")


def company(key):
    return Company(key=key, yahoo=key, eastmoney=key[:6]+".SH", name=FUNDS[key][0], name_en="",
                   market="A", exchange="SSE", sector="fund", subsector="equity_etf", instrument_type="etf",
                   financial_currency="CNY", price_currency="CNY", fiscal_year_end="12-31",
                   description=FUNDS[key][1]+"交易型开放式指数证券投资基金")


# Code, issuer, shares, fair value in CNY, percentage of net assets. Rounding stays visible.
BOOKS = {
    "520550.SS": dict(shares=1223524000, assets=1324210111.80, nav=1.0823, currency="HKD", residual_pct=73.52,
                       notice="AN202610261830937331", pages=[2, 3, 4, 8, 9],
                       sha256="5652f69de3168d796844a8d4cbe7e5d8e9a7604c62417a8e034dfe8c7c25c5a2",
                       eps_currencies={"00384": "HKD", "00152": "HKD", "03311": "CNY", "01368": "CNY",
                                       "00288": "USD", "02666": "CNY", "03360": "CNY", "00390": "CNY",
                                       "00762": "CNY", "03877": "HKD"},
                       usd_fx=dict(FX, currency="USD", cny_per_100=673.51),
                       positions=[
        ["00384", "中国燃气", 8320000, 39352719.74, 2.97],
        ["00152", "深圳国际", 8521000, 37743319.59, 2.85],
        ["03311", "中国建筑国际", 4740000, 36213306.12, 2.73],
        ["01368", "特步国际", 12120000, 36206095.39, 2.73],
        ["00288", "万洲国际", 6076500, 34531172.04, 2.61],
        ["02666", "环球医疗", 8818500, 34405544.42, 2.60],
        ["03360", "远东宏信", 6179000, 34185421.93, 2.58],
        ["00390", "中国中铁", 12323000, 34062157.11, 2.57],
        ["00762", "中国联通", 6972000, 32647652.63, 2.47],
        ["03877", "中国船舶租赁", 15122000, 31349180.78, 2.37],
    ]),
    "520650.SS": dict(shares=2344755000, assets=1311157718.77, nav=.5592, currency="HKD", residual_pct=17.22,
                       notice="AN202610261830945518", pages=[2, 3, 8, 9],
                       sha256="a1e0c37b36665489412ffbaacd3e2b05f5bf9b291e1ebea95eebaddcb0daebf9",
                       positions=[
        ["09988", "阿里巴巴-W", 1967400, 180031997.15, 13.73],
        ["00700", "腾讯控股", 470600, 174112126.81, 13.28],
        ["09888", "百度集团-W", 2104950, 155034695.16, 11.82],
        ["01810", "小米集团-W", 5812800, 125943152.11, 9.61],
        ["03690", "美团-W", 1984100, 122118803.45, 9.31],
        ["09999", "网易", 615200, 101712056.92, 7.76],
        ["01024", "快手-W", 2916900, 77471448.72, 5.91],
        ["02423", "贝壳-W", 1995500, 76398779.11, 5.83],
        ["06618", "京东健康", 1233650, 38123633.99, 2.91],
        ["00020", "商汤-W", 32588000, 34408254.88, 2.62],
    ]),
    "588510.SS": dict(shares=311175000, assets=252682860.40, nav=.8120, currency="CNY", residual_pct=36.64,
                       notice="AN202610261830938340", pages=[3, 7, 8],
                       sha256="400415b639ed768be261593cf70c68b7b12b6dc8593a7d0063f87eeaae53941f",
                       positions=[
        ["688008", "澜起科技", 126741, 25640971.71, 10.15],
        ["688041", "海光信息", 109469, 24827569.20, 9.83],
        ["688256", "寒武纪", 22918, 23124491.18, 9.15],
        ["300502", "新易盛", 54880, 21348320.00, 8.45],
        ["300308", "中际旭创", 24800, 20049312.00, 7.93],
        ["300857", "协创数据", 49700, 12482652.00, 4.94],
        ["688521", "芯原股份", 61081, 10486386.08, 4.15],
        ["300442", "润泽科技", 118900, 7611978.00, 3.01],
        ["688111", "金山办公", 33378, 7303106.40, 2.89],
        ["300223", "君正股份", 56000, 7232400.00, 2.86],
    ]),
}


# PE-qualified trading days, not a shorter calibration period.
HISTORY = {
    "520650.SS": ("2021-01-11", [238, 242, 242, 242, 243, 232],
                  "52b9b2d3853e85a9dc6b12141064fa1b04012a90b0cd46ac2281955c6bd44c5c"),
    "588510.SS": ("2025-12-15", [13, 228], "6dd52e80296fe57bf47affed105dc54bff60244fa750f221e4a9392bed7dc908"),
}
# Audited ex-date event counts in position order, not assumed dividend amounts.
COUNTS = {"520550.SS": [2, 1, 2, 2, 3, 1, 2, 3, 1, 2],
          "520650.SS": [1, 1, 0, 0, 0, 4, 1, 1, 0, 0], "588510.SS": [2, 2, 1, 1, 2, 1, 0, 2, 1, 1]}


def index_history(key):
    if key == "520550.SS":
        name, code, request, *_, fund, index = SERIES[key]
        return dict(code=code, name=name, request_code=request, fund_url=fund, index_url=index,
                    url=INDEX_DATA_URL, retrieved=REVIEW, years=None, first_pe=None,
                    gap="七年 PE/PB 序列与股息率不可核，已排除上证红利 000015")
    first, counts, sha = HISTORY[key]
    return dict(url=INDEX_DATA_URL, retrieved=REVIEW, first_pe=first, through="2026-12-11",
                  code=FUNDS[key][2]+".CSI", sha256=sha, years=sum(n >= MIN_TRADING_DAYS for n in counts[:-1]),
                  pe_days={str(int(first[:4])+i): n for i, n in enumerate(counts)})


def register(key):
    b = deepcopy(BOOKS[key])
    series = index_history(key)
    b.update(symbol=key, as_of=AS_OF, published=PUBLISHED, retrieved=REVIEW, history=series,
             url=f"https://pdf.dfcfw.com/pdf/H2_{b['notice']}_1.pdf", unit="CNY/份",
             threshold=FUNDS[key][3], fx=deepcopy(FX) if b["currency"] == "HKD" else None,
             columns=["code", "name", "shares", "value_cny", "weight_pct"])
    return b


def source(cache, evidence, tag, url, params=None, ref="https://fundf10.eastmoney.com/", html=False):
    get = cache.get_text if html else cache.get_json
    r = get(url, params=params, headers={"Referer": ref})
    evidence[tag] = dict(url=r.url, params=params, retrieved=r.retrieved_at, sha256=r.sha256,
                         refresh_failed=r.refresh_failed, stale=r.stale)
    require(r.status == 200 and r.url == url and r.sha256 and r.retrieved_at and not r.refresh_failed and not r.stale,
            f"{tag} 来源失败、冲突或过期")
    return r.payload


def history(c, cache):
    from ..ah_quotes import daily_close, session_cutoff
    from ..etf_lookthrough import REFERENCE_FUNDS
    day, close = session_cutoff("A", datetime.now(ZONE))
    evidence = {}
    try:
        q = source(cache, evidence, "quote", SSE+c.key[:6], dict(select="date,close", begin=-4, end=-1),
                   "https://www.sse.com.cn/")
    except DataUnavailable:
        if c.key not in REFERENCE_FUNDS:
            raise
        return CompanyHistory(company=c, years=[], market={}, current_price=None, current_price_date=day,
                              current_price_fin=None, fx_current=1, source_notes={
                                  "quote_unavailable": str(day), "price": f"上交所 {day} 收盘不可用，仅看持仓参考，暂停现价比较。"})
    require(q["code"] == c.key[:6] and datetime.fromisoformat(evidence["quote"]["retrieved"]) >= close,
            "基金报价代码不符或取数早于收盘")
    price = daily_close(q["kline"], day)
    return CompanyHistory(company=c, years=[], market={}, current_price=price, current_price_date=day,
                          current_price_fin=price, fx_current=1, source_notes={
                              "price": f"上交所 {day} 收盘，仅作交易参考，{SSE+c.key[:6]}",
                              "valuation": f"{AS_OF} 持仓代理，不使用短指数历史估值"})


def issuer(code):
    if len(code) == 5:
        return code+".HK", code.lstrip("0").zfill(4)+".HK", "HKG"
    return (code+".SH", code+".SS", "SHH") if code.startswith("6") else (code+".SZ", code+".SZ", "SHZ")


def periods(code):
    march = code == "09988"
    return ["2026-06-30", "2026-03-31" if march else "2025-12-31", "2025-06-30"]


def statement_table(code):
    if code in ("03360", "03877"):
        return "RPT_HKF10_FN_SMAININDICATOR"
    return HK_MAIN if len(code) == 5 else A_MAIN


SUSPEND = "https://datacenter-web.eastmoney.com/api/data/v1/get"
WINDOW = "2025-10-01"


def tencent_request(code):
    return dict(param=f"{tencent_symbol(code)},day,2025-01-01,{AS_OF},640")


def suspend_request(day):
    return dict(reportName="RPT_CUSTOM_SUSPEND_DATA_INTERFACE", columns="ALL",
                filter=f"""(MARKET="全部")(DATETIME='{day}')""",
                pageNumber=1, pageSize=500, source="WEB", client="WEB")


def mainland_days():
    return {d.date().isoformat() for d in exchange_calendar("XSHG", int(AS_OF[:4]))[0].sessions_in_range(WINDOW, AS_OF)}


def check_halt(row, days):
    missing = sorted(mainland_days() - set(days))
    halt = row["suspension"]
    require(missing and not set(days) - mainland_days() and missing == halt["days"]
            and halt["params"] == suspend_request(missing[0])
            and halt["security"] == issuer(row["code"])[0]
            and halt["start"] == missing[0]+" 09:30:00"
            and halt["end"] == missing[-1]+" 15:00:00"
            and not any(missing[0] <= d <= missing[-1] for d in days),
            "缺失日与全天停牌不一致")


def tencent_events(cache, row, payload):
    code = row["code"]
    _, symbol, exchange = issuer(code)
    hk = exchange == "HKG"
    bars = tencent_rows(payload, tencent_symbol(code), "day")
    closes, splits, dividends = {}, [], []
    for stamp, _, close, *rest in bars:
        require("2025-01-01" <= stamp <= AS_OF and stamp not in closes and float(close) > 0,
                "腾讯交易日或不复权收盘异常")
        closes[stamp] = float(close)
        for action in (v for v in rest if isinstance(v, dict)):
            text = action.get("FHcontent", "")
            if not text:
                continue
            require(action["cqr"] == stamp, "除权日与日线冲突")
            if hk:
                # Some notices state both the declared RMB amount and HKD equivalent.
                match = re.fullmatch(r"(?:中期|末期|特别)股?息(?:[0-9.]+人民币;相当于)?([0-9.]+)港元(?:;相当于[0-9.]+人民币)?;?", text)
                require(match, "港股分派或拆送股口径未知")
                amount = float(match[1])
            else:
                match = re.fullmatch(r"10派([0-9.]+)元(?:转([0-9.]+)股)?", text)
                require(match, "境内分派或拆送股口径未知")
                amount = float(match[1])/10
                if match[2]:
                    splits.append([stamp, (10 + float(match[2]))/10])
            if stamp >= WINDOW:
                dividends.append([stamp, amount])
    days = sorted(d for d in closes if d >= WINDOW)
    if not hk and set(days) != mainland_days():
        first = min(mainland_days() - set(days))
        records = source(cache, row, "suspension", SUSPEND, suspend_request(first), EM_REFERER)
        halt, = [item for item in records["result"]["data"] if item["SECURITY_CODE"] == code]
        row["suspension"].update(security=halt["SECUCODE"], start=halt["SUSPEND_START_TIME"],
                                 end=halt["SUSPEND_END_TIME"], days=sorted(mainland_days() - set(days)))
        check_halt(row, days)
    row.update(symbol=symbol, exchange=exchange, currency="HKD" if hk else "CNY",
               close=closes[AS_OF], date=AS_OF, sessions=len(days), session_dates=days,
               splits=[d for d, _ in splits], split_events=splits, dividends=dividends)


def component(cache, row, *, domestic=False):
    code = row["code"]
    security, symbol, exchange = issuer(code)
    hk = exchange == "HKG"
    params = dict(reportName=statement_table(code), columns="ALL",
                  filter=f'(SECURITY_CODE="{code}")' if hk else f'(SECUCODE="{security}")',
                  pageNumber=1, pageSize=15, sortColumns="REPORT_DATE", sortTypes=-1, source="F10", client="PC")
    records = source(cache, row, "financial", EM_BASE, params, EM_REFERER)["result"]["data"]
    if code == "00384":
        row["available_periods"] = [[r["REPORT_DATE"][:10], r["NOTICE_DATE"][:10]] for r in records[:4]]
    row["periods"] = []
    for period in periods(code):
        matches = [r for r in records if r["REPORT_DATE"][:10] == period]
        if len(matches) != 1 and code == "00384":
            row["period_error"] = f"{period} 财报缺失或冲突，无法对齐六月滚动盈利"
            break
        a, = matches
        row["periods"].append(dict(security=a["SECUCODE"], name=a["SECURITY_NAME_ABBR"], end=period,
                              published=a["NOTICE_DATE"][:10], currency=a["CURRENCY_ABBR" if hk else "CURRENCY"],
                              type=a["REPORT_TYPE"], diluted_eps=a["DILUTED_EPS" if hk else "EPSXS"]))
    if domestic:
        try:
            payload = source(cache, row, "market", KLINE, tencent_request(code), "https://gu.qq.com/")
        except DataUnavailable as exc:
            row["fallback"] = dict(original=KLINE, reason=str(exc)[:160], replacement=CHART+symbol)
        else:
            return tencent_events(cache, row, payload)
    chart = source(cache, row, "market", CHART+symbol, dict(range="2y", interval="1d", events="div,splits"),
                   "https://finance.yahoo.com/")["chart"]["result"][0]
    market_events(row, chart)


def market_events(row, chart):
    meta = chart["meta"]

    def day(ts):
        return datetime.fromtimestamp(ts, ZONE).date().isoformat()

    bars = [(day(t), v) for t, v in zip(chart["timestamp"], chart["indicators"]["quote"][0]["close"], strict=True)
            if v and v > 0 and "2025-10-01" <= day(t) <= AS_OF]
    close, = [v for d, v in bars if d == AS_OF]
    events = chart.get("events", {})
    if row["code"] in ("688256", "300502", "300857"):
        row["split_events"] = [[day(v["date"]), v["numerator"]/v["denominator"]]
                               for v in events.get("splits", {}).values() if day(v["date"]) >= "2025-01-01"]
    row.update(symbol=meta["symbol"], exchange=meta["exchangeName"], currency=meta["currency"],
               close=round(close, 3), date=AS_OF, sessions=len(set(d for d, _ in bars)),
               splits=[day(v["date"]) for v in events.get("splits", {}).values() if day(v["date"]) >= "2025-01-01"],
               dividends=[[day(v["date"]), v["amount"]] for v in events.get("dividends", {}).values()
                          if "2025-10-01" <= day(v["date"]) <= AS_OF])


def observe(cache, key):
    code, book = key[:6], register(key)
    e = dict(checked=datetime.now(ZONE).date().isoformat(), book=book, components=[], errors=[])
    try:
        notices = source(cache, e, "reports", NOTICES, dict(fundCode=code, pageIndex=1, pageSize=100, type=3))
        latest = notices["Data"][0]
        require(latest["ID"] == book["notice"] and latest["FUNDCODE"] == code
                and latest["PUBLISHDATEDesc"] == PUBLISHED and latest["TITLE"] == company(key).description+"2026年第3季度报告",
                "定期报告更新或基金冲突，暂停使用旧持仓")
        html = source(cache, e, "fees", FUND_F10_URL.format(code=code), html=True)
        fields = {t.get_text(strip=True): t.find_next_sibling("td").get_text(strip=True)
                  for t in BeautifulSoup(html, "html.parser").select("th") if t.find_next_sibling("td")}
        require(fields["基金全称"] == company(key).description and fields["基金代码"].startswith(code+"（主代码）")
                and fields["跟踪标的"] == FUNDS[key][1][2:]+"指数", "基金与跟踪标的冲突")
        require(fields["管理费率"] == "0.15%（每年）" and fields["托管费率"] == "0.05%（每年）", "费用口径变动")
        e.update(management=.0015, custody=.0005, notice=latest["ID"])
    except (DataUnavailable, ValueError, IndexError, KeyError, TypeError) as exc:
        e["errors"].append(f"基金披露无法核验，{exc}")
        return e
    for code, *_ in book["positions"]:
        row = dict(code=code)
        e["components"].append(row)
        try:
            component(cache, row, domestic=key in ("520550.SS", "588510.SS"))
        except (DataUnavailable, KeyError, ValueError, TypeError, IndexError, ArithmeticError) as exc:
            e["errors"].append(f"{code} 成分资料缺失或来源失败，{exc}")
    return e
