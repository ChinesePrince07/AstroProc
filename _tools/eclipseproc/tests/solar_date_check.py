"""Solar eclipse sessions found by their frames' dates, not only by "eclipse" in the folder name.

A synthetic library around the annular eclipse of 2023-10-14 (Albuquerque, eclipse_sim.py):

  Annular Eclipse 2023-10-14\\          found by its name, as before (and not a second time by date)
  Sun\\2023-10-14\\lights, darks, flats  found by date: "Sun" in the path, frames in part folders
  Backyard\\2023-10-14\\                 found by date and because the frames show the Sun
  Family\\Zoo\\                          daylight photos taken during the eclipse: not a session
  M31 - Andromeda Galaxy\\2023-10-14\\   that night's deep-sky frames: not a session
  Sun\\2023-10-20\\                      the Sun a week later: no eclipse, not a session

Also: the eclipse finder (`ephem.solar_eclipse`) on known eclipse days and new Moons without one;
`shows_the_sun` on partial, annular, daylight and night frames; `general.solar_by_date` off;
`--root` pointing at a date-found folder itself; and an inventory of the Backyard folder
(results under "Solar Eclipse", the type annular).

Run from the repository root:  python tests/solar_date_check.py
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipse_sim import BLACK, CFA, WHITE, Sim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from eclipseproc import frames as F  # noqa: E402
from eclipseproc import sessions as S  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

ALBQ = (35.09168, -106.65566, 1520.0)
DECOYS: dict = {}       # name -> {"kind": "day"|"night", "exif": ...}
SIM: Sim | None = None


# ----------------------------------------------------------------- readers: the sim, or a decoy

def _decoy_lum(name: str) -> np.ndarray:
    d = DECOYS[name]
    rng = np.random.default_rng(_spawn.seed_of(name))
    H, W = SIM.H // 2, SIM.W // 2
    if d["kind"] == "day":                      # a daylight scene: bright all over, some structure
        yy, xx = np.mgrid[0:H, 0:W]
        img = 0.45 + 0.2 * np.sin(xx / 37.0) * np.cos(yy / 23.0) + rng.normal(0, 0.03, (H, W))
    else:                                       # a night sky: dark, a few stars
        img = 0.004 + rng.normal(0, 0.002, (H, W))
        ys, xs = rng.integers(0, H, 60), rng.integers(0, W, 60)
        img[ys, xs] = rng.uniform(0.2, 1.0, 60)
    return np.clip(img, 0, 1).astype(np.float32)


def read_mosaic(path):
    name = Path(path).name
    if name not in DECOYS:
        return SIM.mosaic(path)
    lum = _decoy_lum(name)
    img = BLACK + (WHITE - BLACK) * np.kron(lum, np.ones((2, 2), np.float32))
    return img.astype(np.float32), {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA, "shape": img.shape}


def read_exif(path):
    name = Path(path).name
    return dict(DECOYS[name]["exif"]) if name in DECOYS else SIM.exif(path)


def load_superpixel(path):
    name = Path(path).name
    if name not in DECOYS:
        return SIM.superpixel(path)
    lum = _decoy_lum(name)
    return lum, lum >= 0.98, {"width": SIM.W, "height": SIM.H, "black": BLACK, "clip": WHITE}


def decoy(folder: Path, kind: str, cam_time: dt.datetime, exposure: float, n: int, prefix: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        name = f"{prefix}_{i:03d}.CR2"
        t = cam_time + dt.timedelta(seconds=40 * i)
        DECOYS[name] = {"kind": kind, "exif": {"timestamp": t.isoformat(timespec="milliseconds"),
                                               "exposure_s": exposure, "iso": 100, "camera": "Canon EOS 4000D"}}
        (folder / name).write_bytes(b"")


def place(sim: Sim, folder: Path, split: bool) -> None:
    """The sim's frames (empty files, pixels from the sim) in a folder; split: lights in lights\\."""
    for name, f in sim.files.items():
        if name.startswith("WK"):              # the Sun a week later goes in its own folder
            continue
        sub = {"flat": "flats", "dark": "darks", "bias": "bias"}.get(f["kind"], "lights" if split else "")
        (folder / sub).mkdir(parents=True, exist_ok=True)
        (folder / sub / name).write_bytes(b"")


# ----------------------------------------------------------------- checks

def check_finder() -> None:
    U = dt.timezone.utc
    yes = [(2024, 4, 8), (2023, 10, 14), (2017, 8, 21), (2026, 8, 12), (2025, 3, 29), (2024, 10, 2)]
    no = [(2024, 4, 20), (2024, 3, 10), (2025, 4, 27), (2023, 10, 28)]
    for d in yes + no:
        e = ephem.solar_eclipse(dt.datetime(*d, tzinfo=U) - dt.timedelta(hours=6), hours=36)
        assert (e["type"] is not None) == (d in yes), (d, e)
    e = ephem.solar_eclipse(dt.datetime(2024, 4, 8, tzinfo=U), hours=24)
    assert abs((e["max"] - dt.datetime(2024, 4, 8, 18, 17, 16, tzinfo=U)).total_seconds()) < 120, e["max"]
    # a camera time on the eclipse day, in any time zone, finds it; a week later doesn't
    for cam in (dt.datetime(2024, 4, 8, 15, 20), dt.datetime(2024, 4, 9, 3, 0), dt.datetime(2024, 4, 8, 1, 30)):
        assert S.solar_eclipse_at(cam), cam
    assert S.solar_eclipse_at(dt.datetime(2024, 4, 15, 15, 0)) is None
    print(f"eclipse finder: {len(yes)} eclipse days found, {len(no)} new Moons without one rejected; "
          f"2024-04-08 greatest at {e['max']:%H:%M} UTC")


def main() -> None:
    global SIM
    check_finder()
    sim = Sim(dt.date(2023, 10, 14), *ALBQ, utc_offset_h=-6.0)
    SIM = sim
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / "Astrophotography"
        tmp = Path(td) / "shoot"
        sim.shoot(tmp, burst_every_s=1500, contact_span_s=6.0, centre_every_s=40.0)
        n_ecl = sum(1 for f in sim.files.values() if f["kind"] == "light")
        # the Sun a week later (in a folder that says "Sun": only the date can rule it out)
        week = sim.lc["max"] + dt.timedelta(days=6)
        for i in range(12):
            name = sim.add(tmp, "light", week + dt.timedelta(seconds=30 * i), 1 / 1000)
            sim.files["WK" + name] = sim.files.pop(name)
            (tmp / name).rename(tmp / ("WK" + name))
        place(sim, lib / "Annular Eclipse 2023-10-14", split=False)
        place(sim, lib / "Sun" / "2023-10-14", split=True)
        place(sim, lib / "Backyard" / "2023-10-14", split=False)
        later = lib / "Sun" / "2023-10-20"
        later.mkdir(parents=True)
        for name in sim.files:
            if name.startswith("WK"):
                (later / name).write_bytes(b"")
        c2 = (sim.lc["C2"] - dt.timedelta(hours=6)).replace(tzinfo=None)      # camera clock (MDT-ish)
        decoy(lib / "Family" / "Zoo", "day", c2 - dt.timedelta(minutes=20), 1 / 250, 14, "DSC")
        decoy(lib / "M31 - Andromeda Galaxy" / "2023-10-14", "night", c2 + dt.timedelta(hours=8), 30.0, 14, "M31")
        F.read_mosaic, F.read_exif, F.load_superpixel = read_mosaic, read_exif, load_superpixel
        me = sys.modules[__name__]
        _spawn.share((me, "DECOYS"), (me, "SIM"))
        print(f"library: {n_ecl} eclipse frames in 3 folders, 12 Sun frames a week later, "
              f"{len(DECOYS)} decoy frames")

        # the Sun in the pixels
        ecl = sorted((n for n, f in sim.files.items() if f["kind"] == "light" and not n.startswith("WK")),
                     key=lambda n: sim.files[n]["t"])
        part = ecl[len(ecl) // 6]
        ann = min(ecl, key=lambda n: abs((sim.files[n]["t"] - sim.lc["max"]).total_seconds()))
        day, night = next(n for n in DECOYS if n.startswith("DSC")), next(n for n in DECOYS if n.startswith("M31"))
        got = {k: S.shows_the_sun(Path(n)) for k, n in (("partial", part), ("annular", ann), ("daylight", day),
                                                          ("night sky", night))}
        print("shows the Sun:", got)
        assert got == {"partial": True, "annular": True, "daylight": False, "night sky": False}, got

        settings = load_config()
        _lib, sess = S.resolve_sessions(lib, settings)
        found = sorted((str(s.source.relative_to(lib)).replace("\\", "/"), s.kind) for s in sess)
        print("sessions:", found)
        assert found == [("Annular Eclipse 2023-10-14", "solar"), ("Backyard/2023-10-14", "solar"),
                         ("Sun/2023-10-14", "solar")], found
        outs = sorted(s.out.relative_to(lib).as_posix() for s in sess)
        assert all(o.startswith("_processed/Solar Eclipse/2023-10-14 - ") for o in outs), outs

        off = load_config(overrides={"general": {"solar_by_date": False}})
        _lib, sess = S.resolve_sessions(lib, off)
        assert [s.source.name for s in sess] == ["Annular Eclipse 2023-10-14"], [s.source for s in sess]

        root = lib / "Backyard" / "2023-10-14"
        lib2, sess = S.resolve_sessions(root, settings)
        assert [s.source for s in sess] == [root] and lib2 == root.parent, (lib2, [s.source for s in sess])
        print("solar_by_date off: only the folder named 'eclipse'; --root at a date-found folder: that folder")

        # an inventory of the Backyard folder: a solar session, the type from the frames
        site = ["--set", f"general.site_lat={ALBQ[0]}", "--set", f"general.site_lon={ALBQ[1]}",
                "--set", f"general.site_height_m={ALBQ[2]}"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(["inventory", "--root", str(lib / "Backyard"), "--json", "--workers", "2"] + site)
        ev = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
        assert code == 0, [e for e in ev if e["event"] == "error"]
        start = next(e for e in ev if e["event"] == "run_start")
        assert [(s["name"], s["kind"]) for s in start["sessions"]] == [("2023-10-14", "solar")], start["sessions"]
        out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
        inv = next(e for e in ev if e["event"] == "stage_done")["summary"]
        print(f"inventory: {out.relative_to(lib).as_posix()}, type {inv['eclipse_type']}, {inv['counts']}")
        assert out.parent.name == "Solar Eclipse" and inv["eclipse_type"] == "annular", (out, inv)
    print("solar date check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
