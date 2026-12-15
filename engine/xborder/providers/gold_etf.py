"""ICBC gold ETF. Exchange baskets are not portfolio inventories."""
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from ..cache import DataUnavailable
from ..models import Assumptions, Company, CompanyHistory, ReportBundle

KEY = "518660.SS"
NAV_ONLY = "不估值，仅净值参考"
NAV_STATUS = "not_valued"
NAME = "工银瑞信黄金交易型开放式证券投资基金"
SSE = "https://yunhq.sse.com.cn:32042/v1/sh1/dayk/518660"
SGE = "https://www.sge.com.cn/sjzx/quotation_daily_new"
TRACK = "https://www.sge.com.cn/cpfw/hjetf/1000000011"
NAV = "https://api.fund.eastmoney.com/f10/lsjz"
OFFICIAL = "https://www.icbcubs.com.cn/gyrx-file/json/getFundList/getFundList.json"
POLICY = "XBorder 黄金 ETF 2026-12-13 假设，金价 ±5%，持仓、份额和其余资产负债不变"
D = Decimal

# Reviewed issuer KPIs, published after each period. Never carry these weights forward.
HALF = dict(
    date="2026-06-30", published="2026-08-31", retrieved="2026-12-13", pages=[5, 13, 14, 29, 38],
    url="https://pdf.dfcfw.com/pdf/H2_AN202608301828742331_1.pdf",
    sha256="be99f64532aa629cb10aff8abbf548b7d1819cbc3d2969f282294d737a72d892",
    symbol=KEY, contract="Au99.99", unit="g", currency="CNY", shares=929852668,
    grams=8820610, gold_value=7753580808.30, cash=11457460.90, settlement=33800519.90,
    collateral=6992479.04, receivable=1661415.42, assets=7807492683.56,
    liabilities=1635383.35, management_due=1037435.08, custody_due=345811.73, other_due=252136.54,
    management_rate=.0015, custody_rate=.0005, fees_in_liabilities=True, nav=8.3947,
    net_assets=7805857300.21, shares_date="2026-06-30", balance_date="2026-06-30",
)
Q3 = dict(
    date="2026-09-30", published="2026-10-27", retrieved="2026-12-13", pages=[2, 3, 8, 9],
    url="https://pdf.dfcfw.com/pdf/H2_AN202610261830937401_1.pdf",
    sha256="dbf54888a85d2ffc485ab5e19590fcda4c22c4d776f66401e23d04ed8e65a616",
    shares=1039052668, grams=9862580, gold_value=8948516085.60, cash_and_settlement=41255340.08,
    other_assets=8653001.42, assets=8998424427.10, net_assets=8996829087.33, nav=8.6587,
    limitation="仅披露组合与净资产，未分列应付费用，不能反推负债后再验证净值",
)


# Register independently disclosed, complete books by their observation date only.
PORTFOLIOS = {HALF["date"]: HALF}


def require(condition, reason):
    if not condition:
        raise DataUnavailable(reason)


def amount(row, key, positive=False):
    x = row.get(key)
    require(type(x) in (float, int) and D(str(x)).is_finite() and (x > 0 if positive else x >= 0),
            f"{key} 缺失或金额、数量无效")
    return D(str(x))


def company():
    return Company(key=KEY, yahoo=KEY, eastmoney="518660.SH", name="黄金ETF工银", name_en="ICBC Gold ETF",
                   market="A", exchange="SSE", sector="fund", subsector="gold_etf", instrument_type="etf",
                   financial_currency="CNY", price_currency="CNY", fiscal_year_end="12-31",
                   description=NAME + "，跟踪上金所 Au99.99 收盘价，人民币/份")


def read(cache, url, params=None, *, html=False):
    get = cache.get_text if html else cache.get_json
    ref = "https://www.sse.com.cn/" if url == SSE else "https://fundf10.eastmoney.com/" if url == NAV else SGE
    if url == OFFICIAL:
        ref = "https://www.icbcubs.com.cn/"
    r = get(url, params=params, headers={"Referer": ref})
    require(r.status == 200 and r.url == url and not r.stale and not r.refresh_failed and r.sha256 and r.retrieved_at, f"来源失败或缓存过期，拒用 {url}")
    data = r.payload
    if html:
        rows = BeautifulSoup(data, "html.parser").select("tr")
        data = [[cell.get_text(strip=True) for cell in row.select("td,th")] for row in rows]
    return data, dict(url=url, params=params, retrieved=r.retrieved_at, sha256=r.sha256)


def history(c, cache):
    body, _ = read(cache, SSE, dict(select="date,close", begin=-2, end=-1))
    require(body["code"] == "518660", "上交所行情证券代码冲突")
    (stamp, close), = body["kline"]
    day = datetime.strptime(str(stamp), "%Y%m%d").date()
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    require(0 <= (now.date() - day).days <= 4 and (day < now.date() or now.hour >= 15)
            and day.weekday() < 5 and amount(dict(price=close), "price", True), "上交所收盘日期或价格无效")
    return CompanyHistory(company=c, years=[], market={}, current_price=close, current_price_date=day,
                          current_price_fin=close, fx_current=1,
                          source_notes={"price": f"上交所 {day} 518660 收盘，人民币/份，仅用于折溢价"})


def observe(cache, target, e):
    rows, e["identity"] = read(cache, TRACK, html=True)
    matches = [r for r in rows if "518660" in r]
    require(len(matches) == 1 and NAME in matches[0] and matches[0][-1].replace(" ", "") == "Au99.99合约收盘价",
            "上金所基金身份或跟踪合约冲突")
    day = e["date"]
    prices, e["quote_source"] = read(cache, SSE, dict(select="date,close", begin=-2, end=-1))
    require(prices["code"] == "518660" and prices["kline"] == [[int(day.replace("-", "")), target.current_price]],
            "上交所报价与基金时点冲突")
    e["price"] = target.current_price
    if day not in PORTFOLIOS:
        body, e["nav_source"] = read(cache, OFFICIAL)
        require(body["code"] == "0000", "工银瑞信官方净值请求失败")
        fund, = [r for r in body["data"] if r["fundCode"] == "518660"]
        nav = fund["fundNetValueFormalVO"]
        e["official"] = dict(code=fund["fundCode"], name=fund["fundName"], currency=fund["moneyType"],
                             date=nav["navDate"], field="unitNetValue", value=float(nav["unitNetValue"]))
    else:
        historical_nav(cache, e, day)
    observe_metal(cache, e, day)


def historical_nav(cache, e, day):
    body, e["nav_source"] = read(cache, NAV, dict(fundCode="518660", pageIndex=1, pageSize=5))
    navs = body["Data"]["LSJZList"]
    require(len(navs) >= 2 and navs[0]["FSRQ"] == day and all(v["NAVTYPE"] == "1" for v in navs)
            and all(a["FSRQ"] > b["FSRQ"] for a, b in zip(navs, navs[1:])), "单位净值日期或序列冲突")
    e["nav_history"] = {v["FSRQ"]: v["DWJZ"] for v in navs}


def observe_metal(cache, e, day):
    rows, e["gold_source"] = read(cache, SGE, dict(start_date=day, end_date=day), html=True)
    require(rows[0][:6] == ["日期", "合约", "开盘价", "最高价", "最低价", "收盘价"], "上金所行情列冲突")
    hits = [r for r in rows if r[:2] == [day, "Au99.99"]]
    require(len(hits) == 1, "当日 Au99.99 收盘缺失或不唯一")
    e["gold"] = dict(date=day, contract="Au99.99", unit="CNY/g", close=float(hits[0][5]))


def premium(price, nav):
    require(price > 0 and nav > 0, "价格及净值必须为正")
    return float(price / nav - 1)


def scenarios(book, gold, day, price, disclosed):
    """Value dated physical assets first, then reconcile to the published NAV."""
    require(book.get("symbol") == KEY and book.get("unit") == "g" and book.get("currency") == "CNY"
            and book.get("contract") == gold.get("contract") == "Au99.99" and gold.get("unit") == "CNY/g",
            "基金、合约或克与份单位冲突")
    require(day == book.get("date") == book.get("balance_date") == book.get("shares_date") == gold.get("date"),
            "金价、持仓、资产负债与份额日期不一致")
    require(book.get("url") and book.get("sha256") and book.get("retrieved") and book.get("published"),
            "缺少同日资产负债证据来源")
    grams, shares = amount(book, "grams", True), amount(book, "shares", True)
    require(shares == int(shares), "基金份额单位冲突")
    metal = grams * amount(gold, "close", True)
    require(metal == amount(book, "gold_value", True), "金价、持仓克数与披露公允价值冲突")
    other = sum(amount(book, k) for k in ("cash", "settlement", "collateral", "receivable"))
    require(metal + other == amount(book, "assets", True), "总资产与黄金、现金及其他资产不符")
    debt = amount(book, "liabilities")
    require(book.get("fees_in_liabilities") is True and amount(book, "management_rate", True) < 1
            and amount(book, "custody_rate", True) < 1
            and debt == sum(amount(book, k) for k in ("management_due", "custody_due", "other_due")),
            "费用计提缺失或与负债合计不符")
    net = metal + other - debt
    require(net > 0 and net == amount(book, "net_assets", True), "净资产非正或与披露冲突")
    require((net / shares).quantize(D(".0001"), rounding=ROUND_HALF_UP) == disclosed == amount(book, "nav", True),
            "独立复算与披露单位净值不符")
    out = {}
    for key, shock in (("low", "-0.05"), ("base", "0"), ("high", "0.05")):
        mark = amount(gold, "close", True) * (1 + D(shock))
        value = (grams * mark + other - debt) / shares
        out[key] = dict(gold_cny_g=float(mark), nav_cny=float(value), premium=premium(price, value))
    return out


def evaluate(t, e):
    c = t.company
    require(c.key == c.yahoo == KEY and c.exchange == "SSE" and c.market == "A" and c.is_etf
            and c.price_currency == c.financial_currency == "CNY" and t.fx_current == 1, "基金身份或人民币单位冲突")
    day = str(t.current_price_date)
    require(e.get("attempted_on") and e["attempted_on"] >= day, "报价超前或缺核验日期")
    require(day == e.get("date") and t.current_price == t.current_price_fin == e.get("price"),
            "行情时点或价格不一致")
    for field, url in [("identity", TRACK), ("quote_source", SSE), ("nav_source", NAV), ("gold_source", SGE)]:
        source = e.get(field, {})
        require(source.get("url") == url and source.get("sha256") and source.get("retrieved"),
                f"{field} 来源缺失或复用了行情")
    require(e["gold_source"]["params"] == dict(start_date=day, end_date=day)
            and e["gold"]["unit"] == "CNY/g" and e["gold"]["contract"] == "Au99.99",
            "金价日期、合约或单位不符")
    require(e["nav_source"]["params"]["fundCode"] == "518660" and len(e["nav_history"]) >= 2
            and max(e["nav_history"]) == day and all(D(v).is_finite() and D(v)>0 for v in e["nav_history"].values()),
            "单位净值的基金代码或历史未核实")
    nav = D(e["nav_history"][day])
    price = amount(e, "price", True)
    require(nav.is_finite() and nav > 0 and e["gold"]["date"] == day and amount(e["gold"], "close", True),
            "净值或金价时点无效")
    comparison = dict(disclosed_nav=float(nav), premium=premium(price, nav))
    book = e.get("portfolio")
    if not book:
        return comparison, {}, "缺同日黄金持仓、份额及含应付费用的资产负债明细，暂停独立估值"
    values = scenarios(book, e["gold"], day, price, nav)
    require(book == PORTFOLIOS.get(day), "资产负债明细未通过该日原始披露核验")
    return comparison, values, None


def checked(bundle):
    """Rebuild derived fields from evidence on every serialization, including after a rejection."""
    from ..fund_coverage import coverage
    e = deepcopy((bundle.quality.get("evidence") or {}).get("inputs") or {})
    t = bundle.target
    if str(t.current_price_date) not in PORTFOLIOS or bundle.quality.get("reference"):
        from ..etf_reference import checked as reference_checked
        return reference_checked(bundle)
    comparison, values = {}, {}
    error = e.get("failure")
    if not error:
        try:
            comparison, values, error = evaluate(t, e)
        except (DataUnavailable, KeyError, TypeError, ValueError, ArithmeticError, IndexError, AttributeError) as exc:
            error = f"暂停黄金资产估值，{exc}"
    basis = "unavailable" if error else "commodity_nav"
    text = f"工银黄金 ETF 518660，上交所 {t.current_price_date} 收盘 {t.current_price} 元/份"
    if comparison:
        text += (f"，上金所 Au99.99 收盘 {e['gold']['close']} 元/克，天天基金披露单位净值 "
                 f"{comparison['disclosed_nav']:.4f} 元，市价相对披露净值折溢价 {comparison['premium']:+.4%}")
    evidence = dict(summary=text, inputs=e, comparison=comparison, policy=POLICY, unit="CNY/份",
                    price_time="Asia/Shanghai 15:00", gold_time="Asia/Shanghai 15:30", max_quote_days=4,
                    physical_unit="Au99.99 合约克，成色不低于 99.99%，不再乘纯度",
                    unit_source="https://www.sge.com.cn/h5_cpfw/xhsph_xq?cplx=7&parent_cplx=0&pro_id=793730879941324800",
                    reject_if=["身份或单位冲突", "金价、份额与持仓错期", "费用不明", "净资产无法勾稽",
                               "披露净值缺失或来源冲突", "来源失败或过期"])
    q = coverage(None if error else basis, [error] if error else [], evidence, True)
    q["valuation_status"] = NAV_STATUS
    if not error:
        evidence["grams_per_share"] = e["portfolio"]["grams"] / e["portfolio"]["shares"]
        q["reason"] = NAV_ONLY + "。同日实物持仓与净资产已独立复算，并与披露净值一致"
    return ReportBundle(target=t, peers=[], assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
                        valuations={}, selection_notes=[], generated_at=bundle.generated_at, forecast_years=bundle.forecast_years, hurdles=bundle.hurdles,
                        data_notes=[text], risks=["金价敏感性不预测长期金价"], model_failure=[error] if error else [],
                        industry={"profile": "etf", "profile_label": "黄金 ETF 每份资产价值"},
                        driver_model=dict(profile="etf", status="unavailable" if error else "ok", reason=q["reason"]),
                        quality=q, valuation_basis=basis, cache_manifest=bundle.cache_manifest,
                        etf_metrics={"error": error} if error else dict(fund_code="518660", scenarios=values))


def build(target, cache, settings):
    day = str(target.current_price_date)
    inputs = dict(date=day, attempted_on=date.today().isoformat(), history=deepcopy([HALF, Q3]),
                  portfolio=PORTFOLIOS.get(day))
    try:
        observe(cache, target, inputs)
    except (DataUnavailable, KeyError, ValueError, IndexError, TypeError) as exc:
        inputs["failure"] = f"黄金 ETF 来源失败或无法核实，暂停估值。{exc}"
    seed = ReportBundle(target=target, peers=[], assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
                        valuations={}, selection_notes=[], generated_at=date.today(), data_notes=[], risks=[],
                        forecast_years=settings.forecast_years, hurdles=settings.hurdles,
                        model_failure=[], quality={"reference": day not in PORTFOLIOS, "evidence": {"inputs": inputs}}, cache_manifest=cache.manifest())
    return checked(seed)


def report(bundle):
    from ..fund_coverage import coverage_text
    b = checked(bundle)
    if "reference" in b.quality:
        from ..etf_reference import report as reference_report
        return reference_report(b)
    evidence = b.quality["evidence"]
    e = evidence["inputs"]
    lines = [f"# 黄金ETF工银（518660）｜{NAV_ONLY}（历史复核）", "", coverage_text(b.quality), "",
             "按黄金克数乘 Au99.99 收盘价，加现金及其余资产，扣负债后除以总份额。"
             "管理费与托管费按日计提，已计入负债的不再扣除。无股息折现、企业内在价值或长期金价预测。",
             "上交所 15:00 与上金所 15:30 收盘，仅作同一交易日收市后比较。折溢价为市价除以每份净值减一，负值表示折价。", ""]
    if b.model_failure:
        lines += ["**未出独立 NAV 区间。** 申赎篮子克数不代表实际持仓，预估现金不能替代当日净负债。"
                  "披露净值仅供对照，不用市价或旧持仓补算。"]
    else:
        a = e["portfolio"]
        lines += [POLICY, f"管理费 {a['management_rate']:.2%}、托管费 {a['custody_rate']:.2%}（年费率）。",
                  f"持有 {a['grams']:,} 克，共 {a['shares']:,} 份，每份 {a['grams']/a['shares']:.9f} 克。"
                  f"现金 {a['cash']:,.2f} 元，负债 {a['liabilities']:,.2f} 元。",
                  "", "| 金价情景 | 元/克 | NAV 元/份 | 折溢价 |", "|---|---:|---:|---:|"]
        for k, label in (("low", "低"), ("base", "基准"), ("high", "高")):
            v = b.etf_metrics["scenarios"][k]
            lines.append(f"| {label} | {v['gold_cny_g']:.4f} | {v['nav_cny']:.4f} | {v['premium']:+.4%} |")
    lines += ["", "## 证据与时点", ""]
    for key, label in (("identity", "跟踪关系"), ("quote_source", "上交所行情"),
                       ("gold_source", "上金所行情"), ("nav_source", "单位净值历史")):
        if key in e:
            r = e[key]
            if not isinstance(r, dict) or not r.get("url") or not r.get("retrieved"):
                lines.append(f"- {label}来源或抓取日未核实")
                continue
            url = r["url"] + ("?" + urlencode(r["params"]) if r.get("params") else "")
            lines.append(f"- [{label}]({url})，抓取 {r['retrieved']}")
    for h in e.get("history", []):
        if h not in (HALF, Q3):
            lines.append("- 历史持仓来源或字段冲突，不展示该条记录。")
            continue
        lines.append(f"- [工银瑞信 {h['date']}]({h['url']})，持金 {h['grams']:,} 克，{h['shares']:,} 份，"
                     f"单位净值 {h['nav']:.4f} 元。仅用于该期核验。")
    return "\n".join(lines)
