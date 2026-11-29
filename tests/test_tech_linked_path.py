from copy import deepcopy
from dataclasses import replace

import pytest

from tests.test_tech_cycle import fixture
from xborder.tech_cycle import build, defaults, project, report, scenario_growth, CALIBRATION_POLICY, funding_amount
from xborder.tech_research import scaled_path
from xborder.valuation import price_for_hurdle


def test_cagr_is_base_with_all_three_candidates_and_bounds():
    h, _ = fixture()
    for year, revenue in zip(h.years[-4:], [100,90,270,810]):
        year.revenue = revenue
    scenarios = defaults(h)
    cagr = 8.1**(1/3)-1
    expected = [2., 2., cagr]
    for raw in scenarios.values():
        assert raw["g1"]["candidates"] == pytest.approx(expected)
        for year, growth in ((2024, 2.), (2025, 2.)):
            assert f"FY{year}同比={growth:.4%}" in raw["g1"]["source"]
        assert f"三年CAGR={cagr:.4%}" in raw["g1"]["source"]
    assert scenarios["base"]["g1"]["value"] == pytest.approx(cagr)
    assert scenarios["low"]["g1"]["value"] == pytest.approx(.75*cagr)
    assert scenarios["high"]["g1"]["value"] == max(expected)
    rendered = report(dict(inputs=scenarios))
    assert "FY2024同比=200.0000%" in rendered and f"三年CAGR={cagr:.4%}" in rendered


@pytest.mark.parametrize("base,yoy,expected", [
    (.5829, [1.2264,.6025], [.437175,.5829,1.2264]),
    (.3, [.1,.2], [.1,.3,.375]),
    (.3, [.28,.4], [.25,.3,.4]),
    (.04, [.1,.2], [-.01,.04,.2]),
    (0., [0.,0.], [-.05,0.,.05]),
    (-.2, [-.3,-.1], [-.3,-.2,-.1]),
    (-.2, [-.2,-.2], [-.25,-.2,-.15]),
])
def test_scenarios_strictly_ordered_with_minimum_low_gap(base, yoy, expected):
    values = scenario_growth(base,yoy,CALIBRATION_POLICY)
    assert list(values.values()) == pytest.approx(expected)
    assert values["low"] < values["base"] < values["high"]
    assert values["base"] - values["low"] >= .05 - 1e-12


def test_scenario_policy_override_and_provenance():
    h,_ = fixture()
    for year,revenue in zip(h.years[-4:],[100,120,180,300]):
        year.revenue = revenue
    raw = defaults(h,dict(scenario_low_factor=.5,scenario_min_gap=.1,scenario_high_factor=2.))
    base = raw["base"]["g1"]["value"]
    assert raw["low"]["g1"]["value"] == pytest.approx(.5*base)
    assert raw["high"]["g1"]["value"] == pytest.approx(2*base)
    assert raw["base"]["g1"]["origin"] == "data"
    assert raw["low"]["g1"]["origin"] == "user"
    assert defaults(h)["low"]["g1"]["origin"] == "default"
    with pytest.raises(ValueError,match="至少5pp"):
        defaults(h,dict(scenario_min_gap=.01))


@pytest.mark.parametrize("amount,expected", [
    (3.21261e11,"约 3212.6 亿元"), (1e8,"约 1.0 亿元"),
    (9e7,"约 9000.0 万元"), (0,"约 0.0 万元"),
])
def test_funding_amount_uses_human_units_without_changing_scale(amount, expected):
    assert funding_amount(amount,"CNY") == expected
    assert "USD" in funding_amount(amount,"USD")


@pytest.mark.parametrize("explicit", [False,True])
def test_funding_failure_explains_cash_and_remaining_financing(explicit):
    h,raw = fixture()
    h.company = replace(h.company,financial_currency="CNY")
    raw["cfo_ratio"] = dict(value=0.,source="synthetic")
    raw["capex_ratio"]["value"] = .1
    raw["available_cash"]["value"] = 2e8
    raw["funding_limit"].update(value=1e8,origin="user" if explicit else "default")
    h.latest.revenue = 1e10
    with pytest.raises(ValueError) as error:
        project(h,"low",raw)
    reason = str(error.value)
    assert "悲观情景：首年现金缺口（约 13.0 亿元）超过可动用资金" in reason
    assert "可用资金（约 2.0 亿元）+融资上限扣除已用额度后的余额（约 1.0 亿元）" in reason
    assert "融资缺口为约 11.0 亿元" in reason
    assert ("缺少融资发行价和额度依据" in reason) is not explicit
    assert "因此不出价" in reason and "e+" not in reason


@pytest.mark.parametrize("theta,blocked", [(-.2,False),(1.5,False),(-.200001,True),(1.500001,True),(.4,False)])
def test_linked_path_solve_and_inclusive_guard(theta, blocked):
    h, raw = fixture()
    original = deepcopy(raw)
    candidate = scaled_path(raw, theta)
    p = project(h,"base",candidate)
    h.current_price = h.current_price_fin = price_for_hurdle(p,.07)
    model = build(h,10)
    reverse = model["reverse_dcf"]
    assert reverse["implied_theta"] == pytest.approx(theta,abs=1e-9)
    assert reverse["implied_g2"] == pytest.approx((theta+.04)/2)
    assert (model["status"] == "growth_unmodelled") is blocked
    g2 = (theta+.04)/2
    assert p.bridge["annual_path"][2]["revenue_growth"] == pytest.approx(.875*g2+.125*.04)
    assert p.bridge["annual_path"][-1]["revenue_growth"] == .04
    assert raw == original


def test_high_assumption_does_not_gate_but_unbracketed_theta_does():
    h, raw = fixture()
    h.current_price = h.current_price_fin = price_for_hurdle(project(h,"base",scaled_path(raw,.3)),.07)
    for scenario in h.company.identity_metadata["tech_cycle"].values():
        scenario["g1"]["value"] = 2.
    assert build(h,10)["status"] == "ok"
    h.current_price = h.current_price_fin = 1e100
    model = build(h,10)
    assert model["status"] == "growth_unmodelled"
    assert model["reverse_dcf"]["status"] == "no_root"
    assert model["reverse_dcf"]["outside_reasonable_range"] is True
