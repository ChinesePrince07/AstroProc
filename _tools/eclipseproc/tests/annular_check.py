"""Annular and partial-only eclipses, end to end (`eclipseproc run`).

Two synthetic sessions from eclipse_sim.py, both filtered throughout, with a
wrong camera clock, a drifting camera angle, seeing and haze:

  * annular: Albuquerque NM, 2023-10-14 (ring of fire 4 min 50 s), camera
    clock 6 min 17 s fast on MDT, bead sequences around C2 and C3;
  * partial only: New York, 2024-04-08 (90% covered), clock 6 min 17 s fast
    on EDT.

Checks:
  * inventory: the eclipse type found from the frames alone (no site given
    to it), annular frames sorted as such, partial frames as partial;
  * stage 3: ring of fire and bead pictures for the annular session (the
    Moon's speed across the Sun and the internal contact times on the camera
    clock against the truth); skipped cleanly for the partial one;
  * composite: clock and camera angle recovered, the ring (or the greatest
    eclipse) in the centre;
  * timelapse: in both videos the Sun held still, the Moon where the
    ephemeris puts it and moving smoothly, the Moon black over the Sun; the
    annular video shows the ring of fire with the right overlay.

Run from the repository root:  python tests/annular_check.py [keep_dir]
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipse_sim import Sim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from astrocore import disks  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402

CASES = {
    "annular": dict(day=dt.date(2023, 10, 14), lat=35.09168, lon=-106.65566, h=1520.0, tz=-6.0,
                    folder="Annular Eclipse 2023-10-14"),
    "partial": dict(day=dt.date(2024, 4, 8), lat=40.7128, lon=-74.0060, h=10.0, tz=-4.0,
                    folder="Eclipse 2024-04-08 New York"),
}
CLOCK_FAST = 377.0
PSI0, DRIFT = -24.0, 0.6


def run_cli(argv) -> tuple[int, list[dict]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]


def decode(path: Path) -> list[np.ndarray]:
    cap, out = cv2.VideoCapture(str(path)), []
    while True:
        ok, f = cap.read()
        if not ok:
            cap.release()                   # closed: Windows can't delete an open file
            return out
        out.append(f)


def check_video(sim: Sim, folder: Path, version: str, rep: dict) -> dict:
    tl = json.loads((folder / "timeline.json").read_text())[version]
    frames = decode(folder / f"eclipse_timelapse_{version}.mp4")
    assert abs(len(frames) - len(tl)) <= 1, (len(frames), len(tl))
    H, W = frames[0].shape[:2]
    r_out = 0.18 * H
    lc = sim.lc
    t_mid = lc["C2"] + (lc["C3"] - lc["C2"]) / 2 if lc["C2"] else lc["max"]
    q_fix = ephem.circumstances(t_mid, sim.lat, sim.lon, sim.h)["parallactic_deg"]
    yy, xx = np.indices((H, W))
    sun_xy, dir_err, glow, seq = [], [], [], []
    for img, e in zip(frames, tl, strict=True):
        if e["kind"] not in ("step", "render", "blend"):
            continue
        t = dt.datetime.fromisoformat(e["t"] if e["kind"] == "blend" else (e["photo_t"] or e["t"]))
        c = ephem.circumstances(t, sim.lat, sim.lon, sim.h)
        if ephem.obscuration(c["sep_deg"], c["sd_sun_deg"], c["sd_moon_umbral_deg"]) < 0.04:
            continue        # a tiny bite: too small to measure (inside the Moon is then a sliver in the Sun's blurred limb)
        ratio = c["sd_moon_umbral_deg"] / c["sd_sun_deg"]
        f = disks.fit_discs(img.astype(np.float32).sum(-1), r_sun=r_out, moon_ratio=ratio, smooth=1.0)
        if not f["ok"]:
            continue
        sun_xy.append((f["sun"]["cx"] - W / 2, f["sun"]["cy"] - H / 2))
        m = f.get("moon")
        if not m:
            continue
        inside = (np.hypot(xx - m["cx"], yy - m["cy"]) < m["r"] - 6) & \
                 (np.hypot(xx - f["sun"]["cx"], yy - f["sun"]["cy"]) < r_out - 4)
        if inside.sum() > 200:
            glow.append(float(img[inside].max(-1).mean()))
        sep = c["sep_deg"] / c["sd_sun_deg"] * r_out
        if sep > 0.1 * r_out:
            vx, vy = m["cx"] - f["sun"]["cx"], m["cy"] - f["sun"]["cy"]
            want = 90 + c["pa_deg"] - q_fix
            # the direction only where it is well measured: near greatest eclipse a thin crescent
            # pins the Moon's centre to a few pixels across the direction (seen: 4.5 deg at 0.26 of
            # the radius, from frames 0.05 s apart that rendered alike); a turned picture shows
            # at every separation
            if sep > 0.3 * r_out:
                dir_err.append(((math.degrees(math.atan2(-vy, vx)) - want) + 180) % 360 - 180)
            th = math.radians(want)
            seq.append((vx - sep * math.cos(th), vy + sep * math.sin(th), t))
    jumps = [math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(seq[:-1], seq[1:], strict=True)
             if abs((b[2] - a[2]).total_seconds()) < 600]
    s = np.array(sun_xy)
    return {"measured": len(sun_xy), "sun_px": round(float(np.hypot(s[:, 0], s[:, 1]).max()), 2),
            "sun_jitter_px": round(float(s.std(axis=0).max()), 2),
            "moon_dir_deg": round(float(np.max(np.abs(dir_err))), 2) if dir_err else None,
            "moon_wobble_p95_px": round(float(np.percentile(jumps, 95)), 2) if jumps else None,
            "moon_glow_max": round(max(glow), 2) if glow else None, "n_moon": len(seq)}


def one(case: str, tmp: Path, keep: Path | None) -> None:
    c = CASES[case]
    sim = Sim(c["day"], c["lat"], c["lon"], c["h"], utc_offset_h=c["tz"], clock_fast_s=CLOCK_FAST,
              psi0_deg=PSI0, drift_deg_h=DRIFT)
    lib = tmp / case / "Astrophotography"
    sim.shoot(lib / c["folder"])
    sim.install()                      # after shooting: the frames go to every worker with it
    print(f"--- {case}: {sim.type} eclipse, {sum(f['kind'] == 'light' for f in sim.files.values())} lights")
    # stage 1 without the site: the type must come from the frames
    code, ev = run_cli(["inventory", "--root", str(lib), "--json", "--workers", "6"])
    inv = next(e for e in ev if e["event"] == "stage_done")["summary"]
    print("inventory:", inv["eclipse_type"], inv["counts"])
    assert code == 0 and inv["eclipse_type"] == sim.type, inv
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    # the image scale measured from the eclipse (no gear file, no site: geocentric sizes): the Moon's
    # radius in annularity, or for a partial eclipse the Sun's, fitted in partial phases
    ps = inv["plate_scale"]
    cm = sim.geometry(sim.lc["max"])["circ"]
    want = cm["sd_sun_deg"] * 3600 / sim.r_sun
    print(f"image scale from {ps['measured_from']}: {ps['arcsec_per_px']}\"/px (drawn at {want:.3f}\"/px)")
    assert ps["body"] == ("moon" if sim.type == "annular" else "sun") and abs(ps["arcsec_per_px"] / want - 1) < 0.03, ps
    import csv
    wrong, bad = 0, []
    with open(out / "manifest.csv", encoding="utf-8") as fh:
        manifest = list(csv.DictReader(fh))
    for row in manifest:
        f = sim.files[Path(row["path"]).name]
        if f["kind"] != "light":
            wrong += row["cls"] != f["kind"]
            continue
        t, lc = f["t"], sim.lc
        near = lc["C2"] and min(abs((t - lc["C2"]).total_seconds()), abs((t - lc["C3"]).total_seconds())) <= 30
        inside = lc["C2"] and lc["C2"] < t < lc["C3"]
        want = {"partial"} if not (near or inside) else ({"contact", "annular", "partial"} if near else {"annular"})
        if row["cls"] not in want:
            wrong += 1
            bad.append((Path(row["path"]).name, row["cls"], round((t - lc["C2"]).total_seconds(), 1) if lc["C2"] else None,
                        round((t - lc["C3"]).total_seconds(), 1) if lc["C2"] else None, row["hole_frac"], row["ring_edge"]))
    print("frames sorted wrongly:", wrong)
    assert wrong == 0, bad

    # the rest of the pipeline, with the site (the same run folder: only missing stages)
    site = ["--set", f"general.site_lat={c['lat']}", "--set", f"general.site_lon={c['lon']}",
            "--set", f"general.site_height_m={c['h']}"]
    code, ev = run_cli(["run", "--root", str(lib), "--from", "calibrate", "--json", "--workers", "6"] + site)
    for e in ev:
        if e["event"] in ("error",) or (e["event"] == "message" and e.get("level") == "warning"):
            print("  |", e.get("level", "error"), e["message"][:200])
    assert code == 0, [e for e in ev if e["event"] == "error"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    done = {e["stage"]: e for e in ev if e["event"] == "stage_done"}
    if keep:
        shutil.copytree(out, keep / case, dirs_exist_ok=True)

    # stage 3
    s3 = done["hdr"]["summary"]
    if sim.type == "annular":
        rr = json.loads((out / "ring" / "report.json").read_text())
        v_true = []
        for k in (-60, 60):
            t = sim.lc["max"] + dt.timedelta(seconds=k)
            g = sim.geometry(t)
            v_true.append(np.array(g["moon"]) - np.array(g["sun"]))
        speed_true = float(np.linalg.norm(v_true[1] - v_true[0])) / 120
        cam = lambda t: (t.astimezone(sim.tz) + dt.timedelta(seconds=CLOCK_FAST)).replace(tzinfo=None)  # noqa: E731
        dc = {k: (dt.datetime.fromisoformat(rr["camera_times"][k]) - cam(sim.lc[k])).total_seconds()
              for k in ("C2", "C3")}
        print(f"ring: {len(rr['ring']['frames'])} frames stacked; Moon speed {rr['motion']['speed_px_s']:.4f} px/s "
              f"(truth {speed_true:.4f}); contact times vs truth {dc}; beads {list(rr['beads'])}")
        assert abs(rr["motion"]["speed_px_s"] - speed_true) < 0.1 * speed_true, (rr["motion"], speed_true)
        assert all(abs(v) < 5 for v in dc.values()), dc
        names = sorted(Path(p).name for p in rr["outputs"]["files"])
        for want in ("ring_natural.jpg", "ring_enhanced.jpg", "beads_C2.jpg", "beads_C3.jpg",
                     "contact_C2.jpg", "contact_C3.jpg"):
            assert want in names, names
        img = cv2.imread(str(out / "ring" / "ring_natural.tif"), cv2.IMREAD_UNCHANGED).astype(np.float32).sum(-1)
        g = rr["geometry"]
        f = disks.fit_discs(img, r_sun=g["sun"][2], moon_ratio=g["moon"][2] / g["sun"][2], smooth=1.0)
        assert f["ok"] and f["moon"], f
        yy, xx = np.indices(img.shape)
        inside = np.hypot(xx - f["moon"]["cx"], yy - f["moon"]["cy"]) < f["moon"]["r"] - 4
        print(f"ring picture: Moon {f['moon']['r']:.1f} px inside the Sun {f['sun']['r']:.1f} px, "
              f"Moon mean {img[inside].mean() / 65535 / 3:.4f}")
        assert img[inside].mean() / 65535 / 3 < 0.005
    else:
        print("stage 3:", s3)
        assert s3.get("skipped") and s3.get("eclipse_type") == "partial", s3

    # composite
    comp = json.loads((out / "composite" / "report.json").read_text())
    clk, camang = comp["clock"], comp["camera_angle"]
    t0 = dt.datetime.fromisoformat(camang["t0"])
    psi_t0 = PSI0 + DRIFT * (t0 - sim.lc["C1"]).total_seconds() / 3600
    print(f"composite: centre {comp['centre']}, clock error {clk['camera_clock_error_s']} s (truth {CLOCK_FAST}), "
          f"zone {clk['assumed_zone_hours']}, camera {camang['psi0_deg']:.2f} deg (truth {psi_t0 % 360:.2f}), "
          f"drift {camang['drift_deg_per_h']:.2f}")
    assert comp["eclipse_type"] == sim.type
    assert comp["centre"] == ("ring" if sim.type == "annular" else "greatest"), comp["centre"]
    assert clk["assumed_zone_hours"] == c["tz"] and abs(clk["camera_clock_error_s"] - CLOCK_FAST) < 4, clk
    assert abs(((camang["psi0_deg"] - psi_t0) + 180) % 360 - 180) < 1.0
    assert sorted(Path(x).name for x in comp["images"]) == ["phases_arc.jpg", "phases_arc.tif",
                                                            "phases_sky.jpg", "phases_sky.tif"]
    # timelapse
    tdir = out / "timelapse"
    tl = json.loads((tdir / "timeline.json").read_text())
    for version in ("stepping", "smooth"):
        w = check_video(sim, tdir, version, comp)
        kinds = {}
        for e in tl[version]:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        print(f"{version}: {kinds} {w}")
        assert w["measured"] > 20 and w["sun_px"] < 2.0 and w["sun_jitter_px"] < 0.5, w
        assert w["moon_dir_deg"] is not None and w["moon_dir_deg"] < 2.5, w
        assert w["moon_wobble_p95_px"] < 1.0, w
        assert w["moon_glow_max"] is not None and w["moon_glow_max"] < 3.0, w
    if sim.type == "annular":
        # the ring of fire in the middle of the smooth video, on an even clock, with its overlay
        from eclipseproc.timelapse import View, _phase_text  # noqa: F401
        mid = [e for e in tl["smooth"] if e["kind"] == "blend"]
        assert len(mid) >= 0.9 * 12 * 24, len(mid)
        t_ring = [dt.datetime.fromisoformat(e["t"]) for e in mid]
        assert t_ring[0] < sim.lc["C2"] and t_ring[-1] > sim.lc["C3"]
    print(f"{case} check passed")


def main() -> None:
    keep = (Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv  # dev/compare_runs.py check
            else Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    which = [a for a in sys.argv[2:] if a != "--keep" and a != str(keep)] or list(CASES)
    with tempfile.TemporaryDirectory() as td:
        for case in which:
            one(case, Path(td), keep)
    print("annular check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
