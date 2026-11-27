"""Per-share operating assumptions and additive values from each active coal projection."""

from .coal_reserves import present_value

TAIL_LABELS = {"continue": "持续经营，末年分配保持不变", "exit": "期末一次退出", "none": "只计预测期内分配"}


def coal_card(bundle, projections, hurdle):
    sample = projections.get("base") or next(iter(projections.values()), None)
    if not sample or "coal_reserve_inputs" not in sample.bridge:
        return None
    plan = sample.bridge["coal_reserve_inputs"]
    unit = bundle.target.company.financial_currency
    per_share = plan["basis"] == "dps_per_share"
    cash_unit = f"{unit}/股" if per_share else f"亿{unit}"
    factor = 1 if per_share else 1e-8
    controls = []

    def control(label, unit, reference, path, **kwargs):
        controls.append(dict(label=label, unit=unit, reference=reference,
                             project_path=["coal_reserve_inputs", *path], **kwargs))

    if schedule := plan.get("mine_schedule"):
        control("自产煤售价", "元/吨", schedule["policy"], ["annual_plan", "*", "price"])
        control("自产煤吨成本", "元/吨", f"基准成本 {schedule['reference_cost']:g} 元/吨", ["mine_schedule", "cost"])
        control("存量矿有效年产能", "百万吨/年", f"基期能力 {schedule.get('reference_capacity_mt', schedule['capacity_mt']):g} 百万吨/年；新矿按投产表另计", ["mine_schedule", "capacity_mt"])
        control("价格调度后额外减产", "%", "0% 沿用价格调度；可增加安全检修、主动限产等减产", ["mine_schedule", "production_cut"], factor=100)
    same_basis = all(p.bridge["coal_reserves"]["basis"] == plan["basis"] for p in projections.values())
    other_source = plan["sources"]["noncoal_cash"]
    segments = plan.get("other_segments", {})
    names = list(segments.get("weights", {}))
    if any(set(p.bridge["coal_reserve_inputs"].get("other_segments", {}).get("weights", {})) != set(names)
           for p in projections.values()):
        names = []
    if names and same_basis:
        for key in names:
            defaults = {sc: p.bridge["coal_reserves"]["rows"][0]["segment_cash"][key] * factor
                        for sc, p in projections.items()}
            control(key + "年度现金", cash_unit, segments["source"] + " 集团现金按分部利润权重估算，可直接覆盖。", ["annual_plan", "*", "other_cash_overrides", key],
                    factor=factor, defaults=defaults)
    if same_basis and not names:
        control("其他业务年度分配" if per_share else "其他业务年度现金", cash_unit, other_source, ["annual_plan", "*", "noncoal_cash"], factor=factor)
    control("其他业务收尾方式", "", "持续经营按末年分配零增长折现；处置或只计期内分配另选。",
            ["noncoal_tail_mode"], options=[dict(value=k, label=v) for k, v in TAIL_LABELS.items()])
    if same_basis:
        control("退出回款（仅一次退出时使用）", cash_unit, plan["sources"]["noncoal_tail"], ["noncoal_tail_value"], factor=factor)

    for item in controls:
        item["secondary"] = item["project_path"][-1] not in ("price", "cost", "capacity_mt")

    parts = [dict(label=label, basis=basis, values={}) for label, basis in (
        ("自产矿", "按实际开采计分配，含矿井接续投入和余下矿龄"),
        ("集团其余业务 · 预测期", "含贸易、其他业务及合并抵销，按集团分摊估计"),
        ("集团其余业务 · 预测期后", "按情景选定的持续分配、一次退出或零收尾"))]
    if names:
        parts[1:] = [dict(label=k, basis="集团现金按披露分部利润权重估算，包含内部交易；持续经营时含各自后续现金", values={}) for k in names]
        parts.append(dict(label="其他业务一次退出回款", basis="仅选择一次退出时计入", values={}))
    has_debt_bridge = any(p.cash_flow_basis == "fcff" for p in projections.values())
    if has_debt_bridge:
        parts.append(dict(label="净现金或净负债调整", basis="企业价值转股权价值时计一次", values={}))
    scenarios = {}
    for name, projection in projections.items():
        model = projection.bridge["coal_reserves"]
        inputs = projection.bridge["coal_reserve_inputs"]
        rows = model["rows"]
        first = rows[0]
        mode = model.get("noncoal_tail_mode", "exit")
        per_share = model["basis"] == "dps_per_share"
        shares = 1 if per_share else projection.years[0].shares
        if schedule := inputs.get("mine_schedule"):
            mine = (f"首期自产煤卖 {first['price']:g} 元/吨，吨成本 {schedule['cost']:g} 元；"
                    f"价格调度和额外减产后利用率 {first['utilization']:.1%}，")
        else:
            mine = f"首期采矿经营现金代理 {first['coal_cash_per_tonne']:g} {unit}/吨，" if not per_share else "按计划每吨分配贡献，"
        scenarios[name] = (f"{mine}实际采量 {first['production_tonnes']/1e6:.2f} 百万吨；"
                           f"集团其余业务首期每股现金 {first['noncoal_cash']/shares:.3f} {unit}，{TAIL_LABELS[mode]}。")
        try:
            values = present_value(model, hurdle)
        except (ValueError, OverflowError):
            for part in parts:
                part["values"][name] = None
            continue
        cash = [values["mining_window_pv"] + values["coal_tail_pv"], values["other_window_pv"], values["noncoal_tail_pv"]]
        if names:
            cash = [cash[0]]
            for key in names:
                part = sum(row["segment_cash"][key]/(1+hurdle)**i for i, row in enumerate(rows, 1))
                final = rows[-1]["segment_cash"][key]
                if mode == "continue" and final:
                    part = None if hurdle <= 0 else part + final/hurdle/(1+hurdle)**len(rows)
                cash.append(part)
            cash.append(values["noncoal_tail_pv"] if mode == "exit" else 0.)
        if has_debt_bridge:
            cash.append(-projection.net_debt if projection.cash_flow_basis == "fcff" else 0.)
        for part, amount in zip(parts, cash):
            part["values"][name] = amount / shares if amount is not None else None
    return dict(description="自产矿逐年开采至可采储量耗尽；其余业务按集团分摊现金另估。", scenarios=scenarios, controls=controls, parts=parts)
