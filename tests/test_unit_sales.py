"""Physical volume, blended selling price, attributable cash and shareholder value."""
from datetime import date

import pytest
from xborder.drivers import DriverScenario, build_driver_model
from xborder.unit_sales import sales_cases, sales_projection
from xborder.valuation import price_for_hurdle

from tests.test_driver_models import assumptions, company, history


def business():
    h = history(company("TEST", "consumer", "baijiu"))
    y = h.latest
    y.filing_date, y.fcf, y.net_income, y.cash = date(2026, 4, 1), 900_000, 80, 100
    facts = {"2025": {"products": [{"tonnes": 20, "sales_wan": 200}],
                      "group_profit": 100, "finance_principal": {"customer_deposits_received": 200_000,
                          "loans_advanced": 50_000, "bank_deposits_placed": 20_000, "interbank_lending": -10_000}}}
    return h, facts


def test_same_business_evidence_sets_model_and_removes_loan_principal_only_once():
    h, facts = business()
    panel = {"profile": "baijiu", "tier2": {"unit_sales_facts": facts}}
    model = build_driver_model(h, panel, assumptions(), 7)
    assert model["profile"] == "unit_sales"
    p = model["projections"]["base"]
    expected_cash = (900_000 - (200_000 - 50_000 - 20_000 + 10_000)) * .8
    assert p.years[0].fcf == pytest.approx(expected_cash)
    assert price_for_hurdle(p, .07) == pytest.approx(expected_cash / h.current_shares / .07)
    h.latest.filing_date = date(2027, 1, 1)
    with pytest.raises(ValueError, match="同一年度"):
        sales_cases(h, facts)


@pytest.mark.parametrize("key,delta,increment", [
    ("sales_tonnes", 1, 4e4), ("realization_wan_t", 1, 20e4), ("cash_outlay_wan_t", 1, -20e4)])
def test_single_year_physical_input_changes_only_its_cash_and_discounted_value(key, delta, increment):
    h, _ = business()
    raw = dict(sales_tonnes=20., realization_wan_t=10., cash_outlay_wan_t=6.)
    base = sales_projection(h, "base", DriverScenario("基准", raw, {}), 7)
    values = [raw[key]] * 7
    values[0] += delta
    changed = sales_projection(h, "base", DriverScenario("基准", {**raw, key: values}, {}), 7)
    assert changed.years[0].fcf - base.years[0].fcf == pytest.approx(increment)
    assert changed.years[1:] == base.years[1:]
    assert price_for_hurdle(changed, .07) - price_for_hurdle(base, .07) == pytest.approx(increment/h.current_shares/1.07)


def test_one_year_loss_consumes_cash_then_issues_shares_but_persistent_loss_is_unpriced():
    h, _ = business()
    raw = dict(sales_tonnes=1, realization_wan_t=1, cash_outlay_wan_t=[2]+[.5]*6)
    p = sales_projection(h, "base", DriverScenario("基准", raw, {}), 7)
    assert p.years[0].fcf == 0 and p.bridge["annual_path"][0]["closing_cash"] == 0
    assert p.years[0].shares == h.current_shares + (10000-100)/h.current_price_fin
    assert p.years[1].fcf == 5000
    with pytest.raises(ValueError, match="末年"):
        sales_projection(h, "base", DriverScenario("基准", {**raw, "cash_outlay_wan_t": 2}, {}), 7)


def test_explicit_first_year_growth_applies_from_the_frozen_financial_anchor():
    h, _ = business()
    panel = {"profile": "statement", "tier2": {}}
    at_zero = build_driver_model(h, panel, assumptions(), 7, {"base.revenue_growth": [0.] * 7})
    down = build_driver_model(h, panel, assumptions(), 7, {"base.revenue_growth": [-.2] + [0.] * 6})
    base = at_zero["projections"]["base"]
    changed = down["projections"]["base"]
    assert changed.years[0].revenue == pytest.approx(base.years[0].revenue * .8)
    assert changed.bridge["annual_path"][0]["revenue_growth"] == -.2
