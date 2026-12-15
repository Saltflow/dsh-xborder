"""Package integrity tests, using the historical original bytes with new package paths."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from xborder import export_contract, export_publish
from xborder.export import ExportError, h2_sections, sha256
from xborder.export_publish import publish_package

from tests.test_export_common import ROOT, inputs


def package_args(target, product="stock"):
    case = inputs(product)
    envelope = json.loads((ROOT / f"{product}.json").read_bytes())
    envelope["artifacts"]["markdown"]["path"] = "report.md"
    envelope["artifacts"]["raw"]["path"] = "bundle.json"
    return dict(envelope=envelope, markdown=case["markdown"], raw=case["raw_bytes"],
                json_path=target / "envelope.json", out_path=target / "report.md")


def read_package(target, args):
    assert {p.name for p in target.iterdir()} == {"envelope.json", "report.md", "bundle.json"}
    snapshot = (target / "envelope.json").read_bytes()
    result = json.loads(snapshot.decode("utf-8"))
    export_contract.export_validator().validate(result)
    assert list(result) == sorted(result)
    report = (target / "report.md").read_bytes()
    raw = (target / "bundle.json").read_bytes()
    assert raw == args["raw"] and b"\r\n" in raw
    assert report == args["markdown"].replace(b"\r\n", b"\n") and b"\r" not in report
    assert sha256(report) == result["artifacts"]["markdown"]["sha256"]
    assert sha256(raw) == result["artifacts"]["raw"]["sha256"]
    return result


@pytest.mark.parametrize("product", ["stock", "etf", "reit"])
def test_publish_exact_bytes_and_index(tmp_path, product):
    target = tmp_path / product
    args = package_args(target, product)
    args["markdown"] = args["markdown"].replace(b"\n", b"\r\n")
    receipt = publish_package(**args)
    assert Path(receipt["package_dir"]) == target and receipt["warnings"] == []
    got = read_package(target, args)
    assert got == args["envelope"]
    assert got["artifacts"]["markdown"]["sections"] == h2_sections((target / "report.md").read_bytes())


@pytest.fixture
def unstageable(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("内容校验失败时不应创建暂存目录")

    monkeypatch.setattr(export_publish.tempfile, "mkdtemp", forbidden)
    return package_args(tmp_path / "new")


def reject(args, code="validation_error"):
    with pytest.raises(ExportError) as error:
        publish_package(**args)
    assert (error.value.status, error.value.error_code) == ("error", code)


@pytest.mark.parametrize("field", ["markdown", "raw"])
def test_digest_mismatch_before_staging(unstageable, field):
    unstageable[field] += b" "
    reject(unstageable)


@pytest.mark.parametrize("value", [None, [], {"x": 0}, {"x": True}, {"x": 1.0}, {"": 1}])
def test_invalid_index_is_not_a_warning(unstageable, value):
    unstageable["envelope"]["artifacts"]["markdown"]["sections"] = value
    reject(unstageable)


def test_missing_index(unstageable):
    del unstageable["envelope"]["artifacts"]["markdown"]["sections"]
    reject(unstageable)


@pytest.mark.parametrize("field,value", [("symbol", "wrong"), ("price", 12), ("price", float("nan"))])
def test_cannot_mask_other_changes_with_bad_index(unstageable, field, value):
    envelope = unstageable["envelope"]
    envelope["artifacts"]["markdown"]["sections"] = {"wrong": 100}
    envelope[field] = value
    reject(unstageable)


@pytest.mark.parametrize("report,sections", [
    (b"## A\n## A\n", {}), (b"## A\n##  \n", {"A": 1}),
    (b"# title\n", {}), (b"## A\n", {"A": 2}),
    (b"## A\n## B\n", {"A": 1}), (b"## A\n", {}),
])
def test_only_disable_index_without_mutating_caller(tmp_path, report, sections):
    target = tmp_path / "index"
    args = package_args(target)
    args["markdown"] = report
    args["envelope"]["artifacts"]["markdown"].update(sha256=sha256(report), sections=sections)
    original = deepcopy(args["envelope"])
    receipt = publish_package(**args)
    assert len(receipt["warnings"]) == 1
    assert "章节定位不可用，请打开完整报告" in receipt["warnings"][0]
    assert args["envelope"] == original
    original["artifacts"]["markdown"]["sections"] = {}
    assert read_package(target, args) == original


@pytest.mark.parametrize("key,path", [
    ("markdown", "../report.md"), ("markdown", "/report.md"), ("raw", "D:/bundle.json"),
    ("markdown", "Report.md"), ("raw", "raw/bundle.json"), ("raw", "bundle.json.gz"),
    ("markdown", r"sub\report.md"), ("raw", "//host/share/bundle.json"),
    ("markdown", "NUL.md"), ("raw", "bundle.json."), ("raw", "bundle.json "),
    ("markdown", "bundle.json"),
])
def test_only_fixed_package_references(unstageable, key, path):
    unstageable["envelope"]["artifacts"][key]["path"] = path
    reject(unstageable, "invalid_path")
