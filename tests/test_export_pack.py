"""Run the actual private npm archive without the checkout's editable import path."""

import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from tests.test_export_common import inputs

ROOT = Path(__file__).resolve().parents[1]


def unpack(tmp_path):
    if "XBORDER_TEST_TARBALL" in os.environ:
        archive = Path(os.environ["XBORDER_TEST_TARBALL"])
    else:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        subprocess.run([npm, "pack", "--workspaces=false", "--pack-destination", str(tmp_path)],
                       cwd=ROOT, check=True, capture_output=True, timeout=90,
                       env=dict(os.environ, npm_config_offline="true",
                                npm_config_cache=str(tmp_path / "npm-cache")))
        archive, = tmp_path.glob("*.tgz")
    with tarfile.open(archive, "r:gz") as package:
        names = package.getnames()
        assert len(names) == len(set(names))
        required = ["requirements.txt", "xborder/export.py", "xborder/export_contract.py",
                    "xborder/export_publish.py", "xborder/export_profile.py", "xborder/cli.py"]
        assert {"package/engine/" + name for name in required} <= set(names)
        for member in package:
            parts = Path(member.name).parts
            assert member.isfile() and parts[0] == "package" and "\\" not in member.name
            assert not {"..", "docs", "tests", "fixtures"}.intersection(parts)
            file = tmp_path / member.name
            assert file.resolve().is_relative_to(tmp_path.resolve())
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(package.extractfile(member).read())
    return tmp_path / "package" / "engine"


# Installed .pth files may add the source engine even when PYTHONPATH was cleared.
GUARD = """
import sys
from pathlib import Path
root = Path.cwd()
sys.path[:] = [p for p in sys.path if not (Path(p) / "xborder").exists()]
sys.path.insert(0, str(root))
def guard(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        (root.parent / "network").touch()
        raise RuntimeError("network prohibited in archive test")
sys.addaudithook(guard)
sys.archive_guard = True
"""

PROBE = """
import json, sys
from pathlib import Path
from unittest.mock import patch
from xborder import __version__, export, export_contract, export_publish
from xborder.identity import known_company

assert sys.archive_guard
export_contract.export_validator()
data, report = json.load(sys.stdin)
data["engine_version"] = __version__
def run(name):
    req = export.ExportRequest("01088", name + "/envelope.json", name + "/report.md", offline=True)
    return export.export(req)
with patch("xborder.autoprovider.resolve_target", return_value=(known_company("01088"), [])), \
     patch("xborder.pipeline.build_bundle", return_value=object()), \
     patch("xborder.cli._bundle_json", return_value=data), \
     patch("xborder.report.render_report", return_value=report):
    result = run("受控导出")
    assert result.exit_code == 0 and result.receipt["published"], result
    with patch.dict(sys.modules, {"jsonschema": None}):
        missing = run("missing")
        assert missing.exit_code == 1 and missing.receipt["error_code"] == "dependency_error"
        assert not Path("missing").exists()
for name, mod in sys.modules.items():
    if name == "xborder" or name.startswith("xborder."):
        assert Path(mod.__file__).resolve().is_relative_to(Path.cwd() / "xborder"), name
print(export.__file__)
"""


def test_real_archive_offline(tmp_path):
    engine = unpack(tmp_path)
    (tmp_path / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(tmp_path), PYTHONNOUSERSITE="1",
               XBORDER_CACHE_DIR=str(tmp_path / "cache"))

    def run(*args, data=None):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=engine, env=env,
                              input=data, capture_output=True, timeout=60)

    help_text = run("-m", "xborder", "export", "--help")
    assert help_text.returncode == 0 and b"usage: xborder export" in help_text.stdout
    caps = run("-m", "xborder", "export-capabilities")
    assert caps.returncode == 0 and set(json.loads(caps.stdout)["schemas"]) == {"xborder.profile/1", "xborder.export/2"}
    invalid = run("-m", "xborder", "export")
    assert invalid.returncode == 2 and len(invalid.stdout.splitlines()) == 1
    assert json.loads(invalid.stdout)["error_code"] == "invalid_request"
    case = inputs()
    data = json.dumps([case["raw"], case["markdown"].decode()]).encode()
    probe = run("-c", PROBE, data=data)
    assert probe.returncode == 0, probe.stderr.decode("utf-8")
    assert Path(probe.stdout.decode("utf-8").strip()) == engine / "xborder" / "export.py"
    assert not (engine.parent / "network").exists()
    assert {p.name for p in (engine / "受控导出").iterdir()} == {"envelope.json", "report.md", "bundle.json"}
