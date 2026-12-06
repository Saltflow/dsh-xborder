"""Configuration overrides must change replay behavior and remain visible."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from xborder.portfolio import replay
from xborder.portfolio_data import DEFAULT_PORTFOLIO, Ineligible, configure_portfolio, load_portfolio
from tests.test_portfolio import action, fixture


def custom_config(tmp_path):
    config = load_portfolio(DEFAULT_PORTFOLIO)
    config.update(name="测试组合", description="合成测试配置", initial_capital=20000,
                  dividend_withdrawal_fraction=0.25)
    config["securities"] = {"01088": dict(config["securities"]["01088"], weight=1., lot=10)}
    path = tmp_path / "custom.yaml"
    path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    return path, config


def test_override_changes_capital_weights_and_actual_dividend_withdrawal(tmp_path, monkeypatch):
    path, config = custom_config(tmp_path)
    monkeypatch.setenv("XBORDER_PORTFOLIO_CONFIG", str(path))
    try:
        configure_portfolio()
        bundle = fixture("2016-07-01", "2017-01-05")
        bundle["actions"] = [action(symbol="01088")]
        result = replay(bundle, "2016-07-01", "2017-01-05")
        summary = result["summary"]
        assert summary["capital"] == config["initial_capital"]
        assert summary["weights"] == {"01088": 1.}
        assert summary["portfolio_name"] == config["name"]
        assert summary["portfolio_note"] == config["description"]
        assert summary["dividend_withdrawal_fraction"] == 0.25
        assert summary["withdrawals"] > 0
        assert summary["withdrawals"] == pytest.approx(
            (summary["dividend_cash_received"] - summary["dividend_tax_paid"]) * 0.25)
    finally:
        configure_portfolio(DEFAULT_PORTFOLIO)


@pytest.mark.parametrize("field,value", [
    ("initial_capital", 0), ("initial_capital", float("nan")),
    ("dividend_withdrawal_fraction", 1.1), ("dividend_withdrawal_fraction", True),
    ("securities", {}), ("name", ""),
])
def test_invalid_config_rejected(tmp_path, field, value):
    path, config = custom_config(tmp_path)
    config[field] = value
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(Ineligible, match="portfolio config"):
        load_portfolio(path)


@pytest.mark.parametrize("field,value", [("weight", 0.5), ("lot", 1.5), ("market", "unknown"), ("listed", "invalid")])
def test_invalid_security_rejected(tmp_path, field, value):
    path, config = custom_config(tmp_path)
    config["securities"]["01088"][field] = value
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(Ineligible):
        load_portfolio(path)


@pytest.mark.parametrize("mode", ["default", "environment", "cli", "missing", "malformed"])
def test_cli_selection_and_failure_without_silent_fallback(tmp_path, mode):
    path, config = custom_config(tmp_path)
    output = tmp_path / "output"
    env = dict(os.environ, PYTHONPATH=str(DEFAULT_PORTFOLIO.parents[1]), PYTHONUTF8="1")
    env.pop("XBORDER_PORTFOLIO_CONFIG", None)
    args = [sys.executable, "-m", "xborder.portfolio_report", "--out", str(output)]
    if mode == "environment":
        env["XBORDER_PORTFOLIO_CONFIG"] = str(path)
    elif mode in {"cli", "missing", "malformed"}:
        env["XBORDER_PORTFOLIO_CONFIG"] = str(tmp_path / "missing.yaml")
        if mode != "missing":
            args += ["--portfolio-config", str(path)]
        if mode == "malformed":
            path.write_text("securities: [", encoding="utf-8")
    result = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 2  # Invalid config or explicitly unavailable market evidence.
    if mode in {"missing", "malformed"}:
        assert "portfolio config" in result.stderr
        assert not output.exists()
        return
    expected = load_portfolio(DEFAULT_PORTFOLIO) if mode == "default" else config
    manifest = json.loads((output / "portfolio_manifest.json").read_text(encoding="utf-8"))
    report = (output / "portfolio_review.md").read_text(encoding="utf-8")
    assert manifest["portfolio_config"] == expected
    assert manifest["securities"] == expected["securities"]
    assert manifest["initial_capital"] == expected["initial_capital"]
    assert expected["name"] in report and expected["description"] in report
    assert expected["description"] in result.stdout
    assert f'{expected["dividend_withdrawal_fraction"]:.2%}' in report
