"""Credit-flow arithmetic, quarterly evidence and visible refusal regressions."""
from dataclasses import replace
from datetime import date

import pytest
from xborder.bank_operating import operating_inputs, operating_context, nim_calibration
from xborder.drivers import build_driver_model
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.report import render_report
from xborder.valuation import evaluate
from tests.bank_fixtures import rows
from tests.test_workbench import bundle


def receipt_bundle(missing=None):
    b = bundle('bank', 'financial', True)
    if missing == 'semiannual':
        main, income = rows()
        for row in main:
            if row['REPORT_DATE'][5:7] in ('03','09'):
                row['NET_INTEREST_MARGIN'] = None
        b.industry['tier2']['operating_inputs'] = operating_inputs(main,income,b.target.current_price_date)
    elif missing:
        b.industry['tier2']['operating_inputs'][missing] = []
    m = build_driver_model(b.target, b.industry, b.assumptions, 7)
    return replace(b, driver_model=m, valuations=evaluate(b.target, b.assumptions, Settings(), m, industry_panel=b.industry))


def test_credit_rate_uses_beginning_year_average_and_annualizes_cumulative():
    main, income = rows()
    main[-1]['GROSSLOANS'] = 450
    main[-2]['GROSSLOANS'] = 450
    result = operating_inputs(main, income, date(2026, 4, 1))
    annual, q3 = result['credit'][-1], result['credit'][-2]
    assert annual['average_loans'] == 400
    assert annual['value'] == pytest.approx(2.8/400)
    assert q3['value'] == pytest.approx(2.1/400*4/3)
    assert q3['annualization'] == pytest.approx(4/3)
    assert q3['inputs']['loss']['source'].endswith('GINCOME')
    assert q3['inputs']['opening_loans']['as_of'] == '2024-12-31'


def test_cumulative_nim_is_not_single_quarter_and_future_is_not_backfilled():
    main, income = rows()
    result = operating_inputs(main, income, date(2026, 4, 1))
    q4 = result['nim'][-1]
    assert q4['cumulative']['value'] == .02
    assert q4['value'] == pytest.approx(.017)
    assert q4['basis'] == 'equal_weight_single_quarter_proxy'
    past = operating_inputs(main, income, date(2025, 8, 1))
    assert past['nim'][-1]['as_of'] == '2025-06-30'
    assert all(p['as_of'] <= '2025-06-30' for p in past['credit'])
    main[-2]['NET_INTEREST_MARGIN'] = None
    assert operating_inputs(main, income, date(2026,4,1))['nim'][-1]['value'] is None


def test_duplicate_period_conflicts_are_rejected():
    main, income = rows()
    with pytest.raises(ValueError, match='重复记录冲突'):
        operating_inputs(main+[main[-1]], income, date(2026,4,1))


def test_failed_historical_observation_is_not_silently_dropped_as_missing():
    b = bundle('bank','financial',True)
    main, income = rows()
    income[-5]['_source'] = {'refresh_failed': True}
    b.industry['tier2']['operating_inputs'] = operating_inputs(main,income,b.target.current_price_date)
    context = operating_context(b.target,b.industry)
    assert context['status'] == 'unavailable' and '不能当普通缺字段跳过' in context['reason']


@pytest.mark.parametrize('field,table', [('GROSSLOANS','main'), ('CREDIT_IMPAIRMENT_LOSS','income'), ('NET_INTEREST_MARGIN','main')])
def test_missing_required_current_field_refuses_not_old_values(field, table):
    b = bundle('bank', 'financial', True)
    main, income = rows()
    (main if table == 'main' else income)[-1][field] = None
    b.industry['tier2']['operating_inputs'] = operating_inputs(main, income, b.target.current_price_date)
    m = build_driver_model(b.target, b.industry, b.assumptions, 7)
    assert m['status'] == 'unavailable' and not m['scenarios']
    assert evaluate(b.target, b.assumptions, Settings(), m, industry_panel=b.industry) == {}


@pytest.mark.parametrize('fault', ['stale', 'refresh_failed', 'future', 'unknown_date'])
@pytest.mark.parametrize('series,field', [('credit','loss'), ('nim','cumulative')])
def test_saved_snapshot_cannot_bypass_evidence_gate(fault, series, field):
    b = bundle('bank','financial',True)
    point = b.industry['tier2']['operating_inputs'][series][-1]
    item = point['inputs'][field] if series == 'credit' else point[field]
    if fault in ('stale','refresh_failed'):
        item['origin'] = {fault:True}
    else:
        item['notice_date'] = '2099-01-01' if fault == 'future' else '未知'
    m = build_driver_model(b.target,b.industry,b.assumptions,7)
    assert m['status'] == 'unavailable'


def test_declining_quarter_proxy_caps_positive_growth_but_preserves_negative():
    b = bundle('bank','financial',True)
    main, income = rows()
    for row, value in zip(main[-4:], [2.3,2.2,2.1,2.0]):
        row['NET_INTEREST_MARGIN'] = value
    b.industry['tier2']['operating_inputs'] = operating_inputs(main,income,b.target.current_price_date)
    context = operating_context(b.target,b.industry)
    assert context['slope'] == pytest.approx(-.002)
    assert context['declining'] and '连续下行' in context['caveats'][1]['user_text']
    for requested, expected in [(.02,0), (-.02,-.02)]:
        m = build_driver_model(b.target,b.industry,b.assumptions,7,overrides={'asset_growth':requested})
        trace = m['projections']['base'].bridge['operating_path'][0]['capital_constraint']
        assert trace['effective_growth'] == expected and trace['before_nim_growth'] == requested


@pytest.mark.parametrize('missing', [None,'credit','nim'])
def test_receipts_are_identical_in_json_report_and_failures_clear_prices(missing):
    b = receipt_bundle(missing)
    data, report = _bundle_json(b), render_report(b)
    for code in ('B03','B04'):
        receipt = next(c for c in data['caveats'] if c['code'] == code)
        assert receipt['user_text'] in report
        assert all(receipt.get(k) for k in ('reason','source','as_of','policy','original_input'))
    assert bool(data['valuations']) is (missing is None)
    if missing:
        assert not data['workbench'].get('prices')
    if missing == 'nim':
        assert next(c for c in data['caveats'] if c['code']=='B04')['replacement_input']['consecutive_decline'] is None


@pytest.mark.parametrize('field', ['TOTALDEPOSITS','INTEREST_EXPENSE','NONPERLOAN','NON_PERFORMING_LOAN','RISK_COVERAGE','LOAN_PROVISION_RATIO'])
def test_optional_missing_field_is_visible_without_substitution(field):
    b = bundle('bank','financial',True)
    main, income = rows()
    for row in [main[-1], income[-1]]:
        row[field] = None
    data = operating_inputs(main,income,b.target.current_price_date)
    b.industry['tier2']['operating_inputs'] = data
    context = operating_context(b.target,b.industry)
    assert context['status'] == 'proxy'
    assert data['deposit_cost']['value'] is None
    text = ' '.join(c['user_text'] for c in context['caveats'])
    assert '存款成本不可得' in text and '未用不良率替代' in text
    if field in ('NONPERLOAN','NON_PERFORMING_LOAN'):
        assert ('方向不可得' if field == 'NONPERLOAN' else '同比不可得') in text


def test_semiannual_frequency_is_priced_and_disclosed_without_inventing_quarters():
    b = receipt_bundle('semiannual')
    assert b.driver_model['status'] == 'ok' and b.valuations
    context = operating_context(b.target,b.industry)
    assert context['nim_basis'] == 'semiannual' and context['declining'] is None
    assert len(context['nim_window']) >= 2
    assert all(p['value'] == p['cumulative']['value'] for p in context['nim_window'])
    receipt = next(c for c in _bundle_json(b)['caveats'] if c['code']=='B04')
    assert receipt['basis'] == 'semiannual' and 'NIM 为半年频，趋势粒度较粗' in receipt['user_text']
    assert receipt['user_text'] in render_report(b)
    assert '半年频' in b.driver_model['scenarios']['base']['calibration']['nim']
    assert b.driver_model['history']['nim']['basis'] == 'semiannual'
    assert b.driver_model['history']['nim']['count'] == len(context['nim_window'])
    assert b.driver_model['history']['nim']['median'] == b.driver_model['scenarios']['base']['drivers']['nim']


@pytest.mark.parametrize('mode', ['quarterly','semiannual','one','stale','too_old','future'])
def test_frequency_thresholds_and_temporal_exclusion(mode):
    main, income = rows()
    points = operating_inputs(main,income,date(2026,4,1))['nim']
    cutoff = date(2026,4,1)
    if mode in ('semiannual','one'):
        points = [p for p in points if p['as_of'][5:7] in ('06','12')][-2 if mode=='semiannual' else -1:]
    if mode == 'stale':
        for p in points:
            p['cumulative']['origin'] = {'stale':True}
    if mode == 'too_old':
        cutoff = date(2030,4,1)
    if mode == 'future':
        for p in points:
            p['cumulative']['notice_date'] = '2099-01-01'
    result = nim_calibration(points,cutoff)
    assert result['basis'] == {'quarterly':'quarterly_approx','semiannual':'semiannual'}.get(mode,'unavailable')
    if result['basis'] == 'unavailable':
        assert result['slope'] is None and result['consecutive_decline'] is None


@pytest.mark.parametrize('basis', ['quarterly_approx','semiannual','unavailable'])
def test_frequency_selection_never_uses_future_disclosure_or_restatement(basis):
    from copy import deepcopy
    main, income = rows()
    points = operating_inputs(main,income,date(2026,4,1))['nim'][-4:]
    if basis != 'quarterly_approx':
        points = [p for p in points if p['as_of'][5:7] in ('06','12')]
        if basis == 'unavailable':
            points = points[-1:]
    expected = nim_calibration(points,date(2026,4,1))
    future = deepcopy(points[-1])
    future.update(as_of='2026-03-31', value=.99)
    future['cumulative'].update(as_of='2026-03-31',notice_date='2026-04-28',update_date='2026-04-28',value=.99)
    actual = nim_calibration(points+[future],date(2026,4,1))
    assert actual['basis'] == expected['basis'] == basis
    assert actual['points'] == expected['points'] and actual['excluded'][-1]['issue']=='future'


def test_profit_bridge_adds_back_embedded_credit_loss_exactly_once():
    b = bundle('bank','financial',True)
    c = operating_context(b.target,b.industry)
    model = build_driver_model(b.target,b.industry,b.assumptions,7,overrides={
        'nim':c['anchor_nim']['value'], 'credit_cost':c['baseline']['value'], 'asset_growth':0})
    projection = model['projections']['base']
    assert projection.years[0].net_income == pytest.approx(b.target.latest.net_income)
    for p in projection.bridge['operating_path']:
        assert p['embedded_loss_addback'] == pytest.approx(p['scenario_credit_loss'])
        assert p['incremental_credit_loss'] == pytest.approx(0,abs=1e-12)
        assert p['net_income'] == pytest.approx(p['scaled_baseline_net_income'] +
            (p['embedded_loss_addback']-p['scenario_credit_loss'])*(1-p['tax_rate']))
