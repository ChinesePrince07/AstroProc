#!/usr/bin/env python3
"""Make the pictures in docs/USER-GUIDE.md from the sample library's results.

    python sample_data/make_sample_data.py
    python sample_data/run_samples.py
    python sample_data/make_guide_images.py        # writes docs/images/*.jpg

Uses the newest result of each tool under sample_data/library/_processed.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "astrocore"))
from astrocore import readers as R  # noqa: E402

PROC = HERE / "library" / "_processed"
OUT = ROOT / "docs" / "images"
H = 340


def newest(pattern: str) -> Path:
    found = sorted(PROC.glob(pattern), key=lambda p: p.stat().st_mtime)
    if not found:
        sys.exit(f"nothing matches {pattern} under {PROC}: run run_samples.py first")
    return found[-1]


def panel(img: np.ndarray, caption: str, h: int = H) -> np.ndarray:
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    s = h / img.shape[0]
    img = cv2.resize(img, (max(1, round(img.shape[1] * s)), h), interpolation=cv2.INTER_CUBIC)
    bar = np.full((34, img.shape[1], 3), 24, np.uint8)
    cv2.putText(bar, caption, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1, cv2.LINE_AA)
    return np.vstack([img, bar])


def row(panels: list[np.ndarray], gap: int = 6) -> np.ndarray:
    hmax = max(p.shape[0] for p in panels)
    padded = [np.pad(p, ((0, hmax - p.shape[0]), (0, gap), (0, 0)), constant_values=24) for p in panels]
    return np.hstack(padded)[:, :-gap]


def save(name: str, img: np.ndarray) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(OUT / name), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print("wrote", (OUT / name).relative_to(ROOT), img.shape[1], "x", img.shape[0])


def main() -> None:
    neb = newest("NGC 9999*/combined_*/300mm/finished/natural.jpg")
    jup = newest("Jupiter/*/*/final.png")
    moon = newest("Moon/*/*/final.png")
    sun = newest("Sun/*/*/final.png")
    # the four tools' finished pictures, side by side
    save("sample-results.jpg", row([
        panel(cv2.imread(str(neb)), "deepskyproc: star field, 8 x 120 s"),
        panel(cv2.imread(str(jup)), "planetproc: Jupiter"),
        panel(cv2.imread(str(moon)), "lunarproc: the Moon"),
        panel(cv2.imread(str(sun)), "solarproc: the Sun"),
    ]))
    # the eclipse and the comet
    sky = newest("Solar Eclipse/*/composite/phases_sky.jpg")
    corona = newest("Solar Eclipse/*/hdr/corona_natural_black-moon.jpg")
    comet = newest("C2020 F3 NEOWISE/*/finished/composite.jpg")
    save("sample-eclipse-comet.jpg", row([
        panel(cv2.imread(str(sky)), "eclipseproc: the phases along the Sun's path", h=300),
        panel(cv2.imread(str(corona)), "eclipseproc: the corona (HDR)", h=300),
        panel(cv2.imread(str(comet)), "cometproc: C/2020 F3 (NEOWISE)", h=300),
    ]))
    # one night's way from a single frame to the finished picture
    light = sorted((HERE / "library").glob("NGC 9999*/*/Light_000.fits"))[0]
    mosaic, _hdr = R.read_fits_data(light)
    rgb = cv2.cvtColor(np.clip(mosaic, 0, 65535).astype(np.uint16), cv2.COLOR_BayerBG2BGR)   # OpenCV names the pattern from the other end
    lo, hi = np.percentile(rgb, (1, 99.7))
    one = (np.clip((rgb - lo) / (hi - lo), 0, 1) ** 0.6 * 255).astype(np.uint8)
    stack = newest("NGC 9999*/20*/stacks/*/preview.jpg")
    save("sample-nebula-steps.jpg", row([
        panel(one, "one light frame, as it comes off the sensor (stretched)"),
        panel(cv2.imread(str(stack)), "the night's stack (calibrated, aligned, rejected)"),
        panel(cv2.imread(str(neb)), "finished: background and colour"),
    ]))


if __name__ == "__main__":
    main()
