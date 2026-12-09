"""Orchestration: the scan and process stages, one capture end-to-end, the gallery.

Events follow the shared astro-pipeline format (see events.py). Each capture is a "session":
session_start -> stage_start(process) -> progress ... -> stage_done -> capture_done -> session_done.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import traceback
import uuid
from pathlib import Path

import numpy as np

from . import __version__
from . import calibration as calib
from astrocore.lucky import flats as lflats
from . import catalog as catmod
from . import combine, combine_scales, derotate, gearcheck, post, reference, report, runs, stack
from astrocore.lucky import disctool as D
from astrocore.lucky import sources
from .config import non_defaults, planet_profile
from .events import TOOL, Reporter, write_json
from astrocore.lucky.imgutil import to_uint16, to_uint8

IMAGE_FILES = ("final.png", "preview.jpg", "quality.png", "timelapse.gif")
NOISE_FILE = "noise_linear.tif"
GEAR_HELD = "gear_check"          # status of a capture held back by the gear check (nothing written)
PAUSE_FILE = "gear_pause.json"    # the captures a gear pause held back (resume with --gear-confirmed)


def horizons_cache(cfg):
    return catmod.out_root_of(cfg) / "_calibration" / "planetproc" / "horizons"


def _cfg_for_capture(cfg, info):
    """Adjust post-processing for problem captures (e.g. overexposed phone video)."""
    import copy
    c = copy.deepcopy(cfg)
    warnings = []
    sat = info.get("median_saturated_fraction", 0)
    if sat > 0.05:
        warnings.append(f"overexposed: {sat:.0%} of the disc is clipped; detail there cannot be recovered")
        c["post"]["sharpen_strength"] = min(c["post"]["sharpen_strength"], 0.35)
    return c, warnings


def process_capture(rec, cfg, calibration=(), prog=None, keep_work=False, out=None, prev=None, reused=None,
                    gear=None, horizons_dir=None, combine_dir=None):
    """Process one capture into the run folder `out` (planned by the caller; never an older result).

    `combine_dir`: the capture may be combined with others of the same night (combine.py), so its
    extracted frames are kept there (not deleted) and result["_combine"] says how to find them.

    `gear` is the capture's gear record (gearcheck.check_capture). After the frames are extracted the
    planet's disc is measured against it; when they disagree and the gear isn't confirmed the capture
    is held back: nothing is written and the status is GEAR_HELD."""
    prog = prog or Reporter(quiet=True)
    t0 = time.time()
    out = Path(out or rec["output"])
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "gain", "exposure_ms", "files")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=str(runs.base_of(out)),
                  previous=str(prev) if prev else None, warnings=[])
    if gear is not None:
        gear = dict(gear, mismatches=list(gear.get("mismatches") or []))
        result["gear"] = gear
    reused = dict(reused or {})
    work = Path(combine_dir) if combine_dir else \
        Path(cfg["general"].get("work_dir") or tempfile.gettempdir()) / f"planetproc_{uuid.uuid4().hex[:10]}"
    prog.log(f"[{rec['planet']}] {rec['id']}  ({rec.get('n_frames')} frames, {rec.get('camera')})")
    src = None
    fs = None
    try:
        files = rec["files"]
        src = sources.open_source(files if len(files) > 1 else files[0], bayer_hint=rec.get("bayer"))
        if src.bayer is None and src.channels == 1 and rec.get("bayer"):
            src.bayer = rec["bayer"]
        # ---- calibration
        master = hot = None
        mrec, mkind = calib.find_master(rec, calibration, cfg)
        cal_dir = catmod.out_root_of(cfg) / "_calibration"
        if mrec:
            master = calib.build_master(mrec, cal_dir, cfg["calibration"]["max_dark_frames"], prog.log)
            reused["calibration"] = str(cal_dir)
            if master.shape != (src.height, src.width):
                master = None
            else:
                hot = calib.hot_pixel_map(master, src.bayer, cfg["calibration"]["hot_pixel_sigma"])
                result["calibration"] = {"type": mkind, "file": mrec["relpath"], "hot_pixels": int(hot.sum())}
        if master is None and src.channels == 1 and src.kind in ("ser", "avi_raw"):
            med = calib.median_of_frames(src, 25)
            hot = calib.hot_pixel_map(med, src.bayer, cfg["calibration"]["hot_pixel_sigma"] + 2)
            result["calibration"] = {"type": "hot-pixel map from lights", "hot_pixels": int(hot.sum())}
        flat = None
        if cfg["calibration"]["use_flats"] and src.kind in calib.RAW_KINDS:
            mt = lflats.match(rec, calibration, float(cfg["calibration"]["flat_max_days"]))
            if mt is not None:
                try:
                    flat, frep = calib.build_flat(mt, cal_dir, src.bayer, 0.0,
                                                  cfg["calibration"]["max_dark_frames"], prog.log)
                    if flat.shape[:2] != (src.height, src.width):
                        flat = None
                    else:
                        result["flat"] = frep
                        reused["calibration"] = str(cal_dir)
                        if mt.get("note"):
                            prog.log(f"    flat: {mt['note']}")
                        frep["check"] = lflats.check(flat, mt, src.bayer)      # its dust and age
                        for f in frep["check"]:
                            if f["level"] == "warning":
                                result["warnings"].append(f"flat: {f['message']}")
                except Exception as e:  # noqa: BLE001
                    prog.log(f"    the flat could not be used: {type(e).__name__}: {e}")
                    flat = None
        # ---- stage A
        fs, st = stack.extract(src, work, cfg, prog.log, prog.frames("extracting frames"))
        if fs is None:
            result.update(status=st["status"], reason=st.get("reason"))
            prog.log(f"    skipped: {st.get('reason')}")
            return _finish(result, out, t0, rec, cfg, reused)
        fs.master, fs.hot = master, hot
        if master is not None:
            fs.fpn = None              # the dark takes the sensor's pattern out of the frames already
        if flat is not None:
            lflats.attach(fs, flat)
        result["extract"] = fs.info
        # ---- gear check: the planet's measured size against the setup's image scale
        if gear is not None:
            try:
                msg = gearcheck.disc_check(gear, rec, gearcheck.reference_image(fs),
                                           fs.info.get("median_saturated_fraction", 0.0), horizons_dir,
                                           bool(cfg["general"].get("use_horizons", True)))
            except Exception as e:  # noqa: BLE001 - a failed measurement must not stop the capture
                gear["disc_check"] = f"skipped: {type(e).__name__}: {e}"
                msg = gearcheck.pending(gear, f"measuring the disc failed ({type(e).__name__}: {e})")
            if gear.get("scale_pick_note"):
                prog.log(f"    gear: {gear['scale_pick_note']}")
            if gear.get("measured_scale_arcsec_px"):
                prog.log(f"    disc {gear['measured']['px']:.0f} px ({gear['measured']['used']}) for "
                         f"{gear['planet_diameter_arcsec']:.1f}\" ({gear['ephemeris']}): "
                         f"{gear['measured_scale_arcsec_px']:.3f}\"/px"
                         + (f", effective focal length about {gear['implied_focal_mm']} mm"
                            if gear.get("implied_focal_mm") else ""))
            if msg:
                gear["mismatches"].append(msg)
                if not gear.get("confirmed"):
                    result.update(status=GEAR_HELD, reason=f"gear check: {msg}")
                    prog.log(f"    held back: {msg}")
                    return result
                result["warnings"].append(f"gear check (confirmed): {msg}")
        out.mkdir(parents=True, exist_ok=True)
        ccfg, warns = _cfg_for_capture(cfg, fs.info)
        result["warnings"] += warns
        backend = ccfg["stack"]["backend"]
        if backend == "autostakkert":
            result.update(_autostakkert_handoff(fs, rec, ccfg, out, prog))
            if result.get("status") != "ok":
                return _finish(result, out, t0, rec, cfg, reused)
            stacked, noise, scale, best, sres = result.pop("_image"), None, 1.0, None, None
        else:
            sres, sinfo = stack.stack(fs, ccfg, planet_profile(ccfg, rec["planet"]), prog.log,
                                      prog.frames("aligning and stacking"))
            if sres is None:
                result.update(status="failed", reason=sinfo.get("reason"))
                return _finish(result, out, t0, rec, cfg, reused)
            result["stack"] = sinfo
            result["session_health"] = capture_health(fs, out, rec, prog)
            stacked, noise, scale, best = sres["image"], sres["noise"], sres["scale"], sres["best_frame"]
            if sinfo["frames_contributing"] < 30:
                result["warnings"].append(f"only {sinfo['frames_contributing']} frames stacked; result will be noisy")
        # ---- outputs
        lossy = src.kind == "video" or any(str(f).lower().endswith((".jpg", ".jpeg")) for f in rec["files"])
        write_outputs(result, out, stacked, noise, scale, best, sres, gear, ccfg, rec["planet"], lossy, prog)
        result["capture_advice"] = capture_advice(fs, result, rec, out, prog)
        if combine_dir and sres is not None:
            stack.save_frameset(fs, work, None if fs.times is not None else _frame_times(rec, fs.n))
            result["_combine"] = {
                "work": str(work), "lossy": lossy, "diameter": fs.diameter,
                "saturated": fs.info.get("median_saturated_fraction", 0.0),
                "overexposed": str(result["post"].get("note") or "").startswith("overexposed"),
                "psf_sigma_native": (result["post"].get("psf_sigma_px") or 0) / max(scale, 1e-6),
                "frames": (fs.bayer, fs.channels, fs.max_value)}
        result["status"] = "ok"
        prog.log(f"    done in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - one bad capture must not stop the batch
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    finally:
        if src is not None:
            src.close()
        if fs is not None:
            D.release(fs)
            fs = None
        if not keep_work and not combine_dir and work.exists():
            shutil.rmtree(work, ignore_errors=True)
    return _finish(result, out, t0, rec, cfg, reused)


def write_outputs(result, out, stacked, noise, scale, best, sres, gear, ccfg, planet, lossy, prog):
    """The finished pictures of a stack (one capture's, or several combined): stack_linear.tif,
    noise_linear.tif, final.tif/.png, preview.jpg, quality.png; result["post"] gets the finish's report."""
    if gear and gear.get("mirrored"):
        # a star diagonal (or a setup marked mirrored) mirrors the image: flip it back
        stacked = np.ascontiguousarray(stacked[:, ::-1])
        noise = None if noise is None else np.ascontiguousarray(noise[:, ::-1])
        best = None if best is None else np.ascontiguousarray(best[:, ::-1])
        result["mirrored_corrected"] = True
    norm = float(np.percentile(stacked, 99.95)) or 1.0
    lin = np.clip(stacked / norm * 0.9, 0, 1)
    sources.imwrite(out / "stack_linear.tif", to_uint16(lin))
    if noise is not None:
        # the two half-stacks' difference (what the finish measures the noise from), in the same units
        # as stack_linear.tif; signed, so 32-bit float. `planetproc post` uses it to finish again later.
        sources.imwrite(out / NOISE_FILE, (noise / norm * 0.9).astype(np.float32))
    result["linear"] = {"stack": "stack_linear.tif", "noise": NOISE_FILE if noise is not None else None,
                        "scale": round(float(scale), 4), "lossy": bool(lossy)}
    optics = optics_of(gear, result.get("start_utc") or result.get("date"))
    final, prep = post.process(stacked, None if noise is None else noise.copy(),
                               planet_profile(ccfg, planet), ccfg, scale, prog.log, lossy=lossy, planet=planet,
                               optics=optics)
    result["post"] = prep
    sources.imwrite(out / "final.tif", to_uint16(final))
    sources.imwrite(out / "final.png", to_uint8(final))
    report.preview(best, stacked, final, out / "preview.jpg")
    if sres is not None:
        report.quality_plot(sres["quality"], sres["valid"], sres["used"], out / "quality.png")


def capture_health(fs, out, rec, prog) -> dict:
    """The capture's session health report (astrocore.health): cloud, lost frames, seeing changes and
    drift through the capture, in session_health.md/.json beside its results. Only reports."""
    return D.capture_health(SPEC, fs, out, rec, prog)


def capture_advice(fs, result, rec, out, prog) -> dict:
    """The capture's advice (astrocore.advisor): what to change next time (the f-ratio against
    the pixel size and the seeing, exposure, frames, the capture's length against the rotation
    limit), in capture_advice.md/.json beside its results. Only advice."""
    return D.capture_advice(SPEC, fs, result, rec, out, prog)


def _frame_times(rec, n):
    """Seconds (UTC) of each frame of a capture whose file has no frame times (a raw AVI): spread
    evenly over its duration from its start time. None when the start isn't known."""
    t0 = sources.parse_iso_utc(rec.get("start_utc"))
    if t0 is None or n < 1:
        return None
    dur = float(rec.get("duration_s") or 0)
    step = dur / max(n - 1, 1) if dur > 0 else 1.0 / float(rec.get("fps") or 30.0)
    return t0 + np.arange(n) * step


# what planetproc shares with the Sun and Moon tools' pipeline (astrocore.lucky.disctool): the
# planning, the gear checks, the pause file and the per-capture reports; the processing is its own
SPEC = D.DiscTool(tool=TOOL, version=__version__, body="planet", target="planet", non_defaults=non_defaults,
                  write_json=write_json, scale_from="the planet", frame_times=lambda rec, n: _frame_times(rec, n),
                  advice_target=lambda rec: str(rec.get("planet") or ""))


def _finish(result, out, t0, rec=None, cfg=None, reused=None):
    result["elapsed_s"] = round(time.time() - t0, 1)
    result.pop("_image", None)
    result["images"] = [str(Path(out) / f) for f in IMAGE_FILES if (Path(out) / f).exists()]
    write_json(Path(out) / "report.json", {k: v for k, v in result.items() if not k.startswith("_")})
    if rec is not None:
        extra = {"status": result.get("status"), "previous": result.get("previous"),
                 "settings": non_defaults(cfg) if cfg else {}}
        if result.get("gear") is not None:
            extra["gear"] = result["gear"]
        runs.write_session_info(out, rec, TOOL, __version__, ["process"], reused, extra)
    return result


def _autostakkert_handoff(fs, rec, cfg, out, prog):
    """Write a PIPP-style centred, calibrated, quality-sorted SER for AutoStakkert and optionally launch it."""
    valid = np.nonzero(fs.ok & (fs.quality > 0))[0]
    order = valid[np.argsort(-fs.quality[valid])]
    keep = order[: max(cfg["stack"]["min_frames"], int(len(order) * cfg["stack"]["preselect_fraction"]))]

    def frames():
        for i in keep:
            a = stack.prepare(fs, i, as_cfa=True)
            yield np.clip(a * fs.max_value, 0, fs.max_value).astype(np.uint16 if fs.max_value > 255 else np.uint8)

    ser = out / "for_autostakkert" / (Path(rec["files"][0]).stem + "_planetproc.ser")
    _, n = sources.write_ser(ser, frames(), bayer=fs.bayer)
    prog.log(f"    wrote {n} centred frames (best first) for AutoStakkert: {ser}")
    res = {"autostakkert_input": str(ser)}
    exe = cfg["autostakkert"].get("exe")
    if exe and Path(exe).exists():
        subprocess.Popen([exe, str(ser)], cwd=str(ser.parent))
        res["autostakkert_launched"] = True
    wait = float(cfg["autostakkert"].get("wait_for_output_s") or 0)
    if wait > 0:
        t_end = time.time() + wait
        start = time.time()
        while time.time() < t_end:
            hits = [p for p in ser.parent.rglob("*.tif") if p.stat().st_mtime > start] + \
                   [p for p in ser.parent.rglob("*.png") if p.stat().st_mtime > start]
            if hits:
                time.sleep(2)
                img = sources._imread(max(hits, key=lambda p: p.stat().st_mtime))
                if img is not None:
                    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
                    if a.ndim == 3 and a.shape[2] == 4:
                        a = a[..., :3]
                    res.update(status="ok", _image=a, autostakkert_output=str(hits[0]))
                    return res
            time.sleep(5)
        res.update(status="waiting", reason="AutoStakkert output not found before timeout")
        return res
    res.update(status="handoff", reason="frames exported for AutoStakkert; run 'planetproc post' on its output")
    return res


# =========================================================================== stage: scan
def stage_scan(cfg, rep: Reporter, only=None):
    """Catalogue every capture and calibration file under the library (or only under `only`, a
    folder inside it: the rest of the catalogue is kept). Returns the catalogue."""
    out_root = catmod.out_root_of(cfg)
    rep.stage_start("scan", total=None, text=f"cataloguing captures under {only or cfg['general']['root']}")
    cat = catmod.scan(cfg, log=rep.say, progress=lambda d, t, m: rep.progress(d, t, m), only=only)
    if only is not None and (out_root / "catalog.json").exists():
        try:
            old = json.loads((out_root / "catalog.json").read_text(encoding="utf-8"))
            keep = [c for c in old.get("captures", [])
                    if not any(catmod.within(f, only) for f in c.get("files", []))]
            cat["captures"] = sorted(keep + cat["captures"], key=lambda c: c["id"])
            cat["ignored"] = [i for i in old.get("ignored", []) if not catmod.within(i["file"], only)] + cat["ignored"]
        except (OSError, ValueError, KeyError):
            pass
    catmod.apply_edits(cat, out_root, cfg["general"]["targets"])   # keep your catalog.csv edits
    path = catmod.save_catalog(cat, out_root, rep.warning)
    by_planet: dict = {}
    for c in cat["captures"]:
        by_planet[c["planet"]] = by_planet.get(c["planet"], 0) + 1
    done = sum(1 for c in cat["captures"] if c.get("results"))
    excluded = sum(1 for c in cat["captures"] if c.get("process") == "no")
    errors = [c for c in cat["captures"] if c.get("error")]
    rep.info(f"Found {len(cat['captures'])} captures {by_planet}, {len(cat['calibration'])} calibration captures, "
             f"{len(cat['ignored'])} ignored files; {done} already processed, {excluded} set to process = no.")
    for c in errors:
        rep.warning(f"unreadable capture {c['id']}: {c['error']}")
    summary = {"captures": len(cat["captures"]), "by_planet": by_planet, "calibration": len(cat["calibration"]),
               "ignored": len(cat["ignored"]), "already_processed": done, "excluded": excluded,
               "unreadable": len(errors)}
    rep.stage_done(summary, {"catalog_csv": str(out_root / "catalog.csv"), "catalog_json": str(path),
                             "folder": str(out_root), "images": []})
    return cat


# =========================================================================== stage: process
def plan_captures(cat, cfg, select=None, mode="reprocess", out_override=None):
    """(to do as [(rec, out, prev)], skipped as [(rec, prev)], excluded recs). Captures named with
    --only are processed even if process = no."""
    return D.plan_captures(SPEC, cat, select, mode, out_override)


def gear_checks(recs, choice, confirmed, rep: Reporter) -> dict:
    """The gear record of each capture ({id: info}) from the gear file and the capture's headers;
    says once when there is no gear file or no setups. Also fills the catalogue's gear columns."""
    return D.gear_checks(SPEC, recs, choice, confirmed, rep)


def unconfirmed(infos: dict) -> list:
    """[(capture id, mismatches)] of the captures whose gear disagrees and isn't confirmed."""
    return D.unconfirmed(infos)


def read_pause(cfg) -> list:
    return D.read_pause(SPEC, cfg)


def write_pause(cfg, held_ids) -> None:
    D.write_pause(SPEC, cfg, held_ids)


def _source_of(rec):
    return D.source_of(rec)


def _capture_end(rep: Reporter, rec, res, out):
    """stage_done / capture_done / session_done for one capture (after it ran, here or in a worker)."""
    status = res.get("status")
    for w in res.get("warnings", []):
        rep.warning(w)
    if status == "failed":
        rep.error(f"{rec['id']}: {res.get('reason')}")
    elif status in ("no_target", "handoff", "waiting"):
        rep.info(f"{rec['id']}: {res.get('reason')}")
    elif status == GEAR_HELD:
        rep.warning(f"{rec['id']}: held back, {res.get('reason')}")
    g = res.get("gear")
    if g is not None:
        rep.info(f"{rec['id']}: {gearcheck.summary(g)}")
    images = [p for p in res.get("images", []) if Path(p).exists()]
    summary = {k: res.get(k) for k in ("status", "reason", "planet", "elapsed_s")}
    summary["frames"] = (res.get("stack") or {}).get("frames_contributing")
    outputs = {"folder": str(out), "report": str(Path(out) / "report.json"), "images": images}
    if res.get("autostakkert_input"):
        outputs["autostakkert_input"] = res["autostakkert_input"]
    if g is not None:
        summary["gear_setup"] = g.get("setup")
        summary["gear_check"] = gearcheck.status(g)
    rep.stage_done(summary, outputs)
    rep.emit("capture_done", capture=rec["id"], status=status, output=str(out))
    rep.session_done({"ok": "ok", "failed": "error", "no_target": "nothing", GEAR_HELD: "paused"}.get(status, status),
                     out)
    return images


def _worker(args):
    """Process one capture in a worker process (quiet; the parent reports)."""
    rec, cfg, calibration, keep_work, out, prev, reused, gear, hdir, cdir = args
    return process_capture(rec, cfg, calibration, Reporter(quiet=True), keep_work, out, prev, reused, gear, hdir,
                           cdir)


def _combine_dirs(todo, cfg, library_outputs, out_override):
    """({capture id: folder for its frames}, candidate groups, root folder) for the captures that
    may be combined with others of the same night."""
    on = (library_outputs and not out_override and cfg["combine"].get("enabled", True)
          and cfg["stack"]["backend"] == "builtin")
    groups = combine.candidates([t[0] for t in todo], cfg) if on else []
    if not groups:
        return {}, [], None
    root = Path(cfg["general"].get("work_dir") or tempfile.gettempdir()) / f"planetproc_combine_{uuid.uuid4().hex[:10]}"
    dirs = {}
    for g in groups:
        for _k, r in enumerate(g):
            dirs[r["id"]] = str(root / f"{len(dirs):03d}")
    return dirs, groups, root


def stage_combine(groups, by_id, cfg, rep: Reporter, mode, reused):
    """Combined results of the candidate groups (see combine.py). Returns [(record, result, out)]."""
    done = []
    for g in groups:
        sets, left = combine.split([(r, by_id.get(r["id"]) or {"status": "not run"}) for r in g], cfg)
        if left and (sets or len(left) < len(g)):
            for cid, why in left:
                rep.info(f"combining {Path(g[0]['id']).parent.as_posix()}: {cid} left out ({why})")
        for members in sets:
            base, rid = combine.base_folder(members)
            try:
                done.append(_combine_one(members, base, rid, cfg, rep, mode, reused))
            except Exception as e:  # noqa: BLE001 - the captures' own results are done: never fail the run
                rep.warning(f"{rid}: combining failed: {type(e).__name__}: {e}")
    return done


def _combine_one(members, base, rid, cfg, rep, mode, reused):
    out, prev = runs.plan_run_folder(base, __version__, "overwrite" if mode == "overwrite" else "reprocess")
    crec = combine.record(members, rid, base)
    rep.session_start(rid, str(base.parent), out, crec.get("date"))
    rep.stage_start("process", total=crec.get("n_frames"), text=f"combining {len(members)} captures")
    res = combine.run(members, cfg, out, rep, write_outputs, reused, prev)
    if res.get("status") in ("ok", "failed") and Path(out).exists():
        res = _finish(res, out, time.time() - res.get("elapsed_s", 0), crec, cfg, reused)
    else:
        res["images"] = []
    if res.get("status") == "failed":
        res["warnings"] = res.get("warnings", []) + [f"{rid}: combining failed: {res.get('reason')}"]
        res["status"] = "nothing"
    elif res.get("status") == "nothing":
        rep.info(f"{rid}: {res.get('reason')}")
        res["reason"] = None
    _capture_end(rep, crec, res, out)
    return crec, res, out


def stage_scales(results, combined, cfg, rep: Reporter, mode):
    """Results combined across image scales (combine_scales.py) from this run's stacks: the captures'
    and the one-scale combined results'. Returns [(record, result, out)]."""
    done = []
    for g in combine_scales.candidates(combine_scales.units(results, combined), cfg):
        stacks = combine_scales.measure(g)
        tgt, used, left = combine_scales.choose(stacks, cfg)
        if tgt is None:
            continue
        for cid, why in left:
            rep.info(f"combining across image scales: {cid} left out ({why})")
        crec = combine_scales.record(used)
        try:
            out, prev = runs.plan_run_folder(Path(crec["output"]), __version__,
                                             "overwrite" if mode == "overwrite" else "reprocess")
            rep.session_start(crec["id"], str(Path(crec["output"]).parent), out, crec.get("date"))
            rep.stage_start("process", total=crec.get("n_frames"),
                            text=f"combining {len(used)} stacks across image scales")
            _r, res = combine_scales.run((tgt, used), cfg, out, rep, write_outputs, prev)
            if Path(out).exists():
                res = _finish(res, out, time.time() - res.get("elapsed_s", 0), crec, cfg, {})
            else:
                res["images"] = []
            if res.get("status") == "failed":
                res["warnings"] = res.get("warnings", []) + [f"{crec['id']}: combining failed: {res.get('reason')}"]
                res["status"] = "nothing"
            _capture_end(rep, crec, res, out)
            done.append((crec, res, out))
        except Exception as e:  # noqa: BLE001 - the stacks' own results are done: never fail the run
            rep.warning(f"{crec['id']}: combining across image scales failed: {type(e).__name__}: {e}")
    return done


def frame_look(post_report, cfg, planet):
    """The finish of a result (its report's "post") as fixed values for post.process(params=...): the
    reference's look with the strength, cut, black point and colour the result's own fit chose, so
    every timelapse frame is finished alike. None for the faithful style (it has no taste to fix)."""
    if cfg["post"].get("style") == "faithful" or not post_report:
        return None
    ref, _same = reference.resolve(cfg["post"].get("reference", "auto"), planet)
    par = dict(post.FIT)
    if ref is not None:
        par.update(ref["params"])
    sh = post_report.get("sharpen") or {}
    if sh:
        par.update(strength=sh["strength"], cut=sh["cut"])
    else:
        par["strength"] = 0.0
    par["black"] = float(post_report.get("black_point") or 0.0)
    if post_report.get("wb_target"):
        par["wb_target"] = post_report["wb_target"]
    return par


def finish_frame(img, noise, scale, gear, cfg, planet, lossy, look=None):
    """A timelapse frame finished like a result's final.png (with `look`, the result's own finish:
    frame_look), uncropped (the caller crops all alike)."""
    final, _rep = post.process(img, None if noise is None else noise.copy(), planet_profile(cfg, planet), cfg, scale,
                               lambda *_a, **_k: None, lossy=lossy, planet=planet,
                               params=frame_look(look, cfg, planet), optics=optics_of(gear, None), full_frame=True)
    return final


def stage_derotate(results, combined, cfg, rep: Reporter, mode):
    """Derotated results and rotation timelapses (derotate.py) from this run's stacks: the captures' and
    the one-scale combined results'. Returns [(record, result, out)]."""
    done = []
    for g in derotate.candidates(combine_scales.units(results, combined), cfg):
        stacks = combine_scales.measure(g)
        tgt, used, left = derotate.choose(stacks, cfg)
        if tgt is None:
            continue
        for cid, why in left:
            rep.info(f"derotating: {cid} left out ({why})")
        crec = derotate.record(used)
        try:
            out, prev = runs.plan_run_folder(Path(crec["output"]), __version__,
                                             "overwrite" if mode == "overwrite" else "reprocess")
            rep.session_start(crec["id"], str(Path(crec["output"]).parent), out, crec.get("date"))
            rep.stage_start("process", total=crec.get("n_frames"), text=f"derotating {len(used)} stacks")
            _r, res = derotate.run((tgt, used), stacks, cfg, out, rep, write_outputs, finish_frame, prev)
            if Path(out).exists():
                res = _finish(res, out, time.time() - res.get("elapsed_s", 0), crec, cfg, {})
            else:
                res["images"] = []
            if res.get("status") == "failed":
                res["warnings"] = res.get("warnings", []) + [f"{crec['id']}: derotating failed: {res.get('reason')}"]
                res["status"] = "nothing"
            elif res.get("status") == "nothing":
                rep.info(f"{crec['id']}: {res.get('reason')}")
                res["reason"] = None
            _capture_end(rep, crec, res, out)
            done.append((crec, res, out))
        except Exception as e:  # noqa: BLE001 - the stacks' own results are done: never fail the run
            rep.warning(f"{crec['id']}: derotating failed: {type(e).__name__}: {e}")
    return done


def stage_process(cfg, cat, rep: Reporter, select=None, mode="reprocess", keep_work=False, out_override=None,
                  catalog_path=None, limit=None, library_outputs=True, gear_choice="auto", gear_confirmed=False):
    """Process every selected capture that needs it. Returns (status, summary, outputs).

    status: ok | nothing | error | paused (the gear check held captures back: summary["gear_held"]
    lists them with what disagrees; continue with --gear-confirmed)
    """
    out_root = catmod.out_root_of(cfg)
    todo, skipped, excluded = plan_captures(cat, cfg, select, mode, out_override)
    pending = read_pause(cfg) if (gear_confirmed and library_outputs and mode != "skip_done") else []
    if pending:
        # continuing after a gear pause: only the captures it held back (the others finished in the
        # paused run; with --skip-done they are skipped anyway)
        before = len(todo)
        todo = [t for t in todo if t[0]["id"] in set(pending)]
        if before != len(todo):
            rep.info(f"continuing after the gear check: the {len(todo)} captures it held back "
                     f"({before - len(todo)} others already finished)")
    if limit:
        todo = todo[:limit]
    infos = gear_checks([t[0] for t in todo], gear_choice, gear_confirmed, rep)
    held = [(rec, infos[rec["id"]]) for rec, _o, _p in todo
            if infos[rec["id"]]["mismatches"] and not gear_confirmed]
    if held:
        ids = {r["id"] for r, _i in held}
        todo = [t for t in todo if t[0]["id"] not in ids]
        for line in gearcheck.group_mismatches([(r["id"], i["mismatches"]) for r, i in held]):
            rep.warning(f"gear check, held back: {line}")
    hdir = horizons_cache(cfg) if library_outputs else None
    if excluded:
        rep.info(f"{len(excluded)} captures set to process = no in catalog.csv")
    if skipped:
        rep.info(f"{len(skipped)} captures already have results (kept): use --reprocess to process them again "
                 "into a new folder, or --overwrite to replace the newest result")
    if not todo and not held:
        rep.warning("nothing to process")
        return "nothing", {"processed": 0, "skipped": len(skipped), "excluded": len(excluded)}, {}
    reused = {"catalog": str(catalog_path)} if catalog_path else {}
    calibration = cat.get("calibration", [])
    cdirs, cgroups, croot = _combine_dirs(todo, cfg, library_outputs, out_override)
    results, images, folders = [], [], {}
    workers = max(1, int(cfg["general"].get("workers") or 1))
    if todo:
        rep.info(f"Processing {len(todo)} captures" + (f" with {workers} workers" if workers > 1 else ""))

    def begin(k, rec, out, prev):
        rep.session_start(rec["id"], _source_of(rec), out, rec.get("date"))
        if prev:
            rep.info(f"earlier result kept in {prev}")
        rep.stage_start("process", total=rec.get("n_frames"), text=f"capture {k} of {len(todo)}")

    if workers == 1 or len(todo) <= 1:
        for k, (rec, out, prev) in enumerate(todo, 1):
            begin(k, rec, out, prev)
            res = process_capture(rec, cfg, calibration, rep, keep_work, out, prev, reused, infos[rec["id"]], hdir,
                                  cdirs.get(rec["id"]))
            images += _capture_end(rep, rec, res, out)
            results.append(res)
            folders[rec["id"]] = str(out)
    else:
        from concurrent.futures import as_completed

        from astrocore import workers as _workers
        imgs_of: dict[str, list] = {}
        with _workers.pool(workers) as ex:      # spawned workers (Windows) get the main process's readers too
            futs = {ex.submit(_worker, (rec, cfg, calibration, keep_work, out, prev, reused, infos[rec["id"]],
                                        hdir, cdirs.get(rec["id"]))): (rec, out, prev)
                    for rec, out, prev in todo}
            for k, fut in enumerate(as_completed(futs), 1):
                rec, out, prev = futs[fut]
                try:
                    res = fut.result()
                except Exception as e:  # noqa: BLE001 - a crashed worker fails only its capture
                    res = {"id": rec["id"], "status": "failed", "reason": f"worker crashed: {e}", "warnings": []}
                begin(k, rec, out, prev)
                imgs_of[rec["id"]] = _capture_end(rep, rec, res, out)
                results.append(res)
                folders[rec["id"]] = str(out)
                rep.progress(k, len(todo), f"{k} of {len(todo)} captures done")
        # in the planned order, not the order the workers finished in
        order = {rec["id"]: i for i, (rec, _, _) in enumerate(todo)}
        results.sort(key=lambda r: order.get(r.get("id"), len(order)))
        images += [x for rec, _, _ in todo for x in imgs_of.get(rec["id"], [])]
        folders = {rec["id"]: folders[rec["id"]] for rec, _, _ in todo if rec["id"] in folders}
    by_id = {r.get("id"): r for r in results}
    combined = []
    if cgroups:
        try:
            combined = stage_combine(cgroups, by_id, cfg, rep, mode, reused)
        finally:
            combine.cleanup([croot], keep=keep_work)
            for r in results:
                r.pop("_combine", None)
    if library_outputs and not out_override:
        recs = {t[0]["id"]: t[0] for t in todo}
        pairs = [(recs[r["id"]], r) for r in results if r.get("id") in recs]
        one_scale = list(combined)
        combined = combined + stage_scales(pairs, one_scale, cfg, rep, mode)
        combined = combined + stage_derotate(pairs, one_scale, cfg, rep, mode)
    if combined:
        for crec, cres, cout in combined:
            if cres.get("status") == "ok":
                images += [p for p in cres.get("images", []) if Path(p).exists()]
                folders[crec["id"]] = str(cout)
    # the gear record of each processed capture goes into the catalogue
    for rec, _o, _p in todo:
        g = (by_id.get(rec["id"]) or {}).get("gear")
        if g is not None:
            rec["gear_setup"] = g.get("setup") or ""
            rec["gear_check"] = gearcheck.status(g)
    held_all = [(r["id"], i["mismatches"]) for r, i in held] + \
        [(r["id"], (r.get("gear") or {}).get("mismatches") or [r.get("reason")]) for r in results
         if r.get("status") == GEAR_HELD]
    if library_outputs:
        write_pause(cfg, [cid for cid, _m in held_all])
    gallery = None
    if library_outputs:
        gallery = write_gallery(out_root)
        catmod.save_catalog(cat, out_root, rep.warning)      # refresh results/latest columns
        rep.info(f"Gallery: {gallery}")
    counts: dict = {}
    for r in results:
        counts[r.get("status")] = counts.get(r.get("status"), 0) + 1
    summary = {"processed": len(results), "statuses": counts, "skipped": len(skipped), "excluded": len(excluded)}
    if combined:
        summary["combined"] = [{"id": c["id"], "status": r.get("status"), "captures": c["members"],
                                "output": str(o) if r.get("status") == "ok" else None} for c, r, o in combined]
    if held_all:
        summary["gear_held"] = held_all
    outputs = {"captures": folders, "images": images}
    if library_outputs:
        outputs.update(gallery=str(gallery), catalog_csv=str(out_root / "catalog.csv"))
    if held_all:
        status = "paused"
    elif counts.get("failed"):
        status = "error"
    elif counts.get("ok") or counts.get("handoff"):
        status = "ok"
    else:
        status = "nothing"
    return status, summary, outputs


# =========================================================================== gallery
def _collect_results(out_root):
    res = []
    for p in Path(out_root).rglob("report.json"):
        if any(part in ("_work", "for_autostakkert", "_calibration") for part in p.parts):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            continue
        if r.get("tool") not in (None, TOOL) or "planet" not in r or "id" not in r:
            continue
        r["output"] = str(p.parent)              # where it actually is (folders may have been moved)
        res.append(r)
    return res


def write_gallery(out_root):
    """index.html: one card per capture (its newest result), older runs listed as versions."""
    groups: dict = {}
    for r in _collect_results(out_root):
        groups.setdefault(str(runs.base_of(Path(r["output"]))), []).append(r)
    cards = []
    for base, rs in groups.items():
        order = {str(f): k for k, f in enumerate(runs.run_folders(Path(base)))}
        rs.sort(key=lambda r: order.get(r["output"], -1))
        newest = rs[-1]
        newest["versions"] = [r["output"] for r in rs]
        cards.append(newest)
    return report.gallery(out_root, cards)


def optics_of(gear, date=None):
    """What the faithful finish needs from a gear record: the aperture (mm), the image scale
    ("/px at the stack's native scale), Saturn's ring tilt (deg), and the year (for the planet's
    Hubble curve of that year)."""
    g = gear or {}
    year = None
    if date:
        try:
            year = int(str(date)[:4])
        except ValueError:
            year = None
    return {"aperture_mm": g.get("aperture_mm"),
            "arcsec_px": g.get("measured_scale_arcsec_px") or g.get("expected_scale_arcsec_px"),
            "ring_tilt_deg": g.get("saturn_ring_tilt_deg"), "year": year}


def finish_inputs(image_path):
    """What a planetproc result folder holds beside its stack_linear.tif: (noise image or None, the
    result's report or {}). The noise image is in the stack's units (noise_linear.tif, 0.8.3 on)."""
    folder = Path(image_path).parent
    rep = {}
    if Path(image_path).name == "stack_linear.tif" and (folder / "report.json").is_file():
        try:
            rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rep = {}
    noise = None
    nf = folder / NOISE_FILE
    if rep and nf.is_file():
        n = sources._imread(str(nf))
        if n is not None and n.dtype == np.float32:
            noise = n
    return noise, rep


def post_only(image_path, planet, cfg, out_dir, prog=None):
    """Post-process an existing stack (e.g. an AutoStakkert TIF) with the automatic sharpening. A
    planetproc result's own stack_linear.tif is finished as the run did: with its noise image, image
    scale and planet from the folder (unless --planet says otherwise)."""
    prog = prog or Reporter(quiet=True)
    img = sources._imread(image_path)
    if img is None:
        raise ValueError(f"cannot read {image_path}")
    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
    if a.ndim == 3 and a.shape[2] == 4:
        a = a[..., :3]
    noise, res = finish_inputs(image_path)
    lin = res.get("linear") or {}
    if noise is not None and noise.shape[:2] != a.shape[:2]:
        noise = None
    if noise is not None and noise.ndim == 3 and noise.shape[2] == 4:
        noise = noise[..., :3]
    if (not planet or planet == "Unknown") and res.get("planet"):
        planet = res["planet"]
    scale = float(lin.get("scale") or 1.0)
    final, rep = post.process(a, noise, planet_profile(cfg, planet), cfg, scale, prog.log,
                              lossy=bool(lin.get("lossy")), planet=planet,
                              optics=optics_of(res.get("gear"), res.get("start_utc") or res.get("date")))
    rep["noise_image"] = noise is not None
    out_dir = Path(out_dir)
    stem = Path(image_path).stem
    png, tif = out_dir / f"{stem}_planetproc.png", out_dir / f"{stem}_planetproc.tif"
    if png.exists() or tif.exists():                      # never overwrite an earlier result
        stamp = time.strftime("%Y%m%d-%H%M")
        png = out_dir / f"{stem}_planetproc-{stamp}_v{__version__}.png"
        tif = png.with_suffix(".tif")
    sources.imwrite(png, to_uint8(final))
    sources.imwrite(tif, to_uint16(final))
    return png, rep
