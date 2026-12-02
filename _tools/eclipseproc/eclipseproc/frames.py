"""Per-frame loading and measurement.

Each raw file is reduced to a small set of numbers (brightness statistics,
saturation, structure of the brightest region, sharpness) plus a stretched
thumbnail. Classification and grouping happen later in inventory.py.

All brightness values are normalised so that 0 = black level and
1 = sensor clipping.
"""
from __future__ import annotations

import dataclasses

import datetime as dt
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import ndimage

from astrocore import frames as _core

RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".pef"}
JPEG_EXTS = {".jpg", ".jpeg"}

ANALYSIS_WIDTH = 640   # width of the downsampled analysis image (px)
THUMB_WIDTH = 240      # width of contact-sheet thumbnails (px)
SHARP_CROP = 512       # half-res crop used for the sharpness score (px)


@dataclass
class Frame:
    path: str
    jpeg_pair: str = ""
    camera: str = ""
    focal_mm: float = float("nan")  # lens focal length from EXIF (none on a telescope)
    timestamp: str = ""             # camera clock, ISO 8601
    exposure_s: float = float("nan")
    iso: int = 0
    width: int = 0
    height: int = 0
    black: float = 0.0              # raw ADU
    clip: float = 0.0               # raw ADU used as saturation level
    mean: float = 0.0
    median: float = 0.0
    noise: float = 0.0
    p99_9: float = 0.0
    peak: float = 0.0
    sat_frac: float = 0.0
    lit_frac: float = 0.0           # fraction of frame above half the median
    p1_over_median: float = 0.0
    hole_frac: float = 0.0          # enclosed dark hole / filled bright region
    hole_r_px: float = 0.0          # equivalent radius of that hole, full-res px
    ring_edge: float = float("nan") # outer / inner edge steepness of that ring: about 1 for the
                                    # ring of fire (Sun's limb outside), well below for the corona
    blob_cx: float = float("nan")   # centre of bright region, full-res px
    blob_cy: float = float("nan")
    sharpness: float = 0.0
    peak_snr: float = 0.0           # peak signal / pixel noise (structure test)
    lit_area: float = 0.0           # fraction of frame above half the signal range
    edge_max: float = 0.0           # steepest edge, in signal-range per analysis px
    sun_r_px: float = float("nan")  # the Sun's radius, full-res px (disks.limb_circle; lit frames): the
    sun_span_deg: float = float("nan")  # frame's image scale; the limb's arc found, degrees; the limb
    sun_limb_rms: float = float("nan")  # points' scatter about the circle, as a fraction of the radius
    auto_class: str = ""
    cls: str = ""                   # final class (auto unless overridden)
    t_rel_s: float = float("nan")   # seconds from first light frame
    group: str = ""
    run: str = ""                   # exposure run ID (totality/contact)
    sharp_rank: float = float("nan")
    notes: str = ""

    def add_note(self, text: str) -> None:
        self.notes = f"{self.notes}; {text}" if self.notes else text

    @property
    def time(self) -> dt.datetime | None:
        try:
            return dt.datetime.fromisoformat(self.timestamp) if self.timestamp else None
        except ValueError:
            return None


# --------------------------------------------------------------------------- EXIF

# --------------------------------------------------------------------------- reading (astrocore's)
# eclipseproc reads frames with astrocore's readers (any registered format: camera raws, CR3 and
# X-Trans included); these names stay here, as the tests swap them for stand-ins.

_EXIF_ORDER = ("exposure_s", "iso", "timestamp", "camera", "focal_mm", "gps")


def read_exif(path: Path) -> dict:
    """Exposure, ISO, timestamp, camera model, lens focal length (0 or missing: no lens, as with a
    telescope on a T-ring) and the camera's GPS position, from astrocore's EXIF reader."""
    raw = _core.read_exif(Path(path), gps=True)
    f = raw.pop("focal_mm", None)
    if f and f > 0:
        raw["focal_mm"] = round(f, 1)
    return {k: raw[k] for k in _EXIF_ORDER if k in raw} | {k: v for k, v in raw.items() if k not in _EXIF_ORDER}


gps_from_tags = _core.gps_from_tags


def load_superpixel(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """Read the Bayer mosaic and return a half-resolution luminance image.

    Each 2x2 Bayer cell is summed (R+G+B+G), black-subtracted and scaled so
    that 1.0 means clipped (astrocore's clip level: libraw's white level, or the frame's maximum
    when many pixels pile up there, as on Canon sensors). Returns (image, saturation_mask, info).
    """
    img, meta = _core.read_mosaic(Path(path))
    h, w = img.shape
    black = float(np.mean(meta["black"])) if len(meta["black"]) else 0.0
    clip = float(meta["clip"]) if "clip" in meta else _core._clip_level(img, black, float(meta["white"]))
    sat_thr = black + 0.98 * (clip - black)
    H, W = h - h % 2, w - w % 2
    quads = (img[0:H:2, 0:W:2], img[0:H:2, 1:W:2], img[1:H:2, 0:W:2], img[1:H:2, 1:W:2])
    s = np.zeros((H // 2, W // 2), np.float32)
    sat = np.zeros((H // 2, W // 2), bool)
    for q in quads:
        s += q
        sat |= q >= sat_thr
    s = (s - 4.0 * black) / (4.0 * max(clip - black, 1.0))
    return s, sat, {"width": w, "height": h, "black": black, "clip": clip}


def read_mosaic(path: Path) -> tuple[np.ndarray, dict]:
    """Full-resolution Bayer mosaic in raw ADU (float32), plus layout info (astrocore's):
    black (per-channel list), white, clip, cfa (2x2 colour indices of the top-left cell,
    0=R 1=G 2=B 3=G2), shape."""
    return _core.read_mosaic(Path(path))


def block_mean(x: np.ndarray, f: int) -> np.ndarray:
    if f <= 1:
        return x
    H, W = (x.shape[0] // f) * f, (x.shape[1] // f) * f
    return x[:H, :W].reshape(H // f, f, W // f, f).mean(axis=(1, 3))


# --------------------------------------------------------------------------- analysis

def analyze(sp: np.ndarray, sat: np.ndarray | None = None) -> tuple[dict, np.ndarray]:
    """Measure a half-res normalised image. Returns (metrics, small image)."""
    f = max(1, int(round(sp.shape[1] / ANALYSIS_WIDTH)))
    small = block_mean(sp, f)
    scale = 2.0 * f                      # small px -> full-res raw px
    # Pixel-to-pixel noise from neighbour differences, so smooth gradients
    # (the corona, vignetting) don't inflate it.
    d = (small[:, 1:] - small[:, :-1]).ravel()
    noise = 1.4826 * float(np.median(np.abs(d - np.median(d)))) / math.sqrt(2)
    # Statistics and structure from a 3x3 median, so hot pixels can't fake signal.
    small_f = ndimage.median_filter(small, size=3)
    flat = small_f.ravel()
    med = float(np.median(flat))
    p1, p999 = (float(v) for v in np.percentile(flat, [1, 99.9]))
    m = {
        "mean": float(flat.mean()), "median": med, "noise": noise,
        "p99_9": p999, "peak": float(flat.max()),
        "sat_frac": float(sat.mean()) if sat is not None else 0.0,
        "p1_over_median": p1 / med if med > 1e-4 else 0.0,
        "lit_frac": float(np.mean(small_f > 0.5 * med)) if med > 1e-4 else 0.0,
        "hole_frac": 0.0, "hole_r_px": 0.0, "ring_edge": float("nan"),
        "blob_cx": float("nan"), "blob_cy": float("nan"), "sharpness": 0.0,
        "peak_snr": 0.0, "lit_area": 0.0, "edge_max": 0.0,
    }

    span = p999 - med
    pk = float(flat.max())
    m["peak_snr"] = (pk - med) / noise if noise > 0 else 0.0
    if pk - med > 0:
        # Area of the lit region and how sharp its edge is. A solar limb drops
        # within a pixel or two; vignetting in a flat fades over tens of pixels.
        rng = pk - med
        m["lit_area"] = float(np.mean(small_f > med + 0.5 * rng))
        sm = ndimage.gaussian_filter((small_f - med) / rng, 1.0)
        m["edge_max"] = float(np.hypot(ndimage.sobel(sm, 1), ndimage.sobel(sm, 0)).max() / 8.0)
    if span > max(10 * noise, 1e-3):
        # Look for a bright region that encloses a dark hole (the Moon inside
        # the corona). Several thresholds, because exposure varies wildly.
        for frac in (0.03, 0.08, 0.2, 0.45):
            mask = small_f > med + frac * span
            lab, n = ndimage.label(mask)
            if n == 0:
                continue
            sizes = ndimage.sum(mask, lab, index=np.arange(1, n + 1))
            comp = lab == (int(np.argmax(sizes)) + 1)
            filled = ndimage.binary_fill_holes(comp)
            if frac == 0.2:
                cy, cx = ndimage.center_of_mass(filled)
                m["blob_cx"], m["blob_cy"] = (cx + 0.5) * scale, (cy + 0.5) * scale
            holes = filled & ~comp
            if not holes.any():
                continue
            hl, hn = ndimage.label(holes)
            hsz = ndimage.sum(holes, hl, index=np.arange(1, hn + 1))
            biggest = float(hsz.max())
            hole_frac = biggest / float(filled.sum())
            if hole_frac > m["hole_frac"]:
                m["hole_frac"] = hole_frac
                m["hole_r_px"] = math.sqrt(biggest / math.pi) * scale
                m["ring_edge"] = _ring_edge(small_f, filled, hl == (int(np.argmax(hsz)) + 1), med, span)

        # Centre the sharpness crop on the strongest edge (limb, prominence).
        dn = np.clip((small_f - med) / span, 0, 1)
        g = ndimage.gaussian_filter(np.hypot(ndimage.sobel(dn, 1), ndimage.sobel(dn, 0)), 3)
        ey, ex = np.unravel_index(int(np.argmax(g)), g.shape)
        m["sharpness"] = sharpness(sp, int((ex + 0.5) * f), int((ey + 0.5) * f))
    return m, small


def _ring_edge(img: np.ndarray, filled: np.ndarray, hole: np.ndarray, med: float, span: float) -> float:
    """How steep the outside edge of a bright ring is, relative to its inside edge.

    Ring of fire (annular eclipse): the outside is the Sun's limb and the inside
    the Moon's, both hard edges: about 1. Corona around the Moon (totality): hard
    inside, gently fading outside: well below 1. Edges are measured as the
    brightness drop across them (between pixels just inside and just outside),
    so a blurred frame is judged like a sharp one.
    """
    d = np.clip((img - med) / max(span, 1e-9), 0, None)
    st = ndimage.generate_binary_structure(2, 1)
    h, w = img.shape
    edge_band = np.zeros_like(filled)
    edge_band[2:-2, 2:-2] = True                             # the frame's own edge is no limb

    def drop(region, outside):
        ins = region & ~ndimage.binary_erosion(region, st, 3) & edge_band
        out = outside & ndimage.binary_dilation(region, st, 3) & ~ndimage.binary_dilation(region, st, 1) \
            & edge_band
        if ins.sum() < 8 or out.sum() < 8:
            return float("nan")
        a = float(np.median(d[ins]))
        return (a - float(np.median(d[out]))) / max(a, 1e-9)

    ring = filled & ~hole
    outer = drop(filled, ~filled)                           # ring -> sky
    inner = drop(ring & ndimage.binary_dilation(hole, st, 4), hole)   # ring -> Moon
    if not (inner > 0) or math.isnan(outer):
        return float("nan")
    return round(outer / inner, 3)


def sharpness(sp: np.ndarray, cx: int, cy: int) -> float:
    """Edge strength around (cx, cy) in half-res pixels.

    Mean of the strongest 0.5% gradients in a crop, after normalising the
    crop's brightness range. Only comparable between frames of the same
    class and exposure.
    """
    h, w = sp.shape
    r = SHARP_CROP // 2
    x0, y0 = max(0, min(w - SHARP_CROP, cx - r)), max(0, min(h - SHARP_CROP, cy - r))
    crop = sp[y0:y0 + SHARP_CROP, x0:x0 + SHARP_CROP].astype(np.float32)
    lo, hi = np.percentile(crop, [1, 99.5])
    if hi - lo <= 1e-6:
        return 0.0
    d = np.clip((crop - lo) / (hi - lo), 0, 1)
    g = np.hypot(ndimage.sobel(d, 1), ndimage.sobel(d, 0)).ravel()
    k = max(10, g.size // 200)
    return float(np.mean(np.partition(g, -k)[-k:]))


def make_thumb(small: np.ndarray, median: float, noise: float, p999: float) -> np.ndarray:
    """Asinh-stretched 8-bit thumbnail; faint structure stays visible."""
    from PIL import Image

    scale = max(p999 - median, 5 * noise, 1e-6)
    x = np.clip((small - median) / scale, 0, None)
    k = 12.0
    y = np.clip(np.arcsinh(k * x) / np.arcsinh(k), 0, 1)
    im = Image.fromarray((y * 255).astype(np.uint8))
    th = max(1, round(im.height * THUMB_WIDTH / im.width))
    return np.asarray(im.resize((THUMB_WIDTH, th), Image.LANCZOS))


# --------------------------------------------------------------------------- worker

SUN_FIT_MIN_SNR = 8.0       # a frame with signal (not a dark) ...
SUN_FIT_MAX_LIT = 0.5       # ... and dark sky around it (lit_area: not a flat or a daylight scene)


def _fit_sun(fr: Frame, lum: np.ndarray) -> None:
    """The Sun's limb in a lit frame, while it's loaded: its radius gives the frame's image scale,
    and so its focal length (gearcheck.solar_frame_focal). fit_discs finds the disc, limb_circle
    its limb precisely. A failed fit just leaves it empty."""
    if not (fr.peak_snr >= SUN_FIT_MIN_SNR and fr.lit_area < SUN_FIT_MAX_LIT):
        return
    from astrocore import disks
    try:
        f = disks.fit_discs(lum, smooth=3.0)
        if not (f.get("ok") and f.get("sun")):
            return
        s = f["sun"]
        c = disks.limb_circle(lum, s["cx"], s["cy"], s["r"])
    except Exception:  # noqa: BLE001 - only a measurement
        return
    if c and c["r"] > 0:
        fr.sun_r_px = round(2 * c["r"], 2)
        fr.sun_span_deg = c["span_deg"]
        fr.sun_limb_rms = round(c["rms"] / c["r"], 5)


def process_file(path_str: str, jpeg_pair: str = "") -> tuple[dict, np.ndarray | None]:
    """Top-level worker (must be picklable for multiprocessing)."""
    fr = Frame(path=path_str, jpeg_pair=jpeg_pair)
    thumb = None
    try:
        known = {f.name for f in dataclasses.fields(Frame)}
        for k, v in read_exif(Path(path_str)).items():
            if k in known:                  # (the GPS position goes to the session's site, not here)
                setattr(fr, k, v)
    except Exception as e:  # noqa: BLE001 - keep going, record why
        fr.add_note(f"EXIF read failed: {e}")
    try:
        sp, sat, info = load_superpixel(Path(path_str))
        for k, v in info.items():
            setattr(fr, k, v)
        metrics, small = analyze(sp, sat)
        for k, v in metrics.items():
            setattr(fr, k, v)
        thumb = make_thumb(small, fr.median, fr.noise, fr.p99_9)
        _fit_sun(fr, sp)
    except Exception as e:  # noqa: BLE001
        fr.auto_class = fr.cls = "error"
        fr.add_note(f"raw read failed: {e}")
    return fr.__dict__.copy(), thumb


# --------------------------------------------------------------------------- tests

TEST_READERS_ENV = "ECLIPSEPROC_TEST_READERS"


def _install_test_readers() -> None:
    """Tests only. The tests swap the raw readers above for stand-ins that draw synthetic frames.
    A worker process that starts fresh (always on Windows) doesn't see a swap made in the test's
    own process, so the test also pickles the stand-ins, and the module state they read, to the
    file named by ECLIPSEPROC_TEST_READERS; every worker installs them as it starts
    (workers.pool's initializer). Nothing happens when the variable isn't set."""
    import os
    path = os.environ.get(TEST_READERS_ENV)
    if not path:
        return
    import importlib
    import pickle
    import sys
    with open(path, "rb") as fh:
        data = pickle.load(fh)
    readers = data["readers"]
    # a test script's own functions keep the globals of the run that defined them, which in a
    # fresh worker is not the __main__ module object's dict: set the state in both
    spaces = [getattr(getattr(f, "__func__", f), "__globals__", None) for f in readers.values()]
    for mod, attr, value in data["state"]:
        m = sys.modules.get(mod) or importlib.import_module(mod)
        setattr(m, attr, value)
        for g in spaces:
            if g is not None and g.get("__name__") == m.__name__:
                g[attr] = value
    globals().update(readers)

