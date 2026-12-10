"""Command-line entry point (also the contract a GUI wrapper uses).

Commands
  info                      describe this tool as JSON (stages, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  inventory --root DIR      stage 1: scan, classify, triage (total, annular or partial eclipse)
  calibrate --root DIR      stage 2: master bias/dark/flat (needs stage 1)
  hdr --root DIR            stage 3: HDR corona (total) or ring of fire and beads (annular)
  composite --root DIR      stage 4: partial-phase composites
  timelapse --root DIR      stage 5: timelapse videos
  run --root DIR            all stages in order; --from STAGE resumes

Common options
  --root DIR      photo library or one eclipse folder (only ever read)
  --session DIR   process only this eclipse folder (repeatable)
  --out DIR       results folder for a single session
                  (default: <library>\\_processed\\Solar Eclipse\\<YYYY-MM-DD>)
  --config FILE   JSON settings (see init-config)
  --json          machine-readable events on stdout, one JSON object per line
  --review        pause after the inventory so you can check the sorting
  --set S.K=V     change one setting (repeatable)
  --gear-setup S  the gear setup from the shared gear file (AstroProc's Gear tab);
                  auto (default) = matched per session (folder, lens focal length,
                  the camera's locked setup)
  --gear-confirmed  carry on when the frames disagree with the gear setup

Gear check: the setup is compared with the frames' EXIF and with the image scale
measured from the eclipse (the Moon's or the Sun's radius in pixels against its
apparent size from the ephemeris), and after the composite with the mirroring the
eclipse's geometry shows (when it clearly shows it); when they disagree the run pauses
(exit 3) with the command that continues it (--gear-confirmed). See gearcheck.py.

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments, 3 paused for review
(or a gear check), 4 stage failed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from astrocore import clitools
from .config import describe_settings, load_config, write_default_config
from astrocore.events import Reporter
from .sessions import (pick_sessions, plan_run_folder, record_gear, record_session, resolve_calibration, resolve_sessions,
                       reuse_earlier_stages,
                       run_folders, stages_done, write_session_info)

TOOL = "eclipseproc"
STAGES = ["inventory", "calibrate", "hdr", "composite", "timelapse"]   # grows as stages are added
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Solar and lunar eclipse processing",
        "category": "eclipse",
        "description": "Sorts, calibrates and processes DSLR/mirrorless raw frames of a solar eclipse "
                       "(total, annular or partial) or a lunar eclipse: HDR corona, ring of fire or HDR Moon, "
                       "phase composites, timelapse videos. The gear comes from the shared gear file "
                       "(AstroProc's Gear tab) and is checked against the frames.",
        "requires": ["astrocore >= 1.1.8 (next to eclipseproc in _tools)"],
        "input": {"kind": "folder", "contains": "camera raw files (CR2, CR3, NEF, ARW, DNG ...)"},
        "default_out": "<library>/_processed/Solar Eclipse/<YYYY-MM-DD>_processed-<YYYYMMDD-HHMM>_v<version>",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["inventory"],
        "commands": ["info", "init-config", "inventory", "calibrate", "hdr", "composite", "timelapse", "run", "list"],
        "extra_commands": [{"name": "list", "title": "List eclipses",
                            "description": "What a run would process: every solar and lunar eclipse folder, and "
                                           "which have results already. Pick some with --only.",
                            "root": "required", "outputs": "printed only (nothing is written)"}],
        "choose": {"command": "list", "option": "--only", "title": "Choose eclipses",
                   "help": "Tick the eclipses to process."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "session_done", "review_needed", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments",
                       "3": "paused for review (or a gear check)", "4": "stage failed"},
        "settings": describe_settings(),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Solar eclipse image processing pipeline.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write default settings to a JSON file")
    ic.add_argument("file", type=Path, metavar="FILE", help="JSON file to write")

    def common(sp):
        sp.add_argument("--root", type=Path, required=True, metavar="DIR",
                        help="photo library (eclipse folders are found automatically) or one eclipse folder")
        sp.add_argument("--session", type=Path, action="append", default=None, metavar="DIR",
                        help="process only this eclipse folder (repeatable)")
        sp.add_argument("--only", action="append", default=None, metavar="ID",
                        help='process exactly this eclipse, e.g. "Solar Eclipse/2024-04-08", or every one of a '
                             'kind ("Lunar Eclipse") (repeatable; see the list command)')
        clitools.add_output_args(sp, "results folder for a single session (default "
                                     "<library>/_processed/<object>/<date>)", metavars=True)
        clitools.add_set_arg(sp, "change one setting, e.g. --set hdr.save_run_maps=true; the value is JSON, else "
                                 "text (repeatable)")
        clitools.add_gear_args(sp, "the one matched for each session (folder, lens focal length, the camera's "
                                   "locked setup)",
                               "carry on when the frames' EXIF or the measured image scale disagree with the gear setup")
        clitools.add_site_name_arg(sp)
        return sp

    inv = common(sub.add_parser("inventory", help="stage 1: scan, classify and triage frames"))
    inv.add_argument("--no-folder-hints", action="store_true",
                     help="ignore 'bias'/'dark'/'flat' in folder names; classify from pixels only")
    inv.add_argument("--no-sheets", action="store_true", help="skip contact sheets")
    common(sub.add_parser("calibrate", help="stage 2: build master bias/dark/flat"))
    hd = common(sub.add_parser("hdr", help="stage 3: HDR corona and contact images (total eclipse); ring of "
                                           "fire and Baily's beads (annular); nothing for a partial eclipse"))
    hd.add_argument("--resolution", choices=["full", "half"], default=None,
                    help="full (default) or half resolution (faster, less memory)")
    common(sub.add_parser("composite", help="stage 4: partial-phase composites (needs general.site_lat/lon "
                                             "for the Sun's sky track)"))
    common(sub.add_parser("timelapse", help="stage 5: timelapse videos (MP4, GIF) with the Sun held still"))
    run = common(sub.add_parser("run", help="run all stages"))
    run.add_argument("--review", action="store_true", help="pause after the inventory for review")
    clitools.add_list_parser(sub, "list the eclipses a run would process (pick some with --only)",
                             "photo library (eclipse folders are found automatically) or one eclipse folder",
                             metavars=True)
    run.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0],
                     help="first stage to run (e.g. resume after a review)")
    return p


def _settings(args) -> dict:
    over: dict = {}
    if getattr(args, "workers", None):
        over.setdefault("general", {})["workers"] = args.workers
        over.setdefault("calibrate", {})["workers"] = args.workers
    if getattr(args, "no_folder_hints", False):
        over.setdefault("inventory", {})["folder_hints"] = False
    if getattr(args, "no_sheets", False):
        over.setdefault("inventory", {})["contact_sheets"] = False
    if getattr(args, "resolution", None):
        over.setdefault("hdr", {})["resolution"] = args.resolution
    if getattr(args, "workers", None):
        over.setdefault("hdr", {})["workers"] = args.workers
    if getattr(args, "review", False):
        over.setdefault("general", {})["review_after_inventory"] = True
    if getattr(args, "site_name", None):
        over.setdefault("general", {})["site_name"] = args.site_name
    from astrocore.settings import apply_sets
    apply_sets(over, getattr(args, "sets", None))
    return load_config(args.config, over)


def _health(out: Path, rep: Reporter) -> dict:
    """The session health report (astrocore.health): cloud from the Sun's brightness in the
    partial phases, and gaps; session_health.md/.json beside the manifest. Only reports; returns
    its outputs."""
    from astrocore import health
    try:
        h = health.eclipse_report(out, "eclipseproc", out.name.split("_processed")[0])
        if not h["session"].get("frames"):
            return {}
        paths = health.write(out, h)
        health.log(h, rep)
        return paths
    except Exception as e:  # noqa: BLE001 - a report must not stop processing
        rep.info(f"session health not written ({type(e).__name__}: {e})")
        return {}


def _advice(out: Path, rep: Reporter) -> dict:
    """The capture advice (astrocore.advisor): what to change next time (the partial phases'
    exposure, the totality bracket's span), capture_advice.md/.json beside the manifest. Only
    advice; returns its outputs."""
    from astrocore import advisor
    return advisor.eclipse(out, "eclipseproc", rep, out.name.split("_processed")[0])


def stage_inventory(root: Path, out: Path, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from .inventory import InventoryConfig, print_summary, run_inventory

    rep.stage_start("inventory", text="sorting frames")
    s = run_inventory(InventoryConfig.from_settings(root, out, settings, reporter=rep))
    if s.get("status") != "ok":
        rep.warning(f"nothing to process: {s.get('status')}")
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    if not rep.json_mode:
        print_summary(s, file=rep.human)
    for w in s["warnings"]:
        rep.emit("message", level="warning", message=w)
    s["outputs"].update(_health(out, rep))
    s["outputs"].update(_advice(out, rep))
    rep.stage_done({k: s.get(k) for k in ("eclipse_type", "counts", "totality_window", "annular_window",
                                          "totality_exposures", "plate_scale")},
                   s["outputs"])
    return EXIT_OK, s


def stage_calibrate(root: Path, out: Path, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from .calibrate import run_calibrate

    manifest = out / "manifest.csv"
    if not manifest.exists():
        rep.error(f"no manifest at {manifest}; run the inventory first")
        return EXIT_FAILED, {}
    rep.stage_start("calibrate", text="building master calibration frames")
    s = run_calibrate(manifest, out, settings, reporter=rep)
    rep.say(f"Masters: {s['by_kind']}  ->  {s['outputs']['calibration']}")
    rep.stage_done({"masters": s["masters"], "by_kind": s["by_kind"]}, s["outputs"])
    return EXIT_OK, s


def _eclipse_type(out: Path) -> str:
    """total / annular / partial, as the inventory found it (older summaries: total)."""
    try:
        return json.loads((out / "summary.json").read_text(encoding="utf-8")).get("eclipse_type") or "total"
    except (OSError, ValueError):
        return "total"


def stage_hdr(root: Path, out: Path, settings: dict, rep: Reporter) -> tuple[int, dict]:
    if resolve_calibration(out) is None:
        rep.error(f"no calibration for {out}; run the calibrate stage first")
        return EXIT_FAILED, {}
    from .sessions import session_kind
    if session_kind(out) == "lunar":
        from .lunar import run_lunar
        rep.stage_start("hdr", text="lunar eclipse: merging each bracket into an HDR Moon")
        s = run_lunar(out, settings, reporter=rep)
        if s.get("status") == "nothing":
            rep.stage_done(s, {})
            return EXIT_NOTHING, s
        if s.get("status") != "ok":
            rep.stage_done(s, {})
            return EXIT_FAILED, s
        imgs = s["outputs"]["images"]
        rep.say(f"{len(s['moments'])} HDR moments; {len(imgs)} pictures in {out / 'lunar'}")
        rep.stage_done({"kind": "lunar", "setups": s["setups"], "moments": len(s["moments"]),
                        "picks": {k: v["cam_time"] for k, v in s["picks"].items()}},
                       {"lunar": str(out / "lunar"), "images": imgs, "report": str(out / "lunar" / "report.json")})
        return EXIT_OK, {"outputs": {"lunar": str(out / "lunar"), "images": imgs}}
    etype = _eclipse_type(out)
    if etype == "partial":
        rep.stage_start("hdr", text="partial eclipse: no corona or ring of fire; nothing to do in this stage")
        rep.stage_done({"eclipse_type": "partial", "skipped": True}, {})
        return EXIT_OK, {"outputs": {}}
    if etype == "annular":
        from .ring import run_ring
        rep.stage_start("hdr", text="annular eclipse: stacking the ring of fire, Baily's beads")
        s = run_ring(out, settings, reporter=rep)
        if s.get("status") == "nothing":
            rep.stage_done(s, {})
            return EXIT_NOTHING, s
        if s.get("status") != "ok":
            rep.stage_done(s, {})
            return EXIT_FAILED, s
        imgs = s["outputs"]["images"]
        rep.say(f"Ring of fire from {len(s['ring']['frames'])} frames; {len(imgs)} images in {out / 'ring'}")
        rep.stage_done({"eclipse_type": "annular", "ring_frames": len(s["ring"]["frames"]),
                        "motion": s["motion"], "beads": {k: len(v["frames"]) for k, v in s["beads"].items()}},
                       {"ring": str(out / "ring"), "images": imgs, "report": str(out / "ring" / "report.json")})
        return EXIT_OK, {"outputs": {"ring": str(out / "ring"), "images": imgs}}
    from .hdr import run_hdr

    rep.stage_start("hdr", text="aligning, stacking and merging the totality frames")
    s = run_hdr(out, settings, reporter=rep)
    if s.get("status") != "ok":
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    imgs = s["outputs"].get("images", [])
    rep.say(f"Dynamic range {s['dynamic_range_stops']:.1f} stops; {len(imgs)} images in {out / 'hdr'}")
    rep.stage_done({"frames": s["frames"], "alignment": s["alignment"].get("methods"),
                    "dynamic_range_stops": s["dynamic_range_stops"]},
                   {"hdr": str(out / "hdr"), "images": imgs, "report": str(out / "hdr" / "report.json")})
    return EXIT_OK, {"outputs": {"hdr": str(out / "hdr"), "images": imgs}}


def stage_composite(root: Path, out: Path, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from .composite import run_composite

    if resolve_calibration(out) is None:
        rep.error(f"no calibration for {out}; run the calibrate stage first")
        return EXIT_FAILED, {}
    from .sessions import session_kind
    if session_kind(out) == "lunar":
        from .lunar_composite import run_lunar_composite
        rep.stage_start("composite", text="lunar eclipse: camera clock and angle from Earth's shadow; the phases")
        s = run_lunar_composite(out, settings, reporter=rep)
    else:
        rep.stage_start("composite", text="stacking partial phases and composing them")
        s = run_composite(out, settings, reporter=rep)
    if s.get("status") == "nothing":
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    if s.get("status") != "ok":
        rep.stage_done(s, {})
        return EXIT_FAILED, s
    imgs = s.get("images", [])
    rep.say(f"{len(s['phases'])} phases; {len(imgs)} images in {out / 'composite'}")
    rep.stage_done({"phases": len(s["phases"]), "clock": s.get("clock"), "camera_angle": s.get("camera_angle")},
                   {"composite": str(out / "composite"), "images": imgs,
                    "report": str(out / "composite" / "report.json")})
    return EXIT_OK, {"outputs": {"composite": str(out / "composite"), "images": imgs}}


def stage_timelapse(root: Path, out: Path, settings: dict, rep: Reporter) -> tuple[int, dict]:
    from .timelapse import run_timelapse

    from .sessions import session_kind
    if session_kind(out) == "lunar":
        from .lunar_timelapse import run_lunar_timelapse
        rep.stage_start("timelapse", text="lunar eclipse: the Moon held still, Earth's shadow crossing it")
        s = run_lunar_timelapse(out, settings, reporter=rep)
    else:
        rep.stage_start("timelapse", text="building the timelapse videos")
        s = run_timelapse(out, settings, reporter=rep)
    if s.get("status") == "nothing":
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    if s.get("status") != "ok":
        rep.stage_done(s, {})
        return EXIT_FAILED, s
    files = s.get("files", [])
    rep.say(f"{len(files)} files in {out / 'timelapse'}")
    gifs = [f for f in files if str(f).lower().endswith(".gif")]      # animated previews for a GUI
    rep.stage_done({"videos": s.get("videos")},
                   {"timelapse": str(out / "timelapse"), "videos": files, "images": gifs,
                    "report": str(out / "timelapse" / "report.json")})
    return EXIT_OK, {"outputs": {"timelapse": str(out / "timelapse"), "videos": files}}


def _kind(out: Path) -> str:
    from .sessions import session_kind
    return session_kind(out)


def _resume(args, root: Path, nxt: str, ctx: dict, confirmed: bool) -> str:
    cmd = f"{clitools.command(TOOL)} run --root \"{root}\"" + "".join(f" --session \"{x}\"" for x in (args.session or [])) \
        + "".join(f" --only \"{x}\"" for x in (getattr(args, "only", None) or []))
    if args.config:
        cmd += f" --config \"{args.config}\""
    cmd += f" --from {nxt}"
    if ctx["choice"].lower() != "auto":
        cmd += f" --gear-setup \"{ctx['choice']}\""
    return cmd + (" --gear-confirmed" if confirmed else "")


_WARNED: set[str] = set()


def _warn_ignored(rep: Reporter) -> None:
    """Old settings found in a settings file: say once that they're ignored."""
    from .config import IGNORED, RETIRED
    new = [k for k in IGNORED if k not in _WARNED]
    _WARNED.update(new)
    gear = [k for k in new if k not in RETIRED]
    if gear:
        rep.warning("settings no longer used: the gear comes only from AstroProc's Gear tab (the shared gear "
                    "file)", items=gear)
    for k in new:
        if k in RETIRED:
            rep.warning(f"setting {k} is no longer used: {RETIRED[k]}")


def _gear_check(sess, ctx: dict, settings: dict, rep: Reporter, after: str = "inventory") -> list[str]:
    """The session's gear from the shared gear file, checked against its frames (gearcheck).
    after "inventory" (or "start", a run beginning at a later stage): the setup and its EXIF check,
    plus everything measured so far; "hdr" (lunar): the Moon's measured size; "composite": the
    mirroring. Returns what disagrees (what pauses the run)."""
    full = after in ("inventory", "start")
    from . import gearcheck
    from .sessions import resolve_composite, resolve_lunar
    out = sess.out
    sp = out / "summary.json"
    summary = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    if full:
        info = gearcheck.prepare(out, sess.source, ctx["choice"], ctx["confirmed"], rep)
        rep.info(f"{sess.name}: {gearcheck.summary(info)}")
        msgs = list(info["mismatches"])
        if _kind(out) != "lunar":
            msgs += gearcheck.solar_check(out, info, summary, settings)
    else:
        info = gearcheck.read(out) or gearcheck.prepare(out, sess.source, ctx["choice"], ctx["confirmed"], rep)
        msgs = []
    lun = resolve_lunar(out) if _kind(out) == "lunar" and after != "composite" else None
    if lun is not None and (lun / "report.json").exists():
        msgs += gearcheck.lunar_check(out, info, json.loads((lun / "report.json").read_text(encoding="utf-8")),
                                      summary, settings)
    warns: list[str] = []
    if full or after == "composite":
        pauses, warns = gearcheck.mirror_check(out, info)
        info["mismatches"] += pauses
        msgs += pauses
    # each frame's focal length: a warning when it changes (a refocus, spacing that slipped)
    if full and _kind(out) != "lunar" and summary:
        warns += gearcheck.solar_frame_focal(out, info, summary, settings)
    elif _kind(out) == "lunar" and (after == "composite" or (full and resolve_composite(out) is not None)):
        # after the composite, which finds the camera clock (at a run's start: an earlier composite)
        warns += gearcheck.lunar_frame_focal(out, info, settings)
    for g, ff in (info.get("frame_focal") or {}).items():
        if ff.get("focal_median_mm"):
            rep.info(f"{sess.name}: focal length per frame{'' if g == 'all' else ' (' + g + ')'}: median "
                     f"{ff['focal_median_mm']:.1f} mm, {ff['focal_p5_mm']:.1f}-{ff['focal_p95_mm']:.1f} mm "
                     f"(5th-95th percentile of {ff['frames']} frames, {ff['drift_pct']:.2f}%)")
    for m in info.get("measured", []):
        if m.get("implied_focal_mm"):
            rep.info(f"{sess.name}: image scale from {m['from']}: {m['measured_scale_arcsec_px']}\"/px, "
                     f"about {m['implied_focal_mm']} mm")
    if info.get("scale_pick_note") and (info.get("scale_pick") or {}).get("chosen"):
        rep.info(f"{sess.name}: gear: {info['scale_pick_note']}")
    info["confirmed"] = ctx["confirmed"]
    gearcheck.write(out, info)
    record_gear(out, gearcheck.short(info))
    for m in msgs:
        rep.warning(f"{sess.name}: gear: {m}" + (" (confirmed)" if ctx["confirmed"] else ""))
    for m in warns:
        rep.warning(f"{sess.name}: gear: {m}")
    return msgs


STAGE_FUNCS = {"inventory": stage_inventory, "calibrate": stage_calibrate, "hdr": stage_hdr,
               "composite": stage_composite, "timelapse": stage_timelapse}


def _emit_items(rep, items: list[dict], root) -> None:
    """The list command's output: an `items` event (--json), else an indented list."""
    if rep.json_mode:
        rep.emit("items", root=str(root), items=items)
        return
    for it in items:
        done = f"  [done: {it['done']}]" if it.get("done") else ""
        print(f"{'  ' if it.get('parent') else ''}{it['label']}  ({it.get('detail') or ''}){done}")
    if items:
        print(f"\nPick some with --only ID (repeatable), e.g. --only \"{items[-1]['id']}\"")


def _gear_again(sess, ctx: dict, s_set: dict, rep: Reporter) -> list[str]:
    """A run starting at a later stage: the gear check again, against the gear file as it is now (a
    setup fixed in the Gear tab counts). What was confirmed before stays confirmed. Returns what
    newly disagrees (the run pauses for it unless --gear-confirmed)."""
    from . import gearcheck
    g = gearcheck.read(sess.out)
    before = set(g.get("mismatches") or []) if g.get("confirmed") and \
        g.get("choice") == ctx["choice"] else set()
    msgs = _gear_check(sess, ctx, s_set, rep, after="start")
    new = [m for m in msgs if m not in before]
    if msgs and not new and not ctx["confirmed"]:
        info = gearcheck.read(sess.out)
        info["confirmed"] = True
        gearcheck.write(sess.out, info)
        record_gear(sess.out, gearcheck.short(info))
        rep.info(f"{sess.name}: gear: confirmed in an earlier run")
    return new if new and not ctx["confirmed"] else []


def _end_of_run(args, rep: Reporter, root: Path, ctx: dict, stages: list[str], pause: bool, sessions,
                gear_pauses: list, worst: int, outputs: dict) -> int:
    """The run's last word: a gear check or the review after the inventory to pause for (and how
    to go on), else done."""
    if gear_pauses and worst in (EXIT_OK, EXIT_NOTHING):
        nxt = STAGES[min(STAGES.index(st) for _n, st, _m in gear_pauses) + 1]
        what = " | ".join(f"{n} (after {st}): " + "; ".join(m) for n, st, m in gear_pauses)
        also = ("; also check each session's contact sheets and manifest.csv (edit the cls column to fix a "
                "class)") if pause else ""
        return clitools.paused(rep, f"Gear check: {what}{also}. To use this gear anyway, continue with: "
                                    f"{_resume(args, root, nxt, ctx, True)}  -- or run again with another gear "
                                    "setup (or fix the setup in AstroProc's Gear tab)", outputs)
    if pause and worst == EXIT_OK:
        return clitools.paused(
            rep, "check each session's contact sheets and manifest.csv (edit the cls column to fix a class), "
                 f"then resume with: {_resume(args, root, stages[1], ctx, ctx['confirmed'])}",
            outputs, {name: o.get("inventory", {}) for name, o in outputs.items()})
    rep.run_done({EXIT_OK: "ok", EXIT_NOTHING: "nothing"}.get(worst, "error"), outputs)
    rep.say("\nDone." + "".join(f"\n  {s.name}: {s.out}" for s in sessions))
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
    root = args.root
    if not clitools.root_or_error(rep, root):
        return EXIT_ARGS
    try:
        only = getattr(args, "only", None)
        library, sessions = resolve_sessions(root, settings, None if only else getattr(args, "out", None),
                                             getattr(args, "session", None))
        if getattr(args, "only", None):
            sessions = pick_sessions(sessions, args.only)
            if getattr(args, "out", None):
                if len(sessions) != 1:
                    raise ValueError("--out can only be used with a single session")
                sessions[0].out, sessions[0].fixed_out = Path(args.out), True
    except ValueError as e:
        rep.error(str(e))
        return EXIT_ARGS
    if args.command == "list":
        from . import sessions as S
        rep.run_start(["list"], root, root, [])
        items = S.session_items(sessions, lambda s: next(
            (f.name for f in reversed(S.run_folders(s.out)) if any(S.has_outputs(f, st) for st in STAGES)), None))
        _emit_items(rep, items, root)
        rep.run_done("ok" if sessions else "nothing", {})
        return EXIT_OK if sessions else EXIT_NOTHING
    stages = STAGES[STAGES.index(args.start):] if args.command == "run" else [args.command]
    out_base = library / settings["general"]["output_dirname"]
    rep.run_start(stages, root, out_base, [s.as_dict() for s in sessions])
    if not sessions:
        rep.warning(f"no eclipse folders found under {root} (folder names containing "
                    f"{settings['general']['session_match']} with raw files)")
        rep.run_done("nothing", {})
        return EXIT_NOTHING

    from . import gearcheck
    try:
        gearcheck.gear_module()
    except RuntimeError as e:
        rep.error(str(e))
        rep.run_done("error", {})
        return EXIT_ARGS
    _warn_ignored(rep)
    ctx = {"choice": getattr(args, "gear_setup", "auto") or "auto",
           "confirmed": bool(getattr(args, "gear_confirmed", False))}

    pause = (args.command == "run" and stages[0] == "inventory" and len(stages) > 1
             and settings["general"]["review_after_inventory"])
    first_pass = ["inventory"] if pause else stages
    outputs: dict = {}
    worst = EXIT_OK
    gear_pauses: list[tuple[str, str, list[str]]] = []        # (session, stage done, what disagrees)
    try:
        for sess in sessions:
            mine = list(first_pass)
            if ctx["confirmed"] and args.command == "run" and mine[0] != "inventory":
                # continuing after a gear check: each session goes on where it stopped
                folders = run_folders(sess.out)
                done = stages_done(folders[-1], mine) if folders else []
                if done:
                    last = max(mine.index(st) for st in done)
                    if last == len(mine) - 1:
                        rep.info(f"{sess.name}: already done up to {mine[-1]} in {folders[-1].name}; skipped")
                        continue
                    mine = mine[last + 1:]
            # never overwrite earlier results: every run gets its own stamped folder
            out_dir, source = plan_run_folder(sess.out, mine, __version__, args.overwrite,
                                              stamp_first=not sess.fixed_out)
            reused = {}
            if source is not None and mine[0] != STAGES[0]:
                reused = reuse_earlier_stages(out_dir, source, mine, STAGES)
            sess.out = out_dir
            rep.session_start(sess.name, sess.source, sess.out, sess.date)
            if reused:
                rep.info(f"new run folder; reusing earlier stages from {source}")
            write_session_info(sess, TOOL, __version__, reused, mine)
            # where the photos were taken: the settings' site, or the frames' own GPS
            from .site import session_site
            s_set, site_info = session_site(sess.source, settings, rep)
            if site_info:
                record_session(sess.out, "site", site_info)
            status = "ok"
            for i, st in enumerate(mine):
                if i == 0 and st != "inventory" and (sess.out / "manifest.csv").exists():
                    new = _gear_again(sess, ctx, s_set, rep)
                    if new:
                        gear_pauses.append((sess.name, STAGES[STAGES.index(st) - 1], new))
                        status = "paused"
                        break
                code, res = STAGE_FUNCS[st](sess.source, sess.out, s_set, rep)
                outputs.setdefault(sess.name, {})[st] = res.get("outputs", {})
                if code != EXIT_OK:
                    worst, status = max(worst, code), ("error" if code == EXIT_FAILED else "nothing")
                    break
                write_session_info(sess, TOOL, __version__, None, [st])
                msgs = []
                if st == "inventory":
                    msgs = _gear_check(sess, ctx, s_set, rep, after="inventory")
                elif st == "hdr" and _kind(sess.out) == "lunar":
                    msgs = _gear_check(sess, ctx, s_set, rep, after="hdr")
                elif st == "composite":
                    msgs = _gear_check(sess, ctx, s_set, rep, after="composite")
                if msgs and not ctx["confirmed"]:
                    outputs[sess.name][st] = {**outputs[sess.name][st], "gear": str(sess.out / gearcheck.GEAR_JSON)}
                    gear_pauses.append((sess.name, st, msgs))
                    status = "paused"
                    break
            rep.session_done(status, sess.out)
    except Exception as e:  # noqa: BLE001 - report any failure as an event
        return clitools.failed(rep, e, outputs)

    return _end_of_run(args, rep, root, ctx, stages, pause, sessions, gear_pauses, worst, outputs)
