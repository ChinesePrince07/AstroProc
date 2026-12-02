"""The blur of a stack, measured at the planet's limb (for the faithful finish, faithful.py).

The limb is the one place where the planet's own picture is known before the atmosphere blurred it:
a disc (an ellipse with the planet's known flattening) whose brightness falls towards its edge as
mu^k (Minnaert limb darkening, mu the cosine of the angle from the line of sight) and drops to the
black sky at the edge. Blurred, that edge is the stack's limb. Fitted to it together - the disc's
size and centre, the limb darkening k and the blur - the blur comes out free of the limb darkening,
which makes a limb look far softer than the blur alone would (a Gaussian fitted to the limb's width,
post.estimate_psf_sigma, overstates the blur many times at fine scales).

The blur is fitted as a modulation transfer function (how much of each spatial frequency f survives),
not as a Gaussian: H(f) = T(f) exp(-(f / f0)^p), T the diffraction of the telescope's aperture (when
known) and the rest what the atmosphere left after the stacker's frame selection and alignment (p
about 5/3 for long exposures through turbulence, nearer 1 for a sharp core on a wide halo, as lucky
imaging leaves). Its fine-scale tail is what decides how much the restoration may boost.

Saturn: its rings cross the globe and hide part of the limb. They are found (the outer edge of the A
ring is an ellipse 2.27 times the globe's equatorial size, flattened by the rings' tilt), the band of
the image they cover is left out, and the globe's limb is fitted where it meets the sky.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import ephem, faithful

SUPERSAMPLE = 3
ANNULUS = (0.55, 1.5)         # the part of the image fitted: from 55 % of the radius to 35 % outside
RING_BAND = (1.10, 2.45)
HALO = 0.25                   # the wide halo (light scattered far from the core): a Gaussian of this many radii      # Saturn: ring-plane radii (in the globe's equatorial radius) left out


def _frame(shape, cx, cy, ang, ss=1):
    h, w = shape
    y, x = np.mgrid[0:h * ss, 0:w * ss].astype(np.float64)
    x = (x + 0.5) / ss - 0.5
    y = (y + 0.5) / ss - 0.5
    c, s = math.cos(ang), math.sin(ang)
    return (x - cx) * c + (y - cy) * s, -(x - cx) * s + (y - cy) * c


def _disc(shape, cx, cy, R, ratio, ang, k):
    """A limb-darkened elliptical disc, each pixel the mean over its area."""
    u, v = _frame(shape, cx, cy, ang, SUPERSAMPLE)
    r2 = (u / R) ** 2 + (v / (R * ratio)) ** 2
    img = np.where(r2 < 1, np.clip(1 - r2, 0, 1) ** (0.5 * k), 0.0)
    h, w = shape
    return img.reshape(h, SUPERSAMPLE, w, SUPERSAMPLE).mean(axis=(1, 3))


def mtf(f, f0, p, fc=None, halo=0.0, halo_sigma=10.0):
    """The fitted blur's transfer at frequency f (cycles/px): the core's, and the share `halo` of the
    light in a wide halo."""
    f = np.asarray(f, np.float64)
    core = faithful.diffraction_mtf(f, fc) * np.exp(-(f / f0) ** p)
    return (1 - halo) * core + halo * np.exp(-2 * math.pi ** 2 * halo_sigma ** 2 * f * f)


def _blur(img, f0, p, fc):
    h, w = img.shape
    f = np.hypot(np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :])
    return np.fft.irfft2(np.fft.rfft2(img) * mtf(f, f0, p, fc), s=(h, w))


def _orientation(m):
    ys, xs = np.nonzero(m)
    cx, cy = float(xs.mean()), float(ys.mean())
    ev, V = np.linalg.eigh(np.cov(np.vstack([xs, ys]).astype(np.float64)))
    return cx, cy, math.atan2(V[1, 1], V[0, 1]), 2 * math.sqrt(max(ev[1], 1.0))


def _rings(region):
    """Saturn's ring ellipse from the planet's outline: (cx, cy, angle, outer semi-major axis, tilt)."""
    cnts, _ = cv2.findContours(region.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        return None
    pts = max(cnts, key=len).reshape(-1, 2).astype(np.float64)
    if len(pts) < 20:
        return None
    (cx, cy), (w, h), a = cv2.fitEllipse(pts.astype(np.float32))
    ang = math.radians(a) if w >= h else math.radians(a + 90)
    # the globe pokes out above and below the rings: refit on the ends of the ellipse only
    c, s = math.cos(ang), math.sin(ang)
    u = (pts[:, 0] - cx) * c + (pts[:, 1] - cy) * s
    keep = np.abs(u) > 0.55 * np.abs(u).max()
    if keep.sum() >= 12:
        (cx, cy), (w, h), a = cv2.fitEllipse(pts[keep].astype(np.float32))
        ang = math.radians(a) if w >= h else math.radians(a + 90)
    big, small = max(w, h) / 2, min(w, h) / 2
    return cx, cy, ang, big, math.asin(min(small / big, 1.0))


def fit(lum, region, planet, fc=None, ring_tilt_deg=None, sigma_hint=2.0, k_fixed=None):
    """Fit the limb of `lum` (background-subtracted luminance; `region` the planet's mask). Returns
    {"f0", "p", "k", "radius_px", "pixels", "rms"} or None when the limb cannot be fitted (a disc too
    small, a crescent, too little limb in the clear)."""
    m = region > 0
    if m.sum() < 200:
        return None
    ratio = ephem.POLAR_RATIO.get(planet, 1.0)
    saturn = planet == "Saturn"
    if saturn:
        rg = _rings(m)
        if rg is None:
            return None
        cx, cy, ang, ring_a, tilt = rg
        if ring_tilt_deg is not None:
            tilt = math.radians(abs(ring_tilt_deg))
        if tilt < math.radians(4):                 # rings edge-on: the globe's limb is clear but the rings cut it
            return None
        R0 = ring_a / ephem.SATURN_RING_RATIO
        sb, cb = math.sin(tilt), math.cos(tilt)
        ratio = math.sqrt(sb ** 2 + (ratio * cb) ** 2)
    else:
        cx, cy, ang, R0 = _orientation(m)
        tilt = None
    half = int(R0 * (2.6 if saturn else 1.6) + 12)
    x0, y0 = max(int(cx) - half, 0), max(int(cy) - half, 0)
    sub = np.asarray(lum, np.float64)[y0:int(cy) + half + 1, x0:int(cx) + half + 1]
    ccx, ccy = cx - x0, cy - y0
    u, v = _frame(sub.shape, ccx, ccy, ang)
    rho = np.sqrt((u / R0) ** 2 + (v / (R0 * ratio)) ** 2)
    use = (rho > ANNULUS[0]) & (rho < ANNULUS[1])
    if saturn:                                     # leave the rings (and their shadow) out
        rr = np.sqrt((u / R0) ** 2 + (v / (R0 * math.sin(tilt))) ** 2)
        band = ((rr > RING_BAND[0]) & (rr < RING_BAND[1])).astype(np.uint8)
        band = cv2.dilate(band, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) > 0
        use &= ~band
    # the limb itself (not just the sky and the disc's middle) must be there all round enough
    limb = use & (np.abs(rho - 1) < 0.1)
    if limb.sum() < 40:
        return None
    data = sub[use]
    ones = np.ones_like(data)
    fc_ = fc if fc and fc < 0.5 else None

    halo_sigma = HALO * R0

    def model(q):
        R, dx, dy, k, lf0, p = q
        img = _disc(sub.shape, ccx + dx, ccy + dy, R, ratio, ang, k)
        core = _blur(img, math.exp(lf0), p, fc_)[use]
        halo = cv2.GaussianBlur(img, (0, 0), halo_sigma)[use]
        A = np.vstack([core, halo, ones]).T
        coef = np.linalg.lstsq(A, data, rcond=None)[0]
        return A, coef

    def resid(q, w=None):
        A, coef = model(q)
        r = data - A @ coef
        return r if w is None else r * w

    from scipy.optimize import least_squares
    f0 = 0.15 / max(sigma_hint, 0.5)
    q0 = [R0, 0.0, 0.0, k_fixed or 0.7, math.log(f0), 1.4]
    lo = [0.85 * R0, -3, -3, (k_fixed - 1e-6) if k_fixed else 0.05, math.log(0.005), 1.0]
    hi = [1.20 * R0, 3, 3, (k_fixed + 1e-6) if k_fixed else 2.5, math.log(2.0), 2.2]
    sol = least_squares(resid, q0, bounds=(lo, hi), x_scale=[R0 * 0.02, 0.3, 0.3, 0.1, 0.2, 0.1],
                        diff_step=1e-3, max_nfev=200)
    # once more without the pixels the model cannot be (moons, a bright spot, a satellite's shadow)
    r = sol.fun
    s = 1.4826 * float(np.median(np.abs(r))) or 1.0
    w = (np.abs(r) < 4 * s).astype(np.float64)
    sol = least_squares(lambda q: resid(q, w), sol.x, bounds=(lo, hi),
                        x_scale=[R0 * 0.02, 0.3, 0.3, 0.1, 0.2, 0.1], diff_step=1e-3, max_nfev=200)
    R, dx, dy, k, lf0, p = sol.x
    _, coef = model(sol.x)
    halo = float(np.clip(coef[1] / max(coef[0] + coef[1], 1e-12), 0.0, 0.9)) if coef[0] > 0 else 0.0
    scale = float(np.max(np.abs(data))) or 1.0
    return {"f0": float(math.exp(lf0)), "p": float(p), "halo": halo, "halo_sigma_px": float(halo_sigma), "k": float(k), "radius_px": float(R),
            "ratio": float(ratio), "tilt_deg": None if tilt is None else round(math.degrees(tilt), 1),
            "pixels": int(use.sum()), "rms": float(np.sqrt(np.mean((sol.fun / max(w.mean(), 1e-6)) ** 2)) / scale),
            "fc": fc_}


def measure(lum, region, planet, fc=None, ring_tilt_deg=None, sigma_hint=2.0):
    """fit() from two starting blurs (a sharp and a soft one); the better fit. None if neither fits."""
    best = None
    for start in (1.5, max(sigma_hint, 3.0)):
        try:
            r = fit(lum, region, planet, fc, ring_tilt_deg, start)
        except (ValueError, np.linalg.LinAlgError):
            r = None
        if r is not None and (best is None or r["rms"] < best["rms"]):
            best = r
    return best


def transfer_at(r, f):
    """The measured blur's MTF at f (cycles/px) from a measure() result."""
    return mtf(f, r["f0"], r["p"], r["fc"], r["halo"], r["halo_sigma_px"])
