"""Synthetic evidence only; no live-data calibration claims."""
from copy import deepcopy
from dataclasses import replace

import pytest
from tests.test_valuation import _history
from xborder.tech_cycle import build, endpoints, guard, project, KEYS, REVIEWS
from xborder.cashflow import terminal_value_at_horizon
from xborder.valuation import price_for_hurdle


def fixture():
    h = _history("generic")
    h.latest.cash = 10
    values = (.3, .2, .04, .15, .1, .05, .02, 10, 100, 20)
    raw = {k: dict(value=v, source="synthetic user scenario", basis="user_assumption") for k,v in zip(KEYS, values)}
    raw.update({k: "synthetic explicit assumption, not a real issuer fact" for k in REVIEWS})
    raw.update(known_on="2026-01-01", anchor_period="2025-12-31")
    raw["debt_cash"] = dict(value=[0]*11, source="synthetic no borrowing/repayment")
    h.company = replace(h.company, subsector="集成电路", identity_metadata={"tech_cycle": {s: deepcopy(raw) for s in ("low","base","high")}})
    # Ordinary-path fixtures use an interpretable quote; out-of-range quotes have separate guard tests.
    h.current_price = h.current_price_fin = price_for_hurdle(project(h, "base", raw), .07)
    return h, raw


def test_decay_cash_bridge_and_eleventh_year():
    h, raw = fixture()
    p = project(h, "base", raw)
    assert endpoints(.3,.2,.04) == pytest.approx([.3,.2,.18,.16,.14,.12,.10,.08,.06,.04])
    assert p.years[0].revenue == pytest.approx(130)
    for r in [*p.bridge["annual_path"],p.bridge["terminal_year"]]:
        assert r["fcfe"] == pytest.approx(r["cfo"]-r["capex"])
    last, terminal_year = p.years[-1], p.bridge["terminal_year"]
    assert terminal_year["revenue"] == pytest.approx(last.revenue*1.02)
    assert terminal_year["net_margin"] == .15
    terminal = terminal_year["fcfe"]/terminal_year["closing_shares"]/(.07-.02)
    assert terminal_value_at_horizon(p,.07) == pytest.approx(terminal)
    expected = sum(r.fcf/r.shares/1.07**t for t,r in enumerate(p.years,1)) + terminal/1.07**10
    assert price_for_hurdle(p,.07) == pytest.approx(expected)
    assert terminal_value_at_horizon(p,.02) is None


@pytest.mark.parametrize("key", ["gN", "marginN", "cash_adjustment", "ai_cycle"])
def test_missing_evidence_stops_without_fallback(key):
    h, _ = fixture()
    h.company.identity_metadata["tech_cycle"]["base"][key] = {} if key != "ai_cycle" else ""
    result = build(h,10)
    assert result["status"] == "unavailable" and not result["projections"]
    assert key in result["reason"]


def test_negative_margins_and_funding_limit():
    h, raw = fixture()
    h.latest.net_income = -20
    p = project(h,"base",raw)
    assert p.years[0].net_income < 0
    raw["funding_limit"]["value"] = 0
    raw["available_cash"]["value"] = 0
    with pytest.raises(ValueError, match="融资缺口"):
        project(h,"base",raw)


def test_both_extreme_extrapolation_guards():
    h, raw = fixture()
    p = project(h,"base",raw)
    assert "极端外推" in guard(p,.01)["message"]
    raw["perpetual_growth"]["value"] = .069
    p = project(h,"base",raw)
    assert guard(p,1e9)["terminal_share"] > .85
    assert "极端外推" in guard(p,1e9)["message"]


@pytest.mark.parametrize("sourced", [False, True])
def test_pipeline_report_and_json(monkeypatch,sourced):
    from xborder.repository import ResearchRepository
    from xborder.pipeline import build_bundle
    from xborder.config import Settings
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    h,_ = fixture()
    if not sourced:
        h.company = replace(h.company,identity_metadata={})
    monkeypatch.setattr(ResearchRepository,"load_bundle",lambda *a:(h,[],[]))
    monkeypatch.setattr(ResearchRepository,"dual_listing_snapshot",lambda *a:None)
    b=build_bundle(h.company,Settings(offline=True))
    d=_bundle_json(b)
    assert d["driver_model"]["profile"] == "tech_cycle"
    assert bool(d["valuations"])
    assert "各占50%" not in render_report(b)
    assert d["diagnostics"]["base_growth"] is None
    assert "终值现值占比" in render_report(b)
    assert d["driver_model"]["inputs"]["base"]["gN"]["origin"] == ("user" if sourced else "default")


def test_policy_defaults_use_three_year_medians_and_cash_ratios():
    from xborder.tech_cycle import defaults, POLICY
    h,_ = fixture()
    for y,margin,cfo,capex in zip(h.years[-3:],[.1,-.2,.3],[10,20,90],[1,7,3]):
        y.net_income=100*margin; y.cfo=cfo; y.capex=capex
    raw=defaults(h)["base"]
    assert raw["gN"]["value"] == .05
    assert raw["marginN"]["value"] == .1
    assert raw["cfo_ratio"]["value"] == .2
    assert raw["capex_ratio"]["value"] == .03
    assert [s["year"] for s in raw["marginN"]["samples"]] == [2023,2024,2025]
    p=project(h,"base",raw)
    for r in [*p.bridge["annual_path"],p.bridge["terminal_year"]]:
        assert r["cfo"] == pytest.approx(r["revenue"]*.2)
        assert r["capex"] == pytest.approx(r["revenue"]*.03)


@pytest.mark.parametrize("key",["cfo","capex","revenue","net_income"])
def test_default_missing_column_stops_instead_of_dropping_year(key):
    h,_=fixture(); h.company=replace(h.company,identity_metadata={})
    setattr(h.years[-2],key,None)
    m=build(h,10)
    assert m["status"] == "unavailable" and key in m["reason"]


def test_negative_default_margin_preserved_and_stops():
    from xborder.tech_cycle import defaults
    h,_=fixture(); h.company=replace(h.company,identity_metadata={})
    for y in h.years[-3:]: y.net_income=-20
    assert defaults(h)["base"]["marginN"]["value"] == -.2
    m=build(h,10)
    assert m["status"] == "unavailable" and "融资" in m["reason"]


def test_partial_user_override_keeps_provenance_and_recomputes_g2():
    h,_=fixture()
    h.company=replace(h.company,identity_metadata={"tech_cycle":{"base":{
        "gN":dict(value=.01,source="explicit user research assumption",basis="user_assumption")}}})
    m=build(h,10)
    assert m["status"] == "ok"
    r=m["inputs"]["base"]
    assert r["gN"]["origin"] == "user" and r["marginN"]["origin"] == "data"
    assert r["g2"]["value"] == pytest.approx((r["g1"]["value"]+.01)/2)
    assert m["inputs"]["low"]["gN"]["value"] == .05


def test_default_path_keeps_extreme_guard_and_rejects_future_filing():
    from datetime import date
    from xborder.tech_cycle import defaults
    h,_=fixture(); h.company=replace(h.company,identity_metadata={})
    h.current_price_fin=.01
    m=build(h,10)
    diagnostic = guard(project(h,"base",defaults(h)["base"]),h.current_price_fin)
    assert diagnostic["extreme"] and "极端外推" in diagnostic["message"]
    assert m["status"] == "growth_unmodelled" and not m["projections"]
    h.latest.filing_date=date(2030,1,1)
    assert "披露晚于报价日" in build(h,10)["reason"]
