"""Scan a folder tree, classify planetary captures and calibration files, write a catalog.

The scan itself is astrocore.lucky.captures (shared with solarproc and lunarproc):
videos, still bursts (JPEG/TIFF/PNG, camera raw and FITS), calibration by folder name, SharpCap frame type or FITS IMAGETYP. planetproc adds what is
its own: the planet a folder names ("planet" in each record), its camera profiles (a name and the
Bayer pattern of raw AVIs that don't say), and the catalogue's columns.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from . import _lucky  # noqa: F401 - checks astrocore's version first
from astrocore.lucky import captures as _cap
from astrocore.lucky.captures import PROCESSED_NAME, RANK, _skip_dir, capture_date, within  # noqa: F401
from astrocore.lucky.captures import refresh_versions  # 'results' and 'latest' per capture
from .config import camera_profile


def detect_planet(rel_path, targets):
    """The planet a path names (a word of general.targets)."""
    return _cap.detect_target(rel_path, {t: [] for t in targets})


def library_root(folder, targets):
    """The photo library: the folder itself, or the folder above the planet folder it is inside
    (so --root may be the library or e.g. its Jupiter\\2022-10-20 folder)."""
    return _cap.library_root(folder, {t: [] for t in targets})


def video_record(path, cfg):
    """One video's record (astrocore.lucky.captures.video_record) with planetproc's camera profiles."""
    rec = _cap.video_record(Path(path))
    _planetproc_record(rec, cfg)
    return rec


def out_root_of(cfg, root=None):
    """The shared output folder: general.output_dir under the library, or an absolute path."""
    o = Path(cfg["general"]["output_dir"])
    return o if o.is_absolute() else Path(root or cfg["general"]["root"]) / o


def scan(cfg, log=print, progress=None, only=None):
    """Catalogue the library (general.root). With `only`, look for captures in that folder only
    (calibration folders of the library are always read)."""
    gen = cfg["general"]
    root = Path(gen["root"])
    out_root = out_root_of(cfg, root)
    cat = _cap.scan(root, {t: [] for t in gen["targets"]}, out_root, skip_dirs=gen["skip_dirs"],
                    calibration_dirs=gen.get("calibration_dirs", []), burst_gap_s=cfg["burst"]["max_gap_s"],
                    min_burst=cfg["burst"]["min_frames"], singles=False, probe_frames=False,
                    log=log, progress=progress, only=only)
    for rec in cat["captures"] + cat["calibration"]:
        _planetproc_record(rec, cfg)
    for rec in cat["captures"]:
        rec["planet"] = rec.pop("target", None)
    return cat


def _planetproc_record(rec, cfg):
    """planetproc's camera profiles on a record: the profile's name for the camera, and its Bayer
    pattern for a raw (mono-looking) video that doesn't name one."""
    if rec.get("error") or rec.get("source_kind") not in ("ser", "avi_raw", "video"):
        return
    inst = rec.get("camera")
    cam, prof = camera_profile(cfg, inst)
    if cam:
        rec["camera"] = cam
    if not rec.get("bayer") and prof.get("bayer") and (
            str(rec.get("colour_space", "")).upper().startswith("RAW") or rec.get("source_kind") == "avi_raw"):
        rec["bayer"] = prof["bayer"]


CSV_COLS = ["process", "id", "planet", "kind", "date", "camera", "start_utc", "duration_s", "n_frames", "fps",
            "width", "height", "bayer", "gain", "exposure_ms", "gear_setup", "gear_check", "results", "latest", "error"]


def _read_csv_edits(out_root):
    """Your edits in catalog.csv: {id: {"process": "yes"/"no", "planet": ...}}."""
    p = Path(out_root) / "catalog.csv"
    edits = {}
    if not p.exists():
        return edits
    try:
        with open(p, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                cid = (row.get("id") or "").strip()
                if cid:
                    edits[cid] = {"process": (row.get("process") or "yes").strip().lower(),
                                  "planet": (row.get("planet") or "").strip()}
    except (OSError, csv.Error, UnicodeDecodeError):
        return {}
    return edits


def apply_edits(cat, out_root, targets=None):
    """Apply catalog.csv edits (process = no, a corrected planet) to the catalogue records."""
    edits = _read_csv_edits(out_root)
    names = {t.lower(): t for t in (targets or [])} | {"unknown": "Unknown"}
    for c in cat["captures"]:
        e = edits.get(c["id"])
        if not e:
            c.setdefault("process", "yes")
            continue
        c["process"] = "no" if e["process"] in ("no", "n", "0", "false", "skip") else "yes"
        if e["planet"] and e["planet"].lower() in names:
            c["planet"] = names[e["planet"].lower()]
    return cat


def save_catalog(cat, out_root, log=print):
    """catalog.json (everything) and catalog.csv (one line per capture; edit 'process' and 'planet')."""
    from .events import write_json
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    refresh_versions(cat)
    write_json(out_root / "catalog.json", cat)
    try:
        with open(out_root / "catalog.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore")
            w.writeheader()
            for c in cat["captures"]:
                w.writerow({**c, "process": c.get("process", "yes")})
    except PermissionError:
        log(f"  could not update {out_root / 'catalog.csv'} (open in another program?); catalog.json is current")
    return out_root / "catalog.json"


def load_catalog(out_root, targets=None):
    with open(Path(out_root) / "catalog.json", encoding="utf-8") as f:
        cat = json.load(f)
    return apply_edits(cat, out_root, targets)
