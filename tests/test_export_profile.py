"""P4a. Use XBORDER_ACCEPT_00883=1 only with a populated real cache for the CLI comparison."""

import json
import os
from copy import deepcopy
from datetime import date
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from xborder import autoprovider, cli, drivers, export_contract, pipeline
from xborder.export import ExportError, export, project_envelope
from xborder.fx import cny_per_unit
from xborder.identity import known_company
from xborder.industry import _curated_panel
from xborder.workbench import digest

from tests.test_driver_models import history
from tests.test_export_api import assert_failure, forbid_acquisition, request_for

PROFILE = {
    "schema": "xborder.profile/1", "symbol": "00883", "product": "stock",
    "model_profile": "oil_gas", "tail_policy": "model_default",
    "overrides": [dict(field="realized_oil_price_usd_bbl", mode="absolute", value=50,
                       unit="USD/bbl", scenarios=["low", "base", "high"],
                       period="explicit_forecast", source="user_explicit")],
}


@pytest.fixture
def controlled_oil(monkeypatch):
    company = known_company("00883")
    h = history(company)
    h.current_price_date = date(2026, 12, 11)
    h.fx_current = cny_per_unit()["HKD"]
    h.current_price_fin = h.current_price * h.fx_current
    h.current_shares = _curated_panel(company, "oil_gas")["oil_disclosures"]["shares"]
    for year in h.years:
        year.shares = h.current_shares
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *_: (company, []))
    monkeypatch.setattr(pipeline.ResearchRepository, "load_bundle", lambda *_: (deepcopy(h), [], []))
    monkeypatch.setattr(pipeline.ResearchRepository, "dual_listing_snapshot", lambda *_: None)


def test_capabilities(monkeypatch, capsys):
    forbid_acquisition(monkeypatch)
    assert cli.main(["export-capabilities"]) == 0
    caps = json.loads(capsys.readouterr().out)
    for key, schema in caps["schemas"].items():
        filename = key.replace(".", "_").replace("/", "_v") + ".schema.json"
        assert read(Path(__file__).resolve().parents[1] / "docs", filename) == schema
        assert schema == export_contract.export_validator(key).schema
        assert digest(schema) == caps["schema_sha256"][key]
    assert caps["product"] == "stock" and caps["model_profile"] == "oil_gas"
    export_contract.export_validator(caps["profile_schema"]).validate(PROFILE)
    assert digest(PROFILE) == "bd7b66dc8bbde8468949cd802625c85540522c88152998224c6d28c0cdb82d2c"
    other = deepcopy(PROFILE)
    other["overrides"][0]["value"] = 50.0
    assert digest(other) == digest(PROFILE)


@pytest.mark.parametrize("key,value,code", [
    ("product", "etf", "profile_unsupported"), ("product", "reit", "profile_unsupported"),
    ("model_profile", "coal", "profile_unsupported"), ("schema", "xborder.profile/2", "profile_unsupported"),
    ("symbol", "600938", "invalid_profile"), ("extra", {}, "invalid_profile"),
    ("tail_policy", "perpetual", "invalid_profile"), ("overrides", [], "invalid_profile"),
    ("overrides", PROFILE["overrides"] * 2, "invalid_profile"),
    (".field", "price_factor", "driver_unsupported"), (".unit", "CNY/bbl", "unit_mismatch"),
    (".mode", "relative", "invalid_profile"), (".period", "tail", "invalid_profile"),
    (".source", "estimated", "invalid_profile"), (".extra", 1, "invalid_profile"),
    (".scenarios", ["base"], "invalid_profile"), (".scenarios", ["low", "low", "high"], "invalid_profile"),
    *[(".value", x, "invalid_profile") for x in (float("nan"), float("inf"), True, -1, None, "50", 10**400)],
])
def test_reject_before_acquisition(monkeypatch, tmp_path, key, value, code):
    forbid_acquisition(monkeypatch)
    profile = deepcopy(PROFILE)
    obj = profile["overrides"][0] if key.startswith(".") else profile
    obj[key.lstrip(".")] = value
    result = export(request_for(tmp_path / "new", "00883", profile=profile))
    assert_failure(result, code, "unsupported" if code.endswith("unsupported") else "error")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("replacement", ['"value": 40, "value": 50', '"value": 1e-999', '"value": 1e400'])
def test_invalid_number_or_duplicate_key(monkeypatch, tmp_path, capsys, replacement):
    forbid_acquisition(monkeypatch)
    path = tmp_path / "p.json"
    path.write_text(json.dumps(PROFILE).replace('"value": 50', replacement))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["export", "00883", "--profile", str(path), "--json", "n/envelope.json", "--out", "n/report.md"]) == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "invalid_profile"


def read(root, name):
    return json.loads((root / name).read_bytes())


def test_00883_roundtrip(tmp_path, monkeypatch, capsys, request):
    if os.getenv("XBORDER_ACCEPT_00883") != "1":
        request.getfixturevalue("controlled_oil")
    monkeypatch.chdir(tmp_path)
    Path("p.json").write_text(json.dumps(PROFILE))

    def run(name, *args):
        assert cli.main(["export", "00883", "--offline", *args, "--json", name + "/envelope.json",
                         "--out", name + "/report.md"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["published"] and result["status"] == "ok" and result["symbol"] == "0883.HK"
        root = Path(name)
        env = read(root, "envelope.json")
        export_contract.export_validator(env["schema"]).validate(env)
        for item in env["artifacts"].values():
            assert sha256((root / item["path"]).read_bytes()).hexdigest() == item["sha256"]
        return result, env, read(root, "bundle.json")

    before, v1, default = run("before")
    result, v2, fixed = run("fixed", "--profile", "p.json")
    _, _, restored = run("after")
    assert default["valuations"] == restored["valuations"]
    assert default["target"] == fixed["target"] and default["industry"] == fixed["industry"]
    assert sorted(s["sha256"] for s in v1["sources"]) == sorted(s["sha256"] for s in v2["sources"])
    assert v1["schema"] == "xborder.export/1" and "profile_hash" not in before
    assert v2["schema"] == "xborder.export/2" and v2.keys() - v1.keys() == {"profile_audit"}
    assert not export_contract.export_validator().is_valid(v2)
    audit = v2["profile_audit"]
    assert audit == fixed["profile_audit"] and audit["requested"] == PROFILE
    assert audit["profile_hash"] == digest(PROFILE) == result["profile_hash"]
    assert audit["model_version"] == v2["stock"]["model_version"]
    report = Path("fixed/report.md").read_text(encoding="utf8")
    assert digest(PROFILE) in report and "残余储量期" in report and "继承末年油价影响" in report
    assert report.count("首期原油卖 50.0") == 3
    rows = audit["effective_overrides"]
    assert len(rows) == 21
    for s in ("low", "base", "high"):
        assert v1["stock"]["scenarios"][s]["buy_price_quote"] > v2["stock"]["scenarios"][s]["buy_price_quote"]
        assert fixed["workbench"]["traces"][s]["terminal_pv"] != default["workbench"]["traces"][s]["terminal_pv"]
        old = default["driver_model"]["projections"][s]["bridge"]["operating_path"]
        new = fixed["driver_model"]["projections"][s]["bridge"]["operating_path"]
        effective = [r for r in rows if r["scenario"] == s]
        assert len(effective) == len(new) == len(old) == 7
        for i, (record, a, b) in enumerate(zip(effective, old, new)):
            assert record["effective_value"] == b["price"] == record["requested_value"] == 50
            assert record["original_value"] == a["price"] != b["price"]
            assert record["conversion_factor"] == 50 / record["anchor_value"]
            assert record["anchor_source"].startswith("https://") and record["raw_ref"].endswith(f"/{i}")
            assert (record["period_start"], record["period_end"]) == (b["period_start"], b["period_end"])
            assert b["fcf"] == fixed["valuations"][s]["years"][i]["fcf"] != a["fcf"]
            for field in ("production", "gas_price", "cost", "reserve_additions"):
                assert a[field] == b[field]
    Path("recipe.json").write_text(json.dumps(fixed["workbench"]["recipe"]))
    assert cli.main(["recalculate", "--input", "recipe.json", "--json", "offline.json", "--out", "offline.md"]) == 0
    replay = read(tmp_path, "offline.json")
    assert "profile_audit" not in replay and "schema" not in replay and "artifacts" not in replay
    assert replay["workbench"]["prices"] == fixed["workbench"]["prices"]


@pytest.mark.parametrize("fault", ["ignore", "partial", "anchor", "unit", "model"])
def test_missing_evidence_stops_publication(controlled_oil, monkeypatch, tmp_path, fault):
    if fault in ("ignore", "partial"):
        original = drivers._apply_overrides

        def drop(scenarios, overrides):
            if fault == "partial" and overrides:
                return original(scenarios, {"base.price_factor": overrides["price_factor"]})
            return scenarios, []

        monkeypatch.setattr(drivers, "_apply_overrides", drop)
    else:
        panel = dict(profile="oil_gas", tier2=deepcopy(_curated_panel(known_company("00883"), "oil_gas")))
        metric = next(m for m in panel["tier2"]["metrics"] if m["key"] == export_contract.FIELD)
        if fault == "model":
            panel["profile"] = "coal"
        elif fault == "unit":
            metric["unit"] = "CNY/bbl"
        else:
            metric["points"][-1]["value"] = None
        monkeypatch.setattr(pipeline, "build_industry_panel", Mock(return_value=panel))
    result = export(request_for(tmp_path / "new", "00883", offline=True, profile=PROFILE))
    assert result.receipt["error_code"] == ("profile_unsupported" if fault == "model" else "override_not_applied")
    assert not (tmp_path / "new").exists()


@pytest.mark.parametrize("product", ["etf", "reit"])
def test_resolved_product_checked(monkeypatch, tmp_path, product):
    symbol = "510880.SS" if product == "etf" else "508091.SS"
    company = SimpleNamespace(key=symbol, market="A", exchange="SSE", is_reit=product == "reit",
                              is_etf=product == "etf")
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *_: (company, []))
    result = export(request_for(tmp_path / "new", symbol, profile={**PROFILE, "symbol": symbol}))
    assert_failure(result, "profile_unsupported", "unsupported")
    assert result.receipt["product"] == product


def test_applied_but_unvalued(controlled_oil, tmp_path, monkeypatch):
    from xborder import usability

    def refuse(target, assumptions, settings, driver, **kw):
        driver["valuation_error"] = "测试拒估原因"
        return {}

    monkeypatch.setattr(pipeline, "evaluate", refuse)
    monkeypatch.setattr(usability, "build_fallback", lambda *_: pytest.fail("formal profile reached proxy"))
    folder = tmp_path / "new"
    result = export(request_for(folder, "00883", offline=True, profile=PROFILE))
    assert result.exit_code == 0 and result.receipt["status"] == "unvalued"
    envelope = read(folder, "envelope.json")
    assert not envelope["stock"]["scenarios"] and len(envelope["profile_audit"]["effective_overrides"]) == 21
    assert "测试拒估原因" in envelope["stock"]["model_failure"][0]
    assert "测试拒估原因" in (folder / "report.md").read_text(encoding="utf8")


def test_audit_tampering(controlled_oil, tmp_path):
    folder = tmp_path / "new"
    assert export(request_for(folder, "00883", offline=True, profile=PROFILE)).exit_code == 0
    report = (folder / "report.md").read_bytes()
    for fault in ("hash", "anchor", "period", "price", "cash", "report"):
        raw = read(folder, "bundle.json")
        audit = raw["profile_audit"]
        if fault == "hash":
            audit["profile_hash"] = "0" * 64
        elif fault == "anchor":
            audit["effective_overrides"][0]["anchor_value"] = 50
        elif fault == "cash":
            raw["valuations"]["high"]["years"][2]["fcf"] = 0
        elif fault == "period":
            audit["effective_overrides"].pop()
        elif fault == "price":
            raw["driver_model"]["projections"]["base"]["bridge"]["operating_path"][3]["price"] = 51
        with pytest.raises(ExportError, match="配方|储量|现金流"):
            project_envelope(raw, markdown=b"old" if fault == "report" else report,
                             raw_bytes=json.dumps(raw).encode(), markdown_path="report.md",
                             raw_path="bundle.json", producer_version=raw["engine_version"])
