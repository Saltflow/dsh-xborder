"""Offline synthetic SG statement mapping and finite peer-family contracts."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from tests.test_sg_identity import sg_source
from tests.test_sg_financials import financial_cache
from xborder import pipeline, repository
from xborder.config import Settings
from xborder.models import CompanyHistory
from xborder.providers.sg import peer_industry_basis, resolve_sg
from xborder.providers.stockanalysis import StockAnalysisProvider


def statement_cache(missing=()):
    base = financial_cache().get_text("").payload
    # Put near matches first to prove no cash/FCF prefix substitution occurs.
    fields = {"Cash & Short-Term Investments": "999", "Free Cash Flow Per Share": "88",
              "Operating Cash Flow Growth": "99%", "Cash & Equivalents": "25",
              "Total Debt": "30", "Depreciation & Amortization": "4", "Free Cash Flow": "8.9"}
    for label in missing:
        import re
        base = re.sub(r'<tr><td>' + re.escape(label) + r'</td>.*?</tr>', '', base)
    rows = ''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k, v in fields.items() if k not in missing)
    html = base.replace('<tr><td>Revenue', rows + '<tr><td>Revenue')
    return SimpleNamespace(get_text=lambda url: SimpleNamespace(payload=html, retrieved_at="fixture"))


def airline(sg_source):
    cache, _ = sg_source(overrides={"Sector": "Industrials", "Industry": "Airlines", "Fiscal Year": "April - March"})
    return resolve_sg("Q01.SI", cache)


def test_exact_cash_fields_units_and_source_fcf_rounding(sg_source):
    rows, notes = StockAnalysisProvider(statement_cache()).fetch(airline(sg_source))
    row = rows[0]
    assert row.period_end == date(2024, 3, 31)
    assert (row.cash, row.debt, row.depreciation, row.cfo, row.capex, row.fcf) == (25e6, 30e6, 4e6, 12e6, 3e6, 8.9e6)
    assert row.fcf_conversion == .89  # Preserve disclosed FCF, not 12-3=9.
    assert "Cash & Equivalents" in row.sources["cash"] and "×1e6" in row.sources["cash"]
    assert "Free Cash Flow" in row.sources["fcf"] and "cash-flow-statement" in row.sources["cfo"]
    assert "显示舍入差" in notes["cash_fields"]


@pytest.mark.parametrize("label,field", [("Cash & Equivalents", "cash"), ("Total Debt", "debt"),
    ("Depreciation & Amortization", "depreciation"), ("Operating Cash Flow", "cfo"), ("Capital Expenditures", "capex")])
def test_missing_exact_fields_never_use_near_match_or_zero(sg_source, label, field):
    row = StockAnalysisProvider(statement_cache((label, "Free Cash Flow"))).fetch(airline(sg_source))[0][0]
    assert getattr(row, field) is None and field not in row.sources
    assert any("field_missing" in flag and label in flag for flag in row.flags)
    if field in {"cfo", "capex"}:
        assert row.fcf is None and row.fcf_conversion is None


def test_fcf_missing_uses_only_existing_documented_cfo_capex_derivation(sg_source):
    row = StockAnalysisProvider(statement_cache(("Free Cash Flow",))).fetch(airline(sg_source))[0][0]
    assert row.fcf == 9e6 and "cfo - abs(capex)" in row.sources["fcf"]
    assert any("Free Cash Flow" in flag for flag in row.flags)


@pytest.mark.parametrize("left,right,sector,accepted", [
    ("Banks", "Banks - Regional", "Financials", True),
    ("Banks - Regional", "Banks", "Financials", True),
    ("Banks - Regional", "Banks - Regional", "Financials", True),
    ("Banks", "Insurance", "Financials", False),
    ("Banks", "Banks - Diversified", "Financials", False),
    ("Banks", "Private Banks", "Financials", False),
    ("Banks", "Banks", "Industrials", False),
])
def test_finite_family_mapping_has_no_substring_heuristic(left, right, sector, accepted):
    basis = peer_industry_basis({"Sector": "Financials", "Industry": left}, {"Sector": sector, "Industry": right})
    assert bool(basis) is accepted
    if accepted:
        assert "同族行业：Banks / Banks - Regional" in basis


def test_user_nominated_peer_is_resolved_not_assumed_and_insurance_rejected(sg_source, monkeypatch):
    cache, _ = sg_source(name="Target", overrides={"Industry": "Banks - Regional"})
    target = resolve_sg("Q01.SI", cache)
    monkeypatch.setattr(repository, "candidates_for", lambda target: [replace(target, key="Q02.SI"), replace(target, key="Q03.SI")])
    monkeypatch.setattr("xborder.providers.sg.SG_PEER_CANDIDATES", ("Q04.SI", "Q02.SI"))
    calls = []
    def resolve(key, cache):
        calls.append(key)
        fixture, _ = sg_source(symbol=key[:-3], name=key, overrides={"Industry": "Insurance" if key == "Q03.SI" else "Banks"})
        return resolve_sg(key, fixture)
    monkeypatch.setattr("xborder.providers.sg.resolve_sg", resolve)
    repo = object.__new__(repository.ResearchRepository)
    repo.cache = cache
    peers, notes = repo.select_peers(target)
    assert calls == ["Q02.SI", "Q03.SI", "Q04.SI"] and [p.key for p in peers] == ["Q02.SI", "Q04.SI"]
    assert "peers_insufficient" in str(notes) and "Insurance" in str(notes)
    assert all("同族行业：Banks / Banks - Regional" in p.identity_metadata["source_notes"]["peer_selection"] for p in peers)


@pytest.mark.parametrize("cash_present", [True, False])
def test_nonfinancial_report_uses_existing_model_gate(sg_source, monkeypatch, cash_present):
    company = airline(sg_source)
    rows, notes = StockAnalysisProvider(statement_cache(() if cash_present else ("Cash & Equivalents",))).fetch(company)
    rows = [replace(rows[0], year=year, period_end=date(year, 3, 31)) for year in (2022, 2023, 2024)]
    history = CompanyHistory(company, rows, {}, 20, date(2026, 11, 27), 20, 1, current_shares=5e6, source_notes=notes)
    repo = SimpleNamespace(load_bundle=lambda *args: (history, [], []), cache=SimpleNamespace(manifest=lambda: []),
                           dual_listing_snapshot=lambda company: None, eastmoney=None)
    monkeypatch.setattr(pipeline, "ResearchRepository", lambda settings: repo)
    bundle = pipeline.build_bundle(company, Settings(offline=True))
    if cash_present:
        assert bundle.valuations and bundle.valuation_basis != "unavailable"
    else:
        assert len(bundle.valuations)==3 and bundle.target.latest.cash is None
        assert "缺少现金余额" in next(c for c in bundle.caveats if c['code']=='D02')['reason']
