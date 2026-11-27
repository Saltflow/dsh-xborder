"""Chart contract: Python owns semantics; the client only formats and draws."""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from types import SimpleNamespace

from xborder.charts import SCHEMA_VERSION, _value_kind_for, build_charts
from xborder.cli import _bundle_json

from tests.test_workbench import bundle as regular_bundle


def contract(research=None):
    return _bundle_json(research or regular_bundle())["charts"]


def test_statement_contract_exposes_value_and_operating_series_without_client_math():
    charts = contract()
    assert charts["schema_version"] == SCHEMA_VERSION
    assert charts["valuation_basis"] == "model"
    assert charts["semantics"]["value_kind"] == "equity"
    assert charts["semantics"]["comparable"] is True
    valuation = charts["valuation"]
    assert valuation["available"] is True
    assert valuation["default_available"] is True
    assert valuation["default_rate"] == 0.07
    assert set(valuation["rates"]) == {0.05, 0.07, 0.09}
    for scenario in ("low", "base", "high"):
        values = valuation["scenarios"][scenario]["values"]
        assert set(values) == {"0.05", "0.07", "0.09"}
        assert all(point["quote"] is not None and point["status"] == "ok"
                   for point in values.values())
    operating = charts["operating"]
    assert operating["available"] is True
    metrics = {metric["key"]: metric for metric in operating["metrics"]}
    assert "net_income" in metrics and "revenue" in metrics
    assert metrics["net_income"]["history"] and metrics["net_income"]["forecast"]["base"]
    assert operating["selected"] in metrics
    assert charts["composition"]["available"] is False
    json.dumps(charts, allow_nan=False)


def test_forecast_points_keep_period_dates_and_currency_units():
    charts = contract()
    point = charts["operating"]["metrics"][0]["forecast"]["base"][0]
    assert point["period_start"] and point["period_end"]
    if point["elapsed_period_days"] is not None:
        assert point["elapsed_period_days"] > 0
    assert charts["operating"]["metrics"][0]["unit"].startswith("CNY")
    research = deepcopy(regular_bundle())
    research.target.company = SimpleNamespace(
        **{**research.target.company.__dict__,
           "financial_currency": "USD", "price_currency": "HKD", "is_etf": False}
    )
    foreign = build_charts(research)
    assert foreign["currency"] == {"price": "HKD", "financial": "USD"}
    assert foreign["operating"]["metrics"][0]["unit"].startswith("USD")


def test_bank_contract_derives_forecast_roe_from_projection_equity():
    for kind, sector, financial in (
        ("bank", "financial", True),
        ("insurance", "financial", True),
    ):
        charts = contract(regular_bundle(kind=kind, sector=sector, financial=financial))
        metrics = {metric["key"]: metric for metric in charts["operating"]["metrics"]}
        assert "roe" in metrics
        assert metrics["roe"]["history_comparable"] is True
        forecast = metrics["roe"]["forecast"]["base"]
        assert len(forecast) == 7
        assert all(point["value"] is not None for point in forecast)
        assert all(point["period_start"] and point["period_end"] for point in forecast)
        assert forecast[0]["year"] == 2027


def test_coal_contract_keeps_dps_and_fcf_as_separate_metrics():
    research = regular_bundle(kind="coal")
    charts = contract(research)
    metrics = {metric["key"]: metric for metric in charts["operating"]["metrics"]}
    assert "dps" in metrics
    for metric in metrics.values():
        assert metric["history_comparable"] is False
        assert metric["history_note"]
    assert charts["composition"]["available"] is True


def test_composition_uses_main_valuation_as_reference():
    research = deepcopy(regular_bundle())
    main = research.valuations["base"].hurdle_prices[0.07]
    research.workbench = {
        "business": {
            "parts": [{"label": "A", "values": {"base": 2.0}}],
            "prices": {"base": 2.0},
            "hurdle": 0.07,
            "financial_currency": "CNY",
        }
    }
    composition = build_charts(research)["composition"]
    assert composition["reported_total"] == main
    assert composition["card_total"] == 2.0
    assert composition["reconciled"] is False
    assert composition["difference"] == 2.0 - main
    assert "不一致" in composition["note"]


def test_composition_without_reference_is_unchecked_not_reconciled():
    research = deepcopy(regular_bundle())
    research.workbench = {
        "business": {
            "parts": [{"label": "A", "values": {"base": 2.0}}],
            "prices": {"base": 2.0},
            "hurdle": 0.07,
            "financial_currency": "CNY",
        }
    }
    # Remove the same-rate main value so the contract must not call this reconciled.
    research.valuations["base"].hurdle_prices.pop(0.07, None)
    composition = build_charts(research)["composition"]
    assert composition["reported_total"] is None
    assert composition["reconciled"] is None
    assert composition["difference"] is None
    assert "缺少" in composition["note"]


def test_mixed_scenario_value_kinds_are_marked_not_comparable():
    research = deepcopy(regular_bundle(kind="coal"))
    research.valuations["high"].projection.cash_flow_basis = "fcff"
    research.valuations["high"].projection.terminal_mode = "coal_finite"
    charts = build_charts(research)
    assert charts["semantics"]["value_kind"] == "mixed"
    assert charts["semantics"]["comparable"] is False
    kinds = {scenario["value_kind"] for scenario in charts["valuation"]["scenarios"].values()}
    assert kinds == {"dividend_pv", "equity"}


def test_etf_without_fiscal_years_does_not_crash_and_keeps_reason():
    target = SimpleNamespace(
        company=SimpleNamespace(is_etf=True, price_currency="CNY", financial_currency="CNY"),
        years=[],
        current_price=3.0,
        current_price_date=date(2026, 11, 27),
        first=None,
        latest=None,
    )
    research = SimpleNamespace(
        target=target,
        valuations={},
        valuation_basis="unavailable",
        driver_model={"profile": "etf", "status": "unavailable", "reason": "指数资料不足"},
        workbench={},
        industry={},
        etf_metrics={"annual": [{"year": 2025, "pe": 10.0, "roe": 0.12}]},
        hurdles={"buy": 0.07, "sell": 0.05, "sensitivity": 0.09, "grid": [0.05, 0.07, 0.09]},
        forecast_years=7,
        model_failure=["指数资料不足"],
    )
    charts = build_charts(research)
    assert charts["windows"]["history_years"] == 0
    assert charts["windows"]["first_fiscal"] is None
    assert charts["semantics"]["value_kind"] == "unavailable"
    assert charts["valuation"]["available"] is False
    assert "指数资料不足" in charts["valuation"]["reason"]
    assert charts["operating"]["available"] is True
    assert charts["operating"]["metrics"][0]["history"]
    json.dumps(charts, allow_nan=False)


def test_default_rate_unavailable_is_explicit():
    research = deepcopy(regular_bundle())
    research.valuations["base"].hurdle_prices_quote.pop(0.07, None)
    charts = build_charts(research)
    assert charts["valuation"]["default_available"] is False
    point = charts["valuation"]["scenarios"]["base"]["values"]["0.07"]
    assert point["status"] == "unavailable" and point["quote"] is None


def test_unavailable_bundle_keeps_original_reason_and_no_values():
    research = deepcopy(regular_bundle())
    research.valuations = {}
    research.valuation_basis = "unavailable"
    research.driver_model = {"profile": "coal", "status": "unavailable", "reason": "缺少同日储量"}
    research.model_failure = ["缺少同日储量"]
    charts = build_charts(research)
    assert charts["valuation"]["available"] is False
    assert charts["valuation"]["scenarios"] == {}
    assert "缺少同日储量" in charts["valuation"]["reason"]
    assert charts["operating"]["available"] is False
    assert charts["composition"]["available"] is False
    json.dumps(charts, allow_nan=False)


def test_sources_are_taken_from_selected_model_inputs_only():
    # A statement model must not inherit sources from an unrelated oil panel.
    statement = deepcopy(regular_bundle())
    statement.industry = {"profile": "statement", "tier2": {
        "oil_disclosures": {"sources": {"reserve": "https://example.test/oil"}},
    }}
    assert build_charts(statement)["sources"] == []
    # Mineral sources come from the dated plan used by the model, not the raw
    # disclosure object (which can contain later publications).
    mineral = deepcopy(regular_bundle())
    mineral.driver_model = {"profile": "mineral_mining", "status": "ok"}
    mineral.valuations["base"].projection.bridge["mineral_reserve_inputs"] = {
        "deposits": [{"reserves": [{"source": "https://example.test/mineral"}]}],
    }
    assert build_charts(mineral)["sources"] == ["https://example.test/mineral"]
    # Plain text containing "http" is not a source URL.
    oil = deepcopy(regular_bundle())
    oil.driver_model = {"profile": "oil_gas", "status": "ok"}
    oil.valuations["base"].projection.bridge["oil_reserves"] = {
        "sources": {"debug_note": "http timeout", "reserve":
                    "https://example.test/oil-disclosure"},
    }
    assert build_charts(oil)["sources"] == ["https://example.test/oil-disclosure"]


def test_dps_basis_is_dividend_pv_even_for_exhaustible_assets():
    projection = SimpleNamespace(cash_flow_basis="dps", terminal_mode="exhaustible")
    assert _value_kind_for(projection, "oil_gas")[0] == "dividend_pv"
    projection = SimpleNamespace(cash_flow_basis="fcfe", terminal_mode="exhaustible")
    assert _value_kind_for(projection, "oil_gas")[0] == "equity"


def test_mineral_sources_use_the_dated_plan_not_future_disclosures():
    from tests.test_mineral_disclosures import mine_plan

    plan = mine_plan("2099.HK", "2026-08-13")
    research = deepcopy(regular_bundle())
    research.driver_model = {"profile": "mineral_mining", "status": "ok"}
    research.valuations["base"].projection.bridge["mineral_reserve_inputs"] = plan
    from xborder.industry import curated_company_entry
    raw = curated_company_entry("2099.HK")["mineral_disclosures"]
    sources = build_charts(research)["sources"]
    import re
    pattern = re.compile(r"https?://[^\s'\"<>）)；;，]+")
    plan_urls = {url.rstrip(".,;:)]}") for url in pattern.findall(json.dumps(plan))}
    raw_urls = {url.rstrip(".,;:)]}") for url in pattern.findall(json.dumps(raw))}
    future_urls = raw_urls - plan_urls
    assert future_urls, "fixture should contain a later disclosure"
    assert future_urls.isdisjoint(sources)


def test_valuation_error_is_used_before_generic_failure_text():
    research = deepcopy(regular_bundle())
    research.valuations = {}
    research.valuation_basis = "unavailable"
    research.driver_model = {
        "profile": "statement", "status": "unavailable",
        "valuation_error": "情景 DCF 不适用：折现率低于终值增长",
    }
    research.model_failure = ["现金流路径取决于模型假设"]
    charts = build_charts(research)
    assert "折现率低于终值增长" in charts["valuation"]["reason"]


def test_default_rate_without_base_scenario_is_not_available():
    research = deepcopy(regular_bundle())
    del research.valuations["base"]
    charts = build_charts(research)
    assert charts["valuation"]["default_available"] is False


def test_overflowing_composition_is_unavailable_and_json_safe():
    research = deepcopy(regular_bundle())
    research.workbench = {"business": {
        "parts": [{"label": "A", "values": {"base": 1e308}},
                  {"label": "B", "values": {"base": 1e308}}],
        "prices": {"base": 1e308},
        "hurdle": 0.07,
        "financial_currency": "CNY",
    }}
    composition = build_charts(research)["composition"]
    assert composition["available"] is False
    assert "超出" in composition["reason"]
    json.dumps(build_charts(research), allow_nan=False)


def test_contract_includes_result_id_and_windows_for_traceability():
    charts = contract()
    assert charts["result_id"]
    windows = charts["windows"]
    assert windows["forecast_years"] == 7
    assert windows["history_years"] >= 3
    assert isinstance(windows["valuation_date"], str) and windows["valuation_date"]
    assert isinstance(charts["sources"], list)
