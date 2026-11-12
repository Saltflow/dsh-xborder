"""End-to-end report pipeline."""

from __future__ import annotations

from datetime import date

from .config import Settings
from .drivers import build_driver_model, dcf_path
from .events import load_events
from .industry import build_industry_panel
from .models import Assumptions, Company, ReportBundle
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

    # Unknown reporting currency must not be guessed (the old HK fallback used
    # HKD).  Keep the fundamental/peer data for display but stop every
    # FX-dependent price/valuation calculation.
    known_currency = (target.company.financial_currency or "").strip().upper() in {
        "CNY",
        "HKD",
        "USD",
        "SGD",
        "JPY",
        "EUR",
        "GBP",
        "TWD",
        "KRW",
        "AUD",
    }
    if not known_currency or not target.fx_current:
        event_set = load_events(target.company.key)
        try:
            industry = build_industry_panel(target, peers, repo.eastmoney)
        except Exception:  # noqa: BLE001 - data display must survive metadata gaps
            industry = {
                "profile": "unknown",
                "profile_label": "",
                "tier1": {},
                "tier2": {},
            }
        if not known_currency:
            reason = (
                "财报币种无法识别：未做汇率折算，已暂停涉及换汇的价格/估值计算；"
                "仅展示公司资料与同行数据"
            )
        else:
            reason = (
                "当前汇率不可用：已暂停涉及换汇的价格/估值计算；"
                "仅展示公司资料与同行数据"
            )
        data_notes = [*target.flags, reason]
        for peer in peers:
            for flag in peer.flags:
                data_notes.append(f"同行 {peer.company.name}：{flag}")
        data_notes.extend(
            f"{key}: {value}" for key, value in target.source_notes.items()
        )
        return ReportBundle(
            target=target,
            peers=peers,
            assumptions=Assumptions(
                sector=target.company.sector, base={}, low={}, high={}
            ),
            valuations={},
            selection_notes=selection_notes,
            generated_at=date.today(),
            data_notes=data_notes,
            risks=risks_for(target.company),
            model_failure=[reason, *model_failure_conditions(target.company)],
            dual_listing=None,
            sensitivity=[],
            heatmap={},
            events=event_set.to_dict(),
            cache_manifest=repo.cache.manifest(),
            industry=industry,
            driver_model={
                "profile": industry.get("profile") or "unknown",
                "profile_label": industry.get("profile_label") or "",
                "status": "unavailable",
                "reason": reason,
                "scenarios": {},
            },
            cross_check={},
            valuation_basis="unavailable",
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

    data_notes: list[str] = []
    data_notes.extend(target.flags)
    for peer in peers:
        for flag in peer.flags:
            data_notes.append(f"同行 {peer.company.name}：{flag}")
    data_notes.extend(
        f"{key}: {value}" for key, value in target.source_notes.items()
    )
    model_failure = model_failure_conditions(target.company)

    # #2 No silent fallback.  A missing / failed business-driver model stops the
    # valuation instead of switching to the generic projection; the failure is
    # recorded so report, JSON and UI cannot present a fallback price.
    if driver_model is None:
        driver_model = {
            "profile": industry.get("profile") or "unknown",
            "profile_label": industry.get("profile_label") or "",
            "status": "unavailable",
            "reason": "关键行业经营数据不足，业务驱动模型未建立",
            "scenarios": {},
        }

    valuations: dict[str, object] = {}
    cross_check: dict[str, object] = {}
    sens: list[dict[str, object]] = []
    heatmap: dict[str, object] = {}
    valuation_basis = "unavailable"
    failure_reason: str | None = None

    if driver_model.get("status") == "ok":
        valuations = evaluate(
            target,
            assumptions,
            settings,
            driver_model,
            industry_panel=industry,
        )
        if valuations:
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
            if settings.cross_check:
                generic = evaluate(target, assumptions, settings, None)
                if generic:
                    cross_check = {
                        "generic_buy_quote": generic["base"].buy_price_quote,
                        "generic_sell_quote": generic["base"].sell_price_quote,
                        "generic_zone": generic["base"].zone,
                        "driver_buy_quote": valuations["base"].buy_price_quote,
                        "driver_zone": valuations["base"].zone,
                    }
            sens = sensitivity(
                target,
                assumptions,
                settings,
                driver_model=driver_model,
                industry_panel=industry,
            )
            heatmap = build_heatmap(
                target,
                assumptions,
                settings,
                driver_model=driver_model,
                industry_panel=industry,
            )
            valuation_basis = (
                "pro_forma_nuclear"
                if industry.get("profile") == "nuclear_platform"
                else "model"
            )
        else:
            failure_reason = "关键财务数据不足，业务驱动估值未产生结果"
    else:
        failure_reason = str(
            driver_model.get("reason") or "关键行业经营数据不足"
        )

    if valuation_basis == "unavailable":
        note = f"行业模型不可用：{failure_reason}；已停止估值，未用通用模型替代"
        data_notes.append(note)
        model_failure = [*model_failure, note]
        valuations = {}
        cross_check = {}
        sens = []
        heatmap = {}
        if industry.get("profile") == "nuclear_platform":
            anchors = (industry.get("tier2") or {}).get("anchors") or []
            anchor = next(
                (
                    item.get("value")
                    for item in anchors
                    if item.get("key") == "per_share_appraisal_cny"
                ),
                None,
            )
            if anchor is not None:
                data_notes.append(
                    "核电上市前每股评估锚仅作背景参考；"
                    "模型不可用时未将其写入买入价。"
                )

    dual = repo.dual_listing_snapshot(target.company)

    return ReportBundle(
        target=target,
        peers=peers,
        assumptions=assumptions,
        valuations=valuations,
        selection_notes=selection_notes,
        generated_at=date.today(),
        data_notes=data_notes,
        risks=risks_for(target.company),
        model_failure=model_failure,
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
