"""Sell a physical volume at a realized unit price with a cash outlay per unit."""
from math import isfinite

from .cashflow import anniversary_period
from .funding import fund_cash
from .model_specs import annual
from .models import Projection, ProjectionYear
from .nuclear import balance_anchor


def sales_cases(history, disclosures):
    records = []
    for year in history.years:
        facts = disclosures.get(str(year.year))
        if not facts or not year.filing_date or not history.current_price_date or year.filing_date > history.current_price_date:
            continue
        if year.fcf is None or year.net_income is None or facts.get("group_profit") is None:
            continue
        tonnes = sum(product["tonnes"] for product in facts["products"])
        sales = sum(product["sales_wan"] for product in facts["products"])
        if tonnes <= 0 or facts["group_profit"] <= 0:
            raise ValueError("销量及用于归属分摊的集团利润须为正")
        principal = facts.get("finance_principal")
        principal_flow = (principal["customer_deposits_received"] - principal["loans_advanced"]
                          - principal["bank_deposits_placed"] - principal["interbank_lending"]) if principal is not None else 0
        cash = (year.fcf - principal_flow) * year.net_income / facts["group_profit"] / 10000
        records.append((tonnes, sales, cash, str(year.year)))
    if not records:
        raise ValueError("缺少报价日前同一年度的销量、销售收入及归母现金参照")
    count = len(records)
    average = tuple(sum(row[i] for row in records) / count for i in range(3))
    ordered = sorted(records, key=lambda row: row[2])
    anchors = (ordered[0], (*average, "、".join(row[3] for row in records)), ordered[-1])
    return {key: (dict(sales_tonnes=tonnes, realization_wan_t=sales/tonnes,
                      cash_outlay_wan_t=(sales-cash)/tonnes), period)
            for key, (tonnes, sales, cash, period) in zip(("low", "base", "high"), anchors)}


def sales_projection(history, scenario, driver, years):
    shares = history.current_shares or history.latest.shares
    price = history.current_price_fin
    balance = balance_anchor(history)
    filed_years = [y for y in history.years if y.filing_date and y.filing_date <= history.current_price_date]
    latest_filed = max(filed_years, key=lambda y: y.period_end, default=None)
    cash = balance["cash"] if balance else latest_filed.cash if latest_filed else None
    if not shares or shares <= 0:
        raise ValueError("缺少普通股股数")
    rows, schedule, params = [], [], []
    for i in range(years):
        period = anniversary_period(history.current_price_date, i+1)
        v = annual(driver.drivers, i)
        volume, selling, outlay = (v[k] for k in ("sales_tonnes", "realization_wan_t", "cash_outlay_wan_t"))
        if not all(isfinite(x) for x in (volume, selling, outlay)) or min(volume, selling) < 0:
            raise ValueError("销量和实现价需为非负有限数，单位现金支出须为有限数")
        flow = volume * (selling-outlay) * 10000
        if flow < 0 and cash is None:
            raise ValueError("该销量与价差产生资金缺口，缺少可用资金")
        if flow < 0 and cash + flow < 0:
            if not price or price <= 0:
                raise ValueError("经营亏损超过现有现金，缺少增发价")
            funding = fund_cash(flow, cash, price)
        else:
            funding = dict(closing_cash=cash + flow if flow < 0 else cash,
                           new_shares=0.0, distribution=max(flow, 0.0))
        shares += funding["new_shares"]
        cash = funding["closing_cash"]
        rows.append(ProjectionYear(period["year"], volume*selling*10000, None, None,
                                   None, None, funding["distribution"], shares, None))
        schedule.append(dict(**period, **v, cash_before_funding=flow, **{k: funding[k] for k in
                             ("closing_cash", "new_shares", "distribution")}))
        params.append(dict(year=period["year"], **v))
    if schedule[-1]["cash_before_funding"] < 0:
        raise ValueError("末年每吨现金仍亏损，维持该水平无法给出持续经营尾值")
    return Projection(scenario, driver.label, rows, driver.drivers,
                      bridge=dict(annual_path=schedule, parameter_path=params, valuation_date=str(history.current_price_date)),
                      perpetual_growth=0.0, cash_flow_basis="fcfe", terminal_mode="perpetual",
                      warnings=["各年经营现金扣购建长期资产付现，剔除单列的财务公司存贷款及拆借本金，保留金融净利息。按归母利润占比折算每吨综合现金，用作经营情景估计。",
                                "正现金视为可分配；缺口先用账上可用现金再按报价增发。期后维持末年销量和单位现金，不假定增长。"])

