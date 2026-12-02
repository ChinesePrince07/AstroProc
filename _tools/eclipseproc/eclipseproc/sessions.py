"""Finding eclipse sessions and where their results go.

Matches the shared library layout used by planetproc:

    <library>\\_processed\\<Object>\\<YYYY-MM-DD>\\...

`--root` may be the whole photo library or a single eclipse folder. In the library:

* every folder whose name contains "eclipse" and holds raw files is a solar eclipse session;
* so is any other folder whose frames were taken during a solar eclipse (seen anywhere on
  Earth; the camera's time zone isn't known yet, so within 17 h of greatest eclipse) and show
  the Sun, a bright disc on a dark sky (`general.solar_by_date`);
* every folder whose frames were taken during a lunar eclipse, whatever its name, is a lunar
  session (`general.lunar_sessions`).

A folder found by its frames' dates holds them itself, or in calibration-style subfolders
(lights, darks, flats, bias ...), which then belong to it.
The library is the --root folder itself when it is the library, otherwise the
nearest parent that already has a _processed folder (else the parent folder).
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path


def _runs():
    """astrocore's sessions module, imported when first needed (it loads numpy, which `info`
    must not)."""
    from astrocore import sessions
    return sessions


def _frames():
    """frames (numpy, scipy) only when needed: `info` must start quickly."""
    from . import frames
    return frames




@dataclass
class Session:
    source: Path          # folder with the raw files (read only)
    name: str             # source folder name
    date: str             # YYYY-MM-DD from EXIF (or folder name), or "undated"
    out: Path             # results folder (planned per run: a stamped folder next to it)
    kind: str = "solar"   # "solar" or "lunar"
    fixed_out: bool = False  # --out named the folder: the first run writes there, unstamped

    def as_dict(self) -> dict:
        return {"source": str(self.source), "name": self.name, "date": self.date, "out": str(self.out),
                "kind": self.kind}


def _is_session_name(name: str, gen: dict) -> bool:
    low = name.lower()
    return (any(m.lower() in low for m in gen["session_match"])
            and not any(x.lower() in low for x in gen["session_exclude"]))


def _raw_files(folder: Path, limit: int | None = None) -> list[Path]:
    out = []
    for dirpath, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
        for f in sorted(files):
            if Path(f).suffix.lower() in _frames().RAW_EXTS:
                out.append(Path(dirpath) / f)
                if limit and len(out) >= limit:
                    return out
    return out


def find_sessions(root: Path, gen: dict) -> list[Path]:
    """Top-most folders under root matching the session name rules and holding raws."""
    if _is_session_name(root.name, gen) and _raw_files(root, gen["min_session_files"]):
        return [root]
    found = []
    for dirpath, dirs, _ in os.walk(root):
        keep = []
        for d in sorted(dirs):
            if d.startswith(("_", ".")):
                continue                       # outputs, tools, hidden folders
            p = Path(dirpath) / d
            if _is_session_name(d, gen):
                if len(_raw_files(p, gen["min_session_files"])) >= gen["min_session_files"]:
                    found.append(p)            # don't descend into a session
                continue
            keep.append(d)
        dirs[:] = keep
    return found


_LUNAR_CACHE: dict[str, dict | None] = {}


def lunar_eclipse_at(t: dt.datetime) -> dict | None:
    """The lunar eclipse a camera time (naive, any time zone) may belong to: one whose
    penumbral phase lies within 14 h of it (the camera's zone is not known yet)."""
    from astrocore import sunmoon as ephem
    key = t.date().isoformat()
    if key not in _LUNAR_CACHE:
        start = dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=26)
        e = ephem.lunar_eclipse(start, hours=76)
        _LUNAR_CACHE[key] = e if e["type"] else None
    e = _LUNAR_CACHE[key]
    if e is None:
        return None
    tu = t.replace(tzinfo=dt.timezone.utc)
    pad = dt.timedelta(hours=14)
    return e if e["P1"] - pad <= tu <= e["P4"] + pad else None


def lunar_session(folder: Path, gen: dict) -> dict | None:
    """The lunar eclipse a folder's raw frames were taken during, if any (a few spread-out
    frames are read: any of them in the eclipse's window counts)."""
    raws = _raw_files(folder)
    if len(raws) < gen["min_session_files"]:
        return None
    hint = any(w in str(folder).lower() for w in ("moon", "lunar", "eclipse", "luna"))
    found, short = None, hint
    for p in (raws[0], raws[len(raws) // 4], raws[len(raws) // 2], raws[3 * len(raws) // 4], raws[-1]):
        try:
            ex = _frames().read_exif(p)
        except Exception:  # noqa: BLE001 - unreadable file: try the next
            continue
        ts = ex.get("timestamp")
        if ex.get("exposure_s") is not None and float(ex["exposure_s"]) <= 8.0:
            short = True                        # Moon exposures, not deep-sky subframes
        if ts and found is None:
            try:
                found = lunar_eclipse_at(dt.datetime.fromisoformat(ts[:19]))
            except ValueError:
                found = None
    return found if (found and short) else None


def _has_raws_here(folder: Path) -> bool:
    try:
        return any(Path(f).suffix.lower() in _frames().RAW_EXTS for f in os.listdir(folder))
    except OSError:
        return False


# subfolders that belong to the folder above them: a session's frames sorted by kind
PART_NAMES = ("light", "lights", "dark", "darks", "flat", "flats", "bias", "biases", "offset", "offsets",
              "dark flat", "dark flats", "darkflat", "darkflats", "flat dark", "flat darks", "calibration",
              "calib", "cal", "raw", "raws", "sun", "moon", "corona", "partial", "totality", "contacts")


def _date_candidate(folder: Path) -> bool:
    """A folder that may be a session found by its frames' dates: it holds raw files itself, or
    its raw files are all in subfolders named like a session's parts (lights, darks ...)."""
    if _has_raws_here(folder):
        return True
    try:
        subs = [d for d in os.listdir(folder) if (folder / d).is_dir() and not d.startswith(("_", "."))]
    except OSError:
        return False
    with_raws = [d for d in subs if _has_raws_here(folder / d)]
    return bool(with_raws) and all(d.lower().strip() in PART_NAMES for d in with_raws) \
        and any(d.lower().strip() in ("light", "lights", "sun", "moon", "corona", "partial", "totality",
                                       "contacts", "raw", "raws") for d in with_raws)


_SOLAR_CACHE: dict[str, dict | None] = {}


def solar_eclipse_at(t: dt.datetime) -> dict | None:
    """The solar eclipse a camera time (naive, any time zone) may belong to: one (seen anywhere on
    Earth) whose greatest eclipse lies within 17 h of it (the camera's zone, up to 14 h off, is
    not known yet, and an eclipse lasts a few hours from first to last contact)."""
    from astrocore import sunmoon as ephem
    key = t.date().isoformat()
    if key not in _SOLAR_CACHE:
        start = dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=20)
        e = ephem.solar_eclipse(start, hours=64)
        _SOLAR_CACHE[key] = e if e["type"] else None
    e = _SOLAR_CACHE[key]
    if e is None:
        return None
    tu = t.replace(tzinfo=dt.timezone.utc)
    return e if abs((tu - e["max"]).total_seconds()) <= 17 * 3600 else None


def shows_the_sun(path: Path) -> bool:
    """Does this frame show the Sun (or the eclipsed Sun): a bright, compact, roundish object on a
    dark sky? A daylight scene is bright all over, a night sky has no big bright object."""
    import numpy as np
    from scipy import ndimage
    try:
        lum, _sat, _info = _frames().load_superpixel(Path(path))
    except Exception:  # noqa: BLE001 - unreadable: not evidence either way
        return False
    lum = np.asarray(lum, np.float32)
    if lum.size < 100:
        return False
    hi = float(np.percentile(lum, 99.95))
    sky = float(np.median(lum))
    if hi <= 0 or sky > 0.08 * hi:                 # the sky is not dark next to the brightest object
        return False
    bright = lum > (sky + 0.25 * (hi - sky))
    labels, n = ndimage.label(bright)
    if n == 0:
        return False
    sizes = ndimage.sum(bright, labels, range(1, n + 1))
    k = int(np.argmax(sizes)) + 1
    area = float(sizes[k - 1])
    frac = area / lum.size
    if not (2e-4 <= frac <= 0.5):                   # a star is far smaller; daylight far bigger
        return False
    blob = labels == k
    ys, xs = np.nonzero(blob)
    w, h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    if min(w, h) < 0.3 * max(w, h):                 # a streak (a lit edge, a cable), not the Sun
        return False
    r = 0.5 * max(w, h)
    filled = float(ndimage.binary_fill_holes(blob).sum())   # the ring of fire counts with its hole
    return filled / (math.pi * r * r) >= 0.12       # a disc, a ring, a crescent or the corona


_EXIF: dict[Path, dict] = {}


def _exif(p: Path) -> dict:
    if p not in _EXIF:
        try:
            _EXIF[p] = _frames().read_exif(p)
        except Exception:  # noqa: BLE001 - unreadable file
            _EXIF[p] = {}
    return _EXIF[p]


SUN_HINTS = ("eclipse", "solar", "sun", "sonne", "soleil")


def solar_session(folder: Path, gen: dict) -> dict | None:
    """The solar eclipse a folder's raw frames were taken during, if any, and only if they show
    the Sun (or its path says so: "sun", "solar", "eclipse" ...)."""
    if any(x.lower() in folder.name.lower() for x in gen["session_exclude"]):
        return None
    raws = _raw_files(folder)
    if len(raws) < gen["min_session_files"]:
        return None
    sample = [raws[int(i * (len(raws) - 1) / 8)] for i in range(9)]
    found, during = None, []
    for p in dict.fromkeys(sample):
        ts = _exif(p).get("timestamp")
        if not ts:
            continue
        try:
            e = solar_eclipse_at(dt.datetime.fromisoformat(ts[:19]))
        except ValueError:
            continue
        if e is not None:
            found = found or e
            during.append(p)
    if found is None:
        return None
    if any(w in str(folder).lower() for w in SUN_HINTS):
        return found
    # no name to go by: the Sun must be in the pictures (two of the frames taken during it)
    seen = 0
    for p in during[:4]:
        ex = _exif(p)
        if ex.get("exposure_s") is not None and float(ex["exposure_s"]) > 8.0:
            continue                                # a long night exposure is not the Sun
        if shows_the_sun(p):
            seen += 1
            if seen >= min(2, len(during)):
                return found
    return None


def find_solar_by_date(root: Path, gen: dict, skip: list[Path]) -> list[Path]:
    """Top-most folders under root (or root itself) whose raw frames were taken during a solar
    eclipse and show the Sun; sessions found by name (`skip`) and output/tool folders are left out."""
    if not gen.get("solar_by_date", True):
        return []
    skip_set = {Path(p).resolve() for p in skip}
    if skip_set and any(root.resolve() == s or s in root.resolve().parents for s in skip_set):
        return []
    if _date_candidate(root) and solar_session(root, gen):
        return [root]
    found = []
    for dirpath, dirs, _ in os.walk(root):
        keep = []
        for d in sorted(dirs):
            p = Path(dirpath) / d
            if d.startswith(("_", ".")) or p.resolve() in skip_set:
                continue
            if _date_candidate(p) and solar_session(p, gen):
                found.append(p)                 # (its subfolders, e.g. darks, belong to it)
                continue
            keep.append(d)
        dirs[:] = keep
    return found


def find_lunar_sessions(root: Path, gen: dict, skip: list[Path]) -> list[Path]:
    """Top-most folders under root (or root itself) whose raw frames were taken during a
    lunar eclipse; solar sessions (`skip`) and output/tool folders are left out."""
    if not gen.get("lunar_sessions", True):
        return []
    skip_set = {Path(p).resolve() for p in skip}
    if root.resolve() not in skip_set and _date_candidate(root) and lunar_session(root, gen):
        return [root]
    found = []
    for dirpath, dirs, _ in os.walk(root):
        keep = []
        for d in sorted(dirs):
            p = Path(dirpath) / d
            if d.startswith(("_", ".")) or p.resolve() in skip_set:
                continue
            if _date_candidate(p) and lunar_session(p, gen):
                found.append(p)                 # (its subfolders, e.g. darks, belong to it)
                continue
            keep.append(d)
        dirs[:] = keep
    return found


def session_date(folder: Path, sample: int = 25) -> str:
    """Most common EXIF date among a spread of raw files; else from the folder name."""
    raws = _raw_files(folder)
    if raws:
        step = max(1, len(raws) // sample)
        dates = collections.Counter()
        for p in raws[::step][:sample]:
            try:
                ts = _frames().read_exif(p).get("timestamp")
            except Exception:  # noqa: BLE001 - unreadable file: just skip it
                ts = None
            if ts:
                dates[ts[:10]] += 1
        if dates:
            return dates.most_common(1)[0][0]
    return date_from_name(folder.name) or "undated"


def date_from_name(name: str) -> str | None:
    """A date in a folder name ("2024-04-08", "20240408", "08APR24" style): astrocore.sessions'."""
    return _runs().date_from_name(name)


def library_root(root: Path, gen: dict, root_is_session: bool = False) -> Path:
    outdir = gen["output_dirname"]
    if not _is_session_name(root.name, gen) and not root_is_session:
        return root                            # --root is the library itself
    for parent in [root.parent, *root.parent.parents]:
        if (parent / outdir).is_dir():
            return parent
    return root.parent


def resolve_sessions(root: Path, settings: dict, out_override: Path | None = None,
                     only: list[Path] | None = None) -> tuple[Path, list[Session]]:
    """Return (library folder, sessions with their output folders)."""
    gen = settings["general"]
    if only:
        folders = [(Path(p), "lunar" if (not _is_session_name(Path(p).name, gen) or "lunar" in Path(p).name.lower())
                    and lunar_session(Path(p), gen) else "solar") for p in only]
    else:
        solar = find_sessions(root, gen)
        solar += find_solar_by_date(root, gen, solar)
        folders = [(p, "solar") for p in solar] + [(p, "lunar") for p in find_lunar_sessions(root, gen, solar)]
    lib = library_root(root, gen, root_is_session=any(Path(f).resolve() == root.resolve() for f, _ in folders))
    sessions = []
    for f, kind in folders:
        sessions.append(Session(source=f, name=f.name, date=session_date(f), out=Path(), kind=kind))
    by_date = collections.Counter((s.kind, s.date) for s in sessions)
    for s in sessions:
        base = lib / gen["output_dirname"] / (gen.get("lunar_object_name", "Lunar Eclipse") if s.kind == "lunar"
                                              else gen["object_name"])
        sub = s.date if by_date[(s.kind, s.date)] == 1 else f"{s.date} - {s.name}"
        s.out = Path(out_override) if (out_override and len(sessions) == 1) else base / sub
        s.fixed_out = bool(out_override and len(sessions) == 1)
    if out_override and len(sessions) > 1:
        raise ValueError("--out can only be used with a single session")
    return lib, sessions


def session_id(s: Session) -> str:
    """The id a session is picked by with --only: "<object>/<folder>", e.g. "Solar Eclipse/2024-04-08"
    (the name of its results folder under _processed)."""
    return f"{s.out.parent.name}/{s.out.name}"


def pick_sessions(sessions: list[Session], only) -> list[Session]:
    """The sessions --only names: "Solar Eclipse/2024-04-08" for one, "Lunar Eclipse" for every one of
    a kind. A name that matches nothing is a ValueError."""
    wanted = [p.strip().strip("/\\").replace("\\", "/") for raw in only for p in str(raw).split(";") if p.strip()]
    picked, missing = [], []
    for w in wanted:
        hit = [s for s in sessions if session_id(s).lower() == w.lower() or s.out.parent.name.lower() == w.lower()]
        if not hit:
            missing.append(w)
        picked += [s for s in hit if s not in picked]
    if missing:
        known = ", ".join(session_id(s) for s in sessions) or "none"
        raise ValueError("--only: no eclipse called " + ", ".join(f"'{m}'" for m in missing) + f" (found: {known})")
    return [s for s in sessions if s in picked]


def session_items(sessions: list[Session], newest_done=None) -> list[dict]:
    """The list command's items (astrocore.choose format): one per kind, one per eclipse."""
    items, kinds = [], {}
    for s in sessions:
        kinds.setdefault(s.out.parent.name, []).append(s)
    for kind in sorted(kinds):
        group = sorted(kinds[kind], key=lambda s: s.out.name)
        items.append({"id": kind, "parent": None, "label": kind, "kind": "object",
                      "detail": f"{len(group)} eclipse{'s' if len(group) != 1 else ''}", "done": None})
        for s in group:
            items.append({"id": session_id(s), "parent": kind, "label": s.out.name, "kind": "session",
                          "detail": f"{s.kind}, from {s.name}", "done": newest_done(s) if newest_done else None})
    return items


def write_session_info(s: Session, tool: str, version: str, reused: dict | None = None,
                       stages: list[str] | None = None) -> None:
    s.out.mkdir(parents=True, exist_ok=True)
    prev = {}
    if (s.out / "session.json").exists():
        try:
            prev = json.loads((s.out / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
    info = {**{k: prev[k] for k in ("gear", "site") if k in prev}, **s.as_dict(), "tool": tool, "version": version,
            "updated": dt.datetime.now().isoformat(timespec="seconds"),
            "reused": {**prev.get("reused", {}), **(reused or {})},
            "stages_run": sorted(set(prev.get("stages_run", [])) | set(stages or []))}
    (s.out / "session.json").write_text(json.dumps(info, indent=2), encoding="utf-8")


def record_gear(out: Path, gear: dict) -> None:
    """The gear check's outcome in session.json (the full record is gear.json)."""
    record_session(out, "gear", gear)


def record_session(out: Path, key: str, value) -> None:
    """One more entry in session.json, kept when later stages rewrite it."""
    p = out / "session.json"
    try:
        info = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        info = {}
    info[key] = value
    p.write_text(json.dumps(info, indent=2), encoding="utf-8")


def stages_done(folder: Path, stages: list[str]) -> list[str]:
    return [st for st in stages if has_outputs(folder, st)]


# --------------------------------------------------------------------------- run folders (archival)

STAGE_MARKERS = {"inventory": "manifest.csv", "calibrate": "calibration/calibration.json",
                 "hdr": ("hdr/report.json", "ring/report.json", "lunar/report.json"),   # corona / ring / HDR Moon
                 "composite": "composite/report.json", "timelapse": "timelapse/report.json"}


def run_folders(base: Path) -> list[Path]:
    """The session's run folders, oldest first (astrocore's run folders)."""
    return _runs().run_folders(base)


def has_outputs(folder: Path, stage: str) -> bool:
    return _runs().has_outputs(folder, stage, STAGE_MARKERS)


def plan_run_folder(base: Path, stages: list[str], version: str, overwrite: bool = False,
                    now: dt.datetime | None = None, stamp_first: bool = True) -> tuple[Path, Path | None]:
    """Where this run writes, and which earlier run folder supplies earlier stages: astrocore's
    plan_run_folder with eclipseproc's stages. Every run gets its own stamped folder,
    <base>_processed-YYYYMMDD-HHMM_v<version>; a run that only adds missing stages continues in
    the newest one; --overwrite writes into it."""
    return _runs().plan_run_folder(base, stages, version, overwrite, now, stamp_first, outputs=has_outputs)


def reuse_earlier_stages(out: Path, source: Path, stages: list[str], all_stages: list[str]) -> dict:
    """Bring in what earlier stages produced, without repeating them (astrocore.sessions'): the
    manifest, summary and gear record copied, so each run folder documents what it used; the
    calibration masters, HDR, ring, lunar and composite results referenced by path."""
    from astrocore.sessions import reuse_earlier_stages as _reuse
    return _reuse(out, source, stages, all_stages, files=("manifest.csv", "summary.json", "gear.json"),
                  has_inventory=lambda folder: has_outputs(folder, "inventory"),
                  resolvers=(("calibrate", "calibration", resolve_calibration), ("hdr", "hdr", resolve_hdr),
                             ("hdr", "ring", resolve_ring), ("hdr", "lunar", resolve_lunar),
                             ("composite", "composite", resolve_composite)))


def _resolve(folder: Path, sub: str, marker: str, key: str) -> Path | None:
    return _runs().resolve_output(folder, sub, marker, key)


def resolve_calibration(folder: Path) -> Path | None:
    """The calibration folder this run folder uses (its own, or a reused one)."""
    return _runs().resolve_calibration(folder)


def resolve_hdr(folder: Path) -> Path | None:
    """The hdr folder this run folder uses (its own, or one from an earlier run)."""
    return _resolve(folder, "hdr", "report.json", "hdr")


def resolve_ring(folder: Path) -> Path | None:
    """The ring (annular eclipse) folder this run folder uses (its own, or one from an earlier run)."""
    return _resolve(folder, "ring", "report.json", "ring")


def resolve_lunar(folder: Path) -> Path | None:
    """The lunar (HDR Moon) folder this run folder uses (its own, or one from an earlier run)."""
    return _resolve(folder, "lunar", "report.json", "lunar")


def resolve_composite(folder: Path) -> Path | None:
    """The composite folder this run folder uses (its own, or one from an earlier run)."""
    return _resolve(folder, "composite", "report.json", "composite")


def session_kind(out: Path) -> str:
    """"solar" or "lunar", from a run folder's session.json (older ones: solar)."""
    try:
        return json.loads((out / "session.json").read_text(encoding="utf-8")).get("kind") or "solar"
    except (OSError, ValueError):
        return "solar"
