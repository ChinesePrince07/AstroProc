#!/usr/bin/env python3
"""Run every tool's tests with one command.

    python run_all_tests.py                 all suites
    python run_all_tests.py --quick         skip the slow end-to-end runs (a few minutes each)
    python run_all_tests.py --only cometproc,astrocore
    python run_all_tests.py --install-pytest    add pytest to a tool's Python where it's missing
    python run_all_tests.py --python C:\\path\\to\\python.exe   one Python for everything

Put this file in _tools (next to astrocore, deepskyproc, cometproc, astroplan, planetproc,
solarproc, lunarproc, eclipseproc, astrogui). Each suite runs
with its tool's own Python, chosen the way AstroProc and the .bat files choose it: the tool's
.venv, else (astrocore, which has no .venv) a sibling tool's .venv, else the system Python.
Nothing here needs more than the standard library; the suites themselves need their tool's
packages, and the astrocore, cometproc and astroplan suites need pytest.

Logs go to _tools/_test_logs/<date-time>/<suite>.log. Exit code 0 when everything passed.
Works on Windows, macOS and Linux.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"

# name, folder, steps: (label, args after the Python, needs pytest, slow)
SUITES = [
    ("astrocore", "astrocore", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False)]),
    ("deepskyproc", "deepskyproc", [("unit checks", ["tests/unit_check.py"], False, False),
                                    ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True),
                                    ("FITS/JPEG/video inputs", ["tests/inputs_check.py"], False, True),
                                    ("gear check", ["tests/gear_check.py"], False, True)]),
    ("cometproc", "cometproc", [("unit tests", ["-m", "pytest", "-q", "tests", "--ignore=tests/test_synthetic.py"],
                                 True, False),
                                ("end-to-end (synthetic)", ["-m", "pytest", "-q", "tests/test_synthetic.py"], True, True)]),
    ("astroplan", "astroplan", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False)]),
    ("planetproc", "planetproc", [("unit tests", ["-m", "pytest", "-q", "tests", "--ignore=tests/test_combine.py"],
                                   True, False),
                                  ("combined results", ["-m", "pytest", "-q", "tests/test_combine.py"], True, True),
                                  ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True)]),
    ("sample_data", "sample_data", [("sample library builds", ["-m", "pytest", "-q", "test_sample_data.py"], True, False)]),
    ("dev", "dev", [("comparison tool and packaging", ["-m", "pytest", "-q", "tests"], True, False)]),
    ("solarproc", "solarproc", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False),
                                ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True)]),
    ("lunarproc", "lunarproc", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False),
                                ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True)]),
    ("eclipseproc", "eclipseproc", [("ephemeris", ["tests/ephem_check.py"], False, False),
                                    ("interface", ["tests/interface_check.py"], False, False),
                                    ("calibration", ["tests/calibration_check.py"], False, False),
                                    ("phase composite", ["tests/composite_check.py"], False, False),
                                    ("phase groups", ["tests/phase_groups_check.py"], False, False),
                                    ("solar sessions by date", ["tests/solar_date_check.py"], False, False),
                                    ("float32 retry work arrays", ["tests/retry_precision_check.py"], False, False),
                                    ("HDR corona", ["tests/hdr_check.py"], False, True),
                                    ("timelapse", ["tests/timelapse_check.py"], False, True),
                                    ("annular eclipse", ["tests/annular_check.py"], False, True),
                                    ("lunar eclipse", ["tests/lunar_check.py"], False, True),
                                    ("gear check", ["tests/gear_check.py"], False, True),
                                    ("site from GPS", ["tests/site_gps_check.py"], False, True),
                                    ("saved sites from GPS", ["tests/site_saved_check.py"], False, True),
                                    ("eclipse type from frames", ["tests/eclipse_type_check.py"], False, False),
                                    ("mirroring check", ["tests/mirror_check.py"], False, True),
                                    ("mixed dates in a folder", ["tests/mixed_dates_check.py"], False, True),
                                    ("focal length per frame", ["tests/frame_focal_check.py"], False, True),
                                    ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True),
                                    ("end-to-end (realistic)", ["tests/realistic_check.py"], False, True)]),
    ("astrogui", "astrogui", [("core checks", ["tests/core_check.py"], False, False),
                              ("window checks", ["tests/ui_smoke.py"], False, False),
                              ("whole window (real Qt)", ["tests/window_check.py"], False, False),
                              ("gear in Results", ["tests/gearinfo_check.py"], False, False),
                              ("rename migration", ["tests/rename_check.py"], False, False),
                              ("Help documents and links", ["tests/help_check.py"], False, False),
                              ("window fits the screen", ["tests/fit_check.py"], False, False),
                              ("Planner tab (real Qt)", ["tests/planner_check.py"], False, False),
                              ("Gear tab (real Qt)", ["tests/gear_check.py"], False, False),
                              ("Site tab", ["tests/site_check.py"], False, False),
                              ("wheel over fields (real Qt)", ["tests/wheel_check.py"], False, False),
                              ("log keeps lines (real Qt)", ["tests/log_check.py"], False, False),
                              ("setup launcher", ["tests/launcher_check.py"], False, False),
                              ("setup builds the program", ["tests/exe_check.py"], False, False),
                              ("a downloaded release sets up its tools", ["tests/release_check.py"], False, False),
                              ("outputs easy to find", ["tests/results_check.py"], False, False),
                              ("optics history (real Qt)", ["tests/history_check.py"], False, False),
                              ("one photo library (real Qt)", ["tests/library_check.py"], False, False),
                              ("setup check (doctor)", ["tests/doctor_check.py"], False, False),
                              ("bug-report bundle", ["tests/bundle_check.py"], False, False),
                              ("adjustable columns (real Qt)", ["tests/columns_check.py"], False, False),
                              ("Framing picture resizes (real Qt)", ["tests/framing_resize_check.py"], False, False),
                              ("UI polish: fits, idle panel, UI scale (real Qt)", ["tests/polish_check.py"], False,
                               False),
                              ("icons and empty views (real Qt)", ["tests/look_check.py"], False, False),
                              ("GUI audit fixes (real Qt)", ["tests/audit_check.py"], False, False),
                              ("greyed out: what doesn't apply (real Qt)", ["tests/grey_check.py"], False, False),
                              ("first-run tour and the sample run (real Qt)", ["tests/tour_check.py"], False, False)]),
]
# suites whose tests rely on fork(): they run on Linux/macOS (and on GitHub), not on Windows.
# None at present (eclipseproc's tests start fresh workers on every system).
POSIX_ONLY: set[str] = set()
# astrocore has no .venv of its own: borrow one of the tools built on it
BORROW = {"astrocore": ["deepskyproc", "cometproc"], "sample_data": ["planetproc", "deepskyproc"],
          "dev": ["deepskyproc", "planetproc"]}
# test files that run inside another one, so no step names them
RUN_BY_ANOTHER = {"cometproc/tests/synthetic_check.py": "tests/test_synthetic.py loads it"}


def unlisted_tests() -> list[str]:
    """Test files (test_*.py, *_check.py) that no step of SUITES runs, as 'folder/path'.

    A step covers a file when it names it, or when it runs pytest on the whole tests folder (which
    collects test_*.py, not the *_check.py scripts). This is how three finished tests went unrun
    for a while: planetproc and the sample data list their files one by one."""
    out = []
    for _name, sub, steps in SUITES:
        base = HERE / sub
        named = {a for _, args, _, _ in steps for a in args}
        whole_folder = any(a == "tests" for a in named)
        found = []
        for d in (base / "tests", base):
            if d.is_dir():
                found += [f for f in d.iterdir() if f.suffix == ".py" and
                          (f.name.startswith("test_") or f.name.endswith("_check.py"))]
        for f in sorted(set(found)):
            rel = f.relative_to(base).as_posix()
            if rel in named or f"{sub}/{rel}" in RUN_BY_ANOTHER:
                continue
            if whole_folder and f.name.startswith("test_") and f.parent.name == "tests":
                continue
            out.append(f"{sub}/{rel}")
    return out


def venv_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def _runs(argv: list[str]) -> bool:
    try:
        return subprocess.run(argv + ["-c", "import sys"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def system_python() -> list[str]:
    if WINDOWS:
        py = shutil.which("py")
        if py:
            for ver in ("-3.13", "-3.12", "-3.11", "-3.10", "-3"):
                if _runs([py, ver]):
                    return [py, ver]
        for name in ("python", "python3"):
            exe = shutil.which(name)
            if exe and "WindowsApps" not in exe and _runs([exe]):
                return [exe]
    return [sys.executable]


def python_for(name: str, folder: Path, override: str | None) -> tuple[list[str], str]:
    if override:
        return [override], "--python"
    vp = venv_python(folder)
    if vp.exists():
        return [str(vp)], f"{folder.name}/.venv"
    for other in BORROW.get(name, []):
        vp = venv_python(HERE / other)
        if vp.exists():
            return [str(vp)], f"{other}/.venv"
    py = system_python()
    return py, " ".join([Path(py[0]).name] + py[1:])


def missing_requirements(py: list[str], folder: Path) -> list[str]:
    """Packages from the tool's requirements.txt that this Python hasn't installed."""
    try:
        lines = (folder / "requirements.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    dists = []
    for ln in lines:
        ln = ln.split("#", 1)[0].strip()
        if ln and not ln.startswith("-"):
            dist = re.split(r"[<>=!~;\[ ]", ln, maxsplit=1)[0].strip()
            if dist:
                dists.append(dist)
    dists = list(dict.fromkeys(dists))     # once each: a name repeats with different markers
    if not dists:
        return []
    code = ("import sys; from importlib.metadata import version, PackageNotFoundError\n"
            "def has(d):\n"
            "    try: version(d); return True\n"
            "    except PackageNotFoundError: return False\n"
            "print(' '.join(d for d in sys.argv[1:] if not has(d)))")
    try:
        r = subprocess.run(py + ["-c", code] + dists, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    return r.stdout.split() if r.returncode == 0 else []


def has_pytest(py: list[str]) -> bool:
    return subprocess.run(py + ["-c", "import pytest"], capture_output=True).returncode == 0


def summary_line(text: str) -> str:
    """The line that says how it went: pytest's 'N passed ...' or a check script's last line."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if re.search(r"\b\d+ (passed|failed|error)", ln):
            return ln.strip("= ")
    return lines[-1] if lines else "(no output)"


def skips_in(text: str) -> list[str]:
    """What a step left out: each check script's 'SKIP: reason' lines, and pytest's 'N skipped'.

    A check that can't do its work (no PySide6, no astroplan environment, no sample library) says
    so on a line starting 'SKIP:' and exits 0; counted as passed, a broken install would look green."""
    out = [ln.strip()[5:].strip() for ln in text.splitlines() if ln.strip().startswith("SKIP:")]
    for ln in reversed([ln for ln in text.splitlines() if ln.strip()]):
        m = re.search(r"\b(\d+) skipped\b", ln)
        if m and re.search(r"\b\d+ (passed|failed|error)", ln):
            out.append(f"{m.group(1)} pytest test{'s' if m.group(1) != '1' else ''} skipped (pytest -rs says why)")
            break
    return out


def run_step(py: list[str], args: list[str], cwd: Path, log: Path, env: dict) -> tuple[int, str, float]:
    t0 = time.time()
    with open(log, "a", encoding="utf-8", errors="replace") as fh:
        fh.write(f"$ {' '.join(py + args)}   (in {cwd})\n")
        fh.flush()
        p = subprocess.run(py + args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace")
        fh.write(p.stdout)
        fh.write(f"\n[exit {p.returncode}]\n\n")
    return p.returncode, p.stdout, time.time() - t0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run every tool's tests.")
    ap.add_argument("--quick", action="store_true", help="skip the slow end-to-end runs")
    ap.add_argument("--only", default="", help="comma-separated suites: " + ", ".join(s[0] for s in SUITES))
    ap.add_argument("--python", default=None, help="use this Python for every suite")
    ap.add_argument("--install-pytest", action="store_true", help="pip install pytest where it's missing")
    ap.add_argument("--allow-skips", action="store_true",
                    help="exit 0 even when checks skipped part of their work (they are still listed)")
    args = ap.parse_args(argv)
    if args.python and os.sep in args.python.replace("/", os.sep) and Path(args.python).exists():
        args.python = os.path.abspath(args.python)   # each suite runs in its own folder (not resolve(): a venv's python is a link)

    only = {s.strip().lower() for s in args.only.split(",") if s.strip()}
    unknown = only - {s[0] for s in SUITES}
    if unknown:
        print(f"unknown suite(s): {', '.join(sorted(unknown))}")
        return 2
    logs = HERE / "_test_logs" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", ASTROCORE_PATH=str(HERE / "astrocore"),
               QT_QPA_PLATFORM="offscreen", ASTROGUI_NO_OPEN="1")
    env.setdefault("OMP_NUM_THREADS", "2")
    if WINDOWS:     # offscreen Qt finds no fonts by itself there (astrogui/tests/realfonts.py)
        env.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    # the tests never read the observing site on this computer (_tools\astro_site.json)
    env["ASTRO_SITE"] = str(logs / "no_astro_site.json")
    if args.quick:
        env["ASTRO_TESTS_QUICK"] = "1"    # tests may try fewer cases (cometproc's unrelated fields)

    results = []          # (suite, step, status, detail, seconds)
    if not only:
        loose = unlisted_tests()
        if loose:
            results.append(("runner", "every test listed", "FAILED", "not run by any step: " + ", ".join(loose), 0.0))
            print("\n== runner   FAILED: test files no step runs (add them to SUITES): " + ", ".join(loose))
    for name, sub, steps in SUITES:
        if only and name not in only:
            continue
        folder = HERE / sub
        if not folder.is_dir():
            results.append((name, "", "missing", f"no folder {folder}", 0.0))
            continue
        if WINDOWS and name in POSIX_ONLY:
            results.append((name, "", "skipped", "Linux/macOS only (runs on GitHub)", 0.0))
            print(f"\n== {name}   skipped: its tests need Linux or macOS (GitHub runs them)")
            continue
        py, where = python_for(name, folder, args.python)
        print(f"\n== {name}   (Python: {where})")
        if not args.python and "/.venv" not in where:
            gone = missing_requirements(py, folder)
            if gone:
                fix = ("setup.bat" if WINDOWS else "setup.command (or ./setup.sh)" if sys.platform == "darwin"
                       else "./setup.sh")
                detail = f"no .venv, and {where} lacks {', '.join(gone)}: run {fix} in the AstroProc folder (above _tools) to set up every tool"
                results.append((name, "", "not run", detail, 0.0))
                print(f"   NOT RUN: {detail}")
                continue
        log = logs / f"{name}.log"
        for label, step_args, needs_pytest, slow in steps:
            if slow and args.quick:
                results.append((name, label, "skipped", "--quick", 0.0))
                print(f"   {label:<24} skipped (--quick)")
                continue
            if needs_pytest and not has_pytest(py):
                if args.install_pytest:
                    print(f"   installing pytest into {where} ...")
                    subprocess.run(py + ["-m", "pip", "install", "-q", "pytest"], env=env)
                if not has_pytest(py):
                    cmd = " ".join(f'"{a}"' if " " in a else a for a in py) + " -m pip install pytest"
                    results.append((name, label, "not run", f"pytest missing: {cmd}  (or --install-pytest)", 0.0))
                    print(f"   {label:<24} NOT RUN: pytest isn't installed for {where}")
                    print(f"      {cmd}   (or run again with --install-pytest)")
                    continue
            live = sys.stdout.isatty()
            if live:
                print(f"   {label:<24} running ...", end="", flush=True)
            code, out, secs = run_step(py, step_args, folder, log, env)
            skipped = skips_in(out) if code == 0 else []
            status = "passed" if code == 0 and not skipped else "INCOMPLETE" if code == 0 else "FAILED"
            detail = summary_line(out) if not skipped else "skipped: " + "; ".join(skipped)
            results.append((name, label, status, detail, secs))
            print(f"{chr(13) if live else ''}   {label:<24} {status} in {secs:.0f} s: {detail}")
            if code != 0:
                tail = [ln for ln in out.splitlines() if ln.strip()][-25:]
                print("      " + "\n      ".join(tail))

    bad = [r for r in results if r[2] in ("FAILED", "missing", "not run")]
    incomplete = [r for r in results if r[2] == "INCOMPLETE"]
    print("\n" + "-" * 72)
    for suite, label, status, detail, _secs in results:
        print(f"{suite:<12} {label:<24} {status:<10} {detail}")
    print("-" * 72)
    if incomplete:
        print(f"{len(incomplete)} step(s) passed but skipped part of their checks (INCOMPLETE above): what they "
              "need is missing here, so they tested less than they should" +
              (" (allowed: --allow-skips)" if args.allow_skips else ""))
    if bad:
        verdict = f"{len(bad)} step(s) did not pass"
    elif incomplete:
        verdict = "NOT EVERYTHING RAN"
    else:
        verdict = "ALL PASSED"
    print(verdict + f"   logs: {logs}")
    return 1 if bad or (incomplete and not args.allow_skips) else 0


if __name__ == "__main__":
    sys.exit(main())
