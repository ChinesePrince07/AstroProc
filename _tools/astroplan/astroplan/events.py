"""Events on a night: meteor showers, close pairings (conjunctions) of the planets, the Moon and
bright comets, and the Moon itself.

Meteor showers come from the International Meteor Organization's calendar (via the list of
meteor showers on Wikipedia, 2026 values): active dates, the solar longitude of the peak (so the
peak date is worked out for any year), radiant, speed and ZHR. The rate seen is estimated as
ZHR x 10^(-B |solar longitude - peak|) x sin(radiant altitude) x the Moon's effect (1 - 0.9 x its
illuminated fraction while it is up); B (how sharp the peak is) is a rough per-shower value.
Southern and daytime showers are left out. Eclipses are not computed yet.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

from . import sky


@dataclass(frozen=True)
class Shower:
    name: str
    start: tuple[int, int]          # (month, day) activity begins
    end: tuple[int, int]
    peak_lon: float                 # solar longitude of the peak (deg, J2000)
    ra_h: float                     # radiant at the peak
    dec: float
    speed_kms: float
    zhr: float
    b: float                        # how fast activity falls off: 10^(-b per degree of solar longitude)
    parent: str


SHOWERS = [
    Shower("Quadrantids", (12, 28), (1, 12), 283.15, 15.3, 49, 41, 80, 1.8, "(196256) 2003 EH1"),
    Shower("Lyrids", (4, 14), (4, 30), 32.32, 18.1, 34, 49, 18, 0.9, "C/1861 G1 (Thatcher)"),
    Shower("Eta Aquariids", (4, 19), (5, 28), 45.5, 22.5, -1, 66, 50, 0.08, "1P/Halley"),
    Shower("Southern Delta Aquariids", (7, 12), (8, 23), 128.0, 22.7, -16, 41, 25, 0.07, "P/2008 Y12 (SOHO)"),
    Shower("Alpha Capricornids", (7, 3), (8, 15), 128.0, 20.5, -10, 23, 5, 0.1, "169P/NEAT"),
    Shower("Perseids", (7, 17), (8, 24), 140.0, 3.2, 58, 59, 100, 0.2, "109P/Swift-Tuttle"),
    Shower("Aurigids", (8, 28), (9, 5), 158.6, 6.1, 39, 66, 6, 0.2, "C/1911 N1 (Kiess)"),
    Shower("September Epsilon Perseids", (9, 5), (9, 21), 166.7, 3.2, 40, 64, 8, 0.4, ""),
    Shower("October Draconids", (10, 6), (10, 10), 195.4, 17.5, 54, 20, 5, 1.0, "21P/Giacobini-Zinner"),
    Shower("Orionids", (10, 2), (11, 7), 208.0, 6.3, 16, 66, 20, 0.12, "1P/Halley"),
    Shower("Southern Taurids", (9, 20), (11, 20), 223.0, 3.5, 15, 27, 7, 0.03, "2P/Encke"),
    Shower("Northern Taurids", (10, 20), (12, 10), 230.0, 3.9, 22, 29, 5, 0.03, "2004 TG10"),
    Shower("Leonids", (11, 6), (11, 30), 235.27, 10.1, 22, 71, 15, 0.5, "55P/Tempel-Tuttle"),
    Shower("Sigma Hydrids", (12, 3), (12, 20), 257.0, 8.3, 2, 58, 7, 0.2, ""),
    Shower("Geminids", (12, 4), (12, 20), 262.2, 7.5, 33, 35, 150, 0.39, "(3200) Phaethon"),
    Shower("Ursids", (12, 17), (12, 26), 270.7, 14.5, 76, 33, 10, 0.6, "8P/Tuttle"),
]


def _active(s: Shower, day: dt.date) -> bool:
    md = (day.month, day.day)
    if s.start <= s.end:
        return s.start <= md <= s.end
    return md >= s.start or md <= s.end                    # across New Year


def peak_time(s: Shower, near: dt.datetime) -> dt.datetime:
    """When the Sun reaches the shower's peak longitude, nearest to `near`."""
    t = near
    for _ in range(4):
        d = (s.peak_lon - sky.sun_longitude(t) + 180) % 360 - 180
        t += dt.timedelta(days=d / 0.98563)
    return t


def showers(day: dt.date, samples: list[dict], lat: float, lon: float, min_zhr: float = 0.0) -> list[dict]:
    """Showers active on the night of `day`, with their best hour. samples: the night's dark
    samples ({"t", "moon_alt"}), and the Moon's illuminated fraction is taken at each."""
    out = []
    if not samples:
        return out
    mid = samples[len(samples) // 2]["t"]
    for s in SHOWERS:
        if not _active(s, day) or s.zhr < min_zhr:
            continue
        best, best_t, best_alt = 0.0, None, -90.0
        for x in samples:
            dl = abs((sky.sun_longitude(x["t"]) - s.peak_lon + 180) % 360 - 180)
            alt, _ = sky.alt_az(s.ra_h * 15, s.dec, lat, lon, x["t"])
            if alt <= 0:
                continue
            moon = 1 - 0.9 * x.get("moon_illum", 0) if x.get("moon_alt", -1) > 0 else 1.0
            rate = s.zhr * 10 ** (-s.b * dl) * math.sin(math.radians(alt)) * moon
            if rate > best:
                best, best_t, best_alt = rate, x["t"], alt
        pk = peak_time(s, mid)
        days = (pk - mid).total_seconds() / 86400
        out.append({"name": s.name, "zhr": s.zhr, "rate": best, "best": best_t, "radiant_alt": best_alt,
                    "peak": pk, "days_from_peak": days, "speed_kms": s.speed_kms, "parent": s.parent,
                    "radiant_ra": s.ra_h * 15, "radiant_dec": s.dec, "peak_night": abs(days) <= 1.0})
    return sorted(out, key=lambda d: -d["rate"])


def conjunctions(bodies: list[dict], max_sep_deg: float) -> list[dict]:
    """Close pairs among bodies [{"name", "ra", "dec", "mag", "kind"}] (one moment)."""
    out = []
    for a in range(len(bodies)):
        for b in range(a + 1, len(bodies)):
            A, B = bodies[a], bodies[b]
            d = sky.separation(A["ra"], A["dec"], B["ra"], B["dec"])
            if d <= max_sep_deg:
                out.append({"a": A["name"], "b": B["name"], "sep_deg": d,
                            "kinds": (A["kind"], B["kind"])})
    return sorted(out, key=lambda d: d["sep_deg"])


def moon_phase_name(elong_deg: float, waxing: bool) -> str:
    e = elong_deg
    if e < 10:
        return "new Moon"
    if e > 170:
        return "full Moon"
    if 80 <= e <= 100:
        return "first quarter" if waxing else "last quarter"
    if e < 80:
        return "waxing crescent" if waxing else "waning crescent"
    return "waxing gibbous" if waxing else "waning gibbous"


def next_phases(t: dt.datetime) -> dict:
    """Dates of the next new and full Moon after t (to an hour or so)."""
    eps = math.radians(23.4393)

    def lam(ra, dec):
        a, d = math.radians(ra), math.radians(dec)
        return math.degrees(math.atan2(math.sin(a) * math.cos(eps) + math.tan(d) * math.sin(eps), math.cos(a)))

    def elong(x):
        # the Moon's ecliptic longitude minus the Sun's, 0..360
        mr, md, _ = sky.moon_radec(x)
        return (lam(mr, md) - sky.sun_longitude(x)) % 360
    out = {}
    for name, target in (("new", 0.0), ("full", 180.0)):
        x = t + dt.timedelta(days=((target - elong(t)) % 360) / 12.19)     # forward to the phase
        for _ in range(20):
            d = (target - elong(x) + 180) % 360 - 180
            x += dt.timedelta(days=d / 12.19)
            if abs(d) < 0.001:
                break
        if x < t:
            x += dt.timedelta(days=29.53)
        out[name] = x
    return out
