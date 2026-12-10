"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options.
`deepskyproc init-config my.json` writes DEFAULTS so every setting can be edited.
"""
from __future__ import annotations

import copy
import inspect
from pathlib import Path

from astrocore import defaults as _defaults
from astrocore import settings as _settings

DEFAULTS: dict = copy.deepcopy(_defaults.DEFAULTS)     # astrocore/defaults.py: the settings and their defaults

# Gear settings of earlier versions: the gear (pixel size, focal length) now comes only from the
# shared gear file (AstroProc's Gear tab). Found in a settings file or --set, they are ignored with
# one warning (IGNORED lists them).
LEGACY_SECTIONS = ("camera", "optics", "telescope", "lens")
LEGACY_KEYS = {"platesolve": ("focal_mm", "pixel_um"), "stack": ("pixel_um", "focal_mm"),
               "finish": ("pixel_um", "focal_mm")}
IGNORED: list[str] = []
# Settings that no longer do anything: found in a settings file or --set, they are dropped with one warning each
RETIRED = {f"{sec}.outputs.jpeg": "the preview JPEGs are always written (AstroProc and the review show them)"
           for sec in ("stack", "integrate")}
RETIRED_SEEN: list[str] = []


# settings with a fixed set of values (a GUI shows a list to pick from)
CHOICES = {
    "general.target_mode": ["catalogue", "any"],
    "stack.interpolation": ["lanczos", "cubic", "linear"],
    "stack.normalise": ["stars", "background"],
    "stack.weights": ["noise", "equal"],
    "stack.trails": ["mask", "report", "off"],
    "integrate.gradient_match": ["smooth", "quadratic", "plane", "offset"],
    "integrate.colour_match": ["quadratic", "smooth", "plane", "offset"],
    "finish.sky_colour": ["compare", "smooth", "neutral", "keep"],
    "finish.engine": ["auto", "builtin", "graxpert"],
    "finish.crop": ["auto", "none"],
    "finish.colour": ["auto", "photometric", "matrix", "none"],
    "platesolve.enabled": ["auto", True, False],
    "finish.star_white_balance": ["auto", "image", "equipment", "none"],
    "finish.star_colour": ["measured", "true", "white"],
    "finish.star_reduction": ["off", "light", "strong"],
    "finish.stretch": ["gentle", "normal", "strong"],
    "finish.noise_reduction": ["off", "light", "normal", "strong"],
}
EXTRA_HELP = {
    "platesolve.check_stacks": "after stacking, plate-solve each stack (when ASTAP is installed) and check its "
                               "image scale against the gear setup's (pauses when more than 10 % off)",
    "general.target_mode": '"catalogue": target folders are named by a catalogue designation (target_match); '
                           '"any": every top-level library folder with raw files is a target',
    "general.target_match": "folder names that are targets (regular expressions, case-insensitive): a catalogue "
                            "designation at the start, e.g. M42, NGC 7000, IC 434, Sh2-155",
    "general.target_exclude": "folder names that are never targets, even when they match (regular expressions, "
                              "case-insensitive): comets, eclipses, the Moon, the planets and the Sun, which have "
                              "tools of their own",
    "inventory.contact_sheets": "write contact sheets (a thumbnail of every frame with its class) for the review "
                                "after the inventory",
    "stack.outputs": "files written for each stack besides the preview JPEGs: float32 (stack_float32.tif, for "
                     "other programs), fits (stack.fits with its header), tiff16 (preview.tif)",
    "stack.jpeg_quality": "JPEG quality of the stack's preview pictures (1-100)",
    "integrate.outputs": "files written for each integration besides the preview JPEGs: float32 "
                         "(combined_float32.tif), fits (combined.fits), tiff16 (preview.tif)",
    "integrate.jpeg_quality": "JPEG quality of the integration's preview pictures (1-100)",
    "finish.tiff16": "also write each finished picture as a 16-bit TIFF beside its JPEG",
    "finish.jpeg_quality": "JPEG quality of the finished pictures (1-100)",
}


def _merge(base: dict, extra: dict, path: str = "") -> dict:
    return _settings.merge(base, extra, path)


def strip_legacy(cfg: dict) -> list[str]:
    """Remove the old gear settings from a settings dict (in place); returns their names."""
    gone = []
    for sec in LEGACY_SECTIONS:
        if sec in cfg and sec not in DEFAULTS:
            v = cfg.pop(sec)
            gone += [f"{sec}.{k}" for k in v] if isinstance(v, dict) and v else [sec]
    for sec, keys in LEGACY_KEYS.items():
        if isinstance(cfg.get(sec), dict):
            for k in keys:
                if k in cfg[sec] and k not in DEFAULTS.get(sec, {}):
                    cfg[sec].pop(k)
                    gone.append(f"{sec}.{k}")
            if not cfg[sec]:
                cfg.pop(sec)
    for key in RETIRED:
        sec, sub_, k = key.split(".")
        part = cfg.get(sec, {}).get(sub_) if isinstance(cfg.get(sec), dict) else None
        if isinstance(part, dict) and k in part:
            part.pop(k)
            if key not in RETIRED_SEEN:
                RETIRED_SEEN.append(key)
    return gone


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    import json
    cfg = copy.deepcopy(DEFAULTS)
    for extra in ([json.loads(Path(path).read_text(encoding="utf-8"))] if path else []) + \
                 ([copy.deepcopy(overrides)] if overrides else []):
        for n in strip_legacy(extra):
            if n not in IGNORED:
                IGNORED.append(n)
        cfg = _merge(cfg, extra)
    return cfg


def write_default_config(path: str | Path) -> None:
    _settings.write_default_config(DEFAULTS, path)


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, a help line and (for some) the allowed values, for
    a GUI to build a form."""
    return _settings.describe_settings(DEFAULTS, [Path(inspect.getsourcefile(_defaults))], CHOICES, EXTRA_HELP)
