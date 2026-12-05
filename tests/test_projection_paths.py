"""Economic invariants, rather than snapshots of headline prices."""

from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest
from xborder.cashflow import terminal_value_at_horizon
from xborder.config import Settings
from xborder.diagnostics import growth_diagnostics
from xborder.drivers import build_driver_model, dcf_path
from xborder.events import load_events
from xborder.valuation import derive_assumptions, price_for_hurdle, solve_irr
from xborder.workbench import trace

from tests.test_driver_models import assumptions, company, history, panel


def statement(h=None, a=None):
    h = h or history(company("TEST.SS", "consumer", "test"))
    a = a or assumptions()
    m = build_driver_model(h, {"profile": "statement"}, a, 7)
    assert m["status"] == "ok", m
    return m["projections"]["base"]


def test_ttm_levels_are_paired_and_not_multiplied_again():
    h = history(company("TEST.SS", "consumer", "test"))
    h.ttm_revenue, h.ttm_net_income = 200, 30
    p = statement(h)
    assert (p.years[0].revenue, p.years[0].net_income) == (200, 30)
    h.ttm_revenue = 400
    assert statement(h).years[0].revenue == 400
    h.ttm_net_income = None
    assert statement(h).years[0].revenue == h.latest.revenue


@pytest.mark.parametrize("profile", ["statement", "bank", "insurance", "coal"])
def test_whole_year_cash_is_paid_on_each_quote_anniversary(profile):
    h = history(company("TEST.SS", "test", profile))
    h.current_price_date = date(2028, 2, 29)
    industry = panel(profile)
    if profile == "bank":
        from tests.bank_fixtures import rows
        from xborder.bank_operating import operating_inputs
        main, income = rows(2027)
        industry["tier2"]["operating_inputs"] = operating_inputs(main, income, h.current_price_date)
    if profile == "coal":
        data = industry["tier2"]["coal_reserve_inputs"]
        data["reserves_as_of"] = "2028-02-29"
        for index, row in enumerate(data["annual_plan"], 1):
            row["year"] = 2028 + index
    # Keep a positive payout so the implied rate is identifiable.
    overrides = {"credit_cost": 0.038} if profile == "bank" else None
    p = build_driver_model(h, industry, assumptions(profile in ("bank", "insurance")),
                           7, overrides=overrides)["projections"]["base"]
    rows = trace(p, [.07], 1)["years"]
    curve = dcf_path(p, .07)
    assert [point["date"] for point in curve[:2]] == ["2028-02-29", "2029-02-28"]
    assert rows[0]["period_start"] == "2028-03-01"
    assert rows[3]["period_end"] == "2032-02-29"
    for i, row in enumerate(rows, 1):
        assert row["year"] == p.years[i - 1].year == 2028 + i
        assert row["period_end"] == curve[i]["date"] and row["discount_years"] == i
        assert row["pv"]["0.07"] == pytest.approx(row["cash_per_share"] / 1.07**i)
    assert solve_irr(curve[0]["value"], p) == pytest.approx(.07)


def test_rolling_opening_uses_only_published_balances_and_identifies_the_proxy():
    h = history(company("TEST.SS", "consumer", "test"))
    h.interim_balances = [dict(period_end="2026-06-30", filed="2026-08-01", equity=65, cash=3, debt=0),
                          dict(period_end="2026-09-30", filed="2026-11-11", equity=80, cash=9, debt=0)]
    p = statement(h)
    first = p.bridge["annual_path"][0]
    assert (first["opening_equity"], first["opening_cash"]) == (65, 3)
    assert p.bridge["balance_reference_date"] == "2026-06-30"
    assert "未经重构" in p.bridge["cash_timing_basis"]
    h.ttm_revenue, h.ttm_net_income = 200, 30
    h.source_notes.update(ttm_period_end="2026-09-30", ttm_notice_date="2026-11-11")
    rejected = build_driver_model(h, panel("statement"), assumptions(), 7)
    assert rejected["status"] == "unavailable" and "晚于报价日" in rejected["reason"]


def test_history_collapse_is_not_repeated_and_order_includes_long_run():
    h = history(company("TEST.SS", "consumer", "test"))
    h.latest.revenue *= 0.45
    h.latest_yoy_revenue = 0.07
    d = growth_diagnostics(h)
    assert d["low_growth"] <= d["base_growth"] <= d["high_growth"]
    assert d["low_growth"] > -0.55


def test_definition_break_uses_current_paired_margin_and_return():
    h = history(company("000858.SZ", "consumer", "test"))
    h.ttm_revenue, h.ttm_net_income = 200, 30
    h.latest_yoy_revenue = 0.07
    a = derive_assumptions(h, Settings(), load_events("000858.SZ"))
    assert a.diagnostics["history_comparable"] is False
    assert a.base["net_margin"] == 0.15
    assert a.base["reinvestment_roe"] == 0.6
    assert a.low["revenue_growth"] == 0


def test_reinvestment_and_equity_cash_reconcile_and_terminal_costs_growth():
    a = assumptions()
    a.base["revenue_growth"] = 0.10
    p = statement(a=a)
    for row, cash in zip(p.years, p.bridge["annual_path"]):
        assert cash["closing_equity"] == pytest.approx(
            cash["opening_equity"] + row.net_income - row.fcf + cash["equity_raised"]
        )
        assert cash["cash_before_funding"] == pytest.approx(row.net_income - cash["reinvestment"])
    r = p.years[-1]
    expected = (r.net_income * 1.025 - r.net_income * 0.025 / 0.2) / r.shares / (0.07 - 0.025)
    assert terminal_value_at_horizon(p, 0.07) == pytest.approx(expected)
    assert price_for_hurdle(replace(p, net_debt=1e9), 0.07) == price_for_hurdle(p, 0.07)


def test_losses_and_funding_requirements_are_preserved():
    h = history(company("TEST.SS", "consumer", "test"))
    h.ttm_revenue, h.ttm_net_income = 100, -10
    p = statement(h)
    assert p.years[0].fcf == 0
    assert p.years[0].shares == 11
    assert p.years[0].equity == h.latest.equity
    assert p.years[0].net_income == -10
    assert p.years[0].dps == 0
    assert p.bridge["annual_path"][0]["equity_raised"] == 10


def test_transition_override_changes_path_without_clipping():
    a = assumptions()
    a.base["net_margin"] = 0.2
    normal = statement(a=a)
    a.fixed["transition_years"] = 1
    immediate = statement(a=a)
    assert immediate.years[0].net_income > normal.years[0].net_income
    assert immediate.bridge["annual_path"][0]["cash_before_funding"] < 0
    assert immediate.years[0].shares > normal.years[0].shares


def test_insurance_subsidiary_cor_does_not_drive_group_profit():
    h = history(company("TEST.HK", "financial", "insurance"))
    a = assumptions(True)
    p = panel("insurance")
    original = build_driver_model(h, p, a, 7)
    p["tier2"]["metrics"] = []
    changed = build_driver_model(h, p, a, 7)
    assert original["projections"]["base"].years == changed["projections"]["base"].years
    rejected = build_driver_model(h, p, a, 7, overrides={"cor": 0.9})
    assert rejected["status"] == "unavailable"


def test_oil_gas_separate_and_shutdown_has_no_residual_profit():
    h = history(company("TEST.SS", "energy", "oil_gas"))
    p, a = panel("oil_gas"), assumptions()
    flat = dict(
        price_factor=1.0, gas_price_factor=1.0, cost_factor=1.0, volume_growth=0.0
    )
    base = build_driver_model(h, p, a, 7, overrides=flat)["projections"]["base"]
    assert base.years[0].net_income == pytest.approx(h.latest.net_income)
    changed = build_driver_model(h, p, a, 7, overrides={**flat, "price_factor": 1.1})[
        "projections"
    ]["base"]
    assert changed.bridge["gas_revenue_cny_mm"] == base.bridge["gas_revenue_cny_mm"]
    assert changed.years[0].net_income > base.years[0].net_income
    stopped = build_driver_model(h, p, a, 7, overrides={**flat, "volume_growth": -1.0})[
        "projections"
    ]["base"]
    assert all(r.net_income == r.revenue == 0 for r in stopped.years)
    assert stopped.reserve_end_mmboe == stopped.reserve_start_mmboe
    bad = deepcopy(p)
    next(m for m in bad["tier2"]["metrics"] if m["key"] == "oil_sales_mmbbl")["points"][
        -1
    ]["period"] = "2024"
    assert build_driver_model(h, bad, a, 7)["status"] == "unavailable"


def test_insurance_terminal_uses_closing_equity_and_funds_growth():
    h = history(company("TEST.HK", "financial", "insurance"))
    p = build_driver_model(h, panel("insurance"), assumptions(True), 7)["projections"][
        "base"
    ]
    final = p.years[-1]
    expected_cash = final.equity * (0.15 - 0.025) / final.shares
    assert p.bridge["steady_cash_per_share"] == pytest.approx(expected_cash)
    assert terminal_value_at_horizon(p, 0.07) == pytest.approx(
        expected_cash / (0.07 - 0.025)
    )
