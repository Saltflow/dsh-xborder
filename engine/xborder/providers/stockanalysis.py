"""StockAnalysis.com fallback for markets without an XBRL/Eastmoney feed.

The free page exposes five annual columns.  That is not enough for the
seven-year requirement on its own, so the repository merges a documented
manual supplement (for DBS: the 2019 and 2020 five-year summary in the
2020 annual report).  Every row is tagged as an aggregator source.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from bs4 import BeautifulSoup

from ..cache import Cache, DataUnavailable
from ..models import Company, FiscalYear
from ..util import parse_date

logger = logging.getLogger(__name__)


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    value = text.strip().replace(",", "").replace("$", "").replace("%", "")
    if value in ("", "-", "—", "N/A"):
        return None
    negative = value.startswith("(") and value.endswith(")")
    value = value.strip("()")
    multiplier = 1.0
    if value.endswith("B"):
        multiplier, value = 1e9, value[:-1]
    elif value.endswith("M"):
        multiplier, value = 1e6, value[:-1]
    elif value.endswith("K"):
        multiplier, value = 1e3, value[:-1]
    try:
        result = float(value) * multiplier
    except ValueError:
        return None
    return -result if negative else result


def _table_map(html: str) -> list[dict[str, dict[int, str]]]:
    soup = BeautifulSoup(html, "lxml")
    tables: list[dict[str, dict[int, str]]] = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        header_cells = [c.get_text(" ", strip=True) for c in rows[0].find_all(["th", "td"])]
        year_cols: dict[int, int] = {}
        for index, cell in enumerate(header_cells):
            match = re.search(r"FY\s*(\d{4})", cell)
            if match:
                year_cols[index] = int(match.group(1))
        if not year_cols:
            continue
        mapping: dict[str, dict[int, str]] = {}
        for row in rows[2:]:
            cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
            if not cells:
                continue
            label = cells[0]
            values = {year: cells[col] for col, year in year_cols.items() if col < len(cells)}
            mapping[label] = values
        tables.append(mapping)
    return tables


def _find(table_maps: list[dict[str, dict[int, str]]], *prefixes: str) -> dict[int, str]:
    for mapping in table_maps:
        for label, values in mapping.items():
            normalized = label.lower()
            if any(normalized.startswith(prefix.lower()) for prefix in prefixes):
                return values
    return {}


class StockAnalysisProvider:
    def __init__(self, cache: Cache):
        self.cache = cache

    def fetch(self, company: Company) -> tuple[list[FiscalYear], dict[str, str]]:
        if not company.stockanalysis:
            raise DataUnavailable(f"no StockAnalysis URL for {company.key}")
        base = company.stockanalysis.rstrip("/")
        pages = {
            "financials": base,
            "balance": base + "/balance-sheet/",
            "cashflow": base + "/cash-flow-statement/",
            "ratios": base + "/ratios/",
        }
        html = {name: self.cache.get_text(url).payload for name, url in pages.items()}
        tables = {name: _table_map(text) for name, text in html.items()}

        revenue = _find(tables["financials"], "Revenue")
        net_income = _find(tables["financials"], "Net Income")
        eps = _find(tables["financials"], "Earnings Per Share")
        equity = _find(tables["balance"], "Total Common Equity")
        bvps = _find(tables["balance"], "Book Value Per Share")
        shares = _find(tables["balance"], "Total Common Shares Outstanding")
        roe = _find(tables["ratios"], "Return on Equity")
        dps = _find(tables["financials"], "Dividend Per Share")
        cfo = _find(tables["cashflow"], "Operating Cash Flow")
        capex = _find(tables["cashflow"], "Capital Expenditures")

        years = sorted(set(revenue) | set(net_income) | set(eps))
        rows: list[FiscalYear] = []
        # StockAnalysis tables are in millions for absolute amounts, while
        # EPS/BVPS/DPS are per-share.  Normalize to raw units / raw shares.
        million = 1_000_000.0
        for year in years:
            if not isinstance(year, int):
                continue
            period_end = parse_date(f"{year}-12-31")
            if period_end is None:
                continue
            rows.append(
                FiscalYear(
                    year=year,
                    period_end=period_end,
                    currency=company.financial_currency,
                    revenue=(
                        _number(revenue.get(year)) * million
                        if _number(revenue.get(year)) is not None
                        else None
                    ),
                    net_income=(
                        _number(net_income.get(year)) * million
                        if _number(net_income.get(year)) is not None
                        else None
                    ),
                    eps=_number(eps.get(year)),
                    bvps=_number(bvps.get(year)),
                    equity=(
                        _number(equity.get(year)) * million
                        if _number(equity.get(year)) is not None
                        else None
                    ),
                    shares=(
                        _number(shares.get(year)) * million
                        if _number(shares.get(year)) is not None
                        else None
                    ),
                    cfo=(
                        _number(cfo.get(year)) * million
                        if _number(cfo.get(year)) is not None
                        else None
                    ),
                    capex=(
                        abs(_number(capex.get(year))) * million
                        if _number(capex.get(year)) is not None
                        else None
                    ),
                    dps=_number(dps.get(year)),
                    roe=_number(roe.get(year)) / 100.0 if _number(roe.get(year)) is not None else None,
                    # Let FiscalYear derive payout from DPS/EPS; the aggregator
                    # payout ratio can include special dividends or use a
                    # different EPS basis than the displayed EPS.
                    payout=None,
                    sources={
                        "revenue": "StockAnalysis.com annual financials (aggregator)",
                        "net_income": "StockAnalysis.com annual financials (aggregator)",
                        "eps": "StockAnalysis.com annual financials (aggregator)",
                        "bvps": "StockAnalysis.com annual balance sheet (aggregator)",
                        "equity": "StockAnalysis.com annual balance sheet (aggregator)",
                        "shares": "StockAnalysis.com annual balance sheet (aggregator)",
                        "cfo": "StockAnalysis.com annual cash-flow statement (aggregator)",
                        "capex": "StockAnalysis.com annual cash-flow statement (aggregator)",
                        "dps": "StockAnalysis.com annual financials (aggregator)",
                        "roe": "StockAnalysis.com annual ratios (aggregator)",
                    },
                    flags=["aggregator data; 2019-2020 added from the company annual report"],
                )
            )
        if not rows:
            raise DataUnavailable(f"StockAnalysis returned no annual rows for {company.key}")
        return rows, {
            "provider": "stockanalysis",
            "url": base,
            "note": "5-year free window; older years supplied by manual annual-report supplement.",
        }
