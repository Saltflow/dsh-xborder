"""Authorized fallback is explicit, PIT-safe and separate in statistics."""
from copy import deepcopy

import pytest
from xborder.pit import comparison, grouped_statistics, value_snapshot

from tests.test_pit import evidence as shared_evidence

evidence = shared_evidence


@pytest.mark.parametrize('profile,sector',[('coal','energy'),('bank','financial'),('nuclear','energy')])
def test_specialized_missing_inputs_use_statement_without_changing_portrait(evidence,profile,sector):
    b,root=evidence
    original=next(r for r in b['records'] if r['kind']=='industry')
    original['value'].update(profile=profile,sector=sector,subsector=profile)
    saved=deepcopy(b)
    result=value_snapshot(b,'2010-06-15',root)
    assert result['price_7'] > 0 and result['model_used']=='statement'
    assert result['model_kind']=='proxy' and profile in result['downgrade_reason']
    assert result['profile']==original['value'] and b==saved
    assert result['assumptions']['sector']=='generic'


def test_financial_proxy_missing_cfo_is_still_unavailable(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='bank',sector='financial')
    b['records'][0]['value'].pop('cfo')
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used'] is None and result['price_7'] is None
    assert 'bank' in result['downgrade_reason'] and any('cfo' in g for g in result['gaps'])


def test_complete_insurance_path_does_not_downgrade(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='insurance',sector='financial',subsector='保险')
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used']=='insurance' and result['model_kind']=='specialized'
    assert result['downgrade_reason'] is None and result['price_7'] > 0


def test_complete_bank_panel_uses_bank_model(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='bank',sector='financial',subsector='银行')
    panel=dict(profile='bank',tier2=dict(metrics=[dict(key=k,points=[dict(period='2009',value=v)])
                                                for k,v in [('net_interest_margin',.03),('provision_ratio',.02)]]))
    from xborder.bank_capital import inputs_from_row
    from tests.bank_fixtures import inputs
    panel['tier2']['operating_inputs'] = inputs(2009)
    panel['tier2']['capital_inputs'] = inputs_from_row(dict(REPORT_DATE='2009-12-31', NOTICE_DATE='2010-03-01',
        UPDATE_DATE='2010-03-01', HXYJBCZL=12, FIRST_ADEQUACY_RATIO=14, ROEJQ=15))
    b['records'].append(dict(kind='panel',source='original',known_at='2010-03-01T12:00:00+08:00',effective_date='2009-12-31',value=panel))
    result=value_snapshot(b,'2010-06-15',root)
    assert result['price_7'] > 0 and result['model_used']=='bank'
    assert result['downgrade_reason'] is None
    panel['tier2']['capital_inputs']['cet1']['value'] = None
    refused = value_snapshot(b,'2010-06-15',root)
    assert refused['price_7'] is None and refused['model_used'] == 'bank'
    assert all(a['model'] != 'statement' for a in refused['model_attempts'])


def test_model_growth_guard_does_not_trigger_fallback(evidence,monkeypatch):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='insurance',sector='financial')
    monkeypatch.setattr('xborder.pit_models.build_driver_model',lambda *a,**kw:dict(profile='insurance',status='growth_unmodelled',reason='guard'))
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used']=='insurance' and result['price_7'] is None
    assert result['downgrade_reason'] is None


def test_specialized_entry_returning_statement_cannot_hide_downgrade(evidence,monkeypatch):
    from xborder import pit_models
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='insurance',sector='financial')
    original=pit_models.build_driver_model
    def build(history,panel,*args,**kwargs):
        if panel['profile']=='insurance':
            return dict(profile='statement',status='ok')
        return original(history,panel,*args,**kwargs)
    monkeypatch.setattr(pit_models,'build_driver_model',build)
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used']=='statement' and result['model_kind']=='proxy'
    assert '不得静默' in result['downgrade_reason']


def test_specialized_valuation_failure_does_not_shop_for_another_model(evidence,monkeypatch):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='insurance',sector='financial',subsector='保险')
    monkeypatch.setattr('xborder.pit.evaluate',lambda *a,**kw:{})
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used']=='insurance' and result['price_7'] is None
    assert result['downgrade_reason'] is None


def test_after_cutoff_specialized_panel_is_not_used(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='coal',sector='energy')
    b['records'].append(dict(kind='panel',source='original',known_at='2010-06-16T00:00:00+08:00',
                             effective_date='2009-12-31',value=dict(profile='coal',tier2={'coal_reserve_inputs':{'future':True}})))
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used']=='statement' and result['snapshot']['excluded']
    assert 'coal_reserve_inputs' in result['downgrade_reason']


def test_unverified_optional_panel_does_not_poison_valid_proxy(evidence):
    b,root=evidence
    next(r for r in b['records'] if r['kind']=='industry')['value'].update(profile='coal',sector='energy')
    b['records'].append(dict(kind='panel',source='missing',known_at='2010-06-01T00:00:00+08:00',
                             effective_date='2009-12-31',value=dict(profile='coal',tier2={})))
    result=value_snapshot(b,'2010-06-15',root)
    assert result['model_used']=='statement' and '原始披露' in result['downgrade_reason']


def test_error_groups_do_not_pool_specialized_and_proxy():
    rows=[]
    for model,expected,actual in [('statement',.1,.08),('insurance',.1,.2),('statement',None,.1)]:
        v=dict(symbol='X',anchor='2000-01-01',model_used=model,implied_return=expected,currency='CNY')
        rows.append(comparison(v,dict(status='observed',cagr=actual,currency='CNY'),'7Y'))
    result=grouped_statistics(rows)
    assert set(result)=={'statement','insurance'}
    assert result['statement']['n']==1 and result['statement']['rows']==2
    assert result['statement']['mae_pp']==pytest.approx(2.)
    assert result['insurance']['bias_pp']==pytest.approx(-10.)
