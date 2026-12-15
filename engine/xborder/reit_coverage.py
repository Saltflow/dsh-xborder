"""REIT coverage is assessed separately from conditional scenario availability."""
from datetime import date, datetime, timedelta, timezone
from math import isclose

from .fund_coverage import coverage, number, positive
from .reit_metrics import plus_years
from .reit_math import npv


def sourced(value):
    if isinstance(value, dict):
        if value.get("stale") or value.get("refresh_failed"):
            return False
        value = value.get("url") or value.get("source_url")
    return isinstance(value, str) and value.strip().startswith(("https://", "http://"))


def valid_quote(r):
    q, fund = r.get("quote") or {}, r["fund"]
    try:
        stamp = datetime.fromisoformat(q["timestamp"].replace("Z", "+00:00"))
        age = date.fromisoformat(r["as_of"]) - stamp.astimezone(timezone(timedelta(hours=8))).date()
        status = q.get("status")
        backup = status == "fallback_yahoo_observed_quote_not_trade_validation"
        disclosed = any(c.get("code") == "A08" and c.get("action") == "use_backup_quote"
                        and c.get("replacement_input") == {**q["source"], "price": q["price"], "timestamp": q["timestamp"]} for c in r.get("caveats", []))
        return (stamp.tzinfo is not None and 0 <= age.days <= 4 and q["currency"] == "CNY"
                and positive(r.get("price")) and r["price"] == float(q["price"]) and sourced(q["source"])
                and r["code"] == fund["code"] and (r["code"][:3], fund.get("exchange"))
                in (("508", "SSE"), ("180", "SZSE"))
                and (status == "observed_quote_not_trade_validation" or (backup and disclosed)))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def recurring_ok(r):
    cash, income = r.get("cash_basis") or {}, r["income"]
    rows = cash.get("adjustments") or []
    annual = income.get("annual_available") or {}
    ref = income.get("recurring_annual_reference") or {}
    if not (len(rows) == 4 and annual.get("status") == "reported_ttm"
            and annual.get("estimated") is False and positive(ref.get("per_unit"))
            and cash.get("effective_annual_per_unit") == ref["per_unit"]
            and sourced(r["assumptions"].get("cash_sustainability_source"))
            and sourced((r["assumptions"].get("recurring_cash") or {}).get("source"))):
        return False
    # A low-confidence annualisation alone never qualifies. Reconcile all four source bridges.
    if not all(sourced(row.get("source")) and positive(row.get("shares")) and number(row.get("adjusted"))
               and row.get("adjustment_items") and (row.get("adjustment_coverage") or {}).get("unclassified_rows") == 0
               and not any(i.get("unclassified_adjustment") or i.get("category", "").startswith("one_off_")
                           for i in row["adjustment_items"]) for row in rows):
        return False
    return (annual.get("period_start") == ref.get("period_start") == rows[0]["start"]
            and annual.get("period_end") == ref.get("period_end") == rows[-1]["end"] <= r["as_of"]
            and all((date.fromisoformat(b["start"]) - date.fromisoformat(a["end"])).days == 1
                    for a, b in zip(rows, rows[1:]))
            and isclose(sum(row["adjusted"] / row["shares"] for row in rows), ref["per_unit"]))


def path_issues(r, key, end):
    path, a = r.get(key) or {}, r["assumptions"]
    lifecycle = key == "lifecycle"
    horizon = end if lifecycle else plus_years(r["as_of"], 5)
    terminal = "net_liquidation" if lifecycle else "fund_units_sale"
    flows, prices = path.get("cash_inflows") or [], path.get("hurdle_prices") or {}
    grid = r["hurdles"]["grid"]
    issues = []
    if not (path.get("status") == "conditional" and horizon and path.get("horizon") == horizon
            and end and r["as_of"] < horizon <= end and grid
            and any(f.get("kind") == "forecast_distribution" and positive(f.get("amount")) for f in flows)
            and [(f.get("kind"), f.get("date")) for f in flows if f.get("kind") in
                 ("net_liquidation", "fund_units_sale")] == [(terminal, horizon)]
            and all(number(f.get("amount")) and r["as_of"] < f["date"] <= horizon for f in flows)
            and all(positive((prices.get(str(h)) or {}).get("price"))
                    and prices[str(h)].get("cost_exceeds_value") is False for h in grid)):
        issues.append("期限、终点现金流或费后门槛价不完整")
    elif number(a.get("buy_fee")) and number(a.get("buy_fixed_fee")):
        if not all(isclose(prices[str(h)]["price"] * (1 + a["buy_fee"]) + a["buy_fixed_fee"],
                           npv(flows, r["as_of"], h)) for h in grid):
            issues.append("门槛价与费后现金流不符")
    if not lifecycle:
        if not (all(number(a.get(k)) and a[k] >= 0 for k in ("sell_fee", "sell_fixed_fee"))
                and sourced(a.get("exit_discount_source")) and sourced(a.get("sale_allowed_source"))
                and positive(a.get("exit_discount_rate")) and path.get("exit_discount_rate") == a["exit_discount_rate"]
                and positive(path.get("gross_sale_value"))):
            issues.append("五年出售条件或退出折现率未核")
    return issues


def reit_coverage(r):
    a, q, income = r["assumptions"], r.get("quote") or {}, r["income"]
    rule = a.get("_disclosure", {}).get("term_rule", {})
    end = rule.get("default_horizon")
    issues = []
    if not valid_quote(r):
        issues.append("有效报价或 A08 备用证据不足")
    if r.get("data_errors") or r.get("status") != "conditional":
        issues.append("数据有误或未形成条件估值")
    for key, label in (("historical_paid", "历史实派"), ("annual_available", "年化可分配"), ("forward_12m", "未来12个月")):
        row = income.get(key) or {}
        if not (number(row.get("per_unit")) and row["per_unit"] >= 0 and row.get("period_start")
                and row.get("period_end") and row.get("status") not in (None, "unavailable", "unknown")
                and (not positive(r.get("price")) or (number(row.get("rate"))
                     and isclose(row["rate"] * r["price"], row["per_unit"])))):
            issues.append(label + "每份金额、期间或分派率不完整")
    if not positive((income.get("forward_12m") or {}).get("per_unit")):
        issues.append("未来分派不为正或缺失")
    if not recurring_ok(r):
        incomplete = sum((row.get("adjustment_coverage") or {}).get("unclassified_rows", 0)
                         for row in (r.get("cash_basis") or {}).get("adjustments", []))
        if incomplete:
            issues.append(f"现金调整桥含 {incomplete} 行未分类调整")
        issues.append("经常性每份现金未获四季调整桥及可持续性证据支持")
    if not (r["fund"].get("contract_term") and rule.get("contract_end") and end
            and rule.get("all_project_terms_verified") and end <= rule["contract_end"]):
        issues.append("合同或项目期限未核")
    liq = a.get("liquidation") or {}
    if not (r["residual"].get("costs_known") and sourced(liq.get("source"))
            and number(liq.get("debt_and_cost_per_unit")) and number(liq.get("asset_recovery_per_unit"))
            and (liq["asset_recovery_per_unit"] == 0 or sourced(liq.get("legal_realization_source")))):
        issues.append("清算成本、债务或回收依据未核（五年退出也依赖剩余现金）")
    if not (sourced(a.get("fee_source")) and all(number(a.get(k)) and a[k] >= 0
            for k in ("buy_fee", "buy_fixed_fee"))):
        issues.append("交易费用未核")
    paths = {k: path_issues(r, k, end) for k in ("lifecycle", "five_year")}
    route = next((k for k, gaps in paths.items() if not gaps), None)
    if not route or issues:
        issues.extend(f"{k}：{'、'.join(v)}" for k, v in paths.items() if v)
    stamp = q.get("timestamp")
    period = (r.get("cash_basis") or {}).get("period_end")
    summary = (f"{r['as_of']} 核对，{(q.get('source') or {}).get('provider') or '未知来源'} {stamp or '报价缺失'}，"
               f"现金期末 {period or '未知'}，期限 {end or '未知'}，"
               + "；".join(f"{k} {'、'.join(v) or '门槛价齐全，仍需满足共同条件'}" for k, v in paths.items()))
    evidence = dict(summary=summary, as_of=r["as_of"], quote_timestamp=stamp, quote_source=q.get("source"),
                    quote_status=q.get("status"), cash_period_end=period, term_end=end,
                    rights_disclosed=r["rights"].get("disclosed"), fee_source=a.get("fee_source"))
    evidence["period_sources"] = [row.get("source", {}).get("url") for row in
                                  (r.get("cash_basis") or {}).get("adjustments", []) if isinstance(row.get("source"), dict)]
    evidence["recurring_source"] = (a.get("recurring_cash") or {}).get("source")
    evidence["sustainability_source"] = a.get("cash_sustainability_source")
    evidence["recovery_source"] = liq.get("source")
    evidence["exit_source"] = a.get("exit_discount_source")
    return coverage(route if not issues else None, issues, evidence, r["status"] != "unavailable", paths=paths)
