"""Subprocess receipt protocol and controlled in-process CLI/API parity."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from xborder import __version__, cli
from xborder.export import export
from xborder.reit_errors import ReitError

from tests.test_export_api import FIELDS, controlled, forbid_acquisition, request_for

ENGINE = Path(__file__).resolve().parents[1] / "engine"


def run_cli(tmp_path, *args):
    env = dict(os.environ, XBORDER_CACHE_DIR=str(tmp_path / "cache"), PYTHONPATH=str(ENGINE))
    return subprocess.run([sys.executable, "-m", "xborder", *args], cwd=tmp_path,
                          env=env, capture_output=True, timeout=60)


def receipt(stdout):
    assert stdout.endswith("\n") and stdout.count("\n") == 1
    result = json.loads(stdout)
    assert set(result) == FIELDS and result["producer_version"] == __version__
    return result


def check_rejection(tmp_path, args, code, status="error"):
    proc = run_cli(tmp_path, "export", *args)
    assert proc.returncode == 2, proc.stderr
    result = receipt(proc.stdout.decode("utf-8"))
    assert (result["status"], result["error_code"]) == (status, code)
    assert result["symbol"] is result["product"] is result["artifacts"] is None
    assert result["published"] is False and result["message"]
    assert b"usage:" not in proc.stderr and b"Traceback" not in proc.stderr
    assert not (tmp_path / "new").exists() and not (tmp_path / "cache").exists()


BASE = ["01088", "--json", "new/envelope.json", "--out", "new/report.md"]


@pytest.mark.parametrize("args", [
    [], BASE[1:], BASE[:3], [BASE[0], *BASE[3:]], [*BASE, "--unknown"],
    [*BASE, "--offline", "--refresh"], [*BASE, "--offline", "--offline"],
    [*BASE, "--json", "new/envelope.json"], [*BASE, "--ref"], [*BASE, "--refresh=1"],
])
def test_invalid_argv(tmp_path, args):
    check_rejection(tmp_path, args, "invalid_request")


@pytest.mark.parametrize("content", [None, "{", "[]", "null", '{"a":1,"a":2}', '{"a":NaN}',
                                     '{"a":1e400}', "{}", '{"scenario":{"growth":0}}'])
def test_profile_file_before_acquisition(tmp_path, content):
    if content is not None:
        (tmp_path / "profile.json").write_text(content, encoding="utf-8")
    args = [*BASE, "--profile", "profile.json"]
    if content in ("{}", '{"scenario":{"growth":0}}'):
        check_rejection(tmp_path, args, "profile_unsupported", "unsupported")
    else:
        check_rejection(tmp_path, args, "invalid_profile")


def test_profile_missing_argument(tmp_path):
    check_rejection(tmp_path, [*BASE, "--profile"], "invalid_profile")


def test_help_and_version(tmp_path):
    help_text = run_cli(tmp_path, "export", "--help")
    assert help_text.returncode == 0 and b"usage: xborder export" in help_text.stdout
    assert b"--profile" in help_text.stdout and b"--peers" not in help_text.stdout
    version = run_cli(tmp_path, "--version")
    assert version.returncode == 0 and version.stdout.decode().strip() == f"xborder {__version__}"


@pytest.mark.parametrize("flag", [
    "--set", "--driver", "--tech-inputs", "--assumptions", "--peers", "--history-years",
    "--forecast-years", "--buy-hurdle", "--sell-hurdle", "--sensitivity-hurdle", "--json-out",
])
def test_forbidden_overrides(monkeypatch, tmp_path, capsys, flag):
    forbid_acquisition(monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["export", *BASE, flag, "1"]) == 2
    assert receipt(capsys.readouterr().out)["error_code"] == "invalid_request"


def test_cli_profile_rejects_without_resolving(monkeypatch, tmp_path, capsys):
    forbid_acquisition(monkeypatch)
    monkeypatch.chdir(tmp_path)
    Path("profile.json").write_text("{}", encoding="utf-8")
    assert cli.main(["export", *BASE, "--profile", "profile.json"]) == 2
    assert receipt(capsys.readouterr().out)["error_code"] == "profile_unsupported"


@pytest.mark.parametrize("content,status,code", [
    ('{"场景":{}}', "unsupported", "profile_unsupported"),
    ("{", "error", "invalid_profile"), ("[]", "error", "invalid_profile"),
])
def test_profile_bom_before_acquisition(monkeypatch, tmp_path, capsys, content, status, code):
    forbid_acquisition(monkeypatch)
    monkeypatch.chdir(tmp_path)
    Path("profile.json").write_bytes(content.encode("utf-8-sig"))
    assert cli.main(["export", *BASE, "--profile", "profile.json"]) == 2
    result = receipt(capsys.readouterr().out)
    assert (result["status"], result["error_code"]) == (status, code)
    assert not result["published"] and not Path("new").exists()


@pytest.mark.parametrize("product,symbol", [("stock", "01088"), ("etf", "510880"), ("reit", "508091")])
def test_identical_cli_and_api_packages(tmp_path, monkeypatch, capsys, product, symbol):
    controlled(monkeypatch, product)
    monkeypatch.chdir(tmp_path)
    api = export(request_for(tmp_path / "api", symbol, offline=True))
    assert api.exit_code == 0 and capsys.readouterr().out == ""
    assert cli.main(["export", symbol, *BASE[1:], "--offline"]) == 0
    assert receipt(capsys.readouterr().out) == api.receipt
    for name in api.receipt["artifacts"].values():
        assert (tmp_path / "new" / name).read_bytes() == (tmp_path / "api" / name).read_bytes()


def test_reit_failure_isolated_from_legacy_json_writer(tmp_path, monkeypatch, capsys):
    def fail(*args):
        print("provider diagnostic")
        raise ReitError("source_unavailable", "受控错误")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("xborder.autoprovider.resolve_target", fail)
    assert cli.main(["export", "508091", *BASE[1:]]) == 1
    captured = capsys.readouterr()
    result = receipt(captured.out)
    assert "provider diagnostic" in captured.err
    assert result["error_code"] == "calculation_error" and not result["published"]
    assert "Traceback" not in result["message"] and not list(tmp_path.iterdir())
