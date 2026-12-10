"""Command-line entry point (also the contract a GUI wrapper uses).

Commands
  info                      describe this tool as JSON (stages, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  inventory --root DIR      stage 1: sort and grade frames (by the comet), plan calibration
  calibrate --root DIR      stage 2: master bias/dark/flat (astrocore's, shared library masters)
  locate --root DIR         stage 3: comet and stars in every frame; star and comet alignment; JPL Horizons
  stack --root DIR          stage 4: star-aligned stack (comet left out) and comet-aligned stack (stars left out)
  finish --root DIR         stage 5: composite, comet without stars, coma structure, chart, animation
  run --root DIR            all stages; --review pauses after the inventory and after locate; --from STAGE resumes

Observing plans (formerly `cometproc plan`) are made by astroplan, next to cometproc in _tools.

Common options
  --root DIR        photo library or one comet folder (only ever read)
  --target DIR      process only this comet folder (repeatable)
  --night DATE      process only this night, YYYY-MM-DD (repeatable)
  --out DIR         results folder for a single night
  --config FILE     JSON settings (see init-config)
  --site LAT,LON    observing site for JPL Horizons (degrees; west negative)
  --designation D   the comet, e.g. "C/2022 E3" (default: from the folder name)
  --set S.K=V       change one setting
  --json            machine-readable events on stdout, one JSON object per line

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments, 3 paused for review (or a gear check), 4 stage failed.
"""
from __future__ import annotations

import argparse
import json
import traceback
from pathlib import Path

from . import __version__
from astrocore import clitools
from .config import deepsky_settings, describe_settings, load_config, write_default_config
from .sessions import STAGES, plan_run_folder, resolve_calibration, resolve_stacks, reuse_earlier_stages, \
    run_folders, stage_done

TOOL = "cometproc"
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Comet processing", "category": "comet",
        "description": "Sorts and grades DSLR/mirrorless raw frames of a comet by the comet itself, calibrates them, "
                       "finds the comet and the stars in every frame, and stacks them twice: on the stars (comet "
                       "left out) and on the comet (stars left out). Finishes a composite with sharp stars and a "
                       "sharp comet, the comet without stars, coma/tail structure (Larson-Sekanina, 1/rho, radial), "
                       "a chart with north and the Sun's direction from JPL Horizons, and a motion animation.",
        "input": {"kind": "folder", "contains": "comet folders named by designation (C2020 F3 ..., 12P ...) with "
                                                "camera raw files; calibration library in Cameras\\"},
        "default_out": "<library>/_processed/<comet folder>/<YYYY-MM-DD>_processed-<YYYYMMDD-HHMM>_v<version>",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["inventory", "locate"],
        "commands": ["info", "init-config"] + STAGES + ["run", "list", "lightcurve"],
        "extra_commands": [{"name": "list", "title": "List comets and nights",
                            "description": "What a run would process: every comet folder and its nights, and "
                                           "which have results already. Pick some with --only.",
                            "root": "required", "outputs": "printed only (nothing is written)"},
                           {"name": "lightcurve", "title": "Light curve across nights",
                            "description": "Each comet's brightness and Afρ over all its processed nights (the "
                                           "newest results of each), and the magnitude law m = H + 5 log Δ + "
                                           "2.5 n log r fitted to them. Also made after a run that finished "
                                           "two or more nights.",
                            "root": "required",
                            "outputs": "<library>/_processed/<comet folder>/lightcurve_processed-<YYYYMMDD-HHMM>"
                                       "_v<version>/ (lightcurve.png, .csv, .json, .txt)"}],
        "choose": {"command": "list", "option": "--only", "title": "Choose comets and nights",
                   "help": "Tick whole comet folders, or single nights."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "review_needed", "session_done", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments",
                       "3": "paused for review", "4": "stage failed"},
        "requires": ["astrocore >= 1.1.8 (next to cometproc in _tools)"],
        "settings": describe_settings(),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Comet image processing pipeline.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write default settings to a JSON file")
    ic.add_argument("file", type=Path)

    def common(sp):
        sp.add_argument("--root", type=Path, required=True, help="photo library or one comet folder")
        sp.add_argument("--target", type=Path, action="append", default=None, help="only this comet folder")
        sp.add_argument("--night", action="append", default=None, metavar="YYYY-MM-DD", help="only this night")
        sp.add_argument("--only", action="append", default=None, metavar="ID",
                        help="process exactly this: a comet folder name, or FOLDER/YYYY-MM-DD for one of its "
                             "nights (repeatable; see the list command)")
        clitools.add_output_args(sp, "results folder for a single night")
        sp.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site for JPL Horizons")
        clitools.add_site_name_arg(sp)
        sp.add_argument("--designation", default=None, help='the comet, e.g. "C/2022 E3"')
        clitools.add_set_arg(sp, "change one setting (repeatable; the value is JSON, else text)")
        clitools.add_gear_args(sp, "the one matching each night's camera, lens and folder", "carry on when the frames or the measured image scale disagree with the gear setup")
        return sp
    for st, hlp in [("inventory", "stage 1: sort and grade frames, plan calibration"),
                    ("calibrate", "stage 2: build master bias/dark/flat"),
                    ("locate", "stage 3: comet and stars in every frame, alignment, ephemeris"),
                    ("stack", "stage 4: star-aligned and comet-aligned stacks"),
                    ("finish", "stage 5: composite, starless comet, structure, chart, animation")]:
        common(sub.add_parser(st, help=hlp))
    run = common(sub.add_parser("run", help="run all stages"))
    run.add_argument("--review", action="store_true", help="pause after the inventory and after locate")
    run.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0], help="first stage to run")
    clitools.add_list_parser(sub, "list the comet folders and nights a run would process (pick some with --only)",
                             "photo library or one comet folder")
    lc = sub.add_parser("lightcurve", help="each comet's brightness and Afρ across its processed nights")
    lc.add_argument("--root", type=Path, required=True, help="photo library or one comet folder")
    lc.add_argument("--only", action="append", default=None, metavar="FOLDER",
                    help="only this comet folder (repeatable)")
    lc.add_argument("--config", type=Path, default=None, help="JSON settings file")
    clitools.add_set_arg(lc)
    lc.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    lc.add_argument("--overwrite", action="store_true", help="write into the newest light-curve folder")
    return p


def _settings(args, folder_cfg: dict | None = None) -> dict:
    """defaults < --config file < the comet folder's cometproc.json < command-line options."""
    over: dict = {}
    if getattr(args, "workers", None):
        for sec in ("general", "calibrate", "stack"):
            over.setdefault(sec, {})["workers"] = args.workers
    if getattr(args, "review", False):
        over.setdefault("general", {})["review"] = True
    if getattr(args, "site", None):
        parts = [float(v) for v in str(args.site).split(",")]
        if len(parts) < 2:
            raise ValueError("--site needs LAT,LON")
        over.setdefault("site", {}).update(latitude=parts[0], longitude=parts[1])
        if len(parts) > 2:
            over["site"]["elevation_m"] = parts[2]
    if getattr(args, "site_name", None):
        over.setdefault("site", {})["name"] = args.site_name
    if getattr(args, "designation", None):
        over.setdefault("ephemeris", {})["designation"] = args.designation
    from astrocore.settings import apply_sets
    apply_sets(over, getattr(args, "sets", None))
    base = load_config(args.config)
    if folder_cfg:
        base = load_config(None, _merge_into(base, folder_cfg))
    return load_config(None, _merge_into(base, over))


def _merge_into(base: dict, extra: dict) -> dict:
    from .config import _merge
    return _merge(base, extra)


FOLDER_CONFIG = "cometproc.json"


def folder_config(target: Path) -> dict | None:
    """Settings kept with the photos: <comet folder>\\cometproc.json (designation, site, clock ...).
    Gear (camera, optics) comes only from the shared gear file; such sections here are ignored."""
    from .config import strip_legacy
    p = Path(target) / FOLDER_CONFIG
    if not p.exists():
        return None
    return strip_legacy(json.loads(p.read_text(encoding="utf-8")), str(p))


PLAN_MOVED = ("cometproc plan has moved to astroplan (in _tools next to cometproc), which plans comets and every "
              "other kind of target. For example:\n"
              '  astroplan plan --target "C/2023 A3" --site 51.48,-0.01 --root "D:\\Astrophotos"\n'
              "or use AstroProc's Planner tab.")


def _run_stages(mine: list[str], sess, ctx: dict, settings: dict, dsk: dict, rep, library_sets, show_traceback: bool,
                outputs: dict, gear_pauses: list) -> tuple[str, int]:
    """The night's stages in turn, until one pauses for the gear check or fails: (status, worst exit)."""
    from astrocore.sessions import write_session_info
    worst = EXIT_OK
    status = "ok"
    for st in mine:
        try:
            code, res = run_stage(st, sess, ctx, settings, dsk, rep, library_sets)
        except Exception as e:  # noqa: BLE001
            rep.error(f"{st} failed: {type(e).__name__}: {e}")
            if show_traceback:
                traceback.print_exc()
            code, res = EXIT_FAILED, {}
        if code == EXIT_PAUSED:
            done_st = st
            if res.get("gear_pause_before"):
                done_st = STAGES[STAGES.index(st) - 1]
            else:
                write_session_info(sess, TOOL, __version__, None, [st])
            outputs.setdefault(sess.name, {})[st] = res.get("outputs", res.get("out"))
            gear_pauses.append((sess.name, done_st, res.get("gear_pause") or []))
            status = "paused"
            break
        if code != EXIT_OK:
            worst = max(worst, code)
            status = "failed" if code == EXIT_FAILED else "nothing"
            break
        write_session_info(sess, TOOL, __version__, None, [st])
        outputs.setdefault(sess.name, {})[st] = res.get("outputs", res.get("out"))
    return status, worst


def _extract_videos(root: Path, dsk: dict, settings: dict, rep) -> None:
    """Videos in the comet folders become frames (averaged) under _processed\\<comet>\\_video_frames\\."""
    import os
    from astrocore import readers
    from astrocore.sessions import is_target_name
    gen = settings["general"]
    cands = [root] if is_target_name(root.name, dsk["general"]) else []
    for dirpath, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(("_", ".")) and d not in gen["calibration_dirs"]]
        cands += [Path(dirpath) / d for d in dirs if is_target_name(d, dsk["general"])]
    for t in cands:
        if readers.has_video(t):
            readers.extract_videos(t, readers.VIDEO_ROOT, settings, rep)


def _list(root: Path, sessions, rep) -> int:
    """The list command: the comet folders and nights, and which have results."""
    from astrocore.choose import emit_items, session_items
    from .sessions import has_outputs as comet_has, run_folders as comet_runs

    def newest_done(s):
        return next((f.name for f in reversed(comet_runs(s.base))
                     if any(comet_has(f, st) for st in ("stack", "locate", "inventory"))), None)
    rep.run_start(["list"], root, root, [])
    emit_items(rep, session_items(sessions, newest_done), root)
    rep.run_done("ok" if sessions else "nothing", {})
    return EXIT_OK if sessions else EXIT_NOTHING


def _end_of_run(args, rep, root: Path, ctx: dict, gen: dict, settings: dict, base_settings: dict, sessions,
                stages: list[str], todo: list[str], pause_at: str | None, gear_pauses: list, worst: int,
                outputs: dict) -> int:
    """The run's last word: a gear check or a review to pause for (and how to go on); else the
    light curves of the comets finished, and done."""
    if gear_pauses and worst in (EXIT_OK, EXIT_NOTHING):
        first = min(STAGES.index(st) for _n, st, _m in gear_pauses)
        nxt = STAGES[first + 1]
        cmd = f'{clitools.command(TOOL)} run --root "{root}" --from {nxt}'
        if ctx["gear_setup"] and ctx["gear_setup"] != "auto":
            cmd += f' --gear-setup "{ctx["gear_setup"]}"'
        cmd += " --gear-confirmed" + (" --review" if gen["review"] else "")
        what = " | ".join(f"{n} (after {st}): " + "; ".join(m) for n, st, m in gear_pauses)
        return clitools.paused(rep, f"Gear check: {what}. To use this gear anyway, continue with: {cmd}  -- or run "
                                    "again with another gear setup (or fix the setup in AstroProc's Gear tab)", outputs)
    if worst == EXIT_OK and pause_at:
        nxt = stages[stages.index(pause_at) + 1]
        cmd = f'{clitools.command(TOOL)} run --root "{root}" --from {nxt} --review'
        what = {"inventory": "check contact_sheets\\, manifest.csv (cls) and calibration_plan.csv",
                "locate": "check track.jpg (the comet's path against the stars) and track.csv"}[pause_at]
        cc = ctx.get("calcheck", {}) if pause_at == "inventory" else {}
        if cc:
            what += (" -- calibration check (calibration_check in summary.json): "
                     + ", ".join(f"{n} {k} warning{'s' if k > 1 else ''}" for n, k in cc.items()))
        return clitools.paused(rep, f"{what}; then continue with: {cmd}", outputs)
    if "finish" in todo and settings["lightcurve"]["enabled"]:
        finished = {Path(s.base).parent for s in sessions if s.name in outputs and "finish" in outputs[s.name]}
        for cdir in sorted(finished):
            lc = _lightcurve_one(cdir, base_settings, rep, args.overwrite, auto=True)
            if lc and lc.get("status") == "ok":
                outputs.setdefault(f"{cdir.name} light curve", {})["lightcurve"] = lc["outputs"]
    rep.run_done("ok" if worst == EXIT_OK else ("nothing" if worst == EXIT_NOTHING else "error"), outputs)
    return worst


def main(argv: list[str] | None = None) -> int:
    import sys
    raw = sys.argv[1:] if argv is None else list(argv)
    if raw[:1] == ["plan"]:                       # moved to astroplan: say where it went
        print(PLAN_MOVED, file=sys.stderr)
        return EXIT_ARGS
    args = build_parser().parse_args(argv)
    code = clitools.info_or_init(args, tool_info, write_default_config)
    if code is not None:
        return code

    from astrocore.events import Reporter
    rep = Reporter(TOOL, json_mode=args.json)
    settings = clitools.settings_or_error(rep, _settings, args)
    if settings is None:
        return EXIT_ARGS
    dsk = deepsky_settings(settings)
    _warn_ignored(rep)
    root = args.root
    if not clitools.root_or_error(rep, root):
        return EXIT_ARGS
    gen = settings["general"]
    if args.command == "lightcurve":
        return lightcurve_command(args, root, settings, dsk, rep)
    from astrocore.exifcache import ExifCache
    from astrocore.sessions import library_root, resolve_sessions, write_session_info
    lib0 = library_root(root, dsk["general"])
    cache = ExifCache(lib0 / gen["output_dirname"] / "_calibration" / TOOL / "exif_cache.json")
    # videos in comet folders become frames (averaged) under _processed\<comet>\_video_frames\
    from astrocore import readers
    readers.VIDEO_ROOT = lib0 / gen["output_dirname"]
    if args.command in ("run", "inventory"):
        _extract_videos(root, dsk, settings, rep)
    try:
        library, sessions, _ = resolve_sessions(root, dsk, cache, getattr(args, "out", None),
                                                getattr(args, "target", None), getattr(args, "night", None),
                                                progress=lambda d, t: rep.progress(d, t, "reading dates"),
                                                only=getattr(args, "only", None))
    except ValueError as e:
        rep.error(str(e))
        return EXIT_ARGS
    finally:
        cache.save()
    if args.command == "list":
        return _list(root, sessions, rep)
    stages = STAGES[STAGES.index(args.start):] if args.command == "run" else [args.command]
    rep.run_start(stages, root, library / gen["output_dirname"], [s.as_dict() for s in sessions])
    if not sessions:
        rep.warning(f"no comet folders with raw files found under {root} (folder names starting with a "
                    "designation such as 'C2020 F3 NEOWISE' or '12P Pons-Brooks', or listed in general.target_include)")
        rep.run_done("nothing", {})
        return EXIT_NOTHING
    pause_at = None
    if args.command == "run" and gen["review"]:
        pause_at = next((st for st in stages[:-1] if st in gen["review_points"]), None)
    todo = stages[:stages.index(pause_at) + 1] if pause_at else stages

    ctx = {"library": library, "library_sets": None, "gear_setup": getattr(args, "gear_setup", "auto"),
           "gear_confirmed": bool(getattr(args, "gear_confirmed", False))}
    gear_pauses: list[tuple[str, str, list[str]]] = []     # (session, stage, what disagrees)

    def library_sets():
        if ctx["library_sets"] is None:
            from astrocore.calib_library import scan_library
            rep.say("Scanning the calibration library ...")
            ctx["library_sets"], warns = scan_library(library, dsk["general"], cache,
                                                      progress=lambda d, t: rep.progress(d, t, "calibration library"))
            cache.save()
            for w in warns:
                rep.warning(w)
            rep.info(f"calibration library: {len(ctx['library_sets'])} sets")
        return ctx["library_sets"]

    worst = EXIT_OK
    outputs: dict = {}
    base_settings, base_dsk = settings, dsk
    for sess in sessions:
        settings, dsk = base_settings, base_dsk
        try:
            fc = folder_config(sess.target)
            if fc:
                settings = _settings(args, fc)
                dsk = deepsky_settings(settings)
                rep.info(f"{sess.name}: settings from {Path(sess.target) / FOLDER_CONFIG}")
            _warn_ignored(rep)
        except (OSError, ValueError, json.JSONDecodeError) as e:
            rep.error(f"bad {FOLDER_CONFIG} in {sess.target}: {e}")
            worst = max(worst, EXIT_ARGS)
            continue
        # resuming (--from X): a night without results of an earlier stage runs that stage first
        mine = list(todo)
        folders = run_folders(sess.base)
        latest = folders[-1] if folders else None
        if ctx["gear_confirmed"] and args.command == "run" and mine[0] != "inventory" and latest is not None \
                and stage_done(latest, todo[-1]):
            rep.info(f"{sess.name}: already done up to {todo[-1]} in {latest.name}; skipped")
            continue
        if mine[0] != "inventory":
            for st in STAGES[:STAGES.index(mine[0])]:
                if latest is None or not stage_done(latest, st):
                    mine = STAGES[STAGES.index(st):STAGES.index(todo[-1]) + 1]
                    rep.info(f"{sess.name}: no {st} results yet, running from {st}")
                    break
        out, source = plan_run_folder(sess.base, mine, __version__, args.overwrite,
                                      stamp_first=not getattr(sess, "fixed_out", False))
        reused = {}
        if source is not None and out != source and mine[0] != "inventory":
            reused = reuse_earlier_stages(out, source, mine[0])
        sess.out = out
        write_session_info(sess, TOOL, __version__, reused, [])
        rep.session_start(sess.name, sess.target, out, sess.night)
        status, w = _run_stages(mine, sess, ctx, settings, dsk, rep, library_sets, not args.json, outputs,
                                gear_pauses)
        worst = max(worst, w)
        rep.session_done(status, out)
    return _end_of_run(args, rep, root, ctx, gen, settings, base_settings, sessions, stages, todo, pause_at,
                       gear_pauses, worst, outputs)


def _lightcurve_one(cdir: Path, settings: dict, rep, overwrite: bool, auto: bool = False) -> dict | None:
    """One comet's light curve as its own session ("<comet> light curve"). auto (after a run): only
    with lightcurve.min_nights nights that have magnitudes."""
    from .lightcurve import build, night_rows
    if auto:
        rows, _ = night_rows(cdir)
        n = sum(1 for r in rows if r["m1"] is not None)
        if n < int(settings["lightcurve"]["min_nights"]):
            return None
    rep.session_start(f"{cdir.name} light curve", cdir, cdir, None)
    try:
        res = build(cdir, settings, __version__, rep, overwrite)
    except Exception as e:  # noqa: BLE001
        rep.error(f"light curve of {cdir.name} failed: {type(e).__name__}: {e}")
        rep.session_done("failed", cdir)
        return {"status": "failed"}
    if res["status"] != "ok":
        rep.warning(res["message"])
    rep.session_done(res["status"], res.get("out", cdir))
    return res


def lightcurve_command(args, root: Path, settings: dict, dsk: dict, rep) -> int:
    from astrocore.sessions import is_target_root, library_root
    from .lightcurve import comet_dirs
    library = library_root(root, dsk["general"])
    only = list(args.only or [])
    if is_target_root(root, dsk["general"]) and not only:
        only = [root.name]
    dirs = comet_dirs(library, settings, only or None)
    rep.run_start(["lightcurve"], root, library / settings["general"]["output_dirname"],
                  [{"name": f"{d.name} light curve", "base": str(d)} for d in dirs])
    if not dirs:
        rep.warning(f"no comet results under {library / settings['general']['output_dirname']}"
                    + (f" for {', '.join(only)}" if only else "") + ": run cometproc on the comet's nights first")
        rep.run_done("nothing", {})
        return EXIT_NOTHING
    outputs, worst = {}, EXIT_OK
    for d in dirs:
        res = _lightcurve_one(d, settings, rep, args.overwrite)
        if res and res.get("status") == "ok":
            outputs[f"{d.name} light curve"] = {"lightcurve": res["outputs"]}
        elif res and res.get("status") == "failed":
            worst = EXIT_FAILED
    status = "ok" if outputs and worst == EXIT_OK else ("error" if worst else "nothing")
    rep.run_done(status, outputs)
    return worst if worst else (EXIT_OK if outputs else EXIT_NOTHING)


_WARNED: set[str] = set()


def _warn_ignored(rep) -> None:
    """Old gear settings (camera.*, optics.*) found in a settings file: say once that they're ignored."""
    from .config import IGNORED
    clitools.warn_ignored(rep, IGNORED, _WARNED, "settings no longer used: the gear comes only from the shared gear file (AstroProc's Gear "
                    "tab)")


def _gear(sess, ctx: dict, rep) -> dict:
    """The night's gear from the shared gear file, checked against the frames (gearcheck)."""
    from . import gearcheck
    g = gearcheck.prepare(sess.out, sess.target, ctx["gear_setup"], ctx["gear_confirmed"], rep)
    rep.info(f"{sess.name}: {gearcheck.summary(g)}")
    for m in g["mismatches"]:
        rep.warning(f"{sess.name}: gear: {m}" + (" (confirmed)" if ctx["gear_confirmed"] else ""))
    return g


def _health(sess, stage: str, dsk: dict, rep) -> dict:
    """The session health report (astrocore.health): the night as a timeline, from the inventory's
    numbers per frame and, after locate, the drift and the stars' brightness. Only reports; returns
    its outputs (none when nothing was written)."""
    from astrocore import health
    return health.night(sess.out, "cometproc", stage, rep, sess.name, dsk).get("outputs", {})


def _advice(sess, rep) -> dict:
    """The capture advice (astrocore.advisor): what to change next time, from locate's numbers
    (sub length against the read noise, dithering, sampling, the comet's motion). Only advice;
    returns its outputs (none when nothing was written)."""
    from astrocore import advisor
    return advisor.night(sess.out, "cometproc", rep, sess.name).get("outputs", {})


def _history(sess, ctx: dict, settings: dict, rep) -> dict:
    """The optics history (astrocore.history): this night's row in the library's
    _processed\\_calibration\\optics_history.csv (after locate, with the measured image scale), and a
    flag when the setup's stars have drifted against its earlier nights. Only reports."""
    from astrocore import history
    return history.night(sess.out, TOOL, __version__, history.processed_dir(ctx["library"], settings), rep,
                         sess.name, sess.object, sess.night).get("outputs", {})


def run_stage(st: str, sess, ctx: dict, settings: dict, dsk: dict, rep, library_sets) -> tuple[int, dict]:
    out = sess.out
    if st == "inventory":
        from .inventory import print_summary, run_inventory
        rep.stage_start("inventory", total=len(sess.files), text="sorting and grading frames, planning calibration")
        s = run_inventory(sess, out, settings, dsk, library_sets(), reporter=rep)
        if s.get("status") != "ok":
            rep.warning(f"nothing to process: {s.get('status')}")
            rep.stage_done(s, {})
            return EXIT_NOTHING, s
        if not rep.json_mode:
            print_summary(s, file=rep.human)
        for w in s["warnings"]:
            rep.emit("message", level="warning", message=w)
        n = sum(f.get("level") == "warning" for f in s.get("calibration_check", []))
        if n:
            ctx.setdefault("calcheck", {})[sess.name] = n
        s["outputs"].update(_health(sess, "inventory", dsk, rep))
        if not s["counts"].get("light"):
            rep.stage_done({k: s[k] for k in ("counts", "light_groups", "calibration_plan")}, s["outputs"])
            return EXIT_NOTHING, s
        g = _gear(sess, ctx, rep)
        s["outputs"]["gear"] = str(out / "gear.json")
        rep.stage_done({**{k: s[k] for k in ("counts", "light_groups", "calibration_plan")},
                        "gear": {k: g.get(k) for k in ("setup", "how", "focal_mm", "pixel_um",
                                                       "expected_scale_arcsec_px", "mismatches")}}, s["outputs"])
        if g["mismatches"] and not ctx["gear_confirmed"]:
            return EXIT_PAUSED, {**s, "gear_pause": g["mismatches"]}
        return EXIT_OK, s
    if st == "calibrate":
        from astrocore.calibrate import run_calibrate
        for name in ("manifest.csv", "calibration_plan.csv", "calibration_sets.json"):
            if not (out / name).exists():
                rep.error(f"no {name} in {out}; run the inventory first")
                return EXIT_FAILED, {}
        rep.stage_start("calibrate", text="building master calibration frames")
        s = run_calibrate(out, ctx["library"], dsk, reporter=rep)
        rep.stage_done({"masters": s["masters"], "by_kind": s["by_kind"], "reused": s["reused"]}, s["outputs"])
        return EXIT_OK, s
    if st == "locate":
        from .locate import run_locate
        cal = resolve_calibration(out)
        if cal is None:
            rep.error(f"no calibration for {out}; run the calibrate stage first")
            return EXIT_FAILED, {}
        g = _gear(sess, ctx, rep)
        if g["mismatches"] and not ctx["gear_confirmed"]:      # before locate (resumed with --from)
            return EXIT_PAUSED, {"gear_pause": g["mismatches"], "gear_pause_before": True,
                                 "outputs": {"gear": str(out / "gear.json")}}
        rep.stage_start("locate", text="finding the comet and the stars, aligning")
        s = run_locate(out, cal, settings, rep, sess, ctx["library"])
        if s.get("status") != "ok":
            for n in s.get("notes", []):
                rep.info(n)
            rep.warning(f"nothing to stack: {s.get('status')}")
            rep.stage_done(s, {})
            return EXIT_NOTHING, s
        for n in s["notes"]:
            rep.info(n)
        from . import gearcheck
        sky = s.get("sky") or {}
        how = {"plate solve": "the plate solve",
               "comet motion": "the comet's motion and JPL Horizons"}.get(sky.get("orientation_from"), "the frames")
        g = gearcheck.read(out)
        msg = gearcheck.scale_check(g, sky.get("measured_scale_arcsec_px"), how)
        if g.get("scale_pick_note"):
            rep.info("gear: " + g["scale_pick_note"])
        if msg:
            g["mismatches"] = g.get("mismatches", []) + [msg]
        try:
            frame_list = json.loads((out / "locate.json").read_text(encoding="utf-8")).get("frame_list") or []
        except (OSError, ValueError):
            frame_list = []
        for m in gearcheck.frame_focal(out, g, frame_list, rep):
            rep.warning("gear: " + m)
        gearcheck.write(out, g)
        s["outputs"].update(_health(sess, "locate", dsk, rep))
        s["outputs"].update(_advice(sess, rep))
        s["outputs"].update(_history(sess, ctx, settings, rep))
        rep.stage_done({**{k: s[k] for k in ("frames", "by_method", "star_stack", "motion", "sky", "comet")},
                        "gear": {k: g.get(k) for k in ("setup", "how", "expected_scale_arcsec_px",
                                                       "measured_scale_arcsec_px", "implied_focal_mm", "scale_off",
                                                       "frame_focal", "scale_pick")}},
                       {**s["outputs"], "gear": str(out / "gear.json"),
                        **({"focal_lengths": str(out / gearcheck.FOCAL_CSV)} if g.get("frame_focal") else {}),
                        "images": [s["outputs"]["track_image"]] if s["outputs"]["track_image"] else []})
        if msg:
            rep.warning("gear: " + msg)
            if not ctx["gear_confirmed"]:
                return EXIT_PAUSED, {**s, "gear_pause": [msg]}
        return EXIT_OK, s
    if st == "stack":
        from .stack import run_stack
        cal = resolve_calibration(out)
        if cal is None or not (out / "locate.json").exists():
            rep.error(f"no calibration or locate.json in {out}; run the earlier stages first")
            return EXIT_FAILED, {}
        rep.stage_start("stack", text="star-aligned and comet-aligned stacks")
        s = run_stack(out, cal, settings, rep, sess.object)
        if s.get("status") != "ok":
            rep.stage_done(s, {})
            return EXIT_NOTHING, s
        rep.stage_done({"frames": s["frames"], "star_stack": s["star_stack"], "animation": s["animation"]},
                       {"stacks": str(out / "stacks"), "images": s["images"]})
        return EXIT_OK, s
    if st == "finish":
        from .finish import run_finish
        sd = resolve_stacks(out)
        if sd is None or not (out / "locate.json").exists():
            rep.error(f"no stacks for {out}; run the stack stage first")
            return EXIT_FAILED, {}
        rep.stage_start("finish", text="composite, comet without stars, structure, chart, animation")
        s = run_finish(out, sd, settings, rep, sess.object)
        for n in s["notes"]:
            rep.info(n)
        rep.stage_done({"crop": s["crop"], "notes": s["notes"]}, {"finished": s["out"], "images": s["images"]})
        if not rep.json_mode:
            print(f"\nFinished pictures: {s['out']}", file=rep.human)
        return EXIT_OK, s
    raise ValueError(st)
