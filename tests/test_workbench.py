"""Economic arithmetic, replay isolation and active-parameter contracts."""
import json
from copy import deepcopy
from datetime import date

import pytest
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model, dcf_path
from xborder.models import ReportBundle
from xborder.report import render_report
from xborder.valuation import derive_assumptions, evaluate
from xborder.workbench import calculate, prepare

from tests.test_valuation_consistency import _driver_case


def bundle(kind="statement", sector="consumer", financial=False):
    history, panel, assumptions, _ = _driver_case(kind, sector, financial)
    if kind in ("coal", "oil_gas"):
        history.latest.debt = 0.0
    model = build_driver_model(history, panel, assumptions, 7)
    values = evaluate(history, assumptions, Settings(), model, industry_panel=panel)
    return ReportBundle(target=history, peers=[], assumptions=assumptions,
        valuations=values, selection_notes=[], generated_at=date(2026, 11, 16),
        data_notes=[], risks=[], model_failure=[], industry=panel, driver_model=model)


def recipe(b):
    return json.loads(json.dumps(prepare(b)["recipe"]))


def test_extra_discount_rates_preserve_configured_roles_on_replay():
    result = bundle()
    settings = Settings(buy_hurdle=.06, sell_hurdle=.045, sensitivity_hurdle=.085)
    result.hurdles = settings.hurdles
    result.valuations = evaluate(result.target, result.assumptions, settings,
                                 result.driver_model, industry_panel=result.industry)
    request = recipe(result)
    request["hurdles"] = [.08]
    replay = calculate(request)
    assert replay.hurdles == {**settings.hurdles, "grid": [.045, .06, .08, .085]}
    assert replay.valuations["base"].buy_price_quote == result.valuations["base"].buy_price_quote
    assert replay.sensitivity[0]["price_quote"] == replay.valuations["base"].buy_price_quote
    assert _bundle_json(replay)["hurdles"] == replay.hurdles
    assert replay.workbench["recipe"]["hurdles"] == [.08]


def test_fixed_snapshot_replay_never_constructs_provider(monkeypatch):
    from xborder.repository import ResearchRepository
    request = recipe(bundle())
    def forbidden(*args, **kwargs):
        raise AssertionError("offline experiment attempted acquisition")
    monkeypatch.setattr(ResearchRepository, "__init__", forbidden)
    first = calculate(request)
    second = calculate(request)
    assert first.workbench == second.workbench
    assert first.workbench["recipe"]["snapshot"] == request["snapshot"]
    assert first.sensitivity[0]["price"] == first.valuations["base"].hurdle_prices[.07]
    assert first.heatmap == {}


def test_crossed_price_thresholds_preserve_both_discounted_prices():
    result = bundle()
    result.hurdles = Settings(buy_hurdle=.04, sell_hurdle=.05).hurdles
    replay = calculate(recipe(result))
    base = replay.valuations["base"]
    assert base.buy_price_quote > base.sell_price_quote > 0
    assert (base.zone, base.distance, base.distance_kind) == ("unknown", None, "overlap")
    assert any("区间重叠" in warning for warning in base.warnings)


@pytest.mark.parametrize(("kind", "sector", "fallbacks"), [
    ("statement", "consumer", {"net_margin": .08, "fcf_conversion": .75, "payout": .45}),
    ("insurance", "financial", {"roe": .09, "payout": .40}),
])
def test_missing_history_labels_model_assumptions(kind, sector, fallbacks):
    target = bundle(kind, sector, sector == "financial").target
    for period in target.years:
        for key in fallbacks:
            setattr(period, key, None)
    assumptions = derive_assumptions(target, Settings())
    for key, value in fallbacks.items():
        assert assumptions.base[key] == value
        assert "默认研究假设" in assumptions.rationale[key]


def test_manual_values_survive_sensitivity_and_exports():
    request = recipe(bundle())
    request["parameters"]["base"]["net_margin"] = .17
    request["parameters"]["base"]["revenue_growth"] = .03
    request["hurdles"] = [.06, .08, .12]
    output = calculate(request)
    base = output.valuations["base"]
    assert base.projection.years[-1].net_income / base.projection.years[-1].revenue == pytest.approx(.17)
    assert output.sensitivity[0]["price"] == base.hurdle_prices[.07]
    payload = _bundle_json(output)
    assert payload["workbench"]["prices"]["base"]["0.08"] == base.hurdle_prices_quote[.08]
    report = render_report(output)
    assert output.workbench["result_id"] in report
    assert f"| base | 8% | ¥{base.hurdle_prices_quote[.08]:,.2f} |" in report
    assert "敏感性矩阵" not in report


def test_statement_independent_cash_and_terminal_arithmetic():
    request = recipe(bundle())
    values = request["parameters"]["base"]
    values.update(net_margin=.15, revenue_growth=.04, reinvestment_roe=.2, transition_years=1)
    out = calculate(request)
    p = out.valuations["base"].projection
    previous = out.target.latest.net_income
    cash_pv = 0
    shares = out.target.current_shares
    available = values["available_cash_fin"]
    for i, row in enumerate(p.years, 1):
        investment = max(row.net_income - previous, 0) / .2
        before = row.net_income - investment
        used = min(available, max(-before, 0))
        available -= used
        raised = max(-before - used, 0)
        shares += raised / values["issue_price_fin"]
        assert row.shares == pytest.approx(shares)
        assert row.fcf == pytest.approx(max(before, 0))
        cash_pv += max(before, 0) / shares / 1.07**i
        previous = row.net_income
    next_income = previous * 1.025
    terminal_cash = next_income - (next_income - previous) / .2
    expected = cash_pv + terminal_cash / p.years[-1].shares / (.07-.025) / 1.07**7
    assert out.valuations["base"].hurdle_prices[.07] == pytest.approx(expected)
    assert dcf_path(p, .07)[0]["value"] == pytest.approx(expected)


@pytest.mark.parametrize("kind,sector,financial", [
    ("statement", "consumer", False), ("oil_gas", "energy", False),
    ("coal", "energy", False), ("bank", "financial", True),
    ("insurance", "financial", True), ("nuclear", "energy", False)])
def test_trace_reconstructs_prices_and_hurdles_do_not_change_operations(kind, sector, financial):
    request = recipe(bundle(kind, sector, financial))
    original = calculate(request)
    request["hurdles"] = [.06, .08]
    out = calculate(request)
    for scenario in ("low", "base", "high"):
        assert out.valuations[scenario].projection.years == original.valuations[scenario].projection.years
        t = out.workbench["traces"][scenario]
        for rate, price in out.valuations[scenario].hurdle_prices_quote.items():
            reconstructed = (sum(r["pv"][str(rate)] for r in t["years"]) + t["terminal_pv"][str(rate)] + t["net_cash_per_share"]) / t["fx"]
            assert reconstructed == pytest.approx(price)


def test_paths_are_consumed_and_not_silently_replaced_in_sensitivity():
    request = recipe(bundle())
    request["parameters"]["base"]["net_margin"] = [.1, .11, .12, .13, .14, .15, .16]
    out = calculate(request)
    for row, margin in zip(out.valuations["base"].projection.years, request["parameters"]["base"]["net_margin"]):
        assert row.net_income / row.revenue == pytest.approx(margin)
    assert out.sensitivity[0]["price"] == out.valuations["base"].hurdle_prices[.07]
    assert "逐年推导" in render_report(out)


def test_defaults_do_not_overwrite_recipe_and_unknown_inputs_fail():
    request = recipe(bundle())
    saved = deepcopy(request)
    proposal = calculate({**request, "action": "defaults"})
    assert request == saved
    assert proposal["defaults"] == request["parameters"]
    request["parameters"]["base"]["payout"] = .8
    with pytest.raises(ValueError, match="参数与模型不一致"):
        calculate(request)
    request = saved
    request["model_version"] = "older"
    with pytest.raises(ValueError, match="版本"):
        calculate(request)


def test_invalid_path_and_hurdle_preserve_failure():
    request = recipe(bundle())
    request["parameters"]["base"]["net_margin"] = [.1, .2]
    with pytest.raises(ValueError, match="路径"):
        calculate(request)
    request = recipe(bundle())
    request["hurdles"] = [.01]
    with pytest.raises(ValueError, match="不适用"):
        calculate(request)


def test_sensitivity_keeps_all_other_manual_assumptions():
    request = recipe(bundle())
    request["parameters"]["base"].update(net_margin=.16, revenue_growth=.03)
    out = calculate(request)
    check = deepcopy(request)
    check["parameters"]["base"]["net_margin"] -= .01
    independently_changed = calculate(check).valuations["base"].hurdle_prices[.07]
    row = next(r for r in out.sensitivity if r["driver"] == "净利率" and r["change"].startswith("-"))
    assert row["price"] == pytest.approx(independently_changed)


def test_project_dates_are_scenario_inputs_and_dilution_reconciles():
    request = recipe(bundle("nuclear", "energy", False))
    base = calculate(request)
    project = request["project_inputs"]["low"]["units"][-1]
    project["commercial_date"] = "2032-12"
    project["status"] = "construction"
    out = calculate(request)
    assert out.valuations["base"].hurdle_prices == base.valuations["base"].hurdle_prices
    assert out.valuations["low"].hurdle_prices != base.valuations["low"].hurdle_prices
    for row in out.valuations["low"].projection.bridge["cash_flow_schedule"]:
        if row["equity_raised"]:
            assert row["new_shares"] == pytest.approx(row["equity_raised"] / request["parameters"]["low"]["issue_price_fin"])


def test_missing_model_inputs_keep_manual_selection_available():
    b = bundle("oil_gas", "energy", False)
    b.industry["tier2"]["metrics"] = []
    b.driver_model = {"profile": "oil_gas", "status": "unavailable", "scenarios": {}}
    b.valuations = {}
    w = _bundle_json(b)["workbench"]
    assert w["missing"]
    assert w["prices"] == {}
    proposed = calculate({**w["recipe"], "model_id": "statement", "action": "defaults"})
    assert proposed["defaults"]["base"]["net_margin"]
    assert b.valuations == {}
