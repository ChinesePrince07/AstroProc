"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options (--set ...). Config
files are nested {"section": {"key": value}}. Unknown keys are errors; keys starting with "_" are
ignored (comments). `solarproc init-config my.json` writes every setting with its default.

The gear (pixel size, focal length, mirroring, filters) is not a setting: it comes only from the
shared gear file (AstroProc's Gear tab).

This module must stay free of heavy imports: `solarproc info` uses it.
"""
from __future__ import annotations

from pathlib import Path

from astrocore.lucky import discconfig as _dc

DEFAULTS: dict = {
    "general": {
        "root": None,                  # the photo library; normally given with --root
        "output_dir": "_processed",    # shared output folder (a name under the library, or an absolute path)
        "targets": ["Sun", "Solar", "Sonne", "Soleil"],   # folder names (words) that hold Sun captures
        "skip_dirs": ["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"],  # folders never searched
        "calibration_dirs": ["Cameras"],   # folders of darks, bias and flats (searched as well)
        "work_dir": None,              # folder for the frame crops while a capture is stacked (default: system temp)
        "review": False,               # pause at the review point (same as run --review)
        "review_points": ["scan"],     # where a review pauses: after the catalogue is made
        "site_lat": None,              # observing site, degrees north: narrows the eclipse check to the eclipse
                                       # as seen there, and gives the Sun's size from there
        "site_name": "",               # a saved site (AstroProc's Site tab) to use for this run; "" = automatic
        "site_lon": None,              # observing site, degrees east (west negative)
        "site_h": 0.0,                 # observing site's height, metres
        "eclipse_frames": "handoff",   # a capture taken during a solar eclipse: 'handoff' (not processed here,
                                       # a warning points to eclipseproc) | 'process' (stacked anyway, the Moon's
                                       # disc left out of the stack and the limb fit)
    },
    "burst": {
        "max_gap_s": 8.0,              # still files further apart than this start a new capture
        "min_frames": 1,               # fewer files than this in a group are left out (1: a single raw is a capture)
    },
    "calibration": {
        "use_darks": True,             # subtract a dark (or bias) of the same camera, size, gain and exposure
        "use_flats": True,             # divide by a flat of the same camera and frame size from the session
        "max_exposure_mismatch": 0.15,  # a dark's exposure within this share of the capture's
        "flat_max_days": 0.0,          # a flat from another session up to this many days away (0: same session only)
        "hot_pixel_sigma": 6.0,        # hot pixels in the dark (or the frames' median) this far above their neighbours
        "max_frames": 200,             # frames combined into a master dark or flat
    },
    "stack": {
        "keep_fraction": "auto",       # share of frames each alignment point keeps: 'auto' (by the frame count,
                                       # more when the seeing was even), or a share (0.5) or percentage (50)
        "preselect_fraction": 0.6,     # the globally best share kept for the ranking per alignment point
        "min_frames": 5,               # at least this many frames stacked (of a capture that has them)
        "max_frames": 1500,            # at most this many frames stacked per alignment point
        "local_align": "auto",         # alignment points over the disc (auto: when the disc is 60 px or more)
        "split_alignment": False,      # Bayer frames: alignment measured on half the pixels, stacked on the other
        "ap_size": "auto",             # alignment-point box in px, or 'auto'
        "drizzle": "auto",             # 1.0, 1.5, 2.0 or 'auto' (1: the camera's own resolution)
        "reference_frames": 25,        # the best frames averaged into the reference the others are aligned to
    },
    "finish": {
        "sharpen": "auto",             # 'auto' (the blur measured at the limb undone, as far as the noise allows) | 'none'
        "sharpen_strength": 1.0,       # multiplier on the sharpening (1 = the measured blur undone)
        "sharpen_cut": 0.5,            # how far past the blur the finest detail is kept (higher = crisper, grainier)
        "noise_k": 2.0,                # how strictly noisy detail is left unsharpened (higher = smoother)
        "flatten_limb": 0.0,           # limb darkening divided out: 0 = the Sun as it looks (darker limb), 1 = an
                                       # evenly lit disc (more contrast for spots and faculae near the limb)
        "contrast": 1.0,               # sunspot, facula and granulation contrast (local contrast); 0 = none
        "gamma": 1.0,                  # 1 = linear; more brightens the mid-tones
        "colour": "neutral",           # 'neutral' (grey, as white light is) | 'solar' (a warm yellow tint) |
                                       # 'as-shot' (the camera's colour)
        "orientation": "solar",        # 'solar' (the Sun's north up, from the P angle) | 'celestial' (north up,
                                       # east left) | 'as-shot'. North comes from finish.camera_pa_deg, else the
                                       # disc's drift (tracking off); when neither is known, as shot
        "camera_pa_deg": None,         # the position angle of the frame's up direction (deg from north through
                                       # east), when known; leave empty to measure it from the drift
        "margin": 0.08,                # space around a whole disc in the finished picture (share of its diameter)
    },
    "mosaic": {
        "enabled": True,               # close-ups taken one after another assembled into a full-disc mosaic
        "max_gap_min": 15.0,           # panels starting more than this after the one before start a new mosaic
        "min_panels": 2,               # a mosaic needs at least this many close-ups
        "rotate": True,                # panels may be turned against each other (alt-az mounts, field rotation)
        "brightness": "gain_offset",   # 'gain_offset' | 'gradient' | 'none': how each panel is matched
        "blend": "multiband",          # 'multiband' | 'feather'
    },
}

CHOICES = {
    "general.eclipse_frames": ["handoff", "process"],
    "finish.sharpen": ["auto", "none"],
    "finish.colour": ["neutral", "solar", "as-shot"],
    "finish.orientation": ["solar", "celestial", "as-shot"],
    "mosaic.brightness": ["gain_offset", "gradient", "none"],
    "mosaic.blend": ["multiband", "feather"],
    "stack.drizzle": ["auto", 1.0, 1.5, 2.0],
}


def _check(cfg: dict) -> None:
    _dc.check(cfg, CHOICES, non_negative=("flatten_limb", "contrast", "sharpen_strength"), unit=("flatten_limb",))


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    return _dc.load_config(DEFAULTS, _check, path, overrides)


def write_default_config(path: str | Path) -> Path:
    from astrocore.settings import write_default_config as _write
    _write(DEFAULTS, path)
    return Path(path)


def non_defaults(cfg: dict) -> dict:
    return _dc.non_defaults(DEFAULTS, cfg)


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, a help line (the comment after each setting
    above) and the allowed values, for a GUI to build a form: astrocore.settings'."""
    from astrocore.settings import describe_settings as _describe
    return _describe(DEFAULTS, [Path(__file__)], CHOICES)


def site_of(cfg: dict) -> dict | None:
    return _dc.site_of(cfg)


def targets_of(cfg: dict) -> dict:
    """The words of general.targets as one target, the Sun (astrocore.lucky.captures)."""
    return _dc.targets_of(cfg, "Sun")
