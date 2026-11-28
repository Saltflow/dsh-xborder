"""Synthetic dated YTD statements; never a market-data receipt."""
from datetime import date

from xborder.insurance_data import assemble


def statements():
    periods = ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
    filed = ["2025-10-30", "2026-03-26", "2026-04-30", "2026-08-29", "2026-10-31"]
    profits = [46822, 46646, 12345, 24000, 31817]
    income = [dict(REPORT_DATE=end, NOTICE_DATE=published, UPDATE_DATE=published,
        CURRENCY="CNY", PARENT_NETPROFIT=value * 1e6, ORG_CODE="fixture-org", SECUCODE="fixture.SH",
        source="synthetic quarterly fixture") for end, published, value in zip(periods, filed, profits)]
    balance = [{**income[-1], "TOTAL_PARENT_EQUITY": 308_991e6}]
    return income, balance


def enrich(disclosures, quote=date(2026, 11, 27)):
    income, balance = statements()
    return assemble(disclosures, income, balance, {}, quote)
