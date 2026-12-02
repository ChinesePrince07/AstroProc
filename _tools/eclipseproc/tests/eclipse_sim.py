"""A synthetic solar eclipse photo session, built from the ephemeris.

Used by annular_check.py (and usable for any site and date): filtered frames of
the Sun through a whole eclipse, as a DSLR on a tracking mount would take them,
written as empty files whose pixels and EXIF come from this module (the
`frames` readers are swapped for fakes).

What is in the frames:
  * the Sun's disc with limb darkening, an orange-ish filter colour, a sunspot;
  * the Moon where the ephemeris puts it, with a bumpy limb (rms 0.2% of its
    radius, ~0.4 px here: exaggerated so Baily's beads show at this image scale);
  * the camera turned on the sky (psi0) and drifting (imperfect polar
    alignment), its clock wrong by a known amount, the Sun wandering in the frame;
  * seeing (each frame blurred differently), haze glow, frame-to-frame haze;
  * bias, dark and flat frames.

Shooting plan: bursts of partial-phase frames every `burst_every_s`; during
annularity a frame every `centre_every_s`; around the internal contacts (C2,
C3) a frame every `contact_every_s` for +/-`contact_span_s` (the beads).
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
GAIN = np.array([1.0, 0.72, 0.30])            # through an orange-ish solar filter


class Sim:
    def __init__(self, day: dt.date, lat: float, lon: float, height_m: float = 0.0, *,
                 utc_offset_h: float = -6.0, clock_fast_s: float = 377.0, psi0_deg: float = -24.0,
                 drift_deg_h: float = 0.6, H: int = 1200, W: int = 1800, r_sun: float = 230.0,
                 limb_rms: float = 0.002, seeing=(0.8, 2.2), seed: int = 7, mirrored: bool = False):
        self.lat, self.lon, self.h = lat, lon, height_m
        self.H, self.W, self.r_sun = H, W, r_sun
        self.tz = dt.timezone(dt.timedelta(hours=utc_offset_h))
        self.clock_fast = clock_fast_s
        self.psi0, self.drift = psi0_deg, drift_deg_h
        self.mirrored = mirrored                 # a diagonal: east and west swapped
        self.focal_step = None                   # (UTC, factor): every size times factor from then on
        self.seeing = seeing
        start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=12)
        self.lc = ephem.local_circumstances(start, lat, lon, height_m, hours=36)
        assert self.lc["type"], "no eclipse at this site on this day"
        self.type = self.lc["type"]
        self._grids()
        rng = np.random.default_rng(seed)
        # lunar limb: a few random valleys and mountains (fraction of the radius)
        k = np.arange(8, 40)
        amp = rng.uniform(0.3, 1.0, k.size) / np.sqrt(k / 8)
        self.limb_amp = amp * limb_rms / math.sqrt(0.5 * float((amp ** 2).sum()))   # rms of the profile
        self.limb_ph = rng.uniform(0, 2 * np.pi, k.size)
        self.limb_k = k
        self.files: dict[str, dict] = {}

    # ------------------------------------------------------------------ geometry
    def r_sun_at(self, t: dt.datetime) -> float:
        """The Sun's radius in pixels at t: r_sun, times the focal step's factor once it happened
        (spacing that slipped, a refocus)."""
        fs = getattr(self, "focal_step", None)
        return self.r_sun * (fs[1] if fs and t >= fs[0] else 1.0)

    def geometry(self, t: dt.datetime) -> dict:
        """Sun centre, Moon centre and radii in image pixels; camera angle."""
        c = ephem.circumstances(t, self.lat, self.lon, self.h)
        ts = (t - self.lc["C1"]).total_seconds()
        psi = math.radians(self.psi0 + self.drift * ts / 3600)
        sx = self.W / 2 + 140 * math.sin(ts / 1100)
        sy = self.H / 2 + 60 * math.cos(ts / 800)
        pa = math.radians(c["pa_deg"])
        r_sun = self.r_sun_at(t)
        sep = c["sep_deg"] / c["sd_sun_deg"] * r_sun
        d = np.array([-math.sin(pa), math.cos(pa)]) * sep                  # sky, east left, y up
        if self.mirrored:
            d[0] = -d[0]
        v = np.array([[math.cos(psi), -math.sin(psi)], [math.sin(psi), math.cos(psi)]]) @ d
        rm = r_sun * c["sd_moon_umbral_deg"] / c["sd_sun_deg"]
        return {"sun": (sx, sy), "moon": (sx + v[0], sy - v[1]), "r_moon": rm, "r_sun": r_sun, "psi": psi, "circ": c}

    def moon_mask(self, mx, my, rm, psi):
        out = np.zeros((self.H, self.W), bool)
        pad = rm * (1 + 4 * float(self.limb_amp.sum())) + 2
        x0, x1 = max(0, int(mx - pad)), min(self.W, int(mx + pad) + 1)
        y0, y1 = max(0, int(my - pad)), min(self.H, int(my + pad) + 1)
        if x0 >= x1 or y0 >= y1:
            return out
        dx, dy = self.xx[y0:y1, x0:x1] - mx, self.yy[y0:y1, x0:x1] - my
        th = np.arctan2(dy, dx) + psi                    # bumps fixed on the Moon (turn with the camera)
        prof = np.zeros_like(th)
        for a, k, ph in zip(self.limb_amp, self.limb_k, self.limb_ph, strict=True):
            prof += a * np.sin(k * th + ph)
        out[y0:y1, x0:x1] = np.hypot(dx, dy) < rm * (1 + prof)
        return out

    # ------------------------------------------------------------------ pixels
    def light(self, t: dt.datetime, seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        g = self.geometry(t)
        sx, sy = g["sun"]
        rs = g["r_sun"]
        ds = np.hypot(self.xx - sx, self.yy - sy)
        mu = np.sqrt(np.clip(1 - (ds / rs) ** 2, 0, 1))
        disc = np.where(ds < rs, 1 - 0.6 * (1 - mu), 0.0).astype(np.float32)
        spot = (self.xx - (sx + 0.3 * rs)) ** 2 + (self.yy - (sy - 0.2 * rs)) ** 2 < 6 ** 2
        disc[spot] *= 0.35
        disc[self.moon_mask(*g["moon"], g["r_moon"], g["psi"])] = 0.0
        disc = ndimage.gaussian_filter(disc, rng.uniform(*self.seeing))
        glow = 0.03 * np.exp(-np.maximum(ds - rs, 0) / (0.3 * rs))
        haze = rng.uniform(0.85, 1.15)
        sig = (9000.0 * (disc + glow * disc.max()) * haze + 15.0) * GAIN[self.cidx]
        return (BLACK + sig + rng.normal(0, 1, sig.shape) * np.sqrt(0.42 * sig + 49)).astype(np.float32)

    def calib(self, kind: str, seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        H, W = self.H, self.W
        if kind == "bias":
            return (BLACK + rng.normal(0, 7, (H, W))).astype(np.float32)
        if kind == "dark":
            img = BLACK + 3 + rng.normal(0, 7.5, (H, W))
            hot = np.random.default_rng(99)
            img[hot.integers(0, H, 200), hot.integers(0, W, 200)] += 3000
            return img.astype(np.float32)
        r2 = ((self.xx - W / 2) ** 2 + (self.yy - H / 2) ** 2) / (W / 2) ** 2
        sig = 7000.0 * (1 - 0.12 * r2)
        return (BLACK + sig + rng.normal(0, 1, (H, W)) * np.sqrt(0.42 * sig + 49)).astype(np.float32)

    # ------------------------------------------------------------------ session
    def add(self, folder: Path, kind: str, t_utc: dt.datetime | None, exposure: float, iso: int = 100,
            subdir: str = "") -> str:
        n = len(self.files) + 1
        name = f"IMG_{n:04d}.CR2"
        d = folder / subdir if subdir else folder
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(b"")
        cam = (t_utc.astimezone(self.tz) + dt.timedelta(seconds=self.clock_fast)).replace(tzinfo=None)
        self.files[name] = {"kind": kind, "t": t_utc, "seed": 1000 + n,
                            "exif": {"timestamp": cam.isoformat(timespec="milliseconds"),
                                     "exposure_s": exposure, "iso": iso, "camera": "Canon EOS 4000D"}}
        return name

    def shoot(self, folder: Path, burst_every_s=600, burst_n=3, burst_dt_s=3.0, centre_every_s=10.0,
              contact_every_s=2.0, contact_span_s=16.0, exposure=1 / 500) -> None:
        lc = self.lc
        t = lc["C1"] + dt.timedelta(seconds=60)
        inner = (lc["C2"], lc["C3"]) if lc["C2"] else None
        while t < lc["C4"] - dt.timedelta(seconds=60):
            busy = inner and inner[0] - dt.timedelta(seconds=contact_span_s + 30) < t \
                < inner[1] + dt.timedelta(seconds=contact_span_s + 30)
            if not busy:
                for k in range(burst_n):
                    self.add(folder, "light", t + dt.timedelta(seconds=k * burst_dt_s), exposure)
            t += dt.timedelta(seconds=burst_every_s)
        if inner:
            for c in inner:                              # bead sequences around C2 and C3
                s = -contact_span_s
                while s <= contact_span_s:
                    self.add(folder, "light", c + dt.timedelta(seconds=s), exposure)
                    s += contact_every_s
            t = inner[0] + dt.timedelta(seconds=contact_span_s + centre_every_s)
            while t < inner[1] - dt.timedelta(seconds=contact_span_s):
                self.add(folder, "light", t, exposure)
                t += dt.timedelta(seconds=centre_every_s)
        last = lc["C4"] + dt.timedelta(minutes=20)
        for i in range(8):
            self.add(folder, "flat", last + dt.timedelta(seconds=i), 1 / 60, subdir="flats")
        for i in range(8):
            self.add(folder, "dark", last + dt.timedelta(seconds=60 + i * 2), exposure, subdir="darks")
        for i in range(8):
            self.add(folder, "bias", last + dt.timedelta(seconds=120 + i), 1 / 4000, subdir="bias")

    # ------------------------------------------------------------------ fake readers
    def mosaic(self, path):
        f = self.files[Path(path).name]
        img = self.light(f["t"], f["seed"]) if f["kind"] == "light" else self.calib(f["kind"], f["seed"])
        return np.minimum(img, WHITE), {"black": [BLACK] * 4, "white": WHITE, "cfa": CFA,
                                        "shape": (self.H, self.W)}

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
        """Swap the camera-file readers for this simulation's."""
        from eclipseproc import frames as F
        F.read_mosaic = self.mosaic
        F.read_exif = self.exif
        F.load_superpixel = self.superpixel
        _spawn.share()          # and in every worker process
