"""Stock projection: unmodified TEK replay plus controlled contract violations."""

import json

import pytest
from xborder.export import ExportError, project_envelope

from tests.test_export_common import ROOT, inputs, project_edited


def test_exact_stock_replay():
    expected = json.loads((ROOT / "stock.json").read_bytes())
    got = project_envelope(**inputs())
    assert got == expected
    assert got["producer_version"] == "1.4.0"
    assert got["stock"]["model_version"] == "14b464c7d0060e9f"
    assert got["stock"]["scenarios"]["base"]["buy_price_quote"] == 36.029959557439064
    assert all(len(row) == 14 for row in got["stock"]["scenarios"].values())


def test_version_must_come_from_the_same_run():
    case = inputs()
    case["producer_version"] = "1.5.0"
    with pytest.raises(ExportError, match="版本"):
        project_envelope(**case)


def test_optional_fields_and_raw_only_evidence():
    case = inputs()
    raw = case["raw"]
    raw["quality"] = {"grade": "B"}
    raw["usability"] = {"route": "existing_proxy"}
    del raw["workbench"]["recipe"]["model_version"]
    del raw["target_metrics"]["tsr"]
    raw["target_metrics"].update(price_return=0, dividend_contribution=None)
    got = project_edited(case)
    assert "quality" not in got and "usability" not in got
    stock = got["stock"]
    assert "model_version" not in stock and "tsr" not in stock
    assert stock["price_return"] == 0
    assert stock["dividend_contribution"] is None


@pytest.mark.parametrize("basis", ["statement_proxy", "core_estimate"])
def test_unsupported_basis_is_not_renamed(basis):
    case = inputs()
    case["raw"]["valuation_basis"] = basis
    with pytest.raises(ExportError) as error:
        project_edited(case)
    assert (error.value.status, error.value.error_code) == ("unsupported", "basis_unsupported")
    assert basis in error.value.message


@pytest.mark.parametrize("branch", ["etf", "reit"])
def test_conflicting_product(branch):
    case = inputs()
    case["raw"][branch] = {}
    with pytest.raises(ExportError, match="产品"):
        project_edited(case)


def test_missing_base():
    case = inputs()
    del case["raw"]["valuations"]["base"]
    with pytest.raises(ExportError, match="base"):
        project_edited(case)


@pytest.mark.parametrize("basis", ["unavailable", "growth_unmodelled"])
def test_refusal_requires_evidence_and_empty_scenarios(basis):
    case = inputs()
    raw = case["raw"]
    raw["valuation_basis"] = raw["charts"]["valuation_basis"] = basis
    raw["charts"]["semantics"]["value_kind"] = "unavailable"
    with pytest.raises(ExportError, match="保留情景"):
        project_edited(case)
    raw["valuations"] = {}
    raw["model_failure"] = []
    raw["driver_model"]["reason"] = None
    with pytest.raises(ExportError, match="拒估依据"):
        project_edited(case)
    raw["model_failure"] = ["缺少增长依据，已暂停估价"]
    raw["target"].update(current_price=None, current_price_fin=None,
                         current_price_date=None, fx_current=None)
    got = project_edited(case)
    assert got["price"] is got["quote_as_of"] is got["stock"]["fx_current"] is None
    assert got["stock"]["scenarios"] == {}
    assert got["stock"]["model_failure"] == raw["model_failure"]


def test_fcff_never_populates_shareholder_irr():
    case = inputs()
    base = case["raw"]["valuations"]["base"]
    base["cash_flow_basis"] = "fcff"
    with pytest.raises(ExportError):
        project_edited(case)
    base["current_irr"] = None
    projected = project_edited(case)["stock"]["scenarios"]["base"]
    assert projected["current_irr"] is None
    assert projected["implied_discount_rate"] == base["implied_discount_rate"]


@pytest.mark.parametrize("key", ["warnings", "current_irr", "hurdle_prices_quote", "zone"])
def test_missing_scenario_field(key):
    case = inputs()
    del case["raw"]["valuations"]["high"][key]
    with pytest.raises(ExportError, match=key):
        project_edited(case)


@pytest.mark.parametrize("key,value", [
    ("fx_current", None), ("fx_current", 0), ("fx_current", -1),
    ("price_currency", "CNY"), ("financial_currency", "USD"),
    ("buy_price_quote", 30.625465623823203),
])
def test_currency_and_role_conflicts(key, value):
    case = inputs()
    case["raw"]["valuations"]["base"][key] = value
    with pytest.raises(ExportError):
        project_edited(case)


def test_no_cross_currency_without_conversion():
    case = inputs()
    case["raw"]["target"]["fx_current"] = None
    with pytest.raises(ExportError, match="fx_current"):
        project_edited(case)


def test_fixed_fx_conflict():
    case = inputs()
    case["raw"]["currency_basis"]["cny_per_unit"]["HKD"] = 1
    with pytest.raises(ExportError, match="换算表"):
        project_edited(case)


def test_disclosed_proxy_under_model_preserves_original_warning():
    case = inputs()
    raw = case["raw"]
    raw["quality"] = {"selected_route": "existing_proxy"}
    with pytest.raises(ExportError, match="D02"):
        project_edited(case)
    text = "财务代理：保留原已出价路径，未改专用模型为正常结果。"
    raw["caveats"].append(dict(code="D02", severity="warning", user_text=text,
                               reason="保留已有代理", source="测试政策 v1（假设）",
                               as_of="2026-12-11", affected=["模型标注"]))
    got = project_edited(case)
    assert got["stock"]["valuation_basis"] == "model"
    assert got["caveats"][-1]["user_text"] == text
    assert "quality" not in got


def test_share_sensitivity_suppresses_zone():
    case = inputs()
    base = case["raw"]["valuations"]["base"]
    base["share_sensitivity"] = {"status": "sensitive"}
    with pytest.raises(ExportError, match="区间"):
        project_edited(case)
    base.update(zone="unknown", distance_kind="unknown", distance=None)
    assert project_edited(case)["stock"]["scenarios"]["base"]["zone"] == "unknown"


def test_wrong_currency_column_even_if_role_agrees():
    case = inputs()
    base = case["raw"]["valuations"]["base"]
    base["hurdle_prices_quote"]["0.07"] = base["buy_price_quote"] = base["hurdle_prices"]["0.07"]
    with pytest.raises(ExportError, match="换算"):
        project_edited(case)


def test_overlap_and_decimal_equivalence():
    case = inputs()
    base = case["raw"]["valuations"]["base"]
    quotes = base["hurdle_prices_quote"]
    base["hurdle_prices"]["0.07"] = 85.0
    del quotes["0.07"]
    quotes["0.070"] = base["buy_price_quote"] = 100.0
    with pytest.raises(ExportError, match="区间"):
        project_edited(case)
    base.update(zone="unknown", distance_kind="overlap", distance=None, current_irr=0)
    result = project_edited(case)["stock"]["scenarios"]["base"]
    assert result["hurdle_prices_quote"] == quotes
    assert result["zone"] == "unknown" and result["distance_kind"] == "overlap"
    assert result["distance"] is None and result["current_irr"] == 0
