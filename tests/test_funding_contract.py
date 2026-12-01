"""Funding/terminal economic counterexamples; fixture amounts are not market data."""
from dataclasses import replace

import pytest
from xborder.cashflow import steady_equity_cash, terminal_value_at_horizon
from xborder.config import Settings
from xborder.drivers import build_driver_model, dcf_path
from xborder.models import Projection, ProjectionYear
from xborder.valuation import evaluate, price_for_hurdle

from tests.test_driver_models import assumptions, company, history, panel


def statement(cash=0, issue_price=10):
    h = history(company("TEST", "consumer", "statement"))
    h.latest.cash = cash
    h.ttm_revenue, h.ttm_net_income = 100, -10
    m = build_driver_model(h, {"profile": "statement"}, assumptions(), 7,
                           overrides={"issue_price_fin": issue_price})
    assert m["status"] == "ok", m.get("reason")
    return m["projections"]["base"]


def test_loss_consumes_existing_cash_without_shareholder_payment():
    p = statement(cash=30)
    row, bridge = p.years[0], p.bridge["annual_path"][0]
    assert row.net_income == -10 and row.fcf == row.dps == 0
    assert row.shares == 10 and row.equity == 40
    assert bridge["cash_used"] == 10 and bridge["closing_cash"] == 20
    assert bridge["equity_raised"] == 0


def test_only_residual_gap_is_issued_and_lower_price_dilutes_more():
    cheap, dear = statement(3, 2), statement(3, 7)
    assert cheap.years[0].shares == 13.5
    assert dear.years[0].shares == 11
    for p in (cheap, dear):
        r = p.bridge["annual_path"][0]
        assert r["cash_before_funding"] == -10
        assert r["equity_raised"] == 7 and r["closing_cash"] == 0
        assert p.years[0].equity == 47
        assert p.years[0].dps == 0  # proceeds are not dividends


def terminal_projection(income=-10, roe=.01, growth=.025):
    rows = [ProjectionYear(2026+i, 100, income, income, 0, 50, income, 1, 50) for i in range(7)]
    return Projection("base", "fixture", rows, {"reinvestment_roe": roe},
                      cash_flow_basis="fcfe", terminal_mode="equity_reinvestment",
                      perpetual_growth=growth)


def test_loss_cannot_flip_to_positive_terminal_and_zero_retention_is_valid():
    p = terminal_projection()
    assert terminal_value_at_horizon(p, .07) is None
    assert price_for_hurdle(p, .07) is None
    zero = terminal_projection(10, .025)
    assert terminal_value_at_horizon(zero, .07) == pytest.approx(
        (10 * 1.025 - 10 * .025 / .025) / (.07 - .025))
    assert price_for_hurdle(zero, .07) == pytest.approx(
        sum(10/1.07**i for i in range(1, 8)) + .25 / (.07-.025) / 1.07**7)
    assert steady_equity_cash(replace(zero.years[-1], net_income=0), .10, .025) == 0


def test_tail_graph_shows_year_seven_residual_not_lifetime_terminal():
    p = terminal_projection(10)
    p.terminal_mode = "nuclear_lifecycle"
    p.cash_flow_tail = [replace(p.years[-1], year=2033)]
    path = dcf_path(p, .07)
    assert len(path) == 8
    assert path[-1]["value"] == pytest.approx(10/1.07)
    assert path[0]["value"] == pytest.approx(price_for_hurdle(p, .07))


def test_optional_inverse_rate_failure_does_not_block_fixed_hurdle(monkeypatch):
    h = history(company("TEST", "consumer", "statement"))
    a = assumptions()
    m = build_driver_model(h, {"profile": "statement"}, a, 7)
    monkeypatch.setattr("xborder.valuation.solve_irr", lambda *a: None)
    results = evaluate(h, a, Settings(), m, industry_panel={"profile": "statement"})
    assert len(results) == 3
    assert results["base"].implied_discount_rate is None
    assert results["base"].buy_price_quote is not None


def test_nuclear_same_operating_path_explicit_financing_changes_per_share_value():
    h, p, a = history(company("TEST", "energy", "nuclear")), panel("nuclear"), assumptions()
    p["tier2"]["units"][1].update(remaining_capex_cny=80e9, capex_as_of="2025-12")
    low = build_driver_model(h, p, a, 7, overrides={"issue_price_fin": 2})["projections"]["base"]
    high = build_driver_model(h, p, a, 7, overrides={"issue_price_fin": 20})["projections"]["base"]
    assert [r.revenue for r in low.years] == [r.revenue for r in high.years]
    assert low.bridge["funding_summary"]["equity_raised"] == high.bridge["funding_summary"]["equity_raised"]
    assert low.years[-1].shares > high.years[-1].shares
    assert price_for_hurdle(low, .07) < price_for_hurdle(high, .07)


def test_unknown_cash_needs_explicit_assumption():
    h = history(company("TEST", "consumer", "statement"))
    h.latest.cash = None
    m = build_driver_model(h, {"profile": "statement"}, assumptions(), 7)
    assert m["status"] == "unavailable" and "缺少现金余额" in m["reason"]
    m = build_driver_model(h, {"profile": "statement"}, assumptions(), 7, overrides={"available_cash_fin": 0})
    assert m["status"] == "ok"
    assert m["caveats"][0]["action"] == "assume_cash"


def test_scenario_funding_overrides_remain_distinct():
    h = history(company("TEST", "consumer", "statement"))
    h.ttm_revenue, h.ttm_net_income = 100, -10
    m = build_driver_model(h, {"profile": "statement"}, assumptions(), 7,
                           overrides={"low.issue_price_fin": 2, "base.issue_price_fin": 5, "high.issue_price_fin": 10})
    assert [m["projections"][key].years[0].shares for key in ("low", "base", "high")] == [15, 12, 11]
    assert [m["projections"][key].bridge["funding_summary"]["issue_price_fin"] for key in ("low", "base", "high")] == [2, 5, 10]
