"""Same end-to-end check, with signal levels matched to the real 2024 data.

Measured from the first real run (Canon 4000D, ~895 mm, solar film):
  * filtered solar disk only ~0.1% of full scale (~20 ADU above black)
  * pixel noise ~0.00026 of full scale at half resolution
  * short totality exposures very faint (1/2000 s corona ~0.05% of full scale)
  * flats: lit image circle ~3000 px across, smaller than the 5200 px sensor
Folder hints are off, so this tests the pixel-based classifier alone.

Run from the repository root:  python tests/realistic_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic_check as S  # noqa: E402

SIG = 0.00026          # half-res pixel noise, fraction of full scale


def partial(offset, seed):
    r = np.hypot(S.xx - S.CX, S.yy - S.CY)
    mu = np.sqrt(np.clip(1 - (r / S.R_SUN) ** 2, 0, 1))
    sun = np.where(r < S.R_SUN, 0.0012 * (0.4 + 0.6 * mu), 0.0)
    moon = np.hypot(S.xx - (S.CX + offset), S.yy - S.CY) < S.R_MOON
    return S.noisy(np.where(moon, 0.0, sun), SIG, seed)


def totality(k, seed, bead=False, blur=0.0):
    """Noise-free corona + prominences at ~2.5% of the bright synthetic version."""
    k = k * 0.025
    r = np.hypot(S.xx - S.CX, S.yy - S.CY)
    img = np.where(r > S.R_MOON, k * (np.maximum(r, S.R_MOON) / S.R_MOON) ** -3.0, 0.0)
    for ang in (0.4, 2.2, 4.0):
        px, py = S.CX + (S.R_MOON + 6) * np.cos(ang), S.CY + (S.R_MOON + 6) * np.sin(ang)
        img = img + 4 * k * np.exp(-((S.xx - px) ** 2 + (S.yy - py) ** 2) / (2 * 8 ** 2))
    if blur:
        from scipy import ndimage
        img = ndimage.gaussian_filter(img, blur)
    if bead:
        px, py = S.CX + S.R_MOON * np.cos(1.0), S.CY + S.R_MOON * np.sin(1.0)
        img = img + 0.5 * np.exp(-((S.xx - px) ** 2 + (S.yy - py) ** 2) / (2 * 15 ** 2))
    rng = np.random.default_rng(seed + 7)
    return (np.clip(img, 0, 1) + rng.normal(0, SIG, img.shape)).astype(np.float32)


def flat(seed):
    r = np.hypot(S.xx - S.CX, S.yy - S.CY)
    circle = np.clip((850 - r) / 200, 0, 1) ** 2            # soft-edged image circle
    return S.noisy(0.06 * circle * (1 - 0.15 * (r / 850) ** 2), SIG, seed)


def dark(seed, hot=True):
    img = S.noisy(np.zeros((S.H, S.W), np.float32), SIG, seed)
    if hot:
        rng = np.random.default_rng(seed + 1)
        img[rng.integers(0, S.H, 300), rng.integers(0, S.W, 300)] = 0.2   # one hot raw px = 1/4 superpixel
    return img


def saturated_corona(seed):
    """1 s ISO 800 totality frame: corona saturated across the image circle, Moon
    washed out by scattered light, so no dark hole and it resembles a flat."""
    r = np.hypot(S.xx - S.CX, S.yy - S.CY)
    circle = np.clip((850 - r) / 200, 0, 1) ** 2
    return S.noisy(np.clip(1.4 * circle, 0, 1), SIG, seed)


_base_load = S.fake_load


def fake_load(path):
    gen = S.SESSION[Path(path).name][0]
    if gen[0] == "satflat":
        img = saturated_corona(S.seed_of_name(Path(path).name))
        return img, img >= 0.98, {"width": S.W * 2, "height": S.H * 2, "black": 2048.0, "clip": 15000.0}
    return _base_load(path)


if __name__ == "__main__":
    S._spawn.start_method()
    # thin crescents just before totality, same settings as the other partials
    for off, dt_s in ((40.0, -120), (32.0, -90)):
        S.add(f"IMG_9{int(off):03d}.CR2", ("partial", off), S.TOT + dt_s, 1 / 500)
    # saturated long exposure mid-totality (expected: totality)
    S.add("IMG_9500.CR2", ("satflat", 0, False), S.TOT + 100, 1.0, iso=800)
    S.fake_load = fake_load
    S.partial, S.totality, S.flat, S.dark = partial, totality, flat, dark
    S.HINTS = False
    raise SystemExit(S.main())
