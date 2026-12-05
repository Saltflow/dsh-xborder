"""The one-off overlay must not silently invent inputs or a perpetual loan."""
from copy import deepcopy
from decimal import Decimal as D

import pytest

from docs.llm.debt_trial_20261205 import gate, trial


@pytest.mark.parametrize('delta,roic,rd,label,cash', [
    ('100', '.08', '.07', '有效', '100'),
    ('100', '.06', '.07', '无效', '-5'),
    ('100', '.05', '.02', '无效', '-5'),  # Absolute floor wins over positive spread.
    ('100', '.071', '.07', '中性', '0'),
    ('100', None, '.07', '不可得', None),
    ('100', '.08', None, '不可得', None),
    (None, '.08', '.07', '不可得', None),
    ('-100', None, None, '净减债', '0'),
    ('0', None, None, '零新增', '0'),
])
def test_gate(delta, roic, rd, label, cash):
    n = lambda v: D(v) if v is not None else None
    result, value = gate(n(delta), n(roic), n(rd))
    assert label in result and value == n(cash)
    assert gate(n(delta), n(roic), n(rd), True) == ('口径不适用', None)


def test_seven_year_cash_overlay_and_partial_debt_evidence():
    source = dict(code='fixture', name='fixture', issuer='fixture', rd=.03, financial=False,
                  rd_reason='', source_errors=[], years=[dict(period=f'{2020+i}-12-31', debt=100+10*i,
                  parent_ebit_proxy=50+4*i, parent_nopat=40+3*i, parent_ic=200+20*i) for i in range(6)])
    baseline = dict(target=dict(fx_current=.8, current_price=20, current_price_date='2026-12-04',
                    price_currency='HKD', financial_currency='CNY'), driver_model=dict(profile='statement', profile_label='财务代理'),
                    valuations=dict(base=dict(hurdle_prices_quote={'0.07': 10}, zone='sell',
                    years=[dict(year=2027+i, shares=100+i) for i in range(9)])))
    original = deepcopy(baseline)
    r = trial(source, baseline)
    expected = sum(10/(100+i)/.8/(1.07**(i+1)) for i in range(7))
    assert r['adjusted'] == pytest.approx(D(str(10+expected)))
    assert len(r['flows']) == 7 and r['sample_years'] == 5 and baseline == original
    source['years'][2]['debt'] = None
    r = trial(source, baseline)
    assert r['sample_years'] == 3 and r['missing_debt_years'] == [2022, 2023]
    assert r['delta_debt'] == 10  # Missing years are not counted as zero.
    source['rd'] = None
    assert trial(source, baseline)['adjusted'] is None
    source['rd'] = .03
    baseline['valuations']['base']['years'][0]['shares'] = None
    assert trial(source, baseline)['adjusted'] is None
    baseline['valuations'] = {}
    assert trial(source, baseline)['adjusted'] is None
