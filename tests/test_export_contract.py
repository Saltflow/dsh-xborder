"""Offline checks against the fixed TEK v1 contract and original report bytes."""

import gzip
import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from xborder import export_contract

DOCS = Path(__file__).resolve().parents[1] / "docs"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "xborder_export"
COMMIT = "22ca8ef398abbe3c9372636ef0da00667a742a65"
DIGEST = "e16a0cfc6a4dcb18cbab14880ab515281609d20d3a887be3e5c711316810faae"
HEADINGS = {"stock": 13, "etf": 6, "reit": 8}


def source_record(file, source):
    record = json.loads(file.read_bytes())
    assert record["repository"] == "trade_eyes_keeper"
    assert record["commit"] == COMMIT
    assert record["source"] == "docs/design/" + source
    assert record["imported_on"] == "2026-12-12"
    assert "原样只读" in record["notice"]
    return record


@pytest.fixture(scope="module")
def validator():
    return export_contract.export_validator()


def test_exact_schema_resource(validator):
    filename = "xborder_export_v1.schema.json"
    source = source_record(DOCS / "xborder_export_v1.source.json", filename)
    original = (DOCS / filename).read_bytes()
    assert len(original) == source["bytes"] == 21384
    assert len(original.splitlines()) == 572
    assert export_contract.schema_bytes() == original
    assert sha256(original).hexdigest() == source["sha256"] == DIGEST
    assert isinstance(validator, Draft202012Validator)
    assert validator.schema == json.loads(original)
    assert validator.schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert validator.schema["title"] == "XBorder export v1 · 1.4.0 profile"
    Draft202012Validator.check_schema(validator.schema)


def test_fixture_inventory():
    manifest = source_record(FIXTURES / "source.json", "fixtures/xborder_export")
    assert manifest["producer_version"] == "1.4.0"
    files = manifest["files"]
    assert set(files) == {
        name for k in HEADINGS for name in (f"{k}.json", f"raw/{k}.json.gz", f"raw/{k}.md")
    }
    actual = {p.relative_to(FIXTURES).as_posix() for p in FIXTURES.rglob("*")}
    assert actual == set(files) | {"raw", "source.json"}
    total = 0
    for name, expected in files.items():
        data = (FIXTURES / name).read_bytes()
        assert expected == {"bytes": len(data), "sha256": sha256(data).hexdigest()}, name
        total += len(data)
    assert total == manifest["total_bytes"] == 312502


@pytest.mark.parametrize("product", HEADINGS)
def test_historical_package(validator, product):
    envelope = json.loads((FIXTURES / f"{product}.json").read_bytes())
    validator.validate(envelope)
    assert envelope["product"] == product
    assert envelope["producer_version"] == "1.4.0"
    raw = envelope["artifacts"]["raw"]
    assert raw["path"] == f"raw/{product}.json.gz"
    data = gzip.decompress((FIXTURES / raw["path"]).read_bytes())
    assert sha256(data).hexdigest() == raw["sha256"]
    assert data.count(b"\n") == data.count(b"\r\n") > 0
    payload = json.loads(data)
    if product == "reit":
        assert payload["schema_version"] == "reit-valuation-3"
        assert payload["code"] == envelope["symbol"]
        assert "engine_version" not in payload
    else:
        assert payload["schema_version"] == 2
        assert payload["engine_version"] == envelope["producer_version"]
        assert payload["target"]["company"] == envelope["symbol"]

    markdown = envelope["artifacts"]["markdown"]
    assert markdown["path"] == f"raw/{product}.md"
    report = (FIXTURES / markdown["path"]).read_bytes()
    assert sha256(report).hexdigest() == markdown["sha256"]
    assert b"\r" not in report
    lines = report.decode("utf-8").split("\n")
    headings = [(line[3:], i) for i, line in enumerate(lines, 1) if line.startswith("## ")]
    assert len(headings) == len(dict(headings)) == HEADINGS[product]
    assert markdown["sections"] == dict(headings)


def test_required_field(validator):
    envelope = json.loads((FIXTURES / "stock.json").read_bytes())
    del envelope["symbol"]
    with pytest.raises(ValidationError, match="symbol"):
        validator.validate(envelope)


@pytest.mark.parametrize("price", [0, -1, True, "39.3"])
def test_invalid_price(validator, price):
    envelope = json.loads((FIXTURES / "stock.json").read_bytes())
    envelope["price"] = price
    with pytest.raises(ValidationError):
        validator.validate(envelope)


@pytest.mark.parametrize("product,clock,fmt", [
    ("stock", "2026-02-30", "date"),
    ("reit", "2026-02-30T08:11:53+00:00", "date-time"),
    ("reit", "2026-11-27T08:11:53", "date-time"),
])
def test_invalid_clock(validator, product, clock, fmt):
    # Check the format alone too. The schema regex can already reject a missing offset.
    assert not validator.format_checker.conforms(clock, fmt)
    envelope = json.loads((FIXTURES / f"{product}.json").read_bytes())
    envelope["quote_as_of"] = clock
    with pytest.raises(ValidationError):
        validator.validate(envelope)


@pytest.mark.parametrize("fmt", ["date", "date-time"])
def test_missing_format_checker(monkeypatch, fmt):
    monkeypatch.delitem(FormatChecker.checkers, fmt)
    with pytest.raises(RuntimeError, match=f"working {fmt} format"):
        export_contract.export_validator()


def test_missing_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "jsonschema", None)
    assert sha256(export_contract.schema_bytes()).hexdigest() == DIGEST
    with pytest.raises(RuntimeError, match="requires jsonschema"):
        export_contract.export_validator()


def test_corrupt_resource(monkeypatch):
    monkeypatch.setattr(export_contract, "_SCHEMA", b"invalid!")
    with pytest.raises(RuntimeError, match="corrupt"):
        export_contract.export_validator()
