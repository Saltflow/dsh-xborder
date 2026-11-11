"""Structured corporate events used to separate reported and organic growth.

The event file is deliberately a small, auditable data layer rather than an
LLM-authored paragraph.  Each event carries a source, a confidence level and
an explicit review status.  Missing acquired revenue/profit stays ``None`` and
is reported as unknown; it is never silently treated as zero.
"""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .config import PROJECT_ROOT

logger = logging.getLogger(__name__)

SEED_EVENT_DIR = PROJECT_ROOT / "data" / "events"
USER_EVENT_DIR = Path(
    os.environ.get("XBORDER_EVENT_DIR")
    or (Path.home() / ".cache" / "xborder-research" / "events")
)
# Backward-compatible name used by older code; seed data is read-only.
EVENT_DIR = SEED_EVENT_DIR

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
    currency: str = ""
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
    def revenue_complete(self) -> bool:
        return self.type != "acquisition" or self.acquired_revenue is not None

    @property
    def profit_complete(self) -> bool:
        return self.type != "acquisition" or self.acquired_net_income is not None

    @property
    def data_complete(self) -> bool:
        return self.revenue_complete and self.profit_complete

    @property
    def usable_for_organic(self) -> bool:
        """Only reviewed, quantified, currency-tagged events may adjust data."""

        return (
            self.type == "acquisition"
            and self.status == "reviewed"
            and self.acquired_revenue is not None
            and self.consolidation_months is not None
            and bool(self.currency)
        )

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
            "currency": self.currency,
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
            event.type == "acquisition" and not event.revenue_complete
            for event in self.events
        )

    @property
    def has_unreviewed_acquisition(self) -> bool:
        return any(
            event.type == "acquisition" and event.status != "reviewed"
            for event in self.events
        )

    @property
    def has_quantified_acquisition(self) -> bool:
        return any(event.usable_for_organic for event in self.events)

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
        if any(
            event.type == "acquisition" and not event.profit_complete
            for event in self.events
        ):
            flags.append("并表净利润未量化，EPS/利润率桥接不完整")
        if self.has_unreviewed_acquisition:
            flags.append("并购事件尚未复核，不能用于 organic 调整")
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
            "has_unreviewed_acquisition": self.has_unreviewed_acquisition,
            "has_quantified_acquisition": self.has_quantified_acquisition,
            "has_restatement": self.has_restatement,
            "has_share_issue": self.has_share_issue,
        }

    def organic_bridge(self, history: Any) -> dict[str, Any]:
        """Build a reviewed reported→organic revenue bridge when possible.

        An event is usable only when it is reviewed, has a quantified revenue
        contribution and a currency matching the financial statements.  A
        partial-year acquisition is prorated with ``consolidation_months``;
        later years receive the full annual contribution.
        """

        currency = history.company.financial_currency
        usable = [
            event
            for event in self.events
            if event.usable_for_organic and event.currency == currency
        ]
        unusable = [
            event
            for event in self.events
            if event.type == "acquisition" and event not in usable
        ]
        if not usable:
            return {
                "available": False,
                "reason": (
                    "没有已复核、可量化且币种一致的并购收入；"
                    "不声称已剔除并购增长"
                ),
                "unusable_events": [event.event_id for event in unusable],
                "rows": [],
            }
        rows = []
        adjusted = []
        for year in history.years:
            contribution = 0.0
            for event in usable:
                if event.close_date is None:
                    continue
                if year.period_end.year in event.restated_years:
                    # A same-control acquisition can restate prior-year
                    # comparatives; those years already include the acquired
                    # revenue and must be adjusted too.
                    months = 12
                elif year.period_end.year >= event.close_date.year:
                    months = (
                        event.consolidation_months
                        if year.period_end.year == event.close_date.year
                        and event.consolidation_months is not None
                        else 12
                    )
                else:
                    continue
                contribution += (event.acquired_revenue or 0.0) * min(12, max(0, months)) / 12
            reported = year.revenue
            organic = (
                reported - contribution
                if reported is not None
                else None
            )
            rows.append(
                {
                    "year": year.year,
                    "reported_revenue": reported,
                    "acquired_revenue": contribution,
                    "organic_revenue": organic,
                }
            )
            adjusted.append(organic)
        organic_growth = []
        for previous, current in zip(adjusted, adjusted[1:]):
            if previous and current is not None:
                organic_growth.append(current / previous - 1.0)
        return {
            "available": True,
            "reason": "已使用复核、可量化、币种一致的并购收入做 organic 桥接",
            "rows": rows,
            "organic_growth": organic_growth,
            "unusable_events": [event.event_id for event in unusable],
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
        currency=str(row.get("currency") or ""),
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


def _merge_event_sets(base: EventSet, incoming: EventSet) -> EventSet:
    """Merge by event_id; incoming wins for the same id."""

    merged: dict[str, CorporateEvent] = {
        event.event_id: event for event in base.events
    }
    for event in incoming.events:
        merged[event.event_id] = event
    return EventSet(company_key=base.company_key, events=list(merged.values()))


def save_events(
    event_set: EventSet,
    directory: Path | None = None,
    *,
    merge: bool = True,
) -> Path:
    """Atomically persist user events, merging by event_id by default."""

    root = Path(directory or USER_EVENT_DIR)
    root.mkdir(parents=True, exist_ok=True)
    final = _merge_event_sets(
        load_events(event_set.company_key, root) if merge else EventSet(
            company_key=event_set.company_key
        ),
        event_set,
    )
    path = root / f"{event_set.company_key}.yaml"
    temp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    payload = {
        "company_key": final.company_key,
        "events": [event.to_dict() for event in final.events],
        "flags": final.flags(),
    }
    temp.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    os.replace(temp, path)
    return path


def _load_file(company_key: str, path: Path) -> list[CorporateEvent]:
    if not path.exists():
        return []
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("could not read events for %s: %s", company_key, exc)
        return []
    raw_events = payload.get("events") if isinstance(payload, dict) else payload
    events: list[CorporateEvent] = []
    for index, row in enumerate(raw_events or [], start=1):
        if not isinstance(row, dict):
            continue
        try:
            events.append(_event_from_row(company_key, row, index))
        except (TypeError, ValueError) as exc:
            logger.warning("skipping malformed event in %s: %s", path, exc)
    return events


def load_events(company_key: str, directory: Path | None = None) -> EventSet:
    """Load seed events plus user overrides.

    Passing ``directory`` reads only that directory (used by tests and
    explicit import targets).  The default merges package seeds with the
    writable user directory; user events win on duplicate event_id.
    """

    if directory is not None:
        roots = [Path(directory)]
    else:
        roots = [SEED_EVENT_DIR, USER_EVENT_DIR]
    by_id: dict[str, CorporateEvent] = {}
    for root in roots:
        for name in (f"{company_key}.yaml", f"{company_key}.yml"):
            for event in _load_file(company_key, root / name):
                by_id[event.event_id] = event
    return EventSet(company_key=company_key, events=list(by_id.values()))
