"""Run the packaged XBorder CLI from the caller's working directory."""
import os
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    pointer = root / "dev-source.txt"
    if pointer.is_file():
        root = Path(pointer.read_text(encoding="utf-8"))
    sys.path.insert(0, str(root / "engine"))
    os.environ.setdefault("XBORDER_CACHE_DIR", str(Path.home() / ".cache" / "xborder-research"))
    from xborder.cli import main as engine_main

    return engine_main()


if __name__ == "__main__":
    raise SystemExit(main())
