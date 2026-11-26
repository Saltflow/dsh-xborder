"""End-to-end investor-tax replay, without altering company valuation."""
from dataclasses import replace

import pytest
from xborder.report import render_report
from xborder.workbench import calculate

from tests.test_workbench import bundle, recipe


def test_h_share_tax_replay_keeps_gross_prices_and_handles_fx():
    research = bundle('bank', 'financial', True)
    research.target.company = replace(research.target.company, market='HK', price_currency='HKD')
    research.target.fx_current = 0.9
    research.target.current_price_fin = research.target.current_price * 0.9
    request = recipe(research)
    gross = calculate(request)
    request['investor_tax'] = dict(channel='sh_connect', security_type='h_share',
        as_of='2026-11-22', assume_forecast_dividends=True)
    result = calculate(request)
    assert result.valuations['base'].hurdle_prices == gross.valuations['base'].hurdle_prices
    tax = result.workbench['investor_tax']['scenarios']['base']
    assert tax['available']
    assert tax['after_domestic_prices_quote']['0.07'] == pytest.approx(
        result.valuations['base'].hurdle_prices_quote[0.07] * 0.8)
    assert tax['net_prices']['0.07'] is None
    assert '港股通投资者股息税情景' in render_report(result)


def test_tax_requires_hk_and_explicit_forecast_dividends():
    request = recipe(bundle('bank', 'financial', True))
    request['investor_tax'] = dict(channel='sh_connect', security_type='h_share',
        as_of='2026-11-22', assume_forecast_dividends=True)
    with pytest.raises(ValueError, match='香港上市'):
        calculate(request)

    research = bundle('bank', 'financial', True)
    research.target.company = replace(research.target.company, market='HK')
    request = recipe(research)
    request['investor_tax'] = dict(channel='sz_connect', security_type='h_share',
        as_of='2026-11-22', assume_forecast_dividends=False)
    result = calculate(request)
    assert result.workbench['investor_tax']['available'] is False
    assert '显式' in result.workbench['investor_tax']['scenarios']['base']['reason']


def test_fcfe_can_show_sourced_historical_dividend_proxy_without_taxing_fcfe():
    research = bundle()
    research.target.company = replace(research.target.company, market='HK')
    research.target.latest.dps = 1.2
    research.target.latest.sources['dps'] = 'synthetic annual dividend source'
    request = recipe(research)
    original = calculate(request)
    request['investor_tax'] = dict(channel='sh_connect', security_type='h_share',
        as_of='2026-11-22', assume_forecast_dividends=False)
    result = calculate(request)
    tax = result.workbench['investor_tax']
    assert not tax['available']
    assert tax['historical']['available']
    assert tax['historical']['after_domestic_withholding'] == pytest.approx(.96)
    assert tax['historical']['net_dividend'] is None
    assert result.valuations['base'].hurdle_prices == original.valuations['base'].hurdle_prices
    assert '不是实际到账凭证' in render_report(result)


def test_historical_reference_works_when_bank_driver_is_unavailable():
    research = bundle('bank', 'financial', True)
    research.target.company = replace(research.target.company, market='HK')
    research.target.latest.dps = .5
    research.target.latest.sources['dps'] = 'synthetic annual dividend source'
    research.valuations = {}
    research.driver_model = {'profile': 'bank', 'status': 'unavailable', 'scenarios': {}, 'reason': 'no NIM'}
    research.valuation_basis = 'unavailable'
    request = recipe(research)
    request.update(action='tax_reference', investor_tax=dict(channel='sh_connect', security_type='h_share',
        as_of='2026-11-22', assume_forecast_dividends=False))
    result = calculate(request)['tax_reference']
    assert result['historical']['available']
    assert result['historical']['after_domestic_withholding'] == pytest.approx(.4)
    assert result['historical']['net_dividend'] is None
    assert result['scenarios'] == {}
    assert not result['available']
    request['dividend_input'] = {'gross_dividend': .3887, 'currency': 'CNY',
        'period': '2025年度', 'source': 'synthetic source', 'dividend_basis': 'paid_dividend'}
    actual = calculate(request)['tax_reference']['historical']
    assert actual['gross_dividend'] == pytest.approx(.3887)
    assert actual['domestic_withholding'] == pytest.approx(.07774)
    assert actual['after_domestic_withholding'] == pytest.approx(.31096)
    assert actual['net_dividend'] is None
    assert actual['dividend_basis'] == 'paid_dividend'
    request['action'] = 'calculate'
    with pytest.raises(ValueError, match='不能替换预测现金流'):
        calculate(request)
    request['action'] = 'tax_reference'
    request['dividend_input']['source'] = ''
    with pytest.raises(ValueError, match='来源'):
        calculate(request)
    request['dividend_input']['source'] = 'synthetic source'
    request['dividend_input']['currency'] = 'HKD'
    with pytest.raises(ValueError, match='财报币'):
        calculate(request)


def test_expired_policy_keeps_gross_result_until_explicit_continuation():
    research = bundle('bank', 'financial', True)
    research.target.company = replace(research.target.company, market='HK')
    request = recipe(research)
    original = calculate(request)
    request['investor_tax'] = dict(channel='sh_connect', security_type='h_share',
        as_of='2026-11-23', assume_forecast_dividends=True)
    expired = calculate(request)
    assert not expired.workbench['investor_tax']['available']
    assert '核验日期' in expired.workbench['investor_tax']['reason']
    assert expired.valuations['base'].hurdle_prices == original.valuations['base'].hurdle_prices
    request['investor_tax']['allow_unverified_policy'] = True
    assumed = calculate(request)
    assert assumed.workbench['investor_tax']['available']
    notes = assumed.workbench['investor_tax']['scenarios']['base']['notes']
    assert any('旧政策延续' in note for note in notes)
