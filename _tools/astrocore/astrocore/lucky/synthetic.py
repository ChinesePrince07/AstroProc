"""Synthetic Sun and Moon captures for the tests and checks of the lucky-imaging tools.

  sun          the true Sun: a disc with quadratic limb darkening, granulation (a few percent),
               sunspots (umbra and penumbra) and faculae near the limb, on a dark sky
  moon         the true Moon at any phase: maria and highlands, craters (bowl and rim) whose shading
               grows towards the terminator, lit by the Lommel-Seeliger law; optionally in colour
               (the maria a few percent bluer, the highlands warmer: a "mineral Moon" to find)
  seeing_frame one frame through the atmosphere: blurred by a Gaussian of the frame's own seeing,
               warped locally (a smooth random shift field), shifted whole, with shot and read noise
  capture      many such frames (uint8/uint16; a Bayer mosaic of a grey Sun when `bayer`), each
               frame's true blur and shift returned too
  bayer_mosaic a BGR (or grey) picture as a single-plane Bayer mosaic

Needs numpy and OpenCV.
"""
from __future__ import annotations

import cv2
import numpy as np


def sun(h, w, cx, cy, r, law=(0.6, 0.0), granulation=0.04, spots=((0.2, -0.15, 0.04, 0.85),),
        faculae=0.08, sky=0.02, level=0.8, seed=0):
    """The true Sun (float32, 0..1). `spots`: (x, y offset from the centre and radius, all in disc
    radii; umbral depth), each with a penumbra twice its size half as deep."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rho = np.hypot(xx - cx, yy - cy) / r
    inside = rho < 1
    mu = np.sqrt(np.clip(1 - rho ** 2, 0, 1))
    a, b = law
    ld = 1 - a * (1 - mu) - b * (1 - mu) ** 2
    g = rng.normal(0, 1, (h, w)).astype(np.float32)
    cell = max(1.0, r / 60.0)
    g = cv2.GaussianBlur(g, (0, 0), cell)
    g /= max(float(g.std()), 1e-9)
    img = level * ld * (1 + granulation * g)
    if faculae:
        f = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 4 * cell)
        f = np.clip(f / max(float(f.std()), 1e-9) - 1.0, 0, None)
        img *= 1 + faculae * f * np.clip((rho - 0.7) / 0.3, 0, 1)
    for sx, sy, sr, depth in spots:
        d = np.hypot(xx - (cx + sx * r), yy - (cy + sy * r)) / (sr * r)
        img *= np.where(d < 1, 1 - depth, np.where(d < 2, 1 - 0.5 * depth, 1.0))
    img = np.where(inside, img, 0.0) + sky
    return np.clip(img, 0, 1).astype(np.float32)


def moon(h, w, cx, cy, r, phase_deg=60.0, bright_pa_deg=270.0, craters=60, maria=5, colour=None,
         sky=0.01, level=0.42, relief=0.6, seed=0):
    """The true Moon (float32, 0..1; BGR when `colour`, a strength: 1 gives the maria about 4 % bluer
    and the highlands 3 % redder than grey). phase_deg: the phase angle (0 full, 90 a quarter, 150 a
    thin crescent); bright_pa_deg: the position angle of the bright limb's middle (from north, up,
    through east, left: 270 lights the right side, as an evening Moon). relief: how deep the craters
    are (their shading near the terminator)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x = (xx - cx) / r
    y = -(yy - cy) / r                                   # up positive
    rho2 = x * x + y * y
    inside = rho2 < 1
    # the height field: craters (a bowl inside a raised rim), sizes from small to large
    hgt = np.zeros((h, w), np.float32)
    for _ in range(int(craters)):
        cr = float(r * np.exp(rng.uniform(np.log(0.02), np.log(0.12))))
        a = rng.uniform(0, 2 * np.pi)
        d = np.sqrt(rng.uniform(0, 0.85 ** 2))
        px, py = cx + d * r * np.cos(a), cy + d * r * np.sin(a)
        q = np.hypot(xx - px, yy - py) / cr
        hgt += cr * (np.where(q < 1, -0.25 * (1 - q ** 2), 0.0) + 0.08 * np.exp(-((q - 1.0) / 0.18) ** 2))
    hgt *= float(relief)
    gy, gx = np.gradient(hgt)
    # the normal of a sphere, tilted by the relief's slope (image x right, y up, z towards us)
    z = np.sqrt(np.clip(1 - rho2, 1e-6, 1))
    nx, ny, nz = x - gx, y + gy, z.copy()
    nn = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
    nx, ny, nz = nx / nn, ny / nn, nz / nn
    i = np.radians(float(phase_deg))
    chi = np.radians(float(bright_pa_deg))
    bx, by = -np.sin(chi), np.cos(chi)                   # towards the bright limb on the picture
    sx, sy, sz = np.sin(i) * bx, np.sin(i) * by, np.cos(i)
    mu0 = np.clip(nx * sx + ny * sy + nz * sz, 0, None)
    mu = np.clip(nz, 1e-3, None)
    ls = mu0 / (mu0 + mu + 1e-6)
    # albedo: maria (dark, smooth blobs) on brighter highlands, with fine speckle
    mare = np.zeros((h, w), np.float32)
    for _ in range(int(maria)):
        a = rng.uniform(0, 2 * np.pi)
        d = rng.uniform(0, 0.6)
        mr = rng.uniform(0.15, 0.35) * r
        q = np.hypot(xx - (cx + d * r * np.cos(a)), yy - (cy + d * r * np.sin(a))) / mr
        mare = np.maximum(mare, np.clip(1.4 - q, 0, 1))
    mare = cv2.GaussianBlur(mare, (0, 0), max(1.0, r / 40))
    speck = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), max(0.7, r / 150))
    speck /= max(float(speck.std()), 1e-9)
    albedo = (1.0 - 0.45 * mare) * (1 + 0.05 * speck)
    lum = np.where(inside, level * 2 * ls * albedo, 0.0).astype(np.float32) + sky
    if colour is None:
        return np.clip(lum, 0, 1).astype(np.float32)
    c = float(colour)
    tint_b = 1 + c * (0.04 * mare - 0.03 * (1 - mare))
    tint_r = 1 + c * (-0.04 * mare + 0.03 * (1 - mare))
    out = np.dstack([np.where(inside, (lum - sky) * tint_b, 0) + sky, lum,
                     np.where(inside, (lum - sky) * tint_r, 0) + sky])
    return np.clip(out, 0, 1).astype(np.float32)


def _warp_field(h, w, rng, amp_px, scale_px):
    gx = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), scale_px)
    gy = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), scale_px)
    s = max(float(np.std(gx)), 1e-9)
    return gx / s * amp_px, gy / s * amp_px


def seeing_frame(truth, rng, blur, shift=(0.0, 0.0), warp_px=0.6, warp_scale=40.0, max_value=65535,
                 read_noise=0.004, photons=20000.0):
    """One frame of `truth` through the atmosphere (float32 in, max_value-scaled float out)."""
    h, w = truth.shape[:2]
    img = cv2.GaussianBlur(truth, (0, 0), float(blur)) if blur > 0 else truth.copy()
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if warp_px > 0:
        wx, wy = _warp_field(h, w, rng, warp_px, warp_scale)
    else:
        wx = wy = 0.0
    mx = (xx - np.float32(shift[0]) + wx).astype(np.float32)
    my = (yy - np.float32(shift[1]) + wy).astype(np.float32)
    img = cv2.remap(img.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    img = rng.poisson(np.clip(img, 0, None) * photons) / photons + rng.normal(0, read_noise, img.shape)
    return np.clip(img, 0, 1) * max_value


def bayer_mosaic(img, pattern="RGGB"):
    """A BGR (or grey) float picture as a single-plane Bayer mosaic."""
    if img.ndim == 2:
        img = np.dstack([img] * 3)
    h, w = img.shape[:2]
    out = np.empty((h, w), img.dtype)
    chan = {"R": 2, "G": 1, "B": 0}
    for k, (dy, dx) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        out[dy::2, dx::2] = img[dy::2, dx::2, chan[pattern[k]]]
    return out


def capture(truth, n, seed=0, blur=(0.8, 2.6), jitter_px=1.5, drift_px=(0.0, 0.0), max_value=65535,
            bayer=None, colour=None, warp_px=0.6, read_noise=0.004):
    """n frames of `truth` (each its own blur from the range, a shift of `jitter_px` plus the drift
    so far: `drift_px` per frame). colour: (b, g, r) gains of a colour camera's view (a Bayer mosaic
    when `bayer`, else BGR); none: mono. A BGR truth (a colour Moon) stays BGR, or becomes a Bayer
    mosaic with `bayer`. Returns (frames, blurs, shifts)."""
    rng = np.random.default_rng(seed)
    dtype = np.uint8 if max_value <= 255 else np.uint16
    blurs = rng.uniform(blur[0], blur[1], n)
    shifts = rng.normal(0, jitter_px, (n, 2)) + np.arange(n)[:, None] * np.asarray(drift_px, np.float64)[None, :]
    frames = []
    for k in range(n):
        f = seeing_frame(truth, rng, blurs[k], shifts[k], warp_px=warp_px, max_value=1.0, read_noise=read_noise)
        if f.ndim == 3:                                  # a colour truth (BGR): as it is
            if colour is not None:
                f = np.clip(f * np.asarray(colour, np.float32), 0, 1)
            if bayer:
                f = bayer_mosaic(f, bayer)
        elif colour is not None or bayer:
            c = np.asarray(colour if colour is not None else (1.0, 1.0, 1.0), np.float32)
            f = np.clip(np.dstack([f * c[0], f * c[1], f * c[2]]), 0, 1)
            if bayer:
                f = bayer_mosaic(f, bayer)
        frames.append(np.clip(np.rint(f * max_value), 0, max_value).astype(dtype))
    return frames, blurs, shifts
