"""Captured official pages and explicitly synthetic route/funding counterexamples."""
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
import pytest
from xborder import tech_cash_source as source
from xborder import tech_cycle
from xborder.tech_usability import choose
from xborder.config import Settings
from xborder.valuation import derive_assumptions, price_for_hurdle
from tests.test_tech_cycle import fixture


def original():
    return {int(k):v for k,v in json.loads((Path(__file__).parent/'fixtures/smic_cash_original.json').read_text(encoding='utf8')).items()}


def test_real_pdf_year_columns_units_and_capex_scope():
    values,pages=source.parse_pages(original(),'SEMICONDUCTOR MANUFACTURING INTERNATIONAL CORPORATION','USD')
    assert pages==[18,110,111]
    assert [values[y]['cfo']['value'] for y in [2023,2024,2025]]==[3358294000,3175555000,3194303000]
    assert [values[y]['capex']['value'] for y in [2023,2024,2025]]==[7630407000,7664215000,8399826000]


@pytest.mark.parametrize('fault',['currency','identity','columns','restated','conflict','scanned'])
def test_pdf_rejects_ambiguity_without_cny_grafting(fault):
    pages=original();name='SEMICONDUCTOR MANUFACTURING INTERNATIONAL CORPORATION';currency='USD'
    if fault=='currency':currency='CNY'
    if fault=='identity':name='OTHER ISSUER'
    if fault=='columns':pages[110]=pages[110].replace('Notes 2025 2024','Notes 2024 2025')
    if fault=='restated':pages[110]+=' restated'
    if fault=='conflict':pages[18]=pages[18].replace('3,194,303','3,194,304')
    if fault=='scanned':pages={1:''}
    with pytest.raises(ValueError):source.parse_pages(pages,name,currency)


def sample():
    h,_=fixture();h.company=replace(h.company,identity_metadata={},financial_currency='USD',key='0981.HK')
    for y in h.years[-3:]:y.cfo=y.revenue*.5;y.capex=y.revenue*.05
    h.current_price=h.current_price_fin=price_for_hurdle(tech_cycle.project(h,'base',tech_cycle.defaults(h)['base']),.07)
    proof=dict(requested={},fills=[],remaining={},funding_review=dict(status='insufficient',reason='synthetic unverified funding'))
    h.source_notes['tech_cash_supplement']=json.dumps(proof)
    return h


def routed(h):
    a=derive_assumptions(h,Settings());m=tech_cycle.build(h,10)
    return choose(h,dict(profile='generic'),a,7,None,m)


def test_three_years_original_model_and_visible_receipt():
    m=routed(sample());assert m['status']=='ok' and m['profile']=='tech_cycle'
    assert m['usability']['route']=='tech_cycle' and m['caveats'][-1]['code']=='T01'


def test_two_year_window_excludes_only_missing_oldest_and_keeps_latest():
    h=sample();h.years[-3].cfo=None
    m=routed(h);assert m['status']=='ok' and m['profile']=='tech_cycle'
    assert m['calibration_window']['status']=='short_window'
    assert m['calibration_window']['years']==[2024,2025]
    assert '排除FY2023' in m['caveats'][-1]['user_text']
    h.latest.cfo=None
    m=routed(h);assert m['profile']=='statement'
    assert '财务代理（原科技周期模型不可用）'==m['profile_label']


def test_funding_insufficient_uses_named_proxy_without_all_cash():
    h=sample()
    for y in h.years[-3:]:y.capex=y.revenue*2
    m=routed(h);assert m['status']=='ok' and m['profile']=='statement'
    assert m['usability']['route']=='statement_proxy'
    assert '不动用现有现金' in m['caveats'][-1]['user_text']
    assert all(s['drivers']['available_cash_fin']==0 for s in m['scenarios'].values())
    assert len(m['usability']['attempts'])==2


@pytest.mark.parametrize('currency,code,expected',[('USD','00981',True),('CNY','00981',False),('USD','00982',False)])
def test_ratio_cfo_is_calculated_never_capex(currency,code,expected):
    h=sample();y=h.latest
    rows=[dict(SECURITY_CODE=code,REPORT_DATE=y.period_end.isoformat(),REPORT_TYPE=f'{y.year}/FY',CURRENCY_ABBR=currency,
        NOTICE_DATE='2026-01-01',OPERATE_INCOME=y.revenue,OCF_SALES=20)]
    v=source.indicator_values(rows,h)
    assert bool(v)==expected
    if v:
        assert v[y.year]['cfo']['value']==y.revenue*.2 and 'capex' not in v[y.year]
        assert v[y.year]['cfo']['origin']=='calculated_indicator'


def test_pdf_failure_falls_to_indicator_without_zero_capex(monkeypatch):
    h=sample();h.latest.cfo=h.latest.capex=None
    monkeypatch.setattr(source,'official',Mock(side_effect=ValueError('synthetic PDF parse failure')))
    monkeypatch.setattr(source.Fetch,'get',lambda *a:(b'{"result":{"data":[]}}',{}))
    source.apply(h,Mock())
    proof=json.loads(h.source_notes['tech_cash_supplement'])
    assert len(proof['rounds'])==3 and h.latest.capex is None
    assert 'PDF parse failure' in proof['rounds'][0]['reason']
    assert routed(h)['profile']=='statement'


def test_request_budget_retry_and_deadline(tmp_path,monkeypatch):
    import requests
    from xborder.cache import Cache
    cache=Cache(tmp_path,force=True);cache.session.get=Mock(side_effect=requests.ConnectionError('synthetic'))
    f=source.Fetch(cache)
    with pytest.raises(ValueError):f.get('https://example.test')
    assert f.count==2 and len(f.receipts)==2
    f.count=12
    with pytest.raises(ValueError,match='12'):f.get('https://example.test')
    assert cache.session.get.call_count==2
    f.deadline=0
    with pytest.raises(ValueError,match='300'):f.get('https://example.test')


def test_official_fills_only_missing_preserves_original_fields(monkeypatch):
    h=sample();h.years[-3].cfo=None;original_capex=h.years[-3].capex
    values,pages=source.parse_pages(original(),'SEMICONDUCTOR MANUFACTURING INTERNATIONAL CORPORATION','USD')
    monkeypatch.setattr(source,'official',lambda *a:(values,dict(url='synthetic receipt for captured official pages',pages=pages),dict(status='insufficient')))
    source.apply(h,Mock())
    assert h.years[-3].cfo==3358294000 and h.years[-3].capex==original_capex
    proof=json.loads(h.source_notes['tech_cash_supplement'])
    assert len(proof['rounds'])==1 and len(proof['fills'])==1
    assert proof['fills'][0]['origin']=='official_summary_crosschecked'


def proxy_bundle():
    from datetime import date
    from xborder.models import ReportBundle
    from xborder.drivers import build_driver_model
    from xborder.valuation import evaluate
    h=sample();h.latest.cfo=None;panel=dict(profile='generic')
    assumptions=derive_assumptions(h,Settings())
    model=build_driver_model(h,panel,assumptions,7)
    values=evaluate(h,assumptions,Settings(),model,industry_panel=panel)
    return ReportBundle(target=h,peers=[],assumptions=assumptions,valuations=values,
        selection_notes=[],generated_at=date(2026,12,9),data_notes=[],risks=[],model_failure=[],industry=panel,driver_model=model)


def test_proxy_json_report_replay_and_sensitivity_keep_disclosure(monkeypatch):
    from xborder.workbench import prepare,calculate
    from xborder.report import render_report
    from xborder.cli import _bundle_json
    b=proxy_bundle();assert b.valuations and b.industry['profile']=='statement'
    monkeypatch.setattr(source.Fetch,'get',lambda *a:pytest.fail('offline replay acquired new sources'))
    replay=calculate(prepare(b)['recipe'])
    assert replay.valuations['base'].buy_price_quote==b.valuations['base'].buy_price_quote
    assert replay.sensitivity
    c=next(c for c in replay.caveats if c['code']=='T01')
    assert c['user_text'] in render_report(replay)
    assert _bundle_json(replay)['driver_model']['profile_label']=='财务代理（原科技周期模型不可用）'
    assert _bundle_json(replay)['driver_model']['usability']['route']=='statement_proxy'
    assert '全部账面现金可用' not in render_report(replay)


def test_proxy_cannot_hide_missing_latest_revenue():
    h=sample();h.latest.cfo=None;h.latest.revenue=None
    m=routed(h)
    assert m['status']=='unavailable' and not m.get('projections')


def test_summary_cannot_replace_missing_original_statement_field():
    pages=original();pages.pop(111)
    with pytest.raises(ValueError,match='原表缺'):source.parse_pages(pages,'SEMICONDUCTOR MANUFACTURING INTERNATIONAL CORPORATION','USD')


def test_indicator_only_disclosure_does_not_claim_original_statement():
    from xborder.tech_usability import disclose
    h=sample();proof=json.loads(h.source_notes['tech_cash_supplement'])
    proof['fills']=[dict(origin='calculated_indicator',year=2025,field='cfo',value=20)]
    h.latest.cfo=20
    h.source_notes['tech_cash_supplement']=json.dumps(proof)
    m=disclose(dict(profile='tech_cycle',status='unavailable',reason='synthetic refusal'),h,'unavailable',[])
    c=m['caveats'][-1]
    assert '按指标计算CFO' in c['user_text'] and '官方原表来源' not in c['user_text']
    assert c['action']=='pause_valuation' and '已暂停估价' in c['user_text']


def test_cli_price_summary_also_discloses_proxy(tmp_path,monkeypatch,capsys):
    from xborder import cli
    b=proxy_bundle()
    monkeypatch.setattr(cli,'resolve_target',lambda *a:(b.target.company,[]))
    monkeypatch.setattr(cli,'build_bundle',lambda *a,**kw:b)
    assert cli.main(['report','00981','--out',str(tmp_path/'report.md')])==0
    text=capsys.readouterr().out
    assert next(c['user_text'] for c in b.caveats if c['code']=='T01') in text
    assert 'buy=' in text
