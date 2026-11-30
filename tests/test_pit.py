"""PIT version selection, no silent fallback, and prediction error accounting."""
import hashlib
from copy import deepcopy

import pytest
from xborder.pit import (
    ANNUAL_FIELDS,
    comparison,
    realized_return,
    select_snapshot,
    statistics,
    value_snapshot,
    weighted_implied,
)


@pytest.fixture
def evidence(tmp_path):
    artifact = tmp_path/'original.txt'
    artifact.write_text('Synthetic test source only', encoding='utf-8')
    source = dict(url='https://example.invalid/fixture', artifact='original.txt',
                  sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
                  basis='original_publication', published_at='2010-03-01T12:00:00+08:00')
    def record(kind, value, **extra):
        return dict(kind=kind, value=value, source='original', effective_date='2009-12-31',
                    known_at='2010-03-01T12:00:00+08:00', **extra)
    annual = [record('annual', dict(revenue=100.+10*i, net_income=10.+i, equity=100.+5*i,
                                    shares=10., cfo=15.+i, capex=3., cash=25., debt=0., dps=.3),
                     period_start=f'{y}-01-01', period_end=f'{y}-12-31', currency='CNY') for i,y in enumerate(range(2005,2010))]
    identity = dict(key='FIXTURE', name='fixture', name_en='fixture', market='A', exchange='SSE',
                    financial_currency='CNY', price_currency='CNY', fiscal_year_end='12-31', yahoo='FIXTURE')
    records = annual + [record('identity',identity), record('industry',dict(profile='generic', sector='generic', subsector='制造业',description='历史行业证据')),
                       record('price',10.,basis='unadjusted_close'), record('fx',1.,pair=['CNY','CNY']), record('shares',10.,coverage_through='2010-06-15')]
    for r in records:
        if r['kind'] in {'price','fx'}:
            r.update(effective_date='2010-06-15',known_at='2010-06-15T16:00:00+08:00')
    return dict(symbol='FIXTURE',sources={'original':source},records=records),tmp_path


def test_complete_snapshot_uses_existing_engine(evidence):
    bundle, root = evidence
    value = value_snapshot(bundle,'2010-06-15',root)
    assert value['status'] == '已测（PIT历史回放）', value['gaps']
    assert value['model'] == 'statement'
    assert value['price_7'] > 0 and value['implied_return'] is not None
    assert set(value['scenarios']) == {'low','base','high'}
    assert value['snapshot']['annual'][-1]['period_end'] == '2009-12-31'


@pytest.mark.parametrize('kind',['annual','industry','price','fx','shares'])
def test_after_anchor_revisions_cannot_change_valuation(evidence,kind):
    b, root = evidence
    before = value_snapshot(b,'2010-06-15',root)
    future = deepcopy(next(r for r in b['records'] if r['kind']==kind))
    future.update(known_at='2010-06-16T00:00:00+08:00',value={'poison':1e99})
    b['records'].append(future)
    after = value_snapshot(b,'2010-06-15',root)
    assert after['price_7'] == before['price_7']
    assert after['implied_return'] == before['implied_return']
    assert after['snapshot']['excluded'][0]['reason'] == 'after_cutoff'


def test_revision_before_anchor_wins_but_later_restatement_does_not(evidence):
    b,root=evidence
    revision=deepcopy(b['records'][0])
    revision['known_at']='2010-04-01T12:00:00+08:00'
    revision['value']['revenue']=101.
    b['records'].append(revision)
    assert select_snapshot(b,'2010-06-15',root)['annual'][0]['value']['revenue']==101.
    b['sources']['original']['basis']='current_restated_series'
    assert value_snapshot(b,'2010-06-15',root)['price_7'] is None


@pytest.mark.parametrize('field',ANNUAL_FIELDS)
def test_missing_critical_field_stops_before_model(evidence,field,monkeypatch):
    b,root=evidence
    b['records'][2]['value'].pop(field)
    monkeypatch.setattr('xborder.pit_models.derive_assumptions',lambda *a: pytest.fail('model must not run'))
    value=value_snapshot(b,'2010-06-15',root)
    assert value['price_7'] is None and any(field in x for x in value['gaps'])


def test_five_years_requires_complete_consecutive_periods(evidence):
    b,root=evidence
    b['records'][1]['period_start']='2006-07-01'
    assert any('完整日历财年' in x for x in select_snapshot(b,'2010-06-15',root)['gaps'])
    b['records'].pop(1)
    assert any('只有4' in x for x in select_snapshot(b,'2010-06-15',root)['gaps'])


def test_old_five_year_summary_cannot_pass_a_later_anchor(evidence):
    b,root=evidence
    assert any('最新财年' in g for g in select_snapshot(b,'2020-02-17',root)['gaps'])


def test_original_source_hash_and_release_time_are_mandatory(evidence):
    b,root=evidence
    b['sources']['original']['published_at']='2010-07-01T00:00:00+08:00'
    assert value_snapshot(b,'2010-06-15',root)['price_7'] is None
    b['sources']['original']['published_at']='2010-03-01T12:00:00+08:00'
    (root/'original.txt').write_text('tampered')
    assert any('SHA-256' in x for x in value_snapshot(b,'2010-06-15',root)['gaps'])


def test_coal_missing_reserve_plan_explicitly_downgrades(evidence):
    b,root=evidence
    row=next(r for r in b['records'] if r['kind']=='industry')
    row['value'].update(profile='coal',sector='energy',subsector='煤炭')
    value=value_snapshot(b,'2010-06-15',root)
    assert value['price_7'] > 0 and value['model_used']=='statement'
    assert 'coal_reserve_inputs' in value['downgrade_reason']
    assert value['profile']['subsector']=='煤炭'


def test_same_timestamp_conflict_and_missing_timezone_fail(evidence):
    b,root=evidence
    conflict=deepcopy(b['records'][0])
    conflict['value']['revenue']=999.
    b['records'].append(conflict)
    assert any('冲突' in g for g in select_snapshot(b,'2010-06-15',root)['gaps'])
    b['records'][0]['known_at']='2010-03-01'
    assert any('时区' in g for g in select_snapshot(b,'2010-06-15',root)['gaps'])


def test_errors_are_percentage_points_with_ties_and_missing_excluded():
    rows=[comparison(dict(symbol='x',anchor='2000-01-01',implied_return=x,currency='HKD'),
                     dict(status='conditional',cagr=y,currency='HKD'),'7Y') for x,y in [(0.10,0.07),(0.08,0.10),(None,0.2)]]
    stats=statistics(rows)
    assert stats['n']==2 and stats['mae_pp']==pytest.approx(2.5)
    assert stats['bias_pp']==pytest.approx(.5) and stats['hit_3pp']==1 and stats['spearman']==pytest.approx(-1)
    assert statistics([])['mae_pp'] is None
    assert statistics([rows[0],rows[0]])['spearman'] is None


def test_currency_mismatch_and_partial_portfolio_do_not_generate_error():
    v=dict(symbol='A',anchor='2020-02-17',implied_return=.1,currency='HKD')
    assert comparison(v,dict(status='observed',cagr=.2,currency='CNY'),'7Y')['error_pp'] is None
    assert weighted_implied([v],{'A':.5,'B':.5},v['anchor'])['implied_return'] is None
    assert weighted_implied([v],{'A':1.},v['anchor'])['implied_return']==.1


def test_realized_horizon_must_mature_and_never_use_future_endpoint(evidence):
    b,root=evidence
    source={**b['sources']['original'],'basis':'vendor_dividend_split_adjusted'}
    series=dict(source=source,currency='HKD',levels={'2010-06-15':100.,'2017-06-15':200.,'2026-11-27':400.})
    value=realized_return(series,'2010-06-15','2017-06-15',root)
    assert value['end']=='2017-06-15' and .10<value['cagr']<.11
    assert realized_return(series,'2020-02-17','2034-02-17',root)['cagr'] is None


def test_tech_cycle_missing_depreciation_is_not_zero_or_silent(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value']['subsector']='软件'
    value=value_snapshot(b,'2010-06-15',root)
    assert value['price_7'] > 0 and value['model_used']=='statement'
    assert '折旧摊销' in value['downgrade_reason']


def test_stale_share_count_does_not_pass_as_anchor_capital(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='shares').pop('coverage_through')
    assert any('股本变动' in g for g in value_snapshot(b,'2010-06-15',root)['gaps'])


def test_valuation_path_never_loads_current_repository_or_industry(evidence,monkeypatch):
    b,root=evidence
    def forbidden(*a,**kw):
        pytest.fail('current data must not enter a PIT valuation')
    monkeypatch.setattr('xborder.repository.ResearchRepository.__init__',forbidden)
    monkeypatch.setattr('xborder.industry.build_industry_panel',forbidden)
    monkeypatch.setattr('xborder.events.load_events',forbidden)
    assert value_snapshot(b,'2010-06-15',root)['price_7'] > 0


def test_report_runs_reproducibly_with_explicit_rolling_anchors(evidence):
    from xborder.pit_report import run, write
    b,root=evidence
    b['anchors']=['2010-06-15','2011-06-15']
    request=dict(observed_through='2026-11-27',securities=[b])
    result=run(request,root)
    assert len(result['comparisons'])==6
    assert result['valuations'][0]['price_7'] > 0
    assert result['valuations'][1]['price_7'] is None
    write(result,request,root/'output')
    output=(root/'output/pit_results.json').read_bytes()
    write(run(request,root),request,root/'output')
    assert (root/'output/pit_results.json').read_bytes()==output
