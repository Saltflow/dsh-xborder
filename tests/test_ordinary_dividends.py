"""Reviewed official payment-year receipts and synthetic rejection boundaries."""
import json
from copy import deepcopy
from dataclasses import replace
from datetime import date
import pytest
from xborder.providers import hk_basis as basis
from xborder.providers.hk_statements import Statement
from xborder.history import capital_allocation
from tests.test_tech_cycle import fixture


@pytest.mark.parametrize('year,millions',[(2019,8891),(2020,9262),(2021,8439),
    (2022,26537),(2023,20059),(2024,23527),(2025,25064)])
def test_telecom_paid_amounts_reconcile_official_notes_and_cashflow(year,millions):
    s=basis.ordinary_dividends(Statement({},{}),'00728',date(year,12,31),'CNY')
    r=s.evidence['ordinary_dividends']
    assert r['status']=='observed' and s['007004']==millions*1e6
    assert sum(e['amount'] for e in r['events'])==r['value']==r['crosscheck_value']
    assert all(e['status']=='paid' and e['gross'] and e['payment_year']==year for e in r['events'])
    assert r['proof']['sha256'] and r['proof']['raw_pages']
    assert '按支付年列示' in r['user_text'] and '不替代财年归属DPS/EPS' in r['user_text']


@pytest.mark.parametrize('fault',['missing','group','conflict','currency','duplicate','not_paid','unproved_zero'])
def test_ordinary_evidence_failure_never_becomes_zero_or_group_cash(monkeypatch,fault):
    r=deepcopy(basis.load('00728',date(2025,12,31),'ordinary_dividends','CNY'))
    if fault in ('missing','duplicate'):
        monkeypatch.setattr(basis,'load',lambda *a:(_ for _ in ()).throw(ValueError(fault)))
    elif fault!='currency':
        if fault=='group':r['scope']='consolidated_dividends_and_interest'
        if fault=='conflict':r['crosscheck_value']+=1
        if fault=='not_paid':r['status']='proposed'
        if fault=='unproved_zero':r.update(value=0,components=[0],crosscheck_value=0)
        monkeypatch.setattr(basis,'load',lambda *a:r)
    s=basis.ordinary_dividends(Statement({'007004':1e12},{}),'00728',date(2025,12,31),'USD' if fault=='currency' else 'CNY')
    assert '007004' not in s and s.evidence['ordinary_dividends']['value'] is None
    assert s.evidence['ordinary_dividends']['status']=='unavailable'
    assert '缺失不补零' in s.evidence['ordinary_dividends']['user_text']


def test_proven_zero_and_unverified_zero_have_distinct_coverage(monkeypatch):
    r=deepcopy(basis.load('00728',date(2025,12,31),'ordinary_dividends','CNY'))
    r.update(value=0,components=[0],crosscheck_value=0,zero_confirmed=True)
    r['proof']['raw_pages']={'1':'SYNTHETIC: ordinary shareholders received zero cash dividends this year'}
    r['proof']['pages']=[1]
    monkeypatch.setattr(basis,'load',lambda *a:r)
    s=basis.ordinary_dividends(Statement({},{}),'00728',date(2025,12,31),'CNY')
    h,_=fixture()
    for y in h.years:y.dividends_paid=None;y.buybacks=0;y.fcf=10
    h.years[0].dividends_paid=1
    h.years[1].dividends_paid=0  # No proof: must not be counted as known zero.
    h.years[2].dividends_paid=0
    h.years[2].sources['cashflow_evidence']=json.dumps(s.evidence)
    a=capital_allocation(h);c=next(c for c in a['caveats'] if c['code']=='A06')
    v=c['coverage_detail']['total_dividends']
    assert len(v['included_years'])==2 and len(v['missing_years'])==5
    assert v['confirmed_zero_years']==[h.years[2].year]
    assert v['unverified_zero_years']==[h.years[1].year]
    assert '已取得 2/7' in c['user_text'] and '未取得 5 年（不等于 0 元）' in c['user_text']
    assert '已证实零分红 1 年（需证据）' in c['user_text'] and a['net_payout_ratio'] is None


@pytest.mark.parametrize('a_entry',[False,True])
def test_a_h_history_consumes_same_receipts_without_changing_dps_payout(a_entry):
    h,_=fixture();h.company=replace(h.company,key='601728.SS' if a_entry else '00728.HK',
        dual_listing='00728.HK' if a_entry else '601728.SS',financial_currency='CNY')
    before=[(y.dps,y.payout,y.cfo,y.capex,y.fcf) for y in h.years]
    basis.apply_ordinary_history(h)
    assert [y.dividends_paid/1e6 for y in h.years]==[8891,9262,8439,26537,20059,23527,25064]
    assert before==[(y.dps,y.payout,y.cfo,y.capex,y.fcf) for y in h.years]
    first=[y.sources['cashflow_evidence'] for y in h.years]
    basis.apply_ordinary_history(h)
    assert first==[y.sources['cashflow_evidence'] for y in h.years]
    a=capital_allocation(h)
    assert a['coverage']['total_dividends']['missing_years']==[]
    assert a['net_payout_ratio'] is None  # Buyback evidence remains incomplete.


@pytest.mark.parametrize('code,year,expected',[('01088',2024,44903e6),('01088',2025,64374e6),
    ('00883',2025,60357e6),('00883',2024,None),('01816',2025,None),('01339',2025,8491e6)])
def test_other_issuers_and_unresolved_arithmetic(code,year,expected):
    s=basis.ordinary_dividends(Statement({},{}),code,date(year,12,31),'CNY')
    assert s.get('007004')==expected
    if expected is None:assert '差' in s.evidence['ordinary_dividends']['reason']


def test_json_report_and_replay_keep_three_states_and_prices():
    from tests.test_workbench import bundle,recipe
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    from xborder.workbench import calculate
    b=bundle();b.target.company=replace(b.target.company,key='00728.HK',financial_currency='CNY')
    prices=deepcopy(b.valuations)
    basis.apply_ordinary_history(b.target);b.__post_init__()
    d=_bundle_json(b);c=next(c for c in d['caveats'] if c['code']=='A06')
    assert c['user_text'] in render_report(b)
    assert '已证实零分红 0 年（需证据）' in c['user_text']
    restored=calculate(recipe(b));rd=_bundle_json(restored)
    assert [y.dividends_paid for y in restored.target.years]==[y.dividends_paid for y in b.target.years]
    assert next(c for c in rd['caveats'] if c['code']=='A06')['user_text']==c['user_text']
    assert b.valuations==prices
