"""Timelapse check against a synthetic eclipse built from the ephemeris.

Built on composite_check's eclipse (Dallas 2024-04-08, camera clock
10 min 41 s fast, camera angle 37 deg drifting 0.8 deg/h, the Sun wandering
around the frame), with the partial phases shot in 40 s bursts every 5 min,
totality shot at four exposures (short ones dark, long ones saturated) over a
corona with streamers, and diamond-ring frames at both contacts. A stand-in
HDR result carries the true corona and each totality frame's alignment.

Checks, on the decoded videos:
  * the Sun stays put (centre within 1.5 px in every partial-phase frame);
  * the Moon is where the ephemeris puts it, relative to the fixed zenith,
    in photographed and rendered frames alike (no jump where they meet);
  * the smooth version renders frames between bursts, the stepping one none;
  * totality does not flicker although the exposures change 500-fold;
  * the Moon over the Sun is black although haze scatters light over it, also
    in the stepping dissolves across burst gaps (no doubled Moon edge);
  * the black Moon in totality is the whole Moon in every frame, although a few
    of the HDR stage's Moon fits are badly off and limb glare spills inward;
  * MP4 and GIF files exist and have the expected frame counts.

Run from the repository root:  python tests/timelapse_check.py [keep_dir]
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
import composite_check as T  # noqa: E402
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import disks  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from eclipseproc import frames as F  # noqa: E402
from eclipseproc.calibrate import run_calibrate  # noqa: E402
from eclipseproc.composite import run_composite  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from eclipseproc.timelapse import run_timelapse  # noqa: E402

C = T.C
MID = C["C2"] + (C["C3"] - C["C2"]) / 2
CLIP = 15000.0


def geometry(t_utc):
    """Sun centre, Moon centre and radius (image px), camera angle psi (rad)."""
    c = ephem.circumstances(t_utc, T.LAT, T.LON, T.HGT)
    hrs = (t_utc - C["C1"]).total_seconds() / 3600
    psi = math.radians(T.PSI0 + T.DRIFT * hrs)
    ts = (t_utc - C["C1"]).total_seconds()
    sx, sy = T.W / 2 + 160 * math.sin(ts / 900), T.H / 2 + 70 * math.cos(ts / 700)
    pa = math.radians(c["pa_deg"])
    sep = c["sep_deg"] / c["sd_sun_deg"] * T.R_SUN
    d = np.array([-math.sin(pa), math.cos(pa)]) * sep
    v = np.array([[math.cos(psi), -math.sin(psi)], [math.sin(psi), math.cos(psi)]]) @ d
    rm = T.R_SUN * c["sd_moon_deg"] / c["sd_sun_deg"]
    return (sx, sy), (sx + v[0], sy - v[1]), rm, psi


def corona_frame(t_utc, exp, seed, bead=False):
    rng = np.random.default_rng(seed)
    (sx, sy), (mx, my), rm, psi = geometry(t_utc)
    r = np.hypot(T.xx - sx, T.yy - sy) / T.R_SUN
    th = np.arctan2(T.yy - sy, T.xx - sx) + psi                  # streamers fixed on the sky
    cor = 6.0e5 * np.maximum(r, 1.0) ** -3.2 * (1 + 0.8 * np.cos(2 * th) ** 8 + 0.3 * np.cos(5 * th) ** 4)
    cor = np.where(np.hypot(T.xx - mx, T.yy - my) < rm, 30.0, cor)
    if bead:                                     # the last sliver of photosphere, on the Moon's limb toward the Sun
        d = max(math.hypot(sx - mx, sy - my), 1e-6)
        bx, by = mx + (sx - mx) / d * rm, my + (sy - my) / d * rm
        cor = cor + 4.0e8 * np.exp(-((T.xx - bx) ** 2 + (T.yy - by) ** 2) / 72)      # with its glare
    sig = (cor * exp) * np.array([0.9, 1.0, 0.8])[T.cidx]
    raw = T.BLACK + sig + rng.normal(0, 1, sig.shape) * np.sqrt(0.42 * np.maximum(sig, 0) + 49)
    return np.minimum(raw, CLIP).astype(np.float32)


FR: dict = {}


def fake_read_mosaic(path):
    p = FR[Path(path).name]
    if p["kind"] in ("corona", "bead"):
        img = corona_frame(p["t"], p["exp"], p["seed"], bead=p["kind"] == "bead")
        if p["kind"] == "corona":                # the bright inner corona's glare spills over the Moon's edge
            img = np.minimum(img + 0.5 * cv2.GaussianBlur(img - T.BLACK, (0, 0), 0.08 * T.R_SUN), CLIP)
    else:
        img = T.frame(p["kind"], p.get("t"), p["seed"])
        if p["kind"] == "light":                 # haze: a few % of the Sun's light scattered, over the Moon too
            img = img + 0.05 * cv2.GaussianBlur(img - T.BLACK, (0, 0), 0.25 * T.R_SUN)
        if p["kind"] == "light":                 # seeing: each frame blurred differently (noisy limb fits)
            sig = float(np.random.default_rng(9000 + p["seed"]).uniform(1.5, 5.0))
            for dy in (0, 1):
                for dx in (0, 1):
                    img[dy::2, dx::2] = cv2.GaussianBlur(img[dy::2, dx::2], (0, 0), sig / 2)
    return img, {"black": [T.BLACK] * 4, "white": 16383.0, "cfa": T.CFA, "shape": (T.H, T.W)}


def build(tmp: Path) -> tuple[Path, list]:
    sess = tmp / "session"
    sess.mkdir()
    rows, seed, tot = [], 0, []

    def add(kind, cls, t_utc, exp):
        nonlocal seed
        seed += 1
        name = f"{kind}_{seed:05d}.CR2"
        FR[name] = {"kind": kind, "t": t_utc, "seed": seed, "exp": exp}
        T.FRAMES[name] = FR[name]
        cam = (t_utc.astimezone(T.CDT) + dt.timedelta(seconds=T.CLOCK_FAST)).replace(tzinfo=None)
        rows.append({"path": str(tmp / name), "cls": cls, "auto_class": cls, "iso": 100, "exposure_s": exp,
                     "timestamp": cam.isoformat(timespec="milliseconds"), "t_rel_s": 0, "sharpness": 1.0,
                     "height": T.H, "peak_snr": 20})
        return name

    base = C["C1"] - dt.timedelta(hours=1)
    for _ in range(10):
        add("bias", "bias", base, 1 / 4000)
    for _ in range(10):
        add("flat", "flat", base, 1 / 640)
    t = C["C1"] + dt.timedelta(seconds=120)
    while t < C["C4"] - dt.timedelta(seconds=60):                 # 40 s bursts every 5 min
        if not (C["C2"] - dt.timedelta(seconds=40) < t < C["C3"] + dt.timedelta(seconds=40)):
            for k in range(11):
                add("light", "partial", t + dt.timedelta(seconds=4 * k), 0.002)
        t += dt.timedelta(minutes=5)
    for c_, sgn in (("C2", -1), ("C3", 1)):                     # diamond rings
        for k in range(3):
            add("bead", "contact", C[c_] + dt.timedelta(seconds=sgn * (3 + 2 * k)), 0.001)
    exps = [1 / 2000, 1 / 250, 1 / 30, 1 / 4]
    t = C["C2"] + dt.timedelta(seconds=4)
    i = 0
    while t < C["C3"] - dt.timedelta(seconds=4):
        tot.append(add("corona", "totality", t, exps[(i // 3) % 4]))
        t += dt.timedelta(seconds=3)
        i += 1
    with open(sess / "manifest.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    cm = ephem.circumstances(MID, T.LAT, T.LON, T.HGT)
    r_moon = T.R_SUN * cm["sd_moon_deg"] / cm["sd_sun_deg"]
    (sess / "summary.json").write_text(json.dumps({"plate_scale": {"moon_radius_px": r_moon}}))
    # stand-in HDR: true corona radiance in the first totality frame's grid + every frame's alignment
    ref = tot[0]
    t_ref = FR[ref]["t"]
    (sx0, sy0), (mx0, my0), rm0, psi0 = geometry(t_ref)
    (_, _), (mxm, mym), rmm, _ = geometry(MID)
    hdr = sess / "hdr"
    hdr.mkdir()
    r = np.hypot(T.xx - sx0, T.yy - sy0) / T.R_SUN
    th = np.arctan2(T.yy - sy0, T.xx - sx0) + psi0
    cor = 6.0e5 * np.maximum(r, 1.0) ** -3.2 * (1 + 0.8 * np.cos(2 * th) ** 8 + 0.3 * np.cos(5 * th) ** 4)
    # Moon at mid-totality in the ref grid
    dmid = np.array([mxm, mym]) - np.array(geometry(MID)[0])
    rot = lambda a: np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])  # noqa: E731  (image, y down)
    psim = geometry(MID)[3]
    mid_ref = np.array([sx0, sy0]) + rot(psi0 - psim) @ dmid
    # the HDR's hole is smaller than the Moon: it moves during totality, so other frames
    # fill in its edges (behind any one frame's Moon there is HDR corona)
    cor[np.hypot(T.xx - mid_ref[0], T.yy - mid_ref[1]) < 0.9 * rmm] = 0
    lin = np.repeat((cor / 6.0e5 * 4)[..., None], 3, -1).astype(np.float32)
    cv2.imwrite(str(hdr / "corona_linear_float32.tif"), lin)
    cv2.imwrite(str(hdr / "corona_natural_black-moon.tif"),
                (np.clip(np.arcsinh(lin * 20) / np.arcsinh(80), 0, 1) * 65535).astype(np.uint16))
    (hdr / "report.json").write_text(json.dumps({
        "geometry": {"moon_mid": mid_ref.tolist(), "sun_center": [sx0, sy0], "r_moon": rmm},
        "outputs": {"crop": [0, T.H, 0, T.W], "white_balance": [1.0, 1.0, 1.0]}, "resolution": "full"}))
    frames = []
    for k, name in enumerate(tot):
        (sx, sy), (mx, my), rm, psi = geometry(FR[name]["t"])
        if k in (10, 11, 12, 30):                       # the hdr stage's Moon fit badly off in a few frames
            rm = rm * (0.87 if k != 30 else 0.91)
        a = rot(psi - psi0)                      # ref image vector -> this frame's image vector
        m = np.vstack([np.hstack([a, (np.array([sx, sy]) - a @ np.array([sx0, sy0]))[:, None]]), [0, 0, 1]])  # 3x3, as the hdr stage stores it
        frames.append({"file": name, "path": str(tmp / name), "run": "x", "iso": 100, "exp": FR[name]["exp"],
                       "m": m.tolist(), "moon": [mx, my, rm]})
    (hdr / "frames.json").write_text(json.dumps({"grid": "full", "shape": [T.H, T.W], "ref": ref, "frames": frames}))
    return sess, tot


def decode(path):
    cap = cv2.VideoCapture(str(path))
    out = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        out.append(f)
    cap.release()                           # closed: Windows can't delete an open file
    return out


def main() -> int:
    F.read_mosaic = fake_read_mosaic
    with tempfile.TemporaryDirectory() as td:
        sess, _tot = build(Path(td))
        _spawn.share((sys.modules[__name__], "FR"))
        W, H, fps = 960, 540, 12
        settings = load_config(overrides={
            "calibrate": {"workers": 2}, "composite": {"workers": 2},
            "general": {"site_lat": T.LAT, "site_lon": T.LON, "site_height_m": T.HGT},
            "timelapse": {"width": W, "height": H, "fps": fps, "partial_seconds": 10, "totality_seconds": 6,
                          "workers": 2, "step_hold_frames": 2, "gif_width": 320}})
        quiet = Reporter("t", stream_human=io.StringIO())
        run_calibrate(sess / "manifest.csv", sess, settings, reporter=quiet)
        comp = run_composite(sess, settings, reporter=quiet)
        assert comp["status"] == "ok", comp
        log = io.StringIO()
        rep = run_timelapse(sess, settings, reporter=Reporter("t", stream_human=log))
        print(log.getvalue().strip().replace("\n", "\n  | "))
        assert rep["status"] == "ok", rep
        keep = (Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv  # dev/compare_runs.py check
            else Path(sys.argv[1]) if len(sys.argv) > 1 else None)
        if keep:                                     # copied before the checks, for inspection on failure
            import shutil
            shutil.copytree(sess / "timelapse", keep, dirs_exist_ok=True)
        print("videos:", rep["videos"])
        names = sorted(Path(f).name for f in rep["files"])
        assert names == ["eclipse_timelapse_smooth.gif", "eclipse_timelapse_smooth.mp4",
                         "eclipse_timelapse_stepping.gif", "eclipse_timelapse_stepping.mp4"], names
        assert rep["videos"]["stepping"]["rendered_frames"] == 0
        assert rep["videos"]["smooth"]["rendered_frames"] > 0
        tl = json.loads((sess / "timelapse" / "timeline.json").read_text())
        r_out = settings["timelapse"]["sun_radius"] * H
        cmid = ephem.circumstances(MID, T.LAT, T.LON, T.HGT)
        q_fix = cmid["parallactic_deg"]
        worst = {}
        for version in ("stepping", "smooth"):
            frames = decode(sess / "timelapse" / f"eclipse_timelapse_{version}.mp4")
            entries = tl[version]
            assert abs(len(frames) - len(entries)) <= 1, (version, len(frames), len(entries))
            sun_err, dir_err, sep_err, kinds = [], [], [], {}
            sun_xy, moon_err_seq, tot_imgs = [], [], []
            tot_ring, limb_ratio = [], []
            moon_glow, tot_disc = [], []
            r_moon_exp = r_out * cmid["sd_moon_deg"] / cmid["sd_sun_deg"]
            yy, xx = np.indices((H, W))
            ring = (np.hypot(xx - W / 2, yy - H / 2) > 1.3 * r_out) & (np.hypot(xx - W / 2, yy - H / 2) < 1.8 * r_out)
            for img, e in zip(frames, entries, strict=True):
                kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
                t = dt.datetime.fromisoformat(e["photo_t"] or e["t"])     # photographs: their own time
                lum = img.astype(np.float32).sum(-1)
                if e["kind"] in ("step", "render", "blend"):      # blends: dissolves between stacks
                    c = ephem.circumstances(t, T.LAT, T.LON, T.HGT)
                    from eclipseproc.timelapse import obscuration
                    if obscuration(c["sep_deg"], c["sd_sun_deg"], c["sd_moon_deg"]) < 0.03:
                        continue                                           # a tiny bite: too small to measure
                    f = disks.fit_discs(lum, r_sun=r_out, moon_ratio=c["sd_moon_deg"] / c["sd_sun_deg"], smooth=1.0)
                    if not f["ok"]:
                        continue
                    sun_err.append(math.hypot(f["sun"]["cx"] - W / 2, f["sun"]["cy"] - H / 2))
                    if f.get("moon"):                # the Moon over the Sun must be black, not hazy glow
                        inside = (np.hypot(xx - f["moon"]["cx"], yy - f["moon"]["cy"]) < f["moon"]["r"] - 6) & \
                                 (np.hypot(xx - f["sun"]["cx"], yy - f["sun"]["cy"]) < r_out - 4)
                        if inside.sum() > 200:
                            moon_glow.append((e["kind"], float(img[inside].max(-1).mean())))
                    sun_xy.append((f["sun"]["cx"] - W / 2, f["sun"]["cy"] - H / 2))
                    if f.get("moon") and c["sep_deg"] / c["sd_sun_deg"] > 0.15:
                        vx, vy = f["moon"]["cx"] - f["sun"]["cx"], f["moon"]["cy"] - f["sun"]["cy"]
                        got = math.degrees(math.atan2(-vy, vx))
                        want = 90 + c["pa_deg"] - q_fix
                        dir_err.append((e["kind"], ((got - want) + 180) % 360 - 180))
                        sep_err.append((e["kind"], math.hypot(vx, vy) - c["sep_deg"] / c["sd_sun_deg"] * r_out))
                        # Moon error vector vs the ephemeris, frame after frame: wobble shows as jumps
                        th = math.radians(want)
                        sep_m = c["sep_deg"] / c["sd_sun_deg"] * r_out
                        moon_err_seq.append((vx - sep_m * math.cos(th), vy + sep_m * math.sin(th), t))
                elif e["kind"] == "real_tot" and e.get("frame_kind") == "totality":
                    tot_ring.append(float(lum[ring].mean()))
                    # the black disc is the whole Moon: no grey band of limb glare inside it
                    near = np.hypot(xx - W / 2, yy - H / 2) < 1.3 * r_out
                    tot_disc.append(math.sqrt(float((near & (img.max(-1) < 12)).sum()) / math.pi) - r_moon_exp)
                    tot_imgs.append(cv2.resize(lum, (W // 4, H // 4), interpolation=cv2.INTER_AREA))
                    # the inner corona, right outside the Moon, must be its brightest part
                    rr_ = np.hypot(xx - W / 2, yy - H / 2)
                    inner = (rr_ > 1.12 * r_out) & (rr_ < 1.2 * r_out)
                    limb_ratio.append(float(lum[inner].mean() / max(lum[ring].mean(), 1e-6)))
            def mx_(lst, k=None):
                v = [abs(x[1]) for x in lst if k is None or x[0] == k] if lst and isinstance(lst[0], tuple) else [abs(x) for x in lst]
                return round(max(v), 2) if v else None
            cv_tot = float(np.std(tot_ring) / np.mean(tot_ring)) if tot_ring else float("nan")
            worst[version] = {"kinds": kinds, "sun_px": mx_(sun_err), "moon_dir_deg_photo": mx_(dir_err, "step"),
                              "moon_dir_deg_rendered": mx_(dir_err, "render"), "moon_sep_px_photo": mx_(sep_err, "step"),
                              "moon_sep_px_rendered": mx_(sep_err, "render"), "totality_flicker": round(cv_tot, 4),
                              "n_measured": len(sun_err)}
            # frame-to-frame change of the Moon's error: the measuring fit has a bias on
            # seeing-blurred photos (a few px, flipping sign across totality) but it is the
            # same from one frame to the next, so jumps show real wobble
            jumps = [math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(moon_err_seq[:-1], moon_err_seq[1:], strict=True)
                     if abs((b[2] - a[2]).total_seconds()) < 600]
            w = worst[version]
            w["moon_wobble_px"] = round(max(jumps), 2) if jumps else None
            w["moon_wobble_p95_px"] = round(float(np.percentile(jumps, 95)), 2) if jumps else None
            w["sun_jitter_px"] = round(float(np.std(np.array(sun_xy), axis=0).max()), 2) if sun_xy else None
            holds = [float(np.abs(a - b).mean()) < 0.02 for a, b in zip(tot_imgs[:-1], tot_imgs[1:], strict=True)]
            w["totality_held_frames"] = round(sum(holds) / max(len(holds), 1), 3)
            w["moon_glow_max"] = round(max(g for _k, g in moon_glow), 2) if moon_glow else None
            w["tot_disc_px"] = [round(min(tot_disc), 2), round(max(tot_disc), 2)] if tot_disc else None
            print(version, w)
            assert w["n_measured"] >= 10 and w["sun_px"] < 2.0, w     # (absolute: fit bias on blurred photos)
            assert w["sun_jitter_px"] < 0.5, w                    # the Sun stays put
            # the Moon moves smoothly, no back and forth (thin crescents measure worst)
            assert w["moon_wobble_p95_px"] < 2.0 and w["moon_wobble_px"] < 3.5, w
            assert w["totality_held_frames"] < 0.15, w            # no freeze-then-jump in totality
            assert w["moon_glow_max"] is not None and w["moon_glow_max"] < 3.0, w     # haze glow on the Moon
            assert w["tot_disc_px"] and -2.5 < w["tot_disc_px"][0] and w["tot_disc_px"][1] < 3.0 \
                and w["tot_disc_px"][1] - w["tot_disc_px"][0] < 2.0, w     # Moon disc: whole and steady
            assert w["moon_dir_deg_photo"] is not None and w["moon_dir_deg_photo"] < 2.0, w
            assert w["moon_sep_px_photo"] < 5.0, w                # (fit bias on blurred photos, see above)
            if version == "smooth":
                assert w["moon_dir_deg_rendered"] is not None and w["moon_dir_deg_rendered"] < 2.0, w
                assert w["moon_sep_px_rendered"] < 5.0, w       # rendered edges are soft like the photos (same fit bias)
            assert len(tot_ring) >= 10 and cv_tot < 0.03, (len(tot_ring), cv_tot)
            print(version, "inner corona / 1.3-1.8 R brightness:", round(min(limb_ratio), 2))
            assert min(limb_ratio) > 1.05, min(limb_ratio)
        # diamond rings: a white bead in the contact frames
        frames = decode(sess / "timelapse" / "eclipse_timelapse_stepping.mp4")
        beads = [int((f.min(axis=-1) > 245).sum()) for f, e in zip(frames, tl["stepping"], strict=True)
                 if e.get("frame_kind") == "contact" and (e.get("w") is None or min(e["w"], 1 - e["w"]) < 0.02)]
        print("white pixels in the diamond-ring frames:", beads)
        assert beads and min(beads) >= 4, beads
        from PIL import Image
        for version in ("stepping", "smooth"):
            with Image.open(sess / "timelapse" / f"eclipse_timelapse_{version}.gif") as g:   # closed after
                assert g.n_frames >= len(tl[version]) // 2 - 1, (g.n_frames, len(tl[version]))
    print("timelapse check passed")
    return 0


if __name__ == "__main__":
    _spawn.start_method()
    raise SystemExit(main())
