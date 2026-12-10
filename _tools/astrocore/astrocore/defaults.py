"""The settings the shared building blocks read (frame sorting, calibration, stacking,
integration, finishing, rendering), with their defaults.

deepskyproc uses them as they are (they started as its settings), and cometproc builds a copy
with its own values on top (cometproc.config.deepsky_settings). Each tool's own config module
adds its sections, loads files and describes the settings for a GUI (astrocore.settings).
"""
from __future__ import annotations

DEFAULTS: dict = {
    "general": {
        "workers": 0,                 # 0 = CPU count - 1
        "review": False,              # pause at the review points (same as `run --review`)
        "review_points": ["inventory", "stack"],   # where a review pauses: after sorting, after stacking
        "output_dirname": "_processed",    # shared output folder in the library (as planetproc/eclipseproc)
        "combined_dirname": "combined",    # <library>\_processed\<object>\combined\<optics>\ (all nights together)
        # Target folders: names starting with a catalogue designation, e.g. "M42 - Great Orion Nebula",
        # "NGC 7000", "IC 434", "Sh2-155", "C 20", "B33" (regular expressions, case-insensitive)
        "target_match": [r"^(M|NGC|IC|Sh2-?|C|B|LDN|LBN|vdB|Mel|Cr|Abell|Arp|UGC|PGC|Caldwell)\s?-?\d+\b"],
        # "catalogue": target folders are the ones named as above; "any": every folder at the top of
        # the library that holds raw files is a target (calibration-named folders and the
        # exclusions below aside), so any folder names work
        "target_mode": "catalogue",
        "target_include": [],         # extra folder names to treat as targets, e.g. ["Night Sky"]
        "target_exclude": [r"^C\s?\d{4}", "comet", "eclipse", "lunar", "moon", "jupiter", "saturn",
                           "mars", "venus", "planet", "sun\\b"],
        "skip_folders": [r"manual", r"process", r"\bedit", r"export", r"\bfinal", r"backup", r"^te?mp$"],  # folders
                                      # never searched for targets (regular expressions): your own processing
                                      # and exports, e.g. a DSS result in a "Manual Processing" folder
        "calibration_dirs": ["Cameras"],   # calibration library folders under the library (Bias/Darks/Flats/Dark Flats)
        "calibration_auto_dirs": True,     # top-level library folders named like Darks/Flats/Bias/Calibration are calibration libraries too
        "min_session_files": 5,       # a night needs at least this many raw files
        "small_sets": True,           # a target with no night that big is still processed (stacked from even 1 frame)
        "night_split_hour": 12,       # camera-clock hour where one night ends and the next begins
        "telescope_label": "telescope",    # optics name for frames with no lens focal length in EXIF
    },
    "inventory": {
        "folder_hints": True,         # trust "bias"/"dark"/"flat" in folder names
        "bias_max_exposure": 0.001,   # dark-looking frames this short (s) are bias
        "min_stars": 12,              # a light frame shows at least this many stars ...
        "star_sigma": 5.0,            # star detection threshold (x background noise)
        "flat_min_snr": 5.0,          # starless frame with signal >= 5x its noise and ...
        "flat_max_exposure": 5.0,     # ... exposure up to 5 s is a flat
        "light_min_structure": 15.0,  # ...or at least 3 stars plus bright structure 15x the noise (short exposures of a nebula core)
        "exposure_tolerance": 0.15,   # exposures within +/-15% are stacked together
        "contact_sheets": True,
        # Automatic rejection, relative to the frame's own light group (same night, optics, ISO, exposure)
        "reject_fwhm_ratio": 1.5,     # star size above 1.5x the group median: soft (focus, seeing, shake)
        "reject_elongation": 1.6,     # star elongation (major/minor axis) above this: trailing or wind
        "reject_elongation_ratio": 1.3,    # ...or 1.3x the group median, whichever is larger
        "reject_star_ratio": 0.5,     # fewer than half the group's median star count: cloud, haze, dew
        "reject_background_ratio": 2.5,    # sky 2.5x brighter than the group median: twilight, Moon, cloud glow
        "flat_check": True,           # rank candidate flats by how well they explain the lights' vignetting
        "flat_check_frames": 5,       # frames read per candidate flat for that check
        "dark_max_lit_adu": 0.3,      # a 'dark' this much brighter (ADU) in the middle than in the corners
                                      # caught light (cover leak, cloud): rejected, not used as a dark
    },
    "calibrate": {
        "clip_sigma": 3.0,            # sigma clipping when combining frames
        "max_frames": 64,             # use at most this many frames per master (evenly spaced)
        "dark_exposure_tolerance": 0.15,   # a dark matches a light within +/-15% exposure
        "scale_darks": True,          # no matching dark: bias + dark current scaled from the nearest exposure
        "min_dark_frames": 5,         # a matching dark set with fewer frames loses to a larger set scaled
        "dark_optimise": True,        # fit the dark current to each light (temperature changes, library darks)
        "flat_min_level": 0.10,       # flat below this fraction of its peak = outside the image circle
        "hot_sigma": 8.0,             # hot pixels: this many robust sigmas above the master dark's median
        "hot_from_lights": True,      # no dark at all: find hot pixels from the median of the lights
        "share_library_masters": True,     # masters from the calibration library are built once and shared
        "workers": 0,                 # 0 = min(4, CPU count - 1); each worker holds ~0.5 GB
    },
    "stack": {
        "bands": "auto",              # stack in bands of rows so a large sensor fits in memory: "auto" (only when
                                      # one worker wouldn't fit whole), or a number (1 = the whole frame at once)
        "min_frames": 5,              # light groups with fewer frames are not stacked
        "max_stars": 150,             # stars used for registration
        "match_tol_px": 2.0,          # star match tolerance after alignment (full-res px)
        "min_matches": 8,             # matched stars needed to accept a frame's alignment
        "clip_sigma": 3.0,            # outlier rejection (satellites, planes, hot pixels, cosmic rays)
        "min_clip_frames": 5,         # rejection only where at least this many frames cover a pixel
        "interpolation": "lanczos",   # "lanczos", "cubic" or "linear" (resampling when aligning)
        "saturation_level": 0.85,     # raw level (fraction of clipping) treated as saturated
        "normalise": "stars",         # "stars" (matched star fluxes) or "background" (noise scale)
        "weights": "noise",           # "noise" (1/noise^2 after normalisation) or "equal"
        "pattern_removal": True,      # measure the fixed sensor pattern from the lights and remove it
                                      # (stops 'walking noise' streaks when frames drift without dithering)
        "pattern_frames": 24,         # frames used to measure it (memory: ~16 MB each)
        "pattern_min_frames": 10,     # smaller stacks skip it
        "deband_frames": True,        # remove each frame's row banding (DSLR read-out) before stacking;
                                      # only frames whose rows clearly differ more than noise are changed
        "trails": "mask",             # satellite and plane trails: "mask" (found in each frame and left out of it
                                      # before stacking), "report" (found and reported; the clipping alone
                                      # removes them), "off"
        "trail_sigma": 2.5,           # trail pixels: this many x the noise of the slightly smoothed frame
        "trail_min_length": 0.08,     # shortest trail, as a share of the frame's shorter side
        "outputs": {"tiff16": True, "float32": True, "fits": True},   # the preview JPEGs are always written
        "jpeg_quality": 95,
        "workers": 0,                 # 0 = from free memory (about 145 bytes per sensor pixel each), at most 3
    },
    "integrate": {
        "min_star_matches": 8,        # matched stars to align a stack to the reference
        "gradient_match": "smooth",   # matching each stack's sky brightness to the reference: "smooth" surface, "quadratic", "plane", "offset"
        "colour_match": "quadratic",  # matching each stack's sky colour to the reference (same choices; "smooth" would
                                      # copy the reference night's large colour blotches onto every stack)
        "colour_vignetting": True,    # even out each stack's colour from the middle of the field to its edge
                                      # (a flat that doesn't quite match leaves pink or blue corners)
        "saturation_feather_px": 6,   # soft hand-over where a long exposure saturates (HDR)
        "edge_feather_px": None,      # each stack's weight fades in over this distance from the edge of its field
                                      # (None = 8% of the width)
        "outputs": {"tiff16": True, "float32": True, "fits": True},   # the preview JPEGs are always written
        "jpeg_quality": 95,
    },
    "finish": {
        "engine": "auto",             # "auto" (GraXpert when installed, else built in), "builtin", "graxpert"
        "graxpert_path": None,        # GraXpert executable; None = look in _tools\\GraXpert, Program Files, PATH
        "graxpert_smoothing": 0.1,    # GraXpert background extraction smoothing (0..1)
        "graxpert_denoise_strength": 0.5,  # GraXpert AI denoising strength (0..1)
        "crop": "auto",               # "auto" = largest rectangle with data everywhere, "none"
        "crop_min_depth": 0.3,        # ...and at least this fraction of the full integration (when a weight map exists)
        "crop_margin": 0.01,          # trim this fraction more on each side
        "background_degree": 3,       # built-in sky model: polynomial degree (1 plane .. 4); higher follows more,
                                      # but can eat faint nebulosity that fills the frame
        "background_cells": 32,       # sky sampled in about this many cells across
        "background_colour_detail": True,  # also remove a colour tint the polynomial can't follow (along an edge,
                                      # in a corner); the sky's brightness and the nebula's colour are left alone
        "deband": True,               # remove row/column banding (Canon read-out pattern) when it stands out
        "align_colours": True,        # correct colour fringes on stars (a lens's lateral chromatic aberration)
        "colour": "auto",             # "auto": star colours matched to Gaia when the picture can be plate-solved
                                      # (ASTAP installed, Gaia reachable or cached), else the star balance;
                                      # "photometric": the same, warning when it can't; "matrix": camera colour
                                      # matrix + star balance; "none"
        "photometric_min_stars": 20,  # photometric colour needs at least this many stars matched to Gaia
        "photometric_mag_limit": None,  # faintest Gaia stars downloaded (G); None = from the field size
        "chart": True,                # chart.jpg (with a plate solve): RA/Dec grid, NGC/IC/Messier objects, N/E
        "chart_max_labels": 40,       # label at most this many objects (Messier and named ones first)
        "star_white_balance": "auto", # make the average star white (also removes a filter's tint): "auto" (the
                                      # image's stars, unless few or unusual -- then the balance this camera and
                                      # optics gave on other targets), "image", "equipment", "none"
        "balance_min_stars": 40,      # fewer stars than this: the image's own balance isn't trusted (auto)
        "balance_tolerance": 1.3,     # own balance differs from the equipment's by more than this factor (auto)
        "noise_reduction": "normal",  # noise reduction: "off", "light", "normal" or "strong" (sets denoise and
                                      # colour_denoise below, unless those are given)
        "denoise": None,              # detailed: luminance noise reduction (0 = off, 1 = normal, 2 = strong); None = from noise_reduction
        "colour_denoise": None,       # detailed: colour-noise reduction (1.5 = normal); None = from noise_reduction
        "looks": ["natural", "hdr", "enhanced"],   # also "eye": as natural, stars always in their true colour
        "star_colour": "true",        # star colours in natural/hdr/enhanced: "true" (from each star's temperature:
                                      # pale, as the eye sees them), "measured" (each star's average camera colour,
                                      # vivid) or "white"
        "star_colour_amount": 1.0,    # how much star colour (0 = white, 1 = as chosen above, 1.5 = stronger)
        "star_saturation": 1.0,       # colour strength of the stars (1 = as painted above; the nebula's is saturation)
        "star_reduction": "off",      # make stars smaller so the nebula stands out: "off", "light" or "strong"
        "eye_reference_k": 5800,      # a star this hot is white: in the eye look (the median star) and in
                                      # photometric colour (Sun-like); lower = warmer stars
        "eye_colour_scale": 1.0,      # eye: spread of temperatures (1 = as measured; <1 calmer, >1 stronger)
        "sky_colour": "compare",      # large colour blotches in the faint sky: "compare" (keep the colour the nights
                                      # agree on, fade the rest), "smooth" (fade colour where the sky has no
                                      # brightness to carry it), "neutral" (stronger: only bright nebula keeps
                                      # its colour) or "keep" (leave as stacked)
        "stretch": "normal",          # brightness of the faint parts: "gentle" (darker sky, quieter -- for short
                                      # total exposures), "normal" or "strong" (sets sky_level and shadows_mad below)
        "sky_level": None,            # detailed: brightness of the sky in the pictures (0..1; normal 0.07, about 18 of
                                      # 255); None = from stretch
        "stretch_level": None,        # detailed: how far the faint parts are lifted: the sky's level before it is darkened
                                      # to sky_level (normal 0.15); None = from stretch
        "shadows_mad": None,          # detailed: black point this many noise levels below the sky (normal 2.8); None = from stretch
        "background_smoothing": 1.0,  # clean sky in the pictures: where there is only sky (no nebula, galaxy or star),
                                      # brightness and colour are averaged out (0 = off, 1 = normal, 2 = wider)
        "sky_smoothing_px": 12,       # ...over about this many pixels
        "sky_grain": 0.25,            # ...keeping this much of the sky's own texture (0 = perfectly smooth)
        "saturation": 1.25,           # colour strength (1 = as calibrated, 1.25 normal, 1.5 vivid)
        "hdr_scale": 0.02,            # hdr: size of the brightness 'base' that is compressed (fraction of width)
        "hdr_strength": 0.6,          # hdr: how much brighter-than-usual regions are compressed (0..1)
        "enhance_contrast": 0.6,      # enhanced: local contrast
        "enhance_scale_px": 12,       # enhanced: scale of that contrast (px)
        "enhance_saturation": 1.35,   # enhanced: extra colour on top of saturation
        "tiff16": True,
        "jpeg_quality": 95,
    },
    "platesolve": {                   # ASTAP (free, https://www.hnsky.org/astap.htm) for photometric colour and the chart
        "enabled": "auto",            # "auto" = when ASTAP is installed; True = warn if it isn't; False = never
        "astap_path": None,           # astap_cli / astap executable; None = look in the usual places
        "database": None,             # ASTAP star database, e.g. "d50"; None = ASTAP's own choice
        "radius_deg": 15,             # search radius around the object the folder is named after
        "timeout_s": 180,             # give ASTAP this long (s)
        "check_stacks": True,         # plate-solve each stack and check its image scale against the gear setup's
    },
    "video": {
        "seconds_per_frame": 10.0,    # SER/AVI/MP4: average this much video into one frame
    },
    "render": {
        "gradient_degree": 1,         # previews only: sky gradient removed (0 = none, 1 = plane, 2 = quadratic)
        "stf_target": 0.20,           # previews: the sky background is stretched to this level
        "stf_shadows_mad": 2.8,       # previews: black point this many MADs below the background
        "hdr_strength": 600.0,        # HDR preview: asinh softening (higher = more compression of bright cores)
        "colour_saturation": 1.3,     # previews: colour boost after stretching
    },
}
