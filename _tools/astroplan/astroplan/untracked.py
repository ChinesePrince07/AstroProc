"""How long an untracked (fixed-tripod) exposure can be before the stars trail.

Two rules of thumb are in common use, and they are not the same question:

* the **500 rule** is the old rough one: 500 / focal length, in seconds, whatever the camera;
* the **NPF rule** (Frederic Michaud's) also uses the aperture and the pixel pitch, so a fine-pitch
  sensor behind a fast lens gets a shorter exposure: (35 x N + 30 x p) / f, where N is the f-number,
  p the pixel pitch in um and f the focal length in mm.

Both are about a star staying on one pixel at the celestial equator. A star at declination d moves
cos(d) times as fast, so it can be exposed that much longer: the NPF exposure is divided by cos(d),
and d = 0 (the equator) is the worst case. The 500 rule has no declination in it.

plan.py's max_exp_fixed_s answers the neighbouring question for one target: how long it can be
exposed before it trails a given number of pixels, from its declination and the image scale.
"""
from __future__ import annotations

import math


def five_hundred(focal_mm: float) -> float:
    """The 500 rule: 500 / focal length, in seconds."""
    _positive("focal length", focal_mm)
    return 500.0 / focal_mm


def npf(focal_mm: float, f_number: float, pixel_um: float, dec_deg: float = 0.0) -> float:
    """The NPF rule in seconds: (35 x N + 30 x p) / f, divided by cos(declination)."""
    _positive("focal length", focal_mm)
    _positive("f-number", f_number)
    _positive("pixel pitch", pixel_um)
    if not -90.0 <= dec_deg <= 90.0:
        raise ValueError(f"declination {dec_deg:g} is not between -90 and 90 degrees")
    cos = math.cos(math.radians(dec_deg))
    if cos < 1e-6:
        raise ValueError("at the celestial pole (declination 90) the NPF rule has no finite answer")
    return (35.0 * f_number + 30.0 * pixel_um) / focal_mm / cos


def exposures(focal_mm: float, f_number: float, pixel_um: float, dec_deg: float = 0.0) -> dict:
    """Both rules at once: {"five_hundred_s", "npf_s", "declination_deg"}."""
    return {"five_hundred_s": five_hundred(focal_mm),
            "npf_s": npf(focal_mm, f_number, pixel_um, dec_deg),
            "declination_deg": float(dec_deg)}


def _positive(what: str, value: float) -> None:
    """A number above 0, or a ValueError that names the bad one."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number above 0 (got {value!r})") from None
    if not math.isfinite(v) or v <= 0:
        raise ValueError(f"{what} must be a number above 0 (got {value!r})")
