"""Frozen synthetic observations. No network or changes to export fixtures."""
from dataclasses import replace
from datetime import date, timedelta

import pytest
import requests

from tests.test_etf import etf_history
from xborder.cache import Cache, DataUnavailable
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.fund_coverage import coverage_text
from xborder.pipeline import build_bundle
from xborder.providers.etf import EtfProvider, INDEX_DATA_URL, GROUP_LIST_URL
from xborder.providers.etf_series import SERIES, SAFE, checked_bundle
from xborder.report import render_report
from xborder.repository import ResearchRepository

CSI, HK, US = "515180.SS", "520550.SS", "159655.SZ"


class Response:
    status_code = 200

    def __init__(self, body):
        self.body = body
        self.content = body if isinstance(body, bytes) else str(body).encode()

    def json(self):
        return self.body

    def raise_for_status(self):
        pass


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr("xborder.cache.CACHE_DIR", tmp_path)

    def make(symbol, bad="", price=1.9):
        name, code, vendor, label, currency, category, page, fund, _ = SERIES[symbol]
        t = etf_history(price)
        t.company = replace(t.company, key=symbol, yahoo=symbol, exchange="SZSE" if symbol == US else "SSE")
        t.current_price_date = date(2025, 12, 11)
        monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *a: (t, [], []))
        profile = dict(FCODE=symbol[:6], INDEXNAME=name, INDEXCODE="000015" if bad == "code" else "",
                       FTYPE="指数型-海外股票" if symbol == US else "指数型-股票")
        if bad == "name":
            profile["INDEXNAME"] = "上证红利指数"
        monkeypatch.setattr(EtfProvider, "fund_profile", lambda *a: profile)
        monkeypatch.setattr(EtfProvider, "_resolve_index_code", lambda *a: pytest.fail("fuzzy match"))
        if bad == "currency":
            t.company = replace(t.company, price_currency="USD")

        def post(url, json, **kwargs):
            if url == INDEX_DATA_URL:
                assert json["code"] == vendor and vendor != "000015.SH"
                if bad == "source":
                    raise requests.Timeout()
                rows = [["日期", "收盘价", "pe", "pb", "roe"]]
                if bad != "empty":
                    for y in range(2019 if bad == "short" else 2018, 2025):
                        for i in range(60):
                            rows.append([(date(y, 1, 1) + timedelta(days=i)).isoformat(), 1000+y, 12, 1, .08])
                    rows += [["2025-12-10", 3000, 10, 1, .1], ["2025-12-11", 3010, 10, 1, .1]]
                    if bad == "pe":
                        rows[-1][2] = None
                return Response({"data": rows})
            assert url == GROUP_LIST_URL and json["p"] == page
            assert json["category"] == category or (bad == "vendor" and vendor == "SPX.GI" and json["category"] in (6, 8))
            row = dict(gu_code=vendor, gu_name=label, gu_xilv="%" if bad == "yield" else "4%")
            if bad == "vendor":
                row["gu_code"] = "000015.SH"
            return Response({"data": dict(list=[row], update_time="2025-12-09" if bad == "time" else "2025-12-11")})

        def get(url, **kwargs):
            if "fhsp_" in url:
                value = "来源失败" if bad == "split" else "暂无拆分信息!"
                return Response((f"<title>{symbol[:6]}</title><table><tr><td>拆分折算日</td></tr>"
                                 f"<tr><td>{value}</td></tr></table>").encode())
            if url == SAFE:
                col = "英镑" if bad == "fx_unit" else "美元"
                day = "2025-12-12" if bad == "fx_day" else "2025-12-10"
                return Response((f"<table><tr><td>日期</td><td>{col}</td><td>港元</td></tr>"
                                 f"<tr><td>{day}</td><td>700</td><td>89</td></tr>"
                                 "<tr><td>2025-12-11</td><td>710</td><td>90</td></tr></table>").encode())
            assert url == fund
            nav_day = "2025-12-01" if bad == "nav" else "2025-12-10"
            if currency == "USD":
                return Response(f'华夏标普500ETF(QDII) 159655<div class="item">1.5净值（{nav_day}）</div>'.encode("gbk"))
            return Response(f'招商恒生港股通红利低波动 520550<div class="item">1.5单位净值({nav_day})</div>'.encode())

        monkeypatch.setattr(requests, "post", post)
        monkeypatch.setattr(requests, "get", get)
        return build_bundle(t.company, Settings(offline=True, force_refresh=False)) if bad == "offline" else build_bundle(t.company, Settings())

    return make


@pytest.mark.parametrize("symbol,request_code", [(CSI, "000922.CSI"), (US, "SPX.GI"), (HK, "HSHYLV.HI")])
def test_exact_series_and_seven_years(run, symbol, request_code):
    b = run(symbol)
    raw = _bundle_json(b)
    q = raw["quality"]
    assert q["grade"] == "B" and coverage_text(q) in render_report(b)
    assert q["evidence"]["series"]["request_code"] == request_code
    assert q["evidence"]["sample_days"] == [60] * 7
    assert set(raw["valuations"]) == {"low", "base", "high"}


@pytest.mark.parametrize("symbol,reason", [(CSI, "short"), (CSI, "pe"), (CSI, "source"), (CSI, "yield"),
    (HK, "empty"), (HK, "offline"), (HK, "vendor"), (HK, "code"), (HK, "name"),
    (US, "split"), (US, "currency"), (US, "time"), (US, "fx_day"), (US, "fx_unit"), (US, "nav")])
def test_reject_without_prices(run, symbol, reason):
    b = run(symbol, reason)
    raw = _bundle_json(b)
    assert raw["quality"]["grade"] == "C" and raw["quality"]["missing"]
    assert not raw["valuations"] and raw["valuation_basis"] == "unavailable"
    assert not raw["charts"]["valuation"]["available"]
    assert coverage_text(raw["quality"]) in render_report(b)


def test_us_unit_is_independent_of_market_premium(run):
    b, other = run(US), run(US, price=2.4)
    expected = 1.5 / 7 / 3000 * 3010 * 7.1
    assert b.assumptions.base["eps0"] == pytest.approx(expected / 10)
    assert b.valuations["base"].hurdle_prices == other.valuations["base"].hurdle_prices
    assert "境外收盘晚于境内" in render_report(b) and "当前价用于估值" not in render_report(b)
    b.etf_metrics["series"]["fx_currency"] = "HKD"
    assert not checked_bundle(b).valuations


def test_f10_requested_code_cannot_replace_reported_code(monkeypatch):
    r = Response(b"")
    r.text = ("<title>ETF(515180)</title><table><tr><th>基金代码</th><td>520550（主代码）</td></tr>"
              "<tr><th>基金简称</th><td>红利ETF</td></tr></table>")
    monkeypatch.setattr(requests, "get", lambda *a, **kw: r)
    with pytest.raises(DataUnavailable, match="主代码"):
        EtfProvider(Cache())._fund_profile_html("515180")


def test_never_relabel_old_prices(run):
    b = run(HK)
    b.etf_metrics["index_code"] = "000015"
    b.etf_metrics.pop("series")
    raw = _bundle_json(b)
    assert raw["quality"]["grade"] == "C" and not raw["valuations"]
    assert not raw["workbench"] and not raw["charts"]["valuation"]["available"]
    assert not raw["assumptions"]["base"] and not raw["driver_model"]["dcf_paths"]
    assert "上证红利" in render_report(b) and "买入价" not in render_report(b)


def test_spx_moved_groups_must_agree(monkeypatch):
    from xborder.providers.etf_series import receipt, yield_observation, series_summary
    from xborder.cache import DataUnavailable
    row = dict(gu_code="SPX.GI", gu_name="标普500", gu_xilv="1.09%")
    groups = {5: [], 6: [row], 8: [dict(row)]}
    def post(url, json, **kwargs):
        return Response({"data": dict(list=groups[json["category"]], update_time="2026-12-29")})
    monkeypatch.setattr(requests, "post", post)
    e = receipt(US)
    assert yield_observation(e) == pytest.approx(.0109)
    assert e["category"] == 6 and e["original_category"] == 5
    assert "原列表 5" in series_summary(e)
    for key, val in [("gu_xilv", "9%"), ("gu_name", "标普500信息技术")]:
        groups[8] = [{**row, key: val}]
        with pytest.raises(DataUnavailable, match="冲突"):
            yield_observation(receipt(US))
