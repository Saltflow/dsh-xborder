"""Standalone nuclear project returns; all cash flows are synthetic probes."""
from copy import deepcopy
from datetime import date

import pytest
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.models import ReportBundle
from xborder.nuclear import project_return
from xborder.valuation import evaluate
from xborder.workbench import calculate, prepare

from tests.test_driver_models import assumptions, company, history, panel
from tests.test_workbench import bundle as regular_bundle


def sourced_cash():
    return {"source": "synthetic arithmetic probe; not a real project",
            "basis": "unlevered", "currency": "CNY", "complete_lifecycle": True,
            "annual_cashflows": [{"year": 2025, "amount": -100},
                                 {"year": 2026, "amount": 110}]}


def nuclear_bundle(*, unavailable=True):
    h = history(company("TEST", "energy", "nuclear"))
    p = panel("nuclear")
    if unavailable:
        h.current_price_date = date(2025, 12, 30)  # precedes the available FY2025 statement
    model = build_driver_model(h, p, assumptions(), 7)
    if unavailable:
        assert model["status"] == "unavailable"
        values = {}
        basis = "unavailable"
    else:
        assert model["status"] == "ok"
        values = evaluate(h, assumptions(), Settings(), model, industry_panel=p)
        basis = "model"
    return ReportBundle(target=h, peers=[], assumptions=assumptions(), valuations=values,
                        selection_notes=[], generated_at=date(2026, 11, 20),
                        data_notes=[], risks=[], model_failure=[], industry=p,
                        driver_model=model, valuation_basis=basis)


def request_for(research):
    request = deepcopy(prepare(research)["recipe"])
    request["action"] = "project_returns"
    return request


def test_unavailable_company_can_preview_project_without_changing_snapshot():
    research = nuclear_bundle()
    request = request_for(research)
    request["project_inputs"]["base"]["units"][1]["project_cashflows"] = sourced_cash()
    before = deepcopy(request)
    result = calculate(request)
    assert request == before
    assert set(result) == {"project_returns", "note"}
    project = result["project_returns"]["base"][1]
    assert project["id"] == "HY-3"
    assert project["status"] == "ok" and project["irr"] == pytest.approx(.1)
    assert project["basis"] == "unlevered" and project["currency"] == "CNY"
    assert "不代表实际收益" in result["note"]
    assert research.valuation_basis == "unavailable" and not research.valuations
    assert calculate({**request, "action": "calculate"}).valuation_basis == "unavailable"


def test_valid_company_prices_are_not_changed_by_independent_preview():
    research = nuclear_bundle(unavailable=False)
    request = request_for(research)
    existing_price = research.valuations["base"].buy_price_quote
    original_snapshot = deepcopy(request["snapshot"])
    request["project_inputs"]["base"]["units"][0]["project_cashflows"] = sourced_cash()
    out = calculate(request)
    assert out["project_returns"]["base"][0]["irr"] == pytest.approx(.1)
    assert "prices" not in out and "valuations" not in out
    assert research.valuations["base"].buy_price_quote == existing_price
    assert request["snapshot"] == original_snapshot


def test_missing_project_cashflows_are_unavailable_without_fabrication():
    request = request_for(nuclear_bundle())
    request.pop("project_inputs")
    result = calculate(request)
    for scenario in ("low", "base", "high"):
        assert [row["id"] for row in result["project_returns"][scenario]] == ["HY-1", "HY-3"]
        assert all(row["status"] == "unavailable" and row["irr"] is None
                   for row in result["project_returns"][scenario])


def test_wrong_industry_and_unbound_or_duplicate_project_ids_fail():
    normal = regular_bundle()
    request = request_for(normal)
    with pytest.raises(ValueError, match="核电"):
        calculate(request)
    request = request_for(nuclear_bundle())
    request["project_inputs"]["base"]["units"][1]["id"] = "NOT-IN-SNAPSHOT"
    with pytest.raises(ValueError, match="不在原始研究快照"):
        calculate(request)
    request = request_for(nuclear_bundle())
    units = request["project_inputs"]["base"]["units"]
    units[1]["id"] = units[0]["id"]
    with pytest.raises(ValueError, match="不得重复"):
        calculate(request)


@pytest.mark.parametrize("source", ["", "  ", None, 1, {}, ["source"]])
def test_source_must_be_nonempty_string(source):
    cash = sourced_cash()
    cash["source"] = source
    assert project_return({"project_cashflows": cash})["status"] == "unavailable"
    request = request_for(nuclear_bundle())
    request["project_inputs"]["base"]["units"][0]["project_cashflows"] = cash
    assert calculate(request)["project_returns"]["base"][0]["status"] == "unavailable"


@pytest.mark.parametrize("change", [
    {"basis": "unknown"}, {"currency": " "}, {"complete_lifecycle": False},
    {"annual_cashflows": [{"year": 2025, "amount": -100}, {"year": 2027, "amount": 110}]},
    {"annual_cashflows": [{"year": 2025, "amount": -100}, {"year": 2026, "amount": float('nan')}]},
])
def test_incomplete_cashflow_is_not_assigned_a_return(change):
    request = request_for(nuclear_bundle())
    request["project_inputs"]["base"]["units"][0]["project_cashflows"] = {**sourced_cash(), **change}
    result = calculate(request)["project_returns"]["base"][0]
    assert result["status"] == "unavailable" and result["irr"] is None


def test_source_nuclear_snapshot_allows_statement_selected_preview_only():
    request = request_for(nuclear_bundle())
    request["model_id"] = "statement"
    request["project_inputs"]["base"]["units"][1]["project_cashflows"] = sourced_cash()
    assert calculate(request)["project_returns"]["base"][1]["irr"] == pytest.approx(.1)
    assert calculate({**request, "action": "calculate", "project_inputs": {}}).valuation_basis == "unavailable"
