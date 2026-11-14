"""Value the user's standing watchlist with the current engine.

Usage:
    python scripts/check_named_symbols.py [--offline] [--json PATH]

The watchlist is intentionally fixed: 600938, 00883, 01339, 000858,
600519, 000333, 600750.  Use this as the first regression check after any
valuation-model change.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from xborder.autoprovider import resolve_target  # noqa: E402
from xborder.config import Settings  # noqa: E402
from xborder.pipeline import build_bundle  # noqa: E402

WATCHLIST = [
    "600938.SS",
    "00883.HK",
    "01339.HK",
    "000858.SZ",
    "600519.SS",
    "000333.SZ",
    "600750.SS",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    rows: list[dict[str, object]] = []
    for symbol in WATCHLIST:
        bundle = None
        errors: list[str] = []
        modes = [True] if args.offline else [True, False]
        for offline in modes:
            try:
                settings = Settings(offline=offline)
                company, _ = resolve_target(symbol, settings)
                bundle = build_bundle(company, settings)
                break
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{'offline' if offline else 'online'}: {exc}")
        if bundle is None:
            rows.append({"symbol": symbol, "ok": False, "error": " | ".join(errors)})
            continue
        valuations = bundle.valuations or {}
        base = valuations.get("base")
        projection = base.projection if base else None
        rows.append(
            {
                "symbol": symbol,
                "ok": base is not None,
                "name": bundle.target.company.name,
                "currency": bundle.target.company.price_currency,
                "current": bundle.target.current_price,
                "buy7": {
                    key: valuations[key].buy_price_quote
                    for key in ("low", "base", "high")
                    if key in valuations
                },
                "sell5": {
                    key: valuations[key].sell_price_quote
                    for key in ("low", "base", "high")
                    if key in valuations
                },
                "zone": base.zone if base else "unavailable",
                "basis": bundle.valuation_basis,
                "cash_flow_basis": projection.cash_flow_basis if projection else None,
                "terminal_mode": projection.terminal_mode if projection else None,
                "reserve_life_years": (
                    projection.reserve_life_years if projection else None
                ),
                "net_debt": projection.net_debt if projection else None,
                "gates": [
                    gate.get("key")
                    for gate in (bundle.diagnostics or {}).get("gates") or []
                ],
            }
        )
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    if args.json:
        args.json.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return 0 if all(row.get("ok") for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
