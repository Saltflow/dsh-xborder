"""Synthetic checks for nuclear event/quote-date safety, not business acceptance."""
from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest
from xborder.config import Settings
from xborder.drivers import build_driver_model, nuclear_timing_conflict
from xborder.models import ReportBundle
from xborder.report import render_report
from xborder.valuation import evaluate
from xborder.workbench import calculate, prepare

from tests.test_driver_models import assumptions, company, history, panel


def sample(quote=date(2026, 6, 9)):
    h = history(company("TEST", "energy", "nuclear"))
    h.current_price_date = quote
    h.latest.filing_date = date(2026, 3, 31)
    p = panel("nuclear")
    p["tier2"]["transaction"] = {}
    return h, p


def model(h, p, overrides=None):
    return build_driver_model(h, p, assumptions(), 7, project_overrides=overrides)


@pytest.mark.parametrize("key", ["closing_date", "purchase_listing_date", "placement_listing_date"])
def test_known_transaction_between_annual_base_and_quote_is_unavailable(key):
    h, p = sample(date(2026, 6, 10))
    p["tier2"]["transaction"][key] = "2026-06-10"
    result = model(h, p)
    assert result["status"] == "unavailable"
    assert "时点未对齐" in result["reason"]
    assert "2026-06-10" in result["reason"]
    assert not result.get("projections")


def test_quote_before_precise_event_and_old_operating_unit_do_not_trigger():
    h, p = sample(date(2026, 6, 9))
    p["tier2"]["transaction"]["placement_listing_date"] = "2026-06-10"
    assert p["tier2"]["units"][0]["commercial_date"] == "2019-01"
    assert nuclear_timing_conflict(h, p) is None
    result = model(h, p)
    assert result["status"] == "ok", result
    assert result["projections"]["base"].years


@pytest.mark.parametrize("quote", [date(2026, 6, 1), date(2026, 6, 15), date(2026, 6, 30)])
def test_month_only_event_is_uncertain_on_any_day_of_that_month(quote):
    h, p = sample(quote)
    p["tier2"]["transaction"]["placement_listing_date"] = "2026-06"
    result = model(h, p)
    assert result["status"] == "unavailable"
    assert "可能已发生" in result["reason"]


def test_month_only_event_before_or_after_relevant_window_is_not_conflict():
    h, p = sample(date(2026, 5, 31))
    p["tier2"]["transaction"]["placement_listing_date"] = "2026-06"
    assert nuclear_timing_conflict(h, p) is None
    p["tier2"]["transaction"]["placement_listing_date"] = "2025-12"
    assert nuclear_timing_conflict(h, p) is None


def test_operating_date_and_override_conflicts_are_checked_independently():
    h, p = sample(date(2026, 11, 20))
    p["tier2"]["units"][1]["commercial_date"] = "2026-01"
    overrides = {s: {"units": deepcopy(p["tier2"]["units"]), "transaction": {}}
                 for s in ("low", "base", "high")}
    for item in overrides.values():
        item["units"][1]["commercial_date"] = "2027-04"
    result = model(h, p, overrides)
    assert result["status"] == "unavailable"
    assert "商运" in result["reason"]
    assert "2026-01" in result["reason"]
    # A newly introduced scenario event must also be checked, even if the
    # original project dates are still entirely in the future.
    p["tier2"]["units"][1]["commercial_date"] = "2027-04"
    overrides["low"]["units"][1]["commercial_date"] = "2026-10-01"
    result = model(h, p, overrides)
    assert result["status"] == "unavailable"
    assert "2026-10-01" in result["reason"]


def test_quote_before_fiscal_statement_or_its_disclosure_rejected():
    h, p = sample(date(2025, 12, 30))
    assert "财报基准日" in nuclear_timing_conflict(h, p)
    h.current_price_date = date(2026, 3, 30)
    assert "财报披露日" in nuclear_timing_conflict(h, p)
    h.current_price_date = date(2026, 3, 31)
    assert nuclear_timing_conflict(h, p) is None


def unavailable_bundle():
    h, p = sample(date(2026, 11, 20))
    p["tier2"]["transaction"]["placement_listing_date"] = "2026-06-10"
    driver = model(h, p)
    assert driver["status"] == "unavailable"
    return ReportBundle(target=h, peers=[], assumptions=assumptions(), valuations={},
        selection_notes=[], generated_at=date(2026, 11, 20), data_notes=[], risks=[],
        model_failure=[], industry=p, driver_model=driver, valuation_basis="unavailable")


def test_snapshot_and_model_switch_do_not_bypass_timing_guard():
    research = unavailable_bundle()
    workspace = prepare(research)
    assert workspace["prices"] == {}
    assert "时点未对齐" in workspace["missing"]
    request = workspace["recipe"]
    result = calculate(request)
    assert result.valuation_basis == "unavailable"
    assert result.valuations == {}
    assert result.workbench["prices"] == {}
    assert "时点未对齐" in result.driver_model["reason"]
    switched = {**request, "model_id": "statement", "project_inputs": {}}
    alternate = calculate(switched)
    assert alternate.valuation_basis == "unavailable"
    assert alternate.valuations == {}
    assert alternate.workbench["prices"] == {}
    assert "时点未对齐" in alternate.driver_model["reason"]
    defaults = calculate({**switched, "action": "defaults"})
    assert defaults["prices"] == {}
    assert "时点未对齐" in defaults["missing"]


def test_non_calendar_fiscal_year_rejected_without_project_events():
    h, p = sample(date(2026, 11, 20))
    h.latest.period_end = date(2025, 3, 31)
    h.latest.filing_date = date(2025, 5, 31)
    result = model(h, p)
    assert result["status"] == "unavailable"
    assert "并非12月31日" in result["reason"]
    assert not result.get("projections")


def test_recompute_new_conflict_clears_previous_prices_from_report():
    h, p = sample(date(2026, 6, 9))
    driver = model(h, p)
    assert driver["status"] == "ok", driver
    values = evaluate(h, assumptions(), Settings(), driver, industry_panel=p)
    assert values["base"].buy_price_quote is not None
    research = ReportBundle(target=h, peers=[], assumptions=assumptions(), valuations=values,
        selection_notes=[], generated_at=date(2026, 6, 9), data_notes=[], risks=[],
        model_failure=[], industry=p, driver_model=driver, valuation_basis="model")
    request = prepare(research)["recipe"]
    request["project_inputs"]["base"]["units"][1]["commercial_date"] = "2026-04-01"
    updated = calculate(request)
    assert updated.valuation_basis == "unavailable"
    assert updated.valuations == {}
    assert updated.workbench["prices"] == {}
    assert updated.workbench["traces"] == {}
    report = render_report(updated)
    assert "未估值" in report
    assert "时点未对齐" in report
    assert "买入价约 ¥" not in report
    assert "| 基准 7% 买入价 | —（未估值） |" in report


def test_independent_historical_tax_reference_remains_available():
    research = unavailable_bundle()
    research.target.company = replace(research.target.company, market="HK", price_currency="HKD")
    research.target.latest.dps = 0.2029
    research.target.latest.sources["dps"] = "synthetic historical dividend proxy"
    request = prepare(research)["recipe"]
    request.update(action="tax_reference", investor_tax={
        "channel": "sh_connect", "security_type": "h_share", "as_of": "2026-08-21",
        "assume_forecast_dividends": False,
    })
    result = calculate(request)["tax_reference"]
    assert result["historical"]["after_domestic_withholding"] == pytest.approx(0.16232)
    assert result["historical"]["net_dividend"] is None
    assert not result["available"]
    assert result["scenarios"] == {}


def test_future_dated_scenario_keeps_normal_values_available():
    h, p = sample(date(2026, 6, 9))
    p["tier2"]["transaction"]["placement_listing_date"] = "2026-06-10"
    built = model(h, p)
    assert built["status"] == "ok", built
    values = evaluate(h, assumptions(), Settings(), built, industry_panel=p)
    assert values["base"].buy_price_quote is not None


@pytest.mark.parametrize("field,bad", [
    ("transaction", None), ("transaction", []), ("transaction", False),
    ("transaction", ""), ("transaction", 0),
    ("units", None), ("units", {}), ("units", ""), ("units", False),
    ("units", 0), ("units", [None]), ("units", [[]]), ("units", [0]),
])
@pytest.mark.parametrize("location", ["original", "scenario"])
def test_malformed_project_structure_is_unavailable(field, bad, location):
    h, p = sample(date(2026, 11, 20))
    overrides = None
    if location == "original":
        p["tier2"][field] = bad
    else:
        overrides = {"base": deepcopy(p["tier2"])}
        overrides["base"][field] = bad
    result = model(h, p, overrides)
    assert result["status"] == "unavailable"
    assert "核电项目资料格式错误" in result["reason"]
    assert "已停止估值" in result["reason"]
    assert not result.get("projections")


def test_valid_empty_and_missing_containers_preserve_other_project_checks():
    h, p = sample(date(2026, 11, 20))
    p["tier2"].pop("transaction")
    p["tier2"]["projects"] = p["tier2"]["units"]
    p["tier2"]["units"] = []
    assert nuclear_timing_conflict(h, p) is None
    p["tier2"]["projects"][1]["commercial_date"] = "2026-01"
    assert "商运" in nuclear_timing_conflict(h, p)


@pytest.mark.parametrize("field,bad", [
    ("transaction", None), ("transaction", []), ("transaction", "bad"),
    ("units", None), ("units", {}), ("units", [None]), ("units", ["bad"]),
])
def test_malformed_recompute_replaces_previous_value_with_unavailable(field, bad):
    h, p = sample(date(2026, 6, 9))
    driver = model(h, p)
    assert driver["status"] == "ok", driver
    values = evaluate(h, assumptions(), Settings(), driver, industry_panel=p)
    assert values["base"].buy_price_quote is not None
    research = ReportBundle(target=h, peers=[], assumptions=assumptions(), valuations=values,
        selection_notes=[], generated_at=date(2026, 6, 9), data_notes=[], risks=[],
        model_failure=[], industry=p, driver_model=driver, valuation_basis="model")
    request = prepare(research)["recipe"]
    request["project_inputs"]["base"][field] = bad
    updated = calculate(request)
    assert updated.valuation_basis == "unavailable"
    assert updated.valuations == {}
    assert updated.workbench["prices"] == {}
    assert updated.workbench["traces"] == {}
    assert "核电项目资料格式错误" in updated.driver_model["reason"]
    report = render_report(updated)
    assert "未估值" in report
    assert "买入价约 ¥" not in report
    assert "| 基准 7% 买入价 | —（未估值） |" in report
