from copy import deepcopy

import pytest

from tests.test_tech_cycle import fixture
from xborder.tech_output import apply_growth_guard


@pytest.mark.parametrize("assumed,implied,blocked", [
    (1., 0., False), (1., 5., False), (1.000000001, 1., True),
    (.2, -.000000001, True), (.2, 5.000000001, True),
    (.2, 4.999999999, False), (.2, .000000001, False),
    (.2, None, False), (1.1, None, True),
])
def test_strict_thresholds(assumed, implied, blocked):
    model = dict(profile="tech_cycle", status="ok", reverse_dcf=dict(assumed_g1=assumed, implied_g1=implied),
                 projections={"base": "synthetic"}, reason=None)
    original = deepcopy(model)
    apply_growth_guard(model)
    assert (model["status"] == "growth_unmodelled") is blocked
    assert model["reverse_dcf"] == original["reverse_dcf"]
    if blocked:
        assert not model["projections"] and model["growth_guard"]["required_data"]
    else:
        assert model == original


def test_other_profiles_and_unavailable_are_distinct():
    other = dict(profile="generic", status="ok", reverse_dcf=dict(assumed_g1=2, implied_g1=-1))
    original = deepcopy(other)
    apply_growth_guard(other)
    assert other == original
    other.update(profile="tech_cycle", status="unavailable", reason="cash gap")
    apply_growth_guard(other)
    assert other["status"] == "growth_unmodelled"
    assert other["growth_guard"]["calculation_reason"] == "cash gap"


@pytest.mark.parametrize("cause", ["assumed", "implied"])
def test_pipeline_json_report_remove_all_valuation_outputs(monkeypatch, cause):
    from xborder.repository import ResearchRepository
    from xborder.pipeline import build_bundle
    from xborder.config import Settings
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    h, _ = fixture()
    if cause == "assumed":
        for raw in h.company.identity_metadata["tech_cycle"].values():
            raw["g1"]["value"] = 1.79
    else:
        h.current_price = h.current_price_fin = 20.  # Previously priced fixture now rejected.
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *a: (h, [], []))
    monkeypatch.setattr(ResearchRepository, "dual_listing_snapshot", lambda *a: None)
    bundle = build_bundle(h.company, Settings(offline=True))
    data, report = _bundle_json(bundle), render_report(bundle)
    assert data["valuation_basis"] == data["driver_model"]["status"] == "growth_unmodelled"
    assert not data["valuations"] and not data["driver_model"]["projections"]
    assert not data["driver_model"]["dcf_paths"] and not data["sensitivity"]
    assert not data["charts"]["valuation"]["available"]
    assert not set(data["price_range"]) & {"low", "base", "high", "paths"}
    assert data["tech_implied_growth"]["implied_g1"] is not None
    assert "模型无法为该增速提供可解释价格" in report and "ASP" in report
    assert "growth_unmodelled" in report and "现价隐含 g1" in report
    assert all(word not in report for word in ("7%", "买入价", "对应价区间", "单点值", "| —"))
