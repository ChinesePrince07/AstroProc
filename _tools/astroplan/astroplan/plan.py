"""Target planner: when and how to photograph a target from your site, with your gear.

`astroplan plan --target "C/2023 A3"` (or "M 42", "Jupiter", "Moon", "4 Vesta" ...) works out,
for every night:

* the dark window (Sun below -18 deg; -12 for a bright comet; -6 for the Moon and planets) and
  the hours the target is above plan.min_altitude_deg in it, its highest point and direction;
* its brightness, size, distances, elongation from the Sun and the Moon's light and distance;
* which of your gear setups suits it best (field of view, image scale), the longest exposure
  before a moving target trails (on a star-tracking mount, and on a fixed tripod) and how often
  to re-centre it;
* bright stars and planets near it: a bright neighbour a degree or two away is easy to frame by
  mistake, but it is also a good pointing start, so the offset from it to the target is given.

The best nights come first in plan.txt; plan.csv has every night; best_night.png shows the
altitudes through the best night and field.png the target's surroundings with your fields.

Moving targets' positions come from JPL Horizons (internet once; answers are cached); deep-sky
objects from the bundled NGC/IC/Messier catalogue. The Sun, the Moon, altitudes and bright
stars are computed here (a few tenths of a degree, plenty for planning).

It began as cometproc's planner, generalised to every kind of target.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
from pathlib import Path

from . import gear as G
from . import sky
from . import targets as T
from .sky import D2R, compass, hm as _hm

DARK = {"astronomical": -18.0, "nautical": -12.0, "civil": -6.0}


def darkness_for(tgt: T.Target, mag: float, mode: str) -> str:
    if mode != "auto":
        return mode
    if tgt.kind in (T.MOON, T.PLANET, T.SUN):
        return "civil"
    if tgt.kind == T.COMET and math.isfinite(mag) and mag < 5:
        return "nautical"
    return "astronomical"


def nights(rows: list[dict], tgt: T.Target, start: dt.date, days: int, site: dict, ps: dict, tzi, s: G.Setup,
           planets: dict[str, list[dict]] | None = None) -> list[dict]:
    from astrocore import horizons as hz
    lat, lon = float(site["latitude"]), float(site["longitude"])
    step = float(ps["step_min"])
    out = []
    for k in range(days):
        day = start + dt.timedelta(days=k)
        t0 = dt.datetime(day.year, day.month, day.day, 12, 0, tzinfo=tzi)
        t1 = t0 + dt.timedelta(days=1)
        samples = []
        t = t0
        while t < t1:
            r = hz.at(rows, t.astimezone(dt.timezone.utc))
            ca, caz = sky.alt_az(r["ra"], r["dec"], lat, lon, t)
            sa = sky.sun_alt(t, lat, lon)
            ma, mr, md = sky.moon_alt(t, lat, lon)
            mr, md = sky.precess(mr, md, t, to_j2000=True)          # the target is J2000
            samples.append({"t": t, "row": r, "alt": ca, "az": caz, "sun": sa, "moon_alt": ma,
                            "moon_sep": sky.separation(r["ra"], r["dec"], mr, md)})
            t += dt.timedelta(minutes=step)
        mid = hz.at(rows, (t0 + dt.timedelta(hours=12)).astimezone(dt.timezone.utc))
        mag = mid.get("tmag", float("nan"))
        mode = darkness_for(tgt, mag, ps["darkness"])
        lim = DARK.get(mode, -18.0)
        dark = [x for x in samples if x["sun"] < lim]
        if tgt.kind == T.SUN:                                     # the Sun is shot by day, while it is up
            dark = [x for x in samples if x["alt"] > 0]
        obs = [x for x in dark if x["alt"] >= ps["min_altitude_deg"]]
        n = {"date": day.isoformat(), "darkness": mode, "dark_from": dark[0]["t"] if dark else None,
             "dark_to": dark[-1]["t"] if dark else None, "hours": len(obs) * step / 60.0, "magnitude": mag}
        best = max(obs or dark or samples, key=lambda x: x["alt"])
        r = best["row"]
        n.update(best=best["t"], alt=best["alt"], az=best["az"], observable=bool(obs),
                 obs_from=obs[0]["t"] if obs else None, obs_to=obs[-1]["t"] if obs else None,
                 ra=r["ra"], dec=r["dec"], r_au=r.get("r"), delta_au=r.get("delta"), elong=r.get("sot"),
                 psang=r.get("psang"), ang_diam=r.get("ang_diam"), illum=r.get("illum"),
                 np_ang=r.get("np_ang"), obs_sub_lat=r.get("obs_sub_lat"), obs_sub_lon=r.get("obs_sub_lon"),
                 phase=r.get("phase"),
                 moon_illum=sky.moon_illumination(best["t"]), moon_alt=best["moon_alt"],
                 moon_sep=best["moon_sep"], samples=samples)
        mo = hz.motion(r)
        speed = mo["speed_arcsec_min"] if math.isfinite(mo["speed_arcsec_min"]) else 0.0
        rate = speed / 60.0                                    # arcsec per second
        allow = max(float(ps["max_trail_px"]) * s.scale_arcsec_px, 0.5 * float(ps["seeing_arcsec"]))
        n["motion_arcsec_min"] = speed
        n["motion_pa"] = mo["pa_deg"] if speed > 0 else float("nan")
        n["max_exp_tracked_s"] = allow / rate if rate > 0 else float("inf")
        n["max_exp_fixed_s"] = allow / (15.041 * max(math.cos(r["dec"] * D2R), 0.05))
        short = min(s.field_deg) * 3600
        n["recentre_min"] = 0.25 * short / speed if speed > 0 else float("inf")
        # neighbours
        reach = max(float(ps["neighbour_deg"]), 2.5 * math.hypot(*s.field_deg))
        nb = []
        if tgt.kind not in (T.MOON, T.SUN):
            for name, sra, sdec, smag in sky.BRIGHT_STARS:
                d = sky.separation(r["ra"], r["dec"], sra, sdec)
                if d <= reach:
                    nb.append({"name": name, "kind": "star", "mag": smag, "sep_deg": d, "ra": sra, "dec": sdec,
                               "pa_to_target": sky.position_angle(sra, sdec, r["ra"], r["dec"])})
            for pname, prow in (planets or {}).items():
                if pname == tgt.name:
                    continue
                pr = hz.at(prow, best["t"].astimezone(dt.timezone.utc))
                d = sky.separation(r["ra"], r["dec"], pr["ra"], pr["dec"])
                if d <= reach:
                    nb.append({"name": pname, "kind": "planet", "mag": pr.get("tmag", float("nan")), "sep_deg": d,
                               "ra": pr["ra"], "dec": pr["dec"],
                               "pa_to_target": sky.position_angle(pr["ra"], pr["dec"], r["ra"], r["dec"])})
            if n["moon_sep"] <= reach:
                mr, md, _ = sky.moon_radec_j2000(best["t"])
                nb.append({"name": "Moon", "kind": "moon", "mag": -10.0, "sep_deg": n["moon_sep"], "ra": mr, "dec": md,
                           "pa_to_target": sky.position_angle(mr, md, r["ra"], r["dec"])})
        n["neighbours"] = sorted(nb, key=lambda x: x["sep_deg"])
        # how good the night is: every dark step with the target up counts by its height and the Moon
        illum = n["moon_illum"]
        moon_matters = tgt.kind not in (T.MOON, T.PLANET)

        def moon_factor(x):
            if not moon_matters or x["moon_alt"] <= 0 or illum < 0.05:  # noqa: B023 (used in this iteration)
                return 1.0
            return max(0.1, 1.0 - 0.8 * illum * (1.0 if x["moon_sep"] < 60 else 0.6))  # noqa: B023 (used in this iteration)
        n["moonless_hours"] = sum(1 for x in obs if x["moon_alt"] <= 0 or illum < 0.25) * step / 60.0
        n["score"] = sum(math.sin(x["alt"] * D2R) * moon_factor(x) for x in obs) * step / 60.0
        out.append(n)
    return out


def advice(n: dict, s: G.Setup, tgt: T.Target, ranking: list[dict] | None = None) -> list[str]:
    """Plain-language notes for one night."""
    tips = []
    diag = math.hypot(*s.field_deg)
    faint = tgt.kind in (T.COMET, T.ASTEROID, T.DEEPSKY, T.FIXED)
    what = {T.COMET: "the comet", T.ASTEROID: "the asteroid"}.get(tgt.kind, tgt.name)
    # bright stars near a faint target are easy to frame by mistake; near any target they are a pointing start
    easy_to_miss = tgt.kind in (T.COMET, T.ASTEROID) or not (math.isfinite(n["magnitude"]) and n["magnitude"] < 6)
    for nb in n["neighbours"] if faint else []:
        if nb["kind"] == "moon":
            continue
        if nb["sep_deg"] <= 2.5 * diag and (nb["mag"] if math.isfinite(nb["mag"]) else 9) <= 2.1:
            side = compass(nb["pa_to_target"])
            dra = (n["ra"] - nb["ra"] + 180) % 360 - 180
            east = dra * math.cos(nb["dec"] * D2R)
            north = n["dec"] - nb["dec"]
            hop = (f"from {nb['name']} go {abs(east):.2f} deg {'east' if east >= 0 else 'west'} and {abs(north):.2f} deg "
                   f"{'north' if north >= 0 else 'south'} ({what} is {side} of it)")
            if easy_to_miss:
                tips.append(f"{nb['name']} (mag {nb['mag']:.1f}) is {nb['sep_deg']:.1f} deg from {what}, more than "
                            f"your {s.field_deg[0]:.2f} x {s.field_deg[1]:.2f} deg field: don't frame it by mistake. "
                            f"As a pointing start: {hop}.")
            else:
                tips.append(f"pointing start: {nb['name']} (mag {nb['mag']:.1f}), {nb['sep_deg']:.1f} deg away: {hop}")
            break
    if tgt.kind == T.COMET and math.isfinite(n["magnitude"]) and n["magnitude"] < 7 and max(s.field_deg) < 1.5:
        tips.append("a bright comet's tail often spans more than a degree: a camera lens or a shorter focal length "
                    "shows more of it (keep the long focal length for the coma)")
    if tgt.kind not in (T.MOON, T.PLANET, T.SUN) and n["moon_illum"] > 0.5 and n["hours"] - n["moonless_hours"] > 0.25 * n["hours"]:
        near = f", only {n['moon_sep']:.0f} deg away" if n["moon_sep"] < 45 else ""
        faint_part = {T.COMET: "faint coma and tail", T.DEEPSKY: "faint nebulosity and galaxy arms"}.get(
            tgt.kind, "faint detail")
        tips.append(f"the Moon is {n['moon_illum'] * 100:.0f}% lit and up for "
                    f"{n['hours'] - n['moonless_hours']:.1f} of the {n['hours']:.1f} h{near}: {faint_part} "
                    "will be washed out" + (f"; {n['moonless_hours']:.1f} h without it" if n["moonless_hours"] else "")
                    + (" (narrowband filters help emission nebulae)" if tgt.type in ("emission nebula", "supernova remnant",
                                                                                     "planetary nebula") else ""))
    if tgt.kind == T.SUN:
        tips.append("the Sun: only with a certified solar filter covering the front of the lens or telescope (white "
                    "light: optical density 5.0) or a dedicated solar telescope, and the finder capped; never look at "
                    "it or point unfiltered optics at it")
    if tgt.kind == T.PLANET:
        tips.append("planets: video (or a burst) of a few thousand frames, short exposures, then planetproc keeps the "
                    "sharpest; the higher it stands, the steadier the air")
    if n["alt"] < 25:
        tips.append("low in the sky: haze and light pollution; extra flats help with the gradient" if faint
                    else "low in the sky: the air blurs and splits colours (an ADC helps planets)")
    if ranking and ranking[0]["setup"].mount == "fixed" and tgt.kind != T.PLANET:
        tips.append(f"on a fixed tripod keep exposures under {_fmt_s(n['max_exp_fixed_s'])} and take many")
    return tips


def _query_rows(tgt: T.Target, t0, t1, site, ps, settings, cache, fetch, lib=None, rep=None):
    from astrocore import horizons as hz
    if not tgt.moving:
        return {"ok": True, "rows": T.fixed_rows(tgt, t0, t1, int(ps["step_min"])), "target": tgt.name,
                "source": "catalogue"}
    quant = hz.DEFAULT_QUANTITIES if tgt.kind == T.COMET else hz.DISC_QUANTITIES
    q = hz.query(tgt.command, t0, t1, site, int(ps["step_min"]), settings["general"]["timeout_s"], cache,
                 quantities=quant, fetch=fetch)
    if q["ok"] or not q["error"].startswith("Horizons not reachable"):   # it answered (maybe "no such object")
        return q
    local = local_rows(tgt, t0, t1, int(ps["step_min"]), lib)
    if local is None:
        return q
    if rep:
        rep.warning(f"{q['error']}: positions of {tgt.name} worked out here instead ({local['source']}; "
                    "good to a few arcminutes, enough for planning)")
    return local


def local_rows(tgt: T.Target, t0, t1, step_min: int, lib=None) -> dict | None:
    """A plan's ephemeris without Horizons: planets and the Moon from orbits.py, comets and asteroids
    from the JPL orbit lists (catalogs.py) if they hold the target."""
    from . import orbits as O
    if tgt.kind == T.PLANET:
        return {"ok": True, "rows": O.rows(lambda js: O.planet(tgt.name, js), t0, t1, step_min), "target": tgt.name,
                "source": "JPL's approximate planet elements"}
    if tgt.kind == T.MOON:
        return {"ok": True, "rows": O.rows(O.moon_position, t0, t1, step_min), "target": "Moon",
                "source": "low-precision lunar series"}
    if lib is None:
        return None
    from . import catalogs as C
    b = C.load(lib, tgt.kind)
    if b is None:
        return None
    k = b.find(tgt.name)
    if k is None:
        k = b.find(tgt.query)
    if k is None:
        return None
    return {"ok": True, "rows": O.rows(C.position_fn(b, k), t0, t1, step_min), "target": b.names[k],
            "source": "orbit from JPL's small-body list"}


def run_plan(tgt: T.Target, start: dt.date, days: int, settings: dict, out: Path, rep, cache_dir: Path | None = None,
             fetch=None, lib: Path | None = None) -> dict:
    ps, site = settings["plan"], dict(settings["site"])
    if site.get("latitude") is None or site.get("longitude") is None:
        return {"status": "no_site", "error": "the planner needs your site: --site LAT,LON (west negative), "
                                              "or site.latitude / site.longitude in the settings"}
    tzi = sky.tzinfo_for(site.get("timezone", "local"))
    ss = G.setups(settings)
    for s in ss:
        if s.note:
            rep.warning(f"{s.name}: {s.note}")
    t0 = dt.datetime(start.year, start.month, start.day, 12, 0, tzinfo=tzi).astimezone(dt.timezone.utc)
    t1 = t0 + dt.timedelta(days=days)
    if tgt.moving:
        rep.info(f"asking JPL Horizons for {tgt.name}, {start.isoformat()} + {days} nights ...")
    q = _query_rows(tgt, t0, t1, site, ps, settings, cache_dir, fetch, lib, rep)
    if not q["ok"]:
        return {"status": "ephemeris_failed", "error": q["error"]}
    title = tgt.name if tgt.kind == T.DEEPSKY else (q.get("target") or tgt.name)
    planets = {}
    if ps["check_planets"]:                                   # bright neighbours: worked out here (offline)
        from . import orbits as O
        for name in sky.PLANETS:
            planets[name] = O.rows(lambda js, n=name: O.planet(n, js), t0, t1, 360)
    # the best setup depends on the target's size and brightness on its best night
    ns = nights(q["rows"], tgt, start, days, site, ps, tzi, ss[0], planets)
    pick = max(ns, key=lambda n: (n["observable"], n["score"]))
    ranking = G.rank(tgt, ss, pick, float(ps["seeing_arcsec"]))
    best_setup = ranking[0]["setup"]
    if best_setup is not ss[0]:
        ns = nights(q["rows"], tgt, start, days, site, ps, tzi, best_setup, planets)
    out.mkdir(parents=True, exist_ok=True)
    tzname = dt.datetime(start.year, start.month, start.day, 22, tzinfo=tzi).tzname()
    _write_csv(out / "plan.csv", ns, tzi)
    ranked = sorted([n for n in ns if n["observable"]], key=lambda n: -n["score"])
    lines = [f"{title} ({tgt.kind}{', ' + tgt.type if tgt.type else ''}): observing plan for "
             f"{site['latitude']:.3f}, {site['longitude']:.3f} (times {tzname})", ""]
    if tgt.kind == T.DEEPSKY:
        sz = (f"{tgt.maj_arcmin:.1f}' x {tgt.min_arcmin:.1f}'" if math.isfinite(tgt.min_arcmin) else f"{tgt.maj_arcmin:.1f}'") \
            if math.isfinite(tgt.maj_arcmin) else "size unknown"
        lines.insert(1, f"catalogue: RA {tgt.ra:.3f}, Dec {tgt.dec:+.3f}, {sz}"
                        + (f", magnitude {tgt.mag:.1f}" if math.isfinite(tgt.mag) else ""))
    lines.append("Gear, best suited first:")
    for i, d in enumerate(ranking, 1):
        lines.append(f"  {i}. {d['setup'].describe()}")
        lines.append(f"     fit {d['score'] * 100:.0f}%: {d['why']}")
    samp = G.sampling_notes(best_setup, tgt, float(ps["seeing_arcsec"]))
    for txt, adv in samp:
        lines.append(f"Sampling with {best_setup.name}: {txt}" + (f": {adv}" if adv else ""))
    lines.append(f"Nights below are worked out for {best_setup.name}.")
    lines.append("")
    if not ranked:
        lines.append(f"Not observable in these {days} nights: never above {ps['min_altitude_deg']:.0f} deg in a dark sky "
                     f"(highest {max(n['alt'] for n in ns):.0f} deg).")
    for i, n in enumerate(ranked[:int(ps["best_nights"])], 1):
        lines += [f"{i}. night of {n['date']}: {n['hours']:.1f} h above {ps['min_altitude_deg']:.0f} deg"
                  + (f", {n['moonless_hours']:.1f} h of them without the Moon" if tgt.kind not in (T.MOON, T.PLANET) else "")
                  + f" ({_hm(n['obs_from'], tzi)}-{_hm(n['obs_to'], tzi)}, {n['darkness']} dark "
                  f"{_hm(n['dark_from'], tzi)}-{_hm(n['dark_to'], tzi)}); highest {n['alt']:.0f} deg towards "
                  f"{compass(n['az'])} at {_hm(n['best'], tzi)}",
                  "   " + _facts(n, tgt)]
        ex = _exposure_line(n, tgt, best_setup)
        if ex:
            lines.append("   " + ex)
        lines += [f"   - {t}" for t in advice(n, best_setup, tgt, ranking)]
        lines.append("")
    lines += ["All nights:", "  date        hours  no Moon  highest  mag   Moon  nearest bright star/planet"]
    for n in ns:
        nb = next((x for x in n["neighbours"] if x["kind"] != "moon"), None)
        lines.append(f"  {n['date']}  {n['hours']:5.1f}  {n['moonless_hours']:7.1f}  {n['alt']:5.0f}°  {n['magnitude']:5.1f}  "
                     f"{n['moon_illum'] * 100:3.0f}%  " + (f"{nb['name']} {nb['sep_deg']:.1f}°" if nb else ""))
    lines.append("")
    if ranked:
        lines.append("Every night in detail: plan.csv. Altitudes through the best night: best_night.png; "
                     "surroundings and your fields: field.png.")
    (out / "plan.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    images = []
    if ranked:
        from . import charts
        try:
            images.append(charts.altitude_chart(out / "best_night.png", ranked[0], ps, tzi, title, tgt))
            images.append(charts.field_chart(out / "field.png", ranked[0], ns, ranking, title, tgt))
        except Exception as e:  # noqa: BLE001
            rep.warning(f"charts not drawn ({e})")
    from astrocore.events import write_json
    write_json(out / "plan.json", {"target": tgt.to_dict(), "title": title, "site": site,
                                   "gear": [dict(d["setup"].to_dict(), fit=d["score"], why=d["why"]) for d in ranking],
                                   "planned_for": best_setup.name, "settings": ps,
                                   "sampling": [{"readout": t, "advice": a or None} for t, a in samp],
                                   "nights": [_jsonable(n, tzi) for n in ns],
                                   "best": [n["date"] for n in ranked[:int(ps["best_nights"])]]})
    for ln in lines:
        rep.say(ln)
    return {"status": "ok", "target": title, "kind": tgt.kind, "nights": len(ns), "observable": len(ranked),
            "best": [n["date"] for n in ranked[:int(ps["best_nights"])]], "best_setup": best_setup.name,
            "outputs": {"plan": str(out / "plan.txt"), "csv": str(out / "plan.csv"), "json": str(out / "plan.json"),
                        "images": images}}


def _facts(n: dict, tgt: T.Target) -> str:
    moon = (f"Moon {n['moon_illum'] * 100:.0f}% lit, {'up' if n['moon_alt'] > 0 else 'down'}, "
            f"{n['moon_sep']:.0f} deg away")
    mag = f"magnitude {n['magnitude']:.1f}" if math.isfinite(n["magnitude"]) else "magnitude unknown"
    el = f"{n['elong']:.0f} deg from the Sun" if n.get("elong") is not None and math.isfinite(n["elong"]) else ""
    if tgt.kind == T.MOON:
        il = n.get("illum")
        return (f"{il:.0f}% lit" if il is not None and math.isfinite(il) else f"{n['moon_illum'] * 100:.0f}% lit") + \
            (f", {n['ang_diam'] / 60:.1f}' across" if _ok(n.get("ang_diam")) else "") + (f", {el}" if el else "")
    if tgt.kind == T.PLANET:
        return ", ".join(x for x in [mag, f"{n['ang_diam']:.1f}\" across" if _ok(n.get("ang_diam")) else "",
                                     f"{n['delta_au']:.2f} au from Earth" if _ok(n.get("delta_au")) else "", el, moon] if x)
    if tgt.kind in (T.DEEPSKY, T.FIXED):
        return ", ".join(x for x in [mag if math.isfinite(n["magnitude"]) else "", el, moon] if x)
    return ", ".join(x for x in [mag, f"{n['delta_au']:.2f} au from Earth" if _ok(n.get("delta_au")) else "", el, moon] if x)


def _ok(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _exposure_line(n: dict, tgt: T.Target, s: G.Setup) -> str:
    if tgt.kind == T.PLANET:
        return (f"disc {n['ang_diam'] / s.scale_arcsec_px:.0f} px across with {s.name}; Earth's rotation moves it "
                f"out of the field in about {_fmt_min(min(s.field_deg) * 60 / max(15.041 * math.cos(n['dec'] * D2R), 1e-6))} "
                "without tracking") if _ok(n.get("ang_diam")) else ""
    if tgt.kind == T.MOON:
        return f"on a fixed tripod keep exposures under {_fmt_s(n['max_exp_fixed_s'])}"
    if n["motion_arcsec_min"] > 0 and tgt.moving:
        return (f"moves {n['motion_arcsec_min']:.2f}\"/min towards {compass(n['motion_pa'])}: longest exposure "
                f"{_fmt_s(n['max_exp_tracked_s'])} on a star-tracking mount, {_fmt_s(n['max_exp_fixed_s'])} on a "
                f"fixed tripod; " + (f"re-centre about every {_fmt_min(n['recentre_min'])}" if _fmt_min(n['recentre_min']) != "no need"
                                     else "no need to re-centre during the night"))
    return (f"longest exposure {_fmt_s(n['max_exp_fixed_s'])} on a fixed tripod; on a tracking mount your "
            "polar alignment and guiding set the limit")


def _fmt_s(s: float) -> str:
    if not math.isfinite(s):
        return "no limit"
    if s < 1:
        return f"{s:.2f} s"
    if s < 120:
        return f"{s:.0f} s"
    return f"{s / 60:.0f} min"


def _fmt_min(m: float) -> str:
    if not math.isfinite(m) or m > 600:
        return "no need"
    return f"{m:.0f} min" if m < 120 else f"{m / 60:.1f} h"


def _jsonable(n: dict, tzi) -> dict:
    out = {}
    for k, v in n.items():
        if k == "samples":
            continue
        out[k] = v.astimezone(tzi).isoformat() if isinstance(v, dt.datetime) else v
    return out


def _write_csv(path: Path, ns: list[dict], tzi) -> None:
    cols = ["date", "observable", "hours", "obs_from", "obs_to", "darkness", "dark_from", "dark_to", "best", "alt",
            "az", "moonless_hours", "magnitude", "ang_diam", "delta_au", "r_au", "elong", "moon_illum", "moon_alt",
            "moon_sep", "motion_arcsec_min", "max_exp_tracked_s", "max_exp_fixed_s", "recentre_min", "nearest", "score"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for n in ns:
            row = []
            for c in cols:
                if c == "nearest":
                    nb = next((x for x in n["neighbours"] if x["kind"] != "moon"), None)
                    row.append(f"{nb['name']} {nb['sep_deg']:.1f} deg" if nb else "")
                    continue
                v = n.get(c)
                if isinstance(v, dt.datetime):
                    v = v.astimezone(tzi).strftime("%Y-%m-%d %H:%M")
                elif isinstance(v, float):
                    v = f"{v:.3f}" if math.isfinite(v) else ""
                row.append(v if v is not None else "")
            w.writerow(row)
