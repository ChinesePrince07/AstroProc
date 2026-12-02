"""What a target name means: a comet, an asteroid or dwarf planet, a planet, the Moon, a deep-sky
object or a position.

    resolve("C/2023 A3")        comet (JPL Horizons)          also "C2023 A3 Tsuchinshan-ATLAS", "12P"
    resolve("Jupiter")          planet (Horizons 599)          Mercury ... Neptune
    resolve("Moon")             the Moon (Horizons 301)
    resolve("Ceres")            asteroid / dwarf planet         "1 Ceres", "4 Vesta", "2024 YR4", "Pluto"
    resolve("M 42")             deep sky (astrocore's NGC/IC/Messier catalogue)
                                                                 "NGC 7000", "IC 434", "Andromeda Galaxy"
    resolve("83.82,-5.39")      a position (RA, Dec in degrees), named "RA 83.82 Dec -5.39"

Moving targets get their positions from Horizons; deep-sky objects and positions are fixed.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import sky

# kinds
COMET, ASTEROID, PLANET, MOON, DEEPSKY, FIXED = "comet", "asteroid", "planet", "moon", "deep sky", "position"
SUN = "sun"
MOVING = (COMET, ASTEROID, PLANET, MOON, SUN)
DISCS = (SUN, MOON, PLANET)         # drawn as discs in the framing preview (the surveys don't show them)

DWARF_PLANETS = {"pluto": ("Pluto", "999"), "eris": ("Eris", "136199;"), "makemake": ("Makemake", "136472;"),
                 "haumea": ("Haumea", "136108;"), "ceres": ("Ceres", "1;")}


@dataclass
class Target:
    query: str                      # what was asked for
    kind: str                       # COMET ... FIXED
    name: str                       # for titles: "C/2023 A3", "Jupiter", "M 42 Great Orion Nebula"
    folder: str                     # its plans' folder name under _plans\ ("C2023 A3", "M 42", "Jupiter")
    command: str | None = None      # Horizons COMMAND for moving targets
    ra: float = float("nan")        # fixed targets: J2000 degrees
    dec: float = float("nan")
    mag: float = float("nan")       # catalogue magnitude (fixed targets)
    maj_arcmin: float = float("nan")    # catalogue size (deep sky)
    min_arcmin: float = float("nan")
    pa_deg: float = float("nan")
    type: str = ""                  # "emission nebula", "galaxy" ... (deep sky)
    aliases: list[str] = field(default_factory=list)

    @property
    def moving(self) -> bool:
        return self.kind in MOVING

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in ("query", "kind", "name", "folder", "command", "type")}
        if not self.moving:
            d.update(ra=self.ra, dec=self.dec, mag=self.mag, maj_arcmin=self.maj_arcmin,
                     min_arcmin=self.min_arcmin, pa_deg=self.pa_deg)
        return d


def safe_folder(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 _.+-]+", "", name.replace("/", ""))).strip() or "target"


class UnknownTarget(ValueError):
    pass


def resolve(text: str) -> Target:
    q = (text or "").strip()
    if not q:
        raise UnknownTarget("no target given")
    low = q.lower()
    # a position: "RA,Dec" in degrees
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*([+-]?\d+(?:\.\d+)?)\s*", q)
    if m:
        ra, dec = float(m[1]) % 360, float(m[2])
        if not -90 <= dec <= 90:
            raise UnknownTarget(f"'{q}': declination must be between -90 and +90")
        name = f"RA {ra:.2f} Dec {dec:+.2f}"
        return Target(q, FIXED, name, safe_folder(name), ra=ra, dec=dec)
    if low in ("moon", "the moon", "luna"):
        return Target(q, MOON, "Moon", "Moon", command=sky.MOON)
    if low in ("sun", "the sun", "sol"):
        return Target(q, SUN, "Sun", "Sun", command=sky.SUN)
    for pname, pid in sky.PLANETS.items():
        if low == pname.lower():
            return Target(q, PLANET, pname, pname, command=pid)
    if low in DWARF_PLANETS:
        name, cmd = DWARF_PLANETS[low]
        return Target(q, ASTEROID, name, name, command=cmd)
    from astrocore import horizons
    des = horizons.designation_from_name(q)
    if des:
        return Target(q, COMET, des, safe_folder(des), command=horizons.comet_command(des))
    from astrocore import skycat
    o = skycat.find(q)
    if o is not None:
        label = o.designation + (f" {o.common[0]}" if o.common else "")
        return Target(q, DEEPSKY, label, safe_folder(o.designation), ra=o.ra, dec=o.dec, mag=o.mag,
                      maj_arcmin=o.maj_arcmin, min_arcmin=o.min_arcmin, pa_deg=o.pa_deg, type=o.kind,
                      aliases=[o.name] + list(o.common))
    # asteroids: "433 Eros", "(4) Vesta", "4", "2024 YR4", or a name Horizons knows ("Vesta")
    if re.fullmatch(r"\(?\d+\)?(\s+\D.*)?", q) or re.fullmatch(r"\d{4}\s?[A-Z]{2}\d{0,3}", q) \
            or re.fullmatch(r"[A-Za-z][A-Za-z' -]{2,}", q):
        cmd = horizons.small_body_command(q)
        return Target(q, ASTEROID, q, safe_folder(q), command=cmd)
    raise UnknownTarget(f"don't know the target '{q}': give a comet designation (C/2023 A3, 12P), a planet, "
                        "Moon, the Sun, an asteroid (433 Eros, 2024 YR4), a catalogue name (M 42, NGC 7000, IC 434) "
                        "or RA,Dec in degrees")


def fixed_rows(t: Target, start_utc, stop_utc, step_min: int) -> list[dict]:
    """An 'ephemeris' for a target that doesn't move: rows like Horizons' with its fixed position
    (motion 0), the Sun's elongation computed here, so the planner treats every target alike."""
    import datetime as dt
    rows = []
    tt = start_utc - dt.timedelta(minutes=step_min)
    end = stop_utc + dt.timedelta(minutes=2 * step_min)
    step = dt.timedelta(minutes=max(step_min, 60))
    nan = float("nan")
    while tt <= end + step:
        sr, sd = sky.sun_radec(tt)
        rows.append({"time": tt, "ra": t.ra, "dec": t.dec, "ra_rate": 0.0, "dec_rate": 0.0, "tmag": t.mag,
                     "r": nan, "delta": nan, "sot": sky.separation(t.ra, t.dec, sr, sd), "phase": nan,
                     "psang": nan, "psamv": nan, "ang_diam": t.maj_arcmin * 60 if math.isfinite(t.maj_arcmin) else nan,
                     "illum": nan})
        tt += step
    return rows
