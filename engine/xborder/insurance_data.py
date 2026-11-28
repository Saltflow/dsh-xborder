"""Dated insurance YTD observations -> four quarters or disclosed segment TTM.

No annual fallback for group earnings or latest equity. Segment disclosure
fallback is allowed only at the same TTM endpoint and with all three sources.
"""
from calendar import monthrange
from copy import deepcopy
from datetime import date
from math import isfinite

from .util import parse_date

FIELDS = ("parent", "property", "life", "health", "property_revenue",
          "underwriting", "life_revenue", "health_revenue")


def evidence(row, quote):
    end, published = parse_date(row.get("REPORT_DATE")), parse_date(row.get("NOTICE_DATE"))
    updated = parse_date(row.get("UPDATE_DATE"))
    if not end or not published or not row.get("source"):
        raise ValueError(f"{row.get('REPORT_DATE')} 缺所属期/披露日/来源")
    if not end <= published <= quote or (updated and updated > quote):
        raise ValueError(f"{end} 披露{published}/更新{updated}在报价日{quote}不可用")
    if row.get("CURRENCY") != "CNY":
        raise ValueError(f"{end} 财报币种非CNY：{row.get('CURRENCY')}")
    return dict(period_end=str(end), published=str(published),
                available_at=str(max(published, updated or published)), source=row["source"],
                issuer=row.get("SECUCODE"), org_code=row.get("ORG_CODE"),
                cache_stale=row.get("cache_stale", False), refresh_failed=row.get("refresh_failed", False))


def indexed(rows):
    result = {}
    for row in rows:
        end = parse_date(row.get("REPORT_DATE"))
        if not end:
            raise ValueError("结构化报表缺有效 REPORT_DATE")
        if end in result and result[end] != row:
            raise ValueError(f"{end} 报表存在多份冲突记录，不能任意选择")
        result[end] = row
    return result


def quarter_end(end, offset):
    index = end.year * 4 + (end.month - 1) // 3 + offset
    year, quarter = divmod(index, 4)
    month = (quarter + 1) * 3
    return date(year, month, monthrange(year, month)[1])


def amount(rows, end, field, quote):
    if end not in rows:
        raise ValueError(f"缺 {end} {field} 累计损益")
    row = rows[end]
    proof = evidence(row, quote)
    value = row.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"缺有效 {end} {field}（原值={value!r}）")
    return value / 1e6, {**proof, "field": field, "ytd_mm": value / 1e6}


def rolling(rows, end, field, quote):
    if end != quarter_end(end, 0):
        raise ValueError(f"{end} 非季度末，不能构造最近4Q")
    quarters, missing = [], []
    for offset in range(-3, 1):
        period = quarter_end(end, offset)
        try:
            value, proof = amount(rows, period, field, quote)
            components = [proof]
            if period.month != 3:
                prior, proof = amount(rows, quarter_end(period, -1), field, quote)
                value -= prior
                components.append(proof)
            quarters.append(dict(period_end=str(period), value_mm=value, components=components))
        except ValueError as error:
            missing.append(str(error))
    if missing:
        raise ValueError("；".join(dict.fromkeys(missing)))
    return sum(q["value_mm"] for q in quarters), dict(basis="最近4Q（累计损益差分）", quarters=quarters)


def segment_observations(rows, part):
    """Only exact CAS income labels; never substitute premium for service revenue."""
    names = {"净利润": part, "除税后溢利": part, "保险服务收入": part + "_revenue"}
    if part == "property":
        names["承保利润"] = "underwriting"
    periods = {}
    for row in rows:
        # HK IFRS and CAS subsidiary figures are not interchangeable.
        if row.get("ACCOUNT_STANDARD") not in ("大陆会计准则", "中国企业会计准则"):
            continue
        field = names.get(row.get("ITEM_NAME"))
        if field:
            end = row.get("REPORT_DATE")
            item = periods.setdefault(end, {**row, "CURRENCY": row.get("CURRENCY_CODE")})
            if field in item and item[field] != row.get("AMOUNT"):
                raise ValueError(f"{part} {end} {field} 存在冲突报表行")
            item[field] = row.get("AMOUNT")
            # Use the latest availability across all lines; missing evidence stays missing.
            for key in ("NOTICE_DATE", "UPDATE_DATE"):
                dates = [parse_date(r.get(key)) for r in (item, row)]
                known = [d for d in dates if d]
                item[key] = str(max(known)) if known and (key == "UPDATE_DATE" or all(dates)) else None
    return list(periods.values())


def disclosed(data, end, field, quote):
    periods = data.get("periods") or {}
    expected = {"fy": date(end.year - 1, 12, 31), "interim": end,
                "prior_interim": date(end.year - 1, end.month, end.day)}
    components, values = [], {}
    if end.month == 12:
        raise ValueError(f"{field} 缺4Q，不能以单份年报冒充季度链")
    for name, period in expected.items():
        meta = periods.get(name, {})
        if parse_date(meta.get("period_end")) != period:
            raise ValueError(f"披露口径 TTM 缺 {field} {name} 所属期 {period}")
        value = (data.get(name) or {}).get(field)
        proof = evidence(dict(REPORT_DATE=str(period), NOTICE_DATE=meta.get("published"),
            UPDATE_DATE=meta.get("updated"), source=(data.get("sources") or {}).get(name), CURRENCY="CNY"), quote)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
            raise ValueError(f"披露口径 TTM 缺 {field} {name} 数值")
        values[name] = value
        components.append(dict(**proof, component=name, value_mm=value))
    return values["fy"] + values["interim"] - values["prior_interim"], dict(
        basis="披露口径 TTM（FY + interim - prior_interim，非四份单季披露）", components=components)


def assemble(disclosures, income, balance, segments, quote, acquisition_notes=()):
    data = deepcopy(disclosures)
    data.pop("equity_anchor", None)
    errors, notes, ttm, proofs = [], list(acquisition_notes), {}, {}
    data.update(acquisition_notes=notes, status="unavailable")
    try:
        profits = indexed(income)
        ends = [d for d in profits if quote and d <= quote]
        # A newer balance sheet proves an income quarter is missing; do not
        # quietly move the rolling window back to an older complete chain.
        ends += [d for row in balance if (d := parse_date(row.get("REPORT_DATE"))) and quote and d <= quote]
        if not ends:
            raise ValueError("缺报价日前集团季度损益记录")
        end = max(ends)
        ttm["parent"], proofs["parent"] = rolling(profits, end, "PARENT_NETPROFIT", quote)
        # Keep fiscal-year comparison and payout on the existing disclosed FY.
        if parse_date((data.get("periods", {}).get("fy") or {}).get("period_end")) != date(end.year - (end.month != 12), 12, 31):
            raise ValueError("完整财年派息/分部比较锚点与最新TTM期间不一致")
        data["period_end"] = str(end)
        for field in FIELDS[1:]:
            part = "property" if field == "underwriting" else field.split("_")[0]
            try:
                ttm[field], proofs[field] = rolling(indexed(segments.get(part, [])), end, field, quote)
            except ValueError as error:
                notes.append(f"{field} 兼容季度链不可用：{error}")
                try:
                    ttm[field], proofs[field] = disclosed(data, end, field, quote)
                except ValueError as fallback_error:
                    errors.append(f"{field}: {fallback_error}")
    except ValueError as error:
        errors.append(f"集团季度链：{error}")
    try:
        balances = indexed(balance)
        ends = [d for d in balances if quote and d <= quote]
        if not ends:
            raise ValueError("缺报价日前最新保险资产负债表")
        end = max(ends)
        row = balances[end]
        proof = evidence(row, quote)
        value = row.get("TOTAL_PARENT_EQUITY")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) or value <= 0:
            raise ValueError(f"最新 {end} 归母权益无效：{value!r}，不回退年报")
        data["equity_anchor"] = dict(**proof, equity=value, currency="CNY")
    except ValueError as error:
        errors.append(f"权益锚点：{error}")
    data.update(ttm=ttm, ttm_evidence=proofs)
    if errors:
        data["reason"] = "；".join(errors + notes)
    else:
        dates = [c["available_at"] for p in proofs.values() for c in
                 (p.get("components") or [c for q in p["quarters"] for c in q["components"]])]
        data.update(status="ok", published=max(dates), reason="")
    return data
