"""Physical reserve/permit plans from a frozen operating and distribution snapshot."""

from datetime import date
from statistics import median


def resource_activity(subsector, business=""):
    """Use affirmative mining activity; a commodity or customer's industry alone is ambiguous."""
    text = str(subsector or "").lower()
    description = str(business or "").lower()
    extraction = ("开采", "采选", "采掘", "采矿", "採礦", "开矿", "矿山运营", "mining", "quarrying")
    minerals = ("金属", "金属矿", "矿", "礦", "金矿", "铜", "铁", "锂", "稀土", "铀", "磷",
                "钾", "钨", "盐", "石墨", "砂石", "石材", "石膏", "萤石", "黄金", "白银",
                "贵金属", "铝土", "金刚石", "宝石", "石灰石", "clay", "metal", "gold", "copper",
                "ore", "potash", "salt", "uranium", "phosphate", "quarry")
    services = ("设备", "机械", "工程服务", "技术服务", "承包", "服务商", "equipment", "services")
    downstream = ("石油化工", "油田服务", "油服", "油气服务", "炼油", "炼化", "原油加工",
                  "石油加工", "石油贸易", "天然气分销", "油气储运", "燃气供应", "管道运输",
                  "珠宝", "首饰", "冶炼", "钢铁制造", "金属加工", "炼钢", "建材制造", "非金属矿物制品",
                  "天然气销售", "天然气输配", "油品销售", "石化", "油气运输", "燃气运营",
                  "煤炭贸易", "煤炭运销", "煤化工", "refining", "pipeline", "jewelry", "smelting",
                  "steelmaking", "gas distribution", "royalty", "矿权特许使用费")
    if any(word in text for word in ("煤炭发电", "燃煤发电", "火力发电", "煤电")):
        return "coal_power"
    if any(word in text for word in services):
        if any(word in text for word in (*minerals, "油", "煤", "天然气", "oil", "gas", "mining", "coal")):
            return "resource_downstream"
        return None
    if any(word in text for word in ("油气开采", "石油开采", "石油和天然气开采", "天然气开采", "油气勘探",
                                      "oil & gas exploration", "integrated oil", "oil & gas e&p")):
        return "oil_gas"
    if any(word in text for word in ("煤炭开采", "煤炭采选", "煤矿开采", "coal mining")):
        return "coal"
    if not any(word in text for word in ("煤", "石油", "天然气", "油气")):
        for evidence in (text, description):
            if (any(word in evidence for word in minerals)
                    and any(word in evidence for word in extraction)
                    and not any(word in evidence for word in (*services, "不从事", "不涉及", "未从事",
                                                            "不含采", "不含开采", "上游供应商",
                                                            "煤炭", "煤矿", "石油", "天然气"))):
                return "mineral_mining"
    if any(word in text for word in downstream):
        return "resource_downstream"
    return None


def _as_date(value):
    return value if isinstance(value, date) else date.fromisoformat(value)


def disclosed_mineral_plan(facts, quote, scenario, years):
    """Estimate dividend per share by mine, using only observations published by the quote."""
    day = _as_date(quote)
    if day < _as_date(facts["published"]):
        raise ValueError("报价日早于矿业基础资料披露日")
    deposits = []
    for item in facts["deposits"]:
        observations = [row for row in item["observations"] if _as_date(row["published"]) <= day]
        # All bases, including the split of group dividends, are disclosed and
        # user-visible. Cash is measured per ordinary share, per physical unit.
        recent = observations[-1]
        rates = [row["earnings"] / row["units"] for row in observations]
        cash_rate = {"low": min(rates), "base": median(rates), "high": max(rates)}[scenario]
        cash_rate *= facts["ordinary_dps"] / facts["calibration_earnings"]
        production = recent["units"] * 12 / recent["months"]
        if "allocation" in item:
            # Equal economics per tonne; separate permits stop on their own dates.
            production *= item["allocation"]
        calendar = [dict(year=day.year + i, production_tonnes=production,
                         coal_cash_per_tonne=cash_rate) for i in range(1, years + 1)]
        sources = dict(coal_cash=f"{facts['cash_method']}；{recent['source']}；每股按每{item['unit']}计。"
                       f"{scenario}取已披露单位收益的最低/中位/最高对应值。",
                       base_production=f"{recent['source']}；{recent['months']}个月 {recent['units']:g}"
                       f"{item['unit']} 年化 × 产量分配 {item.get('allocation', 1):g}。",
                       coal_tail="研究假设：末期维持相同单位股息及产量，直至本矿储量或许可证用尽。")
        mine = dict(id=item["id"], unit_label=item["unit"], base_production_tonnes=production,
                    annual_plan=calendar, sources=sources,
                    coal_tail=dict(annual_production_tonnes=production, coal_cash_per_tonne=cash_rate))
        if "expiry" in item:
            mine.update(reserve_basis="license_capacity", expiry=item["expiry"],
                        licensed_annual_capacity=item["capacity"], capacity_basis=item["capacity_basis"])
            sources["reserves"] = f"{item['expiry']} 到期；{item['capacity_basis']}；{item['source']}"
        else:
            reserve = [r for r in item["reserves"] if _as_date(r["published"]) <= day][-1]
            at = _as_date(reserve["as_of"])
            amount = reserve["units"]
            # A dated movement interval is accepted only when it begins at the
            # chosen balance; this avoids subtracting the same production twice.
            for move in item["movements"]:
                if _as_date(move["published"]) <= day and _as_date(move["start"]) == at:
                    at = _as_date(move["end"])
                    amount -= move["units"]
            depletion = production * (day - at).days / (date(at.year + 1, 1, 1) - date(at.year, 1, 1)).days
            mine["reserves_tonnes"] = max(0, amount - depletion)
            sources["reserves"] = (f"{reserve['source']}；{reserve['as_of']} 储量 {reserve['units']:g}；"
                                   f"{at} 衔接后 {amount:g}；至报价日按 {production:g}/年估耗 {depletion:g}。"
                                   f"{item['depletion_method']} {recent['source']}")
        deposits.append(mine)
    return dict(reserves_as_of=day.isoformat(), basis="dps_per_share", currency=facts["currency"],
                deposits=deposits, annual_plan=[dict(year=day.year + i, noncoal_cash=0)
                    for i in range(1, years + 1)], noncoal_tail_value=0,
                sources={"noncoal_cash": facts["other"], "noncoal_tail": facts["other"]})
