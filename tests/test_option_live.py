"""Synthetic feed protocol tests only. Never relabel a close as an intraday observation."""

from datetime import date, datetime
from types import SimpleNamespace

import numpy as np
import pytest
from xborder import option_live, option_value, options

DAY = date(2026, 12, 25)
PRIOR = date(2026, 12, 24)


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 25, 9, 50, 2, tzinfo=tz)


def spot(symbol, time):
    fields = [""] * 33
    fields[3], fields[6:9] = "4", ["3.99", "4.01", "100"]
    fields[30:] = [str(DAY), time, "00"]
    return f'var hq_str_sh{symbol}="{",".join(fields)}";'


@pytest.mark.parametrize("symbol", ["510300", "588000"])
def test_monitor(monkeypatch, symbol):
    monkeypatch.setattr(option_live, "datetime", Clock)
    monkeypatch.setattr(option_value, "datetime", Clock)

    def history(m, day):
        assert day == str(PRIOR)
        return 3, [day], np.sin(np.arange(300)) * 0.01

    monkeypatch.setattr(option_value, "history", history)
    ids = {}
    feed = [spot(symbol, "09:50:00")]
    for i, (side, strike, bid) in enumerate(
        [("C", 4, 0.12), ("C", 4.1, 0.05), ("P", 3.9, 0.02), ("C", 4.2, 0.01)]
    ):
        code = str(10000000 + i)
        ids[code] = f"{symbol}{side}2701M{int(strike * 1000):05}"
        fields = [""] * 47
        fields[2], fields[7] = str(bid), str(strike)
        fields[20:24] = [str(bid + 0.001), "10", str(bid), "10"]
        fields[32] = "2026-12-25 " + ("09:49:59" if i == 3 else "09:50:00")
        fields[36], fields[43], fields[45], fields[46] = symbol, "M", side, "2027-01-27"
        feed.append(f'var hq_str_CON_OP_{code}="{",".join(fields)}";')
    reads = []

    def fetch(url, ref, decode, *, live):
        assert live and f"list=sh{symbol}," in url
        reads.append(url)
        return "".join(feed)

    market = SimpleNamespace(
        symbol=symbol,
        today=PRIOR,
        receipts={},
        fetch=fetch,
        ids=lambda d, inventory: ids if d == str(PRIOR) else {},
        changes=lambda *a: {},
    )
    requests = [
        dict(operation="value", params=dict(strategy=k))
        for k in [*option_value.VERTICALS, *option_value.HOLDINGS]
    ]
    requests.append(dict(operation="protect", mode="quote", locked=50000))
    result = options.research(
        dict(operation="batch", symbol=symbol, sampling="intraday", requests=requests),
        market,
    )
    assert len(reads) == 1 and result["status"] == "ok"
    for row in result["results"]:
        assert row["spot"] == 4 and row["history_end"] == str(PRIOR)
        assert row["quote_time"] == "2026-12-25T09:50:00+08:00"
        assert "盘中" in options.report(row)
        if row["operation"] == "protect":
            assert len(row["rows"]) == 5 and row["omitted"] == ["10000003"]
        else:
            assert row["next"] == str(DAY) and row["priced"][0]["dte"] == 33
            assert all("10000003" not in (x["sell"], x["buy"]) for x in row["priced"])


def test_stale_and_closed():
    at = Clock.now(option_live.CN)
    for stamp in ["09:47:59", "09:50:03", "15:00:00"]:
        with pytest.raises(ValueError):
            option_live.spot_quote(spot("510300", stamp), "510300", str(DAY), at)
    with pytest.raises(ValueError):
        option_live.session(at.replace(hour=12))
    with pytest.raises(ValueError):
        option_live.spot_quote(spot("588000", "09:50:00"), "510300", str(DAY), at)
