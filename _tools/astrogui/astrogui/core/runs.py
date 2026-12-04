"""Runs under `_processed`: the latest ones across every tool, and what one run produced. Qt-free.

Every run of every tool is a folder named `<base>_processed-<YYYYMMDD-HHMM>[-n]_v<version>`
(`astro-pipeline-interface.md`, *Output*); a same-minute collision adds `-n`. Folders from before
runs were stamped (plain names) are not runs here: they carry no time to sort by. Never raises on
odd folders.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

RUN_RE = re.compile(r"^(?P<base>.+?)_processed-(?P<stamp>\d{8}-\d{4})(?:-(?P<n>\d+))?_v(?P<version>[\w.+-]+)$")
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
MAX_DEPTH = 4                      # `_processed/<Object>/<date>/<run>` is 3 deep; combined runs one more
MAX_FILES = 20000                  # a summary of a huge run stops counting here (and says so)


@dataclass
class Run:
    path: Path
    obj: str                       # the imaging object folder (`Jupiter`, `Solar Eclipse`, ...)
    base: str                      # what the run is named after (a date, a capture, `combined`)
    when: datetime
    version: str
    n: int = 1                      # 2, 3 ... for a second run in the same minute

    @property
    def label(self) -> str:
        what = self.base if self.base and self.base != self.obj else ""
        again = f" (run {self.n})" if self.n > 1 else ""
        return f"{self.obj}  ·  {what + '  ·  ' if what else ''}{self.when:%Y-%m-%d %H:%M}{again}  ·  v{self.version}"

    @property
    def short_label(self) -> str:
        """Two short lines for the Latest runs list: what, then when and the version."""
        what = self.base if self.base and self.base != self.obj else ""
        again = f" (run {self.n})" if self.n > 1 else ""
        return (f"{self.obj}" + (f" · {what}" if what else "")
                + f"\n{self.when:%Y-%m-%d %H:%M}{again} · v{self.version}")


@dataclass
class Summary:
    run: Run | None = None
    pictures: int = 0
    finished: int = 0              # pictures in a `finished` folder
    files: dict[str, int] = field(default_factory=dict)       # other files by extension (without the dot)
    size: int = 0                  # bytes, everything counted
    newest: datetime | None = None # the last file written
    truncated: bool = False
    gear_warnings: int = 0

    @property
    def other_files(self) -> int:
        return sum(self.files.values())


def parse_run(path: Path, processed: Path | None = None) -> Run | None:
    m = RUN_RE.match(path.name)
    if not m:
        return None
    try:
        when = datetime.strptime(m["stamp"], "%Y%m%d-%H%M")
    except ValueError:
        return None
    obj = ""
    if processed is not None:
        try:
            rel = path.relative_to(processed).parts
            obj = rel[0] if len(rel) > 1 else ""
        except ValueError:
            pass
    base = m["base"]
    return Run(path=path, obj=obj or base, base=base, when=when, version=m["version"], n=int(m["n"] or 1))


def find_runs(processed: Path, limit: int = 30) -> list[Run]:
    """The newest runs under `processed`, newest first (at most `limit`)."""
    runs: list[Run] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False) or e.name.startswith((".", "_tmp")):
                    continue
            except OSError:
                continue
            p = Path(e.path)
            run = parse_run(p, processed)
            if run:
                runs.append(run)             # a run's own subfolders are not runs
            elif depth < MAX_DEPTH:
                walk(p, depth + 1)

    if processed.is_dir():
        walk(processed, 1)
    runs.sort(key=lambda r: (r.when, r.n, str(r.path)), reverse=True)
    return runs[:limit]


def run_of(folder: Path, processed: Path | None = None) -> Run | None:
    """The run `folder` is, or is inside of (a run's `finished` folder shows its run)."""
    for p in (folder, *folder.parents):
        run = parse_run(p, processed)
        if run:
            return run
        if processed is not None and p == processed:
            break
    return None


def summarize(folder: Path, processed: Path | None = None) -> Summary:
    """What is in `folder` (a run, or any folder inside one): counts, size, newest file."""
    s = Summary(run=run_of(folder, processed))
    newest = 0.0
    seen = 0

    def walk(d: Path, depth: int, in_finished: bool) -> None:
        nonlocal newest, seen
        try:
            entries = list(os.scandir(d))
        except OSError:
            return
        for e in entries:
            if seen >= MAX_FILES:
                s.truncated = True
                return
            try:
                if e.is_dir(follow_symlinks=False):
                    if depth < MAX_DEPTH and not e.name.startswith("."):
                        walk(Path(e.path), depth + 1, in_finished or e.name.lower() == "finished")
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            seen += 1
            s.size += st.st_size
            newest = max(newest, st.st_mtime)
            ext = os.path.splitext(e.name)[1].lower()
            if ext in IMAGE_EXT:
                s.pictures += 1
                if in_finished:
                    s.finished += 1
            elif ext:
                s.files[ext[1:]] = s.files.get(ext[1:], 0) + 1

    if folder.is_dir():
        walk(folder, 0, folder.name.lower() == "finished")
    if newest:
        s.newest = datetime.fromtimestamp(newest)
    try:
        from . import gearinfo
        info = gearinfo.find(folder, processed)
        s.gear_warnings = info.warnings if info else 0
    except Exception:        # noqa: BLE001 - an odd record must never break the summary
        pass
    return s


def human_size(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if x < 1024 or unit == "GB":
            return f"{x:.0f} {unit}" if unit == "B" else f"{x:.1f} {unit}"
        x /= 1024
    return f"{n} B"


def summary_lines(s: Summary) -> list[str]:
    """The summary as plain lines for the Results tab."""
    out: list[str] = []
    if s.run:
        out.append(f"Run {s.run.when:%Y-%m-%d %H:%M}, version {s.run.version}")
    pics = f"{s.pictures} picture{'s' if s.pictures != 1 else ''}"
    if s.finished:
        pics += f", {s.finished} of them finished"
    out.append(pics + (" (counting stopped early)" if s.truncated else ""))
    if s.files:
        top = sorted(s.files.items(), key=lambda kv: (-kv[1], kv[0]))
        shown = ", ".join(f"{n} {ext.upper()}" for ext, n in top[:6])
        more = f" and {len(top) - 6} more kinds" if len(top) > 6 else ""
        out.append(f"{s.other_files} other file{'s' if s.other_files != 1 else ''}: {shown}{more}")
    out.append(f"{human_size(s.size)} in all" + (f", last written {s.newest:%Y-%m-%d %H:%M}" if s.newest else ""))
    return out
