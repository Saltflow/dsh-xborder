"""Historical growth, capital allocation and TSR attribution."""

from __future__ import annotations

import math
from typing import Any

from .fx import in_cny
from .models import SHARE_ANOMALY_MARKER, CompanyHistory
from .util import median, safe_div


def _annualized_change(first: float | None, last: float | None, years: float) -> float | None:
    if first is None or last is None or first <= 0 or last <= 0 or years <= 0:
        return None
    return (last / first) ** (1.0 / years) - 1.0


def _period_years(history: CompanyHistory) -> float:
    return max((history.years[-1].period_end - history.years[0].period_end).days / 365.25, 0.0)


def growth_summary(history: CompanyHistory) -> dict[str, Any]:
    years = _period_years(history)
    first, last = history.first, history.latest
    payouts = history.series("payout")
    summary: dict[str, Any] = {
        "years": len(history.years),
        "period_years": years,
        "revenue_cagr": _annualized_change(first.revenue, last.revenue, years),
        "net_income_cagr": _annualized_change(first.net_income, last.net_income, years),
        "eps_cagr": _annualized_change(history.comparable(first, "eps"), history.comparable(last, "eps"), years),
        "bvps_cagr": _annualized_change(history.comparable(first, "bvps"), history.comparable(last, "bvps"), years),
        "dps_cagr": _annualized_change(history.comparable(first, "dps"), history.comparable(last, "dps"), years),
        "fcf_cagr": _annualized_change(first.fcf, last.fcf, years),
        "avg_roe": history.average("roe"),
        "avg_net_margin": history.average("net_margin"),
        "avg_payout": median(payouts) if payouts else None,
        "avg_fcf_conversion": history.average("fcf_conversion"),
        "tsr": history.tsr,
        "price_return": history.price_return,
        "start_pe": history.market.get(first.year).pe if first.year in history.market else None,
        "end_pe": history.market.get(last.year).pe if last.year in history.market else None,
        "start_pb": history.market.get(first.year).pb if first.year in history.market else None,
        "end_pb": history.market.get(last.year).pb if last.year in history.market else None,
    }
    summary["pe_change"] = _annualized_change(summary["start_pe"], summary["end_pe"], years)
    summary["pb_change"] = _annualized_change(summary["start_pb"], summary["end_pb"], years)
    summary["dividend_contribution"] = (
        (1.0 + summary["tsr"]) / (1.0 + summary["price_return"]) - 1.0
        if summary["tsr"] is not None
        and summary["price_return"] is not None
        and summary["price_return"] > -1
        else None
    )
    summary["eps_contribution"] = summary["eps_cagr"]
    summary["rerating_contribution"] = summary["pe_change"]
    return summary


def capital_allocation(history: CompanyHistory) -> dict[str, Any]:
    from .caveats import source_fields
    totals, coverage, caveats, originals, labels = {}, {}, [], {}, {}
    all_labels = {}
    expected = list(range(history.first.year, history.latest.year + 1))
    import json
    ordinary = any(json.loads(y.sources.get('cashflow_evidence') or '{}').get('ordinary_dividends') for y in history.years)
    for key, field, label in [("total_cfo", "cfo", "CFO"), ("total_capex", "capex", "Capex"),
                              ("total_fcf", "fcf", "FCF"), ("total_dividends", "dividends_paid", "普通股现金分红" if ordinary else "现金分红"),
                              ("total_buybacks", "buybacks", "回购")]:
        unverified_zero = []
        pairs = []
        for y in history.years:
            value = getattr(y, field)
            if field == 'dividends_paid' and value == 0:
                receipt = json.loads(y.sources.get('cashflow_evidence') or '{}').get('ordinary_dividends', {})
                if not (receipt.get('status') == 'observed' and receipt.get('zero_confirmed')
                        and (receipt.get('proof') or receipt.get('original_record'))):
                    unverified_zero.append(y.year)
                    continue
            if value is not None:
                pairs.append((y.year, value))
        included = [y for y, value in pairs]
        all_labels[key] = label
        missing = sorted(set(expected) - set(included))
        totals[key] = sum(abs(v) if field == "capex" else v for y, v in pairs) if pairs else None
        coverage[key] = dict(included_years=included, missing_years=missing,
                             coverage=len(included) / len(expected), status="missing" if not pairs else "partial" if missing else "complete")
        if field == 'dividends_paid':
            coverage[key].update(confirmed_zero_years=[y for y, v in pairs if v == 0],
                unverified_zero_years=unverified_zero, basis='payment_year' if ordinary else 'see_year_sources')
        if missing:
            originals[key], labels[key] = dict(pairs), label
    complete = all(not coverage[k]["missing_years"] for k in ("total_dividends", "total_buybacks", "total_fcf"))
    if originals or ordinary:
        missing = sorted({year for k in originals for year in coverage[k]["missing_years"]})
        included = sorted(set(expected) - set(missing))
        affected = [*originals, *([] if complete else ["net_payout_ratio"])]
        text = ("；".join(f"{all_labels[k]}：证据已取得 {len(v['included_years'])}/{len(expected)}，"
                        f"未取得 {len(v['missing_years'])} 年（不等于 0 元），年份 {v['missing_years'] or '无'}"
                        + (f"，已证实零分红 {len(v['confirmed_zero_years'])} 年（需证据），年份 {v['confirmed_zero_years'] or '无'}"
                           if k == 'total_dividends' else '') for k, v in coverage.items()) + "。"
                "各项仍仅合计各自已取得年度，缺失不作零；全缺项合计为空。"
                + ("分红、回购或FCF覆盖不全，暂停净支付比率。" if not complete else ""))
        caveats.append(dict(code="A06", severity="warning", action="sum_available_years",
            trigger="missing" if originals else "coverage", status="partial" if originals else "complete", user_text=text,
            reason="逐项披露证据覆盖与有证据的零分红；缺失不作零", affected=affected,
            original_input=originals, replacement_input={**{k: totals[k] for k in originals},
                                                       **({} if complete else {"net_payout_ratio": None})},
            included_years=included, missing_years=missing, coverage=len(included)/len(expected),
            coverage_detail=coverage,
            **source_fields(history.source_notes), as_of=history.latest.period_end.isoformat()))
    import json
    cash_receipts = {str(y.year): json.loads(y.sources["cashflow_evidence"]) for y in history.years if y.sources.get("cashflow_evidence")}
    if cash_receipts:
        notes = []
        for y, r in cash_receipts.items():
            if r.get('ordinary_dividends'):
                notes.append(r['ordinary_dividends']['user_text'])
            final=next(item for item in history.years if str(item.year)==y)
            r['final_fields']={k:dict(value=getattr(final,k),status='missing' if getattr(final,k) is None else 'available',
                source=final.sources.get(k,'未知')) for k in ('cfo','capex','fcf','dividends_paid','buybacks')}
            failed = [f"原接口{k}：{v.get('reason')}；最终值：{getattr(final,k,None) if getattr(final,k,None) is not None else '不可得'}"
                      for k, v in r.get("fields", {}).items() if v.get("status") != "observed"]
            if r.get("status") != "ok" and r.get("status") != "observed": failed.insert(0, '原始接口回执：'+str(r.get("reason") or r.get("status")))
            if failed: notes.append(f"FY{y} " + "、".join(failed))
            if r.get("dividends_estimate"):
                e=r["dividends_estimate"]
                action='分红采用' if final.dividends_paid==e['value'] else '原回执分红估算（最终未采用该值）：'
                notes.append(f"FY{y} {action}DPS {e['dps']} × 历史股数 {e['historical_shares']} = {e['value']}；"
                             "这是归属年估算，不是实付现金；未用当前股数回填历史")
        text = ("现金流逐期采用所列接口与原币/准则；合并现金股息支付不等于普通股DPS，未据此计算payout。"
                "回购为所列合并现金科目，未认定为普通股回购；资本支出范围以逐期原科目名为准。"
                "银行/保险经营现金流及FCF不代表可分配现金；未列示回购保持缺失，不认定为零或不适用。"
                + "；".join(notes))
        caveats.append(dict(code="C01", severity="warning", action="disclose", trigger="cashflow_source", status="observed_with_limits",
            user_text=text, reason="现金流来源与科目口径披露", original_input=cash_receipts,
            price_text="现金流按逐期来源口径列示；普通股分红仅用独立证据，集团支付不替代；银行/保险CFO不等于可分配现金；缺项未补零。",
            source_detail=dict(display_text=text, evidence=cash_receipts),
            affected=["cfo", "capex", "fcf", "fcf_conversion", "dividends_paid", "buybacks", "net_payout_ratio"],
            **{k:v for k,v in source_fields(history.source_notes).items() if k != "source_detail"}, as_of=history.latest.period_end.isoformat()))
    first, last = history.first, history.latest

    def share_quality_ok(year: Any) -> bool:
        return not any(SHARE_ANOMALY_MARKER in flag for flag in year.flags)

    # A flagged year keeps its original share count, but metrics that depend on
    # it across periods are suspended rather than silently using bad data.
    shares_change = (
        last.shares / first.shares - 1.0
        if first.shares
        and last.shares
        and share_quality_ok(first)
        and share_quality_ok(last)
        else None
    )
    return {
        **totals, "coverage": coverage, "caveats": caveats,
        "net_payout_ratio": safe_div(totals["total_dividends"] + totals["total_buybacks"], totals["total_fcf"]) if complete else None,
        "shares_change": shares_change,
    }


def rolling_median(values: list[float], window: int = 5) -> float | None:
    clean = [value for value in values[-window:] if value is not None and value > 0]
    if not clean:
        return None
    clean.sort()
    mid = len(clean) // 2
    if len(clean) % 2:
        return clean[mid]
    return (clean[mid - 1] + clean[mid]) / 2.0


def central_price_series(history: CompanyHistory) -> list[dict[str, Any]]:
    """Price implied by a rolling 5-year PE/PB median, per fiscal year."""

    multiple_label = "PB" if history.company.is_financial else "PE"
    multiples: dict[int, float] = {}
    rows: list[dict[str, Any]] = []
    for year in history.years:
        point = history.market.get(year.year)
        if point is None:
            continue
        multiple = point.pb if history.company.is_financial else point.pe
        per_share = year.bvps if history.company.is_financial else year.eps
        if multiple is not None and multiple > 0:
            multiples[year.year] = multiple
        rolling = rolling_median([v for y, v in multiples.items() if y > year.year - 5], 5)
        central_price_fin = (
            rolling * per_share if rolling is not None and per_share is not None else None
        )
        central_price_quote = (
            central_price_fin / point.fx
            if central_price_fin is not None and point.fx
            else None
        )
        rows.append(
            {
                "year": year.year,
                "price": point.price,
                "multiple": multiple,
                "rolling_multiple": rolling,
                "central_price": central_price_quote,
                "central_price_fin": central_price_fin,
                "central_price_quote": central_price_quote,
                "label": multiple_label,
            }
        )
    return rows


def central_price_payload(history: CompanyHistory) -> dict:
    points = central_price_series(history)
    latest = history.latest
    per_share = safe_div(latest.equity if history.company.is_financial else latest.net_income, history.valuation_shares)
    rolling = rolling_median([p["multiple"] for p in points if p["year"] > latest.year - 5])
    central_fin = rolling * per_share if rolling is not None and per_share is not None else None
    central_quote = (
        central_fin / history.fx_current
        if central_fin is not None and history.fx_current
        else None
    )
    return {
        "label": "PB" if history.company.is_financial else "PE",
        "points": points,
        "current": {
            "year": history.current_price_date.isoformat(),
            "price": history.current_price,
            "multiple": safe_div(history.current_price_fin, per_share),
            "rollingMultiple": rolling,
            "centralPrice": central_quote,
            "centralPriceFin": central_fin,
        },
    }


def tsr_components(history: CompanyHistory) -> dict[str, float | None]:
    summary = growth_summary(history)
    if history.company.is_financial:
        growth = summary.get("bvps_cagr")
        multiple = summary.get("pb_change")
    else:
        growth = summary.get("eps_cagr")
        multiple = summary.get("pe_change")
    return {
        "growth": growth,
        "dividend": summary.get("dividend_contribution"),
        "multiple": multiple,
        "total": summary.get("tsr"),
    }


def indexed_trajectory(history: CompanyHistory, field: str = "revenue") -> list[dict[str, Any]]:
    """Index a per-share/revenue series to 100 at the first valid year."""

    rows: list[dict[str, Any]] = []
    base: float | None = None
    for year in history.years:
        value = history.comparable(year, field)
        if value is None or value <= 0:
            rows.append({"year": year.year, "value": value, "index": None})
            continue
        if base is None:
            base = float(value)
        rows.append(
            {
                "year": year.year,
                "value": float(value),
                "index": float(value) / base * 100.0,
            }
        )
    return rows


def peer_metrics(history: CompanyHistory) -> dict[str, Any]:
    summary = growth_summary(history)
    latest = history.latest
    ttm_eps = (
        history.ttm_net_income / history.valuation_shares
        if history.ttm_net_income and history.valuation_shares
        else None
    )
    current_pe = (
        safe_div(history.current_price_fin, ttm_eps)
        if ttm_eps and ttm_eps > 0
        else safe_div(history.market_cap_fin, latest.net_income) if latest.net_income and latest.net_income > 0 else None
    )
    current_pb = (
        safe_div(history.market_cap_fin, latest.equity)
        if latest.equity and latest.equity > 0
        else None
    )
    current_yield = (
        safe_div(latest.dps, history.current_price_fin)
        if history.current_price_fin is not None and history.current_price_fin > 0
        else None
    )
    if not history.valuation_shares:
        current_pe = current_pb = ttm_eps = None
    return {
        **summary,
        "name": history.company.name,
        "key": history.company.key,
        "market": history.company.market,
        "currency": history.company.financial_currency,
        "current_pe": current_pe,
        "current_pb": current_pb,
        "current_div_yield": current_yield,
        "market_cap": history.market_cap_fin,
        "market_cap_cny": in_cny(history.market_cap_fin, history.company.financial_currency),
        "current_price_cny": in_cny(history.current_price, history.company.price_currency),
        "latest_eps": latest.eps,
        "latest_bvps": latest.bvps,
        "current_eps": ttm_eps if ttm_eps is not None else safe_div(latest.net_income, history.valuation_shares),
        "basis": "ttm_net_income" if ttm_eps is not None else "annual_eps",
        "as_of": history.current_price_date.isoformat(),
        "current_price": history.current_price,
        "current_price_fin": history.current_price_fin,
        "price_currency": history.company.price_currency,
    }


def attribution_text(summary: dict[str, Any]) -> str:
    tsr = summary.get("tsr")
    eps = summary.get("eps_cagr")
    pe = summary.get("pe_change")
    dividend = summary.get("dividend_contribution")
    if tsr is None:
        return "总回报数据不足，无法分解。"
    parts = []
    if eps is not None:
        parts.append(f"EPS 年化 {eps * 100:+.1f}%")
    if pe is not None:
        parts.append(f"PE 中枢年化 {pe * 100:+.1f}%")
    if dividend is not None:
        parts.append(f"股息贡献约 {dividend * 100:+.1f}%")
    return f"含股息 TSR {tsr * 100:+.1f}%/年；" + "，".join(parts) + "（加法近似）。"


def yearly_table(history: CompanyHistory) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for year in history.years:
        point = history.market.get(year.year)
        rows.append(
            {
                "year": year.year,
                "revenue": year.revenue,
                "net_income": year.net_income,
                "eps": year.eps,
                "bvps": year.bvps,
                "roe": year.roe,
                "gross_margin": year.gross_margin,
                "cfo": year.cfo,
                "capex": year.capex,
                "fcf": year.fcf,
                "dps": year.dps,
                "shares": year.shares,
                "pe": point.pe if point else None,
                "pb": point.pb if point else None,
                "div_yield": point.dividend_yield if point else None,
                "price": point.price if point else None,
                "filing_date": year.filing_date.isoformat() if year.filing_date else "—",
            }
        )
    return rows


def cagr_from_series(history: CompanyHistory, field: str) -> float | None:
    values = history.series(field)
    if len(values) < 2:
        return None
    periods = len(values) - 1
    if values[0] <= 0 or values[-1] <= 0:
        return None
    return (values[-1] / values[0]) ** (1.0 / periods) - 1.0


def log_attribution(tsr: float | None, eps_cagr: float | None, pe_cagr: float | None) -> dict[str, float | None]:
    if tsr is None or tsr <= -1:
        return {"eps": None, "pe": None, "dividend": None}
    total = math.log1p(tsr)
    eps_log = math.log1p(eps_cagr) if eps_cagr is not None and eps_cagr > -1 else None
    pe_log = math.log1p(pe_cagr) if pe_cagr is not None and pe_cagr > -1 else None
    if eps_log is None or pe_log is None or total == 0:
        return {"eps": None, "pe": None, "dividend": None}
    return {
        "eps": eps_log / total,
        "pe": pe_log / total,
        "dividend": (total - eps_log - pe_log) / total,
    }
