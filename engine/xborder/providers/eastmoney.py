"""Eastmoney F10 provider for A-share and Hong Kong fundamentals.

A-shares use the wide annual statement tables (one row per period).  Hong
Kong uses the main-indicator table for the annual series and the long-format
statements, filtered to one fiscal year at a time, for the few line items the
indicator table does not provide (attributable profit, parent equity, capex,
cash dividends paid).

The provider never guesses a missing number.  A missing field stays ``None``
and is flagged in the report.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from math import isfinite
from typing import Any

from ..cache import Cache, DataUnavailable
from ..models import Company, FiscalYear
from ..util import parse_date
from .debt import GENERAL, long_debt, wide_debt

logger = logging.getLogger(__name__)
_DEBT_COLUMNS = GENERAL  # Retain the historical reconstruction import contract.

EM_BASE = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
EM_REFERER = "https://data.eastmoney.com/"

A_MAIN = "RPT_F10_FINANCE_MAINFINADATA"
A_INCOME = "RPT_F10_FINANCE_GINCOME"
A_BALANCE = "RPT_F10_FINANCE_GBALANCE"
A_BANK_BALANCE = "RPT_F10_FINANCE_BBALANCE"
A_INSURANCE_BALANCE = "RPT_F10_FINANCE_IBALANCE"
A_SECURITIES_BALANCE = "RPT_F10_FINANCE_SBALANCE"
A_BALANCES = (A_BALANCE, A_BANK_BALANCE, A_INSURANCE_BALANCE, A_SECURITIES_BALANCE)
A_CASHFLOW = "RPT_F10_FINANCE_GCASHFLOW"
A_DIVIDEND = "RPT_SHAREBONUS_DET"

HK_MAIN = "RPT_HKF10_FN_GMAININDICATOR"
HK_PROFILE = "RPT_HKF10_INFO_ORGPROFILE"
HK_INCOME = "RPT_HKF10_FN_INCOME"
HK_BALANCE = "RPT_HKF10_FN_BALANCE"
HK_CASHFLOW = "RPT_HKF10_FN_CASHFLOW_PC"


class EmptyStatement(DataUnavailable):
    """The selected statement returned no records, rather than a transport failure."""


def _balance_evidence(row, template, profile, error="", failure=""):
    fields = dict(equity="TOTAL_PARENT_EQUITY", total_equity="TOTAL_EQUITY",
                  minority_equity="MINORITY_EQUITY", share_capital="SHARE_CAPITAL",
                  cash="CASH_DEPOSIT_PBC" if profile == "bank" else "MONETARYFUNDS")
    values = {key: _to_float(row.get(field)) for key, field in fields.items()}
    origin = row.get("_balance_source", {})
    status = failure or ("missing_period" if not row else "ok")
    if status == "missing_period":
        error = "所选模板缺少同一报告期记录"
    if status == "ok" and origin.get("refresh_failed"):
        status, error = "refresh_failed", "资产负债表来源刷新失败，未使用缓存继续估价"
    elif status == "ok" and origin.get("stale"):
        status, error = "stale", "资产负债表缓存过期，未用于继续估价"
    equity, total = values["equity"], values["total_equity"]
    if status == "ok" and (equity is None or not isfinite(equity)):
        status, error = "missing_field", "资产负债表缺少有效归母权益 TOTAL_PARENT_EQUITY"
    if status == "ok" and total is not None and equity > total:
        status, error = "conflict", "归母权益大于总权益，口径冲突"
    return dict(template=template, profile=profile, status=status, reason=error,
                period_end=str(row.get("REPORT_DATE") or "未知")[:10],
                notice_date=str(row.get("NOTICE_DATE") or "未知")[:10],
                update_date=str(row.get("UPDATE_DATE") or "未知")[:10],
                fields=fields, values=values, source=origin,
                cash_basis="现金及存放中央银行款项；非自由可分配现金" if profile == "bank" else "货币资金",
                share_capital_basis="财报币股本金额；不是股份数")


def _to_float(value: Any) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first(*values: Any) -> float | None:
    for value in values:
        number = _to_float(value)
        if number is not None:
            return number
    return None


def _sum(*values: Any) -> float | None:
    numbers = [_to_float(value) for value in values]
    numbers = [n for n in numbers if n is not None]
    return sum(numbers) if numbers else None


def _period_end_shares(indicators, balance):
    """Only use a latest-count observation historically when reported BVPS supports it."""
    equity = _to_float(balance.get("TOTAL_PARENT_EQUITY"))
    bps = _to_float(indicators.get("BPS"))
    current = _to_float(indicators.get("TOTAL_SHARE"))
    if bps not in (None, 0) and equity is not None and equity / bps > 0:
        # EPS/weighted shares reflect a period, while BPS is a period-end observation.
        # Round to RMB cents, the standard quoted precision of per-share accounts.
        if current and round(equity/current, 2) == round(bps, 2):
            return current, "eastmoney:TOTAL_SHARE reconciled to period-end parent equity / BPS"
        return equity / bps, "derived:period-end parent equity / BPS (approximate shares)"
    return None, "missing:period-end shares or equity / BPS"


def _interim_balances(balance, annual_end, main, cash_column="MONETARYFUNDS", template=A_BALANCE):
    anchors = []
    for row in balance.values():
        end, filed, updated = (_date(row, k) for k in ("REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE"))
        if end is None or end <= annual_end or filed is None:
            continue
        debt_evidence = wide_debt(row, template)
        debt = debt_evidence["value"]
        cash, equity, total = (_to_float(row.get(k)) for k in
            (cash_column, "TOTAL_PARENT_EQUITY", "TOTAL_EQUITY"))
        shares, shares_source = _period_end_shares(main.get(end.isoformat(), {}), row)
        if debt is None or (None not in (cash, debt, equity, total, shares) and cash >= 0 and debt >= 0 and 0 < equity <= total and shares > 0):
            anchors.append(dict(period_end=end.isoformat(), filed=max(filed,updated or filed).isoformat(),
                cash=cash, debt=debt, equity=equity, total_equity=total, shares=shares, shares_source=shares_source,
                debt_evidence=debt_evidence, source=f"东财F10 {template} {row.get('SECUCODE','')} 合并资产负债表；现金字段 {cash_column}"))
    return json.dumps(anchors,ensure_ascii=False)


def _gross_margin_value(revenue: Any, cost_of_sales: Any) -> float | None:
    """One gross-margin formula for both markets: (revenue - cost) / revenue.

    A-share ``OPERATE_COST`` includes depreciation/amortisation; the HK
    statement presents ``营运支出`` (operating expenses) *before* DD&A, selling
    and impairment.  The formula is shared, the statement definition is not,
    so callers must record which definition produced the number.
    """

    income = _to_float(revenue)
    cost = _to_float(cost_of_sales)
    if income is None or income == 0 or cost is None:
        return None
    return (income - cost) / income


def _date(row: dict[str, Any], key: str = "REPORT_DATE") -> date | None:
    return parse_date(row.get(key))


def _annual_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    annual = [
        row
        for row in rows
        if str(row.get("REPORT_DATE", ""))[:10].endswith("12-31")
    ]
    annual.sort(key=lambda row: str(row.get("REPORT_DATE", "")))
    return annual


def _ttm_value(rows: list[dict[str, Any]], field: str) -> float | None:
    """TTM = latest annual + current YTD - prior-year YTD, when available."""

    valid = [
        row
        for row in rows
        if row.get("REPORT_DATE") and _to_float(row.get(field)) is not None
    ]
    if not valid:
        return None
    valid.sort(key=lambda row: str(row["REPORT_DATE"]), reverse=True)
    latest = valid[0]
    latest_date = str(latest["REPORT_DATE"])[:10]
    annual = next(
        (
            row
            for row in valid
            if str(row["REPORT_DATE"])[:10].endswith("12-31")
        ),
        None,
    )
    if annual is None:
        # A lone interim year-to-date figure is not a trailing twelve months.
        return None
    annual_date = str(annual["REPORT_DATE"])[:10]
    if latest_date <= annual_date:
        return _to_float(annual.get(field))
    latest_period, annual_period = _date(latest), _date(annual)
    if (latest_period is None or annual_period is None
            or annual_period.year != latest_period.year - 1):
        return _to_float(annual.get(field))
    month_day = latest_date[4:]
    prior = next(
        (
            row
            for row in valid
            if str(row["REPORT_DATE"])[:10]
            == f"{int(latest_date[:4]) - 1}{month_day}"
        ),
        None,
    )
    if prior is None:
        return _to_float(annual.get(field))
    latest_value = _to_float(latest.get(field))
    annual_value = _to_float(annual.get(field))
    prior_value = _to_float(prior.get(field))
    if latest_value is None or annual_value is None or prior_value is None:
        return annual_value
    return annual_value + latest_value - prior_value


def _paired_ttm(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Use the same dated A-share rows for revenue and attributable profit.

    An interim value is annual YTD, not a standalone quarter.  A rolling
    twelve-month pair needs the previous calendar-year annual statement and
    the previous year's matching YTD, all with both fields.  Otherwise only a
    complete annual pair may be used, with an explicit stale-period note.
    """
    fields = ("TOTALOPERATEREVE", "PARENTNETPROFIT")
    grouped: dict[date, list[dict[str, Any]]] = {}
    for row in rows:
        period = _date(row)
        if period is not None:
            grouped.setdefault(period, []).append(row)

    def unique_latest_version(group: list[dict[str, Any]]) -> dict[str, Any] | None:
        if len(group) == 1:
            return group[0]
        # Multiple rows for the same reporting period must not be mixed.
        # If their update dates do not identify a unique newest version, the
        # available data does not prove which value is current.
        updates = [_date(row, "UPDATE_DATE") for row in group]
        if any(value is None for value in updates):
            return None
        newest = max(updates)
        latest = [row for row, updated in zip(group, updates) if updated == newest]
        return latest[0] if len(latest) == 1 else None

    def values(row: dict[str, Any] | None) -> tuple[float, float] | None:
        if row is None:
            return None
        pair = tuple(_to_float(row.get(field)) for field in fields)
        if any(number is None or not isfinite(number) for number in pair):
            return None
        return pair

    chosen = {period: unique_latest_version(group) for period, group in grouped.items()}
    latest_period = max(chosen) if chosen else None
    annual_periods = sorted((period for period in chosen
                             if (period.month, period.day) == (12, 31)
                             and values(chosen[period]) is not None), reverse=True)
    annual_period = annual_periods[0] if annual_periods else None
    annual = chosen.get(annual_period) if annual_period else None
    latest = chosen.get(latest_period) if latest_period else None
    selected = [annual] if annual is not None else []
    end = annual_period
    pair = values(annual)
    method = "完整年报（截至年报期末）" if pair is not None else "不可用：缺少同一报告行的完整年报收入和归母净利润"

    if latest_period is not None and annual_period is not None and latest_period > annual_period:
        method = "完整年报回退：最近报告期不能与相邻年报及上年同期构造完整成对 TTM"
        quarter_end = (latest_period.month, latest_period.day) in {(3, 31), (6, 30), (9, 30)}
        prior_period = date(latest_period.year - 1, latest_period.month, latest_period.day) if quarter_end else None
        prior = chosen.get(prior_period) if prior_period is not None else None
        latest_pair, prior_pair = values(latest), values(prior)
        if (quarter_end and annual_period == date(latest_period.year - 1, 12, 31)
                and latest_pair is not None and prior_pair is not None):
            annual_pair = values(annual)
            pair = tuple(a + current - previous for a, current, previous in zip(annual_pair, latest_pair, prior_pair))
            selected, end = [annual, latest, prior], latest_period
            method = "滚动十二个月：上年完整年报 + 本年同期累计 − 上年同期累计（同一报告行成对）"
    elif latest_period is not None and annual_period is not None and latest_period != annual_period:
        method = "完整年报回退：最新报告期不可用或存在版本歧义"

    def source_date(row, field):
        raw = row.get(field)
        return str(raw).strip() if raw not in (None, "") and _date(row, field) else "未知"

    components = "；".join(
        f"报告期{_date(row)}（披露{source_date(row, 'NOTICE_DATE')}，更新{source_date(row, 'UPDATE_DATE')}）"
        for row in selected
    ) or "无可核验的完整年报"
    end_row = latest if end == latest_period and len(selected) > 1 else annual
    return {
        "ttm_revenue": pair[0] if pair is not None else None,
        "ttm_net_income": pair[1] if pair is not None else None,
        "ttm_period_end": end.isoformat() if end else "未知",
        "ttm_latest_source_period": latest_period.isoformat() if latest_period else "未知",
        "ttm_latest_source_notice_date": source_date(latest, "NOTICE_DATE") if latest else "未知",
        "ttm_latest_source_update_date": source_date(latest, "UPDATE_DATE") if latest else "未知",
        "ttm_basis": method,
        "ttm_notice_date": source_date(end_row, "NOTICE_DATE") if end_row else "未知",
        "ttm_update_date": source_date(end_row, "UPDATE_DATE") if end_row else "未知",
        "ttm_components": components,
        "ttm_point_in_time_warning": "各报告及更新日期与报价日的先后尚未核验；报告期不等于披露日，也不代表报价日现金余额。",
    }


def _latest_yoy(rows: list[dict[str, Any]], field: str) -> float | None:
    """Latest reported period versus the same period one year earlier."""

    valid = [
        row
        for row in rows
        if row.get("REPORT_DATE") and _to_float(row.get(field)) is not None
    ]
    if not valid:
        return None
    valid.sort(key=lambda row: str(row["REPORT_DATE"]), reverse=True)
    latest = valid[0]
    latest_date = str(latest["REPORT_DATE"])[:10]
    prior_date = f"{int(latest_date[:4]) - 1}{latest_date[4:]}"
    prior = next(
        (row for row in valid if str(row["REPORT_DATE"])[:10] == prior_date),
        None,
    )
    if prior is None:
        return None
    latest_value = _to_float(latest.get(field))
    prior_value = _to_float(prior.get(field))
    if latest_value is None or not prior_value:
        return None
    return latest_value / prior_value - 1.0


class EastmoneyProvider:
    def __init__(self, cache: Cache):
        self.cache = cache

    def insurance_rows(self, report: str, field: str, identity: str) -> list[dict]:
        """Preserve dated raw insurance observations; share the existing HTTP cache."""
        params = dict(reportName=report, columns="ALL", filter=f'({field}="{identity}")',
                      pageNumber=1, pageSize=1000, sortColumns="REPORT_DATE", sortTypes=-1,
                      source="F10", client="PC")
        rows = []
        while True:
            response = self.cache.get_json(EM_BASE, params=params, headers={"Referer": EM_REFERER})
            payload = response.payload
            result = payload.get("result") if isinstance(payload, dict) else None
            if not isinstance(result, dict) or not result.get("data"):
                raise DataUnavailable(f"{report} {field}={identity}: {payload.get('message') if isinstance(payload, dict) else 'invalid response'}")
            source = f"Eastmoney {report} {field}={identity} page={params['pageNumber']} sha256={response.sha256}"
            if any(str(r.get(field)) != str(identity) for r in result["data"]):
                raise DataUnavailable(f"{report} 返回与 {field}={identity} 不一致的发行人记录")
            rows.extend({**r, "source": source, "cache_stale": response.stale,
                         "refresh_failed": response.refresh_failed} for r in result["data"])
            if params["pageNumber"] >= int(result.get("pages") or 1):
                return rows
            params["pageNumber"] += 1

    def insurance_financials(self, company, disclosures, quote):
        from ..insurance_data import assemble, segment_observations
        errors, income, balance, segments = [], [], [], {}

        def read(report, field, identity):
            try:
                rows = self.insurance_rows(report, field, identity)
                if any(r["refresh_failed"] or r["cache_stale"] for r in rows):
                    errors.append(f"{report} {identity} 使用已有缓存：stale={any(r['cache_stale'] for r in rows)}，"
                                  f"refresh_failed={any(r['refresh_failed'] for r in rows)}")
                return rows
            except DataUnavailable as error:
                errors.append(str(error))
                return []  # Explicit diagnostics retained; never fabricate a period.

        if company.market == "HK":
            raw = read("RPT_HKF10_FN_INCOME", "SECURITY_CODE", company.key.split(".")[0].zfill(5))
        else:
            raw = read(A_INCOME, "SECUCODE", (company.eastmoney or company.key).replace(".SS", ".SH"))
        orgs = {r.get("ORG_CODE") for r in raw if r.get("ORG_CODE")}
        if len(orgs) == 1:
            org = next(iter(orgs))
            income = read(A_INCOME, "ORG_CODE", org)
            balance = read("RPT_F10_FINANCE_IBALANCE", "ORG_CODE", org)
        else:
            errors.append(f"发行人 ORG_CODE 缺失或不唯一：{sorted(orgs)}")
        for part, code in disclosures.get("provider_entities", {}).items():
            rows = read("RPT_HKF10_FN_INCOME", "SECURITY_CODE", str(code).zfill(5))
            try:
                segments[part] = segment_observations(rows, part)
            except ValueError as error:
                errors.append(f"{part} 结构化分部损益：{error}")
            periods = sorted({str(r.get("REPORT_DATE"))[:10] for r in rows})
            standards = sorted({str(r.get("ACCOUNT_STANDARD")) for r in rows})
            errors.append(f"{part} 接口取得 {len(periods)} 期，最近期间 {periods[-4:]}，准则 {standards}；"
                          f"兼容会计口径损益 {len(segments.get(part, []))} 期，仍须逐项满足季度与披露日证据。")
        result = assemble(disclosures, income, balance, segments, quote, errors)
        result["issuer_evidence"] = [dict(security=r.get("SECUCODE", r.get("SECURITY_CODE")),
            org_code=r.get("ORG_CODE"), source=r["source"]) for r in raw[:1]]
        return result

    # ------------------------------------------------------------------
    # A-share
    # ------------------------------------------------------------------
    def _a_report(
        self,
        report_name: str,
        secucode: str,
        *,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        params = {
            "reportName": report_name,
            "columns": "ALL",
            "filter": f'(SECUCODE="{secucode}")',
            "pageNumber": 1,
            "pageSize": page_size,
            "sortColumns": "REPORT_DATE",
            "sortTypes": -1,
            "source": "F10",
            "client": "PC",
        }
        response = self.cache.get_json(
            EM_BASE, params=params, headers={"Referer": EM_REFERER}
        )
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        if not rows:
            message = payload.get("message") if isinstance(payload, dict) else ""
            raise EmptyStatement(
                f"Eastmoney A-share {report_name} returned no rows for {secucode}: {message}"
            )
        origin = dict(url=response.url, retrieved_at=response.retrieved_at, sha256=response.sha256,
                      stale=response.stale, refresh_failed=response.refresh_failed)
        return [{**row, **({"_balance_source": origin} if report_name in A_BALANCES else {}),
                 **({"_source": origin} if report_name in (A_MAIN, A_INCOME) else {})}
                for row in rows if isinstance(row, dict)]

    def _a_dividends(self, code: str) -> dict[int, tuple[float, str]]:
        params = {
            "reportName": A_DIVIDEND,
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1,
            "pageSize": 100,
            "sortColumns": "REPORT_DATE",
            "sortTypes": -1,
            "source": "F10",
            "client": "PC",
        }
        try:
            response = self.cache.get_json(
                EM_BASE, params=params, headers={"Referer": EM_REFERER}
            )
        except DataUnavailable:
            return {}
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        if not rows:
            return {}

        # Deduplicate plans that were updated/re-announced.
        plans: dict[tuple[str, float, str], dict[str, Any]] = {}
        for row in rows:
            report_date = str(row.get("REPORT_DATE", ""))[:10]
            cash_per_10 = _to_float(row.get("PRETAX_BONUS_RMB"))
            if not report_date or cash_per_10 is None:
                continue
            key = (report_date, cash_per_10, str(row.get("PLAN_NOTICE_DATE", "")))
            plans[key] = row

        by_year: dict[int, list[float]] = {}
        for (report_date, cash_per_10, _), _row in plans.items():
            year = int(report_date[:4])
            by_year.setdefault(year, []).append(cash_per_10 / 10.0)

        return {
            year: (sum(values), f"{len(values)} dividend plan(s), pre-tax cash")
            for year, values in by_year.items()
        }

    def fetch_a(self, company: Company) -> tuple[list[FiscalYear], dict[str, str]]:
        from ..industry import profile_for
        profile = profile_for(company)
        balance_template = {"bank": A_BANK_BALANCE, "insurance": A_INSURANCE_BALANCE}.get(profile, A_BALANCE)
        if any(word in company.subsector.casefold() for word in ("证券", "券商", "broker", "capital markets")):
            balance_template = A_SECURITIES_BALANCE
        secucode = company.eastmoney or f"{company.key.split('.')[0]}.SH"
        code = secucode.split(".")[0]
        all_main = self._a_report(A_MAIN, secucode)
        main = _annual_rows(all_main)

        def optional_report(report_name: str) -> list[dict[str, Any]]:
            try:
                return self._a_report(report_name, secucode)
            except DataUnavailable:
                # Banks/insurers use a different statement layout; the main
                # indicator table still supplies EPS/BVPS/ROE/profit.
                return []

        income = {
            str(r.get("REPORT_DATE", ""))[:10]: r
            for r in optional_report(A_INCOME)
        }
        balance_error, balance_failure = "", ""
        try:
            balance_rows = self._a_report(balance_template, secucode)
            if not balance_rows:
                raise EmptyStatement("接口返回空模板")
        except DataUnavailable as error:
            balance_rows = []
            balance_error = str(error)
            balance_failure = "empty" if isinstance(error, EmptyStatement) else "source_failed"
        balance = {str(r.get("REPORT_DATE", ""))[:10]: r for r in balance_rows}
        balance_receipts = {key: _balance_evidence(row, balance_template, profile)
                            for key, row in balance.items()}
        cashflow = {
            str(r.get("REPORT_DATE", ""))[:10]: r
            for r in optional_report(A_CASHFLOW)
        }
        dividends = self._a_dividends(code)

        years: list[FiscalYear] = []
        for row in main[-10:]:
            period_end = _date(row)
            if period_end is None:
                continue
            key = period_end.isoformat()
            inc = income.get(key, {})
            bal = balance.get(key, {})
            cf = cashflow.get(key, {})

            net_income = _first(row.get("PARENTNETPROFIT"), inc.get("PARENT_NETPROFIT"))
            revenue = _first(row.get("TOTALOPERATEREVE"), inc.get("TOTAL_OPERATE_INCOME"))
            eps = _first(row.get("EPSJB"), inc.get("BASIC_EPS"))
            bvps = _first(row.get("BPS"))
            flags: list[str] = []
            evidence = _balance_evidence(bal, balance_template, profile, balance_error, balance_failure)
            balance_receipts[key] = evidence
            if evidence["status"] != "ok":
                flags.append(f"该行业资产负债表接口不可用：{balance_template}，{key}，"
                             f"{evidence['reason'] or evidence['status']}；该期权益不可用于估价")
            if profile == "bank" and evidence["values"]["cash"] is not None:
                flags.append(f"{key}现金项使用 CASH_DEPOSIT_PBC（现金及存放中央银行款项），非自由可分配现金")
            # SHARE_CAPITAL is a carrying amount in financial currency, not a share count.
            share_capital = _first(bal.get("SHARE_CAPITAL"))
            latest_share_count = _first(row.get("TOTAL_SHARE"))
            implied_shares = net_income / eps if net_income is not None and eps not in (None, 0) else None
            shares, shares_source = _period_end_shares(row, bal)
            if (
                share_capital
                and latest_share_count
                and abs(share_capital / latest_share_count - 1.0) > 0.20
            ):
                flags.append(
                    f"期末股本字段({share_capital / 1e9:.2f}bn)与最新总股本"
                    f"({latest_share_count / 1e9:.2f}bn)差异>20%；"
                    "该字段可能为股本金额或加权口径，不能直接当作股份数"
                )
            equity = evidence["values"]["equity"]
            dps, dps_note = dividends.get(period_end.year, (None, ""))
            dividend_paid = _first(cf.get("ASSIGN_DIVIDEND_PORFIT"))
            if dividend_paid is None and dps is not None and shares:
                dividend_paid = dps * shares
            if dps is None and dividend_paid is not None and shares:
                dps = dividend_paid / shares
                dps_note = "derived from cash dividends paid / total shares"

            roe_pct = _first(row.get("ROEJQ"))
            gross_margin_pct = _first(row.get("XSMLL"))
            operate_cost = _first(inc.get("OPERATE_COST"))
            gross_margin: float | None = None
            gross_margin_source = "eastmoney:A-share main indicators (XSMLL)"
            if operate_cost is not None and revenue:
                gross_margin = _gross_margin_value(revenue, operate_cost)
                gross_margin_source = (
                    "derived: (营业总收入-营业成本)/营业总收入；"
                    "营业成本含折旧摊销"
                )
                if (
                    gross_margin is not None
                    and gross_margin_pct is not None
                    and abs(gross_margin_pct / 100.0 - gross_margin) > 0.005
                ):
                    flags.append(
                        f"F10 XSMLL={gross_margin_pct:.2f}% 与利润表推导毛利率"
                        f" {gross_margin * 100:.2f}% 差异>0.5pp；采用利润表推导口径"
                    )
            elif gross_margin_pct is not None:
                gross_margin = gross_margin_pct / 100.0
                flags.append(
                    "缺少利润表营业成本，毛利率退回 F10 XSMLL；该口径未与报表独立核对"
                )
            if company.dual_listing and str(company.dual_listing).upper().endswith(".HK"):
                flags.append(
                    "A股毛利率为营业成本口径（含折旧摊销）；港股 F10/报表的营运支出是否含"
                    "折旧摊销、销售或减值需按公司逐项核对，不可按统一规则推广；"
                    "本次未完成 A/H 成本项目逐项对账，毛利率尚未完全调节一致，不可直接横比。"
                )
            debt_evidence = wide_debt(bal, balance_template, evidence["reason"] if evidence["status"] != "ok" else "")
            debt = debt_evidence["value"]

            if dps_note and "derived" in dps_note:
                flags.append(dps_note)
            if implied_shares and shares and eps and eps > 0:
                if abs(implied_shares / shares - 1) > 0.03:
                    flags.append(
                        f"EPS 隐含加权股本({implied_shares / 1e9:.2f}bn)与期末股本字段"
                        f"({shares / 1e9:.2f}bn)差异>3%；期末股本字段可能为股本金额或"
                        "加权口径；市值/PE 分母需通过股数冲突检查"
                    )

            sources = {
                "revenue": "eastmoney:A-share main indicators",
                "net_income": "eastmoney:A-share main indicators",
                "eps": "eastmoney:A-share main indicators",
                "bvps": "eastmoney:A-share main indicators",
                "equity": "eastmoney:A-share balance sheet",
                "shares": shares_source,
                "shares_evidence": json.dumps(dict(source=f"Eastmoney {balance_template} TOTAL_PARENT_EQUITY / {A_MAIN} BPS",
                    period_end=key, equity=equity, bps=bvps, total_share=latest_share_count,
                    main_notice_date=str(row.get("NOTICE_DATE") or "未知")[:10],
                    balance_notice_date=str(bal.get("NOTICE_DATE") or "未知")[:10],
                    main_source=row.get("_source", {}), balance_source=bal.get("_balance_source", {})), ensure_ascii=False),
                "gross_margin": gross_margin_source,
                "cfo": "eastmoney:A-share cash-flow statement",
                "capex": "eastmoney:A-share cash-flow statement",
                "depreciation": "eastmoney:FA_IR_DEPR (OILGAS_BIOLOGY_DEPR alias)",
                "investment_income_cash": "eastmoney:RECEIVE_INVEST_INCOME (cash, not accounting investment profit)",
                "total_equity": "eastmoney:TOTAL_EQUITY (including minority interests)",
                "cash": "eastmoney:A-share balance sheet",
                "debt": "eastmoney:A-share balance sheet (interest-bearing approximation)",
                "dps": "eastmoney:A-share dividend history",
                "dividends_paid": "eastmoney:A-share cash-flow statement",
                "roe": "eastmoney:A-share main indicators (weighted ROE)",
            }
            for field, column in evidence["fields"].items():
                sources[field] = (f"Eastmoney {balance_template}:{column}; 报告期 {key}; "
                                  f"披露 {evidence['notice_date']}; 更新 {evidence['update_date']}")
            sources["balance_sheet"] = json.dumps(evidence, ensure_ascii=False)
            sources["debt_evidence"] = json.dumps(debt_evidence, ensure_ascii=False)

            years.append(
                FiscalYear(
                    year=period_end.year,
                    period_end=period_end,
                    currency=company.financial_currency,
                    revenue=revenue,
                    net_income=net_income,
                    eps=eps,
                    bvps=bvps,
                    equity=equity,
                    shares=shares,
                    cfo=_first(cf.get("NETCASH_OPERATE")),
                    capex=_first(cf.get("CONSTRUCT_LONG_ASSET")),
                    depreciation=_first(cf.get("FA_IR_DEPR"), cf.get("OILGAS_BIOLOGY_DEPR")),
                    investment_income_cash=_first(cf.get("RECEIVE_INVEST_INCOME")),
                    total_equity=_first(bal.get("TOTAL_EQUITY")),
                    cash=evidence["values"]["cash"],
                    debt=debt,
                    dps=dps,
                    dividends_paid=dividend_paid,
                    roe=roe_pct / 100.0 if roe_pct is not None else None,
                    net_margin=(
                        net_income / revenue
                        if net_income is not None and revenue
                        else None
                    ),
                    gross_margin=gross_margin,
                    payout=(dps / eps) if dps is not None and eps else None,
                    filing_date=_date(row, "NOTICE_DATE"),
                    sources=sources,
                    flags=flags,
                )
            )

        if not years:
            raise DataUnavailable(f"no annual A-share data for {company.key}")
        share_row = max((r for r in all_main if _date(r)), key=lambda r: _date(r), default={})
        share_period = str(share_row.get("REPORT_DATE") or "未知")[:10]
        current_shares = _first(share_row.get("TOTAL_SHARE"))
        paired_ttm = _paired_ttm(all_main)
        ttm_revenue = paired_ttm.pop("ttm_revenue")
        ttm_net_income = paired_ttm.pop("ttm_net_income")
        # A fallback annual pair may predate the newest FiscalYear when the
        # latest annual row lacks one of the two fields (the income statement
        # can still supply the missing profit).  Opening the model from that
        # older pair while using the newest balance-sheet cash/equity would
        # span two reporting periods, so keep the provenance but withhold the
        # values instead of silently mixing periods.
        ttm_end = parse_date(paired_ttm.get("ttm_period_end"))
        if ttm_end is None or ttm_end < years[-1].period_end:
            if ttm_revenue is not None or ttm_net_income is not None:
                paired_ttm["ttm_basis"] = (
                    f"不可用：成对TTM报告期{ttm_end.isoformat() if ttm_end else '未知'}"
                    f"早于最新完整财年{years[-1].period_end.isoformat()}，"
                    "不能与最新现金流/资产负债表拼接"
                )
                paired_ttm["ttm_point_in_time_warning"] = (
                    "成对TTM期间与最新完整财年不一致，已停止使用该TTM数据；"
                    "报告期不等于披露日，也不代表报价日现金余额。"
                )
            ttm_revenue = None
            ttm_net_income = None
        latest_yoy_revenue = _latest_yoy(all_main, "TOTALOPERATEREVE")
        latest_yoy_net_income = _latest_yoy(all_main, "PARENTNETPROFIT")
        # The latest two fiscal years cover the preceding annual and matching
        # YTD for a rolling period on either side of the last annual release.
        comparative_start = date(years[max(0, len(years) - 2)].year, 1, 1)
        return years, {
            "provider": "eastmoney",
            "revenue_observations": json.dumps([dict(as_of=str(r.get("REPORT_DATE"))[:10],
                notice_date=str(r.get("NOTICE_DATE") or "未知")[:10], update_date=str(r.get("UPDATE_DATE") or "未知")[:10],
                value=_to_float(r.get("TOTALOPERATEREVE")), source=f"Eastmoney {A_MAIN}.TOTALOPERATEREVE",
                origin=r.get("_source", {})) for r in all_main], ensure_ascii=False),
            "balance_sheet": json.dumps(dict(template=balance_template, profile=profile,
                periods=balance_receipts), ensure_ascii=False),
            "main_url": f"{EM_BASE}?reportName={A_MAIN}&filter=(SECUCODE=\"{secucode}\")",
            "cas_earnings": json.dumps([
                dict(period_end=str(end), filed=str(row.get("NOTICE_DATE") or "")[:10] or None,
                     updated=str(row.get("UPDATE_DATE") or "")[:10] or None, profit=_to_float(row.get("PARENTNETPROFIT")),
                     eps=_to_float(row.get("EPSJB")), shares=_to_float(row.get("TOTAL_SHARE")))
                for row in all_main if (end := _date(row)) and end >= comparative_start]),
            "interim_balances": _interim_balances(balance, years[-1].period_end,
                {str(row["REPORT_DATE"])[:10]: row for row in all_main},
                "CASH_DEPOSIT_PBC" if profile == "bank" else "MONETARYFUNDS", balance_template),
            "statement_note": "A-share annual reports via Eastmoney F10; currency CNY.",
            "current_shares": str(current_shares) if current_shares else "",
            "shares_as_of": share_period,  # Disclosure period, not a claim of live shares at quote time.
            "current_shares_evidence": json.dumps(dict(source=f"Eastmoney {A_MAIN} TOTAL_SHARE ({company.key})",
                field="TOTAL_SHARE", value=current_shares, authority="direct_disclosure",
                observed_at=share_period, record_period=share_period,
                notice_date=str(share_row.get("NOTICE_DATE") or "未知")[:10],
                update_date=str(share_row.get("UPDATE_DATE") or "未知")[:10],
                origin=share_row.get("_source", {}),
                observations=[dict(value=_to_float(r.get("TOTAL_SHARE")), period=share_period,
                                   source=f"Eastmoney {A_MAIN} TOTAL_SHARE", notice_date=str(r.get("NOTICE_DATE") or "未知")[:10])
                              for r in all_main if str(r.get("REPORT_DATE") or "")[:10] == share_period]), ensure_ascii=False),
            "ttm_revenue": str(ttm_revenue) if ttm_revenue is not None else "",
            "ttm_net_income": str(ttm_net_income) if ttm_net_income is not None else "",
            **paired_ttm,
            "latest_yoy_revenue": str(latest_yoy_revenue) if latest_yoy_revenue is not None else "",
            "latest_yoy_net_income": str(latest_yoy_net_income) if latest_yoy_net_income is not None else "",
        }

    # ------------------------------------------------------------------
    # Hong Kong
    # ------------------------------------------------------------------
    def _hk_main(self, code: str) -> list[dict[str, Any]]:
        params = {
            "reportName": HK_MAIN,
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1,
            "pageSize": 100,
            "sortColumns": "REPORT_DATE",
            "sortTypes": -1,
            "source": "F10",
            "client": "PC",
        }
        response = self.cache.get_json(
            EM_BASE, params=params, headers={"Referer": EM_REFERER}
        )
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        if not rows:
            raise EmptyStatement(f"Eastmoney HK main indicators returned no rows for {code}")
        annual = [r for r in rows if "/FY" in str(r.get("REPORT_TYPE", ""))]
        annual.sort(key=lambda r: str(r.get("REPORT_DATE", "")))
        if annual:
            interims = [dict(end=str(r["REPORT_DATE"])[:10], filed=str(r.get("NOTICE_DATE") or "")[:10])
                        for r in rows if "/Q6" in str(r.get("REPORT_TYPE")) and r.get("REPORT_DATE")]
            annual[-1] = dict(annual[-1], interims=interims)
        return annual

    def _hk_statement(
        self,
        report_name: str,
        code: str,
        period_end: date, *, interim=False,
    ) -> dict[str, float | None]:
        date_text = period_end.isoformat()
        from .hk_cashflow import TABLE
        if report_name == TABLE:
            from .hk_cashflow import parse
            params = dict(reportName=TABLE, columns="ALL",
                filter=f'(SECUCODE="{code}.HK")(REPORT_DATE=\'{date_text}\')',
                pageNumber=1, pageSize=1000, source="F10", client="PC")
            try:
                response = self.cache.get_json(EM_BASE, params=params, headers={"Referer": EM_REFERER})
                if response.stale or response.refresh_failed:
                    raise DataUnavailable("原币现金流过期或刷新失败，未沿用")
                return parse(response.payload, code, date_text, dict(url=response.url,
                    retrieved_at=response.retrieved_at, sha256=response.sha256), interim=interim)
            except DataUnavailable as error:
                from .hk_statements import Statement
                return Statement({}, dict(table=TABLE, status="source_failed", period_end=date_text,
                    reason=str(error), currency=None, fields={}, url=EM_BASE, request=params))
        params = {
            "reportName": report_name,
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")(REPORT_DATE=\'{date_text}\')',
            "pageNumber": 1,
            "pageSize": 1000,
            "source": "F10",
            "client": "PC",
        }
        from .hk_statements import Statement
        response = self.cache.get_json(EM_BASE, params=params, headers={"Referer": EM_REFERER})
        if response.stale or response.refresh_failed:
            raise DataUnavailable(f"{report_name} {code} {date_text}: stale={response.stale}, refresh_failed={response.refresh_failed}；未沿用失效三表")
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        rows = rows or []
        currencies = {r.get("CURRENCY_CODE") for r in rows}
        if rows and report_name != HK_CASHFLOW and (len(currencies) != 1 or not all(currencies)):
            raise DataUnavailable(f"{report_name} {code}: 报表币种未知或冲突")
        values = {}
        for row in rows:
            if row.get("SECURITY_CODE") != code or str(row.get("REPORT_DATE"))[:10] != date_text:
                raise DataUnavailable(f"{report_name}: 证券身份或报告期冲突")
            key, value = str(row.get("STD_ITEM_CODE")), _to_float(row.get("AMOUNT"))
            if key in values and values[key] != value:
                raise DataUnavailable(f"{report_name} {code} {key}: 同期字段冲突")
            if value is not None and not isfinite(value):
                raise DataUnavailable(f"{report_name} {code} {key}: 非有限金额")
            values[key] = value
        receipt = dict(table=report_name, period_end=date_text,
            currency=next(iter(currencies)) if currencies else None,
            status="ok" if rows else "source_failed" if payload.get("success") is False else "missing",
            reason=payload.get("message") if not rows else "原币报表字段",
            notice_date="未知", url=response.url,
            retrieved_at=response.retrieved_at, sha256=response.sha256,
            stale=response.stale, refresh_failed=response.refresh_failed)
        if rows and report_name == HK_CASHFLOW:
            # This PC table has no currency column and demonstrably converts
            # non-CNY reporters. Do not infer an FX rate from another line item.
            receipt.update(status="currency_unverified", raw_values=values,
                           reason="现金流PC接口未披露金额币种；原币现金流接口不可得，未使用换算金额")
            values = {}
        receipt["complete"] = bool(rows) and result.get("pages") == 1 and result.get("count") == len(rows)
        return Statement(values, receipt, rows)

    def _hk_balance(self, code, period_end):
        from .hk_statements import Statement
        try:
            return self._hk_statement(HK_BALANCE, code, period_end)
        except DataUnavailable as error:
            return Statement({}, dict(table=HK_BALANCE, period_end=period_end.isoformat(),
                status="source_failed", reason=str(error), complete=False,
                notice_date="未知", url=EM_BASE, retrieved_at="未知"))

    def _fetch_hk_financial_from_statements(
        self, company: Company, code: str
    ) -> tuple[list[FiscalYear], dict[str, str]]:
        from .hk_statements import evidence, fields, notes
        years: list[FiscalYear] = []
        current_year = date.today().year
        for year in range(current_year - 7, current_year):
            period_end = date(year, 12, 31)
            income = self._hk_statement(HK_INCOME, code, period_end)
            balance = self._hk_balance(code, period_end)
            cashflow = self._hk_statement(HK_CASHFLOW, code, period_end)
            if not income:
                continue
            receipts = evidence((income, balance, cashflow), company.financial_currency)
            debt_evidence = long_debt(balance)
            template, mapping, values = fields(income, balance)
            revenue, net_income, eps, equity, cash = (values[k] for k in ("revenue", "net_income", "eps", "equity", "cash"))
            shares = (
                net_income / eps
                if net_income is not None and eps not in (None, 0)
                else None
            )
            bvps = equity / shares if equity and shares else None
            dividends_paid = _first(cashflow.get("007004"))
            dps = (
                abs(dividends_paid) / shares
                if dividends_paid is not None and shares
                else None
            )
            years.append(
                FiscalYear(
                    year=year,
                    period_end=period_end,
                    currency=company.financial_currency,
                    revenue=revenue,
                    net_income=net_income,
                    eps=eps,
                    bvps=bvps,
                    equity=equity,
                    shares=shares,
                    cash=cash,
                    debt=debt_evidence["value"],
                    cfo=cashflow.get("003999"),
                    capex=abs(cashflow["005005"]) if cashflow.get("005005") is not None else None,
                    dps=dps,
                    dividends_paid=abs(dividends_paid) if dividends_paid is not None else None,
                    roe=net_income / equity if net_income and equity else None,
                    net_margin=net_income / revenue if net_income and revenue else None,
                    payout=dps / eps if dps is not None and eps else None,
                    sources={
                        "debt_evidence": json.dumps(debt_evidence, ensure_ascii=False),
                        "statement_evidence": json.dumps(dict(period_end=period_end.isoformat(),
                            template=template, fields=mapping, statements=receipts,
                            missing=[k for k,v in {**values, "cfo": cashflow.get("003999"),
                                "capex": cashflow.get("005005"), "dividends_paid": dividends_paid}.items() if v is None]), ensure_ascii=False),
                        "revenue": "eastmoney:HK income statement (operating income)",
                        "net_income": "eastmoney:HK income statement (attributable profit)",
                        "eps": "eastmoney:HK income statement (basic EPS)",
                        "bvps": "derived: parent equity / shares",
                        "equity": "eastmoney:HK balance sheet (parent equity)",
                        "shares": "derived: attributable profit / EPS",
                        "dps": "derived: cash dividends paid / shares",
                        "roe": "derived: attributable profit / parent equity",
                    },
                    flags=[
                        f"港股主指标表不可得，使用{template}原币财务报表及基本EPS推导 BVPS/DPS；"
                        "DPS 可能包含上一年度末期股息",
                        "无法独立校验股数口径：报表未提供独立股份数字段，"
                        "股本由归母净利润/EPS 反推，EPS 与股数无法互相验证",
                    ],
                )
            )
        if not years:
            raise DataUnavailable(
                f"no annual HK statement data for {company.key}; "
                "the company may be a bank/insurer with a different layout"
            )
        return years, {
            "provider": "eastmoney_hk_statements",
            "hk_statement_evidence": notes(years),
            "main_url": f"{EM_BASE}?reportName={HK_INCOME}&filter=(SECURITY_CODE=\"{code}\")",
            "statement_note": (
                "HK bank/insurer fallback: annual income/balance/cash-flow statements; "
                "EPS/BVPS/DPS are derived from reported line items."
            ),
        }

    def _hk_share_notes(self, company: Company, code: str) -> dict[str, str]:
        """Current listed shares, never registered capital or a historical backfill."""
        source = f"Eastmoney {HK_PROFILE}.HK_SHARES"
        evidence = dict(source=source, field="HK_SHARES", interface=HK_PROFILE,
                        authority="direct_disclosure", value=None, as_of="未知",
                        record_period="未知", status="missing", reason="缺少 HK_SHARES",
                        scope="unknown", observations=[])
        params = dict(reportName=HK_PROFILE, columns="ALL", filter=f'(SECUCODE="{code}.HK")',
                      pageNumber=1, pageSize=5, source="F10", client="PC")
        try:
            response = self.cache.get_json(EM_BASE, params=params, headers={"Referer": EM_REFERER})
            evidence.update(url=response.url, retrieved_at=response.retrieved_at, sha256=response.sha256,
                            stale=response.stale, refresh_failed=response.refresh_failed)
            payload = response.payload
            result = payload.get("result") if isinstance(payload, dict) else None
            rows = result.get("data") if isinstance(result, dict) else None
            rows = [r for r in (rows or []) if isinstance(r, dict)]
            evidence["raw_records"] = [{k: r.get(k) for k in (
                "SECUCODE", "HK_SHARES", "REG_CAPITAL", "REG_PLACE", "REPORT_DATE", "UPDATE_DATE")} for r in rows]
            if response.refresh_failed or response.stale:
                evidence.update(status="source_failed" if response.refresh_failed else "stale",
                                reason="HK_SHARES 刷新失败或缓存过期，未使用缓存股数继续估价")
            elif not isinstance(result, dict) or payload.get("success") is False:
                evidence.update(status="source_failed", reason="HK_SHARES 接口未返回有效结果")
            elif any(r.get("SECUCODE") != f"{code}.HK" for r in rows):
                evidence.update(status="conflict", reason="HK_SHARES 返回证券身份不一致")
            elif rows:
                values = [_to_float(r.get("HK_SHARES")) for r in rows]
                if any(v is None or not isfinite(v) or v <= 0 for v in values) or any(isinstance(r.get("HK_SHARES"), bool) for r in rows):
                    evidence["reason"] = "缺少有效字段 RPT_HKF10_INFO_ORGPROFILE.HK_SHARES"
                elif len(set(values)) != 1:
                    evidence.update(status="conflict", reason="同次公司概况返回相互冲突的 HK_SHARES")
                else:
                    row = rows[0]
                    # Profile has no share observation date today. Listing/founding
                    # dates and retrieval time must never masquerade as that date.
                    evidence.update(value=values[0], status="ok", reason="直接披露股数优先",
                                    scope="hk_listed_issued_shares")
                    place = str(row.get("REG_PLACE") or "")
                    mainland = "中国" in place and not any(x in place for x in ("香港", "澳门", "台湾"))
                    if company.dual_listing or mainland or not place:
                        evidence.update(status="scope_unverified", scope="h_shares_only_or_unverified",
                                        reason="HK_SHARES 仅覆盖 H 股部分或全公司口径未核实；不能用作合并财务分母")
        except DataUnavailable as error:
            evidence.update(status="source_failed", reason=f"HK_SHARES 来源失败：{error}")
        evidence["disclosure"] = (
            "股数来自港交所披露的已发行股本（东方财富公司概况 HK_SHARES 转录，未独立复核港交所原始公告）；"
            "字段覆盖香港上市股份，非 A 股 TOTAL_SHARE 总股本；REG_CAPITAL 是注册资本金额，不作股数。"
            f"股数观察日期未知；抓取时间 {evidence.get('retrieved_at', '未知')}。"
            + ("采用该披露值作为当前分母，不回填历史股数。" if evidence["status"] == "ok" else
               f"已暂停估价：{evidence['reason']}。"))
        return dict(current_shares=str(evidence["value"]) if evidence["status"] == "ok" else "",
                    shares_as_of="未知", current_shares_evidence=json.dumps(evidence, ensure_ascii=False))

    def fetch_hk(self, company: Company) -> tuple[list[FiscalYear], dict[str, str]]:
        code = (company.eastmoney or company.key).split(".")[0].zfill(5)
        years, notes = self._fetch_hk_history(company)
        return years, {**notes, **self._hk_share_notes(company, code)}

    def _fetch_hk_history(self, company: Company) -> tuple[list[FiscalYear], dict[str, str]]:
        from .hk_statements import evidence, fields, notes
        code = (company.eastmoney or company.key).split(".")[0].zfill(5)
        try:
            main = self._hk_main(code)
        except EmptyStatement:
            # HK banks/insurers often have no GMAININDICATOR rows.  Their
            # statements still carry attributable profit, EPS and parent
            # equity, so derive the same per-share series from the statements.
            return self._fetch_hk_financial_from_statements(company, code)
        years: list[FiscalYear] = []

        for row in main[-10:]:
            period_end = _date(row)
            if period_end is None:
                continue
            income = self._hk_statement(HK_INCOME, code, period_end)
            balance = self._hk_balance(code, period_end)
            from ..holding import amounts, dominates
            from .hk_cashflow import TABLE, qualify
            raw = amounts(income, balance)
            remittance = dominates(company, raw, _first(row.get("OPERATE_INCOME"), income.get("004001999")),
                                    _first(income.get("004025002")))
            cashflow = (qualify(self._hk_statement(TABLE, code, period_end), income, company.financial_currency)
                        if remittance else self._hk_statement(HK_CASHFLOW, code, period_end))
            receipts = evidence((income, balance, cashflow), company.financial_currency)
            debt_evidence = long_debt(balance)
            if income and fields(income, balance)[0] != "004":
                return self._fetch_hk_financial_from_statements(company, code)

            revenue = _first(row.get("OPERATE_INCOME"), income.get("004001999"))
            net_income_total = _first(row.get("HOLDER_PROFIT"))
            net_income = _to_float(income.get("004025002"))
            minority = _first(income.get("004025001"))
            eps = _first(row.get("BASIC_EPS"))
            bvps = _first(row.get("BPS"))
            per_revenue = _first(row.get("PER_OI"))
            eps_implied_shares = (
                net_income / eps
                if net_income is not None and eps not in (None, 0)
                else None
            )
            flags: list[str] = []
            # Prefer a share count that is independent of the EPS equation.
            # Revenue / per-share revenue (PER_OI) is a genuine cross-check;
            # net_income / EPS must never be used to "verify" itself.
            if revenue and per_revenue:
                shares = revenue / per_revenue
                shares_source = (
                    "derived: revenue / F10 per-share revenue (PER_OI), "
                    "independent of EPS"
                )
                shares_check = "revenue_per_share"
            else:
                shares = eps_implied_shares
                shares_source = (
                    "derived: attributable net income / EPS "
                    "(no independent share-count field)"
                )
                shares_check = "eps_implied"
                if eps_implied_shares is not None:
                    flags.append(
                        "无法独立校验股数口径：F10 缺少每股营业收入等独立股数字段，"
                        "股本只能由归母净利润/EPS 反推，EPS 与股数无法互相验证"
                    )
            if (
                shares is not None
                and eps_implied_shares is not None
                and shares_check == "revenue_per_share"
                and abs(eps_implied_shares / shares - 1.0) > 0.03
            ):
                flags.append(
                    f"EPS 隐含股本({eps_implied_shares / 1e9:.2f}bn)与营收/每股营收隐含股本"
                    f"({shares / 1e9:.2f}bn)差异>3%；两者来自独立字段，股数口径需核对"
                )

            equity = _first(balance.get("004030999"))
            cash = _first(balance.get("004002010"))

            dividends_paid = _first(cashflow.get("007004"))
            cfo = _first(cashflow.get("003999"))
            capex = _first(cashflow.get("005005"))
            dps = None
            dps_note = ""
            if not remittance and dividends_paid is not None and shares:
                dps = abs(dividends_paid) / shares
                dps_note = (
                    "derived from cash dividends paid / derived shares; "
                    "cash-flow timing may include prior-year final dividend"
                )

            roe_pct = _first(row.get("ROE_AVG"))
            payout_pct = _first(row.get("DIVI_RATIO"))
            gross_margin_pct = _first(row.get("GROSS_PROFIT_RATIO"))
            operating_expense = _first(income.get("004005001"))
            gross_profit = _first(income.get("004007999"))
            depreciation = _first(income.get("004010008"))
            gross_margin: float | None = None
            gross_margin_source = "eastmoney:HK main indicators (GROSS_PROFIT_RATIO)"
            if revenue and operating_expense is not None:
                gross_margin = _gross_margin_value(revenue, operating_expense)
                gross_margin_source = (
                    "derived: (营运收入-营运支出)/营运收入；"
                    "营运支出是否含折旧摊销/销售/减值需按公司报表逐项核对"
                )
                if (
                    gross_margin is not None
                    and gross_margin_pct is not None
                    and abs(gross_margin_pct / 100.0 - gross_margin) > 0.005
                ):
                    flags.append(
                        f"HK 主指标毛利率 {gross_margin_pct:.2f}% 与利润表推导"
                        f" {gross_margin * 100:.2f}% 差异>0.5pp；采用利润表推导口径"
                    )
                if gross_margin is not None and depreciation is not None and revenue:
                    comparable = gross_margin - depreciation / revenue
                    flags.append(
                        "港股毛利率按本期利润表的营运支出口径："
                        f"{gross_margin * 100:.2f}%；若扣除折旧约 "
                        f"{comparable * 100:.2f}%（仅解释部分差异，仍未与A股逐项对账）。"
                        "不同港股公司的列示口径可能不同，不可按统一规则推广或直接横比；"
                        "A/H 毛利率尚未完全调节一致。"
                    )
            elif revenue and gross_profit is not None:
                gross_margin = gross_profit / revenue
                gross_margin_source = "derived: 综合损益表毛利/营运收入"
                if (
                    gross_margin_pct is not None
                    and abs(gross_margin_pct / 100.0 - gross_margin) > 0.005
                ):
                    flags.append(
                        f"HK 主指标毛利率 {gross_margin_pct:.2f}% 与综合损益表毛利/营运收入"
                        f" {gross_margin * 100:.2f}% 差异>0.5pp；采用报表口径"
                    )
            elif gross_margin_pct is not None:
                gross_margin = gross_margin_pct / 100.0
                flags.append(
                    "缺少港股综合损益表营运支出，毛利率退回 F10 主指标；"
                    "该口径未与报表独立核对，不可直接与 A 股毛利率横比"
                )

            if minority is not None and net_income_total:
                flags.append(
                    f"HK main indicator HOLDER_PROFIT 为总净利润；归母净利润取自利润表"
                    f"（少数股东损益 {minority / 1e9:.2f}bn）"
                )
            if dps_note:
                flags.append(dps_note)
            payout_derived = (dps / eps) if dps is not None and eps else None
            payout_provider = payout_pct / 100.0 if payout_pct is not None else None
            if (
                payout_derived is not None
                and payout_provider is not None
                and abs(payout_derived - payout_provider) > 0.05
            ):
                flags.append(
                    f"Eastmoney DIVI_RATIO={payout_provider:.1%} 与总现金分红/净利润"
                    f"={payout_derived:.1%} 差异>5pp；优先使用总现金分红口径"
                )

            sources = {
                "equity_method": json.dumps(dict(amounts(income, balance), interims=row.get("interims", []))),
                "revenue": "eastmoney:HK main indicators",
                "net_income": "eastmoney:HK income statement (attributable)",
                "eps": "eastmoney:HK main indicators",
                "bvps": "eastmoney:HK main indicators",
                "equity": "eastmoney:HK balance sheet (parent equity)",
                "shares": shares_source,
                "gross_margin": gross_margin_source,
                "cfo": "eastmoney:HK cash-flow statement",
                "capex": "eastmoney:HK cash-flow statement (purchase of fixed assets)",
                "cash": "eastmoney:HK balance sheet",
                "dps": "derived: cash dividends paid / shares",
                "dividends_paid": "eastmoney:HK cash-flow statement",
                "payout": ("derived: total cash dividends paid / attributable net income" if payout_derived is not None
                           else "eastmoney:HK main indicators DIVI_RATIO" if payout_provider is not None else "missing:payout"),
                "roe": "eastmoney:HK main indicators (average ROE)",
            }

            years.append(
                FiscalYear(
                    year=period_end.year,
                    period_end=period_end,
                    currency=company.financial_currency,
                    revenue=revenue,
                    net_income=net_income,
                    eps=eps,
                    bvps=bvps,
                    equity=equity,
                    shares=shares,
                    cfo=cfo,
                    capex=capex,
                    cash=cash,
                    debt=debt_evidence["value"],
                    dps=dps,
                    dividends_paid=dividends_paid,
                    investment_income_cash=cashflow.get("005002"),
                    roe=roe_pct / 100.0 if roe_pct is not None else None,
                    net_margin=(net_income / revenue) if net_income and revenue else None,
                    gross_margin=gross_margin,
                    payout=(
                        payout_derived
                        if payout_derived is not None
                        else payout_provider
                    ),
                    filing_date=_date(row, "NOTICE_DATE"),
                    sources={**sources, "debt_evidence": json.dumps(debt_evidence, ensure_ascii=False), "statement_evidence": json.dumps(dict(
                        period_end=period_end.isoformat(), template="004", statements=receipts,
                        missing=[k for k,v in dict(net_income=net_income, equity=equity, cash=cash,
                            cfo=cfo, capex=capex, dividends_paid=dividends_paid).items() if v is None]), ensure_ascii=False)},
                    flags=flags,
                )
            )

        if not years:
            raise DataUnavailable(f"no annual HK data for {company.key}")
        return years, {
            "provider": "eastmoney_hk",
            "hk_statement_evidence": notes(years),
            "main_url": f"{EM_BASE}?reportName={HK_MAIN}&filter=(SECURITY_CODE=\"{code}\")",
            "statement_note": (
                "HK annual reports via Eastmoney F10; financial currency is the "
                "company's reporting currency, price currency may differ."
            ),
        }
