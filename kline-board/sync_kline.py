#!/usr/bin/env python
"""Refetch daily K-line data through the project's own data interface.

The kline-board Harness plugin runs this script when the panel's refresh
button is pressed. It stays inside the project data layer:

    src/data/data_source.py :: DataSource.fetch_stock_data

so the existing cache, forward-adjustment detection and cross-source
verification all keep working. Progress is reported as one JSON object per
line on stdout; the plugin parses those lines into its job state.

Exit codes: 0 = at least one symbol updated, 2 = data interface unavailable,
3 = every symbol failed.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path


def emit(payload: dict) -> None:
    """Write one compact JSON progress line and flush it immediately."""
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def load_config(config_path: Path) -> dict:
    import yaml

    loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def resolve_symbols(raw_symbols: str, config: dict) -> list[str]:
    selected = [item.strip() for item in raw_symbols.split(",") if item.strip()]
    if selected:
        return selected
    return [str(item) for item in (config.get("stocks") or [])]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--symbols", default="")
    parser.add_argument("--days", type=int, default=400)
    args = parser.parse_args()

    project_root = Path(args.project_root).expanduser().resolve()
    config_path = Path(args.config).expanduser().resolve()
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    try:
        config = load_config(config_path)
    except Exception as error:  # noqa: BLE001 - reported to the panel
        emit(
            {
                "type": "done",
                "ok": 0,
                "total": 0,
                "failed": [{"code": "-", "message": f"读取配置失败: {error}"}],
            }
        )
        return 2

    symbols = resolve_symbols(args.symbols, config)
    if not symbols:
        emit({"type": "done", "ok": 0, "total": 0, "failed": []})
        return 0

    try:
        from src.data.data_source import DataSource
    except Exception as error:  # noqa: BLE001 - reported to the panel
        emit(
            {
                "type": "done",
                "ok": 0,
                "total": len(symbols),
                "failed": [{"code": "-", "message": f"导入数据接口失败: {error}"}],
            }
        )
        traceback.print_exc(file=sys.stderr)
        return 2

    data_source = DataSource(config)
    total = len(symbols)
    updated = 0
    failed: list[dict] = []

    for index, code in enumerate(symbols):
        emit(
            {
                "type": "progress",
                "index": index,
                "done": updated,
                "total": total,
                "code": code,
            }
        )
        try:
            if not code or any(ch in code for ch in "/\\:") or code in {".", ".."}:
                raise ValueError("证券代码无效")
            csv = Path(data_source.cache_dir) / f"{code}.csv"
            before = csv.stat().st_mtime_ns if csv.exists() else None
            frame = data_source.fetch_stock_data(code, days=args.days)
            if not csv.exists() or csv.stat().st_mtime_ns == before:
                raise RuntimeError("未确认缓存写入，数据接口可能仅返回旧缓存")
            rows = 0 if frame is None else len(frame)
            if rows <= 0:
                failed.append({"code": code, "message": "数据源返回空数据"})
                emit({"type": "failed", "code": code, "message": "数据源返回空数据"})
            else:
                updated += 1
        except Exception as error:  # noqa: BLE001 - one symbol must not stop the run
            message = f"{type(error).__name__}: {error}"
            failed.append({"code": code, "message": message})
            emit({"type": "failed", "code": code, "message": message})
            traceback.print_exc(file=sys.stderr)

    emit({"type": "done", "ok": updated, "total": total, "failed": failed})
    return 0 if updated else 3


if __name__ == "__main__":
    raise SystemExit(main())
