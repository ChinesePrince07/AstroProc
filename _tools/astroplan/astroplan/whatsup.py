"""What's up: every target worth photographing on a night (or at one moment), from your site,
ranked for your gear.

`astroplan sky` (tonight) or `astroplan sky --start 2026-12-14 --time 23:30` gathers

* the planets and the Moon (worked out here, offline);
* deep-sky objects from astrocore's NGC/IC/Messier catalogue: every Messier object and every
  named one, plus NGC/IC objects at least sky.deepsky_min_size_arcmin across and brighter than
  sky.deepsky_max_mag;
* comets and asteroids from JPL's orbit lists (catalogs.py; refreshed when more than a day old),
  as bright as sky.comet_max_mag / sky.asteroid_max_mag tonight;
* your watch list (plan.targets), always;

then works out for each: the dark hours it is above sky.min_altitude_deg (or, with --time, its
altitude and direction at that moment), the Moon, and which gear setup frames it best. A
target's score is how long and how high it is up (weighted by the Moon), times how well it suits
your best setup, times a brightness factor; 100 is the night's best.

Events of the night are listed too: the Moon (phase, rise and set), meteor showers, and close
pairings of planets, the Moon and bright comets.

Outputs: sky.txt, sky.csv (every target that is up), sky.json, sky_map.png (the whole sky at the
moment, horizon round the edge, the top targets marked) and tonight.png (altitudes of the top
targets through the night).
"""
from __future__ import annotations

import csv
import datetime as dt
import math
from pathlib import Path

import numpy as np

from . import catalogs as C
from . import events as EV
from . import gear as G
from . import orbits as O
from . import sky
from . import targets as T
from .sky import D2R, compass

KINDS = [T.PLANET, T.MOON, T.DEEPSKY, T.COMET, T.ASTEROID]
SKIP_TYPES = {"*", "**", "Dup", "NonEx", "Nova", "Other"}
KIND_DARK = {T.PLANET: -6.0, T.MOON: -6.0}            # others: astronomical darkness (-18)
KIND_COLOURS = {T.PLANET: (255, 200, 90), T.MOON: (220, 220, 220), T.DEEPSKY: (120, 255, 140),
                T.COMET: (120, 190, 255), T.ASTEROID: (230, 140, 255), T.FIXED: (255, 130, 130)}


def precess_arrays(ra, dec, t: dt.datetime) -> tuple[np.ndarray, np.ndarray]:
    """sky.precess for arrays (deg): J2000 to the date."""
    zeta, z, theta = sky.precession_angles(t)
    a, d = np.radians(np.atleast_1d(ra)) + zeta, np.radians(np.atleast_1d(dec))
    A = np.cos(d) * np.sin(a)
    B = math.cos(theta) * np.cos(d) * np.cos(a) - math.sin(theta) * np.sin(d)
    C = math.sin(theta) * np.cos(d) * np.cos(a) + math.cos(theta) * np.sin(d)
    return (np.degrees(np.arctan2(A, B) + z)) % 360, np.degrees(np.arcsin(np.clip(C, -1, 1)))


def refraction_arrays(alt: np.ndarray) -> np.ndarray:
    """sky.refraction for an array of true altitudes (deg)."""
    h = np.maximum(alt, -1.0)
    r = 1.02 / np.tan(np.radians(h + 10.3 / (h + 5.11))) / 60.0
    r = np.where(alt < -1.0, r * np.clip(alt + 3.0, 0, 2) / 2.0, r)
    return np.where(alt >= 90, 0.0, r)


def alt_az_arrays(ra, dec, lat: float, lon: float, ts: list[dt.datetime]) -> tuple[np.ndarray, np.ndarray]:
    """Altitude (as seen, refraction included) and azimuth (deg) of objects (J2000 ra, dec arrays,
    deg) at times ts: arrays (objects, times). Precessed to the middle of ts (the change over one
    night is a fraction of an arcsecond)."""
    if len(ts):
        ra, dec = precess_arrays(ra, dec, ts[len(ts) // 2])
    ra, dec = np.radians(np.atleast_1d(ra))[:, None], np.radians(np.atleast_1d(dec))[:, None]
    g = np.array([sky.gmst_deg(sky.jd(t)) for t in ts])[None, :]
    h = np.radians(g + lon) - ra
    la = math.radians(lat)
    s = math.sin(la) * np.sin(dec) + math.cos(la) * np.cos(dec) * np.cos(h)
    alt = np.degrees(np.arcsin(np.clip(s, -1, 1)))
    az = np.degrees(np.arctan2(-np.cos(dec) * np.sin(h), np.sin(dec) * math.cos(la) - np.cos(dec) * np.cos(h) * math.sin(la))) % 360
    return alt + refraction_arrays(alt), az


def sep_arrays(ra1, dec1, ra2, dec2) -> np.ndarray:
    r1, d1, r2, d2 = map(np.radians, (ra1, dec1, ra2, dec2))
    a = np.sin((d2 - d1) / 2) ** 2 + np.cos(d1) * np.cos(d2) * np.sin((r2 - r1) / 2) ** 2
    return np.degrees(2 * np.arcsin(np.minimum(1.0, np.sqrt(a))))


# --------------------------------------------------------------------------- candidates

def _deep_sky(ss: dict) -> list[dict]:
    from astrocore import skycat
    out = []
    lim, size = float(ss["deepsky_max_mag"]), float(ss["deepsky_min_size_arcmin"])
    for o in skycat.catalogue():
        if o.type in SKIP_TYPES:
            continue
        bright = math.isfinite(o.mag) and o.mag <= lim and math.isfinite(o.maj_arcmin) and o.maj_arcmin >= size
        if not (o.messier or o.common or bright):
            continue
        label = o.designation + (f" {o.common[0]}" if o.common else "")
        t = T.Target(o.designation, T.DEEPSKY, label, T.safe_folder(o.designation), ra=o.ra, dec=o.dec, mag=o.mag,
                     maj_arcmin=o.maj_arcmin, min_arcmin=o.min_arcmin, pa_deg=o.pa_deg, type=o.kind)
        out.append({"target": t, "ra": o.ra, "dec": o.dec, "mag": o.mag, "night": {}, "messier": o.messier})
    return out


def _planets(j: float) -> list[dict]:
    out = []
    for name in sky.PLANETS:
        o = O.planet(name, j)
        t = T.Target(name, T.PLANET, name, name, command=sky.PLANETS[name])
        out.append({"target": t, "ra": float(o["ra"]), "dec": float(o["dec"]), "mag": float(o["mag"]),
                    "elong": float(o["elong"]),
                    "night": {"ang_diam": float(o["ang_diam"]), "magnitude": float(o["mag"]),
                              "delta_au": float(o["delta"]), "illum": float(o["illum"])}})
    return out


def _small_bodies(b: C.Bodies | None, j: float, max_mag: float) -> list[dict]:
    if b is None or not len(b):
        return []
    ok = np.where(C.sanity(b))[0]
    if not len(ok):
        return []
    o = C.observe(b, j, ok)
    keep = np.isfinite(o["mag"]) & (o["mag"] <= max_mag) & (o["elong"] > 15)
    out = []
    from astrocore import horizons
    for k in np.where(keep)[0]:
        idx = int(ok[k])
        des = b.designations[idx]
        if b.kind == "comet":
            t = T.Target(des, T.COMET, des, T.safe_folder(des), command=horizons.comet_command(des))
        else:
            show = _short(b.names[idx])
            t = T.Target(show, T.ASTEROID, show, T.safe_folder(show), command=horizons.small_body_command(des))
        out.append({"target": t, "ra": float(o["ra"][k]), "dec": float(o["dec"][k]), "mag": float(o["mag"][k]),
                    "elong": float(o["elong"][k]), "full_name": b.names[idx], "elements_age_days": float(o["age_days"][k]),
                    "night": {"magnitude": float(o["mag"][k]), "delta_au": float(o["delta"][k]), "r_au": float(o["r"][k])}})
    return out


def _short(full: str) -> str:
    """'1 Ceres (A801 AA)' -> '1 Ceres' (a numbered asteroid's provisional designation dropped)."""
    import re
    return re.sub(r"\s*\([^)]*\)$", "", full) if full[:1].isdigit() and "(" in full else full


def _watch(names: list[str], j: float, bodies: dict, have: dict, rep) -> list[dict]:
    """Watch-list targets not already among the candidates."""
    out = []
    for w in names:
        try:
            t = T.resolve(w)
        except T.UnknownTarget as e:
            rep.warning(f"watch list: {e}")
            continue
        key = (t.kind, t.name)
        if key in have:
            have[key]["watch"] = True
            continue
        if t.kind in (T.DEEPSKY, T.FIXED):
            out.append({"target": t, "ra": t.ra, "dec": t.dec, "mag": t.mag, "night": {}, "watch": True})
        elif t.kind in (T.COMET, T.ASTEROID):
            b = bodies.get(t.kind)
            k = b.find(t.name) if b is not None else None
            if k is None and b is not None:
                k = b.find(t.query)
            if k is None:
                rep.warning(f"watch list: {t.name} isn't in the {t.kind} list (yet?): `astroplan plan --target "
                            f"\"{t.query}\"` asks JPL Horizons for it")
                continue
            dup = have.get((t.kind, b.designations[k] if t.kind == T.COMET else _short(b.names[k])))
            if dup is not None:
                dup["watch"] = True
                continue
            o = C.observe(b, j, np.array([k]))
            out.append({"target": t, "ra": float(o["ra"][0]), "dec": float(o["dec"][0]), "mag": float(o["mag"][0]),
                        "elong": float(o["elong"][0]), "night": {"magnitude": float(o["mag"][0]),
                                                                  "delta_au": float(o["delta"][0])}, "watch": True})
    return out


def _session(weights: np.ndarray, step_min: float, ss: dict) -> float:
    """How good the night is for a target: its best sky.session_hours (height x Moon), so a target up
    all night doesn't beat one that is high for the hours an imaging session takes."""
    k = max(1, int(round(float(ss["session_hours"]) * 60 / step_min)))
    w = np.sort(np.asarray(weights, float))[::-1][:k]
    return float(w.sum() * step_min / 60)


def _interest(c: dict) -> float:
    """Showpieces first: Messier and named objects before anonymous NGC/IC ones; big planets before
    small ones."""
    t = c["target"]
    if t.kind == T.DEEPSKY:
        return 1.0 if c.get("messier") else (0.9 if t.aliases or " " in t.name.split(" ", 2)[-1] and
                                              not t.name.split(" ")[-1].isdigit() else 0.65)
    if t.kind == T.PLANET:
        d = c["night"].get("ang_diam") or 0
        return float(np.clip(d / 30.0, 0.25, 1.0))
    return 1.0


def _bright_factor(c: dict) -> float:
    kind, mag = c["target"].kind, c["mag"]
    if kind in (T.PLANET, T.MOON):
        return 1.0
    if not math.isfinite(mag):
        return 0.6
    if kind == T.DEEPSKY:
        return float(np.clip(1 - 0.12 * (mag - 7), 0.3, 1.0))
    f = float(np.clip(1 - 0.1 * (mag - 7), 0.2, 1.0))
    return f * (0.5 if kind == T.ASTEROID else 1.0)         # asteroids are points of light


# --------------------------------------------------------------------------- the night

_ECLIPSE_MEMO: dict = {}


def upcoming_eclipses(settings: dict, start: dt.datetime, months: float, lib: Path, rep=None, offline: bool = False,
                      hz_fetch=None) -> list[dict]:
    """Eclipses from start for `months`, worked out for the site (memoised for the live planner)."""
    from . import eclipses as E
    site = settings["site"]
    key = (start.date(), months, site.get("latitude"), site.get("longitude"), offline, hz_fetch is None)
    import time
    hit = _ECLIPSE_MEMO.get(key)
    if hit and (hit[1] or time.time() - hit[0] < 600):       # confirmed: keep; unconfirmed: retry after 10 min
        return hit[2]
    end = start + dt.timedelta(days=30.44 * months)
    fetch = (lambda p, t: (None, "Horizons not reachable (offline)")) if offline else hz_fetch
    res = E.find(start, end, site, float(settings["general"]["timeout_s"]),
                 lib / "_calibration" / "astroplan" / "horizons", fetch=fetch, rep=rep)
    if hz_fetch is None:
        _ECLIPSE_MEMO[key] = (time.time(), all(e["confirmed"] for e in res), res)
    return res


def _orbit_lists(cs, fetch, kinds, lib, offline, rep, settings):
    """The comets' and asteroids' orbit lists (cached; refreshed when online)."""
    # ---- orbit lists
    bodies, lists_note = {}, []
    if T.COMET in kinds or T.ASTEROID in kinds or settings["plan"]["targets"]:
        if not offline:
            C.update(lib, cs, rep, force=False, fetch=fetch)
        st = C.status(lib)
        for kind, key in ((T.COMET, "comets"), (T.ASTEROID, "asteroids")):
            b = C.load(lib, kind)
            if b is not None:
                bodies[kind] = b
                lists_note.append(f"{key}: {st[key]['count']} orbits from JPL, {st[key]['age_h']:.0f} h old")
            else:
                lists_note.append(f"{key}: no list yet (`astroplan update` downloads it)")
    return bodies, lists_note


def _altitudes(cands, illum, j, kinds, lat, lon, moon_alt, moon_dec, moon_ra, ss, step, sun, ts, when):
    """Each candidate's altitude through the night (fixed positions for the night; the Moon per step)."""
    # ---- altitudes through the night (fixed positions for the night; the Moon per step)
    ra = np.array([c["ra"] for c in cands]) if cands else np.zeros(0)
    dec = np.array([c["dec"] for c in cands]) if cands else np.zeros(0)
    alt, az = alt_az_arrays(ra, dec, lat, lon, ts) if cands else (np.zeros((0, len(ts))), np.zeros((0, len(ts))))
    msep = sep_arrays(ra[:, None], dec[:, None], moon_ra[None, :], moon_dec[None, :]) if cands else alt
    minalt = float(ss["min_altitude_deg"])
    for k, c in enumerate(cands):
        kind = c["target"].kind
        dark = sun < KIND_DARK.get(kind, -18.0)
        moon_matters = kind not in (T.PLANET, T.MOON)
        mf = np.ones(len(ts))
        if moon_matters and illum >= 0.05:
            up = moon_alt > 0
            mf = np.where(up, np.maximum(0.1, 1 - 0.8 * illum * np.where(msep[k] < 60, 1.0, 0.6)), 1.0)
        obs = dark & (alt[k] >= minalt)
        c["hours"] = float(obs.sum() * step / 60)
        pool = np.where(obs)[0] if obs.any() else (np.where(dark)[0] if dark.any() else np.arange(len(ts)))
        b = int(pool[np.argmax(alt[k][pool])])
        c.update(best=ts[b], max_alt=float(alt[k][b]), best_az=float(az[k][b]), moon_sep=float(msep[k][b]),
                 obs_from=ts[int(np.where(obs)[0][0])] if obs.any() else None,
                 obs_to=ts[int(np.where(obs)[0][-1])] if obs.any() else None, alts=alt[k])
        if when is not None:
            a1, z1 = alt_az_arrays(np.array([c["ra"]]), np.array([c["dec"]]), lat, lon, [when])
            sun_now = sky.sun_alt(when, lat, lon)
            c["now_alt"], c["now_az"] = float(a1[0, 0]), float(z1[0, 0])
            c["up_now"] = c["now_alt"] >= minalt and sun_now < KIND_DARK.get(kind, -18.0)
            m_now = sky.moon_alt(when, lat, lon)
            msep_now = sky.separation(c["ra"], c["dec"], m_now[1], m_now[2])
            mfn = 1.0 if (not moon_matters or m_now[0] <= 0 or illum < 0.05) else \
                max(0.1, 1 - 0.8 * illum * (1.0 if msep_now < 60 else 0.6))
            c["vis"] = math.sin(math.radians(max(c["now_alt"], 0))) * mfn if c["up_now"] else 0.0
        else:
            c["vis"] = _session(np.sin(np.radians(alt[k][obs])) * mf[obs], step, ss)
    # the Moon as a target
    if T.MOON in kinds:
        mo = O.moon_position(np.array([j]))
        t = T.Target("Moon", T.MOON, "Moon", "Moon", command=sky.MOON)
        mdark = sun < KIND_DARK[T.MOON]
        mobs = mdark & (moon_alt >= minalt)
        mc = {"target": t, "ra": float(mo["ra"][0]), "dec": float(mo["dec"][0]), "mag": float(mo["mag"][0]),
              "night": {"ang_diam": float(mo["ang_diam"][0]), "illum": float(mo["illum"][0])},
              "hours": float(mobs.sum() * step / 60), "moon_sep": 0.0, "alts": moon_alt}
        pool = np.where(mobs)[0] if mobs.any() else np.arange(len(ts))
        b = int(pool[np.argmax(moon_alt[pool])])
        mc.update(best=ts[b], max_alt=float(moon_alt[b]), best_az=0.0,
                  obs_from=ts[int(np.where(mobs)[0][0])] if mobs.any() else None,
                  obs_to=ts[int(np.where(mobs)[0][-1])] if mobs.any() else None)
        mc["best_az"] = sky.alt_az(*sky.moon_radec(ts[b])[:2], lat, lon, ts[b], of_date=True)[1]
        if when is not None:
            m_now = sky.moon_alt(when, lat, lon)
            mc["now_alt"] = m_now[0]
            mc["now_az"] = sky.alt_az(m_now[1], m_now[2], lat, lon, when, of_date=True)[1]
            mc["up_now"] = m_now[0] >= minalt and sky.sun_alt(when, lat, lon) < KIND_DARK[T.MOON]
            mc["vis"] = math.sin(math.radians(max(m_now[0], 0))) if mc["up_now"] else 0.0
        else:
            mc["vis"] = _session(np.sin(np.radians(moon_alt[mobs])), step, ss)
        cands.append(mc)
    return minalt


def _night_events(cands, dark_idx, day, hz_fetch, kinds, lat, lib, lon, moon_alt, offline, ref_t, rep, settings,
                  ss, t0, ts, tzi):
    """The night's events: meteor showers, conjunctions, eclipses and the Moon."""
    # ---- events
    samples = [{"t": ts[k], "moon_alt": moon_alt[k], "moon_illum": sky.moon_illumination(ts[k])} for k in dark_idx]
    met = EV.showers(day, samples, lat, lon, float(ss["meteor_min_zhr"]))
    pair_pool = [{"name": c["target"].name, "ra": c["ra"], "dec": c["dec"], "kind": c["target"].kind, "mag": c["mag"]}
                 for c in cands if c["target"].kind in (T.PLANET, T.MOON)
                 or (c["target"].kind == T.COMET and math.isfinite(c["mag"]) and c["mag"] < 9)]
    if T.MOON not in kinds:
        mr, md, _ = sky.moon_radec_j2000(ref_t)           # the other targets are J2000
        pair_pool.append({"name": "Moon", "ra": mr, "dec": md, "kind": T.MOON, "mag": -10})
    by_name = {c["target"].name: c for c in cands}
    conj = [p for p in EV.conjunctions(pair_pool, float(ss["conjunction_deg"]))
            if max(by_name.get(p["a"], {"hours": 1}).get("hours", 1), 0) > 0 and
            max(by_name.get(p["b"], {"hours": 1}).get("hours", 1), 0) > 0]
    moon_info = _moon_info(ts, moon_alt, lat, lon, ref_t, tzi)
    ecl = []
    if float(ss["eclipse_months"]) > 0:
        ecl = upcoming_eclipses(settings, t0, float(ss["eclipse_months"]), lib, rep, offline, hz_fetch)
        for e in ecl:
            e["tonight"] = t0 <= e["greatest"] < t0 + dt.timedelta(days=1)
    return conj, ecl, met, moon_info


def run_sky(settings: dict, day: dt.date, at: dt.time | None, lib: Path, out: Path, rep, offline: bool = False,
            fetch=None, hz_fetch=None) -> dict:
    site, ss, cs = dict(settings["site"]), settings["sky"], settings["catalogs"]
    if site.get("latitude") is None or site.get("longitude") is None:
        return {"status": "no_site", "error": "the sky list needs your site: --site LAT,LON (west negative), "
                                              "or site.latitude / site.longitude in the settings"}
    lat, lon = float(site["latitude"]), float(site["longitude"])
    tzi = sky.tzinfo_for(site.get("timezone", "local"))
    setups = G.setups(settings)
    kinds = [k for k in (ss["kinds"] or KINDS)]
    bad = [k for k in kinds if k not in KINDS]
    if bad:
        return {"status": "bad_kind", "error": f"sky.kinds: unknown {', '.join(bad)} (choose from {', '.join(KINDS)})"}
    step = float(ss["step_min"])
    t0 = dt.datetime(day.year, day.month, day.day, 12, 0, tzinfo=tzi)
    ts = [t0 + dt.timedelta(minutes=step * k) for k in range(int(24 * 60 / step))]
    sun = np.array([sky.sun_alt(t, lat, lon) for t in ts])
    moon = [sky.moon_alt(t, lat, lon) for t in ts]
    moon_alt = np.array([m[0] for m in moon])
    moon_ra, moon_dec = np.array([m[1] for m in moon]), np.array([m[2] for m in moon])
    if len(ts):                                       # to J2000, like the targets (Moon distances)
        mj = [sky.precess(r, d, ts[len(ts) // 2], to_j2000=True) for r, d in zip(moon_ra, moon_dec, strict=True)]
        moon_ra, moon_dec = np.array([m[0] for m in mj]), np.array([m[1] for m in mj])
    dark18 = sun < -18
    if not dark18.any():
        dark18 = sun < -12
    dark_idx = np.where(dark18)[0]
    mid_t = ts[int(dark_idx[len(dark_idx) // 2])] if len(dark_idx) else t0 + dt.timedelta(hours=12)
    when = None
    if at is not None:
        when = dt.datetime.combine(day if at.hour >= 12 else day + dt.timedelta(days=1), at, tzinfo=tzi)
    ref_t = when or mid_t
    j = O.jd(ref_t)
    illum = sky.moon_illumination(ref_t)
    bodies, lists_note = _orbit_lists(cs, fetch, kinds, lib, offline, rep, settings)
    # ---- candidates
    cands: list[dict] = []
    if T.PLANET in kinds:
        cands += _planets(j)
    if T.DEEPSKY in kinds:
        cands += _deep_sky(ss)
    if T.COMET in kinds:
        cands += _small_bodies(bodies.get(T.COMET), j, float(ss["comet_max_mag"]))
    if T.ASTEROID in kinds:
        cands += _small_bodies(bodies.get(T.ASTEROID), j, float(ss["asteroid_max_mag"]))
    have = {(c["target"].kind, c["target"].name): c for c in cands}
    cands += _watch(list(settings["plan"]["targets"] or []), j, bodies, have, rep)
    minalt = _altitudes(cands, illum, j, kinds, lat, lon, moon_alt, moon_dec, moon_ra, ss, step, sun, ts, when)
    # ---- gear and score
    seeing = float(settings["plan"]["seeing_arcsec"])
    for c in cands:
        rk = G.rank(c["target"], setups, c["night"], seeing)
        c["setup"], c["fit"], c["why"] = rk[0]["setup"], rk[0]["score"], rk[0]["why"]
        c["bright"] = _bright_factor(c) * (1.0 if c.get("watch") else _interest(c))
        c["score"] = c["vis"] * c["fit"] * c["bright"]
    up = [c for c in cands if (c.get("up_now") if when is not None else c["hours"] > 0)]
    top = max([c["score"] for c in up] + [1e-9])
    for c in cands:
        c["score_pct"] = 100 * c["score"] / top
    up.sort(key=lambda c: -c["score"])
    conj, ecl, met, moon_info = _night_events(cands, dark_idx, day, hz_fetch, kinds, lat, lib, lon, moon_alt,
                                              offline, ref_t, rep, settings, ss, t0, ts, tzi)
    # ---- write
    out.mkdir(parents=True, exist_ok=True)
    tzname = ref_t.tzname()
    lines = _text(day, when, tzi, tzname, site, ts, sun, setups, up, cands, met, conj, moon_info, lists_note, ss,
                  minalt, ecl)
    (out / "sky.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_csv(out / "sky.csv", up, tzi, when is not None)
    images = []
    try:
        images.append(sky_map(out / "sky_map.png", up[:int(ss["map_labels"])], cands, ref_t, lat, lon, tzi, minalt, illum))
        images.append(tonight_chart(out / "tonight.png", up[:8], ts, sun, moon_alt, tzi, minalt, day, when))
    except Exception as e:  # noqa: BLE001
        rep.warning(f"charts not drawn ({e})")
    from astrocore.events import write_json
    write_json(out / "sky.json", {
        "night": day.isoformat(), "time": when.isoformat() if when else None, "site": site,
        "gear": [s.to_dict() for s in setups], "settings": ss, "lists": lists_note,
        "moon": {k: (v.astimezone(tzi).isoformat() if isinstance(v, dt.datetime) else v) for k, v in moon_info.items()},
        "meteor_showers": [_jsonable(m, tzi) for m in met], "conjunctions": conj,
        "eclipses": [dict(_ecl_json(e, tzi), text=_ecl_text(e, tzi)) for e in ecl],
        "targets": [_cand_json(c, tzi, when is not None) for c in up]})
    for ln in lines[:40]:
        rep.say(ln)
    return {"status": "ok", "night": day.isoformat(), "time": when.isoformat() if when else None,
            "candidates": len(cands), "up": len(up), "top": [c["target"].name for c in up[:10]],
            "outputs": {"sky": str(out / "sky.txt"), "csv": str(out / "sky.csv"), "json": str(out / "sky.json"),
                        "images": images}}


def _moon_info(ts, moon_alt, lat, lon, ref_t, tzi) -> dict:
    rise = next((ts[k] for k in range(1, len(ts)) if moon_alt[k - 1] <= 0 < moon_alt[k]), None)
    sett = next((ts[k] for k in range(1, len(ts)) if moon_alt[k - 1] > 0 >= moon_alt[k]), None)
    sr, sd = sky.sun_radec(ref_t)
    mr, md, _ = sky.moon_radec(ref_t)
    later = sky.moon_illumination(ref_t + dt.timedelta(hours=12))
    il = sky.moon_illumination(ref_t)
    nxt = EV.next_phases(ref_t)
    return {"illum": il, "phase": EV.moon_phase_name(sky.separation(sr, sd, mr, md), later > il),
            "rise": rise, "set": sett, "next_new": nxt["new"], "next_full": nxt["full"]}


def _fmt_size(t: T.Target, c: dict) -> str:
    if t.kind == T.DEEPSKY and math.isfinite(t.maj_arcmin):
        return f"{t.maj_arcmin:.0f}'" if t.maj_arcmin >= 10 else f"{t.maj_arcmin:.1f}'"
    d = c["night"].get("ang_diam")
    if d and math.isfinite(d):
        return f"{d / 60:.0f}'" if t.kind == T.MOON else f"{d:.0f}\""
    return ""


def _ecl_heading(ss: dict) -> str:
    m = float(ss["eclipse_months"])
    return "Eclipses this night:" if m < 1 else f"Eclipses in the next {m:g} months (worked out for your site):"


def _ecl_json(e: dict, tzi) -> dict:
    from . import eclipses as E
    return E.jsonable(e, tzi)


def _ecl_text(e: dict, tzi) -> str:
    from . import eclipses as E
    return ("TONIGHT: " if e.get("tonight") else "") + E.describe(e, tzi)


def _text(day, when, tzi, tzname, site, ts, sun, setups, up, cands, met, conj, moon, lists_note, ss, minalt, ecl=()):
    hm = sky.hm
    dark = [t for t, s in zip(ts, sun, strict=True) if s < -18]
    lines = [f"What's up {'at ' + when.strftime('%Y-%m-%d %H:%M') if when else 'on the night of ' + day.isoformat()} "
             f"from {site['latitude']:.3f}, {site['longitude']:.3f} (times {tzname})",
             f"astronomical darkness {hm(dark[0], tzi)}-{hm(dark[-1], tzi)}" if dark else "no astronomical darkness tonight",
             f"Moon: {moon['phase']}, {moon['illum'] * 100:.0f}% lit; rises {hm(moon['rise'], tzi) or '-'}, sets "
             f"{hm(moon['set'], tzi) or '-'}; next new Moon {moon['next_new'].astimezone(tzi):%b %d}, full "
             f"{moon['next_full'].astimezone(tzi):%b %d}",
             "gear: " + "; ".join(s.name for s in setups),
             "orbit lists: " + ("; ".join(lists_note) if lists_note else "not used"), ""]
    tonight = [e for e in ecl if e.get("tonight")]
    for e in tonight:
        lines.append("ECLIPSE " + _ecl_text(e, tzi))
    if tonight:
        lines.append("")
    if met or conj:
        lines.append("Events:")
        for m in met:
            if m["rate"] < 1 and abs(m["days_from_peak"]) > 3:
                continue
            pk = "PEAK NIGHT" if m["peak_night"] else f"peak {m['peak'].astimezone(tzi):%b %d}"
            rate = f"about {m['rate']:.0f}/h at best" if m["rate"] >= 1 else "under 1/h"
            where = (f", {hm(m['best'], tzi)}, radiant {m['radiant_alt']:.0f} deg up" if m["best"] else
                     ", radiant below the horizon in the dark hours")
            lines.append(f"  meteors: {m['name']} ({pk}, ZHR {m['zhr']:.0f}): {rate}{where}")
        for p in conj:
            lines.append(f"  close pair: {p['a']} and {p['b']}, {p['sep_deg']:.1f} deg apart")
        lines.append("")
    if not up:
        lines.append(f"Nothing above {minalt:.0f} deg in a dark sky" + (" at that time." if when else " tonight."))
        if ecl:
            lines += ["", _ecl_heading(ss)]
            lines += [f"  {_ecl_text(e, tzi)}" for e in ecl]
        return lines
    col = "now" if when else "hours"
    lines += [f"Best targets {'at that time' if when else 'tonight'} (score 100 = the best; fit = how well your best "
              "setup frames it):",
              f"  {'#':>3}  {'target':34} {'kind':9} {'mag':>5} {'size':>6} {col:>6} {'high':>5} {'when':>5} {'Moon':>5}  "
              f"{'score':>5}  best setup (fit)"]
    for i, c in enumerate(up[:int(ss["limit"])], 1):
        t = c["target"]
        name = ("* " if c.get("watch") else "") + t.name
        mag = f"{c['mag']:5.1f}" if math.isfinite(c["mag"]) else "    -"
        main = f"{c['now_alt']:4.0f}°" if when else f"{c['hours']:5.1f}"
        lines.append(f"  {i:3d}  {name[:34]:34} {t.kind[:9]:9} {mag} {_fmt_size(t, c):>6} {main:>6} {c['max_alt']:4.0f}° "
                     f"{hm(c['best'], tzi):>5} {c['moon_sep']:4.0f}°  {c['score_pct']:5.0f}  {c['setup'].name} "
                     f"({c['fit'] * 100:.0f}%)")
    lines.append("")
    lines.append("By kind:")
    for kind in KINDS:
        ks = [c for c in up if c["target"].kind == kind][:int(ss["per_kind"])]
        if ks:
            lines.append(f"  {kind}: " + ", ".join(
                f"{c['target'].name}{' (mag %.1f)' % c['mag'] if kind in (T.COMET, T.ASTEROID) and math.isfinite(c['mag']) else ''}"
                for c in ks))
    comets_all = sorted([c for c in cands if c["target"].kind == T.COMET], key=lambda c: c["mag"])
    down = [c for c in comets_all if c not in up][:5]
    if down:
        lines.append("  comets bright enough but not up in the dark: " + ", ".join(
            f"{c['target'].name} (mag {c['mag']:.1f}, {c.get('elong', float('nan')):.0f} deg from the Sun)" for c in down))
    if ecl:
        lines += ["", _ecl_heading(ss)]
        lines += [f"  {_ecl_text(e, tzi)}" for e in ecl]
    lines += ["", f"{len(up)} targets are up (sky.csv lists them all). * = on your watch list. 'high' is the highest "
              f"point in the dark at 'when'; 'Moon' its distance from the Moon. For one target's nights ahead: "
              f"astroplan plan --target \"NAME\"."]
    return lines


def _write_csv(path: Path, up: list[dict], tzi, at_time: bool) -> None:
    cols = ["rank", "target", "kind", "type", "magnitude", "size", "hours", "obs_from", "obs_to", "highest", "best_time",
            "best_direction", "now_alt", "now_az", "moon_sep", "best_setup", "fit", "why", "score", "watch", "ra", "dec"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for i, c in enumerate(up, 1):
            t = c["target"]

            def f(v, n=2):
                return "" if v is None or (isinstance(v, float) and not math.isfinite(v)) else round(v, n)
            w.writerow([i, t.name, t.kind, t.type, f(c["mag"], 1), _fmt_size(t, c), f(c["hours"], 1),
                        sky.hm(c["obs_from"], tzi), sky.hm(c["obs_to"], tzi), f(c["max_alt"], 0),
                        sky.hm(c["best"], tzi), compass(c["best_az"]), f(c.get("now_alt"), 0) if at_time else "",
                        f(c.get("now_az"), 0) if at_time else "", f(c["moon_sep"], 0), c["setup"].name,
                        f(c["fit"] * 100, 0), c["why"], f(c["score_pct"], 0), "yes" if c.get("watch") else "",
                        f(c["ra"], 4), f(c["dec"], 4)])


def _jsonable(d: dict, tzi) -> dict:
    return {k: (v.astimezone(tzi).isoformat() if isinstance(v, dt.datetime) else v) for k, v in d.items()}


def _cand_json(c: dict, tzi, at_time: bool) -> dict:
    t = c["target"]
    d = {"target": t.to_dict(), "query": t.name, "magnitude": c["mag"], "hours": c["hours"], "highest": c["max_alt"],
         "best_time": c["best"].astimezone(tzi).isoformat(), "best_az": c["best_az"], "moon_sep": c["moon_sep"],
         "best_setup": c["setup"].name, "fit": c["fit"], "why": c["why"], "score": c["score_pct"],
         "watch": bool(c.get("watch")), "ra": c["ra"], "dec": c["dec"], "night": c["night"]}
    for k in ("obs_from", "obs_to"):
        d[k] = c[k].astimezone(tzi).isoformat() if c.get(k) else None
    if at_time:
        d.update(now_alt=c.get("now_alt"), now_az=c.get("now_az"))
    if "full_name" in c:
        d["full_name"] = c["full_name"]
        d["elements_age_days"] = c.get("elements_age_days")
    return d


# --------------------------------------------------------------------------- charts

def sky_map(path: Path, top: list[dict], cands: list[dict], t: dt.datetime, lat: float, lon: float, tzi,
            minalt: float, illum: float) -> str:
    """The whole sky at time t: zenith in the middle, horizon round the edge, north up and east left
    (as on a star chart held overhead). Bright stars, the Moon and the top targets."""
    from PIL import Image, ImageDraw
    from .charts import _font
    S, R = 1000, 440
    cx, cy = S / 2, S / 2 + 20
    img = Image.new("RGB", (S, S + 40), (8, 10, 18))
    d = ImageDraw.Draw(img)
    f, fs = _font(16), _font(13)

    def P(alt, az):
        r = R * (90 - alt) / 90
        return cx - r * math.sin(az * D2R), cy - r * math.cos(az * D2R)
    d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=(14, 18, 34), outline=(120, 120, 140), width=2)
    for a in (30, 60):
        r = R * (90 - a) / 90
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(45, 50, 70))
    r = R * (90 - minalt) / 90
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(130, 70, 70))
    for lab, az in (("N", 0), ("E", 90), ("S", 180), ("W", 270)):
        x, y = P(-6, az)
        d.text((x - 6, y - 9), lab, fill=(230, 230, 230), font=f)
    for _name, sra, sdec, smag in sky.BRIGHT_STARS:
        a, z = sky.alt_az(sra, sdec, lat, lon, t)
        if a > 0:
            x, y = P(a, z)
            rr = max(1.5, 4.5 - 1.2 * smag)
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(200, 200, 220))
    ma, mr, md = sky.moon_alt(t, lat, lon)
    if ma > 0:
        mz = sky.alt_az(mr, md, lat, lon, t, of_date=True)[1]
        x, y = P(ma, mz)
        d.ellipse([x - 11, y - 11, x + 11, y + 11], fill=(150, 150, 150), outline=(240, 240, 240))
        d.text((x + 14, y - 8), f"Moon {illum * 100:.0f}%", fill=(240, 240, 240), font=fs)
    for i, c in enumerate(top, 1):
        a, z = sky.alt_az(c["ra"], c["dec"], lat, lon, t)
        if a <= 0 or c["target"].kind == T.MOON:
            continue
        x, y = P(a, z)
        col = KIND_COLOURS.get(c["target"].kind, (255, 255, 255))
        d.ellipse([x - 5, y - 5, x + 5, y + 5], outline=col, width=2)
        label = c["target"].query if c["target"].kind == T.DEEPSKY else c["target"].name
        d.text((x + 7, y - 7), f"{i} {label}"[:26], fill=col, font=fs)
    d.text((20, 12), f"The sky at {t.astimezone(tzi):%Y-%m-%d %H:%M %Z}: horizon at the edge, zenith in the middle; "
                     f"red circle {minalt:.0f}°", fill=(230, 230, 230), font=f)
    y = 34
    for kind, col in KIND_COLOURS.items():
        if kind == T.FIXED:
            continue
        d.text((20, y), kind, fill=col, font=fs)
        y += 16
    img.save(path)
    return str(path)


def tonight_chart(path: Path, top: list[dict], ts, sun, moon_alt, tzi, minalt: float, day: dt.date, when) -> str:
    """Altitudes of the top targets and the Moon through the night, sky shaded by the Sun."""
    from PIL import Image, ImageDraw
    from .charts import _font
    W, H, L, Rm, Tm, B = 1200, 560, 60, 230, 40, 50
    img = Image.new("RGB", (W, H), (10, 12, 20))
    d = ImageDraw.Draw(img)
    night = [k for k, s in enumerate(sun) if s < -6] or list(range(len(ts)))
    k0, k1 = max(night[0] - 3, 0), min(night[-1] + 3, len(ts) - 1)
    ta, tb = ts[k0], ts[k1]
    span = (tb - ta).total_seconds()
    step = ts[1] - ts[0]

    def X(t):
        return L + (W - L - Rm) * (t - ta).total_seconds() / span

    def Y(a):
        return Tm + (H - Tm - B) * (1 - max(min(a, 90), 0) / 90)
    for k in range(k0, k1 + 1):
        s = sun[k]
        c = (10, 12, 20) if s < -18 else (20, 26, 48) if s < -12 else (36, 46, 80) if s < -6 else (70, 90, 130) \
            if s < 0 else (110, 130, 170)
        d.rectangle([X(ts[k]), Tm, X(ts[k] + step), H - B], fill=c)
    f = _font(14)
    for a in range(0, 91, 15):
        d.line([L, Y(a), W - Rm, Y(a)], fill=(60, 60, 70))
        d.text((10, Y(a) - 8), f"{a}°", fill=(200, 200, 200), font=f)
    t = ta.astimezone(tzi).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    while t < tb:
        d.line([X(t), H - B, X(t), H - B + 5], fill=(200, 200, 200))
        d.text((X(t) - 16, H - B + 8), t.strftime("%H:%M"), fill=(200, 200, 200), font=f)
        t += dt.timedelta(hours=1)
    d.line([L, Y(minalt), W - Rm, Y(minalt)], fill=(150, 80, 80))
    if when is not None and ta <= when <= tb:
        d.line([X(when), Tm, X(when), H - B], fill=(255, 255, 255), width=1)
    palette = [(120, 255, 140), (255, 200, 90), (120, 190, 255), (230, 140, 255), (255, 130, 130), (140, 240, 240),
               (255, 170, 210), (200, 255, 120)]

    def curve(vals, col, w):
        seg = []
        for k in list(range(k0, k1 + 1)) + [None]:
            if k is not None and vals[k] > 0:
                seg.append((X(ts[k]), Y(vals[k])))
                continue
            if len(seg) > 1:
                d.line(seg, fill=col, width=w)
            seg = []
    curve(moon_alt, (170, 170, 170), 2)
    for i, c in enumerate(top):
        curve(c["alts"], palette[i % len(palette)], 3)
        d.text((W - Rm + 12, Tm + 22 * i), f"{i + 1}. {c['target'].name}"[:28], fill=palette[i % len(palette)], font=f)
    d.text((W - Rm + 12, Tm + 22 * len(top)), "Moon", fill=(170, 170, 170), font=f)
    d.text((L, 10), f"Night of {day.isoformat()}: altitude of the best targets (red: {minalt:.0f}° limit)",
           fill=(230, 230, 230), font=_font(16))
    img.save(path)
    return str(path)
