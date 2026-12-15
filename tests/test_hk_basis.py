"""Official PICC receipt and explicitly synthetic boundary tests."""
import json
from copy import deepcopy
from datetime import date
from unittest.mock import Mock
import pytest
from xborder.providers import hk_basis as basis
from xborder.providers.hk_statements import Statement, caveat
from xborder.providers.eastmoney import EastmoneyProvider, HK_INCOME, HK_BALANCE
from tests.test_data_fixes_r19 import recorded
from xborder.providers.hk_cashflow import parse
from tests.test_workbench import bundle


def statements(standard='大陆会计准则'):
    income=Statement({'002003999':570717000000,'002014002':46207000000,'002027002':1.04},
        dict(status='ok',accounting_standards=['国际会计准则'],currency='CNY'))
    balance=Statement({'002009999':308991000000},dict(status='ok',accounting_standards=[standard],currency='CNY'))
    return income,balance


def test_unchanged_standard_and_official_conservative_pair():
    i,b=statements('国际会计准则')
    assert basis.reconcile(i,b,'01339',date(2025,12,31),'CNY') is b
    i,b=statements();fixed=basis.reconcile(i,b,'01339',date(2025,12,31),'CNY')
    e=fixed.evidence['basis_pairing']
    assert fixed['002009999']==309183000000 and b['002009999']==308991000000
    assert e['status']=='reconciled' and e['selected']['standard']=='IFRS'
    assert e['selected']['net_income']/e['selected']['equity'] < 46207000000/308991000000
    assert e['alternatives']['CAS']['net_income']==46646000000
    assert e['proof']['pages']==[28,185] and '不声称三表全部统一' in e['user_text']


@pytest.mark.parametrize('fault',['missing','amount','currency','duplicate','proof'])
def test_unreconciled_pair_is_not_usable(monkeypatch,fault):
    i,b=statements();code='99999' if fault=='missing' else '01339';currency='USD' if fault=='currency' else 'CNY'
    if fault=='amount':b['002009999']=1
    if fault in ('duplicate','proof'):
        monkeypatch.setattr(basis,'load',lambda *a:(_ for _ in ()).throw(ValueError(fault)))
    fixed=basis.reconcile(i,b,code,date(2025,12,31),currency)
    assert fixed['002009999'] is None
    assert fixed.evidence['basis_pairing']['status']=='rejected'
    assert '不混用准则' in fixed.evidence['basis_pairing']['user_text']


def test_ordinary_payment_not_group_payment_or_accrual_dps():
    s=parse(recorded('01339'),'01339','2025-12-31',{})
    assert s['007004']==13301000000
    s=basis.ordinary_dividends(s,'01339',date(2025,12,31),'CNY')
    e=s.evidence['ordinary_dividends']
    assert s['007004']==8491000000 and e['original_group_payment']==13301000000
    assert e['components']==[3317000000,5174000000] and e['basis']=='payment_year'
    assert '不替代财年归属DPS/EPS' in e['user_text']


@pytest.mark.parametrize('name,expected',[('支付的股息',None),('分配股利、利润或偿付利息支付的现金',None),
    ('支付普通股股息',13301000000),('普通股及少数股东股息',None)])
def test_group_or_missing_is_never_an_ordinary_substitute(name,expected):
    s=parse(recorded('01339'),'01339','2025-12-31',{})
    s.evidence['fields']['dividends_paid']['raw_record']['ORIG_ITEM_NAME']=name
    s=basis.ordinary_dividends(s,'99999',date(2025,12,31),'CNY')
    assert s.get('007004')==expected
    assert s.evidence['ordinary_dividends']['status']==('observed' if expected else 'unavailable')


def test_provider_consumes_pair_and_ordinary_cash(monkeypatch):
    from xborder.universe import get_company
    p=EastmoneyProvider(Mock());i,b=statements()
    def read(table,code,period):
        if table==HK_INCOME:return deepcopy(i)
        if table==HK_BALANCE:return deepcopy(b)
        return parse(recorded('01339'),'01339','2025-12-31',{})
    monkeypatch.setattr(p,'_hk_statement',read)
    rows,notes=p._fetch_hk_financial_from_statements(get_company('01339.HK'),'01339')
    y=rows[-1]
    assert y.equity==309183000000 and y.roe==46207000000/309183000000
    assert y.bvps==y.equity/y.shares and y.dividends_paid==8491000000
    assert y.dps is None and y.payout is None
    h=bundle().target;h.years=rows;h.source_notes['hk_statement_evidence']=notes['hk_statement_evidence']
    c=caveat(h)[0]
    assert c['accounting_pairings'][-1]['status']=='reconciled'
    assert '待用户' not in c['user_text'] and 'IFRS归母利润' in c['user_text']


def disclosure_bundle(missing_proof=False):
    from tests.test_payout_bridge import insurance_bundle
    b=insurance_bundle();y=b.target.latest;i,bal=statements()
    bal=basis.reconcile(i,bal,'99999' if missing_proof else '01339',y.period_end,'CNY')
    cash=basis.ordinary_dividends(parse(recorded('01339'),'01339','2025-12-31',{}),'01339',y.period_end,'CNY')
    y.equity=bal['002009999'];y.net_income=i['002014002'];y.roe=y.net_income/y.equity if y.equity else None
    y.bvps=y.equity/y.shares if y.equity else None;y.dividends_paid=cash.get('007004')
    y.sources['cashflow_evidence']=json.dumps(cash.evidence,ensure_ascii=False)
    evidence=dict(period_end=y.period_end.isoformat(),template='002',missing=[],statements=[i.evidence,bal.evidence,cash.evidence])
    b.target.source_notes['hk_statement_evidence']=json.dumps([evidence],ensure_ascii=False)
    b.__post_init__()
    return b


@pytest.mark.parametrize('missing_proof',[False,True])
def test_final_report_json_and_rejection(missing_proof):
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    b=disclosure_bundle(missing_proof);d=_bundle_json(b);cs={c['code']:c for c in d['caveats']}
    assert bool(d['valuations']) != missing_proof
    for k in ['H01','A06','C01']:assert cs[k]['user_text'] in render_report(b)
    assert ('pause_valuation'==cs['H01']['action'])==missing_proof
    assert cs['H01']['accounting_pairings'][0]['status']==('rejected' if missing_proof else 'reconciled')
    assert cs['C01']['source_detail']['evidence']['2025']['ordinary_dividends']['value']==8491000000
    assert '普通股现金分红' in cs['A06']['user_text']
