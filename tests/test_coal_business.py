from types import SimpleNamespace

import pytest
from xborder.coal_business import coal_card
from xborder.coal_reserves import noncoal_terminal_value, project_coal_reserves
from xborder.valuation import price_for_hurdle, solve_irr

from tests.test_coal_integration import build, coal_inputs


@pytest.mark.parametrize("basis", ["dps_per_share", "fcfe_total", "fcff_total"])
def test_other_business_modes_sum_to_equity_once(basis):
    plans = {s: {"coal_reserve_inputs": {**coal_inputs(basis), "noncoal_tail_mode": mode}}
             for s, mode in zip(("low", "base", "high"), ("none", "continue", "exit"))}
    target, _, model = build(basis, plans)
    projections = model["projections"]
    card = coal_card(SimpleNamespace(target=target), projections, .07)
    for name, p in projections.items():
        assert sum(k["values"][name] for k in card["parts"]) == pytest.approx(price_for_hurdle(p, .07))
    shares = 1 if basis == "dps_per_share" else 10
    tail = card["parts"][2]["values"]
    assert tail == pytest.approx(dict(low=0., base=10/.07/1.07**7/shares, high=100/1.07**7/shares))
    p = projections["base"]
    assert price_for_hurdle(p, 0.) is None
    assert solve_irr(price_for_hurdle(p, .07), p) == pytest.approx(.07)
    p.bridge["coal_reserves"]["rows"][-1]["noncoal_cash"] = 0.
    assert noncoal_terminal_value(p.bridge["coal_reserves"], 0.) == 0.


def test_price_and_voluntary_curtailment_act_together():
    from datetime import date

    from xborder.coal_reserves import disclosed_coal_plan
    from xborder.industry import _curated_company
    from xborder.universe import get_company

    facts = _curated_company(get_company("601898.SS"))["coal_disclosures"]
    plan = disclosed_coal_plan(facts, date(2026, 11, 26), "base", 7)
    del plan["reserves_as_of"]
    assert plan["noncoal_tail_mode"] == "continue"
    old = project_coal_reserves(**plan)["rows"][0]
    for year in plan["annual_plan"]:
        year["price"] *= .95
    lower = project_coal_reserves(**plan)["rows"][0]
    assert lower["production_tonnes"] < old["production_tonnes"]
    plan["mine_schedule"]["production_cut"] = .10
    cut = project_coal_reserves(**plan)["rows"][0]
    assert cut["production_tonnes"] == pytest.approx(.9*lower["production_tonnes"])
    plan["mine_schedule"]["capacity_mt"] *= 1.1
    larger = project_coal_reserves(**plan)["rows"][0]
    assert larger["production_tonnes"] == pytest.approx(1.1*cut["production_tonnes"])
    assert cut["noncoal_cash"] == old["noncoal_cash"]
    assert cut["coal_cash"] < lower["coal_cash"] < old["coal_cash"]



def test_component_override_switches_off_only_named_cash_and_its_continuation():
    p = coal_inputs("dps_per_share")
    p.update(noncoal_tail_mode="continue",
             other_segments=dict(weights={"电力": 1.2, "抵销": -.2}, source="test disclosed weights"))
    rows = p["annual_plan"]
    for row in rows:
        row["other_cash_overrides"] = {"电力": None, "抵销": None}
    target, _, baseline = build(overrides={"base": {"coal_reserve_inputs": p}})
    v = baseline["projections"]["base"]
    card = coal_card(SimpleNamespace(target=target), {"base": v}, .07)
    assert sum(x["values"]["base"] for x in card["parts"]) == pytest.approx(price_for_hurdle(v, .07))
    assert next(x for x in card["parts"] if x["label"] == "抵销")["values"]["base"] == pytest.approx(-2/.07)
    for row in rows:
        row["other_cash_overrides"]["抵销"] = 0.
    _, _, revised = build(overrides={"base": {"coal_reserve_inputs": p}})
    newer = revised["projections"]["base"]
    assert price_for_hurdle(newer, .07)-price_for_hurdle(v, .07) == pytest.approx(2/.07)
    assert newer.bridge["coal_reserves"]["rows"][0]["segment_cash"] == {"电力": 12., "抵销": 0.}
