"""Rendering the HDR corona: looks, Moon treatments, contact images, writers.

Looks
  natural    global asinh tone curve on luminance, colour preserved: smooth
             glow, white corona, pink prominences, like the eye's impression
  enhanced   radial normalisation (NRGF) plus adaptive multi-scale detail in
             log space (in the spirit of Druckmueller's processing) to show
             streamers, loops and fine structure at every distance

Moon
  black       classic black disk at the Moon's mid-totality position
  earthshine  the Moon's Earth-lit surface from the longest exposures, aligned
              on the Moon itself (it moves against the Sun) and composited in
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage

from . import imaging as im
from .workers import pool as worker_pool


# --------------------------------------------------------------------------- writers

# astrocore's (16-bit TIFF, JPEG, float TIFF; RGB in, written as the files expect)
from astrocore.render import _bgr, write_float, write_jpeg, write_tiff16  # noqa: E402,F401


# --------------------------------------------------------------------------- helpers

def radius_map(shape, center) -> np.ndarray:
    yy, xx = np.indices(shape, dtype=np.float32)
    return np.hypot(xx - center[0], yy - center[1])


def white_balance(rad, valid, center, r_moon) -> np.ndarray:
    """Per-channel gains making the inner corona (1.15-1.5 lunar radii) neutral."""
    r = radius_map(valid.shape, center)
    ring = valid & (r > 1.15 * r_moon) & (r < 1.5 * r_moon)
    if ring.sum() < 1000:
        ring = valid
    med = np.array([np.median(rad[..., c][ring]) for c in range(3)], np.float64)
    med = np.where(med > 0, med, 1.0)
    return (med[1] / med).astype(np.float32)


def nblur(x: np.ndarray, w: np.ndarray, sigma: float) -> np.ndarray:
    """Normalised convolution with OpenCV (fast); x may have channels."""
    if sigma <= 0:
        return x
    den = cv2.GaussianBlur(w.astype(np.float32), (0, 0), sigma)
    if x.ndim == 3:
        num = cv2.GaussianBlur((x * w[..., None]).astype(np.float32), (0, 0), sigma)
        return num / np.maximum(den, 1e-6)[..., None]
    num = cv2.GaussianBlur((x * w).astype(np.float32), (0, 0), sigma)
    return num / np.maximum(den, 1e-6)


def _smooth01(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


_HP_UNIT = None


def _hp_unit() -> float:
    """Median |x - blur(x)| of unit white noise (to turn the residual into a noise level)."""
    global _HP_UNIT
    if _HP_UNIT is None:
        z = np.random.default_rng(0).standard_normal((512, 512)).astype(np.float32)
        _HP_UNIT = float(np.median(np.abs(z - cv2.GaussianBlur(z, (0, 0), 1.0))))
    return _HP_UNIT


def quality_map(lum: np.ndarray, valid: np.ndarray, r_moon: float, hs: dict, block: int = 8,
                center=None) -> dict:
    """Signal-to-noise per pixel, and an alpha that fades out where data gets noisy.

    The noise is measured from the image itself (robust median of the
    pixel-scale residual in 8x8 blocks), so it also works on any linear file.
    Near the edge of the image circle only the faint fringe of one or two runs
    is left; there the SNR drops to ~1 and colour noise takes over. Those areas
    fade smoothly to black instead of ending in coloured speckle.
    """
    h, w = lum.shape
    hb, wb = h // block, w // block
    d = np.abs(lum - cv2.GaussianBlur(lum, (0, 0), 1.0)).astype(np.float32)
    d[~valid] = np.nan
    blk = d[:hb * block, :wb * block].reshape(hb, block, wb, block).transpose(0, 2, 1, 3).reshape(hb, wb, -1)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        sig = np.nanmedian(blk, axis=-1) / _hp_unit()
    vb = im.block_mean(valid.astype(np.float32), block)[:hb, :wb]
    lb = im.block_mean(np.where(valid, lum, 0).astype(np.float32), block)[:hb, :wb] / np.maximum(vb, 1e-6)
    ok = (vb > 0.5) & np.isfinite(sig) & (sig > 0)
    snr = np.where(ok, lb / np.where(ok, sig, 1.0), 0.0).astype(np.float32)
    lsnr = np.log10(np.clip(snr, 0.1, 1e5)).astype(np.float32)
    lsnr = nblur(lsnr, ok.astype(np.float32), 2.0)
    lo, hi = (math.log10(max(v, 0.1)) for v in hs.get("fade_snr", [6.0, 25.0]))
    q = _smooth01((lsnr - lo) / max(hi - lo, 1e-6)) * ok
    up = lambda a: cv2.resize(a.astype(np.float32), (wb * block, hb * block), interpolation=cv2.INTER_LINEAR)  # noqa: E731
    q_full = np.zeros((h, w), np.float32)
    q_full[:hb * block, :wb * block] = up(q)
    ls_full = np.zeros((h, w), np.float32)
    ls_full[:hb * block, :wb * block] = up(lsnr)
    # soften the hard edge of the data as well (frame border, image circle)
    feather = max(4.0, hs.get("fade_edge", 0.04) * r_moon)
    dist = cv2.distanceTransform(valid.astype(np.uint8), cv2.DIST_L2, 5)
    alpha = (q_full * _smooth01(dist / feather)).astype(np.float32)
    if center is not None:
        # the inner corona is always bright; its steep gradient only looks like
        # noise to the estimate above, so it is never faded
        rr = radius_map(lum.shape, center) / r_moon
        alpha = np.maximum(alpha, 1 - _smooth01((rr - 1.2) / 0.2))
    alpha[~valid] = 0
    return {"alpha": alpha, "log_snr": ls_full, "snr_blocks": snr}


def chroma(rad_wb: np.ndarray, valid: np.ndarray, log_snr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Per-pixel colour (channel / luminance), smoothed more where the signal is weak.

    The corona is nearly white, so colour can be averaged over a wide area
    where it is noisy; prominences are bright, keep their sharp colour.
    """
    lum = im.luminance(rad_wb)
    w = (valid & (lum > 0)).astype(np.float32) * np.maximum(alpha, 0.02)
    # colour from sums, not averages of ratios (stable in faint pixels)
    fine = nblur(rad_wb, w, 1.2) / np.maximum(nblur(lum, w, 1.2), 1e-12)[..., None]
    coarse = nblur(rad_wb, w, 24.0) / np.maximum(nblur(lum, w, 24.0), 1e-12)[..., None]
    m = _smooth01((log_snr - math.log10(40)) / (math.log10(400) - math.log10(40)))[..., None]
    out = m * fine + (1 - m) * coarse
    return np.clip(out, 0, 4).astype(np.float32)


def crop_box(valid: np.ndarray, margin: float = 0.02) -> tuple[slice, slice]:
    ys, xs = np.nonzero(valid)
    if ys.size == 0:
        return slice(None), slice(None)
    h, w = valid.shape
    my, mx = int(margin * h), int(margin * w)
    return (slice(max(0, ys.min() - my), min(h, ys.max() + my + 1)),
            slice(max(0, xs.min() - mx), min(w, xs.max() + mx + 1)))


def colorize(rad_wb: np.ndarray, y: np.ndarray, saturation: float = 1.0, ratio: np.ndarray | None = None) -> np.ndarray:
    """Apply a tone-mapped luminance y while keeping each pixel's colour."""
    if ratio is None:
        lum = np.maximum(im.luminance(rad_wb), 1e-12)
        ratio = rad_wb / lum[..., None]
    ratio = 1.0 + saturation * (ratio - 1.0)
    out = ratio * y[..., None]
    peak = np.maximum(out.max(axis=-1, keepdims=True), 1.0)    # soft gamut clip: keep hue
    return np.clip(out / peak, 0, 1)


# --------------------------------------------------------------------------- looks

def radial_log_profile(lum, valid, center, r_min, bin_px=2.0):
    """Mean log brightness versus distance from `center` (smoothed), and the bin map."""
    r = radius_map(lum.shape, center)
    use = valid & (r > r_min) & (lum > 0)
    rb = (r / bin_px).astype(np.int32)
    nb = int(rb.max()) + 1
    e = np.log(np.maximum(lum, 1e-12))
    cnt = np.bincount(rb[use], minlength=nb).astype(np.float64)
    s1 = np.bincount(rb[use], weights=e[use], minlength=nb)
    prof = np.where(cnt > 0, s1 / np.maximum(cnt, 1), np.nan)
    good = np.isfinite(prof)
    if good.sum() > 2:                                    # fill gaps (e.g. inside the Moon)
        prof = np.interp(np.arange(nb), np.nonzero(good)[0], prof[good])
    prof = ndimage.uniform_filter1d(np.nan_to_num(prof), 9)
    return prof, rb, r


def natural_params(rad_wb, valid, hs, center=None, r_moon=None, qm: dict | None = None) -> dict:
    """The natural look's tone curve, measured once (so other images can use the same one)."""
    lum = np.maximum(im.luminance(rad_wb), 0)
    good = valid if qm is None else (valid & (qm["alpha"] > 0.5))
    if good.sum() < 1000:
        good = valid
    p: dict = {"beta": 0.0}
    beta = hs.get("natural_radial_compression", 0.0)
    if beta > 0 and center is not None and r_moon:
        # flatten a fraction of the corona's steep radial falloff, so the inner
        # corona keeps its structure instead of burning out to white
        prof, rb, r = radial_log_profile(lum, good, center, 1.0 * r_moon)
        ref = prof[min(int(1.5 * r_moon / 2.0), len(prof) - 1)]
        # compress only across the corona; beyond r_cut the gain stays constant,
        # so the sky is not lifted into a grey haze
        r_cut = hs.get("natural_compression_radius", 2.2) * r_moon
        p.update(beta=beta, prof=prof, ref=float(ref), r_cut=float(r_cut), r_moon=float(r_moon), bin_px=2.0)
        lum = lum * _radial_gain(p, r)
    v = lum[good]
    black = float(np.percentile(v, 0.5))
    if center is not None and r_moon:
        # black point from the sky far from the Sun, not from noisy edge pixels
        rr = radius_map(lum.shape, center)
        sky = good & (rr > hs.get("natural_compression_radius", 2.2) * r_moon * 1.15)
        if sky.sum() > 5000:
            black = float(np.percentile(lum[sky], 5))
    l0 = max(float(np.percentile(v, 25)) - black, 1e-9) * hs["natural_softness"]
    lmax = max(float(np.percentile(v, 99.97)) - black, l0 * 10)
    p.update(black=black, l0=l0, lmax=lmax, gamma=float(hs["natural_gamma"]),
             saturation=float(hs["natural_saturation"]))
    return p


def _radial_gain(p: dict, r: np.ndarray) -> np.ndarray:
    """Radial compression gain at distance r (same units the profile was measured in)."""
    prof = p["prof"]
    rb = (r / p["bin_px"]).astype(np.int32)
    rb_c = np.minimum(rb, int(p["r_cut"] / p["bin_px"]))
    gain = np.exp(-p["beta"] * (prof[np.clip(rb_c, 0, len(prof) - 1)] - p["ref"]))
    gain[r < p["r_moon"]] = 1.0
    return gain.astype(np.float32)


def apply_natural(rad_wb, p: dict, r: np.ndarray | None = None, ratio: np.ndarray | None = None) -> np.ndarray:
    """Tone-map with fixed natural-look parameters. r: distance from the Sun's centre
    in the units the parameters were measured in (needed when radial compression is on)."""
    lum = np.maximum(im.luminance(rad_wb), 0)
    if p["beta"] > 0 and r is not None:
        g = _radial_gain(p, r)
        lum = lum * g
        rad_wb = rad_wb * g[..., None]
    x = np.maximum(lum - p["black"], 0)
    y = np.arcsinh(x / p["l0"]) / np.arcsinh(p["lmax"] / p["l0"])
    y = np.clip(y, 0, 1) ** p["gamma"]
    return colorize(rad_wb, y, p["saturation"], ratio)


def look_natural(rad_wb, valid, hs, center=None, r_moon=None, qm: dict | None = None,
                 ratio: np.ndarray | None = None) -> np.ndarray:
    p = natural_params(rad_wb, valid, hs, center, r_moon, qm)
    r = radius_map(valid.shape, center) if (p["beta"] > 0 and center is not None) else None
    out = apply_natural(rad_wb, p, r, ratio)
    out[~valid] = 0
    if qm is not None:
        out *= qm["alpha"][..., None]
    return out


def _smooth_profile(u_bins, val, cnt, sig_small, sig_large, u_blend):
    """Count-weighted Gaussian smoothing in log radius; narrow near the limb, wide outside."""
    have = cnt > 0
    if have.sum() < 3:
        return np.zeros_like(val)
    du = u_bins[1] - u_bins[0]
    v = np.where(have, val, 0.0)
    out = []
    for sg in (sig_small, sig_large):
        num = ndimage.gaussian_filter1d(v * cnt, sg / du, mode="nearest")
        den = ndimage.gaussian_filter1d(cnt.astype(np.float64), sg / du, mode="nearest")
        sm = np.where(den > 1e-9 * cnt.max(), num / np.maximum(den, 1e-30), np.nan)
        ok = np.isfinite(sm)
        sm = np.interp(u_bins, u_bins[ok], sm[ok])       # flat beyond the data (faded out anyway)
        out.append(sm)
    b = _smooth01(u_bins / max(u_blend, 1e-6))
    return (1 - b) * out[0] + b * out[1]


def nrgf_profile(e: np.ndarray, sel: np.ndarray, r: np.ndarray, r_moon: float, du: float = 0.004):
    """Robust, smooth radial mean and spread of e (median and IQR per log-radius bin).

    The plain per-radius mean jumps wherever the frame edge cuts the annulus
    (a different set of angles is averaged), which drew rings in the enhanced
    look. Medians, wide smoothing in log radius and only well-exposed pixels
    keep the profile smooth.
    """
    u = np.log(np.maximum(r, 1e-3) / r_moon)
    ys, xs = np.nonzero(sel)
    step = max(1, int(len(ys) // 3_000_000))
    ys, xs = ys[::step], xs[::step]
    ub = np.floor(u[ys, xs] / du).astype(np.int64)
    ev = e[ys, xs]
    nb = int(max(ub.max(), np.floor(u.max() / du)) + 2) if ub.size else 2
    ub = np.clip(ub, 0, nb - 1)
    order = np.lexsort((ev, ub))
    ub, ev = ub[order], ev[order]
    cnt = np.bincount(ub, minlength=nb)
    start = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    have = cnt >= 20
    def q(f):
        idx = np.clip(start + np.floor(f * (cnt - 1)).astype(np.int64), 0, max(len(ev) - 1, 0))
        return np.where(have, ev[idx] if len(ev) else 0.0, 0.0)
    med = q(0.5)
    iqr = (q(0.75) - q(0.25)) / 1.349
    w = np.where(have, cnt, 0).astype(np.float64)
    u_bins = (np.arange(nb) + 0.5) * du
    mean = _smooth_profile(u_bins, med, w, 0.006, 0.05, 0.3)
    spread = _smooth_profile(u_bins, iqr, w, 0.01, 0.06, 0.3)
    spread = np.maximum(spread, 0.02)
    k = np.clip(np.floor(u / du).astype(np.int64), 0, nb - 1)
    return mean[k].astype(np.float32), spread[k].astype(np.float32)


def look_enhanced(rad_wb, valid, center, r_moon, hs, qm: dict | None = None,
                  ratio: np.ndarray | None = None) -> np.ndarray:
    lum = np.maximum(im.luminance(rad_wb), 0)
    if qm is None:
        qm = quality_map(lum, valid, r_moon, hs, center=center)
    alpha = qm["alpha"]
    good = valid & (alpha > 0.7)
    floor = max(float(np.percentile(lum[good if good.any() else valid], 1)), 1e-9)
    e = np.log(lum + floor).astype(np.float32)
    r = radius_map(lum.shape, center)
    use = valid & (r > 1.0 * r_moon)
    w = use.astype(np.float32) * np.maximum(alpha, 0.05)
    # radial normalisation (NRGF): subtract the typical brightness and divide by
    # its spread at each distance, so faint outer streamers and bright inner
    # loops share one scale (robust, smooth profiles: see nrgf_profile)
    mean, spread = nrgf_profile(e, good & (r > 1.02 * r_moon), r, r_moon)
    nrgf = (e - mean) / spread
    del mean, spread
    # adaptive multi-scale detail: local-contrast-normalised band-passes of a
    # lightly smoothed image; the contrast floor includes the local noise, so
    # noise is not stretched up to full contrast in faint areas
    es = nblur(e, w, 0.8)
    noise_e = (0.35 * 10.0 ** (-qm["log_snr"])).astype(np.float32)     # log-space noise after the 0.8 px blur
    detail = np.zeros_like(e)
    for sig in hs["enhanced_scales"]:
        bp = es - nblur(es, w, sig)
        loc = np.sqrt(nblur(bp * bp, w, 3 * sig)) + 2.0 * noise_e + 1e-3
        detail += bp / loc
    detail /= max(len(hs["enhanced_scales"]), 1)
    detail *= np.clip(alpha, 0, 1)
    k = hs["enhanced_strength"]
    y_nrgf = 1 / (1 + np.exp(-0.9 * np.clip(nrgf, -30, 30)))
    y_det = 0.5 + 0.12 * k * detail
    nat = look_natural(rad_wb, valid, hs, center, r_moon, qm, ratio).mean(axis=-1)
    y = 0.25 * nat + 0.45 * y_nrgf + 0.30 * y_det
    y = np.clip((y - 0.15) / 0.8, 0, 1)
    out = colorize(rad_wb, y, hs["enhanced_saturation"], ratio)
    out[~valid] = 0
    out *= alpha[..., None]
    return out


# --------------------------------------------------------------------------- Moon

def moon_black(img, center, r) -> np.ndarray:
    d = radius_map(img.shape[:2], center)
    a = np.clip(d - r + 0.5, 0, 1)                       # 1-px anti-aliased edge
    return img * a[..., None]


def _stack_moon(args) -> dict:
    """Moon-aligned weighted sums of one chunk of frames, cropped around the Moon.

    Each frame is in radiance units (exposure and its run's measured exposure
    factor removed). Its weight tapers to zero as the raw level nears clipping,
    the same rule as the corona stacks; a hard saturation cut drew sharp arcs
    wherever the set of usable frames changed. With a reference image, each
    frame is first scaled to it (haze changes from frame to frame).
    """
    from .hdr import load_calibrated, _smoothstep
    items, cal_dir, full, half, taper, ref = args
    size = 2 * half
    lo, hi = taper
    num = np.zeros((size, size), np.float64)
    den = np.zeros((size, size), np.float64)
    scales = []
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    for it in items:
        img, (sat, outside), meta, lv = load_calibrated(it["path"], it["iso"], it["exp"], cal_dir,
                                                         split=True, level=True)
        rgb = im.demosaic_bilinear(img, meta["cfa"]) if full else im.superpixel_rgb(img, meta["cfa"])
        lum = im.luminance(rgb) / it["t_eff"]
        h, w = lum.shape
        good = ~(im.mask_to_rgb_grid(sat, full) | im.mask_to_rgb_grid(outside, full))[:h, :w]
        lvg = im.level_to_rgb_grid(lv, full)[:h, :w]
        m = np.array([[1, 0, it["cx"] - half], [0, 1, it["cy"] - half]], np.float32)
        cl = cv2.warpAffine(lum.astype(np.float32), m, (size, size), flags=flags)
        cv = cv2.warpAffine(good.astype(np.float32), m, (size, size), flags=flags) > 0.999
        lw = cv2.warpAffine(lvg.astype(np.float32), m, (size, size), flags=flags,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=1)
        wt = _smoothstep((hi - lw) / max(hi - lo, 1e-6)) * cv
        sc = 1.0
        if ref is not None:
            sel = (wt > 0.5) & (ref > 0)
            if sel.sum() > 2000:
                sc = float(np.median(cl[sel] / ref[sel]))
                sc = sc if 0.3 < sc < 3 else 1.0
        scales.append(sc)
        num += wt * cl / sc
        den += wt
    return {"num": num, "den": den, "frames": len(items), "scales": scales}


def earthshine_layer(src: dict, geo: dict, hs: dict, workers: int) -> dict | None:
    """Moon-aligned stack of the longest exposures; returns a 0..1 Moon image + quality."""
    run_meta = sorted(src["run_meta"], key=lambda r: r["t_eff"], reverse=True)[: hs["earthshine_runs"]]
    s_, o_ = src["pt_out"]
    r = geo["r_moon"]
    half = int(math.ceil(r * 1.05))
    items = []
    for rm in run_meta:
        for row in src["runs"][rm["key"]]:
            fid = Path(row["path"]).name
            mo = src["prepared"][fid]["moon"]
            if not mo["ok"]:
                continue
            fac = src.get("factors", {}).get(rm["key"], 1.0)
            items.append({"path": row["path"], "iso": rm["iso"], "exp": rm["exp"], "t_eff": rm["t_eff"] * fac,
                          "cx": s_ * mo["cx"] + o_, "cy": s_ * mo["cy"] + o_})
    if len(items) < 3:
        return None
    chunks = [c for c in (items[i::workers] for i in range(workers)) if c]
    taper = tuple(hs["saturation_taper"])
    ref = None
    with worker_pool(max_workers=workers) as pool:
        for _pass in range(2):                       # 1: reference; 2: haze-normalised to it
            parts = list(pool.map(_stack_moon, [(c, src["cal_dir"], src["full"], half, taper, ref) for c in chunks]))
            num = sum(p_["num"] for p_ in parts)
            den = sum(p_["den"] for p_ in parts)
            ref = np.where(den > 0, num / np.maximum(den, 1e-12), 0).astype(np.float32)
    img = ref
    scales = [x for p_ in parts for x in p_["scales"]]
    yy, xx = np.indices(img.shape, dtype=np.float32)
    rr = np.hypot(xx - half, yy - half)
    have = den > 0.3                                  # at least ~a third of a frame's weight
    if (~have & (rr < r)).any():                      # fill holes (saturated in every frame) smoothly
        fill_ = nblur(img, have.astype(np.float32), r / 20)
        img = np.where(have, img, fill_).astype(np.float32)
    disk = rr < 0.97 * r
    # remove the scattered-light halo: a radial profile (it brightens toward
    # the limb) plus a tilted plane (the corona is brighter on one side);
    # surface detail on the scale of maria survives
    # scattered coronal light inside the disk: a smooth radial profile (brighter
    # toward the limb) times low-order angular harmonics (brighter toward the
    # bright streamers). Fitted by least squares and removed; what remains is
    # the Earth-lit surface plus noise.
    rho = rr / r
    th = np.arctan2(yy - half, xx - half)
    sel = disk & have & ((xx.astype(int) % 3) == 0) & ((yy.astype(int) % 3) == 0)
    cols = []
    for p_ in range(5):                                     # radial polynomial, degree 4
        cols.append(rho ** p_)
    for m_ in (1, 2, 3):                                     # angular harmonics x (1, rho, rho^2)
        for q_ in range(3):
            cols.append(np.cos(m_ * th) * rho ** (q_ + 1))
            cols.append(np.sin(m_ * th) * rho ** (q_ + 1))
    a = np.column_stack([c_[sel] for c_ in cols])
    coef, *_ = np.linalg.lstsq(a, img[sel], rcond=None)
    model = sum(c_ * k_ for c_, k_ in zip(cols, coef, strict=True))
    flat = img - model
    # how much surface detail survives: structure on maria scales versus noise
    big = ndimage.gaussian_filter(np.where(disk, flat, 0), r / 25) / np.maximum(
        ndimage.gaussian_filter(disk.astype(np.float32), r / 25), 1e-3)
    fine = flat - ndimage.gaussian_filter(flat, 2)
    noise_big = float(np.std(fine[disk])) / max(r / 25, 1.0)
    detail_snr = float(np.std(big[rr < 0.85 * r]) / max(noise_big, 1e-12))
    v = flat[disk]
    lo, hi = np.percentile(v, [1, 99.5])
    contrast = detail_snr
    lvl_lo, lvl_hi = hs["earthshine_levels"]
    y = lvl_lo + (lvl_hi - lvl_lo) * np.clip((flat - lo) / max(hi - lo, 1e-12), 0, 1)
    # statistics come from the inner 97% (the limb is contaminated by coronal
    # light); the outermost ring is filled from just inside so no dark rim shows
    fill = (rr < 1.01 * r) & ~disk
    if fill.any():
        idx = ndimage.distance_transform_edt(~disk, return_distances=False, return_indices=True)
        y[fill] = y[idx[0][fill], idx[1][fill]]
    y[rr >= 1.01 * r] = 0
    return {"img": y.astype(np.float32), "half": half, "frames": len(items), "snr": contrast,
            "coverage": float(have[disk].mean()) if disk.any() else 0.0,
            "frame_scales": [round(x, 4) for x in scales],
            "raw": img.astype(np.float32), "flattened": np.where(disk, flat, 0).astype(np.float32)}


def moon_earthshine(img, center, r, layer) -> np.ndarray:
    out = moon_black(img, center, r)
    half = layer["half"]
    x0, y0 = int(round(center[0])) - half, int(round(center[1])) - half
    h, w = out.shape[:2]
    ys, xs = slice(max(0, y0), min(h, y0 + 2 * half)), slice(max(0, x0), min(w, x0 + 2 * half))
    sub = layer["img"][ys.start - y0: ys.stop - y0, xs.start - x0: xs.stop - x0]
    d = radius_map(out.shape[:2], center)[ys, xs]
    a = np.clip(r - d - 0.5, 0, 1)                       # inside the disk only
    out[ys, xs] = out[ys, xs] * (1 - a[..., None]) + (sub * a)[..., None]
    return out


# --------------------------------------------------------------------------- contacts

def render_contacts(src: dict, wb: np.ndarray, hs: dict, out_dir: Path, t_mid: float, rep) -> dict:
    from .hdr import _f, load_calibrated
    if not src["runs"]:
        return {}
    out_dir.mkdir(parents=True, exist_ok=True)
    s_, o_ = src["s_o"]
    outs = {}
    for key, rows in src["runs"].items():
        t = _f(rows[len(rows) // 2].get("t_rel_s"), 0.0)
        label = ("C2" if t < t_mid else "C3") + f"_run{key}_{rows[0]['exposure_s']}s".replace("/", "-")
        tiles, best, best_sharp = [], None, -1.0
        for row in rows:
            img, (sat, _), meta = load_calibrated(row["path"], int(_f(row["iso"], 100)), _f(row["exposure_s"]),
                                                  src["cal_dir"], split=True)
            rgb = (im.demosaic_bilinear(img, meta["cfa"]) if src["full"] else im.superpixel_rgb(img, meta["cfa"])) * wb
            satg = im.mask_to_rgb_grid(sat, src["full"])[:rgb.shape[0], :rgb.shape[1]]
            if satg.any():                                  # clipped highlights: white, not tinted
                peak = float(np.percentile(rgb[satg].max(axis=-1), 50))
                rgb[satg] = max(peak, float(rgb.max()) * 0.5)
            lum = im.luminance(rgb)
            small = im.block_mean(lum, max(1, int(round(lum.shape[1] / 1300))))
            g = im.initial_moon(small)
            f = small.shape[1] / lum.shape[1]
            r_expected_full = src["r_guess"] * s_                 # expected Moon radius, output pixels
            r_exp_small = r_expected_full * f
            mo = None
            if g is not None:
                if not (0.6 * r_exp_small < g[2] < 1.4 * r_exp_small):
                    g = (g[0], g[1], r_exp_small)
                mo = im.fit_moon(small, g)
            if mo is not None and mo["ok"] and 0.85 * r_exp_small < mo["r"] < 1.15 * r_exp_small:
                cx, cy, r = mo["cx"] / f, mo["cy"] / f, mo["r"] / f
            elif g is not None:                         # fall back: the dark disk's centre, expected radius
                cx, cy, r = g[0] / f, g[1] / f, r_expected_full
            else:
                cy, cx = ndimage.center_of_mass(lum > np.percentile(lum, 99.5))
                r = r_expected_full
            half = int(1.8 * r)
            y0, x0 = int(cy) - half, int(cx) - half
            ys = slice(max(0, y0), min(lum.shape[0], y0 + 2 * half))
            xs = slice(max(0, x0), min(lum.shape[1], x0 + 2 * half))
            crop = np.maximum(rgb[ys, xs], 0)
            lc = im.luminance(crop)
            l0 = max(float(np.percentile(lc, 70)), 1e-9)
            lmax = max(float(np.percentile(lc, 99.99)), 10 * l0)
            y = np.clip(np.arcsinh(lc / l0) / np.arcsinh(lmax / l0), 0, 1)
            tile = colorize(crop, y, 1.0)
            sharp = _f(row.get("sharpness"), 0.0)
            if sharp > best_sharp:
                best, best_sharp = tile, sharp
            th = cv2.resize(tile, (320, int(320 * tile.shape[0] / max(tile.shape[1], 1))), interpolation=cv2.INTER_AREA)
            th8 = (np.clip(th, 0, 1) * 255).astype(np.uint8)
            cv2.putText(th8, row.get("timestamp", "")[11:19], (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            tiles.append(th8.astype(np.float32) / 255)
        files = []
        if hs["outputs"]["tiff16"]:
            files.append(write_tiff16(out_dir / f"{label}_best.tif", best))
        if hs["outputs"]["jpeg"]:
            files.append(write_jpeg(out_dir / f"{label}_best.jpg", best, hs["jpeg_quality"]))
        cols = min(5, len(tiles))
        rows_n = math.ceil(len(tiles) / cols)
        th_h = max(t.shape[0] for t in tiles)
        strip = np.zeros((rows_n * th_h, cols * 320, 3), np.float32)
        for i, t in enumerate(tiles):
            strip[(i // cols) * th_h:(i // cols) * th_h + t.shape[0], (i % cols) * 320:(i % cols) * 320 + 320] = t
        files.append(write_jpeg(out_dir / f"{label}_sequence.jpg", strip, hs["jpeg_quality"]))
        outs[label] = files
        rep.info(f"contact images: {label} ({len(rows)} frames)")
    return outs


# --------------------------------------------------------------------------- all

def render_all(rad, valid, geo, hs, out: Path, rep, earthshine_src=None, contacts_src=None) -> dict:
    center, r = geo["sun_center"], geo["r_moon"]
    wb = white_balance(rad, valid, center, r)
    rad_wb = rad * wb
    rr = radius_map(valid.shape, center)
    ring = valid & (rr > 1.15 * r) & (rr < 1.5 * r)
    norm = float(np.median(im.luminance(rad_wb)[ring])) if ring.any() else 1.0
    rad_wb /= max(norm, 1e-12)
    outputs: dict = {"white_balance": wb.tolist()}
    qm = quality_map(im.luminance(rad_wb), valid, r, hs, center=center)
    ratio = chroma(rad_wb, valid, qm["log_snr"], qm["alpha"])
    faded = float(((qm["alpha"] < 0.5) & valid).mean() / max(valid.mean(), 1e-9))
    rep.info(f"faded out {faded * 100:.1f}% of the covered area where the signal is too noisy (edges)")
    ys, xs = crop_box(qm["alpha"] > 0.03) if hs["crop"] == "auto" else (slice(None), slice(None))
    outputs["crop"] = [ys.start or 0, ys.stop or valid.shape[0], xs.start or 0, xs.stop or valid.shape[1]]
    moon_c = geo["moon_mid"]

    if hs["outputs"]["float32"]:
        outputs["linear"] = write_float(out / "corona_linear_float32.tif", rad_wb[ys, xs])
    looks = {}
    if "natural" in hs["looks"]:
        looks["natural"] = look_natural(rad_wb, valid, hs, center, r, qm, ratio)
        rep.info("rendered natural look")
    if "enhanced" in hs["looks"]:
        looks["enhanced"] = look_enhanced(rad_wb, valid, center, r, hs, qm, ratio)
        rep.info("rendered enhanced look")
    del rad_wb, ratio

    layer = None
    if "earthshine" in hs["moon"] and earthshine_src:
        workers = hs["workers"] or max(1, min(2, (os.cpu_count() or 2) - 1))
        layer = earthshine_layer(earthshine_src, geo, hs, workers)
        if layer is None:
            rep.warning("earthshine: not enough Moon-fitted long exposures; skipped")
        else:
            outputs["earthshine"] = {"frames": layer["frames"], "contrast_to_noise": layer["snr"],
                                     "disk_coverage": layer["coverage"],
                                     "stack": write_float(out / "earthshine_stack_float32.tif",
                                                          np.repeat(layer["raw"][..., None], 3, -1)),
                                     "flattened": write_float(out / "earthshine_flattened_float32.tif",
                                                              np.repeat(layer["flattened"][..., None], 3, -1))}
            rep.info(f"earthshine from {layer['frames']} frames, detail contrast/noise {layer['snr']:.1f}")
            if layer["snr"] < 5:
                rep.warning("earthshine: little lunar surface detail remains after removing scattered light "
                            f"(detail/noise {layer['snr']:.1f}); the earthshine images may mostly show noise")
    files = []
    for look, img in looks.items():
        for mode in hs["moon"]:
            if mode == "earthshine" and layer is None:
                continue
            res = moon_black(img, moon_c, r) if mode == "black" else moon_earthshine(img, moon_c, r, layer)
            base = out / f"corona_{look}_{'black-moon' if mode == 'black' else 'earthshine'}"
            res = res[ys, xs]
            if hs["outputs"]["tiff16"]:
                files.append(write_tiff16(base.with_suffix(".tif"), res))
            if hs["outputs"]["jpeg"]:
                files.append(write_jpeg(base.with_suffix(".jpg"), res, hs["jpeg_quality"]))
    outputs["images"] = files
    if hs["contacts"] and contacts_src:
        t_mid = 0.5 * (min(r_["t"] for r_ in earthshine_src["run_meta"]) + max(r_["t"] for r_ in earthshine_src["run_meta"])) \
            if earthshine_src else 0.0
        outputs["contacts"] = render_contacts(contacts_src, wb, hs, out / "contacts", t_mid, rep)
    return outputs
