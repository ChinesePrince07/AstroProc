"""Reading numbers that may be missing or malformed (CSV cells, JSON fields, settings).

gear.py and history.py keep their own copies: AstroProc loads those two files on their own, outside
the astrocore package, so they can't import this one.
"""
from __future__ import annotations

import math

NAN = float("nan")


def to_float(x, default=NAN) -> float:
    """`x` as a float, or `default` if it can't be read as one (inf and nan pass through)."""
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def finite_float(x, default=NAN) -> float:
    """`x` as a float if it is a finite number, else `default`."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default
