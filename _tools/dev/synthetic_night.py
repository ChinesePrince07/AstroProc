#!/usr/bin/env python3
"""Make a synthetic deep-sky night with known answers, for gear nobody on the project owns.

Pick a camera and a telescope or lens (from your gear file, or from the built-in gear list that
AstroProc's Gear tab offers), a target and the conditions, and it writes a night as that gear would:
lights, darks, flats and bias in a photo library, FITS from an astronomy camera and DNG raws from a
DSLR or mirrorless camera. Beside the library it writes a gear file for the night and the answers the
tools should find: the noise-free sky, each frame's offset, rotation and troubles, and every star.

    python dev/synthetic_night.py --out D:\\Synth --camera "ZWO ASI2600MC Pro" --optic "Sky-Watcher Esprit 100ED"
    python dev/synthetic_night.py --out D:\\Synth --camera "Canon EOS 4000D" --optic "Sky-Watcher Evostar 72ED" \\
        --target "M 31" --frames 20 --clouds 2 --trails 1 --rotation 3 --seed 7
    python dev/synthetic_night.py --list cameras ASI         # find names in the built-in gear list

The night is a window of the sensor (--size, 600 x 400 pixels unless said) at the gear's true image
scale, so it stays a few MB. Stars are Gaia's at the target's position (fetched once and cached in
--cache); without internet, or with --random-stars, they are made up, and truth.json says so. The
seed fixes everything else: the same command writes the same night.

What it writes under --out:

    library/<target>/<date>/          the lights, and Darks/, Flats/ and Bias/ beside them
    synthetic_gear.json               the camera, the optics and one setup joining them
    truth/<target>/<date>/truth.json  the settings, the image scale and pointing, each frame's offset,
                                      rotation, transparency and flags, and the star list
    truth/<target>/<date>/sky.fits    the noise-free sky (stars and object, no sky glow), electrons per
                                      second per pixel, one plane per colour, at the reference pointing

Run deepskyproc on it with the night's gear file:

    ASTRO_GEAR=D:\\Synth\\synthetic_gear.json deepskyproc run --root D:\\Synth\\library

The model (see docs/SYNTHETIC-NIGHT.md): a pinhole (gnomonic) projection; Moffat stars from the
seeing; star brightness from Gaia G through the aperture, a fixed throughput and quantum efficiency;
the object as a smooth shape with structure; sky glow from its surface brightness, with a gradient;
vignetting and a dust shadow; shot, read and dark noise, hot pixels, offset, gain and clipping.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "astrocore"))
sys.path.insert(0, str(ROOT / "sample_data"))           # dng.py, the DNG writer

VERSION = "1.0"
PHOTONS_MAG0 = 1.0e10       # electrons per second per m² of aperture from a G = 0 star (throughput and QE in)
SKY_CENTRE = (0.5, 0.5)     # where in the window the target sits
DEFAULT_TARGET = "NGC 9999 - Synthetic Field"   # a designation deepskyproc takes as a target, in no catalogue
NEBULA_TYPES = {"HII", "EmN", "Neb", "RfN", "SNR", "PN", "Cl+N", "DrkN"}
GALAXY_TYPES = {"G", "GPair", "GTrpl", "GGroup"}


# ------------------------------------------------------------------------------ settings and gear
@dataclass
class Night:
    """Everything that decides a night: the command's settings, with the gear's numbers worked out."""
    camera: str
    optic: str
    accessories: list[str] = field(default_factory=list)
    target: str = DEFAULT_TARGET
    ra: float | None = None
    dec: float | None = None
    object: str = "auto"                 # nebula, galaxy, none, auto (from the catalogue's type)
    object_arcmin: float | None = None   # major axis; None: the catalogue's, or a third of the field
    object_sb: float = 18.0              # brightest surface brightness, mag/arcsec²
    date: str = "2026-03-14"
    frames: int = 12
    exposure: float = 120.0
    darks: int = 5
    flats: int = 5
    bias: int = 5
    size: tuple[int, int] = (600, 400)
    angle: float = 0.0                   # the camera's angle: north's direction, degrees east of up
    seeing: float = 3.5                  # star FWHM, arcsec
    sky_mag: float = 20.0                # sky glow, mag/arcsec²
    gradient: float = 0.15               # sky glow's change across the window, share of its level
    read_noise: float | None = None      # electrons; None: 2 (astronomy camera) or 4 (DSLR)
    dark_current: float | None = None    # electrons per second; None: 0.01 or 0.05
    gain: float | None = None            # electrons per ADU; None: 1 (astronomy camera) or 400/ISO
    iso: int = 800
    hot_pixels: int = 20
    vignetting: float = 0.3              # how much darker the window's corners are
    dither: float = 12.0                 # pixels, the largest step either way
    drift: float = 0.4                   # pixels per frame, tracking drift
    rotation: float = 0.0                # degrees of field rotation from the first light to the last
    clouds: int = 0                      # lights dimmed by passing cloud
    trails: int = 0                      # lights with a satellite or plane trail
    blurred: int = 0                     # lights smeared by wind
    mag_limit: float = 20.0              # faintest Gaia star drawn
    random_stars: bool = False
    seed: int = 1
    area_m2: float = 0.0                 # the aperture's light-gathering area: worked out from the optics


def load_gear(path: Path | None) -> dict:
    if path is None:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def find_part(gear: dict, part: str, name: str) -> dict:
    """A camera, optic or accessory by name: from the gear file first, then the built-in list."""
    from astrocore import gear as G
    for e in gear.get(part, []):
        if e.get("name") == name:
            return dict(e)
    e = G.from_database(part, name)
    if e:
        return e
    near = [x.get("name") for x in G.find(part, name, 8)]
    hint = f"; did you mean: {', '.join(near)}" if near else f" (try: --list {part} WORDS)"
    raise SystemExit(f"no {part[:-1] if part != 'accessories' else 'accessory'} called {name!r}"
                     f" in the gear file or the built-in list{hint}")


def night_gear(n: Night, gear: dict) -> tuple[dict, object]:
    """The night's own gear file (the parts and one setup) and that setup, resolved."""
    from astrocore import gear as G
    cam = find_part(gear, "cameras", n.camera)
    opt = find_part(gear, "optics", n.optic)
    accs = [find_part(gear, "accessories", a) for a in n.accessories]
    if not cam.get("exif"):
        cam["exif"] = [cam["name"]]
    setup = {"name": f"Synthetic: {cam['name']} + {opt['name']}", "camera": cam["name"], "optic": opt["name"],
             "accessories": [a["name"] for a in accs], "locked": True}
    if opt.get("kind") == "lens" and not opt.get("focal_mm"):
        raise SystemExit(f"{opt['name']} is a zoom lens: add one with its focal length to a gear file")
    g = {"version": 1, "cameras": [cam], "optics": [opt], "accessories": accs, "setups": [setup]}
    s = G.resolve(g, setup["name"])
    if s is None or not s.pixel_um or not s.focal_mm:
        raise SystemExit("the camera needs a pixel size and the optics a focal length")
    return g, s


def stars_found(path: Path) -> dict:
    """What deepskyproc's inventory measures in this frame (astrocore.frames.analyze, as it is run there):
    the stars it finds, their size and shape. It needs a dozen or so stars to grade and align a frame."""
    from astrocore import frames as F
    from astrocore import readers as R
    R.install()
    mosaic, meta = F.read_mosaic(path)
    m, _small = F.analyze(mosaic, meta)
    return {"stars": int(m["stars"]), "fwhm_px": round(float(m["fwhm_px"]), 3), "elong": round(float(m["elong"]), 3)}


def is_dslr(cam: dict) -> bool:
    return cam.get("kind") in ("dslr", "mirrorless")


def noise_defaults(n: Night, cam: dict) -> tuple[float, float, float, float, float]:
    """(read noise e-, dark current e-/s, gain e-/ADU, black level ADU, white level ADU)."""
    if is_dslr(cam):
        return (n.read_noise if n.read_noise is not None else 4.0,
                n.dark_current if n.dark_current is not None else 0.05,
                n.gain if n.gain is not None else 400.0 / n.iso, 2048.0, 15000.0)
    return (n.read_noise if n.read_noise is not None else 2.0,
            n.dark_current if n.dark_current is not None else 0.01,
            n.gain if n.gain is not None else 1.0, 500.0, 65535.0)


# ------------------------------------------------------------------------------ the sky
@dataclass
class Pointing:
    """Where the window looks: gnomonic projection about (ra, dec), north `angle` degrees east of up."""
    ra: float
    dec: float
    scale: float          # arcsec per pixel
    angle: float
    w: int
    h: int

    @property
    def crpix(self) -> tuple[float, float]:
        return (self.w * SKY_CENTRE[0], self.h * SKY_CENTRE[1])

    def cd(self) -> np.ndarray:
        """Pixel offset (x right, y down) -> (xi east, eta north), degrees."""
        s, a = self.scale / 3600.0, math.radians(self.angle)
        # x right is west with north up as the sky looks through a camera (not mirrored): east is -x
        return s * np.array([[-math.cos(a), -math.sin(a)], [-math.sin(a), math.cos(a)]]) @ np.diag([1.0, -1.0])

    def to_pixels(self, ra, dec):
        ra0, dec0 = math.radians(self.ra), math.radians(self.dec)
        r, d = np.radians(np.asarray(ra, float)), np.radians(np.asarray(dec, float))
        cosc = math.sin(dec0) * np.sin(d) + math.cos(dec0) * np.cos(d) * np.cos(r - ra0)
        xi = np.degrees(np.cos(d) * np.sin(r - ra0) / cosc)
        eta = np.degrees((math.cos(dec0) * np.sin(d) - math.sin(dec0) * np.cos(d) * np.cos(r - ra0)) / cosc)
        p = np.linalg.solve(self.cd(), np.vstack([xi, eta]))
        return p[0] + self.crpix[0], p[1] + self.crpix[1]

    def to_sky(self, x, y):
        xi, eta = np.radians(self.cd() @ np.vstack([np.asarray(x, float) - self.crpix[0],
                                                    np.asarray(y, float) - self.crpix[1]]))
        ra0, dec0 = math.radians(self.ra), math.radians(self.dec)
        rho = np.hypot(xi, eta)
        c = np.arctan(rho)
        with np.errstate(invalid="ignore", divide="ignore"):
            dec = np.where(rho > 0, np.arcsin(np.cos(c) * math.sin(dec0) + eta * np.sin(c) * math.cos(dec0) / rho),
                           dec0)
            ra = ra0 + np.arctan2(xi * np.sin(c), rho * math.cos(dec0) * np.cos(c) - eta * math.sin(dec0) * np.sin(c))
        return np.degrees(ra) % 360.0, np.degrees(dec)

    def wcs_header(self) -> dict:
        cd = self.cd()
        return {"CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CRVAL1": self.ra, "CRVAL2": self.dec,
                "CRPIX1": self.crpix[0] + 1.0, "CRPIX2": self.crpix[1] + 1.0,
                "CD1_1": float(cd[0, 0]), "CD1_2": float(cd[0, 1]), "CD2_1": float(cd[1, 0]), "CD2_2": float(cd[1, 1])}


def star_rgb(bprp):
    """Relative R, G, B response to a star of Gaia colour BP-RP (1, 1, 1 at the Sun's 0.82)."""
    c = np.clip(np.asarray(bprp, float) - 0.82, -1.0, 2.5)
    return np.stack([np.exp(0.35 * c), np.ones_like(c), np.exp(-0.45 * c)], axis=-1)


def stars_for(n: Night, p: Pointing, rng, cache: Path | None) -> tuple[list[dict], str]:
    """The stars in and just around the window: ra, dec, G, BP-RP. Gaia's, or made up."""
    radius = math.hypot(p.w, p.h) / 2 * p.scale / 3600 + 0.02
    if not n.random_stars:
        from astrocore import gaia
        got = gaia.fetch_catalog(p.ra, p.dec, radius, n.mag_limit, cache, timeout_s=60)
        if got.get("ok") and got.get("stars"):
            def ok(v):
                return v is not None and v == v
            return ([{"ra": s["ra"], "dec": s["dec"], "g": s["g"], "bprp": s["bprp"] if ok(s.get("bprp")) else 0.82}
                     for s in got["stars"] if ok(s.get("g"))],
                    "Gaia DR3, " + got.get("source", "VizieR"))
        why = got.get("error") or "no stars came back"
        print(f"Gaia stars not available ({why}); making up a star field instead", file=sys.stderr)
    # about 3000 stars per square degree brighter than G 17 (between the Milky Way and the poles), each
    # magnitude fainter about twice as many
    area = (p.w + 40) * (p.h + 40) * (p.scale / 3600) ** 2
    count = int(rng.poisson(max(30.0, 3000 * 10 ** (0.33 * (n.mag_limit - 17)) * area)))
    g = n.mag_limit - rng.exponential(1 / (0.33 * math.log(10)), count)
    g = np.clip(g, 5.0, n.mag_limit)
    x, y = rng.uniform(-20, p.w + 20, count), rng.uniform(-20, p.h + 20, count)
    ra, dec = p.to_sky(x, y)
    bprp = np.clip(rng.normal(0.9, 0.35, count), -0.2, 3.0)
    return ([{"ra": float(a), "dec": float(b), "g": float(c), "bprp": float(d)}
             for a, b, c, d in zip(ra, dec, g, bprp, strict=True)], "made up (random field)")


def object_kind(n: Night, sky_type: str | None) -> str:
    if n.object != "auto":
        return n.object
    if sky_type in GALAXY_TYPES:
        return "galaxy"
    if sky_type in NEBULA_TYPES or sky_type is None:
        return "nebula"
    return "none"


def object_light(kind: str, n: Night, p: Pointing, size_px: float, pa_deg: float, rng) -> np.ndarray:
    """The object's light at the reference pointing: 3 x H x W, electrons per second per pixel."""
    from scipy import ndimage
    h, w = p.h, p.w
    out = np.zeros((3, h, w), np.float32)
    if kind == "none" or size_px <= 0:
        return out
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = p.crpix
    a = math.radians(pa_deg + p.angle)
    u = (xx - cx) * math.cos(a) + (yy - cy) * math.sin(a)
    v = -(xx - cx) * math.sin(a) + (yy - cy) * math.cos(a)
    if kind == "galaxy":
        rmaj = size_px / 2
        q = 0.45
        r = np.hypot(u / rmaj, v / (rmaj * q))
        disc = np.exp(-r * 3.5)
        bulge = np.exp(-7.67 * (np.hypot(u, v / 0.8) / (0.12 * rmaj)) ** 0.25)
        mott = ndimage.gaussian_filter(rng.normal(0, 1, (h, w)), max(2.0, rmaj / 6))
        arms = 1 + 0.3 * mott / (mott.std() + 1e-9)                             # broad lanes and knots
        shape = np.clip(disc * arms, 0, None) * 0.7 + bulge * 1.2
        colours = [(1.05, 1.0, 0.8, 1.0), (0.85, 1.0, 1.15, 0.0)]          # core yellowish, disc bluish
        core = np.clip(bulge / (bulge.max() + 1e-9), 0, 1)
        planes = [shape * (core * colours[0][i] + (1 - core) * colours[1][i]) for i in range(3)]
    else:
        rmaj = size_px / 2
        blob = np.exp(-((u / rmaj) ** 2 + (v / (0.7 * rmaj)) ** 2))
        off = rng.uniform(-0.5, 0.5, 2) * rmaj
        blob += 0.6 * np.exp(-(((u - off[0]) / (0.5 * rmaj)) ** 2 + ((v - off[1]) / (0.4 * rmaj)) ** 2))
        fil = ndimage.gaussian_filter(rng.normal(0, 1, (h, w)), max(1.5, min(rmaj, max(w, h)) / 12))
        shape = np.clip(blob * (1 + 1.4 * fil / (fil.std() + 1e-9)), 0, None)
        planes = [shape * k for k in (1.0, 0.45, 0.65)]                     # H-alpha pink
    peak = max(float(np.max(planes[1])), 1e-9)
    level = sb_rate(n.object_sb, p.scale, n)                               # at the brightest point, green
    for i in range(3):
        out[i] = planes[i] / peak * level
    return out


def aperture_m2(setup) -> float:
    d = (setup.aperture_mm or setup.focal_mm / 5.0) / 1000.0
    return math.pi * d * d / 4


def mag_rate(mag, area_m2: float):
    """Electrons per second from a source of this magnitude through this aperture."""
    return PHOTONS_MAG0 * area_m2 * 10 ** (-0.4 * np.asarray(mag, float))


def sb_rate(mag_arcsec2: float, scale: float, n: Night) -> float:
    return float(mag_rate(mag_arcsec2, n.area_m2)) * scale * scale


# ------------------------------------------------------------------------------ the frames
@dataclass
class FrameTruth:
    file: str
    time: str
    dx: float             # where the reference pointing's pixel (x, y) lands in this frame: rotate by rot_deg
    dy: float             # about the window's centre, then shift by (dx, dy)
    rot_deg: float
    transparency: float
    fwhm_px: float
    flags: list[str]


def plan_frames(n: Night, rng) -> list[dict]:
    """Each light's offset, rotation and troubles, before drawing it."""
    k = n.frames
    drift_dir = rng.uniform(0, 2 * math.pi)
    # each trouble on frames of its own while there are enough of them (the first light stays clear when it can)
    which = (rng.permutation(k - 1) + 1).tolist() if n.clouds + n.trails + n.blurred < k else []
    if which:
        clouds = set(which[:n.clouds])
        trails = set(which[n.clouds:n.clouds + n.trails])
        blurred = set(which[n.clouds + n.trails:n.clouds + n.trails + n.blurred])
    else:
        clouds, trails, blurred = (set(rng.permutation(k)[:c].tolist()) for c in (n.clouds, n.trails, n.blurred))
    out = []
    for i in range(k):
        d = rng.uniform(-n.dither, n.dither, 2) if n.dither > 0 and i > 0 else np.zeros(2)
        dx = float(d[0] + n.drift * i * math.cos(drift_dir))
        dy = float(d[1] + n.drift * i * math.sin(drift_dir))
        rot = float(n.rotation * i / (k - 1)) if k > 1 else 0.0
        flags = []
        t = 1.0
        if i in clouds:
            t = float(rng.uniform(0.25, 0.6))
            flags.append("cloud")
        if i in trails:
            flags.append("trail")
        if i in blurred:
            flags.append("blurred")
        out.append({"dx": dx, "dy": dy, "rot": rot, "t": t, "flags": flags})
    return out


def moffat_stamp(xs, ys, fwhm: float, elong: float, ang: float, half: int):
    """A Moffat (beta 3) star at (xs, ys) on its own small grid, total 1; returns (img, x0, y0)."""
    beta = 3.0
    alpha = fwhm / (2 * math.sqrt(2 ** (1 / beta) - 1))
    x0, y0 = int(math.floor(xs)) - half, int(math.floor(ys)) - half
    yy, xx = np.mgrid[y0:y0 + 2 * half + 1, x0:x0 + 2 * half + 1].astype(np.float32)
    u, v = xx - xs, yy - ys
    c, s = math.cos(ang), math.sin(ang)
    a1, a2 = alpha * elong, alpha
    r2 = ((u * c + v * s) / a1) ** 2 + ((-u * s + v * c) / a2) ** 2
    img = (beta - 1) / (math.pi * a1 * a2) * (1 + r2) ** (-beta)
    return img, x0, y0


def render_stars(rgb, xs, ys, flux_rgb, fwhm, elong=1.0, ang=0.0):
    h, w = rgb.shape[1:]
    half = int(math.ceil(3 * fwhm * elong)) + 2
    for x, y, f in zip(xs, ys, flux_rgb, strict=True):
        if x < -half or y < -half or x >= w + half or y >= h + half:
            continue
        img, x0, y0 = moffat_stamp(float(x), float(y), fwhm, elong, ang, half)
        ax0, ay0, ax1, ay1 = max(x0, 0), max(y0, 0), min(x0 + img.shape[1], w), min(y0 + img.shape[0], h)
        if ax1 <= ax0 or ay1 <= ay0:
            continue
        sub = img[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
        for ch in range(3):
            rgb[ch, ay0:ay1, ax0:ax1] += sub * f[ch]


def transform(x, y, f: dict, p: Pointing):
    """Reference pixel -> this frame's pixel."""
    cx, cy = p.w / 2, p.h / 2
    a = math.radians(f["rot"])
    xr = (x - cx) * math.cos(a) - (y - cy) * math.sin(a) + cx + f["dx"]
    yr = (x - cx) * math.sin(a) + (y - cy) * math.cos(a) + cy + f["dy"]
    return xr, yr


def warp_object(obj: np.ndarray, f: dict, p: Pointing) -> np.ndarray:
    """The object's reference image as this frame sees it (inverse of transform, bilinear)."""
    from scipy import ndimage
    h, w = obj.shape[1:]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    cx, cy = p.w / 2, p.h / 2
    a = math.radians(-f["rot"])
    u, v = xx - cx - f["dx"], yy - cy - f["dy"]
    xs = u * math.cos(a) - v * math.sin(a) + cx
    ys = u * math.sin(a) + v * math.cos(a) + cy
    return np.stack([ndimage.map_coordinates(obj[c], [ys, xs], order=1, mode="constant", cval=0.0)
                     for c in range(obj.shape[0])]).astype(np.float32)


def flat_field(p: Pointing, n: Night, rng) -> np.ndarray:
    yy, xx = np.mgrid[0:p.h, 0:p.w].astype(np.float32)
    r = np.hypot(xx - p.w / 2, yy - p.h / 2) / np.hypot(p.w / 2, p.h / 2)
    v = 1 - n.vignetting * r ** 2
    dx, dy = rng.uniform(0.15, 0.85) * p.w, rng.uniform(0.15, 0.85) * p.h
    d = np.hypot(xx - dx, yy - dy)
    rad = max(4.0, 0.025 * p.w)
    v *= 1 - 0.18 * np.exp(-((d - rad) / (0.35 * rad)) ** 2)                 # a dust donut
    return v.astype(np.float32)


def sky_glow(p: Pointing, n: Night, ang: float) -> np.ndarray:
    yy, xx = np.mgrid[0:p.h, 0:p.w].astype(np.float32)
    along = ((xx - p.w / 2) * math.cos(ang) + (yy - p.h / 2) * math.sin(ang)) / max(p.w, p.h)
    level = sb_rate(n.sky_mag, p.scale, n)
    base = level * (1 + n.gradient * along)
    return np.stack([base * k for k in (1.08, 1.0, 0.85)]).astype(np.float32)   # a little orange


def add_trail(rgb, rng, fwhm: float, level: float):
    from scipy import ndimage
    h, w = rgb.shape[1:]
    a = rng.uniform(0, math.pi)
    x0, y0 = rng.uniform(0.2, 0.8) * w, rng.uniform(0.2, 0.8) * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.abs(-(xx - x0) * math.sin(a) + (yy - y0) * math.cos(a))
    line = np.exp(-0.5 * (dist / (fwhm / 2.355)) ** 2)
    line = ndimage.gaussian_filter1d(line, 1.0, axis=0) * level
    for ch, k in enumerate((1.0, 1.0, 0.95)):
        rgb[ch] += line * k


def mosaic(rgb: np.ndarray, colour: bool) -> np.ndarray:
    if not colour:
        return rgb.sum(axis=0) / 3
    out = np.empty(rgb.shape[1:], np.float32)
    out[0::2, 0::2] = rgb[0][0::2, 0::2]
    out[0::2, 1::2] = rgb[1][0::2, 1::2]
    out[1::2, 0::2] = rgb[1][1::2, 0::2]
    out[1::2, 1::2] = rgb[2][1::2, 1::2]
    return out


class Sensor:
    """Electrons in, ADU out: dark current with hot pixels, shot and read noise, gain, offset, clipping."""

    def __init__(self, n: Night, cam: dict, p: Pointing, seed: int):
        self.read, self.dark, self.gain, self.black, self.white = noise_defaults(n, cam)
        r = np.random.default_rng(seed + 7919)
        self.hot = (r.integers(0, p.h, n.hot_pixels), r.integers(0, p.w, n.hot_pixels))
        self.hot_rate = r.uniform(20, 200, n.hot_pixels).astype(np.float32)      # electrons per second
        self.banding = r.normal(0, 0.6, (p.h, 1)).astype(np.float32)            # row banding, ADU

    def read_out(self, electrons: np.ndarray, exposure: float, rng) -> np.ndarray:
        e = electrons.astype(np.float32) + self.dark * exposure
        e[self.hot] += self.hot_rate * exposure
        e = rng.poisson(np.clip(e, 0, 1e7)).astype(np.float32)
        e += rng.normal(0, self.read, e.shape).astype(np.float32)
        adu = e / self.gain + self.black + self.banding
        return np.clip(np.rint(adu), 0, self.white)


# ------------------------------------------------------------------------------ writing
def write_float_fits(path: Path, img: np.ndarray, header: dict) -> None:
    """A float32 FITS (BITPIX -32): the truth image, as Siril, PixInsight or astropy read it."""
    cards = {"SIMPLE": True, "BITPIX": -32, "NAXIS": img.ndim}
    for i, d in enumerate(reversed(img.shape), 1):
        cards[f"NAXIS{i}"] = int(d)
    cards.update(header)

    def card(k, v):
        if isinstance(v, bool):
            return f"{k:<8}= {'T' if v else 'F':>20}"
        if isinstance(v, (int, np.integer)):
            return f"{k:<8}= {int(v):>20d}"
        if isinstance(v, (float, np.floating)):
            return f"{k:<8}= {float(v):>20.12G}"
        return f"{k:<8}= '{str(v)[:66]}'"
    text = "".join(f"{card(k, v):<80}" for k, v in cards.items()) + f"{'END':<80}"
    text += " " * (-len(text) % 2880)
    raw = img.astype(">f4").tobytes()
    raw += b"\0" * (-len(raw) % 2880)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("ascii") + raw)


class Writer:
    """Writes a frame as the camera would: FITS (astronomy camera) or DNG raw (DSLR, mirrorless)."""

    def __init__(self, n: Night, setup, sensor: Sensor, p: Pointing):
        self.n, self.s, self.sensor, self.p = n, setup, sensor, p
        self.cam = setup.camera
        self.colour = bool(self.cam.get("colour", True))
        self.model = (self.cam.get("exif") or [self.cam["name"]])[0]
        self.ext = ".dng" if is_dslr(self.cam) else ".fits"

    def write(self, path: Path, adu: np.ndarray, kind: str, when: dt.datetime, exposure: float) -> Path:
        path = path.with_suffix(self.ext)
        path.parent.mkdir(parents=True, exist_ok=True)
        if self.ext == ".dng":
            import dng
            brand = self.cam.get("brand") or self.model.split()[0]
            dng.write_dng(path, adu, black=int(self.sensor.black), white=int(self.sensor.white), make=brand,
                          model=self.model, when=when.replace(tzinfo=None), exposure_s=exposure, iso=self.n.iso,
                          focal_mm=self.s.focal_mm if self.s.is_lens else None,
                          f_number=round(self.s.f_ratio, 1) if self.s.is_lens and self.s.f_ratio else None)
            return path
        from astrocore import readers as R
        hdr = {"IMAGETYP": {"light": "Light Frame", "dark": "Dark Frame", "flat": "Flat Frame",
                            "bias": "Bias Frame"}[kind],
               "EXPTIME": float(exposure), "GAIN": 100, "OFFSET": int(self.sensor.black), "CCD-TEMP": -10.0,
               "DATE-OBS": when.isoformat(timespec="milliseconds").replace("+00:00", ""),
               "INSTRUME": self.model, "TELESCOP": self.s.optic.get("name", ""), "FOCALLEN": round(self.s.focal_mm, 1),
               "XPIXSZ": self.s.pixel_um, "YPIXSZ": self.s.pixel_um, "XBINNING": 1, "YBINNING": 1}
        if self.colour:
            hdr.update(BAYERPAT="RGGB", XBAYROFF=0, YBAYROFF=0)
        if kind == "light":
            hdr.update(OBJECT=self.n.target, RA=round(self.p.ra, 5), DEC=round(self.p.dec, 5))
        R.write_fits(path, adu, hdr)
        return path


def safe_name(s: str) -> str:
    return "".join(c for c in s if c.isalnum() or c in " .-_").strip() or DEFAULT_TARGET


# ------------------------------------------------------------------------------ the night
def make_night(n: Night, out: Path, gear_file: Path | None = None, cache: Path | None = None) -> dict:
    """Write the night under `out` and return its truth (also written as truth.json)."""
    from astrocore import skycat
    rng = np.random.default_rng(n.seed)
    gear, setup = night_gear(n, load_gear(gear_file))
    w, h = n.size
    if w % 2 or h % 2 or w < 64 or h < 64:
        raise SystemExit("--size must be even and at least 64 x 64")
    full = setup.camera.get("pixels")
    if full and (w > full[0] or h > full[1]):
        w, h = min(w, full[0]) // 2 * 2, min(h, full[1]) // 2 * 2
    n.size = (w, h)
    n.area_m2 = aperture_m2(setup)
    sky_type, maj, pa = None, None, 0.0
    if n.ra is None or n.dec is None:
        obj = skycat.find(n.target) if n.target != DEFAULT_TARGET else None
        if obj:
            n.ra, n.dec, sky_type = obj.ra, obj.dec, obj.type
            maj = obj.maj_arcmin if obj.maj_arcmin == obj.maj_arcmin else None
            pa = obj.pa_deg if obj.pa_deg == obj.pa_deg else 0.0
        else:
            if n.target != DEFAULT_TARGET:
                print(f"{n.target!r} isn't in the catalogue: using a made-up position", file=sys.stderr)
            n.ra, n.dec = float(rng.uniform(0, 360)), float(rng.uniform(-30, 70))
    p = Pointing(n.ra, n.dec, setup.scale_arcsec_px, n.angle, w, h)
    kind = object_kind(n, sky_type)
    arcmin = n.object_arcmin or maj or (min(w, h) * p.scale / 60 / 3)
    size_px = arcmin * 60 / p.scale
    stars, source = stars_for(n, p, rng, cache)
    obj = object_light(kind, n, p, size_px, pa, rng)

    ra = np.array([s["ra"] for s in stars]) if stars else np.zeros(0)
    dec = np.array([s["dec"] for s in stars]) if stars else np.zeros(0)
    sx, sy = p.to_pixels(ra, dec) if len(ra) else (np.zeros(0), np.zeros(0))
    rate = mag_rate([s["g"] for s in stars], n.area_m2) if stars else np.zeros(0)
    rgb_w = star_rgb([s["bprp"] for s in stars]) if stars else np.zeros((0, 3))
    flux = rate[:, None] * rgb_w                                            # electrons per second, R G B
    fwhm = n.seeing / p.scale

    truth_sky = obj.copy()
    render_stars(truth_sky, sx, sy, flux, fwhm)
    flat = flat_field(p, n, rng)
    sensor = Sensor(n, setup.camera, p, n.seed)
    writer = Writer(n, setup, sensor, p)
    glow = sky_glow(p, n, rng.uniform(0, 2 * math.pi))
    plan = plan_frames(n, rng)

    tdir = safe_name(n.target)
    night = out / "library" / tdir / n.date
    t0 = dt.datetime.fromisoformat(n.date).replace(hour=21, tzinfo=dt.timezone.utc)
    frames: list[FrameTruth] = []
    for i, f in enumerate(plan):
        frng = np.random.default_rng([n.seed, 1, i])
        rgb = warp_object(obj, f, p) * f["t"]
        xs, ys = transform(sx, sy, f, p)
        elong, ang, fw = 1.0, 0.0, fwhm
        if "blurred" in f["flags"]:
            elong, ang = float(frng.uniform(1.8, 2.6)), float(frng.uniform(0, math.pi))
        render_stars(rgb, xs, ys, flux * f["t"], fw, elong, ang)
        rgb += glow * (1 + 0.5 * (1 - f["t"]))                              # cloud lit by the town
        if "trail" in f["flags"]:
            add_trail(rgb, frng, fwhm, 40 * sb_rate(n.sky_mag, p.scale, n))
        e = mosaic(rgb * flat[None], writer.colour) * n.exposure
        when = t0 + dt.timedelta(seconds=(n.exposure + 4) * i)
        path = writer.write(night / f"Light_{i:03d}", sensor.read_out(e, n.exposure, frng), "light", when, n.exposure)
        frames.append(FrameTruth(path.name, when.isoformat(), round(f["dx"], 4), round(f["dy"], 4),
                                 round(f["rot"], 5), round(f["t"], 4), round(fw * (elong if elong > 1 else 1), 3),
                                 f["flags"]))
    end = t0 + dt.timedelta(seconds=(n.exposure + 4) * n.frames + 600)
    zero = np.zeros((p.h, p.w), np.float32)
    for i in range(n.darks):
        r = np.random.default_rng([n.seed, 2, i])
        writer.write(night / "Darks" / f"Dark_{i:03d}", sensor.read_out(zero, n.exposure, r), "dark",
                     end + dt.timedelta(seconds=(n.exposure + 4) * i), n.exposure)
    flat_exp = 1.0
    flat_e = (sensor.white - sensor.black) * 0.45 * sensor.gain                  # about half full
    for i in range(n.flats):
        r = np.random.default_rng([n.seed, 3, i])
        lit = mosaic(np.stack([flat * k for k in (0.9, 1.0, 0.8)]), writer.colour) * flat_e
        writer.write(night / "Flats" / f"Flat_{i:03d}", sensor.read_out(lit, flat_exp, r), "flat",
                     end + dt.timedelta(hours=1, seconds=5 * i), flat_exp)
    for i in range(n.bias):
        r = np.random.default_rng([n.seed, 4, i])
        writer.write(night / "Bias" / f"Bias_{i:03d}", sensor.read_out(zero, 0.0, r), "bias",
                     end + dt.timedelta(hours=1, minutes=5, seconds=i), 0.0)

    found = stars_found(night / frames[0].file)

    gear_path = out / "synthetic_gear.json"
    gear_path.write_text(json.dumps(gear, indent=1), encoding="utf-8")
    tpath = out / "truth" / tdir / n.date
    sky_hdr = {"BUNIT": "electrons/s", "OBJECT": n.target, "COMMENT": "noise-free sky, no glow or vignetting",
               **p.wcs_header()}
    write_float_fits(tpath / "sky.fits", truth_sky if writer.colour else truth_sky.sum(axis=0) / 3, sky_hdr)
    read, dark, gain, black, white = noise_defaults(n, setup.camera)
    settings = {k: v for k, v in asdict(n).items()}
    truth = {
        "generator": f"synthetic_night {VERSION}", "settings": settings,
        "setup": setup.to_dict(), "gear_file": gear_path.name,
        "pointing": {"ra": p.ra, "dec": p.dec, "scale_arcsec_px": p.scale, "angle_deg": p.angle,
                     "width": p.w, "height": p.h, "wcs": p.wcs_header()},
        "object": {"kind": kind, "catalogue_type": sky_type, "major_arcmin": round(arcmin, 3),
                   "pa_deg": pa},
        "sensor": {"colour": writer.colour, "bayer": "RGGB" if writer.colour else None, "file": writer.ext,
                   "read_noise_e": read, "dark_current_e_s": dark, "gain_e_adu": gain,
                   "black_adu": black, "white_adu": white, "hot_pixels": [[int(y), int(x)] for y, x in zip(
                       *sensor.hot, strict=True)]},
        "sky": {"glow_e_s_px": round(sb_rate(n.sky_mag, p.scale, n), 5), "fwhm_px": round(fwhm, 4),
                "aperture_m2": round(n.area_m2, 6)},
        "frames_note": ("a reference pixel (x, y) lands in a light at: rotate by rot_deg (counter-clockwise "
                        "on screen) about the window's centre (width/2, height/2), then add (dx, dy)"),
        "frames": [asdict(f) for f in frames],
        "calibration": {"darks": n.darks, "flats": n.flats, "bias": n.bias},
        "stars_source": source,
        "first_light_measured": found,
        "stars": [{"x": round(float(x), 3), "y": round(float(y), 3), "ra": round(s["ra"], 7),
                   "dec": round(s["dec"], 7), "g": round(s["g"], 3), "bprp": round(s["bprp"], 3),
                   "e_s": [round(float(v), 3) for v in fl]}
                  for x, y, s, fl in zip(sx, sy, stars, flux, strict=True)
                  if -10 <= x < p.w + 10 and -10 <= y < p.h + 10],
    }
    tpath.mkdir(parents=True, exist_ok=True)
    (tpath / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    return truth


# ------------------------------------------------------------------------------ the command
def build_parser() -> argparse.ArgumentParser:
    d = Night("", "")
    ap = argparse.ArgumentParser(prog="synthetic_night", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", nargs="+", metavar=("PART", "WORDS"),
                    help="list built-in gear: cameras, optics or accessories, then words to match")
    ap.add_argument("--out", type=Path, help="folder for the library, gear file and truth (made if needed)")
    ap.add_argument("--gear", type=Path, help="a gear file to take the parts from (else the built-in list)")
    ap.add_argument("--camera", help="camera name, as in the gear file or the built-in list")
    ap.add_argument("--optic", help="telescope or lens name")
    ap.add_argument("--accessory", action="append", default=[], help="reducer, Barlow ... (repeatable)")
    ap.add_argument("--target", default=d.target, help="object name (\"M 42\", \"NGC 7000\"); sets the position")
    ap.add_argument("--ra", type=float, help="degrees (with --dec, instead of a catalogue object)")
    ap.add_argument("--dec", type=float, help="degrees")
    ap.add_argument("--object", choices=["auto", "nebula", "galaxy", "none"], default=d.object)
    ap.add_argument("--object-arcmin", type=float, help="the object's major axis")
    ap.add_argument("--object-sb", type=float, default=d.object_sb, help="its brightest part, mag/arcsec²")
    ap.add_argument("--date", default=d.date, help="the night, YYYY-MM-DD (lights start 21:00 UTC)")
    ap.add_argument("--frames", type=int, default=d.frames, help="lights")
    ap.add_argument("--exposure", type=float, default=d.exposure, help="seconds per light and dark")
    ap.add_argument("--darks", type=int, default=d.darks)
    ap.add_argument("--flats", type=int, default=d.flats)
    ap.add_argument("--bias", type=int, default=d.bias)
    ap.add_argument("--size", default="x".join(map(str, d.size)), help="window of the sensor, WxH pixels")
    ap.add_argument("--angle", type=float, default=d.angle, help="camera angle, degrees")
    ap.add_argument("--seeing", type=float, default=d.seeing, help="star FWHM, arcsec")
    ap.add_argument("--sky-mag", type=float, default=d.sky_mag, help="sky glow, mag/arcsec²")
    ap.add_argument("--gradient", type=float, default=d.gradient, help="sky glow's change across the window")
    ap.add_argument("--read-noise", type=float, help="electrons")
    ap.add_argument("--dark-current", type=float, help="electrons per second")
    ap.add_argument("--gain", type=float, help="electrons per ADU")
    ap.add_argument("--iso", type=int, default=d.iso, help="DSLR ISO (sets the gain)")
    ap.add_argument("--hot-pixels", type=int, default=d.hot_pixels)
    ap.add_argument("--vignetting", type=float, default=d.vignetting)
    ap.add_argument("--dither", type=float, default=d.dither, help="pixels, the largest step either way")
    ap.add_argument("--drift", type=float, default=d.drift, help="pixels per frame")
    ap.add_argument("--rotation", type=float, default=d.rotation, help="degrees from the first light to the last")
    ap.add_argument("--clouds", type=int, default=d.clouds, help="lights dimmed by cloud")
    ap.add_argument("--trails", type=int, default=d.trails, help="lights with a satellite trail")
    ap.add_argument("--blurred", type=int, default=d.blurred, help="lights smeared by wind")
    ap.add_argument("--mag-limit", type=float, default=d.mag_limit, help="faintest star, Gaia G")
    ap.add_argument("--random-stars", action="store_true", help="made-up stars, no internet needed")
    ap.add_argument("--cache", type=Path, help="Gaia cache folder (default: OUT/gaia_cache)")
    ap.add_argument("--seed", type=int, default=d.seed)
    return ap


def night_from_args(a) -> Night:
    try:
        w, h = (int(v) for v in a.size.lower().split("x"))
    except ValueError:
        raise SystemExit("--size is WxH, e.g. 600x400") from None
    for name in ("frames", "darks", "flats", "bias", "clouds", "trails", "blurred", "hot_pixels"):
        if getattr(a, name) < 0:
            raise SystemExit(f"--{name.replace('_', '-')} can't be negative")
    if a.frames < 1 or max(a.clouds, a.trails, a.blurred) > a.frames:
        raise SystemExit("--frames must be at least 1, and at least --clouds, --trails and --blurred")
    if (a.ra is None) != (a.dec is None):
        raise SystemExit("give both --ra and --dec, or neither")
    dt.date.fromisoformat(a.date)
    return Night(camera=a.camera, optic=a.optic, accessories=a.accessory, target=a.target, ra=a.ra, dec=a.dec,
                 object=a.object, object_arcmin=a.object_arcmin, object_sb=a.object_sb, date=a.date,
                 frames=a.frames, exposure=a.exposure, darks=a.darks, flats=a.flats, bias=a.bias, size=(w, h),
                 angle=a.angle, seeing=a.seeing, sky_mag=a.sky_mag, gradient=a.gradient, read_noise=a.read_noise,
                 dark_current=a.dark_current, gain=a.gain, iso=a.iso, hot_pixels=a.hot_pixels,
                 vignetting=a.vignetting, dither=a.dither, drift=a.drift, rotation=a.rotation, clouds=a.clouds,
                 trails=a.trails, blurred=a.blurred, mag_limit=a.mag_limit, random_stars=a.random_stars, seed=a.seed)


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    if a.list:
        from astrocore import gear as G
        part = a.list[0]
        if part not in ("cameras", "optics", "accessories"):
            raise SystemExit("--list cameras, optics or accessories")
        for e in G.find(part, " ".join(a.list[1:]), 200):
            print(e["name"])
        return 0
    if not (a.out and a.camera and a.optic):
        raise SystemExit("--out, --camera and --optic are needed (or --list to find names)")
    n = night_from_args(a)
    if n.frames < 5:
        print("note: deepskyproc stacks a light group of 5 frames or more (stack.min_frames)", file=sys.stderr)
    out = a.out
    night_gear(n, load_gear(a.gear))                                          # names checked before writing
    if (out / "library").exists() and any((out / "library").iterdir()):
        raise SystemExit(f"{out / 'library'} isn't empty: pick a new --out (nothing is overwritten)")
    out.mkdir(parents=True, exist_ok=True)
    truth = make_night(n, out, a.gear, a.cache or out / "gaia_cache")
    s, pt = truth["setup"], truth["pointing"]
    print(f"{len(truth['frames'])} lights of {n.target} ({truth['object']['kind']}) with {s['name']}: "
          f"{s['scale_arcsec_px']}\"/px, {pt['width']} x {pt['height']} px; {len(truth['stars'])} stars, "
          f"{truth['stars_source']}")
    found = truth["first_light_measured"]["stars"]
    if found < 20:
        print(f"note: deepskyproc's inventory finds only {found} stars in the first light (it needs a dozen or so "
              "in every frame): try a larger --size, a fainter --object-sb or a richer field", file=sys.stderr)
    print(f"library: {out / 'library'}\ngear:    {out / truth['gear_file']}\ntruth:   {out / 'truth'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
