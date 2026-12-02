"""Stage 5: timelapse videos of the whole eclipse, with the Sun held still.

Two versions (`timelapse.versions`):

  stepping  real photographs only. Partial phases play burst by burst (each
            burst split into short stacks, so the Moon's creep shows), the
            gaps between bursts are cut out.
  smooth    an even clock. Where no photograph exists (between bursts), the
            frame is rendered: the Moon's disc moved along its computed path
            over a clean Sun built from the photographs. Rendered frames are
            marked on screen and counted in the report.

Totality is real frames in both: each is aligned on the Sun with the HDR
stage's alignment, put in the HDR's brightness units, and where it is
saturated or too faint the HDR result fills in. One tone curve (the natural
look's) is used for every frame, so changing exposures don't flicker.

Geometry and timing come from the composite stage: corrected camera clock,
the camera's angle on the sky (and its drift), the Sun's radius, the site.
The output is turned zenith-up for mid-eclipse and held there
(`orientation`: "zenith-fixed"), so sunspots don't rotate through the video.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from astrocore import sunmoon as ephem
from . import imaging as im
from . import render as rd
from .composite import COLOURS, _as_utc, _cam_time, _stack_phase, display_matrix
from astrocore.events import Reporter
from .sessions import resolve_calibration, resolve_composite, resolve_hdr
from .workers import pool as worker_pool


# --------------------------------------------------------------------------- geometry helpers

def _smooth01(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class View:
    """Maps sky / image directions into the video, and times to labels."""

    def __init__(self, cam, mode: str, q_fix: float, site, offset, tz_h, contacts, r_out: float, centre):
        self.cam, self.mode, self.q_fix, self.site = cam, mode, q_fix, site
        self.offset, self.tz_h, self.contacts = offset, tz_h, contacts
        self.r_out, self.c = r_out, np.array(centre, np.float64)

    def D(self, t_utc) -> np.ndarray:
        """Image vector (x right, y down) -> video vector (x right, y down)."""
        if self.mode == "camera" or self.cam is None:
            return np.eye(2)
        if self.mode == "zenith-fixed":
            return display_matrix(self.cam, t_utc, "zenith", self.q_fix)
        if self.mode == "north":
            return display_matrix(self.cam, t_utc, "north", 0.0)
        q = self.q_fix
        if self.mode == "zenith" and self.site:
            q = ephem.circumstances(t_utc, self.site["lat"], self.site["lon"], self.site["h"])["parallactic_deg"]
        return display_matrix(self.cam, t_utc, "zenith", q)

    def moon_offset(self, t_utc) -> tuple[np.ndarray, float, dict]:
        """Ephemeris Moon centre relative to the Sun's (video px) and its radius."""
        c = ephem.circumstances(t_utc, self.site["lat"], self.site["lon"], self.site["h"])
        sep = c["sep_deg"] / c["sd_sun_deg"] * self.r_out
        pa = math.radians(c["pa_deg"])
        sky_down = np.array([-math.sin(pa), -math.cos(pa)]) * sep          # north-up display, y down
        img = np.linalg.inv(display_matrix(self.cam, t_utc, "north", 0.0)) @ sky_down
        return self.D(t_utc) @ img, self.r_out * c["sd_moon_deg"] / c["sd_sun_deg"], c

    def local(self, t_utc) -> dt.datetime:
        return t_utc + dt.timedelta(hours=self.tz_h)


obscuration = ephem.obscuration


# --------------------------------------------------------------------------- totality workers

_TOT: dict = {}


def _tot_init(state):
    _TOT.clear()
    _TOT.update(state)


def _render_real(args) -> dict:
    """One totality or contact frame: aligned, filled from the HDR, tone mapped, JPEG bytes."""
    from .hdr import load_calibrated
    st = _TOT
    item = args
    W, H = st["size"]
    try:
        img, (sat, outside), meta, lv = load_calibrated(item["path"], item["iso"], item["exp"], st["cal"],
                                                         split=True, level=True)
    except Exception as e:  # noqa: BLE001 - unreadable frame: skipped
        return {"key": item["key"], "ok": False, "note": f"read error {e}"}
    rgb = im.superpixel_rgb(img, meta["cfa"]).astype(np.float32)
    lvg = im.level_to_rgb_grid(lv, False)[:rgb.shape[0], :rgb.shape[1]]
    badg = im.mask_to_rgb_grid(outside, False)[:rgb.shape[0], :rgb.shape[1]]
    t_eff = item["exp"] * item["iso"] / 100.0
    rad = rgb / t_eff * np.asarray(st["wb"], np.float32)
    a = np.asarray(item["video_to_frame"], np.float32)                     # video px -> frame superpixel
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    fr = cv2.warpAffine(rad, a, (W, H), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    lw = cv2.warpAffine(lvg.astype(np.float32), a, (W, H), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
    cov = cv2.warpAffine((~badg).astype(np.float32), a, (W, H), flags=flags,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0.999
    hdr, hv, rr = st["hdr"], st["hdr_valid"], st["r"]
    yy, xx = np.indices((H, W), dtype=np.float32)
    mx, my, mr = item["moon_video"]
    in_moon = np.hypot(xx - mx, yy - my) < mr + 1.0
    # put the frame in the HDR's units: median ratio where both are good
    sel = cov & hv & (lw > 0.05) & (lw < 0.45) & ~in_moon & (rr > 1.03 * st["r_moon"]) & (rr < 2.5 * st["r_moon"])
    lf = im.luminance(fr)
    lh = im.luminance(hdr)
    k = None
    if sel.sum() > 300:
        q = lh[sel] / np.maximum(lf[sel], 1e-12)
        k = float(np.median(q))
    if k is None or not np.isfinite(k) or k <= 0:
        k = item.get("k_guess")
    if k is None:
        return {"key": item["key"], "ok": False, "note": "no overlap with the HDR to set its brightness"}
    fr *= k
    # trusted where neither faint nor near saturation; elsewhere the HDR fills in
    w = _smooth01((lw - 0.01) / 0.04)
    clipped = np.zeros((H, W), bool)
    if item["kind"] == "totality":
        w = w * (1 - _smooth01((lw - 0.45) / 0.3))
    else:                                                    # contact frames: the photosphere is not in
        clipped = (lw >= 0.9) & cov                          # the HDR, so saturated pixels stay (white),
        fr[clipped] = np.maximum(fr[clipped], 50.0 * st["hdr_max"])     # glare over the Moon's edge included
        w = np.where(clipped, 1.0, w)
    w = np.where(cov, w, 0.0)
    w = np.where(hv, w, cov.astype(np.float32))
    out = w[..., None] * fr + (1 - w[..., None]) * hdr
    out[in_moon & ~clipped] = 0.0
    y = rd.apply_natural(out, st["params"], rr)
    y *= np.maximum(st["alpha"], clipped)[..., None]
    keep = y[clipped].copy()
    y = _soft_moon(y, (mx, my, mr))
    y[clipped] = keep
    ok, buf = cv2.imencode(".jpg", (np.clip(y, 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8),
                           [cv2.IMWRITE_JPEG_QUALITY, 96])
    return {"key": item["key"], "ok": True, "jpg": buf.tobytes(), "k": k,
            "trusted_frac": float((w[hv & ~in_moon] > 0.5).mean()) if (hv & ~in_moon).any() else 0.0}


def _warp_tile(img: np.ndarray, D: np.ndarray, sc: float, src_c, dst_c, size: int) -> np.ndarray:
    """Rotate/mirror by D and scale by sc about src_c, landing on dst_c; area-averaged when shrinking."""
    if sc < 0.9:
        small = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
        c = (np.array(src_c, np.float64) + 0.5) * sc - 0.5
        a = np.hstack([D, (np.array(dst_c) - D @ c)[:, None]])
        return cv2.warpAffine(small, a.astype(np.float32), (size, size), flags=cv2.INTER_LINEAR)
    a = np.hstack([D * sc, (np.array(dst_c) - (D * sc) @ np.array(src_c, np.float64))[:, None]])
    return cv2.warpAffine(img, a.astype(np.float32), (size, size), flags=cv2.INTER_LINEAR)


def _soft_moon(y: np.ndarray, moon) -> np.ndarray:
    """Anti-aliased black Moon disc."""
    mx, my, mr = moon
    h, w = y.shape[:2]
    x0, x1 = max(0, int(mx - mr - 3)), min(w, int(mx + mr + 4))
    y0, y1 = max(0, int(my - mr - 3)), min(h, int(my + mr + 4))
    if x1 <= x0 or y1 <= y0:
        return y
    yy, xx = np.indices((y1 - y0, x1 - x0), dtype=np.float32)
    d = np.hypot(xx + x0 - mx, yy + y0 - my)
    a = np.clip(d - mr + 0.5, 0, 1)
    y[y0:y1, x0:x1] *= a[..., None]
    return y


def _tile_lum(stack: np.ndarray, fit: dict) -> np.ndarray:
    """A partial-phase stack as display brightness (0..1), sky subtracted, not masked."""
    lum = im.luminance(stack)
    s, m = fit["sun"], fit.get("moon")
    h, w = lum.shape
    yy, xx = np.indices((h, w), dtype=np.float32)
    ds = np.hypot(xx - s["cx"], yy - s["cy"])
    sky = float(np.median(lum[ds > 1.05 * s["r"]])) if (ds > 1.05 * s["r"]).any() else 0.0
    core = ds < 0.5 * s["r"]
    if m is not None:
        core &= np.hypot(xx - m["cx"], yy - m["cy"]) > m["r"] + 3
    if core.sum() < 200:
        core = ds < 0.95 * s["r"]
    centre = float(np.percentile(lum[core], 90)) - sky if core.any() else 1.0
    x = np.clip((lum - sky) / max(centre, 1e-12), 0, 1.2) * 0.95
    return (np.clip(x, 0, 1) ** (1 / 2.2)).astype(np.float32)


def _limb_sigma(clean: np.ndarray, cd: float, r_out: float) -> float:
    """Blur of the Sun's limb in the clean image (Gaussian sigma, video px), in linear light."""
    lin = np.clip(clean, 0, None).astype(np.float64) ** 2.2
    S = clean.shape[0]
    yy, xx = np.indices((S, S), dtype=np.float64)
    r = np.hypot(xx - cd, yy - cd)
    edges = np.arange(0.85 * r_out, 1.15 * r_out, 0.25)
    idx = np.digitize(r.ravel(), edges)
    prof = np.array([lin.ravel()[idx == k].mean() if (idx == k).any() else np.nan for k in range(1, len(edges))])
    rc = 0.5 * (edges[1:] + edges[:-1])
    ok = np.isfinite(prof)
    if ok.sum() < 10:
        return 1.0
    g = -np.gradient(prof[ok], rc[ok])
    g = np.clip(g, 0, None)
    if g.sum() <= 0:
        return 1.0
    k = int(np.argmax(g))
    win = np.abs(rc[ok] - rc[ok][k]) < 0.08 * r_out
    gw, rw = g[win], rc[ok][win]
    mu = float(np.sum(gw * rw) / np.sum(gw))
    sig = float(np.sqrt(np.sum(gw * (rw - mu) ** 2) / np.sum(gw)))
    return float(np.clip(sig, 0.3, 6.0))


def _align_shift(ref: np.ndarray, img: np.ndarray, mask: np.ndarray, max_shift: int) -> np.ndarray | None:
    """Shift d (px) that best lines img up with ref: img(x + d) ~ ref(x) on the mask.

    A direct scan of the normalised correlation over whole-pixel shifts, then a
    parabola through the peak for the fraction. On a smooth, noisy disc (little
    texture besides the limb) a gradient search such as ECC wanders by pixels;
    the scan cannot, and its peak is where the limb and any spots line up.
    """
    sel = mask.astype(bool)
    if sel.sum() < 500:
        return None
    m = int(max_shift)
    a = ref[sel].astype(np.float64)
    a -= a.mean()
    na = math.sqrt(float((a * a).sum()))
    if na <= 0:
        return None
    pad = np.pad(img, m, mode="edge")
    h, w = img.shape
    ys, xs = np.nonzero(sel)
    c = np.full((2 * m + 1, 2 * m + 1), -2.0)
    for dy in range(-m, m + 1):
        for dx in range(-m, m + 1):
            b = pad[ys + m + dy, xs + m + dx].astype(np.float64)
            b -= b.mean()
            nb = math.sqrt(float((b * b).sum()))
            if nb > 0:
                c[dy + m, dx + m] = float((a * b).sum()) / (na * nb)
    iy, ix = np.unravel_index(int(np.argmax(c)), c.shape)
    d = np.array([ix - m, iy - m], np.float64)
    if 0 < ix < 2 * m and 0 < iy < 2 * m:                      # sub-pixel: parabola through the peak
        for k, (lo, mid, hi) in enumerate(((c[iy, ix - 1], c[iy, ix], c[iy, ix + 1]),
                                            (c[iy - 1, ix], c[iy, ix], c[iy + 1, ix]))):
            den = lo - 2 * mid + hi
            if den < 0:
                d[k] += 0.5 * (lo - hi) / den
    elif abs(ix - m) == m or abs(iy - m) == m:                 # peak at the edge of the scan: not trusted
        return None
    return d


def _path_model(resid, t_split, r_out: float) -> dict | None:
    """Smooth Moon-path correction (video px) on each side of totality: robust quadratic in time."""
    if len(resid) < 3:
        return None
    out = {"sides": {}, "used": 0, "rejected": 0, "t0": resid[0][0]}
    all_res = []
    for side, sel in (("before", [r for r in resid if r[0] < t_split]), ("after", [r for r in resid if r[0] >= t_split])):
        if len(sel) < 3:
            continue
        h = np.array([(r[0] - out["t0"]).total_seconds() / 3600 for r in sel])
        y = np.array([[r[1], r[2]] for r in sel])
        deg = 2 if len(sel) >= 12 else (1 if len(sel) >= 5 else 0)
        w = np.ones(len(h))
        for _ in range(8):                                   # iteratively reweighted (Huber, then a hard cut)
            coefs = [np.polyfit(h, y[:, k], deg, w=np.sqrt(w)) for k in (0, 1)]
            res = np.hypot(*(y - np.column_stack([np.polyval(c, h) for c in coefs])).T)
            mad = 1.4826 * float(np.median(res)) + 0.3
            w = np.where(res < 1.5 * mad, 1.0, 1.5 * mad / np.maximum(res, 1e-9))
            w = np.where(res > max(4 * mad, 0.03 * r_out), 0.0, w)
        out["sides"][side] = {"coefs": [c.tolist() for c in coefs], "h_range": [float(h.min()), float(h.max())]}
        out["used"] += int((w > 0).sum())
        out["rejected"] += int((w == 0).sum())
        all_res += list(res[w > 0])
    if not out["sides"]:
        return None
    out["rms_px"] = float(np.sqrt(np.mean(np.square(all_res)))) if all_res else 0.0
    out["t_split"] = t_split
    return out


def _path_eval(model: dict, t) -> np.ndarray:
    side = "before" if t < model["t_split"] else "after"
    if side not in model["sides"]:
        side = next(iter(model["sides"]))
    m = model["sides"][side]
    h = (t - model["t0"]).total_seconds() / 3600
    h = min(max(h, m["h_range"][0] - 0.05), m["h_range"][1] + 0.05)     # no wild extrapolation
    return np.array([np.polyval(m["coefs"][0], h), np.polyval(m["coefs"][1], h)])


# --------------------------------------------------------------------------- overlay

def _moon_track(samples, r_ref: float) -> dict | None:
    """One smooth Moon track through totality: (t, x, y, r) fits in the HDR's reference
    grid. Radius: robust median; centre: a straight line in time (the Moon crosses the Sun
    at a steady rate over a few minutes), Huber-weighted, off fits rejected."""
    if not samples:
        return None
    t0 = samples[0][0]
    s = np.array([(x[0] - t0).total_seconds() for x in samples])
    xy = np.array([[x[1], x[2]] for x in samples], np.float64)
    r = np.array([x[3] for x in samples], np.float64)
    med = float(np.median(r))
    mad = 1.4826 * float(np.median(np.abs(r - med)))
    ok = np.abs(r - med) <= max(4 * mad, 0.003 * med)
    r_fit = float(np.median(r[ok])) if ok.any() else (r_ref or med)
    if r_ref and abs(r_fit - r_ref) > 0.05 * r_ref:          # the fits disagree with the HDR's Moon
        r_fit = float(r_ref)
    deg = 1 if ok.sum() >= 3 and np.ptp(s[ok]) > 0 else 0
    w = ok.astype(np.float64)
    cx = cy = None
    for _ in range(6):
        if w.sum() < deg + 1:
            break
        cx = np.polyfit(s, xy[:, 0], deg, w=np.sqrt(w))
        cy = np.polyfit(s, xy[:, 1], deg, w=np.sqrt(w))
        res = np.hypot(xy[:, 0] - np.polyval(cx, s), xy[:, 1] - np.polyval(cy, s))
        sc = 1.4826 * float(np.median(res[ok])) if ok.any() else 0.0
        cut = max(4 * sc, 0.003 * r_fit)
        ok = ok & (res <= cut)
        hub = max(1.5 * sc, 0.5)
        w = ok * np.minimum(1.0, hub / np.maximum(res, 1e-9))
    if cx is None:
        return None
    return {"t0": t0, "cx": cx, "cy": cy, "r": r_fit, "s_lo": float(s.min()), "s_hi": float(s.max()),
            "used": int(ok.sum()), "rejected": int(len(samples) - ok.sum())}


def _moon_track_eval(track: dict, t) -> tuple[float, float, float]:
    s = (t - track["t0"]).total_seconds()
    s = min(max(s, track["s_lo"] - 30.0), track["s_hi"] + 30.0)
    return float(np.polyval(track["cx"], s)), float(np.polyval(track["cy"], s)), float(track["r"])


def _text(img8, text, org, scale, colour=(235, 235, 235), thick=None):
    th = thick or max(1, int(round(scale * 2)))
    cv2.putText(img8, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), th + 3, cv2.LINE_AA)
    cv2.putText(img8, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, th, cv2.LINE_AA)


def _overlay(img8, info: dict, mode: str, H: int):
    if mode == "none":
        return img8
    s = H / 1080.0
    x, y = int(36 * s), int(64 * s)
    _text(img8, info["time"], (x, y), 1.25 * s)
    if mode == "time+phase" and info.get("phase"):
        _text(img8, info["phase"], (x, y + int(52 * s)), 0.9 * s)
    if info.get("rendered"):
        _text(img8, "rendered between photo bursts", (x, H - int(36 * s)), 0.7 * s, colour=(150, 150, 150))
    return img8


def _phase_text(view: View, t_utc, kind: str) -> str:
    cts = view.contacts
    etype = getattr(view, "etype", "total")
    if etype == "total" and kind in ("totality", "contact") and cts.get("C2") and cts.get("C3"):
        for name, label in (("C2", "second contact"), ("C3", "third contact")):
            if abs((t_utc - cts[name]).total_seconds()) <= 6:
                return f"{name}: {label} - diamond ring"
        if cts["C2"] <= t_utc <= cts["C3"]:
            s = (t_utc - cts["C2"]).total_seconds()
            tot = (cts["C3"] - cts["C2"]).total_seconds()
            return f"Totality  {int(s // 60)}:{int(s % 60):02d} of {int(tot // 60)}:{int(tot % 60):02d}"
    if etype == "annular" and cts.get("C2") and cts.get("C3"):
        for name, label in (("C2", "second contact"), ("C3", "third contact")):
            if abs((t_utc - cts[name]).total_seconds()) <= 6:
                return f"{name}: {label} - Baily's beads"
        if cts["C2"] <= t_utc <= cts["C3"]:
            s = (t_utc - cts["C2"]).total_seconds()
            tot = (cts["C3"] - cts["C2"]).total_seconds()
            return f"Ring of fire  {int(s // 60)}:{int(s % 60):02d} of {int(tot // 60)}:{int(tot % 60):02d}"
    if view.site is None:
        return ""
    c = ephem.circumstances(t_utc, view.site["lat"], view.site["lon"], view.site["h"])
    ob = obscuration(c["sep_deg"], c["sd_sun_deg"], c["sd_moon_umbral_deg"])
    for name, label in (("C1", "first contact"), ("C4", "last contact")):
        if cts.get(name) and abs((t_utc - cts[name]).total_seconds()) <= 60:
            return f"{name}: {label}"
    pct = f"{ob * 100:.1f}" if ob > 0.99 else f"{ob * 100:.0f}"
    if etype == "partial" and cts.get("max") and abs((t_utc - cts["max"]).total_seconds()) <= 60:
        return f"Greatest eclipse  {ob * 100:.0f}% covered"
    return f"Partial eclipse  {pct}% covered"


# --------------------------------------------------------------------------- writers

class VideoSink:
    """H.264 MP4 through ffmpeg (imageio-ffmpeg's or one on PATH), else OpenCV MPEG-4; plus a GIF."""

    def __init__(self, path: Path | None, size, fps: int, gif: Path | None, gif_width: int, gif_fps: int,
                 frames_dir: Path | None = None):
        self.size, self.fps, self.n = size, fps, 0
        self.proc = self.cvw = None
        self.codec = None
        if path is not None:
            exe = None
            try:
                import imageio_ffmpeg
                exe = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:  # noqa: BLE001 - not installed: try PATH, then OpenCV
                exe = shutil.which("ffmpeg")
            if exe:
                cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                       "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
                       "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
                try:
                    self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
                    self.codec = "H.264"
                except OSError:
                    self.proc = None
            if self.proc is None:
                self.cvw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
                self.codec = "MPEG-4 (install imageio-ffmpeg for H.264)"
        self.gif, self.gif_frames = gif, []
        self.gif_every = max(1, int(round(fps / max(gif_fps, 1))))
        self.gif_size = (gif_width, int(round(gif_width * size[1] / size[0] / 2)) * 2)
        self.gif_fps = fps / self.gif_every
        self.frames_dir = frames_dir
        if frames_dir:
            frames_dir.mkdir(parents=True, exist_ok=True)

    def write(self, bgr8: np.ndarray):
        if self.proc is not None:
            self.proc.stdin.write(np.ascontiguousarray(bgr8).tobytes())
        elif self.cvw is not None:
            self.cvw.write(bgr8)
        if self.gif and self.n % self.gif_every == 0:
            self.gif_frames.append(cv2.resize(bgr8, self.gif_size, interpolation=cv2.INTER_AREA)[..., ::-1].copy())
        if self.frames_dir:
            cv2.imwrite(str(self.frames_dir / f"frame_{self.n:05d}.png"), bgr8)
        self.n += 1

    def close(self) -> list[str]:
        files = []
        if self.proc is not None:
            self.proc.stdin.close()
            err = self.proc.stderr.read().decode(errors="replace")
            if self.proc.wait() != 0:
                raise RuntimeError(f"ffmpeg failed: {err[-400:]}")
        if self.cvw is not None:
            self.cvw.release()
        if self.gif and self.gif_frames:
            from PIL import Image
            # one palette for the whole GIF (built from a spread of frames): no colour flicker
            pick = self.gif_frames[:: max(1, len(self.gif_frames) // 12)]
            sample = Image.fromarray(np.concatenate(pick, axis=0))
            pal = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
            ims = [Image.fromarray(f).quantize(palette=pal, dither=Image.Dither.NONE) for f in self.gif_frames]
            ims[0].save(self.gif, save_all=True, append_images=ims[1:], duration=int(round(1000 / self.gif_fps)),
                        loop=0, optimize=False, disposal=1)
            files.append(str(self.gif))
        return files


# --------------------------------------------------------------------------- driver

def _bursts(rows, gap_s: float) -> list[list[dict]]:
    out, cur = [], []
    for r in rows:
        if cur and (r["_cam"] - cur[-1]["_cam"]).total_seconds() > gap_s:
            out.append(cur)
            cur = []
        cur.append(r)
    if cur:
        out.append(cur)
    return out


def _partial_stacks(cal, centre_rows, comp, offset, partial, r_out, rep, site, ts, utc, view, workers):
    """Step 1: the partial phases' bursts as short stacks, Sun-centred and turned to the video's
    orientation, and the means to build a clean Sun from them."""
    # ---- 1. partial phases: bursts -> short stacks, Sun-centred and turned to the video's orientation
    r_sun_sp = float(comp["sun_radius_px_full"]) / 2.0
    half = int(math.ceil(1.12 * r_sun_sp))
    S = 2 * int(math.ceil(1.1 * r_out)) + 1                  # disc tile size in the video
    cd = (S - 1) / 2.0
    steps = []
    bursts = _bursts(partial, float(ts["burst_gap_s"]))
    jobs = []
    for b in bursts:
        k = int(ts["frames_per_step"])
        n_steps = max(1, min(int(ts["max_steps_per_burst"]), len(b) // max(k // 2, 1)))
        for i in range(n_steps):
            lo = int(i * len(b) / n_steps)
            hi = int((i + 1) * len(b) / n_steps)
            grp = b[lo:hi]
            if len(grp) > k:
                grp = [grp[int(j * (len(grp) - 1) / (k - 1))] for j in range(k)]
            mr = None
            if site:
                c = ephem.circumstances(utc(grp[0]), site["lat"], site["lon"], site["h"])
                mr = c["sd_moon_deg"] / c["sd_sun_deg"]
            jobs.append((len(jobs), grp, cal, r_sun_sp, mr, half))
    rep.info(f"{len(bursts)} bursts of partial-phase frames -> {len(jobs)} short stacks")
    n_partial_jobs = len(jobs)
    if centre_rows:
        # annularity and the contacts: short stacks of frames taken within a few seconds
        # (the ring changes quickly near the contacts), each frame alone when spaced out
        grp = []
        for r in centre_rows + [None]:
            if grp and (r is None or (r["_cam"] - grp[0]["_cam"]).total_seconds() > float(ts["centre_stack_s"])
                        or len(grp) >= int(ts["frames_per_step"])):
                mr = None
                if site:
                    c = ephem.circumstances(utc(grp[0]), site["lat"], site["lon"], site["h"])
                    mr = c["sd_moon_umbral_deg"] / c["sd_sun_deg"]
                jobs.append((len(jobs), grp, cal, r_sun_sp, mr, half))
                grp = []
            if r is not None:
                grp.append(r)
        rep.info(f"{len(centre_rows)} annularity and contact frames -> {len(jobs) - n_partial_jobs} short stacks")
    yy_t, xx_t = np.indices((S, S), dtype=np.float32)
    rr_t = np.hypot(xx_t - cd, yy_t - cd)
    in_sun_t = rr_t < r_out + 1.0                            # the anti-aliased limb included
    sun_alpha = np.clip(r_out - rr_t + 0.5, 0, 1).astype(np.float32)
    raw = []
    with worker_pool(max_workers=workers) as pool:
        for n, res in enumerate(pool.map(_stack_phase, jobs)):
            rep.progress(n + 1, len(jobs), "stacking partial phases", every_s=2)
            if not res["ok"]:
                continue
            fit = res["fit"]
            t = _as_utc(res["cam_time"], offset)
            s_ = fit["sun"]
            sc = r_out / s_["r"]
            D = view.D(t) * sc
            # the photograph itself, normalised but not masked: its Moon is the real one
            y = _tile_lum(res["stack"], fit)
            tile = _warp_tile(y, view.D(t), sc, (s_["cx"], s_["cy"]), (cd, cd), S)
            moon_v = None
            if fit.get("moon"):
                m_ = fit["moon"]
                mv = np.array([cd, cd]) + D @ (np.array([m_["cx"], m_["cy"]]) - np.array([s_["cx"], s_["cy"]]))
                moon_v = (float(mv[0]), float(mv[1]), float(m_["r"] * sc))
            raw.append({"t": t, "tile": tile, "moon": moon_v, "frames": res["frames"], "real": True,
                        "centre": res["idx"] >= n_partial_jobs})
    raw.sort(key=lambda s: s["t"])
    steps = raw

    def clear_mask(st_, path=None):
        """Sun pixels clear of the Moon: by the path model when there is one, else the fit."""
        clear = in_sun_t.copy()
        mv = None
        if path is not None:
            off, rm = path(st_["t"])
            mv = (cd + off[0], cd + off[1], rm)
        elif st_["moon"]:
            mv = st_["moon"]
        elif site:
            off, rm, _c = view.moon_offset(st_["t"])
            mv = (cd + off[0], cd + off[1], rm)
        if mv is not None:
            clear &= np.hypot(xx_t - mv[0], yy_t - mv[1]) > mv[2] + 6
        return clear

    def build_clean(path=None):
        num = np.zeros((S, S), np.float64)
        den = np.zeros((S, S), np.float64)
        for st_ in steps:
            c_ = clear_mask(st_, path)
            num += c_ * st_["tile"]
            den += c_
        return np.where(den > 0, num / np.maximum(den, 1), 0).astype(np.float32), den
    return S, build_clean, bursts, cd, clear_mask, in_sun_t, r_sun_sp, rr_t, steps, sun_alpha, xx_t, yy_t


def _centre_stacks(S, build_clean, clear_mask, in_sun_t, out, r_out, rep, rr_t, steps):
    """Step 1b: every stack centred on the clean Sun itself; the clean Sun built from them."""
    # ---- 1b. centre every stack on the clean Sun itself (limb and sunspots, sub-pixel),
    # not on its own limb fit: the fits wobble by pixels in hazy or thin-cloud stacks
    # (a direct correlation scan, see _align_shift)
    shifts = []
    clean, clean_den = build_clean()
    max_shift = int(math.ceil(0.04 * r_out))
    clean_s = cv2.GaussianBlur(clean, (0, 0), 1.0)
    for it in range(2):
        for st_ in steps:
            mask = clear_mask(st_) & (rr_t < r_out + 4)
            if (mask & in_sun_t).sum() < 0.2 * in_sun_t.sum():
                continue                     # a thin crescent or ring: its full limb circle is the better guide
            d = _align_shift(clean_s, cv2.GaussianBlur(st_["tile"].astype(np.float32), (0, 0), 1.0), mask, max_shift)
            if d is None:
                continue
            warp = np.array([[1, 0, d[0]], [0, 1, d[1]]], np.float32)
            st_["tile"] = cv2.warpAffine(st_["tile"], warp, (S, S), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
            if st_["moon"]:
                st_["moon"] = (st_["moon"][0] - d[0], st_["moon"][1] - d[1], st_["moon"][2])
            if it == 1:
                shifts.append(float(np.hypot(*d)))
            st_["shift"] = st_.get("shift", np.zeros(2)) + d
        clean, clean_den = build_clean()
        clean_s = cv2.GaussianBlur(clean, (0, 0), 1.0)
    if os.environ.get("ECLIPSEPROC_DEBUG"):
        (out / "_debug_recentre.json").write_text(json.dumps(
            [{"t": st_["t"].isoformat(), "centre": bool(st_.get("centre")),
              "shift": [round(float(v), 2) for v in st_.get("shift", np.zeros(2))],
              "clear": float((clear_mask(st_) & in_sun_t).sum() / max(in_sun_t.sum(), 1))} for st_ in steps], indent=1))
    tot_shift = [float(np.hypot(*st_["shift"])) for st_ in steps if "shift" in st_]
    if tot_shift:
        rep.info(f"partial stacks re-centred on the clean Sun: median {np.median(tot_shift):.1f} px, "
                 f"max {max(tot_shift):.1f} px (video pixels)")
    return clean, clean_den, tot_shift


def _moon_path(H, S, W, build_clean, cd, centre, clean, clean_den, colour, etype, in_sun_t, out, r_out, rep, site,
               steps, sun_alpha, t_mid, view, xx_t, yy_t):
    """Step 1c: the Moon's smooth path, the Moon cut out of each photographed stack along it, and
    the rendered frames between the stacks."""
    # ---- 1c. the Moon's path: ephemeris plus a smooth correction fitted through all
    # measured Moon positions (a single fit is noisy; the path through all of them is not)
    resid = []
    model = None
    if site:
        for st_ in steps:
            if st_["moon"]:
                off, _rm, _c = view.moon_offset(st_["t"])
                resid.append((st_["t"], st_["moon"][0] - (cd + off[0]), st_["moon"][1] - (cd + off[1])))
        # two sides (before / after totality or annularity, where the camera's errors may change);
        # a partial-only eclipse has no such break, so one curve, without a step at maximum
        split = t_mid if etype != "partial" else t_mid + dt.timedelta(days=1)
        model = _path_model(resid, split, r_out)
        if os.environ.get("ECLIPSEPROC_DEBUG"):
            (out / "_debug_path.json").write_text(json.dumps(
                {"resid": [(r[0].isoformat(), round(float(r[1]), 2), round(float(r[2]), 2)) for r in resid],
                 "sides": (model or {}).get("sides")}, indent=1))
        if model:
            rep.info(f"Moon path: {model['used']} measurements, scatter about the smooth path "
                     f"{model['rms_px']:.1f} px rms (video pixels), {model['rejected']} rejected")

    def moon_render(t):
        off, rm, c = view.moon_offset(t)
        if model:
            off = off + _path_eval(model, t)
        return off, rm

    if model:                                                # rebuild the clean Sun with the smooth path
        clean, clean_den = build_clean(moon_render)
    clean_cov = float((clean_den[in_sun_t] > 0).mean()) if in_sun_t.any() else 0.0
    edge_sigma = _limb_sigma(clean, cd, r_out)
    rep.info(f"edge softness of the photographs (seeing, focus): {edge_sigma:.2f} px; rendered Moon edges match it")
    from scipy.special import erf

    def moon_alpha(t):
        """Distance to the Moon's centre on its smooth path, its radius, and the soft
        (linear light) Moon edge as blurred as in the photographs."""
        off, rm = moon_render(t)
        d = np.hypot(xx_t - (cd + off[0]), yy_t - (cd + off[1]))
        return d, rm, (0.5 * (1 + erf((d - rm) / (math.sqrt(2) * max(edge_sigma, 0.3))))).astype(np.float32)

    # The photographs' Moon is not black: haze scatters sunlight over it, and the display
    # brightening turns a few percent into a grainy glow. So in every photographed frame
    # the Moon is cut out along the same smooth path the rendered frames use, and right
    # at its edge (where each stack's own Moon wanders by a few px) the clean Sun fills in.
    rms_ = float(model["rms_px"]) if model else 0.02 * r_out
    band = float(np.clip(3 * rms_, 4.0, 0.06 * r_out))
    clean_lin = np.clip(clean, 0, None) ** 2.2
    have_clean = clean_den > 0
    for st_ in steps:
        if site:
            d, rm, a = moon_alpha(st_["t"])
            w = _smooth01((d - rm - 0.5 * band) / (0.5 * band))          # 0 at the edge, 1 a band outside
            w = np.where(have_clean, w, 1.0)
            lin = np.clip(st_["tile"], 0, None) ** 2.2
            sun_lin = w * lin + (1 - w) * clean_lin                       # whole Sun, no Moon
            st_["sun_lin"] = (sun_lin * sun_alpha).astype(np.float32)     # for dissolves
            st_["tile"] = ((a * sun_lin) ** (1 / 2.2)).astype(np.float32)
        st_["tile"] = st_["tile"] * sun_alpha                # sky outside the limb: black

    def disc_frame(tile: np.ndarray, moon) -> np.ndarray:
        """Video frame (RGB 0..1) with a Sun tile at the centre."""
        fr = np.zeros((H, W, 3), np.float32)
        x0, y0 = int(round(centre[0] - cd)), int(round(centre[1] - cd))
        t = tile
        if moon is not None:
            t = _soft_moon(t[..., None].copy(), moon)[..., 0]
        sub = fr[max(0, y0):y0 + S, max(0, x0):x0 + S]
        tt = t[max(0, -y0):max(0, -y0) + sub.shape[0], max(0, -x0):max(0, -x0) + sub.shape[1]]
        sub[:] = tt[..., None] * colour
        return fr

    def rendered_tile(t):
        """Clean Sun with the Moon on its path; the Moon's edge as soft as in the photographs
        (applied in linear light, as the blur happened), so rendered and photographed frames
        show the edge in the same place."""
        _d, _rm, a_lin = moon_alpha(t)
        return clean * sun_alpha * a_lin ** (1 / 2.2), None
    return band, clean_cov, disc_frame, model, moon_alpha, rendered_tile, resid


def _totality_frames(H, W, cal, cam, centre, contact, contacts, etype, hs, r_out, r_sun_sp, rep, session_out, site,
                     steps, t_mid, totality, ts, utc, view, workers):
    """Step 2: the totality and contact frames, aligned, HDR-filled and with one tone curve."""
    from .hdr import _f
    # ---- 2. totality and contact frames: aligned, HDR-filled, one tone curve
    real_tot = {}
    tot_items = []
    tot_track = None
    hdr_dir = resolve_hdr(session_out)
    fm_path = hdr_dir / "frames.json" if hdr_dir else None
    still = None
    if etype != "total":
        hdr_dir = None                       # annular / partial: every frame is a filtered photograph
    elif hdr_dir is None:
        rep.warning("timelapse: no HDR result; totality is left out")
    else:
        hrep = json.loads((hdr_dir / "report.json").read_text(encoding="utf-8"))
        geo = hrep["geometry"]
        crop = hrep.get("outputs", {}).get("crop") or [0, 0, 0, 0]
        wb = hrep.get("outputs", {}).get("white_balance") or [1.0, 1.0, 1.0]
        lin = cv2.imread(str(hdr_dir / "corona_linear_float32.tif"), cv2.IMREAD_UNCHANGED)
        fmap = json.loads(fm_path.read_text(encoding="utf-8")) if fm_path and fm_path.exists() else None
        grid_full = (fmap or {}).get("grid", hrep.get("resolution", "full")) == "full"
        ratio = 1.05
        if site and contacts.get("C2"):
            cm = ephem.circumstances(t_mid, site["lat"], site["lon"], site["h"])
            ratio = cm["sd_moon_deg"] / cm["sd_sun_deg"]
        r_sun_ref = geo["r_moon"] / ratio                    # in the HDR's output grid
        sun_ref = np.array(geo["sun_center"], np.float64)
        ref_name = (fmap or {}).get("ref")
        ref_row = next((r for r in totality if Path(r["path"]).name == ref_name), None)
        t_ref = utc(ref_row) if ref_row else t_mid
        Dref = view.D(t_ref) * (r_out / r_sun_ref)
        # video -> HDR grid (ref) affine, and -> the linear file (cropped)
        Dinv = np.linalg.inv(Dref)
        v2ref = np.hstack([Dinv, (sun_ref - Dinv @ np.array(centre))[:, None]])
        v2lin = v2ref.copy()
        v2lin[:, 2] -= np.array([crop[2], crop[0]], np.float64)
        flags = cv2.INTER_AREA | cv2.WARP_INVERSE_MAP
        hdr_v = None
        if lin is not None:
            lin = lin[..., ::-1].astype(np.float32)
            scale_down = r_out / r_sun_ref
            if scale_down < 0.8:                              # pre-shrink so warping averages, not aliases
                small = cv2.resize(lin, None, fx=scale_down, fy=scale_down, interpolation=cv2.INTER_AREA)
                v2s = v2lin.copy()
                v2s[:, :2] *= scale_down
                v2s[:, 2] = (v2lin[:, 2] + 0.5) * scale_down - 0.5
                hdr_v = cv2.warpAffine(small, v2s.astype(np.float32), (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
            else:
                hdr_v = cv2.warpAffine(lin, v2lin.astype(np.float32), (W, H), flags=flags)
            del lin
        if hdr_v is None:
            rep.warning("timelapse: corona_linear_float32.tif not found; totality is left out")
        else:
            hv = im.luminance(hdr_v) > 0
            hv = cv2.erode(hv.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
            r_moon_v = geo["r_moon"] * r_out / r_sun_ref
            rr = rd.radius_map((H, W), centre).astype(np.float32)
            params = rd.natural_params(hdr_v, hv, hs, centre, r_moon_v)
            qm = rd.quality_map(im.luminance(hdr_v), hv, r_moon_v, hs, center=centre)
            # fade the corona out softly. Only the outer edges of the data count (frame
            # borders, image circle), not the hole the Moon leaves in the HDR: fading
            # toward that drew a dark band right where the corona is brightest.
            hv_out = hv | (rr < 1.3 * r_moon_v)
            dist = cv2.distanceTransform(hv_out.astype(np.uint8), cv2.DIST_L2, 5)
            fade = ts["corona_fade"]
            if fade == "auto":
                # round: the largest circle around the Sun where the corona is complete
                r_full = float(dist[int(round(centre[1])), int(round(centre[0]))])
                r_full = min(max(r_full, 1.3 * r_out), 2.9 * r_out)
                f1, f0 = r_full, r_full - 0.3 * r_out
                rep.info(f"totality: corona complete out to {r_full / r_out:.2f} Sun radii; faded out there")
            else:
                f0, f1 = float(fade[0]) * r_out, float(fade[1]) * r_out
            alpha = qm["alpha"] * _smooth01(dist / (0.35 * r_out)) * _smooth01((f1 - rr) / max(f1 - f0, 1.0))
            alpha = alpha.astype(np.float32)
            moon_mid_v = np.array(centre) + Dref @ (np.array(geo["moon_mid"]) - sun_ref)
            still = rd.apply_natural(hdr_v, params, rr) * alpha[..., None]
            still = _soft_moon(still, (moon_mid_v[0], moon_mid_v[1], r_moon_v))
            state = {"size": (W, H), "cal": cal, "wb": wb, "hdr": hdr_v, "hdr_valid": hv, "r": rr,
                     "r_moon": r_moon_v, "params": params, "alpha": alpha,
                     "hdr_max": float(np.percentile(im.luminance(hdr_v)[hv], 99.9)) if hv.any() else 1.0}
            # totality frames: the HDR stage's own alignment
            g = 2.0 if grid_full else 1.0
            o = 0.5 if grid_full else 0.0
            known = {f["file"]: f for f in (fmap or {}).get("frames", [])}
            if fmap is None:
                rep.warning("timelapse: this HDR result has no frame alignment (made before v0.12); "
                            "totality shows the HDR corona. Re-run the hdr stage for real totality frames")
            samples = []
            for r in totality:
                f = known.get(Path(r["path"]).name)
                if f is None:
                    continue
                m = np.asarray(f["m"], np.float64)                                 # ref grid -> frame grid
                if m.shape == (2, 3):                                              # (stored 3x3 by the hdr stage)
                    m = np.vstack([m, [0, 0, 1]])
                v2f = (m @ np.vstack([v2ref, [0, 0, 1]]))[:2]
                v2f[:, :2] /= g
                v2f[:, 2] = (v2f[:, 2] - o) / g                                    # -> frame superpixels
                if f.get("moon"):
                    mf = np.array(list(f["moon"][:2]) + [1.0])
                    pr = np.linalg.inv(m) @ mf                                     # frame -> ref
                    samples.append((utc(r), float(pr[0]), float(pr[1]), float(f["moon"][2])))
                tot_items.append({"key": Path(r["path"]).name, "path": r["path"], "iso": int(_f(r["iso"], 100)),
                                  "exp": _f(r["exposure_s"]), "kind": "totality", "t": utc(r),
                                  "video_to_frame": v2f.tolist(), "moon_video": None})
            # the Moon in every totality frame from one smooth track: a single frame's fit can
            # be badly off (bright limb, prominences, beads), and a too-small black disc lets
            # the limb glare show through as a grey ring
            track = tot_track = _moon_track(samples, float(geo["r_moon"]))
            if track:
                rep.info(f"totality Moon: one smooth track through {track['used']} frames' fits "
                         f"({track['rejected']} off fits ignored), radius {track['r']:.1f} px")
            for x in tot_items:
                if track:
                    px, py, rm_ = _moon_track_eval(track, x["t"])
                    mvid = np.array(centre) + Dref @ (np.array([px, py]) - sun_ref)
                    x["moon_video"] = [float(mvid[0]), float(mvid[1]), float(rm_ * r_out / r_sun_ref)]
                else:
                    x["moon_video"] = [float(moon_mid_v[0]), float(moon_mid_v[1]), float(r_moon_v)]
            # contact frames: the Moon fitted in the frame, the Sun placed from the ephemeris
            if site and cam:
                n_c = 0
                for r in contact:
                    item = _contact_item(r, cal, view, utc(r), r_sun_sp, centre, r_out)
                    if item is not None:
                        tot_items.append(item)
                        n_c += 1
                if contact:
                    rep.info(f"contact (diamond ring) frames placed: {n_c} of {len(contact)}")
            tot_items.sort(key=lambda x: x["t"])
            if tot_items:
                done = 0
                with worker_pool(max_workers=workers, initializer=_tot_init, initargs=(state,)) as pool:
                    for res in pool.map(_render_real, tot_items):
                        done += 1
                        rep.progress(done, len(tot_items), "rendering totality frames", every_s=2)
                        if res["ok"]:
                            real_tot[res["key"]] = res
                    # frames too faint (or too saturated) to set their own brightness: the
                    # factor is the same for every frame up to haze, so use the others' median
                    ks = [r_["k"] for r_ in real_tot.values() if r_.get("k")]
                    retry = [dict(x, k_guess=float(np.median(ks))) for x in tot_items
                             if x["key"] not in real_tot] if ks else []
                    if retry:
                        for res in pool.map(_render_real, retry):
                            if res["ok"]:
                                real_tot[res["key"]] = res
                bad = len(tot_items) - len(real_tot)
                rep.info(f"totality: {len(real_tot)} frames ready" + (f", {bad} skipped" if bad else ""))
            del state

    tot_seq = [x for x in tot_items if x["key"] in real_tot]
    centre_steps = [s_ for s_ in steps if s_.get("centre")]
    return centre_steps, real_tot, still, tot_seq, tot_track


def _timelines(centre_steps, contacts, fps, site, steps, still, t_mid, tot_seq, ts):
    """Step 3: the stepping and smooth timelines."""
    # ---- 3. timelines
    if contacts.get("C2") and contacts.get("C3"):
        seg_t0 = contacts["C2"] - dt.timedelta(seconds=float(ts["totality_pad_s"]))
        seg_t1 = contacts["C3"] + dt.timedelta(seconds=float(ts["totality_pad_s"]))
    elif tot_seq:
        seg_t0, seg_t1 = tot_seq[0]["t"], tot_seq[-1]["t"]
    elif centre_steps:
        seg_t0, seg_t1 = centre_steps[0]["t"], centre_steps[-1]["t"]
    else:
        seg_t0 = seg_t1 = t_mid
    if tot_seq:
        seg_t0 = min(seg_t0, tot_seq[0]["t"])
        seg_t1 = max(seg_t1, tot_seq[-1]["t"])
    if centre_steps:
        seg_t0 = min(seg_t0, centre_steps[0]["t"])
        seg_t1 = max(seg_t1, centre_steps[-1]["t"])

    def annular_frames():
        """(t, kind, payload) for annularity, even clock: each video frame blends the two
        photographs either side of its time, with the Moon on its smooth path at that time."""
        n = max(1, int(round(float(ts["totality_seconds"]) * fps)))
        span = (seg_t1 - seg_t0).total_seconds()
        times = [s_["t"] for s_ in centre_steps]
        out_ = []
        for i in range(n):
            t = seg_t0 + dt.timedelta(seconds=span * i / max(n - 1, 1))
            a = max([k for k, tt in enumerate(times) if tt <= t], default=0)
            b = min(a + 1, len(times) - 1)
            span_ab = (times[b] - times[a]).total_seconds()
            w = 0.0 if span_ab <= 0 else min(max((t - times[a]).total_seconds() / span_ab, 0.0), 1.0)
            out_.append((t, "blend", {"a": centre_steps[a], "b": centre_steps[b], "w": w, "t": t,
                                      "photo_t": (centre_steps[a] if w < 0.5 else centre_steps[b])["t"]}))
        return out_

    def totality_frames():
        """(t, kind, payload) for the totality segment, even clock."""
        if centre_steps:
            return annular_frames()
        n = max(1, int(round(float(ts["totality_seconds"]) * fps)))
        span = (seg_t1 - seg_t0).total_seconds()
        if not tot_seq and still is None:
            return []
        out_ = []
        times = [x["t"] for x in tot_seq]
        for i in range(n):
            t = seg_t0 + dt.timedelta(seconds=span * i / max(n - 1, 1))
            if tot_seq:
                j = int(np.argmin([abs((tt - t).total_seconds()) for tt in times]))
                gap = abs((times[j] - t).total_seconds())
                if gap <= max(20.0, span / n * 2) or still is None:
                    # cross-fade between the frames either side: the Moon moves about a
                    # pixel between them, so no hold-then-jump between exposure runs
                    a = max([k for k, tt in enumerate(times) if tt <= t], default=0)
                    b = min(a + 1, len(times) - 1)
                    span_ab = (times[b] - times[a]).total_seconds()
                    w = 0.0 if span_ab <= 0 else min(max((t - times[a]).total_seconds() / span_ab, 0.0), 1.0)
                    near = tot_seq[a] if w < 0.5 else tot_seq[b]
                    out_.append((t, "real_tot", {"a": tot_seq[a], "b": tot_seq[b], "w": w, "kind": near["kind"],
                                                 "photo_t": near["t"]}))
                    continue
            if still is not None and contacts.get("C2") and contacts["C2"] <= t <= contacts["C3"]:
                out_.append((t, "still", None))
            else:
                # outside totality, with no frame near: the nearest partial stack (stepping logic)
                if steps:
                    k = int(np.argmin([abs((s["t"] - t).total_seconds()) for s in steps]))
                    out_.append((steps[k]["t"], "step", steps[k]))
        return out_

    seq_tot = totality_frames()
    before = [s for s in steps if s["t"] < seg_t0 and not s.get("centre")]
    after = [s for s in steps if s["t"] > seg_t1 and not s.get("centre")]

    def stepping_timeline():
        """Each stack held, then a short dissolve into the next (no hard cuts)."""
        hold, nd = int(ts["step_hold_frames"]), int(ts["step_dissolve_frames"])
        tl = []
        for group in (before, after):
            for i, s in enumerate(group):
                tl += [(s["t"], "step", s)] * hold
                if i + 1 < len(group) and nd > 0:
                    nxt = group[i + 1]
                    for k in range(1, nd + 1):
                        w = k / (nd + 1)
                        tb = s["t"] + (nxt["t"] - s["t"]) * w
                        tl.append((tb, "blend", {"a": s, "b": nxt, "w": w, "t": tb}))
            if group is before:
                tl += seq_tot
        return tl

    def smooth_timeline():
        """Even clock over each partial segment; totality segment as above."""
        segs = []
        if before:
            segs.append(("before", before, before[0]["t"], seg_t0))
        if after:
            segs.append(("after", after, seg_t1, after[-1]["t"]))
        durs = {name: max((b - a).total_seconds(), 0.0) for name, _p, a, b in segs}
        total = sum(durs.values()) or 1.0
        n_total = float(ts["partial_seconds"]) * fps
        tl = []
        for name, pool_, a, _b in segs:
            if name == "after":
                tl += seq_tot
            n = max(2, int(round(n_total * durs[name] / total)))
            dt_out = durs[name] / n
            ptimes = [p["t"] for p in pool_]
            for i in range(n):
                t = a + dt.timedelta(seconds=dt_out * (i + 0.5))
                k = int(np.argmin([abs((pt - t).total_seconds()) for pt in ptimes]))
                if abs((ptimes[k] - t).total_seconds()) <= max(0.6 * dt_out, 8.0) or not site:
                    tl.append((t, "step", pool_[k]))
                else:
                    tl.append((t, "render", None))
        if not any(name == "after" for name, *_ in segs):
            tl += seq_tot
        return tl
    return smooth_timeline, stepping_timeline


def _write_videos(H, W, disc_frame, fps, moon_alpha, out, real_tot, rendered_tile, rep, site, smooth_timeline,
                  stepping_timeline, still, ts, view):
    """Step 4: each version's video (MP4 and GIF) from its timeline."""
    # ---- 4. write the videos
    versions = [v for v in ts["versions"] if not (v == "smooth" and not site)]
    files, stats, timelines = [], {}, {}
    overlay = ts["overlay"]
    cache: dict = {}
    for version in versions:
        tl = stepping_timeline() if version == "stepping" else smooth_timeline()
        if not tl:
            continue
        base = out / f"eclipse_timelapse_{version}"
        sink = VideoSink(base.with_suffix(".mp4") if ts["mp4"] else None, (W, H), fps,
                         base.with_suffix(".gif") if ts["gif"] else None, int(ts["gif_width"]), int(ts["gif_fps"]),
                         (out / f"frames_{version}") if ts["frame_images"] else None)
        n_render = n_real = 0
        timelines[version] = [{"t": t.isoformat(), "kind": kind,
                               "frame_kind": payload.get("kind") if isinstance(payload, dict) and kind == "real_tot" else None,
                               "w": round(payload["w"], 3) if isinstance(payload, dict) and "w" in payload else None,
                               "frames": payload.get("frames") if isinstance(payload, dict) and kind == "step" else None,
                               "photo_t": (payload.get("photo_t") or payload.get("t")).isoformat()
                               if isinstance(payload, dict) and (payload.get("photo_t") or payload.get("t")) else None}
                              for t, kind, payload in tl]
        for i, (t, kind, payload) in enumerate(tl):
            if kind == "real_tot":
                imgs = []
                for it_ in (payload["a"], payload["b"]):
                    key = it_["key"]
                    if key not in cache:
                        cache[key] = cv2.imdecode(np.frombuffer(real_tot[key]["jpg"], np.uint8),
                                                  cv2.IMREAD_COLOR).astype(np.float32)
                        if len(cache) > 6:
                            cache.pop(next(iter(cache)))
                    imgs.append(cache[key])
                w = payload["w"]
                img8 = np.clip((1 - w) * imgs[0] + w * imgs[1] + 0.5, 0, 255).astype(np.uint8)
                phase_kind = payload["kind"]
                n_real += 1
            elif kind == "still":
                img8 = (np.clip(still, 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8)
                phase_kind = "totality"
            elif kind == "step":
                img8 = (np.clip(disc_frame(payload["tile"], None), 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8)
                phase_kind = "partial"
                n_real += 1
            elif kind == "blend":
                w = payload["w"]
                sa, sb = payload["a"], payload["b"]
                if "sun_lin" in sa and "sun_lin" in sb:
                    # dissolve the two photographs' Sun, with the Moon on its path at the
                    # in-between time: across a gap between bursts the Moon has moved tens
                    # of px, and blending the two photos would show both of its edges
                    _d, _rm, a_ = moon_alpha(payload["t"])
                    tile = (a_ * ((1 - w) * sa["sun_lin"] + w * sb["sun_lin"])) ** (1 / 2.2)
                else:
                    tile = (1 - w) * sa["tile"] + w * sb["tile"]
                img8 = (np.clip(disc_frame(tile, None), 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8)
                phase_kind = "partial"
                n_real += 1
            else:
                tile, moon = rendered_tile(t)
                img8 = (np.clip(disc_frame(tile, moon), 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8)
                phase_kind = "partial"
                n_render += 1
            # photographs carry the time they were taken; rendered frames the clock's time
            t_lab = payload["t"] if isinstance(payload, dict) and "t" in payload else t   # blends: their own time
            info = {"time": view.local(t_lab).strftime("%H:%M:%S") if site else t_lab.strftime("%H:%M:%S") + " (camera)",
                    "phase": _phase_text(view, t_lab, phase_kind) if overlay == "time+phase" else "",
                    "rendered": kind == "render"}
            sink.write(_overlay(img8, info, overlay, H))
            if (i + 1) % 50 == 0:
                rep.progress(i + 1, len(tl), f"writing {version} video", every_s=2)
        written = sink.close()
        if ts["mp4"]:
            written.insert(0, str(base.with_suffix(".mp4")))
        files += written
        stats[version] = {"frames": len(tl), "seconds": round(len(tl) / fps, 1), "rendered_frames": n_render,
                          "photo_frames": n_real, "codec": sink.codec}
        rep.info(f"{version}: {len(tl)} frames ({len(tl) / fps:.1f} s), "
                 f"{n_render} rendered between bursts; MP4 {sink.codec}")
    return files, stats, timelines


def run_timelapse(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    from .hdr import read_rows
    rep = reporter or Reporter("eclipseproc")
    ts, cs, hs = settings["timelapse"], settings["composite"], settings["hdr"]
    out = session_out / "timelapse"
    out.mkdir(parents=True, exist_ok=True)
    W, H = int(ts["width"]), int(ts["height"])
    fps = int(ts["fps"])
    centre = (W / 2.0, H / 2.0)
    r_out = float(ts["sun_radius"]) * H

    rows = read_rows(session_out / "manifest.csv")
    for r in rows:
        r["_cam"] = _cam_time(r.get("timestamp", ""))
    by_cls = lambda c: sorted((r for r in rows if r.get("cls") == c and r["_cam"] is not None),  # noqa: E731
                              key=lambda r: r["_cam"])
    partial, totality, contact = by_cls("partial"), by_cls("totality"), by_cls("contact")
    if len(partial) < 4 and len(totality) < 4:
        rep.warning("timelapse: too few timed frames; nothing to do")
        return {"status": "nothing"}
    cal_dir = resolve_calibration(session_out)
    comp_dir = resolve_composite(session_out)
    if cal_dir is None or comp_dir is None:
        rep.error("timelapse: needs the calibrate and composite stages first")
        return {"status": "error"}
    cal = (cal_dir, settings["calibrate"]["flat_iso_match"], float(hs["min_flat"]),
           settings["calibrate"]["dark_exposure_tolerance"])
    comp = json.loads((comp_dir / "report.json").read_text(encoding="utf-8"))
    site = comp.get("site")
    clock = comp.get("clock") or {}
    if site and "camera_minus_utc_s" in clock:
        offset = dt.timedelta(seconds=float(clock["camera_minus_utc_s"]))
        tz_h = int(clock.get("assumed_zone_hours", 0))
    else:
        site, offset, tz_h = None, dt.timedelta(0), 0
        rep.warning("timelapse: no observing site / clock from the composite stage: camera times, camera "
                    "orientation, and no rendered frames (the smooth version is skipped)")
    contacts = {k: (dt.datetime.fromisoformat(v) if v else None) for k, v in (comp.get("contacts_utc") or {}).items()}
    etype = comp.get("eclipse_type") or "total"
    greatest = comp.get("greatest_eclipse") or {}
    if greatest.get("utc"):
        contacts["max"] = dt.datetime.fromisoformat(greatest["utc"])
    centre_rows = by_cls("annular") + contact if etype == "annular" else []
    centre_rows.sort(key=lambda r: r["_cam"])
    cam = comp.get("camera_angle")
    if cam:
        cam = dict(cam)
        t0 = cam.get("t0") or next((p["utc"] for p in comp["phases"] if p.get("moon_px") and p.get("utc")), None)
        cam["t0"] = dt.datetime.fromisoformat(t0) if t0 else None
        if cam["t0"] is None:
            cam = None
    mode = ts["orientation"]
    if mode in ("zenith-fixed", "zenith", "north") and cam is None:
        mode = "camera"
    t_all = [r["_cam"] for r in partial + totality + contact + centre_rows]
    t_mid_cam = min(t_all) + (max(t_all) - min(t_all)) / 2
    if contacts.get("C2") and contacts.get("C3"):
        t_mid = contacts["C2"] + (contacts["C3"] - contacts["C2"]) / 2
    elif contacts.get("max"):
        t_mid = contacts["max"]
    else:
        t_mid = _as_utc(t_mid_cam, offset)
    q_fix = ephem.circumstances(t_mid, site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
    view = View(cam, mode, q_fix, site, offset, tz_h, contacts, r_out, centre)
    view.etype = etype
    utc = lambda r: _as_utc(r["_cam"], offset)               # noqa: E731
    colour = np.array(COLOURS.get(ts.get("colour") or cs["colour"], COLOURS["orange"]), np.float32)
    workers = int(ts.get("workers") or 0) or max(1, min(4, (os.cpu_count() or 2) - 1))

    (S, build_clean, bursts, cd, clear_mask, in_sun_t, r_sun_sp, rr_t, steps, sun_alpha, xx_t, yy_t) = _partial_stacks(
            cal, centre_rows, comp, offset, partial, r_out, rep, site, ts, utc, view, workers)

    clean, clean_den, tot_shift = _centre_stacks(S, build_clean, clear_mask, in_sun_t, out, r_out, rep, rr_t,
                                                 steps)

    (band, clean_cov, disc_frame, model, moon_alpha, rendered_tile, resid) = _moon_path(
            H, S, W, build_clean, cd, centre, clean, clean_den, colour, etype, in_sun_t, out, r_out, rep, site,
            steps, sun_alpha, t_mid, view, xx_t, yy_t)

    centre_steps, real_tot, still, tot_seq, tot_track = _totality_frames(
            H, W, cal, cam, centre, contact, contacts, etype, hs, r_out, r_sun_sp, rep, session_out, site, steps,
            t_mid, totality, ts, utc, view, workers)

    smooth_timeline, stepping_timeline = _timelines(centre_steps, contacts, fps, site, steps, still, t_mid,
                                                    tot_seq, ts)

    files, stats, timelines = _write_videos(H, W, disc_frame, fps, moon_alpha, out, real_tot, rendered_tile, rep,
                                            site, smooth_timeline, stepping_timeline, still, ts, view)

    report = {"status": "ok" if files else "nothing", "videos": stats, "files": files,
              "bursts": len(bursts), "partial_stacks": len(steps), "totality_frames": len(real_tot),
              "clean_sun_coverage": round(clean_cov, 3), "orientation": mode,
              "moon_path_correction_px": [[x[0].isoformat(timespec="seconds"), round(x[1], 2), round(x[2], 2)]
                                          for x in resid],
              "moon_path_model": None if not model else {"rms_px": round(model["rms_px"], 2), "used": model["used"],
                                                          "rejected": model["rejected"]},
              "recentre_px": {"median": round(float(np.median(tot_shift)), 2), "max": round(max(tot_shift), 2)}
              if tot_shift else None,
              "moon_edge_band_px": round(band, 2),
              "totality_moon_track": None if not tot_track else
              {"used": tot_track["used"], "rejected": tot_track["rejected"], "radius_px": round(tot_track["r"], 2)},
              "size": [W, H], "fps": fps}
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "timeline.json").write_text(json.dumps(timelines, indent=0), encoding="utf-8")
    return report


def _contact_item(row, cal, view: View, t_utc, r_sun_sp: float, centre, r_out: float) -> dict | None:
    """A contact frame: fit the Moon, put the Sun where the ephemeris says relative to it."""
    from .hdr import _f, load_calibrated
    try:
        img, (sat, _o), meta = load_calibrated(row["path"], int(_f(row["iso"], 100)), _f(row["exposure_s"]), cal,
                                               split=True)
    except Exception:  # noqa: BLE001
        return None
    lum = im.luminance(im.superpixel_rgb(img, meta["cfa"]))
    satg = im.mask_to_rgb_grid(sat, False)[:lum.shape[0], :lum.shape[1]]
    lum = np.where(satg, max(float(lum.max()), 1.0), lum)
    f = max(1, int(round(lum.shape[1] / 1000)))
    small = im.block_mean(lum, f)
    g = im.initial_moon(small)
    if g is None:
        return None
    c = ephem.circumstances(t_utc, view.site["lat"], view.site["lon"], view.site["h"])
    r_m_exp = r_sun_sp * c["sd_moon_deg"] / c["sd_sun_deg"] / f
    if not (0.7 * r_m_exp < g[2] < 1.3 * r_m_exp):
        g = (g[0], g[1], r_m_exp)
    mo = im.fit_moon(small, g)
    if not mo.get("ok") or not (0.9 * r_m_exp < mo["r"] < 1.1 * r_m_exp):
        return None
    mx, my = mo["cx"] * f + (f - 1) / 2, mo["cy"] * f + (f - 1) / 2
    # Moon = Sun + v, with v from the ephemeris turned into this frame's image directions
    sep = c["sep_deg"] / c["sd_sun_deg"] * r_sun_sp
    pa = math.radians(c["pa_deg"])
    v = np.linalg.inv(display_matrix(view.cam, t_utc, "north", 0.0)) @ (np.array([-math.sin(pa), -math.cos(pa)]) * sep)
    sx, sy = mx - v[0], my - v[1]
    sc = r_out / r_sun_sp
    D = view.D(t_utc) * sc
    Dinv = np.linalg.inv(D)
    v2f = np.hstack([Dinv, (np.array([sx, sy]) - Dinv @ np.array(centre))[:, None]])
    mv = np.array(centre) + D @ np.array([mx - sx, my - sy])
    return {"key": Path(row["path"]).name, "path": row["path"], "iso": int(_f(row["iso"], 100)),
            "exp": _f(row["exposure_s"]), "kind": "contact", "t": t_utc, "video_to_frame": v2f.tolist(),
            "moon_video": [float(mv[0]), float(mv[1]), float(mo["r"] * f * sc)]}
