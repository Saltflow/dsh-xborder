"""Disclosed insurance subsidiaries, parent reconciliation and dividend attribution."""
from datetime import date
from math import isfinite

from .cashflow import anniversary_period
from .model_specs import LABELS, annual
from .models import Projection, ProjectionYear

NAMES = {"property": "财险", "life": "寿险", "health": "健康险", "other": "集团其他、抵销与归属差额"}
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
    quote = history.current_price_date
    if (not quote or date.fromisoformat(data["published"]) > quote
            or history.latest.period_end > date.fromisoformat(data["period_end"])):
        raise ValueError("保险分部披露与报价日或最新财报期间不一致")
    if history.company.financial_currency != "CNY":
        raise ValueError("保险分部披露以人民币计量，与所选财报币种不同")
    fy = data["fy"]
    ttm = {k: amount + data["interim"][k] - data["prior_interim"][k] for k, amount in fy.items()}
    weights = data["ownership"]
    if not all(0 < weights[k] <= 1 for k in ("property", "life", "health")) or data["shares"] <= 0:
        raise ValueError("保险分部缺少有效持股或已发行股数")
    for period in (fy, ttm):
        if any(period[k + "_revenue"] <= 0 for k in ("property", "life", "health")):
            raise ValueError("保险服务收入不足以计算归一化经营比率")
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
    residual = ttm["parent"] - sum(ttm[k] * weights[k] for k in weights)
    tax = data["nine_month_tax_mm"] / data["nine_month_pretax_mm"]
    actual_cor = ratios(ttm)["pc_cor"]
    rows, records, parameters = [], [], []
    for i in range(years):
        v = annual(driver.drivers, i)
        if (not all(isfinite(x) for x in v.values()) or v["pc_cor"] < 0
                or not 0 <= v["payout"] <= 1):
            raise ValueError("保险参数须为有限数值，综合成本率须非负，派息率须在0到100%之间")
        profits = {
            "property": weights["property"] * (ttm["property"] + ttm["property_revenue"]
                        * (actual_cor - v["pc_cor"]) * (1 - tax)),
            "life": weights["life"] * ttm["life_revenue"] * v["life_margin"],
            "health": weights["health"] * ttm["health_revenue"] * v["health_margin"],
            "other": residual,
        }
        net = sum(profits.values()) * 1e6
        if net < 0:
            raise ValueError("集团合计亏损，需明确资本与恢复分配路径后估值")
        dps = {k: amount * 1e6 * v["payout"] / shares for k, amount in profits.items()}
        period = anniversary_period(history.current_price_date, i + 1)
        rows.append(ProjectionYear(period["year"], None, net, net/shares, sum(dps.values()),
                                   None, None, shares, None))
        records.append(dict(**period, profit_mm=profits, dps=dps))
        parameters.append(dict(year=period["year"], **v))
    bridge = dict(annual_path=records, parameter_path=parameters, insurance_parts={
        "period_end": data["period_end"], "ttm_mm": ttm, "ownership": weights, "shares": shares,
        "residual_mm": residual, "tax_proxy": tax, "sources": data["sources"]})
    return Projection(scenario, driver.label, rows, driver.drivers, bridge=bridge, perpetual_growth=0,
        warnings=["财险承保变化的边际所得税用最近九个月集团有效税率代理。寿险、健康险采用各自含投资的净利率。",
                  "本估值折现普通股分配，末期每股分配持平，不另加留存资本回收；未估计新增发及偿付能力约束。"])


def insurance_card(bundle, projections, hurdle):
    first = projections["base"].bridge["insurance_parts"]
    values = {key: {} for key in NAMES}
    scenarios = {}
    for scenario, p in projections.items():
        rows = p.bridge["annual_path"]
        for k in NAMES:
            amounts = [row["dps"][k] for row in rows]
            values[k][scenario] = (sum(a/(1+hurdle)**row["discount_years"] for a,row in zip(amounts,rows))
                + amounts[-1]/hurdle/(1+hurdle)**rows[-1]["discount_years"] if hurdle > 0 else None)
        v = annual(p.assumptions, 0)
        scenarios[scenario] = (f"首期财险综合成本率 {v['pc_cor']:.1%}，寿险/健康险净利率 "
                               f"{v['life_margin']:.1%}/{v['health_margin']:.1%}，集团派息率 {v['payout']:.1%}。")
    parts = [dict(label=label, basis=(f"披露持股 {first['ownership'][k]:.2%} 的归属利润"
                                      if k != "other" else "滚动集团归母减去三项已归属利润，保留正负号"),
                  values=values[k]) for k,label in NAMES.items()]
    return dict(description="财险、寿险、健康险逐项估算归属利润，加上集团归属差额。基准沿用滚动十二个月经营水平。"
                "估值只计普通股分红，末期每年分配持平，留存利润没有另外计价。"
                f"公司披露已发行 {first['shares']:,} 股，金额为人民币每股。",
                scenarios=scenarios, parts=parts,
                controls=[dict(key=k, label=LABELS[k], unit="%", factor=100, reference=ref)
                          for k,ref in REFERENCES.items()], sources=first["sources"])
