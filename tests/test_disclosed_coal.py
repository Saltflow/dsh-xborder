from datetime import date

import pytest
from xborder.coal_reserves import (
    disclosed_coal_plan,
    present_value,
    project_coal_reserves,
)
from xborder.coal_succession import earnings_anchor
from xborder.industry import _curated_company
from xborder.universe import get_company

from tests.test_driver_models import history


def facts():
    return _curated_company(get_company("601088.SS"))["coal_disclosures"]


def test_quote_date_plan_reconciles_consolidated_cash_and_independent_dcf():
    quote = date(2026, 11, 20)
    p = disclosed_coal_plan(facts(), quote, "base", 7)
    # Published June reserve less July–October output; estimate 20 November days.
    reserve = (22590 - (427.2 - 249.9) - 45.3 / 31 * 20) * 1e6
    assert p["reserves_tonnes"] == pytest.approx(reserve)
    assert [r["year"] for r in p["annual_plan"]] == list(range(2027, 2034))
    row = p["annual_plan"][0]
    # IFRS Q3 statement of cash flows in RMB millions (nine-month period).
    cash = (
        (92700 - 44969 - 2212 + 551 + 2456 - 3929 - 566 - 19)
        * (47317 / 57675)
        * (12 / 9)
        * 1e6
    )
    mining_share = (43862 / 72721) * (67527 / (67527 + 2284))
    output = 381.9e6 * 12 / 9
    unit = cash * mining_share / output
    assert row["production_tonnes"] == pytest.approx(output)
    assert row["coal_cash_per_tonne"] == pytest.approx(unit)
    assert row["noncoal_cash"] == pytest.approx(cash * (1 - mining_share))
    exit_value = 453033e6 * (1 - mining_share)
    assert p["noncoal_tail_value"] == pytest.approx(exit_value)
    pv = (
        sum(cash * (1 - mining_share) / 1.07**t for t in range(1, 8))
        + cash * (1 - mining_share) / .07 / 1.07**7
    )
    # Both mine budgets are in million CNY. Estimate mine 2's progress from mine 1.
    ratio = 29710/15042
    embedded = 344e6 * 2 * ratio
    paid = 1392e6 * ratio + embedded * (quote-date(2026,6,30)).days/365
    left = (29710e6-paid) * .60
    assert sum(x["development_cash"] for x in p["annual_plan"]) == pytest.approx(left)
    assert row["embedded_development_cash"] == pytest.approx(embedded * 47317/57675)
    assert all(x["reserve_additions_tonnes"] == 0 for x in p["annual_plan"])
    assert p["annual_plan"][-1]["production_tonnes"] == pytest.approx(output + 8e6)
    for t, operating in enumerate(p["annual_plan"], 1):
        used = min(reserve, operating["production_tonnes"])
        pv += (used*operating["coal_cash_per_tonne"] + operating["embedded_development_cash"]
               - operating["development_cash"])/1.07**t
        reserve -= used
    terminal_year = 7
    tail_output = output + 8e6
    tail_cash = (output - 8e6) * unit + 16e6 * unit * .60 / (47317/57675) + embedded * (47317/57675)
    while reserve > 0:
        terminal_year += 1
        used = min(reserve, tail_output)
        pv += used/tail_output * tail_cash/1.07**terminal_year
        reserve -= used
    model = project_coal_reserves(
        **{k: v for k, v in p.items() if k != "reserves_as_of"}
    )
    assert present_value(model, 0.07)["cash_flow_pv"] == pytest.approx(pv)
    exit_model = project_coal_reserves(**{k: v for k, v in dict(p, noncoal_tail_mode="exit").items() if k != "reserves_as_of"})
    assert present_value(exit_model, .07)["cash_flow_pv"] == pytest.approx(
        pv + (exit_value - cash * (1 - mining_share) / .07) / 1.07**7)
    for scenario in ("low", "high"):
        alt = disclosed_coal_plan(facts(), quote, scenario, 7)
        assert alt["annual_plan"] != p["annual_plan"]
        assert alt["reserves_tonnes"] == p["reserves_tonnes"]


def test_unpublished_operations_cannot_change_earlier_quote():
    f = facts().copy()
    quote = date(2026, 11, 10)
    old = disclosed_coal_plan(f, quote, "base", 7)
    f["operations_ytd_mt"] *= 2
    assert disclosed_coal_plan(f, quote, "base", 7) == old
    with pytest.raises(ValueError, match="报价日早于"):
        disclosed_coal_plan(f, date(2026, 10, 1), "base", 7)


@pytest.mark.parametrize(("ticker", "reserve_mt", "ten_months", "expected_dps"), [
    ("601898.SS", 12905, 104.27, .96 * 12/9 * (5.0739822/13.2586634/1.35)),
    ("601225.SS", 11511, 150.83, 1.76 * 12/9 * (9.189/9.695/1.73)),
])
def test_coal_peers_reconcile_reported_eps_and_actual_distribution(ticker, reserve_mt, ten_months, expected_dps):
    facts = _curated_company(get_company(ticker))["coal_disclosures"]
    quote = date(2026,11,26)
    plan = disclosed_coal_plan(facts, quote, "base", 7)
    assert plan["reserves_tonnes"]/1e6 == pytest.approx(reserve_mt - ten_months*(1+12/10*26/365))
    rows = project_coal_reserves(**{k: v for k,v in plan.items() if k != "reserves_as_of"})["rows"]
    # At the reference selling price the disclosed dividend anchor reconciles before
    # the attributable project spend. Include the commissioning/retirement bridge.
    schedule = plan["mine_schedule"]
    assert schedule["mine_dps"] + plan["annual_plan"][0]["noncoal_cash"] == pytest.approx(expected_dps)
    assert rows[0]["development_cash"] == pytest.approx(rows[0]["parent_spend_bn"] / schedule["shares_bn"] * schedule["payout"])
    assert 0 < rows[0]["coal_cash"] < rows[0]["total_cash"]
    assert "自产毛利" in plan["sources"]["coal_cash"]
    assert "三景共用" in plan["sources"]["coal_cash"]
    with pytest.raises(ValueError, match="报价日早于"):
        disclosed_coal_plan(facts, date(2026,10,1), "base", 7)


def test_successor_earnings_use_dated_comparable_reports_in_every_scenario():
    h = history(get_company("601898.SS"))
    h.source_notes["main_url"] = "fixture A-share CAS main indicators"
    facts = _curated_company(h.company)["coal_disclosures"]
    shares = facts["shares_bn"] * 1e9

    def report(day, filed, eps):
        return dict(period_end=day, filed=filed, updated=filed, profit=shares*eps, eps=eps, shares=shares)

    current = report("2026-09-30", "2026-10-24", .96)
    prior = report("2025-09-30", "2025-10-28", .94)
    annual = report("2025-12-31", "2026-03-28", 1.35)
    next_annual = report("2026-12-31", "2027-03-15", 1.61)
    h.cas_earnings = [current, prior, annual, next_annual]
    quote = date(2026, 11, 26)
    for scenario in ("low", "base", "high"):
        schedule = disclosed_coal_plan(facts, quote, scenario, 7, h)["mine_schedule"]
        chosen = schedule["earnings_anchor"]
        assert chosen["eps"] == pytest.approx(1.37)
        assert (chosen["period_start"], chosen["period_end"], chosen["published"]) == (
            "2025-10-01", "2026-09-30", "2026-10-24")
    assert earnings_anchor(facts, date(2027, 3, 15), h)["eps"] == pytest.approx(1.61)
    h.cas_earnings.append(report("2027-06-30", "2027-08-15", .5))
    later = earnings_anchor(facts, date(2027, 8, 15), h)
    assert later["eps"] == 1 and later["method"] == "累计6个月年化"
    for incompatible in (dict(shares=shares*2), dict(filed=None), dict(updated="2026-12-01"),
                         dict(eps=.8), dict(profit=None)):
        h.cas_earnings = [current, {**prior, **incompatible}, annual, next_annual]
        retained = earnings_anchor(facts, quote, h)
        assert retained["eps"] == pytest.approx(.96 * 12/9) and "累计" in retained["method"]
    h.cas_earnings = [current, prior, {**annual, "eps": 1.1, "profit": shares*1.1}]
    assert earnings_anchor(facts, quote, h)["method"] == "累计9个月年化"
