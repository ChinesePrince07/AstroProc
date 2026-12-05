"""Stacks at different image scales put on one grid and combined, each detail size weighted by its
signal-to-noise ratio.

The same object photographed at different image scales (a planet with no Barlow, 2x and 3x; a nebula
through a lens and a telescope) gives stacks that each hold part of the answer: the coarse ones are
often the less noisy (more light per pixel), the fine ones carry the detail the coarse ones cannot.
Combining them takes three steps:

1. **One grid.** Each stack is resampled to the target's image scale (normally the finest among them)
   by the ratio of its measured image scale to the target's, about a known point (a planet's disc
   centre), then lined up on the target by a small rotation and shift (`register`).
2. **One brightness.** Exposure, gain and the sky differ, so each is scaled to the target's brightness
   (`match_gain`), compared after both are blurred to the softest stack's detail.
3. **One stack, detail size by detail size.** In the Fourier domain each spatial frequency f of the
   result is a weighted mean of the stacks' (`frequency_weights`, `combine`). Stack i's weight at f is

       w_i(f) proportional to  T_i(f) * M_i(f) * L_i(f) / P_i(f)

   (the weights at each f sum to 1). T_i is the share of the object's detail at f that the stack kept,
   measured from the stack itself (its power at f less its noise's, relative to the others'); P_i is
   its noise power at f (from its noise image: the half-stacks' difference); L_i is 1 below the
   stack's own resolution limit (the Nyquist frequency of its pixels, on the target grid) and falls to
   0 at it, so a resampled coarse stack adds nothing finer than its pixels held; M_i is what a shift of
   the details since the target's time costs (a planet turns: `offset_px`, the shift at the disc's
   centre, taken as a Gaussian blur of half that size). T/P is the matched filter: the result's
   signal-to-noise at f is the sum of the stacks', and fine detail comes from the stacks that have it
   while the coarse ones lower the noise at the sizes they share.

The result keeps the target's brightness (all weights sum to 1 at every f) and the same weights
applied to the stacks' noise images give the result's noise image.

Used by planetproc (all of a night's captures of a planet across Barlows); deepskyproc's combining
across focal lengths is meant to use it too (see the roadmap). Images are float arrays, 2-D or
(h, w, channels); coordinates are pixels with (0, 0) the centre of the top-left pixel.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

BAND_TAPER = 0.7          # the resolution limit's taper starts at this share of a stack's Nyquist frequency
WEIGHT_FLOOR = 1e-3       # where no stack shows signal, the weights fall back to the noise alone
MIN_NOISE_SHARE = 1e-4    # a stack's noise power at f is at least this share of its in-band median


def _lum(img):
    a = np.asarray(img, np.float32)
    return a.mean(axis=2) if a.ndim == 3 else a


# --------------------------------------------------------------------------------------- the disc
def disc(img, rel: float = 0.12) -> dict | None:
    """A planet's disc in a stack: {"cx", "cy", "major", "minor", "angle_deg", "diameter"} from an
    ellipse fitted to the outline of the bright region (brighter than `rel` of its 99.5th percentile;
    the largest one). `diameter` is the major axis (the equator of a flattened planet), the measure of
    image scale. None when there is no clear disc."""
    lum = _lum(img)
    top = float(np.percentile(lum, 99.5))
    if not np.isfinite(top) or top <= 0:
        return None
    bw = (cv2.GaussianBlur(lum, (0, 0), 1.0) > rel * top).astype(np.uint8)
    cnts, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    if len(c) < 12 or cv2.contourArea(c) < 50:
        return None
    (cx, cy), (a, b), ang = cv2.fitEllipse(c)
    major, minor = max(a, b), min(a, b)
    if a < b:
        ang += 90.0
    return {"cx": float(cx), "cy": float(cy), "major": float(major), "minor": float(minor),
            "angle_deg": float(ang % 180.0), "diameter": float(major)}


def disc_mask(shape, d: dict, grow: float = 1.0, soft: float = 2.0) -> np.ndarray:
    """A soft-edged mask of the disc `d` (its ellipse grown by `grow`), values 0-1."""
    h, w = shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    t = math.radians(d["angle_deg"])
    u = (x - d["cx"]) * math.cos(t) + (y - d["cy"]) * math.sin(t)
    v = -(x - d["cx"]) * math.sin(t) + (y - d["cy"]) * math.cos(t)
    a, b = d["major"] / 2 * grow, d["minor"] / 2 * grow
    r = np.sqrt((u / a) ** 2 + (v / b) ** 2)
    return np.clip((1.0 - r) * (min(a, b) / max(soft, 1e-3)) + 0.5, 0, 1).astype(np.float32)


# ----------------------------------------------------------------------------------- the grid
def scale_matrix(src_xy, dst_xy, factor: float, angle_deg: float = 0.0) -> np.ndarray:
    """The 2x3 matrix taking a stack's pixel coordinates to the target's: scaled by `factor` and turned
    by `angle_deg` (counter-clockwise on the image) about `src_xy`, which lands on `dst_xy`."""
    t = math.radians(angle_deg)
    c, s = factor * math.cos(t), factor * math.sin(t)
    # image y points down: a counter-clockwise turn on screen is clockwise in (x, y)
    A = np.array([[c, s], [-s, c]], np.float64)
    b = np.asarray(dst_xy, np.float64) - A @ np.asarray(src_xy, np.float64)
    return np.hstack([A, b[:, None]])


def warp(img, M, shape, interpolation=cv2.INTER_LANCZOS4) -> np.ndarray:
    """`img` resampled onto a (h, w) grid by the forward matrix M (stack -> target); outside: 0."""
    h, w = shape[:2]
    a = np.asarray(img, np.float32)
    inv = cv2.invertAffineTransform(np.asarray(M, np.float64))
    if a.ndim == 3:
        return np.dstack([cv2.warpAffine(np.ascontiguousarray(a[..., c]), inv, (w, h),
                                         flags=interpolation | cv2.WARP_INVERSE_MAP,
                                         borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
                          for c in range(a.shape[2])])
    return cv2.warpAffine(a, inv, (w, h), flags=interpolation | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)


def register(target, moving, sigma: float = 1.5, iterations: int = 200) -> tuple[np.ndarray, bool]:
    """The small rotation and shift that lines `moving` (already on the target's grid) up on `target`,
    as a forward 2x3 matrix (moving -> target), and whether it was found. Both are blurred by `sigma`
    first (the coarser stack's detail decides). An identity when the fit fails or runs away."""
    t = cv2.GaussianBlur(_lum(target), (0, 0), max(sigma, 0.5))
    m = cv2.GaussianBlur(_lum(moving), (0, 0), max(sigma, 0.5))
    s = float(np.percentile(t, 99.5)) or 1.0
    t, m = (t / s).astype(np.float32), (m / (float(np.percentile(m, 99.5)) or 1.0)).astype(np.float32)
    W = np.eye(2, 3, dtype=np.float32)
    try:
        _, W = cv2.findTransformECC(t, m, W, cv2.MOTION_EUCLIDEAN,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iterations, 1e-6), None, 5)
    except cv2.error:
        return np.eye(2, 3), False
    # W maps target coordinates to moving's: moving(W x) ~ target(x). Forward (moving -> target) is its inverse.
    ang = math.degrees(math.atan2(W[1, 0], W[0, 0]))
    if abs(ang) > 20 or np.hypot(W[0, 2], W[1, 2]) > 0.25 * max(t.shape):
        return np.eye(2, 3), False
    return cv2.invertAffineTransform(W.astype(np.float64)), True


def compose(M2, M1) -> np.ndarray:
    """The 2x3 matrix applying M1, then M2."""
    a = np.vstack([np.asarray(M1, np.float64), [0, 0, 1]])
    b = np.vstack([np.asarray(M2, np.float64), [0, 0, 1]])
    return (b @ a)[:2]


def match_gain(img, target, mask, sigma: float = 2.0) -> np.ndarray:
    """Per-channel factors that scale `img` to `target`'s brightness inside `mask` (both on one grid),
    compared after a blur of `sigma` (the softer stack's detail), by least squares through zero."""
    a = np.atleast_3d(np.asarray(img, np.float32))
    b = np.atleast_3d(np.asarray(target, np.float32))
    w = np.asarray(mask, np.float32) > 0.5
    g = []
    for c in range(a.shape[2]):
        x = cv2.GaussianBlur(a[..., c], (0, 0), max(sigma, 0.5))[w]
        y = cv2.GaussianBlur(b[..., min(c, b.shape[2] - 1)], (0, 0), max(sigma, 0.5))[w]
        den = float((x * x).sum())
        g.append(float((x * y).sum()) / den if den > 0 else 1.0)
    return np.array(g, np.float32)


# --------------------------------------------------------------------------- detail by detail
def _radius_grid(shape):
    h, w = shape[:2]
    return np.hypot(np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :])


def _bins(shape):
    n = max(8, min(shape[:2]) // 2)
    return np.linspace(0, 0.5 * math.sqrt(2), n + 1)


def radial_power(img, window) -> tuple[np.ndarray, np.ndarray]:
    """(frequencies, power): the luminance's Fourier power under `window` (a 0-1 mask), averaged in
    rings of spatial frequency (cycles/px)."""
    a = _lum(img) * np.asarray(window, np.float32)
    p = np.abs(np.fft.rfft2(a - a[window > 0.5].mean() * window if (window > 0.5).any() else a)) ** 2
    f = _radius_grid(a.shape)
    edges = _bins(a.shape)
    idx = np.clip(np.digitize(f.ravel(), edges) - 1, 0, len(edges) - 2)
    num = np.bincount(idx, p.ravel(), minlength=len(edges) - 1)
    cnt = np.bincount(idx, minlength=len(edges) - 1)
    pw = num / np.maximum(cnt, 1)
    centres = 0.5 * (edges[1:] + edges[:-1])
    ok = cnt > 0
    pw = np.interp(centres, centres[ok], pw[ok])
    k = np.array([0.25, 0.5, 0.25])
    pw = np.convolve(np.pad(pw, 1, mode="edge"), k, mode="valid")
    return centres, pw


def band_limit(f, nyquist: float) -> np.ndarray:
    """1 below BAND_TAPER x `nyquist` (cycles/px on the target grid), a cosine down to 0 at it."""
    f = np.asarray(f, np.float64)
    lo = BAND_TAPER * nyquist
    t = np.clip((f - lo) / max(nyquist - lo, 1e-9), 0, 1)
    return 0.5 * (1 + np.cos(math.pi * t))


def frequency_weights(shape, members: list[dict]) -> tuple[list[np.ndarray], list[dict]]:
    """The weight of each stack at each spatial frequency of a (h, w) grid (rfft2 layout), summing to
    1 at every frequency; and per stack a summary ({"share_coarse", "share_fine"}: its mean weight over
    the coarser and the finer half of the frequencies the target holds).

    Each member: {"f", "signal", "noise"} (radial_power of its image and of its noise image, on the
    target grid, under one window), "nyquist" (its resolution limit, cycles per target pixel) and
    optionally "offset_px" (how far its details have moved against the target's, at most)."""
    fg = _radius_grid(shape)
    raw = []
    for m in members:
        f = np.asarray(m["f"], np.float64)
        sig = np.maximum(np.asarray(m["signal"], np.float64) - np.asarray(m["noise"], np.float64), 0.0)
        nz = np.asarray(m["noise"], np.float64)
        band = band_limit(f, m["nyquist"])
        inb = band > 0.5
        floor = MIN_NOISE_SHARE * float(np.median(nz[inb])) if inb.any() else 1e-12
        nz = np.maximum(nz, max(floor, 1e-20))
        rot = np.exp(-2 * math.pi ** 2 * (0.5 * float(m.get("offset_px") or 0.0)) ** 2 * f * f)
        raw.append((f, np.sqrt(sig) * rot, nz, band))
    # the matched filter T/P, with T measured as the stack's signal amplitude; where no stack shows
    # signal the weights become the noise's alone (1/P), in band
    peak = max(float((t / n).max()) for _f, t, n, _b in raw) or 1.0
    # the resolution limit on the grid itself (interpolating it from the rings would leak past it)
    grids = [np.interp(fg, f, t / n + WEIGHT_FLOOR * peak * np.median(n) / n) * band_limit(fg, m["nyquist"])
             for (f, t, n, _b), m in zip(raw, members, strict=True)]
    tot = np.sum(grids, axis=0)
    zero = tot <= 0
    if zero.any():
        # beyond every stack's limit: the finest one's (it is noise there anyway, and the finish cuts it)
        fine = int(np.argmax([m["nyquist"] for m in members]))
        grids[fine] = np.where(zero, 1.0, grids[fine])
        tot = np.where(zero, 1.0, tot)
    weights = [(g / tot).astype(np.float32) for g in grids]
    top = max(m["nyquist"] for m in members)
    coarse, fine_ = fg <= 0.5 * top, (fg > 0.5 * top) & (fg <= top)
    summary = [{"share_coarse": round(float(w[coarse].mean()), 3),
                "share_fine": round(float(w[fine_].mean()), 3) if fine_.any() else None} for w in weights]
    return weights, summary


def combine(images, weights) -> np.ndarray:
    """The stacks (on one grid, same shape) combined with per-frequency `weights` (frequency_weights)."""
    a0 = np.asarray(images[0])
    h, w = a0.shape[:2]
    if a0.ndim == 2:
        acc = sum(np.fft.rfft2(np.asarray(im, np.float64)) * wt for im, wt in zip(images, weights, strict=True))
        return np.fft.irfft2(acc, s=(h, w)).astype(np.float32)
    out = np.empty(a0.shape, np.float32)
    for c in range(a0.shape[2]):
        acc = sum(np.fft.rfft2(np.asarray(im, np.float64)[..., c]) * wt
                  for im, wt in zip(images, weights, strict=True))
        out[..., c] = np.fft.irfft2(acc, s=(h, w))
    return out


def rotation_offset_px(dt_s: float, radius_px: float, period_h: float | None) -> float:
    """How far a rotating body's details at its disc centre move in `dt_s` seconds, in pixels (a disc
    of radius `radius_px` turning once in `period_h` hours). 0 when the period is unknown."""
    if not period_h or period_h <= 0:
        return 0.0
    return abs(dt_s) * 2 * math.pi / (period_h * 3600.0) * radius_px
