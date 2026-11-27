"""Assemble an installable local Codex marketplace from shared release sources."""
import argparse
import base64
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Official npm release tarballs; bundle only UMD runtime and MIT licenses.
REACT_VERSION = "18.3.1"
INTEGRITY = {
    "react": "wS+hAgJShR0KhEvPJArfuPVN1+Hz1t0Y6n5jLrGQbkb4urgPE/0Rve+1kMB1v/oWgHgm4WIcV+i7F2pTVj+2iQ==",
    "react-dom": "5m4nQKp+rZRb09LNH59GM4BxTh9251/ylbKIbpe7TpGxfJ+9kv6BLkLBXIjjspbgbnIBNqlI23tRnTWT0snUIw==",
}


def bundle_react(vendor: Path) -> None:
    vendor.mkdir()
    for name, integrity in INTEGRITY.items():
        url = f"https://registry.npmjs.org/{name}/-/{name}-{REACT_VERSION}.tgz"
        with urllib.request.urlopen(url, timeout=40) as response:
            content = response.read()
        if hashlib.sha512(content).digest() != base64.b64decode(integrity):
            raise ValueError(f"{name} archive checksum mismatch")
        with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as archive:
            for member, dest in [
                (f"umd/{name}.production.min.js", f"{name}.js"),
                ("LICENSE", f"{name}.LICENSE"),
            ]:
                with archive.extractfile(f"package/{member}") as source:
                    (vendor / dest).write_bytes(source.read())


def build(out: Path, *, dev: bool = False) -> Path:
    out = out.resolve()
    if out.exists():
        raise FileExistsError(f"Choose a new output directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "marketplace"
        plugin = stage / "plugins" / "xborder"
        catalog = stage / ".agents" / "plugins"
        catalog.mkdir(parents=True)
        shutil.copy2(ROOT / "codex/marketplace.json", catalog)
        for base, patterns in [
            (ROOT, ["index.js", "client.js", "LICENSE", "engine/requirements.txt",
                    "engine/xborder/**/*.py", "engine/data/*_kpis.yaml", "engine/data/valuation_fx.yaml",
                    "engine/data/events/*.yaml", "engine/data/manual/*.csv"]),
            (ROOT / "codex", [".codex-plugin/plugin.json", "skills/research/SKILL.md",
                              "run.py", "workbench.mjs", "bootstrap.js"]),
        ]:
            for pattern in patterns:
                for source in base.glob(pattern):
                    dest = plugin / source.relative_to(base)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, dest)
        (plugin / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
        if dev:
            (plugin / "dev-source.txt").write_text(str(ROOT), encoding="utf-8")
            manifest = plugin / ".codex-plugin/plugin.json"
            metadata = json.loads(manifest.read_text("utf-8"))
            metadata["version"] += "-dev.1"
            manifest.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        bundle_react(plugin / "vendor")
        stage.rename(out)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist/codex-marketplace")
    parser.add_argument("--dev", action="store_true", help="run shared code from this checkout")
    args = parser.parse_args()
    print(build(args.out, dev=args.dev))
