"""真实 REIT 仅覆盖 partial_output。其他状态均为内存中的受控数据。"""

import json

import pytest
from xborder.export import ExportError, project_envelope

from tests.test_export_common import ROOT, inputs, project_edited


def test_reit_real_replay():
    case = inputs("reit")
    got = project_envelope(**case)
    assert got == json.loads((ROOT / "reit.json").read_bytes())
    assert (got["symbol"], got["producer_version"]) == ("508091", "1.4.0")
    assert got["price"] is None and case["raw"]["quote"]["price"] == "5.0"
    assert got["quote_as_of"] == "2026-11-27T08:11:53+00:00"
    assert len(got["sources"]) == 15
    assert len(got["artifacts"]["markdown"]["sections"]) == 8
    reit = got["reit"]
    assert reit["status"] == "partial_output" and len(reit["gaps"]) == 7
    assert reit["model_version"] == "reit-workbench-8ab7ce973c743821"
    assert reit["reference_per_unit"] == reit["appraisal_per_unit"] == 6.3925
    for name, amount in (("historical_paid", 0.2087), ("annual_available", 0.265118721825),
                         ("forward_12m", 0.23860684964249998)):
        row = reit["income"][name]
        assert row["per_unit"] == amount and row["rate"] is None
    for key in ("lifecycle", "five_year"):
        path = reit[key]
        assert path["status"] == "blocked" and path["reason"]
        assert path["irr"] is None and path["hurdle_prices"] is None


def reject(case):
    with pytest.raises(ExportError) as error:
        project_edited(case)
    assert (error.value.status, error.value.error_code) == ("error", "validation_error")


def controlled_path(horizon, terminal, irr, price):
    return {
        "status": "conditional", "horizon": horizon, "solver_status": "unique", "irr": irr,
        "cash_inflows": [{"kind": terminal, "date": horizon, "amount": 8.0}],
        "hurdle_prices": {
            "0.07": {"price": price, "formula_price": price, "cost_exceeds_value": False},
            "0.09": {"price": None, "formula_price": -0.1, "cost_exceeds_value": True},
        },
    }


@pytest.fixture
def controlled():
    """受控数据，明确区分两条路径及各自的求解和门槛价格。"""
    case = inputs("reit")
    original = case["raw"]
    income = original["income"]
    for row in income.values():
        row["rate"] = row["per_unit"] / 4.0
    case["markdown"] = "## 受控数据\n".encode()
    case["raw"] = {
        "instrument_type": "reit", "schema_version": "reit-valuation-3",
        "code": "180001", "as_of": "2026-12-12", "price": 4.0, "status": "conditional",
        "fund": {"code": "180001", "name": "受控数据", "exchange": "SZSE",
                 "contract_term": "20年", "shares": 1000000, "shares_as_of": "2026-09-30"},
        "quote": {"currency": "CNY", "price": "4.0", "timestamp": "2026-12-12T06:00:00Z"},
        "input_sources": [], "caveats": [], "gaps": ["受控数据"],
        "income": income, "hurdles": original["hurdles"],
        "lifecycle": controlled_path("2040-01-01", "net_liquidation", 0.06, 3.8),
        "five_year": controlled_path("2031-12-12", "fund_units_sale", 0.08, 4.2),
        "assumptions": {"growth": 0.0, "payout": 0.9, "payment_schedule": "quarter_end",
                        "exit_discount_rate": 0.06, "exit_discount_source": "受控数据折现",
                        "sale_allowed_source": "受控数据转让"},
        "residual_sensitivity": {"origin": "missing", "reference_per_unit": None},
    }
    return case


def test_controlled_conditional_paths(controlled):
    got = project_edited(controlled)
    reit = got["reit"]
    assert got["price"] == 4.0 and reit["status"] == "conditional"
    assert "model_version" not in reit and "appraisal_per_unit" not in reit
    assert reit["reference_per_unit"] is None and reit["origin"] == "missing"
    for name, price in (("lifecycle", 3.8), ("five_year", 4.2)):
        path = reit[name]
        assert path["horizon"] == controlled["raw"][name]["horizon"]
        assert path["solver_status"] == "unique" and path["irr"] == controlled["raw"][name]["irr"]
        assert path["hurdle_prices"]["0.07"] == {"price": price, "cost_exceeds_value": False}
        assert path["hurdle_prices"]["0.09"] == {"price": None, "cost_exceeds_value": True}


@pytest.mark.parametrize("solver", ["multiple_roots_possible", "unreliable"])
@pytest.mark.parametrize("name,price", [("lifecycle", 3.8), ("five_year", 4.2)])
def test_solver_does_not_erase_independent_prices(controlled, solver, name, price):
    path = controlled["raw"][name]
    path.update(solver_status=solver, irr=None)
    result = project_edited(controlled)["reit"][name]
    assert result["solver_status"] == solver and result["irr"] is None
    assert result["hurdle_prices"] == {
        "0.07": {"price": price, "cost_exceeds_value": False},
        "0.09": {"price": None, "cost_exceeds_value": True},
    }
    path["irr"] = 0.07
    reject(controlled)


@pytest.mark.parametrize("name", ["lifecycle", "five_year"])
@pytest.mark.parametrize("key,value", [
    ("horizon", None), ("solver_status", None), ("hurdle_prices", {}),
    ("hurdle_prices", None), ("status", "blocked"),
])
def test_conditional_path_requirements(controlled, name, key, value):
    path = controlled["raw"][name]
    path[key] = value
    if value == "blocked":
        path["reason"] = "受控数据阻断"
    reject(controlled)


@pytest.mark.parametrize("key", ["0.070", "0.12"])
def test_duplicate_or_unregistered_rate(controlled, key):
    prices = controlled["raw"]["lifecycle"]["hurdle_prices"]
    prices[key] = prices["0.07"]
    reject(controlled)


def test_formula_price_cannot_supply_missing_price(controlled):
    entry = controlled["raw"]["lifecycle"]["hurdle_prices"]["0.07"]
    del entry["price"]
    reject(controlled)


@pytest.mark.parametrize("price", [-0.1, 0, 2.5])
def test_excess_cost_cannot_publish_formula_or_other_price(controlled, price):
    controlled["raw"]["five_year"]["hurdle_prices"]["0.09"]["price"] = price
    reject(controlled)


@pytest.mark.parametrize("status", ["not_applicable", "blocked"])
def test_five_year_has_no_lifecycle_fallback(controlled, status):
    raw = controlled["raw"]
    if status == "not_applicable":
        raw["lifecycle"] = controlled_path("2029-01-01", "net_liquidation", 0.06, 3.8)
        reason = "受控数据存续期不足五年"
    else:
        del raw["assumptions"]["sale_allowed_source"]
        reason = "受控数据无转让依据"
    raw["five_year"] = dict(status=status, reason=reason, irr=None, hurdle_prices=None)
    result = project_edited(controlled)["reit"]
    assert result["five_year"] == raw["five_year"]
    assert result["lifecycle"]["irr"] == 0.06


@pytest.mark.parametrize("key", ["exit_discount_rate", "exit_discount_source", "sale_allowed_source"])
def test_sale_needs_independent_support(controlled, key):
    controlled["raw"]["assumptions"][key] = None
    reject(controlled)


@pytest.mark.parametrize("name,wrong", [("lifecycle", "fund_units_sale"), ("five_year", "net_liquidation")])
def test_terminal_flows_cannot_be_swapped(controlled, name, wrong):
    controlled["raw"][name]["cash_inflows"][0]["kind"] = wrong
    reject(controlled)


def test_unavailable_requires_refusal_empty_income_and_both_paths_blocked(controlled):
    raw = controlled["raw"]
    reason = "受控数据无完整季度"
    blocked = dict(status="blocked", reason=reason, irr=None, hurdle_prices=None)
    paths = {name: raw[name] for name in ("lifecycle", "five_year")}
    income = raw["income"]
    raw.update(status="unavailable", refusal=reason, income={}, lifecycle=blocked, five_year=blocked)
    for name, path in paths.items():
        raw[name] = path
        reject(controlled)
        raw[name] = blocked
    reit = project_edited(controlled)["reit"]
    assert reit["status"] == "unavailable" and reit["refusal"] == reason and reit["income"] == {}
    raw["income"] = income
    reject(controlled)
    raw["income"] = {}
    del raw["refusal"]
    reject(controlled)


@pytest.mark.parametrize("stamp,accepted", [
    ("2026-12-07T16:00:00Z", True),   # 北京时间 8 日，恰好四天
    ("2026-12-07T15:59:59Z", False),  # 北京时间 7 日，五天
    ("2026-12-12T15:59:59Z", True),
    ("2026-12-12T16:00:00Z", False),  # 北京时间 13 日，未来
    ("2026-12-12T10:00:00", False), (None, False),
])
def test_beijing_quote_calendar(controlled, stamp, accepted):
    controlled["raw"]["quote"]["timestamp"] = stamp
    if accepted:
        got = project_edited(controlled)
        assert got["price"] == 4.0 and got["quote_as_of"] == stamp
    else:
        reject(controlled)


@pytest.mark.parametrize("name", ["historical_paid", "annual_available", "forward_12m"])
def test_rate_requires_valid_price_and_period_amount(controlled, name):
    case = inputs("reit")
    case["raw"]["income"][name]["rate"] = case["raw"]["income"][name]["per_unit"] / 5
    reject(case)
    row = controlled["raw"]["income"][name]
    row["rate"] *= 2
    reject(controlled)
    row.update(status="unavailable", per_unit=None, reason="受控数据缺金额")
    reject(controlled)
    row["rate"] = None
    result = project_edited(controlled)["reit"]["income"][name]
    assert result["reason"] == row["reason"] and result["rate"] is None


def test_null_price_cannot_be_conditional(controlled):
    raw = controlled["raw"]
    raw["price"] = None
    for row in raw["income"].values():
        row["rate"] = None
    reject(controlled)


@pytest.mark.parametrize("key,value", [
    ("instrument_type", "stock"), ("schema_version", 2), ("price", 6.3925),
    ("target", {}), ("code", "508091"),
])
def test_reit_identity_and_quote(controlled, key, value):
    controlled["raw"][key] = value
    reject(controlled)


@pytest.mark.parametrize("key,value", [
    ("exchange", "SSE"), ("exchange", "HKEX"), ("shares", 0), ("shares", True), ("shares", 2.0),
])
def test_reit_fund_fields(controlled, key, value):
    controlled["raw"]["fund"][key] = value
    reject(controlled)


def test_user_residual_does_not_change_official_appraisal():
    case = inputs("reit")
    residual = case["raw"]["residual_sensitivity"]
    residual.update(origin="user_override", reference_per_unit=0)
    got = project_edited(case)
    assert got["price"] is None and got["reit"]["reference_per_unit"] == 0
    assert got["reit"]["appraisal_per_unit"] == 6.3925
    residual["origin"] = "missing"
    reject(case)


@pytest.mark.parametrize("key,value", [
    ("price", 5.0), ("status", "conditional"), ("caveats", []),
])
def test_cannot_resurrect_stale_quote_or_hide_cache_use(key, value):
    case = inputs("reit")
    case["raw"][key] = value
    reject(case)


@pytest.mark.parametrize("name", ["lifecycle", "five_year"])
def test_blocked_path_cannot_report_irr(name):
    case = inputs("reit")
    case["raw"][name]["irr"] = 0.05
    reject(case)
