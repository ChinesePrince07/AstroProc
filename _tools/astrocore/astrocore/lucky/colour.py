"""Colour of a stacked colour picture: channels aligned, balanced, colour noise smoothed, saturation
raised (lunarproc's "mineral Moon"; any tool's colour finish can use it).

The Moon's colours are real but faint: titanium-rich maria lean blue, iron-rich and older ground
leans orange-brown, a few percent either way. Raising the saturation shows them, and raises the
colour noise and any colour fringe as much, so the steps go in this order:

  align_channels  red and blue shifted onto green (sub-pixel; the atmosphere's dispersion and a
                  refractor's colour error leave them apart, which saturation turns into coloured
                  rims), measured as planetproc measures them (align.rgb_shift)
  white_balance   each channel scaled so the target's median colour is grey
  chroma_ratios   the picture as luminance times colour ratios (each channel over the luminance)
  smooth_chroma   the colour ratios smoothed (a Gaussian, wider than the detail): colour noise goes,
                  the luminance keeps all its detail
  saturate        the ratios' departure from grey multiplied by a strength
  mineral         all of the above in turn

Pictures are BGR float32 (linear, sky at zero); a mono picture is returned as it is.
Needs numpy and OpenCV.
"""
from __future__ import annotations

import cv2
import numpy as np

from .imgutil import to_lum


def _shift(img, dx, dy):
    M = np.array([[1.0, 0, -dx], [0, 1.0, -dy]])
    return cv2.warpAffine(img.astype(np.float32), M, (img.shape[1], img.shape[0]), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def align_channels(bgr, mask=None) -> tuple[np.ndarray, dict]:
    """Red and blue shifted onto green. `mask`: the target (default: above a third of the way from
    the sky to the brightest). Returns (BGR, {"B": [dx, dy, how], "R": [...]}); a channel whose shift
    can't be measured stays where it is."""
    from .align import rgb_shift
    a = np.asarray(bgr, np.float32)
    if a.ndim != 3:
        return a, {}
    g = a[..., 1]
    if mask is None:
        lo, hi = np.percentile(g, (1.0, 99.5))
        mask = g > lo + 0.33 * (hi - lo)
    out = a.copy()
    rep = {}
    for ch, name in ((0, "B"), (2, "R")):
        dx, dy, how = rgb_shift(g, a[..., ch], mask)
        if dx is None:
            rep[name] = [None, None, how]
            continue
        out[..., ch] = _shift(a[..., ch], dx, dy)
        rep[name] = [round(float(dx), 3), round(float(dy), 3), how]
    return out, rep


def white_balance(bgr, mask=None) -> tuple[np.ndarray, list]:
    """Each channel scaled so its median on the target (mask) equals green's. Returns (BGR, gains B, G, R)."""
    a = np.asarray(bgr, np.float32)
    if a.ndim != 3:
        return a, [1.0]
    m = mask if mask is not None and np.any(mask) else np.ones(a.shape[:2], bool)
    med = [max(float(np.median(a[..., c][m])), 1e-9) for c in range(3)]
    gains = [med[1] / med[c] for c in range(3)]
    return (a * np.array(gains, np.float32)).astype(np.float32), [round(g, 4) for g in gains]


def chroma_ratios(bgr, floor: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(luminance, ratios): ratios = each channel over the luminance (grey: 1, 1, 1). Below `floor`
    (default 0.5 % of the bright end) the ratios fade to grey: the sky and the night side carry no colour."""
    a = np.asarray(bgr, np.float32)
    L = to_lum(a)
    if floor is None:
        floor = 0.005 * float(np.percentile(L, 99.9))
    floor = max(float(floor), 1e-9)
    ratios = a / np.maximum(L, floor)[..., None]
    w = np.clip(L / (4 * floor), 0, 1)[..., None]
    ratios = w * ratios + (1 - w) * 1.0
    return L, ratios.astype(np.float32)


def smooth_chroma(ratios, sigma_px: float, weight=None) -> np.ndarray:
    """The colour ratios smoothed by a Gaussian of sigma_px, weighted by `weight` (the luminance:
    bright, well-measured pixels count more) so the colour doesn't bleed from the sky over the limb."""
    if sigma_px <= 0:
        return ratios
    r = np.asarray(ratios, np.float32)
    if weight is None:
        return np.dstack([cv2.GaussianBlur(r[..., c], (0, 0), sigma_px) for c in range(r.shape[2])])
    wt = np.asarray(weight, np.float32)
    den = cv2.GaussianBlur(wt, (0, 0), sigma_px) + 1e-9
    return np.dstack([cv2.GaussianBlur(r[..., c] * wt, (0, 0), sigma_px) / den for c in range(r.shape[2])])


def saturate(ratios, strength: float) -> np.ndarray:
    """The ratios' departure from grey times strength (1: as they are, 0: grey), kept positive."""
    r = np.asarray(ratios, np.float32)
    return np.clip(1.0 + float(strength) * (r - 1.0), 0.0, None).astype(np.float32)


def colour_noise(ratios, mask) -> float:
    """The colour noise: the robust spread of the ratios' pixel-to-pixel differences on the target."""
    r = np.asarray(ratios, np.float32)
    m = np.asarray(mask, bool)
    d = np.diff(r, axis=1)[m[:, 1:] & m[:, :-1]]
    if d.size < 10:
        return 0.0
    return float(1.4826 * np.median(np.abs(d - np.median(d, axis=0)))) / np.sqrt(2)


def mineral(bgr, strength: float = 3.0, smooth_px: float | None = None, mask=None, align: bool = True,
            balance: bool = True) -> tuple[np.ndarray, dict]:
    """The "mineral Moon" colour (or any faint colour shown): channels aligned, balanced on the
    target, colour noise smoothed (smooth_px; by default 0.8 px per unit of strength, 1.5 to 8 px), saturation raised by `strength`.
    Returns (BGR, report). The brightness (luminance) is unchanged."""
    a = np.asarray(bgr, np.float32)
    rep: dict = {"strength": float(strength)}
    if a.ndim != 3:
        return a, dict(rep, skipped="a mono picture has no colour")
    if mask is None:
        g = to_lum(a)
        lo, hi = np.percentile(g, (1.0, 99.5))
        mask = g > lo + 0.2 * (hi - lo)
    if align:
        a, rep["aligned"] = align_channels(a, mask)
    if balance:
        a, rep["gains_bgr"] = white_balance(a, mask)
    L, r = chroma_ratios(a)
    n0 = colour_noise(r, mask)
    if smooth_px is None:
        # a Gaussian of sigma s cuts white noise by about 2 s sqrt(pi): wide enough that the raised colour
        # is no noisier than before, and that a rim the channels place a fraction of a pixel apart doesn't
        # turn into a coloured ring
        smooth_px = float(np.clip(0.8 * max(1.0, float(strength)), 1.5, 8.0))
    r = smooth_chroma(r, smooth_px, weight=np.where(mask, L, 0.05 * L))
    r = saturate(r, strength)
    rep.update(smooth_px=round(float(smooth_px), 2), colour_noise_before=round(n0, 5),
               colour_noise_after=round(colour_noise(r, mask), 5))
    return (r * L[..., None]).astype(np.float32), rep
