"""Image building blocks: demosaicing, saturation masks, Moon-limb fitting.

Coordinates: arrays are (row, col) = (y, x). Circles are (cx, cy, r) in pixels
of the image they were measured on.
"""
from __future__ import annotations

import math

import numpy as np
from astrocore.frames import block_mean  # noqa: F401 - eclipseproc's stages use im.block_mean
from astrocore.frames import superpixel as _superpixel
from astrocore.stack import channel_masks as _channel_masks
from scipy import ndimage


# --------------------------------------------------------------------------- demosaic

def demosaic_bilinear(mosaic: np.ndarray, cfa) -> np.ndarray:
    """Full-resolution RGB (float32) by normalised bilinear interpolation.

    Works on float data with negative values (calibrated frames), which the
    integer-only demosaicers in OpenCV/libraw cannot take.

    Kept apart from astrocore.stack.demosaic, which does the same with OpenCV's filter: scipy's
    and OpenCV's convolutions differ in the last bits (up to ~6e-5 of the values), so sharing it
    would change eclipseproc's results.
    """
    k_rb = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]], np.float32) / 4
    k_g = np.array([[0, 1, 0], [1, 4, 1], [0, 1, 0]], np.float32) / 4
    out = np.empty(mosaic.shape + (3,), np.float32)
    for c, m in enumerate(_channel_masks(mosaic.shape, cfa)):
        k = k_g if c == 1 else k_rb
        num = ndimage.convolve(np.where(m, mosaic, 0).astype(np.float32), k, mode="mirror")
        den = ndimage.convolve(m.astype(np.float32), k, mode="mirror")
        out[..., c] = num / den
    return out


superpixel_rgb = _superpixel        # half-resolution RGB from each 2x2 cell: astrocore.frames.superpixel


def saturation_mosaic(raw: np.ndarray, meta: dict, level: float = 0.90) -> np.ndarray:
    """Raw pixels at or above `level` of the clipping point (nonlinear or clipped)."""
    black, clip = _clip_level(raw, meta)   # Canon sensors often clip below libraw's white level
    return raw >= black + level * (clip - black)


def _clip_level(raw: np.ndarray, meta: dict) -> tuple[float, float]:
    black = float(np.mean(meta["black"]))
    white = float(meta["white"])
    peak = float(raw.max())
    clip = white
    if peak > black + 0.5 * (white - black) and np.count_nonzero(raw >= peak - 1) > 1e-5 * raw.size:
        clip = peak
    return black, clip


def raw_level(raw: np.ndarray, meta: dict) -> np.ndarray:
    """Raw signal as a fraction of the clipping point (0 = black, 1 = clipped)."""
    black, clip = _clip_level(raw, meta)
    return ((raw - black) / max(clip - black, 1.0)).astype(np.float32)


def level_to_rgb_grid(level: np.ndarray, full: bool) -> np.ndarray:
    """Highest Bayer level contributing to each RGB pixel (saturation is per channel)."""
    if full:
        return ndimage.maximum_filter(level, size=3)
    h, w = (level.shape[0] // 2) * 2, (level.shape[1] // 2) * 2
    l = level[:h, :w]
    return np.maximum(np.maximum(l[0::2, 0::2], l[0::2, 1::2]), np.maximum(l[1::2, 0::2], l[1::2, 1::2]))


def mask_to_rgb_grid(mask_mosaic: np.ndarray, full: bool) -> np.ndarray:
    """Bayer-level mask -> per-pixel mask on the RGB grid (any channel affected)."""
    if full:
        return ndimage.maximum_filter(mask_mosaic.astype(np.uint8), size=3).astype(bool)
    h, w = (mask_mosaic.shape[0] // 2) * 2, (mask_mosaic.shape[1] // 2) * 2
    m = mask_mosaic[:h, :w]
    return m[0::2, 0::2] | m[0::2, 1::2] | m[1::2, 0::2] | m[1::2, 1::2]


def luminance(rgb: np.ndarray) -> np.ndarray:
    return (0.25 * rgb[..., 0] + 0.5 * rgb[..., 1] + 0.25 * rgb[..., 2]).astype(np.float32)


# --------------------------------------------------------------------------- Moon

def _circle_lsq(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Algebraic (Kasa) circle fit."""
    a = np.column_stack([x, y, np.ones_like(x)])
    b = x * x + y * y
    sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    return float(cx), float(cy), float(math.sqrt(max(sol[2] + cx * cx + cy * cy, 0)))


def initial_moon(lum: np.ndarray, valid: np.ndarray | None = None) -> tuple[float, float, float] | None:
    """Rough Moon circle: the largest dark region enclosed by bright corona."""
    v = lum[valid] if valid is not None else lum.ravel()
    if v.size == 0:
        return None
    lo, hi = np.percentile(v, [5, 99.5])
    best = None
    for frac in (0.02, 0.06, 0.15, 0.35):
        bright = lum > lo + frac * (hi - lo)
        lab, n = ndimage.label(bright)
        if n == 0:
            continue
        sizes = ndimage.sum(bright, lab, index=np.arange(1, n + 1))
        comp = lab == (int(np.argmax(sizes)) + 1)
        holes = ndimage.binary_fill_holes(comp) & ~comp
        if not holes.any():
            continue
        hl, hn = ndimage.label(holes)
        hs = ndimage.sum(holes, hl, index=np.arange(1, hn + 1))
        k = int(np.argmax(hs)) + 1
        area = float(hs[k - 1])
        if best is None or area > best[0]:
            cy, cx = ndimage.center_of_mass(hl == k)
            best = (area, cx, cy)
    if best is None:
        return None
    return best[1], best[2], math.sqrt(best[0] / math.pi)


def fit_moon(lum: np.ndarray, guess: tuple[float, float, float], valid: np.ndarray | None = None,
             n_rays: int = 360, search: float = 0.25, iters: int = 2, min_ray_valid: float = 0.6,
             min_inlier_frac: float = 0.2) -> dict:
    """Refine the Moon's limb: strongest dark-to-bright step along radial rays.

    Works on any exposure: the limb is where brightness jumps outward, whether
    the corona outside is faint, well exposed or saturated. Edge points are fit
    with a robust (RANSAC + least squares) circle.
    """
    logi = np.log(np.maximum(lum, max(float(np.percentile(lum, 1)), 1e-6)))
    logi = ndimage.gaussian_filter(logi, 1.0)
    cx, cy, r = guess
    pts = np.empty((0, 2))
    for _ in range(iters):
        ang = np.linspace(0, 2 * np.pi, n_rays, endpoint=False)
        rad = np.linspace(r * (1 - search), r * (1 + search), max(40, int(2 * search * r)))
        xs = cx + np.outer(np.cos(ang), rad)
        ys = cy + np.outer(np.sin(ang), rad)
        inside = (xs >= 1) & (xs < lum.shape[1] - 2) & (ys >= 1) & (ys < lum.shape[0] - 2)
        prof = ndimage.map_coordinates(logi, [ys, xs], order=1, mode="nearest")
        if valid is not None:
            vprof = ndimage.map_coordinates(valid.astype(np.float32), [ys, xs], order=0, mode="constant")
            inside &= vprof > 0.5
        grad = np.gradient(prof, axis=1)
        grad[~inside] = -np.inf
        k = np.argmax(grad, axis=1)
        good = np.isfinite(grad[np.arange(n_rays), k]) & (grad[np.arange(n_rays), k] > 0)
        good &= inside.mean(axis=1) > min_ray_valid
        pts = np.column_stack([xs[np.arange(n_rays), k], ys[np.arange(n_rays), k]])[good]
        if len(pts) < 20:
            return {"ok": False, "cx": cx, "cy": cy, "r": r, "inliers": int(len(pts)), "rms": float("nan"),
                    "reason": f"only {len(pts)} limb points found"}
        # RANSAC on 3-point circles, then least squares on inliers
        rng = np.random.default_rng(0)
        best_in = None
        tol = max(1.5, 0.004 * r)
        for _ in range(200):
            s = pts[rng.choice(len(pts), 3, replace=False)]
            try:
                c = _circle_lsq(s[:, 0], s[:, 1])
            except np.linalg.LinAlgError:
                continue
            d = np.abs(np.hypot(pts[:, 0] - c[0], pts[:, 1] - c[1]) - c[2])
            inl = d < tol
            if best_in is None or inl.sum() > best_in.sum():
                best_in = inl
        cx, cy, r = _circle_lsq(pts[best_in, 0], pts[best_in, 1])
        search = min(search, 0.06)
    d = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - r
    inl = np.abs(d) < max(1.5, 0.004 * r)
    rms = float(np.sqrt(np.mean(d[inl] ** 2))) if inl.any() else float("nan")
    ok = bool(inl.sum() >= min_inlier_frac * n_rays and np.isfinite(rms) and rms < 0.02 * r)
    return {"ok": ok, "cx": float(cx), "cy": float(cy), "r": float(r), "inliers": int(inl.sum()), "rms": rms,
            "reason": "" if ok else f"{int(inl.sum())} inliers of {n_rays}, rms {rms:.2f}"}


def disk_mask(shape, cx: float, cy: float, r: float) -> np.ndarray:
    yy, xx = np.ogrid[:shape[0], :shape[1]]
    return (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r


def fit_moon_fixed_radius(lum: np.ndarray, guess_c: tuple[float, float], r: float,
                          valid: np.ndarray | None = None, n_rays: int = 360, search: float = 0.12,
                          min_inliers: int = 30) -> dict:
    """Moon centre with the radius held fixed (known from other frames).

    For frames where only part of the limb shows (faint corona, image-circle
    edge): a short arc pins down the centre once the radius is known, where a
    free three-parameter circle fit would be unstable.
    """
    logi = np.log(np.maximum(lum, max(float(np.percentile(lum, 1)), 1e-6)))
    logi = ndimage.gaussian_filter(logi, 1.0)
    cx, cy = guess_c
    for _it in range(3):
        ang = np.linspace(0, 2 * np.pi, n_rays, endpoint=False)
        rad = np.linspace(r * (1 - search), r * (1 + search), max(30, int(2 * search * r)))
        xs = cx + np.outer(np.cos(ang), rad)
        ys = cy + np.outer(np.sin(ang), rad)
        inside = (xs >= 1) & (xs < lum.shape[1] - 2) & (ys >= 1) & (ys < lum.shape[0] - 2)
        prof = ndimage.map_coordinates(logi, [ys, xs], order=1, mode="nearest")
        if valid is not None:
            inside &= ndimage.map_coordinates(valid.astype(np.float32), [ys, xs], order=0, mode="constant") > 0.5
        grad = np.gradient(prof, axis=1)
        grad[~inside] = -np.inf
        k = np.argmax(grad, axis=1)
        gk = grad[np.arange(n_rays), k]
        good = np.isfinite(gk) & (gk > 0) & (inside.mean(axis=1) > 0.6)
        if good.sum() < min_inliers:
            return {"ok": False, "cx": cx, "cy": cy, "r": r, "inliers": int(good.sum()), "rms": float("nan"),
                    "reason": f"fixed radius: only {int(good.sum())} limb points"}
        pts = np.column_stack([xs[np.arange(n_rays), k], ys[np.arange(n_rays), k]])[good]
        tol = max(1.5, 0.004 * r)
        for _ in range(15):                                  # robust Gauss-Newton on the centre
            dx, dy = pts[:, 0] - cx, pts[:, 1] - cy
            dist = np.hypot(dx, dy) + 1e-9
            res = dist - r
            wgt = np.where(np.abs(res) < 3 * tol, 1.0, 3 * tol / np.abs(res))
            jac = np.column_stack([-dx / dist, -dy / dist])
            step, *_ = np.linalg.lstsq(jac * wgt[:, None], -res * wgt, rcond=None)
            cx, cy = cx + step[0], cy + step[1]
            if np.hypot(*step) < 0.01:
                break
        search = 0.05
    res = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - r
    inl = np.abs(res) < tol
    angles = np.arctan2(pts[inl, 1] - cy, pts[inl, 0] - cx)
    span = float(np.ptp(np.unwrap(np.sort(angles)))) if inl.sum() > 2 else 0.0
    rms = float(np.sqrt(np.mean(res[inl] ** 2))) if inl.any() else float("nan")
    ok = bool(inl.sum() >= min_inliers and rms < 0.02 * r and span > math.radians(60))
    return {"ok": ok, "cx": float(cx), "cy": float(cy), "r": float(r), "inliers": int(inl.sum()), "rms": rms,
            "arc_deg": math.degrees(span), "fixed_radius": True,
            "reason": "" if ok else f"fixed radius: {int(inl.sum())} inliers over {math.degrees(span):.0f} deg, rms {rms:.2f}"}
