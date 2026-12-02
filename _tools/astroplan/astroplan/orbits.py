"""Positions worked out here, without the internet: the planets (JPL's approximate Keplerian
elements, 1800-2050, good to about an arcminute for the inner planets and a few for the outer
ones), and comets and asteroids from their osculating orbital elements (two-body orbits;
good for planning, typically to a few arcminutes over months from the elements' epoch).

All positions are astrometric J2000 RA/Dec as seen from the Earth's centre, with one light-time
correction. They are used where speed or being offline matters: the "what's up" sky list
(thousands of objects at once), and a plan's fallback when JPL Horizons can't be reached.

Vectors are heliocentric ecliptic J2000 in au; times are Julian dates (TT ~ UT here: the
69 s between them is far below this accuracy).
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
from astrocore import planets as _planets

K_GAUSS = 0.01720209895                 # rad/day, au^1.5
OBLIQUITY = math.radians(23.4392911)    # J2000
LIGHT_DAYS_PER_AU = 0.0057755183

# JPL "Keplerian Elements for Approximate Positions of the Major Planets", Table 1 (1800-2050): astrocore's
PLANET_ELEMENTS = _planets.ELEMENTS
# equatorial diameter at 1 au (arcsec) and V magnitude at 1 au from Sun and Earth, phase coefficients
# (Astronomical Almanac style, approximate; Saturn without its rings)
PLANET_DISC = {"Mercury": 6.74, "Venus": 16.92, "Mars": 9.36, "Jupiter": 196.94, "Saturn": 165.6,
               "Uranus": 70.48, "Neptune": 68.29}


def planet_mag(name: str, r: float, delta: float, phase_deg: float) -> float:
    a = phase_deg
    d = 5 * math.log10(max(r * delta, 1e-9))
    if name == "Mercury":
        return -0.42 + d + 0.0380 * a - 0.000273 * a ** 2 + 0.000002 * a ** 3
    if name == "Venus":
        return -4.40 + d + 0.0009 * a + 0.000239 * a ** 2 - 0.00000065 * a ** 3
    if name == "Mars":
        return -1.52 + d + 0.016 * a
    if name == "Jupiter":
        return -9.40 + d + 0.005 * a
    if name == "Saturn":
        return -8.88 + d + 0.044 * a
    if name == "Uranus":
        return -7.19 + d
    if name == "Neptune":
        return -6.87 + d
    return float("nan")


def jd(t: dt.datetime) -> float:
    return t.astimezone(dt.timezone.utc).timestamp() / 86400.0 + 2440587.5


def from_jd(j: float) -> dt.datetime:
    return dt.datetime.fromtimestamp((j - 2440587.5) * 86400.0, tz=dt.timezone.utc)


# --------------------------------------------------------------------------- Kepler

def kepler_E(M, e, iters: int = 60):
    """Eccentric anomaly (rad) for mean anomaly M (rad) and eccentricity e < 1 (arrays welcome)."""
    M = np.remainder(np.asarray(M, float) + np.pi, 2 * np.pi) - np.pi
    e = np.asarray(e, float)
    E = np.where(e < 0.8, M, np.pi * np.sign(M) + (M == 0))
    for _ in range(iters):
        f = E - e * np.sin(E) - M
        dE = f / (1 - e * np.cos(E))
        E = E - dE
        if np.all(np.abs(dE) < 1e-12):
            break
    return E


def _rotate(r, nu, i, om, w):
    """Heliocentric ecliptic x, y, z (au) from distance r and true anomaly nu (rad) on an orbit
    with inclination i, node om and argument of perihelion w (rad)."""
    u = w + nu
    cu, su, co, so, ci, si = np.cos(u), np.sin(u), np.cos(om), np.sin(om), np.cos(i), np.sin(i)
    return np.stack([r * (co * cu - so * su * ci), r * (so * cu + co * su * ci), r * su * si], axis=-1)


def planet_helio(name: str, j) -> np.ndarray:
    """Heliocentric ecliptic J2000 position of a planet ("Earth" = Earth-Moon barycentre)."""
    (a0, e0, i0, L0, p0, n0), (da, de, di, dL, dp, dn) = PLANET_ELEMENTS[name]
    T = (np.asarray(j, float) - 2451545.0) / 36525.0
    a, e, inc = a0 + da * T, e0 + de * T, np.radians(i0 + di * T)
    L, peri, node = L0 + dL * T, p0 + dp * T, n0 + dn * T
    w, M = np.radians(peri - node), np.radians(L - peri)
    E = kepler_E(M, e)
    xp, yp = a * (np.cos(E) - e), a * np.sqrt(1 - e * e) * np.sin(E)
    r, nu = np.hypot(xp, yp), np.arctan2(yp, xp)
    return _rotate(r, nu, inc, np.radians(node), w)


def earth_helio(j) -> np.ndarray:
    return planet_helio("Earth", j)


# --------------------------------------------------------------------------- small bodies

def conic_position(q, e, i, om, w, tp, j) -> np.ndarray:
    """Heliocentric ecliptic positions for orbits given by perihelion distance q (au), e, i, om, w (deg)
    and the time of perihelion tp (JD), at JD j. Ellipses, near-parabolas and hyperbolas alike."""
    q, e, tp, j = (np.asarray(x, float) for x in (q, e, tp, j))
    i, om, w = (np.radians(np.asarray(x, float)) for x in (i, om, w))
    q, e, tp, j, i, om, w = np.broadcast_arrays(q, e, tp, j, i, om, w)
    dt_ = j - tp
    r = np.empty(q.shape)
    nu = np.empty(q.shape)
    para = np.abs(e - 1.0) < 1e-6
    ell = (e < 1.0) & ~para
    hyp = (e > 1.0) & ~para
    if np.any(ell):
        a = q[ell] / (1 - e[ell])
        M = K_GAUSS / a ** 1.5 * dt_[ell]
        E = kepler_E(M, e[ell])
        r[ell] = a * (1 - e[ell] * np.cos(E))
        nu[ell] = 2 * np.arctan2(np.sqrt(1 + e[ell]) * np.sin(E / 2), np.sqrt(1 - e[ell]) * np.cos(E / 2))
    if np.any(para):                                     # Barker's equation
        W = 3 * K_GAUSS / np.sqrt(2 * q[para] ** 3) * dt_[para]
        Y = np.cbrt(W / 2 + np.sqrt(W * W / 4 + 1))
        s = Y - 1 / Y
        r[para] = q[para] * (1 + s * s)
        nu[para] = 2 * np.arctan(s)
    if np.any(hyp):
        a = q[hyp] / (1 - e[hyp])                        # negative
        M = K_GAUSS / (-a) ** 1.5 * dt_[hyp]
        eh = e[hyp]
        H = np.arcsinh(M / eh)
        for _ in range(80):
            f = eh * np.sinh(H) - H - M
            dH = f / (eh * np.cosh(H) - 1)
            H = H - dH
            if np.all(np.abs(dH) < 1e-12):
                break
        r[hyp] = a * (1 - eh * np.cosh(H))
        nu[hyp] = 2 * np.arctan(np.sqrt((eh + 1) / (eh - 1)) * np.tanh(H / 2))
    return _rotate(r, nu, i, om, w)


def elements_tp(a, e, ma, epoch):
    """Time of perihelion (JD) from a, e, mean anomaly (deg) at epoch (JD), for elliptic orbits."""
    a, e, ma, epoch = (np.asarray(x, float) for x in (a, e, ma, epoch))
    n = np.degrees(K_GAUSS / np.abs(a) ** 1.5)           # deg/day
    m = np.remainder(ma + 180.0, 360.0) - 180.0           # nearest perihelion
    return epoch - m / n


# --------------------------------------------------------------------------- what an observer sees

def ecl_to_radec(v) -> tuple[np.ndarray, np.ndarray]:
    """RA, Dec (deg) of ecliptic J2000 direction vectors (..., 3)."""
    v = np.asarray(v, float)
    x, y, z = v[..., 0], v[..., 1], v[..., 2]
    ce, se = math.cos(OBLIQUITY), math.sin(OBLIQUITY)
    ye, ze = y * ce - z * se, y * se + z * ce
    ra = np.degrees(np.arctan2(ye, x)) % 360
    dec = np.degrees(np.arctan2(ze, np.hypot(x, ye)))
    return ra, dec


def observe(helio_fn, j) -> dict:
    """Geocentric RA/Dec, distances (au), elongation and phase angle (deg) of a body whose heliocentric
    position at JD t is helio_fn(t), at JD j, with one light-time step."""
    j = np.asarray(j, float)
    earth = earth_helio(j)
    p = helio_fn(j)
    delta = np.linalg.norm(p - earth, axis=-1)
    p = helio_fn(j - delta * LIGHT_DAYS_PER_AU)
    g = p - earth
    delta = np.linalg.norm(g, axis=-1)
    r = np.linalg.norm(p, axis=-1)
    re = np.linalg.norm(earth, axis=-1)
    ra, dec = ecl_to_radec(g)
    elong = np.degrees(np.arccos(np.clip((re ** 2 + delta ** 2 - r ** 2) / (2 * re * delta), -1, 1)))
    phase = np.degrees(np.arccos(np.clip((r ** 2 + delta ** 2 - re ** 2) / (2 * r * delta), -1, 1)))
    return {"ra": ra, "dec": dec, "r": r, "delta": delta, "elong": elong, "phase": phase}


def planet(name: str, j) -> dict:
    o = observe(lambda t: planet_helio(name, t), j)
    o["mag"] = np.vectorize(lambda r, d, a: planet_mag(name, r, d, a))(o["r"], o["delta"], o["phase"])
    o["ang_diam"] = PLANET_DISC.get(name, float("nan")) / o["delta"]
    o["illum"] = 50 * (1 + np.cos(np.radians(o["phase"])))
    return o


def hg_mag(H, G, r, delta, phase_deg):
    """Asteroid V magnitude with the IAU H, G system."""
    H, G = np.asarray(H, float), np.nan_to_num(np.asarray(G, float), nan=0.15)
    t = np.tan(np.radians(np.asarray(phase_deg, float)) / 2)
    p1, p2 = np.exp(-3.33 * t ** 0.63), np.exp(-1.87 * t ** 1.22)
    return H + 5 * np.log10(r * delta) - 2.5 * np.log10((1 - G) * p1 + G * p2)


def comet_mag(M1, K1, r, delta):
    """Comet total magnitude: M1 + 5 log(delta) + K1 log(r) (JPL's convention; K1 = 2.5 n)."""
    K1 = np.nan_to_num(np.asarray(K1, float), nan=10.0)
    return np.asarray(M1, float) + 5 * np.log10(delta) + K1 * np.log10(r)


# --------------------------------------------------------------------------- a plan's ephemeris without Horizons

def rows(position_fn, start_utc: dt.datetime, stop_utc: dt.datetime, step_min: int) -> list[dict]:
    """Horizons-like rows (see astrocore.horizons.parse) from position_fn(jd array) -> observe()-like
    dict with ra, dec, delta, r, elong, phase and optionally mag, ang_diam, illum."""
    from .sky import position_angle, sun_radec
    step = dt.timedelta(minutes=max(int(step_min), 10))
    times = []
    t = start_utc - step
    while t <= stop_utc + 2 * step:
        times.append(t)
        t += step
    js = np.array([jd(x) for x in times])
    o = position_fn(js)
    h = 1 / 24.0                                            # rates from one hour either side
    o1, o2 = position_fn(js - h), position_fn(js + h)
    out = []
    nan = float("nan")
    for k, t in enumerate(times):
        dra = ((o2["ra"][k] - o1["ra"][k] + 180) % 360 - 180) * math.cos(math.radians(o["dec"][k])) * 3600 / 2
        ddec = (o2["dec"][k] - o1["dec"][k]) * 3600 / 2
        sr, sd = sun_radec(t)
        pa_sun = position_angle(float(o["ra"][k]), float(o["dec"][k]), sr, sd)
        out.append({"time": t, "ra": float(o["ra"][k]), "dec": float(o["dec"][k]), "ra_rate": dra, "dec_rate": ddec,
                    "tmag": float(o["mag"][k]) if "mag" in o else nan, "r": float(o["r"][k]),
                    "delta": float(o["delta"][k]), "sot": float(o["elong"][k]), "phase": float(o["phase"][k]),
                    "psang": (pa_sun + 180) % 360, "psamv": nan,
                    "ang_diam": float(o["ang_diam"][k]) if "ang_diam" in o else nan,
                    "illum": float(o["illum"][k]) if "illum" in o else nan})
    return out


def moon_position(js) -> dict:
    """The Moon from the low-precision series in sky.py, in observe()'s form (RA/Dec back to J2000
    like every other target's)."""
    from .sky import moon_radec, precess, sun_radec, separation
    ras, decs, pars, el = [], [], [], []
    for j in np.atleast_1d(js):
        t = from_jd(float(j))
        ra, dec, par = moon_radec(t)
        sr, sd = sun_radec(t)
        el.append(separation(ra, dec, sr, sd))
        ra, dec = precess(ra, dec, t, to_j2000=True)
        ras.append(ra)
        decs.append(dec)
        pars.append(par)
    pars, el = np.array(pars), np.array(el)
    phase = 180.0 - el                                       # good to a fraction of a degree
    return {"ra": np.array(ras), "dec": np.array(decs), "r": np.ones_like(pars),
            "delta": 6378.14 / np.sin(np.radians(pars)) / 1.495978707e8, "elong": el, "phase": phase,
            "mag": -12.73 + 0.026 * np.abs(phase) + 4e-9 * phase ** 4,
            "ang_diam": 2 * 0.2725 * pars * 3600, "illum": 50 * (1 + np.cos(np.radians(phase)))}
