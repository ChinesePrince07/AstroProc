#!/usr/bin/env python3
"""Run the tools on the sample library (make it first with make_sample_data.py, or use the one in
the repository). Your own gear and site files are NOT used: the run takes sample_gear.json and
sample_site.json from this folder, so it behaves the same on every computer.

    python sample_data/run_samples.py                    # all four tools
    python sample_data/run_samples.py --only lunarproc,solarproc
    python sample_data/run_samples.py --library D:\\Sample\\library

Each tool runs with its own .venv if it has one (after the one-click setup), else with this Python,
which then needs every tool's requirements. Results go to <library>\\_processed\\<object>\\<date>...
in a new, stamped folder each time; nothing is overwritten.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOOLS = ["deepskyproc", "planetproc", "solarproc", "lunarproc"]


def python_for(tool: str) -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = ROOT / tool / rel
        if p.is_file():
            return str(p)
    return sys.executable


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--library", default=str(HERE / "library"))
    ap.add_argument("--only", default=",".join(TOOLS), help="comma-separated tools")
    a = ap.parse_args()
    lib = Path(a.library).resolve()
    if not lib.is_dir():
        print(f"No sample library at {lib}: run  python sample_data/make_sample_data.py  first.")
        return 2
    env = dict(os.environ, ASTRO_GEAR=str(lib.parent / "sample_gear.json"), ASTRO_SITE=str(lib.parent / "sample_site.json"),
               PYTHONUTF8="1")
    failed = []
    for tool in [t.strip() for t in a.only.split(",") if t.strip()]:
        if tool not in TOOLS:
            print(f"unknown tool {tool!r} (choose from {', '.join(TOOLS)})")
            return 2
        print(f"\n=== {tool} ===", flush=True)
        code = subprocess.call([python_for(tool), "-m", tool, "run", "--root", str(lib)], cwd=ROOT / tool, env=env)
        if code != 0:
            failed.append(f"{tool} (exit {code})")
    print()
    if failed:
        print("Did not finish: " + ", ".join(failed))
        return 1
    print(f"Done. Results are in {lib / '_processed'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
