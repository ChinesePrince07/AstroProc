"""Darks, bias and flats for the lucky-imaging tools, built from the library's calibration captures.

  find_dark      the dark (same camera, frame size, depth and gain, the nearest exposure within a
                 tolerance) or else a bias for a capture, from the catalog's calibration records
  build_master   a calibration capture (video, burst, cube) combined: sigma-clipped mean
                 (flats.combine_frames), cached in the library's _calibration folder as .npy
  hot_pixel_map  isolated hot pixels in a master dark, or in the median of a capture's own frames
  build_flat     the master flat for a capture (flats.match's choice, less its flat-dark or bias),
                 cached like the masters

The records are the catalog's (astrocore.lucky.captures): cal_type, camera, width, height,
bit_depth, gain, exposure_ms, start_utc or date, files. Darks apply to raw sensor data only: SER, raw
AVI, camera raw files and FITS. A compressed video or JPEG has been processed by the camera already,
so a dark does not subtract from it cleanly.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from . import flats as _flats
from . import sources as _sources

RAW_KINDS = ("ser", "avi_raw", "raw", "fits")
EXPOSURE_TOL = 0.15           # a dark's exposure within this share of the capture's


def _key(rec: dict) -> tuple:
    return (str(rec.get("camera") or "").strip().lower(), rec.get("width"), rec.get("height"),
            (rec.get("bit_depth") or 0) > 8)


def find_dark(capture: dict, calibration: list[dict], tol: float = EXPOSURE_TOL) -> tuple[dict | None, str | None]:
    """The best dark (same camera, size, depth and gain; the nearest exposure within `tol`) or bias
    for a capture: (record, "dark" or "bias"), or (None, None)."""
    if capture.get("source_kind") not in RAW_KINDS:
        return None, None
    cands = [c for c in calibration if not c.get("error") and _key(c) == _key(capture)
             and c.get("gain") == capture.get("gain")]
    exp = capture.get("exposure_ms")
    darks = [c for c in cands if c.get("cal_type") == "dark" and exp and c.get("exposure_ms")
             and abs(c["exposure_ms"] - exp) <= tol * exp]
    if darks:
        return min(darks, key=lambda c: abs(c["exposure_ms"] - exp)), "dark"
    bias = [c for c in cands if c.get("cal_type") == "bias"]
    if bias:
        return bias[0], "bias"
    return None, None


def _cache_name(rec: dict, what: str, n: int) -> str:
    h = hashlib.sha1(("|".join(map(str, rec.get("files") or [])) + f"|{n}").encode("utf-8")).hexdigest()[:12]
    return f"master_{what}_{h}.npy"


def build_master(rec: dict, cache_dir, max_frames: int = 200, log=print) -> np.ndarray:
    """A calibration capture combined into one frame (raw units, float32, the frame's size): a
    sigma-clipped mean of at most `max_frames` frames spread through it. Cached in `cache_dir`."""
    files = rec.get("files") or []
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / _cache_name(rec, rec.get("cal_type") or "cal", max_frames)
    if out.exists():
        try:
            return np.load(out)
        except (OSError, ValueError):
            pass
    src = _sources.open_source(files if len(files) > 1 else files[0])
    try:
        n = min(src.n_frames, max_frames)
        idx = sorted(set(np.linspace(0, src.n_frames - 1, n).astype(int).tolist()))
        log(f"    building master {rec.get('cal_type')} from {len(idx)} frames of {Path(files[0]).name}")

        def frames():
            for _, fr in src.iter_frames(idx):
                yield fr
        master, _info = _flats.combine_frames(frames)
    finally:
        src.close()
    np.save(out, master)
    return master


def hot_pixel_map(img: np.ndarray, bayer: str | None, sigma: float = 6.0) -> np.ndarray:
    """Isolated hot pixels in a master dark or the median of light frames: each pixel against the
    median of its same-colour neighbours (2 apart on a Bayer mosaic), never more than 0.2 % of the
    sensor, and only where the neighbours are dark (not on the target)."""
    a = np.asarray(img, np.float32)
    if a.ndim == 3:
        a = a.mean(axis=2)
    step = 2 if bayer else 1
    pad = np.pad(a, step, mode="reflect")
    neigh = [pad[step + dy:step + dy + a.shape[0], step + dx:step + dx + a.shape[1]]
             for dy in (-step, 0, step) for dx in (-step, 0, step) if dx or dy]
    med = np.median(np.stack(neigh, 0), axis=0)
    diff = a - med
    mad = 1.4826 * float(np.median(np.abs(diff)))
    if mad < 1e-3:
        lim = np.percentile(np.abs(diff), 99.0)
        core = diff[np.abs(diff) <= lim]
        mad = float(core.std()) if core.size else 1.0
    noise = max(mad, 1e-3)
    bg = float(np.median(a))
    span = float(np.percentile(a, 99.9)) - bg
    hot = (diff > sigma * noise) & (med < bg + max(6 * noise, 0.05 * span))
    cap = int(0.002 * a.size)
    if hot.sum() > cap:
        thr = np.partition(diff[hot], -cap)[-cap]
        hot &= diff >= thr
    return hot


def median_of_frames(src, n: int = 31) -> np.ndarray:
    """The per-pixel median of n frames spread through a capture (for a hot-pixel map with no dark)."""
    idx = sorted(set(np.linspace(0, src.n_frames - 1, min(n, src.n_frames)).astype(int).tolist()))
    frames = [fr for _, fr in src.iter_frames(idx)]
    return np.median(np.stack(frames, 0), axis=0)


def build_flat(match: dict, cache_dir, bayer: str | None = None, black: float = 0.0, max_frames: int = 200,
               log=print) -> tuple[np.ndarray, dict]:
    """The master flat for a capture from flats.match's choice: the flat capture combined, less its
    flat-dark (or bias, else `black`), normalised (flats.master_flat). Cached in `cache_dir`.
    Returns (flat, report)."""
    flat_rec = match["flat"]
    cache_dir = Path(cache_dir)
    combined = build_master(flat_rec, cache_dir, max_frames, log)
    dark = bias = None
    fd = match.get("flat_dark")
    if fd is not None:
        m = build_master(fd, cache_dir, max_frames, log)
        if m.shape == combined.shape:
            if match.get("flat_dark_kind") == "bias":
                bias = m
            else:
                dark = m
    flat, rep = _flats.master_flat(combined, bayer, flat_dark=dark, bias=bias, black=black)
    rep.update(file=str((flat_rec.get("files") or [""])[0]), same_session=match.get("same_session"),
               days=match.get("days"), flat_dark=match.get("flat_dark_kind"), note=match.get("note"))
    return flat, rep
