"""The white-light finish: a stack (linear, float) to the finished picture.

1. measure   the limb (astrocore.disks.fit_limb; the Moon's disc left out in an eclipse frame) and the
             limb darkening (disks.limb_darkening: the quadratic law's a and b), always reported
2. sharpen   the blur measured across the limb (astrocore.lucky.sharpen.estimate_psf_sigma) undone, each
             spatial frequency only as far as the stack's signal stands above its noise (the half-stack
             difference: sharpen.signal_weight), the limb held so it doesn't ring; a close-up with no limb
             takes an assumed blur (reported)
3. tone      the limb darkening divided out by finish.flatten_limb (0: as it looks, 1: evenly lit), the
             contrast of sunspots, faculae and granulation raised by finish.contrast (local contrast at
             the granules' scale and above), black at the sky, white at the disc's brightest, the gamma,
             and the colour (neutral grey, a warm solar tint, or as shot)
4. orient    turned to the Sun's north or celestial north (the pipeline works out the angle) about the
             disc's centre, and a whole disc cropped square with finish.margin around it

Needs numpy and OpenCV, and astrocore.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from astrocore import disks
from astrocore.lucky import orient
from astrocore.lucky import sharpen as SH
from astrocore.lucky.imgutil import to_lum

ASSUMED_SIGMA_PX = SH.ASSUMED_SIGMA_PX   # a close-up's blur when there is no limb to measure it on
SOLAR_TINT_BGR = (0.42, 0.78, 1.0)
CONTRAST_GAIN = 0.4             # finish.contrast 1 adds this much of the detail at the granules' scale


def measure(lum, r_hint=None, moon=None) -> dict:
    """The limb and the limb darkening of a stack's luminance. `moon`: where the Moon covers the Sun
    (set to the sky first, and left out of the limb darkening)."""
    lum = np.asarray(lum, np.float32)
    work = lum
    if moon is not None and moon.any():
        work = lum.copy()
        work[moon] = float(np.percentile(lum, 1.0))
    rr = (0.85 * r_hint, 1.15 * r_hint) if r_hint else None
    fit = disks.fit_limb(work, r_range=rr)
    out = {"fit": fit, "ld": None}
    if fit.get("ok") and fit.get("span_deg", 0) >= 60:
        valid = None if moon is None else ~moon
        out["ld"] = disks.limb_darkening(work, fit, mask=valid)
    return out


def _disc_mask(shape, fit, moon=None):
    m = disks.circle_mask(shape, fit["cx"], fit["cy"], fit["r"])
    if moon is not None:
        m &= ~moon
    return m


def sharpen(img, noise, fc, geo, moon=None, scale=1.0) -> tuple[np.ndarray, dict]:
    """The stack sharpened by its measured blur (see the module notes; astrocore's sharpen_disc)."""
    rep: dict = {"sharpen": fc["sharpen"]}
    if fc["sharpen"] == "none" or float(fc["sharpen_strength"]) <= 0:
        return img, rep
    fit = geo["fit"]
    limb = bool(fit.get("ok") and fit.get("span_deg", 0) >= 60)
    edge = None
    if limb and geo.get("ld"):
        # the limb's own darkening is no blur: measured on the disc with it divided out
        edge = disks.flatten_limb(to_lum(np.asarray(img, np.float32)), fit, geo["ld"])
    out, rs = SH.sharpen_disc(img, noise, fit, float(fc["sharpen_strength"]), float(fc["sharpen_cut"]),
                              float(fc["noise_k"]), edge_lum=edge, exclude=moon, scale=scale,
                              assumed_px=ASSUMED_SIGMA_PX)
    rep.update(rs)
    return out, rep


def tone(img, fc, geo, moon=None) -> tuple[np.ndarray, dict]:
    """Limb flattening, local contrast, black and white points, gamma and colour: 0..1 out."""
    img = np.asarray(img, np.float32)
    lum = to_lum(img)
    h, w = lum.shape
    fit, ld = geo["fit"], geo["ld"]
    rep: dict = {}
    sky = float(fit["sky"]) if fit.get("ok") else float(np.percentile(lum, 0.5))
    disc = _disc_mask(lum.shape, fit, moon) if fit.get("ok") else np.ones((h, w), bool)
    if moon is not None and fit.get("ok"):
        disc &= ~moon
    x = img - sky
    lx = lum - sky
    a = float(fc["flatten_limb"])
    if a > 0 and ld is not None:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        rho2 = ((xx - fit["cx"]) ** 2 + (yy - fit["cy"]) ** 2) / fit["r"] ** 2
        mu = np.sqrt(np.clip(1 - rho2, 0.1 ** 2, 1))
        law = np.clip(1 - ld["a"] * (1 - mu) - ld["b"] * (1 - mu) ** 2, 0.05, None)
        gain = np.where(rho2 < 1, 1.0 / ((1 - a) + a * law), 1.0).astype(np.float32)
        x = x * (gain[..., None] if x.ndim == 3 else gain)
        lx = lx * gain
        rep["limb_flattened"] = a
    elif a > 0:
        rep["limb_flattened"] = "no (no limb darkening measured)"
    c = float(fc["contrast"])
    if c > 0:
        s = max(3.0, (fit["r"] / 25.0) if fit.get("ok") else min(h, w) / 50.0)
        detail = lx - cv2.GaussianBlur(lx, (0, 0), s)
        # kept off the limb (and the Moon's edge): the step there is no detail, and raising it rings
        k = int(2 * math.ceil(2 * s) + 1)
        core = cv2.erode(disc.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        wgt = cv2.GaussianBlur(core.astype(np.float32), (0, 0), s)
        new = lx + CONTRAST_GAIN * c * detail * wgt
        ratio = np.where(lx > 1e-6, new / np.maximum(lx, 1e-6), 1.0).astype(np.float32)
        ratio = np.clip(ratio, 0.0, 4.0)
        x = x * (ratio[..., None] if x.ndim == 3 else ratio)
        lx = new
        rep["contrast"] = {"strength": c, "scale_px": round(s, 1)}
    lv = to_lum(x) if x.ndim == 3 else x
    vals = lv[disc] if disc.any() else lv.ravel()
    white = float(np.percentile(vals, 99.95)) if vals.size else 1.0
    white = white if white > 1e-9 else 1.0
    y = np.clip(x / white, 0, 1)
    g = float(fc["gamma"])
    if g and abs(g - 1) > 1e-6:
        y = y ** (1.0 / g)
    colour = fc["colour"]
    if y.ndim == 3 and colour != "as-shot":
        y = to_lum(y)
    if colour == "solar":
        y = np.clip(np.dstack([y * t for t in SOLAR_TINT_BGR]), 0, 1)
    rep.update(black=round(sky, 6), white=round(white + sky, 6), gamma=g, colour=colour)
    return y.astype(np.float32), rep


def orient_crop(img, geo, rotation_deg, margin) -> tuple[np.ndarray, dict]:
    """Turned counter-clockwise by rotation_deg about the disc's centre; a whole disc cropped square."""
    return orient.rotate_crop(img, geo["fit"], rotation_deg, margin)


def finish_stack(stack_img, noise, fc, r_hint=None, moon=None, rotation_deg=None, scale=1.0) -> tuple:
    """All four steps. Returns (final 0..1, report, geometry {"fit", "ld"} of the stack)."""
    lum = to_lum(np.asarray(stack_img, np.float32))
    geo = measure(lum, r_hint, moon)
    sharp, rs = sharpen(stack_img, noise, fc, geo, moon, scale)
    toned, rt = tone(sharp, fc, geo, moon)
    final, ro = orient_crop(toned, geo, rotation_deg, fc["margin"])
    fit = geo["fit"]
    rep = {"limb": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in fit.items()
                    if k in ("ok", "cx", "cy", "r", "span_deg", "rms", "whole_disc", "lit_fraction", "reason")},
           "limb_darkening": None if geo["ld"] is None else {k: (round(v, 4) if isinstance(v, float) else v)
                                                             for k, v in geo["ld"].items()},
           **rs, **rt, **ro}
    return final, rep, geo
