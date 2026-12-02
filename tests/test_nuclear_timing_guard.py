"""Synthetic checks for nuclear event/quote-date safety, not business acceptance."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta

import pytest
from xborder.config import Settings
from xborder.drivers import build_driver_model, dcf_path, nuclear_timing_conflict
from xborder.models import ReportBundle
from xborder.report import render_report
from xborder.valuation import evaluate, price_for_hurdle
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


@pytest.mark.parametrize("quoted", [date(2026,6,1), date(2026,6,10), date(2026,12,31)])
def test_disclosed_event_moves_to_elapsed_or_future_interval_once(quoted):
    h, p = sample(quoted)
    p["tier2"]["transaction"].update(placement_listing_date="2026-06-10", placement_raise_cny_bn=1)
    built = model(h, p)
    assert built["status"] == "ok"
    projection = built["projections"]["base"]
    bridge = projection.bridge
    elapsed = bridge["quote_bridge"]["elapsed_periods"]
    remaining = bridge["cash_flow_schedule"]
    assert sum(x["placement_cash"] for x in elapsed) == (1e9 if quoted >= date(2026,6,10) else 0)
    assert sum(x["placement_cash"] for x in remaining) == (0 if quoted >= date(2026,6,10) else 1e9)
    assert remaining[0]["period_start"] == (quoted + timedelta(days=1)).isoformat()
    first_end = date.fromisoformat(remaining[0]["period_end"])
    t1 = (first_end - quoted).days / (date(first_end.year+1,1,1)-date(first_end.year,1,1)).days
    assert remaining[0]["discount_years"] == pytest.approx(t1)
    expected = sum(x["equity_cash_flow"]/x["closing_shares"]/1.07**(t1+i) for i,x in enumerate(remaining))
    assert price_for_hurdle(projection,.07) == pytest.approx(expected)
    assert dcf_path(projection,.07)[0]["value"] == pytest.approx(expected)
    assert dcf_path(projection,.07)[0]["date"] == quoted.isoformat()
    assert remaining[0]["opening_cash"] == elapsed[-1]["closing_cash"]
    assert remaining[0]["opening_debt"] == elapsed[-1]["closing_debt"]


def test_use_interim_balance_only_after_its_disclosure_and_never_repeat_placement():
    h, p = sample(date(2026,11,20))
    p["profile"] = "nuclear_platform"
    p["tier2"]["transaction"].update(current_shares_bn=1, purchase_shares_bn=0,
        placement_shares_bn=.1, placement_listing_date="2026-06", placement_raise_cny_bn=2)
    h.current_shares = 1.1e9
    h.latest.shares = 1e9  # Match the synthetic pre-placement scale, not the generic 10-share fixture.
    observed = dict(period_end="2026-09-30",filed="2026-10-30",source="test filing",cash=3e9,
                    debt=10e9,equity=4e9,total_equity=5e9,shares=1.1e9)
    h.interim_balances = [observed, {**observed,"period_end":"2026-11-10","filed":"2026-11-21","debt":15e9}]
    proj = model(h,p)["projections"]["base"]
    q = proj.bridge["quote_bridge"]
    assert q["disclosed_anchor"] == observed
    assert q["elapsed_periods"][0]["opening_cash"] == pytest.approx(3e9*.8)
    assert q["opening_shares"] == pytest.approx(h.current_shares)
    assert sum(row["placement_cash"] for row in [*q["elapsed_periods"],*proj.bridge["cash_flow_schedule"]]) == 0


def test_quote_before_fiscal_statement_or_its_disclosure_rejected():
    h, p = sample(date(2025, 12, 30))
    assert "财报基准日" in nuclear_timing_conflict(h, p)
    h.current_price_date = date(2026, 3, 30)
    assert "财报披露日" in nuclear_timing_conflict(h, p)
    h.current_price_date = date(2026, 3, 31)
    assert nuclear_timing_conflict(h, p) is None


def unavailable_bundle():
    h, p = sample(date(2026, 3, 20))
    driver = model(h, p)
    assert driver["status"] == "unavailable"
    return ReportBundle(target=h, peers=[], assumptions=assumptions(), valuations={},
        selection_notes=[], generated_at=date(2026, 11, 20), data_notes=[], risks=[],
        model_failure=[], industry=p, driver_model=driver, valuation_basis="unavailable")


def test_snapshot_and_model_switch_do_not_bypass_timing_guard():
    research = unavailable_bundle()
    workspace = prepare(research)
    assert workspace["prices"] == {}
    assert "早于财报披露日" in workspace["missing"]
    request = workspace["recipe"]
    result = calculate(request)
    assert result.valuation_basis == "unavailable"
    assert result.valuations == {}
    assert result.workbench["prices"] == {}
    assert "早于财报披露日" in result.driver_model["reason"]
    switched = {**request, "model_id": "statement", "project_inputs": {}}
    alternate = calculate(switched)
    assert alternate.valuation_basis == "unavailable"
    assert alternate.valuations == {}
    assert alternate.workbench["prices"] == {}
    assert "早于财报披露日" in alternate.driver_model["reason"]
    defaults = calculate({**switched, "action": "defaults"})
    assert defaults["prices"] == {}
    assert "早于财报披露日" in defaults["missing"]


def test_non_calendar_fiscal_year_rejected_without_project_events():
    h, p = sample(date(2026, 11, 20))
    h.latest.period_end = date(2025, 3, 31)
    h.latest.filing_date = date(2025, 5, 31)
    result = model(h, p)
    assert result["status"] == "unavailable"
    assert "并非12月31日" in result["reason"]
    assert not result.get("projections")


def test_changed_commissioning_recomputes_quote_bridge_and_price():
    h, p = sample(date(2026, 6, 9))
    driver = model(h,p)
    values = evaluate(h,assumptions(),Settings(),driver,industry_panel=p)
    research = ReportBundle(target=h,peers=[],assumptions=assumptions(),valuations=values,
        selection_notes=[],generated_at=h.current_price_date,data_notes=[],risks=[],model_failure=[],
        industry=p,driver_model=driver,valuation_basis="model")
    request = prepare(research)["recipe"]
    request["project_inputs"]["base"]["units"][1]["commercial_date"] = "2026-04-01"
    updated = calculate(request)
    assert updated.valuation_basis == "model"
    assert updated.valuations["base"].buy_price_quote != pytest.approx(values["base"].buy_price_quote)
    assert updated.workbench["prices"]["low"] == prepare(research)["prices"]["low"]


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
    assert nuclear_timing_conflict(h,p) is None
    assert model(h,p)["status"] == "ok"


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


def test_forecast_interest_and_issue_price_cannot_change_quote_balances():
    h, p = sample(date(2026, 11, 20))
    original = model(h, p)["projections"]["base"].bridge
    changed = build_driver_model(h, p, assumptions(), 7,
        overrides={"base.loan_rate": .12, "base.issue_price_fin": 2})["projections"]["base"].bridge
    assert changed["quote_bridge"] == original["quote_bridge"]
    first = changed["cash_flow_schedule"][0]
    assert first["interest"] != original["cash_flow_schedule"][0]["interest"]
    assert first["opening_cash"] == original["quote_bridge"]["opening_parent_cash"]
    assert "2026-11-20" in changed["quote_bridge"]["basis_note"]
