"""REIT-only Markdown: no corporate valuation template or financial lookup."""
import json
from math import isclose


def attach_growth_provenance(result, request):
    """Carry UI attribution across replay; never feed metadata into valuation inputs."""
    source = request.get("growth_source")
    if source is None and "growth_sample_size" not in request:
        return result
    trend = result.get("growth_estimate") or {}
    sample = request.get("growth_sample_size")
    chosen = request.get("assumptions", {}).get("growth")
    expected = trend.get("growth_value")
    if (source != "quarterly_trend_manual" or type(sample) is not int
            or sample != trend.get("sample_size") or expected is None
            or type(chosen) not in (int, float) or not isclose(chosen, expected, rel_tol=0, abs_tol=1e-12)
            or request.get("assumptions", {}).get("growth_from_quarters")):
        raise ValueError("季报趋势来源与当前增长率/样本数不一致，请重新采用或移除来源标记")
    metadata = {"growth_source": source, "growth_sample_size": sample}
    workbench = result["workbench"]
    return {**result, **metadata, "workbench": {**workbench, "recipe": {**workbench["recipe"], **metadata}}}


def growth_source_label(result):
    origin = result.get("assumptions", {}).get("_disclosure", {}).get("growth", {}).get("origin", "default")
    if result.get("growth_source") == "quarterly_trend_manual":
        sample = result["growth_sample_size"]
        return f"季报趋势（用户手动采用，{sample} 个环比）" + (
            "；样本不足，仅作实验假设，不建议作为基准" if sample < 4 else "")
    if origin == "quarterly_trend":
        return f"季报趋势（自动采用，{result['growth_estimate']['sample_size']} 个环比）"
    return "用户" if origin == "user_override" else "默认"


def value(x, percent=False):
    return "—" if x is None else f"{x * 100:.2f}%" if percent else f"{x:.4f}"


def _primary_income(income):
    annual = income.get("annual_available", {})
    forecast = income.get("forward_12m", {})
    status = annual.get("status")
    if annual.get("rate") is not None and status in (
            "reported_ttm", "annualized_estimate", "annualized_reference"):
        row = annual
        label = "年化可供分配率（TTM）"
        if status != "reported_ttm":
            label += "（年化估算，非四季实绩）"
        else:
            label += "（估算）" if row["estimated"] else "（四季披露，非估算）"
    elif forecast.get("rate") is not None:
        row = forecast
        reason = annual.get("reason") or ("比率缺失" if annual.get("rate") is None else f"状态 {status} 不适用")
        label = f"可供分配率不可用（{reason}），改用未来12个月预测分派率（条件估算，非已实现）"
    else:
        return "**分派率主口径**　TTM 可供分配与未来12个月预测均不可用，不提供主口径分派率。"
    return (f"**分派率主口径**　{label} **{value(row['rate'], True)}**。"
            f"每份 {value(row['per_unit'])} 元，期间 {row['period_start']} 至 {row['period_end']}，"
            f"状态 `{row['status']}`。依据为{row.get('basis') or '未知（未提供依据）'}。")


def render_reit_report(result):
    from .caveats import banner
    return banner(result.get("caveats", [])) + _render_reit_body(result)


def _render_reit_body(result):
    from .fund_coverage import coverage_text
    fund = result["fund"]
    rates = result["hurdles"]["grid"]
    lines = [f"# {fund['name']}（{fund['code']}）REIT 研究", "", "## 标的与可用性", "",
             f"估值日：{result['as_of']}；状态：**{result['status']}**；现价：{value(result['price'])} 元/份。",
             f"交易所：{fund['exchange']}；成立日：{fund['founded']}；存续期：{fund['contract_term']}；当前份额：{fund['shares']}。"]
    if result.get("quality"):
        lines.append(coverage_text(result["quality"]))
    lines.append("本次使用的门槛：" + " / ".join(f"{h * 100:g}%" for h in rates) + "；" + result["hurdle_note"] + "。")
    lines.append(f"基准现金增长率：{value(result.get('assumptions', {}).get('growth'), True)}（来源：{growth_source_label(result)}）。")
    def detail(title, content):
        lines.extend(["", f"### {title}", "", "```json", json.dumps(content, ensure_ascii=False, indent=2), "```"])
    def paths(rows):
        lines.extend(["", "| 口径 | 终点 | IRR | " + " | ".join(f"{h * 100:g}% 对应价" for h in rates) + " |",
                      "|---|---|---:|" + "---:|" * len(rates)])
        for label, path in rows:
            path = path or {}
            prices = path.get("hurdle_prices") or {}
            cells = [label, path.get("horizon") or "—", value(path.get("irr"), True)]
            cells += [value((prices.get(str(h)) or {}).get("price")) for h in rates]
            lines.append("| " + " | ".join(cells) + " |")
    trend = result.get("growth_estimate")
    if trend:
        lines.extend(["", "## 零增长与季报趋势（条件估算）", "",
            f"年化趋势：{value(trend['growth_value'], True)}；有效环比 {trend['sample_size']} 个；置信度 {trend['confidence']}；{trend['period_start']} 至 {trend['period_end']}。",
            f"环比范围：{value(trend['dispersion']['min'], True)} 至 {value(trend['dispersion']['max'], True)}。",
            f"中位数年化：{value(trend['median_annualized'], True)}；几何平均年化（诊断）：{value(trend['geometric_annualized'], True)}；中位数减几何平均：{value(trend['annualized_difference'] * 100 if trend['annualized_difference'] is not None else None)} 个百分点。",
            trend['reason'] or "排除结构性环比后，以剩余环比中位数按四季复合年化；几何平均只作诊断。",
            trend['limitations']])
        if trend["outlier"]:
            lines.append("\n> **OUTLIER：" + trend["baseline_block_reason"] + "。当前基准未自动采用此趋势。**")
        lines.append(f"\n可作基准：{'是' if trend['usable_for_baseline'] else '否'}；{trend['baseline_block_reason'] or '样本门槛与异常值检查通过'}。")
        for ratio in trend["excluded_ratios"]:
            lines.append(f"\n排除环比 {ratio['from']} → {ratio['to']}：structural={ratio['structural']}；{ratio['reason']}。")
        if trend.get("confidence_downgraded"):
            lines.append(f"\n**{trend['confidence_reason']}：{trend['base_confidence']} → {trend['confidence']}。**")
        lines.extend(["", "### 调整行识别覆盖率", "", "| 季度末 | 已分类 / 总行数 | 覆盖率 |", "|---|---:|---:|"])
        for row in trend["observations"]:
            coverage = row["adjustment_coverage"]
            lines.append(f"| {row['end']} | {coverage['classified_rows']} / {coverage['total_rows']} | {value(coverage['ratio'], True)} |")
        if trend.get("unclassified_adjustments"):
            lines.extend(["", "### 未拆分科目金额（unclassified_adjustment）", "",
                          "未分类项保留原桥净额与环比并降置信度；下列金额不按已证实的期初现金扣除。系统推断保持待核。",
                          "", "| 季度末 | 未拆分金额（元，有符号） | 来源 |", "|---|---:|---|"])
            for item in trend["unclassified_adjustments"]:
                url = (item.get("source") or {}).get("url", "")
                lines.append(f"| {item['period_end']} | {item.get('amount') if item.get('amount') is not None else '待核'} | [原调整桥]({url}) |")
        if result["status"] != "unavailable":
            paths([(label, trend["scenarios"][key].get("lifecycle")) for key, label in
                   (("zero_growth", "零增长"), ("quarterly_trend", "季报趋势"))])
        if trend["baseline_selection"]["requested"] and not trend["baseline_selection"]["applied"]:
            lines.append("\n未切换基准增长，保持零增长：" + trend["baseline_selection"]["reason"] + "。")
    if result["status"] == "unavailable":
        lines.extend(["", result.get("refusal", "无完整季度，拒绝估值。"), "", _primary_income(result["income"])])
        detail("身份与募集资料来源", fund["source"])
        detail("资产与权利摘要（非合同原文）", result["rights"])
    else:
        lines.extend(["", "## 三口径分派率", "", _primary_income(result["income"]), "",
                      "| 口径 | 每份金额 | 比率 | 数据期间 | 是否估计 / 可用性 |",
                      "|---|---:|---:|---|---|"])
        for key, label in (("historical_paid", "历史实派率"), ("annual_available", "年化可供分配率"), ("forward_12m", "未来12个月预测分派率")):
            row = result["income"].get(key, {})
            if key == "historical_paid" and row.get("status") == "observed_interval_not_ttm":
                label += "（非 TTM、未年化）"
            lines.append(f"| {label} | {value(row.get('per_unit'))} | {value(row.get('rate'), True)} | {row.get('period_start')} 至 {row.get('period_end')} | {row.get('estimated')} / {row.get('status')} |")
        lines.extend(["", "历史实派仅作补充。历史不足12个月时只列观察区间实派，未年化。",
                      "", "## 期限三档与残值敏感性", ""])
        paths([("基准", result["lifecycle"])] + [(label, result["term_scenarios"].get(key, {}).get("lifecycle"))
               for key, label in (("contract_reference", "合同期参照"), ("asset_expiry_stress", "最早资产到期压力"))])
        rule = result["assumptions"]["_disclosure"]["term_rule"]
        lines.append(f"\n期限规则：{rule['rule']}；合同终点 {rule['contract_end']}；已知资产期限 {', '.join(rule['asset_dates']) or '未核'}。{rule['reason']}。")
        for scenario in result["term_scenarios"].values():
            lines.append("\n" + scenario.get("reason", ""))
        residual = result["residual_sensitivity"]
        lines.extend(["", "### residual_sensitivity：研究假设（assumption）", "", residual["note"], "", residual["cost_warning"]])
        paths([(f"期末评估值 × {key}%", item.get("lifecycle")) for key, item in residual["scenarios"].items()])
        observation = residual.get("official_appraisal") or {}
        lines.append(f"\n每份敏感性基数：{value(residual['reference_per_unit'])} 元；来源类型：{residual['origin']}；回收日：{residual['terminal_date']}。")
        if observation:
            lines.append(f"\n资产评估总额：{observation.get('asset_value')} 元；评估日：{observation.get('observed')}；换算份额：{observation.get('shares')}。")
            lines.append(f"\n[官方评估披露]({observation.get('source_url')})，第 {observation.get('page')} 页；{observation.get('note', '')}。")
        for key, item in residual["scenarios"].items():
            lines.append(f"\n{key}%：{item.get('five_year_note', item.get('reason', ''))}")
        lines.extend(["", "## 双 IRR 与 hurdle 价格（条件估算）", ""])
        paths([("基准生命周期", result["lifecycle"]), ("基准五年出售份额", result["five_year"])] +
              [(label + "五年出售份额", result["term_scenarios"].get(key, {}).get("five_year"))
               for key, label in (("contract_reference", "合同期参照"), ("asset_expiry_stress", "资产到期压力"))])
        lines.append(f"\n{result['comparison_hurdle'] * 100:g}% 为本次比较锚；价格已按所列买入费用折算，不代表保证收益。")
        lines.extend(["", "## 现金流摘要", ""])
        for key, label in (("lifecycle", "生命周期"), ("five_year", "五年持有")):
            path = result[key]
            cash = path.get("cash_summary") or {}
            lines.append(f"\n{label}：{cash.get('payments', 0)} 笔；{cash.get('first_date', '—')} 至 {cash.get('last_date', '—')}；每份期间分派合计 {value(cash.get('distributions_per_unit'))} 元；每份退出回款 {value(cash.get('exit_per_unit'))} 元。")
            if path.get("reason"):
                lines.append("\n" + path["reason"])
            if path.get("solver_status") not in ("unique", None):
                detail(label + "求解诊断与现金流", {k: path.get(k) for k in ("npv_table", "cash_flows", "solver_status")})
        lines.append("\n扩募断点：" + "；".join(f"{b['date']} / {b['kind']}" for b in result["breakpoints"]) if result["breakpoints"] else "\n未记录扩募断点。")
        cash = result["cash_basis"]
        lines.append(f"\n经常性现金期间 {cash.get('period_start')} 至 {cash.get('period_end')}；年化每份未调整 {value(cash.get('unadjusted_annual_per_unit'))}，调整后 {value(cash.get('adjusted_annual_per_unit'))}，差额 {value(cash.get('difference_per_unit'))} 元；置信度：{cash.get('confidence')}。")
        for period in result.get("calculation_evidence", {}).get("periods", []):
            source = period.get("source") or {}
            if source.get("url"):
                lines.append(f"\n[{period['end']} 季度现金披露]({source['url']})；已核前 {source.get('pages_checked')} 页，原始表格及抓取时间见 JSON。")
        lines.extend(["", "## 假设与缺口", ""])
        lines += [f"- {gap}" for gap in result["gaps"]]
        terms = result["assumptions"]
        lines.extend(["", "| 研究假设 | 数值 / 规则 |", "|---|---|"])
        for key, label in (("payout", "支付比例"), ("growth", "现金年增长"), ("exit_discount_rate", "五年退出独立折现率"), ("buy_fee", "买入费率"), ("sell_fee", "卖出费率")):
            label = "现金增长率" if key == "growth" else label
            source = f"（来源：{growth_source_label(result)}）" if key == "growth" else ""
            lines.append(f"| {label} | {value(terms[key], True)}{source} |")
        lines.append(f"| 每份固定买入 / 卖出费用 | {value(terms['buy_fixed_fee'])} / {value(terms['sell_fixed_fee'])} 元 |")
        lines.append(f"| 期末资产回收 / 留存现金 | {value(terms['liquidation']['asset_recovery_per_unit'])} / {value(result['residual'].get('retained_future_cash'))} 元/份 |")
        lines.append("\n" + terms['_disclosure']['cash_calendar']['rule'])
        for project in terms.get("projects", []):
            source = project["source"]
            lines.append(f"\n项目现金分配：{project['name']}，权重 {value(project['weight'], True)}，终点 {project['rights_end']}。")
            if isinstance(source, dict) and source.get("source_url"):
                lines.append(f"[权重来源]({source['source_url']})，第 {source.get('page')} 页；权重为现金贡献代理。")
        lines.extend(["", "### 其他敏感性（研究假设）", "", "| 变动 | 生命周期 IRR | 五年 IRR |", "|---|---:|---:|"])
        for key, label in (("growth", "增长"), ("exit_discount_rate", "退出折现率"), ("payout", "支付比例")):
            for rate, item in result["sensitivity"][key].items():
                lines.append(f"| {label} {value(float(rate), True)} | {value(item['lifecycle']['irr'], True)} | {value(item['five_year']['irr'], True)} |")
        lines.append("\n完整逐期现金流、来源校验值和可覆盖假设保留在配套 JSON 快照中。")
    lines.extend(["", "## 免责声明", "", "仅供研究，不构成投资建议。条件估算依赖所列假设，非事实或收益承诺；历史评估不保证未来可实现价值。", ""])
    return "\n".join(lines)
