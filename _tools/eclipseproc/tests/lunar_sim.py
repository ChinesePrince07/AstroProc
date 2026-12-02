"""A synthetic lunar eclipse photo session, built from the ephemeris.

Used by lunar_check.py. Bracketed exposures of the Moon through a whole lunar
eclipse, as a DSLR on a tracking mount would take them, written as empty files
whose pixels and EXIF come from this module (the `frames` readers are swapped
for fakes, like eclipse_sim.py).

What is in the frames:
  * the Moon (topocentric size), with dark maria and bright highlands;
  * Earth's penumbra dimming it (the fraction of the Sun's disc still seen from
    each point), and the umbra: dark, reddish, darkest towards its centre, its
    edge blurred by the atmosphere;
  * the camera turned on the sky (psi0) and drifting, the Moon wandering in
    the frame (imperfect tracking), seeing blur;
  * the camera clock on standard time while daylight time was in force (one
    whole hour wrong) and some seconds fast;
  * bias, dark and flat frames.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np
from scipy import ndimage

import eclipseproc  # noqa: F401  (finds astrocore)
from astrocore import sunmoon as ephem

import _spawn  # noqa: E402  (tests/: the readers reach every worker)

CFA = [[0, 1], [3, 2]]
BLACK, WHITE = 2048.0, 15000.0
DAYLIGHT = np.array([0.55, 1.0, 0.72])           # raw channel response to sunlight (R, G, B)
UMBRA_TINT = np.array([1.0, 0.42, 0.18])          # light refracted through Earth's atmosphere


class LunarSim:
    def __init__(self, start_utc: dt.datetime, lat: float, lon: float, height_m: float = 0.0, *,
                 camera_utc_offset_h: float = -5.0, clock_fast_s: float = 83.0, psi0_deg: float = 31.0,
                 drift_deg_h: float = 0.5, H: int = 1200, W: int = 1800, r_moon: float = 210.0,
                 seed: int = 11, mirrored: bool = False):
        self.lat, self.lon, self.h = lat, lon, height_m
        self.H, self.W, self.r_moon0 = H, W, r_moon
        self.cam_tz = dt.timezone(dt.timedelta(hours=camera_utc_offset_h))
        self.clock_fast = clock_fast_s
        self.psi0, self.drift = psi0_deg, drift_deg_h
        self.mirrored = mirrored                 # a diagonal: east and west swapped
        self.focal_step = None                   # (UTC, factor): every size times factor from then on
        self.ecl = ephem.lunar_eclipse(start_utc)
        assert self.ecl["type"], "no lunar eclipse"
        self.sd0 = ephem.moon_sky(self.ecl["max"], lat, lon, height_m)["sd_moon_deg"]
        self._grids()
        rng = np.random.default_rng(seed)
        # albedo in Moon coordinates (units of the Moon's radius): maria as soft dark blobs
        self.maria = [(rng.uniform(-0.6, 0.6), rng.uniform(-0.6, 0.6), rng.uniform(0.12, 0.35),
                       rng.uniform(0.25, 0.45)) for _ in range(9)]
        self.craters = [(rng.uniform(-0.9, 0.9), rng.uniform(-0.9, 0.9), rng.uniform(0.01, 0.04)) for _ in range(40)]
        self.files: dict[str, dict] = {}

    # ------------------------------------------------------------------ geometry
    def geometry(self, t: dt.datetime) -> dict:
        sky = ephem.moon_sky(t, self.lat, self.lon, self.h)
        sh = ephem.shadow(t)
        ts = (t - self.ecl["P1"]).total_seconds()
        psi = math.radians(self.psi0 + self.drift * ts / 3600)
        mx = self.W / 2 + 120 * math.sin(ts / 2600)
        my = self.H / 2 + 50 * math.cos(ts / 1900)
        r = self.r_moon0 * sky["sd_moon_deg"] / self.sd0      # the Moon's topocentric size
        fs = getattr(self, "focal_step", None)
        if fs and t >= fs[0]:
            r *= fs[1]
        return {"moon": (mx, my), "r": r, "psi": psi, "shadow": sh, "sky": sky,
                "deg_px": r / sh["sd_moon"]}            # image px per degree (geocentric shadow units)

    def _sky_to_img(self, psi, dx_e, dy_n):
        """A sky offset (east, north) to an image offset (x right, y down): the same camera
        convention as eclipse_sim.py and composite.display_matrix (east left of north,
        the camera turned by psi)."""
        c, s = math.cos(psi), math.sin(psi)
        if getattr(self, "mirrored", False):
            dx_e = -dx_e
        return -dx_e * c - dy_n * s, dx_e * s - dy_n * c

    # ------------------------------------------------------------------ pixels
    def light(self, t: dt.datetime, exposure: float, iso: int, seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        g = self.geometry(t)
        mx, my = g["moon"]
        r = g["r"]
        u = (self.xx - mx) / r
        v = (self.yy - my) / r
        rr = np.hypot(u, v)
        disc = rr < 1
        # albedo (fixed on the sky: an equatorial mount keeps north fixed apart from drift)
        alb = np.ones_like(u) * 0.95
        for cx, cy, s, depth in self.maria:
            alb -= depth * np.exp(-((u - cx) ** 2 + (v - cy) ** 2) / (2 * s * s))
        for cx, cy, s in self.craters:
            alb += 0.15 * np.exp(-((u - cx) ** 2 + (v - cy) ** 2) / (2 * s * s))
        alb = np.clip(alb, 0.3, 1.2)
        limb = 1 - 0.15 * (1 - np.sqrt(np.clip(1 - rr ** 2, 0, 1)))     # the full Moon is fairly flat
        # Earth's shadow: distance of every pixel from the shadow axis, in degrees
        sh = g["shadow"]
        pa = math.radians(sh["pa"])
        ox, oy = self._sky_to_img(g["psi"], sh["sep"] * math.sin(pa), sh["sep"] * math.cos(pa))
        sx, sy = mx + ox * g["deg_px"], my + oy * g["deg_px"]
        d = np.hypot(self.xx - sx, self.yy - sy) / g["deg_px"]
        ru, rp = sh["r_umbra"], sh["r_penumbra"]
        frac = np.clip((d - ru) / (rp - ru), 0, 1)                         # Sun's disc seen
        sun = frac ** 1.3                                                  # (area of a disc, roughly)
        edge = np.clip((d - ru) / 0.03 + 0.5, 0, 1)                         # the umbra edge, blurred
        deep = np.clip(d / ru, 0, 1)
        umbra = 2.5e-4 * (0.3 + 3.0 * deep ** 4)                           # darkest at the centre
        rgb = np.zeros((self.H, self.W, 3), np.float32)
        for k in range(3):
            lit = sun * DAYLIGHT[k]
            red = umbra * UMBRA_TINT[k] * DAYLIGHT[0]
            rgb[..., k] = np.where(disc, alb * limb * (edge * np.maximum(lit, red) + (1 - edge) * red), 0)
        rgb = ndimage.gaussian_filter(rgb, (rng.uniform(0.8, 1.8),) * 2 + (0,))
        k_sig = 1.8e6 * exposure * iso / 100.0                               # full Moon, 1/250 s ISO 100: ~7000 ADU
        sig = k_sig * rgb[self.yy.astype(int), self.xx.astype(int), self.cidx] + 6.0 * exposure * iso / 100
        img = BLACK + sig + rng.normal(0, 1, sig.shape) * np.sqrt(0.42 * sig + 49 * (iso / 100) ** 0.5)
        return img.astype(np.float32)

    def calib(self, kind: str, seed: int, exposure: float = 1.0, iso: int = 800) -> np.ndarray:
        rng = np.random.default_rng(seed)
        H, W = self.H, self.W
        if kind == "bias":
            return (BLACK + rng.normal(0, 7, (H, W))).astype(np.float32)
        if kind == "dark":
            img = BLACK + 0.5 * exposure * iso / 100 + rng.normal(0, 7.5, (H, W))
            hot = np.random.default_rng(99)
            img[hot.integers(0, H, 200), hot.integers(0, W, 200)] += 300 * exposure * iso / 100
            return img.astype(np.float32)
        r2 = ((self.xx - W / 2) ** 2 + (self.yy - H / 2) ** 2) / (W / 2) ** 2
        sig = 7000.0 * (1 - 0.12 * r2)
        return (BLACK + sig + rng.normal(0, 1, (H, W)) * np.sqrt(0.42 * sig + 49)).astype(np.float32)

    # ------------------------------------------------------------------ session
    def add(self, folder: Path, kind: str, t_utc, exposure: float, iso: int, subdir: str = "") -> str:
        n = len(self.files) + 1
        name = f"IMG_{5000 + n:04d}.CR2"
        d = folder / subdir if subdir else folder
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(b"")
        cam = (t_utc.astimezone(self.cam_tz) + dt.timedelta(seconds=self.clock_fast)).replace(tzinfo=None)
        self.files[name] = {"kind": kind, "t": t_utc, "seed": 3000 + n, "exp": exposure, "iso": iso,
                            "exif": {"timestamp": cam.isoformat(timespec="milliseconds"), "exposure_s": exposure,
                                     "iso": iso, "camera": "Canon EOS 4000D"}}
        return name

    def shoot(self, folder: Path, every_s: float = 900.0, start: str = "P1", end: str = "P4") -> None:
        e = self.ecl
        t = e[start] + dt.timedelta(minutes=10)
        stop = e[end] - dt.timedelta(minutes=10)
        while t < stop:
            sh = ephem.shadow(t)
            f = ephem.umbra_fraction(sh["sep"], sh["r_umbra"], sh["sd_moon"])
            if f >= 1.0:          # totality: long exposures
                bracket = [(0.5, 1600), (2.0, 1600), (6.0, 1600)]
            elif f > 0:           # partial: the lit part and the umbra
                bracket = [(1 / 500, 200), (1 / 125, 200), (1 / 30, 200), (1 / 8, 400), (1 / 2, 800), (2.0, 1600)]
            else:                 # penumbral
                bracket = [(1 / 500, 200), (1 / 250, 200), (1 / 125, 200)]
            for k, (ex, iso) in enumerate(bracket):
                self.add(folder, "light", t + dt.timedelta(seconds=4 * k), ex, iso)
            t += dt.timedelta(seconds=every_s)
        last = e[end]
        for i in range(8):
            self.add(folder, "flat", last + dt.timedelta(minutes=30, seconds=i), 1 / 60, 100, subdir="flats")
        for ex, iso in ((2.0, 1600), (6.0, 1600)):
            for i in range(6):
                self.add(folder, "dark", last + dt.timedelta(minutes=40, seconds=i * 8), ex, iso, subdir="darks")
        for i in range(8):
            self.add(folder, "bias", last + dt.timedelta(minutes=45, seconds=i), 1 / 4000, 100, subdir="bias")

    # ------------------------------------------------------------------ fake readers
    def mosaic(self, path):
        f = self.files[Path(path).name]
        if f["kind"] == "light":
            img = self.light(f["t"], f["exp"], f["iso"], f["seed"])
        else:
            img = self.calib(f["kind"], f["seed"], f["exp"], f["iso"])
        return np.minimum(img, WHITE), {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA, "shape": (self.H, self.W)}

    def exif(self, path):
        return dict(self.files[Path(path).name]["exif"])

    def superpixel(self, path):
        img, _ = self.mosaic(path)
        q = (img[0::2, 0::2], img[0::2, 1::2], img[1::2, 0::2], img[1::2, 1::2])
        s = sum(q)
        sat = np.zeros_like(s, bool)
        for x in q:
            sat |= x >= BLACK + 0.98 * (WHITE - BLACK)
        s = (s - 4 * BLACK) / (4 * (WHITE - BLACK))
        return s.astype(np.float32), sat, {"width": self.W, "height": self.H, "black": BLACK, "clip": WHITE}

    def _grids(self) -> None:
        H, W = self.H, self.W
        self.yy, self.xx = np.mgrid[0:H, 0:W].astype(np.float32)
        ch = np.zeros((H, W), int)
        for dy in (0, 1):
            for dx in (0, 1):
                ch[dy::2, dx::2] = CFA[dy][dx]
        self.cidx = np.where(ch == 3, 1, ch)

    def __getstate__(self) -> dict:             # pickled for worker processes: no pixel grids
        return {k: v for k, v in self.__dict__.items() if k not in ("yy", "xx", "cidx")}

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)
        self._grids()

    def install(self) -> None:
        from eclipseproc import frames as F
        F.read_mosaic = self.mosaic
        F.read_exif = self.exif
        F.load_superpixel = self.superpixel
        _spawn.share()          # and in every worker process
