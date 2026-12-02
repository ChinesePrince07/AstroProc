"""The optics history (optics_history.csv) through astrocore's own history module.

As with the gear and site files (gearlib, sitelib), AstroProc loads
_tools/astrocore/astrocore/history.py straight from the tools folder (its top level needs only the
standard library), so the chart and the tools agree on the columns and on what counts as drift.
"""
from __future__ import annotations

from pathlib import Path

# history.py's own imports, named here so the frozen AstroProc.exe bundles them
import csv  # noqa: F401
import datetime  # noqa: F401
import json  # noqa: F401
import math  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import statistics  # noqa: F401
import tempfile  # noqa: F401

from .helpers import SourceModule


# what the chart can show: (label, column, unit); the star size's column is chosen per setup
METRICS = [("Star size", "fwhm", ""), ("Elongation", "elongation", ""), ("Star count", "stars", ""),
           ("Sky level (share of full scale)", "sky", ""), ("Target altitude", "altitude_deg", "°"),
           ("Moon lit", "moon_illumination", "")]


class HistoryUnavailable(Exception):
    pass


_SOURCE = SourceModule("history", HistoryUnavailable, "0.47")


def history_source(tools_dir: str | Path) -> Path:
    return _SOURCE.source(tools_dir)


def load_module(tools_dir: str | Path):
    """astrocore.history from this tools folder (cached until the file changes)."""
    return _SOURCE.load(tools_dir)


def csv_path(tools_dir: str | Path, processed: str | Path) -> Path:
    return load_module(tools_dir).path(processed)


def load(tools_dir: str | Path, processed: str | Path) -> dict:
    """{setup: {"sessions", "metric", "unit", "findings"}} from the library's optics_history.csv
    ({} when there is none yet). Raises HistoryUnavailable when the tools folder has no history.py."""
    mod = load_module(tools_dir)
    return mod.summary(mod.read(mod.path(processed)))


def column(metric: str, setup_info: dict) -> tuple[str, str]:
    """The CSV column and unit for a chart metric on this setup ("fwhm": arcseconds when every
    session has them, else pixels)."""
    for _label, col, unit in METRICS:
        if col == metric:
            if col == "fwhm":
                k = setup_info.get("metric") or "fwhm_px"
                return k, ('"' if k == "fwhm_arcsec" else " px")
            return col, unit
    return metric, ""


def points(setup_info: dict, col: str) -> list[tuple[str, float, dict]]:
    """(night, value, entry) for each night with a value in this column, oldest first (a night's light
    groups together, as astrocore's drift counts them; an older history.py without "nights": each row)."""
    out = []
    for r in setup_info.get("nights") or setup_info.get("sessions") or []:
        try:
            v = float(r.get(col))
        except (TypeError, ValueError):
            continue
        if v == v and abs(v) != float("inf"):
            out.append((str(r.get("night") or ""), v, r))
    return out
