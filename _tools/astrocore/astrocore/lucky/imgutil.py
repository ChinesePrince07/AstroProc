"""Small image helpers of the lucky-imaging tools (numpy + OpenCV only)."""
from __future__ import annotations

import cv2
import numpy as np

# OpenCV's Bayer constant names are offset by one pixel from the sensor convention.
_CV_BAYER = {"RGGB": cv2.COLOR_BayerBG2BGR, "BGGR": cv2.COLOR_BayerRG2BGR,
             "GRBG": cv2.COLOR_BayerGB2BGR, "GBRG": cv2.COLOR_BayerGR2BGR}
_CV_BAYER_EA = {"RGGB": cv2.COLOR_BayerBG2BGR_EA, "BGGR": cv2.COLOR_BayerRG2BGR_EA,
                "GRBG": cv2.COLOR_BayerGB2BGR_EA, "GBRG": cv2.COLOR_BayerGR2BGR_EA}
# channel index (B=0,G=1,R=2) at CFA positions (0,0),(0,1),(1,0),(1,1)
CFA_CHANNELS = {"RGGB": (2, 1, 1, 0), "BGGR": (0, 1, 1, 2), "GRBG": (1, 2, 0, 1), "GBRG": (1, 0, 2, 1)}


def debayer(raw, pattern, edge_aware=True):
    table = _CV_BAYER_EA if edge_aware else _CV_BAYER
    if raw.dtype not in (np.uint8, np.uint16):
        raw = np.clip(raw, 0, 65535).astype(np.uint16)
    return cv2.cvtColor(raw, table[pattern])


def superpixel_lum(raw):
    """2x2-binned luminance of a CFA mosaic (half resolution, no interpolation artefacts)."""
    h, w = raw.shape[0] & ~1, raw.shape[1] & ~1
    r = raw[:h, :w].astype(np.float32)
    return 0.25 * (r[0::2, 0::2] + r[0::2, 1::2] + r[1::2, 0::2] + r[1::2, 1::2])


def to_lum(img):
    if img.ndim == 2:
        return img.astype(np.float32, copy=False)
    return (0.114 * img[..., 0] + 0.587 * img[..., 1] + 0.299 * img[..., 2]).astype(np.float32)


def robust_bg_noise(a):
    """Median and MAD-sigma of an array (subsampled for speed)."""
    v = a.ravel()
    if v.size > 200000:
        v = v[:: v.size // 200000]
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med))) * 1.4826
    return med, max(mad, 1e-6)


def gradient_energy(lum, mask=None, sigma=1.0):
    g = cv2.GaussianBlur(lum, (0, 0), sigma) if sigma > 0 else lum
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    e = gx * gx + gy * gy
    if mask is not None:
        m = mask > 0
        return float(e[m].mean()) if m.any() else 0.0
    return float(e.mean())


def to_uint16(img):
    return np.clip(img * 65535.0 + 0.5, 0, 65535).astype(np.uint16)


def to_uint8(img):
    return np.clip(img * 255.0 + 0.5, 0, 255).astype(np.uint8)


def even(n):
    n = int(round(n))
    return n + (n & 1)


def disc_mask(lum, rel=0.15, dilate=2):
    """Binary mask of the target (the largest bright region, holes filled) in an already-cropped/aligned
    luminance image."""
    bg, noise = robust_bg_noise(lum)
    sm = cv2.GaussianBlur(lum, (0, 0), 1.0)
    peak = float(np.percentile(sm, 99.9))
    thr = bg + max(rel * (peak - bg), 4 * noise)
    m = (sm > thr).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n > 1:
        k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        m = (lab == k).astype(np.uint8)
        # fill holes (e.g. Cassini division gaps, dark polar regions)
        ff = m.copy()
        hh, ww = m.shape
        fm = np.zeros((hh + 2, ww + 2), np.uint8)
        cv2.floodFill(ff, fm, (0, 0), 1)
        m = m | (1 - ff)
    if dilate:
        m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate + 1, 2 * dilate + 1)))
    return m


def fix_hot_pixels(raw, hot, bayer):
    """Replace flagged pixels with the median of their same-colour neighbours (in place on a copy)."""
    if hot is None or not hot.any():
        return raw
    out = raw.copy()
    step = 2 if bayer else 1
    ys, xs = np.nonzero(hot)
    h, w = raw.shape[:2]
    vals = []
    for dy in (-step, 0, step):
        for dx in (-step, 0, step):
            if dx == 0 and dy == 0:
                continue
            yy = np.clip(ys + dy, 0, h - 1)
            xx = np.clip(xs + dx, 0, w - 1)
            vals.append(raw[yy, xx].astype(np.float32))
    out[ys, xs] = np.median(np.stack(vals, 0), axis=0).astype(raw.dtype)
    return out


def frame_kind(lum):
    """"disc" when the whole target is in the frame (a planet, or the Sun or Moon whole), else
    "surface": a close-up, all surface or an arc of the limb, which the stacker registers on its
    texture (stack.FrameSet.surface). Told by the frame's border: around a whole disc it is sky
    nearly all the way round (FRAME_SKY_BORDER of it darker than a tenth of the way from the darkest
    to the brightest); a close-up's border is lit along part of it at least, even past a
    terminator's shadow or an arc of the limb, and a vignette or limb darkening only dims it."""
    lum = cv2.GaussianBlur(np.asarray(lum, np.float32), (0, 0), 1.5)
    lo, hi = np.percentile(lum, [0.5, 99.5])
    if hi <= lo:
        return "disc"
    h, w = lum.shape
    e = max(2, int(0.02 * min(h, w)))
    border = np.concatenate([lum[:e].ravel(), lum[-e:].ravel(), lum[:, :e].ravel(), lum[:, -e:].ravel()])
    sky = float(np.mean(border < lo + 0.1 * (hi - lo)))
    return "disc" if sky >= FRAME_SKY_BORDER else "surface"


FRAME_SKY_BORDER = 0.95
