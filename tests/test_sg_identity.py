"""Offline SG source fixtures, distinct from live identity acceptance evidence."""

import json
from types import SimpleNamespace

import pytest
import requests

from xborder.cache import DataUnavailable
from xborder.config import Settings
from xborder.identity import identity_payload
from xborder.industry import profile_for
from xborder.providers.sg import ResolutionError, normalize_sg, resolve_sg
from xborder.providers.stockanalysis import StockAnalysisProvider


@pytest.fixture
def sg_source(monkeypatch):
    monkeypatch.setattr(requests.Session, "get", lambda *a, **k: pytest.fail("network forbidden"))
    def seed(*, symbol="Q01", name="Fixture", overrides=None, currency="SGD", price="SGD", financial="SGD", failure=None, script=""):
        fields = {"Ticker Symbol": symbol, "Exchange": "Singapore Exchange", "ISIN": None,
                  "Sector": "Financials", "Industry": "Banks", "Reporting Currency": financial,
                  "Fiscal Year": "January - December", "Stock Type": None, "Share Class": None}
        fields.update(overrides or {})
        html = f'<h1>{name} Company Description</h1>Currency is {currency}; Price in {price}'
        html += f'<script>const data={{curr:{{main:"{currency}",price:"{price}",financial:"{financial}"}}}};</script><table>'
        html += ''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k, v in fields.items() if v is not None) + '</table>'
        html += f"<script>{script}</script>"
        url = f"https://stockanalysis.com/quote/sgx/{symbol}/company/"
        calls = []
        def get_text(requested):
            calls.append(requested)
            assert requested == url
            if failure:
                raise failure
            return SimpleNamespace(payload=html, retrieved_at="2026-11-28T00:00:00Z", from_cache=True,
                                   stale=False, refresh_failed=False, status=200, sha256="fixture")
        return SimpleNamespace(get_text=get_text), calls
    return seed


@pytest.mark.parametrize("raw", ["D05", "O39", "AAPL", "D05.HK", "D05.SI/", "../D05.SI", ".SI"])
def test_sg_requires_explicit_suffix(raw):
    with pytest.raises(ResolutionError, match="invalid_format"):
        normalize_sg(raw)


def test_identity_preserves_missing_fields_and_separate_currencies(sg_source):
    cache, calls = sg_source(financial="USD")
    company = resolve_sg(" q01.si ", cache)
    identity = identity_payload(company)
    assert company.price_currency == "SGD" and company.financial_currency == "USD"
    assert identity["listing"]["isin"] is None and identity["issuer_id"] is None
    assert identity["listing"]["stock_type"] is None and identity["listing"]["share_class"] is None
    assert identity["source_notes"]["security_type_note"] == identity["listing"]["security_type_note"]
    assert len(calls) == 1 and profile_for(company) == "generic"


@pytest.mark.parametrize("sector,industry,expected", [("Financials", "Banks", "financial"),
    ("Energy", "Oil & Gas", "energy"), ("Consumer Staples", "Grocery Stores", "consumer"),
    ("Industrials", "Airlines", "generic")])
def test_sector_mapping_and_march_year_end(sg_source, sector, industry, expected):
    cache, _ = sg_source(overrides={"Sector": sector, "Industry": industry, "Fiscal Year": "April - March"})
    company = resolve_sg("Q01.SI", cache)
    assert company.sector == expected and company.fiscal_year_end == "03-31"
    assert company.identity_metadata["classification"]["profile"] == "generic"
    assert "无可用 SIC" in company.description


@pytest.mark.parametrize("overrides,code", [({"Ticker Symbol": "OTHER"}, "source_conflict"),
    ({"Exchange": "NYSE"}, "source_conflict"), ({"Reporting Currency": "USD"}, "source_conflict"),
    ({"Sector": "Unknown", "Industry": "Unknown"}, "industry_unknown"),
    ({"Fiscal Year": None}, "source_data_missing"), ({"ISIN": "INVALID"}, "source_conflict"),
    ({"Reporting Currency": None}, "source_data_missing"), ({"Stock Type": "Preferred Stock"}, "unsupported_security"),
    ({"Stock Type": "Trust"}, "unsupported_security"), ({"Industry": "REIT - Retail"}, "unsupported_security"),
    ({"Share Class": "Units"}, "unsupported_security")])
def test_source_conflicts_unknown_and_unsupported(sg_source, overrides, code):
    cache, _ = sg_source(overrides=overrides)
    with pytest.raises(ResolutionError) as error:
        resolve_sg("Q01.SI", cache)
    assert error.value.code == code


def test_d01_style_quote_conflict_keeps_all_evidence(sg_source):
    cache, _ = sg_source(currency="SGD", price="USD", financial="USD")
    with pytest.raises(ResolutionError) as error:
        resolve_sg("Q01.SI", cache)
    assert error.value.code == "source_conflict"
    identity = error.value.identity
    assert identity["financial_currency"] == "USD" and identity["listing"]["quote_currency"] is None
    assert identity["currency_evidence"]["currency_is"] == ["SGD"]
    assert identity["currency_evidence"]["embedded_price"] == identity["currency_evidence"]["price_in"] == ["USD"]


def test_explicit_trust_name_does_not_pass_as_unknown_common_stock(sg_source):
    cache, _ = sg_source(name="Fixture Business Trust")
    with pytest.raises(ResolutionError, match="unsupported_security"):
        resolve_sg("Q01.SI", cache)


@pytest.mark.parametrize("status,code", [(404, "profile_not_found"), (403, "source_unavailable"),
                                       (429, "source_unavailable"), (None, "source_unavailable")])
def test_http_failures_are_not_security_absence(sg_source, status, code):
    response = requests.Response()
    response.status_code = status
    failure = DataUnavailable(f"HTTP {status}" if status else "Read timed out")
    failure.__cause__ = requests.HTTPError(response=response) if status else requests.Timeout("Read timed out")
    cache, _ = sg_source(failure=failure)
    with pytest.raises(ResolutionError) as error:
        resolve_sg("Q01.SI", cache)
    assert error.value.code == code and "不代表证券不存在" in str(error.value)


def test_dynamic_financial_url_is_accepted_by_existing_provider(sg_source):
    cache, _ = sg_source(overrides={"ISIN": "SG1L01001701", "Stock Type": "Common Stock", "Share Class": "Ordinary Shares"})
    company = resolve_sg("Q01.SI", cache)
    assert company.identity_metadata["listing"]["isin"] == "SG1L01001701"
    calls = []
    def financial_page(url):
        calls.append(url)
        html = 'Financials in millions SGD. Fiscal year is January - December.'
        html += '<table><tr><th>Fiscal Year</th><th>FY 2025</th></tr><tr><td>Period Ending</td><td>Dec 31, 2025</td></tr>'
        html += '<tr><td>Revenue</td><td>100</td></tr><tr><td>Net Income</td><td>10</td></tr></table>'
        return SimpleNamespace(payload=html)
    years, notes = StockAnalysisProvider(SimpleNamespace(get_text=financial_page)).fetch(company)
    assert years[0].revenue == 100e6 and notes["provider"] == "stockanalysis"
    base = "https://stockanalysis.com/quote/sgx/Q01/financials"
    assert calls == [base, base + "/balance-sheet/", base + "/cash-flow-statement/", base + "/ratios/"]


def test_identity_cli_and_dynamic_report_routing_preserve_known_pool(sg_source, monkeypatch, capsys):
    from xborder import cli, autoprovider
    from xborder.identity import known_company
    cache, calls = sg_source()
    monkeypatch.setattr("xborder.cache.Cache", lambda **kwargs: cache)
    assert cli.main(["identity", "Q01.SI", "--offline"]) == 0
    assert json.loads(capsys.readouterr().out)["identity"]["listing"]["ticker"] == "Q01.SI"
    assert len(calls) == 1
    monkeypatch.setattr(autoprovider, "Cache", lambda **kwargs: cache)
    company, peers = autoprovider.resolve_target("D05.SI", Settings(offline=True))
    assert company == known_company("D05.SI") and peers == []
    company, peers = autoprovider.resolve_target("Q01.SI", Settings(offline=True))
    assert company.market == "SG" and peers == [] and profile_for(company) == "bank"


def embedded(details=None, profile=None, svelte=True):
    import re
    data = {"details": dict(symbol="Q01", exchange="Singapore Exchange", fiscalYear="January - December",
                            currency="SGD", isin="SG1S04926220", sic="6200", stockType=None, shareClass=None,
                            ipoPrice=12.5),
            "profile": dict(name='Fixture {A}: "quoted"', ipoDate="2024-01-02",
                            sector=dict(value="Financials", url="stocks/sector/financials"),
                            industry=dict(value="Banks", url="stocks/industry/banks"))}
    data["details"].update(details or {})
    data["profile"].update(profile or {})
    text = json.dumps(data, separators=(",", ":"))
    if svelte:
        text = re.sub(r'"([A-Za-z]+)":', r'\1:', text).replace("ipoPrice:null", "ipoPrice:void 0")
    return "const data=" + text


@pytest.mark.parametrize("svelte", [True, False])
def test_embedded_json_or_svelte_fields_and_links(sg_source, svelte):
    cache, _ = sg_source(script=embedded(svelte=svelte, details={"stockType": "Common Stock", "shareClass": "Ordinary Shares"}))
    company = resolve_sg("Q01.SI", cache)
    identity = company.identity_metadata
    assert identity["profile_parsing"]["mode"] == "embedded"
    assert identity["isin"] == identity["listing"]["isin"] == "SG1S04926220"
    assert identity["sic"] == "6200" and company.sector == "financial"
    assert identity["listing"]["stock_type"] == "Common Stock" and identity["listing"]["share_class"] == "Ordinary Shares"
    assert identity["ipo_date"] == "2024-01-02" and identity["ipo_price"] == 12.5
    assert company.name == 'Fixture {A}: "quoted"'
    assert identity["company_page"]["Sector URL"] == "https://stockanalysis.com/stocks/sector/financials"
    assert identity["profile_parsing"]["blocks"]["profile"]["industry"]["url"] == "stocks/industry/banks"


def test_broken_block_falls_back_to_real_table_labels(sg_source):
    cache, _ = sg_source(script='const data={details:{symbol:"Q01", broken:}, profile:{}}',
                        overrides={"ISIN Number": "SG1V61937297", "SIC Code": "4512",
                                   "IPO Date": "Jan 2, 2024", "IPO Price": "$12.50"})
    company = resolve_sg("Q01.SI", cache)
    identity = company.identity_metadata
    assert identity["profile_parsing"]["mode"] == "table"
    assert "回退表格" in identity["source_notes"]["profile_parsing"]
    assert identity["isin"] == "SG1V61937297" and identity["sic"] == "4512"
    assert identity["ipo_date"] == "2024-01-02" and identity["ipo_price"] == 12.5
    assert company.sector == "generic"  # SIC, not the fixture's Financials label, is primary.


def test_embedded_null_and_void_are_missing_not_invented(sg_source):
    cache, _ = sg_source(script=embedded(details={"isin": None, "sic": None, "ipoPrice": None}, profile={"ipoDate": None}))
    identity = resolve_sg("Q01.SI", cache).identity_metadata
    assert identity["profile_parsing"]["mode"] == "embedded"
    for field in ("isin", "sic", "ipo_date", "ipo_price"):
        assert identity[field] is None and "来源未披露" in identity["source_notes"][field]


@pytest.mark.parametrize("sic,sector", [("6020", "financial"), ("6200", "financial"), ("4512", "generic"), ("5411", "consumer"), ("9999", "financial")])
def test_sic_mapping_and_meaningless_code_fallback(sg_source, sic, sector):
    cache, _ = sg_source(script=embedded(details={"sic": sic}))
    company = resolve_sg("Q01.SI", cache)
    assert company.sector == sector
    assert ("无可用 SIC" if sic == "9999" else f"StockAnalysis SIC {sic}") in company.description


def test_embedded_d01_conflict_preserves_identifiers(sg_source):
    cache, _ = sg_source(currency="SGD", price="USD", financial="USD", script=embedded(
        details={"currency": "USD", "isin": "BMG2624N1535", "sic": "5411", "ipoPrice": None}, profile={"ipoDate": None}))
    with pytest.raises(ResolutionError) as error:
        resolve_sg("Q01.SI", cache)
    assert error.value.code == "source_conflict"
    assert error.value.identity["isin"] == "BMG2624N1535" and error.value.identity["sic"] == "5411"
    assert error.value.identity["ipo_date"] is None


def test_embedded_and_table_currency_disagreement_is_not_hidden(sg_source):
    cache, _ = sg_source(script=embedded(details={"currency": "USD"}))
    with pytest.raises(ResolutionError) as error:
        resolve_sg("Q01.SI", cache)
    assert error.value.code == "source_conflict"
    assert "Reporting Currency" in error.value.identity["profile_parsing"]["table_conflicts"]


def test_meaningful_sic_survives_unknown_industry_text(sg_source):
    cache, _ = sg_source(script=embedded(details={"sic": "6020"}, profile={
        "sector": {"value": "Unknown"}, "industry": {"value": "Unknown"}}))
    company = resolve_sg("Q01.SI", cache)
    assert company.sector == "financial" and company.subsector == "bank"
