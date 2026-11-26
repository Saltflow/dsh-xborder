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
