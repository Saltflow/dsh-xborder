"""Final-object disclosure, including stale pre-supplement receipts; synthetic data."""
import json
from unittest.mock import Mock
import pytest
from tests.test_tech_usability import proxy_bundle
from xborder import tech_cash_source as source
from xborder.tech_usability import cash_state
from xborder.cli import _bundle_json
from xborder.report import render_report
from xborder.workbench import prepare,calculate


def state_bundle(state):
    b=proxy_bundle();h=b.target
    # Simulate already-rendered proxy text and an obsolete acquisition-time receipt.
    h.source_notes['tech_cash_supplement']=json.dumps(dict(fills=[],remaining={},requested={},rounds=[]))
    h.source_notes['hk_statement_evidence']=json.dumps([dict(period_end=h.latest.period_end.isoformat(),template='004',
        missing=['cfo','capex','dividends_paid'],statements=[])])
    proof=json.loads(h.source_notes['tech_cash_supplement'])
    for y in h.years:
        y.cfo=y.capex=None
        if state=='complete' or state=='partial' and y.year<h.latest.year:y.cfo=100;y.capex=30
        if state=='partial' and y.year==h.latest.year:y.cfo=100
        y.refresh_cash_derivatives()
        y.sources['cashflow_evidence']=json.dumps(dict(status='missing',fields={
            'cfo':dict(status='missing',reason='acquisition-time gap'),
            'capex':dict(status='missing',reason='acquisition-time gap')}))
        for f in ('cfo','capex'):
            if getattr(y,f) is not None:proof['fills'].append(dict(year=y.year,field=f,value=getattr(y,f),origin='official_statement'))
    proof['remaining']={'2025':['cfo','capex']} if state=='complete' else {}  # Intentionally wrong.
    h.source_notes['tech_cash_supplement']=json.dumps(proof)
    b.driver_model['usability']['attempts']=[dict(route='tech_cycle',reason='synthetic funding gap',status='unavailable')]
    b.__post_init__()
    return b


@pytest.mark.parametrize('state',['complete','missing','partial'])
def test_final_state_json_report_and_restore_agree(state):
    b=state_bundle(state);d=_bundle_json(b);cs={c['code']:c for c in d['caveats']}
    t=cs['T01'];final=t['source_detail']['final_cash_state']
    assert final['status']==state and '原表补数未取得合格数值' not in t['user_text']
    assert t['user_text'] in render_report(b)
    count=7 if state=='complete' else 6 if state=='partial' else 0
    assert f'Capex：证据已取得 {count}/7' in cs['A06']['user_text']
    assert cs['C01']['source_detail']['evidence']['2025']['final_fields']['capex']['value']==b.target.latest.capex
    assert ('capex' in cs['H01']['missing_fields'])==(state!='complete')
    if state=='complete':
        assert '已按官方原表补齐' in t['user_text'] and not final['missing']
    else:
        assert '尚未补齐' in t['user_text'] and '已齐' not in t['user_text']
        assert 'capex' in final['missing']['2025']
    replay=calculate(prepare(b)['recipe'])
    assert next(c for c in replay.caveats if c['code']=='T01')['user_text']==t['user_text']
    assert next(c for c in replay.caveats if c['code']=='A06')['user_text']==cs['A06']['user_text']


@pytest.mark.parametrize('state',['complete','partial','missing'])
def test_actual_supplement_success_partial_failure_refresh(monkeypatch,state):
    b=state_bundle('missing');h=b.target
    rows={y.year:{k:dict(value=100 if k=='cfo' else 30,origin='official_statement') for k in ('cfo','capex')}
          for y in h.years[-3:]}
    if state=='partial':rows[h.latest.year].pop('capex')
    def official(*args):
        if state=='missing':raise ValueError('synthetic source failure')
        return rows,dict(url='synthetic official',pages=[1],sha256='synthetic'),dict(status='insufficient')
    monkeypatch.setattr(source,'official',official)
    monkeypatch.setattr(source.Fetch,'get',lambda *a:(b'{"result":{"data":[]}}',{}))
    source.apply(h,Mock());b.__post_init__()
    final=next(c for c in b.caveats if c['code']=='T01')['source_detail']['final_cash_state']
    assert final['status']==state
    assert ('capex' in next(c for c in b.caveats if c['code']=='H01')['missing_fields'])==(state!='complete')


def test_empty_fills_existing_values_and_official_confirmation(monkeypatch):
    b=state_bundle('complete');h=b.target
    values={y.year:{k:dict(value=getattr(y,k),origin='official_statement') for k in ('cfo','capex')} for y in h.years[-3:]}
    monkeypatch.setattr(source,'official',lambda *a:(values,dict(url='synthetic official'),dict(status='insufficient')))
    source.apply(h,Mock());proof=json.loads(h.source_notes['tech_cash_supplement']);assert proof['fills']==[]
    b.__post_init__();s=cash_state(h)
    assert s['status']=='complete' and len(s['official_verified_fields'])==6
    assert '逐值核对一致' in s['user_text'] and '未取得' not in s['user_text']
    assert '补齐' not in s['user_text']  # Existing data were checked, not filled again.


def test_missing_fiscal_year_is_not_hidden_by_last_three_rows():
    b=state_bundle('complete');b.target.years=[y for y in b.target.years if y.year!=2024]
    assert cash_state(b.target)['missing']['2024']==['cfo','capex']
