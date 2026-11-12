"""Regression tests for the six driver-model defects found by the 2026-11-12
independent audit (``docs/llm/audit_more_20261112.md`` A03-A08).

Every test is a single-variable experiment: only one input is changed and the
contract that the audit says is broken is asserted directly.  Fixtures are
reused from ``tests.test_driver_models`` (``company/history/panel/assumptions``)
so the constructions stay comparable with ``audit_probes_20261112.py``.
"""

from __future__ import annotations

import pytest
from xborder.drivers import (
    BANK_LOANS_TO_EQUITY,
    TAX_RATE,
    _nuclear_unit_months,
    _nuclear_unit_revenue_detail,
    build_driver_model,
)
from xborder.valuation import price_for_hurdle

from tests.test_driver_models import assumptions, company, history, panel

HURDLE = 0.07


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _bank_panel() -> dict:
    """Bank fixture values are F10 percentage points; real panels use fractions.

    ``industry.py`` divides the F10 fields by 100 before the drivers see them,
    and the audit probe does the same.  Normalising here keeps the single-
    variable experiments in the same unit basis as production.
    """
    selected = panel("bank")
    for metric in selected["tier2"]["metrics"]:
        for point in metric["points"]:
            point["value"] /= 100.0
    return selected


def _bank_model(overrides: dict | None = None):
    target = history(company("600036.SS", "financial", "银行"))
    model = build_driver_model(
        target, _bank_panel(), assumptions(True), 7, overrides=overrides
    )
    assert model and model["status"] == "ok", model
    return target, model


def _insurance_model(overrides: dict | None = None):
    target = history(company("01339.HK", "financial", "保险"))
    model = build_driver_model(
        target, panel("insurance"), assumptions(True), 7, overrides=overrides
    )
    assert model and model["status"] == "ok", model
    return target, model


def _nuclear_model(mutate=None):
    target = history(company("601985.SS", "energy", "核电"))
    selected = panel("nuclear")
    if mutate is not None:
        mutate(selected)
    model = build_driver_model(target, selected, assumptions(), 7)
    assert model and model["status"] == "ok", model
    return target, model


def _platform_model(
    *,
    closing: str = "2026-01",
    placement: float = 0.943396226,
    post_deal: float | None = 17.373128727,
):
    target = history(company("000958.SZ", "energy", "核电"))
    selected = panel("nuclear")
    selected["profile"] = "nuclear_platform"
    transaction = selected["tier2"]["transaction"]
    transaction["closing_date"] = closing
    transaction["placement_shares_bn"] = placement
    if post_deal is not None:
        transaction["post_deal_shares_bn"] = post_deal
    model = build_driver_model(target, selected, assumptions(), 7)
    assert model and model["status"] == "ok", model
    return target, model


# ---------------------------------------------------------------------------
# A03 (#3): bank asset growth must reach profit / EPS / valuation
# ---------------------------------------------------------------------------


def test_bank_asset_growth_reaches_profit_eps_and_value():
    _, flat = _bank_model({"asset_growth": 0.0})
    _, fast = _bank_model({"asset_growth": 0.30})
    flat_projection = flat["projections"]["base"]
    fast_projection = fast["projections"]["base"]

    # Revenue already moved before the fix; the profit chain must move as well.
    assert [row.revenue for row in flat_projection.years] != [
        row.revenue for row in fast_projection.years
    ]
    assert [row.net_income for row in flat_projection.years] != [
        row.net_income for row in fast_projection.years
    ]
    assert [row.eps for row in flat_projection.years] != [
        row.eps for row in fast_projection.years
    ]
    # Faster asset growth adds pre-credit profit; it is not swallowed by the
    # (unchanged) provision-ratio level.
    assert fast_projection.years[0].net_income > flat_projection.years[0].net_income
    assert price_for_hurdle(flat_projection, HURDLE) != pytest.approx(
        price_for_hurdle(fast_projection, HURDLE)
    )


# ---------------------------------------------------------------------------
# A04 (#4): bank can lose money; 拨贷比 is a credit-cost flow, not an ROE cut
# ---------------------------------------------------------------------------


def test_bank_roe_floor_removed_so_losses_are_reachable():
    # Old bridge: roe = 0.212 + (nim - nim0) * 2 was clipped at 2%, so a
    # depressed NIM still printed positive profit.
    _, model = _bank_model({"nim": -0.10, "provision_ratio": 0.038, "asset_growth": 0.0})
    projection = model["projections"]["base"]
    assert projection.years[0].net_income < 0
    assert projection.bridge["roe"] < 0.02


def test_bank_pressure_case_nim_zero_high_provision_is_a_loss():
    # The exact audit probe: nim=0 and provision_ratio=0.5 printed +1.0 before.
    _, model = _bank_model({"nim": 0.0, "provision_ratio": 0.5})
    projection = model["projections"]["base"]
    assert projection.years[0].net_income < 0
    bridge = projection.bridge
    assert bridge["extra_provision_pretax_cny_mm"] > 0
    # Pre-tax/tax consistency: NI = (base pre-tax - extra provision) × (1-tax).
    assert bridge["net_income_cny_mm"] == pytest.approx(
        (bridge["base_pretax_profit_cny_mm"] - bridge["extra_provision_pretax_cny_mm"])
        * (1.0 - TAX_RATE)
    )
    assert bridge["pretax_profit_cny_mm"] == pytest.approx(
        bridge["base_pretax_profit_cny_mm"] - bridge["extra_provision_pretax_cny_mm"]
    )


def test_bank_provision_is_extra_pressure_not_a_full_credit_cost_flow():
    # Same ratio as the reported stock and no asset growth: no extra pressure.
    _, unchanged = _bank_model({"provision_ratio": 0.038, "asset_growth": 0.0})
    # A sustained higher stock ratio must keep charging extra provision pressure
    # (not just in the year the ratio changes) and lower profit.
    _, higher = _bank_model({"provision_ratio": 0.10, "asset_growth": 0.0})
    unchanged_bridge = unchanged["projections"]["base"].bridge
    higher_bridge = higher["projections"]["base"].bridge

    assert unchanged_bridge["extra_provision_pretax_cny_mm"] == pytest.approx(
        0.0, abs=1e-12
    )
    assert higher_bridge["extra_provision_pretax_cny_mm"] > 0
    assert higher_bridge["net_income_cny_mm"] < unchanged_bridge["net_income_cny_mm"]
    # The proxy is explicitly not the full credit-cost flow: with no asset
    # growth the extra pressure is constant across years, so year-2 profit is
    # lower than the un-stressed case rather than fully recovering (old bug).
    projection = higher["projections"]["base"]
    assert projection.years[1].net_income == pytest.approx(
        projection.years[0].net_income
    )
    # The old "credit cost = ratio change" bridge key is gone (relabelled).
    assert "credit_cost_cny_mm" not in higher_bridge
    assert higher_bridge["loan_proxy_cny_mm"] == pytest.approx(
        50.0 * BANK_LOANS_TO_EQUITY / 1e6  # base equity in the fixture is 50
    )


# ---------------------------------------------------------------------------
# A05 (#5): insurance yield floor removed, uniform tax basis, base reproduces
# ---------------------------------------------------------------------------


def test_insurance_investment_yield_is_not_floored_at_the_implied_yield():
    # Before the fix max(implied_yield ~= 22%, driver) made 0% and 1% identical.
    _, low = _insurance_model({"investment_yield": 0.0})
    _, high = _insurance_model({"investment_yield": 0.02})
    low_projection = low["projections"]["base"]
    high_projection = high["projections"]["base"]
    assert low_projection.years[0].net_income < high_projection.years[0].net_income
    assert price_for_hurdle(low_projection, HURDLE) < price_for_hurdle(
        high_projection, HURDLE
    )


def test_insurance_default_base_case_reproduces_base_net_income():
    target, model = _insurance_model()
    base_projection = model["projections"]["base"]
    # The old calibration printed 75% of base net income on flat drivers.
    assert base_projection.years[0].net_income == pytest.approx(
        target.latest.net_income, rel=1e-9
    )
    scenario_yields = model["scenarios"]
    assert (
        scenario_yields["low"]["drivers"]["investment_yield"]
        < scenario_yields["base"]["drivers"]["investment_yield"]
        < scenario_yields["high"]["drivers"]["investment_yield"]
    )


def test_insurance_tax_basis_is_consistent_from_calibration_to_projection():
    target, model = _insurance_model()
    bridge = model["projections"]["base"].bridge
    pre_tax_profit = (
        bridge["underwriting_profit_cny_mm"] + bridge["investment_income_cny_mm"]
    )
    # Both legs are pre-tax and tax is applied once, on the total.
    assert bridge["net_income_cny_mm"] == pytest.approx(
        pre_tax_profit * (1.0 - TAX_RATE)
    )
    # The implied yield is solved on the same pre-tax basis.
    cor_points = panel("insurance")["tier2"]["metrics"][0]["points"]
    cor0 = cor_points[-1]["value"]
    equity0 = target.latest.equity
    premium0 = target.latest.revenue
    implied = model["scenarios"]["base"]["drivers"]["investment_yield"]
    expected = (
        target.latest.net_income / (1.0 - TAX_RATE) - premium0 * (1.0 - cor0)
    ) / equity0
    assert implied == pytest.approx(expected)


# ---------------------------------------------------------------------------
# A06 (#6): nuclear input validation (ownership zero, missing/invalid/future COD)
# ---------------------------------------------------------------------------


NUCLEAR_UNIT = {
    "id": "TEST-1",
    "capacity_mw": 1000.0,
    "utilization_hours": 7000.0,
    "tariff_cny_kwh": 0.40,
    "commercial_date": "2027-07",
    "status": "construction",
    "ownership_pct": 100.0,
}


def test_nuclear_zero_ownership_is_a_real_zero_not_a_default():
    zero_revenue, _ = _nuclear_unit_revenue_detail(
        {**NUCLEAR_UNIT, "ownership_pct": 0}, 2028, 1.0, 1.0
    )
    hundred_revenue, _ = _nuclear_unit_revenue_detail(
        {**NUCLEAR_UNIT, "ownership_pct": 100}, 2028, 1.0, 1.0
    )
    partial_revenue, _ = _nuclear_unit_revenue_detail(
        {**NUCLEAR_UNIT, "ownership_pct": 65}, 2028, 1.0, 1.0
    )
    missing = dict(NUCLEAR_UNIT)
    missing.pop("ownership_pct")
    missing_revenue, _ = _nuclear_unit_revenue_detail(missing, 2028, 1.0, 1.0)

    assert zero_revenue == 0.0
    assert hundred_revenue > 0.0
    assert zero_revenue != hundred_revenue
    assert partial_revenue == pytest.approx(hundred_revenue * 0.65)
    assert missing_revenue == pytest.approx(hundred_revenue)


def test_nuclear_unit_months_validates_dates_and_never_exceeds_twelve():
    # Missing COD on a construction unit must not default to a full year.
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": None}, 2026) == 0
    # Invalid month used to yield 13 months.
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": "2026-00"}, 2026) == 0
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": "2026-13"}, 2026) == 0
    # Future COD wins over the status field.
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "status": "operating"}, 2026) == 0
    # Valid dates still work, including partial first years.
    assert _nuclear_unit_months(
        {**NUCLEAR_UNIT, "commercial_date": "2019-01", "status": "operating"}, 2026
    ) == 12
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": "2027-04"}, 2027) == 9
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": "2027-04"}, 2026) == 0
    assert _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": "2027-04"}, 2028) == 12
    # Every combination stays inside the legal range.
    for raw in (None, "", "2026-00", "2026-13", "2027-07", "2019-01", "已商运"):
        for year in (2025, 2026, 2027, 2028):
            months = _nuclear_unit_months({**NUCLEAR_UNIT, "commercial_date": raw}, year)
            assert 0 <= months <= 12


def test_nuclear_missing_cod_is_warned_and_excluded_from_future_output():
    _, missing = _nuclear_model(
        lambda selected: selected["tier2"]["units"][1].update(
            {"commercial_date": None}
        )
    )
    _, dated = _nuclear_model(
        lambda selected: selected["tier2"]["units"][1].update(
            {"commercial_date": "2027-04"}
        )
    )
    assert any("commercial_date" in warning for warning in missing["warnings"])
    # The undated construction unit cannot contribute: 2027 output stays at the
    # operating unit only, while the dated unit adds nine months.
    missing_2027 = missing["projections"]["base"].years[1].revenue
    dated_2027 = dated["projections"]["base"].years[1].revenue
    assert missing_2027 > 0
    assert dated_2027 > missing_2027


def test_nuclear_invalid_month_is_warned_and_contributes_no_months():
    _, model = _nuclear_model(
        lambda selected: selected["tier2"]["units"][1].update(
            {"commercial_date": "2026-00"}
        )
    )
    assert any("非法" in warning for warning in model["warnings"])
    assert any("2026-00" in warning for warning in model["warnings"])


def test_nuclear_operating_status_does_not_preempt_a_future_cod():
    _, dated_construction = _nuclear_model()
    _, future_operating = _nuclear_model(
        lambda selected: selected["tier2"]["units"][1].update(
            {"status": "operating", "commercial_date": "2027-07"}
        )
    )
    # Both have no HY-3 output in 2026; status=operating must not add a year.
    assert future_operating["projections"]["base"].years[0].revenue == pytest.approx(
        dated_construction["projections"]["base"].years[0].revenue
    )
    assert any(
        "commercial_date" in warning for warning in future_operating["warnings"]
    )


# ---------------------------------------------------------------------------
# A07 (#7): nuclear_platform restructuring bridge (shares + closing weighting)
# ---------------------------------------------------------------------------


def test_nuclear_platform_share_tranches_are_not_double_counted():
    _, model = _platform_model()
    projection = model["projections"]["base"]
    bridge = projection.bridge
    expected_final = (5.383418520 + 11.989710207 + 0.943396226) * 1e9
    assert projection.years[-1].shares == pytest.approx(expected_final)
    assert bridge["current_shares_bn"] == pytest.approx(5.383418520)
    assert bridge["post_deal_shares_bn"] == pytest.approx(17.373128727)
    assert bridge["post_placement_shares_bn"] == pytest.approx(18.316524953)
    # 2026 is weighted over the two separate listing dates, never the old
    # double-counted 31.263bn.
    assert 17.37 < bridge["period_shares_bn"] < 18.32


def test_nuclear_platform_declared_tranche_mismatch_is_warned():
    # A stale declared post-purchase count must be flagged, not used.
    _, mismatched = _platform_model(post_deal=31.263)
    assert any(
        "披露购买资产发行后股本" in warning and "相差" in warning
        for warning in mismatched["warnings"]
    )
    # The real disclosure is internally consistent -> no such warning.
    _, consistent = _platform_model()
    assert not any(
        "披露购买资产发行后股本" in warning for warning in consistent["warnings"]
    )


def test_nuclear_platform_placement_shares_move_eps_and_value():
    _, base = _platform_model(placement=0.943396226)
    _, placed = _platform_model(placement=10.0)
    base_projection = base["projections"]["base"]
    placed_projection = placed["projections"]["base"]
    assert [row.eps for row in base_projection.years] != [
        row.eps for row in placed_projection.years
    ]
    assert price_for_hurdle(base_projection, HURDLE) > price_for_hurdle(
        placed_projection, HURDLE
    )


def test_nuclear_platform_closing_and_listing_dates_are_independent():
    _, closed = _platform_model(closing="2026-01")  # consolidated from 2026 on
    _, pending = _platform_model(closing="2027-07")  # closes mid-2027
    closed_projection = closed["projections"]["base"]
    pending_projection = pending["projections"]["base"]

    # 2026: assets are not consolidated yet, but the purchase shares were
    # already listed on 2026-01-13, so the share count is NOT the pre-deal count.
    first = pending_projection.years[0]
    assert first.revenue == 0.0
    assert first.net_income == 0.0
    assert first.shares > 17.37e9
    assert first.shares != pytest.approx(5.383418520e9)

    # 2027: partial consolidation by closing date, share count from listing dates.
    closing = pending_projection.years[1]
    full_year = closed_projection.years[1]
    assert 0.0 < closing.revenue < full_year.revenue
    assert closing.net_income == pytest.approx(
        closing.revenue * full_year.net_income / full_year.revenue
    )
    assert pending_projection.years[2].shares == pytest.approx(
        closed_projection.years[2].shares
    )
    assert pending_projection.years[2].shares == pytest.approx(
        (5.383418520 + 11.989710207 + 0.943396226) * 1e9
    )


def test_nuclear_platform_invalid_closing_date_warns_and_is_not_trusted():
    _, model = _platform_model(closing="2027-13")
    assert any("缺少资产交割日" in warning for warning in model["warnings"])
    # Falling back to a fully consolidated timeline (rather than a 13th month).
    assert model["projections"]["base"].years[0].revenue > 0


# ---------------------------------------------------------------------------
# A08 (#8): cross-scenario labels must follow the parameter direction
# ---------------------------------------------------------------------------


def _coal_model():
    target = history(company("601088.SS", "energy", "coal"))
    model = build_driver_model(target, panel("coal"), assumptions(), 7)
    assert model and model["status"] == "ok", model
    return model


def test_cross_labels_follow_parameter_direction_for_inverse_drivers():
    coal = _coal_model()
    high_cost = coal["cross"]["base_price_low_cost_base_volume"]
    low_cost = coal["cross"]["base_price_high_cost_base_volume"]
    assert "成本高" in high_cost["label"]
    assert "成本低" in low_cost["label"]
    assert high_cost["drivers"]["cost_factor"] > low_cost["drivers"]["cost_factor"]

    _, bank = _bank_model()
    high_provision = bank["cross"]["base_nim_low_provision_ratio_base_asset"]
    low_provision = bank["cross"]["base_nim_high_provision_ratio_base_asset"]
    assert "拨贷比高" in high_provision["label"]
    assert "拨贷比低" in low_provision["label"]
    assert (
        high_provision["drivers"]["provision_ratio"]
        > low_provision["drivers"]["provision_ratio"]
    )

    _, insurance = _insurance_model()
    high_cor = insurance["cross"]["low_cor_base_premium_base_investment_yield"]
    low_cor = insurance["cross"]["high_cor_base_premium_base_investment_yield"]
    assert high_cor["label"].startswith("COR高")
    assert low_cor["label"].startswith("COR低")
    assert high_cor["drivers"]["cor"] > low_cor["drivers"]["cor"]
