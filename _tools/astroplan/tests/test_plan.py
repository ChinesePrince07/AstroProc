"""astroplan: sky maths against known events, target names, gear fit, and whole plans from a
stand-in JPL Horizons (a comet 1.5 deg from Aldebaran, as on 2023-02-15; Jupiter; M 42)."""
import datetime as dt
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astroplan import gear as G  # noqa: E402
from astroplan import plan, sky  # noqa: E402
from astroplan import targets as T  # noqa: E402
from astroplan.config import load_config  # noqa: E402
from astrocore import horizons  # noqa: E402
from conftest import set_gear  # noqa: E402

UTC = dt.timezone.utc
GREENWICH = (51.48, 0.0)


# --------------------------------------------------------------------------- sky maths

def test_gmst_reference():
    assert sky.gmst_deg(2451545.0) == pytest.approx(280.46061837, abs=1e-6)


def test_sun_positions():
    ra, dec = sky.sun_radec(dt.datetime(2023, 3, 20, 21, 24, tzinfo=UTC))      # March equinox
    assert abs(dec) < 0.05 and min(ra, 360 - ra) < 0.1
    assert sky.sun_radec(dt.datetime(2023, 6, 21, 14, 58, tzinfo=UTC))[1] == pytest.approx(23.44, abs=0.05)
    t = dt.datetime(2023, 2, 15, 17, 15, tzinfo=UTC)                             # sunset in Greenwich
    alt, az = sky.alt_az(*sky.sun_radec(t), *GREENWICH, t)
    assert -1.5 < alt < 0.5 and 245 < az < 265


def test_moon_phases():
    assert sky.moon_illumination(dt.datetime(2023, 2, 5, 18, 28, tzinfo=UTC)) > 0.99
    assert sky.moon_illumination(dt.datetime(2023, 2, 20, 7, 6, tzinfo=UTC)) < 0.01
    assert 0.4 < sky.moon_illumination(dt.datetime(2023, 2, 13, 16, 1, tzinfo=UTC)) < 0.6


def test_altitude_of_a_star():
    for h in (0, 6, 12):
        t = dt.datetime(2023, 2, 15, h, 0, tzinfo=UTC)
        assert sky.alt_az(37.955, 89.264, *GREENWICH, t)[0] == pytest.approx(51.48, abs=0.8)


def test_separation_and_pa():
    assert sky.separation(113.650, 31.888, 116.329, 28.026) == pytest.approx(4.5, abs=0.1)
    assert 130 < sky.position_angle(113.650, 31.888, 116.329, 28.026) < 170
    assert sky.compass(0) == "N" and sky.compass(95) == "E" and sky.compass(250) == "W"


# --------------------------------------------------------------------------- target names

@pytest.mark.parametrize("name,kind,title,folder", [
    ("C/2023 A3", T.COMET, "C/2023 A3", "C2023 A3"), ("C2020 F3 NEOWISE", T.COMET, "C/2020 F3", "C2020 F3"),
    ("12P Pons-Brooks", T.COMET, "12P", "12P"), ("Jupiter", T.PLANET, "Jupiter", "Jupiter"),
    ("moon", T.MOON, "Moon", "Moon"), ("Pluto", T.ASTEROID, "Pluto", "Pluto"),
    ("4 Vesta", T.ASTEROID, "4 Vesta", "4 Vesta"), ("2024 YR4", T.ASTEROID, "2024 YR4", "2024 YR4"),
    ("M42", T.DEEPSKY, "M 42 Great Orion Nebula", "M 42"), ("NGC 7000", T.DEEPSKY, "NGC 7000 North America Nebula", "NGC 7000"),
    ("Andromeda Galaxy", T.DEEPSKY, "M 31 Andromeda Galaxy", "M 31"), ("83.82,-5.39", T.FIXED, "RA 83.82 Dec -5.39", "RA 83.82 Dec -5.39"),
])
def test_resolve(name, kind, title, folder):
    t = T.resolve(name)
    assert (t.kind, t.folder) == (kind, folder)
    assert t.name.startswith(title.split(" ")[0]) and (t.name == title or kind == T.DEEPSKY)


def test_resolve_commands_and_errors():
    assert T.resolve("C/2023 A3").command == "DES=C/2023 A3;CAP;NOFRAG"
    assert T.resolve("12P").command == "12P;CAP;NOFRAG"
    assert T.resolve("Saturn").command == "699" and T.resolve("Moon").command == "301"
    assert T.resolve("4 Vesta").command == "4;" and T.resolve("2024 YR4").command == "DES=2024 YR4;"
    assert T.resolve("Ceres").command == "1;"
    m42 = T.resolve("M 42")
    assert not m42.moving and m42.ra == pytest.approx(83.82, abs=0.02) and m42.maj_arcmin > 30
    with pytest.raises(T.UnknownTarget):
        T.resolve("")
    with pytest.raises(T.UnknownTarget):
        T.resolve("12,95")                          # declination out of range


# --------------------------------------------------------------------------- gear

def _setup(focal, camera="Canon EOS 4000D", name=None):
    """One setup as astroplan gets it from the gear file: the camera from the gear database
    (or a custom camera given as a dict), a telescope of this focal length."""
    from astrocore import gear as shared
    cam = camera if isinstance(camera, dict) else shared.from_database("cameras", camera)
    g = shared.empty()
    g["cameras"] = [cam]
    g["optics"] = [{"name": "scope", "kind": "telescope", "focal_mm": focal}]
    s = {"name": name or f"{cam['name']} + {focal:.0f} mm", "camera": cam["name"], "optic": "scope"}
    return G.from_shared(shared.resolve(g, s))


def _setups(*focals, camera="Canon EOS 4000D"):
    return [_setup(f, camera, f"{f} mm") for f in focals]


def test_setup_field_and_scale():
    s = _setup(1250)
    assert s.name == "Canon EOS 4000D + 1250 mm"
    assert s.pixel_um == pytest.approx(22.3 * 1000 / 5184, abs=0.01)          # the gear database's 4000D
    assert s.scale_arcsec_px == pytest.approx(206.265 * s.pixel_um / 1250, rel=1e-6)
    assert s.field_deg[0] == pytest.approx(1.022, abs=0.005) and s.field_deg[1] == pytest.approx(0.683, abs=0.005)
    u = _setup(50, {"name": "Mystery cam", "kind": "other", "pixel_um": 3.0})   # a custom camera, no sensor size
    assert u.note and "APS-C" in u.note and u.field_deg[0] > 20


def test_fit_ranks_by_size():
    ss = _setups(200, 800, 1250)
    # M 31 (3 deg): the 200 mm lens; the Mak needs a mosaic
    r = G.rank(T.resolve("M 31"), ss)
    assert r[0]["setup"].name == "200 mm" and "mosaic" in r[-1]["why"]
    # M 42 (~1.4 deg incl. its glow per OpenNGC): fits best at 800 mm? anything but the long Mak
    assert G.rank(T.resolve("M 42"), ss)[0]["setup"].name != "1250 mm"
    # a small planetary nebula: the longest focal length
    assert G.rank(T.resolve("M 57"), ss)[0]["setup"].name == "1250 mm"
    # Jupiter's 45" disc: more pixels with more focal length
    jr = G.rank(T.resolve("Jupiter"), ss, {"ang_diam": 45.0})
    assert jr[0]["setup"].name == "1250 mm" and jr[-1]["setup"].name == "200 mm"
    # a bright comet's tail wants the wide field, a faint one the telescope
    assert G.rank(T.resolve("C/2023 A3"), ss, {"magnitude": 2.5})[0]["setup"].name == "200 mm"
    assert G.rank(T.resolve("C/2023 A3"), ss, {"magnitude": 11})[0]["setup"].name == "1250 mm"


def test_gear_settings_checks(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"gear": {"use": ["nope"]}}))
    with pytest.raises(ValueError, match="don't exist"):
        load_config(bad)
    old = tmp_path / "old.json"                    # gear in settings: ignored (the gear file decides)
    old.write_text(json.dumps({"gear": {"setups": [{"name": "x", "camera": "Canon EOS 20D", "focal_mm": 50}],
                                        "source": "settings"}}))
    from astroplan.config import IGNORED
    s = load_config(old)
    assert "setups" not in s["gear"] and "old.json: gear.setups" in IGNORED
    assert [x.name for x in G.setups(s)] == ["Mak", "200 mm lens"]


# --------------------------------------------------------------------------- stand-in Horizons

def fake_table(start: dt.datetime, stop: dt.datetime, step_min: int, ra0=70.5, dec0=16.0, dra=0.2, ddec=2.0,
               mag=6.0, name="Test (C/2099 Z9)", diam=None) -> str:
    """A Horizons CSV observer table: a body moving dra, ddec degrees per day."""
    cols = " Date__(UT)__HR:MN:SS, , , R.A.___(ICRF), DEC____(ICRF), dRA*cosD,d(DEC)/dt,  T-mag, N-mag," \
           "                r,        rdot,             delta,     deldot,     S-O-T,/r,     S-T-O,  PsAng,  PsAMV,"
    if diam is not None:
        cols += " Ang-diam,"
    lines = [f"Target body name: {name}                 {{source: JPL#1}}", cols, "$$SOE"]
    t = start
    while t <= stop:
        f = (t - start).total_seconds() / 86400
        ra, dec = ra0 + dra * f, dec0 + ddec * f
        rate_ra, rate_dec = dra * 3600 / 24 * math.cos(math.radians(dec)), ddec * 3600 / 24
        ln = (f" {t:%Y-%b-%d %H:%M}:00.000, , , {ra:.5f}, {dec:.5f}, {rate_ra:.3f}, {rate_dec:.3f}, {mag}, 12.0, 1.2, 5.0, "
              f"0.40, 10.0, 110.0,/T, 40.0, 75.0, 250.0,")
        if diam is not None:
            ln += f" {diam},"
        lines.append(ln)
        t += dt.timedelta(minutes=step_min)
    lines.append("$$EOE")
    return "\n".join(lines)


def stand_in(bodies: dict):
    """A replacement for horizons._fetch: COMMAND -> kwargs of fake_table (None: 'not found')."""
    calls = []

    def fetch(params, timeout):
        cmd = params["COMMAND"].strip("'")
        calls.append(cmd)
        if cmd not in bodies:
            return None, "Horizons: no such object (stand-in)"
        start = dt.datetime.strptime(params["START_TIME"].strip("'"), "%Y-%m-%d %H:%M")
        stop = dt.datetime.strptime(params["STOP_TIME"].strip("'"), "%Y-%m-%d %H:%M")
        step = int(params["STEP_SIZE"].strip("'").split()[0])
        return fake_table(start, stop, step, **bodies[cmd]), None
    fetch.calls = calls
    return fetch


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m):
        self.msgs.append(m)

    warning = say = info


def _settings(**plan):
    s = load_config(None)
    s["site"].update(latitude=GREENWICH[0], longitude=GREENWICH[1], elevation_m=0, timezone="Europe/London")
    s["plan"]["check_planets"] = False
    s["plan"].update(plan)
    return s


def test_shared_gear_file(tmp_path, monkeypatch):
    from astrocore import gear as shared
    g = shared.empty()
    g["cameras"] = [shared.from_database("cameras", "Canon EOS 4000D")]
    g["optics"] = [shared.from_database("optics", "Orion StarMax 90mm Maksutov-Cassegrain"),
                   {"name": "200 mm lens", "kind": "lens", "focal_mm": 200}]
    g["accessories"] = [{"name": "Reducer", "kind": "reducer", "factor": 0.64}]
    g["mounts"] = [shared.from_database("mounts", "Fixed tripod (no tracking)")]
    g["setups"] = [{"name": "Mak", "camera": "Canon EOS 4000D", "optic": "Orion StarMax 90mm Maksutov-Cassegrain"},
                   {"name": "Mak reduced", "camera": "Canon EOS 4000D",
                    "optic": "Orion StarMax 90mm Maksutov-Cassegrain", "accessories": ["Reducer"]},
                   {"name": "Lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens",
                    "mount": "Fixed tripod (no tracking)"}]
    path = shared.save(g, tmp_path / "astro_gear.json")
    monkeypatch.setenv("ASTRO_GEAR", str(path))
    s = load_config(None, {"site": {"latitude": 51.48, "longitude": 0.0}})
    got = {x.name: x for x in G.setups(s)}
    assert set(got) == {"Mak", "Mak reduced", "Lens"}
    assert got["Mak reduced"].focal_mm == pytest.approx(800) and got["Mak reduced"].aperture_mm == 90
    assert got["Lens"].mount == "fixed" and got["Mak"].mount == "tracking"
    assert got["Mak"].pixel_um == pytest.approx(4.3) and got["Mak"].sensor_mm == (22.3, 14.9)
    s2 = load_config(None, {"gear": {"use": ["Lens"]}})
    assert [x.name for x in G.setups(s2)] == ["Lens"]
    with pytest.raises(ValueError, match="don't exist"):
        load_config(None, {"gear": {"use": ["Mak 1250 mm"]}})
    shared.save(shared.empty(), path)                     # no setups yet: plans can't rank, they say so
    with pytest.raises(G.NoGear, match="Gear tab"):
        G.setups(load_config(None, {}))
    from astroplan.cli import main
    assert main(["plan", "--target", "M 42", "--site", "51.48,0.0", "--out", str(tmp_path / "p")]) == 2


def test_comet_plan_end_to_end(tmp_path):
    """The plan cometproc's planner made, now from astroplan: same nights, exposures and warnings."""
    set_gear([("Mak", "Canon EOS 4000D", 1250, 90)])          # cometproc's one setup
    s = _settings()
    fetch = stand_in({"DES=C/2099 Z9;CAP;NOFRAG": {"ra0": 70.5, "dec0": 16.0}})
    out = tmp_path / "plan"
    res = plan.run_plan(T.resolve("C/2099 Z9"), dt.date(2023, 2, 15), 3, s, out, Rep(), fetch=fetch)
    assert res["status"] == "ok" and res["observable"] == 3 and res["kind"] == T.COMET
    txt = (out / "plan.txt").read_text(encoding="utf-8")
    assert "Aldebaran" in txt and "don't frame it by mistake" in txt
    # the sampling before shooting (astrocore.advisor): 0.71"/px against 3" seeing
    assert "Sampling with Mak: oversampled: 3.0\" seeing spans 4.2 px" in txt and "binning" in txt
    j = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert j["sampling"][0]["readout"].startswith("oversampled") and "reducer" in j["sampling"][0]["advice"]
    n0 = j["nights"][0]
    assert n0["alt"] > 50 and 150 < n0["az"] < 260
    assert n0["dark_from"][11:16] in ("19:20", "19:40") and n0["dark_to"][11:16] in ("05:20", "05:40")
    rate = math.hypot(0.2 * 150 * math.cos(math.radians(16)), 300) / 3600          # arcsec per second
    assert n0["max_exp_tracked_s"] == pytest.approx(1.5 / rate, rel=0.03)
    assert n0["max_exp_fixed_s"] < 0.2
    assert n0["neighbours"][0]["name"] == "Aldebaran" and n0["neighbours"][0]["sep_deg"] == pytest.approx(1.6, abs=0.15)
    assert (out / "best_night.png").exists() and (out / "field.png").exists()
    rows = (out / "plan.csv").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 4 and rows[1].startswith("2023-02-15,True")


def test_plan_needs_site(tmp_path):
    res = plan.run_plan(T.resolve("M 42"), dt.date(2023, 2, 15), 1, load_config(None), tmp_path, Rep())
    assert res["status"] == "no_site"


def test_deep_sky_plan_offline(tmp_path):
    """M 42 in February from Greenwich: up in the evening, no Horizons needed, gear compared."""
    s = _settings()
    set_gear([("Mak", "Canon EOS 4000D", 1250, 90), ("Mak + reducer", "Canon EOS 4000D", 800, 90),
              ("200 mm lens", "Canon EOS 4000D", 200, None)])

    def no_net(params, timeout):
        raise AssertionError("a deep-sky plan must not ask Horizons")
    res = plan.run_plan(T.resolve("M42"), dt.date(2023, 2, 15), 2, s, tmp_path, Rep(), fetch=no_net)
    assert res["status"] == "ok" and res["observable"] == 2
    j = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    n0 = j["nights"][0]
    assert 30 < n0["alt"] < 36 and 160 < n0["az"] < 200                 # culminates ~33 deg in the south
    assert n0["max_exp_tracked_s"] is None                              # inf -> null in strict JSON
    assert [g["name"] for g in j["gear"]][0] != "Mak"
    txt = (tmp_path / "plan.txt").read_text(encoding="utf-8")
    assert "Gear, best suited first" in txt and "fills" in txt and "deep sky" in txt


def test_planet_plan(tmp_path):
    s = _settings()
    fetch = stand_in({"599": {"ra0": 30.0, "dec0": 12.0, "dra": 0.05, "ddec": 0.02, "mag": -2.6,
                              "name": "Jupiter (599)", "diam": 46.0}})
    res = plan.run_plan(T.resolve("Jupiter"), dt.date(2023, 1, 10), 2, s, tmp_path, Rep(), fetch=fetch)
    assert res["status"] == "ok" and res["best_setup"] == "Mak"
    txt = (tmp_path / "plan.txt").read_text(encoding="utf-8")
    assert "46.0\" across" in txt and "px across" in txt and "civil dark" in txt
    assert fetch.calls == ["599"]


def test_unknown_body_reports_horizons_error(tmp_path):
    res = plan.run_plan(T.resolve("99942 Apophis"), dt.date(2023, 2, 15), 1, _settings(), tmp_path, Rep(),
                        fetch=stand_in({}))
    assert res["status"] == "ephemeris_failed" and "no such object" in res["error"]


# --------------------------------------------------------------------------- command line

def test_command_line(tmp_path, monkeypatch):
    from astroplan.cli import main
    set_gear([("Mak", "Canon EOS 4000D", 1250, 90), ("ASI 400", "ZWO ASI2600MC Pro", 400, 80)])
    monkeypatch.setattr(horizons, "_fetch", stand_in({"DES=C/2099 Z9;CAP;NOFRAG": {}}))
    lib = tmp_path / "lib"
    lib.mkdir()
    code = main(["plan", "--target", "C/2099 Z9", "--target", "M 45", "--start", "2023-02-15", "--days", "2",
                 "--site", "51.48,0.0", "--set", "site.timezone=Europe/London", "--set", "plan.check_planets=false",
                 "--root", str(lib), "--gear", "ASI 400"])
    assert code == 0
    plans = list((lib / "_processed" / "_plans" / "C2099 Z9").iterdir())
    assert len(plans) == 1 and plans[0].name.startswith("plan-2023-02-15_") and plans[0].name.endswith(f"_v{__import__('astroplan').__version__}")
    txt = (plans[0] / "plan.txt").read_text(encoding="utf-8")
    assert "ZWO ASI2600MC Pro, 400 mm, f/5.0: 1.94\"/px" in txt and "3.37 x 2.25 deg" in txt
    assert (plans[0] / "session.json").exists()
    assert len(list((lib / "_processed" / "_plans" / "M 45").iterdir())) == 1
    # again: a new folder, the first one kept
    assert main(["plan", "--target", "M 45", "--start", "2023-02-15", "--days", "1", "--site", "51.48,0.0",
                 "--root", str(lib)]) == 0
    assert len(list((lib / "_processed" / "_plans" / "M 45").iterdir())) == 2
    assert main(["plan", "--start", "2023-02-15", "--site", "51.48,0.0"]) == 2          # which target?
    assert main(["plan", "--target", "M 42", "--start", "2023-02-15", "--out", str(tmp_path / "x")]) == 2  # no site
    assert main(["plan", "--target", "M 42", "--site", "51.48,0.0", "--gear", "Nope"]) == 2   # not one of yours
    assert main(["run", "--root", str(lib), "--site", "51.48,0.0"]) == 1              # empty watch list


def test_run_watch_list_and_json_events(tmp_path, monkeypatch, capsys):
    from astroplan.cli import main
    monkeypatch.setattr(horizons, "_fetch", stand_in({}))
    cfg = tmp_path / "s.json"
    cfg.write_text(json.dumps({"site": {"latitude": 51.48, "longitude": 0.0, "timezone": "Europe/London"},
                               "plan": {"targets": ["M 42", "Nowhere-xyz 7!"], "check_planets": False, "days": 1}}))
    lib = tmp_path / "lib"
    lib.mkdir()
    code = main(["run", "--root", str(lib), "--config", str(cfg), "--start", "2023-02-15", "--json"])
    assert code == 4                                                   # one unknown target
    ev = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    kinds = [e["event"] for e in ev]
    assert kinds[0] == "run_start" and kinds[-1] == "run_done" and "error" in kinds
    st = next(e for e in ev if e["event"] == "session_start")
    assert st["session"].startswith("M 42") and Path(st["out"]).exists()
    sd = next(e for e in ev if e["event"] == "stage_done")
    assert any(p.endswith("field.png") for p in sd["outputs"]["images"])


def test_info_and_settings():
    from astroplan.cli import tool_info
    info = tool_info()
    assert info["tool"] == "astroplan" and info["stages"] == ["plan"] and info["review_points"] == []
    keys = {s["key"]: s for s in info["settings"]}
    assert "gear.use" in keys and "gear.setups" not in keys and "plan.targets" in keys
    assert keys["plan.darkness"]["choices"] == ["auto", "astronomical", "nautical", "civil"]
    assert all(s.get("help") for s in info["settings"]), [s["key"] for s in info["settings"] if not s.get("help")]
    json.dumps(info)


def test_site_from_the_shared_site_file(tmp_path, monkeypatch):
    """No site in astroplan's settings: the shared site file (AstroProc's Site tab) gives it;
    a site in the settings or on the command line still wins."""
    from astrocore import site as S
    p = S.save({"name": "Test", "latitude": 51.48, "longitude": 0.0, "elevation_m": 45, "timezone": "Europe/London"},
               tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    s = load_config(None)
    assert s["site"]["latitude"] == 51.48 and s["site"]["elevation_m"] == 45 and s["site"]["timezone"] == "Europe/London"
    own = load_config(None, {"site": {"latitude": 32.78, "longitude": -96.8}})
    assert own["site"]["latitude"] == 32.78 and own["site"]["timezone"] == "local"
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "none.json"))
    assert load_config(None)["site"]["latitude"] is None


def test_a_site_picked_for_the_run(tmp_path, monkeypatch):
    """--site-name: a saved site picked for this run wins over the lock; an unknown name says what there is."""
    from astrocore import site as S
    from astroplan.cli import build_parser, settings_from_args
    p = S.save_all([{"name": "Home", "latitude": 51.48, "longitude": 0.0},
                    {"name": "Dark", "latitude": 54.2, "longitude": -2.1, "elevation_m": 300}], "Home",
                   tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(p))
    assert load_config(None)["site"]["latitude"] == 51.48                        # the lock
    for cmd in ("plan", "sky", "frame", "eclipses", "shoot"):
        sub = [a for a in build_parser()._subparsers._group_actions[0].choices if a == cmd]
        assert sub, cmd
    args = build_parser().parse_args(["sky", "--site-name", "dark"])
    s = settings_from_args(args)
    assert s["site"]["latitude"] == 54.2 and s["site"]["elevation_m"] == 300
    with pytest.raises(ValueError, match="no saved site named 'Nowhere': the saved sites are Home, Dark"):
        settings_from_args(build_parser().parse_args(["sky", "--site-name", "Nowhere"]))


@pytest.mark.parametrize("command", ["plan", "run", "sky", "frame", "eclipses", "shoot"])
@pytest.mark.parametrize("site_option", ["--site", "--site-without-elevation", "--site-name"])
def test_site_cli_options_override_a_partial_config(tmp_path, monkeypatch, command, site_option):
    """Site options are valid even when the profile only contains unrelated settings."""
    from astrocore import site as S
    from astroplan.cli import build_parser, settings_from_args

    cfg = tmp_path / "partial.json"
    cfg.write_text(json.dumps({"plan": {"days": 5}}), encoding="utf-8")
    args_by_command = {
        "plan": ["--target", "M 42"],
        "run": ["--root", str(tmp_path)],
        "sky": [],
        "frame": ["--target", "M 42"],
        "eclipses": [],
        "shoot": ["--date", "2026-08-12"],
    }
    if site_option == "--site":
        site_args = ["--site", "51.48,0.0,45"]
        expected_elevation = 45
    elif site_option == "--site-without-elevation":
        site_args = ["--site", "51.48,0.0"]
        expected_elevation = 0
    else:
        site_file = S.save_all([
            {"name": "Test A", "latitude": 51.48, "longitude": 0.0, "elevation_m": 10},
            {"name": "Test B", "latitude": 51.48, "longitude": 0.0, "elevation_m": 20},
        ], "Test A", tmp_path / "astro_site.json")
        monkeypatch.setenv("ASTRO_SITE", str(site_file))
        site_args = ["--site-name", "Test B"]
        expected_elevation = 20

    args = build_parser().parse_args([command, *args_by_command[command], *site_args, "--config", str(cfg)])
    settings = settings_from_args(args)

    assert settings["site"]["latitude"] == 51.48
    assert settings["site"]["longitude"] == 0.0
    assert settings["site"]["elevation_m"] == expected_elevation
    assert settings["plan"]["days"] == 5


def test_cli_override_precedence_with_valid_site_settings(tmp_path, monkeypatch):
    from astrocore import site as S
    from astroplan.cli import build_parser, settings_from_args

    cfg = tmp_path / "profile.json"
    cfg.write_text(json.dumps({
        "site": {"latitude": 40.0, "longitude": -75.0, "elevation_m": 65, "timezone": "UTC"},
        "plan": {"days": 5, "check_planets": True},
    }), encoding="utf-8")
    site_file = S.save_all([
        {"name": "Test B", "latitude": 51.48, "longitude": 0.0, "elevation_m": 20},
    ], "Test B", tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(site_file))

    args = build_parser().parse_args([
        "sky", "--config", str(cfg), "--site", "51.48,0.0",
        "--set", "plan.days=0", "--set", "plan.check_planets=false",
    ])
    settings = settings_from_args(args)
    assert settings["site"]["latitude"] == 51.48 and settings["site"]["longitude"] == 0.0
    assert settings["plan"]["days"] == 0 and settings["plan"]["check_planets"] is False

    named = build_parser().parse_args(["sky", "--config", str(cfg), "--site-name", "Test B"])
    settings = settings_from_args(named)
    assert settings["site"]["latitude"] == 51.48 and settings["site"]["longitude"] == 0.0
    assert settings["site"]["elevation_m"] == 20


def test_site_cli_beats_a_saved_site_name_in_the_config(tmp_path, monkeypatch):
    """#61: --site coordinates win over a site.name that came from the settings file, so
    fill() plans for the typed coordinates instead of silently switching to the saved site."""
    from astrocore import site as S
    from astroplan.cli import build_parser, settings_from_args

    S.save({"name": "Dark-sky site (example)", "latitude": 54.2, "longitude": -2.1,
            "elevation_m": 300, "timezone": "Europe/London"}, tmp_path / "astro_site.json")
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "astro_site.json"))
    cfg = tmp_path / "dark.json"
    cfg.write_text(json.dumps({"site": {"name": "Dark-sky site (example)"}}), encoding="utf-8")

    args = build_parser().parse_args(["sky", "--config", str(cfg), "--site", "40.71,-74.01,10"])
    settings = settings_from_args(args)
    assert settings["site"]["latitude"] == 40.71
    assert settings["site"]["longitude"] == -74.01
    assert settings["site"]["elevation_m"] == 10

    # --site-name still picks the saved site, and an unknown name still says so
    named = build_parser().parse_args(["sky", "--config", str(cfg), "--site-name", "dark-sky site (example)"])
    s = settings_from_args(named)
    assert s["site"]["latitude"] == 54.2 and s["site"]["longitude"] == -2.1
    with pytest.raises(ValueError, match="no saved site named 'Nowhere'"):
        settings_from_args(build_parser().parse_args(["sky", "--site-name", "Nowhere"]))


def test_config_and_cli_unknown_settings_still_fail(tmp_path):
    from astroplan.config import load_config

    bad_config = tmp_path / "unknown.json"
    bad_config.write_text(json.dumps({"unrecognized": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown setting 'unrecognized'"):
        load_config(bad_config, {"site": {"latitude": 51.48, "longitude": 0.0}})

    partial = tmp_path / "partial.json"
    partial.write_text(json.dumps({"plan": {"days": 5}}), encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown setting 'unrecognized'"):
        load_config(partial, {"unrecognized": {"setting": True}})
