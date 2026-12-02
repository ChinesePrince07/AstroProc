"""Sky positions for planning: time, altitude and azimuth, the Sun and the Moon, separations and
position angles, and the bright stars.

The Sun and the Moon are low-precision (a few hundredths and a few tenths of a degree, plenty for
planning); targets' positions come from JPL Horizons or the catalogue.

Frames: targets, bright stars and meteor radiants are J2000 (the catalogue, Horizons' astrometric
RA/Dec, the orbit lists); alt_az precesses them to the date first. The low-precision Sun and Moon
are already of the date (of_date=True). Altitudes include atmospheric refraction (standard
pressure and temperature) unless refract=False; the Sun's altitude for twilight and sunset
(sun_alt) is geometric, as those limits (-0.8, -6, -12, -18 deg) are defined.
"""
from __future__ import annotations

import datetime as dt
import math

from astrocore import planets as _planets
from astrocore import site as _site

D2R = math.pi / 180

# --------------------------------------------------------------------------- sky positions


def jd(t: dt.datetime) -> float:
    t = t.astimezone(dt.timezone.utc)
    return t.timestamp() / 86400.0 + 2440587.5


def gmst_deg(j: float) -> float:
    d = j - 2451545.0
    return (280.46061837 + 360.98564736629 * d) % 360


def precession_angles(t: dt.datetime) -> tuple[float, float, float]:
    """IAU 1976 precession angles zeta, z, theta (radians) from J2000 to the date (Meeus 21.3)."""
    T = (jd(t) - 2451545.0) / 36525.0
    zeta = (2306.2181 * T + 0.30188 * T * T + 0.017998 * T ** 3) / 3600.0
    z = (2306.2181 * T + 1.09468 * T * T + 0.018203 * T ** 3) / 3600.0
    theta = (2004.3109 * T - 0.42665 * T * T - 0.041833 * T ** 3) / 3600.0
    return zeta * D2R, z * D2R, theta * D2R


def precess(ra: float, dec: float, t: dt.datetime, to_j2000: bool = False) -> tuple[float, float]:
    """J2000 RA/Dec (deg) to the mean equator and equinox of the date (about 0.36 deg in 2026), or
    back from the date to J2000 (to_j2000)."""
    zeta, z, theta = precession_angles(t)
    if to_j2000:
        zeta, z, theta = -z, -zeta, -theta
    a, d = ra * D2R + zeta, dec * D2R
    A = math.cos(d) * math.sin(a)
    B = math.cos(theta) * math.cos(d) * math.cos(a) - math.sin(theta) * math.sin(d)
    C = math.sin(theta) * math.cos(d) * math.cos(a) + math.cos(theta) * math.sin(d)
    return (math.atan2(A, B) / D2R + z / D2R) % 360, math.asin(max(-1.0, min(1.0, C))) / D2R


def refraction(alt: float) -> float:
    """How much the air lifts an object at this true altitude (deg; Saemundsson's formula for
    10 degC and 1010 hPa: 0.48 deg at the horizon, 5' at 10 deg, 1' at 45 deg). Tapers to nothing
    from 1 to 3 deg below the horizon, where nothing is visible anyway."""
    if alt >= 90:
        return 0.0
    h = max(alt, -1.0)
    r = 1.02 / math.tan((h + 10.3 / (h + 5.11)) * D2R) / 60.0
    if alt < -1.0:
        r *= max(0.0, alt + 3.0) / 2.0
    return r


def alt_az(ra: float, dec: float, lat: float, lon: float, t: dt.datetime, *, of_date: bool = False,
           refract: bool = True) -> tuple[float, float]:
    """Altitude and azimuth (degrees, azimuth from north through east) of RA/Dec at time t.
    RA/Dec are J2000 unless of_date; the altitude is as seen (refraction included) unless not refract."""
    if not of_date:
        ra, dec = precess(ra, dec, t)
    h = (gmst_deg(jd(t)) + lon - ra) * D2R
    la, de = lat * D2R, dec * D2R
    s = math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(h)
    alt = math.asin(max(-1.0, min(1.0, s))) / D2R
    az = math.atan2(-math.cos(de) * math.sin(h), math.sin(de) * math.cos(la) - math.cos(de) * math.cos(h) * math.sin(la))
    if refract:
        alt += refraction(alt)
    return alt, (az / D2R) % 360


def _ecl_to_eq(lam: float, beta: float, eps: float) -> tuple[float, float]:
    lam, beta, eps = lam * D2R, beta * D2R, eps * D2R
    ra = math.atan2(math.sin(lam) * math.cos(eps) - math.tan(beta) * math.sin(eps), math.cos(lam))
    dec = math.asin(math.sin(beta) * math.cos(eps) + math.cos(beta) * math.sin(eps) * math.sin(lam))
    return (ra / D2R) % 360, dec / D2R


def sun_longitude(t: dt.datetime) -> float:
    """The Sun's apparent ecliptic longitude (deg), as meteor shower peaks are given (~0.01 deg)."""
    n = jd(t) - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360
    g = (357.528 + 0.9856003 * n) * D2R
    return (L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360


def sun_radec(t: dt.datetime) -> tuple[float, float]:
    """Low-precision Sun (Astronomical Almanac), ~0.01 deg."""
    n = jd(t) - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360
    g = (357.528 + 0.9856003 * n) * D2R
    lam = L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)
    return _ecl_to_eq(lam, 0.0, 23.439 - 4e-7 * n)


def moon_radec(t: dt.datetime) -> tuple[float, float, float]:
    """Low-precision Moon (Astronomical Almanac): RA, Dec (deg, geocentric, ~0.3 deg) and its
    horizontal parallax (deg)."""
    T = (jd(t) - 2451545.0) / 36525.0

    def s(a, b):
        return math.sin((a + b * T) * D2R)

    def c(a, b):
        return math.cos((a + b * T) * D2R)
    lam = (218.32 + 481267.881 * T + 6.29 * s(135.0, 477198.87) - 1.27 * s(259.3, -413335.36)
           + 0.66 * s(235.7, 890534.22) + 0.21 * s(269.9, 954397.74) - 0.19 * s(357.5, 35999.05)
           - 0.11 * s(186.5, 966404.03))
    beta = 5.13 * s(93.3, 483202.02) + 0.28 * s(228.2, 960400.89) - 0.28 * s(318.3, 6003.15) - 0.17 * s(217.6, -407332.21)
    par = (0.9508 + 0.0518 * c(134.9, 477198.87) + 0.0095 * c(259.2, -413335.36) + 0.0078 * c(235.7, 890534.22)
           + 0.0028 * c(269.9, 954397.74))
    ra, dec = _ecl_to_eq(lam % 360, beta, 23.439 - 0.0130 * T)
    return ra, dec, par


def separation(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    a = math.sin((dec2 - dec1) * D2R / 2) ** 2 + math.cos(dec1 * D2R) * math.cos(dec2 * D2R) * math.sin((ra2 - ra1) * D2R / 2) ** 2
    return 2 * math.asin(min(1.0, math.sqrt(a))) / D2R


def position_angle(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    """Direction from point 1 to point 2, degrees from north through east."""
    dra = (ra2 - ra1) * D2R
    y = math.sin(dra) * math.cos(dec2 * D2R)
    x = math.cos(dec1 * D2R) * math.sin(dec2 * D2R) - math.sin(dec1 * D2R) * math.cos(dec2 * D2R) * math.cos(dra)
    return (math.atan2(y, x) / D2R) % 360


def compass(pa: float) -> str:
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int(((pa % 360) + 22.5) // 45) % 8]


def moon_illumination(t: dt.datetime) -> float:
    sr, sd = sun_radec(t)
    mr, md, _ = moon_radec(t)
    psi = separation(sr, sd, mr, md) * D2R
    return (1 - math.cos(psi)) / 2


# stars brighter than about mag 2.1 (J2000 RA, Dec in degrees; V magnitude)
BRIGHT_STARS = [
    ("Sirius", 101.287, -16.716, -1.46), ("Canopus", 95.988, -52.696, -0.74), ("Rigil Kentaurus", 219.902, -60.834, -0.27),
    ("Arcturus", 213.915, 19.182, -0.05), ("Vega", 279.235, 38.784, 0.03), ("Capella", 79.172, 45.998, 0.08),
    ("Rigel", 78.634, -8.202, 0.13), ("Procyon", 114.825, 5.225, 0.34), ("Achernar", 24.429, -57.237, 0.46),
    ("Betelgeuse", 88.793, 7.407, 0.50), ("Hadar", 210.956, -60.373, 0.61), ("Altair", 297.696, 8.868, 0.77),
    ("Acrux", 186.650, -63.099, 0.77), ("Aldebaran", 68.980, 16.509, 0.85), ("Antares", 247.352, -26.432, 0.96),
    ("Spica", 201.298, -11.161, 0.97), ("Pollux", 116.329, 28.026, 1.14), ("Fomalhaut", 344.413, -29.622, 1.16),
    ("Deneb", 310.358, 45.280, 1.25), ("Mimosa", 191.930, -59.689, 1.25), ("Regulus", 152.093, 11.967, 1.40),
    ("Adhara", 104.656, -28.972, 1.50), ("Castor", 113.650, 31.888, 1.58), ("Shaula", 263.402, -37.104, 1.62),
    ("Gacrux", 187.791, -57.113, 1.63), ("Bellatrix", 81.283, 6.350, 1.64), ("Elnath", 81.573, 28.608, 1.65),
    ("Miaplacidus", 138.300, -69.717, 1.68), ("Alnilam", 84.053, -1.202, 1.69), ("Alnair", 332.058, -46.961, 1.74),
    ("Alnitak", 85.190, -1.943, 1.77), ("Alioth", 193.507, 55.960, 1.77), ("Dubhe", 165.932, 61.751, 1.79),
    ("Mirfak", 51.081, 49.861, 1.79), ("Wezen", 107.098, -26.393, 1.83), ("Kaus Australis", 276.043, -34.385, 1.85),
    ("Avior", 125.628, -59.510, 1.86), ("Alkaid", 206.885, 49.313, 1.86), ("Sargas", 264.330, -42.998, 1.87),
    ("Menkalinan", 89.882, 44.948, 1.90), ("Atria", 252.166, -69.028, 1.91), ("Alhena", 99.428, 16.399, 1.93),
    ("Peacock", 306.412, -56.735, 1.94), ("Polaris", 37.955, 89.264, 1.98), ("Mirzam", 95.675, -17.956, 1.98),
    ("Alphard", 141.897, -8.659, 1.98), ("Hamal", 31.793, 23.462, 2.00), ("Diphda", 10.897, -17.987, 2.02),
    ("Mirach", 17.433, 35.621, 2.05), ("Nunki", 283.816, -26.297, 2.05), ("Menkent", 211.671, -36.370, 2.06),
    ("Alpheratz", 2.097, 29.091, 2.06), ("Saiph", 86.939, -9.670, 2.06), ("Kochab", 222.676, 74.156, 2.08),
    ("Rasalhague", 263.734, 12.560, 2.08), ("Algol", 47.042, 40.956, 2.09), ("Denebola", 177.265, 14.572, 2.11),
]
# Horizons ids of the planets (astrocore's)
PLANETS = _planets.HORIZONS_ID


def moon_radec_j2000(t: dt.datetime) -> tuple[float, float, float]:
    """moon_radec, precessed back to J2000 (to compare with targets' J2000 positions)."""
    ra, dec, par = moon_radec(t)
    return (*precess(ra, dec, t, to_j2000=True), par)


MOON = "301"
SUN = "10"


def sun_alt(t: dt.datetime, lat: float, lon: float) -> float:
    """The Sun's geometric altitude (deg; no refraction), as twilight and sunset limits are defined."""
    return alt_az(*sun_radec(t), lat, lon, t, of_date=True, refract=False)[0]


def moon_alt(t: dt.datetime, lat: float, lon: float) -> tuple[float, float, float]:
    """The Moon's altitude as seen (deg; topocentric, refraction included) and its RA, Dec (of
    the date)."""
    mr, md, mpar = moon_radec(t)
    ma, _ = alt_az(mr, md, lat, lon, t, of_date=True, refract=False)
    ma -= mpar * math.cos(ma * D2R)
    return ma + refraction(ma), mr, md


# --------------------------------------------------------------------------- local time

def tzinfo_for(tz: str):
    fixed = _site.fixed_zone(tz)
    if fixed is not None:
        return fixed
    if (tz or "local").strip().lower() == "local":
        return dt.datetime.now().astimezone().tzinfo
    from zoneinfo import ZoneInfo
    return ZoneInfo(tz.strip())


def hm(t: dt.datetime | None, tzi) -> str:
    return t.astimezone(tzi).strftime("%H:%M") if t else ""
