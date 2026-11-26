"""Nuclear project estimates and independent returns; offline synthetic cases."""

import pytest
from xborder.nuclear import project_return

from tests.test_nuclear_cashflow import base, case


def cashflows(values):
    return {"source": "synthetic audited project cash flow", "complete_lifecycle": True,
            "basis": "unlevered", "currency": "CNY", "annual_cashflows": [
                {"year": 2025 + i, "amount": value} for i, value in enumerate(values)]}


def test_project_irr_requires_complete_independent_sourced_series():
    assert project_return({})["status"] == "unavailable"
    data = cashflows([-100, 110])
    out = project_return({"project_cashflows": data})
    assert out["status"] == "ok"
    assert out["irr"] == pytest.approx(0.1)
    assert out["basis"] == "unlevered"
    assert out["source"] == data["source"]
    assert project_return({"project_cashflows": {**data, "source": ""}})["status"] == "unavailable"
    assert project_return({"project_cashflows": {**data, "complete_lifecycle": False}})["status"] == "unavailable"
    assert project_return({"project_cashflows": cashflows([-100, 300, -250])})["status"] == "unavailable"
    data["annual_cashflows"][1]["year"] += 1
    assert project_return({"project_cashflows": data})["status"] == "unavailable"


def test_project_dates_and_historical_allocation_are_not_future_spending():
    def mutate(panel):
        panel["tier2"]["units"][1].update(
            construction_start="2024-01", commercial_date="2027-01",
            remaining_capex_cny=36e6, capex_as_of="2024-12")
    projection = base(mutate=mutate)
    item = projection.bridge["construction_inputs"][0]
    assert item["construction_start"] == "2024-01"
    assert item["capex_allocation_start"] == "2025-01"
    assert item["estimated_pre_forecast_capex_cny"] == pytest.approx(18e6)
    assert item["remaining_capex_cny"] == pytest.approx(18e6)
    assert sum(row["construction_capex"] for row in projection.bridge["cash_flow_schedule"]) == pytest.approx(18e6)
    assert item["project_return"]["status"] == "unavailable"
    assert "非实际" in item["estimated_pre_forecast_capex_basis"]


def test_missing_start_and_cod_do_not_invent_construction_date():
    def mutate(panel):
        panel["tier2"]["units"][1].update(commercial_date=None, construction_start=None)
    result = case(mutate=mutate)
    assert result["status"] == "unavailable"
    assert "缺少投产日和开工日" in result["reason"]


def test_estimated_cod_and_project_return_are_exposed():
    def mutate(panel):
        panel["tier2"]["units"][1].update(commercial_date=None, construction_start="2026-10", project_cashflows=cashflows([-100, 110]))
    item = base(mutate=mutate).bridge["construction_inputs"][0]
    assert item["commercial_date"] == "2031-06"
    assert "估算" in item["commercial_date_basis"]
    assert item["project_return"]["irr"] == pytest.approx(0.1)
    assert item["construction_months_source"]


def test_operating_unit_return_and_user_cost_do_not_inherit_unrelated_source():
    def mutate(panel):
        panel['tier2']['units'][0]['project_cashflows'] = cashflows([-100, 110])
        unit = panel['tier2']['units'][1]
        unit.update(remaining_capex_cny=36e6, capex_as_of='2024-12',
                    commercial_date='2027-01', manual_override_fields=['commercial_date', 'remaining_capex_cny'])
        unit.pop('cost_source', None)
    projection = base(mutate=mutate)
    operating = projection.bridge['project_returns'][0]
    assert operating['status'] == 'ok'
    assert operating['irr'] == pytest.approx(0.1)
    item = projection.bridge['construction_inputs'][0]
    assert '用户手工' in item['commercial_date_basis']
    assert '未提供金额来源' in item['source']
    assert '披露剩余' not in item['basis']
