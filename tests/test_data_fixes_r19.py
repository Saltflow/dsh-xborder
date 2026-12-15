"""Recorded 2026-12-09 source responses plus labelled synthetic counterexamples."""
import gzip
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest
from xborder.providers.hk_cashflow import parse, qualify
from xborder.providers.hk_statements import Statement
from xborder.providers.eastmoney import EastmoneyProvider, HK_CASHFLOW
from xborder.providers.debt import wide_debt
from xborder.history import capital_allocation
from xborder.models import FiscalYear
from tests.test_tech_cycle import fixture


def recorded(key):
    return json.loads(gzip.decompress((Path(__file__).parent / 'fixtures/r19_cashflow.json.gz').read_bytes()))[key]


@pytest.mark.parametrize('code,cfo,capex,currency,capex_code', [
    ('00728',125069000000,73115000000,'CNY','005005'),
    ('01339',118689000000,4784000000,'CNY','005007'),
    ('00981',3194303000,8399826000,'USD','005005')])
def test_recorded_original_currency_cash(code,cfo,capex,currency,capex_code):
    s=parse(recorded(code),code,'2025-12-31',{})
    assert s['003999']==cfo and s['005005']==capex
    assert s.evidence['currency']==currency
    assert s.evidence['fields']['capex']['raw_record']['STD_ITEM_CODE']==capex_code
    assert '007008' not in s  # Absence never becomes zero.


@pytest.mark.parametrize('fault',['missing','truncated','period','identity','currency','standard','duplicate','ambiguous','positive'])
def test_cash_field_refusal(fault):
    p=recorded('00981');rows=p['result']['data'][0]['VALUE_LIST']
    row=next(r for r in rows if r['STD_ITEM_CODE']=='003999')
    if fault=='missing':p['result']['data']=[]
    if fault=='truncated':rows[:]=rows[:5]
    if fault=='period':row['STD_REPORT_DATE']='2024-12-31'
    if fault=='identity':row['SECURITY_CODE']='00728'
    if fault=='currency':row['CURRENCY_ABBR']='CNY'
    if fault=='standard':row['ACCOUNT_STANDARD']='other'
    if fault=='duplicate':rows.append(deepcopy(row))
    if fault=='ambiguous':row['ORIG_ITEM_NAME']='unknown item'
    if fault=='positive':next(r for r in rows if r['STD_ITEM_CODE']=='005005')['AMOUNT']=100
    s=parse(p,'00981','2025-12-31',{})
    assert ('005005' if fault=='positive' else '003999') not in s
    assert s.evidence['reason']


def test_income_basis_mismatch_and_buyback_mapping():
    s=parse(recorded('00981'),'00981','2025-12-31',{})
    assert not qualify(s,Statement({}, {}, [dict(ACCOUNT_STANDARD='other')]),'USD')
    p=recorded('00981');r=deepcopy(p['result']['data'][0]['VALUE_LIST'][0])
    r.update(STD_ITEM_CODE='007008',ORIG_ITEM_NAME='购回普通股份',AMOUNT=-38314000)
    p['result']['data'][0]['VALUE_LIST'].append(r)
    assert parse(p,'00981','2025-12-31',{})['007008']==38314000


def test_recorded_older_asset_payment_and_equity_repurchase():
    for y,v in [(2019,1869563000),(2020,5274686000),(2021,4120275000)]:
        assert parse(recorded('00981-'+str(y)),'00981',f'{y}-12-31',{})['005005']==v
    s=parse(recorded('00981-2022'),'00981','2022-12-31',{})
    assert s['007008']==38314000
    assert s.evidence['fields']['buybacks']['raw_record']['ORIG_ITEM_NAME']=='股权回购付款'


@pytest.mark.parametrize('payload',[None,{'success':True,'result':None},{'success':True,'result':{'data':[1],'pages':1,'count':1}}])
def test_malformed_cash_response_refuses_field(payload):
    assert not parse(payload,'00981','2025-12-31',{})


def test_non_calendar_full_financial_year_is_not_a_short_period():
    p=recorded('00981');p['result']['data'][0]['REPORT_DATE']='2025-08-31'
    for r in p['result']['data'][0]['VALUE_LIST']:r.update(STD_REPORT_DATE='2025-08-31',START_DATE='2024-09-01')
    assert parse(p,'00981','2025-08-31',{})['003999']==3194303000


def test_per_period_request_and_source_failure():
    from datetime import date
    from xborder.cache import CachedResponse, DataUnavailable
    cache=Mock();cache.get_json.return_value=CachedResponse('source','2026-12-09',200,recorded('00981'),False,'sha')
    p=EastmoneyProvider(cache);s=p._hk_statement(HK_CASHFLOW,'00981',date(2025,12,31))
    assert s['003999']==3194303000
    assert cache.get_json.call_args.kwargs['params']['filter']=='(SECUCODE="00981.HK")(REPORT_DATE=\'2025-12-31\')'
    cache.get_json.side_effect=DataUnavailable('synthetic transport failure')
    s=p._hk_statement(HK_CASHFLOW,'00981',date(2025,12,31))
    assert not s and s.evidence['status']=='source_failed'


def test_qualified_denominator_and_separate_missing_equity(monkeypatch):
    from xborder.tech_cycle import project
    h,raw=fixture();h.current_shares=None
    monkeypatch.setattr('xborder.shares.share_basis',lambda h:dict(selected_value=100))
    assert project(h,'base',raw).years[0].shares==100
    h.latest.equity=None
    with pytest.raises(ValueError,match='归母权益'):project(h,'base',raw)
    monkeypatch.setattr('xborder.shares.share_basis',lambda h:dict(selected_value=None))
    with pytest.raises(ValueError,match='A02'):project(h,'base',raw)


def test_supplement_refreshes_live_and_restore(monkeypatch):
    from xborder import tech_cash_source as src
    from xborder.models import FiscalYear
    h,_=fixture()
    for y in h.years[-3:]:y.cfo=y.capex=y.fcf=y.fcf_conversion=None
    vals={y.year:dict(cfo=dict(value=100),capex=dict(value=30)) for y in h.years[-3:]}
    monkeypatch.setattr(src,'official',lambda f,h:(vals,dict(url='synthetic'),dict(status='insufficient')))
    src.apply(h,Mock())
    for y in h.years[-3:]:
        assert y.fcf==70 and y.fcf_conversion==70/y.net_income
        assert y.to_dict()['fcf']==70
        restored=deepcopy(y);restored.__post_init__()
        assert restored.to_dict()==y.to_dict()


def test_midea_liability_reconciles_without_turning_trading_into_debt():
    row=recorded('000333-RPT_F10_FINANCE_GBALANCE')['result']['data'][0]
    s=wide_debt(row,'RPT_F10_FINANCE_GBALANCE')
    assert s['reconciliation']['complete'] and s['value'] is not None
    assert s['reconciliation']['components']['TRADE_FINLIAB_NOTFVTPL']==706439000
    assert 'TRADE_FINLIAB_NOTFVTPL' not in [x['code'] for x in s['items']]
    for fault in ['null','conflict']:
        r=deepcopy(row);r['TRADE_FINLIAB_NOTFVTPL']=None if fault=='null' else 1
        assert wide_debt(r,'RPT_F10_FINANCE_GBALANCE')['value'] is None
    r=deepcopy(row);r['TRADE_FINLIAB']=r['TRADE_FINLIAB_NOTFVTPL'];r['TOTAL_LIABILITIES']+=r['TRADE_FINLIAB']
    assert wide_debt(r,'RPT_F10_FINANCE_GBALANCE')['value'] is None


@pytest.mark.parametrize('symbol,table,cfo',[('600036.SS','BCASHFLOW',451457000000),('601319.SS','ICASHFLOW',118689000000)])
def test_actual_a_financial_template(symbol,table,cfo,monkeypatch):
    from xborder.universe import get_company
    p=EastmoneyProvider(Mock());calls=[]
    def read(name,sec):
        calls.append(name)
        try:return recorded(symbol[:6]+'-'+name)['result']['data']
        except KeyError:return []
    monkeypatch.setattr(p,'_a_report',read);monkeypatch.setattr(p,'_a_dividends',lambda c:{})
    from dataclasses import replace
    company=get_company('600036.SS')
    if table=='ICASHFLOW':
        company=replace(company,key=symbol,eastmoney='601319.SH',identity_metadata={'classification':dict(basis='recorded insurance issuer',profile='insurance')})
    years,notes=p.fetch_a(company)
    assert 'RPT_F10_FINANCE_'+table in calls and 'RPT_F10_FINANCE_GCASHFLOW' not in calls
    latest=next(y for y in years if y.year==2025)
    assert latest.cfo==cfo if cfo is not None else latest.cfo is not None
    assert latest.dps is None  # Cash profit/interest payments must not manufacture DPS.


@pytest.mark.parametrize('fault',['duplicate','identity','stale','refresh_failed'])
def test_a_cashflow_source_gate(fault,monkeypatch):
    from xborder.universe import get_company
    p=EastmoneyProvider(Mock())
    def read(name,sec):
        try:rows=recorded('600036-'+name)['result']['data']
        except KeyError:return []
        if name.endswith('BCASHFLOW'):
            if fault=='duplicate':rows.append(deepcopy(rows[0]))
            elif fault=='identity':rows[0]['SECUCODE']='601319.SH'
            else:rows[0]['_source']={fault:True}
        return rows
    monkeypatch.setattr(p,'_a_report',read);monkeypatch.setattr(p,'_a_dividends',lambda c:{})
    years,_=p.fetch_a(get_company('600036.SS'));y=next(y for y in years if y.year==2025)
    assert y.cfo is None and y.capex is None and y.fcf is None
    assert json.loads(y.sources['cashflow_evidence'])['status']=='rejected'


def test_a06_individual_coverage_retains_full_window_gate():
    h,_=fixture()
    for y in h.years:y.cfo=10;y.capex=2;y.fcf=8;y.dividends_paid=1;y.buybacks=None
    a=capital_allocation(h);c=next(c for c in a['caveats'] if c['code']=='A06')
    assert 'CFO：证据已取得 7/7' in c['user_text'] and '回购：证据已取得 0/7' in c['user_text']
    assert len(c['coverage_detail'])==5 and a['net_payout_ratio'] is None


def test_cash_receipt_live_json_report_panel_and_snapshot_agree():
    from tests.test_workbench import bundle
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    from xborder.workbench import make_snapshot, restore
    b=bundle();y=b.target.latest;y.cfo=100;y.capex=30;y.refresh_cash_derivatives()
    y.sources['cashflow_evidence']=json.dumps(parse(recorded('00981'),'00981','2025-12-31',{}).evidence)
    b.__post_init__()
    d=_bundle_json(b);c=next(c for c in d['caveats'] if c['code']=='C01')
    assert c['user_text'] in render_report(b)
    restored=restore(make_snapshot(b))
    assert restored.target.latest.to_dict()==y.to_dict()
    assert _bundle_json(restored)['target']['years'][-1]['fcf']==70
    assert c['source_detail']['evidence']['2025']['fields']['capex']['value']==8399826000


def test_payout_bridge_cash_disclosure_tracks_actual_fields():
    from tests.test_payout_bridge import insurance_bundle
    b=insurance_bundle()
    for y in b.target.years:y.cfo=100;y.capex=10;y.dividends_paid=5;y.refresh_cash_derivatives()
    b.__post_init__();c=next(c for c in b.caveats if c['code']=='H01')
    assert '已由各自独立来源取得' in c['user_text'] and '仍不可得' not in c['payout_bridge']['user_text']
    assert c['payout_bridge']['remaining_cash_fields']==[]
    assert c['action']=='use_calculated_payout'
