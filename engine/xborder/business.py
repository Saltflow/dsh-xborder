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
            f"首期每采 1 桶补 {ratio:.2g} 桶，预测窗口结束后停止增储。按这组假设，{next_full['year']} 年现金估计 {next_full['fcf']/1e8:.0f} 亿元。")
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


def statement_card(bundle, projections):
    base = projections["base"].bridge
    start = base.get("opening")
    if not start:
        return None
    t = bundle.target
    source = "滚动十二个月" if base["anchor"] == "paired_ttm" else "年度"
    date = base["operating_reference_date"] or "期间未知"
    description = (
        f"截至 {date} 的{source}收入 {start['revenue']/1e8:,.2f} 亿 {t.company.financial_currency}，"
        f"归母净利率 {start['net_margin']:.2%}。净利润可能含投资和一次性损益。"
        "只按新增利润估计扩张投入，未单独预测产能和营运资金。"
    )
    sales = bundle.industry.get("sales_path")
    if sales and bundle.valuation_basis not in ("statement_proxy", "core_estimate"):
        description += sales["policy"] + "。" + sales["message"]
    scenarios, seen = {}, {}
    for key, p in projections.items():
        path = p.bridge["annual_path"]
        last = p.years[-1]
        investment = sum(row["reinvestment"] for row in path)
        funding = p.bridge["funding_summary"]
        growth = path[0]["revenue_growth"]
        first = f"首年收入{growth:+.2%}" if growth is not None else "首年收入沿用起点"
        text = (f"{first}，第{len(path)}年收入 {last.revenue/1e8:,.2f} 亿，"
                f"净利率 {path[-1]['net_margin']:.2%}，归母利润 {last.net_income/1e8:,.2f} 亿。"
                f"累计再投资 {investment/1e8:,.2f} 亿，使用储备 {sum(r['cash_used'] for r in path)/1e8:,.2f} 亿，"
                f"增发融资 {funding['equity_raised']/1e8:,.2f} 亿，股本 {start['shares']/1e8:.2f} → {last.shares/1e8:.2f} 亿股。")
        if last.revenue > start["revenue"] and investment == 0:
            text += "增收未带来新增利润，假定扩张无需额外资金。"
        if key == "base":
            for row in bundle.sensitivity:
                if row.get("constant_path") and row.get("price_quote") is not None:
                    text += (f"仅让{row['driver']}在预测期维持起点，"
                             f"每股值 {row['price_quote']:.2f} {t.company.price_currency}。")
        drivers = bundle.driver_model["scenarios"][key]["drivers"]
        same = next((label for label, inputs in seen.items() if drivers == inputs), None)
        seen[p.label] = drivers
        scenarios[key] = text + (f"与{same}共用一组假设。" if same else "") + p.bridge.get("valuation_gap", "")
    if all((p.bridge["annual_path"][0]["revenue_growth"] or 0) > 0 for p in projections.values()):
        description += "三档首年均假设增收，低档也未覆盖收入持平或下滑。"
    return dict(description=description, scenarios=scenarios, parts=[], controls=[
        dict(key="revenue_growth", reference="相对上年营业收入"),
        dict(key="net_margin", reference="归母净利润除以收入")])



def overview(bundle, model):
    if not bundle.valuations or not all(s in bundle.valuations for s in SCENARIOS):
        return None
    projections = {s: bundle.valuations[s].projection for s in SCENARIOS}
    hurdle = bundle.hurdles["buy"]
    if model == "statement":
        card = statement_card(bundle, projections)
    elif model == "holding":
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
