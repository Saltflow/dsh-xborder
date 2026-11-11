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
    assert "终值倍数的经济交叉检验" in markdown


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
