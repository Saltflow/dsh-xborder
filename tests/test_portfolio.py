"""Synthetic accounting cases, not certification of the seven real histories."""
from copy import deepcopy
from datetime import date, timedelta

import pytest
from xborder.portfolio import replay
from xborder.portfolio_data import DEFAULT_PORTFOLIO, load_portfolio, EVIDENCE, Ineligible, dates, probe
from xborder.portfolio_report import benchmark, evaluate, write_results
from xborder.portfolio_tax import (
    charges,
    dividend_rate,
    investor_return,
    performance,
    stamp,
)


SECURITIES = load_portfolio(DEFAULT_PORTFOLIO)["securities"]

def fixture(start="2016-07-01", end="2016-07-10", price=100.):
    days = []
    for day in dates(start, end):
        current = date.fromisoformat(day)
        q = dict(state="open" if current.weekday() < 5 else "closed", open=price, close=price,
                 fx=1., fx_buy=1., fx_sell=1., lot=1, buyable=True, sellable=True, eligible=True,
                 other_buy_rate=0., other_sell_rate=0., volume=1_000_000., adv20=1_000_000.,
                 sell_settle=(current + timedelta(days=2)).isoformat(), buy_sellable=(current + timedelta(days=1)).isoformat())
        days.append(dict(date=day, withdrawable=current.weekday() < 5, quotes={s: deepcopy(q) for s in SECURITIES}))
    return dict(schema=1, price_basis="unadjusted", days=days, actions=[],
                coverage={s: {key: dict(status="complete", source="synthetic test evidence", **{"from": start}, through=end)
                              for key in EVIDENCE} for s in SECURITIES})


def action(kind="dividend", day="2016-07-04", symbol="600036", **overrides):
    previous = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    return dict(id=f"{kind}-{day}", kind=kind, date=day, symbol=symbol, amount=10.,
                pay_date="2016-07-06", source="synthetic test action", basis="pre_event_share",
                record_date=previous, known_at=previous, currency="HKD" if SECURITIES[symbol]["market"] == "H" else "CNY", **overrides)


def run(bundle, weights=None, capital=10_000.):
    return replay(bundle, bundle["days"][0]["date"], bundle["days"][-1]["date"], weights or {"600036": 1.}, capital)


def test_initial_costs_and_cash_conserve_and_repeat_deterministically():
    b = fixture()
    result = run(b)
    first = result["daily"][0]
    assert first["assets"] == pytest.approx(10_000 - result["fills"][0]["commission"])
    assert first["cash"] == pytest.approx(90.1)
    assert first["nav"] == pytest.approx(.99901)
    assert result == run(b)
    assert result["summary"]["costs"]["stamp"] == 0
    for row in result["daily"]:
        assert row["assets"] == pytest.approx(row["nav"] * row["units"])
        assert row["cash"] >= row["tax_reserve"] + row["earmarked"] - 1e-6


@pytest.mark.parametrize("market,day,side,expected", [
    ("A", "2023-08-27", "sell", 100.), ("A", "2023-08-28", "sell", 50.),
    ("A", "2023-08-28", "buy", 0.), ("H", "2021-07-31", "buy", 100.),
    ("H", "2021-08-01", "sell", 130.), ("H", "2023-11-17", "buy", 100.),
])
def test_historical_stamp_boundaries(market, day, side, expected):
    assert stamp(market, day, side, 100_000.) == expected


def test_tax_uses_calendar_month_year_and_policy_not_future_sale():
    assert dividend_rate("A", "2016-01-31", "2016-02-29", "2016-02-01") == .2
    assert dividend_rate("A", "2016-01-31", "2016-03-01", "2016-02-01") == .1
    assert dividend_rate("A", "2015-07-01", "2016-07-01", "2015-09-08") == .1
    assert dividend_rate("A", "2015-07-01", "2016-07-02", "2015-09-08") == 0
    assert dividend_rate("A", "2013-01-01", "2016-01-01", "2015-09-07") == .05
    assert dividend_rate("A", "2010-01-01", "2012-08-01", "2012-07-01") == .10
    assert dividend_rate("H", "2010-01-01", "2020-01-01", "2019-01-01") == .20


def test_unpaid_dividend_is_receivable_not_spendable_or_double_counted():
    b = fixture()
    b["actions"] = [action()]
    for row in b["days"]:
        if row["date"] >= "2016-07-04":
            row["quotes"]["600036"].update(open=90., close=90.)
    r = run(b)
    ex, paid = r["daily"][3], r["daily"][5]
    assert ex["dividend_receivable"] == pytest.approx(99 * 10 * .8)
    assert ex["cash"] == pytest.approx(r["daily"][0]["cash"])
    assert paid["dividend_receivable"] == 0
    assert paid["assets"] == pytest.approx(ex["assets"])
    assert paid["tax_reserve"] == pytest.approx(198)
    assert paid["earmarked"] == pytest.approx(396)
    assert r["summary"]["dividend_cash_received"] == pytest.approx(990)
    assert r["summary"]["dividend_tax_paid"] == 0


def test_h_dividend_withholding_and_yearly_withdrawal_preserve_nav():
    b = fixture("2016-12-01", "2017-01-06")
    e = action(day="2016-12-05", symbol="01088")
    e["pay_date"] = "2016-12-07"
    b["actions"] = [e]
    # Initial buy incurs H stamp, leaving 99 shares.
    r = run(b, {"01088": 1.})
    assert r["summary"]["dividend_tax_paid"] == pytest.approx(198)
    assert r["summary"]["withdrawals"] == pytest.approx(396)
    assert sum(d["withdrawal"] for d in r["daily"]) == pytest.approx(396)
    day = next(d for d in r["daily"] if d["withdrawal"])
    assert day["date"] == "2017-01-02"
    assert day["assets"] == pytest.approx(day["nav"] * day["units"])
    assert r["summary"]["risk_counts"]["drawdown_50"] == 0


def test_withdrawal_itself_has_no_return_or_drawdown():
    b = fixture("2016-12-20", "2017-01-06")
    e = action(day="2016-12-21")
    e.update(amount=10., pay_date="2016-12-22")
    b["actions"] = [e]
    # Block January trading to isolate external cash flow from costs.
    for row in b["days"]:
        if row["date"] >= "2017-01-01":
            row["quotes"]["600036"].update(buyable=False, sellable=False)
    r = run(b)
    a, z = [d for d in r["daily"] if d["date"] in {"2017-01-01", "2017-01-02"}]
    assert z["assets"] == pytest.approx(a["assets"] - z["withdrawal"])
    assert z["nav"] == pytest.approx(a["nav"])


def test_selling_before_payment_preserves_entitlement_and_deferred_tax():
    b = fixture()
    b["actions"] = [action(), action(kind="forced_sale", day="2016-07-05")]
    r = run(b)
    assert r["summary"]["dividend_cash_received"] == pytest.approx(990)
    assert r["summary"]["dividend_tax_paid"] == pytest.approx(198)
    assert r["summary"]["pending_tax"] == pytest.approx(0)
    assert r["summary"]["risk_counts"]["forced_sale"] == 1
    assert next(e for e in r["events"] if e["kind"] == "forced_sale")["executed"]


def test_split_changes_shares_not_wealth_and_ex_day_buy_has_no_entitlement():
    b = fixture()
    e = action(kind="split", day="2016-07-04", factor=2.)
    b["actions"] = [e, action(day="2016-07-01")]
    for row in b["days"]:
        if row["date"] >= "2016-07-04":
            row["quotes"]["600036"].update(open=50., close=50.)
    r = run(b)
    assert r["daily"][0]["assets"] == pytest.approx(r["daily"][-1]["assets"])
    assert r["positions"][-1]["shares"] == 198
    assert r["summary"]["dividend_cash_received"] == 0


def test_cash_recovery_and_drawdown_events_not_deleted_by_rebound():
    b = fixture()
    for row in b["days"]:
        if "2016-07-04" <= row["date"] <= "2016-07-06":
            row["quotes"]["600036"].update(open=30., close=30.)
    r = run(b)
    assert r["summary"]["risk_counts"]["impairment_60"] == 1
    assert r["summary"]["risk_counts"]["drawdown_50"] == 1
    b["actions"] = [action(kind="delist_cash", day="2016-07-07")]
    b["actions"][0].update(amount=100., pay_date="2016-07-08")
    for row in b["days"]:
        if row["date"] >= "2016-07-07":
            row["quotes"]["600036"].update(state="delisted", buyable=False, sellable=False)
    result = run(b)
    assert result["summary"]["risk_counts"]["delisting"] == 1
    assert result["positions"][-1]["shares"] == 0


@pytest.mark.parametrize("mutation", [
    lambda b: b.update(price_basis="adjusted"),
    lambda b: b["days"].pop(2),
    lambda b: b["coverage"]["600036"].pop("actions"),
    lambda b: b["days"][0]["quotes"]["600036"].pop("eligible"),
    lambda b: b["days"][0]["quotes"]["600036"].update(close=float("nan")),
    lambda b: b.update(actions=[action(), action()]),
    lambda b: b.update(actions=[action(kind="unknown_merger")]),
])
def test_incomplete_or_ambiguous_evidence_blocks_results(mutation):
    b = fixture()
    mutation(b)
    with pytest.raises(Ineligible):
        run(b)


def test_gaps_never_become_zero_performance_or_zero_risk(tmp_path):
    results = evaluate({})
    assert len(results) == 15
    for result in results.values():
        assert result["summary"]["status"] == "不可评价"
        assert result["summary"]["cagr"] is None
        assert result["summary"]["risk_counts"] is None
    write_results(results, tmp_path, {})
    assert "不可评价" in (tmp_path / "portfolio_review.md").read_text(encoding="utf-8")


def test_cost_components_and_gross_benchmark_are_distinct():
    q = dict(fx=1., fx_buy=1.01, fx_sell=.99, other_buy_rate=.0001)
    c = charges("H", "2022-01-01", "buy", 1000, 100, q)
    assert c["cash"] == pytest.approx((100_000 + 100 + 130 + 10) * 1.01)
    b = fixture()
    b["benchmark"] = dict(basis="gross_total_return", source="fixture", **{"from": "2016-07-01"}, through="2016-07-10",
                          days=[dict(date=d, a_tri=100., h_tri=100., h_fx=1.) for d in dates("2016-07-01", "2016-07-10")])
    result = benchmark(b, "2016-07-01", "2016-07-10")
    assert result["summary"]["cagr"] == pytest.approx(0)
    assert result["summary"]["risk_counts"] is None
    assert performance([dict(date="2016-07-01", nav=1.), dict(date="2017-07-01", nav=0.)])["cagr"] == -1


def test_reinvestment_waits_for_next_quarter_and_cash_not_future_sale_money():
    b = fixture("2016-07-01", "2016-10-05")
    b["actions"] = [action()]
    r = run(b)
    buys = [f for f in r["fills"] if f["side"] == "buy"]
    assert {f["date"] for f in buys} == {"2016-07-01", "2016-10-03"}
    assert r["summary"]["pending_withdrawal"] == pytest.approx(445.5)
    assert all(d["cash"] >= d["tax_reserve"] + d["earmarked"] - 1e-6 for d in r["daily"])


def test_equal_allocation_and_suspension_do_not_reallocate_missing_security():
    b = fixture()
    for row in b["days"]:
        row["quotes"]["600036"].update(state="suspended", buyable=False, sellable=False)
    r = run(b, {"600036": .5, "600519": .5})
    assert r["summary"]["final_assets"] > 9990
    assert sum(f["cash"] for f in r["fills"]) < 5100
    assert not any(f["symbol"] == "600036" for f in r["fills"])


def test_partial_sales_keep_dividend_shares_and_tax_allocations_conserved():
    b = fixture("2016-07-01", "2016-08-10")
    e = action()
    e["pay_date"] = "2016-07-06"
    b["actions"] = [e, action(kind="forced_sale", day="2016-08-03")]
    for row in b["days"]:
        if row["date"] >= "2016-08-03":
            row["quotes"]["600036"]["volume"] = 400  # only 20 shares per day
    r = run(b)
    assert r["summary"]["dividend_cash_received"] == pytest.approx(990)
    assert r["summary"]["dividend_tax_paid"] == pytest.approx(99)
    assert r["summary"]["pending_tax"] == pytest.approx(0)
    assert r["summary"]["pending_withdrawal"] == pytest.approx(445.5)
    assert sum(f["shares"] for f in r["fills"] if f["side"] == "sell") == 99


def test_settlement_lag_prevents_using_unsettled_sale_proceeds():
    b = fixture("2016-09-28", "2016-10-07")
    for row in b["days"]:
        if row["date"] >= "2016-09-30":
            row["quotes"]["600036"].update(open=200., close=200.)
    r = run(b, {"600036": .5, "600519": .5})
    assert any(f["side"] == "sell" and f["date"] == "2016-10-03" for f in r["fills"])
    assert not any(f["side"] == "buy" and f["date"] == "2016-10-04" for f in r["fills"])
    assert any(f["side"] == "buy" and f["date"] == "2016-10-05" for f in r["fills"])


def test_future_action_knowledge_and_missing_payment_block_replay():
    b = fixture()
    e = action()
    e["known_at"] = "2017-01-01"
    b["actions"] = [e]
    with pytest.raises(Ineligible, match="before effective"):
        run(b)


def test_cash_delisting_uses_payment_day_fx_without_inventing_a_trade():
    b = fixture()
    e = action(kind="delist_cash", day="2016-07-04", symbol="01088")
    e.update(amount=100.)
    b["actions"] = [e]
    for row in b["days"]:
        if row["date"] >= "2016-07-04":
            row["quotes"]["01088"].update(state="delisted", buyable=False, sellable=False)
        if row["date"] >= "2016-07-06":
            row["quotes"]["01088"].update(fx=2., fx_buy=2., fx_sell=2.)
    r = run(b, {"01088": 1.})
    assert r["summary"]["final_assets"] == pytest.approx(99 * 200 + 80.1)
    assert r["summary"]["withdrawals"] == 0
    assert r["summary"]["dividend_cash_received"] == 0
    assert not any(f["side"] == "sell" for f in r["fills"])


def test_quotes_in_wrong_dividend_currency_are_not_auto_converted():
    b = fixture()
    e = action(symbol="01088")
    e["currency"] = "CNY"
    b["actions"] = [e]
    with pytest.raises(Ineligible, match="quote-currency"):
        run(b, {"01088": 1.})


def test_seven_year_three_way_replay_keeps_sample_weights_without_caps():
    b = fixture("2015-07-01", "2022-07-01")
    results = evaluate(b, windows=[2015])
    fixed, equal = results["2015-2022-fixed"], results["2015-2022-equal"]
    assert fixed["summary"]["status"] == equal["summary"]["status"] == "已测（描述性）"
    assert fixed["summary"]["weights"] == {s: spec["weight"] for s, spec in SECURITIES.items()}
    assert equal["summary"]["weights"]["01816"] == 1 / len(SECURITIES)
    assert fixed["daily"][0]["top_five"] == pytest.approx(sum(sorted((s["weight"] for s in SECURITIES.values()), reverse=True)[:5]), abs=.001)
    assert fixed["daily"][0]["energy"] == pytest.approx(sum(s["weight"] for s in SECURITIES.values() if s["cluster"] == "energy"), abs=.001)
    assert fixed["summary"]["withdrawals"] == 0
    assert fixed["summary"]["cagr"] < 0  # flat prices, real positive costs
    assert fixed["summary"]["risk_counts"] == dict(forced_sale=0, delisting=0, impairment_60=0, drawdown_50=0)
    assert results["2015-2022-market"]["summary"]["status"] == "不可评价"


def test_empty_provider_responses_are_retained_as_failures_not_no_events(monkeypatch, tmp_path):
    class EmptyResponse:
        status_code = 200
        content = b'{}'

        def raise_for_status(self):
            pass

        def json(self):
            return {}

    monkeypatch.setattr("xborder.portfolio_data.requests.get", lambda *a, **kw: EmptyResponse())
    result = probe(tmp_path)
    assert result["status"] == "不可评价"
    assert len(result["receipts"]) == sum(2 + (s["market"] == "A") for s in SECURITIES.values())
    assert all(r["status"] == "unavailable" for r in result["receipts"])
    assert len(list(tmp_path.glob("*.body"))) == sum(2 + (s["market"] == "A") for s in SECURITIES.values())


def test_window_cannot_silently_start_after_a_missing_first_session():
    b = fixture("2015-07-02", "2022-07-01")
    result = evaluate(b, windows=[2015])
    assert result["2015-2022-fixed"]["summary"]["status"] == "不可评价"


def test_investor_return_includes_withdrawals_once_and_terminal_wealth():
    rows = [dict(date="2016-01-01", assets=100., withdrawal=0.),
            dict(date="2017-01-01", assets=60., withdrawal=50.)]
    expected = 1.10 ** (365.25 / 366) - 1
    assert investor_return(rows, 100.) == pytest.approx(expected)
    rows[-1].update(assets=0., withdrawal=0.)
    assert investor_return(rows, 100.) == -1


def test_a_dividend_policy_uses_record_date_not_ex_date():
    b = fixture("2015-07-01", "2016-07-05")
    e = action(day="2015-09-08")
    e["pay_date"] = "2015-09-10"
    b["actions"] = [e]
    r = run(b)
    assert r["summary"]["dividend_tax_paid"] >= 99 * 10 * .05
    # Pre-2015-09-08 record dates retain 5% even after a year of ownership.
    assert r["summary"]["pending_withdrawal"] == pytest.approx(24.75)


def test_exchange_open_does_not_imply_bank_cash_transfer_available():
    b = fixture("2016-12-01", "2017-01-06")
    e = action(day="2016-12-05", symbol="01088")
    e["pay_date"] = "2016-12-07"
    b["actions"] = [e]
    for row in b["days"]:
        if row["date"] < "2017-01-04":
            row["withdrawable"] = False
    r = run(b, {"01088": 1.})
    assert [r["date"] for r in r["daily"] if r["withdrawal"]] == ["2017-01-04"]
