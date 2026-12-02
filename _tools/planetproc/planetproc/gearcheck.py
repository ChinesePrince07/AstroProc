"""The gear behind each capture, from the shared gear file (AstroProc's Gear tab), checked against
the capture.

The gear file is the only source of pixel size, focal length and mirroring; planetproc has no
settings of its own for them. A run names a setup (--gear-setup NAME) or leaves it to the file
(auto): a folder assigned a setup in the Gear tab, else a lens setup for the EXIF focal length
(still-image bursts), else the camera's locked telescope setup. Planetary videos have no EXIF
focal length, so for them it is the camera's locked setup or a folder override; Barlows and
reducers in the setup count.

Checks (a capture that fails one is held back and the run pauses for you to confirm;
--gear-confirmed carries on):

* after the scan, against the capture's headers (SER/AVI instrument, SharpCap settings, EXIF): a
  different camera model; a lens focal length that isn't the setup's; a lens focal length on a
  telescope setup, or none on a lens setup (bursts); a capture no setup matches (auto);
* after the frames are extracted, against what is measured: the planet's disc diameter in pixels
  versus the size the setup's image scale gives for the planet's angular diameter that night
  (JPL Horizons, else a built-in ephemeris). More than 10 % off usually means a Barlow or reducer
  missing from the setup; the effective focal length the measurement implies is given.

The check is recorded in each capture's session.json and report.json ("gear") and in the
catalogue (gear_setup, gear_check).
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from . import _lucky  # noqa: F401 - checks astrocore's version first
# The header check (which setup, what disagrees with the capture's headers), the setup record and the
# pick among a camera's setups by the measured scale are astrocore.lucky.gearcheck's, shared with
# solarproc and lunarproc; what is planetproc's own is measuring the planet's disc below.
from astrocore.lucky.gearcheck import (AUTO, NOT_A_CAMERA, PICK_TOLERANCE, SCALE_TOLERANCE,  # noqa: F401
                                       capture_camera, check_capture, locked_hint, gear_module,
                                       group_mismatches, is_pending, lens_focal, load_gear, pending,
                                       settle_by_scale, status, summary)

MIN_DISC_PX = 15            # smaller discs can't be measured well enough for a 10 % check
SATURN_OPEN_RINGS_DEG = 10  # below this ring tilt the rings are too thin to measure; use the globe


def has_setups(g) -> bool:
    return bool(g.get("setups"))


# --------------------------------------------------------------------------- measuring the disc
def reference_image(fs, n=15):
    """The mean of the best frames, registered (native pixels, luminance), for measuring the disc."""
    from astrocore.lucky.align import Registrar, translate
    from astrocore.lucky.imgutil import to_lum
    from .stack import prepare
    valid = np.nonzero(fs.ok & (fs.quality > 0))[0]
    if len(valid) == 0:
        return None
    best = valid[np.argsort(-fs.quality[valid])][:n]
    lums = [to_lum(prepare(fs, i)) for i in best]
    reg = Registrar(lums[0])
    acc = np.zeros_like(lums[0])
    for lu in lums:
        dx, dy, _ = reg.shift(lu)
        acc += translate(lu, dx, dy)
    return acc / len(lums)


def measure_disc(lum, threshold=0.2) -> dict | None:
    """The planet's extents (px) along its long and short axes: the part brighter than `threshold`
    of the disc's peak (a level that sits close to the limb for limb-darkened, seeing-blurred discs).
    major_px / minor_px are moment-based (whole or gibbous discs); span_* are end-to-end extents
    (Saturn with its rings)."""
    import cv2
    a = np.asarray(lum, np.float32)
    if a.ndim != 2 or a.size < 100:
        return None
    a = a - float(np.percentile(a, 5))
    sm = cv2.GaussianBlur(a, (0, 0), 1.0)
    top = float(np.percentile(sm, 99.7))
    if not math.isfinite(top) or top <= 0:
        return None
    m = (sm > threshold * top).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    ys, xs = np.nonzero(lab == i)
    if len(xs) < 20:
        return None
    c = np.cov(np.vstack([xs, ys]).astype(np.float64))
    w, V = np.linalg.eigh(c)
    pts = np.vstack([xs - xs.mean(), ys - ys.mean()])
    pm, pn = V[:, 1] @ pts, V[:, 0] @ pts
    edge = bool(xs.min() == 0 or ys.min() == 0 or xs.max() == a.shape[1] - 1 or ys.max() == a.shape[0] - 1)
    return {"major_px": round(4 * math.sqrt(max(w[1], 0)), 2), "minor_px": round(4 * math.sqrt(max(w[0], 0)), 2),
            "span_major_px": round(float(pm.max() - pm.min() + 1), 2),
            "span_minor_px": round(float(pn.max() - pn.min() + 1), 2),
            "angle_deg": round(math.degrees(math.atan2(V[1, 1], V[0, 1])) % 180, 1) % 180, "touches_edge": edge}


def _model(shape, cx, cy, R, ratio, ang, k, sigma):
    """A limb-darkened (Minnaert, I = mu^k) elliptical disc blurred by seeing (Gaussian sigma)."""
    import cv2
    h, w = shape
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    a = math.radians(ang)
    u = (x - cx) * math.cos(a) + (y - cy) * math.sin(a)
    v = -(x - cx) * math.sin(a) + (y - cy) * math.cos(a)
    r2 = (u / R) ** 2 + (v / (R * ratio)) ** 2
    img = np.where(r2 < 1, np.sqrt(np.clip(1 - r2, 0, 1)) ** k, 0).astype(np.float32)
    return cv2.GaussianBlur(img, (0, 0), sigma) if sigma > 0.05 else img


def _nelder_mead(f, x0, steps, iters=300):
    n = len(x0)
    pts = [np.asarray(x0, float)] + [np.asarray(x0, float) + np.eye(n)[j] * steps[j] for j in range(n)]
    vals = [f(p) for p in pts]
    for it in range(iters):
        o = np.argsort(vals)
        pts, vals = [pts[j] for j in o], [vals[j] for j in o]
        if it > 40 and abs(vals[-1] - vals[0]) <= 1e-9 * (abs(vals[0]) + 1e-12):
            break
        cen = np.mean(pts[:-1], axis=0)
        xr = cen + (cen - pts[-1])
        fr = f(xr)
        if fr < vals[0]:
            xe = cen + 2 * (cen - pts[-1])
            fe = f(xe)
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = cen + 0.5 * (pts[-1] - cen)
            fc = f(xc)
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                pts = [pts[0]] + [pts[0] + 0.5 * (p - pts[0]) for p in pts[1:]]
                vals = [vals[0]] + [f(p) for p in pts[1:]]
    j = int(np.argmin(vals))
    return pts[j], vals[j]


def fit_disc(lum, ratio=1.0) -> dict | None:
    """The disc's equatorial diameter (px) from a fit of a limb-darkened disc blurred by seeing:
    radius, blur and limb darkening are fitted together (brightness and sky level by least squares),
    with the polar flattening `ratio` known and the orientation from the image moments. Unlike a
    brightness threshold it is not fooled by a soft, small disc (Mars in poor seeing): within about
    1 % on synthetic discs from 20 to 200 px."""
    import cv2
    a = np.asarray(lum, np.float32)
    a = a - float(np.percentile(a, 5))
    sm = cv2.GaussianBlur(a, (0, 0), 1.0)
    top = float(np.percentile(sm, 99.7))
    if not math.isfinite(top) or top <= 0:
        return None
    m = (sm > 0.3 * top).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    ys, xs = np.nonzero(lab == i)
    if len(xs) < 12:
        return None
    w8 = np.clip(a[ys, xs], 1e-6, None)
    cx, cy = float((xs * w8).sum() / w8.sum()), float((ys * w8).sum() / w8.sum())
    ev, V = np.linalg.eigh(np.cov(np.vstack([xs, ys]).astype(np.float64)))
    ang = math.degrees(math.atan2(V[1, 1], V[0, 1]))
    R0 = 2 * math.sqrt(max(ev[1], 1.0))
    half = int(R0 * 1.7 + 10)
    x0, y0 = max(int(cx) - half, 0), max(int(cy) - half, 0)
    sub = a[y0:int(cy) + half, x0:int(cx) + half]
    ccx, ccy = cx - x0, cy - y0
    f = max(1.0, R0 / 40.0)                    # big discs: fit a reduced copy (speed)
    if f > 1:
        sub = cv2.resize(sub, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA)
        ccx, ccy = (ccx + 0.5) / f - 0.5, (ccy + 0.5) / f - 0.5
    flat = sub.ravel().astype(np.float64)
    ones = np.ones_like(flat)

    def cost(p):
        R, s, k, dx, dy = p
        if R <= 2 or s < 0.1 or not 0.05 <= k <= 2.5 or abs(dx) > 5 or abs(dy) > 5:
            return 1e30
        mdl = _model(sub.shape, ccx + dx, ccy + dy, R, ratio, ang, k, s).ravel().astype(np.float64)
        A = np.vstack([mdl, ones]).T
        coef = np.linalg.lstsq(A, flat, rcond=None)[0]
        r = flat - A @ coef
        return float(r @ r) if coef[0] > 0 else 1e30

    R1 = R0 / f
    p, _ = _nelder_mead(cost, [R1, max(1.0, R1 / 20), 0.6, 0.0, 0.0], [R1 * 0.1, 1.0, 0.3, 0.5, 0.5])
    R, s, k = p[0] * f, p[1] * f, p[2]
    if not (0.3 * R0 < R < 3 * R0):
        return None
    return {"diameter_px": round(2 * R, 2), "blur_sigma_px": round(s, 2), "limb_k": round(k, 2)}


def _utc(s):
    if not s:
        return None
    try:
        return dt.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def capture_time(rec):
    """(start, stop) UTC of the capture; the date at 12:00 UTC when only the date is known."""
    t = _utc(rec.get("start_utc"))
    if t is None and rec.get("date"):
        try:
            t = dt.datetime.strptime(rec["date"], "%Y-%m-%d").replace(hour=12, tzinfo=dt.timezone.utc)
        except ValueError:
            t = None
    if t is None:
        return None, None
    d = rec.get("duration_s") or 0
    return t, t + dt.timedelta(seconds=float(d or 0))


def disc_check(info: dict, rec: dict, lum, saturated: float = 0.0, cache_dir=None,
               use_horizons: bool = True) -> str | None:
    """Measure the disc, compare with the setup's image scale; record it all in `info`. Returns a
    message when the measured scale is more than 10 % from the setup's."""
    from . import ephem
    planet = rec.get("planet")
    if planet not in ephem.EQ_DIAMETER_KM:
        info["disc_check"] = "skipped: unknown planet"
        return pending(info, "the planet isn't known, so its disc can't give the scale")
    start, stop = capture_time(rec)
    if start is None:
        info["disc_check"] = "skipped: no capture date"
        return pending(info, "there is no capture date for the planet's size")
    eph = ephem.angular_diameter(planet, start, stop, cache_dir=cache_dir, use_horizons=use_horizons)
    ang = eph["ang_diam"]
    info["planet_diameter_arcsec"] = ang
    info["ephemeris"] = eph["source"]
    if eph.get("ring_tilt") is not None:
        info["saturn_ring_tilt_deg"] = eph["ring_tilt"]
    meas = measure_disc(lum) if lum is not None else None
    if meas is None:
        info["disc_check"] = "skipped: the disc could not be measured"
        return pending(info, "the disc could not be measured")
    # the extent to compare and how many equatorial diameters it spans
    if planet == "Saturn":
        b = abs(eph.get("ring_tilt") or 0.0)
        if b >= SATURN_OPEN_RINGS_DEG:
            px, k, what = meas["span_major_px"], ephem.SATURN_RING_RATIO, "ring span"
        else:
            sb, cb = math.sin(math.radians(b)), math.cos(math.radians(b))
            k = max(math.sqrt((ephem.POLAR_RATIO["Saturn"] * cb) ** 2 + sb ** 2), ephem.SATURN_RING_RATIO * sb)
            px, what = meas["span_minor_px"], "polar extent"
    elif planet in ("Venus", "Mercury"):              # phases: the cusp-to-cusp extent
        px, k, what = meas["major_px"], 1.0, "disc diameter"
    else:
        fit = fit_disc(lum, ephem.POLAR_RATIO.get(planet, 1.0))
        if fit:
            meas.update(fit)
            px, k, what = fit["diameter_px"], 1.0, "disc diameter (fitted)"
        else:
            px, k, what = meas["major_px"], 1.0, "disc diameter"
    info["measured"] = {**meas, "used": what, "px": round(px, 1)}
    if px < MIN_DISC_PX:
        info["disc_check"] = f"skipped: the disc is only {px:.0f} px across"
        return pending(info, f"the disc is only {px:.0f} px across, too small to measure the scale")
    if meas["touches_edge"]:
        info["disc_check"] = "skipped: the disc runs off the frame crop"
        return pending(info, "the disc runs off the frame crop")
    if saturated > 0.05:
        info["disc_check"] = f"skipped: {saturated:.0%} of the disc is overexposed, its edge isn't reliable"
        return pending(info, f"{saturated:.0%} of the disc is overexposed, so its edge isn't reliable")
    measured_scale = ang * k / px
    info["measured_scale_arcsec_px"] = round(measured_scale, 4)
    pu = info.get("pixel_um")
    if pu:
        info["implied_focal_mm"] = round(206.265 * pu / measured_scale)
    picked, unsettled = settle_by_scale(info, measured_scale, f"{planet}'s {what}")
    if unsettled:
        info["disc_check"] = "unsettled: the image scale couldn't choose the setup"
        return unsettled
    exp = info.get("expected_scale_arcsec_px")
    if not exp:
        info["disc_check"] = "measured only (no image scale from the gear)"
        return None
    info["expected_px"] = round(ang * k / exp, 1)
    off = measured_scale / exp - 1
    info["scale_off"] = round(off, 4)
    if abs(off) <= SCALE_TOLERANCE:
        info["disc_check"] = "ok"
        return None
    if picked and abs(off) <= PICK_TOLERANCE:
        info["disc_check"] = (f"ok: picked by the image scale, {abs(off) * 100:.0f}% "
                              f"{'coarser' if off > 0 else 'finer'} than the setup's nominal")
        return None
    info["disc_check"] = "mismatch"
    who = f"'{info['setup']}'" if info.get("setup") else "the EXIF focal length"
    msg = (f"{planet}'s {what} measures {px:.0f} px, but {who} gives {ang * k / exp:.0f} px "
           f"({ang * k:.1f}\" at {exp:.3f}\"/px): the image scale is {measured_scale:.3f}\"/px, "
           f"{abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'}")
    if pu:
        msg += (f"; the effective focal length is about {206.265 * pu / measured_scale:.0f} mm, not "
                f"{info.get('focal_mm') or 0:.0f} mm (a Barlow or reducer missing from the setup, or the wrong setup?)")
    return msg + locked_hint(info)


