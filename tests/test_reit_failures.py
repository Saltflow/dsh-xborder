"""Offline failures must not masquerade as missing financial history."""
import builtins
import json
from types import SimpleNamespace

import pytest
import requests

from tests.test_reit_data import company, basic, notice, quarter_text
from tests.test_reit_valuation import sample
from xborder import cli
from xborder.providers.reit import ReitProvider
from xborder.reit_errors import ReitError
from xborder.reit_evidence import valuation_evidence
from xborder.reit_valuation import compute_reit


def provider_fixture(monkeypatch):
    def forbidden(*a, **k):
        pytest.fail("unexpected PDF download/cache write")
    cache = SimpleNamespace(_key=lambda *a: "pdf-key", _read=lambda *a: None, offline=False,
                            session=SimpleNamespace(get=forbidden), _write=forbidden)
    provider = ReitProvider(cache)
    row = {**basic(), "FOUND_DATE": "2024-01-01", "TOTAL_SHARE": 947803412,
           "DURATION_EXPIRE": "20年", "ITEM_NAME": "fixture project"}
    monkeypatch.setattr(provider, "table", lambda *a: (row, {"url": "fixture://metadata"}))
    monkeypatch.setattr(provider, "quote", lambda *a: {"price": "10", "timestamp": "2026-11-27T07:00:00Z"})
    monkeypatch.setattr(provider, "announcements", lambda *a: [{**notice(), "ID": "fixture"}])
    return provider


def missing_pypdf(monkeypatch):
    original = builtins.__import__
    def importing(name, *args, **kwargs):
        if name == "pypdf":
            raise ModuleNotFoundError("No module named 'pypdf'", name="pypdf")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", importing)


def test_missing_dependency_aborts_load_and_cli_before_pdf_download(monkeypatch, capsys):
    provider = provider_fixture(monkeypatch)
    missing_pypdf(monkeypatch)
    with pytest.raises(ReitError) as caught:
        provider.load(company(), as_of="2026-11-28")
    assert caught.value.code == "dependency_missing"
    assert "-m pip install" in caught.value.to_dict()["installation_hint"]
    assert provider.gaps == [] and provider.errors == []
    monkeypatch.setattr(cli, "resolve_target", lambda *a: (company(), []))
    monkeypatch.setattr(ReitProvider, "load", lambda *a, **k: provider.pdf("fixture://report.pdf", 8))
    written = {}
    monkeypatch.setattr(cli.Path, "mkdir", lambda *a, **k: None)
    monkeypatch.setattr(cli.Path, "write_text", lambda path, text, **kw: written.update({str(path): text}))
    assert cli.main(["report", "508999", "--json", "error.json"]) == 1
    output = capsys.readouterr()
    error = json.loads(output.out)
    assert error == json.loads(written["error.json"])
    assert error["status"] == "error" and error["code"] == "dependency_missing"
    assert error["dependency"] == "pypdf" and error["interpreter"] in error["installation_hint"]
    assert "dependency_missing" in output.err and "无完整季度" not in output.err


def test_evidence_does_not_swallow_missing_dependency(monkeypatch):
    provider = provider_fixture(monkeypatch)
    missing_pypdf(monkeypatch)
    with pytest.raises(ReitError, match="dependency_missing"):
        valuation_evidence(provider, sample()[0])


@pytest.mark.parametrize("failure", [403, 429, "timeout", "not_pdf", "broken_pdf"])
def test_pdf_failures_have_distinct_codes_and_never_cache(monkeypatch, failure):
    provider = provider_fixture(monkeypatch)
    monkeypatch.setattr("xborder.providers.reit.pdf_reader", lambda: lambda stream: (_ for _ in ()).throw(ValueError("broken PDF")))
    def get(*a, **kw):
        if failure == "timeout":
            raise requests.Timeout("read timed out")
        response = requests.Response()
        response.url = "https://fixture.test/report.pdf"
        response.status_code = failure if isinstance(failure, int) else 200
        response._content = b"not PDF" if failure == "not_pdf" else b"%PDF broken"
        return response
    provider.cache.session.get = get
    with pytest.raises(ReitError) as caught:
        provider.pdf("https://fixture.test/report.pdf", 8)
    assert caught.value.code == ("source_unavailable" if failure in (403, 429, "timeout") else "parse_failed")
    if isinstance(failure, int):
        assert caught.value.details["http_status"] == failure


@pytest.mark.parametrize("code", ["source_unavailable", "parse_failed"])
def test_failed_quarters_never_become_sample_insufficient(monkeypatch, code):
    provider = provider_fixture(monkeypatch)
    def pdf(*a):
        raise ReitError(code, "fixture report failure")
    monkeypatch.setattr(provider, "pdf", pdf)
    with pytest.raises(ReitError) as caught:
        provider.load(company(), as_of="2026-11-28")
    assert caught.value.code == code
    assert caught.value.details["errors"][0]["code"] == code


def test_no_report_and_parsed_incomplete_quarter_are_distinct(monkeypatch):
    provider = provider_fixture(monkeypatch)
    monkeypatch.setattr(provider, "announcements", lambda *a: [])
    with pytest.raises(ReitError, match="no_reports"):
        provider.load(company(), as_of="2026-11-28")
    monkeypatch.setattr(provider, "announcements", lambda *a: [{**notice(), "ID": "fixture"}])
    original_table = provider.table
    monkeypatch.setattr(provider, "table", lambda *a: ({**original_table(*a)[0], "FOUND_DATE": "2026-08-01"}, original_table(*a)[1]))
    monkeypatch.setattr(provider, "pdf", lambda *a: ([quarter_text()], {"url": "fixture://quarter"}))
    data = provider.load(company(), as_of="2026-11-28")
    result = compute_reit(data, {"periods": []})
    assert result["error_code"] == "sample_insufficient" and result["status"] == "unavailable"
    assert result["code"] == data.fund.code
    assert result["lifecycle"]["irr"] is None and not result["data_errors"]


def test_unparsed_cash_fields_are_not_called_insufficient_history(monkeypatch):
    provider = provider_fixture(monkeypatch)
    text = quarter_text().replace("23,045,667.76", "--").replace("68,350,222.69", "--")
    monkeypatch.setattr(provider, "pdf", lambda *a: ([text], {"url": "fixture://quarter"}))
    with pytest.raises(ReitError, match="available/ytd_available") as caught:
        provider.load(company(), as_of="2026-11-28")
    assert caught.value.code == "parse_failed"
