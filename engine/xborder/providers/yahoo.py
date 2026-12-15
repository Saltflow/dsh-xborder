"""Yahoo Finance chart provider for prices, total returns and FX."""

from __future__ import annotations

import logging
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..cache import Cache, DataUnavailable

logger = logging.getLogger(__name__)

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


@dataclass
class Bar:
    date: date
    close: float
    adj_close: float | None
    dividend: float | None = None


@dataclass
class Chart:
    symbol: str
    currency: str
    current_price: float
    current_date: date
    bars: list[Bar]

    def month_bar(self, year: int, month: int) -> Bar | None:
        month_end = date(year, month, monthrange(year, month)[1])
        return next((bar for bar in self.bars if bar.date == month_end), None)

    def at(self, target: date) -> Bar | None:
        """Only a completed month-end or a quote actually dated on this day."""
        observed = next((bar for bar in self.bars if bar.date == target), None)
        if observed is not None:
            return observed
        if target == self.current_date:
            return Bar(target, self.current_price, None)
        return None

    def dividends_between(self, start: date, end: date) -> float:
        return sum(
            bar.dividend or 0.0
            for bar in self.bars
            if start <= bar.date <= end
        )


class YahooProvider:
    def __init__(self, cache: Cache):
        self.cache = cache
        self._charts: dict[str, Chart] = {}
        self._fx: dict[str, Chart] = {}

    def chart(self, symbol: str, *, range_: str = "10y", verify_close: bool = False) -> Chart:
        cache_key = f"{symbol}:{range_}:{verify_close}"
        if not verify_close and cache_key in self._charts:
            return self._charts[cache_key]
        url = CHART.format(symbol=quote(symbol, safe=""))
        params = {
            "range": range_,
            "interval": "1mo",
            "events": "div,splits",
            "includeAdjustedClose": "true",
        }
        response = self.cache.get_json(url, params=params)
        payload = response.payload
        results = ((payload or {}).get("chart") or {}).get("result")
        if not results:
            error = ((payload or {}).get("chart") or {}).get("error")
            raise DataUnavailable(f"Yahoo chart unavailable for {symbol}: {error}")
        result = results[0]
        meta = result.get("meta") or {}
        if verify_close and (
            meta.get("symbol") != symbol or response.stale or response.refresh_failed
            or meta.get("regularMarketTime") is None or meta.get("regularMarketPrice") is None
        ):
            raise DataUnavailable(f"{symbol} 未取得有效、同代码的最新行情")
        # Yahoo labels monthly buckets at exchange-local midnight. In Hong
        # Kong and during London's summer time this is still the prior UTC month.
        try:
            exchange_tz = ZoneInfo(meta.get("exchangeTimezoneName") or "")
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise DataUnavailable(f"{symbol}: 无法确定交易所时区，无法归属月线") from exc

        def local_date(timestamp: int) -> date:
            return datetime.fromtimestamp(int(timestamp), tz=exchange_tz).date()

        market_time = meta.get("regularMarketTime")
        quote_date = local_date(market_time) if market_time is not None else None
        timestamps = result.get("timestamp") or []
        last_stamp = max((local_date(t) for t in timestamps), default=None)
        quote_data = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        closes = quote_data.get("close") or []
        adj_data = ((result.get("indicators") or {}).get("adjclose") or [{}])[0]
        adj_closes = adj_data.get("adjclose") or []

        dividend_events = (((result.get("events") or {}).get("dividends")) or {})
        dividends_by_date: dict[date, float] = {}
        for event in dividend_events.values():
            if not isinstance(event, dict):
                continue
            timestamp = event.get("date")
            amount = event.get("amount")
            if timestamp is None or amount is None:
                continue
            event_date = local_date(timestamp)
            dividends_by_date[event_date] = dividends_by_date.get(event_date, 0.0) + float(amount)

        by_date: dict[date, Bar] = {}
        for index, timestamp in enumerate(timestamps):
            close = closes[index] if index < len(closes) else None
            if close is None:
                continue
            bar_date = local_date(timestamp)
            month_end = bar_date.replace(day=monthrange(bar_date.year, bar_date.month)[1])
            # The stamp identifies the month, not when its closing price was known.
            # Without a quote date only a later bucket proves a month completed.
            if quote_date is None:
                if last_stamp is None or month_end >= last_stamp:
                    continue
            elif month_end > quote_date:
                continue
            month_dividend = sum(
                amount
                for div_date, amount in dividends_by_date.items()
                if div_date.year == bar_date.year and div_date.month == bar_date.month
            )
            adj = adj_closes[index] if index < len(adj_closes) else None
            by_date[month_end] = Bar(
                date=month_end,
                close=float(close),
                adj_close=float(adj) if adj is not None else None,
                dividend=month_dividend or None,
            )

        bars = sorted(by_date.values(), key=lambda bar: bar.date)
        if verify_close and (not bars or any(b.close <= 0 or not isfinite(b.close) for b in bars)):
            raise DataUnavailable(f"{symbol} 未取得有效月线")
        current_price = meta.get("regularMarketPrice")
        if current_price is None or quote_date is None:
            if not bars:
                raise DataUnavailable(f"Yahoo chart has no dated price for {symbol}")
            current_price, quote_date = bars[-1].close, bars[-1].date
        chart = Chart(
            symbol=symbol,
            currency=str(meta.get("currency") or ""),
            current_price=float(current_price),
            current_date=quote_date,
            bars=bars,
        )
        if not verify_close:
            self._charts[cache_key] = chart
        return chart

    def _fx_chart(self, currency: str) -> Chart:
        if currency == "USD":
            raise ValueError("USD is the pivot currency")
        symbol = f"USD{currency}=X"
        if symbol in self._fx:
            return self._fx[symbol]
        chart = self.chart(symbol)
        self._fx[symbol] = chart
        return chart

    def fx_rate(self, from_currency: str, to_currency: str, at: date | None = None) -> float:
        """Return units of ``to_currency`` per one unit of ``from_currency``."""
        if not from_currency or not to_currency:
            raise DataUnavailable("换汇需要明确的原币和目标币种")
        if from_currency == to_currency:
            return 1.0
        charts = {
            currency: self._fx_chart(currency)
            for currency in (from_currency, to_currency) if currency != "USD"
        }
        if at is None:
            dates = {chart.current_date for chart in charts.values()}
            if len(dates) != 1:
                raise DataUnavailable(f"{from_currency}->{to_currency}: 美元交叉汇率报价日期不同")
            at = dates.pop()
        rates = {"USD": 1.0}
        missing = []
        for currency, chart in charts.items():
            bar = chart.at(at)
            if bar is None or not isfinite(bar.close) or bar.close <= 0:
                missing.append(f"USD/{currency}")
            else:
                rates[currency] = bar.close
        if missing:
            dates = "，".join(f"USD/{ccy} 最新报价 {c.current_date}" for ccy, c in charts.items())
            raise DataUnavailable(f"{at} 缺少 {'、'.join(missing)} 当日汇率；{dates}")
        return rates[to_currency] / rates[from_currency]
