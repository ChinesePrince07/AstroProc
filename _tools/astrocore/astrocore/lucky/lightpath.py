"""The processing path of a Sun or Moon capture, from the light its filters let through (for
solarproc and lunarproc).

The gear setup's filters say it (gear.Setup.light: "white-light", "h-alpha", "ca-k", "narrowband",
"ir-pass", "uv-pass", "colour" or None). With no filter in the setup the picture is looked at: a
colour camera behind an H-alpha filter records deep red only (red far above green and blue), behind
a Ca-K filter violet (blue above red and green), and white light is near neutral. A mono camera can't
tell: its path is the setup's, else white light, and the report says it was assumed. When the setup
and the picture disagree (a filter in the setup, another colour in the picture), choose() keeps the
setup's and says so: the gear check notes the disagreement.

For the Moon (body "moon", 0.26) the same colours mean other filters: deep red alone is a red or
IR-pass filter on a colour camera ("red"), violet or blue alone a blue filter ("blue"), near neutral
white light; a colour-filter path ("colour") on a mono camera is one channel of a colour set.
"""
from __future__ import annotations

import numpy as np

HALPHA_RATIO = 3.0           # red over green (and over blue) at least this: H-alpha on a colour camera
CAK_RATIO = 1.6              # blue over green and over red at least this: Ca-K
SOLAR_PATHS = ("white-light", "h-alpha", "ca-k")
_MOON_NAMES = {"h-alpha": ("red", "deep red only: a red or IR-pass filter"),
               "ca-k": ("blue", "violet or blue only: a blue filter")}


def guess(img, mask=None, body: str = "sun") -> dict:
    """What the picture's colour says: {"light": "h-alpha", "ca-k", "white-light" or None (mono),
    "ratios": {"r_g", "b_g"}}. `img`: BGR (or mono), linear; `mask`: where the disc is. body "moon":
    "red" and "blue" instead of "h-alpha" and "ca-k"."""
    out = _guess(img, mask)
    if body == "moon" and out.get("light") in _MOON_NAMES:
        name, why = _MOON_NAMES[out["light"]]
        out.update(light=name, reason=why)
    return out


def _guess(img, mask=None) -> dict:
    a = np.asarray(img, np.float32)
    if a.ndim == 2 or a.shape[-1] == 1:
        return {"light": None, "reason": "a mono camera: its colour doesn't say which filter"}
    m = np.ones(a.shape[:2], bool) if mask is None else np.asarray(mask, bool)
    if m.sum() < 50:
        return {"light": None, "reason": "too little of the disc to measure"}
    out = ~m
    sky = np.median(a[out], axis=0) if out.sum() >= 50 else np.zeros(3, np.float32)
    med = np.median(a[m], axis=0) - sky
    b, g, r = (max(float(v), 1e-9) for v in med)
    ratios = {"r_g": round(r / g, 3), "b_g": round(b / g, 3), "r_b": round(r / b, 3)}
    if r / g >= HALPHA_RATIO and r / b >= HALPHA_RATIO:
        return {"light": "h-alpha", "ratios": ratios, "reason": "deep red only"}
    if b / g >= CAK_RATIO and b / r >= CAK_RATIO:
        return {"light": "ca-k", "ratios": ratios, "reason": "violet only"}
    return {"light": "white-light", "ratios": ratios, "reason": "near neutral colour"}


def choose(setup_light: str | None, seen: dict | None, default: str = "white-light") -> dict:
    """The path to take: the setup's filter first, else what the picture says, else `default`.
    Returns {"light", "how", "disagreement" (a message, or None)}."""
    seen_light = (seen or {}).get("light")
    if setup_light:
        msg = None
        moon_clash = (setup_light in ("white-light", "uv-pass") and seen_light in ("red", "blue")) or \
            (setup_light in ("red", "blue") and seen_light == "white-light")
        if seen_light and seen_light != setup_light and (setup_light in SOLAR_PATHS or moon_clash):
            msg = (f"the gear setup's filter says {setup_light}, but the picture looks like {seen_light} "
                   f"({(seen or {}).get('reason')}): is the setup's filter right?")
        return {"light": setup_light, "how": "the gear setup's filter", "disagreement": msg}
    if seen_light:
        return {"light": seen_light, "how": f"guessed from the picture ({seen.get('reason')}): no filter in the setup",
                "disagreement": None}
    return {"light": default, "how": f"assumed ({(seen or {}).get('reason') or 'no filter in the setup'})",
            "disagreement": None}
