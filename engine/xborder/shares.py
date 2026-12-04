"""Disclosed shares outrank derived cross-checks; only authority failures block."""
import json
from math import isclose, isfinite


def _valid(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0


def _evidence(raw):
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def _disclosed_year(year):
    source = (year.sources.get("shares") or "").lower()
    return _valid(year.shares) and bool(source) and not any(k in source for k in ("derived", "implied", "approximate", "missing", "未知"))


def share_basis(history):
    from .caveats import source_fields
    latest, notes = history.latest, history.source_notes
    annual_source = latest.sources.get("shares") or source_fields(latest.sources)["source"]
    annual = dict(value=latest.shares, source=annual_source, as_of=latest.period_end.isoformat(),
                  kind="推算" if annual_source.startswith("derived:") else "直接披露" if _disclosed_year(latest) else "未知",
                  authority="direct_disclosure" if _disclosed_year(latest) else "cross_check_only",
                  evidence=_evidence(latest.sources.get("shares_evidence")))
    raw = _evidence(notes.get("current_shares_evidence"))
    hk_profile = raw.get("field") == "HK_SHARES"
    hk_blocked = hk_profile and raw.get("status") != "ok"
    eastmoney = notes.get("provider") == "eastmoney" or "eastmoney" in annual_source
    period = raw.get("record_period") or notes.get("shares_as_of") or "未知"
    current = dict(value=history.current_shares,
                   source=raw.get("source") or ("Eastmoney F10 TOTAL_SHARE" if eastmoney else "来源提供的直接股数字段；具体字段未核实"),
                   as_of=period, record_period=period, kind="直接披露" if eastmoney or raw.get("authority") == "direct_disclosure" else "直接字段（来源未核实）",
                   authority="direct_disclosure" if eastmoney or raw.get("authority") == "direct_disclosure" else "reported_input",
                   evidence=raw)
    # Compare authoritative observations only within the same reporting period.
    observations = list(raw.get("observations") or [])
    if _valid(raw.get("value")):
        observations.append(dict(value=raw["value"], period=period, source=current["source"]))
    if _disclosed_year(latest):
        observations.append(dict(value=annual["value"], period=annual["as_of"], source=annual["source"]))
    conflicts = [o for o in observations if period != "未知" and o.get("period") == period
                 and _valid(current["value"]) and _valid(o.get("value"))
                 and not isclose(o["value"], current["value"], rel_tol=0, abs_tol=1e-6)]
    selected = current if _valid(current["value"]) and not hk_blocked else None
    if selected is None and not hk_profile:
        selected = next((dict(value=y.shares, source=y.sources["shares"], as_of=y.period_end.isoformat(),
                              kind="直接披露", authority="direct_disclosure", source_detail=y.sources)
                         for y in reversed(history.years) if y.period_end <= history.current_price_date and _disclosed_year(y)), None)
    if conflicts:
        selected = None
    difference = annual["value"] / current["value"] - 1 if _valid(current["value"]) and _valid(annual["value"]) else None
    unreliable = (annual["authority"] == "cross_check_only" and difference is not None
                  and abs(annual["value"] - current["value"]) > current["value"] * .10)
    reason = ("同一报告期的直接披露股数相互矛盾，需核实权威来源" if conflicts else
              raw["reason"] if hk_blocked else
              "缺少有效的直接披露股数；推算值不能替代权威分母" if selected is None else
              "推算或非权威股数偏差超过10%，仅降级交叉校验；按直接披露值继续估值" if unreliable else
              "直接披露股数优先；权益/BPS推算值仅作交叉校验，不参与分母选择")
    uses = dict(historical="历史EPS/BVPS保留各期披露值，不用当前股数回填；基本EPS可能为加权平均口径",
                current="已暂停：市值、当前PE/PB、TTM EPS、当前中枢价、前瞻每股估值及IRR" if selected is None else
                "市值、当前PE/PB、TTM EPS、当前中枢价与估值起始分母采用披露股数；未来摊薄另按模型逐期处理")
    return dict(annual=annual, current=current, relative_difference=difference,
                difference_basis="年度校验值/直接披露当前字段-1", threshold=.10, authoritative_conflicts=conflicts,
                share_source=selected["source"] if selected else current["source"],
                as_of=selected["as_of"] if selected else current["as_of"],
                disclosure=raw.get("disclosure", ""),
                status="conflict" if conflicts or (hk_blocked and raw.get("status") == "conflict") else "missing" if selected is None else "cross_check_unreliable" if unreliable else "selected",
                selected_value=selected["value"] if selected else None, selected_observation=selected, reason=reason, uses=uses)


def share_caveat(history):
    from .caveats import source_fields
    basis = share_basis(history)
    annual, current, selected = basis["annual"], basis["current"], basis["selected_observation"]
    if selected is None:
        text = basis["reason"] + "；已暂停受影响的每股估值、隐含折现率、市值及当前PE/PB，未使用推算值替代。"
    else:
        text = (f"采用直接披露股数 {selected['value']/1e9:.6f}bn（报告期 {selected['as_of']}），未核实至报价日；"
                + basis["uses"]["current"] + "。")
        if basis["status"] == "cross_check_unreliable":
            label = "推算股数" if annual["kind"] == "推算" else "非权威校验股数"
            text += (f" {label}与披露股数差 {basis['relative_difference']:+.2%}，已采用披露值；"
                     "校验口径不可靠，仅保留核查，不暂停估值。")
        elif annual["authority"] == "cross_check_only":
            text += " 权益/BPS推算或来源未核实股数只作校验，不作为估值分母。"
    source = selected["source"] if selected else source_fields(history.latest.sources or history.source_notes)["source"]
    detail = selected.get("source_detail", selected.get("evidence", {})) if selected else history.latest.sources or history.source_notes
    if selected is not None:
        # Preserve the full explanation and raw evidence in the expandable receipt.
        detail = dict(detail)
        detail["display_text"] = (f"{text} 来源：{source}；日期：年度 {annual['as_of']}；"
                                  f"直接披露报告期 {selected['as_of']}。原始来源："
                                  + json.dumps(detail, ensure_ascii=False))
        text = f"股数采用披露值 {selected['value']/1e9:.2f}bn（{selected['as_of']}）"
        if basis["status"] == "cross_check_unreliable":
            label = "推算值" if annual["kind"] == "推算" else "非权威校验值"
            text += f"；{label}偏差 {abs(basis['relative_difference']):.1%} 已忽略"
        else:
            text += "；未核实至报价日"
        source = "直接披露股数（来源及口径见展开明细）"
    if basis["disclosure"]:
        text += "；" + basis["disclosure"]
        if selected is None:
            source, detail = current["source"], current["evidence"]
    return dict(code="A02", severity="error" if selected is None else "warning",
                action="pause_valuation" if selected is None else "use_disclosed_shares",
                status=basis["status"], trigger="authoritative_conflict" if basis["status"] == "conflict" else
                "authoritative_missing" if selected is None else "derived_discrepancy" if basis["status"] == "cross_check_unreliable" else "authority_priority",
                user_text=text, reason=basis["reason"], source=source,
                source_detail=detail,
                as_of=f"年度 {annual['as_of']}；直接披露报告期 {selected['as_of'] if selected else current['as_of']}",
                original_input=dict(period_end=annual, current=current), replacement_input=basis["selected_value"],
                affected=["市值", "当前PE/PB", "TTM EPS", "当前中枢价", "每股估值", "IRR"],
                share_basis=basis, policy="XBorder 股数权威分级 v2 / 2026-12-02（用户指定；10%仅为推算校验降级门槛）")
