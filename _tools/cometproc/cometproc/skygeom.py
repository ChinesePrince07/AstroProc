"""Where the frames look on the sky: JPL Horizons' position and motion of the comet, an
optional ASTAP plate solve of the reference frame, and from them (or from the comet's measured
motion) the image scale, north, east, the direction of the Sun and of the comet's motion."""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import stack as _dstack
from astrocore.events import write_json
from astrocore.values import to_float as _to_float

from . import ephem as _ephem


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def _orient(out_d: dict, north: float, mirrored: bool, row: dict | None) -> None:
    """East, Sun and -velocity directions on the image from north and the parity."""
    sgn = -1.0 if mirrored else 1.0
    out_d.update(north_deg=north % 360, east_deg=(north + sgn * 90) % 360, mirrored=mirrored)
    if row is None:
        return
    if row.get("psang") is not None and math.isfinite(row["psang"]):
        out_d["antisolar_deg"] = (north + sgn * row["psang"]) % 360
        out_d["sun_deg"] = (out_d["antisolar_deg"] + 180) % 360
    if row.get("psamv") is not None and math.isfinite(row["psamv"]):
        out_d["neg_velocity_deg"] = (north + sgn * row["psamv"]) % 360


def plate_solve(settings, ref, group, cal_dir, out, library, rep, expected, ra=None, dec=None):
    """Solve the reference frame with ASTAP, if installed. Returns (WCS at full resolution, message, shape).
    Solve the reference frame with ASTAP, if installed. Returns (WCS at full resolution, message, shape)."""
    from astrocore import platesolve as _ps
    ps = settings.get("platesolve", {})
    mode = ps.get("enabled", "auto")
    if mode is False or str(mode).lower() in ("false", "off", "no", "0"):
        return None, "off", None
    exe = _ps.find_astap(settings, library)
    if not exe:
        msg = ("ASTAP not found: no plate solve (install it with a star database such as D50 from "
               "https://www.hnsky.org/astap.htm, or set platesolve.astap_path)")
        (rep.warning if mode is True or str(mode).lower() == "true" else rep.info)(msg)
        return None, "ASTAP not installed", None
    if cal_dir is None:
        return None, "no calibrated reference", None
    _, meta, img, _ = _dstack._load_calibrated(ref, group, str(cal_dir))
    lum = _frames.superpixel(img, meta["cfa"]).mean(axis=2)
    extra = ["-D", str(ps["database"])] if ps.get("database") else []
    rep.info(f"plate solving the reference frame with {Path(exe).name}...")
    w, msg = _ps.solve(exe, lum, "reference", out / "platesolve", scale_half=2 * expected if expected else None,
                       ra_deg=ra, dec_deg=dec, radius_deg=float(ps.get("radius_deg", 10)),
                       timeout_s=float(ps.get("timeout_s", 180)), extra=extra)
    if w is None:
        rep.warning(f"plate solve: {msg}; scale and north come from the comet's motion instead")
        return None, msg, None
    return w.scaled(2.0, 0.5), "solved", (2 * lum.shape[0], 2 * lum.shape[1])


def site_and_clock(settings: dict, ref: str, rep, quiet: bool = False) -> tuple[dict, str]:
    """The observing site (settings, else the frame's GPS/FITS header) and the camera clock's zone."""
    from astrocore import readers
    site = dict(settings["site"])
    if readers.frame_format(ref) == "fits" and readers.fits_clock_is_utc(Path(ref)) and \
            str(site.get("timezone", "local")).lower() == "local":
        site["timezone"] = "UTC"                       # FITS DATE-OBS is UTC
        note = "UTC (FITS DATE-OBS)"
    else:
        note = site.get("timezone")
    if site.get("latitude") is None or site.get("longitude") is None:
        gps = readers.fits_site(ref) if readers.frame_format(ref) == "fits" else _ephem.read_gps(ref)
        if gps:
            site.update(gps)
            if not quiet:
                rep.info(f"observing site from the frame's metadata: {gps['latitude']:.3f}, {gps['longitude']:.3f}")
    return site, note


def _ephemeris(es, good, library, out, out_d, ref, rep, session, settings, site, t0, tmin):
    """The comet's ephemeris row at the reference frame's time (Horizons), if enabled."""
    # ---- ephemeris
    row = mo = None
    target = "the comet"
    if not es["enabled"]:
        out_d["ephemeris"] = "disabled"
    else:
        des = es["designation"] or _ephem.designation_from_name(session.object if session else "")
        if not des:
            out_d["ephemeris"] = "no designation (set ephemeris.designation, e.g. \"C/2022 E3\")"
            rep.warning(out_d["ephemeris"])
        else:
            clock = dt.timedelta(seconds=float(settings["site"]["clock_offset_s"] or 0))
            try:
                t_first = _ephem.to_utc(t0 + clock, site["timezone"])
                t_last = _ephem.to_utc(t0 + clock + dt.timedelta(minutes=max(tmin[p] for p in good)),
                                       site["timezone"])
                t_ref = _ephem.to_utc(t0 + clock + dt.timedelta(minutes=tmin[ref]), site["timezone"])
            except Exception as e:  # noqa: BLE001
                out_d["ephemeris"] = f"time zone '{site['timezone']}' not understood ({e})"
                rep.warning(out_d["ephemeris"])
                t_ref = None
            if t_ref is not None:
                cache = (library / settings["general"]["output_dirname"] / "_calibration" / "cometproc" /
                         "horizons") if library else None
                q = _ephem.query(des, t_first, t_last, site, es["step_min"], es["timeout_s"], cache)
                if not q["ok"]:
                    out_d["ephemeris"] = q["error"]
                    rep.warning(f"{q['error']}: no comet position or motion from Horizons")
                else:
                    write_json(out / "ephemeris.json", {
                        "designation": des, "target": q["target"], "source": q["source"], "center": q["center"],
                        "site": site, "rows": [{**r, "time": r["time"].isoformat()} for r in q["rows"]]})
                    row = _ephem.at(q["rows"], t_ref)
                    mo = _ephem.motion(row)
                    target = q["target"]
                    out_d.update(designation=des, target=q["target"], utc_reference=t_ref.isoformat(),
                                 center=q["center"], ra_deg=row["ra"], dec_deg=row["dec"],
                                 magnitude=row.get("tmag"), r_au=row.get("r"), delta_au=row.get("delta"),
                                 sky_motion_arcsec_min=mo["speed_arcsec_min"], motion_pa_deg=mo["pa_deg"],
                                 antisolar_pa_deg=row.get("psang"), neg_velocity_pa_deg=row.get("psamv"))
                    rep.info(f"{q['target']}: {mo['speed_arcsec_min']:.2f}\"/min towards PA {mo['pa_deg']:.0f} deg, "
                             f"{row.get('delta', float('nan')):.3f} au from Earth, "
                             f"magnitude {row.get('tmag', float('nan')):.1f}")
    return mo, row, target


def _plate_solve(cal_dir, expected, group, library, out, pre_solve, ref, rep, row, settings):
    """The reference frame plate-solved (ASTAP), if it can be."""
    # ---- plate solve
    wcs, ps_msg, shape = None, "off", None
    try:
        if pre_solve is not None:                      # solved already (per-frame sky checks)
            wcs, ps_msg, shape = pre_solve[0], "solved", pre_solve[1]
        else:
            wcs, ps_msg, shape = plate_solve(settings, ref, group, cal_dir, out, library, rep, expected,
                                             row["ra"] if row else None, row["dec"] if row else None)
    except Exception as e:  # noqa: BLE001
        ps_msg = f"plate solve failed ({e})"
        rep.warning(ps_msg)
    return ps_msg, shape, wcs


def sky_geometry(settings, session, meta, ref, tmin, t0, motion, good, out, library, rep,
                 cal_dir=None, comet_xy=None, pre_solve=None) -> dict:
    """Horizons ephemeris and (with ASTAP) a plate solve; from them, or from the comet's measured
    motion: the image scale and where north is."""
    from astrocore import readers
    es = settings["ephemeris"]
    site, out_note_clock = site_and_clock(settings, ref, rep)
    from . import gearcheck
    co = gearcheck.read(out)          # the night's gear (gear.json, from the shared gear file)
    pu, focal = co.get("pixel_um"), co.get("focal_mm") or 0.0
    co["mirrored"] = bool(co.get("mirrored"))
    if not pu and readers.frame_format(ref) == "fits":
        try:
            hdr, _ = readers.read_fits_header(Path(ref))
            pu = float(hdr["XPIXSZ"]) if hdr.get("XPIXSZ") else None
        except (OSError, ValueError, KeyError):
            pu = None
    expected = 206.265 * pu / focal if pu and focal else None
    out_d = {"expected_scale_arcsec_px": expected, "pixel_um": pu, "focal_mm": focal or None,
             "clock": out_note_clock, "gear_setup": co.get("setup")}
    group = meta[ref].get("group")

    mo, row, target = _ephemeris(es, good, library, out, out_d, ref, rep, session, settings, site, t0, tmin)

    ps_msg, shape, wcs = _plate_solve(cal_dir, expected, group, library, out, pre_solve, ref, rep, row, settings)
    out_d["plate_solve"] = ps_msg
    if wcs is not None:
        h, w_ = shape
        centre = np.array([w_ / 2.0, h / 2.0])
        rd = wcs.pix2world(centre)[0]
        out_d["wcs"] = wcs.as_dict()
        out_d.update(solved_scale_arcsec_px=wcs.scale_arcsec, field_centre_ra_deg=float(rd[0]),
                     field_centre_dec_deg=float(rd[1]))
        msg = (f"plate solved: centre RA {rd[0] / 15:.4f} h, Dec {rd[1]:+.3f} deg, {wcs.scale_arcsec:.3f}\"/px"
               f"{', mirrored' if wcs.mirrored else ''}")
        if expected and abs(wcs.scale_arcsec / expected - 1) > 0.1:
            msg += (f"; {focal:.0f} mm and {pu} um pixels would give {expected:.3f}\"/px: the effective focal "
                    f"length is about {206.265 * pu / wcs.scale_arcsec:.0f} mm")
        rep.info(msg)
        if co["mirrored"] != wcs.mirrored:
            rep.info(f"the plate solve says the image is {'' if wcs.mirrored else 'not '}mirrored "
                     "(the gear setup's mirroring is overridden)")
        if row is not None and comet_xy is not None:
            pred = wcs.world2pix([row["ra"], row["dec"]])[0]
            off = float(np.hypot(*(pred - np.asarray(comet_xy)))) * wcs.scale_arcsec / 60
            out_d.update(comet_predicted_px=[float(pred[0]), float(pred[1])], comet_offset_arcmin=off)
            inside = 0 <= pred[0] < w_ and 0 <= pred[1] < h
            lim = float(settings.get("platesolve", {}).get("max_offset_arcmin", 3))
            if not inside:
                msg = (f"{target} should be at pixel ({pred[0]:.0f}, {pred[1]:.0f}), outside this frame "
                       f"({off:.1f}' from the bright object that was tracked): the comet is not in the field")
                out_d["warning"] = msg
                rep.warning(msg)
            elif off > lim:
                msg = (f"the tracked object is {off:.1f}' from where {target} should be (pixel "
                       f"{pred[0]:.0f}, {pred[1]:.0f}): it is probably not the comet. Check the camera clock "
                       "(site.timezone, site.clock_offset_s) if the comet is faint near that spot")
                out_d["warning"] = msg
                rep.warning(msg)
            else:
                rep.info(f"{target} is where the ephemeris puts it ({off * 60:.0f}\" off)")
        north = wcs.north_deg(comet_xy if comet_xy is not None else centre)
        _orient(out_d, north, wcs.mirrored, row)
        out_d["orientation_from"] = "plate solve"
        if motion and motion["span_min"] >= 5 and mo is not None and motion["speed_px_min"] > 0:
            out_d["measured_scale_arcsec_px"] = mo["speed_arcsec_min"] / motion["speed_px_min"]
        else:
            out_d["measured_scale_arcsec_px"] = wcs.scale_arcsec
        return out_d

    if row is None:
        if es["enabled"] and "ephemeris" in out_d:
            rep.info("no scale or orientation: the chart is left out")
        return out_d
    if expected and motion and motion["span_min"] >= 5:
        pred = mo["speed_arcsec_min"] / expected
        out_d["predicted_px_min"] = pred
        if pred * motion["span_min"] >= 10 and motion["speed_px_min"] < 0.25 * pred:
            msg = (f"the bright object moves {motion['speed_px_min']:.2f} px/min against the stars, but "
                   f"{target} should move {pred:.1f} px/min at {expected:.2f}\"/px: these frames may show a "
                   "bright star or planet, not the comet (or the gear setup's focal length is wrong)")
            out_d["warning"] = msg
            rep.warning(msg)
    if motion and motion["speed_px_min"] > 0 and motion["span_min"] >= 5:
        scale = mo["speed_arcsec_min"] / motion["speed_px_min"]
        mirrored = co["mirrored"]
        # angles counter-clockwise from +x on the displayed image; east is 90 deg counter-clockwise
        # from north (clockwise if the optics mirror the image)
        sgn = -1.0 if mirrored else 1.0
        north = (motion["direction_deg"] - sgn * mo["pa_deg"]) % 360
        out_d["measured_scale_arcsec_px"] = scale
        _orient(out_d, north, mirrored, row)
        out_d["orientation_from"] = "comet motion"
        msg = f"image scale from the comet's motion: {scale:.3f}\"/px"
        if expected:
            msg += f" (expected {expected:.3f}\"/px from {pu} um pixels at {focal:.0f} mm)"
            if abs(scale / expected - 1) > 0.15:
                rep.warning(msg + ": more than 15% off. Check the gear setup, the camera clock "
                            "(site.timezone, site.clock_offset_s) or the star alignment (track.jpg)")
                msg = ""
        if msg:
            rep.info(msg)
    else:
        out_d["note"] = "the comet's motion could not be measured: no scale or orientation"
    return out_d
