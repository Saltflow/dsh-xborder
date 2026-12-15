"""Dated F10 borrowing receipts; missing or ambiguous liabilities are not zero."""
import json
import re
from math import isfinite

GENERAL = ("SHORT_LOAN", "LONG_LOAN", "BOND_PAYABLE", "SHORT_BOND_PAYABLE",
           "NONCURRENT_LIAB_1YEAR", "LEASE_LIAB")
TEMPLATES = {
    "GBALANCE": GENERAL,
    "BBALANCE": ("LOAN_PBC", "BORROW_FUND", "SELL_REPO_FINASSET", "BOND_PAYABLE",
                 "CD_NOTE_PAYABLE", "DEPOSIT_CERTIFICATE", "LEASE_LIAB"),
    "IBALANCE": ("SHORT_LOAN", "LONG_LOAN", "BORROW_FUND", "SELL_REPO_FINASSET",
                 "BOND_PAYABLE", "LEASE_LIAB"),
}
NAMES = dict(zip(GENERAL, ("短期借款", "长期借款", "应付债券", "应付短期债券",
                          "一年内到期非流动负债", "租赁负债")))
NAMES.update(LOAN_PBC="向中央银行借款", BORROW_FUND="拆入资金", SELL_REPO_FINASSET="卖出回购金融资产款",
             CD_NOTE_PAYABLE="应付存款证及票据", DEPOSIT_CERTIFICATE="同业存单", LEASE_LIAB="租赁负债")
# Codes are layout-specific, never ticker-specific. Names must agree if supplied.
HK_CODES = {
    "004011010": "短期贷款", "004020001": "长期贷款",
    "004011006": "融资租赁负债(流动)", "004020005": "融资租赁负债(非流动)",
    "003007010": "银行贷款及透支", "003015001": "长期银行贷款",
    "003007006": "融资租赁负债(流动)", "003015005": "融资租赁负债(非流动)",
}
DEBT_NAMES = {"短期借款", "长期借款", "短期贷款", "长期贷款", "银行贷款及透支", "长期银行贷款",
              "应付债券", "已发行债券", "同业存单", "拆入资金", "向中央银行借款",
              "租赁负债", "融资租赁负债", "一年内到期的非流动负债", "一年内到期非流动负债"}
EXCLUSION_REASON = "名称/代码未确认有息融资属性；不计入已明确融资科目合计，未认定为零"


def wide_components(row, kind, columns):
    common = "STAFF_SALARY_PAYABLE TAX_PAYABLE DEFER_TAX_LIAB PREDICT_LIAB DERIVE_FINLIAB"
    if kind == "GBALANCE":
        names = (common + " ADVANCE_RECEIVABLES CONTRACT_LIAB ACCEPT_DEPOSIT_INTERBANK CURRENT_LIAB_OTHER"
                 " OTHER_CURRENT_LIAB LONG_PAYABLE SPECIAL_PAYABLE DEFER_INCOME OTHER_NONCURRENT_LIAB"
                 " NONCURRENT_LIAB_OTHER LONG_STAFFSALARY_PAYABLE").split()
        names += ["NOTE_ACCOUNTS_PAYABLE"] if number(row.get("NOTE_ACCOUNTS_PAYABLE")) is not None else ["NOTE_PAYABLE", "ACCOUNTS_PAYABLE"]
        names += ["TOTAL_OTHER_PAYABLE"] if number(row.get("TOTAL_OTHER_PAYABLE")) is not None else ["OTHER_PAYABLE", "INTEREST_PAYABLE", "DIVIDEND_PAYABLE"]
        if number(row.get("CURRENT_LIAB_OTHER")) is None:
            names.append("ACCRUED_EXPENSE")
        names += ["FVTPL_FINLIAB"] if number(row.get("FVTPL_FINLIAB")) is not None else ["TRADE_FINLIAB_NOTFVTPL", "TRADE_FINLIAB", "APPOINT_FVTPL_FINLIAB"]
    else:
        names = (common + " IOFI_DEPOSIT ACCEPT_DEPOSIT OUTWARD_REMIT OTHER_LIAB LIAB_OTHER"
                 " INTEREST_PAYABLE DIVIDEND_PAYABLE AMORTIZE_COST_FINLIAB HOLDSALE_LIAB").split()
        # FVTPL_FINLIAB is the total; trading/designated fields may be subitems.
        names += ["FVTPL_FINLIAB"] if number(row.get("FVTPL_FINLIAB")) is not None else ["TRADE_FINLIAB_NOTFVTPL", "TRADE_FINLIAB", "APPOINT_FVTPL_FINLIAB"]
        if kind == "IBALANCE":
            names += "ACCOUNTS_PAYABLE ADVANCE_PREMIUM REFUND_CAPITAL_DEPOSIT INSURANCE_CONTRACT_LIAB REINSURANCE_CONTRACT_LIAB INSURED_DEPOSIT_INVEST POLICY_BONUS_PAYABLE REINSURE_PAYABLE COMPENSATE_PAYABLE IND_ACC_LIAB".split()
    return {k: number(row[k]) for k in dict.fromkeys([*columns, *names]) if number(row.get(k)) is not None}


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
        return value if isfinite(value) and value >= 0 else None
    except (ValueError, TypeError):
        return None


def receipt(items, source, period, reason="", *, zero_proof=None, unresolved=None, excluded=None):
    unresolved = unresolved or []
    debt = None if reason or unresolved else sum(x["amount"] for x in items) if items else None
    if debt is None and not reason and not unresolved and zero_proof:
        debt = 0.0
    if debt is None and not reason:
        reason = "借款科目缺失、金额无效或有息属性无法确认"
    status = "debt_unavailable" if debt is None else "debt_zero" if debt == 0 else "debt_known"
    if excluded and status == "debt_known":
        reason = "已明确的借款、债券及租赁科目合计；有息属性未确认的科目已排除"
    return dict(status=status, value=debt, items=items, unresolved=unresolved, excluded=excluded or [],
                reason=reason or ("完整负债勾稽确认无有息负债" if debt == 0 else "已列示借款、债券及租赁科目合计"),
                source=source, period_end=period or "未知", zero_proof=zero_proof,
                policy="F10明确融资科目口径 v2 / 2026-12-05；排除客户及同业存款、保险合同负债；不使用总负债替代；歧义项排除并披露，不因其存在否定明确科目合计")


def wide_debt(row, template, failure=""):
    kind = template.rsplit("_", 1)[-1]
    columns = TEMPLATES.get(kind)
    source = dict(table=template, **row.get("_balance_source", {}))
    source.update(notice_date=str(row.get("NOTICE_DATE") or "未知")[:10])
    reason = failure
    if source.get("stale") or source.get("refresh_failed"):
        reason = "资产负债表过期或刷新失败，未沿用缓存债务"
    if columns is None:
        return receipt([], source, row.get("REPORT_DATE"), "有息负债模板尚未核实")
    missing = [k for k in columns if k not in row]
    items = [dict(code=k, name=NAMES.get(k, k), amount=number(row[k]))
             for k in columns if k in row and number(row[k]) is not None]
    invalid = [k for k in columns if row.get(k) not in (None, "", "-", "--") and number(row[k]) is None]
    # These can be bond subcomponents. Never add them on top of a bond total.
    ambiguous = [k for k in ("SUBBOND_PAYABLE", "PERPETUAL_BOND_PAYBALE") if number(row.get(k)) not in (None, 0)]
    if kind == "GBALANCE" and number(row.get("FVTPL_FINLIAB")) is None and all(
            number(row.get(k)) is not None for k in ("TRADE_FINLIAB_NOTFVTPL", "TRADE_FINLIAB")):
        ambiguous += ["TRADE_FINLIAB_NOTFVTPL", "TRADE_FINLIAB"]
    if kind == "BBALANCE" and sum(number(row.get(k)) is not None and number(row.get(k)) > 0
                                  for k in ("CD_NOTE_PAYABLE", "DEPOSIT_CERTIFICATE")) > 1:
        ambiguous += ["CD_NOTE_PAYABLE", "DEPOSIT_CERTIFICATE"]
    if missing or invalid or ambiguous:
        reason = reason or f"债务字段缺失/无效/可能重叠：{missing + invalid + ambiguous}"
    components = wide_components(row, kind, columns)
    total = number(row.get("TOTAL_LIABILITIES"))
    reconciled = total is not None and abs(total - sum(components.values())) <= .02
    if not reconciled:
        reason = reason or "负债明细未与合计完整勾稽；空白借款字段的含义不能确认"
    proof = None
    if not reason and not any(x["amount"] for x in items):
        # Existing disjoint industrial liability reconciliation, never total liabilities as debt.
        if reconciled:
            proof = dict(total_liabilities=total, components=components)
        if not proof:
            reason = "零值或空债务字段不足以确认无债务；缺少完整非借款负债勾稽"
    excluded = [dict(code=k, name=n, amount=number(row[k]), reason=EXCLUSION_REASON)
                for k, n in (("NOTE_PAYABLE", "应付票据"), ("LONG_PAYABLE", "长期应付款"),
                             ("TRADE_FINLIAB_NOTFVTPL", "交易性金融负债；仅参与负债勾稽"))
                if number(row.get(k)) not in (None, 0)]
    if excluded and proof:
        proof, reason = None, "无正额明确有息科目，且存在有息属性未确认的排除项；不能确认零债务"
    result = receipt(items, source, str(row.get("REPORT_DATE") or "未知")[:10], reason,
                     zero_proof=proof, excluded=excluded)
    result["null_fields"] = [k for k in columns if k in row and row[k] in (None, "", "-", "--")]
    result.update(missing_fields=missing, invalid_fields=invalid, conflicting_fields=ambiguous)
    result["reconciliation"] = dict(complete=reconciled, total=total, components=components)
    return result


def long_debt(balance):
    evidence = getattr(balance, "evidence", {})
    rows = getattr(balance, "rows", [])
    source = {k: v for k, v in evidence.items() if k != "raw_values"}
    reason = "" if evidence.get("status") == "ok" and rows else evidence.get("reason") or "资产负债表缺失或来源不可用"
    if evidence.get("complete") is not True:
        reason = reason or "资产负债表分页不完整，不能确认全部债务"
    # Verify disjoint current/noncurrent leaves; a deleted loan row must fail too.
    prefixes = {str(r.get("STD_ITEM_CODE", ""))[:3] for r in rows}
    groups = {"004": ("004011", "004020"), "003": ("003007", "003015")}.get(next(iter(prefixes)) if len(prefixes) == 1 else "")
    reconciled = bool(groups)
    for prefix in groups or ():
        group = {str(r.get("STD_ITEM_CODE")): r for r in rows if str(r.get("STD_ITEM_CODE", "")).startswith(prefix)}
        total = number(group.get(prefix + "999", {}).get("AMOUNT"))
        leaves = [number(r.get("AMOUNT")) for k, r in group.items() if k != prefix + "999"]
        reconciled &= total is not None and abs(total - sum(v for v in leaves if v is not None)) <= .02
    if not reconciled:
        reason = reason or "负债长表模板未核实或明细未与流动/非流动合计完整勾稽"
    items, unresolved, excluded, seen = [], [], [], {}
    for row in rows:
        code, name = str(row.get("STD_ITEM_CODE") or ""), str(row.get("ITEM_NAME") or "")
        amount = number(row.get("AMOUNT"))
        normalized = name.replace("（", "(").replace("）", ")").replace(" ", "")
        base = re.sub(r"\((?:非流动|流动)\)$", "", normalized)
        matched = base in DEBT_NAMES or code in HK_CODES
        if code in HK_CODES and normalized and normalized != HK_CODES[code]:
            reason = "科目名称与代码映射冲突"
        item = dict(code=code, name=name or HK_CODES.get(code, "未知"), amount=amount)
        if matched:
            if code in seen:
                if seen[code] != item:
                    reason = "重复债务科目冲突"
                continue
            seen[code] = item
            if amount is None:
                unresolved.append(item)
            else:
                items.append(item)
        elif amount not in (None, 0) and (any(w in normalized for w in ("借款", "贷款", "债券", "租赁负债", "应付票据", "长期应付款"))
                                            and not any(w in normalized for w in ("应收", "资产", "贷款及垫款"))):
            excluded.append(dict(**item, reason=EXCLUSION_REASON))
    # Aggregate and detailed borrowing lines cannot both enter the sum.
    if any(x["name"] in ("借款合计", "贷款合计", "租赁负债") for x in items) and len(items) > 1:
        reason = reason or "借款汇总与明细并列，无法排除重复计算"
    proof = None
    if not any(x["amount"] for x in items) and not unresolved and not reason:
        total = next((number(r.get("AMOUNT")) for r in rows if r.get("ITEM_NAME") == "总负债"), None)
        # Only an explicit zero total proves no debt without a verified leaf taxonomy.
        if excluded:
            reason = "无正额明确有息科目，且存在有息属性未确认的排除项；不能确认零债务"
        elif items and reconciled:
            proof = "明确列示借款为0且流动/非流动负债明细完整勾稽"
        elif total == 0:
            proof = "完整资产负债表披露总负债为0；仅用于零债务证明"
        else:
            reason = "未命中借款科目且非借款负债未完整勾稽；不能确认债务为0"
    return receipt(items, source, evidence.get("period_end"), reason, zero_proof=proof,
                   unresolved=unresolved, excluded=excluded)


def debt_used_by_model(model=None, panel=None, project_overrides=None):
    """Use the selected cash/financing contract, never the issuer's industry."""
    model, panel = model or {}, panel or {}
    projections = list(model.get("projections", {}).values())
    if projections:
        return any(p.cash_flow_basis == "fcff" or p.terminal_mode == "nuclear_lifecycle" for p in projections)
    if "debt_used_by_model" in model:
        return model["debt_used_by_model"]
    profile = model.get("profile") or panel.get("profile")
    if profile in ("oil_gas", "nuclear", "nuclear_platform"):
        return True
    if profile in ("coal", "mineral_mining"):
        key = "coal_reserve_inputs" if profile == "coal" else "mineral_reserve_inputs"
        tier = panel.get("tier2", {})
        scenarios = project_overrides or model.get("project_overrides") or {}
        return any((scenarios.get(s, {}).get(key) or tier.get(key) or {}).get("basis") == "fcff_total"
                   for s in ("low", "base", "high"))
    return False


def debt_caveat(history, debt_used=False):
    year = history.latest
    raw = year.sources.get("debt_evidence")
    if not raw:
        eastmoney = "eastmoney" in str(history.source_notes).lower() or "eastmoney" in str(year.sources).lower()
        if not eastmoney or year.debt is not None:
            return []
        detail = receipt([], dict(table="Eastmoney F10（旧快照）"), year.period_end.isoformat(),
                         "旧快照缺少有息负债及科目证据，请重新获取资料")
    else:
        detail = json.loads(raw)
    unavailable = detail["status"] == "debt_unavailable"
    net = year.debt - year.cash if year.debt is not None and year.cash is not None else None
    items = "；".join(f"{x['name']}[{x['code']}]={x['amount']:g}" for x in detail["items"])
    def display(value):
        return "不可得" if value is None else f"{value:g}"
    text = f"使用截至{detail['period_end']}的资产负债表：现金={display(year.cash)}，有息负债={display(year.debt)}，净债务={display(net)}（财报币）。"
    text += f" 命中科目：{items or '无'}。{detail['reason']}。"
    if detail["unresolved"]:
        text += " 待确认科目：" + "；".join(f"{x['name']}[{x['code']}]={x['amount']}" for x in detail["unresolved"]) + "。"
    if detail.get("excluded"):
        text += " 排除科目：" + "；".join(
            f"{x['name']}[{x['code']}]={display(x['amount'])}（{x['reason']}）" for x in detail["excluded"]) + "。"
        text += " 债务及净债务仅按明确融资科目计算，排除项若实际有息将使该口径低估债务。"
        text += ("本模型使用该债务口径，可能影响融资现金流或使扣净债务后的估值偏高。" if debt_used else
                 "本模型不使用债务或净债务计算价格，排除项不影响本次出价。")
    text += " 空白科目未认定为零；债务为已列示融资科目口径，不包含存款、保险合同负债。"
    if unavailable:
        text += ("有息负债及净债务不可得；当前模型不使用债务或净债务计算价格，继续按原股东现金流/股息模型出价；未将未知债务视为零。" if not debt_used else
                 "有息负债及净债务不可得；当前模型需要净债务扣减或债务融资计算，已暂停估价；未假设债务为0或切换模型。")
    else:
        text += " 股息/FCFE模型不再次扣除净债务；FCFF模型扣除一次。"
    return [dict(code="D01", severity="error" if unavailable and debt_used else "warning",
                 action="pause_valuation" if unavailable and debt_used else "disclose_debt",
                 debt_status=detail["status"].removeprefix("debt_"), debt_used_by_model=debt_used,
                 status=detail["status"], trigger=detail["reason"], user_text=text, reason=detail["reason"],
                 original_input=detail, replacement_input=None, source=detail["source"].get("table", "Eastmoney F10"),
                 as_of=detail["period_end"], affected=["有息负债", "净债务"]
                 + (["债务融资现金流或净债务扣减", "每股估值"] if debt_used else []))]
