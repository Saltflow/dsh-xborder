"""Offline REIT fixtures are synthetic unless explicitly labelled source excerpts."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from xborder import cli
from xborder.autoprovider import AutoProvisioner
from xborder.cache import Cache, CachedResponse, DataUnavailable
from xborder.config import Settings
from xborder.models import Company
from xborder.pipeline import build_bundle, load_data
from xborder.providers.reit import BASIC, ReitProvider, reit_candidate
from xborder.providers.reit_tables import compact, parse_distribution, parse_quarter
from xborder.reit_data import (ReitPeriod, assign_scopes, distribution_status,
                              period_coverage, quarter_from_ytd, restore_quarters)
from xborder.repository import ResearchRepository


def company():
    return Company("508999.SS", "fixture REIT", "", "A", "SSE", "fund", "reit",
                   "CNY", "CNY", "12-31", "508999.SS", "", instrument_type="reit")


def response(payload):
    return CachedResponse("https://example.test", "2026-11-28T00:00:00Z",
                          200, payload, False, "fixture")


def basic(kind="不动产投资信托基金REITs"):
    return {"SECURITY_CODE": "508999", "SECUCODE": "508999.SH",
            "SECURITY_NAME": "fixture REIT", "SECURITY_TYPE": kind}


@pytest.mark.parametrize("raw", ["508999", "508999.SH", "508999.SS", "180999", "180999.SZ"])
def test_prefix_is_candidate_only(raw):
    assert reit_candidate(raw)


@pytest.mark.parametrize("raw", ["510880", "159915", "000001", "NVDA", "508999.HK"])
def test_non_reit_inputs_unchanged(raw):
    assert not reit_candidate(raw)


@pytest.mark.parametrize("payload", [
    {"success": False, "result": None, "code": 9201},
    {"success": True, "result": {"data": [basic("股票")] }},
    {"success": True, "result": {"data": [{**basic(), "SECURITY_CODE": "508998"}] }},
])
def test_unknown_type_never_etf(monkeypatch, payload):
    cache = SimpleNamespace(get_json=lambda *a, **kw: response(payload))
    monkeypatch.setattr(AutoProvisioner, "_provision_etf",
                        lambda *a: pytest.fail("ETF fallback"))
    with pytest.raises(DataUnavailable):
        AutoProvisioner(cache).provision("508999")


def test_identity_comes_from_metadata_and_checks_exchange():
    calls = []
    def get(url, **kwargs):
        calls.append(kwargs["params"]["reportName"])
        return response({"success": True, "result": {"data": [basic()]}})
    provider = ReitProvider(SimpleNamespace(get_json=get))
    resolved = provider.resolve("508999")
    assert resolved.is_reit and not resolved.is_etf
    assert resolved.exchange == "SSE" and calls == [BASIC]
    with pytest.raises(ValueError, match="suffix"):
        provider.resolve("508999.SZ")


def period(start, end, value, scope="initial", basis="single_quarter"):
    return ReitPeriod(start, end, basis, value, "0", start[:4] + "-01-01", value,
                      "0", 1000000, "2026-10-27", {"url": "fixture"},
                      complete_quarter=True, asset_scope=scope)


def test_ytd_difference_uses_same_scope_and_keeps_sources():
    q2 = period("2026-01-01", "2026-06-30", "30.15", basis="ytd")
    q3 = period("2026-01-01", "2026-09-30", "50.20", basis="ytd")
    row = quarter_from_ytd(q3, q2)
    assert (row.start, row.end, row.available) == ("2026-07-01", "2026-09-30", "20.05")
    assert row.ytd_available == "50.20" and row.derivation == "ytd_difference"
    assert set(row.source) == {"current", "previous"}
    with pytest.raises(ValueError):
        quarter_from_ytd(replace(q3, asset_scope="after:2026-07-15"), q2)
    with pytest.raises(ValueError):
        quarter_from_ytd(q3, replace(q2, end="2026-03-31"))


def test_expansion_segments_pre_transition_post_and_blocks_comparable_ttm():
    rows = [period("2025-07-01", "2025-09-30", "10"),
            period("2025-10-01", "2025-12-31", "10"),
            period("2026-01-01", "2026-03-31", "20"),
            period("2026-04-01", "2026-06-30", "20"),
            period("2026-07-01", "2026-09-30", "20")]
    assign_scopes(rows, [{"date": "2025-12-25", "kind": "asset_consolidation"}])
    assert rows[0].asset_scope == "initial"
    assert rows[1].asset_scope == "mixed"
    assert rows[2].asset_scope == "after:2025-12-25"
    assert period_coverage(rows)["four_consecutive"]
    assert not period_coverage(rows)["comparable_four_quarters"]
    assert "扩募" in period_coverage(rows)["status"]


def test_short_history_and_gaps_do_not_claim_four_quarters():
    rows = [period("2026-07-01", "2026-09-30", "10")]
    assert period_coverage(rows)["status"] == "不足四季"
    assert period_coverage([])["status"] == "无完整季度"
    assert not period_coverage(rows * 4)["four_consecutive"]


def test_missing_single_quarter_is_restored_in_record_pipeline():
    prior = period("2026-04-01", "2026-06-30", "15")
    current = period("2026-07-01", "2026-09-30", None)
    prior.ytd_available = "30.15"
    current.ytd_available = "50.20"
    restored = restore_quarters([prior, current])[-1]
    assert restored.available == "20.05" and restored.derivation == "ytd_difference"
    assert restore_quarters([prior, replace(current, asset_scope="mixed")])[-1].available is None


def quarter_text(code="508999"):
    return f"""2026年第3季度报告 基金主代码{code}
报告期末基金份额总额 947,803,412.00 份
2.3 不动产基金扩募情况
第1次扩募 2025-12-18 向原持有人配售 1,132,942,632.36 已完成扩募
注：第1次扩募份额上市时间为2026年1月12日。
2.4 基金管理人
3.3.1 本报告期的可供分配金额 单位：人民币元
期间 可供分配金额 单位可供分配金额
本期 23,045,667.76 0.0243 -
本年累计 68,350,222.69 0.0721 -
3.3.2 本报告期的实际分配金额 单位：人民币元
本期 22,766,227.04 0.0240 -
本年累计 59,161,868.05 0.0624 -
3.3.3 计算过程
新项目于2025年12月25日（股权交割日）后纳入合并范围。"""


def notice(title="2026年第3季度报告", disclosed="2026-10-27"):
    return {"FUNDCODE": "508999", "TITLE": title, "PUBLISHDATE": disclosed,
            "source": {"url": "https://example.test/fixture.pdf"}}


def test_quarter_parser_preserves_decimal_table_boundaries_and_break_dates():
    row, events = parse_quarter([quarter_text()], notice(), "2022-11-18")
    assert row.available == "23045667.76"
    assert row.ytd_available == "68350222.69"
    assert row.actual_distributed == "22766227.04"
    assert row.shares == 947803412
    assert {e["kind"]: e["date"] for e in events} == {
        "fundraising": "2025-12-18", "new_units_listed": "2026-01-12",
        "asset_consolidation": "2025-12-25"}
    with pytest.raises(ValueError, match="code"):
        parse_quarter([quarter_text("508998")], notice(), "2022-11-18")


def test_no_distribution_is_zero_only_when_explicit():
    text = quarter_text()
    a, b = text.index("3.3.2"), text.index("3.3.3")
    row, _ = parse_quarter([text[:a] + "3.3.2 本报告期的实际分配金额 无。" + text[b:]],
                           notice(), "2022-11-18")
    assert row.actual_distributed == row.ytd_actual_distributed == "0"
    row, _ = parse_quarter([text[:a] + "3.3.2 表未披露" + text[b:]], notice(), "2022-11-18")
    assert row.actual_distributed is None and row.gaps


def test_distribution_dates_and_per_ten_units_do_not_leak_into_paid():
    text = """公告送出日期：2026年11月25日 公募REITs代码508999
本次公募REITs分红方案（单位：元/10份公募REITs份额） 0.2431
权益登记日2026年11月27日
除息日2026年11月30日（场内）2026年11月27日（场外）
现金红利发放日2026年12月3日（场内）2026年12月1日（场外）
分红对象 全体持有人"""
    row = parse_distribution([text], notice("分配公告", "2026-11-25"), "2026-11-28")
    assert row.per_unit == "0.02431"
    assert row.paid_date_exchange == "2026-12-03"
    assert row.paid_date_off_exchange == "2026-12-01"
    assert row.status == "待支付" and not row.confirmed_paid
    assert distribution_status("2026-12-03", "2026-12-04") != "已到账"
    assert distribution_status("2026-12-03", "2026-12-04", confirmed=True) == "已到账"


def test_pipeline_routes_before_corporate_history_and_blocks_report(monkeypatch):
    monkeypatch.setattr(ResearchRepository, "__init__", lambda self, settings: setattr(self, "cache", None))
    monkeypatch.setattr(ResearchRepository, "load_company", lambda *a: pytest.fail("corporate load"))
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *a: pytest.fail("history gate"))
    monkeypatch.setattr(ReitProvider, "load", lambda *a: SimpleNamespace(to_dict=lambda: {"instrument_type": "reit"}))
    assert load_data(company(), Settings()) == {"instrument_type": "reit"}
    with pytest.raises(DataUnavailable, match="data"):
        build_bundle(company(), Settings())
    monkeypatch.setattr("xborder.autoprovider.resolve_target", lambda *a: (company(), []))
    with pytest.raises(DataUnavailable, match="data"):
        build_bundle("508999", Settings())


def test_repository_rejects_direct_corporate_reit_call():
    repo = object.__new__(ResearchRepository)
    with pytest.raises(DataUnavailable, match="annual"):
        repo.load_company(company())


def test_data_cli_json_has_no_report_or_valuation(monkeypatch, capsys):
    monkeypatch.setattr(cli, "resolve_target", lambda *a: (company(), []))
    monkeypatch.setattr(cli, "load_data", lambda *a: {"instrument_type": "reit", "fund": {}})
    monkeypatch.setattr(cli, "build_bundle", lambda *a, **kw: pytest.fail("report pipeline"))
    assert cli.main(["data", "508999", "--offline"]) == 0
    import json
    assert json.loads(capsys.readouterr().out) == {"instrument_type": "reit", "fund": {}}
