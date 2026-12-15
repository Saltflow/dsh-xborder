"""A/H host fault injection. HTTP, jitter and scheduler time are controlled."""
import json
import multiprocessing
from datetime import datetime, timezone
from email.utils import formatdate
from types import SimpleNamespace

import pytest
import requests
from xborder import quote_policy as policy
from xborder.ah_quotes import EAST_HISTORY, KLINE, kline_params
from xborder.cache import Cache, DataUnavailable
from xborder.providers.ah_market import ListingQuotes
from xborder.providers.yahoo import CHART, YahooProvider

from tests.test_ah_market import DAY, reply, tencent

HK = "0883.HK"
YAHOO = CHART.format(symbol=HK)
CLOSE = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
NOW = CLOSE.timestamp() + 120


class Clock:
    def __init__(self):
        self.now = NOW
        self.sleeps = []

    def time(self):
        return self.now

    monotonic = time

    def time_ns(self):
        return int(self.now * 1e9)

    def sleep(self, seconds):
        assert seconds > 0
        self.sleeps.append(seconds)
        self.now += seconds


def quotes(root, request, **options):
    cache = Cache(root, **options)
    cache.session.get = request
    book = ListingQuotes(cache, YahooProvider(cache))
    book.sessions["HK"] = DAY, CLOSE
    return book


def http(status, after=None):
    return SimpleNamespace(status_code=status, headers={"Retry-After": after})


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(policy, "time", clock)
    monkeypatch.setattr(policy.random, "uniform", lambda low, high: (low + high) / 2)

    class DateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock.now, tz)

    monkeypatch.setattr("xborder.cache.datetime", DateTime)
    return clock


def east():
    return reply({"rc": 0, "data": {"code": "00883", "market": 116,
                  "klines": ["2026-11-30,11,12", "2026-12-14,13,14"]}})


def test_recovery_only_retries_disconnected_source(tmp_path, clock):
    calls = []

    def request(url, **kw):
        assert kw["timeout"] == (3, 8) and not kw["allow_redirects"]
        calls.append(url)
        if len(calls) == 3:
            raise requests.ConnectionError("connection aborted")
        return {KLINE: http(501), YAHOO: http(403), EAST_HISTORY: east()}[url]

    book = quotes(tmp_path, request)
    chart, notes = book.lookup(HK, "HKD")
    assert calls == [KLINE, YAHOO, EAST_HISTORY, EAST_HISTORY]
    assert clock.sleeps == [1]
    assert chart.current_price == 14 and "腾讯 HTTP 501，Yahoo HTTP 403" in notes["price"]
    assert [r["url"] for r in book.cache.manifest()] == [EAST_HISTORY]


@pytest.mark.parametrize("failure,attempts", [
    (408, 2), (500, 2), (502, 2), (503, 2), (504, 2), (501, 1),
    (requests.ReadTimeout(), 2), (requests.ConnectTimeout(), 2),
    (ConnectionResetError(), 2), (requests.exceptions.SSLError(), 1),
])
def test_no_sleep_after_final_failure(tmp_path, clock, failure, attempts):
    calls = []

    def request(url, **kw):
        calls.append(url)
        if isinstance(failure, Exception):
            raise failure
        return http(failure)

    book = quotes(tmp_path, request)
    with pytest.raises(DataUnavailable, match="行情不可用"):
        book.lookup(HK, "HKD")
    # Six transient requests leave two slots in the same chain for round two.
    recovery = [KLINE, YAHOO] if attempts == 2 else []
    assert calls == [KLINE] * attempts + [YAHOO] * attempts + [EAST_HISTORY] * attempts + recovery
    assert clock.sleeps == ([1, 1, 1, 4] if recovery else [])
    assert book.cache.manifest() == []
    for file in (tmp_path / ".quote-policy").glob("*.json"):
        count = 2 if recovery and file.stem != "eastmoney" else 1
        assert len(json.loads(file.read_text())["failures"]) == count


@pytest.mark.parametrize("status,after,wait", [
    (429, "4", None), (503, "40", None), (503, "4", 4),
    (503, formatdate(NOW + 5, usegmt=True), 5), (503, "invalid", 1),
])
def test_retry_after(tmp_path, clock, status, after, wait):
    calls = []

    def request(url, **kw):
        calls.append(url)
        return http(status, after) if url == KLINE else http(403)

    book = quotes(tmp_path, request)
    with pytest.raises(DataUnavailable, match=f"腾讯 HTTP {status}"):
        book.lookup(HK, "HKD")
    recovery = wait and not after.isdecimal()
    assert calls.count(KLINE) == (3 if recovery else 2 if wait else 1)
    assert clock.sleeps == ([wait, 4] if recovery else [wait] if wait else [])
    if after.isdecimal():
        with pytest.raises(DataUnavailable, match="腾讯 来源冷却中"):
            quotes(tmp_path, request).lookup("0857.HK", "HKD")
        assert calls.count(KLINE) == (2 if wait else 1)


@pytest.mark.parametrize("bad", ["identity", "price", "month", "json"])
def test_http_success_is_not_valid_until_complete(tmp_path, clock, bad):
    calls = []

    def request(url, params, **kw):
        calls.append(url)
        if url != KLINE:
            return http(403)
        if bad == "identity":
            return reply({"code": 0, "data": {}})
        if bad == "price":
            return reply({"code": 0, "data": {"hk00883": {"day": [[str(DAY), "1", "0"]]}}})
        if bad == "json":
            return SimpleNamespace(status_code=200, json=lambda: json.loads("{"))
        return http(501) if "month" in params["param"] else reply(tencent(params))

    book = quotes(tmp_path, request)
    with pytest.raises(DataUnavailable):
        book.lookup(HK, "HKD")
    assert calls.count(KLINE) == (2 if bad == "month" else 1)
    assert not list(tmp_path.glob("*.cache.json")) and not book.cache.manifest()
    assert len(json.loads((tmp_path / ".quote-policy/tencent.json").read_text())["failures"]) == 1


def test_rolling_failures_and_one_probe_across_symbols(tmp_path, clock):
    calls = []

    def request(url, **kw):
        calls.append((url, clock.now))
        return http(503 if clock.now >= NOW + 32 else 403)

    def rejected(symbol, message):
        with pytest.raises(DataUnavailable, match=message):
            quotes(tmp_path, request).lookup(symbol, "HKD")

    for code in [HK, "0857.HK", "0700.HK"]:
        rejected(code, "腾讯 HTTP 403")
    assert [t - NOW for u, t in calls if u == KLINE] == [0, 0.5, 1]
    assert [t - NOW for u, t in calls if u == EAST_HISTORY] == [0, 1, 2]
    assert [t - NOW for u, t in calls if "yahoo" in u] == [0, 1, 2]
    rejected(HK, "腾讯 来源冷却中.*Yahoo 来源冷却中.*东方财富 来源冷却中")
    assert len(calls) == 9
    clock.now += 30
    rejected(HK, "腾讯 HTTP 503")
    assert len(calls) == 12
    rejected(HK, "腾讯 来源冷却中")
    assert len(calls) == 12
    clock.now += 30
    book = quotes(tmp_path, lambda url, params, **kw: reply(tencent(params)))
    assert book.lookup(HK, "HKD")[0].current_price == 11
    state = json.loads((tmp_path / ".quote-policy/tencent.json").read_text())
    assert not state["blocked"] and not state["failures"]


def test_budget_shared_by_all_sources(tmp_path, clock):
    calls = []

    def slow(url, **kw):
        calls.append((url, kw["timeout"]))
        clock.now += 10
        return east() if url == EAST_HISTORY else http(403)

    book = quotes(tmp_path, slow)
    with pytest.raises(DataUnavailable, match="30 秒预算"):
        book.lookup(HK, "HKD")
    assert len(calls) == 3 and calls[-1][1].total == 10
    assert not book.cache.manifest() and not clock.sleeps


def test_request_cap_prevents_backoff_and_ninth_call(tmp_path, clock):
    calls = []

    def request(url, **kw):
        calls.append(url)
        return http(500)

    chain = policy.QuoteChain(tmp_path, HK, CLOSE)
    with chain.source("tencent") as source:
        for _ in range(4):
            with pytest.raises(RuntimeError, match="HTTP 500"):
                source.fetch(SimpleNamespace(get=request), KLINE, {}, {})
        elapsed = clock.now
        with pytest.raises(policy.Skipped, match="8 次"):
            source.fetch(SimpleNamespace(get=request), KLINE, {}, {})
        assert len(calls) == 8 and clock.now == elapsed and clock.sleeps == [1, .5, 1, .5, 1, .5, 1]


def good(url, params, **kw):
    assert url == KLINE
    return reply(tencent(params))


def forbidden(*args, **kwargs):
    pytest.fail("unexpected network")


@pytest.mark.parametrize("bad", ["expired", "intraday", "future", "hash"])
@pytest.mark.parametrize("offline", [True, False])
def test_cache_gate(tmp_path, clock, bad, offline):
    book = quotes(tmp_path, good)
    book.lookup(HK, "HKD")
    key = Cache._key(KLINE, kline_params("hk00883", "day", 10))
    path = book.cache._envelope_path(key)
    doc = json.loads(path.read_text())
    if bad == "hash":
        doc["payload"]["code"] = 42
    elif bad == "expired":
        clock.now += 901
    else:
        stamp = CLOSE.timestamp() - 1 if bad == "intraday" else clock.now + 1
        doc["meta"]["retrieved_at"] = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
    path.write_text(json.dumps(doc), "utf8")
    clock.sleeps.clear()
    cache_only = quotes(tmp_path, forbidden if offline else lambda *a, **kw: http(403),
                        offline=offline)
    with pytest.raises(DataUnavailable):
        cache_only.lookup(HK, "HKD")
    assert not cache_only.cache.manifest()
    if offline:
        assert not clock.sleeps


def test_force_failure_does_not_reuse_own_result(tmp_path, clock):
    book = quotes(tmp_path, good, force=True)
    assert book.lookup(HK, "HKD")[0].current_price == 11
    book.cache.session.get = lambda *a, **kw: http(401)
    with pytest.raises(DataUnavailable, match="腾讯 HTTP 401"):
        book.lookup(HK, "HKD")
    assert not book.results
    fresh = quotes(tmp_path, lambda *a, **kw: http(403), force=True)
    with pytest.raises(DataUnavailable, match="腾讯 HTTP 403"):
        fresh.lookup(HK, "HKD")
    assert not fresh.cache.manifest()


def test_offline_never_locks_or_refreshes(tmp_path, clock, monkeypatch):
    quotes(tmp_path, good).lookup(HK, "HKD")
    monkeypatch.setattr(policy, "_try_lock", forbidden)
    clock.sleeps.clear()
    offline = quotes(tmp_path, forbidden, offline=True)
    assert offline.lookup(HK, "HKD")[0].current_price == 11
    assert all(row["from_cache"] for row in offline.cache.manifest())
    with pytest.raises(DataUnavailable, match="离线模式无法强制刷新"):
        quotes(tmp_path, forbidden, offline=True, force=True).lookup(HK, "HKD")
    assert not clock.sleeps


@pytest.mark.parametrize("bad", ["{", "{}", "null", "[]"])
def test_corrupt_state_fails_explicitly(tmp_path, clock, bad):
    path = tmp_path / ".quote-policy"
    path.mkdir()
    (path / "tencent.json").write_text(bad)
    (path / "yahoo.lock").mkdir()
    (path / "eastmoney.lock").write_text("abandoned lock content")
    book = quotes(tmp_path, lambda url, **kw: east() if url == EAST_HISTORY else forbidden())
    chart, notes = book.lookup(HK, "HKD")
    assert chart.current_price == 14
    assert "状态损坏" in notes["price"] and "调度锁不可用" in notes["price"]
    assert [r["url"] for r in book.cache.manifest()] == [EAST_HISTORY]


def test_failures_outside_window_do_not_open_circuit(tmp_path, clock):
    for _ in range(4):
        with pytest.raises(DataUnavailable, match="腾讯 HTTP 403"):
            quotes(tmp_path, lambda *a, **kw: http(403)).lookup(HK, "HKD")
        clock.now += 31
    assert not clock.sleeps


def test_busy_lock_spends_shared_budget(tmp_path, clock, monkeypatch):
    def busy(file):
        raise BlockingIOError(11, "busy")

    monkeypatch.setattr(policy, "_try_lock", busy)
    with pytest.raises(DataUnavailable, match="预算"):
        quotes(tmp_path, forbidden).lookup(HK, "HKD")
    assert 29.9 <= clock.now - NOW <= 30


def _worker(root, leader, started, contended, published, output, force, deny):
    """Use kernel lock contention as the rendezvous, never a timing guess."""
    clock = Clock()
    policy.time = clock
    original = policy._try_lock

    class DateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock.now, tz)

    import xborder.cache
    xborder.cache.datetime = DateTime

    def try_lock(file):
        try:
            original(file)
        except OSError:
            assert not leader
            contended.set()
            assert published.wait(10)
            clock.now += 2
            raise

    def request(url, params, **kw):
        assert leader
        if not started.is_set():
            started.set()
            assert contended.wait(10)
        clock.now += .1
        output.put(("sent", url))
        if deny == "probe":
            return http(503)
        return http(403) if deny else good(url, params)

    policy._try_lock = try_lock
    book = quotes(root, request, force=force)
    try:
        symbol = "0857.HK" if deny == "probe" and not leader else HK
        chart, _ = book.lookup(symbol, "HKD")
    except DataUnavailable as exc:
        output.put(("error", str(exc)))
    else:
        output.put(("result", chart.current_price, [m["from_cache"] for m in book.cache.manifest()]))
    finally:
        if leader:
            published.set()


@pytest.mark.parametrize("force,deny", [(False, False), (True, False), (True, True), (False, "probe")])
def test_processes_coalesce_overlapping_quotes(tmp_path, clock, force, deny):
    if deny == "probe":
        clock.now -= 40
        for code in [HK, "0857.HK", "0700.HK"]:
            with pytest.raises(DataUnavailable, match="HTTP 403"):
                quotes(tmp_path, lambda *a, **kw: http(403)).lookup(code, "HKD")
    if force:
        clock.now -= 5
        quotes(tmp_path, good).lookup(HK, "HKD")
    ctx = multiprocessing.get_context("spawn")
    started, contended, published = (ctx.Event() for _ in range(3))
    output = ctx.Queue()
    workers = [ctx.Process(target=_worker, args=(tmp_path, leader, started, contended,
                                                published, output, force, deny))
               for leader in (True, False)]
    workers[0].start()
    assert started.wait(10)
    workers[1].start()
    for p in workers:
        p.join(20)
        assert p.exitcode == 0
    assert contended.is_set()
    rows = [output.get(timeout=2) for _ in range(5 if deny else 4)]
    assert [row[1] for row in rows if row[0] == "sent"] == (
        [KLINE, YAHOO, EAST_HISTORY] if deny else [KLINE, KLINE])
    if deny == "probe":
        errors = [r[1] for r in rows if r[0] == "error"]
        assert any(message.count("HTTP 503") == 3 for message in errors)
        assert any(message.count("来源冷却中") == 3 for message in errors)
    elif deny:
        errors = [r[1] for r in rows if r[0] == "error"]
        assert len(errors) == 2 and all("HTTP 403" in message for message in errors)
        # Shared failure_reason retains just the HTTP code. Check actual sends
        # and circuit accounting independently of the outward error wording.
        for path in (tmp_path / ".quote-policy").glob("*.json"):
            assert len(json.loads(path.read_text())["failures"]) == 1
    else:
        assert ("result", 11, [False, False]) in rows
        assert ("result", 11, [True, True]) in rows


def test_retry_after_expiry_is_not_a_half_open_probe(tmp_path, clock):
    def request(url, **kw):
        return http(429, "3") if url == KLINE else http(403)

    with pytest.raises(DataUnavailable, match="腾讯 HTTP 429"):
        quotes(tmp_path, request).lookup(HK, "HKD")
    clock.now += 3
    with pytest.raises(DataUnavailable, match="腾讯 HTTP 500"):
        quotes(tmp_path, lambda url, **kw: http(500 if url == KLINE else 403)).lookup(HK, "HKD")
    assert clock.sleeps == [1, 4]
    state = json.loads((tmp_path / ".quote-policy/tencent.json").read_text())
    assert state["blocked"] == clock.now + 30 and not state["failures"]


def test_yahoo_force_must_bypass_chart_memory(tmp_path, clock):
    from tests.test_yahoo_dates import chart_payload

    def request(url, **kw):
        if url != YAHOO:
            return http(403)
        payload = chart_payload("Asia/Hong_Kong", ["2026-11-01", "2026-12-14T16:00"],
                                [10, 30]).get_json().payload
        payload["chart"]["result"][0]["meta"]["symbol"] = HK
        return reply(payload)

    book = quotes(tmp_path, request)
    assert book.lookup(HK, "HKD")[0].current_price == 30
    book.cache.force = True
    book.cache.session.get = lambda *a, **kw: http(501)
    with pytest.raises(DataUnavailable, match="Yahoo HTTP 501"):
        book.lookup(HK, "HKD")
    assert not book.results
