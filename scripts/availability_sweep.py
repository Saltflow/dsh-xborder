"""Run the real report CLI and retain failures alongside JSON/Markdown evidence."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from xborder.universe import COMPANIES

ROOT = Path(__file__).resolve().parents[1]
REQUESTED = "601088 601898 601225 0883 0857 600036 000001 D05.SI 8306.T 600519 000858 600809 0291.HK KO 601319 000333 003816 300394 09999 0388 0700 600938 601988 601398 601939 601288 601818".split()


def run(symbol, output):
    stem = output / symbol
    command = [sys.executable, "-X", "utf8", "-m", "xborder", "report", symbol,
               "--out", str(stem.with_suffix(stem.suffix + ".md")),
               "--json", str(stem.with_suffix(stem.suffix + ".json"))]
    started = datetime.now(timezone.utc).isoformat()
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=900)
        stdout, stderr, code = result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired as error:
        stdout, stderr, code = error.stdout or b"", (error.stderr or b"") + b"\nCLI timeout after 900s", 124
    Path(str(stem) + ".stdout").write_bytes(stdout)
    Path(str(stem) + ".stderr").write_bytes(stderr)
    record = dict(symbol=symbol, started=started, finished=datetime.now(timezone.utc).isoformat(),
                  command=command, exit_code=code)
    path = Path(str(stem) + ".json")
    if code == 0 and path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        target = data["target"]
        market = "HK" if target["company"].endswith(".HK") else "A" if target["company"].endswith((".SS", ".SZ")) else "SG" if target["company"].endswith(".SI") else "JP" if target["company"].endswith(".T") else "US"
        model = data.get("driver_model") or {}
        price = (data.get("valuations", {}).get("base") or {}).get("hurdle_prices_quote", {}).get("0.07")
        caveats = data.get("caveats", [])
        reasons = list(dict.fromkeys([str(c.get("user_text") or c.get("reason")) for c in caveats
                                     if c.get("action") == "pause_valuation" or c.get("severity") == "error"]))
        if model.get("reason"):
            reasons.insert(0, model["reason"])
        record.update(name=target["name"], market=market, price=price,
                      status="出价" if price is not None else "暂停", reasons=reasons,
                      caveats=len(caveats), model_status=model.get("status"))
    else:
        record.update(status="运行失败", price=None, reasons=[stderr.decode("utf-8", errors="replace")], caveats=None)
    Path(str(stem) + ".receipt.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: record.get(k) for k in ("symbol", "status", "price", "caveats", "exit_code")}, ensure_ascii=False), flush=True)
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--symbols", nargs="+")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    symbols = args.symbols or list(REQUESTED)
    # Preserve the user's spelling while adding any built-in securities not covered.
    if not args.symbols:
        for key in COMPANIES:
            if key.split(".")[0] not in {s.split(".")[0] for s in symbols}:
                symbols.append(key)
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(lambda symbol: run(symbol, args.output.resolve()), symbols))
    (args.output / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
