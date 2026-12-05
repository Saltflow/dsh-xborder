"""Nuclear cash-flow contracts; synthetic fixtures, no external calls."""

from copy import deepcopy

import pytest
from xborder.cashflow import cash_flow_value, terminal_value_at_horizon, valuation_years
from xborder.drivers import build_driver_model, dcf_path
from xborder.valuation import price_for_hurdle, solve_irr

from tests.test_driver_models import assumptions, company, history, panel


def case(mutate=None, h_mutate=None, assumption=None):
    h = history(company("TEST", "energy", "nuclear"))
    p = panel("nuclear")
    if mutate:
        mutate(p)
    if h_mutate:
        h_mutate(h)
    model = build_driver_model(h, p, assumption or assumptions(), 7)
    return model


def base(**kwargs):
    model = case(**kwargs)
    assert model["status"] == "ok", model
    return model["projections"]["base"]


def test_complete_lifecycle_is_discounted_and_beam_uses_same_chain():
    p = base()
    assert p.cash_flow_basis == "fcfe" and p.net_debt == 1.5e9
    assert len(p.years) == 7 and len(p.cash_flow_tail) > 30
    assert terminal_value_at_horizon(p, 0.07) == 0
    expected = sum(
        cash_flow_value(p, y) / 1.07**i for i, y in enumerate(valuation_years(p), 1)
    )
    assert price_for_hurdle(p, 0.07) == pytest.approx(expected)
    assert dcf_path(p, 0.07)[0]["value"] == pytest.approx(expected)
    truncated = deepcopy(p)
    truncated.cash_flow_tail = []
    assert price_for_hurdle(truncated, 0.07) != pytest.approx(expected)


def test_historical_negative_fcf_and_perpetual_growth_do_not_drive_nuclear():
    a = assumptions()
    a.base.update(fcf_conversion=-9, perpetual_growth=0.25, payout=0)
    p = base(assumption=a)
    assert price_for_hurdle(p, 0.07) == pytest.approx(price_for_hurdle(base(), 0.07))
    assert "fcf_conversion" not in p.assumptions


def test_disclosed_remaining_capex_overrides_analogue_and_ownership_applied_once():
    def change(p):
        p["tier2"]["units"][1].update(remaining_capex_cny=80e6, capex_as_of="2025-12", cost_source="synthetic disclosure")

    p = base(mutate=change)
    rows = p.bridge["cash_flow_schedule"]
    assert sum(r["construction_capex"] for r in rows) == pytest.approx(80e6)
    assert rows[0]["construction_capex"] == pytest.approx(80e6 * 12 / 15)
    assert rows[2]["construction_capex"] == 0
    assert "项目输入剩余建设支出" in p.bridge["construction_inputs"][0]["basis"]
    assert p.bridge["construction_inputs"][0]["source"] == "synthetic disclosure"


def test_financing_bridge_funds_gaps_with_issuance_and_balances_debt():
    def change(p):
        p["tier2"]["units"][1].update(remaining_capex_cny=80e9, capex_as_of="2025-12")

    p = base(mutate=change, h_mutate=lambda h: setattr(h.latest, "equity", 40))
    debt = 2e9
    for r in p.bridge["cash_flow_schedule"]:
        debt += r["new_borrowing"] - r["debt_repayment"]
        assert r["closing_debt"] == pytest.approx(debt, abs=1e-5)
        gross = (
            r["operating_cash"]
            + r["investment_cash"]
            - r["maintenance_capex"]
            - r["construction_capex"]
            - r["interest"]
            - r["debt_repayment"]
            + r["new_borrowing"]
        )
        assert r["equity_cash_flow"] + r["closing_cash"] == pytest.approx(
            gross * 0.8 + r["opening_cash"] + r["placement_cash"] + r["equity_raised"], abs=1e-4
        )
        assert r["new_borrowing"] <= r["construction_capex"] * 0.8
    assert any(r["equity_raised"] > 0 for r in p.bridge["cash_flow_schedule"])
    assert all(r["equity_cash_flow"] >= 0 for r in p.bridge["cash_flow_schedule"])
    assert abs(debt) < 1e-4
    for row, cash in zip(valuation_years(p), p.bridge["cash_flow_schedule"]):
        assert row.equity == pytest.approx(cash["opening_equity"] + row.net_income
            - cash["equity_cash_flow"] + cash["equity_raised"] + cash["placement_cash"])
        assert row.dps == pytest.approx(row.fcf / cash["closing_shares"])
        assert row.eps == pytest.approx(row.net_income / cash["eps_weighted_shares"])


def test_delay_and_financing_assumptions_change_value():
    original = base()
    delayed = base(
        mutate=lambda p: p["tier2"]["units"][1].update(commercial_date="2030-04")
    )
    expensive = base(
        mutate=lambda p: p["tier2"].update(cashflow_policy={"loan_rate": 0.10})
    )
    assert price_for_hurdle(delayed, 0.07) != pytest.approx(
        price_for_hurdle(original, 0.07)
    )
    assert price_for_hurdle(expensive, 0.07) < price_for_hurdle(original, 0.07)


def test_investment_cash_is_separate_and_zero_is_not_missing():
    zero = base()
    invested = base(h_mutate=lambda h: setattr(h.latest, "investment_income_cash", 1e8))
    a, b = [p.bridge["cash_flow_schedule"][0] for p in (zero, invested)]
    assert a["operating_cash"] == b["operating_cash"]
    assert b["investment_cash"] == 1e8
    assert price_for_hurdle(invested, 0.07) > price_for_hurdle(zero, 0.07)


@pytest.mark.parametrize(
    "field",
    ["cfo", "depreciation", "cash", "debt", "total_equity", "investment_income_cash"],
)
def test_missing_cash_bridge_inputs_fail_explicitly(field):
    model = case(h_mutate=lambda h: setattr(h.latest, field, None))
    assert model["status"] == "unavailable"
    assert model["reason"] and not model.get("projections")


def test_missing_cod_estimate_has_source_and_stays_in_same_call():
    p = base(
        mutate=lambda p: p["tier2"]["units"][1].update(
            commercial_date=None, construction_start="2026-10"
        )
    )
    item = p.bridge["construction_inputs"][0]
    assert item["commercial_date"] == "2031-06"
    assert item["source"] and any("估算" in w for w in p.warnings)


def test_multiple_cash_sign_changes_do_not_produce_arbitrary_irr():
    p = base()
    p.years[0].fcf, p.years[1].fcf = 10, -10
    assert solve_irr(10, p) is None


def test_zero_generation_retains_financing_outflows():
    model = case()
    from xborder.drivers import DriverScenario, _project

    h = history(company("TEST", "energy", "nuclear"))
    p = _project(
        h,
        "nuclear",
        "base",
        DriverScenario("stop", {"utilization_factor": 0, "tariff_factor": 1}, {}),
        assumptions(),
        7,
        panel("nuclear"),
    )
    assert all(y.revenue == 0 for y in p.years)
    assert p.bridge["cash_flow_schedule"][0]["interest"] > 0
    assert price_for_hurdle(p, 0.07) < price_for_hurdle(
        model["projections"]["base"], 0.07
    )


def test_complete_disclosure_does_not_require_an_analogue_type():
    def change(p):
        p["tier2"]["units"][1].update(
            reactor_type="custom",
            construction_months=60,
            operating_life_years=40,
            remaining_capex_cny=0,
            capex_as_of="2025-12",
            cost_source="fixture disclosure",
        )

    p = base(mutate=change)
    assert sum(r["construction_capex"] for r in p.bridge["cash_flow_schedule"]) == 0
    assert p.bridge["construction_inputs"][0]["source"] == "fixture disclosure"
