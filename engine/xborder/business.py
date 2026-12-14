"""Readable business assumptions backed by the projection that produced each price."""
from .coal_business import coal_card
from .insurance_parts import insurance_card
from .model_specs import LABELS, SCENARIOS


def oil_card(bundle, projections):
    if not all(p.bridge.get("oil_reserves") for p in projections.values()):
        return None
    scenarios = {}
    for scenario, p in projections.items():
        row = p.bridge["operating_path"][0]
        next_full = next((r for r in p.bridge["operating_path"] if r["elapsed_period_days"] >= 365), row)
        ratio = p.bridge["parameter_path"][0]["reserve_replacement"]
        scenarios[scenario] = (
            f"首期原油卖 {row['price']:.1f} 美元/桶，天然气卖 {row['gas_price']:.2f} 美元/千立方英尺，"
            f"桶油当量成本 {row['cost']:.1f} 美元。全年计划产量 {row['annual_target_mmboe']/100:.2f} 亿桶油当量，"
            f"每采 1 桶补 {ratio:.2g} 桶。按这组假设，{next_full['year']} 年现金估计 {next_full['fcf']/1e8:.0f} 亿元。")
    multiple = bool(projections["base"].bridge["oil_reserves"]["source_data"].get("segment_profit_mm"))
    return dict(description="开采原油和天然气出售。每年从卖油气的钱里扣生产成本、税费和维持储量的投入，按剩余可采量算到采尽；集团净现金计一次。"
                + ("下游及其他业务按披露的分部利润占比另估。" if multiple else ""),
                scenarios=scenarios, parts=[], controls=[dict(key=k, reference=ref, secondary=secondary)
                for k, ref, secondary in (
                    ("price_factor", "公司实际卖出原油的价格", False),
                    ("cost_factor", "各桶油当量的成本，金额口径见资料", False),
                    ("volume_growth", "全年开采目标；首期只计报价日后的余量", False),
                    ("gas_price_factor", "天然气另按实现价计算", True),
                    ("reserve_replacement", "新增储量交付勘探预算，预测窗口后只开采余量", True))])


def unit_card(bundle, projections):
    scenarios = {}
    for s, p in projections.items():
        row = p.bridge["annual_path"][0]
        scenarios[s] = (f"首年卖酒 {row['sales_tonnes']/10000:.2f} 万吨，每吨收 {row['realization_wan_t']:.1f} 万元，"
                        f"税费、经营与投资等综合支出按 {row['cash_outlay_wan_t']:.1f} 万元/吨估计，"
                        f"当年归母可用现金约 {row['cash_before_funding']/1e8:.0f} 亿元。")
    facts = bundle.industry["tier2"]["unit_sales_facts"]
    return dict(description="卖茅台酒和系列酒。销量乘以每吨收支差额就是估计可分配给股东的钱；预测期后按末年销量和吨现金持平。"
                "吨支出按集团现金流估计，已剔除财务公司存贷款和拆借本金，保留净利息。", scenarios=scenarios, parts=[],
                controls=[dict(key=k, label=LABELS[k], reference=ref) for k, ref in (
                    ("sales_tonnes", "两类酒实际销售吨数之和"),
                    ("realization_wan_t", "酒类销售收入除以销量，随产品结构变化"),
                    ("cash_outlay_wan_t", "由历史归母现金与销售额反推，已含经营、税费和资本开支"))],
                sources=[v["source"] for v in facts.values()])


def overview(bundle, model):
    if not bundle.valuations or not all(s in bundle.valuations for s in SCENARIOS):
        return None
    projections = {s: bundle.valuations[s].projection for s in SCENARIOS}
    hurdle = bundle.hurdles["buy"]
    if model == "holding":
        from .holding import card_for
        card = card_for(bundle, projections, hurdle)
    elif model == "coal":
        card = coal_card(bundle, projections, hurdle)
    elif model == "oil_gas":
        card = oil_card(bundle, projections)
    elif model == "insurance_sotp":
        card = insurance_card(bundle, projections, hurdle)
    elif model == "unit_sales":
        card = unit_card(bundle, projections)
    elif model in ("nuclear", "nuclear_platform"):
        from .nuclear_business import nuclear_card
        card = nuclear_card(bundle, projections, hurdle)
    else:
        return None
    if card is None:
        return None
    target = bundle.target
    card.update(hurdle=hurdle, financial_currency=target.company.financial_currency,
                price_currency=target.company.price_currency, current_price=target.current_price,
                current_price_fin=target.current_price_fin, price_date=str(target.current_price_date),
                prices={s: bundle.valuations[s].hurdle_prices.get(hurdle) for s in SCENARIOS},
                quote_prices={s: bundle.valuations[s].hurdle_prices_quote.get(hurdle) for s in SCENARIOS})
    return card
