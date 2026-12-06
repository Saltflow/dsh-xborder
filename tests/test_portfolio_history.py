"""Union calendars, explicit assumptions, and strictly backward-looking carries."""
from copy import deepcopy

import pytest
from xborder.portfolio_data import DEFAULT_PORTFOLIO, load_portfolio, Ineligible, validate
from xborder.portfolio_history import (
    merge_calendars,
    normalize_actions,
    parse_cgb,
    payment_date,
    target_comparison,
)

from tests.test_portfolio import action, fixture, run


SECURITIES = load_portfolio(DEFAULT_PORTFOLIO)["securities"]

def market_data():
    a = {"2016-07-01", "2016-07-04", "2016-07-05", "2016-07-06", "2016-07-07", "2016-07-08"}
    h = a - {"2016-07-01", "2016-07-06"}
    quote = dict(open=100., close=100., high=101., low=99., volume=1_000_000.)
    prices = {"600036": {d: deepcopy(quote) for d in a | {"2016-06-30"}},
              "01088": {d: deepcopy(quote) for d in h | {"2016-06-30"}}}
    return prices, dict(A=a, H=h), {"2016-06-29": 1., "2016-06-30": 1., "2016-07-04": 2., "2016-07-07": 2.}


def normalized(prices=None, max_stale=60):
    p, calendars, fx = market_data()
    gaps = []
    rows = merge_calendars(prices or p, calendars, fx, [], "2016-07-01", "2016-07-08", gaps, max_stale)
    b = fixture("2016-07-01", "2016-07-08")
    b.update(days=rows, max_stale_sessions=max_stale)
    return b, gaps


def test_h_holiday_keeps_previous_close_and_cannot_trade():
    b, gaps = normalized()
    first = b["days"][0]
    assert first["union_open"] is True
    h = first["quotes"]["01088"]
    assert h["state"] == "closed"
    assert h["close"] == 100
    assert h["open"] is None
    assert h["price_asof"] == "2016-06-30"
    assert h["stale_days"] == h["stale_sessions"] == 1
    assert not h["buyable"] and not h["sellable"]
    result = run(b, {"600036": .5, "01088": .5}, capital=1_000_000)
    assert not any(f["symbol"] == "01088" and f["date"] == "2016-07-01" for f in result["fills"])
    assert any(f["symbol"] == "01088" and f["date"] == "2016-07-04" for f in result["fills"])
    assert any(g["field"] == "price_carry" and g["market"] == "H" for g in gaps)


def test_fx_uses_previous_observation_not_same_day_future_close():
    b, _ = normalized()
    rows = {r["date"]: r for r in b["days"]}
    assert rows["2016-07-04"]["quotes"]["01088"]["fx"] == 1
    assert rows["2016-07-05"]["quotes"]["01088"]["fx"] == 2
    assert rows["2016-07-06"]["quotes"]["01088"]["fx_asof"] == "2016-07-04"
    assert rows["2016-07-06"]["quotes"]["01088"]["fx_stale_days"] == 2


def test_known_weekend_is_not_an_all_markets_price_gap():
    b, _ = normalized()
    weekend = next(r for r in b["days"] if r["date"] == "2016-07-02")
    assert weekend["observed_quotes"] == 0
    assert weekend["union_open"] is False
    assert weekend["quotes"]["01088"]["stale_sessions"] == 1
    assert weekend["quotes"]["01088"]["stale_days"] == 2
    validate(b, "2016-07-01", "2016-07-08", {"600036", "01088"})


def test_a_holiday_h_open_also_uses_union_without_allowing_connect_trade():
    prices, calendars, fx = market_data()
    calendars["A"].remove("2016-07-05")
    prices["600036"].pop("2016-07-05")
    rows = merge_calendars(prices, calendars, fx, [], "2016-07-01", "2016-07-08", [])
    row = next(r for r in rows if r["date"] == "2016-07-05")
    assert row["union_open"]
    assert row["quotes"]["600036"]["state"] == "closed"
    assert row["quotes"]["01088"]["state"] == "open"
    assert not row["quotes"]["01088"]["buyable"]


def test_unknown_individual_bar_can_carry_but_threshold_names_security():
    prices, _, _ = market_data()
    prices["01088"].pop("2016-07-04")
    prices["01088"].pop("2016-07-05")
    b, _ = normalized(prices, max_stale=2)
    with pytest.raises(Ineligible, match="H/01088/2016-07-05/price"):
        validate(b, "2016-07-01", "2016-07-08", {"600036", "01088"})
    b["max_stale_sessions"] = 60
    assert next(r for r in b["days"] if r["date"] == "2016-07-04")["quotes"]["01088"]["state"] == "stale"
    validate(b, "2016-07-01", "2016-07-08", {"600036", "01088"})


def test_all_market_missing_on_a_known_union_day_is_a_real_gap():
    prices, _, _ = market_data()
    prices["01088"].pop("2016-07-04")
    prices["600036"].pop("2016-07-04")
    b, gaps = normalized(prices)
    with pytest.raises(Ineligible, match="2016-07-04/prices"):
        validate(b, "2016-07-01", "2016-07-08", {"600036", "01088"})
    assert any(g["level"] == "unavailable" and g["symbol"] == "ALL" for g in gaps)


def test_no_initial_price_never_backfills_from_a_future_observation():
    prices, _, _ = market_data()
    prices["01088"].pop("2016-06-30")
    b, _ = normalized(prices)
    assert b["days"][0]["quotes"]["01088"]["close"] is None
    with pytest.raises(Ineligible, match="H/01088/2016-07-01/close"):
        validate(b, "2016-07-01", "2016-07-08", {"600036", "01088"})


def test_fx_threshold_is_independent_of_fresh_stock_prices():
    b, _ = normalized()
    b["days"][3]["quotes"]["01088"]["fx_stale_sessions"] = 61
    with pytest.raises(Ineligible, match="H/01088/2016-07-04/fx"):
        validate(b, "2016-07-01", "2016-07-08", {"600036", "01088"})


def test_carried_quote_is_ex_adjusted_when_split_occurs_without_a_new_bar():
    prices, calendars, fx = market_data()
    e = action(kind="split", day="2016-07-06", symbol="01088", factor=2.)
    rows = merge_calendars(prices, calendars, fx, [e], "2016-07-01", "2016-07-08", [])
    row = next(r for r in rows if r["date"] == "2016-07-06")
    assert row["quotes"]["01088"]["close"] == 50
    assert row["quotes"]["01088"]["price_asof"] == "2016-07-05"


def test_source_payment_date_precedes_inference_and_h_t2_is_not_pay_date():
    sessions = [r["date"] for r in fixture("2016-07-01", "2016-09-01")["days"] if r["withdrawable"]]
    gaps = []
    assert payment_date(dict(date="2016-07-04", DIVIDEND_DATE="2016/08/15"), "H", sessions, gaps, "01088") == "2016-08-15"
    assert gaps == []
    assert payment_date(dict(date="2016-07-04"), "A", sessions, gaps, "600036") == "2016-07-04"
    assert payment_date(dict(date="2016-07-04"), "H", sessions, gaps, "01088") == "2016-08-01"
    assert len(gaps) == 2 and all(g["level"] == "assumed" for g in gaps)


def test_structured_a_bonus_and_h_cash_dates_are_kept_separate(monkeypatch):
    selected = {s: SECURITIES[s] for s in ("600036", "01088")}
    monkeypatch.setattr("xborder.portfolio_history.SECURITIES", selected)
    sessions = [r["date"] for r in fixture("2016-07-01", "2016-09-01")["days"] if r["withdrawable"]]
    raw = {"600036": dict(terms=[dict(EX_DIVIDEND_DATE="2016-07-04", EQUITY_RECORD_DATE="2016-07-01", NOTICE_DATE="2016-06-20",
                                     PRETAX_BONUS_RMB=10, BONUS_RATIO=1, IT_RATIO=2, BONUS_IT_RATIO=3)])}
    aux = {"div-01088": dict(result=dict(data=[dict(EX_DIVIDEND_DATE="2016/07/04", DIVIDEND_DATE="2016/08/15", NOTICE_DATE="2016-06-20",
                                                  PLAN_EXPLAIN="每股派人民币1元(相当于港币1.15元)")]))}
    events = normalize_actions(raw, aux, dict(A=sessions, H=sessions), [])
    a_div = next(e for e in events if e["symbol"] == "600036" and e["kind"] == "dividend")
    assert a_div["amount"] == 1
    assert a_div["tax_amount"] == 1.1
    assert next(e for e in events if e["kind"] == "split")["factor"] == 1.3
    assert next(e for e in events if e["symbol"] == "01088")["pay_date"] == "2016-08-15"


def test_bonus_face_value_is_taxed_but_never_paid_or_withdrawn_as_cash():
    b = fixture()
    e = action(tax_amount=11.)
    b["actions"] = [e]
    result = run(b)
    assert result["summary"]["dividend_cash_received"] == 990
    assert result["summary"]["pending_tax"] == pytest.approx(217.8)
    assert result["summary"]["pending_withdrawal"] == pytest.approx((990 - 217.8) * .5)


def test_cgb_reads_named_ten_year_government_column_not_other_curve():
    html = """<table><tr><th>Yield Curve Name</th><th>Date</th><th>5 Y</th><th>10 Y</th></tr>
    <tr><td>ChinaBond Government Bond Yield Curve</td><td>2016-06-30</td><td>1.5</td><td>3.0</td></tr>
    <tr><td>Other Curve</td><td>2016-06-30</td><td>9.0</td><td>99.0</td></tr></table>"""
    assert parse_cgb(html) == {"2016-06-30": .03}
    with pytest.raises(Ineligible):
        parse_cgb("<table><tr><td>no ten year column</td></tr></table>")


def test_cgb_uses_prior_publication_and_carries_only_backwards():
    b = fixture()
    b["target"] = dict(source="official fixture", rates={"2016-06-30": .02, "2016-07-01": .03, "2016-07-08": .20})
    summary, curve = target_comparison(b, "2016-07-01", "2016-07-07")
    assert curve[0]["target_rate"] == .06
    assert curve[1]["target_rate"] == .07
    assert curve[1]["target_nav"] == pytest.approx(1.06 ** (1 / 365.25))
    assert curve[-1]["target_source_date"] == "2016-07-01"
    assert .06 < summary["target_cagr"] < .07


def test_conditional_coverage_needs_explicit_assumption_authorization():
    b = fixture()
    b["coverage"]["600036"]["calendar"]["status"] = "conditional"
    with pytest.raises(Ineligible):
        run(b)
    b["allow_assumptions"] = True
    assert run(b)["summary"]["status"] == "条件回测"
