"""Frozen listings and dated cash payments. All provider traffic stays in memory."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from xborder.autoprovider import resolve_target
from xborder.cache import Cache, CachedResponse
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.fund_coverage import coverage_text
from xborder.pipeline import build_bundle
from xborder.providers import overseas_etf as foreign
from xborder.providers.etf import EtfProvider
from xborder.providers.us import USResolutionError
from xborder.report import render_report


SHEET = """Vanguard S&P 500 ETF Ticker symbol VOO CUSIP number 922908363
Exchange NYSE Arca Dividend schedule Quarterly Index ticker (Bloomberg) SPTR
for period ended September 30, 2026 Quarter Year to date 1 year 3 years 5 years 10 years
Net asset value (NAV) return 3 1.1% 2% 8.44% 12%
S&P 500 Index 1.2 2 8.48 12 Expense ratio 1 0.03%"""


class FixedTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 13, 9, tzinfo=tz)


@pytest.fixture
def build(monkeypatch, tmp_path):
    monkeypatch.setattr("xborder.cache.CACHE_DIR", tmp_path)
    monkeypatch.setattr(foreign, "datetime", FixedTime)

    def run(symbol="VOO", bad=""):
        def get(cache, url, **kwargs):
            key = url.rsplit("/", 1)[-1]
            assert key in (symbol, "^STI")
            idx = key == "^STI"
            f = foreign.FUNDS[symbol]
            zone = ZoneInfo(f["zone"])
            def stamp(m, d=5):
                return int(datetime(2026, m, d, 17, tzinfo=zone).timestamp())
            close = stamp(12, 11)
            price = 4777 if idx else 600 if key == "VOO" else 5
            meta = dict(symbol=key, currency=f["currency"], longName=f["name"], exchangeName=f["venue"],
                        instrumentType="INDEX" if idx else "ETF", exchangeTimezoneName=f["zone"],
                        regularMarketTime=close, regularMarketPrice=price)
            if bad in meta:
                meta[bad] = "159655.SZ"
            if bad == "wrong_sti" and idx:
                meta["symbol"] = "^GSPC"
            months = [2, 5, 8, 11] if key == "VOO" else [1, 7]
            div = {str(i): dict(date=stamp(i), amount=1.5) for i in months}
            if bad == "missing":
                div.pop(str(months[0]))
            data = dict(meta=meta, timestamp=[close], events=dict(dividends=div),
                        indicators=dict(quote=[dict(close=[price])], adjclose=[dict(adjclose=[price])]))
            return CachedResponse(url, "2026-12-13", 200, {"chart": {"result": [data]}},
                                  False, "a"*64, stale=bad == "stale")

        def history(provider, code, *, trace):
            assert code == "SPX" and trace["request_code"] == "SPX.GI"
            trace.update(last_date="2026-12-11", history_sha256="b"*64)
            days = [date(y, 1, 1) + timedelta(days=i) for y in range(2020 if bad == "short" else 2019, 2026)
                    for i in range(60)]
            return [dict(date=d, close=5000+d.year, pe=20, pb=4, roe=.2) for d in days+[date(2026, 12, 11)]]

        def dividend(e):
            e.update(yield_date="2026-12-10" if bad == "date" else "2026-12-11", yield_sha256="c"*64)
            return .012

        def facts(cache, day):
            return dict(foreign.sheet_data(SHEET, day), retrieved="2026-12-13", sha256="d"*64)

        monkeypatch.setattr(foreign, "vanguard", facts)
        monkeypatch.setattr(Cache, "get_text", lambda *a: CachedResponse(foreign.G3B, "2026-12-13", 200,
            "SG1X52941694 G3B SGX Code SGD (Dist) Class Amova STI ETF S$D Straits Times Index (STI) "
            "1 unit per lot Listing Singapore Exchange", False, "e"*64))
        monkeypatch.setattr(Cache, "get_json", get)
        monkeypatch.setattr(EtfProvider, "_index_history", history)
        monkeypatch.setattr("xborder.providers.etf_series.yield_observation", dividend)
        company, peers = resolve_target(symbol, Settings())
        assert company.is_etf and not peers
        return build_bundle(company, Settings())
    return run


@pytest.mark.parametrize("field", ["September 30, 2026", "SPTR", "Expense ratio", "NYSE Arca", "1 year", "922908363"])
def test_unverified_manager_data(field):
    with pytest.raises((foreign.DataUnavailable, KeyError)):
        foreign.sheet_data(SHEET.replace(field, "unknown"), date(2026, 12, 11))


def test_expired_observation():
    with pytest.raises(foreign.DataUnavailable, match="过期"):
        foreign.sheet_data(SHEET, date(2027, 2, 1))


def test_us_net_dividends_not_charged_twice(build):
    b = build()
    d = _bundle_json(b)
    assert d["quality"]["grade"] == "B" and d["valuation_basis"] == "etf_index"
    assert set(d["valuations"]) == {"low", "base", "high"}
    assert d["assumptions"]["base"]["cf0"] == 6
    e = d["quality"]["evidence"]["series"]
    assert e["cash"]["net_cap"] == pytest.approx(600 * (.012 - .0004))
    assert e["unit"] == "USD/份" and e["cash"]["drag"] == pytest.approx(.0004)
    assert coverage_text(d["quality"]) in render_report(b) and "不再扣费" in render_report(b)


@pytest.mark.parametrize("bad", ["symbol", "currency", "longName", "exchangeName", "exchangeTimezoneName",
                                 "instrumentType", "stale"])
@pytest.mark.parametrize("symbol", ["VOO", "G3B.SI"])
def test_quote_identity(build, bad, symbol):
    with pytest.raises(USResolutionError, match="etf_identity_unverified"):
        build(symbol, bad)


@pytest.mark.parametrize("symbol,bad", [("VOO","short"), ("VOO","missing"), ("VOO","date"),
                                        ("G3B.SI","missing"), ("G3B.SI","wrong_sti"), ("G3B.SI","")])
def test_no_prices(build, symbol, bad):
    b = build(symbol, bad)
    raw = _bundle_json(b)
    q = raw["quality"]
    assert q["grade"] == "C" and q["missing"] and not raw["valuations"]
    assert coverage_text(q) in render_report(b) and not raw["charts"]["valuation"]["available"]
    if not bad:
        assert "缺七年" in q["reason"] and q["evidence"]["series"]["unit"] == "SGD/份"


@pytest.mark.parametrize("bad", ["index", "origin", "fx", "zone", "fee", "currency", "price", "cash"])
def test_existing_prices_revoked_on_conflict(build, bad):
    b = build()
    e = b.etf_metrics["series"]
    if bad == "index":
        b.etf_metrics["index_code"] = "STI"
    elif bad == "origin":
        e["quote"]["source"] = foreign.CHART.format(symbol="159655.SZ")
    elif bad == "fx":
        b.target.fx_current = 6.67
    elif bad == "zone":
        e["fund_close_zone"] = "Asia/Shanghai"
    elif bad == "fee":
        del e["manager"]["fee"]
    elif bad == "currency":
        e["unit"] = "CNY/份"
    elif bad == "price":
        b.target.current_price = 1.887
    else:
        e["cash"]["cf0"] *= 2
    raw = _bundle_json(b)
    assert raw["quality"]["grade"] == "C" and not raw["valuations"]
    assert "买入价" not in render_report(b)
