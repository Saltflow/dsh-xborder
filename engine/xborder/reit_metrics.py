"""REIT cash-income measures and transparent forecast references; no report rendering."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal

from .reit_math import number


def plus_years(day, years):
    value = date.fromisoformat(day)
    return value.replace(year=value.year + years, day=min(value.day, calendar.monthrange(value.year + years, value.month)[1])).isoformat()


def quarter_end(day):
    value = date.fromisoformat(day)
    month = (value.month - 1) // 3 * 3 + 3
    return date(value.year, month, calendar.monthrange(value.year, month)[1])


def metric(amount, price, start, end, status, estimated=False, **extra):
    return {"per_unit": amount, "rate": amount / price if amount is not None and price else None,
            "period_start": start, "period_end": end, "status": status,
            "estimated": estimated, **extra}


def income_metrics(data, evidence, price, assumptions):
    as_of = data.as_of
    window_start = plus_years(as_of, -1)
    future_end = plus_years(as_of, 1)
    rows = sorted((p for p in data.periods if p.end <= as_of and p.disclosed <= as_of), key=lambda p: p.end)
    details = {p["end"]: p for p in evidence.get("periods", [])}
    observed = [p for p in rows if p.start > window_start and p.end <= as_of]
    cash = [details.get(p.end, {}).get("actual_per_unit_reported") for p in observed]
    historical = metric(None, price, None, None, "unavailable", reason="缺可核实的实际支付记录")
    if observed and all(v is not None for v in cash):
        historical = metric(float(sum(Decimal(v) for v in cash)), price, observed[0].start,
                            observed[-1].end, "observed_interval_not_ttm",
                            basis="季报已实际分配每份金额；按披露精度，不乘倍数", requested_window_start=window_start,
                            requested_window_end=as_of, sources=[p.source for p in observed])
    # Exact dated payments are allowed only with explicit coverage and paid evidence.
    payments = evidence.get("paid_events", [])
    coverage = evidence.get("historical_payment_coverage")
    if coverage and coverage.get("source") and coverage["start"] <= window_start and coverage["end"] >= as_of:
        if all(e.get("confirmed_paid") and e.get("source") for e in payments):
            amount = sum(number(e["per_unit"]) for e in payments if window_start < e["paid_date"] <= as_of)
            historical = metric(amount, price, window_start, as_of, "paid_ttm",
                                basis="已核实支付日及每份现金；不含仅公告待支付", sources=[e["source"] for e in payments])
    full = [p for p in rows if p.complete_quarter and p.available is not None and p.shares and p.basis == "single_quarter"]
    tail = full[-4:]
    consecutive = len(tail) == 4 and all(date.fromisoformat(a.end) + timedelta(days=1) == date.fromisoformat(b.start) for a, b in zip(tail, tail[1:]))
    comparable = consecutive and len({p.asset_scope for p in tail}) == 1 and tail[0].asset_scope not in ("mixed", "unverified")
    annual = metric(None, price, None, None, "unavailable", reason="无完整季度")
    if comparable:
        amount = sum(number(p.available) / p.shares for p in tail)
        annual = metric(amount, price, tail[0].start, tail[-1].end, "reported_ttm",
                        basis="四个同范围单季之和；每季用当期份额，不相加YTD", sources=[p.source for p in tail])
    elif full:
        scope = full[-1].asset_scope
        segment = [p for p in full if p.asset_scope == scope and scope not in ("mixed", "unverified")]
        contiguous = segment and all(date.fromisoformat(a.end) + timedelta(days=1) == date.fromisoformat(b.start) for a, b in zip(segment, segment[1:]))
        gaps = [g for p in segment for g in details.get(p.end, {}).get("normalization_gaps", ["缺现金调整桥证据"])]
        recurring = assumptions.get("recurring_cash")
        if recurring:
            amount = number(recurring["per_unit"])
            days = (date.fromisoformat(recurring["end"]) - date.fromisoformat(recurring["start"])).days + 1
            if not recurring.get("source") or days <= 0 or amount <= 0 or recurring["end"] > as_of:
                raise ValueError("recurring_cash needs positive realised cash, dates and source")
            annual = metric(amount * 365 / days, price, recurring["start"], recurring["end"],
                            "annualized_estimate", True, confidence="low",
                            basis="有来源可重复现金按实际天数外推", sources=[recurring["source"]])
        elif contiguous and not gaps:
            amount = sum(number(p.available) / p.shares for p in segment)
            days = (date.fromisoformat(segment[-1].end) - date.fromisoformat(segment[0].start)).days + 1
            if amount > 0:
                annual = metric(amount * 365 / days, price, segment[0].start, segment[-1].end,
                                "annualized_reference", True, confidence="low",
                                basis="仅扩募后同范围观测现金按天数参照；季节性及经常性未完全核验，不能独立支撑正式IRR",
                                sources=[p.source for p in segment])
        if annual["per_unit"] is None:
            annual.update(reason="；".join(gaps) or "缺同范围可重复现金/季节结构", estimated=True, confidence="low")
    payout = number(assumptions.get("payout", 0.9))
    reference = dict(annual)
    selected = tail if comparable else ([p for p in full if p.asset_scope == full[-1].asset_scope] if full else [])
    normalization = [g for p in selected for g in details.get(p.end, {}).get("normalization_gaps", ["缺现金调整桥证据"])]
    if normalization:
        reference = metric(None, price, annual["period_start"], annual["period_end"], "unavailable",
                           True, reason="；".join(normalization))
    recurring = assumptions.get("recurring_cash")
    if recurring:
        days = (date.fromisoformat(recurring["end"]) - date.fromisoformat(recurring["start"])).days + 1
        if not recurring.get("source") or days <= 0 or number(recurring["per_unit"]) <= 0 or recurring["end"] > as_of:
            raise ValueError("recurring_cash needs positive realised cash, dates and source")
        reference = metric(number(recurring["per_unit"]) * (1 if recurring.get("basis") == "ttm" else 365 / days), price,
                           recurring["start"], recurring["end"], "annualized_estimate", True,
                           confidence="low", sources=[recurring["source"]])
    lag = assumptions.get("payment_lag_days", 60)
    record_lag = assumptions.get("record_lag_days", 7)
    if not 0 <= payout <= 1 or not isinstance(lag, int) or not isinstance(record_lag, int) or min(lag, record_lag) < 0:
        raise ValueError("invalid payout or payment calendar assumptions")
    future = metric(None, price, as_of, future_end, "unavailable", True, reason="缺年度可供分配基准")
    build_flows = lambda d, a, e, p, lag, record_lag: grow_flows(
        forecast_flows(d, a, e, p, lag, record_lag), d.as_of, number(assumptions.get("growth", 0)))
    if assumptions.get("payment_schedule") == "quarter_end":
        build_flows = lambda d, a, e, p, lag, record_lag: quarterly_flows(
            d, a, e, p, number(assumptions.get("growth", 0)), assumptions.get("projects"))
    if reference["per_unit"] is not None and full:
        flows = build_flows(data, reference["per_unit"], future_end, payout, lag, record_lag)
        future = metric(sum(r["amount"] for r in flows), price, as_of, future_end,
                        "conditional_calendar_estimate", True, confidence="low",
                        cash_flows=flows, payout=payout, payment_lag_days=lag, record_lag_days=record_lag,
                        basis="已公告且新买入者有权领取的现金优先；未来按平稳季度参照，未断言可持续",
                        payout_100_sensitivity=sum(r["amount"] for r in build_flows(data, reference["per_unit"], future_end, 1, lag, record_lag)),
                        delay_30_days_sensitivity=None if assumptions.get("payment_schedule") == "quarter_end" else sum(r["amount"] for r in build_flows(data, reference["per_unit"], future_end, payout, lag + 30, record_lag)))
    else:
        future["reason"] = reference.get("reason", future["reason"])
    return {"historical_paid": historical, "annual_available": annual, "forward_12m": future,
            "recurring_annual_reference": reference}


def forecast_flows(data, annual_per_unit, end, payout, lag, record_lag, projects=None, settle_at_end=False):
    """Full-quarter entitlements belong to the record-date holder, not prorated buyers."""
    rows = []
    as_of = data.as_of
    seen = set()
    for event in data.distributions:
        key = (event.record_date, event.paid_date_exchange, event.per_unit)
        if key in seen or event.announced > as_of:
            continue
        seen.add(key)
        if (event.per_unit is not None and event.record_date and event.ex_date_exchange
                and event.record_date >= as_of and event.ex_date_exchange > as_of
                and event.paid_date_exchange and as_of < event.paid_date_exchange <= end):
            rows.append({"date": event.paid_date_exchange, "amount": number(event.per_unit),
                         "kind": "announced_entitled", "source": event.source})
    periods = [p for p in data.periods if p.end <= as_of and p.disclosed <= as_of]
    if not periods:
        return rows
    formed_start = date.fromisoformat(max(p.end for p in periods)) + timedelta(days=1)
    while formed_start.isoformat() <= end:
        formed_end = quarter_end(formed_start.isoformat())
        payment = formed_end + timedelta(days=lag)
        if settle_at_end:
            payment = min(payment, date.fromisoformat(end))
        record = payment - timedelta(days=record_lag)
        fraction = 1.0
        if projects is not None:
            length = (formed_end - formed_start).days + 1
            fraction = sum(p["weight"] * max(0, min(length, (date.fromisoformat(p["rights_end"]) - formed_start).days + 1)) / length for p in projects)
        if record.isoformat() >= as_of and as_of < payment.isoformat() <= end and fraction > 0:
            rows.append({"date": payment.isoformat(), "amount": annual_per_unit / 4 * payout * fraction,
                         "available": annual_per_unit / 4 * fraction, "kind": "forecast_distribution",
                         "formed_start": formed_start.isoformat(), "formed_end": formed_end.isoformat()})
        formed_start = formed_end + timedelta(days=1)
    return sorted(rows, key=lambda r: r["date"])


def grow_flows(rows, as_of, growth):
    for row in rows:
        if row["kind"] == "forecast_distribution":
            factor = (1 + growth) ** ((date.fromisoformat(row["date"]) - date.fromisoformat(as_of)).days / 365)
            row["amount"] *= factor
            row["available"] *= factor
    return rows


def quarterly_flows(data, annual, end, payout, growth, projects=None, settle=False):
    """Quarterly investor receipts, with actual-day terminal stubs and no perpetual tail."""
    origin = date.fromisoformat(data.as_of)
    limit = date.fromisoformat(end)
    projects = projects or [{"weight": 1, "rights_end": end}]
    rights_end = max(date.fromisoformat(p["rights_end"]) for p in projects)
    terminal = settle or rights_end <= limit
    limit = min(limit, rights_end)
    rows = [r for r in forecast_flows(data, 0, limit.isoformat(), payout, 0, 0)
            if r["kind"] == "announced_entitled"]
    pay = quarter_end(data.as_of)
    if pay <= origin:
        pay = quarter_end((pay + timedelta(days=1)).isoformat())
    previous = origin
    while previous < limit:
        actual_pay = min(pay, limit)
        stub = actual_pay < pay
        if stub and not terminal:
            break
        period_start = date(pay.year, (pay.month - 1) // 3 * 3 + 1, 1)
        available = 0.0
        for project in projects:
            stop = min(actual_pay, date.fromisoformat(project["rights_end"]))
            if stop <= previous:
                continue
            fraction = ((stop - previous).days / 365 if stub else
                        0.25 if stop == pay else max(0, (stop - period_start).days + 1) / 365)
            available += annual * number(project["weight"]) * fraction
        available *= (1 + growth) ** ((actual_pay - origin).days / 365)
        if available:
            rows.append({"date": actual_pay.isoformat(), "amount": available * payout,
                         "available": available, "kind": "forecast_distribution",
                         "formed_start": period_start.isoformat(), "formed_end": actual_pay.isoformat(),
                         "terminal_stub": stub, "growth": growth})
        previous = actual_pay
        pay = quarter_end((pay + timedelta(days=1)).isoformat())
    return sorted(rows, key=lambda r: r["date"])
