"""Small formatting and numerical helpers shared by providers and reports."""

from __future__ import annotations

import math
from calendar import monthrange
from datetime import date, datetime
from typing import Iterable

CURRENCY_SYMBOLS = {
    "CNY": "¥",
    "HKD": "HK$",
    "USD": "$",
    "SGD": "S$",
    "JPY": "¥",
    "EUR": "€",
    "GBP": "£",
}

CURRENCY_NAMES = {
    "CNY": "人民币",
    "HKD": "港元",
    "USD": "美元",
    "SGD": "新加坡元",
    "JPY": "日元",
    "EUR": "欧元",
    "GBP": "英镑",
}


def anniversary(day: date, year: int) -> date:
    return day.replace(year=year, day=min(day.day, monthrange(year, day.month)[1]))


def clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_div(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def mean(values: Iterable[float]) -> float | None:
    values = list(values)
    return sum(values) / len(values) if values else None


def median(values: Iterable[float]) -> float | None:
    values = sorted(values)
    if not values:
        return None
    mid = len(values) // 2
    if len(values) % 2:
        return values[mid]
    return (values[mid - 1] + values[mid]) / 2.0


def cagr(first: float | None, last: float | None, periods: float) -> float | None:
    if first is None or last is None or first <= 0 or last <= 0 or periods <= 0:
        return None
    return (last / first) ** (1.0 / periods) - 1.0


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    text = str(value).strip()[:10]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def fiscal_year_from_end(end: date, fiscal_year_end: str) -> int:
    """Map a period end to a fiscal-year label.

    For a December year-end the calendar year is used.  For a March year-end
    the year in which the fiscal year ends is used (FY2026 = year ended
    March 2026), which is the market convention for Japanese companies.
    """

    month = int(fiscal_year_end.split("-")[0])
    if month >= 6 and end.month <= 2:
        return end.year - 1
    return end.year


def round_sig(value: float | None, digits: int = 3) -> float | None:
    if value is None or value == 0:
        return value
    return round(value, -int(math.floor(math.log10(abs(value)))) + (digits - 1))


def fmt_num(value: float | None, digits: int = 1) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:,.{digits}f}"


def fmt_pct(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.{digits}f}%"


def fmt_pp(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value * 100:+.{digits}f}pp"


def fmt_money(
    value: float | None,
    currency: str = "CNY",
    *,
    unit: str = "bn",
    digits: int = 1,
) -> str:
    """Format a monetary amount in billions by default."""

    if value is None:
        return "—"
    if unit == "bn":
        scaled = value / 1_000_000_000
        return f"{scaled:,.{digits}f} bn {currency}"
    if unit == "mn":
        scaled = value / 1_000_000
        return f"{scaled:,.{digits}f} mn {currency}"
    return f"{value:,.0f} {currency}"


def fmt_price(value: float | None, currency: str) -> str:
    if value is None:
        return "—"
    symbol = CURRENCY_SYMBOLS.get(currency, "")
    if currency == "JPY":
        return f"{symbol}{value:,.0f}"
    return f"{symbol}{value:,.2f}"


def fmt_x(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}x"


def fmt_shares(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value / 1_000_000_000:,.2f} bn"


def sign_word(value: float | None) -> str:
    if value is None:
        return "—"
    if value > 0.001:
        return "高于"
    if value < -0.001:
        return "低于"
    return "接近"


def _md_cell(value) -> str:
    text = "—" if value is None else str(value)
    return (text.replace("\\", "\\\\").replace("|", "\\|")
            .replace("\r", " ").replace("\n", "<br>").strip())


def md_table(headers: list[str], rows: list[list[str]], align: str | None = None) -> str:
    """Render a compact Markdown table with escaped cells."""

    lines = ["| " + " | ".join(_md_cell(header) for header in headers) + " |"]
    if align is None:
        align = "---"
    lines.append("| " + " | ".join([align] * len(headers)) + " |")
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(cell) for cell in row) + " |")
    return "\n".join(lines)
