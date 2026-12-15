"""R3 quote recovery and publication contracts with injected sources."""
import json

import pytest
import requests
from xborder import autoprovider, cli
from xborder.ah_quotes import EAST_HISTORY, KLINE
from xborder.config import Settings
from xborder.providers.ah_market import QuoteUnavailable
from xborder.report import render_report
from xborder.repository import ResearchRepository
from xborder.universe import get_company

from tests import test_quote_policy
from tests.test_quote_policy import DAY, HK, YAHOO, east, http, quotes

clock = test_quote_policy.clock


def recover_east(root):
    calls = []

    def request(url, **kw):
        calls.append(url)
        if url != EAST_HISTORY:
            return http(501 if url == KLINE else 403)
        if calls.count(url) <= 2:
            raise requests.ConnectionError("reset")
        return east()

    book = quotes(root, request)
    chart, notes = book.lookup(HK, "HKD")
    book.disclose(HK, chart.current_date, "目标", notes)
    return book.notices[0], calls


def test_delayed_recovery_evidence(tmp_path, clock):
    notice, calls = recover_east(tmp_path)
    assert calls == [KLINE, YAHOO] + [EAST_HISTORY] * 3
    assert clock.sleeps == [1, 4]
    assert notice["selected_provider"] == "eastmoney" and notice["recovered"] is True
    assert notice["as_of"] == str(DAY) and notice["retry_count"] == 2
    assert notice["source"] == EAST_HISTORY and "历史全收益" in notice["affected"]
    rows = notice["attempts"]
    assert [r["round"] for r in rows] == [1, 1, 1, 1, 2]
    assert [r["http_status"] for r in rows] == [501, 403, None, None, 200]
    assert [r["failure_kind"] for r in rows] == [
        "http_refused", "http_refused", "connection", "connection", None]
    assert all(r["elapsed_ms"] >= 0 for r in rows)
    assert all(s in notice["user_text"] for s in (
        "腾讯 HTTP 501", "Yahoo HTTP 403", "东方财富 上游断开", "重试后采用东方财富",
        str(DAY), "不提供历史全收益"))


@pytest.mark.parametrize("provider", ["tencent", "yahoo"])
def test_recovery_preserves_provider_and_partial_evidence(tmp_path, clock, provider):
    from tests.test_ah_market import reply, tencent
    from tests.test_yahoo_dates import chart_payload

    calls = []

    def request(url, params, **kw):
        calls.append(url)
        if provider == "tencent" and url == KLINE:
            if "month" in params["param"] and calls.count(url) < 4:
                raise requests.Timeout()
            return reply(tencent(params))
        if provider == "yahoo" and url == YAHOO:
            if calls.count(url) < 3:
                return http(408)
            data = chart_payload("Asia/Hong_Kong", ["2026-11-01", "2026-12-14T16:00"],
                                 [10, 30]).get_json().payload
            data["chart"]["result"][0]["meta"]["symbol"] = HK
            return reply(data)
        return http(501)

    book = quotes(tmp_path, request)
    chart, notes = book.lookup(HK, "HKD")
    book.disclose(HK, DAY, "目标", notes, has_tsr=False)
    notice = book.notices[0]
    assert notice["selected_provider"] == provider and notice["recovered"]
    assert "不提供历史全收益" in notice["user_text"] and notice["severity"] == "warning"
    assert chart.current_price == (11 if provider == "tencent" else 30)
    assert [m["url"] for m in book.cache.manifest()] == ([KLINE, KLINE] if provider == "tencent" else [YAHOO])


@pytest.mark.parametrize("kind", ["http_refused", "data_quality", "tls", "transport"])
def test_no_recovery_for_permanent_failures_or_numeric_text(tmp_path, clock, kind):
    from tests.test_ah_market import reply

    def request(*a, **kw):
        if kind == "tls":
            raise requests.exceptions.SSLError("408")
        if kind == "transport":
            raise OSError("unrelated 503")
        return reply({}) if kind == "data_quality" else http(501)

    with pytest.raises(QuoteUnavailable) as caught:
        quotes(tmp_path, request).lookup(HK, "HKD")
    receipt = caught.value.failure()["caveats"][0]
    assert not clock.sleeps and not receipt["recovered"] and receipt["selected_provider"] is None
    assert len(receipt["attempts"]) == 3 and receipt["retry_count"] == 0
    assert all(r["failure_kind"] == kind and r["round"] == 1 for r in receipt["attempts"])
    if kind in ("transport", "tls"):
        assert all(r["http_status"] is None for r in receipt["attempts"])


def test_cooldown_skips_and_retry_after(tmp_path, clock):
    def request(url, **kw):
        return http(503 if url == KLINE else 429, "60")

    with pytest.raises(QuoteUnavailable) as first:
        quotes(tmp_path, request).lookup(HK, "HKD")
    with pytest.raises(QuoteUnavailable) as second:
        quotes(tmp_path, lambda *a, **kw: pytest.fail("cooldown request")).lookup("0700.HK", "HKD")
    trace = second.value.trace
    assert not clock.sleeps and trace["cooldown_until"] == first.value.trace["cooldown_until"]
    assert all(r["outcome"] == "skipped" and r["http_status"] is None and
               r["failure_kind"] == "cooldown" and r["cooldown_until"] for r in trace["attempts"])
    assert "未发起请求" in str(second.value) and "请求失败" not in str(second.value)


@pytest.mark.parametrize("budget", ["time", "count"])
def test_no_sleep_if_recovery_has_no_budget(tmp_path, clock, budget):
    from tests.test_ah_market import reply, tencent

    calls = []

    def request(url, params, **kw):
        calls.append(url)
        if budget == "time":
            clock.now += 4
        elif len(calls) == 2:
            return reply(tencent(params))
        return http(502)

    with pytest.raises(QuoteUnavailable) as caught:
        quotes(tmp_path, request).lookup(HK, "HKD")
    assert len(calls) == (6 if budget == "time" else 8)
    assert "剩余预算不足" in caught.value.trace["recovery_stop"]
    assert max(clock.sleeps) <= 1 and not caught.value.trace["recovered"]


def test_peer_and_dual_omit_only_failed_listings(tmp_path, clock, monkeypatch):
    from tests.test_workbench import bundle

    repo = ResearchRepository(Settings())
    book = quotes(tmp_path, lambda *a, **kw: http(403))
    repo.cache, repo.quotes = book.cache, book
    book.sessions["A"] = book.sessions["HK"]
    target, peer = get_company(HK), get_company("0857.HK")
    original = bundle().target
    original.company = target
    monkeypatch.setattr(repo, "select_peers", lambda *a: ([peer], []))
    monkeypatch.setattr(repo, "load_company", lambda c: original if c == target else repo._listing_quote(c))
    history, peers, _ = repo.load_bundle(target)
    assert history is original and not peers and repo.dual_listing_snapshot(target) is None
    assert [c["affected"] for c in book.notices] == [["同行"], ["A/H"]]
    for c in book.notices:
        assert c["code"] == "AH_SKIP" and "省略" in c["user_text"] and "不影响合格目标" in c["user_text"]
        assert len(c["attempts"]) == 3 and c["selected_provider"] is None
        assert "暂停估价" not in c["user_text"]


@pytest.mark.parametrize("command", ["report", "data", "peers", "export"])
def test_stopped_target_replaces_old_results_or_refuses_publication(
        tmp_path, clock, monkeypatch, capsys, command):
    company = get_company(HK)
    book = quotes(tmp_path / "cache", lambda *a, **kw: http(403), force=True)
    monkeypatch.setattr(cli, "resolve_target", lambda *a: (company, []))
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *a: (company, []))
    monkeypatch.setattr(ResearchRepository, "load_company",
                        lambda self, target: book.lookup(target.yahoo, target.price_currency))
    out = tmp_path / "output"
    md, raw = out / "report.md", out / "envelope.json"
    args = [command, HK, "--refresh"]
    if command in ("report", "export"):
        args += ["--out", str(md), "--json", str(raw)]
    elif command == "data":
        args += ["--json-out", str(raw)]
    if command in ("report", "data"):
        out.mkdir()
        raw.write_text('{"current_price":9988}')
        if command == "report":
            md.write_text("9988")
    assert cli.main(args) == 1
    stdout, stderr = capsys.readouterr()
    failure = json.loads(stdout)
    notice, = failure["caveats"]
    assert notice["action"] == "pause_valuation" and notice["selected_provider"] is None
    assert notice["requested_as_of"] == str(DAY) and notice["as_of"] == "未知"
    assert [r["http_status"] for r in notice["attempts"]] == [403] * 3
    assert "已暂停估价，未沿用旧价格" in failure["message"] == notice["user_text"]
    if command == "export":
        assert failure["error_code"] == "ah_quote_unavailable"
        assert not failure["published"] and failure["artifacts"] is None and not out.exists()
    else:
        assert failure["message"] in stderr and not failure["ok"]
        assert failure["valuations"] == {} and "current_price" not in failure["target"]
        if command != "peers":
            assert json.loads(raw.read_text("utf8")) == failure and "9988" not in stdout
        if command == "report":
            assert failure["message"] in md.read_text("utf8") and "9988" not in md.read_text("utf8")


def test_recovery_cli_report_and_json_agree(tmp_path, clock, monkeypatch, capsys):
    from tests.test_workbench import bundle

    notice, _ = recover_east(tmp_path)
    result = bundle()
    result.caveats.append(notice)
    monkeypatch.setattr(cli, "resolve_target", lambda *a: (get_company(HK), []))
    monkeypatch.setattr(cli, "build_bundle", lambda *a, **kw: result)
    md, raw = tmp_path / "report.md", tmp_path / "bundle.json"
    assert cli.main(["report", HK, "--out", str(md), "--json", str(raw)]) == 0
    assert notice in json.loads(raw.read_text("utf8"))["caveats"]
    assert notice["user_text"] in capsys.readouterr().out
    assert notice["user_text"] in md.read_text("utf8") and notice["user_text"] in render_report(result)


def test_export_keeps_full_trace_and_v1_projection(tmp_path, clock, monkeypatch):
    from xborder.export import export

    from tests.test_export_api import controlled, request_for

    case, _, _ = controlled(monkeypatch, "stock")
    book = quotes(tmp_path / "cache", lambda url, **kw: http(403))
    with pytest.raises(QuoteUnavailable) as failed:
        book.lookup(HK, "HKD")
    book.omitted(HK, "同行", failed.value)
    notice, = book.notices
    case["raw"]["caveats"].append(notice)
    case["markdown"] += notice["user_text"].encode()
    target = tmp_path / "package"
    result = export(request_for(target))
    assert result.exit_code == 0 and notice in result.receipt["caveats"]
    assert notice["user_text"] in result.receipt["warnings"]
    assert notice in json.loads((target / "bundle.json").read_text("utf8"))["caveats"]
    assert notice["user_text"] in (target / "report.md").read_text("utf8")
    projected = json.loads((target / "envelope.json").read_text("utf8"))["caveats"][-1]
    assert projected == {k: notice[k] for k in ("code", "severity", "user_text")}


def test_delayed_failure_is_explicit(tmp_path, clock):
    def request(url, **kw):
        return http(504 if url == EAST_HISTORY else 401)

    with pytest.raises(QuoteUnavailable) as caught:
        quotes(tmp_path, request).lookup(HK, "HKD")
    failure = caught.value.failure()
    assert "延迟重试仍未取得合格行情" in failure["message"]
    assert clock.sleeps == [1, 4] and not failure["valuations"]
    assert caught.value.trace["attempts"][-1]["round"] == 2
    assert not caught.value.trace["recovered"]


def test_valid_cache_discloses_each_period_without_claiming_a_request(tmp_path, clock):
    from tests.test_quote_policy import forbidden, good

    quotes(tmp_path, good).lookup(HK, "HKD")
    book = quotes(tmp_path, forbidden, offline=True)
    _, notes = book.lookup(HK, "HKD")
    book.disclose(HK, DAY, "目标", notes)
    notice, = book.notices
    assert not notice["recovered"] and notice["retry_count"] == 0
    assert [r["series"] for r in notice["attempts"]] == ["day", "month"]
    for row in notice["attempts"]:
        assert row["outcome"] == "cache" and row["http_status"] is None
        assert not row["stale"] and not row["refresh_failed"]
        assert row["retrieved_at"] in notice["user_text"]
