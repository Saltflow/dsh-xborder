"""Command-line interface for the cross-market research plugin."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .autoprovider import resolve_target
from .config import settings_for
from .events import events_from_candidates, save_events
from .history import central_price_series, indexed_trajectory, peer_metrics
from .models import ReportBundle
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


def _central_payload(history) -> dict:
    points = central_price_series(history)
    latest = history.latest
    per_share = latest.bvps if history.company.is_financial else latest.eps
    rolling = points[-1]["rolling_multiple"] if points else None
    central_fin = rolling * per_share if rolling and per_share else None
    central_quote = (
        central_fin / history.fx_current
        if central_fin is not None and history.fx_current
        else None
    )
    return {
        "label": "PB" if history.company.is_financial else "PE",
        "points": points,
        "current": {
            "year": history.current_price_date.isoformat(),
            "price": history.current_price,
            "multiple": (history.current_price_fin / per_share if per_share else None),
            "rollingMultiple": rolling,
            "centralPrice": central_quote,
            "centralPriceFin": central_fin,
        },
    }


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
        "reason": model.get("reason"),
        "scenarios": model.get("scenarios") or {},
        "warnings": model.get("warnings") or [],
        "projections": {
            key: {
                "label": projection.label,
                "terminal_value": projection.terminal_value,
                "terminal_multiple": projection.terminal_multiple,
                "terminal_basis": projection.terminal_basis,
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
    return {
        "schema_version": 2,
        "engine_version": __version__,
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
                "implied_growth": result.implied_growth,
                "implied_exit_multiple": result.implied_exit_multiple,
                "implied_roe": result.implied_roe,
                "terminal_value": result.projection.terminal_value,
                "terminal_basis": result.projection.terminal_basis,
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
                    }
                    for year in result.projection.years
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
        "heatmap": bundle.heatmap,
        "events": bundle.events,
        "diagnostics": bundle.diagnostics,
        "cache_manifest": bundle.cache_manifest,
        "target_metrics": peer_metrics(bundle.target),
        "peer_metrics": [peer_metrics(peer) for peer in bundle.peers],
        "central": _central_payload(bundle.target),
        "trajectories": _trajectory_payload(bundle),
        "industry": bundle.industry,
        "driver_model": _driver_payload(bundle.driver_model),
        "cross_check": bundle.cross_check,
        "valuation_basis": bundle.valuation_basis,
    }


def cmd_report(args: argparse.Namespace) -> int:
    from .research_report import execute

    return execute(args)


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
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"json: {path}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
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


def cmd_identity(args):
    from .identity import identity_payload

    company, _ = resolve_target(
        args.company, settings_for(force_refresh=True), include_peers=False
    )
    print(json.dumps(identity_payload(company), ensure_ascii=False))
    return 0


def cmd_document(args):
    from .documents import fetch_pdf

    print(json.dumps(fetch_pdf(args.url), ensure_ascii=False))
    return 0


def cmd_market(args):
    company, _ = resolve_target(
        args.company, settings_for(force_refresh=True), include_peers=False
    )
    repo = ResearchRepository(settings_for(force_refresh=True))
    chart = repo.yahoo.chart(company.yahoo, range_="1mo")
    fx = repo.yahoo.fx_rate(
        company.price_currency, company.financial_currency, chart.current_date
    )
    print(
        json.dumps(
            {
                "ticker": company.key,
                "price": chart.current_price,
                "date": chart.current_date.isoformat(),
                "fx_quote_to_fin": fx,
                "financial_currency": company.financial_currency,
                "url": "https://finance.yahoo.com/quote/" + company.yahoo,
                "manifest": repo.cache.manifest(),
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_contract(args):
    from .contract import contract

    print(json.dumps(contract(), ensure_ascii=False))
    return 0


def cmd_structured(args):
    """Reuse existing financial providers without any model/valuation fallback."""
    from datetime import date

    settings = settings_for(force_refresh=True)
    company, _ = resolve_target(args.company, settings, include_peers=False)
    repo = ResearchRepository(settings)
    rows, notes = repo._primary_fundamentals(company)
    manifest = repo.cache.manifest()
    if not rows or any(
        item.get("stale") or item.get("refresh_failed") for item in manifest
    ):
        raise ValueError("fresh structured financial observations unavailable")
    print(
        json.dumps(
            {
                "ticker": company.key,
                "financial_currency": company.financial_currency,
                "retrieved_at": date.today().isoformat(),
                "observations": [
                    row.to_dict()
                    for row in sorted(
                        rows, key=lambda row: row.period_end, reverse=True
                    )[:7]
                ],
                "source_notes": notes,
                "manifest": manifest,
                "basis": "provider-normalized observations; retain flags and derived ratios; not a primary business or restructuring report",
            },
            ensure_ascii=False,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xborder",
        description="Cross-market 7-year peer comparison and hurdle-rate valuation.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    identity = sub.add_parser("identity", help="resolve issuer and selected listing")
    identity.add_argument("company")
    identity.set_defaults(func=cmd_identity)
    market = sub.add_parser("market", help="retrieve the selected listing quote and FX")
    market.add_argument("company")
    market.set_defaults(func=cmd_market)
    structured = sub.add_parser(
        "structured", help="retrieve normalized financial provider observations"
    )
    structured.add_argument("company")
    structured.set_defaults(func=cmd_structured)
    document = sub.add_parser("document", help="retrieve a public report PDF")
    document.add_argument("url")
    document.set_defaults(func=cmd_document)
    contract = sub.add_parser(
        "research-contract", help="print structured research input contract"
    )
    contract.set_defaults(func=cmd_contract)
    report = sub.add_parser("report", help="generate a Markdown research report")
    report.add_argument("company", help="e.g. 601088, 600036, D05.SI, 8306.T")
    report.add_argument(
        "--research-input", help="validated evidence and annual-path context JSON"
    )
    report.add_argument("--peers", help="explicit comma-separated peer keys")
    report.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        help="override a base assumption, e.g. --set terminal_pe=10 --set payout=0.7",
    )
    report.add_argument(
        "--driver",
        action="append",
        metavar="[SCENARIO.]KEY=VALUE",
        help="override driver, e.g. --driver base.price_factor=1.0 --driver volume_growth=0.02",
    )
    report.add_argument("--out", help="Markdown output path")
    report.add_argument("--json", help="optional JSON output path")
    report.add_argument("--history-years", type=int, default=7)
    report.add_argument("--forecast-years", type=int, default=7)
    report.add_argument("--buy-hurdle", type=float, default=0.07)
    report.add_argument("--sell-hurdle", type=float, default=0.05)
    report.add_argument("--sensitivity-hurdle", type=float, default=0.09)
    report.add_argument("--offline", action="store_true")
    report.add_argument("--refresh", action="store_true")
    report.add_argument("--verbose", action="store_true")
    report.set_defaults(func=cmd_report)

    peers = sub.add_parser(
        "peers", help="show auto-selected peers and headline metrics"
    )
    peers.add_argument("company")
    peers.add_argument("--history-years", type=int, default=7)
    peers.add_argument("--offline", action="store_true")
    peers.add_argument("--refresh", action="store_true")
    peers.add_argument("--verbose", action="store_true")
    peers.set_defaults(func=cmd_peers)

    data = sub.add_parser(
        "data", help="dump normalized seven-year JSON for one company"
    )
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
