"""End-to-end check of cometproc with synthetic raw frames and known truth.

A fake comet (green coma whose centre saturates in the long exposures, a faint
ion tail) moves against a sparse star field (few stars, as at a long focal
length) while a hand-guided mount drifts, rotates slightly and is re-centred on
the comet every 12 frames. One frame is trailed, one is under cloud, a few
short exposures are mixed in. A calibration library supplies bias, darks (with
hot pixels and dark current) and flats (vignetting, dust). The raw and EXIF
readers are replaced with fakes; everything else runs for real through the
command line (cometproc.cli.main).

Checks: classes and rejections; star alignment against the true transforms;
the comet's path and speed; re-centred batches aligned; the comet stack's
centre against the truth (HDR from the short exposures) and stars removed
from it; the comet left out of the star stack; finished pictures, structure
images, chart and animation written; review pause and resume; an archival
re-run folder; the Horizons table parser on a sample answer.

Run from the repository root:  python tests/synthetic_check.py
(needs astrocore next to cometproc, or ASTROCORE_PATH)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cometproc  # noqa: E402,F401  (finds astrocore)
from astrocore import frames as F  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _fake_raw  # noqa: E402

H, W = 600, 900                        # Bayer sensor
BLACK, CLIP = 128.0, 4095.0
GAIN = 0.5                             # ADU per electron
RNG = np.random.default_rng(7)
N_STARS = 140                          # over a 2x larger sky area: ~35 per frame, few bright
SX = RNG.uniform(-450, W + 450, N_STARS)
SY = RNG.uniform(-300, H + 300, N_STARS)
SF = 30.0 * RNG.pareto(1.2, N_STARS) + 15.0          # e-/s
SC = np.clip(RNG.normal([1.0, 1.0, 1.0], [0.2, 0.0, 0.2], (N_STARS, 3)), 0.5, 1.6)
C0 = np.array([430.0, 300.0])          # comet at t=0 (sky px)
V = np.array([0.9, -0.45])             # sky px per minute
TAIL_DEG = 200.0                       # tail direction (counter-clockwise from +x, image y down)
COMA_RGB = np.array([0.55, 1.0, 0.65])
CFA = [[0, 1], [3, 2]]


def comet_e(xs, ys, cx, cy):
    """Electrons per second per pixel of the comet (RGB) at sensor coordinates."""
    r = np.hypot(xs - cx, ys - cy)
    coma = 1400.0 / (r + 1.5) * np.exp(-r / 60.0)
    a = math.radians(TAIL_DEG)
    along = (xs - cx) * math.cos(a) - (ys - cy) * math.sin(a)
    perp = (xs - cx) * math.sin(a) + (ys - cy) * math.cos(a)
    tail = 6.0 * np.exp(-perp ** 2 / (2 * (4 + 0.08 * np.clip(along, 0, None)) ** 2)) * np.exp(-np.clip(along, 0, None) / 250) \
        * (along > 0)
    return coma[..., None] * COMA_RGB + tail[..., None] * np.array([0.5, 0.8, 1.2])


def bayer(rgb):
    out = np.empty(rgb.shape[:2], np.float64)
    out[0::2, 0::2] = rgb[0::2, 0::2, 0]
    out[0::2, 1::2] = rgb[0::2, 1::2, 1]
    out[1::2, 0::2] = rgb[1::2, 0::2, 1]
    out[1::2, 1::2] = rgb[1::2, 1::2, 2]
    return out


YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)
VIG = 1 - 0.3 * (((XX - W * 0.5) ** 2 + (YY - H * 0.48) ** 2) / ((W / 2) ** 2 + (H / 2) ** 2))
VIG *= 1 - 0.12 * np.exp(-((XX - 650) ** 2 + (YY - 420) ** 2) / (2 * 15.0 ** 2))
HOT = (RNG.integers(0, H, 120), RNG.integers(0, W, 120), RNG.uniform(10, 80, 120))


def transform(i: int) -> np.ndarray:
    """Sky -> sensor for frame i: drift, slow rotation, re-centred on the comet every 12 frames."""
    th = math.radians(0.02 * i)
    rot = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    batch, k = divmod(i, 12)
    t = frame_time(12 * batch)
    c = C0 + V * t
    centre = np.array([W / 2 + 25 * (batch % 2), H / 2 - 15 * (batch % 3)])
    off = centre - rot @ c + np.array([2.0 * k, 1.2 * k])      # drift within a batch
    return np.hstack([rot, off[:, None]])


def frame_time(i: int) -> float:
    return 1.5 * i                                              # minutes


def sat_line(x):
    """The satellite trail across frame 25, in that frame's sensor pixels."""
    return 0.35 * np.asarray(x, np.float64) - 100.0


def make_light(i: int, exposure: float, transparency=1.0, elong=1.0, seed=0, bright_star=False,
               satellite=False) -> np.ndarray:
    rng = np.random.default_rng(1000 + seed)
    m = transform(i)
    t = frame_time(i) + exposure / 120
    e = np.zeros((H, W, 3))
    if bright_star:
        # aiming at a bright star first: saturated, with a glare that fades fast (r^-3), no comet
        r = np.hypot(XX - W * 0.45, YY - H * 0.5)
        e += (60000.0 / (1 + (r / 2.5) ** 3))[..., None] * np.array([1.3, 1.0, 0.7]) * exposure
    else:
        c = m[:, :2] @ (C0 + V * t) + m[:, 2]
        e += comet_e(XX, YY, c[0], c[1]) * exposure
    pts = np.column_stack([SX, SY]) @ m[:, :2].T + m[:, 2]
    rr = 8
    for (x, y), f, col in zip(pts, SF, SC, strict=True):
        if not (-rr <= x < W + rr and -rr <= y < H + rr):
            continue
        x0, y0 = int(x), int(y)
        yy, xx = np.mgrid[y0 - rr:y0 + rr + 1, x0 - rr:x0 + rr + 1]
        sx, sy = 1.4 * elong, 1.4
        g = np.exp(-((xx - x) ** 2 / (2 * sx ** 2) + (yy - y) ** 2 / (2 * sy ** 2))) / (2 * math.pi * sx * sy)
        ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
        e[yy[ok], xx[ok]] += (g[ok] * f * exposure)[:, None] * col
    if elong > 1.0:                     # the comet trails too
        from scipy import ndimage
        e = ndimage.uniform_filter1d(e, size=int(4 * elong), axis=1)
    if satellite:                       # a satellite crossing the field (away from the comet)
        d = np.abs(YY - sat_line(XX)) / math.hypot(1, 0.35)
        e += (2500.0 * np.exp(-d ** 2 / 2))[..., None]
    e = e * transparency + 3.0 * exposure * (1 + 0.3 * XX / W)[..., None]
    e *= VIG[..., None]
    raw = bayer(e)
    raw[HOT[0], HOT[1]] += HOT[2] * exposure
    raw += 0.6 * exposure
    raw = rng.poisson(np.clip(raw, 0, None)).astype(np.float64) * GAIN
    raw += BLACK + rng.normal(0, 3.0, raw.shape)
    return np.clip(np.round(raw), 0, CLIP).astype(np.uint16)


def make_dark(exposure: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(5000 + seed)
    raw = np.zeros((H, W))
    raw[HOT[0], HOT[1]] += HOT[2] * exposure
    raw += 0.6 * exposure
    raw = rng.poisson(raw).astype(np.float64) * GAIN + BLACK + rng.normal(0, 3.0, raw.shape)
    return np.clip(np.round(raw), 0, CLIP).astype(np.uint16)


def make_flat(seed: int) -> np.ndarray:
    rng = np.random.default_rng(8000 + seed)
    e = 5000.0 * VIG[..., None] * np.array([0.7, 1.0, 0.8])
    raw = rng.poisson(bayer(e)).astype(np.float64) * GAIN + BLACK + rng.normal(0, 3.0, (H, W))
    return np.clip(np.round(raw), 0, CLIP).astype(np.uint16)




FMT = {"ext": ".CR2"}                  # ".fits": write real FITS files instead of fake raws


def save(path: Path, raw: np.ndarray, exposure: float, when: dt.datetime, iso=1600) -> Path:
    path = path.with_suffix(FMT["ext"])
    path.parent.mkdir(parents=True, exist_ok=True)
    if FMT["ext"] == ".fits":
        from astrocore.readers import write_fits
        kind = next((k for k in ("Dark", "Flat", "Bias") if k in str(path.parent)), "Light")
        write_fits(path, raw.astype(np.float32), {
            "EXPTIME": exposure, "DATE-LOC": when.isoformat(timespec="milliseconds"),
            "DATE-OBS": (when + dt.timedelta(hours=5)).isoformat(timespec="milliseconds"), "GAIN": iso,
            "INSTRUME": "Fake Cam", "BAYERPAT": "RGGB", "PEDESTAL": BLACK, "DATAMAX": CLIP, "IMAGETYP": kind})
        return path
    np.save(path.with_suffix(".npy"), raw)
    path.write_bytes(b"fake raw")
    # metadata beside the file, so the fake readers work in fresh worker processes too (Windows)
    _fake_raw.meta_path(path).write_text(json.dumps({
        "black": BLACK, "white": CLIP, "cfa": CFA,
        "exif": {"exposure_s": exposure, "iso": iso, "timestamp": when.isoformat(timespec="milliseconds"),
                 "camera": "Fake Cam", "focal_mm": 0.0}}), encoding="utf-8")
    return path


if not hasattr(F, "_real_readers_for_tests"):        # kept on the module so a reload can't capture the fakes
    F._real_readers_for_tests = (F.read_mosaic, F.read_exif)
_REAL_READERS = F._real_readers_for_tests


fake_read_mosaic = _fake_raw.read_mosaic
fake_read_exif = _fake_raw.read_exif


def build(lib: Path) -> dict:
    comet_dir = lib / "C2099 Z9 Synthetic"
    t0 = dt.datetime(2023, 2, 15, 20, 0, 0)
    truth = {"frames": {}}
    n = 36
    for i in range(n):
        exp = 10.0
        kw = {}
        if i == 7:
            kw["elong"] = 4.0
        if i == 20:
            kw["transparency"] = 0.25
        if i == 25:
            kw["satellite"] = True
        p = save(comet_dir / f"IMG_{100 + i:04d}.CR2", make_light(i, exp, seed=i, **kw), exp, t0 + dt.timedelta(minutes=frame_time(i)))
        truth["frames"][str(p)] = {"i": i, "m": transform(i).tolist()}
    for j, i in enumerate((3, 15, 27, 33)):            # short exposures a little later in the same batches
        exp = 2.0
        p = comet_dir / f"IMG_{200 + j:04d}.CR2"
        p = p.with_suffix(FMT["ext"])
        tt = frame_time(i) + 0.5
        save(p, make_light(i, exp, seed=300 + j), exp, t0 + dt.timedelta(minutes=tt))
        truth["frames"][str(p)] = {"i": i, "m": transform(i).tolist(), "short": True}
    # settings kept with the photos: gear sections there are ignored (the gear file decides)
    (comet_dir / "cometproc.json").write_text(json.dumps({"camera": {"pixel_um": 9.0}, "optics": {"focal_mm": 100}}))
    # the shared gear file: Fake Cam (5 um pixels) on a 300 mm telescope, its locked setup
    from astrocore import gear as G
    g = G.empty()
    g["cameras"] = [{"name": "Fake Cam", "kind": "astro", "pixel_um": 5.0, "pixels": [1200, 1000]}]
    g["optics"] = [{"name": "Synthetic scope", "kind": "telescope", "focal_mm": 300, "aperture_mm": 60}]
    g["setups"] = [{"name": "Synthetic 300", "camera": "Fake Cam", "optic": "Synthetic scope", "locked": True}]
    os.environ["ASTRO_GEAR"] = str(G.save(g, lib.parent / "astro_gear.json"))
    for j in range(5):                                 # a bright star used for aiming, before the comet
        p = comet_dir / f"IMG_{90 + j:04d}.CR2"
        save(p, make_light(0, 10.0, seed=700 + j, bright_star=True), 10.0, t0 - dt.timedelta(minutes=10 - j))
    for k in range(6):
        save(lib / "Cameras" / "Fake Cam" / "Darks" / "Iso-1600_10s" / f"D_{k}.CR2", make_dark(10.0, k), 10.0,
             t0 + dt.timedelta(hours=2, minutes=k))
        save(lib / "Cameras" / "Fake Cam" / "Darks" / "Iso-1600_2s" / f"E_{k}.CR2", make_dark(2.0, 50 + k), 2.0,
             t0 + dt.timedelta(hours=2, minutes=10 + k))
        save(lib / "Cameras" / "Fake Cam" / "Bias" / "Iso-1600" / f"B_{k}.CR2", make_dark(0.0001, 100 + k), 0.0001,
             t0 + dt.timedelta(hours=2, minutes=20 + k))
        save(lib / "Cameras" / "Fake Cam" / "Flats" / "Iso-1600_telescope" / f"F_{k}.CR2", make_flat(k), 0.1,
             t0 + dt.timedelta(hours=2, minutes=30 + k))
    return truth


SAMPLE_HORIZONS = """*******************************************************************************
 Revised: Feb 10, 2023            ZTF (C/2022 E3)
Target body name: ZTF (C/2022 E3)                 {source: JPL#43}
*******************************************************************************
 Date__(UT)__HR:MN:SS, , , R.A.___(ICRF), DEC____(ICRF), dRA*cosD,d(DEC)/dt,  T-mag, N-mag,                r,        rdot,             delta,     deldot,     S-O-T,/r,     S-T-O,  PsAng,  PsAMV,
**********************************************************************************************
$$SOE
 2023-Feb-16 00:50:00.000, , ,  71.12345,  15.4321, -150.123, -350.456,  6.912, 14.3,  1.22, 10.1,  0.39, 21.3,  120.1,/L, 47.2, 70.11, 85.2,
 2023-Feb-16 00:55:00.000, , ,  71.10000,  15.4000, -150.000, -350.000,  6.913, 14.3,  1.22, 10.1,  0.39, 21.3,  120.1,/L, 47.2, 70.21, 85.3,
$$EOE
"""


FAKE_ASTAP = r'''
# stand-in for ASTAP: solves a frame from the synthetic night's true sky -> sensor transform.
# The sky plane is a TAN projection at 3"/px (6"/px in the half-resolution images ASTAP gets),
# mirrored, north 30 degrees counter-clockwise from up, centred on RA 120, Dec +20.
import json, math, sys
from pathlib import Path
import numpy as np
a = sys.argv[1:]
o = a[a.index("-o") + 1]
open(o + ".args", "w").write(" ".join(a))
truth = json.loads(Path({truth!r}).read_text())
m = truth.get(Path(o).stem)
if m is None:
    open(o + ".ini", "w").write("PLTSOLVD=F\nERROR=unknown frame\n")
    sys.exit(1)
m = np.asarray(m)
A, b = m[:, :2], m[:, 2]
s, th = 3.0 / 3600, math.radians(30)
cd_sky = np.array([[s * math.cos(th), -s * math.sin(th)], [-s * math.sin(th), -s * math.cos(th)]])
s0 = np.array([450.0, 300.0])                   # sky-plane pixel at RA 120, Dec 20
cd = cd_sky @ (2 * np.linalg.inv(A))            # half-res pixel -> sky plane -> degrees
h0 = (A @ s0 + b - 0.5) / 2                     # the half-res pixel that maps to s0
open(o + ".ini", "w").write("PLTSOLVD=T\nCRVAL1=120.0\nCRVAL2=20.0\n"
                            f"CRPIX1={{h0[0] + 1}}\nCRPIX2={{h0[1] + 1}}\n"
                            f"CD1_1={{cd[0, 0]}}\nCD1_2={{cd[0, 1]}}\nCD2_1={{cd[1, 0]}}\nCD2_2={{cd[1, 1]}}\n")
'''


def check(cond: bool, msg: str, fails: list):
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        fails.append(msg)


def main(fmt: str = "raw") -> int:
    from cometproc import ephem
    from cometproc.cli import main as cli
    from astrocore.render import read_float
    import multiprocessing as mp
    # start workers fresh, as Windows does, so the test checks that path everywhere
    mp.set_start_method(os.environ.get("COMETPROC_TEST_START", "spawn"), force=True)
    if fmt == "fits":
        FMT["ext"] = ".fits"                           # the real FITS readers, no fakes
        F.read_mosaic, F.read_exif = _REAL_READERS        # undo an earlier raw run's fakes
        os.environ.pop("COMETPROC_TEST_FAKE_RAW", None)
    else:
        FMT["ext"] = ".CR2"
        os.environ["COMETPROC_TEST_FAKE_RAW"] = "1"
        _fake_raw.install(F)
    os.environ["ASTROCORE_TEST_READERS"] = str(Path(_fake_raw.__file__).resolve())   # every worker
    fails: list = []
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / "Astrophotography"
        truth = build(lib)
        print("synthetic library built")
        base = ["--root", str(lib), "--workers", "2", "--set", "ephemeris.enabled=false"]
        # a stand-in ASTAP (north 30 deg left of up, mirrored), on every system; it also keeps a
        # real ASTAP, if installed, from changing the results
        from astrocore.standin import make_program
        truth_file = Path(td) / "truth_m.json"
        truth_file.write_text(json.dumps({Path(k).stem: v["m"] for k, v in truth["frames"].items()}))
        fake_astap = make_program(Path(td) / "astap_cli", FAKE_ASTAP.format(truth=str(truth_file)))
        base += ["--set", f"platesolve.astap_path={fake_astap}"]
        code = cli(["run", *base, "--review"])
        check(code == 3, f"paused for review after the inventory (exit {code})", fails)
        nbase = lib / "_processed" / "C2099 Z9 Synthetic" / "2023-02-15"
        from astrocore.sessions import run_folders
        from cometproc import __version__ as ver
        runs = [p for p in run_folders(nbase) if p != nbase]
        # every run gets its own folder stamped with the date and version, the first one too
        check(not nbase.exists() and len(runs) == 1 and runs[0].name.endswith(f"_v{ver}"),
              f"the first run is stamped ({[p.name for p in runs]})", fails)
        night = runs[0] if runs else nbase
        import csv
        rows = {r["path"]: r for r in csv.DictReader(open(night / "manifest.csv", encoding="utf-8"))}
        cls = {Path(p).name: r["cls"] for p, r in rows.items()}
        check(sum(c == "light" for c in cls.values()) >= 36, f"lights found: {sum(c == 'light' for c in cls.values())}", fails)
        check(cls.get("IMG_0107" + FMT["ext"]) == "reject", f"trailed frame rejected ({cls.get('IMG_0107' + FMT['ext'])})", fails)
        check(cls.get("IMG_0120" + FMT["ext"]) == "reject", f"cloudy frame rejected ({cls.get('IMG_0120' + FMT['ext'])})", fails)
        star_rows = [r for p, r in rows.items() if Path(p).name.startswith("IMG_009")]
        check(len(star_rows) == 5 and all(r["cls"] == "reject" and "star's glare" in r["quality"] for r in star_rows),
              "frames of a bright star (no comet) rejected as star-like", fails)
        cm = list(csv.DictReader(open(night / "comet.csv", encoding="utf-8")))
        sl = [float(r["slope"]) for r in cm if not Path(r["path"]).name.startswith("IMG_009") and r["slope"]]
        print(f"  comet profile slope median {np.median(sl):.2f}; bright star "
              f"{np.median([float(r['slope']) for r in cm if Path(r['path']).name.startswith('IMG_009')]):.2f}")
        code = cli(["run", *base, "--from", "calibrate", "--review"])
        check(code == 3, f"paused for review after locate (exit {code})", fails)
        loc = json.loads((night / "locate.json").read_text())
        ca = json.loads((night / "capture_advice.json").read_text()) if (night / "capture_advice.json").exists() else {}
        kinds = {a["kind"] for a in ca.get("advice", [])}
        check({"sub_length", "dither", "sampling", "comet_motion"} <= kinds and (night / "capture_advice.md").exists(),
              f"capture advice after locate: sub length, dithering, sampling, the comet's motion "
              f"({[a['message'] for a in ca.get('advice', [])]})", fails)
        from astrocore import history
        hrows = [r for r in history.read(history.path(lib / "_processed")) if r["tool"] == "cometproc"]
        check(len(hrows) >= 1 and {r["night"] for r in hrows} == {"2023-02-15"} and all(r["fwhm_px"] > 0 for r in hrows)
              and len(history.nights(hrows)) == 1 and (night / "optics_history.json").exists(),
              f"optics history: the night's rows (one per light group, one night) in "
              f"_processed\\_calibration\\optics_history.csv "
              f"({[(r['night'], r['group'], r['fwhm_px'], r['fwhm_arcsec']) for r in hrows]})", fails)
        ref_m = np.asarray(truth["frames"][loc["reference"]]["m"])
        errs, methods = [], {}
        pts = np.array([[100.0, 100.0], [800.0, 500.0], [450.0, 300.0]])
        for f in loc["frame_list"]:
            methods[f["method"].split(" (")[0]] = methods.get(f["method"].split(" (")[0], 0) + 1
            if f["m_star"] is None:
                continue
            mi = np.asarray(truth["frames"][f["path"]]["m"])
            A = np.vstack([ref_m, [0, 0, 1]]) @ np.linalg.inv(np.vstack([mi, [0, 0, 1]]))
            est = pts @ np.asarray(f["m_star"])[:, :2].T + np.asarray(f["m_star"])[:, 2]
            tru = pts @ A[:2, :2].T + A[:2, 2]
            errs.append(float(np.max(np.hypot(*(est - tru).T))))
            if errs[-1] > 0.7:
                print(f"    {Path(f['path']).name}: {f['method']}, {f['star_matches']} matches, error {errs[-1]:.2f} px")
        errs = np.array(errs)
        print(f"  methods {methods}; star alignment error median {np.median(errs):.3f} px, max {errs.max():.3f} px")
        check(np.median(errs) < 0.3 and np.percentile(errs, 90) < 1.0, "star alignment matches the true transforms", fails)
        sp = loc["motion"]["speed_px_min"] if loc["motion"] else 0
        check(abs(sp / float(np.hypot(*V)) - 1) < 0.05, f"comet speed {sp:.3f} px/min (truth {np.hypot(*V):.3f})", fails)
        check((night / "track.jpg").exists(), "track.jpg drawn", fails)
        es = (loc.get("sky") or {}).get("expected_scale_arcsec_px")
        check(es is not None and abs(es - 206.265 * 5.0 / 300) < 1e-4, f"pixel size and focal length from the gear "
              f"file, not the folder's cometproc.json ({es})", fails)
        gj = json.loads((night / "gear.json").read_text())
        check(gj.get("setup") == "Synthetic 300" and gj.get("how") == "camera locked", f"gear setup matched ({gj.get('setup')}, "
              f"{gj.get('how')})", fails)
        ff = gj.get("frame_focal") or {}
        rows = list(csv.DictReader(open(night / "focal_lengths.csv", newline="", encoding="utf-8"))) \
            if (night / "focal_lengths.csv").exists() else []
        scs = [float(r["scale_to_reference"]) for r in rows]
        check(len(rows) >= 0.6 * len(loc["frame_list"]) and scs and max(abs(v - 1) for v in scs) < 0.002
              and ff.get("drift_pct", 99) < 1 and not any("focal length changed" in n for n in gj.get("notes", [])),
              f"focal_lengths.csv: {len(rows)} of {len(loc['frame_list'])} frames measured, scales "
              f"{min(scs or [0]):.4f}-{max(scs or [0]):.4f} (truth 1), no drift ({ff.get('drift_pct')}%)", fails)
        if fake_astap is not None:
            sky = loc.get("sky") or {}
            args = (night / "platesolve" / (Path(loc["reference"]).stem + ".args")).read_text().split()
            fov = float(args[args.index("-fov") + 1])
            n_exp = 120 - 0.02 * truth["frames"][loc["reference"]]["i"]      # the reference frame's own rotation
            check(sky.get("plate_solve") == "solved" and sky.get("orientation_from") == "plate solve"
                  and abs(sky["solved_scale_arcsec_px"] - 3.0) < 0.01 and sky["mirrored"]
                  and abs(sky["north_deg"] - n_exp) < 0.3 and abs(sky["east_deg"] - (n_exp - 90)) < 0.3,
                  f"plate solve used for scale and north ({sky.get('plate_solve')}, north {sky.get('north_deg'):.2f}, "
                  f"expected {n_exp:.2f})", fails)
            skc = sky.get("sky_checks") or {}
            check(skc.get("status", "").startswith(str(skc.get("status", "x").split()[0])) and skc.get("dropped") == 0
                  and "of" in skc.get("status", ""), f"frames plate solved and checked ({skc})", fails)
            check(abs(fov - 600 / 2 * 2 * es / 3600) < 0.02 * fov, f"ASTAP given the field height ({fov:.3f} deg)", fails)
            gj = json.loads((night / "gear.json").read_text())
            check(gj.get("scale_off", 0) < -0.1 and abs(gj.get("implied_focal_mm", 0) - 344) < 3
                  and any("effective focal length is about 344 mm" in m for m in gj.get("mismatches", [])),
                  f"plate solve vs gear: 3.0\"/px measured, 3.44\"/px expected -> about 344 mm ({gj.get('implied_focal_mm')})",
                  fails)
        if fake_astap is not None:
            # a Gaia stand-in: the synthetic stars' sky positions (the stand-in ASTAP's sky plane) and
            # V = 20 - 2.5 log10(electrons per second in green)
            from cometproc import science
            from astrocore.platesolve import WCS as _W
            s_, th_ = 3.0 / 3600, math.radians(30)
            cd_sky = [[s_ * math.cos(th_), -s_ * math.sin(th_)], [-s_ * math.sin(th_), -s_ * math.cos(th_)]]
            wsky = _W(120.0, 20.0, 451.0, 301.0, cd_sky)
            rd = wsky.pix2world(np.column_stack([SX, SY]))
            cat = [{"ra": float(a), "dec": float(b), "g": 0.0, "bprp": 0.8, "v": 20 - 2.5 * math.log10(f * c[1])}
                   for (a, b), f, c in zip(rd, SF, SC, strict=True)]
            science.fetch_catalog = lambda *a, **k: {"ok": True, "stars": cat, "source": "synthetic catalog"}
        code = cli(["run", *base, "--from", "stack"])
        check(code == 0, f"stack and finish ran (exit {code})", fails)
        comet = read_float(night / "stacks" / "comet" / "stack_float32.tif")
        stars = read_float(night / "stacks" / "stars" / "stack_float32.tif")
        rf = next(f for f in loc["frame_list"] if f["path"] == loc["reference"])
        cx, cy = rf["comet"]["x"], rf["comet"]["y"]
        # HDR: comet centre (saturated in the 10 s frames) against the truth, in reference ADU
        t_ref = rf["time_min"]
        mref = np.asarray(truth["frames"][loc["reference"]]["m"])
        c_true = mref[:, :2] @ (C0 + V * (t_ref)) + mref[:, 2]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
        model = comet_e(xx, yy, c_true[0], c_true[1]) * 10.0 * GAIN * VIG[..., None]
        sl = (slice(int(cy) - 3, int(cy) + 4), slice(int(cx) - 3, int(cx) + 4))
        meas = comet[sl].mean(axis=(0, 1)) - np.median(comet[::4, ::4].reshape(-1, 3), axis=0)
        tru = model[sl].mean(axis=(0, 1)) / VIG[sl].mean()
        ratio = float(meas[1] / tru[1])
        check(0.85 < ratio < 1.15, f"comet centre brightness (saturated in 10 s frames) {ratio:.3f} x truth", fails)
        check(math.hypot(cx - c_true[0], cy - c_true[1]) < 0.5, f"comet position {cx:.2f},{cy:.2f} vs {c_true[0]:.2f},{c_true[1]:.2f}", fails)
        if fake_astap is not None:
            sci = json.loads((night / "finished" / "science.json").read_text())
            ph = sci.get("photometry") or {}
            truth_g = comet_e(xx, yy, cx, cy)[..., 1]
            aps = ph.get("apertures", [])               # the truth measured the same way (same sky ring)
            tf = science.comet_fluxes(truth_g, np.ones((H, W), bool), cx, cy, [a["radius_px"] for a in aps])
            diffs = [a["mag_v"] - (20 - 2.5 * math.log10(t["flux"])) for a, t in zip(aps, tf["apertures"], strict=True)
                     if a["radius_arcsec"] <= 40]
            print(f"  photometry: zero point {ph.get('zero_point', float('nan')):.3f} from {ph.get('stars')} stars; "
                  f"comet minus truth {[round(d, 3) for d in diffs]} mag")
            check(len(diffs) == 3 and all(abs(d) < 0.05 for d in diffs), "comet magnitudes against the truth", fails)
        # stars removed from the comet stack: around bright star positions far from the coma
        pts_ref = np.column_stack([SX, SY]) @ mref[:, :2].T + mref[:, 2]
        bright = [(x, y) for (x, y), f in zip(pts_ref, SF, strict=True) if f > 150 and 20 < x < W - 20 and 20 < y < H - 20
                  and math.hypot(x - cx, y - cy) > 150]
        sky = np.median(stars[::4, ::4].reshape(-1, 3), axis=0)[1]
        in_stars = np.mean([stars[int(y) - 1:int(y) + 2, int(x) - 1:int(x) + 2, 1].mean() - sky for x, y in bright])
        skyc = np.median(comet[::4, ::4].reshape(-1, 3), axis=0)[1]
        in_comet = np.mean([comet[int(y) - 1:int(y) + 2, int(x) - 1:int(x) + 2, 1].mean() - skyc for x, y in bright])
        print(f"  {len(bright)} bright stars: {in_stars:.1f} ADU above sky in the star stack, {in_comet:.2f} in the comet stack")
        check(len(bright) > 0 and in_comet < 0.03 * in_stars, "stars removed from the comet stack", fails)
        # the satellite trail: found in its frame only (the comet's tail, in every frame, is not
        # one), masked in both stacks, gone from the star stack
        tl = loc.get("trails") or {}
        sat_p = next(p for p, t in truth["frames"].items() if t["i"] == 25 and not t.get("short"))
        check([b["frame"] for b in tl.get("by_frame", [])] == [Path(sat_p).name] and tl.get("trails") == 1,
              f"trail found in its frame only, the comet's tail left alone ({[b['frame'] for b in tl.get('by_frame', [])]})",
              fails)
        sj = json.loads((night / "stacks" / "stacks.json").read_text())
        mf = (sj.get("trails") or {}).get("masked_fraction") or {}
        check(bool(mf.get("stars")) and bool(mf.get("comet")) and (night / "trails.jpg").exists(),
              f"trail masked in both stacks ({mf}), trails.jpg drawn", fails)
        a_s = np.vstack([mref, [0, 0, 1]]) @ np.linalg.inv(np.vstack([np.asarray(truth["frames"][sat_p]["m"]), [0, 0, 1]]))
        xs_ = np.arange(60, W - 60, 7.0)
        pts_t = (a_s[:2] @ np.vstack([xs_, sat_line(xs_), np.ones_like(xs_)])).T
        inside = [(x, y) for x, y in pts_t if 15 < x < W - 15 and 15 < y < H - 15 and math.hypot(x - cx, y - cy) > 120]
        on_t = np.array([stars[int(round(y)), int(round(x)), 1] for x, y in inside])
        off_t = np.array([stars[int(round(y)) + 10, int(round(x)), 1] for x, y in inside])
        res_t = float(np.median(on_t - off_t)) if inside else float("nan")
        check(len(inside) > 20 and abs(res_t) < 1.0, f"satellite trail gone from the star stack: on-trail minus beside "
                                                    f"= {res_t:.2f} ADU ({len(inside)} points)", fails)
        # the comet left out of the star stack
        r = 6
        at_comet = stars[int(cy) - r:int(cy) + r, int(cx) - r:int(cx) + r, 1].mean() - sky
        check(at_comet < 0.02 * (comet[int(cy) - r:int(cy) + r, int(cx) - r:int(cx) + r, 1].mean() - skyc),
              f"comet left out of the star stack ({at_comet:.1f} ADU above sky there)", fails)
        fin = night / "finished"
        for name in ("composite.jpg", "comet.jpg", "hdr.jpg", "structure_ls.jpg", "structure_rho.jpg",
                     "structure_radial.jpg", "composite_chart.jpg", "animation.gif", "comet_linear_float32.tif",
                     "stars_linear_float32.tif"):
            check((fin / name).exists(), f"finished/{name}", fails)
        check((fin / "science.txt").exists(), "finished/science.txt", fails)
        # finish-only re-run goes to a new archival folder
        code = cli(["run", *base, "--from", "finish"])
        reruns = [p for p in run_folders(nbase) if p not in (nbase, night)]
        check(code == 0 and len(reruns) == 1 and (reruns[0] / "finished" / "composite.jpg").exists(),
              "finish-only re-run in a new stamped folder (stacks reused)", fails)
        # choosing what to process: list and --only (AstroProc's Choose... dialog)
        import contextlib
        import io
        buf = io.StringIO()
        root_i = base.index("--root") + 1
        with contextlib.redirect_stdout(buf):
            code = cli(["list", "--root", base[root_i], "--json"])
        evs = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip().startswith("{")]
        its = {i["id"]: i for e in evs if e["event"] == "items" for i in e["items"]}
        nid = "C2099 Z9 Synthetic/2023-02-15"
        check(code == 0 and "C2099 Z9 Synthetic" in its and nid in its and its[nid]["parent"] == "C2099 Z9 Synthetic"
              and (its[nid]["done"] or "").startswith("2023-02-15_processed-"),
              f"list: the comet folder and its night ({sorted(its)})", fails)
        before = run_folders(nbase)
        code = cli(["run", *base, "--from", "finish", "--only", nid])
        check(code == 0 and len(run_folders(nbase)) == len(before) + 1, "--only a night", fails)
        check(cli(["run", *base, "--from", "finish", "--only", "C2099 Z9 Synthetic/2001-01-01"]) == 2,
              "--only a night that isn't there: exit 2", fails)
        # info
        from cometproc.cli import tool_info
        check(tool_info()["category"] == "comet", "info describes the tool", fails)
        if "--keep" in sys.argv:
            import shutil
            dest = Path(sys.argv[sys.argv.index("--keep") + 1])
            shutil.copytree(night, dest, dirs_exist_ok=True)
    rows = ephem.parse(SAMPLE_HORIZONS)
    mo = ephem.motion(rows[0])
    check(len(rows) == 2 and abs(rows[0]["psang"] - 70.11) < 1e-6 and abs(mo["pa_deg"] - (360 + math.degrees(
        math.atan2(-150.123, -350.456))) % 360) < 1e-6, "Horizons table parsed", fails)
    check(ephem.designation_from_name("C2020 F3 NEOWISE") == "C/2020 F3" and ephem.designation_from_name("12P Pons-Brooks")
          == "12P", "designations from folder names", fails)
    class _R:
        def __init__(self, n, d):
            self.num, self.den = n, d

    class _T:
        def __init__(self, v):
            self.values = v

        def __str__(self):
            return str(self.values)
    g = ephem.gps_from_tags({"GPS GPSLatitude": _T([_R(51, 1), _R(28, 1), _R(48, 1)]), "GPS GPSLatitudeRef": _T("N"),
                             "GPS GPSLongitude": _T([_R(0, 1), _R(0, 1), _R(0, 1)]),
                             "GPS GPSLongitudeRef": _T("E"), "GPS GPSAltitude": _T([_R(45, 1)])})
    check(g is not None and abs(g["latitude"] - 51.48) < 1e-9 and abs(g["longitude"] - 0.0) < 1e-9,
          f"observing site from EXIF GPS ({g})", fails)
    u = ephem.to_utc(dt.datetime(2023, 2, 15, 19, 55), "America/New_York")
    check(u.hour == 0 and u.day == 16, f"camera clock to UTC ({u.isoformat()})", fails)
    print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main("fits" if "--fits" in sys.argv else "raw"))
