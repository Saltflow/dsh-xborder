from datetime import date

import pytest
from xborder.config import settings_for
from xborder.models import (
    Assumptions,
    Company,
    CompanyHistory,
    FiscalYear,
    MarketYear,
)
from xborder.valuation import (
    apply_overrides,
    build_heatmap,
    price_discipline,
    price_for_hurdle,
    project,
    solve_irr,
)


def _company(sector: str) -> Company:
    return Company(
        key="TEST.SS",
        name="Test Co",
        name_en="Test Co",
        market="A",
        exchange="SSE",
        sector=sector,
        subsector="test",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="TEST.SS",
        description="synthetic",
    )


def _history(sector: str) -> CompanyHistory:
    years = []
    for index, year in enumerate(range(2019, 2026)):
        years.append(
            FiscalYear(
                year=year,
                period_end=date(year, 12, 31),
                currency="CNY",
                revenue=100.0,
                net_income=20.0,
                eps=2.0,
                bvps=10.0 + index,
                equity=(10.0 + index) * 10.0,
                shares=10.0,
                cfo=20.0,
                capex=0.0,
                fcf=20.0,
                dps=1.0,
                roe=0.10,
                net_margin=0.20,
                payout=0.50,
                fcf_conversion=1.0,
            )
        )
    market = {
        year: MarketYear(
            year=year,
            period_end=date(year, 12, 31),
            price=20.0,
            price_currency="CNY",
            price_fin=20.0,
            financial_currency="CNY",
            fx=1.0,
            pe=10.0,
            pb=2.0,
            adj_close=20.0,
        )
        for year in range(2019, 2026)
    }
    return CompanyHistory(
        company=_company(sector),
        years=years,
        market=market,
        current_price=20.0,
        current_price_date=date(2026, 11, 5),
        current_price_fin=20.0,
        fx_current=1.0,
        current_shares=10.0,
    )


def test_energy_projection_and_hurdle_price():
    history = _history("energy")
    assumptions = Assumptions(
        sector="energy",
        base={
            "revenue_growth": 0.0,
            "net_margin": 0.20,
            "fcf_conversion": 1.0,
            "payout": 0.50,
            "terminal_pe": 10.0,
        },
        low={},
        high={},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    projection = project(history, assumptions, "base")
    assert projection.years[0].eps == pytest.approx(2.0)
    assert projection.years[0].dps == pytest.approx(1.0)
    assert projection.perpetual_growth == pytest.approx(0.025)

    terminal = 1.0 * (1.025) / (0.07 - 0.025)
    expected = sum(1.0 / (1.07**t) for t in range(1, 8)) + terminal / (1.07**7)
    assert price_for_hurdle(projection, 0.07) == pytest.approx(expected, rel=1e-9)
    assert solve_irr(expected, projection) == pytest.approx(0.07, abs=1e-6)


def test_net_cash_increases_equity_value():
    history = _history("energy")
    history.latest.debt = 50.0
    history.latest.cash = 200.0
    assumptions = Assumptions(
        sector="energy",
        base={"revenue_growth": 0.0, "net_margin": 0.2, "fcf_conversion": 1.0, "payout": 0.5},
        low={},
        high={},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    projection = project(history, assumptions, "base")
    assert projection.cash_flow_basis == "fcff"
    assert projection.net_debt == pytest.approx(-150.0)


def test_terminal_multiple_override_is_rejected():
    assumptions = Assumptions(
        sector="energy",
        base={"revenue_growth": 0.0, "net_margin": 0.2, "fcf_conversion": 1.0, "payout": 0.5},
        low={},
        high={},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    with pytest.raises(ValueError, match="unknown assumption"):
        apply_overrides(assumptions, {"terminal_pe": 10.0})


def test_energy_fcff_uses_net_debt_and_enterprise_cash_flow():
    history = _history("energy")
    history.latest.debt = 100.0
    history.latest.cash = 20.0
    assumptions = Assumptions(
        sector="energy",
        base={
            "revenue_growth": 0.0,
            "net_margin": 0.20,
            "fcf_conversion": 1.0,
            "payout": 0.50,
            "terminal_pe": 10.0,
        },
        low={},
        high={},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    projection = project(history, assumptions, "base")
    assert projection.cash_flow_basis == "fcff"
    assert projection.net_debt == pytest.approx(80.0)
    assert projection.years[0].fcf is not None
    assert price_for_hurdle(projection, 0.07) > 0


def test_financial_projection_compounds_book_value():
    history = _history("financial")
    assumptions = Assumptions(
        sector="financial",
        base={"roe": 0.10, "payout": 0.50, "terminal_pb": 1.0},
        low={},
        high={},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    projection = project(history, assumptions, "base")
    # Latest synthetic BVPS is 16.0 (10 + six years of +1).
    assert projection.years[0].eps == pytest.approx(1.6)
    assert projection.years[0].dps == pytest.approx(0.8)
    assert projection.years[0].bvps == pytest.approx(16.8)
    assert projection.years[-1].bvps == pytest.approx(16.0 * 1.05**7)


def test_buyback_accelerates_per_share_metrics():
    history = _history("energy")
    assumptions = Assumptions(
        sector="energy",
        base={
            "revenue_growth": 0.0,
            "net_margin": 0.20,
            "fcf_conversion": 1.0,
            "payout": 0.50,
            "terminal_pe": 10.0,
        },
        low={},
        high={},
        fixed={"buyback": 0.01, "forecast_years": 7.0},
    )
    projection = project(history, assumptions, "base")
    assert projection.years[-1].eps > 2.0


def test_apply_overrides_shifts_all_scenarios():
    assumptions = Assumptions(
        sector="energy",
        base={"terminal_pe": 10.0, "payout": 0.5},
        low={"terminal_pe": 8.0, "payout": 0.4},
        high={"terminal_pe": 12.0, "payout": 0.6},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    apply_overrides(assumptions, {"terminal_pe": 11.0})
    assert assumptions.base["terminal_pe"] == 11.0
    assert assumptions.low["terminal_pe"] == 9.0
    assert assumptions.high["terminal_pe"] == 13.0


def test_heatmap_shape_and_base_cell():
    history = _history("financial")
    assumptions = Assumptions(
        sector="financial",
        base={"roe": 0.10, "payout": 0.50, "terminal_pb": 1.0},
        low={"roe": 0.06, "payout": 0.40, "terminal_pb": 0.8},
        high={"roe": 0.14, "payout": 0.60, "terminal_pb": 1.2},
        fixed={"buyback": 0.0, "forecast_years": 7.0},
    )
    heat = build_heatmap(history, assumptions, settings_for())
    assert len(heat["x_values"]) == 7
    assert len(heat["y_values"]) == 7
    assert len(heat["values"]) == 7
    assert all(len(row) == 7 for row in heat["values"])
    base_projection = project(history, assumptions, "base")
    expected = price_for_hurdle(base_projection, 0.07)
    assert heat["values"][3][3] == pytest.approx(expected, rel=1e-3)


def test_price_discipline_directions():
    status, discount = price_discipline(current_price=80.0, buy_price=100.0, sell_price=120.0)
    assert "可买" in status
    assert discount == pytest.approx(0.20)

    status, decline = price_discipline(current_price=120.0, buy_price=100.0, sell_price=110.0)
    assert "卖出" in status
    assert decline == pytest.approx(1 - 100.0 / 120.0)
