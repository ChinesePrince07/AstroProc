"""Calibration check: dust and flats against the lights, for every tool that uses flats.

A flat corrects the lights only as well as it matches them. Dust moves when a camera is taken off
and put back, a filter is changed or the sensor is cleaned; vignetting changes with the spacing and
the focus. This module says, in one findings format for every tool, when a flat and its lights
disagree:

  plan_check      deepskyproc and cometproc's inventory: the chosen flat's age against the lights,
                  a flat that fits the lights' vignetting no better than no flat, and a flat in the
                  library that fits clearly better than the one chosen (the picker takes the flat
                  closest in time among near ties)
  residual_check  their stack stage: dust shadows the flat did not correct, and bright spots where
                  the flat carries dust the lights no longer have, found in the fixed sensor pattern
                  measured from the lights themselves (stack.measure_pattern: what stays put on the
                  sensor while the sky moves), with the flat set, its age and a better-fitting flat
  flat_check      a master flat on its own (the lucky-imaging tools' video flats, eclipseproc's
                  masters): its dust spots and its age against the lights, as a warning when the flat
                  is from another session (its dust may have moved since)
  spots           the detector under all three: smooth dips (dust shadows) or bumps in a map that is
                  1 where the field is even, named by where they are on the frame ("top-left")

A finding is a dict: {"kind", "level" ("warning" or "info"), "group" (or ""), "message", and the
numbers it rests on}. `warnings(findings)` gives the warning messages with their items (for
Reporter.warning(text, items)). The tools put the findings in their summary.json / report.json
under "calibration_check" and their warnings in the log; AstroProc shows them like any warning.

Nothing here changes a result: the check only reports. To act on one, change the flat in the
tool's calibration plan (calibration_plan.csv) or shoot a new flat.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

DUST_DEPTH = 0.012          # a spot this much darker (or brighter) than its surroundings, at least
DUST_SIGMA = 5.0            # ... and this many times the map's noise (both after smoothing)
DUST_MIN_RADIUS = 1 / 300   # smallest spot, as a share of the frame's width (dust shadows are rarely smaller)
WORK_WIDTH = 1200           # the maps are searched at about this many pixels across
MAX_SPOTS = 8               # at most this many spots in a finding (the largest, deepest first)
FLAT_AGE_WARN_DAYS = 30     # a library flat older than this against the lights is a warning
BETTER_FIT = 0.05           # another flat whose fit is at least this share better is mentioned
WHERE = (("top", "middle", "bottom"), ("left", "centre", "right"))


# ============================================================================ helpers
def where(x: float, y: float) -> str:
    """'top-left', 'centre', 'bottom-right' ... for a position given as shares of the width and height."""
    row = WHERE[0][min(2, max(0, int(y * 3)))]
    col = WHERE[1][min(2, max(0, int(x * 3)))]
    if row == "middle" and col == "centre":
        return "centre"
    if row == "middle":
        return f"middle-{col}"
    return f"{row}-{col}" if col != "centre" else f"{row}-centre"


def places(spots: list[dict]) -> str:
    """'top-left (2), centre': the spots' places, counted, in order of first appearance."""
    order: dict[str, int] = {}
    for s in spots:
        order[s["where"]] = order.get(s["where"], 0) + 1
    return ", ".join(f"{k} ({n})" if n > 1 else k for k, n in order.items())


def days_between(a, b) -> float | None:
    """Whole days between two dates or timestamps ('YYYY-MM-DD...', date or datetime), None if unknown."""
    def day(v):
        if isinstance(v, dt.datetime):
            return v.date()
        if isinstance(v, dt.date):
            return v
        try:
            return dt.date.fromisoformat(str(v)[:10])
        except (TypeError, ValueError):
            return None
    da, db = day(a), day(b)
    return None if da is None or db is None else float(abs((da - db).days))


def _block(img: np.ndarray, valid: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """k x k block means of the valid pixels, and where at least half of a block was valid."""
    h, w = (img.shape[0] // k) * k, (img.shape[1] // k) * k
    v = valid[:h, :w].reshape(h // k, k, w // k, k).astype(np.float32)
    x = np.where(valid, np.nan_to_num(img), 0)[:h, :w].reshape(h // k, k, w // k, k)
    n = v.sum(axis=(1, 3))
    with np.errstate(invalid="ignore", divide="ignore"):
        m = np.where(n > 0, x.sum(axis=(1, 3)) / np.maximum(n, 1), 0)
    return m.astype(np.float32), n >= 0.5 * k * k


def vignetting_model(img: np.ndarray, valid: np.ndarray, degree: int = 6) -> np.ndarray:
    """A smooth model of `img` (flat_check passes a flat's logarithm: its broad vignetting): a 2-D
    polynomial of `degree` fitted to the valid pixels (sampled), twice, the second time without
    the pixels the first fit missed by much (dust). In logarithms a cos^4 fall-off to the corners
    fits to 0.1 %; a dust shadow (a few % of the width) is far too small for the polynomial to follow."""
    h, w = img.shape
    ys, xs = np.nonzero(valid)
    step = max(1, len(ys) // 60000)
    ys, xs = ys[::step], xs[::step]
    z = img[ys, xs].astype(np.float64)

    def terms(x, y):
        return np.stack([x ** i * y ** j for i in range(degree + 1) for j in range(degree + 1 - i)], -1)
    xn, yn = xs / w * 2 - 1, ys / h * 2 - 1
    a = terms(xn, yn)
    keep = np.ones(len(z), bool)
    for _ in range(2):
        c, *_ = np.linalg.lstsq(a[keep], z[keep], rcond=None)
        r = z - a @ c
        mad = 1.4826 * np.median(np.abs(r[keep])) or 1e-6
        keep = np.abs(r) < 3 * mad
    gy, gx = np.mgrid[0:h, 0:w]
    return (terms(gx / w * 2 - 1, gy / h * 2 - 1) @ c).astype(np.float32)


def _smooth(img: np.ndarray, valid: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian smoothing that ignores invalid pixels (normalised convolution)."""
    from scipy import ndimage
    w = valid.astype(np.float32)
    num = ndimage.gaussian_filter(np.where(valid, img, 0).astype(np.float32), sigma, mode="nearest")
    den = ndimage.gaussian_filter(w, sigma, mode="nearest")
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0.2, num / np.maximum(den, 1e-6), 0.0).astype(np.float32)


# ============================================================================ the detector
def spots(rel: np.ndarray, valid: np.ndarray | None = None, smooth_px: float | None = None,
          background_px: float | None = None, min_depth: float = DUST_DEPTH, sigma: float = DUST_SIGMA,
          min_radius: float = DUST_MIN_RADIUS, max_spots: int = MAX_SPOTS) -> dict:
    """Dark and bright spots in `rel`, a map that is 0 where the field is even (a share: -0.03 is 3 %
    darker). `valid`: where the map can be trusted. The map is smoothed (smooth_px, default the
    smallest spot's radius / 2), its broad shape (background_px, default 1/24 of the width) taken
    away, and spots are connected areas beyond both min_depth and `sigma` times the smoothed map's
    noise, at least min_radius x the width across. Returns {"dark": [...], "bright": [...],
    "threshold", "noise"}, each spot {"x", "y" (shares of the width and height), "where",
    "radius_px", "depth" (the deepest share, negative for dark), "mean"} in the map's pixels."""
    from scipy import ndimage
    rel = np.asarray(rel, np.float32)
    valid = np.isfinite(rel) if valid is None else (np.asarray(valid, bool) & np.isfinite(rel))
    if valid.sum() < 0.2 * rel.size:
        return {"dark": [], "bright": [], "threshold": None, "noise": None}
    # worked at about WORK_WIDTH pixels across (dust shadows are far larger than a pixel)
    k = max(1, int(math.ceil(rel.shape[1] / WORK_WIDTH)))
    if k > 1:
        rel, valid = _block(rel, valid, k)
        smooth_px = smooth_px / k if smooth_px else None
        background_px = background_px / k if background_px else None
    h, w = rel.shape
    r_min = max(3.0, min_radius * w)
    sm = _smooth(np.nan_to_num(rel), valid, smooth_px or max(1.5, r_min / 2))
    bg = _smooth(sm, valid, background_px or max(4 * r_min, w / 24))
    d = np.where(valid, sm - bg, 0.0)
    vv = d[valid][::max(1, int(valid.sum() // 200000))]
    noise = float(1.4826 * np.median(np.abs(vv - np.median(vv)))) if vv.size else 0.0
    # the noise where each spot is (a flat's corners and a pattern's edges are noisier than the middle);
    # big values are capped first, so a dust shadow doesn't raise the noise around itself
    cap = (3 * noise) ** 2 if noise > 0 else None
    local = np.sqrt(_smooth(np.minimum(d * d, cap) if cap else d * d, valid, max(8.0, w / 16)))
    local = np.maximum(local, noise)
    thr_map = np.maximum(min_depth, sigma * local)
    thr = max(min_depth, sigma * noise)
    out = {"threshold": round(thr, 5), "noise": round(noise, 6)}
    min_area = math.pi * r_min ** 2
    for name, sel in (("dark", d < -thr_map), ("bright", d > thr_map)):
        sel &= valid
        lab, n = ndimage.label(sel)
        found = []
        if n:
            for i, sl in enumerate(ndimage.find_objects(lab), 1):
                if sl is None:
                    continue
                mine = lab[sl] == i
                a = int(mine.sum())
                if a < min_area:
                    continue
                ys, xs = np.nonzero(mine)
                vals = d[sl][mine]
                ys, xs = ys + sl[0].start, xs + sl[1].start
                peak = float(vals.min() if name == "dark" else vals.max())
                cx, cy = float(xs.mean()) / w, float(ys.mean()) / h
                found.append({"x": round(cx, 3), "y": round(cy, 3), "where": where(cx, cy),
                              "radius_px": round(k * math.sqrt(a / math.pi), 1), "depth": round(peak, 4),
                              "mean": round(float(vals.mean()), 4)})
        found.sort(key=lambda s: -s["radius_px"] ** 2 * abs(s["depth"]))
        out[name] = found[:max_spots]
    return out


def _superpixel_lum(mosaic: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A Bayer mosaic (NaN where unusable) as its 2x2 mean, with where every one of the four was valid."""
    m = np.asarray(mosaic, np.float32)
    h, w = (m.shape[0] // 2) * 2, (m.shape[1] // 2) * 2
    q = m[:h, :w].reshape(h // 2, 2, w // 2, 2)
    ok = np.isfinite(q).all(axis=(1, 3))
    n = np.isfinite(q).sum(axis=(1, 3))
    lum = np.where(n > 0, np.nansum(q, axis=(1, 3)) / np.maximum(n, 1), 0.0)
    return np.nan_to_num(lum).astype(np.float32), ok


# ============================================================================ deep-sky: the inventory
def _alternatives(row: dict) -> list[tuple[str, float]]:
    out = []
    for a in (row.get("flat_alternatives") or "").split("; "):
        head, _, tail = a.rpartition(" (")
        try:
            out.append((head, float(tail.rstrip(")"))))
        except ValueError:
            continue
    return out


def plan_check(row: dict, sets_by_id: dict, night: str) -> list[dict]:
    """Findings for one light group's calibration plan row (astrocore.inventory.plan_group's),
    against the night. `sets_by_id`: calibration set id -> CalSet (or a dict with date, source,
    files)."""
    g = row.get("group", "")
    flat = row.get("flat") or "none"
    out: list[dict] = []
    if flat == "none":
        out.append({"kind": "no_flat", "level": "warning", "group": g,
                    "message": f"{g}: no flat: vignetting and dust will not be corrected"})
        return out
    fs = sets_by_id.get(flat)
    date = getattr(fs, "date", None) if fs is not None and not isinstance(fs, dict) else (fs or {}).get("date")
    source = getattr(fs, "source", None) if fs is not None and not isinstance(fs, dict) else (fs or {}).get("source")
    days = days_between(date, night)
    try:
        score = float(row.get("flat_score") or "nan")
    except ValueError:
        score = float("nan")
    alts = _alternatives(row)
    none_score = next((s for n, s in alts if n == "no flat"), None)
    others = [(n, s) for n, s in alts if n != "no flat"]
    base = {"group": g, "flat": flat, "flat_date": date or None, "flat_source": source or None,
            "days_from_lights": days, "flat_score": None if math.isnan(score) else score}
    if source != "session" and days is not None and days > 0:
        level = "warning" if days > FLAT_AGE_WARN_DAYS else "info"
        out.append({**base, "kind": "flat_age", "level": level,
                    "message": f"{g}: the flat {flat} was shot {days:.0f} days from the lights"
                               + ("; dust moves when the camera is taken off or a filter is changed, "
                                  "so check the stack for dark or bright spots" if level == "warning" else "")})
    if none_score is not None and math.isfinite(score) and none_score <= score:
        out.append({**base, "kind": "flat_no_better_than_none", "level": "warning", "no_flat_score": none_score,
                    "message": f"{g}: the lights' background fits no flat at all as well as {flat} "
                               f"({none_score:.4f} vs {score:.4f}): wrong optics, spacing or flat?"})
    if others and math.isfinite(score):
        best_name, best = min(others, key=lambda t: t[1])
        if best < score * (1 - BETTER_FIT):
            bs = sets_by_id.get(best_name)
            bdate = getattr(bs, "date", None) if bs is not None and not isinstance(bs, dict) else (bs or {}).get("date")
            bdays = days_between(bdate, night)
            out.append({**base, "kind": "better_flat", "level": "info", "better_flat": best_name,
                        "better_score": best, "better_days_from_lights": bdays,
                        "message": f"{g}: {best_name} fits the lights' vignetting {100 * (1 - best / score):.0f} % "
                                   f"better than {flat} ({best:.4f} vs {score:.4f})"
                                   + (f", but was shot {bdays:.0f} days from the lights" if bdays else "")
                                   + "; to use it, set flat in calibration_plan.csv"})
    return out


# ============================================================================ deep-sky: the stack
def residual_check(pattern: np.ndarray, sky: float, group: str, plan_row: dict | None = None,
                   plan_findings: list[dict] | None = None, exclude: np.ndarray | None = None,
                   **kw) -> tuple[list[dict], dict]:
    """Dust the flat did not correct, from the fixed sensor pattern (stack.measure_pattern: a Bayer
    mosaic in the frames' ADU, NaN where unusable) and the frames' sky level (ADU above black).
    `plan_row` / `plan_findings`: the group's calibration plan row and its plan_check findings, so
    a finding names the flat, its age and a better-fitting flat. `exclude`: where not to look (bright_mask), at the 2x2
    resolution. Returns (findings, spots)."""
    if pattern is None or not (sky and math.isfinite(sky) and sky > 0):
        return [], {}
    lum, ok = _superpixel_lum(pattern)
    if exclude is not None and exclude.shape == ok.shape:
        ok &= ~exclude
    sp = spots(lum / float(sky), ok, **kw)
    flat = (plan_row or {}).get("flat") or "none"
    age = next((f for f in plan_findings or [] if f["kind"] == "flat_age"), None)
    better = next((f for f in plan_findings or [] if f["kind"] == "better_flat"), None)
    tail = ""
    if flat != "none":
        tail = f"; flat {flat}"
        if age and age.get("days_from_lights"):
            tail += f", shot {age['days_from_lights']:.0f} days from the lights"
    if better:
        tail += f"; {better['better_flat']} fits the vignetting better"
    out = []
    shape = list(lum.shape)
    if sp.get("dark"):
        what = "that the flat does not cover" if flat != "none" else "(there is no flat)"
        out.append({"kind": "dust_uncovered", "level": "warning", "group": group, "flat": flat,
                    "spots": sp["dark"], "map_shape": shape,
                    "message": f"{group}: {len(sp['dark'])} dust shadow(s) {places(sp['dark'])} {what}, up to "
                               f"{-100 * min(s['depth'] for s in sp['dark']):.1f} % deep{tail}",
                    "items": [f"{s['where']}: {2 * s['radius_px'] * 2:.0f} px across, "
                              f"{-100 * s['depth']:.1f} % darker" for s in sp["dark"]]})
    if sp.get("bright") and flat != "none":
        out.append({"kind": "flat_dust_extra", "level": "warning", "group": group, "flat": flat,
                    "spots": sp["bright"], "map_shape": shape,
                    "message": f"{group}: {len(sp['bright'])} bright spot(s) {places(sp['bright'])}, up to "
                               f"{100 * max(s['depth'] for s in sp['bright']):.1f} %: the flat carries dust the lights "
                               f"no longer have{tail}",
                    "items": [f"{s['where']}: {2 * s['radius_px'] * 2:.0f} px across, "
                              f"{100 * s['depth']:.1f} % brighter" for s in sp["bright"]]})
    if not out:
        out.append({"kind": "dust_ok", "level": "info", "group": group, "flat": flat,
                    "message": f"{group}: no dust shadows left after the flat ({flat})"
                               if flat != "none" else f"{group}: no dust shadows found"})
    return out, sp


def residual_picture(pattern: np.ndarray, sky: float, sp: dict, path, width: int = 900) -> str | None:
    """calibration_check.jpg: the fixed pattern as a share of the sky (grey 0, dark = darker), with the
    spots ringed (red: dust shadows, cyan: the flat's dust)."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    lum, ok = _superpixel_lum(pattern)
    rel = np.where(ok, lum / float(sky), 0)
    f = max(1, int(math.ceil(rel.shape[1] / width)))
    h, w = (rel.shape[0] // f) * f, (rel.shape[1] // f) * f
    small = rel[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))
    span = max(0.03, 4 * float(sp.get("threshold") or 0.01))
    g = np.clip(0.5 + small / (2 * span), 0, 1)
    im = Image.fromarray((g * 255).astype(np.uint8)).convert("RGB")
    d = ImageDraw.Draw(im)
    for name, col in (("dark", (255, 60, 60)), ("bright", (60, 220, 255))):
        for s in sp.get(name, []):
            x, y, r = s["x"] * im.width, s["y"] * im.height, max(4, 1.6 * s["radius_px"] / f)
            d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=2)
    im.save(path, quality=90)
    return str(path)


# ============================================================================ any master flat
def flat_check(flat: np.ndarray, *, group: str = "", flat_name: str = "", flat_date=None, lights_date=None,
               same_session: bool | None = None, days: float | None = None, bayer_mosaic: bool = False,
               unusable: float | None = None, **kw) -> list[dict]:
    """A master flat (about 1 where lit; a Bayer mosaic with bayer_mosaic=True, or mono, or H x W x C)
    on its own: its dust spots (dips against its own smooth vignetting) and its age against the
    lights. `same_session` / `days` when the caller knows them (the video flats' match), else from
    flat_date and lights_date. A flat from another session that carries dust is a warning: the dust
    may have moved since. `unusable`: the value a master flat holds where its field was unusable
    (the video flats' 1.0), left out."""
    a = np.asarray(flat, np.float32)
    if unusable is not None:
        a = np.where(a == np.float32(unusable), np.nan, a)
    if a.ndim == 3:
        a = a.mean(axis=2)
    if bayer_mosaic:
        a, ok = _superpixel_lum(a)
    else:
        ok = np.isfinite(a)
    ok &= a > 0.05
    from scipy import ndimage
    edge = int(max(2, a.shape[1] / 60))
    ok = ndimage.uniform_filter(ok.astype(np.float32), 2 * edge + 1, mode="nearest") > 0.999   # off the circle's edge
    if days is None:
        days = days_between(flat_date, lights_date)
    if same_session is None:
        same_session = days is not None and days == 0
    full_w = a.shape[1]
    k = max(1, int(math.ceil(full_w / WORK_WIDTH)))
    if k > 1:
        a, ok = _block(a, ok, k)
    with np.errstate(invalid="ignore", divide="ignore"):
        sm = np.exp(vignetting_model(np.log(np.maximum(a, 1e-3)), ok))
        rel = np.where(ok & (sm > 0), a / np.maximum(sm, 1e-6) - 1, 0)
    sp = spots(rel, ok, **kw)
    for s in sp.get("dark", []):
        s["radius_px"] = round(s["radius_px"] * k, 1)
    dark = sp.get("dark", [])
    label = f"{group}: " if group else ""
    name = flat_name or "the flat"
    base = {"group": group, "flat": flat_name or None, "days_from_lights": days, "same_session": same_session,
            "spots": dark, "map_shape": [a.shape[0] * k, a.shape[1] * k]}
    if dark:
        old = not same_session
        msg = (f"{label}{name} carries {len(dark)} dust spot(s) {places(dark)}, up to "
               f"{-100 * min(s['depth'] for s in dark):.1f} % deep")
        if old:
            msg += (", and is from another session" + (f" ({days:.0f} days from the lights)" if days else "")
                    + ": if the camera was taken off or the filter changed since, the dust no longer lines up "
                      "(dark or bright spots in the result)")
        return [{**base, "kind": "flat_dust", "level": "warning" if old else "info", "message": msg,
                 "items": [f"{s['where']}: {2 * s['radius_px'] * (2 if bayer_mosaic else 1):.0f} px across, "
                           f"{-100 * s['depth']:.1f} % darker" for s in dark]}]
    out = [{**base, "kind": "flat_clean", "level": "info", "message": f"{label}{name} carries no dust spots"}]
    if not same_session and days:
        out.append({**base, "kind": "flat_age", "level": "warning" if days > FLAT_AGE_WARN_DAYS else "info",
                    "message": f"{label}{name} is from another session, {days:.0f} days from the lights"})
    return out


# ============================================================================ reporting
def warnings(findings: list[dict]) -> list[tuple[str, list[str] | None]]:
    """(message, items) for each warning among the findings."""
    return [(f["message"], f.get("items")) for f in findings if f.get("level") == "warning"]


def count(findings: list[dict]) -> int:
    return sum(f.get("level") == "warning" for f in findings)


def bright_mask(stack: np.ndarray, valid: np.ndarray | None, sky: float, drift_px: float,
                above: float = 0.5, min_radius: float = DUST_MIN_RADIUS) -> np.ndarray | None:
    """Where the fixed pattern can't be trusted: bright extended objects (a nebula's core, a large
    galaxy), at least `above` x the sky brighter than the sky, grown by the frames' drift. The
    pattern is what stays put on the sensor once the sky is taken away; where the sky is steep and
    bright, a small error in registering or scaling the frames leaves a residue that drifts with the
    frames and can look like a dust shadow. `stack`: the stack (reference coordinates, which are the
    reference frame's sensor coordinates), full resolution; `drift_px` in the pattern's 2x2 pixels.
    Returns a mask at the pattern's 2x2 resolution (True = left out), or None."""
    from scipy import ndimage
    if stack is None or not (sky and sky > 0):
        return None
    img = np.asarray(stack, np.float32)
    lum = img.mean(axis=2) if img.ndim == 3 else img
    h, w = (lum.shape[0] // 2) * 2, (lum.shape[1] // 2) * 2
    lum = lum[:h, :w].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))
    ok = np.ones(lum.shape, bool) if valid is None else \
        np.asarray(valid, bool)[:h, :w].reshape(h // 2, 2, w // 2, 2).all(axis=(1, 3))
    if not ok.any():
        return None
    base = float(np.median(lum[ok]))
    sm = ndimage.uniform_filter(np.where(ok, lum, base), 5)
    hot = ok & (sm - base > above * sky)
    lab, n = ndimage.label(hot)
    if not n:
        return np.zeros(lum.shape, bool)
    area = ndimage.sum(hot, lab, np.arange(1, n + 1))
    big = np.isin(lab, 1 + np.nonzero(area >= math.pi * (min_radius * lum.shape[1]) ** 2)[0])
    grow = int(math.ceil(max(2.0, drift_px + 2)))
    return ndimage.binary_dilation(big, iterations=grow) if big.any() else big


# ============================================================================ the stack stage, for the tools
def _plan_row(night_out, group: str) -> tuple[dict | None, dict, str]:
    """The group's calibration_plan.csv row, the night's calibration sets (id -> dict) and the night."""
    import csv
    import json
    from pathlib import Path
    night_out = Path(night_out)
    row, sets, night = None, {}, ""
    try:
        with open(night_out / "calibration_plan.csv", newline="", encoding="utf-8") as fh:
            row = next((r for r in csv.DictReader(fh) if r.get("group") == group), None)
    except OSError:
        pass
    try:
        sets = {s["id"]: s for s in json.loads((night_out / "calibration_sets.json").read_text(encoding="utf-8"))["sets"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        night = json.loads((night_out / "summary.json").read_text(encoding="utf-8")).get("night") or ""
    except (OSError, ValueError):
        pass
    return row, sets, night


def stack_check(night_out, group: str, pattern: np.ndarray | None, frames: list[dict], picture,
                pattern_info: dict | None = None, rep=None, stack: np.ndarray | None = None,
                valid: np.ndarray | None = None) -> list[dict]:
    """The stack stage's calibration check for one light group (deepskyproc's and cometproc's):
    the plan's findings again (the plan may have been edited since the inventory) and the dust left
    in the fixed sensor pattern (residual_check), with calibration_check.jpg at `picture` when a
    pattern was measured. `frames`: the stacked frames ({"bg": per-colour sky in ADU, "m" or
    "m_star": the frame's registration}). `stack` / `valid`: the group's stack, so that bright
    extended objects are left out of the search (bright_mask).
    Warnings go to `rep` (Reporter.warning with items). Returns the findings."""
    row, sets, night = _plan_row(night_out, group)
    found = plan_check(row, sets, night) if row else []
    found = [f for f in found if f["kind"] in ("flat_age", "better_flat")]
    if pattern is None:
        why = (pattern_info or {}).get("reason") or "no fixed pattern measured"
        found.append({"kind": "dust_not_checked", "level": "info", "group": group,
                      "message": f"{group}: dust not checked against the lights ({why}; dithering lets the "
                                 "stack measure what stays put on the sensor)"})
    else:
        bgs = [float(np.mean(f["bg"])) for f in frames if f.get("bg") is not None]
        sky = float(np.median(bgs)) if bgs else 0.0
        offs = np.array([[m[0][2], m[1][2]] for f in frames if (m := f.get("m") or f.get("m_star")) is not None])
        drift = float(np.ptp(offs, axis=0).max()) if len(offs) > 1 else 0.0
        excl = bright_mask(stack, valid, sky, drift / 2)        # the drift in the pattern's 2x2 pixels
        res, sp = residual_check(pattern, sky, group, row, found, exclude=excl)
        if excl is not None and excl.any():
            for f in res:
                f["left_out_share"] = round(float(excl.mean()), 4)
        found += res
        if sp and (sp.get("dark") or sp.get("bright")) and picture is not None:
            try:
                p = residual_picture(pattern, sky, sp, picture)
                for f in res:
                    if f["kind"] in ("dust_uncovered", "flat_dust_extra") and p:
                        f["picture"] = p
            except Exception:  # noqa: BLE001  (the picture is a help, not a result)
                pass
    if rep is not None:
        for f in found:
            if f["level"] == "warning" and f["kind"] != "flat_age":   # the age was warned at the inventory
                rep.warning(f["message"], items=f.get("items"))
            elif f["kind"] in ("better_flat", "dust_ok", "dust_not_checked"):
                rep.info(f["message"])
    return found
