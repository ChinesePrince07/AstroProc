"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options.
`eclipseproc init-config my.json` writes DEFAULTS so every setting can be edited.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULTS: dict = {
    "general": {
        "workers": 0,                 # 0 = CPU count - 1
        "eclipse_type": "auto",       # "auto" (site, else frames), "total", "annular" or "partial"
        "review_after_inventory": False,   # pause after sorting so you can check it
        "output_dirname": "_processed",    # shared output folder in the library (as planetproc)
        "object_name": "Solar Eclipse",    # <library>\_processed\<object_name>\<date>
        "session_match": ["eclipse"],      # folder names containing any of these are sessions
        "session_exclude": ["lunar"],      # ...unless they contain any of these
        "lunar_sessions": True,            # also folders whose frames were taken during a lunar eclipse
        "solar_by_date": True,             # also folders whose frames were taken during a solar eclipse
        "lunar_object_name": "Lunar Eclipse",   # <library>\_processed\<this name>\<date>
        "min_session_files": 10,           # a session needs at least this many raw files
        "site_lat": None,             # observing site, degrees north (for the Sun's sky track, contact times)
        "site_lon": None,             # degrees east (west is negative)
        "site_height_m": 0.0,
        "site_from_gps": "auto",       # the frames' EXIF GPS: auto | prefer | off
        "site_name": "",              # a saved site (AstroProc's Site tab) to use for this run; "" = automatic
        "timezone": None,             # IANA name (e.g. "America/New_York") for local-time labels
    },
    "inventory": {
        "folder_hints": True,         # trust "bias"/"dark"/"flat" in folder names
        "bias_max_exposure": 0.0005,  # dark-looking frames this short (s) are bias
        "max_run_gap": 5.0,           # s between frames of one exposure run
        "contact_pad": 10.0,          # s inside each end of totality = contact
        "contact_margin": 20.0,       # s outside each end of totality = contact
        "contact_sheets": True,
    },
    "calibrate": {
        "clip_sigma": 3.0,            # sigma clipping when combining frames
        "max_frames": 64,             # use at most this many frames per master (evenly spaced)
        "dark_exposure_tolerance": 0.15,  # a dark matches a light within +/-15% exposure
        "flat_min_level": 0.10,       # flat below this fraction of its peak = outside image circle
        "flat_iso_match": False,      # True: flats with the light's ISO; False: the most uniform flat for all
        "workers": 0,                 # 0 = min(4, CPU count - 1); each worker holds ~1 GB
    },
    "hdr": {
        "resolution": "full",         # "full" (demosaiced) or "half" (2x2 superpixels, faster)
        "looks": ["natural", "enhanced"],
        "moon": ["black", "earthshine"],
        "outputs": {"tiff16": True, "jpeg": True, "float32": True},
        "contacts": True,             # diamond ring / beads images
        "crop": "auto",               # "auto" = crop to the area with data, "none" = full frame
        "min_cc": 0.5,                # minimum registration correlation to trust a frame
        "moon_tol_px": 1.5,           # max disagreement with the Moon's track (registration px)
        "moon_margin_px": 4,          # extra exclusion around the Moon's limb when stacking
        "min_flat": 0.35,             # ignore pixels where the flat is below this (image-circle fringe)
        "saturation_taper": [0.5, 0.85],  # weight falls from 1 to 0 between these raw levels
        "edge_feather_px": 96,        # weight ramps up over this distance from any coverage edge
        "linearity_check": True,      # find where each run's response bends; hand over below that
        "gain_match_scale": 0.08,     # smoothing (lunar radii) of the per-run brightness matching; 0 = off
        "natural_radial_compression": 0.3,   # 0 = pure tone curve; higher evens out the radial falloff
        "natural_compression_radius": 2.2,   # compression stops here (lunar radii); sky stays dark
        "fade_snr": [6.0, 25.0],      # images fade to black as the signal-to-noise falls from 25 to 6
        "fade_edge": 0.04,            # ...and over this distance (lunar radii) from the edge of the data
        "clip_sigma": 2.5,            # outlier rejection within each exposure run
        "alpha_adu_per_e_iso100": 0.42,   # sensor gain for noise weighting (ADU per electron)
        "natural_softness": 1.0,      # >1 brighter outer corona, <1 more contrast
        "natural_gamma": 1.0,
        "natural_saturation": 1.0,
        "enhanced_strength": 1.0,     # fine-structure emphasis
        "enhanced_scales": [2, 6, 18],
        "enhanced_saturation": 0.5,
        "earthshine_runs": 3,         # longest exposure runs used for the earthshine Moon
        "earthshine_levels": [0.02, 0.22],
        "jpeg_quality": 95,
        "keep_work": False,           # keep per-run stacks in hdr/_work
        "save_run_maps": False,       # save small per-run maps (brightness, coverage, level, gain) for diagnosis
        "workers": 0,                 # 0 = min(2, CPU count - 1); each worker holds ~1.5 GB at full res
    },
    "ring": {                         # stage 3 for an annular eclipse (ring of fire, beads)
        "max_frames": 12,             # sharpest frames stacked for the ring
        "max_motion_px": 1.0,         # ...taken while the Moon moves at most this far (full-res px)
        "bead_frames": 6,             # frames shown around each internal contact (beads)
        "enhanced_strength": 1.0,     # ring_enhanced: how strongly sunspots and faculae are brought out
        "colour": None,               # Sun colour; None = composite.colour
    },
    "lunar": {                        # stage 3 for a lunar eclipse (HDR Moon)
        "bracket_gap_s": 30.0,        # frames closer than this belong to one moment (bracket)
        "max_bracket_s": 120.0,       # ...and a moment spans at most this long
        "shadow_level": 0.18,         # display brightness of the deepest shadow (lit part = 1)
        "saturation": 1.25,           # natural look: colour saturation
        "enhanced_saturation": 1.6,   # enhanced look: colour saturation (the umbra's red)
        "enhanced_detail": 0.6,       # enhanced look: fine detail (craters, maria) brought out
        "partial_coverage": 0.7,      # the partial-phase pick: umbra over about this much of the Moon
    },
    "composite": {
        "phases": 10,                 # partial phases (half before totality, half after)
        "layouts": ["sky", "arc"],    # "sky": along the Sun's track in the sky; "arc": around totality
        "orientation": "zenith",      # "zenith" (as seen, zenith up), "north" (north up) or "camera"
        "lunar_brightness": "each",   # lunar eclipse: "each" phase its own HDR picture, or "true" (one scale)
        "centre": "auto",             # "auto": corona (total), ring of fire (annular), greatest eclipse (partial); "none"
        "colour": "orange",           # Sun colour: "orange", "yellow" or "white"
        "disk_radius_px": 200,        # the Sun's radius in the composites
        "spacing": 1.25,              # distance between neighbouring suns, in Sun diameters
        "corona_clearance": 2.4,      # free space for the corona, in Sun radii from its centre
        "arc_radius": 4.3,            # arc layout: distance of the suns from the centre, in Sun radii
        "labels": True,               # local time under each sun
        "stack_window_s": 30,         # frames within this window around each chosen time are stacked
        "max_frames": 10,             # ...at most this many (both x2.5 where frames are faint)
        "sample_points": [0.12, 0.9], # first and last phase as a fraction of the way to/from totality
        "camera_utc_offset_hours": None,   # camera clock zone if there are no totality frames to set it
        "jpeg_quality": 95,
        "workers": 0,                 # 0 = min(4, CPU count - 1)
    },
    "timelapse": {
        "versions": ["stepping", "smooth"],   # "stepping": photographs only; "smooth": gaps rendered (marked)
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "partial_seconds": 24,        # smooth version: video seconds for the partial phases (both sides)
        "totality_seconds": 12,       # video seconds from shortly before second to after third contact
        "totality_pad_s": 20,         # ...starting/ending this many seconds of eclipse outside totality
        "step_hold_frames": 3,        # stepping version: video frames per short stack
        "step_dissolve_frames": 3,    # ...then this many frames dissolving into the next stack
        "frames_per_step": 6,         # frames stacked into each short stack
        "centre_stack_s": 4.0,
        "lunar_dissolve": 0.25,       # lunar eclipse, smooth version: dissolve over this fraction of each gap        # annular eclipse: ring-of-fire frames within this many s share a stack
        "max_steps_per_burst": 4,     # a burst of partial-phase frames gives at most this many stacks
        "burst_gap_s": 30,            # frames further apart than this start a new burst
        "sun_radius": 0.18,           # the Sun's radius as a fraction of the video's height
        "corona_fade": "auto",        # "auto": round fade where the corona stops being complete all
                                      # around; or [from, to] in Sun radii, e.g. [2.3, 2.9]
        "orientation": "zenith-fixed",   # zenith up at mid-eclipse, held; "zenith" (turning), "north", "camera"
        "colour": None,               # Sun colour in partial phases; None = composite.colour
        "overlay": "time+phase",      # "time+phase", "time" or "none"
        "mp4": True,
        "gif": True,
        "gif_width": 640,
        "gif_fps": 12,
        "frame_images": False,        # also save every video frame as PNG
        "workers": 0,                 # 0 = min(4, CPU count - 1)
    },
}

# One line per setting for a GUI's settings form (AstroProc shows it beside the value).
HELP: dict = {
    "general.workers": "Parallel processes for the whole run; 0 = CPU count - 1.",
    "general.eclipse_type": "auto: from the observing site if set, else from the frames (corona or ring of fire). Or force total, annular or partial (outside the central path).",
    "general.review_after_inventory": "Pause after sorting the frames so you can check contact sheets and manifest.csv.",
    "general.output_dirname": "Shared results folder in the photo library.",
    "general.object_name": "Results go to <library>\\_processed\\<this name>\\<date>.",
    "general.session_match": "Folders whose name contains any of these words are eclipse sessions.",
    "general.session_exclude": "...unless their name contains any of these words.",
    "general.lunar_sessions": "Also process folders (any name) whose raw frames were taken during a lunar eclipse (checked against the ephemeris).",
    "general.solar_by_date": "Also process folders (any name) whose raw frames were taken during a solar eclipse (seen anywhere on Earth, from the ephemeris) and show the Sun; a folder whose path says sun, solar or eclipse needs only the dates.",
    "general.lunar_object_name": "Lunar eclipse results go to <library>\\_processed\\<this name>\\<date>.",
    "general.min_session_files": "A session needs at least this many raw files.",
    "general.site_lat": "Observing site latitude, degrees north. Needed for the Sun's sky track, contact times and zenith-up pictures.",
    "general.site_lon": "Observing site longitude, degrees east (west is negative).",
    "general.timezone": "Time zone of the site (IANA name, e.g. America/New_York) for the time labels, daylight saving included; empty = the camera clock's zone.",
    "general.site_height_m": "Observing site height above sea level, metres.",
    "general.site_name": "Use this saved site (a name from AstroProc's Site tab) for the run, over the locked site and the GPS matching; empty = automatic (the locked site, else the saved site nearest the frames' GPS, else the first).",
    "general.site_from_gps": "Where the frames' own GPS (phones, cameras with GPS) is used: auto = when no site is set, and a warning when it is more than 25 km from the site that is set; prefer = the GPS wins over the settings' site; off = never.",
    "inventory.folder_hints": "Trust 'bias', 'dark' and 'flat' in folder names when sorting frames.",
    "inventory.bias_max_exposure": "Dark-looking frames this short (seconds) count as bias frames.",
    "inventory.max_run_gap": "Seconds between frames of one exposure run (bracket); a longer gap starts a new run.",
    "inventory.contact_pad": "Seconds inside each end of totality still treated as contact (diamond ring, beads).",
    "inventory.contact_margin": "Seconds outside each end of totality treated as contact.",
    "inventory.contact_sheets": "Make contact sheets (thumbnail pages) of each class of frame for the review.",
    "calibrate.clip_sigma": "Outlier rejection (sigma) when combining calibration frames.",
    "calibrate.max_frames": "Use at most this many frames per master (evenly spaced).",
    "calibrate.dark_exposure_tolerance": "A dark matches a light frame within this fraction of its exposure (0.15 = +/-15%).",
    "calibrate.flat_min_level": "Flat below this fraction of its peak counts as outside the image circle.",
    "calibrate.flat_iso_match": "On: use flats with the light frame's ISO. Off: the most uniform flat for all.",
    "calibrate.workers": "Parallel processes for calibration; 0 = min(4, CPU count - 1). Each holds about 1 GB.",
    "hdr.resolution": "full: demosaiced, full detail. half: 2x2 superpixels, faster and less memory.",
    "hdr.looks": "Corona pictures to make: natural (as seen) and/or enhanced (fine structure brought out).",
    "hdr.moon": "Moon in the corona pictures: black, and/or showing earthshine detail.",
    "hdr.outputs": "File types: 16-bit TIFF, JPEG and 32-bit float TIFF (linear data).",
    "hdr.contacts": "Also make diamond-ring and Baily's-beads pictures from the contact frames.",
    "hdr.crop": "auto: crop to the area with data. none: keep the full frame.",
    "hdr.min_cc": "Frames aligning worse than this correlation (0-1) are left out.",
    "hdr.moon_tol_px": "Frames whose Moon disagrees with the Moon's track by more than this (pixels) are left out.",
    "hdr.moon_margin_px": "Extra pixels excluded around the Moon's edge when stacking.",
    "hdr.min_flat": "Ignore pixels where the flat is below this (the fringe of the image circle).",
    "hdr.saturation_taper": "Raw levels [from, to] over which a pixel's weight falls from 1 to 0 as it nears saturation.",
    "hdr.edge_feather_px": "Weights ramp up over this many pixels from any edge of a frame's coverage (hides seams).",
    "hdr.linearity_check": "Find where each exposure run's response bends and hand over to shorter exposures below that.",
    "hdr.gain_match_scale": "Smoothing (lunar radii) of the brightness matching between exposure runs; 0 = off.",
    "hdr.natural_radial_compression": "Natural look: 0 = pure tone curve; higher evens out the corona's steep radial falloff.",
    "hdr.natural_compression_radius": "Natural look: the radial compression stops here (lunar radii), so the sky stays dark.",
    "hdr.fade_snr": "Pictures fade to black as the signal-to-noise ratio falls from the 2nd value to the 1st.",
    "hdr.fade_edge": "...and over this distance (lunar radii) from the edge of the data.",
    "hdr.clip_sigma": "Outlier rejection (sigma) within each exposure run (satellites, hot pixels).",
    "hdr.alpha_adu_per_e_iso100": "Sensor gain at ISO 100 (ADU per electron), for noise weighting.",
    "hdr.natural_softness": "Natural look: above 1 brighter outer corona, below 1 more contrast.",
    "hdr.natural_gamma": "Natural look: gamma on the final tones (above 1 darker midtones, below 1 brighter).",
    "hdr.natural_saturation": "Natural look: colour saturation (0 = grey).",
    "hdr.enhanced_strength": "Enhanced look: how strongly fine structure is brought out.",
    "hdr.enhanced_scales": "Enhanced look: structure sizes (pixels) brought out.",
    "hdr.enhanced_saturation": "Enhanced look: colour saturation (0 = grey).",
    "hdr.earthshine_runs": "The longest exposure runs used for the earthshine Moon.",
    "hdr.earthshine_levels": "Earthshine Moon: picture brightness (0-1) of its darkest and brightest parts.",
    "hdr.jpeg_quality": "JPEG quality (1-100).",
    "hdr.keep_work": "Keep the per-run stacks in hdr\\_work (large; for diagnosis).",
    "hdr.save_run_maps": "Save small per-run maps (brightness, coverage, level, gain) for diagnosis.",
    "hdr.workers": "Parallel processes for the HDR stage; 0 = min(2, CPU count - 1). Each holds about 1.5 GB at full resolution.",
    "ring.max_frames": "Annular eclipse: the sharpest this many frames are stacked into the ring of fire.",
    "ring.max_motion_px": "...all taken while the Moon moves at most this far across the Sun (full-resolution pixels), so its edge stays sharp.",
    "ring.bead_frames": "Frames shown around each internal contact (Baily's beads) in beads_C2/beads_C3.",
    "ring.enhanced_strength": "ring_enhanced: how strongly sunspots and faculae are brought out (limb darkening is divided out).",
    "ring.colour": "Colour of the Sun in the ring pictures; empty = the composite's colour.",
    "lunar.bracket_gap_s": "Lunar eclipse: frames taken closer together than this (seconds) are one moment, merged into one HDR picture.",
    "lunar.max_bracket_s": "...and one moment spans at most this many seconds (the shadow moves).",
    "lunar.shadow_level": "Display brightness of the deepest shadow, with the sunlit part at 1: higher shows more of the umbra, lower keeps the contrast.",
    "lunar.saturation": "Natural look: colour saturation (1 = as merged, white-balanced on the sunlit Moon).",
    "lunar.enhanced_saturation": "Enhanced look: colour saturation, to bring out the umbra's red.",
    "lunar.enhanced_detail": "Enhanced look: how strongly fine detail (craters, maria) is brought out.",
    "lunar.partial_coverage": "The partial-phase picture is the moment with the umbra over about this fraction of the Moon.",
    "composite.phases": "Number of partial phases in the composites (half before totality, half after).",
    "composite.layouts": "sky: suns along the Sun's track across the sky. arc: suns in an arc around totality.",
    "composite.orientation": "zenith: as seen, zenith up. north: celestial north up. camera: as the camera was turned.",
    "composite.lunar_brightness": "Lunar eclipse: each phase shown as its own HDR picture (each), or all on one brightness scale so the Moon darkens as it did (true).",
    "composite.centre": "auto: the HDR corona (total eclipse), the ring of fire (annular), the greatest-eclipse phase (partial only) or mid-totality (lunar) in the centre. none: leave it out.",
    "composite.colour": "Colour of the Sun's disc in the partial phases.",
    "composite.disk_radius_px": "The Sun's radius in the composites, pixels.",
    "composite.spacing": "Sky layout: distance between neighbouring suns, in Sun diameters.",
    "composite.corona_clearance": "Free space kept for the corona, in Sun radii from its centre.",
    "composite.arc_radius": "Arc layout: distance of the suns from the centre, in Sun radii.",
    "composite.labels": "Print the local time under each sun.",
    "composite.stack_window_s": "Frames within this many seconds of each chosen time are stacked.",
    "composite.max_frames": "...at most this many (both x2.5 where frames are faint).",
    "composite.sample_points": "First and last phase as a fraction of the way from first contact to totality (and back).",
    "composite.camera_utc_offset_hours": "Camera clock's UTC offset; only needed when there are no totality frames to set the clock.",
    "composite.jpeg_quality": "JPEG quality (1-100).",
    "composite.workers": "Parallel processes for the composite stage; 0 = min(4, CPU count - 1).",
    "timelapse.versions": "stepping: photographs only, gaps between bursts cut out. smooth: even clock, gaps rendered (and marked).",
    "timelapse.width": "Video width, pixels.",
    "timelapse.height": "Video height, pixels.",
    "timelapse.fps": "Video frames per second.",
    "timelapse.partial_seconds": "Smooth version: video seconds for the partial phases (both sides together).",
    "timelapse.totality_seconds": "Video seconds from shortly before second contact to shortly after third (totality, or the ring of fire).",
    "timelapse.totality_pad_s": "Totality section starts and ends this many seconds of eclipse outside totality.",
    "timelapse.step_hold_frames": "Stepping version: video frames each short stack is shown.",
    "timelapse.step_dissolve_frames": "Stepping version: video frames dissolving into the next stack (0 = hard cut).",
    "timelapse.frames_per_step": "Photographs stacked into each short stack (less noise, less detail in motion).",
    "timelapse.centre_stack_s": "Annular eclipse: ring-of-fire and contact frames taken within this many seconds are stacked together (the ring changes quickly near the contacts).",
    "timelapse.lunar_dissolve": "Lunar eclipse, smooth version: each photo is held and dissolves into the next over this fraction of the time between them (1 = a continuous cross-fade).",
    "timelapse.max_steps_per_burst": "A burst of partial-phase frames gives at most this many stacks.",
    "timelapse.burst_gap_s": "Frames further apart than this many seconds start a new burst.",
    "timelapse.sun_radius": "The Sun's radius as a fraction of the video's height.",
    "timelapse.corona_fade": "auto: the corona fades out in a circle where it stops being complete all around. Or [from, to] in Sun radii, e.g. [2.3, 2.9].",
    "timelapse.orientation": "zenith-fixed: zenith up at mid-eclipse, held (sunspots don't turn). zenith: turning with the sky. north: celestial north up. camera: as shot.",
    "timelapse.colour": "Colour of the Sun's disc in the partial phases; empty = the composite's colour.",
    "timelapse.overlay": "Text on the video: local time and phase, time only, or none.",
    "timelapse.mp4": "Write MP4 (H.264) videos.",
    "timelapse.gif": "Write animated GIFs.",
    "timelapse.gif_width": "GIF width, pixels.",
    "timelapse.gif_fps": "GIF frames per second.",
    "timelapse.frame_images": "Also save every video frame as PNG (many files).",
    "timelapse.workers": "Parallel processes for the timelapse stage; 0 = min(4, CPU count - 1).",
}

# The allowed values, where there is a fixed set (a GUI shows a drop-down list).
CHOICES: dict = {
    "general.site_from_gps": ["auto", "prefer", "off"],
    "general.eclipse_type": ["auto", "total", "annular", "partial"],
    "hdr.resolution": ["full", "half"],
    "hdr.looks": [["natural", "enhanced"], ["natural"], ["enhanced"]],
    "hdr.moon": [["black", "earthshine"], ["black"], ["earthshine"]],
    "hdr.crop": ["auto", "none"],
    "ring.colour": [None, "orange", "yellow", "white"],
    "composite.layouts": [["sky", "arc"], ["sky"], ["arc"]],
    "composite.orientation": ["zenith", "north", "camera"],
    "composite.centre": ["auto", "none"],
    "composite.lunar_brightness": ["each", "true"],
    "composite.colour": ["orange", "yellow", "white"],
    "timelapse.versions": [["stepping", "smooth"], ["stepping"], ["smooth"]],
    "timelapse.orientation": ["zenith-fixed", "zenith", "north", "camera"],
    "timelapse.colour": [None, "orange", "yellow", "white"],
    "timelapse.overlay": ["time+phase", "time", "none"],
}


# Settings that no longer exist. The gear (pixel size, sensor size, focal length, mirroring) comes
# only from the shared gear file (AstroProc's Gear tab); such sections or keys in an older settings
# file are ignored, and the run says so once.
GEAR_SECTIONS = ("camera", "optics", "gear", "telescope", "lens")
GEAR_WORDS = ("pixel", "sensor", "focal", "mirror")
RETIRED = {"inventory.moon_sd_arcmin": "the Moon's size now comes from the ephemeris"}
IGNORED: list[str] = []          # what load_config left out (for the warning)


def _drop_retired(cfg: dict) -> dict:
    out = {}
    for sec, items in cfg.items():
        if sec in GEAR_SECTIONS and sec not in DEFAULTS:
            if not sec.startswith("_"):
                _ignored(sec + ".*" if isinstance(items, dict) else sec)
            continue
        if isinstance(items, dict):
            keep = {}
            for k, v in items.items():
                key = f"{sec}.{k}"
                if key in RETIRED or (any(w in k.lower() for w in GEAR_WORDS)
                                      and k not in DEFAULTS.get(sec, {}) and not k.startswith("_")):
                    _ignored(key)
                    continue
                keep[k] = v
            out[sec] = keep
        else:
            out[sec] = items
    return out


def _ignored(key: str) -> None:
    if key not in IGNORED:
        IGNORED.append(key)


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    from astrocore.settings import merge as _merge
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        with open(path, encoding="utf-8") as fh:
            cfg = _merge(cfg, _drop_retired(json.load(fh)))
    if overrides:
        cfg = _merge(cfg, _drop_retired(overrides))
    from astrocore import site as _site
    # no site of its own: the shared site file (AstroProc's Site tab)
    _site.fill(cfg["general"], lat="site_lat", lon="site_lon", h="site_height_m", tz="timezone",
               name=cfg["general"].get("site_name"))
    return cfg


def write_default_config(path: str | Path) -> None:
    from astrocore.settings import write_default_config as _write
    _write(DEFAULTS, path)


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, help and allowed values, for a GUI to build a form
    (astrocore.settings', with the help lines in HELP)."""
    from astrocore.settings import describe_settings as _describe
    return _describe(DEFAULTS, [], CHOICES, HELP)
