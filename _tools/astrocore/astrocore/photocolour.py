"""Photometric colour calibration: star colours matched to Gaia.

The usual star white balance makes the average star in the picture white. That is right for a
typical field, but not for a field full of hot blue stars (the Pleiades) or of reddened ones
(behind a dust lane). Here every star's colour comes from a catalogue instead:

1. The picture is plate-solved (ASTAP), so each star's position on the sky is known.
2. Its stars are matched to Gaia DR3; each Gaia star's BP-RP colour gives its temperature
   (gaia.teff_from_bprp), and a black body of that temperature, seen in linear sRGB, gives the
   colour the star should have - relative to a star of white_k (default 5800 K, the Sun) being
   white, the same reference the "eye" look uses.
3. Red and blue gains are the median, over the matched stars, of (expected colour / measured
   colour), with outliers (blends, variable stars, stars in nebulosity) clipped.

Because dust reddening is part of the catalogue colours too, reddened stars stay reddened, and
a blue cluster stays blue. Stars must be isolated (no comparably bright Gaia neighbour within
the aperture) and unsaturated.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import gaia as _gaia
from .starcolour import blackbody_srgb_linear


def expected_ratios(bprp: np.ndarray, white_k: float) -> np.ndarray:
    """(n, 2) red/green and blue/green of black bodies at each star's temperature, relative
    to a white_k black body."""
    white = blackbody_srgb_linear(float(white_k))
    out = np.empty((len(bprp), 2))
    for i, c in enumerate(bprp):
        rgb = blackbody_srgb_linear(_gaia.teff_from_bprp(float(c))) / white
        out[i] = rgb[0] / rgb[1], rgb[2] / rgb[1]
    return out


def mag_limit_for(area_deg2: float) -> float:
    """A Gaia G limit giving a few thousand stars for a field of this size (enough to match the
    picture's few hundred brightest, not so many that the download is slow)."""
    if area_deg2 < 0.3:
        return 16.0
    if area_deg2 < 1.5:
        return 15.0
    if area_deg2 < 6:
        return 13.5
    if area_deg2 < 30:
        return 12.0
    return 10.5


def field_of(wcs, shape: tuple[int, int]) -> dict:
    h, w = shape
    c = wcs.pix2world(np.array([[w / 2, h / 2]], float))[0]
    corners = wcs.pix2world(np.array([[0, 0], [w, 0], [0, h], [w, h]], float))
    rad = max(_sep(c[0], c[1], r, d) for r, d in corners)
    s = wcs.scale_arcsec / 3600.0
    return {"ra": float(c[0]), "dec": float(c[1]), "radius_deg": float(rad), "area_deg2": float(w * h * s * s)}


def _sep(ra1, dec1, ra2, dec2) -> float:
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def match(phot: dict, wcs, catalog: list[dict], tol_px: float | None = None) -> list[dict]:
    """Measured stars (finish.star_photometry) matched to isolated catalogue stars with a colour."""
    from scipy.spatial import cKDTree
    cat = [c for c in catalog if math.isfinite(c.get("bprp", float("nan")))]
    if not cat or not len(phot["x"]):
        return []
    cxy = wcs.world2pix(np.array([[c["ra"], c["dec"]] for c in cat]))
    gmag = np.array([c["g"] for c in cat])
    tree = cKDTree(cxy)
    tol = tol_px if tol_px else max(2.5, 3.0 / max(wcs.scale_arcsec, 1e-6))
    r_iso = phot["r"] + 2.0
    rows = []
    for i in np.nonzero(phot["use"])[0]:
        x, y = phot["x"][i], phot["y"][i]
        d, j = tree.query([x, y])
        if d > tol:
            continue
        near = [k for k in tree.query_ball_point([x, y], r_iso) if k != j]
        if any(gmag[k] < gmag[j] + 2.5 for k in near):      # a neighbour bright enough to tint the aperture
            continue
        f = phot["flux"][i]
        rows.append({"x": float(x), "y": float(y), "g": float(gmag[j]), "bprp": float(cat[j]["bprp"]),
                     "flux": [float(v) for v in f], "dist_px": float(d)})
    return rows


def gains_from(rows: list[dict], white_k: float, min_stars: int = 20) -> dict:
    """Red and blue gains (green = 1) that bring the measured star colours to Gaia's."""
    if len(rows) < min_stars:
        return {"ok": False, "error": f"only {len(rows)} stars matched to Gaia (need {min_stars})", "n": len(rows)}
    f = np.array([r["flux"] for r in rows], np.float64)
    meas = np.column_stack([f[:, 0] / f[:, 1], f[:, 2] / f[:, 1]])
    exp = expected_ratios(np.array([r["bprp"] for r in rows]), white_k)
    lg = np.log(exp) - np.log(np.clip(meas, 1e-6, None))           # per star: log gain needed (red, blue)
    use = np.ones(len(rows), bool)
    med = np.median(lg, axis=0)
    sc = np.full(2, 0.05)
    for _ in range(6):
        med = np.median(lg[use], axis=0)
        sc = 1.4826 * np.median(np.abs(lg[use] - med), axis=0) + 0.01
        nu = (np.abs(lg - med) <= 3 * sc).all(axis=1)
        if nu.sum() < max(5, min_stars // 2) or (nu == use).all():
            break
        use = nu
    n = int(use.sum())
    if n < min_stars:
        return {"ok": False, "error": f"only {n} of {len(rows)} matched stars agree on a colour balance", "n": n}
    gains = np.array([math.exp(med[0]), 1.0, math.exp(med[1])], np.float32)
    # how well one balance explains every star: slope of measured (after the gains) against
    # expected blue/red colour; 1 when the camera+matrix sees colours as the catalogue predicts
    ci_e = np.log(exp[use, 1] / exp[use, 0])
    ci_m = np.log(meas[use, 1] * gains[2] / (meas[use, 0] * gains[0]))
    slope = float(np.polyfit(ci_e, ci_m, 1)[0]) if np.ptp(ci_e) > 0.05 else float("nan")
    for r, u in zip(rows, use, strict=True):
        r["used"] = bool(u)
    return {"ok": True, "gains": [float(g) for g in gains], "n": n, "matched": len(rows),
            "scatter": [float(s) for s in sc], "error_of_gains": [float(s / math.sqrt(n)) for s in sc],
            "colour_slope": round(slope, 3) if math.isfinite(slope) else None, "white_k": float(white_k),
            "stars": rows}


def calibrate(x: np.ndarray, valid: np.ndarray, sat, wcs, settings: dict, cache_dir: Path | None,
              star_photometry, fetch=None) -> dict:
    """Gains for a colour-matrixed linear picture x whose plate solve is wcs. star_photometry:
    finish.star_photometry (passed in to keep this module free of finish's imports); fetch:
    gaia.fetch_catalog (replaceable in tests)."""
    fs = settings["finish"]
    fetch = fetch or _gaia.fetch_catalog
    fld = field_of(wcs, valid.shape)
    lim = fs.get("photometric_mag_limit") or mag_limit_for(fld["area_deg2"])
    cat = fetch(fld["ra"], fld["dec"], fld["radius_deg"] * 1.02, float(lim), cache_dir)
    if not cat.get("ok"):
        return {"ok": False, "error": cat.get("error", "no catalogue")}
    phot = star_photometry(x, valid, sat, max_stars=600)
    if phot is None:
        return {"ok": False, "error": "fewer than 10 stars detected"}
    rows = match(phot, wcs, cat["stars"])
    res = gains_from(rows, float(fs.get("eye_reference_k", 5800)), int(fs.get("photometric_min_stars", 20)))
    res.update({"catalog": cat.get("source"), "catalog_stars": len(cat["stars"]), "mag_limit": float(lim),
                "field": fld})
    return res


def plot(res: dict, path: Path, size: int = 640) -> str | None:
    """colour_calibration.jpg: each star's expected (Gaia) against measured blue/red colour after
    the calibration; on the line = right. Grey: stars left out."""
    from PIL import Image, ImageDraw, ImageFont
    stars = res.get("stars") or []
    if not stars:
        return None
    g = res["gains"]
    exp = expected_ratios(np.array([s["bprp"] for s in stars]), res["white_k"])
    ce = np.log(exp[:, 1] / exp[:, 0])
    f = np.array([s["flux"] for s in stars])
    cm = np.log(f[:, 2] * g[2] / (f[:, 0] * g[0]))
    lo = float(min(np.percentile(ce, 1), np.percentile(cm, 1))) - 0.1
    hi = float(max(np.percentile(ce, 99), np.percentile(cm, 99))) + 0.1
    im = Image.new("RGB", (size, size), (24, 24, 28))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    m = 50

    def px(a, b):
        return (m + (a - lo) / (hi - lo) * (size - 2 * m), size - m - (b - lo) / (hi - lo) * (size - 2 * m))
    d.rectangle([m, m, size - m, size - m], outline=(90, 90, 90))
    d.line([px(lo, lo), px(hi, hi)], fill=(200, 200, 90), width=1)
    for s, a, b in zip(stars, ce, cm, strict=True):
        x, y = px(a, b)
        col = (120, 190, 255) if s.get("used") else (110, 110, 110)
        d.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=col)
    d.text((m, 12), f"Photometric colour: {res['n']} of {res['matched']} Gaia stars, "
                    f"R x{g[0]:.3f}  B x{g[2]:.3f}", fill=(230, 230, 230), font=font)
    d.text((m, size - m + 14), "expected blue/red (Gaia BP-RP)  ->  bluer", fill=(180, 180, 180), font=font)
    d.text((6, m - 20), "measured", fill=(180, 180, 180), font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, quality=92)
    return str(path)
