"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options (--set, --planet ...).
Config files are nested {"section": {"key": value}}. Unknown keys are errors; keys starting with "_"
are ignored (comments). `planetproc init-config my.json` writes every setting with its default.

Two sections are open maps whose keys are names: "cameras" (add your own camera) and "planets".
Their entries are objects; an entry that already exists is updated key by key.

The gear (pixel size, sensor size, focal length, mirroring) is not a setting: it comes only from
the shared gear file (AstroProc's Gear tab; see gearcheck.py). Such keys in older settings files
(cameras.<name>.pixel_um ...) are ignored and listed in IGNORED, which the command line reports once.

This module must stay free of heavy imports: `planetproc info` uses it.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULTS: dict = {
    "general": {
        "root": None,                  # photo library; normally given with --root
        "output_dir": "_processed",    # shared output folder (name under the library, or an absolute path)
        "targets": ["Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune"],  # planet names looked for
                                       # in folder names (case-insensitive): a capture sits under one of these
        "skip_dirs": ["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"],  # folders never
                                       # searched for captures (* matches any letters): other programs' outputs
        "calibration_dirs": ["Cameras"],   # folders holding darks/bias/flats (searched recursively)
        "work_dir": None,              # temp folder for frame crops (default: system temp)
        "workers": 1,                  # captures processed in parallel (each needs ~0.5-1.5 GB RAM)
        "review": False,               # pause at the review points (same as `run --review`)
        "review_points": ["scan"],     # where a review pauses: after the catalogue is made
        "use_horizons": True,          # planet sizes from JPL Horizons (cached); False: the built-in ephemeris
    },
    # Grouping of still-image bursts (phone / DSLR JPG sequences) into one capture.
    "burst": {
        "max_gap_s": 8.0,              # still files further apart than this start a new capture
        "min_frames": 8,               # fewer still files than this in a group are not a capture
    },
    "detect": {
        "min_diameter_px": 12,         # smaller blobs are not treated as a planet
        "dark_capture_snr": 8.0,       # peak/noise below this -> capture is a dark / empty
    },
    "calibration": {
        "use_darks": True,             # subtract a dark (or bias) of the same camera, size, gain and exposure
        "max_exposure_mismatch": 0.15,  # relative
        "hot_pixel_sigma": 6.0,        # hot pixels in the dark (or the frames' median) this far above their neighbours
        "max_dark_frames": 200,         # frames combined into a master dark, bias or flat
        "use_flats": True,              # divide by a flat of the same camera and frame size (raw captures)
        "flat_max_days": 0.0,           # a flat from another session up to this many days away (0: same session only)
    },
    "stack": {
        "backend": "builtin",          # 'builtin' | 'autostakkert'
        "preselect_fraction": 0.6,     # globally best fraction kept for local ranking
        "keep_fraction": "auto",       # share of frames each point keeps: 'auto' (by the frame count, more when
                                       # the seeing was even), or a share (0.5) or percentage (50) to set it
        "min_frames": 20,              # at least this many frames stacked (of a capture that has them)
        "max_frames": 1500,            # at most this many frames stacked per alignment point
        "local_align": True,           # alignment points over the disc (true: when the disc is 60 px or more;
                                       # 'force': always; false: one shift per frame)
        "split_alignment": False,      # alignment points on Bayer frames measured on half the pixels, stacked on
                                       # the other half: no noise aligned onto itself (an honest noise image),
                                       # at a little detail (the truth test: 0.01-0.03 more error)
        "ap_size": "auto",             # alignment-point box size in px, or 'auto'
        "drizzle": "auto",             # 1.0, 1.5, 2.0 or 'auto' (1.0: the camera's own resolution)
        "max_rotation_smear_px": 0.8,  # limit capture window so planet rotation blurs < this
        "reference_frames": 25,        # the best frames averaged into the reference the others are aligned to
    },
    # Combined results: a night's captures of one planet at one image scale stacked together.
    "combine": {
        "enabled": True,               # write a combined result beside the captures' own when two or more fit
        "max_rotation_blur": 0.5,      # how far the planet may turn across the frames used, in units of the blur
                                       # (sigma) measured in the stacks: 0.5 costs the finest detail at most a
                                       # fifth of its contrast, at the disc's centre (Jupiter, 90 mm: 3-5 minutes)
        "max_gap_min": 20.0,           # captures starting more than this after the one before aren't grouped
        "max_scale_difference": 0.04,  # captures whose planet differs in size by more (a Barlow) are kept apart
        "across_scales": True,         # also combine the stacks at different image scales (Barlows), resampled to
                                       # the finest and weighted detail size by detail size (combine_scales.py)
        "scales_max_rotation_blur": 3.0,   # ...leaving out stacks whose details turned more than this many blurs
                                           # (sigma of the finest stack) from its time; nearer ones count less
                                           # at fine detail the further they turned
    },
    # Derotation (derotate.py): a night's stacks of a planet turned to one time and combined, and a timelapse.
    "derotate": {
        "enabled": True,               # write a derotated result when stacks are further apart than the combined
                                       # results allow
        "max_turn_deg": 30.0,          # stacks whose planet turned more than this from the target's time are left
                                       # out of the derotated result (Jupiter: 50 min; Mars: 2 h)
        "min_turn_blur": 1.0,          # ...and none is written when no stack turned more than this many blurs
                                       # (sigma) at the disc's centre (the other combined results cover it)
        "residual": 0.1,               # what derotation leaves of a turn (the globe's shape, the period, the
                                       # axis), counted as a blur against a stack's fine detail
        "timelapse": True,             # also a rotation timelapse (timelapse.gif, timelapse/frame_NNN.png)
        "timelapse_step_deg": 3.0,     # a frame every this many degrees of the planet's rotation
        "timelapse_max_frames": 60,    # at most this many timelapse frames
        "timelapse_fps": 8.0,          # timelapse.gif's frames per second
    },
    "post": {
        "rgb_align": True,             # line up red and blue on green (atmospheric dispersion)
        "style": "reference",          # 'reference': look like the hand-made results (below) | 'faithful': the
                                       # most the data supports, from its measured noise, blur and resolution
                                       # limit and the planet's true colour (faithful.py), no taste added
        "white_balance": "planet",     # 'planet' (the disc's colour set to the planet's true colour, from its
        #                                published albedos; planets.<name>.wb_target for others) |
        #                                'reference' (the reference's, from the hand results) | 'gray' | 'none'
        "reference": "auto",           # the hand-made results to look like: 'auto' (the built-in ones) | 'none'
                                       # | a reference file made with: planetproc fit STACK RESULT
        "adapt": 0.5,                  # per-capture fit: how far each capture's sharpening and contrast move
                                       # from the reference's towards what makes it look like the reference's
                                       # results (0 = not at all, 1 = fully)
        "sharpen": "auto",             # 'auto' (the reference's sharpening) | 'none'
        "sharpen_strength": 1.0,       # multiplier on the sharpening (1 = like the hand results)
        "denoise": 1.0,                # how strictly noisy detail is left unsharpened (higher = smoother)
        "saturation": 1.0,             # colour: 1 = as sharpened, more = stronger
        "gamma": 1.0,                  # 1 = linear like the hand results; more brightens the mid-tones
        "final_scale": 1.0,            # extra upscale for display output
        "pad_factor": 1.6,             # final crop = planet extent * pad
    },
    "autostakkert": {
        "exe": None,                   # path to AutoStakkert.exe (optional)
        "wait_for_output_s": 0,        # >0: poll this long for AS!4 output then post-process it
    },
    # Known cameras: 'match' substrings are compared against the SER instrument / settings 'Camera';
    # 'bayer' is the colour pattern of raw AVIs that don't say. (Pixel size: the gear file.)
    "cameras": {
        "ZWO ASI224MC": {"match": ["ASI224"], "bayer": "RGGB"},
        "ZWO ASI462MC": {"match": ["ASI462"], "bayer": "RGGB"},
        "ZWO ASI385MC": {"match": ["ASI385"], "bayer": "RGGB"},
        "ZWO ASI120MC": {"match": ["ASI120"], "bayer": "GRBG"},
        "ZWO ASI290MC": {"match": ["ASI290"], "bayer": "RGGB"},
        "ZWO ASI678MC": {"match": ["ASI678"], "bayer": "RGGB"},
        "ZWO ASI585MC": {"match": ["ASI585"], "bayer": "RGGB"},
        "ZWO ASI715MC": {"match": ["ASI715"], "bayer": "RGGB"},
        "Player One Neptune-C II": {"match": ["Neptune-C"], "bayer": "RGGB"},
    },
    # rotation period (h) drives the smear limit; wb_target = R:G:B ratio of the disc's median colour
    # (Jupiter and Saturn: as in the hand-processed results; the others approximate)
    "planets": {
        "Mercury": {"rotation_period_h": 1407.5, "wb_target": [1.05, 1.0, 0.90]},
        "Venus": {"rotation_period_h": 96.0, "wb_target": [1.02, 1.0, 0.92]},
        "Mars": {"rotation_period_h": 24.623, "wb_target": [1.40, 1.0, 0.72]},
        "Jupiter": {"rotation_period_h": 9.925, "wb_target": [1.02, 1.0, 0.95]},
        # max_black: the finish's black point at most this share of the globe's brightness. Saturn's
        # rings are fainter than its globe by a different amount in every capture (ring tilt,
        # exposure); the hand result its reference comes from was cut at 0.45, which erased the
        # rings of fainter captures: 0.2 keeps them
        "Saturn": {"rotation_period_h": 10.56, "wb_target": [1.12, 1.0, 0.86], "max_black": 0.2},
        "Uranus": {"rotation_period_h": 17.24, "wb_target": [0.85, 1.0, 1.05]},
        "Neptune": {"rotation_period_h": 16.11, "wb_target": [0.75, 0.95, 1.15]},
        "Unknown": {"rotation_period_h": 10.0, "wb_target": None},
    },
}

# keys a new entry of an open section may leave out
OPTIONAL_KEYS = {"planets": ("max_black",)}
# sections whose keys are names (new entries allowed), with the keys each entry may have
OPEN_SECTIONS = {
    "cameras": {"match": list, "bayer": (str, type(None))},
    "planets": {"rotation_period_h": (int, float), "wb_target": (list, type(None)),
                "max_black": (int, float, type(None))},
}

# gear keys older settings files may still have: ignored (the gear comes only from the gear file)
GEAR_KEYS = {"pixel_um", "pixel_size_um", "sensor_mm", "sensor_size_mm", "focal_mm", "focal_length_mm",
             "mirrored", "mirror", "flip"}
IGNORED: list[str] = []          # "where: key" of gear settings seen (and ignored) while loading
# settings that no longer do anything, with why: older settings files that have them still load, with a warning
RETIRED = {"stack.sigma_clip": "the stacker keeps each alignment point's best frames instead of clipping, so it "
                               "never read this"}
RETIRED_SEEN: list[str] = []     # the retired settings seen while loading
_WHERE = ["settings"]


def _ignore(key: str) -> None:
    note = f"{_WHERE[0]}: {key}"
    if note not in IGNORED:
        IGNORED.append(note)


# settings that are either 'auto' or a number
AUTO_NUMBER = {"stack.keep_fraction", "stack.ap_size", "stack.drizzle"}

# the first config files had these at the top level
_LEGACY_TOP = {"root", "output_dir", "targets", "skip_dirs", "calibration_dirs", "work_dir", "workers"}


def _legacy(cfg: dict) -> dict:
    """Move the first config files' top-level keys into 'general' (old config files keep working)."""
    if not isinstance(cfg, dict):
        raise ValueError("a config file must hold a JSON object")
    out = {}
    for k, v in cfg.items():
        if k in _LEGACY_TOP:
            out.setdefault("general", {})[k] = v
        elif k == "overwrite":
            if v:
                raise ValueError("'overwrite' is no longer a setting: use the --overwrite or --reprocess option")
        else:
            out[k] = v
    if "general" in cfg and isinstance(cfg["general"], dict):
        out["general"] = {**out.get("general", {}), **cfg["general"]}
    return out


def _merge_open(section: str, base: dict, extra, path: str) -> dict:
    if not isinstance(extra, dict):
        raise ValueError(f"Setting '{section}' must be a section of named entries")
    allowed = OPEN_SECTIONS[section]
    out = copy.deepcopy(base)
    for name, entry in extra.items():
        if name.startswith("_"):
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"Setting '{section}.{name}' must be an object like "
                             f"{json.dumps(next(iter(DEFAULTS[section].values())))}")
        cur = out.get(name, {})
        for k, v in entry.items():
            if k.startswith("_"):
                continue
            if k in GEAR_KEYS:
                _ignore(f"{section}.{name}.{k}")
                continue
            if k not in allowed:
                raise ValueError(f"Unknown setting '{section}.{name}.{k}' in config "
                                 f"(allowed: {', '.join(allowed)})")
            if not isinstance(v, allowed[k]):
                raise ValueError(f"Setting '{section}.{name}.{k}' has the wrong type ({type(v).__name__})")
            cur[k] = v
        missing = [k for k in allowed if k not in cur and k not in OPTIONAL_KEYS.get(section, ())]
        if missing:
            raise ValueError(f"New entry '{section}.{name}' needs: {', '.join(missing)}")
        out[name] = cur
    return out


def _merge(base: dict, extra: dict, path: str = "") -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if k.startswith("_"):
            continue                  # allow "_comment" keys in config files
        if k not in out:
            if f"{path}{k}" in RETIRED:
                if f"{path}{k}" not in RETIRED_SEEN:
                    RETIRED_SEEN.append(f"{path}{k}")
                continue
            if k in GEAR_KEYS or (not path and k in ("camera", "optics", "gear")):
                _ignore(f"{path}{k}")
                continue
            raise ValueError(f"Unknown setting '{path}{k}' in config")
        if not path and k in OPEN_SECTIONS:
            out[k] = _merge_open(k, out[k], v, path)
        elif isinstance(out[k], dict):
            if not isinstance(v, dict):
                raise ValueError(f"Setting '{path}{k}' must be a section")
            out[k] = _merge(out[k], v, f"{path}{k}.")
        else:
            out[k] = v
    return out


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    try:
        if path:
            _WHERE[0] = Path(path).name
            with open(path, encoding="utf-8") as fh:
                cfg = _merge(cfg, _legacy(json.load(fh)))
        if overrides:
            _WHERE[0] = "options"
            cfg = _merge(cfg, overrides)
    finally:
        _WHERE[0] = "settings"
    if str(cfg["post"].get("sharpen")).lower() in ("both", "wavelet", "deconv"):
        cfg["post"]["sharpen"] = "auto"           # the older sharpening methods: there is one sharpening now
    for key, allowed in CHOICES.items():
        section, name = key.split(".", 1)
        val = cfg.get(section, {}).get(name)
        ok = {str(a).lower() for a in allowed}
        if val is not None and str(val).lower() not in ok:
            raise ValueError(f"Setting '{key}' must be one of {', '.join(map(str, allowed))}, got '{val}'")
    return cfg


def write_default_config(path: str | Path) -> Path:
    p = Path(path)
    if p.parent and not p.parent.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(DEFAULTS, fh, indent=2)
        fh.write("\n")
    return p


def _type_name(key: str, val) -> str:
    if key in AUTO_NUMBER:
        return "auto|number"
    if val is None:
        return "str|null"
    return type(val).__name__


# settings with a fixed set of values (a GUI shows a list to pick from)
CHOICES = {
    "stack.backend": ["builtin", "autostakkert"],
    "post.white_balance": ["planet", "reference", "gray", "none"],
    "post.sharpen": ["auto", "none"],
    "post.style": ["reference", "faithful"],
}


def _helps() -> dict:
    """The comment after each setting in DEFAULTS above: {(section, key): text}."""
    try:
        from astrocore.settings import comments
    except ImportError:                       # astrocore not found: no help lines, nothing else lost
        return {}
    return comments(Path(__file__))


# Help for each entry of a section whose keys are names (a camera, a planet), which can't carry a comment of their own
_ENTRY_HELP = {
    "cameras": "a known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture "
               "settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size "
               "comes from the gear file",
    "planets": "rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, "
               "and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median "
               "colour, used when the planet has no published true colour (or with white_balance = reference and "
               "no reference for this planet); max_black caps the finish's black point as a share of the globe's "
               "brightness",
}


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, a help line and (for some) the allowed values, for
    a GUI to build a form."""
    helps = _helps()
    out = []
    for section, items in DEFAULTS.items():
        for key, val in items.items():
            k = f"{section}.{key}"
            d = {"key": k, "default": copy.deepcopy(val), "type": _type_name(k, val)}
            if helps.get((section, key)) or section in _ENTRY_HELP:
                d["help"] = helps.get((section, key)) or _ENTRY_HELP[section]
            if k in CHOICES:
                d["choices"] = list(CHOICES[k])
            out.append(d)
    return out


def non_defaults(cfg: dict) -> dict:
    """The settings that differ from the defaults (recorded in each capture's session.json)."""
    diff = {}
    for section, items in cfg.items():
        base = DEFAULTS.get(section, {})
        for k, v in (items or {}).items():
            if base.get(k) != v:
                diff.setdefault(section, {})[k] = v
    return diff


def camera_profile(cfg, *names):
    """Return (camera_name, profile) for the first known camera matching any of the names."""
    for nm in names:
        if not nm:
            continue
        low = nm.lower()
        for cam, prof in cfg["cameras"].items():
            if cam.lower() in low or any(m.lower() in low for m in prof.get("match", [])):
                return cam, prof
    return None, {}


def planet_profile(cfg, planet):
    return cfg["planets"].get(planet) or cfg["planets"]["Unknown"]
