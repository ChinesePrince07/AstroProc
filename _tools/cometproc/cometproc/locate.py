"""Stage 3: find the comet and the stars in every calibrated light, and work out how
each frame maps onto a reference frame twice: once following the stars, once
following the comet.

1. Measure (worker processes): each light is calibrated in memory (deepskyproc's
   calibrator: dark fitted to the frame, flat, hot pixels). On a half-resolution
   image the comet's centre is refined (seeded by the inventory), its saturated
   core and radial profile measured, and stars are detected away from the coma.
2. Star alignment: each frame's stars are matched to the reference frame's
   (triangle patterns; with few stars, a phase correlation of the star
   positions, then the nearest stars). Frames that can't be matched are tried
   against frames close in time and chained.
3. Comet path: the comet's position against the stars (each frame's comet
   mapped through its star alignment) is fitted with a smooth curve in time.
   A frame whose comet lies off the path had a wrong star alignment; it, and
   every frame without one (the stars it shares with the reference were too
   few, e.g. after re-centring the comet), gets its alignment from the path:
   the comet is put where the path says it was, then the frame's stars are
   matched again near where they should be.
4. Comet alignment: the star alignment, shifted so the comet's centre lands on
   the reference frame's comet (stack.align_on: each frame's measured centre or
   the fitted path).
5. Brightness: frames are scaled to the reference by the comet's coma in a ring
   outside the saturated core of every frame (a steady source, so this follows
   exposure time, cloud and haze); weights 1/noise^2.
6. Scale and orientation: with JPL Horizons (ephemeris.enabled), the measured
   motion (pixels per minute) and Horizons' motion (arcsec per minute, direction)
   give the image scale and where north is, so the finished pictures can show
   north, east, the comet's motion and the direction of the Sun. With ASTAP installed, a plate
   solve of the reference frame gives them directly and checks the comet is where it should be.

Outputs: locate.json (per frame: both transforms, brightness scale, weight,
comet position, method, trails), track.csv, track.jpg (the comet's path on the reference
frame), trails.jpg (the frames that carried satellite or plane trails, each drawn in red; only
when there are some), ephemeris.json.

Where the code is: measure.py (step 1, in worker processes), night.py (steps 2-5: Night, one
method per step), trackout.py (track.csv, track.jpg), register.py (star matching, the path fit),
skygeom.py and skycheck.py (Horizons, ASTAP). This module runs them in order.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from astrocore.events import clean, write_json

from .inventory import read_comets
from .measure import measure_all, measure_frame  # noqa: F401  (measure_frame: its old home, kept importable)
from .night import Alignment, Night  # noqa: F401
from .skygeom import sky_geometry
from .trackout import track_image, write_track_csv


def _read_manifest(out: Path) -> list[dict]:
    with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def locate_trails(frames: list[dict], res: dict, ss: dict, out: Path, rep) -> dict:
    """Satellite and plane trails found while measuring (astrocore.trails): streaks repeated in several
    frames (on the sky through the star alignment, or on the sensor) dropped as features, the rest
    reported, drawn in trails.jpg, and left for the stack stage to mask (stack.trails)."""
    from astrocore import stack as _dstack
    from astrocore import trails as _trails
    if _dstack.trail_options(ss) is None:
        return _trails.summary(frames, "off")
    fixed = _trails.drop_fixed(frames, "m_star")
    sheet = _trails.contact_sheet(
        [{"name": Path(f["path"]).name, "thumb": res[f["path"]].get("trail_thumb"),
          "f": res[f["path"]].get("trail_f", 1), "trails": f.get("trails")} for f in frames], out / "trails.jpg")
    s = _trails.summary(frames, _dstack.trail_mode(ss), None, fixed, sheet)
    if s["frames_with_trails"]:
        rep.info(f"{s['frames_with_trails']} of {len(frames)} frames carried satellite or plane trails"
                 + (f" ({s['trails']} trails)" if s["trails"] != s["frames_with_trails"] else "")
                 + ("; masked in both stacks" if s["mode"] == "mask" else "; left to the stacks' clipping"))
    else:
        rep.info(_trails.message("locate", s).split(": ", 1)[1])
    return s


def run_locate(out: Path, cal_dir: Path, settings: dict, reporter, session=None, library: Path | None = None) -> dict:
    rep = reporter
    ls, ss = settings["locate"], settings["stack"]
    rows = [r for r in _read_manifest(out) if r.get("cls") == "light"]
    comets = read_comets(out / "comet.csv")
    if not rows:
        return {"status": "no_lights"}

    # 1. measure
    res = measure_all(rows, comets, cal_dir, ls, ss, rep)
    meta = {r["path"]: r for r in rows}
    good = [p for p in res if res[p]["ok"]]
    failed = {p: res[p]["error"] for p in res if not res[p]["ok"]}
    for p, e in failed.items():
        rep.warning(f"{Path(p).name}: left out ({e})")
    if len(good) < ss["min_frames"]:
        return {"status": "too_few_frames", "frames": len(good), "failed": failed}
    n = Night(res, meta, good, failed, settings, rep)

    # 2. star alignment: runs of frames, each run on its reference, runs joined into star systems,
    # the comet's system kept; then the sky checks
    batches, link = n.batches()
    systems = n.star_systems(n.batch_info(batches, link))
    main_s = n.comet_system(systems)
    if n.too_few():
        return n.too_few()
    al = n.alignment(main_s)
    sc, sky_pre, stop = n.sky_checks(al, settings, session, cal_dir, out, library)
    if stop:
        return stop

    # 3. the comet's path; 4/5. transforms, brightness, weights
    track, resid, rot_fit, have = n.comet_path(al)
    br = n.brightness(al.ref)
    frames = n.frame_list(al, track, resid, rot_fit, br, comets, n.frame_scales(al))
    motion = n.motion(al, track, have)
    trails = locate_trails(frames, res, ss, out, rep)

    # 6. scale and orientation
    ref = al.ref
    sky = sky_geometry(settings, session, meta, ref, n.tmin, n.t0, motion, n.good, out, library, rep,
                       cal_dir=cal_dir, comet_xy=2 * n.nuc[ref] + 0.5, pre_solve=sky_pre)
    if sc is not None and sc["tried"]:
        sky["sky_checks"] = {"status": sc["status"], "dropped": len(sc["drop"]), "remeasured": len(sc["remeasured"]),
                             "aligned_on_sky": len(sc["sky_m"]), "clock_offset_min": sc["clock_offset_min"]}

    notes = n.notes
    summary = {
        "status": "ok", "reference": ref, "reference_time": meta[ref]["timestamp"],
        "frames": len(frames), "left_out": n.failed,
        "by_method": {m_: sum(1 for f in frames if f["method"].split(" (")[0] == m_)
                      for m_ in ("reference", "stars", "path", "comet only")},
        "star_stack": track is not None, "sensor_artifacts_dropped": n.n_art,
        "star_systems": [{"first": Path(sd["frames"][0]).name, "last": Path(sd["frames"][-1]).name,
                          "frames": len(sd["frames"]), "runs": len(sd["batches"]), "span_min": round(sd["span"], 1),
                          "speed_px_min": sd["speed"], "rms_px": sd["rms"], "comet": sd is main_s,
                          "not_comet": bool(sd.get("not_comet"))} for sd in systems],
        "stars_per_frame_median": float(np.median([n.st[p]["count"] for p in n.good])),
        "ring_px": br["ring_px"], "transparency_median": br["t_med"], "comet": br["comet"],
        "motion": motion, "sky": sky, "notes": notes, "trails": trails,
        "track": {"coef_x": track[0].tolist(), "coef_y": track[1].tolist(), "t0": n.t0.isoformat()} if track else None,
    }
    write_json(out / "locate.json", {**summary, "frame_list": frames})
    write_track_csv(out / "track.csv", frames)
    img = None
    try:
        img = track_image(out / "track.jpg", ref, meta[ref]["group"], cal_dir, frames, track, n.tmin, sky)
    except Exception as e:  # noqa: BLE001
        notes.append(f"track.jpg not drawn ({e})")
    summary["outputs"] = {"locate": str(out / "locate.json"), "track_csv": str(out / "track.csv"),
                          "track_image": img, "trails_image": trails.get("contact_sheet")}
    return clean(summary)
