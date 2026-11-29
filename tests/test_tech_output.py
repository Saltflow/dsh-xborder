from copy import deepcopy
from dataclasses import replace

import pytest

from tests.test_tech_cycle import fixture
from xborder.tech_cycle import build, project
from xborder.tech_output import outputs
from xborder.valuation import price_for_hurdle


@pytest.mark.parametrize("g1", [.3, -.3, 0.])
def test_range_uses_three_same_model_paths_without_mutation(g1):
    h, _ = fixture()
    for raw in h.company.identity_metadata["tech_cycle"].values():
        raw["g1"]["value"] = g1
    h.fx_current = 2.
    model = build(h, 10)
    original = deepcopy(model["inputs"])
    band = model["price_range"]
    prices = []
    for factor, row in zip((.8, 1., 1.2), band["paths"]):
        raw = deepcopy(original["base"])
        raw["g1"]["value"] *= factor
        expected = price_for_hurdle(project(h, "base", raw), .07) / 2
        assert row["price"] == pytest.approx(expected)
        assert row["g1"] == g1 * factor
        prices.append(expected)
    assert (band["low"], band["base"], band["high"]) == (min(prices), prices[1], max(prices))
    h.current_price = band["low"]
    assert outputs(h, model)["price_range"]["contains_current"] is True
    assert model["inputs"] == original


@pytest.mark.parametrize("delta,expected", [(4.99, "基本一致"), (-4.99, "基本一致"), (5., "高于"), (-5., "低于")])
def test_implied_judgment_boundary(delta, expected):
    h, _ = fixture()
    model = build(h, 10)
    model["reverse_dcf"].update(status="ok", delta_pp=delta)
    assert expected in outputs(h, model)["tech_implied_growth"]["judgment"]


def test_missing_implied_and_partial_range_remain_explicit():
    h, _ = fixture()
    model = build(h, 10)
    model["reverse_dcf"].update(status="no_root", implied_g1=None, delta_pp=None, reason="区间无解")
    result = outputs(h, model)
    assert result["price_range"]["status"] == "ok"
    assert "隐含 g1 = —" in result["tech_implied_growth"]["conclusion"]
    assert "区间无解" in result["tech_implied_growth"]["judgment"]
    model["inputs"]["base"]["g1"]["value"] = -.9
    band = outputs(h, model)["price_range"]
    assert band["low"] is band["high"] is band["contains_current"] is None
    assert band["base"] is not None and band["paths"][-1]["reason"]


def test_report_json_and_nontech_scope(monkeypatch):
    from xborder.repository import ResearchRepository
    from xborder.pipeline import build_bundle
    from xborder.config import Settings
    from xborder.cli import _bundle_json
    from xborder.report import render_report
    h, _ = fixture()
    monkeypatch.setattr(ResearchRepository, "load_bundle", lambda *a: (h, [], []))
    monkeypatch.setattr(ResearchRepository, "dual_listing_snapshot", lambda *a: None)
    b = build_bundle(h.company, Settings(offline=True))
    d, report = _bundle_json(b), render_report(b)
    assert d["valuations"]["base"]["hurdle_prices"]["0.07"] == pytest.approx(d["price_range"]["base"])
    assert d["tech_implied_growth"]["conclusion"] in report
    assert "> **结论先行**：" + d["tech_implied_growth"]["conclusion"] in report
    discipline = report.split("## 0. 价格纪律")[1].split("## 1.")[0]
    assert "单点值仅作参考" in discipline and "基准 7% 买入价" not in discipline
    assert "当前价格满足" not in report.split("## 10. 最终回答")[1]
    h.company = replace(h.company, subsector="通用机械", identity_metadata={})
    ordinary = _bundle_json(build_bundle(h.company, Settings(offline=True)))
    assert "tech_implied_growth" not in ordinary and "price_range" not in ordinary
