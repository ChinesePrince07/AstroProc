"""Per-frame sky checks with ASTAP (optional): is the comet where it should be, and do the
frames line up on the sky?

With ASTAP installed (see platesolve.py), the locate stage solves the reference frame, every
frame that couldn't be aligned on the stars, and a sample of the others spread over the night
(platesolve.frames: "auto"; "all" solves every frame; "off"). Then:

1. With JPL Horizons, each solved frame's tracked object is compared with where the comet
   should be at that moment. If all frames are off by the same amount along the comet's path,
   the camera clock is off (the offset is reported as site.clock_offset_s); positions are then
   judged after that shift. A frame whose object is further than platesolve.max_offset_arcmin
   from the comet is searched again near the right spot; if there is no coma there it is left
   out as "not the comet" (a star or planet framed by mistake, or the comet outside the field).
2. Frames that share too few stars with the others are aligned through their sky positions.
3. Frames aligned on the stars are checked against the sky: when the two disagree by more than
   a few pixels, the star match was wrong and the sky alignment is used.

Without ASTAP nothing here runs and locate works as before.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import stack as _dstack
from astrocore import stars as _stars

from . import ephem as _ephem
from astrocore import platesolve as _ps


def _mode(ps: dict) -> str:
    if ps.get("enabled", "auto") in (False, "false", "off", "no", 0):
        return "off"
    return str(ps.get("frames", "auto")).lower()


def pick_frames(order: list[str], ref: str, aligned: set[str], sample: int) -> list[str]:
    """The reference, every frame not aligned on the stars, and `sample` others spread in time."""
    pick = [ref] + [p for p in order if p not in aligned and p != ref]
    rest = [p for p in order if p not in pick]
    if rest and sample > 0:
        idx = np.unique(np.linspace(0, len(rest) - 1, min(sample, len(rest))).round().astype(int))
        pick += [rest[i] for i in idx]
    return pick


def consensus(off: dict[str, np.ndarray], pa_motion: float | None, speed_arcmin_min: float | None,
              lim: float, max_clock_h: float) -> tuple[np.ndarray, float | None]:
    """Common offset (east, north arcmin) of the frames' objects from the ephemeris, if it looks like a
    clock error: most frames off by about the same amount, along the comet's path. Returns the
    shift to allow for and the clock error in minutes (None: no clock error)."""
    if len(off) < 2 or pa_motion is None or not speed_arcmin_min:
        return np.zeros(2), None
    v = np.array(list(off.values()))
    med = np.median(v, axis=0)
    if math.hypot(*med) <= lim:
        return np.zeros(2), None
    close = np.hypot(*(v - med).T) <= lim
    if close.mean() < 0.6:
        return np.zeros(2), None
    u = np.array([math.sin(math.radians(pa_motion)), math.cos(math.radians(pa_motion))])   # east, north
    along = float(med @ u)
    cross = float(abs(med @ np.array([u[1], -u[0]])))
    minutes = along / speed_arcmin_min
    if cross > lim or abs(minutes) > 60 * max_clock_h:
        return np.zeros(2), None
    return med, minutes


def _comet_track(library, order, ref, rep, session, settings, t0, tmin):
    """The comet's position at each frame's time (Horizons)."""
    # the comet's position at each frame's time (Horizons)
    from .skygeom import site_and_clock
    site, _ = site_and_clock(settings, ref, rep, quiet=True)
    es = settings["ephemeris"]
    rows, target = None, "the comet"
    clock = dt.timedelta(seconds=float(settings["site"]["clock_offset_s"] or 0))

    def utc(p):
        return _ephem.to_utc(t0 + clock + dt.timedelta(minutes=tmin[p]), site["timezone"])
    des = es["designation"] or _ephem.designation_from_name(session.object if session else "")
    if es["enabled"] and des:
        try:
            cache = (library / settings["general"]["output_dirname"] / "_calibration" / "cometproc" / "horizons") \
                if library else None
            q = _ephem.query(des, utc(order[0]), utc(order[-1]), site, es["step_min"], es["timeout_s"], cache)
            if q["ok"]:
                rows, target = q["rows"], q["target"]
        except Exception:  # noqa: BLE001 - time zone not understood etc.: no position check
            rows = None
    return rows, target, utc


def _solve_frames(cal_dir, exe, frames, meta, out, out_d, ps, ref, rep, rows, utc):
    """The frames plate-solved: the reference first (hinted by the comet's position), then the others near it.
    The frames plate-solved: the reference first (hinted by the comet's position), then the others near it."""
    # solve: the reference first (hinted by the comet's position), then the others near it
    workdir = out / "platesolve"
    extra = ["-D", str(ps["database"])] if ps.get("database") else []
    lum_cache: dict[str, np.ndarray] = {}

    def lum_of(p):
        if p not in lum_cache:
            _, mt, img, _ = _dstack._load_calibrated(p, meta[p]["group"], str(cal_dir))
            lum_cache.clear()
            lum_cache[p] = _frames.superpixel(img, mt["cfa"]).mean(axis=2)
        return lum_cache[p]
    from . import gearcheck
    co = gearcheck.read(out)
    pu, focal = co.get("pixel_um"), co.get("focal_mm")
    scale_half = 2 * 206.265 * pu / focal if pu and focal else None
    hint = None
    if rows is not None:
        r = _ephem.at(rows, utc(ref))
        hint = (r["ra"], r["dec"], float(ps.get("radius_deg", 10)))
    rep.info(f"plate solving {len(frames)} frame{'s' if len(frames) != 1 else ''} with {Path(exe).name} ...")
    for i, p in enumerate(frames, 1):
        rep.progress(i, len(frames), "plate solving")
        out_d["tried"] += 1
        try:
            lum = lum_of(p)
            w, msg = _ps.solve(exe, lum, Path(p).stem, workdir, scale_half=scale_half,
                               ra_deg=hint[0] if hint else None, dec_deg=hint[1] if hint else None,
                               radius_deg=hint[2] if hint else 180, timeout_s=float(ps.get("timeout_s", 180)),
                               extra=extra)
        except Exception as e:  # noqa: BLE001
            w, msg = None, f"{type(e).__name__}: {e}"
        if w is None:
            if p == ref:
                rep.warning(f"plate solve of the reference frame: {msg}")
            continue
        out_d["wcs"][p] = w
        out_d["solved"] += 1
        if p == ref or hint is None:
            rd = w.pix2world(np.array(lum.shape[::-1]) / 2.0)[0]
            fov = math.hypot(*lum.shape) * w.scale_arcsec / 3600
            hint = (float(rd[0]), float(rd[1]), max(2.0, 3 * fov))
            scale_half = w.scale_arcsec
    return lum_cache


def _check_comet_position(lim, out_d, ps, ref, remeasure, res, rows, shape_half, target, utc):
    """Check 1: is the comet where Horizons puts it?"""
    # 1. the comet where Horizons puts it?
    if rows is not None:
        off, pred = {}, {}
        for p, w in out_d["wcs"].items():
            r = _ephem.at(rows, utc(p))
            mx, my = res[p]["comet"]["x"], res[p]["comet"]["y"]
            ra, dec = w.pix2world([mx, my])[0]
            off[p] = np.array([((ra - r["ra"] + 180) % 360 - 180) * math.cos(math.radians(r["dec"])) * 60,
                               (dec - r["dec"]) * 60])
            pred[p] = r
        mo = _ephem.motion(pred[ref] if ref in pred else next(iter(pred.values())))
        shift, minutes = consensus(off, mo["pa_deg"], mo["speed_arcsec_min"] / 60, lim,
                                   float(ps.get("max_clock_error_h", 14)))
        if minutes is not None:
            out_d["clock_offset_min"] = minutes
            out_d["notes"].append(
                f"the comet sits {math.hypot(*shift):.1f}' along its path from where Horizons puts it at the camera's "
                f"times: the camera clock looks {abs(minutes):.0f} min {'slow' if minutes > 0 else 'fast'} "
                f"(set site.clock_offset_s to {minutes * 60:+.0f}, or check site.timezone)")
        for p, o in off.items():
            d = float(math.hypot(*(o - shift)))
            if d <= lim:
                continue
            w = out_d["wcs"][p]
            r = pred[p]
            # where the comet should be in this frame (allowing for a clock error)
            ra_c = r["ra"] + shift[0] / 60 / max(math.cos(math.radians(r["dec"])), 1e-6)
            dec_c = r["dec"] + shift[1] / 60
            px = w.world2pix([ra_c % 360, dec_c])[0]
            h, wd = shape_half
            inside = 0 <= px[0] < wd and 0 <= px[1] < h
            new = None
            if inside and remeasure is not None:
                new = remeasure(p, 2 * px + 0.5, lim * 60 / w.scale_arcsec)
            if new is not None and new.get("ok"):
                ra2, dec2 = w.pix2world([new["comet"]["x"], new["comet"]["y"]])[0]
                o2 = np.array([((ra2 - r["ra"] + 180) % 360 - 180) * math.cos(math.radians(r["dec"])) * 60,
                               (dec2 - r["dec"]) * 60])
                if math.hypot(*(o2 - shift)) <= lim:
                    out_d["remeasured"][p] = new
                    out_d["notes"].append(f"{Path(p).name}: the bright object {d:.1f}' from {target} wasn't it; "
                                          f"the comet found where it should be")
                    continue
            if inside:
                why = (f"not the comet: the tracked object is {d:.1f}' from where {target} should be, and "
                       "there is no coma there")
            else:
                why = (f"not the comet: {target} is outside this frame ({d:.1f}' from the tracked object, "
                       "a star or planet framed by mistake?)")
            out_d["drop"][p] = why


def _check_alignment(out_d, ps, ref, shape_half, star_m, wref):
    """Checks 2 and 3: the frames' alignment through the sky."""
    # 2./3. alignment through the sky
    if wref is not None:
        c = np.array([shape_half[1] / 2.0, shape_half[0] / 2.0])
        for p, w in out_d["wcs"].items():
            if p == ref or p in out_d["drop"]:
                continue
            m = _ps.transform_between(w, wref, shape_half)
            if p not in star_m:
                out_d["sky_m"][p] = (m, "sky (plate solve)")
                continue
            pts = np.array([c, c * 0.4, c * 1.6])
            dev = float(np.max(np.hypot(*(_stars.apply(m, pts) - _stars.apply(np.asarray(star_m[p]), pts)).T)))
            if dev > float(ps.get("max_star_sky_px", 3.0)):
                out_d["sky_m"][p] = (m, "sky (star match disagreed)")
                out_d["notes"].append(f"{Path(p).name}: the star alignment was {2 * dev:.0f} px off the plate solve: "
                                      "aligned through the sky")


def sky_checks(settings: dict, session, res: dict, meta: dict, order: list[str], tmin: dict, t0: dt.datetime,
               star_m: dict, ref: str, cal_dir: Path, out: Path, library: Path | None, rep,
               remeasure=None) -> dict:
    """Solve frames and check them (see the module notes). Returns what to change:
    {"wcs": {path: WCS (half res)}, "drop": {path: reason}, "remeasured": {path: measurement},
     "sky_m": {path: (transform, why)}, "notes": [...], "clock_offset_min": float | None, ...}."""
    ps = settings.get("platesolve", {})
    out_d = {"wcs": {}, "drop": {}, "remeasured": {}, "sky_m": {}, "notes": [], "clock_offset_min": None,
             "solved": 0, "tried": 0, "status": "off"}
    mode = _mode(ps)
    if mode == "off":
        return out_d
    exe = _ps.find_astap(settings, library)
    if not exe:
        out_d["status"] = "ASTAP not installed"
        return out_d
    frames = order if mode == "all" else pick_frames(order, ref, set(star_m), int(ps.get("sample_frames", 6)))
    lim = float(ps.get("max_offset_arcmin", 3))

    rows, target, utc = _comet_track(library, order, ref, rep, session, settings, t0, tmin)

    lum_cache = _solve_frames(cal_dir, exe, frames, meta, out, out_d, ps, ref, rep, rows, utc)
    out_d["status"] = f"{out_d['solved']} of {out_d['tried']} frames solved"
    if not out_d["solved"]:
        out_d["notes"].append("plate solving found no solution for any frame")
        return out_d
    shape_half = lum_cache[next(iter(lum_cache))].shape if lum_cache else None
    if shape_half is None:
        return out_d
    wref = out_d["wcs"].get(ref)

    _check_comet_position(lim, out_d, ps, ref, remeasure, res, rows, shape_half, target, utc)

    _check_alignment(out_d, ps, ref, shape_half, star_m, wref)
    return out_d
