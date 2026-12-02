"""The Results tab's gear details (core/gearinfo.py), Qt-free.

The records in tests/gear_records/ were written by the tools' own gear tests (cometproc,
deepskyproc, eclipseproc, planetproc; solarproc's and lunarproc's by their synthetic_check.py), with
temporary paths removed.

    python tests/gearinfo_check.py
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from astrogui.core import gearinfo as gi  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


REC = HERE / "gear_records"


def lines_of(name):
    d = json.loads((REC / name).read_text(encoding="utf-8"))
    return gi.summary(d["gear"] if name.endswith("session.json") else d)


def texts(lines):
    return [ln.text for ln in lines]


# ---------------------------------------------------------------- every tool's records
for tool in ("cometproc", "deepskyproc", "eclipseproc"):
    ok = lines_of(f"{tool}_ok_gear.json")
    check(ok and not any(ln.kind == "warning" for ln in ok), f"{tool}: a run without mismatches has no warnings")
    paused = lines_of(f"{tool}_paused_gear.json")
    check(paused[0].text.startswith("setup '"), f"{tool}: the first line names the setup ({paused[0].text})")
    check(any(ln.kind == "warning" for ln in paused), f"{tool}: mismatches are warnings")
    check(paused[-1].text.startswith("not confirmed"), f"{tool}: an unconfirmed mismatch says so")
    conf = lines_of(f"{tool}_confirmed_gear.json")
    check(conf[-1].text.startswith("confirmed") and conf[-1].kind == "ok", f"{tool}: a confirmed run says so")

pl = lines_of("planetproc_ok_session.json")
check(any("measured" in t and "about" in t and "mm" in t for t in texts(pl)),
      f"planetproc: measured scale and implied focal length ({texts(pl)})")
check(pl[0].text.startswith("no gear setup"), "planetproc: no setup said plainly")

so = lines_of("solarproc_ok_session.json")
check(so[0].text.startswith("setup 'Sun'") and not any(ln.kind == "warning" for ln in so),
      f"solarproc: the setup, no warnings ({texts(so)})")
sc = lines_of("solarproc_confirmed_session.json")
check(any("Sun's disc measures" in t for t in texts(sc)) and sc[-1].kind == "ok",
      f"solarproc: the disc's mismatch and the confirmation ({texts(sc)})")

lo = lines_of("lunarproc_ok_session.json")
check(lo[0].text.startswith("setup 'Moon'") and not any(ln.kind == "warning" for ln in lo),
      f"lunarproc: the setup, no warnings ({texts(lo)})")
lc = lines_of("lunarproc_confirmed_session.json")
check(any("Moon's disc measures" in t for t in texts(lc)) and lc[-1].kind == "ok",
      f"lunarproc: the disc's mismatch and the confirmation ({texts(lc)})")

dp = texts(lines_of("deepskyproc_paused_gear.json"))
check(len(dp) == len(set(dp)), "deepskyproc: no line twice")
check(any(t.startswith("measured") and "about 1250 mm" in t for t in dp), "deepskyproc: the plate solve's focal length")
mism = [t for t in dp if "300 mm in EXIF" in t]
check(len(mism) == 1, f"deepskyproc: a group's mismatch listed once ({len(mism)})")

ec = texts(lines_of("eclipseproc_paused_gear.json"))
check(any("Moon's radius" in t and t.startswith("measured") for t in ec), "eclipseproc: each measurement")

# ---------------------------------------------------------------- per-frame focal lengths (frame_focal)
pf = [t for t in dp if "per frame:" in t]
check(len(pf) == 1 and "frames" in pf[0], f"deepskyproc: the per-frame focal lengths, per group ({pf})")
ecf = [t for t in texts(lines_of("eclipseproc_ok_gear.json")) if "per frame:" in t]
check(len(ecf) == 1 and "median" in ecf[0], f"eclipseproc: per-frame focal lengths, 5-95% range ({ecf})")
one = texts(gi.summary({"setup": "S", "frame_focal": {"frames": 40, "of_frames": 42, "focal_min_mm": 1290.4,
                                                       "focal_max_mm": 1301, "focal_median_mm": 1295,
                                                       "drift_pct": 0.6}}))
check(one[-1] == "per frame: 1290-1301 mm (median 1295 mm, drifting 0.6% over the night, 40 of 42 frames)",
      f"cometproc-style summary ({one[-1]})")
flat = texts(gi.summary({"setup": "S", "frame_focal": {"frames": 8, "focal_min_mm": 1250.0, "focal_max_mm": 1250.1,
                                                        "focal_median_mm": 1250.0}}))
check(flat[-1] == "per frame: 1250 mm (8 frames)", f"a steady focal length is one number ({flat[-1]})")

# ---------------------------------------------------------------- a tie and a first-listed pick
tie = gi.summary({"setup": "Mak", "how": "camera, then the image scale",
                  "scale_pick": {"chosen": "Mak", "tied": True, "runner_up": "Mak + reducer",
                                 "measured_scale_arcsec_px": 1.3305, "why": "two of them fit about equally; "
                                 "the nearest was taken"}})
t = [x for x in tie if "tie" in x.text]
check(len(t) == 1 and t[0].kind == "warning" and "'Mak + reducer', which fits about equally" in t[0].text,
      f"a tie is a warning naming the runner-up ({[x.text for x in t]})")
first = gi.summary({"setup": "Mak", "how": "camera, then the first setup listed",
                    "scale_pick": {"chosen": "Mak", "tied": True, "first_listed": True,
                                   "why": "the disc could not be measured; the first setup listed was taken"}})
f = [x for x in first if "first setup listed" in x.text and "taken" in x.text]
check(len(f) >= 1 and f[0].kind == "warning" and "could not be measured" in f[0].text,
      f"a first-listed pick says why ({[x.text for x in f]})")
clear = gi.summary({"setup": "Mak", "scale_pick": {"chosen": "Mak", "runner_up": "Mak + reducer",
                                                    "measured_scale_arcsec_px": 1.05}})
check(not any("tie" in x.text for x in clear), "a clear pick says nothing of a tie")

# ---------------------------------------------------------------- odd records never raise
for odd in ({}, {"groups": {"g": None}}, {"frame_focal": {"a": None, "b": {"frames": "x"}}}, {"measured": "x", "measured_scale_arcsec_px": "nan"},
            {"setup": "S", "focal_mm": None, "mismatches": [None, ""]}, [], None, "text"):
    try:
        gi.summary(odd)
        check(True, f"odd record {odd!r:.40}")
    except Exception as e:   # noqa: BLE001
        check(False, f"odd record {odd!r:.40} raised {type(e).__name__}: {e}")

# ---------------------------------------------------------------- finding the record from a folder
tmp = Path(tempfile.mkdtemp(prefix="gearinfo_"))
try:
    root = tmp / "_processed"
    night = root / "C2020 F3 NEOWISE" / "2023-02-15_processed-20261114-0100_v0.13.0"
    (night / "finished").mkdir(parents=True)
    shutil.copy(REC / "cometproc_paused_gear.json", night / "gear.json")
    cap = root / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_processed-20261114-0100_v0.7.1"
    cap.mkdir(parents=True)
    shutil.copy(REC / "planetproc_ok_session.json", cap / "session.json")
    (cap / "report.json").write_text('{"status": "ok"}')
    deep = root / "M42 - Great Orion Nebula" / "2022-02-10_processed-20261114-0100_v0.16.0"
    (deep / "stacks").mkdir(parents=True)
    shutil.copy(REC / "deepskyproc_ok_gear.json", deep / "gear.json")
    (deep / "stacks" / "focal_lengths.csv").write_text("frame,focal_mm\n")

    f = gi.find(night, root)
    check(f is not None and f.source.name == "gear.json", "a night's folder: its gear.json")
    f = gi.find(night / "finished", root)
    check(f is not None and f.source == night / "gear.json", "a subfolder: the run's gear.json above it")
    f = gi.find(cap, root)
    check(f is not None and f.source.name == "session.json", "a planetproc capture: gear from session.json")
    f = gi.find(deep, root)
    check(f is not None and f.focal_csv == deep / "stacks" / "focal_lengths.csv", "per-frame focal lengths found")
    check(gi.find(root, root) is None, "the _processed folder itself: nothing")
    check(gi.find(root / "Jupiter", root) is None, "an object folder above the runs: nothing")
    (night / "gear.json").write_text("{not json")
    check(gi.find(night / "finished", root) is None, "a broken gear.json: nothing, no error")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
