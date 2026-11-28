"""Synthetic listing dates and annual samples, independent of live networking."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from tests.test_sg_identity import sg_source
from tests.test_us_peers import market
from xborder import cli, pipeline
from xborder.config import Settings
from xborder.history import growth_summary
from xborder.history_status import history_status
from xborder.identity import identity_payload
from xborder.models import CompanyHistory, FiscalYear
from xborder.providers.sg import resolve_sg
from xborder.providers.us import resolve_us
from xborder.report import render_report

AS_OF = date(2026, 11, 28)


def history(sg_source, count, ipo="2024-03-21"):
    cache, _ = sg_source(overrides={"Sector": "Industrials", "Industry": "Airlines"})
    company = resolve_sg("Q01.SI", cache)
    company.identity_metadata["ipo_date"] = ipo
    years = [FiscalYear(year=y, period_end=date(y, 12, 31), currency="SGD", revenue=100e6,
                        net_income=10e6, equity=50e6, cash=20e6, shares=5e6)
             for y in range(2026-count, 2026)]
    return CompanyHistory(company, years, {}, 10, AS_OF, 10, 1, current_shares=5e6)


@pytest.mark.parametrize("count,tier", [(0,"<3"),(1,"<3"),(2,"<3"),(3,"3-4"),(4,"3-4"),(5,"5-6"),(6,"5-6"),(7,"7+")])
def test_all_history_tiers_and_independent_recent_flag(sg_source, count, tier):
    h = history(sg_source, count)
    result = history_status(h.company, h.years, AS_OF)
    assert result["history_tier"] == tier and result["history_years_available"] == count
    assert result["history_insufficient"] is (count < 7)
    assert result["is_recent_listing"] is True  # Pre-IPO annuals are not discarded.


@pytest.mark.parametrize("ipo,count,recent,short", [("1980-12-12",4,False,True),
    (None,4,None,True),("1980-12-12",7,False,False),("invalid",7,None,False),("2030-01-01",4,None,True)])
def test_old_unknown_and_future_dates_never_inferred_from_history(sg_source, ipo, count, recent, short):
    h = history(sg_source, count, ipo)
    result = history_status(h.company, h.years, AS_OF)
    assert result["is_recent_listing"] is recent and result["history_insufficient"] is short
    if recent is None:
        assert result["ipo_date"] is None and "上市日期未知" in result["listing_age_note"]
    if recent is False and not short:
        assert "次新" not in result["listing_age_note"] and "历史不足" not in result["history_note"]


@pytest.mark.parametrize("as_of,recent", [(date(2027,3,20),True),(date(2027,3,21),False)])
def test_exact_third_anniversary(sg_source, as_of, recent):
    h = history(sg_source, 4)
    assert history_status(h.company,h.years,as_of)["is_recent_listing"] is recent


def test_identity_does_not_claim_a_financial_year_count(sg_source):
    h = history(sg_source, 4)
    identity = identity_payload(h.company)
    assert identity["ipo_date"] == "2024-03-21" and identity["history_years_available"] is None
    assert h.to_dict()["history_years_available"] == 4
    assert h.to_dict()["identity"]["history_years_available"] == 4


def test_incomplete_duplicate_and_future_years_do_not_inflate_count(sg_source):
    h = history(sg_source, 4)
    h.years[0].revenue = None
    h.years[1].net_income = 0  # Zero earnings is still a reported annual result.
    h.years.extend([h.years[-1], replace(h.years[-1],year=2030,period_end=date(2030,12,31))])
    result = history_status(h.company,h.years,AS_OF)
    assert result["history_years_available"] == 3 and result["comparable_years"] == [2023,2024,2025]


@pytest.mark.parametrize("count", [1,2,3,4,5,7])
def test_pipeline_gate_and_report_are_visible(sg_source, monkeypatch, count):
    h = history(sg_source,count)
    repo = SimpleNamespace(load_bundle=lambda *args: (h,[],[]), eastmoney=None,
                           cache=SimpleNamespace(manifest=lambda: []), dual_listing_snapshot=lambda c: None)
    monkeypatch.setattr(pipeline,"ResearchRepository",lambda settings: repo)
    if count < 3:
        monkeypatch.setattr(pipeline,"build_driver_model",lambda *a,**k: pytest.fail("model must not run"))
        monkeypatch.setattr("xborder.workbench.prepare",lambda *a,**k: pytest.fail("automatic scenarios must not run"))
    bundle = pipeline.build_bundle(h.company,Settings(offline=True))
    if count < 3:
        assert bundle.valuations == {} and bundle.driver_model["history_blocked"]
        payload = cli._bundle_json(bundle)
        assert not payload["valuations"] and not payload["workbench"]
        assert "history_insufficient" in bundle.driver_model["reason"]
    else:
        assert bundle.valuations
    text = render_report(bundle)
    assert text.count("实际可比年度") >= 2 and "2024-03-21" in text
    if count in (3,4):
        assert "低置信度" in text
    if count in (5,6):
        assert "历史缩短" in text


def test_missing_metric_samples_stay_missing(sg_source):
    h = history(sg_source,3)
    for year in h.years:
        year.eps = year.dps = year.bvps = None
    metrics = growth_summary(h)
    assert metrics["eps_cagr"] is None and metrics["bvps_cagr"] is None
    assert h.cagr("dps") is None


@pytest.mark.parametrize("embedded", [True,False])
def test_us_ipo_display_reuses_company_page_without_extra_requests(market, embedded):
    cache,payloads,calls = market
    url = "https://stockanalysis.com/stocks/test/company/"
    if embedded:
        payloads[url] += '<script>const data={details:{symbol:"TEST"},profile:{ipoDate:"2024-03-21"}};</script>'
    else:
        payloads[url] += '<table><tr><td>IPO Date</td><td>Mar 21, 2024</td></tr></table>'
    company = resolve_us("TEST",cache)
    result = identity_payload(company)
    assert result["ipo_date"] == "2024-03-21" and result["history_years_available"] is None
    assert len(calls) == 3 and calls[-1] == url
    assert company.identity_metadata["classification"]["profile"] == "generic"
