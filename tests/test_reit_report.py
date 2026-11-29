"""Synthetic REIT report/snapshot fixtures, separate from real-data acceptance."""
import json
from copy import deepcopy
from datetime import date

import pytest

from tests.test_reit_valuation import sample
from tests.test_reit_data import company
from xborder import cli
from xborder.reit_workbench import build
from xborder.reit_report import render_reit_report
from xborder.workbench import calculate


def fixture():
    data, evidence = sample()
    evidence["asset_appraisal"] = {"per_unit": 5, "source_url": "fixture://appraisal",
                                  "observed": "2025-12-31", "asset_value": 500, "shares": 100}
    evidence["project_weights"] = []
    return data, evidence


def test_manual_quarterly_growth_provenance_preserves_automatic_gate_and_prices():
    from tests.test_reit_growth import quarters
    from xborder.reit_report import attach_growth_provenance

    data, evidence = quarters([1, 1.02, 1.04, 1.06])
    baseline = build(data, evidence, {"growth_from_quarters": True})
    trend = baseline["growth_estimate"]
    assert trend["sample_size"] == 3 and not trend["usable_for_baseline"]
    assert baseline["assumptions"]["growth"] == 0
    manual = build(data, evidence, {"growth": trend["growth_value"]})
    request = {**manual["workbench"]["recipe"], "growth_source": "quarterly_trend_manual", "growth_sample_size": 3}
    output = attach_growth_provenance(manual, request)
    assert "growth_source" not in manual  # attribution does not mutate computed inputs/results
    assert output["lifecycle"] == manual["lifecycle"]
    assert output["lifecycle"]["hurdle_prices"]["0.07"]["price"] > baseline["lifecycle"]["hurdle_prices"]["0.07"]["price"]
    assert output["growth_sample_size"] == 3
    replay = attach_growth_provenance(calculate(output["workbench"]["recipe"]), output["workbench"]["recipe"])
    assert replay == output
    report = render_reit_report(output)
    assert "现金增长率" in report and "季报趋势（用户手动采用，3 个环比）" in report
    assert "仅作实验假设" in report
    assert "来源：默认" in render_reit_report(build(data, evidence))
    assert "来源：用户" in render_reit_report(manual)
    data, evidence = quarters([1, 1.02, 1.04, 1.06, 1.08])
    automatic = build(data, evidence, {"growth_from_quarters": True})
    assert "季报趋势（自动采用，4 个环比）" in render_reit_report(automatic)


@pytest.mark.parametrize("change", [{"growth_sample_size": 4}, {"growth_sample_size": True},
                                    {"growth_source": "fake"}, {"assumptions": {"growth": .5}}])
def test_manual_growth_source_rejects_stale_or_forged_attribution(change):
    from tests.test_reit_growth import quarters
    from xborder.reit_report import attach_growth_provenance

    data, evidence = quarters([1, 1.02, 1.04, 1.06])
    baseline = build(data, evidence)
    manual = build(data, evidence, {"growth": baseline["growth_estimate"]["growth_value"]})
    request = {**manual["workbench"]["recipe"], "growth_source": "quarterly_trend_manual", "growth_sample_size": 3}
    with pytest.raises(ValueError, match="来源"):
        attach_growth_provenance(manual, {**request, **change})


def test_report_cli_markdown_prices_match_its_json_result(monkeypatch):
    """Both output formats must use the same result, including a custom buy hurdle."""
    from pathlib import Path
    from xborder import reit_workbench

    data, evidence = fixture()
    captured = {}
    monkeypatch.setattr(cli, "resolve_target", lambda *args: (company(), []))
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(Path, "write_text", lambda path, content, **kwargs: captured.update({path.suffix: content}))
    for buy in (.07, .08):
        result = build(data, evidence, {"buy_hurdle": buy})
        before = json.dumps(result, sort_keys=True)
        monkeypatch.setattr(reit_workbench, "load", lambda *args: result)
        assert cli.main(["report", "508999", "--offline", "--buy-hurdle", str(buy),
                         "--out", ".tmp/parity.md", "--json", ".tmp/parity.json"]) == 0
        payload = json.loads(captured[".json"])
        row = next(line for line in captured[".md"].splitlines() if line.startswith("| 基准生命周期 |"))
        cells = [cell.strip() for cell in row.split("|")]
        for index, rate in enumerate(payload["hurdles"]["grid"]):
            assert cells[4 + index] == f"{payload['lifecycle']['hurdle_prices'][str(rate)]['price']:.4f}"
        assert payload["hurdles"]["buy"] == buy
        assert json.dumps(result, sort_keys=True) == before


def test_terminal_recovery_uses_actual_days_and_keeps_five_year_fixed():
    data, evidence = fixture()
    result = build(data, evidence, {"buy_fee": .01, "buy_fixed_fee": .02})
    tiers = result["residual_sensitivity"]["scenarios"]
    assert result["residual_sensitivity"]["status"] == "assumption"
    assert result["residual"]["bridge"]["asset_recovery_per_unit"] == 0
    years = (date.fromisoformat(result["lifecycle"]["horizon"]) - date.fromisoformat(data.as_of)).days / 365
    for key, fraction in (("100", 1), ("50", .5), ("0", 0)):
        tier = tiers[key]
        assert tier["five_year"] == result["five_year"]
        for h in ("0.05", "0.07", "0.09"):
            base = result["lifecycle"]["hurdle_prices"][h]["price"]
            expected = base + 5 * fraction / (1 + float(h)) ** years / 1.01
            assert tier["lifecycle"]["hurdle_prices"][h]["price"] == pytest.approx(expected)
        assert tier["lifecycle"]["cash_inflows"][-1]["date"] == result["lifecycle"]["horizon"]
    assert tiers["100"]["lifecycle"]["irr"] > tiers["50"]["lifecycle"]["irr"] > tiers["0"]["lifecycle"]["irr"]


def test_early_expiry_changes_actual_liquidation_return():
    data, evidence = fixture()
    data.fund.contract_term = "5年"
    tiers = build(data, evidence)["residual_sensitivity"]["scenarios"]
    assert tiers["100"]["five_year"]["irr"] == tiers["100"]["lifecycle"]["irr"]
    assert tiers["100"]["five_year"]["irr"] > tiers["0"]["five_year"]["irr"]
    assert "提前清算" in tiers["100"]["five_year_note"]


def test_missing_appraisal_user_fallback_and_invalid_values():
    data, evidence = fixture()
    evidence["asset_appraisal"] = None
    result = build(data, evidence)
    assert result["residual_sensitivity"]["scenarios"]["100"]["lifecycle"] is None
    assert result["residual_sensitivity"]["scenarios"]["0"]["lifecycle"]["irr"] is not None
    supplied = build(data, evidence, {"residual_per_unit": 3})
    assert supplied["residual_sensitivity"]["origin"] == "user_override"
    assert "未取得官方评估值" in supplied["residual_sensitivity"]["note"]
    assert supplied["lifecycle"] == result["lifecycle"]
    for invalid in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            build(data, evidence, {"residual_per_unit": invalid})


def test_no_quarter_report_has_only_identity_rights_and_reason():
    data, evidence = fixture()
    data.periods = []
    result = build(data, evidence)
    markdown = render_reit_report(result)
    assert "拒绝估值" in markdown and "身份与募集资料来源" in markdown
    assert "## 三口径" not in markdown and "IRR" not in markdown
    assert all(item["lifecycle"] is None for item in result["residual_sensitivity"]["scenarios"].values())


def test_report_sections_preserve_periods_sources_and_omit_corporate_terms():
    data, evidence = fixture()
    result = build(data, evidence)
    markdown = render_reit_report(result)
    for text in ("conditional", "三口径分派率", "期限三档", "residual_sensitivity", "现金流摘要", "假设与缺口", "免责声明", "fixture://appraisal", "未计清算成本"):
        assert text in markdown
    for text in ("归母净利润", "目标价", "| PE |"):
        assert text not in markdown
    assert "2026-09-30" in markdown and "不足12个月" in markdown


def test_snapshot_replay_freezes_sources_and_expansion(monkeypatch):
    data, evidence = fixture()
    data.breakpoints = [{"kind": "asset_consolidation", "date": "2026-01-01"}]
    data.periods[0].asset_scope = "mixed"
    for period in data.periods[1:]:
        period.asset_scope, period.shares = "after:2026-01-01", 200
    result = build(data, evidence)
    from xborder import reit_residual, reit_assumptions
    monkeypatch.setattr(reit_residual, "appraisal_evidence", lambda *a: pytest.fail("manual read"))
    monkeypatch.setattr(reit_assumptions, "project_weight_evidence", lambda *a: pytest.fail("manual read"))
    recipe = json.loads(json.dumps(result["workbench"]["recipe"]))
    replay = calculate(recipe)
    assert replay == result
    assert replay["cash_basis"]["period_start"] == "2026-01-01"
    changed = deepcopy(recipe)
    changed["assumptions"]["residual_per_unit"] = 9
    revised = calculate(changed)
    assert revised["lifecycle"] == result["lifecycle"]
    assert revised["residual_sensitivity"] != result["residual_sensitivity"]
    recipe["snapshot"]["data"]["reit_data"]["fund"]["shares"] += 1
    with pytest.raises(ValueError, match="integrity"):
        calculate(recipe)
    recipe["model_version"] = "unknown"
    with pytest.raises(ValueError, match="version"):
        calculate(recipe)


def test_appraisal_invalidated_after_asset_expansion():
    from xborder.reit_residual import appraisal_evidence
    data, _ = sample()
    data.fund.code = "508077"
    data.breakpoints = [{"kind": "asset_consolidation", "date": "2026-01-01"}]
    assert appraisal_evidence(data) is None


def test_report_cli_routes_before_corporate_pipeline_and_recalculates(monkeypatch, tmp_path):
    from xborder import reit_workbench
    data, evidence = fixture()
    seen = []
    def load(args, resolved=None):
        seen.append((args.residual_per_unit, resolved))
        return build(data, evidence, {"residual_per_unit": args.residual_per_unit})
    monkeypatch.setattr(cli, "resolve_target", lambda *a: (company(), []))
    monkeypatch.setattr(cli, "build_bundle", lambda *a, **kw: pytest.fail("corporate pipeline"))
    monkeypatch.setattr(reit_workbench, "load", load)
    md, js = tmp_path / "report.md", tmp_path / "report.json"
    assert cli.main(["report", "508999", "--offline", "--residual-per-unit", "4", "--out", str(md), "--json", str(js)]) == 0
    original = json.loads(js.read_text(encoding="utf-8"))
    assert seen[0][0] == 4 and "REIT" in md.read_text(encoding="utf-8")
    request = tmp_path / "recipe.json"
    request.write_text(json.dumps(original["workbench"]["recipe"]), encoding="utf-8")
    assert cli.main(["recalculate", "--input", str(request), "--out", str(md), "--json", str(js)]) == 0
    assert json.loads(js.read_text(encoding="utf-8")) == original
