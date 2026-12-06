"""Evidence tools must require explicit local inputs before running probes."""
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "docs" / "llm"
CASES = [
    ("audit_probes_20261112.py", "--input-dir", "XBORDER_AUDIT_INPUT_DIR", "maotai.json"),
    ("debt_trial_20261205.py", "--evidence-dir", "XBORDER_DEBT_EVIDENCE_DIR", "results.json"),
]


@pytest.mark.parametrize("script,flag,variable,filename", CASES)
def test_missing_configuration_fails_before_calculation(script, flag, variable, filename):
    env = dict(os.environ)
    env.pop(variable, None)
    result = subprocess.run(
        [sys.executable, str(TOOLS / script)], env=env, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert flag in result.stderr and variable in result.stderr
    assert "no default evidence directory" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("script,flag,variable,filename", CASES)
@pytest.mark.parametrize("via_cli", [False, True])
def test_explicit_missing_evidence_is_reported(tmp_path, script, flag, variable, filename, via_cli):
    selected = tmp_path / "chosen evidence"
    selected.mkdir()
    env = {**os.environ, variable: str(tmp_path / "unused" if via_cli else selected)}
    args = [flag, str(selected)] if via_cli else []
    result = subprocess.run(
        [sys.executable, str(TOOLS / script), *args], env=env, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert "missing evidence file" in result.stderr
    assert str(selected) in result.stderr and filename in result.stderr
    assert "Traceback" not in result.stderr


def test_debt_evidence_directory_accepts_complete_layout(tmp_path, monkeypatch):
    for name in ("roic_parent_20261205", "roic_debt_20261205"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "results.json").write_text("{}", encoding="utf-8")
    for phase in ("before", "after"):
        (tmp_path / "debt_trial_20261205" / phase).mkdir(parents=True)
    parse = runpy.run_path(str(TOOLS / "debt_trial_20261205.py"))["evidence_dir"]
    monkeypatch.setenv("XBORDER_DEBT_EVIDENCE_DIR", str(tmp_path))
    assert parse([]) == tmp_path.resolve()
    monkeypatch.setenv("XBORDER_DEBT_EVIDENCE_DIR", str(tmp_path / "unused"))
    assert parse(["--evidence-dir", str(tmp_path)]) == tmp_path.resolve()
