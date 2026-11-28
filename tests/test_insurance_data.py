"""Quarterly acquisition, as-of evidence and reproducible insurance snapshots."""
from copy import deepcopy
from datetime import date
from types import SimpleNamespace

import pytest
from xborder.cache import Cache, DataUnavailable
from xborder.drivers import build_driver_model
from xborder.industry import _curated_panel, build_industry_panel
from xborder.insurance_data import FIELDS, assemble, segment_observations
from xborder.providers.eastmoney import A_INCOME, EastmoneyProvider
from xborder.valuation import price_for_hurdle
from xborder.workbench import calculate, prepare

from tests.insurance_fixtures import statements
from tests.test_insurance_parts import build, inputs, insurance_bundle

QUOTE = date(2026, 11, 27)


def disclosures():
    h, _ = inputs()
    return deepcopy(_curated_panel(h.company, "insurance")["insurance_disclosures"])


def test_quarters_are_ytd_differences_and_segments_are_labelled_disclosure_ttm():
    income, balance = statements()
    data = assemble(disclosures(), income, balance, {}, QUOTE)
    assert data["status"] == "ok"
    proof = data["ttm_evidence"]["parent"]
    assert [q["period_end"] for q in proof["quarters"]] == ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
    assert [q["value_mm"] for q in proof["quarters"]] == [-176, 12345, 11655, 7817]
    assert data["ttm"]["parent"] == 31641
    assert data["equity_anchor"]["equity"] == 308991e6
    for field in FIELDS[1:]:
        assert data["ttm"][field] == disclosures()["fy"][field] + disclosures()["interim"][field] - disclosures()["prior_interim"][field]
        assert "披露口径 TTM" in data["ttm_evidence"][field]["basis"]
        assert len(data["ttm_evidence"][field]["components"]) == 3
        assert any(field in note for note in data["acquisition_notes"])


def test_complete_segment_quarters_take_priority_over_disclosures():
    income, balance = statements()
    segment = [{**r, **{field: r["PARENT_NETPROFIT"] * 2 for field in FIELDS[1:]}} for r in income]
    data = assemble(disclosures(), income, balance, dict.fromkeys(("property", "life", "health"), segment), QUOTE)
    assert data["status"] == "ok"
    for field in FIELDS[1:]:
        assert data["ttm"][field] == 63282
        assert "最近4Q" in data["ttm_evidence"][field]["basis"]


@pytest.mark.parametrize("index", range(5))
def test_missing_group_quarter_is_unavailable_even_with_annual_and_disclosures(index):
    income, balance = statements()
    missing = income.pop(index)["REPORT_DATE"]
    data = assemble(disclosures(), income, balance, {}, QUOTE)
    assert data["status"] == "unavailable"
    assert "集团季度链" in data["reason"] and missing in data["reason"]


@pytest.mark.parametrize("key,value", [("NOTICE_DATE", None), ("NOTICE_DATE", "2026-11-28"),
    ("UPDATE_DATE", "2026-11-28"), ("REPORT_DATE", "invalid"), ("source", None), ("CURRENCY", "HKD"),
    ("TOTAL_PARENT_EQUITY", None), ("TOTAL_PARENT_EQUITY", float("nan")), ("TOTAL_PARENT_EQUITY", -1)])
def test_latest_equity_cannot_fall_back_to_older_valid_annual(key, value):
    income, balance = statements()
    annual = {**income[1], "TOTAL_PARENT_EQUITY": 200e9}
    balance[0][key] = value
    data = assemble(disclosures(), income, [annual, *balance], {}, QUOTE)
    assert data["status"] == "unavailable" and "权益锚点" in data["reason"]
    assert "equity_anchor" not in data


@pytest.mark.parametrize("key,value", [("NOTICE_DATE", None), ("UPDATE_DATE", "2026-11-28"),
    ("CURRENCY", "HKD"), ("PARENT_NETPROFIT", float("nan"))])
def test_group_income_requires_dated_numeric_cny_quarters(key, value):
    income, balance = statements()
    income[2][key] = value
    data = assemble(disclosures(), income, balance, {}, QUOTE)
    assert data["status"] == "unavailable" and "2026-03-31" in data["reason"]


@pytest.mark.parametrize("mutation", ["source", "late", "period", "field"])
def test_disclosure_fallback_requires_all_sources_dates_and_same_endpoint(mutation):
    data = disclosures()
    if mutation == "source":
        del data["sources"]["prior_interim"]
    elif mutation == "late":
        data["periods"]["prior_interim"]["published"] = "2027-01-01"
    elif mutation == "period":
        data["periods"]["interim"]["period_end"] = "2026-06-30"
    else:
        del data["interim"]["health"]
    result = assemble(data, *statements(), {}, QUOTE)
    assert result["status"] == "unavailable" and "health" in result["reason"]


def test_segment_mapping_rejects_ifrs_and_premium_and_preserves_latest_line_date():
    common = dict(REPORT_DATE="2026-09-30", CURRENCY_CODE="CNY", ACCOUNT_STANDARD="大陆会计准则",
                  NOTICE_DATE="2026-10-30", UPDATE_DATE="2026-10-30", source="synthetic")
    rows = [{**common, "ITEM_NAME": "净利润", "AMOUNT": 10e6},
            {**common, "ITEM_NAME": "保险服务收入", "AMOUNT": 100e6, "NOTICE_DATE": "2026-11-28"},
            {**common, "ITEM_NAME": "毛承保保费及保单费收入", "AMOUNT": 200e6},
            {**common, "ITEM_NAME": "承保利润", "AMOUNT": 5e6, "ACCOUNT_STANDARD": "国际会计准则"}]
    parsed = segment_observations(rows, "property")[0]
    assert parsed["property_revenue"] == 100e6 and "underwriting" not in parsed
    assert parsed["NOTICE_DATE"] == "2026-11-28"
    rows[1]["NOTICE_DATE"] = None
    assert segment_observations(rows, "property")[0]["NOTICE_DATE"] is None


def test_provider_cache_online_offline_refresh_and_automatic_panel(tmp_path, monkeypatch):
    income, balance = statements()
    calls = []
    def get(url, *, params, **kwargs):
        calls.append(deepcopy(params))
        report = params["reportName"]
        if report == A_INCOME:
            rows = income
        elif report == "RPT_F10_FINANCE_IBALANCE":
            rows = balance
        else:
            code = "02328" if "02328" in params["filter"] else "01339"
            rows = [{"SECURITY_CODE": code, "ORG_CODE": "fixture-org"}]
        payload = {"result": {"pages": 1, "data": rows}}
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: payload)
    cache = Cache(tmp_path)
    monkeypatch.setattr(cache.session, "get", get)
    h, _ = inputs()
    online = build_industry_panel(h, [], EastmoneyProvider(cache))["tier2"]["insurance_disclosures"]
    assert len(calls) == 4 and online["status"] == "ok"
    offline = Cache(tmp_path, offline=True)
    monkeypatch.setattr(offline.session, "get", lambda *a, **k: pytest.fail("offline must not use network"))
    replay = EastmoneyProvider(offline).insurance_financials(h.company, disclosures(), QUOTE)
    assert replay == online
    assert all(row["from_cache"] for row in offline.manifest())
    balance[0]["TOTAL_PARENT_EQUITY"] = 335973e6
    cache.force = True
    refreshed = EastmoneyProvider(cache).insurance_financials(h.company, disclosures(), QUOTE)
    assert len(calls) == 8 and refreshed["equity_anchor"]["equity"] == 335973e6
    empty = EastmoneyProvider(Cache(tmp_path / "empty", offline=True)).insurance_financials(h.company, disclosures(), QUOTE)
    assert empty["status"] == "unavailable" and "offline cache miss" in empty["reason"]


def test_provider_rejects_mixed_issuer_in_response(tmp_path, monkeypatch):
    provider = EastmoneyProvider(Cache(tmp_path))
    monkeypatch.setattr(provider.cache, "get_json", lambda *a, **k: SimpleNamespace(
        payload={"result": {"data": [{"ORG_CODE": "wrong-issuer"}]}}, sha256="fixture"))
    with pytest.raises(DataUnavailable, match="不一致的发行人"):
        provider.insurance_rows(A_INCOME, "ORG_CODE", "fixture-org")


def test_newest_equity_drives_roe_and_old_annual_equity_is_not_used():
    b = insurance_bundle()
    original = b.valuations["base"].hurdle_prices[.07]
    b.target.latest.equity, b.target.latest.filing_date = None, None
    data = b.industry["tier2"]["insurance_disclosures"]
    data["equity_anchor"]["equity"] = 335973e6
    b.driver_model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    p = b.driver_model["projections"]["base"]
    assert p.bridge["annual_path"][0]["roe"] == pytest.approx(31641 / 335973)
    assert p.years[0].net_income == pytest.approx(31641e6)
    assert price_for_hurdle(p, .07) < original
    replay = calculate(prepare(b)["recipe"])
    assert replay.valuations["base"].projection.years == p.years
    assert replay.valuations["base"].projection.bridge["insurance_parts"]["ttm_evidence"] == data["ttm_evidence"]


def test_projection_collects_all_failed_scenarios_with_year_and_input():
    model = build({"low.pc_cor": [1, 8], "high.payout": [0, 0, 1.01]})
    assert model["status"] == "unavailable"
    assert [f["scenario"] for f in model["failed_scenarios"]] == ["low", "high"]
    assert "第 2 年（2028）" in model["failed_scenarios"][0]["reason"]
    assert "第 3 年（2029）" in model["failed_scenarios"][1]["reason"]
    assert all("期初权益=" in f["reason"] and "参数=" in f["reason"] for f in model["failed_scenarios"])
    assert "ValueError" in model["reason"] and "集团合计亏损" in model["reason"]
