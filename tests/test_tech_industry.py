from dataclasses import replace

import pytest

from xborder.industry import build_industry_panel, profile_for
from tests.test_industry_panel import make_company, make_history


@pytest.mark.parametrize("industry", [
    "电子元件", "半导体", "电子-半导体-集成电路", "通信设备", "通信传输设备",
    "光学元件", "软件开发", "计算机设备", "消费电子", "算力设备", "光模块",
    "通用机械",  # Recognized source industry outside the explicit tech rules.
])
def test_source_industry_without_dedicated_model_is_explicit_proxy(industry):
    company = make_company("TEST", sector="generic", subsector=industry)
    assert profile_for(company) == "generic"
    assert profile_for(replace(company, key="ANOTHER", yahoo="ANOTHER")) == "generic"
    panel = build_industry_panel(make_history(company, [0.2] * 7), [])
    assert panel["profile"] == "generic"
    assert industry in panel["profile_basis"]
    assert "财务代理，未使用专用经营模型" in panel["notes"]


@pytest.mark.parametrize("industry", [
    "", "  ", "other", "Unknown", "unclassified", "generic", "不明确", "行业未分类",
    "银行/保险",  # Conflicting specialized classifications cannot silently fall back.
])
def test_unknown_or_conflicting_industry_still_stops(industry):
    company = make_company("TEST", sector="generic", subsector=industry)
    with pytest.raises(ValueError, match="主营行业无法明确识别"):
        profile_for(company)


@pytest.mark.parametrize("industry,expected", [
    ("煤炭", "coal"), ("银行", "bank"), ("保险", "insurance"),
    ("白酒", "baijiu"), ("通信运营", "telecom"),
])
def test_existing_dedicated_profiles_keep_precedence(industry, expected):
    assert profile_for(make_company("TEST", subsector=industry)) == expected


@pytest.mark.parametrize("years", [2, 7])
def test_report_proxy_annotation_and_history_gate(monkeypatch, years):
    from xborder.cli import _bundle_json
    from xborder.config import Settings
    from xborder.pipeline import build_bundle
    from xborder.report import render_report
    from xborder.repository import ResearchRepository
    from tests.test_valuation import _history

    history = _history("generic")
    history.company = make_company("TEST", sector="generic", subsector="通用机械")
    history.years = history.years[-years:]
    history.latest.cash = 0.0  # Explicit synthetic cash, not an assumed missing value.
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *args: (history, [], []))
    monkeypatch.setattr(ResearchRepository, "dual_listing_snapshot", lambda *args: None)
    bundle = build_bundle(history.company, Settings(offline=True))
    payload = _bundle_json(bundle)
    assert payload["industry"]["profile"] == "generic"
    assert "财务代理，未使用专用经营模型" in render_report(bundle)
    assert len(payload["valuations"]) == 3
    assert payload["driver_model"]["profile"] == "statement"
    if years < 3: assert any(c['code']=='D02' for c in payload['caveats'])
