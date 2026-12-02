"""The shared site file (astro_site.json) through astrocore's own site module.

As with the gear file (gearlib), AstroProc loads _tools/astrocore/astrocore/site.py straight from the
tools folder (it needs only the standard library), so the Site tab and the tools agree on the format.
"""
from __future__ import annotations

import os
from pathlib import Path

# site.py's own imports, named here so the frozen AstroProc.exe bundles them
import json  # noqa: F401
import math  # noqa: F401
import tempfile  # noqa: F401

from .discovery import set_site_file
from .helpers import SourceModule


class SiteUnavailable(Exception):
    pass


_SOURCE = SourceModule("site", SiteUnavailable, "0.39")


def site_source(tools_dir: str | Path) -> Path:
    return _SOURCE.source(tools_dir)


def load_module(tools_dir: str | Path):
    """astrocore.site from this tools folder (cached until the file or folder changes)."""
    return _SOURCE.load(tools_dir)


def site_file(tools_dir: str | Path) -> Path:
    """Where the shared site file is: ASTRO_SITE, else astro_site.json in the tools folder."""
    env = os.environ.get("ASTRO_SITE")
    return Path(env) if env else Path(tools_dir) / "astro_site.json"


def use_tools_dir(tools_dir: str | Path) -> Path:
    """Tell every tool run about this tools folder's site file; returns its path."""
    p = site_file(tools_dir)
    set_site_file(p)
    return p
