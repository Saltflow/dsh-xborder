"""Insurance payout bridge: provenance, atomic rejection and actual export/replay paths."""
import csv
import json
from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest

from tests.test_workbench import bundle
from xborder import payout_bridge
from xborder.cache import CachedResponse, DataUnavailable
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.providers.eastmoney import EastmoneyProvider, HK_PROFILE, A_MAIN, A_DIVIDEND
from xborder.report import render_report
from xborder.valuation import derive_assumptions, evaluate
from xborder.workbench import calculate, prepare


def official():
    with payout_bridge.RECEIPTS.open(encoding='utf8', newline='') as stream:
        return json.loads(next(csv.DictReader(stream))['receipt_json'])


class PayoutCache:
    def __init__(self, fault=''):
        self.fault = fault
        self.requests = []

    def get_json(self, url, params, **kwargs):
        kind = params['reportName']; self.requests.append(kind)
        common = dict(ORG_CODE='10009971', ORG_NAME='中国人民保险集团股份有限公司')
        if kind == HK_PROFILE:
            rows = [dict(common, SECUCODE='01339.HK', HK_SHARES=8726234000, REG_PLACE='中国')]
        elif kind == 'RPT_F10_BASIC_ORGINFO':
            rows = [dict(common, SECUCODE='601319.SH', STR_CODEH='01339.HK', STR_CODEA='601319')]
            if self.fault == 'identity': rows[0]['ORG_NAME'] = '另一发行人'
        elif kind == A_MAIN:
            rows = [dict(SECUCODE='601319.SH', TOTAL_SHARE=44223990583,
                         REPORT_DATE='2026-09-30', NOTICE_DATE='2026-10-30', UPDATE_DATE='2026-10-30')]
        else:
            assert kind == A_DIVIDEND and params['filter'] == '(SECURITY_CODE="601319")'
            if self.fault == 'source_failed': raise DataUnavailable('fixture transport failure')
            rows = [dict(SECURITY_CODE='601319', REPORT_DATE=e['period_end'], PRETAX_BONUS_RMB=e['gross_dps'] * 10,
                ASSIGN_PROGRESS='实施分配', NOTICE_DATE=e['approved_at'], EX_DIVIDEND_DATE=e['h_payment_date'])
                for e in official()['events']]
            if self.fault == 'no_records': rows = []
            if self.fault == 'missing': rows.pop()
            if self.fault == 'duplicate': rows.append(deepcopy(rows[1]))
            if self.fault == 'unimplemented': rows[1]['ASSIGN_PROGRESS'] = '董事会预案'
            if self.fault == 'ambiguous': rows[0]['REPORT_DATE'] = None
            if self.fault == 'wrong_issuer': rows[0]['SECURITY_CODE'] = '601728'
            if self.fault == 'negative': rows[0]['PRETAX_BONUS_RMB'] = -1
            if self.fault == 'amount': rows[0]['PRETAX_BONUS_RMB'] += .1
            if self.fault == 'future': rows[0]['EX_DIVIDEND_DATE'] = '2027-01-01'
        return CachedResponse(url, '2026-12-07T12:00:00+00:00', 200,
            dict(success=True, result=dict(data=rows, count=len(rows), pages=2 if self.fault == 'incomplete' else 1)),
            False, 'a' * 64, stale=self.fault == 'stale' and kind == A_DIVIDEND,
            age_seconds=86401 if self.fault == 'age' else 0,
            refresh_failed=self.fault == 'refresh_failed' and kind == A_DIVIDEND)


def insurance_bundle(fault=''):
    b = bundle('insurance', 'financial', True)
    b.target.company = replace(b.target.company, key='1339.HK', market='HK', price_currency='HKD')
    b.target.current_price_date = date(2026, 12, 7)
    b.target.years = b.target.years[-3:]
    for y, fy, eps, profit in zip(b.target.years, [2023, 2024, 2025], [.50, .95, 1.04], [22322e6, 42151e6, 46207e6]):
        y.year, y.period_end = fy, date(fy, 12, 31)
        y.eps, y.net_income, y.shares = eps, profit, profit / eps
        y.payout = y.dps = y.cfo = y.capex = y.dividends_paid = None
        y.currency = 'CNY'; y.sources['shares'] = 'derived: attributable profit / EPS'
        y.sources['eps'] = 'fixture: HK basic EPS rounded to RMB0.01'
    if fault == 'eps_zero': b.target.latest.eps = 0
    if fault == 'eps_negative': b.target.latest.eps = -1
    if fault == 'eps_conflict': b.target.latest.eps = 2
    if fault == 'currency': b.target.latest.currency = 'HKD'
    if fault == 'coverage': b.target.years.pop(0)
    if fault == 'out_of_range':
        b.target.years[0].eps = .05
        b.target.years[0].net_income = 44223990583 * .05
    provider = EastmoneyProvider(PayoutCache(fault))
    b.target.source_notes = provider._hk_share_notes(b.target.company, '01339')
    b.target.source_notes['hk_statement_evidence'] = json.dumps([dict(period_end='2025-12-31', template='002',
        missing=['cfo', 'capex', 'dividends_paid'], statements=[])])
    b.target.current_shares = None
    payout_bridge.apply(b.target, provider)
    b.assumptions = derive_assumptions(b.target, Settings())
    b.driver_model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    # On failure leave prior values/workbench in place to exercise the shared clearing gate.
    if b.target.series('payout'):
        b.valuations = evaluate(b.target, b.assumptions, Settings(), b.driver_model, industry_panel=b.industry)
    return replace(b)


def test_bridge_consumes_h_eps_and_preserves_statements_and_disclosures():
    b = insurance_bundle()
    assert b.target.series('payout') == pytest.approx([.156/.5, .18/.95, .22/1.04])
    assert b.target.series('eps') == [.5, .95, 1.04]
    assert not b.target.series('dps') and not b.target.series('dividends_paid')
    p = _bundle_json(b); c = next(c for c in p['caveats'] if c['code'] == 'H01')
    assert c['action'] == 'use_calculated_payout' and c['severity'] == 'warning'
    assert c['payout_bridge']['coverage_years'] == [2023, 2024, 2025]
    assert '不是公司直接披露' in c['user_text'] and 'dividends_paid' in c['user_text']
    assert c['payout_bridge']['user_text'] in render_report(b)
    assert p['valuations'] and p['workbench']['prices'] and b.driver_model['profile'] == 'insurance'
    replay = calculate(prepare(b)['recipe'])
    assert replay.target.series('payout') == b.target.series('payout')
    assert replay.valuations['base'].buy_price_quote == b.valuations['base'].buy_price_quote


@pytest.mark.parametrize('fault', ['no_records', 'missing', 'unimplemented', 'duplicate', 'ambiguous', 'currency',
    'eps_zero', 'eps_negative', 'eps_conflict', 'out_of_range', 'coverage', 'identity', 'wrong_issuer',
    'source_failed', 'stale', 'refresh_failed', 'age', 'incomplete', 'negative', 'amount', 'future'])
def test_refusals_clear_prices_and_never_supply_a_default(fault):
    b = insurance_bundle(fault); p = _bundle_json(b)
    c = next(c for c in p['caveats'] if c['code'] == 'H01')
    assert c['action'] == 'pause_valuation' and c['payout_bridge']['reason']
    if fault == 'identity': assert c['trigger'] == 'identity_unverified'
    if fault in ('stale', 'age'): assert c['trigger'] == 'expired'
    assert not b.target.series('payout') and not p['valuations'] and not p['workbench'].get('prices')
    assert 'payout' not in b.assumptions.base and p['central'] is None
    assert c['payout_bridge']['user_text'] in render_report(b)


@pytest.mark.parametrize('fault', ['rights', 'currency', 'proof', 'not_paid', 'duplicate', 'coverage', 'identity', 'shares', 'fx'])
def test_official_receipt_failures(tmp_path, monkeypatch, fault):
    r = official()
    if fault == 'rights': r['events'][0]['same_ah_rights'] = False
    if fault == 'currency': r['events'][0]['currency'] = 'HKD'
    if fault == 'proof': r['events'][0]['h_announcement']['sha256'] = ''
    if fault == 'not_paid': r['events'][0]['status'] = 'proposed'
    if fault == 'duplicate': r['events'].append(deepcopy(r['events'][0]))
    if fault == 'coverage': r['complete_years'].pop(0)
    if fault == 'identity': r['org_code'] = 'other'
    if fault == 'shares': r['shares_by_year']['2023']['value'] *= 2
    if fault == 'fx': r['events'][0]['cny_to_hkd'] = 2
    path = tmp_path / 'receipt.csv'
    with path.open('w', encoding='utf8', newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=['h_listing', 'receipt_json']); w.writeheader()
        w.writerow(dict(h_listing='01339.HK', receipt_json=json.dumps(r)))
    monkeypatch.setattr(payout_bridge, 'RECEIPTS', path)
    # Source records are independent of malformed official event-list mutations.
    p = _bundle_json(insurance_bundle())
    assert not p['valuations']
    assert next(c for c in p['caveats'] if c['code'] == 'H01')['action'] == 'pause_valuation'


@pytest.mark.parametrize('kind', ['bank', 'coal', 'insurance'])
def test_non_triggering_paths_do_not_acquire_or_mutate(kind):
    b = bundle(kind, 'financial' if kind != 'coal' else 'energy', kind != 'coal')
    cache = PayoutCache(); before = deepcopy(b.target)
    payout_bridge.apply(b.target, EastmoneyProvider(cache))
    assert not cache.requests and b.target == before


@pytest.mark.parametrize('fault', ['', 'source_failed'])
def test_live_repository_entry_applies_bridge_before_caching(monkeypatch, fault):
    from types import SimpleNamespace
    from xborder.repository import ResearchRepository
    original = insurance_bundle('no_records').target
    original.source_notes.pop('payout_bridge')
    from xborder import share_live
    official = json.loads(original.source_notes['share_bridge_evidence'])['official']
    monkeypatch.setattr(share_live, 'acquire', lambda *args: dict(status='collected', mode='automatic', official=official, reason='synthetic official acquisition'))
    repo = ResearchRepository.__new__(ResearchRepository)
    repo.settings, repo._histories = Settings(), {}
    repo.eastmoney = EastmoneyProvider(PayoutCache(fault))
    repo._listing_quote = lambda listing: (SimpleNamespace(symbol='1339.HK', current_price=5.5, current_date=date(2026, 12, 7)), {})
    monkeypatch.setattr(repo, '_primary_fundamentals', lambda c: (deepcopy(original.years), deepcopy(original.source_notes)))
    monkeypatch.setattr(repo, '_manual_rows', lambda c: [])
    monkeypatch.setattr(repo, '_market_year', lambda *a: None)
    monkeypatch.setattr(repo, '_current_fx', lambda *a: (.9, 'fixture FX'))
    loaded = repo.load_company(original.company)
    assert bool(loaded.series('payout')) == (not fault)
    assert loaded.series('eps') == original.series('eps')
    assert repo.load_company(original.company) is loaded
    assert repo.eastmoney.cache.requests == [A_DIVIDEND]


def test_explicit_zero_distribution_is_not_treated_as_missing(tmp_path, monkeypatch):
    # Synthetic issuer evidence, not a claim about PICC's actual distributions.
    receipt = official()
    receipt['annual_dps']['2023'] = 0
    receipt['events'][0].update(gross_dps=0, settlement_dps=0)
    path = tmp_path / 'zero-receipt.csv'
    with path.open('w', encoding='utf8', newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=['h_listing', 'receipt_json']); w.writeheader()
        w.writerow(dict(h_listing='01339.HK', receipt_json=json.dumps(receipt)))
    monkeypatch.setattr(payout_bridge, 'RECEIPTS', path)
    result = insurance_bundle()
    assert result.target.series('payout')[0] == 0
    assert next(c for c in result.caveats if c['code'] == 'H01')['action'] == 'use_calculated_payout'
