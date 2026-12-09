"""Stage 3: HDR corona.

  1. prepare   every totality frame: calibrate, measure the Moon, build a
               small registration image (parallel)
  2. align     Sun-fixed solution (align.solve): within runs, chained across
               exposures, checked and gap-filled with the Moon's track
  3. stack     each exposure run at full resolution: warp onto the reference,
               sigma-clipped mean, excluding pixels that were saturated,
               outside the image circle or behind the Moon in that frame
  4. merge     measure each run's true exposure from overlaps with its
               neighbours, then a noise-weighted HDR merge -> linear radiance
  5. render    natural and structure-enhanced looks, black or earthshine Moon,
               plus the contact (diamond ring / beads) images (render.py)

Outputs go to <session>/hdr/. Run stacks are temporary (hdr/_work) unless
hdr.keep_work is set.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
from pathlib import Path

import cv2
import numpy as np
from astrocore.values import to_float as _to_float

from . import frames as _frames
from . import imaging as im
from .align import convert, reg_image, solve
from .calibrate import CAL_DIR, Calibrator
from .workers import pool as worker_pool

HDR_DIR = "hdr"
WORK_WIDTH = 1300            # registration grid width (px)

_CAL: dict = {}


def _calibrator(cal) -> tuple[Calibrator, float]:
    """cal: calibration folder, or (folder, flat_iso_match, min_flat, dark_tolerance)."""
    key = tuple(cal) if isinstance(cal, (tuple, list)) else (cal, False, 0.0, 0.15)
    if key not in _CAL:
        _CAL[key] = Calibrator(Path(key[0]), dark_tolerance=key[3], flat_iso_match=key[1])
    return _CAL[key], key[2]


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def load_calibrated(path: str, iso: int, exp: float, cal, split: bool = False, level: bool = False):
    """Calibrated mosaic, Bayer-level 'bad' mask (saturated or outside image circle), meta.

    split=True returns the mask as (saturated, outside_image_circle).
    level=True also returns the raw level (0 = black, 1 = clipping) per Bayer pixel.
    """
    raw, meta = _frames.read_mosaic(Path(path))
    sat = im.saturation_mosaic(raw, meta)
    calib, min_flat = _calibrator(cal)
    img, fmask, _ = calib.apply(raw, iso, exp, meta, min_flat=min_flat)
    outside = np.zeros_like(sat) if fmask is None else ~fmask
    mask = (sat, outside) if split else (sat | outside)
    if level:
        lv = im.raw_level(raw, meta)
        return img, mask, meta, lv
    return img, mask, meta


def noise_estimate(x: np.ndarray, valid: np.ndarray) -> float:
    d = (x[:, 1:] - x[:, :-1])[valid[:, 1:] & valid[:, :-1]]
    if d.size < 100:
        return float(np.std(x)) or 1.0
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / math.sqrt(2)) or 1e-6


# --------------------------------------------------------------------------- 1. prepare

def _prepare(args) -> dict:
    fid, path, iso, exp, cal_dir, b, r_guess = args
    img, (sat, outside), meta = load_calibrated(path, iso, exp, cal_dir, split=True)
    sp = im.superpixel_rgb(img, meta["cfa"])
    lum = im.luminance(sp)
    sat_sp = im.mask_to_rgb_grid(sat, full=False)
    out_sp = im.mask_to_rgb_grid(outside, full=False)
    bad_sp = sat_sp | out_sp
    # saturated pixels are bright: fine for finding the limb, so the Moon fit
    # only ignores what lies outside the image circle (saturated -> treated as peak)
    lum_m = np.where(sat_sp, max(float(lum.max()), 1.0), lum)
    wl = im.block_mean(lum, b).astype(np.float32)
    wl_m = im.block_mean(lum_m, b).astype(np.float32)
    wv = im.block_mean((~bad_sp).astype(np.float32), b) > 0.99
    wv_m = im.block_mean((~out_sp).astype(np.float32), b) > 0.99
    noise = noise_estimate(wl, wv)
    moon = fit_moon_checked(wl_m, wv_m, r_guess)
    reg = reg_image(wl, wv, (moon["cx"], moon["cy"], moon["r"]) if moon["ok"] else None, noise)
    return {"id": fid, "reg": (reg[0].astype(np.float16), reg[1]), "moon": moon, "noise": noise,
            "shape_work": wl.shape, "shape_raw": img.shape, "cfa": meta["cfa"],
            "level": float(np.percentile(wl[wv], 99.5)) if wv.any() else 0.0,
            "bad_frac": float(bad_sp.mean()), "sat_frac": float(sat_sp.mean()),
            # Retain original precision only when a failed fit may need a retry.
            "work": (wl, wv, wl_m, wv_m) if not moon["ok"] else None}


def fit_moon_checked(wl_m, wv_m, r_guess, guesses=None, r_known=None) -> dict:
    """Fit the Moon from the frame's own dark-disk guess, or from given guesses."""
    tried = []
    cands = []
    if guesses is None:
        g = im.initial_moon(wl_m, wv_m)
        if g is not None and 0.6 * r_guess < g[2] < 1.4 * r_guess:
            cands.append(("dark disk", g))
        elif g is not None:
            cands.append(("dark disk, expected radius", (g[0], g[1], r_guess)))
        else:
            cands.append(("frame centre", (wl_m.shape[1] / 2, wl_m.shape[0] / 2, r_guess)))
    else:
        cands = [("neighbour frame", g) for g in guesses]
    best = None
    for src, g in cands:
        m = im.fit_moon(wl_m.astype(np.float32), g, wv_m)
        if m["ok"] and not (0.85 * r_guess < m["r"] < 1.15 * r_guess):
            m["ok"] = False
            m["reason"] = f"radius {m['r']:.0f} px far from expected {r_guess:.0f}"
        m["guess"] = [float(g[0]), float(g[1]), float(g[2])]
        m["guess_source"] = src
        tried.append(f"{src}: {'ok' if m['ok'] else m.get('reason', 'failed')}")
        if m["ok"] and (best is None or m["inliers"] > best["inliers"]):
            best = m
    if best is None and r_known:                 # partial limb: hold the radius, fit the centre
        for src, g in cands:
            m = im.fit_moon_fixed_radius(wl_m.astype(np.float32), (g[0], g[1]), r_known, wv_m)
            m["guess"] = [float(g[0]), float(g[1]), float(r_known)]
            m["guess_source"] = src + ", fixed radius"
            tried.append(f"{src}, fixed radius: {'ok' if m['ok'] else m.get('reason', 'failed')}")
            if m["ok"] and (best is None or m["inliers"] > best["inliers"]):
                best = m
    out = best or m
    out["attempts"] = tried
    return out


# --------------------------------------------------------------------------- 3. stack

def _finite(o):
    """JSON-safe copy: numpy types to Python, NaN/inf to null (strict JSON for a GUI)."""
    if isinstance(o, dict):
        return {str(k): _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    if isinstance(o, np.ndarray):
        return _finite(o.tolist())
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if math.isfinite(o) else None
    return o


SMALL_F = 8          # block size of the small per-run maps


def _smoothstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _stack_run(args) -> dict:
    """Warp every frame of one run onto the reference grid and combine them.

    * Each frame is scaled to the run's middle frame (median ratio over pixels
      well exposed in both), correcting haze or thin cloud that changes from
      frame to frame. Without this, pixels where only the dimmest frames stay
      unsaturated come out too dark, drawing lines along brightness contours.
    * Each frame's weight tapers smoothly as its raw level nears clipping.
    * Weighted, sigma-clipped mean (weighted Welford for numerical stability).
      Clipping needs enough frames: where fewer than 3 (effective) frames are
      usable, e.g. where most are saturated, nothing is rejected; and the
      tolerance never drops below the expected photon + read noise. Otherwise
      the clipping itself draws thin noisy lines along brightness contours.
    The run's raw level per pixel (for the merge's run-to-run taper) is the
    mean over every frame covering it, saturated ones included. Averaging only
    the frames still usable made a mostly saturated run look unsaturated, so it
    kept full weight with its one or two dimmest frames, which sit on the
    sensor's compressed top end: speckled lines along brightness contours.
    """
    (key, items, cal, full, shape, clip_sigma, moon_margin, work_dir, small_f, taper, noise_model) = args
    gain_e, read_sig = noise_model                           # ADU per electron, read noise (ADU)
    h, w = shape
    lo, hi = taper

    def load(it):
        img, (sat, outside), meta, lv = load_calibrated(it["path"], it["iso"], it["exp"], cal, split=True, level=True)
        rgb = im.demosaic_bilinear(img, meta["cfa"]) if full else im.superpixel_rgb(img, meta["cfa"])
        satg = im.mask_to_rgb_grid(sat, full)[:h, :w]
        cover = ~im.mask_to_rgb_grid(outside, full)[:h, :w]
        lvg = im.level_to_rgb_grid(lv, full)[:h, :w]
        rgb = rgb[:h, :w]
        mc = it.get("moon")
        if mc is not None:
            cover &= ~im.disk_mask((h, w), mc[0], mc[1], mc[2] + moon_margin)
        valid = cover & ~satg
        m = np.asarray(it["m"], np.float32)[:2]
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        rgbw = cv2.warpAffine(rgb, m, (w, h), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        vw = cv2.warpAffine(valid.astype(np.float32), m, (w, h), flags=flags,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0.999
        cw = cv2.warpAffine(cover.astype(np.float32), m, (w, h), flags=flags,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0.999
        lw = cv2.warpAffine(lvg, m, (w, h), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
        wt = (_smoothstep((hi - lw) / max(hi - lo, 1e-6)) * vw).astype(np.float32)
        return rgbw, vw, lw, wt, cw

    ref_rgb, ref_v, ref_l, _, _ = load(items[len(items) // 2])
    ref_lum = im.luminance(ref_rgb)
    del ref_rgb

    def scale_of(rgbw, vw, lw):
        # well-exposed pixels first; faint runs fall back to dimmer ones (the
        # median of many noisy ratios is still accurate)
        lum = im.luminance(rgbw[::4, ::4])
        both = (vw & ref_v)[::4, ::4]
        l4, r4, rl = lw[::4, ::4], ref_l[::4, ::4], ref_lum[::4, ::4]
        for lo_l, hi_l in ((0.03, 0.6), (0.004, 0.6)):
            sel = both & (l4 > lo_l) & (l4 < hi_l) & (r4 > lo_l) & (r4 < hi_l)
            if sel.sum() >= 2000:
                num, den = lum[sel], rl[sel]
                if lo_l < 0.03:                      # ratio of sums over brightness bins: robust to noise
                    return float(np.sum(num) / max(np.sum(den), 1e-9))
                return float(np.median(num / np.maximum(den, 1e-9)))
        return 1.0

    wsum = np.zeros((h, w), np.float32)
    w2sum = np.zeros((h, w), np.float32)
    mean = np.zeros((h, w, 3), np.float32)
    m2 = np.zeros((h, w, 3), np.float32)
    lsum = np.zeros((h, w), np.float32)
    ncov = np.zeros((h, w), np.float32)
    scales = []
    for it in items:                                         # pass 1: weighted Welford
        rgbw, vw, lw, wt, cw = load(it)
        sc = scale_of(rgbw, vw, lw)
        scales.append(sc)
        x = rgbw / sc
        w_new = wsum + wt
        r = np.where(w_new > 0, wt / np.maximum(w_new, 1e-12), 0)[..., None]
        d = x - mean
        mean += r * d
        m2 += wt[..., None] * d * (x - mean)
        wsum = w_new
        w2sum += wt * wt
        lsum += cw * lw
        ncov += cw
    level = np.where(ncov > 0, lsum / np.maximum(ncov, 1e-6), 1.0).astype(np.float16)
    del lsum, ncov
    if len(items) >= 4:                                      # pass 2: clipped weighted mean
        std = np.sqrt(m2 / np.maximum(wsum, 1e-6)[..., None])
        expected = 0.7 * np.sqrt(gain_e * np.maximum(mean, 0) + read_sig ** 2)   # demosaicing averages a little
        tol = clip_sigma * np.maximum(std, expected) + 1e-3 * np.abs(mean) + 1.0
        n_eff = wsum * wsum / np.maximum(w2sum, 1e-12)
        clip_ok = n_eff >= 3.0
        del expected
        acc = np.zeros((h, w, 3), np.float32)
        wk = np.zeros((h, w), np.float32)
        for it, sc in zip(items, scales, strict=True):
            rgbw, vw, lw, wt, _ = load(it)
            x = rgbw / sc
            keep = (wt > 0) & ((np.abs(x - mean) <= tol).all(axis=-1) | ~clip_ok)
            wk_i = np.where(keep, wt, 0).astype(np.float32)
            acc += wk_i[..., None] * x
            wk += wk_i
        stack = np.where(wk[..., None] > 0, acc / np.maximum(wk, 1e-6)[..., None], mean)
        count = np.where(wk > 0, wk, wsum).astype(np.float32)
    else:
        stack, count = mean, wsum
    base = Path(work_dir) / f"run_{key}"
    np.save(f"{base}_stack.npy", stack.astype(np.float32))
    np.save(f"{base}_count.npy", count.astype(np.float32))
    np.save(f"{base}_level.npy", level)
    small = im.block_mean(im.luminance(stack), small_f).astype(np.float32)
    small_c = im.block_mean(count.astype(np.float32), small_f).astype(np.float32)
    np.save(f"{base}_small.npy", small)
    np.save(f"{base}_smallc.npy", small_c)
    np.save(f"{base}_smalll.npy", im.block_mean(level.astype(np.float32), small_f).astype(np.float32))
    return {"key": key, "frames": len(items), "coverage": float((count > 0).mean()),
            "frame_scales": [round(x, 4) for x in scales]}


# --------------------------------------------------------------------------- 4. merge

def exposure_factors(runs: list[dict], small: dict, small_c: dict, ref_key, small_l: dict | None = None,
                     max_level: float = 0.6) -> dict:
    """Correct nominal exposures from the overlap of exposure-neighbour runs.

    For neighbours a, b: median of (S_b / t_b) / (S_a / t_a) over pixels that
    are well exposed (above noise, not saturated) in both. Chained from the
    reference run, so factors are relative to its nominal exposure.
    """
    order = sorted(runs, key=lambda r: r["t_eff"])
    keys = [r["key"] for r in order]
    teff = {r["key"]: r["t_eff"] for r in order}
    ratio = {}
    for a, b in zip(keys[:-1], keys[1:], strict=True):
        sa, sb = small[a], small[b]
        ca, cb = small_c[a], small_c[b]
        # every frame valid in both runs (no saturation, inside image circle)
        # and well above each run's noise
        full_a = ca >= 0.99 * max(float(ca.max()), 1e-9)
        full_b = cb >= 0.99 * max(float(cb.max()), 1e-9)
        na = noise_estimate(sa, full_a)
        nb = noise_estimate(sb, full_b)
        # strictest selection first (clear of clipping, high signal); relax if
        # the overlap is too small, e.g. between the two longest exposures
        good, tier = None, 0
        for tier, (lvl_max, snr) in enumerate(((max_level, 30), (0.75, 15), (0.85, 8))):  # noqa: B007 (read after the loop)
            g = full_a & full_b & (sa > snr * na) & (sb > snr * nb)
            if small_l is not None:
                g &= (small_l[a] < lvl_max) & (small_l[b] < lvl_max)
            good = g
            if g.sum() >= 50:
                break
        if good.sum() < 50:
            ratio[(a, b)] = (1.0, int(good.sum()), "nominal: no usable overlap")
            continue
        r = float(np.median((sb[good] / teff[b]) / (sa[good] / teff[a])))
        ratio[(a, b)] = (r, int(good.sum()), "measured" if tier == 0 else "measured (relaxed)")
    k = {ref_key: 1.0}
    i0 = keys.index(ref_key)
    for i in range(i0 + 1, len(keys)):
        k[keys[i]] = k[keys[i - 1]] * ratio[(keys[i - 1], keys[i])][0]
    for i in range(i0 - 1, -1, -1):
        k[keys[i]] = k[keys[i + 1]] / ratio[(keys[i], keys[i + 1])][0]
    return {"factor": k, "pair_ratio": {f"{a}->{b}": v for (a, b), v in ratio.items()}}


def gain_fields(runs: list[dict], small: dict, small_c: dict, small_l: dict, factors: dict, ref_key,
                sigma_px: float, iterations: int = 5, max_level=0.6) -> tuple[dict, dict]:
    """Smooth brightness corrections per run, matching every run to the others.

    One exposure factor per run cannot fix brightness differences that vary
    across the field: a haze gradient that changes between runs, light
    scattered in the air, or a flat field that fits the lights imperfectly
    near the image circle's edge. Where one run's coverage ends (frame
    border, image circle, saturation), such a difference shows as a seam:
    faint in the natural look, strong in the enhanced one.

    On the small maps, each run is compared with the consensus of all other
    runs where both are well exposed; the log ratio is smoothed (scale
    `sigma_px`) and extended across the run's whole coverage, then applied.
    Repeated a few times, the runs converge to one consistent picture. A
    gradient shared by all runs cannot be seen this way and stays.
    """
    keys = [r["key"] for r in runs]
    te = {r["key"]: r["t_eff"] * factors[r["key"]] for r in runs}
    lq, good, wt = {}, {}, {}
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    for k in keys:
        sm, c = small[k], small_c[k]
        full_c = c >= 0.99 * max(float(c.max()), 1e-9)
        nz = noise_estimate(sm, full_c)
        snr = sm / max(nz, 1e-9)
        lim = max_level.get(k, 0.6) if isinstance(max_level, dict) else max_level
        g = full_c & (small_l[k] < lim) & (snr > 20)
        g = cv2.erode(g.astype(np.uint8), k3).astype(bool)          # away from coverage edges
        good[k] = g
        lq[k] = np.where(g, np.log(np.maximum(sm, 1e-9) / te[k]), 0).astype(np.float32)
        wt[k] = np.where(g, np.minimum(snr, 300.0) ** 2, 0).astype(np.float32)
    gain = {k: np.zeros_like(lq[k]) for k in keys}
    if len(keys) < 2 or sigma_px <= 0:
        return gain, {}

    def blur(a, sg):
        return cv2.GaussianBlur(a, (0, 0), sg)

    for _ in range(iterations):
        acc = sum(wt[k] * (lq[k] + gain[k]) for k in keys)
        wsum = sum(wt[k] for k in keys)
        new = {}
        for k in keys:
            wo = wsum - wt[k]
            others = (acc - wt[k] * (lq[k] + gain[k])) / np.maximum(wo, 1e-9)
            ov = good[k] & (wo > 0)
            if ov.sum() < 30:
                new[k] = gain[k]
                continue
            r = np.where(ov, others - lq[k], 0).astype(np.float32)
            ww = np.where(ov, np.minimum(wt[k], wo), 0).astype(np.float32)
            ww /= max(float(ww.max()), 1e-12)
            glob = float(np.sum(r * ww) / max(np.sum(ww), 1e-12))
            n1, d1 = blur(r * ww, sigma_px), blur(ww, sigma_px)
            n2, d2 = blur(r * ww, 4 * sigma_px), blur(ww, 4 * sigma_px)
            g1 = n1 / np.maximum(d1, 1e-12)
            g2 = n2 / np.maximum(d2, 1e-12)
            a1 = np.clip(d1 / (0.2 * max(float(d1.max()), 1e-12)), 0, 1)
            a2 = np.clip(d2 / (0.05 * max(float(d2.max()), 1e-12)), 0, 1)
            g = a1 * g1 + (1 - a1) * (a2 * g2 + (1 - a2) * glob)
            new[k] = np.clip(g, -0.4, 0.4).astype(np.float32)
        gain = new
    # the reference run keeps its level (exposure factors are relative to it)
    off = float(np.sum(gain[ref_key] * wt[ref_key]) / max(np.sum(wt[ref_key]), 1e-12)) if ref_key in gain else 0.0
    stats = {}
    for k in keys:
        gain[k] = gain[k] - off
        cov = small_c[k] > 0
        v = gain[k][cov] if cov.any() else gain[k].ravel()
        stats[k] = {"p5_pct": round(float(np.expm1(np.percentile(v, 5))) * 100, 2),
                    "median_pct": round(float(np.expm1(np.median(v))) * 100, 2),
                    "p95_pct": round(float(np.expm1(np.percentile(v, 95))) * 100, 2)}
    return gain, stats


def linearity(runs: list[dict], small: dict, small_c: dict, small_l: dict, factors: dict, gains: dict,
              tolerance: float = 0.015) -> dict:
    """Where each run's response stops being linear, measured against its shorter neighbour.

    Sensors compress their response some way below clipping, and how far
    below can differ between exposures (it did for one 0.8 s run in the 2024
    data: 8% low at 65% of full scale). For each run, its radiance divided by
    its next-shorter neighbour's (both brightness-matched) is followed as the
    run's raw level rises, using only pixels where the neighbour is well
    within its linear range. The knee is the first level where the ratio falls
    `tolerance` below its value at levels 0.15-0.4.
    """
    order = sorted(runs, key=lambda r: r["t_eff"] * factors[r["key"]])
    out = {}
    for a, b in zip(order[:-1], order[1:], strict=True):
        ka, kb = a["key"], b["key"]
        la = small[ka] / (a["t_eff"] * factors[ka]) * np.exp(gains[ka])
        lb = small[kb] / (b["t_eff"] * factors[kb]) * np.exp(gains[kb])
        ca, cb = small_c[ka], small_c[kb]
        lva, lvb = small_l[ka], small_l[kb]
        ok = (ca >= 0.99 * max(float(ca.max()), 1e-9)) & (cb > 0.2 * max(float(cb.max()), 1e-9)) \
            & (lva < 0.45) & (la > 0) & (lb > 0)
        q = np.where(ok, lb / np.where(la > 0, la, 1.0), np.nan)
        base = ok & (lvb > 0.15) & (lvb < 0.4)
        curve, knee = [], None
        if base.sum() >= 50:
            ref = float(np.nanmedian(q[base]))
            for lo_ in np.arange(0.40, 0.90, 0.05):
                sel = ok & (lvb >= lo_) & (lvb < lo_ + 0.05)
                if sel.sum() < 30:
                    continue
                v = float(np.nanmedian(q[sel]) / ref)
                curve.append([round(float(lo_), 2), round(v, 4)])
                if knee is None and v < 1 - tolerance:
                    knee = round(float(lo_), 2)
        out[kb] = {"knee": knee, "ratio_by_level": curve, "against": ka}
    return out


def _upsample(g: np.ndarray, f: int, shape: tuple) -> np.ndarray:
    """Small-map field (f x f block means) back to the full grid."""
    h, w = shape
    up = cv2.resize(g.astype(np.float32), (g.shape[1] * f, g.shape[0] * f), interpolation=cv2.INTER_LINEAR)
    out = np.empty((h, w), np.float32)
    hh, ww = min(h, up.shape[0]), min(w, up.shape[1])
    out[:hh, :ww] = up[:hh, :ww]
    if ww < w:
        out[:hh, ww:] = up[:hh, ww - 1:ww]
    if hh < h:
        out[hh:, :] = out[hh - 1:hh, :]
    return out


def merge(runs: list[dict], work_dir: Path, factors: dict, read_noise: dict, alpha100: float,
          shape: tuple, taper: tuple = (0.5, 0.85), feather_px: float = 48.0,
          gains: dict | None = None, small_f: int = 8, tapers: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Noise-weighted HDR merge into linear radiance (ADU/s at ISO 100).

    Each run is first scaled by its exposure factor and smooth gain field
    (see gain_fields). Its weight is 1/variance, multiplied by
      * a saturation taper: 1 below taper[0] of the clipping level, falling
        smoothly to 0 at taper[1], so runs hand over gradually, not at a seam
      * an edge feather: ramping up over feather_px from any edge of the run's
        coverage (frame border, image circle, Moon, saturated area)
    """
    h, w = shape
    num = np.zeros((h, w, 3), np.float32)
    den = np.zeros((h, w), np.float32)
    lo, hi = taper
    for r in runs:
        base = work_dir / f"run_{r['key']}"
        s = np.load(f"{base}_stack.npy")
        c = np.load(f"{base}_count.npy").astype(np.float32)
        lv = np.load(f"{base}_level.npy").astype(np.float32)
        te = r["t_eff"] * factors[r["key"]]
        lo, hi = (tapers or {}).get(r["key"], taper)
        lum = np.maximum(im.luminance(s), 0)
        alpha = alpha100 * r["iso"] / 100.0                  # ADU per electron at this ISO
        sig_r = read_noise.get(r["iso"], 8.0)
        wgt = c * te * te / (alpha * lum + sig_r ** 2)       # 1 / variance of radiance
        x = np.clip((hi - lv) / max(hi - lo, 1e-6), 0, 1)
        wgt *= x * x * (3 - 2 * x)                            # smoothstep saturation taper
        if feather_px > 0:
            dist = cv2.distanceTransform((c > 0).astype(np.uint8), cv2.DIST_L2, 5)
            f = np.clip(dist / feather_px, 0, 1)
            wgt *= f * f * (3 - 2 * f)
        if gains and r["key"] in gains:
            s *= np.exp(_upsample(gains[r["key"]], small_f, (h, w)))[..., None]
        num += (wgt / te)[..., None] * s
        den += wgt
        del s, c, lum, wgt, lv
    rad = np.where(den[..., None] > 0, num / np.maximum(den, 1e-30)[..., None], 0.0).astype(np.float32)
    return rad, den > 0


# --------------------------------------------------------------------------- driver

def read_rows(manifest: Path) -> list[dict]:
    with open(manifest, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def group_runs(rows: list[dict], cls: str) -> dict:
    """Frames of one class grouped by exposure run (consecutive ISO + exposure)."""
    sel = sorted((r for r in rows if r.get("cls") == cls), key=lambda r: _f(r.get("t_rel_s"), 0.0))
    runs: dict = {}
    last, n = None, 0
    for r in sel:
        key = r.get("run") or ""
        sig = (key, r["iso"], r["exposure_s"]) if key else (r["iso"], r["exposure_s"])
        if sig != last:
            n += 1
            last = sig
        runs.setdefault(f"{n:02d}", []).append(r)
    return runs


def _prepare_frames(cal, full, rep, runs_rows, summary_inv):
    """Step 1: each frame calibrated onto the work grid, its Sun and Moon fitted (failed Moon fits retried from
    the nearest good frames)."""
    # ---- 1. prepare
    frames_in = []
    for key, rs in runs_rows.items():
        for r in rs:
            frames_in.append({"id": Path(r["path"]).name, "path": r["path"], "iso": int(_f(r["iso"], 100)),
                              "exp": _f(r["exposure_s"]), "t": _f(r["t_rel_s"], 0.0), "run": key})
    r_full = (summary_inv.get("plate_scale") or {}).get("moon_radius_px") or 1000.0
    # work grid: superpixel (half res) block-averaged by b
    probe_img, _, _ = load_calibrated(frames_in[0]["path"], frames_in[0]["iso"], frames_in[0]["exp"], cal)
    width_sp = probe_img.shape[1] // 2
    b = max(1, int(round(width_sp / WORK_WIDTH)))
    r_guess = r_full / (2 * b)
    rep.info(f"{len(frames_in)} totality frames in {len(runs_rows)} exposure runs; "
             f"output at {'full' if full else 'half'} resolution")
    prepared = {}
    with worker_pool(max_workers=max(1, min(4, (os.cpu_count() or 2) - 1))) as pool:
        args = [(f["id"], f["path"], f["iso"], f["exp"], cal, b, r_guess) for f in frames_in]
        for i, res in enumerate(pool.map(_prepare, args, chunksize=2)):
            prepared[res["id"]] = res
            rep.progress(i + 1, len(args), "prepared")
    shape_raw = prepared[frames_in[0]["id"]]["shape_raw"]

    # retry failed Moon fits from the nearest frames (in time) whose fit worked:
    # the pointing hardly changes over a few seconds
    tmap = {f["id"]: f["t"] for f in frames_in}
    ok_ids = [i for i, p in prepared.items() if p["moon"]["ok"]]
    first_ok = len(ok_ids)
    r_known = float(np.median([prepared[i]["moon"]["r"] for i in ok_ids])) if ok_ids else None
    if not ok_ids:
        # No neighbour can rescue a failed fit, so its work arrays are no longer needed.
        for p in prepared.values():
            p.pop("work", None)
    rescued = 0
    for fid, p in prepared.items():
        if p["moon"]["ok"] or not ok_ids:
            continue
        near = sorted(ok_ids, key=lambda i: abs(tmap[i] - tmap[fid]))[:3]
        guesses = [(prepared[i]["moon"]["cx"], prepared[i]["moon"]["cy"], prepared[i]["moon"]["r"]) for i in near]
        wl, wv, wl_m, wv_m = p["work"]
        m2 = fit_moon_checked(wl_m.astype(np.float32), wv_m, r_guess, guesses, r_known=r_known)
        m2["attempts"] = p["moon"].get("attempts", []) + m2["attempts"]
        if m2["ok"]:
            p["moon"] = m2
            reg = reg_image(wl.astype(np.float32), wv, (m2["cx"], m2["cy"], m2["r"]), p["noise"])
            p["reg"] = (reg[0].astype(np.float16), reg[1])
            rescued += 1
        else:
            p["moon"]["attempts"] = m2["attempts"]
        p.pop("work", None)  # free this frame's work arrays now, not only at the end
    for p in prepared.values():
        p.pop("work", None)
    n_ok = sum(p["moon"]["ok"] for p in prepared.values())
    rep.info(f"Moon limb fitted in {n_ok}/{len(prepared)} frames ({first_ok} directly, {rescued} from a neighbour's position)")
    return b, frames_in, prepared, r_guess, r_known, shape_raw, tmap


def _align_frames(b, frames_in, full, hs, prepared, rep, shape_raw):
    """Step 2: every frame aligned on the Moon, from the work grid to the output grid."""
    # ---- 2. align
    solve_in = []
    for f in frames_in:
        p = prepared[f["id"]]
        solve_in.append({"id": f["id"], "run": f["run"], "t": f["t"],
                         "t_eff": f["exp"] * f["iso"] / 100.0,
                         "reg": (p["reg"][0].astype(np.float32), p["reg"][1]), "moon": p["moon"]})
    sol = solve(solve_in, min_cc=hs["min_cc"], moon_tol=hs["moon_tol_px"], log=rep.info)
    rep.info(f"alignment: {sol['report'].get('methods')}; reference {sol['ref']}")
    for f in solve_in:
        f["reg"] = None
    # work grid -> output grid
    if full:
        s_, o_ = 2.0 * b, b - 0.5
        shape = (shape_raw[0], shape_raw[1])
    else:
        s_, o_ = float(b), (b - 1) / 2.0
        shape = (shape_raw[0] // 2, shape_raw[1] // 2)
    to_out = lambda m: convert(m, s_, o_)                       # noqa: E731
    pt_out = lambda x, y: (s_ * x + o_, s_ * y + o_)            # noqa: E731
    return o_, pt_out, s_, shape, sol, to_out


def _stack_runs(cal, cal_dir, full, hs, out, prepared, pt_out, r_known, rep, runs_rows, s_, shape, sol, tmap,
                to_out, work, workers):
    """Step 3: each exposure run stacked; each frame's alignment recorded for later stages."""
    # ---- 3. stack runs
    cal_idx = json.loads((Path(cal_dir) / "calibration.json").read_text())["masters"] if (Path(cal_dir) / "calibration.json").exists() else []
    read_noise = {m["iso"]: m["stats"]["pixel_noise"] for m in cal_idx if m["kind"] == "bias"}
    jobs = []
    run_meta = []
    for key, rs in runs_rows.items():
        items = []
        for r in rs:
            fid = Path(r["path"]).name
            if sol["method"].get(fid) in (None, "unaligned", "pending"):
                continue
            mo = prepared[fid]["moon"]
            if mo["ok"]:
                mc = (*pt_out(mo["cx"], mo["cy"]), mo["r"] * s_)
            elif sol["moon_track"] and r_known:          # no fit: the Moon's track says where it is
                cxk, cyk, tm = sol["moon_track"]
                dtf = tmap[fid] - tm
                pg = np.array([cxk[0] + cxk[1] * dtf, cyk[0] + cyk[1] * dtf, 1.0])
                pf = sol["maps"][fid] @ pg
                mc = (*pt_out(pf[0], pf[1]), r_known * s_)
            else:
                mc = None
            items.append({"path": r["path"], "iso": int(_f(r["iso"], 100)), "exp": _f(r["exposure_s"]),
                          "m": to_out(sol["maps"][fid]).tolist(), "moon": mc})
        if not items:
            rep.warning(f"run {key}: no aligned frames; skipped")
            continue
        iso, exp = int(_f(rs[0]["iso"], 100)), _f(rs[0]["exposure_s"])
        run_meta.append({"key": key, "iso": iso, "exp": exp, "t_eff": exp * iso / 100.0, "frames": len(items),
                         "t": _f(rs[len(rs) // 2]["t_rel_s"], 0.0)})
        jobs.append((key, items, cal, full, shape, hs["clip_sigma"], hs["moon_margin_px"], str(work), SMALL_F,
                     tuple(hs["saturation_taper"]),
                     (hs["alpha_adu_per_e_iso100"] * iso / 100.0, read_noise.get(iso, 8.0))))
    # each frame's alignment, for later stages (the timelapse)
    frame_maps = {"grid": "full" if full else "half", "shape": list(shape), "ref": sol["ref"], "frames": []}
    for j in jobs:
        for it in j[1]:
            frame_maps["frames"].append({"file": Path(it["path"]).name, "path": it["path"], "run": j[0],
                                         "iso": it["iso"], "exp": it["exp"], "m": it["m"],
                                         "moon": None if it["moon"] is None else [float(v) for v in it["moon"]]})
    (out / "frames.json").write_text(json.dumps(frame_maps, indent=1), encoding="utf-8")
    done = 0
    transparency = {}
    with worker_pool(max_workers=workers) as pool:
        for res in pool.map(_stack_run, jobs):
            done += 1
            transparency[res["key"]] = res["frame_scales"]
            spread = (max(res["frame_scales"]) / max(min(res["frame_scales"]), 1e-9) - 1) * 100
            rep.progress(done, len(jobs), f"stacked run {res['key']} ({res['frames']} frames, "
                                          f"frame-to-frame brightness spread {spread:.0f}%)", every_s=0)
    return read_noise, run_meta, transparency


def _merge_runs(frames_in, full, hs, out, prepared, pt_out, r_guess, read_noise, rep, run_meta, runs_rows, s_,
                shape, sol, work):
    """Step 4: the runs merged into one linear HDR image, and the geometry for rendering."""
    # ---- 4. merge
    small = {r["key"]: np.load(work / f"run_{r['key']}_small.npy") for r in run_meta}
    small_c = {r["key"]: np.load(work / f"run_{r['key']}_smallc.npy") for r in run_meta}
    ref_run = next((r["key"] for r in run_meta if any(Path(x["path"]).name == sol["ref"] for x in runs_rows[r["key"]])),
                   run_meta[len(run_meta) // 2]["key"])
    small_l = {r["key"]: np.load(work / f"run_{r['key']}_smalll.npy") for r in run_meta}
    ef = exposure_factors(run_meta, small, small_c, ref_run, small_l)
    r_out = float(np.median([p["moon"]["r"] for p in prepared.values() if p["moon"]["ok"]] or [r_guess])) * s_
    sig_g = hs["gain_match_scale"] * r_out / SMALL_F
    lo_t, hi_t = hs["saturation_taper"]
    tapers, limits, lin = {}, {}, {}
    if hs.get("linearity_check", True) and sig_g > 0:
        g0, _ = gain_fields(run_meta, small, small_c, small_l, ef["factor"], ref_run, sig_g, max_level=0.45)
        lin = linearity(run_meta, small, small_c, small_l, ef["factor"], g0)
        for k_, v_ in lin.items():
            if v_["knee"] is not None and v_["knee"] < hi_t:
                hi_k = max(v_["knee"], 0.3)
                tapers[k_] = (min(lo_t, hi_k - 0.25), hi_k)
                limits[k_] = min(0.6, hi_k - 0.05)
                rm_ = next(r_ for r_ in run_meta if r_["key"] == k_)
                rep.info(f"run {k_} ({rm_['exp']:g} s, ISO {rm_['iso']}) responds non-linearly above "
                         f"{hi_k * 100:.0f}% of full scale; it hands over to shorter exposures below that")
    gains, gain_stats = gain_fields(run_meta, small, small_c, small_l, ef["factor"], ref_run, sig_g,
                                    max_level=limits or 0.6)
    if gain_stats:
        worst = max(max(abs(v["p5_pct"]), abs(v["p95_pct"])) for v in gain_stats.values())
        rep.info(f"matched brightness between runs across the field (largest local correction {worst:.1f}%)")
    if hs.get("save_run_maps"):
        maps = {}
        for r_ in run_meta:
            k_ = r_["key"]
            maps[f"lum_{k_}"] = (small[k_] / (r_["t_eff"] * ef["factor"][k_])).astype(np.float32)
            maps[f"count_{k_}"] = small_c[k_].astype(np.float16)
            maps[f"level_{k_}"] = small_l[k_].astype(np.float16)
            maps[f"gain_{k_}"] = gains.get(k_, np.zeros_like(small[k_])).astype(np.float16)
        np.savez_compressed(out / "run_maps.npz", **maps)
        rep.info(f"saved per-run maps for diagnosis: {out / 'run_maps.npz'}")
    rad, valid = merge(run_meta, work, ef["factor"], read_noise, hs["alpha_adu_per_e_iso100"], shape,
                       taper=tuple(hs["saturation_taper"]),
                       feather_px=float(hs["edge_feather_px"]) * (1.0 if full else 0.5),
                       gains=gains, small_f=SMALL_F, tapers=tapers)
    lum_rad = im.luminance(rad)
    dyn = float(np.percentile(lum_rad[valid], 99.9) / max(np.percentile(lum_rad[valid], 1), 1e-12)) if valid.any() else 0

    # ---- geometry for rendering (output coords)
    geo = {"r_moon": float(np.median([p["moon"]["r"] for p in prepared.values() if p["moon"]["ok"]] or [r_guess])) * s_}
    if sol["moon_track"]:
        cxk, cyk, t_mid_fit = sol["moon_track"]
        t_first = min(f["t"] for f in frames_in)
        t_last = max(f["t"] for f in frames_in)
        t_mid = 0.5 * (t_first + t_last)
        dt = t_mid - t_mid_fit
        geo["moon_mid"] = pt_out(cxk[0] + cxk[1] * dt, cyk[0] + cyk[1] * dt)
        geo["moon_velocity_px_s"] = (cxk[1] * s_, cyk[1] * s_)
    else:
        ref_moon = prepared[sol["ref"]]["moon"]
        geo["moon_mid"] = pt_out(ref_moon["cx"], ref_moon["cy"])
    geo["sun_center"] = geo["moon_mid"]          # at mid-totality the Sun and Moon centres nearly coincide
    return dyn, ef, gain_stats, geo, lin, rad, tapers, valid


def _render_outputs(b, cal, dyn, ef, frames_in, full, gain_stats, geo, hs, lin, o_, out, prepared, r_guess, rad,
                    rep, rows, run_meta, runs_rows, s_, shape, sol, tapers, transparency, valid, work):
    """Step 5: the renderings and the report."""
    from . import render
    # ---- 5. render
    outputs = render.render_all(rad, valid, geo, hs, out, rep,
                                earthshine_src={"runs": runs_rows, "prepared": prepared, "run_meta": run_meta,
                                                "factors": ef["factor"],
                                                "cal_dir": cal, "full": full, "shape": shape,
                                                "pt_out": (s_, o_)},
                                contacts_src={"runs": group_runs(rows, "contact"), "cal_dir": cal,
                                              "full": full, "b": b, "r_guess": r_guess, "s_o": (s_, o_)})

    diag = []
    for f in frames_in:
        mo = prepared[f["id"]]["moon"]
        diag.append({"frame": f["id"], "run": f["run"], "t_s": f["t"], "exposure_s": f["exp"], "iso": f["iso"],
                     "sat_frac": prepared[f["id"]].get("sat_frac"),
                     "moon_ok": mo["ok"], "moon": [mo.get("cx"), mo.get("cy"), mo.get("r")],
                     "moon_inliers": mo.get("inliers"), "moon_rms": mo.get("rms"), "moon_attempts": mo.get("attempts"),
                     "method": sol["method"].get(f["id"]), "ecc_cc": sol.get("cc", {}).get(f["id"]),
                     "moon_track_residual_px": sol.get("moon_resid", {}).get(f["id"])})
    (out / "diagnostics.json").write_text(json.dumps(_finite(diag), indent=1), encoding="utf-8")
    per_run = {}
    for d in diag:
        pr = per_run.setdefault(d["run"], {"exposure_s": d["exposure_s"], "iso": d["iso"], "frames": 0, "methods": {}})
        pr["frames"] += 1
        pr["methods"][d["method"]] = pr["methods"].get(d["method"], 0) + 1
    report = {"status": "ok", "frames": len(frames_in), "runs": run_meta, "per_run_alignment": per_run,
              "alignment": sol["report"],
              "frame_methods": sol["method"],
              "exposure_factors": ef, "gain_fields": gain_stats,
              "linearity": {k_: {**v_, "taper": tapers.get(k_)} for k_, v_ in lin.items()}, "frame_brightness_within_runs": transparency, "dynamic_range": dyn, "dynamic_range_stops": math.log2(dyn) if dyn > 0 else 0,
              "geometry": {k: (list(v) if isinstance(v, tuple) else v) for k, v in geo.items()},
              "resolution": hs["resolution"], "outputs": outputs}
    (out / "report.json").write_text(json.dumps(_finite(report), indent=2), encoding="utf-8")
    if not hs["keep_work"]:
        shutil.rmtree(work, ignore_errors=True)
    return report


def run_hdr(session_out: Path, settings: dict, reporter=None) -> dict:
    from astrocore.events import Reporter

    rep = reporter or Reporter("eclipseproc")
    hs = settings["hdr"]
    out = session_out / HDR_DIR
    work = out / "_work"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    from .sessions import resolve_calibration
    cal_path = resolve_calibration(session_out)
    cal_dir = str(cal_path if cal_path is not None else session_out / CAL_DIR)
    cs = settings["calibrate"]
    cal = (cal_dir, cs["flat_iso_match"], float(hs["min_flat"]), cs["dark_exposure_tolerance"])
    rows = read_rows(session_out / "manifest.csv")
    summary_inv = json.loads((session_out / "summary.json").read_text()) if (session_out / "summary.json").exists() else {}
    runs_rows = group_runs(rows, "totality")
    if not runs_rows:
        rep.warning("no totality frames in the manifest")
        return {"status": "nothing", "outputs": {}}
    full = hs["resolution"] == "full"
    workers = hs["workers"] or max(1, min(2, (os.cpu_count() or 2) - 1))

    (b, frames_in, prepared, r_guess, r_known, shape_raw, tmap) = _prepare_frames(
            cal, full, rep, runs_rows, summary_inv)

    o_, pt_out, s_, shape, sol, to_out = _align_frames(b, frames_in, full, hs, prepared, rep, shape_raw)

    read_noise, run_meta, transparency = _stack_runs(cal, cal_dir, full, hs, out, prepared, pt_out, r_known, rep,
                                                     runs_rows, s_, shape, sol, tmap, to_out, work, workers)

    dyn, ef, gain_stats, geo, lin, rad, tapers, valid = _merge_runs(
            frames_in, full, hs, out, prepared, pt_out, r_guess, read_noise, rep, run_meta, runs_rows, s_, shape,
            sol, work)

    report = _render_outputs(b, cal, dyn, ef, frames_in, full, gain_stats, geo, hs, lin, o_, out, prepared,
                             r_guess, rad, rep, rows, run_meta, runs_rows, s_, shape, sol, tapers, transparency,
                             valid, work)
    return report
