"""ROIC decomposition and unlevered operating-cash bridge invariants."""

import math

import pytest
from xborder.roic import forecast_roic, historical_roic, operating_invested_capital


def historical(**overrides):
    values = dict(revenue=1_000, operating_profit=150, operating_tax=30,
                  opening_invested_capital=400, closing_invested_capital=600)
    return historical_roic(**(values | overrides))


def forecast(**overrides):
    values = dict(revenue=1_000, operating_profit=150, operating_tax=30,
                  opening_invested_capital=400, maintenance_capex=40,
                  growth_capex=100, depreciation_amortization=30,
                  operating_working_capital_cash_change=20,
                  other_operating_investment_cash=0,
                  other_non_cash_capital_change=0)
    return forecast_roic(**(values | overrides))


def test_historical_roic_is_profitability_times_operating_capital_turnover():
    result = historical()
    assert result["status"] == "ok"
    assert result["nopat"] == 120
    assert result["average_invested_capital"] == 500
    assert result["nopat_margin"] == pytest.approx(.12)
    assert result["invested_capital_turnover"] == 2
    assert result["roic"] == pytest.approx(.24)
    assert result["roic"] == pytest.approx(
        result["nopat_margin"] * result["invested_capital_turnover"]
    )


def test_capital_components_are_explicit_not_equity_plus_debt_proxy():
    result = operating_invested_capital(operating_current_assets=110,
                                        operating_noncurrent_assets=400,
                                        operating_liabilities=50)
    assert result["status"] == "ok"
    assert result["invested_capital"] == 460
    result = operating_invested_capital(operating_current_assets=0,
                                        operating_noncurrent_assets=10,
                                        operating_liabilities=0)
    assert result["invested_capital"] == 10
    result = operating_invested_capital(operating_current_assets=1,
                                        operating_noncurrent_assets=10)
    assert result["status"] == "unavailable"
    assert result["missing"] == ["operating_liabilities"]


@pytest.mark.parametrize("field", [
    "revenue", "operating_profit", "operating_tax",
    "opening_invested_capital", "closing_invested_capital",
])
def test_missing_operating_field_is_never_estimated(field):
    result = historical(**{field: None})
    assert result["status"] == "unavailable"
    assert result["missing"] == [field]
    assert "roic" not in result


def test_zero_tax_zero_profit_are_observations_not_missing():
    result = historical(operating_profit=0, operating_tax=0)
    assert result["status"] == "ok"
    assert result["nopat"] == result["roic"] == 0


def test_loss_does_not_infer_tax_benefit():
    no_benefit = historical(operating_profit=-40, operating_tax=0)
    assert no_benefit["nopat"] == -40
    assert no_benefit["roic"] == pytest.approx(-.08)
    # A benefit is admitted only as an explicitly reported operating-tax item.
    actual_benefit = historical(operating_profit=-40, operating_tax=-10)
    assert actual_benefit["nopat"] == -30


def test_zero_revenue_keeps_return_but_not_fake_margin():
    result = historical(revenue=0, operating_profit=0, operating_tax=0)
    assert result["status"] == "ok"
    assert result["nopat_margin"] is None
    assert result["roic"] == 0
    assert result["invested_capital_turnover"] == 0
    assert result["warnings"]


@pytest.mark.parametrize("opening,closing", [(0, 0), (-100, 100), (-500, 10)])
def test_nonpositive_average_capital_does_not_emit_a_return(opening, closing):
    result = historical(opening_invested_capital=opening,
                        closing_invested_capital=closing)
    assert result["status"] == "unavailable"
    assert "roic" not in result


def test_forecast_fcff_deducts_investment_once_and_capital_reconciles():
    result = forecast()
    assert result["status"] == "ok"
    assert result["nopat"] == 120
    assert result["net_reinvestment"] == 130
    assert result["fcff"] == -10  # financing shortfall is not clipped
    assert result["closing_invested_capital"] == 530
    assert result["average_invested_capital"] == 465
    assert result["roic"] == pytest.approx(120 / 465)
    assert result["fcff"] == result["nopat"] - result["net_reinvestment"]


def test_forecast_capital_bridge_distinguishes_noncash_movements():
    result = forecast(other_non_cash_capital_change=50)
    assert result["closing_invested_capital"] == 580
    assert result["fcff"] == -10  # no invented cash cost for the noncash event
    assert result["average_invested_capital"] == 490


def test_cash_acquisition_is_investment_not_a_free_asset():
    result = forecast(other_operating_investment_cash=50)
    assert result["net_reinvestment"] == 180
    assert result["closing_invested_capital"] == 580
    assert result["fcff"] == -60


def test_release_of_working_capital_must_be_explicit():
    result = forecast(operating_working_capital_cash_change=-20)
    assert result["net_reinvestment"] == 90
    assert result["fcff"] == 30


@pytest.mark.parametrize("field", [
    "maintenance_capex", "growth_capex", "depreciation_amortization",
    "operating_working_capital_cash_change", "other_operating_investment_cash",
    "other_non_cash_capital_change",
])
def test_forecast_requires_each_investment_component(field):
    result = forecast(**{field: None})
    assert result["status"] == "unavailable"
    assert result["missing"] == [field]
    assert "fcff" not in result


def test_known_zero_investment_components_are_accepted():
    result = forecast(maintenance_capex=0, growth_capex=0,
                      depreciation_amortization=0,
                      operating_working_capital_cash_change=0,
                      other_non_cash_capital_change=0)
    assert result["net_reinvestment"] == 0
    assert result["fcff"] == 120
    assert result["closing_invested_capital"] == 400


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan, True, "100"])
def test_invalid_inputs_do_not_silently_convert_to_money(bad):
    result = historical(operating_profit=bad)
    assert result["status"] == "invalid"
    assert result["invalid"] == ["operating_profit"]


def test_overflow_is_reported_instead_of_exporting_nonfinite_results():
    assert historical(operating_profit=10**1000)["status"] == "invalid"
    assert historical(operating_profit=1e308, operating_tax=-1e308)["status"] == "invalid"
    result = forecast(maintenance_capex=1e308, growth_capex=1e308)
    assert result["status"] == "invalid"
    result = operating_invested_capital(operating_current_assets=1e308,
                                        operating_noncurrent_assets=1e308,
                                        operating_liabilities=0)
    assert result["status"] == "invalid"


@pytest.mark.parametrize("field", ["maintenance_capex", "growth_capex",
                                   "depreciation_amortization"])
def test_negative_gross_capex_or_depreciation_is_not_a_reinvestment(field):
    result = forecast(**{field: -1})
    assert result["status"] == "invalid"
    assert result["invalid"] == [field]


def dcf(**overrides):
    from xborder.roic import enterprise_dcf

    values = dict(
        revenue=1000, nopat=100, invested_capital=500,
        revenue_growth=[.1, .1], nopat_growth=[.1, .1],
        incremental_roic=[.2, .2], discount_rate=.1,
        terminal_growth=0, terminal_roic=.2, net_debt=200, shares=10,
        input_sources={name: "财报/明确资料" for name in
                       ("revenue", "nopat", "invested_capital", "net_debt", "shares")},
    )
    return enterprise_dcf(**(values | overrides))


def test_enterprise_dcf_invests_before_growth_and_deducts_debt_once():
    result = dcf()
    assert result["status"] == "ok"
    assert result["upfront_reinvestment"] == pytest.approx(50)
    first, second = result["annual_path"]
    assert first["nopat"] == pytest.approx(110)
    assert first["opening_invested_capital"] == pytest.approx(550)
    assert first["reinvestment"] == pytest.approx(55)
    assert first["closing_invested_capital"] == pytest.approx(605)
    assert first["fcff"] == pytest.approx(55)
    assert first["average_invested_capital"] == pytest.approx(577.5)
    assert first["nopat_margin"] == pytest.approx(.1)
    assert first["invested_capital_turnover"] == pytest.approx(1100 / 577.5)
    assert first["roic"] == pytest.approx(first["nopat_margin"] * first["invested_capital_turnover"])
    assert second["nopat"] == pytest.approx(121)
    assert second["reinvestment"] == 0
    assert result["terminal"]["fcff"] == pytest.approx(121)
    assert result["enterprise_value"] == pytest.approx(1100)
    assert result["equity_value"] == pytest.approx(900)
    assert result["equity_value_per_share"] == pytest.approx(90)
    net_cash = dcf(net_debt=-50)
    assert net_cash["enterprise_value"] == pytest.approx(1100)
    assert net_cash["equity_value"] == pytest.approx(1150)


def test_terminal_investment_tracks_growth_and_has_one_discount():
    result = dcf(revenue_growth=[0], nopat_growth=[0], incremental_roic=[.2],
                 discount_rate=.07, terminal_growth=.02, terminal_roic=.2)
    assert result["upfront_reinvestment"] == 0
    assert result["annual_path"][0]["reinvestment"] == pytest.approx(10)
    assert result["terminal"]["nopat"] == pytest.approx(102)
    assert result["terminal"]["reinvestment"] == pytest.approx(10.2)
    assert result["terminal"]["fcff"] == pytest.approx(91.8)
    # The last forecast-year investment creates the first terminal year's
    # increase; terminal investment funds the subsequent year's growth.
    last_nopat = result["annual_path"][0]["nopat"]
    terminal_nopat = result["terminal"]["nopat"]
    assert terminal_nopat - last_nopat == pytest.approx(
        result["annual_path"][0]["reinvestment"] * .2
    )
    assert terminal_nopat * 1.02 - terminal_nopat == pytest.approx(
        result["terminal"]["reinvestment"] * .2
    )
    assert result["enterprise_value"] == pytest.approx(1800)


def test_working_capital_is_subcomponent_not_a_second_deduction():
    without = dcf()
    result = dcf(working_capital_change=[5, 7])
    assert result["enterprise_value"] == without["enterprise_value"]
    assert result["annual_path"][0]["working_capital_change"] == 5
    assert result["annual_path"][0]["other_net_investment_residual"] == pytest.approx(50)
    assert result["annual_path"][1]["other_net_investment_residual"] == -7
    assert without["annual_path"][0]["working_capital_change"] is None
    assert without["annual_path"][0]["other_net_investment_residual"] is None


def test_contraction_does_not_invent_a_liquidation_recovery():
    result = dcf(revenue_growth=[-.1], nopat_growth=[-.1], incremental_roic=[.2],
                 terminal_growth=-.02)
    assert result["status"] == "ok"
    assert result["upfront_reinvestment"] == 0
    assert result["annual_path"][0]["reinvestment"] == 0
    assert result["annual_path"][0]["opening_invested_capital"] == 500
    assert result["terminal"]["reinvestment"] == 0
    assert result["terminal"]["nopat"] == pytest.approx(88.2)


def test_high_growth_can_consume_more_cash_than_operating_profit():
    result = dcf(nopat_growth=[.5, .5], incremental_roic=[.2, .2])
    assert result["status"] == "ok"
    assert result["annual_path"][0]["fcff"] == pytest.approx(-225)
    assert result["annual_path"][0]["reinvestment"] == pytest.approx(375)


def test_missing_inputs_or_sources_never_become_roe_or_zero():
    assert dcf(nopat=None)["status"] == "unavailable"
    assert dcf(invested_capital=None)["status"] == "unavailable"
    assert dcf(input_sources=None)["status"] == "unavailable"
    assert dcf(input_sources={})["missing_sources"] == ["revenue", "nopat", "invested_capital", "net_debt", "shares"]
    assert dcf(nopat_growth=None)["status"] == "unavailable"
    assert dcf(net_debt=None)["status"] == "unavailable"


@pytest.mark.parametrize("changes", [
    {"nopat": -1}, {"nopat": 0}, {"revenue": 0}, {"invested_capital": 0},
    {"shares": 0}, {"discount_rate": .02, "terminal_growth": .02},
    {"terminal_growth": .21, "terminal_roic": .2, "discount_rate": .3},
])
def test_undefined_or_unfunded_steady_state_is_unavailable(changes):
    assert dcf(**changes)["status"] == "unavailable"


@pytest.mark.parametrize("changes", [
    {"revenue_growth": []}, {"revenue_growth": [0]},
    {"nopat_growth": [float("nan"), 0]}, {"incremental_roic": [0, .2]},
    {"working_capital_change": [0]}, {"terminal_growth": -1},
    {"discount_rate": -1}, {"nopat_growth": [-1.1, 0]},
])
def test_invalid_dcf_inputs_are_rejected(changes):
    assert dcf(**changes)["status"] == "invalid"
