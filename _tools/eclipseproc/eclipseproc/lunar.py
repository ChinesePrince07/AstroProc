"""Stage 3 for a lunar eclipse: the HDR Moon.

During a lunar eclipse the sunlit part of the Moon is hundreds to thousands of
times brighter than the part in Earth's umbra (and during totality the whole
Moon is that dim). A bracket of exposures covers both; this stage merges each
bracket into one high-dynamic-range picture where the lit part and the
shadowed, reddish part show together.

1. measure   every Moon frame: calibrated, the Moon's limb fitted (the lit part
             lies inside the Moon's circle; the shadow's edge is a much larger,
             soft circle and is ignored). Frames are grouped into setups by the
             Moon's size (a lens and a telescope on the same night), and within a
             setup into moments: frames taken within `lunar.bracket_gap_s` of
             each other (a bracket).
2. merge     each moment: frames aligned on the Moon's centre, merged per unit
             exposure (exposure x ISO), each pixel weighted by its photons and
             left out where saturated.
3. render    one tone curve per moment that keeps both ends: the lit part near
             white, the deepest shadow at `lunar.shadow_level` of it; colours
             white-balanced on the sunlit Moon (so the umbra's red shows as it
             is). `natural` and `enhanced` (more colour, fine detail brought out).

Outputs in <session>/lunar/:
  moments/NNN_HHMMSS.jpg       every moment, natural look (camera clock in the name)
  moments/NNN.npz              its linear radiance (scaled down) for the composite
                               and timelapse
  moon_partial_*.tif/.jpg      the partial phase with the umbra over about
                               `lunar.partial_coverage` of the Moon, natural and enhanced
  moon_totality_*.tif/.jpg     mid-totality (if photographed)
  *_linear.tif                 linear radiance of those (32-bit float)
  report.json                  setups, moments (time, frames, centre, radius,
                               shadow coverage and direction), picks, each
                               frame's Moon radius (frame_radii)
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import cv2
import numpy as np

from astrocore import disks
from . import imaging as im
from .composite import _cam_time
from astrocore.events import Reporter
from .sessions import resolve_calibration
from .workers import pool as worker_pool

STORE_R = 300          # Moon radius (px) of the radiance kept for the composite and timelapse


# --------------------------------------------------------------------------- 1. measure

def _measure(args) -> dict:
    from .hdr import load_calibrated
    row, cal, r_fixed, r_range = args
    name = Path(row["path"]).name
    try:
        img, (sat, outside), meta = load_calibrated(row["path"], int(row["iso"]), float(row["exposure_s"]), cal,
                                                    split=True)
    except Exception as e:  # noqa: BLE001 - an unreadable frame is left out
        return {"name": name, "ok": False, "note": f"read error {e}"}
    sp = im.superpixel_rgb(img, meta["cfa"])
    lum = im.luminance(sp)
    sat_sp = im.mask_to_rgb_grid(sat, full=False)
    lum_m = np.where(sat_sp, max(float(lum.max()), 1.0), lum)       # saturated: bright (good for the limb)
    f = {"ok": False}
    for smooth in (1.0, 2.0, 3.5):
        if r_fixed:
            f = disks.fit_discs(lum_m, r_sun=r_fixed / 2, moon_ratio=1.0, smooth=smooth)
        else:
            f = disks.fit_discs(lum_m, r_sun_range=(r_range[0] / 2, r_range[1] / 2), moon_ratio=1.0, smooth=smooth)
        if f["ok"]:
            break
    if not f["ok"]:
        return {"name": name, "ok": False, "note": f.get("reason", "no Moon found")}
    s = f["sun"]                                  # (the Moon's limb: the lit part lies inside it)
    out = {"name": name, "ok": True, "path": row["path"], "iso": int(row["iso"]), "exp": float(row["exposure_s"]),
           "cam": row["_cam"].isoformat(), "c": [2 * s["cx"] + 0.5, 2 * s["cy"] + 0.5], "r": 2 * s["r"],
           "span": float(s["span_deg"]), "sat_frac": float(sat_sp.mean())}
    if not r_fixed:                               # the first pass: the limb precisely, for the image scale
        try:
            lc = disks.limb_circle(lum, s["cx"], s["cy"], s["r"])
        except Exception:  # noqa: BLE001 - only a measurement
            lc = None
        if lc and lc["r"] > 0:
            out.update(r_limb=2 * lc["r"], limb_span=lc["span_deg"], limb_rms=lc["rms"] / lc["r"])
    return out


def _path_of(x: dict, cand: list[dict]) -> str:
    return x.get("path") or next(r["path"] for r in cand if Path(r["path"]).name == x["name"])


def _setups(meas: list[dict]) -> list[list[dict]]:
    """Frames grouped by the Moon's size (different lenses or telescopes)."""
    ok = sorted((x for x in meas if x["ok"]), key=lambda x: x["r"])
    groups, cur = [], []
    for x in ok:
        if cur and x["r"] > 1.15 * cur[-1]["r"]:
            groups.append(cur)
            cur = []
        cur.append(x)
    if cur:
        groups.append(cur)
    return groups


def _moments(frames: list[dict], gap_s: float, max_s: float) -> list[list[dict]]:
    frames = sorted(frames, key=lambda x: x["cam"])
    out, cur = [], []
    for x in frames:
        t = _cam_time(x["cam"])
        if cur and ((t - _cam_time(cur[-1]["cam"])).total_seconds() > gap_s
                    or (t - _cam_time(cur[0]["cam"])).total_seconds() > max_s):
            out.append(cur)
            cur = []
        cur.append(x)
    if cur:
        out.append(cur)
    return out


# --------------------------------------------------------------------------- 2. merge

def _hat(lv: np.ndarray) -> np.ndarray:
    """Weight of a raw level (0 black .. 1 clipping): trusted mid-range, none near clipping."""
    hi = np.clip((0.95 - lv) / 0.12, 0, 1)
    lo = np.clip(lv / 0.02, 0.05, 1)
    return hi * lo


def merge_moment(frames: list[dict], cal, full: bool, half: int, r_out: float) -> dict:
    """Aligned, merged radiance (per second at ISO 100) of one moment, cropped around the Moon."""
    from .hdr import load_calibrated
    num = den = None
    any_val = None
    ref = next((x for x in sorted(frames, key=lambda y: -y["span"] if y.get("c") else 1e9) if x.get("c")), None)
    if ref is None:
        raise ValueError("no frame with the Moon's position in this moment")
    ref_lum = None
    order = sorted((x for x in frames if x.get("c")), key=lambda y: y["exp"] * y["iso"]) + \
        [x for x in frames if not x.get("c")]
    for x in order:
        img, (sat, outside), meta, lv = load_calibrated(x["path"], x["iso"], x["exp"], cal, split=True, level=True)
        if not x.get("c"):
            # the Moon's limb was not found (a thin sliver): match its image to the
            # best-fitted frame of this moment instead
            x = dict(x, c=_match_position(img, meta, ref, ref_lum), r=ref["r"])
            if x["c"] is None:
                continue
        # work on a crop around the Moon (even offsets keep the colour filter pattern)
        H, W = img.shape[:2]
        mg = 1.35 * x["r"] + 6
        x0 = max(0, int(x["c"][0] - mg)) & ~1
        y0 = max(0, int(x["c"][1] - mg)) & ~1
        x1, y1 = min(W, int(x["c"][0] + mg) + 2), min(H, int(x["c"][1] + mg) + 2)
        img, sat, lv = img[y0:y1, x0:x1], sat[y0:y1, x0:x1], lv[y0:y1, x0:x1]
        if full:
            rgb = im.demosaic_bilinear(img, meta["cfa"])
            lv3 = im.demosaic_bilinear(lv.astype(np.float32), meta["cfa"])
            satm = im.mask_to_rgb_grid(sat, full=True)
            sc = 1.0
        else:
            rgb = im.superpixel_rgb(img, meta["cfa"])
            lv3 = im.superpixel_rgb(lv.astype(np.float32), meta["cfa"])
            satm = im.mask_to_rgb_grid(sat, full=False)
            sc = 0.5
        e = x["exp"] * x["iso"] / 100.0
        rgb = rgb / e
        if x is ref:
            ref_lum = (im.luminance(im.superpixel_rgb(img, meta["cfa"])) / e, x0, y0)   # (the crop)
        cx = (x["c"][0] - x0) * sc - 0.5 * (1 - sc)
        cy = (x["c"][1] - y0) * sc - 0.5 * (1 - sc)
        k = r_out / (x["r"] * sc)                                 # (same setup: ~1)
        m = np.array([[1 / k, 0, cx - half / k], [0, 1 / k, cy - half / k]], np.float32)
        warp = lambda a, interp=cv2.INTER_LINEAR: cv2.warpAffine(  # noqa: E731
            a, m, (2 * half, 2 * half), flags=interp | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT)  # noqa: B023 (used in this iteration)
        rgb_w = warp(rgb.astype(np.float32))
        lv_w = warp(lv3.astype(np.float32))
        sat_w = warp((satm if satm.ndim == 2 else satm.any(-1)).astype(np.float32)) > 0.01
        w = _hat(lv_w.max(-1)) * e
        w[sat_w] = 0.0
        w = w[..., None]
        num = rgb_w * w if num is None else num + rgb_w * w
        den = w if den is None else den + w
        if any_val is None:
            any_val = rgb_w                                      # shortest exposure: fallback where all clip
    rad = np.where(den > 1e-12, num / np.maximum(den, 1e-12), any_val)
    return {"rad": _despeckle(rad.astype(np.float32)), "centre": (half, half), "r": r_out}


def _despeckle(rad: np.ndarray) -> np.ndarray:
    """Isolated outlier pixels (hot pixels without a matching dark, cosmic rays) replaced
    by their neighbourhood's median."""
    out = rad.copy()
    for k in range(rad.shape[2]):
        ch = rad[..., k]
        med = cv2.medianBlur(ch, 5)
        d = ch - med
        s = 1.4826 * float(np.median(np.abs(d))) + 1e-12
        bad = np.abs(d) > 8 * s + 0.15 * np.abs(med)
        out[..., k] = np.where(bad, med, ch)
    return out


def _match_position(img, meta, ref: dict, ref_lum) -> list | None:
    """The Moon's centre (full-resolution px) in a frame whose limb was not found, by
    phase correlation with the moment's reference frame (log brightness, so a short and
    a long exposure of the same sliver line up)."""
    if ref_lum is None:
        return None
    rl, x0, y0 = ref_lum
    lum = im.luminance(im.superpixel_rgb(img, meta["cfa"]))
    h, w = rl.shape
    sx0, sy0 = x0 // 2, y0 // 2
    cur = lum[sy0:sy0 + h, sx0:sx0 + w]
    if cur.shape != rl.shape:
        return None

    def prep(a):
        a = np.log1p(np.clip(a, 0, None) / (float(np.percentile(a, 50)) + 1e-9))
        return (a * cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)).astype(np.float32)
    (dx, dy), resp = cv2.phaseCorrelate(prep(rl), prep(cur))
    if resp < 0.05:
        return None
    return [ref["c"][0] + 2 * dx, ref["c"][1] + 2 * dy]


def _merge_job(args) -> dict:
    """Merge one moment; keep a scaled-down copy (radius <= STORE_R) in memory and on disk."""
    idx, frames, cal, full, store_dir = args
    r_full = float(np.median([x["r"] for x in frames if x.get("c")]))
    r_out = r_full if full else r_full / 2
    half = int(math.ceil(1.25 * r_out))
    rad = merge_moment(frames, cal, full, half, r_out)["rad"]
    k = min(1.0, STORE_R / r_out)
    small = cv2.resize(rad, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else rad
    hs = small.shape[0] / 2
    scale = float(max(small.max(), 1e-12))
    np.savez_compressed(Path(store_dir) / f"{idx:03d}.npz", rad=(small / scale).astype(np.float16),
                        scale=np.array(scale), centre=np.array([hs, hs]), r=np.array(r_out * k))
    return {"idx": idx, "small": small.astype(np.float32), "c": (hs, hs), "r": r_out * k, "r_out": r_out}


def load_store(path) -> dict:
    """A moment's stored radiance: {"rad", "centre", "r"}."""
    with np.load(path) as z:      # closed at once: Windows can't move or delete an open file
        return {"rad": z["rad"].astype(np.float32) * float(z["scale"]), "centre": tuple(z["centre"]),
                "r": float(z["r"])}


def moment_levels(rad: np.ndarray, centre, r: float) -> tuple[float, float]:
    """Brightest (99.5%) and darkest (2%) level on the Moon's disc."""
    lum = im.luminance(rad)
    yy, xx = np.indices(lum.shape, dtype=np.float32)
    disc = np.hypot(xx - centre[0], yy - centre[1]) < 0.97 * r
    v = lum[disc] if disc.sum() > 50 else lum.ravel()
    return float(np.percentile(v, 99.5)), float(np.percentile(v, 2))


def measure_shadow(rad: np.ndarray, centre, r: float, sunlit: float) -> dict:
    """How much of the Moon is in Earth's umbra (darker than 1/30 of the sunlit Moon,
    `sunlit`), and in which direction (image angle, degrees, x right / y up) it lies
    from the Moon's centre."""
    lum = im.luminance(rad)
    h, w = lum.shape
    yy, xx = np.indices((h, w), dtype=np.float32)
    dx, dy = xx - centre[0], yy - centre[1]
    disc = np.hypot(dx, dy) < 0.97 * r
    if disc.sum() < 50:
        return {"coverage": None, "dir_deg": None}
    dark = disc & (lum < sunlit / 30.0)
    cov = float(dark.sum() / disc.sum())
    d = None
    if 0.02 < cov < 0.98:
        wgt = np.clip(1 - lum / (sunlit / 3), 0, 1) * disc       # darker counts more
        sx, sy = float((wgt * dx).sum()), float((wgt * dy).sum())
        if math.hypot(sx, sy) > 0:
            d = math.degrees(math.atan2(-sy, sx))
    return {"coverage": round(cov, 4), "dir_deg": None if d is None else round(d, 2)}


# --------------------------------------------------------------------------- 3. render

def white_balance(moments: list[dict]) -> np.ndarray:
    """Gains that make the sunlit Moon neutral (from moments with plenty of it)."""
    acc = []
    for m in moments:
        rad, h, r = m["rad"], m["half"], m["r_out"]
        lum = im.luminance(rad)
        yy, xx = np.indices(lum.shape, dtype=np.float32)
        disc = np.hypot(xx - h, yy - h) < 0.95 * r
        if not disc.any():
            continue
        hi = np.percentile(lum[disc], 99.5)
        lit = disc & (lum > 0.3 * hi) & (lum < 0.98 * hi)
        if lit.sum() > 100:
            acc.append(np.median(rad[lit], axis=0))
    if not acc:
        return np.ones(3, np.float32)
    c = np.median(np.array(acc), axis=0)
    g = c[1] / np.maximum(c, 1e-12)
    return (g / g[1]).astype(np.float32)


def tone(rad: np.ndarray, centre, r: float, wb: np.ndarray, shadow_level: float = 0.18,
         saturation: float = 1.25, detail: float = 0.0, hi: float | None = None, lo: float | None = None) -> np.ndarray:
    """Display RGB 0..1 of a Moon radiance image: lit part near white, the deepest
    shadow at `shadow_level`, one power curve between (keeps the order of brightness)."""
    x = rad * wb
    lum = im.luminance(x)
    h, w = lum.shape
    yy, xx = np.indices((h, w), dtype=np.float32)
    dd = np.hypot(xx - centre[0], yy - centre[1])
    disc = dd < 0.97 * r
    v = lum[disc] if disc.any() else lum.ravel()
    hi = hi if hi is not None else float(np.percentile(v, 99.5))
    lo = lo if lo is not None else float(np.percentile(v, 2))
    ratio = max(hi, 1e-12) / max(lo, 1e-12)
    g = 1 / 2.2
    if ratio > 1 / shadow_level ** 2.2:                  # more range than a plain display gamma can show
        g = math.log(shadow_level) / math.log(1 / ratio)
    g = float(np.clip(g, 0.12, 1 / 2.2))
    y = np.clip(lum / max(hi, 1e-12), 0, None) ** g
    if detail > 0:
        ly = np.log(np.maximum(y, 1e-4))
        y = np.exp(ly + detail * (ly - cv2.GaussianBlur(ly, (0, 0), max(1.5, 0.01 * r))))
    chroma = x / np.maximum(lum, 1e-12)[..., None]
    chroma = 1 + saturation * (chroma - 1)
    out = np.clip(y, 0, 1.2)[..., None] * chroma
    a = np.clip((r + 1.5 - dd) / 2.0, 0, 1)[..., None]           # sky black, soft limb
    return np.clip(out * a, 0, 1).astype(np.float32)


# --------------------------------------------------------------------------- driver

def _measure_frames(cal, cand, rep, workers):
    """Step 1: the Moon's radius per setup (searched), then every frame measured with it fixed."""
    # ---- 1. measure: Moon radius per setup first (searched), then every frame with it fixed
    rep.info(f"lunar: finding the Moon in {len(cand)} frames")
    with worker_pool(max_workers=workers) as pool:
        meas = list(pool.map(_measure, [(r, cal, None, (8.0, 4000.0)) for r in cand]))
    by_name = {r["path"]: r for r in cand}
    setups = _setups(meas)
    n_ok = sum(x["ok"] for x in meas)
    big = [g for g in setups if len(g) >= max(3, 0.05 * n_ok)] or setups
    r_sets = []
    for g in big:
        full_disc = [x["r"] for x in g if x["span"] >= 200]
        r_sets.append(float(np.median(full_disc or [x["r"] for x in g])))
    # every frame (also those not found at first, or with an odd size) gets the radius of its
    # setup: its own size when that is clear, else the setup of the frame nearest in time
    fitted = [(x, int(np.argmin([abs(math.log(x["r"] / r)) for r in r_sets]))) for x in meas
              if x["ok"] and min(abs(math.log(x["r"] / r)) for r in r_sets) < math.log(1.15)]
    times = [(_cam_time(x["cam"]), si) for x, si in fitted]
    assign = {}
    for x in meas:
        hit = [si for y, si in fitted if y is x]
        if hit:
            assign[x["name"]] = hit[0]
        elif times:
            t = _cam_time(by_name[_path_of(x, cand)]["_cam"].isoformat())
            assign[x["name"]] = min(times, key=lambda ts: abs((ts[0] - t).total_seconds()))[1]
    jobs1 = [(by_name[_path_of(x, cand)], cal, r_sets[assign[x["name"]]], None) for x in meas if x["name"] in assign]
    with worker_pool(max_workers=workers) as pool:
        again = list(pool.map(_measure, jobs1))
    final = []
    for x in again:
        x["setup"] = assign[x["name"]]
        if x["ok"]:
            final.append(x)
        else:                     # kept: aligned by matching its image within its moment
            row = by_name[_path_of(x, cand)]
            final.append({"name": x["name"], "ok": False, "path": row["path"], "iso": int(row["iso"]),
                          "exp": float(row["exposure_s"]), "cam": row["_cam"].isoformat(), "c": None,
                          "r": r_sets[x["setup"]], "span": 0.0, "setup": x["setup"]})
    for si, r_set in enumerate(r_sets):
        rep.info(f"lunar: setup {si + 1}: Moon radius {r_set:.1f} px, {sum(x['setup'] == si for x in final)} frames")
    lost = [x["name"] for x in again if not x["ok"]]
    if lost:
        rep.info(f"lunar: the Moon's limb was not found in {len(lost)} frame(s) (thin slivers?); they are "
                 f"aligned by matching their image within their bracket: {', '.join(lost[:8])}")
    return final, fitted, meas


def _merge_moments(cal, final, full, hs, ls, out, rep, workers):
    """Step 2: the frames merged into moments; the sunlit Moon's level per setup."""
    from .render import write_jpeg
    # ---- 2. moments and merging
    moments = []
    for si in sorted({x["setup"] for x in final}):
        for grp in _moments([x for x in final if x["setup"] == si], float(ls["bracket_gap_s"]),
                            float(ls["max_bracket_s"])):
            if any(x.get("c") for x in grp):
                moments.append({"setup": si, "frames": grp})
    moments.sort(key=lambda m: m["frames"][0]["cam"])
    rep.info(f"lunar: {len(moments)} moments (brackets) to merge")
    jobs = [(i, m["frames"], cal, full, str(out / "moments")) for i, m in enumerate(moments)]
    merged = {}
    with worker_pool(max_workers=max(1, min(workers, 3))) as pool:
        for k, res in enumerate(pool.map(_merge_job, jobs)):
            merged[res["idx"]] = res
            rep.progress(k + 1, len(jobs), "merged", every_s=2)
    # the sunlit Moon's level per setup (the brightest moments), for the shadow measure
    lev = {i: moment_levels(merged[i]["small"], merged[i]["c"], merged[i]["r"]) for i in merged}
    sunlit = {}
    for si in {m["setup"] for m in moments}:
        his = [lev[i][0] for i, m in enumerate(moments) if m["setup"] == si]
        sunlit[si] = float(np.percentile(his, 90))
    shadow = {i: measure_shadow(merged[i]["small"], merged[i]["c"], merged[i]["r"], sunlit[moments[i]["setup"]])
              for i in merged}
    wb = white_balance([{"rad": merged[i]["small"], "half": merged[i]["c"][0], "r_out": merged[i]["r"]}
                        for i in merged if (shadow[i]["coverage"] or 0) < 0.9])
    q = int(hs["jpeg_quality"])
    rep_moments = []
    for i, m in enumerate(moments):
        res = merged[i]
        t0 = min(_cam_time(x["cam"]) for x in m["frames"])
        t1 = max(_cam_time(x["cam"]) for x in m["frames"])
        tm = t0 + (t1 - t0) / 2
        img = tone(res["small"], res["c"], res["r"], wb, float(ls["shadow_level"]), float(ls["saturation"]))
        jpg = out / "moments" / f"{i:03d}_{tm.strftime('%H%M%S')}.jpg"
        write_jpeg(jpg, img, q)
        st = shadow[i]
        rep_moments.append({"idx": i, "setup": m["setup"], "cam_time": tm.isoformat(timespec="seconds"),
                            "frames": [x["name"] for x in m["frames"]],
                            "exposures": sorted({f"{x['exp']:g}s ISO{x['iso']}" for x in m["frames"]}),
                            "radius_px": round(res["r_out"], 2), "coverage": st["coverage"],
                            "shadow_dir_img_deg": st["dir_deg"],
                            "level_rel_sunlit": round(lev[i][0] / sunlit[m["setup"]], 5),
                            "range_stops": round(math.log2(max(lev[i][0], 1e-12) / max(lev[i][1], 1e-12)), 2),
                            "jpeg": str(jpg), "store": str(out / "moments" / f"{i:03d}.npz")})
    return merged, moments, q, rep_moments, wb


def _picks(cal, final, fitted, full, hs, ls, meas, merged, moments, out, q, rep_moments, wb):
    """Step 3: the picks (a partial phase and mid-totality, full pictures); the report."""
    from .render import write_float
    from .render import write_jpeg
    from .render import write_tiff16
    # ---- 3. the picks: a partial phase and mid-totality, full pictures
    images, picks = [], {}

    def pick(name, m_idx):
        m = moments[m_idx]
        r_out = merged[m_idx]["r_out"]
        half = int(math.ceil(1.25 * r_out))
        res = {"rad": merge_moment(m["frames"], cal, full, half, r_out)["rad"]}
        c = (half, half)
        for look, sat, det in (("natural", float(ls["saturation"]), 0.0),
                               ("enhanced", float(ls["enhanced_saturation"]), float(ls["enhanced_detail"]))):
            img = tone(res["rad"], c, r_out, wb, float(ls["shadow_level"]), sat, det)
            stem = out / f"moon_{name}_{look}"
            if hs["outputs"].get("tiff16", True):
                images.append(write_tiff16(stem.with_suffix(".tif"), img))
            if hs["outputs"].get("jpeg", True):
                images.append(write_jpeg(stem.with_suffix(".jpg"), img, q))
        if hs["outputs"].get("float32", False):
            images.append(write_float(out / f"moon_{name}_linear.tif", res["rad"] * wb))
        picks[name] = {"moment": m_idx, "cam_time": rep_moments[m_idx]["cam_time"],
                       "frames": rep_moments[m_idx]["frames"], "coverage": rep_moments[m_idx]["coverage"]}

    cov = [(i, r["coverage"]) for i, r in enumerate(rep_moments) if r["coverage"] is not None]
    # bigger Moon (setup) and more frames win among similar moments
    score = lambda i: (len(moments[i]["frames"]) >= 2, rep_moments[i]["radius_px"])   # noqa: E731
    tot = [i for i, c in cov if c >= 0.985]
    if tot:
        # mid-totality is the darkest (the Moon nearest the shadow's centre): among the
        # darkest moments, the one with most frames and the biggest Moon
        dmin = min(rep_moments[i]["level_rel_sunlit"] for i in tot)
        dark = [i for i in tot if rep_moments[i]["level_rel_sunlit"] <= 1.5 * dmin]
        best = max(dark, key=lambda i: (score(i), -rep_moments[i]["level_rel_sunlit"]))
        pick("totality", best)
    part = [i for i, c in cov if 0.05 < c < 0.985]
    if part:
        target = float(ls["partial_coverage"])
        best = min(part, key=lambda i: (abs(rep_moments[i]["coverage"] - target) > 0.15, not score(i)[0],
                                        -score(i)[1], abs(rep_moments[i]["coverage"] - target)))
        pick("partial", best)

    report = {"status": "ok", "kind": "lunar", "frames_measured": len(meas), "frames_fitted": sum(bool(x.get("c")) for x in final),
              "notes": [f"{x['name']}: {x.get('note')}" for x in meas if not x["ok"]],
              "setups": [{"setup": si, "radius_px": round(float(np.median([x["r"] for x in final if x["setup"] == si])), 2),
                          "frames": sum(x["setup"] == si for x in final)} for si in sorted({x["setup"] for x in final})],
              # each frame's own Moon radius (disks.limb_circle on the first, free fit): its image scale
              # (only frames whose size matched a setup: a fit on something else is left out)
              "frame_radii": [{"frame": x["name"], "cam": x["cam"], "r_px": round(float(x["r_limb"]), 2),
                               "span_deg": x["limb_span"], "limb_rms": round(float(x["limb_rms"]), 5),
                               "sat_frac": round(float(x["sat_frac"]), 5), "exp": x["exp"], "setup": si}
                              for x, si in fitted if x.get("r_limb")],
              "white_balance": [round(float(v), 4) for v in wb], "resolution": "full" if full else "half",
              "moments": rep_moments, "picks": picks,
              "outputs": {"lunar": str(out), "images": [p for p in images if p.lower().endswith((".jpg", ".jpeg"))],
                          "files": images}}
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def run_lunar(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    from .hdr import read_rows
    rep = reporter or Reporter("eclipseproc")
    ls, hs = settings["lunar"], settings["hdr"]
    full = hs["resolution"] == "full"
    out = session_out / "lunar"
    (out / "moments").mkdir(parents=True, exist_ok=True)
    for old in (out / "moments").glob("*"):            # an --overwrite re-run: no stale moments
        if old.suffix.lower() in (".jpg", ".npz"):
            old.unlink()
    rows = read_rows(session_out / "manifest.csv")
    for r in rows:
        r["_cam"] = _cam_time(r.get("timestamp", ""))
    cand = sorted((r for r in rows if r.get("cls") == "lunar" and r["_cam"] is not None), key=lambda r: r["_cam"])
    if not cand:
        rep.warning("lunar: no Moon frames in the manifest; nothing to do")
        return {"status": "nothing"}
    cal_dir = resolve_calibration(session_out)
    if cal_dir is None:
        rep.error("lunar: no calibration; run the calibrate stage first")
        return {"status": "error"}
    cal = (cal_dir, settings["calibrate"]["flat_iso_match"], float(hs["min_flat"]),
           settings["calibrate"]["dark_exposure_tolerance"])
    workers = int(hs["workers"]) or max(1, min(4, (os.cpu_count() or 2) - 1))

    final, fitted, meas = _measure_frames(cal, cand, rep, workers)
    merged, moments, q, rep_moments, wb = _merge_moments(cal, final, full, hs, ls, out, rep, workers)

    report = _picks(cal, final, fitted, full, hs, ls, meas, merged, moments, out, q, rep_moments, wb)
    return report
