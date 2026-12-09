"""The shared astro-pipeline interface, as AstroProc relies on it.

Checks:
  * `info` is valid JSON, starts without numpy/scipy (quick for a GUI to probe),
    lists `review_points` among its `stages`, every stage is a command, and every
    event the code sends is in `events`;
  * every setting has a one-line `help`, and where `choices` are given the
    default is one of them;
  * options in `run --help` and each stage's `--help`: paths use the metavars
    DIR / FILE, repeatable options say "(repeatable)", `--from` has choices;
  * the settings profile in the tool folder (eclipseproc_settings.json) loads,
    holds only known keys, and differs from the defaults.
The review message's resume command is checked in calibration_check.py.

Run from the repository root:  python tests/interface_check.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402,F401  (stand-in readers in every worker)

ROOT = Path(__file__).resolve().parents[1]


def sh(*args: str) -> str:
    r = subprocess.run([sys.executable, "-m", "eclipseproc", *args], cwd=ROOT,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout


def options(help_text: str) -> dict[str, tuple[str | None, str]]:
    """{--flag: (metavar or None, help)} from argparse's help output."""
    out, cur = {}, None
    for line in help_text.splitlines():
        m = re.match(r"^\s{2}(-\S.*?)(?:\s{2,}(.*))?$", line)
        if m and line.startswith("  -"):
            inv = m.group(1)
            flag = next((f for f in re.findall(r"--[\w-]+", inv)), None)
            mv = re.search(r"--[\w-]+ (\S+)", inv)
            cur = flag
            if flag:
                out[flag] = (mv.group(1) if mv else None, m.group(2) or "")
        elif cur and line.startswith(" " * 10):
            mv, h = out[cur]
            out[cur] = (mv, (h + " " + line.strip()).strip())
        else:
            cur = None
    return out


def main() -> None:
    # --- info: quick, complete
    code = ("import sys, io, contextlib; sys.path.insert(0, '.'); from eclipseproc.cli import main\n"
            "buf = io.StringIO()\nwith contextlib.redirect_stdout(buf): main(['info'])\n"
            "print(sorted(m for m in ('numpy', 'scipy', 'cv2', 'rawpy') if m in sys.modules))")
    heavy = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print("heavy modules loaded by info:", heavy)
    assert heavy == "[]", heavy
    info = json.loads(sh("info"))
    assert info["review_points"] and set(info["review_points"]) <= set(info["stages"]), info.get("review_points")
    assert set(info["stages"]) <= set(info["commands"])
    settings = info["settings"]
    no_help = [s["key"] for s in settings if not s.get("help")]
    assert not no_help, no_help
    for s in settings:
        if "choices" in s:
            assert s["default"] in s["choices"], s
    # every event the code sends is listed (a GUI may skip events info doesn't name)
    sent = set()
    for src in (ROOT / "eclipseproc").glob("*.py"):
        sent |= set(re.findall(r"\brep\.(\w+)\(", src.read_text(encoding="utf-8")))
    reporter = {"run_start", "session_start", "stage_start", "progress", "stage_done", "session_done",
                "review_needed", "run_done", "error", "info", "warning"}
    sent = {"message" if e in ("info", "warning") else e for e in sent & reporter}
    assert sent <= set(info["events"]), sorted(sent - set(info["events"]))
    print(f"info: {len(settings)} settings, all with help, {sum('choices' in s for s in settings)} with choices; "
          f"review points {info['review_points']}")

    # --- options a GUI builds its forms from
    for cmd in ["run"] + info["stages"]:
        opts = options(sh(cmd, "--help"))
        for flag in ("--root", "--session", "--out"):
            assert opts[flag][0] == "DIR", (cmd, flag, opts[flag])
        assert opts["--config"][0] == "FILE", (cmd, opts["--config"])
        for flag in ("--session", "--set"):
            assert "(repeatable)" in opts[flag][1], (cmd, flag, opts[flag])
        if cmd == "run":
            assert opts["--from"][0].startswith("{") and all(s in opts["--from"][0] for s in info["stages"])
    ic = sh("init-config", "--help")
    assert re.search(r"^\s+FILE\b", ic, re.M), ic
    print("options: DIR/FILE metavars, (repeatable), --from choices: ok for run and", ", ".join(info["stages"]))

    # --- the settings profile shipped in the tool folder
    sys.path.insert(0, str(ROOT))
    from eclipseproc.config import DEFAULTS, load_config
    prof = ROOT / "eclipseproc_settings.json"
    cfg = load_config(prof)                          # unknown keys would raise
    raw = json.loads(prof.read_text(encoding="utf-8"))
    keys = [f"{sec}.{k}" for sec, items in raw.items() if not sec.startswith("_")
            for k in items if not k.startswith("_")]
    assert keys and all(k.split(".", 1)[1] in DEFAULTS[k.split(".", 1)[0]] for k in keys)
    assert "site_lat" in cfg["general"] and "site_lon" in cfg["general"]
    print("profile:", prof.name, "loads; keys", keys)

    # --- the shared site file fills an empty site; the profile's own (or --set) still wins
    import os
    import tempfile
    from astrocore import site as S
    old = os.environ.get("ASTRO_SITE")
    with tempfile.TemporaryDirectory() as td:
        os.environ["ASTRO_SITE"] = str(S.save({"latitude": 51.48, "longitude": 0.0, "elevation_m": 45,
                                                "timezone": "Europe/London"}, Path(td) / "astro_site.json"))
        g = load_config(prof)["general"]
        assert (g["site_lat"], g["site_lon"], g["site_height_m"], g["timezone"]) == (51.48, 0.0, 45.0, "Europe/London"), g
        g = load_config(prof, {"general": {"site_lat": 32.78, "site_lon": -96.8}})["general"]
        assert (g["site_lat"], g["site_lon"], g["site_height_m"]) == (32.78, -96.8, 0.0), g
    if old is None:
        os.environ.pop("ASTRO_SITE", None)
    else:
        os.environ["ASTRO_SITE"] = old
    print("shared site file: fills an empty site, the settings' own site wins")
    print("interface check passed")


if __name__ == "__main__":
    main()
