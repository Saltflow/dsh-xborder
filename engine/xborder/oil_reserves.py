"""Quote-date oil reserves, segment cash and finite replacement scenarios."""
from datetime import date, timedelta
from math import isfinite

from .model_specs import annual
from .models import Projection, ProjectionYear


def exploration_cash(data):
    if "expensed_exploration_mm" in data:
        return ((data["expensed_exploration_mm"]-data["noncash_dry_holes_mm"])
                * data["group_profit_mm"]/data["pretax_profit_mm"])
    return data["cash_capex_mm"] * data["exploration_spend_mm"] / data["total_accrued_capex_mm"]


def annual_capacity_reference(data):
    end = date.fromisoformat(data["operations_date"])
    start = date.fromisoformat(data["reserve_date"])
    return data["production_mmboe"] * (date(end.year,12,31)-date(end.year-1,12,31)).days / (end-start).days


def replacement_cost(data):
    # Budget proxy for replacing current output, not geological finding cost per discovery.
    return exploration_cash(data) / data["production_mmboe"]


def project_oil(history, scenario, driver, years, data, reference_prices, levy):
    quote = history.current_price_date
    reserve = date.fromisoformat(data["reserve_date"])
    end = date.fromisoformat(data["operations_date"])
    filed = date.fromisoformat(data["published"])
    if reserve != date(end.year-1,12,31) or not reserve < end <= filed <= quote or end.year != quote.year:
        raise ValueError("缺少覆盖报价年度且报价日前已公布的储量、产量与现金桥")
    if history.latest.year > reserve.year or history.company.financial_currency != "CNY":
        raise ValueError("油气经营与财报期间或币种不匹配")
    days = (end - reserve).days
    elapsed = (quote - end).days
    production = data["production_mmboe"]
    daily = production / days
    consumed = production + daily * elapsed
    balance = data["reserves_mmboe"] - consumed
    if balance < 0:
        raise ValueError("累计产量超过披露储量，请补充同口径的储量变动")
    parent = data["owner_profit_mm"] / data["group_profit_mm"]
    group_cash = data["cfo_mm"] - data["cash_capex_mm"]
    estimated_cash_mm = data["cash_mm"] + elapsed / days * group_cash
    payment = sum(event["amount_mm"] for event in data["payments"]
                  if end < date.fromisoformat(event["paid"]) <= quote)
    cash = (estimated_cash_mm - payment) * 1e6
    if cash < 0:
        raise ValueError("报价日推算现金出现缺口，需要补充融资或支出资料")
    debt = sum(data["debt_components_mm"]) * 1e6
    shares = history.current_shares or data["shares"]
    if not shares or shares <= 0:
        raise ValueError("油气估值缺少已发行股数")
    fx = data["usd_cny"]
    segments = data.get("segment_profit_mm")
    upstream = segments["upstream"] / sum(segments.values()) if segments else 1.0
    oil, gas, cost = reference_prices
    cost_anchor = data.get("unit_cost_usd_boe", cost)
    cost_basis = data.get("unit_cost_basis", "未登记同期成本，以最近可用披露成本代理。")
    if not isfinite(cost_anchor) or cost_anchor < 0:
        raise ValueError("缺少有效的桶油成本比较基准")
    oil_exposure = data.get("oil_revenue_mm")
    gas_exposure = data.get("gas_revenue_mm")
    if segments:
        # Internal upstream transfers are exposed to prices. They are not added to group revenue.
        oil_exposure = data["oil_mmbbl"] * data["oil_price"] * fx
        gas_exposure = data["domestic_gas_bcf"] * data["gas_price"] * fx
    rows, records, params = [], [], []
    first_start = quote + timedelta(days=1)
    first_end = date(first_start.year, 12, 31)
    t1 = (first_end - quote).days / (date(first_start.year+1,1,1)-date(first_start.year,1,1)).days
    info = dict(valuation_date=str(quote), reserve_date=str(reserve), operations_date=str(end),
        opening_reserves_mmboe=balance, elapsed_production_mmboe=consumed,
        observed_production_mmboe=production, estimated_production_mmboe=daily*elapsed,
        cash_date=str(end), disclosed_cash=data["cash_mm"]*1e6, elapsed_cash_estimate=elapsed/days*group_cash*1e6,
        dividends_paid=payment*1e6, cash=cash, debt=debt, shares=shares, parent_fraction=parent,
        source_data=data, sources=data["sources"], rows=records, basis=data["basis"],
        cost_anchor_usd_boe=cost_anchor, cost_basis=cost_basis)
    capacity = annual_capacity_reference(data)
    info.update(annual_capacity_reference_mmboe=capacity,observed_days=days,
                estimated_days=elapsed,reference_year_days=(date(end.year,12,31)-date(end.year-1,12,31)).days)
    for index in range(years):
        v = annual(driver.drivers, index)
        ratio, finding = v["reserve_replacement"], v["finding_cost_cny_boe"]
        if not all(isfinite(x) and x >= 0 for x in (ratio, finding)) or (ratio > 0 and finding == 0):
            raise ValueError("储量接续比例及成本须非负，有新增储量时须填写正的单位投入")
        price, gas_price, unit_cost = oil*v["price_factor"], gas*v["gas_price_factor"], cost*v["cost_factor"]
        if min(price,gas_price,unit_cost) < 0 or not 0 <= v["incremental_tax_rate"] <= 1:
            raise ValueError("油气售价、生产成本须非负，所得税率须在0至100%之间")
        start = first_start if not index else date(first_start.year+index,1,1)
        finish = date(start.year,12,31)
        period_days = (finish-start).days+1
        period = period_days/days
        annual_target = capacity*(1+v["volume_growth"])
        target = max(0,annual_target-consumed) if start.year == quote.year else annual_target
        if annual_target < 0:
            raise ValueError("产能变化不能低于−100%")
        produced = min(target,balance)
        addition = produced * ratio
        opening = balance
        balance += addition - produced
        price_delta = oil_exposure*(price/data["oil_price"]-1)
        gas_delta = gas_exposure*(gas_price/data["gas_price"]-1)
        cost_delta = production*(unit_cost-cost_anchor)*fx
        levy_delta = data["domestic_oil_mmbbl"]*fx*(levy(price)-levy(data["oil_price"]))
        profit_basis = data["owner_profit_mm"]
        after_tax = (price_delta+gas_delta-cost_delta-levy_delta)*(1-v["incremental_tax_rate"])*parent
        upstream_profit_unit = (profit_basis*upstream+after_tax)/production
        other_factor = v.get("other_cash_scale", 1)
        exit_years = v.get("other_exit_years", 0)
        if min(other_factor,exit_years) < 0:
            raise ValueError("非上游现金系数及退出倍数须非负")
        other_profit = profit_basis*(1-upstream)*other_factor*period
        profit = (upstream_profit_unit*produced+other_profit)*1e6
        conv = v["fcf_conversion"]
        # Baseline FCF already includes exploration. Remove its budget proxy once
        # and charge exactly the selected replacement spending; development stays embedded.
        upstream_unit_cash = upstream_profit_unit*conv + exploration_cash(data)*parent/production
        new_spend = addition*finding*parent
        other_cash = other_profit*conv
        flow = (produced*upstream_unit_cash + other_cash-new_spend)*1e6
        # Group sales cannot be inferred from upstream intersegment transfers.
        revenue = None if segments else (data["revenue_mm"]+price_delta+gas_delta)*produced/production*1e6
        rows.append(ProjectionYear(start.year,revenue,profit,profit/shares,None,None,flow,shares,None))
        params.append(dict(year=start.year, **v))
        records.append(dict(year=start.year, period_start=str(start),period_end=str(finish),discount_years=t1+index,
            price=price,gas_price=gas_price,cost=unit_cost,usd_cny=fx,production=produced,planned_production=target,
            annual_target_mmboe=annual_target,elapsed_period_days=period_days,
            opening_reserves=opening,reserve_additions=addition,remaining_reserves=balance,replacement_cost=new_spend*1e6,
            upstream_cash=produced*upstream_unit_cash*1e6,other_cash=other_cash*1e6,fcf=flow,
            net_income=profit,fcf_conversion=conv,oil_delta=price_delta,gas_delta=gas_delta,cost_delta=cost_delta,levy_delta=levy_delta))
    year_days=(date(finish.year+1,1,1)-date(finish.year,1,1)).days
    annual_capacity=annual_target
    tail_years=balance/annual_capacity if annual_capacity else 0
    info["other_exit_value"]=other_cash*year_days/period_days*exit_years*1e6
    info["tail_capacity_mmboe"]=annual_capacity
    info["tail_unit_cash_cny_boe"]=upstream_unit_cash
    note = ("报表截止后按最近披露日均产量和经营现金减现金资本支出推算至报价日，扣已派现金股息，"
            "借款余额持平。已过期间没有可核实的新探明量，暂仅扣产量。持有现金仅计现金等价物。"
            "集团资金及流量按近期归母利润占比分摊，净债务在报价日调整一次。"
            "首年填写全年目标，已完成的产量只计一次。勘探投入按预算代理，新增储量下一期参与开采；"
            "参考情景按显式窗口等量接续，窗口后停止。未单独建模退役支出或公司各油田成功概率。")
    bridge=dict(valuation_date=str(quote), oil_reserves=info,operating_path=records,parameter_path=params,
                price_usd_bbl=records[0]["price"],production_mmboe=records[0]["production"],
                lifting_cost_usd_boe=records[0]["cost"],usd_cny=fx)
    return Projection(scenario=scenario,label=driver.label,years=rows,assumptions=driver.drivers,
        bridge=bridge,warnings=[note,data["basis"],cost_basis],cash_flow_basis="fcff",net_debt=(debt-cash)*parent,
        terminal_mode="exhaustible",reserve_start_mmboe=info["opening_reserves_mmboe"],
        reserve_life_years=info["opening_reserves_mmboe"]/(daily*year_days),
        reserve_end_mmboe=balance,reserve_tail_years=tail_years,reserve_tail_cash_flow=annual_capacity*upstream_unit_cash*1e6)
