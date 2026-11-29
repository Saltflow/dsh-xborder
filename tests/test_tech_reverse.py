from copy import deepcopy
from dataclasses import replace

import pytest
from tests.test_tech_cycle import fixture
from xborder.tech_research import sector_policy, reverse_dcf, solve_increasing, scaled_path
from xborder.tech_cycle import project, build
from xborder.valuation import price_for_hurdle


@pytest.mark.parametrize("text,sector,g", [
    ("高密度印制线路板研发生产", "PCB", .06),
    ("光模块研发", "光模块", .07),
    ("DRAM存储器", "存储", .05),
    ("GPU研发设计", "国产算力", .08),
    ("其他电子组件", "其他电子", .05),
])
def test_subsector_policy_uses_business_not_symbol(text,sector,g):
    h,_=fixture()
    c=replace(h.company,key="UNRELATED",identity_metadata={"operating_model":{"source_fields":{"MAIN_BUSINESS":text}}})
    p=sector_policy(c)
    assert (p["sector"],p["value"]) == (sector,g)
    assert "非公司指引" in p["source"]


def test_ten_year_path_and_reverse_do_not_modify_primary_inputs():
    h,raw=fixture(); original=deepcopy(raw)
    p=project(h,"base",raw)
    assert len(p.years)==10
    assert p.bridge["annual_path"][2]["revenue_growth"] == pytest.approx(.18)
    assert p.bridge["annual_path"][-1]["revenue_growth"] == .04
    assert p.bridge["terminal_year"]["discount_years"] == 11
    h.current_price_fin=price_for_hurdle(project(h,"base",scaled_path(raw,.3)),.07)
    result=reverse_dcf(h,raw,p)
    assert result["status"] == "ok" and result["implied_g1"] == pytest.approx(.3)
    assert result["delta_pp"] == pytest.approx(0,abs=1e-7)
    h.current_price_fin=price_for_hurdle(project(h,"base",scaled_path(raw,.95)),.07)
    result=reverse_dcf(h,raw,p)
    assert result["implied_theta"] == pytest.approx(.95)
    assert result["implied_g2"] == pytest.approx((.95+.04)/2)
    assert raw==original
    assert build(h,10)["projections"]["base"].years==p.years


def test_no_solution_multiple_and_invalid_paths_are_explicit():
    assert solve_increasing(lambda x:x,200,0,100)["status"]=="no_root"
    assert solve_increasing(lambda x:1,1)["status"]=="non_unique"
    assert solve_increasing(lambda x:x*x,.5,-1,1)["status"]=="non_monotone"
    assert solve_increasing(lambda x:None,1)["status"]=="unavailable"


def test_pipeline_changes_only_tech_horizon(monkeypatch):
    from xborder.repository import ResearchRepository
    from xborder.pipeline import build_bundle
    from xborder.config import Settings
    h,_=fixture()
    monkeypatch.setattr(ResearchRepository,"load_bundle",lambda *a:(h,[],[]))
    monkeypatch.setattr(ResearchRepository,"dual_listing_snapshot",lambda *a:None)
    settings=Settings(offline=True)
    assert build_bundle(h.company,settings).forecast_years==10
    assert settings.forecast_years==7
    h.company=replace(h.company,subsector="通用机械",identity_metadata={})
    assert build_bundle(h.company,settings).forecast_years==7
