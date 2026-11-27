"""Verify that the installed Codex layout carries the shared engine and UI."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path


def test_codex_plugin_layout_and_entrypoint(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("codex_build", root / "scripts/build_codex_plugin.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    monkeypatch.setattr(builder, "bundle_react", lambda vendor: vendor.mkdir())
    market = builder.build(tmp_path / "marketplace")
    catalog = json.loads((market / ".agents/plugins/marketplace.json").read_text("utf-8"))
    entry, = catalog["plugins"]
    plugin = market / entry["source"]["path"]
    manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text("utf-8"))
    assert manifest["name"] == entry["name"]
    assert (plugin / manifest["skills"] / "research/SKILL.md").is_file()
    for path in ("index.js", "client.js", "engine/data/industry_kpis.yaml", "engine/data/mineral_kpis.yaml", "engine/data/valuation_fx.yaml",
                 "engine/xborder/valuation.py"):
        assert (plugin / path).read_bytes() == (root / path).read_bytes()
    assert not (plugin / "engine/data/cache").exists()
    output = subprocess.check_output([sys.executable, plugin / "run.py", "list"], cwd=tmp_path)
    assert b"Companies:" in output
    assert not (plugin / "dev-source.txt").exists()
    dev = builder.build(tmp_path / "dev-market", dev=True) / entry["source"]["path"]
    assert Path((dev / "dev-source.txt").read_text("utf-8")) == root
    assert json.loads((dev / ".codex-plugin/plugin.json").read_text("utf-8"))["version"].endswith("-dev.1")
