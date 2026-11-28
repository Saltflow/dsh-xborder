"""Synthetic quarterly DPU evidence; no real-fund growth constants."""
import calendar
from copy import deepcopy
from dataclasses import replace
from statistics import median

import pytest

from tests.test_reit_valuation import sample, SOURCE
from xborder.reit_data import MIN_TREND_RATIOS, MEDIUM_TREND_RATIOS
from xborder.reit_growth import estimate_growth
from xborder.reit_valuation import compute_reit
from xborder.reit_workbench import build, calculate
from xborder.reit_report import render_reit_report


def quarters(values):
    data, _ = sample()
    prototype = data.periods[0]
    periods = []
    for offset, value in enumerate(values):
        year, quarter = divmod(2024 * 4 + offset, 4)
        first, last = quarter * 3 + 1, quarter * 3 + 3
        end = f"{year}-{last:02d}-{calendar.monthrange(year, last)[1]}"
        periods.append(replace(prototype, start=f"{year}-{first:02d}-01", end=end,
                               disclosed=end, available=str(value * prototype.shares)))
    data.periods = periods
    evidence = {"periods": [{"start": p.start, "end": p.end, "bridge": "期初现金余额0",
                            "source": SOURCE, "bridge_source": SOURCE} for p in periods],
                "project_weights": [], "asset_appraisal": None}
    return data, evidence


@pytest.mark.parametrize("count", [0, 1, 3])
def test_insufficient_ratios_never_manufacture_growth(count):
    data, evidence = quarters([1] * count)
    result = estimate_growth(data, evidence)
    assert result["growth_value"] is None
    assert result["sample_size"] == max(count - 1, 0)
    assert result["status"] == "insufficient" and "样本不足" in result["reason"]


def test_exact_formula_changes_with_disclosed_cash_not_code_or_quote():
    data, evidence = quarters([1, 1.1, .9, 1.2])
    before = deepcopy((data.to_dict(), evidence))
    result = estimate_growth(data, evidence)
    assert result["growth_value"] == pytest.approx(1.1 ** 4 - 1)
    assert result["geometric_annualized"] == pytest.approx(1.2 ** (4 / 3) - 1)
    assert result["annualized_difference"] == pytest.approx(result["growth_value"] - result["geometric_annualized"])
    assert result["sample_size"] == MIN_TREND_RATIOS and result["confidence"] == "low"
    assert result["dispersion"]["min"] == pytest.approx(.9 / 1.1 - 1)
    assert result["dispersion"]["max"] == pytest.approx(1.2 / .9 - 1)
    data.fund.code, data.fund.quote["price"] = "different", "300"
    assert estimate_growth(data, evidence) == result
    data.periods[1].available = "120"
    assert estimate_growth(data, evidence)["growth_value"] == pytest.approx(1.2 ** 4 - 1)
    assert before[1] == evidence


def test_more_samples_reach_medium_without_assumed_growth():
    data, evidence = quarters([1 + i / 100 for i in range(MEDIUM_TREND_RATIOS + 1)])
    result = estimate_growth(data, evidence)
    assert result["sample_size"] == MEDIUM_TREND_RATIOS and result["confidence"] == "medium"
    ratios = [(1 + i / 100) / (1 + (i - 1) / 100) - 1 for i in range(1, MEDIUM_TREND_RATIOS + 1)]
    assert result["growth_value"] == pytest.approx((1 + median(ratios)) ** 4 - 1)
    assert result["geometric_annualized"] == pytest.approx((1 + MEDIUM_TREND_RATIOS / 100) ** (4 / MEDIUM_TREND_RATIOS) - 1)


def test_only_post_expansion_comparable_quarters_count():
    data, evidence = quarters([1, 2, 3, 4, 5, 6, 7])
    data.breakpoints = [{"kind": "asset_consolidation", "date": "2025-01-01"}]
    result = estimate_growth(data, evidence)
    assert result["sample_size"] == 2 and result["growth_value"] is None
    assert result["period_start"] == "2025-01-01"
    assert any("断点" in r["reason"] for r in result["excluded_ratios"])


@pytest.mark.parametrize("fault", ["negative", "zero", "missing_bridge", "scope", "shares", "missing_quarter"])
def test_invalid_quarter_excludes_both_edges_without_joining_across_it(fault):
    data, evidence = quarters([1] * 8)
    if fault in ("negative", "zero"):
        data.periods[2].available = "-1" if fault == "negative" else "0"
    elif fault == "missing_bridge":
        evidence["periods"][2]["bridge"] = None
    elif fault == "scope":
        data.periods[2].asset_scope = "unverified"
    elif fault == "shares":
        data.periods[2].shares = 200
    else:
        del data.periods[2]
    result = estimate_growth(data, evidence)
    assert result["sample_size"] == 5
    assert result["growth_value"] == 0
    assert result["excluded_ratios"] and all(r["reason"] for r in result["excluded_ratios"])


def test_opening_cash_removed_before_growth_calculation():
    data, evidence = quarters([1, 1, 1, 3])
    evidence["periods"][-1]["bridge"] = "期初现金余额200"
    result = estimate_growth(data, evidence)
    assert result["growth_value"] is None and result["sample_size"] == 2
    assert result["observations"][-1]["adjustment"]["opening_cash_removed"] == 200
    assert result["observations"][-1]["adjusted_dpu"] == 1
    assert result["ratios"][-1]["structural"] and not result["ratios"][-1]["usable"]


def test_default_zero_flag_switch_and_snapshot_recompute():
    data, evidence = quarters([1, 1.01, 1.02, 1.03, 1.04])
    base = build(data, evidence)
    chosen = build(data, evidence, {"growth_from_quarters": True})
    assert base["assumptions"]["growth"] == 0
    assert chosen["assumptions"]["growth"] == base["growth_estimate"]["growth_value"]
    assert chosen["lifecycle"]["irr"] > base["lifecycle"]["irr"]
    assert chosen["growth_estimate"]["scenarios"] == base["growth_estimate"]["scenarios"]
    assert calculate(chosen["workbench"]["recipe"]) == chosen
    report = render_reit_report(base)
    assert "零增长" in report and "季报趋势" in report and "有效环比 4 个" in report
    data.periods = data.periods[-2:]
    insufficient = compute_reit(data, evidence, {"growth_from_quarters": True})
    assert insufficient["assumptions"]["growth"] == 0
    assert not insufficient["growth_estimate"]["baseline_selection"]["applied"]
    with pytest.raises(ValueError, match="conflicts"):
        compute_reit(data, evidence, {"growth_from_quarters": True, "growth": .1})


@pytest.mark.parametrize("count,has_value,baseline,confidence", [(2, False, False, "low"),
    (3, True, False, "low"), (4, True, True, "low"), (6, True, True, "medium")])
def test_display_baseline_and_confidence_are_separate_gates(count, has_value, baseline, confidence):
    data, evidence = quarters([1 + i / 100 for i in range(count + 1)])
    result = build(data, evidence, {"growth_from_quarters": True})
    trend = result["growth_estimate"]
    assert (trend["growth_value"] is not None) == has_value
    assert trend["usable_for_baseline"] == baseline
    assert trend["baseline_selection"]["applied"] == baseline
    assert trend["confidence"] == confidence
    if not baseline:
        assert result["assumptions"]["growth"] == 0
    if count == 3:
        assert trend["scenarios"]["quarterly_trend"]["lifecycle"]["irr"] is not None
        assert "仅展示" in render_reit_report(result)


@pytest.mark.parametrize("position", [0, 2, 4])
def test_cash_adjustment_marks_either_side_structural_without_deleting_data(position):
    data, evidence = quarters([1] * 5)
    data.periods[position].available = "110"
    evidence["periods"][position]["bridge"] = "期初现金余额10"
    result = estimate_growth(data, evidence)
    touching = [r for r in result["ratios"] if data.periods[position].end in (r["from"], r["to"])]
    assert all(r["structural"] and not r["usable"] and "期初现金" in r["reason"] for r in touching)
    assert result["sample_size"] == 4 - len(touching)
    assert len(result["observations"]) == 5
    assert result["observations"][position]["adjusted_dpu"] == 1


def test_accounting_change_and_share_scope_changes_are_structural():
    from xborder.reit_evidence import accounting_change
    assert accounting_change("本报告期会计政策发生变更", SOURCE)
    assert accounting_change("本报告期会计政策未发生变更", SOURCE) is None
    data, evidence = quarters([1] * 7)
    evidence["periods"][2]["accounting_change"] = {"reason": "fixture change", "source": SOURCE}
    result = estimate_growth(data, evidence)
    assert result["sample_size"] == 4
    assert all(r["structural"] for r in result["excluded_ratios"])
    data.periods[4].shares = 200
    data.periods[4].asset_scope = "mixed"
    result = estimate_growth(data, evidence)
    assert result["sample_size"] == 2
    assert any("份额或资产范围" in r["reason"] for r in result["excluded_ratios"])


@pytest.mark.parametrize("quarter_rate", [.1, -.1])
def test_outlier_remains_visible_but_cannot_silently_become_baseline(quarter_rate):
    data, evidence = quarters([(1 + quarter_rate) ** i for i in range(5)])
    result = build(data, evidence, {"growth_from_quarters": True})
    trend = result["growth_estimate"]
    assert trend["status"] == "outlier" and trend["outlier"]
    assert trend["median_annualized"] == pytest.approx((1 + quarter_rate) ** 4 - 1)
    assert not trend["usable_for_baseline"] and not trend["baseline_selection"]["applied"]
    assert result["assumptions"]["growth"] == 0
    assert trend["scenarios"]["quarterly_trend"]["lifecycle"]["irr"] is not None
    assert "**OUTLIER" in render_reit_report(result)


@pytest.mark.parametrize("version", ["reit-workbench-1", "reit-workbench-2", "reit-workbench-3"])
def test_old_reit_formula_version_is_not_silently_reinterpreted(version):
    result = build(*quarters([1] * 5))
    recipe = result["workbench"]["recipe"]
    recipe["model_version"] = version
    with pytest.raises(ValueError, match="version"):
        calculate(recipe)


def test_negative_combined_adjustment_not_removed_as_opening_cash_does_not_remove_extra_pair():
    data, evidence = quarters([1] * 4)
    evidence["periods"][0]["bridge"] = "期初现金余额10"
    evidence["periods"][1]["bridge"] = "其他可能的调整项金融资产相关调整、期初现金余额等-0.1"
    trend = estimate_growth(data, evidence)
    assert trend["observations"][1]["adjustment"]["opening_cash_removed"] == 0
    assert trend["sample_size"] == 2 and trend["median_annualized"] is None
    assert [r["structural"] for r in trend["ratios"]] == [True, False, False]
