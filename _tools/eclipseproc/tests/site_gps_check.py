"""The observing site from the frames' own GPS (general.site_from_gps).

* EXIF: a JPEG written with GPS tags (south and west, height below and above sea level) is read
  by the real `frames.read_exif` (exifread), and a file without GPS gives none.
* A synthetic annular eclipse (Albuquerque, 2023-10-14) whose camera recorded GPS:
  - no site in the settings: the GPS gives it (session.json "site" from "EXIF GPS", and the
    inventory works the Moon's size out from the site, not from Earth's centre);
  - a site set far away (Greenwich: a trip to the eclipse with the home site in the
    settings): the settings' site is used and the run warns, giving the distance;
  - general.site_from_gps = prefer: the GPS wins;
  - off: the GPS is ignored (no site at all here).

Run from the repository root:  python tests/site_gps_check.py
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipse_sim import Sim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from eclipseproc import frames as F  # noqa: E402
from eclipseproc.site import distance_km  # noqa: E402

ALBQ = {"lat": 35.09168, "lon": -106.65566, "h": 1520.0}
HOME = {"lat": 51.48, "lon": 0.0, "h": 0.0}


def check_exif(td: Path) -> None:
    from PIL import Image
    read = F.read_exif                                  # the real reader (before the sim's stand-ins)
    for name, (lat, lon, h) in {"south_west.jpg": (-33.8568, -70.6483, -12.0),
                                 "north_east.jpg": (64.1466, 21.9426, 35.5)}.items():
        img = Image.new("RGB", (16, 16), (40, 40, 40))
        ex = Image.Exif()
        ex.get_ifd(0x8769)[0x9003] = "2023:10:14 10:30:00"            # DateTimeOriginal

        def dms(v):
            v = abs(v)
            d, m = int(v), int((v - int(v)) * 60)
            return (float(d), float(m), round((v - d - m / 60) * 3600, 4))
        ex.get_ifd(0x8825).update({1: "S" if lat < 0 else "N", 2: dms(lat), 3: "W" if lon < 0 else "E",
                                   4: dms(lon), 5: 1 if h < 0 else 0, 6: abs(h)})
        img.save(td / name, exif=ex)
        g = read(td / name).get("gps")
        assert g and abs(g["lat"] - lat) < 1e-4 and abs(g["lon"] - lon) < 1e-4 and abs(g["h"] - h) < 0.1, (name, g)
    Image.new("RGB", (16, 16)).save(td / "no_gps.jpg")
    assert "gps" not in read(td / "no_gps.jpg")
    d = distance_km(HOME, ALBQ)
    assert 7500 < d < 8300, d
    print(f"EXIF GPS read from real tags (south/west, below sea level, north/east); Greenwich to "
          f"Albuquerque {d:,.0f} km")


def run_inventory(lib: Path, extra: list[str]) -> tuple[list[dict], Path]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(["inventory", "--root", str(lib), "--json", "--workers", "2"] + extra)
    ev = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    assert code == 0, [e for e in ev if e["event"] == "error"]
    return ev, Path(next(e for e in ev if e["event"] == "session_start")["out"])


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        check_exif(td)
        sim = Sim(dt.date(2023, 10, 14), ALBQ["lat"], ALBQ["lon"], ALBQ["h"], utc_offset_h=-6.0)
        lib = td / "Astrophotography"
        sim.shoot(lib / "Annular Eclipse 2023-10-14", burst_every_s=1500, contact_span_s=6.0, centre_every_s=40.0)
        for f in sim.files.values():                     # the camera recorded where it was
            f["exif"]["gps"] = dict(ALBQ)
        sim.install()

        site = lambda s: ["--set", f"general.site_lat={s['lat']}", "--set", f"general.site_lon={s['lon']}",  # noqa: E731
                          "--set", f"general.site_height_m={s['h']}"]
        cases = [("no site set", [], "EXIF GPS", ALBQ, False),
                 ("home site set, auto", site(HOME), "settings", HOME, True),
                 ("home site set, prefer", site(HOME) + ["--set", "general.site_from_gps=prefer"], "EXIF GPS",
                  ALBQ, True),
                 ("no site, off", ["--set", "general.site_from_gps=off"], None, None, False)]
        for label, extra, src, want, warned in cases:
            ev, out = run_inventory(lib, extra)
            info = json.loads((out / "session.json").read_text()).get("site")
            ps = json.loads((out / "summary.json").read_text())["plate_scale"]
            warns = [e["message"] for e in ev if e["event"] == "message" and e.get("level") == "warning"
                     and "GPS puts them" in e["message"]]
            print(f"{label}: site {info and (round(info['lat'], 4), round(info['lon'], 4), info['from'])}; "
                  f"Moon size {ps.get('apparent_radius_from')}; {warns[0][:90] + '...' if warns else 'no warning'}")
            if src is None:
                assert info is None and "geocentric" in ps["apparent_radius_from"], (info, ps)
            else:
                assert info["from"] == src and abs(info["lat"] - want["lat"]) < 1e-4 \
                    and abs(info["lon"] - want["lon"]) < 1e-4, info
                assert "from the site" in ps["apparent_radius_from"], ps
            assert bool(warns) == warned, warns
            if warned:
                assert f"{distance_km(HOME, ALBQ):,.0f} km from the site in the settings" in warns[0], warns
    print("site from GPS check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
