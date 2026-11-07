"""Command-line interface for the cross-market research plugin."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .autoprovider import resolve_target
from .config import resolve_peer_keys, settings_for
from .events import events_from_candidates, save_events
from .history import peer_metrics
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


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _bundle_json(bundle: ReportBundle) -> dict:
    return {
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
    bundle = build_bundle(
        company,
        settings,
        explicit_peers=explicit,
        auto_peers=auto_peers,
        overrides=overrides,
    )
    markdown = render_report(bundle)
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
        json_path.write_text(
            json.dumps(_bundle_json(bundle), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"json:   {json_path}")
    base = bundle.valuations["base"]
    current = bundle.target.current_price
    buy = base.hurdle_prices.get(0.07, 0.0)
    if current and buy:
        distance = (
            f"need_drop={(1 - buy / current) * 100:.1f}%"
            if current > buy
            else f"below_buy={(1 - current / buy) * 100:.1f}%"
        )
    else:
        distance = ""
    print(
        f"{bundle.target.company.name}: current={current:.2f} "
        f"7%_buy={buy:.2f} {distance}"
    )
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
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"json: {path}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_events_import(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.json).read_text(encoding="utf-8-sig"))
    rows = payload.get("events") if isinstance(payload, dict) else payload
    event_set = events_from_candidates(args.company, rows or [])
    path = save_events(
        event_set,
        Path(args.out) if args.out else None,
    )
    print(f"events: {path} ({len(event_set.events)} accepted)")
    for flag in event_set.flags():
        print(f"- {flag}")
    return 0


def cmd_list(_: argparse.Namespace) -> int:
    print("Companies:")
    for key, company in COMPANIES.items():
        print(f"  {key:12s} {company.name:12s} {company.sector:10s} {company.market}")
    print("\nDual listings:")
    for key, info in DUAL_LISTINGS.items():
        print(f"  {key:12s} <-> {info['key']:12s} {info['name']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xborder",
        description="Cross-market 7-year peer comparison and hurdle-rate valuation.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    report = sub.add_parser("report", help="generate a Markdown research report")
    report.add_argument("company", help="e.g. 601088, 600036, D05.SI, 8306.T")
    report.add_argument("--peers", help="explicit comma-separated peer keys")
    report.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        help="override a base assumption, e.g. --set terminal_pe=10 --set payout=0.7",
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
    events.add_argument("--out", help="event directory (default: data/events)")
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
