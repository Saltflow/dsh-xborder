"""Offline architecture-audit probes against release 580dbe2.

All numbers below are synthetic test fixtures, not market observations.
This script deliberately records existing defects; it does not fix them.
It makes no network requests and only writes inside a temporary directory.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT)]

from tests.test_valuation import _history
from xborder.cache import Cache
from xborder.cli import _bundle_json, cmd_events_import
from xborder.config import settings_for
from xborder.events import events_from_candidates, load_events, save_events
from xborder.history import peer_metrics
from xborder.models import ReportBundle
from xborder.report import render_report
from xborder.valuation import derive_assumptions, evaluate, project


def run() -> dict:
    evidence = {}
    settings = settings_for()

    # Financial histories may legitimately contain net income without revenue.
    history = _history("financial")
    for year in history.years:
        year.revenue = None
    try:
        derive_assumptions(history, settings)
    except Exception as error:
        evidence["missing_revenue"] = {
            "error_type": type(error).__name__, "message": str(error)
        }
    else:
        evidence["missing_revenue"] = {"error_type": None}

    # Valuation amounts are in CNY; quoted prices are in HKD.
    history = _history("consumer")
    history.company = replace(history.company, price_currency="HKD")
    history.fx_current = 0.9
    assumptions = derive_assumptions(history, settings)
    buy_fin = evaluate(history, assumptions, settings)["base"].hurdle_prices[0.07]
    history.current_price_fin = buy_fin * 0.95
    history.current_price = history.current_price_fin / history.fx_current
    valuations = evaluate(history, assumptions, settings)
    bundle = ReportBundle(
        target=history, peers=[], assumptions=assumptions,
        valuations=valuations, selection_notes=[],
        generated_at=history.current_price_date, data_notes=[],
        risks=[], model_failure=[], diagnostics=assumptions.diagnostics,
    )
    report = render_report(bundle)
    evidence["currency"] = {
        "quote_currency": "HKD", "valuation_currency": "CNY",
        "current_quote": history.current_price,
        "current_financial": history.current_price_fin,
        "hurdle_financial": buy_fin,
        "expected_hurdle_quote": buy_fin / history.fx_current,
        "irr": valuations["base"].current_irr,
        "report_headline": next(line for line in report.splitlines()
                                if line.startswith("> **结论先行**")),
    }

    history = _history("financial")
    assumptions = derive_assumptions(history, settings)
    assumptions.fixed["buyback"] = 0.0
    no_buyback = project(history, assumptions, "base", forecast_years=1).years[0]
    assumptions.fixed["buyback"] = 0.1
    buyback = project(history, assumptions, "base", forecast_years=1).years[0]
    evidence["buyback_funding"] = {
        "without": {"equity": no_buyback.equity, "shares": no_buyback.shares,
                    "bvps": no_buyback.bvps},
        "with_10_percent_buyback": {
            "equity": buyback.equity, "shares": buyback.shares,
            "bvps": buyback.bvps,
        },
        "equity_cash_deduction": no_buyback.equity - buyback.equity,
    }

    history = _history("consumer")
    for year, revenue in zip(history.years, [100, 110, 120, 130, 140, 150, 200]):
        year.revenue = revenue
    unknown = events_from_candidates(history.company.key, [{
        "type": "acquisition", "close_date": "2025-06-30",
        "status": "reviewed", "confidence": "high",
    }])
    known = events_from_candidates(history.company.key, [{
        "type": "acquisition", "close_date": "2025-06-30",
        "status": "reviewed", "confidence": "high",
        "acquired_revenue": 50, "acquired_net_income": 10,
    }])
    cases = [derive_assumptions(history, settings, event_set)
             for event_set in (None, unknown, known)]
    profit_only = events_from_candidates(history.company.key, [{
        "type": "acquisition", "acquired_net_income": 10,
    }])
    evidence["event_effect"] = {
        "no_event_base": cases[0].base,
        "unquantified_event_base": cases[1].base,
        "quantified_event_base": cases[2].base,
        "unquantified_rationale": cases[1].rationale["revenue_growth"],
        "profit_only_hides_missing_revenue": not profit_only.has_unquantified_acquisition,
    }

    history = _history("consumer")
    history.ttm_net_income = 40.0
    evidence["python_peer_metric"] = {
        "current_pe": peer_metrics(history)["current_pe"],
        "history": history.to_dict(),
    }

    scratch = ROOT / ".tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="audit-", dir=scratch) as directory:
        root = Path(directory)
        cache = Cache(root=root / "cache")
        url = "https://example.invalid/audit-fixture"
        key = cache._key(url, None)
        cache._write(key, url, None, {"price": 10})
        body_path, meta_path = cache._paths(key)
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        metadata["retrieved_at"] = "2000-01-01T00:00:00+00:00"
        meta_path.write_text(json.dumps(metadata), encoding="utf-8")
        with patch.object(cache.session, "get", side_effect=AssertionError("network disabled")) as get:
            response = cache.get_json(url)
            evidence["cache_freshness"] = {
                "retrieved_at": response.retrieved_at,
                "from_cache": response.from_cache,
                "network_calls": get.call_count,
            }

        # Simulate process failure after the body write but before metadata.
        original_write = Path.write_text

        def interrupted_write(path, data, *args, **kwargs):
            if path == meta_path:
                raise OSError("synthetic interruption before metadata commit")
            return original_write(path, data, *args, **kwargs)

        with patch.object(Path, "write_text", interrupted_write):
            try:
                cache._write(key, url, None, {"price": 99})
            except OSError:
                pass
        with patch.object(cache.session, "get", side_effect=AssertionError("network disabled")):
            response = cache.get_json(url)
        actual_digest = hashlib.sha256(body_path.read_bytes()).hexdigest()
        evidence["cache_atomicity"] = {
            "returned_payload": response.payload,
            "advertised_sha256": response.sha256,
            "actual_sha256": actual_digest,
            "hash_matches": response.sha256 == actual_digest,
        }

        events_dir = root / "events"
        save_events(known, events_dir)
        candidates = root / "candidates.json"
        candidates.write_text(json.dumps({"events": [{"type": "invalid"}]}),
                              encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = cmd_events_import(argparse.Namespace(
                company=history.company.key, json=str(candidates), out=str(events_dir)
            ))
        evidence["invalid_event_import"] = {
            "before_count": 1,
            "after_count": len(load_events(history.company.key, events_dir).events),
            "exit_code": status,
            "stdout": output.getvalue().strip(),
        }

    # Keep full cross-language fixtures out of the human summary.
    evidence["cross_language_bundle"] = _bundle_json(bundle)
    return evidence


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, allow_nan=False))
