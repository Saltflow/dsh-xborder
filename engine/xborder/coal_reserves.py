"""Finite coal cash flow with an explicitly separate non-coal business.

This module is an arithmetic helper, not a source of reserves or forecasts.
All amounts must use the same stated cash-flow basis and currency.  Coal unit
cash is assumed to scale linearly with actual production, including a partial
last year; callers must explicitly support that approximation.  In particular,
this does not independently model fixed costs, taxes, shutdown or restoration.
"""

from __future__ import annotations

from datetime import date
from math import exp, expm1, floor, isfinite, log1p

from .util import anniversary as _anniversary


def _number(value, name, *, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} 必须是有限数值，不能缺失或默认补零")
    value = float(value)
    if nonnegative and value < 0:
        raise ValueError(f"{name} 不能为负")
    return value


def _source(sources, key):
    value = sources.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"缺少 {key} 的来源或明确研究假设")
    return value.strip()


def _years_until(start, end):
    if end <= start:
        return 0.
    whole = end.year - start.year
    if _anniversary(start, start.year + whole) > end:
        whole -= 1
    mark = _anniversary(start, start.year + whole)
    following = _anniversary(start, mark.year + 1)
    return whole + (end - mark).days / (following - mark).days


def finite_tail(remaining, production, unit_cash, life):
    if not isfinite(life):
        raise ValueError("尾期开采年限超出计算范围")
    full = floor(life)
    return dict(opening_reserves_tonnes=remaining, annual_production_tonnes=production,
                coal_cash_per_tonne=unit_cash, full_years=full, final_fraction=life-full,
                final_production_tonnes=(life-full)*production,
                closing_reserves_tonnes=max(0., remaining-production*life))


def project_coal_reserves(*, reserves_tonnes=None, base_production_tonnes, annual_plan,
                          coal_tail, noncoal_tail_value, basis, currency, sources, unit_label="吨", anchor=None,
                          reserve_basis="geological", expiry=None, licensed_annual_capacity=None,
                          capacity_basis=None, mine_schedule=None, idle_tail=False, noncoal_tail_mode="exit", other_segments=None):
    """Build auditable years and a finite coal tail, without financial reclassification.

    ``annual_plan`` is a non-empty list of consecutive year dictionaries with
    ``year``, ``production_tonnes``, ``coal_cash_per_tonne`` and
    ``noncoal_cash``. Each coal unit cash input includes all allocated costs
    on the chosen basis. Zero is a valid explicit observation; None is not.

    ``coal_tail`` is required when reserves remain and must provide a positive
    ``annual_production_tonnes`` and ``coal_cash_per_tonne``. These values are
    explicitly held constant until reserves are depleted, not inferred from
    the last forecast year. The final partial year's cash is proportional to
    its production. If reserves are exhausted, no coal tail is required.

    ``noncoal_tail_value`` is an independently supplied value at the end of the
    explicit forecast (not an annual flow), in the same units/basis; it may be
    zero only if the caller explicitly supplies and justifies it.  No perpetual
    value or exit multiple is implicitly constructed here.  ``sources`` must
    identify ``reserves``, ``base_production``, ``coal_cash``, ``noncoal_cash``,
    ``noncoal_tail`` and, for a remaining coal tail, ``coal_tail``. These can be
    documented user assumptions rather than falsely presented as disclosures.

    The result contains cash flows only: net debt, FX and share conversion are
    the calling valuation chain's responsibility and must each be applied once.
    """
    if other_segments is not None:
        weights = other_segments["weights"]
        if not weights or abs(sum(_number(v, "分部现金分配权重") for v in weights.values()) - 1) > 1e-9:
            raise ValueError("分部权重必须加总为1，含其他与抵销")
        allocated = []
        for row in annual_plan:
            overrides = row.get("other_cash_overrides", {})
            if not isinstance(overrides, dict) or set(overrides) - weights.keys():
                raise ValueError("未知分部现金覆写")
            pool = _number(row.get("noncoal_cash"), "其他业务现金")
            cash = {k: pool*w if overrides.get(k) is None else _number(overrides[k], k) for k,w in weights.items()}
            allocated.append({**row, "noncoal_cash": sum(cash.values()), "segment_cash": cash})
        annual_plan = allocated
    if (basis == "dps_per_share" and noncoal_tail_mode == "continue" and annual_plan
            and _number(annual_plan[-1].get("noncoal_cash"), "集团其余业务末期分配") < 0):
        raise ValueError("矿井耗尽后的永久负缺口不能当作负股息，请调整其余业务收尾或融资方案")
    if mine_schedule is not None:
        from .coal_succession import project_schedule
        if reserve_basis != "geological" or expiry is not None or licensed_annual_capacity is not None:
            raise ValueError("煤矿接续须使用可采储量口径")
        try:
            return project_schedule(mine_schedule, annual_plan, base_production_tonnes, anchor,
                reserves_tonnes=reserves_tonnes, noncoal_tail_value=noncoal_tail_value,
                noncoal_tail_mode=noncoal_tail_mode,
                basis=basis, currency=currency, sources=sources, unit_label=unit_label)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"煤矿接续输入不完整：{exc}") from exc
    if not isinstance(unit_label, str) or not unit_label.strip():
        raise ValueError("实物计量单位缺失")
    licensing = reserve_basis == "license_capacity"
    if reserve_basis not in ("geological", "license_capacity"):
        raise ValueError("未知储量或许可生产预算口径")
    if licensing:
        if not isinstance(anchor, date) or not expiry or not isinstance(capacity_basis, str) or not capacity_basis.strip():
            raise ValueError("许可期模型需要报价日、许可到期日与年产量预算依据")
        end = date.fromisoformat(expiry)
        capacity = _number(licensed_annual_capacity, "年产量预算上限", nonnegative=True)
        budget = capacity * _years_until(anchor, end)
        initial = budget if reserves_tonnes is None else min(budget, _number(reserves_tonnes, "输入产量预算", nonnegative=True))
    else:
        if expiry is not None or licensed_annual_capacity is not None:
            raise ValueError("使用到期日和许可年产量前请指定 license_capacity")
        initial = _number(reserves_tonnes, "基期可采储量", nonnegative=True)
    base = _number(base_production_tonnes, "基期年产量（吨）", nonnegative=True)
    if basis not in ("fcff_total", "fcfe_total", "dps_per_share"):
        raise ValueError("现金口径须明确为 fcff_total、fcfe_total 或 dps_per_share")
    if not isinstance(currency, str) or not currency.strip():
        raise ValueError("必须明确现金流币种")
    if not isinstance(sources, dict):
        raise ValueError("必须提供各项数据来源或研究假设")
    required = ("reserves", "base_production", "coal_cash", "noncoal_cash", "noncoal_tail")
    provenance = {key: _source(sources, key) for key in required}
    if noncoal_tail_mode not in ("continue", "exit", "none"):
        raise ValueError("其余业务期末处理须为持续经营、一次退出或不计收尾")
    noncoal_terminal = _number(noncoal_tail_value, "非煤预测期后价值（一次退出）") if noncoal_tail_mode == "exit" else 0.
    if not isinstance(annual_plan, list) or not annual_plan:
        raise ValueError("必须提供逐年煤炭与非煤现金计划")

    remaining = initial
    rows = []
    previous_year = None
    for item in annual_plan:
        if not isinstance(item, dict):
            raise ValueError("逐年计划必须是对象")
        year = item.get("year")
        if isinstance(year, bool) or not isinstance(year, int):
            raise ValueError("逐年计划的年份必须是整数")
        if previous_year is not None and year != previous_year + 1:
            raise ValueError("逐年计划必须按连续年份排列")
        previous_year = year
        planned = _number(item.get("production_tonnes"), f"{year}计划产量", nonnegative=True)
        unit_cash = _number(item.get("coal_cash_per_tonne"), f"{year}煤炭单位现金")
        noncoal_cash = _number(item.get("noncoal_cash"), f"{year}非煤现金")
        opening = remaining
        changes = ("reserve_additions_tonnes", "reserve_retirements_tonnes",
                   "development_cash", "embedded_development_cash")
        provenance_row = _source(item, "development_source") if any(k in item for k in changes) else ""
        additions, retired, spend, embedded = (
            _number(item.get(key, 0), f"{year} {key}", nonnegative=True) for key in changes
        )
        if additions and "development_cash" not in item:
            raise ValueError(f"{year} 新增可采储量须注明取得及开发花费；无增量支出时填写零并说明依据")
        available = opening + additions - retired
        if available < 0:
            raise ValueError(f"{year} 核销的储量超过可用储量")
        if licensing:
            start = _anniversary(anchor, year - 1)
            fraction = min(1., _years_until(start, end))
            produced = min(available, min(planned, capacity) * fraction)
        else:
            produced = min(planned, available)
        remaining = available - produced
        coal_cash = produced * unit_cash + embedded - spend
        if not isfinite(coal_cash) or not isfinite(coal_cash + noncoal_cash):
            raise ValueError(f"{year}现金流数值超出计算范围")
        rows.append(dict(year=year, opening_reserves_tonnes=opening,
                         planned_production_tonnes=planned, production_tonnes=produced,
                         closing_reserves_tonnes=remaining, coal_cash_per_tonne=unit_cash,
                         reserve_additions_tonnes=additions, reserve_retirements_tonnes=retired,
                         development_cash=spend, embedded_development_cash=embedded,
                         development_source=provenance_row, coal_cash=coal_cash, noncoal_cash=noncoal_cash,
                         total_cash=coal_cash + noncoal_cash, segment_cash=item.get("segment_cash", {})))

    tail = dict(opening_reserves_tonnes=remaining, annual_production_tonnes=None,
                coal_cash_per_tonne=None, full_years=0, final_fraction=0.0,
                final_production_tonnes=0.0, closing_reserves_tonnes=remaining)
    horizon = _anniversary(anchor, rows[-1]["year"]) if licensing else None
    if idle_tail:
        provenance["coal_tail"] = _source(sources, "coal_tail")
        if not coal_tail or coal_tail.get("annual_production_tonnes") != 0:
            raise ValueError("尾期闲置须明确零产量")
        tail.update(annual_production_tonnes=0., coal_cash_per_tonne=0., idle=True)
    elif remaining > 0 and (not licensing or end > horizon and capacity > 0):
        if not isinstance(coal_tail, dict):
            raise ValueError("尚有可采储量，必须提供有限尾期产量和单位现金假设")
        production = _number(coal_tail.get("annual_production_tonnes"), "尾期年产量", nonnegative=True)
        if production == 0:
            raise ValueError("有剩余储量时尾期年产量必须为正，不能假设永续不开采")
        unit_cash = _number(coal_tail.get("coal_cash_per_tonne"), "尾期煤炭单位现金")
        provenance["coal_tail"] = _source(sources, "coal_tail")
        if licensing:
            production = min(production, capacity)
        life = remaining / production
        if licensing:
            life = min(life, _years_until(horizon, end))
        tail = finite_tail(remaining, production, unit_cash, life)
        if not licensing:
            tail["closing_reserves_tonnes"] = 0.

    return dict(basis=basis, currency=currency.strip(), unit_label=unit_label, reserve_basis=reserve_basis,
                expiry=expiry, licensed_annual_capacity=licensed_annual_capacity, capacity_basis=capacity_basis,
                reserves_tonnes=initial,
                base_production_tonnes=base, sources=provenance, rows=rows,
                coal_tail=tail, noncoal_tail_mode=noncoal_tail_mode, noncoal_tail_value=noncoal_terminal,
                method="单位采掘现金乘实际产量，加回其中已含的开发款并扣当期实际预算；其他业务尾值单列")


def project_deposits(*, deposits, annual_plan, noncoal_tail_value, basis, currency, sources, anchor=None):
    """Add cash in one financial basis, while each deposit retains its physical unit."""
    if not isinstance(deposits, list) or not deposits or not isinstance(annual_plan, list) or not annual_plan:
        raise ValueError("须提供矿种清单及其他业务年度现金计划")
    if not isinstance(sources, dict):
        raise ValueError("其他业务的现金和尾值须有来源")
    references = {key: _source(sources, key) for key in ("noncoal_cash", "noncoal_tail")}
    if any(set(row) != {"year", "noncoal_cash"} for row in annual_plan):
        raise ValueError("多矿种集团年度计划只允许 year 与 noncoal_cash")
    rows = [dict(year=row["year"], coal_cash=0.0, noncoal_cash=_number(row["noncoal_cash"], "其他业务现金"))
            for row in annual_plan]
    paths = []
    ids = set()
    for deposit in deposits:
        if not isinstance(deposit, dict) or not isinstance(deposit.get("id"), str) or not deposit["id"].strip():
            raise ValueError("每个矿种须提供唯一名称")
        name = deposit["id"]
        if name in ids:
            raise ValueError(f"矿种重复：{name}")
        ids.add(name)
        if "unit_label" not in deposit:
            raise ValueError(f"{name} 缺少实物单位")
        args = {key: value for key, value in deposit.items() if key != "id"}
        if any("noncoal_cash" in row for row in args["annual_plan"]):
            raise ValueError("其他业务现金只可在集团层计入一次")
        args["annual_plan"] = [{**row, "noncoal_cash": 0} for row in args["annual_plan"]]
        args["sources"] = {**args["sources"], **references}
        result = project_coal_reserves(**args, basis=basis, currency=currency, noncoal_tail_value=0, anchor=anchor)
        if [row["year"] for row in result["rows"]] != [row["year"] for row in rows]:
            raise ValueError("各矿种与集团须使用同一组预测年份")
        paths.append(dict(id=name, **result))
        for total, part in zip(rows, result["rows"]):
            total["coal_cash"] += part["coal_cash"]
    for row in rows:
        row["total_cash"] = _number(row["coal_cash"] + row["noncoal_cash"], "合计现金")
    return dict(deposits=paths, rows=rows, basis=basis, currency=currency, sources=references,
                noncoal_tail_value=_number(noncoal_tail_value, "其他业务期末价值"))


def _development_path(plan, project, quote, balance_date, scenario, parent_share):
    """Replace recurring embedded project spend with the remaining dated construction budget."""
    planned = date(project["construction_years"][scenario], project["first_output_month"][scenario], 1)
    if quote >= planned:
        raise ValueError("计划投产日已过，需核对实际投产及支出后更新储量/产量桥")
    ratio = project["budget_mm"] / project["mine_one_budget_mm"]
    # Mine 2 progress is not separately disclosed in the major CIP table.
    # Scale mine 1's cumulative CIP and H1 additions by the budget ratio.
    annual_embedded = project["mine_one_h1_development_mm"] * ratio * 2 * 1e6
    spent = project["mine_one_wip_mm"] * ratio * 1e6 + annual_embedded * _years_until(balance_date, quote)
    remaining = max(0., project["budget_mm"] * 1e6 - spent) * project["ownership"]
    capacity = project["capacity_mt_per_year"] * 1e6
    displaced = project["displaced_existing_fraction"][scenario]
    ramp = project["ramp_years"][scenario]
    duration = (_anniversary(planned, planned.year + ramp) - planned).days

    def ramp_area(day):
        elapsed = max(0, (day - planned).days)
        before_plateau = min(duration, elapsed)
        return before_plateau ** 2 / (2 * duration) + max(0, elapsed - duration)

    detail = (f"{project['name']}：财年报项目表 {project['budget_source']}；半年报在建工程及矿区表 "
              f"{project['progress_source']}；建设计划 {project['schedule_source']}。两井设计年产共"
              f"{capacity/1e6:g}百万吨、归属{project['ownership']:.0%}。新街{project['mine_reserve_mt_already_in_group']:g}"
              f"百万吨已计入集团储量。研究假设：二井沿用一井投资完成比例；按一井半年在建工程增加额"
              f"估算已含现金支出并依两井预算放大。报价日后剩余归属建造款{remaining/1e8:.2f}亿元"
              f"均匀支付至{planned}。从该月按{ramp}年线性爬坡，{displaced:.0%}用于替代现有产量；"
              "商品煤产出按设计产能近似，未取得单矿售价成本，按集团单位现金及新矿权益比例调整。")
    for row in plan["annual_plan"]:
        start, end = (_anniversary(quote, row["year"] - offset) for offset in (1, 0))
        days = max(0, (min(end, planned) - start).days)
        extraction = capacity * (ramp_area(end) - ramp_area(start)) / (end-start).days
        previous = row["production_tonnes"] - extraction * displaced
        if previous < 0:
            raise ValueError("接续项目的替代量超过原有生产计划")
        rate = row["coal_cash_per_tonne"]
        production = previous + extraction
        row.update(production_tonnes=production,
                   coal_cash_per_tonne=rate * (previous + extraction * project["ownership"] / parent_share) / production,
                   reserve_additions_tonnes=0, development_cash=remaining * days / (planned-quote).days,
                   embedded_development_cash=annual_embedded * parent_share, development_source=detail)
    last = plan["annual_plan"][-1]
    if _anniversary(quote, last["year"]) < _anniversary(planned, planned.year + ramp):
        raise ValueError("显式预测期未覆盖建设和爬坡，须延长预测期")
    plan["coal_tail"].update(annual_production_tonnes=last["production_tonnes"],
                             coal_cash_per_tonne=last["coal_cash_per_tonne"] + last["embedded_development_cash"]/last["production_tonnes"])
    plan["sources"]["coal_tail"] += "尾期单位现金已剔除基期中分摊的该项目建设款。"
    plan["sources"]["coal_cash"] += detail


def _attach_segments(plan, facts, pool, source):
    if profit := facts.get("other_segment_profit"):
        if pool <= 0:
            raise ValueError("分部现金分摊缺少正的其余业务利润基数")
        weights = {k: v/pool for k, v in profit.items()}
        weights["其他与合并抵销"] = 1-sum(weights.values())
        plan["other_segments"] = dict(weights=weights, source=f"{source} {facts['segment_measure']}")
        for row in plan["annual_plan"]:
            row["other_cash_overrides"] = dict.fromkeys(weights)
    return plan


def _distribution_plan(facts, quote, scenario, years, history):
    """Use the dated parent distribution; segment allocation uses own-mined gross profit."""
    source, quarterly = facts["annual_source"], facts["quarterly_source"]
    reserve_day = date.fromisoformat(facts["reserve_date"])
    year = reserve_day.year + 1
    output = facts["actual_mt"]
    end = date(year, 9, 30)
    used = output["nine_months"]
    production_rate = used * 12 / 9
    production_source = quarterly
    if quote >= date.fromisoformat(facts["operations_published"]):
        end = date.fromisoformat(facts["operations_end"])
        used = output["ten_months"]
        production_rate = used * 12 / 10
        production_source = facts["operations_source"]
    remaining = (facts["recoverable_mt"] - used - production_rate * _years_until(end, quote)) * 1e6
    eps = facts["cas_eps"]
    latest_eps = eps["nine_months"] * 12/9
    shares = facts["shares_bn"]
    payout = facts["annual_distribution_bn"] / (shares * eps["fy"])
    anchor = None
    profit, output_mt = latest_eps, production_rate
    if "succession" in facts:
        from .coal_succession import earnings_anchor, schedule_inputs
        anchor = earnings_anchor(facts, quote, history)
        profit = anchor["eps"]
    elif scenario != "base":
        order = {"low": min, "high": max}[scenario]
        profit = order(eps["prior_fy"], eps["fy"], latest_eps)
        output_mt = order(output["annual"], production_rate)
    fraction = facts["own_mining_gross"] / facts["total_gross"]
    production = output_mt * 1e6
    unit = profit * payout * fraction / production
    other = profit * payout * (1-fraction)
    sources = dict(
        reserves=f"{source} 煤炭储量情况表：{facts['recoverable_mt']}百万吨可采储量，时点{reserve_day}。"
                 f"{facts['output_unit']}。扣至{end}已开采{used}百万吨，按同期年化产量估算至{quote}，未假定新增。",
        base_production=f"{production_source} 期内产量{used}百万吨，年化{production_rate:.2f}百万吨。",
        coal_cash=f"{source} 产品毛利与利润分配表；{quarterly} CAS 每股收益。以FY实际全年股息"
                  f"除同口径CAS盈利得到派息率{payout:.2%}。自产毛利/集团毛利{fraction:.2%}代理采矿股息占比。"
                  f"基准用前三季年化EPS；低/高在此前两财年EPS及前三季年化EPS中取极值；当前情景EPS {profit:.3f}，"
                  f"除情景产量{output_mt:.2f}百万吨得每吨对每股股息贡献。FY产量与最新累计年化构成产量情景。"
                  "毛利拆分、派息率稳定及一比一储量折算均为研究假设。",
        noncoal_cash=f"{source} 报告产品表：其他业务包含贸易等，以集团股息乘其余毛利份额估算；未来每满12个月支付。",
        coal_tail=f"{years}年之后按末期采量和单位股息开采，资源耗尽后停产。",
        noncoal_tail=f"{quarterly} 维持末年分配、零增长是持续经营假设。若选择退出，归母权益/股本×其他业务毛利份额仅作可改的处置回款参考。")
    plan = dict(reserves_as_of=quote.isoformat(), reserves_tonnes=remaining,
                base_production_tonnes=production_rate * 1e6, basis="dps_per_share",
                currency="CNY", sources=sources, annual_plan=[
                    dict(year=quote.year+i, production_tonnes=production, coal_cash_per_tonne=unit, noncoal_cash=other)
                    for i in range(1, years+1)],
                coal_tail=dict(annual_production_tonnes=production, coal_cash_per_tonne=unit),
                noncoal_tail_mode="continue", noncoal_tail_value=facts["owner_equity_bn"]/shares * (1-fraction))
    if anchor:
        plan = schedule_inputs(facts, quote, scenario, plan, payout, anchor, fraction)
    return _attach_segments(plan, facts, facts["total_gross"] - facts["own_mining_gross"], source)


def disclosed_coal_plan(facts, quote, scenario, years, history=None):
    """Estimate operating shareholder cash from two post-deal consolidated disclosures.

    Amounts in both cumulative observations are RMB millions, output is in RMB.
    Every observation uses the same consolidated perimeter, including trading.
    Treat cash remaining after investment, leases and interest as available to
    equity with no recurring net borrowing. Allocate the parent's portion by
    relative profits; the residual includes consolidation and head office.
    """
    if quote is None or quote < date.fromisoformat(facts["quarterly_published"]):
        raise ValueError("报价日早于已整理煤炭分部财务披露，不能使用未来资料")
    if facts.get("mode") == "distributions":
        return _distribution_plan(facts, quote, scenario, years, history)
    quarterly_end = date.fromisoformat(facts["quarterly_end"])
    reserve_date = date.fromisoformat(facts["reserve_date"])
    h1, ytd = facts["h1"], facts["nine_months"]
    quarter = {key: value - h1[key] for key, value in ytd.items()}
    document = facts["quarterly_source"]
    end = quarterly_end
    cumulative = ytd["production_mt"]
    daily = quarter["production_mt"] / (end - reserve_date).days
    physical_source = document
    if quote >= date.fromisoformat(facts["operations_published"]):
        end = date.fromisoformat(facts["operations_end"])
        cumulative = facts["operations_ytd_mt"]
        daily = (cumulative - ytd["production_mt"]) / (end - quarterly_end).days
        physical_source = facts["operations_source"]
    mined = cumulative - h1["production_mt"]
    since = (quote - end).days
    reserves = (facts["jorc_marketable_mt"] - mined - daily * since) * 1e6

    def operating(row, months):
        parent_cash = (row["cfo"] - row["capex"] - row["rights_acquired"] + row["asset_disposals"]
                       + row["associate_dividends"] - row["interest_paid"] - row["lease_principal"]
                       - row["lease_interest"]) * row["owner_profit"] / row["group_profit"]
        mining_share = (row["coal_pbt"] / row["group_pbt"] * row["own_coal_gross"]
                        / (row["own_coal_gross"] + row["trade_gross"]))
        unit_cash = parent_cash * mining_share / row["production_mt"]
        other_cash = parent_cash * (1 - mining_share) * 1e6 * 12 / months
        output = row["production_mt"] * 1e6 * 12 / months
        return output, unit_cash, other_cash, mining_share

    base = operating(ytd, 9)
    observations = [operating(h1, 6), base, operating(quarter, 3)]
    # Independent downside/upside for the three editable operating assumptions.
    # The terminal net-asset allocation uses the same observed nine-month split.
    if scenario == "base":
        production, unit, other = base[:3]
    else:
        select = {"low": min, "high": max}[scenario]
        production, unit, other = (select(row[i] for row in observations) for i in range(3))
    interim = facts["interim_source"]
    basis = (f"半年报 {interim} 业务回顾及财务报表；三季报 {document} pp.10–13,17–22。"
             "重组后合并；归母现金代理=(CFO−资本支出−新增使用权+处置回款+联营股息−付息−租赁本息)"
             "×归母/合并净利润。假设日常净借款为零，剔除一次性收购及配套融资。"
             "采矿权重=煤炭分部税前利润/集团税前利润×自产毛利/(自产+外购毛利)。"
             "按利润分摊集团现金，分部未披露独立现金流；其余包含贸易、其他业务及抵销。")
    method = {"base": "前三季度累计年化", "low": "上半年、单三季及前三季分别年化后各变量取低值",
              "high": "上半年、单三季及前三季分别年化后各变量取高值"}[scenario]
    calibration = "；".join(
        f"{label}年化产量{row[0]/1e6:.2f}百万吨、采矿现金{row[1]:.2f}元/吨、其他现金{row[2]/1e8:.2f}亿元"
        for label, row in zip(("上半年", "前三季", "单三季"), observations))
    sources = {
        "reserves": (f"{interim} p.30：{reserve_date} JORC可售储量{facts['jorc_marketable_mt']:g}百万吨，"
                     f"减截至{end}已产{mined:g}百万吨（{physical_source}）；再减{since}天×"
                     f"{daily:.6f}百万吨/日得到{quote}估算。假设商品煤产量一比一耗用可售储量、无新增储量。"),
        "base_production": f"{document} p.10：前三季商品煤{ytd['production_mt']}百万吨×12/9。",
        "coal_cash": f"{basis}{method}：{calibration}。自产现金除商品煤产量，销售与生产的库存变动按期间平均处理。",
        "noncoal_cash": f"{basis}{method}。未来现金按报价日起每满12个月支付；期间现金不重复计入。",
        "coal_tail": f"经营延续假设：{years}年后按末期产量及单位现金开采至耗尽，末年按余量折算。",
        "noncoal_tail": (f"{document} p.20：归母账面权益{facts['owner_equity_mm']}百万元，"
                         f"乘其他业务税前利润估算占比{1-base[3]:.2%}。默认维持末年现金、零增长；仅在选择一次退出时按此账面代理估算处置回款。"
                         "交易及运输对自有矿的依赖、实际出售折价与关闭费用可在研究情景中调整。"),
    }
    plan = dict(reserves_as_of=quote.isoformat(), reserves_tonnes=reserves,
                base_production_tonnes=base[0], basis="fcfe_total", currency="CNY", sources=sources,
                annual_plan=[dict(year=quote.year + i, production_tonnes=production,
                                  coal_cash_per_tonne=unit, noncoal_cash=other) for i in range(1, years + 1)],
                coal_tail=dict(annual_production_tonnes=production, coal_cash_per_tonne=unit),
                noncoal_tail_mode="continue", noncoal_tail_value=facts["owner_equity_mm"] * 1e6 * (1 - base[3]))
    if project := facts.get("development_project"):
        _development_path(plan, project, quote, reserve_date, scenario, ytd["owner_profit"]/ytd["group_profit"])
    return _attach_segments(plan, facts, ytd["group_pbt"]*(1-base[3]), document)


def coal_tail_value(model, rate):
    """Value the finite coal tail at the end of explicit years; exclude non-coal."""
    r = _number(rate, "折现率")
    if r <= -1:
        raise ValueError("折现率必须大于 -100%")
    if "deposits" in model:
        return _number(sum(coal_tail_value(part, r) for part in model["deposits"]), "分矿尾值合计")
    tail = model["coal_tail"]
    if transition := tail.get("transition_rows"):
        stable = dict(tail, transition_rows=[])
        return (sum(row["coal_cash"]/(1+r)**i for i, row in enumerate(transition, 1))
                + coal_tail_value({"coal_tail": stable}, r)/(1+r)**len(transition))
    if mines := tail.get("mines"):
        return sum(coal_tail_value({"coal_tail": mine}, r) for mine in mines)
    years = tail["full_years"]
    fraction = tail["final_fraction"]
    if not years and not fraction:
        return 0.0
    annual = tail["annual_production_tonnes"] * tail["coal_cash_per_tonne"]
    try:
        if r == 0:
            factor = years + fraction
        else:
            x = log1p(r)
            factor = -expm1(-years * x) / r + fraction * exp(-(years + 1) * x)
        value = annual * factor
    except OverflowError as error:
        raise ValueError("尾期折现超出计算范围") from error
    if not isfinite(value):
        raise ValueError("尾期折现超出计算范围")
    return value


def noncoal_terminal_value(model, rate):
    """Mutually exclusive post-window cash streams, on the original cash basis."""
    mode = model.get("noncoal_tail_mode", "exit")
    if mode == "continue":
        annual = model["rows"][-1]["noncoal_cash"]
        if annual == 0:
            return 0.
        if rate <= 0:
            raise ValueError("非零恒定经营现金的永续现值需要正折现率")
        return annual / rate
    return model["noncoal_tail_value"] if mode == "exit" else 0.


def present_value(model, rate):
    """Return explicit, coal-tail and non-coal-tail PV; do not subtract debt."""
    r = _number(rate, "折现率")
    if r <= -1:
        raise ValueError("折现率必须大于 -100%")
    try:
        mining = other = 0.
        for index, row in enumerate(model["rows"], 1):
            factor = (1 + r) ** index
            mining += row["coal_cash"] / factor
            other += row["noncoal_cash"] / factor
        explicit = mining + other
        horizon_factor = (1 + r) ** len(model["rows"])
        coal = coal_tail_value(model, r) / horizon_factor
        noncoal = noncoal_terminal_value(model, r) / horizon_factor
        total = explicit + coal + noncoal
    except (OverflowError, ZeroDivisionError) as error:
        raise ValueError("现金流折现超出计算范围") from error
    if not all(isfinite(value) for value in (explicit, coal, noncoal, total)):
        raise ValueError("现金流折现超出计算范围")
    return dict(explicit_pv=explicit, mining_window_pv=mining, other_window_pv=other, coal_tail_pv=coal,
                noncoal_tail_pv=noncoal, cash_flow_pv=total)
