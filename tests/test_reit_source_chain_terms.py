"""Synthetic end-to-end regression evidence for A07 and H16, not market data."""
from copy import deepcopy
from decimal import Decimal
import hashlib

import pytest

from tests.test_reit_growth import quarters
from tests.test_reit_valuation import sample
from xborder.reit_data import restore_quarters
from xborder.reit_evidence import valuation_evidence
from xborder.reit_growth import estimate_growth
from xborder.reit_valuation import compute_reit


class QuarterlyReports:
    def __init__(self, periods):
        self.calls = []
        self.receipts = {}
        self.pages = {}
        for p in periods:
            text = "3.3.3期初现金余额0 3.3.4"
            receipt = {"url": f"fixture://{p.end}.pdf", "retrieved_at": p.end + "T12:00:00Z",
                       "sha256": hashlib.sha256(text.encode()).hexdigest()}
            p.source = deepcopy(receipt)
            self.receipts[receipt["url"]] = receipt
            self.pages[receipt["url"]] = [text]

    def pdf(self, url, limit):
        self.calls.append((url, limit))
        return self.pages[url], self.receipts[url]


def restored_data():
    data, _ = quarters([1, 1.02, 1.04, 1.06])
    provider = QuarterlyReports(data.periods)
    cumulative = 0
    for index, p in enumerate(data.periods):
        cumulative += Decimal(p.available)
        p.ytd_start, p.ytd_available = "2024-01-01", str(cumulative)
        p.ytd_actual_distributed, p.actual_distributed = "0", "0"
        if index:
            p.available = None
    data.periods = restore_quarters(data.periods)
    return data, provider


def test_ytd_restore_evidence_growth_and_valuation_keep_both_receipts():
    data, provider = restored_data()
    before = deepcopy(data.to_dict())
    evidence = valuation_evidence(provider, data)
    result = compute_reit(data, evidence)
    assert provider.calls == [(f"fixture://{p.end}.pdf", 8) for p in data.periods]
    for index, p in enumerate(data.periods[1:], 1):
        assert p.derivation == "ytd_difference"
        for role, report in (("current", p), ("previous", data.periods[index - 1])):
            assert p.source[role] == provider.receipts[f"fixture://{report.end}.pdf"]
            assert all(p.source[role][key] for key in ("url", "sha256", "retrieved_at"))
        detail = evidence["periods"][index]
        assert detail["bridge_source"] == p.source["current"]
        assert detail["source"] == p.source and detail["bridge"]
        assert detail["normalization_gaps"] == []
        adjustment = result["cash_basis"]["adjustments"][index]
        assert adjustment["source"] == p.source
        assert adjustment["adjusted"] == float(p.available)
    assert result["growth_estimate"]["sample_size"] == 3
    direct, direct_evidence = quarters([1, 1.02, 1.04, 1.06])
    assert result["growth_estimate"]["growth_value"] == pytest.approx(
        estimate_growth(direct, direct_evidence)["growth_value"])
    assert result["cash_basis"]["adjusted_annual_per_unit"] == pytest.approx(4.12)
    assert result["lifecycle"]["irr"] is not None
    assert data.to_dict() == before


@pytest.mark.parametrize("failure", ["no_section", "no_url", "fetch_error"])
def test_missing_restored_bridge_names_period_field_in_growth_and_valuation(failure):
    data, provider = restored_data()
    period = data.periods[1]
    url = period.source["current"]["url"]
    if failure == "no_section":
        provider.pages[url] = ["无调整表"]
    elif failure == "no_url":
        del period.source["current"]["url"]
    else:
        del provider.pages[url]
    evidence = valuation_evidence(provider, data)
    detail = evidence["periods"][1]
    assert not detail["bridge"]
    message = "；".join(detail["normalization_gaps"])
    assert period.end in message and "bridge" in message
    if failure == "no_url":
        assert "current_report_source.url" in message
    result = compute_reit(data, evidence)
    assert any(period.end in gap and "bridge" in gap for gap in result["gaps"])
    assert result["growth_estimate"]["sample_size"] == 1
    assert all(period.end in row["reason"] for row in result["growth_estimate"]["excluded_ratios"])


@pytest.mark.parametrize("dates,expected,unverified", [
    (["2030年1月1日", None], "2044-01-01", ["乙项目"]),
    (["2030年1月1日", "2040年1月1日"], "2040-01-01", []),
    (["2050年1月1日", "2055年1月1日"], "2044-01-01", []),
    (["2030年1月1日", "2055年1月1日"], "2044-01-01", []),
])
def test_horizon_requires_verified_term_for_every_project(dates, expected, unverified):
    data, evidence = sample()
    data.rights.projects = ["甲项目", "乙项目"]
    data.rights.terms = [f"{name}土地于{end}到期" for name, end in zip(data.rights.projects, dates) if end]
    result = compute_reit(data, evidence)
    term = result["assumptions"]["_disclosure"]["term_rule"]
    assert result["lifecycle"]["horizon"] == expected
    assert term["unverified_projects"] == unverified
    assert term["all_project_terms_verified"] == (not unverified)
    assert term["project_terms"] == [{"project": name, "term_verified": name not in unverified}
                                     for name in data.rights.projects]
    assert len(term["known_rights"]) == len([d for d in dates if d])
    latest = expected != "2044-01-01"
    assert term["all_assets_before_contract"] == latest
    assert term["horizon_rule"] == ("latest_asset_expiry" if latest else "fund_contract")
    for name in unverified:
        assert any(name in gap and "期限未核实" in gap for gap in result["gaps"])


def test_unassigned_dates_do_not_prove_project_coverage():
    data, evidence = sample()
    data.rights.projects = ["甲项目", "乙项目"]
    data.rights.terms = ["土地2030年1月1日、2040年1月1日到期"]
    result = compute_reit(data, evidence)
    term = result["assumptions"]["_disclosure"]["term_rule"]
    assert term["unverified_projects"] == data.rights.projects
    assert not any(r["term_verified"] for r in term["known_rights"])
    assert result["lifecycle"]["horizon"] == "2044-01-01"
    assert term["stress_horizon"] == "2030-01-01"


def test_disclosed_project_aliases_bind_dates_individually_not_by_list_order():
    from xborder.reit_assumptions import PROJECT_TERM_ALIASES
    data, evidence = sample()
    data.rights.projects = list(PROJECT_TERM_ALIASES)
    data.rights.terms = ["北塔山风电项目设计寿命2040年11月9日届满,朝东风电项目设计寿命2042年6月16日届满,石家风电项目设计寿命2042年9月9日届满"]
    result = compute_reit(data, evidence)
    term = result["assumptions"]["_disclosure"]["term_rule"]
    assert term["all_project_terms_verified"]
    assert {r["project_alias"]: r["rights_end"] for r in term["known_rights"]} == {
        "北塔山风电项目": "2040-11-09", "朝东风电项目": "2042-06-16", "石家风电项目": "2042-09-09"}
    assert result["lifecycle"]["horizon"] == "2042-09-09"
