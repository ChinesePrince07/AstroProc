"""Stage 3: register and stack each light group of a night.

For every light group with at least stack.min_frames usable frames:

1. Measure: each light is calibrated in memory (dark fitted to the frame, flat,
   hot pixels) and its stars, sky level and noise are measured on a
   half-resolution image.
2. Reference: the sharpest frame among those with plenty of stars.
3. Register: each frame's stars are matched to the reference's (triangle
   patterns, then all stars), giving shift + rotation (+ a tiny scale for
   refraction/focus). Frames that can't be matched are left out and listed.
4. Normalise: brightness is matched to the reference with the median flux
   ratio of the matched stars (thin cloud, haze, altitude) and the sky level
   per colour is matched by an offset.
4b. Fixed pattern: when the frames moved across the sensor (drift or
   dithering), whatever stays put on the sensor (warm and cold pixels, dark
   residues, dust shadows the flat didn't match) is measured from the lights
   themselves: up to stack.pattern_frames frames are registered into a sky
   model, the sky is mapped back onto each frame and taken away, and a robust
   mean of what is left at each sensor pixel is the pattern (scales up to
   ~1/12 of the frame). It is subtracted from every frame. Without this,
   frames that drift the same way all night smear that pattern into streaks
   ('walking noise').
5. Stack (two streaming passes, so memory doesn't grow with the frame count):
   pass 1 the weighted mean and spread of every pixel; pass 2 the weighted
   mean of the values within stack.clip_sigma of it (satellite and plane
   trails, cosmic rays, leftover hot pixels go). Weights are 1 / noise^2.
   Saturated pixels (raw level >= stack.saturation_level) and the area outside
   the flat's usable field are left out of each frame, so the result stays
   linear; maps.npz records, per pixel, how much of the stack covered it and
   how much of that was saturated (the integrate stage uses this for HDR).
   Satellite and plane trails (astrocore.trails, stack.trails): found in each frame while it is
   measured, streaks repeated in several frames dropped as features of the sky or sensor; with
   "mask" (the default) each trail's pixels are left out of its frame before both passes, so even a
   stack too small for the clip (stack.min_clip_frames) has none; "report" only says so.

Outputs per group, in stacks/<group>/:
  stack_float32.tif, stack.fits   linear RGB (ADU of the reference frame) for further processing
  preview.jpg/.tif, preview_hdr.jpg  automatic stretches for a first look
  maps.npz                        coverage, saturated fraction, rejected fraction, optical throughput
                                  (the flat's level, mapped like the frames), and the share of values
                                  masked as trails when there were some (float16)
  pattern.npy                     the fixed sensor pattern removed from each frame (float16), if any
  calibration_check.jpg           that pattern as a share of the sky, with the dust the flat missed ringed
                                  (only when there is some; astrocore.calcheck, also in report.json)
  trails.jpg                      the frames that carried trails, each trail drawn in red (only when there are some)
  report.json                     frames used/left out, alignment, photometry, weights, noise, trails
stacks/stacks.csv lists the groups; set `use` to "no" to leave a stack out of the integrate stage.
"""
from __future__ import annotations

import csv
import math
import shutil
import time
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from . import frames as _frames
from . import stars as _stars
from .calibrate import Calibrator
from .events import clean, write_json
from . import program as _program
from .values import to_float as _f

STACK_FIELDS = ["group", "use", "frames", "left_out", "iso", "exposure_s", "total_exposure_s", "optics",
                "fwhm_px", "noise", "reference", "stack", "preview", "notes"]


# --------------------------------------------------------------------------- image helpers

def channel_masks(shape, cfa) -> list[np.ndarray]:
    h, w = shape
    idx = np.zeros((h, w), np.int8)
    for dy in (0, 1):
        for dx in (0, 1):
            idx[dy::2, dx::2] = cfa[dy][dx]
    return [idx == 0, (idx == 1) | (idx == 3), idx == 2]


def demosaic(mosaic: np.ndarray, cfa) -> np.ndarray:
    """Full-resolution RGB by normalised bilinear interpolation (works on calibrated float data)."""
    import cv2
    k_rb = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]], np.float32) / 4
    k_g = np.array([[0, 1, 0], [1, 4, 1], [0, 1, 0]], np.float32) / 4
    out = np.empty(mosaic.shape + (3,), np.float32)
    for c, m in enumerate(channel_masks(mosaic.shape, cfa)):
        k = k_g if c == 1 else k_rb
        num = cv2.filter2D(np.where(m, mosaic, 0).astype(np.float32), -1, k, borderType=cv2.BORDER_REFLECT_101)
        den = cv2.filter2D(m.astype(np.float32), -1, k, borderType=cv2.BORDER_REFLECT_101)
        out[..., c] = num / den
    return out


def raw_level(mosaic: np.ndarray, meta: dict) -> np.ndarray:
    black = float(np.mean(meta["black"]))
    return (mosaic - black) / max(meta["clip"] - black, 1.0)


def to_full_res(m_half: np.ndarray) -> np.ndarray:
    """A transform measured on 2x2 superpixels, for full-resolution pixel coordinates."""
    a = m_half[:, :2]
    t = 2.0 * m_half[:, 2] + 0.5 - a @ np.array([0.5, 0.5])
    return np.hstack([a, t[:, None]])


INTERP = {"lanczos": 4, "cubic": 2, "linear": 1}     # cv2.INTER_LANCZOS4, INTER_CUBIC, INTER_LINEAR


def warp(img: np.ndarray, m: np.ndarray, shape: tuple[int, int], interp: str = "lanczos") -> np.ndarray:
    import cv2
    return cv2.warpAffine(img, m.astype(np.float64), (shape[1], shape[0]), flags=INTER_FLAG(interp),
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def INTER_FLAG(name: str) -> int:  # noqa: N802
    return INTERP.get(name, 4)


def warp_mask(mask: np.ndarray, m: np.ndarray, shape) -> np.ndarray:
    import cv2
    w = cv2.warpAffine(mask.astype(np.float32), m.astype(np.float64), (shape[1], shape[0]),
                       flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return w


# --------------------------------------------------------------------------- stacking in bands of rows
# A large sensor's stack is made one band of output rows at a time when the whole frame's sums
# wouldn't fit in memory (resources.plan_bands). The result is exactly the whole-frame stack.

def band_rows(h: int, bands: int) -> list[tuple[int, int]]:
    """Output rows split into `bands` bands of (nearly) equal height, none thinner than 64 rows."""
    bands = max(1, min(int(bands), max(1, h // 64)))
    edges = np.linspace(0, h, bands + 1).round().astype(int)
    return [(int(a), int(b)) for a, b in zip(edges[:-1], edges[1:], strict=True)]


def warp_rows(img: np.ndarray, m: np.ndarray, full: tuple[int, int], y0: int, y1: int,
              interp: str = "lanczos") -> np.ndarray:
    """Output rows y0..y1 of the image warped onto the reference, exactly as those rows of the whole
    warped image. OpenCV's Lanczos warp gives the same pixels when only those rows are asked for
    (checked); its linear and cubic warps round relative to the first row asked for, so for those
    the whole image is warped and the rows taken."""
    if (y0, y1) == (0, full[0]):
        return warp(img, m, full, interp)
    if INTER_FLAG(interp) == INTER_FLAG("lanczos"):
        mb = np.array(m, np.float64)
        mb[1, 2] -= y0
        return warp(img, mb, (y1 - y0, full[1]), interp)
    return warp(img, m, full, interp)[y0:y1].copy()


def mask_rows(mask: np.ndarray, m: np.ndarray, full: tuple[int, int], y0: int, y1: int, above: float) -> np.ndarray:
    """Rows y0..y1 of a warped mask, thresholded. The whole mask is warped: OpenCV's linear warp
    rounds relative to the first row asked for, and a threshold would show it."""
    return warp_mask(mask, m, full)[y0:y1] > above


def add_sums(tot: dict | None, r: dict) -> dict:
    """A worker's sums added to the total in place (the same numbers as tot + r without a third copy
    in memory); a dict value (e.g. animation sums by bin) is added key by key, tuples item by item."""
    if tot is None:
        return r
    for k, v in r.items():
        if k not in tot or tot[k] is None:
            tot[k] = v
        elif isinstance(v, dict):
            for b, x in v.items():
                if b in tot[k]:
                    for acc, add in zip(tot[k][b], x, strict=True):
                        acc += add
                else:
                    tot[k][b] = x
        elif v is not None:
            tot[k] += v
    return tot


def in_order(futs: list, on_result) -> None:
    """Hand each future's result to on_result in the order the futures were submitted, as soon as
    every earlier one is in. Floating-point sums depend on the order they are added in, so taking
    workers' results as they finish would make two runs with several workers differ in the last
    bits; this keeps them the same every run. Results that come in early wait (in memory) for the
    ones before them."""
    index = {f: i for i, f in enumerate(futs)}
    waiting: dict[int, object] = {}
    nxt = 0
    for fut in as_completed(futs):
        waiting[index[fut]] = fut.result()
        while nxt in waiting:
            on_result(waiting.pop(nxt))
            nxt += 1


def two_pass(accumulate_fn, chunks: list[list[dict]], base_job: dict, shape: tuple[int, int], bands: int,
             work: Path, rep, label: str, keep: tuple[str, ...], first_band: dict | None = None,
             first_keys: tuple[str, ...] = ()) -> dict:
    """Both passes of a two-pass stack, band by band (bands = 1: the whole frame at once).

    accumulate_fn(job) sums one chunk of frames over job["rows"]; pass 1 returns at least sw, swx,
    swx2, ncount (and the `keep` sums), pass 2 sw, swx, nrej. first_band: extra job settings for
    the first band's pass 1 only (sums of the whole frame, e.g. an animation's), whose results
    (first_keys) are returned as they are. Returns the stack (the pass-2 mean, else the pass-1 mean),
    nrej and the full-size `keep` sums."""
    h, w = shape
    rows_list = band_rows(h, bands)
    steps = len(rows_list) * len(chunks) * 2
    out = {"stack": np.zeros((h, w, 3), np.float32), "nrej": np.zeros(shape, np.uint16)}
    done = 0
    for bi, (y0, y1) in enumerate(rows_list):
        band = f", rows {y0}-{y1} ({bi + 1} of {len(rows_list)})" if len(rows_list) > 1 else ""
        tot = None
        with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
            futs = [pool.submit(accumulate_fn, {**base_job, "pass": 1, "frames": c, "rows": [y0, y1],
                                                **((first_band or {}) if bi == 0 else {})}) for c in chunks]

            def add1(r):
                nonlocal tot, done
                tot = add_sums(tot, r)
                done += 1
                rep.progress(done, steps, f"{label}: stacking (pass 1{band})", every_s=0)  # noqa: B023 (used in this iteration)
            in_order(futs, add1)
        for k in first_keys:
            v = tot.pop(k, None)
            if bi == 0:
                out[k] = v
        with np.errstate(invalid="ignore", divide="ignore"):
            mean1 = np.nan_to_num((tot["swx"] / tot["sw"][..., None]).astype(np.float32))
        files = {}
        for key in ("sw", "swx", "swx2"):
            files[f"{key}_file"] = str(work / f"{key}.npy")
            np.save(work / f"{key}.npy", tot[key])
        files["n_file"] = str(work / "n.npy")
        np.save(work / "n.npy", tot["ncount"])
        for k in keep:
            if k not in out:
                out[k] = np.zeros((h,) + tot[k].shape[1:], tot[k].dtype)
            out[k][y0:y1] = tot[k]
        del tot
        tot2 = None
        with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
            futs = [pool.submit(accumulate_fn, {**base_job, "pass": 2, "frames": c, "rows": [y0, y1], **files})
                    for c in chunks]

            def add2(r):
                nonlocal tot2, done
                tot2 = add_sums(tot2, r)
                done += 1
                rep.progress(done, steps, f"{label}: stacking (pass 2{band})", every_s=0)  # noqa: B023 (used in this iteration)
            in_order(futs, add2)
        with np.errstate(invalid="ignore", divide="ignore"):
            st2 = (tot2["swx"] / tot2["sw"][..., None]).astype(np.float32)
        out["stack"][y0:y1] = np.where((tot2["sw"] > 0)[..., None], st2, mean1)
        out["nrej"][y0:y1] = tot2["nrej"]
        del tot2, st2, mean1
    return out


# --------------------------------------------------------------------------- per-frame work (worker processes)

def deband_rows(img: np.ndarray, mask: np.ndarray | None, segments: int = 8, scale: float = 32.0,
                min_ratio: float = 1.5) -> tuple[np.ndarray, float]:
    """A DSLR's row banding, removed from one calibrated frame (a Bayer mosaic).

    Every sensor row is read out with its own small offset, which also drifts along the row.
    Averaged over frames it would mostly go -- unless the frames drifted along the rows without
    dithering: then each sky row sits on the same sensor row in every frame, and the banding
    stacks up as streaks that nothing after stacking can tell from the sky. So each frame's
    rows are measured on their own: per colour plane, the frame minus its smooth sky (stars and
    anything bright left out), averaged over each eighth of the row, the eighths blended
    smoothly along the row; only the row-to-row part (what changes faster than ~scale px down the
    frame) is removed. Done only when the rows clearly differ more than their noise allows
    (min_ratio). Returns (frame, how far the rows stood out: their spread / what noise gives)."""
    import cv2
    h, w = img.shape
    h2, w2 = (h // 2) * 2, (w // 2) * 2
    if h2 < 64 or w2 < 64:
        return img, 0.0
    hp = np.zeros((h2, w2), np.float32)
    ok = np.zeros((h2, w2), np.float32)
    sig = []
    for dy in (0, 1):
        for dx in (0, 1):
            p = img[dy:h2:2, dx:w2:2].astype(np.float32)
            v = mask[dy:h2:2, dx:w2:2] if mask is not None else np.ones(p.shape, bool)
            if v.sum() < 1000:
                return img, 0.0
            fill = np.where(v, p, np.float32(np.median(p[v])))
            ph, pw = p.shape
            small = cv2.resize(fill, (max(1, pw // 8), max(1, ph // 8)), interpolation=cv2.INTER_AREA)
            bg = cv2.resize(cv2.GaussianBlur(cv2.medianBlur(small, 5), (0, 0), scale / 16),
                            (pw, ph), interpolation=cv2.INTER_LINEAR)
            r = p - bg
            s = _stars.robust_noise(np.where(v, r, np.nan)) or 1e-9
            sig.append(s)
            hp[dy::2, dx::2] = r
            ok[dy::2, dx::2] = (v & (np.abs(r) < 3 * s)).astype(np.float32)
    edges = np.linspace(0, w2, segments + 1).astype(int)
    a = hp * ok
    offs = np.zeros((h2, segments), np.float32)
    cnt = np.zeros((h2, segments), np.float32)
    for k in range(segments):
        num = a[:, edges[k]:edges[k + 1]].sum(axis=1)
        n = ok[:, edges[k]:edges[k + 1]].sum(axis=1)
        offs[:, k] = num / np.maximum(n, 1)
        cnt[:, k] = n
    offs[cnt < 20] = 0
    # only the row-to-row part: what drifts slowly down the frame is sky (or the flat), not banding
    offs = offs - cv2.GaussianBlur(offs, (0, 0), sigmaX=0.01, sigmaY=scale / 2, borderType=cv2.BORDER_REFLECT)
    expected = float(np.median(sig)) / math.sqrt(max(float(np.median(cnt)), 1.0))
    ratio = float(np.std(offs[cnt >= 20])) / max(expected, 1e-12) if (cnt >= 20).any() else 0.0
    if ratio < min_ratio:
        return img, ratio
    field = cv2.resize(offs, (w2, h2), interpolation=cv2.INTER_LINEAR)
    out = img.astype(np.float32, copy=True)
    out[:h2, :w2] -= field
    if mask is not None:
        out[~mask] = 0.0
    return out, ratio


def _load_calibrated(path: str, group: str, cal_dir: str, pattern: str | None = None, deband: bool = False):
    calib = _CALIBS.get(cal_dir)
    if calib is None:
        calib = _CALIBS[cal_dir] = Calibrator(Path(cal_dir))
    mosaic, meta = _frames.read_mosaic(Path(path))
    img, mask = calib.apply(mosaic, group, meta)
    meta["deband_ratio"] = None
    if deband:
        img, meta["deband_ratio"] = deband_rows(img, mask)
    if pattern:
        pat = _PATTERNS.get(pattern)
        if pat is None:
            _PATTERNS.clear()
            pat = _PATTERNS[pattern] = np.load(pattern).astype(np.float32)
        if pat.shape == img.shape:
            img -= pat
            if mask is not None:
                img[~mask] = 0.0
    return mosaic, meta, img, mask


_CALIBS: dict[str, Calibrator] = {}
_PATTERNS: dict[str, np.ndarray] = {}


_TP: dict[str, np.ndarray | None] = {}


def _throughput_small(cal_dir: str, group: str, f: int) -> np.ndarray | None:
    """The group's flat (mean of the colours, 1.0 = brightest), at 1/f resolution; None without a flat."""
    key = f"{cal_dir}|{group}|{f}"
    if key not in _TP:
        calib = _CALIBS.get(cal_dir) or Calibrator(Path(cal_dir))
        g = calib.describe(group)
        tp = None
        if g.get("flat"):
            flat = np.load(g["flat"]).astype(np.float32)
            h, w = (flat.shape[0] // f) * f, (flat.shape[1] // f) * f
            tp = flat[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))
            tp /= max(float(np.percentile(tp, 99)), 1e-6)
            tp = np.clip(tp, 0, 1.5).astype(np.float32)
        _TP[key] = tp
    return _TP[key]


# float16 holds up to 65504; the pattern step stores frames and residuals in it to save memory.
# Calibrated values go past that (a bright star divided by a vignetted flat), and a plain cast turns
# them into inf, then NaN. Values beyond this limit are marked unusable instead.
F16_LIMIT = 60000.0


def to_f16(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`a` as float16 and a mask of the values that don't fit it (non-finite or beyond ±F16_LIMIT);
    those come back as 0 in the float16 array, never inf."""
    with np.errstate(invalid="ignore"):
        bad = ~(np.abs(a) <= F16_LIMIT)
    if bad.any():
        a = np.where(bad, np.float32(0), a)
    return a.astype(np.float16), bad


def pattern_frame(path: str, group: str, cal_dir: str, deband: bool = False):
    """One calibrated frame (float16 mosaic) and its usable-pixel mask, for the fixed-pattern estimate.
    Pixels too bright for float16 are left out of the mask (a star, not the sensor's pattern)."""
    try:
        _, meta, img, mask = _load_calibrated(path, group, cal_dir, deband=deband)
    except Exception:  # noqa: BLE001
        return None
    img16, bad = to_f16(img)
    if bad.any():
        mask = ~bad if mask is None else (mask & ~bad)
    return path, img16, mask


def fixed_pattern(res: list[np.ndarray], band: int = 128) -> np.ndarray:
    """Robust per-pixel mean over frames of their residuals (frame minus the sky), in sensor
    coordinates: per pixel, values far from the median of all frames (a star that wasn't
    fully modelled, a cosmic ray) are left out and the rest averaged."""
    n = len(res)
    h, w = res[0].shape
    out = np.zeros((h, w), np.float32)
    for r0 in range(0, h, band):
        b = slice(r0, min(h, r0 + band))
        x = np.stack([a[b].astype(np.float32) for a in res])
        with np.errstate(invalid="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)       # pixels unusable in every frame: left at 0
            med = np.nanmedian(x, axis=0)
            dev = np.abs(x - med)
            sc = 1.4826 * np.nanmedian(dev, axis=0)
            keep = dev <= 3.0 * np.maximum(sc, 1e-6)
        cnt = keep.sum(axis=0)
        m = np.where(keep, x, 0.0).sum(axis=0) / np.maximum(cnt, 1)
        out[b] = np.where(cnt >= max(3, n // 3), m, 0.0)
    return np.nan_to_num(out)


def measure_pattern(frames: list[dict], group: str, cal_dir: Path, shape: tuple, ref_bg, cfa, ss: dict,
                    workers: int, rep, load=None, matrix: str = "m",
                    overflow_nan: bool = True) -> tuple[np.ndarray | None, dict]:
    """The sensor's fixed pattern at every scale up to ~1/12 of the frame: what each frame
    has in common at the same *sensor* position once the sky (registered stack of these
    frames, mapped back onto each frame) is taken away. Stars and the nebula move with the
    sky, so they cancel; warm/cold pixels, dark residues and dust shadows a flat didn't
    match stay put on the sensor and are found. Needs frames that moved on the sensor.

    A tool's own frames (cometproc: each frame's comet left out, star-aligned): `load(f)` gives the
    worker's (function, arguments) for frame record f, the function returning (path, image, mask)
    or None; `matrix` names the record's alignment; overflow_nan=False keeps float16's own
    overflow (inf) where a residual doesn't fit (cometproc's), and pixels left out of every frame
    then raise no warning."""
    import cv2
    load = load or (lambda f: (pattern_frame, (f["path"], group, str(cal_dir), bool(ss.get("deband_frames", True)))))
    order = sorted(frames, key=lambda f: f["path"])
    pick = [order[int(i)] for i in np.linspace(0, len(order) - 1, min(ss["pattern_frames"], len(order)))]
    pick = list({f["path"]: f for f in pick}.values())
    by_path = {f["path"]: f for f in pick}
    data = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(fn, *args) for fn, args in map(load, pick)]
        for done, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            if r is not None:
                data[r[0]] = (r[1], r[2])
            rep.progress(done, len(pick), f"{group}: measuring the sensor pattern", every_s=0)
    data = {f["path"]: data[f["path"]] for f in pick if f["path"] in data}     # summed in a fixed order
    if len(data) < ss["pattern_min_frames"]:
        return None, {"used": False, "reason": "too few frames could be read"}
    rbg = np.asarray(ref_bg, np.float32)
    h, w = shape
    fshape = next(iter(data.values()))[0].shape

    def to_ref(path):
        f = by_path[path]
        img, mask = data[path]
        rgb = (demosaic(img.astype(np.float32), cfa) - np.asarray(f["bg"], np.float32)) * np.float32(f["k"]) + rbg
        m = np.asarray(f[matrix], np.float64)
        ok = warp_mask(mask if mask is not None else np.ones(fshape, bool), m, shape) > 0.999
        return warp(rgb, m, shape, "linear"), ok

    # the sky: a clipped mean of these frames, registered (two passes over the frames in memory)
    s1 = np.zeros((h, w, 3), np.float32)
    s2 = np.zeros((h, w, 3), np.float32)
    nn = np.zeros((h, w), np.float32)
    for p in data:
        x, ok = to_ref(p)
        x[~ok] = 0
        s1 += x
        s2 += x * x
        nn += ok
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s1 / nn[..., None]
        sd = np.sqrt(np.maximum(s2 / nn[..., None] - mean ** 2, 0))
    s1[:] = 0
    nn2 = np.zeros((h, w, 3), np.float32)
    for p in data:
        x, ok = to_ref(p)
        keep = ok[..., None] & (np.abs(x - mean) <= 2.5 * sd + 1e-6)
        s1 += np.where(keep, x, 0)
        nn2 += keep
    with np.errstate(invalid="ignore", divide="ignore"):
        sky = np.where(nn2 > 0, s1 / np.maximum(nn2, 1), mean).astype(np.float32)
    have = nn >= max(3, len(data) // 2)
    del s1, s2, nn2, mean, sd
    sky = np.nan_to_num(sky)
    # each frame minus the sky mapped back onto it (in its own brightness units), as a mosaic
    cm = channel_masks(fshape, cfa)
    res = []
    for p in data:
        f = by_path[p]
        img, mask = data[p]
        inv = cv2.invertAffineTransform(np.asarray(f[matrix], np.float64))
        back = warp(sky, inv, fshape, "linear")
        back = (back - rbg) / np.float32(f["k"]) + np.asarray(f["bg"], np.float32)
        okb = warp_mask(have.astype(np.float32), inv, fshape) > 0.999
        mos = np.zeros(fshape, np.float32)
        for c in range(3):
            mos[cm[c]] = back[..., c][cm[c]]
        r = img.astype(np.float32) - mos
        bad = ~okb if mask is None else (~okb | ~mask)
        r[bad] = np.nan
        if overflow_nan:
            r16, too_big = to_f16(r)
            r16[too_big] = np.nan              # NaN (unusable), not 0, where it didn't fit (or was NaN)
        else:
            r16 = r.astype(np.float16)
        res.append(r16)
        data[p] = None
    if overflow_nan:
        pat = fixed_pattern(res)
    else:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)     # pixels left out in every frame (the comet)
            pat = fixed_pattern(res)
    del res
    # keep scales up to ~1/12 of the frame; larger, smooth differences are left to the
    # gradient matching (integrate) and background removal (finish)
    from scipy import ndimage
    sig = fshape[1] / 24.0
    for dy in (0, 1):
        for dx in (0, 1):
            plane = pat[dy::2, dx::2]
            pat[dy::2, dx::2] = plane - ndimage.gaussian_filter(plane, sig / 2, mode="nearest")
    rms = float(1.4826 * np.median(np.abs(pat[::3, ::3])))
    return pat, {"used": True, "frames": len(data), "rms": rms}


def measure(path: str, group: str, cal_dir: str, max_stars: int, sat_level: float, star_sigma: float,
            aperture: float = 4.0, deband: bool = False, trail_opts: dict | None = None) -> dict:
    """Stars, sky and noise of one calibrated frame at half resolution; with trail_opts ({"sigma",
    "min_length"}), its satellite and plane trails too (astrocore.trails, full-resolution pixels)."""
    try:
        mosaic, meta, img, mask = _load_calibrated(path, group, cal_dir, deband=deband)
        dark_k = _CALIBS[cal_dir].last_dark_k
        rgb = _frames.superpixel(img, meta["cfa"])
        lum = rgb.mean(axis=2)
        lev = _frames.cell_max(raw_level(mosaic, meta))
        valid = None
        if mask is not None:
            h, w = (mask.shape[0] // 2) * 2, (mask.shape[1] // 2) * 2
            mm = mask[:h, :w]
            valid = mm[0::2, 0::2] & mm[0::2, 1::2] & mm[1::2, 0::2] & mm[1::2, 1::2]
        st = _stars.detect(lum, sigma=star_sigma, max_stars=max_stars, saturation=sat_level, raw_level=lev,
                           valid=valid)
        sample = (slice(None, None, 3), slice(None, None, 3))
        vs = valid[sample] if valid is not None else None
        bg, noise, noise8 = [], [], []
        v8 = (_frames.block_mean(valid.astype(np.float32), 4) > 0.99) if valid is not None else None
        for c in range(3):
            ch = rgb[..., c]
            v = ch[sample][vs] if vs is not None else ch[sample].ravel()
            bg.append(float(np.median(v)))
            noise.append(_stars.robust_noise(np.where(valid, ch, np.nan) if valid is not None else ch))
            b8 = _frames.block_mean(ch, 4)        # 8x8 full-resolution pixels: comparable with the stack
            noise8.append(_stars.robust_noise(np.where(v8, b8, np.nan) if v8 is not None else b8))
        shape = _stars.shape_stats(st)
        # one fixed aperture for every frame of the group, so brightness ratios don't depend on
        # how large each star looked when detected
        st["aflux"] = _stars.aperture_flux(lum, st["x"], st["y"], aperture)
        found = _find_trails(lum, valid, rgb, trail_opts)
        return {**found, "path": path, "ok": True, "stars": {k: (v.tolist() if isinstance(v, np.ndarray) else v)
                                                    for k, v in st.items()},
                "bg": bg, "noise": noise, "noise8": noise8, "noise_lum": float(st["noise"]), "fwhm": 2 * shape["fwhm"],
                "elong": shape["elong"], "shape": list(img.shape), "cfa": meta["cfa"], "dark_k": dark_k,
                "binned": int(meta.get("binned", 1)), "deband": meta.get("deband_ratio")}
    except Exception as e:  # noqa: BLE001
        return {"path": path, "ok": False, "error": f"{type(e).__name__}: {e}"}


def _find_trails(lum: np.ndarray, valid, rgb: np.ndarray, opts: dict | None) -> dict:
    """A frame's trails (full resolution) and, when it has some, a thumbnail for trails.jpg. A failed
    search costs the frame nothing: it is noted and the frame stacked as before."""
    if opts is None:
        return {}
    from . import trails as _trails
    try:
        found = _trails.detect(lum, valid, sigma=float(opts.get("sigma", _trails.SIGMA)),
                               min_length=float(opts.get("min_length", _trails.MIN_LENGTH)),
                               protect=opts.get("protect", ()))
    except Exception as e:  # noqa: BLE001
        return {"trails": [], "trail_error": f"{type(e).__name__}: {e}"}
    out = {"trails": _trails.to_full(found)}
    if found:
        out["trail_thumb"], out["trail_f"] = _trails.thumb(rgb)
    return out


def trail_options(ss: dict) -> dict | None:
    """stack.trails / trail_sigma / trail_min_length as detect's options; None when the search is off."""
    from . import trails as _trails
    mode = str(ss.get("trails", "mask")).lower()
    if mode not in _trails.MODES or mode == "off":
        return None
    return {"mode": mode, "sigma": float(ss.get("trail_sigma", _trails.SIGMA)),
            "min_length": float(ss.get("trail_min_length", _trails.MIN_LENGTH))}


def trail_mode(ss: dict) -> str:
    from . import trails as _trails
    mode = str(ss.get("trails", "mask")).lower()
    return mode if mode in _trails.MODES else "mask"


def _t_thresholds(kappa: float, max_df: int = 512) -> np.ndarray:
    """Student-t quantiles by degrees of freedom, for the same false-rejection rate as a
    kappa-sigma clip on Gaussian noise, shared over the three colours (a pixel is rejected
    if any colour is out)."""
    from scipy import stats
    tail = 2 * stats.norm.sf(kappa) / 3            # two-sided, per colour
    df = np.arange(max_df, dtype=np.float64)
    df[0] = 1
    return stats.t.isf(tail / 2, df)


def trail_rows(fr: dict, job: dict, field: np.ndarray, m, full, y0: int, y1: int) -> np.ndarray | None:
    """Output rows y0..y1 that the frame's trails cover (job["trail_mask"] on and the frame has some),
    else None. The mask is made in the frame's sensor pixels and mapped like the frame."""
    if not (job.get("trail_mask") and fr.get("trails")):
        return None
    from . import trails as _trails
    t = _trails.mask(fr["trails"], field.shape) & field
    return mask_rows(t, m, full, y0, y1, 0.001)


def accumulate(job: dict) -> dict:
    """Pass 1 (sums for mean and spread) or pass 2 (clipped sums) over a chunk of frames.

    job["rows"] = [y0, y1]: only those output rows are warped and summed (a band, see two_pass);
    the 1/8-resolution throughput map covers the whole frame and is made only with job["small_maps"]
    (the first band)."""
    full = tuple(job["shape"])
    y0, y1 = job.get("rows") or (0, full[0])
    shape = (y1 - y0, full[1])
    h, w = full
    pass2 = job["pass"] == 2
    if pass2:
        # pass-1 sums, so each frame can be compared with the mean and spread of the *other* frames
        p_sw = np.load(job["sw_file"], mmap_mode="r")
        p_swx = np.load(job["swx_file"], mmap_mode="r")
        p_swx2 = np.load(job["swx2_file"], mmap_mode="r")
        p_n = np.load(job["n_file"], mmap_mode="r")
    sw = np.zeros(shape, np.float32)
    swx = np.zeros(shape + (3,), np.float64)
    swx2 = np.zeros(shape + (3,), np.float64) if not pass2 else None
    swsat = np.zeros(shape, np.float32) if not pass2 else None
    swcov = np.zeros(shape, np.float32) if not pass2 else None
    # how much light the optics delivered at each stack pixel (the flat, mapped like the frame,
    # at 1/8 resolution): vignetted corners are noisier after flat-fielding
    f8 = 8
    swtp = np.zeros((h // f8 + 1, w // f8 + 1), np.float32) if (not pass2 and job.get("small_maps", True)) else None
    ncount = np.zeros(shape, np.uint16) if not pass2 else None
    nrej = np.zeros(shape, np.uint16) if pass2 else None
    # trails (astrocore.trails): each frame's trail pixels left out of it in both passes
    ntrail = np.zeros(shape, np.uint16) if (not pass2 and job.get("trail_mask")) else None
    kappa = job["clip_sigma"]
    t_table = None
    import cv2
    for fr in job["frames"]:
        # the previous frame's arrays go before the next one is read (else two frames are held at once)
        mosaic = img = mask = sat = field = rgb = cov = good = None   # noqa: F841
        mosaic, meta, img, mask = _load_calibrated(fr["path"], job["group"], job["cal_dir"], job.get("pattern"),
                                                   deband=bool(job.get("deband")))
        sat = raw_level(mosaic, meta) >= job["sat_level"]
        sat = cv2.dilate(sat.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        field = mask if mask is not None else np.ones(full, bool)
        mosaic = None
        rgb = demosaic(img, meta["cfa"])
        img = None
        k = np.float32(fr["k"])
        rgb = (rgb - np.asarray(fr["bg"], np.float32)) * k + np.asarray(job["ref_bg"], np.float32)
        m = np.asarray(fr["m"], np.float64)
        rgb = warp_rows(rgb, m, full, y0, y1, job["interp"])
        cov = mask_rows(field, m, full, y0, y1, 0.999)
        good = cov & mask_rows(field & ~sat, m, full, y0, y1, 0.999)
        unsat = good
        tw = trail_rows(fr, job, field, m, full, y0, y1)
        if tw is not None:
            good = good & ~tw
        wgt = np.float32(fr["w"])
        if not pass2:
            g = good.astype(np.float32) * wgt
            tp = _throughput_small(job["cal_dir"], job["group"], f8) if swtp is not None else None
            if tp is not None:
                ms = np.asarray(m, np.float64).copy()
                # the same mapping for pixel centres at 1/f8 resolution
                ms[:, 2] = (ms[:, 2] + 0.5 + 0.5 * (f8 - 1) * (ms[:, 0] + ms[:, 1])) / f8 - 0.5
                swtp += cv2.warpAffine(tp, ms, (swtp.shape[1], swtp.shape[0]), flags=cv2.INTER_LINEAR,
                                       borderMode=cv2.BORDER_CONSTANT, borderValue=0) * wgt
            sw += g
            gx = rgb * g[..., None]
            swx += gx
            swx2 += gx * rgb
            swcov += cov.astype(np.float32) * wgt
            swsat += (cov & ~unsat).astype(np.float32) * wgt
            ncount += good
            if ntrail is not None and tw is not None:
                ntrail += unsat & tw
        else:
            # Leave-one-out test: with the frame's own value inside the mean and spread, a single
            # outlier can never lie more than (N-1)/sqrt(N) sigma out (2.3 sigma for 7 frames), so a
            # 3-sigma clip would never fire in small stacks. Done in bands to bound memory.
            floor = 0.5 * fr["noise_norm"]          # guard against a spread that came out ~0 by chance
            if t_table is None:
                t_table = _t_thresholds(kappa)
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
                # a new value around the others' mean follows Student's t with n-1 degrees of
                # freedom, scaled by sqrt(1 + 1/n): thresholds that reject as rarely as kappa sigma would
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
        res.update(swx2=swx2, swsat=swsat, swcov=swcov, ncount=ncount, swtp=swtp)
        if ntrail is not None:
            res["ntrail"] = ntrail
    else:
        res.update(nrej=nrej)
    return res


# --------------------------------------------------------------------------- one group

def _read_manifest(out: Path) -> list[dict]:
    with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# astrocore's own stack (accumulate / stack_group, used by deepskyproc), bytes per sensor pixel, measured with made-up
# 12-megapixel frames through the real code; see resources.band_memory
STACK_MEMORY = {"worker_fixed": 62.0, "worker_band": 82.0, "parent_loop_fixed": 28.0, "parent_loop_band": 120.0,
                "parent_pictures": 108.0}


def _measure_group(cal_dir, gen, group, paths, rep, rows, ss, star_sigma):
    """Step 1: every frame measured (stars, background, noise), in the frames' order."""
    from .resources import workers_for
    # 1. measure (aperture: twice the group's typical star FWHM, in half-resolution pixels)
    fw = [_f(r.get("fwhm_px")) for r in rows]
    fw = [x for x in fw if math.isfinite(x)]
    aperture = float(np.clip(np.median(fw) if fw else 6.0, 6.0, 50.0))     # 2 x FWHM/2
    meas: dict[str, dict] = {}
    t_opts = trail_options(ss)
    with ProcessPoolExecutor(max_workers=gen["workers"] or workers_for(0.4, 16)) as pool:
        futs = [pool.submit(measure, p, group, str(cal_dir), ss["max_stars"], ss["saturation_level"], star_sigma,
                            aperture, bool(ss.get("deband_frames", True)), t_opts) for p in paths]
        for done, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            meas[r["path"]] = r
            rep.progress(done, len(paths), f"{group}: measuring")
    meas = {p: meas[p] for p in paths if p in meas}     # in the frames' order, not the workers'
    left_out = {p: m["error"] for p, m in meas.items() if not m["ok"]}
    ok = [meas[p] for p in paths if meas[p]["ok"]]
    for m in ok:
        m["stars"] = {k: (np.asarray(v) if isinstance(v, list) else v) for k, v in m["stars"].items()}
    return left_out, meas, ok, t_opts


def _register_group(left_out, ok, ref, shape, ss, t_opts):
    """Steps 3-4: each frame registered on the reference, and its brightness matched (photometry)."""
    # 3. register, 4. photometry
    frames = []
    for m in ok:
        if m is ref:
            res = {"ok": True, "m": np.array([[1.0, 0, 0], [0, 1.0, 0]]), "matches": m["stars"]["count"], "rms": 0.0,
                   "scale": 1.0, "rotation": 0.0, "pairs": np.column_stack([np.arange(m["stars"]["count"])] * 2)}
        else:
            res = _stars.match(m["stars"], ref["stars"], tol_px=ss["match_tol_px"] / 2,
                               min_matches=ss["min_matches"], scale_range=(0.97, 1.03))
        if not res["ok"]:
            left_out[m["path"]] = f"not aligned: {res.get('reason', '')}"
            continue
        if tuple(m["shape"]) != shape:
            left_out[m["path"]] = f"image size {m['shape']} differs from the reference {list(shape)}"
            continue
        pairs = res["pairs"]
        sa, sb = m["stars"], ref["stars"]
        fa, fb = sa["aflux"][pairs[:, 0]], sb["aflux"][pairs[:, 1]]
        use = (~sa["sat"][pairs[:, 0]]) & (~sb["sat"][pairs[:, 1]]) & np.isfinite(fa) & np.isfinite(fb) & \
              (fa > 0) & (fb > 0)
        pr = pairs[use]
        pr = pr[np.argsort(-sb["aflux"][pr[:, 1]])][:60]
        if ss["normalise"] == "stars" and len(pr) >= 5:
            k = float(np.median(sb["aflux"][pr[:, 1]] / sa["aflux"][pr[:, 0]]))
        else:
            k = float(np.median(ref["noise"]) / max(np.median(m["noise"]), 1e-9)) if ss["normalise"] == "background" else 1.0
        if not (0.05 < k < 20):
            left_out[m["path"]] = f"brightness ratio to the reference {k:.3g} (cloud?)"
            continue
        frames.append({"path": m["path"], "m": to_full_res(res["m"]).tolist(), "k": k, "bg": m["bg"],
                       "noise_norm": float(np.median(m["noise"])) * k, "matches": res["matches"],
                       "rms_px": 2 * res["rms"], "rotation": res["rotation"], "scale": res["scale"],
                       "fwhm": m["fwhm"], "stars": int(m["stars"]["count"]), "dark_k": m.get("dark_k"),
                       "banding": m.get("deband"), **({"trails": m.get("trails", [])} if t_opts else {})})
    return frames


def _group_pattern(cal_dir, frames, group, out_dir, ref, rep, shape, ss, workers):
    """Step 4b: the fixed sensor pattern, measured from the lights (when the frames moved)."""
    # 4b. fixed sensor pattern, measured from the lights (needs the frames to have moved)
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern_file, pattern_info = None, {"used": False}
    pat = None
    if ss["pattern_removal"] and len(frames) >= ss["pattern_min_frames"]:
        offs = np.array([[f["m"][0][2], f["m"][1][2]] for f in frames])
        fwhm = float(np.nanmedian([f["fwhm"] for f in frames])) if frames else 4.0
        span = float(np.median(np.hypot(*(offs - np.median(offs, axis=0)).T)) * 2)
        need = max(20.0, 4.0 * (fwhm if math.isfinite(fwhm) else 4.0))
        if span >= need:
            pat, pattern_info = measure_pattern(frames, group, cal_dir, shape, ref["bg"], ref["cfa"], ss,
                                                workers, rep)
            if pat is not None:
                pattern_file = out_dir / "pattern.npy"
                np.save(pattern_file, np.clip(pat, -F16_LIMIT, F16_LIMIT).astype(np.float16))
                pattern_info.update(drift_px=round(span, 1))
                rep.info(f"{group}: fixed sensor pattern (warm/cold pixels, dust shadows) measured from "
                         f"{pattern_info['frames']} frames, rms {pattern_info['rms']:.2f} ADU; removed from every frame")
        else:
            pattern_info = {"used": False, "reason": f"frames moved only ~{span:.0f} px on the sensor (need {need:.0f})"}
            rep.info(f"{group}: frames barely moved on the sensor (~{span:.0f} px): fixed pattern not measured")
    elif not ss["pattern_removal"]:
        pattern_info = {"used": False, "reason": "stack.pattern_removal is off"}
    del pat
    return pattern_file, pattern_info


def _stack_passes(bands, cal_dir, frames, group, out_dir, pattern_file, ref, rep, shape, ss, t_mask, workers):
    """Step 5: the stack, two streaming passes in parallel chunks."""
    # 5. stack: two streaming passes in parallel chunks
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    chunks = [frames[i::workers] for i in range(workers)]
    chunks = [c for c in chunks if c]
    base_job = {"group": group, "cal_dir": str(cal_dir), "shape": list(shape), "ref_bg": ref["bg"],
                "sat_level": ss["saturation_level"], "interp": ss["interpolation"], "clip_sigma": ss["clip_sigma"],
                "min_clip_frames": ss["min_clip_frames"], "pattern": str(pattern_file) if pattern_file else None,
                "deband": bool(ss.get("deband_frames", True)), "trail_mask": t_mask}
    res = two_pass(accumulate, chunks, {**base_job, "small_maps": False}, shape, bands, work, rep, group,
                   keep=("sw", "swcov", "swsat", "ncount") + (("ntrail",) if t_mask else ()),
                   first_band={"small_maps": True}, first_keys=("swtp",))
    stack, sw, cover_w, sat_w, tp_small = res["stack"], res["sw"], res["swcov"], res["swsat"], res.get("swtp")
    n = res["ncount"].astype(np.float32)
    nrej = res["nrej"]
    ntrail = res.get("ntrail")
    del res
    trail_frac = None
    if ntrail is not None:
        tot = n + ntrail
        trail_frac = np.where(tot > 0, ntrail / np.maximum(tot, 1), 0).astype(np.float32)
        del tot, ntrail
    have = sw > 0
    wsum = float(sum(f["w"] for f in frames))
    covered = cover_w > 0
    sat_frac = np.where(covered, sat_w / np.maximum(cover_w, 1e-9), 0.0).astype(np.float32)
    # saturated everywhere: fill with the brightest valid value, so star cores show white
    fill = np.percentile(stack[have], 99.99, axis=0) if have.any() else np.zeros(3, np.float32)
    sat_all = covered & ~have
    stack[sat_all] = np.maximum(stack[sat_all], fill)          # in place: no second copy of the stack
    stack[~covered] = 0.0
    rej_frac = np.where(n > 0, nrej / np.maximum(n, 1), 0).astype(np.float32)
    del n, nrej, sat_all
    shutil.rmtree(work, ignore_errors=True)
    return cover_w, covered, rej_frac, sat_frac, stack, tp_small, trail_frac, wsum


def _calibration_check(frames, group, night_out, out_dir, pattern_file, pattern_info, rep, stack, valid):
    """The calibration check: dust the flat did not correct (from the pattern, away from bright objects in the
    stack) and how the flat fits."""
    # calibration check: dust the flat did not correct (from the pattern, away from bright
    # objects in the stack) and how the flat fits
    from . import calcheck
    pat = np.load(pattern_file).astype(np.float32) if pattern_file else None
    cal_check = calcheck.stack_check(night_out if night_out is not None else out_dir.parent.parent, group, pat,
                                     frames, out_dir / "calibration_check.jpg", pattern_info, rep, stack, valid)
    del pat
    return cal_check


def _trails_report(frames, group, images, masked_fraction, meas, out_dir, rep, report, ss, t_fixed, t_mode,
                   t_opts):
    """The trails: their contact sheet and summary in the report, and a warning when there are too few frames to clip them."""
    from . import trails as _trails
    if t_opts:
        sheet = _trails.contact_sheet(
            [{"name": Path(f["path"]).name, "thumb": meas[f["path"]].get("trail_thumb"),
              "f": meas[f["path"]].get("trail_f", 1), "trails": f.get("trails")} for f in frames],
            out_dir / "trails.jpg")
        if sheet:
            images.append(sheet)
        report["trails"] = _trails.summary(frames, t_mode, masked_fraction if t_mode == "mask" else None,
                                           t_fixed, sheet)
        rep.info(_trails.message(group, report["trails"]))
        if (t_mode == "report" and report["trails"]["frames_with_trails"]
                and len(frames) < ss["min_clip_frames"]):
            rep.warning(f"{group}: {len(frames)} frames is fewer than stack.min_clip_frames "
                        f"({ss['min_clip_frames']}), so nothing is clipped: the trails stay in the stack "
                        f"(stack.trails = mask leaves them out)")
    else:
        report["trails"] = _trails.summary(frames, "off")


def stack_group(group: str, rows: list[dict], cal_dir: Path, out_dir: Path, settings: dict, rep,
                object_name: str = "", gear_info: dict | None = None, night_out: Path | None = None) -> dict:
    """gear_info: this group's gear from the shared gear file ({"setup", "pixel_um", "focal_mm"}),
    for the image scale in the report and FITS header; None = the camera's entry in the built-in
    gear list and the EXIF focal length."""
    ss, gen = settings["stack"], settings["general"]
    paths = sorted(r["path"] for r in rows)
    star_sigma = settings["inventory"]["star_sigma"]
    t0 = time.time()

    left_out, meas, ok, t_opts = _measure_group(cal_dir, gen, group, paths, rep, rows, ss, star_sigma)
    if len(ok) < ss["min_frames"]:
        return {"status": "nothing", "group": group, "reason": f"only {len(ok)} readable frames"}

    # 2. reference: sharpest among frames with at least 70% of the median star count
    counts = np.array([m["stars"]["count"] for m in ok])
    cand = [m for m in ok if m["stars"]["count"] >= 0.7 * np.median(counts) and math.isfinite(m["fwhm"])] or ok
    ref = min(cand, key=lambda m: m["fwhm"] if math.isfinite(m["fwhm"]) else 1e9)
    shape = tuple(ref["shape"])
    # stacking workers and bands of rows from the measured memory (bands only when one worker
    # wouldn't fit with the frame whole)
    from . import resources
    px = int(shape[0] * shape[1])
    bands, workers = resources.stack_plan(ss.get("bands", "auto"), ss["workers"], px, STACK_MEMORY,
                                          "stack_double", cap=3, reporter=rep, what=f"{group}: stacking")

    frames = _register_group(left_out, ok, ref, shape, ss, t_opts)
    if len(frames) < ss["min_frames"]:
        return {"status": "nothing", "group": group, "reason": f"only {len(frames)} frames aligned",
                "left_out": left_out}
    noise = np.array([f["noise_norm"] for f in frames])
    if ss["weights"] == "noise":
        wts = (noise.min() / noise) ** 2
    else:
        wts = np.ones(len(frames))
    for f, w in zip(frames, wts, strict=True):
        f["w"] = float(w)
    rep.info(f"{group}: {len(frames)} frames aligned to {Path(ref['path']).name}"
             + (f", {len(left_out)} left out" if left_out else "")
             + f"; brightness x{min(f['k'] for f in frames):.2f}..x{max(f['k'] for f in frames):.2f}")
    # trails: streaks at the same place in several frames are features (spikes, nebula edges), not trails
    from . import trails as _trails
    t_mode = trail_mode(ss) if t_opts else "off"
    t_fixed = _trails.drop_fixed(frames, "m") if t_opts else []
    t_mask = t_mode == "mask" and any(f.get("trails") for f in frames)

    pattern_file, pattern_info = _group_pattern(cal_dir, frames, group, out_dir, ref, rep, shape, ss, workers)

    (cover_w, covered, rej_frac, sat_frac, stack, tp_small, trail_frac, wsum) = _stack_passes(
            bands, cal_dir, frames, group, out_dir, pattern_file, ref, rep, shape, ss, t_mask, workers)

    # outputs: the maps first, then (with only the stack and its valid pixels left) the pictures
    valid = covered & (cover_w >= 0.5 * wsum)
    cal_check = _calibration_check(frames, group, night_out, out_dir, pattern_file, pattern_info, rep, stack,
                                   valid)
    maps = {"coverage": (cover_w / wsum).astype(np.float16), "saturated": sat_frac.astype(np.float16),
            "rejected": rej_frac.astype(np.float16)}
    masked_fraction = None
    if trail_frac is not None:
        maps["trails"] = trail_frac.astype(np.float16)
        masked_fraction = float(trail_frac[valid].mean()) if valid.any() else 0.0
        del trail_frac
    if tp_small is not None and tp_small.any():
        import cv2
        cw_small = cv2.resize(cover_w, (tp_small.shape[1], tp_small.shape[0]), interpolation=cv2.INTER_AREA)
        with np.errstate(invalid="ignore", divide="ignore"):
            tps = np.where(cw_small > 0, tp_small / np.maximum(cw_small, 1e-9), 0).astype(np.float32)
        maps["throughput"] = np.clip(cv2.resize(tps, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR),
                                     0, 1.5).astype(np.float16)
    np.savez_compressed(out_dir / "maps.npz", **maps)
    rejected_fraction = float(rej_frac[valid].mean()) if valid.any() else 0.0
    saturated_area_fraction = float((sat_frac[valid] > 0.5).mean()) if valid.any() else 0.0
    del maps, cover_w, sat_frac, rej_frac, covered      # (_stack_passes' other maps were freed on its return)
    ref_row = next(r for r in rows if r["path"] == ref["path"])
    exp, iso = _f(ref_row["exposure_s"]), int(_f(ref_row["iso"], 0))
    used_rows = [r for r in rows if r["path"] in {f["path"] for f in frames}]
    total_exp = sum(_f(r["exposure_s"], 0) for r in used_rows)
    outs = settings["stack"]["outputs"]
    images = []
    if outs.get("float32", True):
        from .render import write_float
        images.append(write_float(out_dir / "stack_float32.tif", stack))
    if outs.get("fits", True):
        from .render import write_fits
        times = sorted(r["timestamp"] for r in used_rows if r.get("timestamp"))
        images.append(write_fits(out_dir / "stack.fits", stack, {
            "OBJECT": object_name or None, "INSTRUME": ref_row.get("camera"),
            "EXPTIME": total_exp, "EXPOSURE": exp, "ISOSPEED": iso, "STACKCNT": len(frames),
            "FOCALLEN": _gear_focal(gear_info, ref_row), "XPIXSZ": _gear_pixel(gear_info, ref_row),
            "TELESCOP": (gear_info or {}).get("setup"), "DATE-OBS": times[0] if times else None,
            "PROGRAM": _program(), "BAYERPAT": "none (demosaiced RGB)"}))
    from .render import previews
    pv = previews(stack, valid, settings["render"], out_dir, "preview", ss["jpeg_quality"], outs.get("tiff16", True))
    images += pv["images"]
    # noise in 8x8-pixel blocks (beyond the interpolation's reach), the same way for one frame and the stack
    sv = _frames.block_mean(valid.astype(np.float32), 8) > 0.99
    bg_noise = [_stars.robust_noise(np.where(sv, _frames.block_mean(stack[..., c], 8), np.nan)) for c in range(3)]
    ref_k = next(f["k"] for f in frames if f["path"] == ref["path"])
    one = float(np.median([np.median(meas[f["path"]]["noise8"]) * f["k"] for f in frames])) / ref_k
    binned = int(meas[ref["path"]].get("binned", 1) or 1)
    cam_px, focal = _gear_pixel(gear_info, ref_row), _gear_focal(gear_info, ref_row)
    scale = 206.265 * cam_px * binned / focal if cam_px and focal else None
    report = {
        "group": group, "reference": ref["path"],
        "camera": ref_row.get("camera", ""), "pixel_um": cam_px, "binned": binned,
        "focal_mm": focal, "gear_setup": (gear_info or {}).get("setup"),
        "gear_source": "gear file" if gear_info else "EXIF + built-in camera list",
        "image_scale_arcsec_px": round(scale, 3) if scale else None,
        "fwhm_arcsec_median": None, "frames_used": len(frames), "left_out": left_out, "fixed_pattern": pattern_info,
        "calibration_check": cal_check,
        "exposure_s": exp, "iso": iso, "total_exposure_s": total_exp,
        "fwhm_px_median": float(np.median([f["fwhm"] for f in frames])),
        "stack_noise_rgb_8px": [float(x) for x in bg_noise],
        "single_frame_noise_8px": one,
        "noise_reduction": float(one / max(np.median(bg_noise), 1e-12)),
        "noise_reduction_ideal": float(np.sqrt(sum(f["w"] for f in frames) ** 2 / sum(f["w"] ** 2 for f in frames))),
        "rejected_fraction": rejected_fraction,
        "saturated_area_fraction": saturated_area_fraction,
        "white_balance_preview": pv["white_balance"],
        "frames": [{k: (round(v, 5) if isinstance(v, float) else v) for k, v in f.items() if k != "bg"}
                   for f in frames],
        "seconds": round(time.time() - t0, 1),
    }
    bands = [f["banding"] for f in frames if f.get("banding") is not None]
    report["frame_banding"] = ({"enabled": True, "frames_measured": len(bands),
                                "frames_debanded": int(sum(b >= 1.5 for b in bands)),
                                "ratio_median": round(float(np.median(bands)), 2) if bands else None}
                               if ss.get("deband_frames", True) else {"enabled": False})
    if scale:
        report["fwhm_arcsec_median"] = round(report["fwhm_px_median"] * scale, 2)
    _trails_report(frames, group, images, masked_fraction, meas, out_dir, rep, report, ss, t_fixed, t_mode, t_opts)
    write_json(out_dir / "report.json", report)
    rep.info(f"{group}: {len(frames)} frames, {total_exp / 60:.1f} min; noise down x{report['noise_reduction']:.1f} "
             f"vs one frame (ideal x{report['noise_reduction_ideal']:.1f}); "
             f"{report['rejected_fraction'] * 100:.2f}% of pixel values rejected "
             f"({report['seconds']:.0f} s)"
             + (f"; row banding removed from {report['frame_banding']['frames_debanded']} of {len(frames)} frames"
                if report["frame_banding"].get("frames_debanded") else "")
             + (f"; {scale:.2f}\"/px, stars {report['fwhm_arcsec_median']:.1f}\" across" if scale else ""))
    return {"status": "ok", "group": group, "frames": len(frames), "left_out": len(left_out), "iso": iso,
            "exposure_s": exp, "total_exposure_s": total_exp, "optics": ref_row.get("optics", ""),
            "image_scale_arcsec_px": report["image_scale_arcsec_px"], "gear_setup": report["gear_setup"],
            "fwhm_px": report["fwhm_px_median"], "noise": float(np.median(bg_noise)),
            "reference": Path(ref["path"]).name, "images": images, "out": str(out_dir), "calibration_check": cal_check,
            "trails": {k: report["trails"][k] for k in ("mode", "frames_with_trails", "trails", "masked_fraction")},
            "stack": str(out_dir / "stack_float32.tif"), "preview": str(out_dir / "preview.jpg")}


def _gear_pixel(gear_info: dict | None, row: dict) -> float | None:
    """Pixel size: the gear setup's, else the camera's entry in the built-in gear list."""
    if gear_info and gear_info.get("pixel_um"):
        return float(gear_info["pixel_um"])
    from . import gear as _g
    e = _g.database_camera(row.get("camera", "") or "")
    return float(e["pixel_um"]) if e and e.get("pixel_um") else None


def _gear_focal(gear_info: dict | None, row: dict) -> float | None:
    """Focal length: the gear setup's (with its reducer or Barlow), else the EXIF lens focal length."""
    if gear_info and gear_info.get("focal_mm"):
        return float(gear_info["focal_mm"])
    return _f(row.get("focal_mm"), 0) or None


# --------------------------------------------------------------------------- stage

def load_use_flags(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["group"]: (r.get("use") or "yes").strip().lower() for r in csv.DictReader(fh)}


def run_stack(out: Path, cal_dir: Path, settings: dict, reporter=None, object_name: str = "",
              gear: dict | None = None) -> dict:
    """gear: {light group: its gear info} from the shared gear file (see stack_group)."""
    from .events import Reporter
    rep = reporter or Reporter(_program())
    rows = _read_manifest(out)
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("cls") == "light" and r.get("group"):
            groups.setdefault(r["group"], []).append(r)
    stacks_dir = out / "stacks"
    stacks_dir.mkdir(parents=True, exist_ok=True)
    flags = load_use_flags(stacks_dir / "stacks.csv")
    results, skipped = [], []
    for g, rs in sorted(groups.items()):
        if len(rs) < settings["stack"]["min_frames"]:
            skipped.append({"group": g, "reason": f"only {len(rs)} frames"})
            rep.info(f"{g}: only {len(rs)} frames, not stacked")
            continue
        r = stack_group(g, rs, cal_dir, stacks_dir / g, settings, rep, object_name, (gear or {}).get(g), out)
        if r["status"] != "ok":
            skipped.append({"group": g, "reason": r.get("reason", "")})
            rep.warning(f"{g}: not stacked ({r.get('reason', '')})")
            continue
        r["use"] = flags.get(g, "yes")
        results.append(r)
    with open(stacks_dir / "stacks.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=STACK_FIELDS)
        w.writeheader()
        for r in results:
            w.writerow({"group": r["group"], "use": r["use"], "frames": r["frames"], "left_out": r["left_out"],
                        "iso": r["iso"], "exposure_s": f"{r['exposure_s']:g}",
                        "total_exposure_s": f"{r['total_exposure_s']:g}", "optics": r["optics"],
                        "fwhm_px": f"{r['fwhm_px']:.2f}", "noise": f"{r['noise']:.4g}", "reference": r["reference"],
                        "stack": r["stack"], "preview": r["preview"], "notes": ""})
    summary = {"status": "ok" if results else "nothing", "stacks": [{k: v for k, v in r.items()
                                                                      if k not in ("images", "calibration_check")}
                                                                     for r in results],
               "calibration_check": [f for r in results for f in r.get("calibration_check", [])],
               "skipped": skipped, "images": [i for r in results for i in r["images"]],
               "outputs": {"stacks": str(stacks_dir / "stacks.csv")}}
    write_json(stacks_dir / "summary.json", summary)
    return clean(summary)
