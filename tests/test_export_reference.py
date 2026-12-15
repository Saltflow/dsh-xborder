"""Reference exports use real report builders with deterministic offline inputs."""

import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator

from tests.test_export_api import controlled, request_for
from tests.test_reference_report import brk, reit  # noqa: F401
from xborder import __version__, autoprovider, cli, export_contract, export_publish
from xborder import reference_report as ref, reit_workbench, repository
from xborder.export import ExportError, export, h2_sections
from xborder.export_reference import SCHEMA, project_reference, reference_schema


def test_schema_matches_installed_contract():
    path = Path(__file__).parents[1] / "docs/xborder_reference_v1.schema.json"
    schema = json.loads(path.read_bytes())
    assert schema == reference_schema()
    Draft202012Validator.check_schema(schema)


@pytest.fixture
def offline(monkeypatch, request):
    dataset = request.getfixturevalue("brk")
    trust = request.getfixturevalue("reit")
    dataset["target"]["name"] = "Berkshire Hathaway Inc."
    repo = SimpleNamespace(load_company=lambda _: SimpleNamespace(to_dict=lambda: dataset["target"]),
                           cache=SimpleNamespace(manifest=lambda: dataset["cache_manifest"]))

    def resolve(symbol, settings):
        assert settings.offline
        stock = symbol in ("BRK.B", "BRK-B")
        return SimpleNamespace(key="BRK-B" if stock else "508091.SS", market="US" if stock else "A",
                               exchange="NYSE" if stock else "SSE", price_currency="USD" if stock else "CNY",
                               is_reit=not stock, is_etf=False, instrument_type="equity" if stock else "reit"), []

    monkeypatch.setattr(autoprovider, "resolve_target", resolve)
    monkeypatch.setattr(cli, "resolve_target", resolve)
    monkeypatch.setattr(repository, "ResearchRepository", lambda _: repo)
    monkeypatch.setattr(reit_workbench, "load", lambda *a: trust)
    monkeypatch.setattr(ref, "datetime", type("Clock", (ref.datetime,), {
        "now": classmethod(lambda cls, tz: cls(2026, 12, 13, tzinfo=tz))}))
    monkeypatch.setattr("socket.socket.connect", lambda *a: pytest.fail("network access"))
    monkeypatch.setattr(export_publish, "project_envelope", lambda *a, **kw: pytest.fail("legacy validation"))
    monkeypatch.setattr("xborder.export.project_envelope", export_publish.project_envelope)
    return dataset, trust


@pytest.mark.parametrize("symbol,canonical,product", [("BRK.B", "BRK-B", "stock"), ("508091", "508091", "reit")])
def test_end_to_end(offline, tmp_path, capsys, symbol, canonical, product):
    report, original = tmp_path / "original.md", tmp_path / "original.json"
    assert cli.main(["report", symbol, "--offline", "--json", str(original), "--out", str(report)]) == 0
    capsys.readouterr()
    output = tmp_path / "cli"
    args = ["export", symbol, "--offline", "--out", str(output / "report.md"),
            "--json", str(output / "envelope.json")]
    assert cli.main(args) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["status"] == "ok" and receipt["reference"] is receipt["published"] is True
    result = export(request_for(tmp_path / "api", symbol, offline=True))
    assert result.exit_code == 0 and result.receipt == receipt
    assert {p.name for p in output.iterdir()} == {"envelope.json", "report.md", "bundle.json"}
    for file in output.iterdir():
        assert file.read_bytes() == (tmp_path / "api" / file.name).read_bytes()
    body = (output / "envelope.json").read_bytes()
    env = json.loads(body)
    schema = SCHEMA if product == "stock" else "xborder.export/3"
    assert (env["schema"], env["product"], env["symbol"], env["producer_version"]) == (
        schema, product, canonical, __version__)
    Draft202012Validator(reference_schema() if schema == SCHEMA else export_contract.export_schema(schema)).validate(env)
    for version in ("xborder.export/1", "xborder.export/2"):
        assert not export_contract.export_validator(version).is_valid(env)
    forbidden = [b'"buy', b'"sell', b'"hurdles"'] if schema == SCHEMA else []
    for key in [b'"zone"', b'"target_price"', *forbidden]:
        assert key not in body
    raw = (output / "bundle.json").read_bytes()
    md = (output / "report.md").read_bytes()
    assert original.read_bytes() == raw and report.read_bytes().replace(b"\r\n", b"\n") == md
    assert b"\r" not in md and env["artifacts"]["markdown"]["sections"] == h2_sections(md)
    assert env["artifacts"]["raw"]["sha256"] == sha256(raw).hexdigest()
    assert env["artifacts"]["markdown"]["sha256"] == sha256(md).hexdigest()
    assert all(s["url"] in md.decode() for s in env["quality"]["sources"])
    assert all(v in md.decode() and v in receipt["warnings"] for v in env["quality"]["limitations"])
    for k, row in json.loads(raw)["scenarios"].items():
        assert env["scenarios"][k]["price"] == row["price"]
    assert cli.main(args) == 2 and json.loads(capsys.readouterr().out)["error_code"] == "invalid_path"
    assert (output / "envelope.json").read_bytes() == body
    if symbol == "BRK.B":
        alias = export(request_for(tmp_path / "alias", "BRK-B", offline=True))
        assert alias.receipt == receipt and (tmp_path / "alias/envelope.json").read_bytes() == body


def test_ordinary_stock_still_v1(tmp_path, monkeypatch):
    controlled(monkeypatch, "stock")
    result = export(request_for(tmp_path / "ordinary", "1088.HK", offline=True))
    assert result.exit_code == 0 and "reference" not in result.receipt
    assert json.loads((tmp_path / "ordinary/envelope.json").read_bytes())["schema"] == "xborder.export/1"


@pytest.mark.parametrize("field", ["quality", "limitations", "sources", "reference", "as_of", "rate", "price"])
def test_incomplete_original_rejected(tmp_path, offline, field):
    req = request_for(tmp_path / "good", "BRK.B", offline=True)
    assert export(req).exit_code == 0
    raw = json.loads(req.json_path.with_name("bundle.json").read_bytes())
    if field == "quality":
        del raw[field]
    elif field in ("rate", "price"):
        del raw["scenarios"]["low"][field]
    else:
        del raw["quality"][field]
    with pytest.raises(ExportError, match=".+"):
        project_reference(json.dumps(raw).encode(), req.out_path.read_bytes())


@pytest.mark.parametrize("bad", ["sections", "hash", "markdown", "raw", "price", "trade"])
def test_tampered_package_never_published(tmp_path, offline, bad):
    req = request_for(tmp_path / "original", "508091", offline=True)
    assert export(req).exit_code == 0
    env = json.loads(req.json_path.read_bytes())
    raw = req.json_path.with_name("bundle.json").read_bytes()
    md = req.out_path.read_bytes()
    artifact = env["artifacts"]["markdown"]
    if bad == "sections":
        artifact["sections"]["证据"] += 1
    elif bad == "hash":
        artifact["sha256"] = "0" * 64
    elif bad == "markdown":
        md += b"extra"
        artifact["sha256"] = sha256(md).hexdigest()
    elif bad == "raw":
        raw += b" "
    elif bad == "price":
        env["scenarios"]["high"]["price"] += 1
    else:
        env["zone"] = "buy"
    dest = tmp_path / "bad"
    with pytest.raises(ExportError) as error:
        export_publish.publish_package(env, raw=raw, markdown=md,
                                       json_path=dest / "envelope.json", out_path=dest / "report.md")
    assert error.value.error_code == "validation_error" and not dest.exists()


@pytest.mark.parametrize("phase,code", [("_write", "write_error"), ("_rename_exclusive", "publish_error")])
def test_atomic_failure(tmp_path, monkeypatch, offline, phase, code):
    monkeypatch.setattr(export_publish, phase, Mock(side_effect=OSError("injected")))
    result = export(request_for(tmp_path / "package", "BRK.B", offline=True))
    assert result.exit_code == 1 and not result.receipt["published"] and result.receipt["error_code"] == code
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("symbol", ["520550.SS", "588510.SS", "518660.SS", "G3B.SI"])
def test_reference_etfs(monkeypatch, tmp_path, symbol):
    from tests.test_etf_lookthrough import partial
    from tests.test_etf_reference import sample
    from xborder import pipeline

    bundle = (partial(monkeypatch, symbol) if symbol in ("520550.SS", "588510.SS")
              else sample(monkeypatch, symbol == "G3B.SI"))
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *a: (bundle.target.company, []))
    monkeypatch.setattr(pipeline, "build_bundle", lambda *a, **kw: bundle)
    req = request_for(tmp_path / "fund", symbol, offline=True)
    result = export(req)
    assert result.exit_code == 0 and result.receipt["reference"], result.receipt
    envelope = json.loads(req.json_path.read_bytes())
    assert envelope["symbol"] == symbol and envelope["product"] == "etf"
    assert envelope["schema"] == (SCHEMA if symbol == "518660.SS" else "xborder.export/3")
    assert (envelope["scenarios"]["base"]["rate"] is None) == (symbol == "518660.SS")
    assert all(s["source_date"] and s["url"] for s in envelope["quality"]["sources"])
    original = json.loads(req.json_path.with_name("bundle.json").read_bytes())
    if envelope["quality"]["selected_route"] == "partial_holdings":
        assert envelope["inputs"]["verified_weight"] == original["quality"]["verified_weight"]
        assert envelope["inputs"]["coverage"] == original["quality"]["coverage"]
    original["quality"]["sources"].pop(next(iter(original["quality"]["sources"])))
    with pytest.raises(ExportError):
        project_reference(json.dumps(original).encode(), req.out_path.read_bytes())


def test_stopped_reference_cannot_reuse_legacy_prices(offline, tmp_path):
    data, trust = offline
    data["target"]["current_shares"] = None
    trust["quote"] = None
    for symbol in ("BRK.B", "508091"):
        result = export(request_for(tmp_path / symbol, symbol, offline=True))
        assert result.exit_code == 1 and result.receipt["error_code"] == "validation_error"
        assert "暂停估价" in result.receipt["message"] and not result.receipt["published"]
    assert not list(tmp_path.iterdir())


def test_gold_nav_only_raw_and_frozen_envelope(monkeypatch):
    from xborder.report import render_report
    from tests.test_etf_reference import sample
    from copy import deepcopy

    b = sample(monkeypatch, False)
    raw, md = cli._bundle_json(b), render_report(b).encode()
    env = project_reference(json.dumps(raw).encode(), md)
    assert env["schema"] == SCHEMA and env["quality"]["reference"] is True
    assert "不估值，仅净值参考" in env["quality"]["limitations"]
    assert all(r["rate"] is None for r in env["scenarios"].values())
    assert not {"zone", "hurdles", "buy_price", "sell_price", "valuation_status"} & env.keys()
    for mutate in (lambda d: d.pop("valuation_status"),
                   lambda d: d["quality"].update(valuation_status="valued"),
                   lambda d: d["quality"]["evidence"]["inputs"]["official"].update(value=77),
                   lambda d: d["etf_metrics"].update(buy_price_reference=7),
                   lambda d: d["etf_metrics"]["scenarios"]["high"].update(nav_cny=7.911961),
                   lambda d: d["etf_metrics"]["scenarios"]["low"].update(gold_cny_g=100),
                   lambda d: d["etf_metrics"]["scenarios"]["base"].update(premium=0)):
        bad = deepcopy(raw)
        mutate(bad)
        with pytest.raises(ExportError):
            project_reference(json.dumps(bad).encode(), md)
