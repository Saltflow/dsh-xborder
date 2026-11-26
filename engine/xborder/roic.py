"""Operating-capital ROIC and an explicit, unlevered investment bridge.

All inputs must refer to the same reporting currency, consolidated perimeter,
accounting basis, and fiscal period. A caller must establish those facts and
provide their provenance; this module cannot derive EBIT, operating tax, or
invested capital from parent-company ROE or equity.

Operating tax is the tax attributable to EBIT, not total company income tax
when financing or non-operating income is material. A negative operating tax
is accepted only as an explicitly supplied benefit; one is never inferred from
a loss. NOPAT = EBIT - operating tax. Beginning and ending invested capital
must both exclude non-operating assets and financing liabilities. ROIC uses
average beginning/ending invested capital, not the end-of-year balance.

The forecast bridge assumes investment and depreciation cover the *same*
operating-asset perimeter. Delta operating working capital must be an explicit
cash investment (negative for an actually recovered amount), excluding
financing, noncash reclassifications, FX and acquisitions. Separately supplied
other capital movement reconciles noncash changes in invested capital; it does
not enter FCFF. Cash acquisitions and asset disposals instead enter the
explicit other-operating-investment cash amount. FCFF is before debt, financing,
shareholder tax and distributions; do not add this bridge to an FCFE model.
"""

from math import isfinite
from numbers import Real


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, Real):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _check(values, nonnegative=()):
    """Do not turn missing, booleans, or non-finite values into financial zero."""
    missing = [key for key, value in values.items() if value is None]
    if missing:
        return {"status": "unavailable", "reason": "缺少真实经营数据", "missing": missing}
    invalid = [key for key, value in values.items() if not _finite_number(value)]
    if invalid:
        return {"status": "invalid", "reason": "经营数据必须为有限数值", "invalid": invalid}
    invalid = [key for key in nonnegative if values[key] < 0]
    if invalid:
        return {"status": "invalid", "reason": "指定项目不得为负", "invalid": invalid}
    return None


def operating_invested_capital(*, operating_current_assets=None,
                               operating_noncurrent_assets=None,
                               operating_liabilities=None):
    """Calculate operating assets less non-interest-bearing operating liabilities.

    Inputs are specifically scoped operating amounts, not total balance-sheet
    assets/liabilities. Cash, securities, debt and financing liabilities are
    not inferred or silently omitted. All three components must be supplied;
    a known zero is valid.
    """
    values = dict(operating_current_assets=operating_current_assets,
                  operating_noncurrent_assets=operating_noncurrent_assets,
                  operating_liabilities=operating_liabilities)
    error = _check(values, nonnegative=values)
    if error:
        return error
    invested_capital = (operating_current_assets + operating_noncurrent_assets
                        - operating_liabilities)
    if not _finite_number(invested_capital):
        return {"status": "invalid", "reason": "经营投入资本计算超出有限数值范围"}
    return {"status": "ok", **values, "invested_capital": invested_capital}


def historical_roic(*, revenue=None, operating_profit=None, operating_tax=None,
                    opening_invested_capital=None, closing_invested_capital=None):
    """Break down historical operating ROIC without estimating missing data.

    ROIC = NOPAT / average operating invested capital = NOPAT margin times
    invested-capital turnover, when revenue is nonzero. Zero revenue leaves the
    margin undefined but does not manufacture a zero ROIC. Average invested
    capital must be positive for the return ratio to be economically meaningful.
    """
    values = dict(revenue=revenue, operating_profit=operating_profit,
                  operating_tax=operating_tax,
                  opening_invested_capital=opening_invested_capital,
                  closing_invested_capital=closing_invested_capital)
    error = _check(values, nonnegative=("revenue",))
    if error:
        return error
    average = opening_invested_capital / 2 + closing_invested_capital / 2
    if average <= 0:
        return {"status": "unavailable", "reason": "平均经营投入资本非正，ROIC不可用",
                "average_invested_capital": average}
    nopat = operating_profit - operating_tax
    ratios = (nopat, nopat / average, revenue / average)
    if revenue:
        ratios += (nopat / revenue,)
    if not all(_finite_number(value) for value in ratios):
        return {"status": "invalid", "reason": "ROIC计算超出有限数值范围"}
    return {
        "status": "ok", **values, "nopat": nopat,
        "average_invested_capital": average,
        "nopat_margin": nopat / revenue if revenue != 0 else None,
        "invested_capital_turnover": revenue / average,
        "roic": nopat / average,
        "basis": "NOPAT=经营利润−经营税；ROIC=NOPAT/期初期末平均经营投入资本",
        "warnings": (["收入为零，NOPAT利润率和ROIC拆解不可用"] if revenue == 0 else []),
    }


def forecast_roic(*, revenue=None, operating_profit=None, operating_tax=None,
                  opening_invested_capital=None, maintenance_capex=None,
                  growth_capex=None, depreciation_amortization=None,
                  operating_working_capital_cash_change=None,
                  other_operating_investment_cash=None,
                  other_non_cash_capital_change=None):
    """Forecast one explicit operating-capital and unlevered-cash-flow bridge.

    Reinvestment = maintenance capex + growth capex - operating D&A + cash
    change in operating working capital + other operating investment cash.
    Other investment includes cash acquisitions less disposal proceeds. This
    net amount is deducted *once* from NOPAT. All cash amounts are company operating cash flow, not per-share
    and not FCFE. A negative FCFF is retained rather than clipped to zero.
    Missing components, including an unverified zero, are unavailable. A
    known zero is allowed. Other noncash capital changes cannot be used as a
    substitute for an unknown cash acquisition or asset disposal.
    """
    values = dict(revenue=revenue, operating_profit=operating_profit,
                  operating_tax=operating_tax,
                  opening_invested_capital=opening_invested_capital,
                  maintenance_capex=maintenance_capex, growth_capex=growth_capex,
                  depreciation_amortization=depreciation_amortization,
                  operating_working_capital_cash_change=operating_working_capital_cash_change,
                  other_operating_investment_cash=other_operating_investment_cash,
                  other_non_cash_capital_change=other_non_cash_capital_change)
    error = _check(values, nonnegative=("revenue", "maintenance_capex", "growth_capex",
                                        "depreciation_amortization"))
    if error:
        return error
    reinvestment = (maintenance_capex + growth_capex - depreciation_amortization
                    + operating_working_capital_cash_change
                    + other_operating_investment_cash)
    closing = opening_invested_capital + reinvestment + other_non_cash_capital_change
    if not all(_finite_number(value) for value in (reinvestment, closing)):
        return {"status": "invalid", "reason": "预测资本桥超出有限数值范围"}
    result = historical_roic(revenue=revenue, operating_profit=operating_profit,
                             operating_tax=operating_tax,
                             opening_invested_capital=opening_invested_capital,
                             closing_invested_capital=closing)
    if result["status"] != "ok":
        return result
    if not _finite_number(result["nopat"] - reinvestment):
        return {"status": "invalid", "reason": "预测FCFF超出有限数值范围"}
    result.update(
        maintenance_capex=maintenance_capex, growth_capex=growth_capex,
        depreciation_amortization=depreciation_amortization,
        operating_working_capital_cash_change=operating_working_capital_cash_change,
        other_operating_investment_cash=other_operating_investment_cash,
        other_non_cash_capital_change=other_non_cash_capital_change,
        net_reinvestment=reinvestment,
        fcff=result["nopat"] - reinvestment,
        fcff_basis="税后经营利润−净再投资；不含融资、股东税和分红",
    )
    return result


def enterprise_dcf(*, revenue=None, nopat=None, invested_capital=None,
                   revenue_growth=None, nopat_growth=None, incremental_roic=None,
                   discount_rate=None, terminal_growth=None, terminal_roic=None,
                   net_debt=None, shares=None, input_sources=None,
                   working_capital_change=None):
    """Explicit enterprise-value DCF from NOPAT growth and incremental ROIC.

    Source labels are mandatory for the five baseline data items. All monetary
    values are same consolidated scope/currency; caller verifies this and that
    NOPAT is after operating tax but before interest. Growth and ROIC arrays
    are explicit annual assumptions, not automatic extrapolations. Input debt
    is signed net debt, including non-operating cash only once.

    Reinvestment is paid at the *end of the year preceding* the resulting
    NOPAT. The first year's growth therefore requires an explicit time-zero
    investment; each forecast year's investment funds the following year.
    For positive growth, investment = NOPAT growth / incremental ROIC.
    Contraction does not invent divestiture proceeds. Incremental ROIC applies
    to new investment, not reported historical ROIC. In the steady state,
    terminal FCFF = next NOPAT * (1 - g/ROIC) for positive g. If g is negative,
    no asset sale or release is assumed. The initial and terminal assumptions
    are modelling policy, not forecasts of actual investment timing.

    Optional year-end working-capital cash changes are *components* of total
    modelled reinvestment, not additional deductions. The rest is a residual,
    not a measured capital-expenditure forecast; absent values stay None.
    A real forecast with a different timing, incremental ROIC, maintenance,
    asset-release or financing structure requires a different model.
    """
    baseline = dict(revenue=revenue, nopat=nopat, invested_capital=invested_capital,
                    discount_rate=discount_rate, terminal_growth=terminal_growth,
                    terminal_roic=terminal_roic, net_debt=net_debt, shares=shares)
    error = _check(baseline)
    if error:
        return error
    if revenue <= 0 or nopat <= 0 or invested_capital <= 0 or shares <= 0:
        return {"status": "unavailable", "reason": "收入、期初NOPAT、经营投入资本及股数须为正；本模型不推演亏损反转"}
    if discount_rate <= -1 or terminal_growth <= -1 or terminal_roic <= 0:
        return {"status": "invalid", "reason": "折现率/终值增长须大于-100%，终值增量ROIC须为正"}
    if terminal_growth >= discount_rate or terminal_growth > terminal_roic:
        return {"status": "unavailable", "reason": "永续稳态需折现率大于增长率，且增长不能超过增量ROIC"}
    required_sources = ("revenue", "nopat", "invested_capital", "net_debt", "shares")
    if not isinstance(input_sources, dict) or any(
        not isinstance(input_sources.get(key), str) or not input_sources[key].strip()
        for key in required_sources
    ):
        return {"status": "unavailable", "reason": "五项基期数据需要明确来源标签",
                "missing_sources": [key for key in required_sources
                                    if not isinstance(input_sources, dict)
                                    or not isinstance(input_sources.get(key), str)
                                    or not input_sources[key].strip()]}
    sequences = dict(revenue_growth=revenue_growth, nopat_growth=nopat_growth,
                     incremental_roic=incremental_roic)
    if any(value is None for value in sequences.values()):
        return {"status": "unavailable", "reason": "缺少逐年增长或增量ROIC假设",
                "missing": [key for key, value in sequences.items() if value is None]}
    if any(not isinstance(value, (list, tuple)) for value in sequences.values()):
        return {"status": "invalid", "reason": "增长与增量ROIC必须提供逐年数组"}
    count = len(nopat_growth)
    if not count or any(len(value) != count for value in sequences.values()):
        return {"status": "invalid", "reason": "逐年假设长度必须相同且非空"}
    if any(not _finite_number(x) for values in sequences.values() for x in values):
        return {"status": "invalid", "reason": "逐年假设必须为有限数值"}
    if any(x < -1 for x in revenue_growth) or any(x < -1 for x in nopat_growth):
        return {"status": "invalid", "reason": "收入和NOPAT年增长不得低于-100%"}
    if any(x <= 0 for x in incremental_roic):
        return {"status": "invalid", "reason": "增量ROIC须为正"}
    if working_capital_change is not None:
        if not isinstance(working_capital_change, (list, tuple)) or len(working_capital_change) != count:
            return {"status": "invalid", "reason": "营运资本变化须与预测年数一致"}
        if any(x is not None and not _finite_number(x) for x in working_capital_change):
            return {"status": "invalid", "reason": "营运资本变化须为有限数值或缺失"}
    try:
        upfront = max(nopat * nopat_growth[0], 0) / incremental_roic[0]
        capital = invested_capital + upfront
        pv = -upfront
        rows = []
        for index in range(count):
            revenue *= 1 + revenue_growth[index]
            nopat *= 1 + nopat_growth[index]
            next_growth = nopat_growth[index + 1] if index + 1 < count else terminal_growth
            next_roic = incremental_roic[index + 1] if index + 1 < count else terminal_roic
            reinvestment = max(nopat * next_growth, 0) / next_roic
            closing = capital + reinvestment
            fcff = nopat - reinvestment
            discounted = fcff / (1 + discount_rate) ** (index + 1)
            wc = working_capital_change[index] if working_capital_change is not None else None
            residual = reinvestment - wc if wc is not None else None
            average_capital = capital / 2 + closing / 2
            margin = nopat / revenue if revenue else None
            turnover = revenue / average_capital
            actual_roic = nopat / average_capital
            figures = [revenue, nopat, capital, closing, reinvestment, fcff, discounted,
                       average_capital, turnover, actual_roic]
            if margin is not None:
                figures.append(margin)
            if residual is not None:
                figures.append(residual)
            if not all(_finite_number(value) for value in figures):
                raise OverflowError
            rows.append(dict(year=index + 1, revenue=revenue, nopat=nopat,
                             revenue_growth=revenue_growth[index],
                             nopat_growth=nopat_growth[index],
                             opening_invested_capital=capital, closing_invested_capital=closing,
                             average_invested_capital=average_capital,
                             nopat_margin=margin, invested_capital_turnover=turnover,
                             roic=actual_roic,
                             incremental_roic=next_roic, next_nopat_growth=next_growth,
                             reinvestment=reinvestment, fcff=fcff, discounted_fcff=discounted,
                             working_capital_change=wc,
                             other_net_investment_residual=residual))
            capital = closing
            pv += discounted
        terminal_nopat = nopat * (1 + terminal_growth)
        terminal_investment = max(terminal_nopat * terminal_growth, 0) / terminal_roic
        terminal_fcff = terminal_nopat - terminal_investment
        terminal_value = terminal_fcff / (discount_rate - terminal_growth)
        discounted_terminal = terminal_value / (1 + discount_rate) ** count
        enterprise_value = pv + discounted_terminal
        equity_value = enterprise_value - net_debt
        per_share = equity_value / shares
        if not all(_finite_number(x) for x in (upfront, pv, terminal_nopat,
                   terminal_investment, terminal_fcff, terminal_value,
                   discounted_terminal, enterprise_value, equity_value, per_share)):
            raise OverflowError
    except (OverflowError, ZeroDivisionError):
        return {"status": "invalid", "reason": "DCF运算超出有限数值范围"}
    return {"status": "ok", "upfront_reinvestment": upfront, "annual_path": rows,
            "terminal": dict(nopat=terminal_nopat, reinvestment=terminal_investment,
                             fcff=terminal_fcff, value_at_horizon=terminal_value,
                             present_value=discounted_terminal, growth=terminal_growth,
                             incremental_roic=terminal_roic),
            "baseline_inputs": baseline,
            "initial_reinvestment_roic": incremental_roic[0],
            "explicit_path_present_value_after_upfront": pv,
            "discount_rate": discount_rate, "enterprise_value": enterprise_value,
            "net_debt": net_debt, "equity_value": equity_value, "shares": shares,
            "equity_value_per_share": per_share,
            "input_sources": {key: input_sources[key] for key in required_sources},
            "warnings": ["增长投资在上一期末投入，首年投资在估值时点投入；无增长时未假定资产出售。",
                         "ROIC法估算总净投资，营运资本为其中分项，剩余金额只是残差，不是实测资本开支。",
                         "投资参数是研究假设，不代表披露项目预算或预测。"]}
