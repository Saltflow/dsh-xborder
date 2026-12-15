"""SEC EDGAR companyfacts provider (US 10-K and foreign 20-F filers).

Only annual frames reported on a 10-K / 20-F with ``fp == FY`` are used.
The latest filing for a given fiscal-year end wins, which handles
comparatives restated in later filings without mixing quarterly frames.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from math import isfinite
from typing import Any

from ..cache import Cache, DataUnavailable, sec_contact_note
from ..models import Company, FiscalYear
from ..util import fiscal_year_from_end, parse_date

logger = logging.getLogger(__name__)

SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"

KNOWN_CIK = {
    "KO": "0000021344",
    "MUFG": "0000067088",
}

FORM_TYPES = ("10-K", "20-F", "10-K/A", "20-F/A")

# Taxonomy meanings, not issuer-specific routing. NetProfitLoss is deliberately
# unclassified: its name alone does not establish attribution to the parent.
ROE_CONCEPTS = {
    "parent": (("NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent"),
               ("StockholdersEquity", "EquityAttributableToOwnersOfParent")),
    "consolidated": (("ProfitLoss",), ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity")),
}


def _roe_pair(facts, year, period_end, currency, url):
    candidates = {}
    for scope, groups in ROE_CONCEPTS.items():
        candidates[scope] = {}
        for role, concepts in zip(("profit", "equity"), groups):
            candidates[scope][role] = [dict(concept=tag, value=row[0], filed=row[1] or "未知",
                end=row[2].isoformat(), currency=currency)
                for tag in concepts if (row := SecProvider._series(facts, tag).get(year))
                and isfinite(row[0])]
    evidence = dict(status="unavailable", scope=None, reason="missing", candidates=candidates,
                    source=url, as_of=period_end.isoformat(), selected=None, roe=None,
                    affected=["历史ROE", "归一化ROE", "再投资率", "股权估值"])
    for scope, roles in candidates.items():
        if any(len({(r["value"], r["end"]) for r in rows}) > 1 for rows in roles.values()):
            evidence["reason"] = "conflicting_same_scope_concepts"
            break
        profit, equity = roles["profit"], roles["equity"]
        if profit and equity:
            p, e = profit[0], equity[0]
            if p["end"] != e["end"] or p["end"] != period_end.isoformat():
                evidence["reason"] = "period_mismatch"
                break
            if e["value"] <= 0:
                evidence["reason"] = "nonpositive_equity"
                break
            evidence.update(status="paired", scope=scope, reason="same_scope_same_period",
                            selected=dict(profit=p, equity=e), roe=p["value"] / e["value"])
            break
    if evidence["status"] != "paired":
        if evidence["reason"] == "missing" and any(r["profit"] for r in candidates.values()) and any(r["equity"] for r in candidates.values()):
            evidence["reason"] = "scope_mismatch"
        if SecProvider._series(facts, "NetProfitLoss").get(year):
            evidence["unclassified"] = {"NetProfitLoss": SecProvider._series(facts, "NetProfitLoss")[year][0]}
        text = f"FY{year} 利润与权益无法同口径配对（{evidence['reason']}），ROE不可得；未混配或沿用其他年份。"
    else:
        text = f"FY{year} ROE使用{'归母净利润/归母权益' if scope == 'parent' else '合并净利润/总权益（含少数股东）'}，分母为期末权益。"
    evidence["user_text"] = text
    return evidence


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
        return number if isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _annual_facts(facts: dict, company: Company) -> dict:
    """Keep full-year durations and fiscal-end instants, in reported units."""
    month, day = map(int, company.fiscal_year_end.split("-"))
    result = {}
    for concept, node in facts.items():
        units = {}
        for unit, rows in node.get("units", {}).items():
            if unit not in {company.financial_currency, "shares", company.financial_currency + "/shares"}:
                continue
            annual = []
            for row in rows:
                end, start = parse_date(row.get("end")), parse_date(row.get("start"))
                if end is None or (row.get("start") and (start is None or not 300 <= (end - start).days <= 380)):
                    continue
                expected = []
                for year in (end.year - 1, end.year, end.year + 1):
                    try:
                        expected.append(date(year, month, day))
                    except ValueError:
                        continue
                if expected and min(abs((end - point).days) for point in expected) <= 7:
                    annual.append(row)
            if annual:
                units[unit] = annual
        result[concept] = {"units": units, "fiscal_year_end": company.fiscal_year_end}
    return result


class SecProvider:
    def __init__(self, cache: Cache):
        self.cache = cache
        self._ticker_map: dict[str, str] | None = None

    def _cik(self, ticker: str) -> str:
        ticker = ticker.upper()
        if ticker in KNOWN_CIK:
            return KNOWN_CIK[ticker]
        if self._ticker_map is None:
            response = self.cache.get_json(
                SEC_TICKERS, sec=True, headers={"Accept": "application/json"}
            )
            payload = response.payload
            mapping: dict[str, str] = {}
            if isinstance(payload, dict):
                for item in payload.values():
                    if isinstance(item, dict) and item.get("ticker"):
                        mapping[str(item["ticker"]).upper()] = f"{int(item['cik_str']):010d}"
            self._ticker_map = mapping
        if ticker not in self._ticker_map:
            raise DataUnavailable(f"SEC ticker not found: {ticker}")
        return self._ticker_map[ticker]

    @staticmethod
    def _series(
        facts: dict[str, Any],
        concept: str,
    ) -> dict[int, tuple[float, str, date]]:
        node = facts.get(concept)
        if not isinstance(node, dict):
            return {}
        units = node.get("units")
        if not isinstance(units, dict) or not units:
            return {}
        unit, rows = max(units.items(), key=lambda item: len(item[1]))
        by_end: dict[date, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            form = str(row.get("form") or "").upper()
            if form not in FORM_TYPES or str(row.get("fp") or "").upper() != "FY":
                continue
            end = parse_date(row.get("end"))
            value = _to_float(row.get("val"))
            if end is None or value is None:
                continue
            filed = str(row.get("filed") or "")
            if end not in by_end or filed > str(by_end[end].get("filed") or ""):
                by_end[end] = row

        result: dict[int, tuple[float, str, date]] = {}
        for end, row in by_end.items():
            year = fiscal_year_from_end(end, node.get("fiscal_year_end", "12-31"))
            # For a March year-end the helper above is fed by the caller; here
            # the raw end date is returned and the caller re-labels.
            result[year] = (
                float(row["val"]),
                str(row.get("filed") or ""),
                end,
            )
        return result

    @staticmethod
    def _pick(
        facts: dict[str, Any],
        concepts: tuple[str, ...],
    ) -> dict[int, tuple[float, str, date]]:
        result = {}
        for concept in concepts:
            series = SecProvider._series(facts, concept)
            if series and "fiscal_year_end" not in facts[concept]:
                return series  # Preserve existing non-US provider behavior.
            for year, value in series.items():
                result.setdefault(year, value)
        return result

    def fetch(self, company: Company) -> tuple[list[FiscalYear], dict[str, str]]:
        ticker = company.sec_ticker
        if not ticker:
            raise DataUnavailable(f"no SEC ticker for {company.key}")
        cik = company.identity_metadata.get("cik") or self._cik(ticker)
        response = self.cache.get_json(
            SEC_FACTS.format(cik=cik), sec=True, headers={"Accept": "application/json"}
        )
        payload = response.payload
        if not isinstance(payload, dict):
            raise DataUnavailable(f"invalid SEC companyfacts for {ticker}")
        all_facts = payload.get("facts") or {}
        us_gaap = all_facts.get("us-gaap") or {}
        ifrs = all_facts.get("ifrs-full") or {}
        facts = {**ifrs, **us_gaap}
        if company.market == "US":
            facts = _annual_facts(facts, company)
        scope_facts = _annual_facts(facts, company)

        revenue = self._pick(
            facts,
            (
                "RevenuesNetOfInterestExpense",
                "Revenues",
                "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet",
                "Revenue",
            ),
        )
        net_income = self._pick(scope_facts, ("NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent", "ProfitLoss", "NetProfitLoss"))
        eps = self._pick(
            facts,
            (
                "EarningsPerShareDiluted",
                "EarningsPerShareBasicAndDiluted",
                "EarningsPerShareBasic",
            ),
        )
        equity = self._pick(scope_facts, ("StockholdersEquity", "EquityAttributableToOwnersOfParent", "Equity",
                                  "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"))
        # Undimensioned companyfacts cannot establish Class B, even for historical years.
        brk = company.key == "BRK-B"
        shares = {} if brk else self._pick(
            facts,
            (
                "WeightedAverageNumberOfDilutedSharesOutstanding",
                "WeightedAverageNumberOfSharesOutstandingBasic",
                "CommonStockSharesOutstanding",
            ),
        )
        cfo = self._pick(
            facts,
            (
                "NetCashProvidedByUsedInOperatingActivities",
                "CashFlowsFromUsedInOperatingActivities",
                "NetCashFlowsFromUsedInOperatingActivities",
            ),
        )
        capex = self._pick(
            facts,
            (
                "PaymentsToAcquirePropertyPlantAndEquipment",
                "PurchaseOfPropertyPlantAndEquipment",
                "PaymentsToAcquireProductiveAssets",
            ),
        )
        dividends_paid = self._pick(
            facts,
            (
                "PaymentsOfDividendsCommonStock",
                "PaymentsOfDividends",
                "DividendsPaid",
            ),
        )
        dps_declared = self._pick(
            facts,
            (
                "CommonStockDividendsPerShareDeclared",
                "CommonStockDividendsPerShareCashPaid",
                "DividendsPerShare",
            ),
        )
        buybacks = self._pick(
            facts,
            (
                "PaymentsForRepurchaseOfCommonStock",
                "PaymentsForRepurchaseOfEquity",
            ),
        )
        cash = self._pick(
            facts,
            (
                "CashAndCashEquivalentsAtCarryingValue",
                "CashAndCashEquivalents",
            ),
        )

        all_years = sorted(
            {
                *revenue.keys(),
                *net_income.keys(),
                *eps.keys(),
                *equity.keys(),
                *cfo.keys(),
            }
        )
        if not all_years:
            raise DataUnavailable(f"[financial_insufficient] SEC 无可用完整年度财务：{ticker}")

        years: list[FiscalYear] = []
        for year in all_years[-8:]:
            period_end = None
            for series in (revenue, net_income, equity, cfo, eps):
                if year in series:
                    period_end = series[year][2]
                    break
            if period_end is None:
                continue

            shares_value = shares.get(year, (None, "", period_end))[0]
            net_income_value = net_income.get(year, (None, "", period_end))[0]
            equity_value = equity.get(year, (None, "", period_end))[0]
            roe_evidence = _roe_pair(scope_facts, year, period_end, company.financial_currency,
                                     SEC_FACTS.format(cik=cik))
            if roe_evidence["selected"]:
                net_income_value = roe_evidence["selected"]["profit"]["value"]
                equity_value = roe_evidence["selected"]["equity"]["value"]
            eps_value = eps.get(year, (None, "", period_end))[0]
            if not brk and shares_value is None and net_income_value and eps_value:
                shares_value = net_income_value / eps_value

            dividends_value = dividends_paid.get(year, (None, "", period_end))[0]
            dps_value = dps_declared.get(year, (None, "", period_end))[0]
            dps_note = ""
            if dps_value is None and dividends_value is not None and shares_value:
                dps_value = abs(dividends_value) / shares_value
                dps_note = "derived from cash dividends paid / diluted shares"

            filed_dates = [
                value[1]
                for value in (
                    revenue.get(year),
                    net_income.get(year),
                    equity.get(year),
                    cfo.get(year),
                )
                if value and value[1]
            ]
            if roe_evidence["selected"]:
                filed_dates += [r["filed"] for r in roe_evidence["selected"].values() if r["filed"] != "未知"]
            filing_date = parse_date(max(filed_dates)) if filed_dates else None

            flags: list[str] = [roe_evidence["user_text"]]
            if dps_note:
                flags.append(dps_note)
            if company.sector == "financial":
                flags.append("银行/金融：自由现金流口径不适用，估值使用 ROE/BVPS 框架")
            if year == all_years[-1] and revenue:
                flags.append("最新财年收入可能与上一财年存在会计/合并范围变化，需读年报附注")

            years.append(
                FiscalYear(
                    year=year,
                    period_end=period_end,
                    currency=company.financial_currency,
                    revenue=revenue.get(year, (None, "", period_end))[0],
                    net_income=net_income_value,
                    eps=eps_value,
                    equity=equity_value,
                    shares=shares_value,
                    cfo=cfo.get(year, (None, "", period_end))[0],
                    capex=(
                        abs(capex[year][0]) if year in capex and capex[year][0] is not None else None
                    ),
                    cash=cash.get(year, (None, "", period_end))[0],
                    debt=None,
                    dps=dps_value,
                    dividends_paid=(
                        abs(dividends_value) if dividends_value is not None else None
                    ),
                    buybacks=(
                        abs(buybacks[year][0])
                        if year in buybacks and buybacks[year][0] is not None
                        else None
                    ),
                    roe=roe_evidence["roe"],
                    net_margin=(
                        net_income_value / revenue[year][0]
                        if net_income_value is not None
                        and year in revenue
                        and revenue[year][0]
                        else None
                    ),
                    payout=(
                        dps_value / eps_value
                        if dps_value is not None and eps_value
                        else None
                    ),
                    filing_date=filing_date,
                    sources={
                        "revenue": "SEC EDGAR companyfacts (annual FY frame)",
                        "net_income": "SEC EDGAR companyfacts (annual FY frame)",
                        "eps": "SEC EDGAR companyfacts (annual FY frame)",
                        "equity": "SEC EDGAR companyfacts (annual FY frame)",
                        "shares": ("SEC companyfacts 缺 Class B 年度股数，加权平均仅供核查" if brk
                                   else "SEC EDGAR companyfacts (diluted weighted average)"),
                        "cfo": "SEC EDGAR companyfacts (annual FY frame)",
                        "capex": "SEC EDGAR companyfacts (annual FY frame)",
                        "dps": "SEC EDGAR companyfacts (declared DPS or dividends paid / shares)",
                        "roe": roe_evidence["user_text"],
                        "roe_evidence": json.dumps(roe_evidence, ensure_ascii=False),
                    },
                    flags=flags,
                )
            )

        if not years:
            raise DataUnavailable(f"no usable SEC annual rows for {ticker}")
        notes = {
            **company.identity_metadata.get("source_notes", {}),
            "provider": "sec_edgar",
            "url": SEC_FACTS.format(cik=cik),
            "note": "SEC XBRL companyfacts; annual 10-K/20-F frames only.",
            "sec_contact": sec_contact_note(),
            "receipt": f"{response.retrieved_at}; HTTP {response.status}; sha256={response.sha256}; stale={response.stale}",
        }
        if company.financial_currency == "USD" and str(payload.get("cik", "")).zfill(10) == str(cik).zfill(10):
            from .sales_interim import interim
            notes["sales_interim"] = interim(us_gaap, response, company.key, "USD",
                years[-1].period_end.isoformat(), notes["url"], sec=True)
        if brk:
            checks = []
            for tag in ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"):
                rows = [r for r in us_gaap.get(tag, {}).get("units", {}).get("shares", [])
                        if r.get("end") and r.get("filed") and _to_float(r.get("val")) is not None]
                if rows:
                    latest = max((r["end"], r["filed"]) for r in rows)
                    checks.extend(dict(concept=tag, observation=r) for r in rows if (r["end"], r["filed"]) == latest)
            notes["brk_companyfacts"] = json.dumps(dict(cik=payload.get("cik"), source=notes["url"],
                authority="cross_check_only", sha256=response.sha256, weighted_average=checks,
                comparison="期间加权平均未拆股类，不能与时点 Class B 等同或代替该分母",
                stale=response.stale, refresh_failed=response.refresh_failed))
        return years, notes
