"""Stage 5: finish each integrated image: gradient removal, colour calibration, noise
reduction and stretching into finished pictures.

For every <object>\\combined\\<optics>\\combined_float32.tif (stage 4):

1. Crop to the largest rectangle that every part of the integration covers
   (ragged edges from differently framed nights go).
2. Background: the sky's gradients and leftover vignetting are modelled and
   subtracted. Built in: medians in a grid of cells (stars ignored), fitted with
   a smooth polynomial while cells brighter than the model (nebula, galaxy,
   cluster glow) are rejected round by round, so the fit follows the darkest,
   true-sky parts of the frame. A low order (finish.background_degree, 2) keeps
   it from eating faint nebulosity that fills the field. With GraXpert
   installed (finish.engine "auto" or "graxpert") its AI background extraction
   is used instead.
3. Colour: the camera's own colour matrix (read from one of the raw frames:
   daylight white balance, then camera RGB -> linear sRGB), then red and blue gains, and the
   sky is made neutral. The gains (finish.colour "auto"): with ASTAP installed and Gaia
   reachable (or cached), the picture is plate-solved and its stars' colours matched to Gaia's
   (photocolour.py: a blue cluster stays blue, reddened stars stay red); otherwise the average
   unsaturated star is made white (this also takes out a filter's tint, e.g. an L-Pro).
   "photometric" warns when it can't be done; "matrix" always uses the star balance.
4. Noise: a wavelet (a trous) shrinkage of luminance and, more strongly, of
   colour noise, scaled to the measured sky noise. With GraXpert, its AI
   denoising instead.
5. Stretch into three looks:
   natural   colour-preserving asinh stretch: sky dark grey, core may burn out
   hdr       large-scale brightness compressed first (multi-scale, in log
             space), so a bright core (the Trapezium) and the faint outskirts both show
   enhanced  hdr plus local contrast and stronger colour

Outputs in <combined>\\<optics>\\finished\\:
  natural.jpg/.tif, hdr.jpg/.tif, enhanced.jpg/.tif   16-bit TIFF and JPEG
  linear_calibrated_float32.tif, .fits                  background-removed, colour-calibrated,
                                                        denoised linear data (for your own processing)
  background_model.jpg, background_samples.jpg          what was subtracted, and the sky cells used
  compare.jpg                                           before / natural / hdr / enhanced
  chart.jpg                                             with a plate solve: RA/Dec grid, the NGC/IC/Messier
                                                        objects in the field, north, east, scale
  colour_calibration.jpg                                photometric colour: Gaia vs measured star colours
  report.json                                           crop, background fit, colour matrix and
                                                        gains, noise, stretch parameters, engine used
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

from . import frames as _frames
from . import render as _render
from . import stars as _stars
from .events import clean, write_json
from . import program as _program, SHARED_CALIBRATION_DIR


# --------------------------------------------------------------------------- crop

def largest_rectangle(mask: np.ndarray) -> tuple[int, int, int, int]:
    """Largest axis-aligned rectangle of True cells (row0, row1, col0, col1), histogram method."""
    h, w = mask.shape
    heights = np.zeros(w, np.int32)
    best = (0, 0, 0, 0, 0)
    for r in range(h):
        heights = np.where(mask[r], heights + 1, 0)
        stack: list[int] = []
        for c in range(w + 1):
            cur = heights[c] if c < w else 0
            while stack and heights[stack[-1]] >= cur:
                top = stack.pop()
                left = stack[-1] + 1 if stack else 0
                area = heights[top] * (c - left)
                if area > best[0]:
                    best = (area, r - heights[top] + 1, r + 1, left, c)
            stack.append(c)
    return best[1], best[2], best[3], best[4]


def auto_crop(valid: np.ndarray, weight: np.ndarray | None, min_depth: float, margin: float):
    """Rows/cols to keep: the largest rectangle with data (and at least min_depth of the full
    integration's weight, when a weight map exists), less a small margin."""
    good = valid.copy()
    if weight is not None and weight.shape == valid.shape and np.nanmax(weight) > 0:
        good &= weight >= min_depth * np.nanpercentile(weight[valid], 99)
    f = max(1, valid.shape[1] // 400)
    small = _frames.block_mean(good.astype(np.float32), f) > 0.999
    r0, r1, c0, c1 = largest_rectangle(small)
    if r1 <= r0 or c1 <= c0:
        return slice(None), slice(None)
    r0, r1, c0, c1 = r0 * f, r1 * f, c0 * f, c1 * f
    mh, mw = int((r1 - r0) * margin), int((c1 - c0) * margin)
    return slice(r0 + mh, r1 - mh), slice(c0 + mw, c1 - mw)


# --------------------------------------------------------------------------- banding

def deband(rgb: np.ndarray, valid: np.ndarray, scale: float = 48.0, threshold: float = 2.0,
           local: bool = True) -> tuple[np.ndarray, dict]:
    """Remove row (and column) banding: each row's offset from its surroundings, measured as
    the mean of the fine detail along the row (stars and bright structure left out), is
    subtracted -- but only where rows really differ more than lines of pixels in general do.
    The yardstick is the same measurement along diagonals, which share the image's noise,
    its faint stars and its resampling but not a row or column pattern. Works when the
    image's rows are the sensor's rows (frames not rotated against each other)."""
    import cv2
    out = rgb.copy()
    h, w = valid.shape
    yy, xx = np.mgrid[0:h, 0:w]
    groups = {"rows": yy.ravel(), "columns": xx.ravel(), "diag": (xx + yy).ravel(), "anti": (xx - yy + h).ravel()}
    info = {"rows": False, "columns": False, "strength": 0.0}
    hps, oks = [], []
    for k in range(3):
        ch = out[..., k]
        hp = ch - cv2.GaussianBlur(ch, (0, 0), scale)
        sig = _stars.robust_noise(np.where(valid, ch, np.nan)) or 1e-9
        ok = valid & (np.abs(hp) < 3 * sig)
        hps.append(np.where(ok, hp, 0.0).ravel())
        oks.append(ok.ravel())

    def line_means(k, g):
        n = np.bincount(groups[g], weights=oks[k].astype(np.float64))
        sm = np.bincount(groups[g], weights=hps[k])
        m = np.where(n > 0, sm / np.maximum(n, 1), 0.0)
        return m, n

    def spread(k, g):
        m, n = line_means(k, g)
        good = n >= 200
        z = m[good] * np.sqrt(n[good])                 # in units of the per-pixel scatter
        return float(np.std(z)) if good.sum() > 20 else 0.0
    for name in ("rows", "columns"):
        worst = 0.0
        offs = []
        for k in range(3):
            ref = 0.5 * (spread(k, "diag") + spread(k, "anti")) or 1e-9
            worst = max(worst, spread(k, name) / ref)
            m, n = line_means(k, name)
            offs.append(np.where(n >= 0.25 * (w if name == "rows" else h), m, 0.0))
        info[f"{name}_ratio"] = round(worst, 2)
        if worst > threshold:
            for k in range(3):
                o = offs[k][:, None] if name == "rows" else offs[k][None, :]
                out[..., k] = np.where(valid, out[..., k] - o, out[..., k])
            info[name] = True
            info["strength"] = max(info["strength"], round(worst, 2))
            # banding that changes along the line (a DSLR's rows drift in level from one side to
            # the other; undithered frames that drifted along the rows keep it in the stack, since
            # it moves with the sky): what is left is measured in windows of ~1/16 of the line,
            # blended smoothly, and removed while it still stands out from the diagonals
            if local:
                out, loc = _deband_local(out, valid, name, scale, threshold)
                info[f"{name}_local"] = loc
    return out, info


def _deband_local(rgb: np.ndarray, valid: np.ndarray, name: str, scale: float, threshold: float,
                  passes: int = 2) -> tuple[np.ndarray, dict]:
    """Row (or column) offsets that change along the line: measured in windows of ~1/16 of
    the line (Gaussian), only their line-to-line part, removed while that windowed
    measurement still stands out from the same measurement along the diagonals."""
    import cv2
    h, w = valid.shape
    sig_along = max(24.0, (w if name == "rows" else h) / 16.0)
    # measured on a copy shrunk d x along the lines (the window is ~200 px long): 4x faster
    d = 4 if sig_along >= 64 else 1
    small = (max(1, w // d), h) if name == "rows" else (w, max(1, h // d))
    shrink = (lambda a: cv2.resize(a, small, interpolation=cv2.INTER_AREA)) if d > 1 else (lambda a: a)
    grow = (lambda a: cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)) if d > 1 else (lambda a: a)
    sx, sy = (sig_along / d, 0.3) if name == "rows" else (0.3, sig_along / d)
    ax, ay = (0.3, scale / 4) if name == "rows" else (scale / 4, 0.3)
    hs, ws = small[1], small[0]
    rot = cv2.getRotationMatrix2D((ws / 2, hs / 2), 45, 1.0)

    def windowed(a, ok):
        num = cv2.GaussianBlur(a, (0, 0), sigmaX=sx, sigmaY=sy)
        den = cv2.GaussianBlur(ok, (0, 0), sigmaX=sx, sigmaY=sy)
        return num / np.maximum(den, 1e-3), den

    loc = {"applied": False, "window_px": round(sig_along, 1), "ratio": []}
    out = rgb.copy()
    for _ in range(passes):
        worst, fields = 0.0, []
        for k in range(3):
            ch = out[..., k]
            hp = ch - cv2.GaussianBlur(ch, (0, 0), scale)
            sig = _stars.robust_noise(np.where(valid, ch, np.nan)) or 1e-9
            ok = (valid & (np.abs(hp) < 3 * sig)).astype(np.float32)
            a = shrink((hp * ok).astype(np.float32))
            ok = shrink(ok)
            f, den = windowed(a, ok)
            f[den < 0.1] = 0
            # only line-to-line changes: what varies slowly across the lines is sky, not banding
            f = f - cv2.GaussianBlur(f, (0, 0), sigmaX=ax, sigmaY=ay)
            fields.append(grow(f))
            # the yardstick: the same windowed measurement along the diagonals
            fr, denr = windowed(cv2.warpAffine(a, rot, (ws, hs)), cv2.warpAffine(ok, rot, (ws, hs)))
            good, goodr = den > 0.5, denr > 0.5
            if good.sum() > 1000 and goodr.sum() > 1000:
                worst = max(worst, float(np.std(f[good])) /
                            (float(np.std((fr - cv2.GaussianBlur(fr, (0, 0), sigmaX=ax, sigmaY=ay))[goodr])) or 1e-9))
        loc["ratio"].append(round(worst, 2))
        if worst <= threshold:
            break
        for k in range(3):
            out[..., k] = np.where(valid, out[..., k] - fields[k], out[..., k])
        loc["applied"] = True
    return out, loc


# --------------------------------------------------------------------------- background (built in)

def _poly(y, x, h, w, degree):
    u, v = (x - w / 2) / w, (y - h / 2) / h
    terms = []
    for d in range(degree + 1):
        for i in range(d + 1):
            terms.append(u ** (d - i) * v ** i)
    return np.stack(terms, axis=-1)


def background_builtin(rgb: np.ndarray, valid: np.ndarray, degree: int, cells: int = 32,
                       sky_percentile: float = 60.0, k_hi: float = 1.5, k_lo: float = 3.0,
                       colour_detail: bool = False) -> dict:
    """Smooth per-colour sky model through the darkest, true-sky parts of the image.

    The frame is cut into about `cells` x `cells*h/w` cells; each cell's value is the median
    of its pixels (stars ignored). Fitting starts from the darker cells
    (<= sky_percentile) and repeats, rejecting cells more than k_hi sigma above the model
    (nebula, galaxy, cluster glow) or k_lo below (dust lanes, dark nebula), so the polynomial
    settles on the sky. All colours use the same cells; each gets its own fit."""
    h, w = rgb.shape[:2]
    c = max(8, int(round(w / cells)))
    gh, gw = h // c, w // c
    lum = rgb.mean(axis=2)
    ys, xs, vals = [], [], []
    for i in range(gh):
        for j in range(gw):
            sl = (slice(i * c, (i + 1) * c), slice(j * c, (j + 1) * c))
            v = valid[sl]
            if v.mean() < 0.9:
                continue
            ys.append((i + 0.5) * c)
            xs.append((j + 0.5) * c)
            vals.append([float(np.median(rgb[sl][..., k][v[...]])) for k in range(3)] +
                        [float(np.median(lum[sl][v]))])
    ys, xs, vals = np.array(ys), np.array(xs), np.array(vals)
    if len(vals) < 12:
        flat = np.median(rgb[valid], axis=0)
        return {"model": np.broadcast_to(flat, rgb.shape).astype(np.float32), "cells": (ys, xs, None),
                "degree": 0, "kept": 0, "total": int(len(vals))}
    lv = vals[:, 3]

    def settle(a, keep, rounds=12):
        for _ in range(rounds):
            if keep.sum() < a.shape[1] * 3:
                break
            coef, *_ = np.linalg.lstsq(a[keep], lv[keep], rcond=None)
            res = lv - a @ coef
            s = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) or 1e-9
            new = (res < k_hi * s) & (res > -k_lo * s)
            if new.sum() < a.shape[1] * 3 or (new == keep).all():
                break
            keep = new
        return keep

    # Darkness is judged against a model, not the whole frame: a strong gradient makes one side
    # brighter than any nebula-free cell elsewhere, and a global cut would throw that side out.
    # Start from the darker cells of each band across the frame (left to right and top to bottom),
    # settle a plane, then the full degree from where the plane left off.
    keep = np.zeros(len(lv), bool)
    for coord, size in ((xs, w), (ys, h)):
        band = np.minimum((coord / size * 4).astype(int), 3)
        for b in range(4):
            m = band == b
            if m.sum():
                keep |= m & (lv <= np.percentile(lv[m], sky_percentile))
    keep = settle(_poly(ys, xs, h, w, 1), keep)
    a = _poly(ys, xs, h, w, degree)
    keep = settle(a, keep)
    yy, xx = np.mgrid[0:h, 0:w]
    full = _poly(yy.astype(np.float32), xx.astype(np.float32), h, w, degree)
    model = np.empty_like(rgb)
    at_cells = np.empty((len(vals), 3))
    for k in range(3):
        ck, *_ = np.linalg.lstsq(a[keep], vals[keep, k], rcond=None)
        model[..., k] = (full @ ck).astype(np.float32)
        at_cells[:, k] = a @ ck
    out = {"model": model, "cells": (ys, xs, keep), "cell_px": c, "degree": degree,
           "kept": int(keep.sum()), "total": int(len(vals))}
    if colour_detail:
        # near the frame's edges, cells a little brighter than the fit also count as sky for the colour:
        # an edge or corner tint brings its own light (one colour of it) and the fit rejects it
        al = a @ np.linalg.lstsq(a[keep], lv[keep], rcond=None)[0]
        rl = lv - al
        sl = 1.4826 * float(np.median(np.abs(rl[keep] - np.median(rl[keep])))) or 1e-9
        edge = (np.minimum(np.minimum(xs, w - xs) / w, np.minimum(ys, h - ys) / h) < 0.12)
        use = keep | (edge & (rl < 6.0 * sl) & (rl > -k_lo * sl))
        model, cd = _colour_detail(model, vals[:, :3], at_cells, ys, xs, use, c, gh, gw, valid)
        cd["edge_cells_added"] = int((use & ~keep).sum())
        out["model"] = model
        out["colour_detail"] = cd
    return out


def _colour_detail(model: np.ndarray, vals: np.ndarray, at_cells: np.ndarray, ys, xs, keep, c: int,
                   gh: int, gw: int, valid: np.ndarray, sigma_cells: float = 1.5) -> tuple[np.ndarray, dict]:
    """The sky's colour where a polynomial can't follow it: a tint that rises over the last few
    hundred pixels of one edge or a corner (amplifier glow, a flat that doesn't quite match the
    lights at the edge of the field -- red, after the colour matrix multiplies it). The sky
    cells' colour left over after the polynomial (brightness itself left alone) is averaged over
    ~1.5 cells and added to the model as colour only. Cells the fit rejected (nebula, galaxy)
    take no part, so a nebula's own colour stays."""
    import cv2
    res = vals - at_cells
    chroma = res - res.mean(axis=1, keepdims=True)
    grid = np.zeros((gh, gw, 3), np.float32)
    wt = np.zeros((gh, gw), np.float32)
    gi = np.clip((ys / c - 0.5).round().astype(int), 0, gh - 1)
    gj = np.clip((xs / c - 0.5).round().astype(int), 0, gw - 1)
    grid[gi[keep], gj[keep]] = chroma[keep]
    wt[gi[keep], gj[keep]] = 1.0
    den = cv2.GaussianBlur(wt, (0, 0), sigma_cells, borderType=cv2.BORDER_REPLICATE)
    sm = np.stack([cv2.GaussianBlur(grid[..., k] * wt, (0, 0), sigma_cells, borderType=cv2.BORDER_REPLICATE)
                   for k in range(3)], -1) / np.maximum(den, 1e-3)[..., None]
    sm[den < 0.05] = 0
    # how far the cells' leftover colour stands above its scatter: only a coherent tint is taken
    scatter = 1.4826 * float(np.median(np.abs(chroma[keep] - np.median(chroma[keep], axis=0)))) or 1e-9
    peak = float(np.abs(sm).max())
    # the scatter of an average over ~2 sqrt(pi) sigma_cells cells' worth
    scatter_avg = scatter / (2.0 * math.sqrt(math.pi) * sigma_cells)
    info = {"applied": False, "peak": peak, "scatter": scatter_avg}
    if peak < 4.0 * scatter_avg:
        return model, info
    h, w = model.shape[:2]
    full = np.empty_like(model)
    for k in range(3):
        # cell centres sit at (i + 0.5) c: map the grid onto the frame, edges held
        big = cv2.resize(sm[..., k], (gw * c, gh * c), interpolation=cv2.INTER_LINEAR)
        full[..., k] = cv2.copyMakeBorder(big, 0, max(0, h - gh * c), 0, max(0, w - gw * c),
                                          cv2.BORDER_REPLICATE)[:h, :w]
    info["applied"] = True
    return (model + full).astype(np.float32), info


# --------------------------------------------------------------------------- GraXpert (optional)

def find_graxpert(fs: dict, library: Path | None) -> str | None:
    """GraXpert's executable: finish.graxpert_path, else the usual places, else PATH."""
    p = fs.get("graxpert_path")
    if p:
        return p if Path(p).exists() else None
    names = ["GraXpert-win64.exe", "GraXpert.exe", "GraXpert", "graxpert"]
    places = []
    if library is not None:
        places += [library / "_tools" / "GraXpert", library / "_tools"]
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(env):
            places += [Path(os.environ[env]) / "GraXpert", Path(os.environ[env]) / "Programs" / "GraXpert"]
    for d in places:
        for n in names:
            if (d / n).is_file():
                return str(d / n)
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def run_graxpert(exe: str, rgb: np.ndarray, cmd: str, args: list[str], timeout_s: int = 3600,
                 log=None) -> np.ndarray | None:
    """Run one GraXpert operation on an image; None if anything goes wrong (the caller falls back).

    The image goes in as 32-bit FITS scaled to 0..1 and comes back scaled up again."""
    scale = float(np.nanmax(rgb)) or 1.0
    with tempfile.TemporaryDirectory(prefix="astrocore_gx_") as td:
        src = Path(td) / "in.fits"
        _render.write_fits(src, np.clip(rgb / scale, 0, 1), {"PROGRAM": _program()})
        out = Path(td) / "out"
        cmdline = [exe, str(src), "-cli", "-cmd", cmd, "-output", str(out), *args]
        try:
            r = subprocess.run(cmdline, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout_s)
        except (OSError, subprocess.SubprocessError) as e:
            if log:
                log(f"GraXpert {cmd} could not run ({e}); using the built-in method")
            return None
        made = sorted(Path(td).glob("out*"))
        if r.returncode != 0 or not made:
            if log:
                tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
                log(f"GraXpert {cmd} failed (exit {r.returncode}: {' | '.join(tail)}); using the built-in method")
            return None
        try:
            img = _render.read_fits(made[0])
        except Exception as e:  # noqa: BLE001
            if log:
                log(f"GraXpert {cmd}: could not read its output ({e}); using the built-in method")
            return None
    if img.shape != rgb.shape or not np.isfinite(img).all():
        if log:
            log(f"GraXpert {cmd}: unexpected output {img.shape}; using the built-in method")
        return None
    return img.astype(np.float32) * np.float32(scale)


# --------------------------------------------------------------------------- colour

def camera_colour(raw_path: str | None) -> dict:
    """Daylight white balance and camera-RGB -> linear sRGB matrix of the camera that took raw_path."""
    out = {"source": None, "daylight_wb": [1.0, 1.0, 1.0], "matrix": np.eye(3).tolist()}
    if not raw_path or not Path(raw_path).exists():
        out["note"] = "no raw frame found: camera colour matrix not applied"
        return out
    if _frames.registered_reader(raw_path):
        # FITS from an astronomy camera, or a JPEG/TIFF/PNG: no camera matrix to apply (the
        # JPEG is already in sRGB); the star or photometric balance sets the colour
        out["info"] = f"{Path(raw_path).suffix.lower()} frames: no camera colour matrix (colour from the stars)"
        return out
    try:
        import rawpy
        with rawpy.imread(str(raw_path)) as raw:
            wb = [float(v) for v in raw.daylight_whitebalance[:3]]
            cam_xyz = np.asarray(raw.rgb_xyz_matrix, dtype=np.float64)[:3, :3]
            cmat = np.asarray(raw.color_matrix, dtype=np.float64)[:3, :3]
    except Exception as e:  # noqa: BLE001
        out["note"] = f"could not read the camera colour data ({e}): matrix not applied"
        return out
    m, w2 = rgb_cam_from_xyz(cam_xyz)
    if m is None and np.isfinite(cmat).all() and abs(np.linalg.det(cmat)) > 1e-3:
        m = cmat                                  # some cameras only have it this way
    if m is None:
        out["note"] = "the raw file has no colour matrix for this camera: matrix not applied"
        return out
    if not (len(wb) == 3 and min(wb) > 0 and np.isfinite(wb).all()):
        wb = w2                                   # daylight balance implied by the matrix
    out.update(source=str(raw_path), daylight_wb=[w / wb[1] for w in wb], matrix=m.tolist())
    return out


XYZ_FROM_SRGB = np.array([[0.412453, 0.357580, 0.180423],
                          [0.212671, 0.715160, 0.072169],
                          [0.019334, 0.119193, 0.950227]])


def rgb_cam_from_xyz(cam_xyz: np.ndarray):
    """Camera RGB -> linear sRGB matrix from the camera's XYZ -> camera matrix (the Adobe
    coefficients LibRaw keeps for each model), as dcraw/LibRaw build it: camera-from-sRGB,
    rows normalised so white stays white after the daylight balance, inverted.
    Returns (matrix, daylight balance implied by it) or (None, None)."""
    if cam_xyz.shape != (3, 3) or not np.isfinite(cam_xyz).all() or not np.abs(cam_xyz).sum():
        return None, None
    cam_rgb = cam_xyz @ XYZ_FROM_SRGB
    rows = cam_rgb.sum(axis=1)
    if (np.abs(rows) < 1e-6).any():
        return None, None
    try:
        m = np.linalg.inv(cam_rgb / rows[:, None])
    except np.linalg.LinAlgError:
        return None, None
    wb = (1.0 / rows).tolist()
    return m, wb


def sky_levels(rgb: np.ndarray, valid: np.ndarray, pct: float = 30.0, sigma: float = 8.0) -> np.ndarray:
    """Each colour's level on the darkest sky, chosen and measured on a smoothed copy (stars
    left out), so noise neither picks the pixels nor biases the levels."""
    import cv2
    f = 2
    v = _frames.block_mean(valid.astype(np.float32), f) > 0.99
    sm = np.stack([cv2.GaussianBlur(_frames.block_mean(rgb[..., k], f), (0, 0), sigma / f) for k in range(3)], axis=2)
    L = sm.mean(axis=2)
    lv = L[v]
    if lv.size < 100:
        return np.zeros(3, np.float32)
    dark = v & (L <= np.percentile(lv, pct))
    return np.array([np.median(sm[..., k][dark]) for k in range(3)], np.float32)


def apply_matrix(rgb: np.ndarray, wb, m) -> np.ndarray:
    x = rgb * np.asarray(wb, np.float32)
    return np.einsum("hwc,kc->hwk", x, np.asarray(m, np.float32), optimize=True).astype(np.float32)


def _centroids(ch: np.ndarray, xs: np.ndarray, ys: np.ndarray, r: int) -> np.ndarray:
    """Intensity-weighted centres of the stars near (xs, ys) in one channel (local background
    removed, two passes re-centred), NaN where it can't be measured."""
    h, w = ch.shape
    out = np.full((len(xs), 2), np.nan)
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        if not (math.isfinite(x) and math.isfinite(y)):
            continue                              # no starting position (not measured in green)
        cx, cy = x, y
        for _ in range(2):
            x0, y0 = int(round(cx)) - r, int(round(cy)) - r
            if x0 < 1 or y0 < 1 or x0 + 2 * r + 1 >= w - 1 or y0 + 2 * r + 1 >= h - 1:
                break
            box = ch[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1].astype(np.float64)
            edge = np.concatenate([box[0], box[-1], box[1:-1, 0], box[1:-1, -1]])
            v = np.clip(box - np.median(edge), 0, None)
            tot = v.sum()
            if tot <= 0:
                break
            yy, xx = np.mgrid[0:2 * r + 1, 0:2 * r + 1]
            cx, cy = x0 + (v * xx).sum() / tot, y0 + (v * yy).sum() / tot
        else:
            out[i] = (cx, cy)
    return out


def align_colours(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Lateral chromatic aberration: a lens images red and blue at a slightly different scale
    (and position) than green, so stars get coloured fringes. The red and blue images are
    matched to green with a similarity transform fitted to star centres across the field."""
    import cv2
    lum = _frames.block_mean(rgb[..., 1], 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=15, max_stars=400, valid=v2)
    info = {"applied": False, "stars": 0}
    if st["count"] < 30:
        info["reason"] = "too few stars"
        return rgb, info
    fw = _stars.shape_stats(st)["fwhm"] * 2
    r = int(np.clip(round(1.5 * (fw if math.isfinite(fw) else 4.0)), 3, 12))
    xs, ys = 2 * st["x"] + 0.5, 2 * st["y"] + 0.5
    keep = ~st["sat"]
    if sat is not None:
        keep &= np.array([not sat[max(0, int(y) - 2):int(y) + 3, max(0, int(x) - 2):int(x) + 3].any()
                          for x, y in zip(xs, ys, strict=True)])
    xs, ys = xs[keep], ys[keep]
    g = _centroids(rgb[..., 1], xs, ys, r)
    out = rgb.copy()
    for k, name in ((0, "red"), (2, "blue")):
        c = _centroids(rgb[..., k], g[:, 0], g[:, 1], r)
        ok = np.isfinite(g).all(axis=1) & np.isfinite(c).all(axis=1)
        if ok.sum() < 30:
            continue
        src, dst = g[ok], c[ok]                  # green position -> where the same star is in this colour
        use = np.ones(len(src), bool)
        for _ in range(4):
            m = _stars.similarity_lsq(src[use], dst[use])
            res = np.hypot(*(_stars.apply(m, src) - dst).T)
            sd = 1.4826 * float(np.median(res[use])) or 1e-6
            use = res < max(3 * sd, 0.3)
        before = float(np.median(np.hypot(*(dst - src)[use].T)))
        after = float(np.median(res[use]))
        info[name] = {"scale": round(float(math.hypot(m[0, 0], m[1, 0])), 6), "shift_px": [round(float(m[0, 2]), 3), round(float(m[1, 2]), 3)],
                      "misalignment_px": round(before, 3), "after_px": round(after, 3), "stars": int(use.sum())}
        if before > 0.25 and after < 0.7 * before:
            # the colour's value at each green position x is found at m(x) in the colour image
            out[..., k] = cv2.warpAffine(rgb[..., k], m.astype(np.float64), (rgb.shape[1], rgb.shape[0]),
                                         flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP,
                                         borderMode=cv2.BORDER_REFLECT)
            info["applied"] = True
    info["stars"] = int(len(xs))
    return out, info


class ColourBook:
    """The star colour balance measured on each target, per camera and optics, kept in the
    library (_processed/_calibration/<SHARED_CALIBRATION_DIR>/colour_balance.json). A field whose stars are
    not a typical mix -- a young cluster of hot blue stars like the Pleiades, or very few stars
    -- can't be balanced on itself; the balance the same camera and optics gave on other
    targets is the reference then."""

    def __init__(self, library: Path, settings: dict):
        gen = settings["general"]
        self.path = Path(library) / gen["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / "colour_balance.json"

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # a balance is a reference for other targets only when it rests on enough stars on dark sky
    # (older rows don't say how many were on dark sky: they need more stars)
    TRUSTED_DARK, TRUSTED_OLD = 40, 150

    @classmethod
    def _trusted(cls, r: dict) -> bool:
        if "dark_stars" in r:
            return int(r["dark_stars"]) >= cls.TRUSTED_DARK
        return int(r.get("stars", 0)) >= cls.TRUSTED_OLD

    def reference(self, key: str, exclude: str = "") -> dict | None:
        rows = [r for r in self._load().get(key, []) if r.get("object") != exclude and self._trusted(r)]
        return self._combine(rows)

    def camera_reference(self, key: str, exclude: str = "") -> dict | None:
        """The balance this camera gave with its other optics ("<camera>|<optics>" keys): for optics
        that have no trusted balance of their own yet. A telescope or a lens changes the colour of
        the light far less than a field of unusual stars or a bright nebula changes a balance."""
        cam = key.split("|", 1)[0]
        data = self._load()
        rows = []
        for k, rs in data.items():
            if k != key and k.split("|", 1)[0] == cam and cam:
                rows += [dict(r, optics=k.split("|", 1)[-1]) for r in rs
                         if r.get("object") != exclude and self._trusted(r)]
        ref = self._combine(rows)
        if ref:
            ref["optics"] = sorted({r["optics"] for r in rows})
        return ref

    @staticmethod
    def _combine(rows: list) -> dict | None:
        if not rows:
            return None
        g = np.array([r["gains"] for r in rows], np.float64)
        w = np.array([max(r.get("stars", 1), 1) for r in rows], np.float64)
        lg = np.log(np.clip(g, 1e-3, None))
        # weighted median of each colour's gain (in log)
        med = []
        for k in range(3):
            o = np.argsort(lg[:, k])
            c = np.cumsum(w[o])
            med.append(float(np.exp(lg[o[np.searchsorted(c, c[-1] / 2)], k])))
        return {"gains": med, "targets": [r["object"] for r in rows], "stars": int(w.sum())}

    def remove(self, key: str, obj: str) -> None:
        data = self._load()
        if key in data and any(r.get("object") == obj for r in data[key]):
            data[key] = [r for r in data[key] if r.get("object") != obj]
            try:
                write_json(self.path, data)
            except OSError:
                pass

    def record(self, key: str, obj: str, gains, stars: int, dark_stars: int | None = None) -> None:
        data = self._load()
        rows = [r for r in data.get(key, []) if r.get("object") != obj]
        row = {"object": obj, "gains": [round(float(v), 5) for v in gains], "stars": int(stars),
               "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if dark_stars is not None:
            row["dark_stars"] = int(dark_stars)
        rows.append(row)
        data[key] = rows
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.path, data)
        except OSError:
            pass


def choose_balance(own: np.ndarray, n_stars: int, ref: dict | None, mode: str, fs: dict,
                   dark_stars: int | None = None) -> tuple[np.ndarray, dict]:
    """The star colour balance to use: the image's own, or the camera+optics reference.

    auto: the image's own unless it rests on few stars or differs from the reference by more
    than finish.balance_tolerance (then the reference, when there is one). image / equipment:
    always that one (equipment falls back to the image's own without a reference)."""
    own = np.asarray(own, np.float32)
    info = {"source": "image", "image_gains": [float(v) for v in own], "image_stars": int(n_stars)}
    if ref:
        info["equipment_gains"] = [float(v) for v in ref["gains"]]
        info["equipment_targets"] = ref["targets"]
    if mode == "image" or ref is None:
        return own, info
    rg = np.asarray(ref["gains"], np.float32)
    if mode == "equipment":
        info["source"] = "equipment"
        return rg, info
    dev = float(np.max(np.abs(np.log(np.clip(own, 1e-3, None) / np.clip(rg, 1e-3, None)))))
    info["deviation"] = round(dev, 3)
    gear = (f"this camera with its {', '.join(ref['optics'])} optics" if ref.get("optics")
            else "this camera and optics")
    trust = n_stars if dark_stars is None else dark_stars
    if dark_stars is not None:
        info["image_dark_sky_stars"] = int(dark_stars)
    few = trust < fs["balance_min_stars"]
    # the reference wins only when it rests on more stars than the image itself
    if (few or dev > math.log(fs["balance_tolerance"])) and ref["stars"] > trust:
        why = ((f"only {trust} stars on dark sky to balance on (stars inside a bright nebula take on its colour)"
                if dark_stars is not None and dark_stars < n_stars else f"only {n_stars} stars to balance on")
               + f"; {gear} gave x{rg[0]:.2f} / x{rg[2]:.2f} on {', '.join(ref['targets'])}"
               if few else
               f"its stars ask for red x{own[0]:.2f} blue x{own[2]:.2f}, unlike the x{rg[0]:.2f} / x{rg[2]:.2f} "
               f"{gear} gave on {', '.join(ref['targets'])} (a field of unusual stars, e.g. a "
               "young cluster of hot blue stars, or stars inside a bright nebula)")
        info["source"] = "equipment"
        if ref.get("optics"):
            info["equipment_optics"] = ref["optics"]
        info["note"] = f"star colour balance: {why}; using that balance instead"
        return rg, info
    return own, info


def star_photometry(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None,
                    max_stars: int = 400) -> dict | None:
    """Unsaturated stars' fluxes in each colour (aperture radius ~1.5 FWHM, local annulus
    background), at full-resolution positions; None with fewer than 10 stars detected.
    "use": stars to trust - those on dark sky when there are 10 of them (inside a bright
    nebula the annulus can't follow the glow, which tints the measurement), else all;
    "dark": how many are on dark sky."""
    lum = _frames.block_mean(rgb.mean(axis=2), 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=10, max_stars=max_stars, valid=v2)
    if st["count"] < 10:
        return None
    fw = _stars.shape_stats(st)["fwhm"] * 2
    r = float(np.clip(1.5 * (fw if math.isfinite(fw) else 4.0), 4.0, 15.0))
    L = rgb.mean(axis=2)
    sky = float(np.percentile(L[valid], 30))
    mad = 1.4826 * float(np.median(np.abs(L[valid] - np.median(L[valid]))))
    xs, ys = 2 * st["x"] + 0.5, 2 * st["y"] + 0.5
    flux = np.stack([_stars.aperture_flux(rgb[..., k], xs, ys, r) for k in range(3)], axis=1)
    ok = np.isfinite(flux).all(axis=1) & (flux > 0).all(axis=1) & ~st["sat"]
    dark = np.zeros(len(xs), bool)
    h, w = L.shape
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        xi, yi = int(x), int(y)
        if not ok[i]:
            continue
        if sat is not None and sat[max(0, yi - 2):yi + 3, max(0, xi - 2):xi + 3].any():
            ok[i] = False
            continue
        box = L[max(0, yi - 15):yi + 16, max(0, xi - 15):xi + 16]
        dark[i] = np.median(box) < sky + 3 * mad
    use = ok & dark if (ok & dark).sum() >= 10 else ok
    return {"x": xs, "y": ys, "flux": flux, "use": use, "r": r, "dark": int((ok & dark).sum())}


def star_balance(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Gains that make the median unsaturated star white; (gains, stars used)."""
    g, n, _dark = star_balance_ex(rgb, valid, sat)
    return g, n


def star_balance_ex(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None) -> tuple[np.ndarray, int, int]:
    """As star_balance, plus how many of the stars were on dark sky."""
    ph = star_photometry(rgb, valid, sat)
    if ph is None:
        return np.ones(3, np.float32), 0, 0
    flux, use = ph["flux"], ph["use"]
    if use.sum() < 10:
        return np.ones(3, np.float32), int(use.sum()), ph["dark"]
    ratios = flux[use] / flux[use][:, 1:2]
    med = np.median(ratios, axis=0)
    g = 1.0 / np.clip(med, 0.2, 5.0)
    return (g / g[1]).astype(np.float32), int(use.sum()), ph["dark"]


# --------------------------------------------------------------------------- noise (built in)

_B3 = np.array([1, 4, 6, 4, 1], np.float32) / 16
# noise of each a trous scale relative to the image's pixel noise (B3 spline, white noise)
_SCALE_NOISE = [0.889, 0.200, 0.086, 0.041, 0.020, 0.010]


def _atrous(x: np.ndarray, scales: int) -> list[np.ndarray]:
    import cv2
    planes, cur = [], x.astype(np.float32)
    for j in range(scales):
        step = 2 ** j
        k = np.zeros(4 * step + 1, np.float32)
        k[::step] = _B3
        nxt = cv2.sepFilter2D(cur, -1, k, k, borderType=cv2.BORDER_REFLECT)
        planes.append(cur - nxt)
        cur = nxt
    planes.append(cur)
    return planes


def denoise_builtin(rgb: np.ndarray, valid: np.ndarray, strength: float, colour_strength: float,
                    scales: int = 5) -> dict:
    """Wavelet shrinkage: luminance gently, colour (chrominance) more, both scaled to the noise.

    Thresholds are k x the noise of each scale, k falling with scale; soft thresholding keeps
    real structure that stands above the noise (it is measured on the sky, so bright regions,
    whose signal dwarfs it, are hardly touched)."""
    import cv2
    w1 = _atrous(rgb.mean(axis=2), 1)[0]
    sigma = 1.4826 * float(np.median(np.abs(w1[valid]))) / _SCALE_NOISE[0]
    # small dark specks (a pixel or two far below everything around them) are too strong for
    # shrinkage and would stay as black dots in the stretched picture: fill them from their
    # surroundings (median of a 7 x 7 neighbourhood)
    rgb = rgb.copy()
    lum0 = np.ascontiguousarray(rgb.mean(axis=2), dtype=np.float32)
    around = cv2.medianBlur(lum0, 5)
    pit = (lum0 < around - 4.0 * sigma) & valid
    pit = cv2.dilate(pit.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & valid
    if pit.any():
        for k in range(3):
            ch = np.ascontiguousarray(rgb[..., k], dtype=np.float32)
            fill = cv2.medianBlur(ch, 5)
            fill = cv2.medianBlur(fill, 5)
            ch[pit] = fill[pit]
            rgb[..., k] = ch
    lum = rgb.mean(axis=2)
    chroma = rgb - lum[..., None]
    out_l = np.zeros_like(lum)
    kth = [3.0, 2.0, 1.5, 1.0, 0.7, 0.5]
    planes = _atrous(lum, scales)
    # noise at each scale, measured on the faint sky: in a stacked, demosaiced and resampled
    # image it is blotchy -- stronger at coarse scales than white noise would be -- and a
    # threshold scaled for white noise leaves that grain in. Capped at 2x the white-noise level,
    # so faint real structure (which also sits on the sky) isn't counted as noise.
    sky_l = valid & (lum <= np.percentile(lum[valid], 60))
    sub = (slice(None, None, 2), slice(None, None, 2))
    for j, p in enumerate(planes[:-1]):
        white = sigma * _SCALE_NOISE[min(j, len(_SCALE_NOISE) - 1)]
        meas = 1.4826 * float(np.median(np.abs(p[sub][sky_l[sub]])))
        t = strength * kth[j] * min(max(white, meas), 2.0 * white)
        out_l += np.sign(p) * np.maximum(np.abs(p) - t, 0)
    out_l += planes[-1]
    out_c = np.empty_like(chroma)
    cscales = scales + 1                    # colour blotches reach larger scales than brightness noise
    # colour noise is measured at every scale on the faint sky: the colour matrix amplifies it, and
    # demosaicing and resampling make it blotchy (more of it at coarse scales than white noise has)
    sky = valid & (lum <= np.percentile(lum[valid], 60))
    sub = (slice(None, None, 2), slice(None, None, 2))
    for k in range(3):
        planes = _atrous(chroma[..., k], cscales)
        acc = planes[-1].copy()
        for _j, p in enumerate(planes[:-1]):
            sj = 1.4826 * float(np.median(np.abs(p[sub][sky[sub]])))
            t = colour_strength * 2.0 * sj      # the same multiple of the noise at every scale
            acc += np.sign(p) * np.maximum(np.abs(p) - t, 0)
        out_c[..., k] = acc
    # where the signal is weak, average colour over a wider area (luminance-weighted), so no
    # coloured speckle remains in the faint parts; bright regions keep their sharp colour
    import cv2
    if colour_strength > 0:
        s_px = 4.0 + 6.0 * colour_strength
        # stars (small, clearly above their surroundings) keep their own colour and take no part
        # in the averaging, so they don't paint a coloured glow onto the sky around them
        compact = (out_l - cv2.GaussianBlur(out_l, (0, 0), 6.0)) > 6.0 * sigma
        grown = cv2.dilate(compact.astype(np.uint8), np.ones((5, 5), np.uint8))
        star = cv2.GaussianBlur(grown.astype(np.float32), (0, 0), 1.5)[..., None]
        halo = cv2.dilate(grown, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))).astype(np.float32)
        # where the signal is faint, colour is the local average of the colour itself -- a plain
        # (linear) average, so the noise can't bias it: averaging colour *ratios* against a
        # brightness that is clipped at zero would tint the faint sky with the noisiest colour
        wt = (1.0 - halo) * valid + 1e-6
        den = cv2.GaussianBlur(wt, (0, 0), s_px)
        sm = np.empty_like(out_c)
        for k in range(3):
            sm[..., k] = cv2.GaussianBlur(out_c[..., k] * wt, (0, 0), s_px) / np.maximum(den, 1e-12)
        snr = cv2.GaussianBlur(out_l, (0, 0), 2.0) / sigma
        keep = np.clip((snr - 5.0) / 60.0, 0, 1)[..., None]       # 0 at SNR 5, 1 at SNR 65
        out_c = keep * out_c + (1 - keep) * sm
        # where there is nothing but sky (no detectable signal even averaged over ~16 px), its
        # colour is the sky's -- neutral after the background is removed -- so it is averaged over
        # a much larger area (~2% of the width): no large colour blotches in thin data
        big = max(20.0, 0.02 * out_l.shape[1])
        ls = cv2.GaussianBlur(out_l, (0, 0), 8.0)
        sky_ls = valid & (lum <= np.percentile(lum[valid], 60))
        n8 = 1.4826 * float(np.median(np.abs(ls[sky_ls] - np.median(ls[sky_ls])))) or sigma
        snr8 = (ls - float(np.median(ls[sky_ls]))) / n8
        den2 = cv2.GaussianBlur(wt, (0, 0), big)
        sm2 = np.empty_like(out_c)
        for k in range(3):
            sm2[..., k] = cv2.GaussianBlur(out_c[..., k] * wt, (0, 0), big) / np.maximum(den2, 1e-12)
        keep2 = np.clip((snr8 - 1.0) / 4.0, 0, 1)[..., None]       # pure sky (< 1 sigma): fully averaged
        out_c = keep2 * out_c + (1 - keep2) * sm2
        out_c = star * chroma + (1 - star) * out_c
    return {"rgb": (out_l[..., None] + out_c).astype(np.float32), "noise": sigma}


def _smoothstep(t: np.ndarray, a: float, b: float) -> np.ndarray:
    u = np.clip((t - a) / (b - a), 0, 1)
    return (u * u * (3 - 2 * u)).astype(np.float32)


def _starless_large(ch: np.ndarray, valid: np.ndarray, f: int = 4, size: int = 11) -> np.ndarray:
    """Large-scale brightness without stars: a median over ~f x size px (on a 1/f copy), smoothed."""
    import cv2
    from scipy import ndimage as ndi
    h, w = ch.shape
    small = cv2.resize(np.ascontiguousarray(np.where(valid, ch, 0), np.float32), (max(1, w // f), max(1, h // f)),
                       interpolation=cv2.INTER_AREA)
    small = ndi.median_filter(small, size=size, mode="reflect")
    small = cv2.GaussianBlur(small, (0, 0), 2.0)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def clean_background(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict) -> tuple[np.ndarray, np.ndarray, dict]:
    """A clean, dark sky without touching what is really there (finish.background_smoothing).

    Where the picture holds only sky -- no nebula or galaxy above the sky's noise, even averaged
    over ~8 px, and no star -- brightness and colour are replaced by their local average over
    ~sky_smoothing_px (averaged over sky only, so no light spreads in from the nebula or the stars),
    plus finish.sky_grain of the original texture so the sky doesn't look painted. The blotches
    left after noise reduction (4-60 px across) and the dark specks (noise lows that a stretch
    would turn into black dots) go with it. Nebula, galaxy and stars are left as they are; faint
    signal fades from one to the other between 2 and 6 noise levels.

    Returns (picture, signal map 0..1: 1 = left as it was, info)."""
    import cv2
    strength = float(fs.get("background_smoothing", 1.0) or 0.0)
    info = {"applied": False}
    if strength <= 0 or valid.sum() < 1000:
        return rgb, np.ones(valid.shape, np.float32), info
    L = np.ascontiguousarray(rgb.mean(axis=2), np.float32)
    B = _starless_large(L, valid)
    R = L - B
    n1 = max(noise, 1e-12)
    # stars and other small things clearly above their surroundings (with their glow)
    k = _smoothstep(R / n1, 3.0, 7.0)
    k = np.clip(np.maximum(k, 1.5 * cv2.GaussianBlur(k, (0, 0), 2.0)), 0, 1)
    k = np.maximum(k, cv2.dilate(k, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) * 0.8)
    # faint extended signal: brightness without stars, averaged over ~8 px, against the sky's noise there
    starless = np.where(k > 0.15, B, L).astype(np.float32)
    Ls = cv2.GaussianBlur(starless, (0, 0), 8.0)
    skyreg = valid & (B <= np.percentile(B[valid], 40))
    s0 = float(np.median(Ls[skyreg]))
    d = (Ls - B)[skyreg]
    n8 = 1.4826 * float(np.median(np.abs(d - np.median(d))))
    n8 = max(n8, 1e-3 * n1)
    w = _smoothstep((np.maximum(Ls, B) - s0) / n8, 2.0, 6.0)
    g = np.maximum(w, k)
    g[~valid] = 1.0
    out = rgb.copy()
    # dark specks in the sky: filled from their surroundings
    around = cv2.medianBlur(L, 5)
    pit = (L < around - 3.5 * n1) & (g < 0.5) & valid
    n_pits = int(cv2.connectedComponents(pit.astype(np.uint8))[0]) - 1 if pit.any() else 0
    pit = cv2.dilate(pit.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & valid & (g < 0.5)
    if pit.any():
        for c in range(3):
            ch = np.ascontiguousarray(out[..., c], np.float32)
            fill = cv2.medianBlur(cv2.medianBlur(ch, 5), 5)
            ch[pit] = fill[pit]
            out[..., c] = ch
    # the sky's local average, over sky only
    sig = float(fs.get("sky_smoothing_px", 12.0)) * min(strength, 2.0)
    wt = ((1.0 - g) * valid).astype(np.float32) + 1e-6
    den = cv2.GaussianBlur(wt, (0, 0), sig)
    grain = float(np.clip(fs.get("sky_grain", 0.25), 0.0, 1.0))
    keep = g[..., None] + (1 - g[..., None]) * grain
    for c in range(3):
        ch = np.ascontiguousarray(out[..., c], np.float32)
        avg = cv2.GaussianBlur(ch * wt, (0, 0), sig) / den
        out[..., c] = avg + (ch - avg) * keep[..., 0]
    # small stars keep red and blue edges from demosaicing and registration (too faint to be
    # repainted one colour): their colour is averaged over ~2 px, so each is one colour
    if fs.get("star_fringes", True):
        Lo = out.mean(axis=2)
        ks = k[..., None]
        for c in range(3):
            ch = np.ascontiguousarray(out[..., c] - Lo, np.float32)
            out[..., c] = Lo + ks[..., 0] * cv2.GaussianBlur(ch, (0, 0), 1.5) + (1 - ks[..., 0]) * ch
    out[~valid] = 0
    after = _stars.robust_noise(np.where(skyreg, out.mean(axis=2), np.nan))
    info = {"applied": True, "smoothing_px": round(sig, 1), "grain": grain, "specks_filled": n_pits,
            "sky_fraction": round(float((g[valid] < 0.5).mean()), 3), "sky_noise_before": float(n1),
            "sky_noise_after": float(after)}
    return out.astype(np.float32), g, info


# --------------------------------------------------------------------------- stretches

def _solve_asinh(x0: float, target: float) -> float:
    """Softening a such that asinh(a x0) / asinh(a) = target (sky lands at target)."""
    if x0 <= 0:
        return 1000.0
    lo, hi = -5.0, 25.0
    for _ in range(80):
        mid = (lo + hi) / 2
        a = math.exp(mid)
        y = math.asinh(a * x0) / math.asinh(a)
        lo, hi = (lo, mid) if y > target else (mid, hi)      # y grows with a
    return math.exp((lo + hi) / 2)


def colour_stretch(rgb: np.ndarray, lum_new: np.ndarray, lum_old: np.ndarray, saturation,
                   keep_colour: np.ndarray | None = None) -> np.ndarray:
    """New brightness, same colour ratios; channels that would exceed 1 are scaled down together.

    saturation: a number, or a per-pixel map. keep_colour (0..1 per pixel): where stars were
    given their true colour, they keep it in the highlights instead of fading to white."""
    ratio = rgb / np.maximum(lum_old, 1e-12)[..., None]
    # highlights fade to white (as on film or a sensor): otherwise a strongly coloured star halo
    # whose top channel would pass 1 is scaled down and looks darker than the white core
    t = np.clip((lum_new - 0.6) / 0.4, 0, 1)[..., None] ** 2
    if keep_colour is not None:
        t = t * (1 - keep_colour[..., None])
    ratio = ratio * (1 - t) + t
    if isinstance(saturation, np.ndarray) and saturation.ndim == 2:
        saturation = saturation[..., None]
    out = lum_new[..., None] * ratio
    mean = out.mean(axis=2, keepdims=True)
    out = mean + saturation * (out - mean)
    mx = out.max(axis=2, keepdims=True)
    out = np.where(mx > 1, out / np.maximum(mx, 1e-12), out)
    return np.clip(out, 0, 1).astype(np.float32)


def darken_sky(y: np.ndarray, s_from: float, s_to: float) -> np.ndarray:
    """A smooth, monotonic curve on a stretched brightness (0..1) that moves the sky from s_from
    to s_to: below the sky everything scales down with it; just above the sky the curve keeps
    about the stretch's own slope, so faint nebulosity keeps its brightness difference from the
    sky (and gains contrast against the now darker sky), then rejoins the stretch (90 % at 2.5x
    the sky, unchanged at 1)."""
    if s_to >= s_from or s_from <= 0:
        return y
    from scipy.interpolate import PchipInterpolator
    k = min(2.5 * s_from, 0.7)
    xs = [0.0, 0.5 * s_from, s_from, k, 1.0]
    ys = [0.0, 0.5 * s_to * 0.8, s_to, k - 0.1 * k * (1 - s_to / s_from), 1.0]
    grid = np.linspace(0, 1, 4097)
    lut = PchipInterpolator(xs, ys)(grid)
    return np.interp(np.clip(y, 0, 1), grid, lut).astype(np.float32)


def stretch_natural(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, white_pct: float = 99.995,
                    lum: np.ndarray | None = None, star_share: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Colour-preserving asinh stretch with auto-stretch statistics: the black point
    shadows_mad MADs below the median brightness, the median at sky_level (as Siril's and
    PixInsight's auto-stretch do, but with an asinh curve, which keeps colours)."""
    L = rgb.mean(axis=2) if lum is None else lum
    v = L[valid][::max(1, int(valid.sum()) // 2_000_000)]
    med = float(np.median(v))
    mad = 1.4826 * float(np.median(np.abs(v - med)))
    black = med - fs["shadows_mad"] * max(mad, noise)
    white = float(np.percentile(v, white_pct))
    x = (L - black) / max(white - black, 1e-12)
    x0 = (med - black) / max(white - black, 1e-12)
    # a soft toe instead of a hard clip at the black point: the darkest noise fades to near
    # black instead of becoming pure black specks
    toe = 0.35 * x0
    x = np.where(x > toe, x, toe * np.exp(np.clip(x / toe - 1.0, -30, 0)))
    # the stretch itself puts the sky at stretch_level (bright enough to lift faint nebulosity); a
    # curve then takes the sky down to sky_level while what stands above it keeps (and gains)
    # its contrast -- a dark sky without dimming the faint parts. The clean sky (clean_background)
    # is what lets the curve be this steep just above the sky.
    s_str = float(fs.get("stretch_level") or fs["sky_level"])
    a = _solve_asinh(x0, s_str)
    y = np.arcsinh(a * x) / math.asinh(a)
    y = darken_sky(y, s_str, float(fs["sky_level"]))
    # colour as each channel's departure from the brightness, relative to the brightness above
    # the black point -- but never relative to less than a few noise levels: near the black
    # point that ratio would swing wildly with the noise, and clipping its negative half would
    # tint the sky with the noisiest colour (red, after the camera matrix)
    lp = np.clip(L - black, 0, None)
    d = np.maximum(lp, 3.0 * max(mad, noise))
    base = lp[..., None] + (rgb - L[..., None]) * (lp / d)[..., None]
    sat = fs["saturation"]
    keep = None
    if star_share is not None:
        # recoloured stars get no saturation boost (finish.star_saturation, 1 = their colour as painted), and
        # their cores still fade towards white in the highlights, half as fast as the rest: a star whose
        # colour were kept all the way up would end as a flat disc of one clipped channel
        ss = float(fs.get("star_saturation", 1.0))
        sat = (sat * (1 - star_share) + ss * star_share).astype(np.float32)
        keep = 0.5 * star_share
    out = colour_stretch(base, np.clip(y, 0, 1), np.maximum(lp, 1e-12), sat, keep_colour=keep)
    return out, {"black": black, "white": white, "median": med, "mad": mad, "asinh": a,
                 "stretch_level": s_str, "sky_level": float(fs["sky_level"])}


def hdr_compress(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict) -> tuple[np.ndarray, dict]:
    """Compress large-scale brightness in log space (multi-scale HDR), keeping local detail.

    log L is split into a smooth base (Gaussian, hdr_scale of the image width) and detail;
    where the base is above its 90th percentile, it is reduced by hdr_strength (0..1), so the
    bright core comes down toward the rest while every filament inside it stays."""
    import cv2
    L = np.clip(rgb.mean(axis=2), 0, None)
    eps = max(noise, 1e-9) * 3
    ll = np.log(L + eps)
    sigma = max(4.0, fs["hdr_scale"] * rgb.shape[1])
    base = cv2.GaussianBlur(ll.astype(np.float32), (0, 0), sigma)
    knee = float(np.percentile(base[valid], 90))
    over = np.maximum(base - knee, 0)
    ll2 = ll - fs["hdr_strength"] * over
    L2 = np.exp(ll2) - eps
    gain = np.where(L > 0, np.clip(L2, 0, None) / np.maximum(L, 1e-12), 1.0)
    return (rgb * gain[..., None]).astype(np.float32), {"knee_log": knee, "sigma_px": sigma,
                                                         "compression_stops_max": float(over.max() * fs["hdr_strength"] / math.log(2))}


def local_contrast(img01: np.ndarray, valid: np.ndarray, amount: float, sigma: float) -> np.ndarray:
    """Unsharp mask on brightness at a medium scale, faded out in the dark sky (no noise boost)."""
    import cv2
    L = img01.mean(axis=2)
    blur = cv2.GaussianBlur(L, (0, 0), sigma)
    sky = float(np.median(L[valid]))
    fade = np.clip((blur - sky * 1.3) / max(sky * 2, 1e-3), 0, 1)
    L2 = np.clip(L + amount * fade * (L - blur), 0, 1)
    return colour_stretch(img01, L2, np.maximum(L, 1e-6), 1.0)


# --------------------------------------------------------------------------- driver

def _preview_small(img01: np.ndarray, width: int = 900) -> np.ndarray:
    f = max(1, img01.shape[1] // width)
    return _frames.block_mean(img01, f)


def _samples_image(lum01: np.ndarray, bg: dict, path: Path) -> str:
    """Stretched luminance with the sky cells drawn: green = used, red = rejected (object)."""
    from PIL import Image, ImageDraw
    f = max(1, lum01.shape[1] // 1200)
    small = _frames.block_mean(lum01, f)
    im = Image.fromarray((np.clip(small, 0, 1) * 255).astype(np.uint8)).convert("RGB")
    d = ImageDraw.Draw(im)
    ys, xs, keep = bg["cells"]
    c = bg.get("cell_px", 32) / f
    if keep is not None:
        for y, x, k in zip(ys / f, xs / f, keep, strict=True):
            col = (60, 220, 90) if k else (230, 70, 60)
            d.rectangle([x - c * 0.35, y - c * 0.35, x + c * 0.35, y + c * 0.35], outline=col, width=1)
    im.save(path, quality=90)
    return str(path)


# the easy choices: each sets the detailed settings below it unless those are given themselves
# the sky lands at sky_level: 0.07 is about 18 of 255 (a dark sky that still shows it isn't clipped)
# stretch_level: where the stretch would put the sky (how bright the faint parts come out);
# sky_level: where the sky ends up after darken_sky
STRETCH_PRESETS = {"gentle": {"sky_level": 0.05, "stretch_level": 0.11, "shadows_mad": 3.6},  # darker, quieter
                   "normal": {"sky_level": 0.07, "stretch_level": 0.15, "shadows_mad": 2.8},
                   "strong": {"sky_level": 0.09, "stretch_level": 0.20, "shadows_mad": 2.2}}  # brighter faint parts
NOISE_PRESETS = {"off": {"denoise": 0.0, "colour_denoise": 0.0},
                 "light": {"denoise": 0.6, "colour_denoise": 1.0},
                 "normal": {"denoise": 1.0, "colour_denoise": 1.5},
                 "strong": {"denoise": 1.7, "colour_denoise": 2.2}}


def resolve_options(fs: dict, warn=None) -> dict:
    """finish settings with the presets (finish.stretch, finish.noise_reduction) filled into
    the detailed settings they stand for; a detailed setting given explicitly wins."""
    out = dict(fs)
    for key, table, default in (("stretch", STRETCH_PRESETS, "normal"), ("noise_reduction", NOISE_PRESETS, "normal")):
        name = str(out.get(key, default)).lower()
        if name not in table:
            if warn:
                warn(f"unknown finish.{key} '{out.get(key)}' ({', '.join(table)}): using {default}")
            name = default
        out[key] = name
        for k, v in table[name].items():
            if out.get(k) is None:
                out[k] = v
    from .starcolour import STAR_COLOURS, STAR_REDUCTION, star_colour_mode
    sc = str(out.get("star_colour", "true")).lower()
    if sc not in STAR_COLOURS + ("eye",):
        if warn:
            warn(f"unknown finish.star_colour '{out.get('star_colour')}' ({', '.join(STAR_COLOURS)}): using true")
        sc = "true"
    out["star_colour"] = star_colour_mode(sc)
    try:
        out["star_colour_amount"] = max(0.0, float(out.get("star_colour_amount", 1.0)))
    except (TypeError, ValueError):
        out["star_colour_amount"] = 1.0
    sr = str(out.get("star_reduction", "off")).lower()
    if sr not in STAR_REDUCTION:
        if warn:
            warn(f"unknown finish.star_reduction '{out.get('star_reduction')}' ({', '.join(STAR_REDUCTION)}): off")
        sr = "off"
    out["star_reduction"] = sr
    from .skycolour import MODES
    sc = str(out.get("sky_colour", "compare")).lower()
    if sc not in MODES:
        if warn:
            warn(f"unknown finish.sky_colour '{out.get('sky_colour')}' ({', '.join(MODES)}): using compare")
        sc = "compare"
    out["sky_colour"] = sc
    return out


def _crop_and_clean(fs, img, rep, src, valid0, weight):
    """Steps 1-1c: the crop, lateral chromatic aberration and banding."""
    # 1. crop
    if fs["crop"] == "auto":
        rs, cs = auto_crop(valid0, weight, fs["crop_min_depth"], fs["crop_margin"])
        if weight is None:
            rep.info("no weight map (integrated before v0.2): cropping to where data exists; "
                     "re-run from the integrate stage for a crop that also drops thinly covered edges")
    else:
        rs, cs = slice(None), slice(None)
    img = np.ascontiguousarray(img[rs, cs])
    valid = valid0[rs, cs]
    crop = [rs.start or 0, rs.stop or valid0.shape[0], cs.start or 0, cs.stop or valid0.shape[1]]
    rep.info(f"{src.parent.name}: crop to {img.shape[1]} x {img.shape[0]} px "
             f"({100 * img.shape[0] * img.shape[1] / valid0.size:.0f}% of the frame)")
    sat_level = float(np.percentile(img[valid].max(axis=1), 99.999))
    sat = (img.max(axis=2) >= 0.995 * sat_level)

    # 1b. lateral chromatic aberration (colour fringes on stars)
    ca = {"applied": False}
    if fs["align_colours"]:
        img, ca = align_colours(img, valid, sat)
        if ca["applied"]:
            parts = [f"{n} x{ca[n]['scale']:.5f}, {ca[n]['misalignment_px']:.2f} -> {ca[n]['after_px']:.2f} px"
                     for n in ("red", "blue") if n in ca]
            rep.info(f"colour fringes corrected (lateral chromatic aberration): {'; '.join(parts)}")

    # 1c. banding (rows or columns offset from each other; the Canon read-out pattern)
    band = {"rows": False, "columns": False}
    if fs["deband"]:
        img, band = deband(img, valid)
        if band["rows"] or band["columns"]:
            what = " and ".join(k for k in ("rows", "columns") if band[k])
            rep.info(f"banding removed ({what}: lines differ {band['strength']:.1f}x more than in other directions)")
    return band, ca, crop, cs, img, rs, sat, valid


def _background(fs, img, library, rep, valid):
    """Step 2: the background (gradient) model, subtracted."""
    # 2. background
    engine = fs["engine"]
    gx = find_graxpert(fs, library) if engine in ("auto", "graxpert") else None
    if engine == "graxpert" and gx is None:
        rep.warning("finish.engine is 'graxpert' but GraXpert was not found (set finish.graxpert_path); "
                    "using the built-in methods")
    used = {"background": "built-in", "denoise": "built-in"}
    bg = background_builtin(img, valid, fs["background_degree"], fs["background_cells"],
                            colour_detail=bool(fs.get("background_colour_detail", True)))
    model = bg["model"]
    if gx:
        rep.info(f"background extraction with GraXpert ({gx})")
        res = run_graxpert(gx, img, "background-extraction",
                           ["-correction", "Subtraction", "-smoothing", str(fs["graxpert_smoothing"])],
                           log=rep.warning)
        if res is not None:
            model = img - res
            used["background"] = "graxpert"
    x = img - model
    x[~valid] = 0
    if bg.get("colour_detail", {}).get("applied") and used["background"] == "built-in":
        rep.info("background: a tint along an edge or in a corner removed with the sky's colour "
                 f"(up to {bg['colour_detail']['peak']:.3g}, {bg['colour_detail']['peak'] / bg['colour_detail']['scatter']:.1f}x "
                 "the sky's colour scatter)")
    rep.info(f"background: {used['background']}"
             + (f", polynomial degree {bg['degree']} through {bg['kept']} of {bg['total']} sky cells"
                if used["background"] == "built-in" else ""))
    return bg, gx, model, used, x


def _colour(balance_key, focal_hint, fs, library, object_name, out_dir, raw_for_colour, rep, sat, scale_hint,
            settings, valid, x):
    """Step 3: colour: the plate solve, photometric colour from Gaia (or the camera's), and a neutral sky."""
    # 3. colour
    cmode = str(fs["colour"]).lower()
    if cmode not in ("auto", "photometric", "matrix", "none"):
        rep.warning(f"unknown finish.colour '{fs['colour']}' (auto, photometric, matrix, none): using auto")
        cmode = "auto"
    cam = camera_colour(raw_for_colour) if cmode != "none" else \
        {"source": None, "daylight_wb": [1, 1, 1], "matrix": np.eye(3).tolist(), "note": "colour: none"}
    if cam.get("note"):
        rep.warning(cam["note"])
    elif cam.get("info"):
        rep.info(cam["info"])
    x = apply_matrix(x, cam["daylight_wb"], cam["matrix"])
    gains, n_st = (np.ones(3, np.float32), 0)
    balance = {"source": "none"}
    # 3a. plate solve (for photometric colour and the chart)
    wcs, solve_info = None, {"status": "not tried"}
    if cmode in ("auto", "photometric") or fs.get("chart", True):
        wcs, solve_info = _solve(x, valid, settings, library, out_dir, object_name, scale_hint, rep, focal_hint)
    # 3b. photometric colour: star colours from Gaia
    photo = {"ok": False, "error": "not tried"}
    if cmode in ("auto", "photometric"):
        if wcs is None:
            photo = {"ok": False, "error": f"no plate solve ({solve_info['message']})"}
        else:
            from . import photocolour as _pc
            try:
                photo = _pc.calibrate(x, valid, sat, wcs, settings, _catalog_cache(library, settings, out_dir),
                                      star_photometry)
            except Exception as e:  # noqa: BLE001 - never lose the picture over the calibration
                photo = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        if photo["ok"]:
            gains = np.asarray(photo["gains"], np.float32)
            n_st = photo["n"]
            balance = {"source": "photometric", "stars": photo["n"], "matched": photo["matched"],
                       "catalog": photo.get("catalog"), "scatter": photo["scatter"],
                       "colour_slope": photo["colour_slope"], "white_k": photo["white_k"]}
            rep.info(f"photometric colour: {photo['n']} stars matched to Gaia give R x{gains[0]:.3f} "
                     f"B x{gains[2]:.3f} (a {photo['white_k']:.0f} K star is white)")
        else:
            (rep.warning if cmode == "photometric" else rep.info)(
                f"photometric colour not possible ({photo['error']}); star white balance instead")
    mode = fs["star_white_balance"]
    mode = "auto" if mode is True else ("none" if mode is False else str(mode))
    if photo["ok"]:
        mode = "none"                                   # the catalogue balance replaces the star balance
    if mode != "none":
        own, n_st, n_dark = star_balance_ex(x, valid, sat)
        book = ColourBook(library, settings) if library is not None else None
        ref = book.reference(balance_key, exclude=object_name) if (book and balance_key) else None
        if ref is None and book and balance_key:
            ref = book.camera_reference(balance_key, exclude=object_name)
        gains, balance = choose_balance(own, n_st, ref, mode, fs, dark_stars=n_dark)
        if book and balance_key:
            if balance["source"] == "image" and n_dark >= fs["balance_min_stars"]:
                book.record(balance_key, object_name, own, n_st, n_dark)
            elif balance["source"] == "equipment":
                book.remove(balance_key, object_name)        # an unusual field never becomes the reference
        if balance.get("note"):
            rep.warning(balance["note"])
        elif n_st < 10 and balance["source"] != "equipment":
            rep.warning(f"only {n_st} usable stars for the white balance; daylight balance kept")
    x = x * gains
    # neutral sky: each colour's level on the darkest sky -> 0. Measured on a smoothed copy:
    # choosing the darkest pixels one by one would choose them partly by their noise, and the
    # colour matrix mixes channels (red = 4 x red - 1 x green ...), so each colour's level there
    # would be off by a different amount -- tinting the whole picture (red, for faint red light)
    sky = sky_levels(x, valid)
    x = x - sky.astype(np.float32)
    x[~valid] = 0
    rep.info(f"colour: matrix from {Path(cam['source']).name if cam.get('source') else 'none'}, "
             f"{'photometric' if photo['ok'] else 'star'} balance R x{gains[0]:.3f} B x{gains[2]:.3f} ({n_st} stars)")
    return balance, cam, gains, n_st, photo, sky, solve_info, wcs, x


def _reduce_noise(fs, gx, rep, sky, used, valid, x):
    """Step 4: noise reduction."""
    # 4. noise
    nz = denoise_builtin(x, valid, 0.0, 0.0, 1)["noise"]      # measure only
    if fs["denoise"] > 0:
        d = None
        if gx:
            rep.info("noise reduction with GraXpert")
            shift = float(np.percentile(x[valid], 0.01))
            d = run_graxpert(gx, x - shift, "denoising", ["-strength", str(fs["graxpert_denoise_strength"])],
                             log=rep.warning)
            if d is not None:
                d = d + shift
                used["denoise"] = "graxpert"
        if d is None:
            d = denoise_builtin(x, valid, fs["denoise"], fs["colour_denoise"])["rgb"]
        x = d
        x[~valid] = 0
        # noise reduction can shift the faint sky's colour a little (it pulls each region's
        # colour toward that of its surroundings): set the darkest sky neutral again
        sky2 = sky_levels(x, valid)
        x = x - sky2
        x[~valid] = 0
        sky = sky + sky2
    return nz, sky, x


def _sky_clean(cs, fs, out_dir, rep, rs, sat, sky_agreement, valid, valid0, wcs, x):
    """Steps 4a-4a': large colour blotches in the faint sky, neutral clipped star cores, a clean sky for the
    pictures."""
    # 4a. large colour blotches in the faint sky (finish.sky_colour), on the calibrated colours
    # (after the white balance: a brightness blotch that is grey to the camera isn't grey after it)
    from . import skycolour as _sky
    agreement = None
    if sky_agreement is not None:
        import cv2
        k, _f = sky_agreement
        H, W = valid0.shape
        agreement = np.stack([cv2.resize(np.asarray(k[i], np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
                              for i in range(2)])[:, rs, cs]
    x, skyc = _sky.apply(x, valid, fs["sky_colour"], agreement)
    if skyc["mode"] != "keep":
        rep.info(f"sky colour: {skyc['mode']}; large-scale colour in the sky "
                 f"{skyc['large_colour_before']:.3g} -> {skyc['large_colour_after']:.3g} "
                 f"(over ~{skyc['scale_px']:.0f} px)")

    nz_after = _stars.robust_noise(np.where(valid, x.mean(axis=2), np.nan))

    # star cores that clipped in the camera have no real colour: make them neutral (soft edge)
    if sat.any():
        import cv2
        soft = cv2.GaussianBlur(cv2.dilate(sat.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32),
                                (0, 0), 1.5)[..., None]
        Lx = x.mean(axis=2, keepdims=True)
        x = (1 - soft) * x + soft * Lx

    out_dir.mkdir(parents=True, exist_ok=True)
    images = []
    _render.write_float(out_dir / "linear_calibrated_float32.tif", x)
    hdr = {"PROGRAM": _program(), "NOTE": "background removed, colour calibrated"}
    if wcs is not None:
        from .chart import wcs_header
        hdr.update(wcs_header(wcs))
    _render.write_fits(out_dir / "linear_calibrated.fits", x, hdr)
    images += [str(out_dir / "linear_calibrated_float32.tif"), str(out_dir / "linear_calibrated.fits")]

    # 4a'. a clean sky for the pictures (the linear files above keep it as it was)
    x, _, bgclean = clean_background(x, valid, nz_after, fs)
    if bgclean.get("applied"):
        rep.info(f"sky cleaned: {100 * bgclean['sky_fraction']:.0f}% of the picture is sky only; its noise "
                 f"{bgclean['sky_noise_before']:.3g} -> {bgclean['sky_noise_after']:.3g}, "
                 f"{bgclean['specks_filled']} dark specks filled")
    return bgclean, images, nz_after, skyc, x


def _star_colour(fs, out_dir, rep, sat, valid, x):
    """Step 4b: the stars measured once for their colour, and the variants to repaint."""
    # 4b. star colour. Every look but "eye" uses finish.star_colour: "measured" (the camera's colours,
    # boosted with the rest by the saturation), "true" (each star's black-body colour, pale, as the
    # eye sees stars) or "white"; finish.star_colour_amount scales it (0 = white). The "eye" look
    # is always "true" at full amount. Stars are measured once and repainted once per variant.
    mode, amount = fs["star_colour"], fs["star_colour_amount"]
    variants = {}                                   # (mode, amount) -> (image, share, info)
    wanted = {("true", 1.0) if look == "eye" else (mode, amount) for look in fs["looks"]}
    # "measured" at amount 1 still repaints: each star one colour (its average), which also evens out
    # the red/blue fringes that demosaicing and registration leave on small stars
    need_stars = bool(wanted) or fs["star_reduction"] != "off"
    stars_m = None
    if need_stars:
        from .starcolour import measure_stars, recolour_stars
        stars_m = measure_stars(x, valid, sat)
    eye_info = None
    for key in sorted(wanted):
        table = out_dir / "star_colours.csv" if key == ("true", 1.0) else None
        vx, vshare, vinfo, _ = recolour_stars(x, valid, sat, fs, key[0], key[1], table, measured=stars_m)
        vx[~valid] = 0
        variants[key] = (vx, vshare, vinfo)
        if vinfo.get("stars_recoloured"):
            what = {"true": "in their true colour (as the eye sees them)", "white": "white",
                    "measured": "in their measured colour"}[key[0]]
            amt = f" x{key[1]:g}" if key[0] != "white" and key[1] != 1.0 else ""
            tk = vinfo.get("temperature_k")
            rep.info(f"stars {what}{amt}: {vinfo['stars_recoloured']} stars"
                     + (f", {tk['p10']}-{tk['p90']} K (a star made white taken as {fs['eye_reference_k']} K)"
                        if key[0] == "true" and tk else ""))
        else:
            rep.warning(f"star colours: {vinfo.get('note', 'no stars measured')}; stars keep their measured colour")
        if key == ("true", 1.0) or eye_info is None:
            eye_info = vinfo
    return amount, eye_info, mode, stars_m, variants


def _looks(amount, fs, images, mode, nz_after, out_dir, rep, stars_m, valid, variants, x):
    """Step 5: the looks (pictures) of each variant."""
    # 5. looks
    looks = {}
    params = {}
    from .starcolour import reduce_stars
    reduction = {"level": "off"}
    for look in fs["looks"]:
        key = ("true", 1.0) if look == "eye" else (mode, amount)
        src_x, share, _ = variants.get(key, (x, None, None))
        if look in ("natural", "eye"):
            y, p = stretch_natural(src_x, valid, nz_after, fs, star_share=share)
        elif look in ("hdr", "enhanced"):
            xc, ph = hdr_compress(src_x, valid, nz_after, fs)
            y, p = stretch_natural(xc, valid, nz_after, fs, white_pct=99.999, star_share=share)
            p.update(ph)
            if look == "enhanced":
                y = local_contrast(y, valid, fs["enhance_contrast"], fs["enhance_scale_px"])
                es = fs["enhance_saturation"]
                if share is not None:
                    es = (es * (1 - share) + share).astype(np.float32)
                y = colour_stretch(y, y.mean(axis=2), np.maximum(y.mean(axis=2), 1e-6), es, keep_colour=share)
        else:
            rep.warning(f"unknown look '{look}' (natural, hdr, enhanced, eye)")
            continue
        if fs["star_reduction"] != "off" and stars_m is not None:
            y, reduction = reduce_stars(y, stars_m, fs["star_reduction"])
        p["star_colour"] = key[0] if key in variants else "measured"
        p["star_colour_amount"] = key[1]
        y[~valid] = 0
        looks[look] = y
        params[look] = p
        images.append(_render.write_jpeg(out_dir / f"{look}.jpg", y, fs["jpeg_quality"]))
        if fs["tiff16"]:
            images.append(_render.write_tiff16(out_dir / f"{look}.tif", y))
    if reduction.get("level") != "off":
        rep.info(f"stars reduced ({reduction['level']}): {reduction['stars']} stars, erosion over "
                 f"{reduction['radius_px']} px")
    eye_share = variants.get(("true", 1.0), (None, None, None))[1]
    return eye_share, looks, params, reduction


def finish_one(src: Path, out_dir: Path, settings: dict, rep, raw_for_colour: str | None,
               weight: np.ndarray | None = None, library: Path | None = None,
               balance_key: str | None = None, object_name: str = "", scale_hint: float | None = None,
               sky_agreement: tuple[np.ndarray, int] | None = None, focal_hint: float | None = None) -> dict:
    """sky_agreement: (keep maps for R-G and B-G at 1/f resolution, f) from the integration's
    maps.npz, for finish.sky_colour "compare"."""
    fs = resolve_options(settings["finish"], rep.warning)
    t0 = time.time()
    img = _render.read_float(src)
    valid0 = np.isfinite(img).all(axis=2) & (np.abs(img).sum(axis=2) > 0)
    img = np.nan_to_num(img)
    band, ca, crop, cs, img, rs, sat, valid = _crop_and_clean(fs, img, rep, src, valid0, weight)

    bg, gx, model, used, x = _background(fs, img, library, rep, valid)

    (balance, cam, gains, n_st, photo, sky, solve_info, wcs, x) = _colour(
            balance_key, focal_hint, fs, library, object_name, out_dir, raw_for_colour, rep, sat, scale_hint,
            settings, valid, x)

    nz, sky, x = _reduce_noise(fs, gx, rep, sky, used, valid, x)
    bgclean, images, nz_after, skyc, x = _sky_clean(cs, fs, out_dir, rep, rs, sat, sky_agreement, valid, valid0,
                                                    wcs, x)

    amount, eye_info, mode, stars_m, variants = _star_colour(fs, out_dir, rep, sat, valid, x)

    eye_share, looks, params, reduction = _looks(amount, fs, images, mode, nz_after, out_dir, rep, stars_m, valid,
                                                 variants, x)

    # diagnostics
    mv = model - np.median(model[valid], axis=0)
    span = float(np.percentile(np.abs(mv[valid]), 99.5)) or 1.0
    images.append(_render.write_jpeg(out_dir / "background_model.jpg",
                                     _preview_small(np.clip(0.5 + 0.5 * mv / span, 0, 1)), 90))
    ref_look = looks.get("natural", next(iter(looks.values()), None))
    if ref_look is not None:
        images.append(_samples_image(ref_look.mean(axis=2), bg, out_dir / "background_samples.jpg"))
    images.append(_compare(img, valid, looks, out_dir / "compare.jpg", settings))
    chart = None
    if wcs is not None and fs.get("chart", True) and ref_look is not None:
        from .chart import draw_chart
        try:
            chart = draw_chart(ref_look, wcs, out_dir / "chart.jpg", title=object_name,
                               max_labels=int(fs.get("chart_max_labels", 40)), quality=fs["jpeg_quality"])
            images.append(chart["path"])
            named = [o["name"] for o in chart["objects"][:6]]
            rep.info(f"chart: {len(chart['objects'])} catalogued objects in the field"
                     + (f" ({', '.join(named)}{' ...' if len(chart['objects']) > 6 else ''})" if named else ""))
        except Exception as e:  # noqa: BLE001
            rep.warning(f"chart.jpg not drawn ({type(e).__name__}: {e})")
    if photo.get("ok"):
        from .photocolour import plot
        pp = plot(photo, out_dir / "colour_calibration.jpg")
        if pp:
            images.append(pp)
    if eye_share is not None and "eye" in looks:
        other = looks.get("natural", next((v for k, v in looks.items() if k != "eye"), None))
        if other is not None:
            images.append(_star_closeup(other, looks["eye"], eye_share, out_dir / "stars_compare.jpg"))
    report = {
        "source": str(src), "crop": {"rows": crop[:2], "cols": crop[2:], "size": [img.shape[1], img.shape[0]]},
        "engine": used, "graxpert": gx,
        "background": {"degree": bg["degree"], "sky_cells_used": bg["kept"], "cells": bg["total"],
                       "colour_detail": bg.get("colour_detail"),
                       "range_rgb": [float(np.percentile(model[..., k][valid], 99.5) -
                                           np.percentile(model[..., k][valid], 0.5)) for k in range(3)]},
        "colour": {**cam, "star_gains": [float(g) for g in gains], "stars_used": n_st, "sky_offsets": sky.tolist(),
                   "balance": balance,
                   "photometric": {k: v for k, v in photo.items() if k != "stars"}},
        "plate_solve": {**solve_info, **({"wcs": wcs.as_dict()} if wcs is not None else {})},
        "chart": {k: v for k, v in chart.items() if k != "path"} if chart else None,
        "chromatic_aberration": ca,
        "banding": band,
        "star_colour": eye_info,
        "options": {k: fs[k] for k in ("sky_colour", "stretch", "noise_reduction", "star_colour", "star_colour_amount",
                                       "star_reduction", "saturation", "sky_level", "stretch_level", "shadows_mad", "denoise",
                                       "colour_denoise", "looks")},
        "star_reduction": reduction,
        "sky_colour": skyc,
        "sky_cleanup": bgclean,
        "noise": {"before": nz, "after": nz_after, "reduction": nz / max(nz_after, 1e-12)},
        "looks": params, "seconds": round(time.time() - t0, 1),
    }
    write_json(out_dir / "report.json", report)
    rep.info(f"{src.parent.name}: {', '.join(looks)} in {out_dir} ({report['seconds']:.0f} s)")
    return {"status": "ok", "out": str(out_dir), "images": images, "engine": used,
            "noise_reduction": report["noise"]["reduction"]}


def _compare(before: np.ndarray, valid: np.ndarray, looks: dict, path: Path, settings: dict) -> str:
    """Side-by-side sheet: the integrate stage's automatic preview, then each finished look."""
    from PIL import Image, ImageDraw
    tiles = []
    try:
        pv = _render.stretch_stf(before, valid, settings["render"]["stf_target"], settings["render"]["stf_shadows_mad"])
        tiles.append(("before (integrated, auto-stretch)", pv))
    except Exception:  # noqa: BLE001
        pass
    tiles += [(k, v) for k, v in looks.items()]
    w = 700
    ims = []
    for label, t in tiles:
        small = _preview_small(t, w)
        im = Image.fromarray((np.clip(small, 0, 1) * 255).astype(np.uint8))
        im = im.resize((w, max(1, round(im.height * w / im.width))))
        canvas = Image.new("RGB", (w, im.height + 26), (20, 20, 20))
        canvas.paste(im, (0, 26))
        ImageDraw.Draw(canvas).text((6, 6), label, fill=(230, 230, 230))
        ims.append(canvas)
    cols = 2
    rows = math.ceil(len(ims) / cols)
    hh = max(i.height for i in ims)
    sheet = Image.new("RGB", (cols * w + (cols + 1) * 6, rows * hh + (rows + 1) * 6), (12, 12, 12))
    for i, im in enumerate(ims):
        sheet.paste(im, (6 + (i % cols) * (w + 6), 6 + (i // cols) * (hh + 6)))
    sheet.save(path, quality=88)
    return str(path)


def _star_closeup(a: np.ndarray, b: np.ndarray, share: np.ndarray, path: Path, size=(600, 400)) -> str:
    """Full-resolution close-up of the starriest region: a look with measured star colours
    beside the 'eye' look, for judging star colour."""
    from PIL import Image, ImageDraw
    w, h = size
    H, W = share.shape
    w, h = min(w, W), min(h, H)
    f = 50
    cs = np.cumsum(np.cumsum(np.pad(_frames.block_mean(share, f), ((1, 0), (1, 0))), 0), 1)
    bw, bh = max(1, w // f), max(1, h // f)
    best, by, bx = -1.0, 0, 0
    for i in range(cs.shape[0] - bh):
        for j in range(cs.shape[1] - bw):
            v = cs[i + bh, j + bw] - cs[i, j + bw] - cs[i + bh, j] + cs[i, j]
            if v > best:
                best, by, bx = v, i, j
    y0, x0 = min(by * f, H - h), min(bx * f, W - w)
    tiles = []
    for label, img in (("measured star colours", a), ("eye: true star colours", b)):
        im = Image.fromarray((np.clip(img[y0:y0 + h, x0:x0 + w], 0, 1) * 255).astype(np.uint8))
        canvas = Image.new("RGB", (w, h + 26), (20, 20, 20))
        canvas.paste(im, (0, 26))
        ImageDraw.Draw(canvas).text((6, 6), label, fill=(230, 230, 230))
        tiles.append(canvas)
    sheet = Image.new("RGB", (2 * w + 18, h + 26 + 12), (12, 12, 12))
    for i, t in enumerate(tiles):
        sheet.paste(t, (6 + i * (w + 6), 6))
    sheet.save(path, quality=92)
    return str(path)


def _solve(x: np.ndarray, valid: np.ndarray, settings: dict, library: Path | None, out_dir: Path,
           object_name: str, scale_hint: float | None, rep, focal_hint: float | None = None) -> tuple:
    """Plate-solve the (cropped, background-removed) picture. Hints: the image scale from the
    stacks, and the position of the object the target folder is named after (skycat)."""
    from . import platesolve as _ps
    from . import skycat as _sc
    obj = _sc.find(object_name)
    ra, dec = (obj.ra, obj.dec) if obj else (None, None)
    lum = np.where(valid, x.mean(axis=2), 0.0).astype(np.float32)
    # scale_hint: the reference stack's image scale, from the gear setup (or EXIF + the built-in camera list)
    w, msg = _ps.solve_picture(lum, settings, library, out_dir.parent / "platesolve", scale_hint, ra, dec, rep,
                               name="integration")
    info = {"status": "solved" if w is not None else "not solved", "message": msg,
            "hint": {"object": obj.label if obj else None, "scale_arcsec_px": scale_hint}}
    if w is not None:
        from .chart import describe
        info.update(describe(w, valid.shape))
        if scale_hint:
            info["hint_off"] = round(info["scale_arcsec_px"] / scale_hint - 1, 4)
            if abs(info["hint_off"]) > 0.10:      # the tool's gear check, measured at the finish
                implied = f", an effective focal length of about {focal_hint * scale_hint / info['scale_arcsec_px']:.0f} mm" \
                    if focal_hint else ""
                info["gear_warning"] = (f"the plate solve measures {info['scale_arcsec_px']:.3f}\"/px, "
                                        f"{abs(info['hint_off']) * 100:.0f}% off the gear's {scale_hint:.3f}\"/px"
                                        f"{implied}: a reducer or Barlow missing from the gear setup, or the wrong "
                                        "setup? (AstroProc's Gear tab)")
                rep.warning(f"gear check: {info['gear_warning']}")
        rep.info(f"plate solve: centre RA {info['ra']} Dec {info['dec']}, {info['scale_arcsec_px']:.2f}\"/px, "
                 f"field {info['field_arcmin'][0]:.0f}' x {info['field_arcmin'][1]:.0f}'"
                 + (", mirrored" if info["mirrored"] else ""))
    elif msg not in ("ASTAP not installed", "plate solving off (platesolve.enabled)"):
        rep.warning(f"plate solve: {msg}" + ("" if obj else
                    f" (no catalogue object found in the name '{object_name}' to start the search from)"))
    return w, info


def _catalog_cache(library: Path | None, settings: dict, out_dir: Path) -> Path:
    if library is not None:
        return Path(library) / settings["general"]["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / \
            "gaia_cache"
    return out_dir.parent / "gaia_cache"


def _reference_stack_report(combined_dir: Path) -> dict | None:
    """The report of this optics' reference stack (camera, scale, a raw frame)."""
    try:
        rep = json.loads((combined_dir / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for s in rep.get("stacks", []):
        if not s.get("is_reference"):
            continue
        # the stacks folder of that night: find its report.json by name next to the night folders
        lib_obj = combined_dir.parent.parent
        for night_dir in sorted(lib_obj.glob(f"{s['night']}*"), reverse=True):
            r = night_dir / "stacks" / s["group"] / "report.json"
            if r.exists():
                try:
                    return json.loads(r.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    return None
    return None


def run_finish(comb, integrated: Path, out: Path, settings: dict, library: Path | None = None, reporter=None) -> dict:
    """Finish every optics of one target's integration (integrated = the folder holding them)."""
    from .events import Reporter
    rep = reporter or Reporter(_program())
    results = []
    for d in sorted(p for p in integrated.iterdir() if p.is_dir() and (p / "combined_float32.tif").exists()):
        weight = agreement = None
        mp = d / "maps.npz"
        if mp.exists():
            try:
                maps = _render.load_npz(mp)
                weight = maps["weight"].astype(np.float32)
                if "sky_colour_keep" in maps.files:
                    agreement = (maps["sky_colour_keep"].astype(np.float32), int(maps["sky_colour_block"]))
            except (OSError, KeyError, ValueError):
                weight = None
        sr = _reference_stack_report(d) or {}
        raw = sr.get("reference")
        key = None
        if raw:
            try:
                key = f"{_frames.read_exif(Path(raw)).get('camera', '')}|{d.name}"
            except Exception:  # noqa: BLE001
                key = f"|{d.name}"
        r = finish_one(d / "combined_float32.tif", out / d.name / "finished", settings, rep, raw, weight, library,
                       balance_key=key, object_name=comb.object, scale_hint=sr.get("image_scale_arcsec_px"),
                       sky_agreement=agreement, focal_hint=sr.get("focal_mm"))
        r["optics"] = d.name
        results.append(r)
    summary = {"status": "ok" if results else "nothing", "object": comb.object, "integrated": str(integrated),
               "results": [{k: v for k, v in r.items() if k != "images"} for r in results],
               "images": [i for r in results for i in r["images"]]}
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "finish.json", summary)
    return clean(summary)
