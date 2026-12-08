"""The gear check: deepskyproc takes its gear (pixel size, focal length) only from the shared gear
file, matches each light group to a setup, and pauses (exit 3) when the frames or the measured
image scale disagree, with the command to continue.

Uses the synthetic library of synthetic_check.py (a "Test Cam" with a 300 mm lens) and a test
gear file (ASTRO_GEAR); the plate solve is replaced by a fake that measures a given scale.

Run from the repository root:  python tests/gear_check.py
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
# never the user's own gear file
os.environ["ASTRO_GEAR"] = str(Path(tempfile.mkdtemp(prefix="dsp_gear_")) / "no_astro_gear.json")

import synthetic_check as S  # noqa: E402

FAILS: list[str] = []
NIGHT = "2024-01-13"


def check(cond, msg):
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)


GEAR = {
    "version": 1,
    "cameras": [{"name": "Test Cam", "kind": "dslr", "exif": ["Test Cam"], "pixel_um": 3.0,
                 "sensor_mm": [3.6, 2.4], "pixels": [1200, 800], "colour": True}],
    "optics": [{"name": "Test lens 300", "kind": "lens", "focal_mm": 300},
               {"name": "Test scope", "kind": "telescope", "focal_mm": 1000, "aperture_mm": 100}],
    "accessories": [{"name": "Test reducer", "kind": "reducer", "factor": 0.8}],
    "mounts": [],
    "setups": [{"name": "Test 300 mm lens", "camera": "Test Cam", "optic": "Test lens 300"},
               {"name": "Test scope", "camera": "Test Cam", "optic": "Test scope", "locked": True},
               {"name": "Test scope + reducer", "camera": "Test Cam", "optic": "Test scope",
                "accessories": ["Test reducer"]}],
    "folders": {},
}


def run_json(argv) -> tuple[int, list[dict]]:
    """Run the command line in JSON mode; (exit code, events)."""
    from deepskyproc.cli import main
    print("\n$ deepskyproc " + " ".join(argv))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main([*argv, "--json"])
    ev = []
    for ln in buf.getvalue().splitlines():
        try:
            ev.append(json.loads(ln))
        except ValueError:
            pass
    for e in ev:
        if e.get("event") in ("review_needed", "error") or (e.get("event") == "message" and
                                                             e.get("level") == "warning"):
            print("    " + e["event"] + ": " + str(e.get("message"))[:400])
    return code, ev


def review_text(ev) -> str:
    return " ".join(e.get("message", "") for e in ev if e.get("event") == "review_needed")


def messages(ev) -> str:
    return " ".join(str(e.get("message", "")) for e in ev if e.get("event") == "message")


def unit_checks(td: Path) -> None:
    print("\n-- gearcheck pieces")
    from deepskyproc import gearcheck
    gear_file = Path(os.environ["ASTRO_GEAR"])
    gear_file.write_text(json.dumps(GEAR), encoding="utf-8")
    night = td / "night"
    night.mkdir()
    import csv
    with open(night / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "cls", "group", "camera", "focal_mm"])
        w.writeheader()
        for i in range(5):
            w.writerow({"path": f"a{i}", "cls": "light", "group": "300mm_ISO800_60s", "camera": "Test Cam",
                        "focal_mm": "300"})
        for i in range(4):
            w.writerow({"path": f"b{i}", "cls": "light", "group": "telescope_ISO800_30s", "camera": "Test Cam",
                        "focal_mm": "0"})
        w.writerow({"path": "c", "cls": "light", "group": "135mm_ISO800_30s", "camera": "Test Cam",
                    "focal_mm": "135"})
        w.writerow({"path": "d", "cls": "dark", "group": "", "camera": "Test Cam", "focal_mm": "0"})
    g = gearcheck.prepare(night, td, "auto", False, None)
    gr = g["groups"]
    check(gr["300mm_ISO800_60s"]["setup"] == "Test 300 mm lens", f"auto: 300 mm lights -> the lens setup "
                                                                  f"({gr['300mm_ISO800_60s']['setup']})")
    check(gr["telescope_ISO800_30s"]["setup"] == "Test scope", f"auto: no lens focal length -> the camera's "
                                                                f"locked setup ({gr['telescope_ISO800_30s']['setup']})")
    check(abs(gr["telescope_ISO800_30s"]["expected_scale_arcsec_px"] - 206.265 * 3.0 / 1000) < 1e-3,
          f"expected scale from the setup: {gr['telescope_ISO800_30s']['expected_scale_arcsec_px']}\"/px")
    check(gr["135mm_ISO800_30s"]["setup"] is None and any("no gear setup matches" in m for m in g["mismatches"]),
          f"auto: a 135 mm lens no setup matches is a mismatch ({g['mismatches']})")
    check((night / "gear.json").exists(), "gear.json written")
    gg = gearcheck.group_gear(g)
    check(gg.get("300mm_ISO800_60s", {}).get("focal_mm") == 300.0 and "135mm_ISO800_30s" not in gg,
          f"group_gear for the stack stage: {gg}")

    g = gearcheck.prepare(night, td, "Test scope + reducer", False, None)
    mm = " | ".join(g["mismatches"])
    check(g["groups"]["telescope_ISO800_30s"]["focal_mm"] == 800.0, "named setup with a reducer: 800 mm")
    check("a focal length of 300 mm in their headers, but 'Test scope + reducer' is a telescope setup of 800 mm" in mm,
          f"named telescope setup vs lens frames: {mm[:200]}")
    g = gearcheck.prepare(night, td, "No such setup", False, None)
    check(any("no gear setup called 'No such setup'" in m for m in g["mismatches"]), "unknown setup name reported")

    e = {"setup": "Test scope", "pixel_um": 3.0, "focal_mm": 1000.0, "expected_scale_arcsec_px": 0.6188}
    check(gearcheck.scale_check(dict(e), 0.64) is None, "scale_check: 3 % off agrees")
    e2 = dict(e)
    msg = gearcheck.scale_check(e2, 0.7735)      # 800 mm
    check(msg is not None and "about 800 mm" in msg and e2["implied_focal_mm"] == 800,
          f"scale_check: 25 % off gives the implied focal length ({msg})")
    e3 = dict(e)
    msg = gearcheck.scale_check(e3, 2 * 0.6188, binned=2)
    check(msg is None and e3["implied_focal_mm"] == 1000, "scale_check: binned stacks compared at their binning")

    # per-frame focal length from each frame's scale to the stack's reference
    fd = Path(tempfile.mkdtemp(prefix="dsp_focal_"))
    (fd / "stacks" / "g1").mkdir(parents=True)
    (fd / "stacks" / "g2").mkdir(parents=True)
    sc1 = [1.0, 1.0005, 0.9995, 1.0002, 0.9998, 1.0001]                  # steady
    sc2 = [1.0 - 0.004 * i for i in range(6)]                             # 2 % over the night
    for grp, sc in (("g1", sc1), ("g2", sc2)):
        (fd / "stacks" / grp / "report.json").write_text(json.dumps(
            {"group": grp, "focal_mm": 300.0,
             "frames": [{"path": f"/x/{grp}_{i}.CR2", "scale": v} for i, v in enumerate(sc)]}))
    (fd / "manifest.csv").write_text("path,timestamp\n/x/g1_0.CR2,2024-01-13T21:00:00\n")
    info = {"groups": {"g1": {"setup": "Lens", "focal_mm": 300.0, "implied_focal_mm": 302},
                       "g2": {"setup": "Lens", "focal_mm": 300.0}}}
    fm = gearcheck.frame_focal(fd, info, None)
    f1, f2 = info["groups"]["g1"]["frame_focal"], info["groups"]["g2"]["frame_focal"]
    check(f1["reference_from"] == "plate solve" and f1["reference_focal_mm"] == 302 and f1["drift_pct"] < 0.2,
          f"frame_focal: steady group, reference from the plate solve ({f1})")
    check(f2["reference_from"] == "gear or EXIF" and f2["focal_max_mm"] > 305 and f2["drift_pct"] > 1,
          f"frame_focal: drifting group measured ({f2})")
    check(len(fm) == 1 and fm[0].startswith("g2:") and "focal length changed" in fm[0],
          f"frame_focal: only the drifting group is reported ({fm})")
    rows = (fd / "stacks" / "focal_lengths.csv").read_text().splitlines()
    check(len(rows) == 13 and rows[0] == "frame,group,time,scale_to_reference,focal_mm" and
          "2024-01-13T21:00:00" in rows[1] and rows[1].endswith(",302.00"),
          f"focal_lengths.csv: one row per frame with its time ({rows[:2]})")

    gear_file.unlink()
    g = gearcheck.prepare(night, td, "auto", False, None)
    check(not g["mismatches"] and g.get("note") == "no gear setups yet" and
          g["groups"]["300mm_ISO800_60s"]["focal_mm"] == 300.0,
          f"no gear file: EXIF focal length, no pause ({g['groups']['300mm_ISO800_60s']})")

    from deepskyproc import config
    cfg = td / "old.json"
    cfg.write_text(json.dumps({"camera": {"pixel_um": 4.3}, "platesolve": {"focal_mm": 800, "timeout_s": 60}}))
    config.IGNORED.clear()
    s = config.load_config(cfg, {"platesolve": {"focal_mm": 500}})
    check("camera" not in s and "focal_mm" not in s["platesolve"] and s["platesolve"]["timeout_s"] == 60,
          "old gear settings dropped, the rest kept")
    check(config.IGNORED == ["camera.pixel_um", "platesolve.focal_mm"], f"ignored: {config.IGNORED}")
    check("camera" not in config.DEFAULTS and "focal_mm" not in config.DEFAULTS["platesolve"],
          "no gear settings in the defaults")
    code, ev = run_json(["inventory", "--root", str(td), "--config", str(cfg), "--night", "1999-01-01"])
    warn = [e for e in ev if e.get("event") == "message" and "settings no longer used" in e.get("message", "")]
    check(len(warn) == 1 and "AstroProc's Gear tab" in warn[0]["message"] and warn[0].get("items"),
          f"one warning about the old settings, listing them as items ({len(warn)})")


class FakeWCS:
    def __init__(self, scale):
        self.scale_arcsec = scale


def main() -> int:
    import multiprocessing as mp
    try:
        mp.set_start_method(os.environ.get("DEEPSKYPROC_TEST_START", "spawn"), force=True)
    except RuntimeError:
        pass
    os.environ["ASTROCORE_TEST_READERS"] = str((HERE / "synthetic_check.py").resolve())
    S.install(S.F)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        unit_checks(td)
        Path(os.environ["ASTRO_GEAR"]).write_text(json.dumps(GEAR), encoding="utf-8")
        lib = td / "Astrophotography"
        S.build_library(lib)
        base = ["--root", str(lib), "--workers", "2", "--night", NIGHT, "--set", "inventory.flat_check_frames=3"]
        n2b = lib / "_processed" / "M99 - Test Nebula" / NIGHT     # runs: <night>_processed-<date-time>_v<version>

        print("\n-- auto: the 300 mm frames match the lens setup")
        code, ev = run_json(["inventory", *base])
        check(code == 0, f"inventory with matching gear does not pause (exit {code})")
        n2 = S.first_run(n2b)
        g = json.loads((n2 / "gear.json").read_text())
        check(g["groups"]["300mm_ISO800_60s"]["setup"] == "Test 300 mm lens",
              f"light group -> 'Test 300 mm lens' ({g['groups']})")
        sj = json.loads((n2 / "session.json").read_text())
        check(sj.get("gear", {}).get("groups", {}).get("300mm_ISO800_60s", {}).get("setup") == "Test 300 mm lens",
              "the gear check recorded in session.json")

        print("\n-- the wrong setup: pause after the inventory")
        code, ev = run_json(["run", *base, "--gear-setup", "Test scope", "--review"])
        rt = review_text(ev)
        check(code == 3, f"wrong setup pauses (exit {code})")
        check("--from calibrate" in rt and '--gear-setup "Test scope"' in rt and "--gear-confirmed" in rt
              and "--review" in rt, f"the review message gives the command to continue: {rt[-220:]}")
        check("telescope setup" in rt, "it says what disagrees")
        check(any(e.get("event") == "run_done" and e.get("status") == "paused" for e in ev), "run_done paused")
        from astrocore.sessions import run_folders
        latest = run_folders(n2b)[-1]
        check(not (latest / "calibration").exists(), "nothing calibrated before the confirmation")

        print("\n-- continue with --gear-confirmed")
        code, ev = run_json(["run", *base, "--from", "calibrate", "--gear-setup", "Test scope", "--gear-confirmed",
                             "--review"])
        check(code == 3 and "stacks" in review_text(ev), f"confirmed: calibrates, stacks, pauses at the stack "
                                                         f"review (exit {code})")
        rep = json.loads((latest / "stacks" / "300mm_ISO800_60s" / "report.json").read_text())
        check(rep.get("gear_setup") == "Test scope" and abs(rep["image_scale_arcsec_px"] - 0.619) < 0.002,
              f"stack report: gear setup and image scale from it ({rep.get('gear_setup')}, "
              f"{rep.get('image_scale_arcsec_px')}\"/px, {rep.get('focal_mm')} mm)")
        g = json.loads((latest / "gear.json").read_text())
        check(g["confirmed"] is True, "gear.json: confirmed")
        t_stacks = (latest / "stacks" / "stacks.csv").stat().st_mtime

        code, ev = run_json(["run", *base, "--from", "calibrate", "--gear-setup", "Test scope", "--gear-confirmed",
                             "--review"])
        check("already done up to stack" in messages(ev) and
              (latest / "stacks" / "stacks.csv").stat().st_mtime == t_stacks,
              f"continuing again skips the night that already finished (exit {code})")

        print("\n-- the measured image scale disagrees (fake plate solve: 1250 mm)")
        from astrocore import platesolve
        orig = platesolve.solve_picture
        platesolve.solve_picture = lambda *a, **k: (FakeWCS(206.265 * 3.0 / 1250), "solved")
        try:
            code, ev = run_json(["stack", *base, "--gear-setup", "Test scope"])
        finally:
            platesolve.solve_picture = orig
        rt = review_text(ev)
        check(code == 3, f"stack: a scale 20 % off pauses after stacking (exit {code})")
        check("about 1250 mm" in rt and "--from integrate" in rt and "--gear-confirmed" in rt,
              f"with the implied focal length and the command to continue: {rt[:260]}")
        newest = run_folders(n2b)[-1]
        g = json.loads((newest / "gear.json").read_text())
        e = g["groups"]["300mm_ISO800_60s"]
        check(e.get("implied_focal_mm") == 1250 and e.get("scale_check") == "disagrees" and not g["confirmed"],
              f"gear.json records the measurement ({e.get('implied_focal_mm')} mm, {e.get('scale_check')})")
        ff = e.get("frame_focal") or {}
        check(ff.get("reference_focal_mm") == 1250 and (newest / "stacks" / "focal_lengths.csv").exists(),
              f"per-frame focal lengths from the plate-solved reference ({ff})")

    print(f"\n{len(FAILS)} failed" + (":\n  " + "\n  ".join(FAILS) if FAILS else ""))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
