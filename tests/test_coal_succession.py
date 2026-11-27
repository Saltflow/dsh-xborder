from copy import deepcopy
from datetime import date

import pytest
from xborder.coal_reserves import present_value, project_coal_reserves


@pytest.fixture
def plan():
    sources = dict.fromkeys(("reserves", "base_production", "coal_cash", "coal_tail",
                             "noncoal_cash", "noncoal_tail"), "fixture assumption")
    return dict(reserves_tonnes=110e6, base_production_tonnes=8e6, basis="dps_per_share",
                currency="CNY", sources=sources, coal_tail=None, noncoal_tail_value=1.,
                annual_plan=[dict(year=y, price=100., noncoal_cash=.4) for y in range(2027, 2034)],
                mine_schedule=dict(as_of="2026-01-01", ref_price=100., reference_cost=40., cost=40., elasticity=1.2,
                                   capacity_mt=10., shares_bn=1., payout=.2, mine_dps=1.6,
                                   projects=[], exits=[]))


def project(start, online):
    return dict(name="test mine", start=start, online=online, ramp_months=12, raw_mt=4.,
                yield_ratio=.5, ownership=.5, remaining_bn=2., service_years=5., source="fixture assumption")


def test_forecast_cost_can_move_without_repricing_reference_earnings(plan):
    plan["mine_schedule"]["cost"] = 55.
    row = project_coal_reserves(**plan)["rows"][0]
    assert row["production_tonnes"] == 8e6
    assert row["total_cash"] == pytest.approx(.4 + 1.6 * 45/60)


def test_price_response_retirement_and_reserve_balance(plan):
    plan["mine_schedule"]["exits"].append(dict(name="old mine", date="2026-07-01", capacity_mt=2.))
    for r, price in zip(plan["annual_plan"], [75., 200., 100.]):
        r["price"] = price
    rows = project_coal_reserves(**plan)["rows"]
    closed = 2 * (date(2027, 1, 1) - date(2026, 7, 1)).days / 365
    assert rows[0]["production_tonnes"] == pytest.approx((10 - closed) * .56e6)
    assert rows[1]["utilization"] == 1 and rows[1]["production_tonnes"] == 8e6
    assert rows[2]["production_tonnes"] == pytest.approx(6.4e6)
    remaining = 110e6
    for row in rows:
        assert row["opening_reserves_tonnes"] == pytest.approx(remaining)
        remaining -= row["production_tonnes"]
        assert row["closing_reserves_tonnes"] == pytest.approx(remaining)


def test_date_budget_and_ownership_change_cash_once(plan):
    mine = project("2026-01-01", "2027-01-01")
    plan["mine_schedule"]["projects"] = [mine]
    rows = project_coal_reserves(**plan)["rows"]
    assert sum(r["parent_spend_bn"] for r in rows) == pytest.approx(1.)
    assert rows[0]["total_cash"] == pytest.approx(1.6 + .4 - 2 * .5 / 1 * .2)
    assert rows[1]["production_tonnes"] == pytest.approx(8.8e6)
    assert rows[2]["total_cash"] == pytest.approx((8 + 2 * .8 * .5) * .2 + .4)
    mine.update(online="2028-01-01", remaining_bn=3., ownership=1.)
    late = project_coal_reserves(**plan)["rows"]
    assert sum(r["parent_spend_bn"] for r in late) == pytest.approx(3.)
    assert late[1]["production_tonnes"] == 8e6
    assert late[3]["total_cash"] == pytest.approx(9.6 * .2 + .4)


def test_project_after_window_independent_pv(plan):
    plan["mine_schedule"]["projects"] = [project("2033-01-01", "2034-01-01")]
    modeled = project_coal_reserves(**plan)
    assert len(modeled["rows"]) == 7
    assert modeled["coal_tail"]["window_end_reserves_tonnes"] == pytest.approx(54e6)
    pv, legacy, new, year = 1 / 1.07**7, 100., 10., 0
    while legacy > 0 or new > 0:
        year += 1
        new_capacity = 0. if year <= 8 else (1. if year == 9 else 2.)
        old_output, new_output = min(legacy, 8.), min(new, .8 * new_capacity)
        cash = (old_output + .5*new_output) * .2
        cash += (.4 if year <= 7 else 0.) - (.2 if year == 8 else 0.)
        pv += cash / 1.07**year
        legacy -= old_output
        new -= new_output
    assert present_value(modeled, .07)["cash_flow_pv"] == pytest.approx(pv)


def test_temporary_suspension_preserves_unmined_stock_and_resumes(plan):
    plan["mine_schedule"]["exits"] = [dict(name="renewal", date="2027-01-01", resume="2028-01-01",
                                          capacity_mt=2., source="assumption")]
    rows = project_coal_reserves(**plan)["rows"]
    assert [r["production_tonnes"] for r in rows[:3]] == pytest.approx([8e6, 6.4e6, 8e6])
    assert rows[1]["closing_reserves_tonnes"] == pytest.approx(110e6-14.4e6)


def test_legacy_plan_and_invalid_funding_source(plan):
    legacy = deepcopy(plan)
    del legacy["mine_schedule"]
    legacy["annual_plan"] = [dict(year=2027, production_tonnes=5e6, coal_cash_per_tonne=1e-7, noncoal_cash=.5)]
    legacy["coal_tail"] = dict(annual_production_tonnes=5e6, coal_cash_per_tonne=1e-7)
    assert project_coal_reserves(**legacy)["rows"][0]["total_cash"] == pytest.approx(1.)
    del plan["sources"]["coal_cash"]
    with pytest.raises(ValueError, match="来源"):
        project_coal_reserves(**plan)
