"""The Sun and Moon tools' command line, shared: the argument parser, the settings from the
arguments, and `main`. Each tool keeps its
`info` and passes what differs: its body's words, its finishing options and how they map to
settings. Only the standard library is imported here, so `info` stays quick; the commands that
need numpy and OpenCV are astrocore.lucky.disccli's.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from dataclasses import dataclass, field
from typing import Callable

STAGES = ["scan", "process"]
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


@dataclass
class DiscCli:
    """What differs between the Sun and Moon tools' command lines."""
    tool: str                      # "solarproc"
    version: str
    body: str                      # "Sun": folder names, the help's examples
    description: str               # the parser's description
    set_example: str               # an example for --set, e.g. "finish.flatten_limb=0.7"
    only_help: str                 # --only's help (what can be picked)
    list_help: str                 # the list command's help
    finishing: Callable[[argparse.ArgumentParser], None]    # adds the finishing options
    finishing_settings: list[tuple[str, str, str, bool]] = field(default_factory=list)
    # (argument, section, key, is_number): a given finishing option into its setting


def _common(c: DiscCli, sp, with_out=True):
    sp.add_argument("--root", metavar="DIR",
                    help=f"photo library ({c.body} folders are found automatically) or one folder inside it; only ever "
                         "read (default: general.root in the config)")
    if with_out:
        sp.add_argument("--out", metavar="DIR",
                        help="results folder for a single capture (select it with --only); default "
                             f"<library>/_processed/{c.body}/<date>/<capture>")
    sp.add_argument("--output-dir", metavar="DIR",
                    help="shared output folder: a name inside the library or an absolute path (default _processed)")
    sp.add_argument("--config", metavar="FILE", help="JSON settings file (see init-config)")
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout (for AstroProc)")
    sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help=f"change one setting, e.g. --set {c.set_example} (repeatable; the value is JSON, "
                         "else text)")
    mode = sp.add_mutually_exclusive_group()
    mode.add_argument("--skip-done", action="store_true",
                      help="leave out captures that already have a result (by default every run processes them "
                           "again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder)")
    mode.add_argument("--overwrite", action="store_true",
                      help="write into the newest existing result folder of a capture instead of a new one")
    return sp


def _gear(c: DiscCli, sp, confirm=True):
    sp.add_argument("--gear-setup", default="auto", metavar="SETUP",
                    help="the gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the "
                         "folder's setup, else the camera's locked setup (default auto)")
    sp.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one")
    if confirm:
        sp.add_argument("--gear-confirmed", action="store_true",
                        help=f"carry on when a capture's camera or the {c.body}'s measured size disagrees with the "
                             "gear setup")
    return sp


def _select(c: DiscCli, sp):
    sp.add_argument("--only", action="append", metavar="ID", help=c.only_help)
    sp.add_argument("--match", metavar="TEXT", help="only captures whose id contains this text, e.g. 2026-05")
    sp.add_argument("--keep-work", action="store_true", help="keep the temporary frame crops (for debugging)")
    return sp


def _finishing(c: DiscCli, sp):
    c.finishing(sp)
    return sp


def build_parser(c: DiscCli) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=c.tool, description=c.description)
    p.add_argument("--version", action="version", version=f"{c.tool} {c.version}")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write every setting with its default to a JSON file")
    ic.add_argument("file", metavar="FILE", help="the JSON file to write")
    _gear(c, _common(c, sub.add_parser("scan", help="stage 1: catalogue the captures (catalog.csv, catalog.json)"),
                     with_out=False))
    _finishing(c, _gear(c, _select(c, _common(c, sub.add_parser("process", help="stage 2: stack and finish each capture")))))
    run = _finishing(c, _gear(c, _select(c, _common(c, sub.add_parser("run", help="run all stages")))))
    run.add_argument("--review", action="store_true",
                     help="pause after the scan so you can check catalog.csv (set process = no to leave a capture out)")
    run.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0],
                     help="first stage to run (e.g. resume after a review)")
    ls = sub.add_parser("list", help=c.list_help)
    ls.add_argument("--root", metavar="DIR", help="photo library or one folder inside it")
    ls.add_argument("--output-dir", metavar="DIR", help="shared output folder (default _processed)")
    ls.add_argument("--config", metavar="FILE", help="JSON settings file (see init-config)")
    ls.add_argument("--json", action="store_true", help="JSON-lines events on stdout (an items event)")
    ls.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable)")
    f = sub.add_parser("file", help="process one capture file, or several images as one burst")
    f.add_argument("paths", nargs="+", metavar="FILE", help="a SER/AVI/MP4/MOV/FITS file, or the files of one burst")
    f.add_argument("--out", metavar="DIR", help=f"results folder (default: {c.tool}_<name> next to the file)")
    f.add_argument("--config", metavar="FILE", help="JSON settings file")
    f.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    f.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                   help="change one setting (repeatable; the value is JSON, else text)")
    f.add_argument("--overwrite", action="store_true",
                   help="write into the existing results folder instead of a new stamped one")
    _finishing(c, _gear(c, f, confirm=False))
    return p


def settings(c: DiscCli, args, load_config) -> dict:
    """The settings: the config file, then the options, then --set."""
    from ..settings import apply_sets
    over: dict = {}

    def put(section, key, value):
        over.setdefault(section, {})[key] = value

    if getattr(args, "root", None):
        put("general", "root", str(args.root))
    if getattr(args, "output_dir", None):
        put("general", "output_dir", str(args.output_dir))
    if getattr(args, "review", False):
        put("general", "review", True)
    if getattr(args, "site_name", None):
        put("general", "site_name", args.site_name)
    for arg, section, key, number in c.finishing_settings:
        v = getattr(args, arg, None)
        if (v is not None) if number else bool(v):
            put(section, key, v)
    return load_config(args.config, apply_sets(over, getattr(args, "sets", None)))


def main(c: DiscCli, argv, *, tool_info: Callable[[], dict], load_config, write_default_config,
         reporter, need_astrocore, tool_spec: Callable[[], object]) -> int:
    """The tool's commands: info and init-config here, the rest astrocore.lucky.disccli's."""
    args = build_parser(c).parse_args(argv)
    if args.command == "info":
        print(json.dumps(tool_info(), indent=2))
        return EXIT_OK
    if args.command == "init-config":
        p = write_default_config(args.file)
        print(f"Wrote default settings to {p}")
        return EXIT_OK
    rep = reporter(c.tool, json_mode=args.json)
    try:
        cfg = settings(c, args, load_config)
    except (OSError, ValueError) as e:
        rep.error(f"bad arguments or config: {e}")
        rep.run_done("error", {})
        return EXIT_ARGS
    try:
        need_astrocore()
    except ImportError as e:
        rep.error(str(e))
        rep.run_done("error", {})
        return EXIT_ARGS
    try:
        from . import disccli
        return disccli.run(tool_spec(), args, cfg, rep)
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
