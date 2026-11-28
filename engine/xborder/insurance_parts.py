"""Disclosed insurance subsidiaries, parent reconciliation and dividend attribution."""
from datetime import date
from math import isfinite

from .cashflow import anniversary_period
from .insurance_data import FIELDS, disclosed, evidence
from .model_specs import LABELS, annual
from .models import Projection, ProjectionYear

NAMES = {"property": "财险", "life": "寿险", "health": "健康险", "other": "集团其他、抵销与归属差额"}
# User-approved research boundary, 2026-11-27: retain earnings during the
# explicit window, value only dividends, and discard all post-window value.
EXPLICIT_YEARS = 30
HORIZON_CASES = (15, 20, 25, EXPLICIT_YEARS)
FINITE_BASIS = "显式期 30 年、终值 0、期后账面不计；只折现期内股息，期后股息也不计。"
ALLOCATION = "期初归母账面按各项占集团滚动归母利润的比例分摊，逐年加上各项自己的留存利润；抵销和亏损保留符号。分摊账面不是披露的分部净资产，仅用于数学归因，不是独立子公司估值。"
REFERENCES = {
    "pc_cor": "承保利润÷保险服务收入推导成本率，比较最近完整财年与滚动十二个月；悲观取较高值。",
    "life_margin": "寿险税后净利润÷自身保险服务收入，含投资和负债影响，比较完整财年与滚动期。",
    "health_margin": "健康险税后净利润÷自身保险服务收入，比较完整财年与滚动期。",
    "payout": "完整财年集团普通股全年分配÷集团归母净利润，三情景默认沿用。",
}


def insurance_inputs(tier, history):
    data = tier.get("insurance_disclosures")
    if not data:
        raise ValueError("缺少可核对的保险集团及子公司分部披露")
    if data.get("status") != "ok":
        raise ValueError(data.get("reason") or "缺保险最近4Q损益及最新资产负债表证据；需刷新数据链")
    quote = history.current_price_date
    end, published = date.fromisoformat(data["period_end"]), date.fromisoformat(data["published"])
    if not quote or not end <= published <= quote:
        raise ValueError("保险分部披露与报价日或最新财报期间不一致")
    if history.company.financial_currency != "CNY":
        raise ValueError("保险分部披露以人民币计量，与所选财报币种不同")
    fy = data["fy"]
    if not isinstance(fy, dict) or not fy:
        raise ValueError("缺少保险集团及子公司的完整财年损益")
    ttm = data["ttm"]
    for field in FIELDS:
        proof = data.get("ttm_evidence", {}).get(field, {})
        components = proof.get("components") or [c for q in proof.get("quarters", []) for c in q["components"]]
        if field not in ttm or not components or not proof.get("basis"):
            raise ValueError(f"缺 {field} TTM数值/证据链")
        if proof.get("components") and disclosed(data, end, field, quote)[0] != ttm[field]:
            raise ValueError(f"{field} 披露口径TTM与来源组件不一致")
        for component in components:
            evidence(dict(REPORT_DATE=component.get("period_end"), NOTICE_DATE=component.get("published"),
                UPDATE_DATE=component.get("available_at"), source=component.get("source"), CURRENCY="CNY"), quote)
    anchor = data.get("equity_anchor") or {}
    equity = anchor.get("equity")
    if (isinstance(equity, bool) or not isinstance(equity, (int, float)) or not isfinite(equity) or equity <= 0):
        raise ValueError(f"最新资产负债表归母权益无效：{equity!r}")
    evidence(dict(REPORT_DATE=anchor.get("period_end"), NOTICE_DATE=anchor.get("published"),
        UPDATE_DATE=anchor.get("available_at"), source=anchor.get("source"), CURRENCY=anchor.get("currency")), quote)
    weights = data["ownership"]
    if not all(0 < weights[k] <= 1 for k in ("property", "life", "health")) or not isfinite(data["shares"]) or data["shares"] <= 0:
        raise ValueError("保险分部缺少有效持股或已发行股数")
    for period in (fy, ttm):
        if not all(isfinite(amount) for amount in period.values()):
            raise ValueError("保险分部损益表包含非有限数值")
        if any(period[k + "_revenue"] <= 0 for k in ("property", "life", "health")):
            raise ValueError("保险服务收入不足以计算归一化经营比率")
    if fy["parent"] <= 0:
        raise ValueError("完整财年归母利润须为正才能计算派息率")
    if not isfinite(data["nine_month_pretax_mm"]) or data["nine_month_pretax_mm"] == 0:
        raise ValueError("九个月税前利润须为有限非零值才能计算边际税率代理")
    if not isfinite(data["nine_month_tax_mm"]):
        raise ValueError("九个月所得税须为有限数值")
    return data, fy, ttm


def ratios(period):
    return dict(pc_cor=1 - period["underwriting"] / period["property_revenue"],
                life_margin=period["life"] / period["life_revenue"],
                health_margin=period["health"] / period["health_revenue"])


def insurance_defaults(tier, history):
    data, fy, ttm = insurance_inputs(tier, history)
    prior, current = ratios(fy), ratios(ttm)
    payout = data["dividend_fy_mm"] / fy["parent"]
    result = {}
    for scenario, label in (("low", "悲观"), ("base", "基准"), ("high", "乐观")):
        values = dict(current, payout=payout)
        if scenario != "base":
            for k in current:
                select = max if (k == "pc_cor") == (scenario == "low") else min
                values[k] = select(prior[k], current[k])
        result[scenario] = label, values, REFERENCES
    return result


def project_insurance_parts(history, scenario, driver, years, tier):
    data, _, ttm = insurance_inputs(tier, history)
    shares = data["shares"]
    weights = data["ownership"]
    baseline = {k: ttm[k] * weights[k] for k in ("property", "life", "health")}
    residual = ttm["parent"] - sum(baseline.values())
    baseline["other"] = residual
    anchor = data["equity_anchor"]
    equity = anchor["equity"]
    if not isfinite(ttm["parent"]) or ttm["parent"] <= 0:
        raise ValueError("滚动归母利润须为正才能按贡献归属期初账面")
    opening_book = {k: equity * profit / ttm["parent"] for k, profit in baseline.items()}
    book = opening_book.copy()
    tax = data["nine_month_tax_mm"] / data["nine_month_pretax_mm"]
    actual_cor = ratios(ttm)["pc_cor"]
    rows, records, parameters = [], [], []
    for i in range(EXPLICIT_YEARS):
        v = annual(driver.drivers, i)
        context = f"第 {i+1} 年（{history.current_price_date.year+i+1}），期初权益={equity:g}，参数={v}"
        if (not all(k in v for k in REFERENCES) or
                not all(isinstance(x, (float, int)) and isfinite(x) for x in v.values()) or v["pc_cor"] < 0
                or not 0 <= v["payout"] <= 1):
            raise ValueError(f"{context}：保险参数须齐全且有限，综合成本率须非负，派息率须在0到100%之间")
        profits = {
            "property": weights["property"] * (ttm["property"] + ttm["property_revenue"]
                        * (actual_cor - v["pc_cor"]) * (1 - tax)),
            "life": weights["life"] * ttm["life_revenue"] * v["life_margin"],
            "health": weights["health"] * ttm["health_revenue"] * v["health_margin"],
            "other": residual,
        }
        scale = equity / anchor["equity"]
        profits = {k: amount * scale for k, amount in profits.items()}
        net = sum(profits.values()) * 1e6
        if not isfinite(net):
            raise ValueError(f"{context}：保险情景归母利润超出可计算范围，分部利润={profits}")
        if net < 0:
            raise ValueError(f"{context}：集团合计亏损（归母利润={net:g}），需明确资本与恢复分配路径后估值")
        dividends = net * v["payout"]
        retained = net - dividends
        closing = equity + retained
        if not isfinite(closing):
            raise ValueError(f"{context}：归母权益超出可计算范围，归母利润={net:g}")
        for k, amount in profits.items():
            book[k] += amount * 1e6 * (1 - v["payout"])
        dps = {k: amount * 1e6 * v["payout"] / shares for k, amount in profits.items()}
        period = anniversary_period(history.current_price_date, i + 1)
        rows.append(ProjectionYear(year=period["year"], revenue=None, net_income=net, eps=net/shares,
                                   dps=dividends/shares, bvps=closing/shares, fcf=None, shares=shares, equity=closing))
        records.append(dict(**period, profit_mm=profits, dps=dps, roe=net/equity,
                            opening_equity=equity, net_income=net, dividends=dividends,
                            retained=retained, closing_equity=closing, closing_book_by_part=book.copy()))
        equity = closing
        parameters.append(dict(year=period["year"], **v))
    bridge = dict(valuation_date=history.current_price_date.isoformat(), annual_path=records, parameter_path=parameters, insurance_parts={
        "period_end": data["period_end"], "ttm_mm": ttm, "ownership": weights, "shares": shares,
        "residual_mm": residual, "tax_proxy": tax, "sources": data["sources"],
        "opening_equity": anchor["equity"], "book_date": anchor["period_end"],
        "book_source": anchor["source"], "book_published": anchor["published"], "opening_book_by_part": opening_book,
        "equity_evidence": anchor, "ttm_evidence": data["ttm_evidence"], "acquisition_notes": data.get("acquisition_notes", []),
        "allocation": ALLOCATION, "terminal_basis": FINITE_BASIS,
        "explicit_years": EXPLICIT_YEARS, "horizon_cases": HORIZON_CASES,
        "policy": "用户于 2026-11-27 选择有限期股息估值，并接受期后剩余账面不计"})
    return Projection(scenario, driver.label, rows, driver.drivers, bridge=bridge, perpetual_growth=0, terminal_mode="finite_explicit_zero",
        warnings=["财险承保变化的边际所得税用最近九个月集团有效税率代理。寿险、健康险采用各自含投资的净利率。",
                  FINITE_BASIS,
                  f"集团盈利采用截至 {data['period_end']} 最近4Q；分部季度链不足时使用同期间披露口径 TTM（FY + interim - prior_interim），非四份单季披露。",
                  "最新资产负债表归母权益时点值代作报价日期初资本，不做TTM平均。假设留存可按同等集团盈利能力再投资，其他综合收益、资本交易和新增发取零，未模拟偿付能力约束。"])


def insurance_card(bundle, projections, hurdle):
    first = projections["base"].bridge["insurance_parts"]
    parts = {}
    for k, label in NAMES.items():
        basis = (f"披露持股 {first['ownership'][k]:.2%} 的归属利润" if k != "other"
                 else "集团归母减去三项已归属利润，保留正负号")
        parts[k] = dict(label=label, basis=basis, values={}, dividend_pv={})
    scenarios = {}
    for scenario, p in projections.items():
        rows = p.bridge["annual_path"]
        for k in NAMES:
            dividend_pv = sum(row["dps"][k] / (1+hurdle)**row["discount_years"] for row in rows)
            parts[k]["dividend_pv"][scenario] = dividend_pv
            parts[k]["values"][scenario] = dividend_pv
        v = annual(p.assumptions, 0)
        scenarios[scenario] = (f"首期财险综合成本率 {v['pc_cor']:.1%}，寿险/健康险净利率 "
                               f"{v['life_margin']:.1%}/{v['health_margin']:.1%}，集团派息率 {v['payout']:.1%}，"
                               f"首期集团 ROE {rows[0]['roe']:.2%}。")
    labels = dict(parent="集团归母利润", property="财险净利润", life="寿险净利润", health="健康险净利润",
                  property_revenue="财险收入", life_revenue="寿险收入", health_revenue="健康险收入", underwriting="承保利润")
    basis_groups = {}
    for key, proof in first["ttm_evidence"].items():
        basis_groups.setdefault(proof["basis"], []).append(labels[key])
    bases = "；".join(f"{'、'.join(names)}：{basis}" for basis, names in basis_groups.items())
    income_sources = list(dict.fromkeys(c["source"] for q in first["ttm_evidence"]["parent"]["quarters"] for c in q["components"]))
    return dict(description=f"以 {first['book_date']} 最新资产负债表归母权益时点值 {first['opening_equity']/1e8:,.2f} 亿元为起点。"
                f"损益截至 {first['period_end']}：{bases}。"
                "各项滚动归属利润按当年经营参数调整，再乘当年期初权益与起始权益之比。"
                f"{ALLOCATION}分部价值只计股息现值。{FINITE_BASIS}"
                "集团盈利能力不衰减、对账项随集团权益增长均为研究假设，不代表分部独立资本回报。"
                f"权益披露日期 {first['book_published']}，来源 {first['book_source']}。"
                f"预测统一用披露的 {first['shares']:,} 股，起始 BVPS 为 {first['opening_equity']/first['shares']:.4f} 元。"
                "历史表保留财报数据源的股数口径。",
                scenarios=scenarios, parts=list(parts.values()), parts_title="分部贡献归因（CNY/股）",
                controls=[dict(key=k, label=LABELS[k], unit="%", factor=100, reference=ref)
                          for k,ref in REFERENCES.items()], sources={**first["sources"],
                              "集团季度损益": "；".join(income_sources), "最新归母权益": first["book_source"]},
                evidence=dict(ttm=first["ttm_evidence"], equity=first["equity_evidence"]),
                acquisition_notes=first["acquisition_notes"])
