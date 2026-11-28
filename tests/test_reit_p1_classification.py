"""Regression contracts for audit H01/H02/H03; raw bridges are the evidence."""
from copy import deepcopy

import pytest

from tests.test_reit_growth import quarters
from xborder.reit_adjustments import adjustment_items, sourced_classifications
from xborder.reit_assumptions import cash_reference
from xborder.reit_growth import estimate_growth


def test_curated_inference_preserves_chain_without_confirmed_effect():
    detail = {"end": "2025-12-31", "bridge": "其他可能的调整项期初现金余额等1,823,687.40",
              "bridge_source": {"url": "https://pdf.dfcfw.com/pdf/H2_AN202601211818218461_1.pdf"}}
    item, = sourced_classifications("508091", detail, "2026-11-28")
    assert item["classification_basis"] == "system_inferred"
    assert item["classification_status"] == "pending_verification"
    assert item["inferred_category"] == "opening_cash"
    assert item["classification_note"] and item["source"] == detail["bridge_source"]
    assert item["category"] == "unclassified" and item["unclassified_adjustment"]
    assert not item["excludes_ratio"]


@pytest.mark.parametrize("bridge", ["其他调整项：10", "其他可能的调整项期初现金余额等10",
                                      "其他调整项：-10", "未命名调整：10"])
def test_unknown_rows_keep_cash_and_lower_confidence(bridge):
    data, evidence = quarters([1] * 7)
    for detail in evidence["periods"]:
        detail["bridge"] = bridge
    before = deepcopy(evidence)
    trend = estimate_growth(data, evidence)
    assert trend["sample_size"] == 6 and trend["confidence"] == "low"
    assert trend["confidence_downgraded"] and not trend["excluded_ratios"]
    for row in trend["observations"]:
        assert row["adjusted_dpu"] == 1 and row["adjustment"]["opening_cash_removed"] == 0
        assert row["adjustment_coverage"]["classified_rows"] == 0
        assert row["adjustment_coverage"]["total_rows"] == 1
    assert evidence == before


def test_explicit_classification_controls_cash_even_when_bridge_says_opening():
    data, evidence = quarters([1])
    detail = evidence["periods"][0]
    detail.update(bridge="期初现金余额10", adjustment_items=[{"category": "unclassified", "amount": "10"}])
    _, cash, gaps = cash_reference(data, evidence)
    assert cash["adjustments"][0]["adjusted"] == 100 and gaps
    detail["adjustment_items"] = [{"category": "opening_cash", "amount": "7"}]
    assert cash_reference(data, evidence)[1]["adjustments"][0]["adjusted"] == 93


def test_numbered_unknown_rows_never_disappear_or_consume_next_row():
    items = adjustment_items({"bridge": "调增项1.其他调整项：10 2.期初现金余额：5 "
                              "调减项1.未识别费用：-3 本期可供分配金额112 注：期初现金余额999"})
    assert [(i["category"], i["amount"]) for i in items] == [
        ("unclassified", "10"), ("opening_cash", "5"), ("unclassified", "-3")]


def test_unknown_row_without_parseable_amount_remains_a_gap():
    data, evidence = quarters([1] * 7)
    evidence["periods"][2]["bridge"] = "调增项1.未识别调整：待核 本期可供分配金额100"
    trend = estimate_growth(data, evidence)
    assert trend["confidence"] == "low" and trend["sample_size"] == 6
    assert trend["unclassified_adjustments"][0]["amount"] is None


def test_startup_reserve_and_prior_are_also_classification_driven():
    data, evidence = quarters([.66])
    evidence["periods"][0].update(bridge="期初现金余额119 未来合理相关支出预留-52 前期可供分配金额-13",
        adjustment_items=[{"category": "opening_cash", "amount": "119"},
                          {"category": "unclassified", "amount": "-52"},
                          {"category": "unclassified", "amount": "-13"}])
    row = cash_reference(data, evidence)[1]["adjustments"][0]
    assert row["adjusted"] == -53
    assert row["reserve_adjustment"] == row["prior_available"] == 0


def test_real_180603_q2_bridge_does_not_deduct_unknown_2246000():
    # Source table retained in .tmp/reit-classification/180603.json; audit H02.
    data, evidence = quarters([1])
    data.periods[0].available, data.periods[0].shares = "45399929.45", 1000000000
    evidence["periods"][0]["bridge"] = (
        "本期息税折旧及摊销前利润44,847,640.84 -调增项"
        "1.未来合理相关支出预留，包括重大资本性支出35,236,336.54 -"
        "2.其他可能的调整项，如基础设施基金发行份额募集的资金、"
        "处置基础设施项目资产取得的现金、金融资产相关调整、期初现金余额等2,246,000.00 -"
        "调减项1.当期购买基础设施项目等资本性支出-589,900.15 -"
        "2.支付利息及所得税费用-22,243,327.43 -3.应收和应付项目的变动-14,096,820.35 -"
        "本期可供分配金额45,399,929.45 -")
    trend = estimate_growth(data, evidence)
    row = trend["observations"][0]
    assert row["adjusted_dpu"] == pytest.approx(.04539992945)
    assert row["adjustment"]["adjusted"] == 45399929.45
    assert row["adjustment_coverage"] == {"total_rows": 5, "classified_rows": 2,
                                          "unclassified_rows": 3, "ratio": .4}
    assert sum(float(i["amount"]) for i in row["adjustment_items"]) + 44847640.84 == pytest.approx(45399929.45)


def test_page_headers_are_not_money_or_unknown_rows():
    items = adjustment_items({"bridge": "调增项某基金2026年第3季度报告7 1.期初现金余额10 "
        "调减项1.偿还借款支付的本金--某基金2026年第3季度报告第8页共22页2.营运资金变动-2"})
    assert [(i["category"], i["amount"]) for i in items] == [("opening_cash", "10"), ("working_capital", "-2")]


def test_empty_classification_does_not_hide_bridge_and_report_shows_coverage():
    from xborder.reit_workbench import build, calculate
    from xborder.reit_report import render_reit_report
    data, evidence = quarters([1] * 7)
    evidence["periods"][2].update(bridge="其他调整项：10", adjustment_items=[])
    result = build(data, evidence)
    assert result["growth_estimate"]["confidence"] == "low"
    assert calculate(result["workbench"]["recipe"]) == result
    report = render_reit_report(result)
    assert "调整行识别覆盖率" in report and "| 0 / 1 | 0.00% |" in report
