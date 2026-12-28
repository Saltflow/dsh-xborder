"""Offline regressions for the explicitly scoped server source policy."""
from datetime import date

import pytest

from xborder.cache import Cache
from xborder.providers.us import SEC_LIST, SEC_SUBMISSIONS, USResolutionError, resolve_us
from xborder.providers.us_close import DIRECTORY, KLINE, SEC_FACTS, chart_for, requested


@pytest.fixture
def resolve(tmp_path, monkeypatch):
    cache = Cache(root=tmp_path / "cache", offline=True)
    monkeypatch.setenv("XBORDER_US_CLOSED_SESSION", "FIX:2025-04-04")

    def seed(exchange="Nasdaq", name="Fixture Common Stock", currency="USD",
             code=None, day="2025-04-04", unit="USD", shares=100, tickers=None, html=False):
        def save(url, payload, params=None, text=False):
            key = cache._key(url, params) + ("-text" if text else "")
            cache._write(key, url, params, {"text": payload} if text else payload)

        nasdaq = exchange == "Nasdaq"
        save(SEC_LIST, dict(fields=["cik", "name", "ticker", "exchange"],
                            data=[[123, "Fixture", "FIX", exchange]]))
        recent = dict(form=["10-K"], accessionNumber=["acc"], reportDate=["2024-12-31"],
                      filingDate=["2025-02-01"])
        symbols = tickers or ["FIX"]
        save(SEC_SUBMISSIONS.format(cik="0000000123"),
             dict(cik=123, name="Fixture", entityType="operating", tickers=symbols,
                  exchanges=[exchange] * len(symbols), fiscalYearEnd="1231", sic="3571",
                  sicDescription="Computers", filings=dict(recent=recent)))
        directory = DIRECTORY.format("nasdaq" if nasdaq else "other")
        header = "Symbol" if nasdaq else "ACT Symbol"
        save(directory, "<html>unavailable</html>" if html else f"{header}|Security Name|Test Issue|ETF|Exchange\nFIX|{name}|N|N|N\nFile Creation Time: 0404202519:00||||", text=True)
        row = dict(accn="acc", form="10-K", end="2024-12-31", filed="2025-02-01", val=100)
        gaap = {k: dict(units={unit: [row]}) for k in ("Assets", "NetIncomeLoss")}
        dei = {"EntityCommonStockSharesOutstanding": dict(units=dict(shares=[
            dict(row, end="2025-01-20", val=shares)]))}
        save(SEC_FACTS.format(cik="0000000123"), {"cik": 123, "facts": {"us-gaap": gaap, "dei": dei}})
        symbol = "usFIX.OQ" if nasdaq else "usFIX.N"
        qt = [""] * 36
        qt[2], qt[3], qt[30], qt[35] = code or symbol[2:], "10", day, currency
        data = dict(day=[[day, "9", "10"]], qt={symbol: qt})
        save(KLINE, dict(code=0, data={symbol: data}), {"param": f"{symbol},day,,,10,"})
        return resolve_us("FIX", cache)

    return seed


@pytest.mark.parametrize("exchange", ["Nasdaq", "NYSE"])
def test_session_price_has_no_fabricated_return(resolve, exchange):
    company = resolve(exchange=exchange)
    chart = chart_for(company)
    assert chart.current_price == 10 and chart.current_date == date(2025, 4, 4)
    assert not chart.bars and chart.currency == company.financial_currency == "USD"
    assert requested("OTHER") is None and requested("FIX-B") is None
    receipts = company.identity_metadata["us_close"]["receipts"]
    assert {r["url"] for r in receipts} >= {KLINE, SEC_LIST, SEC_FACTS.format(cik="0000000123")}
    assert all(not r["stale"] and r["sha256"] for r in receipts)
    notes = company.identity_metadata["source_notes"]
    assert notes["shares_as_of"] == "2025-01-20" and notes["current_shares"] == "100"
    assert "nasdaqtrader" in company.identity_metadata["source_notes"]["identity_sources"]


def test_directory_html_preserves_both_sources(resolve, monkeypatch):
    from xborder.providers import us_close
    from xborder.cache import CachedResponse

    def alternate(cache, nasdaq):
        assert nasdaq
        return cache._text_receipt(CachedResponse("ftp://ftp.nasdaqtrader.com/symboldirectory/nasdaqlisted.txt",
            "2025-04-04T23:00:00Z", 226, body, False, "a"*64), {})

    with pytest.raises(USResolutionError, match="us_listing"):
        resolve(html=True)  # never fetch in offline mode
    monkeypatch.setattr(us_close, "directory_file", alternate)
    body = "Symbol|Security Name|Test Issue|ETF\nFIX|Fixture Common Stock|N|N\nFile Creation Time: 0404202519:00||||"
    info = resolve(html=True).identity_metadata["us_close"]
    assert info["directory"].startswith("ftp://")
    assert {r["url"] for r in info["receipts"]} >= {DIRECTORY.format("nasdaq"), info["directory"]}
    body = body.replace("04042025", "04032025")
    with pytest.raises(USResolutionError, match="us_listing"):
        resolve(html=True)


@pytest.mark.parametrize("fault,reason", [
    (dict(name="Fixture Class A Common Stock"), "us_listing"),
    (dict(name="Fixture ADR"), "us_listing"),
    (dict(tickers=["FIX", "FIXB"]), "us_listing"),
    (dict(currency="CAD"), "us_close"),
    (dict(code="OTHER.OQ"), "us_close"),
    (dict(day="2025-04-03"), "us_close"),
    (dict(unit="EUR"), "us_currency"),
    (dict(shares=0), "us_shares"),
])
def test_unverified_data_never_reaches_valuation(resolve, fault, reason):
    with pytest.raises(USResolutionError, match=reason):
        resolve(**fault)


def test_server_scope_and_curated_equity(resolve, monkeypatch):
    from types import SimpleNamespace
    from dataclasses import replace
    from xborder.autoprovider import resolve_target

    verified = resolve()
    monkeypatch.setattr("xborder.providers.us.resolve_us", lambda *_: verified)
    curated = replace(verified, name="Maintained company", identity_metadata={})
    monkeypatch.setattr("xborder.universe.resolve_company", lambda _: curated)
    settings = SimpleNamespace(offline=True, force_refresh=False)
    company, _ = resolve_target("FIX", settings)
    assert company.name == curated.name and chart_for(company).current_price == 10
    monkeypatch.setattr("xborder.universe.resolve_company", lambda _: replace(curated, price_currency="CAD"))
    with pytest.raises(USResolutionError, match="us_listing"):
        resolve_target("FIX", settings)
