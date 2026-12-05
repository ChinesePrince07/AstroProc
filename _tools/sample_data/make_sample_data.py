#!/usr/bin/env python3
"""Make the sample photo library: small SYNTHETIC captures with known answers, so you can try the
tools before pointing them at your own library. Nothing here is a real photo.

    python sample_data/make_sample_data.py                 # writes sample_data/library (replaces it)
    python sample_data/make_sample_data.py --out D:\\Sample # somewhere else

The library (a photo library as the tools expect it, one folder per target and date):

  Jupiter/2026-01-10/         80-frame SER video of Jupiter, belts and all (colour camera), and darks
  NGC 9999 - Sample Nebula/2026-01-15/8 light, 3 dark, 3 flat and 3 bias FITS frames of a star field with a nebula
  Moon/2026-05-26/            a whole lunar disc (30-frame SER, mono camera, drifting), darks and a flat
  Sun/2026-05-01/             a whole solar disc (30-frame SER, mono camera, drifting), darks and a flat
  Total Eclipse/2026-08-12/   the eclipse from Reykjavik: 54 DNG raws from a DSLR on a small
                              refractor (partial phases, diamond rings, beads, corona brackets),
                              flats, darks and bias (sample_eclipse.py)
  C2020 F3 NEOWISE/2020-07-18/ the comet from Greenwich: 23 DNG raws from a DSLR with a 200 mm lens
                              (30 s and 2 s frames), darks, flats and bias (sample_comet.py)

and, beside the library, sample_gear.json (the cameras, telescopes and lenses that "took" them),
sample_site.json (the Royal Observatory, Greenwich, first: the Moon's phase is drawn for that sky;
and Hallgrimskirkja, Reykjavik, where the eclipse frames' GPS puts them) and sample_astroplan.json
(astroplan's watch list for the sample run; not made by this script).

The pictures are made from the suites' own test generators (astrocore.lucky.synthetic, and the
deepskyproc test scene) and from sample_eclipse.py and sample_comet.py, small and kept to 8 or 16
bits (the DSLR's raws are DNG with lossless compression, dng.py) so the whole library stays about
20 MB. The Sun, the Moon and the comet are where the ephemeris and JPL Horizons put them, and the
comet's stars are Gaia's (comet_neowise_sky.json, so no internet is needed). The seeds are fixed:
the same script writes the same library.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))          # dng, sample_dslr, sample_eclipse, sample_comet
for tool in ("astrocore", "deepskyproc", "planetproc", "solarproc", "lunarproc"):
    sys.path.insert(0, str(ROOT / tool))
sys.path.insert(0, str(ROOT / "deepskyproc" / "tests"))

SITE = {"lat": 51.4779, "lon": -0.0015, "h": 45.0}      # the Royal Observatory, Greenwich
PIXEL_UM = 3.75
H, W = 200, 240                                        # the Sun and Moon frames
R_PX = 62.0                                            # the disc's radius in them


def ser(path: Path, frames, t0: float, camera: str, bayer=None, step: float = 0.05, settings: str = ""):
    from astrocore.lucky import sources
    path.parent.mkdir(parents=True, exist_ok=True)
    sources.write_ser(path, frames, bayer=bayer, instrument=camera,
                      times=t0 + np.arange(len(frames)) * step)
    path.with_name(path.stem + ".CameraSettings.txt").write_text(
        f"[{camera}]\nGain=100\nExposure=4ms\n{settings}")


def dark_frames(n: int, shape, level: int, seed: int):
    rng = np.random.default_rng(seed)
    return [(level + rng.integers(0, 3, shape)).astype(np.uint8) for _ in range(n)]


def flat_frames(vig, n: int, level: float, black: float, seed: int):
    rng = np.random.default_rng(seed)
    return [np.clip(level * vig + black + rng.normal(0, 1.5, vig.shape), 0, 255).astype(np.uint8) for _ in range(n)]


def vignette(h, w, dust_at):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    v = 1 - 0.25 * (np.hypot(xx - w / 2, yy - h / 2) / (0.65 * w)) ** 2
    return (v * (1 - 0.3 * (np.hypot(xx - dust_at[0], yy - dust_at[1]) < 5))).astype(np.float32)


# ------------------------------------------------------------------------------ the planet
# Jupiter's belts and zones, by planetographic latitude (deg, north up): (centre, half-width, depth).
# The two equatorial belts are the darkest and widest, as through a small telescope; the temperate
# belts are thinner and fainter. Edges are steep (a super-Gaussian), as real belt edges are.
BELTS = [(13.0, 6.0, 0.42),      # North Equatorial Belt
         (-14.0, 6.5, 0.38),     # South Equatorial Belt
         (25.0, 2.5, 0.20),      # North Temperate Belt
         (-28.0, 2.5, 0.18),     # South Temperate Belt
         (35.0, 2.0, 0.12)]      # North North Temperate Belt
BELT_COLOUR = (1.35, 1.1, 0.8)   # B, G, R: belts darken most in blue, so they come out red-brown
POLAR_RATIO = 0.935              # Jupiter's polar / equatorial diameter


def jupiter(h, w, r, seed=11):
    """A noiseless, unblurred Jupiter (B, G, R float32, 0-1) centred in an h x w frame, equatorial
    radius r px, north up: horizontal belts and zones, darker polar regions, fine festoon-like detail
    drawn out along the bands, a Great Red Spot, and limb darkening."""
    import cv2
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = (xx - w / 2) / r, (h / 2 - yy) / (r * POLAR_RATIO)       # disc units, y north
    rho = np.hypot(x, y)
    lat = np.degrees(np.arcsin(np.clip(y, -1, 1)))
    dark = np.zeros_like(x)
    for c, hw, d in BELTS:
        dark += d * np.exp(-(((lat - c) / hw) ** 4))
    dark += 0.30 * np.clip((np.abs(lat) - 40) / 25, 0, 1)               # the greyer polar regions
    # fine detail: noise smoothed far more along the bands than across them (festoons, barges)
    tex = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), sigmaX=3.0, sigmaY=0.8)
    tex /= tex.std() + 1e-6
    edge = sum(np.exp(-(((lat - c) / (hw + 3)) ** 2)) for c, hw, _ in BELTS[:2])   # busiest at the belts' edges
    dark += 0.05 * tex * (0.4 + edge)
    # the Great Red Spot: a pale red oval in the South Equatorial Belt's southern edge
    grs = np.exp(-(((x - 0.3) / 0.13) ** 2 + ((lat + 22) / 4.5) ** 2))
    dark = dark * (1 - 0.8 * grs)
    limb = np.clip(1 - rho ** 2, 0, 1) ** 0.2                           # mu^0.4
    zone = (0.80, 0.86, 0.93)                                           # B, G, R of the zones (cream)
    img = np.stack([zone[c] * (1 - BELT_COLOUR[c] * dark) * limb for c in range(3)], axis=-1)
    img[..., 0] *= 1 - 0.25 * grs                                       # the spot is redder
    img[..., 1] *= 1 - 0.10 * grs
    return np.where((rho < 1)[..., None], np.clip(img, 0, 1), 0).astype(np.float32)


def planet(out: Path):
    import cv2
    rng = np.random.default_rng(7)
    h, w, r = 128, 160, 26
    sky = jupiter(h, w, r)

    def disc():                                         # one frame: drift, seeing blur, noise
        m = np.float32([[1, 0, rng.normal(0, 2.5)], [0, 1, rng.normal(0, 2.5)]])
        img = cv2.warpAffine(sky, m, (w, h), flags=cv2.INTER_LINEAR)
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(0.6, 1.6)))
        return np.clip(img + rng.normal(0, 0.02, img.shape), 0, 1)

    def mosaic(bgr):                                    # RGGB
        raw = np.zeros(bgr.shape[:2], np.float32)
        raw[0::2, 0::2] = bgr[0::2, 0::2, 2]
        raw[0::2, 1::2] = bgr[0::2, 1::2, 1]
        raw[1::2, 0::2] = bgr[1::2, 0::2, 1]
        raw[1::2, 1::2] = bgr[1::2, 1::2, 0]
        return raw

    from astrocore.lucky import sources
    day = out / "Jupiter" / "2026-01-10"
    day.mkdir(parents=True, exist_ok=True)
    start = "2026-01-10T03:00:00.0000000Z"
    sources.write_ser(day / "2026-01-10-0300_0_.ser", ((mosaic(disc()) * 235).astype(np.uint8) for _ in range(80)),
                      bayer="RGGB", instrument="ZWO ASI224MC")
    template = "[ZWO ASI224MC]\nFrameType={ft}\nColour Space=RAW8\nGain=300\nExposure=5.0000ms\nStartCapture={s}\nFrameCount={n}\n"
    (day / "2026-01-10-0300_0_.CameraSettings.txt").write_text(template.format(ft="Light", s=start, n=80))
    dk = out / "Cameras" / "ZWO ASI 224MC" / "Darks"
    dk.mkdir(parents=True, exist_ok=True)
    sources.write_ser(dk / "2026-01-09-2200_0_.ser",
                      (np.full((h, w), 3, np.uint8) + rng.integers(0, 2, (h, w)).astype(np.uint8) for _ in range(10)),
                      bayer="RGGB", instrument="ZWO ASI224MC")
    (dk / "2026-01-09-2200_0_.CameraSettings.txt").write_text(
        template.format(ft="Dark", s="2026-01-09T22:00:00.0000000Z", n=10))


# ------------------------------------------------------------------------------ the nebula
NH, NW = 300, 420                                      # the nebula frames (a Bayer mosaic, RGGB)
VIGNETTING = 0.4                                       # how much darker the corners are (the flats show it)
BLACK = 128.0                                          # the sensor's black level, ADU


def nebula_scene():
    """The sky: star positions, fluxes and colours, and the nebula's light in three colours."""
    from scipy import ndimage
    rng = np.random.default_rng(11)
    n = 170
    x, y = rng.uniform(-12, NW + 12, n), rng.uniform(-12, NH + 12, n)
    flux = np.minimum(1800 * (1 + rng.pareto(1.15, n)), 60000)        # ADU in the whole star, one frame
    colour = np.clip(rng.normal([1.0, 1.0, 1.0], [0.22, 0.0, 0.22], (n, 3)), 0.5, 1.6)   # R, G, B gains
    yy, xx = np.mgrid[0:NH, 0:NW].astype(np.float32)
    cx, cy = NW * 0.56, NH * 0.46
    blob = np.exp(-(((xx - cx) / 70) ** 2 + ((yy - cy) / 48) ** 2))
    blob += 0.6 * np.exp(-(((xx - cx + 55) / 38) ** 2 + ((yy - cy - 22) / 30) ** 2))
    fil = ndimage.gaussian_filter(rng.normal(0, 1, (NH, NW)), 6)
    neb = np.clip(blob * (1 + 1.4 * fil / fil.std()), 0, None)
    neb = 110 * neb / neb.max()
    return x, y, flux, colour, neb


def nebula_frame(kind, exposure, seed, dither=(0.0, 0.0), scene=None):
    """One RGGB mosaic (float ADU): a light, a dark (kind 'dark') or a bias (kind 'bias')."""
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:NH, 0:NW].astype(np.float32)
    rgb = np.zeros((3, NH, NW), np.float32)
    if kind == "light":
        x, y, flux, colour, neb = scene
        sig = 1.7
        for xs, ys, f, c in zip(x + dither[0], y + dither[1], flux, colour, strict=True):
            x0, x1, y0, y1 = int(xs) - 8, int(xs) + 9, int(ys) - 8, int(ys) + 9
            if x1 < 0 or y1 < 0 or x0 >= NW or y0 >= NH:
                continue
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, NW), min(y1, NH)
            g = np.exp(-(((xx[y0:y1, x0:x1] - xs) ** 2 + (yy[y0:y1, x0:x1] - ys) ** 2) / (2 * sig ** 2)))
            g *= f / (2 * np.pi * sig ** 2)
            for ch in range(3):
                rgb[ch, y0:y1, x0:x1] += g * c[ch]
        shifted = ndimage.shift(neb, (dither[1], dither[0]), order=1, mode="nearest")
        for ch, k in enumerate((1.0, 0.45, 0.65)):                    # pink-red: strong in R, weaker in G, B
            rgb[ch] += shifted * k
        sky = 400 * (1 + 0.08 * xx / NW) * exposure / 120.0       # a faint sky glow
        rgb += sky[None] * np.array([1.1, 1.0, 0.8], np.float32)[:, None, None]
        rgb *= (1 - VIGNETTING * (np.hypot(xx - NW / 2, yy - NH / 2) / (0.6 * NW)) ** 2)[None]   # vignetting
    if kind == "flat":                                                # an evenly lit screen through the same vignetting
        rgb += 1800 * np.array([1.1, 1.0, 0.8], np.float32)[:, None, None]
        rgb *= (1 - VIGNETTING * (np.hypot(xx - NW / 2, yy - NH / 2) / (0.6 * NW)) ** 2)[None]
    raw = np.zeros((NH, NW), np.float32)                              # RGGB
    raw[0::2, 0::2] = rgb[0][0::2, 0::2]
    raw[0::2, 1::2] = rgb[1][0::2, 1::2]
    raw[1::2, 0::2] = rgb[1][1::2, 0::2]
    raw[1::2, 1::2] = rgb[2][1::2, 1::2]
    if kind not in ("bias", "flat"):
        raw += 0.04 * exposure                                          # dark current
        hot = np.random.default_rng(5).integers(0, [NH, NW], (14, 2))   # the same hot pixels in every frame
        raw[hot[:, 0], hot[:, 1]] += 0.9 * exposure
    raw += rng.normal(0, 1, raw.shape) * np.sqrt(np.clip(raw, 0, None) + 9)          # shot and read noise
    raw += BLACK + np.random.default_rng(6).normal(0, 1.5, (NH, 1))                  # bias, with row banding
    return np.clip(np.rint(raw), 0, 4095)


def nebula(out: Path):
    from astrocore import readers as R

    def fits(path, img, t, imagetyp, exposure):
        path.parent.mkdir(parents=True, exist_ok=True)
        R.write_fits(path, img, {"IMAGETYP": imagetyp, "EXPTIME": float(exposure), "GAIN": 100,
                                 "DATE-OBS": t.isoformat(timespec="milliseconds"), "INSTRUME": "ZWO ASI533MC Pro",
                                 "BAYERPAT": "RGGB", "XBAYROFF": 0, "YBAYROFF": 0, "FOCALLEN": 300.0,
                                 "XPIXSZ": 3.76, "YPIXSZ": 3.76})

    exp = 120.0
    t = dt.datetime(2026, 1, 15, 21, 0, tzinfo=dt.timezone.utc)
    tgt = out / "NGC 9999 - Sample Nebula" / "2026-01-15"
    scene = nebula_scene()
    drng = np.random.default_rng(3)
    for i in range(8):                                                  # dithered a few pixels between frames
        d = tuple(drng.uniform(-5, 5, 2))
        fits(tgt / f"Light_{i:03d}.fits", nebula_frame("light", exp, 100 + i, d, scene),
             t + dt.timedelta(seconds=(exp + 5) * i), "Light Frame", exp)
    for i in range(3):
        fits(tgt / "Darks" / f"Dark_{i:03d}.fits", nebula_frame("dark", exp, 200 + i),
             t + dt.timedelta(minutes=30, seconds=(exp + 5) * i), "Dark Frame", exp)
        fits(tgt / "Flats" / f"Flat_{i:03d}.fits", nebula_frame("flat", 0.5, 400 + i),
             t + dt.timedelta(minutes=40, seconds=i), "Flat Frame", 0.5)
        fits(tgt / "Bias" / f"Bias_{i:03d}.fits", nebula_frame("bias", 0.01, 300 + i),
             t + dt.timedelta(minutes=45, seconds=i), "Bias Frame", 0.01)


# ------------------------------------------------------------------------------ the Moon
def moon(out: Path, gear_focal: dict):
    from astrocore import sunmoon
    from astrocore.lucky import orient, synthetic
    t0 = dt.datetime(2026, 5, 26, 2, 0, tzinfo=dt.timezone.utc)
    md = sunmoon.moon_disc(t0, SITE)
    day = out / "Moon" / "2026-05-26"
    truth = synthetic.moon(H, W, W / 2, H / 2, R_PX, phase_deg=md["phase_angle_deg"],
                           bright_pa_deg=md["bright_limb_pa_deg"], seed=1, craters=90)
    off = np.radians(orient.drift_offset_deg("moon", t0, SITE)["offset_deg"])
    frames, _b, _s = synthetic.capture(truth, 30, seed=2, drift_px=(0.6 * np.cos(off), -0.6 * np.sin(off)), max_value=255)
    vig = vignette(H, W, (W * 0.58, H * 0.45))
    frames = [np.clip(f.astype(np.float32) * vig + 12, 0, 255).astype(np.uint8) for f in frames]
    ser(day / "moon_0200.ser", frames, t0.timestamp(), "SampleCam Moon")
    ser(day / "flats" / "flat.ser", flat_frames(vig, 5, 190, 12, 3), t0.timestamp() + 900, "SampleCam Moon")
    ser(day / "darks" / "dark_4ms.ser", dark_frames(5, (H, W), 12, 4), t0.timestamp() + 600, "SampleCam Moon")
    r_arcsec = sunmoon.apparent_radius_deg("moon", t0, SITE)[0] * 3600
    gear_focal["Moon"] = 206.265 * PIXEL_UM / (r_arcsec / R_PX)


# ------------------------------------------------------------------------------ the Sun
def sun(out: Path, gear_focal: dict):
    from astrocore import sunmoon
    from astrocore.lucky import synthetic
    t0 = dt.datetime(2026, 5, 1, 14, 0, tzinfo=dt.timezone.utc)
    day = out / "Sun" / "2026-05-01"
    truth = synthetic.sun(H, W, W / 2, H / 2, R_PX, seed=1, spots=((0.3, -0.2, 0.05, 0.85), (-0.4, 0.3, 0.03, 0.8)))
    frames, _b, _s = synthetic.capture(truth, 30, seed=2, drift_px=(0.6, 0.0), max_value=255)
    vig = vignette(H, W, (W * 0.36, H * 0.62))
    frames = [np.clip(f.astype(np.float32) * vig + 12, 0, 255).astype(np.uint8) for f in frames]
    ser(day / "sun_1400.ser", frames, t0.timestamp(), "SampleCam Sun")
    ser(day / "flats" / "flat.ser", flat_frames(vig, 5, 190, 12, 5), t0.timestamp() + 900, "SampleCam Sun")
    ser(day / "darks" / "dark_4ms.ser", dark_frames(5, (H, W), 12, 6), t0.timestamp() + 600, "SampleCam Sun")
    r_arcsec = sunmoon.apparent_radius_deg("sun", t0)[0] * 3600
    gear_focal["Sun"] = 206.265 * PIXEL_UM / (r_arcsec / R_PX)


# ------------------------------------------------------------------------------ gear and site
def write_gear_and_site(beside: Path, focal: dict, eclipse: dict, comet: dict):
    import sample_dslr
    import sample_eclipse
    gear = {
        "version": 1,
        "cameras": [
            {"name": "Sample Sun Cam", "kind": "planetary", "exif": ["SampleCam Sun"], "pixel_um": PIXEL_UM,
             "pixels": [W, H], "colour": False},
            {"name": "Sample Moon Cam", "kind": "planetary", "exif": ["SampleCam Moon"], "pixel_um": PIXEL_UM,
             "pixels": [W, H], "colour": False},
            {"name": "ZWO ASI224MC", "kind": "planetary", "exif": ["ZWO ASI224MC"], "pixel_um": PIXEL_UM,
             "pixels": [1304, 976], "colour": True},
            {"name": "ZWO ASI533MC Pro", "kind": "astro", "exif": ["ZWO ASI533MC Pro"], "pixel_um": 3.76,
             "pixels": [3008, 3008], "colour": True},
            sample_dslr.gear_camera(),
        ],
        "optics": [
            {"name": "Sample 50 mm scope (Sun)", "kind": "telescope", "aperture_mm": 25, "focal_mm": round(focal["Sun"], 1)},
            {"name": "Sample 50 mm scope (Moon)", "kind": "telescope", "aperture_mm": 25, "focal_mm": round(focal["Moon"], 1)},
            {"name": "Sample planet scope", "kind": "telescope", "aperture_mm": 150, "focal_mm": focal["Jupiter"]},
            {"name": "Sample 300 mm lens", "kind": "lens", "aperture_mm": 60, "focal_mm": 300},
            {"name": "Sample small refractor (eclipse)", "kind": "telescope", "aperture_mm": 30,
             "focal_mm": round(eclipse["focal_mm"], 1)},
            {"name": "Sample 200 mm lens", "kind": "lens", "aperture_mm": 71, "focal_mm": comet["focal_mm"]},
        ],
        "filters": [{"name": "Sample solar film", "kind": "white-light", "od": 5.0}],
        "mounts": [{"name": "Sample mount", "kind": "altaz", "tracking": False},
                   {"name": "Sample tracking mount", "kind": "equatorial", "tracking": True}],
        "setups": [
            {"name": "Sample Sun", "camera": "Sample Sun Cam", "optic": "Sample 50 mm scope (Sun)", "mount": "Sample mount",
             "filters": ["Sample solar film"], "locked": True},
            {"name": "Sample Moon", "camera": "Sample Moon Cam", "optic": "Sample 50 mm scope (Moon)", "mount": "Sample mount",
             "locked": True},
            {"name": "Sample planet", "camera": "ZWO ASI224MC", "optic": "Sample planet scope", "mount": "Sample mount",
             "locked": True},
            {"name": "Sample 300 mm lens", "camera": "ZWO ASI533MC Pro", "optic": "Sample 300 mm lens",
             "mount": "Sample mount", "locked": True},
            # the DSLR: its locked setup is the telescope (the eclipse frames have no lens in EXIF); the
            # comet frames name their 200 mm lens, so they match the lens setup
            {"name": "Sample eclipse", "camera": sample_dslr.CAMERA, "optic": "Sample small refractor (eclipse)",
             "mount": "Sample tracking mount", "locked": True},
            {"name": "Sample 200 mm lens", "camera": sample_dslr.CAMERA, "optic": "Sample 200 mm lens",
             "mount": "Sample tracking mount"},
        ],
        "folders": {},
    }
    (beside / "sample_gear.json").write_text(json.dumps(gear, indent=1) + "\n")
    site = json.loads((ROOT / "astro_site.example.json").read_text(encoding="utf-8"))
    lat, lon, h = sample_eclipse.SITE
    site["sites"].append({"name": "Hallgrimskirkja, Reykjavik (the sample eclipse)", "latitude": lat, "longitude": lon,
                          "elevation_m": h, "timezone": "Atlantic/Reykjavik"})
    (beside / "sample_site.json").write_text(json.dumps(site, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "sample_data" / "library"), help="where the library goes (replaced)")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    focal = {"Jupiter": 860.0}                           # set below once the planet check has measured it
    print("Jupiter ...")
    planet(out)
    print("Sample Nebula ...")
    nebula(out)
    print("Moon ...")
    moon(out, focal)
    print("Sun ...")
    sun(out, focal)
    import sample_comet
    import sample_eclipse
    print("Total Eclipse ...")
    eclipse = sample_eclipse.write(out)
    print("C2020 F3 NEOWISE ...")
    comet = sample_comet.write(out)
    write_gear_and_site(out.parent, focal, eclipse, comet)
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"done: {out}  ({total / 1e6:.1f} MB), sample_gear.json and sample_site.json beside it")


if __name__ == "__main__":
    main()
