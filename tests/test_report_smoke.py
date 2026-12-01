from dataclasses import replace
from datetime import date
from types import SimpleNamespace

from xborder.config import settings_for
from xborder.events import EventSet
from xborder.history import central_price_payload, growth_summary
from xborder.models import Assumptions, ReportBundle
from xborder.report import _data_source_table, _kpi_value, render_report
from xborder.risk import model_failure_conditions, risks_for
from xborder.util import md_table
from xborder.valuation import derive_assumptions, evaluate, sensitivity

from tests.test_valuation import _history
from tests.test_workbench import bundle as driver_bundle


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
    history.company = replace(history.company, subsector="bank")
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
    assert "**行业**：金融 / 银行" in markdown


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


def test_md_table_escapes_pipes_and_newlines():
    table = md_table(["A|B", "C"], [["x|y", "line1\nline2"]])
    assert "A\\|B" in table
    assert "x\\|y" in table
    assert "line1<br>line2" in table
    assert table.count("\n") == 2


def test_report_has_continuous_93_and_uses_actual_history_window():
    research = driver_bundle()
    research.target.years = research.target.years[-5:]
    markdown = render_report(research)
    assert "### 9.1" in markdown and "### 9.2" in markdown
    assert "### 9.3 模型预测路径" in markdown
    assert markdown.index("### 9.2") < markdown.index("### 9.3")
    assert "预测首个可用点" in markdown
    assert "预测首年" not in markdown
    assert "七年" not in markdown
    assert "7年收入CAGR" not in markdown
    assert "历史 7 年 CAGR" not in markdown
    assert "五年" in markdown


def test_five_year_report_recalculates_diagnostics_and_events_without_seven_year_text():
    from xborder.config import settings_for
    from xborder.diagnostics import growth_diagnostics
    from xborder.events import CorporateEvent, EventSet
    from xborder.models import ReportBundle
    from xborder.valuation import derive_assumptions, evaluate

    history = _history("energy")
    history.years = history.years[-5:]
    events = EventSet(history.company.key, [CorporateEvent(
        "rest", "accounting_change", None, restated_years=(2023,))])
    settings = settings_for(history_years=5, forecast_years=3)
    assumptions = derive_assumptions(history, settings, events)
    valuations = evaluate(history, assumptions, settings)
    diagnostics = growth_diagnostics(history, events)
    bundle = ReportBundle(
        target=history, peers=[], assumptions=assumptions, valuations=valuations,
        diagnostics=diagnostics, forecast_years=3, industry={"profile": "statement", "tier2": {}},
        selection_notes=[], data_notes=[], model_failure=[], risks=[], generated_at=date(2026, 11, 16),
    )
    markdown = render_report(bundle)
    assert "五年" in markdown
    assert "七年" not in markdown
    assert "7年P" not in markdown
    assert "7年去极值" not in markdown
    assert "7年CAGR" not in markdown

def test_bank_calibration_labels_actual_metric_sample_and_refuses_missing_provision():
    from copy import deepcopy

    from xborder.drivers import build_driver_model

    research = driver_bundle("bank", "financial", True)
    research.target.years = research.target.years[-5:]
    model = build_driver_model(research.target, research.industry, research.assumptions, 3)
    calibration = model["scenarios"]["base"]["calibration"]
    assert calibration["nim"].startswith("7年")
    panel = deepcopy(research.industry)
    panel["tier2"]["metrics"] = [
        metric for metric in panel["tier2"]["metrics"]
        if metric.get("key") != "provision_ratio"
    ]
    model = build_driver_model(research.target, panel, research.assumptions, 3)
    assert model["status"] == "unavailable" and model["scenarios"] == {}
    assert "缺少拨贷比" in model["reason"] and "未按0估算" in model["reason"]
