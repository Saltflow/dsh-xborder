"""A-share ETF support: code detection, 7-year history scenarios, valuation."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest
from xborder import cli
from xborder.autoprovider import AutoProvisioner
from xborder.cache import Cache, DataUnavailable
from xborder.config import Settings
from xborder.models import CompanyHistory
from xborder.pipeline import build_bundle
from xborder.providers.etf import EtfProvider
from xborder.report import render_report
from xborder.repository import ResearchRepository
from xborder.universe import (
    etf_listing_key,
    is_a_share_etf_code,
    normalize_etf_code,
)

from tests.test_driver_models import company as driver_company


def etf_company():
    return replace(
        driver_company("510880.SS", "fund", "index_etf"),
        name="红利ETF华泰柏瑞",
        instrument_type="etf",
        financial_currency="CNY",
        price_currency="CNY",
    )


def etf_history(price: float = 3.36) -> CompanyHistory:
    return CompanyHistory(
        company=etf_company(),
        years=[],
        market={},
        current_price=price,
        current_price_date=date(2026, 11, 12),
        current_price_fin=price,
        fx_current=1.0,
    )


def test_a_share_etf_code_detection_and_keys() -> None:
    for raw in ("510880", "512810", "159915", "588000", "510300.SS"):
        assert is_a_share_etf_code(raw), raw
    for raw in ("600036", "000001", "161725", "508091", "601088.SS"):
        assert not is_a_share_etf_code(raw), raw
    assert normalize_etf_code("510880.SS") == "510880"
    assert etf_listing_key("510880") == "510880.SS"
    assert etf_listing_key("159915") == "159915.SZ"


def test_autoprovider_builds_etf_company(monkeypatch) -> None:
    monkeypatch.setattr(
        EtfProvider,
        "fund_profile",
        lambda self, code: {
            "FCODE": code,
            "SHORTNAME": "红利ETF华泰柏瑞",
            "FTYPE": "指数型-股票",
            "INDEXCODE": "000015",
            "INDEXNAME": "上证红利指数",
        },
    )
    provisioner = AutoProvisioner(Cache(offline=True))
    company, peers = provisioner.provision("510880")
    assert peers == []
    assert company.is_etf
    assert company.key == "510880.SS"
    assert company.sector == "fund"
    assert company.subsector == "index_etf"
    assert company.eastmoney == "510880.SH"


def test_etf_provider_builds_three_scenarios_from_seven_years(monkeypatch) -> None:
    provider = EtfProvider(Cache(offline=True))
    monkeypatch.setattr(
        provider,
        "fund_profile",
        lambda code: {"FCODE": code, "INDEXCODE": "000300", "INDEXNAME": "沪深300指数"},
    )
    pe_by_year = {2019: 10.0, 2020: 12.0, 2021: 8.0, 2022: 14.0, 2023: 9.0, 2024: 11.0, 2025: 13.0}
    rows = []
    for year, pe in pe_by_year.items():
        for offset in range(70):
            rows.append(
                {
                    "date": date(year, 1, 1) + timedelta(days=offset),
                    "close": 1000.0,
                    "pe": pe,
                    "pb": 1.0,
                    "roe": 0.1,
                }
            )
    rows.append(
        {
            "date": date(2026, 11, 12),
            "close": 1000.0,
            "pe": 10.0,
            "pb": 1.0,
            "roe": 0.1,
        }
    )
    monkeypatch.setattr(provider, "_index_history", lambda index_code: rows)
    monkeypatch.setattr(provider, "_index_dividend_yield", lambda index_code: 0.04)

    metrics = provider.fetch_index_metrics(etf_company())
    assert metrics["index_code"] == "000300"
    assert metrics["years"] == [2019, 2020, 2021, 2022, 2023, 2024, 2025]
    assert metrics["bands"]["pe"]["low"] == pytest.approx((8.0 + 9.0) / 2)
    assert metrics["bands"]["pe"]["mid"] == pytest.approx(11.0)
    assert metrics["bands"]["pe"]["high"] == pytest.approx((13.0 + 14.0) / 2)
    assert len(metrics["annual"]) == 7
    assert metrics["scenarios"]["base"]["pe"] == pytest.approx(11.0)
    assert metrics["scenarios"]["low"]["roe"] == pytest.approx(
        metrics["bands"]["roe"]["low"]
    )
    assert metrics["scenarios"]["low"]["terminal_growth"] == pytest.approx(0.01)
    assert metrics["scenarios"]["base"]["terminal_growth"] == pytest.approx(0.025)


def test_etf_provider_rejects_short_history(monkeypatch) -> None:
    provider = EtfProvider(Cache(offline=True))
    monkeypatch.setattr(
        provider,
        "fund_profile",
        lambda code: {"FCODE": code, "INDEXCODE": "000300"},
    )
    rows = [
        {"date": date(year, 1, 1), "close": 1000.0, "pe": 10.0, "pb": 1.0, "roe": 0.1}
        for year in (2023, 2024, 2025)
    ]
    monkeypatch.setattr(provider, "_index_history", lambda index_code: rows)
    monkeypatch.setattr(provider, "_index_dividend_yield", lambda index_code: 0.04)
    with pytest.raises(DataUnavailable, match="完整年度"):
        provider.fetch_index_metrics(etf_company())


def _scenario_metrics() -> dict:
    annual = [
        {
            "year": year,
            "close": 1000.0,
            "pe": pe,
            "pb": 1.0,
            "roe": 0.1,
            "eps": 1000.0 / pe,
            "price_return": 0.01,
            "pe_change": 0.01,
            "eps_change": 0.0,
        }
        for year, pe in zip(
            (2019, 2020, 2021, 2022, 2023, 2024, 2025),
            (10.0, 11.0, 9.0, 12.0, 10.5, 9.5, 12.5),
        )
    ]
    return {
        "fund_code": "510880",
        "fund_name": "红利ETF华泰柏瑞",
        "fund_type": "指数型-股票",
        "index_code": "000015",
        "index_name": "上证红利指数",
        "pe": 10.0,
        "pb": 1.0,
        "roe": 0.1,
        "eps_index": 100.0,
        "dividend_yield": 0.04,
        "payout": 0.4,
        "as_of": "2026-11-12",
        "source": "synthetic",
        "years": [2019, 2020, 2021, 2022, 2023, 2024, 2025],
        "annual": annual,
        "bands": {
            "pe": {"low": 9.5, "mid": 10.5, "high": 12.0, "years": []},
            "pb": {"low": 0.9, "mid": 1.0, "high": 1.1, "years": []},
            "eps_growth": {"low": -0.05, "mid": 0.05, "high": 0.15},
        },
        "scenarios": {
            "low": {"pe": 9.5, "pb": 0.9, "eps_growth": -0.05},
            "base": {"pe": 10.5, "pb": 1.0, "eps_growth": 0.05},
            "high": {"pe": 12.0, "pb": 1.1, "eps_growth": 0.15},
        },
        "decomposition": {
            "periods": 6,
            "price_cagr": 0.02,
            "pe_cagr": 0.01,
            "eps_cagr": 0.009,
            "valuation_effect": 0.06,
            "earnings_effect": 0.06,
        },
        "warnings": [],
    }


@pytest.mark.parametrize(("horizon", "buy"), [(7, 0.07), (3, 0.06)])
def test_pipeline_etf_builds_three_scenarios_and_report(monkeypatch, horizon, buy) -> None:
    target = etf_history()
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (target, [], ["ETF"]),
    )
    monkeypatch.setattr(
        EtfProvider, "fetch_index_metrics", lambda self, company: _scenario_metrics()
    )
    bundle = build_bundle(target.company, Settings(offline=True, forecast_years=horizon, buy_hurdle=buy))
    assert bundle.valuation_basis == "etf_index"
    assert set(bundle.valuations) == {"low", "base", "high"}
    base = bundle.valuations["base"]
    eps0 = 3.36 / 10.0
    cf0 = eps0 * 0.4
    earnings = [cf0 * (1.05**t) for t in range(1, horizon + 1)]
    expected = sum(
        earning / ((1 + buy) ** (index + 1))
        for index, earning in enumerate(earnings)
    ) + (earnings[-1] * 1.025 / (buy - 0.025)) / ((1 + buy)**horizon)
    assert base.buy_price_quote == pytest.approx(expected)
    assert bundle.hurdles["buy"] == buy
    assert bundle.forecast_years == base.projection.assumptions["horizon_years"] == horizon
    markdown = render_report(bundle)
    assert "ETF 永续 DCF" in markdown
    assert "三情景" in markdown
    assert "7 年年度历史" in markdown
    assert "估值扩张 vs 利润改善" in markdown
    assert f"基准 {100 * buy:g}% 买入价" in markdown
    assert "永续 DCF" in markdown


def test_pipeline_etf_data_unavailable_is_explicit(monkeypatch) -> None:
    target = etf_history()
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (target, [], ["ETF"]),
    )

    def fail(provider, company):
        raise DataUnavailable("指数只有 3 个完整年度历史")

    monkeypatch.setattr(EtfProvider, "fetch_index_metrics", fail)
    bundle = build_bundle(target.company, Settings(offline=True))
    assert bundle.valuation_basis == "unavailable"
    assert bundle.valuations == {}
    markdown = render_report(bundle)
    assert "未估值" in markdown
    assert "完整年度" in markdown


def test_cli_displays_missing_etf_hurdle_without_zero(monkeypatch, capsys, tmp_path):
    target = etf_history()
    monkeypatch.setattr(cli, "resolve_target", lambda *args: (target.company, []))
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *args, **kwargs: (target, [], []))
    monkeypatch.setattr(EtfProvider, "fetch_index_metrics", lambda *args: _scenario_metrics())
    args = cli.build_parser().parse_args(["report", "510880", "--offline", "--buy-hurdle", ".01",
                                          "--out", str(tmp_path / "report.md")])
    assert args.func(args) == 0
    assert "1%_buy=—" in capsys.readouterr().out
