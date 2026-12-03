"""R01/R02/R04/R06: presentation follows the same cash path without mutation."""
from copy import deepcopy
from dataclasses import replace

import pytest

from xborder.cli import _bundle_json
from xborder.report import _terminal_cross_check, _terminal_metrics, _conclusion_limits, render_report
from xborder.workbench import calculate, trace
from tests.test_workbench import bundle


@pytest.mark.parametrize('basis,mode', [('fcfe', 'perpetual'), ('dps', 'perpetual'), ('fcff', 'perpetual'), ('fcfe', 'tech_cycle')])
def test_terminal_basis_timing_and_render_do_not_mutate_values(basis, mode):
    b = bundle()
    p = b.valuations['base'].projection
    p.cash_flow_basis, p.terminal_mode = basis, mode
    # A fractional horizon must not be replaced with the display window.
    p.bridge['annual_path'][-1]['discount_years'] = 6.5
    if mode == 'tech_cycle':
        p.bridge['terminal_year'] = {'fcfe': 10, 'closing_shares': p.years[-1].shares}
    before = deepcopy(b.valuations)
    table, note = _terminal_cross_check(b)
    metrics = _terminal_metrics(b)
    expected = trace(p, b.hurdles['grid'], b.target.fx_current)['terminal_pv']['0.07']
    assert metrics['pv'] == expected
    assert metrics['end'] / 1.07**6.5 == expected
    assert metrics['share'] == expected / b.valuations['base'].hurdle_prices[.07]
    assert basis.upper() in table
    assert '6.5 期' in table and '折现率 7%' in table
    assert '期末终值 | 折回今日现值 | 占总现值比例' in table
    assert '净债务数据不足' not in table + note
    assert ('技术周期' in note) == (mode == 'tech_cycle')
    if basis == 'fcfe':
        assert 'DPS' not in table + note
    render_report(b)
    assert b.valuations == before


@pytest.mark.parametrize('share,high', [(.85, False), (.85001, True), (.9394, True)])
def test_conclusion_shows_terminal_dependence_and_proxy_up_front(share, high):
    b = bundle()
    pv = _terminal_metrics(b)['pv']
    b.valuations['base'].hurdle_prices[.07] = pv / share
    text = _conclusion_limits(b)
    assert ('高度依赖终值' in text) == high
    assert f"模型：{b.driver_model['profile_label']}（代理，非专用）" in text
    assert text.count(b.driver_model['profile_label']) == 1
    report = render_report(b)
    assert text in report[:report.index('## 0')]


def test_missing_terminal_is_unknown_not_zero():
    b = bundle()
    b.valuations['base'].projection.perpetual_growth = .07
    assert _terminal_metrics(b) is None
    assert '终值贡献不可核验' in _terminal_cross_check(b)[1]
    assert '终值占比不可核验' in _conclusion_limits(b)


def test_bank_tax_receipt_report_json_and_refusal():
    b = bundle('bank', 'financial', True)
    original = deepcopy(b.valuations)
    c = next(c for c in b.caveats if c['code'] == 'R04')
    assert c['replacement_input'] == [.25] and c['original_input'] is None
    assert '按 25% 税率假设估算' in c['user_text']
    assert '三情景预测期间' in c['user_text'] and '不是外部事实' in c['user_text']
    assert c['source'] and c['as_of'] and c['reason'] and c['input_path']
    payload = _bundle_json(b)
    report = render_report(b)
    assert c in payload['caveats']
    assert c['user_text'] in report[:report.index('**三情景盈利链**')].split('###')[-1]
    assert payload['workbench']['traces']['base']['years'][0]['calculation']['tax_rate'] == .25
    replay = calculate(payload['workbench']['recipe'])
    assert c == next(c for c in replay.caveats if c['code'] == 'R04')
    assert c['user_text'] in render_report(replay)
    assert b.valuations == original
    b.target.latest.cash = None  # Financial models do not require industrial cash.
    assert next(c for c in replace(b).caveats if c['code'] == 'R04')['status'] == 'assumed'
    b.target.current_shares = None
    for y in b.target.years:
        y.shares = None
    refused = replace(b)
    assert not refused.valuations
    assert not any(c['code'] == 'R04' for c in refused.caveats)
    assert not _bundle_json(refused)['valuations']
    assert '已停止估值' in render_report(refused)


def test_tax_missing_trace_does_not_invent_a_rate_and_nonbank_is_not_labelled():
    assert not any(c['code'] == 'R04' for c in bundle().caveats)
    b = bundle('bank', 'financial', True)
    b.valuations['base'].projection.bridge['operating_path'][0].pop('tax_rate')
    c = next(c for c in replace(b).caveats if c['code'] == 'R04')
    assert c['replacement_input'] is None and c['status'] == 'unverified'
    assert '不可核验' in c['user_text']
