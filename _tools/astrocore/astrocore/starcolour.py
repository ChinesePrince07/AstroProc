"""Star colours as the eye would see them.

A star's colour is set by its temperature. Seen bright enough to trigger colour
vision (in daylight-adapted terms), the colours are gentle: cool red giants
look orange, Sun-like stars a faint cream white, hot stars pale blue-white.
Camera colour, filters (an L-Pro cuts out part of the yellow) and the usual
saturation boost of a stretch make them look much more vivid than that.

Here each detected star's colour index (blue/red flux ratio, measured by
aperture photometry on the calibrated linear image, clipped cores left out)
is turned into a temperature by comparing it with the colours of black
bodies: a star the colour balance made white is taken to be
finish.eye_reference_k (a Sun-like 5800 K), and each star's blue/red ratio
relative to white fixes its temperature. (The balance comes from the image's
own stars, or, for a field of unusual stars like the Pleiades, from the same
camera and optics on other targets.) The star's own
light (its brightness above the local background) is then given the colour of
a black body at that temperature, in sRGB with daylight (D65) white, exactly
as bright as before. The stretches keep colour ratios, so the ratios painted
are those of the sRGB-encoded colour: on screen each star shows the colour a
black-body table shows (e.g. 3500 K = 255,205,140; 10000 K = 204,222,255).
The nebula, the sky and anything not a star keep their colour.

Black-body colours come from Planck's law integrated against the CIE 1931
colour-matching functions (the analytic fit of Wyman, Sloan & Shirley 2013),
then the XYZ -> linear sRGB matrix.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

from . import frames as _frames
from . import stars as _stars

# --------------------------------------------------------------------------- colour science

_XYZ_TO_SRGB = np.array([[3.2406, -1.5372, -0.4986],
                         [-0.9689, 1.8758, 0.0415],
                         [0.0557, -0.2040, 1.0570]])


def _g(lam, mu, s1, s2):
    s = np.where(lam < mu, s1, s2)
    return np.exp(-0.5 * ((lam - mu) / s) ** 2)


def cie_cmf(lam_nm: np.ndarray) -> np.ndarray:
    """CIE 1931 2-degree colour-matching functions (Wyman, Sloan & Shirley 2013 multi-lobe fit)."""
    x = 1.056 * _g(lam_nm, 599.8, 37.9, 31.0) + 0.362 * _g(lam_nm, 442.0, 16.0, 26.7) \
        - 0.065 * _g(lam_nm, 501.1, 20.4, 26.2)
    y = 0.821 * _g(lam_nm, 568.8, 46.9, 40.5) + 0.286 * _g(lam_nm, 530.9, 16.3, 31.1)
    z = 1.217 * _g(lam_nm, 437.0, 11.8, 36.0) + 0.681 * _g(lam_nm, 459.0, 26.0, 13.8)
    return np.stack([x, y, z], axis=-1)


_LAM = np.arange(380.0, 781.0, 2.0)
_CMF = cie_cmf(_LAM)


def blackbody_srgb_linear(temp_k: float) -> np.ndarray:
    """Linear sRGB (D65 white) of a black body, unnormalised (negative values clipped)."""
    lam = _LAM * 1e-9
    c2 = 1.4388e-2
    planck = 1.0 / (lam ** 5 * np.expm1(c2 / (lam * temp_k)))
    xyz = (planck[:, None] * _CMF).sum(axis=0)
    return np.clip(_XYZ_TO_SRGB @ xyz, 0, None)


_WHITE = blackbody_srgb_linear(6504.0)          # D65 is close to a 6500 K black body: that is "white"


def star_rgb(temp_k: float, display: bool = True) -> np.ndarray:
    """A star's colour as seen in daylight-adapted vision, mean of the channels = 1.

    display=True gives the sRGB-encoded colour (what a screen should show; the stretches keep
    colour ratios as they are, so painting these ratios shows the star in its true colour),
    display=False the linear-light ratios."""
    c = blackbody_srgb_linear(temp_k) / _WHITE
    if display:
        c = c / max(float(c.max()), 1e-12)
        c = np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(np.clip(c, 0, None), 1 / 2.4) - 0.055)
    return c / max(float(c.mean()), 1e-12)


_TGRID = np.exp(np.linspace(math.log(1800.0), math.log(40000.0), 400))
_CI = np.array([math.log(max(c[2], 1e-9) / max(c[0], 1e-9)) for c in (blackbody_srgb_linear(t) for t in _TGRID)])
# (temperatures come from linear-light ratios; the colour painted is the display colour)


def temperature_from_index(ci: np.ndarray, ref_k: float) -> np.ndarray:
    """Temperature from ln(B/R) measured relative to a reference star of ref_k (whose ln(B/R) is 0)."""
    ci_ref = float(np.interp(math.log(ref_k), np.log(_TGRID), _CI))
    return np.exp(np.interp(ci + ci_ref, _CI, np.log(_TGRID)))     # _CI rises with temperature


# --------------------------------------------------------------------------- measuring and painting

def _halo_radius(lum: np.ndarray, x: float, y: float, fwhm: float, floor: float, rmax: int = 120) -> float:
    """Where a bright star's glow fades out: the first radius at which its brightness profile
    (median of 2-px rings) stops falling -- the next 4 px drop by less than `floor`. On the
    sky that is where the glow meets the background; on a nebula, where the star's light
    gives way to the nebula's own gentle changes (which must not count as the star's)."""
    h, w = lum.shape
    R = rmax + 6
    x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(w, int(x) + R + 1), min(h, int(y) + R + 1)
    box = lum[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - x, yy - y)
    prof = []
    for r in np.arange(0.0, rmax + 6, 2.0):
        ring = (d >= r) & (d < r + 2)
        prof.append(float(np.median(box[ring])) if ring.sum() else np.nan)
    prof = np.array(prof)
    start = int(max(1, round(fwhm / 2)))
    for k in range(start, len(prof) - 2):
        if not np.isfinite(prof[k + 2]) or prof[k] - prof[k + 2] < floor:
            return float(2 * k + 2)
    return float(rmax)


def measure_stars(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None, max_stars: int = 3000) -> dict:
    """Stars, their size and per-colour flux (aperture photometry; clipped cores left out)."""
    import cv2
    lum = _frames.block_mean(rgb.mean(axis=2), 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    # stars sitting on a bright nebula merge with it into one large patch: find them on the
    # image with the smooth glow taken away (half resolution), where they stand out as points
    st0 = _stars.detect(lum, sigma=10, max_stars=300, valid=v2)
    fw0 = _stars.shape_stats(st0)["fwhm"] if st0["count"] >= 5 else 2.0
    fw0 = float(fw0) if math.isfinite(fw0) else 2.0
    smooth = cv2.GaussianBlur(lum.astype(np.float32), (0, 0), max(3.0, 3.0 * fw0))
    st = _stars.detect(lum - smooth, sigma=6, max_stars=max_stars, valid=v2, max_area=20000)
    n = int(st["count"])
    out = {"n": n, "x": np.zeros(0), "y": np.zeros(0)}
    if n == 0:
        return out
    fw = _stars.shape_stats(st)["fwhm"] * 2
    fwhm = float(fw) if math.isfinite(fw) else 4.0
    xs, ys = 2 * st["x"] + 0.5, 2 * st["y"] + 0.5
    peak = np.asarray(st["peak"], np.float64)            # in noise units
    h, w = valid.shape
    r_ap = max(3.0, 1.5 * fwhm)
    flux = np.full((n, 3), np.nan)
    radius = np.zeros(n)
    bgs = np.zeros((n, 3))
    lum_full = rgb.mean(axis=2)
    noise = float(st.get("noise") or 0) or 1e-6           # half-resolution noise of the mean colour
    sky = float(np.median(lum_full[valid][::7]))
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        # paint radius grows with brightness: the visible halo of a bright star is wider
        rad = float(np.clip(2.5 * fwhm * (1 + 0.5 * math.log10(max(peak[i] / 20.0, 1.0))), 4, 40))
        # on a bright nebula, a round glow around a star (M43 around its star, the core of M42
        # around the Trapezium) is the nebula's own light: only the star itself is recoloured
        xi, yi, rr = int(x), int(y), int(rad) + 3
        around = lum_full[max(0, yi - rr):yi + rr + 1, max(0, xi - rr):xi + rr + 1]
        core = float(lum_full[max(0, yi - 2):yi + 3, max(0, xi - 2):xi + 3].max()) - sky
        nearby = float(np.percentile(around, 20)) - sky if around.size else 0.0
        on_nebula = nearby > max(10 * noise, 0.02 * core)
        if on_nebula:
            rad = min(rad, max(4.0, 2.5 * fwhm))
        elif peak[i] > 100:
            # the faint scattered-light glow of a bright star carries the star's colour too
            cap = max(16.0, 3.0 * fwhm * (1 + math.log10(peak[i] / 100.0)))
            rad = max(rad, min(cap, _halo_radius(lum_full, x, y, fwhm, 0.5 * noise)))
        radius[i] = rad
        R = int(math.ceil(rad)) + 3
        x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(w, int(x) + R + 1), min(h, int(y) + R + 1)
        if x1 - x0 < 5 or y1 - y0 < 5:
            continue
        box = rgb[y0:y1, x0:x1].astype(np.float64)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        d = np.hypot(xx - x, yy - y)
        ring = (d > rad) & (d <= rad + 3) & valid[y0:y1, x0:x1]
        if ring.sum() < 8:
            continue
        bg = np.median(box[ring], axis=0)
        bgs[i] = bg
        inner = d <= max(r_ap, 0.6 * rad)
        if sat is not None:
            clipped = sat[y0:y1, x0:x1]
            if clipped.any():
                # a clipped core has no colour: measure the star's unclipped glow around it
                import cv2
                clipped = cv2.dilate(clipped.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
                inner = (d <= rad) & ~clipped
        if inner.sum() < 3:
            continue
        flux[i] = (box[inner] - bg).sum(axis=0)
    # only star-shaped sources: knots and edges of a nebula can be detected too, and must keep
    # their own colour (round, and about the size of the other stars; clipped stars may be larger)
    fws = np.asarray(st["fwhm"], np.float64) * 2
    el = np.asarray(st["elong"], np.float64)
    satd = np.asarray(st["sat"], bool)
    good = np.isfinite(el) & (peak > 20)
    el_typ = float(np.median(el[good])) if good.sum() >= 10 else 1.3
    # (a bright nebula core can look like a huge star: size limits apply to bright sources too)
    starlike = np.isfinite(fws) & np.isfinite(el) & (el < max(1.6, 1.35 * el_typ)) & (fws > 0.4 * fwhm) & \
        (fws < np.where(satd, 3.0, 2.0) * fwhm)
    flux[~starlike] = np.nan
    return {"n": n, "x": xs, "y": ys, "flux": flux, "radius": radius, "bg": bgs, "fwhm": fwhm, "peak": peak,
            "sat": satd, "starlike": starlike}


STAR_COLOURS = ("measured", "true", "white")


def star_colour_mode(value) -> str:
    """finish.star_colour as one of STAR_COLOURS ("eye", the old name of "true", still works)."""
    v = str(value).lower()
    return "true" if v == "eye" else (v if v in STAR_COLOURS else "measured")


def recolour_stars(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None, fs: dict, mode: str = "true",
                   amount: float = 1.0, table: Path | None = None, measured: dict | None = None):
    """Every detected star's light given one colour:

      mode "true":     its black-body colour (from its temperature: pale, as the eye sees stars)
      mode "measured": its own average colour (the camera's; also evens out colour fringes)
      mode "white":    white
      amount:          how much of that colour (0 = white, 1 = as above, more = stronger)

    measured: a measure_stars() result to reuse. Returns (new linear image, star share map
    0..1 -- how much of each pixel is a recoloured star, used to keep the stretch's
    saturation boost off the stars -- a summary, and the star measurements)."""
    m = measured if measured is not None else measure_stars(rgb, valid, sat)
    share = np.zeros(rgb.shape[:2], np.float32)
    amount = 0.0 if mode == "white" else max(0.0, float(amount))
    info = {"mode": mode, "amount": amount, "stars_detected": int(m["n"]), "stars_recoloured": 0,
            "reference_k": fs["eye_reference_k"]}
    if m["n"]:
        info["skipped_faint_or_not_star_shaped"] = int((~m["starlike"]).sum())
    if m["n"] == 0:
        return rgb, share, info, m
    f = m["flux"]
    ok = np.isfinite(f).all(axis=1) & (f > 0).all(axis=1)
    if ok.sum() < 10:
        info["note"] = "too few stars with a measurable colour"
        return rgb, share, info, m
    ci = np.full(len(f), np.nan)
    ci[ok] = np.log(f[ok, 2] / f[ok, 0])
    # the colour balance made a typical star white (from this image's stars, or -- for a field of
    # unusual stars such as a young cluster -- from other targets): a star with blue/red = 1 is
    # the reference temperature
    zero = 0.0
    ci = (ci - zero) * float(fs.get("eye_colour_scale", 1.0))
    temp = np.full(len(f), np.nan)
    temp[ok] = temperature_from_index(ci[ok], fs["eye_reference_k"])
    import cv2
    out = rgb.astype(np.float32, copy=True)
    h, w = valid.shape
    core_r = 1.5 * m["fwhm"]
    order = np.argsort(np.nan_to_num(f.sum(axis=1), nan=0.0))     # faint first, bright stars painted last
    done = 0
    for i in order:
        if not ok[i]:
            continue
        x, y, rad = m["x"][i], m["y"][i], m["radius"][i]
        R = int(math.ceil(rad))
        x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(w, int(x) + R + 1), min(h, int(y) + R + 1)
        box = out[y0:y1, x0:x1]
        yy, xx = np.mgrid[y0:y1, x0:x1]
        d = np.hypot(xx - x, yy - y)
        taper = np.clip(1.0 - (d / rad) ** 2, 0, 1) ** 2         # smooth to zero at the paint radius
        bg = m["bg"][i].astype(np.float32)
        e = (box - bg).mean(axis=2)                                # light above the local background
        # the star's own light is round: at each radius no more than the ring's median
        # (a nebula filament crossing the star stands above it and keeps its colour)
        rb = np.minimum(d.astype(np.int32), R + 2)
        med = np.array([np.median(e[rb == k]) if (rb == k).any() else 0.0 for k in range(R + 3)])
        e_star = np.clip(np.minimum(e, 1.15 * np.clip(med, 0, None)[rb]), 0, None) * taper
        # beyond the core, light only counts as the star's glow where it has the star's colour:
        # scattered starlight does, a nebula's glow around the star (pink hydrogen) doesn't
        c_meas = np.clip(f[i] / max(float(f[i].mean()), 1e-12), 0.05, None)
        sm = np.stack([cv2.GaussianBlur(np.ascontiguousarray(box[..., k] - bg[k]), (0, 0), 2.0)
                       for k in range(3)], axis=2)
        here_s = np.clip(sm / np.maximum(sm.mean(axis=2), 1e-12)[..., None], 0.05, None)
        dist = np.sqrt((np.log(here_s / c_meas) ** 2).sum(axis=2))
        alike = np.exp(-(dist / 0.35) ** 2)
        e_star *= np.where(d <= core_r, 1.0, alike)
        # swap the colour of that light: in each pixel, the star's share of the light above the
        # background loses the colour it has there and takes the star's true colour
        base = star_rgb(float(temp[i])) if mode == "true" else (c_meas / c_meas.mean() if mode == "measured"
                                                                 else np.ones(3))
        col = np.clip(1.0 + amount * (base - 1.0), 0.02, None).astype(np.float32)
        here = (box - bg) / np.maximum(e, 1e-12)[..., None]          # colour of the light above background
        delta = e_star[..., None] * (col - here)
        delta[e <= 0] = 0
        out[y0:y1, x0:x1] = box + delta
        lum = np.maximum(np.abs(box.mean(axis=2)), 1e-12)
        share[y0:y1, x0:x1] = np.maximum(share[y0:y1, x0:x1], np.clip(e_star / lum, 0, 1))
        done += 1
    info["stars_recoloured"] = done
    tt = temp[ok]
    info["temperature_k"] = {"p10": round(float(np.percentile(tt, 10))), "median": round(float(np.median(tt))),
                             "p90": round(float(np.percentile(tt, 90)))}
    if table is not None:
        table.parent.mkdir(parents=True, exist_ok=True)
        with open(table, "w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh)
            wr.writerow(["x", "y", "flux_r", "flux_g", "flux_b", "ln_b_over_r_vs_median", "temperature_k",
                         "srgb8_r", "srgb8_g", "srgb8_b"])
            for i in np.argsort(-np.nan_to_num(f.sum(axis=1), nan=0.0)):
                if not ok[i]:
                    continue
                c = star_rgb(float(temp[i]))
                c = c / c.max()
                wr.writerow([f"{m['x'][i]:.1f}", f"{m['y'][i]:.1f}", *[f"{v:.4g}" for v in f[i]],
                             f"{ci[i]:.4f}", f"{temp[i]:.0f}", *[f"{round(255 * v)}" for v in c]])
        info["table"] = str(table)
    return out, share, info, m


def star_mask(shape: tuple, m: dict, scale: float = 1.0) -> np.ndarray:
    """0..1 map of the star-shaped stars of a measure_stars() result: a soft disc per star,
    its halo radius (at most 4 FWHM) times scale."""
    import cv2
    h, w = shape
    mask = np.zeros((h, w), np.float32)
    if not m.get("n"):
        return mask
    fwhm = float(m["fwhm"])
    for x, y, rad, ok in zip(m["x"], m["y"], m["radius"], m["starlike"], strict=True):
        if not ok:
            continue
        r = max(2.0, min(float(rad), 4.0 * fwhm)) * scale
        cv2.circle(mask, (int(round(x)), int(round(y))), int(round(r)), 1.0, -1)
    return np.clip(cv2.GaussianBlur(mask, (0, 0), max(1.0, 0.5 * fwhm)), 0, 1)


STAR_REDUCTION = {"off": 0.0, "light": 0.5, "strong": 1.0}


def reduce_stars(img01: np.ndarray, m: dict, level: str) -> tuple[np.ndarray, dict]:
    """Smaller stars in a stretched picture (0..1): inside each star's disc, the picture is
    replaced by its local minimum over a small round neighbourhood (morphological erosion),
    which shrinks the star from its edge inwards and dims its halo; the nebula outside the
    discs is untouched. level: "off", "light" (erosion over ~0.35 FWHM, half strength) or
    "strong" (~0.6 FWHM, full strength)."""
    import cv2
    a = STAR_REDUCTION.get(str(level).lower(), 0.0)
    if a <= 0 or not m.get("n"):
        return img01, {"level": "off"}
    fwhm = float(m["fwhm"])
    r = max(1, int(round((0.35 if a < 1 else 0.6) * fwhm)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    ero = np.stack([cv2.erode(np.ascontiguousarray(img01[..., c]), k) for c in range(img01.shape[2])], axis=2)
    mask = star_mask(img01.shape[:2], m)[..., None] * a
    out = (img01 * (1 - mask) + ero * mask).astype(np.float32)
    return out, {"level": str(level), "radius_px": r, "stars": int(np.sum(m["starlike"]))}
