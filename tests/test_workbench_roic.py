"""ROIC comparison is a replayable, sourced alternative, not the headline."""
import pytest
from xborder.report import render_report
from xborder.workbench import calculate

from tests.test_workbench import bundle, recipe


def inputs():
    historical = dict(revenue=1000, operating_profit=160, operating_tax=40,
                      opening_invested_capital=500, closing_invested_capital=700)
    valuation = dict(revenue=1000, nopat=120, invested_capital=700,
        revenue_growth=[0.03] * 7, nopat_growth=[0.03] * 7,
        incremental_roic=[0.2] * 7, terminal_growth=0.02,
        terminal_roic=0.2, net_debt=100, shares=10,
        scenario_source='test scenario, explicit assumptions',
        input_sources={key: 'test input' for key in ('revenue', 'nopat', 'invested_capital', 'net_debt', 'shares')})
    return dict(currency='CNY', historical=historical,
                historical_sources={key: 'test input' for key in historical},
                valuation=valuation)


def test_roic_replay_separate_from_headline_and_fx():
    research = bundle()
    research.target.fx_current = 0.8
    request = recipe(research)
    original = calculate(request)
    request['roic_inputs'] = inputs()
    result = calculate(request)
    comparison = result.workbench['roic_comparison']
    assert comparison['historical']['roic'] == pytest.approx(0.2)
    assert comparison['historical']['nopat_margin'] == pytest.approx(0.12)
    assert comparison['historical']['invested_capital_turnover'] == pytest.approx(1000/600)
    value = comparison['valuation']['0.07']
    assert value['status'] == 'ok'
    assert value['equity_value_per_share_quote'] == pytest.approx(value['equity_value_per_share']/0.8)
    assert result.valuations['base'].hurdle_prices == original.valuations['base'].hurdle_prices
    assert 'ROIC 经营资本拆解' in render_report(result)
    assert result.workbench['recipe']['roic_inputs'] == request['roic_inputs']


def test_roic_rejects_missing_sources_wrong_currency_and_missing_fields():
    request = recipe(bundle())
    request['roic_inputs'] = inputs()
    request['roic_inputs']['currency'] = 'HKD'
    with pytest.raises(ValueError, match='币种'):
        calculate(request)
    request['roic_inputs'] = inputs()
    request['roic_inputs']['historical_sources']['operating_tax'] = ''
    with pytest.raises(ValueError, match='来源'):
        calculate(request)
    request['roic_inputs'] = inputs()
    request['roic_inputs']['valuation']['nopat'] = None
    result = calculate(request)
    assert result.workbench['roic_comparison']['valuation']['0.07']['status'] == 'unavailable'


def test_model_switch_drops_other_models_inputs_before_preview():
    nuclear = recipe(bundle('nuclear', 'energy', False))
    nuclear.update(action='defaults', roic_inputs=inputs(), project_inputs={
        s: {'coal_reserve_inputs': {}} for s in ('low', 'base', 'high')})
    preview = calculate(nuclear)
    assert preview['recipe']['roic_inputs'] is None
    for scenario in ('low', 'base', 'high'):
        assert 'units' in preview['recipe']['project_inputs'][scenario]
        assert 'coal_reserve_inputs' not in preview['recipe']['project_inputs'][scenario]

    statement = recipe(bundle())
    statement.update(action='defaults', model_id='coal', roic_inputs=inputs(),
                     project_inputs={'base': {'units': [], 'transaction': {}}})
    preview = calculate(statement)
    assert preview['recipe']['roic_inputs'] is None
    assert preview['recipe']['project_inputs'] == {}
    assert preview['missing']
