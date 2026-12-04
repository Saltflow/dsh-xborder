from __future__ import annotations

from datetime import date

import pytest
from xborder.industry import (
    bank_panel,
    build_industry_panel,
    gross_margin_panel,
    profile_for,
)
from xborder.models import Company, CompanyHistory, FiscalYear


def make_company(
    key: str,
    *,
    sector: str = "energy",
    subsector: str = "煤炭",
    financial_currency: str = "CNY",
    price_currency: str = "CNY",
) -> Company:
    return Company(
        key=key,
        name=key,
        name_en=key,
        market="A" if key.endswith((".SS", ".SZ")) else "HK",
        exchange="SSE" if key.endswith(".SS") else "SZE",
        sector=sector,
        subsector=subsector,
        financial_currency=financial_currency,
        price_currency=price_currency,
        fiscal_year_end="12-31",
        yahoo=key,
        description="test",
    )


def make_history(
    company: Company,
    margins: list[float | None],
    *,
    start_year: int = 2019,
) -> CompanyHistory:
    years = []
    for index, margin in enumerate(margins):
        year = start_year + index
        years.append(
            FiscalYear(
                year=year,
                period_end=date(year, 12, 31),
                currency=company.financial_currency,
                revenue=100.0 + index,
                net_income=10.0,
                eps=1.0,
                bvps=5.0,
                equity=50.0,
                shares=10.0,
                gross_margin=margin,
            )
        )
    return CompanyHistory(
        company=company,
        years=years,
        market={},
        current_price=10.0,
        current_price_date=date(2026, 11, 9),
        current_price_fin=10.0,
        fx_current=1.0,
        current_shares=10.0,
    )


def test_profile_routes_nuclear_and_bank():
    assert profile_for(make_company("UNLISTED.SS", sector="financial", subsector="股份制与城商行")) == "bank"
    assert profile_for(make_company("000958.SZ")) == "nuclear_platform"
    assert (
        profile_for(
            make_company("600036.SS", sector="financial", subsector="银行")
        )
        == "bank"
    )
    assert (
        profile_for(
            make_company("01339.HK", sector="financial", subsector="保险")
        )
        == "insurance"
    )


def test_gross_margin_panel_uses_seven_year_series_and_peer_median():
    target = make_history(make_company("601088.SS"), [0.30, 0.32, 0.31, 0.29, 0.33, 0.34, 0.35])
    peer_a = make_history(
        make_company("600000.SS", sector="energy", subsector="煤炭"),
        [0.20, 0.22, 0.21, 0.23, 0.24, 0.25, 0.26],
    )
    peer_b = make_history(
        make_company("600001.SS", sector="energy", subsector="煤炭"),
        [0.40, 0.42, 0.41, 0.43, 0.44, 0.45, 0.46],
    )
    panel = gross_margin_panel(target, [peer_a, peer_b])
    assert panel["coverage"] == "7/7"
    assert panel["points"][0]["period"] == "FY2019"
    assert panel["peer_median"][0]["value"] == pytest.approx(0.30)
    assert panel["median"] == 0.32
    assert panel["trimmed_mean"] == 0.32


def test_financial_company_has_no_gross_margin():
    company = make_company("600036.SS", sector="financial", subsector="银行")
    target = make_history(company, [None] * 7)
    panel = gross_margin_panel(target, [])
    assert panel["status"] == "not_applicable"
    assert panel["points"] == []


def test_bank_panel_extracts_seven_year_f10_metrics():
    class FakeProvider:
        def _a_report(self, report_name, secucode):
            rows = []
            for year in range(2019, 2026):
                rows.append(
                    {
                        "REPORT_DATE": f"{year}-12-31 00:00:00",
                        "NET_INTEREST_MARGIN": 2.0,
                        "NONPERLOAN": 1.0,
                        "LOAN_PROVISION_RATIO": 4.0,
                        "FIRST_ADEQUACY_RATIO": 13.0,
                        "ROEJQ": 15.0,
                    }
                )
            return rows

    company = make_company("600036.SS", sector="financial", subsector="银行")
    panel = bank_panel(FakeProvider(), company)
    assert panel["status"] == "ok"
    nim = next(metric for metric in panel["metrics"] if metric["key"] == "net_interest_margin")
    assert nim["coverage"] == "7/7"
    assert nim["latest"] == 0.02
    assert nim["points"][0]["period"] == "FY2019"


def test_curated_tier2_series_cover_sector_metrics():
    coal = make_history(make_company("601088.SS"), [0.3] * 7)
    coal_panel = build_industry_panel(coal, [], provider=None)
    coal_metrics = {
        metric["key"]: metric for metric in coal_panel["tier2"]["metrics"]
    }
    assert coal_metrics["self_produced_cost_cny_t"]["coverage"] == "7/7"
    assert coal_metrics["comprehensive_price_cny_t"]["coverage"] == "7/7"
    assert coal_metrics["self_produced_price_cny_t"]["coverage"] == "4/7"

    insurer = make_history(
        make_company("01339.HK", sector="financial", subsector="保险"),
        [None] * 7,
    )
    insurer_panel = build_industry_panel(insurer, [], provider=None)
    cor = insurer_panel["tier2"]["metrics"][0]
    assert cor["key"] == "combined_ratio"
    assert cor["coverage"] == "7/7"
    assert cor["latest"] == pytest.approx(0.975)

    nuclear = make_history(make_company("601985.SS"), [0.2] * 7)
    nuclear_panel = build_industry_panel(nuclear, [], provider=None)
    nuclear_metrics = {
        metric["key"]: metric for metric in nuclear_panel["tier2"]["metrics"]
    }
    assert nuclear_metrics["utilization_hours"]["coverage"] == "7/7"
    assert nuclear_metrics["average_tariff"]["coverage"] == "4/7"


def test_nuclear_panel_is_pre_listing_and_uses_appraisal_anchor():
    company = make_company("000958.SZ", sector="energy", subsector="新能源发电")
    history = make_history(company, [0.2] * 7)
    panel = build_industry_panel(history, [], provider=None)
    assert panel["profile"] == "nuclear_platform"
    assert panel["tier1"]["status"] == "not_comparable"
    anchors = {item["key"]: item["value"] for item in panel["tier2"]["anchors"]}
    assert anchors["appraisal_value_cny_bn"] == 55.394
    assert anchors["issue_price_cny"] == 3.36
    assert anchors["per_share_appraisal_cny"] == 3.19
    assert anchors["hy34_feasibility_equity_irr"] == pytest.approx(0.09)
    assert anchors["hy34_feasibility_tariff"] == pytest.approx(0.406)
    assert anchors["hy34_feasibility_hours"] == 7000
    disclosures = {item["key"]: item for item in panel["tier2"]["anchors"]}
    assert "反算" in disclosures["hy34_feasibility_equity_irr"]["label"]
    assert "非实际" in disclosures["hy34_feasibility_equity_irr"]["label"]
    assert "1224804803.PDF" in disclosures["hy34_feasibility_equity_irr"]["source"]
    projects = panel["tier2"]["projects"]
    assert all("project_cashflows" not in project for project in projects)
    assert len(projects) == 6
    assert sum(p["capacity_mw"] for p in projects) == 7500
    assert projects[-1]["commercial_date"] is None  # estimate resolved in cash model
    assert projects[0]["capacity_mw"] == 1250
    assert projects[0]["tariff_basis"] == "approved"
    assert projects[2]["tariff_basis"] == "benchmark_assumed"
    assert projects[0]["load_factor"] == pytest.approx(8301 / 8760)
    assert panel["tier2"]["transaction"]["purchase_shares_bn"] == pytest.approx(
        11.989710207
    )
    assert panel["tier2"]["transaction"]["current_shares_bn"] == pytest.approx(
        5.383418520
    )
    assert panel["tier2"]["transaction"]["closing_date"] == "2025-12-31"
    assert "1224913918.PDF" in panel["tier2"]["transaction"]["closing_date_source"]
    assert panel["tier2"]["transaction"]["purchase_listing_date"] == "2026-01-13"
    assert panel["tier2"]["transaction"]["placement_listing_date"] == "2026-06-10"


def test_nuclear_operators_have_unit_tables():
    for key in ("601985.SS", "003816.SZ"):
        company = make_company(key, sector="energy", subsector="核电")
        panel = build_industry_panel(make_history(company, [0.2] * 7), [], provider=None)
        units = panel["tier2"]["units"]
        assert units
        assert sum(unit["capacity_mw"] for unit in units) > 10000
        assert any(unit["status"] == "construction" for unit in units)


def test_cnnp_zhangzhou_units_follow_2025_annual_report():
    from xborder.drivers import _nuclear_unit_months

    company = make_company('601985.SS', sector='energy', subsector='核电')
    panel = build_industry_panel(make_history(company, [0.2] * 7), [], provider=None)
    units = {unit['id']: unit for unit in panel['tier2']['units']}
    assert 'ZZ' not in units
    first, second = units['ZZ1'], units['ZZ2']
    assert first['commercial_date'] == '2025-01'
    assert second['commercial_date'] == '2026-01-01'
    assert '1224917197.PDF' in second['source']
    assert first['capacity_mw'] == second['capacity_mw'] == 1212
    assert first['ownership_pct'] == second['ownership_pct'] == 51
    assert first['tariff_cny_kwh'] == second['tariff_cny_kwh'] == pytest.approx(.3932)
    assert _nuclear_unit_months(first, 2025) == 12
    assert _nuclear_unit_months(second, 2025) == 0
    assert _nuclear_unit_months(second, 2026) == 12
    assert '2025' in first['source'] or 'a2e11b' in first['source']
