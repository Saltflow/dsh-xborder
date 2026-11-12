"""CLI regression: an unavailable driver model must not crash or print a price."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from xborder import cli
from xborder.models import ReportBundle

from tests.test_driver_models import assumptions, company, history


def test_cmd_report_unavailable_driver_stops_without_price(tmp_path, monkeypatch, capsys):
    target = history(company("TEST.SS", "energy", "nuclear"))
    bundle = ReportBundle(
        target=target,
        peers=[],
        assumptions=assumptions(),
        valuations={},
        selection_notes=["synthetic unavailable driver"],
        generated_at=date(2026, 11, 12),
        data_notes=["行业模型不可用：关键行业经营数据不足；已停止估值，未用通用模型替代"],
        risks=[],
        model_failure=["行业模型不可用：关键行业经营数据不足"],
        industry={"profile": "nuclear", "profile_label": "核电"},
        driver_model={"profile": "nuclear", "status": "unavailable", "reason": "关键行业经营数据不足"},
        valuation_basis="unavailable",
    )

    monkeypatch.setattr(cli, "resolve_target", lambda name, settings: (target.company, []))
    monkeypatch.setattr(cli, "build_bundle", lambda *args, **kwargs: bundle)

    out = tmp_path / "unavailable.md"
    args = SimpleNamespace(
        history_years=7,
        forecast_years=7,
        buy_hurdle=0.07,
        sell_hurdle=0.05,
        sensitivity_hurdle=0.09,
        offline=True,
        refresh=False,
        verbose=False,
        out=str(out),
        json=None,
        company="TEST.SS",
        peers=None,
        set=None,
        driver=None,
    )
    code = cli.cmd_report(args)
    captured = capsys.readouterr()

    assert code == 0
    assert "未估值" in captured.out
    assert "已停止估值" in captured.out
    assert "7%_buy" not in captured.out
    assert out.exists()
    assert "未估值" in out.read_text(encoding="utf-8")
