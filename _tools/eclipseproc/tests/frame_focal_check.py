"""Each frame's focal length, from the Sun's or the Moon's radius in it against the ephemeris.

Synthetic eclipses (eclipse_sim.py, lunar_sim.py) through a test gear file whose telescope has
exactly the focal length the frames were drawn with (a frame counts when its limb was found over
180 deg or more, its points within 0.4 % of the circle: a deep crescent's cusps pull the fit out):

  1. a partial-only solar eclipse (New York, 2024-04-08): focal_lengths.csv has a row for most
     partial frames, all within 0.3 % of their median and that within 1 % of the truth (the fitted
     limb sits a little inside the limb-darkened, blurred edge: about 0.5 % here, the same in every
     frame), no change reported; the summary in gear.json and session.json (frame_focal);
  2. the same, with the spacing slipping at greatest eclipse (every size 3 % bigger from then on):
     the change reported as a warning (not a pause) with both focal lengths, the frames before and
     after it each at their own focal length;
  3. a total lunar eclipse (2022-05-16, Dallas), run to its composite (which finds the camera
     clock): a row for each unsaturated frame whose Moon was fitted, within 0.8 % of their median although the
     Moon grows as it climbs (its size from the site at each frame's time), no change reported;
     and with the spacing slipping halfway, the change reported.

Run from the repository root:  python tests/frame_focal_check.py
"""
from __future__ import annotations

import contextlib
import csv
import datetime as dt
import io
import json
import math
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipseproc import cli  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402

U = dt.timezone.utc
PIXEL = 4.3
NYC = (40.7128, -74.0060, 10.0)
DALLAS = (32.7767, -96.7970, 131.0)


def run_cli(argv) -> tuple[int, list[dict]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]


def messages(ev, level="warning"):
    return [e["message"] for e in ev if e["event"] == "message" and e.get("level") == level]


def site_args(s):
    return ["--set", f"general.site_lat={s[0]}", "--set", f"general.site_lon={s[1]}",
            "--set", f"general.site_height_m={s[2]}"]


def gear_file(path: Path, scope_mm: float) -> None:
    path.write_text(json.dumps({
        "version": 1,
        "cameras": [{"name": "Canon EOS 4000D", "exif": ["Canon EOS 4000D"], "pixel_um": PIXEL,
                     "pixels": [5184, 3456], "sensor_mm": [22.3, 14.9]}],
        "optics": [{"name": "Test scope", "kind": "telescope", "focal_mm": round(scope_mm, 2), "aperture_mm": 60}],
        "accessories": [], "mounts": [],
        "setups": [{"name": "Scope", "camera": "Canon EOS 4000D", "optic": "Test scope", "locked": True}],
        "folders": {}}, indent=2))
    os.environ["ASTRO_GEAR"] = str(path)


def focal_rows(out: Path) -> list[dict]:
    with open(out / "focal_lengths.csv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_solar(td: Path, step: float | None) -> None:
    from eclipse_sim import Sim
    sim = Sim(dt.date(2024, 4, 8), *NYC, utc_offset_h=-4.0)
    c = ephem.circumstances(sim.lc["max"], *NYC)
    truth = PIXEL * 1e-3 * sim.r_sun / math.tan(math.radians(c["sd_sun_deg"]))
    if step:
        sim.focal_step = (sim.lc["max"], step)
    lib = td / f"solar_{step}" / "Astrophotography"
    sim.shoot(lib / "Eclipse 2024-04-08 New York")
    sim.install()
    gear_file(td / f"gear_solar_{step}.json", truth)
    code, ev = run_cli(["inventory", "--root", str(lib), "--json", "--workers", "4"] + site_args(NYC))
    assert code == 0, [e for e in ev if e["event"] == "error"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    rows = focal_rows(out)
    n_part = sum(1 for n, f in sim.files.items() if f["kind"] == "light")
    fo = np.array([float(r["focal_mm"]) for r in rows])
    print(f"solar{' with a ' + str(round((step - 1) * 100)) + ' % step' if step else ''}: {len(rows)} of {n_part} "
          f"lights, focal {fo.min():.1f}-{fo.max():.1f} mm (truth {truth:.1f})")
    # the deep crescents around greatest eclipse (less than 180 deg of limb) are left out
    assert len(rows) >= 0.8 * n_part and {r["class"] for r in rows} <= {"partial", "contact"}, (len(rows), n_part)
    assert all(float(r["limb_span_deg"]) >= 180 and float(r["limb_rms_pct"]) <= 0.4 for r in rows)
    g = json.loads((out / "gear.json").read_text())["frame_focal"]["all"]
    sess = json.loads((out / "session.json").read_text())
    assert sess["gear"]["frame_focal"]["all"]["frames"] == len(rows), sess["gear"]
    warned = [m for m in messages(ev) if "focal length changed" in m]
    if not step:
        med = float(np.median(fo))
        assert abs(med / truth - 1) < 0.01 and np.all(np.abs(fo / med - 1) < 0.003), \
            (med / truth - 1, (fo / med - 1).round(4))
        assert g["drift_pct"] < 0.5 and not warned, (g, warned)
        assert any("focal length per frame: median" in m for m in messages(ev, "info"))
    else:
        t_step = sim.lc["max"]
        for r in rows:
            cam = dt.datetime.fromisoformat(r["time"])
            t = (cam - dt.timedelta(seconds=sim.clock_fast)).replace(tzinfo=sim.tz).astimezone(U)
            want = truth * (step if t >= t_step else 1.0)
            assert abs(float(r["focal_mm"]) / want - 1) < 0.01, (r, want)
        assert len(warned) == 1 and code == 0, (warned, code)
        print(f"  warned: {warned[0][:160]} ...")
        assert abs(g["focal_p95_mm"] / g["focal_p5_mm"] / step - 1) < 0.005, g


def check_lunar(td: Path, step: float | None) -> None:
    from lunar_sim import LunarSim
    sim = LunarSim(dt.datetime(2022, 5, 15, 12, tzinfo=U), *DALLAS, camera_utc_offset_h=-6)
    truth = PIXEL * 1e-3 * sim.r_moon0 / math.tan(math.radians(sim.sd0))
    if step:
        sim.focal_step = (sim.ecl["max"], step)
    lib = td / f"lunar_{step}" / "Astrophotography"
    src = lib / "Moon" / "2022-05-15"
    tmp = td / f"lunar_shoot_{step}"
    sim.shoot(tmp, every_s=900.0)
    for name, f in sim.files.items():
        sub = {"flat": "flats", "dark": "darks", "bias": "bias"}.get(f["kind"], "")
        (src / sub).mkdir(parents=True, exist_ok=True)
        (src / sub / name).write_bytes(b"")
    sim.install()
    gear_file(td / f"gear_lunar_{step}.json", truth)
    base = ["--root", str(lib), "--json", "--workers", "4"] + site_args(DALLAS)
    ev = []
    for st in ("inventory", "calibrate", "hdr", "composite"):
        code, e = run_cli([st] + base + (["--gear-confirmed"] if st != "inventory" else []))
        ev += e
        assert code == 0, (st, code, [x for x in e if x["event"] in ("error", "review_needed")])
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    rows = focal_rows(out)
    fo = np.array([float(r["focal_mm"]) for r in rows])
    n_moon = sum(1 for f in sim.files.values() if f["kind"] == "light")
    print(f"lunar{' with a ' + str(round((step - 1) * 100)) + ' % step' if step else ''}: {len(rows)} of {n_moon} "
          f"frames, focal {fo.min():.1f}-{fo.max():.1f} mm (truth {truth:.1f})")
    # only frames whose Moon isn't saturated (most of the sim's brackets saturate), 180 deg of limb found
    assert len(rows) >= 8 and all(r["body"] == "moon" and float(r["limb_span_deg"]) >= 180 for r in rows), \
        (len(rows), n_moon)
    g = json.loads((out / "gear.json").read_text())["frame_focal"]["all"]
    assert "note" not in g, g                          # the clock and the site were known
    warned = [m for m in messages(ev) if "focal length changed" in m]
    if not step:
        med = float(np.median(fo))
        assert abs(med / truth - 1) < 0.01 and np.all(np.abs(fo / med - 1) < 0.008), \
            (med / truth - 1, (fo / med - 1).round(4))
        assert g["drift_pct"] < 1.0 and not warned, (g, warned)
        # without the topocentric size per frame, the Moon's growth would show as a change
        sizes = [ephem.apparent_radius_deg("moon", dt.datetime.fromisoformat(r["time"]).replace(tzinfo=U)
                                           + dt.timedelta(hours=5), {"lat": DALLAS[0], "lon": DALLAS[1], "h": DALLAS[2]})[0]
                 for r in rows]
        print(f"  the Moon's apparent size over these frames changes by {(max(sizes) / min(sizes) - 1) * 100:.2f}%")
    else:
        assert len(warned) == 1, warned
        print(f"  warned: {warned[0][:160]} ...")


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        check_solar(Path(td), None)
        check_solar(Path(td), 1.03)
        check_lunar(Path(td), None)
        check_lunar(Path(td), 1.03)
    print("frame focal check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
