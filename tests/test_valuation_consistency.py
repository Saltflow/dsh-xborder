"""Single valuation chain (#1) and no silent fallback (#2) contracts.

The audit (A01) found that the headline 7% price and the heatmap/implied metrics
were computed from different projection chains.  A02 found that a failed
specialised driver model silently fell back to the generic projection.  These
tests pin both contracts down: one chain for every derived valuation output, and
an explicit "unavailable" state with no prices when the driver model fails.
"""

from __future__ import annotations

import pytest
from xborder import pipeline as pipeline_module
from xborder.config import Settings, settings_for
from xborder.drivers import build_driver_model
from xborder.pipeline import build_bundle
from xborder.report import render_report
from xborder.repository import ResearchRepository
from xborder.valuation import (
    build_heatmap,
    derive_assumptions,
    evaluate,
    price_for_hurdle,
    sensitivity,
)

from tests.test_driver_models import assumptions as driver_assumptions
from tests.test_driver_models import company as driver_company
from tests.test_driver_models import history as driver_history
from tests.test_driver_models import panel as driver_panel
from tests.test_valuation import _history as generic_history

# kind, sector, financial, expected heatmap x/y driver keys
DRIVER_CASES = [
    ("coal", "energy", False, "price_factor", "cost_factor"),
    ("oil_gas", "energy", False, "price_factor", "cost_factor"),
    ("bank", "financial", True, "nim", "provision_ratio"),
    ("insurance", "financial", True, "investment_yield", "cor"),
    ("nuclear", "energy", False, "tariff_factor", "utilization_factor"),
    ("statement", "consumer", False, "net_margin", "revenue_growth"),
]


def _driver_case(kind: str, sector: str, financial: bool):
    if kind == "statement":
        history = driver_history(driver_company("600519.SS", sector, "baijiu"))
        panel = {"profile": "baijiu", "tier2": {"metrics": []}}
    else:
        history = driver_history(driver_company("TEST.SS", sector, kind))
        panel = driver_panel(kind)
        if kind == "bank":
            # `panel("bank")` stores F10 fields as percentage points; real
            # industry panels normalise them to fractions.
            for metric in panel["tier2"]["metrics"]:
                for point in metric["points"]:
                    point["value"] /= 100.0
    assumptions = driver_assumptions(financial)
    model = build_driver_model(history, panel, assumptions, 7)
    return history, panel, assumptions, model


def _industry(panel: dict, profile: str, label: str) -> dict:
    return {
        "profile": profile,
        "profile_label": label,
        "tier1": {},
        "tier2": panel.get("tier2") or {},
        "notes": [],
    }


# -- #1 one chain: driver case ------------------------------------------------


@pytest.mark.parametrize("kind,sector,financial,x_key,y_key", DRIVER_CASES)
def test_driver_heatmap_and_sensitivity_match_headline(
    kind: str, sector: str, financial: bool, x_key: str, y_key: str
) -> None:
    history, panel, assumptions, model = _driver_case(kind, sector, financial)
    assert model and model["status"] == "ok", (kind, model)
    settings = Settings()
    valuations = evaluate(history, assumptions, settings, model, industry_panel=panel)
    headline = valuations["base"].hurdle_prices[0.07]

    heatmap = build_heatmap(
        history, assumptions, settings, driver_model=model, industry_panel=panel
    )
    assert heatmap["chain"] == "driver"
    assert (heatmap["x_key"], heatmap["y_key"]) == (x_key, y_key)
    # Strict single-chain contract: the centre cell is the headline 7% price.
    assert heatmap["values"][3][3] == headline
    assert heatmap["base_price"] == headline

    rows = sensitivity(
        history, assumptions, settings, driver_model=model, industry_panel=panel
    )
    assert rows
    assert rows[0]["price"] == headline
    assert rows[0]["delta"] == 0.0
    # Each remaining row must still be produced by the same driver chain.
    assert len(rows) >= 3


# -- #1 one chain: generic (legacy) case -------------------------------------


@pytest.mark.parametrize("sector", ["energy", "financial"])
def test_generic_heatmap_and_sensitivity_match_headline(sector: str) -> None:
    history = generic_history(sector)
    settings = settings_for()
    assumptions = derive_assumptions(history, settings)
    valuations = evaluate(history, assumptions, settings)
    headline = valuations["base"].hurdle_prices[0.07]

    heatmap = build_heatmap(history, assumptions, settings)
    assert heatmap["chain"] == "generic"
    assert heatmap["values"][3][3] == headline

    rows = sensitivity(history, assumptions, settings)
    assert rows
    assert rows[0]["price"] == headline
    assert rows[0]["delta"] == 0.0


def test_generic_implied_growth_still_solves_the_generic_chain() -> None:
    history = generic_history("energy")
    settings = settings_for()
    assumptions = derive_assumptions(history, settings)
    result = evaluate(history, assumptions, settings)["base"]
    assert result.implied_growth is not None
    from xborder.valuation import project

    replay = price_for_hurdle(
        project(
            history,
            assumptions,
            "base",
            forecast_years=settings.forecast_years,
            overrides={"revenue_growth": result.implied_growth},
        ),
        settings.buy_hurdle,
    )
    assert replay == pytest.approx(history.current_price_fin, rel=1e-5)


# -- #1 implied growth on the same chain -------------------------------------


def test_driver_implied_growth_is_solved_on_the_same_chain() -> None:
    history, panel, assumptions, model = _driver_case("coal", "energy", False)
    result = evaluate(
        history, assumptions, Settings(), model, industry_panel=panel
    )["base"]
    implied = result.implied_growth
    assert implied is not None
    rebuilt = build_driver_model(
        history, panel, assumptions, 7, overrides={"volume_growth": implied}
    )
    assert rebuilt and rebuilt["status"] == "ok"
    replay = price_for_hurdle(rebuilt["projections"]["base"], Settings().buy_hurdle)
    assert replay == pytest.approx(history.current_price_fin, rel=1e-5)


def test_nuclear_implied_growth_is_explicitly_empty() -> None:
    history, panel, assumptions, model = _driver_case("nuclear", "energy", False)
    result = evaluate(
        history, assumptions, Settings(), model, industry_panel=panel
    )["base"]
    # Nuclear revenue is driven by unit commissioning / utilisation / tariffs, so
    # there is no single growth driver to invert: leave it empty and say so.
    assert result.implied_growth is None
    assert result.implied_exit_multiple is None
    joined = " ".join(result.warnings)
    assert "核电" in joined
    assert "已置空" in joined
    assert "未使用通用模型" in joined


# -- #2 failed driver model: no fallback, explicit unavailable state ---------


def test_failed_driver_model_refuses_to_price_on_the_generic_chain() -> None:
    history, panel, assumptions, model = _driver_case("nuclear", "energy", False)
    broken = {
        "profile": model["profile"],
        "status": "unavailable",
        "reason": "nuclear model needs unit-level capacity/tariff",
        "scenarios": {},
    }
    assert evaluate(history, assumptions, Settings(), broken, industry_panel=panel) == {}
    # The generic chain would still price the company; that is precisely the
    # silent fallback the contract forbids.
    assert evaluate(history, assumptions, Settings()) != {}


def _mock_repo(monkeypatch, history) -> None:
    monkeypatch.setattr(
        ResearchRepository,
        "load_bundle",
        lambda *args, **kwargs: (history, [], ["synthetic"]),
    )
    monkeypatch.setattr(
        ResearchRepository,
        "dual_listing_snapshot",
        lambda *args, **kwargs: None,
    )


def test_pipeline_stops_valuation_when_driver_model_unavailable(monkeypatch) -> None:
    history = driver_history(driver_company("000958.SZ", "energy", "核电"))
    broken_panel = driver_panel("nuclear")
    broken_panel["profile"] = "nuclear_platform"
    broken_panel["tier2"]["units"] = []
    industry = _industry(broken_panel, "nuclear_platform", "核电平台")
    _mock_repo(monkeypatch, history)
    monkeypatch.setattr(
        pipeline_module, "build_industry_panel", lambda *args, **kwargs: industry
    )

    bundle = build_bundle(history.company, Settings(offline=True))

    assert bundle.driver_model["status"] == "unavailable"
    assert bundle.valuation_basis == "unavailable"
    assert bundle.valuations == {}
    assert bundle.cross_check == {}
    assert bundle.sensitivity == []
    assert bundle.heatmap == {}

    message = "行业模型不可用："
    for notes in (bundle.data_notes, bundle.model_failure):
        matches = [
            note
            for note in notes
            if note.startswith(message)
            and "已停止估值，未用通用模型替代" in note
        ]
        assert matches, notes

    markdown = render_report(bundle)
    assert "未估值" in markdown
    assert "行业模型不可用" in markdown
    assert "已停止估值，未用通用模型替代" in markdown
    assert "| 基准 7% 买入价 | —（未估值） |" in markdown
    assert "买入价约 ¥" not in markdown


def test_pipeline_driver_bundle_keeps_one_chain(monkeypatch) -> None:
    history = driver_history(driver_company("601088.SS", "energy", "coal"))
    panel = driver_panel("coal")
    industry = _industry(panel, "coal", "煤炭")
    _mock_repo(monkeypatch, history)
    monkeypatch.setattr(
        pipeline_module, "build_industry_panel", lambda *args, **kwargs: industry
    )

    bundle = build_bundle(history.company, Settings(offline=True))

    assert bundle.valuation_basis == "model"
    assert bundle.driver_model["status"] == "ok"
    headline = bundle.valuations["base"].hurdle_prices[0.07]
    assert bundle.heatmap["chain"] == "driver"
    assert bundle.heatmap["values"][3][3] == headline
    assert bundle.sensitivity[0]["price"] == headline
    # Default report uses one model only: no generic cross-check price.
    assert bundle.cross_check == {}
    diagnostic = build_bundle(
        history.company, Settings(offline=True, cross_check=True)
    )
    assert (
        diagnostic.cross_check["driver_buy_quote"]
        == diagnostic.valuations["base"].buy_price_quote
    )
    markdown = render_report(bundle)
    assert "9.3 7% hurdle 敏感性矩阵" in markdown
    assert "业务驱动模型（与主估值同一链）" in markdown
