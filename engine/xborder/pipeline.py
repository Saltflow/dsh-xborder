"""End-to-end report pipeline."""

from __future__ import annotations

from datetime import date

from .config import Settings
from .events import load_events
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
) -> ReportBundle:
    repo = ResearchRepository(settings)
    target, peers, selection_notes = repo.load_bundle(
        target_key, explicit_peers, auto_peers
    )
    event_set = load_events(target.company.key)
    assumptions = derive_assumptions(target, settings, event_set)
    if overrides:
        assumptions = apply_overrides(assumptions, overrides)
    valuations = evaluate(target, assumptions, settings)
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
    )
