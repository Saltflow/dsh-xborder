"""End-to-end report pipeline."""

from __future__ import annotations

from datetime import date

from .config import Settings
from .drivers import build_driver_model, dcf_path
from .events import load_events
from .industry import build_industry_panel
from .models import Company, ReportBundle
from .repository import ResearchRepository
from .risk import model_failure_conditions, risks_for
from .valuation import (
    apply_overrides,
    build_heatmap,
    derive_assumptions,
    evaluate,
    sensitivity,
)


def build_bundle(
    target_key: str | Company,
    settings: Settings,
    *,
    explicit_peers: list[str] | None = None,
    auto_peers: list[Company] | None = None,
    overrides: dict[str, float] | None = None,
    driver_overrides: dict[str, float] | None = None,
) -> ReportBundle:
    repo = ResearchRepository(settings)
    target, peers, selection_notes = repo.load_bundle(
        target_key, explicit_peers, auto_peers
    )
    event_set = load_events(target.company.key)
    assumptions = derive_assumptions(target, settings, event_set)
    if overrides:
        assumptions = apply_overrides(assumptions, overrides)
    industry = build_industry_panel(target, peers, repo.eastmoney)
    driver_model = build_driver_model(
        target,
        industry,
        assumptions,
        settings.forecast_years,
        overrides=driver_overrides,
    )
    valuations = evaluate(target, assumptions, settings, driver_model)
    if (driver_model or {}).get("status") == "ok":
        driver_model["dcf_paths"] = {
            "hurdle": {
                scenario: dcf_path(projection, settings.buy_hurdle)
                for scenario, projection in (driver_model.get("projections") or {}).items()
            },
            "implied": {
                scenario: dcf_path(
                    (driver_model.get("projections") or {})[scenario],
                    valuations[scenario].current_irr,
                )
                for scenario in ("low", "base", "high")
                if scenario in (driver_model.get("projections") or {})
                and valuations[scenario].current_irr is not None
                and valuations[scenario].current_irr > -1
            },
            "cross": {
                key: {
                    "label": item.get("label"),
                    "drivers": item.get("drivers"),
                    "points": dcf_path(item["projection"], settings.buy_hurdle),
                }
                for key, item in (driver_model.get("cross") or {}).items()
            },
        }
    cross_check = {}
    if (driver_model or {}).get("status") == "ok":
        generic = evaluate(target, assumptions, settings, None)
        cross_check = {
            "generic_buy_quote": generic["base"].buy_price_quote,
            "generic_sell_quote": generic["base"].sell_price_quote,
            "generic_zone": generic["base"].zone,
            "driver_buy_quote": valuations["base"].buy_price_quote,
            "driver_zone": valuations["base"].zone,
        }
    valuation_basis = "model"
    if (
        industry.get("profile") == "nuclear_platform"
        and (driver_model or {}).get("status") == "ok"
    ):
        valuation_basis = "pro_forma_nuclear"
    elif industry.get("profile") == "nuclear_platform":
        anchors = (industry.get("tier2") or {}).get("anchors", [])
        anchor = next(
            (
                item.get("value")
                for item in anchors
                if item.get("key") == "per_share_appraisal_cny"
            ),
            None,
        )
        issue_price = next(
            (
                item.get("value")
                for item in anchors
                if item.get("key") == "issue_price_cny"
            ),
            None,
        )
        if anchor is not None:
            for result in valuations.values():
                result.buy_price_quote = anchor
                result.sell_price_quote = issue_price or anchor
                result.sensitivity_price_quote = anchor
                result.hurdle_prices_quote = {}
                result.current_irr = None
                result.zone = "unknown"
                result.distance = None
                result.distance_kind = "unknown"
                result.warnings.append(
                    "核电平台采用上市前目标资产每股评估值作为锚，"
                    "不套用通用 7% hurdle；待资产级 DCF 完成后再计算 IRR。"
                )
            valuation_basis = "pre_listing_appraisal"
    dual = repo.dual_listing_snapshot(target.company)
    sens = sensitivity(target, assumptions, settings)
    heatmap = build_heatmap(target, assumptions, settings)

    data_notes: list[str] = []
    data_notes.extend(target.flags)
    for peer in peers:
        for flag in peer.flags:
            data_notes.append(f"同行 {peer.company.name}：{flag}")
    data_notes.extend(
        f"{key}: {value}" for key, value in target.source_notes.items()
    )

    return ReportBundle(
        target=target,
        peers=peers,
        assumptions=assumptions,
        valuations=valuations,
        selection_notes=selection_notes,
        generated_at=date.today(),
        data_notes=data_notes,
        risks=risks_for(target.company),
        model_failure=model_failure_conditions(target.company),
        dual_listing=dual,
        sensitivity=sens,
        heatmap=heatmap,
        events=event_set.to_dict(),
        diagnostics=assumptions.diagnostics,
        cache_manifest=repo.cache.manifest(),
        industry=industry,
        driver_model=driver_model or {},
        cross_check=cross_check,
        valuation_basis=valuation_basis,
    )
