"""Offline reference gates, including revalidation when a report is serialized."""
from datetime import date

import pytest

from xborder import etf_reference as ref
from xborder.cli import _bundle_json
from xborder.fund_coverage import coverage_text, etf_coverage
from xborder.models import Company, CompanyHistory
from xborder.providers import gold_etf as gold, overseas_etf as foreign
from xborder.providers.etf_series import checked_bundle, receipt
from xborder.report import render_report

DAY = "2026-12-11"
TICK = "2026-12-11T17:20:00+08:00"


def src(url, **kw):
    return dict(url=url, retrieved="2026-12-13", sha256="a"*64, params=kw or None)


def sample(monkeypatch, sg):
    monkeypatch.setattr(ref, "today", lambda: date(2026, 12, 13))
    if sg:
        f = foreign.FUNDS[ref.SG]
        company = Company(key=ref.SG, yahoo=ref.SG, name=f["name"], name_en=f["name"], market="SG", exchange="SGX",
            sector="fund", subsector="index_etf", instrument_type="etf", financial_currency="SGD", price_currency="SGD",
            fiscal_year_end="06-30", description="STI", identity_metadata=dict(listing=dict(f, ticker=ref.SG,
            quote_currency="SGD", unit="份")))
        e = receipt(ref.SG)
        e.update(attempted_on="2026-12-13", observed=DAY, profile_verified=True, local_fx=1, splits=[], close=4777.29,
                 quote=dict(src(foreign.CHART.format(symbol=ref.SG)), symbol=ref.SG, close_time=TICK, observed=DAY, price=4.966),
                 index_quote=dict(src(e["history_url"]), source=e["history_url"], symbol="^STI", zone="Asia/Singapore", close_time=TICK, currency="SGD"),
                 close_days={str(y): 250 for y in range(2019, 2026)}, history_sha256="a"*64,
                 year_ends={str(y): [f"{y}-12-30", 3000+y] for y in range(2019, 2026)},
                 payments=foreign.PAYMENTS, distributions={"2026-01-02": .0932, "2026-07-01": .0967}, ttm=.1899,
                 yield_sheet=foreign.STI_YIELD, yield_close=4988.56, yield_url=foreign.STI_YIELD["source"],
                 manager=dict(src(foreign.G3B), fee=.002, fee_date="2026-06-30", tracking_end="2026-10-31",
                              nav_return_1y=.2608, benchmark_return_1y=.2647))
    else:
        company = gold.company()
        e = dict(attempted_on="2026-12-13", date=DAY, price=7.505, identity=src(gold.TRACK),
                 quote_source=src(gold.SSE, select="date,close", begin=-2, end=-1), nav_source=src(gold.OFFICIAL),
                 gold_source=src(gold.SGE, start_date=DAY, end_date=DAY),
                 official=dict(code="518660", name="黄金ETF工银", field="unitNetValue", currency="156", date=DAY, value=7.5352),
                 gold=dict(date=DAY, close=789.99, contract="Au99.99", unit="CNY/g"))
    price = 4.966 if sg else 7.505
    t = CompanyHistory(company=company, years=[], market={}, current_price=price, current_price_fin=price,
                       fx_current=1, current_price_date=date.fromisoformat(DAY))
    return ref.checked(ref.ReportBundle(target=t, peers=[], assumptions=ref.Assumptions(sector="fund", base={}, low={}, high={}),
        valuations={}, selection_notes=[], data_notes=[], risks=[], model_failure=[], generated_at=ref.today(),
        forecast_years=10, hurdles=dict(buy=.07, sell=.05, sensitivity=.09, grid=[.05, .07, .09]), cache_manifest=[],
        quality=dict(reference=True, evidence={"series" if sg else "inputs": e})))


@pytest.mark.parametrize("sg", [True, False])
def test_reference_b_discloses_limits_and_values(monkeypatch, sg):
    b = sample(monkeypatch, sg)
    d, md = _bundle_json(b), render_report(b)
    q = d["quality"]
    assert q == etf_coverage(b) and q["grade"] == "B" and q["reference"] is True
    assert coverage_text(q) in md and ("参考估值" if sg else gold.NAV_ONLY) in md and "reference=true" in md
    if not sg:
        assert q["valuation_status"] == d["valuation_status"] == "not_valued"
        assert "±5%" in md and not any(x in md for x in ("参考估值", "买入", "卖出", "门槛", "交易区"))
        assert set(d["etf_metrics"]) == {"reference", "scenarios"}
    assert all(q[k] for k in ("sources", "limitations", "reject_if", "reference_basis", "as_of"))
    assert all(s in md for s in q["limitations"] + q["reject_if"])
    assert not d["valuations"] and not d["workbench"]
    scenarios = d["etf_metrics"]["scenarios"]
    for key, rate, shock in zip(("low", "base", "high"), (.09, .07, .05), (.95, 1, 1.05)):
        v = scenarios[key]
        if sg:
            assert v["value_sgd"] == pytest.approx(.1899/rate)
            assert f"{v['value_sgd']:.4f}" in md and "缺七年 PE/PB" in md
        else:
            assert v["nav_cny"] == pytest.approx(7.5352*shock)
            assert v["premium"] == pytest.approx(7.505/(7.5352*shock)-1)
            assert f"{v['premium']:+.4%}" in md and "未独立复算" in md


@pytest.mark.parametrize("bad", ["flag", "nav", "premium", "threshold"])
def test_gold_does_not_restore_tampered_values(monkeypatch, bad):
    b = sample(monkeypatch, False)
    if bad == "flag":
        b.quality["valuation_status"] = "valued"
    elif bad == "threshold":
        b.etf_metrics["sell_price_reference"] = 98765
    else:
        b.etf_metrics["scenarios"]["low"]["nav_cny" if bad == "nav" else "premium"] = 98765
    raw = _bundle_json(b)
    assert raw["quality"]["grade"] == "C" and not raw["quality"]["evidence"]["calculation"]
    assert not raw["valuations"] and "scenarios" not in raw["etf_metrics"]
    assert "98765" not in render_report(b) and checked_bundle(checked_bundle(b)).quality["grade"] == "C"


def test_tracking_drag_caps_cash_once(monkeypatch):
    b = sample(monkeypatch, True)
    e = b.quality["evidence"]["series"]
    e["manager"]["benchmark_return_1y"] = .28
    q = checked_bundle(b).quality
    assert q["evidence"]["calculation"]["net_sgd"] == pytest.approx(4.966*(.0433*4988.56/4777.29-.0192))


@pytest.mark.parametrize("benchmark", [.2647, .28])
def test_sti_reference_thresholds(monkeypatch, benchmark):
    b = sample(monkeypatch, True)
    b.quality["evidence"]["series"]["manager"]["benchmark_return_1y"] = benchmark
    raw, md = _bundle_json(b), render_report(b)
    m, q = raw["etf_metrics"], raw["quality"]
    drag = max(.002, benchmark-.2608)
    cap = 4.966*(.0433*4988.56/4777.29-drag)
    net = min(.0932+.0967, cap)
    assert q["grade"] == "B" and q["reference"] is m["reference"] is True
    assert q["as_of"] == DAY and q["reference_basis"] == "sti_distribution"
    assert m["index_code"] == "STI" and m["unit"] == "SGD/份" and m["zone"] == "unknown"
    assert m["missing_indicators"] == ["PE", "PB", "EPS"]
    assert m["distribution"] == q["evidence"]["calculation"] == pytest.approx(dict(
        ttm_sgd=.1899, cap_sgd=cap, net_sgd=net, drag=drag, rebased_yield=.0433*4988.56/4777.29, growth=0))
    assert not {"distance", "target_price", "buy_price", "sell_price"} & m.keys()
    for s in q["sources"].values():
        assert (s.get("url") or s["source"]) in md and (s.get("retrieved") or s["reviewed"]) in md
    assert all(t in md for t in (m["reference_note"], f"{net:.4f}", f"{cap:.4f}", f"{drag:.2%}", "零增长"))
    for key, label, role, rate in [("low","低","sensitivity",.09), ("base","中","buy",.07), ("high","高","sell",.05)]:
        v = m["scenarios"][key]
        assert (v["label"], v["role"], v["rate"]) == (label, role, rate)
        assert v["value_sgd"] == m[role+"_price_reference"] == pytest.approx(net/rate)
        assert f"{rate:.2%} 对应 {net/rate:.4f} SGD/份" in md


@pytest.mark.parametrize("fault", ["index_code","reference","buy_price_reference","valuations","workbench"])
def test_sti_stale_outputs_are_rejected(monkeypatch, fault):
    b = sample(monkeypatch, True)
    if fault in ("valuations","workbench"):
        setattr(b, fault, {"base": 98765})
    else:
        b.etf_metrics[fault] = {"index_code":"SPX", "reference":False, "buy_price_reference":98765}[fault]
    raw = _bundle_json(b)
    assert raw["quality"]["grade"] == "C" and set(raw["etf_metrics"]) == {"error"}
    assert not raw["quality"]["evidence"]["calculation"] and not raw["valuations"] and not raw["workbench"]
    assert "参考买入门槛" not in render_report(b)


def test_sti_identity_failure_overwrites_both_files(monkeypatch, tmp_path):
    import json
    from xborder import cli

    def fail(*args):
        raise ref.DataUnavailable("SGX 报价缺失")

    monkeypatch.setattr(cli, "resolve_target", fail)
    md, raw = tmp_path / "report.md", tmp_path / "raw.json"
    for path in (md, raw):
        path.write_text("98765")
    assert cli.main(["report", "G3B.SI", "--offline", "--json", str(raw), "--out", str(md)]) == 1
    d = json.loads(raw.read_bytes())
    assert d["quality"]["grade"] == "C" and d["code"] == "sti_unavailable" and not d["etf_metrics"]
    assert "SGX 报价缺失" in d["message"] and d["message"] in md.read_text(encoding="utf-8")
    assert all(b"98765" not in p.read_bytes() for p in (md, raw))


def stopped(b):
    if b.target.company.key == ref.SG:
        raw = _bundle_json(b)
        assert raw["quality"]["grade"] == "C" and set(raw["etf_metrics"]) == {"error"}
        assert not raw["quality"]["evidence"]["calculation"] and "参考买入门槛" not in render_report(b)
    b.valuations = b.workbench = {"base": 98765}
    d, md = _bundle_json(b), render_report(b)
    assert d["quality"]["grade"] == "C" and d["valuation_basis"] == "unavailable"
    assert "scenarios" not in d["etf_metrics"] and not d["charts"]["valuation"]["available"]
    assert not d["valuations"] and not d["workbench"] and "98765" not in md
    assert coverage_text(d["quality"]) in md and "已停价" in md
    assert checked_bundle(checked_bundle(b)).quality["grade"] == "C"


@pytest.mark.parametrize("sg", [True, False])
@pytest.mark.parametrize("bad", ["reference", "price", "expired", "currency", "source", "zero_fx"])
def test_shared_rejections(monkeypatch, sg, bad):
    b = sample(monkeypatch, sg)
    if bad == "reference":
        del b.quality["reference"]
    elif bad == "price":
        b.target.current_price = None
    elif bad == "currency":
        from dataclasses import replace
        b.target.company = replace(b.target.company, price_currency="USD")
    elif bad == "expired":
        monkeypatch.setattr(ref, "today", lambda: date(2026, 12, 16))
    elif bad == "source":
        b.quality["sources"] = {}
    else:
        b.target.fx_current = 0
    stopped(b)


@pytest.mark.parametrize("sg,field,value", [
    (False, "official.value", None), (False, "official.value", -1), (False, "official.date", "2026-06-30"),
    (False, "official.currency", "840"), (False, "official.field", "accumulatedNetValue"),
    (False, "nav_source.url", gold.SSE), (False, "gold.date", "2026-12-10"), (False, "gold.close", 0),
    (True, "distributions", {}), (True, "ttm", 1.2), (True, "manager.fee", None),
    (True, "quote.symbol", "VOO"), (True, "index_quote.currency", "USD"), (True, "index_quote.zone", "UTC"),
    (True, "quote.close_time", "2026-12-11T17:00:00Z"), (True, "manager.tracking_end", "2026-06-30"),
    (True, "yield_sheet", None), (True, "yield_close", 0), (True, "close_days.2019", 59),
    (True, "observed", "2026-11-30"), (True, "close", 0), (True, "year_ends", {}),
    (True, "index_code", "SPX"), (True, "index_quote.symbol", "^GSPC"), (True, "payments", None),
    (True, "quote.price", None), (True, "quote.sha256", None), (True, "manager.refresh_failed", True),
    (True, "index_quote.stale", True), (True, "yield_sheet.observed", "2026-08-31"),
])
def test_reference_missing_or_conflict(monkeypatch, sg, field, value):
    b = sample(monkeypatch, sg)
    obj = b.quality["evidence"]["series" if sg else "inputs"]
    *parents, key = field.split(".")
    for k in parents:
        obj = obj[k]
    if value is None:
        del obj[key]
    else:
        obj[key] = value
    stopped(b)


def test_sgx_half_day_requires_two_closed_bars(monkeypatch):
    from datetime import datetime

    b = sample(monkeypatch, True)
    series = b.quality["evidence"]["series"]
    tick, idx = series["quote"], series["index_quote"]
    end = datetime.fromisoformat(DAY+"T12:16:00+08:00")
    period = {"currentTradingPeriod": {"regular": {"end": int(end.timestamp())}}}
    for row, clock in ((tick, "11:57:04"), (idx, "12:20:00")):
        row.update(close_time=f"{DAY}T{clock}+08:00", retrieved=DAY+"T04:30:00+00:00",
                   **foreign.sg_session(period, end))
    assert _bundle_json(b)["quality"]["grade"] == "B" and "半日市" in render_report(b)
    tick["retrieved"] = DAY+"T04:15:59+00:00"
    assert _bundle_json(b)["quality"]["grade"] == "C"
    tick["retrieved"] = idx["retrieved"]
    idx.pop("half_day_end")
    assert _bundle_json(b)["quality"]["grade"] == "C"
    assert foreign.sg_session(period, end.replace(day=10)) == {}
    assert not foreign.sg_closed(end, tick["retrieved"], {})


def test_sgx_completed_daily_bar_before_last_trade_cutoff():
    from datetime import datetime

    trade = datetime.fromisoformat("2026-12-28T16:57:42+08:00")
    end = trade.replace(hour=17, minute=0, second=0)
    meta = {"currentTradingPeriod": {"regular": {"end": int(end.timestamp())}}}
    session = foreign.sg_session(meta, trade)
    assert foreign.sg_closed(trade, "2026-12-28T13:09:03+00:00", session)
    assert not foreign.sg_closed(trade, "2026-12-28T08:59:59+00:00", session)
    assert not foreign.sg_closed(trade, end.isoformat(), {})
    assert not foreign.sg_closed(trade, end.isoformat(), dict(session, regular_end=trade.isoformat()))
    assert not foreign.sg_closed(trade, end.isoformat(), dict(session, session_source="unknown"))


def test_sgx_session_after_feed_rollover():
    from datetime import datetime

    stamp = datetime.fromisoformat("2026-12-24T11:57:04+08:00")
    later = stamp.replace(day=28, hour=17, minute=0, second=0)
    meta = {"currentTradingPeriod": {"regular": {"end": int(later.timestamp())}}}
    session = foreign.sg_session(meta, stamp)
    assert session["session_source"] == foreign.SGX_HOLIDAY_NOTICE
    assert foreign.sg_closed(stamp, "2026-12-28T00:01:00+08:00", session)
    assert not foreign.sg_session(meta, stamp.replace(day=23))
    assert not foreign.sg_closed(stamp, "2026-12-24T12:15:00+08:00", session)
    meta["currentTradingPeriod"]["regular"]["end"] = int(later.replace(day=24).timestamp())
    with pytest.raises(foreign.DataUnavailable, match="时段冲突"):
        foreign.sg_session(meta, stamp)


def test_sgx_daily_close_after_normal_session_rollover():
    from datetime import datetime
    from types import SimpleNamespace

    stamp = datetime.fromisoformat("2026-12-28T16:57:42+08:00")
    end = stamp.replace(hour=17, minute=0, second=0)
    meta = dict(symbol="G3B.SI", currency="SGD", exchangeName="SES", instrumentType="ETF",
                exchangeTimezoneName="Asia/Singapore",
                currentTradingPeriod={"regular": {"end": end.replace(day=29).timestamp()}})
    window = dict(start=end.replace(hour=9).timestamp(), end=end.timestamp())
    market = dict(meta, tradingPeriods=[[window]])
    receipt = SimpleNamespace(stale=False, refresh_failed=False, sha256="a"*64,
                              retrieved_at="2026-12-28T16:07:00Z",
                              payload={"chart": {"result": [{"meta": market}]}})
    cache = SimpleNamespace(get_json=lambda *a, **kw: receipt)
    session = foreign.sg_daily_session(meta, stamp, cache)
    assert foreign.sg_closed(stamp, receipt.retrieved_at, session)
    assert not foreign.sg_closed(stamp, stamp.isoformat(), session)
    assert not foreign.sg_closed(stamp, receipt.retrieved_at, dict(session, session_sha256=""))
    for bad in [dict(symbol="VOO"), dict(tradingPeriods=[]), dict(tradingPeriods=[[window, window]])]:
        receipt.payload["chart"]["result"][0]["meta"] = dict(market, **bad)
        with pytest.raises(foreign.DataUnavailable):
            foreign.sg_daily_session(meta, stamp, cache)


def test_sti_null_daily_requires_matching_actual_close():
    from datetime import datetime
    from types import SimpleNamespace

    end = datetime.fromisoformat("2026-12-28T17:00:00+08:00")
    tick = end.replace(minute=20)
    meta = dict(symbol="^STI", exchangeName="SES", currency="SGD", instrumentType="INDEX",
                exchangeTimezoneName="Asia/Singapore", regularMarketTime=tick.timestamp(),
                regularMarketPrice=4827.81)
    m = dict(meta, tradingPeriods=[[dict(end=end.timestamp())]], dataGranularity="5m")
    data = dict(meta=m, timestamp=[end.timestamp()], indicators={"quote":[{"close":[4827.8100586]}]})
    response = SimpleNamespace(payload={"chart":{"result":[data]}}, url="test", retrieved_at=tick.isoformat(),
                               sha256="a"*64, stale=False, refresh_failed=False)
    cache = SimpleNamespace(get_json=lambda *a, **kw: response)
    assert foreign.sti_close(None, meta, end.date(), 123) == (123, {})
    assert foreign.sti_close(cache, meta, end.date(), None)[1]["closing_bar"]["close"] == 4827.8100586
    for bad in [dict(timestamp=[end.timestamp()-300]), dict(meta=dict(m, symbol="other")),
                dict(indicators={"quote":[{"close":[4822.73]}]})]:
        response.payload["chart"]["result"][0] = dict(data, **bad)
        with pytest.raises(foreign.DataUnavailable):
            foreign.sti_close(cache, meta, end.date(), None)
