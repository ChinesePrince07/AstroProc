"""Stage 4: integrate all stacks of one target, per optics, into one image.

Takes every night's stacks (stacks/stacks.csv rows with use = yes, from each
night's newest run folder) and, separately for each optics ("200mm",
"telescope", ...):

1. Reference: the stack with the most total exposure.
2. Align each stack to it by its stars (rotation, shift and scale, so a
   telescope with and without a focal reducer still line up; the reference's
   pixel grid is kept).
3. Photometry: brightness scaled to the reference with the median flux ratio
   of stars unsaturated in both (exposure, ISO, sky transparency all at once).
4. Sky: each stack's difference to the reference is fitted with a smooth
   surface (integrate.gradient_match: "smooth", or "plane", "quadratic",
   "offset") and removed, so nights under different light pollution, and with
   slightly different flat-field residuals, blend without seams. In the
   difference of two brightness-matched stacks the nebula cancels, so this
   doesn't eat it. The reference's own gradient stays; the finish stage
   removes it.
5. Combine: per pixel, weighted by 1/noise^2, each stack's coverage and the
   square of the light its optics delivered there (from the flat: vignetted
   corners are noisier once flat-fielded). Where a
   stack was saturated (from its maps.npz) its weight drops to zero with a soft
   edge (integrate.saturation_feather_px), so shorter exposures take over in
   bright cores: different exposure lengths make an HDR result automatically.

Outputs in <library>\\_processed\\<object>\\combined\\<optics>\\:
  combined_float32.tif, combined.fits   linear RGB, in the reference stack's units
  preview.jpg/.tif, preview_hdr.jpg     automatic stretches
  contribution.jpg                      which stacks dominate where (HDR hand-over check)
  report.json                           stacks used, alignment, brightness ratios, weights
  maps.npz                              integration depth per pixel (finish crops thin edges)
"""
from __future__ import annotations

import csv
import math
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import render as _render
from astrocore import stars as _stars
from astrocore.events import clean, write_json
from astrocore.sessions import newest_stacks
from astrocore.stack import to_full_res, warp, warp_mask
from astrocore.values import to_float as _to_float


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def collect(comb, settings: dict) -> tuple[dict[str, list[dict]], list[str]]:
    """Stacks marked use=yes from each night's newest run folder, grouped by optics."""
    by_optics: dict[str, list[dict]] = defaultdict(list)
    notes = []
    for s in comb.sessions:
        st = newest_stacks(s.base)
        if st is None:
            notes.append(f"{s.night}: no stacks yet")
            continue
        with open(st / "stacks.csv", newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if (r.get("use") or "yes").strip().lower() not in ("yes", "y", "true", "1"):
                    notes.append(f"{s.night} {r['group']}: use = {r.get('use')}, left out")
                    continue
                d = st / r["group"]
                if not (d / "stack_float32.tif").exists():
                    notes.append(f"{s.night} {r['group']}: stack file missing")
                    continue
                by_optics[r.get("optics") or "unknown"].append({
                    "night": s.night, "group": r["group"], "dir": str(d), "iso": int(_f(r["iso"], 0)),
                    "exposure_s": _f(r["exposure_s"]), "total_exposure_s": _f(r["total_exposure_s"], 0),
                    "frames": int(_f(r["frames"], 0)), "fwhm_px": _f(r["fwhm_px"])})
    return dict(by_optics), notes


def _half_lum(img: np.ndarray) -> np.ndarray:
    return _frames.block_mean(img.mean(axis=2), 2)


def _detect(img: np.ndarray, sat: np.ndarray, cover: np.ndarray) -> tuple[dict, np.ndarray]:
    lum = _half_lum(img)
    sat_h = _frames.block_mean(sat.astype(np.float32), 2)
    valid = _frames.block_mean(cover.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=8, max_stars=250, saturation=0.01, raw_level=sat_h, valid=valid)
    if st["count"] < 20 and valid.mean() < 0.9:
        # a stack whose frames were spread over the sky (re-pointed, or a group gathered from
        # several pointings) is usable over only part of its field: measure its noise there
        st2 = _stars.detect(lum, sigma=8, max_stars=250, saturation=0.01, raw_level=sat_h, valid=valid,
                            noise_in_valid=True)
        if st2["count"] > st["count"]:
            st = st2
    return st, lum


def colour_vignetting(img: np.ndarray, cover: np.ndarray, max_change: float = 0.05) -> tuple[np.ndarray, dict]:
    """A stack's colour that changes from the middle of the field to its edge: a flat taken on
    another night (or with the camera turned) doesn't quite match the lights' vignetting in each
    colour, which leaves the sky a percent or two redder (or bluer) towards the corners --
    nothing in one stack, but the colour matrix and a strong stretch make it a pink corner, and
    where rotated nights' corners overlap it stays. Measured on the sky (stars and nebula left
    out) as red/green and blue/green against the distance from the centre, fitted with a smooth
    even curve, and divided out (the middle's colour kept; green, and so the brightness, untouched)."""
    import cv2
    h, w = img.shape[:2]
    v = cover > 0.5
    info = {"applied": False}
    if v.mean() < 0.2:
        return img, info
    L = img.mean(axis=2).astype(np.float32)
    f = 8
    small = cv2.resize(np.where(v, L, np.median(L[v])).astype(np.float32), (max(1, w // f), max(1, h // f)),
                       interpolation=cv2.INTER_AREA)
    bg = cv2.resize(cv2.medianBlur(small, 5), (w, h), interpolation=cv2.INTER_LINEAR)
    n = _stars.robust_noise(np.where(v, L, np.nan)) or 1e-9
    sky = v & (L - bg < 3 * n)
    lvl = float(np.percentile(bg[v], 30))
    spread = float(np.percentile(bg[v], 60)) - lvl
    sky &= bg < lvl + 3 * max(spread, n)
    sky = cv2.erode(sky.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    if sky.mean() < 0.15:
        return img, info
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / ((w / 2) ** 2 + (h / 2) ** 2)
    g = np.maximum(img[..., 1], 1e-6)
    out = img.copy()
    edges = np.linspace(0, 1, 21)
    rb = np.clip(np.digitize(r2[sky], edges) - 1, 0, 19)
    for c, name in ((0, "red"), (2, "blue")):
        ratio = (img[..., c] / g)[sky]
        if not np.isfinite(ratio).any() or np.median(ratio) <= 0:
            continue
        xs, ys, ws = [], [], []
        for b in range(20):
            sel = rb == b
            if sel.sum() >= 500:
                xs.append(0.5 * (edges[b] + edges[b + 1]))
                ys.append(float(np.median(ratio[sel])))
                ws.append(math.sqrt(sel.sum()))
        if len(xs) < 6:
            continue
        xs, ys, ws = np.array(xs), np.array(ys), np.array(ws)
        a = np.stack([np.ones_like(xs), xs, xs ** 2], axis=1)          # 1, r^2, r^4
        coef, *_ = np.linalg.lstsq(a * ws[:, None], ys * ws, rcond=None)
        q0 = coef[0]
        q1 = float(coef @ [1, 1, 1])
        change = q1 / q0 - 1                       # at the corner
        info[name] = {"centre": round(float(q0), 5), "corner_change": round(float(change), 4)}
        if abs(change) < 0.003 or q0 <= 0:
            continue
        gain = q0 / np.maximum(coef[0] + coef[1] * r2 + coef[2] * r2 ** 2, 1e-6)
        gain = np.clip(gain, 1 - max_change, 1 + max_change).astype(np.float32)
        out[..., c] = img[..., c] * gain
        info["applied"] = True
    return out, info


def _surface_smooth(diff: np.ndarray, valid: np.ndarray, cells: int = 24) -> np.ndarray:
    """Smooth surface through a difference image: medians in a grid of cells (cells with too
    little valid area are filled from their neighbours), smoothed over about one cell.
    Flexible enough for uneven leftover gradients and flat residuals; safe over a nebula
    because in the difference of two brightness-matched stacks the nebula cancels."""
    import cv2
    h, w = diff.shape
    c = max(8, int(round(max(h, w) / cells)))
    gh, gw = int(np.ceil(h / c)), int(np.ceil(w / c))
    grid = np.zeros((gh, gw), np.float64)
    have = np.zeros((gh, gw), np.float64)
    for i in range(gh):
        for j in range(gw):
            sl = (slice(i * c, (i + 1) * c), slice(j * c, (j + 1) * c))
            v = valid[sl]
            if v.mean() >= 0.5:
                grid[i, j] = float(np.median(diff[sl][v]))
                have[i, j] = 1.0
    if have.sum() < 4:
        v = diff[valid]
        return np.full(diff.shape, float(np.median(v)) if v.size else 0.0, np.float32)
    # robust: drop cells far from their neighbours (a star cluster or satellite left in a cell)
    from scipy import ndimage
    med = ndimage.median_filter(np.where(have > 0, grid, np.nan), size=3, mode="nearest")
    dev = np.abs(grid - np.nan_to_num(med))
    s = 1.4826 * float(np.median(dev[have > 0])) or 1e-9
    have[(have > 0) & (dev > 4 * s)] = 0
    # fill and smooth by normalised convolution
    num = ndimage.gaussian_filter(grid * have, 1.0, mode="nearest")
    den = ndimage.gaussian_filter(have, 1.0, mode="nearest")
    big_n = ndimage.gaussian_filter(grid * have, 4.0, mode="nearest")
    big_d = ndimage.gaussian_filter(have, 4.0, mode="nearest")
    with np.errstate(invalid="ignore", divide="ignore"):
        sm = np.where(den > 0.2, num / den, big_n / np.maximum(big_d, 1e-9))
    full = cv2.resize(sm.astype(np.float32), (gw * c, gh * c), interpolation=cv2.INTER_CUBIC)
    return full[:h, :w]


def _surface(diff: np.ndarray, valid: np.ndarray, degree) -> np.ndarray:
    if degree == "smooth":
        return _surface_smooth(diff, valid)
    # polynomial (degree 0/1/2) through grid medians, with symmetric outlier rejection
    # (unlike a sky-background fit, a difference has no preferred sign)
    degree = {"offset": 0, "plane": 1, "quadratic": 2}.get(degree, degree)
    h, w = diff.shape
    ys, xs, vs = _render._grid_samples(diff, valid)
    if len(vs) < 6:
        v = diff[valid]
        return np.full(diff.shape, float(np.median(v)) if v.size else 0.0, np.float32)
    a = _render._poly_terms(ys, xs, h, w, max(degree, 0))
    keep = np.ones(len(vs), bool)
    coef = np.zeros(a.shape[1])
    for _ in range(6):
        coef, *_ = np.linalg.lstsq(a[keep], vs[keep], rcond=None)
        res = vs - a @ coef
        sd = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) or 1e-9
        new = np.abs(res) < 2.5 * sd
        if new.sum() < a.shape[1] * 3 or (new == keep).all():
            break
        keep = new
    yy, xx = np.mgrid[0:h, 0:w]
    return (_render._poly_terms(yy.astype(np.float32), xx.astype(np.float32), h, w, max(degree, 0)) @ coef
            ).astype(np.float32)


def _add_stacks(entries, ins, optics, ref, ref_cov, ref_e, ref_lum, ref_sat, ref_st, ref_tp, rep, settings, shape,
                vign):
    """Each stack aligned onto the reference, colour-matched and added (weighted by its noise); those that can't
    be are left out."""
    num = np.zeros(shape + (3,), np.float64)
    den = np.zeros(shape, np.float64)
    depth = np.zeros(shape, np.float64)      # integration depth (weights ignoring saturation), for the finish crop
    brightest = np.zeros(shape + (3,), np.float32)
    covered = np.zeros(shape, bool)
    dominant = np.full(shape, -1, np.int16)
    best_w = np.zeros(shape, np.float32)
    used, skipped = [], []
    from astrocore.skycolour import AgreementMap
    agree = AgreementMap(shape)
    import cv2
    queue = sorted(entries, key=lambda e: e is not ref_e)
    for i, e in enumerate(queue):
        rep.progress(min(i, len(entries) - 1), len(entries), f"{optics}: {e['night']} {e['group']}", every_s=0)
        if e is ref_e:
            img, cov, sat, tp = ref, ref_cov, ref_sat, ref_tp
            res = {"ok": True, "m": np.array([[1.0, 0, 0], [0, 1.0, 0]]), "matches": ref_st["count"],
                   "rms": 0.0, "scale": 1.0, "rotation": 0.0}
            st = ref_st
            m_full = res["m"]
        else:
            img = _render.read_float(Path(e["dir"]) / "stack_float32.tif")
            mp = _render.load_npz(Path(e["dir"]) / "maps.npz")
            cov0, sat0 = mp["coverage"].astype(np.float32), mp["saturated"].astype(np.float32)
            if ins.get("colour_vignetting", True):
                img, vign[id(e)] = colour_vignetting(img, cov0)
            tp0 = mp["throughput"].astype(np.float32) if "throughput" in mp.files else None
            st, lum_e = _detect(img, sat0 > 0.01, cov0 > 0.5)
            res = _stars.match(st, ref_st, tol_px=1.5, min_matches=ins["min_star_matches"], scale_range=(0.2, 5.0))
            if not res["ok"] and not e.get("_second_try"):
                # try again once the other stacks are in: a short stack with few stars can still
                # be placed when a stack of the same night agrees on its rotation and scale
                queue.append({**e, "_second_try": True, "_first_reason": res.get("reason", "")})
                continue
            if not res["ok"]:
                res = _same_night_match(st, ref_st, e, used)
            if not res["ok"]:
                why = e.get("_first_reason") or res.get("reason", "")
                skipped.append({k: v for k, v in e.items() if not k.startswith("_")} | {"reason": f"not aligned: {why}"})
                rep.warning(f"{e['night']} {e['group']}: could not be aligned to the reference ({why})")
                continue
            if res.get("note"):
                rep.info(f"{e['night']} {e['group']}: {res['note']}")
            m_full = to_full_res(res["m"])
            img = warp(img, m_full, shape, settings["stack"]["interpolation"])
            cov = warp_mask(cov0, m_full, shape)
            sat = warp_mask(sat0, m_full, shape)
            tp = warp_mask(tp0, m_full, shape) if tp0 is not None else None
        # photometry from stars unsaturated in both
        if e is ref_e:
            k = flux_ratio = 1.0
        else:
            # same aperture on the sky in both stacks (their own, unwarped pixels)
            flux_ratio, _ = _stars.flux_ratio(lum_e, st, ref_lum, ref_st, res["pairs"], float(res["scale"]))
            if not math.isfinite(flux_ratio):
                flux_ratio = (ref_e["exposure_s"] * ref_e["iso"]) / max(e["exposure_s"] * e["iso"], 1e-9)
            # A star's total flux doesn't depend on the image scale, but pixel values do: a stack
            # whose pixels cover scale^2 more sky (e.g. with a focal reducer) has scale^2 brighter
            # pixels for the same sky, and warping resamples without changing them.
            k = flux_ratio / float(res["scale"]) ** 2
        expected = (ref_e["exposure_s"] * ref_e["iso"]) / max(e["exposure_s"] * e["iso"], 1e-9)
        x = img * np.float32(k)
        valid_e = (cov > 0.5) & (sat < 0.01)
        # sky difference to the reference: offset/plane/quadratic per colour
        offsets = []
        if e is not ref_e:
            both = valid_e & (ref_cov > 0.5) & (ref_sat < 0.01)
            if both.mean() < 0.05:
                skipped.append({k: v for k, v in e.items() if not k.startswith("_")} | {"reason": "too little overlap with the reference"})
                rep.warning(f"{e['night']} {e['group']}: too little overlap with the reference, left out")
                continue
            # brightness matched with integrate.gradient_match (a smooth surface by default, so no
            # seams), colour differences only with integrate.colour_match (quadratic): a smooth
            # colour match would copy the reference night's large-scale colour blotches onto every
            # stack, so averaging the nights couldn't even them out
            f = max(1, shape[1] // 1200)
            v_small = _frames.block_mean(both.astype(np.float32), f) > 0.99
            d_small = [_frames.block_mean(x[..., c] - ref[..., c], f) for c in range(3)]
            d_lum = (d_small[0] + d_small[1] + d_small[2]) / 3
            s_lum = _surface(d_lum, v_small, ins["gradient_match"])
            for c in range(3):
                surf = s_lum + _surface(d_small[c] - d_lum, v_small, ins.get("colour_match", "quadratic"))
                if f > 1:
                    surf = cv2.resize(surf, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)
                x[..., c] -= surf
                offsets.append(float(np.median(surf)))
        lum = x.mean(axis=2)
        noise = _stars.robust_noise(np.where(valid_e, lum, np.nan)) or 1e-9
        w = 1.0 / noise ** 2
        # weight map: coverage, and less weight where part of the stack's frames were saturated
        # (zero from half of them on): a bright core hands over to shorter exposures, while a
        # hot pixel that read as saturated in a frame or two of a drifting night costs nothing
        # -- before, any saturation dropped the stack there, leaving streaks of the other nights
        unsat = np.clip(1.0 - sat / 0.5, 0, 1).astype(np.float32)
        fe = ins["saturation_feather_px"]
        if fe > 0:
            unsat = np.minimum(unsat, cv2.GaussianBlur(unsat, (0, 0), fe))
        # fade in from the edge of each stack's coverage, so any small mismatch leaves no step
        inside = (cov > 0.5).astype(np.float32)
        ef = ins["edge_feather_px"]
        if ef is None:
            ef = 0.08 * shape[1]          # ~8% of the width: residual vignetting at a field's edge fades out
        if ef > 0:
            dist = cv2.distanceTransform((inside > 0).astype(np.uint8), cv2.DIST_L2, 5)
            inside = np.clip(dist / ef, 0, 1) ** 2
        # flat-fielding lifts the noise where the optics deliver less light (vignetted corners):
        # weight by the square of the light delivered, relative to the stack's middle
        if tp is not None:
            mid = float(np.percentile(tp[cov > 0.5], 90)) if (cov > 0.5).any() else 1.0
            light = np.clip(tp / max(mid, 1e-6), 0, 1) ** 2
        else:
            light = 1.0
        wmap = (w * inside * unsat ** 2 * light).astype(np.float32)
        if e is ref_e:
            wmap = np.maximum(wmap, 1e-6 * w * (cov > 0.5))      # the reference always fills its own field
        num += x * wmap[..., None]
        den += wmap
        agree.add(x, wmap, cov > 0.5)
        depth += w * inside * light
        cv_ = cov > 0.5
        brightest = np.where(cv_[..., None], np.maximum(brightest, x), brightest)
        covered |= cv_
        better = wmap > best_w
        dominant[better] = len(used)
        best_w = np.maximum(best_w, wmap)
        used.append({"night": e["night"], "group": e["group"], "frames": e["frames"],
                     "total_exposure_s": e["total_exposure_s"], "exposure_s": e["exposure_s"], "iso": e["iso"],
                     "matches": int(res["matches"]), "rms_px": round(2 * float(res["rms"]), 3),
                     "scale": round(float(res["scale"]), 5), "rotation_deg": round(float(res["rotation"]), 3),
                     "brightness_factor": round(k, 5), "star_flux_ratio": round(flux_ratio, 5),
                     "expected_from_exposure_iso": round(expected, 5),
                     "sky_offsets_rgb": [round(o, 4) for o in offsets], "noise": noise,
                     "relative_weight": None, "is_reference": e is ref_e,
                     **({"aligned_by": "same night"} if res.get("note") else {}),
                     "colour_vignetting": vign.get(id(e))})
        del img
    return agree, brightest, covered, den, depth, dominant, num, skipped, used


def _combine(brightest, covered, den, num, used):
    """The weighted mean of the stacks; where none has weight, the brightest value seen."""
    wsum = sum(1.0 / u["noise"] ** 2 for u in used)
    for u in used:
        u["relative_weight"] = round((1.0 / u["noise"] ** 2) / wsum, 4)
    with np.errstate(invalid="ignore", divide="ignore"):
        comb = (num / den[..., None]).astype(np.float32)
    has = den > 0
    comb = np.where(has[..., None], comb, np.where(covered[..., None], brightest, 0.0)).astype(np.float32)
    valid = covered

    return comb, valid


def _write_integration(agree, comb, depth, dominant, ins, optics, out_dir, settings, used, valid):
    """The integration's files: float32, FITS, the maps (weight, thin areas, colour agreement), previews and the
    contribution map."""
    out_dir.mkdir(parents=True, exist_ok=True)
    outs = ins["outputs"]
    images = []
    total_exp = sum(u["total_exposure_s"] for u in used)
    if outs.get("float32", True):
        images.append(_render.write_float(out_dir / "combined_float32.tif", comb))
    if outs.get("fits", True):
        images.append(_render.write_fits(out_dir / "combined.fits", comb, {
            "OBJECT": settings.get("_object_name"), "EXPTIME": total_exp, "STACKCNT": sum(u["frames"] for u in used),
            "PROGRAM": "deepskyproc", "NOTE": f"{len(used)} stacks, optics {optics}"}))
    # where the integration is thin (only some stacks cover it): finish crops these away
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = depth / max(float(np.percentile(depth[valid], 99)) if valid.any() else 1.0, 1e-30)
    # how much of the large-scale colour the stacks agree on (finish.sky_colour = "compare")
    keep, neff = agree.keep()
    np.savez_compressed(out_dir / "maps.npz", weight=np.clip(rel, 0, 4).astype(np.float16), covered=valid,
                        sky_colour_keep=keep.astype(np.float16), sky_colour_neff=neff.astype(np.float16),
                        sky_colour_block=np.int32(agree.f))
    pv = _render.previews(comb, valid, settings["render"], out_dir, "preview", ins["jpeg_quality"],
                          outs.get("tiff16", True))
    images += pv["images"]
    images.append(_contribution(dominant, valid, out_dir / "contribution.jpg", len(used)))
    return images, keep, pv, total_exp


def integrate_optics(optics: str, entries: list[dict], out_dir: Path, settings: dict, rep) -> dict:
    ins = settings["integrate"]
    t0 = time.time()
    ref_e = max(entries, key=lambda e: (e["total_exposure_s"], -e["fwhm_px"] if math.isfinite(e["fwhm_px"]) else 0))
    ref = _render.read_float(Path(ref_e["dir"]) / "stack_float32.tif")
    rmaps = _render.load_npz(Path(ref_e["dir"]) / "maps.npz")
    shape = ref.shape[:2]
    ref_cov = rmaps["coverage"].astype(np.float32)
    vign = {}
    if ins.get("colour_vignetting", True):
        ref, vign[id(ref_e)] = colour_vignetting(ref, ref_cov)
    ref_sat = rmaps["saturated"].astype(np.float32)
    ref_tp = rmaps["throughput"].astype(np.float32) if "throughput" in rmaps.files else None
    ref_st, ref_lum = _detect(ref, ref_sat > 0.01, ref_cov > 0.5)
    rep.info(f"{optics}: {len(entries)} stack(s); reference {ref_e['night']} {ref_e['group']} "
             f"({ref_e['total_exposure_s'] / 60:.1f} min)")

    (agree, brightest, covered, den, depth, dominant, num, skipped, used) = _add_stacks(
            entries, ins, optics, ref, ref_cov, ref_e, ref_lum, ref_sat, ref_st, ref_tp, rep, settings, shape,
            vign)
    if not used:
        return {"status": "nothing", "optics": optics, "skipped": skipped}
    comb, valid = _combine(brightest, covered, den, num, used)
    images, keep, pv, total_exp = _write_integration(agree, comb, depth, dominant, ins, optics, out_dir, settings,
                                                     used, valid)
    report = {"optics": optics, "reference": {"night": ref_e["night"], "group": ref_e["group"]},
              "stacks": used, "left_out": skipped, "total_exposure_s": total_exp,
              "frames": sum(u["frames"] for u in used), "white_balance_preview": pv["white_balance"],
              "hdr_filled_fraction": float((covered & (ref_sat > 0.01)).mean()),
              "colour_agreement": {"stacks": agree.n, "kept_median": (float(np.nanmedian(keep))
                                                                      if np.isfinite(keep).any() else None)},
              "seconds": round(time.time() - t0, 1)}
    write_json(out_dir / "report.json", report)
    rep.info(f"{optics}: {len(used)} stack(s), {report['frames']} frames, {total_exp / 60:.1f} min total")
    return {"status": "ok", "optics": optics, "stacks": len(used), "left_out": len(skipped),
            "total_exposure_s": total_exp, "images": images, "out": str(out_dir)}


def _same_night_match(st: dict, ref_st: dict, e: dict, used: list[dict], min_matches: int = 4) -> dict:
    """A stack with too few stars for the usual 8 matches: accepted with 4 when its rotation
    and scale agree with a stack of the same night already aligned (same camera orientation and
    optics, so a chance pattern is very unlikely to agree)."""
    res = _stars.match(st, ref_st, tol_px=1.5, min_matches=min_matches, scale_range=(0.2, 5.0))
    if not res["ok"]:
        return res
    for u in used:
        if u["night"] != e["night"]:
            continue
        drot = abs((float(res["rotation"]) - u["rotation_deg"] + 180) % 360 - 180)
        if drot < 1.0 and abs(float(res["scale"]) / u["scale"] - 1) < 0.005 and float(res["rms"]) < 1.0:
            res["note"] = (f"aligned on {res['matches']} stars, confirmed by {u['group']} of the same night "
                           f"(rotation {float(res['rotation']):.2f} vs {u['rotation_deg']:.2f} deg)")
            return res
    return {**res, "ok": False, "reason": f"only {res['matches']} stars matched, and no stack of the same night agrees"}


def _contribution(dominant: np.ndarray, valid: np.ndarray, path: Path, n: int) -> str:
    """Colour map of the stack with the highest weight at each pixel."""
    pal = np.array([[230, 159, 0], [86, 180, 233], [0, 158, 115], [240, 228, 66], [0, 114, 178],
                    [213, 94, 0], [204, 121, 167], [160, 160, 160]], np.float32) / 255
    f = max(1, dominant.shape[1] // 1200)
    d = dominant[::f, ::f]
    rgb = np.zeros(d.shape + (3,), np.float32)
    for i in range(n):
        rgb[d == i] = pal[i % len(pal)]
    rgb[~valid[::f, ::f]] = 0
    return _render.write_jpeg(path, rgb, 90)


def run_integrate(comb, out: Path, settings: dict, reporter=None) -> dict:
    from astrocore.events import Reporter
    rep = reporter or Reporter("deepskyproc")
    by_optics, notes = collect(comb, settings)
    for n in notes:
        rep.info(n)
    if not by_optics:
        return {"status": "nothing", "reason": "no stacks to integrate", "notes": notes}
    settings = {**settings, "_object_name": comb.object}
    results = []
    for optics, entries in sorted(by_optics.items()):
        r = integrate_optics(optics, entries, out / optics, settings, rep)
        results.append(r)
    summary = {"status": "ok" if any(r["status"] == "ok" for r in results) else "nothing",
               "object": comb.object, "nights": [s.night for s in comb.sessions],
               "results": [{k: v for k, v in r.items() if k != "images"} for r in results],
               "images": [i for r in results for i in r.get("images", [])], "notes": notes}
    write_json(out / "integrate.json", summary)
    return clean(summary)
