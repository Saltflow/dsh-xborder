"""REIT data records only: amounts are exact decimal strings, never valuations."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

# Growth evidence thresholds, not assumed financial returns.
MIN_TREND_RATIOS = 3
BASELINE_TREND_RATIOS = 4
MEDIUM_TREND_RATIOS = 6
ANNUAL_TREND_OUTLIER_LIMIT = 0.30


def decimal_text(value):
    if value is None or str(value).strip() in ("", "-", "--"):
        return None
    try:
        number = Decimal(str(value).replace(",", ""))
        return format(number, "f") if number.is_finite() else None
    except InvalidOperation:
        return None


@dataclass
class ReitFund:
    code: str
    name: str
    exchange: str
    founded: str | None
    listed: str | None
    contract_term: str | None
    shares: int | None
    shares_as_of: str | None
    shares_basis: str
    quote: dict
    source: dict


@dataclass
class ReitPeriod:
    start: str
    end: str
    basis: str
    available: str | None
    actual_distributed: str | None
    ytd_start: str | None
    ytd_available: str | None
    ytd_actual_distributed: str | None
    shares: int | None
    disclosed: str
    source: dict
    complete_quarter: bool = False
    derivation: str = "reported"
    asset_scope: str = "unverified"
    gaps: list[str] = field(default_factory=list)


@dataclass
class ReitDistribution:
    announced: str
    record_date: str | None
    ex_date_exchange: str | None
    ex_date_off_exchange: str | None
    paid_date_exchange: str | None
    paid_date_off_exchange: str | None
    per_unit: str | None
    status: str
    source: dict
    status_basis: str = "公告支付安排；非投资者账户流水"
    confirmed_paid: bool = False


@dataclass
class ReitRights:
    projects: list[str]
    asset_type: str | None
    terms: list[str]
    disclosed: str | None
    source: dict
    source_kind: str = "vendor_summary_not_original_contract"
    project_rights_verified: bool = False


@dataclass
class ReitData:
    fund: ReitFund
    periods: list[ReitPeriod]
    distributions: list[ReitDistribution]
    rights: ReitRights
    breakpoints: list[dict]
    coverage: dict
    gaps: list[str]
    sources: list[dict]
    as_of: str
    instrument_type: str = "reit"
    schema_version: str = "reit-data-1"

    def to_dict(self):
        return asdict(self)


def current_report_source(source):
    """Resolve a restored observation to its current cumulative report receipt."""
    while isinstance(source, dict) and "current" in source:
        source = source["current"]
    return dict(source) if isinstance(source, dict) else {}


def quarter_from_ytd(current: ReitPeriod, previous: ReitPeriod) -> ReitPeriod:
    """Only subtract adjacent cumulative observations of the same asset scope."""
    end = date.fromisoformat(previous.end)
    start = end + timedelta(days=1)
    if (current.basis != "ytd" or previous.basis != "ytd"
            or current.start != previous.start or current.end <= previous.end
            or current.asset_scope in ("unverified", "mixed")
            or current.asset_scope != previous.asset_scope
            or start.month not in (4, 7, 10) or start.day != 1
            or (date.fromisoformat(current.end).month - start.month) != 2):
        raise ValueError("YTD periods are not adjacent/comparable")
    def subtract(a, b):
        return decimal_text(Decimal(a) - Decimal(b)) if a is not None and b is not None else None
    return replace(current, start=start.isoformat(), basis="single_quarter",
                   available=subtract(current.available, previous.available),
                   actual_distributed=subtract(current.actual_distributed, previous.actual_distributed),
                   ytd_start=current.start, ytd_available=current.available,
                   ytd_actual_distributed=current.actual_distributed,
                   source={"current": current_report_source(current.source),
                           "previous": current_report_source(previous.source)},
                   derivation="ytd_difference", complete_quarter=True)


def assign_scopes(periods, breakpoints):
    dates = sorted({b["date"] for b in breakpoints if b["kind"] == "asset_consolidation"})
    for period in periods:
        inside = [d for d in dates if period.start < d <= period.end]
        prior = [d for d in dates if d <= period.start]
        period.asset_scope = "mixed" if inside else ("after:" + prior[-1] if prior else "initial")
        if inside:
            period.gaps.append("扩募资产范围跨期，禁止直接拼接可比TTM")
    return periods


def period_coverage(periods):
    full = sorted([p for p in periods if p.complete_quarter and p.available is not None],
                  key=lambda p: p.end)
    last = full[-4:]
    contiguous = len(last) == 4 and all(
        date.fromisoformat(a.end) + timedelta(days=1) == date.fromisoformat(b.start)
        for a, b in zip(last, last[1:]))
    comparable = contiguous and len({p.asset_scope for p in last}) == 1 and last[0].asset_scope not in ("mixed", "unverified")
    status = ("无完整季度" if not full else "不足四季" if not contiguous
              else "扩募/资产范围断点" if not comparable else "四季资料齐备；本轮不计算TTM金额")
    return {"complete_quarters": len(full), "four_consecutive": contiguous,
            "comparable_four_quarters": comparable, "status": status}


def restore_quarters(periods):
    """Fill a missing single quarter only from a compatible disclosed YTD pair."""
    result = []
    for current in sorted(periods, key=lambda p: p.end):
        if current.available is None and current.ytd_available is not None and result:
            previous = result[-1]
            if current.ytd_start and previous.ytd_start:
                def cumulative(row):
                    return replace(row, start=row.ytd_start, basis="ytd",
                                   available=row.ytd_available,
                                   actual_distributed=row.ytd_actual_distributed)
                try:
                    restored = quarter_from_ytd(cumulative(current), cumulative(previous))
                    current = replace(restored, gaps=[*current.gaps, "单季由同范围YTD差分还原"])
                except ValueError:
                    current.gaps.append("YTD不成对或资产范围不同，未差分还原")
        result.append(current)
    return result


def distribution_status(payment_date, as_of, confirmed=False):
    if not payment_date:
        return "支付日期未知"
    if payment_date > as_of:
        return "待支付"
    return "已到账" if confirmed else "已过公告支付日，到账未核实"
