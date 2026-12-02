"""The shared site file (astrocore.site): reading, checking, writing, and filling a tool's settings."""
import json

import pytest

from astrocore import site as S

HOME = {"name": "Test site", "latitude": 51.48, "longitude": 0.0, "elevation_m": 45, "timezone": "Europe/London"}


@pytest.fixture
def path(tmp_path, monkeypatch):
    p = tmp_path / "astro_site.json"
    monkeypatch.setenv("ASTRO_SITE", str(p))
    return p


def test_default_path(monkeypatch, tmp_path):
    monkeypatch.delenv("ASTRO_SITE", raising=False)
    assert S.default_path().name == "astro_site.json"
    assert S.default_path().parent == S.Path(S.__file__).resolve().parents[2]       # the tools folder
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "x.json"))
    assert S.default_path() == tmp_path / "x.json"


def test_no_file_is_no_site(path):
    assert not path.exists()
    assert S.load() == S.empty() and S.get() is None
    sec = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local"}
    assert S.fill(sec) is None and sec["latitude"] is None


def test_save_and_load(path):
    p = S.save(HOME)
    assert p == path
    s = S.load()
    assert s["latitude"] == 51.48 and s["longitude"] == 0.0 and s["elevation_m"] == 45.0
    assert s["name"] == "Test site" and s["timezone"] == "Europe/London" and s["version"] == S.VERSION
    assert S.get() == s
    assert "51.4800, 0.0000, 45 m, Europe/London" in S.describe(s) and S.describe(None) == "no site set"
    assert not list(path.parent.glob(".astro_site_*"))                  # the temporary file is gone


def test_text_numbers_and_blanks(path):
    s = S.normalise({"latitude": " 32.78 ", "longitude": "-96.8", "elevation_m": "", "timezone": ""})
    assert s["latitude"] == 32.78 and s["longitude"] == -96.8 and s["elevation_m"] == 0.0
    assert s["timezone"] == "local" and s["name"] == ""
    with pytest.raises(ValueError):
        S.normalise({"latitude": "north", "longitude": 0})
    with pytest.raises(ValueError):
        S.normalise({"latitude": float("nan"), "longitude": 0})


@pytest.mark.parametrize("bad, words", [
    ({"latitude": 51.0, "longitude": None}, "go together"),
    ({"latitude": 91.0, "longitude": 0.0}, "latitude 91"),
    ({"latitude": 0.0, "longitude": -181.0}, "longitude -181"),
    ({"latitude": 0.0, "longitude": 0.0, "elevation_m": 12000}, "elevation"),
])
def test_checked(path, bad, words):
    assert any(words in p for p in S.validate(S.normalise(bad)))
    with pytest.raises(ValueError, match=words):
        S.save(bad)
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match=words):
        S.load()


def test_broken_file_says_so(path):
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="astro_site.json"):
        S.get()
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError, match="not a site file"):
        S.load()


def test_an_empty_site_is_no_site(path):
    S.save({"name": "nowhere yet"})
    assert S.get() is None


def test_fill_cometproc_and_astroplan_keys(path):
    S.save(HOME)
    sec = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local", "clock_offset_s": 0.0}
    assert S.fill(sec)["name"] == "Test site"
    assert sec == {"latitude": 51.48, "longitude": 0.0, "elevation_m": 45.0, "timezone": "Europe/London",
                   "clock_offset_s": 0.0}


def test_fill_keeps_a_tools_own_site_and_zone(path):
    S.save(HOME)
    own = {"latitude": 32.78, "longitude": -96.8, "elevation_m": 131.0, "timezone": "local"}
    assert S.fill(own) is None and own["latitude"] == 32.78 and own["timezone"] == "local"
    zone = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "America/Chicago"}
    S.fill(zone)
    assert zone["latitude"] == 51.48 and zone["timezone"] == "America/Chicago"    # its own zone stays


def test_fill_other_key_names(path):
    S.save(dict(HOME, timezone="local"))
    ecl = {"site_lat": None, "site_lon": None, "site_height_m": 0.0, "timezone": None}
    S.fill(ecl, lat="site_lat", lon="site_lon", h="site_height_m", tz="timezone")
    assert ecl == {"site_lat": 51.48, "site_lon": 0.0, "site_height_m": 45.0, "timezone": None}   # "local": not copied
    sol = {"site_lat": None, "site_lon": None, "site_h": 0.0}
    S.fill(sol, lat="site_lat", lon="site_lon", h="site_h", tz=None)
    assert sol == {"site_lat": 51.48, "site_lon": 0.0, "site_h": 45.0}


def test_the_example_file_is_a_valid_site():
    ex = S.Path(S.__file__).resolve().parents[2] / S.EXAMPLE_NAME
    s = S.load(ex)
    assert s["latitude"] is not None and s["longitude"] is not None and not S.validate(s)


# ---------------------------------------------------------------- several sites
HOME2 = {"name": "Home", "latitude": -35.28, "longitude": 149.13, "elevation_m": 580, "timezone": "Australia/Sydney"}
TRIP = {"name": "Atacama", "latitude": -24.63, "longitude": -70.40, "elevation_m": 2600}
DARK = {"name": "Dark sky", "latitude": -32.38, "longitude": 20.81}


def test_several_sites_round_trip_and_default(path):
    S.save_all([HOME2, TRIP, DARK])
    d = S.load_all()
    assert [s["name"] for s in d["sites"]] == ["Home", "Atacama", "Dark sky"] and d["locked"] is None
    assert json.loads(path.read_text())["version"] == 2
    assert S.load()["name"] == "Home" and S.get()["name"] == "Home"        # no lock: the first
    S.save_all([HOME2, TRIP, DARK], locked="Atacama")
    assert S.load_all()["locked"] == "Atacama" and S.load()["name"] == "Atacama"
    sec = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local"}
    assert S.fill(sec)["name"] == "Atacama" and sec["latitude"] == -24.63          # tools get the locked site


def test_a_version_1_file_is_one_unlocked_site(path):
    path.write_text(json.dumps({"version": 1, **HOME}))
    d = S.load_all()
    assert len(d["sites"]) == 1 and d["locked"] is None and d["sites"][0]["name"] == "Test site"
    assert S.load()["latitude"] == 51.48


def test_several_sites_are_checked(path):
    for sites, locked, words in [([HOME2, dict(TRIP, name="Home")], None, "different"),
                                 ([HOME2, dict(TRIP, name="")], None, "needs a name"),
                                 ([HOME2, {"name": "No position"}], None, "latitude and longitude"),
                                 ([HOME2, TRIP], "Nowhere", "locked site"),
                                 ([HOME2, dict(TRIP, latitude=95)], None, "outside -90 to 90")]:
        with pytest.raises(ValueError, match=words):
            S.save_all(sites, locked)
    assert not path.exists()


def test_choose_locked_matched_default(path):
    d = {"sites": [S.normalise(x) for x in (HOME2, TRIP, DARK)], "locked": None}
    s, how, km = S.choose(d, -24.64, -70.42)                       # frames shot near the Atacama site
    assert (s["name"], how) == ("Atacama", "matched") and km < 5
    s, how, km = S.choose(d, 10.0, 10.0)                          # nowhere near any: the first, with the distance
    assert (s["name"], how) == ("Home", "default") and km > 1000
    assert S.choose(d)[:2] == (d["sites"][0], "default")           # no GPS: the first
    assert S.choose(dict(d, locked="Dark sky"), -24.64, -70.42)[:2] == (d["sites"][2], "locked")   # the lock wins over GPS
    assert S.choose({"sites": [S.empty()], "locked": None}, 1.0, 1.0) == (None, "none", None)


def test_the_distance_is_great_circle():
    assert 111.0 < S.distance_km(0, 0, 0, 1) < 111.4
    assert S.distance_km(10, 20, 10, 20) == 0


def test_a_named_site_wins_over_the_lock_and_the_sections_own_site(path):
    S.save_all([HOME2, TRIP, DARK], locked="Home")
    sec = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local"}
    assert S.fill(sec, name=" atacama ")["name"] == "Atacama" and sec["latitude"] == -24.63     # case-blind
    own = {"latitude": 10.0, "longitude": 20.0, "elevation_m": 0.0, "timezone": "local"}
    assert S.fill(own, name="Dark sky")["name"] == "Dark sky" and own["latitude"] == -32.38      # the pick wins
    sol = {"site_lat": None, "site_lon": None, "site_h": 0.0}
    S.fill(sol, lat="site_lat", lon="site_lon", h="site_h", tz=None, name="Atacama")
    assert sol == {"site_lat": -24.63, "site_lon": -70.40, "site_h": 2600.0}
    tzs = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local"}
    S.fill(tzs, name="Home")
    assert tzs["timezone"] == "Australia/Sydney"
    with pytest.raises(ValueError, match="no saved site named 'Nowhere': the saved sites are Home, Atacama, Dark sky"):
        S.fill(dict(sec), name="Nowhere")
    blank = {"latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local"}
    assert S.fill(blank, name="")["name"] == "Home"                                            # blank = automatic (the lock)
