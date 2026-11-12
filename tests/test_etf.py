"""A-share ETF support: code detection, index PE/PB aggregation, valuation."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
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


def test_etf_provider_aggregates_pe_pb(monkeypatch) -> None:
    provider = EtfProvider(Cache(offline=True))
    monkeypatch.setattr(
        provider,
        "fund_profile",
        lambda code: {"FCODE": code, "INDEXCODE": "000300", "INDEXNAME": "沪深300指数"},
    )
    monkeypatch.setattr(
        provider,
        "_index_indicator",
        lambda index_code: {
            "pe": 10.0,
            "dividend_yield": 0.03,
            "as_of": date(2026, 11, 11),
        },
    )
    monkeypatch.setattr(
        provider,
        "_index_constituents",
        lambda index_code: [("600000", 60.0), ("000001", 40.0)],
    )
    monkeypatch.setattr(
        provider,
        "_quotes",
        lambda codes: {
            "600000": {"pe": 10.0, "pb": 1.0},
            "000001": {"pe": 20.0, "pb": 2.0},
        },
    )
    metrics = provider.fetch_index_metrics(etf_company())
    assert metrics["index_code"] == "000300"
    assert metrics["pe"] == pytest.approx(10.0)
    # Harmonic PB: 1 / (0.6/1.0 + 0.4/2.0) = 1.25
    assert metrics["pb"] == pytest.approx(1.25)
    assert metrics["pe_coverage"] == pytest.approx(1.0)
    assert metrics["pb_coverage"] == pytest.approx(1.0)


def test_etf_provider_rejects_low_coverage(monkeypatch) -> None:
    provider = EtfProvider(Cache(offline=True))
    monkeypatch.setattr(
        provider,
        "fund_profile",
        lambda code: {"FCODE": code, "INDEXCODE": "000300"},
    )
    monkeypatch.setattr(
        provider,
        "_index_indicator",
        lambda index_code: {
            "pe": 10.0,
            "dividend_yield": None,
            "as_of": date(2026, 11, 11),
        },
    )
    monkeypatch.setattr(
        provider,
        "_index_constituents",
        lambda index_code: [("600000", 20.0), ("000001", 80.0)],
    )
    monkeypatch.setattr(
        provider,
        "_quotes",
        lambda codes: {"600000": {"pe": 10.0, "pb": 1.0}},
    )
    with pytest.raises(DataUnavailable, match="覆盖率"):
        provider.fetch_index_metrics(etf_company())


def test_pipeline_etf_uses_index_pe_and_renders(monkeypatch) -> None:
    target = etf_history()
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (target, [], ["ETF"]),
    )
    metrics = {
        "fund_code": "510880",
        "fund_name": "红利ETF华泰柏瑞",
        "fund_type": "指数型-股票",
        "index_code": "000015",
        "index_name": "上证红利指数",
        "pe": 10.0,
        "pe_source": "中证指数官方指标",
        "pb": 1.0,
        "pb_source": "成分股 PB 聚合",
        "dividend_yield": 0.04,
        "pe_coverage": 1.0,
        "pb_coverage": 1.0,
        "constituents": 50,
        "as_of": "2026-11-11",
        "warnings": [],
    }
    monkeypatch.setattr(
        EtfProvider, "fetch_index_metrics", lambda self, company: metrics
    )
    bundle = build_bundle(target.company, Settings(offline=True))
    assert bundle.valuation_basis == "etf_index"
    assert bundle.etf_metrics["index_code"] == "000015"
    valuation = bundle.valuations["base"]
    assert valuation.buy_price_quote == pytest.approx(3.36 * 0.1 / 0.07)
    assert valuation.sell_price_quote == pytest.approx(3.36 * 0.1 / 0.05)
    assert valuation.zone == "buy"
    markdown = render_report(bundle)
    assert "ETF 指数估值" in markdown
    assert "基准 7% 买入价" in markdown
    assert "指数 PE" in markdown
    assert "七年预测" not in markdown


def test_pipeline_etf_data_unavailable_is_explicit(monkeypatch) -> None:
    target = etf_history()
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (target, [], ["ETF"]),
    )

    def fail(provider, company):
        raise DataUnavailable("中证指数列表未找到跟踪标的：创业板指数")

    monkeypatch.setattr(EtfProvider, "fetch_index_metrics", fail)
    bundle = build_bundle(target.company, Settings(offline=True))
    assert bundle.valuation_basis == "unavailable"
    assert bundle.valuations == {}
    markdown = render_report(bundle)
    assert "未估值" in markdown
    assert "创业板指数" in markdown
