"""Stage 4 for a lunar eclipse: the phase sequence.

Uses the HDR moments of stage 3 (lunar/report.json and their stored radiance).

1. clock      The camera's clock (time zone and error unknown): how much of the
              Moon is in Earth's umbra in each moment is matched against the
              ephemeris. A scan over every offset within +/-15 h (1-minute steps),
              then a fine search; or around composite.camera_utc_offset_hours if
              that is set.
2. camera     The camera's angle on the sky (and whether the image is mirrored,
              e.g. by a star diagonal), from the direction of the shadow in each
              partial-phase moment against the ephemeris (composite.solve_camera_angle).
3. phases     `composite.phases` moments evenly spread over the photographed part
              of the eclipse, mid-totality (or greatest eclipse) in the centre; each
              rendered as its own HDR picture (`composite.lunar_brightness` "each"),
              or all on one brightness scale ("true": the Moon darkens as it did).
4. layouts    "sky": along the Moon's real track across the sky, zenith up;
              "arc": on an arc around the centre. Labels: local time.

Outputs in <session>/composite/: phases_sky / phases_arc (.tif, .jpg), report.json.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from astrocore import sunmoon as ephem
from .composite import (_as_utc, _cam_time, _label, _place, _sky_positions, display_matrix, local_time,
                        mirroring_text, setup_mirrored, solve_camera_angle)
from astrocore.events import Reporter
from .lunar import load_store, tone
from .sessions import resolve_lunar

UMBRA_EDGE_K = 0.07      # the measured shadow (darker than 1/30 of sunlit) reaches this far into the penumbra


def predicted_coverage(t_utc) -> float:
    sh = ephem.shadow(t_utc)
    r_eff = sh["r_umbra"] + UMBRA_EDGE_K * (sh["r_penumbra"] - sh["r_umbra"])
    return ephem.umbra_fraction(sh["sep"], r_eff, sh["sd_moon"])


def shadow_angle(z: dict, wb, sunlit: float, t_utc) -> float | None:
    """Direction (image angle, degrees, x right / y up) from the Moon's centre to the
    shadow's centre: the angle at which a circle of the shadow's size, at the
    ephemeris distance, best covers the measured dark part (dark maria barely move
    it, unlike a centroid)."""
    import cv2
    from . import imaging as im
    rad, (cx, cy), r = z["rad"], z["centre"], z["r"]
    k = min(1.0, 100.0 / r)
    if k < 1:
        rad = cv2.resize(rad, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        cx, cy, r = cx * k, cy * k, r * k
    lum = im.luminance(rad * wb)
    yy, xx = np.indices(lum.shape, dtype=np.float32)
    disc = np.hypot(xx - cx, yy - cy) < 0.95 * r
    dark = disc & (lum < sunlit / 30.0)
    f = dark.sum() / max(disc.sum(), 1)
    if not (0.05 < f < 0.95):
        return None
    sh = ephem.shadow(t_utc)
    sep_px = sh["sep"] / sh["sd_moon"] * r
    rad_px = (sh["r_umbra"] + UMBRA_EDGE_K * (sh["r_penumbra"] - sh["r_umbra"])) / sh["sd_moon"] * r

    def score(th):
        x0, y0 = cx + sep_px * math.cos(th), cy - sep_px * math.sin(th)
        pred = disc & (np.hypot(xx - x0, yy - y0) < rad_px)
        return float((pred & dark).sum()) / max(float((pred | dark).sum()), 1.0)
    ths = np.radians(np.arange(0, 360, 2.0))
    sc = np.array([score(t) for t in ths])
    i = int(np.argmax(sc))
    t = ths[i]
    for step in (np.radians(0.5), np.radians(0.1)):
        cand = t + step * np.arange(-4, 5)
        v = [score(c) for c in cand]
        t = cand[int(np.argmax(v))]
    return math.degrees(t)


def solve_lunar_clock(moments: list[dict], ecl: dict, hint_h: float | None = None) -> dict | None:
    """Camera minus UTC (seconds) that best matches measured and predicted umbra coverage."""
    use = [(m["_cam"], m["coverage"]) for m in moments if m.get("coverage") is not None]
    if len(use) < 2:
        return None
    # the ephemeris coverage on a fine grid around the eclipse
    t_a, t_b = ecl["P1"] - dt.timedelta(hours=1), ecl["P4"] + dt.timedelta(hours=1)
    n = int((t_b - t_a).total_seconds() / 20) + 1
    grid_t = [t_a + dt.timedelta(seconds=20 * k) for k in range(n)]
    grid_c = np.array([predicted_coverage(t) for t in grid_t])
    gs = np.array([(t - t_a).total_seconds() for t in grid_t])
    cam_s = np.array([(c.replace(tzinfo=dt.timezone.utc) - t_a).total_seconds() for c, _ in use])
    cov = np.array([c for _, c in use])

    def cost(off):
        s = cam_s - off
        pred = np.interp(s, gs, grid_c, left=0.0, right=0.0)
        r = np.abs(pred - cov)
        return float(np.sum(np.minimum(r, 0.25)))           # robust: a bad moment counts at most 0.25

    if hint_h is not None:
        offs = np.arange(hint_h * 3600 - 1800, hint_h * 3600 + 1801, 30.0)
    else:
        offs = np.arange(-15 * 3600, 15 * 3600 + 1, 60.0)
    cs = np.array([cost(o) for o in offs])
    o = float(offs[int(np.argmin(cs))])
    for step, span in ((5.0, 120.0), (1.0, 10.0)):
        fine = np.arange(o - span, o + span + step / 2, step)
        fc = np.array([cost(x) for x in fine])
        o = float(fine[int(np.argmin(fc))])
    # how well it is pinned down: the informative moments are the partial ones
    informative = int(np.sum((cov > 0.02) & (cov < 0.98)))
    s = cam_s - o
    rms = float(np.sqrt(np.mean((np.interp(s, gs, grid_c, left=0, right=0) - cov) ** 2)))
    return {"offset_s": o, "rms_coverage": rms, "informative_moments": informative, "cost": float(cs.min())}


def _lunar_clock(cs, ecl, gen, moments, rep):
    """Step 1: the camera clock."""
    # ---- 1. clock
    site = None
    if gen.get("site_lat") is not None and gen.get("site_lon") is not None:
        site = {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]), "h": float(gen.get("site_height_m") or 0)}
    hint = cs.get("camera_utc_offset_hours")
    clk = solve_lunar_clock(moments, ecl, float(hint) if hint is not None else None)
    clock = {}
    offset = None
    if clk:
        offset = dt.timedelta(seconds=clk["offset_s"])
        tz_h = round(clk["offset_s"] / 3600)
        clock = {"camera_minus_utc_s": round(clk["offset_s"], 1), "assumed_zone_hours": tz_h,
                 "camera_clock_error_s": round(clk["offset_s"] - tz_h * 3600, 1),
                 "coverage_rms": round(clk["rms_coverage"], 4), "informative_moments": clk["informative_moments"],
                 "source": "Earth's shadow on the Moon against the ephemeris"}
        err = clock["camera_clock_error_s"]
        rep.info(f"camera clock: UTC{tz_h:+d} zone, {abs(err) // 60:.0f} min {abs(err) % 60:.0f} s "
                 f"{'fast' if err > 0 else 'slow'} (from the shadow's coverage in "
                 f"{clk['informative_moments']} partial-phase moments; rms {clk['rms_coverage']:.3f})")
        if clk["informative_moments"] < 2:
            rep.warning("composite: fewer than 2 partial-phase moments: the camera clock is only roughly known")
    for m in moments:
        m["t_utc"] = _as_utc(m["_cam"], offset) if offset is not None else None
    return clock, offset, site


def _camera_angle(cs, lrep, offset, rep, seq, session_out, site):
    """Step 2: the camera angle from the shadow's direction."""
    # ---- 2. camera angle from the shadow's direction
    cam = None
    if offset is not None:
        ph = []
        wb0 = np.array(lrep["white_balance"], np.float32)
        from .lunar import moment_levels
        for m in seq:
            if not (0.05 < (m["coverage"] or 0) < 0.95):
                continue
            z = load_store(m["store"])
            hi, _ = moment_levels(z["rad"] * wb0, z["centre"], z["r"])
            ang = shadow_angle(z, wb0, hi / max(m["level_rel_sunlit"], 1e-9), m["t_utc"])
            if ang is None:
                continue
            m["shadow_dir_fit_deg"] = round(ang, 2)
            a = math.radians(ang)
            ph.append({"moon_vec": (math.cos(a), -math.sin(a)), "pa_sky": ephem.shadow(m["t_utc"])["pa"],
                       "t_utc": m["t_utc"]})
        cam = solve_camera_angle(ph, setup_mirrored(session_out)) if len(ph) >= 2 else None
    mode = cs["orientation"] if (cam and site) else ("north" if cam else "camera")
    if cam:
        rep.info(f"camera angle on the sky {cam['psi0_deg']:.1f} deg{' (mirrored)' if cam['mirrored'] else ''}, "
                 f"drift {cam['drift_deg_per_h']:+.2f} deg/h, fit residual {cam['rms_deg']:.2f} deg")
        rep.info("composite: " + mirroring_text(cam))
    else:
        rep.warning("composite: too few partial-phase moments to find the camera's angle; using the camera's view")
    return cam, mode


def _pick_moments(cs, ecl, offset, seq):
    """Step 3: which moments: the centre, then evenly spread phases."""
    # ---- 3. which moments: the centre, then evenly spread phases
    n = int(cs["phases"])
    centre = None
    if cs["centre"] in ("auto", "corona"):
        tot = [m for m in seq if (m["coverage"] or 0) >= 0.985]
        if tot:
            dmin = min(m["level_rel_sunlit"] for m in tot)
            centre = min((m for m in tot if m["level_rel_sunlit"] <= 1.5 * dmin),
                         key=lambda m: abs((m["t_utc"] - ecl["max"]).total_seconds()) if m["t_utc"] else 0)
        elif offset is not None:
            centre = min(seq, key=lambda m: abs((m["t_utc"] - ecl["max"]).total_seconds()))
    rest = [m for m in seq if m is not centre]
    if len(rest) > n:
        t0, t1 = rest[0]["_cam"], rest[-1]["_cam"]
        targets = [t0 + (t1 - t0) * k / (n - 1) for k in range(n)] if n > 1 else [t0]
        chosen = []
        for tg in targets:
            cand = [m for m in rest if m not in chosen]
            chosen.append(min(cand, key=lambda m: abs((m["_cam"] - tg).total_seconds())))
        rest = sorted(chosen, key=lambda m: m["_cam"])
    elems = sorted(rest + ([centre] if centre else []), key=lambda m: m["_cam"])
    return centre, elems


def _render_and_lay_out(cam, centre, clock, cs, ecl, elems, gen, lrep, ls, main, mode, offset, out, rep, site,
                        summ):
    """Step 4: each moment rendered and laid out; the report."""
    from .render import write_jpeg
    from .render import write_tiff16
    # ---- 4. render each and lay out
    wb = np.array(lrep["white_balance"], np.float32)
    R = float(cs["disk_radius_px"])
    tz_h = clock.get("assumed_zone_hours", 0)
    true_scale = cs.get("lunar_brightness", "each") == "true"
    sunlit_hi = None
    imgs = {}
    for m in elems:
        z = load_store(m["store"])
        m["_z"] = z
    if true_scale:
        # one scale: the sunlit Moon at white, the darkest moment's shadow at shadow_level
        from .lunar import moment_levels
        lev = [moment_levels(m["_z"]["rad"] * wb, m["_z"]["centre"], m["_z"]["r"]) for m in elems]
        sunlit_hi = max(h for h, _ in lev)
        lo_all = min(lo for _, lo in lev)
    for m in elems:
        z = m["_z"]
        if true_scale:
            imgs[m["idx"]] = tone(z["rad"], z["centre"], z["r"], wb, float(ls["shadow_level"]), float(ls["saturation"]),
                                  hi=sunlit_hi, lo=lo_all)
        else:
            imgs[m["idx"]] = tone(z["rad"], z["centre"], z["r"], wb, float(ls["shadow_level"]), float(ls["saturation"]))
        m["mat"] = display_matrix(cam, m["t_utc"], mode,
                                  ephem.moon_sky(m["t_utc"], site["lat"], site["lon"], site["h"])["parallactic_deg"]
                                  if (site and m["t_utc"]) else 0.0)
        lt = local_time(m["t_utc"], gen, tz_h) if m["t_utc"] else m["_cam"]
        m["label"] = lt.strftime("%H:%M")
    gap = 2 * R * float(cs["spacing"])
    files, layouts_done = [], {}
    for layout in cs["layouts"]:
        if layout == "sky" and not (site and offset is not None):
            rep.warning("composite: the sky layout needs the observing site; skipped")
            continue
        gaps = [gap] * (len(elems) - 1)
        if layout == "sky":
            pos, track = _sky_positions([m["t_utc"] for m in elems], site, gaps, body="moon")
            layouts_done["sky"] = track
            label_xy = [(x, y + 1.3 * R) for x, y in pos]
        else:
            ring = [m for m in elems if m is not centre]
            rho = max(float(cs["arc_radius"]) * R, (len(ring) - 1) * gap / math.radians(300))
            dth = gap / rho
            span = dth * (len(ring) - 1)
            ang = [math.pi / 2 + span / 2 - k * dth for k in range(len(ring))]
            it = iter(ang)
            pos, label_xy = [], []
            for m in elems:
                if m is centre:
                    pos.append((0.0, 0.0))
                    label_xy.append((0.0, 1.35 * R))
                else:
                    a = next(it)
                    x, y = rho * math.cos(a), -rho * math.sin(a)
                    pos.append((x, y))
                    label_xy.append((x + math.cos(a) * 1.55 * R, y - math.sin(a) * 1.55 * R))
            pos = np.array(pos)
            layouts_done["arc"] = {"radius_moon_radii": rho / R}
        ext = []
        for (x, y), (lx, ly) in zip(pos, label_xy, strict=True):
            box = [x - 1.15 * R, y - 1.15 * R, x + 1.15 * R, y + 1.15 * R]
            if cs["labels"]:
                box = [min(box[0], lx - 0.7 * R), min(box[1], ly - 0.3 * R), max(box[2], lx + 0.7 * R),
                       max(box[3], ly + 0.3 * R)]
            ext.append(box)
        ext = np.array(ext)
        margin = 0.6 * R
        x0, y0 = ext[:, 0].min() - margin, ext[:, 1].min() - margin
        wpx, hpx = int(math.ceil(ext[:, 2].max() + margin - x0)), int(math.ceil(ext[:, 3].max() + margin - y0))
        canvas = np.zeros((hpx, wpx, 3), np.float32)
        for m, (x, y), (lx, ly) in zip(elems, pos, label_xy, strict=True):
            z = m["_z"]
            _place(canvas, imgs[m["idx"]], z["centre"], (x - x0, y - y0), m["mat"], R / z["r"])
            if cs["labels"]:
                _label(canvas, m["label"], (lx - x0, ly - y0), 0.32 * R)
        base = out / f"phases_{layout}"
        files.append(write_tiff16(base.with_suffix(".tif"), canvas))
        files.append(write_jpeg(base.with_suffix(".jpg"), canvas, cs["jpeg_quality"]))
        rep.info(f"{layout} layout: {len(elems)} images, {wpx} x {hpx} px")

    report = {"status": "ok", "kind": "lunar", "eclipse_type": summ.get("eclipse_type"), "setup_used": main,
              "clock": clock, "camera_angle": None if not cam else
              {k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in cam.items()},
              "orientation": mode, "centre": None if centre is None else centre["idx"],
              "phases": [{"moment": m["idx"], "camera_time": m["cam_time"],
                          "utc": m["t_utc"].isoformat(timespec="seconds") if m["t_utc"] else None,
                          "label": m["label"], "coverage": m["coverage"],
                          "predicted_coverage": round(predicted_coverage(m["t_utc"]), 4) if m["t_utc"] else None}
                         for m in elems],
              "contacts_utc": {k: (v.isoformat(timespec="seconds") if isinstance(v, dt.datetime) else v)
                               for k, v in ecl.items()},
              "layouts": layouts_done, "images": files}
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def run_lunar_composite(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    rep = reporter or Reporter("eclipseproc")
    cs, gen, ls = settings["composite"], settings["general"], settings["lunar"]
    out = session_out / "composite"
    out.mkdir(parents=True, exist_ok=True)
    ldir = resolve_lunar(session_out)
    if ldir is None:
        rep.error("composite: no lunar (HDR Moon) results; run the hdr stage first")
        return {"status": "error"}
    lrep = json.loads((ldir / "report.json").read_text(encoding="utf-8"))
    moments = lrep["moments"]
    for m in moments:
        m["_cam"] = _cam_time(m["cam_time"])
        m["store"] = str(ldir / "moments" / Path(m["store"]).name)
    summ = json.loads((session_out / "summary.json").read_text(encoding="utf-8"))
    le = summ.get("lunar_eclipse") or {}
    ecl = {k: (dt.datetime.fromisoformat(v) if isinstance(v, str) and v[:2] in ("19", "20") else v)
           for k, v in le.items()}
    if not ecl.get("max"):
        rep.error("composite: no lunar eclipse found for these dates")
        return {"status": "error"}
    # the setup with the most moments (bigger Moon on a tie): one image scale in the composite
    setups = {}
    for m in moments:
        setups.setdefault(m["setup"], []).append(m)
    main = max(setups, key=lambda k: (len(setups[k]), max(x["radius_px"] for x in setups[k])))
    seq = sorted(setups[main], key=lambda m: m["_cam"])

    clock, offset, site = _lunar_clock(cs, ecl, gen, moments, rep)

    cam, mode = _camera_angle(cs, lrep, offset, rep, seq, session_out, site)

    centre, elems = _pick_moments(cs, ecl, offset, seq)

    report = _render_and_lay_out(cam, centre, clock, cs, ecl, elems, gen, lrep, ls, main, mode, offset, out, rep,
                                 site, summ)
    return report
