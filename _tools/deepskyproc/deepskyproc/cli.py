"""Command-line entry point (also the contract a GUI wrapper uses).

Commands
  info                      describe this tool as JSON (stages, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  inventory --root DIR      stage 1: sort, grade, plan calibration (per target and night)
  calibrate --root DIR      stage 2: master bias/dark/flat (needs stage 1)
  stack --root DIR          stage 3: register and stack each light group (needs stages 1-2)
  integrate --root DIR      stage 4: all nights of a target together, per optics (needs stage 3)
  finish --root DIR         stage 5: crop, gradient removal, colour, noise reduction, stretched pictures
                            (needs stage 4)
  run --root DIR            all stages in order; --review pauses at the review points; --from STAGE resumes
                            (a night missing an earlier stage's results runs that stage too)

Common options
  --root DIR      photo library or one target folder (only ever read)
  --target DIR    process only this target folder (repeatable)
  --night DATE    process only this night, YYYY-MM-DD (repeatable)
  --out DIR       results folder for a single night
  --config FILE   JSON settings (see init-config)
  --json          machine-readable events on stdout, one JSON object per line
  --gear-setup S  the gear setup from the shared gear file (AstroProc's Gear tab); default auto
                  (matched per light group: folder, lens focal length, camera's locked setup)
  --gear-confirmed  carry on although the frames or the measured image scale disagree with the gear

Gear check: the gear (pixel size, focal length) comes only from the shared gear file. When the
frames' EXIF (after the inventory) or the plate-solved image scale (after stacking) disagree
with the setup, the stage finishes and the run pauses (exit 3) with the command to continue.

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments, 3 paused for review, 4 stage failed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import __version__
from astrocore import clitools
from .config import describe_settings, load_config, write_default_config
from astrocore.events import Reporter
from astrocore.sessions import (library_root, newest_integrated, night_has, plan_run_folder, resolve_calibration,
                       resolve_sessions, reuse_earlier_stages, run_folders, write_session_info)

TOOL = "deepskyproc"
STAGES = ["inventory", "calibrate", "stack", "integrate", "finish"]
NIGHT_STAGES = ["inventory", "calibrate", "stack"]
COMBINED_STAGES = ["integrate", "finish"]
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Deep-sky processing",
        "category": "deep-space",
        "description": "Sorts, grades, calibrates, registers and stacks DSLR/mirrorless raw frames of nebulae, "
                       "galaxies and clusters, night by night, then integrates all nights (and exposure lengths, "
                       "as HDR) per optics and finishes them: crop, gradient removal, colour calibration, noise "
                       "reduction and natural / HDR / enhanced / eye (true star colour) stretches.",
        "input": {"kind": "folder", "contains": "target folders named by catalogue (M42 ..., NGC ...) with camera raw "
                                                "files (CR2, CR3, NEF, ARW ...), FITS subs, JPEG/TIFF/PNG or video "
                                                "(SER/AVI/MP4); calibration library in Cameras\\"},
        "default_out": "<library>/_processed/<object>/<YYYY-MM-DD>_processed-<YYYYMMDD-HHMM>_v<version> (each "
                       "night); <library>/_processed/<object>/combined_processed-<YYYYMMDD-HHMM>_v<version>/<optics> "
                       "(all nights; finished pictures in <optics>/finished)",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["inventory", "stack"],
        "commands": ["info", "init-config", "inventory", "calibrate", "stack", "integrate", "finish", "run", "list"],
        "extra_commands": [{"name": "list", "title": "List targets and nights",
                            "description": "What a run would process: every target and its nights, and which "
                                           "have results already. Pick some with --only.",
                            "root": "required", "outputs": "printed only (nothing is written)"}],
        "choose": {"command": "list", "option": "--only",
                   "title": "Choose targets and nights",
                   "help": "Tick whole targets, or single nights; a target with only some nights ticked "
                           "is combined from those nights alone."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "review_needed", "session_done", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments",
                       "3": "paused for review", "4": "stage failed"},
        "requires": ["astrocore >= 1.1.8 (next to deepskyproc in _tools)"],
        "gear": {"options": ["--gear-setup", "--gear-confirmed"], "checks": ["inventory", "stack"],
                 "file": "astro_gear.json in _tools, or ASTRO_GEAR"},
        "settings": describe_settings(),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Deep-sky image processing pipeline.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write default settings to a JSON file")
    ic.add_argument("file", type=Path)

    def common(sp):
        sp.add_argument("--root", type=Path, required=True,
                        help="photo library (target folders are found automatically) or one target folder")
        sp.add_argument("--target", type=Path, action="append", default=None,
                        help="process only this target folder (repeatable)")
        sp.add_argument("--night", action="append", default=None, metavar="YYYY-MM-DD",
                        help="process only this night (repeatable)")
        sp.add_argument("--only", action="append", default=None, metavar="ID",
                        help="process exactly this: a target folder name, or TARGET/YYYY-MM-DD for one of its "
                             "nights; a target with only some nights named is combined from those alone "
                             "(repeatable; see the list command)")
        clitools.add_output_args(sp, "results folder for a single night (default "
                                     "<library>/_processed/<object>/<date>)")
        clitools.add_set_arg(sp, "change one setting, e.g. --set stack.clip_sigma=2.5 (repeatable; the value is "
                                 "JSON, else text)")
        clitools.add_gear_args(sp, "the one matching each light group's camera, lens and folder", "carry on when the frames or the measured image scale disagree with the gear setup")
        return sp

    inv = common(sub.add_parser("inventory", help="stage 1: sort and grade frames, plan calibration"))
    inv.add_argument("--no-folder-hints", action="store_true",
                     help="ignore 'bias'/'dark'/'flat' in folder names; classify from pixels only")
    inv.add_argument("--no-sheets", action="store_true", help="skip contact sheets")
    common(sub.add_parser("calibrate", help="stage 2: build master bias/dark/flat"))
    common(sub.add_parser("stack", help="stage 3: register and stack each light group"))
    common(sub.add_parser("integrate", help="stage 4: integrate all nights of each target, per optics"))
    common(sub.add_parser("finish", help="stage 5: gradient removal, colour calibration, stretched pictures"))
    run = common(sub.add_parser("run", help="run all stages"))
    run.add_argument("--review", action="store_true",
                     help="pause at the review points (after the inventory, after stacking)")
    run.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0],
                     help="first stage to run (e.g. resume after a review)")
    clitools.add_list_parser(sub, "list the targets and nights a run would process (pick some with --only)",
                             "photo library (target folders are found automatically) or one target folder")
    return p


def _settings(args) -> dict:
    over: dict = {}
    if getattr(args, "workers", None):
        for sec in ("general", "calibrate", "stack"):
            over.setdefault(sec, {})["workers"] = args.workers
    if getattr(args, "no_folder_hints", False):
        over.setdefault("inventory", {})["folder_hints"] = False
    if getattr(args, "no_sheets", False):
        over.setdefault("inventory", {})["contact_sheets"] = False
    if getattr(args, "review", False):
        over.setdefault("general", {})["review"] = True
    from astrocore.settings import apply_sets
    apply_sets(over, getattr(args, "sets", None))
    return load_config(args.config, over)


# --------------------------------------------------------------------------- stages

def _note_calcheck(ctx: dict, name: str, stage: str, findings: list[dict]) -> None:
    """Remember a night's calibration-check warnings (astrocore.calcheck) for the review pause."""
    n = sum(f.get("level") == "warning" for f in findings)
    if n:
        ctx.setdefault("calcheck", {})[(name, stage)] = n


def calcheck_note(ctx: dict, stage: str) -> str:
    """' Calibration check: night A 2 warnings, ...' for the review pause after `stage`, or ''."""
    got = {n: k for (n, st), k in ctx.get("calcheck", {}).items() if st == stage}
    if not got:
        return ""
    where = "summary.json" if stage == "inventory" else "stacks\\summary.json and calibration_check.jpg"
    return (" Calibration check (calibration_check in " + where + "): "
            + ", ".join(f"{n} {k} warning{'s' if k > 1 else ''}" for n, k in got.items()) + ".")


def _health(sess, stage: str, settings: dict, rep: Reporter, s: dict) -> None:
    """The session health report (astrocore.health): the night as a timeline, from the inventory's
    numbers per frame and, after stacking, the drift and the stars' brightness. Only reports."""
    from astrocore import health
    h = health.night(sess.out, TOOL, stage, rep, sess.name, settings)
    if h:
        s.setdefault("outputs", {}).update(h["outputs"])


def _advice(sess, rep: Reporter, s: dict) -> None:
    """The capture advice (astrocore.advisor): what to change next time, per light group, from
    the stacks' numbers (sub length against the read noise, dithering, sampling). Only advice."""
    from astrocore import advisor
    a = advisor.night(sess.out, TOOL, rep, sess.name)
    if a:
        s.setdefault("outputs", {}).update(a["outputs"])


def _history(sess, ctx: dict, settings: dict, rep: Reporter, s: dict) -> None:
    """The optics history (astrocore.history): this night's row per light group in the library's
    _processed\\_calibration\\optics_history.csv, and a flag when a setup's stars have drifted
    against its earlier nights. Only reports."""
    from astrocore import history
    h = history.night(sess.out, TOOL, __version__, history.processed_dir(ctx["library"], settings), rep, sess.name,
                      sess.object, sess.night)
    if h:
        s.setdefault("outputs", {}).update(h["outputs"])


def stage_inventory(sess, ctx: dict, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from astrocore.inventory import print_summary, run_inventory

    rep.stage_start("inventory", total=len(sess.files), text="sorting and grading frames, planning calibration")
    s = run_inventory(sess, sess.out, settings, ctx["library_sets"], reporter=rep)
    if s.get("status") != "ok":
        rep.warning(f"nothing to process: {s.get('status')}")
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    if not rep.json_mode:
        print_summary(s, file=rep.human)
    for w in s["warnings"]:
        rep.emit("message", level="warning", message=w)
    _note_calcheck(ctx, sess.name, "inventory", s.get("calibration_check", []))
    _health(sess, "inventory", settings, rep, s)
    rep.stage_done({k: s[k] for k in ("counts", "light_groups", "calibration_plan")}, s["outputs"])
    if not any(g["stacked"] for g in s["light_groups"]):
        return EXIT_NOTHING, s
    g, _prev = _gear(sess, ctx, rep)
    if g["mismatches"] and not g["confirmed"]:
        s["gear_pause"] = g["mismatches"]
        return EXIT_PAUSED, s
    return EXIT_OK, s


def stage_calibrate(sess, ctx: dict, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from astrocore.calibrate import run_calibrate

    for name in ("manifest.csv", "calibration_plan.csv", "calibration_sets.json"):
        if not (sess.out / name).exists():
            rep.error(f"no {name} in {sess.out}; run the inventory first")
            return EXIT_FAILED, {}
    rep.stage_start("calibrate", text="building master calibration frames")
    s = run_calibrate(sess.out, ctx["library"], settings, reporter=rep)
    rep.stage_done({"masters": s["masters"], "by_kind": s["by_kind"], "reused": s["reused"], "groups": s["groups"]},
                   s["outputs"])
    return EXIT_OK, s


def stage_stack(sess, ctx: dict, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from astrocore.stack import run_stack

    cal = resolve_calibration(sess.out)
    if cal is None:
        rep.error(f"no calibration for {sess.out}; run the calibrate stage first")
        return EXIT_FAILED, {}
    from . import gearcheck
    g, prev = _gear(sess, ctx, rep)                 # again: the gear file may have changed since the inventory
    if g["mismatches"] and not g["confirmed"]:
        return EXIT_PAUSED, {"gear_pause": g["mismatches"], "gear_pause_before": True}
    rep.stage_start("stack", text="registering and stacking")
    s = run_stack(sess.out, cal, settings, reporter=rep, object_name=sess.object, gear=gearcheck.group_gear(g))
    _note_calcheck(ctx, sess.name, "stack", s.get("calibration_check", []))
    _health(sess, "stack", settings, rep, s)
    _advice(sess, rep, s)
    _history(sess, ctx, settings, rep, s)
    rep.stage_done({"stacks": [{k: v[k] for k in ("group", "frames", "total_exposure_s", "fwhm_px")}
                               for v in s["stacks"]], "skipped": s["skipped"]},
                   {"stacks": s["outputs"]["stacks"], "images": s["images"],
                    **{k: v for k, v in s["outputs"].items() if k.startswith(("session_health", "capture_advice"))}})
    if s["status"] != "ok":
        return EXIT_NOTHING, s
    # measured: each stack's plate-solved image scale against the gear's
    msgs = gearcheck.check_stacks(sess.out, g, settings, ctx["library"], sess.object, rep)
    # measured: each frame's focal length against the stack's reference (a note, not a pause)
    for m in gearcheck.frame_focal(sess.out, g, rep):
        rep.warning(f"{sess.name}: {m}")
    new = [m for m in msgs if not (prev.get("confirmed") and m in prev.get("mismatches", []))]
    if new and not ctx["gear_confirmed"]:
        g["confirmed"] = False
    gearcheck.write(sess.out, g)
    write_session_info(sess, TOOL, __version__, gear=gearcheck.record(sess.out))
    for m in msgs:
        rep.warning(f"{sess.name}: gear: {m}" + (" (confirmed)" if g["confirmed"] or not new else ""))
    if new and not ctx["gear_confirmed"]:
        s["gear_pause"] = new
        return EXIT_PAUSED, s
    return EXIT_OK, s


def _gear(sess, ctx: dict, rep) -> tuple[dict, dict]:
    """The night's gear per light group from the shared gear file, checked against the frames'
    EXIF (gearcheck). A check confirmed before (--gear-confirmed) stays confirmed while nothing
    new disagrees. Returns (gear check, the one before)."""
    from . import gearcheck
    prev = gearcheck.read(sess.out)
    g = gearcheck.prepare(sess.out, sess.target, ctx["gear_setup"], ctx["gear_confirmed"], rep)
    if not g["confirmed"] and g["mismatches"] and prev.get("confirmed") and prev.get("choice") == g["choice"] \
            and set(g["mismatches"]) <= set(prev.get("mismatches", [])):
        g["confirmed"] = True
        gearcheck.write(sess.out, g)
    for grp, e in g["groups"].items():
        rep.info(f"{sess.name}: {gearcheck.summary(grp, e)}")
    for m in g["mismatches"]:
        rep.warning(f"{sess.name}: gear: {m}" + (" (confirmed)" if g["confirmed"] else ""))
    write_session_info(sess, TOOL, __version__, gear=gearcheck.record(sess.out))
    return g, prev


_WARNED: set[str] = set()


def _warn_ignored(rep) -> None:
    """Old gear settings (camera.pixel_um, platesolve.focal_mm ...) in a settings file or --set: say once."""
    from .config import IGNORED, RETIRED, RETIRED_SEEN
    clitools.warn_ignored(rep, IGNORED, _WARNED, "settings no longer used: the gear comes only from AstroProc's Gear tab")
    for k in RETIRED_SEEN:
        if k not in _WARNED:
            _WARNED.add(k)
            rep.warning(f"setting {k} is no longer used: {RETIRED[k]}")


def _confirm_nights(sessions) -> None:
    """Continuing with --gear-confirmed: record the confirmation in nights that aren't run again."""
    from . import gearcheck
    for sess in sessions:
        for folder in reversed(run_folders(sess.base)):
            if (folder / gearcheck.GEAR_JSON).exists():
                if gearcheck.confirm(folder):
                    import copy
                    s2 = copy.copy(sess)
                    s2.out = folder
                    write_session_info(s2, TOOL, __version__, gear=gearcheck.record(folder))
                break


def _finished_after_stacks(comb) -> bool:
    """Whether a target's newest finish is newer than all its nights' newest stacks."""
    from astrocore.sessions import newest_stacks
    fin = [f / "finish.json" for f in run_folders(comb.base) if (f / "finish.json").exists()]
    if not fin:
        return False
    t_fin = max(p.stat().st_mtime for p in fin)
    for s in comb.sessions:
        st = newest_stacks(s.base)
        if st is not None and (st / "stacks.csv").stat().st_mtime > t_fin:
            return False
    return True


STAGE_FUNCS = {"inventory": stage_inventory, "calibrate": stage_calibrate, "stack": stage_stack}


def stage_integrate(comb, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from .integrate import run_integrate

    rep.stage_start("integrate", text="all nights together, per optics")
    s = run_integrate(comb, comb.out, settings, reporter=rep)
    rep.stage_done({"results": s.get("results", []), "notes": s.get("notes", [])},
                   {"integrate": str(comb.out), "images": s.get("images", [])})
    return (EXIT_OK if s["status"] == "ok" else EXIT_NOTHING), s


def stage_finish(comb, integrated: Path, ctx: dict, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from astrocore.finish import run_finish

    rep.stage_start("finish", text="crop, gradient removal, colour, noise reduction, stretches")
    s = run_finish(comb, integrated, comb.out, settings, ctx["library"], reporter=rep)
    rep.stage_done({"results": s.get("results", []), "integrated": str(integrated)},
                   {"finish": str(comb.out), "images": s.get("images", [])})
    return (EXIT_OK if s["status"] == "ok" else EXIT_NOTHING), s


def small_settings(settings: dict) -> dict:
    """Settings for a target with only a few frames (general.small_sets): stack whatever there is."""
    import copy
    s = copy.deepcopy(settings)
    s["stack"]["min_frames"] = 1
    return s


def _night_plan(sess, night_stages: list[str]) -> tuple[list[str], str | None]:
    """The night stages to run for one night: when resuming (--from calibrate/stack), a night that
    has no results of an earlier stage yet (e.g. a target added since the last run) runs that
    stage first instead of failing."""
    first = night_stages[0]
    if first == NIGHT_STAGES[0]:
        return night_stages, None
    folders = run_folders(sess.base)
    latest = folders[-1] if folders else None
    for st in NIGHT_STAGES[:NIGHT_STAGES.index(first)]:
        if latest is None or not night_has(latest, st):
            return NIGHT_STAGES[NIGHT_STAGES.index(st):NIGHT_STAGES.index(night_stages[-1]) + 1], st
    return night_stages, None


# --------------------------------------------------------------------------- main

def _extract_videos(root: Path, out_base: Path, settings: dict, args, rep) -> None:
    """Videos in target folders become frames (averaged) under _processed\\<object>\\_video_frames\\,
    which the file search then finds like FITS subs."""
    from astrocore import readers
    from astrocore.sessions import is_target_name
    readers.VIDEO_ROOT = out_base
    if args.command not in ("run", "inventory"):
        return
    gen = settings["general"]
    cands = [root] if is_target_name(root.name, gen) else []
    if gen.get("target_mode") == "any":
        cands += [p for p in sorted(root.iterdir()) if p.is_dir() and not p.name.startswith(("_", "."))
                  and p.name not in gen["calibration_dirs"]]
    for dirpath, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(("_", ".")) and d not in gen["calibration_dirs"]]
        cands += [Path(dirpath) / d for d in dirs if is_target_name(d, gen)]
    for t in dict.fromkeys(cands):
        if readers.has_video(t):
            readers.extract_videos(t, out_base, settings, rep)


def _folder_nights(folder: Path) -> list[str] | None:
    """The nights a combined run folder was made from (its session.json), or None if it doesn't say."""
    try:
        return list(json.loads((folder / "session.json").read_text(encoding="utf-8")).get("nights") or []) or None
    except (OSError, ValueError, AttributeError):
        return None


def _cmd_list(root: Path, sessions, rep) -> int:
    """What a run would process, for AstroProc's Choose... dialog (astrocore.choose)."""
    from astrocore.choose import emit_items, session_items
    from astrocore.sessions import has_outputs, run_folders

    def newest_done(s):
        for f in reversed(run_folders(s.base)):
            if any(has_outputs(f, st) for st in ("stack", "calibrate", "inventory")):
                return f.name
        return None
    rep.run_start(["list"], root, root, [])
    emit_items(rep, session_items(sessions, newest_done), root)
    rep.run_done("ok" if sessions else "nothing", {})
    return EXIT_OK if sessions else EXIT_NOTHING


def _start_night(sess, these: list[str], missing: str | None, overwrite: bool, rep: Reporter) -> None:
    """The night's run folder (earlier stages reused, hand edits brought along), announced and recorded."""
    # never overwrite earlier results: a new, stamped folder when needed
    out_dir, source = plan_run_folder(sess.base, these, __version__, overwrite,
                                      stamp_first=not sess.fixed_out)
    reused = {}
    if source is not None and these[0] != STAGES[0]:
        reused = reuse_earlier_stages(out_dir, source, these, STAGES)
    elif source is not None and out_dir != source:
        # sorting again in a new folder: bring the hand edits along (classes changed in
        # manifest.csv, calibration sets chosen in calibration_plan.csv)
        import shutil
        out_dir.mkdir(parents=True, exist_ok=True)
        for name in ("manifest.csv", "calibration_plan.csv"):
            if (source / name).exists() and not (out_dir / name).exists():
                shutil.copy2(source / name, out_dir / name)
    sess.out = out_dir
    rep.session_start(sess.name, sess.target, sess.out, sess.night)
    if missing:
        rep.info(f"no {missing} results for this night yet: running {', '.join(these)}")
    if reused:
        rep.info(f"new run folder; reusing earlier stages from {source}")
    write_session_info(sess, TOOL, __version__, reused, these)


def _run_night(sess, these: list[str], ctx: dict, settings: dict, rep: Reporter, outputs: dict,
               gear_pauses: list) -> tuple[str, int]:
    """The night's stages in turn, until one pauses for the gear check or fails: (status, worst exit)."""
    worst = EXIT_OK
    status = "ok"
    for st in these:
        code, res = STAGE_FUNCS[st](sess, ctx, small_settings(settings) if sess.small else settings, rep)
        outputs.setdefault(sess.name, {})[st] = res.get("outputs", {})
        if code == EXIT_PAUSED:            # the gear check: this stage is done (or not started)
            done_st = STAGES[STAGES.index(st) - 1] if res.get("gear_pause_before") else st
            if not res.get("gear_pause_before"):
                write_session_info(sess, TOOL, __version__, None, [st])
            gear_pauses.append((sess.name, done_st, res.get("gear_pause") or []))
            status = "paused"
            break
        if code != EXIT_OK:
            status = "error" if code == EXIT_FAILED else "nothing"
            if code == EXIT_FAILED:
                worst = max(worst, code)
            break
    return status, worst


def _run_combined(combined, comb_stages: list[str], ctx: dict, settings: dict, rep: Reporter, overwrite: bool,
                  ran_nights: set, paused_names: set, resuming_confirmed: bool, outputs: dict, done_ok: list) -> int:
    """Integrate and finish each target from its nights (those still waiting for a gear check left out).
    Fills `outputs` and `done_ok`; returns EXIT_FAILED if any failed, else EXIT_OK."""
    worst = EXIT_OK
    for comb in combined if comb_stages else []:
        waiting = [s.name for s in comb.sessions if s.name in paused_names]
        if waiting:
            rep.info(f"{comb.name}: waiting for the gear check of {', '.join(waiting)}; not integrated now")
            continue
        if resuming_confirmed and comb_stages[-1] == "finish" \
                and not any(s.name in ran_nights for s in comb.sessions) and _finished_after_stacks(comb):
            rep.info(f"{comb.name}: already finished since its nights were stacked; skipped")
            continue
        these = list(comb_stages)
        integrated = None
        if these[0] == "finish":
            integrated = newest_integrated(comb.base, [s.night for s in comb.sessions])
            if integrated is None:
                these = ["integrate", "finish"]          # never integrated yet: do that first
        out_dir, _ = plan_run_folder(comb.base, these, __version__, overwrite, stamp_first=not comb.fixed_out)
        if not overwrite and out_dir.is_dir() and _folder_nights(out_dir) not in (None, [s.night for s in comb.sessions]):
            # a combined run only continues in a folder made from the same nights (--only can pick some)
            from astrocore.sessions import stamped_folder
            out_dir = stamped_folder(comb.base, __version__)
        comb.out = out_dir
        rep.session_start(comb.name, comb.target, comb.out, "combined")
        if these != comb_stages:
            rep.info("no integration for this target yet: running integrate, finish")
        reused = {}
        if integrated is not None and integrated.resolve() != out_dir.resolve():
            reused = {"integrate": str(integrated)}      # a finish-only re-run refers to that integration
            rep.info(f"new run folder; finishing the integration in {integrated}")
        write_session_info(comb, TOOL, __version__, reused, these)
        status = "ok"
        for st in these:
            if st == "integrate":
                code, res = stage_integrate(comb, settings, rep)
                integrated = comb.out
            else:
                code, res = stage_finish(comb, integrated, ctx, settings, rep)
            outputs.setdefault(comb.name, {})[st] = {"out": str(comb.out), "images": res.get("images", [])}
            if code != EXIT_OK:
                status = "error" if code == EXIT_FAILED else "nothing"
                if code == EXIT_FAILED:
                    worst = max(worst, code)
                break
        rep.session_done(status, comb.out)
        if status == "ok":
            done_ok.append(comb)
    return worst


def _end_of_run(rep: Reporter, root: Path, ctx: dict, gen: dict, stages: list[str], pause_at: str | None,
                gear_pauses: list, worst: int, outputs: dict, done_ok: list) -> int:
    """The run's last word: a gear check or a review to pause for (and how to go on), else done."""
    review_what = {"inventory": "check each night's contact_sheets and manifest.csv (edit the cls column: light, reject, "
                             "skip ...) and calibration_plan.csv (which bias/dark/flat sets each group uses)",
                "stack": "check each night's stacks\\<group>\\preview.jpg and set use = no in stacks\\stacks.csv "
                         "for any stack to leave out"}
    if gear_pauses and worst in (EXIT_OK, EXIT_NOTHING):
        first = min(STAGES.index(st) for _n, st, _m in gear_pauses)
        nxt = STAGES[first + 1]
        cmd = f'{clitools.command(TOOL)} run --root "{root}" --from {nxt}'
        if ctx["gear_setup"].lower() != "auto":
            cmd += f' --gear-setup "{ctx["gear_setup"]}"'
        cmd += " --gear-confirmed" + (" --review" if gen["review"] else "")
        what = " | ".join(f"{n} (after {st}): " + "; ".join(m) for n, st, m in gear_pauses)
        also = ""
        if pause_at and STAGES.index(pause_at) <= first:
            also = f" (also {review_what.get(pause_at, 'check the results')})"
        return clitools.paused(rep, f"Gear check: {what}. Fix the setup in AstroProc's Gear tab, or run again with "
                                    f"another --gear-setup; to use this gear anyway{also}, continue with: {cmd}",
                               outputs)
    if not done_ok and worst == EXIT_OK:
        worst = EXIT_NOTHING
    if pause_at and worst == EXIT_OK:
        nxt = stages[stages.index(pause_at) + 1]
        what = review_what.get(pause_at, "check the results")
        gs = f' --gear-setup "{ctx["gear_setup"]}"' if ctx["gear_setup"].lower() != "auto" else ""
        return clitools.paused(rep, f"{what}, then resume with: {clitools.command(TOOL)} run --root \"{root}\" --from {nxt}{gs}"
                                    + (" --review" if nxt in gen["review_points"] and nxt != stages[-1] else "")
                                    + calcheck_note(ctx, pause_at),
                               outputs, {name: o for name, o in outputs.items()})
    rep.run_done({EXIT_OK: "ok", EXIT_NOTHING: "nothing"}.get(worst, "error"), outputs)
    rep.say("\nDone." + "".join(f"\n  {s.name}: {s.out}" for s in done_ok))
    return worst


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    code = clitools.info_or_init(args, tool_info, write_default_config)
    if code is not None:
        return code

    rep = Reporter(TOOL, json_mode=args.json)
    settings = clitools.settings_or_error(rep, _settings, args)
    if settings is None:
        return EXIT_ARGS
    _warn_ignored(rep)
    root = args.root
    if not clitools.root_or_error(rep, root):
        return EXIT_ARGS
    gen = settings["general"]
    from astrocore.exifcache import ExifCache
    lib0 = library_root(root, gen)
    cache = ExifCache(lib0 / gen["output_dirname"] / "_calibration" / TOOL / "exif_cache.json")
    _extract_videos(root, lib0 / gen["output_dirname"], settings, args, rep)
    try:
        library, sessions, combined = resolve_sessions(root, settings, cache, getattr(args, "out", None),
                                                       getattr(args, "target", None), getattr(args, "night", None),
                                                       progress=lambda d, t: rep.progress(d, t, "reading dates"),
                                                       warn=rep.warning, only=getattr(args, "only", None))
    except ValueError as e:
        rep.error(str(e))
        return EXIT_ARGS
    finally:
        cache.save()
    if args.command == "list":
        return _cmd_list(root, sessions, rep)
    stages = STAGES[STAGES.index(args.start):] if args.command == "run" else [args.command]
    out_base = library / gen["output_dirname"]
    rep.run_start(stages, root, out_base, [s.as_dict() for s in sessions] + [c.as_dict() for c in combined])
    if not sessions:
        rep.warning(f"no targets with raw files found under {root} (folder names starting with a catalogue "
                    "designation such as 'M42 - ...' or 'NGC 7000', or listed in general.target_include)")
        rep.run_done("nothing", {})
        return EXIT_NOTHING

    pause_at = None
    if args.command == "run" and gen["review"]:
        pause_at = next((st for st in stages[:-1] if st in gen["review_points"]), None)
    first_pass = stages[:stages.index(pause_at) + 1] if pause_at else stages
    night_stages = [s for s in first_pass if s in NIGHT_STAGES]

    ctx = {"library": library, "library_sets": [], "gear_setup": (args.gear_setup or "auto").strip() or "auto",
           "gear_confirmed": bool(args.gear_confirmed)}
    resuming_confirmed = ctx["gear_confirmed"] and args.command == "run" and args.start != STAGES[0]
    gear_pauses: list = []                     # (night, last stage done, what disagrees)
    ran_nights: set = set()
    outputs: dict = {}
    worst = EXIT_OK
    done_ok = []
    def scan_calibration_library():
        if ctx.get("scanned"):
            return
        from astrocore.calib_library import scan_library
        rep.say("Scanning the calibration library ...")
        ctx["library_sets"], warns = scan_library(library, gen, cache,
                                                  progress=lambda d, t: rep.progress(d, t, "calibration library"))
        ctx["scanned"] = True
        cache.save()
        for w in warns:
            rep.warning(w)
        rep.info(f"calibration library: {len(ctx['library_sets'])} sets in "
                 f"{', '.join(sorted({Path(x.folder).relative_to(library).parts[0] for x in ctx['library_sets']}) or gen['calibration_dirs'])}")

    try:
        plans = {}
        for sess in sessions if night_stages else []:
            plans[id(sess)] = _night_plan(sess, night_stages)
        if any(p[0][0] == "inventory" for p in plans.values()):
            scan_calibration_library()
        for sess in sessions if night_stages else []:
            these, missing = plans[id(sess)]
            if resuming_confirmed and these[0] != STAGES[0]:
                folders = run_folders(sess.base)
                if folders and night_has(folders[-1], these[-1]):
                    rep.info(f"{sess.name}: already done up to {these[-1]} in {folders[-1].name}; skipped")
                    continue
            ran_nights.add(sess.name)
            _start_night(sess, these, missing, args.overwrite, rep)
            status, w = _run_night(sess, these, ctx, settings, rep, outputs, gear_pauses)
            worst = max(worst, w)
            if status == "ok":
                done_ok.append(sess)
            rep.session_done(status, sess.out)
        comb_stages = [s for s in first_pass if s in COMBINED_STAGES]
        if resuming_confirmed:
            _confirm_nights([s for s in sessions if s.name not in ran_nights])
        paused_names = {n for n, _st, _m in gear_pauses}
        worst = max(worst, _run_combined(combined, comb_stages, ctx, settings, rep, args.overwrite, ran_nights,
                                         paused_names, resuming_confirmed, outputs, done_ok))
    except Exception as e:  # noqa: BLE001 - report any failure as an event
        return clitools.failed(rep, e, outputs)

    return _end_of_run(rep, root, ctx, gen, stages, pause_at, gear_pauses, worst, outputs, done_ok)
