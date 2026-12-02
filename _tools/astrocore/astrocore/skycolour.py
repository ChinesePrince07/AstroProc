"""Large-scale colour in the sky: keep what is real, fade what is not.

A stacked night has colour variations a few hundred pixels across in its sky (that night's
light-pollution gradient, the flats, colour noise at large scales). Most of it changes from
night to night, so it isn't the sky; real nebulosity is the same every night. Two ways to tell
them apart:

  agreement (several stacks): while integrating, each stack's large-scale colour is measured;
     colour the stacks agree on is kept, colour that differs between them is faded, in
     proportion to how sure the agreement is (keep = signal^2 / (signal^2 + (2 x uncertainty
     of the mean)^2), a Wiener-like filter). AgreementMap does this.
  brightness (any picture): colour is kept where there is light to carry it -- a nebula is
     brighter than the sky around it -- and faded in flat, empty sky.

apply() then takes the large-scale colour (R-G and B-G, smoothed over ~1% of the width, stars
left out) times (1 - keep) out of the picture, leaving its brightness and all fine colour
(stars, small nebula detail) as they were.
"""
from __future__ import annotations

import numpy as np

MODES = ("compare", "smooth", "neutral", "keep")
SIGNIFICANCE = 2.0      # "compare": colour kept by half where it is this many times its night-to-night uncertainty


def _block(img: np.ndarray, f: int) -> np.ndarray:
    if f <= 1:
        return img.astype(np.float32)
    h, w = (img.shape[0] // f) * f, (img.shape[1] // f) * f
    a = img[:h, :w]
    return a.reshape(h // f, f, w // f, f, *a.shape[2:]).mean(axis=(1, 3)).astype(np.float32)


def scale_px(width: int) -> float:
    """Smoothing scale (sigma, full-resolution pixels) of the large-scale colour: ~1.2% of the width."""
    return max(8.0, 0.012 * width)


def star_free(lum: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Pixels that are not stars (5 sigma above the local surroundings, widened)."""
    import cv2
    hp = lum - cv2.GaussianBlur(lum, (0, 0), 6)
    v = hp[valid]
    s = 1.4826 * float(np.median(np.abs(v - np.median(v)))) if v.size else 0.0
    if s <= 0:
        return valid.copy()
    st = cv2.dilate((hp > 5 * s).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    return valid & ~st


def star_white(x: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Per-channel factors that make the stars white on average (their light above the local
    surroundings, unsaturated stars only): colour is then judged as the finished picture will
    show it, not in the camera's raw channels."""
    import cv2
    hp = np.stack([x[..., c] - cv2.GaussianBlur(x[..., c], (0, 0), 6) for c in range(3)], axis=2)
    lum = hp.mean(axis=2)
    v = lum[valid]
    if v.size < 100:
        return np.ones(3, np.float32)
    s = 1.4826 * float(np.median(np.abs(v - np.median(v)))) or 1e-9
    top = float(np.percentile(x[valid].max(axis=1), 99.9))
    star = valid & (lum > 10 * s) & (x.max(axis=2) < 0.8 * top)
    if star.sum() < 50:
        return np.ones(3, np.float32)
    sums = np.array([float(hp[..., c][star].sum()) for c in range(3)])
    if (sums <= 0).any():
        return np.ones(3, np.float32)
    return (sums[1] / sums).astype(np.float32)


def _masked_smooth(c: np.ndarray, ok: np.ndarray, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    import cv2
    w = ok.astype(np.float32)
    num = cv2.GaussianBlur(np.where(ok, c, 0).astype(np.float32), (0, 0), sigma)
    den = cv2.GaussianBlur(w, (0, 0), sigma)
    return num / np.maximum(den, 1e-6), den


def large_chroma(x: np.ndarray, valid: np.ndarray, sigma: float, f: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(R-G, B-G) smoothed over sigma (full-res px) with the stars left out, at 1/f resolution,
    and the share of usable pixels around each point."""
    ok = star_free(x.mean(axis=2), valid)
    xs, oks = _block(x, f), _block(ok.astype(np.float32), f) > 0.5
    s = sigma / f
    cr, den = _masked_smooth(xs[..., 0] - xs[..., 1], oks, s)
    cb, _ = _masked_smooth(xs[..., 2] - xs[..., 1], oks, s)
    return cr, cb, den


def _detrend(c: np.ndarray, ok: np.ndarray, degree: int = 3) -> np.ndarray:
    """c minus a polynomial surface through it (the part a background fit removes anyway)."""
    h, w = c.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    X, Y = xx / max(w - 1, 1) - 0.5, yy / max(h - 1, 1) - 0.5
    terms = [X ** i * Y ** j for i in range(degree + 1) for j in range(degree + 1 - i)]
    sel = ok & np.isfinite(c)
    if sel.sum() < 4 * len(terms):
        return c - (np.nanmedian(c[sel]) if sel.any() else 0.0)
    a = np.stack([t[sel] for t in terms], 1)
    coef, *_ = np.linalg.lstsq(a, c[sel], rcond=None)
    return c - sum(k * t for k, t in zip(coef, terms, strict=True))


class AgreementMap:
    """Collects each stack's large-scale colour while integrating; keep() says how much of the
    combined picture's large-scale colour the stacks agree on."""

    def __init__(self, shape: tuple[int, int]):
        self.wb = None                      # white balance from the first stack's stars (see add)
        self.h, self.w = shape
        self.f = max(1, self.w // 600)
        self.sigma = scale_px(self.w)
        hs, ws = self.h // self.f, self.w // self.f
        self.s1 = np.zeros((2, hs, ws), np.float64)
        self.s2 = np.zeros((2, hs, ws), np.float64)
        self.w1 = np.zeros((hs, ws), np.float64)
        self.w2 = np.zeros((hs, ws), np.float64)
        self.n = 0

    def add(self, x: np.ndarray, weight: np.ndarray, valid: np.ndarray) -> None:
        if self.wb is None:
            self.wb = star_white(x, valid)
        cr, cb, den = large_chroma(x * self.wb, valid, self.sigma, self.f)
        wt = _block(np.where(valid, weight, 0).astype(np.float32), self.f) * (den > 0.3)
        for i, c in enumerate((cr, cb)):
            self.s1[i] += wt * c
            self.s2[i] += wt * c * c
        self.w1 += wt
        self.w2 += wt * wt
        self.n += 1

    def keep(self) -> tuple[np.ndarray, np.ndarray]:
        """(keep 0..1 for R-G and B-G, effective number of stacks) at 1/f resolution;
        keep is NaN where fewer than ~1.5 stacks' worth of data overlap."""
        import cv2
        with np.errstate(invalid="ignore", divide="ignore"):
            neff = self.w1 ** 2 / np.maximum(self.w2, 1e-300)
            out = np.full(self.s1.shape, np.nan, np.float32)
            ok = (neff >= 1.5) & (self.w1 > 0)
            for i in range(2):
                mean = self.s1[i] / np.maximum(self.w1, 1e-300)
                var = np.maximum(self.s2[i] / np.maximum(self.w1, 1e-300) - mean ** 2, 0)
                var = var * neff / np.maximum(neff - 1, 1e-6)              # unbiased scatter between stacks
                vs, _ = _masked_smooth(var.astype(np.float32), ok, 1.5 * self.sigma / self.f)
                sig = _detrend(mean.astype(np.float32), ok)                 # what a background fit leaves
                # keep colour by how clearly it stands above its uncertainty: half kept at 2 sigma
                k = sig ** 2 / (sig ** 2 + SIGNIFICANCE ** 2 * vs / np.maximum(neff, 1))
                k = cv2.GaussianBlur(np.where(ok, k, 0).astype(np.float32), (0, 0), 0.5 * self.sigma / self.f)
                out[i] = np.where(ok, np.clip(k, 0, 1), np.nan)
        return out, neff.astype(np.float32)


def brightness_keep(x: np.ndarray, valid: np.ndarray, sigma: float, strict: bool = False) -> np.ndarray:
    """0..1: how much large-scale colour to keep from the brightness alone (colour needs light
    to carry it). x: background-subtracted (sky ~ 0)."""
    ok = star_free(x.mean(axis=2), valid)
    lum, _ = _masked_smooth(x.mean(axis=2), ok, sigma)
    v = lum[ok]
    if v.size < 100:
        return np.ones(lum.shape, np.float32)
    med = float(np.median(v))
    t = 1.4826 * float(np.median(np.abs(v - med))) or 1e-9          # spread of the smoothed sky
    ex = lum - med
    if strict:
        return np.clip((ex - 3 * t) / (6 * t), 0, 1).astype(np.float32)
    return np.clip(ex / (ex + 3 * t + 1e-30), 0, 1).astype(np.float32)


def apply(x: np.ndarray, valid: np.ndarray, mode: str, agreement: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Fade the large-scale colour that isn't real.

    x: linear, background-subtracted camera RGB. mode: "compare" (agreement between stacks,
    brightness where there is no agreement map), "smooth" (brightness), "neutral" (brightness,
    stricter: only clearly bright nebulosity keeps its large-scale colour) or "keep" (nothing).
    agreement: (2, h, w) keep maps for R-G and B-G at full resolution (NaN = not measured)."""
    import cv2
    mode = mode if mode in MODES else "compare"
    if mode == "keep":
        return x, {"mode": "keep"}
    h, w = valid.shape
    sigma = scale_px(w)
    f = max(1, w // 600)
    cr, cb, _ = large_chroma(x, valid, sigma, f)
    up = lambda a: cv2.resize(a.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    cr, cb = up(cr), up(cb)
    kb = brightness_keep(x, valid, sigma, strict=(mode == "neutral"))
    used = mode
    if mode == "compare":
        if agreement is None or not np.isfinite(agreement).any():
            used = "smooth (no agreement map: one stack, or integrated before deepskyproc 0.10)"
            k_r = k_b = kb
        else:
            bright = brightness_keep(x, valid, sigma, strict=True)       # clearly bright nebula: always kept
            k_r = np.maximum(np.where(np.isfinite(agreement[0]), agreement[0], kb), bright)
            k_b = np.maximum(np.where(np.isfinite(agreement[1]), agreement[1], kb), bright)
    else:
        k_r = k_b = kb
    d_r = -(1 - k_r) * cr
    d_b = -(1 - k_b) * cb
    # change R-G and B-G by d_r, d_b with the brightness (mean of the three) unchanged
    g = -(d_r + d_b) / 3
    out = x.copy()
    out[..., 0] += (d_r + g) * valid
    out[..., 1] += g * valid
    out[..., 2] += (d_b + g) * valid
    sky = star_free(x.mean(axis=2), valid)
    before = float(np.std(np.concatenate([cr[sky], cb[sky]]))) if sky.any() else 0.0
    after = float(np.std(np.concatenate([(cr + d_r)[sky], (cb + d_b)[sky]]))) if sky.any() else 0.0
    return out, {"mode": used, "scale_px": round(sigma, 1),
                 "kept_mean": round(float(np.mean(np.concatenate([k_r[sky], k_b[sky]]))) if sky.any() else 1.0, 3),
                 "large_colour_before": round(before, 6), "large_colour_after": round(after, 6)}
