"""Dated mine commissioning, retirement and price-dependent production for dividend plans."""

from calendar import monthrange
from datetime import date, timedelta
from math import isfinite

from .coal_reserves import (
    _anniversary,
    _number,
    _years_until,
    finite_tail,
    project_coal_reserves,
)
from .util import parse_date


def _day(value):
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"无效的煤矿日期：{value}") from exc


def _months(day, months):
    if type(months) is not int or months <= 0:
        raise ValueError("爬坡月数须为正整数")
    y, m = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(y, m + 1, min(day.day, monthrange(y, m + 1)[1]))


def earnings_anchor(facts, quote, history):
    """Compare CAS attributable earnings on the disclosed common share basis."""
    period = facts.get("eps_period")
    if period is None:  # Exported plans called this field nine_months after the December FY.
        fiscal_end = _day(facts["reserve_date"])
        if (fiscal_end.month, fiscal_end.day) != (12, 31):
            raise ValueError("旧版接续资料无法定位 CAS 累计期间")
        year = fiscal_end.year + 1
        period = dict(start=f"{year}-01-01", end=f"{year}-09-30", basis="cas_basic_eps_cny")
    if period.get("basis") != "cas_basic_eps_cny":
        raise ValueError("煤炭接续需要中国企业会计准则下的人民币基本每股收益")
    end = parse_date(period.get("end"))
    start = parse_date(period.get("start"))
    filed = parse_date(facts["quarterly_published"])
    if (not start or not end or not filed or not start <= end <= filed <= quote
            or start != date(end.year, 1, 1) or end.day != monthrange(end.year, end.month)[1]):
        raise ValueError("煤炭归母盈利缺少可核对的累计期间及披露日期")
    result = dict(eps=facts["cas_eps"]["nine_months"] * 12 / end.month,
                  method=f"累计{end.month}个月年化", basis="CAS 基本每股收益（元/股）",
                  period_start=str(start), period_end=str(end), published=str(filed),
                  source=facts["quarterly_source"],
                  reason="快照缺少更新且同口径的完整十二个月盈利，保留已披露累计基本 EPS 按期间月数年化。")
    source = history.source_notes.get("main_url") if history else None
    if not source or history.company.financial_currency != "CNY":
        return result
    shares = facts["shares_bn"] * 1e9
    # Compare like share bases at the disclosed cent precision. Never combine
    # cumulative EPS across a capital change or substitute HK/IFRS earnings.
    by_period = {}
    for row in history.cas_earnings:
        day, notice, update = (parse_date(row.get(key)) for key in ("period_end", "filed", "updated"))
        if not day or not notice or not update or not day <= notice <= quote or not notice <= update <= quote:
            continue
        by_period.setdefault(day, []).append(row)
    comparable = {}
    reported_eps = {end: facts["cas_eps"]["nine_months"],
                    _day(facts["reserve_date"]): facts["cas_eps"]["fy"]}
    for day, versions in by_period.items():
        latest = max(r["updated"] for r in versions)
        rows = [r for r in versions if r["updated"] == latest]
        r = rows[0]
        if day in reported_eps and r.get("eps") != reported_eps[day]:
            continue
        if len(rows) == 1 and r.get("shares") == shares and all(
                isinstance(v, (float, int)) and isfinite(v) for v in (r.get("eps"), r.get("profit"))
        ) and round(r["profit"] / shares, 2) == round(r["eps"], 2):
            comparable[day] = r
    for day in sorted((d for d in comparable if d >= end), reverse=True):
        if day.month not in (3, 6, 9, 12) or day.day != monthrange(day.year, day.month)[1]:
            continue
        selected = [comparable[day]]
        if day.month == 12:
            profit, start, method = selected[0]["profit"], date(day.year, 1, 1), "全年"
        else:
            last = date(day.year-1, day.month, day.day)
            annual = date(day.year-1, 12, 31)
            if annual not in comparable or last not in comparable:
                if day > end:
                    row = selected[0]
                    return dict(eps=row["eps"] * 12/day.month, method=f"累计{day.month}个月年化",
                                basis=result["basis"], period_start=f"{day.year}-01-01", period_end=str(day),
                                published=row["updated"], source=source, components=selected,
                                reason="新累计披露可核对，缺少同股本的完整十二个月期间，按经历月数年化。")
                continue
            selected += [comparable[annual], comparable[last]]
            profit = selected[0]["profit"] + selected[1]["profit"] - selected[2]["profit"]
            start, method = last + timedelta(days=1), "滚动十二个月"
        return dict(eps=profit/shares, method=method, basis="CAS 归母净利润÷同口径股本（元/股）",
                    period_start=str(start), period_end=str(day), published=max(r["updated"] for r in selected),
                    source=source, shares=shares, components=selected)
    return result


def schedule_inputs(facts, quote, scenario, plan, payout, anchor, fraction):
    config = facts["succession"]
    if quote < _day(config["as_of"]):
        raise ValueError("报价日早于接续资料披露日")
    schedule = {k: config[k] for k in ("ref_price", "cost", "elasticity", "capacity_mt", "policy")}
    schedule.update(production_cut=0., reference_capacity_mt=config["capacity_mt"], as_of=quote.isoformat(), reference_cost=config["cost"], projects=[], exits=[], payout=payout,
                    shares_bn=facts["shares_bn"], mine_dps=anchor["eps"] * payout * fraction,
                    earnings_anchor=anchor)
    for project in config["projects"]:
        start = project["start"][scenario]
        if start is None:
            continue
        item = {k: project[k] for k in ("name", "ownership", "yield_ratio", "raw_mt", "source")}
        if item["raw_mt"]:
            item["service_years"] = project["service_years"]
        elapsed = _years_until(_day(project["balance_date"]), quote)
        remaining = project["remaining_bn"] - project["half_spend_bn"] * 2 * elapsed
        if remaining < 0 or quote >= _day(project["online"][scenario]):
            raise ValueError(f"{item['name']}须更新项目已付投入及实际投产情况")
        schedule["projects"].append(dict(item, remaining_bn=remaining,
            start=quote.isoformat() if start == "quote" else start,
            online=project["online"][scenario], ramp_months=project["ramp_months"][scenario]))
    for exit_mine in config["exits"]:
        if retirement := exit_mine["date"][scenario]:
            schedule["exits"].append(dict(name=exit_mine["name"], capacity_mt=exit_mine["capacity_mt"],
                date=retirement, resume=exit_mine.get("resume", {}).get(scenario), source=exit_mine["source"]))
    plan["mine_schedule"] = schedule
    plan["annual_plan"] = [dict(year=row["year"], price=config["prices"][scenario], noncoal_cash=anchor["eps"]*payout*(1-fraction))
                           for row in plan["annual_plan"]]
    plan["coal_tail"] = None  # Derived from the last price and the completed schedule on every calculation.
    plan["sources"].update(coal_cash=config["policy"],
        coal_tail=f"{len(plan['annual_plan'])}年后维持末期售价。新矿按达产商品煤量×服务年限从集团存量中划拨预算；各矿按实采独立耗尽，闲置留存储量。")
    plan["sources"]["coal_cash"] += (f" 三景共用{anchor['method']}盈利 {anchor['eps']:.4f} 元/股，"
        f"{anchor['period_start']} 至 {anchor['period_end']}，可用日 {anchor['published']}；"
        f"{anchor['basis']}，{anchor['source']}。{anchor.get('reason','')}"
        f"按 {facts['reserve_date']} 财年的实际分配/归母盈利估派息率{payout:.2%}，"
        f"以自产毛利拆分，资料 {facts['annual_source']}。"
        "三景调整煤价、利用率、新矿投产、旧矿退出和发展投入；均从同一笔经营盈利出发。"
        "盈利近似维持性投资后的现金；实际归母发展投入从现金扣一次，再对余额按派息率估分配。"
        "假设内部出资，未另计融资。新增矿单位盈利借用存量平均每吨归母盈利作为全资矿代理，再乘新矿权益。")
    return plan


def _project_dates(item, anchor):
    start, online = _day(item["start"]), _day(item["online"])
    if not anchor <= start < online:
        raise ValueError(f"{item['name']}的剩余投入起日须在报价日或之后，且早于投产")
    for key in ("ownership", "yield_ratio"):
        if not 0 <= _number(item[key], key) <= 1:
            raise ValueError(f"{key}须在0至1之间")
    _number(item["remaining_bn"], "剩余投入", nonnegative=True)
    _number(item["raw_mt"], "项目产能", nonnegative=True)
    return start, online, _months(online, item["ramp_months"])


def _ramp_days(day, online, full):
    elapsed = max(0, (day - online).days)
    length = (full - online).days
    return min(elapsed, length) ** 2 / (2 * length) + max(0, elapsed - length)


def project_schedule(schedule, annual_plan, base_production_tonnes, anchor, **common):
    anchor = anchor or _day(schedule["as_of"])
    if _day(schedule["as_of"]) != anchor or common["basis"] != "dps_per_share":
        raise ValueError("煤矿接续须使用同报价日的每股分配计划")
    def value(key):
        return _number(schedule.get(key), key, nonnegative=True)
    reference, cost, elasticity, capacity = (value(k) for k in ("ref_price", "cost", "elasticity", "capacity_mt"))
    reference_cost = value("reference_cost")
    shares, payout, mine_dps = (value(k) for k in ("shares_bn", "payout", "mine_dps"))
    base = _number(base_production_tonnes, "基期产量", nonnegative=True) / 1e6
    reference_capacity = _number(schedule.get("reference_capacity_mt", capacity), "基期产能", nonnegative=True)
    if not (reference > reference_cost and 0 < base <= reference_capacity and shares > 0 and 0 < payout <= 1):
        raise ValueError("售价须高于基准成本；基期产量、产能、股本与派息率须能对齐")
    cut = _number(schedule.get("production_cut", 0.), "价格调度后的额外减产比例", nonnegative=True)
    if cut > 1:
        raise ValueError("额外减产比例不能超过100%")
    projects = [(p, *_project_dates(p, anchor)) for p in schedule["projects"]]
    exits = [(_day(p["date"]), _day(p["resume"]) if p.get("resume") else None,
              _number(p["capacity_mt"], p["name"], nonnegative=True)) for p in schedule["exits"]]
    if sum(mt for _, _, mt in exits) > capacity or any(day < anchor or resume and resume <= day for day, resume, _ in exits):
        raise ValueError("退矿须位于报价日之后，退出量不可大于既有产能")
    if not annual_plan or [r["year"] for r in annual_plan] != list(range(anchor.year+1, anchor.year+1+len(annual_plan))):
        raise ValueError("接续计划须按报价日后连续年度提供煤价")
    end = max([anchor, *(resume or day for day, resume, _ in exits), *(full for _, _, _, full in projects)])
    # A complete stable period after the last event sets the recurring, finite reserve tail.
    years = max(len(annual_plan), end.year-anchor.year+2)
    # All budgets below are marketable Mt, carved out once from the same group opening stock.
    remaining = [p["raw_mt"]*p["yield_ratio"]*_number(p["service_years"], "矿井服务年限", nonnegative=True)
                 if p["raw_mt"] else 0. for p, *_ in projects]
    legacy = _number(common["reserves_tonnes"], "集团可采储量", nonnegative=True)/1e6 - sum(remaining)
    if legacy < 0:
        raise ValueError("分配给新矿的开采预算超过集团可采储量，须补充储量依据")
    rows, details = [], []
    for i in range(years):
        start, finish = (_anniversary(anchor, anchor.year+i+j) for j in (0, 1))
        days = (finish-start).days
        assumption = annual_plan[min(i, len(annual_plan)-1)]
        price = _number(assumption["price"], "自产煤实现售价", nonnegative=True)
        utilization = min(1., max(0., base/reference_capacity * (1 + elasticity*(price/reference-1)))) * (1-cut)
        closed = sum(mt * max(0, (min(finish, resume or finish)-max(day, start)).days) / days for day, resume, mt in exits)
        legacy_mt = min(legacy, (capacity-closed)*utilization)
        legacy -= legacy_mt
        actual = owned = legacy_mt
        added = spend = 0.
        project_rows = []
        for j, (p, begin, online, full) in enumerate(projects):
            ramp = (_ramp_days(finish, online, full)-_ramp_days(start, online, full))/days
            new = p["raw_mt"] * p["yield_ratio"] * ramp
            construction = max(0, (min(finish, online)-max(start, begin)).days)
            gross = p["remaining_bn"] * construction / (online-begin).days
            extracted = min(remaining[j], new*utilization)
            added += new if remaining[j] > 0 else 0.
            remaining[j] -= extracted
            actual += extracted
            owned += extracted * p["ownership"]
            spend += gross * p["ownership"]
            project_rows.append(dict(name=p["name"], capacity_mt=new, extracted_mt=extracted,
                                     remaining_mt=remaining[j], spend_bn=gross,
                                     parent_spend_bn=gross*p["ownership"]))
        tonnes = actual * 1e6
        whole_unit = mine_dps / (base*1e6) * (price-cost)/(reference-reference_cost)
        unit = whole_unit * owned/actual if actual else 0.
        other = _number(assumption["noncoal_cash"], "集团其余业务每股现金")
        rows.append(dict(year=finish.year, production_tonnes=tonnes, coal_cash_per_tonne=unit,
            segment_cash=assumption.get("segment_cash", {}) if i < len(annual_plan) else {},
            noncoal_cash=other if i < len(annual_plan) else 0., development_cash=spend/shares*payout,
            development_source="归母剩余发展投入÷股本×派息率，已在股息推导中扣除一次"))
        details.append(dict(price=price, utilization=utilization, closed_mt=closed, new_mt=added,
                            parent_spend_bn=spend, projects=project_rows))
    last = rows[-1]
    tail = dict(annual_production_tonnes=last["production_tonnes"], coal_cash_per_tonne=last["coal_cash_per_tonne"])
    output = project_coal_reserves(**common, base_production_tonnes=base_production_tonnes, annual_plan=rows,
                                   coal_tail=tail, idle_tail=not tail["annual_production_tonnes"])
    stocks = [("存量煤矿", legacy, (capacity-closed)*utilization, whole_unit)]
    stocks.extend((p["name"], balance, p["raw_mt"]*p["yield_ratio"]*utilization, whole_unit*p["ownership"])
                  for balance, (p, *_) in zip(remaining, projects) if p["raw_mt"])
    mines = [dict(name=name, **finite_tail(mt*1e6, rate*1e6, unit, mt/rate if rate else 0.))
             for name, mt, rate, unit in stocks]
    output["coal_tail"] = dict(mines=mines, opening_reserves_tonnes=sum(m["opening_reserves_tonnes"] for m in mines),
                               closing_reserves_tonnes=sum(m["closing_reserves_tonnes"] for m in mines))
    for row, detail in zip(output["rows"], details):
        row.update(detail)
        if row["total_cash"] < 0:
            raise ValueError(f"{row['year']}可分配现金不足，缺少内部资金或融资假设，不能给出负股息")
    window = len(annual_plan)
    output["coal_tail"]["transition_rows"] = output["rows"][window:]
    output["coal_tail"]["window_end_reserves_tonnes"] = output["rows"][window-1]["closing_reserves_tonnes"]
    output["rows"] = output["rows"][:window]
    output["method"] = "投退产和煤价调度决定实采；归母盈利扣归母发展投入后按派息率估分配。"
    return output
