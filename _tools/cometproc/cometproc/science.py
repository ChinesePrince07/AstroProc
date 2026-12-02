"""Science outputs (part of the finish stage): the comet's brightness, Afρ, and where its dust tail
should lie.

* **Photometry.** With a plate solve (ASTAP), stars in the star stack are matched to Gaia DR3
  (VizieR; cached), whose G and BP-RP give Johnson V. The camera's green channel is close to V,
  so the star stack's zero point turns the comet stack's fluxes into V magnitudes. Both stacks
  are scaled to the reference frame, so the same zero point applies. The comet is measured in
  apertures fixed in arcseconds and in kilometres at the comet (plus a growth curve); the
  background comes from a ring well outside the largest aperture, with stars left out.
* **Afρ** (A'Hearn et al. 1984), a dust measure that doesn't depend on aperture for a steady
  coma: Afρ = 4 r² Δ² 10^(0.4 (m_sun - m)) / ρ, r in au, Δ and ρ in cm, m_sun(V) = -26.76.
  Not corrected for the phase angle, which is reported alongside.
* **Dust tail model.** From Horizons' orbit vectors, dust released at earlier times moves
  under the Sun's gravity reduced by radiation pressure (β = radiation / gravity). Syndynes
  (one β, released over the past weeks) and synchrones (released on one day, all β) are drawn
  over the composite: where the dust tail lies, and which grains make it.

Needs internet for Gaia and Horizons on the first run; answers are cached in
_processed\\_calibration\\cometproc\\. Without a plate solve, there is no photometry (the tail model
uses the scale and north from the comet's motion instead).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from astrocore.gaia import VIZIER, fetch_catalog, gaia_v, parse_vizier  # noqa: F401  (now astrocore's)

K = 0.01720209895                       # Gaussian gravitational constant: GM_sun = K^2 au^3/day^2
M_SUN_V = -26.76
KM_PER_ARCSEC_AU = 725.27               # km per arcsecond at 1 au
AU_CM = 1.495978707e13


# --------------------------------------------------------------------------- orbits

def _stumpff(z: float) -> tuple[float, float]:
    if z > 1e-8:
        s = math.sqrt(z)
        return (1 - math.cos(s)) / z, (s - math.sin(s)) / s ** 3
    if z < -1e-8:
        s = math.sqrt(-z)
        return (math.cosh(s) - 1) / -z, (math.sinh(s) - s) / s ** 3
    return 0.5 - z / 24 + z * z / 720, 1 / 6 - z / 120 + z * z / 5040


def kepler(r0, v0, dt_days: float, mu: float) -> tuple[np.ndarray, np.ndarray]:
    """Two-body propagation (universal variables): position and velocity after dt_days."""
    r0, v0 = np.asarray(r0, float), np.asarray(v0, float)
    if mu <= 1e-14:
        return r0 + v0 * dt_days, v0.copy()
    rn, vn = float(np.linalg.norm(r0)), float(np.linalg.norm(v0))
    vr = float(r0 @ v0) / rn
    alpha = 2 / rn - vn * vn / mu
    smu = math.sqrt(mu)
    chi = smu * abs(alpha) * dt_days if abs(alpha) > 1e-12 else smu * dt_days / rn
    for _ in range(60):
        z = alpha * chi * chi
        C, S = _stumpff(z)
        F = rn * vr / smu * chi * chi * C + (1 - alpha * rn) * chi ** 3 * S + rn * chi - smu * dt_days
        dF = rn * vr / smu * chi * (1 - z * S) + (1 - alpha * rn) * chi * chi * C + rn
        step = F / dF
        chi -= step
        if abs(step) < 1e-12:
            break
    z = alpha * chi * chi
    C, S = _stumpff(z)
    f = 1 - chi * chi / rn * C
    g = dt_days - chi ** 3 / smu * S
    r = f * r0 + g * v0
    rnew = float(np.linalg.norm(r))
    fd = smu / (rnew * rn) * (alpha * chi ** 3 * S - chi)
    gd = 1 - chi * chi / rnew * C
    return r, fd * r0 + gd * v0


def radec(vec) -> tuple[float, float]:
    x, y, z = vec
    return math.degrees(math.atan2(y, x)) % 360, math.degrees(math.asin(z / math.sqrt(x * x + y * y + z * z)))


def _offset(ra, dec, ra0, dec0) -> tuple[float, float]:
    """Tangent-plane offset (east, north) in arcsec of (ra, dec) from (ra0, dec0)."""
    a, d, a0, d0 = (math.radians(v) for v in (ra, dec, ra0, dec0))
    c = math.sin(d0) * math.sin(d) + math.cos(d0) * math.cos(d) * math.cos(a - a0)
    xi = math.cos(d) * math.sin(a - a0) / c
    eta = (math.cos(d0) * math.sin(d) - math.sin(d0) * math.cos(d) * math.cos(a - a0)) / c
    return math.degrees(xi) * 3600, math.degrees(eta) * 3600


def tail_model(comet_rows: list[dict], earth: dict, t_obs: dt.datetime, betas, sync_days, max_days: float) -> dict:
    """Syndynes and synchrones as offsets (east, north arcsec) from the comet's centre on the sky.
    comet_rows: heliocentric states of the comet before t_obs; earth: Earth's state near t_obs."""
    mu = K * K
    near = min(comet_rows, key=lambda r: abs((r["time"] - t_obs).total_seconds()))
    rc, _ = kepler(near["r"], near["v"], (t_obs - near["time"]).total_seconds() / 86400, mu)
    re, _ = kepler(earth["r"], earth["v"], (t_obs - earth["time"]).total_seconds() / 86400, mu)
    ra0, de0 = radec(rc - re)

    def where(row, beta):
        age = (t_obs - row["time"]).total_seconds() / 86400
        p, _ = kepler(row["r"], row["v"], age, mu * (1 - beta))
        return _offset(*radec(p - re), ra0, de0)
    rows = sorted([r for r in comet_rows if 0 < (t_obs - r["time"]).total_seconds() / 86400 <= max_days],
                  key=lambda r: r["time"], reverse=True)
    syn = {float(b): [(0.0, 0.0)] + [where(r, b) for r in rows] for b in betas}
    beta_grid = np.concatenate([[0.0], np.geomspace(0.005, 2.0, 40)])
    sync = {}
    for d in sync_days:
        r = min(rows, key=lambda r: abs((t_obs - r["time"]).total_seconds() / 86400 - d), default=None)
        if r is None or abs((t_obs - r["time"]).total_seconds() / 86400 - d) > 0.5:
            continue
        sync[float(d)] = [where(r, b) for b in beta_grid]
    return {"syndynes": syn, "synchrones": sync, "comet_radec": (ra0, de0),
            "r_au": float(np.linalg.norm(rc)), "delta_au": float(np.linalg.norm(rc - re))}


# --------------------------------------------------------------------------- photometry

def zero_point(img: np.ndarray, valid: np.ndarray, sat: np.ndarray | None, wcs, catalog: list[dict],
               exclude: tuple[float, float, float] | None = None, min_stars: int = 5) -> dict:
    """V zero point of a (green-channel) stack from catalog stars: V = zp - 2.5 log10(flux)."""
    from astrocore import stars as _stars
    from scipy.spatial import cKDTree
    st = _stars.detect(img, sigma=5.0, max_stars=600, valid=valid)
    if st["count"] < min_stars:
        return {"ok": False, "error": f"only {st['count']} stars detected in the star stack"}
    fw = _stars.shape_stats(st)["fwhm"]
    r_ap = float(np.clip(2.0 * (fw if math.isfinite(fw) else 3.0), 3.0, 25.0))
    xs, ys = st["x"], st["y"]
    keep = np.ones(len(xs), bool)
    if exclude is not None:
        ex, ey, er = exclude
        keep &= np.hypot(xs - ex, ys - ey) > er
    h, w = img.shape
    if sat is not None:
        for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
            x0, x1 = max(0, int(x - r_ap)), min(w, int(x + r_ap) + 1)
            y0, y1 = max(0, int(y - r_ap)), min(h, int(y + r_ap) + 1)
            if np.any(sat[y0:y1, x0:x1] > 0):
                keep[i] = False
    cat = [c for c in catalog if math.isfinite(c["v"]) and 0.2 <= c["bprp"] <= 1.6]
    if len(cat) < min_stars:
        return {"ok": False, "error": f"only {len(cat)} catalog stars of suitable colour"}
    cxy = wcs.world2pix(np.array([[c["ra"], c["dec"]] for c in cat]))
    tree = cKDTree(cxy)
    tol = max(2.0, 3.0 / wcs.scale_arcsec)
    flux = _stars.aperture_flux(img, xs, ys, r_ap)
    rows = []
    for i in np.nonzero(keep)[0]:
        d, j = tree.query([xs[i], ys[i]])
        if d > tol or not (flux[i] > 0):
            continue
        # a close neighbour in the catalog (within the aperture) spoils the match
        if len(tree.query_ball_point([xs[i], ys[i]], r_ap + 2)) > 1:
            continue
        rows.append({"x": float(xs[i]), "y": float(ys[i]), "ra": cat[j]["ra"], "dec": cat[j]["dec"], "v": cat[j]["v"],
                     "bprp": cat[j]["bprp"], "flux": float(flux[i]), "zp": cat[j]["v"] + 2.5 * math.log10(flux[i])})
    if len(rows) < min_stars:
        return {"ok": False, "error": f"only {len(rows)} stars matched to Gaia", "matched": rows}
    zp = np.array([r["zp"] for r in rows])
    use = np.ones(len(zp), bool)
    for _ in range(5):
        med = float(np.median(zp[use]))
        sc = 1.4826 * float(np.median(np.abs(zp[use] - med))) + 1e-3
        nu = np.abs(zp - med) <= 3 * sc
        if (nu == use).all():
            break
        use = nu
    for r, u in zip(rows, use, strict=True):
        r["used"] = bool(u)
    return {"ok": True, "zp": med, "scatter": sc, "n": int(use.sum()), "aperture_px": r_ap, "matched": rows,
            "error_of_zp": sc / math.sqrt(max(1, int(use.sum())))}


def comet_fluxes(img: np.ndarray, use: np.ndarray, x: float, y: float, radii_px: list[float]) -> dict:
    """Flux in circular apertures around (x, y), the sky from a ring outside the largest one; pixels not
    in `use` (holes where stars were left out) count as the mean of the rest of their ring."""
    h, w = img.shape
    rmax = max(radii_px)
    r_in, r_out = 1.6 * rmax, 2.4 * rmax
    R = int(math.ceil(r_out)) + 1
    x0, x1, y0, y1 = max(0, int(x) - R), min(w, int(x) + R + 1), max(0, int(y) - R), min(h, int(y) + R + 1)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    r = np.hypot(xx - x, yy - y)
    cut, ok = img[y0:y1, x0:x1].astype(np.float64), use[y0:y1, x0:x1]
    ring = ok & (r >= r_in) & (r <= r_out)
    if ring.sum() < 50:
        return {"ok": False, "error": "no room for a sky ring around the coma (smaller apertures, or a wider field)"}
    sky = float(np.median(cut[ring]))
    noise = 1.4826 * float(np.median(np.abs(cut[ring] - sky)))
    # by 1-px rings: holes take their ring's mean
    ri = np.floor(r).astype(int)
    nb = int(math.ceil(rmax)) + 1
    good_n = np.bincount(ri[(r < nb) & ok].ravel(), minlength=nb)[:nb].astype(float)
    good_s = np.bincount(ri[(r < nb) & ok].ravel(), weights=(cut - sky)[(r < nb) & ok].ravel(), minlength=nb)[:nb]
    with np.errstate(invalid="ignore", divide="ignore"):
        ring_mean = np.where(good_n > 0, good_s / good_n, 0.0)
    out = []
    for rp in radii_px:
        inside = r <= rp
        f_ok = float((cut - sky)[inside & ok].sum())
        n_missing = float((inside & ~ok).sum())
        if n_missing:
            miss_r = ri[inside & ~ok]
            f_ok += float(ring_mean[np.clip(miss_r, 0, nb - 1)].sum())
        n = float(inside.sum())
        err = noise * math.sqrt(n * (1 + n / max(ring.sum(), 1)))
        out.append({"radius_px": rp, "flux": f_ok, "error": err, "filled_px": int(n_missing)})
    return {"ok": True, "sky": sky, "noise": noise, "apertures": out, "sky_ring_px": [r_in, r_out]}


def afrho(m: float, r_au: float, delta_au: float, rho_km: float, m_sun: float = M_SUN_V) -> float:
    """Afρ in cm."""
    return 4 * r_au ** 2 * (delta_au * AU_CM) ** 2 * 10 ** (0.4 * (m_sun - m)) / (rho_km * 1e5)


# --------------------------------------------------------------------------- the step

def run_science(out: Path, sdir: Path, loc: dict, settings: dict, rep, fdir: Path, crop: tuple[int, int],
                look: np.ndarray | None, library: Path | None = None) -> dict:
    """Photometry, Afρ and the dust-tail model; writes science.json/.txt, photometry CSVs and tail_model.jpg.
    Photometry, Afρ and the dust-tail model; writes science.json/.txt, photometry CSVs and tail_model.jpg."""
    sc = settings["science"]
    report: dict = {"photometry": None, "afrho": None, "tail_model": None, "notes": []}
    if not sc["enabled"]:
        return report
    from astrocore.render import load_npz, read_float
    from . import ephem as _ephem
    from astrocore.platesolve import WCS
    sky = loc.get("sky") or {}
    ref = next(f for f in loc["frame_list"] if f["path"] == loc["reference"])
    cx, cy = ref["comet"]["x"], ref["comet"]["y"]
    cache = (library / settings["general"]["output_dirname"] / "_calibration" / "cometproc" / "catalog") \
        if library else out / "_cache"
    hcache = (library / settings["general"]["output_dirname"] / "_calibration" / "cometproc" / "horizons") \
        if library else out / "_cache"
    w = sky.get("wcs")
    wcs = WCS(w["crval"][0], w["crval"][1], w["crpix"][0], w["crpix"][1], w["cd"]) if w else None
    scale = sky.get("solved_scale_arcsec_px") or sky.get("measured_scale_arcsec_px")
    delta, r_h = sky.get("delta_au"), sky.get("r_au")
    phase = None
    try:
        e = json.loads((out / "ephemeris.json").read_text(encoding="utf-8"))
        t_ref = dt.datetime.fromisoformat(sky["utc_reference"])
        rows = [{**r, "time": dt.datetime.fromisoformat(r["time"])} for r in e["rows"]]
        phase = _ephem.at(rows, t_ref).get("phase")
        phase = phase if phase is not None and math.isfinite(phase) else None
    except (OSError, KeyError, ValueError, TypeError):
        pass

    # --- photometry
    phot = None
    if sc["photometry"] and wcs is None:
        report["notes"].append("photometry needs a plate solve (install ASTAP)")
    elif sc["photometry"]:
        S = read_float(sdir / "stars" / "stack_float32.tif") if (sdir / "stars" / "stack_float32.tif").exists() else None
        if S is None:
            report["notes"].append("photometry needs the star stack")
        else:
            smaps = load_npz(sdir / "stars" / "maps.npz")
            s_valid = (smaps["coverage"].astype(np.float32) >= 0.5) & ~smaps["hole"].astype(bool)
            h, wd = S.shape[:2]
            centre = wcs.pix2world([wd / 2, h / 2])[0]
            radius = 0.55 * math.hypot(h, wd) * wcs.scale_arcsec / 3600
            cat = fetch_catalog(float(centre[0]), float(centre[1]), radius, float(sc["mag_limit"]), cache)
            if not cat["ok"]:
                report["notes"].append(cat["error"])
            else:
                r_coma = float(loc["comet"]["r_coma_px"])
                zp = zero_point(S[..., 1], s_valid, smaps["saturated"].astype(np.float32), wcs, cat["stars"],
                                exclude=(cx, cy, 1.5 * r_coma))
                if not zp["ok"]:
                    report["notes"].append(f"no zero point: {zp['error']}")
                else:
                    C = read_float(sdir / "comet" / "stack_float32.tif")
                    cmaps = load_npz(sdir / "comet" / "maps.npz")
                    use = (cmaps["coverage"].astype(np.float32) > 0) & ~cmaps["hole"].astype(bool)
                    radii = [(float(a), "arcsec") for a in sc["aperture_arcsec"]]
                    if delta:
                        radii += [(float(k) / (KM_PER_ARCSEC_AU * delta), f"{int(k)} km") for k in sc["aperture_km"]]
                    max_r = 0.2 * min(h, wd) * wcs.scale_arcsec
                    radii = sorted([(a, lab) for a, lab in radii if a <= max_r], key=lambda t: t[0])
                    if not radii:
                        report["notes"].append("all photometry apertures are too large for the field")
                    else:
                        cf = comet_fluxes(C[..., 1], use, cx, cy, [a / wcs.scale_arcsec for a, _ in radii])
                        if not cf["ok"]:
                            report["notes"].append(cf["error"])
                        else:
                            ap = []
                            for (a, lab), m in zip(radii, cf["apertures"], strict=True):
                                f = m["flux"]
                                mag = zp["zp"] - 2.5 * math.log10(f) if f > 0 else float("nan")
                                err = 1.0857 * m["error"] / f if f > 0 else float("nan")
                                err = math.hypot(err, zp["error_of_zp"]) if math.isfinite(err) else err
                                rho_km = a * KM_PER_ARCSEC_AU * delta if delta else None
                                row = {"aperture": lab, "radius_arcsec": a, "radius_px": m["radius_px"],
                                       "rho_km": rho_km, "flux": f, "mag_v": mag, "error": err,
                                       "filled_px": m["filled_px"]}
                                if rho_km and r_h and math.isfinite(mag):
                                    row["afrho_cm"] = afrho(mag, r_h, delta, rho_km)
                                ap.append(row)
                            sat_core = float(np.asarray(cmaps["saturated"], np.float32)[int(round(cy)), int(round(cx))])
                            phot = {"zero_point": zp["zp"], "zp_scatter": zp["scatter"], "stars": zp["n"],
                                    "star_aperture_px": zp["aperture_px"], "catalog": cat["source"],
                                    "band": "V (camera green, Gaia DR3 G and BP-RP)", "apertures": ap,
                                    "sky_ring_px": cf["sky_ring_px"], "core_saturated_fraction": sat_core}
                            good = [r for r in ap if math.isfinite(r["mag_v"]) and r["error"] < 0.1]
                            if good:
                                phot["m1_estimate"] = good[-1]["mag_v"]
                                phot["m1_aperture_arcsec"] = good[-1]["radius_arcsec"]
                            if sat_core > 0.99:
                                report["notes"].append("the comet's centre is saturated in every frame: the small-"
                                                       "aperture magnitudes are too faint (take some short exposures)")
                            _write_rows(fdir / "photometry_stars.csv", zp["matched"])
                            _write_rows(fdir / "photometry_comet.csv", ap)
                            km = [r for r in ap if r.get("afrho_cm")]
                            if km:
                                report["afrho"] = {r["aperture"]: r["afrho_cm"] for r in km}
    report["photometry"] = phot

    # --- dust tail model
    tm = None
    if sc["tail_model"] and sky.get("utc_reference") and sky.get("designation") and sky.get("north_deg") is not None \
            and scale:
        t_obs = dt.datetime.fromisoformat(sky["utc_reference"])
        des = sky["designation"]
        cmd = f"DES={des};CAP;NOFRAG" if not des[:1].isdigit() else f"{des};CAP;NOFRAG"
        days = float(sc["tail_days"])
        q = _ephem.vectors(cmd, t_obs - dt.timedelta(days=days), t_obs + dt.timedelta(hours=6), "6 h",
                           settings["ephemeris"]["timeout_s"], hcache)
        qe = _ephem.vectors("399", t_obs - dt.timedelta(hours=6), t_obs + dt.timedelta(hours=6), "6 h",
                            settings["ephemeris"]["timeout_s"], hcache)
        if not (q["ok"] and qe["ok"]):
            report["notes"].append(f"no dust-tail model: {(q if not q['ok'] else qe)['error']}")
        else:
            earth = min(qe["rows"], key=lambda r: abs((r["time"] - t_obs).total_seconds()))
            tm = tail_model(q["rows"], earth, t_obs, sc["betas"], sc["synchrone_days"], days)
            if look is not None:
                try:
                    tm["image"] = draw_tail_model(fdir / "tail_model.jpg", look, (cx - crop[0], cy - crop[1]), tm, sky,
                                                  scale, settings["finish"]["jpeg_quality"])
                except Exception as e:  # noqa: BLE001
                    report["notes"].append(f"tail_model.jpg not drawn ({e})")
    report["tail_model"] = tm
    report["phase_angle_deg"] = phase
    report["r_au"], report["delta_au"] = r_h, delta
    lines = science_text(report, sky)
    (fdir / "science.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    from astrocore.events import write_json
    write_json(fdir / "science.json", {k: v for k, v in report.items() if k != "tail_model"}
               | {"tail_model": None if tm is None else {"syndynes": {str(k): v for k, v in tm["syndynes"].items()},
                                                        "synchrones": {str(k): v for k, v in tm["synchrones"].items()},
                                                        "image": tm.get("image")}})
    return report


def science_text(rep: dict, sky: dict) -> list[str]:
    L = [f"{sky.get('target') or 'comet'} at {sky.get('utc_reference', '?')[:16].replace('T', ' ')} UTC"]
    if rep.get("r_au"):
        L.append(f"r = {rep['r_au']:.3f} au from the Sun, Δ = {rep['delta_au']:.3f} au from Earth"
                 + (f", phase angle {rep['phase_angle_deg']:.1f}°" if rep.get("phase_angle_deg") is not None else ""))
    p = rep.get("photometry")
    if p:
        L += ["", f"Photometry: V zero point {p['zero_point']:.3f} ± {p['zp_scatter']:.3f} from {p['stars']} Gaia stars",
              "  aperture        radius    mag V    ±      Afρ (cm)"]
        for a in p["apertures"]:
            af = f"{a['afrho_cm']:9.0f}" if a.get("afrho_cm") else ""
            L.append(f"  {a['aperture']:<12} {a['radius_arcsec']:6.1f}\"  {a['mag_v']:6.2f}  {a['error']:5.2f}  {af}")
        if p.get("m1_estimate") is not None:
            L.append(f"  total magnitude (largest reliable aperture, {p['m1_aperture_arcsec']:.0f}\"): "
                     f"{p['m1_estimate']:.2f}")
    if rep.get("tail_model"):
        L += ["", "Dust tail model: tail_model.jpg (syndynes: one grain size, released over the past weeks; "
                  "synchrones: released on one day, all sizes)"]
    if rep.get("notes"):
        L += [""] + [f"note: {n}" for n in rep["notes"]]
    return L


def _write_rows(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.5g}" if isinstance(v, float) else v) for k, v in r.items()})


def draw_tail_model(path: Path, img01: np.ndarray, xy: tuple[float, float], tm: dict, sky: dict, scale: float,
                    quality: int) -> str:
    """Syndynes (orange, labelled with β) and synchrones (cyan, labelled with days) over the picture."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.fromarray((np.clip(img01, 0, 1) * 255 + 0.5).astype(np.uint8))
    d = ImageDraw.Draw(im)
    W, H = im.size
    fsz = max(12, W // 90)
    try:
        font = ImageFont.load_default(size=fsz)
    except TypeError:
        font = ImageFont.load_default()
    n, e = math.radians(sky["north_deg"]), math.radians(sky["east_deg"])
    un, ue = np.array([math.cos(n), -math.sin(n)]), np.array([math.cos(e), -math.sin(e)])
    x0 = np.array(xy, float)

    def px(off):
        return tuple(x0 + (off[0] * ue + off[1] * un) / scale)
    lw = max(1, W // 1200)
    for b, pts in tm["syndynes"].items():
        p = [px(o) for o in pts]
        d.line(p, fill=(255, 170, 60), width=lw)
        end = next((q for q in reversed(p) if 0 <= q[0] < W and 0 <= q[1] < H), None)
        if end:
            d.text((end[0] + 3, end[1] + 3), f"beta {b:g}", fill=(255, 170, 60), font=font)
    for days, pts in tm["synchrones"].items():
        p = [px(o) for o in pts]
        d.line(p, fill=(90, 220, 255), width=lw)
        end = next((q for q in reversed(p) if 0 <= q[0] < W and 0 <= q[1] < H), None)
        if end:
            d.text((end[0] + 3, end[1] - fsz - 3), f"-{days:g} d", fill=(90, 220, 255), font=font)
    d.text((fsz, fsz), "dust tail model: orange syndynes (beta = radiation pressure / gravity), "
                       "cyan synchrones (days since release)", fill=(230, 230, 230), font=font)
    im.save(path, quality=quality)
    return str(path)
