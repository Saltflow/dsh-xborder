"""Audit counterexamples; synthetic data unless explicitly stated otherwise."""
import json
from copy import deepcopy
from dataclasses import replace
from datetime import date
from unittest.mock import Mock

import pytest

from xborder import share_bridge, share_live, share_source, payout_bridge
from xborder.cache import Cache
from xborder.cli import _bundle_json
from xborder.report import render_report
from xborder.share_documents import completion, link_completions, ShareEvidenceError, parse
from tests.test_share_source import IDENTITY, pages, event
from tests.test_share_bridge import bridge_bundle
from tests.test_payout_bridge import insurance_bundle, PayoutCache
from xborder.providers.eastmoney import EastmoneyProvider


@pytest.mark.parametrize('latest_missing', [False, True])
def test_latest_payout_window_never_rolls_back(latest_missing):
    b = insurance_bundle(); h = b.target
    identity=json.loads(h.source_notes['share_bridge_evidence'])
    identity['automatic']=dict(status='collected',mode='automatic')
    h.source_notes['share_bridge_evidence']=json.dumps(identity)
    for y in h.years: y.payout = None
    if latest_missing:
        y = deepcopy(h.latest); y.year=2026; y.period_end=date(2026,12,31)
        h.years.append(y); h.current_price_date=date(2027,1,2)
        proof=json.loads(h.source_notes['share_bridge_evidence'])
        proof['official'].update(observed_at='2026-12-31',published_at='2027-01-01')
        h.source_notes['share_bridge_evidence']=json.dumps(proof)
    payout_bridge.apply(h,EastmoneyProvider(PayoutCache()))
    p = _bundle_json(replace(b)); c=next(c for c in p['caveats'] if c['code']=='H01')
    assert bool(p['valuations']) is (not latest_missing)
    assert c['action'] == ('pause_valuation' if latest_missing else 'use_calculated_payout')
    if latest_missing:
        assert not h.series('payout') and not p['workbench'].get('prices')
        assert c['payout_bridge']['requested_years']==[2024,2025,2026]
        assert '未退选旧窗口' in render_report(replace(b))


def notice_text(kind='H',after=13877410100):
    # Synthetic completed placing, following the observed 01088 prose structure.
    other='A' if kind=='H' else 'H'
    return f'''China Telecom Corporation Limited (Stock Code: 00728)
COMPLETION OF PLACING OF NEW {kind} SHARES
Completion took place on 01 December 2026.
a total of 100 Placing Shares have been successfully placed.
number of total issued {kind} Shares has increased from 13877410000 {kind} Shares to {after} {kind} Shares.
number of {other} Shares remains unchanged at 77629728699 {other} Shares.
number of total issued Shares of the Company has increased from 91507138699 Shares to {after+77629728699} Shares.'''


@pytest.mark.parametrize('fault',['','wrong_class','quantity','missing','duplicate','direction'])
def test_completion_requires_event_identity_not_publication_day(fault):
    e=event();e['source_url']='https://www1.hkexnews.hk/event.pdf'
    m=parse(pages(),IDENTITY)
    if fault=='direction': e['counts']['H']['issued']-=200; e['counts']['H']['net']-=200
    text=notice_text('A' if fault=='wrong_class' else 'H',13877410101 if fault=='quantity' else 13877410100)
    if fault=='missing':text=text.replace('number of total issued H','unidentified H')
    def check():
        n=completion([text],IDENTITY)
        link_completions([n,n] if fault=='duplicate' else [n],[e],m)
        return n
    if fault:
        with pytest.raises(ShareEvidenceError) as error:check()
        assert error.value.kind=='conflict'
    else:assert check()['matched_event_url']==e['source_url']


@pytest.mark.parametrize('scope,value,ok', [('gross',91507138699,True),('net',91507138599,True),
    ('weighted_average',91507138000,True),('unknown',123,True),('gross',95167424247,False),('net',95167424247,False)])
def test_same_day_historical_basis_with_treasury(scope,value,ok):
    b=bridge_bundle();h=b.target;p=json.loads(h.source_notes['share_bridge_evidence'])
    c=parse(pages(100),IDENTITY)['counts']
    p['official'].update(counts=c,classes={k:v['net'] for k,v in c.items()},treasury_shares=100,
                         total_shares=91507138599,issued_total=91507138699)
    p['automatic']=dict(status='collected',mode='automatic')
    h.source_notes.update(share_bridge_evidence=json.dumps(p),share_live_required='true')
    y=h.latest;y.period_end=date(2026,11,30);y.shares=value
    y.sources.update(shares='official historical shares',shares_evidence=json.dumps(dict(scope=scope)))
    before=[(y.eps,y.bvps,y.shares) for y in h.years]
    assert h.valuation_shares==(91507138599 if ok else None)
    j=_bundle_json(replace(b));a=next(c for c in j['caveats'] if c['code']=='A02')
    assert bool(j['valuations']) is ok
    if scope in ('unknown','weighted_average'):
        assert a['bridge']['historical_checks'][0]['status']=='limited'
        assert '仅限制该历史校验' in a['user_text']
    assert before==[(y.eps,y.bvps,y.shares) for y in h.years]


@pytest.mark.parametrize('manual,trigger,ok',[(False,'technical',False),(True,'technical',True),
    (True,'conflict',False),(True,'new_document_failed',False)])
def test_prior_automatic_never_becomes_manual(tmp_path,monkeypatch,manual,trigger,ok):
    b=bridge_bundle();h=b.target;p=json.loads(h.source_notes['share_bridge_evidence'])
    p['automatic']=dict(status='collected',mode='automatic',quote_date='2026-12-06',official=p['official'])
    p.pop('manual_official',None);h.source_notes['share_bridge_evidence']=json.dumps(p)
    if not manual:
        empty=tmp_path/'empty.csv';empty.write_text('h_listing,receipt_json\n',encoding='utf8')
        monkeypatch.setattr(share_bridge,'RECEIPTS',empty)
    monkeypatch.setattr(share_live,'acquire',lambda *a:dict(status='rejected',trigger=trigger,reason='synthetic failure'))
    share_live.apply(h,Mock())
    assert (h.valuation_shares is not None) is ok
    a=next(c for c in _bundle_json(replace(b))['caveats'] if c['code']=='A02')
    if ok:
        assert a['bridge']['automatic']['mode']=='manual_fallback'
        assert '自动列表未取得，月末后股份变动未核实' in a['user_text']
        assert '逐类核对' not in a['bridge']['change_check']
    else:assert a['action']=='pause_valuation'


@pytest.mark.parametrize('slow', [False,True])
def test_chunk_budget_stops_before_consuming_remaining_stream(tmp_path,monkeypatch,slow):
    clock=[0];monkeypatch.setattr(share_source.time,'monotonic',lambda:clock[0])
    cache=Cache(tmp_path,force=True);f=share_source.Acquisition(cache);seen=[]
    response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=None)
    response.status_code=200;response.url='https://www1.hkexnews.hk/test'
    def chunks(*args):
        for i in range(3):
            clock[0]+=share_source.SHARE_BUDGET_SECONDS // 2 + 1 if slow else 1;seen.append(i);yield b'data'
    response.iter_content=chunks;cache.session.get=Mock(return_value=response)
    if slow:
        with pytest.raises(ShareEvidenceError) as error:f.get(response.url)
        assert error.value.kind=='technical' and seen==[0,1]
    else:assert f.get(response.url)[0]==b'datadatadata'


@pytest.mark.parametrize('slow',[False,True])
def test_pdf_budget_checked_after_each_page(tmp_path,monkeypatch,slow):
    import hashlib
    import pypdf
    clock=[0];monkeypatch.setattr(share_source.time,'monotonic',lambda:clock[0]);seen=[]
    f=share_source.Acquisition(Cache(tmp_path,force=True))
    def extract(i):
        clock[0]+=share_source.SHARE_BUDGET_SECONDS // 2 + 1 if slow else 1;seen.append(i);return pages()[i%2]
    monkeypatch.setattr(pypdf,'PdfReader',lambda *a:Mock(pages=[Mock(extract_text=lambda i=i:extract(i)) for i in range(3)]))
    monkeypatch.setattr(f,'get',lambda *a:(b'%PDF synthetic',dict(sha256=hashlib.sha256(b'%PDF synthetic').hexdigest(),retrieved_at='now')))
    parser=Mock(return_value=parse(pages(),IDENTITY))
    monkeypatch.setattr(share_source,'parse',parser)
    row=dict(url='https://www1.hkexnews.hk/test.pdf',published_at='2026-12-03T17:00:00+08:00')
    if slow:
        with pytest.raises(ShareEvidenceError) as error:f.pdf(row,IDENTITY)
        assert error.value.kind=='technical' and seen==[0,1] and parser.call_count==0
    else:
        assert f.pdf(row,IDENTITY)['counts']['H']['treasury']==0
        assert seen==[0,1,2] and parser.call_count==1


@pytest.mark.parametrize('wrong_class',[False,True])
def test_acquire_never_collects_unmatched_same_day_completion(tmp_path,monkeypatch,wrong_class):
    m=parse(pages(),IDENTITY);e=event()
    def get(self,url,params=None):
        if 'prefix.do' in url:return b'callback({"stockInfo":[{"code":"00728","stockId":1}]})',{}
        if '1823' in url:return b'{"vcalendar":[{"vevent":[{"dtstart":["20260101"]}]}]}',{}
        def row(stamp,title,path):
            return f'<tr><td class="release-time">{stamp} 17:00</td><td class="stock-short-code">00728</td><td><div class="headline">{title}</div><div class="doc-link"><a href="/{path}.pdf">{title}</a></div></td></tr>'
        return ('<table>'+row('03/12/2026','Monthly Return November 2026','month')+row('01/12/2026','Next Day Disclosure','event')+
                row('01/12/2026','Completion of placing','completion')+row('01/10/2026','Other','old')+'</table>').encode(),{}
    def pdf(self,row,identity,event=False):
        if event=='completion':p=completion([notice_text('A' if wrong_class else 'H')],identity)
        else:p=deepcopy(e if event else m)
        p.update(source_url=row['url'],published_at=row['published_at'],sha256='a'*64,retrieved_at='now')
        return p
    monkeypatch.setattr(share_source.Acquisition,'get',get);monkeypatch.setattr(share_source.Acquisition,'pdf',pdf)
    identity=dict(IDENTITY,SECUCODE='601728.SH',ORG_NAME='中国电信股份有限公司',ORG_CODE='10071374')
    r=share_source.acquire(Cache(tmp_path),identity,date(2026,12,7))
    if wrong_class:assert r['status']=='rejected' and r['trigger']=='conflict'
    else:assert r['status']=='collected' and r['official']['completions'][0]['matched_event_url'].endswith('/event.pdf')
