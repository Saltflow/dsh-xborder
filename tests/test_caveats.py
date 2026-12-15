"""A01/A04 fault injection: receipts, refusal and export consistency."""
from dataclasses import replace
from types import SimpleNamespace
import json

import pytest

from xborder.cache import Cache, DataUnavailable
from xborder.caveats import cache_caveats, banner, source_fields
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.diagnostics import growth_diagnostics
from xborder.report import render_report
from xborder.valuation import derive_assumptions, evaluate
from tests.test_diagnostics import _history
from tests.test_workbench import bundle

URL = "https://stockanalysis.com/quote/test/financials/"


def cached(tmp_path, monkeypatch, **kwargs):
    cache = Cache(tmp_path, **kwargs)
    cache._write(cache._key(URL, None) + "-text", URL, None, {"text": "cached text"})
    def fail(*args, **kw):
        raise OSError("injected network failure")
    monkeypatch.setattr(cache.session, "get", fail)
    return cache


@pytest.mark.parametrize("offline", [False, True])
def test_text_failure_receipt_and_report(tmp_path, monkeypatch, offline):
    cache = cached(tmp_path, monkeypatch, force=True, offline=offline)
    other = "https://example.test/json"
    cache._write(cache._key(other, None), other, None, {"ok": True})
    cache.force = False
    cache.get_json(other)
    cache.force = True
    response = cache.get_text(URL)
    assert response.refresh_failed and not response.stale
    entries = cache.manifest()
    assert len(entries) == 2
    receipt = next(e for e in entries if e["url"] == URL)
    assert receipt["retrieved_at"] == response.retrieved_at
    b = replace(bundle(), cache_manifest=entries)
    item = next(c for c in _bundle_json(b)["caveats"] if c["code"] == "A01")
    assert item["code"] == "A01" and item["action"] == "use_cache"
    assert item["as_of"] == response.retrieved_at and item["source"] == URL
    assert ("未执行刷新" if offline else "来源刷新失败") in item["user_text"]
    report = render_report(b)
    assert item["user_text"] in report and report.index("提示") < report.index("# 跨市场")
    assert "以下缓存已过期" not in report


@pytest.mark.parametrize("mutation", [{"retrieved_at": "2000-01-01T00:00:00+00:00"},
    {"retrieved_at": ""}, {"ttl_seconds": None}, {"ttl_seconds": -1},
    {"retrieved_at": "2999-01-01T00:00:00+00:00"}])
@pytest.mark.parametrize("offline", [False, True])
def test_text_rejects_missing_or_expired_gate(tmp_path, monkeypatch, mutation, offline):
    cache = cached(tmp_path, monkeypatch, force=True, offline=offline)
    payload, meta = cache._read(cache._key(URL, None) + "-text")
    monkeypatch.setattr(cache, "_read", lambda key: (payload, {**meta, **mutation}))
    with pytest.raises(DataUnavailable, match="已停止取数"):
        cache.get_text(URL)


def test_text_success_and_cache_hit_are_recorded(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    monkeypatch.setattr(cache.session, "get", lambda *a, **kw: SimpleNamespace(
        status_code=200, text="fresh", raise_for_status=lambda: None))
    assert cache.get_text(URL).payload == "fresh"
    assert cache.manifest()[0]["from_cache"] is False
    cache = Cache(tmp_path)
    assert cache.get_text(URL).from_cache
    assert cache.manifest()[0]["from_cache"] is True
    assert cache_caveats(cache.manifest()) == []


def test_no_cache_or_substitution_permission_refuses(tmp_path, monkeypatch):
    cache = cached(tmp_path, monkeypatch, force=True, allow_stale=False)
    with pytest.raises(DataUnavailable):
        cache.get_text(URL)
    monkeypatch.setattr(cache, "_read", lambda key: None)
    with pytest.raises(DataUnavailable):
        cache.get_text(URL)


def test_growth_zero_is_observed_but_missing_is_not_zero():
    h = _history()
    h.latest_yoy_revenue = None
    for year in h.years:
        year.revenue = 100
    assert growth_diagnostics(h)["base_growth"] == 0
    assert derive_assumptions(h, Settings()).base["revenue_growth"] == 0
    for year in h.years[:-1]:
        year.revenue = None
    d = growth_diagnostics(h)
    assert d["recent_growth"] is None and d["trimmed_growth"] is None
    assert d["base_growth"] is None and d["status"] == "missing_growth"
    assumptions = derive_assumptions(h, Settings())
    assert evaluate(h, assumptions, Settings()) == {}
    assert evaluate(h, assumptions, Settings(), bundle().driver_model) == {}
    assert next(c for c in assumptions.diagnostics["caveats"] if c["code"] == "A04")["replacement_input"] is None
    h.latest_yoy_revenue = 0
    d = growth_diagnostics(h)
    assert d["recent_growth"] == 0 and d["missing_anchors"] == ["长期"]
    assert d["base_growth"] is None
    h = _history()
    h.latest_yoy_revenue = None
    for year in h.years[-3:]:
        year.revenue = None
    d = growth_diagnostics(h)
    assert d["missing_anchors"] == ["近期"] and d["trimmed_growth"] is not None
    assert d["base_growth"] is None


def test_banner_collapses_after_three_and_escapes():
    item = dict(user_text="<script>假设</script>", source="未知", as_of="未知")
    html = banner([item] * 4)
    assert html.count("<li ") == 4 and "展开其余 1 条" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert html.index("<details>") > html.index("</li>" )


@pytest.mark.parametrize('detail', [None, {}, {'ttm': {'components': [1, 2]}},
    'https://example.test/' + 'a'*120, 'technical '*100, {'provider': '东方财富结构化财务接口'}])
def test_source_length_and_original_detail(detail):
    result = source_fields(detail)
    assert isinstance(result['source'], str) and len(result['source']) <= 120
    assert not result['source'].startswith(('{', '['))
    assert result['source_detail'] == detail


def test_long_source_url_uses_provider_or_hostname_without_truncating_evidence():
    url = 'https://example.test/' + 'a'*120
    notes = dict(main_url=url, provider='东方财富结构化财务接口', ttm={'component': 1})
    assert source_fields(notes) == dict(source=notes['provider'], source_detail=notes)
    assert source_fields(url)['source'] == 'example.test 来源（完整地址见 source_detail）'
    assert source_fields({'ttm': {'component': 1}})['source'].startswith('来源未知')


def test_info_is_collapsed_even_before_warning_and_error():
    info = dict(severity='info', user_text='普通说明', source='来源', as_of='未知')
    warning = {**info, 'severity': 'warning', 'user_text': '缺年警告'}
    error = {**info, 'severity': 'error', 'user_text': '已暂停估价'}
    html = banner([info, warning, error])
    visible, folded = html.split('<details>', 1)
    assert '普通说明' not in visible and '缺年警告' in visible and '已暂停估价' in visible
    assert '另有 1 条说明' in folded and '普通说明' in folded
    assert '<details open' not in html
    assert '<li ' not in banner([info]).split('<details>', 1)[0]


def test_pipeline_missing_growth_exports_refusal(monkeypatch):
    from xborder import pipeline
    h = _history()
    h.latest_yoy_revenue = None
    for year in h.years[:-1]:
        year.revenue = None
    repo = SimpleNamespace(load_bundle=lambda *args: (h, [], []),
                           cache=SimpleNamespace(manifest=lambda: []))
    monkeypatch.setattr(pipeline, "ResearchRepository", lambda settings: repo)
    result = pipeline.build_bundle(h.company, Settings())
    payload = _bundle_json(result)
    assert len(payload["valuations"]) == 3 and payload["quality"]["status"] == "degraded"
    item = next(c for c in payload["caveats"] if c["code"] == "A04")
    assert item["code"] == "A04" and item["status"] == "missing"
    assert item['action']=='degraded_input' and item["user_text"] in render_report(result)
    assert any(c['code']=='D02' for c in payload['caveats'])
    assert payload["diagnostics"].get("base_growth") is None
    assert next(c for c in payload['caveats'] if c['code']=='D02')['source_detail']['original_diagnostics']['base_growth'] is None


def test_reit_source_receipt_reaches_json_and_report():
    from tests.test_reit_report import fixture
    from xborder.reit_workbench import build
    from xborder.reit_report import render_reit_report
    data, evidence = fixture()
    data.sources.append(dict(url=URL, retrieved_at="2026-12-01T00:00:00+00:00",
                             from_cache=True, refresh_failed=True, stale=False))
    result = build(data, evidence)
    item = json.loads(json.dumps(result))["caveats"][0]
    assert item["user_text"] in render_reit_report(result)
    assert item["source"] == URL and item["as_of"].startswith("2026-12-01")
