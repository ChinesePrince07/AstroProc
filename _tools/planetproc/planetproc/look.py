"""What a finished planet picture looks like, in numbers that do not depend on the capture.

Measured on the luminance of the disc, with its large-scale brightness (limb darkening) divided out,
as the rms contrast in bands of scale given in fractions of the disc's diameter D:

    coarse   D/16 .. D/6    the belts and zones themselves
    detail   D/60 .. D/25   divided by coarse: how much fine structure there is for the belts' contrast
    fine     D/80 .. D/35   divided by coarse: the same, one step finer
    grain    D/160 .. D/80  divided by coarse: finer than the telescope resolves; in a sharpened
                            picture this is the stack's noise, and what the eye reads as grain

Hand-processed results of one planet through one telescope agree closely in `detail` and `fine`
(within a few per cent on the four reference Jupiters) however differently the stacks were sharpened
to get there, so they are what a new capture is steered towards. Scales are in disc units, not pixels,
so the numbers hold for any sampling; they do carry the resolution of the telescope the references
were made with.
"""
from __future__ import annotations

import cv2
import numpy as np

MIN_DISC_FINE = 48      # px: below this D/80 is finer than the pixels can show -> `detail` is used
MIN_DISC = 36           # px: below this neither can be measured
MIN_DISC_GRAIN = 60     # px: below this `grain` (D/160 to D/80) is finer than the pixels


def metrics(lum, inner, diameter) -> dict | None:
    """{"coarse", "detail", "fine", "grain"} of `lum` over the mask `inner` (the disc without its limb), or None
    when the disc is too small or too little of it is inside."""
    if diameter < MIN_DISC or inner.sum() < 200:
        return None
    k = inner.astype(np.float32)
    lum = lum.astype(np.float32)

    def nconv(z, s):       # blur taking only the disc into the average
        return cv2.GaussianBlur(z * k, (0, 0), s) / np.maximum(cv2.GaussianBlur(k, (0, 0), s), 1e-6)
    flat = np.where(inner, lum / np.maximum(nconv(lum, diameter / 5.0), 1e-6) - 1.0, 0.0).astype(np.float32)

    def band(a, b):
        return float(np.sqrt(np.mean((nconv(flat, a) - nconv(flat, b))[inner] ** 2)))
    coarse = band(diameter / 16.0, diameter / 6.0)
    if coarse <= 0:
        return None
    out = {"coarse": coarse, "detail": band(diameter / 60.0, diameter / 25.0) / coarse}
    if diameter >= MIN_DISC_FINE:
        out["fine"] = band(diameter / 80.0, diameter / 35.0) / coarse
    if diameter >= MIN_DISC_GRAIN:
        out["grain"] = band(diameter / 160.0, diameter / 80.0) / coarse
    return out


def solve(fn, target, lo, hi, tol=0.03, max_iter=12):
    """x in [lo, hi] (searched on a log scale) with fn(x) == target, for fn rising with x; the nearer
    end when the target is out of reach. Returns (x, fn(x), evaluations)."""
    a, b = np.log(lo), np.log(hi)
    fa, fb = fn(lo), fn(hi)
    n = 2
    if fa >= target:
        return lo, fa, n
    if fb <= target:
        return hi, fb, n
    fm = fa
    for _ in range(max_iter):
        m = 0.5 * (a + b)
        fm = fn(float(np.exp(m)))
        n += 1
        if fm < target:
            a = m
        else:
            b = m
        if b - a < tol:
            break
    return float(np.exp(0.5 * (a + b))), fm, n
