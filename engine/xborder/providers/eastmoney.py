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

import logging
from datetime import date
from typing import Any

from ..cache import Cache, DataUnavailable
from ..models import Company, FiscalYear
from ..util import parse_date

logger = logging.getLogger(__name__)

EM_BASE = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
EM_REFERER = "https://data.eastmoney.com/"

A_MAIN = "RPT_F10_FINANCE_MAINFINADATA"
A_INCOME = "RPT_F10_FINANCE_GINCOME"
A_BALANCE = "RPT_F10_FINANCE_GBALANCE"
A_CASHFLOW = "RPT_F10_FINANCE_GCASHFLOW"
A_DIVIDEND = "RPT_SHAREBONUS_DET"

HK_MAIN = "RPT_HKF10_FN_GMAININDICATOR"
HK_INCOME = "RPT_HKF10_FN_INCOME_PC"
HK_BALANCE = "RPT_HKF10_FN_BALANCE_PC"
HK_CASHFLOW = "RPT_HKF10_FN_CASHFLOW_PC"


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
        return _to_float(latest.get(field))
    annual_date = str(annual["REPORT_DATE"])[:10]
    if latest_date <= annual_date:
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
            raise DataUnavailable(
                f"Eastmoney A-share {report_name} returned no rows for {secucode}: {message}"
            )
        return [row for row in rows if isinstance(row, dict)]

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
        balance = {
            str(r.get("REPORT_DATE", ""))[:10]: r
            for r in optional_report(A_BALANCE)
        }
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
            # TOTAL_SHARE in the main-indicator table is the *latest* share
            # count repeated on every historical row, not the period-end
            # count.  Balance-sheet share capital is the period-end proxy, but
            # it is sometimes a capital *amount* or another capital line; the
            # repository reconciles >20% deviations against the current count.
            share_capital = _first(bal.get("SHARE_CAPITAL"))
            latest_share_count = _first(row.get("TOTAL_SHARE"))
            implied_shares = (
                net_income / eps
                if net_income is not None and eps not in (None, 0)
                else None
            )
            shares = _first(share_capital, latest_share_count, implied_shares)
            shares_source = (
                "eastmoney:A-share balance sheet (share capital)"
                if share_capital
                else "eastmoney:A-share main indicators (latest total shares)"
                if latest_share_count
                else "derived: attributable net income / EPS"
            )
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
            equity = _first(
                bal.get("TOTAL_PARENT_EQUITY"),
                (bvps * shares) if bvps and shares else None,
            )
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
            debt = _sum(
                bal.get("SHORT_LOAN"),
                bal.get("LONG_LOAN"),
                bal.get("BOND_PAYABLE"),
                bal.get("SHORT_BOND_PAYABLE"),
                bal.get("NONCURRENT_LIAB_1YEAR"),
                bal.get("LEASE_LIAB"),
            )

            if dps_note and "derived" in dps_note:
                flags.append(dps_note)
            if implied_shares and shares and eps and eps > 0:
                if abs(implied_shares / shares - 1) > 0.03:
                    flags.append(
                        f"EPS 隐含加权股本({implied_shares / 1e9:.2f}bn)与期末股本字段"
                        f"({shares / 1e9:.2f}bn)差异>3%；期末股本字段可能为股本金额或"
                        "加权口径，市值/PE 应使用当前总股本"
                    )

            sources = {
                "revenue": "eastmoney:A-share main indicators",
                "net_income": "eastmoney:A-share main indicators",
                "eps": "eastmoney:A-share main indicators",
                "bvps": "eastmoney:A-share main indicators",
                "equity": "eastmoney:A-share balance sheet",
                "shares": shares_source,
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
                    cash=_first(bal.get("MONETARYFUNDS")),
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
        current_shares = _first(main[-1].get("TOTAL_SHARE")) if main else None
        ttm_revenue = _ttm_value(all_main, "TOTALOPERATEREVE")
        ttm_net_income = _ttm_value(all_main, "PARENTNETPROFIT")
        latest_yoy_revenue = _latest_yoy(all_main, "TOTALOPERATEREVE")
        latest_yoy_net_income = _latest_yoy(all_main, "PARENTNETPROFIT")
        return years, {
            "provider": "eastmoney",
            "main_url": f"{EM_BASE}?reportName={A_MAIN}&filter=(SECUCODE=\"{secucode}\")",
            "statement_note": "A-share annual reports via Eastmoney F10; currency CNY.",
            "current_shares": str(current_shares) if current_shares else "",
            "ttm_revenue": str(ttm_revenue) if ttm_revenue else "",
            "ttm_net_income": str(ttm_net_income) if ttm_net_income else "",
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
            raise DataUnavailable(f"Eastmoney HK main indicators returned no rows for {code}")
        annual = [r for r in rows if "/FY" in str(r.get("REPORT_TYPE", ""))]
        annual.sort(key=lambda r: str(r.get("REPORT_DATE", "")))
        return annual

    def _hk_statement(
        self,
        report_name: str,
        code: str,
        period_end: date,
    ) -> dict[str, float | None]:
        date_text = period_end.isoformat()
        params = {
            "reportName": report_name,
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")(REPORT_DATE=\'{date_text}\')',
            "pageNumber": 1,
            "pageSize": 1000,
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
        return {
            str(row.get("STD_ITEM_CODE")): _to_float(row.get("AMOUNT"))
            for row in rows
            if row.get("STD_ITEM_CODE")
        }

    def _fetch_hk_financial_from_statements(
        self, company: Company, code: str
    ) -> tuple[list[FiscalYear], dict[str, str]]:
        years: list[FiscalYear] = []
        current_year = date.today().year
        for year in range(current_year - 7, current_year):
            period_end = date(year, 12, 31)
            income = self._hk_statement(HK_INCOME, code, period_end)
            balance = self._hk_statement(HK_BALANCE, code, period_end)
            cashflow = self._hk_statement(HK_CASHFLOW, code, period_end)
            if not income:
                continue
            # HK banks and insurers use different statement templates.  The
            # old 001xxx layout is still returned for some banks; insurers
            # such as 01339 use 002xxx (revenue/profit/equity/EPS).
            revenue = _first(
                income.get("002001001"),
                income.get("002001999"),
                income.get("001010999"),
                income.get("001001999"),
            )
            net_income = _first(
                income.get("002014002"),
                income.get("002013999"),
                income.get("001025002"),
                income.get("001012999"),
                income.get("001011999"),
            )
            eps = _first(
                income.get("002027002"),
                income.get("002027003"),
                income.get("001027002"),
                income.get("001027003"),
            )
            equity = _first(
                balance.get("002009999"),
                balance.get("002011999"),
                balance.get("001009999"),
                balance.get("001011999"),
            )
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
                    dps=dps,
                    dividends_paid=abs(dividends_paid) if dividends_paid is not None else None,
                    roe=net_income / equity if net_income and equity else None,
                    net_margin=net_income / revenue if net_income and revenue else None,
                    payout=dps / eps if dps is not None and eps else None,
                    sources={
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
                        "港股银行/保险无主指标表，使用财务报表推导 EPS/BVPS/DPS；"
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
            "main_url": f"{EM_BASE}?reportName={HK_INCOME}&filter=(SECURITY_CODE=\"{code}\")",
            "statement_note": (
                "HK bank/insurer fallback: annual income/balance/cash-flow statements; "
                "EPS/BVPS/DPS are derived from reported line items."
            ),
        }

    def fetch_hk(self, company: Company) -> tuple[list[FiscalYear], dict[str, str]]:
        code = (company.eastmoney or company.key).split(".")[0].zfill(5)
        try:
            main = self._hk_main(code)
        except DataUnavailable:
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
            balance = self._hk_statement(HK_BALANCE, code, period_end)
            cashflow = self._hk_statement(HK_CASHFLOW, code, period_end)

            revenue = _first(row.get("OPERATE_INCOME"), income.get("004001999"))
            net_income_total = _first(row.get("HOLDER_PROFIT"))
            net_income = _first(income.get("004025002"), net_income_total)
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
            if equity is None and bvps and shares:
                equity = bvps * shares
            cash = _first(balance.get("004002010"))

            dividends_paid = _first(cashflow.get("007004"))
            cfo = _first(cashflow.get("003999"))
            capex = _first(cashflow.get("005005"))
            dps = None
            dps_note = ""
            if dividends_paid is not None and shares:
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
                "payout": "derived: total cash dividends paid / attributable net income",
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
                    debt=None,
                    dps=dps,
                    dividends_paid=dividends_paid,
                    roe=roe_pct / 100.0 if roe_pct is not None else None,
                    net_margin=(net_income / revenue) if net_income and revenue else None,
                    gross_margin=gross_margin,
                    payout=(
                        payout_derived
                        if payout_derived is not None
                        else payout_provider
                    ),
                    filing_date=_date(row, "NOTICE_DATE"),
                    sources=sources,
                    flags=flags,
                )
            )

        if not years:
            raise DataUnavailable(f"no annual HK data for {company.key}")
        return years, {
            "provider": "eastmoney_hk",
            "main_url": f"{EM_BASE}?reportName={HK_MAIN}&filter=(SECURITY_CODE=\"{code}\")",
            "statement_note": (
                "HK annual reports via Eastmoney F10; financial currency is the "
                "company's reporting currency, price currency may differ."
            ),
        }
