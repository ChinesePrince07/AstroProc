"""Stage 4: two stacks of the same frames, one aligned on the stars and one on the comet.

* stars/: every frame mapped by its star alignment. Each frame's comet (a circle
  of stack.comet_mask_scale x its coma radius) is left out, so the comet does not
  smear along its path; what is left is a deep, sharp star field.
* comet/: every frame mapped by its comet alignment. The stars found in the star
  stack are left out of each frame (mapped back onto it and grown by
  stack.star_mask_px), and the leave-one-out clipping takes care of the rest, so
  the stars, which move against the comet, vanish and the comet is sharp.

Both use deepskyproc's calibration and its two-pass streaming stack (weighted
mean, then a leave-one-out Student-t clip): saturated pixels of each frame are
left out, so a comet whose centre saturates in long exposures is filled in by the
shorter ones (HDR). Before stacking, the fixed sensor pattern (warm pixels, dark
residue, dust the flat missed) is measured from the lights with each frame's
comet left out, and removed; the dust in it that the flat missed is the
calibration check (astrocore.calcheck: stacks.json's calibration_check and
calibration_check_<group>.jpg).

Both stacks share the reference frame's coordinates: at the reference time the
comet and the stars sit where they are in the stars stack, so the finish stage
can put the two together directly.

With stack.animation, the star-aligned frames (comet included) are also summed in
short runs of consecutive frames at reduced size, for the motion animation.

Outputs in stacks/: stars/ and comet/ (stack_float32.tif, stack.fits, preview.jpg,
maps.npz, report.json), star_mask.npz, animation/ (frames.npz, frames.json),
stacks.json.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import time
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import stack as _dstack
from astrocore import stars as _stars
from astrocore.events import clean, write_json
from astrocore.render import load_npz, previews, write_fits, write_float

_MASKS: dict[str, np.ndarray] = {}


# --------------------------------------------------------------------------- per frame (workers)

def _circle(mask: np.ndarray, x: float, y: float, r: float) -> None:
    h, w = mask.shape
    x0, x1 = max(0, int(x - r)), min(w, int(x + r) + 2)
    y0, y1 = max(0, int(y - r)), min(h, int(y + r) + 2)
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask[y0:y1, x0:x1] |= (xx - x) ** 2 + (yy - y) ** 2 <= r * r


def exclusion(fr: dict, shape: tuple[int, int]) -> np.ndarray | None:
    """Pixels of this frame (sensor coordinates) to leave out: the comet, and/or the stars."""
    ex = None
    for x, y, r in fr.get("excl_circles", []):
        if ex is None:
            ex = np.zeros(shape, bool)
        _circle(ex, x, y, r)
    sm = fr.get("excl_starmask")
    if sm and fr.get("m_star") is not None:
        import cv2
        m = _MASKS.get(sm)
        if m is None:
            _MASKS.clear()
            m = _MASKS[sm] = load_npz(sm)["mask"].astype(np.float32)
        inv = cv2.invertAffineTransform(np.asarray(fr["m_star"], np.float64))
        back = _dstack.warp_mask(m, inv, shape) > 0.25
        ex = back if ex is None else (ex | back)
    return ex


def load_frame(path: str, group: str, cal_dir: str, pattern: str | None, fr: dict):
    """Calibrated mosaic with the usable-pixel mask; the frame's exclusions removed from the mask."""
    mosaic, meta, img, mask = _dstack._load_calibrated(path, group, cal_dir, pattern)
    ex = exclusion(fr, img.shape)
    field = mask if mask is not None else np.ones(img.shape, bool)
    use = field & ~ex if ex is not None else field
    return mosaic, meta, img, field, use


def accumulate(job: dict) -> dict:
    """deepskyproc's two-pass stack over a chunk of frames, with per-frame exclusions
    (left out, not counted as saturated) and, in pass 1, optional animation sums.

    job["rows"] = [y0, y1]: only those output rows are warped and summed (a band, so a large
    sensor's sums fit in memory); the animation sums, from the whole frame, only with the first
    band."""
    import cv2
    full = tuple(job["shape"])
    h, w = full
    y0, y1 = job.get("rows") or (0, h)
    whole = y0 == 0 and y1 == h
    shape = (y1 - y0, w)
    pass2 = job["pass"] == 2
    if pass2:
        p_sw = np.load(job["sw_file"], mmap_mode="r")
        p_swx = np.load(job["swx_file"], mmap_mode="r")
        p_swx2 = np.load(job["swx2_file"], mmap_mode="r")
        p_n = np.load(job["n_file"], mmap_mode="r")
    sdt = np.float64 if job.get("precision", "double") == "double" else np.float32
    sw = np.zeros(shape, np.float32)
    swx = np.zeros(shape + (3,), sdt)
    swx2 = np.zeros(shape + (3,), sdt) if not pass2 else None
    swsat = np.zeros(shape, np.float32) if not pass2 else None
    swcov = np.zeros(shape, np.float32) if not pass2 else None
    swex = np.zeros(shape, np.float32) if not pass2 else None
    ncount = np.zeros(shape, np.uint16) if not pass2 else None
    nrej = np.zeros(shape, np.uint16) if pass2 else None
    ntrail = np.zeros(shape, np.uint16) if (not pass2 and job.get("trail_mask")) else None
    anim = {} if (not pass2 and job.get("anim_scale")) else None
    kappa = job["clip_sigma"]
    t_table = None
    for fr in job["frames"]:
        # the previous frame's arrays go before the next one is read (else two frames are held at once)
        mosaic = img = field = use = sat = src = rgb = cov = unsat = exw = good = None   # noqa: F841
        mosaic, meta, img, field, use = load_frame(fr["path"], fr["group"], job["cal_dir"],
                                                   job["patterns"].get(fr["group"]), fr)
        sat = _dstack.raw_level(mosaic, meta) >= job["sat_level"]
        sat = cv2.dilate(sat.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        rgb = _dstack.demosaic(img, meta["cfa"])
        k = np.float32(fr["k"])
        rgb = (rgb - np.asarray(fr["bg"], np.float32)) * k + np.asarray(job["ref_bg"], np.float32)
        m_full = np.asarray(fr[job["transform"]], np.float64)
        src = rgb
        rgb = _dstack.warp_rows(src, m_full, full, y0, y1, job["interp"])
        cov = _dstack.mask_rows(field, m_full, full, y0, y1, 0.999)
        unsat = _dstack.mask_rows(field & ~sat, m_full, full, y0, y1, 0.999)
        if use is not field:
            exw = cov & _dstack.mask_rows(field & ~use, m_full, full, y0, y1, 0.001)    # left out (comet or stars)
            good = unsat & ~exw
        else:
            exw = None
            good = unsat
        # satellite and plane trails (astrocore.trails): left out of this frame, not counted as saturated
        tw = _dstack.trail_rows(fr, job, field, m_full, full, y0, y1)
        if tw is not None:
            good = good & ~tw
        if whole or anim is None or fr.get("bin") is None:
            src = None                                 # the whole frame is needed only for the animation
        mosaic = img = None
        wgt = np.float32(fr["w"])
        if not pass2:
            g = good.astype(np.float32) * wgt
            sw += g
            gx = rgb * g[..., None]
            swx += gx
            swx2 += gx * rgb
            swcov += cov.astype(np.float32) * wgt
            # saturated only where the frame wasn't left out anyway (a saturated comet centre that is
            # masked out of the star stack must not count as a saturated star)
            if exw is not None:
                swsat += (cov & ~unsat & ~exw).astype(np.float32) * wgt
                swex += exw.astype(np.float32) * wgt
            else:
                swsat += (cov & ~unsat).astype(np.float32) * wgt
            ncount += good
            if ntrail is not None and tw is not None:
                ntrail += (unsat & tw) if exw is None else (unsat & tw & ~exw)
            if anim is not None and fr.get("bin") is not None:
                s = job["anim_scale"]
                size = (max(1, int(w * s)), max(1, int(h * s)))
                # star-aligned animation: everything but saturation; comet-aligned tail series: stars left out too
                if whole:
                    a_rgb, a_good, a_unsat = rgb, good, unsat
                else:                                  # a band: the animation needs the whole frame
                    a_rgb = _dstack.warp(src, m_full, full, job["interp"])
                    a_unsat = _dstack.mask_rows(field & ~sat, m_full, full, 0, h, 0.999)
                    a_good = a_unsat
                    if use is not field:
                        a_cov = _dstack.mask_rows(field, m_full, full, 0, h, 0.999)
                        a_good = a_unsat & ~(a_cov & _dstack.mask_rows(field & ~use, m_full, full, 0, h, 0.001))
                ga = (a_good if job["transform"] == "m_comet" else a_unsat).astype(np.float32)
                a_x = cv2.resize(a_rgb * ga[..., None], size, interpolation=cv2.INTER_AREA)
                a_w = cv2.resize(ga, size, interpolation=cv2.INTER_AREA)
                b = int(fr["bin"])
                if b in anim:
                    anim[b][0] += a_x * wgt
                    anim[b][1] += a_w * wgt
                else:
                    anim[b] = [a_x * wgt, a_w * wgt]
        else:
            # a frame's own noise sets the least deviation that counts as an outlier: noisy frames (short
            # exposures scaled up) are not thrown out piecemeal just for being noisy
            floor = max(0.5 * fr["noise_norm"], float(np.mean(fr.get("noise", [0.0]))) * fr["k"])
            if t_table is None:
                t_table = _dstack._t_thresholds(kappa)
            out = np.zeros(shape, bool)
            for r0 in range(0, shape[0], 256):
                b = slice(r0, min(shape[0], r0 + 256))
                x = rgb[b].astype(np.float64)
                gw = np.where(good[b], wgt, 0.0)[..., None]
                w_o = np.asarray(p_sw[b], np.float64)[..., None] - gw
                n_o = np.asarray(p_n[b], np.float64) - good[b]
                with np.errstate(invalid="ignore", divide="ignore"):
                    m_o = (p_swx[b] - gw * x) / w_o
                    v_o = (p_swx2[b] - gw * x * x) / w_o - m_o ** 2
                    v_o *= (n_o / np.maximum(n_o - 1, 1))[..., None]
                df = np.clip(n_o - 1, 1, len(t_table) - 1).astype(np.int32)
                fac = t_table[df] * np.sqrt(1 + 1 / np.maximum(n_o, 1))
                lim = fac[..., None] * np.maximum(np.sqrt(np.clip(np.nan_to_num(v_o), 0, None)), floor)
                out[b] = (np.abs(x - m_o) > lim).any(axis=2) & (n_o >= job["min_clip_frames"] - 1)
            keep = good & ~out
            g = keep.astype(np.float32) * wgt
            sw += g
            swx += rgb * g[..., None]
            nrej += good & out
    res = {"sw": sw, "swx": swx}
    if not pass2:
        res.update(swx2=swx2, swsat=swsat, swcov=swcov, swex=swex, ncount=ncount)
        if ntrail is not None:
            res["ntrail"] = ntrail
        if anim is not None:
            res["anim"] = {b: (v[0].astype(np.float32), v[1].astype(np.float32)) for b, v in anim.items()}
    else:
        res.update(nrej=nrej)
    return res


# --------------------------------------------------------------------------- fixed sensor pattern

def pattern_frame(path: str, group: str, cal_dir: str, fr: dict):
    try:
        _, meta, img, field, use = load_frame(path, group, cal_dir, None, fr)
    except Exception:  # noqa: BLE001
        return None
    return path, np.clip(img, -65000, 65000).astype(np.float16), use


def measure_pattern(frames: list[dict], group: str, cal_dir: Path, shape, ref_bg, cfa, ss: dict, workers: int, rep):
    """deepskyproc's fixed-pattern measurement (astrocore.stack.measure_pattern) on star-aligned
    frames, with each frame's comet left out (it stays near the same place on the sensor when the
    comet was kept centred, and would otherwise be taken for a pattern)."""
    return _dstack.measure_pattern(frames, group, cal_dir, shape, ref_bg, cfa, ss, workers, rep,
                                   load=lambda f: (pattern_frame, (f["path"], group, str(cal_dir), f)),
                                   matrix="m_star", overflow_nan=False)


# --------------------------------------------------------------------------- star mask

def star_mask(stack: np.ndarray, valid: np.ndarray, grow_px: int, depth: np.ndarray | None = None,
              sigma: float = 4.0) -> tuple[np.ndarray, int]:
    """Stars in the star stack (full resolution, reference coordinates), grown by grow_px.
    depth: fraction of the frames behind each pixel; where few frames cover it (around where the
    comet was left out) the noise is higher and the threshold follows it."""
    from scipy import ndimage
    lum = _frames.block_mean(np.nan_to_num(stack).mean(axis=2), 2)
    vh = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    bg = _stars.background_map(lum, 32, vh)
    res = np.where(vh, lum - bg, 0.0)
    rel = np.ones_like(lum)
    if depth is not None:
        dh = _frames.block_mean(depth.astype(np.float32), 2)
        dmax = float(np.percentile(dh[vh], 95)) if vh.any() else 1.0
        rel = np.sqrt(dmax / np.clip(dh, 0.05 * dmax, None))
    noise = _stars.robust_noise(np.where(vh & (rel < 1.2), res, np.nan))
    sm = ndimage.gaussian_filter(ndimage.median_filter(res, size=3), 1.0)
    det = sm > sigma * noise * 0.282 * 1.2 * rel
    lab, n = ndimage.label(det, structure=np.ones((3, 3)))
    if n == 0:
        return np.zeros(stack.shape[:2], bool), 0
    idx = np.arange(1, n + 1)
    area = ndimage.sum(det, lab, idx)
    # stars only: compact things (the comet was left out of every frame; what's left of a tail
    # beyond that is large and diffuse), not streaks along the rows (a sensor's banding)
    objs = ndimage.find_objects(lab)
    hh = np.array([o[0].stop - o[0].start if o else 1 for o in objs])
    ww = np.array([o[1].stop - o[1].start if o else 1 for o in objs])
    keep = (area >= 4) & (area <= 4000) & (np.maximum(hh, ww) <= 4 * np.minimum(hh, ww))
    mh = np.isin(lab, idx[keep])
    mh = ndimage.binary_dilation(mh, iterations=max(1, (grow_px + 1) // 2))
    full = np.repeat(np.repeat(mh, 2, axis=0), 2, axis=1)
    out = np.zeros(stack.shape[:2], bool)
    out[:full.shape[0], :full.shape[1]] = full[:out.shape[0], :out.shape[1]]
    return out, int(keep.sum())


# --------------------------------------------------------------------------- one stack

# cometproc's stack (accumulate / run_one), bytes per sensor pixel by sum precision, measured with
# made-up 12-megapixel frames through the real code; see astrocore.resources.band_memory
STACK_MEMORY = {
    "double": {"worker_fixed": 64.0, "worker_band": 81.0, "parent_loop_fixed": 32.0, "parent_loop_band": 132.0,
               "parent_pictures": 120.0},
    "single": {"worker_fixed": 64.0, "worker_band": 57.0, "parent_loop_fixed": 32.0, "parent_loop_band": 93.0,
               "parent_pictures": 120.0},
}


def run_one(name: str, frames: list[dict], transform: str, cal_dir: Path, out_dir: Path, shape, ref: dict,
            patterns: dict, settings: dict, rep, workers: int, anim_bins: int = 0, meta: dict | None = None,
            anim_scale: float | None = None) -> dict:
    ss = settings["stack"]
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    order = sorted(frames, key=lambda f: f["time_min"])
    if anim_bins:
        # consecutive frames per animation bin (unless the caller binned them, e.g. by time); a worker
        # takes whole bins
        if not all(f.get("bin") is not None for f in order):
            edges = np.linspace(0, len(order), anim_bins + 1).round().astype(int)
            for b in range(anim_bins):
                for f in order[edges[b]:edges[b + 1]]:
                    f["bin"] = b
        split = np.linspace(0, anim_bins, min(workers, anim_bins) + 1).round().astype(int)
        chunks = [[f for f in order if a <= f["bin"] < b] for a, b in zip(split[:-1], split[1:], strict=True)]
    else:
        chunks = [order[i::workers] for i in range(workers)]
    chunks = [c for c in chunks if c]
    base = {"cal_dir": str(cal_dir), "shape": list(shape), "ref_bg": ref["bg"], "sat_level": ss["saturation_level"],
            "interp": ss["interpolation"], "clip_sigma": ss["clip_sigma"], "min_clip_frames": ss["min_clip_frames"],
            "patterns": patterns, "transform": transform,
            "anim_scale": (anim_scale or ss["animation_scale"]) if anim_bins else None,
            "precision": settings["stack"].get("_precision", "double"),
            "trail_mask": _dstack.trail_mode(ss) == "mask" and _dstack.trail_options(ss) is not None
            and any(f.get("trails") for f in frames)}
    res = _dstack.two_pass(accumulate, chunks, {**base, "anim_scale": None}, shape, int(ss.get("_bands", 1) or 1),
                           work, rep, name, keep=("sw", "swcov", "swsat", "swex", "ncount")
                           + (("ntrail",) if base["trail_mask"] else ()),
                           first_band={"anim_scale": base["anim_scale"]}, first_keys=("anim",))
    stack, sw, cover_w, sat_w, ex_w = res["stack"], res["sw"], res["swcov"], res["swsat"], res["swex"]
    ncount, nrej, anim, ntrail = res["ncount"], res["nrej"], res.get("anim"), res.get("ntrail")
    del res
    n = ncount.astype(np.float32)
    del ncount
    trail_frac = None
    if ntrail is not None:
        tot = n + ntrail
        trail_frac = np.where(tot > 0, ntrail / np.maximum(tot, 1), 0).astype(np.float32)
        del tot, ntrail
    have = sw > 0
    wsum = float(sum(f["w"] for f in frames))
    covered = cover_w > 0
    sat_frac = np.where(covered, sat_w / np.maximum(cover_w, 1e-9), 0.0).astype(np.float32)
    ex_frac = np.where(covered, ex_w / np.maximum(cover_w, 1e-9), 0.0).astype(np.float32)
    # no unsaturated value anywhere: the brightest valid value (star and comet cores show white);
    # only left out (masked), never saturated: a hole, filled in the finish stage
    hole = covered & ~have & (sat_w <= 0)
    fill = np.percentile(stack[have], 99.99, axis=0) if have.any() else np.zeros(3, np.float32)
    sat_all = covered & ~have & ~hole
    stack[sat_all] = np.maximum(stack[sat_all], fill)          # in place: no second copy of the stack
    stack[~covered | hole] = 0.0
    rej_frac = np.where(n > 0, nrej / np.maximum(n, 1), 0).astype(np.float32)
    del n, nrej
    shutil.rmtree(work, ignore_errors=True)
    depth = (sw / max(wsum, 1e-9)).astype(np.float32)
    valid = covered & ~hole & (cover_w >= 0.5 * wsum)
    extra = {}
    masked_fraction = None
    if trail_frac is not None:
        extra["trails"] = trail_frac.astype(np.float16)
        masked_fraction = float(trail_frac[valid].mean()) if valid.any() else 0.0
        del trail_frac
    np.savez_compressed(out_dir / "maps.npz", coverage=(cover_w / wsum).astype(np.float16),
                        depth=depth.astype(np.float16), saturated=sat_frac.astype(np.float16),
                        excluded=ex_frac.astype(np.float16), hole=hole, rejected=rej_frac.astype(np.float16), **extra)
    del extra
    rejected_fraction = float(rej_frac[valid].mean()) if valid.any() else 0
    hole_fraction = float(hole[covered].mean()) if covered.any() else 0.0
    saturated_everywhere = int(sat_all.sum())
    # only the stack and its valid pixels from here on: the maps are saved, and the pictures need
    # memory of their own (a large sensor's main process peaks here)
    del sw, cover_w, sat_w, ex_w, sat_frac, ex_frac, rej_frac, depth, have, covered, hole, sat_all
    images = [write_float(out_dir / "stack_float32.tif", stack)]
    meta = meta or {}
    images.append(write_fits(out_dir / "stack.fits", stack, {
        "OBJECT": meta.get("object"), "INSTRUME": meta.get("camera"), "EXPTIME": meta.get("total_exposure_s"),
        "STACKCNT": len(frames), "DATE-OBS": meta.get("date_obs"), "PROGRAM": "cometproc",
        "BAYERPAT": "none (demosaiced RGB)", "COMMENT": f"aligned on the {'comet' if transform == 'm_comet' else 'stars'}"}))
    from astrocore.defaults import DEFAULTS as _DSK
    pv = previews(stack, valid, _DSK["render"], out_dir, "preview", 92, False)
    images += pv["images"]
    sv = _frames.block_mean(valid.astype(np.float32), 8) > 0.99
    bg_noise = [_stars.robust_noise(np.where(sv, _frames.block_mean(stack[..., c], 8), np.nan)) for c in range(3)]
    report = {"stack": name, "aligned_on": "comet" if transform == "m_comet" else "stars", "frames_used": len(frames),
              "reference": ref["path"], "fixed_pattern": {g: bool(p) for g, p in patterns.items()},
              "stack_noise_rgb_8px": bg_noise, "rejected_fraction": rejected_fraction,
              "hole_fraction": hole_fraction, "saturated_everywhere_px": saturated_everywhere,
              "seconds": round(time.time() - t0, 1)}
    if masked_fraction is not None:
        report["trails_masked_fraction"] = round(masked_fraction, 6)
    write_json(out_dir / "report.json", report)
    rep.info(f"{name}: {len(frames)} frames, {report['rejected_fraction'] * 100:.2f}% of values rejected, "
             f"{report['saturated_everywhere_px']} px saturated in every frame ({report['seconds']:.0f} s)"
             + (f"; {masked_fraction * 100:.2f}% of values masked as trails" if masked_fraction is not None else ""))
    result = {"stack": str(out_dir / "stack_float32.tif"), "preview": str(out_dir / "preview.jpg"),
              "images": images, "report": report}
    if anim:
        result["anim"] = anim
    return result


# --------------------------------------------------------------------------- stage

def _light_patterns(cal_dir, cfa, frames, ref, rep, sdir, shape, ss, star_ok, workers):
    """The fixed sensor pattern of each light group (needs star alignment and frames that moved)."""
    # ---- fixed sensor pattern per light group (needs star alignment and frames that moved on the sensor)
    patterns: dict[str, str | None] = {}
    pinfo = {}
    if ss["pattern_removal"] and star_ok:
        by_g: dict[str, list[dict]] = {}
        for f in frames:
            by_g.setdefault(f["group"], []).append(f)
        for g, fs in by_g.items():
            if len(fs) < ss["pattern_min_frames"]:
                continue
            offs = np.array([[f["m_star"][0][2], f["m_star"][1][2]] for f in fs])
            span = float(np.median(np.hypot(*(offs - np.median(offs, axis=0)).T)) * 2)
            if span < 20:
                pinfo[g] = {"used": False, "reason": f"frames moved only ~{span:.0f} px on the sensor"}
                continue
            pat, info = measure_pattern(fs, g, cal_dir, shape, ref["bg"], cfa, ss, workers, rep)
            pinfo[g] = info
            if pat is not None:
                pf = sdir / f"pattern_{g}.npy"
                np.save(pf, pat.astype(np.float16))
                patterns[g] = str(pf)
                rep.info(f"{g}: fixed sensor pattern measured from {info['frames']} frames, rms {info['rms']:.2f} ADU")
    for f in frames:
        patterns.setdefault(f["group"], None)
    return patterns, pinfo


def _star_stack(cal_dir, calibration_checks, frames, meta, patterns, ref, rep, scale, sdir, settings, shape, ss,
                star_ok, workers):
    """The star-aligned stack (each frame's comet left out), then the comet's frames with the stars left out.
    The star-aligned stack (each frame's comet left out), then the comet's frames with the stars left out."""
    # ---- the star-aligned stack, then the comet's frames
    results = {}
    anim_n = 0
    if ss["animation"] and star_ok:
        anim_n = int(max(2, min(ss["animation_frames"], len(frames) // 2)))
    sframes = None                                                    # (star-aligned stack only)
    if star_ok:
        rep.info("star-aligned stack (each frame's comet left out)")
        sframes = [f for f in frames if f.get("stars_ok", True)]
        if len(sframes) < ss["min_frames"]:
            sframes = frames
        elif len(sframes) < len(frames):
            rep.info(f"{len(frames) - len(sframes)} frames with trailed stars are used for the comet only")
        if anim_n:
            anim_n = int(max(2, min(ss["animation_frames"], len(sframes) // 2)))
        results["stars"] = run_one("stars", [{**f, "excl_circles": f["excl_circles"]} for f in sframes], "m_star",
                                   cal_dir, sdir / "stars", shape, ref, patterns, settings, rep, workers, anim_n, meta)
        # stars to leave out of the comet stack; the comet's own corridor stays
        from astrocore.render import read_float
        st_img = read_float(sdir / "stars" / "stack_float32.tif")
        maps = load_npz(sdir / "stars" / "maps.npz")
        valid = maps["coverage"].astype(np.float32) > 0.5
        corridor = np.zeros(shape, bool)
        for f in frames:
            p = _stars.apply(np.asarray(f["m_star"]), np.array([[f["comet"]["x"], f["comet"]["y"]]]))[0]
            _circle(corridor, p[0], p[1], scale * f["comet"].get("r_bright", f["comet"]["r_coma"]))
        sm, nst = star_mask(st_img, valid, ss["star_mask_px"], maps["depth"], ss["star_mask_sigma"])
        np.savez_compressed(sdir / "star_mask.npz", mask=sm, corridor=corridor)
        rep.info(f"{nst} stars found in the star stack; left out of the comet stack")
        cal_check = calibration_checks(st_img, valid & ~corridor)
        del st_img
        cframes = [{**f, "excl_circles": [], "excl_starmask": str(sdir / "star_mask.npz")} for f in frames]
    else:
        rep.warning("no star alignment: only the comet stack is made (stars removed by clipping alone)")
        cframes = [{**f, "excl_circles": []} for f in frames]
        cal_check = calibration_checks()
    rep.info("comet-aligned stack (stars left out)")
    return anim_n, cal_check, cframes, results, sframes


def _stack_records(anim_n, cframes, loc, rep, results, sdir, sframes, ss):
    """The animations' and tail series' records, and the trails."""
    # ---- the animations' and tail series' records, and the trails
    series_info = None
    if results["comet"].get("anim"):
        tdir = sdir / "tail_series"
        tdir.mkdir(exist_ok=True)
        arrs, info = {}, []
        for b, (x, wsum) in sorted(results["comet"].pop("anim").items()):
            with np.errstate(invalid="ignore", divide="ignore"):
                img = np.where(wsum[..., None] > 0, x / np.maximum(wsum[..., None], 1e-12), 0).astype(np.float32)
            arrs[f"f{b:03d}"] = img
            arrs[f"w{b:03d}"] = (wsum / max(float(np.max(wsum)), 1e-12)).astype(np.float16)
            fs_ = [f for f in cframes if f["bin"] == b]
            info.append({"bin": b, "frames": len(fs_), "time_min": float(np.mean([f["time_min"] for f in fs_])),
                         "exposure_s": float(sum(f["exposure_s"] for f in fs_)),
                         "first": Path(fs_[0]["path"]).name, "last": Path(fs_[-1]["path"]).name})
        np.savez_compressed(tdir / "frames.npz", **arrs)
        write_json(tdir / "frames.json", {"scale": float(ss["tail_series_scale"]), "window_min": float(ss["tail_series_min"]),
                                         "frames": info})
        series_info = {"frames": len(info), "folder": str(tdir)}
        rep.info(f"tail series: {len(info)} comet-aligned stacks of {ss['tail_series_min']:g} min")
    anim_info = None
    if "stars" in results and results["stars"].get("anim"):
        anim = results["stars"].pop("anim")
        ad = sdir / "animation"
        ad.mkdir(exist_ok=True)
        order = sorted(sframes, key=lambda f: f["time_min"])
        edges = np.linspace(0, len(order), anim_n + 1).round().astype(int)
        arrs, info = {}, []
        for b in sorted(anim):
            x, wsum = anim[b]
            with np.errstate(invalid="ignore", divide="ignore"):
                img = np.where(wsum[..., None] > 0, x / np.maximum(wsum[..., None], 1e-12), 0).astype(np.float32)
            arrs[f"f{b:03d}"] = img
            arrs[f"w{b:03d}"] = (wsum / max(float(np.max(wsum)), 1e-12)).astype(np.float16)
            fs = order[edges[b]:edges[b + 1]]
            info.append({"bin": b, "frames": len(fs), "time_min": float(np.mean([f["time_min"] for f in fs])),
                         "first": Path(fs[0]["path"]).name, "last": Path(fs[-1]["path"]).name,
                         "comet": [float(np.mean([_stars.apply(np.asarray(f["m_star"]),
                                                               np.array([[f["comet"]["x"], f["comet"]["y"]]]))[0][i]
                                                  for f in fs])) for i in (0, 1)]})
        np.savez_compressed(ad / "frames.npz", **arrs)
        write_json(ad / "frames.json", {"scale": ss["animation_scale"], "frames": info})
        anim_info = {"frames": len(info), "folder": str(ad)}
    trails = loc.get("trails")
    if trails and trails.get("mode") == "mask" and trails.get("frames_with_trails"):
        trails = {**trails, "masked_fraction": {k: v["report"].get("trails_masked_fraction") for k, v in results.items()}}
    return anim_info, series_info, trails


def run_stack(out: Path, cal_dir: Path, settings: dict, reporter, object_name: str = "") -> dict:
    rep = reporter
    ss = settings["stack"]
    loc = json.loads((out / "locate.json").read_text(encoding="utf-8"))
    frames = [f for f in loc["frame_list"]]
    if len(frames) < ss["min_frames"]:
        return {"status": "too_few_frames", "frames": len(frames)}
    ref = next(f for f in frames if f["path"] == loc["reference"])
    from astrocore import frames as F
    from astrocore import resources
    mosaic, meta0 = F.read_mosaic(Path(ref["path"]))
    shape = mosaic.shape
    cfa = meta0["cfa"]
    del mosaic
    px = int(shape[0] * shape[1])
    cap = max(1, min(3, (os.cpu_count() or 2) - 1))
    prec = resources.sum_precision(ss.get("sum_precision", "auto"), px, ss["workers"] or cap)
    ss["_precision"] = prec
    kind = f"stack_{prec}"
    bands, workers = resources.stack_plan(ss.get("bands", "auto"), ss["workers"], px, STACK_MEMORY[prec], kind,
                                          cap=cap, reporter=rep, what="stacking")
    ss["_bands"] = bands
    if prec == "single":
        rep.info("memory is short: stacking with single-precision sums")
    sdir = out / "stacks"
    sdir.mkdir(parents=True, exist_ok=True)
    star_ok = loc.get("star_stack") and all(f["m_star"] is not None for f in frames)
    scale = ss["comet_mask_scale"]
    for f in frames:
        f["excl_circles"] = [[f["comet"]["x"], f["comet"]["y"], scale * f["comet"].get("r_bright", f["comet"]["r_coma"])]]

    patterns, pinfo = _light_patterns(cal_dir, cfa, frames, ref, rep, sdir, shape, ss, star_ok, workers)

    def calibration_checks(star_stack=None, star_valid=None) -> list[dict]:
        """The calibration check (astrocore.calcheck): dust the flat missed, from each group's
        pattern, away from bright objects in the star stack."""
        from astrocore import calcheck
        found = []
        by_group: dict[str, list[dict]] = {}
        for f in frames:
            by_group.setdefault(f["group"], []).append(f)
        for g, fs in sorted(by_group.items()):
            pat = np.load(patterns[g]).astype(np.float32) if patterns.get(g) else None
            info = pinfo.get(g) or {"used": False, "reason": "stack.pattern_removal is off" if not ss["pattern_removal"]
                                    else ("no star alignment" if not star_ok else "too few frames")}
            found += calcheck.stack_check(out, g, pat, fs, sdir / f"calibration_check_{g}.jpg", info, rep,
                                          star_stack, star_valid)
            del pat
        return found

    meta = {"object": object_name, "date_obs": min(f["timestamp"] for f in frames),
            "total_exposure_s": sum(f["exposure_s"] for f in frames)}
    anim_n, cal_check, cframes, results, sframes = _star_stack(
            cal_dir, calibration_checks, frames, meta, patterns, ref, rep, scale, sdir, settings, shape, ss,
            star_ok, workers)
    # ---- tail series: comet-aligned sums over time windows, to follow changes in the tail
    series_n = 0
    if ss["tail_series"]:
        tms = [f["time_min"] for f in cframes]
        span = max(tms) - min(tms)
        win = float(ss["tail_series_min"])
        if span >= 2 * win:
            series_n = int(math.ceil((span + 1e-6) / win))
            for f in cframes:
                f["bin"] = min(series_n - 1, int((f["time_min"] - min(tms)) // win))
            used = sorted({f["bin"] for f in cframes})
            remap = {b: i for i, b in enumerate(used)}
            for f in cframes:
                f["bin"] = remap[f["bin"]]
            series_n = len(used)
        if series_n < 2:
            series_n = 0
            for f in cframes:
                f.pop("bin", None)
    results["comet"] = run_one("comet", cframes, "m_comet", cal_dir, sdir / "comet", shape, ref, patterns, settings,
                               rep, workers, series_n, meta, anim_scale=float(ss["tail_series_scale"]))
    anim_info, series_info, trails = _stack_records(anim_n, cframes, loc, rep, results, sdir, sframes, ss)
    summary = {"status": "ok", "reference": ref["path"], "frames": len(frames), "star_stack": bool(star_ok),
               "fixed_pattern": pinfo, "calibration_check": cal_check, "animation": anim_info, "tail_series": series_info,
               "trails": trails,
               "stacks": {k: {"stack": v["stack"], "preview": v["preview"], **v["report"]} for k, v in results.items()}}
    write_json(sdir / "stacks.json", summary)
    summary["images"] = [i for v in results.values() for i in v["images"]]
    return clean(summary)
