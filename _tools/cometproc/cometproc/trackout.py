"""locate's outputs for checking by eye: track.csv (each frame's method, matches, path residual,
brightness and weight) and track.jpg (the reference frame with the comet's path)."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import stack as _dstack
from astrocore import stars as _stars


def write_track_csv(path: Path, frames: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "time_min", "exposure_s", "method", "star_matches", "comet_x", "comet_y",
                    "comet_ref_x", "comet_ref_y", "path_residual_px", "k", "weight", "rotation_deg"])
        for f in frames:
            ms = np.asarray(f["m_star"]) if f["m_star"] is not None else None
            cr = _stars.apply(ms, np.array([[f["comet"]["x"], f["comet"]["y"]]]))[0] if ms is not None else (np.nan,) * 2
            w.writerow([Path(f["path"]).name, f"{f['time_min']:.3f}", f["exposure_s"], f["method"], f["star_matches"],
                        f"{f['comet']['x']:.2f}", f"{f['comet']['y']:.2f}", f"{cr[0]:.2f}", f"{cr[1]:.2f}",
                        "" if f["path_residual_px"] is None else f"{f['path_residual_px']:.2f}",
                        f"{f['k']:.4f}", f"{f['w']:.3f}",
                        "" if ms is None else f"{_stars.rotation_of(ms):.3f}"])


def track_image(path: Path, ref: str, group: str, cal_dir: Path, frames, track, tmin, sky) -> str:
    """The reference frame with the comet's path: where each frame's comet sat against the stars."""
    from PIL import Image, ImageDraw, ImageFont
    _, meta, img, mask = _dstack._load_calibrated(ref, group, str(cal_dir))
    rgb = _frames.superpixel(img, meta["cfa"])
    f = max(1, int(round(rgb.shape[1] / 1400)))
    small = _frames.block_mean(rgb, f)
    th = _frames.make_thumb(small, "light")
    W = small.shape[1]
    im = Image.fromarray(np.asarray(Image.fromarray(th).resize((W, small.shape[0]))))
    d = ImageDraw.Draw(im)
    s = 1.0 / (2 * f)                                  # full-res px -> image px
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    if track is not None:
        cxp, cyp = track[0], track[1]
        ts = np.linspace(min(tmin.values()), max(tmin.values()), 200)
        pts = [((2 * np.polyval(cxp, t) + 0.5) * s, (2 * np.polyval(cyp, t) + 0.5) * s) for t in ts]
        d.line(pts, fill=(255, 220, 0), width=1)
    colours = {"reference": (255, 255, 255), "stars": (60, 230, 60), "path": (255, 140, 0), "comet only": (255, 60, 60)}
    for fr in frames:
        if fr["m_star"] is None:
            continue
        p = _stars.apply(np.asarray(fr["m_star"]), np.array([[fr["comet"]["x"], fr["comet"]["y"]]]))[0] * s
        c = colours.get(fr["method"].split(" (")[0], (200, 200, 200))
        d.ellipse([p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2], outline=c)
    lines = ["comet against the stars: green = aligned on stars, orange = from the comet's path, yellow = path"]
    if sky.get("measured_scale_arcsec_px"):
        lines.append(f"scale {sky['measured_scale_arcsec_px']:.3f}\"/px, north at {sky['north_deg']:.0f} deg "
                     "(counter-clockwise from right)")
    for i, t in enumerate(lines):
        d.text((8, 8 + 18 * i), t, fill=(255, 255, 255), font=font)
    im.save(path, quality=90)
    return str(path)
