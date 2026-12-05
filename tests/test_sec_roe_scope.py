"""Attribution pairing survives serialization, normalization and stale recipes."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.diagnostics import growth_diagnostics
from xborder.providers.sec import SecProvider
from xborder.report import render_report
from xborder.universe import COMPANIES
from xborder.valuation import derive_assumptions, evaluate
from xborder.workbench import calculate, make_snapshot, prepare
from tests.test_workbench import bundle


def fetch(values, end="2025-12-31"):
    facts = {tag: {"units": {"USD": [dict(val=value, end=end, filed="2026-02-01",
              fp="FY", form="10-K", **({"start": "2025-01-01"} if "Income" in tag or "Profit" in tag else {}))]}}
             for tag, value in {"Revenues": 500, **values}.items()}
    response = SimpleNamespace(payload={"facts": {"us-gaap": facts}}, retrieved_at="2026-12-05",
                               status=200, sha256="fixture", stale=False)
    return SecProvider(SimpleNamespace(get_json=lambda *a, **k: response)).fetch(COMPANIES["KO"])[0][0]


@pytest.mark.parametrize("values,scope,roe", [
    ({"NetIncomeLoss": 10, "StockholdersEquity": 100, "ProfitLoss": 30, "Equity": 200}, "parent", .1),
    ({"NetIncomeLoss": 10, "Equity": 200}, None, None),
    ({"ProfitLoss": 30, "StockholdersEquity": 100}, None, None),
    ({"ProfitLoss": 30, "Equity": 200}, "consolidated", .15),
    ({"NetIncomeLoss": 10, "StockholdersEquity": 100}, "parent", .1),
    ({}, None, None),
    ({"ProfitLossAttributableToOwnersOfParent": 10, "EquityAttributableToOwnersOfParent": 100}, "parent", .1),
    ({"ProfitLoss": 30, "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": 200}, "consolidated", .15),
    ({"NetProfitLoss": 10, "StockholdersEquity": 100}, None, None),
    ({"NetIncomeLoss": 0, "StockholdersEquity": 100}, "parent", 0),
    ({"NetIncomeLoss": 10, "StockholdersEquity": 0}, None, None),
    ({"NetIncomeLoss": 10, "StockholdersEquity": 100, "EquityAttributableToOwnersOfParent": 110}, None, None),
])
def test_pairing(values, scope, roe):
    year = fetch(values)
    assert year.roe == roe and year.roe_evidence["scope"] == scope
    assert year.to_dict()["roe_evidence"] == year.roe_evidence
    assert replace(year).roe == roe  # __post_init__ must not repair a rejected pair.
    assert year.roe_evidence["user_text"] in year.flags


def scope_bundle(scope="rejected"):
    b = bundle()
    row = fetch({"NetIncomeLoss": 10, "Equity": 200} if scope == "rejected" else
                {"ProfitLoss": 30, "Equity": 200} if scope == "consolidated" else
                {"NetIncomeLoss": 10, "StockholdersEquity": 100})
    b.target.latest.sources["roe_evidence"] = row.sources["roe_evidence"]
    b.target.years[-1] = replace(b.target.latest, roe=row.roe)
    return replace(b)


@pytest.mark.parametrize("scope", ["rejected", "consolidated", "parent"])
def test_downstream_report_and_snapshot(scope):
    b = scope_bundle(scope)
    a = derive_assumptions(b.target, Settings())
    p = _bundle_json(b)
    receipts = [c for c in p["caveats"] if c["code"] == "SEC_ROE_SCOPE"]
    assert receipts and all(c["user_text"] in render_report(b) for c in receipts)
    blocked = scope != "parent"
    assert bool(p["valuations"]) != blocked
    if blocked:
        assert a.base == {} and a.diagnostics["normalized_roe"] is None
        assert growth_diagnostics(b.target)["normalized_roe"] is None
        assert b.target.average("roe") is None
        assert evaluate(b.target, b.assumptions, Settings(), b.driver_model) == {}
        assert p["central"] is None and not p["workbench"]["prices"]
        request = prepare(bundle())["recipe"]  # Previously valid prices must disappear.
        request["snapshot"] = make_snapshot(b)
        assert not calculate(request).valuations


def test_same_year_different_period_is_rejected():
    from datetime import date
    from xborder.providers.sec import _roe_pair
    facts = {tag: dict(fiscal_year_end="12-31", units={"USD": [dict(val=v, end=end,
             filed="2026-02-01", fp="FY", form="10-K")]}) for tag, v, end in
             [("NetIncomeLoss", 10, "2025-12-31"), ("StockholdersEquity", 100, "2025-12-28")]}
    result = _roe_pair(facts, 2025, date(2025, 12, 31), "USD", "fixture")
    assert result["roe"] is None and result["reason"] == "period_mismatch"


def test_legacy_sec_snapshot_cannot_keep_unverified_prices():
    b = bundle()
    year = b.target.latest
    year.sources = dict(net_income="SEC EDGAR companyfacts (annual FY frame)")
    b.target.years[-1] = replace(year)
    assert b.target.latest.roe is None
    assert b.target.latest.roe_evidence["reason"] == "legacy_sec_scope_unverified"
    b = replace(b)
    assert not _bundle_json(b)["valuations"]
    assert '旧SEC快照' in render_report(b)
