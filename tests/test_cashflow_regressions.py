"""Regression cases from the 2026-11-14 cash-flow audit (offline fixtures)."""

from copy import deepcopy
from dataclasses import replace

import pytest
from xborder import pipeline as pipeline_module
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model, dcf_path
from xborder.models import Projection, ProjectionYear
from xborder.pipeline import build_bundle
from xborder.providers.etf import EtfProvider
from xborder.report import render_report
from xborder.repository import ResearchRepository
from xborder.valuation import derive_assumptions, evaluate, price_for_hurdle

from tests.test_driver_models import assumptions, company, history, panel
from tests.test_etf import _scenario_metrics, etf_history
from tests.test_valuation import _history
from tests.test_valuation_consistency import _industry, _mock_repo


def test_oil_missing_debt_tail_scales_with_shares():
    h = history(company("TEST.SS", "energy", "oil_gas"), 4e11, 1e11)
    a = assumptions()
    m = build_driver_model(h, panel("oil_gas"), a, 7)
    p = m["projections"]["base"]
    assert p.cash_flow_basis == "dps"
    assert p.reserve_tail_years > 0
    assert p.reserve_tail_cash_flow == p.years[-1].dps > 0
    h2 = deepcopy(h)
    h2.current_shares *= 10
    for year in h2.years:
        year.shares *= 10
    p2 = build_driver_model(h2, panel("oil_gas"), a, 7)["projections"]["base"]
    assert price_for_hurdle(p2, 0.07) == pytest.approx(price_for_hurdle(p, 0.07) / 10)
    assert dcf_path(p, 0.07)[0]["value"] == pytest.approx(price_for_hurdle(p, 0.07))


def test_debt_changes_value_without_changing_model():
    h = _history("energy")
    h.latest.debt = h.latest.cash = 0.0
    h.current_price_date = h.latest.period_end
    a = assumptions()
    coal = panel("coal")
    coal["tier2"]["coal_reserve_inputs"]["basis"] = "fcff_total"
    model = build_driver_model(h, coal, a, 7)
    p = model["projections"]["base"]
    q = replace(p, net_debt=1e6)
    assert price_for_hurdle(q, 0.07) == pytest.approx(
        price_for_hurdle(p, 0.07) - 1e6 / p.years[-1].shares
    )
    h.latest.debt = 1e6
    rebuilt = build_driver_model(h, coal, a, 7)
    actual = rebuilt["projections"]["base"]
    assert actual.cash_flow_basis == "fcff"
    assert actual.net_debt == 1e6
    assert price_for_hurdle(actual, 0.07) == pytest.approx(price_for_hurdle(q, 0.07))
    assert price_for_hurdle(actual, 0.07) < 0


@pytest.mark.parametrize("sector", ["energy", "financial"])
def test_zero_payout_and_conversion_are_not_missing(sector):
    h = _history(sector)
    for year in h.years:
        year.payout = year.dps = year.fcf = year.cfo = year.fcf_conversion = 0.0
    a = derive_assumptions(h, Settings(offline=True))
    assert a.base["payout"] == 0
    if sector == "energy":
        assert a.base["fcf_conversion"] == 0


@pytest.mark.parametrize("payout", [None, 0.0])
def test_etf_never_substitutes_full_payout(monkeypatch, payout):
    target = etf_history()
    metrics = _scenario_metrics()
    metrics["payout"] = payout
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *a: (target, [], []))
    monkeypatch.setattr(EtfProvider, "fetch_index_metrics", lambda *a: metrics)
    bundle = build_bundle(target.company, Settings(offline=True))
    assert bundle.valuation_basis == "unavailable"
    assert bundle.valuations == {}
    assert "派息率" in bundle.driver_model["reason"]


def test_fcff_implied_rate_is_not_reported_as_shareholder_irr():
    h = _history("energy")
    h.latest.debt = h.latest.cash = 0.0
    h.current_price_date = h.latest.period_end
    a = assumptions()
    coal = panel("coal")
    coal["tier2"]["coal_reserve_inputs"]["basis"] = "fcff_total"
    model = build_driver_model(h, coal, a, 7)
    p = model["projections"]["base"]
    h.current_price_fin = price_for_hurdle(p, 0.07)
    result = evaluate(h, a, Settings(), model)["base"]
    assert result.current_irr is None
    assert result.implied_discount_rate == pytest.approx(0.07)
    assert any("不代表股东 IRR" in warning for warning in result.warnings)


def cash_projection(final_cash=0.0, growth=0.0):
    rows = [
        ProjectionYear(2026 + i, 10, 2, 2, cash, 10, cash, 1, 10)
        for i, cash in enumerate([1.0, final_cash])
    ]
    return Projection("base", "fixture", rows, {}, perpetual_growth=growth)


def test_zero_terminal_preserves_earlier_cash():
    p = cash_projection()
    expected = 1 / 1.07
    assert price_for_hurdle(p, 0.07) == pytest.approx(expected)
    assert dcf_path(p, 0.07)[0]["value"] == pytest.approx(expected)


@pytest.mark.parametrize("cash,growth", [(-1, 0), (None, 0), (1, 0.07), (1, 0.08)])
def test_invalid_terminal_has_no_fake_zero_price(cash, growth):
    p = cash_projection(cash, growth)
    assert price_for_hurdle(p, 0.07) is None
    assert dcf_path(p, 0.07) == []


def test_finite_negative_tail_is_not_clipped():
    p = replace(
        cash_projection(),
        terminal_mode="exhaustible",
        reserve_tail_years=1,
        reserve_tail_cash_flow=-2,
    )
    assert price_for_hurdle(p, 0.07) == pytest.approx(1 / 1.07 - 2 / 1.07**3)


def test_invalid_valuation_is_unavailable_in_json_and_report(monkeypatch):
    h = _history("energy")
    h.latest.cash = 0.0
    _mock_repo(monkeypatch, h)
    industry = _industry(
        {"profile": "statement", "tier2": {"metrics": []}}, "statement", "财务代理"
    )
    monkeypatch.setattr(pipeline_module, "build_industry_panel", lambda *a: industry)
    bundle = build_bundle(
        h.company, Settings(offline=True), overrides={"perpetual_growth": 0.07}
    )
    assert bundle.valuation_basis == "unavailable"
    assert bundle.valuations == {}
    assert bundle.heatmap == {}
    assert bundle.sensitivity == []
    assert "DCF 不适用" in bundle.driver_model["valuation_error"]
    assert _bundle_json(bundle)["valuations"] == {}
    assert "DCF 不适用" in render_report(bundle)


def test_large_payout_is_not_filtered_out():
    h = _history("energy")
    for year in h.years:
        year.payout = 2.0
    assert derive_assumptions(h, Settings()).base["payout"] == 2.0


@pytest.mark.parametrize("profile", ["coal", "oil_gas"])
def test_flat_commodity_scenario_has_no_hidden_inflation(profile):
    h = history(company("TEST.SS", "energy", profile), 4e11, 1e11)
    a = assumptions()
    if profile == "coal":
        model = build_driver_model(h, panel(profile), a, 7)
        rows = model["projections"]["base"].bridge["coal_reserves"]["rows"]
        assert all(row["coal_cash"] == pytest.approx(rows[0]["coal_cash"]) for row in rows)
        assert all(row["noncoal_cash"] == pytest.approx(rows[0]["noncoal_cash"]) for row in rows)
    else:
        model = build_driver_model(h, panel(profile), a, 7, overrides={"base.volume_growth": 0.0})
        rows = model["projections"]["base"].years
        assert rows[-1].revenue == pytest.approx(rows[0].revenue)
        assert rows[-1].net_income == pytest.approx(rows[0].net_income)
