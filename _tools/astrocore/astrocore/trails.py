"""Satellite, plane and meteor trails in calibrated frames: found, reported and masked.

Stacking already rejects a trail with the leave-one-out Student-t clip (`stack.accumulate`) where
enough frames cover a pixel. This module says so, and closes what the clip leaves open: a stack
smaller than `stack.min_clip_frames` (no clipping at all), and trails of several frames over the same
sky, which pull up the mean the clip compares with.

* `detect`: straight streaks in one frame (a half-resolution luminance image, as the stacks measure
  it). The smooth sky is taken away, the frame smoothed a little and thresholded, stars (compact
  bright blobs) taken out, and a probabilistic Hough search finds the lines; collinear pieces are
  joined. Each candidate is then checked along the whole line across the frame against the sky
  beside it: a trail is brighter than its sides almost everywhere along its run (a row of stars is
  not), and that run gives its ends. The profile across it gives its width and how far its light
  reaches. Lines that pass through a protected circle (cometproc: the comet's coma, so its tail
  and its own motion are never taken for a trail) are left alone.
* `drop_fixed`: a streak at the same place in several frames is a feature of the sky (a
  diffraction spike, the edge of a nebula) or of the sensor (a bad column), not a trail.
* `mask`: a frame's trails as a mask of its sensor pixels, grown by each trail's reach; the stacks
  leave those pixels out of that frame before both passes ("healing").
* `summary`, `message`, `contact_sheet`: the report, its log line and `trails.jpg`, each trail drawn
  on its frame.

Coordinates: `detect` works in the image it is given; `to_full` turns half-resolution results
(2x2 superpixels) into full-resolution sensor pixels, as `stack.to_full_res` does for transforms.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

MODES = ("mask", "report", "off")

# detection, in the half-resolution image
SIGMA = 2.5            # threshold of the slightly smoothed image (x its noise) for line pixels
STAR_SIGMA = 5.0       # compact blobs above this are stars, taken out before the line search
MIN_LENGTH = 0.08      # shortest trail: this share of the frame's shorter side ...
MIN_LENGTH_PX = 40     # ... and at least this many pixels
MAX_TRAILS = 6         # per frame (the strongest); more lines than that is structure, not trails
CONTINUITY = 0.75      # share of a trail's run where it is brighter than the sky beside it
MIN_Z = 8.0            # its median excess against what noise gives over that run
ANGLE_TOL_DEG = 2.0    # pieces closer than this in angle ...
OFFSET_TOL_PX = 3.0    # ... and this across (plus the trail's half width) are one line
PROFILE_PX = 24        # the profile across a line reaches this far each side; the sky beside it is
SIDE_PX = 16           # ... taken from this far out
MAX_REACH_PX = 14      # a trail's light is followed out to this far from its centre
ASPECT = 10.0          # a trail is at least this many times longer than it is wide


def _noise(x: np.ndarray) -> float:
    from .stars import robust_noise
    return float(robust_noise(x))


def _mad(x: np.ndarray) -> float:
    x = x[np.isfinite(x)]
    if x.size == 0:
        return 0.0
    return float(1.4826 * np.median(np.abs(x - np.median(x))))


def _sample(img: np.ndarray, xs: np.ndarray, ys: np.ndarray, order: int = 1) -> np.ndarray:
    from scipy import ndimage
    return ndimage.map_coordinates(img, [ys.ravel(), xs.ravel()], order=order, mode="constant",
                                   cval=np.nan).reshape(xs.shape)


def _line_span(px: float, py: float, ux: float, uy: float, w: int, h: int) -> tuple[float, float] | None:
    """The stretch t of the line p + t u inside the image (pixel centres 0..w-1, 0..h-1)."""
    lo, hi = -1e9, 1e9
    for p, u, n in ((px, ux, w), (py, uy, h)):
        if abs(u) < 1e-9:
            if not (0 <= p <= n - 1):
                return None
            continue
        a, b = (0 - p) / u, (n - 1 - p) / u
        lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
    return (lo, hi) if hi > lo else None


def _join(lines: np.ndarray, tol_deg: float, tol_px: float, gap: float) -> list[dict]:
    """Hough pieces joined into lines: longest first, each later piece joining a line it lies along."""
    segs = []
    for x0, y0, x1, y1 in lines.reshape(-1, 4).astype(np.float64):
        ln = math.hypot(x1 - x0, y1 - y0)
        if ln > 0:
            segs.append((ln, x0, y0, x1, y1))
    segs.sort(reverse=True)
    out: list[dict] = []
    for ln, x0, y0, x1, y1 in segs:
        ang = math.atan2(y1 - y0, x1 - x0) % math.pi
        for g in out:
            d = abs(ang - g["ang"]) % math.pi
            if min(d, math.pi - d) > math.radians(tol_deg):
                continue
            ux, uy, cx, cy = g["ux"], g["uy"], g["cx"], g["cy"]
            off = [abs(-(x - cx) * uy + (y - cy) * ux) for x, y in ((x0, y0), (x1, y1))]
            if max(off) > tol_px:
                continue
            t = sorted(((x - cx) * ux + (y - cy) * uy) for x, y in ((x0, y0), (x1, y1)))
            if t[0] > g["t1"] + gap or t[1] < g["t0"] - gap:
                continue
            g["t0"], g["t1"] = min(g["t0"], t[0]), max(g["t1"], t[1])
            break
        else:
            ux, uy = math.cos(ang), math.sin(ang)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            out.append({"ang": ang, "ux": ux, "uy": uy, "cx": cx, "cy": cy, "t0": -ln / 2, "t1": ln / 2})
    return out


def _runs(ok: np.ndarray) -> list[tuple[int, int]]:
    """Runs of True as (start, end) index pairs, end exclusive."""
    d = np.diff(np.concatenate([[0], ok.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True))


def _profile(r: np.ndarray, v: np.ndarray, g: dict, t: np.ndarray) -> np.ndarray:
    """Values across the line (offsets -PROFILE_PX..PROFILE_PX) at each t along it; NaN off the field."""
    d = np.arange(-PROFILE_PX, PROFILE_PX + 1, 1.0)
    tt, dd = np.meshgrid(t, d, indexing="ij")
    xs = g["cx"] + tt * g["ux"] - dd * g["uy"]
    ys = g["cy"] + tt * g["uy"] + dd * g["ux"]
    prof = _sample(r, xs, ys)
    prof[~(_sample(v.astype(np.float32), xs, ys, order=0) > 0.5)] = np.nan
    return prof


def _refit(r: np.ndarray, v: np.ndarray, g: dict, t0: float, t1: float, block: int = 24) -> dict:
    """The line's position and angle refined from where the trail's centre lies across it, block by
    block along t0..t1 (the Hough angle is good to half a degree: off the trail by pixels over a frame)."""
    t = np.arange(t0, t1 + 1, 1.0)
    if t.size < 2 * block:
        return g
    prof = _profile(r, v, g, t)
    d = np.arange(-PROFILE_PX, PROFILE_PX + 1, 1.0)
    core = np.abs(d) <= 4
    tm, off, wt = [], [], []
    for a in range(0, t.size - block + 1, block):
        with np.errstate(all="ignore"), _quiet():
            acr = np.nanmedian(prof[a:a + block], axis=0)
        sky = np.nanmedian(acr[np.abs(d) >= SIDE_PX]) if np.isfinite(acr).any() else np.nan
        c = acr[core] - sky
        if not np.isfinite(c).all():
            continue
        c = np.clip(c, 0, None)
        if c.sum() <= 0:
            continue
        tm.append(float(t[a:a + block].mean()))
        off.append(float((c * d[core]).sum() / c.sum()))
        wt.append(float(c.sum()))
    if len(tm) < 3:
        return g
    tm, off, wt = np.array(tm), np.array(off), np.array(wt)
    keep = np.ones(len(tm), bool)
    for _ in range(3):
        b, a = np.polyfit(tm[keep], off[keep], 1, w=np.sqrt(wt[keep]))
        res = np.abs(off - (a + b * tm))
        new = res <= max(1.5, 2.5 * float(np.median(res[keep])))
        if new.sum() < 3 or (new == keep).all():
            break
        keep = new
    nx, ny = -g["uy"], g["ux"]
    ux, uy = g["ux"] + b * nx, g["uy"] + b * ny
    n = math.hypot(ux, uy)
    ux, uy = ux / n, uy / n
    cx, cy = g["cx"] + a * nx, g["cy"] + a * ny
    return {**g, "ux": ux, "uy": uy, "cx": cx, "cy": cy, "ang": math.atan2(uy, ux) % math.pi}


def _run(r: np.ndarray, v: np.ndarray, g: dict, noise: float, min_len: float):
    """The trail's run along the whole line across the frame: (t, profile, excess per t, start, end) or None."""
    h, w = r.shape
    span = _line_span(g["cx"], g["cy"], g["ux"], g["uy"], w, h)
    if span is None:
        return None
    t = np.arange(math.ceil(span[0]), math.floor(span[1]) + 1, 1.0)
    if t.size < min_len:
        return None
    prof = _profile(r, v, g, t)
    d = np.arange(-PROFILE_PX, PROFILE_PX + 1, 1.0)
    on, side = np.abs(d) <= 1, np.abs(d) >= SIDE_PX
    with np.errstate(all="ignore"), _quiet():
        s = np.nanmean(prof[:, on], axis=1) - np.nanmedian(prof[:, side], axis=1)
    have = np.isfinite(s)
    if have.sum() < min_len:
        return None
    sig_s = noise * math.sqrt(1 / 3 + math.pi / 2 / max(int(side.sum()), 1))
    from scipy import ndimage
    k = 31
    sm = ndimage.median_filter(np.where(have, s, 0.0), size=k, mode="nearest")
    seed = np.flatnonzero((t >= g["t0"]) & (t <= g["t1"]) & have)
    if seed.size == 0:
        return None
    level = float(np.median(s[seed]))
    if level <= 0:
        return None
    lit = (sm > max(0.35 * level, 2.5 * sig_s / math.sqrt(k))) | ~have
    best = None
    for a, b in _runs(lit):
        if b > seed[0] and a <= seed[-1] and (best is None or b - a > best[1] - best[0]):
            best = (a, b)
    if best is None:
        return None
    a, b = best
    while a < b and not have[a]:
        a += 1
    while b > a and not have[b - 1]:
        b -= 1
    if b - a < min_len:
        return None
    return t, prof, s, have, sig_s, a, b


def _check(r: np.ndarray, v: np.ndarray, g: dict, noise: float, min_len: float) -> dict | None:
    """A joined line refined and checked along its whole run across the frame; None if it isn't a trail."""
    g = _refit(r, v, g, g["t0"], g["t1"])
    got = _run(r, v, g, noise, min_len)
    if got is None:
        return None
    for _ in range(2):          # refit over the whole run, which is longer than the Hough pieces
        t, _p, _s, _h, _g, a, b = got
        g2 = _refit(r, v, {**g, "t0": float(t[a]), "t1": float(t[b - 1])}, float(t[a]), float(t[b - 1]))
        t0n = (g["cx"] + t[a] * g["ux"] - g2["cx"]) * g2["ux"] + (g["cy"] + t[a] * g["uy"] - g2["cy"]) * g2["uy"]
        t1n = (g["cx"] + t[b - 1] * g["ux"] - g2["cx"]) * g2["ux"] + (g["cy"] + t[b - 1] * g["uy"] - g2["cy"]) * g2["uy"]
        g2 = {**g2, "t0": float(t0n), "t1": float(t1n)}
        got2 = _run(r, v, g2, noise, min_len)
        if got2 is None:
            break
        g, got = g2, got2
    t, prof, s, have, sig_s, a, b = got
    run = s[a:b][have[a:b]]
    cont = float((run > 0).mean())
    lev = float(np.median(run))
    z = lev / (1.2533 * sig_s / math.sqrt(run.size))
    if cont < CONTINUITY or z < MIN_Z:
        return None
    # width and reach from the profile across the trail along its run
    d = np.arange(-PROFILE_PX, PROFILE_PX + 1, 1.0)
    side = np.abs(d) >= SIDE_PX
    with np.errstate(all="ignore"), _quiet():
        acr = np.nanmedian(prof[a:b], axis=0)
        acr = acr - np.nanmedian(acr[side])
    sig_p = 1.2533 * noise / math.sqrt(max(b - a, 1))
    reach = 1
    for j in range(1, MAX_REACH_PX + 1):
        lo, hi = acr[PROFILE_PX - j], acr[PROFILE_PX + j]
        if (np.isfinite(lo) and lo > 3 * sig_p) or (np.isfinite(hi) and hi > 3 * sig_p):
            reach = j
        else:
            break
    peak = float(acr[PROFILE_PX])
    half = float(np.sum(acr[PROFILE_PX - reach:PROFILE_PX + reach + 1] > 0.5 * peak)) if peak > 0 else 1.0
    if (t[b - 1] - t[a]) < ASPECT * max(half, 2 * reach + 1):
        return None                     # too wide for its length: a nebula's core or a bright star, not a trail
    t0, t1 = float(t[a]), float(t[b - 1])
    return {"x0": g["cx"] + t0 * g["ux"], "y0": g["cy"] + t0 * g["uy"],
            "x1": g["cx"] + t1 * g["ux"], "y1": g["cy"] + t1 * g["uy"],
            "length": t1 - t0, "angle_deg": math.degrees(g["ang"]) % 180, "fwhm": half,
            "reach": float(reach + 1), "level": lev, "snr": lev / max(noise, 1e-12), "z": z, "continuity": cont}


class _quiet:
    """numpy's 'mean of empty slice' warnings off inside the block."""

    def __enter__(self):
        import warnings
        self._w = warnings.catch_warnings()
        self._w.__enter__()
        warnings.simplefilter("ignore", RuntimeWarning)

    def __exit__(self, *a):
        return self._w.__exit__(*a)


def passes_near(tr: dict, x: float, y: float, r: float) -> bool:
    """Whether the trail's line runs within r of (x, y) along its length (or just beyond its ends)."""
    dx, dy = tr["x1"] - tr["x0"], tr["y1"] - tr["y0"]
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    t = (x - tr["x0"]) * ux + (y - tr["y0"]) * uy
    off = abs(-(x - tr["x0"]) * uy + (y - tr["y0"]) * ux)
    return off <= r and -r <= t <= ln + r


def detect(lum: np.ndarray, valid: np.ndarray | None = None, sigma: float = SIGMA, min_length: float = MIN_LENGTH,
           max_trails: int = MAX_TRAILS, protect=()) -> list[dict]:
    """Straight trails in one frame's luminance (half resolution, sky not removed).

    valid: the usable pixels (the flat's field); protect: circles (x, y, r) a trail's line must not
    run through (cometproc: the comet). min_length: the shortest trail as a share of the frame's
    shorter side (at least MIN_LENGTH_PX). Returns trails in this image's pixels, strongest first:
    x0, y0, x1, y1 (ends), length, angle_deg, fwhm and reach (across, px), level (its brightness
    above the sky), snr (level / pixel noise), z, continuity."""
    import cv2
    h, w = lum.shape
    if h < 64 or w < 64:
        return []
    x = np.asarray(lum, np.float32)
    v = np.ones((h, w), bool) if valid is None else np.asarray(valid, bool)
    v = v & np.isfinite(x)
    if v.sum() < 0.2 * h * w:
        return []
    fill = np.where(v, x, np.float32(np.median(x[v][::7])))
    f = 8
    small = cv2.resize(fill, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    bg = cv2.resize(cv2.medianBlur(small, 5), (w, h), interpolation=cv2.INTER_LINEAR)
    r = np.where(v, fill - bg, 0).astype(np.float32)
    noise = _noise(np.where(v, r, np.nan))
    if not noise > 0:
        return []
    sm = cv2.GaussianBlur(r, (0, 0), 1.0)
    ns = _mad(sm[v][::3])
    if not ns > 0:
        return []
    min_len = max(float(MIN_LENGTH_PX), float(min_length) * min(h, w))
    # stars: compact bright blobs, taken out (grown) before the line search
    hi = ((sm > STAR_SIGMA * ns) & v).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(hi, connectivity=8)
    extent = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    compact = extent < max(12.0, 0.25 * min_len)
    compact[0] = False
    stars = cv2.dilate(compact[lab].astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) > 0
    edge = cv2.erode(v.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    binary = ((sm > sigma * ns) & edge & ~stars).astype(np.uint8) * 255
    gap = max(5, int(min_len // 8))
    lines = cv2.HoughLinesP(binary, 1, np.pi / 360, threshold=int(0.4 * min_len), minLineLength=int(min_len),
                            maxLineGap=gap)
    if lines is None:
        return []
    lines = lines.reshape(-1, 4)
    if len(lines) > 400:
        ln = np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1])
        lines = lines[np.argsort(-ln)[:400]]
    found = []
    for g in _join(lines, ANGLE_TOL_DEG, OFFSET_TOL_PX + 2, 3 * gap):
        tr = _check(r, v, g, noise, min_len)
        if tr is None:
            continue
        if any(passes_near(tr, px, py, pr) for px, py, pr in protect):
            continue
        # one trail found twice (its two edges, or pieces checked out to the same run): the longer stays
        dup = next((i for i, o in enumerate(found) if _same(tr, o, 1.0) or _same(o, tr, 1.0)), None)
        if dup is None:
            found.append(tr)
        elif tr["length"] > found[dup]["length"]:
            found[dup] = tr
    found.sort(key=lambda t: -t["z"])
    return found[:max_trails]


def _same(a: dict, b: dict, scale: float = 2.0) -> bool:
    """Two trails on one line: b lying along a, or angle within ANGLE_TOL_DEG, b's middle near a's
    line and their runs overlapping."""
    tol = max(OFFSET_TOL_PX * scale, a["reach"] + b["reach"])
    if passes_near(a, b["x0"], b["y0"], tol) and passes_near(a, b["x1"], b["y1"], tol):
        return True                     # b lies along a (a short piece of the same trail)
    d = abs(a["angle_deg"] - b["angle_deg"]) % 180
    if min(d, 180 - d) > ANGLE_TOL_DEG:
        return False
    mx, my = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2
    if not passes_near(a, mx, my, tol):
        return False
    dx, dy = a["x1"] - a["x0"], a["y1"] - a["y0"]
    ln = math.hypot(dx, dy) or 1.0
    ta = sorted([0.0, ln])
    tb = sorted(((x - a["x0"]) * dx + (y - a["y0"]) * dy) / ln for x, y in ((b["x0"], b["y0"]), (b["x1"], b["y1"])))
    overlap = min(ta[1], tb[1]) - max(ta[0], tb[0])
    return overlap > 0.3 * min(ln, tb[1] - tb[0])


def to_full(trails: list[dict]) -> list[dict]:
    """Half-resolution trails (2x2 superpixels) in full-resolution sensor pixels, rounded for the reports."""
    out = []
    for t in trails:
        out.append({"x0": round(2 * t["x0"] + 0.5, 1), "y0": round(2 * t["y0"] + 0.5, 1),
                    "x1": round(2 * t["x1"] + 0.5, 1), "y1": round(2 * t["y1"] + 0.5, 1),
                    "length_px": round(2 * t["length"], 1), "angle_deg": round(t["angle_deg"], 2),
                    "fwhm_px": round(2 * t["fwhm"], 1), "reach_px": round(2 * t["reach"], 1),
                    "level": round(t["level"], 3), "snr": round(t["snr"], 2)})
    return out


def _apply(m, x: float, y: float) -> tuple[float, float]:
    m = np.asarray(m, np.float64)
    return float(m[0, 0] * x + m[0, 1] * y + m[0, 2]), float(m[1, 0] * x + m[1, 1] * y + m[1, 2])


def _as_check(t: dict, m=None) -> dict:
    x0, y0, x1, y1 = t["x0"], t["y0"], t["x1"], t["y1"]
    if m is not None:
        (x0, y0), (x1, y1) = _apply(m, x0, y0), _apply(m, x1, y1)
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "reach": t.get("reach_px", 4.0),
            "angle_deg": math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180}


def drop_fixed(frames: list[dict], m_key: str = "m", repeats: int | None = None) -> list[dict]:
    """Streaks at the same place in several frames, on the sky (through each frame's `m_key`, sensor
    to reference) or on the sensor, taken out of `frames[i]["trails"]` (in place): diffraction spikes,
    nebula edges, bad columns. repeats: how many other frames must show it (default 2, 1 below 5
    frames). Returns the dropped ones, each with its frame's path."""
    have = [f for f in frames if f.get("trails")]
    if len(have) < 2:
        return []
    need = repeats if repeats is not None else (2 if len(frames) >= 5 else 1)
    views = []
    for f in have:
        m = f.get(m_key)
        views.append([(_as_check(t), _as_check(t, m) if m is not None else None) for t in f["trails"]])
    dropped = []
    keep_by = {}
    for i, f in enumerate(have):
        keep = []
        for j, (sens, sky) in enumerate(views[i]):
            others = 0
            for k, vk in enumerate(views):
                if k == i:
                    continue
                if any(_same(sens, s2) or _same(s2, sens)
                       or (sky is not None and s2k is not None and (_same(sky, s2k) or _same(s2k, sky)))
                       for s2, s2k in vk):
                    others += 1
            if others >= need:
                dropped.append({"path": f.get("path"), **f["trails"][j], "seen_in_frames": others + 1})
            else:
                keep.append(f["trails"][j])
        keep_by[id(f)] = keep
    for f in have:
        f["trails"] = keep_by[id(f)]
    return dropped


def mask(trails: list[dict], shape: tuple[int, int], grow_px: float = 2.0) -> np.ndarray:
    """A frame's trails (full-resolution sensor pixels) as a mask of that frame's pixels: each line
    as wide as the trail's light reaches either side (plus grow_px), its ends carried as far beyond."""
    import cv2
    h, w = shape
    out = np.zeros((h, w), np.uint8)
    for t in trails:
        half = float(t.get("reach_px", 4.0)) + grow_px
        dx, dy = t["x1"] - t["x0"], t["y1"] - t["y0"]
        ln = math.hypot(dx, dy) or 1.0
        ex, ey = dx / ln * half, dy / ln * half
        p0 = (int(round((t["x0"] - ex) * 16)), int(round((t["y0"] - ey) * 16)))
        p1 = (int(round((t["x1"] + ex) * 16)), int(round((t["y1"] + ey) * 16)))
        cv2.line(out, p0, p1, 1, thickness=max(1, int(math.ceil(2 * half + 1))), lineType=cv2.LINE_8, shift=4)
    return out.astype(bool)


def summary(frames: list[dict], mode: str, masked_fraction: float | None = None, dropped: list[dict] | None = None,
            sheet: str | None = None) -> dict:
    """The report's `trails` section: per frame, its trails; counts; what was done with them."""
    with_t = [f for f in frames if f.get("trails")]
    out = {"mode": mode, "frames": len(frames), "frames_with_trails": len(with_t),
           "trails": int(sum(len(f["trails"]) for f in with_t)), "frames_discarded": 0,
           "masked_fraction": None if masked_fraction is None else round(float(masked_fraction), 6),
           "fixed_features_ignored": len(dropped or []),
           "by_frame": [{"frame": Path(f["path"]).name, "trails": f["trails"]} for f in with_t]}
    if sheet:
        out["contact_sheet"] = sheet
    return out


def message(label: str, s: dict) -> str:
    """One log line: '...: 7 of 40 frames carried trails (9), 0.31 % of pixel values masked, no frame discarded'."""
    if s["mode"] == "off":
        return f"{label}: trail search off (stack.trails)"
    if not s["frames_with_trails"]:
        extra = f" ({s['fixed_features_ignored']} fixed streaks ignored)" if s.get("fixed_features_ignored") else ""
        return f"{label}: no satellite or plane trails found in {s['frames']} frames{extra}"
    n = s["trails"]
    head = (f"{label}: {s['frames_with_trails']} of {s['frames']} frames carried satellite or plane trails"
            + (f" ({n} trails)" if n != s["frames_with_trails"] else ""))
    if s["mode"] == "mask" and s.get("masked_fraction") is not None:
        head += f"; {100 * s['masked_fraction']:.2f} % of pixel values masked before stacking"
    else:
        head += "; left to the stack's clipping (stack.trails = report)"
    return head + "; no frame discarded"


def thumb(rgb: np.ndarray, width: int = 320) -> tuple[np.ndarray, int]:
    """A small 8-bit picture of a half-resolution RGB frame for the contact sheet, and its reduction."""
    from . import frames as _frames
    f = max(1, int(math.ceil(rgb.shape[1] / width)))
    return _frames.make_thumb(_frames.block_mean(np.nan_to_num(rgb.astype(np.float32)), f)), f


def contact_sheet(items: list[dict], path: Path, cols: int = 4) -> str | None:
    """trails.jpg: each frame that carried trails, its trails drawn in red. items: {"name", "thumb",
    "f" (thumb pixels per half-resolution pixel), "trails" (full resolution)}."""
    items = [i for i in items if i.get("thumb") is not None and i.get("trails")]
    if not items:
        return None
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.load_default(size=13)
    except TypeError:
        font = ImageFont.load_default()
    tw = max(i["thumb"].shape[1] for i in items)
    th = max(i["thumb"].shape[0] for i in items)
    label_h, pad = 36, 6
    cols = min(cols, len(items))
    rows = math.ceil(len(items) / cols)
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + label_h + pad) + pad), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for k, it in enumerate(items):
        x = pad + (k % cols) * (tw + pad)
        y = pad + (k // cols) * (th + label_h + pad)
        sheet.paste(Image.fromarray(np.asarray(it["thumb"], np.uint8)).convert("RGB"), (x, y))
        f = float(it.get("f", 1))
        for t in it["trails"]:
            pts = [((t[a] - 0.5) / 2 / f + x, (t[b] - 0.5) / 2 / f + y) for a, b in (("x0", "y0"), ("x1", "y1"))]
            draw.line(pts, fill=(255, 60, 50), width=2)
        draw.text((x + 2, y + th + 2), it["name"], fill=(230, 230, 230), font=font)
        n = len(it["trails"])
        draw.text((x + 2, y + th + 18), f"{n} trail{'s' if n != 1 else ''}", fill=(255, 120, 110), font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, quality=88)
    return str(path)
