"""deepskyproc with its other inputs: FITS subs from an astronomy camera, a folder of
JPEGs only, and SER video - read with the real readers (no stand-ins).

  python tests/inputs_check.py

* "M98 - FITS Test": 10 FITS lights (IMAGETYP Light, RGGB, UTC DATE-OBS); 6 darks and 6 bias
  frames in a folder whose name says nothing ("session 2") - the darks are known from their
  pixels too, but the 0.01 s bias frames would look like darks: only their IMAGETYP says bias.
  Run through every stage to finished pictures.
* "M97 - Phone Test": 8 JPEGs only.
* "M96 - Video Test": one SER video (12 frames of 4 s); averaged into frames under _processed\\M96 ...\\_video_frames.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

import os as _os  # noqa: E402
import tempfile as _tempfile  # noqa: E402
# never the user's own gear file: no setups (EXIF + the built-in camera list), like a fresh install
_os.environ["ASTRO_GEAR"] = _os.path.join(_tempfile.mkdtemp(prefix="dsp_gear_"), "no_astro_gear.json")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import synthetic_check as S  # noqa: E402  (the scene, sensor and frames)
from astrocore import readers as R  # noqa: E402

FAILS: list[str] = []


def check(cond, msg):
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)


def frame(seed: int, kind: str, exposure: float, i: int = 0) -> np.ndarray:
    p = dict(kind=kind, iso=800, exposure=exposure, seed=seed, transparency=1.0, sky=6.0,
             m=S.sim((0, 0), (2.0 * i, -1.5 * i), 0.01 * i).tolist())
    return S.make_frame(p)


def fits(path: Path, img: np.ndarray, t: dt.datetime, imagetyp: str, exposure: float):
    path.parent.mkdir(parents=True, exist_ok=True)
    R.write_fits(path, img, {"IMAGETYP": imagetyp, "EXPTIME": float(exposure), "GAIN": 100,
                             "DATE-OBS": t.isoformat(timespec="milliseconds"), "INSTRUME": "ZWO ASI533MC Pro",
                             "BAYERPAT": "RGGB", "XBAYROFF": 0, "YBAYROFF": 0, "FOCALLEN": 300.0})


def jpeg(path: Path, mosaic: np.ndarray):
    import cv2
    path.parent.mkdir(parents=True, exist_ok=True)
    lin = np.clip((mosaic - S.BLACK) / (S.CLIP - S.BLACK), 0, 1)
    rgb = cv2.cvtColor((lin * 65535).astype(np.uint16), cv2.COLOR_BayerBG2RGB).astype(np.float64) / 65535
    srgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    cv2.imwrite(str(path), (srgb[..., ::-1] * 255 + 0.5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])


def ser(path: Path, frames: list[np.ndarray], t0: dt.datetime, step_s: float):
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames[0].shape
    ticks = lambda t: int((t - dt.datetime(1, 1, 1)).total_seconds() * 1e7)  # noqa: E731
    hdr = b"LUCAM-RECORDER" + struct.pack("<7i", 0, 8, 0, w, h, 16, len(frames)) + b"\0" * 120 + \
        struct.pack("<qq", ticks(t0), ticks(t0))
    body = b"".join(np.clip(f, 0, 65535).astype("<u2").tobytes() for f in frames)
    trailer = b"".join(struct.pack("<q", ticks(t0 + dt.timedelta(seconds=step_s * i))) for i in range(len(frames)))
    path.write_bytes(hdr + body + trailer)


def build(lib: Path) -> None:
    t = dt.datetime(2024, 2, 2, 2, 0, 0)              # UTC: 21:00 local in New York, night of 02-01
    tgt = lib / "M98 - FITS Test" / "2024-02-01"
    for i in range(10):
        fits(tgt / f"Light_{i:03d}.fits", frame(100 + i, "light", 30.0, i), t + dt.timedelta(seconds=35 * i),
             "Light Frame", 30.0)
    for i in range(6):
        fits(tgt / "session 2" / f"D_{i:03d}.fits", frame(200 + i, "dark", 30.0), t + dt.timedelta(minutes=10, seconds=35 * i),
             "Dark Frame", 30.0)
        fits(tgt / "session 2" / f"B_{i:03d}.fits", frame(300 + i, "dark", 0.01), t + dt.timedelta(minutes=20, seconds=i),
             "Bias Frame", 0.01)
    for i in range(8):
        jpeg(lib / "M97 - Phone Test" / f"IMG_{i:04d}.jpg", frame(400 + i, "light", 30.0, i))
    ser(lib / "M96 - Video Test" / "capture.ser", [frame(500 + i, "light", 4.0, 0) for i in range(12)],
        dt.datetime(2024, 2, 3, 2, 0, 0), 4.0)


def manifest(night: Path) -> list[dict]:
    with open(night / "manifest.csv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    from deepskyproc.cli import main as cli
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / "Astrophotography"
        build(lib)
        base = ["--root", str(lib), "--workers", "2", "--set", "video.seconds_per_frame=8",
                "--set", "general.night_split_hour=12"]
        code = cli(["run", *base, "--target", str(lib / "M98 - FITS Test")])
        check(code == 0, f"FITS target runs through every stage (exit {code})")
        proc = lib / "_processed"
        night = next((proc / "M98 - FITS Test").glob("2024-0*"), None)
        check(night is not None and night.name.startswith("2024-02-01_processed-"),
              f"night from the FITS UTC time: {night and night.name}")
        if night is not None:
            rows = manifest(night)
            by = {}
            for r in rows:
                by.setdefault(r["cls"], []).append(Path(r["path"]).name)
            check(len(by.get("light", [])) == 10, f"10 FITS lights ({ {k: len(v) for k, v in by.items()} })")
            check(len(by.get("dark", [])) == 6, "6 darks")
            check(sorted(by.get("bias", [])) == [f"B_{i:03d}.fits" for i in range(6)],
                  "the 0.01 s frames are bias from their IMAGETYP (their pixels alone say dark)")
            st = json.loads(next((night / "stacks").glob("*/report.json")).read_text())
            check(st["frames_used"] >= 9 and st["camera"] == "ZWO ASI533MC Pro",
                  f"stacked {st['frames_used']} frames of {st['camera']}")
            check(st["image_scale_arcsec_px"] and abs(st["image_scale_arcsec_px"] - 206.265 * 3.76 / 300) < 0.01,
                  f"image scale from the ZWO pixel size and FOCALLEN: {st['image_scale_arcsec_px']}")
        fin = list((proc / "M98 - FITS Test").glob("combined*/*/finished/report.json"))
        check(len(fin) == 1, f"finished pictures written ({len(fin)})")
        if fin:
            fr = json.loads(fin[0].read_text())
            check(fr["colour"]["balance"]["source"] in ("image", "equipment") and
                  fr["plate_solve"]["status"] == "not solved",
                  f"no ASTAP here: star white balance ({fr['colour']['balance']['source']}), no chart")
            check("no camera colour matrix" in (fr["colour"].get("info") or ""),
                  "FITS: no camera matrix (colour from the stars)")

        code = cli(["inventory", *base, "--target", str(lib / "M97 - Phone Test")])
        n97 = next((proc / "M97 - Phone Test").glob("*"), None)
        rows = manifest(n97) if n97 else []
        check(code == 0 and sum(r["cls"] == "light" for r in rows) == 8,
              f"JPEG-only folder: {sum(r['cls'] == 'light' for r in rows)} of 8 lights (exit {code})")

        code = cli(["inventory", *base, "--target", str(lib / "M96 - Video Test")])
        vids = sorted((proc / "M96 - Video Test" / "_video_frames").rglob("*.fits"))
        check(len(vids) == 6, f"12 video frames of 4 s averaged into {len(vids)} frames of 8 s")
        n96 = next((p for p in (proc / "M96 - Video Test").glob("*") if p.name != "_video_frames"), None)
        rows = manifest(n96) if n96 else []
        check(code == 0 and sum(r["cls"] == "light" for r in rows) == 6,
              f"video frames sorted as lights: {sum(r['cls'] == 'light' for r in rows)} (exit {code})")
    print("\nALL CHECKS PASSED" if not FAILS else f"\n{len(FAILS)} FAILED: " + "; ".join(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
