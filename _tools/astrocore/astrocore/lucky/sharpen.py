"""Sharpening a stack by its measured blur.

The blur is measured across the target's limb (estimate_psf_sigma: the 10-90 % width of the mean edge
profile, as a Gaussian sigma). The filter multiplies every spatial frequency f (cycles/px) by

    T(f) = (1 + w(f) * s * (2 pi sigma f)^2) * exp(-(f * sigma / c)^2)

(sharpen_transfer, applied with radial_filter): the first factor undoes the blur, the second removes
what is finer than the blur let through. w(f) = SNR / (SNR + k) per ring of the spectrum on the disc
(signal_weight), so a noisy stack is sharpened less. Outside the limb the result is held within the
values the stack has nearby (hold_limb: no bright rim, no dark moat).
"""
from __future__ import annotations

import cv2
import numpy as np

from .imgutil import robust_bg_noise


def estimate_psf_sigma(lum, mask, where=None):
    """Gaussian PSF sigma from the mean edge profile across the planet's limb (10-90% width).
    `where`: only the edge inside this region is measured (the Moon's lit limb,
    not the edge of its dark side)."""
    m = (mask > 0).astype(np.uint8)
    if m.sum() < 50:
        return None
    din = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    dout = cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)
    sd = din - dout  # signed distance, + inside
    sel = np.abs(sd) < 12
    if where is not None:
        sel &= np.asarray(where, bool)
        if sel.sum() < 50:
            return None
    d = sd[sel]
    v = lum[sel]
    bins = np.arange(-12, 12.25, 0.5)
    idx = np.digitize(d, bins)
    prof = np.array([np.median(v[idx == k]) if np.any(idx == k) else np.nan for k in range(1, len(bins))])
    centers = 0.5 * (bins[:-1] + bins[1:])
    good = ~np.isnan(prof)
    if good.sum() < 10:
        return None
    prof, centers = prof[good], centers[good]
    lo = float(np.median(prof[centers < -6])) if np.any(centers < -6) else float(prof.min())
    hi = float(prof[centers > 0].max()) if np.any(centers > 0) else float(prof.max())
    if hi <= lo:
        return None
    p = (prof - lo) / (hi - lo)
    # first crossings scanning outward->inward
    try:
        x10 = float(np.interp(0.1, p[: np.argmax(p) + 1], centers[: np.argmax(p) + 1]))
        x90 = float(np.interp(0.9, p[: np.argmax(p) + 1], centers[: np.argmax(p) + 1]))
    except ValueError:
        return None
    w = x90 - x10
    if not np.isfinite(w) or w <= 0:
        return None
    return w / 2.563


ASSUMED_SIGMA_PX = 1.5          # a close-up's blur when there is no limb to measure it on


def sharpen_disc(img, noise, fit, strength=1.0, cut=0.5, noise_k=2.0, *, edge_lum=None, exclude=None, where=None,
                 scale=1.0, assumed_px=ASSUMED_SIGMA_PX):
    """A Sun or Moon stack sharpened by its measured blur. fit: disks.fit_limb's (with 60 deg or more
    of the limb the blur is measured across it, else `assumed_px` times `scale` is used); edge_lum:
    the luminance to measure the edge on (the Sun's with its limb darkening divided out); exclude: a
    mask left out of the disc (the Moon over the Sun); where: only the edge inside this region is
    measured (the Moon's lit limb). Returns (sharpened float32, {"psf_sigma_px", "blur", "weights"}),
    or the stack unchanged and {} when strength is 0."""
    import math
    from ..disks import circle_mask
    from .imgutil import to_lum
    rep: dict = {}
    if float(strength) <= 0:
        return img, rep
    img = np.asarray(img, np.float32)
    lum = to_lum(img)
    h, w = lum.shape
    limb = bool(fit.get("ok") and fit.get("span_deg", 0) >= 60)
    if limb:
        m = circle_mask(lum.shape, fit["cx"], fit["cy"], fit["r"])
        if exclude is not None:
            m &= ~exclude
        mask = m.astype(np.uint8)
        edge = edge_lum if edge_lum is not None else lum
        sig = estimate_psf_sigma(edge, mask) if where is None else estimate_psf_sigma(edge, mask, where)
        how = "measured at the limb"
        sd = signed_distance(mask)
        inner = (sd > max(6.0, 0.03 * fit["r"])).astype(np.uint8)
    else:
        sig, how, sd = None, "", None
        b = max(8, int(0.06 * min(h, w)))
        inner = np.zeros((h, w), np.uint8)
        inner[b:-b, b:-b] = 1
    if sig is None or not math.isfinite(sig) or sig <= 0.3:
        sig, how = assumed_px * scale, ("assumed (no limb in the frame)" if not limb else
                                        "assumed (the limb's profile could not be measured)")
    sig = float(min(sig, 6.0 * scale))
    nl = None if noise is None else to_lum(np.asarray(noise, np.float32))
    weights = signal_weight(lum, nl, inner > 0, k=float(noise_k))
    T = sharpen_transfer(sig, float(strength), float(cut), weights)
    if img.ndim == 3:
        out = np.dstack([radial_filter(img[..., c], T) for c in range(img.shape[2])])
    else:
        out = radial_filter(img, T)
    if sd is not None:
        out = hold_limb(out, img, sd, sig)
    rep.update(psf_sigma_px=round(sig, 3), blur=how, weights=[round(float(x), 3) for x in weights[::3]])
    return out.astype(np.float32), rep


def target_region(lum, rel=0.5):
    """Mask of the target (planet, Sun, Moon) at `rel` of its brightness (the limb is where the light has fallen to half),
    *without* filling holes: the sky between Saturn's rings and globe stays outside. Keeps every part
    at least 5 % the size of the largest (rings that a shadow cuts off)."""
    bg, noise = robust_bg_noise(lum)
    sm = cv2.GaussianBlur(lum, (0, 0), 1.0)
    peak = float(np.percentile(sm, 99.9))
    m = (sm > bg + max(rel * (peak - bg), 4 * noise)).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n > 2:
        areas = stats[1:, cv2.CC_STAT_AREA]
        keep = 1 + np.nonzero(areas >= 0.05 * areas.max())[0]
        m = np.isin(lab, keep).astype(np.uint8)
    return m


def signed_distance(mask):
    m = (mask > 0).astype(np.uint8)
    return (cv2.distanceTransform(m, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)).astype(np.float32)


# ---------------------------------------------------------------------------------------- sharpening
def radial_filter(x, transfer):
    """x with every spatial frequency multiplied by transfer(f), f in cycles/px (reflect-padded FFT)."""
    h, w = x.shape
    pad = int(min(64, max(8, min(h, w) // 4)))
    xp = cv2.copyMakeBorder(x.astype(np.float32), pad, pad, pad, pad, cv2.BORDER_REFLECT)
    hh, ww = xp.shape
    f = np.hypot(np.fft.fftfreq(hh)[:, None], np.fft.rfftfreq(ww)[None, :])
    out = np.fft.irfft2(np.fft.rfft2(xp) * transfer(f), s=(hh, ww))
    return out[pad:pad + h, pad:pad + w].astype(np.float32)


_F_EDGES = np.linspace(0.0, 0.5, 26)
_F_CENTERS = 0.5 * (_F_EDGES[:-1] + _F_EDGES[1:])


def _ring_power(z, win):
    f = np.hypot(np.fft.fftfreq(z.shape[0])[:, None], np.fft.fftfreq(z.shape[1])[None, :])
    ring = np.clip(np.digitize(f, _F_EDGES) - 1, 0, len(_F_CENTERS) - 1).ravel()
    p = np.abs(np.fft.fft2(z * win)) ** 2
    return np.bincount(ring, p.ravel(), minlength=len(_F_CENTERS)) / np.maximum(np.bincount(ring), 1)


def signal_weight(x, noise, inner, k=2.0):
    """How much of the boost each frequency gets: w(f) = SNR / (SNR + k) of x on the disc, per ring of
    the spectrum, never rising again once the signal has sunk into the noise. The noise spectrum comes
    from `noise` (the half-stack difference); without it, from the level x's own spectrum settles at
    beyond a third of the sampling frequency (which misses noise that stacking has already smoothed).
    Returns the weights at _F_CENTERS."""
    win = cv2.GaussianBlur(inner.astype(np.float32), (0, 0), 2.0)
    if win.sum() < 30 or k <= 0:
        return np.ones(len(_F_CENTERS))
    ps = _ring_power(x - float(np.median(x[inner])), win)
    pn = _ring_power(noise, win) if noise is not None else np.full(len(_F_CENTERS),
                                                                   float(np.median(ps[_F_CENTERS > 0.33])))
    snr = np.maximum(ps - pn, 0) / np.maximum(pn, 1e-30)
    return np.minimum.accumulate(snr / (snr + k))


def sharpen_transfer(sigma, strength, cut, weights=None):
    """T(f) of the module text; `weights` (at _F_CENTERS) scale the boost per frequency."""
    def transfer(f):
        w = np.interp(f, _F_CENTERS, weights) if weights is not None else 1.0
        return (1.0 + w * strength * (2.0 * np.pi * sigma * f) ** 2) * np.exp(-(f * sigma / cut) ** 2)
    return transfer


def hold_limb(new, old, sd, sig):
    """Outside the limb the sharpened image is held within the range the stack has within 1.5 sigma:
    the limb's step cannot overshoot into a bright rim or a dark moat. The disc itself is untouched."""
    r = max(1, int(round(1.5 * sig)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    band = np.clip(1.0 - (sd + 0.5 * sig) / sig, 0, 1)        # 1 outside the limb, 0 from half a sigma inside
    if new.ndim == 3:
        band = band[..., None]
        lo = np.dstack([cv2.erode(old[..., c], ker) for c in range(old.shape[2])])
        hi = np.dstack([cv2.dilate(old[..., c], ker) for c in range(old.shape[2])])
    else:
        lo, hi = cv2.erode(old, ker), cv2.dilate(old, ker)
    return band * np.clip(new, lo, hi) + (1 - band) * new


planet_region = target_region       # planetproc's name
