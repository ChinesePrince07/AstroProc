"""Comet designations and JPL Horizons ephemerides.

Folder names such as "C2020 F3 NEOWISE", "C-2023 A3 Tsuchinshan-ATLAS" or
"12P Pons-Brooks" give the designation Horizons understands ("C/2022 E3",
"12P"). For the time span of a night, Horizons gives the comet's sky
position, its motion against the stars (arcsec per hour in RA*cos(Dec) and
Dec), its distances, magnitude and the position angles of the anti-solar
direction (where an ion tail points) and of its negative velocity (where a
dust trail lies). cometproc compares the motion with what it measured to
get the image scale and orientation, and to draw a small chart.

Answers are cached (…\\_calibration\\cometproc\\horizons\\), so re-runs work offline. The Horizons
client itself is astrocore.horizons (shared with astroplan).
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from astrocore import frames as _frames
from astrocore import horizons as _hz
from astrocore import site as _site

API = _hz.API


# 'C2020 F3 NEOWISE' -> 'C/2020 F3'; '12P Pons-Brooks' -> '12P'; None if it doesn't look like one
designation_from_name = _hz.designation_from_name


def gps_from_tags(tags: dict) -> dict | None:
    """Latitude, longitude (degrees, east positive) and elevation (m) from exifread GPS tags, if any
    (astrocore.frames.gps_from_tags, as recorded)."""
    g = _frames.gps_from_tags(tags, rounded=False)
    if g is None:
        return None
    out = {"latitude": g["lat"], "longitude": g["lon"]}
    if "h" in g:
        out["elevation_m"] = g["h"]
    return out


def read_gps(path) -> dict | None:
    """The observing site recorded by the camera (phone, GPS unit), from a raw/JPEG file's EXIF."""
    try:
        import exifread
        with open(path, "rb") as fh:
            return gps_from_tags(exifread.process_file(fh, details=False))
    except Exception:  # noqa: BLE001 - no GPS, unreadable: no site
        return None


# camera clock (naive) -> UTC, with tz 'local', an IANA name or 'UTC+/-H[:MM]'
to_utc = _site.to_utc


def _params(des: str, start: dt.datetime, stop: dt.datetime, step_min: int, site: dict,
            command: str | None = None) -> dict:
    return _hz.observer_params(command or _hz.comet_command(des), start, stop, step_min, site)


def query(des: str, start_utc: dt.datetime, stop_utc: dt.datetime, site: dict, step_min: int = 5,
          timeout_s: float = 30, cache_dir: Path | None = None, command: str | None = None) -> dict:
    """Horizons observer table between two UTC times. Returns {"ok", "rows": [...], "source", ...}.
    The comet `des` (or any body: `command`, e.g. "599"); astrocore.horizons does the work."""
    return _hz.query(command or _hz.comet_command(des), start_utc, stop_utc, site, step_min, timeout_s, cache_dir)


# the table readers live in astrocore (shared with astroplan); these names stay for cometproc's code
parse = _hz.parse
at = _hz.at
motion = _hz.motion
vectors = _hz.vectors
parse_vectors = _hz.parse_vectors
