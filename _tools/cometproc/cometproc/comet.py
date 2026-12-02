"""Finding and measuring the comet in one frame.

Works on a half-resolution brightness image (2x2 superpixels, as deepskyproc
measures frames). The comet is the brightest *extended* object: stars are
removed with a median filter, and a difference of Gaussians at coma scale picks
out the coma, at several scales so a small comet in a short lens and a big one
in a telescope are both found. The centre is then refined on the central
condensation ("false nucleus") with an intensity-weighted centroid, and its
radial profile gives the coma size.

Coordinates returned are half-resolution pixels (deepskyproc's convention:
x_full = 2 x_half + 0.5).
"""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

from astrocore import stars as _stars

SCALES = (1.0, 2.0, 4.0, 8.0)          # inner Gaussian sigma at quarter resolution (x4 = full-res px)


def _block2(x: np.ndarray) -> np.ndarray:
    h, w = (x.shape[0] // 2) * 2, (x.shape[1] // 2) * 2
    return x[:h, :w].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))


def _noise_of(x: np.ndarray, valid: np.ndarray | None) -> float:
    v = x[valid] if valid is not None else x.ravel()
    v = v[np.isfinite(v)][:: max(1, v.size // 400_000)]
    if v.size == 0:
        return 0.0
    m = np.median(v)
    return 1.4826 * float(np.median(np.abs(v - m)))


STAR_SLOPE = -2.2      # outside its core, a coma fades about as 1/r (slope -1 .. -1.8 in log-log);
                       # a star's glare (scattered light) much faster (-2.5 .. -3.5)
WEAK_SNR, WEAK_REACH = 12.0, 20.0   # below both: a candidate too faint and small to trust its profile
TRAIL_ELONG, CROSS_MIN = 1.3, 0.3   # a small (reach < WEAK_REACH), elongated candidate must be at least this
                                    # bright across its long axis compared with on average around it: a trailed
                                    # star is only as wide as the seeing across its trail (0.08 for the real
                                    # faint star, 0.2-0.45 in synthetic trials), a coma is extended every way,
                                    # trailed or with a tail (0.38 and up). Low, so that no comet is lost


def _candidates(m: np.ndarray, region: np.ndarray, n: int, min_snr: float) -> list[tuple]:
    """Bright extended objects: local maxima of a difference of Gaussians at several scales,
    (snr, px, py, scale) at quarter resolution, strongest first, one per object."""
    h, w = m.shape
    found = []
    for s in SCALES:
        if 6 * s > min(h, w) / 3:
            continue
        d = ndimage.gaussian_filter(m, s) - ndimage.gaussian_filter(m, 6 * s)
        nd = _noise_of(d, region)
        if nd <= 0:
            continue
        sc = np.where(region, d / nd, -np.inf)
        peak = (sc == ndimage.maximum_filter(sc, size=int(4 * s) | 1)) & (sc >= min_snr)
        ys, xs = np.nonzero(peak)
        order = np.argsort(-sc[ys, xs])[: 3 * n]
        found += [(float(sc[ys[i], xs[i]]), int(xs[i]), int(ys[i]), s) for i in order]
    found.sort(key=lambda c: -c[0])
    out = []
    for c in found:
        same = [k for k, o in enumerate(out) if math.hypot(c[1] - o[1], c[2] - o[2]) < 3 * max(c[3], o[3])]
        if same:
            k = same[0]
            # the same object at another scale: keep the larger scale if it is nearly as strong
            if c[3] > out[k][3] and c[0] >= 0.8 * out[k][0]:
                out[k] = (out[k][0], out[k][1], out[k][2], c[3])
            continue
        out.append(c)
        if len(out) >= n:
            break
    return out


def profile_slope(lum: np.ndarray, x: float, y: float, r_in: float, noise: float, bg: float,
                  mask: np.ndarray | None = None, rmax: int = 200) -> tuple[float, float]:
    """Log-log slope of the radial profile outside r_in, as far as it stands above the noise;
    (slope, the radius it reaches)."""
    prof, n = radial_profile(lum - bg, x, y, rmax, mask)
    # the local sky (a bright neighbour's glare, a gradient): the profile far out
    outer = prof[int(0.7 * rmax):]
    outer = outer[np.isfinite(outer)]
    if outer.size:
        prof = prof - float(np.median(outer))
    r = np.arange(len(prof))
    above = (n > 0) & np.isfinite(prof) & (prof > np.maximum(3 * noise / np.sqrt(np.maximum(n, 1)), 0.2 * noise))
    # the run of rings above the noise that starts at r_in (a coma is continuous; scattered noise is not)
    i0 = int(math.ceil(max(3.0, r_in)))
    if i0 >= len(prof) or not above[i0]:
        return float("nan"), float(i0)
    gaps = np.flatnonzero(~above[i0:])
    i1 = i0 + (int(gaps[0]) if gaps.size else len(prof) - i0)
    reach = float(i1 - 1)
    # the slope near the core (r_in .. 4 r_in): the inner coma follows 1/r best; farther out
    # radiation pressure and the coma's edge steepen it
    i2 = min(i1, int(4 * i0) + 1)
    rs, ps = r[i0:i2], prof[i0:i2]
    if len(rs) > 60:                                     # evenly in log r
        k = np.unique(np.round(np.geomspace(1, len(rs), 60)).astype(int) - 1)
        rs, ps = rs[k], ps[k]
    if len(rs) < 5 or rs[-1] < 1.5 * rs[0]:
        return float("nan"), reach
    return float(np.polyfit(np.log(rs), np.log(ps), 1)[0]), reach


def cross_extent(lum: np.ndarray, x: float, y: float, angle_deg: float, half_len: float, r_in: float,
                 reach: float, bg: float, mask: np.ndarray | None = None) -> float:
    """How bright the source is across its long axis compared with on average around it, from r_in
    out to its reach: the summed median profile of a strip +-half_len wide along the long axis
    (by distance across it) over the summed radial profile at the same radii. About 1 for a coma
    (also when trailed, a little less with a tail); much less for a trailed star, whose light
    across the trail is only the seeing's width. NaN when it can't be told."""
    i0 = int(math.ceil(r_in))
    i1 = int(min(4 * i0, reach if math.isfinite(reach) else 4 * i0)) + 1
    if i1 - i0 < 3:
        return float("nan")
    h, w = lum.shape
    rmax = i1 + 1
    x0, x1 = max(0, int(x - rmax)), min(w, int(x + rmax) + 2)
    y0, y1 = max(0, int(y - rmax)), min(h, int(y + rmax) + 2)
    cut = np.nan_to_num(lum[y0:y1, x0:x1].astype(np.float32)) - bg
    yy, xx = np.mgrid[y0:y1, x0:x1]
    a = math.radians(angle_deg)
    along = (xx - x) * math.cos(a) + (yy - y) * math.sin(a)
    across = np.abs(-(xx - x) * math.sin(a) + (yy - y) * math.cos(a))
    sel = (np.abs(along) <= half_len) & (across < rmax)
    if mask is not None:
        sel &= mask[y0:y1, x0:x1]
    k, v = np.round(across[sel]).astype(int), cut[sel]
    cross = np.array([np.median(v[k == i]) if np.any(k == i) else np.nan for i in range(i0, i1)])
    rad, _ = radial_profile(lum.astype(np.float32) - bg, x, y, rmax, mask)
    rad = rad[i0:i1]
    ok = np.isfinite(cross) & np.isfinite(rad)
    den = float(rad[ok].sum())
    if ok.sum() < 3 or den <= 0:
        return float("nan")
    return float(cross[ok].sum()) / den


def detect(lum: np.ndarray, valid: np.ndarray | None = None, hint: tuple[float, float] | None = None,
           search_r: float | None = None, exclude: list[tuple[float, float, float]] | None = None,
           sat: np.ndarray | None = None, rgb: np.ndarray | None = None, n_candidates: int = 5,
           star_slope: float = STAR_SLOPE) -> dict:
    """Find the comet in a half-resolution brightness image.

    Several bright extended objects are considered; each one's radial profile is measured
    outside its core: a coma fades slowly (about 1/r), a bright star's glare fast. The
    strongest comet-like one wins; if none is comet-like, the strongest one is returned with
    star_like = True (the comet may not be in the frame at all).

    hint/search_r: look only within search_r (half-res px) of hint (x, y).
    exclude: circles (x, y, r) in half-res px to ignore.
    sat: saturated pixels (half resolution), left out of the profile.
    rgb: half-resolution colour image: the colour of the object's halo is reported.
    Returns {"found", "x", "y", "snr", "scale", "slope", "star_like", "halo_rgb", "candidates",
    ...measure()} in half-res pixels."""
    q = _block2(np.nan_to_num(lum.astype(np.float32)))
    vq = None
    if valid is not None:
        vq = _block2(valid.astype(np.float32)) > 0.99
    bg = float(np.median(q[vq] if vq is not None else q))
    m = ndimage.median_filter(q - bg, size=5)                # stars (and trails a few px wide) vanish
    if vq is not None:
        m = np.where(vq, m, 0.0)
    h, w = q.shape
    yy, xx = np.mgrid[0:h, 0:w]
    region = np.ones((h, w), bool) if vq is None else ndimage.binary_erosion(vq, iterations=4)
    edge = 6
    region[:edge] = region[-edge:] = False
    region[:, :edge] = region[:, -edge:] = False
    if hint is not None and search_r:
        hx, hy = (hint[0] - 0.5) / 2, (hint[1] - 0.5) / 2
        region &= (xx - hx) ** 2 + (yy - hy) ** 2 <= (search_r / 2) ** 2
    for ex, ey, er in exclude or []:
        region &= (xx - (ex - 0.5) / 2) ** 2 + (yy - (ey - 0.5) / 2) ** 2 > (er / 2) ** 2
    cands = _candidates(m, region, n_candidates, 5.0)
    if not cands:
        return {"found": False, "snr": 0.0}
    mask = None if sat is None else ~sat
    if valid is not None:
        mask = valid if mask is None else (mask & valid)
    measured = []
    for snr, px, py, s in cands:
        res = measure(lum, 2 * px + 0.5, 2 * py + 0.5, valid=valid, search=max(4.0, 3 * s))
        if not res.get("ok"):
            continue
        r_sat = 0.0
        if sat is not None:
            near = comet_mask(lum.shape, res["x"], res["y"], res["r_coma"]) & sat
            if near.any():
                ys, xs = np.nonzero(near)
                r_sat = float(np.percentile(np.hypot(xs - res["x"], ys - res["y"]), 98)) + 1.0
        r_in = max(1.3 * res["r_half"], r_sat + 2.0, 4.0)
        slope, reach = profile_slope(lum, res["x"], res["y"], r_in, res["noise"], res["bg"], mask)
        # comet-like: a halo that reaches well beyond the core (not just a star's own image) and
        # fades slowly (not a bright star's glare)
        extended = reach >= max(3.0 * r_in, 12.0)
        star_like = not (extended and math.isfinite(slope) and slope >= star_slope)
        # a small, elongated halo that fades like a coma may be a trailed star (a long exposure): it
        # must also be extended across its trail
        cross = float("nan")
        if not star_like and reach < WEAK_REACH and res.get("elong", 1.0) >= TRAIL_ELONG:
            cross = cross_extent(lum, res["x"], res["y"], res.get("angle", 0.0), max(1.5, res["r_half"]),
                                 r_in, reach, res["bg"], mask)
            star_like = math.isfinite(cross) and cross < CROSS_MIN
        res.update(found=True, snr=float(snr), scale=float(s), slope=slope, reach=reach, cross=cross,
                   star_like=star_like)
        if rgb is not None:
            ring = comet_mask(lum.shape, res["x"], res["y"], 2 * r_in) & ~comet_mask(lum.shape, res["x"], res["y"], r_in)
            if mask is not None:
                ring &= mask
            if ring.sum() > 20:
                sky = np.median(rgb[::4, ::4].reshape(-1, 3), axis=0)
                hal = np.median(rgb[ring], axis=0) - sky
                res["halo_rgb"] = (hal / max(float(hal[1]), 1e-9)).tolist()
        measured.append(res)
    if not measured:
        return {"found": False, "snr": 0.0}
    # a faint, small comet-like candidate's profile rests on a few noisy rings: it doesn't win
    # over a star-like source more than 100 times brighter (on real frames of a bright star such
    # noise blobs in the glare otherwise pass for a coma)
    top = measured[0]["snr"]
    comet_like = [r for r in measured if not r["star_like"]
                  and (r["snr"] >= WEAK_SNR or r["reach"] >= WEAK_REACH or 100 * r["snr"] >= top)]
    best = dict(comet_like[0] if comet_like else measured[0])
    best["candidates"] = [{k: r.get(k) for k in ("x", "y", "snr", "slope", "reach", "cross", "star_like")}
                         for r in measured]
    return best


def radial_profile(img: np.ndarray, x: float, y: float, rmax: int, valid: np.ndarray | None = None):
    """Mean and median-free robust profile (median per 1-px ring) around (x, y)."""
    h, w = img.shape
    x0, x1 = max(0, int(x - rmax)), min(w, int(x + rmax) + 2)
    y0, y1 = max(0, int(y - rmax)), min(h, int(y + rmax) + 2)
    cut = img[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    r = np.hypot(xx - x, yy - y)
    ok = (r < rmax) & np.isfinite(cut)
    if valid is not None:
        ok &= valid[y0:y1, x0:x1]
    ri = r[ok].astype(np.int32)
    v = cut[ok]
    n = np.bincount(ri, minlength=rmax)
    s = np.bincount(ri, weights=v, minlength=rmax)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s / n
    # median per ring (robust against stars), for rings with enough pixels
    med = mean.copy()
    order = np.argsort(ri, kind="stable")
    ri_s, v_s = ri[order], v[order]
    starts = np.searchsorted(ri_s, np.arange(rmax))
    ends = np.searchsorted(ri_s, np.arange(rmax), side="right")
    for k in range(rmax):
        if ends[k] - starts[k] >= 8:
            med[k] = float(np.median(v_s[starts[k]:ends[k]]))
    return med, n


def measure(lum: np.ndarray, x: float, y: float, valid: np.ndarray | None = None, search: float = 6.0,
            bg: float | None = None, noise: float | None = None) -> dict:
    """Refine the comet's centre near (x, y) and measure it (half-resolution pixels).

    Returns x, y (centroid of the central condensation), peak (above sky), bg, noise (pixel),
    r_half (radius where the profile falls to half its peak), r_coma (where it falls to the
    pixel noise), fwhm and elong (second moments of the central condensation; trailing shows
    as elongation), angle (deg, of the long axis), flux (fixed aperture 3 r_half)."""
    h, w = lum.shape
    img = np.nan_to_num(lum.astype(np.float32))
    if noise is None:
        noise = _stars.robust_noise(np.where(valid, img, np.nan) if valid is not None else img)
    if bg is None:
        v = img[valid] if valid is not None else img
        bg = float(np.median(v[:: max(1, v.size // 500_000)]))
    R = int(max(6, search + 4))
    xi, yi = int(round(x)), int(round(y))
    if not (R <= xi < w - R and R <= yi < h - R):
        return {"ok": False, "x": x, "y": y, "reason": "too close to the edge"}
    cut = ndimage.median_filter(img[yi - R:yi + R + 1, xi - R:xi + R + 1] - bg, size=3)
    sm = ndimage.gaussian_filter(cut, 1.2)
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    inside = xx ** 2 + yy ** 2 <= search ** 2
    k = int(np.argmax(np.where(inside, sm, -np.inf)))
    py, px = divmod(k, 2 * R + 1)
    # sub-pixel peak (quadratic through the 3x3 around the maximum)
    if 1 <= px < 2 * R and 1 <= py < 2 * R:
        dx = 0.5 * (sm[py, px + 1] - sm[py, px - 1]) / max(2 * sm[py, px] - sm[py, px + 1] - sm[py, px - 1], 1e-9)
        dy = 0.5 * (sm[py + 1, px] - sm[py - 1, px]) / max(2 * sm[py, px] - sm[py + 1, px] - sm[py - 1, px], 1e-9)
        dx, dy = float(np.clip(dx, -1, 1)), float(np.clip(dy, -1, 1))
    else:
        dx = dy = 0.0
    cx, cy = xi - R + px + dx, yi - R + py + dy
    peak = float(sm[py, px])
    rmax = int(min(400, max(16, min(h, w) // 4)))
    prof, _ = radial_profile(img - bg, cx, cy, rmax, valid)
    p0 = max(peak, float(prof[0]) if np.isfinite(prof[0]) else peak)
    below = np.flatnonzero(~(prof > 0.5 * p0))
    r_half = float(max(below[0], 0.7)) if below.size else float(rmax)
    # the coma ends where its ring median falls to the pixel noise (rings are averaged over many pixels,
    # so this is where a single frame stops showing it)
    below_n = np.flatnonzero(~(prof > 1.0 * noise))
    r_coma = float(below_n[0]) if below_n.size else float(rmax)
    r_coma = max(r_coma, 2.5 * r_half)
    # the bright coma: where a single frame shows it well above its noise
    below_b = np.flatnonzero(~(prof > 5.0 * noise))
    r_bright = float(np.clip(below_b[0] if below_b.size else rmax, 2.0 * r_half, r_coma))
    # central condensation: weighted centroid and second moments within rc, level from the ring outside
    rc = float(np.clip(2.0 * r_half, 2.0, 30.0))
    for _ in range(4):
        Rc = int(math.ceil(rc + 3))
        x0i, y0i = int(round(cx)), int(round(cy))
        if not (Rc <= x0i < w - Rc and Rc <= y0i < h - Rc):
            break
        c = img[y0i - Rc:y0i + Rc + 1, x0i - Rc:x0i + Rc + 1] - bg
        c = ndimage.median_filter(c, size=3)
        gy, gx = np.mgrid[y0i - Rc:y0i + Rc + 1, x0i - Rc:x0i + Rc + 1]
        rr = np.hypot(gx - cx, gy - cy)
        ring = c[(rr >= rc) & (rr < rc + 2)]
        lev = float(np.median(ring)) if ring.size else 0.0
        wgt = np.where(rr < rc, np.clip(c - lev, 0, None), 0.0)
        s = float(wgt.sum())
        if s <= 0:
            break
        nx, ny = float((wgt * gx).sum() / s), float((wgt * gy).sum() / s)
        moved = math.hypot(nx - cx, ny - cy)
        cx, cy = nx, ny
        if moved < 0.01:
            break
    fwhm = elong = angle = float("nan")
    try:
        mxx = float((wgt * (gx - cx) ** 2).sum() / s)
        myy = float((wgt * (gy - cy) ** 2).sum() / s)
        mxy = float((wgt * (gx - cx) * (gy - cy)).sum() / s)
        tr, det = mxx + myy, mxx * myy - mxy ** 2
        disc = math.sqrt(max(tr * tr / 4 - det, 0))
        l1, l2 = tr / 2 + disc, max(tr / 2 - disc, 1e-6)
        fwhm = 2.3548 * math.sqrt((l1 + l2) / 2)
        elong = math.sqrt(l1 / l2)
        angle = math.degrees(0.5 * math.atan2(2 * mxy, mxx - myy))
    except (NameError, ValueError, ZeroDivisionError):
        pass
    ap = max(3.0, 3.0 * r_half)
    flux = float(_stars.aperture_flux(img, np.array([cx]), np.array([cy]), ap)[0])
    return {"ok": True, "x": cx, "y": cy, "peak": peak, "bg": bg, "noise": float(noise), "r_half": r_half,
            "r_coma": r_coma, "r_bright": r_bright, "fwhm": fwhm, "elong": elong, "angle": angle, "flux": flux, "aperture": ap,
            "peak_snr": peak / noise if noise > 0 else float("nan")}


def comet_mask(shape: tuple[int, int], x: float, y: float, r: float) -> np.ndarray:
    """True inside the circle (x, y, r), any resolution."""
    h, w = shape
    yy, xx = np.ogrid[0:h, 0:w]
    return (xx - x) ** 2 + (yy - y) ** 2 <= r * r
