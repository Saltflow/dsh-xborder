"""User-authorized research defaults, with evidence and cash adjustments kept separate."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .reit_math import number
from .reit_metrics import plus_years
from .reit_adjustments import adjustment_items, adjustment_coverage

RESEARCH = "研究假设（用户授权的默认条件估算，可覆盖；非已核事实）"


def cash_reference(data, evidence):
    periods = sorted((p for p in data.periods if p.complete_quarter and p.available is not None
                      and p.shares and p.basis == "single_quarter" and p.end <= data.as_of
                      and p.disclosed <= data.as_of), key=lambda p: p.end)
    if not periods:
        return None, {}, []
    scope = periods[-1].asset_scope
    selected = [p for p in periods if p.asset_scope == scope and scope not in ("mixed", "unverified")][-4:]
    if not selected or any(date.fromisoformat(a.end) + timedelta(days=1) != date.fromisoformat(b.start)
                           for a, b in zip(selected, selected[1:])):
        return None, {}, ["缺连续同资产范围现金期间，未强行拼接"]
    details = {p["end"]: p for p in evidence.get("periods", [])}
    rows, gaps = [], []
    for period in selected:
        detail = details.get(period.end, {})
        bridge = detail.get("bridge") or ""
        raw = number(period.available)
        items = adjustment_items(detail)
        def total(*categories):
            return sum(number(item["amount"]) for item in items
                       if item["category"] in categories and item.get("amount") is not None)
        opening = max(0, total("opening_cash"))
        reserve = total("reserve_release", "reserve_build")
        prior = total("prior_available")
        adjusted = raw - opening
        treatment = "仅剔除可识别期初现金调增；预留释放与购置/费用/营运资金调整保留原有净额，不单边剔除"
        if adjusted <= 0 and opening > 0 and reserve < 0 and prior < 0:
            adjusted -= reserve + prior
            treatment = "剔除期初现金、前期可供分配；支出预留按存量锁定资金处理，不逐季整笔重复"
            gaps.append("支出预留含维护/费用且未拆分；未另扣其未来经常部分，可能高估；低置信度")
        if not bridge:
            gaps.extend(detail.get("normalization_gaps") or
                        [f"{period.start}至{period.end} 缺字段 bridge（完整调整桥）"])
            gaps.append("缺完整调整桥：假设报告可供分配可重复，低置信度")
        if any(item["unclassified_adjustment"] for item in items):
            treatment += "；未分类金额保留原桥净额，不按期初现金扣除"
            gaps.append(f"{period.end}含未分类调整行，保留原桥净额；经常性待核，低置信度")
        rows.append({"start": period.start, "end": period.end, "shares": period.shares,
                     "unadjusted": raw, "adjusted": adjusted, "difference": raw - adjusted,
                     "opening_cash_removed": opening, "reserve_adjustment": reserve,
                     "prior_available": prior, "treatment": treatment, "source": period.source,
                     "adjustment_items": items, "adjustment_coverage": adjustment_coverage(items)})
    days = (date.fromisoformat(selected[-1].end) - date.fromisoformat(selected[0].start)).days + 1
    scale = 1 if len(selected) == 4 else 365 / days
    raw_annual = sum(r["unadjusted"] / r["shares"] for r in rows) * scale
    adjusted_annual = sum(r["adjusted"] / r["shares"] for r in rows) * scale
    recurring = {"per_unit": sum(r["adjusted"] / r["shares"] for r in rows),
                 "start": selected[0].start, "end": selected[-1].end,
                 "basis": "ttm" if len(selected) == 4 else "annualized",
                 "source": {"label": RESEARCH, "periods": [p.source for p in selected]}}
    comparison = {"unadjusted_annual_per_unit": raw_annual,
                  "adjusted_annual_per_unit": adjusted_annual,
                  "difference_per_unit": raw_annual - adjusted_annual,
                  "period_start": selected[0].start, "period_end": selected[-1].end,
                  "confidence": "low", "estimated": True, "adjustments": rows}
    return recurring, comparison, gaps



def project_weight_evidence(data):
    """Curated source observations are inputs, not ticker-specific valuation rules."""
    import csv
    from .config import MANUAL_DIR

    path = MANUAL_DIR / "reit_project_weights.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["code"] == data.fund.code and r["disclosed"] <= data.as_of]
    if not rows:
        return []
    latest = max(r["disclosed"] for r in rows)
    rows = [r for r in rows if r["disclosed"] == latest]
    if set(r["name"] for r in rows) != set(data.rights.projects) or len(rows) != len(data.rights.projects):
        return []
    if any(b["date"] > rows[0]["observed"] for b in data.breakpoints if b["kind"] == "asset_consolidation"):
        return []
    if len({(r["basis"], r["observed"]) for r in rows}) != 1 or any(not r["source_url"] for r in rows):
        raise ValueError("project weight evidence must have comparable dates, basis and source")
    values = [number(r["value"]) for r in rows]
    if min(values) <= 0:
        raise ValueError("project weight observations must be positive")
    return [{"name": r["name"], "rights_end": r["rights_end"], "weight": value / sum(values),
             "weight_basis": r["basis"], "raw_weight_value": value, "other_rights_end": r["other_rights_end"],
             "source": {k: r[k] for k in ("source_url", "page", "observed", "disclosed", "sha256", "note")}}
            for r, value in zip(rows, values)]


# 已保存合同摘要中的项目简称对应；仅核对实体，不包含期限或估值规则。
PROJECT_TERM_ALIASES = {
    "富川协合朝东风电场工程项目": "朝东风电项目",
    "富川协合石家风电场工程项目": "石家风电项目",
    "中机国能六师北塔山牧场100兆瓦风电项目": "北塔山风电项目",
}


def project_term_coverage(data, sourced_projects):
    """Match disclosed dates to projects; a date set alone proves no coverage."""
    names = list(dict.fromkeys(name for name in data.rights.projects if name))
    known = []
    for term in data.rights.terms:
        for clause in re.split(r"[；;。]", term):
            if not any(word in clause for word in ("到期", "届满", "设计寿命")):
                continue
            for match in re.finditer(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", clause):
                prefix = re.split(r"[，,]", clause[:match.start()])[-1]
                matched = [name for name in names if name in prefix or
                           (PROJECT_TERM_ALIASES.get(name) and PROJECT_TERM_ALIASES[name] in prefix)]
                project = names[0] if len(names) == 1 else matched[0] if len(matched) == 1 else None
                y, m, d = match.groups()
                known.append({"project": project, "rights_end": date(int(y), int(m), int(d)).isoformat(),
                              "term_verified": bool(project and data.rights.source.get("url")),
                              "source": data.rights.source, "basis": clause,
                              "project_alias": PROJECT_TERM_ALIASES.get(project)})
    for project in sourced_projects:
        source = project.get("source") or {}
        for field in ("rights_end", "other_rights_end"):
            if project["name"] in names and project.get(field):
                known.append({"project": project["name"], "rights_end": project[field],
                              "term_verified": bool(source.get("url") or source.get("source_url")),
                              "source": source, "basis": "有来源的项目期限记录：" + field})
    coverage = [{"project": name, "term_verified": any(
        r["project"] == name and r["term_verified"] for r in known)} for name in names]
    return known, coverage


def research_defaults(data, evidence, overrides):
    """No ticker/model table: contracts, rights summaries and quarters drive defaults."""
    contract = re.fullmatch(r"(\d+)年", data.fund.contract_term or "")
    contract_end = plus_years(data.fund.founded, int(contract.group(1))) if contract and data.fund.founded else None
    rights = []
    for term in data.rights.terms:
        if any(word in term for word in ("到期", "届满", "设计寿命")):
            for y, m, d in re.findall(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", term):
                rights.append(date(int(y), int(m), int(d)).isoformat())
    sourced_projects = evidence["project_weights"] if "project_weights" in evidence else project_weight_evidence(data)
    known_rights, project_terms = project_term_coverage(data, sourced_projects)
    unverified_projects = [p["project"] for p in project_terms if not p["term_verified"]]
    all_verified = bool(project_terms) and not unverified_projects
    verified_dates = [r["rights_end"] for r in known_rights if r["term_verified"]]
    rights.extend(p["rights_end"] for p in overrides.get("projects", []))
    rights.extend(p["other_rights_end"] for p in sourced_projects if p["other_rights_end"])
    rights = sorted(set(rights))
    ends = [d for d in [contract_end, *rights] if d]
    stress_end = min(ends) if ends else None
    all_before = bool(all_verified and verified_dates and contract_end and max(verified_dates) < contract_end)
    horizon = max(verified_dates) if all_before else contract_end
    rule = "latest_asset_expiry" if all_before else "fund_contract"
    weighted = overrides.get("projects", sourced_projects if all_verified else [])
    if weighted and overrides.get("term_basis", "auto") != "contract":
        horizon = max(min(p["rights_end"], contract_end) for p in weighted) if contract_end else None
        rule = "project_weighted"
    elif overrides.get("term_basis") == "contract":
        horizon, rule = contract_end, "fund_contract"
    recurring, comparison, gaps = cash_reference(data, evidence)
    if unverified_projects:
        gaps.append("项目期限未核实：" + "、".join(unverified_projects) + "；默认采用合同期，不能用已知日期代表全部资产")
    elif not project_terms:
        gaps.append("项目清单未核实；默认采用合同期，不能确认全部资产期限")
    default = {"payout": 0.9, "growth": 0.0, "payment_schedule": "quarter_end", "term_basis": "auto",
               "payment_lag_days": 0, "record_lag_days": 0,
               "buy_fee": 0, "buy_fixed_fee": 0, "sell_fee": 0, "sell_fixed_fee": 0,
               "fee_source": RESEARCH + "；费用未核，零费用税前比较",
               "cash_sustainability_source": RESEARCH + "；调整后已实现现金按指定增长率延续",
               "exit_discount_rate": 0.06, "exit_discount_source": RESEARCH + "；独立退出折现率",
               "sale_allowed_source": RESEARCH + "；假设五年后可出售基金份额，未预测流动性折价",
               "liquidation": {"asset_recovery_per_unit": 0, "opening_distributable_cash_per_unit": 0,
                               "debt_and_cost_per_unit": 0, "source": RESEARCH}}
    if horizon:
        default["projects"] = [{"name": "基金整体现金流", "rights_end": horizon, "weight": 1,
                                "source": {"contract": data.fund.source, "rights_summary": data.rights.source,
                                           "label": RESEARCH}}]
    if recurring:
        default["recurring_cash"] = recurring
    if rule == "project_weighted":
        default["projects"] = weighted
    effective = {**default, **overrides}
    if "liquidation" in overrides:
        effective["liquidation"] = {**default["liquidation"], **overrides["liquidation"]}
    if rule != "project_weighted":
        gaps.append("未做项目级拆分；按基金整体、合同期截断" if rule == "fund_contract" else
                    "未做项目级拆分；全部已披露资产期限早于合同，基金整体改按项目最晚到期截断；较早到期项目现金未拆减，可能高估")
    else:
        gaps.append("按有来源的项目权重分段退出；面积/评估值/收入为现金贡献代理，不是已核净现金权重")
        for project in sourced_projects:
            if project["other_rights_end"]:
                gaps.append(f"{project['name']}其他权利至{project['other_rights_end']}但现金权重未拆；加权代理随主体{project['rights_end']}停止，合同期对照另列")
    if not rights:
        gaps.append("土地/设备期限未核：以合同期限作为研究假设，可能高估实际可持续期限")
    if "debt_and_cost_per_unit" not in overrides.get("liquidation", {}):
        gaps.append("未计清算成本，可能高估；未核剩余债务不等于已证实为零")
    if effective["liquidation"]["asset_recovery_per_unit"] > 0:
        effective["liquidation"].setdefault("legal_realization_source", RESEARCH + "；用户提供评估值，仅假设可实现，非法律结论")
        gaps.append("用户覆盖正残值；包含与零回收/无偿受让基准冲突的估值假设，非已核处置权利")
    metadata = {key: {"label": RESEARCH, "origin": "user_override" if key in overrides else "default",
                      "value": value} for key, value in effective.items()}
    metadata["term_rule"] = {"label": RESEARCH, "contract_end": contract_end, "asset_dates": rights,
        "default_horizon": horizon, "rule": rule, "all_assets_before_contract": all_before,
        "horizon_rule": rule, "known_rights": known_rights, "project_terms": project_terms,
        "unverified_projects": unverified_projects, "all_project_terms_verified": all_verified,
        "verification_scope": "期限记录与项目逐一对应；不代表原始合同或续期权已核实",
        "stress_horizon": stress_end, "stress_has_asset_evidence": bool(rights),
        "reason": "有来源权重优先分段；全部项目期限已核实且均早于合同才用最晚到期；部分核实用合同；最早已知期限仅压力情景"}
    metadata["cash_normalization"] = {"label": RESEARCH, "comparison": comparison, "limitations": gaps[:]}
    for key, value in effective["liquidation"].items():
        metadata["liquidation." + key] = {"label": RESEARCH, "value": value,
            "origin": "user_override" if key in overrides.get("liquidation", {}) else "default"}
    metadata["cash_calendar"] = {"label": RESEARCH,
        "rule": "首笔下一季末按完整季度金额；尾段按实际天数/365；已公告有权领取现金另列，不重复预测其收益期"}
    return effective, metadata, comparison, gaps
