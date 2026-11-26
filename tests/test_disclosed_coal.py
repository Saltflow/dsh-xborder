from datetime import date

import pytest
from xborder.coal_reserves import (
    disclosed_coal_plan,
    present_value,
    project_coal_reserves,
)
from xborder.industry import _curated_company
from xborder.universe import get_company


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
        + exit_value / 1.07**7
    )
    for t in range(1, int(reserve / output) + 2):
        pv += min(output, reserve) * unit / 1.07**t
        reserve = max(0, reserve - output)
    model = project_coal_reserves(
        **{k: v for k, v in p.items() if k != "reserves_as_of"}
    )
    assert present_value(model, 0.07)["cash_flow_pv"] == pytest.approx(pv)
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
