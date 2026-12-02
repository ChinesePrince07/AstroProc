"""Archival run folders of one capture (or one mosaic) and its session.json, for the lucky-imaging
tools (planetproc, solarproc and lunarproc).

    <library>\\_processed\\Sun\\2026-05-01\\sun_0930_processed-20261118-2130_v0.1.0\\   one run
    <library>\\_processed\\Sun\\2026-05-01\\sun_0930\\                                  a folder named with --out

Every run writes to its own folder stamped with the processing date and time and the tool's
version, the first one too (a folder named with --out is used as named on its first run). The newest
folder (by stamp) is the capture's current result. Earlier results are never overwritten: by default
every run processes the capture again into a new stamped folder, mode "skip_done" leaves out
captures that already have a result, and "overwrite" writes into the newest folder. A folder is only
continued when it is empty (an interrupted run that wrote nothing).

No heavy imports here.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from .events import write_json

RESULT_MARKER = "report.json"
_STAMP = r"_processed-(\d{8}-\d{4})(?:-(\d+))?_v([\w.\-]+)$"


def run_folders(base: Path) -> list[Path]:
    """The capture's run folders, oldest first: the plain folder (named with --out, or from before
    every run was stamped) and its stamped runs."""
    base = Path(base)
    found = [base] if base.is_dir() else []
    if base.parent.is_dir():
        pat = re.compile(re.escape(base.name) + _STAMP)

        def order(p: Path):
            m = pat.match(p.name)
            return (m[1], int(m[2] or 1)) if m else ("", 0)
        found += sorted((p for p in base.parent.iterdir() if p.is_dir() and pat.match(p.name)), key=order)
    return found


def base_of(folder: Path) -> Path:
    """The capture folder a (possibly stamped) run folder belongs to."""
    folder = Path(folder)
    m = re.search(_STAMP, folder.name)
    return folder.with_name(folder.name[:m.start()]) if m else folder


def has_result(folder: Path, marker: str = RESULT_MARKER) -> bool:
    return (Path(folder) / marker).exists()


def results(base: Path, marker: str = RESULT_MARKER) -> list[Path]:
    """Run folders of a capture that hold a finished result, oldest first."""
    return [f for f in run_folders(base) if has_result(f, marker)]


def is_empty(folder: Path) -> bool:
    try:
        return not any(Path(folder).iterdir())
    except OSError:
        return False


def stamped_folder(base: Path, version: str, now: dt.datetime | None = None) -> Path:
    """A new run folder next to `base`: <base>_processed-YYYYMMDD-HHMM_v<version>."""
    base = Path(base)
    stamp = (now or dt.datetime.now()).strftime("%Y%m%d-%H%M")
    new = base.parent / f"{base.name}_processed-{stamp}_v{version}"
    k = 2
    while new.exists():
        new = base.parent / f"{base.name}_processed-{stamp}-{k}_v{version}"
        k += 1
    return new


def plan_run_folder(base: Path, version: str, mode: str = "reprocess", now: dt.datetime | None = None,
                    stamp_first: bool = True) -> tuple[Path | None, Path | None]:
    """Where to write this capture's result: (folder, or None to skip it; the newest earlier result).
    mode: "reprocess" (a new stamped folder), "skip_done" (skip a capture with a result) or
    "overwrite" (the newest folder). `stamp_first=False`: a folder named with --out, whose first run
    writes to `base` itself."""
    base = Path(base)
    mode = "skip_done" if mode == "new" else mode       # "new" is the old name of "skip_done"
    folders = run_folders(base)
    latest = folders[-1] if folders else None
    prev = next((f for f in reversed(folders) if has_result(f)), None)
    if mode == "skip_done" and prev is not None:
        return None, prev
    if latest is None:
        return (stamped_folder(base, version, now) if stamp_first else base), None
    if mode == "overwrite" or (is_empty(latest) and (latest != base or not stamp_first)):
        return latest, prev
    return stamped_folder(base, version, now), prev


def write_session_info(out: Path, rec: dict, tool: str, version: str, stages: list[str],
                       reused: dict | None = None, extra: dict | None = None, target_key: str = "target") -> Path:
    """session.json: what was processed (the capture record `rec`), by which version, and what was
    reused. A later write keeps "created" and adds to "stages_run" and "reused"."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    prev = {}
    p = out / "session.json"
    if p.exists():
        try:
            prev = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
    files = rec.get("files") or []
    now = dt.datetime.now().isoformat(timespec="seconds")
    info = {
        "session": rec.get("id"),
        target_key: rec.get(target_key, rec.get("target")),
        "date": rec.get("date"),
        "source": files[0] if len(files) == 1 else (str(Path(files[0]).parent) if files else None),
        "files": len(files),
        "kind": rec.get("kind"),
        "camera": rec.get("camera"),
        "start_utc": rec.get("start_utc"),
        "out": str(out),
        "base": str(base_of(out)),
        "tool": tool,
        "version": version,
        "created": prev.get("created") or now,
        "updated": now,
        "stages_run": sorted(set(prev.get("stages_run", [])) | set(stages or [])),
        "reused": {**prev.get("reused", {}), **(reused or {})},
    }
    info.update(extra or {})
    write_json(p, info)
    return p
