"""Structured corporate events used to separate reported and organic growth.

The event file is deliberately a small, auditable data layer rather than an
LLM-authored paragraph.  Each event carries a source, a confidence level and
an explicit review status.  Missing acquired revenue/profit stays ``None`` and
is reported as unknown; it is never silently treated as zero.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .config import PROJECT_ROOT

logger = logging.getLogger(__name__)

EVENT_DIR = PROJECT_ROOT / "data" / "events"

EVENT_TYPES = {
    "acquisition",
    "disposal",
    "restatement",
    "share_issue",
    "buyback",
    "one_off",
    "accounting_change",
}


def _to_float(value: Any) -> float | None:
    if value in (None, "", "unknown", "n/a", "NA"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_date(value: Any) -> date | None:
    if not value:
        return None
    text = str(value)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


@dataclass
class CorporateEvent:
    event_id: str
    type: str
    close_date: date | None
    target: str = ""
    stake: float | None = None
    same_control: bool | None = None
    restated_years: tuple[int, ...] = ()
    consideration: float | None = None
    shares_issued: float | None = None
    acquired_revenue: float | None = None
    acquired_net_income: float | None = None
    consolidation_months: int | None = None
    one_off_gain: float | None = None
    source_url: str = ""
    source_page: str = ""
    quote: str = ""
    confidence: str = "unknown"
    status: str = "needs_review"
    notes: str = ""

    def __post_init__(self) -> None:
        if self.type not in EVENT_TYPES:
            raise ValueError(f"unknown corporate event type: {self.type}")
        if self.stake is not None and not 0 <= self.stake <= 1:
            raise ValueError(f"stake must be between 0 and 1: {self.stake}")
        if self.confidence not in ("high", "medium", "low", "unknown"):
            raise ValueError(f"invalid confidence: {self.confidence}")
        if self.status not in ("auto", "reviewed", "needs_review"):
            raise ValueError(f"invalid event status: {self.status}")

    @property
    def material(self) -> bool:
        return (
            self.type in ("acquisition", "disposal", "share_issue")
            or bool(self.restated_years)
            or (self.one_off_gain is not None and abs(self.one_off_gain) > 0)
        )

    @property
    def data_complete(self) -> bool:
        if self.type != "acquisition":
            return True
        return self.acquired_revenue is not None or self.acquired_net_income is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "type": self.type,
            "close_date": self.close_date.isoformat() if self.close_date else None,
            "target": self.target,
            "stake": self.stake,
            "same_control": self.same_control,
            "restated_years": list(self.restated_years),
            "consideration": self.consideration,
            "shares_issued": self.shares_issued,
            "acquired_revenue": self.acquired_revenue,
            "acquired_net_income": self.acquired_net_income,
            "consolidation_months": self.consolidation_months,
            "one_off_gain": self.one_off_gain,
            "source_url": self.source_url,
            "source_page": self.source_page,
            "quote": self.quote,
            "confidence": self.confidence,
            "status": self.status,
            "notes": self.notes,
            "material": self.material,
            "data_complete": self.data_complete,
        }


@dataclass
class EventSet:
    company_key: str
    events: list[CorporateEvent] = field(default_factory=list)

    @property
    def material(self) -> list[CorporateEvent]:
        return [event for event in self.events if event.material]

    @property
    def has_unquantified_acquisition(self) -> bool:
        return any(
            event.type == "acquisition" and not event.data_complete
            for event in self.events
        )

    @property
    def has_restatement(self) -> bool:
        return any(event.restated_years for event in self.events)

    @property
    def has_share_issue(self) -> bool:
        return any(
            event.type == "share_issue" or (event.shares_issued or 0) > 0
            for event in self.events
        )

    def flags(self) -> list[str]:
        flags: list[str] = []
        if self.has_unquantified_acquisition:
            flags.append("存在未量化并表收入的并购，organic growth 不能精确拆分")
        if self.has_restatement:
            flags.append("历史比较期存在追溯调整，7年 CAGR 的可比性下降")
        if self.has_share_issue:
            flags.append("存在股份发行/稀释，EPS 与每股价值需单独调整")
        return flags

    def to_dict(self) -> dict[str, Any]:
        return {
            "company_key": self.company_key,
            "events": [event.to_dict() for event in self.events],
            "flags": self.flags(),
            "has_unquantified_acquisition": self.has_unquantified_acquisition,
            "has_restatement": self.has_restatement,
            "has_share_issue": self.has_share_issue,
        }


def _event_from_row(
    company_key: str, row: dict[str, Any], index: int
) -> CorporateEvent:
    return CorporateEvent(
        event_id=str(row.get("event_id") or f"{company_key}-{index}"),
        type=str(row.get("type") or "one_off"),
        close_date=_to_date(row.get("close_date")),
        target=str(row.get("target") or ""),
        stake=_to_float(row.get("stake")),
        same_control=row.get("same_control")
        if isinstance(row.get("same_control"), bool)
        else None,
        restated_years=tuple(int(year) for year in (row.get("restated_years") or [])),
        consideration=_to_float(row.get("consideration")),
        shares_issued=_to_float(row.get("shares_issued")),
        acquired_revenue=_to_float(row.get("acquired_revenue")),
        acquired_net_income=_to_float(row.get("acquired_net_income")),
        consolidation_months=(
            int(row["consolidation_months"])
            if row.get("consolidation_months") is not None
            else None
        ),
        one_off_gain=_to_float(row.get("one_off_gain")),
        source_url=str(row.get("source_url") or ""),
        source_page=str(row.get("source_page") or ""),
        quote=str(row.get("quote") or ""),
        confidence=str(row.get("confidence") or "unknown"),
        status=str(row.get("status") or "needs_review"),
        notes=str(row.get("notes") or ""),
    )


def events_from_candidates(
    company_key: str, rows: list[dict[str, Any]]
) -> EventSet:
    """Validate Agent/analyst candidates into a structured EventSet.

    The caller can persist the result with :func:`save_events`.  Invalid rows
    are skipped with a log line rather than poisoning the whole research run.
    """

    events: list[CorporateEvent] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        try:
            events.append(_event_from_row(company_key, row, index))
        except (TypeError, ValueError) as exc:
            logger.warning("skipping malformed candidate event for %s: %s", company_key, exc)
    return EventSet(company_key=company_key, events=events)


def save_events(event_set: EventSet, directory: Path | None = None) -> Path:
    root = Path(directory or EVENT_DIR)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{event_set.company_key}.yaml"
    payload = {
        "company_key": event_set.company_key,
        "events": [event.to_dict() for event in event_set.events],
        "flags": event_set.flags(),
    }
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


def load_events(company_key: str, directory: Path | None = None) -> EventSet:
    root = Path(directory or EVENT_DIR)
    path = root / f"{company_key}.yaml"
    if not path.exists():
        path = root / f"{company_key}.yml"
    if not path.exists():
        return EventSet(company_key=company_key)
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("could not read events for %s: %s", company_key, exc)
        return EventSet(company_key=company_key)

    raw_events = payload.get("events") if isinstance(payload, dict) else payload
    events: list[CorporateEvent] = []
    for index, row in enumerate(raw_events or [], start=1):
        if not isinstance(row, dict):
            continue
        try:
            events.append(_event_from_row(company_key, row, index))
        except (TypeError, ValueError) as exc:
            logger.warning("skipping malformed event in %s: %s", path, exc)
    return EventSet(company_key=company_key, events=events)
