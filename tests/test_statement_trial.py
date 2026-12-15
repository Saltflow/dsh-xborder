"""Offline trial never changes the research recipe or routes dedicated models."""
from copy import deepcopy
from dataclasses import replace
from datetime import date
from math import prod

import pytest
from xborder.basket import unavailable
from xborder.cli import _bundle_json
from xborder.history import growth_summary, indexed_trajectory
from xborder.report import _attribution_driver, render_report
from xborder.workbench import calculate, make_snapshot

from scripts.statement_trial import (
    apply_interim,
    inputs,
    path,
    prepare_trial,
    run_trial,
    trial_report,
)
from tests.test_workbench import bundle, recipe


@pytest.fixture
def case():
    b = bundle()
    t = b.target
    t.ttm_revenue, t.ttm_net_income = t.latest.revenue, t.latest.net_income
    t.source_notes.update(ttm_period_end=t.latest.period_end.isoformat())
    report = {"workbench": {"recipe": recipe(b)}}
    trial, _ = prepare_trial(report)
    return report, trial


@pytest.mark.parametrize("increment", [50, 0, -20])
def test_fade_uses_amounts_and_honors_first_year(increment):
    rates, margins = path(200, .25, increment, .18)
    sales = [200 * prod(1 + x for x in rates[:i]) for i in range(1, 8)]
    assert sales[0] == pytest.approx(200 + increment)
    assert sales[2] == pytest.approx(200 + 2.5 * increment)
    assert sales[5:] == pytest.approx([200 + 3.5 * increment] * 2)
    assert margins[-2:] == [.18, .18]


def test_target_growth_valuation_and_replay(case):
    report, trial = case
    before = deepcopy(report)
    edit = {"base": {"target": 160, "margin": .12, "g": .02, "roe": .22}}
    result = run_trial(report, trial, edit)
    assert report == before and result == run_trial(report, trial, edit)
    base = result["cases"]["base"]
    rows = base["trace"]["years"]
    assert rows[-1]["revenue"] == pytest.approx(160)
    assert rows[-1]["net_income"] == pytest.approx(rows[-2]["net_income"] * 1.02)
    assert base["year8"] == pytest.approx(rows[-1]["cash_per_share"] * 1.02)
    for key, price in base["prices"].items():
        r = float(key)
        pv = sum(y["cash_per_share"] / (1+r)**i for i, y in enumerate(rows, 1))
        pv += base["year8"] / (r-.02) / (1+r)**7
        assert price == pytest.approx(pv/result["fx"])


def test_loss_and_funding_not_sorted_or_hidden(case):
    report, trial = case
    out = run_trial(report, trial, {"high": {"margin": -.1}, "base": {"target": 900}})
    assert all(v is None for v in out["cases"]["high"]["prices"].values())
    assert "亏损" in out["cases"]["high"]["reason"]
    assert out["cases"]["base"]["funding"]["new_shares"] > 0
    assert out["cases"]["low"]["prices"]["0.07"] is not None


def test_noncomparable_does_not_reuse_old_levels(case):
    _, b = case
    b.assumptions.diagnostics["history_comparable"] = False
    first = inputs(b)
    b.target.years[0].revenue *= 90
    assert inputs(b) == first and "口径变化" in first[1]


def test_gaps_and_wrong_models_fail(case):
    report, b = case
    b.target.ttm_revenue = None
    with pytest.raises(ValueError, match="滚动"):
        run_trial(report, b)
    with pytest.raises(ValueError, match="收入路径"):
        path(100, .1, -40, .2)
    with pytest.raises(ValueError, match="专用模型"):
        prepare_trial({"workbench": {"recipe": {"model_id": "bank"}}})
    with pytest.raises(ValueError, match="证券"):
        apply_interim(b.target, {"symbol":"wrong", "pair":[{}, {}, {}]})


@pytest.mark.parametrize("failed", ["low", "base", "high"])
def test_report_keeps_other_scenarios_and_explains_paths(case, failed):
    report, b = case
    edits = {"base": {"target": b.target.ttm_revenue * .95, "margin": .12}}
    edits.setdefault(failed, {})["margin"] = -.12
    result = run_trial(report, b, edits)
    text = trial_report(report, b, result)
    assert "期末亏损" in text and "手工调整" in text
    assert "本次预测实际采用值" not in text and "过渡期观察数" not in text
    assert "三档首年均假设增收" not in text
    request = dict(report["workbench"]["recipe"], snapshot=make_snapshot(b),
                   parameters={s: c["drivers"] for s, c in result["cases"].items()})
    calculated = calculate(request)
    raw = _bundle_json(calculated)
    assert "三组可定价情景" in unavailable(calculated)
    chart = raw["charts"]["valuation"]["scenarios"][failed]["values"]["0.07"]
    assert chart["quote"] is None and "期末亏损" in chart["reason"]
    for name, case_result in result["cases"].items():
        entry = raw["valuations"][name]
        assert raw["workbench"]["prices"][name] == case_result["prices"]
        if name == failed:
            assert "期末亏损" in entry["valuation_gap"] and entry["zone"] == "unknown"
            assert entry["buy_price_quote"] is entry["current_irr"] is None
            assert raw["workbench"]["traces"][name]["terminal_pv"]["0.07"] is None
        else:
            assert entry["buy_price_quote"] is not None
    p = calculated.valuations["base"].projection
    first = p.years[0]
    assert p.bridge["net_margin"] == pytest.approx(first.net_income / first.revenue)
    assert p.bridge["revenue_growth"] == pytest.approx(first.revenue / b.target.ttm_revenue - 1)
    assert "首年收入增速" in text and f"{p.bridge['net_margin']:.2%}" in text


def test_control_prices_recompute_one_assumption(case):
    report, b = case
    trial = run_trial(report, b)
    request = dict(report["workbench"]["recipe"], snapshot=make_snapshot(b),
                   parameters={s: c["drivers"] for s, c in trial["cases"].items()})
    computed = calculate(request)
    controls = {r["constant_path"]: r["price_quote"] for r in computed.sensitivity if r.get("constant_path")}
    for key, edit in [("revenue_growth", {"target": trial["start"]}),
                      ("net_margin", {"margin": trial["profit"] / trial["start"]})]:
        expected = run_trial(report, b, {"base": edit})["cases"]["base"]["prices"]["0.07"]
        assert controls[key] == pytest.approx(expected)
        assert f"{expected:.2f}" in render_report(computed)


def test_comparatives_preserve_reported_eps_and_only_apply_verified_split_once():
    h = bundle().target
    h.market.clear()
    assert "不判断" in _attribution_driver(h)
    h.company = replace(h.company, key="NVDA")
    h.source_notes["provider"] = "sec_edgar"
    h.current_price_date = date(2026, 12, 11)
    h.years = [replace(h.first, year=2020, period_end=date(2020, 1, 26), shares=2472e6, eps=1.13),
               replace(h.latest, year=2023, period_end=date(2023, 1, 29), shares=25070e6, eps=.17)]
    assert h.first.eps == 1.13
    assert indexed_trajectory(h, "eps")[-1]["index"] == pytest.approx(.17 / .113 * 100)
    assert growth_summary(h)["eps_cagr"] == h.cagr("eps")
    h.first.shares = None
    assert growth_summary(h)["eps_cagr"] is None
    h.current_price_date = date(2024, 1, 1)
    assert h.comparable(h.first, "eps") == 1.13


def test_incremental_defaults_and_archived_recipe(case):
    from xborder.sales import activate
    from xborder.workbench import default_model

    report, b = case
    old = calculate(deepcopy(report["workbench"]["recipe"])).workbench
    activate(b.target, b.industry, b.assumptions, 7)
    policy = b.industry["sales_path"]
    assert policy["status"] == "ok"
    defaults = default_model(b, "statement", 7)["scenarios"]
    expected = run_trial(report, b)["cases"]
    for name, row in defaults.items():
        assert row["drivers"] == expected[name]["drivers"]
        assert row["drivers"]["revenue_growth"][-1] == 0
    assert calculate(report["workbench"]["recipe"]).workbench == old


def test_missing_interim_discloses_original_basis(case):
    from xborder.sales import activate

    _, b = case
    b.target.ttm_revenue = b.target.ttm_net_income = None
    activate(b.target, b.industry, b.assumptions, 7)
    gap = b.industry["sales_path"]
    assert gap["status"] == "unavailable" and gap["reason"] and gap["as_of"]
    assert "保留原财务代理" in gap["message"]
    panel = {"profile": "bank"}
    activate(b.target, panel, b.assumptions, 7)
    assert "sales_path" not in panel


def test_hk_interim_uses_attributable_profit_and_rejects_conflicts():
    from types import SimpleNamespace

    from xborder.providers.sales_interim import interim

    rows = [dict(START_DATE=f"{y}-01-01", REPORT_DATE=f"{y}-06-30", SECURITY_CODE="00123",
                 CURRENCY_ABBR="CNY", NOTICE_DATE=f"{y}-08-15", OPERATE_INCOME=200,
                 HOLDER_PROFITACTUAL=30, HOLDER_PROFIT=50) for y in (2025, 2026)]
    args = (SimpleNamespace(sha256="test"), "0123.HK", "CNY", "2025-12-31", "fixture")
    assert interim(rows, *args)["pair"][0]["profit"] == 30
    assert "reason" in interim(rows + [rows[0]], *args)
    assert "reason" in interim(rows[:1], *args)


def test_sec_pair_requires_same_filing_and_period():
    from types import SimpleNamespace

    from xborder.providers.sales_interim import interim

    income = [dict(form="10-Q", start=f"{y}-01-01", end=f"{y}-09-30",
                   filed="2026-11-03", accn="A", val=9) for y in (2025, 2026)]
    sales = [dict(r, val=90) for r in income]
    facts = {"Revenues": {"units": {"USD": sales}}, "NetIncomeLoss": {"units": {"USD": income}}}
    args = (facts, SimpleNamespace(sha256="test"), "TEST", "USD", "2025-12-31", "fixture")
    assert interim(*args, sec=True)["pair"][1]["profit"] == 9
    income[0]["accn"] = "B"
    assert "reason" in interim(*args, sec=True)
