"""The Moon's finish: a stack (linear, float) to the finished picture.

1. measure   the limb (astrocore.disks.fit_limb: the Moon at any phase, whole, an arc, or larger than
             the frame) and the lit part (above a fifth of the way from the sky to the bright limb)
2. colour    a colour stack: neutral grey (the default), natural (its faint true colour: the channels
             aligned and balanced, the colour noise smoothed), mineral (that colour raised by
             finish.saturation: astrocore.lucky.colour.mineral) or as shot
3. sharpen   the blur measured across the lit limb only (the dark limb and the terminator are no
             edge of the blur) and undone as far as the noise allows (astrocore's sharpen_disc); a
             close-up with no limb takes an assumed blur (reported)
4. tone      the stretch: the brightness's slow change across the disc (the light falling off towards
             the terminator) lifted by finish.terminator_lift, on a log scale, while each crater's
             own shading is kept, so the bright limb and the terminator's shadows both read; the
             night side stays dark. Then the local contrast (finish.contrast), black at the sky, white
             at the brightest of the disc, and the gamma
5. orient    turned to the Moon's north or celestial north (the pipeline works out the angle) about the
             disc's centre, and a whole disc cropped square with finish.margin around it

Needs numpy and OpenCV, and astrocore.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from astrocore import disks
from astrocore.lucky import colour as C
from astrocore.lucky import orient
from astrocore.lucky import sharpen as SH
from astrocore.lucky.imgutil import to_lum

LIT_FRAC = 0.2                  # the lit part: above this share of the way from the sky to the bright limb
MAX_LIFT = 30.0                 # finish.terminator_lift raises no pixel more than this many times
CONTRAST_GAIN = 0.5             # finish.contrast 1 adds this much of the detail at the craters' scale
LIMB_BAND_PX = 14               # the lit limb: the disc's edge this close to the lit part


def measure(lum, r_hint=None) -> dict:
    """The limb and the lit part of a stack's luminance: {"fit", "lit" (bool mask), "sky", "level"}."""
    lum = np.asarray(lum, np.float32)
    rr = (0.85 * r_hint, 1.15 * r_hint) if r_hint else None
    fit = disks.fit_limb(lum, r_range=rr)
    if fit.get("ok"):
        sky, level = float(fit["sky"]), float(fit["level"])
    else:
        sky, level = float(np.percentile(lum, 1.0)), 0.9 * float(np.percentile(lum, 99.5))
    sm = cv2.GaussianBlur(lum, (0, 0), 1.5)
    lit = (sm > sky + LIT_FRAC * (level - sky)).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    lit = cv2.morphologyEx(cv2.morphologyEx(lit, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k).astype(bool)
    if fit.get("ok"):
        lit &= disks.circle_mask(lum.shape, fit["cx"], fit["cy"], fit["r"] + 2)
    return {"fit": fit, "lit": lit, "sky": sky, "level": level}


def lit_limb(shape, geo) -> np.ndarray | None:
    """Where the limb is lit: the disc's edge within LIMB_BAND_PX of the lit part (for the blur)."""
    if geo["lit"] is None or not geo["lit"].any():
        return None
    k = 2 * LIMB_BAND_PX + 1
    return cv2.dilate(geo["lit"].astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0


def colour(img, fc, geo, colour_name=None) -> tuple[np.ndarray, dict]:
    """A colour stack's colour (see the module notes): BGR or grey out, linear, sky at zero."""
    img = np.asarray(img, np.float32)
    name = colour_name or fc["colour"]
    rep = {"colour": name}
    if img.ndim != 3:
        rep["colour"] = "mono"
        return img, rep
    if name == "neutral":
        return to_lum(img), rep
    if name == "as-shot":
        return img, rep
    mask = geo["lit"] if geo["lit"] is not None and geo["lit"].any() else None
    if mask is not None:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        mask = cv2.erode(mask.astype(np.uint8), k).astype(bool)           # off the edge: no limb fringe
    strength = 1.0 if name == "natural" else float(fc["saturation"])
    smooth = None if fc["colour_smooth_px"] == "auto" else float(fc["colour_smooth_px"])
    out, mrep = C.mineral(img, strength=strength, smooth_px=smooth, mask=mask)
    rep.update(mrep)
    return out, rep


def sharpen(img, noise, fc, geo, scale=1.0) -> tuple[np.ndarray, dict]:
    """The stack sharpened by the blur measured at the lit limb (see the module notes)."""
    rep: dict = {"sharpen": fc["sharpen"]}
    if fc["sharpen"] == "none" or float(fc["sharpen_strength"]) <= 0:
        return img, rep
    if noise is not None and np.ndim(noise) != np.ndim(img):
        noise = to_lum(np.asarray(noise, np.float32)) if np.ndim(img) == 2 else None
    out, rs = SH.sharpen_disc(img, noise, geo["fit"], float(fc["sharpen_strength"]), float(fc["sharpen_cut"]),
                              float(fc["noise_k"]), where=lit_limb(np.shape(img)[:2], geo), scale=scale)
    rep.update(rs)
    return out, rep


def _masked_blur(a, w, sigma):
    """A Gaussian blur of `a` that counts only where w > 0 (normalised convolution)."""
    num = cv2.GaussianBlur(a * w, (0, 0), sigma)
    den = cv2.GaussianBlur(w, (0, 0), sigma)
    return num / np.maximum(den, 1e-6), den


def tone(img, fc, geo) -> tuple[np.ndarray, dict]:
    """The stretch, local contrast, black and white points and gamma: 0..1 out (see the module notes)."""
    x = np.asarray(img, np.float32)
    lum = to_lum(x)
    h, w = lum.shape
    fit, lit = geo["fit"], geo["lit"]
    rep: dict = {}
    sky = 0.0 if geo.get("sky_removed") else float(geo["sky"])   # finish_stack took a colour stack's sky off
    x = x - sky
    lx = np.clip(lum - sky, 0, None)
    level = max(float(geo["level"]) - float(geo["sky"]), 1e-9)
    r = float(fit["r"]) if fit.get("ok") else min(h, w) / 2.0
    lit_any = lit is not None and lit.any()
    k = float(fc["terminator_lift"])
    if k > 0 and lit_any:
        eps = 0.02 * level
        s = max(4.0, r / 8.0)
        logl = np.log(np.maximum(lx, eps)).astype(np.float32)
        wl = lit.astype(np.float32)
        base, cover = _masked_blur(logl, wl, s)
        top = float(np.percentile(base[lit], 95))
        gain = np.exp(np.clip(k * (top - base), 0, math.log(MAX_LIFT))).astype(np.float32)
        # the night side and the sky keep their level: the lift fades out below the lit part's floor
        fade = np.clip((lx - 0.5 * eps) / (2.0 * eps), 0, 1) * np.clip(cover / 0.05, 0, 1)
        gain = 1.0 + (gain - 1.0) * fade.astype(np.float32)
        x = x * (gain[..., None] if x.ndim == 3 else gain)
        lx = lx * gain
        rep["terminator_lift"] = {"strength": k, "scale_px": round(s, 1),
                                  "largest_gain": round(float(gain[lit].max()), 2)}
    c = float(fc["contrast"])
    if c > 0:
        s = max(2.0, r / 40.0)
        detail = lx - cv2.GaussianBlur(lx, (0, 0), s)
        core = lit.astype(np.uint8) if lit_any else np.ones((h, w), np.uint8)
        kk = int(2 * math.ceil(2 * s) + 1)
        core = cv2.erode(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
        wgt = cv2.GaussianBlur(core.astype(np.float32), (0, 0), s)
        new = lx + CONTRAST_GAIN * c * detail * wgt
        ratio = np.clip(np.where(lx > 1e-6, new / np.maximum(lx, 1e-6), 1.0), 0.0, 4.0).astype(np.float32)
        x = x * (ratio[..., None] if x.ndim == 3 else ratio)
        lx = np.clip(new, 0, None)
        rep["contrast"] = {"strength": c, "scale_px": round(s, 1)}
    vals = lx[lit] if lit_any else lx.ravel()
    white = float(np.percentile(vals, 99.9)) if vals.size else 1.0
    white = white if white > 1e-9 else 1.0
    y = np.clip(x / white, 0, 1)
    g = float(fc["gamma"])
    if g and abs(g - 1) > 1e-6:
        y = y ** (1.0 / g)
    rep.update(black=round(sky, 6), white=round(white + sky, 6), gamma=g)
    return y.astype(np.float32), rep


def finish_stack(stack_img, noise, fc, r_hint=None, rotation_deg=None, scale=1.0, geo=None,
                 colour_name=None) -> tuple:
    """All five steps. Returns (final 0..1, report, geometry {"fit", "lit", "sky", "level"})."""
    img = np.asarray(stack_img, np.float32)
    geo = geo or measure(to_lum(img), r_hint)
    if img.ndim == 3:
        # the sky to zero in each channel first, so the colour ratios are the Moon's alone
        off = ~disks.circle_mask(img.shape, geo["fit"]["cx"], geo["fit"]["cy"], 1.05 * geo["fit"]["r"]) \
            if geo["fit"].get("ok") else None
        if off is not None and off.sum() > 100:
            img = img - np.median(img[off], axis=0)[None, None, :]
        else:
            img = img - np.percentile(img.reshape(-1, 3), 1.0, axis=0)[None, None, :]
        geo = dict(geo, sky_removed=True)
    coloured, rc = colour(img, fc, geo, colour_name)
    if coloured.ndim == 2 and noise is not None and np.ndim(noise) == 3:
        noise = to_lum(np.asarray(noise, np.float32))
    sharp, rs = sharpen(coloured, noise, fc, geo, scale)
    toned, rt = tone(sharp, fc, geo)
    final, ro = orient.rotate_crop(toned, geo["fit"], rotation_deg, fc["margin"])
    fit = geo["fit"]
    rep = {"limb": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in fit.items()
                    if k in ("ok", "cx", "cy", "r", "span_deg", "rms", "whole_disc", "lit_fraction", "reason")},
           **rc, **rs, **rt, **ro}
    return final, rep, geo
