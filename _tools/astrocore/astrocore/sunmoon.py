"""Sun and Moon ephemeris, offline (no external packages); shared by eclipseproc (where it began,
as eclipseproc/ephem.py) and the Sun and Moon tools to come.

Sun: main terms of VSOP87 for the Earth (Meeus, Astronomical Algorithms ch. 25/32; about 1 arcsec).
Moon: Meeus ch. 47 (ELP-2000/82 main terms, about 10 arcsec), with nutation in
longitude, so the Moon's position relative to the Sun is accurate to a few
arcseconds. Positions are made topocentric with vectors: the observer's
position at the local apparent sidereal time is subtracted.

Checked against published local circumstances (eclipseproc/tests/ephem_check.py):
a site on the 2024-04-08 path of totality, second and third contact within a few seconds.

On top of the eclipse geometry (geocentric unless a site is given):
* sun_disc(t): the Sun's axis (P), the centre's heliographic latitude B0 and Carrington longitude
  L0, the Carrington rotation, the apparent radius (Meeus ch. 29).
* moon_disc(t): the Moon's phase (phase angle, illuminated fraction, the bright limb's position
  angle; ch. 48), libration in longitude and latitude (optical and physical), the axis's position
  angle P and the Sun's selenographic colongitude (ch. 53), the apparent radius.
* disc(body, t, horizons=True, ...): either one, from JPL Horizons when it answers (cached), with
  the built-in values and the differences beside it; the built-in values otherwise.
* delta_t(year): TT - UT, from measured values (1900 to now) and Espenak & Meeus's expressions
  outside them.

All angles in degrees, times as timezone-aware datetimes (or UTC), or TT(jde) for a moment given
directly in Terrestrial Time (worked examples).
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

DELTA_T_FIXED: float | None = None   # TT - UT (s) to use instead of delta_t() (checks; eclipseproc used 69.2)
K_PENUMBRAL = 0.2725076     # Moon radius / Earth radius used for first and last contact
K_UMBRAL = 0.2722810        # ...for second and third contact (mean valley radius)
EARTH_A_KM = 6378.137
EARTH_F = 1 / 298.257
AU_KM = 149597870.7
SUN_RADIUS_KM = 696000.0

D2R = math.pi / 180

# (D, M, M', F, sum_l [1e-6 deg], sum_r [1e-3 km])
_LR = [
    (0, 0, 1, 0, 6288774, -20905355), (2, 0, -1, 0, 1274027, -3699111), (2, 0, 0, 0, 658314, -2955968),
    (0, 0, 2, 0, 213618, -569925), (0, 1, 0, 0, -185116, 48888), (0, 0, 0, 2, -114332, -3149),
    (2, 0, -2, 0, 58793, 246158), (2, -1, -1, 0, 57066, -152138), (2, 0, 1, 0, 53322, -170733),
    (2, -1, 0, 0, 45758, -204586), (0, 1, -1, 0, -40923, -129620), (1, 0, 0, 0, -34720, 108743),
    (0, 1, 1, 0, -30383, 104755), (2, 0, 0, -2, 15327, 10321), (0, 0, 1, 2, -12528, 0),
    (0, 0, 1, -2, 10980, 79661), (4, 0, -1, 0, 10675, -34782), (0, 0, 3, 0, 10034, -23210),
    (4, 0, -2, 0, 8548, -21636), (2, 1, -1, 0, -7888, 24208), (2, 1, 0, 0, -6766, 30824),
    (1, 0, -1, 0, -5163, -8379), (1, 1, 0, 0, 4987, -16675), (2, -1, 1, 0, 4036, -12831),
    (2, 0, 2, 0, 3994, -10445), (4, 0, 0, 0, 3861, -11650), (2, 0, -3, 0, 3665, 14403),
    (0, 1, -2, 0, -2689, -7003), (2, 0, -1, 2, -2602, 0), (2, -1, -2, 0, 2390, 10056),
    (1, 0, 1, 0, -2348, 6322), (2, -2, 0, 0, 2236, -9884), (0, 1, 2, 0, -2120, 5751),
    (0, 2, 0, 0, -2069, 0), (2, -2, -1, 0, 2048, -4950), (2, 0, 1, -2, -1773, 4130),
    (2, 0, 0, 2, -1595, 0), (4, -1, -1, 0, 1215, -3958), (0, 0, 2, 2, -1110, 0),
    (3, 0, -1, 0, -892, 3258), (2, 1, 1, 0, -810, 2616), (4, -1, -2, 0, 759, -1897),
    (0, 2, -1, 0, -713, -2117), (2, 2, -1, 0, -700, 2354), (2, 1, -2, 0, 691, 0),
    (2, -1, 0, -2, 596, 0), (4, 0, 1, 0, 549, -1423), (0, 0, 4, 0, 537, -1117),
    (4, -1, 0, 0, 520, -1571), (1, 0, -2, 0, -487, -1739), (2, 1, 0, -2, -399, 0),
    (0, 0, 2, -2, -381, -4421), (1, 1, 1, 0, 351, 0), (3, 0, -2, 0, -340, 0),
    (4, 0, -3, 0, 330, 0), (2, -1, 2, 0, 327, 0), (0, 2, 1, 0, -323, 1165),
    (1, 1, -1, 0, 299, 0), (2, 0, 3, 0, 294, 0), (2, 0, -1, -2, 0, 8752),
]
# (D, M, M', F, sum_b [1e-6 deg])
_B = [
    (0, 0, 0, 1, 5128122), (0, 0, 1, 1, 280602), (0, 0, 1, -1, 277693), (2, 0, 0, -1, 173237),
    (2, 0, -1, 1, 55413), (2, 0, -1, -1, 46271), (2, 0, 0, 1, 32573), (0, 0, 2, 1, 17198),
    (2, 0, 1, -1, 9266), (0, 0, 2, -1, 8822), (2, -1, 0, -1, 8216), (2, 0, -2, -1, 4324),
    (2, 0, 1, 1, 4200), (2, 1, 0, -1, -3359), (2, -1, -1, 1, 2463), (2, -1, 0, 1, 2211),
    (2, -1, -1, -1, 2065), (0, 1, -1, -1, -1870), (4, 0, -1, -1, 1828), (0, 1, 0, 1, -1794),
    (0, 0, 0, 3, -1749), (0, 1, -1, 1, -1565), (1, 0, 0, 1, -1491), (0, 1, 1, 1, -1475),
    (0, 1, 1, -1, -1410), (0, 1, 0, -1, -1344), (1, 0, 0, -1, -1335), (0, 0, 3, 1, 1107),
    (4, 0, 0, -1, 1021), (4, 0, -1, 1, 833), (0, 0, 1, -3, 777), (4, 0, -2, 1, 671),
    (2, 0, 0, -3, 607), (2, 0, 2, -1, 596), (2, -1, 1, -1, 491), (2, 0, -2, 1, -451),
    (0, 0, 3, -1, 439), (2, 0, 2, 1, 422), (2, 0, -3, -1, 421), (2, 1, -1, 1, -366),
    (2, 1, 0, 1, -351), (4, 0, 0, 1, 331), (2, -1, 1, 1, 315), (2, -2, 0, -1, 302),
    (0, 0, 1, 3, -283), (2, 1, 1, -1, -229), (1, 1, 0, -1, 223), (1, 1, 0, 1, 223),
    (0, 1, -2, -1, -220), (2, 1, -1, -1, -220), (1, 0, 1, 1, -185), (2, -1, -2, -1, 181),
    (0, 1, 2, 1, -177), (4, 0, -2, -1, 176), (4, -1, -1, -1, 166), (1, 0, 1, -1, -164),
    (4, 0, 1, -1, 132), (1, 0, -1, -1, -119), (4, -1, 0, -1, 115), (2, -2, 0, 1, 107),
]


def _utc(t) -> dt.datetime:
    if isinstance(t, (int, float)):
        return dt.datetime.fromtimestamp(t, dt.timezone.utc)
    if t.tzinfo is None:
        raise ValueError("naive datetime: give a timezone (or UTC)")
    return t.astimezone(dt.timezone.utc)


def julian_day(t) -> float:
    u = _utc(t)
    return 2440587.5 + u.timestamp() / 86400.0


class TT(float):
    """A moment given directly as a Julian Ephemeris Day in Terrestrial Time (as Meeus's worked
    examples are). The functions that take `t` take this as well as a UTC datetime."""


# TT - UT (s) at the start of each year: Meeus, Astronomical Algorithms (table 10.A) and IERS
# (from 2000; 2025 and 2026 approximate). Between entries linear; ΔT changes by under 0.1 s a year
# since 2018.
_DT_TABLE = (
    (1900, -2.72), (1905, 3.86), (1910, 10.46), (1915, 17.20), (1920, 21.16), (1925, 23.62),
    (1930, 24.02), (1935, 23.93), (1940, 24.33), (1945, 26.77), (1950, 29.15), (1955, 31.07),
    (1960, 33.15), (1965, 35.73), (1970, 40.18), (1975, 45.48), (1980, 50.54), (1985, 54.34),
    (1990, 56.86), (1995, 60.78), (2000, 63.83), (2005, 64.69), (2010, 66.07), (2015, 67.64),
    (2016, 68.10), (2017, 68.59), (2018, 68.97), (2019, 69.22), (2020, 69.36), (2021, 69.36),
    (2022, 69.29), (2023, 69.20), (2024, 69.17), (2025, 69.14), (2026, 69.10),
)


def _poly(t: float, *c: float) -> float:
    return sum(k * t ** i for i, k in enumerate(c))


def delta_t(year: float) -> float:
    """TT - UT (seconds) for a decimal year. 1900 to 2026: the measured values above. Before 1900:
    Espenak & Meeus, Five Millennium Canon of Solar Eclipses (2006). After 2026: their expression
    for 2015-3000, joined to the last measured value (the gap fades out over a century); ΔT
    beyond the measurements is uncertain (about a second by 2030, minutes by 2200)."""
    if DELTA_T_FIXED is not None:
        return float(DELTA_T_FIXED)
    y = float(year)
    t0, d0 = _DT_TABLE[0]
    t1, d1 = _DT_TABLE[-1]
    if t0 <= y <= t1:
        for (ya, da), (yb, db) in zip(_DT_TABLE, _DT_TABLE[1:], strict=False):
            if y <= yb:
                return da + (db - da) * (y - ya) / (yb - ya)
    if y > t1:
        def em(yy):
            return _poly(yy - 2015, 67.62, 0.3645, 0.0039755)
        return em(y) + (d1 - em(t1)) * max(0.0, 1 - (y - t1) / 100)
    if y >= 1860:
        return _poly(y - 1860, 7.62, 0.5737, -0.251754, 0.01680668, -0.0004473624, 1 / 233174)
    if y >= 1800:
        return _poly(y - 1800, 13.72, -0.332447, 0.0068612, 0.0041116, -0.00037436, 0.0000121272,
                     -0.0000001699, 0.000000000875)
    if y >= 1700:
        return _poly(y - 1700, 8.83, 0.1603, -0.0059285, 0.00013336, -1 / 1174000)
    if y >= 1600:
        return _poly(y - 1600, 120, -0.9808, -0.01532, 1 / 7129)
    if y >= 500:
        return _poly((y - 1000) / 100, 1574.2, -556.01, 71.23472, 0.319781, -0.8503463, -0.005050998,
                     0.0083572073)
    if y >= -500:
        return _poly(y / 100, 10583.6, -1014.41, 33.78311, -5.952053, -0.1798452, 0.022174192,
                     0.0090316521)
    return -20 + 32 * ((y - 1820) / 100) ** 2


def _year(jd: float) -> float:
    return 2000.0 + (jd - 2451544.5) / 365.25


def _jd_T(t) -> tuple[float, float]:
    """(Julian Day in UT, Julian centuries of TT since J2000) for a UTC time or a TT(jde)."""
    if isinstance(t, TT):
        jde = float(t)
        jd = jde - delta_t(_year(jde)) / 86400
        return jd, (jde - 2451545.0) / 36525
    jd = julian_day(t)
    return jd, (jd + delta_t(_year(jd)) / 86400 - 2451545.0) / 36525


def _nutation(T: float) -> tuple[float, float]:
    """Nutation in longitude and obliquity (deg), main terms."""
    om = (125.04452 - 1934.136261 * T) * D2R
    ls = (280.4665 + 36000.7698 * T) * D2R
    lm = (218.3165 + 481267.8813 * T) * D2R
    dpsi = (-17.20 * math.sin(om) - 1.32 * math.sin(2 * ls) - 0.23 * math.sin(2 * lm) + 0.21 * math.sin(2 * om)) / 3600
    deps = (9.20 * math.cos(om) + 0.57 * math.cos(2 * ls) + 0.10 * math.cos(2 * lm) - 0.09 * math.cos(2 * om)) / 3600
    return dpsi, deps


def _obliquity(T: float) -> float:
    return 23.0 + 26.0 / 60 + (21.448 - 46.8150 * T - 0.00059 * T * T + 0.001813 * T ** 3) / 3600


# VSOP87 (Earth, heliocentric), main terms: (A [1e-8], B, C) for A cos(B + C tau)
_VL = [
    [(175347046, 0, 0), (3341656, 4.6692568, 6283.0758500), (34894, 4.62610, 12566.15170),
     (3497, 2.7441, 5753.3849), (3418, 2.8289, 3.5231), (3136, 3.6277, 77713.7715), (2676, 4.4181, 7860.4194),
     (2343, 6.1352, 3930.2097), (1324, 0.7425, 11506.7698), (1273, 2.0371, 529.6910), (1199, 1.1096, 1577.3435),
     (990, 5.233, 5884.927), (902, 2.045, 26.298), (857, 3.508, 398.149), (780, 1.179, 5223.694),
     (753, 2.533, 5507.553), (505, 4.583, 18849.228), (492, 4.205, 775.523), (357, 2.920, 0.067),
     (317, 5.849, 11790.629), (284, 1.899, 796.298), (271, 0.315, 10977.079), (243, 0.345, 5486.778),
     (206, 4.806, 2544.314), (205, 1.869, 5573.143), (202, 2.458, 6069.777), (156, 0.833, 213.299),
     (132, 3.411, 2942.463), (126, 1.083, 20.775), (115, 0.645, 0.980), (103, 0.636, 4694.003),
     (102, 0.976, 15720.839), (102, 4.267, 7.114), (99, 6.21, 2146.17), (98, 0.68, 155.42),
     (86, 5.98, 161000.69), (85, 1.30, 6275.96), (85, 3.67, 71430.70), (80, 1.81, 17260.15)],
    [(628331966747, 0, 0), (206059, 2.678235, 6283.075850), (4303, 2.6351, 12566.1517), (425, 1.590, 3.523),
     (119, 5.796, 26.298), (109, 2.966, 1577.344), (93, 2.59, 18849.23), (72, 1.14, 529.69), (68, 1.87, 398.15),
     (67, 4.41, 5507.55), (59, 2.89, 5223.69), (56, 2.17, 155.42), (45, 0.40, 796.30), (36, 0.47, 775.52),
     (29, 2.65, 7.11), (21, 5.34, 0.98), (19, 1.85, 5486.78), (19, 4.97, 213.30), (17, 2.99, 6275.96),
     (16, 0.03, 2544.31)],
    [(52919, 0, 0), (8720, 1.0721, 6283.0758), (309, 0.867, 12566.152), (27, 0.05, 3.52), (16, 5.19, 26.30),
     (16, 3.68, 155.42), (10, 0.76, 18849.23), (9, 2.06, 77713.77), (7, 0.83, 775.52), (5, 4.66, 1577.34)],
    [(289, 5.844, 6283.076), (35, 0, 0), (17, 5.49, 12566.15), (3, 5.20, 155.42), (1, 4.72, 3.52)],
    [(114, 3.142, 0), (8, 4.13, 6283.08), (1, 3.84, 12566.15)],
]
_VR = [
    [(100013989, 0, 0), (1670700, 3.0984635, 6283.0758500), (13956, 3.05525, 12566.15170),
     (3084, 5.1985, 77713.7715), (1628, 1.1739, 5753.3849), (1576, 2.8469, 7860.4194), (925, 5.453, 11506.770),
     (542, 4.564, 3930.210), (472, 3.661, 5884.927), (346, 0.964, 5507.553), (329, 5.900, 5223.694),
     (307, 0.299, 5573.143), (243, 4.273, 11790.629), (212, 5.847, 1577.344), (186, 5.022, 10977.079),
     (175, 3.012, 18849.228), (110, 5.055, 5486.778), (98, 0.89, 6069.78), (86, 5.69, 15720.84),
     (86, 1.27, 161000.69)],
    [(103019, 1.107490, 6283.075850), (1721, 1.0644, 12566.1517), (702, 3.142, 0), (32, 1.02, 18849.23),
     (31, 2.84, 5507.55), (25, 1.32, 5223.69), (18, 1.42, 1577.34), (10, 5.91, 10977.08)],
    [(4359, 5.7846, 6283.0758), (124, 5.579, 12566.152), (12, 3.14, 0), (9, 3.63, 77713.77)],
    [(145, 4.273, 6283.076), (7, 3.92, 12566.15)],
]
_VB = [[(280, 3.199, 84334.662), (102, 5.422, 5507.553), (80, 3.88, 5223.69), (44, 3.70, 2352.87),
        (32, 4.00, 1577.34)],
       [(9, 3.90, 5507.55), (6, 1.73, 5223.69)]]


def _vsop(series, tau: float) -> float:
    return sum(sum(a * math.cos(b + c * tau) for a, b, c in terms) * tau ** i for i, terms in enumerate(series)) / 1e8


def sun_ecliptic(T: float) -> tuple[float, float, float]:
    """Geometric longitude, latitude (deg, FK5) and distance (km) of the Sun (VSOP87 main terms, ~1")."""
    tau = T / 10
    lon = _vsop(_VL, tau) / D2R + 180.0
    lat = -_vsop(_VB, tau) / D2R
    r_au = _vsop(_VR, tau)
    lam1 = (lon - 1.397 * T - 0.00031 * T * T) * D2R            # to FK5
    lon += -0.09033 / 3600
    lat += 0.03916 / 3600 * (math.cos(lam1) - math.sin(lam1))
    return lon % 360, lat, r_au * AU_KM


def moon_ecliptic(T: float) -> tuple[float, float, float]:
    """Geometric longitude, latitude (deg) and distance (km) of the Moon."""
    lp = 218.3164477 + 481267.88123421 * T - 0.0015786 * T * T + T ** 3 / 538841 - T ** 4 / 65194000
    d = 297.8501921 + 445267.1114034 * T - 0.0018819 * T * T + T ** 3 / 545868 - T ** 4 / 113065000
    m = 357.5291092 + 35999.0502909 * T - 0.0001536 * T * T + T ** 3 / 24490000
    mp = 134.9633964 + 477198.8675055 * T + 0.0087414 * T * T + T ** 3 / 69699 - T ** 4 / 14712000
    f = 93.2720950 + 483202.0175233 * T - 0.0036539 * T * T - T ** 3 / 3526000 + T ** 4 / 863310000
    a1 = (119.75 + 131.849 * T) * D2R
    a2 = (53.09 + 479264.290 * T) * D2R
    a3 = (313.45 + 481266.484 * T) * D2R
    e = 1 - 0.002516 * T - 0.0000074 * T * T
    dr, mr, mpr, fr, lpr = d * D2R, m * D2R, mp * D2R, f * D2R, lp * D2R
    sl = sr = sb = 0.0
    for cd, cm, cmp_, cf, kl, kr in _LR:
        arg = cd * dr + cm * mr + cmp_ * mpr + cf * fr
        ef = e ** abs(cm)
        sl += kl * ef * math.sin(arg)
        sr += kr * ef * math.cos(arg)
    for cd, cm, cmp_, cf, kb in _B:
        arg = cd * dr + cm * mr + cmp_ * mpr + cf * fr
        sb += kb * (e ** abs(cm)) * math.sin(arg)
    sl += 3958 * math.sin(a1) + 1962 * math.sin(lpr - fr) + 318 * math.sin(a2)
    sb += (-2235 * math.sin(lpr) + 382 * math.sin(a3) + 175 * math.sin(a1 - fr) + 175 * math.sin(a1 + fr)
           + 127 * math.sin(lpr - mpr) - 115 * math.sin(lpr + mpr))
    lon = lp + sl / 1e6
    lat = sb / 1e6
    dist = 385000.56 + sr / 1000.0
    return lon % 360, lat, dist


def _ecl_to_eq_vec(lon, lat, dist, eps) -> np.ndarray:
    lo, la, ep = lon * D2R, lat * D2R, eps * D2R
    x = dist * math.cos(la) * math.cos(lo)
    y = dist * math.cos(la) * math.sin(lo)
    z = dist * math.sin(la)
    return np.array([x, y * math.cos(ep) - z * math.sin(ep), y * math.sin(ep) + z * math.cos(ep)])


def _sidereal(jd_ut: float, T: float, dpsi: float, eps: float) -> float:
    d = jd_ut - 2451545.0
    tu = d / 36525
    gmst = 280.46061837 + 360.98564736629 * d + 0.000387933 * tu * tu - tu ** 3 / 38710000
    return (gmst + dpsi * math.cos(eps * D2R)) % 360


def _observer_vec(lat, lon, h_m, lst) -> np.ndarray:
    e2 = EARTH_F * (2 - EARTH_F)
    la = lat * D2R
    n = EARTH_A_KM / math.sqrt(1 - e2 * math.sin(la) ** 2)
    hk = h_m / 1000.0
    th = lst * D2R
    rxy = (n + hk) * math.cos(la)
    return np.array([rxy * math.cos(th), rxy * math.sin(th), (n * (1 - e2) + hk) * math.sin(la)])


def _radec(v: np.ndarray) -> tuple[float, float, float]:
    r = float(np.linalg.norm(v))
    return math.atan2(v[1], v[0]) / D2R % 360, math.asin(v[2] / r) / D2R, r


def positions(t, lat: float, lon: float, height_m: float = 0.0) -> dict:
    """Topocentric apparent Sun and Moon for an observer (lon east positive)."""
    jd, T = _jd_T(t)
    dpsi, deps = _nutation(T)
    eps = _obliquity(T) + deps
    sl, sb, sd = sun_ecliptic(T)
    sl = sl + dpsi - 20.4898 / 3600 / (sd / AU_KM)          # nutation + aberration
    ml, mb, md = moon_ecliptic(T)
    ml = ml + dpsi
    lst = (_sidereal(jd, T, dpsi, eps) + lon) % 360
    obs = _observer_vec(lat, lon, height_m, lst)
    sun = _ecl_to_eq_vec(sl, sb, sd, eps) - obs
    moon = _ecl_to_eq_vec(ml, mb, md, eps) - obs
    ra_s, de_s, r_s = _radec(sun)
    ra_m, de_m, r_m = _radec(moon)
    return {"sun": (ra_s, de_s, r_s), "moon": (ra_m, de_m, r_m), "lst": lst, "lat": lat}


def separation_pa(ra1, de1, ra2, de2) -> tuple[float, float]:
    """Angular separation and position angle (N through E) of point 2 seen from point 1."""
    a1, d1, a2, d2 = ra1 * D2R, de1 * D2R, ra2 * D2R, de2 * D2R
    da = a2 - a1
    sep = math.atan2(math.sqrt((math.cos(d2) * math.sin(da)) ** 2
                               + (math.cos(d1) * math.sin(d2) - math.sin(d1) * math.cos(d2) * math.cos(da)) ** 2),
                     math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(da))
    pa = math.atan2(math.cos(d2) * math.sin(da), math.cos(d1) * math.sin(d2) - math.sin(d1) * math.cos(d2) * math.cos(da))
    return sep / D2R, pa / D2R % 360


def altaz(ra, de, lst, lat) -> tuple[float, float, float]:
    """Altitude, azimuth (from north through east) and parallactic angle q.

    q is the position angle (from celestial north through east) of the
    direction to the zenith, seen at the object.
    """
    h = (lst - ra) * D2R
    d, p = de * D2R, lat * D2R
    alt = math.asin(math.sin(p) * math.sin(d) + math.cos(p) * math.cos(d) * math.cos(h))
    az = math.atan2(-math.cos(d) * math.sin(h), math.sin(d) * math.cos(p) - math.cos(d) * math.sin(p) * math.cos(h))
    q = math.atan2(math.sin(h), math.tan(p) * math.cos(d) - math.sin(d) * math.cos(h))
    a = alt / D2R
    a += 1.02 / math.tan((a + 10.3 / (a + 5.11)) * D2R) / 60 if a > -1 else 0.0     # refraction (Bennett)
    return a, az / D2R % 360, q / D2R


def circumstances(t, lat, lon, height_m=0.0) -> dict:
    """Everything the composite needs at one instant."""
    p = positions(t, lat, lon, height_m)
    ra_s, de_s, r_s = p["sun"]
    ra_m, de_m, r_m = p["moon"]
    sep, pa = separation_pa(ra_s, de_s, ra_m, de_m)
    sd_sun = math.asin(SUN_RADIUS_KM / r_s) / D2R
    sd_moon_p = math.asin(K_PENUMBRAL * EARTH_A_KM / r_m) / D2R
    sd_moon_u = math.asin(K_UMBRAL * EARTH_A_KM / r_m) / D2R
    alt, az, q = altaz(ra_s, de_s, p["lst"], lat)
    return {"sep_deg": sep, "pa_deg": pa, "sd_sun_deg": sd_sun, "sd_moon_deg": sd_moon_p,
            "sd_moon_umbral_deg": sd_moon_u, "sun_alt": alt, "sun_az": az, "parallactic_deg": q}


def contacts(day_start, lat, lon, height_m=0.0, hours: float = 24.0) -> dict:
    """First to fourth contact (UTC datetimes; None if not reached) by bisection.

    C1/C4: the discs touch from outside. C2/C3: from inside, for a total eclipse
    (the Moon covers the Sun) and an annular one (the Moon inside the Sun) alike.
    """
    lc = local_circumstances(day_start, lat, lon, height_m, hours)
    return {k: lc[k] for k in ("C1", "C2", "C3", "C4")}


def obscuration(sep: float, r_sun: float, r_moon: float) -> float:
    """Fraction of the Sun's disc area covered (any units)."""
    if sep >= r_sun + r_moon:
        return 0.0
    if sep <= abs(r_moon - r_sun):
        return 1.0 if r_moon >= r_sun else (r_moon / r_sun) ** 2
    a = r_sun ** 2 * math.acos((sep ** 2 + r_sun ** 2 - r_moon ** 2) / (2 * sep * r_sun))
    b = r_moon ** 2 * math.acos((sep ** 2 + r_moon ** 2 - r_sun ** 2) / (2 * sep * r_moon))
    k = 0.5 * math.sqrt(max((-sep + r_sun + r_moon) * (sep + r_sun - r_moon) * (sep - r_sun + r_moon)
                            * (sep + r_sun + r_moon), 0.0))
    return (a + b - k) / (math.pi * r_sun ** 2)


def local_circumstances(day_start, lat, lon, height_m=0.0, hours: float = 24.0) -> dict:
    """The eclipse as seen from one site, searched from day_start over `hours`.

    Returns contacts C1-C4 (UTC datetimes or None), the time of maximum, its
    magnitude (fraction of the Sun's diameter covered) and obscuration (of its
    area), and the eclipse type here: "total", "annular", "partial" or None
    (no eclipse). The Sun's altitude at each instant is in `sun_alt`.
    """
    t0 = _utc(day_start)
    at = lambda sec: circumstances(t0 + dt.timedelta(seconds=sec), lat, lon, height_m)   # noqa: E731

    def outer(sec):
        c = at(sec)
        return c["sep_deg"] - (c["sd_sun_deg"] + c["sd_moon_deg"])

    def inner(sec):
        c = at(sec)
        return c["sep_deg"] - abs(c["sd_moon_umbral_deg"] - c["sd_sun_deg"])

    def bisect(fn, lo, hi):
        flo = fn(lo) > 0
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if (fn(mid) > 0) == flo:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    out = {"C1": None, "C2": None, "C3": None, "C4": None, "max": None, "type": None,
           "magnitude": 0.0, "obscuration": 0.0, "sun_alt": {}}
    step, span = 60.0, hours * 3600
    prev, s, c1 = outer(0.0), step, None
    while s <= span:
        cur = outer(s)
        if prev > 0 >= cur and c1 is None:
            c1 = bisect(outer, s - step, s)
        elif prev <= 0 < cur and c1 is not None:
            c4 = bisect(outer, s - step, s)
            break
        prev = cur
        s += step
    else:
        return out
    # maximum: least separation between first and last contact (golden section)
    g = (math.sqrt(5) - 1) / 2
    a, b = c1, c4
    x1, x2 = b - g * (b - a), a + g * (b - a)
    f1, f2 = at(x1)["sep_deg"], at(x2)["sep_deg"]
    for _ in range(60):
        if f1 < f2:
            b, x2, f2 = x2, x1, f1
            x1 = b - g * (b - a)
            f1 = at(x1)["sep_deg"]
        else:
            a, x1, f1 = x1, x2, f2
            x2 = a + g * (b - a)
            f2 = at(x2)["sep_deg"]
    tmax = 0.5 * (a + b)
    cm = at(tmax)
    rs, rm = cm["sd_sun_deg"], cm["sd_moon_umbral_deg"]
    out.update(C1=t0 + dt.timedelta(seconds=c1), C4=t0 + dt.timedelta(seconds=c4),
               max=t0 + dt.timedelta(seconds=tmax),
               magnitude=(rs + rm - cm["sep_deg"]) / (2 * rs),
               obscuration=obscuration(cm["sep_deg"], rs, rm), type="partial")
    if inner(tmax) < 0:
        out.update(C2=t0 + dt.timedelta(seconds=bisect(inner, c1, tmax)),
                   C3=t0 + dt.timedelta(seconds=bisect(inner, tmax, c4)),
                   type="total" if rm >= rs else "annular")
    out["sun_alt"] = {k: at((out[k] - t0).total_seconds())["sun_alt"]
                      for k in ("C1", "C2", "max", "C3", "C4") if out[k] is not None}
    return out


# --------------------------------------------------------------------------- lunar eclipses
# Earth's shadow at the Moon's distance (geocentric), Herald/Sinnott rule as used by
# NASA/EclipseWise since 2014: the shadow is wider than a bare Earth would cast
# (atmosphere); calibrated to their published umbral/penumbral radii.
SHADOW_K = 1.0136


def geocentric(t) -> dict:
    """Geocentric apparent Sun and Moon (RA, Dec in degrees, distance in km)."""
    jd, T = _jd_T(t)
    dpsi, deps = _nutation(T)
    eps = _obliquity(T) + deps
    sl, sb, sd = sun_ecliptic(T)
    sl = sl + dpsi - 20.4898 / 3600 / (sd / AU_KM)
    ml, mb, md = moon_ecliptic(T)
    ml = ml + dpsi
    return {"sun": _radec(_ecl_to_eq_vec(sl, sb, sd, eps)), "moon": _radec(_ecl_to_eq_vec(ml, mb, md, eps))}


def shadow(t) -> dict:
    """Earth's shadow and the Moon at one instant (geocentric, degrees).

    sep: Moon centre to shadow axis; pa: position angle of the shadow centre as seen
    from the Moon's centre (from north through east); r_umbra / r_penumbra: shadow
    radii; sd_moon: the Moon's semi-diameter.
    """
    g = geocentric(t)
    ra_s, de_s, r_s = g["sun"]
    ra_m, de_m, r_m = g["moon"]
    ra_a, de_a = (ra_s + 180.0) % 360, -de_s                      # antisolar point
    sep, pa = separation_pa(ra_m, de_m, ra_a, de_a)
    pi_m = math.asin(EARTH_A_KM / r_m) / D2R
    pi_s = math.asin(EARTH_A_KM / r_s) / D2R
    s_s = math.asin(SUN_RADIUS_KM / r_s) / D2R
    return {"sep": sep, "pa": pa, "r_umbra": SHADOW_K * pi_m - s_s + pi_s,
            "r_penumbra": SHADOW_K * pi_m + s_s + pi_s,
            "sd_moon": math.asin(K_PENUMBRAL * EARTH_A_KM / r_m) / D2R}


def lunar_eclipse(day_start, hours: float = 36.0) -> dict:
    """The lunar eclipse (if any) within `hours` of day_start: contacts P1, U1, U2, max,
    U3, U4, P4 (UTC datetimes or None), umbral and penumbral magnitudes, and its type:
    "total", "partial", "penumbral" or None. Contacts are the same for every observer.
    """
    t0 = _utc(day_start)
    at = lambda s: shadow(t0 + dt.timedelta(seconds=s))          # noqa: E731

    def f(kind, s):
        c = at(s)
        return c["sep"] - {"P": c["r_penumbra"] + c["sd_moon"], "U1": c["r_umbra"] + c["sd_moon"],
                           "U2": c["r_umbra"] - c["sd_moon"]}[kind]

    def bisect(fn, lo, hi):
        flo = fn(lo) > 0
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if (fn(mid) > 0) == flo:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    out = {k: None for k in ("P1", "U1", "U2", "max", "U3", "U4", "P4")}
    out.update(type=None, umbral_magnitude=0.0, penumbral_magnitude=0.0)
    step, span = 600.0, hours * 3600
    # least separation from the shadow axis (coarse scan, then golden section)
    ss = np.arange(0.0, span + step, step)
    seps = [at(s)["sep"] for s in ss]
    k = int(np.argmin(seps))
    if k in (0, len(ss) - 1):
        return out
    g = (math.sqrt(5) - 1) / 2
    a, b = ss[k - 1], ss[k + 1]
    x1, x2 = b - g * (b - a), a + g * (b - a)
    f1, f2 = at(x1)["sep"], at(x2)["sep"]
    for _ in range(50):
        if f1 < f2:
            b, x2, f2 = x2, x1, f1
            x1 = b - g * (b - a)
            f1 = at(x1)["sep"]
        else:
            a, x1, f1 = x1, x2, f2
            x2 = a + g * (b - a)
            f2 = at(x2)["sep"]
    tm = 0.5 * (a + b)
    c = at(tm)
    pmag = (c["r_penumbra"] + c["sd_moon"] - c["sep"]) / (2 * c["sd_moon"])
    umag = (c["r_umbra"] + c["sd_moon"] - c["sep"]) / (2 * c["sd_moon"])
    if pmag <= 0:
        return out
    out.update(max=t0 + dt.timedelta(seconds=tm), umbral_magnitude=umag, penumbral_magnitude=pmag,
               type="total" if umag >= 1 else ("partial" if umag > 0 else "penumbral"))
    lo, hi = max(tm - 6 * 3600, 0.0), min(tm + 6 * 3600, span)
    for kind, k1, k2 in (("P", "P1", "P4"), ("U1", "U1", "U4"), ("U2", "U2", "U3")):
        if f(kind, tm) < 0:
            out[k1] = t0 + dt.timedelta(seconds=bisect(lambda s: f(kind, s), lo, tm))  # noqa: B023 (used in this iteration)
            out[k2] = t0 + dt.timedelta(seconds=bisect(lambda s: f(kind, s), tm, hi))  # noqa: B023 (used in this iteration)
    return out


def moon_sky(t, lat, lon, height_m=0.0) -> dict:
    """The Moon as seen from a site: altitude, azimuth, parallactic angle, topocentric
    semi-diameter (degrees)."""
    p = positions(t, lat, lon, height_m)
    ra_m, de_m, r_m = p["moon"]
    alt, az, q = altaz(ra_m, de_m, p["lst"], lat)
    return {"alt": alt, "az": az, "parallactic_deg": q, "sd_moon_deg": math.asin(K_PENUMBRAL * EARTH_A_KM / r_m) / D2R,
            "ra": ra_m, "dec": de_m}


def umbra_fraction(sep: float, r_umbra: float, sd_moon: float) -> float:
    """Fraction of the Moon's disc inside the umbra."""
    if sep >= r_umbra + sd_moon:
        return 0.0
    if sep <= r_umbra - sd_moon:
        return 1.0
    return obscuration(sep, sd_moon, r_umbra)


def apparent_radius_deg(body: str, t, site: dict | None = None) -> tuple[float, str]:
    """The Sun's or the Moon's apparent radius (degrees) at time t (UTC), as seen from the site
    (topocentric) or, without one, from Earth's centre. Returns (radius, how)."""
    if body == "moon":
        if site:
            return moon_sky(t, site["lat"], site["lon"], site.get("h", 0.0))["sd_moon_deg"], "from the site"
        return shadow(t)["sd_moon"], "geocentric (no site set)"
    lat, lon, h = (site["lat"], site["lon"], site.get("h", 0.0)) if site else (0.0, 0.0, 0.0)
    return circumstances(t, lat, lon, h)["sd_sun_deg"], "from the site" if site else "geocentric (no site set)"


def solar_eclipse(day_start, hours: float = 36.0) -> dict:
    """The solar eclipse (seen from anywhere on Earth) in a span of time, if there is one.

    Seen from Earth's centre, the Moon's disc touches the Sun's somewhere on Earth when their
    separation is under the Sun's and the Moon's radii plus the Moon's parallax (less the Sun's):
    about 1.5 degrees. Returns {"type": "solar" or None, "max": time of the smallest
    separation, "sep_min_deg", "limit_deg"}; the local circumstances need a site
    (local_circumstances)."""
    t0 = _utc(day_start)

    def sep_at(t):
        g = geocentric(t)
        (ra_s, de_s, r_s), (ra_m, de_m, r_m) = g["sun"], g["moon"]
        sep, _pa = separation_pa(ra_s, de_s, ra_m, de_m)
        lim = (math.asin(EARTH_A_KM / r_m) - math.asin(EARTH_A_KM / r_s)
               + math.asin(SUN_RADIUS_KM / r_s) + math.asin(K_PENUMBRAL * EARTH_A_KM / r_m)) / D2R
        return sep, lim

    step = dt.timedelta(minutes=20)
    n = int(hours * 3) + 1
    seps = [sep_at(t0 + k * step)[0] for k in range(n)]
    k = min(range(n), key=lambda i: seps[i])
    lo, hi = t0 + max(k - 1, 0) * step, t0 + min(k + 1, n - 1) * step
    for _ in range(40):                                   # golden section on the minimum
        a = lo + (hi - lo) * 0.382
        b = lo + (hi - lo) * 0.618
        if sep_at(a)[0] < sep_at(b)[0]:
            hi = b
        else:
            lo = a
    tm = lo + (hi - lo) / 2
    sep, lim = sep_at(tm)
    return {"type": "solar" if sep < lim else None, "max": tm, "sep_min_deg": sep, "limit_deg": lim}


# ---------------------------------------------------------------------------------------------
# The Sun's and the Moon's discs: orientation, libration, phase (geocentric; Meeus ch. 29, 48, 53)

def _wrap180(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def _apparent(T: float) -> dict:
    """Apparent geocentric Sun and Moon, ecliptic and equatorial, with the nutation."""
    dpsi, deps = _nutation(T)
    eps = _obliquity(T) + deps
    sl, sb, sd = sun_ecliptic(T)
    sun_lam_ab = sl - 20.4898 / 3600 / (sd / AU_KM)             # aberration, no nutation
    ml, mb, md = moon_ecliptic(T)
    ra_s, de_s, _ = _radec(_ecl_to_eq_vec(sun_lam_ab + dpsi, sb, sd, eps))
    ra_m, de_m, _ = _radec(_ecl_to_eq_vec(ml + dpsi, mb, md, eps))
    return {"dpsi": dpsi, "eps": eps, "sun_lam": sun_lam_ab, "sun_lam_app": sun_lam_ab + dpsi, "sun_beta": sb,
            "sun_km": sd, "moon_lam": ml, "moon_lam_app": ml + dpsi, "moon_beta": mb, "moon_km": md,
            "sun_radec": (ra_s, de_s), "moon_radec": (ra_m, de_m)}


CARRINGTON_EPOCH_JDE = 2398140.2270      # rotation 1 began 1853 November 9
CARRINGTON_DAYS = 27.2752316             # synodic Carrington rotation


def carrington_start(rotation: int) -> float:
    """JDE (TT) when Carrington rotation `rotation` begins (Meeus ch. 29)."""
    m = (281.96 + 26.882476 * rotation) * D2R
    return (CARRINGTON_EPOCH_JDE + CARRINGTON_DAYS * rotation
            + 0.1454 * math.sin(m) - 0.0085 * math.sin(2 * m) - 0.0141 * math.cos(2 * m))


def carrington_rotation(jde: float) -> int:
    """The Carrington rotation in progress at JDE (TT)."""
    c = int((jde - CARRINGTON_EPOCH_JDE) // CARRINGTON_DAYS)
    while carrington_start(c + 1) <= jde:
        c += 1
    while carrington_start(c) > jde:
        c -= 1
    return c


def sun_disc(t, site: dict | None = None) -> dict:
    """The Sun's disc at time t (UTC datetime or TT): P_deg, the position angle of the rotation
    axis's north end (from celestial north through east); B0_deg, the heliographic latitude of the
    disc's centre; L0_deg, its Carrington longitude; carrington_rotation, the rotation in
    progress; sd_deg, the apparent radius (from the site when given: {"lat", "lon", "h"});
    ra, dec, distance_km (apparent, geocentric)."""
    jd, T = _jd_T(t)
    jde = 2451545.0 + 36525 * T
    a = _apparent(T)
    lam, lam_n, eps = a["sun_lam"] * D2R, a["sun_lam_app"] * D2R, a["eps"] * D2R
    theta = ((jde - 2398220.0) * 360 / 25.38) % 360
    inc = 7.25 * D2R
    k = (73.6667 + 1.3958333 * (jde - 2396758.0) / 36525) * D2R
    x = math.atan(-math.cos(lam_n) * math.tan(eps))
    y = math.atan(-math.cos(lam - k) * math.tan(inc))
    b0 = math.asin(math.sin(lam - k) * math.sin(inc))
    eta = math.atan2(-math.sin(lam - k) * math.cos(inc), -math.cos(lam - k))
    l0 = (eta / D2R - theta) % 360
    if site:
        sd, how = math.asin(SUN_RADIUS_KM / positions(t, site["lat"], site["lon"], site.get("h", 0.0))["sun"][2]) / D2R, \
            "from the site"
    else:
        sd, how = math.asin(SUN_RADIUS_KM / a["sun_km"]) / D2R, "geocentric (no site set)"
    return {"P_deg": (x + y) / D2R, "B0_deg": b0 / D2R, "L0_deg": l0, "carrington_rotation": carrington_rotation(jde),
            "sd_deg": sd, "sd_how": how, "ra": a["sun_radec"][0], "dec": a["sun_radec"][1],
            "distance_km": a["sun_km"]}


def _moon_args(T: float) -> tuple[float, ...]:
    """D, M, M', F, Omega (radians) and E for the Moon (Meeus ch. 47, 53)."""
    d = 297.8501921 + 445267.1114034 * T - 0.0018819 * T * T + T ** 3 / 545868 - T ** 4 / 113065000
    m = 357.5291092 + 35999.0502909 * T - 0.0001536 * T * T + T ** 3 / 24490000
    mp = 134.9633964 + 477198.8675055 * T + 0.0087414 * T * T + T ** 3 / 69699 - T ** 4 / 14712000
    f = 93.2720950 + 483202.0175233 * T - 0.0036539 * T * T - T ** 3 / 3526000 + T ** 4 / 863310000
    om = 125.0445479 - 1934.1362891 * T + 0.0020754 * T * T + T ** 3 / 467441 - T ** 4 / 60616000
    e = 1 - 0.002516 * T - 0.0000074 * T * T
    return d * D2R, m * D2R, mp * D2R, f * D2R, om * D2R, e


_MOON_I = 1.54242 * D2R            # inclination of the Moon's equator to the ecliptic


def _physical_libration(T: float) -> tuple[float, float, float]:
    """rho, sigma, tau (degrees): the Moon's physical libration (Meeus ch. 53)."""
    d, m, mp, f, om, e = _moon_args(T)
    k1 = (119.75 + 131.849 * T) * D2R
    k2 = (72.56 + 20.186 * T) * D2R
    sin, cos = math.sin, math.cos
    rho = (-0.02752 * cos(mp) - 0.02245 * sin(f) + 0.00684 * cos(mp - 2 * f) - 0.00293 * cos(2 * f)
           - 0.00085 * cos(2 * f - 2 * d) - 0.00054 * cos(mp - 2 * d) - 0.00020 * sin(mp + f)
           - 0.00020 * cos(mp + 2 * f) - 0.00020 * cos(mp - f) + 0.00014 * cos(mp + 2 * f - 2 * d))
    sigma = (-0.02816 * sin(mp) + 0.02244 * cos(f) - 0.00682 * sin(mp - 2 * f) - 0.00279 * sin(2 * f)
             - 0.00083 * sin(2 * f - 2 * d) + 0.00069 * sin(mp - 2 * d) + 0.00040 * cos(mp + f)
             - 0.00025 * sin(2 * mp) - 0.00023 * sin(mp + 2 * f) + 0.00020 * cos(mp - f)
             + 0.00019 * sin(mp - f) + 0.00013 * sin(mp + 2 * f - 2 * d) - 0.00010 * cos(mp - 3 * f))
    tau = (0.02520 * e * sin(m) + 0.00473 * sin(2 * mp - 2 * f) - 0.00467 * sin(mp) + 0.00396 * sin(k1)
           + 0.00276 * sin(2 * mp - 2 * d) + 0.00196 * sin(om) - 0.00183 * cos(mp - f)
           + 0.00115 * sin(mp - 2 * d) - 0.00096 * sin(mp - d) + 0.00046 * sin(2 * f - 2 * d)
           - 0.00039 * sin(mp - f) - 0.00032 * sin(mp - m - d) + 0.00027 * sin(2 * mp - m - 2 * d)
           + 0.00023 * sin(k2) - 0.00014 * sin(2 * d) + 0.00014 * cos(2 * mp - 2 * f)
           - 0.00012 * sin(mp - 2 * f) - 0.00012 * sin(2 * mp) + 0.00011 * sin(2 * mp - 2 * m - 2 * d))
    return rho, sigma, tau


def _selenographic(lam: float, beta: float, T: float, phys: tuple[float, float, float]) -> dict:
    """Selenographic longitude and latitude (deg) of the point under a body seen at geometric
    ecliptic longitude lam, latitude beta (deg) from the Moon's centre: optical and total."""
    _d, _m, _mp, f, om, _e = _moon_args(T)
    rho, sigma, tau = phys
    w = lam * D2R - om
    b = beta * D2R
    a = math.atan2(math.sin(w) * math.cos(b) * math.cos(_MOON_I) - math.sin(b) * math.sin(_MOON_I),
                   math.cos(w) * math.cos(b))
    l_opt = _wrap180((a - f) / D2R)
    b_opt = math.asin(-math.sin(w) * math.cos(b) * math.sin(_MOON_I) - math.sin(b) * math.cos(_MOON_I)) / D2R
    l_phys = -tau + (rho * math.cos(a) + sigma * math.sin(a)) * math.tan(b_opt * D2R)
    b_phys = sigma * math.cos(a) - rho * math.sin(a)
    return {"l_opt": l_opt, "b_opt": b_opt, "l": _wrap180(l_opt + l_phys), "b": b_opt + b_phys, "A": a}


def moon_disc(t, site: dict | None = None) -> dict:
    """The Moon's disc at time t (UTC datetime or TT), geocentric (seen from a site, the
    libration differs by up to about a degree, the colongitude by much less):
    phase_angle_deg, illuminated (fraction), waxing, bright_limb_pa_deg (position angle of the
    bright limb's midpoint, from north through east); libration_lon_deg / libration_lat_deg
    (selenographic longitude and latitude of the disc's centre, optical + physical; positive: more
    of the east (Mare Crisium) / north limb shown) and their optical parts; P_deg, the position
    angle of the rotation axis's north end; colongitude_deg, the Sun's selenographic colongitude
    (about 270 at new Moon, 0 at first quarter, 90 at full, 180 at last quarter: the morning
    terminator's longitude, west positive); subsolar_lat_deg; sd_deg (from the site when given);
    ra, dec, distance_km."""
    jd, T = _jd_T(t)
    a = _apparent(T)
    lam, beta, lam0 = a["moon_lam_app"], a["moon_beta"], a["sun_lam_app"]
    ra, dec = a["moon_radec"]
    ra0, dec0 = a["sun_radec"]
    R, Delta = a["sun_km"], a["moon_km"]
    # phase (ch. 48)
    psi = math.acos(math.cos(beta * D2R) * math.cos((lam - lam0) * D2R))
    i = math.atan2(R * math.sin(psi), Delta - R * math.cos(psi))
    chi = math.atan2(math.cos(dec0 * D2R) * math.sin((ra0 - ra) * D2R),
                     math.sin(dec0 * D2R) * math.cos(dec * D2R)
                     - math.cos(dec0 * D2R) * math.sin(dec * D2R) * math.cos((ra0 - ra) * D2R))
    # libration and the axis (ch. 53)
    phys = _physical_libration(T)
    rho, sigma, _tau = phys
    earth = _selenographic(lam - a["dpsi"], beta, T, phys)
    _d, _m, _mp, _f, om, _e = _moon_args(T)
    v = om + a["dpsi"] * D2R + sigma * D2R / math.sin(_MOON_I)
    x = math.sin(_MOON_I + rho * D2R) * math.sin(v)
    y = (math.sin(_MOON_I + rho * D2R) * math.cos(v) * math.cos(a["eps"] * D2R)
         - math.cos(_MOON_I + rho * D2R) * math.sin(a["eps"] * D2R))
    omega = math.atan2(x, y)
    p_axis = math.asin(math.hypot(x, y) * math.cos(ra * D2R - omega) / math.cos(earth["b"] * D2R)) / D2R
    # the Sun's selenographic position: the Sun seen from the Moon
    lam_h = lam0 + 180 + (Delta / R) / D2R * math.cos(beta * D2R) * math.sin((lam0 - lam) * D2R)
    beta_h = (Delta / R) * beta
    sun = _selenographic(lam_h - a["dpsi"], beta_h, T, phys)
    if site:
        sd, how = moon_sky(t, site["lat"], site["lon"], site.get("h", 0.0))["sd_moon_deg"], "from the site"
    else:
        sd, how = math.asin(K_PENUMBRAL * EARTH_A_KM / Delta) / D2R, "geocentric (no site set)"
    return {"phase_angle_deg": i / D2R, "illuminated": (1 + math.cos(i)) / 2,
            "waxing": (lam - lam0) % 360 < 180, "bright_limb_pa_deg": chi / D2R % 360,
            "libration_lon_deg": earth["l"], "libration_lat_deg": earth["b"],
            "optical_libration_lon_deg": earth["l_opt"], "optical_libration_lat_deg": earth["b_opt"],
            "P_deg": p_axis, "colongitude_deg": (90 - sun["l"]) % 360, "subsolar_lat_deg": sun["b"],
            "sd_deg": sd, "sd_how": how, "ra": ra, "dec": dec, "distance_km": Delta}


# ---------------------------------------------------------------------------------------------
# JPL Horizons as a cross-check

_HORIZONS_ID = {"sun": "10", "moon": "301"}
DISC_QUANTITIES = "1,10,13,14,15,17,24"     # RA/Dec, illumination, size, sub-observer, sub-solar, pole, phase
_COMPARE = {"sun": ("P_deg", "B0_deg", "L0_deg", "sd_deg"),
            "moon": ("P_deg", "libration_lon_deg", "libration_lat_deg", "colongitude_deg", "subsolar_lat_deg",
                     "illuminated", "phase_angle_deg", "sd_deg")}
_ANGLES = {"P_deg", "L0_deg", "libration_lon_deg", "colongitude_deg"}


def _from_horizons(body: str, row: dict) -> dict:
    """The disc values in a Horizons row (geocentric). Longitudes are taken as Horizons gives them
    for the Sun and the Moon: east-positive (IAU), so the sub-observer longitude is the Carrington
    L0 for the Sun and the libration in longitude for the Moon."""
    v = {"sd_deg": row.get("ang_diam", math.nan) / 2 / 3600, "P_deg": row.get("np_ang", math.nan)}
    if body == "sun":
        v.update(B0_deg=row.get("obs_sub_lat", math.nan), L0_deg=row.get("obs_sub_lon", math.nan) % 360)
    else:
        v.update(libration_lon_deg=_wrap180(row.get("obs_sub_lon", math.nan)),
                 libration_lat_deg=row.get("obs_sub_lat", math.nan),
                 colongitude_deg=(90 - row.get("sun_sub_lon", math.nan)) % 360,
                 subsolar_lat_deg=row.get("sun_sub_lat", math.nan),
                 illuminated=row.get("illum", math.nan) / 100, phase_angle_deg=row.get("phase", math.nan))
    return {k: x for k, x in v.items() if not math.isnan(x)}


def disc(body: str, t, site: dict | None = None, horizons: bool = True, cache_dir=None, fetch=None,
         timeout_s: float = 30) -> dict:
    """sun_disc or moon_disc at time t (a UTC datetime), checked against JPL Horizons when it
    answers (geocentric, cached in cache_dir). With Horizons: its values replace the built-in
    ones, "built_in" holds the built-in ones and "differences" Horizons minus built-in.
    "source" says which: "horizons", "cache <file>" or "built-in" (then "horizons_error" says
    why, when it was asked). The apparent radius from a site stays the built-in one.
    `fetch` replaces the web request (tests; see astrocore.horizons.query)."""
    body = body.lower()
    built = (sun_disc if body == "sun" else moon_disc)(t, site)
    out = dict(built, source="built-in")
    if not horizons:
        return out
    from . import horizons as H
    tu = _utc(t)
    q = H.query(_HORIZONS_ID[body], tu, tu, {}, step_min=1, timeout_s=timeout_s, cache_dir=cache_dir,
                quantities=DISC_QUANTITIES, fetch=fetch)
    if not q.get("ok"):
        out["horizons_error"] = q.get("error", "no answer")
        return out
    hv = _from_horizons(body, H.at(q["rows"], tu))
    geo = (sun_disc if body == "sun" else moon_disc)(t) if site else built
    diff = {}
    for k in _COMPARE[body]:
        if k in hv:
            d = hv[k] - geo[k]
            diff[k] = _wrap180(d) if k in _ANGLES else d
    keep_site_sd = {"sd_deg": built["sd_deg"]} if site else {}
    out.update(hv, **keep_site_sd)
    out.update(source=q["source"], built_in={k: built[k] for k in _COMPARE[body]}, differences=diff)
    return out


# ---------------------------------------------------------------------------------------------
# Eclipses at a capture's time (solarproc and lunarproc hand such frames to eclipseproc)

ECLIPSE_PAD_S = 120.0          # seconds either side of first and last contact still counted as the eclipse
GLOBAL_SOLAR_HALF_H = 3.5      # with no site: hours either side of greatest eclipse (anywhere on Earth)
_ECLIPSE_CACHE: dict = {}


def eclipse_at(body: str, t, site: dict | None = None, pad_s: float = ECLIPSE_PAD_S) -> dict | None:
    """The eclipse a capture at time t (UTC) falls in, or None. body "sun": a solar eclipse; with a
    site ({"lat", "lon", "h"}) between its first and last contact there (`pad_s` either side), with no
    site within GLOBAL_SOLAR_HALF_H hours of the greatest eclipse anywhere on Earth (a broad window:
    a site narrows it). body "moon": a lunar eclipse between its penumbral contacts P1 and P4 (the
    same everywhere the Moon is up). Returns {"body", "type", "start", "end", "max", "how",
    "magnitude"} (datetimes in UTC)."""
    tu = _utc(t)
    body = body.lower()
    pad = dt.timedelta(seconds=pad_s)
    key = (body, tu.date().isoformat(), None if not site else (round(site["lat"], 4), round(site["lon"], 4)))
    if key not in _ECLIPSE_CACHE:
        day0 = dt.datetime(tu.year, tu.month, tu.day, tzinfo=dt.timezone.utc)
        if body == "moon":
            e = lunar_eclipse(day0 - dt.timedelta(hours=12), hours=48)
            found = None if not e.get("type") else {
                "body": "moon", "type": e["type"], "start": e["P1"], "end": e["P4"], "max": e["max"],
                "magnitude": e.get("umbral_magnitude"), "how": "penumbral contacts (seen wherever the Moon is up)"}
        elif site:
            lc = local_circumstances(day0 - dt.timedelta(hours=6), site["lat"], site["lon"], site.get("h", 0.0),
                                     hours=36)
            found = None if not lc.get("type") else {
                "body": "sun", "type": lc["type"], "start": lc["C1"], "end": lc["C4"], "max": lc["max"],
                "magnitude": lc.get("magnitude"), "how": "first to last contact at the site"}
        else:
            e = solar_eclipse(day0 - dt.timedelta(hours=12), hours=48)
            half = dt.timedelta(hours=GLOBAL_SOLAR_HALF_H)
            found = None if not e.get("type") else {
                "body": "sun", "type": "solar", "start": e["max"] - half, "end": e["max"] + half, "max": e["max"],
                "magnitude": None, "how": "near greatest eclipse somewhere on Earth (no site set)"}
        _ECLIPSE_CACHE[key] = found
    e = _ECLIPSE_CACHE[key]
    if e is None or e["start"] is None or e["end"] is None:
        return None
    return dict(e) if e["start"] - pad <= tu <= e["end"] + pad else None


NEAR_ECLIPSE_H = 17.0          # eclipse_near: hours either side of greatest eclipse (eclipseproc's window)
_NEAR_CACHE: dict = {}


def eclipse_near(body: str, t, hours: float = NEAR_ECLIPSE_H) -> dict | None:
    """An eclipse of `body` ("sun": solar, "moon": lunar) whose greatest eclipse, seen anywhere on
    Earth, lies within `hours` of t (UTC), or None. For a capture already known to be of an eclipse
    (its folder says so) whose camera clock or place may be off: the window is wide on purpose, as
    eclipseproc's (a camera's zone can be up to 14 h off and an eclipse lasts hours). Returns the
    same keys as eclipse_at, with "start"/"end" the window."""
    tu = _utc(t)
    body = body.lower()
    key = (body, tu.date().isoformat())
    if key not in _NEAR_CACHE:
        start = dt.datetime(tu.year, tu.month, tu.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=20)
        if body == "moon":
            e = lunar_eclipse(start, hours=64)
            _NEAR_CACHE[key] = None if not e.get("type") else (e["type"], e["max"], e.get("umbral_magnitude"))
        else:
            e = solar_eclipse(start, hours=64)
            _NEAR_CACHE[key] = None if not e.get("type") else ("solar", e["max"], None)
    found = _NEAR_CACHE[key]
    if found is None:
        return None
    typ, mx, mag = found
    half = dt.timedelta(hours=hours)
    if abs((tu - mx).total_seconds()) > hours * 3600:
        return None
    return {"body": body, "type": typ, "start": mx - half, "end": mx + half, "max": mx, "magnitude": mag,
            "how": f"within {hours:g} h of greatest eclipse somewhere on Earth"}
