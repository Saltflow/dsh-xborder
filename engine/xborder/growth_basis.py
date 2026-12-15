"""Growth evidence: comparable YoY periods, then measured annual intervals."""
import json
from math import isfinite

from .util import parse_date


def annual_sample(history):
    rows = []
    old = None
    for new in history.years:
        if new.period_end > history.current_price_date or new.revenue is None:
            continue
        if isinstance(new.revenue, bool) or not isfinite(new.revenue) or new.revenue < 0:
            old = None
            continue
        previous, old = old, new
        if previous is None or previous.revenue == 0:
            continue
        start = previous
        span = new.year-start.year
        if span <= 0 or new.period_end.strftime("%m-%d") != start.period_end.strftime("%m-%d"):
            continue
        rows.append(dict(value=(new.revenue/start.revenue)**(1/span)-1, years=span,
            start=start.period_end.isoformat(), end=new.period_end.isoformat(),
            start_value=start.revenue, end_value=new.revenue,
            source=[start.sources.get("revenue", "未知"), new.sources.get("revenue", "未知")]))
    return dict(basis="available_interval" if any(p["years"] != 1 for p in rows) else "annual" if rows else "unavailable",
                points=rows, values=[p["value"] for p in rows])


# Existing growth policy: the numerator is at most 730 days old. Its
# year-earlier comparator is the oldest observation that can affect selection.
MAX_NUMERATOR_DAYS = 730


def recent_sample(history):
    rows = json.loads(history.source_notes.get("revenue_observations") or "[]")
    eligible, excluded = {}, []
    for row in rows:
        end = parse_date(row.get("as_of"))
        notice, updated = parse_date(row.get("notice_date")), parse_date(row.get("update_date"))
        origin, value = row.get("origin", {}), row.get("value")
        outside_window = (end and end.month in (3, 6, 9, 12) and
            (history.current_price_date - end.replace(year=end.year + 1)).days > MAX_NUMERATOR_DAYS)
        issue = ("outside_comparison_window" if outside_window else
                 "missing" if value is None else "invalid" if not isfinite(value) or value <= 0 else
                 "source_failed" if origin.get("refresh_failed") else "stale" if origin.get("stale") else
                 "unknown_date" if not end or not notice else
                 "future" if max(end,notice,updated or notice) > history.current_price_date else None)
        if issue:
            excluded.append(dict(input=row, reason=issue))
        elif row["as_of"] in eligible and eligible[row["as_of"]] != row:
            raise ValueError("收入同报告期记录冲突，不能选择其中一方校准增长")
        else:
            eligible[row["as_of"]] = row
    if any(p["reason"] in ("source_failed", "stale", "invalid", "unknown_date") for p in excluded):
        return dict(basis="unavailable", value=None, points=[], excluded=excluded)
    for basis, endings in (("quarterly_yoy", ("03-31", "09-30")), ("semiannual_yoy", ("06-30",)), ("annual_yoy", ("12-31",))):
        for key in sorted(eligible, reverse=True):
            end = parse_date(key)
            # A prior-year observation can be the comparison denominator, but
            # not the latest growth anchor beyond the established 730-day window.
            if key[5:] not in endings or (history.current_price_date-end).days > MAX_NUMERATOR_DAYS:
                continue
            prior = eligible.get(f"{end.year-1}{key[4:]}")
            if prior:
                row = eligible[key]
                return dict(basis=basis, value=row["value"]/prior["value"]-1,
                            points=[prior,row], excluded=excluded)
    return dict(basis="unavailable", value=None, points=[], excluded=excluded)


def receipt(history, selection):
    points = selection.get("points") or []
    period = (points[-1].get("end") or points[-1].get("as_of")) if points else "未知"
    text = (f"收入增长按{selection['basis']}校准，截至{period}；"
            "季度/半年为同报告期累计收入同比，不冒充单季增速；年度缺口使用可得同口径端点按实际年数年化，未补中间年份或零增长。")
    return dict(code="G01", severity="warning", action="use_observed_growth_interval", status="proxy",
                trigger="growth_frequency_selection", user_text=text, reason="按有效披露频率及可用区间选择增长锚",
                source="原有财务收入字段（逐项来源见原始输入；未知来源明确保留）", as_of=period,
                original_input=selection, replacement_input=selection.get("value", selection.get("values")),
                policy="XBorder 增长频率/区间政策 v1 / 2026-12-04（校准假设）",
                affected=["收入增长假设", "收入预测", "每股估值"])
