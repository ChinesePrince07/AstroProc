"""Mirrored pictures (a star diagonal), from the eclipse's geometry, against the gear setup's Mirrored box.

1. The decision (composite.solve_camera_angle) on the Moon's direction from the Sun, or Earth's
   shadow's on the Moon, drawn from the ephemeris with 0.7 deg of noise, both ways round:
     * a central total eclipse (Carbondale 2024): can't tell; the setup's box decides (and with
       no setup, the better fit);
     * partial-only eclipses (New York, Miami 2024) and a total lunar eclipse (2022-05-16): clear,
       whatever the box says.
2. The gear check after the composite (gearcheck.mirror_check) on composite reports: clearly
   mirrored on a setup not ticked Mirrored pauses; clearly not mirrored on one ticked Mirrored only
   warns; unclear, no setup, or an older report (no mirroring record): nothing.
3. The whole pipeline (`eclipseproc run`) on a synthetic partial-only eclipse (New York) shot
   through a diagonal, with a test gear file whose setup isn't ticked Mirrored:
     * paused after the composite (exit 3), the message saying so and ending with the command that
       continues (--from timelapse, --gear-confirmed); the composite already mirrored;
     * that command finishes the timelapse in the same folder, and in its video the Moon is where
       it was on the sky (zenith up, east left: annular_check.check_video), so un-mirrored;
     * `--from timelapse` again, without --gear-confirmed: the earlier confirmation still holds;
     * with Mirrored ticked, `--from composite` runs to the end without pausing.
4. A short synthetic total lunar eclipse (2022-05-16) shot through a diagonal: the mirroring found
   from Earth's shadow on the Moon, and the same pause after the composite.

Run from the repository root:  python tests/mirror_check.py
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import math
import os
import shlex
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipseproc import cli, gearcheck  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from eclipseproc.composite import solve_camera_angle  # noqa: E402

U = dt.timezone.utc
NYC = dict(day=dt.date(2024, 4, 8), lat=40.7128, lon=-74.0060, h=10.0, tz=-4.0)
PIXEL = 4.3


def run_cli(argv) -> tuple[int, list[dict]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]


def messages(ev, level="warning"):
    return [e["message"] for e in ev if e["event"] == "message" and e.get("level") == level]


# --------------------------------------------------------------------------- 1. the decision

def _to_image(pa_deg: float, mirrored: bool, psi_deg: float) -> tuple[float, float]:
    """A sky direction (position angle) as the camera sees it: east left of north, mirrored or not,
    the camera turned by psi (as eclipse_sim.py draws it); image vector x right, y down."""
    pa = math.radians(pa_deg)
    d = np.array([-math.sin(pa), math.cos(pa)])
    if mirrored:
        d[0] = -d[0]
    p = math.radians(psi_deg)
    v = np.array([[math.cos(p), -math.sin(p)], [math.sin(p), math.cos(p)]]) @ d
    return float(v[0]), float(-v[1])


def solar_phases(day, lat, lon, mirrored, rng) -> list[dict]:
    lc = ephem.local_circumstances(dt.datetime(day.year, day.month, day.day, tzinfo=U) - dt.timedelta(hours=12),
                                   lat, lon, 0.0, hours=36)
    out = []
    for k in range(10):
        t = lc["C1"] + (lc["C4"] - lc["C1"]) * (0.05 + 0.9 * k / 9)
        c = ephem.circumstances(t, lat, lon, 0.0)
        if c["sep_deg"] / c["sd_sun_deg"] < 0.05:            # totality: no direction to measure
            continue
        psi = 30 + 0.8 * (t - lc["C1"]).total_seconds() / 3600 + rng.normal(0, 0.7)
        out.append({"moon_vec": _to_image(c["pa_deg"], mirrored, psi), "pa_sky": c["pa_deg"], "t_utc": t})
    return out


def lunar_phases(start, mirrored, rng) -> list[dict]:
    e = ephem.lunar_eclipse(start)
    out = []
    for k in range(12):
        t = e["U1"] + (e["U4"] - e["U1"]) * (0.03 + 0.94 * k / 11)
        pa = ephem.shadow(t)["pa"]
        psi = 30 + 0.5 * (t - e["U1"]).total_seconds() / 3600 + rng.normal(0, 0.7)
        out.append({"moon_vec": _to_image(pa, mirrored, psi), "pa_sky": pa, "t_utc": t})
    return out


def check_decision() -> None:
    rng = np.random.default_rng(3)
    # a central total eclipse: the two fits within a fraction of a degree, so the box decides
    for truth in (False, True):
        ph = solar_phases(dt.date(2024, 4, 8), 37.7273, -89.2168, truth, rng)
        for box in (False, True, None):
            mi = solve_camera_angle(ph, box)["mirroring"]
            assert not mi["clear"] and mi["measured"] is None, mi
            if box is None:
                assert mi["from"] == "better fit (unclear)", mi
            else:
                assert mi["from"] == "gear setup" and mi["used"] is box, mi
    print(f"central total (Carbondale): unclear, fits {mi['rms_not_mirrored_deg']:.2f} / "
          f"{mi['rms_mirrored_deg']:.2f} deg; the setup's box decides")
    # partial-only and lunar: clear, and right whatever the box says
    cases = [("partial, New York", lambda m: solar_phases(dt.date(2024, 4, 8), 40.71, -74.01, m, rng)),
             ("partial, Miami", lambda m: solar_phases(dt.date(2024, 4, 8), 25.76, -80.19, m, rng)),
             ("total lunar, 2022-05-16", lambda m: lunar_phases(dt.datetime(2022, 5, 15, 12, tzinfo=U), m, rng))]
    for name, make in cases:
        for truth in (False, True):
            ph = make(truth)
            for box in (not truth, None):
                cam = solve_camera_angle(ph, box)
                mi = cam["mirroring"]
                assert mi["clear"] and mi["measured"] is truth and cam["mirrored"] is truth, (name, truth, box, mi)
                assert mi["from"] == "measured"
        print(f"{name}: clear both ways round, fits {mi['rms_not_mirrored_deg']:.1f} / {mi['rms_mirrored_deg']:.1f} deg")


# --------------------------------------------------------------------------- 2. the gear check's rule

def check_rule(td: Path) -> None:
    def case(mirroring, setup="Scope", box=False):
        out = td / f"rule_{len(list(td.glob('rule_*')))}"
        (out / "composite").mkdir(parents=True)
        cam = {"mirrored": bool(mirroring and mirroring.get("used")), "psi0_deg": 10.0}
        if mirroring is not None:
            cam["mirroring"] = mirroring
        (out / "composite" / "report.json").write_text(json.dumps({"camera_angle": cam}))
        return gearcheck.mirror_check(out, {"setup": setup, "mirrored": box})

    def mi(used, clear, from_=None):
        return {"used": used, "clear": clear, "measured": used if clear else None,
                "from": from_ or ("measured" if clear else "gear setup"), "rms_not_mirrored_deg": 0.6 if not used else 9.0,
                "rms_mirrored_deg": 9.0 if not used else 0.6}
    pause, warn = case(mi(True, True), box=False)
    assert len(pause) == 1 and not warn and "isn't ticked Mirrored" in pause[0], (pause, warn)
    assert case(mi(True, True), box=True) == ([], [])
    pause, warn = case(mi(False, True), box=True)
    assert not pause and len(warn) == 1 and "is ticked Mirrored" in warn[0], (pause, warn)
    assert case(mi(False, True), box=False) == ([], [])
    assert case(mi(True, False), box=False) == ([], [])          # unclear: the box decided
    assert case(mi(True, True), setup=None, box=None) == ([], [])  # no setup to disagree with
    assert case(None) == ([], [])                                  # an older composite
    print("rule: mirrored on an unticked setup pauses; unmirrored on a ticked one warns; else nothing")


# --------------------------------------------------------------------------- 3. the pipeline

def gear_file(path: Path, scope_mm: float, mirrored: bool) -> Path:
    g = {"version": 1,
         "cameras": [{"name": "Canon EOS 4000D", "exif": ["Canon EOS 4000D"], "pixel_um": PIXEL,
                      "pixels": [5184, 3456], "sensor_mm": [22.3, 14.9]}],
         "optics": [{"name": "Test scope", "kind": "telescope", "focal_mm": round(scope_mm, 1), "aperture_mm": 60}],
         "accessories": [], "mounts": [],
         "setups": [{"name": "Scope + diagonal", "camera": "Canon EOS 4000D", "optic": "Test scope",
                     "locked": True, "mirrored": mirrored}],
         "folders": {}}
    path.write_text(json.dumps(g, indent=2))
    return path


def check_pipeline(td: Path) -> None:
    from eclipse_sim import Sim
    sim = Sim(NYC["day"], NYC["lat"], NYC["lon"], NYC["h"], utc_offset_h=NYC["tz"], mirrored=True)
    lib = td / "Astrophotography"
    sim.shoot(lib / "Eclipse 2024-04-08 New York")
    sim.install()
    c = ephem.circumstances(sim.lc["max"], NYC["lat"], NYC["lon"], NYC["h"])
    scope = PIXEL * 1e-3 * sim.r_sun / math.tan(math.radians(c["sd_sun_deg"]))
    print(f"pipeline: a partial-only eclipse shot through a diagonal, "
          f"{sum(f['kind'] == 'light' for f in sim.files.values())} lights, {scope:.0f} mm")
    os.environ["ASTRO_GEAR"] = str(gear_file(td / "astro_gear.json", scope, mirrored=False))
    base = ["run", "--root", str(lib), "--json", "--workers", "4",
            "--set", f"general.site_lat={NYC['lat']}", "--set", f"general.site_lon={NYC['lon']}",
            "--set", f"general.site_height_m={NYC['h']}", "--set", 'timelapse.versions=["stepping"]']

    # Mirrored not ticked: paused after the composite
    code, ev = run_cli(base)
    rv = [e for e in ev if e["event"] == "review_needed"]
    done = [e["stage"] for e in ev if e["event"] == "stage_done"]
    assert code == cli.EXIT_PAUSED and len(rv) == 1, (code, [e for e in ev if e["event"] == "error"], messages(ev))
    msg = rv[0]["message"]
    print(f"  not ticked: stages {done}; paused: {msg[:200]} ...")
    assert done == ["inventory", "calibrate", "hdr", "composite"], done
    assert "after composite" in msg and "isn't ticked Mirrored" in msg, msg
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    cam = json.loads((out / "composite" / "report.json").read_text())["camera_angle"]
    assert cam["mirrored"] and cam["mirroring"]["from"] == "measured" and cam["mirroring"]["clear"], cam
    g = json.loads((out / "gear.json").read_text())
    assert g["mirroring"]["used"] and any("Mirrored" in x for x in g["mismatches"]), g
    assert any("the image is mirrored" in x for x in messages(ev, "info")), messages(ev, "info")

    cmd = shlex.split(msg.split("continue with: ")[1].split("  -- or")[0])
    assert cmd[cmd.index("--from") + 1] == "timelapse" and "--gear-confirmed" in cmd, cmd
    code, ev = run_cli(base + cmd[cmd.index("--from"):])
    done = [e["stage"] for e in ev if e["event"] == "stage_done"]
    out2 = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    print(f"  continued: stages {done}, same folder {out2 == out}")
    assert code == 0 and done == ["timelapse"] and out2 == out, (code, done, out2, messages(ev))
    assert json.loads((out / "gear.json").read_text())["confirmed"]
    from annular_check import check_video
    w = check_video(sim, out / "timelapse", "stepping", {})
    print(f"  the video: {w}")
    # turned the wrong way, the Moon would be tens of degrees off here (the two fits differ by 45 deg);
    # the few degrees allowed are a thin crescent near greatest eclipse, whose own limb fit places
    # its Sun (it's too thin to re-centre on the clean Sun) a couple of pixels off
    assert w["n_moon"] > 10 and w["moon_dir_deg"] is not None and w["moon_dir_deg"] < 6.0, w

    # confirmed once: a later run from a later stage doesn't ask again
    code, ev = run_cli(base + ["--from", "timelapse"])
    print(f"  again from timelapse, not confirmed: exit {code}")
    assert code == 0 and any("confirmed in an earlier run" in x for x in messages(ev, "info")), (code, messages(ev))

    # Mirrored ticked: no pause
    gear_file(td / "astro_gear.json", scope, mirrored=True)
    code, ev = run_cli(base + ["--from", "composite"])
    done = [e["stage"] for e in ev if e["event"] == "stage_done"]
    print(f"  ticked: stages {done}, exit {code}")
    assert code == 0 and done == ["composite", "timelapse"], (code, done, messages(ev))
    assert not any("Mirrored" in x for x in messages(ev)), messages(ev)
    out3 = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    assert out3 != out and json.loads((out3 / "composite" / "report.json").read_text())["camera_angle"]["mirrored"]


def check_lunar(td: Path) -> None:
    from lunar_sim import LunarSim
    dallas = (32.7767, -96.7970, 131.0)
    sim = LunarSim(dt.datetime(2022, 5, 15, 12, tzinfo=U), *dallas, camera_utc_offset_h=-6, mirrored=True)
    lib = td / "lunar" / "Astrophotography"
    src = lib / "Moon" / "2022-05-15"
    tmp = td / "lunar_shoot"
    sim.shoot(tmp, every_s=1200.0)
    for name, f in sim.files.items():
        sub = {"flat": "flats", "dark": "darks", "bias": "bias"}.get(f["kind"], "")
        (src / sub).mkdir(parents=True, exist_ok=True)
        (src / sub / name).write_bytes(b"")
    sim.install()
    scope = PIXEL * 1e-3 * sim.r_moon0 / math.tan(math.radians(sim.sd0))
    os.environ["ASTRO_GEAR"] = str(gear_file(td / "astro_gear_lunar.json", scope, mirrored=False))
    code, ev = run_cli(["run", "--root", str(lib), "--json", "--workers", "4",
                        "--set", f"general.site_lat={dallas[0]}", "--set", f"general.site_lon={dallas[1]}",
                        "--set", f"general.site_height_m={dallas[2]}"])
    rv = [e for e in ev if e["event"] == "review_needed"]
    done = [e["stage"] for e in ev if e["event"] == "stage_done"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    cam = json.loads((out / "composite" / "report.json").read_text())["camera_angle"]
    print(f"lunar: stages {done}, exit {code}; mirroring {cam['mirroring']}")
    assert cam["mirrored"] and cam["mirroring"]["from"] == "measured", cam
    assert code == cli.EXIT_PAUSED and len(rv) == 1 and "after composite" in rv[0]["message"], (code, rv)
    assert done == ["inventory", "calibrate", "hdr", "composite"], done


def main() -> None:
    check_decision()
    with tempfile.TemporaryDirectory() as td:
        check_rule(Path(td))
        check_pipeline(Path(td))
        check_lunar(Path(td))
    print("mirror check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
