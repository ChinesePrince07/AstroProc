"""Archival run folders (shared astro-pipeline convention) and each capture's session.json.

    <library>\\_processed\\Jupiter\\2026-01-10\\2026-01-10-0300_0__processed-20261101-1730_v0.2.0\\  one run
    <library>\\_processed\\Jupiter\\2026-01-10\\2026-01-10-0300_0_\\    a result from before every run was stamped

Every run writes to its own folder stamped with the processing date and time and the version, the
first one too (only a folder named with --out is used as named on its first run). The newest
folder (by stamp) is the capture's current result. Earlier results are never overwritten: by
default every run processes the capture again into a new stamped folder (like the other tools),
--skip-done leaves out captures that already have a result, and --overwrite writes into the
newest folder. A folder is only continued when it is empty (an interrupted run that wrote
nothing); one with leftover files of an unfinished run is left alone.

No heavy imports here.
"""
from __future__ import annotations

# All of this is astrocore.lucky.runs, shared with solarproc and lunarproc, under planetproc's
# names. Only the session.json key "planet" stays planetproc's.
from pathlib import Path

from . import _lucky  # noqa: F401 - checks astrocore's version first
from astrocore.lucky import runs as _runs
from astrocore.lucky.runs import (RESULT_MARKER, base_of, has_result, is_empty,  # noqa: F401
                                  plan_run_folder, results, run_folders, stamped_folder)


def write_session_info(out: Path, rec: dict, tool: str, version: str, stages: list[str],
                       reused: dict | None = None, extra: dict | None = None) -> Path:
    """session.json: what was processed, by which version, and what was reused."""
    return _runs.write_session_info(out, rec, tool, version, stages, reused, extra, target_key="planet")
