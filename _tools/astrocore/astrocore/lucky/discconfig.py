"""Settings for the Sun and Moon tools (solarproc, lunarproc): what their config.py modules share.

Each tool keeps its own DEFAULTS (with the comments its settings form shows), CHOICES and checks of
its own finishing options; loading, checking, the non-default settings, the site and the targets
are here. Standard library only: the tools' `info` imports their config.py, which imports this.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path


def check(cfg: dict, choices: dict, non_negative=(), unit=(), more=None) -> None:
    """Raise ValueError for the first bad setting: a value not in `choices` (stack.drizzle may be any
    number), a `finish` key in `non_negative` below 0, one in `unit` outside 0-1, whatever `more(cfg)`
    raises, and a site with only one of latitude and longitude."""
    for key, allowed in choices.items():
        sec, name = key.split(".")
        v = cfg[sec][name]
        if v not in allowed and not (key == "stack.drizzle" and isinstance(v, (int, float))):
            raise ValueError(f"{key} must be one of {', '.join(map(str, allowed))}, got {v!r}")
    for k in non_negative:
        v = cfg["finish"][k]
        if not isinstance(v, (int, float)) or v < 0:
            raise ValueError(f"finish.{k} must be a number 0 or more, got {v!r}")
    for k in unit:
        if not 0 <= float(cfg["finish"][k]) <= 1:
            raise ValueError(f"finish.{k} must be between 0 and 1")
    if more:
        more(cfg)
    g = cfg["general"]
    if (g["site_lat"] is None) != (g["site_lon"] is None):
        raise ValueError("general.site_lat and general.site_lon go together: set both or neither")


def load_config(defaults: dict, check_fn, path: str | Path | None = None, overrides: dict | None = None) -> dict:
    """DEFAULTS < the config file < the overrides, the site filled from the shared site file when the
    settings have none, then `check_fn(cfg)`."""
    from astrocore.settings import merge as _merge
    cfg = copy.deepcopy(defaults)
    if path:
        with open(path, encoding="utf-8") as fh:
            cfg = _merge(cfg, json.load(fh))
    if overrides:
        cfg = _merge(cfg, overrides)
    from astrocore import site as _site
    # no site of its own: the shared site file (AstroProc's Site tab)
    _site.fill(cfg["general"], lat="site_lat", lon="site_lon", h="site_h", tz=None,
               name=cfg["general"].get("site_name"))
    check_fn(cfg)
    return cfg


def non_defaults(defaults: dict, cfg: dict) -> dict:
    """The settings that differ from DEFAULTS (the library root left out)."""
    out = {}
    for sec, items in cfg.items():
        for k, v in items.items():
            if defaults.get(sec, {}).get(k, object()) != v and k != "root":
                out.setdefault(sec, {})[k] = v
    return out


def site_of(cfg: dict) -> dict | None:
    g = cfg["general"]
    if g.get("site_lat") is None or g.get("site_lon") is None:
        return None
    return {"lat": float(g["site_lat"]), "lon": float(g["site_lon"]), "h": float(g.get("site_h") or 0.0)}


def targets_of(cfg: dict, body: str) -> dict:
    """The words of general.targets as one target, `body` (astrocore.lucky.captures)."""
    return {body: [t for t in cfg["general"]["targets"] if t.lower() != body.lower()]}
