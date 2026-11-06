"""Runtime configuration and user-input symbol resolution."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .universe import COMPANIES, DUAL_LISTINGS

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(
    os.environ.get("XBORDER_CACHE_DIR") or PROJECT_ROOT / "data" / "cache"
)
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


_DUAL_TO_PRIMARY = {v["key"]: k for k, v in DUAL_LISTINGS.items()}
# Yahoo/often-used HK shorthand omits the leading zero (1088.HK vs 01088.HK).
for _dual_key, _primary in list(_DUAL_TO_PRIMARY.items()):
    if _dual_key.endswith(".HK"):
        _bare = _dual_key.split(".")[0].lstrip("0").zfill(4)
        _DUAL_TO_PRIMARY.setdefault(f"{_bare}.HK", _primary)


def _canonical_a_share(code: str) -> str:
    if code.startswith(("6", "9")):
        return f"{code}.SS"
    if code.startswith(("0", "3")):
        return f"{code}.SZ"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return code


def _canonical_hk(code: str) -> str:
    digits = code.split(".")[0].zfill(4)
    if len(digits) > 4:
        digits = digits[-4:]
    return f"{digits}.HK"


def resolve_company_key(raw: str) -> str:
    """Resolve a user input to a key in :data:`COMPANIES`.

    Accepted forms include ``601088``, ``601088.SH``, ``601088.SS``,
    ``01088.HK`` (a dual listing), ``D05.SI`` and ``8306.T``.
    """

    value = raw.strip().upper().replace(" ", "")
    if not value:
        raise ValueError("empty company input")
    if value in COMPANIES:
        return value
    if value in _DUAL_TO_PRIMARY:
        return _DUAL_TO_PRIMARY[value]

    # Bare A-share code.
    if re.fullmatch(r"\d{6}", value):
        key = _canonical_a_share(value)
        if key in COMPANIES:
            return key
        if key in _DUAL_TO_PRIMARY:
            return _DUAL_TO_PRIMARY[key]

    # A-share suffixes.
    if value.endswith((".SH", ".SS", ".SZ", ".BJ")):
        code = value.split(".")[0]
        key = f"{code}.{'SS' if value.endswith(('.SH', '.SS')) else value[-2:]}"
        if key in COMPANIES:
            return key
        if key in _DUAL_TO_PRIMARY:
            return _DUAL_TO_PRIMARY[key]

    # Hong Kong: 01088, 1088.HK, 01088.HK -> primary A-share if dual.
    if value.endswith(".HK") or re.fullmatch(r"\d{4,5}", value):
        key = _canonical_hk(value)
        if key in COMPANIES:
            return key
        if key in _DUAL_TO_PRIMARY:
            return _DUAL_TO_PRIMARY[key]

    if value.endswith((".SI", ".T")):
        if value in COMPANIES:
            return value

    # US ticker.
    if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", value):
        if value in COMPANIES:
            return value

    raise ValueError(
        f"无法识别公司代码 {raw!r}；支持 A 股、港股、美股、新加坡和日本代码，"
        "或先在 xborder/universe.py 的 COMPANIES 中登记。"
    )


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
        report_dir=report_dir or REPORT_DIR,
    )
