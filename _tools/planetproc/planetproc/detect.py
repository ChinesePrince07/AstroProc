"""Planet detection on a single frame: centroid, extent, signal-to-noise, saturation."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from . import _lucky  # noqa: F401 - astrocore found and new enough, or a clear error
from astrocore.lucky.imgutil import disc_mask, robust_bg_noise, superpixel_lum, to_lum  # noqa: F401  (disc_mask: astrocore)


@dataclass
class Detection:
    ok: bool
    cx: float = 0.0          # centroid, full-resolution pixel coords
    cy: float = 0.0
    w: float = 0.0           # bounding-box size of the planet (incl. rings), px
    h: float = 0.0
    diameter: float = 0.0    # equivalent-area diameter, px
    snr: float = 0.0
    level: float = 0.0       # median brightness of the planet, raw units above background
    background: float = 0.0
    saturated: float = 0.0   # fraction of planet pixels at full scale


def frame_lum(frame, bayer):
    """Fast luminance at reduced resolution. Returns (lum, scale) where scale = full px per lum px."""
    if bayer:
        lum, s = superpixel_lum(frame), 2
    else:
        lum, s = (cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame), 1
    big = max(lum.shape)
    if big > 1400:
        f = int(np.ceil(big / 1000))
        lum = cv2.resize(lum, (lum.shape[1] // f, lum.shape[0] // f), interpolation=cv2.INTER_AREA)
        s *= f
    return lum.astype(np.float32, copy=False), s


def detect(frame, bayer=None, max_value=65535, min_diameter=12, rel_threshold=0.2):
    lum, s = frame_lum(frame, bayer)
    bg, _ = robust_bg_noise(lum)
    # high-pass noise estimate (immune to sky gradients / twilight / glow)
    _, noise = robust_bg_noise(lum - cv2.GaussianBlur(lum, (0, 0), 2.0))
    noise *= 1.25
    # remove a smooth sky background (twilight, moonlight, light-pollution gradients)
    f = 8
    small = cv2.resize(lum, (max(4, lum.shape[1] // f), max(4, lum.shape[0] // f)), interpolation=cv2.INTER_AREA)
    sm_med = float(np.median(small))
    small = np.minimum(small, sm_med + 3 * noise)  # keep the planet out of the background model
    small = cv2.GaussianBlur(small, (0, 0), max(1.0, min(small.shape) / 10.0))
    bgmap = cv2.resize(small, (lum.shape[1], lum.shape[0]), interpolation=cv2.INTER_LINEAR)
    flat = lum - bgmap
    sm = cv2.GaussianBlur(flat, (0, 0), 1.5)
    peak = float(sm.max())
    snr = peak / noise
    if snr < 5:
        return Detection(False, snr=snr, background=bg)
    lum = flat + bg
    sm = sm + bg
    # brightest *extended* point (heavier blur so hot pixels / cosmic hits cannot win)
    py, px = np.unravel_index(int(np.argmax(cv2.GaussianBlur(flat, (0, 0), 3.0))), sm.shape)
    # Take the component that contains the brightest point. If at a low threshold it is a broad
    # plateau (eyepiece field stop, glow, cloud) far larger than the bright core, raise the threshold.
    lab = stats = None
    best = 0
    for rel in (rel_threshold, 0.35, 0.5):
        thr = bg + max(rel * peak, 4 * noise)
        mask = (sm > thr).astype(np.uint8)
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best = int(lab[py, px])
        if best == 0:
            continue
        x, y, w, h, area = stats[best]
        core = int(((sm[y:y + h, x:x + w] > bg + 0.6 * peak) & (lab[y:y + h, x:x + w] == best)).sum())
        if area <= 8 * max(core, 1):
            break
    if best == 0:
        return Detection(False, snr=snr, background=bg)
    x, y, w, h, area = stats[best]
    comp = lab[y:y + h, x:x + w] == best
    patch = np.clip(lum[y:y + h, x:x + w] - bg, 0, None) * comp
    tot = patch.sum()
    if tot <= 0:
        return Detection(False, snr=snr, background=bg)
    yy, xx = np.mgrid[0:h, 0:w]
    cx = (float((patch * xx).sum() / tot) + x + 0.5) * s - 0.5
    cy = (float((patch * yy).sum() / tot) + y + 0.5) * s - 0.5
    diam = 2.0 * np.sqrt(area / np.pi) * s
    if diam < min_diameter:
        return Detection(False, snr=snr, background=bg, diameter=diam)
    vals = lum[y:y + h, x:x + w][comp]
    sat_level = 0.985 * max_value
    sat = float((vals >= sat_level).mean()) if bayer is None else _cfa_saturation(frame, x, y, w, h, s, sat_level)
    return Detection(True, cx, cy, w * s, h * s, diam, snr, float(np.median(vals) - bg), bg, sat)


def _cfa_saturation(frame, x, y, w, h, s, sat_level):
    sub = frame[y * s:(y + h) * s, x * s:(x + w) * s]
    if sub.size == 0:
        return 0.0
    return float((sub >= sat_level).mean())
