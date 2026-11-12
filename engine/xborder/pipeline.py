"""End-to-end report pipeline."""

from __future__ import annotations

from datetime import date

from .cache import DataUnavailable
from .config import Settings
from .drivers import build_driver_model, dcf_path
from .events import load_events
from .industry import build_industry_panel
from .models import (
    Assumptions,
    Company,
    Projection,
    ReportBundle,
    ValuationResult,
)
from .providers.etf import EtfProvider
from .repository import ResearchRepository
from .risk import model_failure_conditions, risks_for
from .valuation import (
    apply_overrides,
    build_heatmap,
    classify_price,
    derive_assumptions,
    evaluate,
    sensitivity,
)


def _build_etf_bundle(
    target,
    repo: ResearchRepository,
    settings: Settings,
    selection_notes: list[str],
) -> ReportBundle:
    """ETF valuation: tracked-index constituent PE/PB, not company DCF."""

    company = target.company
    metrics: dict[str, object] = {}
    try:
        metrics = EtfProvider(repo.cache).fetch_index_metrics(company)
    except (DataUnavailable, ValueError, KeyError) as exc:
        reason = f"ETF 指数估值数据不可用：{exc}"
        return ReportBundle(
            target=target,
            peers=[],
            assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
            valuations={},
            selection_notes=selection_notes,
            generated_at=date.today(),
            data_notes=[*target.flags, reason],
            risks=[
                "ETF 需要跟踪指数成分股 PE/PB 数据；数据缺失时不做任何企业财务替代估值。",
            ],
            model_failure=[reason],
            dual_listing=None,
            sensitivity=[],
            heatmap={},
            events={},
            cache_manifest=repo.cache.manifest(),
            industry={"profile": "etf", "profile_label": "ETF 指数基金", "tier1": {}, "tier2": {}},
            driver_model={
                "profile": "etf",
                "profile_label": "ETF 指数基金",
                "status": "unavailable",
                "reason": reason,
                "scenarios": {},
            },
            cross_check={},
            etf_metrics={"error": str(exc)},
            valuation_basis="unavailable",
        )

    pe = float(metrics.get("pe") or 0)
    current = float(target.current_price or 0)
    if pe <= 0 or current <= 0:
        reason = "ETF 指数 PE 或当前价格缺失，无法计算 hurdle 价"
        return ReportBundle(
            target=target,
            peers=[],
            assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
            valuations={},
            selection_notes=selection_notes,
            generated_at=date.today(),
            data_notes=[*target.flags, reason],
            risks=["ETF 指数 PE 非正或价格缺失，估值留空，不回退企业模型。"],
            model_failure=[reason],
            dual_listing=None,
            sensitivity=[],
            heatmap={},
            events={},
            cache_manifest=repo.cache.manifest(),
            industry={"profile": "etf", "profile_label": "ETF 指数基金", "tier1": {}, "tier2": {}},
            driver_model={
                "profile": "etf",
                "profile_label": "ETF 指数基金",
                "status": "unavailable",
                "reason": reason,
                "scenarios": {},
            },
            cross_check={},
            etf_metrics=metrics,
            valuation_basis="unavailable",
        )

    earnings_yield = 1.0 / pe
    hurdle_prices = {
        float(hurdle): current * earnings_yield / float(hurdle)
        for hurdle in settings.hurdle_grid
    }
    buy_price = hurdle_prices[settings.buy_hurdle]
    sell_price = hurdle_prices[settings.sell_hurdle]
    sensitivity_price = hurdle_prices[settings.sensitivity_hurdle]
    zone, distance, distance_kind = classify_price(current, buy_price, sell_price)
    projection = Projection(
        scenario="base",
        label="ETF 指数 PE/PB 聚合",
        years=[],
        terminal_value=0.0,
        terminal_multiple=0.0,
        terminal_basis="无终值折现：ETF 按指数盈利收益率门槛估值",
        assumptions={
            "index_pe": pe,
            "earnings_yield": earnings_yield,
            "pb": float(metrics["pb"]) if metrics.get("pb") else 0.0,
        },
        warnings=[
            "ETF 不使用企业现金流/终值模型；hurdle 价由指数 PE 的盈利收益率门槛换算",
        ],
    )
    valuation = ValuationResult(
        scenario="base",
        label="ETF 指数估值",
        projection=projection,
        hurdle_prices=hurdle_prices,
        current_irr=None,
        current_price=current,
        current_price_fin=current,
        implied_growth=None,
        implied_exit_multiple=None,
        implied_roe=None,
        warnings=[
            "ETF 估值仅为指数成分股 PE/PB 聚合，不是基金净值，也不是企业内在价值",
            "hurdle 价=当前价×(1/PE)/hurdle，仅衡量盈利收益率是否达标，不含盈利增长/终值",
        ],
        price_currency=company.price_currency,
        financial_currency=company.financial_currency,
        fx_current=1.0,
        hurdle_prices_quote=dict(hurdle_prices),
        buy_price_quote=buy_price,
        sell_price_quote=sell_price,
        sensitivity_price_quote=sensitivity_price,
        zone=zone,
        distance=distance,
        distance_kind=distance_kind,
    )
    data_notes = [*target.flags]
    data_notes.extend(selection_notes)
    for key, value in target.source_notes.items():
        data_notes.append(f"{key}: {value}")
    data_notes.extend(str(item) for item in metrics.get("warnings") or [])
    data_notes.append(
        f"指数 {metrics.get('index_name') or metrics.get('index_code')}："
        f"PE {pe:.2f}（{metrics.get('pe_source')}），"
        f"PB {metrics.get('pb') if metrics.get('pb') else '—'}，"
        f"成分股 PE 覆盖率 {float(metrics.get('pe_coverage') or 0):.1%}，"
        f"数据日期 {metrics.get('as_of')}"
    )
    risks = [
        "ETF 估值口径为跟踪指数成分股 PE/PB 聚合，不是基金净值/企业价值；"
        "hurdle 价仅为盈利收益率门槛，不含盈利增长与终值。",
        "指数官方 PE 与成分股 PB 来自不同数据时点；PB 为权重调和聚合，中证未发布时可能留空。",
        f"跟踪指数 {metrics.get('index_name') or metrics.get('index_code')}；"
        "若指数成分/权重调整，估值需随最新权重更新。",
    ]
    return ReportBundle(
        target=target,
        peers=[],
        assumptions=Assumptions(
            sector="fund",
            base={
                "index_pe": pe,
                "earnings_yield": earnings_yield,
                "index_pb": float(metrics["pb"]) if metrics.get("pb") else 0.0,
                "dividend_yield": float(metrics.get("dividend_yield") or 0.0),
            },
            low={},
            high={},
        ),
        valuations={"base": valuation},
        selection_notes=selection_notes,
        generated_at=date.today(),
        data_notes=data_notes,
        risks=risks,
        model_failure=[],
        dual_listing=None,
        sensitivity=[],
        heatmap={},
        events={},
        cache_manifest=repo.cache.manifest(),
        industry={"profile": "etf", "profile_label": "ETF 指数基金", "tier1": {}, "tier2": {}},
        driver_model={
            "profile": "etf",
            "profile_label": "ETF 指数基金",
            "status": "unavailable",
            "reason": "ETF 使用跟踪指数成分股 PE/PB 聚合；不适用企业行业驱动模型",
            "scenarios": {},
        },
        cross_check={},
        etf_metrics=metrics,
        valuation_basis="etf_index",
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
    if target.company.is_etf:
        return _build_etf_bundle(target, repo, settings, selection_notes)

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
