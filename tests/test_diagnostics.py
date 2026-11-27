from datetime import date

from xborder.diagnostics import eps_bridge, growth_diagnostics, trimmed_mean
from xborder.events import events_from_candidates, load_events, save_events
from xborder.models import Company, CompanyHistory, FiscalYear


def _company() -> Company:
    return Company(
        key="TEST.SS",
        name="Test",
        name_en="Test",
        market="A",
        exchange="SSE",
        sector="generic",
        subsector="test",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="TEST.SS",
        description="test",
    )


def _history() -> CompanyHistory:
    revenues = [100.0, 110.0, 120.0, 140.0, 160.0, 155.0, 150.0]
    margins = [0.10, 0.10, 0.11, 0.11, 0.12, 0.13, 0.14]
    years = []
    for index, revenue in enumerate(revenues):
        margin = margins[index]
        years.append(
            FiscalYear(
                year=2019 + index,
                period_end=date(2019 + index, 12, 31),
                currency="CNY",
                revenue=revenue,
                net_income=revenue * margin,
                eps=(revenue * margin) / 10.0,
                shares=10.0,
                net_margin=margin,
                roe=margin,
                fcf_conversion=0.9,
            )
        )
    return CompanyHistory(
        company=_company(),
        years=years,
        market={},
        current_price=15.0,
        current_price_date=date(2026, 11, 6),
        current_price_fin=15.0,
        fx_current=1.0,
        current_shares=10.0,
        latest_yoy_revenue=-0.09,
        latest_yoy_net_income=-0.08,
    )


def test_trimmed_mean_drops_two_high_two_low():
    values = [1, 2, 3, 4, 5, 100, 200]
    # Drop 1,2 and 100,200 -> mean of 3,4,5 = 4
    assert trimmed_mean(values) == 4.0


def test_trend_break_does_not_extrapolate_cagr():
    diagnostics = growth_diagnostics(_history(), load_events("TEST.SS"))
    assert diagnostics["trend_break"] is True
    assert diagnostics["base_growth"] == (diagnostics["recent_growth"] + diagnostics["trimmed_growth"]) / 2
    assert diagnostics["low_growth"] < 0
    assert diagnostics["high_growth"] > 0
    assert "最差历史单年不重复历史窗口" in diagnostics["rationale"]


def test_eps_bridge_decomposes_margin_driven_growth():
    bridge = eps_bridge(_history())
    assert bridge["revenue_growth"] < 0
    assert bridge["margin_growth"] > 0
    assert bridge["eps_growth"] > 0


def test_600750_events_are_structured_and_flag_unknown_acquisition_data():
    events = load_events("600750.SS")
    assert len(events.events) == 2
    assert events.has_restatement
    assert events.has_unquantified_acquisition
    assert any("追溯调整" in flag for flag in events.flags())


def test_agent_candidates_validate_and_round_trip(tmp_path):
    candidates = [
        {
            "event_id": "agent-1",
            "type": "acquisition",
            "close_date": "2025-06-30",
            "target": "Target Co",
            "stake": 0.6,
            "same_control": False,
            "acquired_revenue": 120.0,
            "confidence": "low",
            "status": "needs_review",
            "source_url": "https://example.com/report.pdf",
        }
    ]
    events = events_from_candidates("TEST.SS", candidates)
    assert len(events.events) == 1
    path = save_events(events, tmp_path)
    loaded = load_events("TEST.SS", tmp_path)
    assert path.exists()
    assert loaded.events[0].target == "Target Co"
    assert loaded.events[0].acquired_revenue == 120.0
