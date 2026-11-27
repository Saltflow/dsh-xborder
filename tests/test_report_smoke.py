from datetime import date
from types import SimpleNamespace

from xborder.config import settings_for
from xborder.events import EventSet
from xborder.history import central_price_payload, growth_summary
from xborder.models import Assumptions, ReportBundle
from xborder.report import _data_source_table, _kpi_value, render_report
from xborder.risk import model_failure_conditions, risks_for
from xborder.valuation import derive_assumptions, evaluate, sensitivity

from tests.test_valuation import _history


def test_energy_report_renders_without_error():
    history = _history("energy")
    assumptions = Assumptions(
        sector="energy",
        base={
            "revenue_growth": 0.0,
            "net_margin": 0.20,
            "fcf_conversion": 1.0,
            "payout": 0.50,
            "terminal_pe": 10.0,
        },
        low={
            "revenue_growth": -0.03,
            "net_margin": 0.18,
            "fcf_conversion": 0.9,
            "payout": 0.4,
            "terminal_pe": 8.0,
        },
        high={
            "revenue_growth": 0.03,
            "net_margin": 0.22,
            "fcf_conversion": 1.1,
            "payout": 0.6,
            "terminal_pe": 12.0,
        },
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    settings = settings_for()
    bundle = ReportBundle(
        target=history,
        peers=[],
        assumptions=assumptions,
        valuations=evaluate(history, assumptions, settings),
        selection_notes=["synthetic"],
        generated_at=date(2026, 11, 5),
        data_notes=[],
        risks=["risk 1", "risk 2", "risk 3"],
        model_failure=["failure 1"],
        sensitivity=sensitivity(history, assumptions, settings),
    )
    markdown = render_report(bundle)
    assert "# 跨市场投研报告" in markdown
    assert "价格纪律" in markdown
    assert "7% hurdle" in markdown
    assert "终值口径与当前价隐含折现率" in markdown
    assert "±15%–20%" not in markdown
    assert "未估计统计误差" in markdown


def test_source_table_shows_sourced_ttm_periods_and_warning():
    history = _history("energy")
    history.source_notes = {
        "provider": "eastmoney",
        "ttm_period_end": "2026-09-30",
        "ttm_notice_date": "2026-10-30",
        "ttm_update_date": "2026-10-31",
        "ttm_basis": "上年年报+本期累计−上年同期累计",
        "ttm_components": "FY2025；2026Q3；2025Q3",
        "ttm_point_in_time_warning": "报告期不代表报价日现金余额，披露和更新时点待核验。",
    }
    markdown = _data_source_table(SimpleNamespace(target=history, peers=[]))
    for text in ("目标公司成对 TTM", "截止日：2026-09-30", "披露日：2026-10-30",
                 "更新日：2026-10-31", "上年年报+本期累计−上年同期累计",
                 "FY2025；2026Q3；2025Q3", "不代表报价日现金余额"):
        assert text in markdown


def test_source_table_shows_annual_fallback_without_inventing_ttm_metadata():
    history = _history("energy")
    history.source_notes = {"provider": "eastmoney", "ttm_basis": "完整年报回退"}
    markdown = _data_source_table(SimpleNamespace(target=history, peers=[]))
    assert "完整年报回退" in markdown
    assert "截止日：" not in markdown
    assert "披露日：" not in markdown
    history.source_notes = {"provider": "eastmoney"}
    assert "目标公司成对 TTM" not in _data_source_table(SimpleNamespace(target=history, peers=[]))


def test_feasibility_tariff_keeps_four_decimal_places():
    assert _kpi_value(0.406, "CNY/kWh") == "0.4060 CNY/kWh"


def test_risk_wording_does_not_apply_perpetuity_or_invent_sensitivity():
    company = _history('energy').company
    combined = ' '.join(model_failure_conditions(company) + risks_for(company))
    assert '5%–15%' not in combined
    assert '永续增长率主导' not in combined


def test_financial_report_renders_without_revenue():
    history = _history("financial")
    for year in history.years:
        year.revenue = None
        year.net_margin = None
    settings = settings_for()
    assumptions = derive_assumptions(history, settings, EventSet("TEST.SS"))
    bundle = ReportBundle(
        target=history,
        peers=[],
        assumptions=assumptions,
        valuations=evaluate(history, assumptions, settings),
        selection_notes=["synthetic"],
        generated_at=date(2026, 11, 7),
        data_notes=[],
        risks=["risk 1", "risk 2", "risk 3"],
        model_failure=["failure 1"],
        sensitivity=sensitivity(history, assumptions, settings),
        diagnostics=assumptions.diagnostics,
        events=EventSet("TEST.SS").to_dict(),
    )
    markdown = render_report(bundle)
    assert "增长诊断状态" in markdown
    assert "金融模型不依赖收入" in markdown


def test_unavailable_valuation_report_renders_failure_state_without_prices():
    history = _history("energy")
    settings = settings_for()
    assumptions = derive_assumptions(history, settings, EventSet("TEST.SS"))
    failure = "行业模型不可用：关键经营数据不足；已停止估值，未用通用模型替代"
    bundle = ReportBundle(
        target=history,
        peers=[],
        assumptions=assumptions,
        valuations={},
        selection_notes=["synthetic"],
        generated_at=date(2026, 11, 12),
        data_notes=[failure],
        risks=["risk 1"],
        model_failure=[failure],
        sensitivity=[],
        heatmap={},
        diagnostics=assumptions.diagnostics,
        events=EventSet("TEST.SS").to_dict(),
        driver_model={
            "profile": "statement",
            "profile_label": "财务驱动代理",
            "status": "unavailable",
            "reason": "关键经营数据不足",
            "scenarios": {},
        },
        valuation_basis="unavailable",
    )
    markdown = render_report(bundle)
    assert "未估值" in markdown
    assert "行业模型不可用" in markdown
    assert "已停止估值，未用通用模型替代" in markdown
    assert "| 基准 7% 买入价 | —（未估值） |" in markdown
    assert "买入价约 ¥" not in markdown


def test_historical_payout_includes_special_and_loss_years():
    history = _history("energy")
    for fiscal, value in zip(history.years, [-0.2, 1.6, 1.8, 0.2, 2.0, 1.9, 0.1], strict=True):
        fiscal.payout = value
    assert growth_summary(history)["avg_payout"] == 1.6

def test_current_and_historical_centres_use_only_the_last_five_fiscal_years():
    history = _history("energy")
    for year in history.years[-5:]:
        history.market[year.year].pe = None
    central = central_price_payload(history)
    assert central["points"][-1]["rolling_multiple"] is None
    assert central["current"]["centralPrice"] is None
