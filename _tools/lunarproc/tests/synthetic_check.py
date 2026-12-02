"""End-to-end check of lunarproc on a synthetic library (there is no real Moon data yet). Run:
python tests/synthetic_check.py  (prints ALL OK, exit 0).

The library, all of the Moon as it was over Greenwich on 2026-05-26 at 02:00 UTC (waxing gibbous,
76 % lit, its axis at P 22 deg), drawn north up and then put through the atmosphere:
  - a whole disc on a mono camera, drifting west (tracking off), with darks and a flat;
  - the same on a colour camera (a Bayer SER), tracked, the camera turned 25 deg: north from the lit side;
  - four close-up panels of a larger Moon (through a Barlow), a minute apart: a mosaic;
  - red, green, blue and luminance captures on the mono camera, a minute apart, each turned a little
    more (field rotation) and its filter named as FireCapture names it: a colour set;
  - a capture during the total lunar eclipse of 2025-03-14, handed to eclipseproc, then processed anyway;
  - a gear setup whose focal length is wrong (the disc check pauses, --gear-confirmed carries on).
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

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import lunarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore import disks, sunmoon  # noqa: E402
from astrocore.lucky import orient, sources, synthetic  # noqa: E402

PIXEL_UM, R_PX = 3.0, 110.0
SITE = {"lat": 51.48, "lon": 0.0, "h": 0.0}
T0 = dt.datetime(2026, 5, 26, 2, 0, tzinfo=dt.timezone.utc)
FAILS: list[str] = []


def check(cond, what):
    print(("  ok  " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def focal_for(t, r_px=R_PX):
    """The focal length (mm) that makes the Moon r_px pixels in radius at time t, seen from the site."""
    r_arcsec = sunmoon.apparent_radius_deg("moon", t, SITE)[0] * 3600
    return 206.265 * PIXEL_UM / (r_arcsec / r_px)


def write_gear(path, focal, mirrored=False):
    g = {"version": 1,
         "cameras": [{"name": "Mono Cam", "kind": "planetary", "exif": ["MoonCam 1"], "pixel_um": PIXEL_UM,
                      "pixels": [400, 340], "colour": False},
                     {"name": "Colour Cam", "kind": "planetary", "exif": ["MoonCam C"], "pixel_um": PIXEL_UM,
                      "pixels": [400, 340], "colour": True}],
         "optics": [{"name": "Scope", "kind": "telescope", "aperture_mm": 60, "focal_mm": round(focal, 2)}],
         "accessories": [{"name": "Barlow", "kind": "barlow", "factor": round(240.0 / R_PX, 4)}],
         "mounts": [{"name": "Dob", "kind": "altaz", "tracking": False}],
         "setups": [{"name": "Moon", "camera": "Mono Cam", "optic": "Scope", "mount": "Dob", "locked": True,
                     "mirrored": mirrored},
                    {"name": "Moon close-up", "camera": "Mono Cam", "optic": "Scope", "mount": "Dob",
                     "accessories": ["Barlow"], "mirrored": mirrored},
                    {"name": "Moon colour", "camera": "Colour Cam", "optic": "Scope", "mount": "Dob", "locked": True,
                     "mirrored": mirrored}],
         "folders": {}}
    Path(path).write_text(json.dumps(g, indent=1))


def ser(path, frames, t0, camera="MoonCam 1", bayer=None, step=0.05, settings=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    sources.write_ser(path, frames, bayer=bayer, instrument=camera, times=t0 + np.arange(len(frames)) * step)
    path.with_name(path.stem + ".CameraSettings.txt").write_text(f"[{camera}]\nGain=100\nExposure=4ms\n{settings}")


def turned(img, deg, centre):
    M = cv2.getRotationMatrix2D(centre, deg, 1.0)
    h, w = img.shape[:2]
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(0.01, 0.01, 0.01) if img.ndim == 3 else 0.01)


def run(args):
    from lunarproc.cli import main
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(args + ["--json"])
    events = [json.loads(ln) for ln in buf.getvalue().splitlines() if ln.startswith("{")]
    return code, events


def reports(events):
    return {e["session"]: e for e in events if e["event"] == "capture_done"}


def report_of(caps, sid):
    return json.loads((Path(caps[sid]["output"]) / "report.json").read_text())


def chroma(img):
    a = img.astype(np.float32)
    lum = a.mean(axis=2)
    m = lum > 0.3 * lum.max()
    return float(np.mean(np.abs(a - lum[..., None])[m])) / max(float(lum[m].mean()), 1e-9)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="lunarproc_check_"))
    lib = tmp / "lib"
    os.environ["ASTRO_GEAR"] = str(tmp / "astro_gear.json")
    os.environ["ASTRO_SITE"] = str(tmp / "astro_site.json")   # no shared site: only the --set ones
    write_gear(tmp / "astro_gear.json", focal_for(T0))
    md = sunmoon.moon_disc(T0, SITE)
    ph, pa, P = md["phase_angle_deg"], md["bright_limb_pa_deg"], md["P_deg"]
    day = lib / "Moon" / "2026-05-26"
    t0 = T0.timestamp()
    # ---- a whole disc on the mono camera, drifting west (less the Moon's own motion), darks and a flat
    truth = synthetic.moon(340, 400, 190, 170, R_PX, phase_deg=ph, bright_pa_deg=pa, seed=1)
    off = orient.drift_offset_deg("moon", T0, SITE)["offset_deg"]
    a = np.radians(off)
    frames, _b, _s = synthetic.capture(truth, 80, seed=2, drift_px=(0.25 * np.cos(a), -0.25 * np.sin(a)),
                                       max_value=4095)
    yy, xx = np.mgrid[0:340, 0:400].astype(np.float32)
    vig = (1 - 0.25 * (np.hypot(xx - 200, yy - 170) / 260) ** 2) * (1 - 0.3 * (np.hypot(xx - 230, yy - 150) < 9))
    frames = [np.clip(f.astype(np.float32) * vig + 200, 0, 4095).astype(np.uint16) for f in frames]
    flat = [np.clip(3000 * vig + 200 + np.random.default_rng(k).normal(0, 10, vig.shape), 0, 4095).astype(np.uint16)
            for k in range(12)]
    ser(day / "flats" / "flat.ser", flat, t0 + 900)
    ser(day / "moon_0200.ser", frames, t0)
    dark = [np.full((340, 400), 200, np.uint16) + np.random.default_rng(k).integers(0, 3, (340, 400)).astype(np.uint16)
            for k in range(8)]
    ser(day / "darks" / "dark_4ms.ser", dark, t0 + 600)
    # ---- a colour camera (Bayer), tracked, turned 25 deg: north from the lit side
    ctruth = synthetic.moon(340, 400, 200, 170, R_PX, phase_deg=ph, bright_pa_deg=pa, colour=1.0, seed=3)
    ctruth = turned(ctruth, 25.0, (200.0, 170.0))
    cf, _b, _s = synthetic.capture(ctruth, 40, seed=4, jitter_px=0.8, max_value=4095, bayer="RGGB")
    ser(day / "colour_0205.ser", cf, t0 + 300, camera="MoonCam C", bayer="RGGB")
    # ---- four close-up panels of a larger Moon (the Barlow), a minute apart
    big = synthetic.moon(560, 560, 280, 280, 240, phase_deg=ph, bright_pa_deg=pa, seed=5, craters=160)
    for k, (y, x) in enumerate(((10, 10), (10, 230), (230, 10), (230, 230))):
        pf, _b, _s = synthetic.capture(big[y:y + 320, x:x + 320], 30, seed=10 + k, jitter_px=0.8, max_value=4095)
        ser(day / f"pan_{k}.ser", pf, t0 + 1200 + 60 * k)
    # ---- red, green, blue and luminance through a filter wheel, a minute apart, each turned 0.6 deg more
    lrgb_truth = synthetic.moon(340, 400, 195, 168, R_PX, phase_deg=ph, bright_pa_deg=pa, colour=1.0, seed=6)
    chans = {"R": lrgb_truth[..., 2], "G": lrgb_truth[..., 1], "B": lrgb_truth[..., 0],
             "L": lrgb_truth.mean(axis=2)}
    for k, (name, img) in enumerate(chans.items()):
        tf, _b, _s = synthetic.capture(turned(img, 0.6 * k, (195.0, 168.0)), 30, seed=20 + k, jitter_px=0.8,
                                       max_value=4095)
        ser(day / f"moon_{name}.ser", tf, t0 + 1800 + 60 * k, settings=f"Filter={name}\n")
    # ---- the total lunar eclipse of 2025-03-14
    te = dt.datetime(2025, 3, 14, 6, 30, tzinfo=dt.timezone.utc)
    ecl = synthetic.moon(340, 400, 190, 170, R_PX, phase_deg=0.0, seed=7) * \
        (0.15 + 0.85 * np.clip((xx - 120) / 140, 0, 1))
    ef, _b, _s = synthetic.capture(ecl.astype(np.float32), 30, seed=8, jitter_px=0.8, max_value=4095)
    ser(lib / "Lunar Eclipse" / "2025-03-14" / "eclipse_0630.ser", ef, te.timestamp())
    site = ["--set", f"general.site_lat={SITE['lat']}", "--set", f"general.site_lon={SITE['lon']}"]

    print("1. run: whole disc, colour camera, mosaic, colour set, eclipse hand-off")
    first = ["Moon/2026-05-26/moon_0200", "Moon/2026-05-26/colour_0205", "Moon/2026-05-26/colour_0230-0233",
             "Lunar Eclipse/2025-03-14/eclipse_0630"]
    code, ev = run(["run", "--root", str(lib), *site, *[a for i in first for a in ("--only", i)]])
    caps = reports(ev)
    check(code == 0, f"exit 0 (got {code})")
    ev1 = ev
    sid = "Moon/2026-05-26/moon_0200"
    check(caps.get(sid, {}).get("status") == "ok", "the whole disc is processed")
    out = Path(caps[sid]["output"])
    rep = report_of(caps, sid)
    for f in ("final.png", "final.tif", "final.jpg", "stack_linear.tif", "noise_linear.tif", "session.json"):
        check((out / f).is_file(), f"{f} written")
    check(out.name.startswith("moon_0200_processed-") and out.parent.name == "2026-05-26"
          and out.parent.parent.name == "Moon", f"run folder {out.relative_to(lib)}")
    check((rep.get("calibration") or {}).get("type") == "dark", "the dark is used")
    check((rep.get("flat") or {}).get("darkest", 1) < 0.85, f"the flat is used ({rep.get('flat')})")
    check("advice" in (rep.get("capture_advice") or {}) and (out / "capture_advice.md").is_file(),
          f"the capture's advice ({(rep.get('capture_advice') or {}).get('summary')})")
    fc = [sp for f in (rep.get("flat") or {}).get("check", []) for sp in f.get("spots", [])]
    check(len(fc) == 1 and abs(fc[0]["x"] - 230 / 400) < 0.03 and abs(fc[0]["y"] - 150 / 340) < 0.03,
          f"the calibration check finds the flat's dust spot where it is ({fc})")
    check(rep["gear"]["disc_check"] == "ok", f"gear disc check, a gibbous Moon: {rep['gear'].get('disc_check')}")
    mr = rep.get("moon") or {}
    check(mr.get("phase") == "waxing gibbous" and abs(mr.get("illuminated", 0) - md["illuminated"]) < 1e-3,
          f"the Moon's phase reported ({mr.get('phase')}, {mr.get('illuminated')})")
    check(all(k in mr for k in ("libration_lon_deg", "libration_lat_deg", "colongitude_deg", "P_deg")),
          "libration and colongitude reported")
    check(abs(mr.get("lit_fraction_measured", 0) - md["illuminated"]) < 0.08,
          f"the lit part measured ({mr.get('lit_fraction_measured')} against {md['illuminated']:.3f})")
    nh = rep["north"]
    check(nh["how"].startswith("the disc's drift") and "own_motion" in (nh.get("drift") or {}),
          f"north from the drift, less the Moon's own motion ({nh['how']})")
    check(abs(wrap(rep["orientation"]["rotation_deg"] + P)) < 2.5,
          f"turned to the Moon's north by -P ({rep['orientation']['rotation_deg']} against P {P:.1f})")
    fin = sources._imread(out / "final.png")
    f = disks.fit_limb(fin.astype(np.float32))
    check(f["ok"] and f["whole_disc"] and abs(fin.shape[0] - 2 * R_PX * 1.08) < 12, f"final is the disc, cropped "
          f"({fin.shape})")
    ld = rep["finish"]
    check(ld.get("blur") == "measured at the limb" and 0.5 < ld.get("psf_sigma_px", 0) < 3.5,
          f"the blur measured at the lit limb ({ld.get('psf_sigma_px')} px)")
    check((ld.get("terminator_lift") or {}).get("largest_gain", 0) > 1.5, f"the terminator lifted "
          f"({ld.get('terminator_lift')})")
    # the lift brings the dim ground near the terminator up against the bright limb
    lin = sources._imread(out / "stack_linear.tif").astype(np.float32)
    lin_lit = lin[lin > 0.2 * lin.max()]
    fin_l = fin.astype(np.float32)
    fin_lit = fin_l[fin_l > 0.2 * fin_l.max()]
    check(np.percentile(fin_lit, 10) / np.percentile(fin_lit, 99) > np.percentile(lin_lit, 10) /
          np.percentile(lin_lit, 99) * 1.1, "the dim ground is brought up against the bright limb")

    cid = "Moon/2026-05-26/colour_0205"
    check(caps.get(cid, {}).get("status") == "ok", "the colour camera's capture is processed")
    crep = report_of(caps, cid)
    check(crep["north"]["how"].startswith("where the lit side lies"), f"north from the lit side ({crep['north']['how']})")
    check(abs(wrap(crep["orientation"]["rotation_deg"] - (-25.0 - P))) < 4.0,
          f"turned the camera's 25 deg back and by -P ({crep['orientation']['rotation_deg']} against {-25 - P:.1f})")
    cfin = sources._imread(Path(caps[cid]["output"]) / "final.png")
    check(crep["finish"]["colour"] == "neutral" and (cfin.ndim == 2 or chroma(cfin) < 0.01),
          "a colour camera's capture is grey by default")

    print("1b. the close-ups, carried on with the setup chosen by hand")
    code, ev = run(["run", "--root", str(lib), *site, "--gear-setup", "Moon close-up", "--gear-confirmed",
                    "--only", "Moon/2026-05-26/mosaic_0220-0223"])
    caps.update(reports(ev))
    for k in range(4):
        check(caps.get(f"Moon/2026-05-26/pan_{k}", {}).get("status") == "ok", f"panel {k} processed")
    mid = "Moon/2026-05-26/mosaic_0220-0223"
    check(caps.get(mid, {}).get("status") == "ok", "the mosaic is assembled")
    if caps.get(mid, {}).get("status") == "ok":
        mrep = report_of(caps, mid)
        d = mrep["mosaic"].get("disc") or {}
        check(d.get("ok") and abs(d.get("r", 0) - 240) < 10, f"mosaic disc radius {d.get('r')} (true 240)")
        check(mrep["gear"]["setup"] == "Moon close-up", f"the panels' setup picked by the disc: {mrep['gear']['setup']}")
        check(mrep["north"]["how"].startswith("where the lit side lies") and
              abs(wrap(mrep["orientation"]["rotation_deg"] + P)) < 4.0,
              f"the mosaic turned by -P from its lit side ({mrep['orientation']['rotation_deg']})")

    sset = "Moon/2026-05-26/colour_0230-0233"
    check(caps.get(sset, {}).get("status") == "ok", f"the colour set is combined ({caps.get(sset, {}).get('status')})")
    if caps.get(sset, {}).get("status") == "ok":
        srep = report_of(caps, sset)
        reg = srep["registration"]
        check(srep["channels"].keys() >= {"R", "G", "B", "L"} and reg["L"].get("reference"),
              f"L, R, G and B, registered on L ({sorted(srep['channels'])})")
        th = {c: reg[c].get("theta_deg") for c in ("R", "G", "B")}
        check(all(reg[c].get("residual_px_after", 9) < 0.15 for c in ("R", "G", "B")),
              f"what is left between the channels taken out ({[reg[c].get('residual_px_after') for c in 'RGB']} px)")
        check(all(v is not None for v in th.values()) and abs(abs(th["R"] - th["B"]) - 1.2) < 0.5,
              f"the field rotation between filters taken out ({th})")
        sfin = sources._imread(Path(caps[sset]["output"]) / "final.png")
        check(sfin.ndim == 3 and srep["finish"]["colour"] == "mineral" and chroma(sfin) > 0.008,
              f"a mineral Moon from the colour set (chroma {chroma(sfin) if sfin.ndim == 3 else 0:.3f})")
        for ch in ("R", "G", "B", "L"):
            check(caps.get(f"Moon/2026-05-26/moon_{ch}", {}).get("status") == "ok", f"channel {ch} processed on its own too")
    eid = "Lunar Eclipse/2025-03-14/eclipse_0630"
    check(caps.get(eid, {}).get("status") == "handoff", "the eclipse capture is handed to eclipseproc")
    warns = [e["message"] for e in ev1 if e["event"] == "message" and e["level"] == "warning"]
    check(any("eclipseproc" in w and "lunar eclipse" in w for w in warns), "a warning names eclipseproc")
    cat = (lib / "_processed" / "Moon" / "catalog.csv").read_text()
    check("mosaic_0220-0223" in cat and "colour_0230-0233" in cat and "total lunar eclipse" in cat,
          "catalog.csv lists the mosaic, the colour set and the eclipse")

    print("2. a colour camera's capture in mineral and natural colour")
    code, ev = run(["process", "--root", str(lib), *site, "--only", cid, "--colour", "mineral"])
    caps = reports(ev)
    mfin = sources._imread(Path(caps[cid]["output"]) / "final.png")
    code, ev = run(["process", "--root", str(lib), *site, "--only", cid, "--colour", "natural"])
    caps = reports(ev)
    nfin = sources._imread(Path(caps[cid]["output"]) / "final.png")
    check(mfin.ndim == 3 and nfin.ndim == 3 and chroma(mfin) > 1.8 * chroma(nfin),
          f"mineral raises the colour ({chroma(mfin):.3f} against natural {chroma(nfin):.3f})")
    # the mineral colour follows the truth: the maria bluer than the highlands
    mrep2 = report_of(caps, cid)
    check(mrep2["finish"]["colour"] == "natural", "natural colour recorded")

    print("3. the eclipse frames processed anyway")
    code, ev = run(["run", "--root", str(lib), *site, "--only", eid, "--set", "general.eclipse_frames=process"])
    caps = reports(ev)
    check(caps.get(eid, {}).get("status") == "ok", f"processed anyway (exit {code})")

    print("4. a wrong focal length pauses; --gear-confirmed carries on")
    write_gear(tmp / "astro_gear.json", focal_for(T0) * 0.7)
    code, ev = run(["process", "--root", str(lib), *site, "--only", sid])
    check(code == 3 and any(e["event"] == "review_needed" and "--gear-confirmed" in e["message"] for e in ev),
          f"paused (exit {code})")
    code, ev = run(["run", "--root", str(lib), *site, "--from", "process", "--only", sid, "--gear-confirmed"])
    caps = reports(ev)
    check(code == 0 and caps.get(sid, {}).get("status") == "ok", "continued with --gear-confirmed")

    print("5. list and info")
    from lunarproc.cli import tool_info
    info = tool_info()
    check(info["stages"] == ["scan", "process"] and info["category"] == "lunar" and info["choose"]["command"] == "list",
          "info")
    code, ev = run(["list", "--root", str(lib)])
    items = next((e["items"] for e in ev if e["event"] == "items"), [])
    kinds = {i["kind"] for i in items}
    check({"folder", "capture", "mosaic", "colour"} <= kinds, f"list items {sorted(kinds)}")
    check(any(i["id"] == eid and i.get("unticked") for i in items), "the eclipse capture is unticked")
    print("6. the locked setup is kept whatever the image scale says")
    code, ev = run(["run", "--root", str(lib), *site, "--overwrite", "--only", "Moon/2026-05-26/pan_1"])
    check(code == 3 and any(e["event"] == "review_needed" for e in ev),
          f"a close-up under the locked 'Moon' setup is held, not re-matched (exit {code})")
    if "--keep" in sys.argv:          # the outputs, for dev/compare_runs.py check
        shutil.copytree(lib / "_processed", Path(sys.argv[sys.argv.index("--keep") + 1]), dirs_exist_ok=True)
    if os.environ.get("LUNARPROC_KEEP"):
        print(f"kept {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED: " + "; ".join(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
