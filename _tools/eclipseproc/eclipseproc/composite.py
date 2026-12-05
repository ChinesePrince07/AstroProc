"""Stage 4: partial-phase composites.

  1. Clock: the camera's clock is set from the totality frames: their middle
     is matched to mid-totality computed for the observing site. It is then
     refined from the partial phases themselves (the Sun-Moon separation
     measured in each phase against the ephemeris).
  2. Phases: evenly spaced times between first contact and totality, and
     between totality and last contact. Around each, the frames within a
     short window are aligned on the Sun's disc and stacked (the partial
     frames are dim through the solar filter).
  3. Discs: the Sun's and the Moon's limbs are fitted in each stack (disks.py).
  4. Orientation: the direction from the Sun to the Moon measured in the
     images is compared with the ephemeris position angle, which gives the
     camera's angle on the sky (and whether the image is mirrored). Each
     phase is then turned so the zenith is up, as it looked at that moment
     (or north up, or left as the camera saw it).
  5. Layouts:
       sky  the suns follow the Sun's real track across the sky as seen from
            the site (altitude/azimuth), evenly spaced along it, totality in
            the middle
       arc  the suns on an arc around the totality corona, in time order
  The HDR corona (natural look) from stage 3 sits at totality.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
from pathlib import Path

import cv2
import numpy as np

from astrocore import disks
from astrocore import sunmoon as ephem
from . import imaging as im
from astrocore.events import Reporter
from astrocore.values import to_float as _to_float
from .sessions import resolve_calibration, resolve_hdr, resolve_ring
from .workers import pool as worker_pool

COLOURS = {"orange": (1.0, 0.60, 0.16), "yellow": (1.0, 0.86, 0.45), "white": (1.0, 1.0, 1.0)}


def _cam_time(ts: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def local_time(t_utc: dt.datetime, gen: dict, zone_h: float) -> dt.datetime:
    """Local clock time for labels: general.timezone (IANA name, daylight saving
    included) if set and known, else UTC + zone_h (the camera clock's zone)."""
    name = gen.get("timezone")
    if name:
        try:
            from zoneinfo import ZoneInfo
            return t_utc.astimezone(ZoneInfo(name)).replace(tzinfo=None)
        except Exception:  # noqa: BLE001 - no time zone database (Windows without tzdata)
            pass
    return (t_utc + dt.timedelta(hours=zone_h)).replace(tzinfo=None)


def _as_utc(naive: dt.datetime, offset: dt.timedelta) -> dt.datetime:
    """Camera clock reading -> true UTC, where offset = camera reading - true UTC."""
    return (naive - offset).replace(tzinfo=dt.timezone.utc)


# --------------------------------------------------------------------------- stacking one phase

def _stack_phase(args) -> dict:
    """Load the frames of one phase, align them on the Sun and stack them.

    Frames are aligned by phase correlation of the smoothed, downsampled image
    (the whole bright disc or crescent), which works even when single frames
    are too faint to fit (thin cloud); the discs are fitted on the stack.
    Each frame is scaled to the first one's brightness (haze changes).
    """
    from .hdr import load_calibrated
    idx, rows, cal, r_sun, moon_ratio, half = args
    ref, num, den = None, None, None
    used, times, notes = [], [], []
    f_ds = 4
    for row in rows:
        try:
            img, bad, meta = load_calibrated(row["path"], int(row["iso"]), float(row["exposure_s"]), cal)
        except Exception as e:  # noqa: BLE001 - an unreadable frame is skipped
            notes.append(f"{Path(row['path']).name}: read error {e}")
            continue
        rgb = (im.superpixel_rgb(img, meta["cfa"]) / max(float(row["exposure_s"]), 1e-9)).astype(np.float32)
        good = (~im.mask_to_rgb_grid(bad, full=False)[:rgb.shape[0], :rgb.shape[1]]).astype(np.float32)
        lum = im.luminance(rgb)
        h, w = lum.shape
        sm = cv2.resize(cv2.GaussianBlur(lum, (0, 0), 3.0), (w // f_ds, h // f_ds), interpolation=cv2.INTER_AREA)
        sm = sm - float(np.median(sm))
        lvl = float(np.percentile(sm, 99.5))
        if lvl <= 0:
            notes.append(f"{Path(row['path']).name}: no signal")
            continue
        if ref is None:
            win = cv2.createHanningWindow((sm.shape[1], sm.shape[0]), cv2.CV_32F)
            ref = {"sm": (sm * win).astype(np.float32), "lvl": lvl, "win": win, "shape": (h, w)}
            dx = dy = 0.0
        else:
            if (h, w) != ref["shape"]:
                continue
            (dx, dy), resp = cv2.phaseCorrelate(ref["sm"], (sm * ref["win"]).astype(np.float32))
            dx, dy = dx * f_ds, dy * f_ds
            if resp < 0.05:
                notes.append(f"{Path(row['path']).name}: alignment uncertain ({resp:.2f}); skipped")
                continue
        sc = float(np.clip(lvl / ref["lvl"], 0.2, 5.0))
        m = np.array([[1, 0, dx], [0, 1, dy]], np.float32)       # reference coords -> this frame
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        rw = cv2.warpAffine(rgb, m, (w, h), flags=flags)
        gw = cv2.warpAffine(good, m, (w, h), flags=flags) > 0.999
        wt = float(row["exposure_s"]) / sc * gw                  # weight ~ signal (exposure, haze)
        if num is None:
            num = np.zeros((h, w, 3), np.float32)
            den = np.zeros((h, w), np.float32)
        num += wt[..., None] * rw / sc
        den += wt
        used.append(Path(row["path"]).name)
        times.append(row["_cam"])
    if not used:
        return {"idx": idx, "ok": False, "notes": notes}
    full = np.where(den[..., None] > 0, num / np.maximum(den, 1e-12)[..., None], 0).astype(np.float32)
    del num, den
    lum = im.luminance(full)
    f = {"ok": False}
    for smooth in (1.5, 3.0, 5.0):                               # more smoothing for faint stacks
        f = disks.fit_discs(lum, r_sun=r_sun, moon_ratio=moon_ratio, smooth=smooth)
        if f["ok"]:
            break
    if not f["ok"]:
        return {"idx": idx, "ok": False, "notes": notes + [f"stack: {f.get('reason')}"], "frames": used}
    s = f["sun"]
    m = np.array([[1, 0, s["cx"] - half], [0, 1, s["cy"] - half]], np.float32)
    stack = cv2.warpAffine(full, m, (2 * half, 2 * half), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    sx, sy = s["cx"], s["cy"]                                    # to crop coordinates
    mo = f.get("moon")
    if mo is not None:
        mo["cx"] += half - sx
        mo["cy"] += half - sy
    s["cx"], s["cy"] = float(half), float(half)
    t_mean = min(times) + (max(times) - min(times)) / 2
    return {"idx": idx, "ok": True, "stack": stack, "fit": f, "frames": used, "cam_time": t_mean, "notes": notes}


def _measure_radius(rows, cal, r_prior: float, n: int = 6) -> float | None:
    """The Sun's radius (superpixel units) from frames spread over the eclipse."""
    from .hdr import load_calibrated
    pick = [rows[int(i * (len(rows) - 1) / max(n - 1, 1))] for i in range(n)] if rows else []
    rs = []
    for row in pick:
        try:
            img, _bad, meta = load_calibrated(row["path"], int(row["iso"]), float(row["exposure_s"]), cal)
        except Exception:  # noqa: BLE001
            continue
        lum = im.luminance(im.superpixel_rgb(img, meta["cfa"]))
        f = disks.fit_discs(lum, r_sun_range=(0.85 * r_prior, 1.15 * r_prior), smooth=3.0)
        if f["ok"] and f["sun"]["span_deg"] > 150:
            rs.append(f["sun"]["r"])
    return float(np.median(rs)) if rs else None


# --------------------------------------------------------------------------- geometry

def _angle_y_up(vx, vy_down) -> float:
    return math.degrees(math.atan2(-vy_down, vx))


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


# Whether the image is mirrored (a diagonal or an erecting prism) is clear from the eclipse only
# when the wrong fit is both this many times and this many degrees worse than the right one. The
# Moon crossing near the Sun's centre (a central total or annular eclipse) moves along nearly a
# straight line through it, and a mirrored straight line looks like a turned one: there the two
# fits differ by a fraction of a degree, and the gear setup's Mirrored box decides instead.
MIRROR_RATIO = 3.0
MIRROR_MIN_DEG = 2.0


def _fit_angle(use: list[dict], mirrored: bool) -> dict:
    t0 = use[0]["t_utc"]
    hours, diffs = [], []
    for p in use:
        pa = math.radians(p["pa_sky"])
        dx, dy = -math.sin(pa), math.cos(pa)          # display: east is left
        if mirrored:
            dx = -dx
        sky_ang = math.degrees(math.atan2(dy, dx))
        img_ang = _angle_y_up(*p["moon_vec"])
        diffs.append(_wrap(img_ang - sky_ang))
        hours.append((p["t_utc"] - t0).total_seconds() / 3600)
    d = np.unwrap(np.radians(diffs))
    h = np.array(hours)
    if len(use) >= 4 and np.ptp(h) > 0.5:
        b, a = np.polyfit(h, d, 1)
    else:
        a, b = float(np.mean(d)), 0.0
    res = np.degrees(d - (a + b * h))
    return {"mirrored": mirrored, "psi0_deg": float(np.degrees(a)) % 360, "drift_deg_per_h": float(np.degrees(b)),
            "rms_deg": float(np.sqrt(np.mean(res ** 2))), "t0": t0,
            "residuals_deg": [round(float(x), 2) for x in res]}


def solve_camera_angle(phases: list[dict], setup_mirrored: bool | None = None) -> dict | None:
    """Camera angle psi (deg) with image_y_up_angle = psi + sky_display_angle (mirrored or not).

    Sky display: north up, east left (as seen). Fits psi = a + b * hours, so a
    slow field rotation (imperfect polar alignment) is allowed for.

    Both ways are fitted. The better one is used when it is clearly better (MIRROR_RATIO and
    MIRROR_MIN_DEG); otherwise the gear setup's mirrored flag decides (setup_mirrored; None: no
    setup, the better fit is used). result["mirroring"] says which and how clearly.
    """
    use = [p for p in phases if p.get("moon_vec") is not None and p.get("pa_sky") is not None]
    if len(use) < 2:
        return None
    fits = {m: _fit_angle(use, m) for m in (False, True)}
    better = min(fits, key=lambda m: fits[m]["rms_deg"])
    good, bad = fits[better]["rms_deg"], fits[not better]["rms_deg"]
    clear = bad >= MIRROR_RATIO * good and bad - good >= MIRROR_MIN_DEG
    if clear:
        chosen, how = better, "measured"
    elif setup_mirrored is not None:
        chosen, how = bool(setup_mirrored), "gear setup"
    else:
        chosen, how = better, "better fit (unclear)"
    out = fits[chosen]
    out["mirroring"] = {"used": chosen, "from": how, "clear": clear, "measured": better if clear else None,
                        "setup_mirrored": setup_mirrored,
                        "rms_not_mirrored_deg": round(fits[False]["rms_deg"], 3),
                        "rms_mirrored_deg": round(fits[True]["rms_deg"], 3)}
    return out


def setup_mirrored(session_out: Path) -> bool | None:
    """The gear setup's Mirrored box (from gear.json), or None when no setup was matched."""
    from .gearcheck import read
    g = read(session_out)
    return bool(g.get("mirrored")) if g.get("setup") else None


def mirroring_text(cam: dict) -> str:
    """One line for the log: what the eclipse says about mirroring, and what was used."""
    mi = cam.get("mirroring") or {}
    fits = f"fit residual {mi.get('rms_not_mirrored_deg', 0):.2f} deg not mirrored, {mi.get('rms_mirrored_deg', 0):.2f} mirrored"
    if mi.get("from") == "measured":
        return f"the image is {'' if mi['used'] else 'not '}mirrored ({fits})"
    if mi.get("from") == "gear setup":
        return (f"the eclipse can't tell whether the image is mirrored ({fits}); the gear setup says it is"
                f"{'' if mi['used'] else ' not'}")
    return (f"the eclipse can't tell whether the image is mirrored ({fits}) and no gear setup says; "
            f"taken as {'' if mi.get('used') else 'not '}mirrored")


def _psi_at(cam: dict | None, t_utc) -> float:
    if cam is None:
        return 0.0
    return cam["psi0_deg"] + cam["drift_deg_per_h"] * (t_utc - cam["t0"]).total_seconds() / 3600


def display_matrix(cam: dict | None, t_utc, mode: str, q_deg: float) -> np.ndarray:
    """2x2 matrix taking image vectors (x right, y down) to output vectors (x right, y down)."""
    f = np.diag([1.0, -1.0])                                   # y down <-> y up
    if mode == "camera" or cam is None:
        return np.eye(2)
    psi = math.radians(_psi_at(cam, t_utc))
    rot = lambda a: np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])  # noqa: E731
    to_sky = rot(-psi)                                          # image(y up) -> sky display
    if cam["mirrored"]:
        to_sky = np.diag([-1.0, 1.0]) @ to_sky
    extra = rot(-math.radians(q_deg)) if mode == "zenith" else np.eye(2)
    return f @ extra @ to_sky @ f


# --------------------------------------------------------------------------- clock

def solve_clock(phases: list[dict], site: dict, offset0: dt.timedelta, span_s: float = 240.0) -> tuple[dt.timedelta, float]:
    """Refine camera offset so the measured Sun-Moon separations match the ephemeris.

    Robust: phases far off at the starting offset (a wrong Moon fit) are left
    out, and the rest are combined with a Huber loss, so one bad fit cannot
    drag the clock (a squared loss let a single 0.06-radius outlier move it 15 s).
    """
    use = [p for p in phases if p.get("sep_rs") is not None]
    if len(use) < 3:
        return offset0, float("nan")

    def resid(ds):
        off = offset0 + dt.timedelta(seconds=ds)
        e = []
        for p in use:
            c = ephem.circumstances(_as_utc(p["cam_time"], off), site["lat"], site["lon"], site["h"])
            e.append(p["sep_rs"] - c["sep_deg"] / c["sd_sun_deg"])
        return np.array(e)

    # outliers: residual far beyond the others' spread at the best coarse offset
    grid = np.arange(-span_s, span_s + 1, 5.0)
    med_abs = [float(np.median(np.abs(resid(g)))) for g in grid]
    g0 = float(grid[int(np.argmin(med_abs))])
    r0 = resid(g0)
    mad = 1.4826 * float(np.median(np.abs(r0 - np.median(r0)))) + 1e-4
    keep = np.abs(r0 - np.median(r0)) < max(5 * mad, 0.02)
    for p, k in zip(use, keep, strict=True):
        p["clock_outlier"] = not bool(k)
    use = [p for p, k in zip(use, keep, strict=True) if k]
    if len(use) < 3:
        return offset0, float("nan")
    delta = 0.01

    def cost(ds):
        r = np.abs(resid(ds))
        return float(np.mean(np.where(r < delta, 0.5 * r * r, delta * (r - 0.5 * delta))))

    costs = [cost(g) for g in grid]
    g0 = float(grid[int(np.argmin(costs))])
    fine = np.arange(g0 - 6, g0 + 6.01, 0.5)
    cf = [cost(g) for g in fine]
    i = int(np.argmin(cf))
    best = float(fine[i])
    if 0 < i < len(fine) - 1:                                   # parabolic refinement
        y0, y1, y2 = cf[i - 1], cf[i], cf[i + 1]
        den = y0 - 2 * y1 + y2
        if den > 0:
            best += 0.5 * 0.5 * (y0 - y2) / den
    rms = float(np.sqrt(np.mean(resid(best) ** 2)))
    return offset0 + dt.timedelta(seconds=best), rms


# --------------------------------------------------------------------------- rendering

def _least_sun(rows: list[dict]):
    """Camera time when the frames show the least Sun (greatest eclipse, partial only):
    vertex of a parabola through the lit area of the darkest frames."""
    pts = [(r["_cam"], _f(r.get("lit_area"), float("nan"))) for r in rows]
    pts = [(t, a) for t, a in pts if a == a and a > 0]
    if len(pts) < 5:
        return None
    t0 = pts[0][0]
    t = np.array([(x - t0).total_seconds() for x, _ in pts])
    a = np.array([y for _, y in pts])
    k = int(np.argmin(a))
    sel = np.abs(t - t[k]) <= max(1800.0, 0.25 * np.ptp(t))
    if sel.sum() >= 5:
        c = np.polyfit(t[sel], a[sel], 2)
        if c[0] > 0:
            tv = float(np.clip(-c[1] / (2 * c[0]), t[sel].min(), t[sel].max()))
            return t0 + dt.timedelta(seconds=tv)
    return pts[k][0]


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def _phase_image(stack: np.ndarray, fit: dict, colour: str) -> np.ndarray:
    """Display-ready RGB (0..1) of one phase: limb-darkened disc, Moon black, sky black."""
    lum = im.luminance(stack)
    s, m = fit["sun"], fit.get("moon")
    h, w = lum.shape
    yy, xx = np.indices((h, w), dtype=np.float32)
    ds = np.hypot(xx - s["cx"], yy - s["cy"])
    alpha = np.clip(s["r"] - ds + 0.5, 0, 1)
    if m is not None:
        dm = np.hypot(xx - m["cx"], yy - m["cy"])
        alpha *= np.clip(dm - m["r"] + 0.5, 0, 1)
    sky = float(np.median(lum[ds > 1.05 * s["r"]])) if (ds > 1.05 * s["r"]).any() else 0.0
    core = (ds < 0.5 * s["r"]) & (alpha > 0.99)
    if not core.any():
        core = alpha > 0.99
    centre = float(np.percentile(lum[core], 90)) - sky if core.any() else 1.0
    x = np.clip((lum - sky) / max(centre, 1e-12), 0, 1.2) * 0.95
    y = np.clip(x, 0, 1) ** (1 / 2.2) * alpha
    tint = np.array(COLOURS.get(colour, COLOURS["orange"]), np.float32)
    return (y[..., None] * tint).astype(np.float32)


def _place(canvas: np.ndarray, img: np.ndarray, centre_src, centre_dst, mat: np.ndarray, scale: float) -> None:
    """Warp img (rotated/mirrored by mat, scaled) so centre_src lands on centre_dst; lighten-blend."""
    a = mat * scale
    t = np.array(centre_dst, np.float64) - a @ np.array(centre_src, np.float64)
    m = np.hstack([a, t[:, None]]).astype(np.float32)
    src = img
    if scale < 0.8:                                             # avoid aliasing when shrinking
        src = cv2.GaussianBlur(img, (0, 0), 0.45 / scale)
    out = cv2.warpAffine(src, m, (canvas.shape[1], canvas.shape[0]), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    np.maximum(canvas, out, out=canvas)


def _label(canvas, text, xy, size_px):
    scale = size_px / 30.0
    th = max(1, int(round(scale * 1.6)))
    (tw, tht), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, th)
    org = (int(xy[0] - tw / 2), int(xy[1] + tht / 2))
    img8 = np.zeros(canvas.shape[:2], np.uint8)
    cv2.putText(img8, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, 255, th, cv2.LINE_AA)
    a = img8.astype(np.float32) / 255 * 0.55
    np.maximum(canvas, a[..., None] * np.ones(3, np.float32), out=canvas)


def _sky_positions(times, site, gaps_px, body: str = "sun") -> tuple[np.ndarray, dict]:
    """Canvas positions along the Sun's (or the Moon's) real track (evenly spaced, given gaps)."""
    t_first, t_last = times[0], times[-1]
    n = max(30, int((t_last - t_first).total_seconds() / 60) + 1)
    dense_t = [t_first + (t_last - t_first) * k / (n - 1) for k in range(n)]
    if body == "moon":
        altaz = [ephem.moon_sky(t, site["lat"], site["lon"], site["h"]) for t in dense_t]
        alt = np.array([c["alt"] for c in altaz])
        az = np.array([c["az"] for c in altaz])
    else:
        altaz = [ephem.circumstances(t, site["lat"], site["lon"], site["h"]) for t in dense_t]
        alt = np.array([c["sun_alt"] for c in altaz])
        az = np.array([c["sun_az"] for c in altaz])
    mid = len(alt) // 2
    x = (az - az[mid]) * math.cos(math.radians(alt[mid]))     # facing the Sun: west (larger azimuth) right
    y = alt - alt[mid]
    seg = np.hypot(np.diff(x), np.diff(y))
    s = np.concatenate([[0], np.cumsum(seg)])
    total_px = float(np.sum(gaps_px))
    k = total_px / max(s[-1], 1e-9)                              # px per degree of the (compressed) track
    targets = np.concatenate([[0], np.cumsum(gaps_px)]) / k
    px = np.interp(targets, s, x) * k
    py = -np.interp(targets, s, y) * k                          # image y down
    info = {"track_deg": float(s[-1]), "alt_range": [float(alt.min()), float(alt.max())],
            "az_range": [float(az.min()), float(az.max())], "compression": float(k)}
    return np.column_stack([px, py]), info


# --------------------------------------------------------------------------- driver

def _eclipse_timeline(cs, partial, rep, rows, session_out, site, totality):
    """Step 1: the eclipse type, the camera clock and the eclipse's timeline (contacts, segments)."""
    # ---- 1. eclipse type, clock and the eclipse's timeline
    summ = {}
    try:
        summ = json.loads((session_out / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    etype = summ.get("eclipse_type") or ("total" if totality else "partial")
    centre_rows = totality if etype == "total" else sorted(
        (r for r in rows if r.get("cls") == "annular" and r["_cam"] is not None), key=lambda r: r["_cam"])
    ring_rep = None
    if etype == "annular" and resolve_ring(session_out) is not None:
        try:
            ring_rep = json.loads((resolve_ring(session_out) / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ring_rep = None
    # camera time of the eclipse's middle: totality's middle, the ring stage's greatest
    # eclipse, the annular frames' middle, or (partial only) when the frames show least Sun
    cam_mid, mid_note = None, ""
    if etype == "annular" and ring_rep and (ring_rep.get("camera_times") or {}).get("greatest"):
        cam_mid, mid_note = _cam_time(ring_rep["camera_times"]["greatest"]), "from the ring of fire's greatest eclipse"
    elif centre_rows:
        cam_mid = centre_rows[0]["_cam"] + (centre_rows[-1]["_cam"] - centre_rows[0]["_cam"]) / 2
        mid_note = f"from the {'totality' if etype == 'total' else 'annularity'} frames"
    elif etype == "partial":
        cam_mid = _least_sun(partial)
        mid_note = "from when the frames show the least Sun (partial eclipse)"
    contacts, lc, offset, clock_note, clock_span = {}, None, None, "", 240.0
    site_ignored = None
    if site:
        day = (cam_mid or partial[len(partial) // 2]["_cam"]).date()
        start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=14)
        lc = ephem.local_circumstances(start, site["lat"], site["lon"], site["h"], hours=52)
        contacts = {k: lc[k] for k in ("C1", "C2", "C3", "C4")}
        if etype in ("total", "annular") and lc["type"] != etype:
            # Totality or a ring of fire can't be photographed where it didn't happen: the site (often
            # home, with the trip to the eclipse not set) is wrong. Its clock fit, contacts, Moon
            # positions and sky orientation would all be wrong too, so go on as with no site.
            rep.warning(f"composite: the frames show a {etype} eclipse, but at the observing site "
                        f"({site['lat']:.3f}, {site['lon']:.3f}) it was {lc['type'] or 'not seen'}: the site is "
                        "probably not where you shot, so it is not used (camera times, the camera's view). "
                        "Set the real site in AstroProc's Site tab and pick it for the run (--site-name).")
            site_ignored = {"lat": site["lat"], "lon": site["lon"], "type_at_site": lc["type"]}
            site, lc, contacts = None, None, {}
        elif lc["type"] and lc["type"] != etype:
            rep.warning(f"composite: the frames were sorted as a {etype} eclipse, but at the site it is {lc['type']}")
    if site:
        if lc["max"] and cam_mid is not None:
            t_mid_true = (lc["C2"] + (lc["C3"] - lc["C2"]) / 2) if (etype == "total" and lc["C2"] and lc["C3"]) \
                else lc["max"]
            offset = cam_mid - t_mid_true.replace(tzinfo=None)
            clock_note = mid_note
            if etype == "partial":
                clock_span = 900.0                                   # a rough start: search wider
        elif cs.get("camera_utc_offset_hours") is not None:
            offset = dt.timedelta(hours=float(cs["camera_utc_offset_hours"]))
            clock_note = "from composite.camera_utc_offset_hours"
        if cs.get("camera_utc_offset_hours") is not None and offset is not None and lc["max"]:
            # a stated clock zone wins over the guess (it is only refined below)
            offset_h = dt.timedelta(hours=float(cs["camera_utc_offset_hours"]))
            if abs((offset - offset_h).total_seconds()) > 1800:
                offset, clock_note = offset_h, "from composite.camera_utc_offset_hours"
        if offset is None or not lc["max"]:
            rep.warning("composite: no eclipse at this site on this day, or no frames to set the camera clock; "
                        "set composite.camera_utc_offset_hours; continuing without the ephemeris")
            site = None
    if site:
        t_c1, t_c4, t_max = lc["C1"], lc["C4"], lc["max"]
        t_c2, t_c3 = (lc["C2"], lc["C3"]) if etype != "partial" and lc["C2"] else (t_max, t_max)
        to_cam = lambda t: t.replace(tzinfo=None) + offset          # noqa: E731
        seg_before = (to_cam(t_c1), to_cam(t_c2))
        seg_after = (to_cam(t_c3), to_cam(t_c4))
    else:
        t_lo, t_hi = partial[0]["_cam"], partial[-1]["_cam"]
        if centre_rows:
            seg_before, seg_after = (t_lo, centre_rows[0]["_cam"]), (centre_rows[-1]["_cam"], t_hi)
        else:
            mid = cam_mid if cam_mid and t_lo < cam_mid < t_hi else t_lo + (t_hi - t_lo) / 2
            seg_before, seg_after = (t_lo, mid), (mid, t_hi)
    return clock_note, clock_span, contacts, etype, lc, offset, ring_rep, seg_after, seg_before, site, site_ignored, summ


def _target_groups(cs, etype, partial, rep, seg_after, seg_before):
    """Step 2: the phases' target times (camera clock) and the frames grouped round them."""
    from .hdr import _f
    # ---- 2. target times (camera clock)
    n = int(cs["phases"])
    nb, na = n // 2, n - n // 2
    f0, f1 = cs["sample_points"]
    partial_centre = etype == "partial" and cs["centre"] != "none"
    fb, fa = np.linspace(f0, f1, nb), np.linspace(1 - f1, 1 - f0, na)
    if partial_centre:                       # greatest eclipse is the centre: phases evenly up to it
        fb, fa = np.linspace(f0, 1, nb + 1)[:-1], np.linspace(0, 1 - f0, na + 1)[1:]
    targets = [seg_before[0] + (seg_before[1] - seg_before[0]) * f for f in fb] + \
              [seg_after[0] + (seg_after[1] - seg_after[0]) * f for f in fa]
    if partial_centre:
        targets.append(seg_before[1])        # index n: greatest eclipse
    cam_lo, cam_hi = partial[0]["_cam"], partial[-1]["_cam"]
    targets = [min(max(t, cam_lo), cam_hi) for t in targets]
    groups, widened = [], 0
    for t in targets:
        near = sorted(partial, key=lambda r: abs((r["_cam"] - t).total_seconds()))
        win_s, nmax = float(cs["stack_window_s"]), int(cs["max_frames"])
        snr = [_f(r.get("peak_snr"), float("nan")) for r in near[:nmax]]
        snr = [x for x in snr if not math.isnan(x)]
        if snr and float(np.median(snr)) < 10:                # thin cloud: stack more frames
            win_s, nmax = win_s * 2.5, int(nmax * 2.5)
            widened += 1
        win = dt.timedelta(seconds=win_s / 2)
        g = [r for r in near if abs(r["_cam"] - t) <= win][:nmax]
        if len(g) < 2:
            # too few frames in the window: the nearest few, but only those within twice the window
            # of the nearest one (a burst, or one frame shot alone), never frames minutes apart,
            # whose Moons differ (stacked, the crescent smears and the Moon's edge isn't found)
            g = [r for r in near[:3] if abs(r["_cam"] - near[0]["_cam"]) <= 2 * win]
        if any({r["path"] for r in g} == {r["path"] for r in h} for h in groups):
            g = []                                              # the same burst as an earlier phase: once only
        groups.append(g)
    if partial_centre:                       # a phase from the same frames as the centre is left out
        centre_set = {r["path"] for r in groups[-1]}
        for i in range(len(groups) - 1):
            if {r["path"] for r in groups[i]} & centre_set:
                groups[i] = []
    if widened:
        rep.info(f"{widened} phase(s) fall in faint stretches (thin cloud?); stacking more frames there")
    return groups, n, nb


def _stack_phases(cal, cs, groups, lc, offset, partial, rep, site, summ):
    """Step 3: the Sun's radius, then each phase stacked and its Sun and Moon fitted."""
    # ---- 3. the Sun's radius, then stack each phase
    r_moon_full = (summ.get("plate_scale") or {}).get("moon_radius_px")
    ratio_ms = None
    if site:
        cmid = ephem.circumstances(lc["max"], site["lat"], site["lon"], site["h"])
        ratio_ms = cmid["sd_moon_umbral_deg"] / cmid["sd_sun_deg"]
    r_sun_full = (summ.get("plate_scale") or {}).get("sun_radius_px")     # measured in the inventory
    r_prior = (float(r_moon_full) / (ratio_ms or 1.05) / 2) if r_moon_full else (
        float(r_sun_full) / 2 if r_sun_full else min(int(partial[0].get("height", 0) or 3000), 3000) / 7)
    r_sun = _measure_radius(partial, cal, r_prior) or r_prior
    rep.info(f"the Sun's radius: {r_sun * 2:.1f} px (full resolution)")
    half = int(math.ceil(1.12 * r_sun))
    jobs = []
    for i, g in enumerate(groups):
        if not g:
            continue
        mr = None
        if site:
            c = ephem.circumstances(_as_utc(g[0]["_cam"], offset), site["lat"], site["lon"], site["h"])
            mr = c["sd_moon_deg"] / c["sd_sun_deg"]
        jobs.append((i, g, cal, r_sun, mr, half))
    workers = int(cs.get("workers") or 0) or max(1, min(4, (os.cpu_count() or 2) - 1))
    results = []
    with worker_pool(max_workers=workers) as pool:
        for k, res in enumerate(pool.map(_stack_phase, jobs)):
            results.append(res)
            rep.progress(k + 1, len(jobs), f"phase {k + 1}: {len(res.get('frames') or [])} frames stacked"
                         + ("" if res["ok"] else " (discs not found)"), every_s=0)
    phases = []
    for res in results:
        if not res["ok"]:
            rep.warning(f"phase {res['idx'] + 1}: no usable frames near the chosen time; skipped")
            continue
        fit = res["fit"]
        if site and fit.get("moon"):
            # a Moon edge far from where the ephemeris puts it is noise on a nearly full disc
            c = ephem.circumstances(_as_utc(res["cam_time"], offset), site["lat"], site["lon"], site["h"])
            s_, m_ = fit["sun"], fit["moon"]
            sep = math.hypot(m_["cx"] - s_["cx"], m_["cy"] - s_["cy"]) / s_["r"]
            if abs(sep - c["sep_deg"] / c["sd_sun_deg"]) > 0.08:
                rep.info(f"phase {res['idx'] + 1}: Moon edge fit disagrees with the ephemeris; ignored")
                fit["moon"] = None
        s, m = fit["sun"], fit.get("moon")
        p = {"idx": res["idx"], "cam_time": res["cam_time"], "frames": res["frames"], "fit": fit, "stack": res["stack"],
             "moon_vec": (m["cx"] - s["cx"], m["cy"] - s["cy"]) if m else None,
             "sep_rs": (math.hypot(m["cx"] - s["cx"], m["cy"] - s["cy"]) / s["r"]) if m else None}
        phases.append(p)
    return phases, r_sun, ratio_ms


def _clock_and_angle(clock_note, clock_span, cs, offset, phases, rep, session_out, site):
    """Step 4: the clock refined from the Moon's positions, and the camera angle solved."""
    # ---- 4. refine the clock, solve the camera angle
    clock = {}
    if site:
        offset1, rms = solve_clock(phases, site, offset, span_s=clock_span)
        tz_h = round((offset1.total_seconds()) / 3600)
        clock = {"camera_minus_utc_s": round(offset1.total_seconds(), 1), "assumed_zone_hours": tz_h,
                 "camera_clock_error_s": round(offset1.total_seconds() - tz_h * 3600, 1),
                 "refined_by_s": round((offset1 - offset).total_seconds(), 1),
                 "separation_rms_sun_radii": None if math.isnan(rms) else round(rms, 4), "source": clock_note}
        offset = offset1
        err = clock["camera_clock_error_s"]
        rep.info(f"camera clock: {abs(err) // 60:.0f} min {abs(err) % 60:.0f} s {'fast' if err > 0 else 'slow'} "
                 f"(UTC{tz_h:+d} zone assumed)")
        for p in phases:
            p["t_utc"] = _as_utc(p["cam_time"], offset)
            c = ephem.circumstances(p["t_utc"], site["lat"], site["lon"], site["h"])
            p.update(pa_sky=c["pa_deg"], q=c["parallactic_deg"], alt=c["sun_alt"], az=c["sun_az"],
                     sep_model=c["sep_deg"] / c["sd_sun_deg"])
    bad = [p for p in phases if p.get("clock_outlier")]
    for p in bad:                       # a wrong Moon fit: show the photo's own dark Moon, not a fitted disc
        p["fit"]["moon"] = None
        p["moon_vec"] = None
    if bad:
        rep.info(f"{len(bad)} phase(s) with a doubtful Moon fit; their Moon is shown as photographed")
    cam = solve_camera_angle(phases, setup_mirrored(session_out)) if site else None
    mode = cs["orientation"] if cam else "camera"
    if site and cam is None:
        rep.warning("composite: too few phases show the Moon to find the camera's angle; using the camera's view")
    if cam:
        rep.info(f"camera angle on the sky {cam['psi0_deg']:.1f} deg"
                 f"{' (mirrored)' if cam['mirrored'] else ''}, drift {cam['drift_deg_per_h']:+.2f} deg/h, "
                 f"fit residual {cam['rms_deg']:.2f} deg")
        rep.info("composite: " + mirroring_text(cam))
    return cam, clock, mode, offset


def _centre_image(cam, clock, contacts, cs, etype, mode, n, offset, phases, ratio_ms, rep, ring_rep, session_out,
                  site):
    """Step 6: the centre image: the HDR corona (total), the ring of fire (annular) or greatest eclipse
    (partial)."""
    # ---- 6. the centre: HDR corona (total), ring of fire (annular), greatest eclipse (partial)
    corona = None
    hdr_dir = resolve_hdr(session_out)
    want_centre = cs["centre"] in ("auto", "corona")
    if want_centre and etype == "total" and hdr_dir is not None:
        try:
            hrep = json.loads((hdr_dir / "report.json").read_text(encoding="utf-8"))
            geo = hrep["geometry"]
            crop = hrep.get("outputs", {}).get("crop") or [0, 0, 0, 0]
            img = cv2.imread(str(hdr_dir / "corona_natural_black-moon.tif"), cv2.IMREAD_UNCHANGED)
            if img is None:
                raise OSError("corona_natural_black-moon.tif not found")
            img = img[..., ::-1].astype(np.float32) / 65535.0
            cx, cy = geo["moon_mid"][0] - crop[2], geo["moon_mid"][1] - crop[0]
            r_sun_cor = geo["r_moon"] / (ratio_ms or 1.05)
            t_mid = (contacts["C2"] + (contacts["C3"] - contacts["C2"]) / 2) if site else None
            q_mid = ephem.circumstances(t_mid, site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
            # soft circular edge, so the corona fades out instead of ending in a rectangle
            fade_r = float(cs["corona_clearance"]) * r_sun_cor
            yy_, xx_ = np.indices(img.shape[:2], dtype=np.float32)
            rr_ = np.hypot(xx_ - cx, yy_ - cy) / fade_r
            img *= np.clip((1.0 - rr_) / 0.25, 0, 1)[..., None] ** 1.5
            del yy_, xx_, rr_
            corona = {"img": img, "centre": (cx, cy), "r_sun": r_sun_cor, "kind": "corona", "label": None,
                      "mat": display_matrix(cam, t_mid, mode, q_mid), "t_utc": t_mid}
        except (OSError, KeyError, ValueError, TypeError) as e:
            rep.warning(f"composite: HDR corona not usable ({e}); leaving the centre empty")
    elif want_centre and etype == "total":
        rep.warning("composite: no HDR result found; run the hdr stage for the corona in the centre")
    elif want_centre and etype == "annular":
        rdir = resolve_ring(session_out)
        try:
            if ring_rep is None or rdir is None:
                raise OSError("no ring stage result (run the hdr stage)")
            img = cv2.imread(str(rdir / "ring_natural.tif"), cv2.IMREAD_UNCHANGED)
            if img is None:
                raise OSError("ring_natural.tif not found")
            img = img[..., ::-1].astype(np.float32) / 65535.0
            g = ring_rep["geometry"]
            t_cam = _cam_time(ring_rep["ring"]["cam_time"])
            t_r = _as_utc(t_cam, offset) if site else None
            q_r = ephem.circumstances(t_r, site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
            lab = ((t_r + dt.timedelta(hours=clock.get("assumed_zone_hours", 0))) if site else t_cam).strftime("%H:%M")
            corona = {"img": img, "centre": (g["sun"][0], g["sun"][1]), "r_sun": g["sun"][2], "kind": "ring",
                      "label": lab, "mat": display_matrix(cam, t_r, mode, q_r), "t_utc": t_r}
        except (OSError, KeyError, ValueError, TypeError) as e:
            rep.warning(f"composite: ring of fire not usable ({e}); leaving the centre empty")
    elif want_centre and etype == "partial":
        mx = [p for p in phases if p["idx"] == n]
        if mx:
            p = mx[0]
            phases.remove(p)
            corona = {"img": p["img"], "centre": (p["fit"]["sun"]["cx"], p["fit"]["sun"]["cy"]),
                      "r_sun": p["fit"]["sun"]["r"], "kind": "greatest", "label": p["label"], "mat": p["mat"],
                      "t_utc": p.get("t_utc"), "phase": p}
    return corona


def _layouts(R, corona, cs, nb, out, phases, rep, site):
    """Step 7: the layouts (arc, grid and the others chosen)."""
    # ---- 7. layouts
    from .render import write_jpeg, write_tiff16
    before = [p for p in phases if p["idx"] < nb]
    after = [p for p in phases if p["idx"] >= nb]
    elems = before + ([{"corona": True}] if corona else []) + after
    gap = 2 * R * float(cs["spacing"])
    clear = R * float(cs["corona_clearance"]) + R * float(cs["spacing"])
    files = []
    layouts_done = {}
    for layout in cs["layouts"]:
        if layout == "sky" and not site:
            rep.warning("composite: the sky layout needs the observing site; skipped")
            continue
        gaps = []
        big = corona is not None and corona["kind"] == "corona"     # only the corona needs extra room
        for a, b in zip(elems[:-1], elems[1:], strict=True):
            gaps.append(clear if big and (a.get("corona") or b.get("corona")) else gap)
        if layout == "sky":
            times = [e["t_utc"] if not e.get("corona") else corona["t_utc"] for e in elems]
            pos, track = _sky_positions(times, site, gaps)
            layouts_done["sky"] = track
        else:
            ring = [e for e in elems if not e.get("corona")]
            rho = max(float(cs["arc_radius"]) * R, (len(ring) - 1) * gap / math.radians(300))
            dth = gap / rho
            span = dth * (len(ring) - 1)
            ang = [math.pi / 2 + span / 2 - k * dth for k in range(len(ring))]
            pts = iter([(rho * math.cos(a), -rho * math.sin(a)) for a in ang])
            pos = np.array([(0.0, 0.0) if e.get("corona") else next(pts) for e in elems])
            radial = iter([(math.cos(a), -math.sin(a)) for a in ang])
            layouts_done["arc"] = {"radius_sun_radii": rho / R}
        # label positions: below each sun on the track; outside the ring on the arc
        label_xy = []
        for e, (x, y) in zip(elems, pos, strict=True):
            if e.get("corona"):
                label_xy.append(None if not corona.get("label") else
                                ((x, y + 1.3 * R) if layout == "sky" else (x, y + 1.35 * R)))
            elif layout == "arc":
                ux, uy = next(radial)
                label_xy.append((x + ux * 1.55 * R, y + uy * 1.55 * R))
            else:
                label_xy.append((x, y + 1.3 * R))
        ext = []
        for e, (x, y), lxy in zip(elems, pos, label_xy, strict=True):
            rr = (float(cs["corona_clearance"]) + 0.1 if e.get("corona") and big else 1.15) * R
            box = [x - rr, y - rr, x + rr, y + rr]
            if cs["labels"] and lxy is not None:
                box = [min(box[0], lxy[0] - 0.7 * R), min(box[1], lxy[1] - 0.3 * R),
                       max(box[2], lxy[0] + 0.7 * R), max(box[3], lxy[1] + 0.3 * R)]
            ext.append(box)
        ext = np.array(ext)
        margin = 0.6 * R
        x0, y0 = ext[:, 0].min() - margin, ext[:, 1].min() - margin
        wpx, hpx = int(math.ceil(ext[:, 2].max() + margin - x0)), int(math.ceil(ext[:, 3].max() + margin - y0))
        canvas = np.zeros((hpx, wpx, 3), np.float32)
        for e, (x, y), lxy in zip(elems, pos, label_xy, strict=True):
            dst = (x - x0, y - y0)
            if e.get("corona"):
                _place(canvas, corona["img"], corona["centre"], dst, corona["mat"], R / corona["r_sun"])
                if cs["labels"] and lxy is not None:
                    _label(canvas, corona["label"], (lxy[0] - x0, lxy[1] - y0), 0.32 * R)
            else:
                sc = R / e["fit"]["sun"]["r"]
                _place(canvas, e["img"], (e["fit"]["sun"]["cx"], e["fit"]["sun"]["cy"]), dst, e["mat"], sc)
                if cs["labels"]:
                    _label(canvas, e["label"], (lxy[0] - x0, lxy[1] - y0), 0.32 * R)
        base = out / f"phases_{layout}"
        files.append(write_tiff16(base.with_suffix(".tif"), canvas))
        files.append(write_jpeg(base.with_suffix(".jpg"), canvas, cs["jpeg_quality"]))
        rep.info(f"{layout} layout: {len(elems)} images, {wpx} x {hpx} px")
    return files, layouts_done


def run_composite(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    from .hdr import read_rows
    rep = reporter or Reporter("eclipseproc")
    cs, gen = settings["composite"], settings["general"]
    out = session_out / "composite"
    (out / "phases").mkdir(parents=True, exist_ok=True)
    rows = read_rows(session_out / "manifest.csv")
    for r in rows:
        r["_cam"] = _cam_time(r.get("timestamp", ""))
    partial = sorted((r for r in rows if r.get("cls") == "partial" and r["_cam"] is not None), key=lambda r: r["_cam"])
    totality = sorted((r for r in rows if r.get("cls") == "totality" and r["_cam"] is not None), key=lambda r: r["_cam"])
    if len(partial) < 4:
        rep.warning("composite: fewer than 4 partial-phase frames with timestamps; nothing to do")
        return {"status": "nothing"}
    cal_dir = resolve_calibration(session_out)
    if cal_dir is None:
        rep.error("composite: no calibration; run the calibrate stage first")
        return {"status": "error"}
    cal = (cal_dir, settings["calibrate"]["flat_iso_match"], float(settings["hdr"]["min_flat"]),
           settings["calibrate"]["dark_exposure_tolerance"])
    site = None
    if gen.get("site_lat") is not None and gen.get("site_lon") is not None:
        site = {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]), "h": float(gen.get("site_height_m") or 0.0)}
    else:
        rep.warning("composite: no observing site set (general.site_lat / site_lon); the Sun's sky track, "
                    "the camera clock check and zenith-up orientation are not available")

    (clock_note, clock_span, contacts, etype, lc, offset, ring_rep, seg_after, seg_before, site, site_ignored,
     summ) = _eclipse_timeline(cs, partial, rep, rows, session_out, site, totality)

    groups, n, nb = _target_groups(cs, etype, partial, rep, seg_after, seg_before)

    phases, r_sun, ratio_ms = _stack_phases(cal, cs, groups, lc, offset, partial, rep, site, summ)
    if not phases:
        rep.error("composite: no phase could be measured")
        return {"status": "error"}

    cam, clock, mode, offset = _clock_and_angle(clock_note, clock_span, cs, offset, phases, rep, session_out, site)

    # ---- 5. images of each phase, oriented
    colour = cs["colour"]
    R = float(cs["disk_radius_px"])
    tz_h = clock.get("assumed_zone_hours", 0)
    local = lambda p: (p["t_utc"] + dt.timedelta(hours=tz_h)) if site else p["cam_time"]   # noqa: E731
    for p in phases:
        p["img"] = _phase_image(p["stack"], p["fit"], colour)
        p["mat"] = display_matrix(cam, p.get("t_utc"), mode, p.get("q", 0.0))
        p["label"] = local(p).strftime("%H:%M")
        hh = p["img"].shape[0] // 2
        o = np.zeros_like(p["img"])
        _place(o, p["img"], (p["fit"]["sun"]["cx"], p["fit"]["sun"]["cy"]), (hh, hh), p["mat"], 1.0)
        from .render import write_jpeg, write_tiff16
        base = out / "phases" / f"phase_{p['idx'] + 1:02d}_{local(p).strftime('%H%M%S')}"
        write_tiff16(base.with_suffix(".tif"), o)
        write_jpeg(base.with_suffix(".jpg"), o, cs["jpeg_quality"])
        p["file"] = str(base.with_suffix(".tif"))

    corona = _centre_image(cam, clock, contacts, cs, etype, mode, n, offset, phases, ratio_ms, rep, ring_rep,
                           session_out, site)

    files, layouts_done = _layouts(R, corona, cs, nb, out, phases, rep, site)

    # ---- 8. report
    def ph(p):
        f = p["fit"]
        d = {"phase": p["idx"] + 1, "frames": p["frames"], "camera_time": p["cam_time"].isoformat(timespec="seconds"),
             "local_time": local(p).isoformat(timespec="seconds"), "file": p.get("file"),
             "sun_px": [round(f["sun"]["cx"], 2), round(f["sun"]["cy"], 2), round(f["sun"]["r"], 2)],
             "moon_px": [round(f["moon"]["cx"], 2), round(f["moon"]["cy"], 2), round(f["moon"]["r"], 2)] if f.get("moon") else None,
             "lit_snr": round(f.get("lit_snr", 0), 1), "clock_outlier": bool(p.get("clock_outlier", False))}
        if site:
            d.update(utc=p["t_utc"].isoformat(timespec="seconds"), sun_alt=round(p["alt"], 2), sun_az=round(p["az"], 2),
                     separation_measured=None if p["sep_rs"] is None else round(p["sep_rs"], 4),
                     separation_ephemeris=round(p["sep_model"], 4), position_angle_sky=round(p["pa_sky"], 2),
                     parallactic_angle=round(p["q"], 2))
        return d

    if corona is not None and corona.get("phase"):
        phases = sorted(phases + [corona["phase"]], key=lambda p: p["idx"])   # greatest eclipse: listed too
    report = {"status": "ok", "eclipse_type": etype, "centre": None if corona is None else corona["kind"],
              "phases": [ph(p) for p in phases], "sun_radius_px_full": round(r_sun * 2, 2),
              "site": site, "site_ignored": site_ignored, "clock": clock, "orientation": mode,
              "contacts_utc": {k: (v.isoformat(timespec="seconds") if v else None) for k, v in contacts.items()},
              "greatest_eclipse": None if not lc or not lc["max"] else
              {"utc": lc["max"].isoformat(timespec="seconds"), "magnitude": round(lc["magnitude"], 4),
               "obscuration": round(lc["obscuration"], 4)},
              "camera_angle": None if cam is None else {**{k: v for k, v in cam.items() if k != "t0"},
                                                       "t0": cam["t0"].isoformat()},
              "layouts": layouts_done, "images": files}
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report
