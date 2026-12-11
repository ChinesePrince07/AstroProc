"""astroplan: eclipses (synthetic Sun/Moon geometry with known answers, and the search with a
stand-in Horizons), and the live planner's JSON protocol (`serve`)."""
import csv
import datetime as dt
import io
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astroplan import eclipses as E  # noqa: E402
from astroplan import sky  # noqa: E402
from astroplan.config import load_config  # noqa: E402

UTC = dt.timezone.utc
AU = 149597870.7
SITE = {"latitude": 51.48, "longitude": 0.0, "elevation_m": 0, "timezone": "Europe/London"}


def table(start, stop, step_min, fn) -> str:
    """A Horizons observer table (quantities 1,20) from fn(t) -> (ra, dec, delta_au)."""
    lines = ["Target body name: Test (0)                {source: test}",
             " Date__(UT)__HR:MN:SS, , , R.A._____(ICRF), DEC______(ICRF),             delta,     deldot,", "$$SOE"]
    t = start
    while t <= stop:
        ra, dec, de = fn(t)
        lines.append(f" {t:%Y-%b-%d %H:%M}:00.000, , , {ra % 360:.6f}, {dec:.6f}, {de:.10f}, 0.0,")
        t += dt.timedelta(minutes=step_min)
    lines.append("$$EOE")
    return "\n".join(lines)


def rows(start, hours, step, fn):
    from astrocore import horizons
    return horizons.parse(table(start, start + dt.timedelta(hours=hours), step, fn))


T0 = dt.datetime(2026, 3, 3, 8, 0, tzinfo=UTC)


def moon_past(ra_mid, dec, b, speed_deg_h=0.5, dist_km=384400.0, t_mid=T0 + dt.timedelta(hours=3)):
    return lambda t: (ra_mid + speed_deg_h * (t - t_mid).total_seconds() / 3600, dec + b, dist_km / AU)


@pytest.mark.parametrize("b,typ", [(0.2, "total"), (0.6, "partial"), (1.0, "penumbral"), (1.6, None)])
def test_lunar_geometry(b, typ):
    sun = rows(T0, 6, 2, lambda t: (0.0, 0.0, 1.0))
    moon = rows(T0, 6, 2, moon_past(180.0, 0.0, b))
    e = E.lunar(sun, moon, 51.48, 0.0)
    if typ is None:
        assert e is None
        return
    assert e["type"] == typ
    assert abs((e["greatest"] - (T0 + dt.timedelta(hours=3))).total_seconds()) < 60
    pi_m, s_s, pi_s = (math.degrees(math.asin(r / d)) for r, d in ((6378.137, 384400), (696000, AU), (6378.137, AU)))
    s_m = math.degrees(math.asin(1737.4 / 384400))
    ru = 1.02 * (0.998340 * pi_m - s_s + pi_s)
    assert e["umbral_mag"] == pytest.approx((ru + s_m - b) / (2 * s_m), abs=0.01)
    if typ == "total":                               # totality: the chord through the umbra minus the Moon
        half = math.sqrt((ru - s_m) ** 2 - b ** 2) / 0.5 * 60
        assert e["duration_min"] == pytest.approx(2 * half, abs=1.5)
        assert ["U1", "U2", "U3", "U4"] == [k for k in ("U1", "U2", "U3", "U4") if k in e["times"]]


def test_lunar_2025_march_against_nasa():
    # JPL Horizons geocentric observer tables at five-minute steps (Sun 10,
    # Moon 301, center 500@399, quantities 1,20). See DATA-CREDITS.md.
    sun, moon = [], []
    data = Path(__file__).with_name("data") / "lunar-eclipse-2025-03-14.csv"
    with data.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            time = dt.datetime.fromisoformat(row["time_utc"])
            for body, ephemeris in (("sun", sun), ("moon", moon)):
                ephemeris.append({"time": time, "ra": float(row[f"{body}_ra_deg"]),
                                  "dec": float(row[f"{body}_dec_deg"]), "delta": float(row[f"{body}_delta_au"])})

    # Fred Espenak, NASA/GSFC: https://eclipse.gsfc.nasa.gov/LEplot/LEplot2001/LE2025Mar14T.pdf
    # Compare with the chart's UT times. Allow for its different shadow convention and ephemeris.
    eclipse = E.lunar(sun, moon, 0.0, 0.0)
    assert eclipse is not None and eclipse["type"] == "total"
    assert eclipse["umbral_mag"] == pytest.approx(1.1784, abs=0.01)
    contacts = {"P1": "03:57:24", "U1": "05:09:33", "U2": "06:25:59", "greatest": "06:58:41.700",
                "U3": "07:31:23", "U4": "08:47:48", "P4": "10:00:01"}
    for name, time in contacts.items():
        published = dt.datetime.fromisoformat(f"2025-03-14T{time}+00:00")
        assert abs(eclipse["times"][name] - published) < dt.timedelta(minutes=4), name


def _sun_up_time():
    t = dt.datetime(2026, 6, 21, 0, tzinfo=UTC)
    while sky.alt_az(100.0, 20.0, 51.48, 0.0, t)[0] < 50:
        t += dt.timedelta(minutes=10)
    return t


@pytest.mark.parametrize("b,typ", [(0.0, "total"), (0.2, "partial"), (0.7, None)])
def test_solar_local_geometry(b, typ):
    tm = _sun_up_time()
    t0 = tm - dt.timedelta(hours=3)
    sun = rows(t0, 6, 1, lambda t: (100.0, 20.0, 1.0))
    moon = rows(t0, 6, 1, moon_past(100.0, 20.0, b, dist_km=363530.0, t_mid=tm))
    e = E.solar_local(sun, moon, 51.48, 0.0)
    if typ is None:
        assert e is None
        return
    assert e["type"] == typ and e["visible"]
    if typ == "total":
        assert e["obscuration"] == pytest.approx(1.0) and 0.5 < e["duration_min"] < 4
    else:
        s_s = math.degrees(math.asin(696000 / AU))
        s_m = math.degrees(math.asin(1737.4 / 363530))
        assert e["magnitude"] == pytest.approx((s_s + s_m - b) / (2 * s_s), abs=0.01)
        assert 0 < e["obscuration"] < e["magnitude"]
    assert {"C1", "greatest", "C4"} <= set(e["times"])


def test_candidates_find_known_eclipses():
    got = {(c["kind"], c["syzygy"].date()) for c in E.candidates(dt.datetime(2025, 1, 1, tzinfo=UTC),
                                                                 dt.datetime(2028, 1, 1, tzinfo=UTC))}
    for k, d in [("lunar", "2025-03-14"), ("lunar", "2025-09-07"), ("solar", "2025-09-21"), ("solar", "2026-02-17"),
                 ("lunar", "2026-03-03"), ("solar", "2026-08-12"), ("lunar", "2026-08-28"), ("solar", "2027-02-06"),
                 ("lunar", "2027-02-20"), ("solar", "2027-08-02")]:
        assert (k, dt.date.fromisoformat(d)) in got, (k, d)


def stand_in_horizons():
    """Sun and Moon tables: at every full Moon in the window the Moon passes 0.2 deg from the shadow's
    centre (a total lunar eclipse); new Moons miss the Sun by 2 deg (no solar eclipse)."""
    calls = []

    def fetch(params, timeout):
        calls.append(params)
        start = dt.datetime.strptime(params["START_TIME"].strip("'"), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        stop = dt.datetime.strptime(params["STOP_TIME"].strip("'"), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        mid = start + (stop - start) / 2
        step = int(params["STEP_SIZE"].strip("'").split()[0])
        sr, sd = sky.sun_radec(mid)
        if params["COMMAND"] == "'10'":
            return table(start, stop, step, lambda t: (sr, sd, 1.0)), None
        full = sky.separation(*sky.moon_radec(mid)[:2], sr, sd) > 90
        if full:
            return table(start, stop, step, moon_past((sr + 180) % 360, -sd, 0.2, t_mid=mid)), None
        return table(start, stop, step, moon_past(sr, sd, 2.0, dist_km=363530, t_mid=mid)), None
    fetch.calls = calls
    return fetch


def test_find_with_stand_in_and_offline(tmp_path):
    f = stand_in_horizons()
    res = E.find(dt.datetime(2026, 1, 1, tzinfo=UTC), dt.datetime(2027, 1, 1, tzinfo=UTC), SITE, cache_dir=tmp_path,
                 fetch=f)
    kinds = [(e["kind"], e["type"], e["greatest"].date().isoformat()[:7]) for e in res]
    assert kinds == [("lunar", "total", "2026-03"), ("lunar", "total", "2026-08")]
    assert all(e["confirmed"] for e in res)
    tzi = sky.tzinfo_for("Europe/London")
    txt = E.describe(res[0], tzi)
    assert "total lunar eclipse" in txt and "totality" in txt
    assert E.chart(tmp_path / "e.png", res[0], tzi) and (tmp_path / "e.png").exists()
    off = E.find(dt.datetime(2026, 1, 1, tzinfo=UTC), dt.datetime(2027, 1, 1, tzinfo=UTC), SITE,
                 fetch=lambda p, t: (None, "Horizons not reachable (test)"))
    assert off and not any(e["confirmed"] for e in off) and "possible" in E.describe(off[0], tzi)


# --------------------------------------------------------------------------- serve

def _server(tmp_path, **sky_over):
    from astroplan.serve import Server
    s = load_config(None)
    s["site"].update(SITE)
    s["sky"]["eclipse_months"] = 0
    s["sky"].update(sky_over)
    s["plan"]["check_planets"] = False
    return Server(s, tmp_path, out=io.StringIO())


def _talk(srv, reqs):
    srv.run(io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n"))
    return [json.loads(ln) for ln in srv.out.getvalue().splitlines()]


def test_serve_protocol(tmp_path):
    srv = _server(tmp_path)
    out = _talk(srv, [{"id": 1, "op": "hello"},
                      {"id": 2, "op": "sky", "night": "2026-11-04", "offline": True, "kinds": ["planet", "deep sky"]},
                      {"id": 3, "op": "sky", "night": "2026-11-04", "time": "22:00", "offline": True,
                       "gear": ["Mak"], "min_alt": 30, "limit": 5},
                      {"id": 4, "op": "plan", "target": "M 42", "start": "2026-11-04", "days": 2},
                      {"id": 5, "op": "names", "query": "andro"},
                      {"id": 6, "op": "plan", "target": ""},
                      {"id": 7, "op": "frobnicate"},
                      {"id": 8, "op": "quit"},
                      {"id": 9, "op": "hello"}])
    assert out[0] == {"event": "ready", "protocol": "astroplan/1", "version": __import__("astroplan").__version__}
    by = {o["id"]: o for o in out[1:]}
    assert by[1]["ok"] and [g["name"] for g in by[1]["result"]["gear"]] == ["Mak", "200 mm lens"]
    sky2 = by[2]["result"]
    assert by[2]["ok"] and {t["target"]["kind"] for t in sky2["targets"]} <= {"planet", "deep sky"}
    assert sky2["images"]["sky_map"].endswith("sky_map.png") and "What's up" in sky2["text"]
    assert sky2["dark"]["dusk"].startswith("2026-11-04T18:") and sky2["dark"]["dawn"].startswith("2026-11-05T05:")
    sky3 = by[3]["result"]
    assert all(t["best_setup"] == "Mak" and t["now_alt"] >= 30 for t in sky3["targets"])
    assert sky3["time"].startswith("2026-11-04T22:00")
    assert by[4]["ok"] and by[4]["result"]["title"].startswith("M 42") and "best_night" in by[4]["result"]["images"]
    assert any(n.startswith("M 31") for n in by[5]["result"]["names"])
    assert not by[6]["ok"] and not by[7]["ok"] and "unknown op" in by[7]["error"]
    assert by[8]["ok"] and 9 not in by                                    # quit ends it
    assert not srv.tmp.exists()                                           # pictures cleaned up


def test_serve_keeps_only_recent_pictures(tmp_path):
    srv = _server(tmp_path)
    reqs = [{"id": k, "op": "sky", "night": "2026-11-04", "time": f"{20 + k % 4}:00", "offline": True,
             "kinds": ["planet"]} for k in range(10)]
    from astroplan import serve
    for r in reqs:
        a = srv.handle(r)
        assert a["ok"] and Path(a["result"]["images"]["sky_map"]).exists()
    assert len(list(srv.tmp.iterdir())) == serve.KEEP
