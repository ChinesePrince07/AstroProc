"""Comet folders, nights and run folders (the shared library layout).

    <library>\\_processed\\<comet folder name>\\<YYYY-MM-DD>_processed-<stamp>_v<version>\\   one run of a night
    <library>\\_processed\\<comet folder name>\\<YYYY-MM-DD>\\       a night's results from before every run was stamped

A comet is a folder whose name starts with a designation ("C2020 F3 NEOWISE",
"12P Pons-Brooks") or contains "comet"; its raw files are split into nights by
their EXIF time (deepskyproc's session logic). Each night is processed on its own:
the comet changes and moves from night to night.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from astrocore.sessions import resolve_calibration, run_folders  # noqa: F401  (re-exported)

STAGES = ["inventory", "calibrate", "locate", "stack", "finish"]
MARKERS = {"inventory": "manifest.csv", "calibrate": "calibration/calibration.json", "locate": "locate.json",
           "stack": "stacks/stacks.json", "finish": "finished/finish.json"}
INVENTORY_FILES = ("manifest.csv", "comet.csv", "summary.json", "calibration_plan.csv", "calibration_sets.json")
LOCATE_FILES = ("locate.json", "track.csv", "track.jpg", "ephemeris.json")


def has_outputs(folder: Path, stage: str) -> bool:
    return (folder / MARKERS[stage]).exists()


def plan_run_folder(base: Path, stages: list[str], version: str, overwrite: bool = False,
                    stamp_first: bool = True):
    """(folder to write, newest earlier folder or None): astrocore's rule with cometproc's stage
    markers. Every run gets its own folder stamped with the date and version, the first one too
    (unless --out named it); a run that only adds missing stages continues in the newest one."""
    from astrocore.sessions import plan_run_folder as _plan
    return _plan(base, stages, version, overwrite, stamp_first=stamp_first, outputs=has_outputs)


def resolve_stacks(folder: Path) -> Path | None:
    if (folder / MARKERS["stack"]).exists():
        return folder / "stacks"
    info = folder / "session.json"
    if info.exists():
        try:
            ref = json.loads(info.read_text(encoding="utf-8")).get("reused", {}).get("stacks")
            if ref and (Path(ref) / "stacks.json").exists():
                return Path(ref)
        except (OSError, ValueError):
            pass
    return None


def stage_done(folder: Path, stage: str) -> bool:
    if stage == "calibrate":
        return resolve_calibration(folder) is not None
    if stage == "stack":
        return resolve_stacks(folder) is not None
    return has_outputs(folder, stage)


def reuse_earlier_stages(out: Path, source: Path, first: str) -> dict:
    """Copy the small records of the stages before `first` (so hand edits carry over) and refer to
    the large results (calibration masters, stacks) by path."""
    out.mkdir(parents=True, exist_ok=True)
    earlier = STAGES[:STAGES.index(first)]
    reused = {}
    if "inventory" in earlier and has_outputs(source, "inventory"):
        for n in INVENTORY_FILES:
            if (source / n).exists() and not (out / n).exists():
                shutil.copy2(source / n, out / n)
        reused["inventory"] = str(source)
    if "calibrate" in earlier:
        cal = resolve_calibration(source)
        if cal is not None:
            reused["calibration"] = str(cal)
    if "locate" in earlier and has_outputs(source, "locate"):
        for n in LOCATE_FILES:
            if (source / n).exists() and not (out / n).exists():
                shutil.copy2(source / n, out / n)
        reused["locate"] = str(source)
    if "stack" in earlier:
        st = resolve_stacks(source)
        if st is not None:
            reused["stacks"] = str(st)
    return reused
