"""The Sun, the Moon and the planets for the framing preview, from real maps and images.

Sky surveys (DSS2, Pan-STARRS, Mellinger) are pictures of the fixed stars: a planet, the Moon or the
Sun isn't in them where it is tonight (Pan-STARRS removes moving objects; DSS2's plates are decades
old). So the framing preview shows the survey's stars behind the target and puts the body on top:

* the Moon and the planets: a global map (data/maps, see CREDITS.txt: LRO for the Moon, Cassini for
  Jupiter, Solar System Scope's NASA-based maps for the rest) projected onto the globe as seen at
  the framing time, from JPL Horizons: the size (`ang_diam`), the sub-observer point (`obs_sub_lon`,
  `obs_sub_lat`: the face turned to us, the Moon's libration, Saturn's ring opening), the north
  pole's position angle (`np_ang`), and the lighting from the Sun's direction (`psang`, the phase
  angle `phase`, else from `illum`), with the gas giants' flattening. Saturn's rings come from a ring
  map, with the globe's shadow on them and the near side in front of the globe;
* the Sun: that day's SDO/HMI continuum image (Helioviewer, no key; cached), turned by the Sun's pole
  angle; offline, a limb-darkened disc.

Jupiter's map is from December 2000: its belts are typical but its spots aren't where they are
tonight. `look()` gathers what to show (None for other targets); `draw()` composites it onto a picture
at a centre, a scale (pixels per radian of tangent plane) and a rotation (degrees the picture is
turned clockwise from north up, east left: the camera angle in the camera views).
"""
from __future__ import annotations

import datetime as dt
import functools
import math
from dataclasses import dataclass
from pathlib import Path
from astrocore.values import finite_float as _finite_float

from . import sky
from . import targets as T

D2R = math.pi / 180.0
MAPS = Path(__file__).resolve().parent / "data" / "maps"
MAP_FILES = {"Moon": "moon.jpg", "Mercury": "mercury.jpg", "Venus": "venus.jpg", "Mars": "mars.jpg",
             "Jupiter": "jupiter.jpg", "Saturn": "saturn.jpg", "Uranus": "uranus.jpg", "Neptune": "neptune.jpg"}
FLATTENING = {"Jupiter": 0.0649, "Saturn": 0.0980, "Uranus": 0.0229, "Neptune": 0.0171, "Mars": 0.0059}
DEFAULT_DIAM = {T.SUN: 1919.0, T.MOON: 1865.0}         # arcseconds, at mean distance
RING_IN, RING_OUT = 1.24, 2.27                          # Saturn's ring map: C ring's inside to A ring's outside
# Minnaert exponent of each surface (1: Lambert; 0.5: no limb darkening at full phase, like the Moon)
MINNAERT = {"Moon": 0.5, "Mercury": 0.55, "Mars": 0.75, "Venus": 0.8}
GAS_K = 0.85
HELIOVIEWER = "https://api.helioviewer.org/v2/takeScreenshot/"
SUN_SCALE = 2.0                                         # arcsec per pixel of the fetched Sun (1024 px: 2048")


@dataclass
class Look:
    name: str
    kind: str
    diam_arcsec: float                  # equatorial diameter
    illum: float                        # lit fraction, 0..1
    sun_pa: float | None                # position angle of the Sun from the body (deg); None: full or the Sun
    phase_deg: float                    # Sun-body-observer angle
    pole_pa: float | None               # position angle of the north pole (deg)
    tilt: float | None                  # sub-observer latitude (deg): Saturn's ring opening
    sub_lon_east: float | None          # sub-observer east longitude (deg): the face turned to us
    image: str | None = None            # the Sun: the day's picture
    note: str = ""

    @property
    def outer(self) -> float:
        """The drawing's reach in globe radii (Saturn's rings)."""
        return RING_OUT if self.name == "Saturn" else 1.0


CREDITS = {"Moon": "Moon: LRO/LROC map (NASA/GSFC/Arizona State University)",
           "Jupiter": "Jupiter: Cassini map (NASA/JPL/Space Science Institute)"}


def credit(lk: Look) -> str:
    """Who to credit for what is shown of the body."""
    if lk.kind == T.SUN:
        return "Sun: SDO/HMI (NASA/SDO, HMI science team) via Helioviewer" if lk.image else "Sun: plain disc"
    return CREDITS.get(lk.name, f"{lk.name}: map by Solar System Scope (CC BY 4.0), from NASA data")


def _num(v) -> float | None:
    """A finite number, else None (astrocore.values.finite_float)."""
    return _finite_float(v, None)


def look(tgt: T.Target, night: dict | None) -> Look | None:
    """What to show for a Sun, Moon or planet target at the framing time (night: Horizons' values there)."""
    if tgt.kind not in T.DISCS:
        return None
    night = night or {}
    diam = _num(night.get("ang_diam")) or DEFAULT_DIAM.get(tgt.kind)
    if not diam:
        return None
    illum = _num(night.get("illum"))
    if illum is None and tgt.kind == T.MOON and night.get("best") is not None:
        illum = sky.moon_illumination(night["best"]) * 100
    illum = 1.0 if (illum is None or tgt.kind == T.SUN) else min(max(illum / 100.0, 0.0), 1.0)
    phase = _num(night.get("phase"))
    if phase is None:
        phase = math.degrees(math.acos(max(-1.0, min(1.0, 2 * illum - 1))))
    ps = _num(night.get("psang"))
    sun_pa = None
    if tgt.kind != T.SUN and phase > 0.3:
        if ps is not None:
            sun_pa = (ps + 180.0) % 360
        elif night.get("best") is not None and _num(night.get("ra")) is not None:
            t = night["best"]
            sra, sdec = sky.precess(*sky.sun_radec(t), t, to_j2000=True)
            sun_pa = sky.position_angle(night["ra"], night["dec"], sra, sdec)
    lon = _num(night.get("obs_sub_lon"))
    if lon is not None and tgt.kind == T.PLANET:
        lon = -lon                          # Horizons: west longitude for the planets, east for the Moon
    if tgt.kind == T.SUN:
        note = ("the day's SDO/HMI picture (Helioviewer)" if night.get("sun_image") else
                "a plain disc (no SDO picture: offline or not reachable)")
        note += ", turned by the Sun's pole angle. Solar filter on the front of the optics"
    else:
        note = "a map projected as seen at that time (size, phase, face and pole from JPL Horizons)"
        if tgt.name == "Jupiter":
            note += "; Jupiter's map is from Cassini in 2000, so its spots aren't where they are now"
        note += "; the survey shows only the stars behind it"
    return Look(tgt.name, tgt.kind, diam, illum, sun_pa, phase, _num(night.get("np_ang")),
                _num(night.get("obs_sub_lat")), lon, night.get("sun_image"), note)


# --------------------------------------------------------------------------- maps

@functools.lru_cache(maxsize=32)
def _map(name: str, width: int):
    """A body's map as linear-light float RGB (h, w, 3), no wider than `width`."""
    import numpy as np
    from PIL import Image
    im = Image.open(MAPS / MAP_FILES[name]).convert("RGB")
    if width < im.size[0]:
        im = im.resize((width, width // 2), Image.LANCZOS)
    return (np.asarray(im, dtype=np.float32) / 255.0) ** 2.2


@functools.lru_cache(maxsize=4)
def _ring_map():
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(MAPS / "saturn_ring.png").convert("RGBA"), dtype=np.float32) / 255.0
    row = a.mean(axis=0)
    # the map's colour is dim; the rings are about as bright as the globe where they are dense (the B
    # ring brightest), so the brightness follows the opacity, in the rings' cream colour
    tint = np.array([0.86, 0.78, 0.64], np.float32)
    col = tint[None, :] * (0.30 + 0.85 * row[:, 3:4])
    return col, row[:, 3]


@functools.lru_cache(maxsize=4)
def _sun_image(path: str):
    """The Sun's picture (linear light), its disc's centre (x, y) and radius in pixels, measured from the
    picture (the disc's area above a fifth of its middle's brightness)."""
    import numpy as np
    from PIL import Image
    img = (np.asarray(Image.open(path).convert("RGB"), dtype=np.float32) / 255.0) ** 2.2
    g = img.mean(axis=2)
    h, w = g.shape
    mid = float(np.median(g[h // 2 - h // 8:h // 2 + h // 8, w // 2 - w // 8:w // 2 + w // 8]))
    disc = g > 0.2 * mid
    ys, xs = np.nonzero(disc)
    if len(xs) < 100:
        return img, (w / 2, h / 2), None
    return img, (float(xs.mean()) + 0.5, float(ys.mean()) + 0.5), math.sqrt(len(xs) / math.pi)


def _sample(m, u, v):
    """Bilinear samples of map m (h, w, c) at u (wrapping around) and v in [0, 1]."""
    import numpy as np
    h, w = m.shape[:2]
    x = (u % 1.0) * w - 0.5
    y = np.clip(v * h - 0.5, 0, h - 1)
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    x0 %= w
    x1 = (x0 + 1) % w
    y1 = np.minimum(y0 + 1, h - 1)
    return (m[y0, x0] * (1 - fx) + m[y0, x1] * fx) * (1 - fy) + (m[y1, x0] * (1 - fx) + m[y1, x1] * fx) * fy


def _sample_line(row, u):
    import numpy as np
    n = row.shape[0]
    x = np.clip(u * n - 0.5, 0, n - 1)
    x0 = np.floor(x).astype(int)
    x1 = np.minimum(x0 + 1, n - 1)
    f = x - x0
    if row.ndim == 2:
        f = f[..., None]
    return row[x0] * (1 - f) + row[x1] * f


# --------------------------------------------------------------------------- rendering

def render(lk: Look, r_px: float, rot_deg: float = 0.0):
    """The body as an RGBA picture (PIL), its globe r_px in radius, centred in a square of side
    2 * ceil(r_px * reach + 2); north up and east left, turned clockwise by rot_deg."""
    import numpy as np
    from PIL import Image
    half = int(math.ceil(r_px * lk.outer + 2))
    ss = 3 if r_px < 40 else (2 if r_px < 300 else 1)          # supersampling for smooth edges
    n = 2 * half * ss
    c = (np.arange(n, dtype=np.float32) + 0.5) / ss - half      # pixel centres, screen pixels from the centre
    X, Y = np.meshgrid(c / r_px, c / r_px)                     # in globe radii; X right, Y down
    cr, sr = math.cos(rot_deg * D2R), math.sin(rot_deg * D2R)
    xw = X * cr + Y * sr                                       # towards sky west (right at angle 0)
    yn = X * sr - Y * cr                                       # towards sky north (up at angle 0)
    # (west, north, towards us) is a right-handed frame
    pa = (lk.pole_pa if lk.pole_pa is not None else 0.0) * D2R
    b = (lk.tilt if lk.tilt is not None else 0.0) * D2R
    p = np.array([-math.cos(b) * math.sin(pa), math.cos(b) * math.cos(pa), math.sin(b)])
    if lk.sun_pa is not None:
        i, sp = lk.phase_deg * D2R, lk.sun_pa * D2R
        s = np.array([-math.sin(i) * math.sin(sp), math.sin(i) * math.cos(sp), math.cos(i)])
    else:
        s = np.array([0.0, 0.0, 1.0])
    # flattening: stretch along the pole's direction on the sky so the globe becomes a sphere
    f = FLATTENING.get(lk.name, 0.0)
    q = math.sqrt(max(0.0, 1 - (2 * f - f * f) * math.cos(b) ** 2))
    pp = np.array([p[0], p[1]])
    pp = pp / (np.linalg.norm(pp) or 1.0)
    along = xw * pp[0] + yn * pp[1]
    gx = xw + along * (1 / q - 1) * pp[0]
    gy = yn + along * (1 / q - 1) * pp[1]
    rr = gx * gx + gy * gy
    on = rr < 1.0
    gz = np.sqrt(np.clip(1.0 - rr, 0.0, 1.0))
    rgb = np.zeros((n, n, 3), np.float32)
    if lk.kind == T.SUN:
        rgb = _sun(lk, gx, gy, gz, on, rgb)
        alpha = on.astype(np.float32)
    else:
        mu0 = gx * s[0] + gy * s[1] + gz * s[2]
        lat = np.arcsin(np.clip(gx * p[0] + gy * p[1] + gz * p[2], -1, 1))
        m0 = np.array([0.0, 0.0, 1.0]) - p[2] * p
        m0 = m0 / (np.linalg.norm(m0) or 1.0)
        e0 = np.cross(p, m0)                                    # east on the globe
        dlon = np.arctan2(gx * e0[0] + gy * e0[1] + gz * e0[2], gx * m0[0] + gy * m0[1] + gz * m0[2])
        lon = (lk.sub_lon_east or 0.0) * D2R + dlon
        width = int(2 ** max(8, min(11, math.ceil(math.log2(max(4 * r_px * ss, 1.0))))))
        tex = _sample(_map(lk.name, width), lon / (2 * math.pi) + 0.5, 0.5 - lat / math.pi)
        k = MINNAERT.get(lk.name, GAS_K)
        lit = np.clip(mu0, 0, 1)
        shade = np.where(lit > 0, lit ** k * np.maximum(gz, 1e-3) ** (k - 1), 0.0)
        shade = np.clip(shade, 0, 1.4) * np.clip(mu0 * 12 + 0.5, 0, 1)        # a soft terminator
        rgb = np.where(on[..., None], tex * shade[..., None], rgb)
        if lk.kind == T.MOON:                                   # the dark side hides the stars, in earthshine
            rgb = rgb + np.where(on, 0.0015, 0.0)[..., None] * tex / max(float(tex.mean()), 1e-3)
            alpha = on.astype(np.float32)
        else:                                                   # a planet's night side doesn't show
            alpha = np.where(on, np.clip(mu0 * 12 + 0.5, 0, 1), 0.0).astype(np.float32)
        if lk.name == "Saturn" and abs(p[2]) > 1e-3:
            rgb, alpha = _rings(xw, yn, gz, on, p, s, rgb, alpha)
    out = np.dstack([np.clip(rgb, 0, 1) ** (1 / 2.2), alpha])
    im = Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")
    if ss > 1:
        im = im.resize((2 * half, 2 * half), Image.BOX)
    return im


def _sun(lk, gx, gy, gz, on, rgb):
    import numpy as np
    if lk.image and Path(lk.image).is_file():
        img, (cx, cy), r_img = _sun_image(lk.image)
        h, w = img.shape[:2]
        r_img = (r_img or lk.diam_arcsec / 2 / SUN_SCALE) - 0.5    # just inside the measured limb
        P = (lk.pole_pa or 0.0) * D2R
        ns = (-math.sin(P), math.cos(P))                        # the Sun's north and west on the sky
        ws = (math.cos(P), math.sin(P))
        u = (cx + r_img * (gx * ws[0] + gy * ws[1])) / w
        v = (cy - r_img * (gx * ns[0] + gy * ns[1])) / h
        tex = _sample(img, u, v) * np.array([1.0, 0.95, 0.86], np.float32)   # a white-light filter's tint
        return np.where(on[..., None], tex, rgb)
    ld = 1 - 0.6 * (1 - gz) - 0.2 * (1 - gz) ** 2               # limb darkening
    return np.where(on[..., None], ld[..., None] * np.array([1.0, 0.92, 0.78], np.float32), rgb)


def _rings(xw, yn, gz, on, p, s, rgb, alpha):
    """Saturn's rings where the line of sight meets the ring plane: in front of the globe or beside it,
    lit or seen from their unlit side, with the globe's shadow on them."""
    import numpy as np
    col, a = _ring_map()
    t = -(xw * p[0] + yn * p[1]) / p[2]                         # towards us along the line of sight
    rad = np.sqrt(xw * xw + yn * yn + t * t)
    u = (rad - RING_IN) / (RING_OUT - RING_IN)
    hit = (u >= 0) & (u <= 1) & (~on | (t > gz))
    uu = np.clip(u, 0, 1)
    ra = np.where(hit, _sample_line(a, uu), 0.0)
    rc = _sample_line(col, uu)
    bright = 1.0 if np.sign(s @ p) == np.sign(p[2]) else 0.25   # the face the Sun lights, or the other
    rs = xw * s[0] + yn * s[1] + t * s[2]                       # the globe's shadow: towards the Sun is the globe
    shadow = (rs < 0) & (xw * xw + yn * yn + t * t - rs * rs < 1.0)
    br = np.where(shadow, 0.08, bright)[..., None]
    rgb = rgb * (1 - ra[..., None]) + rc * br * ra[..., None]
    return rgb, alpha + ra * (1 - alpha)


def draw(img, cx: float, cy: float, px_per_rad: float, lk: Look, rot_deg: float = 0.0, min_r_px: float = 1.6):
    """Composite the body onto img (PIL) centred at (cx, cy); returns the image (RGB) and the globe's
    radius in pixels (before the minimum)."""
    r_true = px_per_rad * math.tan(lk.diam_arcsec / 2 / 3600 * D2R)
    pic = render(lk, max(r_true, min_r_px), rot_deg)
    half = pic.size[0] // 2
    base = img.convert("RGB")
    base.paste(pic.convert("RGB"), (int(round(cx)) - half, int(round(cy)) - half), pic.getchannel("A"))
    return base, r_true


def finder(img, cx: float, cy: float, r_px: float, lk: Look):
    """A thin ring around a body too small to spot at the picture's scale. Returns the image."""
    from PIL import ImageDraw
    if r_px * lk.outer >= 5:
        return img
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], outline=(255, 220, 120, 220), width=1)
    return img


def inset(img, lk: Look, rot_deg: float, r_px: float, corner: str = "br", box: int = 170, label: str = ""):
    """When the body is small in the picture, a magnified view of it in a corner (same orientation),
    labelled with the magnification. Returns the image."""
    from PIL import ImageDraw
    r_want = box * 0.4 / lk.outer
    if r_px >= r_want * 0.6:
        return img
    mag = r_want / max(r_px, 1e-6)
    W, H = img.size
    x0 = W - box - 12 if corner[1] == "r" else 12
    y0 = H - box - 40 if corner[0] == "b" else 40
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([x0, y0, x0 + box, y0 + box], fill=(0, 0, 0, 230), outline=(255, 220, 120, 255), width=1)
    k = r_want / math.tan(lk.diam_arcsec / 2 / 3600 * D2R)
    img, _ = draw(img, x0 + box / 2, y0 + box / 2, k, lk, rot_deg)
    from .framing import _font
    d = ImageDraw.Draw(img, "RGBA")
    size = f"{lk.diam_arcsec / 60:.1f}'" if lk.diam_arcsec >= 120 else f"{lk.diam_arcsec:.1f}\""
    d.text((x0 + 6, y0 + 4), label or f"{lk.name} {size}, x{mag:.0f}", fill=(255, 220, 120), font=_font(12))
    if lk.kind != T.SUN and lk.sun_pa is not None:
        d.text((x0 + 6, y0 + box - 17), f"{lk.illum * 100:.0f}% lit", fill=(220, 220, 220), font=_font(12))
    return img


# --------------------------------------------------------------------------- the Sun's picture of the day

def sun_picture(when: dt.datetime, cache_dir: Path, *, offline: bool = False, fetch=None,
                timeout_s: float = 60.0) -> tuple[str | None, str]:
    """The SDO/HMI continuum picture nearest `when` (the newest, for a time ahead), 1024 px at
    SUN_SCALE "/px, solar north up, from Helioviewer; cached per day. Returns (path or None, note)."""
    import urllib.parse
    now = dt.datetime.now(dt.timezone.utc)
    t = min(when.astimezone(dt.timezone.utc), now)
    path = Path(cache_dir) / f"hmi_{t:%Y%m%d}.png"
    if path.is_file():
        return str(path), f"Sun: SDO/HMI picture of {t:%Y-%m-%d} (cached)"
    if offline:
        return None, "Sun: offline, no SDO picture of that day in the cache (a plain disc)"
    q = {"date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "imageScale": f"{SUN_SCALE}",
         "layers": "[SDO,HMI,continuum,1,100]", "x0": "0", "y0": "0", "width": "1024", "height": "1024",
         "display": "true", "watermark": "false"}
    url = HELIOVIEWER + "?" + urllib.parse.urlencode(q)
    try:
        if fetch is None:
            from astrocore.skyimage import _download as fetch
        data = fetch(url, timeout_s)
    except Exception as e:  # noqa: BLE001 - offline, blocked, server error
        return None, f"Sun: no SDO picture ({type(e).__name__}: {getattr(e, 'reason', None) or e}): a plain disc"
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None, "Sun: Helioviewer answered with a page, not a picture: a plain disc"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return str(path), f"Sun: SDO/HMI picture of {t:%Y-%m-%d} from Helioviewer"
