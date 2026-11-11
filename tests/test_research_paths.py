import json
from copy import deepcopy

import pytest
from xborder.business import MODEL_INPUTS, profile_from_company
from xborder.cli import main
from xborder.identity import issuer_key, known_company, normalize_listing
from xborder.research_context import ResearchGap, source_span, validate_context
from xborder.research_report import render
from xborder.simulation import (
    parameter_sensitivity,
    run_context,
)
from xborder.universe import COMPANIES

from tests.research_fixtures import context


def test_excluded_source_is_not_misreported_as_a_quote_mismatch():
    c = context()
    c["evidence"][0]["source_id"] = "excluded-mirror"
    with pytest.raises(ResearchGap, match="excluded-mirror is absent or excluded") as exc:
        validate_context(c)
    assert exc.value.code == "missing_evidence_source"


@pytest.mark.parametrize("profile", MODEL_INPUTS)
def test_each_business_runs_and_reconciles(profile):
    result = run_context(context(profile))
    assert result["status"] == "ok"
    assert (
        result["research_context"]["model_selection"]["segments"][0]["profile"]
        == profile
    )
    for scenario in result["scenarios"].values():
        for row in scenario["years"]:
            assert row["balance_residual"] == pytest.approx(0, abs=1e-7)
            assert row["cash"] + row["other_net_assets"] - row["debt"] == pytest.approx(
                row["equity"]
            )
            assert row["eps"] == pytest.approx(row["net_income"] / row["shares"])


@pytest.mark.parametrize("a,h", [("600938.SS", "00883.HK"), ("003816.SZ", "01816.HK")])
def test_same_issuer_preserves_selected_listing(a, h):
    ac, hc = known_company(a), known_company(h)
    assert issuer_key(ac) == issuer_key(hc)
    assert ac.price_currency == "CNY" and hc.price_currency == "HKD"
    assert ac.key == a
    assert normalize_listing("80700.HK") != normalize_listing("00700.HK")


@pytest.mark.parametrize("key", ["000001.SZ", "D05.SI", "8306.T"])
def test_bank_business_not_chinese_string_fallback(key):
    assert profile_from_company(COMPANIES[key]) == "bank"


def test_model_selection_invariant_to_ticker_and_changes_with_business():
    a = context("coal")
    b = deepcopy(a)
    b["identity"]["listing"]["ticker"] = "600938.SS"
    assert run_context(a)["scenarios"] == run_context(b)["scenarios"]
    assert (
        run_context(context("bank"))["research_context"]["model_selection"]
        != run_context(a)["research_context"]["model_selection"]
    )


def test_quote_conversion_does_not_change_operating_model():
    a = context()
    b = deepcopy(a)
    b["quote"].update(price=20, fx_quote_to_fin=0.5)
    b["identity"]["listing"]["quote_currency"] = "HKD"
    x, y = run_context(a)["scenarios"]["base"], run_context(b)["scenarios"]["base"]
    assert x["years"] == y["years"]
    assert y["hurdle_prices_quote"]["0.07"] == pytest.approx(
        2 * x["hurdle_prices_quote"]["0.07"]
    )
    assert x["irr"] == pytest.approx(y["irr"])


def test_bank_asset_growth_and_credit_losses_affect_income():
    c = context("bank")
    base = run_context(c)["scenarios"]["base"]["years"][0]
    c["segments"][0]["paths"]["base"]["earning_assets"]["values"][0] = 120
    grown = run_context(c)["scenarios"]["base"]["years"][0]
    assert grown["net_income"] > base["net_income"]
    assert grown["fcf"] < base["fcf"]
    c["segments"][0]["paths"]["base"]["credit_loss_rate"]["values"][0] = 0.2
    assert (
        run_context(c)["scenarios"]["base"]["years"][0]["net_income"]
        < base["net_income"]
    )


def test_insurance_lower_investment_yield_is_not_clamped():
    c = context("insurance_pc")
    base = run_context(c)["scenarios"]["base"]["years"][0]["net_income"]
    c["segments"][0]["paths"]["base"]["investment_yield"]["values"] = [-0.1, -0.1]
    assert run_context(c)["scenarios"]["base"]["years"][0]["net_income"] < base


def test_loss_and_funding_gap_are_retained_and_not_valued():
    c = context()
    c["segments"][0]["paths"]["base"]["opex"]["values"] = [10000, 10000]
    result = run_context(c)["scenarios"]["base"]
    assert result["years"][0]["net_income"] < 0
    assert result["years"][0]["cash"] < 0
    assert result["hurdle_prices_quote"]["0.07"] is None
    assert result["irr"] is None


@pytest.mark.parametrize(
    "failure", ["missing", "unit", "hash", "quote", "listing", "path"]
)
def test_invalid_input_never_silently_falls_back(failure):
    c = context()
    if failure == "missing":
        del c["segments"][0]["paths"]["base"]["price"]
    if failure == "unit":
        c["segments"][0]["paths"]["base"]["price"]["unit"] = "millions"
    if failure == "hash":
        c["sources"][0]["text"] += "tampered"
    if failure == "quote":
        c["evidence"][0]["quote"] = "not in source"
    if failure == "path":
        c["segments"][0]["paths"]["base"]["price"]["values"] = [10]
    with pytest.raises(ResearchGap):
        run_context(c, "OTHER" if failure == "listing" else None)


def test_repurchases_decrease_cash_equity_and_shares():
    c = context()
    a = run_context(c)["scenarios"]["base"]["years"][0]
    c["finance"]["base"]["buyback_cash"]["values"] = [20, 0]
    c["finance"]["base"]["shares_bought"]["values"] = [1, 0]
    b = run_context(c)["scenarios"]["base"]["years"][0]
    assert b["cash"] == pytest.approx(a["cash"] - 20)
    assert b["equity"] == pytest.approx(a["equity"] - 20)
    assert b["shares"] == a["shares"] - 1


def test_offline_cli_emits_identical_result_and_report(tmp_path):
    c = context()
    source = tmp_path / "context.json"
    out = tmp_path / "report.md"
    bundle = tmp_path / "bundle.json"
    source.write_text(json.dumps(c), encoding="utf-8")
    assert (
        main(
            [
                "report",
                "TEST",
                "--research-input",
                str(source),
                "--out",
                str(out),
                "--json",
                str(bundle),
                "--offline",
            ]
        )
        == 0
    )
    result = json.loads(bundle.read_text(encoding="utf-8"))
    assert result == run_context(c, "TEST")
    assert out.read_text(encoding="utf-8") == render(result)
    assert main(["report", "TEST", "--offline"]) == 2


def test_sensitivity_uses_same_model_and_actual_numeric_direction():
    c = context()
    prices = parameter_sensitivity(c, "operating", "price")
    costs = parameter_sensitivity(c, "operating", "unit_cost")
    assert prices[0]["buy_price"] < prices[1]["buy_price"] < prices[2]["buy_price"]
    assert costs[0]["buy_price"] > costs[1]["buy_price"] > costs[2]["buy_price"]
    assert (
        prices[1]["buy_price"]
        == run_context(c)["scenarios"]["base"]["hurdle_prices_quote"]["0.07"]
    )


def test_nuclear_construction_keeps_capex_before_revenue():
    c = context("nuclear")
    c["segments"][0]["commercial_date"] = f"{c['years'][1]}-07-01"
    result = run_context(c)["scenarios"]["base"]
    assert result["years"][0]["revenue"] == 0
    assert result["years"][0]["fcf"] < 0
    assert 0 < result["years"][1]["segments"][0]["generation_mwh"] < 1000


def test_heatmap_base_cell_matches_headline_and_keeps_model_id():
    result = run_context(context("bank"))
    grid = result["sensitivity"][0]
    assert grid["model_id"] == "bank:1"
    assert grid["cells"][3][3]["buy_price"] == pytest.approx(
        result["scenarios"]["base"]["hurdle_prices_quote"]["0.07"]
    )


def transaction_context():
    c = context("nuclear", 3)
    year = c["years"][1]
    c["segments"][0].update(transaction_id="purchase", transaction_role="acquired")
    c["transactions"] = [
        {
            "id": "purchase",
            "status": "pending",
            "scenario_dates": {
                "low": f"{year}-10-01",
                "base": f"{year}-07-01",
                "high": f"{year}-01-01",
            },
            "placement_date": f"{year}-01-01",
            "opening_includes_transaction": False,
            "opening_includes_placement": False,
            "cash_consideration": 50,
            "acquired_cash": 0,
            "goodwill": 0,
            "equity_consideration": 950,
            "retained_earnings_effect": 0,
            "assumed_debt": 0,
            "acquired_net_assets": 1000,
            "purchase_shares": 1,
            "placement_cash": 100,
            "placement_shares": 1,
            "evidence_ids": ["numbers"],
            "listed_history": [],
            "asset_history": [{"period": "synthetic", "evidence_ids": ["numbers"]}],
            "pro_forma_history": [],
        }
    ]
    return c


def test_pending_transaction_separate_and_matrix_recomputes_eps():
    c = transaction_context()
    result = run_context(c)
    assert all(row["revenue"] == 0 for row in result["scenarios"]["base"]["years"])
    assert result["pro_forma"]["base"]["years"][1]["revenue"] > 0
    cells = result["transaction_matrix"][0]["cells"]
    assert len(cells) == 9
    assert len({cell["buy_price"] for cell in cells}) > 3
    assert len({cell["eps"] for cell in cells}) > 3
    for scenario in result["pro_forma"].values():
        assert all(
            row["balance_residual"] == pytest.approx(0, abs=1e-6)
            for row in scenario["years"]
        )


def test_same_company_mixed_business_uses_segment_terminal_bases():
    coal = context("coal")
    bank = context("bank")
    bank_segment = deepcopy(bank["segments"][0])
    bank_segment["id"] = "banking"
    bank_segment["evidence_ids"] = ["bank-business"]
    coal["sources"].append({**bank["sources"][0], "id": "bank-report"})
    coal["evidence"].append(
        {**bank["evidence"][0], "id": "bank-business", "source_id": "bank-report"}
    )
    coal["segments"].append(bank_segment)
    coal["opening"].update(cash=2000, equity=2000)
    parts = run_context(coal)["scenarios"]["base"]["terminal_parts"]
    assert {p["basis"] for p in parts} == {"pe", "pb"}


def test_insurance_life_csm_release_is_not_immediate_cash():
    c = context("insurance_life")
    row = run_context(c)["scenarios"]["base"]["years"][0]
    assert row["segments"][0]["csm_release"] == 11
    assert row["net_income"] - row["fcf"] == pytest.approx(11)


def test_unknown_business_and_missing_transaction_history_are_gaps():
    c = context()
    c["evidence"][0]["quote"] = "Synthetic issuer"
    with pytest.raises(ResearchGap, match="candidates"):
        run_context(c)
    c = transaction_context()
    c["transactions"][0]["asset_history"] = []
    with pytest.raises(ResearchGap, match="audited history"):
        run_context(c)


def test_stub_period_excludes_elapsed_cashflows_and_uses_actual_discount_time():
    from datetime import date

    from xborder.simulation import present_value

    raw = context("bank", years=1)
    year = raw["years"][0] - 1
    raw["years"] = [year]
    raw["as_of"] = raw["opening"]["date"] = f"{year}-06-30"
    raw["sources"][0]["published_at"] = raw["quote"]["date"] = raw["as_of"]
    full = context("bank", years=1)
    a = run_context(full, analysis=False)["scenarios"]["base"]["years"][0]
    projection = run_context(raw, analysis=False)["scenarios"]["base"]
    b = projection["years"][0]
    fraction = (date(year + 1, 1, 1) - date(year, 7, 1)).days / (
        date(year + 1, 1, 1) - date(year, 1, 1)
    ).days
    assert b["net_income"] == pytest.approx(a["net_income"] * fraction)
    assert b["dps"] == pytest.approx(a["dps"] * fraction)
    t = (date(year, 12, 31) - date(year, 6, 30)).days / 365.25
    assert present_value(projection, 0.07) == pytest.approx(
        (b["dps"] + projection["terminal_value"]) / 1.07**t
    )


def test_stub_period_does_not_prorate_bank_balance_sheet_funding():
    raw = context("bank", years=1)
    year = raw["years"][0] - 1
    raw["years"] = [year]
    raw["as_of"] = raw["opening"]["date"] = f"{year}-06-30"
    raw["sources"][0]["published_at"] = raw["quote"]["date"] = raw["as_of"]
    for paths in raw["segments"][0]["paths"].values():
        paths["earning_assets"]["values"] = [200]
    row = run_context(raw, analysis=False)["scenarios"]["base"]["years"][0]
    detail = row["segments"][0]
    p = detail["parameters"]
    f = detail["active_fraction"]
    expected = (
        detail["net_income"]
        + (
            p["loans"] * p["credit_loss_rate"]
            + p["depreciation"]
            - p["capex"]
            - p["working_capital_change"]
        )
        * f
        - 100
    )
    assert row["fcf"] == pytest.approx(expected)


def test_opening_balance_date_cannot_silently_reuse_old_accounts():
    raw = context()
    raw["opening"]["date"] = "2000-01-01"
    with pytest.raises(ResearchGap, match="opening balances must be dated"):
        run_context(raw)


def test_bank_segment_capital_cannot_be_borrowed_from_unallocated_parent_equity():
    c = context("bank")
    c["segments"][0]["opening"]["equity"] = 1
    for annual in c["segments"][0]["paths"].values():
        annual["minimum_capital_ratio"]["values"] = [0.2, 0.2]
    projection = run_context(c, analysis=False)["scenarios"]["base"]
    assert projection["years"][0]["cash"] > 0
    assert projection["years"][0]["capital_gap"] > 0
    assert projection["years"][0]["dps"] == 0
    assert projection["hurdle_prices_quote"]["0.07"] is None


def test_life_sensitivity_rolls_csm_forward_instead_of_breaking_continuity():
    result = run_context(context("insurance_life"))
    cells = result["sensitivity"][0]["cells"]
    assert all(cell["status"] == "ok" for row in cells for cell in row)
    assert cells[3][0]["buy_price"] != cells[3][-1]["buy_price"]


def test_volume_shock_recomputes_reserves_without_ignoring_resource_limits():
    prices = parameter_sensitivity(
        run_context(context())["research_context"], "operating", "volume"
    )
    assert all(p["status"] == "ok" for p in prices)
    assert prices[0]["buy_price"] < prices[-1]["buy_price"]


def test_transaction_consideration_must_reconcile_before_simulation():
    c = transaction_context()
    c["transactions"][0]["equity_consideration"] += 1
    with pytest.raises(ResearchGap, match="do not reconcile"):
        run_context(c)


def test_guidance_is_not_silently_repeated_outside_disclosed_horizon():
    c = context()
    path = c["segments"][0]["paths"]["base"]["price"]
    path["basis"] = "guidance"
    path["guidance_years"] = [c["years"][0]]
    with pytest.raises(ResearchGap, match="guidance year"):
        run_context(c)
    path["year_basis"] = ["guidance", "assumption"]
    assert run_context(c)["status"] == "ok"


@pytest.mark.parametrize(
    "flag,value",
    [("--buy-hurdle", "0.1"), ("--forecast-years", "5"), ("--history-years", "3")],
)
def test_legacy_cli_overrides_fail_explicitly(flag, value, capsys):
    assert main(["report", "TEST", flag, value]) == 2
    assert "not applied" in capsys.readouterr().err


def test_incomplete_research_still_validates_literal_evidence():
    c = context()
    c["gaps"] = ["Missing asset audit report"]
    c["evidence"][0]["quote"] = "This quotation is not in the report"
    with pytest.raises(ResearchGap, match="quotation must match"):
        validate_context(c)


def test_invalid_context_cannot_display_unvalidated_model_selection(tmp_path):
    c = context()
    c["gaps"] = ["Missing asset audit report"]
    c["model_selection"] = {
        "segments": [{"segment_id": "fake", "model_id": "fake", "evidence_ids": []}]
    }
    source = tmp_path / "input.json"
    out = tmp_path / "out.md"
    bundle = tmp_path / "out.json"
    source.write_text(json.dumps(c), encoding="utf8")
    assert (
        main(
            [
                "report",
                "TEST",
                "--research-input",
                str(source),
                "--out",
                str(out),
                "--json",
                str(bundle),
            ]
        )
        == 0
    )
    result = json.loads(bundle.read_text(encoding="utf8"))
    assert result["status"] == "unavailable"
    assert "model_selection" not in result["research_context"]


def test_oil_trading_does_not_deplete_owned_reserves():
    c = context("oil_gas")
    a = run_context(c)["scenarios"]["base"]["years"][0]
    c["segments"][0]["paths"]["base"]["trade_volume"]["values"][0] += 10
    b = run_context(c)["scenarios"]["base"]["years"][0]
    assert b["revenue"] > a["revenue"]
    assert b["segments"][0]["closing_reserves"] == a["segments"][0]["closing_reserves"]


@pytest.mark.parametrize("profile", ["beverage", "appliances"])
def test_channel_build_increases_shipments_and_is_reversed_by_destocking(profile):
    c = context(profile)
    a = run_context(c)["scenarios"]["base"]["years"]
    c["segments"][0]["paths"]["base"]["channel_inventory_change"]["values"] = [2, -2]
    b = run_context(c)["scenarios"]["base"]["years"]
    assert b[0]["revenue"] == a[0]["revenue"] + 20
    assert b[1]["revenue"] == a[1]["revenue"] - 20
    assert b[1]["segments"][0]["channel_inventory"] == 10
    c["segments"][0]["opening"]["channel_inventory"] = 0
    c["segments"][0]["paths"]["base"]["channel_inventory_change"]["values"] = [-2, 0]
    with pytest.raises(ResearchGap, match="available inventory"):
        run_context(c)


def test_unrealized_internal_profit_is_not_a_cash_outflow():
    c = context()
    c["finance"]["base"]["payout"]["values"] = [0, 0]
    a = run_context(c)["scenarios"]["base"]["years"][0]
    c["finance"]["base"]["intersegment_revenue"]["values"][0] = 5
    c["finance"]["base"]["intersegment_cost"]["values"][0] = 3
    b = run_context(c)["scenarios"]["base"]["years"][0]
    assert b["net_income"] == a["net_income"] - 2
    assert b["cash"] == a["cash"]
    assert b["other_net_assets"] == a["other_net_assets"] - 2
    assert b["balance_residual"] == pytest.approx(0)


def test_source_span_preserves_original_layout_and_numeric_column_boundaries():
    assert (
        source_span("公司拟支付\n现金购买资产", "公司拟支付现金购买资产")
        == "公司拟支付\n现金购买资产"
    )
    assert source_span("Cash flow 10\n20", "Cash flow 1020") is None
    assert source_span("cash\nflow 100", "cash flow 100") == "cash\nflow 100"
    assert source_span("revenue 100", "revenue 101") is None


@pytest.mark.parametrize(
    "profile,volume,price,cost,capacity",
    [
        (
            "railway",
            "freight_tonne_km",
            "price_per_tonne_km",
            "unit_cost_per_tonne_km",
            "capacity_tonne_km",
        ),
        (
            "ports",
            "throughput_tonnes",
            "handling_fee",
            "unit_handling_cost",
            "capacity_tonnes",
        ),
        ("coal_chemical", "output_volume", "product_price", "coal_price", "capacity"),
    ],
)
def test_transport_and_conversion_business_drivers(
    profile, volume, price, cost, capacity
):
    c = context(profile)
    assert (
        parameter_sensitivity(c, "operating", price)[2]["buy_price"]
        > parameter_sensitivity(c, "operating", price)[0]["buy_price"]
    )
    assert (
        parameter_sensitivity(c, "operating", cost)[2]["buy_price"]
        < parameter_sensitivity(c, "operating", cost)[0]["buy_price"]
    )
    c["segments"][0]["paths"]["base"][volume]["values"][0] = (
        c["segments"][0]["paths"]["base"][capacity]["values"][0] + 1
    )
    with pytest.raises(ResearchGap, match="capacity"):
        run_context(c)
