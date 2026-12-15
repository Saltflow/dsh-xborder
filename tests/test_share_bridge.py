"""Only complete, dated issuer evidence can release the A02 scope gate."""
import csv
import json
from dataclasses import replace
from datetime import date

import pytest

from tests.test_workbench import bundle
from xborder import share_bridge
from xborder.cache import CachedResponse, DataUnavailable
from xborder.cli import _bundle_json
from xborder.providers.eastmoney import EastmoneyProvider, HK_PROFILE, A_MAIN
from xborder.report import render_report
from xborder.workbench import calculate, make_snapshot, prepare


class BridgeCache:
    def __init__(self, fault=""):
        self.fault = fault

    def get_json(self, url, params, **kwargs):
        report = params['reportName']
        if self.fault == 'source_failed' and report == A_MAIN:
            raise DataUnavailable('fixture source failure')
        if report == HK_PROFILE:
            rows = [dict(SECUCODE='00728.HK', HK_SHARES=13877410000, REG_PLACE='中国',
                         ORG_CODE='10071374', ORG_NAME='中国电信股份有限公司')]
        elif report == 'RPT_F10_BASIC_ORGINFO':
            assert params['filter'] == '(STR_CODEH="00728.HK")'
            rows = [dict(SECUCODE='601728.SH', STR_CODEA='601728', STR_CODEH='00728.HK',
                         ORG_CODE='10071374', ORG_NAME='中国电信股份有限公司')]
            if self.fault == 'no_a': rows = []
            if self.fault == 'name': rows[0]['ORG_NAME'] = '另一发行人'
        else:
            assert report == A_MAIN
            rows = [dict(SECUCODE='601728.SH', TOTAL_SHARE=91507138699,
                         REPORT_DATE='2026-09-30', NOTICE_DATE='2026-10-23', UPDATE_DATE='2026-10-23')]
            if self.fault == 'missing': rows[0]['TOTAL_SHARE'] = None
            if self.fault == 'conflict': rows.append({**rows[0], 'TOTAL_SHARE': 95167424247})
            if self.fault == 'below_h': rows[0]['TOTAL_SHARE'] = 100
            if self.fault == 'future': rows[0]['NOTICE_DATE'] = '2026-12-08'
        return CachedResponse(url, '2026-12-07T12:00:00+00:00', 200, {'success':True,'result': {'data': rows}},
                              False, 'fixture-hash', stale=self.fault == 'stale' and report == A_MAIN)


def bridge_bundle(fault=""):
    b = bundle()
    b.target.company = replace(b.target.company, key='0728.HK', eastmoney=None, market='HK',dual_listing='601728.SH')
    b.target.current_price_date = date(2026, 12, 7)
    for year in b.target.years:
        year.sources['shares'] = 'derived:equity/BPS'
    provider = EastmoneyProvider(BridgeCache(fault))
    b.target.source_notes = {**b.target.source_notes, **provider._hk_share_notes(b.target.company, '00728')}
    b.target.current_shares = None
    b.workbench = prepare(bundle())  # An old displayed price must be cleared on refusal.
    return replace(b)


def test_bridge_preserves_original_and_dates_without_replacing_history():
    b = bridge_bundle()
    p = _bundle_json(b)
    c = next(c for c in p['caveats'] if c['code'] == 'A02')
    assert c['action'] == 'bridge_disclosed_shares' and c['status'] == 'bridged'
    assert b.target.valuation_shares == 91507138699 and b.target.current_shares is None
    assert c['bridge']['original']['value'] == 13877410000
    assert c['bridge']['observed_at'] == '2026-11-30'
    assert c['bridge']['observations'][0]['REPORT_DATE'] == '2026-09-30'
    assert c['bridge']['official']['published_at'] == '2026-12-03'
    assert c['policy'] and c['affected'] and c['source_detail']['display_text']
    assert p['valuations'] and p['workbench']['prices']
    assert all(y.sources['shares'].startswith('derived:') for y in b.target.years)
    assert c['user_text'] in render_report(b)
    request = prepare(b)['recipe']
    replay = calculate(request)
    assert replay.target.valuation_shares == b.target.valuation_shares


@pytest.mark.parametrize('fault', ['no_a', 'name', 'missing', 'conflict', 'below_h', 'future', 'source_failed', 'stale'])
def test_failed_bridge_never_keeps_prices(fault):
    b = bridge_bundle(fault)
    p = _bundle_json(b)
    c = next(c for c in p['caveats'] if c['code'] == 'A02')
    assert c['action'] == 'pause_valuation' and c['reason']
    assert not p['valuations'] and not p['workbench'].get('prices') and p['central'] is None
    assert b.target.valuation_shares is None
    assert c['user_text'] in render_report(b)
    request = prepare(bundle())['recipe']
    request['snapshot'] = make_snapshot(b)
    assert not calculate(request).valuations


@pytest.mark.parametrize('fault', ['expired', 'no_receipt', 'official_name', 'official_h', 'unknown_date', 'future_official'])
def test_official_evidence_gates(tmp_path, monkeypatch, fault):
    with share_bridge.RECEIPTS.open(encoding='utf8', newline='') as f:
        row = next(r for r in csv.DictReader(f) if r['h_listing'] == '00728.HK')
    receipt = json.loads(row['receipt_json'])
    if fault == 'expired': receipt['observed_at'] = '2026-10-22'  # 46 days
    if fault == 'official_name': receipt['legal_name'] = '另一发行人'
    if fault == 'official_h': receipt['classes']['H'] += 1
    if fault == 'unknown_date': receipt['observed_at'] = None
    if fault == 'future_official': receipt['published_at'] = '2026-12-08'
    path = tmp_path / 'receipts.csv'
    with path.open('w', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['h_listing', 'receipt_json']); w.writeheader()
        if fault != 'no_receipt': w.writerow({'h_listing': '00728.HK', 'receipt_json': json.dumps(receipt)})
    monkeypatch.setattr(share_bridge, 'RECEIPTS', path)
    assert bridge_bundle().target.valuation_shares is None


def test_day_45_is_inclusive_and_same_date_authority_conflict_still_blocks():
    b = bridge_bundle()
    b.target.current_price_date = date(2027, 1, 14)  # 45 days after November 30.
    assert b.target.valuation_shares == 91507138699
    b.target.current_price_date = date(2027, 1, 15)
    assert b.target.valuation_shares is None
    b.target.current_price_date = date(2026, 12, 7)
    b.target.latest.period_end = date(2026, 11, 30)
    b.target.latest.sources['shares'] = 'direct disclosure fixture'
    b.target.latest.sources['shares_evidence'] = json.dumps(dict(scope='net'))
    b.target.latest.shares = 95167424247
    assert b.target.valuation_shares is None
