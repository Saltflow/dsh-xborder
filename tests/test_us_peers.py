"""Synthetic, offline source contracts; these fixtures are not market evidence."""

from types import SimpleNamespace

import pytest
import requests

from xborder.cache import DataUnavailable
from xborder.config import Settings
from xborder.providers.us import SEC_LIST, SEC_SUBMISSIONS, resolve_us
from xborder.providers.us_peers import discover_us_peers
from xborder.providers.sec import SEC_FACTS, SecProvider
from xborder.repository import ResearchRepository

INDUSTRY = "https://stockanalysis.com/stocks/industry/test-devices/"
SECTOR = "https://stockanalysis.com/stocks/sector/technology/"


@pytest.fixture
def market(monkeypatch):
    monkeypatch.setattr(requests.Session, "get", lambda *a, **k: pytest.fail("network forbidden"))
    rows = [[1, "Target", "TEST", "Nasdaq"], [1, "Target B", "TEST-B", "Nasdaq"],
            [2, "Peer", "PEER", "Nasdaq"], [2, "Peer B", "PEER-B", "Nasdaq"],
            [3, "ADR", "ADRX", "Nasdaq"], [4, "OTC", "OTCX", "OTC"],
            [5, "Other", "OTHER", "NYSE"], [6, "Shell", "SHELL", "Nasdaq"],
            [7, "Preferred", "PREF", "Nasdaq"], [8, "Mismatch", "DIFF", "Nasdaq"]]
    payloads = {SEC_LIST: {"fields": ["cik", "name", "ticker", "exchange"], "data": rows}}
    for cik, name, ticker, exchange in rows:
        siblings = [r for r in rows if r[0] == cik]
        payloads[SEC_SUBMISSIONS.format(cik=str(cik).zfill(10))] = dict(
            cik=str(cik), name=name, sic="6770" if ticker == "SHELL" else "3571",
            sicDescription="Electronic Computers", fiscalYearEnd="1231", entityType="operating",
            tickers=[r[2] for r in siblings], exchanges=[r[3] for r in siblings])
        fields = {"Ticker Symbol": ticker, "CIK Code": str(cik), "Exchange": exchange,
                  "Stock Type": {"ADRX": "ADR", "PREF": "Preferred Stock"}.get(ticker, "Common Stock"),
                  "Reporting Currency": "USD", "Sector": '<a href="/stocks/sector/technology/">Technology</a>',
                  "Industry": '<a href="/stocks/industry/test-devices/">Test Devices</a>'}
        if ticker == "DIFF":
            fields["Industry"] = "Other Industry"
        payloads[f"https://stockanalysis.com/stocks/{ticker.lower()}/company/"] = (
            "Currency is USD<table>" + "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in fields.items()) + "</table>")
    payloads[INDUSTRY] = ('<table><thead><tr><th>Symbol</th><th>Market Cap</th></tr></thead><tbody>' +
        ''.join(f'<tr><td>{r[2]}</td><td>{100 if r[2] in ("TEST", "OTHER") else 10}B</td></tr>' for r in rows) + '</tbody></table>')
    calls = []
    payloads[SECTOR] = payloads[INDUSTRY]

    def read(url, **kwargs):
        calls.append(url)
        payload = payloads[url]
        if isinstance(payload, Exception):
            raise payload
        return SimpleNamespace(payload=payload, retrieved_at="2026-11-28T00:00:00Z", from_cache=True,
                               stale=False, refresh_failed=False, status=200, sha256="fixture")
    cache = SimpleNamespace(get_text=read, get_json=read)
    return cache, payloads, calls


def test_peers_filter_classes_types_industry_and_exchange_priority(market):
    cache, _, calls = market
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert [p.key for p in peers] == ["PEER", "OTHER"]
    assert len({p.identity_metadata["cik"] for p in peers}) == 2
    assert not any("test-b/company" in url or "peer-b/company" in url or "otcx/company" in url for url in calls)
    assert any("peers_insufficient" in note for note in notes)
    assert target.identity_metadata["peer_discovery"]["too_few"]
    assert target.identity_metadata["peer_discovery"]["sector_triggered"]
    assert not target.identity_metadata["peer_discovery"]["size_mismatch"]
    assert any("同行 PEER" in note and "peer/company/" in note and "SIC=3571" in note for note in notes)
    for peer in peers:
        assert peer.identity_metadata["peer_evidence"]["industry_page"] == INDUSTRY
        assert peer.identity_metadata["peer_evidence"]["sic"] == "3571"


@pytest.mark.parametrize("status,code", [(404, "industry_page_not_found"), (403, "industry_source_unavailable"), (429, "industry_rate_limited")])
def test_industry_http_failure_never_fills_from_pool(market, monkeypatch, status, code):
    cache, payloads, _ = market
    response = requests.Response()
    response.status_code = status
    failure = DataUnavailable(f"HTTP {status}")
    failure.__cause__ = requests.HTTPError(response=response)
    payloads[INDUSTRY] = failure
    target = resolve_us("TEST", cache)
    repo = object.__new__(ResearchRepository)
    repo.cache = cache
    monkeypatch.setattr("xborder.repository.candidates_for", lambda *a: pytest.fail("unrelated pool"))
    peers, notes = repo.select_peers(target)
    assert peers == [] and any(code in note for note in notes)
    assert target.identity_metadata["peer_discovery"]["status"] == code


def test_short_financial_history_excludes_quarters_and_merges_tags(market, monkeypatch):
    cache, payloads, _ = market
    company = resolve_us("TEST", cache)
    def row(year, value, start=None):
        return dict(start=start or f"{year}-01-01", end=f"{year}-12-31", val=value,
                    filed="2026-02-01", fp="FY", form="10-K")
    payloads[SEC_FACTS.format(cik="0000000001")] = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [row(2022, 50)]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [row(2024, 70), row(2025, 90), row(2025, 30, "2025-10-01")]}}
    }}}
    provider = SecProvider(cache)
    years, notes = provider.fetch(company)
    assert [(y.year, y.revenue) for y in years] == [(2022, 50), (2024, 70), (2025, 90)]
    assert notes["url"] == SEC_FACTS.format(cik="0000000001")
    assert all(y.net_income is None for y in years)
    repo = object.__new__(ResearchRepository)
    repo.settings, repo.cache, repo.sec, repo._histories = Settings(), cache, provider, {}
    assert repo._primary_fundamentals(company)[0] == years
    chart = SimpleNamespace(symbol="TEST", current_price=10, current_date=years[-1].period_end, bars=[], at=lambda _: None)
    repo.yahoo = SimpleNamespace(chart=lambda *a, **k: chart)
    history = repo.load_company(company)
    assert [y.year for y in history.years] == [2022, 2024, 2025]
    assert "2023" in history.source_notes["financial_history"]
    assert any("financial_insufficient" in flag for flag in history.flags)


@pytest.mark.parametrize("reject", [False, True])
def test_size_order_five_peer_limit_and_twenty_candidate_budget(market, reject):
    cache, payloads, _ = market
    template = payloads["https://stockanalysis.com/stocks/test/company/"]
    for i in range(25):
        ticker, cik = f"SIZE{i}", 100 + i
        payloads[SEC_LIST]["data"].append([cik, ticker, ticker, "Nasdaq"])
        payloads[SEC_SUBMISSIONS.format(cik=str(cik).zfill(10))] = dict(
            cik=cik, name=ticker, sic="3571", sicDescription="Electronic Computers",
            fiscalYearEnd="1231", entityType="operating", tickers=[ticker], exchanges=["Nasdaq"])
        html = template.replace("TEST", ticker).replace("<td>1</td>", f"<td>{cik}</td>")
        if reject:
            html = html.replace("Common Stock", "ADR")
        payloads[f"https://stockanalysis.com/stocks/{ticker.lower()}/company/"] = html
        payloads[INDUSTRY] = payloads[INDUSTRY].replace("</tbody>", f"<tr><td>{ticker}</td><td>{95+i}B</td></tr></tbody>")
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    if reject:
        assert peers == []
        assert target.identity_metadata["peer_discovery"]["examined"] == 20
        assert any("20" in note and "上限" in note for note in notes)
    else:
        assert len(peers) == 5 and peers[0].key == "SIZE5"


@pytest.mark.parametrize("payload,code", [("<html>not a table</html>", "industry_page_invalid"),
                                          (DataUnavailable("Read timed out"), "industry_source_unavailable")])
def test_bad_or_unavailable_industry_is_visible(market, payload, code):
    cache, payloads, _ = market
    payloads[INDUSTRY] = payload
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert not peers and any(code in note for note in notes)


def test_sec_fiscal_end_units_and_no_complete_annuals(market):
    cache, payloads, _ = market
    company = resolve_us("TEST", cache)
    def instant(end, value):
        return dict(end=end, val=value, filed="2026-02-01", fp="FY", form="10-K")
    url = SEC_FACTS.format(cik="0000000001")
    payloads[url] = {"facts": {"us-gaap": {"StockholdersEquity": {"units": {
        "USD": [instant("2025-12-31", 100), instant("2025-09-30", 30)],
        "CAD": [instant("2025-12-31", 999)]}}}}}
    years, _ = SecProvider(cache).fetch(company)
    assert len(years) == 1 and years[0].equity == 100
    payloads[url]["facts"]["us-gaap"]["StockholdersEquity"]["units"]["USD"] = [instant("2025-09-30", 30)]
    with pytest.raises(DataUnavailable, match="financial_insufficient"):
        SecProvider(cache).fetch(company)


@pytest.fixture
def sector_market(market):
    cache, payloads, calls = market
    company_url = "https://stockanalysis.com/stocks/diff/company/"
    payloads[company_url] = payloads[company_url].replace(
        "Other Industry", '<a href="/stocks/industry/test-devices/">Test Devices</a>')
    payloads[INDUSTRY] = payloads[INDUSTRY].replace("<td>TEST</td><td>100B", "<td>TEST</td><td>10000B")
    template = payloads["https://stockanalysis.com/stocks/test/company/"]
    for i in range(3):
        ticker, cik = f"BIG{i}", 100 + i
        payloads[SEC_LIST]["data"].append([cik, ticker, ticker, "Nasdaq"])
        payloads[SEC_SUBMISSIONS.format(cik=str(cik).zfill(10))] = dict(
            cik=cik, name=ticker, sic="7372", sicDescription="Software", fiscalYearEnd="1231",
            entityType="operating", tickers=[ticker], exchanges=["Nasdaq"])
        payloads[f"https://stockanalysis.com/stocks/{ticker.lower()}/company/"] = (
            template.replace("TEST", ticker).replace("<td>1</td>", f"<td>{cik}</td>")
            .replace("test-devices", "software").replace("Test Devices", "Software"))
    header = '<table><thead><tr><th>Symbol</th><th>Market Cap</th></tr></thead><tbody>'
    payloads[SECTOR] = header + ''.join(f'<tr><td>BIG{i}</td><td>{9000-i*1000}B</td></tr>' for i in range(3)) + '</tbody></table>'
    payloads["https://stockanalysis.com/stocks/industry/software/"] = payloads[SECTOR]
    return cache, payloads, calls


def test_scale_mismatch_switches_to_verified_sector_and_preserves_evidence(sector_market):
    cache, _, calls = sector_market
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    evidence = target.identity_metadata["peer_discovery"]
    assert [p.key for p in peers] == ["BIG0", "BIG1", "BIG2"]
    assert evidence["sector_triggered"] and evidence["size_mismatch"] and not evidence["too_few"]
    assert evidence["industry_max_cap"] == 100e9 and evidence["scale_threshold"] == 500e9
    assert evidence["industry_candidates"] and evidence["examined"] <= 20
    assert any("同细分行业无规模可比" in note and INDUSTRY in note for note in notes)
    assert all(p.identity_metadata["peer_evidence"]["comparison_scope"] == "cross_industry" for p in peers)
    assert all("跨细分行业 + sector=Technology" in p.identity_metadata["source_notes"]["peer_selection"] for p in peers)
    assert calls.count("https://stockanalysis.com/stocks/industry/software/") == 1


@pytest.mark.parametrize("status,code", [(404, "sector_page_not_found"), (429, "sector_rate_limited")])
def test_sector_page_http_errors_are_separate(sector_market, status, code):
    cache, payloads, _ = sector_market
    response = requests.Response()
    response.status_code = status
    failure = DataUnavailable(f"HTTP {status}")
    failure.__cause__ = requests.HTTPError(response=response)
    payloads[SECTOR] = failure
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert not peers and any(code in note for note in notes)
    assert target.identity_metadata["peer_discovery"]["industry_candidates"]


def test_sector_still_insufficient_excludes_unverified_industry(sector_market):
    cache, payloads, _ = sector_market
    url = "https://stockanalysis.com/stocks/industry/software/"
    payloads[url] = payloads[url].replace("BIG2", "UNRELATED")
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert len(peers) == 2 and any("industry_unverified" in note for note in notes)
    assert any("peers_insufficient" in note for note in notes)


@pytest.mark.parametrize("target_cap", ["100B", "2000B"])
def test_sufficient_industry_and_exact_scale_boundary_do_not_broaden(sector_market, target_cap):
    cache, payloads, calls = sector_market
    payloads[INDUSTRY] = payloads[INDUSTRY].replace("<td>TEST</td><td>10000B", f"<td>TEST</td><td>{target_cap}")
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert len(peers) == 3 and SECTOR not in calls
    assert not target.identity_metadata["peer_discovery"]["sector_triggered"]
    assert all(p.identity_metadata["peer_evidence"]["comparison_scope"] == "same_industry" for p in peers)
    assert any("未触发 sector 放宽" in note for note in notes)


def test_two_phases_share_one_candidate_budget(sector_market, monkeypatch):
    cache, _, _ = sector_market
    monkeypatch.setattr("xborder.providers.us_peers.MAX_CANDIDATES", 7)
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert target.identity_metadata["peer_discovery"]["examined"] == 7
    assert len(peers) == 1 and peers[0].key == "BIG0"
    assert any("两阶段合计 7" in note for note in notes)


def test_missing_sector_link_is_not_guessed(sector_market):
    cache, payloads, calls = sector_market
    url = "https://stockanalysis.com/stocks/test/company/"
    payloads[url] = payloads[url].replace('<a href="/stocks/sector/technology/">Technology</a>', "Technology")
    target = resolve_us("TEST", cache)
    peers, notes = discover_us_peers(target, cache)
    assert not peers and SECTOR not in calls
    assert any("sector_link_missing" in note for note in notes)
