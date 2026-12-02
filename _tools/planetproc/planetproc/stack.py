"""Built-in lucky-imaging stacker, for planets.

Stage A  extract : one sequential pass over the capture; detect the planet in every frame, write a
                   fixed-size crop (native dtype, Bayer phase preserved) to a disk memmap, grade it.
Stage B  stack   : astrocore.lucky.stack, with the
                   planet's rotation limit as its time window.

Everything else the stacker has (FrameSet, Pool, prepare, the fixed pattern, the keep share, the
module's settings such as SPLIT_ALIGN) is astrocore.lucky.stack's, available here under the old
names; set those settings on astrocore.lucky.stack.
"""
from __future__ import annotations

import math
import shutil
import time
from pathlib import Path

import numpy as np

from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore.lucky import stack as _core
from astrocore.lucky.stack import (EVEN_KEEP, EVEN_SPREAD, FPN_MIN_SHARE, LOCAL_ALIGN_MIN_PX,  # noqa: F401
                                   NOISE_FLOOR, SPLIT_REF_BLUR, SPLIT_SHRINK, SPLIT_SIGMA, UNEVEN_SPREAD,
                                   FrameSet, Pool, _auto_keep, fixed_pattern, fpn_frame, grade_spread,
                                   keep_share, load_frameset, noise_floor, prepare, save_frameset)
from .detect import detect, disc_mask
from astrocore.lucky.imgutil import even, gradient_energy, robust_bg_noise, superpixel_lum, to_lum


# ============================================================================ Stage A
def _crop_index(c, size, full, even_origin):
    o = int(round(c - size / 2.0))
    if even_origin:
        o &= ~1
    idx = np.arange(o, o + size)
    return o, np.clip(idx, 0, full - 1), float(np.mean((idx < 0) | (idx >= full)))


def _quality(crop, bayer, max_value):
    """Normalised gradient energy of the planet in a crop (seeing-limited sharpness proxy)."""
    lum = superpixel_lum(crop) if bayer else to_lum(crop)
    bg, noise = robust_bg_noise(lum)
    m = disc_mask(lum, rel=0.2, dilate=1)
    if not m.any():
        return 0.0
    lvl = float(np.median(lum[m > 0])) - bg
    if lvl <= 0:
        return 0.0
    sig = 1.0 if bayer else 1.2
    return gradient_energy((lum - bg) / lvl, m, sigma=sig)


def extract(src, workdir, cfg, log=print, progress=None):
    t0 = time.time()
    n_total = src.n_frames
    bayer = src.bayer
    dcfg = cfg["detect"]
    # ---- probe: size the crop from a handful of frames
    probe_idx = list(range(min(40, n_total)))
    if src.kind in ("ser", "avi_raw", "images") and n_total > 80:
        probe_idx = sorted(set(np.linspace(0, n_total - 1, 40).astype(int)))
    dets = [detect(fr, bayer, src.max_value, dcfg["min_diameter_px"]) for _, fr in src.iter_frames(probe_idx)]
    good = [d for d in dets if d.ok]
    if len(good) < max(2, len(dets) // 5) and n_total > 80 and src.kind == "video":
        # planet may drift into view later: probe through the whole clip
        probe_idx = sorted(set(np.linspace(0, n_total - 1, 40).astype(int)))
        dets = [detect(fr, bayer, src.max_value, dcfg["min_diameter_px"]) for _, fr in src.iter_frames(probe_idx)]
        good = [d for d in dets if d.ok]
    if len(good) < max(2, len(dets) // 5):
        snr = max([d.snr for d in dets] or [0])
        return None, {"status": "no_target", "reason": f"planet not found (peak SNR {snr:.1f})"}
    ext = float(np.median([max(d.w, d.h) for d in good]))
    diam = float(np.median([d.diameter for d in good]))
    # the crop follows the planet frame by frame, so it only needs the planet plus seeing jitter
    size = even(ext * 1.5 + 40)
    size = min(size, (min(src.width, src.height) // 2) * 2)
    if size > 1200:
        return None, {"status": "failed", "reason": f"object too large for a planet ({ext:.0f}px); "
                                                    "check the capture (Moon/Sun or mis-detection)"}
    shape = (n_total, size, size) if src.channels == 1 else (n_total, size, size, 3)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    dtype = np.uint8 if src.max_value <= 255 else np.uint16
    need = int(np.prod(shape)) * np.dtype(dtype).itemsize
    free = shutil.disk_usage(workdir).free
    if need > 0.8 * free:
        return None, {"status": "failed", "reason": f"not enough temp space: need {need / 1e9:.1f} GB, "
                                                    f"{free / 1e9:.1f} GB free in {workdir} (set 'work_dir')"}
    mm_path = workdir / "crops.u8" if dtype == np.uint8 else workdir / "crops.u16"
    crops = np.memmap(mm_path, dtype=dtype, mode="w+", shape=shape)
    x0 = np.zeros(n_total, np.int32)
    y0 = np.zeros(n_total, np.int32)
    ok = np.zeros(n_total, bool)
    q = np.zeros(n_total, np.float32)
    lvl = np.zeros(n_total, np.float32)
    sat = np.zeros(n_total, np.float32)
    dia = np.zeros(n_total, np.float32)
    n_seen = 0
    prev = None
    half = even(ext * 1.5 + 24) // 2 * 2
    # the sensor's fixed pattern, from the sky around the planet (raw single-plane frames only)
    sky = FPN_SAMPLES and src.channels == 1
    every = max(1, n_total // FPN_SAMPLES) if sky else 0
    sky_sum = sky_cnt = None
    for i, fr in src.iter_frames():
        if i >= n_total:
            break
        n_seen = i + 1
        d = None
        if prev is not None:  # fast path: search a window around the last position
            rx = max(0, min(int(prev[0]) - half, fr.shape[1] - 2 * half)) & ~1
            ry = max(0, min(int(prev[1]) - half, fr.shape[0] - 2 * half)) & ~1
            sub = fr[ry:ry + 2 * half, rx:rx + 2 * half]
            dd = detect(sub, bayer, src.max_value, dcfg["min_diameter_px"])
            if dd.ok and (dd.cx - dd.w / 2 > 4 and dd.cy - dd.h / 2 > 4 and
                          dd.cx + dd.w / 2 < sub.shape[1] - 4 and dd.cy + dd.h / 2 < sub.shape[0] - 4):
                dd.cx += rx
                dd.cy += ry
                d = dd
        if d is None:
            d = detect(fr, bayer, src.max_value, dcfg["min_diameter_px"])
        if not d.ok:
            prev = None
            continue
        prev = (d.cx, d.cy)
        ox, cols, outx = _crop_index(d.cx, size, fr.shape[1], bayer is not None)
        oy, rows, outy = _crop_index(d.cy, size, fr.shape[0], bayer is not None)
        crop = fr[np.ix_(rows, cols)]
        crops[i] = crop
        if sky and i % every == 0 and fr.ndim == 2:
            if sky_sum is None:
                sky_sum = np.zeros(fr.shape, np.float64)
                sky_cnt = np.zeros(fr.shape, np.float32)
            w = np.ones(fr.shape, np.float32)
            w[max(oy, 0):oy + size, max(ox, 0):ox + size] = 0.0     # the planet and its margin
            sky_sum += fr * w
            sky_cnt += w
        x0[i], y0[i] = ox, oy
        ok[i] = (outx + outy) < 0.15
        q[i] = _quality(crop, bayer, src.max_value)
        lvl[i] = d.level
        sat[i] = d.saturated
        dia[i] = d.diameter
        if progress and i % 50 == 0:
            progress(i, n_total)
    if n_seen < n_total:  # container overstated the frame count
        n_total = n_seen
        ok, q, lvl, sat, x0, y0 = ok[:n_total], q[:n_total], lvl[:n_total], sat[:n_total], x0[:n_total], y0[:n_total]
        dia = dia[:n_total]
        crops = crops[:n_total]
    crops.flush()
    times = None
    try:
        times = src.timestamps()
        if times is not None:
            times = np.asarray(times[:n_total], dtype=np.float64)
    except Exception:
        times = None
    fpn, fpn_info = (fixed_pattern(sky_sum, sky_cnt, bayer) if sky_sum is not None else (None, None))
    fs = FrameSet(path=str(getattr(src, "path", "")), n=n_total, size=size, bayer=bayer,
                  channels=src.channels, max_value=src.max_value, crops=crops, x0=x0, y0=y0, ok=ok,
                  quality=q, level=lvl, saturated=sat, diam_frames=dia, diameter=diam, extent=ext, times=times,
                  frame_shape=(src.height, src.width), fpn=fpn)
    fs.info = {"extract_s": round(time.time() - t0, 1), "frames_detected": int(ok.sum()),
               "crop_size": size, "planet_diameter_px": round(diam, 1), "planet_extent_px": round(ext, 1),
               "median_saturated_fraction": round(float(np.median(sat[ok])) if ok.any() else 0.0, 4)}
    if fpn_info:
        fs.info["fixed_pattern"] = fpn_info
    return fs, {"status": "ok"}


FPN_SAMPLES = 400          # frames (spread through the capture) the fixed pattern is measured from; 0 = off


def _rotation_window(fs, idx, cfg, planet_prof, log):
    """Restrict frames to the time window over which planet rotation smears < limit."""
    if fs.times is None or len(idx) < 2:
        return idx, None
    period_h = planet_prof.get("rotation_period_h") or 0
    if period_h <= 0:
        return idx, None
    omega = 2 * math.pi / (period_h * 3600.0)
    radius = fs.diameter / 2.0
    tmax = cfg["stack"]["max_rotation_smear_px"] / (omega * max(radius, 1.0))
    t = fs.times[idx]
    span = float(t.max() - t.min())
    info = {"capture_span_s": round(span, 1), "max_window_s": round(tmax, 1)}
    if span <= tmax:
        return idx, info
    # slide a window, maximise summed quality of frames above the median
    qq = fs.quality[idx]
    good = np.where(qq >= np.median(qq), qq, 0)
    order = np.argsort(t)
    ts, gs = t[order], good[order]
    best, best_lo = -1.0, 0
    hi = 0
    csum = np.concatenate([[0], np.cumsum(gs)])
    for lo in range(len(ts)):
        while hi < len(ts) and ts[hi] - ts[lo] <= tmax:
            hi += 1
        s = csum[hi] - csum[lo]
        if s > best:
            best, best_lo = s, lo
    lo = best_lo
    hi = np.searchsorted(ts, ts[lo] + tmax, side="right")
    sel = np.asarray(idx)[order[lo:hi]]
    info["window_used_s"] = round(float(ts[hi - 1] - ts[lo]), 1)
    info["frames_in_window"] = int(len(sel))
    log(f"    rotation limit: using {len(sel)} frames in a {info['window_used_s']}s window "
        f"(capture spans {span:.0f}s, limit {tmax:.0f}s)")
    return np.sort(sel), info


# ============================================================================ Stage B
def stack(fs, cfg, planet_prof, log=print, progress=None):
    """astrocore.lucky.stack.stack with the planet's rotation limit."""
    def window(fs_, idx, log_):
        return _rotation_window(fs_, idx, cfg, planet_prof, log_)
    return _core.stack(fs, cfg["stack"], window, log, progress)
