"""The sample library's comet (cometproc): C/2020 F3 (NEOWISE) from the Royal Observatory, Greenwich,
on 18 July 2020 at about 22:20 UTC, low in the north-west (16 deg up) in a twilit sky.

DNG raws from the sample DSLR (sample_dslr.py) with a 200 mm f/2.8 lens on a star-tracking mount:
twenty 30 s frames (one dimmed by passing cloud), then three 2 s frames whose core isn't
saturated, and darks, flats and bias.

The sky is the real one: the comet moves along its track from JPL Horizons and the stars are
Gaia DR3's, both stored in comet_neowise_sky.json, so the frames come out the same without the
internet. The camera is turned 25 deg on the sky, and the stars drift slowly across the sensor (an unguided
tracker, not quite polar aligned). The comet: a green
gas coma with a bright false nucleus, a broad, curved, yellowish dust tail and a thin blue ion tail
pointing away from the Sun (Horizons' anti-Sun position angle). Its brightness is drawn to look
like the photographs of that week, not Horizons' magnitude.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from sample_dslr import CAMERA, H, PIXEL_UM, W, dark_or_bias, mosaic

HERE = Path(__file__).resolve().parent
SKY = HERE / "comet_neowise_sky.json"
FOLDER = "C2020 F3 NEOWISE"
DAY = "2020-07-18"
FOCAL_MM, F_NUMBER, ISO = 200.0, 2.8, 800
SCALE = 206.265 * PIXEL_UM / FOCAL_MM            # arcsec per pixel
ROT = math.radians(25.0)                         # the camera turned on the sky (north 25 deg from up)
START = dt.datetime(2020, 7, 18, 22, 18, 0, tzinfo=dt.timezone.utc)
CAMERA_UTC_OFFSET = dt.timedelta(hours=1)        # the camera's clock keeps British Summer Time
DUST_PA = 15.0                                   # the dust tail's direction (deg, N through E)
FRAMING = (0.0, 45.0)                            # the comet framed below the middle: room for the tails


class Comet:
    def __init__(self):
        sky = json.loads(SKY.read_text(encoding="utf-8"))
        self.track = sky["horizons"]
        self.stars = np.array([[s[0], s[1], s[2], s[3] if s[3] is not None else 0.8] for s in sky["stars"]], float)
        self.t_track = np.array([dt.datetime.fromisoformat(r["time"]).timestamp() for r in self.track])
        mid = START + dt.timedelta(minutes=7)
        self.ra0, self.dec0 = self.where(mid)                    # the field's centre: the comet mid-way
        self.yy, self.xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r2 = ((self.xx - W / 2) ** 2 + (self.yy - H / 2) ** 2) / ((W / 2) ** 2 + (H / 2) ** 2)
        self.vig = (1 - 0.3 * r2) * (1 - 0.2 * np.exp(-((self.xx - W * 0.3) ** 2 + (self.yy - H * 0.7) ** 2) / 50))  # dust
        self.files: list[dict] = []

    def where(self, t: dt.datetime) -> tuple[float, float]:
        """The comet's RA and Dec (deg) at t, from the Horizons table."""
        ts = t.timestamp()
        return (float(np.interp(ts, self.t_track, [r["ra"] for r in self.track])),
                float(np.interp(ts, self.t_track, [r["dec"] for r in self.track])))

    def pa_anti_sun(self, t: dt.datetime) -> float:
        return float(np.interp(t.timestamp(), self.t_track, [r["psang"] for r in self.track]))

    # ---------------------------------------------------------------- sky -> sensor
    def to_pixels(self, ra, dec, drift):
        """Gnomonic projection about the field's centre, then the camera's turn and the mount's drift.
        North up, east left before the turn (as seen: no mirror)."""
        ra, dec = np.radians(ra), np.radians(dec)
        a0, d0 = math.radians(self.ra0), math.radians(self.dec0)
        cosc = math.sin(d0) * np.sin(dec) + math.cos(d0) * np.cos(dec) * np.cos(ra - a0)
        xi = np.cos(dec) * np.sin(ra - a0) / cosc
        eta = (math.cos(d0) * np.sin(dec) - math.sin(d0) * np.cos(dec) * np.cos(ra - a0)) / cosc
        dx, dy = -np.degrees(xi) * 3600 / SCALE, -np.degrees(eta) * 3600 / SCALE      # east left, north up
        c, s = math.cos(ROT), math.sin(ROT)
        return (W / 2 + FRAMING[0] + c * dx - s * dy + drift[0],
                H / 2 + FRAMING[1] + s * dx + c * dy + drift[1])

    def direction(self, pa_deg):
        """The image direction (unit vector) of a position angle on the sky."""
        p = math.radians(pa_deg)
        dx, dy = -math.sin(p), -math.cos(p)
        c, s = math.cos(ROT), math.sin(ROT)
        return np.array([c * dx - s * dy, s * dx + c * dy])

    # ---------------------------------------------------------------- light
    def comet(self, cx, cy, t) -> np.ndarray:
        """The comet's R, G, B light, ADU per second."""
        dxx, dyy = self.xx - cx, self.yy - cy
        rho = np.hypot(dxx, dyy)
        gas = 1500.0 / (rho + 3.0) * np.exp(-rho / 60.0)                      # a 1/rho coma, as comets have
        core = 1500.0 * np.exp(-rho ** 2 / (2 * 1.3 ** 2))                     # the false nucleus
        dust_coma = 120.0 / (rho + 2.0) * np.exp(-rho / 10.0)
        out = np.zeros((3, H, W), np.float32)
        for k, (g_, d_) in enumerate(((0.55, 1.0), (1.0, 0.95), (0.6, 0.75))):
            out[k] = g_ * gas + d_ * (core + dust_coma)
        # the dust tail: broad, curving towards the comet's trail, fading slowly
        u = self.direction(DUST_PA)
        v = np.array([-u[1], u[0]])
        a = dxx * u[0] + dyy * u[1]
        b = dxx * v[0] + dyy * v[1] - 0.0012 * np.clip(a, 0, None) ** 2
        ap = np.clip(a, 0, None)
        wd = 4 + 0.3 * ap
        dust = 30.0 * np.exp(-b ** 2 / (2 * wd ** 2)) * np.exp(-ap / 500) * (1 - np.exp(-ap / 12)) * (a > 0)
        out += dust[None] * np.array([1.0, 0.9, 0.7], np.float32)[:, None, None]
        # the ion tail: thin, straight, blue, with a few streamers, away from the Sun
        u = self.direction(self.pa_anti_sun(t))
        v = np.array([-u[1], u[0]])
        a = dxx * u[0] + dyy * u[1]
        b = dxx * v[0] + dyy * v[1]
        ap = np.clip(a, 0, None)
        ion = np.zeros_like(a)
        for off, wd, s in ((0.0, 1.8, 9.0), (5.0, 1.4, 4.0), (-6.0, 1.6, 3.0)):
            ion += s * np.exp(-(b - off * ap / 300) ** 2 / (2 * (wd + 0.02 * ap) ** 2))
        ion *= np.exp(-ap / 700) * (1 - np.exp(-ap / 20)) * (a > 0)
        out += ion[None] * np.array([0.45, 0.8, 1.4], np.float32)[:, None, None]
        return out

    def stars_light(self, drift, sigma, rng) -> np.ndarray:
        out = np.zeros((3, H, W), np.float32)
        x, y = self.to_pixels(self.stars[:, 0], self.stars[:, 1], drift)
        flux = 150.0 * 10 ** (-0.4 * (self.stars[:, 2] - 15.0))                  # ADU/s, the whole star
        col = np.clip(np.stack([1 + 0.35 * (self.stars[:, 3] - 0.8), np.ones(len(x)),
                                1 - 0.35 * (self.stars[:, 3] - 0.8)], axis=1), 0.4, 1.8)
        rr = 9
        for xs, ys, f, c in zip(x, y, flux, col, strict=True):
            if not (-rr <= xs < W + rr and -rr <= ys < H + rr):
                continue
            x0, x1, y0, y1 = max(int(xs) - rr, 0), min(int(xs) + rr + 1, W), max(int(ys) - rr, 0), min(int(ys) + rr + 1, H)
            g = np.exp(-((self.xx[y0:y1, x0:x1] - xs) ** 2 + (self.yy[y0:y1, x0:x1] - ys) ** 2) / (2 * sigma ** 2))
            g *= f / (2 * math.pi * sigma ** 2)
            for k in range(3):
                out[k, y0:y1, x0:x1] += g * c[k]
        return out

    def light(self, t: dt.datetime, exposure: float, drift, seed: int, transparency: float = 1.0) -> np.ndarray:
        rng = np.random.default_rng(seed)
        sigma = rng.uniform(1.15, 1.45)                                          # seeing and focus
        rgb = self.stars_light(drift, sigma, rng)
        for k in range(3):                                                      # the comet moves during the exposure
            cx, cy = self.to_pixels(*self.where(t + dt.timedelta(seconds=exposure * (k + 0.5) / 3)), drift)
            rgb += self.comet(float(cx), float(cy), t) / 3
        from scipy import ndimage
        rgb = np.stack([ndimage.gaussian_filter(c, 0.6) for c in rgb])          # the comet isn't sharper than the stars
        # the twilit sky, brighter towards the horizon (lower left here) and in the north-west
        grad = 1 + 0.35 * ((self.yy / H) * 0.8 + (1 - self.xx / W) * 0.4)
        sky = 28.0 * grad
        rgb = rgb * transparency + np.stack([sky * 1.05, sky, sky * 0.85]) * (1.0 + 0.4 * (1 - transparency))
        rgb *= self.vig[None]
        return mosaic(rgb * exposure, rng, exposure)

    def flat(self, seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        lit = 6500.0 * self.vig
        return mosaic(np.stack([lit * 0.9, lit, lit * 0.8]), rng, 0.01)

    # ---------------------------------------------------------------- the night
    def plan(self) -> list[tuple]:
        """(UTC time, kind, exposure s, subfolder, transparency) for every frame, in shooting order."""
        s = dt.timedelta(seconds=1)
        shots = [(START + 40 * i * s, "light", 30.0, "", 0.5 if i == 13 else 1.0) for i in range(20)]
        shots += [(START + (800 + 10 * i) * s, "light", 2.0, "", 1.0) for i in range(3)]
        end = START + 25 * 60 * s
        shots += [(end + 40 * i * s, "dark", 30.0, "Darks", 1.0) for i in range(3)]
        shots += [(end + (200 + 2 * i) * s, "bias", 1 / 4000, "Bias", 1.0) for i in range(3)]
        shots += [(end + (300 + 2 * i) * s, "flat", 1 / 100, "Flats", 1.0) for i in range(3)]
        return shots

    def write(self, out: Path) -> None:
        from dng import write_dng
        night = out / FOLDER / DAY
        for n, (t, kind, exp, sub, transp) in enumerate(self.plan(), start=1):
            seed = 7000 + n
            minutes = (t - START).total_seconds() / 60
            drift = (1.3 * minutes, 0.45 * minutes)          # an unguided tracker: the stars drift on the sensor
            if kind == "light":
                img = self.light(t, exp, drift, seed, transp)
            elif kind == "flat":
                img = self.flat(seed)
            else:
                img = dark_or_bias(np.random.default_rng(seed), exp if kind == "dark" else 0.0)
            cam = (t + CAMERA_UTC_OFFSET).replace(tzinfo=None)
            write_dng((night / sub if sub else night) / f"IMG_{n:04d}.DNG", img, make="AstroProc", model=CAMERA,
                      when=cam, exposure_s=exp, iso=ISO, focal_mm=FOCAL_MM, f_number=F_NUMBER)
            self.files.append({"n": n, "kind": kind, "t": t})


def write(out: Path) -> dict:
    """Write the comet night into the library at `out`; returns what the gear file needs."""
    Comet().write(out)
    return {"focal_mm": FOCAL_MM, "f_number": F_NUMBER}
