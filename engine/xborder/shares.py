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


def _historical_scope(year):
    evidence = _evidence(year.sources.get("shares_evidence"))
    scope = evidence.get("scope") or evidence.get("basis")
    if scope in {"gross", "issued_ordinary_shares", "issued_shares"}:
        return "issued"
    if scope in {"net", "issued_ordinary_shares_excluding_treasury"}:
        return "net"
    if scope in {"weighted_average", "weighted_average_outstanding"}:
        return "weighted_average"
    if not scope and "TOTAL_SHARE" in year.sources.get("shares", ""):
        return "issued"
    return "unknown"


def share_basis(history):
    from .caveats import source_fields
    latest, notes = history.latest, history.source_notes
    annual_source = latest.sources.get("shares") or source_fields(latest.sources)["source"]
    annual = dict(value=latest.shares, source=annual_source, as_of=latest.period_end.isoformat(),
                  kind="推算" if annual_source.startswith("derived:") else "直接披露" if _disclosed_year(latest) else "未知",
                  authority="direct_disclosure" if _disclosed_year(latest) else "cross_check_only",
                  evidence=_evidence(latest.sources.get("shares_evidence")))
    raw = _evidence(notes.get("current_shares_evidence"))
    brk = history.company.key == "BRK-B"
    if brk and raw.get("status") != "rejected":
        from .providers.brk_cover import check_frozen
        try:
            check_frozen(history, raw)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raw = dict(raw, status="rejected", reason=f"BRK.B 双类股证据无效（{exc}）",
                       disclosure="封面或权利附注核验失败，已暂停估价。")
    brk_blocked = brk and raw.get("status") != "ok"
    hk_profile = raw.get("field") == "HK_SHARES"
    identity=raw.get('ah_identity') or {}
    if hk_profile and raw.get('status')=='ok' and (identity.get('identity_status')!='not_found'
            or identity.get('identity_records')!=[] or not identity.get('identity_origin') or history.company.dual_listing):
        raw={**raw,'status':'identity_unverified','reason':'HK_SHARES 缺合格的A/H身份查询回执，或已知A/H配对尚未桥接；请刷新，旧快照不联网猜测分母',
             'disclosure':'A/H身份未核实，已暂停估价；不能把H股部分当作合并分母。'}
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
    if brk:
        current["kind"] = "封面核验未通过" if brk_blocked else "SEC 双类股折算"
    selected = current if _valid(current["value"]) and not hk_blocked and not brk_blocked else None
    if selected is None and not hk_profile and not brk:
        selected = next((dict(value=y.shares, source=y.sources["shares"], as_of=y.period_end.isoformat(),
                              kind="直接披露", authority="direct_disclosure", source_detail=y.sources)
                         for y in reversed(history.years) if y.period_end <= history.current_price_date and _disclosed_year(y)), None)
    if conflicts:
        selected = None
    bridge = None
    if not brk and (hk_blocked or notes.get("share_live_required")) and notes.get("share_bridge_evidence"):
        from .share_bridge import select
        bridge = select(history, _evidence(notes["share_bridge_evidence"]))
        if notes.get("share_live_required"):
            selected = None
        if bridge["status"] == "bridged":
            current_basis = bridge.get("current_basis")
            if current_basis:
                conflicts = []  # Current A/H authoritative observations were checked by select().
            checks = []
            for y in history.years:
                if not _disclosed_year(y) or y.period_end.isoformat() != bridge["observed_at"]:
                    continue
                scope = _historical_scope(y)
                expected = current_basis.get(scope) if current_basis else bridge["selected_value"] if scope in {'issued','net'} else None
                check = dict(value=y.shares, period=y.period_end.isoformat(), source=y.sources["shares"],
                             scope=scope, compared_value=expected, status="limited" if expected is None else "checked")
                if expected is not None and not isclose(y.shares, expected, rel_tol=0, abs_tol=1e-6):
                    from .share_tolerance import compare, add_candidate
                    comparison = compare(y.shares, expected, '同观察期历史股数', y.sources['shares'], y.period_end.isoformat())
                    bridge.setdefault('comparisons', []).append(comparison)
                    check['status'] = comparison['status']
                    if not comparison['accepted']:
                        conflicts.append(check)
                    else:
                        net = y.shares - current_basis['treasury'] if current_basis and scope == 'issued' else y.shares
                        add_candidate(bridge, net, y.sources['shares'], y.period_end.isoformat())
                checks.append(check)
            bridge["historical_checks"] = checks
            if conflicts:
                bridge = {**bridge, "status": "rejected", "selected_value": None,
                          "reason": "同一观察期的直接披露历史股数与桥接总股数冲突"}
        if bridge["status"] == "bridged" and not conflicts:
            # Internal, in-memory sensitivity replay only; never accepted from snapshot source_notes.
            override = getattr(history, '_share_sensitivity_value', None)
            if override is not None:
                if override not in [c['value'] for c in bridge.get('denominator_candidates', [])]:
                    raise ValueError('股数敏感性只能采用已通过相同资格门的净分母候选')
                bridge['selected_value'] = override
            selected = dict(value=bridge["selected_value"], source=bridge["source"],
                            as_of=bridge["observed_at"], kind="跨上市地直接披露",
                            authority="direct_disclosure", evidence=bridge)
    denominator = selected["value"] if bridge and selected else current["value"]
    difference = annual["value"] / denominator - 1 if _valid(denominator) and _valid(annual["value"]) else None
    unreliable = (annual["authority"] == "cross_check_only" and difference is not None
                  and abs(annual["value"] - denominator) > denominator * .10)
    reason = ("同一报告期的直接披露股数相互矛盾，需核实权威来源" if conflicts else
              bridge["reason"] if bridge else
              raw["reason"] if hk_blocked else
              raw.get("reason", "双类股证据缺失") if brk_blocked else
              "同日 SEC 封面按经济分配权折算，年度股数仅供核查" if brk else
              "缺少有效的直接披露股数；推算值不能替代权威分母" if selected is None else
              "推算或非权威股数偏差超过10%，仅降级交叉校验；按直接披露值继续估值" if unreliable else
              "直接披露股数优先；权益/BPS推算值仅作交叉校验，不参与分母选择")
    uses = dict(historical="历史EPS/BVPS保留各期披露值，不用当前股数回填；基本EPS可能为加权平均口径",
                current="已暂停：市值、当前PE/PB、TTM EPS、当前中枢价、前瞻每股估值及IRR" if selected is None else
                "市值、当前PE/PB、TTM EPS、当前中枢价与估值起始分母采用披露股数；未来摊薄另按模型逐期处理")
    if brk and selected:
        uses["current"] = "市值、当前PE/PB、TTM EPS、当前中枢价与估值起始分母采用 Class B 等价股本"
    return dict(annual=annual, current=current, relative_difference=difference,
                difference_basis="年度校验值/Class B 等价股本-1" if brk else "年度校验值/直接披露当前字段-1",
                threshold=.10, authoritative_conflicts=conflicts,
                share_source=selected["source"] if selected else current["source"],
                as_of=selected["as_of"] if selected else current["as_of"],
                disclosure="" if brk and conflicts else raw.get("disclosure", ""), bridge=bridge,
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
    if selected is not None and history.company.key == "BRK-B":
        text = basis["uses"]["current"] + "，未核实至报价日"
        detail = dict(detail, display_text=basis["disclosure"] + " " + json.dumps(detail, ensure_ascii=False))
    elif selected is not None:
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
    item = dict(code="A02", severity="error" if selected is None else "warning",
                action="pause_valuation" if selected is None else "use_disclosed_shares",
                status=basis["status"], trigger="authoritative_conflict" if basis["status"] == "conflict" else
                "authoritative_missing" if selected is None else "derived_discrepancy" if basis["status"] == "cross_check_unreliable" else "authority_priority",
                user_text=text, reason=basis["reason"], source=source,
                source_detail=detail,
                as_of=f"年度 {annual['as_of']}；直接披露报告期 {selected['as_of'] if selected else current['as_of']}",
                original_input=dict(period_end=annual, current=current), replacement_input=basis["selected_value"],
                affected=["市值", "当前PE/PB", "TTM EPS", "当前中枢价", "每股估值", "IRR"],
                share_basis=basis, policy="XBorder 股数权威分级 v2 / 2026-12-02（用户指定；10%仅为推算校验降级门槛）")
    if basis["bridge"]:
        bridge = basis["bridge"]
        original = bridge.get("original", {})
        if selected:
            text = (f"股数已桥接：官方股份与 {bridge['a_listing']} 交叉核验后采用净分母 {selected['value']:,.0f} 股"
                    f"（官方观察日 {selected['as_of']}）；原 HK_SHARES={original.get('value'):,.0f} 仅为 H 股部分，不能作合并分母。")
            if basis["status"] == "cross_check_unreliable":
                text += f" 推算校验差异 {abs(basis['relative_difference']):.1%}，仅降级核查。"
        else:
            text = f"股数桥接未采用：{bridge['reason']}；原 HK_SHARES 不能作合并分母，已暂停估价。"
        if bridge.get("automatic"):
            auto = bridge["automatic"]
            current_basis = bridge.get("current_basis") or {}
            if selected:
                mode = "自动取证失败、采用人工核验回执" if auto.get("mode") == "manual_fallback" else "请求时自动抓取港交所官方股份证据"
                text = (f"{mode}：当前估值分母 {selected['value']:,.0f} 股（官方观察日 {selected['as_of']}）；"
                        f"官方净股数 {current_basis.get('net', selected['value']):,.0f}＝已发行 {current_basis.get('issued', selected['value']):,.0f} − 库存 {current_basis.get('treasury', 0):,.0f}；"
                        "历史EPS采用各期加权平均流通股口径、BVPS保留各财报时点口径，不以当前净股数回填。")
                text += " " + bridge["change_check"] + "。"
                if any(c["status"] == "limited" for c in bridge.get("historical_checks", [])):
                    text += " 同日历史股数口径不明或为期间加权平均，未与当前净分母强行比较；仅限制该历史校验。"
                seconds = (auto.get("budget") or {}).get("seconds")
                if seconds:
                    text += f" 自动取证按{seconds}秒预算在请求、数据块及逐页解析边界检查；单页解析不可中断，不保证硬墙钟上限（12MB/30页限制）。"
            else:
                text = f"官方股份取证未通过：{bridge['reason']}；当前估值已暂停，历史EPS/BVPS原披露值保留。"
        identities=bridge.get('identity_records') or []
        if len(identities)==1:
            a=identities[0]
            text+=f" A/H识别依据：A代码 {a.get('SECUCODE','未知')}，机构代码 {a.get('ORG_CODE','未知')}，法定名称 {a.get('ORG_NAME','未知')}。"
        excluded=bridge.get('official',{}).get('monthly',{}).get('excluded_classes',[])
        if excluded:text+=' 官方月报优先股期初/期末已发行及库存均明确为零；其授权股本未计入普通股分母。'
        item.update(bridge=bridge, policy=bridge["policy"], user_text=text,
                    status="bridged" if selected else basis["status"],
                    action="bridge_disclosed_shares" if selected else "pause_valuation",
                    trigger="verified_ah_bridge" if selected else "bridge_rejected",
                    source=selected["source"] if selected else original.get("source", "未知"),
                    as_of=selected["as_of"] if selected else "未知",
                    source_detail={"status": bridge["status"], "bridge": bridge,
                                   "display_text": text + " " + json.dumps(bridge, ensure_ascii=False)})
        if selected:
            from .share_tolerance import disclosure
            note = disclosure(bridge)
            if note:
                item['user_text'] += ' ' + note + '。'
                item['policy'] += '；' + bridge['tolerance_policy']
                item['source_detail']['display_text'] = item['user_text'] + ' ' + json.dumps(bridge, ensure_ascii=False)
    return item
