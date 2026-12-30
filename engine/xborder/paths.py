"""Explicit equity-cash proxies; policy assumptions are visible in the bridge."""

from .cashflow import anniversary_period
from .funding import fund_cash
from .model_specs import annual
from .models import ProjectionYear
from .util import parse_date

# Research policy 2026-11-14, not company guidance: transition over three
# forecast observations (first observation is paired TTM, otherwise annual).
# Users may override transition_years; 1 means immediate normalization.
TRANSITION_YEARS = 3


def statement_path(history, drivers, assumptions, years, shares, balance):
    latest = history.latest
    paired_ttm = history.ttm_revenue is not None and history.ttm_net_income is not None
    if paired_ttm:
        dates = [parse_date(history.source_notes.get(key)) for key in
                 ("ttm_period_end", "ttm_notice_date", "ttm_update_date")]
        if any(day and day > history.current_price_date for day in dates):
            raise ValueError("TTM 经营数据的报告、披露或更新日期晚于报价日，无法作为当期基准")
    revenue = history.ttm_revenue if paired_ttm else latest.revenue
    profit = history.ttm_net_income if paired_ttm else latest.net_income
    if revenue is None or revenue <= 0 or profit is None:
        raise ValueError("财务路径缺少同口径收入/归母净利润")
    margin = profit / revenue
    start = dict(revenue=revenue, net_income=profit, net_margin=margin, shares=shares)
    growth_path = isinstance(drivers["revenue_growth"], list)
    margin_path = isinstance(drivers["net_margin"], list)
    source_values = drivers
    drivers = annual(source_values, 0)
    roe = drivers["reinvestment_roe"]
    if roe <= 0:
        raise ValueError("增长所需再投资无法估计：再投资ROE须为正；亏损仍保留在路径中")
    transition = drivers.get("transition_years", assumptions.fixed.get("transition_years", TRANSITION_YEARS))
    if transition < 1 or not float(transition).is_integer():
        raise ValueError("transition_years 必须为正整数")
    recent = assumptions.diagnostics.get("recent_growth")
    recent = drivers["revenue_growth"] if recent is None else recent
    equity = balance["equity"]
    if equity is None:
        raise ValueError("财务路径缺少归母权益，无法衔接留存资金")
    # No unobserved liquidation proceeds on contraction; asset release is not
    # inferred from negative growth. Expansion consumes capital at the stated ROE.
    opening_cash = available_cash = drivers.get("available_cash_fin", balance["cash"])
    issue_price = drivers.get("issue_price_fin", history.current_price_fin)
    if available_cash is None:
        raise ValueError("缺少可用资金：提供现金数据或明确覆盖 available_cash_fin")
    previous_profit = profit
    rows, path = [], []
    for i in range(years):
        period = anniversary_period(history.current_price_date, i + 1)
        drivers = annual(source_values, i)
        roe = drivers["reinvestment_roe"]
        issue_price = drivers.get("issue_price_fin", issue_price)
        if roe <= 0:
            raise ValueError("再投资ROE须为正")
        weight = 1.0 if transition == 1 else min(i / (transition - 1), 1.0)
        growth = recent + weight * (drivers["revenue_growth"] - recent)
        if growth_path:
            growth = drivers["revenue_growth"]
        if growth < -1:
            raise ValueError("收入增速低于-100%，输入无效")
        apply_growth = i > 0 or growth_path
        if apply_growth:
            revenue *= 1 + growth
        current_margin = margin + weight * (drivers["net_margin"] - margin)
        if margin_path:
            current_margin = drivers["net_margin"]
        income = revenue * current_margin
        retained = max(income - previous_profit, 0.0) / roe
        funding = fund_cash(income - retained, available_cash, issue_price)
        available_cash = funding["closing_cash"]
        cash = funding["distribution"]
        shares += funding["new_shares"]
        opening = equity
        equity += income - cash + funding["equity_raised"]
        rows.append(
            ProjectionYear(
                year=period["year"],
                revenue=revenue,
                net_income=income,
                eps=income / shares,
                dps=max(cash, 0.0) / shares,
                bvps=equity / shares,
                fcf=cash,
                shares=shares,
                equity=equity,
            )
        )
        path.append(
            dict(
                **period,
                revenue_growth=growth if apply_growth else None,
                reinvestment_roe=roe,
                net_margin=current_margin,
                net_income=income,
                reinvestment=retained,
                fcfe=cash,
                opening_equity=opening,
                closing_equity=equity,
                **funding,
                closing_shares=shares,
            )
        )
        previous_profit = income
    bridge = dict(
        year=rows[0].year,
        revenue_cny_mm=rows[0].revenue / 1e6,
        net_income_cny_mm=rows[0].net_income / 1e6,
        opening=start,
        net_margin=path[0]["net_margin"],
        revenue_growth=path[0]["revenue_growth"],
        anchor="paired_ttm" if paired_ttm else "paired_annual",
        operating_reference_date=(history.source_notes.get("ttm_period_end") if paired_ttm
                                  else latest.period_end.isoformat()),
        transition_years=None if growth_path and margin_path else transition,
        reinvestment_roe=path[0]["reinvestment_roe"],
        annual_path=path,
    )
    source = "滚动十二个月" if paired_ttm else "最新完整财年"
    timing = "首年起逐年采用收入增速" if growth_path else f"首年沿用起点收入，增速按{transition:g}期过渡"
    timing += "，净利率逐年指定" if margin_path else f"，净利率按{transition:g}期过渡"
    warnings = [
        f"归母盈利/再投资股东现金代理。起点为{source}，{timing}。",
        "现金代理=归母利润−利润扩张/再投资ROE；萎缩不假定出售资产回款。"
        "未逐项预测营运资本与资本开支；融资前负现金先消耗可用资金，余额按假设发行价增发；正现金为可分配能力，非分红承诺。",
        "使用杠杆后归母盈利，债务不重复扣除；期初现金作为融资储备，未另加分派或终值；其收益仍在盈利代理中。",
    ]
    warnings.append(
        f"融资假设：可用现金={opening_cash:g}；"
        + (f"发行价={issue_price:g}财报币/股，默认调用时现价，可按情景覆盖；" if issue_price is not None else "无需增发，未使用发行价；") +
        "上述可用现金是模型输入/研究假设，非受限资金核实；零表示不动用现有现金，并非公司现金为零。缺口当年增发、年末分配按期末股数，"
        "原股东不追加出资；不模拟额外贷款或资产出售。"
    )
    if not paired_ttm:
        warnings.append(
            "缺少成对TTM收入/归母利润，采用最新完整年度为起点，未拼接不同期间。"
        )
    return rows, bridge, warnings
