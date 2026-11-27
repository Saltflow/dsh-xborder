from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from xborder.identity import known_company
from xborder.models import FiscalYear
from xborder.providers.yahoo import Bar, Chart, YahooProvider
from xborder.repository import ResearchRepository


def chart_payload(timezone, dates, closes, *, dated_quote=True):
    tz = ZoneInfo(timezone)
    stamps = [
        int(datetime.fromisoformat(d).replace(tzinfo=tz).timestamp()) for d in dates
    ]
    meta = {
        "currency": "HKD",
        "exchangeTimezoneName": timezone,
        "regularMarketPrice": 30,
    }
    if dated_quote:
        meta["regularMarketTime"] = stamps[-1]
    payload = {
        "chart": {
            "result": [
                {
                    "meta": meta,
                    "timestamp": stamps,
                    "indicators": {"quote": [{"close": closes}]},
                }
            ]
        }
    }
    return SimpleNamespace(
        get_json=lambda *args, **kwargs: SimpleNamespace(payload=payload)
    )


@pytest.mark.parametrize("timezone", ["Asia/Hong_Kong", "Europe/London"])
def test_exchange_month_is_only_available_at_month_end_and_live_quote_on_its_date(
    timezone,
):
    y = YahooProvider(
        chart_payload(
            timezone, ["2025-08-01", "2025-09-01", "2025-09-16T16:00"], [15, 20, 30]
        )
    )
    chart = y.chart("TEST")
    assert chart.at(date(2025, 8, 31)).close == 15
    assert chart.at(date(2025, 8, 15)) is None
    assert chart.at(date(2025, 7, 31)) is None
    assert chart.at(date(2025, 9, 1)) is None
    assert chart.at(date(2025, 9, 16)).close == 30
    assert chart.at(date(2025, 9, 30)) is None
    assert chart.month_bar(2025, 9) is None


def test_undated_quote_uses_only_proven_completed_month():
    chart = YahooProvider(
        chart_payload(
            "Asia/Hong_Kong", ["2025-08-01", "2025-09-01"], [15, 20], dated_quote=False
        )
    ).chart("TEST")
    assert (chart.current_date, chart.current_price) == (date(2025, 8, 31), 15)


def test_fixed_translation_is_identical_for_all_listings_and_periods():
    from xborder.fx import fixed_rate, in_cny

    repo = ResearchRepository.__new__(ResearchRepository)
    # No FX provider is attached. Quote dates and dividend dates cannot affect the experiment.
    for year in (2020, 2025):
        day = date(year, 12, 31)
        stock = Chart("0883.HK", "HKD", 30, day, [Bar(day, 20, 19)])
        fy = FiscalYear(year=year, period_end=day, currency="CNY", eps=2, bvps=4, dps=1)
        for listing in ("00883.HK", "01816.HK"):
            point = repo._market_year(known_company(listing), fy, stock)
            assert (point.price, point.price_fin, point.fx) == (20, 17, .85)
            assert point.pe == 8.5 and point.dividend_yield == pytest.approx(1/17)
    assert repo._current_fx("HKD", "CNY")[0] == .85
    assert repo._current_fx("XYZ", "CNY")[0] is None
    assert in_cny(100, "HKD") == 85
    cross = fixed_rate("JPY", "USD")
    assert in_cny(100 * cross, "USD") == pytest.approx(in_cny(100, "JPY"))
    purchase, dividends, sale = 100, 4, 108
    for currency in ("HKD", "JPY", "SGD", "USD", "CNY"):
        total = in_cny(dividends, currency) + in_cny(sale, currency)
        assert total / in_cny(purchase, currency) - 1 == pytest.approx(.12)
