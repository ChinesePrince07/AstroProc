"""End-to-end check of deepskyproc with synthetic raw frames and known truth.

A fake sky (stars of many brightnesses and colours, a nebula whose core
saturates in long exposures) is photographed on two nights with a 300 mm lens
on a small Bayer sensor: tracking drift, a slight rotation, changing sky
transparency, a light-pollution gradient, vignetting with dust shadows, fixed
hot pixels, read and shot noise, 12-bit clipping. Night 1 also has a trailed
frame, a cloudy frame and a satellite trail. A calibration library supplies
bias, darks and two flat sets (one from the right lens setup, one decoy).
The raw and EXIF readers are replaced with fakes; everything else runs for
real through the command line (python -m deepskyproc run ...).

Checks: frame classes and rejections, flat choice, scaled dark, registration
against the true drift, satellite trail removed, noise reduction, review
pause and resume, archival re-run folders, the HDR integration of all
nights (bright core filled from the short exposures at the right brightness),
the finish stage (light-pollution gradient removed, star colours against the
truth, depth-aware crop, outputs, finish-only re-run), resuming with a
target that has no earlier results, lit 'darks' rejected, the dark current
fitted to a warmer night, and the fixed sensor pattern of drifting frames
found and removed, the 'eye' look's star temperatures against the true
star colours, a neutral stretched sky, banding removal (and none where there
is none), and the colour balance falling back to the camera+optics
reference for a field of unusual stars.

Run from the repository root:  python tests/synthetic_check.py
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import ndimage

import os as _os  # noqa: E402
import tempfile as _tempfile  # noqa: E402
# never the user's own gear file: no setups (EXIF + the built-in camera list), like a fresh install
_os.environ["ASTRO_GEAR"] = _os.path.join(_tempfile.mkdtemp(prefix="dsp_gear_"), "no_astro_gear.json")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deepskyproc import frames as F  # noqa: E402

H, W = 800, 1200                      # sensor (Bayer) size
BLACK, CLIP = 128.0, 4095.0
RNG = np.random.default_rng(42)
GAIN = 0.4                            # ADU per electron at ISO 800 (scaled by ISO)

# ---- the sky -------------------------------------------------------------------
N_STARS = 900
SX = RNG.uniform(-300, W + 300, N_STARS)
SY = RNG.uniform(-300, H + 300, N_STARS)
SF = 40.0 * RNG.pareto(1.3, N_STARS) + 6.0                      # e-/s, mostly faint
SC = np.clip(RNG.normal([1.0, 1.0, 1.0], [0.25, 0.0, 0.25], (N_STARS, 3)), 0.4, 1.8)   # colour
NEB = (620.0, 380.0)                                            # nebula centre (sky px)


def scene(xs, ys, exposure, transparency, sigma_psf=1.6, elong=1.0, trail=None):
    """Electrons per pixel (RGB) at sensor coordinates xs, ys (2-D arrays of sky positions)."""
    img = np.zeros(xs.shape + (3,), np.float64)
    # nebula: broad glow + bright core (saturates in long exposures)
    r2 = (xs - NEB[0]) ** 2 + (ys - NEB[1]) ** 2
    neb = 3.0 * np.exp(-r2 / (2 * 90 ** 2)) + 260.0 * np.exp(-r2 / (2 * 7 ** 2))
    img += neb[..., None] * np.array([1.3, 0.8, 1.0])
    return img * exposure * transparency


def render_stars(img, m_sky_to_sensor, exposure, transparency, sigma_psf=1.6, elong=1.0, extra_flux=1.0):
    pts = np.column_stack([SX, SY]) @ m_sky_to_sensor[:, :2].T + m_sky_to_sensor[:, 2]
    r = 7
    for (x, y), f, c in zip(pts, SF, SC, strict=True):
        if not (-r <= x < W + r and -r <= y < H + r):
            continue
        x0, y0 = int(math.floor(x)), int(math.floor(y))
        yy, xx = np.mgrid[y0 - r:y0 + r + 1, x0 - r:x0 + r + 1]
        sx, sy = sigma_psf * elong, sigma_psf
        g = np.exp(-((xx - x) ** 2 / (2 * sx ** 2) + (yy - y) ** 2 / (2 * sy ** 2))) / (2 * math.pi * sx * sy)
        ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
        img[yy[ok], xx[ok]] += (g[ok] * f * exposure * transparency * extra_flux)[:, None] * c


def vignette(kind="right"):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    if kind == "right":
        cx, cy, k = W * 0.52, H * 0.47, 0.35
    else:                                  # decoy: other lens setting, off-centre
        cx, cy, k = W * 0.30, H * 0.65, 0.6
    r2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / ((W / 2) ** 2 + (H / 2) ** 2)
    v = 1 - k * r2
    dust = [(300, 200, 14, 0.12), (900, 600, 18, 0.10), (700, 150, 10, 0.15)] if kind == "right" \
        else [(200, 500, 16, 0.12)]
    for dx, dy, rr, depth in dust:
        v *= 1 - depth * np.exp(-((xx - dx) ** 2 + (yy - dy) ** 2) / (2 * rr ** 2))
    return v


VIG = {"right": vignette("right"), "decoy": vignette("decoy")}
HOT = (RNG.integers(0, H, 150), RNG.integers(0, W, 150), RNG.uniform(5, 60, 150))   # e-/s
# a fixed pattern on the sensor that the calibration frames don't remove (e.g. a flat taken
# another time): per-pixel offsets plus a dust shadow, in ADU, lights only
FPN = RNG.normal(0, 4.0, (H, W))
_yy, _xx = np.mgrid[0:H, 0:W]
FPN -= 25.0 * np.exp(-((_xx - 520) ** 2 + (_yy - 610) ** 2) / (2 * 22.0 ** 2))
BIAS_PATTERN = (RNG.normal(0, 1.5, W)[None, :] + np.zeros((H, 1))).astype(np.float64)
CFA = [[0, 1], [3, 2]]                       # RGGB


def bayer(rgb):
    out = np.empty((H, W), np.float64)
    out[0::2, 0::2] = rgb[0::2, 0::2, 0]
    out[0::2, 1::2] = rgb[0::2, 1::2, 1]
    out[1::2, 0::2] = rgb[1::2, 0::2, 1]
    out[1::2, 1::2] = rgb[1::2, 1::2, 2]
    return out


def make_frame(p: dict) -> np.ndarray:
    rng = np.random.default_rng(p["seed"])
    iso, exp = p["iso"], p["exposure"]
    gain = GAIN * iso / 800
    e = np.zeros((H, W, 3), np.float64)
    if p["kind"] in ("light",):
        m = np.asarray(p["m"])                        # sky -> sensor
        inv = np.linalg.inv(np.vstack([m, [0, 0, 1]]))[:2]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
        sx = inv[0, 0] * xx + inv[0, 1] * yy + inv[0, 2]
        sy = inv[1, 0] * xx + inv[1, 1] * yy + inv[1, 2]
        # a pixel collects light from 1/scale^2 sky pixels: extended light (nebula, sky glow)
        # per pixel grows with that area, a star's total flux does not
        area = 1.0 / abs(np.linalg.det(m[:, :2]))
        e += scene(sx, sy, exp, p["transparency"]) * area
        render_stars(e, m, exp, p["transparency"], elong=p.get("elong", 1.0))
        sky = area * p["sky"] * exp * (1 + 0.4 * (xx / W) + 0.2 * (yy / H))     # light pollution gradient
        e += sky[..., None] * np.array([1.1, 1.0, 0.8])
        if p.get("satellite"):
            d = np.abs((yy - 100) - 0.5 * (xx - 50)) / math.hypot(1, 0.5)
            e += (3000.0 * np.exp(-d ** 2 / 2))[..., None]
        e *= VIG[p.get("flat", "right")][..., None]
    elif p["kind"] == "leak":                          # a 'dark' with light coming in through the optics
        e += p["leak"] * exp * VIG["right"][..., None]
    elif p["kind"] == "flat":
        e += 9000.0 * VIG[p["flat"]][..., None] * np.array([0.8, 1.0, 0.7])
    raw = bayer(e)
    hot = np.zeros((H, W))
    dm = p.get("dark_mult", 1.0)                       # a warmer sensor: more dark current
    hot[HOT[0], HOT[1]] = HOT[2] * exp * dm
    raw = raw + hot + 0.3 * exp * dm                   # dark current
    raw = rng.poisson(np.clip(raw, 0, None)).astype(np.float64) * gain
    raw += BLACK + BIAS_PATTERN + rng.normal(0, 3.0, (H, W))
    if p["kind"] == "light" and p.get("fpn"):
        raw += FPN
    return np.clip(np.round(raw), 0, CLIP).astype(np.float32)


# ---- fake readers ---------------------------------------------------------------
# Each fake raw file holds its frame's recipe as JSON; the frame is rendered when it is read.
# deepskyproc picks these readers up through ASTROCORE_TEST_READERS in every worker process.

def _recipe(path) -> dict:
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    p["time"] = dt.datetime.fromisoformat(p["time"])
    return p


def fake_read_mosaic(path):
    return make_frame(_recipe(path)), {"black": [BLACK] * 4, "white": CLIP, "cfa": CFA, "shape": (H, W),
                                       "clip": CLIP, "binned": 1}


def fake_read_exif(path):
    p = _recipe(path)
    return {"exposure_s": p["exposure"], "iso": p["iso"], "timestamp": p["time"].isoformat(timespec="milliseconds"),
            "camera": "Test Cam", "focal_mm": p.get("focal", 300.0)}


def install(frames_module) -> None:
    frames_module.read_mosaic = fake_read_mosaic
    frames_module.read_exif = fake_read_exif


def sim(m_base, drift, rot_deg=0.0, scale=1.0):
    a = math.radians(rot_deg)
    c, s = scale * math.cos(a), scale * math.sin(a)
    return np.array([[c, -s, m_base[0] + drift[0]], [s, c, m_base[1] + drift[1]]])


def add(lib: Path, rel: str, **p):
    path = lib / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    global _N_ADDED
    p.setdefault("seed", _N_ADDED + 7)
    _N_ADDED += 1
    rec = dict(p, time=p["time"].isoformat())
    path.write_text(json.dumps(rec), encoding="utf-8")
    return str(path)


_N_ADDED = 0


def build_library(lib: Path) -> dict:
    truth = {"n1_30": [], "n2_60": [], "n1_4": []}
    t = dt.datetime(2024, 1, 10, 21, 0, 0)
    # night 1: 12 lights at 30 s (+ trailed, cloudy, satellite), 6 at 2 s
    for i in range(14):
        drift = (3.0 * i, -2.0 * i)                  # steady drift, no dithering
        p = dict(kind="light", iso=800, exposure=30.0, time=t + dt.timedelta(seconds=35 * i),
                 m=sim((0, 0), drift, 0.01 * i).tolist(), transparency=1.0 - 0.02 * (i % 4), sky=6.0, fpn=True)
        name = f"IMG_{1000 + i}.CR2"
        if i == 5:
            p["elong"] = 2.6
            name = "IMG_1005.CR2"            # trailed (wind)
        if i == 8:
            p["transparency"] = 0.15          # cloud
        if i == 11:
            p["satellite"] = True
        path = add(lib, f"M99 - Test Nebula/2024-01-10/{name}", **p)
        truth["n1_30"].append({"path": path, "m": p["m"], "i": i})
    for i in range(6):
        m = sim((0, 0), (12 + 0.3 * i, -8 - 0.2 * i), 0.15).tolist()
        path = add(lib, f"M99 - Test Nebula/2024-01-10/short/IMG_{1100 + i}.CR2", kind="light", iso=800, exposure=4.0,
                   time=t + dt.timedelta(seconds=600 + 5 * i), m=m, transparency=1.0, sky=6.0,
                   satellite=(i == 3))         # a trail in a small (6-frame) stack too
        truth["n1_4"].append({"path": path, "m": m, "i": i})
    # darks taken in the target folder at the end of night 1 (no folder hint: classified from pixels)
    for i in range(6):
        add(lib, f"M99 - Test Nebula/2024-01-10/IMG_{1200 + i}.CR2", kind="dark", iso=800, exposure=30.0,
            time=t + dt.timedelta(seconds=900 + 35 * i))
    # night 2: rotated, shifted, 0.8x scale (as with a focal reducer), 60 s, other sky
    t2 = dt.datetime(2024, 1, 14, 2, 30, 0)                 # after midnight: belongs to the night of the 13th
    for i in range(8):
        p = dict(kind="light", iso=800, exposure=60.0, time=t2 + dt.timedelta(seconds=65 * i),
                 m=sim((160, 60), (0.5 * i, 0.4 * i), 2.5, scale=0.8).tolist(), transparency=0.9, sky=4.0,
                 dark_mult=1.5)                         # a warmer night than the library darks
        path = add(lib, f"M99 - Test Nebula/2024-01-13/IMG_{2000 + i}.CR2", **p)
        truth["n2_60"].append({"path": path, "m": p["m"], "i": i})
    # 'darks' with the cover on but light leaking in: must not be used as darks
    for i in range(6):
        add(lib, f"M99 - Test Nebula/2024-01-13/IMG_{2100 + i}.CR2", kind="leak", leak=0.4, iso=800,
            exposure=60.0, time=t2 + dt.timedelta(seconds=900 + 65 * i), dark_mult=1.5)
    # calibration library
    tc = dt.datetime(2024, 1, 11, 9, 0, 0)
    for i in range(8):
        add(lib, f"Cameras/Test Cam/Bias/Iso-800/IMG_{3000 + i}.CR2", kind="bias", iso=800, exposure=1 / 4000,
            time=tc + dt.timedelta(seconds=i), focal=300.0)
    for i in range(6):
        add(lib, f"Cameras/Test Cam/Darks/Iso-800_60s/IMG_{3100 + i}.CR2", kind="dark", iso=800, exposure=60.0,
            time=tc + dt.timedelta(seconds=70 * i), focal=300.0)
    for i in range(6):
        add(lib, f"Cameras/Test Cam/Flats/Iso-800_300mm/IMG_{3200 + i}.CR2", kind="flat", flat="right", iso=800,
            exposure=1 / 50, time=tc + dt.timedelta(days=5, seconds=i), focal=300.0)
        add(lib, f"Cameras/Test Cam/Flats/Iso-800_300mm_old/IMG_{3300 + i}.CR2", kind="flat", flat="decoy", iso=800,
            exposure=1 / 50, time=tc + dt.timedelta(days=1, seconds=i), focal=300.0)
    for i in range(6):
        add(lib, f"Cameras/Test Cam/Dark Flats/Iso-800_1by50/IMG_{3400 + i}.CR2", kind="dark", iso=800,
            exposure=1 / 50, time=tc + dt.timedelta(days=5, seconds=10 + i), focal=300.0)
    return truth


# ---- checks ---------------------------------------------------------------------
FAILS: list[str] = []


def check(cond, msg):
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)


def runs_of(base: Path) -> list[Path]:
    """The stamped run folders of a night or of `combined`, oldest first (every run gets one)."""
    from astrocore.sessions import run_folders
    return [p for p in run_folders(base) if p != base]


def first_run(base: Path) -> Path:
    """The first run's folder: <base>_processed-<date-time>_v<version>."""
    found = runs_of(base)
    return found[0] if found else base


def run_cli(argv):
    from deepskyproc.cli import main
    print("\n$ deepskyproc " + " ".join(argv))
    return main(argv)


def main() -> int:
    import multiprocessing as mp
    import os
    try:
        mp.set_start_method(os.environ.get("DEEPSKYPROC_TEST_START", "spawn"), force=True)
    except RuntimeError:
        pass
    os.environ["ASTROCORE_TEST_READERS"] = str(Path(__file__).resolve())
    install(F)
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / "Astrophotography"
        truth = build_library(lib)
        base = ["--root", str(lib), "--workers", "2", "--set", "inventory.flat_check_frames=3"]

        code = run_cli(["run", *base, "--review"])
        check(code == 3, f"run --review pauses after the inventory (exit {code})")
        b1 = lib / "_processed" / "M99 - Test Nebula" / "2024-01-10"
        b2 = lib / "_processed" / "M99 - Test Nebula" / "2024-01-13"
        from deepskyproc import __version__ as ver
        check(not b1.exists() and len(runs_of(b1)) == 1 and runs_of(b1)[0].name.endswith(f"_v{ver}"),
              f"the first run is stamped with the date and version: {[p.name for p in runs_of(b1)]}")
        n1, n2 = first_run(b1), first_run(b2)
        s1 = json.loads((n1 / "summary.json").read_text())
        s2 = json.loads((n2 / "summary.json").read_text())
        check(s2["night"] == "2024-01-13", "frames after midnight belong to the night before")
        c = s1["counts"]
        check(c.get("dark") == 6, f"6 darks found in the target folder by their pixels ({c})")
        check(c.get("reject") == 2, f"2 frames rejected ({c})")
        import csv
        rows = {Path(r["path"]).name: r for r in csv.DictReader(open(n1 / "manifest.csv"))}
        check(rows["IMG_1005.CR2"]["cls"] == "reject" and "elongated" in rows["IMG_1005.CR2"]["quality"],
              f"trailed frame rejected: {rows['IMG_1005.CR2']['quality']} (elongation {rows['IMG_1005.CR2']['elong']}, "
              f"others ~{rows['IMG_1004.CR2']['elong']})")
        check(rows["IMG_1008.CR2"]["cls"] == "reject" and "few stars" in rows["IMG_1008.CR2"]["quality"],
              f"cloudy frame rejected: {rows['IMG_1008.CR2']['quality']}")
        check(rows["IMG_1011.CR2"]["cls"] == "light", "satellite frame kept (the stack rejects the trail)")
        plan = {r["group"]: r for r in csv.DictReader(open(n1 / "calibration_plan.csv"))}
        g30, g2 = plan["300mm_ISO800_30s"], plan["300mm_ISO800_4s"]
        check(g30["dark"].startswith("night 2024-01-10/dark"), f"30 s lights use the same night's darks: {g30['dark']}")
        check(g30["flat"].endswith("Iso-800_300mm"), f"flat check picks the matching flat over the closer decoy: "
                                                      f"{g30['flat']} ({g30['flat_alternatives']})")
        check(g30["flat_dark"].endswith("Iso-800_1by50"), f"flat calibrated with the dark flats: {g30['flat_dark']}")
        check(g2["dark_scale"] not in ("", None), f"4 s lights get a scaled dark: {g2['dark']} x{g2['dark_scale']}")
        check((n1 / "contact_sheets" / "light.jpg").exists(), "contact sheets written")
        rows2 = {Path(r["path"]).name: r for r in csv.DictReader(open(n2 / "manifest.csv", encoding="utf-8"))}
        leaks = [rows2[f"IMG_{2100 + i}.CR2"] for i in range(6)]
        check(all(r["cls"] == "reject" and "caught light" in r["notes"] for r in leaks),
              f"'darks' with a light leak rejected ({[r['cls'] for r in leaks]}, lit "
              f"{[round(float(r['lit']), 1) for r in leaks][:3]} ADU)")
        plan2 = {r["group"]: r for r in csv.DictReader(open(n2 / "calibration_plan.csv", encoding="utf-8"))}
        check(plan2["300mm_ISO800_60s"]["dark"].startswith("Cameras/"),
              f"night 2 uses the library dark instead: {plan2['300mm_ISO800_60s']['dark']}")

        # hand edit survives: mark one more frame as skip
        lines = (n1 / "manifest.csv").read_text().splitlines()
        hdr = lines[0].split(",")
        ci = hdr.index("cls")
        for k, ln in enumerate(lines):
            if "IMG_1013.CR2" in ln:
                parts = ln.split(",")
                parts[ci] = "skip"
                lines[k] = ",".join(parts)
        (n1 / "manifest.csv").write_text("\n".join(lines) + "\n")

        code = run_cli(["run", *base, "--from", "calibrate", "--review"])
        check(code == 3, f"run --from calibrate --review pauses after stacking (exit {code})")
        st = list(csv.DictReader(open(n1 / "stacks" / "stacks.csv")))
        by = {r["group"]: r for r in st}
        check(set(by) == {"300mm_ISO800_30s", "300mm_ISO800_4s"}, f"night 1 stacks: {sorted(by)}")
        check(by["300mm_ISO800_30s"]["frames"] == "11", f"30 s stack uses 11 frames (14 - 2 rejected - 1 skipped): "
                                                         f"{by['300mm_ISO800_30s']['frames']}")
        rep = json.loads((n1 / "stacks" / "300mm_ISO800_30s" / "report.json").read_text())
        # registration vs truth: the true sensor->reference transform maps star positions exactly
        ref_m = next(t["m"] for t in truth["n1_30"] if t["path"] == rep["reference"])
        errs = []
        for fr in rep["frames"]:
            tm = next(t["m"] for t in truth["n1_30"] if t["path"] == fr["path"])
            # sensor point of frame -> sky -> reference sensor
            a = np.vstack([np.asarray(ref_m), [0, 0, 1]]) @ np.linalg.inv(np.vstack([np.asarray(tm), [0, 0, 1]]))
            for x, y in ((100.0, 100.0), (1100.0, 700.0), (600.0, 400.0)):
                p_true = a[:2] @ [x, y, 1]
                p_est = np.asarray(fr["m"]) @ [x, y, 1]
                errs.append(float(np.hypot(*(p_true - p_est))))
        check(max(errs) < 0.15, f"registration error vs truth: max {max(errs):.3f} px, median {np.median(errs):.3f} px")
        check(rep["noise_reduction"] > 0.75 * rep["noise_reduction_ideal"],
              f"noise reduction x{rep['noise_reduction']:.2f} (ideal x{rep['noise_reduction_ideal']:.2f})")
        from deepskyproc.render import read_float
        stack = read_float(n1 / "stacks" / "300mm_ISO800_30s" / "stack_float32.tif")
        # satellite trail position in the reference frame: y - 100 = 0.5 (x - 50) in the satellite frame's sensor coords
        def trail_residual(stack, ref_m, sat_m):
            a = np.vstack([np.asarray(ref_m), [0, 0, 1]]) @ np.linalg.inv(np.vstack([np.asarray(sat_m), [0, 0, 1]]))
            xs = np.arange(200, 1000, 7.0)
            pts = (a[:2] @ np.vstack([xs, 100 + 0.5 * (xs - 50), np.ones_like(xs)])).T
            on = np.array([stack[int(round(y)), int(round(x))].mean() for x, y in pts])
            off = np.array([stack[int(round(y)) + 12, int(round(x))].mean() for x, y in pts])
            return float(np.median(on - off))

        sat_m = next(t["m"] for t in truth["n1_30"] if t["i"] == 11)
        diff = trail_residual(stack, ref_m, sat_m)
        noise = float(np.median(rep["stack_noise_rgb_8px"])) * 8
        check(abs(diff) < 3 * noise, f"satellite trail removed (11 frames): on-trail minus beside = {diff:.2f} ADU "
                                     f"(pixel noise ~{noise:.2f})")
        check(rep["rejected_fraction"] < 0.01, f"few good pixels rejected: {rep['rejected_fraction'] * 100:.3f}%")
        t30 = rep.get("trails") or {}
        sat_name = Path(next(t["path"] for t in truth["n1_30"] if t["i"] == 11)).name
        check(t30.get("mode") == "mask" and [b["frame"] for b in t30.get("by_frame", [])] == [sat_name]
              and t30.get("frames_discarded") == 0,
              f"trail report (11 frames): {t30.get('frames_with_trails')} frame(s) {[b['frame'] for b in t30.get('by_frame', [])]}, "
              f"{100 * (t30.get('masked_fraction') or 0):.2f} % of values masked")
        nt2 = sum((json.loads(p.read_text()).get("trails") or {}).get("trails", 0)
                  for p in (n2 / "stacks").glob("*/report.json")) if n2.exists() else -1
        check(nt2 == 0, f"no trails found on night 2, which has none ({nt2}; the nebula's core is not one)")
        rep4 = json.loads((n1 / "stacks" / "300mm_ISO800_4s" / "report.json").read_text())
        st4 = read_float(n1 / "stacks" / "300mm_ISO800_4s" / "stack_float32.tif")
        ref4 = next(t["m"] for t in truth["n1_4"] if t["path"] == rep4["reference"])
        sat4 = next(t["m"] for t in truth["n1_4"] if t["i"] == 3)
        diff4 = trail_residual(st4, ref4, sat4)
        noise4 = float(np.median(rep4["stack_noise_rgb_8px"])) * 8
        check(abs(diff4) < 3 * noise4, f"satellite trail removed (6 frames): on-trail minus beside = {diff4:.2f} ADU "
                                       f"(pixel noise ~{noise4:.2f}; the trail is ~1200 ADU in its frame)")
        # fixed sensor pattern measured from the drifting night-1 lights
        rep30 = json.loads((n1 / "stacks" / "300mm_ISO800_30s" / "report.json").read_text())
        pf = n1 / "stacks" / "300mm_ISO800_30s" / "pattern.npy"
        if pf.exists():
            pat = np.load(pf).astype(np.float32)
            truth_p = FPN / VIG["right"]                # in flat-fielded units, as the pattern is
            inner = (slice(40, H - 40), slice(40, W - 40))
            hp_t = truth_p - ndimage.gaussian_filter(truth_p, W / 48)
            cc = float(np.corrcoef(pat[inner].ravel(), hp_t[inner].ravel())[0, 1])
        else:
            cc = float("nan")
        check(rep30["fixed_pattern"].get("used") and cc > 0.6,
              f"fixed sensor pattern found and removed (correlation with the truth {cc:.2f}; "
              f"{rep30['fixed_pattern']})")
        # the calibration check: FPN's dust shadow (520, 610), which the flat doesn't have, is found there
        dust = [f for f in rep30.get("calibration_check", []) if f["kind"] == "dust_uncovered"]
        spots = [sp for f in dust for sp in f["spots"]]
        near = [sp for sp in spots if abs(sp["x"] - 520 / W) < 0.04 and abs(sp["y"] - 610 / H) < 0.04]
        inv_cc = json.loads((n1 / "summary.json").read_text()).get("calibration_check", [])
        age = [f for f in inv_cc if f["kind"] == "flat_age" and f["group"] == "300mm_ISO800_30s"]
        check(bool(age) and age[0]["days_from_lights"] == 6 and age[0]["level"] == "info"
              and "shot 6 days from the lights" in dust[0]["message"] if dust else False,
              f"calibration check: the flat's age against the lights, in the inventory and with the dust "
              f"({[f['message'] for f in age]})")
        check(bool(near) and len(spots) == 1 and near[0]["where"] == "bottom-centre" and dust[0]["level"] == "warning"
              and (n1 / "stacks" / "300mm_ISO800_30s" / "calibration_check.jpg").exists(),
              f"calibration check: the dust shadow the flat misses is found where it is, nothing else "
              f"(the nebula's core is left out) "
              f"({[(sp['where'], sp['x'], sp['y'], sp['depth']) for sp in spots]})")
        # the session health report: night 1's 30 s frames drift steadily, never dithered
        sh = json.loads((n1 / "session_health.json").read_text()) if (n1 / "session_health.json").exists() else {}
        drift = [f for f in sh.get("findings", []) if f["kind"] == "drift" and f["group"] == "300mm_ISO800_30s"]
        check(sh.get("stage") == "stack" and bool(drift) and 35 < drift[0]["drift_px"] < 60
              and "never dithered" in drift[0]["message"] and (n1 / "session_health.md").exists(),
              f"session health: the steady drift without dithering is found after stacking "
              f"({[f['message'] for f in sh.get('findings', [])]})")
        # the capture advice: night 1's 4 s subs are read-noise limited, its frames never dithered
        ca = json.loads((n1 / "capture_advice.json").read_text()) if (n1 / "capture_advice.json").exists() else {}
        by = {(a["group"], a["kind"]): a for a in ca.get("advice", [])}
        s4, s30 = by.get(("300mm_ISO800_4s", "sub_length"), {}), by.get(("300mm_ISO800_30s", "sub_length"), {})
        check(s4.get("level") == "change" and s4.get("sky_to_read_variance", 99) < 3 and s4.get("suggested_s", 0) >= 20
              and s30.get("sky_to_read_variance", 0) > s4.get("sky_to_read_variance", 99)
              and by.get(("300mm_ISO800_30s", "dither"), {}).get("level") == "change"
              and by.get(("300mm_ISO800_30s", "sampling"), {}).get("verdict") == "well"
              and (n1 / "capture_advice.md").exists(),
              f"capture advice: the 4 s subs are read-noise limited, longer subs advised, dithering advised "
              f"({[a['message'] for a in ca.get('advice', []) if a['level'] == 'change']})")
        # the optics history (astrocore.history): a row per night and light group in the library's CSV
        from astrocore import history
        hrows = history.read(history.path(lib / "_processed"))
        n1rows = [r for r in hrows if r["run"].endswith(n1.name) and r["tool"] == "deepskyproc"]
        oh = json.loads((n1 / "optics_history.json").read_text()) if (n1 / "optics_history.json").exists() else {}
        check({r["group"] for r in n1rows} >= {"300mm_ISO800_30s", "300mm_ISO800_4s"}
              and all(r["fwhm_px"] > 0 and r["frames"] >= 3 for r in n1rows)
              and len({history._key(r) for r in hrows}) == len(hrows)
              and oh.get("rows") and (n1 / "optics_history.md").exists(),
              f"optics history: night 1's light groups in _processed\\_calibration\\optics_history.csv "
              f"({[(r['night'], r['group'], round(r['fwhm_px'], 2)) for r in hrows]})")
        r60 = json.loads((n2 / "stacks" / "300mm_ISO800_60s" / "report.json").read_text())
        ks = [f["dark_k"] for f in r60["frames"] if f.get("dark_k") is not None]
        check(ks and 1.35 < float(np.median(ks)) < 1.65,
              f"dark current fitted to a warmer night: x{float(np.median(ks)) if ks else float('nan'):.2f} "
              "the library dark (truth x1.5)")
        check((n1 / "stacks" / "300mm_ISO800_30s" / "preview.jpg").exists() and
              (n1 / "stacks" / "300mm_ISO800_30s" / "stack.fits").stat().st_size > H * W * 12,
              "stack outputs: preview and FITS")

        code = run_cli(["run", *base, "--from", "integrate"])
        check(code == 0, f"integrate finishes (exit {code})")
        cbase = lib / "_processed" / "M99 - Test Nebula" / "combined"
        check(not cbase.exists() and len(runs_of(cbase)) == 1, f"combined is stamped too: {runs_of(cbase)}")
        cdir = first_run(cbase) / "300mm"
        rep = json.loads((cdir / "report.json").read_text())
        check(len(rep["stacks"]) == 3, f"3 stacks integrated: {[(s['night'], s['group']) for s in rep['stacks']]}")
        refrow = next(s for s in rep["stacks"] if s["is_reference"])
        check(refrow["group"] == "300mm_ISO800_60s", f"reference = most total exposure: {refrow['group']}")
        for s in rep["stacks"]:
            if s["is_reference"]:
                continue
            # per pixel: exposure ratio / scale^2 (night 2 pixels cover 1/0.8^2 more sky), times the
            # transparency ratio (night 2: 0.9, night 1: ~0.97) -> about 0.93 of exposure / scale^2
            want = s["expected_from_exposure_iso"] / s["scale"] ** 2
            ratio = s["brightness_factor"] / want
            check(abs(s["scale"] - 0.8) < 0.005, f"{s['group']}: scale between nights {s['scale']:.4f} (truth 0.8)")
            check(0.85 < ratio < 1.02, f"{s['group']}: brightness factor {s['brightness_factor']:.3f} vs exposure "
                                       f"ratio / scale^2 {want:.3f} (x{ratio:.3f}; sky transparency differs)")
            # truth: night 2 is turned 2.5 deg; the night-1 stack's reference frame has its own small rotation
            key = "n1_30" if s["group"].endswith("30s") else "n1_4"
            r1 = json.loads((n1 / "stacks" / s["group"] / "report.json").read_text())["reference"]
            m1 = next(t["m"] for t in truth[key] if t["path"] == r1)
            want = 2.5 - math.degrees(math.atan2(m1[1][0], m1[0][0]))
            check(abs(s["rotation_deg"] - want) < 0.02, f"{s['group']}: rotation between nights "
                                                        f"{s['rotation_deg']:.3f} deg (truth {want:.3f})")
        comb = read_float(cdir / "combined_float32.tif")
        # the calibration check: FPN's dust shadow (520, 610), which the flat doesn't have, is found there
        dust = [f for f in rep30.get("calibration_check", []) if f["kind"] == "dust_uncovered"]
        spots = [sp for f in dust for sp in f["spots"]]
        near = [sp for sp in spots if abs(sp["x"] - 520 / W) < 0.04 and abs(sp["y"] - 610 / H) < 0.04]
        inv_cc = json.loads((n1 / "summary.json").read_text()).get("calibration_check", [])
        age = [f for f in inv_cc if f["kind"] == "flat_age" and f["group"] == "300mm_ISO800_30s"]
        check(bool(age) and age[0]["days_from_lights"] == 6 and age[0]["level"] == "info"
              and "shot 6 days from the lights" in dust[0]["message"] if dust else False,
              f"calibration check: the flat's age against the lights, in the inventory and with the dust "
              f"({[f['message'] for f in age]})")
        check(bool(near) and len(spots) == 1 and near[0]["where"] == "bottom-centre" and dust[0]["level"] == "warning"
              and (n1 / "stacks" / "300mm_ISO800_30s" / "calibration_check.jpg").exists(),
              f"calibration check: the dust shadow the flat misses is found where it is, nothing else "
              f"(the nebula's core is left out) "
              f"({[(sp['where'], sp['x'], sp['y'], sp['depth']) for sp in spots]})")
        r60 = json.loads((n2 / "stacks" / "300mm_ISO800_60s" / "report.json").read_text())
        ref_m = next(t["m"] for t in truth["n2_60"] if t["path"] == r60["reference"])
        cx, cy = np.asarray(ref_m) @ [NEB[0], NEB[1], 1]
        with np.load(n2 / "stacks" / "300mm_ISO800_60s" / "maps.npz") as maps:   # closed: Windows can't
            sat_core = float(maps["saturated"][int(cy), int(cx)])                # delete an open file
        check(sat_core > 0.9, f"nebula core saturated in the 60 s frames (saturated fraction {sat_core:.2f})")
        # truth in reference units: core profile relative to a point 25 px out (both from the scene model)
        prof = []
        for rr in (0, 25):
            sky = scene(np.array([[NEB[0] + rr]]), np.array([[NEB[1]]]), 1.0, 1.0)[0, 0].mean()
            prof.append(sky)
        true_ratio = prof[0] / prof[1]
        v0 = comb[int(round(cy)) - 1:int(round(cy)) + 2, int(round(cx)) - 1:int(round(cx)) + 2].mean(axis=(0, 1))
        a = math.radians(2.5)
        ox, oy = 0.8 * 25 * math.cos(a), 0.8 * 25 * math.sin(a)
        v1 = comb[int(round(cy + oy)) - 1:int(round(cy + oy)) + 2, int(round(cx + ox)) - 1:int(round(cx + ox)) + 2].mean(axis=(0, 1))
        # sky level from a ring 300 px around the nebula (a linear gradient averages out)
        ring = [np.asarray(ref_m) @ [NEB[0] + 300 * math.cos(q), NEB[1] + 300 * math.sin(q), 1]
                for q in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
        ring = [(x, y) for x, y in ring if 20 < x < W - 20 and 20 < y < H - 20]
        bgv = np.mean([np.median(comb[int(y) - 6:int(y) + 7, int(x) - 6:int(x) + 7].reshape(-1, 3), axis=0)
                       for x, y in ring], axis=0)
        meas = float((v0 - bgv).mean() / max((v1 - bgv).mean(), 1e-9))
        check(abs(meas / true_ratio - 1) < 0.1, f"HDR core: centre/25px brightness {meas:.1f} (truth {true_ratio:.1f}) "
                                                "filled from the 4 s stack")
        check((cdir / "preview_hdr.jpg").exists() and (cdir / "contribution.jpg").exists(),
              "integrate outputs: previews and contribution map")

        # ---- finish (ran after integrate in the same run)
        fdir = cdir / "finished"
        frep = json.loads((fdir / "report.json").read_text())
        check(frep["chromatic_aberration"].get("applied") is False,
              f"no colour-fringe correction where there are no fringes ({frep['chromatic_aberration']})")
        check(all((fdir / f).exists() for f in ("natural.jpg", "hdr.jpg", "enhanced.jpg", "natural.tif",
                                               "linear_calibrated_float32.tif", "compare.jpg",
                                               "background_model.jpg")) and (cdir.parent / "finish.json").exists(),
              "finish outputs: natural, hdr, enhanced, linear calibrated, diagnostics")
        with np.load(cdir / "maps.npz") as z:
            wmap = z["weight"].astype(np.float32)
        (r0, r1), (c0, c1) = frep["crop"]["rows"], frep["crop"]["cols"]
        inside_w = wmap[r0:r1, c0:c1]
        check(wmap.shape == comb.shape[:2] and float(np.percentile(inside_w, 0.5)) >= 0.25,
              f"crop keeps only well-covered sky (weight map; lowest kept depth "
              f"{float(np.percentile(inside_w, 0.5)):.2f} of full)")
        lin = read_float(fdir / "linear_calibrated_float32.tif")
        ncx, ncy = cx - c0, cy - r0

        def sky_cells(img, ox, oy):
            # median sky in a grid of cells away from the nebula (stars ignored by the median)
            out = []
            for yy in range(20, lin.shape[0] - 60, 60):
                for xx in range(20, lin.shape[1] - 60, 60):
                    if math.hypot(xx + 30 - ncx, yy + 30 - ncy) < 260:
                        continue
                    out.append(np.median(img[oy + yy:oy + yy + 60, ox + xx:ox + xx + 60].mean(axis=2)))
            return np.array(out)
        before, after = sky_cells(comb, c0, r0), sky_cells(lin, 0, 0)
        nz_sky = float(frep["noise"]["before"])
        span_b = float(np.percentile(before, 95) - np.percentile(before, 5))
        span_a = float(np.percentile(after, 95) - np.percentile(after, 5))
        check(span_a < 0.2 * span_b and abs(float(np.median(after))) < 2 * nz_sky,
              f"light-pollution gradient removed: sky range {span_b:.4g} -> {span_a:.4g}, "
              f"sky level {float(np.median(after)):.2g} (noise {nz_sky:.2g})")
        # star colours: measured R/G and B/G against the true star colours (the median star is white)
        pts = np.column_stack([SX, SY, np.ones(N_STARS)]) @ np.asarray(ref_m).T
        sel = [i for i, (x, y) in enumerate(pts)
               if 30 < x - c0 < lin.shape[1] - 30 and 30 < y - r0 < lin.shape[0] - 30 and SF[i] > 60
               and math.hypot(x - cx, y - cy) > 200]
        from deepskyproc import stars as ST
        fl = np.stack([ST.aperture_flux(lin[..., k], pts[sel, 0] - c0, pts[sel, 1] - r0, 6.0)
                       for k in range(3)], axis=1)
        good = (fl > 0).all(axis=1)
        mr = np.median((fl[good, 0] / fl[good, 1]) / (SC[sel][good, 0] / SC[sel][good, 1]))
        mb = np.median((fl[good, 2] / fl[good, 1]) / (SC[sel][good, 2] / SC[sel][good, 1]))
        check(abs(mr - 1) < 0.06 and abs(mb - 1) < 0.06,
              f"star colours calibrated: R/G x{mr:.3f}, B/G x{mb:.3f} of the truth ({int(good.sum())} stars, "
              f"star balance {frep['colour']['star_gains']})")
        # stars in their true colour (the natural look's default, and the 'eye' look): each star
        # recoloured from its temperature; hotter (bluer) stars must come out hotter
        sc_rows = list(csv.DictReader(open(fdir / "star_colours.csv", encoding="utf-8"))) \
            if (fdir / "star_colours.csv").exists() else []
        pts_c = pts[:, :2] - [c0, r0]
        tt, ci_true = [], []
        for row in sc_rows:
            x, y = float(row["x"]), float(row["y"])
            d = np.hypot(pts_c[:, 0] - x, pts_c[:, 1] - y)
            j = int(np.argmin(d))
            if d[j] < 1.5 and SF[j] > 60 and math.hypot(pts[j, 0] - cx, pts[j, 1] - cy) > 200:
                tt.append(math.log(float(row["temperature_k"])))
                ci_true.append(math.log(SC[j, 2] / SC[j, 0]))
        rho = float(np.corrcoef(tt, ci_true)[0, 1]) if len(tt) > 10 else float("nan")
        check(rho > 0.8,
              f"true star colours: star temperatures follow the true star colours (correlation {rho:.2f}, {len(tt)} stars; "
              f"{frep['star_colour'].get('temperature_k')})")
        nat = read_float(fdir / "natural.tif") / 65535.0
        if True:
            skyv = float(np.median(nat.mean(axis=2)))
            core = float(nat[int(round(ncy)), int(round(ncx))].mean())
            check(0.03 < skyv < 0.12 and core > 0.8 and nat.max() <= 1.0,
                  f"natural stretch: dark sky at {skyv:.3f} ({255 * skyv:.0f} of 255), nebula core {core:.2f}, "
                  "nothing above white")
            check(frep.get("sky_cleanup", {}).get("applied") and
                  frep["sky_cleanup"]["sky_noise_after"] < 0.6 * frep["sky_cleanup"]["sky_noise_before"],
                  f"sky cleaned for the pictures: {frep.get('sky_cleanup')}")
            Ln = nat.mean(axis=2)
            skym = (Ln > 0) & (Ln < np.percentile(Ln[Ln > 0], 50))
            skyc = np.median(nat[skym], axis=0)
            check(float(np.max(skyc) / max(np.min(skyc), 1e-6)) < 1.06,
                  f"the stretched sky is neutral grey: RGB {np.round(skyc, 3).tolist()}")
            check(frep["banding"]["rows"] is False and frep["banding"]["columns"] is False,
                  f"no banding found where there is none ({frep['banding']})")

        # archival: re-running a finished stage makes a stamped folder and keeps the old one
        code = run_cli(["run", *base, "--from", "stack", "--night", "2024-01-13", "--set", "stack.clip_sigma=2.5"])
        reruns = [p.name for p in runs_of(b2) if p != n2]
        check(code == 0 and len(reruns) == 1, f"re-run went to a new folder: {reruns}")
        if reruns:
            info = json.loads((n2.parent / reruns[0] / "session.json").read_text())
            check("calibration" in info["reused"] and "inventory" in info["reused"],
                  f"re-run reuses inventory and calibration: {sorted(info['reused'])}")
        check((n2 / "stacks" / "stacks.csv").exists(), "original night folder kept")
        combs = [p.name for p in runs_of(cbase)]
        check(len(combs) == 2 and combs[0] == cdir.parent.name, f"integrate re-run in a new combined folder: {combs}")

        # finish only: a new combined folder that refers to the newest integration
        newest_int = cdir.parent.parent / combs[-1]
        code = run_cli(["run", *base, "--from", "finish", "--set", "finish.looks=[\"natural\"]"])
        combs2 = [p.name for p in runs_of(cbase)]
        new_dirs = [c for c in combs2 if c not in combs]
        check(code == 0 and len(new_dirs) == 1, f"finish-only re-run in a new combined folder: {new_dirs}")
        if new_dirs:
            nd = cdir.parent.parent / new_dirs[0]
            info = json.loads((nd / "session.json").read_text())
            check(info["reused"].get("integrate") == str(newest_int) and (nd / "300mm" / "finished" / "natural.jpg").exists()
                  and not (nd / "integrate.json").exists() and (newest_int / "300mm" / "finished" / "hdr.jpg").exists(),
                  f"it finishes the newest integration ({Path(info['reused'].get('integrate', '')).name}) "
                  "and keeps the earlier finish")

        # ---- choosing what to process: list and --only (AstroProc's Choose... dialog)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = run_cli(["list", "--root", str(lib), "--json"])
        evs = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip().startswith("{")]
        its = next((e["items"] for e in evs if e["event"] == "items"), [])
        ids = {i["id"]: i for i in its}
        check(code == 0 and {"M99 - Test Nebula", "M99 - Test Nebula/2024-01-10", "M99 - Test Nebula/2024-01-13"}
              <= set(ids) and ids["M99 - Test Nebula/2024-01-13"]["parent"] == "M99 - Test Nebula"
              and (ids["M99 - Test Nebula/2024-01-13"]["done"] or "").startswith("2024-01-13_processed-"),
              f"list: targets and nights, with their newest run folder ({sorted(ids)})")
        before = [p.name for p in runs_of(cbase)]
        code = run_cli(["integrate", *base, "--only", "M99 - Test Nebula/2024-01-13"])
        new_c = [p for p in runs_of(cbase) if p.name not in before]
        info = json.loads((new_c[0] / "session.json").read_text()) if new_c else {}
        ij = json.loads((new_c[0] / "integrate.json").read_text()) if new_c and (new_c[0] / "integrate.json").exists() else {}
        check(code == 0 and len(new_c) == 1 and info.get("nights") == ["2024-01-13"] and info.get("nights_chosen") is True
              and ij.get("nights") == ["2024-01-13"],
              f"--only one night: combined from that night alone ({info.get('nights')}, {ij.get('nights')}, "
              f"{[p.name for p in new_c]}, before {before})")
        check(run_cli(["integrate", *base, "--only", "M99 - Test Nebula/2099-01-01"]) == 2
              and run_cli(["integrate", *base, "--only", "No Such Target"]) == 2, "--only a name that isn't there: exit 2")

        # resuming (--from calibrate) with a target that was never inventoried runs its inventory too
        t3 = dt.datetime(2024, 2, 2, 22, 0, 0)
        for i in range(6):
            add(lib, f"M98 - Late Target/IMG_{4000 + i}.CR2", kind="light", iso=800, exposure=60.0,
                time=t3 + dt.timedelta(seconds=65 * i), m=sim((40, 20), (0.4 * i, 0.3 * i), 1.0).tolist(),
                transparency=1.0, sky=5.0)
        code = run_cli(["run", *base, "--from", "calibrate", "--target", str(lib / "M98 - Late Target"),
                        "--set", "finish.looks=[\"natural\"]"])
        n3 = first_run(lib / "_processed" / "M98 - Late Target" / "2024-02-02")
        info = json.loads((n3 / "session.json").read_text()) if (n3 / "session.json").exists() else {}
        check(code == 0 and (n3 / "manifest.csv").exists() and (n3 / "stacks" / "stacks.csv").exists()
              and "inventory" in info.get("stages_run", []),
              f"a target with no inventory yet runs it when resuming from calibrate (exit {code}, "
              f"stages {info.get('stages_run')})")
        check((first_run(lib / "_processed" / "M98 - Late Target" / "combined") / "300mm" / "finished"
               / "natural.jpg").exists(),
              "...and is integrated and finished")

        # sorting again goes to a new folder and keeps the hand edits
        newest2 = runs_of(b2)[-1]
        mf = newest2 / "manifest.csv"
        if not mf.exists():
            mf = n2 / "manifest.csv"
        rows = list(csv.DictReader(open(mf, encoding="utf-8")))
        target = next(r for r in rows if r["cls"] == "light")
        target["cls"] = "skip"
        with open(mf, "w", newline="", encoding="utf-8") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            wr.writeheader()
            wr.writerows(rows)
        before_dirs = {p.name for p in n2.parent.iterdir()}
        code = run_cli(["inventory", *base, "--night", "2024-01-13"])
        new_dirs = [p for p in n2.parent.iterdir() if p.name not in before_dirs and p.name.startswith("2024-01-13")]
        kept = False
        if new_dirs:
            rows_new = {r["path"]: r for r in csv.DictReader(open(new_dirs[0] / "manifest.csv", encoding="utf-8"))}
            kept = rows_new[target["path"]]["cls"] == "skip"
        check(code in (0, 1) and len(new_dirs) == 1 and kept,
              f"re-sorting into a new folder keeps a hand edit ({[p.name for p in new_dirs]}, kept={kept})")

        # any folder names (general.target_mode "any"): a target with only 3 frames, darks in a
        # top-level "Calibration" folder whose subfolder doesn't say what they are
        lib2 = Path(td) / "Other person's photos"
        t4 = dt.datetime(2024, 3, 5, 21, 0, 0)
        truth4 = {}
        for i in range(3):
            m4 = sim((30, 10), (2.0 * i, 1.5 * i), 0.5).tolist()
            truth4[add(lib2, f"Backyard try/IMG_{5000 + i}.CR2", kind="light", iso=800, exposure=60.0,
                       time=t4 + dt.timedelta(seconds=65 * i), m=m4, transparency=1.0, sky=5.0,
                       satellite=(i == 1))] = (i, m4)     # a trail in a stack too small to clip
        for i in range(5):
            add(lib2, f"Calibration/ISO 800 60 sec/IMG_{5100 + i}.CR2", kind="dark", iso=800, exposure=60.0,
                time=t4 + dt.timedelta(hours=2, seconds=65 * i))
        code = run_cli(["run", "--root", str(lib2), "--workers", "2", "--set", "general.target_mode=\"any\"",
                        "--set", "finish.looks=[\"natural\"]"])
        n4 = first_run(lib2 / "_processed" / "Backyard try" / "2024-03-05")
        plan4 = list(csv.DictReader(open(n4 / "calibration_plan.csv", encoding="utf-8"))) \
            if (n4 / "calibration_plan.csv").exists() else []
        rep4 = next((n4 / "stacks").glob("*/report.json"), None) if (n4 / "stacks").exists() else None
        used4 = json.loads(rep4.read_text())["frames_used"] if rep4 else 0
        check(code == 0 and used4 == 3, f"any folder name, 3-frame target stacked (exit {code}, {used4} frames)")
        check(bool(plan4) and "Calibration" in plan4[0]["dark"],
              f"darks found in an unlabelled calibration folder: {plan4[0]['dark'] if plan4 else None}")
        check((first_run(lib2 / "_processed" / "Backyard try" / "combined") / "300mm" / "finished"
               / "natural.jpg").exists(),
              "...and finished")
        scale4 = json.loads(rep4.read_text()).get("image_scale_arcsec_px") if rep4 else None
        check(scale4 is None, f"no image scale for a camera of unknown pixel size ({scale4})")
        # the trail in the 3-frame stack: no clipping below stack.min_clip_frames, so only the trail
        # mask keeps it out
        r4 = json.loads(rep4.read_text()) if rep4 else {}
        tr4 = r4.get("trails") or {}
        sat_path = next(p for p, (i, _) in truth4.items() if i == 1)
        hit = [b["frame"] for b in tr4.get("by_frame", [])]
        check(tr4.get("frames_with_trails") == 1 and hit == [Path(sat_path).name] and tr4.get("masked_fraction"),
              f"trail found in the 3-frame stack and masked ({hit}, masked {tr4.get('masked_fraction')})")
        if rep4:
            st5 = read_float(rep4.parent / "stack_float32.tif")
            diff5 = trail_residual(st5, truth4[r4["reference"]][1], truth4[sat_path][1])
            noise5 = float(np.median(r4["stack_noise_rgb_8px"])) * 8
            check(abs(diff5) < 3 * noise5, f"satellite trail removed (3 frames, no clipping): on-trail minus beside = "
                                           f"{diff5:.2f} ADU (pixel noise ~{noise5:.2f})")
            check((rep4.parent / "trails.jpg").exists(), "trails.jpg drawn")

        # finishing pieces on their own
        from deepskyproc import finish as FN
        from deepskyproc.config import load_config
        rng = np.random.default_rng(3)
        img = rng.normal(10.0, 1.0, (600, 900, 3)).astype(np.float32)
        rows = rng.normal(0, 0.6, 600).astype(np.float32)
        banded = img + rows[:, None, None]
        fixed, binfo = FN.deband(banded, np.ones((600, 900), bool))
        resid = float(np.std(np.median(fixed - img, axis=1)))
        check(binfo["rows"] and resid < 0.1,
              f"row banding removed: row offsets 0.6 -> {resid:.3f} ({binfo})")
        _, binfo2 = FN.deband(img, np.ones((600, 900), bool))
        check(not binfo2["rows"] and not binfo2["columns"], f"clean image left alone ({binfo2})")
        fs = load_config()["finish"]
        settings0 = load_config()
        book = FN.ColourBook(Path(td), settings0)
        key = "Test Cam|telescope"
        book.record(key, "M42", [0.6, 1.0, 0.9], 120, 120)
        ref = book.reference(key, exclude="M45")
        g, info = FN.choose_balance(np.array([1.5, 1.0, 0.74]), 47, ref, "auto", fs)
        g2, info2 = FN.choose_balance(np.array([0.62, 1.0, 0.92]), 300, ref, "auto", fs)
        check(info["source"] == "equipment" and abs(g[0] - 0.6) < 1e-6 and info2["source"] == "image",
              f"colour balance: an unusual field (a blue cluster) uses the camera+optics balance "
              f"({info['source']}), a typical one its own ({info2['source']})")

        # info and config contract
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            run_cli(["info"])
        txt = buf.getvalue()
        info = json.loads(txt[txt.index("{"):])
        check(info["category"] == "deep-space" and info["stages"] == ["inventory", "calibrate", "stack", "integrate", "finish"],
              "info describes the tool")
    print(f"\n{'ALL CHECKS PASSED' if not FAILS else f'{len(FAILS)} CHECK(S) FAILED'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
