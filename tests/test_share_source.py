"""Synthetic, explicitly labelled fixtures following the HKEX November 2026 tables."""
import json
from datetime import date
from unittest.mock import Mock

import pytest

from xborder.share_documents import ShareEvidenceError, parse, combine, due_month
from xborder import share_source, share_live
from xborder.share_bridge import select
from tests.test_share_bridge import bridge_bundle

IDENTITY = dict(STR_CODEH="00728.HK", ORG_NAME_EN="China Telecom Corporation Limited")
HEADER = "Monthly Confirmation on Movements in Securities\nChina Telecom Corporation Limited\nStock code: 00728\nSubmission date: 03 December 2026\nMonthly balance of November 2026\n"
TABLE = "B. Issued shares and / or treasury shares\nNumber of issued shares (excluding treasury shares)\nNumber of treasury shares\nTotal number of issued shares\n"


def pages(treasury=0):
    # Synthetic nonzero case: same official column semantics; no real issuer holdings asserted.
    return [HEADER + "Type of shares\nClass H\n" + TABLE + f"Closing balance {13877410000-treasury} {treasury} 13877410000",
            HEADER + "Type of shares\nClass A\n" + TABLE + "Closing balance 77629728699 0 77629728699"]


def test_real_template_semantics_synthetic_nonzero_treasury():
    p = parse(pages(100), IDENTITY)
    assert p['counts']['H'] == dict(net=13877409900, treasury=100, issued=13877410000)
    assert p['counts']['A']['net'] == 77629728699
    assert p['observed_at'] == '2026-11-30'
    assert p['pages'] == [1, 2] and p['parser_version']


@pytest.mark.parametrize('fault', ['name','code','missing_a','duplicate','negative','mismatch','scanned','date','class'])
def test_table_rejections(fault):
    p = pages()
    if fault == 'name': p = [s.replace('China Telecom', 'Other Issuer') for s in p]
    if fault == 'code': p = [s.replace('00728', '01339') for s in p]
    if fault == 'missing_a': p = p[:1]
    if fault == 'duplicate': p.append(p[1])
    if fault == 'negative': p[0] = p[0].replace(' 0 13877410000',' -1 13877410000')
    if fault == 'mismatch': p[0] = p[0].replace(' 0 13877410000',' 1 13877410000')
    if fault == 'scanned': p = ['']
    if fault == 'date': p = [s.replace('03 December','03 November') for s in p]
    if fault == 'class': p[1] = p[1].replace('Class A','Class B')
    with pytest.raises(ShareEvidenceError): parse(p, IDENTITY)


def test_missing_a_code_is_not_missing_identity():
    assert parse(pages(), IDENTITY)['counts']['A']  # no A ticker in the document


def event():
    p = HEADER.replace('Monthly Confirmation on Movements in Securities','Share Capital Movement')
    p += 'Type of shares\nClass H\n' + TABLE
    p += '01 December 2026\nOpening balance\nClosing balance as at 30 November 2026\n13877410000 0 13877410000\nClosing balance 13877410100 0 13877410100'
    return dict(parse([p], IDENTITY, True), published_at='2026-12-03T17:00:00+08:00')


def test_post_month_chain_preserves_other_class_and_checks_all_three_counts():
    monthly, e = parse(pages(), IDENTITY), event()
    counts, stamp = combine(monthly, [e], date(2026,12,7))
    assert counts['H']['net'] == 13877410100 and stamp == '2026-12-01'
    assert counts['A'] == monthly['counts']['A']
    e['opening']['H']['treasury'] = 1
    with pytest.raises(ShareEvidenceError, match='无法衔接'): combine(monthly,[e],date(2026,12,7))


@pytest.mark.parametrize('fault', ['future','duplicate','before_month'])
def test_event_chain_rejects(fault):
    m,e = parse(pages(),IDENTITY), event()
    if fault == 'future': e['observed_at'] = '2026-12-08'
    if fault == 'before_month': e['observed_at'] = '2026-11-30'
    with pytest.raises(ShareEvidenceError): combine(m,[e,e] if fault == 'duplicate' else [e],date(2026,12,7))


def test_fifth_business_day_and_year_coverage():
    holidays = {date(2026,1,1),date(2026,12,2)}  # synthetic holiday delays fifth day
    assert due_month(date(2026,12,7),holidays) == (date(2026,10,31),date(2026,12,8))
    assert due_month(date(2026,12,8),holidays)[0] == date(2026,11,30)
    with pytest.raises(ShareEvidenceError): due_month(date(2027,1,4),holidays)


def test_net_current_denominator_does_not_overwrite_history():
    b = bridge_bundle(); history = b.target
    original = [(y.eps,y.bvps,y.shares) for y in history.years]
    proof = json.loads(history.source_notes['share_bridge_evidence'])
    p = parse(pages(100),IDENTITY); o=proof['official']
    o.update(counts=p['counts'],classes={k:v['net'] for k,v in p['counts'].items()},
             treasury_shares=100,total_shares=91507138599,issued_total=91507138699)
    proof['automatic'] = dict(status='collected',mode='automatic')
    history.source_notes['share_bridge_evidence'] = json.dumps(proof)
    history.source_notes['share_live_required'] = 'true'
    assert select(history,proof)['selected_value'] == 91507138599
    assert history.valuation_shares == 91507138599
    assert [(y.eps,y.bvps,y.shares) for y in history.years] == original


@pytest.mark.parametrize('fault,allowed', [('technical',True),('conflict',False),('expired',False),('identity',False),('ambiguous',False),('new_document_failed',False),('due_missing',False)])
def test_manual_fallback_limits(monkeypatch,fault,allowed):
    b=bridge_bundle(); provider=Mock()
    monkeypatch.setattr(share_live,'acquire',lambda *a:dict(status='rejected',trigger=fault,reason='synthetic failure'))
    share_live.apply(b.target,provider)
    proof=json.loads(b.target.source_notes['share_bridge_evidence'])
    assert (proof['status']=='collected') is allowed
    assert (b.target.valuation_shares is not None) is allowed
    if allowed: assert proof['automatic']['mode']=='manual_fallback'


def test_a_side_is_gated_by_same_evidence(monkeypatch):
    from dataclasses import replace
    b=bridge_bundle(); h=b.target
    h.company=replace(h.company,key='601728.SS',market='A',dual_listing='00728.HK')
    p=json.loads(h.source_notes['share_bridge_evidence'])
    p['automatic']=dict(status='rejected',reason='synthetic conflict')
    h.source_notes['share_bridge_evidence']=json.dumps(p);h.source_notes['share_live_required']='true'
    assert h.valuation_shares is None


def test_nonzero_disclosure_and_rejection_remove_old_prices():
    from dataclasses import replace
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    b=bridge_bundle();p=json.loads(b.target.source_notes['share_bridge_evidence']);o=p['official']
    c=parse(pages(100),IDENTITY)['counts']
    o.update(counts=c,classes={k:v['net'] for k,v in c.items()},treasury_shares=100,total_shares=91507138599,issued_total=91507138699)
    p['automatic']=dict(status='collected',mode='automatic')
    b.target.source_notes['share_bridge_evidence']=json.dumps(p);b.target.source_notes['share_live_required']='true'
    b=replace(b)
    j=_bundle_json(b);a=next(x for x in j['caveats'] if x['code']=='A02')
    assert '库存 100' in a['user_text'] and '历史EPS' in a['user_text']
    assert a['user_text'] in render_report(b)
    p['automatic']['status']='rejected';p['automatic']['reason']='synthetic conflict'
    b.target.source_notes['share_bridge_evidence']=json.dumps(p)
    j=_bundle_json(replace(b))
    assert not j['valuations'] and not j['workbench'].get('prices')


def test_one_request_memo_raw_hash_and_retry_limit(tmp_path):
    import requests
    from xborder.cache import Cache
    cache=Cache(tmp_path,force=True)
    response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=None)
    response.status_code=200;response.url='https://www1.hkexnews.hk/test.pdf';response.iter_content.return_value=[b'%PDF synthetic']
    cache.session.get=Mock(return_value=response)
    f=share_source.Acquisition(cache)
    assert f.get(response.url)[0]==f.get(response.url)[0]
    assert cache.session.get.call_count==1 and f.receipts[0]['sha256']
    cache=Cache(tmp_path,force=True)  # Separate report request: no in-request memo.
    cache.session.get=Mock(side_effect=requests.ConnectionError('synthetic network failure'))
    with pytest.raises(ShareEvidenceError):share_source.Acquisition(cache).get(response.url)
    assert cache.session.get.call_count==2  # Force failure never silently takes the previous raw bytes.


@pytest.mark.parametrize('fault,expected',[('', 'collected'),('due','due_missing'),('no_month','due_missing'),('new_failed','new_document_failed'),('identity','identity'),('future','expired'),('incomplete','incomplete')])
def test_directory_acquisition_and_failure_semantics(monkeypatch,fault,expected):
    import datetime
    month=parse(pages(),IDENTITY)
    month.update(source_url='https://www1.hkexnews.hk/month.pdf',sha256='a'*64,retrieved_at='2026-12-08T00:00:00+00:00',published_at='2026-12-03T12:00:00+08:00')
    if fault=='due':month['observed_at']='2026-10-31'
    if fault=='future':month['observed_at']='2026-12-31'
    def get(self,url,params=None):
        if 'prefix.do' in url:
            code='09999' if fault=='identity' else '00728'
            return ('callback('+json.dumps(dict(stockInfo=[dict(code=code,stockId=1)]))+')').encode(),{}
        if '1823' in url:return json.dumps(dict(vcalendar=[dict(vevent=[dict(dtstart=['20260101'])])])).encode(),{}
        title='Other' if fault=='no_month' else 'Monthly Returns November 2026'
        old='04/12/2026' if fault=='incomplete' else '01/10/2026'
        def row(stamp,category):return f'<tr><td class="release-time">{stamp} 12:00</td><td class="stock-short-code">00728</td><td><div class="headline">{category}</div><div class="doc-link"><a href="/month.pdf">{category}</a></div></td></tr>'
        if fault=='due':title=title.replace('November','October')
        if fault=='future':title=title.replace('November','December')
        return ('<table>'+row('03/12/2026',title)+row(old,'Other')+'</table>').encode(),{}
    def pdf(*args):
        if fault=='new_failed':raise ShareEvidenceError('synthetic HTTP failure','technical')
        return month
    monkeypatch.setattr(share_source.Acquisition,'get',get);monkeypatch.setattr(share_source.Acquisition,'pdf',pdf)
    ident=dict(IDENTITY,SECUCODE='601728.SH',ORG_NAME='中国电信股份有限公司',ORG_CODE='10071374')
    result=share_source.acquire(Mock(),ident,date(2026,12,7))
    assert (result['status'] if result['status']=='collected' else result['trigger'])==expected


def test_current_share_gate_survives_missing_annual_payout_proof():
    from tests.test_payout_bridge import insurance_bundle
    from xborder.payout_bridge import select as select_payout
    b=insurance_bundle();h=b.target
    identity=json.loads(h.source_notes['share_bridge_evidence'])
    identity=select(h,identity);identity['automatic']=dict(status='collected')
    evidence=json.loads(h.source_notes['payout_bridge'])
    evidence['status']='collected'
    for row in evidence['official']['shares_by_year'].values():row.pop('net_proofs',None)
    result=select_payout(h,evidence,identity)
    assert result['status']=='rejected' and result['older_window_fallback'] is False
    assert h.valuation_shares==44223990583


def test_dynamic_a_profile_preserves_h_pair_without_assigning_model(monkeypatch):
    from xborder.autoprovider import AutoProvisioner
    provider=AutoProvisioner(Mock())
    monkeypatch.setattr(provider,'_profile',lambda code:dict(ORG_NAME='Synthetic Issuer',ORG_NAME_EN='Synthetic Issuer',STR_CODEH='00728.HK',EM2016='通信服务'))
    monkeypatch.setattr(provider,'_industry_board',lambda *a:None)
    monkeypatch.setattr(provider,'_a_industry_rows',lambda *a:[])
    monkeypatch.setattr(provider,'_a_quotes',lambda *a:{})
    company,_=provider._provision_a('601728')
    assert company.dual_listing=='00728.HK' and company.market=='A'


def test_repository_a_entry_fetches_official_evidence_before_return(monkeypatch):
    from copy import deepcopy
    from dataclasses import replace
    from types import SimpleNamespace
    from xborder.repository import ResearchRepository
    from xborder.config import Settings
    from xborder.providers.eastmoney import EastmoneyProvider
    from tests.test_share_bridge import BridgeCache
    original=bridge_bundle().target
    original.company=replace(original.company,key='601728.SS',market='A',dual_listing='00728.HK')
    proof=json.loads(original.source_notes.pop('share_bridge_evidence'))
    repo=ResearchRepository.__new__(ResearchRepository)
    repo.settings,repo._histories=Settings(),{}
    repo.eastmoney=EastmoneyProvider(BridgeCache())
    repo._listing_quote = lambda listing: (SimpleNamespace(symbol='601728.SS',current_price=5,current_date=date(2026,12,7)), {})
    monkeypatch.setattr(repo,'_primary_fundamentals',lambda c:(deepcopy(original.years),deepcopy(original.source_notes)))
    monkeypatch.setattr(repo,'_manual_rows',lambda c:[]);monkeypatch.setattr(repo,'_market_year',lambda *a:None)
    monkeypatch.setattr(repo,'_current_fx',lambda *a:(1,'synthetic FX'))
    monkeypatch.setattr(share_live,'acquire',lambda *a:dict(status='collected',mode='automatic',official=proof['official'],reason='synthetic official evidence'))
    result=repo.load_company(original.company)
    assert result.source_notes['share_live_required']=='true'
    assert result.valuation_shares==91507138699 and repo._histories[result.company.key] is result


def test_official_share_request_keeps_one_deadline_across_reads(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import requests
    from xborder.cache import Cache

    cache = Cache(tmp_path, force=True)
    clock = Mock(return_value=0.0)
    monkeypatch.setattr(share_source, "time", SimpleNamespace(monotonic=clock))
    first = share_source.Acquisition(cache)
    assert first.deadline == share_source.SHARE_BUDGET_SECONDS == 180
    clock.return_value = 61.0
    second = share_source.Acquisition(cache)
    assert second.deadline == first.deadline
    second.check_budget()
    cache.session.get = Mock(side_effect=requests.Timeout())
    clock.return_value = first.deadline - 2
    with pytest.raises(ShareEvidenceError):
        second.get("https://www1.hkexnews.hk/test.pdf")
    assert [c.kwargs["timeout"] for c in cache.session.get.call_args_list] == [2, 2]
    clock.return_value = first.deadline
    with pytest.raises(ShareEvidenceError, match="180秒预算"):
        first.get("https://www1.hkexnews.hk/test.pdf")
    assert cache.session.get.call_count == 2


@pytest.mark.parametrize("single", [True, False])
def test_annual_report_uses_verified_issuer_listing_only(single):
    from types import SimpleNamespace

    from xborder.models import FiscalYear
    from xborder.providers.hk_statements import attach_filing_date

    annual = dict(code="01234", title="Annual Report 2025",
                  category="Financial Statements/ESG Information - [Annual Report]",
                  url="https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0428/1.pdf",
                  published_at="2026-04-28T16:34:00+08:00", listing_sha256="a" * 64)
    history = SimpleNamespace(company=SimpleNamespace(key="1234.HK"), years=[1],
                              current_price_date=date(2026, 4, 28),
                              latest=FiscalYear(2025, date(2025, 12, 31), "CNY"))

    def apply(rows):
        source = {"annual_reports": rows}
        history.source_notes = {"provider": "eastmoney_hk_statements"}
        if single:
            history.source_notes["current_shares_evidence"] = json.dumps(source)
        else:
            history.source_notes["share_bridge_evidence"] = json.dumps({"automatic": source})
        attach_filing_date(history)
        return history.latest.filing_date

    for rows in ([], [annual, annual], [dict(annual, code="01235")],
                 [dict(annual, category="Interim Report")],
                 [dict(annual, title="Annual Report 2024")],
                 [dict(annual, url="https://invalid.example/test")],
                 [dict(annual, published_at="2026-04-29T00:00:00+08:00")]):
        assert apply(rows) is None
    assert apply([annual]) == date(2026, 4, 28)
    assert json.loads(history.latest.sources["hkex_annual_report"]) == annual
    history.latest.filing_date = date(2026, 3, 20)
    assert apply([annual]) == date(2026, 3, 20)
