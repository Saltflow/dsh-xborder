from dataclasses import replace

import pytest
from xborder.autoprovider import resolve_target
from xborder.config import Settings
from xborder.identity import issuer_key, known_company
from xborder.industry import _curated_company, profile_for
from xborder.universe import get_company


@pytest.mark.parametrize(
    "a,h,profile", [("600938.SS", "00883.HK", "oil_gas"),
                    ("003816.SZ", "01816.HK", "nuclear")]
)
def test_dual_security_reuses_business_data_without_network(a, h, profile):
    ac, _ = resolve_target(a, Settings(offline=True))
    hc, _ = resolve_target(h, Settings(offline=True))
    assert issuer_key(ac) == issuer_key(hc)
    assert ac.key == a and hc.key.endswith(".HK")
    assert (ac.price_currency, hc.price_currency) == ("CNY", "HKD")
    assert profile_for(ac) == profile_for(hc) == profile
    assert _curated_company(ac) == _curated_company(hc)
    assert _curated_company(ac)["metrics"]
    assert get_company(a) == ac


@pytest.mark.parametrize("key", ["600036.SS", "000001.SZ", "D05.SI", "8306.T"])
def test_english_and_chinese_bank_metadata(key):
    assert profile_for(known_company(key)) == "bank"


def test_business_metadata_and_not_ticker_controls_unconfigured_company():
    c = known_company("601898.SS")
    assert profile_for(c) == "coal"
    other = replace(c, key="TEST", yahoo="TEST")
    assert profile_for(other) == "coal"
    assert profile_for(replace(other, subsector="银行")) == "bank"
    with pytest.raises(ValueError, match="主营行业无法明确识别"):
        profile_for(replace(other, subsector="不明确"))


def test_unregistered_identity_is_not_guessed_from_a_similar_ticker():
    assert known_company("999999.SZ") is None
    assert known_company("80700.HK") is None
    with pytest.raises(KeyError):
        get_company("999999.SZ")


@pytest.mark.parametrize("ticker,has_plan", [("601088.SS", True), ("601898.SS", False)])
def test_original_pipeline_runs_with_structured_inputs_only(monkeypatch, ticker, has_plan):
    from xborder.pipeline import build_bundle
    from xborder.report import render_report
    from xborder.repository import ResearchRepository

    from tests.test_valuation import _history

    history = _history("energy")
    history.company = known_company(ticker)
    monkeypatch.setattr(ResearchRepository, "load_bundle",
                        lambda *args: (history, [], ["synthetic offline test"]))
    monkeypatch.setattr(ResearchRepository, "dual_listing_snapshot", lambda *args: None)
    bundle = build_bundle(history.company, Settings(offline=True))
    assert bundle.industry["profile"] == "coal"
    assert bundle.driver_model["profile"] == "coal"
    if has_plan:
        assert bundle.valuation_basis == "model"
        assert set(bundle.valuations) == {"low", "base", "high"}
        assert all(v.projection.terminal_mode == "coal_finite" for v in bundle.valuations.values())
    else:
        assert bundle.valuations == {}
        assert bundle.valuation_basis == "unavailable"
        assert "可采储量" in bundle.driver_model["reason"]
    assert "跨市场投研报告" in render_report(bundle)
