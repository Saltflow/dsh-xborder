from __future__ import annotations

import json
from datetime import date

import pytest
from xborder.cache import Cache
from xborder.cli import main
from xborder.diagnostics import growth_diagnostics
from xborder.events import CorporateEvent, EventSet, load_events, save_events
from xborder.models import (
    Assumptions,
    Company,
    CompanyHistory,
    FiscalYear,
)
from xborder.providers.eastmoney import (
    HK_BALANCE,
    HK_CASHFLOW,
    HK_INCOME,
    EastmoneyProvider,
)
from xborder.valuation import classify_price, derive_assumptions, evaluate, project


def company(sector: str = "generic", price_currency: str = "CNY") -> Company:
    return Company(
        key="TEST.SS",
        name="Test",
        name_en="Test",
        market="A",
        exchange="SSE",
        sector=sector,
        subsector="test",
        financial_currency="CNY",
        price_currency=price_currency,
        fiscal_year_end="12-31",
        yahoo="TEST.SS",
        description="test",
    )


def financial_history(missing_revenue: bool = False) -> CompanyHistory:
    years = []
    for index in range(7):
        year = 2019 + index
        revenue = None if missing_revenue else 100.0 + index * 10
        net_income = 12.0 + index
        equity = 150.0 + index * 5
        years.append(
            FiscalYear(
                year=year,
                period_end=date(year, 12, 31),
                currency="CNY",
                revenue=revenue,
                net_income=net_income,
                eps=net_income / 10.0,
                bvps=equity / 10.0,
                equity=equity,
                shares=10.0,
                roe=net_income / equity,
                net_margin=net_income / revenue if revenue else None,
                fcf_conversion=None,
            )
        )
    return CompanyHistory(
        company=company("financial"),
        years=years,
        market={},
        current_price=10.0,
        current_price_date=date(2026, 11, 7),
        current_price_fin=10.0,
        fx_current=1.0,
        current_shares=10.0,
    )


def generic_history() -> CompanyHistory:
    years = []
    for index in range(7):
        year = 2019 + index
        revenue = 100.0 + index * 10
        net_income = revenue * 0.12
        years.append(
            FiscalYear(
                year=year,
                period_end=date(year, 12, 31),
                currency="CNY",
                revenue=revenue,
                net_income=net_income,
                eps=net_income / 10.0,
                bvps=(100 + index * 10) / 10.0,
                equity=100 + index * 10,
                shares=10.0,
                cfo=net_income,
                capex=0.0,
                debt=0.0,  # Explicit debt-free arithmetic fixture.
                cash=0.0,  # Explicit synthetic balance for arithmetic tests.
                dps=0.0,
                roe=net_income / (100 + index * 10),
                net_margin=0.12,
                fcf_conversion=1.0,
            )
        )
    return CompanyHistory(
        company=company("generic"),
        years=years,
        market={},
        current_price=10.0,
        current_price_date=date(2026, 11, 7),
        current_price_fin=10.0,
        fx_current=1.0,
        current_shares=10.0,
    )


def test_a1_quote_prices_are_converted_from_financial_currency():
    history = generic_history()
    history.company = company("generic", "HKD")
    for year in history.years:
        year.dps = year.eps * 0.4
        year.payout = 0.4
    history.current_price = 21.465
    history.fx_current = 0.9
    history.current_price_fin = 21.465 * 0.9
    assumptions = derive_assumptions(history, __import__("xborder.config", fromlist=["Settings"]).Settings())
    base = evaluate(history, assumptions, __import__("xborder.config", fromlist=["Settings"]).Settings())["base"]
    assert base.buy_price_quote == pytest.approx(base.hurdle_prices[0.07] / 0.9)
    assert base.zone in {"buy", "hold", "sell"}
    assert base.current_price_fin == pytest.approx(21.465 * 0.9)
    # The same nominal price compared in the wrong currency gives the wrong
    # side of the hurdle; the contract must convert first.
    assert classify_price(19.3185, 20.335, 22.0)[0] == "buy"
    assert classify_price(21.465, 20.335, 21.0)[0] == "sell"


def test_a2_stale_cache_is_marked_and_offline_does_not_network(tmp_path):
    cache = Cache(tmp_path, offline=True)
    key = cache._key("https://example.com", None)
    cache._write(key, "https://example.com", None, {"x": 1})
    envelope = tmp_path / f"{key}.cache.json"
    doc = json.loads(envelope.read_text(encoding="utf-8"))
    doc["meta"]["retrieved_at"] = "2000-01-01T00:00:00+00:00"
    envelope.write_text(json.dumps(doc), encoding="utf-8")
    response = cache.get_json("https://example.com")
    assert response.from_cache is True
    assert response.stale is True


def test_a2_expired_cache_triggers_network_refresh(tmp_path):
    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"fresh": True}

    cache = Cache(tmp_path)
    key = cache._key("https://example.com/live", None)
    cache._write(key, "https://example.com/live", None, {"fresh": False})
    envelope = tmp_path / f"{key}.cache.json"
    doc = json.loads(envelope.read_text(encoding="utf-8"))
    doc["meta"]["retrieved_at"] = "2000-01-01T00:00:00+00:00"
    envelope.write_text(json.dumps(doc), encoding="utf-8")
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        return FakeResponse()

    cache.session.get = fake_get
    response = cache.get_json("https://example.com/live")
    assert calls == [1]
    assert response.from_cache is False
    assert response.stale is False


def test_a3_financial_missing_revenue_degrades_not_crashes():
    from dataclasses import replace
    history = financial_history(missing_revenue=True)
    history.company = replace(history.company, subsector="insurance")
    assumptions = derive_assumptions(
        history,
        __import__("xborder.config", fromlist=["Settings"]).Settings(),
    )
    assert assumptions.sector == "financial"
    assert assumptions.diagnostics["status"] == "not_applicable"
    result = evaluate(
        history,
        assumptions,
        __import__("xborder.config", fromlist=["Settings"]).Settings(),
    )["base"]
    assert result.hurdle_prices[0.07] > 0


def test_a3_one_year_history_does_not_crash_diagnostics():
    history = generic_history()
    history.years = history.years[-1:]
    diagnostics = growth_diagnostics(history)
    assert diagnostics["status"] == "missing_growth"
    assert diagnostics["base_growth"] is None


def test_a3_nonfinancial_missing_revenue_is_structured_error():
    history = generic_history()
    for year in history.years:
        year.revenue = None
    settings = __import__("xborder.config", fromlist=["Settings"]).Settings()
    assumptions = derive_assumptions(history, settings)
    assert assumptions.base == {}
    assert any(c["code"] == "A04" for c in assumptions.diagnostics["caveats"])
    assert evaluate(history, assumptions, settings) == {}


def test_a4_buyback_consumes_equity_and_is_not_free():
    history = financial_history()
    assumptions = Assumptions(
        sector="financial",
        base={"roe": 0.1, "payout": 0.0, "terminal_pb": 1.0},
        low={"roe": 0.08, "payout": 0.0, "terminal_pb": 0.8},
        high={"roe": 0.12, "payout": 0.0, "terminal_pb": 1.2},
        fixed={"buyback": 0.1, "buyback_price_fin": 15.0, "forecast_years": 7.0},
    )
    no_buyback = Assumptions(
        sector="financial",
        base=dict(assumptions.base),
        low=dict(assumptions.low),
        high=dict(assumptions.high),
        fixed={"buyback": 0.0, "buyback_price_fin": 15.0, "forecast_years": 7.0},
    )
    with_buyback = project(history, assumptions, "base")
    without = project(history, no_buyback, "base")
    assert with_buyback.years[0].shares < without.years[0].shares
    assert with_buyback.years[0].equity < without.years[0].equity


def test_a5_event_bridge_only_uses_reviewed_quantified_currency_matched_events():
    history = generic_history()
    event = CorporateEvent(
        event_id="ae1",
        type="acquisition",
        close_date=date(2025, 6, 30),
        target="Acquired",
        acquired_revenue=20.0,
        currency="CNY",
        consolidation_months=6,
        status="reviewed",
        confidence="high",
    )
    events = EventSet("TEST.SS", [event])
    bridge = events.organic_bridge(history)
    assert bridge["available"] is True
    assert bridge["rows"][-1]["organic_revenue"] == pytest.approx(150.0)  # 160 - 20*6/12
    diagnostics = growth_diagnostics(history, events)
    assert diagnostics["organic_available"] is True


def test_a5_profit_only_event_is_not_complete_and_not_adjustable():
    event = CorporateEvent(
        event_id="ae2",
        type="acquisition",
        close_date=date(2025, 6, 30),
        acquired_net_income=10.0,
        currency="CNY",
        consolidation_months=12,
        status="reviewed",
    )
    events = EventSet("TEST.SS", [event])
    assert event.revenue_complete is False
    assert event.data_complete is False
    assert events.has_unquantified_acquisition is True
    assert events.organic_bridge(generic_history())["available"] is False


def test_a6_event_import_is_merge_and_preserves_old_on_all_invalid(tmp_path):
    first = EventSet(
        "TEST.SS",
        [
            CorporateEvent(
                event_id="a1",
                type="acquisition",
                close_date=date(2025, 1, 1),
                target="A",
                status="reviewed",
            )
        ],
    )
    save_events(first, tmp_path)
    second = EventSet(
        "TEST.SS",
        [
            CorporateEvent(
                event_id="a2",
                type="acquisition",
                close_date=date(2025, 1, 1),
                target="B",
                status="reviewed",
            )
        ],
    )
    save_events(second, tmp_path)
    assert len(load_events("TEST.SS", tmp_path).events) == 2
    assert not list(tmp_path.glob(".*.tmp"))

    old_before = (tmp_path / "TEST.SS.yaml").read_text(encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text('[{"event_id":"bad","type":"not-a-type"}]', encoding="utf-8")
    code = main(["events-import", "TEST.SS", str(bad), "--out", str(tmp_path)])
    assert code == 2
    assert (tmp_path / "TEST.SS.yaml").read_text(encoding="utf-8") == old_before


def test_a7_python_metrics_use_ttm_for_current_pe():
    history = generic_history()
    history.ttm_net_income = 40.0
    history.current_shares = 10.0
    history.current_price_fin = 20.0
    history.years[-1].eps = 2.0
    from xborder.history import peer_metrics

    metrics = peer_metrics(history)
    # TTM EPS = 4, not annual EPS = 2.
    assert metrics["current_pe"] == pytest.approx(5.0)
    assert metrics["basis"] == "ttm_net_income"


def test_a8_cache_hash_mismatch_is_a_miss(tmp_path):
    cache = Cache(tmp_path)
    cache._write("k", "https://example.com", None, {"price": 10})
    envelope = tmp_path / "k.cache.json"
    doc = json.loads(envelope.read_text(encoding="utf-8"))
    doc["payload"]["price"] = 99
    envelope.write_text(json.dumps(doc), encoding="utf-8")
    assert cache._read("k") is None
    manifest = cache.manifest()
    assert any(entry.get("hash_matches") is False for entry in manifest)


def test_a9_hk_insurer_statement_schema_uses_002_fields(tmp_path):
    provider = EastmoneyProvider(Cache(tmp_path))
    insurer = Company(
        key="1339.HK",
        name="PICC",
        name_en="PICC",
        market="HK",
        exchange="HKEX",
        sector="financial",
        subsector="insurance",
        financial_currency="CNY",
        price_currency="HKD",
        fiscal_year_end="12-31",
        yahoo="1339.HK",
        description="test",
        eastmoney="01339.HK",
    )

    def statement(report_name, code, period_end):
        if report_name == HK_INCOME:
            return {
                "002001001": 570.717e9,
                "002014002": 46.207e9,
                "002027002": 1.04,
            }
        if report_name == HK_BALANCE:
            return {"002009999": 308.991e9}
        if report_name == HK_CASHFLOW:
            return {"007004": 13.301e9}
        return {}

    provider._hk_statement = statement
    years, notes = provider._fetch_hk_financial_from_statements(insurer, "01339")
    assert len(years) == 7
    latest = years[-1]
    assert latest.net_income == pytest.approx(46.207e9)
    assert latest.eps == pytest.approx(1.04)
    assert latest.bvps == pytest.approx(308.991e9 / (46.207e9 / 1.04))
    assert latest.payout is None and latest.dps is None  # Cash payments are not ordinary-share DPS.
    assert notes["provider"] == "eastmoney_hk_statements"
