"""Real PICC disclosures, scalar edits and end-to-end distribution attribution."""
from datetime import date

import pytest
from xborder.drivers import build_driver_model
from xborder.industry import _curated_panel
from xborder.insurance_parts import insurance_card
from xborder.valuation import price_for_hurdle

from tests.test_driver_models import assumptions, company, history


def build(overrides=None, quote=date(2026, 11, 26)):
    issuer = company("01339.HK", "financial", "insurance")
    h = history(issuer)
    h.current_price_date = quote
    panel = {"profile": "insurance", "tier2": _curated_panel(issuer, "insurance")}
    return build_driver_model(h, panel, assumptions(True), 7, overrides)


def test_published_parent_and_parts_reconcile_before_payout():
    model = build()
    assert model["profile"] == "insurance_sotp"
    p = model["projections"]["base"]
    parts = p.bridge["annual_path"][0]["profit_mm"]
    assert sum(parts.values()) == pytest.approx(46646 + 31817 - 46822)
    assert parts["property"] == pytest.approx((40307 + 25954 - 40268) * .6898)
    assert parts["life"] == pytest.approx((11774 + 10091 - 13974) * .80)
    assert parts["health"] == pytest.approx((8182 + 3346 - 7856) * .9545)
    assert p.years[0].shares == 44_223_990_583
    for hurdle in (.05, .07, .09):
        card = insurance_card(None, model["projections"], hurdle)
        assert "44,223,990,583" in card["description"] and "留存利润" in card["description"]
        for scenario, v in model["projections"].items():
            assert sum(i["values"][scenario] for i in card["parts"]) == pytest.approx(price_for_hurdle(v, hurdle))
        assert price_for_hurdle(p, hurdle) == pytest.approx(31_641e6 * 9729 / 46646 / 44_223_990_583 / hurdle)


@pytest.mark.parametrize("key,line", [("pc_cor", "property"), ("life_margin", "life"), ("health_margin", "health")])
def test_edit_moves_only_the_selected_line(key, line):
    base = build()["projections"]["base"]
    old = base.assumptions[key]
    changed = build({"base." + key: [old, old + .01] + [old] * 5})["projections"]["base"]
    before, after = base.bridge["annual_path"], changed.bridge["annual_path"]
    assert before[0] == after[0] and before[2:] == after[2:]
    for k in before[1]["profit_mm"]:
        assert (before[1]["profit_mm"][k] == after[1]["profit_mm"][k]) == (k != line)
    difference = (changed.years[1].dps - base.years[1].dps) / 1.07**2
    assert price_for_hurdle(changed, .07) - price_for_hurdle(base, .07) == pytest.approx(difference)
    assert (difference < 0) == (key == "pc_cor")


def test_factual_constraints_and_steady_payout():
    assert build(quote=date(2026, 10, 29))["status"] == "unavailable"
    assert build({"base.payout": 1.01})["status"] == "unavailable"
    assert build({"base.pc_cor": 8})["status"] == "unavailable"
    zero = build({"base.payout": 0})["projections"]["base"]
    assert price_for_hurdle(zero, .07) == 0
    full = build({"base.payout": 1})["projections"]["base"]
    assert price_for_hurdle(full, .07) == pytest.approx(full.years[0].eps / .07)
    assert price_for_hurdle(full, 0) is None
