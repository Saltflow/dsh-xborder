"""Snapshot compatibility and parameter flow, using offline synthetic inputs."""
from copy import deepcopy
from pathlib import Path

import pytest

from tests.test_workbench import bundle, recipe
from tests.test_reit_report import fixture
from xborder.workbench import calculate, digest
from xborder.model_specs import version
from xborder.model_versions import fingerprint
from xborder.reit_workbench import build, calculate as reit_calculate, load
from xborder.reit_report import render_reit_report


@pytest.mark.parametrize("legacy", ["45b9a324ababb463", "1ffcefe9d9dc6ead"])
def test_legacy_stock_recomputes_current_formulas_without_rewriting_input(legacy):
    request = recipe(bundle())
    baseline = calculate(request)
    request["model_version"] = legacy
    before = deepcopy(request)
    result = calculate(request)
    assert result.workbench["prices"] == baseline.workbench["prices"]
    assert result.workbench["traces"] == baseline.workbench["traces"]
    assert result.workbench["recipe"]["model_version"] == version()
    note = result.workbench["version_compatibility"]
    assert (note["status"], note["original_version"], note["current_version"]) == (
        "legacy_recomputed", legacy, version())
    assert request == before


@pytest.mark.parametrize("corruption", ["tampered", "unsupported"])
def test_legacy_stock_does_not_bypass_snapshot_validation(corruption):
    request = recipe(bundle())
    request["model_version"] = "45b9a324ababb463"
    request["snapshot"]["data"]["bundle"]["type"] = "UnsupportedBundle"
    if corruption == "unsupported":
        request["snapshot"]["id"] = digest(request["snapshot"]["data"])
    with pytest.raises(ValueError, match="快照|类型"):
        calculate(request)


def test_versions_hash_only_model_dependencies(monkeypatch):
    # A virtual file tree lets this test add/change files without touching source.
    from xborder.model_versions import STOCK_MODULES, REIT_MODULES
    files = {f"xborder/{name}.py": name.encode() for name in set(STOCK_MODULES + REIT_MODULES)}
    files["data/valuation_fx.yaml"] = b"fx"
    files["data/manual/split_basis.csv"] = b"splits"
    files["data/manual/sales_interim.csv"] = b"interims"
    files["xborder/drivers.py"] += b"\n"
    monkeypatch.setattr(Path, "read_bytes", lambda p: files[p.as_posix()])
    stock, reit = fingerprint("stock", "."), fingerprint("reit", ".")
    files["xborder/drivers.py"] = b"drivers\r\n"
    assert fingerprint("stock", ".") == stock
    files["xborder/reit_new.py"] = b"new unrelated calculator"
    files["xborder/reit_math.py"] += b"formula change"
    assert fingerprint("stock", ".") == stock
    assert fingerprint("reit", ".") != reit
    for name in ("valuation", "paths", "sales", "drivers", "model_specs", "funding", "insurance_parts", "providers/debt", "share_bridge", "payout_bridge"):
        previous = fingerprint("stock", ".")
        files[f"xborder/{name}.py"] += b"changed"
        assert fingerprint("stock", ".") != previous
    previous = fingerprint("stock", ".")
    files["data/manual/split_basis.csv"] += b"changed"
    assert fingerprint("stock", ".") != previous


def test_reit_custom_hurdles_replay_and_independent_present_values():
    from datetime import date
    baseline = build(*fixture())
    custom = build(*fixture(), {"sell_hurdle": .06, "buy_hurdle": .08, "sensitivity_hurdle": .10})
    assert custom["hurdles"] == {"sell": .06, "buy": .08, "sensitivity": .1, "grid": [.06, .08, .1]}
    assert custom["comparison_hurdle"] == .08
    assert reit_calculate(custom["workbench"]["recipe"]) == custom
    assert custom["workbench"]["recipe"]["model_version"].startswith("reit-workbench-")
    for key in ("lifecycle", "five_year"):
        path = custom[key]
        assert path["irr"] == baseline[key]["irr"]
        assert set(path["hurdle_prices"]) == {"0.06", "0.08", "0.1"}
        assert path["hurdle_prices"]["0.08"]["price"] != baseline[key]["hurdle_prices"]["0.07"]["price"]
        for rate in custom["hurdles"]["grid"]:
            pv = sum(row["amount"] / (1 + rate) ** ((date.fromisoformat(row["date"]) -
                     date.fromisoformat(custom["as_of"])).days / 365) for row in path["cash_inflows"])
            assert path["hurdle_prices"][str(rate)]["price"] == pytest.approx(pv)
    for scenario in custom["residual_sensitivity"]["scenarios"].values():
        if scenario.get("lifecycle", {}).get("hurdle_prices"):
            assert set(scenario["lifecycle"]["hurdle_prices"]) == {"0.06", "0.08", "0.1"}
    report = render_reit_report(custom)
    assert "6% / 8% / 10%" in report and "指定门槛" in report
    assert "8% 对应价" in report and "7% 对应价" not in report
    assert "默认对照，非个人要求" in render_reit_report(baseline)


@pytest.mark.parametrize("command", ["report", "reit"])
def test_cli_explicit_hurdles_reach_reit_engine(monkeypatch, command):
    from xborder.cli import build_parser
    from xborder.providers.reit import ReitProvider
    import xborder.reit_evidence as evidence_module
    data, evidence = fixture()
    monkeypatch.setattr(ReitProvider, "load", lambda *a, **k: data)
    monkeypatch.setattr(evidence_module, "valuation_evidence", lambda *a: evidence)
    args = build_parser().parse_args([command, "508030", "--buy-hurdle", ".08",
                                     "--sell-hurdle", ".06", "--sensitivity-hurdle", ".1"])
    result = load(args, company=object())
    assert result["hurdles"]["grid"] == [.06, .08, .1]
    assert result["hurdle_note"] == "本次使用指定门槛"
    explicit_default = build_parser().parse_args([command, "508030", "--buy-hurdle", ".07"])
    assert load(explicit_default, company=object())["hurdle_note"] == "本次使用指定门槛"


@pytest.mark.parametrize("rate", [0, -0.1, 1, float("inf"), float("nan")])
def test_invalid_reit_hurdles_are_rejected(rate):
    with pytest.raises(ValueError):
        build(*fixture(), {"buy_hurdle": rate})
