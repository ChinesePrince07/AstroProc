"""End-to-end check of the inventory stage with synthetic eclipse frames.

Frames are generated at Canon 4000D half-resolution (2592 x 1728) for an
~800 mm focal length, so disk sizes match the real data. The raw reader and
EXIF reader are replaced with fakes; everything else runs for real.

Run from the repository root:  python tests/synthetic_check.py
"""
from __future__ import annotations

import datetime as dt
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipseproc import frames as F  # noqa: E402
from eclipseproc import inventory as I  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
import os  # noqa: E402

HINTS = True  # realistic_check turns folder hints off

H, W = 1728, 2592
R_SUN, R_MOON = 433.0, 455.0          # half-res px at ~800 mm
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
CX, CY = W / 2, H / 2


def noisy(img, sigma, seed):
    rng = np.random.default_rng(seed)
    return (img + rng.normal(0, sigma, img.shape)).astype(np.float32)


def partial(offset, seed):
    r = np.hypot(xx - CX, yy - CY)
    sun = np.where(r < R_SUN, 0.6 * (0.4 + 0.6 * np.sqrt(np.clip(1 - (r / R_SUN) ** 2, 0, 1))), 0.0)
    moon = np.hypot(xx - (CX + offset), yy - CY) < R_MOON
    return noisy(np.where(moon, 0.0, sun) + 0.002, 0.002, seed)


def totality(k, seed, bead=False, blur=0.0):
    r = np.hypot(xx - CX, yy - CY)
    corona = np.where(r > R_MOON, k * (np.maximum(r, R_MOON) / R_MOON) ** -3.0, 0.0)
    for ang in (0.4, 2.2, 4.0):        # prominences
        px, py = CX + (R_MOON + 6) * np.cos(ang), CY + (R_MOON + 6) * np.sin(ang)
        corona += 4 * k * np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / (2 * 8 ** 2))
    if bead:
        px, py = CX + R_MOON * np.cos(1.0), CY + R_MOON * np.sin(1.0)
        corona += 50 * np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / (2 * 15 ** 2))
    img = np.clip(corona + 0.003, 0, 1)
    if blur:
        from scipy import ndimage
        img = ndimage.gaussian_filter(img, blur)
    return noisy(img, 0.0015, seed)


def flat(seed):
    r2 = ((xx - CX) ** 2 + (yy - CY) ** 2) / (CX ** 2 + CY ** 2)
    return noisy(0.4 * (1 - 0.35 * r2), 0.004, seed)


def dark(seed, hot=True):
    img = noisy(np.zeros((H, W), np.float32), 0.0008, seed)
    if hot:
        rng = np.random.default_rng(seed + 1)
        img[rng.integers(0, H, 300), rng.integers(0, W, 300)] = 0.9
    return img


# ---- a fake session -------------------------------------------------------
T0 = dt.datetime(2024, 4, 8, 14, 15, 0)
SESSION: dict[str, tuple] = {}   # name -> (generator, exif)


def add(name, gen, seconds, exposure, iso=100):
    SESSION[name] = (gen, {"timestamp": (T0 + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds"),
                           "exposure_s": exposure, "iso": iso, "camera": "Canon EOS 4000D"})


n = 0
def nm():
    global n
    n += 1
    return f"IMG_{n:04d}.CR2"

# partial phases every 4 minutes, filtered, 1/500
for i, off in enumerate(np.linspace(820, 120, 20)):
    add(nm(), ("partial", float(off)), i * 240, 1 / 500)
TOT = 20 * 240 + 30                      # second contact
add(nm(), ("totality", 0.5, True), TOT - 8, 1 / 1000)       # diamond ring
add(nm(), ("totality", 0.3, True), TOT - 3, 1 / 2000)       # beads
# 6 bracket sets of 5 exposures across ~200 s, one blurred frame
ladder = [(1 / 2000, 0.02), (1 / 500, 0.08), (1 / 125, 0.32), (1 / 30, 1.3), (1 / 8, 5.0)]
for b in range(6):
    for j, (exp, k) in enumerate(ladder):
        blur = 4.0 if (b, j) == (2, 2) else 0.0          # one soft frame
        add(nm(), ("totality", k, False, blur), TOT + 20 + b * 30 + j * 1.2, exp)
add(nm(), ("totality", 0.5, True), TOT + 222, 1 / 1000)     # third contact
for i in range(10):
    add(nm(), ("partial", float(-150 - 70 * i)), TOT + 260 + i * 240, 1 / 500)
for i in range(8):
    add(nm(), ("flat",), 30000 + i, 1 / 60)
for i in range(8):
    add(nm(), ("dark",), 31000 + i * 5, 1 / 30)
for i in range(8):
    add(nm(), ("bias",), 32000 + i, 1 / 4000)


def seed_of_name(name: str) -> int:
    return _spawn.seed_of(name)


def fake_exif(path):
    return dict(SESSION[Path(path).name][1])


def fake_load(path):
    gen = SESSION[Path(path).name][0]
    seed = _spawn.seed_of(Path(path).name)
    if gen[0] == "partial":
        img = partial(gen[1], seed)
    elif gen[0] == "totality":
        img = totality(gen[1], seed, bead=gen[2], blur=gen[3] if len(gen) > 3 else 0.0)
    elif gen[0] == "flat":
        img = flat(seed)
    else:
        img = dark(seed, hot=gen[0] == "dark")
    sat = img >= 0.98
    return np.clip(img, None, 1.0), sat, {"width": W * 2, "height": H * 2, "black": 2048.0, "clip": 15000.0}


def main():
    F.read_exif = fake_exif
    F.load_superpixel = fake_load
    me = sys.modules[__name__]      # realistic_check swaps some of these: the swapped ones go too
    _spawn.share(*((me, n) for n in ("SESSION", "HINTS", "partial", "totality", "flat", "dark")))
    with tempfile.TemporaryDirectory() as td:
        src, out = Path(td) / "src", Path(td) / "out"
        src.mkdir()
        for name in SESSION:
            (src / name).write_bytes(b"")
            (src / name.replace(".CR2", ".JPG")).write_bytes(b"")
        cfg = I.InventoryConfig(source=src, out=out, workers=4, folder_hints=HINTS)
        s = I.run_inventory(cfg)
        I.print_summary(s, file=sys.stdout)

        with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
            rows = {Path(r["path"]).name: r for r in __import__("csv").DictReader(fh)}
        from astrocore import health
        sh = health.eclipse_report(out, "eclipseproc", "synthetic")
        assert sh["session"].get("frames", 0) > 0 and not [f for f in sh["findings"] if f["kind"] == "cloud"], \
            f"session health: no cloud on a clear synthetic eclipse ({[f['message'] for f in sh['findings']]})"
        print(f"session health: {sh['summary']} {[f['message'] for f in sh['findings']]}")
        from astrocore import advisor
        adv = advisor.eclipse_advice(list(rows.values()))
        assert {"partial_exposure", "totality_bracket"} <= {a["kind"] for a in adv}, \
            f"capture advice: the partial phases and the totality bracket are judged ({adv})"
        print(f"capture advice: {[a['message'] for a in adv]}")
        expected = {}
        for name, (gen, _ex) in SESSION.items():
            if gen[0] in ("flat", "dark", "bias"):
                expected[name] = gen[0]
            elif gen[0] == "partial":
                expected[name] = "partial"
            else:
                expected[name] = "contact" if gen[2] else "totality"
        wrong = {k: (v, rows[k]["cls"]) for k, v in expected.items() if rows[k]["cls"] != v}
        print(f"\nClassification: {len(expected) - len(wrong)}/{len(expected)} correct")
        for k, (want, got) in wrong.items():
            r = rows[k]
            print(f"  {k}: expected {want}, got {got}  hole={r['hole_frac']} peak={r['peak']} notes={r['notes']}")
        assert s["exposure_runs"]["count"] >= 30, s["exposure_runs"]["count"]
        # the Moon was drawn for 800 mm and 4.3 um pixels: the scale measured against the ephemeris
        # (geocentric here: no site) is within a few percent of that (the gear check turns it into mm)
        assert s["plate_scale"] and abs(s["plate_scale"]["arcsec_per_px"] / (206.265 * 4.3 / 800) - 1) < 0.05, \
            s["plate_scale"]

        # Hand override survives a re-run
        import csv
        rows_list = list(csv.DictReader(open(out / "manifest.csv")))
        rows_list[0]["cls"] = "totality"
        with open(out / "manifest.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=rows_list[0].keys()); w.writeheader(); w.writerows(rows_list)
        s2 = I.run_inventory(I.InventoryConfig(source=src, out=out, workers=4, folder_hints=HINTS, reporter=Reporter("t", stream_human=open(os.devnull, "w"))))
        assert s2["hand_overrides"] == 1
        print("Override preserved on re-run: yes")
        soft = [k for k, r in rows.items() if "soft" in r["notes"]]
        print("Flagged soft:", soft)
        assert soft == ["IMG_0035.CR2"], soft
        print("Contact sheets:", [Path(p).name for p in s["outputs"]["contact_sheets"]])

        # the outputs, for dev/compare_runs.py check (--keep DIR) or by hand (DIR)
        keep = (Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv
                else Path(sys.argv[1]) if len(sys.argv) > 1 else None)
        if keep:
            import shutil
            shutil.copytree(out, keep, dirs_exist_ok=True)
        return 0 if not wrong else 1


if __name__ == "__main__":
    _spawn.start_method()
    raise SystemExit(main())
