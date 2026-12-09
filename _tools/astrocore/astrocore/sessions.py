"""Finding targets and nights, and where their results go.

Matches the shared library layout used by planetproc and eclipseproc:

    <library>\\_processed\\<Object>\\<YYYY-MM-DD>\\...        one night (a session)
    <library>\\_processed\\<Object>\\combined\\<optics>\\...  all nights together

A target is a folder whose name starts with a catalogue designation
("M42 - Great Orion Nebula", "NGC 7000", ...), or with general.target_mode
"any" every top-level folder of the library with raw files. Its raw files are split into
nights by their EXIF time, whatever subfolders they are in: frames before
noon (general.night_split_hour) belong to the night that began the evening
before. `--root` may be the whole photo library or one target folder.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import frames as _frames

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


@dataclass
class Session:
    target: Path            # target folder (read only)
    object: str             # object name used for the output folder
    night: str              # YYYY-MM-DD (evening the night began), or "undated"
    files: list[str] = field(default_factory=list)
    out: Path = Path()      # the folder this run writes (a stamped run folder)
    base: Path = Path()     # <library>\_processed\<object>\<night>: the run folders sit next to it
    small: bool = False     # fewer frames than a normal night: processed with relaxed minimums
    fixed_out: bool = False  # --out named the folder: the first run writes there, unstamped

    @property
    def name(self) -> str:
        return f"{self.object} {self.night}"

    @property
    def date(self) -> str:
        return self.night

    @property
    def source(self) -> Path:
        return self.target

    def as_dict(self) -> dict:
        return {"source": str(self.target), "name": self.name, "object": self.object, "date": self.night,
                "files": len(self.files), "out": str(self.out)}


@dataclass
class Combined:
    """All nights of one target together (the integrate stage)."""
    target: Path
    object: str
    sessions: list[Session]
    out: Path = Path()
    base: Path = Path()
    fixed_out: bool = False
    chosen: bool = False    # --only picked some of the target's nights: combined from those alone

    @property
    def name(self) -> str:
        return f"{self.object} combined"

    @property
    def date(self) -> str:
        return "combined"

    @property
    def source(self) -> Path:
        return self.target

    def as_dict(self) -> dict:
        d = {"source": str(self.target), "name": self.name, "object": self.object, "date": "combined",
             "nights": [s.night for s in self.sessions], "out": str(self.out)}
        if self.chosen:
            d["nights_chosen"] = True          # only the nights picked with --only, not every night
        return d


# --------------------------------------------------------------------------- targets

def is_target_name(name: str, gen: dict) -> bool:
    low = name.lower()
    if any(low == x.lower() for x in gen["target_include"]):
        return True
    if any(re.search(x, name, re.I) for x in gen["target_exclude"]):
        return False
    return any(re.search(x, name, re.I) for x in gen["target_match"])


def is_calibration_name(name: str) -> bool:
    from .calib_library import kind_from_text
    return bool(kind_from_text(name)) or "calib" in name.lower()


def _skip_dir(d: str, gen: dict) -> bool:
    return (d.startswith(("_", ".")) or d.lower() in {c.lower() for c in gen["calibration_dirs"]}
            or any(re.search(x, d, re.I) for x in gen.get("skip_folders", [])))


# Extra places frames come from (video frames, a JPEG-only folder ...): functions
# fn(folder, found, limit, exclude) -> list of paths, run in order after the normal search.
_FILE_SOURCES: list = []


def register_file_source(fn) -> None:
    if fn not in _FILE_SOURCES:
        _FILE_SOURCES.append(fn)


def raw_files(folder: Path, limit: int | None = None, exclude: Path | None = None) -> list[Path]:
    """Frames under a folder: every registered frame format (frames.FRAME_EXTS), then
    whatever the registered file sources add."""
    out = _frame_files(folder, limit, exclude)
    for src in _FILE_SOURCES:
        if limit and len(out) >= limit:
            break
        out = src(folder, out, limit, exclude)
    return out


def _frame_files(folder: Path, limit: int | None, exclude: Path | None) -> list[Path]:
    out = []
    for dirpath, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
        if exclude is not None and Path(dirpath).resolve() == exclude:
            dirs[:] = []
            continue
        for f in sorted(files):
            if Path(f).suffix.lower() in _frames.FRAME_EXTS:
                out.append(Path(dirpath) / f)
                if limit and len(out) >= limit:
                    return out
    return out


def _has_raw_here(folder: Path) -> bool:
    try:
        return any(e.is_file() and Path(e.name).suffix.lower() in _frames.FRAME_EXTS for e in os.scandir(folder))
    except OSError:
        return False


def _looks_like_library(p: Path, gen: dict) -> bool:
    return (p / gen["output_dirname"]).is_dir() or any((p / c).is_dir() for c in gen["calibration_dirs"])


def _excluded(name: str, gen: dict) -> bool:
    if any(name.lower() == x.lower() for x in gen["target_include"]):
        return False
    return any(re.search(x, name, re.I) for x in gen["target_exclude"])


def is_target_root(root: Path, gen: dict) -> bool:
    """Whether --root is one target folder (rather than the library)."""
    if is_target_name(root.name, gen):
        return True
    if gen.get("target_mode", "catalogue") != "any":
        return False
    if _looks_like_library(root, gen):
        return False
    # raw files right in the folder, or a library above it: a target
    return _has_raw_here(root) or any(_looks_like_library(p, gen) for p in root.parents)


def find_targets(root: Path, gen: dict) -> list[Path]:
    """Top-most folders under root whose names are targets and that hold raw files
    (general.target_mode "any": every top-level folder with raw files)."""
    if is_target_root(root, gen):
        return [root] if raw_files(root, 1) else []
    found = []
    if gen.get("target_mode", "catalogue") == "any":
        for d in sorted(os.listdir(root)):
            p = root / d
            if not p.is_dir() or _skip_dir(d, gen) or _excluded(d, gen):
                continue
            if is_calibration_name(d) and gen.get("calibration_auto_dirs", True) and not is_target_name(d, gen):
                continue
            if raw_files(p, 1):
                found.append(p)
        return found
    for dirpath, dirs, _ in os.walk(root):
        keep = []
        for d in sorted(dirs):
            if _skip_dir(d, gen):
                continue
            p = Path(dirpath) / d
            if is_target_name(d, gen):
                if raw_files(p, 1):
                    found.append(p)             # don't descend into a target
                continue
            keep.append(d)
        dirs[:] = keep
    return found


def library_root(root: Path, gen: dict) -> Path:
    """The photo library: --root itself, unless --root is a target folder inside it."""
    if not is_target_root(root, gen):
        return root
    for parent in [root.parent, *root.parent.parents]:
        if (parent / gen["output_dirname"]).is_dir() or any((parent / c).is_dir() for c in gen["calibration_dirs"]):
            return parent
    return root.parent


def date_from_name(name: str) -> str | None:
    m = re.search(r"(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})", name)
    if m:
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s*([A-Za-z]{3})\s*(\d{2,4})", name)       # 08DEC21
    if m and m[2].upper() in MONTHS:
        year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        try:
            return dt.date(year, MONTHS[m[2].upper()], int(m[1])).isoformat()
        except ValueError:
            pass
    return None


def split_nights(files: list[Path], exif: dict[str, dict], split_hour: int) -> dict[str, list[str]]:
    nights: dict[str, list[str]] = defaultdict(list)
    for p in files:
        ts = exif.get(str(p), {}).get("timestamp", "")
        night = _frames.night_of(ts, split_hour) if ts else ""
        if not night:
            night = next((d for d in (date_from_name(x) for x in reversed(p.parts[:-1])) if d), "undated")
        nights[night].append(str(p))
    return dict(nights)


def resolve_sessions(root: Path, settings: dict, cache, out_override: Path | None = None,
                     only_targets: list[Path] | None = None, only_nights: list[str] | None = None,
                     progress=None, warn=None, only: list[str] | None = None
                     ) -> tuple[Path, list[Session], list[Combined]]:
    """Return (library folder, sessions (one per target and night), combined units (one per target)).

    only: --only ids (astrocore.choose): "Target" for every night of a target, "Target/YYYY-MM-DD"
    for one night. Exactly what's named is processed, and a target with some of its nights named
    is combined from those nights alone (Combined.chosen). An id that matches nothing is a
    ValueError."""
    from .choose import parse_only
    gen = settings["general"]
    lib = library_root(root, gen)
    picked = parse_only(only)
    targets = [Path(p) for p in only_targets] if only_targets else find_targets(root, gen)
    if picked is not None:
        missing = sorted(set(picked) - {t.name.lower() for t in targets})
        if missing:
            raise ValueError("--only: no target folder called " + ", ".join(f"'{m}'" for m in missing)
                             + " in " + str(root))
        targets = [t for t in targets if t.name.lower() in picked]
    # two folders with the same name would write to the same output folders: keep the one
    # nearest the top of the library and say so
    by_name: dict[str, Path] = {}
    for t in sorted(targets, key=lambda p: (len(p.parts), str(p))):
        if t.name.lower() in by_name:
            if warn:
                warn(f"two target folders named '{t.name}': using {by_name[t.name.lower()]}, leaving out {t} "
                     "(rename one, or add its folder to general.skip_folders)")
            continue
        by_name[t.name.lower()] = t
    targets = [t for t in targets if by_name.get(t.name.lower()) == t]
    out_base = lib / gen["output_dirname"]
    sessions, combined = [], []
    for t in targets:
        files = raw_files(t, exclude=out_base.resolve())
        exif = cache.get_many(files, progress)
        nights = split_nights(files, exif, gen["night_split_hour"])
        every = []
        # a target with no full-size night (a handful of frames, or one quick shot) is still
        # processed when general.small_sets is on: every night it has, with relaxed minimums
        small = (bool(nights) and gen.get("small_sets", True)
                 and all(len(fs) < gen["min_session_files"] for fs in nights.values()))
        for night, fs in sorted(nights.items()):
            if len(fs) < gen["min_session_files"] and not small:
                continue
            s = Session(target=t, object=t.name, night=night, files=sorted(fs), small=small)
            s.out = s.base = out_base / t.name / night
            every.append(s)
        mine = [s for s in every if not only_nights or s.night in only_nights]
        chosen = picked.get(t.name.lower()) if picked is not None else None
        if chosen is not None:
            gone = sorted(chosen - {s.night for s in every})
            if gone:
                raise ValueError(f"--only: {t.name} has no night " + ", ".join(gone)
                                 + (f" (its nights: {', '.join(s.night for s in every)})" if every else ""))
            mine = [s for s in mine if s.night in chosen]
        sessions += mine
        if mine:
            # the combined image uses every night of the target that has stacks (--night only limits
            # which nights are (re)processed); with some nights picked by --only, those nights alone
            cb = out_base / t.name / gen["combined_dirname"]
            combined.append(Combined(target=t, object=t.name, sessions=mine if chosen is not None else every,
                                     out=cb, base=cb, chosen=chosen is not None))
    if out_override:
        if len(sessions) != 1:
            raise ValueError("--out can only be used with a single night (add --night YYYY-MM-DD)")
        for c in combined:
            c.sessions = [sessions[0] if x.night == sessions[0].night else x for x in c.sessions]
        sessions[0].out = sessions[0].base = Path(out_override)
        sessions[0].fixed_out = True
        for c in combined:
            c.out = c.base = Path(out_override) / gen["combined_dirname"]
            c.fixed_out = True
    return lib, sessions, combined


def write_session_info(s, tool: str, version: str, reused: dict | None = None,
                       stages: list[str] | None = None, gear: dict | None = None) -> None:
    """session.json of a run folder. gear: the gear check (setup, how it was matched, expected and
    measured image scale, what disagreed, whether it was confirmed); kept on later writes."""
    s.out.mkdir(parents=True, exist_ok=True)
    prev = {}
    if (s.out / "session.json").exists():
        try:
            prev = json.loads((s.out / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
    info = {**s.as_dict(), "tool": tool, "version": version,
            "updated": dt.datetime.now().isoformat(timespec="seconds"),
            "reused": {**prev.get("reused", {}), **(reused or {})},
            "stages_run": sorted(set(prev.get("stages_run", [])) | set(stages or []))}
    if gear is not None or prev.get("gear") is not None:
        info["gear"] = gear if gear is not None else prev["gear"]
    from .events import write_json
    write_json(s.out / "session.json", info)


# --------------------------------------------------------------------------- run folders (archival)

STAGE_MARKERS = {"inventory": "manifest.csv", "calibrate": "calibration/calibration.json",
                 "stack": "stacks/stacks.csv", "integrate": "integrate.json", "finish": "finish.json"}


def run_folders(base: Path) -> list[Path]:
    """The session's run folders, oldest first: the plain base folder (results from before every run
    was stamped, or a folder named with --out) and its stamped runs."""
    found = []
    if base.is_dir():
        found.append(base)
    if base.parent.is_dir():
        pat = re.compile(re.escape(base.name) + r"_processed-(\d{8}-\d{4})(?:-(\d+))?_v")

        def order(p: Path):
            m = pat.match(p.name)
            return (m[1], int(m[2] or 1)) if m else ("", 0)
        found += sorted((p for p in base.parent.iterdir()
                         if p.is_dir() and pat.match(p.name)), key=order)
    return found


def has_outputs(folder: Path, stage: str, markers: dict | None = None) -> bool:
    """Whether a run folder has a stage's results: its marker file exists (one of them, when a
    stage has several). `markers`: a tool's own {stage: file or (files...)}, default deepskyproc's."""
    m = (markers or STAGE_MARKERS)[stage]
    return any((folder / x).exists() for x in ((m,) if isinstance(m, str) else m))


def stamped_folder(base: Path, version: str, now: dt.datetime | None = None) -> Path:
    """A new run folder next to `base`: <base>_processed-YYYYMMDD-HHMM_v<version> (-2, -3 ... when one of
    that minute exists)."""
    stamp = (now or dt.datetime.now()).strftime("%Y%m%d-%H%M")
    new = base.parent / f"{base.name}_processed-{stamp}_v{version}"
    k = 2
    while new.exists():
        new = base.parent / f"{base.name}_processed-{stamp}-{k}_v{version}"
        k += 1
    return new


def plan_run_folder(base: Path, stages: list[str], version: str, overwrite: bool = False,
                    now: dt.datetime | None = None, stamp_first: bool = True,
                    outputs=None) -> tuple[Path, Path | None]:
    """Where this run writes, and which earlier run folder supplies earlier stages.

    Every run writes to its own folder stamped with the processing date and time and the tool
    version, <base>_processed-YYYYMMDD-HHMM_v<version>, the first one too, so earlier results are
    never overwritten and each folder says when and with what it was made. A run that only adds
    missing stages (e.g. resuming after --review) continues in the newest folder. `overwrite`
    writes into the newest folder instead. `stamp_first=False` (a folder named with --out): the
    first run writes to `base` itself. `outputs(folder, stage)` says whether a folder has a stage's
    results (default: this module's stage markers).
    """
    has = outputs or has_outputs
    folders = run_folders(base)
    latest = folders[-1] if folders else None
    if latest is None:
        return (stamped_folder(base, version, now) if stamp_first else base), None
    if overwrite:
        return latest, (latest if latest != base else None)
    if not any(has(latest, st) for st in stages):
        return latest, None
    return stamped_folder(base, version, now), latest


INVENTORY_FILES = ("manifest.csv", "summary.json", "calibration_plan.csv", "calibration_sets.json", "gear.json")


def _same_file(src: Path, dst: Path) -> bool:
    """True when both paths name one file: a rerun with --overwrite reuses its own folder, and
    copying a file onto itself raises SameFileError."""
    return dst.exists() and os.path.samefile(src, dst)


def reuse_earlier_stages(out: Path, source: Path, stages: list[str], all_stages: list[str],
                         files=INVENTORY_FILES, has_inventory=None, resolvers=None) -> dict:
    """Bring in what earlier stages produced, without repeating them.

    Small records (manifest, plan, summary) are copied so each run folder
    documents what it used, and hand edits carry over; the large calibration
    masters and stacks are referenced by path.

    A tool's own stages (eclipseproc's): `files`, the inventory's records copied; has_inventory(folder),
    whether a folder has them; `resolvers`, (stage, key, resolve(folder)) for what later stages made.
    """
    has_inventory = has_inventory or (lambda folder: has_outputs(folder, "inventory"))
    resolvers = resolvers or (("calibrate", "calibration", resolve_calibration), ("stack", "stacks", resolve_stacks))
    out.mkdir(parents=True, exist_ok=True)
    first = all_stages.index(stages[0])
    earlier = all_stages[:first]
    reused = {}
    if "inventory" in earlier and has_inventory(source):
        for name in files:
            if (source / name).exists() and not _same_file(source / name, out / name):
                shutil.copy2(source / name, out / name)
        reused["inventory"] = str(source)
    for stage, key, resolve in resolvers:
        if stage in earlier:
            found = resolve(source)
            if found is not None:
                reused[key] = str(found)
    return reused


def _resolve(folder: Path, sub: str, marker: str, key: str) -> Path | None:
    if (folder / sub / marker).exists():
        return folder / sub
    info = folder / "session.json"
    if info.exists():
        try:
            ref = json.loads(info.read_text(encoding="utf-8")).get("reused", {}).get(key)
            if ref and (Path(ref) / marker).exists():
                return Path(ref)
        except (OSError, ValueError):
            pass
    return None


def resolve_output(folder: Path, sub: str, marker: str, key: str) -> Path | None:
    """A stage's results folder for a run folder: its own `sub`, or the earlier run it reused
    (session.json's `key`). Public name of _resolve, for the tools' own stages."""
    return _resolve(folder, sub, marker, key)


def resolve_calibration(folder: Path) -> Path | None:
    """The calibration folder this run folder uses (its own, or a reused one)."""
    return _resolve(folder, "calibration", "calibration.json", "calibration")


def resolve_stacks(folder: Path) -> Path | None:
    """The stacks folder this run folder uses (its own, or one from an earlier run)."""
    return _resolve(folder, "stacks", "stacks.csv", "stacks")


def resolve_integrated(folder: Path) -> Path | None:
    """The integration a combined run folder uses (its own, or the one a finish-only re-run refers to)."""
    if (folder / "integrate.json").exists():
        return folder
    info = folder / "session.json"
    if info.exists():
        try:
            ref = json.loads(info.read_text(encoding="utf-8")).get("reused", {}).get("integrate")
            if ref and (Path(ref) / "integrate.json").exists():
                return Path(ref)
        except (OSError, ValueError):
            pass
    return None


def newest_integrated(base: Path, nights: list[str] | None = None) -> Path | None:
    """A target's newest integration (in the combined folder or one of its re-runs). With `nights`,
    the newest one made from exactly those nights (an integration that doesn't list its nights
    counts as made from all of them)."""
    for folder in reversed(run_folders(base)):
        it = resolve_integrated(folder)
        if it is None:
            continue
        if nights is not None:
            try:
                made = json.loads((it / "integrate.json").read_text(encoding="utf-8")).get("nights")
            except (OSError, ValueError, AttributeError):
                made = None
            if made is not None and sorted(made) != sorted(nights):
                continue
        return it
    return None


def night_has(folder: Path, stage: str) -> bool:
    """Whether a night's run folder has (or reuses) the results of a stage."""
    if stage == "inventory":
        return has_outputs(folder, "inventory")
    if stage == "calibrate":
        return resolve_calibration(folder) is not None
    if stage == "stack":
        return resolve_stacks(folder) is not None
    return has_outputs(folder, stage)


def newest_stacks(base: Path) -> Path | None:
    """Stacks of a night: from its newest run folder that has (or reuses) them."""
    for folder in reversed(run_folders(base)):
        st = resolve_stacks(folder)
        if st is not None:
            return st
    return None
