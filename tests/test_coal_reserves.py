"""Finite reserve and separately-valued non-coal cash-flow contracts."""
from copy import deepcopy
from math import isfinite

import pytest
from xborder.coal_reserves import coal_tail_value, present_value, project_coal_reserves

SOURCES = {
    "reserves": "披露的期末可采储量",
    "base_production": "同口径年产量",
    "coal_cash": "煤炭现金/产量，线性假设",
    "noncoal_cash": "非煤业务现金流预测",
    "coal_tail": "尾期产量和单位现金不增长的研究假设",
    "noncoal_tail": "非煤独立剩余价值研究假设",
}


def inputs():
    return dict(
        reserves_tonnes=250,
        base_production_tonnes=100,
        annual_plan=[
            dict(year=2027, production_tonnes=100, coal_cash_per_tonne=2, noncoal_cash=30),
            dict(year=2028, production_tonnes=100, coal_cash_per_tonne=3, noncoal_cash=40),
        ],
        coal_tail=dict(annual_production_tonnes=40, coal_cash_per_tonne=4),
        noncoal_tail_value=700,
        basis="fcff_total", currency="CNY", sources=deepcopy(SOURCES),
    )


def test_annual_path_and_fractional_tail_reconcile():
    model = project_coal_reserves(**inputs())
    assert [row["production_tonnes"] for row in model["rows"]] == [100, 100]
    assert [row["closing_reserves_tonnes"] for row in model["rows"]] == [150, 50]
    assert [row["total_cash"] for row in model["rows"]] == [230, 340]
    tail = model["coal_tail"]
    assert tail["full_years"] == 1
    assert tail["final_fraction"] == pytest.approx(.25)
    assert tail["final_production_tonnes"] == 10
    assert tail["closing_reserves_tonnes"] == 0
    assert coal_tail_value(model, .1) == pytest.approx(160 / 1.1 + 40 / 1.1**2)
    result = present_value(model, .1)
    expected = 230 / 1.1 + 340 / 1.1**2 + 160 / 1.1**3 + 40 / 1.1**4 + 700 / 1.1**2
    assert result["cash_flow_pv"] == pytest.approx(expected)
    assert result["noncoal_tail_pv"] == pytest.approx(700 / 1.1**2)


def test_reserve_exhaustion_scales_only_coal_and_keeps_noncoal():
    data = inputs()
    data["reserves_tonnes"] = 150
    data["coal_tail"] = None
    model = project_coal_reserves(**data)
    assert model["rows"][1]["production_tonnes"] == 50
    assert model["rows"][1]["coal_cash"] == 150
    assert model["rows"][1]["noncoal_cash"] == 40
    assert model["rows"][1]["total_cash"] == 190
    assert model["coal_tail"]["closing_reserves_tonnes"] == 0
    assert coal_tail_value(model, .07) == 0
    assert present_value(model, 0)["cash_flow_pv"] == 230 + 190 + 700


def test_zero_reserves_and_negative_cash_remain_explicit():
    data = inputs()
    data["reserves_tonnes"] = 0
    data["annual_plan"][0]["noncoal_cash"] = -10
    data["coal_tail"] = None
    data["noncoal_tail_value"] = 0
    model = project_coal_reserves(**data)
    assert model["rows"][0]["coal_cash"] == 0
    assert model["rows"][0]["total_cash"] == -10
    assert model["rows"][1]["total_cash"] == 40
    assert present_value(model, 0)["cash_flow_pv"] == 30


def test_negative_unit_coal_cash_preserved_in_partial_year():
    data = inputs()
    data["reserves_tonnes"] = 150
    data["annual_plan"][1]["coal_cash_per_tonne"] = -2
    data["coal_tail"] = None
    model = project_coal_reserves(**data)
    assert model["rows"][1]["coal_cash"] == -100
    assert model["rows"][1]["total_cash"] == -60


def test_zero_and_negative_rates_use_same_finite_cash_schedule():
    model = project_coal_reserves(**inputs())
    assert coal_tail_value(model, 0) == pytest.approx(200)
    assert coal_tail_value(model, -.1) == pytest.approx(160 / .9 + 40 / .9**2)
    assert coal_tail_value(model, 1e-12) == pytest.approx(200, rel=1e-10)
    with pytest.raises(ValueError, match="大于 -100%"):
        present_value(model, -1)


@pytest.mark.parametrize("key", ["reserves", "base_production", "coal_cash", "noncoal_cash", "coal_tail", "noncoal_tail"])
def test_every_input_group_needs_provenance(key):
    data = inputs()
    del data["sources"][key]
    with pytest.raises(ValueError, match=key):
        project_coal_reserves(**data)


@pytest.mark.parametrize("key", ["reserves_tonnes", "base_production_tonnes", "noncoal_tail_value"])
@pytest.mark.parametrize("value", [None, float("nan"), True])
def test_missing_nonfinite_or_boolean_not_silently_zero(key, value):
    data = inputs()
    data[key] = value
    with pytest.raises(ValueError):
        project_coal_reserves(**data)


def test_missing_tail_or_invalid_production_does_not_use_perpetuity():
    data = inputs()
    data["coal_tail"] = None
    with pytest.raises(ValueError, match="有限尾期"):
        project_coal_reserves(**data)
    data["coal_tail"] = dict(annual_production_tonnes=0, coal_cash_per_tonne=1)
    with pytest.raises(ValueError, match="必须为正"):
        project_coal_reserves(**data)


def test_noncoal_cash_and_tail_are_independent_required_inputs():
    data = inputs()
    del data["annual_plan"][0]["noncoal_cash"]
    with pytest.raises(ValueError, match="非煤现金"):
        project_coal_reserves(**data)
    data = inputs()
    data["noncoal_tail_value"] = None
    with pytest.raises(ValueError, match="非煤预测期后价值"):
        project_coal_reserves(**data)


def test_period_sequence_units_and_cash_basis_are_explicit():
    data = inputs()
    data["annual_plan"][1]["year"] += 1
    with pytest.raises(ValueError, match="连续年份"):
        project_coal_reserves(**data)
    for key, value in (("basis", "fcff"), ("currency", "")):
        data = inputs()
        data[key] = value
        with pytest.raises(ValueError):
            project_coal_reserves(**data)


def test_long_tail_closed_form_needs_no_year_array():
    data = inputs()
    data["reserves_tonnes"] = 1_000_000_200
    data["coal_tail"]["annual_production_tonnes"] = 1
    model = project_coal_reserves(**data)
    assert model["coal_tail"]["full_years"] == 1_000_000_000
    assert isfinite(coal_tail_value(model, .07))
    assert coal_tail_value(model, .07) == pytest.approx(4 / .07)


def test_terminal_value_is_not_net_debt_or_share_adjusted():
    model = project_coal_reserves(**inputs())
    zero_tail = deepcopy(model)
    zero_tail["noncoal_tail_value"] = 0
    assert present_value(model, .1)["cash_flow_pv"] - present_value(zero_tail, .1)["cash_flow_pv"] == pytest.approx(700 / 1.1**2)
    assert model["basis"] == "fcff_total"
    assert model["currency"] == "CNY"
    assert model["sources"]["noncoal_tail"] == SOURCES["noncoal_tail"]
