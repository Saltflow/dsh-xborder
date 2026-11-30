"""Synthetic offline source fixtures; no fixture is live market evidence."""

import json
from dataclasses import replace

import pytest
import requests

from xborder.cache import Cache, DataUnavailable, SEC_UA, sec_contact_note
from xborder.config import Settings
from xborder.identity import identity_payload, issuer_key
from xborder.industry import build_industry_panel, profile_for
from xborder.providers.us import (
    SEC_LIST, SEC_SUBMISSIONS, USResolutionError, classify_us, normalize_us, resolve_us,
)


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.delenv("XBORDER_SEC_CONTACT", raising=False)
    monkeypatch.setattr(requests.Session, "get", lambda *a, **k: pytest.fail("network forbidden"))
    cache = Cache(root=tmp_path / "cache", offline=True)

    def seed(*, sic="3571", exchange="Nasdaq", stock_type="Common Stock", description="Electronic Computers",
             industry="Consumer Electronics", sector="Technology", overrides=None, submission_overrides=None):
        rows = [[123, "Fixture Computers", ticker, exchange] for ticker in ("FIX-A", "FIX-B")]
        cache._write(cache._key(SEC_LIST, None), SEC_LIST, None,
                     {"fields": ["cik", "name", "ticker", "exchange"], "data": rows})
        url = SEC_SUBMISSIONS.format(cik="0000000123")
        submission = dict(cik="0000000123", name="Fixture Computers", sic=sic,
                          sicDescription=description, fiscalYearEnd="0930", entityType="operating",
                          tickers=[r[2] for r in rows], exchanges=[exchange, exchange])
        submission.update(submission_overrides or {})
        cache._write(cache._key(url, None), url, None, submission)
        for ticker in ("FIX-A", "FIX-B"):
            fields = {"Ticker Symbol": ticker.replace("-", "."), "CIK Code": "0000000123",
                      "Exchange": exchange.upper(), "Stock Type": stock_type,
                      "Share Class": f"Class {ticker[-1]} Shares", "Sector": sector,
                      "Industry": industry, "Reporting Currency": "USD"}
            fields.update(overrides or {})
            html = '<script>const data={curr:{main:"USD",price:"USD",financial:"USD"}};</script><table>'
            html += "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in fields.items() if v is not None)
            html += "</table>"
            url = f"https://stockanalysis.com/stocks/{ticker.lower()}/company/"
            cache._write(cache._key(url, None) + "-text", url, None, {"text": html})
        return cache

    return seed


@pytest.mark.parametrize("raw,expected", [(" aapl ", "AAPL"), ("BRK.B", "BRK-B"),
                                          ("brk-b", "BRK-B"), ("BRK.A", "BRK-A")])
def test_normalization(raw, expected):
    assert normalize_us(raw) == expected


@pytest.mark.parametrize("raw", ["", "A AP L", "AAPL/../../", "BRK..B", "D05.SI", "AAPL$", "123"])
def test_invalid_format(raw):
    with pytest.raises(USResolutionError) as error:
        normalize_us(raw)
    assert error.value.code == "invalid_format"


def test_share_classes_preserve_listing_and_share_issuer(sources):
    cache = sources()
    a, b = resolve_us("FIX.A", cache), resolve_us("FIX-B", cache)
    assert issuer_key(a) == issuer_key(b) == "sec:0000000123"
    assert a.key != b.key and a.yahoo != b.yahoo
    assert a.fiscal_year_end == "09-30"
    assert identity_payload(a)["listing"]["share_class"] == "Class A Shares"
    assert identity_payload(b)["listing"] == dict(ticker="FIX-B", exchange="Nasdaq",
        stock_type="Common Stock", share_class="Class B Shares", quote_currency="USD")
    assert all(s["from_cache"] for s in b.identity_metadata["sources"])
    assert b.identity_metadata["source_notes"]["sec_contact"] == "联系标识未配置"


@pytest.mark.parametrize("sic,desc,sector,subsector", [
    ("6021", "National Commercial Banks", "financial", "bank"),
    ("6331", "Property Insurance", "financial", "insurance"),
    ("1311", "Crude Petroleum", "energy", "oil_gas"),
    ("1221", "Coal Mining", "energy", "coal"),
    ("2080", "Beverages", "consumer", "Beverages"),
    ("3571", "Electronic Computers", "generic", "Electronic Computers"),
    ("7374", "Data Processing", "generic", "Data Processing"),
])
def test_sic_primary_not_supplement_or_ticker(sic, desc, sector, subsector):
    result = classify_us(sic, desc, "Financials", "Banks")
    assert (result["sector"], result["subsector"]) == (sector, subsector)
    assert result["basis"].startswith("SEC SIC")
    assert result["profile"] == "generic" and "代理" in result["proxy_note"]


def test_known_industry_generic_profile_is_explicit(sources):
    company = resolve_us("FIX-A", sources())
    assert profile_for(company) == "generic"
    from tests.test_industry_panel import make_history
    history = make_history(company, [0.3, 0.4])
    panel = build_industry_panel(history, [])
    assert panel["profile_basis"].startswith("SEC SIC")
    assert any("财务代理" in note for note in panel["notes"])
    with pytest.raises(ValueError, match="主营行业无法明确识别"):
        profile_for(replace(company, identity_metadata={}, subsector="unclassified"))


def test_fallback_industry_and_unknown_are_distinct(sources):
    company = resolve_us("FIX-A", sources(sic="9999", description=""))
    assert company.identity_metadata["classification"]["basis"].startswith("StockAnalysis")
    with pytest.raises(USResolutionError) as error:
        resolve_us("FIX-A", sources(sic="9999", description="", sector="", industry=""))
    assert error.value.code == "industry_unknown"
    assert error.value.identity["cik"] == "0000000123"


@pytest.mark.parametrize("kwargs", [dict(stock_type="ADR"), dict(stock_type="Preferred Stock"),
                                   dict(stock_type="Depositary"), dict(stock_type="Warrant"),
                                   dict(stock_type="Unit"), dict(stock_type="SPAC"),
                                   dict(exchange="OTC"), dict(exchange="LSE"),
                                   dict(sic="6770"), dict(industry="Shell Companies")])
def test_unsupported_securities(sources, kwargs):
    with pytest.raises(USResolutionError) as error:
        resolve_us("FIX-A", sources(**kwargs))
    assert error.value.code == "unsupported_security"
    assert error.value.identity["issuer_id"] == "sec:0000000123"


@pytest.mark.parametrize("share_class", [None, "Class B Shares"])
def test_missing_stock_type_continues_with_visible_note(sources, share_class):
    company = resolve_us("FIX.B", sources(stock_type=None, overrides={"Share Class": share_class}))
    identity = identity_payload(company)
    assert identity["listing"]["stock_type"] is None
    assert identity["listing"]["share_class"] == share_class
    assert identity["listing"]["security_type_note"] == "来源未披露证券类型，按普通股继续"
    assert identity["source_notes"]["security_type_note"] == identity["listing"]["security_type_note"]
    assert identity["classification"]["sector"] == "generic"


@pytest.mark.parametrize("first,second,overrides,expected", [
    (404, 200, {}, None), (404, 404, {}, "profile_not_found"),
    (403, 200, {}, "source_unavailable"), (429, 200, {}, "source_unavailable"),
    ("timeout", 200, {}, "source_unavailable"),
    (404, 200, {"Ticker Symbol": "FIX-B"}, "source_conflict"),
    (404, 200, {"CIK Code": "999"}, "source_conflict"),
])
def test_company_page_http_semantics_and_class_fallback(sources, monkeypatch, first, second, overrides, expected):
    cache = sources(overrides=overrides)
    hyphen = "https://stockanalysis.com/stocks/fix-a/company/"
    dotted = "https://stockanalysis.com/stocks/fix.a/company/"
    html = cache.get_text(hyphen).payload
    cache._envelope_path(cache._key(hyphen, None) + "-text").unlink()
    cache.offline = False
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        status = first if url == hyphen else second
        if status == "timeout":
            raise requests.Timeout("Read timed out")
        response = requests.Response()
        response.status_code, response.url = status, url
        response._content = html.encode("utf-8")
        response.encoding = "utf-8"
        return response

    monkeypatch.setattr(cache.session, "get", get)
    if expected:
        with pytest.raises(USResolutionError) as error:
            resolve_us("FIX.A", cache)
        assert error.value.code == expected
        if expected == "profile_not_found":
            assert "不代表证券不存在" in str(error.value) and dotted in str(error.value)
    else:
        identity = identity_payload(resolve_us("FIX.A", cache))
        assert identity["listing"]["ticker"] == "FIX-A"
        assert identity["listing"]["share_class"] == "Class A Shares"
        assert identity["sources"][-1]["url"] == dotted
        assert dotted in identity["source_notes"]["identity_sources"]
        assert "HTTP 404" in identity["source_notes"]["profile_path"]
    assert calls == ([hyphen, dotted] if first == 404 else [hyphen])


@pytest.mark.parametrize("failure", ["HTTP 403 Forbidden", "HTTP 429 Too Many Requests", "Read timed out"])
def test_source_failure_not_missing_ticker(sources, monkeypatch, failure):
    cache = sources()
    def unavailable(*args, **kwargs):
        raise DataUnavailable(failure)
    monkeypatch.setattr(cache, "get_json", unavailable)
    with pytest.raises(USResolutionError) as error:
        resolve_us("FIX-A", cache)
    assert error.value.code == "source_unavailable"
    assert failure in str(error.value) and "不代表证券不存在" in str(error.value)


def test_not_in_list_is_not_unknown_or_network_failure(sources):
    with pytest.raises(USResolutionError) as error:
        resolve_us("NOTINLIST", sources())
    assert error.value.code == "ticker_not_found"
    assert len(error.value.identity["sources"]) == 1


@pytest.mark.parametrize("payload", [{}, {"fields": ["cik", "name", "ticker", "exchange"], "data": []}])
def test_bad_list_never_reports_not_found(sources, payload):
    cache = sources()
    cache._write(cache._key(SEC_LIST, None), SEC_LIST, None, payload)
    with pytest.raises(USResolutionError) as error:
        resolve_us("FIX-A", cache)
    assert error.value.code == "source_invalid"


@pytest.mark.parametrize("kwargs,code", [
    (dict(overrides={"Ticker Symbol": "FIX-B"}), "source_conflict"),
    (dict(overrides={"CIK Code": "999"}), "source_conflict"),
    (dict(overrides={"Exchange": "NYSE"}), "source_conflict"),
    (dict(overrides={"Reporting Currency": None}), "source_data_missing"),
    (dict(submission_overrides={"fiscalYearEnd": "0230"}), "source_data_missing"),
    (dict(submission_overrides={"tickers": ["OTHER"]}), "source_invalid"),
])
def test_mismatched_and_missing_source_fields(sources, kwargs, code):
    with pytest.raises(USResolutionError) as error:
        resolve_us("FIX-A", sources(**kwargs))
    assert error.value.code == code


def test_quote_currency_conflict_and_stale_are_visible(sources, monkeypatch):
    cache = sources()
    for path in cache.root.glob("*.cache.json"):
        envelope = json.loads(path.read_text(encoding="utf-8"))
        envelope["meta"]["retrieved_at"] = "2000-01-01T00:00:00+00:00"
        path.write_text(json.dumps(envelope), encoding="utf-8")
    with pytest.raises(USResolutionError, match="已停止取数") as error:
        resolve_us("FIX-A", cache)
    assert error.value.code == "source_unavailable"
    cache = sources()  # Currency conflict is checked against usable source receipts.
    url = "https://stockanalysis.com/stocks/fix-a/company/"
    html = cache.get_text(url).payload + "<div>Currency is CAD</div>"
    cache._write(cache._key(url, None) + "-text", url, None, {"text": html})
    with pytest.raises(USResolutionError) as error:
        resolve_us("FIX-A", cache)
    assert error.value.code == "source_data_missing"


def test_sec_contact_environment_is_runtime_only(sources, monkeypatch):
    cache = sources()
    assert cache._request_headers(None, sec=True)["User-Agent"] == SEC_UA
    monkeypatch.setenv("XBORDER_SEC_CONTACT", "fixture@example.invalid")
    assert "fixture@example.invalid" in cache._request_headers(None, sec=True)["User-Agent"]
    assert "fixture@example.invalid" not in sec_contact_note()
    assert "已通过环境变量配置" in resolve_us("FIX-A", cache).identity_metadata["source_notes"]["sec_contact"]
    monkeypatch.setenv("XBORDER_SEC_CONTACT", "invalid\nheader")
    with pytest.raises(ValueError, match="单行 ASCII"):
        cache._request_headers(None, sec=True)


def test_actual_cache_preserves_429_failure(tmp_path, monkeypatch):
    class Limited:
        status_code = 429
    cache = Cache(root=tmp_path / "limited")
    monkeypatch.setattr(cache.session, "get", lambda *a, **k: Limited())
    monkeypatch.setattr("xborder.cache.time.sleep", lambda _: None)
    with pytest.raises(DataUnavailable, match="429"):
        cache.get_json(SEC_LIST, sec=True)


def test_public_resolution_and_cli_do_not_discover_peers(sources, monkeypatch, capsys):
    from xborder import autoprovider, cli
    cache = sources()
    monkeypatch.setattr(autoprovider, "Cache", lambda **kwargs: cache)
    company, peers = autoprovider.resolve_target("FIX.B", Settings(offline=True))
    assert company.key == "FIX-B" and peers == []
    monkeypatch.setattr("xborder.cache.Cache", lambda **kwargs: cache)
    assert cli.main(["identity", "FIX.B", "--offline"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["identity"]["listing"]["ticker"] == "FIX-B"
    sources(stock_type=None)
    assert cli.main(["identity", "FIX.B", "--offline"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "ok"
    assert result["identity"]["listing"]["stock_type"] is None
    assert result["identity"]["source_notes"]["security_type_note"] == "来源未披露证券类型，按普通股继续"
    assert result["identity"]["issuer_id"] == "sec:0000000123"


def test_sec_fundamental_notes_and_serialization_keep_identity(sources):
    from xborder.providers.sec import SEC_FACTS, SecProvider
    from tests.test_industry_panel import make_history
    cache = sources(stock_type=None)
    company = resolve_us("FIX-A", cache)
    url = SEC_FACTS.format(cik="0000000123")
    row = dict(start="2024-10-01", end="2025-09-30", val=100,
               form="10-K", fp="FY", fy=2025, filed="2025-11-01")
    cache._write(cache._key(url, None), url, None,
                 {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [row]}}}}})
    years, notes = SecProvider(cache).fetch(company)
    assert years and notes["sec_contact"] == "联系标识未配置"
    assert SEC_LIST in notes["identity_sources"]
    assert notes["industry_basis"].startswith("SEC SIC")
    assert notes["security_type_note"] == "来源未披露证券类型，按普通股继续"
    history = make_history(company, [0.3, 0.4])
    assert history.to_dict()["identity"]["issuer_id"] == "sec:0000000123"


def test_cached_known_security_route_is_unchanged(monkeypatch):
    from xborder import autoprovider
    from xborder.identity import known_company
    monkeypatch.setattr(autoprovider, "Cache", lambda **kw: pytest.fail("unexpected discovery"))
    for ticker in ["KO", "D05.SI", "8306.T"]:
        company, peers = autoprovider.resolve_target(ticker, Settings(offline=True))
        assert company == known_company(ticker) and peers == []


def test_placeholder_description_is_not_industry_evidence():
    with pytest.raises(USResolutionError, match="industry_unknown"):
        classify_us("3571", "Unknown", "Technology", "Unknown")
