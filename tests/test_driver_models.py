from __future__ import annotations

from datetime import date

import pytest
from xborder.cashflow import terminal_value_at_horizon
from xborder.drivers import build_driver_model, dcf_path, special_levy_per_bbl
from xborder.models import Assumptions, Company, CompanyHistory, FiscalYear
from xborder.valuation import price_for_hurdle
from tests.bank_fixtures import inputs as bank_operating_inputs


def company(key: str, sector: str, subsector: str) -> Company:
    return Company(
        key=key,
        name=key,
        name_en=key,
        market="A",
        exchange="SSE",
        sector=sector,
        subsector=subsector,
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo=key,
        description="test",
    )


def history(c: Company, revenue: float = 100.0, ni: float = 10.0) -> CompanyHistory:
    if c.subsector == "oil_gas" and revenue == 100.0:
        revenue, ni = 4e11, 1e11
    years = []
    for index in range(7):
        year = 2019 + index
        years.append(
            FiscalYear(
                year=year,
                period_end=date(year, 12, 31),
                currency="CNY",
                revenue=revenue * (1.01**index),
                net_income=ni * (1.01**index),
                eps=ni / 10.0,
                bvps=5.0,
                equity=50.0,
                shares=10.0,
                gross_margin=0.3,
                cfo=1.5e9 if c.subsector in ("核电", "nuclear") else None,
                depreciation=0.3e9 if c.subsector in ("核电", "nuclear") else None,
                investment_income_cash=0.0 if c.subsector in ("核电", "nuclear") else None,
                total_equity=50.0 if c.subsector in ("核电", "nuclear") else None,
                cash=0.5e9 if c.subsector in ("核电", "nuclear") else 0.0,
                debt=2e9 if c.subsector in ("核电", "nuclear") else 0.0,
            )
        )
    return CompanyHistory(
        company=c,
        years=years,
        market={},
        current_price=10.0,
        # Synthetic nuclear arithmetic starts at the financial year-end;
        # the 2026 transaction in panel() is therefore a future event.
        current_price_date=(date(2025, 12, 31) if c.subsector in ("核电", "nuclear", "coal", "煤炭", "oil_gas")
                            else date(2026, 11, 10)),
        current_price_fin=10.0,
        fx_current=1.0,
        current_shares=10.0,
    )


def panel(profile: str) -> dict:
    metrics = {}
    if profile == "coal":
        metrics = {
            "comprehensive_price_cny_t": [400, 410, 420, 430, 440, 450, 460],
            "self_produced_cost_cny_t": [100, 102, 104, 106, 108, 110, 112],
        }
    elif profile == "oil_gas":
        metrics = {
            "oil_sales_mmbbl": [589.2] * 7,
            "oil_sales_cny_mm": [279786.0] * 7,
            "gas_sales_cny_mm": [55866.0] * 7,
            "oil_production_mmbbl": [599.7] * 7,
            "domestic_oil_production_mmbbl": [401.8] * 7,
            "realized_gas_price_usd_mcf": [6.0, 6.1, 6.2, 7.0, 7.5, 8.0, 7.9],
            "realized_oil_price_usd_bbl": [60, 40, 70, 90, 80, 75, 65],
            "lifting_cost_usd_boe": [30, 28, 29, 30, 29, 28, 28],
            "net_production_mmboe": [500, 520, 550, 580, 620, 660, 700],
            "proved_reserves_mmboe": [7000, 7100, 7200, 7300, 7400, 7500, 8000],
        }
    elif profile == "insurance":
        metrics = {"combined_ratio": [0.99, 0.98, 0.97, 0.98, 0.99, 0.98, 0.97]}
    elif profile == "bank":
        metrics = {
            "net_interest_margin": [2.6, 2.5, 2.4, 2.3, 2.2, 2.1, 2.0],
            "provision_ratio": [5.0, 4.8, 4.6, 4.4, 4.2, 4.0, 3.8],
        }
    elif profile == "nuclear":
        metrics = {
            "utilization_hours": [7100, 7600, 7800, 7900, 7850, 7700, 8000],
            "average_tariff": [0.40, 0.41, 0.40, 0.42, 0.42, 0.42, 0.39],
        }
    units = []
    if profile == "nuclear":
        units = [
            {
                "id": "HY-1",
                "plant": "海阳",
                "unit": "1号",
                "capacity_mw": 1250,
                "ownership_pct": 65,
                "status": "operating",
                "commercial_date": "2019-01",
                "tariff_cny_kwh": 0.4151,
                "utilization_hours": 8000,
            },
            {
                "id": "HY-3",
                "reactor_type": "CAP1000",
                "plant": "海阳",
                "unit": "3号",
                "capacity_mw": 1250,
                "ownership_pct": 65,
                "status": "construction",
                "commercial_date": "2027-04",
                "tariff_cny_kwh": 0.3949,
                "utilization_hours": 7000,
            },
        ]
    coal = None
    if profile == "coal":
        coal = {
            "reserves_as_of": "2025-12-31", "reserves_tonnes": 100.0,
            "base_production_tonnes": 5.0, "basis": "dps_per_share", "currency": "CNY",
            "annual_plan": [{"year": year, "production_tonnes": 5.0,
                "coal_cash_per_tonne": .1, "noncoal_cash": .25} for year in range(2026, 2033)],
            "coal_tail": {"annual_production_tonnes": 5.0, "coal_cash_per_tonne": .1},
            "noncoal_tail_value": 2.0,
            "sources": {key: "synthetic test fixture" for key in (
                "reserves", "base_production", "coal_cash", "noncoal_cash", "coal_tail", "noncoal_tail")},
        }
    return {
        "profile": profile,
        "tier2": {
            **({"capital_inputs": bank_inputs(), "operating_inputs": bank_operating_inputs()} if profile == "bank" else {}),
            **({"coal_reserve_inputs": coal} if coal is not None else {}),
            "units": units,
            "transaction": (
                {
                    "closing_date": "2026-01",
                    "purchase_listing_date": "2026-01-13",
                    "placement_listing_date": "2026-06-10",
                    "purchase_shares_bn": 11.989710207,
                    "placement_shares_bn": 0.943396226,
                    "post_deal_shares_bn": 17.373128727,
                    "post_placement_shares_bn": 18.316524953,
                    "current_shares_bn": 5.383418520,
                    "commitments_cny_bn": {"2025": 33.75, "2026": 30.0},
                }
                if profile == "nuclear"
                else {}
            ),
            "metrics": [
                {
                    "key": key,
                    "points": [
                        {"period": f"FY{2019 + index}", "value": value}
                        for index, value in enumerate(values)
                    ],
                }
                for key, values in metrics.items()
            ]
        },
    }


def bank_inputs():
    from xborder.bank_capital import inputs_from_row
    inputs = inputs_from_row(dict(REPORT_DATE="2025-12-31", NOTICE_DATE="2026-03-28", UPDATE_DATE="2026-03-28",
                                 HXYJBCZL=12, FIRST_ADEQUACY_RATIO=14, ROEJQ=15, EPSJB=1, EPSXS=1))
    inputs["rwa_growth"] = {**inputs["roe"], "value": .03, "field": "synthetic_rwa_growth", "source": "synthetic test"}
    return inputs


def assumptions(financial: bool = False) -> Assumptions:
    base = {
        "revenue_growth": 0.0,
        "net_margin": 0.1,
        "reinvestment_roe": 0.2, "fcf_conversion": 0.8,
        "payout": 0.4,
        "terminal_pe": 8.0,
    }
    low = {**base, "revenue_growth": -0.1, "net_margin": 0.08, "terminal_pe": 6.0}
    high = {**base, "revenue_growth": 0.05, "net_margin": 0.12, "terminal_pe": 10.0}
    if financial:
        base = {"roe": 0.15, "payout": 0.4, "terminal_pb": 1.0}
        low = {"roe": 0.11, "payout": 0.3, "terminal_pb": 0.8}
        high = {"roe": 0.19, "payout": 0.5, "terminal_pb": 1.3}
    return Assumptions(sector="financial" if financial else "energy", base=base, low=low, high=high)


def test_coal_driver_scenarios_use_explicit_cash_plans():
    from copy import deepcopy
    c = company("601088.SS", "energy", "coal")
    selected = panel("coal")
    base = selected["tier2"]["coal_reserve_inputs"]
    overrides = {s: {"coal_reserve_inputs": deepcopy(base)} for s in ("low", "base", "high")}
    for row in overrides["low"]["coal_reserve_inputs"]["annual_plan"]:
        row["coal_cash_per_tonne"] = .05
    for row in overrides["high"]["coal_reserve_inputs"]["annual_plan"]:
        row["coal_cash_per_tonne"] = .15
    model = build_driver_model(history(c), selected, assumptions(), 7, project_overrides=overrides)
    assert model and model["status"] == "ok"
    low = model["projections"]["low"].years[-1].dps
    middle = model["projections"]["base"].years[-1].dps
    high = model["projections"]["high"].years[-1].dps
    assert low < middle < high
    assert model["scenarios"]["base"]["drivers"] == {}


def test_oil_special_levy_brackets_and_bridge():
    assert special_levy_per_bbl(64.99) == 0
    assert special_levy_per_bbl(70) == pytest.approx(1.0)
    assert special_levy_per_bbl(75) == pytest.approx(2.25)
    assert special_levy_per_bbl(80) == pytest.approx(3.75)
    assert special_levy_per_bbl(85) == pytest.approx(5.5)
    assert special_levy_per_bbl(90) == pytest.approx(7.5)

    c = company("00883.HK", "energy", "oil_gas")
    h = history(c)
    model = build_driver_model(h, panel("oil_gas"), assumptions(), 7)
    assert model and model["status"] == "ok"
    bridge = model["projections"]["base"].bridge
    assert bridge["production_mmboe"] > 0
    assert bridge["price_usd_bbl"] > 65
    assert bridge["special_levy_per_bbl"] > 0
    assert bridge["oil_revenue_cny_mm"] > 0
    assert bridge["gas_revenue_cny_mm"] > 0


def test_oil_reserve_model_is_exhaustible():
    c = company("00883.HK", "energy", "oil_gas")
    model = build_driver_model(history(c), panel("oil_gas"), assumptions(), 7)
    assert model and model["status"] == "ok"
    projection = model["projections"]["base"]
    assert projection.terminal_mode == "exhaustible"
    assert projection.reserve_life_years == pytest.approx(8000 / 700)
    assert projection.reserve_start_mmboe == pytest.approx(8000.0)
    assert projection.reserve_end_mmboe is not None
    assert projection.reserve_end_mmboe < projection.reserve_start_mmboe
    assert projection.reserve_tail_years > 0
    assert projection.reserve_tail_cash_flow > 0


def test_oil_without_reserves_is_unavailable_not_perpetual():
    c = company("00883.HK", "energy", "oil_gas")
    missing = panel("oil_gas")
    for metric in missing["tier2"]["metrics"]:
        if metric["key"] == "proved_reserves_mmboe":
            missing["tier2"]["metrics"].remove(metric)
            break
    model = build_driver_model(history(c), missing, assumptions(), 7)
    assert model
    assert model["status"] == "unavailable"
    assert "proved reserves" in model["reason"]


def test_dcf_path_discounts_dividends_and_terminal_value():
    c = company("00883.HK", "energy", "oil_gas")
    h = history(c)
    h.latest.debt = 100.0
    h.latest.cash = 0.0
    model = build_driver_model(h, panel("oil_gas"), assumptions(), 7)
    assert model and model["status"] == "ok"
    projection = model["projections"]["base"]
    path = dcf_path(projection, 0.07)
    assert len(path) == len(projection.years) + 1
    assert path[0]["value"] == pytest.approx(
        price_for_hurdle(projection, 0.07)
    )
    terminal = terminal_value_at_horizon(projection, 0.07) or 0.0
    shares = projection.years[-1].shares
    expected_end = (terminal - projection.net_debt) / shares if shares else 0.0
    assert path[-1]["value"] == pytest.approx(expected_end)


def test_oil_cross_scenario_paths_include_price_cost_volume_mix():
    c = company("00883.HK", "energy", "oil_gas")
    model = build_driver_model(history(c), panel("oil_gas"), assumptions(), 7)
    assert model and model["status"] == "ok"
    cross = model["cross"]
    assert "high_price_base_cost_low_volume" in cross
    assert "high_price_base_cost_base_volume" in cross
    projection = cross["high_price_base_cost_low_volume"]["projection"]
    assert len(dcf_path(projection, 0.07)) == len(projection.years) + 1


def test_all_driver_profiles_build_positive_projections():
    cases = [
        ("00883.HK", "energy", "oil_gas", "oil_gas", False),
        ("01339.HK", "financial", "保险", "insurance", True),
        ("600036.SS", "financial", "银行", "bank", True),
        ("601985.SS", "energy", "核电", "nuclear", False),
    ]
    for key, sector, subsector, profile, financial in cases:
        c = company(key, sector, subsector)
        selected = panel(profile)
        if profile == "bank":
            # This fixture stores the F10 bank fields as percentage points while
            # real industry panels normalise them to fractions (industry.py), so
            # divide here to keep the bank case on the real unit basis.
            for metric in selected["tier2"]["metrics"]:
                for point in metric["points"]:
                    point["value"] /= 100.0
        model = build_driver_model(
            history(c), selected, assumptions(financial), 7
        )
        assert model and model["status"] == "ok", (key, model)
        assert model["projections"]["base"].years[0].net_income > 0
        assert model["cross"], key


def test_driver_manual_override_is_applied_and_recorded():
    c = company("00883.HK", "energy", "oil_gas")
    model = build_driver_model(
        history(c), panel("oil_gas"), assumptions(), 7,
        overrides={"base.price_factor": 1.0},
    )
    assert model and model["status"] == "ok"
    assert model["overrides"] == ["base.price_factor=1"]
    assert model["scenarios"]["base"]["drivers"]["price_factor"] == 1.0


def test_unsupported_industry_uses_explicit_statement_proxy():
    c = company("600519.SS", "consumer", "白酒")
    derived = assumptions()
    model = build_driver_model(history(c), {"profile": "baijiu", "tier2": {"metrics": []}}, derived, 7)
    assert model and model["status"] == "ok"
    assert model["profile"] == "statement"
    assert model["cross"]
    assert any("股东现金代理" in warning for warning in model["warnings"])
    for key in ("low", "base", "high"):
        assert model["scenarios"][key]["drivers"]["revenue_growth"] == pytest.approx(
            derived.scenario(key)["revenue_growth"]
        )
        assert "7年" not in " ".join(model["scenarios"][key]["calibration"].values())


def test_no_terminal_multiple_in_bridge_or_override():
    c = company("601088.SS", "energy", "coal")
    model = build_driver_model(history(c), panel("coal"), assumptions(), 7)
    assert model and model["status"] == "ok"
    bridge = model["projections"]["base"].bridge
    assert not any(str(key).startswith("terminal_") for key in bridge)
    assert model["projections"]["base"].terminal_mode == "coal_finite"
    assert bridge["coal_reserves"]["noncoal_tail_value"] == 2.0
    assert "dividend_cny_mm" not in bridge


def test_statement_cross_uses_reinvestment_roe_not_payout():
    c = company("600519.SS", "consumer", "白酒")
    model = build_driver_model(history(c), {"profile": "statement", "tier2": {"metrics": []}}, assumptions(), 7)
    assert model and model["status"] == "ok"
    labels = " / ".join(item["label"] for item in model["cross"].values())
    assert "再投资ROE" in labels
    assert "派息率" not in labels


def test_nuclear_negative_equity_keeps_financing_cash_flows():
    c = company("601985.SS", "energy", "核电")
    h = history(c)
    h.latest.debt = 1e12
    h.latest.cash = 0.0
    model = build_driver_model(h, panel("nuclear"), assumptions(), 7)
    assert model and model["status"] == "ok"
    projection = model["projections"]["base"]
    assert projection.cash_flow_basis == "fcfe"
    assert projection.net_debt == h.latest.debt - h.latest.cash
    assert projection.bridge["cash_flow_schedule"][0]["interest"] >= 1e12 * 0.0223
    assert projection.bridge["funding_summary"]["equity_raised"] > 0
    assert projection.years[-1].shares > h.current_shares
    assert not any("改用 DPS" in warning for warning in projection.warnings)


def test_nuclear_prelisting_uses_unit_schedule_and_transaction_bridge():
    c = company("000958.SZ", "energy", "核电")
    selected_panel = panel("nuclear")
    selected_panel["profile"] = "nuclear_platform"
    model = build_driver_model(history(c), selected_panel, assumptions(), 7)
    assert model and model["status"] == "ok"
    assert model["profile"] == "nuclear_platform"
    bridge = model["projections"]["base"].bridge
    assert bridge["capacity_mw"] > 0
    assert "closing_date" in bridge


def test_nuclear_calibration_identifies_disclosure_or_assumption_for_each_input():
    from xborder.drivers import _scenario_dict
    from xborder.nuclear import references

    # Only tariffs have observations. An input can have a different basis from its neighbour.
    panel = {"tier2": {"metrics": [{"key": "average_tariff",
             "points": [{"value": 0.25}, {"value": 0.50}]}]}}
    cases = _scenario_dict("nuclear", panel, None, None)
    for name, case in cases.items():
        assert case.drivers["utilization_factor"] == references()["scenario_defaults"]["utilization_factor"][name]
        assert "研究假设" in case.assumptions["utilization_factor"]
        assert "2期历史观测" in case.assumptions["tariff_factor"]
    assert cases["base"].drivers["tariff_factor"] == 0.75
