"""SSE published sessions beyond exchange-calendars' 2026 holiday table."""

from datetime import date, datetime, time, timedelta, timezone

NOTICE = (
    "https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
)
CLOSED_2027 = (
    (101, 103),
    (205, 213),
    (403, 405),
    (501, 505),
    (609, 609),
    (915, 917),
    (1001, 1007),
)


def published(start, end):
    if end.year != 2027 or start.year != 2027:
        raise ValueError("超出已核实交易日历")
    for n in range((end - start).days + 1):
        d = start + timedelta(days=n)
        if d.weekday() < 5 and not any(
            a <= d.month * 100 + d.day <= b for a, b in CLOSED_2027
        ):
            yield d.isoformat()


def cutoff(now, ordinary):
    local = now.astimezone(timezone(timedelta(hours=8)))
    if local.year != 2027:
        return ordinary("A", now)
    end = local.date() - timedelta(days=int(local.hour < 15))
    if end.year == 2027:
        days = list(published(date(2027, 1, 1), end))
        if days:
            day = date.fromisoformat(days[-1])
            return day, datetime.combine(day, time(7), timezone.utc)
    return ordinary("A", datetime(2026, 12, 31, 8, tzinfo=timezone.utc))
