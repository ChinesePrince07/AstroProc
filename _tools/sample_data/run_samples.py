#!/usr/bin/env python3
"""Run the tools on the sample library (make it first with make_sample_data.py, or use the one in
the repository). Your own gear and site files are NOT used: the run takes sample_gear.json and
sample_site.json from this folder, so it behaves the same on every computer.

    python sample_data/run_samples.py                    # every tool
    python sample_data/run_samples.py --only eclipseproc,cometproc
    python sample_data/run_samples.py --library D:\\Sample\\library

Each tool runs with its own .venv if it has one (after the one-click setup), else with this Python,
which then needs every tool's requirements. Results go to <library>\\_processed\\<object>\\<date>...
in a new, stamped folder each time; nothing is overwritten. astroplan's plans go to
<library>\\_processed\\_plans: the watch list in sample_astroplan.json for the nights from
10 January 2026, the eclipses of 2026, and a shooting plan for the sample eclipse.

cometproc and astroplan ask JPL Horizons (internet) for the comet's and the planets' positions the
first time; the answers are kept in <library>\\_processed\\_calibration.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ECLIPSE_SITE = (64.1417, -21.9266, 75)          # Hallgrimskirkja, Reykjavik (sample_eclipse.SITE)
TOOLS = ["deepskyproc", "planetproc", "solarproc", "lunarproc", "eclipseproc", "cometproc", "astroplan"]


def commands(tool: str, lib: Path) -> list[list[str]]:
    """The command lines (after `python -m <tool>`) a tool runs on the sample library."""
    if tool != "astroplan":
        return [["run", "--root", str(lib)]]
    cfg = ["--root", str(lib), "--config", str(HERE / "sample_astroplan.json")]
    return [["run", "--start", "2026-01-10", *cfg],                       # the watch list
            ["eclipses", "--start", "2026-01-01", "--months", "12", *cfg],
            ["shoot", "--date", "2026-08-12", "--site", "{},{},{}".format(*ECLIPSE_SITE),
             "--gear", "Sample eclipse", *cfg]]                            # a plan for the sample eclipse


def python_for(tool: str) -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = ROOT / tool / rel
        if p.is_file():
            return str(p)
    return sys.executable


def sample_env() -> dict:
    """The tools' environment for a sample run: the sample's own gear and site files, from this folder, wherever
    the library is (--library may be a copy elsewhere)."""
    return dict(os.environ, ASTRO_GEAR=str(HERE / "sample_gear.json"), ASTRO_SITE=str(HERE / "sample_site.json"),
                PYTHONUTF8="1")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--library", default=str(HERE / "library"))
    ap.add_argument("--only", default=",".join(TOOLS), help="comma-separated tools")
    a = ap.parse_args()
    lib = Path(a.library).resolve()
    if not lib.is_dir():
        print(f"No sample library at {lib}: run  python sample_data/make_sample_data.py  first.")
        return 2
    env = sample_env()
    failed = []
    for tool in [t.strip() for t in a.only.split(",") if t.strip()]:
        if tool not in TOOLS:
            print(f"unknown tool {tool!r} (choose from {', '.join(TOOLS)})")
            return 2
        for argv in commands(tool, lib):
            print(f"\n=== {tool} {argv[0]} ===", flush=True)
            code = subprocess.call([python_for(tool), "-m", tool, *argv], cwd=ROOT / tool, env=env)
            if code != 0:
                failed.append(f"{tool} {argv[0]} (exit {code})")
    print()
    if failed:
        print("Did not finish: " + ", ".join(failed))
        return 1
    print(f"Done. Results are in {lib / '_processed'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
