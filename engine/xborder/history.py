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
        "eps_cagr": _annualized_change(first.eps, last.eps, years),
        "bvps_cagr": _annualized_change(first.bvps, last.bvps, years),
        "dps_cagr": _annualized_change(first.dps, last.dps, years),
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


def capital_allocation(history: CompanyHistory) -> dict[str, float | None]:
    total_cfo = sum(year.cfo or 0.0 for year in history.years)
    total_capex = sum(abs(year.capex or 0.0) for year in history.years)
    total_fcf = sum(year.fcf or 0.0 for year in history.years)
    total_dividends = sum(year.dividends_paid or 0.0 for year in history.years)
    total_buybacks = sum(year.buybacks or 0.0 for year in history.years)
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
        "total_cfo": total_cfo if total_cfo else None,
        "total_capex": total_capex if total_capex else None,
        "total_fcf": total_fcf if total_fcf else None,
        "total_dividends": total_dividends if total_dividends else None,
        "total_buybacks": total_buybacks if total_buybacks else None,
        "net_payout_ratio": safe_div(total_dividends + total_buybacks, total_fcf),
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
    per_share = latest.bvps if history.company.is_financial else latest.eps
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
        value = getattr(year, field)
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
        history.ttm_net_income / history.current_shares
        if history.ttm_net_income and history.current_shares
        else None
    )
    current_pe = (
        safe_div(history.current_price_fin, ttm_eps)
        if ttm_eps and ttm_eps > 0
        else (safe_div(history.current_price_fin, latest.eps) if latest.eps and latest.eps > 0 else None)
    )
    current_pb = (
        safe_div(history.current_price_fin, latest.bvps)
        if latest.bvps and latest.bvps > 0
        else None
    )
    current_yield = (
        safe_div(latest.dps, history.current_price_fin)
        if history.current_price_fin is not None and history.current_price_fin > 0
        else None
    )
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
        "current_eps": ttm_eps if ttm_eps is not None else latest.eps,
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
