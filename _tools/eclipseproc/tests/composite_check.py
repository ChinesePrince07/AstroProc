"""Phase-composite check against a synthetic eclipse built from the ephemeris.

Site Dallas TX, 2024-04-08. The camera sits at a known angle on the sky
(37 deg, drifting 0.8 deg/h: imperfect polar alignment), its clock is 10 min
41 s fast on CDT, the Sun wanders around the frame, the discs are limb
darkened, there is haze glow around the Sun and frame-to-frame haze, and thin
cloud makes the frames 5x fainter from 25 min before to 20 min after totality.

Checks: the clock and the camera angle are recovered; in every output phase
the Moon sits where the ephemeris puts it relative to the zenith; images exist.

Run from the repository root:  python tests/composite_check.py
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import disks  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from eclipseproc import frames as F  # noqa: E402
from eclipseproc.calibrate import run_calibrate  # noqa: E402
from eclipseproc.composite import run_composite  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from astrocore.events import Reporter  # noqa: E402

LAT, LON, HGT = 32.7767, -96.7970, 131.0
H, W = 1200, 1800
CFA = [[0, 1], [3, 2]]
BLACK = 2048.0
R_SUN = 230.0                         # full-resolution pixels
PSI0, DRIFT = 37.0, 0.8               # camera angle (deg) at C1, drift (deg/h)
CLOCK_FAST = 641.0                    # s
CDT = dt.timezone(dt.timedelta(hours=-5))
GAIN = np.array([1.0, 0.75, 0.35])    # through an orange-ish filter
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
chan = np.zeros((H, W), int)
for dy in (0, 1):
    for dx in (0, 1):
        chan[dy::2, dx::2] = CFA[dy][dx]
cidx = np.where(chan == 3, 1, chan)
FRAMES: dict = {}
C = ephem.contacts(dt.datetime(2024, 4, 8, 17, 0, tzinfo=dt.timezone.utc), LAT, LON, HGT, hours=6)


def r_moon_of() -> float:
    mid = C["C2"] + (C["C3"] - C["C2"]) / 2
    cm = ephem.circumstances(mid, LAT, LON, HGT)
    return R_SUN * cm["sd_moon_deg"] / cm["sd_sun_deg"]


def frame(kind, t_utc, seed):
    rng = np.random.default_rng(seed)
    if kind == "bias":
        return (BLACK + rng.normal(0, 7, (H, W))).astype(np.float32)
    if kind == "flat":
        sig = 9000.0 * (1 - 0.1 * ((xx - W / 2) ** 2 + (yy - H / 2) ** 2) / (W / 2) ** 2)
        return (BLACK + sig + rng.normal(0, np.sqrt(0.42 * sig + 49))).astype(np.float32)
    c = ephem.circumstances(t_utc, LAT, LON, HGT)
    hrs = (t_utc - C["C1"]).total_seconds() / 3600
    psi = math.radians(PSI0 + DRIFT * hrs)
    ts = (t_utc - C["C1"]).total_seconds()
    sx, sy = W / 2 + 160 * math.sin(ts / 900), H / 2 + 70 * math.cos(ts / 700)
    pa = math.radians(c["pa_deg"])
    sep = c["sep_deg"] / c["sd_sun_deg"] * R_SUN
    d = np.array([-math.sin(pa), math.cos(pa)]) * sep                     # sky display, y up
    v = np.array([[math.cos(psi), -math.sin(psi)], [math.sin(psi), math.cos(psi)]]) @ d
    mx, my = sx + v[0], sy - v[1]                                          # image, y down
    rm = R_SUN * c["sd_moon_deg"] / c["sd_sun_deg"]
    ds = np.hypot(xx - sx, yy - sy)
    mu = np.sqrt(np.clip(1 - (ds / R_SUN) ** 2, 0, 1))
    disc = np.where(ds < R_SUN, 1 - 0.6 * (1 - mu), 0.0)
    disc[np.hypot(xx - mx, yy - my) < rm] = 0
    glow = 0.04 * np.exp(-np.maximum(ds - R_SUN, 0) / (0.3 * R_SUN)) * (ds >= R_SUN)
    haze = rng.uniform(0.85, 1.15)
    if C["C2"] - dt.timedelta(minutes=25) < t_utc < C["C3"] + dt.timedelta(minutes=20):
        haze /= 5.0                                                        # thin cloud near totality
    sig = (380.0 * (disc + glow) * haze + 6.0) * GAIN[cidx]
    raw = BLACK + sig + rng.normal(0, 1, (H, W)) * np.sqrt(0.42 * sig + 49)
    return raw.astype(np.float32)


def fake_read_mosaic(path):
    p = FRAMES[Path(path).name]
    return frame(p["kind"], p.get("t"), p["seed"]), {"black": [BLACK] * 4, "white": 16383.0, "cfa": CFA,
                                                      "shape": (H, W)}


def build(tmp: Path) -> Path:
    sess = tmp / "session"
    sess.mkdir()
    rows, seed = [], 0

    def add(kind, cls, t_utc, exp):
        nonlocal seed
        seed += 1
        name = f"{kind}_{seed:05d}.CR2"
        FRAMES[name] = {"kind": kind, "t": t_utc, "seed": seed}
        cam = (t_utc.astimezone(CDT) + dt.timedelta(seconds=CLOCK_FAST)).replace(tzinfo=None) if t_utc else None
        rows.append({"path": str(tmp / name), "cls": cls, "auto_class": cls, "iso": 100, "exposure_s": exp,
                     "timestamp": cam.isoformat(timespec="milliseconds") if cam else "", "t_rel_s": 0,
                     "sharpness": 1.0, "height": H,
                     "peak_snr": (4 if t_utc and C["C2"] - dt.timedelta(minutes=25) < t_utc
                                  < C["C3"] + dt.timedelta(minutes=20) else 20)})

    base = C["C1"] - dt.timedelta(hours=1)
    for _ in range(10):
        add("bias", "bias", base, 1 / 4000)
    for _ in range(10):
        add("flat", "flat", base, 1 / 640)
    t = C["C1"] + dt.timedelta(seconds=100)
    while t < C["C4"] - dt.timedelta(seconds=100):
        if not (C["C2"] - dt.timedelta(seconds=15) < t < C["C3"] + dt.timedelta(seconds=15)):
            add("light", "partial", t, 0.002)
        t += dt.timedelta(seconds=20)
    t = C["C2"] + dt.timedelta(seconds=2)
    while t < C["C3"] - dt.timedelta(seconds=2):
        add("light", "totality", t, 0.5)
        t += dt.timedelta(seconds=5)
    keys = list(rows[0].keys())
    with open(sess / "manifest.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    r_moon = r_moon_of()
    (sess / "summary.json").write_text(json.dumps({"plate_scale": {"moon_radius_px": r_moon}}))
    # stand-in HDR result: a corona around the Sun's centre
    hdr = sess / "hdr"
    hdr.mkdir()
    cx, cy = W / 2 + 37, H / 2 - 12
    rr = np.hypot(xx - cx, yy - cy)
    cor = np.clip((rr / r_moon) ** -2.5, 0, 1) * (rr > r_moon)
    img = (np.repeat(cor[..., None], 3, -1) * 65535).astype(np.uint16)
    cv2.imwrite(str(hdr / "corona_natural_black-moon.tif"), img)
    (hdr / "report.json").write_text(json.dumps({"geometry": {"moon_mid": [cx, cy], "r_moon": r_moon},
                                                  "outputs": {"crop": [0, H, 0, W]}}))
    return sess


def main() -> int:
    F.read_mosaic = fake_read_mosaic
    with tempfile.TemporaryDirectory() as td:
        sess = build(Path(td))
        _spawn.share((sys.modules[__name__], "FRAMES"))
        settings = load_config(overrides={"calibrate": {"workers": 2}, "composite": {"workers": 2},
                                          "general": {"site_lat": LAT, "site_lon": LON, "site_height_m": HGT}})
        run_calibrate(sess / "manifest.csv", sess, settings, reporter=Reporter("t", stream_human=io.StringIO()))
        log = io.StringIO()
        rep = run_composite(sess, settings, reporter=Reporter("t", stream_human=log))
        print(log.getvalue().strip().replace("\n", "\n  | "))
        assert rep["status"] == "ok", rep
        clk, cam = rep["clock"], rep["camera_angle"]
        print("clock:", clk)
        print("camera:", cam)
        assert clk["assumed_zone_hours"] == -5, clk
        assert abs(clk["camera_clock_error_s"] - CLOCK_FAST) < 3, clk
        assert cam and not cam["mirrored"], cam
        t0 = dt.datetime.fromisoformat(rep["phases"][0]["utc"])
        psi_t0 = PSI0 + DRIFT * (t0 - C["C1"]).total_seconds() / 3600
        assert abs(((cam["psi0_deg"] - psi_t0) + 180) % 360 - 180) < 1.0, (cam["psi0_deg"], psi_t0)
        assert abs(cam["drift_deg_per_h"] - DRIFT) < 0.5, cam
        assert abs(rep["sun_radius_px_full"] - R_SUN) < 0.02 * R_SUN, rep["sun_radius_px_full"]
        # every output phase: the Moon where the sky says, relative to the zenith
        errs = []
        for p in rep["phases"]:
            if p["moon_px"] is None:
                continue
            img = cv2.imread(p["file"], cv2.IMREAD_UNCHANGED).astype(np.float32).sum(-1)
            r = rep["sun_radius_px_full"] / 2
            f = disks.fit_discs(img, r_sun=r, moon_ratio=p["moon_px"][2] / p["sun_px"][2], smooth=1.5)
            assert f["ok"] and f["moon"], p["phase"]
            got = math.degrees(math.atan2(-(f["moon"]["cy"] - f["sun"]["cy"]), f["moon"]["cx"] - f["sun"]["cx"]))
            want = 90 + p["position_angle_sky"] - p["parallactic_angle"]
            errs.append(((got - want) + 180) % 360 - 180)
        print("Moon direction errors in the output phases (deg):", [round(e, 2) for e in errs])
        assert len(rep["phases"]) == 10, [p["phase"] for p in rep["phases"]]
        assert len(errs) >= 9 and max(abs(e) for e in errs) < 2.0, errs
        names = sorted(Path(x).name for x in rep["images"])
        print("images:", names, "sky track:", rep["layouts"].get("sky"))
        assert names == ["phases_arc.jpg", "phases_arc.tif", "phases_sky.jpg", "phases_sky.tif"], names
        # the same total eclipse with a partial-only site (Miami): the site is set
        # aside and the frames alone place the phases, as with no site
        home = load_config(overrides={"calibrate": {"workers": 2}, "composite": {"workers": 2},
                                      "general": {"site_lat": 25.7617, "site_lon": -80.1918, "site_height_m": 2.0}})
        (sess / "summary.json").write_text(json.dumps({"plate_scale": {"moon_radius_px": r_moon_of()},
                                                       "eclipse_type": "total"}))
        log2 = io.StringIO()
        rep2 = run_composite(sess, home, reporter=Reporter("t", stream_human=log2))
        print("home site:", log2.getvalue().strip().replace("\n", "\n  | "))
        assert rep2["status"] == "ok", rep2
        assert rep2["site"] is None and rep2["site_ignored"]["type_at_site"] == "partial", rep2.get("site_ignored")
        assert rep2["eclipse_type"] == "total" and rep2["centre"] == "corona", (rep2["eclipse_type"], rep2["centre"])
        assert not rep2["clock"] and not rep2["contacts_utc"], (rep2["clock"], rep2["contacts_utc"])
        assert "probably not where you shot" in log2.getvalue()
        assert len(rep2["phases"]) == 10 and sum(p["moon_px"] is not None for p in rep2["phases"]) >= 9, \
            [(p["phase"], p["moon_px"]) for p in rep2["phases"]]
        assert rep["site_ignored"] is None
        keep = (Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv  # dev/compare_runs.py check
            else Path(sys.argv[1]) if len(sys.argv) > 1 else None)
        if keep:
            import shutil
            shutil.copytree(sess / "composite", keep, dirs_exist_ok=True)
    print("composite check passed")
    return 0


if __name__ == "__main__":
    _spawn.start_method()
    raise SystemExit(main())
