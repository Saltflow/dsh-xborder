"""Controlled ETF history and REIT distribution evidence, never live fund inputs."""
from dataclasses import replace
from datetime import date, timedelta

import pytest

from tests.test_etf import etf_history
from tests.test_reit_report import fixture
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.fund_coverage import coverage_text, etf_coverage
from xborder.pipeline import build_bundle
from xborder.providers.etf import EtfProvider
from xborder.reit_coverage import reit_coverage
from xborder.reit_report import render_reit_report
from xborder.reit_workbench import build, calculate
from xborder.report import render_report
from xborder.repository import ResearchRepository


original_profile = EtfProvider.fund_profile


@pytest.fixture
def etf(monkeypatch, tmp_path):
    monkeypatch.setattr("xborder.cache.CACHE_DIR", tmp_path)
    t = etf_history()
    t.company = replace(t.company, key="510300.SS", name="沪深300ETF华泰柏瑞")
    rows = [dict(date=date(year, 1, 1) + timedelta(days=i), close=1000 + year, pe=10., pb=1.)
            for year in range(2019, 2026) for i in range(60)]
    rows.append(dict(rows[-1], date=t.current_price_date))
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *args: (t, [], []))
    monkeypatch.setattr(EtfProvider, "_index_history", lambda *args: rows)
    monkeypatch.setattr(EtfProvider, "_index_dividend_yield", lambda *args: .04)
    monkeypatch.setattr(EtfProvider, "fund_profile", lambda _, code: dict(
        FCODE=code, FTYPE="指数型-股票", INDEXCODE="000300", INDEXNAME="沪深300指数"))
    return build_bundle(t.company, Settings(offline=True))


def test_etf_grade(etf):
    q = _bundle_json(etf)["quality"]
    assert q["grade"] == "B" and not q["exception"] and q["selected_route"] == "etf_index"
    assert coverage_text(q) in render_report(etf)


@pytest.mark.parametrize("case", ["short", "days", "identity", "unknown", "nav", "growth", "yield", "prices", "units"])
def test_etf_gates(etf, case):
    m = etf.etf_metrics
    if case == "short":
        m["annual"].pop()
    elif case == "days":
        m["annual"][0]["sample_days"] = 59
    elif case == "identity":
        etf.target.company = replace(etf.target.company, key="520550.SS")
        m.update(fund_code="520550", profile_code="520550", index_code="000015", index_name="恒生港股通红利低波动指数")
    elif case == "unknown":
        m["index_name"] = ""
    elif case == "nav":
        etf.valuation_basis, etf.valuations = "nav", {}
    elif case == "growth":
        m["scenarios"]["low"]["eps_growth"] = .99
    elif case == "yield":
        m.pop("dividend_yield")
    elif case == "prices":
        etf.valuations["high"].hurdle_prices_quote.clear()
    else:
        etf.target.fx_current = 2
    q = etf_coverage(etf)
    assert q["grade"] == "C" and q["missing"]
    assert _bundle_json(etf)["quality"] == q
    if case == "identity":
        assert "上证红利" in q["reason"] and "HSHYLV" in render_report(etf)


def test_etf_f10_disclosed(etf, monkeypatch):
    from xborder.cache import Cache, DataUnavailable
    provider = EtfProvider(Cache(offline=True))
    def fail(*args, **kwargs):
        raise DataUnavailable("offline")
    monkeypatch.setattr(provider.cache, "get_json", fail)
    monkeypatch.setattr(provider, "_fund_profile_html", lambda code: {"FCODE": code})
    fallback = original_profile(provider, "510300")["profile_fallback"]
    etf.etf_metrics["profile_fallback"] = fallback
    q = etf_coverage(etf)
    assert q["evidence"]["profile_fallback"]["source"].endswith("510300.html")
    assert "改用东方财富 F10" in coverage_text(q) and coverage_text(q) in render_report(etf)


@pytest.fixture
def reit():
    data, evidence = fixture()
    url = "https://synthetic.invalid/filing"
    source = {"url": url, "provider": "eastmoney"}
    data.fund.code = "508091"
    data.fund.quote.update(currency="CNY", source=source, status="observed_quote_not_trade_validation")
    data.rights.source = source
    data.rights.terms = ["项目于2044年1月1日到期，无偿受让"]
    for period, item in zip(data.periods, evidence["periods"]):
        period.source = source
        item.update(bridge="营运资金变动 1", adjustment_items=[
            dict(category="working_capital", amount="1", source=source)])
    return build(data, evidence, dict(fee_source=url, cash_sustainability_source=url,
                 recurring_cash=dict(per_unit=1, start="2025-10-01", end="2026-09-30", basis="ttm", source=source),
                 liquidation=dict(debt_and_cost_per_unit=.1, source=source)))


def test_one_complete_path_and_replay(reit):
    q = reit["quality"]
    assert q["grade"] == "B" and q["selected_route"] == "lifecycle" and q["paths"]["five_year"]
    assert coverage_text(q) in render_reit_report(reit)
    assert calculate(reit["workbench"]["recipe"])["quality"] == q


@pytest.mark.parametrize("case", ["income", "price", "term", "cash", "terminal", "fees", "expired", "backup", "price_grid", "bad_pv"])
def test_conditional_alone_never_qualifies(reit, case):
    if case == "income":
        del reit["income"]["annual_available"]
    elif case == "price":
        reit["price"] = None
    elif case == "term":
        reit["fund"]["contract_term"] = None
    elif case == "cash":
        reit["cash_basis"]["adjustments"][0]["adjustment_coverage"]["unclassified_rows"] = 1
    elif case == "terminal":
        reit["lifecycle"]["cash_inflows"].pop()
    elif case == "fees":
        reit["assumptions"]["fee_source"] = "费用未核"
    elif case == "expired":
        reit["quote"]["timestamp"] = "2026-10-15T08:00:00Z"
    elif case == "backup":
        reit["quote"]["status"] = "fallback_yahoo_observed_quote_not_trade_validation"
    elif case == "bad_pv":
        reit["lifecycle"]["hurdle_prices"]["0.07"]["price"] *= 10
    else:
        reit["lifecycle"]["hurdle_prices"]["0.07"]["price"] = None
    q = reit_coverage(reit)
    assert reit["status"] == "conditional" and q["grade"] == "C" and q["missing"] and not q["selected_route"]


@pytest.mark.parametrize("product", ["etf", "reit"])
def test_export_fields_unchanged(product, etf, reit):
    from tests.test_export_common import inputs, project_edited
    case = inputs(product)
    expected = project_edited(case)
    case["raw"]["quality"] = etf.quality if product == "etf" else reit["quality"]
    actual = project_edited(case)
    assert set(actual) == set(expected) and "quality" not in actual
    assert actual[product] == expected[product]


@pytest.mark.parametrize("code", ["159655", "159021", "510300"])
def test_foreign_fund_payload_discarded(code, monkeypatch):
    from types import SimpleNamespace
    wrong = dict(FCODE="008702", INDEXCODE="AU9999")
    provider = EtfProvider(SimpleNamespace(get_json=lambda *a, **kw: SimpleNamespace(payload={"Datas": wrong})))
    monkeypatch.setattr(provider, "_fund_profile_html", lambda k: {"FCODE": k})
    result = original_profile(provider, code)
    assert result["FCODE"] == code and "INDEXCODE" not in result
    assert "其他基金代码" in result["profile_fallback"]["reason"]
