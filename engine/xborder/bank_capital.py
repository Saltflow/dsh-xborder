"""Small, disclosed capital ceiling; not a regulatory capital forecast."""
from math import isfinite

from .shares import share_basis
from .util import parse_date

POLICY = "XBorder 银行资本约束 v2 / 2026-12-04（研究假设；用户指定公式）"
CET1_FLOOR = .085
SOURCE = "Eastmoney F10 RPT_F10_FINANCE_MAINFINADATA"
ISSUE_LABELS = dict(missing="缺失", invalid="无效值", refresh_failed="来源刷新失败", stale="来源过期",
                    unknown_source_or_date="来源或日期未知", future="晚于报价日")


def observation(row, field, ratio=False):
    raw = row.get(field)
    try:
        value = float(raw) if raw is not None and not isinstance(raw, bool) else None
    except (ValueError, TypeError):
        value = None
    valid = value is not None and isfinite(value)
    return dict(value=value / 100 if valid and ratio else value if valid else None,
                raw_value=raw, field=field, source=SOURCE,
                as_of=str(row.get("REPORT_DATE") or "未知")[:10],
                notice_date=str(row.get("NOTICE_DATE") or "未知")[:10],
                update_date=str(row.get("UPDATE_DATE") or "未知")[:10],
                origin=row.get("_source", {}), status="observed" if valid else "missing" if raw in (None, "", "--") else "invalid")


def inputs_from_row(row):
    return dict(cet1=observation(row, "HXYJBCZL", True),
                tier1=observation(row, "FIRST_ADEQUACY_RATIO", True),
                roe=observation(row, "ROEJQ", True),
                basic_eps=observation(row, "EPSJB"), diluted_eps=observation(row, "EPSXS"),
                rwa_growth=dict(value=None, status="missing", field=None, source=SOURCE,
                    as_of=str(row.get("REPORT_DATE") or "未知")[:10],
                    reason="现有接口未提供已核验的同口径RWA增速字段，未用收入或总资产冒充"))


def _issue(obs, quote):
    origin = obs.get("origin") or {}
    if origin.get("refresh_failed"):
        return "refresh_failed"
    if origin.get("stale"):
        return "stale"
    if not obs or obs.get("status") == "missing":
        return "missing"
    value = obs.get("value")
    if obs.get("status") != "observed" or isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return "invalid"
    dates = [parse_date(obs.get(k, "")) for k in ("as_of", "notice_date", "update_date")]
    if not obs.get("source") or not quote or not all(dates):
        return "unknown_source_or_date"
    return "future" if any(d > quote for d in dates) else None


def _usable(obs, quote):
    return _issue(obs, quote) is None


def capital_context(history, panel):
    inputs = panel.get("tier2", {}).get("capital_inputs") or {}
    cet, tier, roe, rwa = (inputs.get(k, {}) for k in ("cet1", "tier1", "roe", "rwa_growth"))
    quote = history.current_price_date
    problems = []
    issues = {k: _issue(inputs.get(k, {}), quote) for k in ("cet1", "roe", "rwa_growth")}
    for key, obs in (("CET1", cet), ("ROE", roe)):
        if not quote or not _usable(obs, quote):
            problems.append(f"{key}证据不可用（{ISSUE_LABELS[_issue(obs, quote)]}）")
    if not problems and (not 0 < cet["value"] <= 1 or not -1 < roe["value"] <= 1):
        problems.append("CET1/ROE数值超出有效范围")
    if cet.get("as_of") != roe.get("as_of"):
        problems.append("CET1与ROE报告期冲突")
    if cet.get("as_of") and cet.get("as_of") != history.latest.period_end.isoformat():
        problems.append("CET1与估值基期年度不一致，不能借用旧期资本数据")
    if _usable(tier, quote) and _usable(cet, quote) and (tier["as_of"] != cet["as_of"] or cet["value"] > tier["value"]):
        problems.append("CET1与一级资本日期或数值冲突")
    rwa_missing = _issue(rwa, quote) == "missing" and rwa.get("value") is None
    if not rwa_missing and (not quote or not _usable(rwa, quote)
                            or rwa.get("as_of") != cet.get("as_of") or rwa["value"] <= -1):
        problems.append("RWA增速冲突、来源失败、过期或日期不可比；不能按缺失降级")
    reason = "；".join(problems)
    low = not problems and cet["value"] < CET1_FLOOR
    status = "unavailable" if problems else "approximated" if rwa_missing else "constrained"
    text = (f"银行资本约束已暂停估价：{reason}；未用一级资本替代CET1或工业财务代理，未保留旧价格。" if problems else
            ("RWA 未披露，资本约束按内生资本增速近似；显式期增长取请求增速与ROE×(1−派息率)的较小值，不因RWA缺失强制归零。" if rwa_missing else
             "显式期增长取请求增速、ROE×(1−派息率)、已披露RWA增速三者的最小值。")
            + (" CET1低于8.5%研究阈值，提示资本缓冲偏低；未据此另加零增长上限。" if low else "")
            + " 这是条件估值；8.5%为研究阈值，不是已核实的逐行监管要求。未预测资本补充、RWA密度或监管合规；DPS永续终值公式未变。")
    source = cet.get("source") or "银行资本来源未知"
    text += f" 资本及ROE资料截至{cet.get('as_of', '未知')}；来源：{source}；政策：{POLICY}。"
    receipt = dict(code="B01", severity="error" if problems else "warning",
        action="pause_valuation" if problems else "constrain_bank_growth", status=status,
        trigger="invalid_capital_evidence" if problems else "rwa_missing" if rwa_missing else "cet1_below_floor" if low else "capital_ceiling",
        user_text=text, reason=reason or ((rwa.get("reason") or "缺少同口径RWA增速") if rwa_missing else "规模扩张与分红竞争留存资本"),
        original_input=inputs, replacement_input=None if problems else dict(
            growth_rule="min(requested, retained)" if rwa_missing else "min(requested, retained, rwa_growth)",
            rwa_growth=None if rwa_missing else rwa["value"], cet1_warning_threshold=CET1_FLOOR),
        source=source, as_of=cet.get("as_of", "未知"), policy=POLICY, input_issues=issues,
        affected=["显式期规模增长", "利润", "DPS", "7%买入价", "隐含折现率"])
    return dict(status=status, inputs=inputs, rwa_missing=rwa_missing, low_cet1=low, caveat=receipt)


def constrain_growth(context, requested, payout):
    if context["status"] == "unavailable":
        raise ValueError(context["caveat"]["user_text"])
    if not all(isinstance(v, (float, int)) and not isinstance(v, bool) and isfinite(v) for v in (requested, payout)) or not 0 <= payout <= 1:
        raise ValueError("银行资本约束需要有限增长率及0..1的派息率，不能补零")
    retained = context["inputs"]["roe"]["value"] * (1 - payout)
    rwa = context["inputs"].get("rwa_growth", {}).get("value")
    cap = retained if context["rwa_missing"] else min(retained, rwa)
    growth = min(requested, cap)
    if growth <= -1:
        raise ValueError("资本约束后规模增速不大于-100%，已暂停估价")
    return dict(requested_growth=requested, effective_growth=growth, retained_growth=retained,
                growth_ceiling=cap, payout=payout, rwa_growth=rwa,
                rwa_exceeds_retention=None if rwa is None else rwa > retained,
                status=context["status"], policy=POLICY)


def share_receipt(history, panel):
    basis = share_basis(history)
    inputs = panel.get("tier2", {}).get("capital_inputs") or {}
    basic, diluted = inputs.get("basic_eps", {}), inputs.get("diluted_eps", {})
    valid = (_usable(basic, history.current_price_date) and _usable(diluted, history.current_price_date)
             and basic.get("as_of") == diluted.get("as_of"))
    potential = valid and 0 < diluted["value"] < basic["value"]
    text = "银行普通股分母采用已披露股数；其中已完成转股不再重复预测稀释。"
    text += (f" {basic['as_of']}基本EPS {basic['value']:g}高于稀释EPS {diluted['value']:g}，存在潜在稀释信号（可转债等，工具类型未核实）。" if potential else
             " 基本/稀释EPS未提供可确认的在途转债清单，不能据此认定无潜在稀释。")
    text += " 未核实在途转债余额、转股价及转股概率，潜在股份不计入基准；归母利润仍为普通股可分配利润代理，优先股分配未单独扣除。"
    selected = basis.get("selected_observation") or {}
    return dict(code="B02", severity="warning", action="retain_disclosed_common_shares",
        status="potential_dilution" if potential else "conversion_status_unknown", trigger="share_denominator",
        user_text=text, reason="已完成与潜在转股分开处理；不得把稀释EPS直接当作未来股数",
        original_input=dict(share_basis=basis, basic_eps=basic, diluted_eps=diluted),
        replacement_input=dict(shares=basis["selected_value"], additional_conversion_shares=None),
        source=selected.get("source", "未知"), as_of=selected.get("as_of", "未知"),
        affected=["普通股EPS", "DPS", "7%买入价", "隐含折现率"])
