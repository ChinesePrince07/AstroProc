"""Stage 1: inventory and triage.

Scans a folder of camera files, measures every raw frame, sorts frames into
classes, finds the totality exposure runs (HDR series), checks which calibration frames match
which lights, and writes:

  manifest.csv          one row per raw frame (edit the `cls` column to override)
  summary.json          machine-readable summary for a wrapper program
  contact_sheets/*.jpg  labelled thumbnails per class, for visual checking

Classes: bias, dark, flat, partial, contact (diamond ring / Baily's beads),
totality (total eclipse), annular (ring of fire), lunar, other (light frames from
another outing in the same folder: set aside), error.

The eclipse type (total, annular or partial only) comes from
general.eclipse_type if set, else from the observing site (ephemeris), else
from the frames: a bright ring around the Moon whose outside edge is as hard as
its inside (the Sun's limb) is the ring of fire; one that fades outward is the
corona.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict
from concurrent.futures import as_completed
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from astrocore import inventory as _core_inventory

from .frames import JPEG_EXTS, RAW_EXTS, Frame, process_file
from .sessions import session_kind
from .workers import pool as worker_pool

LIGHT_CLASSES = ("partial", "contact", "totality", "annular", "lunar")
CLASS_ORDER = ("totality", "annular", "contact", "partial", "lunar", "flat", "dark", "bias", "other", "error")
CENTRE_CLASS = {"total": "totality", "annular": "annular"}
RING_EDGE_ANNULAR = 0.5     # outer/inner edge steepness above this: ring of fire, below: corona


@dataclass
class InventoryConfig:
    source: Path
    out: Path
    workers: int = max(1, (os.cpu_count() or 2) - 1)
    bias_max_exposure: float = 1 / 2000   # dark-type frames this short are bias
    max_run_gap: float = 5.0              # s between frames in one exposure run
    contact_pad: float = 10.0             # s inside each end of totality = contact
    contact_margin: float = 20.0          # s outside each end of totality = contact
    sheets: bool = True
    folder_hints: bool = True             # trust "bias"/"dark"/"flat" in folder names
    eclipse_type: str = "auto"            # "auto", "total", "annular" or "partial"
    site: tuple | None = None             # (lat, lon, height_m) for the ephemeris, if known
    kind: str = "solar"                   # "solar" or "lunar" (from the session)
    reporter: object = None               # events.Reporter; a human one is made if None

    @classmethod
    def from_settings(cls, source: Path, out: Path, settings: dict, reporter=None) -> "InventoryConfig":
        g, inv = settings["general"], settings["inventory"]
        return cls(source=Path(source), out=Path(out),
                   workers=g["workers"] or max(1, (os.cpu_count() or 2) - 1),
                   bias_max_exposure=inv["bias_max_exposure"], max_run_gap=inv["max_run_gap"],
                   contact_pad=inv["contact_pad"], contact_margin=inv["contact_margin"],
                   sheets=inv["contact_sheets"], folder_hints=inv["folder_hints"],
                   eclipse_type=g.get("eclipse_type", "auto"), kind=session_kind(Path(out)),
                   site=((float(g["site_lat"]), float(g["site_lon"]), float(g.get("site_height_m") or 0.0))
                         if g.get("site_lat") is not None and g.get("site_lon") is not None else None),
                   reporter=reporter)


# --------------------------------------------------------------------------- helpers

def fmt_exposure(t: float) -> str:
    if t is None or (isinstance(t, float) and math.isnan(t)) or t <= 0:
        return "?"
    if t < 0.25:
        return f"1/{round(1 / t)}"
    return f"{t:g}s"


def discover(source: Path, out: Path) -> tuple[list[tuple[Path, str]], list[Path]]:
    """Return ([(raw_path, paired_jpeg)], [unpaired jpegs])."""
    out = out.resolve()
    raws, jpegs = [], {}
    for root, dirs, files in os.walk(source):
        rp = Path(root).resolve()
        if rp == out or out in rp.parents:
            dirs[:] = []
            continue
        for name in files:
            p = Path(root) / name
            ext = p.suffix.lower()
            if ext in RAW_EXTS:
                raws.append(p)
            elif ext in JPEG_EXTS:
                jpegs[(str(p.parent).lower(), p.stem.lower())] = p
    paired, used = [], set()
    for r in sorted(raws):
        key = (str(r.parent).lower(), r.stem.lower())
        j = jpegs.get(key)
        if j is not None:
            used.add(key)
        paired.append((r, str(j) if j else ""))
    unpaired = [p for k, p in sorted(jpegs.items()) if k not in used]
    return paired, unpaired


MIN_PEAK_SNR = 8.0      # below this, nothing in the frame stands above the noise


def classify_single(fr: Frame, bias_max_exposure: float) -> str:
    """Per-frame class from its own statistics (no timing context).

    Order matters: a ring is unambiguous, so it is tested first; darkness is
    judged by signal-to-noise, not absolute brightness, because filtered
    partial frames and short totality exposures can be extremely faint.
    """
    if fr.hole_frac >= 0.15 and fr.peak_snr >= MIN_PEAK_SNR:
        ring = fr.ring_edge
        return "annular" if ring == ring and ring >= RING_EDGE_ANNULAR else "totality"
    if fr.peak_snr < MIN_PEAK_SNR:
        exp = fr.exposure_s if not math.isnan(fr.exposure_s) else 1.0
        return "bias" if exp <= bias_max_exposure else "dark"
    # Evenly lit field filling the frame.
    if fr.median > 0.05 and fr.p1_over_median > 0.25 and fr.lit_frac > 0.9:
        return "flat"
    # Lit image circle smaller than the sensor (dark corners) with only soft
    # edges. A solar limb is a hard edge.
    if fr.lit_area > 0.25 and fr.edge_max < 0.15 and fr.hole_frac < 0.05:
        return "flat"
    return "partial"


def _in_calibration_folder(f: Frame, cfg: InventoryConfig) -> bool:
    """Is this frame's class from its folder ("darks", "flats", "bias")? Those are never turned
    into eclipse frames by when they were taken, even when they also measure as what the folder
    says (and so carry no "class from folder name" note)."""
    return "folder name" in f.notes or (cfg.folder_hints and bool(folder_hint(f.path, cfg.source)))


def folder_hint(path: str, source: Path) -> str:
    """Calibration class from folder names under the source, if any say so."""
    try:
        rel = Path(path).resolve().relative_to(Path(source).resolve())
    except ValueError:
        rel = Path(path)
    parts = [p.lower().replace("_", " ").replace("-", " ") for p in rel.parts[:-1]]
    text = " / ".join(parts)
    if "bias" in text or "offset" in text:
        return "bias"
    if "dark flat" in text or "darkflat" in text or "flat dark" in text:
        return "dark"
    if "dark" in text:
        return "dark"
    if "flat" in text:
        return "flat"
    return ""


def _lunar_eclipse_of(frames: list[Frame]):
    """The lunar eclipse the frames belong to (camera times, zone unknown) and its type."""
    from .sessions import lunar_eclipse_at
    times = sorted(f.time for f in frames if f.auto_class == "lunar" and f.time)
    if not times:
        return None, "unknown"
    e = lunar_eclipse_at(times[len(times) // 2].replace(tzinfo=None))
    return (e, e["type"]) if e else (None, "unknown")


# Light frames more than this far apart are separate outings (an eclipse is shot in one go:
# a solar one over 2-3 hours, a lunar one over 3-6).
OUTING_GAP_H = 12.0


def set_aside_other_days(frames: list[Frame], notes: list[str]) -> int:
    """Light frames from another day in the eclipse's folder (the Sun a week later, a full Moon the
    month before): set aside as "other", so they are neither eclipse phases nor what decides the
    eclipse's span (a dark taken after the eclipse, before them, would otherwise count as taken
    during the eclipse). Calibration frames stay: flats are often taken the next day.

    The outings are runs of light frames with no gap over OUTING_GAP_H. The eclipse's outing is
    the one at an eclipse (from the camera time, any time zone), else the one with corona or
    ring-of-fire frames, else the biggest. Returns how many were set aside."""
    from .sessions import lunar_eclipse_at, solar_eclipse_at
    lights = sorted((f for f in frames if f.auto_class in LIGHT_CLASSES and f.time), key=lambda f: f.time)
    if not lights:
        return 0
    outings, cur = [], [lights[0]]
    for f in lights[1:]:
        if (f.time - cur[-1].time).total_seconds() > OUTING_GAP_H * 3600:
            outings.append(cur)
            cur = []
        cur.append(f)
    outings.append(cur)
    if len(outings) == 1:
        return 0

    def mid(o):
        return o[len(o) // 2].time.replace(tzinfo=None)

    def at_eclipse(o):
        if all(f.auto_class == "lunar" for f in o):
            return lunar_eclipse_at(mid(o)) is not None
        return solar_eclipse_at(mid(o)) is not None

    def rings(o):
        return sum(f.auto_class in ("totality", "annular", "contact") for f in o)

    cands = [o for o in outings if at_eclipse(o)] or outings
    keep = max(cands, key=lambda o: (rings(o), len(o)))
    k0, k1 = keep[0].time, keep[-1].time
    n = 0
    for o in outings:
        if o is keep:
            continue
        for f in o:
            days = abs(((f.time - k1) if f.time > k1 else (k0 - f.time)).total_seconds()) / 86400
            f.add_note(f"taken {days:.1f} days {'after' if f.time > k1 else 'before'} the eclipse's frames, set aside "
                       f"(was {f.auto_class}; set its class by hand to use it)")
            f.auto_class = "other"
            n += 1
    notes.append(f"{n} light frame(s) from {len(outings) - 1} other outing(s) set aside (class 'other'); "
                 f"the eclipse's frames: {keep[0].time:%Y-%m-%d %H:%M} to {keep[-1].time:%H:%M}")
    return n


# This many frames showing the Moon's ring (corona or ring of fire) outweigh the site's ephemeris:
# a few could be a misread, a few dozen can't.
MIN_RING_FRAMES = 5


def eclipse_type(frames: list[Frame], cfg: InventoryConfig, notes: list[str]) -> str:
    """total / annular / partial: the setting, else the frames when many show the Moon's ring, else the
    site's ephemeris, else the frames."""
    n_tot = sum(f.auto_class == "totality" for f in frames)
    n_ann = sum(f.auto_class == "annular" for f in frames)
    from_frames = "total" if n_tot > n_ann else ("annular" if n_ann else "partial")
    if cfg.eclipse_type in ("total", "annular", "partial"):
        notes.append(f"eclipse type {cfg.eclipse_type} (general.eclipse_type)")
        return cfg.eclipse_type
    times = [f.time for f in frames if f.auto_class in LIGHT_CLASSES and f.time]
    if cfg.site and times:
        import datetime as dt
        from astrocore import sunmoon as ephem
        day = sorted(times)[len(times) // 2]
        start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=14)
        lc = ephem.local_circumstances(start, *cfg.site, hours=52)
        if lc["type"]:
            rings = n_tot if from_frames == "total" else (n_ann if from_frames == "annular" else 0)
            if lc["type"] != from_frames and rings >= MIN_RING_FRAMES:
                # Totality or the ring of fire can't be photographed where it didn't happen, so the
                # site (often home, with the trip to the eclipse not set) is the one that's wrong.
                notes.append(f"{rings} frames show a {from_frames} eclipse, but at the observing site it was "
                             f"{lc['type']}: using {from_frames}. The site in your settings is probably not where "
                             f"you shot; set the real one (--set general.site_lat/site_lon, or AstroProc's Site tab)")
                return from_frames
            if lc["type"] != from_frames and (n_tot or n_ann):
                notes.append(f"the frames look like a {from_frames} eclipse, but at the observing site it was "
                             f"{lc['type']}; using {lc['type']} (set general.eclipse_type to change)")
            else:
                notes.append(f"eclipse type {lc['type']} (observing site)")
            return lc["type"]
    notes.append(f"eclipse type {from_frames} (from the frames"
                 + (f": {n_tot} corona, {n_ann} ring-of-fire frames)" if n_tot or n_ann else ": no ring around the Moon)"))
    return from_frames


def temporal_pass(frames: list[Frame], cfg: InventoryConfig, etype: str = "total") -> dict | None:
    """Use the time window of ring-shaped frames (totality, or the annular ring of
    fire) to refine classes. Returns that window, or None (partial-only eclipse)."""
    centre = CENTRE_CLASS.get(etype)
    other = {"totality": "annular", "annular": "totality"}
    for f in frames:                    # the ring frames follow the eclipse type
        if f.auto_class in other:
            if centre is None:
                f.auto_class = "partial"
                f.add_note("ring around the Moon, but the eclipse is partial here: check")
            elif f.auto_class != centre:
                f.auto_class = centre
    lights = [f for f in frames if f.auto_class in LIGHT_CLASSES and f.time]
    if not lights:
        return None
    t_first = min(f.time for f in lights)
    t_last = (max(f.time for f in lights) - t_first).total_seconds()
    for f in frames:
        if f.time:
            f.t_rel_s = round((f.time - t_first).total_seconds(), 3)

    # Faint lights: frames with no detectable signal, taken during the eclipse
    # sequence with the same ISO and exposure as clearly detected partials, are
    # almost certainly thin crescents near the limb rather than darks.
    # Settings are learned only away from totality, where unringed short
    # totality exposures could otherwise masquerade as partials.
    ring_t = [f.t_rel_s for f in lights if f.auto_class == "totality"]
    lo, hi = (min(ring_t) - 60, max(ring_t) + 60) if ring_t else (1.0, 0.0)
    partial_settings = Counter((f.iso, fmt_exposure(f.exposure_s)) for f in lights
                               if f.auto_class == "partial" and not (lo <= f.t_rel_s <= hi))
    for f in frames:
        if (f.auto_class in ("bias", "dark") and not _in_calibration_folder(f, cfg)
                and not math.isnan(f.t_rel_s) and 0 <= f.t_rel_s <= t_last):
            if partial_settings[(f.iso, fmt_exposure(f.exposure_s))] >= 5:
                f.auto_class = "partial"
                f.add_note("faint: little or no signal detected; same settings as nearby partials")
            else:
                f.add_note("CHECK: no signal found, but taken during the eclipse sequence")

    ring = [f.t_rel_s for f in lights if f.auto_class == centre] if centre else []
    if not ring:
        return None
    t0, t1 = min(ring), max(ring)
    word = "totality" if centre == "totality" else "annularity"
    for f in frames:
        if math.isnan(f.t_rel_s):
            continue
        t = f.t_rel_s
        # A frame that only looks like a flat (no folder hint) during totality is
        # an overexposed corona frame: saturated almost everywhere, no clear Moon.
        if (centre == "totality" and f.auto_class == "flat" and not _in_calibration_folder(f, cfg)
                and t0 <= t <= t1):
            f.auto_class = "totality"
            f.add_note("looked like a flat, but taken during totality (saturated corona?)")
            continue
        if f.auto_class in LIGHT_CLASSES:
            near_start = t0 - cfg.contact_margin <= t <= t0 + cfg.contact_pad
            near_end = t1 - cfg.contact_pad <= t <= t1 + cfg.contact_margin
            if near_start or near_end:
                f.auto_class = "contact"
            elif t0 < t < t1 and f.auto_class == "partial":
                f.auto_class = centre
                f.add_note(f"inside the {word} window but no closed ring found"
                           + (" (short exposure?)" if centre == "totality" else " (thin ring, beads?)"))
    return {"start_rel_s": t0, "end_rel_s": t1, "duration_s": round(t1 - t0, 1),
            "start": (t_first + _td(t0)).isoformat(timespec="seconds"),
            "end": (t_first + _td(t1)).isoformat(timespec="seconds")}


def _td(s: float):
    import datetime as dt
    return dt.timedelta(seconds=s)


def load_overrides(manifest: Path) -> dict[str, str]:
    """Classes the user changed by hand in a previous manifest.csv: astrocore.inventory's."""
    from astrocore.inventory import load_overrides as _shared
    return _shared(manifest)


def assign_exposure_runs(frames: list[Frame], max_gap: float) -> list[dict]:
    """Group totality/contact frames into runs of the same exposure.

    A run is consecutive frames with the same ISO and exposure, each taken
    within max_gap seconds of the previous one. Shooting a ladder (10 frames at
    each exposure) gives long runs; interleaved bracketing gives one-frame runs.
    Either way, the runs list is the HDR exposure series in time order.
    """
    seq = sorted((f for f in frames if f.cls in ("totality", "contact") and not math.isnan(f.t_rel_s)),
                 key=lambda f: (f.t_rel_s, f.path))
    runs: list[dict] = []
    for f in seq:
        key = (f.iso, fmt_exposure(f.exposure_s))
        cur = runs[-1] if runs else None
        if cur is None or (cur["iso"], cur["exposure"]) != key or f.t_rel_s - cur["end_rel_s"] > max_gap:
            cur = {"id": f"R{len(runs) + 1:02d}", "iso": f.iso, "exposure": key[1], "frames": 0,
                   "start_rel_s": f.t_rel_s, "end_rel_s": f.t_rel_s, "classes": []}
            runs.append(cur)
        cur["frames"] += 1
        cur["end_rel_s"] = f.t_rel_s
        if f.cls not in cur["classes"]:
            cur["classes"].append(f.cls)
        f.run = cur["id"]
    return runs


def assign_groups_and_ranks(frames: list[Frame], burst_gap: float = 60.0) -> None:
    """Group by class/ISO/exposure and rank sharpness within comparable frames.

    Partial frames change shape as the eclipse progresses, so they are only
    compared with frames from the same burst (consecutive frames < burst_gap s
    apart). Totality and contact frames are compared within their exposure group.
    """
    groups, rank_sets = defaultdict(list), defaultdict(list)
    for f in frames:
        if f.cls == "error":
            continue
        f.group = f"{f.cls}|ISO{f.iso}|{fmt_exposure(f.exposure_s)}"
        groups[f.group].append(f)
    for key, g in groups.items():
        if g[0].cls != "partial":
            rank_sets[key] = g
            continue
        burst, last = 0, None
        for f in sorted(g, key=lambda f: (f.t_rel_s if not math.isnan(f.t_rel_s) else 0.0, f.path)):
            t = f.t_rel_s if not math.isnan(f.t_rel_s) else 0.0
            if last is not None and t - last > burst_gap:
                burst += 1
            rank_sets[(key, burst)].append(f)
            last = t
    for g in rank_sets.values():
        if g[0].cls not in LIGHT_CLASSES or len(g) < 2:
            continue
        order = sorted(g, key=lambda f: f.sharpness)
        med = statistics.median(f.sharpness for f in g)
        for i, f in enumerate(order):
            f.sharp_rank = round(i / (len(g) - 1), 3)
            if med > 0 and f.sharpness < 0.6 * med:
                f.add_note("soft compared with its group")


def calibration_report(frames: list[Frame]) -> tuple[dict, list[str]]:
    bias = Counter(f.iso for f in frames if f.cls == "bias")
    darks = Counter((f.iso, fmt_exposure(f.exposure_s)) for f in frames if f.cls == "dark")
    flats = Counter(f.iso for f in frames if f.cls == "flat")
    light_groups = Counter((f.cls, f.iso, fmt_exposure(f.exposure_s)) for f in frames if f.cls in LIGHT_CLASSES)

    rows, warnings = [], []
    for (cls, iso, exp), n in sorted(light_groups.items()):
        row = {"class": cls, "iso": iso, "exposure": exp, "frames": n,
               "darks": darks.get((iso, exp), 0), "bias": bias.get(iso, 0), "flats": flats.get(iso, 0)}
        rows.append(row)
    missing_dark = [r for r in rows if r["darks"] == 0 and r["class"] == "totality"]
    if missing_dark:
        warnings.append(f"{len(missing_dark)} totality exposure group(s) have no matching darks "
                        "(bias + scaled dark or bias-only will be used)")
    if not bias:
        warnings.append("no bias frames found")
    if not flats:
        warnings.append("no flat frames found")
    calib = {
        "bias": {f"ISO{k}": v for k, v in sorted(bias.items())},
        "darks": {f"ISO{i}|{e}": v for (i, e), v in sorted(darks.items())},
        "flats": {f"ISO{k}": v for k, v in sorted(flats.items())},
        "light_groups": rows,
    }
    return calib, warnings


def _eclipse_time(frames: list[Frame], cfg: InventoryConfig, used: list[Frame]):
    """UTC time to work out the apparent sizes at: the greatest eclipse at the site, else the
    frames' camera time taken as UTC (the Moon's size changes about 1% in 12 hours)."""
    from astrocore import sunmoon as ephem
    ts = sorted(f.time for f in used if f.time) or sorted(f.time for f in frames if f.time)
    if not ts:
        return None
    t_cam = ts[len(ts) // 2].replace(tzinfo=dt.timezone.utc)
    if cfg.site:
        try:
            lc = ephem.local_circumstances(t_cam - dt.timedelta(hours=18), *cfg.site, hours=36)
            if lc.get("max"):
                return lc["max"]
        except Exception:  # noqa: BLE001 - fall back to the camera time
            pass
    return t_cam


SUN_SPAN_MIN = 180.0       # degrees of the Sun's limb found, and the points' scatter about it, for
SUN_LIMB_RMS_MAX = 0.004   # its radius to count (as gearcheck.SPAN_MIN, LIMB_RMS_MAX)


def _sun_radius(frames: list[Frame], n: int = 6) -> tuple[float, int] | None:
    """The Sun's radius (full-resolution px): the median of the partial-phase frames' own fits
    (frames.process_file), else fitted here in a few of them."""
    from astrocore import disks
    from . import frames as F
    part = [f for f in frames if f.cls == "partial"]
    if not part:
        return None
    own = [f.sun_r_px for f in part if math.isfinite(f.sun_r_px) and f.sun_span_deg >= SUN_SPAN_MIN
           and f.sun_limb_rms <= SUN_LIMB_RMS_MAX]
    if len(own) >= 3:
        return float(statistics.median(own)), len(own)
    pick = [part[int(i * (len(part) - 1) / max(n - 1, 1))] for i in range(min(n, len(part)))]
    rs = []
    for fr in {f.path: f for f in pick}.values():
        try:
            lum, _sat, _info = F.load_superpixel(Path(fr.path))
        except Exception:  # noqa: BLE001
            continue
        f = disks.fit_discs(lum, smooth=3.0)
        if f["ok"] and f["sun"]["span_deg"] > 150:
            rs.append(2 * f["sun"]["r"])
    if not rs:
        return None
    return float(statistics.median(rs)), len(rs)


def plate_scale(frames: list[Frame], cfg: InventoryConfig) -> dict | None:
    """The image scale measured from the eclipse itself: the Moon's radius in pixels during
    totality or annularity (else the Sun's, fitted in partial phases) against its apparent
    size from the ephemeris. No gear involved: the gear check compares this with the setup."""
    from astrocore import sunmoon as ephem
    used = [f for f in frames if f.cls in ("totality", "annular") and f.hole_frac >= 0.25 and f.hole_r_px > 0]
    site = {"lat": cfg.site[0], "lon": cfg.site[1], "h": cfg.site[2]} if cfg.site else None
    out: dict = {}
    if len(used) >= 3:
        r_px = statistics.median(f.hole_r_px for f in used)
        body = "moon"
        out.update(moon_radius_px=round(r_px, 1), frames_used=len(used),
                   measured_from="the Moon's radius during " + ("annularity" if used[0].cls == "annular" else "totality"))
    else:
        sun = _sun_radius(frames)
        if sun is None:
            return None
        r_px, n = sun
        body = "sun"
        out.update(sun_radius_px=round(r_px, 1), frames_used=n, measured_from="the Sun's radius in partial phases")
    t = _eclipse_time(frames, cfg, used)
    if t is None:
        return {**out, "radius_px": round(r_px, 1)}
    sd, how = ephem.apparent_radius_deg(body, t, site)
    return {**out, "body": body, "radius_px": round(r_px, 1),
            "apparent_radius_arcsec": round(sd * 3600, 2), "apparent_radius_from": f"ephemeris, {how}",
            "arcsec_per_px": round(sd * 3600 / r_px, 4)}


# --------------------------------------------------------------------------- output

def write_manifest(frames: list[Frame], path: Path) -> None:
    _core_inventory.write_manifest(frames, path, Frame)


def write_contact_sheets(frames: list[Frame], thumbs: dict[str, np.ndarray], out_dir: Path,
                         per_page: int = 60, cols: int = 6) -> list[str]:
    from PIL import Image, ImageDraw, ImageFont

    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.load_default(size=13)
    except TypeError:
        font = ImageFont.load_default()
    written = []
    by_cls = defaultdict(list)
    for f in frames:
        if f.path in thumbs:
            by_cls[f.cls].append(f)
    for cls, items in by_cls.items():
        items.sort(key=lambda f: (f.t_rel_s if not math.isnan(f.t_rel_s) else 1e12, f.path))
        tw = max(thumbs[f.path].shape[1] for f in items)
        th = max(thumbs[f.path].shape[0] for f in items)
        label_h, pad = 36, 6
        for page in range(0, len(items), per_page):
            chunk = items[page:page + per_page]
            rows = math.ceil(len(chunk) / cols)
            sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + label_h + pad) + pad), (24, 24, 24))
            draw = ImageDraw.Draw(sheet)
            for i, f in enumerate(chunk):
                x = pad + (i % cols) * (tw + pad)
                y = pad + (i // cols) * (th + label_h + pad)
                sheet.paste(Image.fromarray(thumbs[f.path]).convert("RGB"), (x, y))
                clock = f.timestamp[11:19] if f.timestamp else "--:--:--"
                line2 = f"{clock} {fmt_exposure(f.exposure_s)} ISO{f.iso}" + (f" {f.run}" if f.run else "")
                draw.text((x + 2, y + th + 2), Path(f.path).name, fill=(230, 230, 230), font=font)
                draw.text((x + 2, y + th + 18), line2, fill=(170, 200, 255), font=font)
            name = f"{cls}.jpg" if len(items) <= per_page else f"{cls}_p{page // per_page + 1}.jpg"
            sheet.save(out_dir / name, quality=88)
            written.append(str(out_dir / name))
    return written


# --------------------------------------------------------------------------- driver

def run_inventory(cfg: InventoryConfig) -> dict:
    from astrocore.events import Reporter
    rep = cfg.reporter or Reporter("eclipseproc")
    cfg.out.mkdir(parents=True, exist_ok=True)
    manifest_path = cfg.out / "manifest.csv"

    files, unpaired = discover(cfg.source, cfg.out)
    rep.info(f"Found {len(files)} raw files ({sum(1 for _, j in files if j)} with JPEG pairs), "
             f"{len(unpaired)} JPEGs without a raw.")
    if not files:
        return {"status": "no_raw_files", "source": str(cfg.source), "unpaired_jpegs": len(unpaired)}

    frames: list[Frame] = []
    thumbs: dict[str, np.ndarray] = {}
    done = 0
    with worker_pool(max_workers=cfg.workers) as pool:
        futs = [pool.submit(process_file, str(p), j) for p, j in files]
        for fut in as_completed(futs):
            d, thumb = fut.result()
            fr = Frame(**d)
            frames.append(fr)
            if thumb is not None:
                thumbs[fr.path] = thumb
            done += 1
            rep.progress(done, len(files), "measured")
    order = {str(p): i for i, (p, _) in enumerate(files)}
    frames.sort(key=lambda fr: order.get(fr.path, len(order)))     # as listed, not as the workers finished

    for fr in frames:
        if fr.auto_class != "error":
            fr.auto_class = classify_single(fr, cfg.bias_max_exposure)
            hint = folder_hint(fr.path, cfg.source) if cfg.folder_hints else ""
            if hint and hint != fr.auto_class:
                fr.add_note(f"class from folder name (measured: {fr.auto_class})")
                fr.auto_class = hint
    frames.sort(key=lambda f: (f.timestamp or "9999", f.path))
    type_notes: list[str] = []
    lunar = None
    if cfg.kind == "lunar":
        # every frame showing the Moon is a lunar eclipse frame: its phase comes from its
        # time (once the camera clock is known), not from how it looks
        for fr in frames:
            if fr.auto_class in LIGHT_CLASSES:
                fr.auto_class = "lunar"
        set_aside_other_days(frames, type_notes)
        # a bracket's shortest exposure deep in the eclipse can show almost nothing:
        # taken between Moon frames (and not in a calibration folder) it is one of them
        moon_t = sorted(f.time for f in frames if f.auto_class == "lunar" and f.time)
        if moon_t:
            for fr in frames:
                if (fr.auto_class in ("dark", "bias") and fr.time and moon_t[0] <= fr.time <= moon_t[-1]
                        and not _in_calibration_folder(fr, cfg)):
                    fr.auto_class = "lunar"
                    fr.add_note("little or no signal, but taken between Moon frames (underexposed bracket frame)")
        lunar, etype = _lunar_eclipse_of(frames)
        type_notes.append(f"lunar eclipse ({etype})" if lunar else "lunar session, but no lunar eclipse at these dates")
        window = None
        for fr in frames:
            if fr.time:
                fr.t_rel_s = round((fr.time - min(f.time for f in frames if f.time)).total_seconds(), 3)
    else:
        set_aside_other_days(frames, type_notes)
        etype = eclipse_type(frames, cfg, type_notes)
        window = temporal_pass(frames, cfg, etype)
    rep.info("; ".join(type_notes))

    overrides = load_overrides(manifest_path)
    for fr in frames:
        fr.cls = overrides.get(fr.path, fr.auto_class)
        if fr.path in overrides:
            fr.add_note(f"class set by hand (auto: {fr.auto_class})")

    runs = assign_exposure_runs(frames, cfg.max_run_gap)
    assign_groups_and_ranks(frames)
    calib, warnings = calibration_report(frames)
    scale = plate_scale(frames, cfg)

    if window is None and etype not in ("partial", "penumbral") and cfg.kind != "lunar":
        warnings.append(f"no {CENTRE_CLASS[etype]} frames detected; check contact sheets and set classes by hand")
    warnings += [n for n in type_notes if "but at the observing site" in n or "other outing" in n]
    if any(f.cls == "error" for f in frames):
        warnings.append(f"{sum(f.cls == 'error' for f in frames)} file(s) could not be read")
    checks = [f for f in frames if "CHECK:" in f.notes and f.cls in ("bias", "dark")]
    if checks:
        warnings.append(f"{len(checks)} frame(s) with no signal were taken during the eclipse; see CHECK notes in the manifest")
    if not any(f.timestamp for f in frames):
        warnings.append("no timestamps read; timing-based steps disabled")

    write_manifest(frames, manifest_path)
    sheets = write_contact_sheets(frames, thumbs, cfg.out / "contact_sheets") if cfg.sheets else []

    tot_exps = sorted({f.exposure_s for f in frames if f.cls == "totality" and not math.isnan(f.exposure_s)})
    ev_span = round(math.log2(tot_exps[-1] / tot_exps[0]), 1) if len(tot_exps) > 1 else 0.0
    summary = {
        "status": "ok",
        "source": str(cfg.source),
        "raw_files": len(files),
        "jpeg_pairs": sum(1 for _, j in files if j),
        "unpaired_jpegs": len(unpaired),
        "cameras": sorted({f.camera for f in frames if f.camera}),
        "counts": {c: n for c in CLASS_ORDER if (n := sum(f.cls == c for f in frames))},
        "hand_overrides": len(overrides),
        "time_span": {"first": min((f.timestamp for f in frames if f.timestamp), default=None),
                      "last": max((f.timestamp for f in frames if f.timestamp), default=None),
                      "clock": "camera clock, not corrected"},
        "eclipse_kind": cfg.kind,
        "eclipse_type": etype,
        "lunar_eclipse": None if not lunar else {
            **{k: (lunar[k].isoformat(timespec="seconds") if lunar[k] else None)
               for k in ("P1", "U1", "U2", "max", "U3", "U4", "P4")},
            "umbral_magnitude": round(lunar["umbral_magnitude"], 4),
            "penumbral_magnitude": round(lunar["penumbral_magnitude"], 4), "clock": "UTC"},
        "eclipse_type_source": type_notes[0] if type_notes else "",
        "totality_window": window if etype == "total" else None,
        "annular_window": window if etype == "annular" else None,
        "totality_exposures": [fmt_exposure(t) for t in tot_exps],
        "totality_ev_span": ev_span,
        "exposure_runs": {"count": len(runs),
                          "style": ("interleaved brackets" if runs and statistics.median(r["frames"] for r in runs) <= 1
                                    else "exposure ladder (runs of repeated frames)"),
                          "runs": runs},
        "calibration": calib,
        "plate_scale": scale,
        "warnings": warnings,
        "outputs": {"manifest": str(manifest_path), "summary": str(cfg.out / "summary.json"),
                    "contact_sheets": sheets},
    }
    with open(cfg.out / "summary.json", "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    return summary


def print_summary(s: dict, file=None) -> None:
    file = file or sys.stderr
    if s.get("status") != "ok":
        print(f"Nothing to do: {s.get('status')}", file=file)
        return
    p = lambda *a: print(*a, file=file)  # noqa: E731
    p("")
    p("Frames by class: " + ", ".join(f"{k} {v}" for k, v in s["counts"].items()))
    p(f"Eclipse type: {s.get('eclipse_type', 'total')}")
    if s.get("annular_window"):
        w = s["annular_window"]
        p(f"Annularity (camera clock): {w['start']} -> {w['end']}  ({w['duration_s']} s)")
    if s["totality_window"]:
        w = s["totality_window"]
        p(f"Totality (camera clock): {w['start']} -> {w['end']}  ({w['duration_s']} s)")
        p(f"Totality exposures: {', '.join(s['totality_exposures'])}  (span {s['totality_ev_span']} EV)")
        r = s["exposure_runs"]
        p(f"Exposure runs: {r['count']} ({r['style']})")
        p("  " + ", ".join(f"{x['exposure']}" + (f"@ISO{x['iso']}" if x['iso'] != 100 else "") + f" x{x['frames']}"
                           for x in r["runs"][:24]) + (" ..." if r["count"] > 24 else ""))
    if s["plate_scale"] and s["plate_scale"].get("arcsec_per_px"):
        ps = s["plate_scale"]
        p(f"Image scale measured from {ps['measured_from']}: {ps['arcsec_per_px']}\"/px"
          + (f" (about {ps['focal_length_mm_est']} mm)" if ps.get("focal_length_mm_est") else ""))
    p("Calibration matches (lights):")
    for r in s["calibration"]["light_groups"]:
        p(f"  {r['class']:9s} ISO{r['iso']:<5} {r['exposure']:>7}  x{r['frames']:<3} "
          f"darks {r['darks']}, bias {r['bias']}, flats {r['flats']}")
    for w in s["warnings"]:
        p(f"WARNING: {w}")
    p(f"\nManifest: {s['outputs']['manifest']}")
    if s["outputs"]["contact_sheets"]:
        p(f"Contact sheets: {Path(s['outputs']['contact_sheets'][0]).parent}")
