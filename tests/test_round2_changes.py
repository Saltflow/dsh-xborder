"""Round-2 architecture changes: peer screen, share policy, currency, cross-check, cross-scenario isolation, A/H basis."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from xborder import pipeline as pipeline_module
from xborder.autoprovider import AutoProvisioner
from xborder.cache import DataUnavailable
from xborder.config import Settings, settings_for
from xborder.drivers import build_driver_model
from xborder.history import capital_allocation
from xborder.identity import known_company
from xborder.models import CompanyHistory, FiscalYear
from xborder.pipeline import build_bundle
from xborder.report import render_report
from xborder.repository import ResearchRepository
from xborder.universe import get_company
from xborder.valuation import _share_change

from tests.test_driver_models import assumptions, company, history, panel

# ---------------------------------------------------------------------------
# 1. One final peer screen for every source
# ---------------------------------------------------------------------------


def test_static_peer_pool_uses_same_business_screen_for_a_and_h() -> None:
    repo = ResearchRepository(settings_for(offline=True))
    a_peers, _ = repo.select_peers(known_company("600938.SS"))
    h_peers, _ = repo.select_peers(known_company("0883.HK"))
    assert {peer.key for peer in a_peers} == {peer.key for peer in h_peers}
    assert {peer.key for peer in a_peers} == {"0857.HK"}

    a_shenhua, _ = repo.select_peers(known_company("601088.SS"))
    h_shenhua, _ = repo.select_peers(known_company("01088.HK"))
    assert {peer.key for peer in a_shenhua} == {peer.key for peer in h_shenhua}
    assert {peer.key for peer in a_shenhua} == {"601898.SS", "601225.SS"}


def test_explicit_peers_enter_business_screen() -> None:
    repo = ResearchRepository(settings_for(offline=True))
    target = known_company("01816.HK")
    peers, notes = repo.select_peers(
        target, explicit=["601088.SS", "601985.SS", "000958.SZ"]
    )
    assert [peer.key for peer in peers] == ["601985.SS", "000958.SZ"]
    assert any("已排除行业不匹配的候选" in note for note in notes)


def test_dynamic_peers_enter_business_screen() -> None:
    repo = ResearchRepository(settings_for(offline=True))
    target = known_company("01816.HK")
    candidates = [get_company("601088.SS"), get_company("601985.SS")]
    peers, notes = repo.select_peers(target, auto_peers=candidates)
    assert [peer.key for peer in peers] == ["601985.SS"]
    assert any("动态发现" in note for note in notes)
    assert any("已排除行业不匹配的候选" in note for note in notes)


# ---------------------------------------------------------------------------
# 2. Historical shares are preserved and affected metrics suspended
# ---------------------------------------------------------------------------


def test_anomalous_shares_are_preserved_not_replaced() -> None:
    year = FiscalYear(
        year=2025,
        period_end=date(2025, 12, 31),
        currency="CNY",
        revenue=100.0,
        net_income=200.0,
        eps=1.0,
        shares=20.0,
    )
    repo = ResearchRepository(settings_for(offline=True))
    flags = repo._reconcile_annual_shares([year], 10.0)
    assert year.shares == pytest.approx(20.0)  # original preserved
    assert flags and "保留原值" in flags[0] and ">20%" in flags[0]
    assert any("股本口径异常" in flag for flag in year.flags)

    history = CompanyHistory(
        company=company("TEST.SS", "energy", "coal"),
        years=[year],
        market={},
        current_price=10.0,
        current_price_date=date(2026, 11, 12),
        current_price_fin=10.0,
        fx_current=1.0,
        current_shares=10.0,
    )
    allocation = capital_allocation(history)
    assert allocation["shares_change"] is None
    assert _share_change(history) == 0.0


# ---------------------------------------------------------------------------
# 3. Unknown reporting currency: no HKD default, no FX valuation
# ---------------------------------------------------------------------------

def test_hk_currency_lookup_does_not_default_to_hkd() -> None:
    class FailingCache:
        def get_json(self, *args, **kwargs):
            raise DataUnavailable("no data")

    provisioner = AutoProvisioner(FailingCache())
    assert provisioner._hk_currency("00902") == ""


def test_unknown_currency_stops_valuation_but_keeps_data(monkeypatch) -> None:
    target = history(company("601088.SS", "energy", "coal"))
    target.company = replace(target.company, financial_currency="")
    target.fx_current = None
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (target, [], ["synthetic"]),
    )
    monkeypatch.setattr(
        pipeline_module,
        "build_industry_panel",
        lambda *args, **kwargs: {"profile": "coal", "profile_label": "煤炭", "tier1": {}, "tier2": {}},
    )
    bundle = build_bundle(target.company, Settings(offline=True))
    assert bundle.valuation_basis == "unavailable"
    assert bundle.valuations == {}
    assert any("币种" in item for item in bundle.model_failure)
    markdown = render_report(bundle)
    assert "未估值" in markdown


# ---------------------------------------------------------------------------
# 4. Generic cross-check off by default, isolated cross scenarios
# ---------------------------------------------------------------------------


def test_default_report_does_not_show_second_generic_model(monkeypatch) -> None:
    hist = history(company("601088.SS", "energy", "coal"))
    coal_panel = panel("coal")
    industry = {
        "profile": "coal",
        "profile_label": "煤炭",
        "tier1": {},
        "tier2": coal_panel.get("tier2") or {},
        "notes": [],
    }
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (hist, [], ["synthetic"]),
    )
    monkeypatch.setattr(
        ResearchRepository,
        "dual_listing_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        pipeline_module, "build_industry_panel", lambda *args, **kwargs: industry
    )

    default = build_bundle(hist.company, Settings(offline=True))
    markdown = render_report(default)
    assert "基准情景七年预测" not in markdown
    assert "generic 7% 买入价" not in markdown

    diagnostic = build_bundle(hist.company, Settings(offline=True, cross_check=True))
    diagnostic_markdown = render_report(diagnostic)
    assert "基准情景七年预测" in diagnostic_markdown


def test_cross_scenario_failure_is_isolated(monkeypatch) -> None:
    import xborder.drivers as drivers_module

    original = drivers_module._project

    def flaky_project(history, profile, scenario, driver, assumptions, years, panel):
        if driver.label not in ("悲观", "基准", "乐观"):
            raise ValueError("synthetic cross-scenario failure")
        return original(
            history, profile, scenario, driver, assumptions, years, panel
        )

    monkeypatch.setattr(drivers_module, "_project", flaky_project)
    target = history(company("601088.SS", "energy", "coal"))
    model = build_driver_model(target, panel("coal"), assumptions(), 7)
    assert model and model["status"] == "ok"
    assert model["projections"]
    assert model["cross"] == {}
    assert any("交叉情景" in warning for warning in model["warnings"])


# ---------------------------------------------------------------------------
# 5. A/H comparison uses one canonical operating basis
# ---------------------------------------------------------------------------


def test_ah_listing_uses_canonical_a_share_operating_basis(monkeypatch) -> None:
    repo = ResearchRepository(settings_for(offline=True))
    a_years = [
        FiscalYear(
            year=2025,
            period_end=date(2025, 12, 31),
            currency="CNY",
            revenue=100.0,
            net_income=20.0,
            eps=2.0,
            bvps=10.0,
            equity=100.0,
            shares=10.0,
            gross_margin=0.4,
        )
    ]
    h_years = [replace(a_years[0], eps=3.0, shares=20.0, gross_margin=0.8)]
    monkeypatch.setattr(
        repo,
        "_primary_fundamentals",
        lambda item: (a_years if item.key == "601088.SS" else h_years, {}),
        raising=False,
    )

    class FakeChart:
        symbol = "1088.HK"
        current_date = date(2026, 11, 12)
        current_price = 30.0

        def at(self, target_date):
            return None

    class FakeYahoo:
        def chart(self, symbol, range_="10y"):
            return FakeChart()

        def fx_rate(self, from_currency, to_currency, at=None):
            return 1.0

    repo.yahoo = FakeYahoo()
    history_h = repo.load_company(known_company("01088.HK"))
    assert history_h.latest.eps == pytest.approx(2.0)  # A-share basis, not 3.0
    assert history_h.latest.shares == pytest.approx(10.0)
    assert history_h.company.financial_currency == "CNY"
    assert any("A/H 经营基础统一" in flag for flag in history_h.flags)
