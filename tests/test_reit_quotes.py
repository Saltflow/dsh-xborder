"""Controlled REIT quote HTTP, clock and on-disk Cache. All observations are synthetic."""
import json
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
from http.client import RemoteDisconnected

import pytest
import requests
from xborder.cache import Cache
from xborder.providers import reit_quote as quotes
from xborder.providers.reit import ReitProvider
from xborder.reit_errors import ReitError
from xborder.reit_valuation import compute_reit

from tests.test_reit_data import basic, company, notice, quarter_text
from tests.test_reit_valuation import sample

NOW = datetime.fromisoformat("2026-11-28T16:00:00+08:00")
STAMP = int((NOW - timedelta(days=1)).timestamp())
SSE = replace(company(), key="508091.SS", yahoo="508091.SS")
SZSE = replace(company(), key="180101.SZ", yahoo="180101.SZ", exchange="SZSE")


def primary(**changes):
    return {"data": dict({"f43": 6.271, "f57": "508091", "f86": STAMP}, **changes)}


def yahoo(**changes):
    meta = dict({"regularMarketPrice": 4.746, "regularMarketTime": STAMP,
                 "currency": "CNY", "symbol": SSE.key, "exchangeTimezoneName": "Asia/Shanghai"},
                **changes)
    return {"chart": {"result": [{"meta": meta, "timestamp": [STAMP],
                                  "indicators": {"quote": [{"close": [9]}],
                                                 "adjclose": [{"adjclose": [8]}]}}]}}


@pytest.fixture
def provider(monkeypatch, tmp_path):
    cache = Cache(tmp_path)
    obj = ReitProvider(cache)
    obj.calls, obj.waits, obj.responses = [], [], []
    monkeypatch.setattr(quotes, "now", lambda: NOW)
    monkeypatch.setattr(quotes, "sleep", obj.waits.append)
    monkeypatch.setattr("xborder.cache._utc_now", lambda: NOW.isoformat())
    monkeypatch.setattr("xborder.cache._age_seconds", lambda s: (NOW - datetime.fromisoformat(s)).total_seconds())
    obj.clock = 0.0
    monkeypatch.setattr(quotes, "monotonic", lambda: obj.clock)

    def get(url, *, params, timeout, allow_redirects):
        obj.calls.append((url, params, timeout))
        assert not allow_redirects and not cache.offline and obj.responses
        value = obj.responses.pop(0)
        if callable(value):
            value = value()
        if isinstance(value, Exception):
            raise value
        response = requests.Response()
        response.status_code = value if type(value) is int else 200
        response._content = value if isinstance(value, bytes) else json.dumps(value).encode()
        return response

    monkeypatch.setattr(cache.session, "get", get)
    return obj


def seed(provider, payload, minutes=0):
    backup = "chart" in payload
    url = quotes.CHART.format(symbol=SSE.key) if backup else quotes.PUSH
    params = ({"range": "5d", "interval": "1d"} if backup else
              {"secid": "1.508091", "fields": "f43,f57,f58,f86", "fltt": 2})
    cache = provider.cache
    key = cache._key(url, params)
    cache._write(key, url, params, payload)
    path = cache._envelope_path(key)
    doc = json.loads(path.read_text())
    stamp = (NOW - timedelta(minutes=minutes)).isoformat()
    doc["meta"]["retrieved_at"] = stamp
    path.write_text(json.dumps(doc))
    return stamp


def unavailable(q):
    assert q["status"] == "unavailable" and "quote unavailable" in q["gap"]
    assert q["price"] is q["timestamp"] is None and "source" not in q
    json.dumps(q, allow_nan=False)


@pytest.mark.parametrize("errors", [[], [502], [requests.Timeout()], [429]])
def test_primary_success_or_retry(provider, errors):
    provider.responses = [*errors, primary()]
    q = provider.quote(SSE)
    assert q["price"] == "6.271" and q["status"] == "observed_quote_not_trade_validation"
    assert q["primary_failure"] is q["gap"] is None
    assert provider.sources == [q["source"]] and not provider.gaps
    assert provider.waits == [0.8] * len(errors)
    assert len(provider.calls) == len(errors) + 1
    assert all(url == quotes.PUSH and timeout == 5 for url, _, timeout in provider.calls)
    assert q["attempts"][-1]["attempt"] == len(errors) + 1
    assert q["attempts"][-1]["result"] == "valid"


@pytest.mark.parametrize("failure,count", [
    (502, 2), (requests.Timeout("read"), 2), (429, 2), (requests.ConnectionError(), 2),
    (403, 1), (b"{bad", 1), (None, 1), (primary(f43="-"), 1), (primary(f86=None), 1),
    (primary(f57=None), 1), (primary(f86=STAMP - 4*86400), 1), (primary(f86=STAMP + 2*86400), 1),
])
@pytest.mark.parametrize("fund,market,price", [(SSE, "1", 4.746), (SZSE, "0", 3.117)])
def test_backup(provider, failure, count, fund, market, price):
    if fund == SZSE and isinstance(failure, dict) and failure["data"]["f57"]:
        failure = primary(**{**failure["data"], "f57": "180101"})
    provider.responses = [failure] * count + [yahoo(symbol=fund.key, regularMarketPrice=price)]
    q = provider.quote(fund)
    assert q["price"] == str(price) and q["currency"] == "CNY"
    assert q["timestamp"] == "2026-11-27T16:00:00+08:00"
    assert q["status"] == "fallback_yahoo_observed_quote_not_trade_validation"
    assert q["primary_failure"] in q["gap"] and "Yahoo" in q["gap"] and q["gap"] in provider.gaps
    assert provider.calls[0][1]["secid"] == market + "." + fund.key[:6]
    assert provider.calls[-1] == ("https://query1.finance.yahoo.com/v8/finance/chart/" + fund.key,
                                  {"range": "5d", "interval": "1d"}, 5)
    assert len(provider.calls) == count + 1 and provider.waits == [0.8] * (count - 1)
    assert provider.sources == [q["source"]] and "Yahoo" in provider.gaps[0]
    assert q["source"]["provider"] == "yahoo" and not q["source"]["from_cache"]
    assert all(a["reason"] for a in q["attempts"][:-1])


def test_http_evidence_and_retry_ceiling(provider):
    provider.responses = [requests.Timeout("read"), 502, 429, 503]
    q = provider.quote(SSE)
    unavailable(q)
    assert not provider.sources and provider.waits == [0.8, 0.8]
    assert [a["attempt"] for a in q["attempts"]] == [1, 2, 1, 2]
    assert [a["http_status"] for a in q["attempts"]] == [None, 502, 429, 503]
    assert q["attempts"][0]["sha256"] is None
    assert q["attempts"][1]["sha256"] == sha256(b"502").hexdigest()
    for a in q["attempts"]:
        assert "?" in a["url"] and a["requested_at"] == NOW.isoformat()
        assert a["reason"] and a["result"] == "failed"


@pytest.mark.parametrize("changes", [
    {"symbol": "508092.SS"}, {"symbol": "508091.SZ"}, {"exchangeName": "SHZ"},
    {"currency": "USD"}, {"currency": None}, {"symbol": None},
    {"exchangeTimezoneName": None}, {"exchangeTimezoneName": "Bad/Zone"},
    {"regularMarketPrice": 0}, {"regularMarketPrice": -1}, {"regularMarketPrice": True},
    {"regularMarketPrice": float("nan")}, {"regularMarketPrice": float("inf")},
    {"regularMarketPrice": None}, {"regularMarketTime": None}, {"regularMarketTime": True},
    {"regularMarketTime": "2026-11-27"}, {"regularMarketTime": float("inf")},
])
def test_reject_bad_meta_even_with_bars(provider, changes):
    provider.responses = [403, yahoo(**changes)]
    q = provider.quote(SSE)
    unavailable(q)
    assert q["backup_failure"] and len(provider.calls) == 2 and not provider.sources


@pytest.mark.parametrize("fund", [SSE, replace(SSE, exchange="SZSE"), replace(SSE, key="508091.SZ")])
def test_primary_identity_stops(provider, fund):
    provider.responses = [primary(f57="508999", f43=None)]
    with pytest.raises(ReitError) as exc:
        provider.quote(fund)
    assert exc.value.code == "identity_error"
    assert len(provider.calls) == int(fund == SSE)
    if fund == SSE:
        assert exc.value.details["attempts"][0]["result"] == "identity_error"


@pytest.mark.parametrize("backup", [False, True])
@pytest.mark.parametrize("when,valid", [
    ("2026-11-23T15:59:59+00:00", False), ("2026-11-23T16:00:00+00:00", True),
    ("2026-11-28T08:00:01+00:00", False), ("2026-11-29T00:00:00+08:00", False),
    ("2026-11-28T15:59:59+08:00", True),
])
def test_beijing_day_and_exact_stamp(provider, backup, when, valid):
    instant = datetime.fromisoformat(when)
    stamp = int(instant.timestamp())
    provider.responses = [403, yahoo(regularMarketTime=stamp)] if backup else [primary(f86=stamp), 403]
    q = provider.quote(SSE)
    if valid:
        assert datetime.fromisoformat(q["timestamp"]) == instant
    else:
        unavailable(q)


@pytest.mark.parametrize("which", ["primary", "yahoo", "none", "expired"])
def test_offline(provider, which):
    cache = provider.cache
    cache.offline = cache.force = True
    if which != "none":
        stamp = seed(provider, primary() if which == "primary" else yahoo(
            regularMarketTime=STAMP - (4*86400 if which == "expired" else 0)), minutes=60)
    q = provider.quote(SSE)
    assert not provider.calls and q["attempts"] == []
    if which in ("none", "expired"):
        unavailable(q)
        assert not provider.sources
    else:
        source = q["source"]
        assert source["stale"] and not source["refresh_failed"] and source["from_cache"]
        assert source["retrieved_at"] == stamp and stamp in q["gap"]
        assert source["provider"] == ("eastmoney" if which == "primary" else "yahoo")


@pytest.mark.parametrize("backup", [False, True])
def test_refresh_failure_distinct_from_cache_hit(provider, backup):
    stamp = seed(provider, yahoo() if backup else primary(), 16)
    provider.responses = [502, requests.Timeout("read"), 403]
    q = provider.quote(SSE)
    assert q["source"]["stale"] and q["source"]["refresh_failed"]
    assert q["source"]["retrieved_at"] == stamp and stamp in q["gap"]
    assert q["source"]["from_cache"] and "刷新失败" in q["gap"]
    assert [a["http_status"] for a in q["attempts"]] == [502, None, 403]
    assert [a["http_status"] for a in q["cache_reads"] if a["result"] == "valid"] == [200]


def test_refresh_uses_backup_before_old_primary(provider):
    seed(provider, primary(f86=STAMP - 1), 20)
    provider.responses = [403, yahoo()]
    q = provider.quote(SSE)
    assert q["source"]["provider"] == "yahoo" and not q["source"]["stale"]
    assert q["cache_reads"][0]["refresh_failed"] and q["cache_reads"][0]["stale"]
    assert provider.sources == [q["source"]]


@pytest.mark.parametrize("offline", [True, False])
def test_conflict(provider, offline):
    seed(provider, primary(), 20)
    seed(provider, yahoo())
    provider.cache.offline = offline
    provider.responses = [403]
    q = provider.quote(SSE)
    unavailable(q)
    assert "冲突" in q["gap"] and not provider.sources
    assert len(provider.calls) == int(not offline)


def test_budget(provider):
    def late():
        provider.clock += 24
        return 502
    def beyond():
        provider.clock += 2
        return primary()
    provider.responses = [late, beyond]
    q = provider.quote(SSE)
    unavailable(q)
    assert [c[2] for c in provider.calls] == [5, 1]
    assert "预算" in q["gap"] and len(q["attempts"]) == 2


def test_load_and_calculation(provider, monkeypatch):
    row = {**basic(), "FOUND_DATE": "2024-01-01", "TOTAL_SHARE": 947803412}
    monkeypatch.setattr(provider, "table", lambda *a: (row, {"url": "fixture://metadata"}))
    monkeypatch.setattr(provider, "announcements", lambda *a: [{**notice(), "ID": "fixture"}])
    monkeypatch.setattr(provider, "pdf", lambda *a: ([quarter_text()], {"url": "fixture://quarter"}))
    provider.responses = [403, yahoo(symbol=company().key)]
    loaded = provider.load(company(), "2026-11-28")
    q = loaded.to_dict()["fund"]["quote"]
    assert q["gap"] in loaded.gaps and q["source"] in loaded.sources
    data, evidence = sample()
    data.fund.quote, data.sources, data.gaps = q, loaded.sources, loaded.gaps
    result = compute_reit(data, evidence)
    assert result["status"] == "conditional" and result["price"] == float(q["price"])
    assert q["source"] in result["input_sources"] and q["gap"] not in result["gaps"]
    assert result["caveats"][0]["action"] == "use_backup_quote"


def test_conflicting_refresh_does_not_overwrite_cache(provider):
    seed(provider, primary(), 20)
    provider.responses = [primary(f43=7)]
    q = provider.quote(SSE)
    unavailable(q)
    assert len(provider.calls) == 1 and q["attempts"][0]["result"] == "conflict"
    assert q["cache_reads"][0]["price"] == "6.271"
    assert q["attempts"][0]["price"] == "7"
    assert provider.cache._read(provider.cache._key(*provider.calls[0][:2]))[0] == primary()


def test_rejected_cache_and_failed_refresh(provider):
    stamp = seed(provider, primary(f86=STAMP - 4*86400), 30)
    provider.responses = [403, 403]
    q = provider.quote(SSE)
    unavailable(q)
    row = q["cache_reads"][0]
    assert row["stale"] and row["refresh_failed"] and row["retrieved_at"] == stamp
    assert "超过四个自然日" in row["reason"] and row["refresh_reason"] == "HTTP 403"


def test_cache_write_failure_keeps_live_observation_explicit(provider, monkeypatch):
    def denied(*args):
        raise PermissionError
    monkeypatch.setattr(provider.cache, "_write", denied)
    provider.responses = [primary()]
    q = provider.quote(SSE)
    assert q["source"]["cache_error"] == "PermissionError" and "写入缓存失败" in q["gap"]
    assert not q["source"]["from_cache"] and q["source"]["sha256"] == q["attempts"][0]["sha256"]


def test_yahoo_retry_then_offline_replay(provider):
    provider.responses = [403, 502, yahoo()]
    live = provider.quote(SSE)
    assert provider.waits == [0.8] and live["attempts"][-1]["attempt"] == 2
    provider.cache.offline = True
    replay = ReitProvider(provider.cache).quote(SSE)
    assert replay["attempts"] == [] and replay["source"]["from_cache"]
    assert replay["source"]["sha256"] == live["source"]["sha256"]
    assert replay["price"] == live["price"]
    assert replay["timestamp"] == live["timestamp"]
    assert replay["source"]["retrieved_at"] == live["source"]["retrieved_at"]


def test_failed_refresh_without_stale_permission(provider):
    seed(provider, primary(), 30)
    provider.cache.allow_stale = False
    provider.responses = [403, 403]
    q = provider.quote(SSE)
    unavailable(q)
    assert q["cache_reads"][0]["refresh_failed"] and not provider.sources


def test_same_value_at_same_instant_and_different_precision(provider):
    seed(provider, primary(f43="4.7460"))
    seed(provider, yahoo())
    provider.cache.offline = True
    q = provider.quote(SSE)
    assert q["price"] == "4.7460" and q["source"]["provider"] == "eastmoney"


def test_explicit_as_of_is_independent_of_wall_clock(provider):
    provider.responses = [primary(), yahoo(regularMarketTime=STAMP - 2*86400)]
    q = provider.quote(SSE, "2026-11-25")
    assert "未来" in q["primary_failure"] and q["timestamp"].startswith("2026-11-25")


def test_offline_primary_identity_conflict_blocks_even_valid_yahoo(provider):
    seed(provider, primary(f57="180101"))
    seed(provider, yahoo())
    provider.cache.offline = True
    with pytest.raises(ReitError) as exc:
        provider.quote(SSE)
    assert exc.value.code == "identity_error" and not provider.calls
    assert len(exc.value.details["cache_reads"]) == 1 and not provider.sources


def check_outputs(provider, monkeypatch, tmp_path, capsys, status="conditional", day=None):
    from html import unescape

    from xborder import cli, reit_workbench

    from tests.test_reit_report import fixture

    data, evidence = fixture()
    data.fund.code = "508091"
    data.as_of = day or data.as_of
    if status == "unavailable":
        data.periods = []
    q = data.fund.quote = provider.quote(SSE, data.as_of)
    data.sources, data.gaps = provider.sources, provider.gaps
    result = reit_workbench.build(data, evidence)
    assert result["status"] == status
    recipe = json.loads(json.dumps(result["workbench"]["recipe"]))
    assert reit_workbench.calculate(recipe)["caveats"] == result["caveats"]
    monkeypatch.setattr("xborder.autoprovider.resolve_target", lambda *args: (SSE, []))
    monkeypatch.setattr(reit_workbench, "load", lambda *args: result)
    # These assertions cover the ordinary dual-path REIT contract, including rejected quotes.
    from xborder.export import _standard_report
    monkeypatch.setattr("xborder.export._calculate", _standard_report)
    out = tmp_path / "result"
    assert cli.main(["export", "508091", "--json", str(out / "envelope.json"),
                     "--out", str(out / "report.md")]) == 0
    receipt = json.loads(capsys.readouterr().out)
    envelope = json.loads((out / "envelope.json").read_bytes())
    report = unescape((out / "report.md").read_text(encoding="utf8"))
    assert receipt["status"] == envelope["reit"]["status"] == status
    warnings = receipt["warnings"]
    assert len(set(warnings)) == len(warnings)
    visible = report + json.dumps([receipt, envelope], ensure_ascii=False)
    for token in ("ConnectionError", "RemoteDisconnected", "ReadTimeout", "Expecting property name",
                  "另有优先报价", "Traceback"):
        assert token not in visible
    assert q["gap"] not in envelope["reit"]["gaps"] and q["gap"] not in warnings
    rows = result["caveats"]
    assert warnings == [c["user_text"] for c in rows] + result["gaps"] + (
        [result["refusal"]] if result.get("refusal") else [])
    assert envelope["caveats"] == [{k: c[k] for k in ("code", "severity", "user_text")} for c in rows]
    for c in rows:
        assert report.count(c["user_text"]) == warnings.count(c["user_text"]) == 1
        assert c["reason"] and c["trigger"] and c["source"].startswith("https://")
        assert c["as_of"] and c["original_input"] and "replacement_input" in c
        assert {"现价", "历史实派率", "年化可供分配率", "未来12个月预测分派率", "生命周期估值", "五年出售估值"} <= set(c["affected"])
    if status == "conditional":
        assert envelope["price"] == float(q["price"])
        assert all(row["rate"] is not None for row in envelope["reit"]["income"].values())
        assert all(envelope["reit"][k]["irr"] is not None for k in ("lifecycle", "five_year"))
    else:
        assert envelope["price"] is None
        assert all(row["rate"] is None for row in envelope["reit"]["income"].values())
        for k in ("lifecycle", "five_year"):
            assert envelope["reit"][k]["irr"] is envelope["reit"][k]["hurdle_prices"] is None
    return rows


def disconnected():
    return requests.ConnectionError(("Connection aborted.", RemoteDisconnected("Remote end closed connection without response")))


@pytest.mark.parametrize("backup", [True, False])
def test_stale_read_superseded_by_live_quote(provider, monkeypatch, tmp_path, capsys, backup):
    stamp = seed(provider, yahoo() if backup else primary(), 30)
    provider.responses = [disconnected(), disconnected(), yahoo()] if backup else [primary()]
    rows = check_outputs(provider, monkeypatch, tmp_path, capsys)
    assert not provider.sources[0]["from_cache"]
    if not backup:
        assert rows == []
        return
    row, = rows
    assert (row["code"], row["action"]) == ("A08", "use_backup_quote")
    evidence = row["original_input"]
    read = evidence["cache_reads"][-1]
    assert read["stale"] and read["retrieved_at"] == stamp and read["result"] == "valid"
    assert evidence["attempts"][-1]["result"] == "valid"
    assert "RemoteDisconnected" in evidence["attempts"][0]["reason"]
    assert row["user_text"].count("连接中断") == 1
    assert all(s in row["user_text"] for s in ("东方财富", "改用 Yahoo", "4.746 元/份",
        "2026-11-27 16:00:00（北京时间）", "三项分派率", "两条估值路径", "未经交易有效性核验"))


def test_compare_only_stale_read_is_not_rejected(provider, monkeypatch, tmp_path, capsys):
    seed(provider, yahoo(regularMarketTime=STAMP - 1), 30)
    provider.responses = [primary()]
    assert check_outputs(provider, monkeypatch, tmp_path, capsys) == []


@pytest.mark.parametrize("allowed", [True, False])
def test_refresh_failed_with_preferred_backup(provider, monkeypatch, tmp_path, capsys, allowed):
    seed(provider, primary(f86=STAMP - 1), 30)
    provider.cache.allow_stale = allowed
    provider.responses = [disconnected(), disconnected(), yahoo()]
    backup, *rest = check_outputs(provider, monkeypatch, tmp_path, capsys)
    assert backup["action"] == "use_backup_quote"
    if allowed:
        assert rest == []
    else:
        rejected, = rest
        assert rejected["action"] == "reject_cache" and "不允许沿用" in rejected["user_text"]


@pytest.mark.parametrize("payload,why", [(primary(f86=STAMP - 4*86400), "超过四个自然日"),
                                        (primary(f43="-"), "报价缺失")])
def test_rejected_refresh_and_pause_are_readable(provider, monkeypatch, tmp_path, capsys, payload, why):
    seed(provider, payload, 30)
    provider.responses = [disconnected(), disconnected(), requests.exceptions.ReadTimeout("details"), b"{bad"]
    stop, rejected = check_outputs(provider, monkeypatch, tmp_path, capsys, "partial_output")
    assert (stop["code"], stop["action"]) == ("A08", "pause_valuation")
    assert "东方财富报价不可用（连接中断），Yahoo报价不可用（请求超时、JSON 解析失败）" in stop["user_text"]
    assert (rejected["code"], rejected["action"]) == ("A01", "reject_cache")
    assert why in rejected["user_text"] and "刷新失败（连接中断）" in rejected["user_text"]
    assert "RemoteDisconnected" in rejected["original_input"]["refresh_reason"]


def test_backup_with_expired_quote_audit(provider, monkeypatch, tmp_path, capsys):
    today = datetime.fromisoformat("2026-12-12T10:00:00+08:00")
    monkeypatch.setattr(quotes, "now", lambda: today)
    observed = "2026-12-11T14:56:41+08:00"
    seed(provider, primary(f43=5.0), 30)
    provider.responses = [502, 502, yahoo(regularMarketTime=int(datetime.fromisoformat(observed).timestamp()))]
    backup, rejected = check_outputs(provider, monkeypatch, tmp_path, capsys, day="2026-12-12")
    assert (backup["code"], backup["action"], backup["status"]) == ("A08", "use_backup_quote", "substituted")
    assert backup["as_of"] == observed and backup["severity"] == "warning"
    assert backup["source"] == provider.sources[0]["url"] and "yahoo.com" in backup["source"]
    assert backup["replacement_input"]["price"] == "4.746"
    assert [a["http_status"] for a in backup["original_input"]["attempts"]] == [502, 502, 200]
    assert all(s in backup["user_text"] for s in ("东方财富", "HTTP 502", "改用 Yahoo", "4.746 元/份",
        "2026-12-11 14:56:41（北京时间）", "三项分派率", "两条估值路径", "未经交易有效性核验"))
    assert (rejected["code"], rejected["action"], rejected["status"]) == ("A01", "reject_cache", "rejected")
    assert rejected["trigger"] == "expired_quote"
    assert rejected["source"].startswith(quotes.PUSH) and rejected["replacement_input"] is None
    assert rejected["original_input"]["price"] == "5.0" and rejected["original_input"]["timestamp"].startswith("2026-11-27")
    assert all(s in rejected["user_text"] for s in ("2026-11-27", "5.000 元/份", "超过四个自然日",
        "已读取但拒用，仅作审计证据，未用于现价/分派率/估值"))
    assert "使用" not in rejected["user_text"]


@pytest.mark.parametrize("errors", [[], [429], [requests.Timeout("read")]])
def test_retry_disclosure(provider, monkeypatch, tmp_path, capsys, errors):
    provider.responses = [*errors, primary()]
    rows = check_outputs(provider, monkeypatch, tmp_path, capsys)
    if not errors:
        assert rows == []
        return
    row, = rows
    assert (row["code"], row["action"], row["status"]) == ("A08", "disclose_quote_retry", "recovered")
    assert row["source"].startswith(quotes.PUSH) and row["as_of"] == "2026-11-27T08:00:00+00:00"
    assert all(s in row["user_text"] for s in ("HTTP 429" if errors == [429] else "请求超时", "重试后恢复",
                                               "6.271 元/份", "16:00:00（北京时间）"))


@pytest.mark.parametrize("status", ["partial_output", "unavailable"])
def test_pause_disclosure(provider, monkeypatch, tmp_path, capsys, status):
    provider.responses = [b"{bad", yahoo(currency="USD")]
    row, = check_outputs(provider, monkeypatch, tmp_path, capsys, status)
    assert (row["code"], row["action"], row["status"]) == ("A08", "pause_valuation", "unavailable")
    assert row["replacement_input"] is None and row["as_of"] == "2026-11-28"
    assert quotes.PUSH in row["source"] and "yahoo.com" in row["source"]
    assert all(s in row["user_text"] for s in ("JSON 解析失败", "币种不匹配", "三项分派率不计算", "已暂停"))


@pytest.mark.parametrize("offline", [False, True])
def test_used_cache_disclosure(provider, monkeypatch, tmp_path, capsys, offline):
    stamp = seed(provider, primary(f86=STAMP - 3*86400), 30)
    provider.cache.offline = offline
    provider.responses = [502, 502, 403]
    row, = check_outputs(provider, monkeypatch, tmp_path, capsys)
    assert (row["code"], row["action"], row["status"]) == ("A01", "use_cache", "substituted")
    assert row["replacement_input"] == provider.sources[0] and row["as_of"] == stamp
    assert row["source"].startswith(quotes.PUSH)
    assert all(s in row["user_text"] for s in (stamp, "缓存已过期", "2026-11-24", "6.271 元/份"))
    assert ("刷新失败（HTTP 502）" in row["user_text"]) == (not offline)


@pytest.mark.parametrize("failures,why", [([403], "HTTP 403"), ([disconnected(), disconnected()], "连接中断")])
def test_backup_uses_cache_once(provider, monkeypatch, tmp_path, capsys, failures, why):
    seed(provider, yahoo(), 30)
    provider.responses = [*failures, 429, 502]
    backup, cache = check_outputs(provider, monkeypatch, tmp_path, capsys)
    assert backup["action"] == "use_backup_quote" and cache["action"] == "use_cache"
    assert cache["replacement_input"] == provider.sources[0]
    assert "HTTP 429、HTTP 502" in cache["reason"] and why in backup["reason"]
    assert "该报价未经交易有效性核验" not in cache["user_text"]


def test_conflict_discloses_both_rejected_caches(provider, monkeypatch, tmp_path, capsys):
    seed(provider, primary())
    seed(provider, yahoo())
    provider.cache.offline = True
    stop, first, second = check_outputs(provider, monkeypatch, tmp_path, capsys, "partial_output")
    assert stop["trigger"] == "conflict" and "同一观察时刻" in stop["reason"]
    assert first["action"] == second["action"] == "reject_cache"
    assert {c["original_input"]["price"] for c in (first, second)} == {"6.271", "4.746"}


def test_new_conflict_does_not_reject_superseded_read(provider, monkeypatch, tmp_path, capsys):
    seed(provider, primary(f86=STAMP - 1), 30)
    seed(provider, yahoo())
    provider.responses = [primary()]
    stop, rejected = check_outputs(provider, monkeypatch, tmp_path, capsys, "partial_output")
    assert stop["trigger"] == "conflict"
    assert rejected["action"] == "reject_cache" and rejected["original_input"]["provider"] == "yahoo"


def test_old_quote_in_manifest_is_audit_only():
    from xborder.export import ExportError, _check_disclosures

    from tests.test_export_common import inputs

    historical = inputs("reit")["raw"]
    data, evidence = sample()
    data.as_of = historical["as_of"]
    data.fund.quote = historical["quote"]
    data.sources = [data.fund.quote["source"]]
    result = compute_reit(data, evidence)
    stop, rejected = result["caveats"]
    assert result["price"] is None and stop["action"] == "pause_valuation"
    assert rejected["action"] == "reject_cache" and rejected["status"] == "rejected"
    assert "5.000 元/份" in rejected["user_text"] and "使用" not in rejected["user_text"]
    _check_disclosures(result, data.sources)
    with pytest.raises(ExportError, match="A01"):
        _check_disclosures({**result, "caveats": [stop]}, data.sources)


def test_same_capture_time_keeps_distinct_cache_evidence_without_duplicate_warnings():
    from xborder.export import _check_disclosures

    data, evidence = sample()
    first = dict(from_cache=True, stale=True, retrieved_at=NOW.isoformat(), url="fixture://one")
    data.sources = [first, dict(first), dict(first, url="fixture://two")]
    result = compute_reit(data, evidence)
    assert len(result["caveats"]) == 2
    assert len({c["user_text"] for c in result["caveats"]}) == 2
    _check_disclosures(result, data.sources)
