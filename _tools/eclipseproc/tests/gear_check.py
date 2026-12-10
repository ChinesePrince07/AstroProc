"""The gear from the shared gear file, and the gear check (`--gear-setup`, `--gear-confirmed`).

A test gear file (never the one on this computer) with a 4000D, a 20D, a telescope whose focal
length makes the simulated Moon exactly the size it is in the frames, a 0.64x reducer, a 200 mm
lens and a 70-300 mm zoom.

Solar (a synthetic annular eclipse, Albuquerque 2023-10-14):
  * auto: the camera's locked setup; the Moon's radius during annularity against the ephemeris
    gives the telescope's focal length (within 2 %); no pause;
  * the reducer setup chosen: paused after the inventory (exit 3) with the implied focal length and
    the exact command to continue (--from calibrate, the setup, --gear-confirmed);
  * EXIF checks: lens setup with no lens focal length, a different camera, a missing setup name,
    a lens focal length on a telescope setup, a zoom range, frames no setup matches;
  * no gear file: runs, says so, the scale still measured (pixel size from the built-in list);
  * an old settings file with camera.pixel_um and inventory.moon_sd_arcmin: ignored, with warnings.

Lunar (a short synthetic total lunar eclipse, 2022-05-16):
  * the reducer setup chosen: EXIF fine, paused after stage 3 (the Moon's radius found there);
  * continuing with --gear-confirmed goes on in the same folder (composite, timelapse), and
    running the same command again skips the finished session.

Run from the repository root:  python tests/gear_check.py
"""
from __future__ import annotations

import contextlib
import csv
import datetime as dt
import io
import json
import math
import os
import shlex
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipseproc import cli, gearcheck  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402

ALBQ = dict(lat=35.09168, lon=-106.65566, h=1520.0)
DALLAS = (32.7767, -96.7970, 131.0)
PIXEL = 4.3


def run_cli(argv) -> tuple[int, list[dict]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]


def gear_file(path: Path, scope_mm: float) -> Path:
    g = {"version": 1,
         "cameras": [{"name": "Canon EOS 4000D", "exif": ["Canon EOS 4000D"], "pixel_um": PIXEL,
                      "pixels": [5184, 3456], "sensor_mm": [22.3, 14.9]},
                     {"name": "Canon EOS 20D", "exif": ["Canon EOS 20D"], "pixel_um": 6.42,
                      "pixels": [3504, 2336], "sensor_mm": [22.5, 15.0]}],
         "optics": [{"name": "Test scope", "kind": "telescope", "focal_mm": round(scope_mm, 1), "aperture_mm": 60},
                    {"name": "200 mm lens", "kind": "lens", "focal_mm": 200},
                    {"name": "Zoom", "kind": "lens", "focal_mm": 300, "focal_min_mm": 70, "focal_max_mm": 300}],
         "accessories": [{"name": "Reducer", "kind": "reducer", "factor": 0.64}],
         "mounts": [{"name": "EQ", "kind": "equatorial", "tracking": True}],
         "setups": [{"name": "Scope", "camera": "Canon EOS 4000D", "optic": "Test scope", "mount": "EQ", "locked": True},
                    {"name": "Scope + reducer", "camera": "Canon EOS 4000D", "optic": "Test scope",
                     "accessories": ["Reducer"], "mount": "EQ"},
                    {"name": "200 mm lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens"},
                    {"name": "Zoom", "camera": "Canon EOS 4000D", "optic": "Zoom"},
                    {"name": "20D scope", "camera": "Canon EOS 20D", "optic": "Test scope"}],
         "folders": {}}
    path.write_text(json.dumps(g, indent=2))
    return path


def messages(ev, level="warning"):
    return [e["message"] for e in ev if e["event"] == "message" and e.get("level") == level]


def set_manifest_focal(out: Path, focal: float | None) -> None:
    p = out / "manifest.csv"
    with open(p, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["focal_mm"] = "" if focal is None else str(focal)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


# --------------------------------------------------------------------------- solar

def solar(td: Path) -> None:
    from eclipse_sim import Sim
    sim = Sim(dt.date(2023, 10, 14), ALBQ["lat"], ALBQ["lon"], ALBQ["h"], utc_offset_h=-6.0)
    lib = td / "solar_lib"
    folder = lib / "Annular Eclipse 2023-10-14"
    sim.shoot(folder, burst_every_s=1500, contact_span_s=8.0, centre_every_s=20.0)
    sim.install()
    c = ephem.circumstances(sim.lc["max"], ALBQ["lat"], ALBQ["lon"], ALBQ["h"])
    r_moon = sim.r_sun * c["sd_moon_umbral_deg"] / c["sd_sun_deg"]
    scope = PIXEL * 1e-3 * r_moon / math.tan(math.radians(c["sd_moon_deg"]))
    print(f"solar: {sum(f['kind'] == 'light' for f in sim.files.values())} lights; Moon {r_moon:.1f} px = "
          f"{scope:.1f} mm telescope")
    os.environ["ASTRO_GEAR"] = str(gear_file(td / "astro_gear.json", scope))
    site = ["--set", f"general.site_lat={ALBQ['lat']}", "--set", f"general.site_lon={ALBQ['lon']}",
            "--set", f"general.site_height_m={ALBQ['h']}"]

    # 1. auto: the camera's locked setup, and the measured scale agrees with it
    code, ev = run_cli(["inventory", "--root", str(lib), "--json", "--workers", "4"] + site)
    assert code == 0, [e for e in ev if e["event"] in ("error", "review_needed")]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    g = json.loads((out / "gear.json").read_text())
    m = g["measured"][0]
    print(f"  auto: '{g['setup']}' ({g['how']}), {g['focal_mm']} mm; measured from {m['from']}: "
          f"{m['implied_focal_mm']} mm (off {m['scale_off'] * 100:+.1f}%)")
    assert g["setup"] == "Scope" and g["how"] == "camera locked" and not g["mismatches"], g
    assert abs(m["implied_focal_mm"] / scope - 1) < 0.02 and abs(m["scale_off"]) < 0.02, m
    summ = json.loads((out / "summary.json").read_text())
    assert abs(summ["plate_scale"]["focal_length_mm_est"] / scope - 1) < 0.02, summ["plate_scale"]
    assert json.loads((out / "session.json").read_text())["gear"]["setup"] == "Scope"
    assert not any(e["event"] == "review_needed" for e in ev)

    # 2. the reducer setup: paused after the inventory, with the implied focal length
    code, ev = run_cli(["run", "--root", str(lib), "--json", "--workers", "4", "--gear-setup", "Scope + reducer"] + site)
    rv = [e for e in ev if e["event"] == "review_needed"]
    assert code == cli.EXIT_PAUSED and len(rv) == 1, (code, [e for e in ev if e["event"] == "error"])
    msg = rv[0]["message"]
    print("  reducer chosen, paused:", msg[:260], "...")
    want = f"about {scope:.0f} mm"
    assert want in msg or f"about {scope + 1:.0f} mm" in msg or f"about {scope - 1:.0f} mm" in msg, msg
    cmd = msg.split("continue with: ")[1].split("  -- or")[0]
    args = [a.strip('"') for a in shlex.split(cmd, posix=False)]   # posix=False keeps a Windows path's backslashes
    assert args[1:4] == ["-m", "eclipseproc", "run"] and args[args.index("--from") + 1] == "calibrate", cmd
    assert args[args.index("--gear-setup") + 1] == "Scope + reducer" and "--gear-confirmed" in args, cmd
    assert [e for e in ev if e["event"] == "run_done"][0]["status"] == "paused"
    assert [e for e in ev if e["event"] == "session_done"][0]["status"] == "paused"
    assert not any(e["event"] == "stage_start" and e["stage"] == "calibrate" for e in ev)
    out2 = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    g2 = json.loads((out2 / "gear.json").read_text())
    assert g2["setup"] == "Scope + reducer" and g2["mismatches"] and not g2["confirmed"]

    # 3. EXIF checks, on the first folder's manifest
    def check(choice, focal=None):
        set_manifest_focal(out, focal)
        return gearcheck.prepare(out, folder, choice, False)
    cases = [("200 mm lens", None, "no lens focal length"), ("20D scope", None, "but '20D scope' uses the Canon EOS 20D"),
             ("Nope", None, "no gear setup called 'Nope'"), ("Scope", 200, "but 'Scope' is a telescope setup"),
             ("200 mm lens", 135, "but '200 mm lens''s lens is 200 mm"), ("Zoom", 400, "outside 'Zoom''s zoom"),
             ("auto", 400, "no gear setup matches")]
    for choice, focal, text in cases:
        g = check(choice, focal)
        assert any(text in x for x in g["mismatches"]), (choice, focal, g["mismatches"])
    for choice, focal, setup in (("auto", 200, "200 mm lens"), ("auto", 250, "Zoom"), ("Zoom", 250, "Zoom"),
                                 ("auto", None, "Scope")):
        g = check(choice, focal)
        assert g["setup"] == setup and not g["mismatches"], (choice, focal, g)
    assert check("Zoom", 250)["focal_mm"] == 250
    print(f"  EXIF checks: {len(cases)} disagreements found, 4 agreements")
    set_manifest_focal(out, None)

    # 4. no gear file: runs, says so; pixel size from the built-in camera list
    os.environ["ASTRO_GEAR"] = str(td / "missing.json")
    code, ev = run_cli(["inventory", "--root", str(lib), "--json", "--workers", "4"] + site)
    assert code == 0 and not any(e["event"] == "review_needed" for e in ev)
    assert any("no gear setups yet" in x for x in messages(ev, "info")), messages(ev, "info")
    out3 = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    g = json.loads((out3 / "gear.json").read_text())
    assert g["setup"] is None and g["pixel_um"] == PIXEL and abs(g["measured"][0]["implied_focal_mm"] / scope - 1) < 0.02
    print(f"  no gear file: runs; measured {g['measured'][0]['implied_focal_mm']} mm with the built-in pixel size")

    # 5. an old settings file: its gear settings ignored, with a warning
    old = td / "old_settings.json"
    old.write_text(json.dumps({"general": {"site_lat": ALBQ["lat"], "site_lon": ALBQ["lon"]},
                               "camera": {"pixel_um": 5.0}, "inventory": {"moon_sd_arcmin": 16.8}}))
    code, ev = run_cli(["inventory", "--root", str(lib), "--json", "--workers", "4", "--config", str(old)])
    w = messages(ev)
    print("  old settings:", [x[:90] for x in w if "no longer used" in x])
    old_w = [e for e in ev if e.get("event") == "message" and "the gear comes only from" in e.get("message", "")]
    assert code == 0 and len(old_w) == 1 and "AstroProc's Gear tab" in old_w[0]["message"], w
    assert "camera.*" in old_w[0].get("items", []), old_w        # the old settings are its items, one each
    assert any("inventory.moon_sd_arcmin" in x and "ephemeris" in x for x in w), w
    assert sum("no longer used" in x for x in w) == 2


# --------------------------------------------------------------------------- lunar

def lunar(td: Path) -> None:
    from lunar_sim import LunarSim
    sim = LunarSim(dt.datetime(2022, 5, 15, 12, tzinfo=dt.timezone.utc), *DALLAS, camera_utc_offset_h=-6,
                   clock_fast_s=83.0)
    lib = td / "lunar_lib"
    src = lib / "Moon" / "2022-05-15"
    tmp = td / "lunar_shoot"
    sim.shoot(tmp, every_s=1800.0)
    for name, f in sim.files.items():
        sub = {"flat": "flats", "dark": "darks", "bias": "bias"}.get(f["kind"], "")
        (src / sub).mkdir(parents=True, exist_ok=True)
        (src / sub / name).write_bytes(b"")
    sim.install()
    scope = PIXEL * 1e-3 * sim.r_moon0 / math.tan(math.radians(sim.sd0))
    print(f"lunar: {sum(f['kind'] == 'light' for f in sim.files.values())} lights; Moon {sim.r_moon0} px = "
          f"{scope:.1f} mm telescope")
    os.environ["ASTRO_GEAR"] = str(gear_file(td / "astro_gear_lunar.json", scope))
    site = ["--set", f"general.site_lat={DALLAS[0]}", "--set", f"general.site_lon={DALLAS[1]}",
            "--set", f"general.site_height_m={DALLAS[2]}"]
    base = ["run", "--root", str(lib), "--json", "--workers", "4"] + site

    code, ev = run_cli(base + ["--gear-setup", "Scope + reducer"])
    rv = [e for e in ev if e["event"] == "review_needed"]
    assert code == cli.EXIT_PAUSED and len(rv) == 1, (code, [e for e in ev if e["event"] == "error"])
    done = [e["stage"] for e in ev if e["event"] == "stage_done"]
    msg = rv[0]["message"]
    print(f"  reducer chosen: stages {done}; paused: {msg[:240]} ...")
    assert done == ["inventory", "calibrate", "hdr"], done
    assert "after hdr" in msg and "the Moon's radius" in msg and "--from composite" in msg, msg
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    g = json.loads((out / "gear.json").read_text())
    m = g["measured"][-1]
    assert abs(m["implied_focal_mm"] / scope - 1) < 0.02 and m["scale_off"] < -0.3, m

    cmd = shlex.split(msg.split("continue with: ")[1].split("  -- or")[0])
    resume = base + cmd[cmd.index("--from"):]
    code, ev = run_cli(resume)
    done = [e["stage"] for e in ev if e["event"] == "stage_done"]
    out2 = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    print(f"  continued with --gear-confirmed: stages {done}, same folder {out2 == out}")
    assert code == 0 and done == ["composite", "timelapse"] and out2 == out, (code, done, out2)
    assert any("(confirmed)" in x for x in messages(ev))
    g = json.loads((out / "gear.json").read_text())
    assert g["confirmed"] and json.loads((out / "session.json").read_text())["gear"]["confirmed"]
    folders_before = sorted(p.name for p in out.parent.iterdir())

    code, ev = run_cli(resume)
    print("  the same command again:", [x for x in messages(ev, "info") if "skipped" in x])
    assert code == 0 and not any(e["event"] == "session_start" for e in ev)
    assert sorted(p.name for p in out.parent.iterdir()) == folders_before


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        solar(Path(td))
        lunar(Path(td))
        if "--keep" in sys.argv:          # the outputs, for dev/compare_runs.py check
            import shutil
            dest = Path(sys.argv[sys.argv.index("--keep") + 1])
            for p in sorted(Path(td).glob("*/_processed")):
                shutil.copytree(p, dest / p.parent.name, dirs_exist_ok=True)
    print("gear check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
