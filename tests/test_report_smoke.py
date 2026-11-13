from datetime import date

from xborder.config import settings_for
from xborder.events import EventSet
from xborder.models import Assumptions, ReportBundle
from xborder.report import render_report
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
    assert "永续增长与当前价隐含 IRR" in markdown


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
