"""Regression tests for the 2026-11-12 follow-up review.

Covers the five issues the reviewer rejected as mere "documented risks":
1. 000958 share tranches already fixed in the driver tests; here we pin the
   per-tranche counts and the separate listing dates used by the bridge.
2. Bank proxy is explicitly an *extra provision pressure*, pre-tax/tax
   consistent, not a full credit-cost flow (see driver audit tests).
3. Insurance "investment yield" is an equity-scaled contribution rate.
4. A/H gross-margin differences stay explicit and are not promoted to a
   universal HK accounting rule.
5. --peers accepts curated-only tickers through the same resolver as automatic
   peer selection, with issuer de-duplication.
"""

from __future__ import annotations

import pytest
from xborder.config import Settings, resolve_peer_keys
from xborder.drivers import build_driver_model
from xborder.identity import known_company
from xborder.repository import ResearchRepository
from xborder.universe import get_company, resolve_company

from tests.test_business_drivers_audit import _insurance_model, _platform_model
from tests.test_driver_models import assumptions, company, history, panel


def test_platform_bridge_uses_disclosed_share_tranches_and_dates():
    _, model = _platform_model()
    projection = model["projections"]["base"]
    bridge = projection.bridge
    assert bridge["current_shares_bn"] == pytest.approx(5.383418520)
    assert bridge["post_deal_shares_bn"] == pytest.approx(17.373128727)
    assert bridge["post_placement_shares_bn"] == pytest.approx(18.316524953)
    assert bridge["purchase_listing_date"] == "2026-01-13"
    assert bridge["placement_listing_date"] == "2026-06-10"
    assert bridge["closing_date"] == "2026-01"
    # No 31.263bn double dilution: final shares are the disclosed 18.317bn.
    assert projection.years[-1].shares == pytest.approx(18.316524953e9)
    # 2026 EPS uses a weighted count between the two listing dates.
    assert 17.37 < bridge["period_shares_bn"] < 18.32


def test_platform_first_year_share_count_ignores_closing_date():
    _, model = _platform_model(closing="2027-07")
    first = model["projections"]["base"].years[0]
    assert first.revenue == 0.0
    assert first.shares > 17.37e9  # purchase shares listed 2026-01-13


def test_insurance_yield_is_equity_scaled_contribution_rate():
    _, model = _insurance_model()
    base = model["projections"]["base"]
    bridge = base.bridge
    assert bridge["investment_base"] == "equity"
    assert bridge["investment_rate_on_equity"] == pytest.approx(
        model["scenarios"]["base"]["drivers"]["investment_yield"]
    )
    warnings = "\n".join(model["warnings"])
    assert "分母是股东权益" in warnings
    assert "不是投资资产" in warnings
    assert "校准公式闭合" in warnings
    # The cross-scenario label no longer calls it an investment-asset yield.
    cross_labels = " ".join(item["label"] for item in model["cross"].values())
    assert "权益投资贡献率" in cross_labels


def test_peers_accept_curated_only_ticker_through_unified_resolver():
    keys = resolve_peer_keys("601985.SS, 000958.SZ")
    assert keys == ["601985.SS", "000958.SZ"]
    assert get_company("601985.SS").key == "601985.SS"
    assert get_company("000958.SZ").sector == "energy"
    assert resolve_company("601985.SS") is not None
    assert resolve_company("000958.SZ") is not None
    assert resolve_company("999999.SZ") is None


def test_explicit_peers_deduplicate_and_exclude_same_issuer():
    target = known_company("01816.HK")
    repository = ResearchRepository(Settings(offline=True))
    peers, notes = repository.select_peers(
        target, explicit=["601985.SS", "003816.SZ", "601985.SS"]
    )
    assert [peer.key for peer in peers] == ["601985.SS"]
    joined = "\n".join(notes)
    assert "已按发行人（A/H 同一公司）去重" in joined
    assert "601985.SS" in joined


def test_curated_company_exposes_profile_inputs():
    target = history(company("601985.SS", "energy", "核电"))
    selected = panel("nuclear")
    model = build_driver_model(target, selected, assumptions(), 7)
    assert model and model["status"] == "ok"
    assert model["profile"] == "nuclear"
