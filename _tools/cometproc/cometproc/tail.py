"""Tail tools (finish stage): a picture made for the faint tail, the same turned so the tail points
away from the Sun to the right, and a comet-aligned time series that shows the tail change.

* tail.jpg: the comet without stars, smoothed more the further from the coma (the tail is faint and
  smooth; the coma is bright and detailed), then a logarithmic stretch that keeps the coma's inner
  structure while lifting the tail far above the noise. Colour comes from the same smoothed image.
* tail_sun_right.jpg: tail.jpg rotated about the comet so the direction away from the Sun points
  right (needs the orientation: plate solve or the comet's motion, and Horizons).
* tail_series.gif/.mp4 and tail_changes.gif: comet-aligned stacks over stack.tail_series_min windows,
  all with one stretch; "changes" shows each window minus the night's median: moving ion-tail
  knots and kinks (they travel tens of km/s away from the comet) stand out as light/dark pairs.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy import ndimage

SIGMAS = (0.0, 1.0, 2.0, 4.0, 8.0, 16.0)


def _masked_blur(x: np.ndarray, m: np.ndarray, s: float) -> np.ndarray:
    if s <= 0:
        return np.where(m, x, 0.0)
    num = ndimage.gaussian_filter(np.where(m, x, 0.0), s)
    den = ndimage.gaussian_filter(m.astype(np.float32), s)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 1e-3, num / den, 0.0)


def adaptive_smooth(img: np.ndarray, valid: np.ndarray, x: float, y: float, r0: float, r1: float,
                    smax: float = 16.0) -> np.ndarray:
    """Gaussian smoothing whose width grows with the distance from (x, y): none inside r0, smax at r1
    and beyond (2-D or colour image)."""
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - x, yy - y)
    s_px = np.clip((r - r0) / max(r1 - r0, 1.0), 0, 1) * smax
    levels = [s for s in SIGMAS if s <= smax + 1e-9]
    chans = img[..., None] if img.ndim == 2 else img
    out = np.zeros_like(chans, dtype=np.float32)
    for c in range(chans.shape[2]):
        blurred = [_masked_blur(chans[..., c].astype(np.float32), valid, s) for s in levels]
        idx = np.interp(s_px, levels, np.arange(len(levels)))
        lo = np.floor(idx).astype(int)
        hi = np.minimum(lo + 1, len(levels) - 1)
        f = (idx - lo).astype(np.float32)
        stack = np.stack(blurred)
        out[..., c] = np.take_along_axis(stack, lo[None], 0)[0] * (1 - f) + np.take_along_axis(stack, hi[None], 0)[0] * f
    return out[..., 0] if img.ndim == 2 else out


def tail_params(rgb: np.ndarray, valid: np.ndarray, x: float, y: float, r_coma: float, noise: float,
                ts: dict) -> dict:
    """Stretch for the tail look, from one image (reused for a series so all frames match)."""
    h, w = rgb.shape[:2]
    r0 = max(4.0, float(ts["sharp_radius"]) * r_coma)
    r1 = max(r0 + 10.0, 0.5 * math.hypot(h, w))
    sm = adaptive_smooth(rgb.mean(axis=2), valid, x, y, r0, r1, float(ts["max_smooth_px"]))
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - x, yy - y)
    rv = float(r[valid].max()) if valid.any() else 1.0
    far = valid & (r > max(2 * r0, 0.75 * rv))                   # the outermost ring: as far from the coma as it gets
    if far.sum() < 100:
        far = valid & (r > 2 * r0)
    if far.sum() < 100:
        far = valid
    sky = float(np.median(sm[far]))
    # noise of the smoothed image there, from its fine-scale wiggles (the coma's slope doesn't count)
    hp = sm - ndimage.uniform_filter(sm, 15)
    sig = max(1.4826 * float(np.median(np.abs(hp[far] - np.median(hp[far])))), 1e-6,
              noise / (2 * math.sqrt(math.pi) * max(float(ts["max_smooth_px"]), 1.0)))
    top = float(np.percentile(sm[valid], 99.95)) - sky
    # black point a little above the sky, so the smoothed noise stays dark instead of mottled
    return {"r0": r0, "r1": r1, "sky": sky + 1.5 * sig, "c": float(ts["noise_steps"]) * sig,
            "top": max(top, 10 * sig), "smax": float(ts["max_smooth_px"])}


def tail_look(rgb: np.ndarray, valid: np.ndarray, x: float, y: float, p: dict, saturation: float = 1.2) -> np.ndarray:
    """0..1 RGB: radius-adaptive smoothing, then log stretch L' = log(1 + L/c) / log(1 + top/c)."""
    sm = adaptive_smooth(rgb, valid, x, y, p["r0"], p["r1"], p["smax"])
    L = sm.mean(axis=2) - p["sky"]
    y01 = np.log1p(np.clip(L, 0, None) / p["c"]) / math.log1p(p["top"] / p["c"])
    y01 = np.clip(y01, 0, 1)
    # colour: the smoothed image's own colour, a little more saturated; none where it's only noise
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = np.where(L[..., None] > 0, (sm - p["sky"]) / np.maximum(L[..., None], 1e-9), 1.0)
    ratio = np.clip(ratio, 0, 3)
    conf = np.clip(L / (4 * p["c"]), 0, 1)[..., None]
    ratio = 1 + (ratio - 1) * saturation * conf
    out = np.clip(y01[..., None] * ratio, 0, 1)
    out[~valid] = 0
    return out.astype(np.float32)


def sun_right(img01: np.ndarray, x: float, y: float, antisolar_deg: float) -> np.ndarray:
    """Rotate about the comet so the anti-solar direction (degrees counter-clockwise from +x on the
    picture) points right; the canvas grows to keep everything."""
    import cv2
    h, w = img01.shape[:2]
    D = int(math.ceil(math.hypot(h, w)))
    canvas = np.zeros((D, D, 3), np.float32)
    ox, oy = D // 2 - int(round(x)), D // 2 - int(round(y))
    y0, x0 = max(0, oy), max(0, ox)
    canvas[y0:y0 + h - max(0, -oy), x0:x0 + w - max(0, -ox)] = img01[max(0, -oy):h, max(0, -ox):w][:D - y0, :D - x0]
    m = cv2.getRotationMatrix2D((D / 2.0, D / 2.0), -antisolar_deg, 1.0)   # OpenCV: positive = counter-clockwise
    rot = cv2.warpAffine(canvas, m, (D, D), flags=cv2.INTER_LINEAR, borderValue=0)
    filled = rot.max(axis=2) > 0
    ys, xs = np.nonzero(filled)
    if not len(xs):
        return rot
    return rot[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def series(tdir: Path, crop: tuple[slice, slice], colour: dict, gains: np.ndarray, xy: tuple[float, float],
           r_coma: float, noise: float, ts: dict, fs: dict, out_dir: Path, label_time, rep) -> list[str]:
    """tail_series.gif/.mp4 and tail_changes.gif from the comet-aligned time-window stacks."""
    import json
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    from astrocore import finish as _dfin
    from astrocore.render import load_npz
    info = json.loads((tdir / "frames.json").read_text(encoding="utf-8"))
    data = load_npz(tdir / "frames.npz")
    s = info["scale"]
    ry, rx = crop
    sl = (slice(int((ry.start or 0) * s), int(ry.stop * s) if ry.stop else None),
          slice(int((rx.start or 0) * s), int(rx.stop * s) if rx.stop else None))
    imgs, wts = [], []
    for fi in info["frames"]:
        b = fi["bin"]
        imgs.append(data[f"f{b:03d}"].astype(np.float32)[sl])
        wts.append(data[f"w{b:03d}"].astype(np.float32)[sl])
    if len(imgs) < 2:
        return []
    common = np.min(np.stack(wts), axis=0) > 0.3
    if common.mean() < 0.2:
        common = np.ones_like(common)
    x, y = xy[0] * s, xy[1] * s
    proc = []
    for img, wt in zip(imgs, wts, strict=True):
        z = img.copy()
        hole = wt <= 0
        if hole.any() and (~hole).any():                 # stars left out of every frame of the window
            idx = ndimage.distance_transform_edt(hole, return_distances=False, return_indices=True)
            z = z[idx[0], idx[1]]
        for c in range(3):
            z[..., c] -= float(np.median(z[..., c][common]))
        if colour.get("matrix") is not None:
            z = _dfin.apply_matrix(z, colour["daylight_wb"], colour["matrix"])
        proc.append(z * gains)
    med = np.median(np.stack(proc), axis=0)
    # windows are shorter than the night: noisier than the full stack
    p = tail_params(med, common, x, y, r_coma * s, noise, ts)
    try:
        font = ImageFont.load_default(size=max(12, proc[0].shape[1] // 50))
    except TypeError:
        font = ImageFont.load_default()

    def labelled(a01, text):
        im = Image.fromarray((np.clip(a01, 0, 1) * 255 + 0.5).astype(np.uint8))
        ImageDraw.Draw(im).text((10, 10), text, fill=(255, 255, 255), font=font)
        return im
    looks = [labelled(tail_look(z, common, x, y, p, fs["saturation"]), label_time(fi["time_min"]))
             for z, fi in zip(proc, info["frames"], strict=True)]
    # changes: each window minus the median, in noise units of the median-window difference
    med_s = adaptive_smooth(med.mean(axis=2), common, x, y, p["r0"], p["r1"], p["smax"])
    diffs = [ndimage.gaussian_filter(adaptive_smooth(z.mean(axis=2), common, x, y, p["r0"], p["r1"], p["smax"])
                                     - med_s, 1.5) for z in proc]
    # in units of the typical change at each place (the noise is much higher in the bright coma)
    loc = 1.4826 * np.median(np.abs(np.stack(diffs)), axis=0)
    loc = ndimage.gaussian_filter(np.where(common, loc, float(np.median(loc[common]))), 3) + 1e-9
    k = float(ts["change_sigma"]) * loc
    ch = []
    for d, fi in zip(diffs, info["frames"], strict=True):
        g = np.clip(0.5 + 0.5 * d / k, 0, 1)
        g[~common] = 0.5
        ch.append(labelled(np.repeat(g[..., None], 3, axis=2), label_time(fi["time_min"]) + "  minus the median"))
    out = []
    dur = int(1000 / max(float(fs["animation_fps"]), 0.5))
    looks[0].save(out_dir / "tail_series.gif", save_all=True, append_images=looks[1:], duration=dur, loop=0)
    out.append(str(out_dir / "tail_series.gif"))
    ch[0].save(out_dir / "tail_changes.gif", save_all=True, append_images=ch[1:], duration=dur, loop=0)
    out.append(str(out_dir / "tail_changes.gif"))
    w, h = looks[0].size
    vw, vh = w // 2 * 2, h // 2 * 2
    vid = cv2.VideoWriter(str(out_dir / "tail_series.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                          float(fs["animation_fps"]), (vw, vh))
    if vid.isOpened():
        for im in looks:
            vid.write(cv2.cvtColor(np.asarray(im)[:vh, :vw], cv2.COLOR_RGB2BGR))
        vid.release()
        out.append(str(out_dir / "tail_series.mp4"))
    rep.info(f"tail series: {len(looks)} windows of {info['window_min']:g} min")
    return out
