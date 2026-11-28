"""Public research defaults are conditional, never facts or real-data fixtures."""
from copy import deepcopy
from datetime import date

import pytest

from tests.test_reit_valuation import sample, SOURCE
from xborder.reit_valuation import compute_reit
from xborder.reit_math import npv
from xborder.reit_assumptions import cash_reference


def test_defaults_produce_two_returns_and_auditable_assumptions():
    data, evidence = sample()
    result = compute_reit(data, evidence)
    assert result["status"] == "conditional"
    assert result["assumptions"]["exit_discount_rate"] == 0.06
    assert result["assumptions"]["growth"] == 0
    assert all("研究假设" in item["label"] for item in result["assumptions"]["_disclosure"].values())
    assert any("未做项目级拆分" in gap for gap in result["gaps"])
    assert any("未计清算成本" in gap for gap in result["gaps"])
    for name in ("lifecycle", "five_year"):
        path = result[name]
        assert path["status"] == "conditional" and path["solver_status"] == "unique"
        assert path["irr"] is not None and path["cash_summary"]["payments"] > 0
        assert abs(npv(path["cash_flows"], data.as_of, path["irr"])) < 1e-8
        assert set(path["hurdle_prices"]) == {"0.05", "0.07", "0.09"}


def test_contract_base_and_earliest_asset_stress_are_separate():
    data, evidence = sample()
    data.rights.terms = ["土地使用权分别于2034年3月3日、2051年3月30日到期"]
    result = compute_reit(data, evidence)
    assert result["lifecycle"]["horizon"] == "2044-01-01"
    assert result["term_scenarios"]["asset_expiry_stress"]["horizon"] == "2034-03-03"
    assert result["term_scenarios"]["asset_expiry_stress"]["lifecycle"]["irr"] < result["lifecycle"]["irr"]
    assert len(result["assumptions"]["projects"]) == 1
    assert result["assumptions"]["projects"][0]["weight"] == 1
    assert result["residual"]["bridge"]["asset_recovery_per_unit"] == 0


def test_quarterly_payments_and_final_stub_actual_days():
    data, evidence = sample()
    data.rights.terms = ["土地2030年2月15日到期"]
    result = compute_reit(data, evidence)
    rows = result["lifecycle"]["cash_inflows"]
    distributions = [r for r in rows if r["kind"] == "forecast_distribution"]
    assert distributions[0]["date"] == "2026-12-31"
    assert distributions[0]["amount"] == pytest.approx(0.225)
    days = (date(2030, 2, 15) - date(2029, 12, 31)).days
    assert distributions[-1]["amount"] == pytest.approx(0.9 * days / 365)
    assert distributions[-1]["terminal_stub"]
    assert result["five_year"]["status"] == "not_applicable"


def test_sensitivity_changes_one_input_and_never_uses_solved_irr():
    data, evidence = sample()
    result = compute_reit(data, evidence)
    assert result["sensitivity"]["growth"]["-0.02"]["lifecycle"]["irr"] < result["lifecycle"]["irr"]
    assert result["sensitivity"]["growth"]["0.02"]["lifecycle"]["irr"] > result["lifecycle"]["irr"]
    for key in ("0.05", "0.07", "0.08"):
        assert result["sensitivity"]["exit_discount_rate"][key]["lifecycle"]["irr"] == result["lifecycle"]["irr"]
    assert result["sensitivity"]["exit_discount_rate"]["0.05"]["five_year"]["irr"] > result["sensitivity"]["exit_discount_rate"]["0.08"]["five_year"]["irr"]
    altered = deepcopy(data)
    altered.fund.quote["price"] = "6"
    other = compute_reit(altered, evidence)
    assert other["five_year"]["gross_sale_value"] == result["five_year"]["gross_sale_value"]


def test_cash_adjustment_keeps_unadjusted_and_delta():
    data, evidence = sample()
    evidence["periods"][2]["bridge"] = "期初现金余额2.00 未来合理相关支出预留3.00"
    result = compute_reit(data, evidence)
    assert result["cash_basis"]["unadjusted_annual_per_unit"] == 1
    assert result["cash_basis"]["adjusted_annual_per_unit"] == pytest.approx(0.98)
    assert result["cash_basis"]["difference_per_unit"] == pytest.approx(0.02)
    assert result["income"]["annual_available"]["per_unit"] == 1
    assert result["income"]["forward_12m"]["per_unit"] == pytest.approx(0.98 * 0.9)


def test_startup_cash_bridge_is_explicit_low_confidence_proxy():
    data, evidence = sample()
    data.periods = data.periods[-1:]
    data.periods[0].available = "66"
    evidence["periods"][-1]["bridge"] = "期初现金余额119 未来合理相关支出预留-52 前期可供分配金额-13"
    result = compute_reit(data, evidence)
    assert result["cash_basis"]["adjustments"][0]["adjusted"] == 12
    assert result["income"]["annual_available"]["per_unit"] == pytest.approx(0.12 * 365 / 92)
    assert result["status"] == "conditional"
    assert any("维护/费用" in gap for gap in result["gaps"])


def test_expansion_uses_only_post_expansion_shares_and_scope():
    data, evidence = sample()
    data.periods[0].asset_scope = "mixed"
    data.periods[0].available = "99999"
    for p in data.periods[1:]:
        p.asset_scope = "after:2026-01-01"
        p.shares = 200
    result = compute_reit(data, evidence)
    assert result["cash_basis"]["adjusted_annual_per_unit"] == pytest.approx(0.375 * 365 / 273)
    assert result["cash_basis"]["period_start"] == "2026-01-01"
    assert result["status"] == "conditional"


def test_residual_override_is_not_reported_as_verified_right():
    data, evidence = sample()
    result = compute_reit(data, evidence, {"liquidation": {"asset_recovery_per_unit": 0.3}})
    assert result["residual"]["bridge"]["asset_recovery_per_unit"] == 0.3
    assert result["status"] == "conditional"
    assert any("冲突" in gap for gap in result["gaps"])
    assert not result["residual"]["costs_known"]


def test_zero_recovery_and_retained_cash_are_separate():
    data, evidence = sample()
    result = compute_reit(data, evidence, {"payout": 1})
    assert result["residual"]["net_liquidation_per_unit"] == 0
    assert result["residual"]["bridge"]["asset_recovery_per_unit"] == 0
    assert result["status"] == "conditional"


def test_matched_reserve_release_is_not_removed_without_capex():
    data, evidence = sample()
    evidence["periods"][0]["bridge"] = "期初现金余额2 未来合理相关支出预留1500 当期购买不动产项目等资本性支出-1480"
    result = compute_reit(data, evidence)
    assert result["cash_basis"]["adjusted_annual_per_unit"] == pytest.approx(0.98)
    assert result["assumptions"]["recurring_cash"]["per_unit"] == pytest.approx(0.98)


def test_negative_adjusted_cash_never_falls_back_to_unadjusted():
    data, evidence = sample()
    evidence["periods"][0]["bridge"] = "期初现金余额200"
    with pytest.raises(ValueError, match="positive realised cash"):
        compute_reit(data, evidence)


def test_no_quarter_still_refuses_even_with_defaults():
    data, evidence = sample()
    data.periods = []
    result = compute_reit(data, evidence)
    assert result["status"] == "unavailable" and result["income"] == {}
    assert result["lifecycle"]["irr"] is None
    assert all(not v for v in result["sensitivity"].values())


def test_defaults_do_not_mutate_data_or_user_input():
    data, evidence = sample()
    user = {"liquidation": {"asset_recovery_per_unit": 0.3}, "growth": 0.01}
    before = deepcopy((data.to_dict(), evidence, user))
    result = compute_reit(data, evidence, user)
    assert before == (data.to_dict(), evidence, user)
    assert result["assumptions"]["growth"] == 0.01


def test_all_wind_projects_before_contract_use_latest_not_earliest():
    data, evidence = sample()
    data.rights.terms = ["机组设计寿命2040年11月9日、2042年6月16日、2042年9月9日到期；无偿受让"]
    result = compute_reit(data, evidence)
    assert result["lifecycle"]["horizon"] == "2042-09-09"
    assert result["assumptions"]["_disclosure"]["term_rule"]["rule"] == "latest_asset_expiry"
    assert result["term_scenarios"]["asset_expiry_stress"]["horizon"] == "2040-11-09"
    assert result["term_scenarios"]["contract_reference"]["horizon"] == "2044-01-01"
    assert any("项目最晚" in gap for gap in result["gaps"])


def test_sourced_project_weight_keeps_later_project_cash_alive():
    data, evidence = sample()
    data.fund.code, data.fund.founded, data.fund.contract_term = "508091", "2025-09-16", "27年"
    data.rights.projects = ["长沙雨花亭项目", "广州云尚项目"]
    data.rights.terms = ["土地2044年3月3日、2051年3月30日到期"]
    result = compute_reit(data, evidence)
    projects = result["assumptions"]["projects"]
    assert len(projects) == 2
    assert projects[1]["weight"] == pytest.approx(44220.81 / (43214.10 + 44220.81))
    assert projects[1]["source"]["page"] == "2" and projects[1]["source"]["sha256"]
    assert result["lifecycle"]["horizon"] == "2051-03-30"
    assert result["term_scenarios"]["contract_reference"]["horizon"] == "2052-09-16"
    assert result["term_scenarios"]["asset_expiry_stress"]["horizon"] == "2044-03-03"
    alive = next(r for r in result["lifecycle"]["cash_inflows"] if r["date"] == "2045-03-31")
    assert alive["amount"] == pytest.approx(0.25 * 0.9 * projects[1]["weight"])
    assert result["assumptions"]["_disclosure"]["term_rule"]["rule"] == "project_weighted"
    contract = compute_reit(data, evidence, {"term_basis": "contract"})
    assert contract["lifecycle"]["horizon"] == "2052-09-16"
    assert contract["lifecycle"]["irr"] > result["lifecycle"]["irr"]


def test_stale_project_weights_rejected_after_expansion():
    from xborder.reit_assumptions import project_weight_evidence
    data, _ = sample()
    data.fund.code = "508091"
    data.rights.projects = ["长沙雨花亭项目", "广州云尚项目"]
    assert project_weight_evidence(data)
    data.breakpoints = [{"kind": "asset_consolidation", "date": "2026-07-01"}]
    assert project_weight_evidence(data) == []


def test_stress_zero_asset_recovery_preserves_cash_and_no_mutation():
    data, evidence = sample()
    data.rights.terms = ["土地2034年3月3日、2051年3月30日到期"]
    user = {"liquidation": {"asset_recovery_per_unit": 0.5}}
    before = deepcopy((data.to_dict(), evidence, user))
    result = compute_reit(data, evidence, user)
    stress = result["term_scenarios"]["asset_expiry_stress"]
    assert stress["assumptions"]["liquidation"]["asset_recovery_per_unit"] == 0
    assert result["assumptions"]["liquidation"]["asset_recovery_per_unit"] == 0.5
    assert stress["lifecycle"]["cash_summary"]["exit_per_unit"] > 0
    assert before == (data.to_dict(), evidence, user)


def test_no_asset_date_stress_is_explicitly_not_independent():
    data, evidence = sample()
    result = compute_reit(data, evidence)
    stress = result["term_scenarios"]["asset_expiry_stress"]
    assert stress["lifecycle"]["irr"] == result["lifecycle"]["irr"]
    assert "不是独立" in stress["reason"]
    data.periods = []
    refused = compute_reit(data, evidence)
    assert refused["status"] == "unavailable"
    assert refused["term_scenarios"]["asset_expiry_stress"]["lifecycle"]["irr"] is None


def test_term_comparison_handles_unaffordable_buy_fixed_cost():
    data, evidence = sample()
    result = compute_reit(data, evidence, {"buy_fixed_fee": 1000})
    assert result["term_scenarios"]["asset_expiry_stress"]["delta_from_base"]["lifecycle"]["hurdle_prices"]["0.07"] is None
