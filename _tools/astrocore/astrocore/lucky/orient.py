"""Turning a Sun or Moon picture to celestial north, or to the body's own north (for
solarproc and lunarproc).

Which way is north in a frame isn't in the frame: it depends on how the camera sat on the telescope.
Two ways to know it:

* the camera's angle, given: the position angle of the frame's up direction (degrees from celestial
  north through east), as a setting;
* the drift, measured: with the mount's tracking off the disc moves due west across the frames, at
  15"/s times cos(declination); drift_direction fits that motion from the disc's place in each frame.
  With tracking on, a disc that barely moves gives no direction, and none is guessed.

Both are taken on the picture as it is after the setup's mirroring has been undone (a diagonal or a
Herschel wedge mirrors east and west; the tools flip such frames back first), so the sky reads as
seen with the eye: north up and east to the left.

Angles: image coordinates have y down. On screen, a rotation by +a degrees is counter-clockwise
(OpenCV's convention). A position angle (PA) is counted from north through east, which on a north-up
picture is counter-clockwise too.

  north_from_drift   the angle that turns a picture to celestial north up, from the drift's direction
  north_from_camera  the same from the camera's angle
  drift_offset_deg   how far a body's drift (tracking off) is turned from due west by its own motion
                     among the stars: about a degree for the Moon, negligible for the Sun
  body_rotation      the rotation that puts the body's north up: celestial north up, then by -P
                     (the Sun's P angle, or the Moon's axis position angle)
  rotate             a picture turned by an angle about a point, its canvas grown to hold all of it
  rotate_crop        a finished Sun or Moon picture turned about its disc's centre, a whole disc
                     cropped square around it
  north_from_bright_limb
                     north from the Moon's lit side: where the lit part lies on the picture against the
                     bright limb's position angle from the ephemeris
"""
from __future__ import annotations

import math

import numpy as np

MIN_DRIFT_PX = 8.0          # a disc moving less than this over the capture gives no direction
MAX_DRIFT_SCATTER = 0.25    # the fit's scatter over the drift's length, at most


def drift_direction(x, y, t, min_px: float = MIN_DRIFT_PX) -> dict:
    """The disc's motion across the frames (x, y: its centre in each, pixels; t: seconds): a straight
    line fitted in time. Returns {"ok", "angle_deg" (screen angle of the motion: 0 is +x, 90 is up),
    "length_px", "speed_px_s", "scatter_px", "reason"}."""
    x, y, t = (np.asarray(v, np.float64) for v in (x, y, t))
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(t)
    x, y, t = x[ok], y[ok], t[ok]
    if len(t) < 3 or float(np.ptp(t)) <= 0:
        return {"ok": False, "reason": "too few timed frames"}
    A = np.c_[t - t.mean(), np.ones_like(t)]
    (vx, bx), *_ = np.linalg.lstsq(A, x, rcond=None)
    (vy, by), *_ = np.linalg.lstsq(A, y, rcond=None)
    span = float(np.ptp(t))
    length = math.hypot(vx, vy) * span
    res = np.hypot(x - (A @ [vx, bx]), y - (A @ [vy, by]))
    scatter = float(np.sqrt(np.mean(res ** 2)))
    out = {"ok": False, "angle_deg": round(math.degrees(math.atan2(-vy, vx)), 3), "length_px": round(length, 2),
           "speed_px_s": round(math.hypot(vx, vy), 5), "scatter_px": round(scatter, 2), "frames": int(len(t))}
    if length < min_px:
        out["reason"] = f"the disc moved only {length:.1f} px (tracking on?)"
        return out
    if scatter > MAX_DRIFT_SCATTER * length:
        out["reason"] = f"the motion isn't a straight drift (scatter {scatter:.1f} px over {length:.1f} px)"
        return out
    out.update(ok=True, reason="")
    return out


def north_from_drift(drift_angle_deg: float) -> float:
    """The counter-clockwise rotation (deg) that puts celestial north up, given the drift's screen
    angle (the drift is due west; with north up and east left, west points right: north is 90 deg
    counter-clockwise from it)."""
    north = drift_angle_deg + 90.0
    return _wrap(90.0 - north)


def drift_offset_deg(body: str, t, site: dict | None = None, dt_s: float = 600.0) -> dict:
    """The angle (deg, towards north positive) between a body's drift across an untracked frame and
    due west: the sky turns west at 15.04"/s times cos(declination), and the Moon moves east among
    the stars at about 0.5"/s, partly north or south. north_from_drift takes the drift as due west, so
    subtract this from the drift's screen angle first. t: UTC datetime. Returns {"offset_deg",
    "sky_arcsec_s", "own_arcsec_s"}."""
    import datetime as dt
    from .. import sunmoon
    lat, lon, h = (site["lat"], site["lon"], site.get("h", 0.0)) if site else (0.0, 0.0, 0.0)
    key = "moon" if body == "moon" else "sun"
    p0 = sunmoon.positions(t, lat, lon, h)
    p1 = sunmoon.positions(t + dt.timedelta(seconds=dt_s), lat, lon, h)
    ra0, de0, _r0 = p0[key]
    ra1, de1, _r1 = p1[key]
    dra = ((ra1 - ra0 + 180.0) % 360.0) - 180.0
    east = dra * math.cos(math.radians(de0)) * 3600.0 / dt_s        # the body's own motion, "/s east
    north = (de1 - de0) * 3600.0 / dt_s
    sky = 15.0410686 * math.cos(math.radians(de0))                   # the sky's turn, "/s west
    west = sky - east
    return {"offset_deg": round(math.degrees(math.atan2(north, west)), 4), "sky_arcsec_s": round(sky, 4),
            "own_arcsec_s": [round(east, 4), round(north, 4)]}


def north_from_camera(camera_pa_deg: float) -> float:
    """The counter-clockwise rotation (deg) that puts celestial north up, given the position angle of
    the frame's up direction (from north through east)."""
    return _wrap(float(camera_pa_deg))


def body_rotation(north_rotation_deg: float, pa_deg: float) -> float:
    """The counter-clockwise rotation (deg) that puts the body's north up: celestial north up first,
    then the body's axis (position angle `pa_deg`, counter-clockwise from north) turned up as well."""
    return _wrap(north_rotation_deg - pa_deg)


def _wrap(a: float) -> float:
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def rotate(img: np.ndarray, angle_deg: float, centre=None, fill: float = 0.0, grow: bool = True):
    """The picture turned counter-clockwise by angle_deg about `centre` (default its middle), with
    bicubic interpolation; with grow the canvas is enlarged to hold all of it. Returns (float32
    picture, the 2x3 matrix taking old pixel coordinates to new)."""
    import cv2
    img = np.asarray(img)
    h, w = img.shape[:2]
    if abs(angle_deg) < 1e-6:
        return np.asarray(img, np.float32).copy(), np.array([[1.0, 0, 0], [0, 1.0, 0]])
    cx, cy = centre if centre is not None else ((w - 1) / 2.0, (h - 1) / 2.0)
    M = cv2.getRotationMatrix2D((float(cx), float(cy)), float(angle_deg), 1.0)
    W, H = w, h
    if grow:
        pts = np.array([[0, 0, 1], [w - 1, 0, 1], [0, h - 1, 1], [w - 1, h - 1, 1]], np.float64)
        q = pts @ M.T
        x0, y0 = np.floor(q.min(0) + 1e-6).astype(int)
        x1, y1 = np.ceil(q.max(0) - 1e-6).astype(int)
        M[0, 2] -= x0
        M[1, 2] -= y0
        W, H = int(x1 - x0 + 1), int(y1 - y0 + 1)
    out = cv2.warpAffine(np.asarray(img, np.float32), M, (W, H), flags=cv2.INTER_CUBIC,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=float(fill))
    return out, M


def rotate_crop(img, fit, rotation_deg, margin) -> tuple[np.ndarray, dict]:
    """Turned counter-clockwise by rotation_deg about the disc's centre (fit: disks.fit_limb's); a
    whole disc cropped square with `margin` (a share of its diameter) around it."""
    rep = {"rotation_deg": None if rotation_deg is None else round(float(rotation_deg), 3)}
    centre = (fit["cx"], fit["cy"]) if fit.get("ok") else None
    out = img
    M = np.array([[1.0, 0, 0], [0, 1.0, 0]])
    if rotation_deg:
        out, M = rotate(img, rotation_deg, centre=centre, fill=0.0, grow=True)
        out = np.clip(out, 0, 1)
    if fit.get("ok") and fit.get("whole_disc"):
        cx, cy = M @ np.array([fit["cx"], fit["cy"], 1.0])
        half = int(math.ceil(fit["r"] * (1 + float(margin))))
        H, W = out.shape[:2]
        x0, y0 = int(round(cx)) - half, int(round(cy)) - half
        pad = max(0, -x0, -y0, x0 + 2 * half - W, y0 + 2 * half - H)
        if pad:
            widths = ((pad, pad), (pad, pad)) + (((0, 0),) if out.ndim == 3 else ())
            out = np.pad(out, widths)
            x0, y0 = x0 + pad, y0 + pad
        out = out[y0:y0 + 2 * half, x0:x0 + 2 * half]
        rep["crop"] = {"size": 2 * half, "disc_centre": [round(float(cx), 1), round(float(cy), 1)]}
    return out, rep


MIN_BRIGHT_LIMB_SHIFT = 0.04   # the lit part's centroid at least this far (disc radii) from the centre


def north_from_bright_limb(lit_mask, cx: float, cy: float, r: float, bright_limb_pa_deg: float) -> dict:
    """The rotation that puts celestial north up, from where the Moon's lit part lies: the lit part
    is symmetric about the line from the disc's centre to the bright limb's middle, whose position
    angle (from north through east) the ephemeris gives (sunmoon.moon_disc's bright_limb_pa_deg). On a
    north-up picture (east left) that direction's screen angle is 90 + PA. Needs a phase: near full
    Moon the lit part's centroid sits on the centre and gives no direction. Returns {"ok",
    "rotation_deg", "measured_deg" (the screen angle of the lit side), "shift" (its centroid's offset
    in radii), "reason"}. The picture must already be the right way round (mirroring undone)."""
    m = np.asarray(lit_mask, bool)
    ys, xs = np.nonzero(m)
    if len(xs) < 50 or not r:
        return {"ok": False, "reason": "no lit part to measure"}
    dx, dy = float(xs.mean() - cx), float(ys.mean() - cy)
    shift = math.hypot(dx, dy) / float(r)
    measured = math.degrees(math.atan2(-dy, dx))
    out = {"ok": False, "measured_deg": round(measured, 3), "shift": round(shift, 4)}
    if shift < MIN_BRIGHT_LIMB_SHIFT:
        out["reason"] = "the Moon is too nearly full: its lit side gives no direction"
        return out
    out.update(ok=True, rotation_deg=round(_wrap(90.0 + float(bright_limb_pa_deg) - measured), 3), reason="")
    return out
