"""Export request boundary, with controlled calculations and real package writes."""

import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from xborder import (
    __version__,
    autoprovider,
    cache,
    cli,
    pipeline,
    reit_report,
    reit_workbench,
    report,
)
from xborder.export import ExportError, ExportRequest, ExportResult, export
from xborder.reit_errors import ReitError

from tests.test_export_common import inputs

FIELDS = {"status", "product", "symbol", "producer_version", "published",
          "artifacts", "warnings", "error_code", "message"}
ARTIFACTS = {"envelope": "envelope.json", "markdown": "report.md", "raw": "bundle.json"}


def request_for(target, symbol="01088", **options):
    return ExportRequest(symbol, target / "envelope.json", target / "report.md", **options)


def assert_failure(result, code, status="error", exit_code=2):
    assert isinstance(result, ExportResult)
    assert result.exit_code == exit_code
    receipt = result.receipt
    assert set(receipt) == FIELDS and receipt["producer_version"] == __version__
    assert (receipt["status"], receipt["error_code"]) == (status, code)
    assert receipt["published"] is False and receipt["artifacts"] is None
    assert receipt["warnings"] == [] and receipt["message"]
    assert "Traceback" not in receipt["message"]


def forbid_acquisition(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("preflight reached identity, data acquisition or calculation")

    for obj, name in [(autoprovider, "resolve_target"), (pipeline, "build_bundle"),
                      (reit_workbench, "load"), (cache.Cache, "__init__")]:
        monkeypatch.setattr(obj, name, forbidden)


@pytest.mark.parametrize("invalid", [
    {"symbol": ""}, {"symbol": "  "}, {"symbol": 1088}, {"symbol": float("inf")},
    {"json_path": None}, {"out_path": 1}, {"offline": 1}, {"refresh": "false"},
    {"offline": True, "refresh": True},
])
def test_invalid_request_before_resolution(tmp_path, monkeypatch, invalid):
    forbid_acquisition(monkeypatch)
    result = export(replace(request_for(tmp_path / "new"), **invalid))
    assert_failure(result, "invalid_request")
    assert result.receipt["product"] is result.receipt["symbol"] is None
    assert not list(tmp_path.iterdir())


def test_required_and_unknown_fields(tmp_path, monkeypatch):
    forbid_acquisition(monkeypatch)
    with pytest.raises(TypeError):
        ExportRequest("01088")
    with pytest.raises(TypeError):
        request_for(tmp_path / "new", peers=[])
    assert_failure(export({}), "invalid_request")


@pytest.mark.parametrize("profile", [[], "{}", 0, {"x": [float("nan")]}, {"x": float("inf")},
                                     {1: "bad key"}, {"x": (1, 2)}])
def test_invalid_profile(tmp_path, monkeypatch, profile):
    forbid_acquisition(monkeypatch)
    assert_failure(export(request_for(tmp_path / "new", profile=profile)), "invalid_profile")


@pytest.mark.parametrize("profile", [{}, {"scenario": {"growth": 0}}, {"hurdle": 0.06}])
def test_profile_and_destination_precedence(tmp_path, monkeypatch, profile):
    forbid_acquisition(monkeypatch)
    result = export(request_for(tmp_path / "new", profile=profile))
    assert_failure(result, "profile_unsupported", "unsupported")
    assert_failure(export(request_for(tmp_path, profile=profile)), "invalid_path")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("code,status,exit_code", [
    ("profile_unsupported", "unsupported", 2), ("basis_unsupported", "unsupported", 2),
    ("invalid_request", "error", 2), ("invalid_path", "error", 2), ("invalid_profile", "error", 2),
    ("identity_error", "error", 1), ("dependency_error", "error", 1),
    ("validation_error", "error", 1), ("publish_error", "error", 1), ("write_error", "error", 1),
])
def test_error_mapping(monkeypatch, tmp_path, code, status, exit_code):
    monkeypatch.setattr(autoprovider, "resolve_target", Mock(side_effect=ExportError(status, code, "拒绝")))
    result = export(request_for(tmp_path / "new"))
    assert_failure(result, code, status, exit_code)
    assert result.receipt["message"] == "拒绝"


def controlled(monkeypatch, product):
    """受控回放，使用历史数据和本轮引擎版本，不视作实时取数。"""
    if product == "reit":
        # Replay the archived v1 dual-path report explicitly. The live default is a reference.
        from xborder.export import _standard_report
        monkeypatch.setattr("xborder.export._calculate", _standard_report)
    case = inputs(product)
    raw = case["raw"]
    if product != "reit":
        raw["engine_version"] = __version__
    key = {"stock": "1088.HK", "etf": "510880.SS", "reit": "508091.SS"}[product]
    company = SimpleNamespace(key=key, market="HK" if product == "stock" else "A",
                              exchange="HKEX" if product == "stock" else "SSE",
                              price_currency="HKD" if product == "stock" else "CNY",
                              instrument_type="equity" if product == "stock" else product,
                              is_reit=product == "reit", is_etf=product == "etf")
    peers, bundle, calls = [object()], object(), []

    def resolve(symbol, settings):
        calls.append(("resolve", symbol, settings))
        return company, peers

    def build(target, settings, *, auto_peers):
        assert calls[-1][0] == "resolve" and settings is calls[-1][2]
        assert target is company and auto_peers is peers
        calls.append("build")
        return bundle

    def pack(value):
        assert value is bundle
        calls.append("pack")
        return raw

    def load(options, target):
        assert calls[-1][0] == "resolve" and target is company
        assert options.offline == calls[-1][2].offline
        assert options.refresh == calls[-1][2].force_refresh
        calls.append("load")
        return raw

    def render(value):
        assert value is (raw if product == "reit" else bundle)
        calls.append("render")
        return case["markdown"].decode().replace("\n", "\r\n")

    monkeypatch.setattr(autoprovider, "resolve_target", resolve)
    monkeypatch.setattr(pipeline, "build_bundle", build)
    monkeypatch.setattr(cli, "_bundle_json", pack)
    monkeypatch.setattr(report, "render_report", render)
    monkeypatch.setattr(reit_workbench, "load", load)
    monkeypatch.setattr(reit_report, "render_reit_report", render)
    return case, calls, company


@pytest.mark.parametrize("product,symbol,canonical,status", [
    ("stock", "01088", "1088.HK", "ok"), ("etf", "510880", "510880.SS", "ok"),
    ("reit", "508091.SS", "508091", "partial_output"),
])
@pytest.mark.parametrize("mode", ["offline", "refresh"])
def test_one_calculation_and_complete_package(tmp_path, monkeypatch, capsys, product,
                                              symbol, canonical, status, mode):
    case, calls, _ = controlled(monkeypatch, product)
    target = tmp_path / "package"
    result = export(request_for(target, symbol, **{mode: True}))
    assert capsys.readouterr().out == ""
    assert result.exit_code == 0, result.receipt
    assert calls[0][:2] == ("resolve", symbol)
    settings = calls[0][2]
    assert settings.offline is (mode == "offline")
    assert settings.force_refresh is (mode == "refresh")
    assert calls[1:] == (["load", "render"] if product == "reit" else ["build", "pack", "render"])
    assert {p.name for p in target.iterdir()} == set(ARTIFACTS.values())
    expected_raw = json.dumps(case["raw"], ensure_ascii=False, indent=2, allow_nan=False).encode()
    assert (target / "bundle.json").read_bytes() == expected_raw
    assert (target / "report.md").read_bytes() == case["markdown"]
    envelope = json.loads((target / "envelope.json").read_bytes())
    assert envelope["producer_version"] == __version__
    assert envelope["symbol"] == canonical and envelope["product"] == product
    warnings = [row["user_text"] for row in case["raw"]["caveats"]]
    warnings.extend(case["raw"]["gaps" if product == "reit" else "model_failure"])
    assert result.receipt == dict(status=status, symbol=canonical, product=product,
                                  producer_version=__version__, published=True, artifacts=ARTIFACTS,
                                  warnings=warnings, error_code=None, message=None)


@pytest.mark.parametrize("product", ["stock", "etf"])
def test_unvalued_is_a_published_refusal(tmp_path, monkeypatch, product):
    case, _, company = controlled(monkeypatch, product)
    raw = case["raw"]
    raw["valuation_basis"] = raw["charts"]["valuation_basis"] = "unavailable"
    raw["charts"]["semantics"]["value_kind"] = "unavailable"
    raw.update(valuations={}, model_failure=["受控数据拒估"])
    result = export(request_for(tmp_path / "new", company.key))
    assert result.exit_code == 0 and result.receipt["published"]
    assert result.receipt["status"] == "unvalued"
    assert "受控数据拒估" in result.receipt["warnings"]


@pytest.mark.parametrize("product", ["stock", "etf", "reit"])
def test_different_listing_never_published(monkeypatch, tmp_path, product):
    _, _, company = controlled(monkeypatch, product)
    company.key = "0999.HK" if product == "stock" else "508099.SS"
    result = export(request_for(tmp_path / "new", company.key))
    assert_failure(result, "identity_error", exit_code=1)
    assert not list(tmp_path.iterdir())


def test_mismatched_product_never_published(monkeypatch, tmp_path):
    _, _, company = controlled(monkeypatch, "etf")
    company.is_etf = False
    company.instrument_type = "equity"
    result = export(request_for(tmp_path / "new", company.key))
    assert_failure(result, "identity_error", exit_code=1)
    assert not list(tmp_path.iterdir())


def test_reit_unavailable_and_index_warning_survive_publication(monkeypatch, tmp_path):
    case, _, _ = controlled(monkeypatch, "reit")
    case["raw"].update(status="unavailable", refusal="受控数据无完整季度", income={})
    case["markdown"] = b"## duplicate\n## duplicate\n"
    target = tmp_path / "new"
    result = export(request_for(target, "508091"))
    assert result.exit_code == 0 and result.receipt["status"] == "unavailable"
    assert "受控数据无完整季度" in result.receipt["warnings"]
    assert "章节定位不可用" in result.receipt["warnings"][-1]
    envelope = json.loads((target / "envelope.json").read_bytes())
    assert envelope["artifacts"]["markdown"]["sections"] == {}


@pytest.mark.parametrize("error", [RuntimeError("unexpected failure"), ReitError("source_unavailable", "缺资料")])
def test_calculation_failure_is_not_an_error_package(tmp_path, monkeypatch, caplog, error):
    controlled(monkeypatch, "reit")
    monkeypatch.setattr(reit_workbench, "load", Mock(side_effect=error))
    result = export(request_for(tmp_path / "new", "508091"))
    assert_failure(result, "calculation_error", exit_code=1)
    assert result.receipt["symbol"] == "508091" and result.receipt["product"] == "reit"
    assert str(error) in caplog.text and not list(tmp_path.iterdir())


@pytest.mark.parametrize("symbol", ["01088", "510880", "508091"])
def test_offline_with_real_providers_and_empty_cache(tmp_path, monkeypatch, symbol):
    def forbidden(*args, **kwargs):
        pytest.fail("offline export attempted a network request")

    init = cache.Cache.__init__
    observed = []

    def audited(self, *args, **kwargs):
        init(self, *args, **kwargs)
        observed.append((self.offline, self.force))

    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(cache.Cache, "__init__", audited)
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)
    monkeypatch.setattr("socket.socket.connect", forbidden)
    result = export(request_for(tmp_path / "new", symbol, offline=True))
    assert observed and set(observed) == {(True, False)}
    assert result.exit_code == 1 and result.receipt["published"] is False
    assert not (tmp_path / "new").exists()
