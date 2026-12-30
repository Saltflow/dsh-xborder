"""Evidence gates for fund reports. They never modify prices or export projections."""
from datetime import date
from math import isclose, isfinite

from .providers.etf import yield_matches, yield_note, EtfProvider, MIN_HISTORY_YEARS, MIN_TRADING_DAYS, INDEX_DATA_URL, GROUP_LIST_URL

# Observations from exchange notices and index publishers, not model/grade assignments.
REVIEWED = "2026-12-13"
SSE = "https://www.sse.com.cn/disclosure/fund/announcement/c/new/"
CSI = "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/"
TRACKING = {
    "510880.SS": ("上证红利指数", "000015", SSE + "2026-12-09/510880_20261209_XNRR.pdf", CSI + "000015_Index_Methodology_cn.pdf"),
    "512810.SS": ("中证军工指数", "399967", SSE + "2025-12-19/512810_20251219_1VNT.pdf", CSI + "20231208175428-399967_Index_Methodology_cn.pdf"),
    "510300.SS": ("沪深300指数", "000300", SSE + "2026-11-24/510300_20261124_2XJH.pdf", CSI + "000300_Index_Methodology_cn.pdf"),
    "510500.SS": ("中证500指数", "000905", SSE + "2026-03-20/512400_20260320_AS8X.pdf", CSI + "000905factsheet.pdf"),
    "520550.SS": ("恒生港股通红利低波动指数", "HSHYLV", "https://www.sse.com.cn/disclosure/fund/etflist/detail.shtml?fundid=520550",
                  "https://www.hsi.com.hk/zh-cn/indexes/all-indexes/index-details/?seriesCode=hshylv"),
}


def number(x):
    return type(x) in (int, float) and isfinite(x)


def positive(x):
    return number(x) and x > 0


def coverage(route, missing, evidence, available, *, paths=None):
    grade = ("C" if missing else "B") if available else None
    reason = "；".join(missing) or "模型适配、关键证据充分，已形成有效门槛价"
    return dict(grade=grade, status={None: "unavailable", "C": "limited", "B": "qualified"}[grade],
                reason=reason, missing=missing, selected_route=route, evidence=evidence,
                exception=False, paths=paths or {})


def coverage_text(q):
    label = q["grade"] or "未评级"
    return (f"**覆盖评级 {label}**（{q['status']}，路径 {q['selected_route'] or '无'}，无例外）"
            f"　{q['reason']}。证据：{q['evidence']['summary']}。")


def annual_ok(row):
    return (type(row.get("sample_days")) is int and row["sample_days"] >= MIN_TRADING_DAYS
            and all(positive(row.get(k)) for k in ("close", "pe", "pb", "roe", "eps"))
            and isclose(row["eps"], row["close"] / row["pe"])
            and isclose(row["roe"], row["pb"] / row["pe"]))


def etf_coverage(bundle):
    if bundle.target.company.key == "G3B.SI":
        from .etf_reference import checked
        return checked(bundle).quality
    from .providers.etf_holdings import uses_holdings
    if uses_holdings(bundle.target.company):
        from .etf_lookthrough import checked
        return checked(bundle).quality
    if bundle.target.company.key == "518660.SS":
        from .providers.gold_etf import checked
        return checked(bundle).quality
    t, m, values = bundle.target, bundle.etf_metrics or {}, bundle.valuations
    symbol, code, name = t.company.key, m.get("index_code"), m.get("index_name")
    from .providers.etf_series import SERIES, receipt, series_summary, validate
    from .cache import DataUnavailable
    reference = TRACKING.get(symbol)
    reviewed = "2026-12-30" if symbol == "510880.SS" else REVIEWED
    tracking = m.get("tracking") or {}
    if (not reference and tracking.get("fund") == symbol.split(".")[0]
            and (tracking.get("name"), tracking.get("index")) == (name, code)
            and tracking.get("fields", {}).get("目标指数代码") == code
            and m.get("as_of") and tracking.get("published") and tracking.get("reviewed")
            and m["as_of"] <= tracking["published"] <= tracking["reviewed"] == str(bundle.generated_at)):
        reference = (name, code, tracking["fund_url"], tracking["index_url"])
        reviewed = tracking["reviewed"]
    series, anchor = None, t.current_price
    if symbol in SERIES:
        import json
        series = m.get("series") or json.loads(t.source_notes.get("index_rejection", "{}"))
        ref = receipt(symbol)
        reference = (ref["index_name"], ref["index_code"], ref["fund_url"], ref["index_url"])
        if not values:
            evidence = dict(series=series, summary=series_summary(series or ref), mapping_verified=bool(series.get("profile_verified")),
                            quote_date=str(t.current_price_date), index_code=ref["index_code"], index_name=ref["index_name"])
            return coverage(None, list(bundle.model_failure) or ["指数数据未通过核验，暂停估值"], evidence, True)
    issues = []
    verified = (reference and (name, code) == reference[:2] and m.get("fund_code") == symbol.split(".")[0]
                and m.get("fund_type") == "指数型-股票" and m.get("profile_code") == m["fund_code"])
    if symbol in SERIES:
        try:
            anchor = validate(t, m)
            verified = True
        except (DataUnavailable, TypeError, ValueError, KeyError, IndexError) as exc:
            verified = False
            issues.append(f"撤销三档价格：{exc}")
    if code == "000015" and reference and code != reference[1]:
        issues.append("000015.SH 是上证红利指数，三档结果仅供错配排查")
    if not verified and not (symbol in SERIES and "listing" in ref):
        expected = f"应为 {reference[0]} {reference[1]}" if reference else "未核实跟踪关系"
        issues.append(f"指数映射未通过（{name or '未知'} / {code or '未知'}，{expected}），不得采用该指数价格评价本基金")
    observed = m.get("as_of")
    pair = m.get("paired_close")
    aligned = observed == str(t.current_price_date)
    if pair:
        from .ah_quotes import exchange_calendar, tencent_symbol, KLINE
        cal, _ = exchange_calendar("XSHG", t.current_price_date.year)
        aligned = (symbol not in SERIES and pair["day"] == observed
                   == str(cal.previous_session(str(t.current_price_date)).date())
                   and pair["quote_day"] == str(t.current_price_date) and yield_matches(m, observed, pair["quote_day"])
                   and pair["symbol"] == tencent_symbol(symbol) and positive(pair["price"])
                   and any(r["url"] == KLINE == pair["url"] and r["sha256"] == pair["sha256"]
                           for r in bundle.cache_manifest))
        anchor = pair["price"]
    elif symbol == "159655.SZ":
        aligned = verified
    relevant = [r for r in bundle.cache_manifest if (r.get("params") or {}).get("FCODE") == m.get("fund_code")
                or r.get("url", "").split("?")[0].endswith("/" + symbol)]
    if symbol.endswith((".SS", ".SZ")) and t.source_notes.get("price_provider"):
        from .ah_quotes import tencent_symbol
        listing = tencent_symbol(symbol)
        relevant.extend(r for r in bundle.cache_manifest
                        if (r.get("params") or {}).get("param", "").startswith(listing + ","))
    currency = ref["index_currency"] if symbol in SERIES and "listing" in ref else "CNY"
    if (not positive(t.current_price) or t.company.price_currency != currency or t.company.financial_currency != currency
            or t.fx_current != 1 or not isinstance(t.current_price_date, date) or not aligned
            or t.current_price_date > bundle.generated_at
            or any(r.get("stale") or r.get("refresh_failed") for r in relevant)):
        issues.append("每份人民币报价、来源时效或指数观察日未核" if currency == "CNY" else "每份本币报价、来源时效或指数观察日未核")
    annual = m.get("annual") or []
    years = [r.get("year") for r in annual]
    eligible = (len(years) == MIN_HISTORY_YEARS and years == m.get("years")
                and all(type(y) is int for y in years) and isinstance(t.current_price_date, date)
                and years == list(range(t.current_price_date.year - MIN_HISTORY_YEARS, t.current_price_date.year))
                and all(annual_ok(r) for r in annual))
    if not eligible:
        issues.append("七个连续合格年度不足或 PE/PB、EPS、ROE 与样本天数无法核实")
    payout, pe, dy = m.get("payout"), m.get("pe"), m.get("dividend_yield")
    earnings = (all(positive(x) for x in (pe, m.get("pb"), m.get("eps_index"), payout, dy))
                and payout <= 1 and isclose(payout, pe * dy, rel_tol=0, abs_tol=.000051 + dy * .005 + pe * .0000005)
                and m.get("source") and m.get("yield_retrieved") == str(bundle.generated_at))
    if not earnings:
        issues.append("当期盈利、指数股息率来源或派息率勾稽不足")
    if set(values or {}) != {"low", "base", "high"}:
        issues.append("低、中、高三档未齐")
    if bundle.valuation_basis != "etf_index" or not values:
        issues.extend(bundle.model_failure or ["无指数股息折现结果，净值或折溢价不能替代"])
    elif eligible and earnings and positive(t.current_price):
        roe = EtfProvider._band([r["roe"] for r in annual])
        growth = EtfProvider._band([b["eps"] / a["eps"] - 1 for a, b in zip(annual, annual[1:])])
        for key, band in (("low", "low"), ("base", "mid"), ("high", "high")):
            s, v = (m.get("scenarios") or {}).get(key) or {}, values.get(key)
            g = s.get("eps_growth")
            expected = min(roe[band] * (1 - payout), growth[band])
            if not (v and number(g) and g > -1 and isclose(g, expected, abs_tol=roe[band] * .000051)
                    and s.get("roe") == roe[band] and number(s.get("terminal_growth"))
                    and v.projection.assumptions.get("eps_growth") == g
                    and v.projection.assumptions.get("terminal_growth") == s["terminal_growth"]
                    and v.projection.assumptions.get("payout") == payout and positive(v.projection.assumptions.get("cf0"))
                    and isclose(v.projection.assumptions["cf0"], series["cash"]["cf0"] if symbol == "VOO" and verified else anchor / pe * payout)
                    and v.current_price == t.current_price and v.price_currency == currency
                    and all(positive(p) for p in (v.buy_price_quote, v.sell_price_quote, v.sensitivity_price_quote))
                    and bundle.hurdles["grid"] and all(h > s["terminal_growth"] and positive(v.hurdle_prices_quote.get(h))
                                                      for h in bundle.hurdles["grid"])):
                issues.append(f"{key} 增长依据、分派或门槛价不完整")
    days = [r.get("sample_days") for r in annual]
    yield_label = f"{dy:.2%}" if positive(dy) else "未知"
    summary = (f"{name or '未知'} {code or '未知'}，基金与指数核对日 {reviewed if reference else '未核'}，"
               f"韭圈儿指数 {observed or '未知'}，年度 {years}，样本天数 {days}，"
               f"股息率 {yield_label}（抓取 {m.get('yield_retrieved') or '未知'}，指数分配代理），报价 {t.current_price_date}")
    evidence = dict(summary=summary, index_code=code, index_name=name, mapping_verified=bool(verified),
                    reference=list(reference) if reference else None, reviewed=reviewed if reference else None, years=years, sample_days=days,
                    as_of=observed, quote_date=str(t.current_price_date), yield_retrieved=m.get("yield_retrieved"),
                    history_source=INDEX_DATA_URL, yield_source=GROUP_LIST_URL, dividend_yield=dy, payout=payout,
                    unit=currency + "/份" if t.company.price_currency == currency else None)
    if pair:
        evidence["paired_close"] = pair
        evidence["summary"] += (f"；当日指数尚未同步，三档按腾讯 {observed} 同日收盘 {anchor} 元、"
                                f"指数 PE 配对，{t.current_price_date} 行情仅作比较" + yield_note(m, observed))
    if tracking:
        evidence["tracking"] = tracking
        evidence["summary"] += "；" + (tracking.get("error") or
            (f"华夏申赎清单 {tracking['published']} 与国证编制方案，{tracking['fund_url']}，{tracking['index_url']}"
             if verified else "申赎清单与指数数据的日期或身份未能核对"))
    fallback = m.get("profile_fallback")
    if fallback:
        evidence["profile_fallback"] = fallback
        evidence["summary"] += (f"；{fallback['reason']}，改用东方财富 F10（{fallback['retrieved']} 抓取）"
                                "识别跟踪标的，影响三档估值与评级")
    if code == "000015":
        evidence["code_source"] = CSI + "000015_Index_Methodology_cn.pdf"
    if symbol in SERIES and "listing" in ref and not verified:
        evidence.update(summary=series_summary(ref), mapping_verified=False)
    if series and verified:
        evidence.update(series=series, summary=series_summary(series) + ("" if "listing" in series else f"；境内报价 {t.current_price_date} 仅作比较，指数按当地已收盘日 {observed} 折算三档"))
    return coverage("etf_index" if values and bundle.valuation_basis == "etf_index" and (symbol not in SERIES or not issues) else None,
                    issues, evidence, bool(values) or bundle.valuation_basis != "unavailable")
