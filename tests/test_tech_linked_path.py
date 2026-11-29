from copy import deepcopy

import pytest

from tests.test_tech_cycle import fixture
from xborder.tech_cycle import build, defaults, project, report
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
    assert scenarios["low"]["g1"]["value"] == min(expected)
    assert scenarios["high"]["g1"]["value"] == max(expected)
    rendered = report(dict(inputs=scenarios))
    assert "FY2024同比=200.0000%" in rendered and f"三年CAGR={cagr:.4%}" in rendered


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
