"""Runtime configuration and user-input symbol resolution."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from math import isfinite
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
    hurdle_grid: tuple[float, ...] = ()
    offline: bool = False
    force_refresh: bool = False
    verbose: bool = False
    report_dir: Path = field(default_factory=lambda: REPORT_DIR)

    def __post_init__(self) -> None:
        if self.history_years < 3:
            raise ValueError("history_years must be at least 3")
        if self.forecast_years < 1:
            raise ValueError("forecast_years must be at least 1")
        for value in (self.buy_hurdle, self.sell_hurdle, self.sensitivity_hurdle):
            if not 0 < value < 1:
                raise ValueError("hurdle rates must be between 0 and 1")
        grid = tuple(map(float, self.hurdle_grid))
        if any(not isfinite(h) or h <= -1 for h in grid):
            raise ValueError("discount rates must be finite and greater than -100%")
        self.hurdle_grid = tuple(sorted({
            *grid, self.buy_hurdle, self.sell_hurdle, self.sensitivity_hurdle,
        }))

    @property
    def hurdles(self) -> dict:
        return dict(buy=self.buy_hurdle, sell=self.sell_hurdle,
                    sensitivity=self.sensitivity_hurdle, grid=list(self.hurdle_grid))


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
    history_years: int = Settings.history_years,
    forecast_years: int = Settings.forecast_years,
    buy_hurdle: float = Settings.buy_hurdle,
    sell_hurdle: float = Settings.sell_hurdle,
    sensitivity_hurdle: float = Settings.sensitivity_hurdle,
    hurdle_grid: tuple[float, ...] = (),
    offline: bool = False,
    force_refresh: bool = False,
    verbose: bool = False,
    report_dir: Path | None = None,
) -> Settings:
    return Settings(
        history_years=history_years,
        forecast_years=forecast_years,
        buy_hurdle=buy_hurdle,
        sell_hurdle=sell_hurdle,
        sensitivity_hurdle=sensitivity_hurdle,
        hurdle_grid=hurdle_grid,
        offline=offline,
        force_refresh=force_refresh,
        verbose=verbose,
        report_dir=report_dir or REPORT_DIR,
    )
