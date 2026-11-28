"""StockAnalysis.com fallback for markets without an XBRL/Eastmoney feed.

The free page exposes five annual columns.  That is not enough for the
seven-year requirement on its own, so the repository merges a documented
manual supplement (for DBS: the 2019 and 2020 five-year summary in the
2020 annual report).  Every row is tagged as an aggregator source.
"""

from __future__ import annotations

import logging
import calendar
from datetime import date
import re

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


# Exact SG statement labels; cash excludes short-term investments, FCF excludes
# per-share / levered / after-lease rows. No inferred substitute or zero filling.
SG_CASH_FIELDS = {
    "cash": ("balance", "Cash & Equivalents"),
    "debt": ("balance", "Total Debt"),
    "depreciation": ("cashflow", "Depreciation & Amortization"),
    "cfo": ("cashflow", "Operating Cash Flow"),
    "capex": ("cashflow", "Capital Expenditures"),
    "fcf": ("cashflow", "Free Cash Flow"),
}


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
        responses = {name: self.cache.get_text(url) for name, url in pages.items()}
        html = {name: response.payload for name, response in responses.items()}
        source_notes = {}
        end_month = 12
        if company.market == "SG":
            from .sg import ResolutionError, fiscal_year_end, resolve_sg
            identified = company if company.identity_metadata else resolve_sg(company.key, self.cache)
            fiscal = identified.identity_metadata.get("company_page", {}).get("Fiscal Year")
            try:
                year_end = fiscal_year_end(fiscal)
            except ResolutionError as exc:
                raise DataUnavailable(str(exc)) from exc
            end_month = int(year_end[:2])
            if identified.financial_currency != company.financial_currency:
                raise DataUnavailable("[source_conflict] SG 公司身份与财务请求的报告币种不一致")
            for name, text in html.items():
                visible = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
                units = set(re.findall(r"\bin millions ([A-Z]{3})\b", visible))
                if not units:
                    raise DataUnavailable(f"[source_data_missing] {pages[name]} 缺少明确 millions 金额单位")
                if units != {company.financial_currency} or f"Fiscal year is {fiscal}." not in visible:
                    raise DataUnavailable(f"[source_conflict] {pages[name]} 单位币种或 Fiscal Year 与公司页不一致")
            source_notes.update(identified.identity_metadata.get("source_notes", {}))
            source_notes.update(
                fiscal_year_end=f"公司页 Fiscal Year={fiscal} → {year_end}；财务页逐页核对；每年按结束月末计算",
                amount_unit=f"来源页 millions {company.financial_currency}；金额及股数 ×1,000,000；每股值不放大，ROE 百分比转小数",
                financial_pages=" ; ".join(pages.values()),
                receipts=" ; ".join(f"{pages[name]} @ {getattr(response, 'retrieved_at', '未提供获取时间')}"
                                    for name, response in responses.items()))
        tables = {name: _table_map(text) for name, text in html.items()}
        sg_fields = {}
        if company.market == "SG":
            for field, (page, label) in SG_CASH_FIELDS.items():
                sg_fields[field] = next((table[label] for table in tables[page] if label in table), {})
            source_notes["cash_fields"] = "；".join(f"{field} ← {label} ({pages[page]})"
                for field, (page, label) in SG_CASH_FIELDS.items())
            source_notes["cash_fields"] += "；millions ×1e6；capex 转支出正数；FCF 优先保留来源披露值（可能有显示舍入差），缺失时仅在 CFO/Capex 均有值时沿用既有差额推导"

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
            period_end = (date(year, end_month, calendar.monthrange(year, end_month)[1])
                          if company.market == "SG" else parse_date(f"{year}-12-31"))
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
                    flags=(["aggregator data; annual financials, amounts normalized from millions"] if company.market == "SG"
                           else ["aggregator data; 2019-2020 added from the company annual report"]),
                )
            )
            if company.market == "SG":
                row = rows[-1]
                for field, (page, label) in SG_CASH_FIELDS.items():
                    value = _number(sg_fields[field].get(year))
                    setattr(row, field, (abs(value) if field == "capex" else value) * million if value is not None else None)
                    row.sources.pop(field, None)
                    if value is not None:
                        row.sources[field] = f"{pages[page]} ; {label} ; millions {company.financial_currency} ×1e6"
                    else:
                        row.flags.append(f"[field_missing] FY{year} {field}：{label} 无可用年度值；{pages[page]}")
                # Recompute only the existing FiscalYear derivation, after exact
                # matching replaces prefix matches. Never retain a spurious FCF.
                row.fcf_conversion = None
                row.__post_init__()
                if "fcf" not in row.sources and row.fcf is not None:
                    row.sources["fcf"] = "既有口径：cfo - abs(capex)；来源分别见 cfo/capex；非页面披露 FCF"
        if not rows:
            raise DataUnavailable(f"StockAnalysis returned no annual rows for {company.key}")
        return rows, {
            **source_notes,
            "provider": "stockanalysis",
            "url": base,
            "note": (f"来源实际完整年度 {[row.year for row in rows]}；本 provider 未补齐或外推年度"
                     if company.market == "SG" else "5-year free window; older years supplied by manual annual-report supplement."),
        }
