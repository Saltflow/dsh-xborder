"""Presentation of the existing dated nuclear cash-flow schedule, in physical units."""

from .cashflow import cash_flow_value, discount_year, valuation_years
from .drivers import _nuclear_units


def nuclear_displays(panel):
    units = _nuclear_units(panel)
    representative = next((u for u in units if u["status"] == "operating" and u["ownership_pct"] > 0),
                          next((u for u in units if u["ownership_pct"] > 0), None))
    if not representative:
        return {}
    name = representative["id"] or representative["plant"]
    reference = f"按原始快照 {name} 项目基准换算，各机组相对其情景项目表同比例变化。"
    return {key: dict(label=label, unit=unit, scale=representative[field], offset=0, reference=reference)
            for key, field, label, unit in (
                ("tariff_factor", "tariff_cny_kwh", f"{name} 上网电价", "元/度"),
                ("utilization_factor", "utilization_hours", f"{name} 年利用小时", "小时/年"))
            if representative[field] > 0}


def nuclear_card(bundle, projections, hurdle):
    if not projections:
        return None
    description = "机组按商运月贡献电量，开支、贷款本息和必要增发逐期入账；按分配时点股数计算每股现金。"
    description += " 缺少同口径剩余现金支出时使用同型号造价估计。"
    scenarios = {}
    parts = [dict(label=label, basis="报价日后归属每股现金按期折现，使用当期股数", values={})
             for label in ("预测窗口内每股分配", "窗口后至寿命末每股分配")]
    controls = [dict(key=key, reference=spec["reference"]) for key, spec in nuclear_displays(bundle.industry).items()]
    overrides = (bundle.driver_model or {}).get("project_overrides", {})
    unit_ids, next_base_id = {}, None
    for name, projection in projections.items():
        bridge = projection.bridge
        if projection.terminal_mode != "nuclear_lifecycle" or not bridge.get("cash_flow_schedule"):
            return None
        first = bridge["cash_flow_schedule"][0]
        tier = {**bundle.industry["tier2"], **overrides.get(name, {})}
        display = nuclear_displays({"tier2": tier})
        rates = bridge["parameter_path"][0]
        prices = display.get("tariff_factor")
        tariff = f"{prices['label']} {prices['scale']*rates['tariff_factor']:.4f} 元/度；" if prices else ""
        unit_ids[name] = [u.get("id") for u in tier.get("units") or tier.get("projects") or []]
        builds = [x for x in bridge.get("construction_inputs", []) if x.get("commercial_date")
                  and x["commercial_date"] + "-01" >= first["period_start"]]
        upcoming = min(builds, key=lambda x: x["commercial_date"]) if builds else None
        if name == "base" and upcoming:
            next_base_id = upcoming["id"]
        entry = f"下一个投产假设 {upcoming['id']} 于 {upcoming['commercial_date']} 商运；" if upcoming else ""
        debt_service = first["interest"] + first["debt_repayment"]
        scenarios[name] = (f"{entry}{first['period_start']} 至 {first['period_end']}，"
                           f"机组表合计发电 {bridge['generation_twh']*10:.2f} 亿度；{tariff}"
                           f"合并建设支出 {first['construction_capex']/1e8:.2f} 亿元，付息还本 {debt_service/1e8:.2f} 亿元，"
                           f"当期每股可分配 {cash_flow_value(projection, projection.years[0]):.3f} 元。")
        totals = [0., 0.]
        for index, year in enumerate(valuation_years(projection), 1):
            totals[int(index > len(projection.years))] += cash_flow_value(projection, year)/(1+hurdle)**discount_year(projection, index)
        for part, value in zip(parts, totals):
            part["values"][name] = value
    if next_base_id and next_base_id in unit_ids["base"]:
        index = unit_ids["base"].index(next_base_id)
        # A common editable path must identify the same project in every scenario.
        if all(ids[index:index + 1] == [next_base_id] for ids in unit_ids.values()):
            controls.append(dict(label=f"{next_base_id} 预计商运月", type="month",
                                 project_path=["units", index, "commercial_date"],
                                 reference="基准情景下一项投产计划；调整当月可发电量和建设、还贷时点。"))
    controls.extend(dict(key=key, secondary=True, reference=reference) for key, reference in (
        ("loan_rate", "期初有息负债和新增借款的利率"), ("debt_fraction", "当期建设支出可用贷款融资的最高比例"),
        ("issue_price_fin", "剩余融资缺口的每股发行价格"), ("available_cash_fin", "合并口径的期初可用资金")))
    return dict(description=description, scenarios=scenarios, controls=controls, parts=parts,
                parts_title="核电现金按分配时点折现（元/股）")
