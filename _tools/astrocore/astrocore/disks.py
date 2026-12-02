"""Finding the Sun's and the Moon's discs in a partial-phase frame (shared: began in eclipseproc,
for solarproc and lunarproc too).

The lit part of the frame (full disc, or a crescent) is thresholded halfway
between the sky and the disc's typical brightness. Its outline consists of
two circular arcs: the Sun's limb (the lit region lies inside it) and the
Moon's limb (the lit region lies outside it). Each is found by RANSAC on the
outline points, then refined by least squares:

  * the Sun first, with its radius known (or searched within a range for the
    first frames, which then fix the radius for all others);
  * then the Moon on the remaining outline points, with its radius fixed at
    the Sun's times the ephemeris ratio (or searched if that is unknown).

limb_circle then finds the limb to a fraction of a percent (the half-way point between disc and
sky in each direction), for the image scale of each frame.

Beyond eclipses: fit_limb finds one disc on its own, the Sun or the Moon at any phase,
whole, an arc of it, or larger than the frame; limb_darkening fits the Sun's limb-darkening law and
flatten_limb divides it out.

The Moon over the Sun: moon_mask, where the Moon covers the Sun in a partial-phase frame, for
solarproc processing eclipse frames anyway (the Moon left out of its stack and limb fit); circle_mask.

Works on any resolution; coordinates are pixels of the image given.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def _circle3(p1, p2, p3):
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    return ux, uy, math.hypot(ax - ux, ay - uy)


def _centres2(p1, p2, r):
    """The two circle centres of radius r through two points."""
    (x1, y1), (x2, y2) = p1, p2
    dx, dy = x2 - x1, y2 - y1
    q = math.hypot(dx, dy)
    if q < 1e-6 or q > 2 * r:
        return []
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    h = math.sqrt(max(r * r - (q / 2) ** 2, 0.0))
    ox, oy = -dy / q * h, dx / q * h
    return [(mx + ox, my + oy), (mx - ox, my - oy)]


def _refine(pts, c, r, fixed_r: bool, iters: int = 15):
    """Gauss-Newton circle fit (centre, optionally radius) on inlier points."""
    cx, cy = c
    for _ in range(iters):
        dx, dy = pts[:, 0] - cx, pts[:, 1] - cy
        d = np.hypot(dx, dy)
        d = np.maximum(d, 1e-9)
        res = d - r
        if fixed_r:
            j = np.column_stack([-dx / d, -dy / d])
        else:
            j = np.column_stack([-dx / d, -dy / d, -np.ones_like(d)])
        step, *_ = np.linalg.lstsq(j, -res, rcond=None)
        cx += step[0]
        cy += step[1]
        if not fixed_r:
            r += step[2]
        if np.abs(step).max() < 1e-3:
            break
    rms = float(np.sqrt(np.mean((np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - r) ** 2)))
    return (cx, cy), r, rms


def _arc_span(pts, c) -> float:
    """Angular span (deg) covered by points around centre c (largest gap removed)."""
    if len(pts) < 3:
        return 0.0
    a = np.sort(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0]))
    gaps = np.diff(np.concatenate([a, [a[0] + 2 * math.pi]]))
    return float(math.degrees(2 * math.pi - gaps.max()))


def _ransac(pts, lit, want_inside: bool, r=None, r_range=None, tol=2.0, iters=500, rng=None):
    """Best circle on `pts`; lit sample must lie inside (Sun) or outside (Moon) it."""
    rng = rng or np.random.default_rng(0)
    n = len(pts)
    if n < 10:
        return None
    best, best_n = None, 0
    for _ in range(iters):
        if r is not None:
            i, j = rng.choice(n, 2, replace=False)
            cands = [(c[0], c[1], r) for c in _centres2(pts[i], pts[j], r)]
        else:
            i, j, k = rng.choice(n, 3, replace=False)
            c3 = _circle3(pts[i], pts[j], pts[k])
            cands = [c3] if c3 and r_range[0] <= c3[2] <= r_range[1] else []
        for cx, cy, rr in cands:
            dl = np.hypot(lit[:, 0] - cx, lit[:, 1] - cy)
            frac_in = float(np.mean(dl < rr + tol))
            if want_inside and frac_in < 0.97:
                continue
            if not want_inside and np.mean(dl < rr - tol) > 0.03:
                continue
            nin = int(np.sum(np.abs(np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - rr) < tol))
            if nin > best_n:
                best, best_n = (cx, cy, rr), nin
    if best is None:
        return None
    inl = np.abs(np.hypot(pts[:, 0] - best[0], pts[:, 1] - best[1]) - best[2]) < 2 * tol
    (cx, cy), rr, rms = _refine(pts[inl], best[:2], best[2], fixed_r=r is not None)
    inl = np.abs(np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - rr) < 2 * tol
    return {"cx": float(cx), "cy": float(cy), "r": float(rr), "inliers": int(inl.sum()), "rms": rms,
            "span_deg": _arc_span(pts[inl], (cx, cy)), "mask": inl}


def lit_region(lum: np.ndarray, smooth: float = 2.0, min_snr: float = 6.0, frac: float = 0.3) -> dict | None:
    """Threshold the lit disc/crescent; returns its mask and levels, or None."""
    l = cv2.GaussianBlur(lum.astype(np.float32), (0, 0), smooth) if smooth > 0 else lum.astype(np.float32)
    h, w = l.shape
    border = np.concatenate([l[:h // 20].ravel(), l[-h // 20:].ravel(), l[:, :w // 20].ravel(), l[:, -w // 20:].ravel()])
    bg = float(np.median(border))
    noise = float(1.4826 * np.median(np.abs(border - bg))) + 1e-12
    bright = l[l > bg + min_snr * noise]
    if bright.size < 0.0005 * l.size:
        return None
    # the disc's level from its brightest pixels: a thin crescent has far fewer
    # pixels than the haze glow around the Sun, so a median would be the glow
    level = 0.9 * float(np.percentile(bright, 99.5))
    if level - bg < 1.5 * min_snr * noise:
        return None
    # 30% of the disc's typical brightness: at the limb itself (limb darkening
    # leaves the edge at ~40-50% of the centre), so the outline is the true limb
    thr = bg + frac * (level - bg)
    m = (l > thr).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, 4]))
    comp = (lab == i).astype(np.uint8)
    return {"mask": comp, "bg": bg, "level": level, "noise": noise, "snr": (level - bg) / noise,
            "area": int(st[i, 4])}


def fit_discs(lum: np.ndarray, r_sun: float | None = None, r_sun_range=None, moon_ratio: float | None = None,
              moon_ratio_range=(0.9, 1.15), smooth: float = 2.0, tol: float | None = None, seed: int = 0,
              frac: float = 0.5) -> dict:
    """Fit the Sun's and the Moon's limbs in one frame.

    Returns {"ok", "sun": {...}, "moon": {...} or None, "reason"}.
    """
    reg = lit_region(lum, smooth, frac=0.5)
    if reg is None:
        return {"ok": False, "reason": "no lit disc found"}
    comp = reg["mask"]
    h, w = comp.shape
    # outline points: sharp edges (the Sun's limb, the Moon's limb). A soft
    # glow from haze around the Sun does not make edges, so it is ignored.
    l = cv2.GaussianBlur(lum.astype(np.float32), (0, 0), smooth) if smooth > 0 else lum.astype(np.float32)
    img8 = np.clip((l - reg["bg"]) / max(reg["level"] - reg["bg"], 1e-9) * 200, 0, 255).astype(np.uint8)
    edges = cv2.Canny(img8, 10, 25, L2gradient=True)
    # only edges in a band around the half-brightness outline (noise edges
    # inside the disc or out in the sky are not limbs)
    outline = cv2.morphologyEx(comp, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    band = max(9, int(0.03 * (r_sun or (np.mean(r_sun_range) if r_sun_range else min(h, w) / 6))))
    near = cv2.dilate(outline, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1)))
    ey, ex = np.nonzero((edges > 0) & (near > 0))
    pts = np.column_stack([ex, ey]).astype(np.float64)
    edge = (pts[:, 0] <= 3) | (pts[:, 1] <= 3) | (pts[:, 0] >= w - 4) | (pts[:, 1] >= h - 4)
    pts = pts[~edge]
    if len(pts) > 5000:
        pts = pts[np.random.default_rng(seed).choice(len(pts), 5000, replace=False)]
    ys, xs = np.nonzero(comp)
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(xs), min(600, len(xs)), replace=False)
    lit = np.column_stack([xs[pick], ys[pick]]).astype(np.float64)
    scale = r_sun or (np.mean(r_sun_range) if r_sun_range else max(h, w) / 6)
    tol = tol or max(1.5, 0.004 * scale)
    if r_sun is None and r_sun_range is None:
        r_sun_range = (0.05 * min(h, w), 0.7 * min(h, w))
    sun = _ransac(pts, lit, True, r=r_sun, r_range=r_sun_range, tol=tol, rng=rng)
    if sun is None or sun["span_deg"] < 60:
        return {"ok": False, "reason": "Sun's limb not found", "lit_snr": reg["snr"]}
    rest = pts[~sun["mask"]]
    moon = None
    if len(rest) >= 30:
        if moon_ratio:
            moon = _ransac(rest, lit, False, r=sun["r"] * moon_ratio, tol=tol, rng=rng)
        else:
            moon = _ransac(rest, lit, False, r_range=(sun["r"] * moon_ratio_range[0], sun["r"] * moon_ratio_range[1]),
                           tol=tol, rng=rng)
        if moon is not None:
            # the Moon's visible edge must lie on the Sun's disc, and the two
            # circles must overlap; otherwise it is noise on a full disc
            inl = rest[moon["mask"]]
            on_sun = np.mean(np.hypot(inl[:, 0] - sun["cx"], inl[:, 1] - sun["cy"]) < sun["r"] - tol)
            dcen = math.hypot(moon["cx"] - sun["cx"], moon["cy"] - sun["cy"])
            # (the Moon may also lie wholly inside the Sun: annular eclipse)
            inside = moon["r"] < sun["r"] and dcen <= sun["r"] - moon["r"]
            if (moon["inliers"] < 40 or moon["span_deg"] < 20 or on_sun < 0.9
                    or not (abs(moon["r"] - sun["r"]) < dcen < moon["r"] + sun["r"] or inside)):
                moon = None
    for d in (sun, moon):
        if d is not None:
            d.pop("mask", None)
    lit_frac = float(comp.sum() / (math.pi * sun["r"] ** 2))
    return {"ok": True, "sun": sun, "moon": moon, "lit_fraction": lit_frac, "lit_snr": reg["snr"],
            "outline_points": int(len(pts))}


# --------------------------------------------------------------------------- the limb, precisely

def _circle_lsq(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Algebraic least-squares circle through points: (cx, cy, r)."""
    A = np.c_[2 * x, 2 * y, np.ones_like(x)]
    (cx, cy, c), *_ = np.linalg.lstsq(A, x ** 2 + y ** 2, rcond=None)
    return float(cx), float(cy), float(math.sqrt(max(c + cx ** 2 + cy ** 2, 0.0)))


def limb_circle(lum: np.ndarray, cx: float, cy: float, r: float, n_wedge: int = 72, rays: int = 15,
                iters: int = 2, in_frame: bool = False, lit_share: float | None = None,
                guard: int = 0, at_edge: bool = False) -> dict | None:
    """The limb of a bright disc (the Sun, or the lit Moon) to a fraction of a percent, starting
    from a rough circle (fit_discs). fit_discs thresholds the whole frame at one level, so where the
    limb is soft (limb darkening, seeing, focus, a filter) its radius moves with the exposure and the
    haze by a few percent; here the limb is where the brightness is half-way between the disc just
    inside it and the sky just outside, in each direction, which doesn't depend on either.

    In each of n_wedge wedges, rays are averaged into one radial profile; a wedge counts when it is
    lit (the disc at least twice the sky: not behind the Moon). A circle through the half-way
    points (outliers rejected) gives the centre and the radius; done twice. Returns {"cx", "cy",
    "r", "points", "span_deg" (the limb's arc found), "rms" (of the points about the circle)} or
    None (fewer than 10 wedges).

    For a disc that isn't eclipsed (fit_limb), off by default: in_frame leaves out the wedges whose
    rays leave the frame (an arc, a disc larger than the frame); lit_share counts a wedge only when
    the disc just inside its limb is at least that share of the brightest wedges' (the Moon's
    terminator side is dimmer); guard leaves out that many wedges on each side of every wedge left
    out (the cusps, where the lit part thins); at_edge takes the disc's level just inside the limb
    (the 90th percentile within a band's width of it), not a band further in: a Moon away from full
    is brightest at its limb and the Sun darkest there, so a level from further in puts the half-way
    point out or in by a few tenths of a percent."""
    from scipy import ndimage
    img = np.asarray(lum, dtype=np.float64)
    pad = max(6.0, 0.04 * r)                        # inside/outside reference bands, px
    res = keep = None
    for _ in range(iters):
        rr = np.arange(r - 2.2 * pad, r + 2.2 * pad, 0.25)
        inside = (rr > r - 1.8 * pad) & (rr < r - 0.8 * pad)
        outside = (rr > r + 0.8 * pad) & (rr < r + 1.8 * pad)
        near = (rr[:-1] > r - 0.8 * pad) & (rr[:-1] < r + 0.8 * pad)
        edge_in = (rr > r - 1.0 * pad) & (rr < r - 0.2 * pad)
        found = {}                     # wedge -> (limb point, the disc's level just inside)
        for w in range(n_wedge):
            a = (w + (np.arange(rays) + 0.5) / rays) * 2 * math.pi / n_wedge
            xs = cx + rr[None, :] * np.cos(a)[:, None]
            ys = cy + rr[None, :] * np.sin(a)[:, None]
            if in_frame and (xs.min() < 0 or ys.min() < 0 or xs.max() > img.shape[1] - 1 or ys.max() > img.shape[0] - 1):
                continue                                                         # off the frame
            p = ndimage.map_coordinates(img, [ys.ravel(), xs.ravel()], order=1, mode="nearest")
            p = ndimage.gaussian_filter1d(p.reshape(rays, -1).mean(0), 4)        # 1 px
            inner, outer = float(np.median(p[inside])), float(np.median(p[outside]))
            if inner <= 0 or inner < 2 * max(outer, 1e-12):
                continue                                                         # behind the Moon
            if at_edge:
                inner = float(np.percentile(p[edge_in], 90))
            half = 0.5 * (inner + outer)
            i = np.where((p[:-1] >= half) & (p[1:] < half) & near)[0]
            if len(i) == 0:
                continue
            k = i[np.argmin(np.abs(rr[i] - r))]
            rk = rr[k] + (p[k] - half) / (p[k] - p[k + 1]) * 0.25
            am = (w + 0.5) * 2 * math.pi / n_wedge
            found[w] = ((cx + rk * math.cos(am), cy + rk * math.sin(am)), inner - outer)
        if lit_share and found:
            top = float(np.percentile([v[1] for v in found.values()], 90))
            found = {w: v for w, v in found.items() if v[1] >= lit_share * top}
        if guard and found:
            found = {w: v for w, v in found.items()
                     if all(((w + d) % n_wedge) in found for d in range(-guard, guard + 1))}
        pts = [v[0] for _, v in sorted(found.items())]
        if len(pts) < 10:
            return None
        P = np.array(pts)
        keep = np.ones(len(P), bool)
        for _k in range(3):
            c = _circle_lsq(P[keep, 0], P[keep, 1])
            res = np.hypot(P[:, 0] - c[0], P[:, 1] - c[1]) - c[2]
            mad = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) + 1e-6
            keep = np.abs(res) < 3 * mad + 0.5
            if keep.sum() < 10:
                return None
        cx, cy, r = c
    return {"cx": cx, "cy": cy, "r": r, "points": int(keep.sum()),
            "span_deg": round(float(keep.sum()) * 360.0 / n_wedge, 1), "rms": float(np.std(res[keep]))}


# --------------------------------------------------------------------------- a disc on its own
# The Sun or the Moon at any phase, with no eclipsing Moon: solarproc and lunarproc. A whole disc, an
# arc of one (its centre may lie off the frame), or one larger than the frame.

LIMB_LIT_SHARE = 0.5       # fit_limb: a direction counts when its limb is at least this lit (limb_circle)
LIMB_GUARD = 2             # ... and this many directions on each side of it count too (not the cusps)
LIMB_WEDGES_ON_ARC = 30    # ... with at least about this many directions over the limb's arc


def fit_limb(lum: np.ndarray, r: float | None = None, r_range=None, smooth: float = 2.0, seed: int = 0,
             frac: float = 0.3) -> dict:
    """One disc's limb (the Sun, or the Moon at any phase). The sky and the disc's levels come from
    the frame's darkest and brightest parts (not its border, which a large disc fills); the lit
    region is thresholded at frac of the way up; a circle with the whole lit region inside it is
    found on its sharp edges (RANSAC: a terminator has the lit side on its convex side only for a
    gibbous Moon, and its edge is soft) and refined by limb_circle on the directions where the limb
    itself is lit and in the frame. r or r_range (px) narrow the search; by default from a twentieth
    of the frame to three times its size.

    Returns {"ok", "cx", "cy", "r", "span_deg", "rms", "whole_disc" (all of it in the frame),
    "lit_fraction" (of the disc's area in the frame), "sky", "level", "reason"}."""
    l = cv2.GaussianBlur(lum.astype(np.float32), (0, 0), smooth) if smooth > 0 else lum.astype(np.float32)
    h, w = l.shape
    sky = float(np.percentile(l, 1.0))
    dark = l[l <= np.percentile(l, 5.0)]
    noise = float(1.4826 * np.median(np.abs(dark - np.median(dark)))) + 1e-12
    level = 0.9 * float(np.percentile(l, 99.5))
    if level - sky < 10 * noise:
        return {"ok": False, "reason": "no lit disc found"}
    m = (l > sky + frac * (level - sky)).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return {"ok": False, "reason": "no lit disc found"}
    comp = (lab == 1 + int(np.argmax(st[1:, 4]))).astype(np.uint8)
    if comp.mean() > 0.995:
        return {"ok": False, "reason": "no limb in the frame (all surface)"}
    img8 = np.clip((l - sky) / max(level - sky, 1e-9) * 200, 0, 255).astype(np.uint8)
    edges = cv2.Canny(img8, 10, 25, L2gradient=True)
    outline = cv2.morphologyEx(comp, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    band = max(9, int(0.01 * min(h, w)))
    near = cv2.dilate(outline, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1)))
    ey, ex = np.nonzero((edges > 0) & (near > 0))
    pts = np.column_stack([ex, ey]).astype(np.float64)
    pts = pts[~((pts[:, 0] <= 3) | (pts[:, 1] <= 3) | (pts[:, 0] >= w - 4) | (pts[:, 1] >= h - 4))]
    rng = np.random.default_rng(seed)
    if len(pts) > 5000:
        pts = pts[rng.choice(len(pts), 5000, replace=False)]
    ys, xs = np.nonzero(comp)
    pick = rng.choice(len(xs), min(600, len(xs)), replace=False)
    lit = np.column_stack([xs[pick], ys[pick]]).astype(np.float64)
    if r is None and r_range is None:
        r_range = (0.05 * min(h, w), 3.0 * max(h, w))
    scale = r or float(np.mean(r_range))
    tol = max(1.5, 0.004 * min(scale, max(h, w)))
    fit = _ransac(pts, lit, True, r=r, r_range=r_range, tol=tol, iters=800, rng=rng)
    if fit is None or fit["span_deg"] < 20:
        return {"ok": False, "reason": "limb not found"}
    # enough directions over the arc found (a disc larger than the frame shows a short one)
    n_wedge = int(min(720, max(72, round(LIMB_WEDGES_ON_ARC * 360.0 / max(fit["span_deg"], 1.0)))))
    c = limb_circle(lum, fit["cx"], fit["cy"], fit["r"], n_wedge=n_wedge, in_frame=True,
                    lit_share=LIMB_LIT_SHARE, guard=LIMB_GUARD, at_edge=True)
    cx, cy, rr = (c["cx"], c["cy"], c["r"]) if c else (fit["cx"], fit["cy"], fit["r"])
    yy, xx = np.mgrid[0:h, 0:w]
    in_disc = (xx - cx) ** 2 + (yy - cy) ** 2 < rr * rr
    lit_frac = float((comp.astype(bool) & in_disc).sum() / max(in_disc.sum(), 1))
    whole = cx - rr >= 0 and cy - rr >= 0 and cx + rr <= w - 1 and cy + rr <= h - 1
    return {"ok": True, "cx": float(cx), "cy": float(cy), "r": float(rr),
            "span_deg": c["span_deg"] if c else fit["span_deg"], "rms": c["rms"] if c else fit["rms"],
            "precise": c is not None, "whole_disc": bool(whole), "lit_fraction": round(lit_frac, 4),
            "sky": sky, "level": level, "reason": ""}


def limb_darkening(lum: np.ndarray, fit: dict, n_bins: int = 40, rho_max: float = 0.97,
                   mask: np.ndarray | None = None) -> dict | None:
    """The Sun's limb darkening, from a whole disc or an arc (fit: fit_limb's). The disc's
    brightness above the sky, the median in each ring (sunspots and faculae don't move it), fitted
    with the quadratic law I(mu) = I0 (1 - a (1 - mu) - b (1 - mu)^2), mu = cos of the angle from
    the disc's centre (1 at the centre, 0 at the limb). Rings out to rho_max of the radius only:
    the blur at the limb softens the last few percent. `mask`: only these pixels count (not
    the Moon's disc in an eclipse, say). Returns {"I0", "a", "b", "rms", "mu_range"} or None (too
    little of the disc in the frame)."""
    lum = np.asarray(lum, np.float32)
    h, w = lum.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rho = np.hypot(xx - fit["cx"], yy - fit["cy"]) / fit["r"]
    inside = rho < rho_max
    if mask is not None:
        inside &= np.asarray(mask, bool)
    if inside.sum() < 200:
        return None
    edges = np.linspace(float(rho[inside].min()), rho_max, n_bins + 1)
    mus, vals = [], []
    v = lum - fit["sky"]
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        sel = (rho >= a) & (rho < b) & inside
        if sel.sum() < 30:
            continue
        rc = math.sqrt((a * a + b * b) / 2)
        mus.append(math.sqrt(max(1 - rc * rc, 0.0)))
        vals.append(float(np.median(v[sel])))
    if len(mus) < 6:
        return None
    mu, I = np.array(mus), np.array(vals)
    x = 1 - mu
    A = np.c_[np.ones_like(x), x, x * x]
    (c0, c1, c2), *_ = np.linalg.lstsq(A, I, rcond=None)
    if c0 <= 0:
        return None
    model = A @ np.array([c0, c1, c2])
    return {"I0": float(c0), "a": float(-c1 / c0), "b": float(-c2 / c0),
            "rms": float(np.sqrt(np.mean((I - model) ** 2)) / c0),
            "mu_range": [round(float(mu.min()), 3), round(float(mu.max()), 3)]}


def flatten_limb(lum: np.ndarray, fit: dict, ld: dict, mu_min: float = 0.1) -> np.ndarray:
    """The disc with its limb darkening divided out (to its centre's level), for contrast: the sky
    is left as it is; mu is held at mu_min or more near the limb, so the noise there isn't blown up."""
    lum = np.asarray(lum, np.float32)
    h, w = lum.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rho2 = ((xx - fit["cx"]) ** 2 + (yy - fit["cy"]) ** 2) / fit["r"] ** 2
    mu = np.sqrt(np.clip(1 - rho2, mu_min ** 2, 1))
    x = 1 - mu
    law = 1 - ld["a"] * x - ld["b"] * x * x
    out = lum.copy()
    d = rho2 < 1
    out[d] = fit["sky"] + (lum[d] - fit["sky"]) / np.maximum(law[d], 0.05)
    return out


# --------------------------------------------------------------------------- the Moon over the Sun

def lit_share(lum: np.ndarray, fit: dict, frac: float = 0.05, k_noise: float = 6.0) -> float | None:
    """The share of a disc (fit: fit_limb's, the whole disc in the frame) that is lit: above `frac`
    of the way from the sky to the bright limb's level and k_noise times the sky's noise (the
    Moon's phase measured, to compare with the ephemeris; fit_limb's own lit_fraction uses
    the limb's threshold, which leaves out the dim ground near the terminator). None without a disc."""
    if not fit or not fit.get("ok") or not fit.get("whole_disc"):
        return None
    lum = np.asarray(lum, np.float32)
    circ = circle_mask(lum.shape, fit["cx"], fit["cy"], fit["r"])
    out = ~circle_mask(lum.shape, fit["cx"], fit["cy"], 1.05 * fit["r"])
    if out.sum() < 100:
        return None
    sky = float(np.median(lum[out]))
    noise = float(1.4826 * np.median(np.abs(lum[out] - sky)))
    sm = cv2.GaussianBlur(lum, (0, 0), 1.5)
    thr = sky + max(k_noise * noise, frac * (float(fit["level"]) - sky))
    return float(((sm > thr) & circ).sum() / max(int(circ.sum()), 1))


def circle_mask(shape, cx: float, cy: float, r: float) -> np.ndarray:
    """True inside a circle (an image's shape: (h, w) or (h, w, c))."""
    h, w = shape[:2]
    yy, xx = np.ogrid[0:h, 0:w]
    return (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r


def moon_mask(lum: np.ndarray, r_sun: float | None = None, moon_ratio: float | None = None,
              grow_px: float = 3.0, seed: int = 0) -> tuple[np.ndarray | None, dict]:
    """Where the Moon covers the Sun in a partial-phase frame (fit_discs: the Moon's limb on the Sun's
    disc; its radius the Sun's times moon_ratio when known), grown by grow_px so the Moon's limb and
    its blur are left out too. Returns (mask or None when no Moon is found, the fit)."""
    lum = np.asarray(lum, np.float32)
    h, w = lum.shape
    rr = (0.8 * r_sun, 1.2 * r_sun) if r_sun else None
    f = fit_discs(lum, r_sun_range=rr if rr else None, moon_ratio=moon_ratio, seed=seed)
    if not f.get("ok") or not f.get("moon"):
        return None, f
    m = f["moon"]
    return circle_mask((h, w), m["cx"], m["cy"], m["r"] + grow_px), f
