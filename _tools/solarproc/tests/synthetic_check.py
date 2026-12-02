"""End-to-end check of solarproc on a synthetic library (there is no real Sun data yet but the 2024
eclipse's partial phases). Run: python tests/synthetic_check.py  (prints ALL OK, exit 0).

The library: a whole-disc SER drifting west (tracking off) with darks and a flat; four close-up panels
of a larger Sun taken a minute apart (a mosaic); a capture during the 2024-04-08 eclipse at Dallas
TX, handed to eclipseproc, then processed anyway with the Moon masked; a mirrored setup (a diagonal);
a gear setup whose focal length is wrong (the disc check pauses, --gear-confirmed carries on).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore import disks, sunmoon  # noqa: E402
from astrocore.lucky import sources, synthetic  # noqa: E402

PIXEL_UM, R_PX = 3.0, 110.0
FAILS: list[str] = []


def check(cond, what):
    print(("  ok  " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def focal_for(t, r_px=R_PX):
    """The focal length (mm) that makes the Sun r_px pixels in radius at time t."""
    r_arcsec = sunmoon.apparent_radius_deg("sun", t)[0] * 3600
    return 206.265 * PIXEL_UM / (r_arcsec / r_px)


def write_gear(path, focal, mirrored=False, extra=()):
    g = {"version": 1,
         "cameras": [{"name": "Test Cam", "kind": "planetary", "exif": ["SunCam 1"], "pixel_um": PIXEL_UM,
                      "pixels": [400, 340], "colour": False}],
         "optics": [{"name": "Scope", "kind": "telescope", "aperture_mm": 60, "focal_mm": round(focal, 2)}],
         "filters": [{"name": "Film", "kind": "white-light", "od": 5.0}],
         "accessories": [{"name": "Barlow", "kind": "barlow", "factor": round(240.0 / R_PX, 4)}],
         "mounts": [{"name": "Dob", "kind": "altaz", "tracking": False}],
         "setups": [{"name": "Sun", "camera": "Test Cam", "optic": "Scope", "mount": "Dob", "filters": ["Film"],
                     "locked": True, "mirrored": mirrored},
                    {"name": "Sun close-up", "camera": "Test Cam", "optic": "Scope", "mount": "Dob",
                     "accessories": ["Barlow"], "filters": ["Film"], "mirrored": mirrored}, *extra],
         "folders": {}}
    Path(path).write_text(json.dumps(g, indent=1))


def ser(path, frames, t0, step=0.05):
    path.parent.mkdir(parents=True, exist_ok=True)
    sources.write_ser(path, frames, instrument="SunCam 1", times=t0 + np.arange(len(frames)) * step)


def run(args):
    from solarproc.cli import main
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(args + ["--json"])
    events = [json.loads(ln) for ln in buf.getvalue().splitlines() if ln.startswith("{")]
    return code, events


def reports(events):
    return {e["session"]: e for e in events if e["event"] == "capture_done"}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="solarproc_check_"))
    lib = tmp / "lib"
    os.environ["ASTRO_GEAR"] = str(tmp / "astro_gear.json")
    os.environ["ASTRO_SITE"] = str(tmp / "astro_site.json")   # no shared site: only the --set ones
    t0 = dt.datetime(2026, 5, 1, 14, 0, tzinfo=dt.timezone.utc)
    write_gear(tmp / "astro_gear.json", focal_for(t0))
    day = lib / "Sun" / "2026-05-01"
    # ---- a whole disc, drifting due west (+x in a north-up picture: no rotation needed to celestial north)
    truth = synthetic.sun(340, 400, 190, 170, R_PX, seed=1, spots=((0.3, -0.2, 0.05, 0.85), (-0.4, 0.3, 0.03, 0.8)))
    frames, _b, _s = synthetic.capture(truth, 80, seed=2, drift_px=(0.25, 0.0), max_value=4095)
    yy, xx = np.mgrid[0:340, 0:400].astype(np.float32)
    vig = (1 - 0.25 * (np.hypot(xx - 200, yy - 170) / 260) ** 2) * (1 - 0.3 * (np.hypot(xx - 120, yy - 230) < 9))
    frames = [np.clip(f.astype(np.float32) * vig + 200, 0, 4095).astype(np.uint16) for f in frames]  # dust, vignette, dark
    flat = [np.clip(3000 * vig + 200 + np.random.default_rng(k).normal(0, 10, vig.shape), 0, 4095).astype(np.uint16)
            for k in range(12)]
    ser(day / "flats" / "flat.ser", flat, t0.timestamp() + 900)
    (day / "flats" / "flat.CameraSettings.txt").write_text("[SunCam 1]\nGain=100\nExposure=2ms\n")
    ser(day / "sun_1400.ser", frames, t0.timestamp())
    (day / "sun_1400.CameraSettings.txt").write_text("[SunCam 1]\nGain=100\nExposure=2ms\n")
    dark = [np.full((340, 400), 200, np.uint16) + np.random.default_rng(k).integers(0, 3, (340, 400)).astype(np.uint16)
            for k in range(8)]
    ser(day / "darks" / "dark_2ms.ser", dark, t0.timestamp() + 600)
    (day / "darks" / "dark_2ms.CameraSettings.txt").write_text("[SunCam 1]\nGain=100\nExposure=2ms\n")
    # ---- four close-up panels of a larger Sun (a mosaic, through the Barlow: the measured disc picks that
    # setup), 1 minute apart
    big = synthetic.sun(560, 560, 280, 280, 240, seed=3, spots=((0.2, 0.1, 0.05, 0.85),))
    for k, (y, x) in enumerate(((10, 10), (10, 230), (230, 10), (230, 230))):
        pf, _b, _s = synthetic.capture(big[y:y + 320, x:x + 320], 30, seed=10 + k, jitter_px=0.8, max_value=4095)
        ser(day / f"pan_{1410 + k}.ser", pf, t0.timestamp() + 600 + 60 * k)
    # ---- the 2024 eclipse at Dallas: the Moon over the Sun
    te = dt.datetime(2024, 4, 8, 18, 42, tzinfo=dt.timezone.utc)
    yy, xx = np.mgrid[0:340, 0:400].astype(np.float32)
    ecl = np.where(np.hypot(xx - 260, yy - 130) < 1.05 * R_PX, 0.02, synthetic.sun(340, 400, 190, 170, R_PX, seed=4))
    ef, _b, _s = synthetic.capture(ecl.astype(np.float32), 30, seed=5, jitter_px=0.8, max_value=4095)
    ser(lib / "Solar Eclipse" / "2024-04-08" / "partial_1842.ser", ef, te.timestamp())
    site = ["--set", "general.site_lat=32.7767", "--set", "general.site_lon=-96.7970"]

    print("1. run: whole disc, mosaic, eclipse hand-off")
    code, ev = run(["run", "--root", str(lib), *site])
    caps = reports(ev)
    # the locked "Sun" setup is kept whatever the image scale says: the close-ups are held, not re-matched
    ev1 = ev
    held = [e for e in ev if e["event"] == "review_needed"]
    check(code == 3 and held, f"the locked setup holds the close-up panels (exit {code})")
    check(not any(caps.get(f"Sun/2026-05-01/pan_{1410 + k}", {}).get("status") == "ok" for k in range(4)),
          "no close-up panel was processed with the locked setup")
    sid = "Sun/2026-05-01/sun_1400"
    check(caps.get(sid, {}).get("status") == "ok", "the whole disc is processed")
    out = Path(caps[sid]["output"])
    rep = json.loads((out / "report.json").read_text())
    for f in ("final.png", "final.tif", "final.jpg", "stack_linear.tif", "noise_linear.tif", "session.json"):
        check((out / f).is_file(), f"{f} written")
    check(out.name.startswith("sun_1400_processed-") and out.parent.name == "2026-05-01"
          and out.parent.parent.name == "Sun", f"run folder {out.relative_to(lib)}")
    check((rep.get("calibration") or {}).get("type") == "dark", "the dark is used")
    check("findings" in (rep.get("session_health") or {}) and (out / "session_health.md").is_file(),
          f"the capture's session health report ({(rep.get('session_health') or {}).get('summary')})")
    check("advice" in (rep.get("capture_advice") or {}) and (out / "capture_advice.md").is_file(),
          f"the capture's advice ({(rep.get('capture_advice') or {}).get('summary')})")
    check((rep.get("flat") or {}).get("flat_dark") == "dark" and (rep.get("flat") or {}).get("darkest", 1) < 0.85,
          f"the flat is used, less the dark ({rep.get('flat')})")
    fc = [sp for f in (rep.get("flat") or {}).get("check", []) for sp in f.get("spots", [])]
    check(len(fc) == 1 and abs(fc[0]["x"] - 120 / 400) < 0.03 and abs(fc[0]["y"] - 230 / 340) < 0.03,
          f"the calibration check finds the flat's dust spot where it is ({fc})")
    ld = rep["finish"]["limb_darkening"]
    check(ld is not None and abs(ld["a"] - 0.6) < 0.12, f"limb darkening a = {ld and ld['a']:.2f} (true 0.6)")
    check(rep["gear"]["disc_check"] == "ok", f"gear disc check: {rep['gear'].get('disc_check')}")
    dr = rep["north"].get("drift") or {}
    check(rep["north"]["how"].startswith("the disc's drift") and abs(dr.get("angle_deg", 99)) < 5,
          f"north from the drift (drift angle {dr.get('angle_deg')})")
    P = sunmoon.sun_disc(t0)["P_deg"]
    check(abs(rep["orientation"]["rotation_deg"] + P) < 3, f"turned by -P ({rep['orientation']['rotation_deg']} vs P {P:.1f})")
    check(rep["light"]["light"] == "white-light" and rep["light"]["how"].startswith("the gear setup"),
          "white light from the setup's filter")
    fin = sources._imread(out / "final.png")
    f = disks.fit_limb(fin.astype(np.float32))
    check(f["ok"] and f["whole_disc"] and abs(fin.shape[0] - 2 * R_PX * 1.08) < 12, f"final is the disc, cropped "
          f"({fin.shape})")
    # the sharpening raises the spots' and the granulation's contrast against the plain stack
    lin = sources._imread(out / "stack_linear.tif")
    check(float(np.std(fin[60:-60, 60:-60] / 255.0)) > float(np.std(lin[60:-60, 60:-60] / lin.max())) * 0.8,
          "finish keeps contrast")
    print("1b. the close-ups, carried on with the setup chosen by hand")
    code, ev = run(["run", "--root", str(lib), *site, "--from", "process", "--gear-setup", "Sun close-up",
                    "--only", "Sun/2026-05-01/pan_1410", "--only", "Sun/2026-05-01/pan_1411",
                    "--only", "Sun/2026-05-01/pan_1412", "--only", "Sun/2026-05-01/pan_1413"])
    caps.update(reports(ev))
    for k in range(4):
        check(caps.get(f"Sun/2026-05-01/pan_{1410 + k}", {}).get("status") == "ok", f"panel {k} processed")
    mid = "Sun/2026-05-01/mosaic_1410-1413"
    check(caps.get(mid, {}).get("status") == "ok", "the mosaic is assembled")
    if caps.get(mid, {}).get("status") == "ok":
        mrep = json.loads((Path(caps[mid]["output"]) / "report.json").read_text())
        d = mrep["mosaic"].get("disc") or {}
        check(d.get("ok") and abs(d.get("r", 0) - 240) < 8, f"mosaic disc radius {d.get('r')} (true 240)")
        check(not mrep["mosaic"]["left_out"], "every panel placed")
        check(mrep["gear"]["setup"] == "Sun close-up", f"the panels' setup picked by the disc: {mrep['gear']['setup']}")
        check(mrep["orientation"]["rotation_deg"] is None and any("isn't known" in w for w in mrep["warnings"]),
              "a mosaic of close-ups is left as shot without the camera's angle")
    eid = "Solar Eclipse/2024-04-08/partial_1842"
    check(caps.get(eid, {}).get("status") == "handoff", "the eclipse capture is handed to eclipseproc")
    warns = [e["message"] for e in ev1 if e["event"] == "message" and e["level"] == "warning"]
    check(any("eclipseproc" in w for w in warns), "a warning names eclipseproc")
    cat = (lib / "_processed" / "Sun" / "catalog.csv").read_text()
    check("mosaic_1410-1413" in cat and "total solar eclipse" in cat, "catalog.csv lists the mosaic and the eclipse")

    print("2. the eclipse frames processed anyway, the Moon masked")
    code, ev = run(["run", "--root", str(lib), *site, "--only", eid, "--set", "general.eclipse_frames=process"])
    caps = reports(ev)
    check(caps.get(eid, {}).get("status") == "ok", f"processed anyway (exit {code})")
    if caps.get(eid, {}).get("status") == "ok":
        erep = json.loads((Path(caps[eid]["output"]) / "report.json").read_text())
        check(erep.get("moon_masks_found", 0) > 0 and erep.get("moon_in_stack"), "the Moon is masked")
        lr = erep["finish"]["limb"]
        check(lr["ok"] and abs(lr["r"] - R_PX) < 4 and abs(lr["cx"] - (erep["finish"]["limb"]["cx"])) < 1,
              f"the Sun's limb found beside the Moon (r {lr['r']:.1f})")

    print("3. a wrong focal length pauses; --gear-confirmed carries on")
    write_gear(tmp / "astro_gear.json", focal_for(t0) * 0.7)
    code, ev = run(["process", "--root", str(lib), "--only", sid])
    check(code == 3 and any(e["event"] == "review_needed" and "--gear-confirmed" in e["message"] for e in ev),
          f"paused (exit {code})")
    code, ev = run(["run", "--root", str(lib), "--from", "process", "--only", sid, "--gear-confirmed"])
    caps = reports(ev)
    check(code == 0 and caps.get(sid, {}).get("status") == "ok", "continued with --gear-confirmed")

    print("4. a mirrored setup (a diagonal) is flipped back")
    write_gear(tmp / "astro_gear.json", focal_for(t0), mirrored=True)
    code, ev = run(["process", "--root", str(lib), "--only", sid])
    caps = reports(ev)
    rep = json.loads((Path(caps[sid]["output"]) / "report.json").read_text())
    check(rep.get("mirrored_corrected") and abs(abs(rep["north"]["drift"]["angle_deg"]) - 180) < 5,
          f"flipped back, the drift reads east to west (angle {rep['north']['drift']['angle_deg']})")

    print("5. list and info")
    from solarproc.cli import tool_info
    info = tool_info()
    check(info["stages"] == ["scan", "process"] and info["choose"]["command"] == "list", "info")
    code, ev = run(["list", "--root", str(lib)])
    items = next((e["items"] for e in ev if e["event"] == "items"), [])
    kinds = {i["kind"] for i in items}
    check({"folder", "capture", "mosaic"} <= kinds, f"list items {sorted(kinds)}")
    check(any(i["id"] == eid and i.get("unticked") for i in items), "the eclipse capture is unticked")
    if "--keep" in sys.argv:          # the outputs, for dev/compare_runs.py check
        shutil.copytree(lib / "_processed", Path(sys.argv[sys.argv.index("--keep") + 1]), dirs_exist_ok=True)
    if os.environ.get("SOLARPROC_KEEP"):
        print(f"kept {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: " + "; ".join(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
