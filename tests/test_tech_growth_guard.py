from copy import deepcopy

import pytest

from tests.test_tech_cycle import fixture
from xborder.tech_output import apply_growth_guard


@pytest.mark.parametrize("assumed,implied,blocked", [
    (1., -.2, False), (1., 1.5, False), (2., 1., False),
    (.2, -.200000001, True), (.2, 1.500000001, True),
    (.2, 1.499999999, False), (.2, -.199999999, False),
    (.2, None, False), (1.1, None, False),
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


@pytest.mark.parametrize("theta", [-.3, 1.6])
def test_pipeline_json_report_remove_all_valuation_outputs(monkeypatch, theta):
    from xborder.repository import ResearchRepository
    from xborder.pipeline import build_bundle
    from xborder.config import Settings
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    from xborder.tech_research import scaled_path
    from xborder.tech_cycle import project
    from xborder.valuation import price_for_hurdle
    h, raw = fixture()
    h.current_price = h.current_price_fin = price_for_hurdle(project(h,"base",scaled_path(raw,theta)),.07)
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *a: (h, [], []))
    monkeypatch.setattr(ResearchRepository, "dual_listing_snapshot", lambda *a: None)
    bundle = build_bundle(h.company, Settings(offline=True))
    data, report = _bundle_json(bundle), render_report(bundle)
    assert data['valuation_basis']=='statement_proxy' and data['driver_model']['profile']=='statement'
    assert len(data['valuations'])==3 and data['quality']['status']=='degraded'
    d=next(c for c in data['caveats'] if c['code']=='D02')
    assert d['source_detail']['original_model']=='tech_cycle' and d['reason']
    assert d['user_text'] in report and '财务代理' in report
