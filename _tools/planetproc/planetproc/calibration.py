"""Darks, bias, hot pixels and flats: astrocore.lucky.calib,
shared with solarproc and lunarproc. This module keeps the old
names; `find_master` reads planetproc's settings."""
from __future__ import annotations

from . import _lucky  # noqa: F401 - checks astrocore's version first
from astrocore.lucky.calib import RAW_KINDS, build_flat, build_master, find_dark, hot_pixel_map, median_of_frames  # noqa: F401
from astrocore.lucky.imgutil import fix_hot_pixels  # noqa: F401


def find_master(capture, calibration, cfg):
    """The best dark (same camera, size, depth and gain, the nearest exposure) or bias for a capture:
    (record, "dark" or "bias"), or (None, None)."""
    cc = cfg["calibration"]
    if not cc["use_darks"]:
        return None, None
    return find_dark(capture, calibration, float(cc["max_exposure_mismatch"]))
