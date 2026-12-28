import json
from datetime import date
from math import exp
from types import SimpleNamespace

import pytest
from xborder import options
from xborder.option_backtest import evaluate, replay
from xborder.option_market import Market
from xborder.option_pricing import bs, enrich, implied
from xborder.option_strategy import policy, screen

DAY = "2026-11-18"
PARAM = dict(shares=100000, fee=2, slip=.0001)


def chain(expiry="2026-12-23"):
    return [dict(code=f"{expiry}{side}{k}", side=side, strike=k, expiry=expiry, unit=10000,
                 name=f"510300{side}", close=price, volume=220)
            for side, k, price in [("C", 4.2, .05), ("P", 4., .065), ("P", 3.8, .026), ("P", 3.6, .012)]]


def test_bounds_parity_and_finite_difference():
    for side in "CP":
        def calc(s=4., vol=.25, t=.2, r=.02):
            return bs(s, 4.1, t, r, .01, vol, side)
        result = calc()
        leg = dict(close=result["price"], side=side, strike=4.1)
        recovered = implied(4, leg, .2, .02, 4*exp(.002))
        assert recovered["iv"] == pytest.approx(.25)
        for key, diff in [("delta", calc(4.00001)["price"]-result["price"]),
                          ("gamma", calc(4.00001)["delta"]-result["delta"]),
                          ("theta", (calc(t=.19999)["price"]-result["price"])/365),
                          ("rho", (calc(r=.02001)["price"]-result["price"])/100),
                          ("vega", (calc(vol=.25001)["price"]-result["price"])/100)]:
            assert recovered[key] == pytest.approx(diff/1e-5, rel=.001)
        with pytest.raises(ValueError):
            implied(4, {**leg, "close": 10}, .2, .02, 4)
    rows = [dict(side=c, strike=k, close=bs(4, k, 35/365, .02, .01, .25, c)["price"],
                 expiry="2026-12-23", unit=10000) for c in "CP" for k in (3.9, 4, 4.1)]
    enrich(DAY, 4, rows, .02)
    assert all(abs(x["iv"]-.25)<.001 for x in rows)
    bad = chain()
    enrich(DAY, 4, bad, .02)
    assert all("配对不足" in x["unpriced"] for x in bad)


def test_screen_constraints_payoff_and_no_solution():
    p = policy(PARAM)
    result = screen(DAY, 4, chain()+chain("2026-12-30"), p)
    assert len(result["candidates"]) == 3 and result["expiry"] == "2026-12-23"
    for c in result["candidates"]:
        a, b, x, y = c["legs"]
        assert a["qty"] == -b["qty"] < 10 and x["qty"] == -y["qty"] <= 5
        assert c["put_cash"] == x["qty"]*10000*y["strike"]
        assert c["cost"] == pytest.approx(c["net_premium"]+sum(z["cost"] for z in c["legs"]))
        assert c["up"]["total"] >= 28000 and c["down"]["spread"] > 0
        assert c["down"]["excess"] > 0 and c["cost"] <= 4000
        assert c["curve"][0]["spot"] == 0 and c["breakeven"]
        assert c["curve"][0]["spread"] == pytest.approx(c["down"]["spread"])
    for patch in [dict(shares=10000), dict(target=.9), dict(max_days=30)]:
        assert not screen(DAY, 4, chain(), {**p, **patch})["candidates"]
    for params in [{}, {**PARAM, "fee": -1}, {**PARAM, "shares": 1.2}, {**PARAM, "slip": float("nan")}]:
        with pytest.raises(ValueError):
            policy(params)


class Fake:
    today = date.fromisoformat(DAY)
    symbol = "510300"
    receipts = {}
    splits = []
    next_price = .08
    gap = False
    skipped = []

    def chain(self, day, div, window):
        return chain("2026-12-23" if day == DAY else "2027-01-27"), ["缺报价"] if self.gap else [], self.skipped

    def dividends(self, start, end):
        return {}

    def rate(self, day):
        raise ValueError("利率源无响应")

    def spot(self, start, end):
        return {end: 4}

    def quote(self, day, code, opening=False):
        return (self.next_price if opening else .05), 20

    def adjust(self, x, day):
        return {**x, "strike": x["strike"]*.99, "unit": 10101}

    def fetch(self, *args):
        raise ValueError("无利率")


def test_close_signal_open_execution_adjustment_and_costs():
    days = [DAY, "2026-11-19", "2026-12-16", "2026-12-17", "2026-12-18"]
    calendar = days + ["2026-12-21", "2026-12-22", "2026-12-23", "2027-01-27"]
    market = Fake()
    def run():
        return replay(market, days, calendar, dict.fromkeys(days, 4), {days[2]: .04}, policy(PARAM))
    a = run()
    assert not a["gaps"] and a["trades"][0]["day"] == days[1]
    assert a["trades"][0]["signal"] == DAY and a["trades"][0]["price"] == .08
    assert a["curve"][2]["income"] == 4000 and a["curve"][2]["put_cash"] > 0
    assert any(x["event"] == "调整" and x["unit"] == 10101 for x in a["trades"])
    assert any(x["event"] == "平仓" and x["day"] == days[3] for x in a["trades"])
    last = a["curve"][-1]
    assert last["total"]-last["stress"]["total"] == pytest.approx(a["fees"])
    assert last["total"] == pytest.approx(last["collar"]+last["spread"]-last["base"])
    market.next_price = .1
    assert run()["signals"] == a["signals"]
    evaluate(market, a)
    assert "暂停夏普" in a["rate_error"] and a["metrics"]["total"]["sharpe"] is None
    market.gap = True
    assert run()["gaps"] and len(run()["curve"]) == 1
    market.gap = False
    market.quote = lambda *args: (_ for _ in ()).throw(ValueError("开盘缺失"))
    assert run()["gaps"] and not run()["trades"]


def test_disclosures_and_cli_failure(monkeypatch, tmp_path):
    market = Fake()
    req = dict(operation="screen", symbol="510300", params=PARAM)
    result = options.research(req, market)
    assert result["rate"] is None and result["candidates"][0]["greeks"] is None
    assert "利率源无响应" in options.report(result)
    market.gap = True
    partial = options.research(req, market)
    assert partial["status"] == "incomplete" and "candidates" not in partial
    assert "暂停本次筛选" in options.report(partial)
    args = SimpleNamespace(operation="screen", symbol="159919", input=None,
                           json=tmp_path/"r.json", out=tmp_path/"r.md")
    for path in [args.json, args.out]:
        path.write_text("旧价格")
    assert options.command(args) and not json.loads(args.json.read_text(encoding="utf8"))["ok"]
    assert "旧价格" not in args.out.read_text(encoding="utf8")


def test_market_rejects_conflicting_or_missing_evidence():
    m = Market.__new__(Market)
    m.history = {"1": {DAY: [0, 1, 10]}, "2": {DAY: [1, 1, 0]}}
    assert m.quote(DAY, "1") == (1, 10)
    for code in ("1", "2"):
        with pytest.raises(ValueError):
            m.quote(DAY, code, True)
    m.changes = lambda day: {"1": dict(listed=DAY, name="wrong", expiry=DAY)}
    with pytest.raises(ValueError, match="身份"):
        m.terms(DAY, "1", "other", {})


def test_no_solution_and_incomplete_day_are_distinct():
    request = dict(operation="screen", symbol="510300", params={**PARAM, "shares": 1})
    r = options.research(request, Fake())
    assert r["status"] == "no_solution" and "未放宽约束" in options.report(r)
    r.update(operation="backtest", curve=[{"day": DAY}], gaps=["分页失败"], status="incomplete")
    assert "未形成可回测" in options.report(r)


def test_explicit_zero_friction_and_unsupported_parameters():
    request = dict(operation="screen", symbol="510300", params={**PARAM, "fee": 0})
    r = options.research(request, Fake())
    assert "假设手续费或滑点为零" in options.report(r)
    with pytest.raises(ValueError, match="未知参数"):
        options.research(dict(request, typo=1), Fake())


def test_adjustment_must_not_leave_uncovered_calls():
    market = Fake()
    market.adjust = lambda leg, day: {**leg, "unit": 150000}
    days = [DAY, "2026-11-19", "2026-11-20"]
    result = replay(market, days, days+[f"2026-12-{d}" for d in (16,17,18,21,22,23)], dict.fromkeys(days, 4),
                    {days[2]: .03}, policy(PARAM))
    assert "备兑" in result["gaps"][0] and len(result["curve"]) == 2


def test_cached_response_not_used_after_refresh_failure(tmp_path, monkeypatch):
    import requests
    from xborder import option_market
    monkeypatch.setattr(option_market, "CACHE_DIR", tmp_path)
    m = Market("159915")
    url = "https://example.invalid/"
    m.cache._write(m.cache._key(url, {}), url, {}, {"price": 1})
    assert m.fetch(url, "test")["price"] == 1
    m.cache.force = True
    monkeypatch.setattr(requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError()))
    with pytest.raises(ValueError, match="取数失败"):
        m.fetch(url, "test")
    m.pool.shutdown()


def test_missing_calendar_data_does_not_trigger_a_fabricated_roll():
    days = [DAY, "2026-11-19", "2026-11-20"]
    result = replay(Fake(), days, days, dict.fromkeys(days, 4), {}, policy(PARAM))
    assert "交易日历" in result["gaps"][0]
    assert len(result["signals"]) == 1


def test_ex_date_before_entry_cancels_an_oversized_order():
    market = Fake()
    market.adjust = lambda leg, day: {**leg, "unit": 150000}
    days = [DAY, "2026-11-19"]
    result = replay(market, days, days, dict.fromkeys(days, 4), {days[1]: .04}, policy(PARAM))
    assert not result["gaps"] and result["unhedged"] == 2
    assert "取消新组合" in result["signals"][0]["cancelled"]
    assert not any(row["event"] == "开仓" for row in result["trades"])


def test_net_spread_return_and_capture_use_different_denominators():
    from xborder.option_backtest import metrics
    rows = [dict(day="2026-01-30", base=100, total=100),
            dict(day="2026-02-27", base=110, total=107),
            dict(day="2026-03-31", base=99, total=101.65)]
    result = metrics(rows, "total", dict.fromkeys((x["day"] for x in rows), .02))
    assert result["up"]["capture"] == pytest.approx(.7)
    assert result["down"]["capture"] == pytest.approx(.5)
    assert result["drawdown"] == pytest.approx(-.05)
    assert result["sharpe"] is not None


@pytest.mark.parametrize("symbol,first,excluded", [
    ("510300", "2021-12-27", 0), ("510500", "2022-09-19", 177), ("159915", "2022-09-19", 177),
])
def test_five_year_request_and_listing_boundary(symbol, first, excluded):
    m = Fake()
    m.today = date(2026, 12, 25)
    m.symbol = symbol
    m.gap = True
    m.spot = lambda start, end: {end: 4, first: 3}
    r = options.research(dict(operation="backtest", symbol=symbol, params=PARAM), m)
    assert r["start"] == "2021-12-25" and r["coverage"]["expected"] == 1212
    assert r["curve"][0]["day"] == first and r["coverage"]["prelisting"] == excluded
    assert r["status"] == "incomplete" and "metrics" not in r
    if excluded:
        assert "上市前 177" in options.report(r)
        with pytest.raises(ValueError, match="尚未上市"):
            options.research(dict(operation="chain", symbol=symbol, end="2022-09-16"), m)
    with pytest.raises(ValueError, match="五年"):
        options.research(dict(operation="backtest", symbol=symbol, start="2021-12-24"), m)


def test_technical_uses_only_dated_closes_and_ex_dividends():
    days = options.sessions(date(2026, 1, 1), date(2026, 6, 30))
    prices = {d: 4 if i < 40 else 3 for i, d in enumerate(days)}
    prices[days[60]] = 100
    t = options.technical(days[59], days, prices, {days[40]: 1}, [])
    assert t["ma60"] == t["ma20"] == 3 and t["hv20"] == t["drawdown60"] == 0
    assert "reason" in options.technical(days[58], days, prices, {}, [])
    assert "折算" in options.technical(days[59], days, prices, {}, [days[40]])["reason"]


def test_standard_series_requires_contemporaneous_identity(monkeypatch):
    m = Market.__new__(Market)
    m.shanghai, m.verifications = True, {}
    m.history = {k: {"2021-11-25": [1, 1, 1]} for k in ("1", "2")}
    names = {"1": "510300C2201M04600", "2": "510300P2201M04600", "3": "510300C2201M04500"}
    m.ids = lambda d: names if d >= "2021-11-29" else {k: names[k] for k in m.history}
    m.changes = lambda d: {k: dict(code=k, name=names[k], expiry="2022-01-26", unit=10000,
                                   side=names[k][6]) for k in m.history}
    assert m.verify_listing("3", "2021-11-29", names)["strike"] == 4.5
    assert "逐日清单" in m.verifications["3"]["source"]
    del m.history["1"]
    with pytest.raises(ValueError, match="挂牌证据"):
        m.verify_listing("3", "2021-11-29", names)
    names["3"] = "510300C2201A04500"
    with pytest.raises(ValueError, match="挂牌证据"):
        m.verify_listing("3", "2021-11-29", names)


def test_segmented_spot_and_500_routing():
    m = Market.__new__(Market)
    m.symbol = "510500"
    urls = []
    def fetch(url, _):
        urls.append(url)
        return {"data": {"sh510500": {"day": [[url.split(",")[2], 1, 2, 3, 1, 5]]}}}
    m.fetch = fetch
    assert list(m.spot("2021-12-25", "2026-12-25")) == ["2021-12-25", "2023-12-25"]
    from xborder.ah_quotes import KLINE
    assert all(u.startswith(KLINE + "?param=sh510500,day,") for u in urls)
    assert "2023-12-24,900," in urls[0] and "2023-12-25,2026-12-25,900," in urls[1]


def test_last_calendar_day_can_be_a_weekend():
    assert options.sessions(date(2023, 12, 29), date(2023, 12, 31)) == ["2023-12-29"]
    assert options.sessions(date(2023, 12, 30), date(2023, 12, 31)) == []
    with pytest.raises(ValueError, match="非交易日"):
        options.research(dict(operation="chain", symbol="510300", end="2023-12-31"), Fake())


def test_technical_warmup_does_not_enter_performance():
    m = Fake()
    m.today = date(2026, 12, 25)
    m.chain = lambda d, *_: ([], [] if d == "2021-12-27" else ["缺报价"], [])
    m.spot = lambda a, b: dict.fromkeys(options.sessions(date.fromisoformat(a), date.fromisoformat(b)), 4)
    m.dividends = lambda *args: {}
    result = options.research(dict(operation="backtest", symbol="510300", params=PARAM), m)
    assert result["curve"][0]["day"] == "2021-12-27"
    assert result["coverage"]["spot"] == 1212 and result["coverage"]["marked"] == 2
    assert result["signals"][0]["technical"]["ma60"] == 4
    assert "预热" not in "".join(result["notes"])


def test_upside_has_no_local_reversal():
    # The old +10% winner sold nine calls at 7 and bought three 7.25/7 spreads.
    rows = [dict(code=str(i), strike=k, close=price, side=side, unit=10000, expiry="2026-12-23")
            for i, (k, price, side) in enumerate([(5, .0054, "P"), (7, .0245, "C"),
                                                (7.25, .931, "P"), (7, .70, "P"),
                                                (6.25, .1673, "P"), (5.75, .0409, "P")])]
    result = screen(DAY, 6.365, rows, policy(PARAM))
    assert result["candidates"]
    for c in result["candidates"]:
        upside = [p["total"] for p in c["curve"] if p["change"] >= 0]
        assert all(x <= y + 1e-8 for x, y in zip(upside, upside[1:]))
        assert c["down"]["spread"] > c["flat"]["spread"]
        assert c["spread_gain"] == pytest.approx(c["down"]["spread"]-c["flat"]["spread"])


def test_spread_already_at_max_when_flat_is_not_downside_protection():
    rows = chain()
    for leg, k in zip(rows, (4.8, 4.5, 4.3, 4.1)):
        leg.update(strike=k)
    result = screen(DAY, 4, rows, policy(PARAM))
    assert not result["candidates"]


def test_quote_exclusion_preserves_signal_but_held_gap_stops():
    m = Fake()
    m.skipped = [dict(day=DAY, code="absent", expiry="2026-12-23", reason="无日线")]
    days = [DAY, "2026-11-19", "2026-11-20"]
    def quote(day, code, opening=False):
        assert code != "absent"
        if day == days[2]:
            raise ValueError("持仓缺行情")
        return .06, 1
    m.quote = quote
    r = replay(m, days, days + [f"2026-12-{i}" for i in range(16, 24)], dict.fromkeys(days, 4), {}, policy(PARAM))
    assert len(r["curve"]) == 2 and "持仓缺行情" in r["gaps"][0]
    assert r["exclusions"] == m.skipped and r["signals"][0]["excluded"] == 1
    out = options.research(dict(operation="screen", symbol=m.symbol, params=PARAM), m)
    assert out["candidates"] and out["coverage"]["excluded"] == 1
    assert "absent" in options.report(out) and "增量" in options.report(out)


def test_every_upside_interval_including_beyond_target():
    from xborder.option_strategy import upside_reverses
    def pair(a, b, n):
        return (0, 0, 0, {"strike": a}, {"strike": b}, n)
    collar = pair(5, 7, 9)
    assert upside_reverses(6.365, 100000, 10000, collar, pair(7.25, 7, 3))
    assert upside_reverses(6, 100000, 10000, collar, pair(7.001, 5, 2))
    assert not upside_reverses(6, 100000, 10000, collar, pair(7, 5, 2))
    assert not upside_reverses(6, 100000, 10000, collar, pair(7.25, 7, 1))
    assert upside_reverses(4.9, 100000, 10000, collar, pair(5.1, 4.8, 3))


def test_single_quote_gap_vs_chain_failure():
    m = Market("510300")
    m.ids = lambda day: {"ok": "510300P2612M04000", "missing": "510300C2612M04000"}
    m.bars = lambda code: {DAY: [1, 1, 1]} if code == "ok" else {}
    m.terms = lambda day, code, *_: dict(code=code, expiry="2026-12-23", strike=4, side="P")
    try:
        legs, gaps, excluded = m.chain(DAY, {}, (25, 50))
        assert not gaps and [x["code"] for x in legs] == ["ok"]
        assert excluded[0]["code"] == "missing"
        assert m.chain(DAY, {})[1]
        m.bars = lambda code: {DAY: [1, 1, 0]}
        assert "全部缺报价" in m.chain(DAY, {}, (25, 50))[1][0]
        with pytest.raises(ValueError, match="无成交"):
            m.quote(DAY, "missing", True)
        m.bars = lambda code: {DAY: [1, 1, -1]}
        assert m.chain(DAY, {}, (25, 50))[1]
    finally:
        m.pool.shutdown()



def test_holiday_expiry_needs_matching_exchange_adjustment():
    m = Market("510300")
    old = dict(code="10004810", name="510300P2301M03800", listed="2022-11-24",
               side="P", unit=10000, expiry="2023-01-25")
    new = dict(old, name="510300P2301A03800", original_name=old["name"], unit=10157,
               expiry="2023-01-30")
    m.changes = lambda *_: {old["code"]: new}
    assert m.adjust(old, "2023-01-16")["expiry"] == "2023-01-30"
    assert m.expiry_checks[old["code"]]["original"] == old["expiry"]
    for drift in (dict(expiry="2023-01-31"), dict(original_name="other")):
        m.changes = lambda *_, drift=drift: {old["code"]: {**new, **drift}}
        with pytest.raises(ValueError, match="到期日冲突"):
            m.adjust(old, "2023-01-16")
