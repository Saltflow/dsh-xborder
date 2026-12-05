"""Industry statements: dated mappings, explicit refusal and export consistency."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from xborder.cache import Cache, DataUnavailable
from xborder.caveats import input_caveats
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.providers.eastmoney import (
    A_BALANCE, A_BANK_BALANCE, A_INSURANCE_BALANCE, A_MAIN,
    EastmoneyProvider, EmptyStatement, _interim_balances,
)
from xborder.report import render_report
from xborder.valuation import derive_assumptions, evaluate
from xborder.workbench import calculate, make_snapshot, prepare
from tests.test_workbench import bundle


def provider_case(tmp_path, monkeypatch, profile="bank", mode="ok"):
    provider = EastmoneyProvider(Cache(tmp_path))
    company = replace(bundle().target.company, key="999999.SS", eastmoney="999999.SH",
        sector="financial" if profile in ("bank", "insurance") else "consumer",
        identity_metadata={"classification": {"profile": profile, "basis": "test industry metadata"}})
    template = {"bank": A_BANK_BALANCE, "insurance": A_INSURANCE_BALANCE}.get(profile, A_BALANCE)
    # Field names and annual bank values verified against live BBALANCE on 2026-12-01.
    row = dict(REPORT_DATE="2025-12-31", NOTICE_DATE="2026-03-28", UPDATE_DATE="2026-03-28",
        TOTAL_PARENT_EQUITY=1272875000000, TOTAL_EQUITY=1280899000000,
        MINORITY_EQUITY=8024000000, SHARE_CAPITAL=25220000000,
        CASH_DEPOSIT_PBC=575015000000, MONETARYFUNDS=123,
        _balance_source=dict(url="https://datacenter.eastmoney.com/securities/api/data/v1/get",
            retrieved_at="2026-12-01", sha256="fixture", stale=False, refresh_failed=False))
    if mode == "missing_field":
        row["TOTAL_PARENT_EQUITY"] = None
    elif mode == "conflict":
        row["TOTAL_EQUITY"] = 1
    elif mode in ("stale", "refresh_failed"):
        row["_balance_source"][mode] = True
    elif mode == "missing_period":
        row["REPORT_DATE"] = "2024-12-31"
    calls = []
    def read(report, code):
        calls.append(report)
        if report == A_MAIN:
            return [dict(REPORT_DATE="2025-12-31", TOTALOPERATEREVE=100, PARENTNETPROFIT=10,
                         EPSJB=1, BPS=50, TOTAL_SHARE=25220000000)]
        if report == template:
            if mode == "empty":
                raise EmptyStatement("returned no rows")
            if mode == "source_failed":
                raise DataUnavailable("HTTP failure")
            return [row]
        return []
    monkeypatch.setattr(provider, "_a_report", read)
    monkeypatch.setattr(provider, "_a_dividends", lambda code: {})
    years, notes = provider.fetch_a(company)
    h = bundle().target
    h.company, h.years, h.source_notes = company, years, notes
    return h, calls, template


@pytest.mark.parametrize("profile", ["bank", "insurance", "generic"])
def test_industry_selects_template_and_preserves_each_field(tmp_path, monkeypatch, profile):
    h, calls, template = provider_case(tmp_path, monkeypatch, profile)
    assert [r for r in calls if r.endswith("BALANCE")] == [template]
    evidence = json.loads(h.latest.sources["balance_sheet"])
    assert evidence["status"] == "ok"
    assert h.latest.equity == 1272875000000 and h.latest.total_equity == 1280899000000
    assert evidence["values"]["minority_equity"] == 8024000000
    assert evidence["values"]["share_capital"] == 25220000000
    assert h.latest.cash == (575015000000 if profile == "bank" else 123)
    assert h.latest.shares != evidence["values"]["share_capital"]
    for key, column in evidence["fields"].items():
        assert column in h.latest.sources[key] and template in h.latest.sources[key]
        assert "2025-12-31" in h.latest.sources[key] and "2026-03-28" in h.latest.sources[key]
    assert not any(c["code"] == "A07" for c in input_caveats(h))
    if profile == "bank":
        assert any("非自由可分配现金" in flag for flag in h.latest.flags)


@pytest.mark.parametrize("mode", ["empty", "source_failed", "missing_period", "missing_field", "conflict", "stale", "refresh_failed"])
def test_failure_receipt_refuses_prices_reports_and_replay(tmp_path, monkeypatch, mode):
    h, calls, template = provider_case(tmp_path, monkeypatch, mode=mode)
    c = next(c for c in input_caveats(h) if c["code"] == "A07")
    assert c["status"] == mode and c["replacement_input"] is None
    assert "该行业资产负债表接口不可用" in c["user_text"]
    assert c["source"] and c["as_of"] and c["reason"]
    assert A_BALANCE not in calls and A_INSURANCE_BALANCE not in calls
    if mode in ("empty", "source_failed", "missing_period", "missing_field"):
        assert h.latest.equity is None
    old = bundle()
    request = prepare(old)["recipe"]
    old.target = h
    old.assumptions = derive_assumptions(h, Settings())
    assert evaluate(h, old.assumptions, Settings(), old.driver_model) == {}
    b = replace(old)
    p = _bundle_json(b)
    assert not p["valuations"] and p["central"] is None
    assert c["user_text"] in render_report(b)
    assert next(x for x in p["caveats"] if x["code"] == "A07") == c
    request["snapshot"] = make_snapshot(b)
    replay = calculate(request)
    assert not replay.valuations and replay.valuation_basis == "unavailable"


def test_real_request_empty_template_is_distinct_from_transport_failure(tmp_path, monkeypatch):
    p = EastmoneyProvider(Cache(tmp_path))
    monkeypatch.setattr(p.cache, "get_json", lambda *a, **k: SimpleNamespace(payload={"result": {"data": []}}))
    with pytest.raises(EmptyStatement, match=A_BANK_BALANCE):
        p._a_report(A_BANK_BALANCE, "999999.SH")


def test_bank_interim_anchor_uses_same_cash_mapping_and_provenance():
    from datetime import date
    row = dict(REPORT_DATE="2026-09-30", NOTICE_DATE="2026-10-31", CASH_DEPOSIT_PBC=20,
               TOTAL_PARENT_EQUITY=100, TOTAL_EQUITY=110, BOND_PAYABLE=30)
    from xborder.providers.debt import TEMPLATES
    row = dict.fromkeys(TEMPLATES["BBALANCE"], None) | row | dict(TOTAL_LIABILITIES=30)
    result = json.loads(_interim_balances({"2026-09-30": row}, date(2025, 12, 31),
        {"2026-09-30": dict(BPS=10, TOTAL_SHARE=10)}, "CASH_DEPOSIT_PBC", A_BANK_BALANCE))
    assert result[0]["cash"] == 20 and result[0]["equity"] == 100
    assert result[0]["filed"] == "2026-10-31"
    assert A_BANK_BALANCE in result[0]["source"] and "CASH_DEPOSIT_PBC" in result[0]["source"]


@pytest.mark.parametrize("key,label", [("nim", "NIM"), ("credit", "信用成本")])
def test_missing_bank_kpi_has_specific_refusal(key, label):
    b = bundle("bank", "financial", True)
    b.industry["tier2"]["operating_inputs"][key] = []
    model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    assert model["status"] == "unavailable" and label in model["reason"]
    assert evaluate(b.target, b.assumptions, Settings(), model) == {}
