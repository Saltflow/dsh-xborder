"""Runtime configuration and user-input symbol resolution."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(os.environ.get("XBORDER_CACHE_DIR") or PROJECT_ROOT / "data" / "cache")
MANUAL_DIR = PROJECT_ROOT / "data" / "manual"
REPORT_DIR = PROJECT_ROOT / "reports"
SNAPSHOT_DIR = PROJECT_ROOT / "data" / "snapshots"


@dataclass
class Settings:
    history_years: int = 7
    forecast_years: int = 7
    buy_hurdle: float = 0.07
    sell_hurdle: float = 0.05
    sensitivity_hurdle: float = 0.09
    hurdle_grid: tuple[float, ...] = (0.05, 0.07, 0.09)
    offline: bool = False
    force_refresh: bool = False
    verbose: bool = False
    # Generic-model cross-check is a diagnostic, off by default: the default
    # report must present one model (the business-driver chain when available).
    cross_check: bool = False
    report_dir: Path = field(default_factory=lambda: REPORT_DIR)

    def __post_init__(self) -> None:
        if self.history_years < 3:
            raise ValueError("history_years must be at least 3")
        if self.forecast_years < 1:
            raise ValueError("forecast_years must be at least 1")
        for value in (self.buy_hurdle, self.sell_hurdle, self.sensitivity_hurdle):
            if not 0 < value < 1:
                raise ValueError("hurdle rates must be between 0 and 1")
        self.hurdle_grid = tuple(float(h) for h in self.hurdle_grid)


def resolve_company_key(raw: str) -> str:
    from .identity import known_company

    company = known_company(raw)
    if company is not None:
        return company.key
    # Curated-only tickers (e.g. 601985.SS / 000958.SZ) have no identity entry
    # but can be built from industry_kpis.yaml; --peers must use the same path
    # as automatic peer selection instead of failing with KeyError.
    from .universe import resolve_company

    resolved = resolve_company(raw)
    if resolved is not None:
        return resolved.key
    raise ValueError(f"identity not registered: {raw}")


def resolve_peer_keys(raw: str) -> list[str]:
    return [resolve_company_key(part) for part in raw.split(",") if part.strip()]


def settings_for(
    *,
    history_years: int = 7,
    forecast_years: int = 7,
    buy_hurdle: float = 0.07,
    sell_hurdle: float = 0.05,
    sensitivity_hurdle: float = 0.09,
    offline: bool = False,
    force_refresh: bool = False,
    verbose: bool = False,
    cross_check: bool = False,
    report_dir: Path | None = None,
) -> Settings:
    return Settings(
        history_years=history_years,
        forecast_years=forecast_years,
        buy_hurdle=buy_hurdle,
        sell_hurdle=sell_hurdle,
        sensitivity_hurdle=sensitivity_hurdle,
        offline=offline,
        force_refresh=force_refresh,
        verbose=verbose,
        cross_check=cross_check,
        report_dir=report_dir or REPORT_DIR,
    )
