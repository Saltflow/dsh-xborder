"""Coal must not silently turn exhaustible mining cash into a perpetuity."""
from copy import deepcopy
from dataclasses import replace

import pytest
from xborder.coal_reserves import present_value
from xborder.config import Settings
from xborder.drivers import build_driver_model, dcf_path
from xborder.valuation import evaluate, price_for_hurdle, sensitivity

from tests.test_driver_models import assumptions, company, history, panel


def coal_inputs(basis="fcff_total"):
    return {
        "reserves_as_of": "2025-12-31",
        "reserves_tonnes": 50,
        "base_production_tonnes": 3,
        "annual_plan": [
            {"year": year, "production_tonnes": 3, "coal_cash_per_tonne": 2,
             "noncoal_cash": 10}
            for year in range(2026, 2033)
        ],
        "coal_tail": {"annual_production_tonnes": 10, "coal_cash_per_tonne": 2},
        "noncoal_tail_value": 100,
        "basis": basis,
        "currency": "CNY",
        "sources": {key: "synthetic test assumption" for key in (
            "reserves", "base_production", "coal_cash", "noncoal_cash",
            "coal_tail", "noncoal_tail")},
    }


def build(basis="fcff_total", overrides=None):
    target = history(company("TEST.SS", "energy", "coal"))
    target.latest.debt = 20
    target.latest.cash = 5
    target.company = replace(target.company, market="HK", price_currency="HKD")
    target.fx_current = 0.9
    inputs = coal_inputs(basis)
    industry = panel("coal")
    industry["tier2"]["coal_reserve_inputs"] = inputs
    model = build_driver_model(target, industry, assumptions(), 7, project_overrides=overrides)
    return target, industry, model


def test_missing_input_explicitly_unavailable_without_perpetual_fallback():
    target = history(company("TEST.SS", "energy", "coal"))
    industry = panel("coal")
    del industry["tier2"]["coal_reserve_inputs"]
    model = build_driver_model(target, industry, assumptions(), 7)
    assert model["status"] == "unavailable"
    assert "可采储量" in model["reason"]
    assert model["scenarios"] == {}


@pytest.mark.parametrize("basis", ["fcff_total", "fcfe_total", "dps_per_share"])
def test_coal_price_and_dcf_trace_use_identical_finite_cash_chain(basis):
    target, industry, model = build(basis)
    assert model["status"] == "ok", model
    projection = model["projections"]["base"]
    assert projection.terminal_mode == "coal_finite"
    assert projection.reserve_start_mmboe is None
    inputs = projection.bridge["coal_reserves"]
    reference = present_value(inputs, .07)["cash_flow_pv"]
    expected = (reference - 15) / 10 if basis == "fcff_total" else (
        reference / 10 if basis == "fcfe_total" else reference)
    assert price_for_hurdle(projection, .07) == pytest.approx(expected)
    assert dcf_path(projection, .07)[0]["value"] == pytest.approx(expected)
    result = evaluate(target, assumptions(), Settings(), model, industry_panel=industry)
    assert result["base"].hurdle_prices[.07] == pytest.approx(expected)
    assert result["base"].hurdle_prices_quote[.07] == pytest.approx(expected / .9)
    rows = sensitivity(target, assumptions(), Settings(), driver_model=model, industry_panel=industry)
    assert len(rows) == 1
    assert rows[0]["price"] == pytest.approx(expected)


def test_exhaustion_only_stops_coal_and_retains_noncoal():
    target, industry, _ = build()
    plan = coal_inputs()
    plan["reserves_tonnes"] = 4
    plan["coal_tail"] = None
    industry["tier2"]["coal_reserve_inputs"] = plan
    model = build_driver_model(target, industry, assumptions(), 7)
    rows = model["projections"]["base"].bridge["coal_reserves"]["rows"]
    assert [row["production_tonnes"] for row in rows] == [3, 1, 0, 0, 0, 0, 0]
    assert all(row["noncoal_cash"] == 10 for row in rows)
    assert model["projections"]["base"].bridge["coal_reserves"]["noncoal_tail_value"] == 100


def test_scenario_inputs_are_independent_and_rebuild_uses_them():
    low = coal_inputs()
    high = deepcopy(low)
    high["annual_plan"][0]["noncoal_cash"] = 25
    overrides = {"low": {"coal_reserve_inputs": low},
                 "base": {"coal_reserve_inputs": low},
                 "high": {"coal_reserve_inputs": high}}
    target, industry, model = build(overrides=overrides)
    values = model["projections"]
    assert price_for_hurdle(values["high"], .07) > price_for_hurdle(values["base"], .07)
    assert model["project_overrides"] == overrides
    assert sensitivity(target, assumptions(), Settings(), driver_model=model, industry_panel=industry)[0]["price"] == pytest.approx(price_for_hurdle(values["base"], .07))


@pytest.mark.parametrize("mutation", ["missing_source", "missing_noncoal", "bad_currency", "bad_date", "missing_debt", "bad_year"])
def test_missing_or_inconsistent_contract_never_produces_price(mutation):
    target, industry, _ = build()
    inputs = industry["tier2"]["coal_reserve_inputs"]
    if mutation == "missing_source":
        del inputs["sources"]["noncoal_tail"]
    elif mutation == "missing_noncoal":
        del inputs["annual_plan"][0]["noncoal_cash"]
    elif mutation == "bad_currency":
        inputs["currency"] = "HKD"
    elif mutation == "bad_date":
        inputs["reserves_as_of"] = "2024-12-31"
    elif mutation == "missing_debt":
        target.latest.debt = None
    elif mutation == "bad_year":
        inputs["annual_plan"][0]["year"] += 1
    model = build_driver_model(target, industry, assumptions(), 7)
    assert model["status"] == "unavailable", mutation
    assert not model["scenarios"]


def test_zero_debt_and_cash_are_explicit_not_missing():
    target, industry, _ = build()
    target.latest.debt = target.latest.cash = 0
    projection = build_driver_model(target, industry, assumptions(), 7)["projections"]["base"]
    assert projection.net_debt == 0
    assert price_for_hurdle(projection, .07) == pytest.approx(present_value(projection.bridge["coal_reserves"], .07)["cash_flow_pv"] / 10)


def test_per_share_dividend_rejects_negative_distribution():
    target, industry, _ = build("dps_per_share")
    industry["tier2"]["coal_reserve_inputs"]["annual_plan"][0]["coal_cash_per_tonne"] = -1
    result = build_driver_model(target, industry, assumptions(), 7)
    assert result["status"] == "unavailable"
    assert "股息" in result["reason"]
