from types import SimpleNamespace

import pytest
from xborder.drivers import build_driver_model
from xborder.nuclear_business import nuclear_card, nuclear_displays
from xborder.valuation import price_for_hurdle

from tests.test_driver_models import assumptions, company, history, panel


def test_nuclear_controls_use_owned_operating_reference():
    p = panel("nuclear")
    operating, construction = p["tier2"]["units"]
    p["tier2"]["units"] = [dict(operating, id="unowned", ownership_pct=0), construction, operating]
    displays = nuclear_displays(p)
    assert displays["tariff_factor"]["scale"] == .4151
    assert displays["utilization_factor"]["scale"] == 8000
    assert "HY-1" in displays["tariff_factor"]["label"]
    assert nuclear_displays({"tier2": {"units": []}}) == {}


@pytest.mark.parametrize("hurdle", [.05, .07, .09])
def test_nuclear_cash_components_and_physical_price_follow_projection(hurdle):
    p = panel("nuclear")
    h = history(company("601985.SS", "energy", "核电"))
    new_units = [dict(u, tariff_cny_kwh=.42) for u in p["tier2"]["units"]]
    changes = {"base": {"units": new_units}}
    model = build_driver_model(h, p, assumptions(), 7, project_overrides=changes)
    cases = model["projections"]
    card = nuclear_card(SimpleNamespace(industry=p, driver_model=model), cases, hurdle)
    assert "按分配时点" in card["parts_title"]
    primary = [c for c in card["controls"] if not c.get("secondary")]
    assert [c["key"] for c in primary if "key" in c] == ["tariff_factor", "utilization_factor"]
    date_control = next(c for c in primary if c.get("type") == "month")
    _, index, field = date_control["project_path"]
    assert new_units[index]["id"] == "HY-3" and new_units[index][field] == "2027-04"
    assert all(key in model["scenarios"]["base"]["drivers"] for key in
               [c["key"] for c in card["controls"] if c.get("secondary")])
    for name, projection in cases.items():
        row = projection.bridge["cash_flow_schedule"][0]
        assert row["period_start"] in card["scenarios"][name]
        assert sum(part["values"][name] for part in card["parts"]) == pytest.approx(
            price_for_hurdle(projection, hurdle))
        tariff = .42 if name == "base" else .4151
        factor = projection.bridge["parameter_path"][0]["tariff_factor"]
        assert f"{tariff * factor:.4f} 元/度" in card["scenarios"][name]
