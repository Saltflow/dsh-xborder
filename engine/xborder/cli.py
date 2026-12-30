"""Command-line interface for the cross-market research plugin."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from contextlib import redirect_stdout
from dataclasses import asdict, replace
from pathlib import Path

from . import __version__
from .autoprovider import resolve_target
from .cache import research_snapshot
from .config import Settings, resolve_peer_keys, settings_for
from .events import events_from_candidates, save_events
from .fx import cny_per_unit, in_cny
from .history import (
    capital_allocation,
    central_price_payload,
    indexed_trajectory,
    peer_metrics,
)
from .models import ReportBundle
from .pipeline import build_bundle, load_data
from .providers.ah_market import QuoteUnavailable
from .reit_errors import ReitError
from .report import render_report
from .repository import ResearchRepository
from .universe import COMPANIES, DUAL_LISTINGS


def _parse_overrides(items: list[str] | None) -> dict[str, float] | None:
    if not items:
        return None
    overrides: dict[str, float] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"--set expects key=value, got {item!r}")
        key, raw = item.split("=", 1)
        overrides[key.strip()] = float(raw)
    return overrides


def _parse_driver_overrides(items: list[str] | None) -> dict[str, float] | None:
    if not items:
        return None
    overrides: dict[str, float] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"--driver expects [scenario.]key=value, got {item!r}")
        key, raw = item.split("=", 1)
        overrides[key.strip()] = float(raw)
    return overrides


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _trajectory_payload(bundle: ReportBundle) -> dict:
    financial = bundle.target.company.is_financial
    field = "bvps" if financial else "eps"
    companies = [bundle.target, *bundle.peers]
    return {
        "metric": "BVPS" if financial else "EPS",
        "companies": [
            {
                "key": history.company.key,
                "name": history.company.name,
                "market": history.company.market,
                "points": indexed_trajectory(history, field),
            }
            for history in companies
        ],
    }


def _driver_payload(model: dict | None) -> dict:
    if not model:
        return {}
    return {
        "profile": model.get("profile"),
        "profile_label": model.get("profile_label"),
        "status": model.get("status"),
        "lookback_years": model.get("lookback_years"),
        "overrides": model.get("overrides") or [],
        "history": model.get("history") or {},
        "dcf_paths": model.get("dcf_paths") or {},
        "reason": model.get("valuation_error") or model.get("reason"),
        "scenarios": model.get("scenarios") or {},
        "inputs": model.get("inputs") or {},
        **({key:model[key] for key in ('usability','calibration_window') if key in model}),
        "reverse_dcf": model.get("reverse_dcf") or {},
        **({"growth_guard": model["growth_guard"]} if "growth_guard" in model else {}),
        "warnings": model.get("warnings") or [],
        "projections": {
            key: {
                "label": projection.label,
                "perpetual_growth": projection.perpetual_growth,
                "cash_flow_basis": projection.cash_flow_basis,
                "terminal_mode": projection.terminal_mode,
                "cash_flow_tail": [asdict(row) for row in projection.cash_flow_tail],
                "net_debt": projection.net_debt,
                "assumptions": projection.assumptions,
                "bridge": projection.bridge,
                "warnings": projection.warnings,
                "years": [
                    {
                        "year": row.year,
                        "revenue": row.revenue,
                        "net_income": row.net_income,
                        "eps": row.eps,
                        "dps": row.dps,
                        "bvps": row.bvps,
                        "fcf": row.fcf,
                        "shares": row.shares,
                        "equity": row.equity,
                    }
                    for row in projection.years
                ],
            }
            for key, projection in (model.get("projections") or {}).items()
        },
    }


def _bundle_json(bundle: ReportBundle) -> dict:
    from .basket import freeze, unavailable
    from .charts import build_charts
    from .workbench import prepare
    if bundle.target.company.is_etf:
        from .providers.etf_series import checked_bundle
        bundle = checked_bundle(bundle)
    if not bundle.workbench and bundle.driver_model and not bundle.driver_model.get("history_blocked"):
        bundle.workbench = prepare(bundle)
    return {
        "workbench": bundle.workbench,
        "position": freeze(bundle) if bundle.workbench else None,
        "position_reason": unavailable(bundle),
        "charts": build_charts(bundle),
        "schema_version": 2,
        "quality": bundle.quality,
        **({"valuation_status": bundle.quality["valuation_status"]} if bundle.target.company.key == "518660.SS" else {}),
        "engine_version": __version__,
        "currency_basis": {"mode": "fixed", "numeraire": "CNY", "cny_per_unit": dict(cny_per_unit())},
        "current_price_cny": in_cny(bundle.target.current_price, bundle.target.company.price_currency),
        "hurdles": bundle.hurdles,
        "forecast_years": bundle.forecast_years,
        "generated_at": bundle.generated_at.isoformat(),
        "debt_status": (bundle.target.latest.to_dict()["debt_status"].removeprefix("debt_")
                        if bundle.target.years else "unavailable"),
        "debt_used_by_model": bundle.debt_used_by_model,
        "target": bundle.target.to_dict(debt_used=bundle.debt_used_by_model),
        "peers": [peer.to_dict() for peer in bundle.peers],
        "assumptions": {
            "sector": bundle.assumptions.sector,
            "base": bundle.assumptions.base,
            "low": bundle.assumptions.low,
            "high": bundle.assumptions.high,
            "fixed": bundle.assumptions.fixed,
            "rationale": bundle.assumptions.rationale,
        },
        "valuations": {
            scenario: {
                "label": result.label,
                **({"valuation_gap": result.projection.bridge["valuation_gap"]}
                   if result.projection.bridge.get("valuation_gap") else {}),
                "hurdle_prices": {str(k): v for k, v in result.hurdle_prices.items()},
                "hurdle_prices_cny": {str(k): in_cny(v, result.price_currency) for k, v in result.hurdle_prices_quote.items()},
                "hurdle_prices_quote": {
                    str(k): v for k, v in result.hurdle_prices_quote.items()
                },
                "buy_price_quote": result.buy_price_quote,
                "sell_price_quote": result.sell_price_quote,
                "sensitivity_price_quote": result.sensitivity_price_quote,
                "price_currency": result.price_currency,
                "financial_currency": result.financial_currency,
                "fx_current": result.fx_current,
                "zone": result.zone,
                "distance": result.distance,
                "distance_kind": result.distance_kind,
                **({'share_sensitivity': result.share_sensitivity} if result.share_sensitivity else {}),
                "current_price": result.current_price,
                "current_price_fin": result.current_price_fin,
                "current_irr": result.current_irr,
                "implied_discount_rate": result.implied_discount_rate,
                "implied_growth": result.implied_growth,
                **({"horizon_sensitivity": result.horizon_sensitivity}
                   if result.horizon_sensitivity is not None else {}),
                "implied_roe": result.implied_roe,
                "perpetual_growth": result.projection.perpetual_growth,
                "cash_flow_basis": result.projection.cash_flow_basis,
                "cash_flow_tail": [asdict(row) for row in result.projection.cash_flow_tail],
                "net_debt": result.projection.net_debt,
                "terminal_mode": result.projection.terminal_mode,
                "reserve_life_years": result.projection.reserve_life_years,
                "reserve_start_mmboe": result.projection.reserve_start_mmboe,
                "reserve_end_mmboe": result.projection.reserve_end_mmboe,
                "assumptions": result.projection.assumptions,
                "warnings": result.warnings,
                "years": [
                    {
                        "year": year.year,
                        "revenue": year.revenue,
                        "net_income": year.net_income,
                        "eps": year.eps,
                        "dps": year.dps,
                        "bvps": year.bvps,
                        "fcf": year.fcf,
                        "shares": year.shares,
                        "equity": year.equity,
                        "roe": (year.net_income / opening.equity
                                if opening is not None and opening.equity and year.net_income is not None else None),
                    }
                    for opening, year in zip(
                        [bundle.target.latest if bundle.target.years else None, *result.projection.years[:-1]],
                        result.projection.years,
                    )
                ],
            }
            for scenario, result in bundle.valuations.items()
        },
        "selection_notes": bundle.selection_notes,
        "data_notes": bundle.data_notes,
        "risks": bundle.risks,
        "model_failure": bundle.model_failure,
        "dual_listing": bundle.dual_listing,
        "sensitivity": bundle.sensitivity,
        "events": bundle.events,
        "diagnostics": bundle.diagnostics,
        "cache_manifest": bundle.cache_manifest,
        "caveats": bundle.caveats,
        "target_metrics": (
            {} if bundle.target.company.is_etf else peer_metrics(bundle.target)
        ),
        "peer_metrics": (
            []
            if bundle.target.company.is_etf
            else [peer_metrics(peer) for peer in bundle.peers]
        ),
        "central": None if bundle.target.company.is_etf or not bundle.valuations or bundle.industry.get("profile") == "holding" else central_price_payload(bundle.target),
        "capital_allocation": None if bundle.target.company.is_etf else capital_allocation(bundle.target),
        "trajectories": (
            None if bundle.target.company.is_etf else _trajectory_payload(bundle)
        ),
        "industry": bundle.industry,
        "driver_model": _driver_payload(bundle.driver_model),
        **({k: bundle.driver_model[k] for k in ("tech_implied_growth", "price_range") if k in bundle.driver_model}
           if bundle.driver_model.get("profile") == "tech_cycle" else {}),
        "cross_check": bundle.cross_check,
        "etf_metrics": bundle.etf_metrics,
        "valuation_basis": bundle.valuation_basis,
    }


def report_result(bundle):
    """Research UI and machine export must select the same result and report."""
    from . import index_workbench
    from .export_grid import attach
    from .report import render_report
    payload = _bundle_json(bundle)
    if "quality" in payload and index_workbench.eligible(payload):
        payload = attach(index_workbench.launch(payload))
        return payload, index_workbench.markdown(payload)
    return payload, render_report(bundle)


def _quote_failure(args, exc, *, report=False):
    key = getattr(args, "resolved_key", exc.symbol)
    payload = exc.failure(key)
    serialized = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    outputs = []
    if report:
        out = Path(args.out) if args.out else Settings().report_dir / f"{key.replace('.', '_')}.md"
        outputs.append((out, f"# {key} 已暂停估价\n\n{payload['message']}\n"))
    destination = getattr(args, "json", None) or getattr(args, "json_out", None)
    if destination:
        outputs.append((Path(destination), serialized))
    for path, body in outputs:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        except OSError as error:
            print(f"未能清除 {path} 的旧输出，请勿使用该文件（{error}）", file=sys.stderr)
    print(serialized)
    print(payload["message"], file=sys.stderr)
    return 1


@research_snapshot()
def cmd_report(args: argparse.Namespace) -> int:
    from .cache import DataUnavailable
    try:
        return _report(args)
    except QuoteUnavailable as exc:
        return _quote_failure(args, exc, report=True)
    except (DataUnavailable, ValueError, KeyError, TypeError, IndexError) as exc:
        # A failed quote can precede construction of a holdings bundle.
        from .etf_lookthrough import REFERENCE, REFERENCE_FUNDS
        symbol = args.company.strip().upper()
        key = symbol if "." in symbol else symbol + ".SS"
        if key not in REFERENCE_FUNDS and key != "G3B.SI":
            raise
        reason = f"{key} 参考估值失败，已暂停估价，不沿用旧结果。{exc}"
        basis, code = ("sti_distribution", "sti_unavailable") if key == "G3B.SI" else (REFERENCE, "holdings_unavailable")
        failure = dict(ok=False, status="error", code=code, message=reason,
                       target=dict(company=key), valuation_basis="unavailable", valuations={}, etf_metrics={},
                       quality=dict(grade="C", status="limited", reference=True, reference_basis=basis,
                                    reason=reason, missing=[reason]))
        out = Path(args.out) if args.out else Settings().report_dir / f"{key.replace('.', '_')}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f"# {key} 参考估值 C\n\n{reason}\n", encoding="utf-8")
        if args.json:
            path = Path(args.json)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(failure, ensure_ascii=False), encoding="utf-8")
        print(f"ERROR: {reason}", file=sys.stderr)
        return 1


def _report(args: argparse.Namespace) -> int:
    settings = settings_for(
        history_years=args.history_years,
        forecast_years=args.forecast_years,
        buy_hurdle=args.buy_hurdle,
        sell_hurdle=args.sell_hurdle,
        sensitivity_hurdle=args.sensitivity_hurdle,
        offline=args.offline,
        force_refresh=args.refresh,
        verbose=args.verbose,
        report_dir=Path(args.out).parent if args.out else None,
    )
    _configure_logging(args.verbose)
    # Explicit workbench inputs still request the original models, never a reference fallback.
    requested = args.company.strip().upper()
    expected = {"508091": "508091.SS", "508091.SS": "508091.SS", "BRK.B": "BRK-B", "BRK-B": "BRK-B"}
    if requested in expected and getattr(args, "residual_per_unit", None) is None and not any(
            getattr(args, k, None) for k in ("assumptions", "growth_from_quarters", "peers", "set", "driver", "tech_inputs")):
        from .cache import DataUnavailable
        from .fund_coverage import coverage_text
        from .reference_report import load_reference, render
        key = expected[requested]
        try:
            company, _ = resolve_target(args.company, settings)
            if company.key != key:
                raise ValueError("证券身份冲突")
        except (DataUnavailable, ValueError) as exc:
            result = load_reference(args, key, settings, failure=str(exc))
        else:
            result = load_reference(args, key, settings, company=company)
        out = Path(args.out) if args.out else settings.report_dir / f"{key.replace('.', '_')}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(result), encoding="utf-8")
        if args.json:
            path = Path(args.json)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        print(f"report: {out}\n{coverage_text(result['quality'])}")
        return 0 if result["scenarios"] else 1
    company, auto_peers = resolve_target(args.company, settings)
    args.resolved_key = company.key
    if company.is_reit:
        if company.key == "C38U.SI":
            from .sg_reit import load
            from .sg_reit import report as render_reit_report
            payload = load(args)
        else:
            from .reit_report import render_reit_report
            from .reit_workbench import load
            payload = load(args, company)
        out = Path(args.out) if args.out else settings.report_dir / f"{company.key.replace('.', '_')}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_reit_report(payload), encoding="utf-8")
        if args.json:
            target = Path(args.json)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        print(f"report: {out}\nREIT {payload['code']} | {payload['status']}")
        if company.key == "C38U.SI":
            from .fund_coverage import coverage_text
            print(coverage_text(payload["quality"]))
        return 0
    explicit = resolve_peer_keys(args.peers) if args.peers else None
    if getattr(args, "tech_inputs", None):
        from dataclasses import replace
        inputs = json.loads(Path(args.tech_inputs).read_text(encoding="utf-8"))
        company = replace(company, identity_metadata={**company.identity_metadata, "tech_cycle": inputs})
    overrides = _parse_overrides(args.set)
    driver_overrides = _parse_driver_overrides(args.driver)
    bundle = build_bundle(
        company,
        settings,
        explicit_peers=explicit,
        auto_peers=auto_peers,
        overrides=overrides,
        driver_overrides=driver_overrides,
    )
    payload, markdown = report_result(bundle)
    json_text = (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
                 if args.json else None)
    out_path = (
        Path(args.out)
        if args.out
        else settings.report_dir / f"{company.key.replace('.', '_')}.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown, encoding="utf-8")
    print(f"report: {out_path}")
    if args.json:
        json_path = Path(args.json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json_text, encoding="utf-8")
        print(f"json:   {json_path}")
    if payload.get("research", {}).get("capability") == "scenario_grid":
        print(f"{company.key} {payload['workbench']['model']['name']} "
              f"{bundle.hurdles['buy']:.1%} 现值 {payload['valuations']['base']['buy_price_quote']:.4f} 元/份")
        return 0
    base = bundle.valuations.get("base")
    if company.key in ("518660.SS", "520550.SS", "520650.SS", "588510.SS"):
        from .fund_coverage import coverage_text
        print(coverage_text(bundle.quality))
        return 0
    if company.is_etf and company.market in {"US", "SG"}:
        print(f"{company.key} {company.price_currency}/份，覆盖 {bundle.quality['grade']}，{bundle.quality['reason']}")
        if base is None:
            return 0
    current = bundle.target.current_price
    for caveat in bundle.caveats:
        if caveat.get("code") in ("T01", "AH_SOURCE", "AH_SKIP"):
            print(caveat["user_text"])
    if bundle.valuation_basis == "growth_unmodelled":
        print(f"{bundle.target.company.name}: growth_unmodelled；" + bundle.driver_model["tech_implied_growth"]["conclusion"])
        print("需要补充：" + "、".join(bundle.driver_model["growth_guard"]["required_data"]))
        return 0
    if base is None:
        reason = ""
        if isinstance(bundle.driver_model, dict):
            reason = str(bundle.driver_model.get("valuation_error") or bundle.driver_model.get("reason") or "")
        print(
            f"{bundle.target.company.name}: current={current:.2f} "
            f"未估值（行业模型不可用：{reason or '关键经营数据不足'}；"
            "已停止估值，未用通用模型替代）"
        )
        return 0
    buy = base.buy_price_quote
    if bundle.valuation_basis in ("statement_proxy", "core_estimate"):
        print(f"{company.key} 降级参考，未生成买卖判断。{bundle.hurdles['buy']:.1%} 现值 {buy} {company.price_currency}")
        return 0
    distance_key = {"drop": "need_drop", "margin": "below_buy"}.get(base.distance_kind)
    distance = f"{distance_key}={base.distance:.1%}" if distance_key and base.distance is not None else ""
    display_buy = f"{buy:.2f}" if buy is not None else "—"
    if bundle.valuation_basis == "pre_listing_appraisal":
        issue = f"{base.sell_price_quote:.2f}" if base.sell_price_quote is not None else "—"
        print(
            f"{bundle.target.company.name}: current={current:.2f} "
            f"appraisal={display_buy} issue={issue} (交易口径)"
        )
    else:
        scope = "distribution_pv" if base.projection.terminal_mode == "coal_finite" and base.projection.cash_flow_basis == "dps" else "buy"
        print(f"{bundle.target.company.name}: current={current:.2f} "
              f"{settings.buy_hurdle * 100:g}%_{scope}={display_buy} {distance}")
        if base.horizon_sensitivity:
            print(base.horizon_sensitivity["basis"])
    return 0


@research_snapshot()
def cmd_peers(args: argparse.Namespace) -> int:
    settings = settings_for(
        history_years=args.history_years,
        offline=args.offline,
        force_refresh=args.refresh,
        verbose=args.verbose,
    )
    _configure_logging(args.verbose)
    company, auto_peers = resolve_target(args.company, settings)
    args.resolved_key = company.key
    repo = ResearchRepository(settings)
    target, peers, notes = repo.load_bundle(company, auto_peers=auto_peers)
    print(f"Target: {target.company.name} ({target.company.key})")
    for notice in repo.quotes.notices:
        if notice["code"] == "AH_SOURCE":
            print(notice["user_text"])
    for note in notes:
        print(f"- {note}")
    print("")
    for history in [target, *peers]:
        metrics = peer_metrics(history)
        if history.company.market in {"US", "SG"}:
            print(f"{history.company.key}: {history.source_notes.get('financial_history', '')}")
            print(f"  财务来源：{history.source_notes.get('url', '')}")
            if history.company.identity_metadata.get("peer_evidence"):
                print(f"  同行依据：{history.source_notes.get('peer_selection', '')}")
            if history.source_notes.get("security_type_note"):
                print(f"  {history.source_notes['security_type_note']}")
            for flag in history.flags:
                print(f"  {flag}")
        def metric(key, spec, suffix=""):
            value = metrics[key]
            return format(value, spec) + suffix if value is not None else "—"

        print(f"{history.company.name:12s} {history.company.market:2s} "
              f"rev_cagr={metric('revenue_cagr', '+.2%')} "
              f"roe={metric('avg_roe', '.1%')} pe={metric('current_pe', '.1f', 'x')} "
              f"pb={metric('current_pb', '.2f', 'x')} tsr={metric('tsr', '+.1%')}")
    return 0


@research_snapshot()
def cmd_data(args: argparse.Namespace) -> int:
    settings = settings_for(
        history_years=args.history_years,
        offline=args.offline,
        force_refresh=args.refresh,
        verbose=args.verbose,
    )
    _configure_logging(args.verbose)
    company, _ = resolve_target(args.company, settings)
    args.resolved_key = company.key
    payload = load_data(company, settings)
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        print(f"json: {path}")
        for notice in payload.get("caveats", []):
            if notice["code"] == "AH_SOURCE":
                print(notice["user_text"])
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


def cmd_events_import(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.json).read_text(encoding="utf-8-sig"))
    rows = payload.get("events") if isinstance(payload, dict) else payload
    rows = [row for row in (rows or []) if isinstance(row, dict)]
    event_set = events_from_candidates(args.company, rows)
    rejected = len(rows) - len(event_set.events)
    if not event_set.events:
        print(
            f"ERROR: 0 events accepted; existing file was not changed "
            f"({rejected} rejected)",
            file=sys.stderr,
        )
        return 2
    path = save_events(
        event_set,
        Path(args.out) if args.out else None,
        merge=not args.replace,
    )
    print(f"events: {path} ({len(event_set.events)} accepted, {rejected} rejected)")
    for flag in event_set.flags():
        print(f"- {flag}")
    return 2 if rejected else 0


def cmd_list(_: argparse.Namespace) -> int:
    print("Companies:")
    for key, company in COMPANIES.items():
        print(f"  {key:12s} {company.name:12s} {company.sector:10s} {company.market}")
    print("\nDual listings:")
    for key, info in DUAL_LISTINGS.items():
        print(f"  {key:12s} <-> {info['key']:12s} {info['name']}")
    return 0


def cmd_recalculate(args):
    import sys

    from .workbench import calculate
    raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
    request = json.loads(raw)
    if args.command == "portfolio" or request.get("action") == "portfolio":
        from .basket import compare, report
        result = compare(request)
        Path(args.json).write_text(json.dumps({"portfolio": result}, ensure_ascii=False,
                                            allow_nan=False), encoding="utf-8")
        Path(args.out).write_text(report(result), encoding="utf-8")
        return 0
    result = calculate(request)
    if isinstance(result, dict) and result.get("instrument_type") == "reit":
        from .reit_report import attach_growth_provenance, render_reit_report
        result = attach_growth_provenance(result, request)
        payload, markdown = result, render_reit_report(result)
    elif isinstance(result, dict) and result.get("instrument_type") == "etf":
        from .index_workbench import markdown as index_markdown
        payload, markdown = result, index_markdown(result)
    elif isinstance(result, dict):
        payload, markdown = {"defaults": result}, ""
    else:
        payload, markdown = _bundle_json(result), render_report(result)
    Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    Path(args.out).write_text(markdown, encoding="utf-8")
    return 0


@research_snapshot()
def cmd_identity(args: argparse.Namespace) -> int:
    """Inspect US/SG identity without triggering peers, financials or valuation."""
    from .cache import Cache
    from .identity import identity_payload
    from .providers.sg import resolve_sg
    from .providers.us import USResolutionError, resolve_us

    cache = Cache(offline=args.offline, force=args.refresh)
    try:
        resolver = resolve_sg if args.company.strip().upper().endswith(".SI") else resolve_us
        from .providers.overseas_etf import FUNDS, resolve
        if args.company.strip().upper() in FUNDS:
            resolver = resolve
        company = resolver(args.company, cache)
        result = dict(status="ok", identity=identity_payload(company))
    except USResolutionError as exc:
        result = dict(status="error", code=exc.code, reason=str(exc), identity=exc.identity)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 2


@research_snapshot()
def cmd_reit(args) -> int:
    from .reit_workbench import load

    _configure_logging(args.verbose)
    if args.company.strip().upper() == "C38U.SI":
        from .sg_reit import load
    payload = load(args)
    output = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)
    print(f"REIT {payload['code']} | {payload['as_of']} | {payload['status']} | P={payload['price']}", file=sys.stderr)
    if payload["code"] == "C38U.SI":
        from .fund_coverage import coverage_text
        print(coverage_text(payload["quality"]), file=sys.stderr)
        return 0
    trend = payload["growth_estimate"]
    print(f"  growth_estimate: {trend['growth_value']} | n={trend['sample_size']} | {trend['confidence']} | {trend['reason'] or trend['method']}", file=sys.stderr)
    if trend.get("confidence_downgraded"):
        print(f"    {trend['confidence_reason']}: {trend['base_confidence']} -> {trend['confidence']}", file=sys.stderr)
    for item in trend.get("unclassified_adjustments", []):
        print(f"    unclassified_adjustment {item['period_end']}: 未拆分金额 {item.get('amount')} 元；不因调整而排除环比", file=sys.stderr)
    print(f"    median={trend['median_annualized']} geometric={trend['geometric_annualized']} difference={trend['annualized_difference']} | usable_for_baseline={trend['usable_for_baseline']} | {trend['baseline_block_reason']}", file=sys.stderr)
    for key, scenario in trend["scenarios"].items():
        path = scenario.get("lifecycle") or {}
        print(f"    {key}: IRR={path.get('irr')} | {path.get('hurdle_prices')} | {scenario['status']}", file=sys.stderr)
    print(f"  residual_sensitivity [assumption]: {payload['residual_sensitivity']['note']}", file=sys.stderr)
    for tier, scenario in payload["residual_sensitivity"]["scenarios"].items():
        path = scenario.get("lifecycle") or {}
        print(f"  residual_sensitivity {tier}% [assumption]: IRR={path.get('irr')} | {path.get('hurdle_prices')} | {scenario.get('reason', '')}", file=sys.stderr)
    for name, item in payload["income"].items():
        print(f"  {name}: rate={item['rate']} [{item['status']}] {item['period_start']}..{item['period_end']}", file=sys.stderr)
    for name in ("lifecycle", "five_year"):
        item = payload[name]
        print(f"  {name}: IRR={item['irr']} | {item.get('hurdle_prices')} | {item.get('reason', item['status'])}", file=sys.stderr)
        if item.get("cash_summary"):
            print(f"    cash_summary={item['cash_summary']}", file=sys.stderr)
    values = payload["assumptions"]
    print(f"  研究假设: growth={values.get('growth')}, payout={values.get('payout')}, exit_discount={values.get('exit_discount_rate')}, schedule={values.get('payment_schedule')}", file=sys.stderr)
    for key, scenarios in payload.get("sensitivity", {}).items():
        for value, scenario in scenarios.items():
            print(f"  sensitivity {key}={value}: lifecycle={scenario['lifecycle']['irr']}, five_year={scenario['five_year']['irr']}", file=sys.stderr)
    print(f"  term_rule={values['_disclosure']['term_rule']}", file=sys.stderr)
    for key, scenario in payload.get("term_scenarios", {}).items():
        print(f"  term {key}: {scenario.get('horizon')} | {scenario['status']} | {scenario['reason']}", file=sys.stderr)
        for name in ("lifecycle", "five_year"):
            path = scenario.get(name, {})
            print(f"    {name}: IRR={path.get('irr')} | {path.get('hurdle_prices')}", file=sys.stderr)
    return 0


class HurdleOverride(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)
        namespace.hurdle_overrides = {**getattr(namespace, "hurdle_overrides", {}), self.dest: values}


class _ExportParser(argparse.ArgumentParser):
    def error(self, message):
        from .export import ExportError

        code = "invalid_profile" if "--profile:" in message else "invalid_request"
        raise ExportError("error", code, message)


def _profile_file(path):
    from decimal import Decimal

    from .export import ExportError, _unique_object

    def finite_float(token):
        value = float(token)
        if Decimal(str(value)) != Decimal(token):
            raise ValueError("配方数值溢出或精度丢失")
        return value

    try:
        data = Path(path).read_text(encoding="utf-8-sig")
        profile = json.loads(data, object_pairs_hook=_unique_object, parse_float=finite_float)
        if not isinstance(profile, dict):
            raise ValueError("配方须为 JSON 对象")
        return profile
    except (OSError, ValueError, ArithmeticError, RecursionError, ExportError) as exc:
        raise ExportError("error", "invalid_profile", f"无法读取有效配方：{exc}") from exc


def _export_capabilities(args):
    from .export_contract import capabilities

    print(json.dumps(capabilities(), ensure_ascii=False, allow_nan=False))
    return 0


def build_parser(*, parser_class=argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser = parser_class(
        prog="xborder",
        description="Cross-market 7-year peer comparison and hurdle-rate valuation.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    export_cmd = sub.add_parser("export", help="export one verified research package", allow_abbrev=False)
    export_cmd.add_argument("symbol")
    export_cmd.add_argument("--json", required=True, action="append", metavar="envelope.json")
    export_cmd.add_argument("--out", required=True, action="append", metavar="report.md")
    export_cmd.add_argument("--profile", action="append", metavar="FILE", help="xborder.profile/1 JSON")
    sub.add_parser("export-capabilities", help="print profile capabilities and schemas without acquisition").set_defaults(
        func=_export_capabilities)
    mode = export_cmd.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="count", default=0)
    mode.add_argument("--refresh", action="count", default=0)

    identity = sub.add_parser("identity", help="resolve US/SG identity and industry only; SG requires .SI")
    identity.add_argument("company")
    identity.add_argument("--offline", action="store_true")
    identity.add_argument("--refresh", action="store_true")
    identity.set_defaults(func=cmd_identity)

    options = sub.add_parser("options", help="ETF options research and sampled valuations")
    options.add_argument("operation", nargs="?", choices=["chain", "screen", "backtest", "value", "roll", "protect", "batch"])
    options.add_argument("symbol", nargs="?")
    options.add_argument("--input", help="dated request JSON or - for stdin")
    options.add_argument("--out", required=True)
    options.add_argument("--json", required=True)
    def option_research(args):
        from .options import command
        return command(args)
    options.set_defaults(func=option_research)

    recalc = sub.add_parser("recalculate", help="offline valuation on a fixed snapshot")
    recalc.add_argument("--input", required=True, help="recipe JSON path, or - for stdin")
    recalc.add_argument("--out", required=True)
    recalc.add_argument("--json", required=True)
    recalc.set_defaults(func=cmd_recalculate)

    portfolio = sub.add_parser("portfolio", help="compare a portfolio of priced positions offline")
    portfolio.add_argument("--input", required=True, help="portfolio JSON or - for stdin")
    portfolio.add_argument("--out", required=True)
    portfolio.add_argument("--json", required=True)
    portfolio.set_defaults(func=cmd_recalculate)

    report = sub.add_parser("report", help="generate a Markdown research report")
    report.add_argument("company", help="e.g. 601088, 600036, D05.SI, 8306.T")
    report.add_argument("--peers", help="explicit comma-separated peer keys")
    report.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        help="override a base assumption, e.g. --set perpetual_growth=0.02 --set payout=0.7",
    )
    report.add_argument(
        "--driver",
        action="append",
        metavar="[SCENARIO.]KEY=VALUE",
        help="override driver, e.g. --driver base.price_factor=1.0 --driver volume_growth=0.02",
    )
    report.add_argument("--out", help="Markdown output path")
    report.add_argument("--json", help="optional JSON output path")
    report.add_argument("--tech-inputs", help="three-scenario sourced technology assumptions JSON")
    report.add_argument("--assumptions", help="REIT research assumptions JSON")
    report.add_argument("--growth-from-quarters", action="store_true", help="REIT: use disclosed quarterly DPU trend as baseline growth")
    report.add_argument("--residual-per-unit", type=float, help="REIT terminal appraisal sensitivity basis, yuan/unit")
    report.add_argument("--history-years", type=int, default=Settings.history_years)
    report.add_argument("--forecast-years", type=int, default=Settings.forecast_years)
    for role in ("buy", "sell", "sensitivity"):
        report.add_argument(f"--{role}-hurdle", type=float, action=HurdleOverride, default=getattr(Settings, role + "_hurdle"))
    report.add_argument("--offline", action="store_true")
    report.add_argument("--refresh", action="store_true")
    report.add_argument("--verbose", action="store_true")
    report.set_defaults(func=cmd_report)

    peers = sub.add_parser("peers", help="show auto-selected peers and headline metrics")
    peers.add_argument("company")
    peers.add_argument("--history-years", type=int, default=7)
    peers.add_argument("--offline", action="store_true")
    peers.add_argument("--refresh", action="store_true")
    peers.add_argument("--verbose", action="store_true")
    peers.set_defaults(func=cmd_peers)

    data = sub.add_parser("data", help="dump normalized seven-year JSON for one company")
    data.add_argument("company")
    data.add_argument("--json-out")
    data.add_argument("--history-years", type=int, default=7)
    data.add_argument("--offline", action="store_true")
    data.add_argument("--refresh", action="store_true")
    data.add_argument("--verbose", action="store_true")
    data.set_defaults(func=cmd_data)

    reit = sub.add_parser("reit", help="REIT cash-income measures and finite-rights valuation JSON")
    reit.add_argument("company")
    for role in ("buy", "sell", "sensitivity"):
        reit.add_argument(f"--{role}-hurdle", type=float, action=HurdleOverride, default=getattr(Settings, role + "_hurdle"))
    reit.add_argument("--assumptions", help="sourced economic assumptions JSON; missing evidence blocks IRR")
    reit.add_argument("--json-out")
    reit.add_argument("--growth-from-quarters", action="store_true", help="use disclosed quarterly DPU trend as baseline growth")
    reit.add_argument("--residual-per-unit", type=float, help="terminal appraisal sensitivity basis, yuan/unit")
    reit.add_argument("--offline", action="store_true")
    reit.add_argument("--refresh", action="store_true")
    reit.add_argument("--verbose", action="store_true")
    reit.set_defaults(func=cmd_reit)

    events = sub.add_parser(
        "events-import",
        help="validate Agent/analyst JSON candidates and write a structured event file",
    )
    events.add_argument("company", help="company key, e.g. 600750.SS")
    events.add_argument("json", help="JSON file containing an events array")
    events.add_argument("--out", help="event directory (default: user state dir)")
    events.add_argument(
        "--replace",
        action="store_true",
        help="replace the user event file instead of merging by event_id",
    )
    events.set_defaults(func=cmd_events_import)

    listing = sub.add_parser("list", help="list the curated universe")
    listing.set_defaults(func=cmd_list)
    return parser


def _export_main(argv):
    from .export import ExportError, ExportRequest, _failure, _preflight, export

    try:
        args = build_parser(parser_class=_ExportParser).parse_args(argv)
        if (len(args.json) != 1 or len(args.out) != 1 or len(args.profile or []) > 1
                or args.offline > 1 or args.refresh > 1):
            raise ExportError("error", "invalid_request", "导出参数不得重复")
        request = ExportRequest(args.symbol, args.json[0], args.out[0],
                                offline=bool(args.offline), refresh=bool(args.refresh))
        if args.profile:
            _preflight(request)
            request = replace(request, profile=_profile_file(args.profile[0]))
        with redirect_stdout(sys.stderr):
            result = export(request)
    except ExportError as exc:
        result = _failure(exc)
    print(json.dumps(result.receipt, ensure_ascii=False, allow_nan=False))
    return result.exit_code


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "export":
        return _export_main(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except QuoteUnavailable as exc:
        return _quote_failure(args, exc)
    except ReitError as exc:
        payload = exc.to_dict()
        serialized = json.dumps(payload, ensure_ascii=False)
        destination = getattr(args, "json", None) or getattr(args, "json_out", None)
        if destination:
            path = Path(destination)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(serialized, encoding="utf-8")
        print(serialized)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        logging.getLogger(__name__).exception("report failed")
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
