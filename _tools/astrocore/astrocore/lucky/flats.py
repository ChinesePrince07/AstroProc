"""Flats for video: master flats and flat-darks for the lucky-imaging tools.

A flat video (or a handful of frames) of an evenly lit field, less its flat-dark, divided into each
frame of a capture, takes out what stays put on the sensor while the target moves: dust shadows,
the vignetting across a large disc, and the rings and uneven field of a solar filter.

  combine_frames  sigma-clipped mean of a calibration video's frames (two passes, bounded memory)
  master_flat     the flat, less its flat-dark (else a bias, else the black level), each Bayer
                  colour scaled to 1 at its 95th percentile, the two greens sharing one scale
  match           the flat and flat-dark for one capture, from the tools' catalog records
  attach          gives a FrameSet its flat; stack.prepare then divides every frame by it
  check           the calibration check of a matched flat (astrocore.calcheck.flat_check): its
                  dust spots and its age, a warning when it is from another session and carries dust

One scale for a flat's two greens, as astrocore's calibration (calibrate.flat_normaliser), not one
each: a sensor's two greens rarely read alike (a gain difference of a percent or two), and the same
difference is in its flats. Kept in the flat, dividing by it takes the difference out of the lights;
scaled away from the flat, it stays in them and can show as a fine crosshatch after debayering
(synthetic, a second green 2 % brighter: G2/G1 = 1.000 after one scale, 1.020 after one each).

The catalog records are the tools' own (planetproc's catalog: cal_type, camera, width, height,
bit_depth, gain, exposure_ms, start_utc or date, files). A flat must have the capture's camera,
frame size (the region of interest) and bit depth; one from the same session (within
SESSION_GAP_H hours, else the same date) comes first, then the nearest within `max_days` (0 by
default: a camera taken off and put back moves its dust). The flat-dark must have the flat's
gain and exposure (a dark flat first, then a dark), else a bias at its gain.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from ..calibrate import flat_normaliser

FLAT_PERCENTILE = 95       # each colour scaled to 1 here (calibrate.flat_normaliser's)
FLAT_MIN = 0.05            # below this share of the scale the field is unusable: left uncorrected (1.0)
SESSION_GAP_H = 12.0       # a flat within this many hours of the capture is of its session
EXPOSURE_TOL = 0.15        # a flat-dark's exposure within this share of the flat's
CLIP_SIGMA = 3.0


# ============================================================================ the master flat
def cfa_of(bayer: str | None):
    """calibrate.channel_slices' 2x2 code for a Bayer pattern (0 R, 1 G, 2 B, 3 the second G), or
    None for mono."""
    if not bayer:
        return None
    p = bayer.upper()
    codes, greens = [], 0
    for ch in p:
        if ch == "G":
            codes.append(1 if greens == 0 else 3)
            greens += 1
        else:
            codes.append({"R": 0, "B": 2}[ch])
    return [codes[0:2], codes[2:4]]


def normalise(img: np.ndarray, bayer: str | None) -> np.ndarray:
    """Each Bayer colour divided by its 95th percentile, the two greens by one shared scale (mono:
    the whole frame by one; a colour frame: each colour by its own)."""
    img = np.asarray(img, np.float32)
    cfa = cfa_of(bayer)
    if cfa is None:
        if img.ndim == 3:             # a colour video's frames (debayered by the camera): per colour
            return np.stack([normalise(img[..., c], None) for c in range(img.shape[2])], -1)
        scale = float(np.percentile(img.ravel()[::7], FLAT_PERCENTILE)) or 1.0
        return img / scale
    return flat_normaliser({"cfa": cfa})(img)


def combine_frames(frames, clip_sigma: float = CLIP_SIGMA) -> tuple[np.ndarray, dict]:
    """Sigma-clipped mean of a calibration video's frames. `frames`: a function returning a fresh
    iterable of 2-D frames (raw units) each time it is called, since there are two passes: the
    mean and spread of every pixel, then the mean of the values within clip_sigma of it."""
    n, mean, m2 = 0, None, None
    for f in frames():
        f = np.asarray(f, np.float64)
        if mean is None:
            mean, m2 = np.zeros_like(f), np.zeros_like(f)
        elif f.shape != mean.shape:
            raise ValueError(f"frame size {f.shape} differs from {mean.shape}")
        n += 1
        d = f - mean
        mean += d / n
        m2 += d * (f - mean)
    if not n:
        raise ValueError("no frames")
    std = np.sqrt(m2 / max(n - 1, 1))
    acc, cnt = np.zeros_like(mean), np.zeros(mean.shape, np.int32)
    for f in frames():
        f = np.asarray(f, np.float64)
        keep = np.abs(f - mean) <= clip_sigma * std + 1e-9
        acc += np.where(keep, f, 0.0)
        cnt += keep
    out = np.where(cnt > 0, acc / np.maximum(cnt, 1), mean).astype(np.float32)
    return out, {"frames": n, "median": float(np.median(out[::7, ::7])),
                 "pixel_noise": float(np.median(std[::7, ::7])),
                 "clipped_fraction": round(float(1 - cnt.mean() / n), 4)}


def master_flat(flat: np.ndarray, bayer: str | None = None, flat_dark: np.ndarray | None = None,
                bias: np.ndarray | None = None, black: float = 0.0) -> tuple[np.ndarray, dict]:
    """The master flat (float32, about 1, the frame's size) from a combined flat (combine_frames,
    raw units): less its flat-dark, else a bias, else the black level; normalised (normalise).
    Where the field is unusable (below FLAT_MIN: beyond a filter's or a reducer's image circle)
    it is 1, leaving the frame as it was there. Returns (flat, report)."""
    flat = np.asarray(flat, np.float32)
    for name, a in (("flat-dark", flat_dark), ("bias", bias)):
        if a is not None and np.shape(a) != flat.shape:
            raise ValueError(f"the {name}'s size {np.shape(a)} differs from the flat's {flat.shape}")
    if flat_dark is not None:
        off, kind = np.asarray(flat_dark, np.float32), "flat-dark"
    elif bias is not None:
        off, kind = np.asarray(bias, np.float32), "bias"
    else:
        off, kind = np.float32(black), "black level"
    sig = flat - off
    out = normalise(sig, bayer)
    bad = ~np.isfinite(out) | (out < FLAT_MIN)
    out = np.where(bad, 1.0, out).astype(np.float32)
    rep = {"offset": kind, "unusable_share": round(float(bad.mean()), 5),
           "level_raw": round(float(np.percentile(sig.ravel()[::7], FLAT_PERCENTILE)), 2)}
    cfa = cfa_of(bayer)
    if cfa is not None:
        # the sensor's two greens as the flat saw them: their mean levels' ratio, second over first
        # (both sample the same field, so the vignette and the dust weigh alike in each)
        pos = {cfa[dy][dx]: (dy, dx) for dy in (0, 1) for dx in (0, 1)}
        (y1, x1), (y2, x2) = pos[1], pos[3]
        g1, g2 = float(sig[y1::2, x1::2].mean()), float(sig[y2::2, x2::2].mean())
        if g1 > 0 and g2 > 0:
            rep["green_ratio"] = round(g2 / g1, 4)
    good = out[~bad] if (~bad).any() else out
    rep["darkest"] = round(float(np.percentile(good.ravel()[::3], 0.5)), 4)    # the vignette's depth
    return out, rep


def attach(fs, flat: np.ndarray, pedestal: float = 0.0) -> None:
    """Give a FrameSet (or each of a Pool's members) its flat. `pedestal`: the black level taken
    from frames that have no dark (stack.prepare subtracts the dark when there is one), so the
    sensor's offset isn't divided by the flat."""
    flat = np.asarray(flat, np.float32)
    for f in getattr(fs, "members", [fs]):
        if tuple(flat.shape[:2]) != tuple(f.frame_shape[:2]):
            raise ValueError(f"the flat's size {flat.shape} differs from the frames' {tuple(f.frame_shape)}")
        f.flat, f.pedestal = flat, float(pedestal)


# ============================================================================ matching
def _when(rec: dict) -> dt.datetime | None:
    for k in ("start_utc", "date"):
        v = rec.get(k)
        if not v:
            continue
        try:
            t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return t
    return None


def _timed(rec: dict) -> bool:
    return bool(rec.get("start_utc"))


def _depth_class(rec: dict) -> bool:
    return (rec.get("bit_depth") or 0) > 8


def _same_frames(a: dict, b: dict) -> bool:
    return (str(a.get("camera") or "").strip().lower() == str(b.get("camera") or "").strip().lower()
            and a.get("width") == b.get("width") and a.get("height") == b.get("height")
            and _depth_class(a) == _depth_class(b))


def _apart(a: dict, b: dict) -> tuple[bool, float]:
    """(same session, days apart). With both start times: within SESSION_GAP_H hours; else the
    same date."""
    ta, tb = _when(a), _when(b)
    if ta is None or tb is None:
        return False, math.inf
    h = abs((ta - tb).total_seconds()) / 3600.0
    if _timed(a) and _timed(b):
        return h <= SESSION_GAP_H, h / 24.0
    return ta.date() == tb.date(), abs((ta.date() - tb.date()).days)


def match(capture: dict, calibration: list[dict], max_days: float = 0.0,
          exposure_tol: float = EXPOSURE_TOL) -> dict | None:
    """The flat (and its flat-dark) for a capture, or None when no flat fits. Returns {"flat",
    "flat_dark" (a record or None), "flat_dark_kind" ("darkflat", "dark", "bias" or None: the black
    level), "same_session", "days", "note" (when the flat isn't of the capture's session, or has
    no flat-dark)}."""
    usable = [c for c in calibration if not c.get("error")]
    flats = []
    for c in usable:
        if c.get("cal_type") != "flat" or not _same_frames(c, capture):
            continue
        same, days = _apart(c, capture)
        if same or days <= max_days:
            flats.append((not same, days, c))
    if not flats:
        return None
    not_same, days, flat = min(flats, key=lambda t: (t[0], t[1]))
    out = {"flat": flat, "flat_dark": None, "flat_dark_kind": None, "same_session": not not_same,
           "days": round(float(days), 2), "note": None}
    notes = []
    if not_same:
        notes.append(f"the flat is from another session, {days:.1f} days from the capture")
    exp = flat.get("exposure_ms")
    darks = []
    for c in usable:
        if c.get("cal_type") not in ("darkflat", "dark") or not _same_frames(c, flat) \
                or c.get("gain") != flat.get("gain"):
            continue
        e = c.get("exposure_ms")
        if not exp or not e or abs(e - exp) > exposure_tol * exp:
            continue
        _s, d = _apart(c, flat)
        darks.append((c["cal_type"] != "darkflat", d, abs(math.log(e / exp)), c))
    if darks:
        best = min(darks, key=lambda t: t[:3])[3]
        out["flat_dark"], out["flat_dark_kind"] = best, best["cal_type"]
    else:
        bias = [c for c in usable if c.get("cal_type") == "bias" and _same_frames(c, flat)
                and c.get("gain") == flat.get("gain")]
        if bias:
            out["flat_dark"] = min(bias, key=lambda c: _apart(c, flat)[1])
            out["flat_dark_kind"] = "bias"
        notes.append("no flat-dark at the flat's gain and exposure: "
                     + ("a bias stands in" if bias else "the black level stands in"))
    out["note"] = "; ".join(notes) or None
    return out


def check(flat: np.ndarray, match: dict, bayer: str | None = None) -> list[dict]:
    """The calibration check of a capture's master flat (calcheck.flat_check): where its dust is, and
    a warning when the flat is from another session (`match`: match()'s result) and carries dust,
    which may have moved since. The findings go in the capture's report.json (flat.check)."""
    from .. import calcheck
    from pathlib import Path
    name = Path(str((match.get("flat") or {}).get("files", [""])[0] or "")).name or "the flat"
    try:
        return calcheck.flat_check(flat, flat_name=name, same_session=bool(match.get("same_session")),
                                   days=match.get("days"), bayer_mosaic=bool(bayer) and np.ndim(flat) == 2,
                                   unusable=1.0)
    except Exception as e:  # noqa: BLE001  (a check, never a reason to stop a capture)
        return [{"kind": "check_failed", "level": "info", "group": "", "message": f"flat check failed: {e}"}]
