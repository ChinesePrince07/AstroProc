"""Command-line entry point (also the contract AstroProc uses; see astro-pipeline-interface.md).

Commands
  info                      describe this tool as JSON (stages, review points, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  scan --root DIR           stage 1: catalogue captures -> _processed\\catalog.csv / catalog.json
  process --root DIR        stage 2: calibrate, stack and sharpen each capture (scans first if needed)
  run --root DIR            both stages; --review pauses after the scan; --from STAGE resumes
  file FILE [FILE ...]      one capture (or several images as one burst), outside the library layout
  post IMAGE --planet P     automatic sharpening/colour for an existing stack (e.g. AutoStakkert output)

Gear (pixel size, focal length, Barlows/reducers, mirroring) comes only from the shared gear file
(AstroProc's Gear tab): --gear-setup NAME, or auto (a folder's setup, else the camera's locked setup).
When a capture disagrees with it (camera model, or the planet's measured size against the setup's
image scale) the run pauses (exit 3); --gear-confirmed carries on.

Results never overwrite earlier ones: every run processes the selected captures into new folders,
<capture>_processed-<YYYYMMDD-HHMM>_v<version> (the first run too); --skip-done leaves out captures
that already have a result; --overwrite writes into the newest folder.

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments or config, 3 paused for review, 4 stage failed.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import traceback
from pathlib import Path

from . import __version__
from astrocore import clitools
from .config import describe_settings, load_config, write_default_config
from .events import TOOL, Reporter

STAGES = ["scan", "process"]
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4
SHARPEN = ["auto", "none"]


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Planetary processing",
        "category": "planetary",
        "description": "Lucky imaging for planets (Jupiter, Saturn, Mars ...): finds every planetary video and "
                       "image burst in the library (SER, AVI, MP4/MOV, JPG/PNG/TIF bursts), then per capture "
                       "applies darks, tracks and crops the planet, grades and rejects frames, aligns (globally "
                       "and per alignment point), stacks, and sharpens like a hand-tuned "
                       "RegiStax result (a filter fitted to such results, limited by the measured noise). Optional AutoStakkert hand-off. The gear comes from the "
                       "shared gear file (Gear tab) and is checked against each capture: camera model, and the "
                       "planet's measured size against the setup's image scale (pauses when they disagree).",
        "requires": ["astrocore >= 1.1.8 (next to planetproc in _tools)"],
        "input": {"kind": "folder",
                  "contains": "folders named after a planet (Jupiter, Saturn, Mars ...) holding planetary-camera "
                              "SER/AVI videos, phone or camera videos (MP4, MOV) or image bursts (JPG, PNG, TIF); "
                              "darks/bias in Cameras\\"},
        "default_out": "<library>/_processed/<Planet>/<date folder>/<capture>_processed-<YYYYMMDD-HHMM>_v<version> "
                       "(catalog.csv, catalog.json and index.html in <library>/_processed)",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --skip-done "
                     "leaves out captures that already have a result; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["scan"],
        "commands": ["info", "init-config", "scan", "process", "run", "file", "post", "fit", "list"],
        "extra_commands": [
            {"name": "list", "title": "List captures",
             "description": "What a run would process: every planet, date folder and capture, and which have "
                            "results already. Pick some with --only.",
             "root": "required", "outputs": "printed only (nothing is written)"},
            {"name": "file", "title": "Process one capture file",
             "description": "One capture (or several images as one burst), anywhere.", "root": "none",
             "outputs": "planetproc_<name>_processed-<date-time>_v<version> next to the file"},
            {"name": "post", "title": "Sharpen a stack",
             "description": "Automatic sharpening and colour for an existing stack (e.g. AutoStakkert's).",
             "root": "none", "outputs": "next to the image"},
            {"name": "fit", "title": "Learn a look from a hand-made result",
             "description": "Measures a stack and the picture made from it by hand (AutoStakkert + RegiStax, "
                            "say) and writes a reference file; set post.reference to it and captures of that "
                            "planet are finished to look like it. Run it again with another pair to add it.",
             "root": "none", "outputs": "planetproc_reference_<planet>.json next to the result (or --out)"}],
        "choose": {"command": "list", "option": "--only", "title": "Choose captures",
                   "help": "Tick planets, date folders or single captures."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "capture_done", "review_needed", "session_done", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments", "3": "paused for review",
                       "4": "stage failed"},
        "settings": describe_settings(),
    }


# --------------------------------------------------------------------------- arguments
def _shared(sp, with_out=True):
    sp.add_argument("--root", metavar="DIR",
                    help="photo library (planet folders are found automatically) or one folder inside it; "
                         "only ever read (default: general.root in the config)")
    if with_out:
        sp.add_argument("--out", metavar="DIR",
                        help="results folder for a single capture (select it with --match); "
                             "default <library>/_processed/<Planet>/<date>/<capture>")
    sp.add_argument("--output-dir", metavar="DIR",
                    help="shared output folder: a name inside the library or an absolute path (default _processed)")
    sp.add_argument("--config", metavar="FILE", help="JSON settings file (see init-config)")
    sp.add_argument("--workers", type=int, metavar="N",
                    help="captures processed in parallel (default 1; each needs about 0.5-1.5 GB of memory)")
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout (for AstroProc)")
    sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting, e.g. --set post.sharpen_strength=1.3 (repeatable; "
                         "the value is JSON, else text)")
    mode = sp.add_mutually_exclusive_group()
    mode.add_argument("--skip-done", action="store_true",
                      help="leave out captures that already have a result (by default every run processes "
                           "them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder)")
    mode.add_argument("--overwrite", action="store_true",
                      help="write into the newest existing result folder of a capture instead of a new one")
    # how older planetproc asked for what is now the default: still accepted, not shown
    mode.add_argument("--reprocess", action="store_true", help=argparse.SUPPRESS)
    return sp


def _gear(sp, confirm=True):
    sp.add_argument("--gear-setup", default="auto", metavar="SETUP",
                    help="the gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: "
                         "the folder's setup, else the camera's locked setup (default auto)")
    if confirm:
        sp.add_argument("--gear-confirmed", action="store_true",
                        help="carry on when a capture's camera or the planet's measured size disagrees with "
                             "the gear setup")
    return sp


def _filters(sp):
    sp.add_argument("--planet", action="append", metavar="NAME",
                    help="only this planet, e.g. Jupiter (repeatable)")
    sp.add_argument("--match", metavar="TEXT",
                    help="only captures whose id (folder/file name) contains this text, e.g. 2022-10")
    sp.add_argument("--kind", action="append", metavar="KIND",
                    help="only this kind of capture: ser, avi, mp4, mov or burst (repeatable)")
    sp.add_argument("--limit", type=int, metavar="N", help="process at most N captures (of those still to do)")
    sp.add_argument("--only", action="append", metavar="ID",
                    help="process exactly this: a planet (Jupiter), a date folder (Jupiter/2022-10-20) or a capture "
                         "(Jupiter/2026-01-10/2026-01-10-0300_0_); a capture named here is processed even if "
                         "catalog.csv says process = no (repeatable; see the list command)")
    return sp


def _processing(sp):
    sp.add_argument("--backend", choices=["builtin", "autostakkert"],
                    help="stacking: built in (default), or export centred frames for AutoStakkert")
    sp.add_argument("--sharpen", choices=SHARPEN,
                    help="auto (default: the sharpening fitted to hand-made RegiStax results) or none")
    sp.add_argument("--strength", type=float, metavar="X", help="sharpening strength multiplier (default 1.0)")
    sp.add_argument("--drizzle", choices=["auto", "1", "1.5", "2"],
                    help="resolution of the stack (default auto: 1, the camera's own; 1.5 and 2 drizzle)")
    sp.add_argument("--keep", metavar="SHARE",
                    help="share of frames stacked per alignment point: a fraction (0.5), a percentage "
                         "(50 or 50%%), or auto (default: by the frame count, more when the seeing was even)")
    sp.add_argument("--keep-work", action="store_true", help="keep the temporary frame crops (for debugging)")
    return sp


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Automated planetary image processing.")
    p.add_argument("--version", action="version", version=f"{TOOL} {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write every setting with its default to a JSON file")
    ic.add_argument("file", metavar="FILE", help="the JSON file to write")

    _gear(_shared(sub.add_parser("scan", help="stage 1: catalogue the captures (catalog.csv, catalog.json)"),
                  with_out=False))
    _gear(_processing(_filters(_shared(sub.add_parser(
        "process", help="stage 2: calibrate, stack and sharpen each capture")))))
    run = _gear(_processing(_filters(_shared(sub.add_parser("run", help="run all stages")))))
    run.add_argument("--review", action="store_true",
                     help="pause after the scan so you can check catalog.csv (set process = no to leave a "
                          "capture out, or correct its planet)")
    run.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0],
                     help="first stage to run (e.g. resume after a review)")

    ls = sub.add_parser("list", help="list the planets, date folders and captures a run would process "
                                     "(pick some with --only)")
    ls.add_argument("--root", metavar="DIR",
                    help="photo library (planet folders are found automatically) or one folder inside it")
    ls.add_argument("--output-dir", metavar="DIR", help="shared output folder (default _processed)")
    ls.add_argument("--config", metavar="FILE", help="JSON settings file (see init-config)")
    ls.add_argument("--json", action="store_true", help="JSON-lines events on stdout (an items event)")
    ls.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable)")
    f = sub.add_parser("file", help="process one capture file, or several images as one burst")
    f.add_argument("paths", nargs="+", metavar="FILE", help="a SER/AVI/MP4/MOV file, or image files of one burst")
    f.add_argument("--planet", action="append", metavar="NAME",
                   help="the planet (default: from the folder or file name)")
    f.add_argument("--out", metavar="DIR", help="results folder (default: planetproc_<name> next to the file)")
    f.add_argument("--config", metavar="FILE", help="JSON settings file")
    f.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    f.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                   help="change one setting (repeatable; the value is JSON, else text)")
    f.add_argument("--overwrite", action="store_true",
                   help="write into the existing results folder instead of a new stamped one")
    _processing(f)
    _gear(f, confirm=False)

    po = sub.add_parser("post", help="sharpen/colour an existing stacked image (e.g. an AutoStakkert TIF)")
    po.add_argument("image", metavar="FILE", help="the stacked image (TIF/PNG)")
    po.add_argument("--planet", default="Unknown", metavar="NAME", help="the planet (sets white balance)")
    po.add_argument("--sharpen", choices=SHARPEN, help="auto (default) or none")
    po.add_argument("--strength", type=float, metavar="X", help="sharpening strength multiplier")
    po.add_argument("--out", metavar="DIR", help="folder for the result (default: next to the image)")
    po.add_argument("--config", metavar="FILE", help="JSON settings file")
    po.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    po.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")
    fi = sub.add_parser("fit", help="learn a look from a stack and the picture made from it by hand",
                        description="Measures one pair: an unsharpened stack and the hand-made picture of it "
                                    "(same scale and orientation; a crop is fine). Writes a reference file, or "
                                    "adds the pair to it when it exists. Use it with "
                                    "--set post.reference=FILE (or in a settings file).")
    fi.add_argument("stack", metavar="STACK", help="the unsharpened stack (TIF/PNG)")
    fi.add_argument("result", metavar="RESULT", help="the picture made from that stack by hand")
    fi.add_argument("--planet", required=True, metavar="NAME", help="the planet (a reference is for one planet)")
    fi.add_argument("--out", metavar="FILE",
                    help="the reference file (default: planetproc_reference_<planet>.json next to the result)")
    fi.add_argument("--name", metavar="TEXT", help="what the reference is (telescope, camera, who made it)")
    fi.add_argument("--lossy", action="store_true",
                    help="the stack is from a compressed capture (phone/DSLR video, JPG): such captures then "
                         "use the reference as it is, instead of a quarter of its sharpening")
    fi.add_argument("--config", metavar="FILE", help="JSON settings file")
    fi.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    fi.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")
    return p


def _settings(args) -> dict:
    over: dict = {}

    def put(section, key, value):
        over.setdefault(section, {})[key] = value

    if getattr(args, "root", None):
        put("general", "root", str(args.root))
    if getattr(args, "output_dir", None):
        put("general", "output_dir", str(args.output_dir))
    if getattr(args, "workers", None):
        if args.workers < 1:
            raise ValueError("--workers must be 1 or more")
        put("general", "workers", args.workers)
    if getattr(args, "review", False):
        put("general", "review", True)
    if getattr(args, "backend", None):
        put("stack", "backend", args.backend)
    if getattr(args, "drizzle", None):
        put("stack", "drizzle", args.drizzle if args.drizzle == "auto" else float(args.drizzle))
    if getattr(args, "keep", None):
        if args.keep != "auto":
            from .stack import keep_share
            try:
                k = keep_share(args.keep)
            except ValueError:
                raise ValueError(f"--keep must be auto, a share 0-1 or a percentage (50 or 50%), got '{args.keep}'") from None
            put("stack", "keep_fraction", k)
        else:
            put("stack", "keep_fraction", "auto")
    if getattr(args, "sharpen", None):
        put("post", "sharpen", args.sharpen)
    if getattr(args, "strength", None) is not None:
        put("post", "sharpen_strength", args.strength)
    from astrocore.settings import apply_sets
    apply_sets(over, getattr(args, "sets", None))
    return load_config(args.config, over)


def _q(v: str) -> str:
    return f'"{v}"' if (not v or any(c in v for c in ' \t&()[]{}^=;!\'+,`~')) else v


def _resume_command(args, root: Path, gear_confirmed: bool = False) -> str:
    """The exact command that continues this run after the review (or the gear check)."""
    from astrocore.lucky.disccli import resume_command
    from .pipeline import SPEC
    return resume_command(SPEC, args, root, gear_confirmed, lists=(("--planet", "planet"), ("--kind", "kind")),
                          values=(("--limit", "limit"),))


def _gear_message(lines, args, root: Path) -> str:
    return ("Gear check: " + " | ".join(lines) + ". To use this gear anyway, continue with: "
            + _resume_command(args, root, gear_confirmed=True)
            + "  -- or run again with another gear setup (or fix the setup in AstroProc's Gear tab)")


_WARNED: set = set()


def _warn_ignored(rep) -> None:
    """Gear keys found in a settings file (cameras.X.pixel_um ...): say once that they're ignored."""
    from .config import IGNORED, RETIRED, RETIRED_SEEN
    clitools.warn_ignored(rep, IGNORED, _WARNED, "settings no longer used: the gear comes only from AstroProc's Gear tab")
    for k in RETIRED_SEEN:
        if k not in _WARNED:
            _WARNED.add(k)
            rep.warning(f"setting {k} is no longer used: {RETIRED[k]}")


def _nothing_found(root: Path, cfg) -> str:
    """The warning when the library holds nothing to process: what planetproc looks for."""
    return (f"no planetary captures found under {root} (folders named after a planet: "
            f"{', '.join(cfg['general']['targets'])})")


# --------------------------------------------------------------------------- commands
def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "info":
        print(json.dumps(tool_info(), indent=2))
        return EXIT_OK
    if args.command == "init-config":
        p = write_default_config(args.file)
        print(f"Wrote default settings to {p}")
        return EXIT_OK

    rep = Reporter(TOOL, json_mode=args.json)
    try:
        cfg = _settings(args)
    except (OSError, ValueError) as e:
        rep.error(f"bad arguments or config: {e}")
        rep.run_done("error", {})
        return EXIT_ARGS

    if args.command in ("scan", "process", "run", "file"):
        try:
            from .gearcheck import gear_module
            gear_module()
        except ImportError as e:
            rep.error(str(e))
            rep.run_done("error", {})
            return EXIT_ARGS
    try:
        if args.command == "post":
            return _cmd_post(args, cfg, rep)
        if args.command == "fit":
            return _cmd_fit(args, cfg, rep)
        if args.command == "file":
            return _cmd_file(args, cfg, rep)
        if args.command == "list":
            return _cmd_list(args, cfg, rep)
        return _cmd_pipeline(args, cfg, rep)
    except KeyboardInterrupt:
        rep.error("cancelled")
        rep.run_done("error", {})
        return EXIT_FAILED
    except Exception as e:  # noqa: BLE001 - report any failure as an event
        rep.error(f"{type(e).__name__}: {e}")
        if not args.json:
            traceback.print_exc(file=sys.stderr)
        rep.run_done("error", {})
        return EXIT_FAILED


def only_ids(args) -> list[str]:
    """--only values, split on ';', as '/'-separated ids."""
    return [p.strip().strip("/\\").replace("\\", "/") for raw in (getattr(args, "only", None) or [])
            for p in str(raw).split(";") if p.strip()]


def picked(cid: str, ids) -> bool:
    """Whether a capture id is named by --only: itself, or its planet or date folder."""
    low = cid.lower()
    return any(low == i.lower() or low.startswith(i.lower() + "/") for i in ids)


def _selector(args):
    planets = {p.lower() for p in (getattr(args, "planet", None) or [])}
    kinds = {k.lower() for k in (getattr(args, "kind", None) or [])}
    ids = only_ids(args)

    def select(c):
        if ids and not picked(c["id"], ids):
            return False
        if planets and (c.get("planet") or "").lower() not in planets:
            return False
        if kinds and (c.get("kind") or "").lower() not in kinds:
            return False
        if getattr(args, "match", None) and args.match.lower() not in c["id"].lower():
            return False
        return True
    select.force = {i.lower() for i in ids}
    return select


def _cmd_list(args, cfg, rep: Reporter) -> int:
    """Every planet, date folder and capture a run would process, for AstroProc's Choose... dialog
    (an `items` event; the astro-pipeline interface's list command). Nothing is written."""
    from . import catalog as catmod
    root = cfg["general"].get("root")
    if not root or not Path(root).is_dir():
        rep.error(f"folder not found: {root}" if root else "--root is required")
        rep.run_done("error", {})
        return EXIT_ARGS
    root = Path(root)
    library = catmod.library_root(root, cfg["general"]["targets"])
    cfg["general"]["root"] = str(library)
    out_root = catmod.out_root_of(cfg)
    cfg["general"]["output_dir"] = str(out_root)
    rep.run_start(["list"], root, out_root, [])
    cat = catmod.scan(cfg, log=lambda *a, **k: None, progress=lambda d, t, m: rep.progress(d, t, m),
                      only=root if library != root else None)
    catmod.apply_edits(cat, out_root, cfg["general"]["targets"])
    catmod.refresh_versions(cat)
    items: list[dict] = []
    seen: set = set()
    for c in sorted((c for c in cat["captures"] if not c.get("error")), key=lambda c: c["id"]):
        parts = c["id"].split("/")
        for depth in range(1, len(parts)):
            pid = "/".join(parts[:depth])
            if pid not in seen:
                seen.add(pid)
                n = sum(1 for x in cat["captures"] if x["id"].startswith(pid + "/") and not x.get("error"))
                items.append({"id": pid, "parent": "/".join(parts[:depth - 1]) or None, "label": parts[depth - 1],
                              "kind": "planet" if depth == 1 else "folder",
                              "detail": f"{n} capture{'s' if n != 1 else ''}", "done": None})
        bits = [c.get("kind") or "", c.get("camera") or ""]
        if c.get("n_frames"):
            bits.append(f"{c['n_frames']} frames")
        if c.get("process") == "no":
            bits.append("process = no in catalog.csv")
        items.append({"id": c["id"], "parent": "/".join(parts[:-1]) or None, "label": parts[-1], "kind": "capture",
                      "detail": ", ".join(b for b in bits if b), "done": Path(c["latest"]).name if c.get("latest") else None,
                      "unticked": c.get("process") == "no"})
    if not items:                                         # say why the list is empty, as scan does (#121)
        rep.warning(_nothing_found(root, cfg))
    if rep.json_mode:
        rep.emit("items", root=str(root), items=items)
    else:
        for it in items:
            done = f"  [done: {it['done']}]" if it.get("done") else ""
            print(f"{'  ' * it['id'].count('/')}{it['label']}  ({it['detail']}){done}")
        if items:
            print(f"\nPick some with --only ID (repeatable), e.g. --only \"{items[-1]['id']}\"")
    rep.run_done("ok" if items else "nothing", {})
    return EXIT_OK if items else EXIT_NOTHING


def _cmd_pipeline(args, cfg, rep: Reporter) -> int:
    from . import catalog as catmod

    root = cfg["general"].get("root")
    if not root:
        rep.error("--root is required (or set general.root in the config)")
        rep.run_done("error", {})
        return EXIT_ARGS
    root = Path(root)
    if not root.is_dir():
        rep.error(f"folder not found: {root}")
        rep.run_done("error", {})
        return EXIT_ARGS
    library = catmod.library_root(root, cfg["general"]["targets"])
    only = root if library != root else None             # --root is a folder inside the library
    cfg["general"]["root"] = str(library)
    out_root = catmod.out_root_of(cfg)
    cfg["general"]["output_dir"] = str(out_root)
    mode = "overwrite" if args.overwrite else ("skip_done" if args.skip_done else "reprocess")
    select = _selector(args) if args.command != "scan" else None
    if only is not None:
        rep.info(f"library: {library}; captures only from {root}")
        inner = select

        def select(c):
            return any(catmod.within(f, only) for f in c.get("files", [])) and (inner is None or inner(c))
        select.force = getattr(inner, "force", set())
    stages = STAGES[STAGES.index(args.start):] if args.command == "run" else [args.command]
    review = args.command == "run" and cfg["general"]["review"]
    pause_at = next((st for st in stages[:-1] if st in cfg["general"]["review_points"]), None) if review else None

    from . import gearcheck, pipeline
    cat = None
    if (out_root / "catalog.json").exists():
        try:
            cat = catmod.load_catalog(out_root, cfg["general"]["targets"])
        except (OSError, ValueError):
            cat = None
    known = [c for c in (cat or {}).get("captures", []) if not c.get("error") and (not select or select(c))]
    rep.run_start(stages, root, out_root,
                  [{"name": c["id"], "source": pipeline._source_of(c), "date": c.get("date"),
                    "planet": c.get("planet"), "out": c["output"]} for c in known])
    _warn_ignored(rep)

    outputs: dict = {}
    if "scan" in stages:
        cat = pipeline.stage_scan(cfg, rep, only)
        outputs["scan"] = {"catalog_csv": str(out_root / "catalog.csv"), "catalog_json": str(out_root / "catalog.json")}
        if not cat["captures"]:
            rep.warning(_nothing_found(root, cfg))
            rep.run_done("nothing", outputs)
            return EXIT_NOTHING
        # gear check against the captures' headers (camera model, EXIF lens), for the captures to do
        sel = select or (_selector(args) if args.command != "scan" else None)
        todo, skipped, excluded = pipeline.plan_captures(cat, cfg, sel, mode, getattr(args, "out", None))
        infos = pipeline.gear_checks([t[0] for t in todo], args.gear_setup, args.gear_confirmed, rep)
        catmod.save_catalog(cat, out_root, rep.warning)
        gear_lines = gearcheck.group_mismatches(pipeline.unconfirmed(infos))
        for i in infos.values():
            if i.get("mismatches") and i.get("confirmed"):
                rep.info("gear check (confirmed): " + "; ".join(i["mismatches"]))
        review_out = {"catalog_csv": str(out_root / "catalog.csv"), "catalog_json": str(out_root / "catalog.json"),
                      "images": []}
        if gear_lines or (pause_at == "scan" and args.command == "run"):
            if gear_lines:
                msg = _gear_message(gear_lines, args, root)
            else:
                again = sum(1 for _r, _o, prev in todo if prev)
                msg = (f"check {out_root / 'catalog.csv'}: {len(todo)} captures to process"
                       + (f" ({again} again, into new folders; their earlier results are kept)" if again else "")
                       + (f", {len(skipped)} already processed (skipped)" if skipped else "")
                       + ". Set process = no for any capture to leave out, or correct its planet; "
                       + f"then resume with: {_resume_command(args, root)}")
            rep.review_needed(msg, review_out)
            rep.run_done("paused", outputs)
            return EXIT_PAUSED
        if args.command == "scan":
            rep.run_done("ok", outputs)
            return EXIT_OK

    # ---- process
    if cat is None:
        rep.info("no catalogue yet: scanning first")
        cat = pipeline.stage_scan(cfg, rep, only)
    else:
        cat = catmod.load_catalog(out_root, cfg["general"]["targets"])    # with any catalog.csv edits
    missing = [i for i in only_ids(args) if not any(picked(c["id"], [i]) for c in cat["captures"])]
    if missing:
        rep.error("--only: no planet, folder or capture called " + ", ".join(f"'{m}'" for m in missing)
                  + " (the list command shows the names)")
        rep.run_done("error", outputs)
        return EXIT_ARGS
    if args.out:
        cands = [c for c in cat["captures"] if not c.get("error") and c.get("process") != "no" and select(c)]
        if len(cands) != 1:
            rep.error(f"--out needs exactly one capture, but {len(cands)} match: narrow it with --match")
            rep.run_done("error", outputs)
            return EXIT_ARGS
    status, summary, outs = pipeline.stage_process(cfg, cat, rep, select, mode, args.keep_work, args.out,
                                                   out_root / "catalog.json", limit=args.limit,
                                                   gear_choice=args.gear_setup, gear_confirmed=args.gear_confirmed)
    outputs["process"] = outs
    rep.say(f"\nProcessed: {summary}")
    if status == "paused":
        rep.review_needed(_gear_message(gearcheck.group_mismatches(summary["gear_held"]), args, root),
                          {"catalog_csv": str(out_root / "catalog.csv"), **outs})
        rep.run_done("paused", outputs)
        return EXIT_PAUSED
    rep.run_done(status, outputs)
    return {"ok": EXIT_OK, "nothing": EXIT_NOTHING}.get(status, EXIT_FAILED)


def _cmd_file(args, cfg, rep: Reporter) -> int:
    from . import catalog as catmod
    from . import pipeline
    from astrocore.lucky import sources

    paths = [Path(p).resolve() for p in args.paths]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        rep.error(f"file not found: {', '.join(missing)}")
        rep.run_done("error", {})
        return EXIT_ARGS
    first = paths[0]
    if not cfg["general"].get("root"):
        cfg["general"]["root"] = str(first.parent)
    planet = (args.planet[0] if args.planet else None) or \
        catmod.detect_planet(first.parent / first.name, cfg["general"]["targets"]) or "Unknown"
    rec = None
    if len(paths) == 1 and first.suffix.lower() in sources.VIDEO_EXTS:
        rec = catmod.video_record(first, cfg)
        if rec.get("error"):
            rep.error(f"cannot read {first}: {rec['error']}")
            rep.run_done("error", {})
            return EXIT_ARGS
    if rec is None:
        from astrocore.lucky.captures import exif_meta
        ex = exif_meta(first) if first.suffix.lower() in (".jpg", ".jpeg", ".tif", ".tiff", ".png") else {}
        rec = {"files": [str(p) for p in paths], "kind": "burst" if len(paths) > 1 else "image",
               "n_frames": len(paths), "source_kind": "images", "bayer": None,
               "camera": ex.get("camera"), "camera_model": ex.get("camera_model"),
               "lens_focal_mm": ex.get("lens_focal_mm")}
    rec["planet"] = planet.capitalize()
    rec["id"] = first.stem
    rec["relpath"] = first.name
    rec["date"] = catmod.capture_date(first.parent.parts, rec.get("start_utc"))
    rec["output"] = str(Path(args.out) if args.out else first.parent / f"planetproc_{first.stem}")
    rec["fixed_out"] = bool(args.out)          # --out names the folder: its first run writes there
    cat = {"captures": [rec], "calibration": []}
    rep.run_start(["process"], first.parent, rec["output"],
                  [{"name": rec["id"], "source": str(first), "date": rec["date"], "planet": rec["planet"],
                    "out": rec["output"]}])
    _warn_ignored(rep)
    mode = "overwrite" if args.overwrite else "reprocess"
    status, summary, outs = pipeline.stage_process(cfg, cat, rep, None, mode, args.keep_work, None, None,
                                                   library_outputs=False, gear_choice=args.gear_setup,
                                                   gear_confirmed=True)
    rep.run_done(status, {"process": outs})
    return {"ok": EXIT_OK, "nothing": EXIT_NOTHING}.get(status, EXIT_FAILED)


def _cmd_post(args, cfg, rep: Reporter) -> int:
    from . import pipeline

    img = Path(args.image)
    if not img.is_file():
        rep.error(f"file not found: {img}")
        rep.run_done("error", {})
        return EXIT_ARGS
    out = Path(args.out) if args.out else img.parent
    rep.run_start(["post"], img.parent, out, [])
    _warn_ignored(rep)
    rep.stage_start("post", total=None, text=str(img))
    png, info = pipeline.post_only(str(img), args.planet.capitalize(), cfg, out, rep)
    rep.info(f"wrote {png}")
    rep.stage_done({k: v for k, v in info.items() if k != "wavelet_layers"},
                   {"images": [str(png)], "tif": str(png.with_suffix('.tif'))})
    rep.run_done("ok", {"images": [str(png)]})
    return EXIT_OK


def _cmd_fit(args, cfg, rep: Reporter) -> int:
    from . import reference

    stack, result = Path(args.stack), Path(args.result)
    for f in (stack, result):
        if not f.is_file():
            rep.error(f"file not found: {f}")
            rep.run_done("error", {})
            return EXIT_ARGS
    planet = args.planet.capitalize()
    out = Path(args.out) if args.out else result.parent / f"planetproc_reference_{planet.lower()}.json"
    pairs, name = [], args.name
    if out.is_file():
        try:
            old = reference.load(out)
        except ValueError as e:
            rep.error(str(e))
            rep.run_done("error", {})
            return EXIT_ARGS
        if str(old.get("planet", "")).lower() != planet.lower():
            rep.error(f"{out} is a reference for {old.get('planet')}, not {planet}: a reference is for one planet "
                      f"(give another --out)")
            rep.run_done("error", {})
            return EXIT_ARGS
        pairs = [p for p in old.get("pairs", []) if (p.get("stack"), p.get("result")) != (stack.name, result.name)]
        name = name or old.get("name")
    rep.run_start(["fit"], result.parent, out.parent, [])
    _warn_ignored(rep)
    rep.stage_start("fit", total=None, text=f"{stack.name} -> {result.name}")
    fcfg = copy.deepcopy(cfg)
    fcfg["post"].update({"reference": "none", "sharpen": "auto", "sharpen_strength": 1.0, "denoise": 1.0,
                         "saturation": 1.0, "gamma": 1.0, "white_balance": "planet"})
    try:
        pair = reference.fit_pair(stack, result, planet, fcfg, rep.info)
    except ValueError as e:
        rep.error(str(e))
        rep.run_done("error", {})
        return EXIT_ARGS
    pair["lossy"] = bool(getattr(args, "lossy", False))
    pairs.append(pair)
    ref = reference.combine(pairs, planet, name or f"{planet} by hand", __version__)
    reference.save(ref, out)
    if pair["at_limit"]:
        rep.warning("the fit ran into its limit for these settings. The hand-made picture may have been made in "
                    "a way planetproc's finish cannot follow (strong curves, heavy denoise)", items=pair["at_limit"])
    if pair["difference"] > 0.5:
        rep.warning(f"the best fit still differs from the hand-made picture by {pair['difference']:.0%} of its "
                 f"contrast: check that it is this stack's result, at the same scale")
    par = ref["params"]
    rep.info(f"wrote {out} ({len(pairs)} pair{'s' if len(pairs) != 1 else ''}): strength {par['strength']:.2f}, "
             f"cut {par['cut']:.2f}, black point {par['black']:.2f}, colour {ref['wb_target']}")
    rep.info(f"use it with: --set post.reference=\"{out}\"   (or \"reference\" under \"post\" in a settings file)")
    rep.stage_done({"pairs": len(pairs), "params": par, "targets": ref["targets"], "wb_target": ref["wb_target"],
                    "difference": pair["difference"], "difference_unfitted": pair["difference_unfitted"]},
                   {"reference": str(out)})
    rep.run_done("ok", {"reference": str(out)})
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
