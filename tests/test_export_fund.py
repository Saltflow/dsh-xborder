"""V3 packages, isolated from legacy consumers and trading labels."""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from tests.test_etf_lookthrough import partial, sample
from tests.test_etf_reference import sample as sti
from tests.test_etf_series import run as series
from tests.test_export_api import request_for
from tests.test_export_common import inputs
from tests.test_export_reference import offline, brk, reit  # noqa: F401
from tests.test_overseas_etf import build as overseas
from tests.test_sg_reit import pages  # noqa: F401
from xborder import __version__, autoprovider, cli, export_contract, export_publish, pipeline
from xborder.export import ExportError, export, h2_sections, project_envelope, sha256
from xborder.export_fund import ROUTES, SCHEMA, project_fund
from xborder.export_reference import project_reference, reference_validator
from xborder.providers import sg_reit


def prepare(symbol, request, monkeypatch):
    if symbol == "508091":
        request.getfixturevalue("offline")
        return
    if symbol == "C38U.SI":
        request.getfixturevalue("pages")
        company = sg_reit.company()
    else:
        if symbol == "VOO":
            bundle = request.getfixturevalue("overseas")()
        elif symbol == "159655.SZ":
            bundle = request.getfixturevalue("series")(symbol)
        elif symbol == "G3B.SI":
            bundle = sti(monkeypatch, True)
        elif symbol == "520650.SS":
            bundle = sample(monkeypatch)
        else:
            bundle = partial(monkeypatch, symbol)
        company = bundle.target.company
        monkeypatch.setattr(pipeline, "build_bundle", lambda *a, **kw: bundle)
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *a: (company, []))


def test_installed_schema():
    file = Path(__file__).parents[1] / "docs/xborder_export_v3.schema.json"
    assert json.loads(file.read_bytes()) == export_contract.export_schema(SCHEMA)
    export_contract.export_validator(SCHEMA).check_schema(json.loads(file.read_bytes()))


@pytest.mark.parametrize("symbol", ROUTES)
def test_cli_api_funds(symbol, request, monkeypatch, tmp_path, capsys):
    prepare(symbol, request, monkeypatch)
    code = symbol.removesuffix(".SS").removesuffix(".SZ")
    dest = tmp_path / "out"
    args = ["export", code, "--offline", "--json", str(dest/"envelope.json"), "--out", str(dest/"report.md")]
    rc = cli.main(args)
    receipt = json.loads(capsys.readouterr().out)
    assert rc == 0 and receipt["published"] and receipt["schema"] == SCHEMA, receipt
    other = tmp_path / "api"
    assert export(request_for(other, symbol, offline=True)).receipt == receipt
    assert {p.name for p in dest.iterdir()} == {"report.md", "bundle.json", "envelope.json"}
    for file in dest.iterdir():
        assert file.read_bytes() == (other/file.name).read_bytes()
    raw, md = (dest/"bundle.json").read_bytes(), (dest/"report.md").read_bytes()
    env = json.loads((dest/"envelope.json").read_bytes())
    original = json.loads(raw)
    assert env == project_fund(raw, md)
    if symbol == "VOO":
        failed = dict(original, model_failure=["离线无法核实 Vanguard 最新基金资料"])
        with pytest.raises(ExportError, match="已暂停估价.*Vanguard"):
            project_fund(json.dumps(failed).encode(), md)
    assert env["symbol"] == symbol and env["producer_version"] == __version__
    reference = symbol in {"520550.SS", "588510.SS", "G3B.SI", "508091"}
    assert env["reference"] is env["quality"]["reference"] is receipt["reference"] is reference
    assert bool(env["quality"]["reference_basis"]) == reference and env["quality"]["grade"] == "B"
    assert env["artifacts"]["markdown"]["sections"] == h2_sections(md) and b"\r" not in md
    assert [env["artifacts"][k]["sha256"] for k in ("raw", "markdown")] == [sha256(raw), sha256(md)]
    assert [env["hurdles"][k]["rate"] for k in ("sensitivity", "buy", "sell")] == [.09, .07, .05]
    for field in ("zone", "distance", "target_price", "buy_price_quote", "sell_price_quote"):
        assert f'"{field}"' not in json.dumps(env)
    if symbol in ("159655.SZ", "VOO"):
        assert env["inputs"]["index_code"] == "SPX" and env["inputs"]["request_code"] == "SPX.GI"
        for key, row in original["valuations"].items():
            assert env["scenarios"][key]["price"] == row["buy_price_quote"]
            assert env["inputs"]["grid"][key]["sell"]["price"] == row["sell_price_quote"]
        assert env["hurdles"] == env["inputs"]["grid"]["base"]
    elif symbol == "C38U.SI":
        assert env["hurdles"]["sell"]["price"] == pytest.approx(1.9259502818)
        assert env["scenarios"]["high"]["price"] == pytest.approx(2.1139154505)
    else:
        assert env["hurdles"]["sell"] == env["scenarios"]["high"]
    assert not reference_validator().is_valid(env)
    with pytest.raises(ExportError):
        project_reference(raw, md)
    for schema in ("xborder.export/1", "xborder.export/2"):
        assert not export_contract.export_validator(schema).is_valid(env)
    with pytest.raises(ExportError):
        project_envelope(original, markdown=md, raw_bytes=raw, producer_version=__version__,
                         markdown_path="report.md", raw_path="bundle.json")
    assert cli.main(args) == 2 and json.loads(capsys.readouterr().out)["error_code"] == "invalid_path"


@pytest.mark.parametrize("product", ["etf", "stock", "reit"])
def test_legacy_original_cannot_enter_fund_contract(product):
    with pytest.raises(ExportError):
        project_fund(json.dumps(inputs(product)["raw"]).encode(), b"## Report")


@pytest.mark.parametrize("phase", ["_write", "_verify", "_rename_exclusive"])
def test_failed_fund_never_leaves_package(phase, tmp_path, request, monkeypatch):
    prepare("520650.SS", request, monkeypatch)
    monkeypatch.setattr(export_publish, phase, Mock(side_effect=OSError("injected")))
    result = export(request_for(tmp_path/"bad", "520650", offline=True))
    assert result.exit_code == 1 and not result.receipt["published"] and not list(tmp_path.iterdir())


def test_no_trading_labels_wrong_fund_or_tampered_snapshot(tmp_path, request, monkeypatch):
    prepare("520650.SS", request, monkeypatch)
    req = request_for(tmp_path/"good", "520650", offline=True)
    assert export(req).exit_code == 0
    raw, md = req.json_path.with_name("bundle.json").read_bytes(), req.out_path.read_bytes()
    validator = export_contract.export_validator(SCHEMA)
    for change in (lambda e: e.update(zone="buy"), lambda e: e.update(symbol="510300.SS"),
                   lambda e: e.update(reference=True), lambda e: e["quality"].update(grade="C"),
                   lambda e: e["scenarios"]["base"].update(label="buy"),
                   lambda e: e["inputs"].update(residual_contribution=1)):
        env = json.loads(req.json_path.read_bytes())
        change(env)
        assert not validator.is_valid(env)
    for change in (lambda e: e["hurdles"]["buy"].update(price=123),
                   lambda e: e["artifacts"]["markdown"].update(sections={"wrong": 9}),
                   lambda e: e["artifacts"]["raw"].update(sha256="0"*64)):
        env = json.loads(req.json_path.read_bytes())
        change(env)
        dest = tmp_path/"bad"
        with pytest.raises(ExportError):
            export_publish.publish_package(env, raw=raw, markdown=md, json_path=dest/"envelope.json",
                                           out_path=dest/"report.md")
        assert not dest.exists()
    for change in (lambda x: x["quality"].update(reference=True),
                   lambda x: x["quality"]["evidence"]["inputs"]["fees"].update(stale=True),
                   lambda x: x["etf_metrics"]["scenarios"]["base"].update(value_cny=123)):
        original = json.loads(raw)
        change(original)
        with pytest.raises(ExportError):
            project_fund(json.dumps(original).encode(), md)


def test_no_quote_reference_keeps_lifecycle_grid(offline, tmp_path):
    _, data = offline
    first = tmp_path / "quoted"
    assert export(request_for(first, "508091", offline=True)).receipt["status"] == "ok"
    data["price"] = None
    data["quote"].clear()
    data["quote"].update(status="unavailable", price=None, timestamp=None, missing_close="sh508091:2026-12-11")
    data["caveats"] = [dict(code="A08", action="omit_comparison", user_text="暂停现价比较",
                            source="腾讯", reason="行情缺失", as_of=data["as_of"])]
    for key in ("historical_paid", "annual_available", "forward_12m"):
        data["income"][key]["rate"] = None
    second = tmp_path / "unpriced"
    receipt = export(request_for(second, "508091", offline=True)).receipt
    assert receipt["status"] == "ok", receipt
    current = json.loads((second / "envelope.json").read_bytes())
    assert current["price"] is current["quote_as_of"] is None
    assert current["hurdles"] == json.loads((first / "envelope.json").read_bytes())["hurdles"]


def test_partial_holdings_without_price(monkeypatch, tmp_path):
    company = partial(monkeypatch, "588510.SS")
    t = company.target
    t.current_price = t.current_price_fin = None
    t.source_notes.update(quote_unavailable=str(t.current_price_date), price="行情缺失，暂停现价比较")
    company.quality.pop("grade", None)
    monkeypatch.setattr(pipeline, "build_bundle", lambda *a, **kw: company)
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *a: (t.company, []))
    p = tmp_path / "out"
    receipt = export(request_for(p, t.company.key, offline=True)).receipt
    assert receipt["status"] == "ok", receipt
    view = json.loads((p / "envelope.json").read_bytes())
    assert view["price"] is view["quote_as_of"] is None
    assert view["reference"] and len(view["hurdles"]) == 3
