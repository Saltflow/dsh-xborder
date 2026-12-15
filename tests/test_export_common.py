"""Contract tests using the original bytes and isolated in-memory negative cases."""

import gzip
import json
from pathlib import Path

import pytest
from xborder import export_contract
from xborder.caveats import cache_caveats
from xborder.export import ExportError, project_envelope

ROOT = Path(__file__).parent / "fixtures" / "xborder_export"


def inputs(product="stock"):
    md, raw = f"raw/{product}.md", f"raw/{product}.json.gz"
    data = gzip.decompress((ROOT / raw).read_bytes())
    return dict(raw=json.loads(data), markdown=(ROOT / md).read_bytes(), raw_bytes=data,
                markdown_path=md, raw_path=raw, producer_version="1.4.0")


def project_edited(case):
    # Keep object and bytes paired so semantic tests actually reach the intended guard.
    return project_envelope(**{**case, "raw_bytes": json.dumps(case["raw"]).encode()})


def test_public_fields_and_original_artifacts():
    case = inputs()
    expected = json.loads((ROOT / "stock.json").read_bytes())
    got = project_envelope(**case)
    assert set(got) == set(expected)
    for key in expected.keys() - {"stock"}:
        assert got[key] == expected[key], key
    assert len(got["sources"]) == 19
    assert len(got["artifacts"]["markdown"]["sections"]) == 13
    assert got["artifacts"]["markdown"]["sections"]["0. 价格纪律"] == 40
    assert case["raw"] == json.loads(case["raw_bytes"])


def test_source_flag_distinguishes_absence_null_and_false():
    case = inputs()
    for row, value in zip(case["raw"]["cache_manifest"], (False, None, True)):
        row["refresh_failed"] = value
    sources = project_edited(case)["sources"]
    assert sources[0]["refresh_failed"] is False
    assert sources[1]["refresh_failed"] is None
    assert sources[2]["refresh_failed"] is True
    assert "refresh_failed" not in sources[3]


@pytest.mark.parametrize("flag", ["stale", "refresh_failed"])
def test_cache_substitution_requires_its_own_disclosure(flag):
    case = inputs()
    raw = case["raw"]
    row = raw["cache_manifest"][0]
    row.update(from_cache=True, **{flag: True})
    with pytest.raises(ExportError, match="A01"):
        project_edited(case)
    raw["caveats"].extend(cache_caveats([row]))
    got = project_edited(case)
    assert got["sources"][0][flag] is True
    assert got["caveats"][-1]["user_text"] == raw["caveats"][-1]["user_text"]
    assert row["retrieved_at"] in got["caveats"][-1]["user_text"]


@pytest.mark.parametrize("value", [0, -1, True, "39.3", float("inf"), float("nan")])
def test_invalid_price(value):
    case = inputs()
    case["raw"]["target"]["current_price"] = value
    with pytest.raises(ExportError) as error:
        project_edited(case)
    assert (error.value.status, error.value.error_code) == ("error", "validation_error")


@pytest.mark.parametrize("key,value", [
    ("price_currency", "hkd"), ("financial_currency", "CN"),
    ("current_price_date", "2026-02-30"), ("current_price_date", None),
])
def test_invalid_target(key, value):
    case = inputs()
    case["raw"]["target"][key] = value
    with pytest.raises(ExportError):
        project_edited(case)


@pytest.mark.parametrize("key", ["url", "sha256", "stale", "retrieved_at"])
def test_missing_source_field(key):
    case = inputs()
    del case["raw"]["cache_manifest"][0][key]
    with pytest.raises(ExportError, match=key):
        project_edited(case)


def test_absent_manifest_is_not_an_empty_manifest():
    case = inputs()
    del case["raw"]["cache_manifest"]
    with pytest.raises(ExportError, match="cache_manifest"):
        project_edited(case)


def test_hurdle_role_missing_from_grid():
    case = inputs()
    case["raw"]["hurdles"]["buy"] = 0.08
    with pytest.raises(ExportError, match="buy"):
        project_edited(case)


@pytest.mark.parametrize("rate", ["0.070", "7e-2", "0.08"])
def test_duplicate_or_unregistered_decimal_rate(rate):
    case = inputs()
    prices = case["raw"]["valuations"]["base"]["hurdle_prices_quote"]
    prices[rate] = prices["0.07"]
    with pytest.raises(ExportError, match="利率"):
        project_edited(case)


def test_literal_duplicate_json_key_even_when_values_match():
    case = inputs()
    marker = b'"engine_version": "1.4.0"'
    case["raw_bytes"] = case["raw_bytes"].replace(marker, marker + b"," + marker, 1)
    assert json.loads(case["raw_bytes"]) == case["raw"]
    with pytest.raises(ExportError, match="重复 JSON"):
        project_envelope(**case)


def test_decompressed_bytes_disagree_with_original():
    case = inputs()
    case["raw_bytes"] = case["raw_bytes"].replace(b"1088.HK", b"1089.HK", 1)
    with pytest.raises(ExportError, match="原件字节"):
        project_envelope(**case)


def test_formatting_change_alone_changes_the_raw_digest():
    case = inputs()
    before = project_envelope(**case)
    case["raw_bytes"] = case["raw_bytes"].replace(b"\r\n", b"\n")
    after = project_envelope(**case)
    assert before["artifacts"]["raw"]["sha256"] != after["artifacts"]["raw"]["sha256"]
    assert before["stock"] == after["stock"]


def test_markdown_lf_hash_and_ambiguous_index():
    case = inputs()
    original = project_envelope(**case)
    case["markdown"] = case["markdown"].replace(b"\n", b"\r\n")
    assert project_envelope(**case) == original
    for markdown in (b"# Title\n", b"## duplicate\n## duplicate\n", b"## \n## title"):
        case["markdown"] = markdown
        assert project_envelope(**case)["artifacts"]["markdown"]["sections"] == {}


def test_reit_replay_uses_its_own_identity_and_sources():
    case = inputs("reit")
    raw = case["raw"]
    assert "engine_version" not in raw
    got = project_envelope(**case)
    assert got["product"] == "reit" and not {"stock", "etf"}.intersection(got)
    assert got["producer_version"] == case["producer_version"]
    assert (got["symbol"], got["name"], got["currency"]) == (
        raw["code"], raw["fund"]["name"], raw["quote"]["currency"])
    assert [row["url"] for row in got["sources"]] == [row["url"] for row in raw["input_sources"]]
    assert got["caveats"] == json.loads((ROOT / "reit.json").read_bytes())["caveats"]


@pytest.mark.parametrize("product,other", [("stock", "etf"), ("etf", "stock")])
def test_stock_and_etf_are_mutually_exclusive(product, other):
    case = inputs(product)
    got = project_envelope(**case)
    assert got["product"] == product and product in got and other not in got
    case["raw"][other] = {}
    with pytest.raises(ExportError, match="产品"):
        project_edited(case)


def test_missing_schema_dependency_is_not_ignored(monkeypatch):
    def missing():
        raise RuntimeError("XBorder export requires jsonschema[format]>=4.23,<5")

    monkeypatch.setattr(export_contract, "export_validator", missing)
    with pytest.raises(ExportError) as error:
        project_envelope(**inputs())
    assert error.value.error_code == "dependency_error"
