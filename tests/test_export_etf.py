"""ETF export contract against the unmodified TEK snapshot and in-memory mutations."""

import json

import pytest
from xborder.export import ExportError, project_envelope

from tests.test_export_common import ROOT, inputs, project_edited


@pytest.fixture
def case():
    return inputs("etf")


def reject(case):
    with pytest.raises(ExportError) as exc:
        project_edited(case)
    assert (exc.value.status, exc.value.error_code) == ("error", "validation_error")


def test_exact_etf_replay(case):
    got = project_envelope(**case)
    assert got == json.loads((ROOT / "etf.json").read_bytes())
    assert got["producer_version"] == "1.4.0"
    assert got["etf"]["index"]["index_code"] == "000015"
    assert got["etf"]["index"]["total_return_cagr"] == 0.06318235049272047
    assert got["etf"]["scenarios"]["base"]["buy_price_quote"] == 3.2723034345841215
    assert len(got["artifacts"]["markdown"]["sections"]) == 6
    assert not {"financial_currency", "fx_current", "profile", "value_kind"} & got["etf"].keys()
    assert case["raw"] == json.loads(case["raw_bytes"])


def test_index_date_is_independent_and_optional_values_survive(case):
    metrics = case["raw"]["etf_metrics"]
    metrics.update(as_of="2026-12-09", index_name="", roe=-0.02, pb=0, dividend_yield=None)
    del metrics["total_return_cagr"]
    got = project_edited(case)
    index = got["etf"]["index"]
    assert got["quote_as_of"] == "2026-12-11" and index["as_of"] == "2026-12-09"
    assert index["index_name"] is None and index["dividend_yield"] is None
    assert index["roe"] == -0.02 and index["pb"] == 0
    assert "total_return_cagr" not in index


@pytest.mark.parametrize("scenario", ["low", "base", "high"])
@pytest.mark.parametrize("key,value", [
    ("current_irr", 0), ("implied_discount_rate", 0.07),
    ("cash_flow_basis", "fcfe"), ("terminal_mode", "equity_reinvestment"),
])
def test_fund_scenario_constraints(case, scenario, key, value):
    case["raw"]["valuations"][scenario][key] = value
    reject(case)


@pytest.mark.parametrize("scenario", ["low", "high"])
@pytest.mark.parametrize("change", [
    {"zone": "hold", "distance_kind": "drop", "distance": 0.1},
    {"distance": 0}, {"distance_kind": "overlap"},
])
def test_non_base_is_never_classified(case, scenario, change):
    case["raw"]["valuations"][scenario].update(change)
    reject(case)


@pytest.mark.parametrize("field,value", [
    ("index_code", "15"), ("index_code", 15), ("index_code", "000000"),
    ("index_code", None), ("as_of", "2026-02-30"), ("as_of", None),
    ("years", [2020.0]), ("years", [2020, 2020]), ("pe", -1), ("pb", -0.1),
    ("roe", True), ("payout", "41.45%"), ("dividend_yield", "0.04"),
])
def test_invalid_index(case, field, value):
    case["raw"]["etf_metrics"][field] = value
    reject(case)


@pytest.mark.parametrize("key", ["index_code", "as_of", "source"])
def test_missing_index_field_is_not_substituted(case, key):
    del case["raw"]["etf_metrics"][key]
    reject(case)


@pytest.mark.parametrize("key", ["eps_growth", "terminal_growth"])
def test_missing_growth_is_not_inferred_from_valuation(case, key):
    del case["raw"]["etf_metrics"]["scenarios"]["base"][key]
    reject(case)


def test_missing_quote_day_is_not_filled_from_index(case):
    case["raw"]["target"]["current_price_date"] = None
    reject(case)


def test_missing_base(case):
    del case["raw"]["valuations"]["base"]
    reject(case)


@pytest.mark.parametrize("metrics", [{}, {"error": "指数获取失败"}, None])
def test_scenarios_need_index_evidence(case, metrics):
    case["raw"]["etf_metrics"] = metrics
    reject(case)


def test_hurdle_mapping_uses_decimal_keys(case):
    prices = case["raw"]["valuations"]["base"]["hurdle_prices_quote"]
    prices["7e-2"] = prices.pop("0.07")
    assert project_edited(case)["etf"]["scenarios"]["base"]["hurdle_prices_quote"] == prices
    prices["0.070"] = prices["7e-2"]
    reject(case)


def test_wrong_hurdle_role(case):
    case["raw"]["valuations"]["low"]["buy_price_quote"] = 1.0
    reject(case)


def refused(case):
    raw = case["raw"]
    raw["charts"]["valuation_basis"] = raw["valuation_basis"] = "unavailable"
    raw["charts"]["semantics"]["value_kind"] = "unavailable"
    raw["model_failure"] = ["指数资料不足"]
    raw["valuations"] = {}
    return raw


def test_refusal_with_complete_index(case):
    raw = refused(case)
    raw["etf_metrics"].update(pe=None, payout=None, index_name=None, total_return_cagr=None)
    etf = project_edited(case)["etf"]
    assert etf["scenarios"] == {}
    assert etf["index"]["pe"] is etf["index"]["payout"] is None
    assert etf["index"]["total_return_cagr"] is None
    assert etf["model_failure"] == raw["model_failure"]


def test_error_only_preserves_disclosure(case):
    raw = refused(case)
    raw["etf_metrics"] = {"error": "指数资料不足"}
    raw["caveats"] = [{"code": "E01", "severity": "warning", "user_text": "指数资料不足"}]
    got = project_edited(case)
    assert "index" not in got["etf"] and got["etf"]["scenarios"] == {}
    assert got["caveats"] == raw["caveats"]
    assert got["etf"]["model_failure"] == raw["model_failure"]
    raw["caveats"] = []
    assert project_edited(case)["etf"]["model_failure"] == raw["model_failure"]
    raw["model_failure"] = []
    reject(case)


def test_refusal_cannot_keep_scenarios(case):
    raw = case["raw"]
    raw["charts"]["valuation_basis"] = raw["valuation_basis"] = "unavailable"
    raw["model_failure"] = ["拒估"]
    reject(case)


def test_stock_cannot_claim_etf_basis():
    stock = inputs("stock")
    stock["raw"]["valuation_basis"] = "etf_index"
    stock["raw"]["etf_metrics"] = inputs("etf")["raw"]["etf_metrics"]
    reject(stock)


@pytest.mark.parametrize("section,key,value", [
    ("target", "company", "510880.SZ"), ("target", "exchange", "SZSE"),
    ("target", "price_currency", "HKD"), ("target", "financial_currency", "USD"),
    ("target", "fx_current", 0.85), ("etf_metrics", "fund_code", "159915"),
    ("driver_model", "profile", "coal"), ("industry", "profile", "bank"),
    ("etf_metrics", "financial_currency", "CNY"), ("target_metrics", "tsr", 0.12),
    ("charts", "model", "statement"),
])
def test_inconsistent_identity_currency_or_stock_fields(case, section, key, value):
    case["raw"][section][key] = value
    reject(case)


@pytest.mark.parametrize("key,value", [
    ("instrument_type", "equity"), ("fx_current", 1.0),
    ("financial_currency", "CNY"), ("valuation_basis", "model"),
])
def test_etf_cannot_mix_equity_fields(case, key, value):
    case["raw"][key] = value
    reject(case)
