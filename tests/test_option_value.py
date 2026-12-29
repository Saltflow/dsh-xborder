from datetime import date, datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from xborder.option_market import sessions
from xborder.option_sessions import cutoff
from xborder.option_value import (
    attach_drawdowns,
    holding_price,
    inventory,
    paths,
    policy,
    price,
    render,
    value,
)


def test_calendar_and_cutoff():
    assert sessions(date(2026, 12, 31), date(2027, 1, 4)) == [
        "2026-12-31",
        "2027-01-04",
    ]
    assert not sessions(date(2027, 2, 5), date(2027, 2, 14))
    assert cutoff(datetime(2027, 1, 4, 7, tzinfo=timezone.utc), None)[0] == date(
        2027, 1, 4
    )


def test_no_listing():
    m = SimpleNamespace(
        symbol="588000",
        today=date(2026, 12, 25),
        receipts={},
        ids=lambda day, inventory: {},
    )
    result = value({"symbol": m.symbol}, m)
    assert result["candidate"] is None and "未列" in render(result)
    with pytest.raises(ValueError):
        value({"symbol": "510500"}, m)
    with pytest.raises(ValueError):
        policy({"method": "unknown"})


def test_stale_and_identity():
    a = [""] * 47
    a[2] = "0.045"
    a[7], a[20:24], a[32] = "4.0", ["0.05", "1", "0.04", "1"], "2026-12-25 14:39:59"
    a[36], a[43], a[45], a[46] = "510300", "M", "C", "2027-01-27"
    m = SimpleNamespace(
        symbol=a[36],
        vols={"123": "0.15"},
        today=date(2026, 12, 25),
        fetch=lambda *_: 'var hq_str_CON_OP_123="' + ",".join(a) + '";',
    )
    out = dict(chain=[])
    ids = {"123": "510300C2701M04000"}
    inventory(m, ids, "2026-12-25", out)
    assert "bid" not in out["chain"][0]
    a[32] = "2026-12-25 14:40:00"
    inventory(m, ids, "2026-12-25", out)
    assert out["chain"][1]["bid"] == 0.04
    a[2] = ""
    inventory(m, ids, "2026-12-25", out)
    assert "bid" not in out["chain"][2]
    a[36] = "588000"
    with pytest.raises(ValueError):
        inventory(m, ids, "2026-12-25", out)


def test_candidates_require_matching_quotes_and_funding(monkeypatch):
    day = date(2026, 12, 25)
    m = SimpleNamespace(
        symbol="510300",
        today=day,
        receipts={},
        ids=lambda *a, **k: {"1": "one", "2": "two"},
    )
    legs = [
        dict(code="one", strike=4.0, close=0.05, lots=[2,1], expiry="2027-01-27", iv=0.15, bid=0.05, ask=0.051),
        dict(code="two", strike=4.1, close=0.01, lots=[1,2], expiry="2027-01-27", iv=0.16, bid=0.01, ask=0.011),
    ]
    for leg in legs:
        leg.update(stamp="2026-12-25 14:59:59", offset_seconds=-1)
    monkeypatch.setattr(
        "xborder.option_value.inventory", lambda m, ids, d, out: out.update(chain=legs)
    )
    monkeypatch.setattr(
        "xborder.option_value.history", lambda m, d: (4.0, ["start"], np.tile([-0.0001,0.0001],100))
    )
    req = {"symbol": "510300"}
    result = value(req, m)
    assert result["status"] == "ok" and result["candidate"]["entry"] == "2026-12-28"
    assert "最低应收" in render(result)
    assert result["candidate"]["depth"] == 2
    assert result["candidate"]["horizon"] == 22
    assert result["candidate"]["unlock"] == "2027-01-25"
    assert result["candidate"]["dte"] == 30
    assert value(dict(req, params={"hurdle": 1}), m)["status"] == "no_solution"
    assert value(dict(req, params={"last": 29, "first": 20}), m)["reason"] == "dates"
    assert value(dict(req, params={"capital": 1}), m)["candidate"] is None
    del legs[0]["bid"]
    assert value(req, m)["status"] == "incomplete"


def test_same_history_cutoff():
    r = np.random.default_rng(73).normal(0, .01, 121)
    moves = paths(r, 30)
    for n in (20, 60):
        expected = [np.exp(r[i:i+30].sum()*r[-n:].std()/r[i-n:i].std()) for i in range(60, 92)]
        np.testing.assert_allclose(moves[f"rv{n}"], expected)
    with pytest.raises(ValueError):
        paths(np.zeros(150), 10)


def test_single_trade_cash_and_method():
    def run(**kw):
        return price(policy(kw), 4., dict(code="1", strike=4., bid=.06, close=.059, lots=[2,3]),
                     dict(code="2", strike=4.1, ask=.02, lots=[4,5]),
                     dict(history=np.array([.9, 1.01, 1.1]), rv20=np.array([1.03]),
                          rv60=np.array([1.02])), 30)
    a = run()
    assert a["payout"] == pytest.approx(1000)
    assert a["passing_methods"] == 0
    assert set(a["method_edges"]) == set(a["estimates"])
    assert run(method="rv60")["edge"] == a["method_edges"]["rv60"]
    assert a["option_limit"] == pytest.approx(612)
    assert a["locked"] == pytest.approx(1200)
    assert a["opening"] == pytest.approx(6674)
    assert a["reserve"] == pytest.approx(5268)
    assert a["target"] == pytest.approx(6674*.05*30/365)
    assert a["required"] == pytest.approx(1000+12+a["target"])
    assert a["edge"] == pytest.approx(a["allowed"]-a["payout"])
    assert a["net"] == pytest.approx(-612)
    assert a["holding_return"] == pytest.approx(-612/6674)
    assert a["annual_return"] == pytest.approx(-612/6674*365/30)
    assert run(capital=100000) == a
    assert run(capital=30)["annual_return"] == a["annual_return"]
    assert run(method="history")["required"] == pytest.approx(1400/3+12+a["target"])
    with pytest.raises(ValueError):
        policy({"rate": .0115})
    assert run(method="pair_max")["payout"] == pytest.approx(800)
    assert run(method="three_max")["payout"] == pytest.approx(1000)
    assert not run(capital=6600)["funded"]

def test_trade_funding_floor_and_simple_annual():
    # At 4.00/5.00 the combination margin dominates the initial funding.
    r = price(policy({}), 4, dict(code="1", strike=4., bid=.0232, close=.0232, lots=[1,1]),
              dict(code="2", strike=5., ask=.01, lots=[1,1]),
              dict.fromkeys(("history", "rv20", "rv60"), np.array([1.])), 60)
    assert r["reserve"] == 0 and r["opening"] < r["locked"] == r["peak"]
    assert r["holding_return"] == pytest.approx(.01)
    assert r["annual_return"] == pytest.approx(.01*365/60)
    assert r["method_net"]["history"] == pytest.approx(120)


def test_historical_drawdown_is_separate_from_loss_limit(tmp_path):
    row = dict(low=1.40, high=1.55, dte=58, option_limit=1228)
    o = dict(symbol="588000", spot=1.309, priced=[row], end="2026-12-25")
    attach_drawdowns(o)
    assert row["drawdown"]["fraction"] == pytest.approx(.963)
    assert row["drawdown"]["count"] == 25
    assert row["drawdown"]["excluded"] == 4
    assert row["drawdown"]["trough"] == "2025-08-27"
    attach_drawdowns(o, tmp_path / "absent.gz")
    assert row["drawdown"] is None and "暂停" in o["risk_note"]
    assert row["option_limit"] == 1228


@pytest.mark.parametrize("strategy, expected, cash, exposure", [
    ("covered_call", [-3606, 394, 2394], 3, 39606),
    ("protective_put", [-2206, -206, 3794], 203, 2206),
    ("collar", [-1812, 188, 2188], 206, 1812),
])
def test_holdings_payoffs_and_repricing(strategy, expected, cash, exposure):
    call = dict(code="C", bid=.04, strike=4.2, lots=[2, 3]) if strategy != "protective_put" else None
    put = dict(code="P", ask=.02, strike=3.8, lots=[4, 5]) if strategy != "covered_call" else None
    p = policy(dict(strategy=strategy, capital=cash, moves=[-.1, 0, .1]))
    samples = dict(history=np.array([.9, 1, 1.1]), rv20=np.array([1.2]), rv60=np.array([1.]))
    r = holding_price(p, 4, call, put, samples, 60)
    assert [x["net"] for x in r["scenarios"]] == pytest.approx(expected)
    assert r["max_loss"] == pytest.approx(exposure)
    assert r["opening"] == cash and r["peak"] == 40000 + cash and r["funded"]
    assert not holding_price(dict(p, capital=cash-1), 4, call, put, samples, 60)["funded"]
    assert r["pledged"] == (10000 if call else 0)
    assert r["net"] == min(r["method_net"].values())
    assert r["net"] == pytest.approx(r["overlay"] + r["stock_net"])
    assert r["method_net"]["history"] == pytest.approx(sum(expected)/3)
    # Reprice the call against history or the put against the rising estimate.
    method = "history" if call else "rv20"
    target = r["method_required"][method]
    if call:
        call["bid"] = (target + (200 if put else 0))/10000
    else:
        put["ask"] = -target/10000
    assert holding_price(dict(p, method=method), 4, call, put, samples, 60)["annual_return"] == pytest.approx(.05)


def test_holding_grid_matches_each_expiry_and_skips_stale_legs(monkeypatch):
    m = SimpleNamespace(symbol="510300", today=date(2026, 12, 25), receipts={}, ids=lambda *a, **k: {"1": "one"})
    def leg(side, k, month):
        return dict(code=side+str(k), side=side, strike=k, lots=[1, 1], bid=.01, ask=.02, expiry=month)
    jan, feb = "2027-01-27", "2027-02-24"
    legs = [leg("C", 4, jan), leg("P", 4, jan), leg("P", 3.9, jan), leg("P", 3.8, feb), leg("C", 4.1, feb)]
    del legs[-1]["bid"]
    monkeypatch.setattr("xborder.option_value.inventory", lambda m, ids, d, out: out.update(chain=legs))
    monkeypatch.setattr("xborder.option_value.history", lambda m, d: (4., ["start"], np.tile([-.001, .001], 100)))
    def run(k):
        return value(dict(symbol=m.symbol, params=dict(strategy=k)), m)
    o = run("holdings")
    assert [v["priced"] for v in o["coverage"].values()] == [1, 3, 2]
    assert all(x["drawdown"]["count"] > 0 for x in o["priced"])
    assert {x["drawdown"]["band"] for x in o["priced"]} == {30, 60}
    assert "平均最大回撤" in render(o)
    for k in o["strategies"]:
        assert run(k)["priced"] == [r for r in o["priced"] if r["strategy"] == k]
    assert "期权增益" in render(o)
    for bad in (dict(strategy="unknown"), dict(moves=[]), dict(moves=[-1.01])):
        with pytest.raises(ValueError):
            policy(bad)


def test_bull_uses_low_ask_high_bid_and_reprices_capital():
    p = policy(dict(strategy="bull_call"))
    buy = dict(code="L", strike=4., ask=.03, lots=[2, 3])
    sell = dict(code="H", strike=4.2, bid=.01, close=.012, lots=[4, 1])
    paths = dict(history=np.array([.9, 1.1]), rv60=np.array([1.03]), rv20=np.array([1.04]))
    r = price(p, 4., sell, buy, paths, 45)
    assert r["chosen"] == "history" and r["net"] == pytest.approx(788)
    assert r["credit"] == -200 and r["option_limit"] == 212
    assert r["locked"] == 0 and r["opening"] == r["reserve"]+306
    assert r["loss"] == .5 and r["depth"] == 3
    buy["ask"] = sell["bid"] + r["required"]/10000
    assert price(p, 4., sell, buy, paths, 45)["annual_return"] == pytest.approx(.05)
    with pytest.raises(ValueError):
        price(p, 4., buy, sell, paths, 45)


def test_hedge_drawdown_tracks_peaks_and_never_substitutes_strikes():
    from xborder.option_history import matched, summarize
    leg = dict(code="P", strike=3.8, path=[-40., 900., 800.], units=10000)
    w = dict(spot=4., dates=["a","b","c","d"], stock=[2000.,-4000.,-3000.], P=[leg])
    row = matched(w, None, -.05, policy({}))
    assert row["bare_dd"] == pytest.approx(6000/42000)
    assert row["dd"] == pytest.approx(1-36897/41957)
    assert row["total"] == pytest.approx((-3000+800-6)/40000)
    w["P"].append(dict(code="stale", strike=3.9, path=None))
    assert matched(w, None, -.025, policy({})) is None
    result = summarize([row, None])
    assert result["count"] == result["excluded"] == 1
    assert result["relief"] > 0 and result["cost"] < 0

def test_holdings_reject_future_archive():
    from xborder.option_history import attach_history
    out = dict(symbol="510300", end="2026-12-24", priced=[{}])
    assert "暂停" in attach_history(out)
    assert out["priced"][0]["drawdown"] is None


def test_bull_separate_peak_and_trough(tmp_path):
    import gzip
    import json
    source = tmp_path/"both.gz"
    pair = [1., 1.1, [.25, "a", "b"], [.7, "b", "c"]]
    book = {"510300": {"through": "2026-12-25", "30": {"a": [pair]}}}
    source.write_bytes(gzip.compress(json.dumps(book).encode()))
    trades = [dict(strategy=k, low=4, high=4.4, dte=30) for k in ("bear_call","bull_call")]
    attach_drawdowns(dict(symbol="510300", end="2026-12-25", spot=4, priced=trades), source)
    assert [x["drawdown"]["fraction"] for x in trades] == [.25, .7]


@pytest.mark.parametrize("symbol", ["510300", "588000"])
def test_paired_roll_threshold_and_same_fills(symbol):
    from xborder.option_roll import compare
    o = compare(dict(symbol=symbol, params=dict(hurdle=.05)))
    assert len(o["rows"]) == 110 and not o["gaps"]
    for r in o["rows"]:
        assert r["entered"] <= r["passed"] <= r["count"]
        base = 25000 if "bull" in r["strategy"] or "bear" in r["strategy"] else (
            49120 if symbol == "510300" else 10710)
        for x in r["ledger"]:
            assert x["signal"] < x["entry"] < x["expiry"]
            assert x["enter"] == (x["close_rate"] >= .05 and x["fill_rate"] >= .05)
        if base:
            skipped = sum(x["option_net"] for x in r["ledger"] if not x["enter"])
            assert r["gain_delta"] == pytest.approx(-skipped/base)
        assert r["relief"] == pytest.approx(r["mechanical"]["dd"]-r["gated"]["dd"])


def test_roll_signal_does_not_use_open_or_realized_path():
    from xborder.option_roll import signal
    w = dict(dates=["2025-02-03", "2025-02-04", "2025-03-14"], spot=4.)
    leg = dict(code="C", strike=4.1, signal_close=.03)
    samples = dict.fromkeys(("history", "rv20", "rv60"), np.array([1.]))
    p = policy(dict(strategy="covered_call"))
    r = signal(w, (leg, None), samples, p)
    assert r["annual_return"] >= p["hurdle"]
    leg.update(premium=1., path=[-1., 212.])
    assert signal(w, (leg, None), samples, p) == r
    assert signal(w, (leg, None), samples, p, True)["annual_return"] < p["hurdle"]


def test_protection_budget_and_delivery():
    from xborder.option_protection import assess, choose, terms

    p = terms({})
    with pytest.raises(ValueError):
        terms({"loss": .11})
    leg = dict(strike=3.8, ask=.019, code="put", lots=[2, 1])
    row = assess("protective_put", (None, leg), 3.978, 39780, 1, p, None)
    assert row["limit"] == pytest.approx(203)
    assert row["stress"] == pytest.approx(-1976)
    assert row["relief"] == pytest.approx(2002)
    w = dict(spot=3.978, P=[leg], C=[dict(strike=4, bid=.01, lots=[2, 2], code="call")])
    assert not choose("collar", w, 79560, p, True, 0)[0]["tested"]
    offer = choose("collar", w, 79560, p, True, 20000)[0]
    assert offer["n"] == 1 and not offer["meets"]


@pytest.mark.parametrize("symbol,count", [("510300", 59), ("588000", 42)])
def test_protection_replay(symbol, count):
    from xborder.option_protection import protect

    result = protect(dict(symbol=symbol), None)
    assert result["gaps"] == (["2024-07-04"] if symbol == "510300" else [])
    assert len(result["rows"]) == 5
    for r in result["rows"]:
        assert r["valid"] == len(r["trades"]) == count
        assert sum(len(a["ledger"]) for a in r["phases"]) == count
        for a in r["phases"]:
            assert a["nav"][-1] == pytest.approx(result["bare"][-1] + sum(x["net"] for x in a["ledger"]))
        for x in r["trades"]:
            if x["entered"]:
                assert x["order"]["meets"] and x["order"]["n"] == x["fill"]["n"]
                assert x["fill"]["stress"] >= -10000 and x["fill"]["coverage"] <= 1
            else:
                assert x["gain"] == x["bare_gain"]
        if r["strategy"] == "bull_call":
            assert not r["entered"]


def test_collar_tiers_share_depth_and_expiry_payoffs():
    from xborder.option_protection import choose, collar_plans, plan_text, terms

    p = terms({})

    def leg(side, k, premium, depth):
        return dict(side=side, code=f"{side}{k}", stamp="2026-12-28 14:56:00", strike=k,
                    bid=premium/10000, ask=premium/10000, lots=[depth, depth])

    w = dict(spot=3.971,
             C=[leg("C", *x) for x in [(4,698,1),(4.1,386,5),(4.2,206,1),(4.3,112,1),(4.4,64,2)]],
             P=[leg("P", *x) for x in [(3.6,121,1),(3.7,222,1),(3.8,415,6),(3.9,746,1)]])
    w["P"].append(dict(strike=3.95, reason="stale"))

    def plans(locked):
        return collar_plans(w, p, locked, *choose("collar", w, p["exposure"], p, True, locked))

    assert not plans(0)
    a = plans(50000)
    for key, stress, up, headroom in [("book",-8900,6390,1100), ("target",-9732,17224,268),
                                      ("mixed",-9998,13654,2)]:
        row = a[key]
        assert row["meets"] and row["waiting"] == (key == "target")
        assert (row["stress"],row["upside"],row["buffer"]) == pytest.approx((stress,up,headroom))
        assert ("等待成交" in plan_text(row)) == row["waiting"]
        assert row["cost"] == 12*row["n"]
        assert row["flat"] == pytest.approx(-row["debit"]-row["cost"])
        for side in "CP":
            assert sum(x["n"] for x in row["legs"] if x["side"] == side) == row["n"]
    assert {x["code"]:x["n"] for x in a["mixed"]["legs"]} == {
        "C4.1":1, "C4.2":1, "C4.3":1, "C4.4":2, "P3.8":5}
    assert all(r["n"] == 1 and not r["meets"] for r in plans(10000).values())
    w["P"] = w["P"][-1:]
    assert not plans(50000)


@pytest.mark.parametrize("bull", [False, True])
def test_one_spread_net_percentiles_and_margin(bull):
    p = policy(dict(strategy="bull_call" if bull else "bear_call"))
    lo = dict(code="L", strike=4., ask=.03, bid=.029, close=.03, lots=[2, 3])
    hi = dict(code="H", strike=4.2, ask=.011, bid=.01, close=.012, lots=[4, 1])
    paths = dict(history=np.array([.9, 1.1]*5), rv60=np.full(10, 1.01), rv20=np.full(10, 1.04))
    sell, buy = (hi, lo) if bull else (lo, hi)
    r = price(p, 4., sell, buy, paths, 45)
    assert r["sell_premium"] == (100 if bull else 290)
    assert r["buy_premium"] == (300 if bull else 110)
    assert r["short_margin_estimate"] == pytest.approx(3504 if bull else 6120)
    assert r["locked"] == pytest.approx(0 if bull else 2400)
    assert r["chosen"] == ("rv60" if bull else "rv20")
    expected = 400-200-12 if bull else 180-1600-12
    assert [r["p10"], r["net"], r["p90"]] == pytest.approx([expected]*3)
    p["method"] = "history"
    r = price(p, 4., sell, buy, paths, 45)
    assert [r["p10"], r["p90"]] == pytest.approx([-212, 1788] if bull else [-1832, 168])
