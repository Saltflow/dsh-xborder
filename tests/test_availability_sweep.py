"""Availability fixes retain currencies, periods, refusals and user receipts."""
import json
from dataclasses import replace
from datetime import date

import pytest

from xborder.bank_operating import operating_context, operating_inputs
from xborder.cache import CachedResponse, DataUnavailable
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.diagnostics import growth_diagnostics
from xborder.drivers import build_driver_model
from xborder.growth_basis import annual_sample, recent_sample
from xborder.providers.eastmoney import EastmoneyProvider, HK_INCOME, HK_BALANCE, HK_CASHFLOW, A_SECURITIES_BALANCE, A_MAIN
from xborder.providers.hk_statements import FIELDS, fields, evidence
from xborder.report import render_report
from xborder.valuation import derive_assumptions, evaluate
from tests.bank_fixtures import rows
from tests.test_workbench import bundle


class Source:
    def __init__(self, fault=""):
        self.fault = fault

    def get_json(self, url, params, **kwargs):
        raw = [dict(SECURITY_CODE="00388", REPORT_DATE="2025-12-31", CURRENCY_CODE="HKD",
                    STD_ITEM_CODE="003015002", AMOUNT=17754000000)]
        if self.fault == "currency": raw[0]["CURRENCY_CODE"] = "USD"
        if self.fault == "identity": raw[0]["SECURITY_CODE"] = "00700"
        if self.fault == "conflict": raw.append({**raw[0], "AMOUNT": 1})
        if self.fault == "nan": raw[0]["AMOUNT"] = "nan"
        if params["reportName"] == HK_CASHFLOW:
            raw = [dict(SECURITY_CODE="00388", REPORT_DATE="2025-12-31", STD_ITEM_CODE="003999", AMOUNT=999)]
        return CachedResponse(url, "2026-12-04", 200, {"result": {"data": raw}}, False, "fixture",
                              stale=self.fault == "stale", refresh_failed=self.fault == "refresh_failed")


@pytest.mark.parametrize("template", list(FIELDS))
def test_all_four_observed_layouts_map_parent_profit_and_basic_eps_only(template):
    mapping = FIELDS[template]
    income = {mapping[k]: v for k,v in dict(revenue=100, net_income=15, eps=1.5).items()}
    balance = {mapping["equity"]: 60, mapping["cash"]: 10}
    assert fields(income, balance)[2] == dict(revenue=100, net_income=15, eps=1.5, equity=60, cash=10)
    del income[mapping["net_income"]]
    assert fields(income, balance)[2]["net_income"] is None
    # Group after-tax profit must not silently replace attributable profit.
    income[template+"012999"] = 99
    assert fields(income, balance)[2]["net_income"] is None


@pytest.mark.parametrize("fault", ["identity", "conflict", "nan", "stale", "refresh_failed", "currency"])
def test_raw_statement_invalid_source_refuses(fault):
    with pytest.raises(DataUnavailable):
        statement = EastmoneyProvider(Source(fault))._hk_statement(HK_INCOME, "00388", date(2025,12,31))
        evidence([statement], "HKD")


def test_original_amount_is_not_pc_amount_and_unknown_cashflow_currency_is_withheld():
    provider = EastmoneyProvider(Source())
    income = provider._hk_statement(HK_INCOME, "00388", date(2025,12,31))
    assert income["003015002"] == 17754000000
    evidence([income], "HKD")
    cashflow = provider._hk_statement(HK_CASHFLOW, "00388", date(2025,12,31))
    assert not cashflow and cashflow.evidence["status"] == "rejected"
    assert "单证券单期" in cashflow.evidence["reason"]  # Flat PC-like data cannot satisfy original VALUE_LIST contract.


def exchange_bundle(missing=None):
    b = bundle()
    b.target.company = replace(b.target.company, market="HK", sector="financial", subsector="交易所")
    provider = EastmoneyProvider(None)
    def statement(table, code, end):
        result = {HK_INCOME: {"003001999": 100*(1.03**(end.year-2019)), "003015002": 20, "003027002": 2},
                HK_BALANCE: {"003025999": 100, "003002010": 30}, HK_CASHFLOW: {}}[table]
        if end.year == date.today().year-1:
            result.pop(FIELDS["003"].get(missing), None)
        if table == HK_BALANCE:
            from xborder.providers.hk_statements import Statement
            rows = [dict(STD_ITEM_CODE=c, ITEM_NAME=n, AMOUNT=v) for c, n, v in (
                ("003007010", "银行贷款及透支", 10), ("003007999", "流动负债合计", 10),
                ("003015999", "非流动负债合计", 0))]
            return Statement(result, dict(status="ok", complete=True, currency="CNY",
                table=table, period_end=end.isoformat()), rows)
        return result
    provider._hk_statement = statement
    b.target.years, source = provider._fetch_hk_financial_from_statements(b.target.company, "00388")
    b.target.source_notes.update(source)
    b.assumptions = derive_assumptions(b.target, Settings())
    b.driver_model = build_driver_model(b.target,b.industry,b.assumptions,7)
    b.valuations = evaluate(b.target,b.assumptions,Settings(),b.driver_model,industry_panel=b.industry)
    return replace(b)


def test_exchange_routes_assumptions_to_existing_proxy_and_discloses_missing_cashflow():
    b = exchange_bundle()
    assert b.driver_model["profile"] == "statement" and b.valuations
    assert b.target.latest.cfo is None and "payout" not in b.assumptions.base
    receipt = next(c for c in _bundle_json(b)["caveats"] if c["code"] == "H01")
    assert "cfo" in receipt["user_text"] and receipt["user_text"] in render_report(b)
    b.target.current_shares = None
    b = replace(b)
    assert not _bundle_json(b)["valuations"]


@pytest.mark.parametrize("missing", ["net_income", "equity"])
def test_latest_core_missing_refuses_without_older_normal_price(missing):
    b = exchange_bundle(missing)
    data = _bundle_json(b)
    assert not data["valuations"] and not data["workbench"].get("prices")
    c = next(c for c in data["caveats"] if c["code"] == "H01")
    assert c["action"] == "pause_valuation" and "不沿用上一期" in c["user_text"]
    assert c["user_text"] in render_report(b)


def test_optional_cashflow_does_not_authorize_default_payout_for_insurance():
    b = exchange_bundle()
    b.target.company = replace(b.target.company, key="TEST.HK", subsector="insurance")
    data = _bundle_json(replace(b))
    assert not data["valuations"] and not data["workbench"].get("prices")
    c = next(c for c in data["caveats"] if c["code"] == "H01")
    assert "分红模型所需的披露派息依据" in c["user_text"]


def annual_nim_bundle():
    b = bundle("bank", "financial", True)
    main, income = rows()
    for row in main:
        if not row["REPORT_DATE"].startswith(("2024-12-31", "2025-12-31")):
            row["NET_INTEREST_MARGIN"] = None
    b.industry["tier2"]["operating_inputs"] = operating_inputs(main,income,b.target.current_price_date)
    b.driver_model = build_driver_model(b.target,b.industry,b.assumptions,7)
    b.valuations = evaluate(b.target,b.assumptions,Settings(),b.driver_model,industry_panel=b.industry)
    return replace(b)


def test_annual_nim_prices_without_half_year_fabrication_and_refuses_single_point():
    b = annual_nim_bundle()
    context = operating_context(b.target,b.industry)
    assert context["nim_basis"] == "annual" and context["declining"] is None and b.valuations
    c = next(c for c in _bundle_json(b)["caveats"] if c["code"] == "B04")
    assert c["replacement_input"]["slope_unit"] == "fraction_per_year"
    assert "NIM 为年度频" in c["user_text"] and c["user_text"] in render_report(b)
    b.industry["tier2"]["operating_inputs"]["nim"] = b.industry["tier2"]["operating_inputs"]["nim"][-1:]
    assert operating_context(b.target,b.industry)["status"] == "unavailable"


def test_growth_missing_annual_intervals_are_annualized_and_have_receipts():
    b = bundle()
    h = b.target
    h.years = h.years[-3:]
    h.years[0].revenue, h.years[1].revenue, h.years[2].revenue = 100, None, 121
    h.latest_yoy_revenue = None
    selection = annual_sample(h)
    assert selection["basis"] == "available_interval" and selection["values"] == pytest.approx([.1])
    d = growth_diagnostics(h)
    assert d["base_growth"] == pytest.approx(.1) and d["caveats"][0]["code"] == "G01"
    h.years[0].revenue = None
    assert growth_diagnostics(h)["base_growth"] is None


def test_observed_zero_is_not_a_missing_year_to_bridge_over():
    h = bundle().target
    h.years = h.years[-3:]
    for year, value in zip(h.years, [100, 0, 121]):
        year.revenue = value
    sample = annual_sample(h)
    assert sample["values"] == [-1] and sample["basis"] == "annual"
    h.years[1].revenue = float("nan")
    assert annual_sample(h)["values"] == []


def interval_bundle():
    b = bundle()
    b.target.years[-2].revenue = None
    b.target.latest_yoy_revenue = None
    b.assumptions = derive_assumptions(b.target,Settings())
    b.driver_model = build_driver_model(b.target,b.industry,b.assumptions,7)
    b.valuations = evaluate(b.target,b.assumptions,Settings(),b.driver_model,industry_panel=b.industry)
    return replace(b)


def test_interval_growth_receipt_survives_report_json_and_replay():
    from xborder.workbench import calculate
    b = interval_bundle()
    data = _bundle_json(b)
    c = next(c for c in data["caveats"] if c["code"] == "G01")
    assert c["original_input"]["basis"] == "available_interval"
    assert c["user_text"] in render_report(b)
    replay = calculate(data["workbench"]["recipe"])
    assert any(c["user_text"] == item["user_text"] for item in _bundle_json(replay)["caveats"])


@pytest.mark.parametrize("ending,basis", [("09-30","quarterly_yoy"),("06-30","semiannual_yoy"),("12-31","annual_yoy")])
def test_growth_frequency_selection_requires_same_period_and_dated_sources(ending,basis):
    h = bundle().target
    data = [dict(as_of=f"{y}-{ending}", notice_date=f"{y+1}-01-30", update_date=f"{y+1}-01-30",
                 value=v, origin={}, source="fixture") for y,v in [(2024,100),(2025,110)]]
    h.source_notes["revenue_observations"] = json.dumps(data)
    assert recent_sample(h)["basis"] == basis
    data[-1]["origin"] = {"refresh_failed": True}
    h.source_notes["revenue_observations"] = json.dumps(data)
    assert recent_sample(h)["value"] is None


def test_old_zero_cannot_veto_recent_disclosures_but_in_window_zero_still_blocks():
    h = bundle().target
    rows = [dict(as_of=f"{y}-09-30", notice_date=f"{y}-10-29", value=v, origin={})
            for y, v in [(1992, 0), (2024, 100), (2025, 80)]]
    h.source_notes["revenue_observations"] = json.dumps(rows)
    sample = recent_sample(h)
    assert sample["value"] == pytest.approx(-0.2)
    assert sample["excluded"] == [{"input": rows[0], "reason": "outside_comparison_window"}]
    rows[-2]["value"] = 0
    h.source_notes["revenue_observations"] = json.dumps(rows)
    assert recent_sample(h)["value"] is None


def test_a_broker_routes_balance_by_metadata_without_ticker_table():
    h = bundle().target
    h.company = replace(h.company, subsector="证券", sector="financial")
    provider = EastmoneyProvider(None)
    seen = []
    def report(table, secucode):
        seen.append(table)
        return [dict(REPORT_DATE="2025-12-31", TOTALOPERATEREVE=100, PARENTNETPROFIT=10, EPSJB=1, BPS=10,
                     TOTAL_SHARE=10, TOTAL_PARENT_EQUITY=100, TOTAL_EQUITY=100, MONETARYFUNDS=10)]
    provider._a_report, provider._a_dividends = report, lambda code: {}
    _, source = provider.fetch_a(h.company)
    assert A_MAIN in seen and A_SECURITIES_BALANCE in seen
    assert json.loads(source["balance_sheet"])["template"] == A_SECURITIES_BALANCE
