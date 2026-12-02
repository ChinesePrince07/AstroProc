"""The shared gear file (astro_gear.json) through astrocore's own gear module.

AstroProc does not bundle astrocore: it loads _tools/astrocore/astrocore/gear.py straight from the
tools folder (gear.py needs only the standard library), so the editor and the tools always agree
on the file's format and on the built-in gear list (astrocore/data/gear_db.json).
"""
from __future__ import annotations

import os
from pathlib import Path

# gear.py's own imports, named here so the frozen AstroProc.exe bundles them
import dataclasses  # noqa: F401
import json  # noqa: F401
import math  # noqa: F401
import re  # noqa: F401
import tempfile  # noqa: F401

from .discovery import set_gear_file
from .helpers import SourceModule


class GearUnavailable(Exception):
    pass


_SOURCE = SourceModule("gear", GearUnavailable, "0.7")


def gear_source(tools_dir: str | Path) -> Path:
    return _SOURCE.source(tools_dir)


def load_module(tools_dir: str | Path):
    """astrocore.gear from this tools folder (cached until the file or folder changes)."""
    return _SOURCE.load(tools_dir)


def gear_file(tools_dir: str | Path) -> Path:
    """Where the shared gear file is: ASTRO_GEAR, else astro_gear.json in the tools folder."""
    env = os.environ.get("ASTRO_GEAR")
    return Path(env) if env else Path(tools_dir) / "astro_gear.json"


def use_tools_dir(tools_dir: str | Path) -> Path:
    """Tell every tool run about this tools folder's gear file; returns its path."""
    p = gear_file(tools_dir)
    set_gear_file(p)
    return p
