"""Synthetic calculation fixtures; never represent real fund coverage."""
from copy import deepcopy
from dataclasses import replace

import pytest

from xborder.reit_data import ReitData, ReitFund, ReitPeriod, ReitRights, ReitDistribution
from xborder.reit_math import dated_irr, hurdle_prices, npv
from xborder.reit_valuation import _compute_reit as compute_reit

SOURCE = {"url": "fixture://explicit-synthetic-assumptions"}


def sample():
    fund = ReitFund("fixture", "Synthetic fund", "SSE", "2024-01-01", "2024-02-01",
                    "20年", 100, "2026-09-30", "exact", {
                        "price": "10", "timestamp": "2026-11-27T07:00:00+00:00"}, SOURCE)
    dates = [("2025-10-01", "2025-12-31"), ("2026-01-01", "2026-03-31"),
             ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")]
    periods = [ReitPeriod(start, end, "single_quarter", "25", "10",
                         start[:4] + "-01-01", "999", "999", 100,
                         end, SOURCE, True, asset_scope="initial") for start, end in dates]
    rights = ReitRights(["Synthetic plant"], "能源", ["无偿受让"], "2026-01-01", SOURCE)
    data = ReitData(fund, periods, [], rights, [], {}, [], [SOURCE], "2026-11-28")
    evidence = {"periods": [{"end": p.end, "actual_per_unit_reported": "0.1",
                            "normalization_gaps": []} for p in periods]}
    return data, evidence


def assumptions():
    return {"projects": [{"name": "Synthetic plant", "rights_end": "2036-06-30",
                          "weight": 1, "source": SOURCE}],
            "cash_sustainability_source": SOURCE,
            "liquidation": {"asset_recovery_per_unit": 0, "opening_distributable_cash_per_unit": 0,
                            "debt_and_cost_per_unit": 0, "source": SOURCE},
            "exit_discount_rate": 0.08, "exit_discount_source": SOURCE,
            "sale_allowed_source": SOURCE}


def test_three_measures_are_distinct_and_ytd_is_not_summed():
    data, evidence = sample()
    result = compute_reit(data, evidence)
    income = result["income"]
    assert income["historical_paid"]["per_unit"] == pytest.approx(0.3)
    assert income["historical_paid"]["status"] == "observed_interval_not_ttm"
    assert income["annual_available"]["per_unit"] == 1
    assert income["annual_available"]["rate"] == 0.1
    assert income["forward_12m"]["per_unit"] == pytest.approx(0.675)
    assert income["forward_12m"]["payout_100_sensitivity"] == 0.75
    assert income["forward_12m"]["estimated"]
    assert result["lifecycle"]["irr"] is None


def test_known_nonrecurring_adjustment_blocks_forecast_but_preserves_ttm():
    data, evidence = sample()
    evidence["periods"][2]["normalization_gaps"] = ["opening cash"]
    result = compute_reit(data, evidence, assumptions())
    assert result["income"]["annual_available"]["per_unit"] == 1
    assert result["income"]["forward_12m"]["per_unit"] is None
    assert result["lifecycle"]["irr"] is None
    terms = {**assumptions(), "recurring_cash": {
        "per_unit": 0.8, "start": "2025-10-01", "end": "2026-09-30", "source": SOURCE}}
    result = compute_reit(data, evidence, terms)
    assert result["income"]["annual_available"]["per_unit"] == 1
    assert result["income"]["forward_12m"]["per_unit"] == pytest.approx(0.54)
    assert result["lifecycle"]["irr"] is not None


def test_payment_day_cutoff_and_delay_are_actual_dates():
    data, evidence = sample()
    result = compute_reit(data, evidence, {"payment_lag_days": 59})
    forward = result["income"]["forward_12m"]
    assert forward["cash_flows"][-1]["date"] == "2027-11-28"
    assert forward["per_unit"] == pytest.approx(0.9)
    assert forward["delay_30_days_sensitivity"] == pytest.approx(0.675)


def test_duplicate_announcements_and_future_publications_are_not_cash():
    data, evidence = sample()
    event = ReitDistribution("2026-11-25", "2026-11-30", "2026-12-01", None,
                             "2026-12-03", None, "0.2", "pending", SOURCE)
    data.distributions = [event, event, replace(event, announced="2026-12-01", per_unit="99")]
    result = compute_reit(data, evidence)
    assert result["income"]["forward_12m"]["per_unit"] == pytest.approx(0.875)


def test_each_project_expires_and_contract_cannot_be_extended():
    data, evidence = sample()
    terms = assumptions()
    terms["projects"] = [{"name": "a", "rights_end": "2028-06-30", "weight": 0.4, "source": SOURCE},
                         {"name": "b", "rights_end": "2051-03-30", "weight": 0.6, "source": SOURCE}]
    result = compute_reit(data, evidence, terms)
    assert result["lifecycle"]["horizon"] == "2044-01-01"
    flows = result["lifecycle"]["cash_inflows"]
    quarter = next(f for f in flows if f.get("formed_start") == "2028-07-01")
    assert quarter["amount"] == pytest.approx(0.25 * 0.9 * 0.6)
    assert max(f["date"] for f in flows) == "2044-01-01"
    assert result["residual"]["retained_future_cash"] > 0


def test_shorter_than_five_year_rights_not_five_year_irr():
    data, evidence = sample()
    terms = assumptions()
    terms["projects"][0]["rights_end"] = "2029-12-31"
    result = compute_reit(data, evidence, terms)
    assert result["lifecycle"]["irr"] is not None
    assert result["five_year"]["status"] == "not_applicable"


def test_unfunded_retirement_cost_does_not_assume_investor_top_up():
    data, evidence = sample()
    terms = assumptions()
    terms["liquidation"]["debt_and_cost_per_unit"] = 100
    result = compute_reit(data, evidence, terms)
    assert result["lifecycle"]["irr"] is None
    assert result["residual"]["unfunded_cost_per_unit"] > 0


def test_cli_json_stdout_and_summary_stderr_without_other_pipeline(monkeypatch, capsys):
    from xborder import cli
    from xborder.providers import reit
    from xborder import reit_evidence
    data, evidence = sample()
    class Provider:
        def __init__(self, cache):
            pass
        def resolve(self, code):
            assert code == "508091"
            return object()
        def load(self, company, quarter_limit):
            from xborder.reit_data import MEDIUM_TREND_RATIOS
            assert quarter_limit == MEDIUM_TREND_RATIOS + 1
            return data
    monkeypatch.setattr(reit, "ReitProvider", Provider)
    monkeypatch.setattr(reit_evidence, "valuation_evidence", lambda provider, data: evidence)
    monkeypatch.setattr(cli, "build_bundle", lambda *a, **k: pytest.fail("report pipeline called"))
    monkeypatch.setattr(cli, "load_data", lambda *a, **k: pytest.fail("corporate data path called"))
    assert cli.main(["reit", "508091", "--offline"]) == 0
    import json
    out = capsys.readouterr()
    assert json.loads(out.out)["schema_version"] == "reit-valuation-3"
    assert "lifecycle:" in out.err
    assert cli.build_parser().parse_args(["data", "508091"]).func is cli.cmd_data


def test_adjustment_bridge_evidence_and_zero_actual_cash():
    from xborder.reit_evidence import valuation_evidence
    data, _ = sample()
    data.periods = data.periods[-1:]
    data.periods[0].source = {**SOURCE, "raw_actual_table": "本期10 0.1000 -"}
    class Provider:
        def pdf(self, url, limit):
            return ["3.3.3期初现金余额100.00 3.3.4"], SOURCE
    result = valuation_evidence(Provider(), data)["periods"][0]
    assert result["actual_per_unit_reported"] == "0.1000"
    assert result["normalization_gaps"] and result["bridge_source"] == SOURCE
    data.periods[0].actual_distributed = "0"
    assert valuation_evidence(Provider(), data)["periods"][0]["actual_per_unit_reported"] == "0"


def test_paid_ttm_uses_payment_dates_and_confirmed_events():
    data, evidence = sample()
    evidence["historical_payment_coverage"] = {"start": "2025-11-28", "end": data.as_of, "source": SOURCE}
    evidence["paid_events"] = [{"paid_date": d, "per_unit": v, "confirmed_paid": True, "source": SOURCE}
                               for d, v in [("2025-11-28", 99), ("2026-01-01", 0.2), ("2026-12-01", 99)]]
    result = compute_reit(data, evidence)["income"]["historical_paid"]
    assert result["status"] == "paid_ttm"
    assert result["per_unit"] == 0.2
    evidence["paid_events"][1]["confirmed_paid"] = False
    assert compute_reit(data, evidence)["income"]["historical_paid"]["status"] != "paid_ttm"


def test_pending_distribution_requires_new_buyer_entitlement():
    data, evidence = sample()
    event = ReitDistribution("2026-11-25", "2026-11-27", "2026-11-30", None,
                             "2026-12-03", None, "0.2", "pending", SOURCE)
    data.distributions = [event]
    assert compute_reit(data, evidence)["income"]["forward_12m"]["per_unit"] == pytest.approx(0.675)
    data.distributions = [replace(event, record_date="2026-11-30", ex_date_exchange="2026-12-01")]
    income = compute_reit(data, evidence)["income"]
    assert income["forward_12m"]["per_unit"] == pytest.approx(0.875)
    assert income["historical_paid"]["per_unit"] == pytest.approx(0.3)


def test_both_irrs_reconcile_to_zero_and_fee_hurdles():
    data, evidence = sample()
    terms = {**assumptions(), "buy_fee": 0.01, "buy_fixed_fee": 0.02}
    result = compute_reit(data, evidence, terms)
    for name in ("lifecycle", "five_year"):
        path = result[name]
        assert path["status"] == "unique"
        assert abs(npv(path["cash_flows"], data.as_of, path["irr"])) < 1e-8
        for rate, quote in path["hurdle_prices"].items():
            assert quote["price"] * 1.01 + 0.02 == pytest.approx(npv(path["cash_inflows"], data.as_of, float(rate)))
    assert result["five_year"]["exit_discount_rate"] == 0.08
    changed = deepcopy(data)
    changed.fund.quote["price"] = "6"
    other = compute_reit(changed, evidence, terms)
    assert result["five_year"]["gross_sale_value"] == other["five_year"]["gross_sale_value"]
    assert result["five_year"]["irr"] != other["five_year"]["irr"]


def test_zero_asset_recovery_retains_undistributed_cash_exactly_once():
    data, evidence = sample()
    result = compute_reit(data, evidence, assumptions())
    residual = result["residual"]
    assert residual["kind"] == "zero_asset_recovery"
    assert residual["net_liquidation_per_unit"] == pytest.approx(residual["retained_future_cash"])
    assert len([f for f in result["lifecycle"]["cash_inflows"] if f["kind"] == "net_liquidation"]) == 1
    all_paid = compute_reit(data, evidence, {**assumptions(), "payout": 1})
    assert all_paid["residual"]["net_liquidation_per_unit"] == 0
    invalid = assumptions()
    invalid["liquidation"]["asset_recovery_per_unit"] = 1
    with pytest.raises(ValueError, match="positive residual"):
        compute_reit(data, evidence, invalid)


def test_multiple_roots_are_not_cherry_picked():
    flows = [{"date": d, "amount": a} for d, a in
             [("2025-01-01", -100), ("2026-01-01", 230), ("2027-01-01", -132)]]
    result = dated_irr(flows)
    assert result["irr"] is None
    assert result["status"] == "multiple_roots_possible"
    assert result["npv_table"] and result["cash_flows"] == flows


def test_negative_unique_return_and_known_hurdle_formula():
    flows = [{"date": "2025-01-01", "amount": -100}, {"date": "2026-01-01", "amount": 80}]
    assert dated_irr(flows)["irr"] == pytest.approx(-0.2)
    prices = hurdle_prices(flows[1:], "2025-01-01", 0.01, 0.5)
    assert prices["0.07"]["price"] == pytest.approx((80 / 1.07 - 0.5) / 1.01)


def test_irregular_days_and_unaffordable_fixed_cost():
    from datetime import date
    days = (date(2028, 3, 1) - date(2026, 11, 28)).days
    inflow = {"date": "2028-03-01", "amount": 100 * 1.123 ** (days / 365)}
    assert dated_irr([{"date": "2026-11-28", "amount": -100}, inflow])["irr"] == pytest.approx(0.123)
    quote = hurdle_prices([inflow], "2026-11-28", fixed=1000)["0.07"]
    assert quote["price"] is None and quote["formula_price"] < 0


def test_expansion_scopes_never_mix_old_cash_with_new_shares():
    data, evidence = sample()
    data.periods[0].asset_scope = "mixed"
    data.periods[0].available = "999999"
    for period in data.periods[1:]:
        period.asset_scope = "after:2026-01-01"
        period.shares = 200
    income = compute_reit(data, evidence)["income"]
    assert income["annual_available"]["status"] == "annualized_reference"
    assert income["annual_available"]["per_unit"] == pytest.approx(0.375 * 365 / 273)
    assert income["historical_paid"]["per_unit"] == pytest.approx(0.3)


def test_short_history_needs_recurring_cash_normalization():
    data, evidence = sample()
    data.periods = data.periods[-1:]
    evidence["periods"][-1]["normalization_gaps"] = ["opening cash is not recurring"]
    result = compute_reit(data, evidence)
    assert result["income"]["annual_available"]["per_unit"] is None
    assert result["lifecycle"]["irr"] is None
    recurring = {"per_unit": 0.1, "start": "2026-07-01", "end": "2026-09-30", "source": SOURCE}
    result = compute_reit(data, evidence, {"recurring_cash": recurring})
    assert result["income"]["annual_available"]["per_unit"] == pytest.approx(0.1 * 365 / 92)
    assert result["income"]["annual_available"]["confidence"] == "low"
    assert result["lifecycle"]["irr"] is None


def test_no_full_quarter_refuses_all_valuation():
    data, evidence = sample()
    data.periods = []
    result = compute_reit(data, evidence, assumptions())
    assert result["status"] == "unavailable"
    assert result["income"] == {}
    assert result["lifecycle"]["hurdle_prices"] is None
    assert result["fund"] and result["rights"]


def test_missing_rights_or_costs_blocks_irr_not_reported_metrics():
    data, evidence = sample()
    for missing in ("projects", "liquidation", "cash_sustainability_source"):
        terms = assumptions()
        del terms[missing]
        result = compute_reit(data, evidence, terms)
        assert result["lifecycle"]["irr"] is None
        assert result["lifecycle"]["reason"]
        assert result["income"]["annual_available"]["rate"] == 0.1


def test_missing_independent_exit_rate_blocks_only_five_year():
    data, evidence = sample()
    terms = assumptions()
    del terms["exit_discount_rate"]
    result = compute_reit(data, evidence, terms)
    assert result["lifecycle"]["irr"] is not None
    assert result["five_year"]["irr"] is None


def test_calculation_does_not_mutate_accepted_data():
    data, evidence = sample()
    before = deepcopy(data.to_dict())
    compute_reit(data, evidence, assumptions())
    assert data.to_dict() == before


@pytest.mark.parametrize("change", [{"payout": 1.1}, {"buy_fee": -0.1}, {"exit_discount_rate": float("nan")}, {"unknown": 1}])
def test_invalid_assumptions_rejected(change):
    data, evidence = sample()
    with pytest.raises(ValueError):
        compute_reit(data, evidence, {**assumptions(), **change})


def test_stale_quote_does_not_produce_rates_or_irr():
    data, evidence = sample()
    data.fund.quote["timestamp"] = "2026-10-01T07:00:00+00:00"
    result = compute_reit(data, evidence, assumptions())
    assert result["income"]["annual_available"]["per_unit"] == 1
    assert result["income"]["annual_available"]["rate"] is None
    assert result["lifecycle"]["irr"] is None


def test_price_only_changes_yields_and_irr():
    data, evidence = sample()
    full = compute_reit(data, evidence, assumptions())
    data.fund.quote.update(status="unavailable", price=None, timestamp=None, missing_close="fixture")
    partial = compute_reit(data, evidence, assumptions())
    for k in ("lifecycle", "five_year"):
        assert partial[k]["hurdle_prices"] == full[k]["hurdle_prices"]
        assert partial[k]["cash_inflows"] and partial[k]["irr"] is None
    data.fund.quote["conflict"] = True
    assert not compute_reit(data, evidence, assumptions())["lifecycle"]["hurdle_prices"]
