"""Coal input editing must replay the same finite-reserve valuation."""
import json
from copy import deepcopy
from datetime import date

import pytest
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.models import ReportBundle
from xborder.report import render_report
from xborder.valuation import evaluate
from xborder.workbench import calculate, prepare

from tests.test_coal_integration import build, coal_inputs
from tests.test_driver_models import assumptions


def test_coal_workbench_replays_scenario_inputs():
    target, panel, driver = build()
    values = evaluate(target, assumptions(), Settings(), driver, industry_panel=panel)
    bundle = ReportBundle(target=target, peers=[], assumptions=assumptions(), valuations=values,
        selection_notes=[], generated_at=date(2026, 11, 22), data_notes=[], risks=[],
        model_failure=[], industry=panel, driver_model=driver)
    request = json.loads(json.dumps(prepare(bundle)['recipe']))
    assert request['project_inputs']['base']['coal_reserve_inputs']['reserves_tonnes'] == 50
    result = calculate(request)
    assert result.valuations['base'].projection.terminal_mode == 'coal_finite'
    assert result.valuations['base'].hurdle_prices[0.07] == pytest.approx(values['base'].hurdle_prices[0.07])
    altered = deepcopy(request)
    altered['project_inputs']['low']['coal_reserve_inputs']['reserves_tonnes'] = 4
    altered['project_inputs']['low']['coal_reserve_inputs']['coal_tail'] = None
    changed = calculate(altered)
    assert changed.valuations['base'].hurdle_prices == result.valuations['base'].hurdle_prices
    assert changed.valuations['low'].hurdle_prices != result.valuations['low'].hurdle_prices
    assert changed.workbench['recipe']['project_inputs'] == altered['project_inputs']
    assert _bundle_json(changed)['driver_model']['projections']['base']['terminal_mode'] == 'coal_finite'
    report = render_report(changed)
    assert '可采储量' in report
    assert changed.workbench['result_id'] in report


def test_mining_distribution_proxy_reports_cash_scope_and_leaves_trading_zone_empty():
    target, panel, driver = build("dps_per_share")
    values = evaluate(target, assumptions(), Settings(), driver, industry_panel=panel)
    assert all(v.zone == "unknown" and v.distance is None for v in values.values())
    base = ReportBundle(target=target, peers=[], assumptions=assumptions(), valuations=values,
        selection_notes=[], generated_at=date(2026, 11, 22), data_notes=[], risks=[],
        model_failure=[], industry=panel, driver_model=driver)
    report = render_report(base)
    assert "**有限期股息现值**" in report and "7% 股息现值" in report
    for trading_claim in ("需下跌 ", "应减仓/卖出", "**当前价格满足7% hurdle。**", "安全边际约"):
        assert trading_claim not in report


def test_two_deposits_replay_reserves_development_cost_and_independent_terminal():
    target, industry, _ = build()
    industry["profile"] = "mineral_mining"
    first = coal_inputs("fcfe_total")
    second = deepcopy(first)
    for i, deposit in enumerate((first, second)):
        deposit.update(id=("copper", "gold")[i], unit_label=("tonnes of copper", "oz of gold")[i])
        for key in ("reserves_as_of", "basis", "currency", "noncoal_tail_value"):
            del deposit[key]
        for row in deposit["annual_plan"]:
            del row["noncoal_cash"]
    second["annual_plan"][0].update(reserve_additions_tonnes=4, development_cash=6, development_source="test plan")
    plan = {**coal_inputs("fcfe_total"), "deposits": [first, second]}
    for key in ("reserves_tonnes", "base_production_tonnes", "coal_tail"):
        del plan[key]
    plan["annual_plan"] = [{"year": r["year"], "noncoal_cash": 1.5} for r in plan["annual_plan"]]
    industry["tier2"] = {"mineral_reserve_inputs": plan}
    bundle = ReportBundle(target=target, peers=[], assumptions=assumptions(), valuations={},
        selection_notes=[], generated_at=date(2026, 11, 22), data_notes=[], risks=[],
        model_failure=[], industry=industry,
        driver_model={"profile": "mineral_mining", "status": "unavailable", "scenarios": {}})
    recipe = calculate({**prepare(bundle)["recipe"], "action": "defaults"})["recipe"]
    result = calculate(recipe)
    trace = result.workbench["traces"]["base"]
    row = trace["years"][0]["calculation"]
    assert row["total_cash"] == pytest.approx(7.5)
    assert "production_tonnes" not in row
    assert [d["closing_reserves_tonnes"] for d in row["deposits"]] == [47, 51]
    rate = .07
    pv = 7.5 / (1 + rate) + sum(13.5 / (1 + rate) ** t for t in range(2, 8))
    # Explicit window ends with 29 tonnes and 33 oz. Tail cash is 2 per unit.
    pv += 100 / (1 + rate) ** 7 + sum(cash / (1 + rate) ** t
                                       for t, cash in enumerate((40, 40, 38, 6), 8))
    assert result.workbench["prices"]["base"]["0.07"] == pytest.approx(pv / 10 / .9)
    assert "oz of gold" in render_report(result)
    assert calculate(result.workbench["recipe"]).workbench["prices"] == result.workbench["prices"]


def test_coal_workbench_missing_data_does_not_invent_a_price():
    target, panel, driver = build()
    values = evaluate(target, assumptions(), Settings(), driver, industry_panel=panel)
    bundle = ReportBundle(target=target, peers=[], assumptions=assumptions(), valuations=values,
        selection_notes=[], generated_at=date(2026, 11, 22), data_notes=[], risks=[],
        model_failure=[], industry=panel, driver_model=driver)
    request = json.loads(json.dumps(prepare(bundle)['recipe']))
    del request['project_inputs']['base']['coal_reserve_inputs']['sources']['noncoal_cash']
    with pytest.raises(ValueError, match='来源'):
        calculate(request)


def test_missing_coal_model_remains_editable_and_accepts_manual_inputs():
    target, panel, driver = build()
    panel['tier2'].pop('coal_reserve_inputs')
    bundle = ReportBundle(target=target, peers=[], assumptions=assumptions(), valuations={},
        selection_notes=[], generated_at=date(2026, 11, 22), data_notes=[], risks=[],
        model_failure=[], industry=panel,
        driver_model={'profile': 'coal', 'status': 'unavailable', 'scenarios': {}})
    workbench = prepare(bundle)
    assert '可采储量' in workbench['missing']
    assert workbench['coal_template']['base']['coal_reserve_inputs']['reserves_tonnes'] is None
    proposal = calculate({**workbench['recipe'], 'action': 'defaults'})
    assert '可采储量' in proposal['missing']
    request = deepcopy(proposal['recipe'])
    request['project_inputs'] = {s: {'coal_reserve_inputs': coal_inputs()} for s in ('low', 'base', 'high')}
    result = calculate(request)
    assert result.valuations['base'].projection.terminal_mode == 'coal_finite'
