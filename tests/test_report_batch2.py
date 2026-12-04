"""R03/R05 receipts, rejection and issuer-level KPI reuse; no live acquisition."""
from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest

from tests.test_workbench import bundle
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.history import peer_metrics
from xborder.identity import known_company
from xborder.industry import bank_panel
from xborder.report import render_report
from xborder.shares import share_basis
from xborder.valuation import evaluate
from xborder.workbench import calculate, make_snapshot, prepare


def test_share_banner_compacts_only_display_and_keeps_full_evidence():
    import json
    from html import escape
    from xborder.caveats import banner
    from xborder.shares import share_caveat
    b = bundle()
    b.target.current_shares = 25.219846e9
    b.target.latest.shares = 29.308658e9
    b.target.latest.sources['shares'] = 'derived:equity/BPS'
    raw = dict(source='https://example.test/shares?a=1&b=2', record_period='2026-09-30',
               field='TOTAL_SHARE', value=25.219846e9)
    b.target.source_notes['current_shares_evidence'] = json.dumps(raw)
    before = deepcopy(b.target)
    c = share_caveat(b.target)
    assert c['user_text'] == '股数采用披露值 25.22bn（2026-09-30）；推算值偏差 16.2% 已忽略'
    assert c['replacement_input'] == 25.219846e9
    assert c['source_detail']['value'] == raw['value']
    assert b.target == before
    rendered = banner([c])
    assert c['user_text'] in rendered.split('<details>')[0]
    assert 'http' not in rendered.split('<details>')[0]
    for value in (raw['source'], raw['field'], '未核实至报价日', '市值', '当前PE/PB'):
        assert value in c['source_detail']['display_text']
        assert escape(value) in rendered.split('<details>')[1]


@pytest.mark.parametrize('annual,degraded', [(10, False), (11, False), (11.01, True), (8.99, True)])
def test_derived_share_threshold_never_overrides_authority(annual, degraded):
    b = bundle()
    b.target.latest.shares, b.target.current_shares = annual, 10
    b.target.latest.sources['shares'] = 'derived:equity/BPS'
    s = share_basis(b.target)
    assert (s['status'] == 'cross_check_unreliable') is degraded
    assert b.target.valuation_shares == 10
    assert s['annual']['value'] == annual and s['current']['value'] == 10
    data = _bundle_json(replace(b))
    assert data['valuations'] and data['workbench']['prices']
    c = next(c for c in data['caveats'] if c['code'] == 'A02')
    assert c['replacement_input'] == 10 and c['user_text'] in render_report(replace(b))
    if degraded:
        assert '股数采用披露值' in c['user_text'] and c['trigger'] == 'derived_discrepancy'


def test_missing_authority_never_uses_derived_shares():
    b = bundle()
    b.target.current_shares = None
    for y in b.target.years:
        y.sources['shares'] = 'derived:equity/BPS'
    data = _bundle_json(replace(b))
    assert b.target.valuation_shares is None and not data['valuations']
    c = next(c for c in data['caveats'] if c['code'] == 'A02')
    assert c['trigger'] == 'authoritative_missing' and c['replacement_input'] is None
    assert '推算值不能替代' in render_report(replace(b))


def test_conflict_clears_export_and_old_workspace_but_retains_historical_disclosure():
    b = bundle()
    b.workbench = prepare(b)
    request = deepcopy(b.workbench['recipe'])
    eps, bvps = b.target.latest.eps, b.target.latest.bvps
    b.target.current_shares = b.target.latest.shares * 1.3
    b.target.latest.sources['shares'] = 'eastmoney:TOTAL_SHARE'
    b.target.source_notes['shares_as_of'] = b.target.latest.period_end.isoformat()
    request['snapshot'] = make_snapshot(b)
    refused = replace(b)
    data = _bundle_json(refused)
    c = next(c for c in data['caveats'] if c['code'] == 'A02')
    assert c['status'] == 'conflict' and c['trigger'] == 'authoritative_conflict'
    assert c['original_input']['period_end']['value'] != c['original_input']['current']['value']
    assert c['replacement_input'] is None and c['source'] and c['as_of'] and c['reason']
    assert not data['valuations'] and data['central'] is None
    assert not data['workbench'].get('prices') and not data['workbench'].get('traces')
    assert data['target']['valuation_shares'] is None and refused.target.market_cap_fin is None
    assert peer_metrics(refused.target)['current_pe'] is None
    assert peer_metrics(refused.target)['current_pb'] is None
    assert (refused.target.latest.eps, refused.target.latest.bvps) == (eps, bvps)
    report = render_report(refused)
    assert c['user_text'] in report and '**股数口径**' in report
    assert '未估值（股数口径冲突）' in report and '股数证据未通过' in report
    assert not evaluate(b.target, b.assumptions, Settings(), b.driver_model)
    replay = calculate(request)
    assert not replay.valuations and not replay.workbench.get('prices')


def test_eastmoney_record_period_is_not_current_share_observation_date(tmp_path, monkeypatch):
    from tests.test_data_quality_audit import _a_provider
    years, notes = _a_provider(tmp_path, monkeypatch).fetch_a(known_company('600938.SS'))
    b = bundle()
    b.target.years, b.target.source_notes = years, notes
    b.target.current_shares = float(notes['current_shares'])
    s = share_basis(b.target)
    assert s['current']['as_of'] == s['current']['record_period'] == '2025-12-31'
    assert s['current']['kind'] == '直接披露' and s['annual']['evidence']
    assert notes['shares_as_of'] == '2025-12-31'


class BankSource:
    def __init__(self, fault=None):
        self.calls, self.fault = [], fault

    def _a_report(self, table, security):
        self.calls.append((table, security))
        if not self.fault:
            from tests.bank_fixtures import rows
            main, income = rows()
            selected = main if table.endswith('MAINFINADATA') else income
            return [{**r, 'SECUCODE': security, 'NET_INTEREST_MARGIN': 1.87,
                     'HXYJBCZL': 11, 'FIRST_ADEQUACY_RATIO': 13, 'ROEJQ': 12} for r in selected]
        if self.fault == 'failure':
            raise ValueError('source unavailable')
        row = dict(SECUCODE=security, REPORT_DATE='2025-12-31', NOTICE_DATE='2026-03-28',
                   UPDATE_DATE='2026-03-28', NET_INTEREST_MARGIN=1.87, NONPERLOAN=1,
                   LOAN_PROVISION_RATIO=3, HXYJBCZL=11, FIRST_ADEQUACY_RATIO=13, ROEJQ=12)
        if self.fault == 'identity': row['SECUCODE'] = '000001.SZ'
        if self.fault == 'date': row['NOTICE_DATE'] = None
        if self.fault == 'future': row['NOTICE_DATE'] = '2027-01-01'
        if self.fault == 'nim': row['NET_INTEREST_MARGIN'] = None
        if self.fault == 'stale': row['_source'] = {'stale': True}
        return [row]


def test_hk_reuses_confirmed_issuer_kpis_with_visible_receipt_and_own_quote():
    b = bundle('bank', 'financial', True)
    b.target.company = known_company('03968.HK')
    source = BankSource()
    tier = bank_panel(source, b.target.company, date(2026, 12, 2))
    assert source.calls[0][1] == '600036.SH'
    assert tier['metrics'][0]['points'][0]['value'] == .0187
    c = tier['caveats'][0]
    assert c['replacement_input'] == '600036.SS' and c['original_input'] == '3968.HK'
    assert c['issuer_id'] == 'issuer:600036.SS' and c['as_of'] == '2025-12-31'
    b.industry['tier2'] = tier
    b = replace(b)
    data = _bundle_json(b)
    assert c in data['caveats'] and c['user_text'] in render_report(b)
    assert data['target']['company'] == '3968.HK'
    model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    assert model['status'] == 'ok'
    values = evaluate(b.target, b.assumptions, Settings(), model)
    b.target.current_price *= 1.2
    assert evaluate(b.target, b.assumptions, Settings(), model)['base'].current_price != values['base'].current_price


@pytest.mark.parametrize('fault', ['failure', 'identity', 'date', 'future', 'nim', 'stale'])
def test_hk_unusable_source_is_specific_and_does_not_reuse(fault):
    tier = bank_panel(BankSource(fault), known_company('03968.HK'), date(2026, 12, 2))
    assert tier['status'] == 'unavailable' and tier['reason'] and not tier['metrics']
    assert not tier.get('caveats')


def test_unknown_issuer_mapping_never_uses_a_bank_by_similarity():
    company = replace(known_company('03968.HK'), key='9999.HK', dual_listing=None)
    source = BankSource()
    tier = bank_panel(source, company, date(2026, 12, 2))
    assert '未核实唯一' in tier['reason'] and not source.calls

@pytest.mark.parametrize('conflicting', [False, True])
def test_provider_latest_disclosure_and_same_period_authority_conflict(tmp_path, monkeypatch, conflicting):
    from tests.test_data_quality_audit import _a_provider
    from xborder.providers.eastmoney import A_MAIN
    provider = _a_provider(tmp_path, monkeypatch)
    original = provider._a_report
    def rows(table, security):
        result = original(table, security)
        if table == A_MAIN:
            latest = dict(result[0], REPORT_DATE='2026-09-30', NOTICE_DATE='2026-10-30', TOTAL_SHARE=100)
            result += [latest]
            if conflicting:
                result += [dict(latest, TOTAL_SHARE=101)]
        return result
    monkeypatch.setattr(provider, '_a_report', rows)
    years, notes = provider.fetch_a(known_company('600938.SS'))
    b = bundle()
    b.target.years, b.target.source_notes = years, notes
    b.target.current_shares = float(notes['current_shares'])
    s = share_basis(b.target)
    assert s['current']['as_of'] == '2026-09-30'
    assert s['current']['evidence']['field'] == 'TOTAL_SHARE'
    assert s['current']['value'] == 100
    assert b.target.valuation_shares == (None if conflicting else 100)
    assert bool(s['authoritative_conflicts']) is conflicting
