"""Lunar and solar eclipses: when, what kind, and how they look from your site.

1. Candidates come from the Moon's position at each new and full Moon (the low-precision series in
   sky.py): an eclipse is only possible when the Moon is within about 1.6 degrees of the ecliptic
   then. This works offline.
2. Each candidate is then worked out from JPL Horizons' Sun and Moon (minute steps; cached):
   * lunar: the Earth's umbra and penumbra (Danjon's 1.02 enlargement of the shadow), the Moon's
     path through them, the contact times P1 U1 U2 greatest U3 U4 P4, umbral and penumbral
     magnitudes, and the Moon's altitude at your site at each contact;
   * solar: seen from your site (topocentric), the first and last contact, the greatest eclipse
     with its magnitude (fraction of the Sun's diameter covered) and obscuration (of its area),
     totality or annularity if you are inside the path, and the Sun's altitude at each; and seen
     from the Earth's centre, whether the eclipse is partial everywhere or central (total or
     annular) somewhere.
Without the internet the candidates are listed as possible eclipses to check later.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

from . import events as EV
from . import sky

AU_KM = 149597870.7
R_EARTH, R_SUN, R_MOON = 6378.137, 696000.0, 1737.4
LIMIT_DEG = 1.7                      # |Moon's ecliptic latitude| at syzygy beyond which nothing happens
EPS = math.radians(23.4393)


def ecliptic(ra: float, dec: float) -> tuple[float, float]:
    a, d = math.radians(ra), math.radians(dec)
    lam = math.degrees(math.atan2(math.sin(a) * math.cos(EPS) + math.tan(d) * math.sin(EPS), math.cos(a))) % 360
    beta = math.degrees(math.asin(math.sin(d) * math.cos(EPS) - math.cos(d) * math.sin(EPS) * math.sin(a)))
    return lam, beta


def candidates(start: dt.datetime, end: dt.datetime) -> list[dict]:
    """New and full Moons between start and end with the Moon near the ecliptic."""
    out = []
    t = start
    seen = set()
    while t < end:
        ph = EV.next_phases(t)
        for name in ("new", "full"):
            x = ph[name]
            if x > end or x < start or any(abs((x - y).total_seconds()) < 5 * 86400 for y in seen):
                continue
            seen.add(x)
            mr, md, _ = sky.moon_radec(x)
            beta = ecliptic(mr, md)[1]
            if abs(beta) < LIMIT_DEG:
                out.append({"kind": "solar" if name == "new" else "lunar", "syzygy": x, "beta": beta})
        t = min(ph["new"], ph["full"]) + dt.timedelta(days=2)
    return sorted(out, key=lambda c: c["syzygy"])


# --------------------------------------------------------------------------- geometry helpers

def _crossings(ts, f) -> list[tuple[dt.datetime, int]]:
    """Times where f changes sign (linear interpolation); +1 = going in (f falls through 0), -1 = out."""
    out = []
    for k in range(1, len(f)):
        a, b = f[k - 1], f[k]
        if (a > 0) != (b > 0) and math.isfinite(a) and math.isfinite(b):
            u = a / (a - b)
            t = ts[k - 1] + (ts[k] - ts[k - 1]) * u
            out.append((t, 1 if b < 0 else -1))
    return out


def _minimum(ts, f) -> tuple[int, dt.datetime, float]:
    k = min(range(len(f)), key=lambda i: f[i])
    if 0 < k < len(f) - 1:                          # parabola through the three samples
        a, b, c = f[k - 1], f[k], f[k + 1]
        den = a - 2 * b + c
        if den > 0:
            u = 0.5 * (a - c) / den
            step = ts[k + 1] - ts[k]
            return k, ts[k] + step * u, b - 0.25 * (a - c) * u
    return k, ts[k], f[k]


def _deg(x: float) -> float:
    return math.degrees(x)


def _overlap(r1: float, r2: float, d: float) -> float:
    """Area of overlap of two circles (radii r1, r2, centres d apart)."""
    if d >= r1 + r2:
        return 0.0
    if d <= abs(r1 - r2):
        return math.pi * min(r1, r2) ** 2
    a = r1 * r1 * math.acos((d * d + r1 * r1 - r2 * r2) / (2 * d * r1))
    b = r2 * r2 * math.acos((d * d + r2 * r2 - r1 * r1) / (2 * d * r2))
    c = 0.5 * math.sqrt(max(0.0, (-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2)))
    return a + b - c


def _pair(sun_rows, moon_rows):
    n = min(len(sun_rows), len(moon_rows))
    return [(sun_rows[k], moon_rows[k]) for k in range(n)]


# --------------------------------------------------------------------------- lunar

def lunar(sun_rows: list[dict], moon_rows: list[dict], lat: float, lon: float) -> dict | None:
    """A lunar eclipse from geocentric Sun and Moon tables (Horizons rows), or None."""
    pairs = _pair(sun_rows, moon_rows)
    ts = [m["time"] for _, m in pairs]
    d, ru, rp, sm = [], [], [], []
    for s, m in pairs:
        ds, dm = s["delta"] * AU_KM, m["delta"] * AU_KM
        pi_m, pi_s = _deg(math.asin(R_EARTH / dm)), _deg(math.asin(R_EARTH / ds))
        s_s, s_m = _deg(math.asin(R_SUN / ds)), _deg(math.asin(R_MOON / dm))
        d.append(sky.separation(m["ra"], m["dec"], (s["ra"] + 180) % 360, -s["dec"]))
        ru.append(1.02 * (0.998340 * pi_m - s_s + pi_s))
        rp.append(1.02 * (0.998340 * pi_m + s_s + pi_s))
        sm.append(s_m)
    k, tmax, dmin = _minimum(ts, d)
    r_u, r_p, s_m = ru[k], rp[k], sm[k]
    pen = (r_p + s_m - dmin) / (2 * s_m)
    umb = (r_u + s_m - dmin) / (2 * s_m)
    if pen <= 0:
        return None
    typ = "total" if umb >= 1 else "partial" if umb > 0 else "penumbral"
    times = {"greatest": tmax}
    for names, f in ((("P1", "P4"), [d[i] - (rp[i] + sm[i]) for i in range(len(d))]),
                     (("U1", "U4"), [d[i] - (ru[i] + sm[i]) for i in range(len(d))]),
                     (("U2", "U3"), [d[i] - (ru[i] - sm[i]) for i in range(len(d))])):
        cr = _crossings(ts, f)
        ins = [t for t, s in cr if s == 1]
        outs = [t for t, s in cr if s == -1]
        if ins:
            times[names[0]] = ins[0]
        if outs:
            times[names[1]] = outs[-1]
    local = {}
    for name, t in times.items():
        m = _interp(moon_rows, t)
        alt, az = sky.alt_az(m["ra"], m["dec"], lat, lon, t, refract=False)
        alt -= _deg(math.asin(R_EARTH / (m["delta"] * AU_KM))) * math.cos(math.radians(alt))   # parallax
        alt += sky.refraction(alt)
        local[name] = {"moon_alt": alt, "moon_az": az, "sun_alt": sky.sun_alt(t, lat, lon)}
    phases = {"total": ("U2", "U3"), "partial": ("U1", "U4"), "penumbral": ("P1", "P4")}[typ]
    seen = [n for n in ("P1", "U1", "U2", "greatest", "U3", "U4", "P4") if n in local and local[n]["moon_alt"] > 0]
    return {"kind": "lunar", "type": typ, "greatest": tmax, "times": times, "umbral_mag": umb, "penumbral_mag": pen,
            "duration_min": (times[phases[1]] - times[phases[0]]).total_seconds() / 60
            if phases[0] in times and phases[1] in times else None,
            "local": local, "visible_contacts": seen, "visible": bool(seen),
            "path": [(ts[i], m["ra"], m["dec"], (s["ra"] + 180) % 360, -s["dec"], ru[i], rp[i], sm[i])
                     for i, (s, m) in enumerate(pairs) if i % 5 == 0]}


def _interp(rows: list[dict], t: dt.datetime) -> dict:
    from astrocore import horizons
    return horizons.at(rows, t)


# --------------------------------------------------------------------------- solar

def solar_local(sun_rows: list[dict], moon_rows: list[dict], lat: float, lon: float) -> dict | None:
    """The eclipse seen from the site, from topocentric Sun and Moon tables, or None."""
    pairs = _pair(sun_rows, moon_rows)
    ts = [m["time"] for _, m in pairs]
    d, ss, sm = [], [], []
    for s, m in pairs:
        d.append(sky.separation(m["ra"], m["dec"], s["ra"], s["dec"]))
        ss.append(_deg(math.asin(R_SUN / (s["delta"] * AU_KM))))
        sm.append(_deg(math.asin(R_MOON / (m["delta"] * AU_KM))))
    k, tmax, dmin = _minimum(ts, d)
    s_s, s_m = ss[k], sm[k]
    if dmin >= s_s + s_m:
        return None
    mag = (s_s + s_m - dmin) / (2 * s_s)
    obsc = _overlap(s_s, s_m, max(dmin, 0.0)) / (math.pi * s_s ** 2)
    central = dmin < abs(s_m - s_s)
    typ = ("total" if s_m > s_s else "annular") if central else "partial"
    times = {"greatest": tmax}
    for names, f in ((("C1", "C4"), [d[i] - (ss[i] + sm[i]) for i in range(len(d))]),
                     (("C2", "C3"), [d[i] - abs(sm[i] - ss[i]) for i in range(len(d))])):
        cr = _crossings(ts, f)
        ins = [t for t, s_ in cr if s_ == 1]
        outs = [t for t, s_ in cr if s_ == -1]
        if ins:
            times[names[0]] = ins[0]
        if outs:
            times[names[1]] = outs[-1]
    local = {}
    for name, t in times.items():
        s = _interp(sun_rows, t)
        alt, az = sky.alt_az(s["ra"], s["dec"], lat, lon, t)
        local[name] = {"sun_alt": alt, "sun_az": az}
    seen = [n for n in ("C1", "C2", "greatest", "C3", "C4") if n in local and local[n]["sun_alt"] > 0]
    return {"type": typ, "greatest": tmax, "times": times, "magnitude": mag, "obscuration": obsc,
            "duration_min": (times["C3"] - times["C2"]).total_seconds() / 60 if "C2" in times and "C3" in times else None,
            "local": local, "visible_contacts": seen, "visible": bool(seen),
            "path": [(ts[i], m["ra"], m["dec"], s["ra"], s["dec"], ss[i], sm[i])
                     for i, (s, m) in enumerate(pairs) if i % 3 == 0]}


def solar_global(sun_rows: list[dict], moon_rows: list[dict]) -> dict | None:
    """From the Earth's centre: is there an eclipse anywhere, and is it central (total/annular)?"""
    pairs = _pair(sun_rows, moon_rows)
    ts = [m["time"] for _, m in pairs]
    d = [sky.separation(m["ra"], m["dec"], s["ra"], s["dec"]) for s, m in pairs]
    k, tmax, dmin = _minimum(ts, d)
    s, m = pairs[k]
    ds, dm = s["delta"] * AU_KM, m["delta"] * AU_KM
    pi_m, pi_s = _deg(math.asin(R_EARTH / dm)), _deg(math.asin(R_EARTH / ds))
    s_s, s_m = _deg(math.asin(R_SUN / ds)), _deg(math.asin(R_MOON / dm))
    if dmin >= pi_m - pi_s + s_s + s_m:
        return None
    gamma = dmin / (pi_m - pi_s)                  # ~ the shadow axis' distance from the Earth's centre, in Earth radii
    if gamma < 0.997:
        # seen from under the Moon the Moon is ~1 Earth radius closer: compare its size there with the Sun's
        s_m_near = _deg(math.asin(R_MOON / (dm - R_EARTH * math.sqrt(max(0.0, 1 - gamma * gamma)))))
        typ = "total" if s_m_near > s_s and s_m > s_s * 0.995 else ("hybrid" if s_m_near > s_s else "annular")
    else:
        typ = "partial"
    return {"type": typ, "greatest": tmax, "gamma": gamma}


# --------------------------------------------------------------------------- all together

def find(start: dt.datetime, end: dt.datetime, site: dict, timeout_s: float = 30, cache_dir: Path | None = None,
         fetch=None, rep=None) -> list[dict]:
    """Eclipses between start and end, worked out for the site. Each: {"kind", "type", "greatest",
    "times", ..., "visible", "confirmed"}; unconfirmed candidates when Horizons can't be reached."""
    from astrocore import horizons
    lat, lon = float(site["latitude"]), float(site["longitude"])
    out = []
    offline = False
    for c in candidates(start, end):
        t0, t1 = c["syzygy"] - dt.timedelta(hours=6), c["syzygy"] + dt.timedelta(hours=6)
        step = 2 if c["kind"] == "lunar" else 1
        if offline:
            out.append(_unconfirmed(c))
            continue

        def q(cmd, topo):
            return horizons.query(cmd, t0, t1, site if topo else {}, step, timeout_s, cache_dir,  # noqa: B023 (used in this iteration)
                                  quantities="1,20", fetch=fetch)
        sg, mg = q("10", False), q("301", False)
        if not (sg["ok"] and mg["ok"]):
            offline = True
            if rep:
                rep.warning(f"eclipses: {sg.get('error') or mg.get('error')}; possible eclipses are listed unconfirmed")
            out.append(_unconfirmed(c))
            continue
        if c["kind"] == "lunar":
            e = lunar(sg["rows"], mg["rows"], lat, lon)
            if e:
                e["confirmed"] = True
                out.append(e)
            continue
        g = solar_global(sg["rows"], mg["rows"])
        if not g:
            continue
        st, mt = q("10", True), q("301", True)
        loc = solar_local(st["rows"], mt["rows"], lat, lon) if st["ok"] and mt["ok"] else None
        e = {"kind": "solar", "type": g["type"], "greatest": g["greatest"], "gamma": g["gamma"], "confirmed": True,
             "local": loc, "visible": bool(loc and loc["visible"])}
        out.append(e)
    return out


def _unconfirmed(c: dict) -> dict:
    return {"kind": c["kind"], "type": "possible", "greatest": c["syzygy"], "confirmed": False, "visible": None,
            "beta": c["beta"]}


def describe(e: dict, tzi) -> str:
    """One or two lines for sky.txt / eclipses.txt."""
    hm = sky.hm
    day = e["greatest"].astimezone(tzi).strftime("%Y-%m-%d")
    if not e["confirmed"]:
        return f"{day}: possible {e['kind']} eclipse (the Moon {abs(e['beta']):.1f} deg from the ecliptic; needs " \
               "internet to work out)"
    if e["kind"] == "lunar":
        t, loc = e["times"], e["local"]
        what = {"total": "total", "partial": "partial", "penumbral": "penumbral"}[e["type"]]
        span = {"total": ("U2", "U3"), "partial": ("U1", "U4"), "penumbral": ("P1", "P4")}[e["type"]]
        s = (f"{day}: {what} lunar eclipse (umbral magnitude {e['umbral_mag']:.2f}); "
             f"{'totality' if e['type'] == 'total' else 'eclipse'} {hm(t.get(span[0]), tzi)}-{hm(t.get(span[1]), tzi)}, "
             f"greatest {hm(e['greatest'], tzi)}")
        g = loc["greatest"]
        if e["visible"]:
            s += (f"; Moon {g['moon_alt']:.0f} deg up towards {sky.compass(g['moon_az'])} at greatest"
                  if g["moon_alt"] > 0 else "; the Moon is below your horizon at greatest")
            hidden = [n for n in ("P1", "U1", "U2", "U3", "U4", "P4") if n in loc and n not in e["visible_contacts"]]
            if hidden:
                s += f" (below the horizon at {', '.join(hidden)})"
        else:
            s += "; not visible from your site (the Moon is down)"
        return s
    loc = e["local"]
    where = {"total": "total somewhere on Earth", "annular": "annular somewhere on Earth",
             "hybrid": "hybrid (total/annular) somewhere on Earth", "partial": "partial only"}[e["type"]]
    s = f"{e['greatest'].astimezone(tzi).strftime('%Y-%m-%d')}: solar eclipse, {where}; "
    if not loc:
        return s + "not seen from your site"
    if not loc["visible"]:
        return s + "from your site the Sun is below the horizon during it"
    t = loc["times"]
    s += (f"from your site {loc['type']}, magnitude {loc['magnitude']:.2f} ({loc['obscuration'] * 100:.0f}% of the Sun "
          f"covered) at {hm(loc['greatest'], tzi)}, Sun {loc['local']['greatest']['sun_alt']:.0f} deg up; "
          f"{hm(t.get('C1'), tzi)}-{hm(t.get('C4'), tzi)}")
    if loc.get("duration_min"):
        s += f"; {'totality' if loc['type'] == 'total' else 'annularity'} {loc['duration_min']:.1f} min"
    s += ". Never look at the Sun without a proper solar filter."
    return s


def chart(path: Path, e: dict, tzi) -> str | None:
    """A sketch of the eclipse: the Moon's path through the Earth's shadow (lunar) or across the Sun
    as seen from the site (solar), north up and east left, with the contact times."""
    if not e.get("confirmed"):
        return None
    from PIL import Image, ImageDraw
    from .charts import _font
    W, H = 900, 700
    img = Image.new("RGB", (W, H), (8, 10, 18))
    d = ImageDraw.Draw(img)
    f, fs = _font(16), _font(13)
    if e["kind"] == "lunar":
        path_ = e["path"]
        _, _, _, ra0, dec0, ru, rp, sm = path_[len(path_) // 2]
        scale = (min(W, H) / 2 - 40) / (rp + 2.5 * sm)

        def P(ra, dec):
            x = ((ra - ra0 + 180) % 360 - 180) * math.cos(math.radians(dec0))
            return W / 2 - x * scale, H / 2 - (dec - dec0) * scale
        cx, cy = W / 2, H / 2
        d.ellipse([cx - rp * scale, cy - rp * scale, cx + rp * scale, cy + rp * scale], fill=(40, 40, 55))
        d.ellipse([cx - ru * scale, cy - ru * scale, cx + ru * scale, cy + ru * scale], fill=(90, 30, 25))
        pts = [P(p[1], p[2]) for p in path_]
        d.line(pts, fill=(160, 160, 170), width=1)
        k = 0
        for name in ("P1", "U1", "U2", "greatest", "U3", "U4", "P4"):
            t = e["times"].get(name)
            if t is None:
                continue
            p = min(path_, key=lambda r: abs((r[0] - t).total_seconds()))
            x, y = P(p[1], p[2])
            r = sm * scale
            seen = name in e["visible_contacts"]
            d.ellipse([x - r, y - r, x + r, y + r], outline=(230, 230, 230) if seen else (110, 110, 110), width=2)
            ly = y + r + 4 if k % 2 == 0 else y - r - 20          # labels below and above in turn
            d.text((x - 24, ly), f"{name} {sky.hm(t, tzi)}", fill=(230, 230, 230) if seen else (120, 120, 120), font=fs)
            k += 1
        title = f"{e['type'].capitalize()} lunar eclipse, {e['greatest'].astimezone(tzi):%Y-%m-%d}"
        note = "dark red: umbra, grey: penumbra; grey Moons: below your horizon"
    else:
        loc = e.get("local")
        if not loc:
            return None
        path_ = loc["path"]
        k = min(range(len(path_)), key=lambda i: abs((path_[i][0] - loc["greatest"]).total_seconds()))
        _, _, _, ra0, dec0, ss, sm = path_[k]
        scale = (min(W, H) / 2 - 40) / (3.2 * ss)

        def P(ra, dec):
            x = ((ra - ra0 + 180) % 360 - 180) * math.cos(math.radians(dec0))
            return W / 2 - x * scale, H / 2 - (dec - dec0) * scale
        cx, cy = W / 2, H / 2
        d.ellipse([cx - ss * scale, cy - ss * scale, cx + ss * scale, cy + ss * scale], fill=(250, 210, 90))
        for name in ("C1", "greatest", "C4"):
            t = loc["times"].get(name)
            if t is None:
                continue
            p = min(path_, key=lambda r: abs((r[0] - t).total_seconds()))
            # the Moon relative to the Sun at that moment, drawn around the Sun's position at greatest
            x0, y0 = P(p[3], p[4])
            x1, y1 = P(p[1], p[2])
            x, y = cx + (x1 - x0), cy + (y1 - y0)
            r = p[6] * scale
            if name == "greatest":
                d.ellipse([x - r, y - r, x + r, y + r], fill=(20, 22, 30), outline=(200, 200, 210))
            else:
                d.ellipse([x - r, y - r, x + r, y + r], outline=(150, 150, 160), width=1)
            d.text((x - 30, y + r + 4), f"{name} {sky.hm(t, tzi)}", fill=(230, 230, 230), font=fs)
        title = (f"Solar eclipse {e['greatest'].astimezone(tzi):%Y-%m-%d} from your site: {loc['type']}, "
                 f"{loc['obscuration'] * 100:.0f}% covered")
        note = "the Moon at first contact, greatest eclipse and last contact; use a solar filter"
    d.text((20, 14), title, fill=(235, 235, 235), font=f)
    d.text((20, H - 26), note + "; north up, east left", fill=(170, 170, 180), font=fs)
    img.save(path)
    return str(path)


def jsonable(e: dict, tzi) -> dict:
    def conv(v):
        if isinstance(v, dt.datetime):
            return v.astimezone(tzi).isoformat()
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items() if k != "path"}
        if isinstance(v, list):
            return [conv(x) for x in v]
        return v
    return {k: conv(v) for k, v in e.items() if k != "path"}
