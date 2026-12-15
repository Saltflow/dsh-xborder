"""A02/A03/A05/A06: observations, refusal, exports and stale snapshots."""
from dataclasses import replace

import pytest

from xborder.caveats import input_caveats
from xborder.cashflow import resolve_cash_flow
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.history import capital_allocation, peer_metrics
from xborder.models import SHARE_ANOMALY_MARKER
from xborder.report import render_report
from xborder.valuation import _safe_shares, _share_change, derive_assumptions, evaluate
from xborder.workbench import calculate, prepare, make_snapshot
from tests.test_workbench import bundle


def exported(b, code):
    payload = _bundle_json(b)
    rows = [c for c in payload['caveats'] if c['code'] == code]
    assert rows
    report = render_report(b)
    for c in rows:
        assert c['user_text'] in report
        assert c['source'] and c['as_of'] and c['reason']
    return payload


def test_period_shares_are_dated_and_never_written_as_current():
    b = bundle()
    h = b.target
    h.current_shares = None
    h.latest.sources['shares'] = 'manual:reported period-end shares'
    assert _safe_shares(h) == h.latest.shares
    b = replace(b)
    p = exported(b, 'A02')
    assert p['target']['current_shares'] is None
    c = next(c for c in p['caveats'] if c['code'] == 'A02')
    assert h.latest.period_end.isoformat() in c['user_text']
    assert '未核实至报价日' in c['user_text']


@pytest.mark.parametrize('mode', ['missing', 'flagged'])
def test_missing_shares_clears_old_prices_and_replay(mode):
    b = bundle()
    assert b.valuations
    request = prepare(b)['recipe']
    h = b.target
    h.current_shares = None
    for y in h.years:
        if mode == 'missing':
            y.shares = None
        else:
            y.flags.append(SHARE_ANOMALY_MARKER)
    b = replace(b)
    p = exported(b, 'A02')
    assert not p['valuations'] and p['central'] is None
    assert h.market_cap_fin is None
    assert peer_metrics(h)['current_pe'] is None
    assert peer_metrics(h)['current_pb'] is None
    with pytest.raises(ValueError):
        _safe_shares(h)
    request['snapshot'] = make_snapshot(b)
    result = calculate(request)
    assert not result.valuations and result.valuation_basis == 'unavailable'


def test_cash_missing_is_not_zero_and_financial_dps_is_exempt():
    b = bundle()
    h = b.target
    h.latest.debt, h.latest.cash = 10, None
    with pytest.raises(ValueError, match='缺少现金'):
        resolve_cash_flow(h, 'coal')
    assert evaluate(h, b.assumptions, Settings(), b.driver_model) == {}
    p = exported(replace(b), 'A03')
    assert not p['valuations'] and p['central'] is None
    assert resolve_cash_flow(h, 'bank')[:2] == ('dps', None)
    h.latest.cash = 0
    assert resolve_cash_flow(h, 'coal')[1] == 10
    assert not any(c['code'] == 'A03' for c in input_caveats(h))


def test_explicit_cash_assumption_is_disclosed_in_exports():
    from xborder.drivers import build_driver_model
    b = bundle()
    b.target.latest.cash = None
    model = build_driver_model(b.target, {'profile': 'statement'}, b.assumptions, 7,
                               overrides={'available_cash_fin': 0})
    values = evaluate(b.target, b.assumptions, Settings(), model)
    assert values
    p = exported(replace(b, driver_model=model, valuations=values), 'A03')
    c = next(c for c in p['caveats'] if c['code'] == 'A03')
    assert c['status'] == 'assumed' and c['replacement_input'] == 0
    assert b.target.latest.cash is None


def test_share_observation_unknown_and_policy_are_separate():
    b = bundle()
    h = b.target
    for y in h.years:
        y.flags.append(SHARE_ANOMALY_MARKER)
    assert _share_change(h) is None
    a = derive_assumptions(h, Settings())
    assert a.fixed['buyback'] is None
    assert a.diagnostics['share_change_observed'] is None
    p = exported(replace(b, assumptions=a), 'A05')
    c = next(c for c in p['caveats'] if c['code'] == 'A05')
    assert c['replacement_input'] == 0 and c['status'] == 'assumed'
    for y in h.years:
        y.flags.clear()
        y.shares = 100
    assert _share_change(h) == 0
    assert not any(c['code'] == 'A05' for c in derive_assumptions(h, Settings()).diagnostics['caveats'])


def test_partial_sum_zero_and_all_missing_have_distinct_receipts():
    b = bundle()
    h = b.target
    for y in h.years:
        y.cfo = 0
        y.buybacks = None
    h.first.cfo = 10
    h.latest.cfo = None
    result = capital_allocation(h)
    assert result['total_cfo'] == 10 and result['total_buybacks'] is None
    coverage = result['coverage']['total_cfo']
    assert coverage['missing_years'] == [h.latest.year]
    assert coverage['coverage'] == (len(h.years) - 1) / len(h.years)
    assert result['net_payout_ratio'] is None
    h.first.cfo = 0
    assert capital_allocation(h)['total_cfo'] == 0
    exported(replace(b), 'A06')
    removed = h.years.pop(1)
    assert removed.year in capital_allocation(h)['coverage']['total_cfo']['missing_years']


def test_complete_coverage_is_silent_and_partial_metrics_merge():
    b = bundle()
    for y in b.target.years:
        y.cfo, y.capex, y.fcf, y.dividends_paid, y.buybacks = 20, 5, 15, 2, 0
    assert capital_allocation(b.target)['caveats'] == []
    assert not any(c['code'] == 'A06' for c in _bundle_json(replace(b))['caveats'])
    b.target.first.capex = None
    b.target.first.fcf = None
    b.target.latest.buybacks = None
    result = capital_allocation(b.target)
    assert len(result['caveats']) == 1
    c = result['caveats'][0]
    assert set(c['affected']) == {'total_capex', 'total_fcf', 'total_buybacks', 'net_payout_ratio'}
    assert c['missing_years'] == [b.target.first.year, b.target.latest.year]
    assert c['coverage'] == (len(b.target.years)-2)/len(b.target.years)
    assert c['replacement_input']['net_payout_ratio'] is None
    assert c['coverage_detail']['total_buybacks']['missing_years'] == [b.target.latest.year]
    assert 'CFO：证据已取得 7/7' in c['user_text'] and 'Capex：证据已取得 6/7' in c['user_text'] and c['severity'] == 'warning'
    p = exported(replace(b), 'A06')
    assert len([c for c in p['caveats'] if c['code'] == 'A06']) == 1


def test_structured_sources_stay_out_of_display_source():
    b = bundle()
    notes = dict(main_url='https://example.test/financials', ttm={'components': ['technical']*200})
    b.target.source_notes = notes
    b.target.current_shares = None
    b.target.latest.sources = notes
    b.target.latest.cash = None
    b.target.latest.buybacks = None
    p = _bundle_json(replace(b))
    for c in p['caveats']:
        assert isinstance(c['source'], str) and len(c['source']) <= 120
        if c['code'] in ('A02', 'A03', 'A06'):
            assert c['source'] == notes['main_url']
            assert c['source_detail'] == notes
    from xborder.caveats import banner
    assert 'components' not in banner(p['caveats'])
