"""Command-line interface for the cross-market research plugin."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .autoprovider import resolve_target
from .config import Settings, resolve_peer_keys, settings_for
from .events import events_from_candidates, save_events
from .fx import cny_per_unit, in_cny
from .history import central_price_payload, indexed_trajectory, peer_metrics
from .models import ReportBundle
from .pipeline import build_bundle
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
    from .charts import build_charts
    from .workbench import prepare
    if not bundle.workbench and bundle.driver_model:
        bundle.workbench = prepare(bundle)
    return {
        "workbench": bundle.workbench,
        "charts": build_charts(bundle),
        "schema_version": 2,
        "engine_version": __version__,
        "currency_basis": {"mode": "fixed", "numeraire": "CNY", "cny_per_unit": dict(cny_per_unit())},
        "current_price_cny": in_cny(bundle.target.current_price, bundle.target.company.price_currency),
        "hurdles": bundle.hurdles,
        "forecast_years": bundle.forecast_years,
        "generated_at": bundle.generated_at.isoformat(),
        "target": bundle.target.to_dict(),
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
        "target_metrics": (
            {} if bundle.target.company.is_etf else peer_metrics(bundle.target)
        ),
        "peer_metrics": (
            []
            if bundle.target.company.is_etf
            else [peer_metrics(peer) for peer in bundle.peers]
        ),
        "central": None if bundle.target.company.is_etf else central_price_payload(bundle.target),
        "trajectories": (
            None if bundle.target.company.is_etf else _trajectory_payload(bundle)
        ),
        "industry": bundle.industry,
        "driver_model": _driver_payload(bundle.driver_model),
        "cross_check": bundle.cross_check,
        "etf_metrics": bundle.etf_metrics,
        "valuation_basis": bundle.valuation_basis,
    }


def cmd_report(args: argparse.Namespace) -> int:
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
    company, auto_peers = resolve_target(args.company, settings)
    explicit = resolve_peer_keys(args.peers) if args.peers else None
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
    payload = _bundle_json(bundle)
    markdown = render_report(bundle)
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
    base = bundle.valuations.get("base")
    current = bundle.target.current_price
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


def cmd_peers(args: argparse.Namespace) -> int:
    settings = settings_for(
        history_years=args.history_years,
        offline=args.offline,
        force_refresh=args.refresh,
        verbose=args.verbose,
    )
    _configure_logging(args.verbose)
    company, auto_peers = resolve_target(args.company, settings)
    repo = ResearchRepository(settings)
    target, peers, notes = repo.load_bundle(company, auto_peers=auto_peers)
    print(f"Target: {target.company.name} ({target.company.key})")
    for note in notes:
        print(f"- {note}")
    print("")
    for history in [target, *peers]:
        metrics = peer_metrics(history)
        print(
            f"{history.company.name:12s} {history.company.market:2s} "
            f"rev_cagr={metrics['revenue_cagr'] or 0:+.2%} "
            f"roe={metrics['avg_roe'] or 0:.1%} "
            f"pe={metrics['current_pe'] or 0:.1f}x pb={metrics['current_pb'] or 0:.2f}x "
            f"tsr={metrics['tsr'] or 0:+.1%}"
        )
    return 0


def cmd_data(args: argparse.Namespace) -> int:
    settings = settings_for(
        history_years=args.history_years,
        offline=args.offline,
        force_refresh=args.refresh,
        verbose=args.verbose,
    )
    _configure_logging(args.verbose)
    company, _ = resolve_target(args.company, settings)
    repo = ResearchRepository(settings)
    history = repo.load_company(company)
    payload = history.to_dict()
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        print(f"json: {path}")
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
    result = calculate(request)
    if isinstance(result, dict):
        payload, markdown = {"defaults": result}, ""
    else:
        payload, markdown = _bundle_json(result), render_report(result)
    Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    Path(args.out).write_text(markdown, encoding="utf-8")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xborder",
        description="Cross-market 7-year peer comparison and hurdle-rate valuation.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    recalc = sub.add_parser("recalculate", help="offline valuation on a fixed snapshot")
    recalc.add_argument("--input", required=True, help="recipe JSON path, or - for stdin")
    recalc.add_argument("--out", required=True)
    recalc.add_argument("--json", required=True)
    recalc.set_defaults(func=cmd_recalculate)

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
    report.add_argument("--history-years", type=int, default=Settings.history_years)
    report.add_argument("--forecast-years", type=int, default=Settings.forecast_years)
    report.add_argument("--buy-hurdle", type=float, default=Settings.buy_hurdle)
    report.add_argument("--sell-hurdle", type=float, default=Settings.sell_hurdle)
    report.add_argument("--sensitivity-hurdle", type=float, default=Settings.sensitivity_hurdle)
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


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        logging.getLogger(__name__).exception("report failed")
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
