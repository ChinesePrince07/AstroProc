"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options.
`cometproc init-config my.json` writes DEFAULTS so every setting can be edited.

The inventory and calibrate sections are the shared ones (astrocore.defaults: the frame
measurements, calibration library and master building cometproc uses), plus a few
comet-specific keys.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from astrocore.defaults import DEFAULTS as _DSK
from astrocore.settings import merge as _merge  # the shared merge: unknown keys are errors, "_" keys comments

_INV = copy.deepcopy(_DSK["inventory"])
_INV.update({
    "min_stars": 3,                   # few stars are normal at long focal lengths: the comet makes a light
    "comet_min_snr": 8.0,             # a light needs the comet at least this far above the noise (smoothed)
    "star_slope": -2.2,               # an object whose brightness falls off faster than r^-2.2 outside its core
                                      # is a star's glare, not a coma (a coma: about r^-1)
    "reject_nucleus_fwhm_ratio": 1.6, # comet's central condensation this much wider than the night's median: soft
    "reject_nucleus_elongation": 1.5,  # ... or this elongated (trailing: tracking, wind) ...
    "reject_nucleus_elongation_ratio": 1.25,  # ... or this much more elongated than the night's median
    "reject_comet_flux_ratio": 0.5,   # comet fainter than this fraction of the night's median: cloud, haze, dew
})

DEFAULTS: dict = {
    "general": {
        "workers": 0,                 # 0 = CPU count - 1
        "review": False,              # pause at the review points (same as `run --review`)
        "review_points": ["inventory", "locate"],  # after sorting; after finding the comet and the stars
        "output_dirname": "_processed",   # shared output folder in the library
        # Comet folders: names starting with a comet designation, e.g. "C2020 F3 NEOWISE",
        # "C-2023 A3 Tsuchinshan-ATLAS", "12P Pons-Brooks", "P2010 H2", or containing "comet"
        "target_match": [r"^[CPDXIA]\s?[/_-]?\s?\d{4}\s?[A-Z]{1,2}\d{0,3}\b", r"^\d{1,4}[PDI]\b", r"\bcomet\b"],  # folder names that are comets (regular expressions)
        "target_include": [],         # extra folder names to treat as comets
        "target_exclude": ["eclipse", "lunar", "moon", "jupiter", "saturn", "mars", "venus"],  # folder names that never are, even if they match
        "calibration_dirs": ["Cameras"],  # calibration library folders under the library
        "min_session_files": 5,       # a night needs at least this many raw files
        "night_split_hour": 12,       # camera-clock hour where one night ends and the next begins
        "telescope_label": "telescope",   # optics name for frames with no lens focal length in EXIF
    },
    "site": {
        "latitude": None,             # observing site (degrees north), for JPL Horizons; None = Earth's centre
        "name": "",                   # a saved site (AstroProc's Site tab) to use for this run; "" = automatic
        "longitude": None,            # degrees east (west is negative)
        "elevation_m": 0.0,                   # height above sea level (m)
        "timezone": "local",          # the camera clock's time zone: "local" (this computer's), an IANA name such
                                      # as "America/New_York", or a fixed offset such as "UTC-5"
        "clock_offset_s": 0.0,        # add this to the camera clock (if it was fast or slow)
    },
    "video": {
        "seconds_per_frame": 5.0,     # SER/AVI/MP4: average this much video into one frame (comets are faint)
    },
    "inventory": _INV,
    "calibrate": copy.deepcopy(_DSK["calibrate"]),
    "tail": {                         # finish: tail.jpg, tail_sun_right.jpg, tail_series.gif, tail_changes.gif
        "enabled": True,                      # make the tail pictures
        "sharp_radius": 1.0,          # no smoothing within this many coma radii
        "max_smooth_px": 12,          # smoothing (Gaussian sigma, px) far from the coma
        "noise_steps": 3.0,           # log stretch: the curve's first "unit" is this many times the sky noise
                                      # (smaller: fainter tail shown, more noise)
        "sun_right": True,            # also turn the picture so the tail (away from the Sun) points right
        "change_sigma": 4,            # tail_changes: full black/white at this many times the typical change
    },
    "science": {                      # finish: photometry, Afρ, dust-tail model (needs internet once)
        "enabled": True,                      # make the science outputs
        "photometry": True,           # V magnitudes against Gaia DR3 (needs a plate solve: ASTAP)
        "mag_limit": 15.5,            # catalog stars down to this G magnitude
        "aperture_arcsec": [10, 20, 40, 80],  # photometry apertures (radius, arcsec)
        "aperture_km": [5000, 10000, 20000, 50000],   # apertures fixed at the comet (for Afρ)
        "tail_model": True,           # syndynes and synchrones from Horizons' orbit vectors
        "betas": [0.01, 0.03, 0.1, 0.3, 1.0], # syndynes: grain sizes as beta = radiation pressure / gravity (big grains: small beta)
        "synchrone_days": [1, 2, 5, 10, 20, 40],  # synchrones: dust released this many days before the picture
        "tail_days": 60,                      # dust-tail model: how far back to follow released dust (days)
    },
    "lightcurve": {                   # across nights: brightness and Afρ over time, the magnitude law
        "enabled": True,              # after a run that finished nights: a light curve of each comet with 2+ nights
        "min_nights": 2,              # ... with magnitudes (the lightcurve command makes one from any number)
        "fit_min_nights": 3,          # fit both H and n with this many nights spread in distance from the Sun
        "n_fixed": 4.0,               # otherwise n is held at this (the average comet), and only H is fitted
        "afrho_aperture_km": 10000,   # the Afρ plotted (one of science.aperture_km)
    },
    "platesolve": {
        "enabled": "auto",            # "auto" = when ASTAP is installed; True = warn if it isn't; False = never
        "astap_path": None,           # astap_cli / astap executable; None = look in the usual places
        "database": None,             # ASTAP star database, e.g. "d50"; None = ASTAP's own choice
        "radius_deg": 10,             # search radius around the comet's position (blind without Horizons)
        "timeout_s": 180,                     # give ASTAP this long per frame (s)
        "max_offset_arcmin": 3,       # bright object further than this from the ephemeris: not the comet
        "frames": "auto",             # which frames to solve: "auto" (the reference, frames not aligned on the
                                      # stars, and sample_frames others), "all", or "off" (the reference only)
        "sample_frames": 6,                   # frames to solve besides the reference and those not aligned on the stars
        "max_clock_error_h": 14,      # a common offset along the comet's path up to this is a camera clock error
        "max_star_sky_px": 3.0,       # star alignment this far (half-res px) from the plate solve: use the solve
    },
    "ephemeris": {
        "enabled": True,              # ask JPL Horizons for the comet's position and motion (needs internet)
        "designation": None,          # e.g. "C/2022 E3"; None = from the folder name
        "step_min": 5,                # ephemeris step
        "timeout_s": 30,                      # wait this long for JPL Horizons (s)
    },
    "locate": {
        "star_sigma": 5.0,            # star detection threshold (x background noise)
        "star_min_peak": 5.0,         # ... and peak at least this many times the pixel noise
        "max_stars": 150,             # stars used for registration
        "max_motion_px_min": 20.0,    # fastest motion of the comet against the stars expected (full-res px per
                                      # minute): sets how far apart in time frames can be matched with the comet
                                      # as a guide
        "min_matches": 4,             # matched stars to accept a frame's star alignment
        "min_matches_guided": 3,      # ... when the comet's position guides the search (few chance matches)
        "match_tol_px": 3.0,          # star match tolerance (half-resolution px; trailed stars are loose)
        "chance_alpha": 0.01,         # a star match must beat what two unrelated fields would share by chance
                                      # over the search with this probability (0 = off: any match of
                                      # min_matches stars is taken)
        "max_rotation_deg_per_hour": 20.0,  # how fast the field may turn (a mount that doesn't track, alt-az)
        "track_degree": 2,            # comet path against the stars: polynomial in time (1 = straight, steady)
        "track_reject_px": 3.0,       # a frame whose comet sits this far off the path (full-res px) has a
                                      # wrong star alignment: replaced by the path
        "align_on": "nucleus",        # comet stack: "nucleus" (each frame's measured centre) or "track" (the path)
    },
    "stack": {
        "bands": "auto",              # stack in bands of rows so a large sensor fits in memory: "auto" (only when
                                      # one worker wouldn't fit whole), or a number (1 = the whole frame at once)
        "min_frames": 3,              # fewer usable lights: nothing is stacked
        "clip_sigma": 3.0,            # outlier rejection (stars in the comet stack, satellites, hot pixels)
        "min_clip_frames": 5,         # rejection only where at least this many frames cover a pixel
        "interpolation": "lanczos",   # "lanczos", "cubic" or "linear"
        "saturation_level": 0.85,     # raw level (fraction of clipping) treated as saturated
        "weights": "noise",           # "noise" (1/noise^2 after normalisation) or "equal"
        "comet_mask_scale": 1.5,      # star stack: each frame's comet is left out to this x the radius of its
                                      # bright coma (where one frame shows it at 5x its noise)
        "star_mask_sigma": 4.0,       # comet stack: stars found in the star stack above this many x its noise ...
        "star_mask_px": 6,            # comet stack: stars (from the star stack) left out, grown by this many px
        "pattern_removal": True,      # measure the fixed sensor pattern from the lights and remove it
        "pattern_frames": 24,
        "pattern_min_frames": 10,
        "animation": True,            # also stack short runs of frames for the motion animation
        "animation_frames": 30,       # about this many animation frames
        "animation_scale": 0.25,      # their resolution (fraction of full; memory: ~0.2 GB per worker at 0.25)
        "workers": 0,                 # 0 = min(3, CPU count - 1), fewer if memory is short (~145 B per pixel each)
        "tail_series": True,          # comet-aligned stacks over time windows (changes in the tail)
        "tail_series_min": 20,        # window length; needs a night at least twice as long
        "tail_series_scale": 0.5,     # their resolution (fraction of full)
        "sum_precision": "auto",      # "double", "single" (less memory), or "auto": single only when memory is short
        "trails": "mask",             # satellite and plane trails: "mask" (found in each frame while locating and
                                      # left out of it in both stacks), "report" (found and reported; the
                                      # clipping alone removes them), "off". A streak through the comet's coma
                                      # is never one: the comet's own tail and motion are left alone
        "trail_sigma": 2.5,           # trail pixels: this many x the noise of the slightly smoothed frame
        "trail_min_length": 0.08,     # shortest trail, as a share of the frame's shorter side
    },
    "finish": {
        "crop": "auto",               # "auto" = largest rectangle around the comet with data everywhere, "none"
        "crop_min_depth": 0.5,        # ... where at least this fraction of the frames contributed
        "background_degree": 2,       # sky model polynomial degree (1 plane .. 4)
        "background_cells": 32,
        "coma_exclude_scale": 3.0,    # the sky model ignores this x the coma radius around the comet
        "colour": "matrix",           # "matrix" (camera colour matrix + star balance) or "none"
        "star_white_balance": True,   # make the average star white (also removes a filter's tint)
        "denoise": 1.0,               # luminance noise reduction (0 = off)
        "colour_denoise": 1.5,
        "sky_level": 0.12,            # median brightness (mostly sky) in the pictures (0..1)
        "shadows_mad": 2.8,           # black point this many MADs below the median
        "saturation": 1.3,
        "hdr_scale": 0.01,            # hdr look: size of the compressed brightness base (fraction of width)
        "hdr_strength": 0.6,
        "stars": 1.0,                 # brightness of the star layer in the composite (0 = comet only)
        "looks": ["composite", "comet", "hdr"],  # composite: sharp stars + sharp comet; comet: stars removed;
                                      # hdr: composite with the bright coma compressed
        "structure": ["ls", "rho", "radial"],     # ls: Larson-Sekanina rotational gradient; rho: 1/rho
                                      # normalised (coma flattened); radial: divided by the mean profile
        "ls_angle_deg": 8.0,          # Larson-Sekanina rotation
        "ls_shift_px": 0.0,           # ... and radial shift
        "annotate": True,             # add a small chart: north/east (from Horizons), direction of motion, Sun
        "animation": True,            # motion animation (needs the stack stage's animation frames)
        "animation_fps": 8,                   # frames per second of the animations
        "animation_width": 960,       # GIF width (MP4 keeps the stacked resolution, up to 1920)
        "tiff16": True,                       # also write 16-bit TIFFs of the pictures
        "jpeg_quality": 95,                   # JPEG quality (1-100)
    },
}


# sections of older settings files that are no longer used: the planner moved to astroplan;
# the camera and optics (pixel size, focal length, mirroring) come only from the shared
# gear file (AstroProc's Gear tab), never from cometproc's settings
LEGACY_SECTIONS = ("plan", "camera", "optics")
IGNORED: list[str] = []          # "where: section.key" of non-empty legacy settings seen while loading


def strip_legacy(user: dict, where: str = "settings") -> dict:
    """The settings without the legacy sections, noting any that held a value (once each)."""
    for sec in LEGACY_SECTIONS:
        for k, v in (user.get(sec) or {}).items() if isinstance(user.get(sec), dict) else []:
            if not k.startswith("_") and v not in (None, False, "", "auto", []):
                note = f"{where}: {sec}.{k}"
                if note not in IGNORED:
                    IGNORED.append(note)
    return {k: v for k, v in user.items() if k not in LEGACY_SECTIONS}


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        with open(path, encoding="utf-8") as fh:
            user = json.load(fh)
        cfg = _merge(cfg, strip_legacy(user, Path(path).name))
    if overrides:
        cfg = _merge(cfg, strip_legacy(overrides, "options"))
    from astrocore import site as _site
    _site.fill(cfg["site"], name=cfg["site"].get("name"))                    # no site of its own: the shared site file (AstroProc's Site tab)
    return cfg


def write_default_config(path: str | Path) -> None:
    from astrocore.settings import write_default_config as _write
    _write(DEFAULTS, path)


# settings with a fixed set of values (a GUI shows a list to pick from)
CHOICES = {
    "platesolve.enabled": ["auto", True, False],
    "platesolve.frames": ["auto", "all", "off"],
    "stack.sum_precision": ["auto", "double", "single"],
    "stack.interpolation": ["lanczos", "cubic", "linear"],
    "stack.weights": ["noise", "equal"],
    "stack.trails": ["mask", "report", "off"],
    "locate.align_on": ["nucleus", "track"],
    "finish.crop": ["auto", "none"],
    "finish.colour": ["matrix", "none"],
}


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, a help line and (for some) the allowed values, for
    a GUI to build a form (help from the comments in astrocore's defaults and in this file)."""
    import inspect
    import astrocore.defaults as _dc
    from astrocore.settings import describe_settings as _describe
    return _describe(DEFAULTS, [Path(inspect.getsourcefile(_dc)), Path(__file__)], CHOICES,
                     {"inventory.contact_sheets": "contact sheets of the frames after the inventory"})


def deepsky_settings(settings: dict) -> dict:
    """The settings astrocore's building blocks expect (the shared defaults, with ours on top)."""
    d = copy.deepcopy(_DSK)
    d["general"].update({k: v for k, v in settings["general"].items() if k in d["general"]})
    d["general"]["target_match"] = settings["general"]["target_match"]
    d["general"]["target_exclude"] = settings["general"]["target_exclude"]
    d["general"]["target_include"] = settings["general"]["target_include"]
    d["inventory"].update({k: v for k, v in settings["inventory"].items() if k in d["inventory"]})
    d["calibrate"].update(settings["calibrate"])
    d["stack"]["saturation_level"] = settings["stack"]["saturation_level"]
    d["stack"]["min_frames"] = settings["stack"]["min_frames"]
    return d
