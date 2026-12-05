"""The Sun and Moon tools' pipeline, shared by solarproc and
lunarproc.

A tool describes itself with a DiscTool (its name and version, the body, its folder of results, its
settings helpers, and its finish) and calls the stages here:

  build_catalog / stage_scan   the catalogue of the body's captures and calibration (lucky.captures),
                               eclipses marked (sunmoon.eclipse_at), mosaics of close-ups grouped and,
                               when the tool asks for them, colour sets of a mono camera's filtered
                               captures (lucky.lrgb); saved as _processed\\<Target>\\catalog.csv/.json
  plan_captures, gear_checks   what a run does, and the gear check before it
  process_capture              one capture: darks (or bias), hot pixels and flats; a whole disc
                               followed frame by frame (stack.extract_disc) or a close-up on its
                               texture (extract_surface); the gear check from the disc's size; the
                               stack; mirroring undone; then the tool's finish (DiscTool.finish)
  process_mosaic               a mosaic's panel stacks assembled (astrocore.mosaic) and finished
  process_colour               a colour set's channel stacks registered and combined (lucky.lrgb)
                               and finished as one colour picture
  stage_process                every selected capture, then the mosaics and colour sets whose
                               members all finished

Frames taken during an eclipse of the tool's body (a solar eclipse for the Sun, a lunar one for the
Moon) are handed to eclipseproc unless general.eclipse_frames = process.

Results: <library>\\_processed\\<Target>\\<date>\\<capture>_processed-<YYYYMMDD-HHMM>_v<version>\\ with
final.png/.tif/.jpg, stack_linear.tif, noise_linear.tif, report.json and session.json.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import tempfile
import time
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .. import disks, sunmoon
from .. import mosaic as M
from . import calib, captures, flats, gearcheck, lrgb, orient, runs, sources, stack
from .imgutil import to_lum, to_uint8

IMAGE_FILES = ("final.jpg", "final.png")
GEAR_HELD = "gear_check"
HANDOFF = "handoff"
PAUSE_FILE = "gear_pause.json"
MOON_EVERY = 25                 # solar eclipse frames processed anyway: the Moon's place found again every so many frames


@dataclass
class DiscTool:
    """What a lucky-imaging tool tells the shared pipeline about itself. solarproc and lunarproc use
    all of it; planetproc only the planning, the gear checks, the pause file and the per-capture
    reports (it has its own processing), so it leaves `finish`, `site_of` and `targets_of` out.

    finish(tool, result, out, img, noise, scale, cfg, gear, disc, fs, t_mid, site, moon, r_hint, prog):
    writes stack_linear.tif and the finished pictures into `out` and fills `result` (see solarproc's
    and lunarproc's pipeline.py)."""
    tool: str                      # "solarproc"
    version: str
    body: str                      # "sun" | "moon"
    target: str                    # "Sun" | "Moon": the results folder and the catalogue's target
    finish: Callable | None = None
    site_of: Callable | None = None
    targets_of: Callable | None = None
    non_defaults: Callable | None = None
    write_json: Callable | None = None
    eclipse_label: str = "solar eclipse"
    handoff_detail: str = "eclipseproc makes the eclipse's phase composite, timelapse and corona from these frames"
    anyway_note: str = "processed anyway (general.eclipse_frames = process), the Moon's disc left out of the stack " \
                       "and the limb fit"
    mask_moon: bool = True         # solar eclipse frames: the Moon's disc masked out
    colour_sets: bool = False      # a mono camera's filtered captures combined into colour pictures
    scale_from: str = ""           # what the image scale is measured from (default: the target's disc)
    frame_times: Callable | None = None    # (rec, n) -> each frame's time, for a capture with none (health)
    advice_target: Callable | None = None  # rec -> what the capture advice names (default: the target)
    extra: dict = field(default_factory=dict)

    @property
    def possessive(self) -> str:
        return f"the {self.target}'s"


# --------------------------------------------------------------------------- places
def out_root_of(cfg, root=None) -> Path:
    o = Path(cfg["general"]["output_dir"])
    return o if o.is_absolute() else Path(root or cfg["general"]["root"]) / o


def catalog_dir(T: DiscTool, cfg) -> Path:
    return out_root_of(cfg) / T.target


def calibration_cache(T: DiscTool, cfg) -> Path:
    return out_root_of(cfg) / "_calibration" / T.tool


def _output_for(T: DiscTool, rec, out_root: Path, taken: set) -> str:
    """<out_root>/<Target>/<date>/<capture name>; the folder's name is added when two captures of one
    date share a name."""
    name = Path(rec["id"]).name
    date = rec.get("date") or "undated"
    p = out_root / T.target / date / name
    if str(p).lower() in taken:
        p = out_root / T.target / date / f"{Path(rec['id']).parent.name}_{name}"
    taken.add(str(p).lower())
    return str(p)


def source_of(rec):
    files = rec.get("files") or []
    return files[0] if len(files) == 1 else (str(Path(files[0]).parent) if files else "")


def capture_time(rec) -> dt.datetime | None:
    """The middle of a capture (UTC)."""
    t = captures.utc_of(rec)
    if t is None:
        return None
    return t + dt.timedelta(seconds=float(rec.get("duration_s") or 0) / 2)


GPS_SAMPLE = 3                  # files of a capture whose EXIF GPS is read (first, middle, last)
ECLIPSE_WORD = "eclipse"
OTHER_ECLIPSE = {"sun": ("lunar",), "moon": ("solar",)}   # a folder named for the other body's eclipse
_GPS_CACHE: dict = {}


def gps_of(rec) -> dict | None:
    """Where a capture's frames say they were taken ({"lat", "lon"[, "h"]}, from their EXIF GPS: a
    phone, a camera with GPS), or None. Videos and FITS carry none."""
    files = list(rec.get("files") or [])
    if not files:
        return None
    pick = tuple(dict.fromkeys(files[int(i * (len(files) - 1) / max(GPS_SAMPLE - 1, 1))]
                               for i in range(min(GPS_SAMPLE, len(files)))))
    if pick not in _GPS_CACHE:
        found = None
        try:
            from .. import frames as F
            from .. import readers
            readers.install()
            for p in pick:
                try:
                    g = (F.read_exif(Path(p), gps=True) or {}).get("gps")
                except Exception:  # noqa: BLE001 - an unreadable header: try the next file
                    g = None
                if g and g.get("lat") is not None and g.get("lon") is not None:
                    found = {"lat": float(g["lat"]), "lon": float(g["lon"]), "h": float(g.get("h") or 0.0)}
                    break
        except Exception:  # noqa: BLE001 - no reader: no GPS
            found = None
        _GPS_CACHE[pick] = found
    return _GPS_CACHE[pick]


def named_for_eclipse(T: DiscTool, rec) -> bool:
    """Does the capture's folder say it is of an eclipse of the tool's body ("Total Eclipse",
    "Solar Eclipse 2024" for the Sun; not "Lunar Eclipse")?"""
    rel = Path(rec.get("relpath") or rec.get("id") or "").parent
    if not rel.parts and rec.get("files"):           # one file processed on its own: its folder's name
        rel = Path(Path(rec["files"][0]).parent.name)
    path = str(rel).lower()
    return ECLIPSE_WORD in path and not any(w in path for w in OTHER_ECLIPSE.get(T.body, ()))


def eclipse_name(T: DiscTool, e: dict) -> str:
    """"total solar eclipse", "partial lunar eclipse"; "solar eclipse" when only that is known."""
    typ = str(e.get("type") or "")
    return T.eclipse_label if not typ or typ in T.eclipse_label else f"{typ} {T.eclipse_label}"


def eclipse_window(e: dict) -> str:
    """The eclipse's window in UTC, with dates when it spans more than one day."""
    a, b = e["start"], e["end"]
    return f"{a:%H:%M}-{b:%H:%M} UTC" if a.date() == b.date() else f"{a:%m-%d %H:%M} to {b:%m-%d %H:%M} UTC"


def eclipse_of(T: DiscTool, rec, cfg) -> dict | None:
    """The eclipse a capture was taken during (frames handed to eclipseproc), or None. Where: the
    frames' own GPS when they recorded one, else the saved site. With GPS, an eclipse seen there
    within 17 h also counts (the camera's clock may be in another zone than this computer's). A
    capture whose folder is named for an eclipse counts when one happened anywhere within 17 h (a
    trip with no GPS), as eclipseproc claims such folders. Ordinary Sun captures on an eclipse's day
    with no GPS and no such folder name go by the saved site only."""
    t = capture_time(rec)
    if t is None:
        return None
    try:
        gps = gps_of(rec) if T.body == "sun" else None    # a lunar eclipse is the same wherever the Moon is up
        e = sunmoon.eclipse_at(T.body, t, gps or T.site_of(cfg))
        if e and gps:
            e["how"] = e["how"].replace("at the site", "where the frames' GPS puts them")
        if e is None and gps:
            # the camera's clock may be in another zone than this computer (a trip): the eclipse seen
            # where the frames were, within 17 h
            near = sunmoon.eclipse_near(T.body, t)
            local = near and sunmoon.eclipse_at(T.body, near["max"], gps, pad_s=sunmoon.GLOBAL_SOLAR_HALF_H * 3600)
            if local:
                e = dict(local, how="seen where the frames' GPS puts them, within 17 h as the camera clock's zone "
                                    "is not known")
        if e is None and named_for_eclipse(T, rec):
            e = sunmoon.eclipse_near(T.body, t)
            if e:
                e["how"] = f"the folder is named for an eclipse, {e['how']}"
        return e
    except Exception:  # noqa: BLE001 - the ephemeris must not stop the scan
        return None


def groups_of(cat) -> list[dict]:
    """The catalogue's mosaics and colour sets (each with "id" and its members in "panels")."""
    return list(cat.get("mosaics", [])) + list(cat.get("colour_sets", []))


# =========================================================================== stage: scan
def build_catalog(T: DiscTool, cfg, rep, only=None) -> dict:
    """The catalogue of every capture of the body and every calibration capture under the library (or
    only under `only`, a folder inside it: the rest of the saved catalogue is kept), with eclipses,
    mosaics (and colour sets) marked and catalog.csv's edits applied. Writes nothing."""
    gen = cfg["general"]
    out_root = out_root_of(cfg)
    folder = catalog_dir(T, cfg)
    cat = captures.scan(gen["root"], T.targets_of(cfg), out_root, skip_dirs=gen["skip_dirs"],
                        calibration_dirs=gen["calibration_dirs"], burst_gap_s=float(cfg["burst"]["max_gap_s"]),
                        min_burst=int(cfg["burst"]["min_frames"]), singles=int(cfg["burst"]["min_frames"]) <= 1,
                        log=rep.say, progress=lambda d, t, m: rep.progress(d, t, m), only=only)
    if only is not None and (folder / "catalog.json").exists():
        try:
            old = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
            keep = [c for c in old.get("captures", []) if not any(captures.within(f, only) for f in c.get("files", []))]
            cat["captures"] = sorted(keep + cat["captures"], key=lambda c: c["id"])
            kcal = [c for c in old.get("calibration", []) if not any(captures.within(f, only) for f in c.get("files", []))]
            seen = {tuple(c.get("files") or []) for c in cat["calibration"]}
            cat["calibration"] += [c for c in kcal if tuple(c.get("files") or []) not in seen]
        except (OSError, ValueError, KeyError):
            pass
    taken: set = set()
    for c in sorted(cat["captures"], key=lambda c: c["id"]):
        c["output"] = _output_for(T, c, out_root, taken)
        e = eclipse_of(T, c, cfg)
        c["eclipse"] = eclipse_name(T, e) if e else ""
    captures.apply_edits(cat, folder)
    cat["mosaics"] = []
    for c in cat["captures"]:
        c["mosaic"] = ""
    if cfg["mosaic"]["enabled"]:
        groups = captures.mosaic_groups([c for c in cat["captures"] if not c.get("eclipse")],
                                        float(cfg["mosaic"]["max_gap_min"]) * 60.0, int(cfg["mosaic"]["min_panels"]),
                                        same=("camera", "width", "height", "bayer", "filter"))
        for g in groups:
            mid = captures.mosaic_id(g)
            for c in g:
                c["mosaic"] = mid
            cat["mosaics"].append({"id": mid, "panels": [c["id"] for c in g], "date": g[0].get("date"),
                                   "output": str(out_root / T.target / (g[0].get("date") or "undated") / Path(mid).name)})
    if T.colour_sets:
        cat["colour_sets"] = []
        for c in cat["captures"]:
            c["colour_set"] = ""
        if cfg["colour_sets"]["enabled"]:
            for s in lrgb.colour_sets([c for c in cat["captures"] if not c.get("eclipse")],
                                      float(cfg["colour_sets"]["max_gap_min"]) * 60.0):
                sid = lrgb.set_id(s["members"])
                for c in s["members"]:
                    c["colour_set"] = sid
                g0 = s["members"][0]
                cat["colour_sets"].append({
                    "id": sid, "panels": [c["id"] for c in s["members"]],
                    "channels": {ch: c["id"] for ch, c in s["channels"].items()}, "date": g0.get("date"),
                    "output": str(out_root / T.target / (g0.get("date") or "undated") / Path(sid).name)})
    return cat


def stage_scan(T: DiscTool, cfg, rep, only=None) -> dict:
    """The scan stage: build_catalog, saved as catalog.csv / catalog.json in _processed\\<Target>."""
    gen = cfg["general"]
    folder = catalog_dir(T, cfg)
    rep.stage_start("scan", total=None, text=f"cataloguing {T.target} captures under {only or gen['root']}")
    cat = build_catalog(T, cfg, rep, only)
    cols = captures.CSV_COLS if not T.colour_sets else \
        captures.CSV_COLS[:captures.CSV_COLS.index("mosaic") + 1] + ["colour_set"] + \
        captures.CSV_COLS[captures.CSV_COLS.index("mosaic") + 1:]
    path = captures.save_catalog(cat, folder, cols=cols, log=rep.warning)
    done = sum(1 for c in cat["captures"] if c.get("results"))
    excluded = sum(1 for c in cat["captures"] if c.get("process") == "no")
    errors = [c for c in cat["captures"] if c.get("error")]
    ecl = [c for c in cat["captures"] if c.get("eclipse")]
    kinds: dict = {}
    for c in cat["captures"]:
        kinds[c.get("frame_kind") or "unknown"] = kinds.get(c.get("frame_kind") or "unknown", 0) + 1
    sets = f"{len(cat['colour_sets'])} colour sets, " if T.colour_sets else ""
    rep.info(f"Found {len(cat['captures'])} {T.target} captures ({', '.join(f'{v} {k}' for k, v in sorted(kinds.items()))}), "
             f"{len(cat['mosaics'])} mosaics, {sets}{len(cat['calibration'])} calibration captures, "
             f"{len(cat['ignored'])} ignored files; {done} already processed, {excluded} set to process = no.")
    if ecl:
        how = "processed anyway (general.eclipse_frames = process)" if gen["eclipse_frames"] == "process" else \
            "handed to eclipseproc, not processed here"
        rep.warning(f"{len(ecl)} captures were taken during a {T.eclipse_label} ({ecl[0]['eclipse']}, "
                    f"{ecl[0].get('date')}): {how}")
    for c in errors:
        rep.warning(f"unreadable capture {c['id']}: {c['error']}")
    summary = {"captures": len(cat["captures"]), "frame_kinds": kinds, "mosaics": len(cat["mosaics"]),
               "calibration": len(cat["calibration"]), "ignored": len(cat["ignored"]), "already_processed": done,
               "excluded": excluded, "eclipse": len(ecl), "unreadable": len(errors)}
    if T.colour_sets:
        summary["colour_sets"] = len(cat["colour_sets"])
    rep.stage_done(summary, {"catalog_csv": str(folder / "catalog.csv"), "catalog_json": str(path),
                             "folder": str(folder), "images": []})
    return cat


def save_catalog(T: DiscTool, cat, cfg, log=None):
    cols = captures.CSV_COLS if not T.colour_sets else \
        captures.CSV_COLS[:captures.CSV_COLS.index("mosaic") + 1] + ["colour_set"] + \
        captures.CSV_COLS[captures.CSV_COLS.index("mosaic") + 1:]
    return captures.save_catalog(cat, catalog_dir(T, cfg), cols=cols, log=log)


# =========================================================================== planning and the gear
def plan_captures(T: DiscTool, cat, select=None, mode="reprocess", out_override=None):
    """(to do as [(rec, out, prev)], skipped as [(rec, prev)], excluded recs)."""
    todo, skipped, excluded = [], [], []
    force = getattr(select, "force", set())
    for rec in cat["captures"]:
        if rec.get("error") or (select and not select(rec)):
            continue
        if rec.get("process") == "no" and rec["id"].lower() not in force:
            excluded.append(rec)
            continue
        base = Path(out_override) if out_override else Path(rec["output"])
        out, prev = runs.plan_run_folder(base, T.version, mode, stamp_first=not (out_override or rec.get("fixed_out")))
        if out is None:
            skipped.append((rec, prev))
        else:
            todo.append((rec, out, prev))
    return todo, skipped, excluded


def gear_checks(T: DiscTool, recs, choice, confirmed, rep) -> dict:
    g, err, path = gearcheck.load_gear()
    if not err and not g.get("setups") and (choice or "auto").lower() == gearcheck.AUTO \
            and not getattr(rep, "_no_gear_said", False):
        rep._no_gear_said = True
        rep.info(f"no gear setups yet ({path}; AstroProc's Gear tab): carrying on with the pixel size from the "
                 f"built-in camera list; each capture's image scale is measured from {T.scale_from or T.possessive + ' disc'} "
                 "and recorded, nothing is checked against it")
    out = {}
    for rec in recs:
        info = gearcheck.check_capture(g, rec, choice, confirmed, err, path)
        out[rec["id"]] = info
        rec["gear_setup"] = info.get("setup") or ""
        rec["gear_check"] = gearcheck.status(info)
    return out


def unconfirmed(infos: dict) -> list:
    return [(cid, i["mismatches"]) for cid, i in infos.items() if i.get("mismatches") and not i.get("confirmed")]


def read_pause(T: DiscTool, cfg) -> list:
    try:
        return list(json.loads((calibration_cache(T, cfg) / PAUSE_FILE).read_text(encoding="utf-8")).get("held") or [])
    except (OSError, ValueError, AttributeError):
        return []


def write_pause(T: DiscTool, cfg, held_ids) -> None:
    p = calibration_cache(T, cfg) / PAUSE_FILE
    if held_ids:
        T.write_json(p, {"held": sorted(held_ids), "when": time.strftime("%Y-%m-%d %H:%M:%S")})
    elif p.exists():
        try:
            p.unlink()
        except OSError:
            pass


# =========================================================================== one capture
def release(fs):
    mm = getattr(getattr(fs, "crops", None), "_mmap", None)
    fs.crops = None
    if mm is not None:
        try:
            mm.close()
        except Exception:  # noqa: BLE001
            pass


def reference_image(fs, n=10):
    """The mean of the best frames, as they are (no alignment: for measuring the disc only)."""
    idx = np.argsort(-np.where(fs.ok, fs.quality, -1))[:max(1, min(n, int(fs.ok.sum())))]
    acc = None
    for i in idx:
        im = to_lum(stack.prepare(fs, int(i)))
        acc = im if acc is None else acc + im
    return acc / len(idx)


def calibrate(T: DiscTool, rec, src, cfg, calibration, result, log):
    """The master dark (or bias), hot pixels and flat for a capture: (master, hot, flat)."""
    cc = cfg["calibration"]
    cache = calibration_cache(T, cfg)
    master = hot = flat = None
    if cc["use_darks"]:
        drec, kind = calib.find_dark(rec, calibration, float(cc["max_exposure_mismatch"]))
        if drec is not None:
            try:
                m = calib.build_master(drec, cache, int(cc["max_frames"]), log)
                if m.shape[:2] == (src.height, src.width) and m.ndim == (2 if src.channels == 1 else 3):
                    master = m if m.ndim == 2 else None
                    if master is not None:
                        hot = calib.hot_pixel_map(master, src.bayer, float(cc["hot_pixel_sigma"]))
                        result["calibration"] = {"type": kind, "file": drec.get("relpath"), "hot_pixels": int(hot.sum())}
            except Exception as e:  # noqa: BLE001
                result["warnings"].append(f"the {kind} could not be used: {type(e).__name__}: {e}")
    if master is None and src.channels == 1 and src.kind in ("ser", "avi_raw", "fits") and src.n_frames >= 15:
        med = calib.median_of_frames(src, 25)
        hot = calib.hot_pixel_map(med, src.bayer, float(cc["hot_pixel_sigma"]) + 2)
        result["calibration"] = {"type": "hot-pixel map from the lights", "hot_pixels": int(hot.sum())}
    if cc["use_flats"]:
        mt = flats.match(rec, calibration, float(cc["flat_max_days"]))
        if mt is not None:
            try:
                flat, frep = calib.build_flat(mt, cache, src.bayer, 0.0, int(cc["max_frames"]), log)
                if flat.shape[:2] != (src.height, src.width):
                    flat = None
                else:
                    result["flat"] = frep
                    if mt.get("note"):
                        result["warnings"].append(f"flat: {mt['note']}")
                    frep["check"] = flats.check(flat, mt, src.bayer)      # its dust and age
                    for f in frep["check"]:
                        if f["level"] == "warning":
                            result["warnings"].append(f"flat: {f['message']}")
            except Exception as e:  # noqa: BLE001
                result["warnings"].append(f"the flat could not be used: {type(e).__name__}: {e}")
                flat = None
    return master, hot, flat


def moon_mask_fn(ratio):
    """For extract_disc: the Moon's disc over the Sun, found again every MOON_EVERY frames."""
    state = {"i": -10 ** 9, "mask": None, "found": 0}

    def fn(i, lum):
        if i - state["i"] >= MOON_EVERY or state["mask"] is None or state["mask"].shape != lum.shape:
            m, _f = disks.moon_mask(lum, moon_ratio=ratio, grow_px=max(2.0, 0.01 * min(lum.shape)))
            state["i"] = i
            if m is not None:
                state["mask"] = m
                state["found"] += 1
        return state["mask"]
    fn.state = state
    return fn


def moon_ratio(t, site) -> float | None:
    if t is None:
        return None
    try:
        lat, lon, h = (site["lat"], site["lon"], site.get("h", 0.0)) if site else (0.0, 0.0, 0.0)
        c = sunmoon.circumstances(t, lat, lon, h)
        return float(c["sd_moon_deg"] / c["sd_sun_deg"])
    except Exception:  # noqa: BLE001
        return None


def north(fs, gear, fc, result, disc, offset=None, fallback=None) -> float | None:
    """The counter-clockwise rotation that puts celestial north up, or None when it isn't known: the
    camera's angle (a setting), else the disc's drift (tracking off), else `fallback` (a function
    returning {"how", "rotation_deg", ...} or None: lunarproc's north from the Moon's lit side).
    `offset`: orient.drift_offset_deg's answer (the Moon's own motion turns its drift from due west)."""
    if fc.get("camera_pa_deg") is not None:
        result["north"] = {"how": "the camera's angle (finish.camera_pa_deg)", "camera_pa_deg": fc["camera_pa_deg"]}
        return orient.north_from_camera(float(fc["camera_pa_deg"]))
    got = _north_from_drift(fs, gear, result, disc, offset)
    if got is None and fallback is not None:
        fb = fallback()
        if fb is not None and fb.get("rotation_deg") is not None:
            why = result.get("north", {}).get("how", "")
            result["north"] = dict(fb, drift_unused=why) if why else fb
            return float(fb["rotation_deg"])
    return got


def _north_from_drift(fs, gear, result, disc, offset=None) -> float | None:
    centres = getattr(fs, "centres", None) if disc else None
    if centres is None or fs.times is None:
        result["north"] = {"how": "unknown: " + ("a close-up has no drift to measure; set finish.camera_pa_deg"
                                                 if not disc else "the frames have no times")}
        return None
    cx, cy = centres
    ok = fs.ok & np.isfinite(cx)
    x = np.asarray(cx, np.float64)
    if gear and gear.get("mirrored"):
        x = -x                                         # the picture is flipped back: so is the drift
    d = orient.drift_direction(x[ok], np.asarray(cy)[ok], fs.times[ok])
    if gear and gear.get("tracking") is True and d.get("ok"):
        d["note"] = "the gear setup's mount tracks, but the disc drifted: taken as the sky's drift"
    if not d.get("ok"):
        result["north"] = {"how": f"unknown: {d.get('reason')}; set finish.camera_pa_deg", "drift": d}
        return None
    if offset is not None:
        d["own_motion"] = offset
        result["north"] = {"how": "the disc's drift (due west, less the body's own motion)", "drift": d}
        return orient.north_from_drift(d["angle_deg"] - float(offset["offset_deg"]))
    result["north"] = {"how": "the disc's drift (due west)", "drift": d}
    return orient.north_from_drift(d["angle_deg"])


def process_capture(T: DiscTool, rec, cfg, calibration, prog, out, prev=None, gear=None, keep_work=False,
                    keep_panel=False):
    """One capture into the run folder `out`. Returns the result (report.json's content); with
    keep_panel the stack stays in result["_panel"] for a mosaic or a colour set."""
    t0 = time.time()
    out = Path(out)
    site = T.site_of(cfg)
    result = {k: rec.get(k) for k in ("id", "kind", "frame_kind", "camera", "filter", "date", "start_utc",
                                      "duration_s", "n_frames", "gain", "exposure_ms", "files", "mosaic")}
    if T.colour_sets:
        result["colour_set"] = rec.get("colour_set")
    result.update(tool=T.tool, version=T.version, target=T.target, output=str(out), base=str(runs.base_of(out)),
                  previous=str(prev) if prev else None, warnings=[])
    if gear is not None:
        gear = dict(gear, mismatches=list(gear.get("mismatches") or []))
        result["gear"] = gear
    t_mid = capture_time(rec)
    ecl = eclipse_of(T, rec, cfg)
    if ecl:
        result["eclipse"] = {k: ecl[k] for k in ("type", "start", "end", "max", "how", "magnitude")}
        say = (f"taken during the {eclipse_name(T, ecl)} of {ecl['max']:%Y-%m-%d} "
               f"({ecl['how']}, {eclipse_window(ecl)})")
        if cfg["general"]["eclipse_frames"] != "process":
            result.update(status=HANDOFF, reason=f"{say}: {T.handoff_detail}; {T.tool} left them alone (set "
                                                 f"general.eclipse_frames = process to stack them here anyway)")
            result["warnings"].append(result["reason"])
            return finish_result(T, result, out, t0, rec, cfg)
        result["warnings"].append(f"{say}: {T.anyway_note}")
    work = Path(cfg["general"].get("work_dir") or tempfile.gettempdir()) / f"{T.tool}_{uuid.uuid4().hex[:10]}"
    prog.log(f"[{T.target}] {rec['id']}  ({rec.get('n_frames')} frames, {rec.get('camera') or 'camera unknown'})")
    src = fs = None
    try:
        files = rec["files"]
        src = sources.open_source(files if len(files) > 1 else files[0], bayer_hint=rec.get("bayer"))
        if src.bayer is None and src.channels == 1 and rec.get("bayer"):
            src.bayer = rec["bayer"]
        master, hot, flat = calibrate(T, rec, src, cfg, calibration, result, prog.log)
        kind = rec.get("frame_kind") or "disc"
        if kind == "surface":
            times = None
            try:
                times = src.timestamps()
            except Exception:  # noqa: BLE001
                times = None
            fs = stack.extract_surface(src.iter_frames(), src.n_frames, work, bayer=src.bayer, max_value=src.max_value,
                                       frame_shape=(src.height, src.width), times=times, path=source_of(rec),
                                       progress=prog.frames("reading frames"))
            st = {"status": "ok"}
            if ecl and T.mask_moon:
                result["warnings"].append("a close-up during an eclipse: the Moon's limb is not masked (whole-disc "
                                          "captures only)")
        else:
            mfn = moon_mask_fn(moon_ratio(t_mid, site)) if (ecl and T.mask_moon) else None
            fs, st = stack.extract_disc(src, work, progress=prog.frames("reading frames"), mask_fn=mfn)
            if mfn is not None:
                result["moon_masks_found"] = mfn.state["found"]
        if fs is None:
            result.update(status=st["status"], reason=st.get("reason"))
            prog.log(f"    skipped: {st.get('reason')}")
            return finish_result(T, result, out, t0, rec, cfg)
        fs.master, fs.hot = master, hot
        if master is not None:
            fs.fpn = None
        if flat is not None:
            flats.attach(fs, flat)
        result["extract"] = fs.info
        # ---- the gear check: the disc's size against the setup's image scale
        r_hint = fs.disc_radius
        if gear is not None:
            try:
                ref = reference_image(fs)
                fit = disks.fit_limb(ref, r_range=(0.8 * r_hint, 1.2 * r_hint) if r_hint else None)
                msg = gearcheck.disc_check(gear, T.body, t_mid, fit, site, fs.info.get("median_saturated_fraction", 0.0))
            except Exception as e:  # noqa: BLE001
                msg = None
                gear["disc_check"] = f"skipped: {type(e).__name__}: {e}"
            if gear.get("measured_scale_arcsec_px"):
                prog.log(f"    disc {2 * gear['disc']['radius_px']:.0f} px for {2 * gear['disc']['radius_arcsec']:.0f}\": "
                         f"{gear['measured_scale_arcsec_px']:.3f}\"/px"
                         + (f", effective focal length about {gear['implied_focal_mm']} mm" if gear.get("implied_focal_mm") else ""))
            if msg:
                gear["mismatches"].append(msg)
                if not gear.get("confirmed"):
                    result.update(status=GEAR_HELD, reason=f"gear check: {msg}")
                    prog.log(f"    held back: {msg}")
                    return result
                result["warnings"].append(f"gear check (confirmed): {msg}")
        out.mkdir(parents=True, exist_ok=True)
        # ---- stack
        sres, sinfo = stack.stack(fs, cfg["stack"], None, prog.log, prog.frames("aligning and stacking"))
        if sres is None:
            result.update(status="failed", reason=sinfo.get("reason"))
            return finish_result(T, result, out, t0, rec, cfg)
        result["stack"] = sinfo
        result["session_health"] = capture_health(T, fs, out, rec, prog)
        img, noise, scale = sres["image"], sres["noise"], float(sres["scale"])
        if sinfo["frames_contributing"] < 10:
            result["warnings"].append(f"only {sinfo['frames_contributing']} frames stacked: the result will be noisy")
        if gear and gear.get("mirrored"):
            img = np.ascontiguousarray(img[:, ::-1])
            noise = None if noise is None else np.ascontiguousarray(noise[:, ::-1])
            result["mirrored_corrected"] = True
        moon = None
        if ecl and kind != "surface" and T.mask_moon:
            lum = to_lum(img)
            moon, _mf = disks.moon_mask(lum, r_sun=(r_hint or 0) * scale or None, moon_ratio=moon_ratio(t_mid, site),
                                        grow_px=max(3.0, 0.01 * min(lum.shape)))
            result["moon_in_stack"] = moon is not None
        T.finish(T, result, out, img, noise, scale, cfg, gear, kind == "disc", fs, t_mid, site, moon,
                 r_hint * scale if r_hint else None, prog)
        result["capture_advice"] = capture_advice(T, fs, result, rec, out, prog)
        if keep_panel:
            result["_panel"] = {"image": img, "noise": noise, "scale": scale}
        result["status"] = "ok"
        prog.log(f"    done in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - one bad capture must not stop the batch
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    finally:
        if src is not None:
            src.close()
        if fs is not None:
            release(fs)
        if not keep_work and work.exists():
            shutil.rmtree(work, ignore_errors=True)
    return finish_result(T, result, out, t0, rec, cfg)


def capture_advice(T: DiscTool, fs, result, rec, out, prog) -> dict:
    """The capture's advice (astrocore.advisor): what to change next time (the f-ratio against
    the pixel size and the seeing, exposure and clipping, frames), in capture_advice.md/.json
    beside its results. Only advice."""
    from .. import advisor
    return advisor.capture(fs, result, rec, out, T.tool, prog.log,
                           T.advice_target(rec) if T.advice_target else T.target)


def capture_health(T: DiscTool, fs, out, rec, prog) -> dict:
    """The capture's session health report (astrocore.health): cloud, lost frames, seeing
    changes and drift through the capture, in session_health.md/.json beside its results."""
    from .. import health
    try:
        times = T.frame_times(rec, fs.n) if T.frame_times and rec is not None else None
        h = health.capture_report(fs, T.tool, Path(out).name.split("_processed")[0], times=times,
                                  fps=(rec or {}).get("fps"))
        health.write(out, h)
        prog.log(f"    session health: {h['summary']}")
        for f in h["findings"]:
            prog.log(f"      {f.get('start', '')} {f['message']}")
        return {"summary": h["summary"], "findings": h["findings"]}
    except Exception as e:  # noqa: BLE001 - a report must not stop processing
        return {"error": f"{type(e).__name__}: {e}"}


def finish_result(T: DiscTool, result, out, t0, rec=None, cfg=None):
    result["elapsed_s"] = round(time.time() - t0, 1)
    out = Path(out)
    result["images"] = [str(out / f) for f in IMAGE_FILES if (out / f).exists()]
    T.write_json(out / "report.json", {k: v for k, v in result.items() if not k.startswith("_")})
    if rec is not None:
        extra = {"status": result.get("status"), "previous": result.get("previous"),
                 "settings": T.non_defaults(cfg) if cfg else {}}
        if result.get("gear") is not None:
            extra["gear"] = result["gear"]
        if result.get("eclipse"):
            extra["eclipse"] = result["eclipse"]
        runs.write_session_info(out, dict(rec, target=T.target), T.tool, T.version, ["process"], None, extra)
    return result


# --------------------------------------------------------------------------- pieces of a finish
def write_linear(result, out, img, noise, scale) -> float:
    """stack_linear.tif and noise_linear.tif (32-bit float, the stack's 99.95th percentile at 1)."""
    norm = float(np.percentile(img, 99.95)) or 1.0
    sources.imwrite(out / "stack_linear.tif", (img / norm).astype(np.float32))
    if noise is not None:
        sources.imwrite(out / "noise_linear.tif", (noise / norm).astype(np.float32))
    result["linear"] = {"stack": "stack_linear.tif", "noise": "noise_linear.tif" if noise is not None else None,
                        "scale": round(float(scale), 4), "normalised_by": norm}
    return norm


def light_path(T: DiscTool, result, img, gear, r_hint) -> dict:
    """The processing path (lucky.lightpath): the setup's filter, else the picture's colour on the
    disc. Recorded in result["light"]; a disagreement is a warning and a note in the gear record."""
    from . import lightpath
    lum = to_lum(img)
    f0 = disks.fit_limb(lum, r_range=(0.85 * r_hint, 1.15 * r_hint) if r_hint else None)
    dmask = disks.circle_mask(lum.shape, f0["cx"], f0["cy"], 0.9 * f0["r"]) if f0.get("ok") else None
    seen = lightpath.guess(img, dmask) if T.body == "sun" else lightpath.guess(img, dmask, body=T.body)
    lp = lightpath.choose((gear or {}).get("light"), seen)
    result["light"] = lp
    if lp.get("disagreement"):
        result["warnings"].append(lp["disagreement"])
        if gear is not None:
            gear.setdefault("notes", []).append(lp["disagreement"])
    return lp


def rotation(T: DiscTool, result, how, fs, gear, fc, disc, t_mid, body_pa=None, offset=None, fallback=None):
    """The counter-clockwise rotation for finish.orientation `how`: None (as shot, or north not known:
    a warning), celestial north, or the body's north (`body_pa`: a function of the time giving
    (axis position angle, its record for the report), e.g. the Sun's P; offset and fallback: see
    north). Recorded in result["orientation"]."""
    rot = None
    nth = None if how == "as-shot" else north(fs, gear, fc, result, disc, offset, fallback)
    if how != "as-shot":
        if nth is None:
            result["warnings"].append(f"finish.orientation is {how}, but which way north lies isn't known "
                                      f"({result.get('north', {}).get('how')}): left as shot")
        elif how == "celestial":
            rot = nth
        else:
            got = body_pa(t_mid) if (body_pa is not None and t_mid is not None) else None
            if got is None:
                result["warnings"].append(f"no capture time for {T.possessive} axis: turned to celestial north "
                                          "instead" if T.body != "sun" else
                                          "no capture time for the Sun's P angle: turned to celestial north instead")
                rot = nth
            else:
                pa, rec_ = got
                rot = orient.body_rotation(nth, pa)
                result[T.body] = rec_
    result["orientation"] = {"asked": how, "rotation_deg": None if rot is None else round(rot, 3)}
    return rot


class _NoFrames:
    """A stand-in FrameSet for a mosaic or a colour set: no drift to measure north from."""
    centres = None
    times = None
    ok = None


# =========================================================================== mosaics
def process_mosaic(T: DiscTool, m, panels, cfg, prog, out, prev=None):
    """Assemble a mosaic's panel stacks (each a result with "_panel") into a full disc and finish it."""
    t0 = time.time()
    out = Path(out)
    mc = cfg["mosaic"]
    site = T.site_of(cfg)
    first = panels[0][0]
    result = {"id": m["id"], "kind": "mosaic", "panels": [r["id"] for r, _res in panels], "date": m.get("date"),
              "start_utc": first.get("start_utc"), "camera": first.get("camera"), "tool": T.tool,
              "version": T.version, "target": T.target, "output": str(out), "base": str(runs.base_of(out)),
              "previous": str(prev) if prev else None, "warnings": []}
    # the gear of the first panel whose disc was measured (one with no lit limb in it can't pick the setup)
    gear = next((res.get("gear") for _r, res in panels if (res.get("gear") or {}).get("measured_scale_arcsec_px")),
                panels[0][1].get("gear"))
    if gear is not None:
        result["gear"] = gear
    rec = {"id": m["id"], "files": [f for r, _res in panels for f in r.get("files", [])], "kind": "mosaic",
           "camera": first.get("camera"), "date": m.get("date"), "start_utc": first.get("start_utc")}
    try:
        imgs = [res["_panel"]["image"] for _r, res in panels]
        scale = float(panels[0][1]["_panel"]["scale"])
        t = capture_time(first)
        exp_r = None
        es = (gear or {}).get("measured_scale_arcsec_px") or (gear or {}).get("expected_scale_arcsec_px")
        if es and t is not None:
            exp_r, _how = M.expected_radius_px(T.body, t, es / scale, site)
        mos = M.assemble(imgs, rotate=bool(mc["rotate"]), brightness=mc["brightness"], blend_method=mc["blend"],
                         expected_r_px=exp_r, log=prog.log)
        result["mosaic"] = mos.report
        if mos.report.get("left_out"):
            result["warnings"].append(f"panels left out of the mosaic (no overlap found): {mos.report['left_out']}")
        if mos.report.get("seams_flagged"):
            result["warnings"].append(f"seams still visible between panels {mos.report['seams_flagged']}")
        d = mos.report.get("disc") or {}
        if d.get("reason"):
            result["warnings"].append(f"mosaic disc: {d['reason']}")
        out.mkdir(parents=True, exist_ok=True)
        img = mos.image.astype(np.float32)
        r_hint = d.get("r") or exp_r
        T.finish(T, result, out, img, None, scale, cfg, gear, False, _NoFrames(), t, site, None, r_hint, prog)
        sources.imwrite(out / "coverage.png", to_uint8(np.clip(mos.coverage.astype(np.float32) /
                                                              max(1, int(mos.coverage.max())), 0, 1)))
        result["status"] = "ok"
        prog.log(f"    mosaic of {len(imgs)} panels done in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    return finish_result(T, result, out, t0, rec, cfg)


# =========================================================================== colour sets
def process_colour(T: DiscTool, s, members, cfg, prog, out, prev=None):
    """A colour set: its channel stacks (each a result with "_panel"), registered onto the reference
    channel and combined into one colour picture (lucky.lrgb), then finished as a colour capture."""
    t0 = time.time()
    out = Path(out)
    cc = cfg["colour_sets"]
    site = T.site_of(cfg)
    by_id = {r["id"]: (r, res) for r, res in members}
    first = members[0][0]
    result = {"id": s["id"], "kind": "colour", "panels": [r["id"] for r, _res in members],
              "channels": dict(s["channels"]), "date": s.get("date"), "start_utc": first.get("start_utc"),
              "camera": first.get("camera"), "tool": T.tool, "version": T.version, "target": T.target,
              "output": str(out), "base": str(runs.base_of(out)), "previous": str(prev) if prev else None,
              "warnings": []}
    ref_ch = lrgb.reference_channel(s["channels"])
    gear = by_id[s["channels"][ref_ch]][1].get("gear")
    if gear is not None:
        result["gear"] = gear
    rec = {"id": s["id"], "files": [f for r, _res in members for f in r.get("files", [])], "kind": "colour",
           "camera": first.get("camera"), "date": s.get("date"), "start_utc": first.get("start_utc")}
    try:
        imgs, scales = {}, set()
        for ch, cid in s["channels"].items():
            p = by_id[cid][1]["_panel"]
            imgs[ch] = to_lum(np.asarray(p["image"], np.float32))
            scales.add(round(float(p["scale"]), 4))
        if len(scales) > 1:
            result["warnings"].append(f"the channels were stacked at different scales {sorted(scales)}: the "
                                      "reference channel's is kept")
        scale = float(by_id[s["channels"][ref_ch]][1]["_panel"]["scale"])
        reg, rrep = lrgb.register(imgs, ref_ch, rotate=bool(cc["rotate"]), local=bool(cc.get("local_align", True)),
                                  log=prog.log)
        result["registration"] = rrep
        missing = [c for c in ("R", "G", "B") if c not in reg]
        if missing:
            raise RuntimeError(f"the {', '.join(missing)} channel could not be registered on {ref_ch}")
        ref = reg[ref_ch]
        f0 = disks.fit_limb(ref)
        mask = disks.circle_mask(ref.shape, f0["cx"], f0["cy"], 0.95 * f0["r"]) if f0.get("ok") else None
        if mask is not None:
            lit = disks.lit_region(ref)
            if lit is not None:
                mask &= lit["mask"].astype(bool)
        img, crep = lrgb.combine(reg, mask, float(cc["lum_weight"]), log=prog.log)
        result["combine"] = crep
        out.mkdir(parents=True, exist_ok=True)
        t = capture_time(first)
        r_hint = f0.get("r") if f0.get("ok") else None
        T.finish(T, result, out, img, None, scale, cfg, gear, False, _NoFrames(), t, site, None, r_hint, prog)
        result["status"] = "ok"
        prog.log(f"    colour set {'+'.join(sorted(s['channels']))} done in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    return finish_result(T, result, out, t0, rec, cfg)


# =========================================================================== stage: process
def capture_end(T: DiscTool, rep, rid, res, out) -> list:
    status = res.get("status")
    for w in res.get("warnings", []):
        rep.warning(f"{rid}: {w}")
    if status == "failed":
        rep.error(f"{rid}: {res.get('reason')}")
    elif status == "no_target":
        rep.info(f"{rid}: {res.get('reason')}")
    elif status == GEAR_HELD:
        rep.warning(f"{rid}: held back, {res.get('reason')}")
    g = res.get("gear")
    if g is not None:
        rep.info(f"{rid}: {gearcheck.summary(g)}")
    images = [p for p in res.get("images", []) if Path(p).exists()]
    summary = {k: res.get(k) for k in ("status", "reason", "elapsed_s")}
    summary["frames"] = (res.get("stack") or {}).get("frames_contributing")
    if g is not None:
        summary["gear_setup"] = g.get("setup")
        summary["gear_check"] = gearcheck.status(g)
    rep.stage_done(summary, {"folder": str(out), "report": str(Path(out) / "report.json"), "images": images})
    rep.emit("capture_done", capture=rid, status=status, output=str(out))
    rep.session_done({"ok": "ok", "failed": "error", "no_target": "nothing", GEAR_HELD: "paused",
                      HANDOFF: "nothing"}.get(status, status), out)
    return images


def stage_process(T: DiscTool, cfg, cat, rep, select=None, mode="reprocess", keep_work=False, out_override=None,
                  gear_choice="auto", gear_confirmed=False, mosaic_select=None):
    """Process every selected capture, then the mosaics (and colour sets) whose members were all
    processed. Returns (status, summary, outputs); status ok | nothing | error | paused (gear check)."""
    todo, skipped, excluded = plan_captures(T, cat, select, mode, out_override)
    pending = read_pause(T, cfg) if (gear_confirmed and mode != "skip_done") else []
    if pending:
        before = len(todo)
        todo = [t for t in todo if t[0]["id"] in set(pending)]
        if before != len(todo):
            rep.info(f"continuing after the gear check: the {len(todo)} captures it held back "
                     f"({before - len(todo)} others already finished)")
    infos = gear_checks(T, [t[0] for t in todo], gear_choice, gear_confirmed, rep)
    held = [(rec, infos[rec["id"]]) for rec, _o, _p in todo if infos[rec["id"]]["mismatches"] and not gear_confirmed]
    if held:
        ids = {r["id"] for r, _i in held}
        todo = [t for t in todo if t[0]["id"] not in ids]
        for line in gearcheck.group_mismatches([(r["id"], i["mismatches"]) for r, i in held]):
            rep.warning(f"gear check, held back: {line}")
    if excluded:
        rep.info(f"{len(excluded)} captures set to process = no in catalog.csv")
    if skipped:
        rep.info(f"{len(skipped)} captures already have results (kept)")
    if not todo and not held:
        rep.warning("nothing to process")
        return "nothing", {"processed": 0, "skipped": len(skipped), "excluded": len(excluded)}, {}
    calibration = cat.get("calibration", [])
    mosaics = [m for m in cat.get("mosaics", []) if out_override is None
               and (mosaic_select is None or mosaic_select(m))]
    csets = [s for s in cat.get("colour_sets", []) if T.colour_sets and out_override is None
             and (mosaic_select is None or mosaic_select(s))]
    in_group = {pid: g["id"] for g in mosaics + csets for pid in g["panels"]}
    results, images, folders = [], [], {}
    if todo:
        rep.info(f"Processing {len(todo)} captures")
    by_id = {}
    for k, (rec, out, prev) in enumerate(todo, 1):
        rep.session_start(rec["id"], source_of(rec), out, rec.get("date"))
        if prev:
            rep.info(f"earlier result kept in {prev}")
        rep.stage_start("process", total=rec.get("n_frames"), text=f"capture {k} of {len(todo)}")
        res = process_capture(T, rec, cfg, calibration, rep, out, prev, infos[rec["id"]], keep_work,
                              keep_panel=rec["id"] in in_group)
        images += capture_end(T, rep, rec["id"], res, out)
        results.append(res)
        by_id[rec["id"]] = (rec, res)
        if res.get("status") == "ok" or (res.get("status") != GEAR_HELD and Path(out).exists()):
            folders[rec["id"]] = str(out)
        g = res.get("gear")
        if g is not None:
            rec["gear_setup"] = g.get("setup") or ""
            rec["gear_check"] = gearcheck.status(g)
    mres = []
    for kind, groups in (("mosaic", mosaics), ("colour", csets)):
        for m in groups:
            got = [by_id.get(pid) for pid in m["panels"]]
            if not all(g is not None and g[1].get("status") == "ok" and "_panel" in g[1] for g in got):
                continue
            base = Path(m["output"])
            out, prev = runs.plan_run_folder(base, T.version, mode)
            if out is None:
                continue
            rep.session_start(m["id"], str(Path(got[0][0]["files"][0]).parent), out, m.get("date"))
            if kind == "mosaic":
                rep.stage_start("process", total=len(got), text=f"mosaic of {len(got)} panels")
                res = process_mosaic(T, m, got, cfg, rep, out, prev)
            else:
                rep.stage_start("process", total=len(got), text=f"colour set of {len(got)} channels")
                res = process_colour(T, m, got, cfg, rep, out, prev)
            images += capture_end(T, rep, m["id"], res, out)
            mres.append(res)
            if res.get("status") == "ok":
                folders[m["id"]] = str(out)
    for r in results:
        r.pop("_panel", None)
    held_all = [(r["id"], i["mismatches"]) for r, i in held] + \
        [(r["id"], (r.get("gear") or {}).get("mismatches") or [r.get("reason")]) for r in results
         if r.get("status") == GEAR_HELD]
    if out_override is None:
        write_pause(T, cfg, [cid for cid, _m in held_all])
        save_catalog(T, cat, cfg, log=rep.warning)
    counts: dict = {}
    for r in results + mres:
        counts[r.get("status")] = counts.get(r.get("status"), 0) + 1
    summary = {"processed": len(results), "mosaics": sum(1 for r in mres if r.get("kind") == "mosaic"),
               "statuses": counts, "skipped": len(skipped), "excluded": len(excluded)}
    if T.colour_sets:
        summary["colour_sets"] = sum(1 for r in mres if r.get("kind") == "colour")
    hand = [r["id"] for r in results if r.get("status") == HANDOFF]
    if hand:
        summary["handed_to_eclipseproc"] = hand
    if held_all:
        summary["gear_held"] = held_all
    outputs = {"captures": folders, "images": images, "catalog_csv": str(catalog_dir(T, cfg) / "catalog.csv")}
    if held_all:
        status = "paused"
    elif counts.get("failed"):
        status = "error"
    elif counts.get("ok") or counts.get(HANDOFF):
        status = "ok"
    else:
        status = "nothing"
    return status, summary, outputs
