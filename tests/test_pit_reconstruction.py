"""Historical reconstruction is opt-in; original availability remains mandatory."""
from copy import deepcopy

import pytest
from xborder.pit import comparison, select_snapshot, value_snapshot
from xborder.pit_reconstruction import reconstructed_debt
from xborder.pit_report import run, write

from tests.test_pit import evidence as shared_evidence

evidence = shared_evidence


def reconstruct(bundle):
    bundle['evidence_level'] = '历史重建'
    bundle['sources']['original'].update(basis='current_restated_series', published_at='2026-11-30T12:00:00+08:00')
    for row in bundle['records']:
        row['updated_at'] = '2026-11-30T12:00:00+08:00'
        if row['kind'] == 'annual':
            row['statements'] = ['income', 'balance', 'cashflow']
        if row['kind'] == 'shares':
            row.pop('coverage_through')
            row['basis'] = 'period_end_shares'
            row['period_end'] = '2009-12-31'
    return bundle


def test_restatement_opt_in_preserves_values_and_marks_evidence(evidence):
    b, root = evidence
    original = value_snapshot(b, '2010-06-15', root)
    reconstruct(b)
    value = value_snapshot(b, '2010-06-15', root)
    assert value['price_7'] == original['price_7']
    assert value['status'] == '已测（历史重建）'
    assert value['evidence_note'] == '使用当前可得的重述值，非当时原始版本'
    assert comparison(value, {}, '7Y')['evidence_level'] == '历史重建'
    b.pop('evidence_level')
    assert value_snapshot(b, '2010-06-15', root)['price_7'] is None


@pytest.mark.parametrize('kind', ['annual', 'shares', 'industry'])
def test_reconstruction_still_excludes_after_anchor_disclosures(evidence, kind):
    b, root = evidence
    reconstruct(b)
    before = value_snapshot(b, '2010-06-15', root)
    later = deepcopy(next(r for r in b['records'] if r['kind'] == kind))
    later.update(known_at='2010-06-16T00:00:00+08:00', value={'poison': 1e99})
    b['records'].append(later)
    after = value_snapshot(b, '2010-06-15', root)
    assert before['price_7'] == after['price_7']
    assert after['snapshot']['excluded']


@pytest.mark.parametrize('missing', ['shares', 'cfo', 'capex', 'debt', 'statements'])
def test_reconstruction_missing_fields_still_stops(evidence, missing):
    b, root = evidence
    reconstruct(b)
    row = next(r for r in b['records'] if r['kind'] == 'annual')
    (row if missing == 'statements' else row['value']).pop(missing)
    value = value_snapshot(b, '2010-06-15', root)
    assert value['price_7'] is None and value['gaps']


def test_reconstruction_cannot_accept_future_fiscal_period(evidence):
    b, root = evidence
    reconstruct(b)
    b['records'][0]['period_end'] = '2011-12-31'
    assert select_snapshot(b, '2010-06-15', root)['gaps']


def test_reconstruction_report_label_and_footer(evidence):
    b, root = evidence
    reconstruct(b)
    b['anchors'] = ['2010-06-15']
    request = dict(evidence_level='历史重建', securities=[b], observed_through='2026-11-27')
    result = run(request, root)
    write(result, request, root/'output')
    assert (root/'output/pit_review.md').read_text(encoding='utf-8').endswith('历史重建，非当时冻结预测。\n')
    assert 'evidence_level' in (root/'output/pit_comparison.csv').read_text(encoding='utf-8-sig')


def test_null_debt_requires_disjoint_liability_reconciliation():
    assert reconstructed_debt({'SHORT_LOAN': None})[0] is None
    bs = dict(TOTAL_LIABILITIES=100., NOTE_ACCOUNTS_PAYABLE=40.,
              ACCOUNTS_PAYABLE=30., NOTE_PAYABLE=10., TOTAL_OTHER_PAYABLE=60., OTHER_PAYABLE=60.)
    assert reconstructed_debt(bs)[0] == 0.
    bs['TOTAL_LIABILITIES'] = 101.
    assert reconstructed_debt(bs)[0] is None
    assert reconstructed_debt(dict(SHORT_LOAN=5., LONG_LOAN=2.))[0] == 7.


def test_incomplete_old_year_outside_five_year_window_does_not_block(evidence):
    b, root = evidence
    reconstruct(b)
    old = deepcopy(b['records'][0])
    old.update(period_start='2004-01-01', period_end='2004-12-31', value={}, statements=[])
    b['records'].append(old)
    assert value_snapshot(b, '2010-06-15', root)['price_7'] is not None


def test_reconstruction_retains_price_age_and_source_integrity_gates(evidence):
    b, root = evidence
    reconstruct(b)
    price = next(r for r in b['records'] if r['kind'] == 'price')
    price['effective_date'] = '2010-05-01'
    assert any('price:' in g for g in value_snapshot(b, '2010-06-15', root)['gaps'])
    price['effective_date'] = '2010-06-15'
    b['sources']['original']['sha256'] = 'corrupt'
    assert value_snapshot(b, '2010-06-15', root)['price_7'] is None


@pytest.mark.parametrize('change', [dict(period_end='2025-12-31'), dict(value=100000.)])
def test_period_end_shares_must_match_available_annual_statement(evidence, change):
    b, root = evidence
    reconstruct(b)
    next(r for r in b['records'] if r['kind'] == 'shares').update(change)
    assert any('shares:' in g for g in value_snapshot(b, '2010-06-15', root)['gaps'])
