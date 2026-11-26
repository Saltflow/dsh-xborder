"""Finite coal cash flow with an explicitly separate non-coal business.

This module is an arithmetic helper, not a source of reserves or forecasts.
All amounts must use the same stated cash-flow basis and currency.  Coal unit
cash is assumed to scale linearly with actual production, including a partial
last year; callers must explicitly support that approximation.  In particular,
this does not independently model fixed costs, taxes, shutdown or restoration.
"""

from __future__ import annotations

from math import exp, expm1, floor, isfinite, log1p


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


def project_coal_reserves(*, reserves_tonnes, base_production_tonnes, annual_plan,
                          coal_tail, noncoal_tail_value, basis, currency, sources):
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
    initial = _number(reserves_tonnes, "基期可采储量（吨）", nonnegative=True)
    base = _number(base_production_tonnes, "基期年产量（吨）", nonnegative=True)
    if basis not in ("fcff_total", "fcfe_total", "dps_per_share"):
        raise ValueError("现金口径须明确为 fcff_total、fcfe_total 或 dps_per_share")
    if not isinstance(currency, str) or not currency.strip():
        raise ValueError("必须明确现金流币种")
    if not isinstance(sources, dict):
        raise ValueError("必须提供各项数据来源或研究假设")
    required = ("reserves", "base_production", "coal_cash", "noncoal_cash", "noncoal_tail")
    provenance = {key: _source(sources, key) for key in required}
    noncoal_terminal = _number(noncoal_tail_value, "非煤预测期后价值")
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
        produced = min(planned, opening)
        remaining = max(0.0, opening - produced)
        coal_cash = produced * unit_cash
        if not isfinite(coal_cash) or not isfinite(coal_cash + noncoal_cash):
            raise ValueError(f"{year}现金流数值超出计算范围")
        rows.append(dict(year=year, opening_reserves_tonnes=opening,
                         planned_production_tonnes=planned, production_tonnes=produced,
                         closing_reserves_tonnes=remaining, coal_cash_per_tonne=unit_cash,
                         coal_cash=coal_cash, noncoal_cash=noncoal_cash,
                         total_cash=coal_cash + noncoal_cash))

    tail = dict(opening_reserves_tonnes=remaining, annual_production_tonnes=None,
                coal_cash_per_tonne=None, full_years=0, final_fraction=0.0,
                final_production_tonnes=0.0, closing_reserves_tonnes=remaining)
    if remaining > 0:
        if not isinstance(coal_tail, dict):
            raise ValueError("尚有可采储量，必须提供有限尾期产量和单位现金假设")
        production = _number(coal_tail.get("annual_production_tonnes"), "尾期年产量", nonnegative=True)
        if production == 0:
            raise ValueError("有剩余储量时尾期年产量必须为正，不能假设永续不开采")
        unit_cash = _number(coal_tail.get("coal_cash_per_tonne"), "尾期煤炭单位现金")
        provenance["coal_tail"] = _source(sources, "coal_tail")
        life = remaining / production
        if not isfinite(life):
            raise ValueError("尾期开采年限超出计算范围")
        full = floor(life)
        fractional_production = max(0.0, remaining - full * production)
        fraction = fractional_production / production
        tail.update(annual_production_tonnes=production, coal_cash_per_tonne=unit_cash,
                    full_years=full, final_fraction=fraction,
                    final_production_tonnes=fractional_production, closing_reserves_tonnes=0.0)

    return dict(basis=basis, currency=currency.strip(), reserves_tonnes=initial,
                base_production_tonnes=base, sources=provenance, rows=rows,
                coal_tail=tail, noncoal_tail_value=noncoal_terminal,
                method="煤炭单位现金按实际产量线性缩放；非煤预测期后价值为独立输入")


def disclosed_coal_plan(facts, quote, scenario, years):
    """Estimate operating shareholder cash from two post-deal consolidated disclosures.

    Amounts in both cumulative observations are RMB millions, output is in RMB.
    Every observation uses the same consolidated perimeter, including trading.
    Treat cash remaining after investment, leases and interest as available to
    equity with no recurring net borrowing. Allocate the parent's portion by
    relative profits; the residual includes consolidation and head office.
    """
    from datetime import date

    quarterly_end = date.fromisoformat(facts["quarterly_end"])
    if quote is None or quote < date.fromisoformat(facts["quarterly_published"]):
        raise ValueError("报价日早于已整理煤炭分部财务披露，不能使用未来资料")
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
        "coal_tail": "经营延续假设：七年后按末期产量及单位现金开采至耗尽，末年按余量折算。",
        "noncoal_tail": (f"{document} p.20：归母账面权益{facts['owner_equity_mm']}百万元，"
                         f"乘其他业务税前利润估算占比{1-base[3]:.2%}。假设维持资本后期末按此账面代理退出，"
                         "交易及运输对自有矿的依赖、实际出售折价与关闭费用可在研究情景中调整。"),
    }
    return dict(reserves_as_of=quote.isoformat(), reserves_tonnes=reserves,
                base_production_tonnes=base[0], basis="fcfe_total", currency="CNY", sources=sources,
                annual_plan=[dict(year=quote.year + i, production_tonnes=production,
                                  coal_cash_per_tonne=unit, noncoal_cash=other) for i in range(1, years + 1)],
                coal_tail=dict(annual_production_tonnes=production, coal_cash_per_tonne=unit),
                noncoal_tail_value=facts["owner_equity_mm"] * 1e6 * (1 - base[3]))


def coal_tail_value(model, rate):
    """Value the finite coal tail at the end of explicit years; exclude non-coal."""
    r = _number(rate, "折现率")
    if r <= -1:
        raise ValueError("折现率必须大于 -100%")
    tail = model["coal_tail"]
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


def present_value(model, rate):
    """Return explicit, coal-tail and non-coal-tail PV; do not subtract debt."""
    r = _number(rate, "折现率")
    if r <= -1:
        raise ValueError("折现率必须大于 -100%")
    try:
        explicit = sum(row["total_cash"] / (1 + r) ** index
                       for index, row in enumerate(model["rows"], 1))
        horizon_factor = (1 + r) ** len(model["rows"])
        coal = coal_tail_value(model, r) / horizon_factor
        noncoal = model["noncoal_tail_value"] / horizon_factor
        total = explicit + coal + noncoal
    except (OverflowError, ZeroDivisionError) as error:
        raise ValueError("现金流折现超出计算范围") from error
    if not all(isfinite(value) for value in (explicit, coal, noncoal, total)):
        raise ValueError("现金流折现超出计算范围")
    return dict(explicit_pv=explicit, coal_tail_pv=coal,
                noncoal_tail_pv=noncoal, cash_flow_pv=total)
