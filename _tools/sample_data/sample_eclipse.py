"""The sample library's total solar eclipse (eclipseproc): 12 August 2026 from Hallgrimskirkja,
Reykjavik, where all of it is seen, the Sun 18 deg up at the end, totality 64 s.

DNG raws from the sample DSLR (sample_dslr.py) on a small refractor on a tracking mount:

  * partial phases through solar film, a burst of two frames every 10 minutes, C1 to C4;
  * around each internal contact, unfiltered: the diamond ring, Baily's beads (the Moon's limb is
    bumpy) and the chromosphere and prominences;
  * totality: three brackets of five exposures, 1/1000 s to 1/4 s: the inner corona with
    prominences, the outer corona with streamers, the Moon lit faintly by earthshine;
  * flats, darks and bias.

The Sun and the Moon are where the ephemeris puts them (astrocore.sunmoon), as the camera on a
slightly misaligned mount saw them: turned by an angle that drifts, the Sun wandering a little in
the frame, seeing blur and haze that change from frame to frame. The camera's clock is 83 s fast,
as cameras' clocks are, and its GPS tags put it at the church (eclipseproc finds both).
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np

from sample_dslr import BLACK, CAMERA, H, PIXEL_UM, WHITE, W, dark_or_bias, mosaic

SITE = (64.1417, -21.9266, 75.0)               # Hallgrimskirkja, Reykjavik: lat, lon, height (m)
DAY = dt.date(2026, 8, 12)
R_SUN = 62.0                                   # the Sun's radius, sensor pixels
CLOCK_FAST_S = 83.0                            # the camera's clock, against UTC (Iceland keeps UTC)
FILM = np.array([1.0, 0.72, 0.30])             # R, G, B through the solar film (orange)
FOLDER = "Total Eclipse"                        # eclipseproc claims it by the word "eclipse"


class Eclipse:
    def __init__(self, seed: int = 21):
        from astrocore import sunmoon
        self.ephem = sunmoon
        lat, lon, h = SITE
        self.lc = sunmoon.local_circumstances(dt.datetime(DAY.year, DAY.month, DAY.day, tzinfo=dt.timezone.utc)
                                              - dt.timedelta(hours=12), lat, lon, h, hours=36)
        assert self.lc["type"] == "total", self.lc["type"]
        self.yy, self.xx = np.mgrid[0:H, 0:W].astype(np.float32)
        rng = np.random.default_rng(seed)
        k = np.arange(8, 40)                    # the Moon's limb: valleys and mountains
        amp = rng.uniform(0.3, 1.0, k.size) / np.sqrt(k / 8)
        self.limb = (amp * 0.0007 / math.sqrt(0.5 * float((amp ** 2).sum())), k, rng.uniform(0, 2 * np.pi, k.size))
        # the corona's shape, fixed on the sky: streamers (broad lobes near the equator, as near
        # solar maximum all round), fine rays, and prominences on the limb (angle, height, width)
        th = np.linspace(0, 2 * np.pi, 720, endpoint=False)
        lobes = 0.55 + 0.45 * np.cos(2 * (th - 0.3)) ** 2
        for a, wd, s in ((0.9, 0.25, 0.9), (2.6, 0.18, 0.7), (4.1, 0.3, 0.8), (5.5, 0.15, 0.6)):
            lobes += s * np.exp(-0.5 * (((th - a + np.pi) % (2 * np.pi) - np.pi) / wd) ** 2)
        rays = np.convolve(np.tile(rng.normal(0, 1, 720), 3), np.ones(9) / 9, "same")[720:1440]
        self.corona_th = (th, lobes * (1 + 0.12 * rays / rays.std()))
        self.proms = [(0.5, 0.035, 0.035), (2.1, 0.025, 0.02), (3.3, 0.05, 0.03), (4.6, 0.02, 0.04), (5.9, 0.03, 0.02)]
        self.files: list[dict] = []

    # ---------------------------------------------------------------- geometry
    def geometry(self, t: dt.datetime) -> dict:
        lat, lon, h = SITE
        c = self.ephem.circumstances(t, lat, lon, h)
        ts = (t - self.lc["C1"]).total_seconds()
        psi = math.radians(-18.0 + 0.5 * ts / 3600)            # camera angle, drifting (polar alignment)
        sx = W / 2 + 14 * math.sin(ts / 1500)                   # the Sun wandering in the frame
        sy = H / 2 + 7 * math.cos(ts / 1100)
        pa = math.radians(c["pa_deg"])
        sep = c["sep_deg"] / c["sd_sun_deg"] * R_SUN
        d = np.array([-math.sin(pa), math.cos(pa)]) * sep         # sky: east left, y up
        v = np.array([[math.cos(psi), -math.sin(psi)], [math.sin(psi), math.cos(psi)]]) @ d
        rm = R_SUN * c["sd_moon_umbral_deg"] / c["sd_sun_deg"]
        return {"sun": (sx, sy), "moon": (sx + v[0], sy - v[1]), "r_moon": rm, "psi": psi}

    def moon_edge(self, mx, my, rm, psi) -> np.ndarray:
        """Each pixel's distance outside the Moon's bumpy limb, pixels (negative inside)."""
        dx, dy = self.xx - mx, self.yy - my
        th = np.arctan2(dy, dx) + psi                            # the bumps turn with the camera
        amp, k, ph = self.limb
        prof = (amp[:, None, None] * np.sin(k[:, None, None] * th[None] + ph[:, None, None])).sum(0)
        return (np.hypot(dx, dy) - rm * (1 + prof)).astype(np.float32)

    # ---------------------------------------------------------------- light
    def radiance(self, t: dt.datetime, filtered: bool, rng) -> np.ndarray:
        """R, G, B light falling on the sensor, ADU per second, before blur and noise."""
        from scipy import ndimage
        g = self.geometry(t)
        sx, sy = g["sun"]
        mx, my = g["moon"]
        ds = np.hypot(self.xx - sx, self.yy - sy)
        mu = np.sqrt(np.clip(1 - (ds / R_SUN) ** 2, 0, 1))
        out_moon = self.moon_edge(mx, my, g["r_moon"], g["psi"])
        # the part of each pixel that is Sun and not Moon (soft edges: a sliver of Sun thinner than
        # a pixel still shows, as it does in a diamond ring)
        seen = np.clip(np.clip(R_SUN - ds + 0.5, 0, 1) + np.clip(out_moon + 0.5, 0, 1) - 1, 0, 1)
        disc = ((1 - 0.6 * (1 - mu)) * seen).astype(np.float32)
        for ox, oy, rs in ((0.35, -0.25, 3.0), (-0.45, 0.2, 2.0)):          # two sunspots
            disc[np.hypot(self.xx - sx - ox * R_SUN, self.yy - sy - oy * R_SUN) < rs] *= 0.3
        cover = np.clip(0.5 - out_moon, 0, 1)
        photo = 4.5e11 * disc                                    # the photosphere, unfiltered
        if filtered:                                             # solar film: 1/100 000
            glow = 0.02 * np.exp(-np.maximum(ds - R_SUN, 0) / (0.4 * R_SUN)) * photo.max()
            sig = (photo + glow) * 1e-5 + 2e3
            return np.stack([sig * f for f in FILM])
        # unfiltered: the corona and prominences around the Moon, sky, earthshine
        rr = np.maximum(ds / R_SUN, 1.0)
        ang = (np.arctan2(sy - self.yy, self.xx - sx) - g["psi"]) % (2 * np.pi)   # fixed on the sky
        th, shape = self.corona_th
        s = np.interp(ang, th, shape, period=2 * np.pi)
        # the inner corona falls off steeply, the outer slowly; streamers matter more further out
        k_corona = (6.0e6 * rr ** -8 * (0.7 + 0.3 * s) + 2.5e5 * rr ** -2.5 * s ** 1.5)
        corona = k_corona * np.clip(ds - R_SUN * 0.98 + 0.5, 0, 1)
        prom = np.zeros_like(corona)
        for a, hgt, wd in self.proms:
            dang = (ang - a + np.pi) % (2 * np.pi) - np.pi
            prom += np.exp(-0.5 * (dang / wd) ** 2) * np.exp(-np.maximum(rr - 1, 0) / hgt) * (rr > 0.99)
        chrom = np.exp(-np.abs(rr - 1.0) / 0.012) * (ds >= R_SUN * 0.99)      # the thin pink layer
        pink = 1.2e7 * prom + 5e6 * chrom
        sky = 2.5e3 * (1 + 0.15 * (self.yy / H))
        rgb = np.stack([corona + sky * 0.7 + pink, corona + sky * 0.85 + 0.25 * pink, corona * 0.95 + sky * 1.2 + 0.55 * pink])
        earth = 1200 * (1 - 0.35 * (ndimage.gaussian_filter(np.random.default_rng(3).normal(0, 1, (H, W)), 9) > 0.02))
        moonlit = np.stack([earth * 0.8, earth * 0.9, earth * 1.1]) + sky[None] * 0.3
        rgb = cover[None] * moonlit + (1 - cover[None]) * rgb
        if photo.max() > 0:                                       # a sliver of photosphere: diamond ring, beads
            glare = ndimage.gaussian_filter(photo, 3) * 0.01
            rgb = rgb + photo[None] + glare[None]
        return rgb.astype(np.float32)

    def light(self, t: dt.datetime, exposure: float, filtered: bool, seed: int) -> np.ndarray:
        from scipy import ndimage
        rng = np.random.default_rng(seed)
        rgb = self.radiance(t, filtered, rng) * exposure * rng.uniform(0.9, 1.1)           # haze
        blur = rng.uniform(0.5, 1.1)
        rgb = np.stack([ndimage.gaussian_filter(c, blur) for c in rgb])
        return mosaic(rgb, rng, exposure)

    def calib(self, kind: str, exposure: float, seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        if kind in ("bias", "dark"):
            return dark_or_bias(rng, exposure if kind == "dark" else 0.0)
        r2 = ((self.xx - W / 2) ** 2 + (self.yy - H / 2) ** 2) / (W / 2) ** 2
        lit = 7000.0 * (1 - 0.15 * r2) * (1 - 0.25 * (np.hypot(self.xx - W * 0.62, self.yy - H * 0.4) < 7))   # dust
        return mosaic(np.stack([lit, lit, lit]), rng, exposure)

    # ---------------------------------------------------------------- the session
    def plan(self) -> list[tuple]:
        """(UTC time, kind, exposure s, subfolder) for every frame, in shooting order."""
        lc, s = self.lc, dt.timedelta(seconds=1)
        shots = []
        t = lc["C1"] + 60 * s
        while t < lc["C2"] - 150 * s:                            # partial phases before totality: a
            shots += [(t, "partial", 1 / 500, ""), (t + 4 * s, "partial", 1 / 500, "")]   # burst of two
            t += 600 * s
        for off, exp in ((-20, 1 / 1000), (-6, 1 / 4000), (2, 1 / 2000)):   # diamond ring, beads, chromosphere
            shots.append((lc["C2"] + off * s, "contact", exp, ""))
        ladder = (1 / 1000, 1 / 250, 1 / 60, 1 / 15, 1 / 4)
        for b in range(3):                                       # totality: three brackets
            for j, exp in enumerate(ladder):
                shots.append((lc["C2"] + (8 + 15 * b + 1.6 * j) * s, "totality", exp, ""))
        for off, exp in ((-2, 1 / 2000), (6, 1 / 4000), (20, 1 / 1000)):
            shots.append((lc["C3"] + off * s, "contact", exp, ""))
        t = lc["C3"] + 150 * s
        while t < lc["C4"] - 30 * s:                             # and after
            shots += [(t, "partial", 1 / 500, ""), (t + 4 * s, "partial", 1 / 500, "")]
            t += 600 * s
        end = lc["C4"] + 15 * 60 * s
        shots += [(end + i * s, "flat", 1 / 60, "flats") for i in range(3)]
        shots += [(end + (60 + 2 * i) * s, "dark", 1 / 500, "darks") for i in range(3)]
        shots += [(end + (120 + i) * s, "bias", 1 / 4000, "bias") for i in range(3)]
        return shots

    def write(self, out: Path) -> dict:
        from dng import write_dng
        day = out / FOLDER / DAY.isoformat()
        for n, (t, kind, exp, sub) in enumerate(self.plan(), start=1):
            seed = 5000 + n
            if kind in ("partial", "contact", "totality"):
                img = self.light(t, exp, kind == "partial", seed)
            else:
                img = self.calib(kind, exp, seed)
            cam = (t + dt.timedelta(seconds=CLOCK_FAST_S)).replace(tzinfo=None)
            write_dng((day / sub if sub else day) / f"IMG_{n:04d}.DNG", img, make="AstroProc", model=CAMERA,
                      black=int(BLACK), white=int(WHITE), when=cam, exposure_s=exp, iso=100,
                      gps=SITE if kind in ("partial", "contact", "totality") else None)
            self.files.append({"n": n, "kind": kind, "t": t})
        return {"frames": len(self.files)}

    def focal_mm(self) -> float:
        """The refractor's focal length that makes the Sun R_SUN pixels across on this sensor."""
        lat, lon, h = SITE
        c = self.ephem.circumstances(self.lc["max"], lat, lon, h)
        return 206.265 * PIXEL_UM / (c["sd_sun_deg"] * 3600 / R_SUN)


def write(out: Path) -> dict:
    """Write the eclipse session into the library at `out`; returns what the gear file needs."""
    e = Eclipse()
    e.write(out)
    return {"focal_mm": e.focal_mm(), "pixels": [W, H], "pixel_um": PIXEL_UM, "camera": CAMERA}
