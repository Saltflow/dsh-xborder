"""Explicit synthetic missing-data cases, plus saved live acceptance elsewhere."""
import json
from copy import deepcopy
from dataclasses import replace
from datetime import date
import pytest
from tests.test_workbench import bundle
from xborder.usability import POLICY, hard_reasons
from xborder.cli import _bundle_json
from xborder.report import render_report
from xborder.workbench import calculate


def failed():
    b=bundle();b.availability_policy=POLICY;b.valuations={}
    b.driver_model=dict(profile='tech_cycle',status='unavailable',reason='synthetic: insufficient funded capex')
    return b


def prices(b):
    return {s:(v.buy_price_quote,v.sell_price_quote,v.implied_discount_rate) for s,v in b.valuations.items()}


@pytest.mark.parametrize('remaining',['all','revenue','net_income','equity','negative'])
def test_failed_model_and_partial_core_price_without_filling_history(remaining):
    b=failed()
    if remaining!='all':
        for y in b.target.years:
            for k in ('revenue','net_income','equity'):
                if k!=remaining:setattr(y,k,None)
            if remaining=='negative':y.net_income=-1
    raw=deepcopy(b.target.to_dict());b.__post_init__()
    assert len(b.valuations)==3 and b.quality['grade']=='C'  # Fixture lacks CFO/capex/payout too.
    assert b.target.to_dict()==raw
    assert all(v.buy_price_quote>=0 for v in b.valuations.values())
    if remaining=='negative':assert all(v.buy_price_quote==0 for v in b.valuations.values())
    assert not any(c['action']=='pause_valuation' for c in b.caveats)
    d=_bundle_json(b);text=render_report(b)
    assert next(c['user_text'] for c in d['caveats'] if c['code']=='D02') in text
    assert next(c['user_text'] for c in d['caveats'] if c['code']=='Q01') in text
    assert '展开缺项、降级与来源证据' in text
    detail=next(c for c in b.caveats if c['code']=='D02')['source_detail']
    from html import unescape
    assert detail['display_text'] in unescape(text)
    old=prices(b);b.__post_init__()
    assert prices(b)==old and next(c for c in b.caveats if c['code']=='D02')['source_detail']==detail
    r=calculate(d['workbench']['recipe'])
    assert prices(r)==prices(b) and r.quality==b.quality


@pytest.mark.parametrize('fault,category',[('price','price'),('shares','shares_identity'),
    ('core','core_financials'),('currency','currency_period'),('future','currency_period')])
def test_only_four_hard_conditions_clear_old_prices(fault,category):
    b=bundle();b.availability_policy=POLICY
    if fault=='price':b.target.current_price=None
    if fault=='shares':
        b.target.current_shares=None
        for y in b.target.years:y.shares=y.eps=y.bvps=None
    if fault=='core':
        for y in b.target.years:y.revenue=y.net_income=y.equity=None
    if fault=='currency':b.target.company=replace(b.target.company,financial_currency='UNKNOWN')
    if fault=='future':
        for y in b.target.years:y.filing_date=date(2100,1,1)
    b.__post_init__()
    assert not b.valuations and b.quality['status']=='stopped'
    assert category in {r['category'] for r in b.quality['hard_conditions']}
    assert any(c['code']=='U01' and c['action']=='pause_valuation' for c in b.caveats)
    assert _bundle_json(b)['quality']['status']=='stopped'
    assert '已暂停估价' in render_report(b)


@pytest.mark.parametrize('missing',['cash','debt','payout','cfo','capex','one_year'])
def test_secondary_missing_never_becomes_hard_refusal(missing):
    b=failed()
    if missing=='one_year':b.target.years=b.target.years[-1:]
    else:
        for y in b.target.years:setattr(y,missing,None)
    b.__post_init__()
    assert len(b.valuations)==3 and not hard_reasons(b.target)
    if missing!='one_year':assert all(getattr(y,missing) is None for y in b.target.years)


def test_same_period_fallback_and_no_silent_latest_replacement():
    b=failed()
    for k in ('revenue','net_income','equity'):setattr(b.target.latest,k,None)
    b.__post_init__()
    d=next(c for c in b.caveats if c['code']=='D02')
    assert 'FY2024' in d['user_text'] and d['source_detail']['anchor']['year']==2024
    assert b.target.latest.net_income is None


def test_normal_and_existing_proxy_keep_exact_prices():
    for kind in ['statement','coal']:
        b=bundle(kind,'energy' if kind=='coal' else 'consumer');old=prices(b)
        b.availability_policy=POLICY;b.__post_init__()
        assert prices(b)==old
        assert b.quality['grade']==('C' if kind=='statement' else 'A')
        b.__post_init__()
        assert prices(b)==old and len([c for c in b.caveats if c['code']=='Q01'])==1


def test_identity_query_failure_remains_hard(monkeypatch):
    from xborder import shares
    b=failed()
    original=shares.share_basis
    monkeypatch.setattr(shares,'share_basis',lambda h:{**original(h),'selected_value':None,
        'reason':'synthetic identity query failed'})
    b.__post_init__()
    assert not b.valuations and b.quality['hard_conditions'][0]['category']=='shares_identity'


def test_proxy_with_complete_core_and_secondary_is_grade_b():
    b=failed()
    for y in b.target.years:y.cfo,y.capex,y.payout=10.,2.,.3  # Explicit synthetic observations.
    b.__post_init__()
    assert b.quality['grade']=='B' and not b.quality['missing_core_fields']


def test_tech_hard_refusal_exports_without_implied_growth():
    b=failed();b.target.current_price=None;b.__post_init__()
    assert _bundle_json(b)['quality']['hard_conditions'][0]['category']=='price'
    assert '已暂停估价' in render_report(b)


def test_policy_is_in_replay_version_manifest():
    from xborder.model_versions import STOCK_MODULES
    assert 'usability' in STOCK_MODULES


def test_proxy_failure_reaches_finite_existing_formula(monkeypatch):
    from xborder import drivers
    b=failed()
    monkeypatch.setattr(drivers,'build_driver_model',lambda *a,**k:dict(profile='statement',status='unavailable',reason='synthetic proxy failure'))
    b.__post_init__()
    assert b.quality['grade']=='C' and len(b.valuations)==3
    assert all(v.projection.terminal_mode=='finite_explicit_zero' for v in b.valuations.values())
    assert 'synthetic proxy failure' in next(c for c in b.caveats if c['code']=='D02')['source_detail']['attempts']
