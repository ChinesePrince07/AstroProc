"""The planets' sizes, poles and approximate positions, without the internet (planetproc's gear
check and finish, astroplan's planning).

The positions use JPL's Keplerian elements for 1800-2050 (E. M. Standish, "Approximate Positions of
the Planets", ssd.jpl.nasa.gov/planets/approx_pos.html). Their distances are good to about 0.1 %.
Saturn's ring tilt (the latitude of the Earth above the ring plane) comes from the planet's direction
and its pole (IAU 2015).
"""
from __future__ import annotations

import datetime as dt
import math

AU_KM = 149597870.7
ARCSEC_PER_RAD = 206264.806

# equatorial diameters (km) as Horizons uses them for Ang-diam; Saturn's A ring outer edge 136 775 km
EQ_DIAMETER_KM = {"Mercury": 4879.4, "Venus": 12103.6, "Mars": 6792.4, "Jupiter": 142984.0,
                  "Saturn": 120536.0, "Uranus": 51118.0, "Neptune": 49528.0}
POLAR_RATIO = {"Jupiter": 0.9351, "Saturn": 0.9020, "Mars": 0.9941, "Uranus": 0.9771, "Neptune": 0.9829}
SATURN_RING_RATIO = 136775.0 / 60268.0      # A ring outer diameter / equatorial diameter
SATURN_POLE = (40.589, 83.537)               # RA, Dec of Saturn's north pole (deg)
# RA, Dec (J2000, deg) of each planet's north pole (IAU WGCCRE 2015, the constant terms)
POLES = {"Mercury": (281.0103, 61.4155), "Venus": (272.76, 67.16), "Mars": (317.269, 54.432),
         "Jupiter": (268.057, 64.495), "Saturn": SATURN_POLE, "Uranus": (257.311, -15.175),
         "Neptune": (299.36, 43.46)}
HORIZONS_ID = {"Mercury": "199", "Venus": "299", "Mars": "499", "Jupiter": "599", "Saturn": "699",
               "Uranus": "799", "Neptune": "899"}

# a, e, I, L, long. perihelion, long. node (au, -, deg ...) and their rates per Julian century
ELEMENTS = {
    "Mercury": ((0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593),
                (0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081)),
    "Venus": ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
              (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "Earth": ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0),
              (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "Mars": ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
             (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "Jupiter": ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909),
                (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "Saturn": ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
               (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
    "Uranus": ((19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503),
               (-0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589)),
    "Neptune": ((30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574),
                (0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664)),
}
OBLIQUITY = math.radians(23.43928)


def jd(t: dt.datetime) -> float:
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return 2451545.0 + (t - dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)).total_seconds() / 86400.0


def helio(body: str, T: float) -> tuple[float, float, float]:
    """Heliocentric ecliptic (J2000) position in au, T in Julian centuries from J2000."""
    el, rate = ELEMENTS[body]
    a, e, inc, L, wbar, node = (x + r * T for x, r in zip(el, rate, strict=True))
    w = wbar - node
    M = math.radians((L - wbar + 180.0) % 360.0 - 180.0)
    E = M + e * math.sin(M)
    for _ in range(30):
        dE = (M - (E - e * math.sin(E))) / (1 - e * math.cos(E))
        E += dE
        if abs(dE) < 1e-12:
            break
    xp, yp = a * (math.cos(E) - e), a * math.sqrt(1 - e * e) * math.sin(E)
    w, node, inc = math.radians(w), math.radians(node), math.radians(inc)
    cw, sw, cn, sn, ci, si = math.cos(w), math.sin(w), math.cos(node), math.sin(node), math.cos(inc), math.sin(inc)
    x = (cw * cn - sw * sn * ci) * xp + (-sw * cn - cw * sn * ci) * yp
    y = (cw * sn + sw * cn * ci) * xp + (-sw * sn + cw * cn * ci) * yp
    z = (sw * si) * xp + (cw * si) * yp
    return x, y, z


def geocentric(planet: str, t: dt.datetime) -> tuple[float, float, float]:
    """Geocentric equatorial (J2000) vector to the planet in au (light time ignored)."""
    T = (jd(t) - 2451545.0) / 36525.0
    p, e = helio(planet, T), helio("Earth", T)
    x, y, z = (p[i] - e[i] for i in range(3))
    co, so = math.cos(OBLIQUITY), math.sin(OBLIQUITY)
    return x, y * co - z * so, y * so + z * co


def builtin(planet: str, t: dt.datetime) -> dict | None:
    """{"delta_au", "ang_diam" (equatorial, arcsec), "ra", "dec"} from the built-in elements."""
    if planet not in EQ_DIAMETER_KM:
        return None
    x, y, z = geocentric(planet, t)
    d = math.sqrt(x * x + y * y + z * z)
    return {"delta_au": d, "ang_diam": ARCSEC_PER_RAD * EQ_DIAMETER_KM[planet] / (d * AU_KM),
            "ra": math.degrees(math.atan2(y, x)) % 360, "dec": math.degrees(math.asin(z / d))}


def saturn_ring_tilt(t: dt.datetime) -> float:
    """The Earth's latitude above Saturn's ring plane (deg)."""
    return sub_earth_latitude("Saturn", t)


def sub_earth_latitude(planet: str, t: dt.datetime) -> float:
    """The Earth's planetocentric latitude as seen from the planet (deg): how far its north pole is
    tipped towards us (Saturn: the rings' tilt)."""
    x, y, z = geocentric(planet, t)
    d = math.sqrt(x * x + y * y + z * z)
    ra, de = (math.radians(v) for v in POLES[planet])
    n = (math.cos(de) * math.cos(ra), math.cos(de) * math.sin(ra), math.sin(de))
    return math.degrees(math.asin(-(n[0] * x + n[1] * y + n[2] * z) / d))
