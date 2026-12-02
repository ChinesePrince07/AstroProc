"""Make faithful.BALANCE and BALANCE_YEARS from Hubble's OPAL maps: a planet's balance of detail across scales.

OPAL (Outer Planet Atmospheres Legacy, PI A. Simon) maps Jupiter, Saturn, Uranus and Neptune with
Hubble every year: global maps (all longitudes) in several filters, with the limb darkening taken out
(a Minnaert law, its k per filter given in each year's README). This tool turns them into discs as a
colour camera would see them, and measures the balance the faithful finish restores towards:

1. each year's maps in a red, a green and a blue filter (Jupiter and Saturn F631N/F502N/F467M,
   Uranus and Neptune F657N/F547M/F467M: continuum, away from methane bands) are read and, for a
   quicker run, binned to about 0.3 degrees per pixel;
2. the planet is drawn as seen from Earth on the map's date (the sub-Earth latitude from
   ephem.sub_earth_latitude, its flattening from ephem.POLAR_RATIO) at central meridians every 30
   degrees, DISC_PX across, with the limb darkening put back (mu^(2k-1) per filter: Minnaert at
   opposition); unmapped latitudes take the nearest mapped latitude's mean; Saturn's hemisphere
   behind its rings (unmapped, or crossed by their shadow) is its other hemisphere mirrored;
3. each view's spectrum is measured as a stack's is (faithful.disc_spectrum), its amplitude per u
   (cycles per disc diameter) set to 1 at faithful.ANCHOR_U, smoothed over +-20 % in u;
4. the views are averaged (geometric mean) over longitudes and years; the spread between years is
   printed, for BALANCE's comment.

    python tools/opal_balance.py <maps folder> [planet ...]

Mars is not in OPAL; its curve comes from its albedo map instead (mars_curves), downloaded into the
same folder.

The maps folder holds `<planet>_<year><rotation>.npz` (arrays R, G, B as I/F with the limb darkening
removed, k (Minnaert, per channel), iof (the FITS-to-I/F factors), date), made from the OPAL FITS files
and READMEs by `opal_maps.py` (kept with the downloads, as
`_reference\\opal\\convert.py`). OPAL data: http://dx.doi.org/10.17909/T9G593 (NASA/ESA Hubble, OPAL program GO13937, archived
at STScI); see the acknowledgement in planetproc's README.
"""
from __future__ import annotations

import datetime as dt
import glob
import math
import os
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import ephem, faithful, post  # noqa: E402

DISC_PX = 200
SUPER = 2
MERIDIANS = range(0, 360, 30)
POINTS = faithful.BALANCE_POINTS


def _fill(m):
    """Unmapped pixels: their latitude's mean, or the nearest mapped latitude's."""
    m = m.copy()
    zonal = np.nanmean(np.where(np.isfinite(m), m, np.nan), axis=1)
    ok = np.isfinite(zonal)
    if not ok.any():
        return None
    rows = np.arange(len(zonal))
    zonal = np.interp(rows, rows[ok], zonal[ok])
    bad = ~np.isfinite(m)
    m[bad] = np.broadcast_to(zonal[:, None], m.shape)[bad]
    return m


def render(maps, ks, planet, b_deg, cm_deg, d_px=DISC_PX):
    """The planet as seen from latitude b_deg with central meridian cm_deg: a BGR float image with
    the disc d_px across (its equatorial diameter), limb darkening put back per channel."""
    q = ephem.POLAR_RATIO.get(planet, 1.0)
    n = int(d_px * 1.5) * SUPER
    r = d_px / 2 * SUPER
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    x = (x - n / 2 + 0.5) / r
    y = -(y - n / 2 + 0.5) / r
    b = math.radians(b_deg)
    qb = math.sqrt(math.sin(b) ** 2 + (q * math.cos(b)) ** 2)        # projected polar ratio
    yy = y / qb
    inside = x * x + yy * yy < 1.0
    z = np.sqrt(np.clip(1.0 - x * x - yy * yy, 0.0, 1.0))
    # on the unit sphere (the oblateness only squashes the outline): rotate by the sub-Earth latitude
    lat_c = np.arcsin(np.clip(yy * math.cos(b) + z * math.sin(b), -1, 1))
    lon = np.degrees(np.arctan2(x, z * math.cos(b) - yy * math.sin(b))) + cm_deg
    lat_g = np.degrees(np.arctan(np.tan(lat_c) / (q * q)))           # planetographic, as the maps
    mu = z
    out = []
    for m, k in zip(maps, ks, strict=True):
        ny, nx = m.shape
        row = np.clip((90.0 - lat_g) / 180.0 * ny, 0, ny - 1)
        col = np.mod(lon, 360.0) / 360.0 * nx
        v = cv2.remap(m.astype(np.float32), col.astype(np.float32), row.astype(np.float32),
                      cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        e = 2.0 * (k if np.isfinite(k) else 1.0) - 1.0
        out.append(np.where(inside, v * mu ** max(e, 0.0), 0.0))
    img = np.dstack([out[2], out[1], out[0]])                          # B, G, R
    img = img.reshape(n // SUPER, SUPER, n // SUPER, SUPER, 3).mean(axis=(1, 3))
    return img.astype(np.float32)


def balance_of(img, d_px=DISC_PX):
    lum = post.to_lum(img)
    lum = cv2.copyMakeBorder(lum, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=0.0)
    reg = post.planet_region(lum)
    sd = post.signed_distance(reg)
    p = faithful.disc_spectrum(lum, sd, d_px, faithful.BALANCE_U_EDGES / d_px)
    a = np.sqrt(np.maximum(p, 1e-30))
    u = faithful.BALANCE_U
    a = a / np.median(a[(u > faithful.ANCHOR_U[0]) & (u < faithful.ANCHOR_U[1])])
    return np.array([np.exp(np.log(a[(u >= pt / 1.2) & (u <= pt * 1.2)]).mean()) for pt in POINTS])


def extent_ratio(img, d_px=DISC_PX, blur=0.03):
    """The disc's extent as post.geometry measures it (at half its brightest), blurred by `blur` of its
    diameter, over its true diameter: faithful.EXTENT_RATIO."""
    lum = cv2.copyMakeBorder(post.to_lum(img), 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=0.0)
    if blur:
        lum = cv2.GaussianBlur(lum, (0, 0), blur * d_px)
    xs = np.nonzero(post.planet_region(lum))[1]
    return (float(np.ptp(xs)) + 1) / d_px if len(xs) else float("nan")


def mirror_hidden(m, b_deg):
    """Saturn: the hemisphere the rings hide (and shadow) is replaced by the visible one mirrored."""
    ny = m.shape[0]
    h = ny // 2
    m = m.copy()
    if b_deg >= 0:
        m[ny - h:] = m[:h][::-1]
    else:
        m[:h] = m[ny - h:][::-1]
    return m


MARS_LATITUDES = (-25, -12, 0, 12, 25)      # Mars's sub-Earth latitude at oppositions spans about this
MARS_MINNAERT_K = 0.6                         # Mars in visible light (weak limb darkening)
MARS_MAP = "https://planetarymaps.usgs.gov/mosaic/Mars_MGS_TES_Albedo_mosaic_global_7410m.tif"


def mars_curves(folder):
    """Mars from its albedo map (MGS TES bolometric albedo, 1999-2004; USGS Astrogeology), which is
    fixed: drawn at 12 central meridians from each of MARS_LATITUDES, full phase (the finish
    measures a gibbous Mars through its disc window the same way)."""
    path = os.path.join(folder, os.path.basename(MARS_MAP))
    if not os.path.exists(path):
        import urllib.request
        urllib.request.urlretrieve(MARS_MAP, path)
    m = cv2.imread(path, cv2.IMREAD_UNCHANGED).astype(np.float32)
    m = cv2.resize(m, (m.shape[1] // 2, m.shape[0] // 2), interpolation=cv2.INTER_AREA)
    out, views = {}, {}
    for b in MARS_LATITUDES:
        curves = []
        for cm in MERIDIANS:
            img = render([m, m, m], [MARS_MINNAERT_K] * 3, "Mars", b, cm)
            curves.append(balance_of(img))
            views.setdefault(f"mars_b{b:+d}", img)
        out[f"mars_b{b:+d}"] = np.exp(np.log(np.array(curves)).mean(axis=0))
    return out, views


def planet_curves(folder, planet):
    """{year: geometric mean curve over the meridians}, and one example view per year."""
    if planet == "Mars":
        return mars_curves(folder)
    out, views = {}, {}
    for f in sorted(glob.glob(os.path.join(folder, f"{planet.lower()}_*.npz"))):
        d = np.load(f)
        maps = [_fill(d[c] * s) for c, s in zip("RGB", d["iof"], strict=True)]
        if any(m is None for m in maps):
            continue
        date = str(d["date"])[:19] or f"{Path(f).stem.split('_')[1][:4]}-07-01T00:00:00"
        t = dt.datetime.fromisoformat(date).replace(tzinfo=dt.timezone.utc)
        b = ephem.sub_earth_latitude(planet, t)
        if planet == "Saturn":
            maps = [mirror_hidden(m, b) for m in maps]
        curves = []
        for cm in MERIDIANS:
            img = render(maps, d["k"], planet, b, cm)
            curves.append(balance_of(img))
            views.setdefault(Path(f).stem, img)
        out[Path(f).stem] = np.exp(np.log(np.array(curves)).mean(axis=0))
    return out, views


def main(folder, planets):
    for planet in planets:
        curves, _views = planet_curves(folder, planet)
        if not curves:
            print(planet, "no maps")
            continue
        c = np.array(list(curves.values()))
        mean = np.exp(np.log(c).mean(axis=0))
        print(f"BALANCE['{planet}'] =", "(" + ", ".join(f"{a:.4f}" for a in mean) + ")")
        if planet != "Mars":
            for name, curve in curves.items():
                print(f"BALANCE_YEARS['{planet}'][{name.split('_')[1][:4]}] =",
                      "(" + ", ".join(f"{a:.4f}" for a in curve) + ")")
        print(f"EXTENT_RATIO['{planet}'] = {np.mean([extent_ratio(v) for v in _views.values()]):.3f}")
        spread = c.max(axis=0) / c.min(axis=0)
        print(f"      # {len(curves)} years (or latitudes); spread (max/min):",
              " ".join(f"u{u:g}:{s:.2f}" for u, s in zip(POINTS, spread, strict=True)))


if __name__ == "__main__":
    main(sys.argv[1], [p.capitalize() for p in sys.argv[2:]] or ["Jupiter", "Saturn", "Uranus", "Neptune", "Mars"])
