"""Offline regression for listing quotes, optional evidence and A/H isolation."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from xborder.ah_quotes import EAST_HISTORY
from xborder.cache import Cache, DataUnavailable
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.providers.ah_market import ListingQuotes
from xborder.providers.hk_close import KLINE
from xborder.providers.yahoo import CHART, YahooProvider
from xborder.report import render_report
from xborder.repository import ResearchRepository
from xborder.universe import get_company

DAY = date(2026, 12, 14)


@pytest.fixture
def book(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    monkeypatch.setattr("xborder.cache.time.sleep", lambda *_: None)
    quotes = ListingQuotes(cache, YahooProvider(cache))
    quotes.observed = datetime(2026, 12, 14, 11, tzinfo=timezone.utc)
    return quotes


def tencent(params):
    symbol, period, *_ = params["param"].split(",")
    stamp = "2026-12-14" if period == "day" else "2026-11-30"
    return {"code": 0, "data": {symbol: {period: [[stamp, "10", "11"]]}}}


def reply(data):
    return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: data)


def test_primary_close_matches_selected_listing(book, monkeypatch):
    calls = []
    def request(url, params, **kw):
        assert url == KLINE
        calls.append(params["param"])
        return reply(tencent(params))
    monkeypatch.setattr(book.cache.session, "get", request)
    for code, fx in (("600938.SS", "CNY"), ("0883.HK", "HKD")):
        chart, notes = book.lookup(code, fx)
        assert chart.current_date == DAY and chart.currency == fx
        assert chart.current_price == 11 and chart.bars[0].adj_close is None
        assert book.lookup(code, fx)[0] is chart and "腾讯" in notes["price"]
        book.disclose(code, DAY, "目标", notes)
        notice = book.notices[-1]
        assert notice["status"] == "observed" and notice["code"] == "AH_SOURCE"
        assert notice["replacement_input"] == {"symbol": code, "provider": "tencent_ah_close"}
    assert [s.split(",")[0] for s in calls] == ["sh600938"]*2 + ["hk00883"]*2


def test_partial_tencent_then_yahoo_does_not_mix_evidence(book, monkeypatch):
    from tests.test_workbench import bundle
    from tests.test_yahoo_dates import chart_payload

    def request(url, params, **kw):
        if url == KLINE:
            if "month" in params["param"]:
                raise OSError("HTTP 403")
            return reply(tencent(params))
        assert url == CHART.format(symbol="0883.HK")
        response = chart_payload("Asia/Hong_Kong", ["2026-11-01", "2026-12-14T16:00"], [10, 30])
        data = response.get_json().payload
        data["chart"]["result"][0]["meta"]["symbol"] = "0883.HK"
        return reply(data)
    monkeypatch.setattr(book.cache.session, "get", request)
    chart, notes = book.lookup("0883.HK", "HKD")
    assert chart.current_price == 30
    assert [p["url"] for p in book.cache.manifest()] == [CHART.format(symbol="0883.HK")]
    book.disclose(chart.symbol, DAY, "目标", notes)
    b = bundle()
    b.caveats.extend(book.notices)
    notice = next(row for row in _bundle_json(b)["caveats"] if row["code"] == "AH_SOURCE")
    assert notice["as_of"] == str(DAY) and notice["status"] == "substituted"
    assert "HTTP 403" in notice["reason"] and notice["user_text"] in render_report(b)


def test_expired_backup_never_leaks_into_result(book, monkeypatch):
    cache = book.cache
    monkeypatch.setattr("xborder.cache._utc_now", lambda: "2020-01-01T00:00:00+00:00")
    url = CHART.format(symbol="0883.HK")
    params = dict(range="10y", interval="1mo", events="div,splits", includeAdjustedClose="true")
    cache._write(cache._key(url, params), url, params, {"stale": True})
    def denied(*args, **kwargs):
        raise OSError("HTTP 403")
    monkeypatch.setattr(cache.session, "get", denied)
    with pytest.raises(DataUnavailable, match="腾讯 HTTP 403，Yahoo HTTP 403"):
        book.lookup("0883.HK", "HKD")
    assert not cache._last_manifest and cache.allow_stale


def test_peer_and_other_listing_fail_independently(book, monkeypatch):
    from tests.test_workbench import bundle

    repo = ResearchRepository(Settings())
    repo.cache, repo.quotes = book.cache, book
    target = get_company("0883.HK")
    base = bundle().target
    base.company = target
    peer = get_company("0857.HK")
    monkeypatch.setattr(repo, "select_peers", lambda *args: ([peer], []))
    def load(company):
        if company == target:
            return base
        repo.cache.include_receipts([{"url": "obsolete", "stale": True}])
        return base
    monkeypatch.setattr(repo, "load_company", load)
    repo.cache.include_receipts([{"url": "current", "stale": False}])
    result, peers, notes = repo.load_bundle(target)
    assert result is base and not peers and "已跳过" in notes[0]
    assert [i["url"] for i in repo.cache.manifest()] == ["current"]
    def fail(*a):
        raise DataUnavailable("行情不可用")
    monkeypatch.setattr(book, "lookup", fail)
    assert repo.dual_listing_snapshot(target) is None
    assert [n["affected"] for n in book.notices] == [["同行"], ["A/H"]]


def test_only_selected_listing_needs_a_quote(book, monkeypatch):
    from xborder.providers.yahoo import Bar, Chart

    from tests.test_workbench import bundle

    repo = ResearchRepository(Settings())
    rows = bundle().target.years
    seen = []
    def fundamentals(company):
        seen.append(("statements", company.key))
        return rows, {}
    def price(company):
        seen.append(("price", company.key))
        bars = [Bar(row.period_end, 20, None) for row in rows]
        return Chart(company.yahoo, "HKD", 20, DAY, bars), {}
    monkeypatch.setattr(repo, "_primary_fundamentals", fundamentals)
    monkeypatch.setattr(repo, "_listing_quote", price)
    monkeypatch.setattr("xborder.share_live.apply", lambda *args: None)
    result = repo.load_company(get_company("0883.HK"))
    assert seen == [("statements", "600938.SS"), ("price", "0883.HK")]
    assert result.market and result.tsr is None
    assert result.company.price_currency == "HKD" and result.current_price == 20


def test_intraday_cache_is_not_a_close_even_within_ttl(book, monkeypatch):
    from xborder.ah_quotes import kline_params, usable_receipt
    close = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    before = "2026-12-14T07:59:00+00:00"
    assert not usable_receipt(before, close, close)
    assert usable_receipt(close.isoformat(), close, close)
    assert not usable_receipt(close.isoformat(), close, book.observed)
    cache = book.cache
    params = kline_params("hk00883", "day", 10)
    with monkeypatch.context() as patch:
        patch.setattr("xborder.cache._utc_now", lambda: before)
        cache._write(cache._key(KLINE, params), KLINE, params, tencent(params))
    cache.offline = True
    with pytest.raises(DataUnavailable, match="早于收盘"):
        book.lookup("0883.HK", "HKD")
    assert not cache._last_manifest and cache._quote_close is None


def test_wrong_backup_currency_is_not_left_in_evidence(book, monkeypatch):
    from tests.test_yahoo_dates import chart_payload

    def request(url, **kwargs):
        if url in (KLINE, EAST_HISTORY):
            raise OSError("HTTP 403")
        data = chart_payload("Asia/Hong_Kong", ["2026-11-01", "2026-12-14T16:00"], [10, 30]).get_json().payload
        data["chart"]["result"][0]["meta"].update(symbol="0883.HK", currency="CNY")
        return reply(data)
    monkeypatch.setattr(book.cache.session, "get", request)
    with pytest.raises(DataUnavailable, match="币种不一致"):
        book.lookup("0883.HK", "HKD")
    assert not book.cache._last_manifest and not book.results


def test_match_shared_source_when_checked_out_together():
    from pathlib import Path

    from xborder import ah_quotes
    module = Path(ah_quotes.__file__).resolve()
    source = next((p / "trade_eyes_keeper/src/ah_quotes/__init__.py" for p in module.parents
                   if (p / "trade_eyes_keeper/src/ah_quotes/__init__.py").is_file()), None)
    if source:
        assert module.read_text("utf8") == source.read_text("utf8"), "Run TEK scripts/sync_ah_quotes.py XBorder --write"


@pytest.mark.parametrize("status", [401, 403, 404, 429, 501])
def test_blocked_feed_advances_once_per_source(book, monkeypatch, status):
    requests = []
    def blocked(url, **kwargs):
        requests.append(url)
        return SimpleNamespace(status_code=status)
    monkeypatch.setattr(book.cache.session, "get", blocked)
    with pytest.raises(DataUnavailable, match=f"腾讯 HTTP {status}，Yahoo HTTP {status}"):
        book.lookup("0883.HK", "HKD")
    assert requests == [KLINE, CHART.format(symbol="0883.HK"), EAST_HISTORY]
    assert not book.cache._last_manifest


def test_eastmoney_only_uses_unadjusted_daily_feed(book, monkeypatch):
    rows = ["2026-11-27,12,13", "2026-11-30,11,12", "2026-12-14,13,14"]
    def request(url, params, **kwargs):
        if url != EAST_HISTORY:
            return SimpleNamespace(status_code=501 if url == KLINE else 403)
        assert params["secid"] == "116.00883" and params["fqt"] == "0"
        assert params["klt"] == "101" and params["end"] == "20261214"
        return reply({"rc": 0, "data": {"code": "00883", "market": 116, "klines": rows}})
    monkeypatch.setattr(book.cache.session, "get", request)
    chart, notes = book.lookup("0883.HK", "HKD")
    assert chart.current_price == 14 and len(chart.bars) == 1
    assert chart.bars[0].close == 12 and chart.bars[0].adj_close is None
    book.disclose(chart.symbol, DAY, "目标", notes)
    notice = book.notices[-1]
    assert "腾讯 HTTP 501，Yahoo HTTP 403，改用东方财富" in notice["user_text"]
    assert notice["source"] == EAST_HISTORY and notice["status"] == "substituted"
    assert [m["url"] for m in book.cache.manifest()] == [EAST_HISTORY]
