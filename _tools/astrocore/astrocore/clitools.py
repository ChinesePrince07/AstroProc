"""Command-line pieces the frame tools share (deepskyproc, cometproc, eclipseproc; the `info` and
`init-config` commands for planetproc and astroplan too).

Standard library only: `info` and `--help` must not load numpy or OpenCV.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def command(tool: str) -> str:
    """How to run `tool` again, for a resume command the user can paste: the Python running now, then
    `-m tool`. The one-click setup doesn't install a `tool` command into a tool's .venv, so the bare name
    wouldn't run. The path is relative to the current folder when it is inside it (`.venv\\Scripts\\python.exe`
    from the tool's folder, as the READMEs run the tools), else absolute, and quoted when it has a space."""
    exe = sys.executable
    if not exe:                                           # an embedded Python that doesn't know its own path
        return f"python -m {tool}"
    try:
        rel = os.path.relpath(exe)
        if not rel.startswith(os.pardir):
            exe = rel if os.sep in rel or (os.altsep and os.altsep in rel) else os.curdir + os.sep + rel
    except ValueError:                                    # another drive on Windows
        pass
    if " " in exe:
        exe = f'"{exe}"'
    return f"{exe} -m {tool}"


# --------------------------------------------------------------------------- the parser
def add_output_args(sp, out_help: str, metavars: bool = False) -> None:
    """--out, --config, --workers, --json and --overwrite. metavars: name the values (DIR, FILE, N)."""
    m = (lambda v: {"metavar": v}) if metavars else (lambda v: {})
    sp.add_argument("--out", type=Path, default=None, **m("DIR"), help=out_help)
    sp.add_argument("--config", type=Path, default=None, **m("FILE"), help="JSON settings file")
    sp.add_argument("--workers", type=int, default=None, **m("N"), help="parallel processes")
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    sp.add_argument("--overwrite", action="store_true",
                    help="write into the newest existing output folder instead of creating a new one")


def add_set_arg(sp, help: str = "change one setting (repeatable)") -> None:
    sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE", help=help)


def add_gear_args(sp, auto_help: str, confirmed_help: str) -> None:
    """--gear-setup (`auto_help` says what auto matches) and --gear-confirmed."""
    sp.add_argument("--gear-setup", default="auto", metavar="SETUP",
                    help="the gear setup from the shared gear file (AstroProc's Gear tab); auto = " + auto_help)
    sp.add_argument("--gear-confirmed", action="store_true", help=confirmed_help)


def add_site_name_arg(sp) -> None:
    sp.add_argument("--site-name", default=None, metavar="NAME",
                    help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one")


def add_list_parser(sub, help: str, root_help: str, metavars: bool = False):
    """The list command: --root, --config, --set and --json."""
    m = (lambda v: {"metavar": v}) if metavars else (lambda v: {})
    ls = sub.add_parser("list", help=help)
    ls.add_argument("--root", type=Path, required=True, **m("DIR"), help=root_help)
    ls.add_argument("--config", type=Path, default=None, **m("FILE"), help="JSON settings file")
    add_set_arg(ls)
    ls.add_argument("--json", action="store_true", help="JSON-lines events on stdout (an items event)")
    return ls


# --------------------------------------------------------------------------- running
def info_or_init(args, tool_info, write_default_config) -> int | None:
    """The `info` and `init-config` commands; None for any other."""
    if args.command == "info":
        print(json.dumps(tool_info(), indent=2))
        return EXIT_OK
    if args.command == "init-config":
        write_default_config(args.file)
        print(f"Wrote default settings to {args.file}")
        return EXIT_OK
    return None


def settings_or_error(rep, load, *a):
    """load(*a), or None after reporting "bad config: ..." (an unreadable or wrong settings file)."""
    try:
        return load(*a)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad config: {e}")
        return None


def root_or_error(rep, root: Path) -> bool:
    if not root.is_dir():
        rep.error(f"folder not found: {root}")
        return False
    return True


def warn_ignored(rep, ignored, warned: set, message: str) -> list[str]:
    """Old settings found in a settings file (`ignored`): say `message` once per run, listing those
    not said before (`warned` remembers them). Returns the new ones."""
    new = [k for k in ignored if k not in warned]
    if new:
        warned.update(new)
        rep.warning(message, items=new)
    return new


def paused(rep, message: str, outputs: dict, shown: dict | None = None) -> int:
    """The run stops for a review or a gear check: say what to do, and how to go on (with `shown`,
    the outputs to look at, else all of them)."""
    rep.review_needed(message, outputs if shown is None else shown)
    rep.run_done("paused", outputs)
    return EXIT_PAUSED


def failed(rep, e: BaseException, outputs: dict) -> int:
    """Any failure as an error event (and the traceback on the console)."""
    rep.error(f"{type(e).__name__}: {e}")
    if not rep.json_mode:
        traceback.print_exc(file=sys.stderr)
    rep.run_done("error", outputs)
    return EXIT_FAILED
