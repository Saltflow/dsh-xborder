"""Identity gates independent of incorporation; synthetic SMIC-shaped inputs."""
import json
from dataclasses import replace
from unittest.mock import Mock
import pytest
from xborder.cache import CachedResponse,DataUnavailable
from xborder.providers.eastmoney import EastmoneyProvider,HK_PROFILE,A_MAIN
from tests.test_hk_shares import hk_bundle
from tests.test_share_bridge import BridgeCache,bridge_bundle
from xborder.shares import share_basis
from xborder.cli import _bundle_json


class CaymanCache(BridgeCache):
    def get_json(self,url,params,**kw):
        r=super().get_json(url,params,**kw)
        if params['reportName']==HK_PROFILE:r.payload['result']['data'][0]['REG_PLACE']='Cayman Islands'
        return r


def test_cayman_pair_cannot_use_h_shares_even_without_alias(monkeypatch):
    b=bridge_bundle();b.target.company=replace(b.target.company,dual_listing=None)
    p=EastmoneyProvider(CaymanCache())
    notes=p._hk_share_notes(b.target.company,'00728')
    b.target.source_notes=notes;b.target.current_shares=None
    b=replace(b)
    assert b.target.valuation_shares==91507138699
    raw=json.loads(notes['current_shares_evidence'])
    assert raw['status']=='scope_unverified' and raw['ah_identity']['a_listing']=='601728.SH'
    assert raw['raw_records'][0]['REG_PLACE']=='Cayman Islands'
    assert '机构代码' in next(c for c in b.caveats if c['code']=='A02')['user_text']
    from xborder import share_live
    monkeypatch.setattr(share_live,'acquire',lambda *a:dict(status='rejected',trigger='conflict',reason='synthetic official failure'))
    share_live.apply(b.target,p);b=replace(b)
    assert b.target.valuation_shares is None and not _bundle_json(b)['valuations']


@pytest.mark.parametrize('fault',['transport','malformed','stale','ambiguous','missing_rows','missing_success','incomplete','known_pair_empty'])
def test_failed_query_is_not_a_negative_pairing(fault):
    from tests.test_hk_shares import ProfileCache
    p=EastmoneyProvider(ProfileCache());original=p.cache.get_json
    def get(url,params,**kw):
        if params['reportName']!= 'RPT_F10_BASIC_ORGINFO':return original(url,params,**kw)
        if fault=='transport':raise DataUnavailable('synthetic identity outage')
        payload={'success':False,'code':9201,'message':'返回数据为空','result':None}
        if fault=='malformed':payload={'success':False,'message':'server failure','result':None}
        if fault=='missing_rows':payload={'success':True,'result':{}}
        if fault=='missing_success':payload={'result':{'data':[]}}
        if fault=='incomplete':payload={'success':True,'result':{'data':[],'count':1,'pages':1}}
        if fault=='ambiguous':payload={'success':True,'result':{'data':[{},{}]}}
        return CachedResponse(url,'2026-12-09',200,payload,False,'synthetic',stale=fault=='stale')
    p.cache.get_json=get
    b=hk_bundle()
    if fault=='known_pair_empty':b.target.company=replace(b.target.company,dual_listing='600000.SH')
    b.target.source_notes=p._hk_share_notes(b.target.company,'09999');b.target.current_shares=None
    b=replace(b)
    assert not b.valuations and b.target.valuation_shares is None
    assert next(c for c in b.caveats if c['code']=='A02')['action']=='pause_valuation'


@pytest.mark.parametrize('place',['partial','scope',''])
def test_no_pair_uses_h_shares_without_claiming_absence(place):
    b=hk_bundle(place);assert b.target.valuation_shares==3201266506
    c=next(c for c in b.caveats if c['code']=='A02')
    assert '未找到 A 股配对' in c['user_text'] and '不等于没有 A 股' in c['user_text']
    assert c['share_basis']['current']['evidence']['ah_identity']['identity_status']=='not_found'


def test_old_unverified_h_snapshot_cannot_reuse_incorrect_price():
    b=hk_bundle();raw=json.loads(b.target.source_notes['current_shares_evidence'])
    raw.pop('ah_identity');b.target.source_notes['current_shares_evidence']=json.dumps(raw)
    b=replace(b)
    assert not b.valuations and b.target.valuation_shares is None
    assert '请刷新' in share_basis(b.target)['reason']


def test_captured_smic_list_includes_old_dec_abbreviation_without_displacing_november():
    import gzip
    from pathlib import Path
    from bs4 import BeautifulSoup
    from xborder.share_source import month_label
    from xborder.share_documents import ShareEvidenceError
    raw=gzip.decompress((Path(__file__).parent/'fixtures/hkex_00981_monthly_listing.html.gz').read_bytes())
    titles=[a.get_text(' ',strip=True) for a in BeautifulSoup(raw,'lxml').select('.doc-link a[href]') if 'Monthly Return' in a.get_text()]
    months=[month_label(t) for t in titles]
    assert max(months)=='2026-11' and '2025-12' in months
    assert any('31 Dec 2025' in t for t in titles)
    with pytest.raises(ShareEvidenceError):month_label('Monthly Return without observation month')


@pytest.mark.parametrize('fault',['','market','a_code','treasury_arithmetic','nonzero_preference','missing_preference_table'])
def test_real_smic_monthly_market_mapping_and_zero_preference_gates(fault):
    from pathlib import Path
    from xborder.share_documents import parse,ShareEvidenceError
    d=json.loads((Path(__file__).parent/'fixtures/smic_monthly_identity.json').read_text(encoding='utf8'))
    pages=d['pages']
    if fault=='market':pages[5]=pages[5].replace('Shanghai Stock Exchange','Unknown Exchange')
    if fault=='a_code':pages[5]=pages[5].replace('688981','688982')
    if fault=='treasury_arithmetic':pages[6]=pages[6].replace('Closing balance 2,547,775,982 0 2,547,775,982','Closing balance 2,547,775,982 1 2,547,775,982')
    if fault=='nonzero_preference':pages[9]=pages[9].replace('Closing balance 0 0 0','Closing balance 100 0 100')
    if fault=='missing_preference_table':pages[9]=''
    if fault:
        with pytest.raises(ShareEvidenceError):parse(pages,d['identity'])
    else:
        r=parse(pages,d['identity'])
        assert sum(v['net'] for v in r['counts'].values())==8562476876
        assert r['classification']['A']['legal_type']=='Not applicable'
        assert r['excluded_classes'][0]['status']=='zero_issued_verified'
