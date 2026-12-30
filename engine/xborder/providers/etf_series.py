"""Exact benchmark namespaces, dated yield and cross-border per-unit conversions."""
import hashlib
import re
from datetime import date, datetime
from math import isfinite
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

from ..cache import DataUnavailable
from . import overseas_etf as foreign
from .etf import GROUP_LIST_URL, INDEX_DATA_URL, MIN_HISTORY_YEARS, MIN_TRADING_DAYS, yield_matches, yield_note

SAFE = "https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do"
SERIES = {
    "515180.SS": ("中证红利指数", "000922", "000922.CSI", "中证红利", "CNY", 9, 2,
                  "https://www.sse.com.cn/assortment/fund/list/etfinfo/basic/index.shtml?FUNDID=515180",
                  "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/932021_Index_Methodology_cn.pdf"),
    "520550.SS": ("恒生港股通红利低波动指数", "HSHYLV", "HSHYLV.HI", "恒生港股通高股息低波动", "HKD", 7, 2,
                  "https://www.cmfchina.com/web/fundDetail/520550/index.html",
                  "https://www.hsi.com.hk/content/dam/wpb/hsil/index/methodologies/zh_hk/hshylv/IM_hshylv.pdf"),
    "159655.SZ": ("标准普尔500指数", "SPX", "SPX.GI", "标普500", "USD", 5, 1,
                  "https://www.chinaamc.com/fund/159655/index.shtml",
                  "https://www.spglobal.com/spdji/en/indices/equity/sp-500/"),
}
SERIES["VOO"] = ("S&P 500", "SPX", "SPX.GI", "标普500", "USD", 5, 1, foreign.VOO,
                 "https://www.spglobal.com/spdji/en/indices/equity/sp-500/")
SERIES["G3B.SI"] = ("Straits Times Index", "STI", "^STI", "STI Index", "SGD", None, None, foreign.G3B, foreign.STI)
HEADERS = {"User-Agent": "Mozilla/5.0"}


def require(condition, reason):
    if not condition:
        raise DataUnavailable(reason)


def receipt(symbol):
    name, code, request, label, currency, category, page, fund, index = SERIES[symbol]
    e = dict(symbol=symbol, index_name=name, index_code=code, request_code=request, vendor_name=label,
                index_currency=currency, unit="CNY/份", index_type="price_return", reviewed="2026-12-13",
                fund_url=fund, index_url=index, history_url=INDEX_DATA_URL, yield_url=GROUP_LIST_URL,
                category=category, page=page, attempted_on=date.today().isoformat(), years=[], sample_days=[])
    if symbol in foreign.FUNDS:
        e.update(listing=foreign.FUNDS[symbol].copy(), unit=currency + "/份")
        if code == "STI":
            e.update(history_url=foreign.CHART.format(symbol="^STI"), yield_url=None)
    return e


def check_profile(profile, e):
    name = profile.get("INDEXNAME") or profile.get("TRACKINDEXNAME")
    allowed = {e["index_name"]}
    if e["index_code"] == "SPX":
        allowed.add("标普500指数")
    e.update(profile_code=profile.get("FCODE"), profile_name=name, profile_index=profile.get("INDEXCODE"),
             profile_fallback=profile.get("profile_fallback"))
    require(profile.get("FCODE") == e["symbol"][:6] and name in allowed
            and all(not profile.get(k) or profile[k] in allowed for k in ("INDEXNAME", "TRACKINDEXNAME"))
            and (not profile.get("INDEXCODE") or profile["INDEXCODE"] in (e["index_code"], e["request_code"])),
            "基金代码、跟踪名称或指数代码冲突，拒绝相似名称匹配")
    expected = "指数型-海外股票" if e["index_code"] == "SPX" else "指数型-股票"
    require(profile.get("FTYPE") == expected, "基金类型冲突")
    e["profile_verified"] = True


def _yield_group(e, category):
    response = requests.post(GROUP_LIST_URL, headers=HEADERS, timeout=20, json=dict(
        category=category, p=e["page"], types=2, field="", order_by="", type="h5", version="2.5.9",
        authtoken="", ss="", act_time=int(datetime.now().timestamp() * 1000)))
    response.raise_for_status()
    data = response.json()["data"]
    matches = [row for row in data["list"] if row.get("gu_code") == e["request_code"]]
    if not matches:
        return None
    require(len(matches) == 1 and matches[0]["gu_name"] == e["vendor_name"], "股息率序列身份缺失或冲突")
    return dict(category=category, list_pe=matches[0].get("gu_pe"), list_pb=matches[0].get("gu_pb"),
                yield_date=data["update_time"], raw_yield=matches[0]["gu_xilv"],
                yield_sha256=hashlib.sha256(response.content).hexdigest())


def yield_observation(e):
    hit = _yield_group(e, e["category"])
    if not hit and e["request_code"] == "SPX.GI":
        # The publisher also lists the same price index in its cross-market groups.
        hits = [row for group in (6, 8) if (row := _yield_group(e, group))]
        require(len({(h["yield_date"], h["raw_yield"], h["list_pe"], h["list_pb"]) for h in hits}) == 1,
                "标普500股息率缺失、日期或数值冲突")
        hit = hits[0]
        e.update(yield_groups=hits, original_category=e["category"])
    require(hit, "股息率序列身份缺失或冲突")
    e.update(hit)
    raw = hit["raw_yield"]
    e["raw_yield"] = raw
    if not re.fullmatch(r"\d+(?:\.\d+)?%", str(raw)):
        return None
    return float(raw[:-1]) / 100


def page(url, encoding, e, key):
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    e[key + "_sha256"] = hashlib.sha256(r.content).hexdigest()
    return BeautifulSoup(r.content.decode(encoding, errors="replace"), "html.parser")


def fx_rates(soup, currency, dates):
    text = [" ".join(row.stripped_strings).split() for row in soup.select("tr")]
    headers = [row for row in text if row[:2] == ["日期", "美元"]]
    require(len(headers) == 1, "外汇局中间价表头冲突")
    col = headers[0].index({"USD": "美元", "HKD": "港元"}[currency])
    rates = {}
    for day in dates:
        hits = [row[col] for row in text if row and row[0] == day]
        require(len(hits) == 1, f"外汇局 {day} {currency} 中间价缺失或冲突")
        rates[day] = float(hits[0]) / 100  # SAFE direct quotation per 100 foreign units
        require(0 < rates[day] < 100, "中间价无效")
    return rates


def convert(e, rows):
    usd = e["index_currency"] == "USD"
    soup = page(e["fund_url"], "gbk" if usd else "utf8", e, "nav")
    require(("华夏标普500ETF(QDII)" if usd else "招商恒生港股通红利低波动") in soup.get_text()
            and e["symbol"][:6] in soup.get_text(), "基金管理人净值身份不符")
    matches = [m.groups() for item in soup.select(".item") if (m := re.fullmatch(
        r"(\d+\.\d+)\s*(?:单位)?净值\s*[（(](\d{4}-\d\d-\d\d)[）)]", item.get_text(strip=True)))]
    require(len(matches) == 1, "未取得唯一的管理人每份人民币净值和日期")
    amount, nav_day = matches[0]
    end = e["observed"]
    ref = [r for r in rows[-2:] if r["date"].isoformat() == nav_day]
    require(len(ref) == 1 and float(amount) > 0, "净值日与最近两个指数交易日不匹配")
    e.update(nav=float(amount), nav_date=nav_day, nav_close=ref[0]["close"], fx_url=SAFE,
             fx_currency=e["index_currency"], fx_quote="CNY per 100 foreign units",
             fx_definition="https://www.safe.gov.cn/safe/rmbhlzjj/index.html",
             calendar=[r["date"].isoformat() for r in rows[-2:]])
    rates = fx_rates(page(SAFE, "utf8", e, "fx"), e["index_currency"], {nav_day, end})
    units = e["nav"] / rates[nav_day] / e["nav_close"]
    e.update(fx_cny_per_unit=rates, index_units=units, anchor=units * e["close"] * rates[end],
             policy="XBorder R4 2026-12-13 每份指数敞口假设", assumption=True)
    require(isfinite(e["anchor"]) and e["anchor"] > 0, "每份折算无效")


def fetch(provider, company, profile, e):
    overseas = company.key in foreign.FUNDS
    if overseas:
        require(company.key != "G3B.SI", "G3B.SI 只走 STI 分派参考估值，禁止套用七年盈利模型")
        foreign.inputs(provider.cache, company, e)
        profile = dict(FCODE=company.key, FTYPE="ETF")
    else:
        check_profile(profile, e)
    require(not provider.cache.offline, "离线无已核指数日线与分派数据")
    rows = provider._index_history(e["index_code"], trace=e)
    dy = yield_observation(e)
    groups = {}
    for row in rows:
        if row["date"].year < rows[-1]["date"].year and row["pb"]:
            groups.setdefault(row["date"].year, set()).add(row["date"])
    years = sorted(groups)[-MIN_HISTORY_YEARS:]
    e.update(years=years, sample_days=[len(groups[y]) for y in years], dividend_yield=dy)
    require(rows, f"{e['request_code']} 缺合格 PE/PB 历史，指数股息率{'不可用' if not dy else '仅单点'}，拒绝替换指数")
    current = rows[-1]
    e.update(observed=current["date"].isoformat(), close=current["close"],
             captured_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat())
    e.update(history_pe=current["pe"], history_pb=current["pb"])
    require(e["last_date"] == e["observed"] and yield_matches(e, e["observed"], e["attempted_on"]), "指数最新 PE、收盘与股息率日期不一致")
    require(dy and 0 < dy < .30 and dy * current["pe"] <= 1, "股息率或派息率无效")
    year = current["date"].year
    require(years == list(range(year - MIN_HISTORY_YEARS, year)) and min(e["sample_days"]) >= MIN_TRADING_DAYS
            and current["pb"], "七个合格年度或当前 PB 不足，拒绝缩短历史")
    if overseas:
        e["cash"] = foreign.cash(e)
    else:
        if e["index_currency"] != "CNY":
            convert(e, rows)
        e["split_url"] = f"https://fundf10.eastmoney.com/fhsp_{company.key[:6]}.html"
        page_data = page(e["split_url"], "utf8", e, "split")
        tables = [t for t in page_data.select("table") if "拆分折算日" in t.get_text()]
        require(page_data.title and company.key[:6] in page_data.title.get_text() and len(tables) == 1
                and "暂无拆分信息" in tables[0].get_text() and len(tables[0].select("tr")) == 2,
                "拆分记录未核清，暂停每份换算与估值")
        e["splits"] = []
    m = provider._metrics(company, profile, e["index_code"], e["index_name"], rows, dy, splits=e["splits"])
    require(m["years"] == years, "年度选择冲突")
    e["status"] = "verified"
    e["basis"] = "index_exposure" if "anchor" in e else "quoted_unit"
    e["fund_close_zone"] = "Asia/Shanghai"
    e["index_close_zone"] = {"USD": "America/New_York", "HKD": "Asia/Hong_Kong", "CNY": "Asia/Shanghai"}[e["index_currency"]]
    if overseas:
        e.update(fund_close_zone=e["listing"]["zone"], basis="net_distribution")
    e["scope"] = "每份盈利、分配代理及低中高三档门槛价"
    m["series"] = e
    return m


def match_closes(e, quote_day):
    if e["observed"] == str(quote_day):
        return True
    if e["symbol"] != "159655.SZ" or not e.get("captured_at"):
        return False
    from ..ah_quotes import session_cutoff, closed_session, exchange_calendar
    import pandas as pd
    instant = datetime.fromisoformat(e["captured_at"])
    local, _ = session_cutoff("A", instant)
    us, _ = exchange_calendar("XNYS", instant.astimezone(ZoneInfo("America/New_York")).year)
    label, _ = closed_session(us.schedule, pd.Timestamp(instant.astimezone(ZoneInfo("America/New_York")).date()),
                              pd.Timestamp(instant).tz_convert("UTC"))
    return local == quote_day and e["observed"] == str(label.date())


def validate(t, m):
    """Stop before DCF, including when a caller supplies old or inconsistent metrics."""
    e = m.get("series") or {}
    expected = receipt(t.company.key)
    require(all(e.get(k) == expected[k] for k in ("symbol", "index_code", "index_name", "request_code",
            "index_currency", "unit", "index_type", "vendor_name", "history_url", "yield_url"))
            and e.get("profile_verified") and m.get("index_code") == e["index_code"]
            and m.get("index_name") == e["index_name"] and m.get("fund_code") == t.company.key[:6],
            "跟踪指数或数据商命名空间未经核验，旧价格停用")
    overseas = t.company.key in foreign.FUNDS
    if overseas:
        foreign.validate(t, m, e)
    else:
        require(t.company.yahoo == e["symbol"] and t.company.exchange == ("SZSE" if e["symbol"].endswith(".SZ") else "SSE")
            and e.get("split_sha256") and e.get("splits") == m.get("splits") == [], "证券身份或拆分记录冲突")
        require(t.company.price_currency == t.company.financial_currency == "CNY" and t.fx_current == 1
            and t.current_price and t.current_price > 0, "基金报价或人民币每份单位冲突")
    day = m.get("as_of")
    require(day and day == e.get("observed") == e.get("last_date") and yield_matches(e, day, str(t.current_price_date))
            and day <= e["attempted_on"] and match_closes(e, t.current_price_date), "基金报价、指数或股息率时点冲突")
    from ..fund_coverage import annual_ok
    annual = m.get("annual") or []
    require(len(annual) == MIN_HISTORY_YEARS and all(annual_ok(r) for r in annual)
            and [r["year"] for r in annual] == e["years"] == m["years"], "七年样本或盈利口径冲突")
    require(e.get("history_sha256") and e.get("yield_sha256") and e.get("status") == "verified"
            and m.get("pe") and m["pe"] > 0 and m.get("payout") and 0 < m["payout"] <= 1
            and m.get("dividend_yield") == round(e["dividend_yield"], 6)
            and all(all(isinstance(m["scenarios"][key].get(k), (int, float))
                        and isfinite(m["scenarios"][key][k]) for k in ("eps_growth", "terminal_growth", "roe"))
                    for key in ("low", "base", "high")), "分派或三档增长依据不足，拒绝默认值")
    if e["index_currency"] == "CNY" or overseas:
        return t.current_price
    zone = "America/New_York" if e["index_currency"] == "USD" else "Asia/Hong_Kong"
    closed = datetime.fromisoformat(day + "T16:00:00").replace(tzinfo=ZoneInfo(zone))
    require(datetime.now(ZoneInfo(zone)) >= closed, "境外指数尚未收盘")
    fx, nav_day = e["fx_cny_per_unit"], e["nav_date"]
    require(nav_day in e["calendar"] and e["calendar"][-1] == day and nav_day <= day
            and e["fx_currency"] == e["index_currency"] and e["fx_url"] == SAFE and e["fx_sha256"] and e["nav_sha256"]
            and all(isfinite(fx[d]) and fx[d] > 0 for d in [nav_day, day]),
            "汇率来源、日期或数值冲突")
    anchor = e["nav"] / fx[nav_day] / e["nav_close"] * e["close"] * fx[day]
    require(0 < anchor == e["anchor"] and isfinite(anchor), "每份指数敞口无法复算")
    return anchor


def series_summary(e):
    if e.get("symbol") in foreign.FUNDS:
        return foreign.summary(e)
    label = e.get("raw_yield") if e.get("dividend_yield") else "缺失"
    text = (f"{e['index_name']} {e['index_code']}（{e['index_currency']} 价格指数），"
            f"韭圈儿 {e['request_code']}，取证 {e['attempted_on']}，指数观察 {e.get('observed') or '缺失'}，"
            f"股息率 {label}（列表 {e.get('yield_date') or '未知'}），"
            f"年度 {e['years']}，有效日 {e['sample_days']}")
    if e.get("status") == "verified" and e.get("yield_date") != e.get("observed"):
        text += yield_note(e, e["observed"])
    if e.get("yield_groups"):
        text += (f"；原列表 {e['original_category']} 未列该指数，按相同代码和名称在列表 {e['category']} "
                 f"核对 {e['yield_date']} 股息率，影响分派和三档估值")
    if e.get("splits") == []:
        text += "；东方财富 F10 未列拆分"
    if e.get("profile_fallback"):
        f = e["profile_fallback"]
        text += f"；{f['reason']}，改用东方财富 F10（{f['retrieved']}）识别指数，影响估值与评级"
    if e.get("anchor") and e.get("status") == "verified":
        nav, day, fx = e["nav_date"], e["observed"], e["fx_cny_per_unit"]
        text += (f"；{e['policy']}。以 {nav} 管理人净值 {e['nav']} 元/份 ÷ 当日外汇局中间价 "
                 f"{fx[nav]:.6f} ÷ 指数收盘 {e['nav_close']} 估算每份敞口 {e['index_units']:.10g}，"
                 f"按 {day} 收盘 {e['close']} 和中间价 {fx[day]:.6f} 折算为 {e['anchor']:.6f} 元/份。"
                 "假设净值全部跟踪指数、期间敞口不变，未单独扣减跟踪偏差与费用。境外收盘晚于境内，"
                 "仅供收盘后研究，境内报价只作比较，不代表当时可知或可成交")
    if e["index_code"] == "SPX":
        text += "；SPX 为美元价格指数，现行 TEK 六位数字指数代码契约不支持该估值导出"
    if e["index_code"] == "HSHYLV":
        text += "；已排除上证红利 000015，旧三档全部停用"
    return text


def checked_bundle(bundle):
    """Never expose a previously computed price after a benchmark is rejected."""
    if bundle.target.company.key == "G3B.SI":
        from ..etf_reference import checked
        return checked(bundle)
    from .etf_holdings import uses_holdings
    if uses_holdings(bundle.target.company):
        from ..etf_lookthrough import checked
        return checked(bundle)
    if bundle.target.company.key == "518660.SS":
        from .gold_etf import checked
        return checked(bundle)
    from copy import copy
    from ..fund_coverage import etf_coverage
    q = etf_coverage(bundle)
    if bundle.target.company.key in SERIES and q["grade"] != "B":
        from ..models import Assumptions
        bundle = copy(bundle)
        bundle.target = copy(bundle.target)
        notes = dict(bundle.target.source_notes)
        notes["price"] = notes.get("price", "").replace("当前价用于估值", "已暂停估值，报价仅留作观察")
        bundle.target.source_notes = notes
        bundle.valuation_basis = "unavailable"
        bundle.valuations, bundle.workbench = {}, {}
        bundle.sensitivity, bundle.heatmap, bundle.cross_check = [], {}, {}
        bundle.assumptions = Assumptions(sector="fund", base={}, low={}, high={})
        bundle.model_failure = [q["reason"]]
        if "error" not in (bundle.etf_metrics or {}):
            bundle.etf_metrics = {"error": q["reason"]}
            bundle.data_notes, bundle.risks = [q["reason"]], []
            bundle.driver_model = dict(profile="etf", profile_label="ETF 指数基金", status="unavailable",
                                       reason=q["reason"], scenarios={})
    bundle.quality = q
    return bundle
