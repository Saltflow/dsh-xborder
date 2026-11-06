"""Yahoo Finance chart provider for prices, total returns and FX."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote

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
        matches = [bar for bar in self.bars if bar.date.year == year and bar.date.month == month]
        if matches:
            return matches[-1]
        # Fallback: nearest bar within 45 days.
        target = date(year, month, 28)
        candidates = [bar for bar in self.bars if abs((bar.date - target).days) <= 45]
        return min(candidates, key=lambda bar: abs((bar.date - target).days)) if candidates else None

    def at(self, target: date) -> Bar | None:
        return self.month_bar(target.year, target.month)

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

    def chart(self, symbol: str, *, range_: str = "10y") -> Chart:
        cache_key = f"{symbol}:{range_}"
        if cache_key in self._charts:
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
        timestamps = result.get("timestamp") or []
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
            event_date = datetime.fromtimestamp(int(timestamp), tz=timezone.utc).date()
            dividends_by_date[event_date] = dividends_by_date.get(event_date, 0.0) + float(amount)

        bars: list[Bar] = []
        for index, timestamp in enumerate(timestamps):
            close = closes[index] if index < len(closes) else None
            if close is None:
                continue
            bar_date = datetime.fromtimestamp(int(timestamp), tz=timezone.utc).date()
            # Monthly bars are dated at the month start; attach any dividend
            # in that month to the bar for total-return bookkeeping.
            month_dividend = sum(
                amount
                for div_date, amount in dividends_by_date.items()
                if div_date.year == bar_date.year and div_date.month == bar_date.month
            )
            adj = adj_closes[index] if index < len(adj_closes) else None
            bars.append(
                Bar(
                    date=bar_date,
                    close=float(close),
                    adj_close=float(adj) if adj is not None else None,
                    dividend=month_dividend or None,
                )
            )

        current_price = meta.get("regularMarketPrice")
        if current_price is None:
            if not bars:
                raise DataUnavailable(f"Yahoo chart has no price for {symbol}")
            current_price = bars[-1].close
        current_timestamp = meta.get("regularMarketTime")
        current_date = (
            datetime.fromtimestamp(int(current_timestamp), tz=timezone.utc).date()
            if current_timestamp
            else date.today()
        )
        chart = Chart(
            symbol=symbol,
            currency=str(meta.get("currency") or ""),
            current_price=float(current_price),
            current_date=current_date,
            bars=bars,
        )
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
        if from_currency == to_currency:
            return 1.0
        if from_currency == "USD":
            if to_currency == "USD":
                return 1.0
            chart = self._fx_chart(to_currency)
            bar = chart.at(at) if at else None
            return float(bar.close) if bar else chart.current_price
        if to_currency == "USD":
            chart = self._fx_chart(from_currency)
            bar = chart.at(at) if at else None
            per_usd = float(bar.close) if bar else chart.current_price
            return 1.0 / per_usd
        from_per_usd = self.fx_rate(from_currency, "USD", at)
        to_per_usd = self.fx_rate("USD", to_currency, at)
        return from_per_usd * to_per_usd
