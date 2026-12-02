"""Stage 1: sort and grade one night's frames, plan their calibration.

As deepskyproc's inventory (same manifest.csv, calibration_plan.csv and
calibration library, so its calibrate stage builds the masters), with two
differences for comets:

* A frame is a light when it shows the comet, however few stars it has (at
  long focal lengths a comet field may hold only a handful).
* Grading uses the comet itself: its central condensation's size and
  elongation (trailing from tracking errors or wind smears the comet and the
  stars alike), its brightness (cloud, haze) and the sky (twilight, Moon),
  each against the frame's light group (same optics, ISO and exposure).

comet.csv records each frame's comet measurement (full-resolution pixels).
"""
from __future__ import annotations

import csv
import math
import os
import statistics
from pathlib import Path

import numpy as np

from astrocore import calib_library as CL
from astrocore import frames as _frames
from astrocore import inventory as _inv
from astrocore.events import clean, write_json
from astrocore.frames import Frame

from . import comet as _comet

COMET_FIELDS = ["path", "found", "stars_ok", "star_like", "x", "y", "snr", "peak_snr", "r_half", "r_coma", "fwhm",
                "elong", "angle", "flux", "sat_px", "slope", "halo_r_g", "halo_b_g", "candidates"]


def measure_file(path_str: str, jpeg_pair: str, star_sigma: float, sat_level: float, split_hour: int,
                 telescope_label: str, star_slope: float = _comet.STAR_SLOPE) -> tuple[dict, np.ndarray | None, dict]:
    """deepskyproc's frame measurement plus the comet (one read of the raw file)."""
    fr = Frame(path=path_str, jpeg_pair=jpeg_pair)
    small = None
    cm = {"path": path_str, "found": False, "stars_ok": True, "star_like": False}
    try:
        for k, v in _frames.read_exif(Path(path_str)).items():
            setattr(fr, k, v)
    except Exception as e:  # noqa: BLE001
        fr.add_note(f"EXIF read failed: {e}")
    fr.night = _frames.night_of(fr.timestamp, split_hour)
    fr.optics = _frames.optics_label(fr.focal_mm, telescope_label)
    try:
        mosaic, meta = _frames.read_mosaic(Path(path_str))
        fr.height, fr.width = mosaic.shape
        fr.black, fr.clip = float(np.mean(meta["black"])), float(meta["clip"])
        metrics, small = _frames.analyze(mosaic, meta, star_sigma, sat_level)
        for k, v in metrics.items():
            setattr(fr, k, v)
        black = float(np.mean(meta["black"]))
        rgb = _frames.superpixel(mosaic, meta["cfa"]) - black
        lum = rgb.mean(axis=2)
        level = _frames.cell_max(mosaic)
        sat = level >= black + sat_level * (meta["clip"] - black)
        r = _comet.detect(lum, sat=sat, rgb=rgb, star_slope=star_slope)
        if r.get("found"):
            near = _comet.comet_mask(level.shape, r["x"], r["y"], r["r_coma"])
            hal = r.get("halo_rgb") or [float("nan")] * 3
            cm.update(found=True, x=2 * r["x"] + 0.5, y=2 * r["y"] + 0.5, snr=r["snr"], peak_snr=r["peak_snr"],
                      r_half=2 * r["r_half"], r_coma=2 * r["r_coma"], fwhm=2 * r["fwhm"], elong=r["elong"],
                      angle=r["angle"], flux=r["flux"], slope=r["slope"], star_like=r["star_like"],
                      halo_r_g=hal[0], halo_b_g=hal[2], candidates=len(r.get("candidates", [])),
                      sat_px=int(np.count_nonzero(sat[near])))
    except Exception as e:  # noqa: BLE001
        fr.auto_class = fr.cls = "error"
        fr.add_note(f"raw read failed: {e}")
    return fr.__dict__.copy(), small, cm


def classify(fr: Frame, cm: dict, inv: dict) -> str:
    """A frame showing the comet is a light; otherwise deepskyproc's rules (stars, flats, darks)."""
    if cm.get("found") and cm.get("snr", 0) >= inv["comet_min_snr"] and cm.get("peak_snr", 0) >= inv["comet_min_snr"]:
        # a bright object that fades like a star's glare, with nothing comet-like beside it: the
        # comet is probably not in this frame (a bright star or planet used for aiming or focusing)
        return "reject" if cm.get("star_like") else "light"
    return _inv.classify_single(fr, inv)


def grade(groups: dict[str, list[Frame]], comets: dict[str, dict], inv: dict) -> dict:
    """Mark poor lights as 'reject', relative to their light group; score the rest (1 = best)."""
    medians = {}
    for name, fs in groups.items():
        good = [f for f in fs if f.auto_class == "light"]
        if not good:
            continue

        def med(vals):
            v = [x for x in vals if x is not None and math.isfinite(x)]
            return statistics.median(v) if v else float("nan")
        cs = {f.path: comets.get(f.path, {}) for f in good}
        m = {"fwhm": med(cs[f.path].get("fwhm", float("nan")) for f in good),
             "elong": med(cs[f.path].get("elong", float("nan")) for f in good),
             "flux": med(cs[f.path].get("flux", float("nan")) for f in good),
             "sky": med(f.sky for f in good), "stars": med(f.stars for f in good),
             "star_elong": med(f.elong for f in good if f.stars >= 5)}
        medians[name] = m
        relative = len(good) >= 3
        for f in good:
            c = cs[f.path]
            why = []
            if not c.get("found"):
                why.append("comet not found")
            else:
                el, fw, fl = c.get("elong", float("nan")), c.get("fwhm", float("nan")), c.get("flux", float("nan"))
                lim = max(inv["reject_nucleus_elongation"], inv["reject_nucleus_elongation_ratio"] * m["elong"]) \
                    if relative and math.isfinite(m["elong"]) else inv["reject_nucleus_elongation"]
                if math.isfinite(el) and el > lim:
                    why.append(f"comet trailed (elongation {el:.2f}, limit {lim:.2f}: tracking/wind?)")
                if relative and math.isfinite(fw) and math.isfinite(m["fwhm"]) and \
                        fw > inv["reject_nucleus_fwhm_ratio"] * m["fwhm"]:
                    why.append(f"comet soft ({fw:.1f} vs {m['fwhm']:.1f} px)")
                if relative and math.isfinite(fl) and m["flux"] > 0 and fl < inv["reject_comet_flux_ratio"] * m["flux"]:
                    why.append(f"comet faint ({fl / m['flux']:.2f}x median: cloud/haze?)")
            if relative and m["sky"] > 0 and f.sky > inv["reject_background_ratio"] * m["sky"]:
                why.append(f"bright sky ({f.sky / m['sky']:.1f}x median)")
            # stars: only relative to the group (with hand guiding every frame's stars may trail a little)
            if relative and math.isfinite(f.elong) and f.stars >= 5 and math.isfinite(m["star_elong"]):
                lim_s = max(inv["reject_elongation"], inv["reject_elongation_ratio"] * m["star_elong"])
                if f.elong > lim_s:
                    # a big or saturated coma hardly shows a few pixels of trailing, the stars do: the
                    # frame still serves the comet stack, but stays out of the star stack
                    c["stars_ok"] = False
                    f.add_note(f"stars trailed ({f.elong:.2f}, limit {lim_s:.2f}): comet stack only")
            f.quality = "; ".join(why) if why else "ok"
            if why:
                f.auto_class = "reject"
        ok = [f for f in good if f.auto_class == "light"]
        if len(ok) >= 2:
            def ranks(key, reverse):
                order = sorted(ok, key=key, reverse=reverse)  # noqa: B023 (used in this iteration)
                return {id(f): i / (len(order) - 1) for i, f in enumerate(order)}
            r1 = ranks(lambda f: comets[f.path].get("fwhm", 1e9) if math.isfinite(comets[f.path].get("fwhm", 1e9))
                       else 1e9, True)
            r2 = ranks(lambda f: comets[f.path].get("elong", 9) if math.isfinite(comets[f.path].get("elong", 9))
                       else 9, True)
            r3 = ranks(lambda f: comets[f.path].get("flux", 0) if math.isfinite(comets[f.path].get("flux", 0))
                       else 0, False)
            for f in ok:
                f.score = round((r1[id(f)] + r2[id(f)] + r3[id(f)]) / 3, 3)
    return medians


def write_comets(rows: dict[str, dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COMET_FIELDS, extrasaction="ignore")
        w.writeheader()
        for p in sorted(rows):
            row = dict(rows[p])
            for k, v in row.items():
                if isinstance(v, float):
                    row[k] = "" if not math.isfinite(v) else f"{v:.6g}"
            w.writerow(row)


def read_comets(path: Path) -> dict[str, dict]:
    out = {}
    if not path.exists():
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            d = {"path": r["path"], "found": r.get("found") == "True", "stars_ok": r.get("stars_ok") != "False",
                 "star_like": r.get("star_like") == "True"}
            for k in COMET_FIELDS[4:]:
                try:
                    d[k] = float(r[k])
                except (TypeError, ValueError, KeyError):
                    d[k] = float("nan")
            out[r["path"]] = d
    return out


def run_inventory(session, out: Path, settings: dict, dsk_settings: dict, library_sets: list[CL.CalSet],
                  reporter=None) -> dict:
    """astrocore's inventory steps (as deepskyproc's) with the comet's own measurement, classes and
    grading, and comet.csv."""
    rep = reporter
    gen, inv = settings["general"], settings["inventory"]
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.csv"

    files = _inv.pair_jpegs(session)
    rep.info(f"{len(files)} raw files")
    if not files:
        return {"status": "no_raw_files", "source": str(session.target)}

    from astrocore import resources
    try:
        from astrocore import frames as _F
        px = int(np.prod(_F.read_mosaic(Path(files[0][0]))[0].shape))
    except Exception:  # noqa: BLE001
        px = 24_000_000
    workers = resources.plan("inventory", px, gen["workers"], cap=max(1, (os.cpu_count() or 2) - 1),
                             reporter=rep, what="inventory")
    sat = settings["stack"]["saturation_level"]
    frames: list[Frame] = []
    smalls: dict[str, np.ndarray] = {}
    comets: dict[str, dict] = {}
    for d, small, cm in _inv.measure_all(files, measure_file, (inv["star_sigma"], sat, gen["night_split_hour"],
                                                               gen["telescope_label"], inv["star_slope"]), workers, rep):
        fr = Frame(**d)
        frames.append(fr)
        comets[fr.path] = cm
        if small is not None:
            smalls[fr.path] = small.astype(np.float32)

    for fr in frames:
        if fr.auto_class == "error":
            continue
        fr.auto_class = classify(fr, comets[fr.path], inv)
        _inv.class_hint(fr, session, inv)
        c = comets[fr.path]
        if fr.auto_class == "reject" and c.get("star_like"):
            fr.quality = (f"no comet-like object: the brightest one fades like a star's glare (profile slope "
                          f"{c['slope']:.1f}, a coma is about -1); a bright star or planet?")
        if fr.auto_class == "light" and c.get("found") and c.get("sat_px", 0) > 0:
            fr.add_note(f"comet centre saturated ({c['sat_px']} px)")
    frames.sort(key=lambda f: (f.timestamp or "9999", f.path))
    _inv.temporal_pass(frames)
    _inv.reject_lit_darks(frames, inv["dark_max_lit_adu"])

    groups = _inv.assign_light_groups(frames, inv["exposure_tolerance"])
    medians = grade(groups, comets, inv)
    overrides, groups = _inv.hand_classes(frames, manifest_path, groups, inv["exposure_tolerance"])

    sets = CL.session_sets(frames, session.night) + list(library_sets)
    plan = _inv.plan_calibration(groups, sets, session.night, dsk_settings, smalls, out, rep,
                                 hand_flat_alternatives=False)
    check, warnings = _inv.plan_warnings(plan, sets, session.night)
    n_starlike = sum(1 for f in frames if comets[f.path].get("star_like") and f.cls != "light")
    if n_starlike:
        warnings.append(f"{n_starlike} frame(s) show no comet-like object: their brightest object fades like a "
                        "star's glare (a bright star or planet in the field?). They are set to reject; if the comet "
                        "is there after all, set cls to light in manifest.csv, or raise inventory.star_slope")
    n_light = sum(f.cls == "light" for f in frames)
    if n_light == 0:
        warnings.append("no frames with the comet found; check the contact sheets and set classes by hand")
    n_sat = sum(1 for f in frames if f.cls == "light" and comets[f.path].get("sat_px", 0) > 0)
    if n_sat:
        warnings.append(f"the comet's centre is saturated in {n_sat} of {n_light} lights; shorter exposures "
                        "fill it in when stacked (saturated pixels are left out of each frame)")

    sheets = _inv.write_records(frames, plan, sets, library_sets, smalls, out, manifest_path, inv)
    write_comets(comets, out / "comet.csv")

    light_groups = []
    for name, fs in sorted(groups.items()):
        lights = [f for f in fs if f.cls == "light"]
        m = medians.get(name, {})
        light_groups.append({
            "group": name, "light": len(lights), "reject": sum(f.cls == "reject" for f in fs),
            "exposure_total_s": round(sum(f.exposure_s for f in lights if math.isfinite(f.exposure_s)), 1),
            "comet_fwhm_px": _inv._r(m.get("fwhm")), "comet_elongation": _inv._r(m.get("elong")),
            "stars": _inv._r(m.get("stars")), "stacked": len(lights) > 0})
    summary = {
        "status": "ok", "source": str(session.target), "night": session.night,
        "raw_files": len(files), **_inv.counts_and_span(frames),
        "hand_overrides": len(overrides),
        "time_span": _inv.time_span(frames),
        "light_groups": light_groups,
        "calibration_plan": _inv.plan_summary(plan),
        "calibration_check": check,
        "warnings": warnings,
        "outputs": {"manifest": str(manifest_path), "comet": str(out / "comet.csv"),
                    "summary": str(out / "summary.json"),
                    "calibration_plan": str(out / "calibration_plan.csv"), "contact_sheets": sheets},
    }
    write_json(out / "summary.json", summary)
    return clean(summary)


def print_summary(s: dict, file=None) -> None:
    import sys
    file = file or sys.stderr
    if s.get("status") != "ok":
        print(f"Nothing to do: {s.get('status')}", file=file)
        return
    p = lambda *a: print(*a, file=file)  # noqa: E731
    p("")
    p("Frames by class: " + ", ".join(f"{k} {v}" for k, v in s["counts"].items()))
    p("Light groups:")
    for g in s["light_groups"]:
        p(f"  {g['group']:28s} {g['light']:4d} used, {g['reject']:3d} rejected, "
          f"{g['exposure_total_s'] / 60:6.1f} min, comet centre {g['comet_fwhm_px']} px, "
          f"elongation {g['comet_elongation']}, {g['stars']} stars")
    p("Calibration:")
    for r in s["calibration_plan"]:
        p(f"  {r['group']}: bias {r['bias']}; dark {r['dark']}"
          + (f" (scaled x{r['dark_scale']})" if r["dark_scale"] else "") + f"; flat {r['flat']}")
    for f in s.get("calibration_check", []):
        if f.get("level") == "info":
            p(f"  check: {f['message']}")
    for w in s["warnings"]:
        p(f"WARNING: {w}")
    p(f"\nManifest: {s['outputs']['manifest']}")
    if s["outputs"]["contact_sheets"]:
        p(f"Contact sheets: {Path(s['outputs']['contact_sheets'][0]).parent}")
