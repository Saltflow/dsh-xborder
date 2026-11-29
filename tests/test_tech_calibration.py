from dataclasses import replace

import pytest
from tests.test_tech_cycle import fixture
from xborder.tech_business import classify
from xborder.tech_cycle import defaults, build, guard, project


@pytest.mark.parametrize("fields,expected", [
    ({"ORG_PROFILE":"一家无晶圆厂半导体公司"},"fabless"),
    ({"MAIN_BUSINESS":"处理器芯片的研发、设计和销售"},"fabless"),
    ({"ORG_PROFILE":"公司自建生产线，拥有量产基地"},"manufacturing"),
    ({"MAIN_BUSINESS":"光模块研发、生产和销售"},"manufacturing"),
    ({"ORG_PROFILE":"无晶圆厂业务与自建产线并存"},"unknown"),
    ({"ORG_PROFILE":"应用于制造行业，提供技术服务"},"unknown"),
    ({},"unknown"),
])
def test_operating_mode_has_source_evidence_without_ticker(fields,expected):
    result=classify(fields)
    assert result["mode"] == expected and result["source_fields"] == fields
    if expected != "unknown": assert result["evidence"]


def test_fabless_cap_and_overrides_keep_original_median():
    h,_=fixture()
    h.company=replace(h.company,identity_metadata={"operating_model":classify({"ORG_PROFILE":"Fabless"})})
    for y in h.years[-3:]: y.capex=10
    raw=defaults(h)["base"]
    assert raw["capex_ratio"]["value"] == .05
    assert raw["capex_ratio"]["historical_median"] == .1
    assert defaults(h,{"fabless_capex_cap":.02})["base"]["capex_ratio"]["value"] == .02
    assert defaults(h,{"fabless_capex_cap":.02})["base"]["capex_ratio"]["origin"] == "user"
    h.company=replace(h.company,identity_metadata={"operating_model":classify({"ORG_PROFILE":"生产制造"})})
    assert defaults(h)["base"]["capex_ratio"]["value"] == .1


def test_growth_three_year_cagr_and_outlier_flag():
    h,_=fixture()
    for y,r in zip(h.years[-4:],[100,110,121,605]): y.revenue=r
    raw=defaults(h)["base"]
    assert raw["g1"]["value"] == pytest.approx((605/100)**(1/3)-1)
    assert raw["g1"]["annual_growth"][-1]["outlier"]
    assert len(raw["g1"]["samples"]) == 4
    assert not defaults(h,{"outlier_multiple":100})["base"]["g1"]["annual_growth"][-1]["outlier"]


def test_calibration_guard_both_directions_and_override():
    h,raw=fixture(); p=project(h,"base",raw)
    assert guard(p,1e9)["manual_review"] and "需人工复核" in guard(p,.01)["message"]
    p.bridge["evidence"]["calibration_policy"]={"review_low":0,"review_high":1e12}
    assert not guard(p,1e9)["manual_review"]


def test_policy_override_reaches_build_and_identity_json():
    from xborder.identity import identity_payload
    h,_=fixture(); mode=classify({"MAIN_BUSINESS":"处理器研发、设计和销售"})
    for y in h.years[-3:]: y.capex=10
    h.company=replace(h.company,identity_metadata={"operating_model":mode,
                      "tech_cycle":{"policy":{"fabless_capex_cap":.02}}})
    assert identity_payload(h.company)["operating_model"] == mode
    assert build(h,10)["inputs"]["base"]["capex_ratio"]["value"] == .02
