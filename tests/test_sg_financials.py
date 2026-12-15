"""Synthetic offline SG accounting and model-boundary regressions."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from tests.test_sg_identity import sg_source
from xborder import autoprovider, pipeline, repository
from xborder.cache import DataUnavailable
from xborder.config import Settings
from xborder.models import CompanyHistory
from xborder.providers.sg import resolve_sg
from xborder.providers.stockanalysis import StockAnalysisProvider


def financial_cache(fiscal="April - March", currency="SGD", unit="millions"):
    html = f"Financials in {unit} {currency}. Fiscal year is {fiscal}."
    html += '<table><tr><th>Fiscal Year</th><th>FY 2024</th></tr><tr><td>Period Ending</td><td>source date</td></tr>'
    fields = {"Revenue": "100", "Net Income": "10", "Earnings Per Share": "2",
              "Total Common Equity": "50", "Total Common Shares Outstanding": "5",
              "Book Value Per Share": "10", "Dividend Per Share": "1", "Return on Equity": "20%",
              "Operating Cash Flow": "12", "Capital Expenditures": "(3)"}
    html += ''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k, v in fields.items()) + '</table>'
    return SimpleNamespace(get_text=lambda url: SimpleNamespace(payload=html, retrieved_at="fixture-time"))


@pytest.mark.parametrize("fiscal,end", [("April - March", "2024-03-31"),
    ("January - December", "2024-12-31"), ("March - February", "2024-02-29")])
def test_source_fiscal_year_and_units_override_static_default(sg_source, fiscal, end):
    cache, _ = sg_source(overrides={"Fiscal Year": fiscal})
    company = replace(resolve_sg("Q01.SI", cache), fiscal_year_end="12-31")
    rows, notes = StockAnalysisProvider(financial_cache(fiscal)).fetch(company)
    row = rows[0]
    assert row.period_end.isoformat() == end
    assert (row.revenue, row.net_income, row.equity, row.shares) == (100e6, 10e6, 50e6, 5e6)
    assert (row.eps, row.bvps, row.dps, row.roe, row.cfo, row.capex) == (2, 10, 1, .2, 12e6, 3e6)
    assert "millions SGD" in notes["amount_unit"] and fiscal in notes["fiscal_year_end"]
    assert "2019" not in str(notes) + str(row.flags) and "年报补充" not in str(notes)


@pytest.mark.parametrize("fiscal", [None, "", "unknown", "April - December"])
def test_missing_or_invalid_fiscal_year_never_defaults(sg_source, fiscal):
    cache, _ = sg_source()
    company = resolve_sg("Q01.SI", cache)
    company.identity_metadata["company_page"]["Fiscal Year"] = fiscal
    with pytest.raises(DataUnavailable, match="source_data_missing"):
        StockAnalysisProvider(financial_cache()).fetch(company)


@pytest.mark.parametrize("options,code", [({"unit": "billions"}, "source_data_missing"),
    ({"currency": "USD"}, "source_conflict"), ({"fiscal": "January - December"}, "source_conflict")])
def test_financial_page_conflicts_are_explicit(sg_source, options, code):
    cache, _ = sg_source(overrides={"Fiscal Year": "April - March"})
    company = resolve_sg("Q01.SI", cache)
    with pytest.raises(DataUnavailable, match=code):
        StockAnalysisProvider(financial_cache(**options)).fetch(company)


def test_each_page_must_disclose_units(sg_source):
    cache, _ = sg_source(overrides={"Fiscal Year": "April - March"})
    company = resolve_sg("Q01.SI", cache)
    good = financial_cache().get_text
    broken = SimpleNamespace(get_text=lambda url: SimpleNamespace(payload="no units") if "/ratios/" in url else good(url))
    with pytest.raises(DataUnavailable, match="ratios.*source|source_data_missing"):
        StockAnalysisProvider(broken).fetch(company)


def test_manual_csv_only_applies_to_dbs(sg_source, monkeypatch):
    cache, _ = sg_source()
    company = resolve_sg("Q01.SI", cache)
    calls = []
    monkeypatch.setattr(repository, "load_manual_csv", lambda path: calls.append(path.name) or ["manual"])
    repo = object.__new__(repository.ResearchRepository)
    assert repo._manual_rows(company) == [] and calls == []
    assert repo._manual_rows(replace(company, key="D05.SI")) == ["manual"]
    assert calls == ["dbs_2019_2020.csv"]


def test_sg_peers_reject_us_industry_links_without_fetching(sg_source, monkeypatch):
    monkeypatch.setattr("xborder.providers.sg.SG_PEER_CANDIDATES", ())
    cache, calls = sg_source()
    company = resolve_sg("Q01.SI", cache)
    company.identity_metadata["company_page"]["Industry URL"] = "https://stockanalysis.com/stocks/industry/banks-regional"
    repo = object.__new__(repository.ResearchRepository)
    repo.cache = cache
    monkeypatch.setattr(repository, "candidates_for", lambda target: [])
    peers, notes = repo.select_peers(company)
    assert peers == [] and len(calls) == 1
    assert "peers_insufficient" in str(notes) and "0/12" in notes[0] and "stocks/industry" in notes[0]


def test_sg_local_candidates_verified_with_cap_and_industry_evidence(sg_source, monkeypatch):
    cache, _ = sg_source(name="Target")
    target = resolve_sg("Q01.SI", cache)
    seeds = [replace(target, key=f"Q{i:02}.SI") for i in range(2, 20)]
    monkeypatch.setattr(repository, "candidates_for", lambda target: seeds)
    calls = []
    def resolve(key, cache):
        calls.append(key)
        i = int(key[1:3])
        fixture, _ = sg_source(symbol=key[:-3], name="Target" if i == 2 else key,
                              overrides={"Industry": "Airlines" if i == 3 else "Banks"})
        return resolve_sg(key, fixture)
    monkeypatch.setattr("xborder.providers.sg.resolve_sg", resolve)
    repo = object.__new__(repository.ResearchRepository)
    repo.cache = cache
    peers, notes = repo.select_peers(target)
    assert len(calls) == 12 and len(peers) == 5 and "12/12" in notes[0]
    assert peers[0].key == "Q04.SI"  # Same issuer name and mismatching industry excluded.
    assert all(p.market == "SG" and "/quote/sgx/" in p.identity_metadata["source_notes"]["peer_selection"] for p in peers)


@pytest.mark.parametrize("industry,profile", [("Banks", "bank"), ("Insurance", "generic")])
def test_sg_financial_report_stops_without_industrial_fallback(sg_source, monkeypatch, industry, profile):
    cache, _ = sg_source(overrides={"Industry": industry})
    monkeypatch.setattr(autoprovider, "Cache", lambda **kwargs: cache)
    company, _ = autoprovider.resolve_target("Q01.SI", Settings(offline=True))
    rows, notes = StockAnalysisProvider(financial_cache("January - December")).fetch(company)
    rows = [replace(rows[0], year=year, period_end=date(year, 12, 31)) for year in (2022, 2023, 2024)]
    history = CompanyHistory(company, rows, {}, 20, date(2026, 11, 27), 20, 1, current_shares=5e6)
    history.source_notes = notes
    fake_repo = SimpleNamespace(load_bundle=lambda *args: (history, [], ["[peers_insufficient] SGX 0"]),
                                dual_listing_snapshot=lambda company: None,
                                cache=SimpleNamespace(manifest=lambda: []), eastmoney=object())
    monkeypatch.setattr(pipeline, "ResearchRepository", lambda settings: fake_repo)
    original_panel = pipeline.build_industry_panel
    def panel(target, peers, provider):
        assert provider is None  # SG must never query A-share banking data.
        return original_panel(target, peers, provider)
    monkeypatch.setattr(pipeline, "build_industry_panel", panel)
    bundle = pipeline.build_bundle(company, Settings(offline=True))
    assert bundle.driver_model["profile"] == 'statement'
    assert bundle.driver_model["status"] == "ok" and len(bundle.valuations) == 3
    original=next(c for c in bundle.caveats if c['code']=='D02')['source_detail']
    assert original['original_model']==profile and "工业" in original['original_reason']
    if profile == "bank":
        assert "NIM" in original['original_reason']
    from xborder.report import render_report
    markdown = render_report(bundle)
    assert "millions SGD" in markdown and "January - December" in markdown
    assert "年报补充" not in markdown and "2019–2020" not in markdown
    assert "peers_insufficient" in markdown and "datacenter.eastmoney.com" not in markdown
