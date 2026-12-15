"""Growth-quality evidence and comparable scenario anchors.

Trend breaks remain visible diagnostics. They do not silently clip growth;
known definition breaks disable historical normalization for the proxy path.
"""

from __future__ import annotations

from statistics import median
from typing import Any, Iterable

from .events import EventSet
from .models import CompanyHistory
from .policy import (
    TREND_BREAK_CAGR,
    TREND_BREAK_EPS_DIVERGENCE,
    TREND_BREAK_EPS_GROWTH,
)


def trimmed_mean(values: Iterable[float], trim: int | None = None) -> float | None:
    """Trimmed mean with the user's 7-year convention.

    7+ observations: drop 2 highest and 2 lowest.
    5–6 observations: drop 1 highest and 1 lowest.
    3–4 observations: median (no trim).
    """

    data = sorted(float(value) for value in values if value is not None)
    if not data:
        return None
    if trim is None:
        trim = 2 if len(data) >= 7 else 1 if len(data) >= 5 else 0
    trim = min(trim, max(0, (len(data) - 1) // 2))
    kept = data[trim : len(data) - trim] if trim else data
    return sum(kept) / len(kept) if kept else median(data)


def _growth_series(history: CompanyHistory, field: str) -> list[float]:
    values: list[float] = []
    years = history.years
    for previous, current in zip(years, years[1:]):
        if field == "revenue" and current.year != previous.year + 1:
            continue
        old = history.comparable(previous, field)
        new = history.comparable(current, field)
        if old not in (None, 0) and new is not None:
            values.append(float(new) / float(old) - 1.0)
    return values


def _cagr_over_last(history: CompanyHistory, field: str, periods: int) -> float | None:
    if len(history.years) < periods + 1:
        return None
    start = history.years[-(periods + 1)]
    end = history.years[-1]
    first = getattr(start, field)
    last = getattr(end, field)
    if first in (None, 0) or last is None:
        return None
    years = (end.period_end - start.period_end).days / 365.25
    if years <= 0:
        return None
    return (float(last) / float(first)) ** (1.0 / years) - 1.0


def _latest_growth(history: CompanyHistory, field: str) -> float | None:
    if len(history.years) < 2:
        return None
    previous = history.comparable(history.years[-2], field)
    latest = history.comparable(history.years[-1], field)
    if previous in (None, 0) or latest is None:
        return None
    return float(latest) / float(previous) - 1.0


def eps_bridge(history: CompanyHistory) -> dict[str, Any]:
    """Additive bridge from revenue and margin changes to reported EPS."""

    if len(history.years) < 2:
        return {}
    previous, latest = history.years[-2], history.years[-1]
    eps_growth = _latest_growth(history, "eps")
    if eps_growth is None:
        return {}
    revenue_growth = (
        latest.revenue / previous.revenue - 1.0
        if previous.revenue and latest.revenue
        else None
    )
    margin_growth = (
        latest.net_margin / previous.net_margin - 1.0
        if previous.net_margin and latest.net_margin
        else None
    )
    old, new = (history.comparable(y, "shares") for y in (previous, latest))
    share_effect = old / new - 1.0 if old and new else None
    known = [value for value in (revenue_growth, margin_growth, share_effect) if value is not None]
    residual = eps_growth - sum(known) if known else None
    return {
        "year": latest.year,
        "previous_year": previous.year,
        "revenue_growth": revenue_growth,
        "margin_growth": margin_growth,
        "margin_delta_pp": (
            (latest.net_margin - previous.net_margin) * 100
            if latest.net_margin is not None and previous.net_margin is not None
            else None
        ),
        "share_effect": share_effect,
        "eps_growth": eps_growth,
        "residual": residual,
        "latest_margin": latest.net_margin,
        "previous_margin": previous.net_margin,
    }


def _pct(value: float | None) -> str:
    return f"{value:+.1%}" if value is not None else "n/a"


def growth_diagnostics(
    history: CompanyHistory,
    events: EventSet | None = None,
    *,
    require_revenue: bool = True,
) -> dict[str, Any]:
    """Return the forward-growth anchor and its supporting evidence.

    Financial models can run from net income, ROE, equity and shares alone.
    ``require_revenue=False`` therefore returns a structured not-applicable
    diagnostic instead of formatting ``None`` as a percentage.
    """

    revenue_values = history.series("revenue")
    if not revenue_values:
        reason = (
            "金融模型不依赖收入，收入增长诊断不适用"
            if not require_revenue
            else "缺少收入数据，无法计算增长锚"
        )
        return {
            "status": "not_applicable" if not require_revenue else "missing_revenue",
            "reason": reason,
            "reported_cagr": None,
            "recent_2y_cagr": None,
            "latest_yoy": None,
            "latest_annual_growth": None,
            "latest_annual_eps_growth": _latest_growth(history, "eps"),
            "eps_cagr": history.cagr("eps"),
            "annual_revenue_growth": [],
            "annual_eps_growth": _growth_series(history, "eps"),
            "trimmed_growth": None,
            "base_growth": None,
            "low_growth": None,
            "high_growth": None,
            "normalized_margin": trimmed_mean(history.series("net_margin")),
            "latest_margin": history.latest.net_margin,
            "margin_delta_pp": None,
            "normalized_roe": trimmed_mean(history.series("roe")),
            "normalized_fcf_conversion": trimmed_mean(history.series("fcf_conversion")),
            "trend_break": False,
            "trend_break_reasons": [],
            "rationale": reason,
            "confidence": "not_applicable" if not require_revenue else "low",
            "event_flags": events.flags() if events else [],
            "eps_bridge": eps_bridge(history),
            "years": len(history.years),
            "latest_year": history.latest.year,
            "latest_yoy_label": "最近年度同比",
            "gates": [],
        }

    organic_bridge = (
        events.organic_bridge(history)
        if events
        else {"available": False, "reason": "未登记事件", "rows": []}
    )
    organic_growth = organic_bridge.get("organic_growth") or []
    organic_cagr = None
    if organic_growth and len(history.years) >= 2:
        first_org = organic_bridge["rows"][0]["organic_revenue"]
        last_org = organic_bridge["rows"][-1]["organic_revenue"]
        periods = (history.years[-1].period_end - history.years[0].period_end).days / 365.25
        if first_org and last_org and periods > 0:
            organic_cagr = (last_org / first_org) ** (1.0 / periods) - 1.0
    effective_revenue_growth = (
        organic_growth if organic_bridge.get("available") else _growth_series(history, "revenue")
    )
    annual_revenue_growth = _growth_series(history, "revenue")
    from .growth_basis import annual_sample, recent_sample, receipt
    growth_intervals = annual_sample(history)
    recent_evidence = recent_sample(history)
    interval_used = growth_intervals["basis"] == "available_interval" and not (events and (
        events.has_restatement or events.has_unquantified_acquisition
        or any(e.type == "accounting_change" for e in events.events)))
    if interval_used and not organic_bridge.get("available"):
        effective_revenue_growth = growth_intervals["values"]
    annual_eps_growth = _growth_series(history, "eps")
    reported_cagr = history.cagr("revenue")
    recent_2y_cagr = _cagr_over_last(history, "revenue", 2)
    latest_annual_growth = _latest_growth(history, "revenue")
    latest_annual_eps_growth = _latest_growth(history, "eps")
    latest_yoy = history.latest_yoy_revenue
    latest_eps_yoy = history.latest_yoy_net_income
    if latest_eps_yoy is None:
        latest_eps_yoy = latest_annual_eps_growth
    eps_cagr = history.cagr("eps")

    normalized_margin = trimmed_mean(history.series("net_margin"))
    normalized_roe = trimmed_mean(history.series("roe"))
    sec_scope_blocked = history.parent_roe_unavailable
    if sec_scope_blocked:
        normalized_roe = None
    normalized_fcf = trimmed_mean(history.series("fcf_conversion"))
    latest_margin = history.latest.net_margin
    previous_margin = history.years[-2].net_margin if len(history.years) >= 2 else None
    margin_delta_pp = (
        (latest_margin - previous_margin) * 100
        if latest_margin is not None and previous_margin is not None
        else None
    )

    # Prefer the latest reported period (YTD/TTM YoY) over the annual series.
    recent_growth = latest_yoy if latest_yoy is not None else recent_2y_cagr
    if recent_growth is None:
        recent_growth = latest_annual_growth
    growth_receipts = []
    if history.source_notes.get("revenue_observations"):
        recent_growth = recent_evidence["value"]
        if recent_growth is not None:
            growth_receipts.append(receipt(history, recent_evidence))
    if interval_used:
        if latest_yoy is None and not history.source_notes.get("revenue_observations") and growth_intervals["points"][-1]["end"] == history.latest.period_end.isoformat():
            recent_growth = growth_intervals["values"][-1]
        growth_receipts.append(receipt(history, growth_intervals))

    gates: list[dict[str, object]] = []
    trend_break = False
    reasons: list[str] = []
    if reported_cagr is not None and recent_growth is not None:
        if reported_cagr > TREND_BREAK_CAGR.value and recent_growth < 0:
            trend_break = True
            reasons.append(
                f"{len(history.years)}年收入CAGR {_pct(reported_cagr)}，但最近一期同比 {_pct(recent_growth)}"
            )
    if latest_annual_growth is not None and latest_annual_eps_growth is not None:
        if latest_annual_growth < 0 and latest_annual_eps_growth > TREND_BREAK_EPS_GROWTH.value:
            trend_break = True
            reasons.append(
                f"最新年度收入 {_pct(latest_annual_growth)}，但EPS {_pct(latest_annual_eps_growth)}，"
                "增长并非来自收入"
            )
    if (
        eps_cagr is not None
        and reported_cagr is not None
        and latest_annual_growth is not None
        and eps_cagr - reported_cagr > TREND_BREAK_EPS_DIVERGENCE.value
        and latest_annual_growth < 0
    ):
        trend_break = True
        reasons.append(
            f"EPS CAGR {_pct(eps_cagr)} 明显高于收入 CAGR {_pct(reported_cagr)}，且收入正在下降"
        )

    # Seven fiscal years produce six YoY growth observations.  Use the same
    # "drop two high / two low" convention when the company has seven years,
    # even though that leaves two growth observations rather than three.
    long_run_growth = trimmed_mean(
        effective_revenue_growth, trim=2 if len(history.years) >= 7 else None
    )
    history_comparable = not (events and (
        events.has_restatement or events.has_unquantified_acquisition
        or any(e.type == "accounting_change" for e in events.events)
    ))
    recent, long_run = recent_growth, long_run_growth
    missing_anchors = [name for name, value in (("近期", recent), ("长期", long_run)) if value is None]
    if missing_anchors:
        base_growth = low_growth = high_growth = None
        rationale = "缺少" + "、".join(missing_anchors) + "收入增长锚；已暂停依赖增长锚的估价，未按零增长估算。"
    elif history_comparable:
        base_growth = (recent + long_run) / 2
        low_growth = min(recent, long_run, base_growth)
        high_growth = max(recent, long_run, base_growth,
                          reported_cagr if reported_cagr is not None else recent)
        rationale = "近期与长期各50%作为过渡后的基准，低/高包含长期锚；最差历史单年不重复历史窗口。"
    else:
        # Flat is an explicit no-expansion comparison, not a numeric cap.
        # A known definition break invalidates historical normalization.
        base_growth = recent
        low_growth, high_growth = min(recent, 0.0), max(recent, 0.0)
        paired_ttm = history.ttm_revenue is not None and history.ttm_net_income is not None
        normalized_margin = (history.ttm_net_income / history.ttm_revenue
                             if paired_ttm and history.ttm_revenue > 0 else latest_margin)
        current_profit = history.ttm_net_income if paired_ttm else history.latest.net_income
        normalized_roe = None if sec_scope_blocked else (current_profit / history.latest.equity
                          if history.latest.equity and current_profit is not None else history.latest.roe)
        rationale = ("历史口径不可比：不以旧CAGR/旧利润率正常化；近期增速与零增长对照，"
                     "并购未量化时仍为报告口径代理，不声称organic增长。")

    event_flags = events.flags() if events else []
    if events and organic_bridge.get("available"):
        rationale += (
            " 已使用复核、可量化、币种一致的并购收入做 reported→organic 桥接。"
        )
    elif events and events.events:
        rationale += (
            " 事件影响历史可比性；并购收入未量化或未复核，"
            "本报告不声称已完成 organic 剔除。"
        )
    if events and events.has_restatement:
        rationale += " 历史比较期有追溯调整，历史CAGR仅作参考。"

    confidence = "high"
    if len(history.years) < 7:
        confidence = "medium"
    if latest_yoy is None:
        confidence = "medium" if confidence == "high" else confidence
    if events and (events.has_unquantified_acquisition or events.has_restatement):
        confidence = "low" if confidence == "medium" else "medium"

    bridge = eps_bridge(history)
    status = "missing_growth" if missing_anchors else "ok" if len(history.years) >= 3 else "insufficient_history"
    return {
        "status": status,
        "growth_basis": dict(recent=recent_evidence, historical=growth_intervals),
        "caveats": growth_receipts,
        "reason": rationale if missing_anchors else "" if status == "ok" else "历史不足3年，增长假设置信度低",
        "missing_anchors": missing_anchors,
        "history_comparable": history_comparable,
        "recent_growth": recent,
        "reported_cagr": reported_cagr,
        "recent_2y_cagr": recent_2y_cagr,
        "latest_yoy": latest_yoy,
        "latest_annual_growth": latest_annual_growth,
        "latest_annual_eps_growth": latest_annual_eps_growth,
        "eps_cagr": eps_cagr,
        "annual_revenue_growth": annual_revenue_growth,
        "annual_eps_growth": annual_eps_growth,
        "organic_available": bool(organic_bridge.get("available")),
        "organic_cagr": organic_cagr,
        "organic_bridge": organic_bridge,
        "trimmed_growth": long_run_growth,
        "base_growth": base_growth,
        "low_growth": low_growth,
        "high_growth": high_growth,
        "normalized_margin": normalized_margin,
        "latest_margin": latest_margin,
        "margin_delta_pp": margin_delta_pp,
        "normalized_roe": normalized_roe,
        "normalized_fcf_conversion": normalized_fcf,
        "trend_break": trend_break,
        "trend_break_reasons": reasons,
        "gates": gates,
        "rationale": rationale,
        "confidence": confidence,
        "event_flags": event_flags,
        "eps_bridge": bridge,
        "years": len(history.years),
        "latest_year": history.latest.year,
        "latest_yoy_label": "最新报告期同比" if latest_yoy is not None else "最近年度同比",
    }
