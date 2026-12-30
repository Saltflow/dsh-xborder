"""End-to-end report pipeline."""

from __future__ import annotations

from datetime import date

from .cache import DataUnavailable
from .config import Settings
from .drivers import build_driver_model, dcf_path
from .events import load_events
from .fx import cny_per_unit
from .industry import build_industry_panel
from .models import (
    PERPETUAL_GROWTH,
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
    OVERLAPPING_PRICES,
    apply_overrides,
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
    """ETF valuation: perpetual DPS DCF using index history scenarios."""

    company = target.company
    metrics: dict[str, object] = {}
    import json
    from .providers.etf_series import SERIES, validate
    provider = EtfProvider(repo.cache)
    anchor = target.current_price
    try:
        metrics = provider.fetch_index_metrics(company)
        if (company.key not in SERIES and company.market == "A" and metrics.get("as_of")
                and metrics["as_of"] != str(target.current_price_date)):
            from .providers.etf import paired_close
            anchor = paired_close(repo.cache, target, metrics)
        if company.key in SERIES:
            anchor = validate(target, metrics)
            target.source_notes.pop("index_rejection", None)
            if metrics["series"].get("anchor") and not target.source_notes.get("price_provider"):
                target.source_notes["price"] = (
                    f"Yahoo Finance chart: {company.yahoo}；adjusted close 用于历史全收益，当前价只作比较")
    except (DataUnavailable, ValueError, KeyError, TypeError, IndexError) as exc:
        if company.key in SERIES:
            evidence = getattr(provider, "series", None) or metrics.get("series") or {}
            target.source_notes["index_rejection"] = json.dumps(
                dict(evidence, status="rejected", reason=str(exc)), ensure_ascii=False)
        reason = f"ETF 指数估值数据不可用：{exc}"
        return ReportBundle(
            hurdles=settings.hurdles, forecast_years=settings.forecast_years,
            target=target,
            peers=[],
            assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
            valuations={},
            selection_notes=selection_notes,
            generated_at=date.today(),
            data_notes=[*target.flags, reason],
            risks=[
                "ETF 需要 7 年指数 PE/PB/EPS 与当前股息率才能做永续 DCF；"
                "数据缺失时不做企业财务替代。",
            ],
            model_failure=[reason],
            dual_listing=None,
            sensitivity=[],
            heatmap={},
            events={},
            cache_manifest=repo.cache.manifest(),
            industry={
                "profile": "etf",
                "profile_label": "ETF 指数基金",
                "tier1": {},
                "tier2": {},
            },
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

    current = float(target.current_price or 0)
    current_pe = float(metrics.get("pe") or 0)
    eps0 = float(anchor or 0) / current_pe if current_pe > 0 else 0.0
    payout = metrics.get("payout")
    cf0 = eps0 * float(payout) if payout is not None else None
    if company.key == "VOO":
        cf0 = metrics["series"]["cash"]["cf0"]
    scenarios = metrics.get("scenarios") or {}
    if current <= 0 or current_pe <= 0 or eps0 <= 0 or cf0 is None or cf0 <= 0:
        reason = "ETF 价格/PE 缺失，或派息率缺失/非正，无法建立正的股息现金流；未假定100%派息"
        return ReportBundle(
            hurdles=settings.hurdles, forecast_years=settings.forecast_years,
            target=target,
            peers=[],
            assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
            valuations={},
            selection_notes=selection_notes,
            generated_at=date.today(),
            data_notes=[*target.flags, reason],
            risks=[reason],
            model_failure=[reason],
            dual_listing=None,
            sensitivity=[],
            heatmap={},
            events={},
            cache_manifest=repo.cache.manifest(),
            industry={
                "profile": "etf",
                "profile_label": "ETF 指数基金",
                "tier1": {},
                "tier2": {},
            },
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

    labels = {
        "low": "悲观（历史最低 2 年）",
        "base": "基准（历史中间 3 年）",
        "high": "乐观（历史最高 2 年）",
    }
    horizon = settings.forecast_years
    valuations: dict[str, ValuationResult] = {}
    for key in ("low", "base", "high"):
        scenario = scenarios.get(key) if isinstance(scenarios, dict) else None
        if not isinstance(scenario, dict):
            continue
        growth = float(scenario.get("eps_growth") or 0)
        terminal_growth = scenario.get("terminal_growth")
        terminal_growth = PERPETUAL_GROWTH if terminal_growth is None else float(terminal_growth)
        if growth <= -1 or terminal_growth <= -1:
            continue
        earnings = [
            cf0 * ((1.0 + growth) ** year) for year in range(1, horizon + 1)
        ]
        hurdle_prices: dict[float, float] = {}
        for hurdle in settings.hurdle_grid:
            rate = float(hurdle)
            if rate <= terminal_growth:
                continue
            pv = sum(
                earning / ((1.0 + rate) ** (index + 1))
                for index, earning in enumerate(earnings)
            )
            terminal = (
                earnings[-1] * (1.0 + terminal_growth)
                / (rate - terminal_growth)
            )
            pv += terminal / ((1.0 + rate) ** horizon)
            hurdle_prices[rate] = pv
        if not hurdle_prices:
            continue
        projection = Projection(
            scenario=key,
            label=labels[key],
            years=[],
            assumptions={
                "eps0": eps0,
                "payout": payout,
                "cf0": cf0,
                "eps_growth": growth,
                "terminal_growth": terminal_growth,
                "roe": float(scenario.get("roe") or 0.0),
                "horizon_years": float(horizon),
            },
            warnings=[
                f"ETF 永续 DCF：预测期 {horizon} 年，之后股息按 {terminal_growth:.2%} 永续增长。",
            ],
            perpetual_growth=terminal_growth,
        )
        valuations[key] = ValuationResult(
            scenario=key,
            label=labels[key],
            projection=projection,
            hurdle_prices=hurdle_prices,
            current_irr=None,
            current_price=current,
            current_price_fin=current,
            implied_growth=None,
            implied_exit_multiple=None,
            implied_roe=None,
            warnings=[
                "美元实派与扣除跟踪损耗的指数分派估算取低" if company.key == "VOO" else
                "ETF 使用可分配利润 = 指数 EPS × 派息率作为永续现金流；"
                "避免把全部利润和留存增长同时计入（双重计算）",
                *metrics.get("warnings", []),
                *(f"折现率 {rate:.2%} 未超过稳态增长率 {terminal_growth:.2%}，该门槛价格不可用。"
                  for rate in settings.hurdle_grid if rate <= terminal_growth),
            ],
            price_currency=company.price_currency,
            financial_currency=company.financial_currency,
            fx_current=1.0,
            hurdle_prices_quote=dict(hurdle_prices),
            buy_price_quote=hurdle_prices.get(settings.buy_hurdle),
            sell_price_quote=hurdle_prices.get(settings.sell_hurdle),
            sensitivity_price_quote=hurdle_prices.get(settings.sensitivity_hurdle),
            zone="unknown",
            distance=None,
            distance_kind="unknown",
        )

    base = valuations.get("base")
    if base is None or not valuations:
        reason = "ETF 三情景永续 DCF 未能形成基准估值"
        return ReportBundle(
            hurdles=settings.hurdles, forecast_years=settings.forecast_years,
            target=target,
            peers=[],
            assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
            valuations={},
            selection_notes=selection_notes,
            generated_at=date.today(),
            data_notes=[*target.flags, reason],
            risks=[reason],
            model_failure=[reason],
            dual_listing=None,
            sensitivity=[],
            heatmap={},
            events={},
            cache_manifest=repo.cache.manifest(),
            industry={
                "profile": "etf",
                "profile_label": "ETF 指数基金",
                "tier1": {},
                "tier2": {},
            },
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

    zone, distance, distance_kind = classify_price(
        current, base.buy_price_quote, base.sell_price_quote
    )
    base.zone = zone
    base.distance = distance
    base.distance_kind = distance_kind
    if distance_kind == "overlap":
        base.warnings.append(OVERLAPPING_PRICES)

    bands = metrics.get("bands") or {}
    pe_band = (bands.get("pe") or {}) if isinstance(bands, dict) else {}
    growth_band = (bands.get("eps_growth") or {}) if isinstance(bands, dict) else {}
    decomposition = metrics.get("decomposition") or {}

    # Total return (distributions reinvested) from the ETF adjusted close.
    # PE/PB/EPS stay on the price index; only the historical return series is
    # total-return.  A dividend does not change future earnings, but it does
    # change the price-only return series.
    adjusted = target.adjusted_close or {}
    split_events = []
    for item in metrics.get("splits") or []:
        try:
            split_events.append((date.fromisoformat(str(item["date"])), float(item["ratio"])))
        except (KeyError, TypeError, ValueError):
            continue

    def _split_adjusted(day, value: float) -> float:
        adjusted_value = value
        for split_date, ratio in split_events:
            if day < split_date and ratio > 0:
                adjusted_value /= ratio
        return adjusted_value

    def _year_end(year: int) -> float | None:
        values = [
            _split_adjusted(day, value)
            for day, value in adjusted.items()
            if day.year == year
        ]
        return values[-1] if values else None

    annual_metrics = metrics.get("annual") or []
    previous_tr = None
    for item in annual_metrics:
        year = int(item.get("year") or 0)
        current_tr = _year_end(year)
        if previous_tr and current_tr:
            item["total_return"] = current_tr / previous_tr - 1.0
        else:
            item["total_return"] = None
        previous_tr = current_tr
    first_tr = _year_end(int(annual_metrics[0]["year"])) if annual_metrics else None
    last_tr = _year_end(int(annual_metrics[-1]["year"])) if annual_metrics else None
    if first_tr and last_tr and len(annual_metrics) > 1:
        metrics["total_return_cagr"] = (last_tr / first_tr) ** (
            1.0 / (len(annual_metrics) - 1)
        ) - 1.0
    else:
        metrics["total_return_cagr"] = None
    metrics["annual"] = annual_metrics
    metrics["return_basis"] = ("ETF adjusted close（分红再投资 + 份额拆分复权）" if adjusted else
                               "复权序列不可用，历史全收益留空")
    if split_events:
        metrics["split_note"] = "；".join(
            f"{day.isoformat()} 1:{ratio:g}" for day, ratio in split_events
        )

    data_notes = [*target.flags]
    data_notes.extend(selection_notes)
    for key, value in target.source_notes.items():
        data_notes.append(f"{key}: {value}")
    data_notes.extend(str(item) for item in metrics.get("warnings") or [])
    if metrics.get("split_note"):
        data_notes.append(
            "ETF 份额拆分复权："
            + str(metrics.get("split_note"))
            + "；历史全收益按拆分比例调整，当前价/PE 不受影响"
        )
    data_notes.append(
        f"指数 {metrics.get('index_name') or metrics.get('index_code')}："
        f"7 个完整年度 {metrics.get('years')}；"
        f"PE 低2/中3/高2 = {pe_band.get('low'):.2f}/"
        f"{pe_band.get('mid'):.2f}/{pe_band.get('high'):.2f}；"
        f"EPS 增长低2/中3/高2 = {growth_band.get('low'):.1%}/"
        f"{growth_band.get('mid'):.1%}/{growth_band.get('high'):.1%}；"
        f"ROE 低2/中3/高2 = "
        + (
            f"{(metrics.get('bands') or {}).get('roe', {}).get('low'):.1%}/"
            f"{(metrics.get('bands') or {}).get('roe', {}).get('mid'):.1%}/"
            f"{(metrics.get('bands') or {}).get('roe', {}).get('high'):.1%}"
            if (metrics.get("bands") or {}).get("roe")
            else "历史不足"
        )
        + f"；当前指数 EPS {eps0:.4f}/份；数据日期 {metrics.get('as_of')}"
    )
    if decomposition.get("price_cagr") is not None:
        data_notes.append(
            "历史拆分（7 年）：价格 CAGR "
            f"{float(decomposition['price_cagr']):.1%} = PE 贡献 "
            f"{float(decomposition.get('pe_cagr') or 0):.1%} × EPS 贡献 "
            f"{float(decomposition.get('eps_cagr') or 0):.1%}；"
            "估值扩张与利润改善分开呈现"
        )
    risks = [
        "ETF 三情景来自 7 个完整年度的历史 ROE 低2/中3/高2，乘以留存率得到可持续"
        "利润增长；不再用单点当前 PE 代表全部估值。",
        f"ETF 采用永续 DCF：预测前 {horizon} 年股息，再按各情景的稳态增长率估算后续分配。",
        ("美元实派与扣除跟踪损耗的指数分派估算取低，仅扣一次。" if company.key == "VOO" else
         "每份现金起点为折算指数敞口 ÷ 指数 PE × 派息率，基金报价只作比较。"
         if metrics.get("series", {}).get("anchor") else
         "每份 ETF 的现金起点等于指数利润代理（指数观察日的 ETF 收盘价 ÷ 同日指数 PE）乘以估算派息率。"),
        "历史价格变化拆分为 PE 变化（估值扩张/收缩）与 EPS 变化（利润改善）；"
        "PE 抬升不等于盈利改善。",
        "ETF 不是企业内在价值或基金净值；指数股息率与历史估值来自第三方数据，"
        "成分/编制变化会影响可比性。",
    ]
    return ReportBundle(
        hurdles=settings.hurdles, forecast_years=settings.forecast_years,
        target=target,
        peers=[],
        assumptions=Assumptions(
            sector="fund",
            base={
                "current_pe": float(metrics.get("pe") or 0.0),
                "current_pb": float(metrics.get("pb") or 0.0),
                "eps0": eps0,
                "payout": payout,
                "cf0": cf0,
                "pe_low": float(pe_band.get("low") or 0.0),
                "pe_mid": float(pe_band.get("mid") or 0.0),
                "pe_high": float(pe_band.get("high") or 0.0),
                "eps_growth_low": float(growth_band.get("low") or 0.0),
                "eps_growth_mid": float(growth_band.get("mid") or 0.0),
                "eps_growth_high": float(growth_band.get("high") or 0.0),
                "perpetual_growth": base.projection.perpetual_growth,
                "horizon_years": float(horizon),
            },
            low={},
            high={},
        ),
        valuations=valuations,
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
        industry={
            "profile": "etf",
            "profile_label": "ETF 指数基金",
            "tier1": {},
            "tier2": {},
        },
        driver_model={
            "profile": "etf",
            "profile_label": "ETF 指数基金",
            "status": "unavailable",
            "reason": "ETF 使用 7 年历史三情景 + 永续 DPS 折现；不适用企业行业驱动模型",
            "scenarios": {},
        },
        cross_check={},
        etf_metrics=metrics,
        valuation_basis="etf_index",
    )


def load_data(company: Company, settings: Settings) -> dict:
    """Route REIT records before any company history or ETF loading."""
    repo = ResearchRepository(settings)
    from .providers.etf_holdings import FUNDS, history as holdings_history
    if company.key in FUNDS:
        target = holdings_history(company, repo.cache)
        return target.to_dict()
    if company.key == "518660.SS":
        from .providers.gold_etf import history
        return history(company, repo.cache).to_dict()
    if company.key == "C38U.SI":
        from .providers.sg_reit import observe
        return observe(repo.cache)
    if company.is_reit:
        from .providers.reit import ReitProvider
        return ReitProvider(repo.cache).load(company).to_dict()
    history = repo.load_company(company)
    payload = history.to_dict()
    if company.yahoo in repo.quotes.traces:
        repo.quotes.disclose(company.yahoo, history.current_price_date, "目标", history.source_notes,
                             has_tsr=history.tsr is not None)
        payload["caveats"].extend(repo.quotes.notices)
    return payload


def build_bundle(
    target_key: str | Company,
    settings: Settings,
    *,
    explicit_peers: list[str] | None = None,
    auto_peers: list[Company] | None = None,
    overrides: dict[str, float] | None = None,
    driver_overrides: dict[str, float] | None = None,
    export_profile: dict | None = None,
) -> ReportBundle:
    from .providers.reit import reit_candidate
    from .usability import POLICY
    from .providers.etf_holdings import FUNDS, history as holdings_history, uses_holdings
    if isinstance(target_key, str) and (reit_candidate(target_key) or target_key.upper() in
                                        ("518660", "518660.SS", "520550", "520650", "588510", *FUNDS)):
        from .autoprovider import resolve_target
        target_key, _ = resolve_target(target_key, settings)
    if isinstance(target_key, Company) and target_key.is_reit:
        raise DataUnavailable("REIT本轮仅支持 xborder data <code>；未实现报告或估值")
    repo = ResearchRepository(settings)
    if isinstance(target_key, Company) and uses_holdings(target_key):
        from .etf_lookthrough import REFERENCE_FUNDS, build
        return build(holdings_history(target_key, repo.cache), repo.cache, settings,
                     reference=target_key.key in REFERENCE_FUNDS)
    if isinstance(target_key, Company) and target_key.key == "518660.SS":
        from .providers.gold_etf import build, history
        return build(history(target_key, repo.cache), repo.cache, settings)
    target, peers, selection_notes = repo.load_bundle(
        target_key, explicit_peers, auto_peers
    )
    price_notices = getattr(getattr(repo, "quotes", None), "notices", [])
    if target.company.key == "G3B.SI":
        from .etf_reference import build_sg
        return build_sg(target, repo.cache, settings)
    if target.company.is_etf:
        from .providers.etf_series import checked_bundle
        return checked_bundle(_build_etf_bundle(target, repo, settings, selection_notes))
    from .history_status import history_status, history_status_text
    history = history_status(target.company, target.years)
    target.source_notes["listing_history"] = history_status_text(history)
    short_history = history["history_years_available"] < 3

    # Unknown reporting currency must not be guessed (the old HK fallback used
    # HKD).  Keep the fundamental/peer data for display but stop every
    # FX-dependent price/valuation calculation.
    known_currency = (target.company.financial_currency or "").strip().upper() in cny_per_unit()
    if short_history or not known_currency or not target.fx_current:
        if export_profile is not None:
            from .export import ExportError

            raise ExportError("error", "override_not_applied", "历史期间、币种或汇率不足，无法建立指定模型")
        from .caveats import growth_caveat
        from .diagnostics import growth_diagnostics
        diagnostics = growth_diagnostics(target, require_revenue=target.company.sector != "financial")
        caveats = ([growth_caveat(target, diagnostics)] if target.company.sector != "financial"
                   and diagnostics.get("base_growth") is None else [])
        event_set = load_events(target.company.key)
        try:
            industry = build_industry_panel(target, peers, None if short_history or target.company.market == "SG" else repo.eastmoney)
        except Exception:  # noqa: BLE001 - data display must survive metadata gaps
            industry = {
                "profile": "unknown",
                "profile_label": "",
                "tier1": {},
                "tier2": {},
            }
        if short_history:
            reason = "[history_insufficient] " + history["history_note"]
        elif not known_currency:
            reason = (
                "财报币种无法识别：未做汇率折算，已暂停涉及换汇的价格/估值计算；"
                "仅展示公司资料与同行数据"
            )
        else:
            reason = (
                "固定换算口径不可用：已暂停涉及换汇的价格/估值计算；"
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
            availability_policy=POLICY,
            hurdles=settings.hurdles, forecast_years=settings.forecast_years,
            target=target,
            peers=peers,
            assumptions=Assumptions(
                sector=target.company.sector, base={}, low={}, high={}
            ),
            valuations={},
            diagnostics=diagnostics, caveats=[*price_notices, *caveats],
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
                "history_blocked": short_history,
                "scenarios": {},
            },
            cross_check={},
            valuation_basis="unavailable",
        )

    event_set = load_events(target.company.key)
    industry = build_industry_panel(target, peers, None if target.company.market == "SG" else repo.eastmoney)
    if industry.get("profile") == "holding":
        assumptions = Assumptions(target.company.sector, {}, {}, {}, diagnostics=dict(
            status="not_applicable", reason="控股回款不按合并收入增长或净利率外推"))
    else:
        assumptions = derive_assumptions(target, settings, event_set)
    if export_profile is not None:
        from .export_profile import driver_inputs

        if overrides or driver_overrides:
            raise ValueError("正式配方不能与其他覆盖混用")
        driver_overrides = driver_inputs(export_profile, industry)
    from .tech_cycle import applies as tech_applies
    if tech_applies(target.company,industry) and target.company.market=='HK' and any(
            y.cfo is None or y.capex is None or y.cfo<y.capex for y in target.years[-3:]):
        from .tech_cash_source import apply as supplement_cash
        supplement_cash(target,repo.cache)
        assumptions=derive_assumptions(target,settings,event_set)
    refusals = [c for c in assumptions.diagnostics.get("caveats", []) if c["action"] == "pause_valuation"]
    if "available_cash_fin" in (driver_overrides or {}):
        refusals = [c for c in refusals if c["code"] != "A03"]
    if refusals:
        if export_profile is not None:
            from .export import ExportError

            raise ExportError("error", "override_not_applied", " ".join(c["user_text"] for c in refusals))
        reason = " ".join(c["user_text"] for c in refusals)
        return ReportBundle(availability_policy=POLICY, target=target, peers=peers, assumptions=assumptions, valuations={},
            selection_notes=selection_notes, generated_at=date.today(), data_notes=[reason],
            risks=risks_for(target.company), model_failure=[reason],
            diagnostics=assumptions.diagnostics, caveats=[*price_notices, *assumptions.diagnostics["caveats"]],
            cache_manifest=repo.cache.manifest(), events=event_set.to_dict(),
            industry=industry,
            driver_model={"profile": industry.get("profile"), "status": "unavailable", "reason": reason, "scenarios": {}},
            valuation_basis="unavailable", hurdles=settings.hurdles, forecast_years=settings.forecast_years)
    if overrides:
        assumptions = apply_overrides(assumptions, overrides)
    sg_financial = target.company.market == "SG" and target.company.is_financial
    if not (sg_financial or overrides or driver_overrides or export_profile):
        from .sales import activate
        activate(target, industry, assumptions, settings.forecast_years)
    if sg_financial and industry.get("profile") == "generic":
        driver_model = dict(profile="generic", status="unavailable", scenarios={},
                            reason="SG 金融公司缺少可核验的金融专用模型/KPI；未使用工业 statement 路径")
    else:
        driver_model = build_driver_model(target, industry, assumptions, settings.forecast_years, overrides=driver_overrides)
        if export_profile is not None:
            from .export import ExportError

            if not driver_model or driver_model.get("status") != "ok" or driver_model["profile"] != "oil_gas":
                raise ExportError("error", "override_not_applied",
                                  (driver_model or {}).get("reason") or "未建立指定油气模型")
            driver_model["requires_specialized_model"] = True
            for scenario in driver_model["scenarios"].values():
                scenario["calibration"]["price"] = "用户指定显式期实现油价，按最近披露的实现油价折算"
    if sg_financial and industry.get("profile") == "bank" and driver_model is None:
        driver_model = dict(profile="bank", profile_label="银行", status="unavailable", scenarios={},
                            reason="银行模型入口停止：季度NIM、信用减值及平均贷款等经营 KPI 未核验；未用工业财务代理替代")
    if (driver_model or {}).get("profile") == "holding":
        for scenario, inputs in driver_model["scenarios"].items():
            setattr(assumptions, scenario, dict(inputs["drivers"]))
        assumptions.rationale = driver_model["scenarios"].get("base", {}).get("calibration", {})
    if (driver_model or {}).get("profile") == "tech_cycle":
        from dataclasses import replace

        from .tech_research import HORIZON
        settings = replace(settings, forecast_years=HORIZON)
        assumptions.fixed["forecast_years"] = HORIZON
        for scenario in ("low", "base", "high"):
            setattr(assumptions, scenario, dict(driver_model["scenarios"].get(scenario, {}).get("drivers", {})))
        assumptions.rationale = {"tech_cycle": driver_model.get("reason") or "有来源科技周期节点；不沿用历史同比混合锚"}
        assumptions.diagnostics["legacy_growth_reference"] = {
            key: assumptions.diagnostics.get(key) for key in ("base_growth", "low_growth", "high_growth")}
        assumptions.diagnostics.update(base_growth=None, low_growth=None, high_growth=None,
                                       rationale="历史增长仅供核查，tech_cycle 端点须有独立依据")

    data_notes: list[str] = []
    data_notes.extend(target.flags)
    for peer in peers:
        for flag in peer.flags:
            data_notes.append(f"同行 {peer.company.name}：{flag}")
    data_notes.extend(
        f"{key}: {value}" for key, value in target.source_notes.items()
    )
    for gate in (assumptions.diagnostics or {}).get("gates") or []:
        data_notes.append(
            "Gate " + str(gate.get("key")) + "："
            + f"{float(gate.get('raw') or 0) * 100:.1f}% → "
            + f"{float(gate.get('applied') or 0) * 100:.1f}% "
            + str(gate.get("reason") or "")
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
                        valuations[scenario].implied_discount_rate,
                    )
                    for scenario in ("low", "base", "high")
                    if scenario in (driver_model.get("projections") or {})
                    and valuations[scenario].implied_discount_rate is not None
                    and valuations[scenario].implied_discount_rate > -1
                },
            }
            sens = sensitivity(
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
            failure_reason = driver_model.get("valuation_error") or "关键财务数据不足，业务驱动估值未产生结果"
    else:
        failure_reason = str(
            driver_model.get("reason") or "关键行业经营数据不足"
        )

    if driver_model.get("status") == "growth_unmodelled":
        valuation_basis = "growth_unmodelled"
        data_notes.append(driver_model["reason"])
        model_failure = [*model_failure, driver_model["reason"]]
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
        availability_policy=POLICY,
        hurdles=settings.hurdles, forecast_years=settings.forecast_years,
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
        caveats=list(price_notices),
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
