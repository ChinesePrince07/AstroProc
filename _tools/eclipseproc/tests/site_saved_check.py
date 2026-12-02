"""Several saved sites (astrocore.site) with the frames' GPS: eclipseproc picks the one they were shot at.

A synthetic annular eclipse (Albuquerque) whose camera recorded GPS, and a shared site file holding
Home (Greenwich, listed first) and Trip (a few km from the frames' GPS):
  - nothing locked: the GPS matches Trip, by name, with no warning;
  - Home locked: Home is used, and the warning says it is locked;
  - the saved sites are all far from the GPS: the first (Home) is used, and the warning says none is near;
  - a site given in the run's own settings is left alone (the saved sites are not consulted).

Run from the eclipseproc folder:  python tests/site_saved_check.py
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401
import _spawn  # noqa: E402
from eclipse_sim import Sim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from astrocore import site as S  # noqa: E402

ALBQ = {"lat": 35.09168, "lon": -106.65566, "h": 1520.0}
HOME = {"name": "Home", "latitude": 51.48, "longitude": 0.0, "elevation_m": 0.0}
TRIP = {"name": "Trip", "latitude": 35.12, "longitude": -106.62, "elevation_m": 1500.0, "timezone": "America/Denver"}
FAR = {"name": "Far", "latitude": -33.9, "longitude": 151.2}


def run_inventory(lib: Path, extra: list[str]) -> tuple[list[dict], dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(["inventory", "--root", str(lib), "--json", "--workers", "2"] + extra)
    ev = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    assert code == 0, [e for e in ev if e["event"] == "error"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    return ev, json.loads((out / "session.json").read_text()).get("site")


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        sim = Sim(dt.date(2023, 10, 14), ALBQ["lat"], ALBQ["lon"], ALBQ["h"], utc_offset_h=-6.0)
        lib = td / "Astrophotography"
        sim.shoot(lib / "Annular Eclipse 2023-10-14", burst_every_s=1500, contact_span_s=6.0, centre_every_s=40.0)
        for f in sim.files.values():
            f["exif"]["gps"] = dict(ALBQ)
        sim.install()
        os.environ["ASTRO_SITE"] = str(td / "astro_site.json")

        def warnings(ev):
            return [e["message"] for e in ev if e["event"] == "message" and e.get("level") == "warning"
                    and "GPS puts them" in e["message"]]

        S.save_all([HOME, TRIP])
        ev, info = run_inventory(lib, [])
        assert info["from"] == "saved site: Trip" and info["name"] == "Trip", info
        assert abs(info["lat"] - 35.12) < 1e-6 and not warnings(ev), (info, warnings(ev))
        print("unlocked: the GPS matches the saved site Trip, no warning")

        S.save_all([HOME, TRIP], locked="Home")
        ev, info = run_inventory(lib, [])
        w = warnings(ev)
        assert info["from"] == "settings" and abs(info["lat"] - 51.48) < 1e-6, info
        assert w and "is locked" in w[0], w
        print("Home locked: Home is used;", w[0][-80:])

        S.save_all([HOME, FAR])
        ev, info = run_inventory(lib, [])
        w = warnings(ev)
        assert info["from"] == "settings" and abs(info["lat"] - 51.48) < 1e-6, info
        assert w and "none of your saved sites" in w[0], w
        print("no saved site near: the first is used;", w[0][-90:])

        S.save_all([HOME, TRIP], locked="Home")
        ev, info = run_inventory(lib, ["--site-name", "Trip"])        # a site picked for the run beats the lock
        assert info["from"] == "settings" and abs(info["lat"] - 35.12) < 1e-6 and not warnings(ev), (info, warnings(ev))
        print("--site-name Trip: the pick wins over the lock (and no GPS matching)")

        S.save_all([HOME, TRIP])
        own = ["--set", "general.site_lat=40.0", "--set", "general.site_lon=-100.0"]
        ev, info = run_inventory(lib, own)
        assert info["from"] == "settings" and info["lat"] == 40.0 and "none of your" not in " ".join(warnings(ev)), info
        print("a site in the run's own settings is left alone")
    print("saved sites check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
