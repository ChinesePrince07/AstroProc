"""Colour from a mono camera: captures through colour filters combined into one colour picture
(lunarproc's; deepskyproc's narrowband and LRGB work can take the same).

A mono camera behind a filter wheel takes the Moon (or anything) once per filter, a few minutes
apart: red, green and blue, often a luminance (clear, UV/IR-cut) or an infrared-pass capture too.
Each is stacked on its own; here they become one picture.

  channel_of   the colour channel a filter's name stands for: "R", "G", "B", "L" (luminance, clear,
               UV/IR-cut) or "IR" (IR-pass, 685 nm and up), else None
  colour_sets  which captures make one set: mono captures in the same folder with the same camera and
               frame size, each through a colour filter, taken one after another (each starting within
               max_gap_s of the one before); a set needs R, G and B, L or IR is optional (IR serves as
               the luminance when there is no L: "IR-RGB")
  set_id       <folder>/colour_HHMM-HHMM
  register     each channel's stack turned and shifted onto the reference's (the luminance, else
               green): rotation and shift, found on the detail as the mosaics' panels are
               (astrocore.mosaic.find_pairs), so field rotation between filters on an alt-az mount
               is taken out; then what is left (each stack's own small warp from its alignment points,
               half a pixel to a pixel on synthetic sets) by a smoothed optical flow (local_flow),
               to under a tenth of a pixel, so crater rims don't come out coloured
  combine      the channels as one BGR picture: colour balanced on the target (each channel's median
               on it made equal: grey stays grey), and with a luminance the colour carried on it
               (each pixel's colour ratios from RGB, its brightness from L)

Needs numpy and OpenCV.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import cv2
import numpy as np

from .imgutil import to_lum

CHROMA_BLUR_PX = 1.5            # an LRGB set's colour (RGB) smoothed by this before the luminance carries it
COLOUR_GAP_S = 900.0
_WORDS = {"r": "R", "red": "R", "rot": "R", "rouge": "R", "rojo": "R",
          "g": "G", "green": "G", "grun": "G", "gruen": "G", "vert": "G", "verde": "G",
          "b": "B", "blue": "B", "blau": "B", "bleu": "B", "azul": "B",
          "l": "L", "lum": "L", "luma": "L", "luminance": "L", "clear": "L", "cl": "L", "c": "L",
          "ir": "IR", "irpass": "IR", "nir": "IR", "infrared": "IR", "irlp": "IR"}
_LUM = ("uvircut", "uvirblock", "uvir", "ircut", "uvcut", "lrgbl")
_BRANDS = ("zwoastro", "zwo", "baader", "astronomik", "optolong", "antlia", "chroma", "svbony", "playerone", "qhy",
           "astrodon", "altair", "celestron")


def channel_of(text) -> str | None:
    """The channel a filter's name stands for ("R", "G", "B", "L", "IR") or None: "Red", "R",
    "Blue 2", "Lum", "Clear", "UV/IR cut", "IR685", "IR-pass 742 nm", "ZWO R" ... (a maker's
    name in front, a number after and the case don't matter)."""
    if not text:
        return None
    n = re.sub(r"[^a-z0-9]", "", str(text).lower().replace("\u00fc", "u"))
    for b in _BRANDS:
        if n.startswith(b) and len(n) > len(b):
            n = n[len(b):]
            break
    if n.startswith(_LUM):
        return "L"
    if re.fullmatch(r"(n?ir|irpass|ir?lp)?\d{3,4}(nm)?(lp|pass|longpass)?", n) and not n[:1].isdigit():
        return "IR"                              # IR685, IR742nm, NIR850, IRpass807
    if re.fullmatch(r"\d{3,4}(nm)?(lp|pass|longpass|ir|irpass)", n):
        return "IR"                              # 685nm IR, 742 longpass
    base = re.sub(r"\d+(nm)?$", "", n)            # "red2", "b1"
    return _WORDS.get(base)


def _utc(c):
    from .captures import utc_of
    return utc_of(c)


def colour_sets(captures: list[dict], max_gap_s: float = COLOUR_GAP_S,
                same=("camera", "width", "height", "gear_setup")) -> list[dict]:
    """The colour sets among the catalogue's captures (see the module notes). A capture in a mosaic,
    with process = no, an error, a colour camera's (a Bayer pattern) or no start time is in none.
    Returns [{"channels": {"R": rec, "G": rec, "B": rec, "L"/"IR": rec}, "members": [recs oldest
    first]}]. A channel taken twice in one run starts a new set once the first has R, G and B."""
    cands = [c for c in captures if not c.get("error") and c.get("process", "yes") != "no" and not c.get("mosaic")
             and not c.get("bayer") and channel_of(c.get("filter")) and _utc(c) is not None]
    cands.sort(key=lambda c: (str(Path(c["id"]).parent), *(str(c.get(k)) for k in same), _utc(c)))
    runs, cur = [], []
    for c in cands:
        if cur:
            p = cur[-1]
            gap = (_utc(c) - _utc(p)).total_seconds()
            if (Path(c["id"]).parent != Path(p["id"]).parent or any(c.get(k) != p.get(k) for k in same)
                    or gap > max_gap_s):
                runs.append(cur)
                cur = []
        cur.append(c)
    if cur:
        runs.append(cur)
    out = []
    for run in runs:
        chans: dict = {}
        members: list = []
        for c in run:
            ch = channel_of(c.get("filter"))
            if ch in chans:
                if {"R", "G", "B"} <= set(chans):
                    out.append({"channels": chans, "members": members})
                    chans, members = {}, []
                else:
                    members = [m for m in members if m is not chans[ch]]   # the later one of a repeat is kept
            chans[ch] = c
            members.append(c)
        if {"R", "G", "B"} <= set(chans):
            out.append({"channels": chans, "members": members})
    return out


def set_id(members: list[dict]) -> str:
    """A colour set's id: its folder and the first and last captures' start times."""
    a, b = _utc(members[0]), _utc(members[-1])
    folder = str(Path(members[0]["id"]).parent).replace("\\", "/")
    name = f"colour_{a:%H%M}-{b:%H%M}"
    return f"{folder}/{name}" if folder not in ("", ".") else name


def reference_channel(chans) -> str:
    """The channel the others are registered onto: the luminance, else IR, else green."""
    for c in ("L", "IR", "G", "R", "B"):
        if c in chans:
            return c
    return next(iter(chans))


FLOW_SIGMA_PX = 8.0             # the optical flow smoothed over this many px: only a slow warp is taken out
FLOW_ITERATIONS = 2


def local_flow(ref, img, mask=None, sigma_px: float = FLOW_SIGMA_PX, iterations: int = FLOW_ITERATIONS):
    """`img` warped onto `ref` by their optical flow (OpenCV's DIS on both scaled to 0..255),
    smoothed over sigma_px and weighted to `mask` (where there is detail to follow), repeated.
    Returns (warped, {"residual_px_before", "residual_px_after"}: the flow's median length on the mask)."""
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    a = np.asarray(img, np.float32)
    r8 = (_norm(ref) * 255).astype(np.uint8)
    h, w = a.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    m = np.ones((h, w), bool) if mask is None else np.asarray(mask, bool)
    wgt = m.astype(np.float32) + 1e-3
    den = cv2.GaussianBlur(wgt, (0, 0), sigma_px)
    rep = {}
    for k in range(int(iterations) + 1):
        f = dis.calc(r8, (_norm(a) * 255).astype(np.uint8), None)
        res = float(np.median(np.hypot(f[..., 0][m], f[..., 1][m]))) if m.any() else 0.0
        rep["residual_px_before" if k == 0 else "residual_px_after"] = round(res, 3)
        if k == iterations:
            break
        fx = cv2.GaussianBlur(f[..., 0] * wgt, (0, 0), sigma_px) / den
        fy = cv2.GaussianBlur(f[..., 1] * wgt, (0, 0), sigma_px) / den
        a = cv2.remap(a, xx + fx, yy + fy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return a, rep


def register(images: dict, ref: str | None = None, rotate: bool = True, local: bool = True,
             log=None) -> tuple[dict, dict]:
    """Every channel's image (mono, float) turned and shifted onto the reference's frame (same size:
    the reference's), then (local) its remaining warp taken out (local_flow, on the target: above a
    fifth of the reference's range). Returns ({channel: image}, {channel: {"theta_deg", "dx", "dy",
    "ncc", "residual_px_before", "residual_px_after"} or {"failed": reason}}); a channel that can't be
    registered is left out."""
    from .. import mosaic as M
    ref = ref or reference_channel(images)
    R = np.asarray(images[ref], np.float32)
    h, w = R.shape[:2]
    out = {ref: R}
    rep = {ref: {"reference": True}}
    for ch, img in images.items():
        if ch == ref:
            continue
        a = np.asarray(img, np.float32)
        if a.shape[:2] != (h, w):
            a = _fit_size(a, (h, w))
        pairs = M.find_pairs([_norm(R), _norm(a)], rotate=rotate, min_overlap=0.3)
        if not pairs:
            rep[ch] = {"failed": "no match against the reference channel"}
            if log:
                log(f"colour: the {ch} channel could not be registered on {ref}: left out")
            continue
        p = pairs[0]
        c, s = math.cos(p["theta"]), math.sin(p["theta"])
        Mx = np.array([[c, -s, p["tx"]], [s, c, p["ty"]]], np.float64)
        out[ch] = cv2.warpAffine(a, Mx, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        rep[ch] = {"theta_deg": round(math.degrees(p["theta"]), 3), "dx": round(p["tx"], 2), "dy": round(p["ty"], 2),
                   "ncc": p["ncc"]}
        if local:
            out[ch], fr = local_flow(R, out[ch], _norm(R) > 0.2)
            rep[ch].update(fr)
    return out, rep


def _norm(a):
    lo, hi = np.percentile(a, (1.0, 99.9))
    return np.clip((a - lo) / max(hi - lo, 1e-9), 0, 1).astype(np.float32)


def _fit_size(a, shape):
    h, w = shape
    out = np.zeros((h, w), np.float32)
    hh, ww = min(h, a.shape[0]), min(w, a.shape[1])
    out[:hh, :ww] = a[:hh, :ww]
    return out


def balance(rgb: dict, mask=None, sky: dict | None = None) -> tuple[dict, dict]:
    """Each colour channel scaled so its median on the target (mask) above the sky is the same as
    green's: the target's average colour neutral. Returns (scaled channels, {channel: gain})."""
    gains, out = {}, {}
    sky = sky or {}
    meds = {}
    for c in ("R", "G", "B"):
        a = rgb[c] - sky.get(c, 0.0)
        v = a[mask] if mask is not None and mask.any() else a.ravel()
        meds[c] = max(float(np.median(v)), 1e-9)
    for c in ("R", "G", "B"):
        gains[c] = meds["G"] / meds[c]
        out[c] = ((rgb[c] - sky.get(c, 0.0)) * gains[c]).astype(np.float32)
    return out, {c: round(g, 4) for c, g in gains.items()}


def combine(images: dict, mask=None, lum_weight: float = 1.0, log=None) -> tuple[np.ndarray, dict]:
    """Registered channel images (see register) as one BGR picture, sky at zero. RGB balanced on the
    target (balance). With L (or IR) the picture's brightness is the luminance's and its colour the
    RGB's: each pixel's colour ratios (RGB over its own luminance, from RGB smoothed by CHROMA_BLUR_PX),
    times L (lum_weight 0..1 mixes RGB's own luminance back in). Returns (BGR float32, report)."""
    sky = {c: float(np.percentile(a, 1.0)) for c, a in images.items()}
    rgb, gains = balance({c: images[c] for c in ("R", "G", "B")}, mask, sky)
    bgr = np.dstack([rgb["B"], rgb["G"], rgb["R"]]).astype(np.float32)
    rep = {"channels": sorted(images), "gains": gains, "sky": {c: round(v, 6) for c, v in sky.items()}}
    lum_ch = "L" if "L" in images else ("IR" if "IR" in images else None)
    if lum_ch:
        from .colour import chroma_ratios
        L = np.asarray(images[lum_ch], np.float32) - sky[lum_ch]
        own = to_lum(bgr)
        v = own[mask] if mask is not None and mask.any() else own.ravel()
        lv = L[mask] if mask is not None and mask.any() else L.ravel()
        L = L * (max(float(np.median(v)), 1e-9) / max(float(np.median(lv)), 1e-9))   # L on RGB's level
        Lmix = np.clip(lum_weight * L + (1 - lum_weight) * own, 0, None)
        # the colour from RGB a little smoothed (colour detail is coarse, and a crater's rim that the
        # channels place a fraction of a pixel apart would otherwise show coloured), the detail from L
        _l, ratios = chroma_ratios(cv2.GaussianBlur(bgr, (0, 0), CHROMA_BLUR_PX))
        bgr = ratios * Lmix[..., None]
        rep.update(luminance=lum_ch, lum_weight=lum_weight, chroma_blur_px=CHROMA_BLUR_PX)
        if log:
            log(f"colour: {lum_ch}RGB, brightness from {lum_ch}, colour from RGB")
    elif log:
        log("colour: RGB")
    return np.clip(bgr, 0, None).astype(np.float32), rep
