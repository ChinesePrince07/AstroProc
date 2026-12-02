"""Finding and grouping the captures of the lucky-imaging tools (planetproc, solarproc
and lunarproc): video, still sequences, camera raw and FITS.

scan() walks a photo library and returns a catalogue {"captures", "calibration", "ignored"}:

* a **target folder** is one whose path names the target (a word of `targets`, e.g. Sun or Solar for
  solarproc; Moon or Lunar for lunarproc), and everything under it is looked at;
* **videos** (SER, AVI, MP4, MOV ...) are one capture each (a SER is preferred over an AVI or MP4
  of the same name), with SharpCap's or FireCapture's settings file read when it is there;
* **still files** of one kind (JPEG/TIFF/PNG, camera raw, FITS) in a folder are grouped into bursts:
  files of the same size and exposure no more than `burst_gap_s` apart; a group smaller than
  `min_burst` is ignored unless `singles` (each file then is a capture of its own, as a single raw
  of the Sun often is); a multi-frame FITS cube is a capture of its own;
* **calibration** (darks, bias, flats, flat-darks) is told by a folder name on its path (dark, darks,
  bias, offset, flat, flats, dark flats, flat darks ...; also under a calibration folder such as
  Cameras), by SharpCap's FrameType, or by a FITS file's IMAGETYP; it goes to "calibration" with its
  `cal_type`, for calib.find_dark and flats.match;
* each capture is **probed** (one frame from its middle): "frame_kind" is "disc" (the whole disc in
  the frame) or "surface" (a close-up), imgutil.frame_kind.

mosaic_groups() then puts close-ups taken one after another with the same camera, frame size and
gear into mosaics. The catalogue is saved as catalog.json and catalog.csv (one line per capture; set
process = no to leave one out, and later scans keep that edit) by save_catalog.

Records hold: id, relpath, target, kind (ser, avi, mp4, burst, single, cube ...), source_kind (ser,
avi_raw, video, images, raw, fits), files, n_frames, width, height, bayer, bit_depth, camera,
camera_model, lens_focal_mm, exposure_ms, gain, filter, start_utc, duration_s, date, output,
frame_kind; calibration records the same and cal_type.
"""
from __future__ import annotations

import csv
import datetime as dt
import fnmatch
import json
import os
import re
from pathlib import Path

PROCESSED_NAME = re.compile(r"(_pipp|_lapl\d|_ap\d+|_conv|_RS\d|drizzle|_stack|_final|_processed)", re.I)
RANK = {".ser": 0, ".mp4": 1, ".mov": 1, ".m4v": 1, ".mkv": 2, ".avi": 3, ".wmv": 4}
CAL_NAMES = {"dark": "dark", "darks": "dark", "bias": "bias", "biases": "bias", "offset": "bias",
             "offsets": "bias", "flat": "flat", "flats": "flat", "dark flats": "darkflat",
             "dark flat": "darkflat", "darkflat": "darkflat", "darkflats": "darkflat", "flat darks": "darkflat",
             "flat dark": "darkflat", "flatdark": "darkflat", "flatdarks": "darkflat"}
BURST_GAP_S = 8.0
MIN_BURST = 2
MOSAIC_GAP_S = 900.0
CSV_COLS = ["process", "id", "target", "kind", "frame_kind", "mosaic", "date", "camera", "filter", "start_utc",
            "duration_s", "n_frames", "width", "height", "bayer", "gain", "exposure_ms", "gear_setup", "gear_check",
            "eclipse", "results", "latest", "error"]


# --------------------------------------------------------------------------- small helpers
def _skip_dir(name: str, globs) -> bool:
    """A folder the scan never enters: any whose name starts with "_" (_processed, _tools, _reference,
    _plans...: the tools\' own and the library\'s reference material, never captures) or matches a glob."""
    return name.startswith("_") or any(fnmatch.fnmatch(name.lower(), g.lower()) for g in globs)


def _walk(root: Path, skip_globs):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _skip_dir(d, skip_globs))
        yield Path(dirpath), sorted(filenames)


def word_in(text: str, word: str) -> bool:
    return re.search(r"(^|[^a-z])" + re.escape(word.lower()) + r"([^a-z]|$)", text.lower()) is not None


def detect_target(rel_path, targets: dict) -> str | None:
    """The target a path names: `targets` maps a target to its words ({"Sun": ["sun", "solar"]})."""
    for part in Path(rel_path).parts:
        for name, words in targets.items():
            if any(word_in(part, w) for w in [name, *words]):
                return name
    return None


def cal_type_of(rel_parts) -> str | None:
    """The calibration kind a folder name on the path says (nearest folder first)."""
    for part in reversed(list(rel_parts)):
        t = CAL_NAMES.get(part.lower().strip().replace("_", " ").replace("-", " "))
        if t:
            return t
    return None


def frame_type_kind(text) -> str | None:
    """A FrameType / IMAGETYP value as a calibration kind (None for a light)."""
    t = str(text or "").lower()
    if not t or "light" in t:
        return None
    if "flat" in t and "dark" in t:
        return "darkflat"
    for k in ("bias", "offset", "dark", "flat"):
        if k in t:
            return "bias" if k == "offset" else k
    return None


def fmt_utc(t) -> str | None:
    if t is None:
        return None
    return dt.datetime.fromtimestamp(float(t), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_DATE = re.compile(r"(?<!\d)(\d{4})[-_.](\d{2})[-_.](\d{2})(?!\d)")


def capture_date(rel_parts, start_utc) -> str | None:
    """The session date: from the folder names (your own dating), else the capture's time (UTC)."""
    for part in reversed(list(rel_parts)):
        m = _DATE.search(part)
        if m:
            try:
                return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
            except ValueError:
                continue
    return start_utc[:10] if start_utc else None


def library_root(folder, targets: dict) -> Path:
    """The photo library: the folder itself, or the folder above the target folder it is inside
    (so --root may be the library or e.g. its Sun\\2026-05-01 folder)."""
    folder = Path(folder)
    parts = folder.parts
    for i, part in enumerate(parts):
        if i > 0 and detect_target(Path(part), targets):
            return Path(*parts[:i])
    return folder


def within(path, folder) -> bool:
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def utc_of(rec: dict) -> dt.datetime | None:
    s = rec.get("start_utc")
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


# --------------------------------------------------------------------------- records
def _sources():
    from . import sources
    return sources


def _file_time(p: Path, kind: str):
    """A still file's time (UNIX seconds, UTC): FITS DATE-OBS, else EXIF (camera clock, this
    computer's zone), else the filename, else the file's date."""
    S = _sources()
    try:
        if kind == "fits":
            ts = S.FitsSource([p]).timestamps()
            if ts is not None and len(ts):
                return float(ts[0])
        else:
            from .. import frames as F
            from .. import readers
            readers.install()
            ex = F.read_exif(p) or {}
            if ex.get("timestamp"):
                t = S.local_time_to_unix(ex["timestamp"])
                if t is not None:
                    return float(t)
    except Exception:  # noqa: BLE001 - an odd header is no reason to drop the file
        pass
    t = S.filename_time(p)
    return float(t) if t is not None else p.stat().st_mtime


def _meta_of(src) -> dict:
    d = _sources().describe(src)
    out = {"width": d.get("width"), "height": d.get("height"), "n_frames": d.get("n_frames"),
           "bayer": d.get("bayer"), "source_kind": d.get("kind"), "camera": d.get("camera"),
           "camera_model": d.get("camera"), "filter": d.get("filter"), "frame_type": d.get("frame_type"),
           "lens_focal_mm": d.get("focal_mm"),
           "bit_depth": getattr(src, "depth", None) or (8 if (d.get("max_value") or 0) <= 255 else 16)}
    if d.get("exposure_s") is not None:
        out["exposure_ms"] = round(float(d["exposure_s"]) * 1000.0, 4)
    if d.get("gain") is not None:
        out["gain"] = d["gain"]
    elif d.get("iso") is not None:
        out["gain"] = d["iso"]
    return {k: v for k, v in out.items() if v is not None}


def exif_meta(p: Path) -> dict:
    """Camera, exposure, ISO and lens focal length of a JPEG/TIFF/PNG from its EXIF."""
    try:
        from .. import frames as F
        from .. import readers
        readers.install()
        ex = F.read_exif(p) or {}
    except Exception:  # noqa: BLE001
        return {}
    out = {"camera": ex.get("camera"), "camera_model": ex.get("camera"), "lens_focal_mm": ex.get("focal_mm"),
           "gain": ex.get("iso")}
    if ex.get("exposure_s"):
        out["exposure_ms"] = round(float(ex["exposure_s"]) * 1000.0, 4)
    return {k: v for k, v in out.items() if v is not None}


_exif_meta = exif_meta              # the old name


def video_record(path: Path) -> dict:
    """One video's record: its source, SharpCap/FireCapture settings, frame count and times."""
    S = _sources()
    rec = {"files": [str(path)], "kind": path.suffix.lower().lstrip(".")}
    settings = S.read_sharpcap_settings(path)
    summ = S.settings_summary(settings)
    rec.update({k: summ[k] for k in ("gain", "exposure_ms", "colour_space", "temperature_c", "frame_type")
                if k in summ})
    flt = summ.get("filter") or filter_from_name(path.stem)
    if flt:
        rec["filter"] = flt
    if settings:
        rec["settings_file"] = settings.get("_file")
    try:
        src = S.open_source(str(path))
    except Exception as e:  # noqa: BLE001 - unreadable or unsupported
        rec["error"] = str(e)
        return rec
    try:
        rec.update(width=src.width, height=src.height, n_frames=src.n_frames, source_kind=src.kind,
                   bit_depth=getattr(src, "depth", None) or (8 if src.max_value <= 255 else 16), bayer=src.bayer)
        inst = getattr(src, "instrument", None)
        rec["camera"] = (inst or summ.get("camera") or "").strip() or None
        rec["camera_model"] = rec["camera"]
        start, end = S.parse_iso_utc(summ.get("start_utc")), S.parse_iso_utc(summ.get("end_utc"))
        try:
            ts = src.timestamps()
        except Exception:  # noqa: BLE001
            ts = None
        if ts is not None and len(ts):
            start, end = float(ts[0]), float(ts[-1])
        if start is None:
            start = getattr(src, "start_utc", None) or S.filename_time(path)
        if end is None and start is not None:
            if summ.get("duration_s"):
                end = start + summ["duration_s"]
            elif getattr(src, "fps", None):
                end = start + src.n_frames / src.fps
        rec["start_utc"] = fmt_utc(start)
        rec["duration_s"] = round(end - start, 3) if (start is not None and end is not None) else None
        fps = getattr(src, "fps", None)
        rec["fps"] = round(fps, 3) if fps else (round(src.n_frames / (end - start), 2)
                                                if start is not None and end is not None and end > start else None)
        if not rec.get("camera") and src.kind == "video":
            # a phone or camera video: the camera from a still of the same name beside it (its EXIF)
            sib = next((path.with_suffix(e) for e in (".jpg", ".JPG", ".jpeg") if path.with_suffix(e).exists()), None)
            ex = exif_meta(sib) if sib else {}
            rec["camera"] = ex.get("camera") or f"video {src.width}x{src.height}"
            rec["camera_model"] = ex.get("camera_model")
    finally:
        src.close()
    return rec


def filter_from_name(stem: str) -> str | None:
    """A colour filter named in a file's name, as FireCapture and others put it there
    ("Moon_221015_R", "moon-blue-2200", "jup_IR685"): one word of the name that lucky.lrgb.channel_of
    reads as R, G, B, L or IR. None when there is none, or more than one."""
    from .lrgb import channel_of
    words = [w for w in re.split(r"[_\-. ]+", str(stem)) if w and not w.isdigit()]
    hits = [w for w in words if channel_of(w) and (len(w) > 1 or w.isupper())]
    return hits[0] if len(hits) == 1 else None


def _family(ext: str) -> str | None:
    S = _sources()
    if ext in S.RAW_EXTS:
        return "raw"
    if ext in S.FITS_EXTS:
        return "fits"
    if ext in S.STILL_EXTS:
        return "images"
    return None


def still_groups(folder: Path, names, gap_s: float = BURST_GAP_S) -> tuple[list[dict], list[dict]]:
    """A folder's still files grouped into captures: (groups, ignored). Each group is a dict with
    "files", "times", "meta" (the first file's), "family"; a FITS cube is a group of its own."""
    S = _sources()
    items, ignored, cubes = [], [], []
    for n in names:
        p = folder / n
        fam = _family(p.suffix.lower())
        if fam is None or PROCESSED_NAME.search(n):
            continue
        try:
            src = S.open_source([p])
            meta = _meta_of(src)
            n_frames = src.n_frames
            src.close()
        except Exception as e:  # noqa: BLE001
            ignored.append({"file": str(p), "reason": f"unreadable: {e}"})
            continue
        if fam == "images":
            meta.update(exif_meta(p))
        t = _file_time(p, fam)
        if fam == "fits" and n_frames > 1:
            cubes.append({"files": [str(p)], "times": [t], "meta": meta, "family": fam, "cube": True})
            continue
        items.append((t, n, p, fam, meta))
    items.sort(key=lambda x: (x[3], x[0], x[1]))
    groups, cur = [], []

    def key(it):
        m = it[4]
        return (it[3], m.get("width"), m.get("height"), m.get("exposure_ms"), m.get("filter"), m.get("frame_type"))
    for it in items:
        if cur and (key(it) != key(cur[-1]) or it[0] - cur[-1][0] > gap_s):
            groups.append(cur)
            cur = []
        cur.append(it)
    if cur:
        groups.append(cur)
    out = [{"files": [str(i[2]) for i in g], "times": [i[0] for i in g], "meta": g[0][4], "family": g[0][3],
            "cube": False} for g in groups]
    return out + cubes, ignored


def probe(rec: dict) -> dict:
    """One frame from the middle of a capture: its kind ("disc" or "surface") and how bright it is."""
    from .imgutil import frame_kind, superpixel_lum, to_lum
    import numpy as np
    S = _sources()
    files = rec["files"]
    src = S.open_source(files if len(files) > 1 else files[0], bayer_hint=rec.get("bayer"))
    try:
        mid = max(0, src.n_frames // 2)
        fr = next((f for _, f in src.iter_frames([mid])), None)
        if fr is None:
            fr = next((f for _, f in src.iter_frames([0])), None)
        if fr is None:
            return {"probe_error": "no readable frame"}
        lum = superpixel_lum(fr) if (src.bayer and fr.ndim == 2) else to_lum(fr.astype(np.float32))
        return {"frame_kind": frame_kind(lum),
                "probe_peak": round(float(np.percentile(lum, 99.5)) / max(src.max_value, 1), 4)}
    finally:
        src.close()


# --------------------------------------------------------------------------- the scan
def scan(root, targets: dict, out_root=None, *, skip_dirs=(), calibration_dirs=("Cameras",),
         burst_gap_s: float = BURST_GAP_S, min_burst: int = MIN_BURST, singles: bool = True,
         probe_frames: bool = True, log=None, progress=None, only=None) -> dict:
    """Catalogue the library `root` (see the module notes). `out_root`: the shared output folder
    (default <root>/_processed), never scanned; each capture's "output" is its folder there:
    <out_root>/<rel folder>/<stem>. `only`: look for captures in that folder only (the library's
    calibration folders are always read)."""
    root = Path(root)
    out_root = Path(out_root) if out_root else root / "_processed"
    log = log or (lambda *a, **k: None)
    S = _sources()
    skip = list(skip_dirs) + [out_root.name]
    cal_roots = [c.lower() for c in calibration_dirs]
    captures, calibration, ignored = [], [], []
    walk_roots = [root]
    if only is not None and Path(only).resolve() != root.resolve():
        walk_roots = [Path(only)] + [root / c for c in calibration_dirs if (root / c).is_dir()]
    todo = []
    for wr in walk_roots:
        for folder, names in _walk(wr, skip):
            rel = folder.relative_to(root)
            top = rel.parts[0].lower() if rel.parts else ""
            target = detect_target(rel, targets)
            if target or top in cal_roots:
                todo.append((folder, names, rel, target, top in cal_roots))
    total = sum(len(n) for _, n, _, _, _ in todo) or 1
    done = 0

    def add(rec, rel, stem, target, is_cal_root):
        cal = cal_type_of(rel.parts) or frame_type_kind(rec.get("frame_type"))
        if cal or is_cal_root:
            rec["cal_type"] = cal or "unknown"
            calibration.append(rec)
            return
        rec["target"] = target
        rec["id"] = str(rel / stem).replace("\\", "/")
        rec["date"] = capture_date(rel.parts, rec.get("start_utc"))
        rec["output"] = str(out_root / rel / stem)
        captures.append(rec)

    for folder, names, rel, target, is_cal_root in todo:
        vids = {}
        for n in names:
            p = folder / n
            ext = p.suffix.lower()
            if ext in S.VIDEO_EXTS and not PROCESSED_NAME.search(n):
                k = p.stem.lower()
                if k not in vids or RANK.get(ext, 9) < RANK.get(vids[k].suffix.lower(), 9):
                    if k in vids:
                        ignored.append({"file": str(vids[k]), "reason": f"duplicate of {n}"})
                    vids[k] = p
                else:
                    ignored.append({"file": str(p), "reason": f"duplicate of {vids[k].name}"})
        for _k, p in sorted(vids.items()):
            done += 1
            if progress:
                progress(done, total, f"reading {p.name}")
            log(f"  reading {p.relative_to(root)}")
            rec = video_record(p)
            rec["relpath"] = str(p.relative_to(root))
            add(rec, rel, p.stem, target, is_cal_root)
        groups, bad = still_groups(folder, names, burst_gap_s)
        ignored += bad
        done += sum(len(g["files"]) for g in groups)
        if progress and groups:
            progress(min(done, total), total, f"reading {folder.name}")
        for g in groups:
            m, files = g["meta"], g["files"]
            first = Path(files[0])
            cal = cal_type_of(rel.parts) or frame_type_kind(m.get("frame_type"))
            if not g["cube"] and len(files) < min_burst and not singles and not (cal or is_cal_root):
                for f in files:
                    ignored.append({"file": f, "reason": "single image (not part of a burst)"})
                continue
            if g["cube"]:
                kind, stem = "cube", first.stem
            elif len(files) == 1:
                kind, stem = "single", first.stem
            else:
                kind, stem = "burst", f"{first.stem}_burst{len(files)}"
            t0, t1 = min(g["times"]), max(g["times"])
            rec = {**m, "files": files, "kind": kind, "relpath": str(rel / first.name),
                   "start_utc": fmt_utc(t0), "duration_s": round(t1 - t0, 3) if len(files) > 1 else None}
            if not g["cube"]:
                rec["n_frames"] = len(files)
            add(rec, rel, stem, target, is_cal_root)
    if probe_frames:
        for i, c in enumerate(captures):
            if c.get("error"):
                continue
            if progress:
                progress(i + 1, len(captures), f"looking at {Path(c['files'][0]).name}")
            try:
                c.update(probe(c))
            except Exception as e:  # noqa: BLE001
                c["probe_error"] = f"{type(e).__name__}: {e}"
    return {"root": str(root), "scanned_utc": fmt_utc(dt.datetime.now(dt.timezone.utc).timestamp()),
            "captures": captures, "calibration": calibration, "ignored": ignored}


# --------------------------------------------------------------------------- mosaics
def mosaic_groups(captures: list[dict], max_gap_s: float = MOSAIC_GAP_S, min_panels: int = 2,
                  same=("camera", "width", "height", "bayer", "filter", "gear_setup")) -> list[list[dict]]:
    """Close-ups (frame_kind "surface") taken one after another (each starting within `max_gap_s`
    of the one before), in the same folder, with the same camera, frame size, filter and gear: the
    panels of one mosaic. A capture with process = no, or with no start time, is in none. Returns
    the groups (each oldest first) of at least `min_panels`."""
    cands = [c for c in captures if c.get("frame_kind") == "surface" and not c.get("error")
             and c.get("process", "yes") != "no" and utc_of(c) is not None]
    cands.sort(key=lambda c: (str(Path(c["id"]).parent), *(str(c.get(k)) for k in same), utc_of(c)))
    groups, cur = [], []
    for c in cands:
        if cur:
            p = cur[-1]
            gap = (utc_of(c) - utc_of(p)).total_seconds()
            if (Path(c["id"]).parent != Path(p["id"]).parent or any(c.get(k) != p.get(k) for k in same)
                    or gap > max_gap_s):
                groups.append(cur)
                cur = []
        cur.append(c)
    if cur:
        groups.append(cur)
    return [g for g in groups if len(g) >= min_panels]


def mosaic_id(group: list[dict]) -> str:
    """A mosaic's id: its folder and the panels' first and last start times, <folder>/mosaic_HHMM-HHMM."""
    a, b = utc_of(group[0]), utc_of(group[-1])
    folder = str(Path(group[0]["id"]).parent).replace("\\", "/")
    name = f"mosaic_{a:%H%M}-{b:%H%M}"
    return f"{folder}/{name}" if folder not in ("", ".") else name


# --------------------------------------------------------------------------- the catalogue files
def read_edits(folder) -> dict:
    """Your edits in catalog.csv: {id: "yes" or "no"} (the process column)."""
    p = Path(folder) / "catalog.csv"
    edits = {}
    if not p.exists():
        return edits
    try:
        with open(p, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                cid = (row.get("id") or "").strip()
                if cid:
                    v = (row.get("process") or "yes").strip().lower()
                    edits[cid] = "no" if v in ("no", "n", "0", "false", "skip") else "yes"
    except (OSError, csv.Error, UnicodeDecodeError):
        return {}
    return edits


def apply_edits(cat: dict, folder) -> dict:
    edits = read_edits(folder)
    for c in cat["captures"]:
        c["process"] = edits.get(c["id"], c.get("process", "yes"))
    return cat


def refresh_versions(cat: dict) -> dict:
    """'results' (how many finished runs) and 'latest' (the newest result folder) per capture."""
    from .runs import results
    for c in cat["captures"]:
        found = results(Path(c["output"]))
        c["results"] = len(found)
        c["latest"] = str(found[-1]) if found else ""
    return cat


def save_catalog(cat: dict, folder, cols=CSV_COLS, log=None) -> Path:
    """catalog.json (everything) and catalog.csv (one line per capture; edit 'process') in `folder`."""
    from ..events import write_json
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    refresh_versions(cat)
    write_json(folder / "catalog.json", cat)
    try:
        with open(folder / "catalog.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(cols), extrasaction="ignore")
            w.writeheader()
            for c in cat["captures"]:
                w.writerow({**c, "process": c.get("process", "yes")})
    except PermissionError:
        if log:
            log(f"could not update {folder / 'catalog.csv'} (open in another program?); catalog.json is current")
    return folder / "catalog.json"


def load_catalog(folder) -> dict:
    with open(Path(folder) / "catalog.json", encoding="utf-8") as f:
        cat = json.load(f)
    return apply_edits(cat, folder)
