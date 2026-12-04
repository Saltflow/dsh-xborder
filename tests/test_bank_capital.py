"""Capital ceilings, input refusal and common-share dilution disclosure."""
from copy import deepcopy
from dataclasses import replace

import pytest

from xborder.bank_capital import capital_context, constrain_growth, inputs_from_row, share_receipt
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.industry import bank_panel
from xborder.report import render_report
from xborder.valuation import evaluate
from tests.test_valuation_consistency import _driver_case
from tests.test_workbench import bundle


def case():
    return _driver_case("bank", "financial", True)[:3]


@pytest.mark.parametrize("missing", [None, float("nan"), True])
def test_correct_capital_fields_and_missing_current_cet1_never_carries_old_value(missing):
    h, _, _ = case()
    row = dict(REPORT_DATE="2024-12-31", NOTICE_DATE="2025-03-28", UPDATE_DATE="2025-03-28",
               HXYJBCZL=9.16, FIRST_ADEQUACY_RATIO=11.07)
    class Source:
        def _a_report(self, *args):
            return [row, {**row, "REPORT_DATE": "2025-12-31", "HXYJBCZL": missing}]
    p = bank_panel(Source(), h.company)
    metrics = {m["key"]: m for m in p["metrics"]}
    assert metrics["core_tier1"]["points"][0]["value"] == .0916
    assert metrics["core_tier1"]["field"] == "HXYJBCZL"
    assert metrics["core_tier1"]["latest"] is None
    assert metrics["tier1"]["latest"] == pytest.approx(.1107)
    assert p["capital_inputs"]["cet1"]["value"] is None


@pytest.mark.parametrize("requested,payout,expected", [(.15,.4,.09), (.02,.4,.02), (-.03,.4,-.03), (.15,.8,.03)])
def test_growth_competes_with_payout(requested, payout, expected):
    h, p, _ = case()
    p["tier2"]["capital_inputs"]["rwa_growth"]["value"] = .2
    c = capital_context(h, p)
    result = constrain_growth(c, requested, payout)
    assert result["rwa_exceeds_retention"]
    assert result["effective_growth"] == pytest.approx(expected)


@pytest.mark.parametrize("field,mutation", [
    ("cet1", {"value": None, "status": "missing"}),
    ("cet1", {"value": .16}), ("cet1", {"value": float("nan")}),
    ("cet1", {"origin": {"stale": True}}),
    ("cet1", {"origin": {"refresh_failed": True}}),
    ("cet1", {"notice_date": "未知"}), ("cet1", {"update_date": "2099-01-01"}),
    ("roe", {"as_of": "2024-12-31"}), ("roe", {"value": None}),
    ("rwa_growth", {"origin": {"refresh_failed": True}}),
    ("rwa_growth", {"value": None, "status": "missing", "origin": {"refresh_failed": True}}),
    ("rwa_growth", {"value": None, "status": "missing", "origin": {"stale": True}}),
    ("rwa_growth", {"as_of": "2024-12-31"}),
])
def test_invalid_capital_refuses_without_prices(field, mutation):
    h, p, a = case()
    p["tier2"]["capital_inputs"][field].update(mutation)
    m = build_driver_model(h, p, a, 7)
    assert m["status"] == "unavailable" and not m["scenarios"]
    assert "已暂停估价" in m["reason"]
    assert evaluate(h, a, Settings(), m, industry_panel=p) == {}
    assert m["caveats"][0]["replacement_input"] is None


@pytest.mark.parametrize("missing_rwa,low_cet1", [(True,False), (False,True), (True,True)])
def test_missing_rwa_uses_retention_and_low_cet1_warns_without_zero_cap(missing_rwa, low_cet1):
    h, p, a = case()
    inputs = p["tier2"]["capital_inputs"]
    if missing_rwa:
        inputs["rwa_growth"] = inputs_from_row({})["rwa_growth"]
    if low_cet1:
        inputs["cet1"]["value"] = .08
    model = build_driver_model(h, p, a, 7, overrides={"asset_growth": .15})
    assert model["status"] == "ok"
    expected_status = "approximated" if missing_rwa else "constrained"
    for projection in model["projections"].values():
        assert projection.bridge["capital_constraint"]["status"] == expected_status
        for row in projection.bridge["operating_path"]:
            expected = .15 * (1 - row["payout"])
            if not missing_rwa:
                expected = min(expected, .03)
            assert row["capital_constraint"]["effective_growth"] == pytest.approx(expected)
            assert row["capital_constraint"]["effective_growth"] > 0
    c = model["caveats"][0]
    assert c["status"] == expected_status and "条件估值" in c["user_text"]
    if missing_rwa:
        assert "RWA 未披露，资本约束按内生资本增速近似" in c["user_text"]
        assert c["replacement_input"]["rwa_growth"] is None
    assert "研究假设" in c["policy"]


@pytest.mark.parametrize("requested,roe,payout,rwa,expected", [
    (.02, .15, .4, None, .02), (.15, .15, .4, None, .09),
    (-.03, .15, .4, None, -.03), (.02, -.05, .4, None, -.03),
    (.15, .15, .4, .02, .02), (.15, .15, .4, .2, .09),
    (.01, .15, .4, .02, .01), (.15, .15, .4, -.02, -.02),
])
def test_growth_three_way_minimum_and_missing_is_not_zero(requested, roe, payout, rwa, expected):
    h, p, _ = case()
    inputs = p["tier2"]["capital_inputs"]
    inputs["roe"]["value"] = roe
    if rwa is None:
        inputs["rwa_growth"] = inputs_from_row({})["rwa_growth"]
    else:
        inputs["rwa_growth"]["value"] = rwa
    result = constrain_growth(capital_context(h, p), requested, payout)
    assert result["effective_growth"] == pytest.approx(expected)
    assert result["rwa_growth"] == rwa


def test_completed_conversion_uses_disclosed_denominator_and_pending_is_only_flagged():
    h, p, a = case()
    h.current_shares = 12.0  # completed conversion already in the count
    p["tier2"]["capital_inputs"]["diluted_eps"]["value"] = .8
    c = share_receipt(h, p)
    assert c["status"] == "potential_dilution"
    assert c["replacement_input"] == dict(shares=12., additional_conversion_shares=None)
    m = build_driver_model(h, p, a, 7)
    assert all(y.shares == 12. for v in m["projections"].values() for y in v.years)
    assert "不再重复" in c["user_text"] and "潜在股份不计入基准" in c["user_text"]
    p["tier2"]["capital_inputs"]["diluted_eps"]["value"] = 1.
    assert share_receipt(h,p)["status"] == "conversion_status_unknown"


def receipt_bundle(missing_cet1=False):
    b = bundle("bank", "financial", True)
    p = deepcopy(b.industry)
    p["tier2"]["capital_inputs"]["rwa_growth"] = inputs_from_row({})["rwa_growth"]
    p["tier2"]["capital_inputs"]["diluted_eps"]["value"] = .8
    if missing_cet1:
        p["tier2"]["capital_inputs"]["cet1"]["value"] = None
    model = build_driver_model(b.target, p, b.assumptions, 7)
    return replace(b, industry=p, driver_model=model,
                   valuations=evaluate(b.target,b.assumptions,Settings(),model,industry_panel=p))


@pytest.mark.parametrize("missing", [False, True])
def test_json_report_caveats_and_failed_snapshot_have_no_old_prices(missing):
    b = receipt_bundle(missing)
    data = _bundle_json(b)
    report = render_report(b)
    for c in data["caveats"]:
        if c["code"] in ("B01", "B02"):
            assert c["user_text"] in report
            assert c["source"] and c["as_of"] and c["reason"]
    if not missing:
        assert "RWA 未披露，资本约束按内生资本增速近似" in report
        assert data["driver_model"]["projections"]["base"]["bridge"]["operating_path"][0]["capital_constraint"]["effective_growth"] > 0
    assert bool(data["valuations"]) is not missing
    if missing:
        assert not data["workbench"].get("prices")
