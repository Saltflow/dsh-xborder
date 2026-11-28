"""Investor-level dividend tax scenarios, separate from company valuation.

Only explicitly supplied distributions can enter this module. A projected
FCFE/FCFF or company cash available for distribution is not a dividend.
The model does not infer the investment channel, residence or security type.
"""
from datetime import date
from math import isfinite

# These notices give the 20% withholding mechanism for mainland individuals;
# they do not state an expiry for this dividend provision. The 2027 expiry
# of Announcement 2023/23 concerns the capital-gains exemption, not dividends.
POLICIES = {
    "sh_connect": {
        "document": "财税〔2014〕81号",
        "source": "https://fgk.chinatax.gov.cn/zcfgk/c102416/c5204006/content.html",
        "effective_from": "2014-11-17",
    },
    "sz_connect": {
        "document": "财税〔2016〕127号",
        "source": "https://fgk.chinatax.gov.cn/zcfgk/c102416/c5203646/content.html",
        "effective_from": "2016-12-05",
    },
}
POLICY_VERIFIED_AS_OF = "2026-11-22"
MAINLAND_INDIVIDUAL_WITHHOLDING = 0.20
CHANNELS = {"sh_connect", "sz_connect", "other"}
INVESTORS = {"mainland_individual", "mainland_enterprise", "other"}
SECURITY_TYPES = {"h_share", "non_h_share", "unknown"}
DIVIDEND_BASES = {"paid_dividend", "declared_dividend", "forecast_dividend", "historical_dividend_proxy"}


def _number(value, label, *, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    result = float(value)
    if (minimum is not None and result < minimum) or (maximum is not None and result > maximum):
        raise ValueError(f"{label} out of range")
    return result


def _date(value):
    if not isinstance(value, str):
        raise ValueError("as_of must be an ISO calendar date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("as_of must be an ISO calendar date") from exc
    if parsed.isoformat() != value:
        raise ValueError("as_of must be YYYY-MM-DD")
    return parsed


def dividend_tax_quote(
    gross_dividend,
    *,
    channel,
    investor,
    security_type,
    dividend_basis,
    as_of,
    other_withholding=None,
    tax_refund=None,
    custom_rate=None,
    custom_rate_source=None,
    allow_unverified_policy=False,
):
    """Quote per-share gross dividend and its investor-level tax consequences.

    ``as_of`` is the *policy valuation date*, not the dividend payment date.
    Forecast distributions assume the selected policy persists; future changes
    are not known. The result is JSON-serializable and all amounts must be per
    share in the same currency. ``other_withholding`` and ``tax_refund`` are
    explicit per-share amounts; None means unknown, not zero. For other
    channels or corporate investors, a sourced, user-selected effective rate
    is required. This is not a tax return or legal advice.
    """
    gross = _number(gross_dividend, "gross dividend", minimum=0)
    valuation_date = _date(as_of)
    if channel not in CHANNELS or investor not in INVESTORS or security_type not in SECURITY_TYPES:
        raise ValueError("explicit valid channel, investor and security_type are required")
    if dividend_basis not in DIVIDEND_BASES:
        raise ValueError("input must be paid, declared or explicitly forecast dividends, not distributable capacity")
    official = channel in POLICIES and investor == "mainland_individual" and security_type != "unknown"
    verified_through = date.fromisoformat(POLICY_VERIFIED_AS_OF)
    policy = POLICIES.get(channel)
    if custom_rate is None:
        if custom_rate_source is not None:
            raise ValueError("custom source requires custom rate")
        if not official:
            raise ValueError("no automatic rate for this investor/channel/security; provide a sourced effective rate")
        if valuation_date < date.fromisoformat(policy["effective_from"]):
            raise ValueError("policy did not yet apply on as_of")
        if valuation_date > verified_through and not allow_unverified_policy:
            raise ValueError("policy date is after last verification; reverify or explicitly assume continuation")
        rate = MAINLAND_INDIVIDUAL_WITHHOLDING
        source = policy["source"]
        label = policy["document"]
        rate_kind = "statutory_withholding"
    else:
        rate = _number(custom_rate, "custom rate", minimum=0, maximum=1)
        if not isinstance(custom_rate_source, str) or not custom_rate_source.strip():
            raise ValueError("custom rate requires an explicit source or assumption")
        source = custom_rate_source.strip()
        label = "用户提供的有效税率假设"
        rate_kind = "user_assumption"
    if not isinstance(allow_unverified_policy, bool):
        raise ValueError("allow_unverified_policy must be boolean")
    other = None if other_withholding is None else _number(other_withholding, "other withholding", minimum=0)
    refund = None if tax_refund is None else _number(tax_refund, "tax refund", minimum=0)
    domestic = gross * rate
    if other is not None and domestic + other > gross + 1e-12:
        raise ValueError("withholdings exceed gross dividend")
    if refund is not None and other is not None and refund > domestic + other + 1e-12:
        raise ValueError("refund exceeds known withholding")
    net = None if other is None or refund is None else gross - domestic - other + refund
    remarks = [
        "只计算输入股息，不将公司可分配现金、FCFE或FCFF自动视为分红。",
        "境外预提及税收抵免须按实际情况另填；国内扣税后金额不是最终到账金额。",
        "未计算交易费用、换汇成本、资本利得税及其他个人税务事项。",
    ]
    if dividend_basis == "forecast_dividend":
        remarks.append("预测股息仅为输入假设而非派息承诺，未来政策可能改变。")
    if dividend_basis == "historical_dividend_proxy":
        remarks.append("历史财报每股股息可能由集团现金分红与股数推导，按选定日期政策模拟；不是实际到账凭证。")
    if official and security_type == "non_h_share":
        remarks.append("非H股可涉及境外预提税及依法申请抵免，不能自动假定免税或抵免到账。")
    if valuation_date > verified_through and custom_rate is None:
        remarks.append("政策核验日期已过；本结果只是假设旧政策延续。")
    return {
        "dividend_basis": dividend_basis,
        "channel": channel,
        "investor": investor,
        "security_type": security_type,
        "gross_dividend": gross,
        "domestic_withholding_rate": rate,
        "domestic_withholding": domestic,
        "after_domestic_withholding": gross - domestic,
        "other_withholding": other,
        "tax_refund": refund,
        "net_dividend": net,
        "policy": {
            "rate_kind": rate_kind,
            "document": label,
            "source": source,
            "as_of": as_of,
            "effective_from": policy["effective_from"] if custom_rate is None else None,
            "stated_expiry": None,
            "verified_as_of": POLICY_VERIFIED_AS_OF if custom_rate is None else None,
        },
        "notes": remarks,
    }


def dividend_stream_value(quotes, *, discount_rate):
    """Discount explicit annual dividend quotes; no implied terminal sale value.

    Each quote must have a positive ``period`` in years and come from
    ``dividend_tax_quote``. Inputs are in a single currency/per-share basis.
    This is dividend value, not a complete share valuation or investor IRR.
    """
    rate = _number(discount_rate, "discount rate", minimum=-1)
    if rate <= -1:
        raise ValueError("discount rate must exceed -100%")
    if not isinstance(quotes, (list, tuple)) or not quotes:
        raise ValueError("at least one dividend quote is required")
    gross_pv = domestic_pv = 0.0
    net_pv = 0.0
    complete = True
    for quote in quotes:
        if not isinstance(quote, dict) or quote.get("dividend_basis") not in DIVIDEND_BASES:
            raise ValueError("invalid dividend quote")
        period = _number(quote.get("period"), "period", minimum=0)
        if period == 0:
            raise ValueError("period must be positive")
        gross = _number(quote.get("gross_dividend"), "gross dividend", minimum=0)
        domestic = _number(quote.get("after_domestic_withholding"), "after domestic", minimum=0, maximum=gross)
        net = quote.get("net_dividend")
        if net is not None:
            net = _number(net, "net dividend", minimum=0, maximum=gross)
        try:
            factor = (1 + rate) ** period
        except OverflowError as exc:
            raise ValueError("discount factor is not finite") from exc
        if not isfinite(factor) or factor == 0:
            raise ValueError("discount factor is not finite and positive")
        gross_pv += gross / factor
        domestic_pv += domestic / factor
        if net is None:
            complete = False
        else:
            net_pv += net / factor
    if not all(isfinite(x) for x in (gross_pv, domestic_pv, net_pv)):
        raise ValueError("present value is not finite")
    return {
        "gross_dividend_pv": gross_pv,
        "after_domestic_dividend_pv": domestic_pv,
        "net_dividend_pv": net_pv if complete else None,
        "domestic_withholding_pv": gross_pv - domestic_pv,
        "basis": "仅显式股息现值，不包含股票出售、终值或资本利得税",
    }


def investor_dividend_valuation(
    projection, *, hurdles, current_price_fin, tax_context, assume_forecast_dividends=False
):
    """Tax a DDM dividend path and terminal, never a company FCFF/FCFE path.

    A constant investor tax fraction is explicitly assumed across the whole
    projection and tail; steady-state dividends are a scenario, not promised.
    Rates in tax_context (other_withholding_rate, tax_refund_rate) are per
    unit of gross dividend. None keeps final net valuation unavailable. Prices
    and DCF inputs are in the financial currency; caller handles FX conversion.
    """
    from .cashflow import terminal_value_at_horizon, valuation_years
    from .valuation import price_for_hurdle, solve_irr

    if not isinstance(assume_forecast_dividends, bool):
        raise ValueError("assume_forecast_dividends must be boolean")
    if projection.cash_flow_basis != "dps":
        return {"available": False, "reason": "FCFF/FCFE 可分配现金不是实际股息，不能计算税后DDM"}
    if not assume_forecast_dividends:
        return {"available": False, "reason": "必须显式采用预测股息及终值分配假设"}
    if projection.terminal_mode == "finite_explicit_zero":
        return {"available": False, "reason": "本轮不提供整体税后估值；退出税费未建模。当前模型仅计有限期股息，期后终值为0，不含退出收入。"}
    if projection.terminal_mode not in ("perpetual", "exhaustible", "equity_reinvestment"):
        return {"available": False, "reason": "此终值类型没有可验证的股息路径"}
    if not isinstance(tax_context, dict):
        raise ValueError("tax_context must be a dictionary")
    context = dict(tax_context)
    other = context.pop("other_withholding_rate", None)
    refund = context.pop("tax_refund_rate", None)
    quote = dividend_tax_quote(
        1.0, dividend_basis="forecast_dividend", other_withholding=other,
        tax_refund=refund, **context
    )
    rows = valuation_years(projection)
    if not rows:
        return {"available": False, "reason": "没有预测股息路径"}
    for row in rows:
        _number(row.dps, "forecast dividend", minimum=0)
    if projection.terminal_mode == "exhaustible":
        _number(projection.reserve_tail_cash_flow, "reserve tail dividend", minimum=0)
    price = _number(current_price_fin, "current price", minimum=0)
    if not isinstance(hurdles, (tuple, list)) or not hurdles:
        raise ValueError("at least one hurdle is required")
    domestic_factor = quote["after_domestic_withholding"]
    net_factor = quote["net_dividend"]
    gross_prices, domestic_prices, net_prices, terminal = {}, {}, {}, {}
    for raw_rate in hurdles:
        rate = _number(raw_rate, "hurdle", minimum=-1)
        if rate <= -1:
            raise ValueError("hurdle must exceed -100%")
        gross = price_for_hurdle(projection, rate)
        tail = terminal_value_at_horizon(projection, rate)
        key = str(rate)
        gross_prices[key] = gross
        domestic_prices[key] = None if gross is None else gross * domestic_factor
        net_prices[key] = None if gross is None or net_factor is None else gross * net_factor
        terminal[key] = {
            "gross": tail,
            "after_domestic": None if tail is None else tail * domestic_factor,
            "net": None if tail is None or net_factor is None else tail * net_factor,
        }
    def scaled_irr(factor):
        if price == 0 or factor is None or factor <= 0:
            return None
        return solve_irr(price / factor, projection)

    return {
        "available": True,
        "policy": quote["policy"],
        "notes": quote["notes"] + [
            "统一税率应用于预测派息和终值分配，均为研究假设，不等于实际到账或派息承诺。",
            "仅对应财报币的股息折现，未计算汇率、交易成本或资本利得税。",
        ],
        "gross_prices": gross_prices,
        "after_domestic_prices": domestic_prices,
        "net_prices": net_prices,
        "gross_irr": scaled_irr(1.0),
        "after_domestic_irr": scaled_irr(domestic_factor),
        "net_irr": scaled_irr(net_factor),
        "terminal_at_horizon": terminal,
        "annual_dividends": [
            {"year": row.year, "gross": row.dps,
             "after_domestic": row.dps * domestic_factor,
             "net": None if net_factor is None else row.dps * net_factor}
            for row in rows
        ],
    }
