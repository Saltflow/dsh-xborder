"""Borrowing completeness, refusal and shared report/panel receipts."""
import json
from copy import deepcopy
from dataclasses import replace

import pytest
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.providers.debt import GENERAL, TEMPLATES, long_debt, wide_debt
from xborder.providers.hk_statements import Statement
from xborder.report import render_report
from xborder.valuation import evaluate, price_for_hurdle
from xborder.workbench import calculate, make_snapshot, prepare

from tests.test_workbench import bundle


def wide(kind="GBALANCE", value=10):
    return dict.fromkeys(TEMPLATES[kind], None) | dict(REPORT_DATE="2025-12-31",
        BOND_PAYABLE=value, TOTAL_LIABILITIES=value + 20, ACCOUNTS_PAYABLE=20,
        _balance_source=dict(stale=False, refresh_failed=False, url="fixture"))


def long(value=10):
    rows = [dict(STD_ITEM_CODE=c, ITEM_NAME=n, AMOUNT=v) for c, n, v in (
        ("004011010", "短期贷款", value), ("004011001", "应付帐款", 20),
        ("004011999", "流动负债合计", 30), ("004020999", "非流动负债合计", 0))]
    return Statement({}, dict(status="ok", complete=True, table="HK_BALANCE", period_end="2025-12-31"), rows)


@pytest.mark.parametrize("fault", ["absent", "null", "nan", "negative", "bool", "stale", "refresh_failed"])
def test_wide_partial_debt_never_sums_to_a_normal_result(fault):
    row = wide()
    if fault == "absent":
        del row["SHORT_LOAN"]
    elif fault in ("stale", "refresh_failed"):
        row["_balance_source"][fault] = True
    else:
        row["BOND_PAYABLE"] = dict(null=None, nan=float("nan"), negative=-1, bool=True)[fault]
    result = wide_debt(row, "RPT_F10_FINANCE_GBALANCE")
    assert result["status"] == "debt_unavailable" and result["value"] is None


def test_explicit_zero_requires_disjoint_liability_reconciliation():
    row = wide(value=0)
    e = wide_debt(row, "RPT_F10_FINANCE_GBALANCE")
    assert e["status"] == "debt_zero" and e["zero_proof"]
    row["TOTAL_LIABILITIES"] += 1
    assert wide_debt(row, "RPT_F10_FINANCE_GBALANCE")["value"] is None
    row = dict.fromkeys(GENERAL, None)
    assert wide_debt(row, "RPT_F10_FINANCE_GBALANCE")["value"] is None


@pytest.mark.parametrize("kind,excluded", [("BBALANCE", "ACCEPT_DEPOSIT"), ("IBALANCE", "INSURANCE_CONTRACT_LIAB")])
def test_financial_templates_exclude_customer_liabilities(kind, excluded):
    row = wide(kind)
    row.pop("ACCOUNTS_PAYABLE")
    row[excluded] = 20
    e = wide_debt(row, "RPT_F10_FINANCE_" + kind)
    assert e["value"] == 10 and e["status"] == "debt_known"
    assert excluded not in [x["code"] for x in e["items"]]


def test_wide_discloses_ambiguous_payables_and_reconciles_derivatives_without_adding_debt():
    row = wide() | dict(NOTE_PAYABLE=3, LONG_PAYABLE=4, DERIVE_FINLIAB=2, TOTAL_LIABILITIES=39)
    e = wide_debt(row, "RPT_F10_FINANCE_GBALANCE")
    assert e["status"] == "debt_known" and e["value"] == 10
    assert e["reconciliation"]["complete"] is True
    assert {x["code"] for x in e["excluded"]} == {"NOTE_PAYABLE", "LONG_PAYABLE"}
    assert "DERIVE_FINLIAB" not in {x["code"] for x in e["items"]}
    row.update(BOND_PAYABLE=0, TOTAL_LIABILITIES=29)
    assert wide_debt(row, "RPT_F10_FINANCE_GBALANCE")["status"] == "debt_unavailable"


@pytest.mark.parametrize("fault", ["delete", "null", "truncated", "conflict", "duplicate"])
def test_long_missing_and_invalid_items_are_not_zero(fault):
    statement = long()
    if fault == "delete":
        statement.rows.pop(0)
    elif fault == "null":
        statement.rows[0]["AMOUNT"] = None
    elif fault == "truncated":
        statement.evidence["complete"] = False
    elif fault == "conflict":
        statement.rows[0]["ITEM_NAME"] = "客户存款"
    else:
        statement.rows.append({**statement.rows[0], "AMOUNT": 11})
    e = long_debt(statement)
    assert e["value"] is None and e["status"] == "debt_unavailable"


def test_long_known_deduplicates_identical_rows():
    statement = long()
    statement.rows.append(deepcopy(statement.rows[0]))
    e = long_debt(statement)
    assert e["value"] == 10 and e["items"] == [dict(code="004011010", name="短期贷款", amount=10)]


def debt_bundle(missing=False, kind="statement", excluded=False):
    b = bundle(kind, "energy" if kind == "coal" else "consumer")
    if kind == "coal":
        b.industry["tier2"]["coal_reserve_inputs"]["basis"] = "fcff_total"
    statement = long(None if missing else 10)
    if excluded:
        statement.rows[1]["ITEM_NAME"] = "应付票据"
    evidence = long_debt(statement)
    b.target.latest.debt = evidence["value"]
    b.target.latest.sources["debt_evidence"] = json.dumps(evidence, ensure_ascii=False)
    b.driver_model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    b.valuations = evaluate(b.target, b.assumptions, Settings(), b.driver_model)
    return replace(b)


@pytest.mark.parametrize("name", ["应付票据", "应付票据(非流动)", "长期应付款"])
def test_ambiguous_payables_excluded_without_invalidating_known_debt(name):
    statement = long()
    statement.rows[1]["ITEM_NAME"] = name
    e = long_debt(statement)
    assert e["status"] == "debt_known" and e["value"] == 10
    assert not e["unresolved"]
    assert e["excluded"] == [dict(code="004011001", name=name, amount=20,
        reason="名称/代码未确认有息融资属性；不计入已明确融资科目合计，未认定为零")]
    # Exclusion alone cannot prove zero, with or without an explicit zero loan.
    statement.rows[0]["AMOUNT"] = 0
    statement.rows[2]["AMOUNT"] = 20
    assert long_debt(statement)["status"] == "debt_unavailable"
    statement.rows.pop(0)
    assert long_debt(statement)["status"] == "debt_unavailable"


@pytest.mark.parametrize("kind", ["statement", "coal"])
def test_excluded_payables_are_disclosed_in_json_report_replay_without_price_substitution(kind):
    normal, actual = debt_bundle(kind=kind), debt_bundle(kind=kind, excluded=True)
    p = _bundle_json(actual)
    c = next(c for c in p["caveats"] if c["code"] == "D01")
    assert p["debt_status"] == "known" and p["debt_used_by_model"] is (kind == "coal")
    assert "排除科目：应付票据[004011001]=20" in c["user_text"]
    assert "未认定为零" in c["user_text"] and "低估债务" in c["user_text"]
    assert c["original_input"]["excluded"] and c["replacement_input"] is None
    assert c["source"] and c["as_of"] == "2025-12-31" and c["action"] == "disclose_debt"
    assert c["user_text"] in render_report(actual)
    replay = calculate(prepare(actual)["recipe"])
    assert next(c for c in _bundle_json(replay)["caveats"] if c["code"] == "D01") == c
    for scenario in actual.valuations:
        assert actual.valuations[scenario].buy_price_quote == normal.valuations[scenario].buy_price_quote
        assert replay.valuations[scenario].buy_price_quote == actual.valuations[scenario].buy_price_quote


def test_explicit_invalid_debt_still_blocks_dependent_model_even_with_excluded_payables():
    b = debt_bundle(True, "coal", excluded=True)
    assert not b.valuations
    c = next(c for c in _bundle_json(b)["caveats"] if c["code"] == "D01")
    assert c["debt_status"] == "unavailable" and c["action"] == "pause_valuation"
    assert c["original_input"]["unresolved"] and c["original_input"]["excluded"]


def test_long_confirmed_zero_and_no_account_unknown_are_distinct():
    statement = long(0)
    statement.rows[2]["AMOUNT"] = 20
    assert long_debt(statement)["status"] == "debt_zero"
    statement.rows.pop(0)
    assert long_debt(statement)["status"] == "debt_unavailable"
    statement.rows[0]["AMOUNT"] = statement.rows[1]["AMOUNT"] = 0
    statement.rows.append(dict(STD_ITEM_CODE="004025999", ITEM_NAME="总负债", AMOUNT=0))
    assert long_debt(statement)["status"] == "debt_zero"


def test_hk_balance_source_failure_becomes_explicit_missing_evidence():
    from datetime import date

    from xborder.cache import DataUnavailable
    from xborder.providers.eastmoney import EastmoneyProvider
    p = EastmoneyProvider(None)
    def failed(*args):
        raise DataUnavailable("refresh_failed: source unavailable")
    p._hk_statement = failed
    e = long_debt(p._hk_balance("00700", date(2025, 12, 31)))
    assert e["value"] is None and "refresh_failed" in e["reason"]


def test_legacy_eastmoney_missing_debt_does_not_block_fcfe():
    b = bundle()
    b.target.latest.debt = None
    b.target.source_notes["provider"] = "eastmoney_hk"
    b = replace(b)
    assert b.valuations
    assert next(c for c in b.caveats if c["code"] == "D01")["replacement_input"] is None


def test_newer_missing_interim_debt_does_not_reuse_older_anchor():
    from xborder.nuclear import balance_anchor
    b = bundle()
    b.target.interim_balances = [dict(period_end="2026-03-31", filed="2026-04-30", debt=10),
        dict(period_end="2026-06-30", filed="2026-08-30", debt=None)]
    with pytest.raises(ValueError, match="未退回旧期债务"):
        balance_anchor(b.target)


@pytest.mark.parametrize("kind,sector,used", [("statement", "consumer", False), ("coal", "energy", True), ("nuclear", "energy", True), ("oil_gas", "energy", True)])
def test_missing_debt_only_blocks_dependent_models_in_exports_and_replay(kind, sector, used):
    b = bundle(kind, sector)
    if kind == "coal":
        b = debt_bundle(False, "coal")
    request = prepare(b)["recipe"]
    b.target.latest.sources["debt_evidence"] = json.dumps(long_debt(long(None)), ensure_ascii=False)
    b.target.latest.debt = None
    b.driver_model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    b.valuations = evaluate(b.target, b.assumptions, Settings(), b.driver_model)
    b = replace(b)
    p = _bundle_json(b)
    c = next(c for c in p["caveats"] if c["code"] == "D01")
    assert bool(p["valuations"]) is not used
    assert (p["central"] is None) is used
    assert p["debt_status"] == "unavailable" and p["debt_used_by_model"] is used
    assert c["status"] == "debt_unavailable" and c["replacement_input"] is None
    assert ("已暂停估价" in c["user_text"]) is used
    assert c["user_text"] in render_report(b)
    assert c["debt_used_by_model"] is used
    assert ("每股估值" in c["affected"]) is used
    assert next(x for x in p["target"]["caveats"] if x["code"] == "D01") == c
    assert b.target.latest.to_dict()["net_debt"] is None
    request["snapshot"] = make_snapshot(b)
    replay = calculate(request)
    assert bool(replay.valuations) is not used
    assert next(c for c in _bundle_json(replay)["caveats"] if c["code"] == "D01") == c


def test_fcfe_price_unchanged_with_unknown_debt_and_old_pause_caveat():
    normal, missing = debt_bundle(), debt_bundle(True)
    missing.assumptions.diagnostics.setdefault("caveats", []).append(
        dict(code="D01", action="pause_valuation", user_text="old blanket refusal"))
    values = evaluate(missing.target, missing.assumptions, Settings(), missing.driver_model)
    for key in normal.valuations:
        assert values[key].buy_price_quote == normal.valuations[key].buy_price_quote
        assert values[key].projection.net_debt is None
    assert _bundle_json(missing)["debt_used_by_model"] is False


def test_selected_basis_and_nuclear_financing_determine_dependency():
    from xborder.models import Projection
    from xborder.providers.debt import debt_used_by_model
    for profile in ("statement", "unit_sales", "coal"):
        for basis, used in (("fcfe", False), ("dps", False), ("fcff", True)):
            p = Projection(scenario="base", label="test", years=[], assumptions={}, cash_flow_basis=basis)
            assert debt_used_by_model(dict(profile=profile, projections={"base": p})) is used
    p.terminal_mode, p.cash_flow_basis = "nuclear_lifecycle", "fcfe"
    assert debt_used_by_model(dict(projections={"base": p})) is True


def test_statement_interim_anchor_does_not_require_debt():
    from datetime import date

    from xborder.providers.eastmoney import _interim_balances
    b = bundle()
    row = dict(REPORT_DATE="2026-06-30", NOTICE_DATE="2026-08-01", MONETARYFUNDS=3,
               TOTAL_PARENT_EQUITY=65, TOTAL_EQUITY=70)
    b.target.interim_balances = json.loads(_interim_balances({"row": row}, date(2025, 12, 31),
        {"2026-06-30": dict(BPS=6.5, TOTAL_SHARE=10)}))
    assert b.target.interim_balances[0]["debt"] is None
    model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    assert model["status"] == "ok", model
    b.target.interim_balances[0]["equity"] = None
    model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    assert model["status"] == "unavailable" and "现金或权益不可得" in model["reason"]


def test_explicit_fcfe_selection_clears_previous_debt_refusal():
    stopped = debt_bundle(True, "coal")
    request = prepare(bundle())["recipe"]  # Explicitly select statement, never auto-switch.
    request["snapshot"] = make_snapshot(stopped)
    replay = calculate(request)
    p = _bundle_json(replay)
    assert p["valuations"] and p["debt_used_by_model"] is False
    assert not replay.model_failure
    assert next(c for c in p["caveats"] if c["code"] == "D01")["action"] == "disclose_debt"


def test_bank_dividend_model_discloses_missing_debt_without_assuming_zero():
    b = bundle("bank", "financial", True)
    b.target.latest.debt = None
    b.target.latest.sources["debt_evidence"] = json.dumps(long_debt(long(None)))
    model = build_driver_model(b.target, b.industry, b.assumptions, 7)
    assert model["status"] == "ok"
    assert all(p.net_debt is None and p.cash_flow_basis == "dps" for p in model["projections"].values())
    c = next(c for c in replace(b).caveats if c["code"] == "D01")
    assert c["action"] == "disclose_debt" and "不可得" in c["user_text"]


def test_fcff_null_refuses_and_signed_net_cash_affects_value_once():
    p = bundle("coal", "energy").valuations["base"].projection
    p.cash_flow_basis = "fcff"
    for year in p.years:
        year.fcf = 10
    p.net_debt = None
    assert price_for_hurdle(p, .07) is None
    p.net_debt = 0
    baseline = price_for_hurdle(p, .07)
    p.net_debt = -20
    assert price_for_hurdle(p, .07) - baseline == pytest.approx(20 / p.years[-1].shares)
