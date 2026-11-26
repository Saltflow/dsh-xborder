from copy import deepcopy
from dataclasses import replace

import pytest
from xborder.investor_tax import (
    dividend_stream_value,
    dividend_tax_quote,
    investor_dividend_valuation,
)
from xborder.models import Projection, ProjectionYear
from xborder.valuation import price_for_hurdle

CONTEXT = dict(channel="sh_connect", investor="mainland_individual", security_type="h_share", as_of="2026-11-22")


def quote(amount=1, **overrides):
    context = {**CONTEXT, **overrides}
    return dividend_tax_quote(amount, dividend_basis="forecast_dividend", **context)


def projection(mode="perpetual"):
    years = [ProjectionYear(year=2026+i, revenue=10, net_income=2, eps=2,
                            dps=1, bvps=10, fcf=None, shares=1, equity=10)
             for i in range(2)]
    return Projection("base", "base", years, {"reinvestment_roe": 0.1},
                      perpetual_growth=0.02, cash_flow_basis="dps", terminal_mode=mode,
                      reserve_tail_years=2.5, reserve_tail_cash_flow=1)


def test_statutory_rate_h_share_does_not_claim_unknown_final_cash():
    result = quote(2)
    assert result["gross_dividend"] == 2
    assert result["domestic_withholding"] == pytest.approx(0.4)
    assert result["after_domestic_withholding"] == pytest.approx(1.6)
    assert result["net_dividend"] is None
    assert result["policy"]["document"] == "财税〔2014〕81号"
    assert result["policy"]["effective_from"] == "2014-11-17"
    assert result["policy"]["stated_expiry"] is None


def test_non_h_foreign_withholding_and_refund_must_be_explicit():
    result = quote(10, channel="sz_connect", security_type="non_h_share", other_withholding=1, tax_refund=0.5)
    assert result["domestic_withholding"] == 2
    assert result["net_dividend"] == pytest.approx(7.5)
    assert result["policy"]["effective_from"] == "2016-12-05"
    assert any("非H股" in note for note in result["notes"])
    assert quote(10, security_type="non_h_share", other_withholding=0)["net_dividend"] is None


def test_expiry_and_tax_policy_snapshot_are_not_conflated():
    with pytest.raises(ValueError, match="did not yet apply"):
        quote(as_of="2014-11-16")
    with pytest.raises(ValueError, match="after last verification"):
        quote(as_of="2026-11-23")
    assumed = quote(as_of="2026-11-23", allow_unverified_policy=True)
    assert "假设旧政策延续" in assumed["notes"][-1]


def test_enterprise_other_channel_and_unknown_security_cannot_default_to_personal_rate():
    for change in ({"investor": "mainland_enterprise"}, {"channel": "other"}, {"security_type": "unknown"}):
        with pytest.raises(ValueError, match="no automatic rate"):
            quote(**change)
    with pytest.raises(ValueError, match="source"):
        quote(investor="mainland_enterprise", custom_rate=0.1)
    explicit = quote(investor="mainland_enterprise", custom_rate=0.1, custom_rate_source="user assumption")
    assert explicit["domestic_withholding"] == pytest.approx(0.1)
    assert explicit["policy"]["rate_kind"] == "user_assumption"


def test_cannot_label_company_cash_as_dividend():
    with pytest.raises(ValueError, match="distributable capacity"):
        dividend_tax_quote(1, dividend_basis="fcfe", **CONTEXT)
    with pytest.raises(ValueError, match="withholdings exceed"):
        quote(1, other_withholding=0.9, tax_refund=0)
    with pytest.raises(ValueError, match="refund exceeds"):
        quote(1, other_withholding=0, tax_refund=0.3)


def test_explicit_dividend_stream_value_and_missing_inputs():
    a = {**quote(1, other_withholding=0, tax_refund=0), "period": 1}
    b = {**quote(2, other_withholding=0, tax_refund=0), "period": 2}
    pv = dividend_stream_value([a, b], discount_rate=0.1)
    expected = 1/1.1 + 2/1.1**2
    assert pv["gross_dividend_pv"] == pytest.approx(expected)
    assert pv["net_dividend_pv"] == pytest.approx(expected * 0.8)
    assert dividend_stream_value([{**quote(1), "period": 1}], discount_rate=0.1)["net_dividend_pv"] is None


@pytest.mark.parametrize("mode", ["perpetual", "exhaustible", "equity_reinvestment"])
def test_ddm_after_tax_price_and_irr_include_terminal(mode):
    p = projection(mode)
    before = deepcopy(p)
    c = {**CONTEXT, "other_withholding_rate": 0, "tax_refund_rate": 0}
    result = investor_dividend_valuation(p, hurdles=[0.07], current_price_fin=8,
                                        tax_context=c, assume_forecast_dividends=True)
    gross = price_for_hurdle(p, 0.07)
    assert result["gross_prices"]["0.07"] == pytest.approx(gross)
    assert result["net_prices"]["0.07"] == pytest.approx(gross * 0.8)
    assert result["terminal_at_horizon"]["0.07"]["net"] == pytest.approx(result["terminal_at_horizon"]["0.07"]["gross"] * 0.8)
    if result["net_irr"] is not None:
        assert price_for_hurdle(p, result["net_irr"]) * 0.8 == pytest.approx(8)
    assert p == before


def test_unknown_tax_and_non_dividend_bases_do_not_fabricate_results():
    p = projection()
    result = investor_dividend_valuation(p, hurdles=[0.07], current_price_fin=8,
                                        tax_context=CONTEXT, assume_forecast_dividends=True)
    assert result["net_prices"]["0.07"] is None
    assert result["after_domestic_prices"]["0.07"] == pytest.approx(result["gross_prices"]["0.07"] * 0.8)
    assert investor_dividend_valuation(p, hurdles=[0.07], current_price_fin=8, tax_context=CONTEXT)["available"] is False
    for basis in ("fcff", "fcfe"):
        assert not investor_dividend_valuation(replace(p, cash_flow_basis=basis), hurdles=[0.07],
                current_price_fin=8, tax_context=CONTEXT, assume_forecast_dividends=True)["available"]


def test_zero_override_and_invalid_values():
    result = quote(1, custom_rate=0, custom_rate_source="user test", other_withholding=0, tax_refund=0)
    assert result["net_dividend"] == 1
    for amount in (float("nan"), float("inf"), -1, True):
        with pytest.raises(ValueError):
            quote(amount)
