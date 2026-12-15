"""Captured official text plus labelled synthetic policy boundary counterexamples."""
import json
from copy import deepcopy
from datetime import date
from pathlib import Path
import pytest
from xborder.share_documents import parse, conversion, conversion_event, combine, ShareEvidenceError
from xborder.share_tolerance import compare
from xborder.share_bridge import select
from tests.test_share_bridge import bridge_bundle


def captured(name):
    return json.loads((Path(__file__).parent/'fixtures'/(name+'-r16.json')).read_text(encoding='utf8'))


def cnooc_identity():
    return dict(ORG_NAME_EN='CNOOC Limited', STR_CODEH='00883.HK', STR_CODEA='600938')


def test_real_market_labels_keep_legal_class():
    p = parse(captured('cnooc-monthly'), cnooc_identity())
    assert p['counts']['H'] == dict(issued=44539953984, treasury=0, net=44539953984)
    assert p['counts']['A']['net'] == 2990000000
    assert p['classification']['H']['legal_type'] == 'Not applicable'
    assert p['classification']['A']['legal_class'] == 'Ordinary shares'
    assert p['classification']['A']['code'] == '600938'


@pytest.mark.parametrize('fault', ['market','code','class','arithmetic','missing'])
def test_market_label_fail_closed(fault):
    p=captured('cnooc-monthly')
    if fault=='market': p[2]=p[2].replace('Shanghai Stock Exchange','Unknown Exchange')
    if fault=='code': p[2]=p[2].replace('600938','600000')
    if fault=='class': p[2]=p[2].replace('Class of shares\nOrdinary shares','Class of shares\nUnknown')
    if fault=='arithmetic': p[3]=p[3].replace('Closing balance 2,990,000,000 0','Closing balance 2,990,000,000 1')
    if fault=='missing': p=p[:2]
    with pytest.raises(ShareEvidenceError):parse(p,cnooc_identity())


def cgn_identity():
    return dict(ORG_NAME='中国广核电力股份有限公司', ORG_NAME_EN='CGN Power Co., Ltd.', STR_CODEA='003816',STR_CODEH='01816.HK')


def test_real_conversion_joins_monthly_not_residual():
    n=conversion(captured('cgn-conversion'),cgn_identity())
    assert n['issued_total']==51323580017 and n['cumulative_delta']==824968917
    counts={k:dict(issued=v,net=v,treasury=0) for k,v in [('A',39875906587),('H',11163625000)]}
    e=conversion_event(n,counts,'2026-11-30','2026-11-30')
    e['published_at']='2026-12-04'
    result,stamp=combine(dict(counts=counts,observed_at='2026-11-30'),[e],date(2026,12,8))
    assert sum(c['net'] for c in result.values())==51323580017
    assert e['delta']==284048430 and stamp=='2026-12-03'
    assert e['treasury_carried_from']=='2026-11-30'


@pytest.mark.parametrize('fault',['identity','arithmetic','date','amount'])
def test_conversion_rejects_unknown_or_internal_error(fault):
    p=captured('cgn-conversion')
    if fault=='identity':p=[s.replace('003816','003817') for s in p]
    if fault=='arithmetic':p[1]=p[1].replace('51,323,580,017','51,323,580,018')
    if fault=='date':p[1]=p[1].replace('2026 年 12 月 3 日','2026 年 15 月 3 日')
    if fault=='amount':p[1]=p[1].replace('824,968,917','未知')
    with pytest.raises(ValueError):conversion(p,cgn_identity())


@pytest.mark.parametrize('a,b,ok',[(100,103,True),(103,100,True),(100,102.999,True),(100,103.001,False),(100,104,False)])
def test_three_percent_inclusive(a,b,ok):
    assert compare(a,b,'synthetic','fixture','2026-11-30')['accepted']==ok


def test_complete_explanation_has_no_percentage_cap():
    assert compare(100,150,'synthetic','fixture','2026-11-30',True)['accepted']


def proof():
    b=bridge_bundle(); p=json.loads(b.target.source_notes['share_bridge_evidence'])
    return b,p


@pytest.mark.parametrize('kind',['A','H'])
def test_cross_source_residual_selects_larger_net(kind):
    b,p=proof();o=p['official']
    if kind=='A':p['observations'][0]['TOTAL_SHARE']+=100
    else:p['original']['value']+=100
    r=select(b.target,p)
    assert r['status']=='bridged' and r['selected_value']==o['total_shares']+100
    assert any(c['status']=='tolerated' for c in r['comparisons'])
    assert len(r['denominator_candidates'])==2


def test_internal_sum_never_uses_tolerance():
    b,p=proof();p['official']['classes']['H']+=1
    assert select(b.target,p)['status']=='rejected'


def test_historical_comparable_scope_tolerates_not_weighted_average():
    b,p=proof(); h=b.target; h.latest.period_end=date(2026,11,30)
    h.latest.sources.update(shares='direct fixture',shares_evidence=json.dumps(dict(scope='net')))
    h.latest.shares=p['official']['total_shares']+1
    assert h.valuation_shares==h.latest.shares
    h.latest.shares*=1.04
    assert h.valuation_shares is None


def test_prices_rebuild_and_flip_is_visible_in_json_report():
    from dataclasses import replace
    from xborder.config import Settings
    from xborder.valuation import evaluate
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    b,p=proof()
    p['observations'][0]['TOTAL_SHARE']*=1.02
    b.target.source_notes['share_bridge_evidence']=json.dumps(p)
    settings=Settings()
    values=evaluate(b.target,b.assumptions,settings)
    data=values['base'].share_sensitivity
    assert data['status']=='stable' and len(data['prices'])==2 and not data['failures']
    assert data['buy_range'][1]>data['buy_range'][0]
    b.target.current_price=sum(data['buy_range'])/2
    b.target.current_price_fin=b.target.current_price*b.target.fx_current
    values=evaluate(b.target,b.assumptions,settings)
    assert values['base'].share_sensitivity['status']=='sensitive'
    assert values['base'].zone=='unknown' and values['base'].distance is None
    b=replace(b,valuations=values)
    payload=_bundle_json(b)
    c=next(c for c in payload['caveats'] if c['code']=='A02')
    assert '结论对股数敏感' in c['user_text'] and '3%' in c['user_text']
    assert c['user_text'] in render_report(b)
    assert c['share_sensitivity']['base']==payload['valuations']['base']['share_sensitivity']


@pytest.mark.parametrize('channel',['A','H','history'])
@pytest.mark.parametrize('over',[False,True])
def test_three_gates_boundary_keeps_internal_arithmetic_exact(channel,over):
    b,p=proof();o=p['official'];total=o['total_shares'];gross_h=p['original']['value']
    # Explicit synthetic 100000/10000 share issuer, so exactly 3% is integer-representable.
    o.update(total_shares=100000,classes={'A':90000,'H':10000})
    p['original']['value']=10000;p['original']['raw_records'][0]['HK_SHARES']=10000
    p['observations'][0]['TOTAL_SHARE']=100000
    if channel=='A':p['observations'][0]['TOTAL_SHARE']=103001 if over else 103000
    if channel=='H':p['original']['value']=10301 if over else 10300
    b.target.source_notes['share_bridge_evidence']=json.dumps(p)
    if channel=='history':
        b.target.latest.period_end=date(2026,11,30)
        b.target.latest.sources.update(shares='direct fixture', shares_evidence=json.dumps(dict(scope='net')))
        b.target.latest.shares=103001 if over else 103000
    assert (b.target.valuation_shares is None)==over


def test_known_event_over_three_percent_prefers_latest_official():
    b,p=proof();o=p['official']
    previous=o['total_shares'];o['classes']['A']+=int(previous*.1);o['total_shares']=sum(o['classes'].values())
    o['monthly']=dict(counts={k:dict(issued=v) for k,v in [('A',previous-o['classes']['H']),('H',o['classes']['H'])]})
    o['events']=[dict(observed_at='2026-11-30')]
    r=select(b.target,p)
    assert r['status']=='bridged' and r['selected_value']==o['total_shares']
    assert all(c['status']=='explained_event' for c in r['comparisons'])


@pytest.mark.parametrize('fault',['','technical','identity','inventory'])
def test_chinese_directory_conversion_or_disclosed_technical_gap(monkeypatch,fault):
    from unittest.mock import Mock
    from xborder import share_source
    counts={k:dict(issued=v,net=v,treasury=0) for k,v in [('A',39875906587),('H',11163625000)]}
    month=dict(counts=counts,observed_at='2026-11-30',submitted_at='2026-12-01',
        published_at='2026-12-01T16:00:00+08:00',source_url='https://www1.hkexnews.hk/month.pdf',
        sha256='a'*64,pages=[3],retrieved_at='2026-12-08T00:00:00Z',parser_version='synthetic')
    def row(stamp,title,code='01816'):
        return f'<tr><td class="release-time">{stamp} 17:34</td><td class="stock-short-code">{code}</td><td><div class="headline">{title}</div><div class="doc-link"><a href="/{title}.pdf">{title}</a></div></td></tr>'
    def get(self,url,params=None):
        if 'prefix.do' in url:return b'callback({"stockInfo":[{"code":"01816","stockId":1}]})',{}
        if '1823' in url:return b'{"vcalendar":[{"vevent":[{"dtstart":["20260101"]}]}]}',{}
        zh=params['lang']=='ZH'
        if zh and fault=='technical':raise ShareEvidenceError('synthetic network failure','technical')
        title='可转债转股公告' if zh else 'Monthly Returns November 2026'
        html=row('04/12/2026',title,'00728' if zh and fault=='identity' else '01816')+row('01/11/2026','Old')
        if zh and fault=='inventory':html+=row('03/12/2026','回购股份')
        return html.encode(),{}
    def pdf(self,row,identity,event=False):
        if event=='conversion':
            return dict(conversion(captured('cgn-conversion'),identity),source_url=row['url'],published_at=row['published_at'])
        return deepcopy(month)
    monkeypatch.setattr(share_source.Acquisition,'get',get)
    monkeypatch.setattr(share_source.Acquisition,'pdf',pdf)
    identity=dict(cgn_identity(),SECUCODE='003816.SZ',ORG_CODE='synthetic')
    r=share_source.acquire(Mock(),identity,date(2026,12,8))
    if fault in {'identity','inventory'}:
        assert r['status']=='rejected'
    else:
        assert r['status']=='collected'
        assert r['official']['total_shares']==(51039531587 if fault else 51323580017)
        if fault:assert '未取得公告' in r['chinese_listing']['disclosure']
        else:assert r['official']['events'][0]['treasury_carried_from']=='2026-11-30'


def test_nuclear_consumes_verified_bridge_when_raw_current_shares_missing():
    from tests.test_nuclear_timing_guard import sample, model
    from xborder.valuation import price_for_hurdle
    b,p=proof();h,panel=sample(b.target.current_price_date)
    h.company=b.target.company;h.current_shares=None
    h.source_notes.update(b.target.source_notes)
    before=model(h,panel)['projections']['base']
    assert before.bridge['quote_bridge']['opening_shares']==h.valuation_shares
    p['observations'][0]['TOTAL_SHARE']+=1000000000
    h.source_notes['share_bridge_evidence']=json.dumps(p)
    after=model(h,panel)['projections']['base']
    assert after.bridge['quote_bridge']['opening_shares']==h.valuation_shares
    assert price_for_hurdle(after,.07)<price_for_hurdle(before,.07)
    assert [x['equity_cash_flow'] for x in before.bridge['cash_flow_schedule']]==[x['equity_cash_flow'] for x in after.bridge['cash_flow_schedule']]
