"""The bug-report bundle: one run's log, job, settings, reports and the versions, zipped and scrubbed.
Qt-free.

Nothing is sent anywhere: the zip is written to AstroProc's data folder (`bug_reports`), for the person
to look through and attach to a GitHub issue. No photos, and neither the site file nor the gear file,
go in. What is removed from the text that does go in is `scrub.py`'s job.
"""
from __future__ import annotations

import datetime as dt
import getpass
import json
import os
import platform
import re
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__
from . import runs, sitelib
from .discovery import Tool
from .jobs import Job
from .paths import app_dir, sub_dir
from .scrub import Scrubber

MAX_LOG = 4 * 1024 * 1024        # a longer log keeps its start and its end
LOG_HEAD = 256 * 1024
MAX_REPORT = 2 * 1024 * 1024
MAX_REPORTS = 40
MAX_DEPTH = 4


@dataclass
class Bundle:
    path: Path
    files: list[str] = field(default_factory=list)      # the names inside the zip
    notes: list[str] = field(default_factory=list)      # what is missing or was left out


def _read(path: Path, limit: int = MAX_REPORT) -> str | None:
    try:
        if path.stat().st_size > limit:
            return None
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None


def _read_log(path: Path) -> str:
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(0)
        if size <= MAX_LOG:
            return fh.read().decode("utf-8", "replace")
        head = fh.read(LOG_HEAD)
        fh.seek(size - (MAX_LOG - LOG_HEAD))
        tail = fh.read()
    # whole lines only: half a path or half a coordinate would get past the scrubbing
    head = head[:head.rfind(b"\n") + 1]
    tail = tail[tail.find(b"\n") + 1:] if b"\n" in tail else b""
    left_out = size - len(head) - len(tail)
    return (head.decode("utf-8", "replace") + f"... ({left_out} bytes left out) ...\n"
            + tail.decode("utf-8", "replace"))


def find_reports(job: Job) -> list[Path]:
    """The report.json files of this run: in the folders its tool said it wrote to. In a folder that is
    not itself a run (a target's folder, say), only files written since the job started count."""
    try:
        since = dt.datetime.fromisoformat(job.started).timestamp() - 60 if job.started else 0.0
    except ValueError:
        since = 0.0
    found: dict[str, Path] = {}

    def take(p: Path, any_age: bool) -> None:
        try:
            if p.is_file() and (any_age or p.stat().st_mtime >= since):
                found.setdefault(os.path.normcase(str(p)), p)
        except OSError:
            pass

    def walk(d: Path, depth: int, in_run: bool) -> None:
        take(d / "report.json", in_run)
        if depth >= MAX_DEPTH or len(found) > MAX_REPORTS:
            return
        try:
            subs = sorted((e for e in os.scandir(d) if e.is_dir(follow_symlinks=False)
                           and not e.name.startswith((".", "_tmp"))), key=lambda e: e.name)
        except OSError:
            return
        for e in subs:
            walk(Path(e.path), depth + 1, in_run)

    for text in [*job.sessions.values(), *job.outputs]:
        p = Path(str(text))
        if not p.is_absolute():
            continue
        try:
            if p.name == "report.json":
                take(p, True)
            elif p.is_dir() and p.name != "_processed":
                walk(p, 0, any(runs.RUN_RE.match(q.name) for q in (p, *p.parents)))
        except OSError:
            continue
    return list(found.values())


def astrocore_version(tools_dir: Path) -> str:
    text = _read(Path(tools_dir) / "astrocore" / "astrocore" / "__init__.py") or ""
    m = re.search(r"__version__\s*=\s*[\"']([^\"']+)", text)
    return m[1] if m else ""


def versions(tools: dict[str, Tool], tools_dir: Path, job: Job) -> dict:
    out = {"astroproc": __version__, "astrocore": astrocore_version(tools_dir), "run_tool": job.tool,
           "tools": {}, "system": platform.platform(), "machine": platform.machine(),
           "astroproc_python": platform.python_version(), "built_program": bool(getattr(sys, "frozen", False))}
    for name, t in sorted(tools.items()):
        entry = {"version": t.version, "runs_with": t.launcher.label if t.launcher else ""}
        if t.error:
            entry["error"] = t.error
        out["tools"][name] = entry
    return out


def make_scrubber(job: Job, tools_dir: Path, library: str) -> Scrubber:
    s = Scrubber()
    home = Path.home()
    tools_dir = Path(tools_dir)
    folders = [(library, "<library>"), (tools_dir, "<tools>"), (app_dir(), "<appdata>"),
               (tempfile.gettempdir(), "<temp>"), (home, "<home>")]
    if tools_dir.name == "_tools":
        folders.append((tools_dir.parent, "<astroproc>"))
    if job.root:
        folders.append((job.root, "<root>"))      # added last: a root that is the library stays <library>
    for path, name in folders:
        if not str(path or "").strip():
            continue
        s.add_path(path, name)
        try:
            s.add_path(os.path.realpath(path), name)      # a junction or link can show either way
        except (OSError, ValueError):
            pass
    try:
        user = getpass.getuser()
    except Exception:       # noqa: BLE001 - no user name to be had: nothing to remove
        user = ""
    for name in (user, os.environ.get("USERNAME", ""), home.name):
        s.add_person(name, "<user>")
    host = platform.node()
    for name in (host, host.split(".")[0], os.environ.get("COMPUTERNAME", "")):
        s.add_person(name, "<computer>")
    return s


def _entry_name(text: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", text).strip(" ._") or "run"


README = """AstroProc bug-report bundle

Attach this zip to a GitHub issue, with a line on what you did and what went wrong.

Look through it first. Paths, your user and computer names and your observing site (names,
coordinates, time zone, and values worked out from the site) were taken out automatically, but no
automatic check catches everything. Folder and file names inside your photo library are kept, so
check them for places and names. Dates and times are kept.

Run: {title}
Status: {status} (exit code {exit_code})

Inside:
{files}
"""


def make_bundle(job: Job, tools: dict[str, Tool], tools_dir: Path, library: str,
                folder: Path | None = None, now: dt.datetime | None = None) -> Bundle:
    """Write the bundle for `job` and return it. Raises OSError when the zip can't be written."""
    tools_dir = Path(tools_dir)
    scrub = make_scrubber(job, tools_dir, library)
    notes: list[str] = []

    # ---- gather
    log = None
    if job.log_path:
        try:
            log = _read_log(Path(job.log_path))
        except OSError:
            pass
    if log is None:
        notes.append("no log: the run has not started, or its log file is gone")
    settings: list[tuple[str, str]] = []
    if job.config_path:
        text = _read(Path(job.config_path))
        if text is not None:
            settings.append(("settings/run-config.json", text))
    if job.config and not settings:
        settings.append(("settings/run-config.json", json.dumps(job.config)))
    tool = tools.get(job.tool)
    if tool:
        own = tool.folder / f"{tool.name}_settings.json"
        text = _read(own)
        if text is not None:
            settings.append((f"settings/{own.name}", text))
    found = find_reports(job)
    if len(found) > MAX_REPORTS:
        notes.append(f"only the first {MAX_REPORTS} of the report.json files are included")
    reports: list[tuple[str, str]] = []
    for p in found[:MAX_REPORTS]:
        text = _read(p)
        if text is None:
            notes.append(f"left out (too large or unreadable): {p.parent.name}/report.json")
        else:
            reports.append((f"{p.parent.parent.name}/{p.parent.name}", text))
    if not found:
        notes.append("no report.json: the run wrote none (it may have stopped before that)")

    # ---- learn what is private, from everything, before writing anything
    try:
        site_file = sitelib.site_file(tools_dir)
        text = _read(site_file)
        if text is not None:
            data = json.loads(text)
            scrub.learn(data, inside_site=True)
    except (OSError, ValueError):
        notes.append("the site file could not be read: check the bundle for your site with care")
    job_data = job.to_dict()
    # AstroProc names a run after its folder; when that is the library, its name says no more than
    # the path did
    title = job.describe()
    if job.root and library and os.path.normcase(os.path.normpath(job.root)) \
            == os.path.normcase(os.path.normpath(library)):
        title = title.replace(f" - {Path(job.root).name}", " - <library>")
        if job_data.get("title"):
            job_data["title"] = title
    scrub.learn(job_data)
    for text in [job.extra, " ".join(f'"{a}"' if " " in a else a for a in job.argv), log or ""]:
        scrub.learn_text(text)
    scrub.add_site_name(job.site_name)
    for text in [t for _, t in settings + reports] + [ln[2:] for ln in (log or "").splitlines()
                                                      if ln.startswith("@ ")]:
        try:
            scrub.learn(json.loads(text))
        except ValueError:
            scrub.learn_text(text)

    # ---- scrub
    if job_data.get("site_name") not in ("", "auto"):
        job_data["site_name"] = "<removed>"
    for key in ("argv",):                 # an argument that follows --site or --site-name is the site
        args = list(job_data.get(key) or [])
        for i, a in enumerate(args[:-1]):
            if a in ("--site", "--site-name"):
                args[i + 1] = "<removed>"
        job_data[key] = args
    entries: list[tuple[str, str]] = [
        ("versions.json", scrub.json_text(json.dumps(versions(tools, tools_dir, job)))),
        ("job.json", scrub.json_text(json.dumps(job_data))),
    ]
    if log is not None:
        entries.append(("log.txt", scrub.log(log)))
    entries += [(name, scrub.json_text(text)) for name, text in settings]
    for i, (name, text) in enumerate(reports, 1):
        where = "_".join(_entry_name(part) for part in scrub.text(name).split("/"))
        entries.append((f"reports/{i:02d}_{where[:80]}.json", scrub.json_text(text)))

    listed = "\n".join(f"  {name}" for name, _ in entries)
    if notes:
        listed += "\n\nNotes:\n" + "\n".join(f"  {scrub.text(n)}" for n in notes)
    readme = README.format(title=scrub.text(title), status=job.status, exit_code=job.exit_code,
                           files=listed)
    entries.insert(0, ("README.txt", readme))

    # ---- write
    folder = Path(folder) if folder else sub_dir("bug_reports")
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"astroproc-bug-{_entry_name(job.tool)}-{(now or dt.datetime.now()):%Y%m%d-%H%M%S}"
    path = folder / f"{stem}.zip"
    n = 1
    while path.exists():                  # never over an earlier bundle
        n += 1
        path = folder / f"{stem}-{n}.zip"
    tmp = path.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in entries:
                z.writestr(name, text)
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return Bundle(path, [name for name, _ in entries], notes)
