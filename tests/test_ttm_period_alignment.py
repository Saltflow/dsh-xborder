"""A-share paired TTM periods: synthetic cases, not business acceptance."""
from copy import deepcopy

import pytest
from xborder.cache import Cache
from xborder.identity import known_company
from xborder.providers.eastmoney import (
    A_INCOME,
    A_MAIN,
    EastmoneyProvider,
    _paired_ttm,
    _ttm_value,
)


def row(period, revenue, profit, notice=None, update=None):
    return {"REPORT_DATE": period, "TOTALOPERATEREVE": revenue,
            "PARENTNETPROFIT": profit, "NOTICE_DATE": notice, "UPDATE_DATE": update}


def usable_rows():
    return [row("2025-12-31", 100, 10, "2026-03-31", "2026-03-31 12:00:00"),
            row("2026-09-30", 90, 12, "2026-10-30", "2026-10-30 09:00:00"),
            row("2025-09-30", 70, 8, "2025-10-30", "2026-10-30 08:00:00")]


def test_complete_pair_has_matching_ttm_and_all_component_provenance():
    result = _paired_ttm(usable_rows())
    assert result["ttm_revenue"] == pytest.approx(120)
    assert result["ttm_net_income"] == pytest.approx(14)
    assert result["ttm_period_end"] == "2026-09-30"
    assert result["ttm_notice_date"] == "2026-10-30"
    assert result["ttm_update_date"] == "2026-10-30 09:00:00"
    assert "2025-09-30" in result["ttm_components"]
    assert "更新2026-10-30 08:00:00" in result["ttm_components"]
    assert "未核验" in result["ttm_point_in_time_warning"]
    assert "不等于披露日" in result["ttm_point_in_time_warning"]


def test_unpaired_interim_fields_never_cross_period():
    rows = usable_rows()
    rows[1]["PARENTNETPROFIT"] = None
    rows.append(row("2026-06-30", 60, 6))
    result = _paired_ttm(rows)
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
    assert result["ttm_period_end"] == "2025-12-31"
    assert result["ttm_latest_source_period"] == "2026-09-30"
    assert "完整年报回退" in result["ttm_basis"]


@pytest.mark.parametrize("which", [0, 2])
def test_missing_pair_in_annual_or_prior_never_uses_single_field(which):
    rows = usable_rows()
    rows[which]["PARENTNETPROFIT"] = None
    result = _paired_ttm(rows)
    if which == 0:
        assert result["ttm_revenue"] is None and result["ttm_net_income"] is None
        assert "缺少" in result["ttm_basis"]
    else:
        assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
        assert "完整年报回退" in result["ttm_basis"]


def test_no_annual_does_not_call_ytd_ttm():
    rows = [row("2026-09-30", 90, 12), row("2025-09-30", 70, 8)]
    result = _paired_ttm(rows)
    assert result["ttm_revenue"] is result["ttm_net_income"] is None
    assert result["ttm_period_end"] == "未知"
    assert _ttm_value(rows, "TOTALOPERATEREVE") is None


def test_wrong_annual_year_uses_complete_older_annual_only():
    rows = [row("2024-12-31", 100, 10), row("2026-09-30", 90, 12),
            row("2025-09-30", 70, 8)]
    result = _paired_ttm(rows)
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
    assert result["ttm_period_end"] == "2024-12-31"
    assert "回退" in result["ttm_basis"]
    assert _ttm_value(rows, "TOTALOPERATEREVE") == 100


def test_leap_day_nonquarter_does_not_construct_invalid_prior_date():
    result = _paired_ttm([row("2023-12-31", 100, 10), row("2024-02-29", 30, 3)])
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
    assert result["ttm_period_end"] == "2023-12-31"
    assert result["ttm_latest_source_period"] == "2024-02-29"
    assert "回退" in result["ttm_basis"]


def test_missing_or_invalid_provenance_is_unknown_not_report_period():
    result = _paired_ttm([row("2025-12-31", 100, 0, "bad", None)])
    assert result["ttm_net_income"] == 0
    assert result["ttm_notice_date"] == "未知"
    assert result["ttm_update_date"] == "未知"
    assert "披露未知，更新未知" in result["ttm_components"]


def test_missing_prior_returns_annual_without_fabricating_zero():
    result = _paired_ttm(usable_rows()[:2])
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
    assert result["ttm_period_end"] == "2025-12-31"


def test_duplicate_versions_require_unique_known_most_recent_update():
    rows = usable_rows()
    older = deepcopy(rows[1])
    older.update(TOTALOPERATEREVE=80, PARENTNETPROFIT=11,
                 UPDATE_DATE="2026-10-01")
    result = _paired_ttm([*rows, older])
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (120, 14)
    assert "2026-10-30" in result["ttm_update_date"]
    older["UPDATE_DATE"] = None
    result = _paired_ttm([*rows, older])
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
    assert result["ttm_latest_source_update_date"] == "未知"
    assert "回退" in result["ttm_basis"]


def test_nonfinite_amount_does_not_make_ttm_or_full_year():
    rows = usable_rows()
    rows[1]["PARENTNETPROFIT"] = float("nan")
    result = _paired_ttm(rows)
    assert (result["ttm_revenue"], result["ttm_net_income"]) == (100, 10)
    assert "回退" in result["ttm_basis"]


def test_provider_output_keeps_zero_and_paired_notes_without_network(tmp_path, monkeypatch):
    provider = EastmoneyProvider(Cache(tmp_path))
    rows = [row("2025-12-31", 0, 0, "2026-03-31", "2026-03-31")]
    monkeypatch.setattr(provider, "_a_report", lambda name, code: rows if name == A_MAIN else [])
    monkeypatch.setattr(provider, "_a_dividends", lambda code: {})
    _, notes = provider.fetch_a(known_company("600938.SS"))
    assert notes["ttm_revenue"] == "0.0"
    assert notes["ttm_net_income"] == "0.0"
    assert notes["ttm_period_end"] == "2025-12-31"
    assert "报价日" in notes["ttm_point_in_time_warning"]


def test_older_fallback_pair_is_withheld_next_to_newer_fiscal_year(tmp_path, monkeypatch):
    """FY2025 annual row missing attributable profit must not pair FY2024 TTM
    with FY2025 cash/equity: the income statement still supplies the profit,
    so the model would otherwise open from two different periods."""
    provider = EastmoneyProvider(Cache(tmp_path))
    main = [row("2024-12-31", 100, 10, "2025-03-31", "2025-03-31"),
            row("2025-12-31", 200, None, "2026-03-31", "2026-03-31")]
    income = [{"REPORT_DATE": "2025-12-31", "PARENT_NETPROFIT": 20,
               "TOTAL_OPERATE_INCOME": 200}]

    def report(name, code):
        if name == A_MAIN:
            return main
        return income if name == A_INCOME else []

    monkeypatch.setattr(provider, "_a_report", report)
    monkeypatch.setattr(provider, "_a_dividends", lambda code: {})
    years, notes = provider.fetch_a(known_company("600938.SS"))
    assert years[-1].period_end.isoformat() == "2025-12-31"
    assert years[-1].net_income == pytest.approx(20)
    assert notes["ttm_revenue"] == "" and notes["ttm_net_income"] == ""
    assert "早于最新完整财年2025-12-31" in notes["ttm_basis"]
    assert notes["ttm_period_end"] == "2024-12-31"
    assert "已停止使用" in notes["ttm_point_in_time_warning"]


def test_fresh_rolling_pair_passes_provider_period_check(tmp_path, monkeypatch):
    provider = EastmoneyProvider(Cache(tmp_path))
    rows = [row("2025-12-31", 100, 10, "2026-03-31", "2026-03-31"),
            row("2026-09-30", 90, 12, "2026-10-30", "2026-10-30"),
            row("2025-09-30", 70, 8, "2025-10-30", "2025-10-30")]
    monkeypatch.setattr(provider, "_a_report", lambda name, code: rows if name == A_MAIN else [])
    monkeypatch.setattr(provider, "_a_dividends", lambda code: {})
    years, notes = provider.fetch_a(known_company("600938.SS"))
    assert years[-1].period_end.isoformat() == "2025-12-31"
    assert float(notes["ttm_revenue"]) == pytest.approx(120)
    assert float(notes["ttm_net_income"]) == pytest.approx(14)
    assert notes["ttm_period_end"] == "2026-09-30"
    assert "不可用" not in notes["ttm_basis"]
