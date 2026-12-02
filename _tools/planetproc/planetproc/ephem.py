"""How big a planet looks on a date: JPL Horizons (through astrocore.horizons, cached) or the
built-in ephemeris (astrocore.planets) when Horizons can't be reached.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

# the planets' sizes, poles and built-in positions are astrocore's; these names stay for planetproc's code
from astrocore.planets import (  # noqa: F401
    ARCSEC_PER_RAD,
    AU_KM,
    EQ_DIAMETER_KM,
    HORIZONS_ID,
    POLAR_RATIO,
    POLES,
    SATURN_POLE,
    SATURN_RING_RATIO,
    builtin,
    geocentric,
    saturn_ring_tilt,
    sub_earth_latitude,
)

_HORIZONS_DOWN = False      # after one failure, don't wait on Horizons again in this process


def angular_diameter(planet: str, start: dt.datetime, stop: dt.datetime | None = None,
                     cache_dir: Path | None = None, use_horizons: bool = True, fetch=None) -> dict | None:
    """The planet's equatorial angular diameter (arcsec) in the middle of a capture:
    {"ang_diam", "source"[, "horizons_error"][, "ring_tilt" (Saturn)]}; None for an unknown planet.
    Horizons answers are cached in cache_dir, so re-runs work offline."""
    global _HORIZONS_DOWN
    if planet not in EQ_DIAMETER_KM:
        return None
    stop = stop or start
    mid = start + (stop - start) / 2
    out = None
    err = None
    import os
    if os.environ.get("PLANETPROC_OFFLINE"):              # tests: never reach the internet
        use_horizons = False
    if use_horizons and not _HORIZONS_DOWN:
        try:
            from astrocore import horizons
            r = horizons.query(HORIZONS_ID[planet], start, stop, {}, step_min=10, timeout_s=15,
                               cache_dir=cache_dir, quantities="13,20", fetch=fetch)
            v = horizons.at(r["rows"], mid).get("ang_diam") if r.get("ok") else None
            if v is not None and math.isfinite(v) and v > 0:
                cached = str(r.get("source", "")).startswith("cache")
                out = {"ang_diam": round(float(v), 3), "source": "JPL Horizons" + (" (cached)" if cached else "")}
            else:
                err = r.get("error") or "no angular diameter in the answer"
        except Exception as e:  # noqa: BLE001 - astrocore missing or broken: use the built-in
            err = f"{type(e).__name__}: {e}"
        if out is None:
            _HORIZONS_DOWN = True
    if out is None:
        b = builtin(planet, mid)
        out = {"ang_diam": round(b["ang_diam"], 3), "source": "built-in ephemeris"}
        if err:
            out["horizons_error"] = err
    if planet == "Saturn":
        out["ring_tilt"] = round(saturn_ring_tilt(mid), 2)
    return out
