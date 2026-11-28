"""Nature-based eligibility, independently of cash bridge normalization assumptions."""
from copy import deepcopy

import pytest

from tests.test_reit_growth import quarters
from xborder.reit_adjustments import adjustment_items, classify, sourced_classifications
from xborder.reit_growth import estimate_growth
from xborder.reit_report import render_reit_report
from xborder.reit_workbench import build, calculate


@pytest.mark.parametrize("category,excluded", [("opening_cash", True), ("reserve_release", False),
    ("reserve_build", False), ("maintenance_capex", False), ("working_capital", False),
    ("one_off_disposal", True), ("one_off_subsidy", True), ("one_off_insurance", True),
    ("unclassified", False), ("unrecognized_type", False)])
def test_category_mapping_and_adjacent_pair_policy(category, excluded):
    data, evidence = quarters([1] * 7)
    evidence["periods"][2]["adjustment_items"] = [{"category": category, "amount": "10"}]
    trend = estimate_growth(data, evidence)
    assert trend["sample_size"] == (4 if excluded else 6)
    assert len(trend["excluded_ratios"]) == (2 if excluded else 0)
    assert all(r["structural"] for r in trend["excluded_ratios"])
    assert classify({"category": category, "amount": "0"})["excludes_ratio"] is False


@pytest.mark.parametrize("label,category", [("期初现金余额", "opening_cash"), ("预留释放", "reserve_release"),
    ("预留计提", "reserve_build"), ("维护性资本支出", "maintenance_capex"),
    ("营运资金变动", "working_capital"), ("处置收益", "one_off_disposal"),
    ("补贴回收", "one_off_subsidy"), ("保险赔偿", "one_off_insurance")])
def test_standalone_source_labels(label, category):
    item, = adjustment_items({"bridge": label + "：-12.50"})
    assert item["category"] == category and item["amount"] == "-12.50"


@pytest.mark.parametrize("count,confidence", [(2, "very_low"), (3, "very_low"), (4, "very_low"), (6, "low")])
def test_unclassified_kept_downgrades_once_and_preserves_sample_gates(count, confidence):
    data, evidence = quarters([1] * (count + 1))
    for detail in evidence["periods"]:
        detail["bridge"] = "其他可能的调整项，如金融资产相关调整、期初现金余额等10"
    result = build(data, evidence, {"growth_from_quarters": True})
    trend = result["growth_estimate"]
    assert trend["sample_size"] == count and not trend["excluded_ratios"]
    assert trend["confidence"] == confidence and trend["confidence_downgraded"]
    assert (trend["growth_value"] is not None) == (count >= 3)
    assert trend["usable_for_baseline"] == (count >= 4)
    assert all(r["unclassified_adjustment"] for r in trend["ratios"])
    assert len(trend["unclassified_adjustments"]) == count + 1
    assert all(item["amount"] == "10" for item in trend["unclassified_adjustments"])
    assert "未拆分科目金额" in render_reit_report(result)
    assert calculate(result["workbench"]["recipe"]) == result


def test_aggregate_example_words_do_not_trigger_nonrecurring_categories():
    bridge = "其他可能的调整项，如处置收益、保险赔偿、期初现金余额等1,823.40 预留释放：20"
    items = adjustment_items({"bridge": bridge})
    assert [i["category"] for i in items] == ["unclassified", "reserve_release"]
    assert not any(i["excludes_ratio"] for i in items)
    assert items[0]["amount"] == "1823.40"


def test_user_confirmation_is_source_period_amount_and_time_bound(monkeypatch, tmp_path):
    from xborder import config
    monkeypatch.setattr(config, "MANUAL_DIR", tmp_path)
    (tmp_path / "reit_adjustment_classifications.csv").write_text(
        "code,period_end,amount,category,source_url,known_on,basis,note\n"
        "fixture,2024-03-31,10,opening_cash,fixture://quarter,2024-04-01,user_confirmed,fixture\n", encoding="utf-8")
    detail = {"end": "2024-03-31", "bridge": "其他可能的调整项期初现金余额等10",
              "bridge_source": {"url": "fixture://quarter"}}
    assert sourced_classifications("fixture", detail, "2024-04-01")[0]["excludes_ratio"]
    assert not sourced_classifications("fixture", detail, "2024-03-31")[0]["excludes_ratio"]
    for field, value in (("end", "2024-06-30"), ("bridge", "其他可能的调整项期初现金余额等11"),
                         ("bridge_source", {"url": "fixture://different"})):
        changed = deepcopy(detail)
        changed[field] = value
        assert sourced_classifications("fixture", changed, "2024-04-01")[0]["unclassified_adjustment"]


def test_unknown_adjustments_outside_comparable_interval_do_not_downgrade():
    data, evidence = quarters([1] * 11)
    data.breakpoints = [{"kind": "asset_consolidation", "date": "2025-01-01"}]
    evidence["periods"][0]["bridge"] = "其他可能的调整项期初现金余额等10"
    trend = estimate_growth(data, evidence)
    assert trend["sample_size"] == 6 and trend["confidence"] == "medium"
    assert trend["unclassified_adjustments"] and not trend["confidence_downgraded"]


def test_recurring_table_rows_survive_page_breaks_and_do_not_consume_next_row():
    text = ("1.未来合理相关支出预留，包括重大资本性支出（如固定资产正-2,064.18 -"
            "某基金2026年第3季度报告7常更新、大修等）2.应收和应付项目的变动2,171.09 -注：预留释放99.00")
    items = adjustment_items({"bridge": text})
    assert [(i["category"], i["amount"]) for i in items] == [("reserve_build", "-2064.18"), ("working_capital", "2171.09")]
    assert not any(i["excludes_ratio"] for i in items)
    empty = adjustment_items({"bridge": "1.未来合理相关支出预留--2.应收和应付项目的变动20.00"})
    assert [i["category"] for i in empty] == ["working_capital"]
