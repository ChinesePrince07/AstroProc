"""Choosing what to process (no Qt): run a tool's list command and turn tick boxes into --only ids.

A tool that offers this says so in `info`:

    "choose": {"command": "list", "option": "--only", "title": "Choose targets and nights", "help": "..."}

`<tool> list --root DIR [--config FILE] --json` emits an `items` event: a tree of
{"id", "parent", "label", "kind", "detail", "done", "unticked"?}. The ids of ticked items go back
to the tool with --only (repeatable); a parent's id stands for all of its children.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import threading
from pathlib import Path

from .discovery import Tool, child_env
from .helpers import kill_if_running
from .paths import CREATE_NO_WINDOW


def choose_spec(tool: Tool | None, command: str) -> dict | None:
    """The tool's choose declaration, when it has the list command and `command` takes the option."""
    if tool is None or not tool.ok:
        return None
    spec = (tool.info or {}).get("choose")
    if not isinstance(spec, dict) or not spec.get("command") or not spec.get("option"):
        return None
    if spec["command"] not in tool.commands or not tool.supports(command, spec["option"]):
        return None
    return spec


class ListRun:
    """Runs `<tool> list` in a background thread. on_progress(text) and on_done(items, error) are called
    from that thread."""

    def __init__(self, tool: Tool, spec: dict, root: str, config: dict | None = None,
                 on_progress=None, on_done=None):
        self.tool, self.spec, self.root, self.config = tool, spec, root, config or {}
        self.on_progress = on_progress or (lambda text: None)
        self.on_done = on_done or (lambda items, error: None)
        self.proc: subprocess.Popen | None = None
        self.cancelled = False
        self._thread: threading.Thread | None = None

    def argv(self, config_path: str | None) -> list[str]:
        cmd = self.spec["command"]
        known = cmd in self.tool.options          # its --help was read; else the interface's options

        def takes(flag):
            return self.tool.supports(cmd, flag) or not known
        args = [cmd]
        if self.root and takes("--root"):
            args += ["--root", self.root]
        if config_path and takes("--config"):
            args += ["--config", config_path]
        if takes("--json"):
            args.append("--json")
        return self.tool.argv(args)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._main, name=f"list-{self.tool.name}", daemon=True)
        self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        if self._thread:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    def cancel(self) -> None:
        self.cancelled = True
        kill_if_running(self.proc)

    def _main(self) -> None:
        items, error = None, None
        try:
            with tempfile.TemporaryDirectory(prefix="astrogui_list_") as td:
                cfg = None
                if self.config:
                    cfg = str(Path(td) / "config.json")
                    Path(cfg).write_text(json.dumps(self.config, indent=2), encoding="utf-8")
                items, error = self._run(self.argv(cfg))
        except Exception as e:  # noqa: BLE001 - report, don't crash the GUI
            error = f"{type(e).__name__}: {e}"
        if self.cancelled:
            items, error = None, "cancelled"
        self.on_done(items, error)

    def _run(self, argv: list[str]) -> tuple[list[dict] | None, str | None]:
        self.proc = subprocess.Popen(argv, cwd=str(self.tool.folder), stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, env=child_env(),
                                     creationflags=CREATE_NO_WINDOW)
        errs: list[str] = []
        tail: list[str] = []

        def read_err():
            for raw in self.proc.stderr:
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line:
                    tail.append(line)
                    del tail[:-20]
        t = threading.Thread(target=read_err, daemon=True)
        t.start()
        items = None
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("event")
            if kind == "items":
                items = [dict(i) for i in ev.get("items") or [] if isinstance(i, dict) and i.get("id")]
            elif kind == "progress":
                done, total = ev.get("done"), ev.get("total")
                self.on_progress(f"{ev.get('message') or 'working'}: {done} of {total}" if total
                                 else (ev.get("message") or "working"))
            elif kind == "message":
                self.on_progress(ev.get("message") or "")
            elif kind == "error":
                errs.append(ev.get("message") or "error")
        code = self.proc.wait()
        t.join(2)
        if items is None:
            why = "; ".join(errs) or (tail[-1] if tail else f"exit code {code}")
            return None, f"{self.tool.name} {self.spec['command']} didn't list anything: {why}"
        return items, None


# --------------------------------------------------------------------------- tree logic
def children_of(items: list[dict]) -> dict[str | None, list[str]]:
    kids: dict[str | None, list[str]] = {}
    known = {i["id"] for i in items}
    for i in items:
        p = i.get("parent")
        kids.setdefault(p if p in known else None, []).append(i["id"])
    return kids


def leaves(items: list[dict]) -> list[str]:
    kids = children_of(items)
    return [i["id"] for i in items if not kids.get(i["id"])]


def expand(items: list[dict], ids) -> set[str]:
    """The leaf items --only ids select: each id itself, or every leaf under it (by the tree, or by an
    id prefix "<id>/")."""
    kids = children_of(items)
    want = {str(x).strip().strip("/\\").replace("\\", "/").lower() for x in ids or [] if str(x).strip()}
    out: set[str] = set()

    def under(i):
        if not kids.get(i):
            out.add(i)
        for c in kids.get(i, []):
            under(c)
    for it in items:
        low = it["id"].lower()
        if low in want or any(low.startswith(w + "/") for w in want):
            under(it["id"])
    return out


def default_ticks(items: list[dict]) -> set[str]:
    """What a run without --only processes: every leaf except those the tool marks unticked."""
    unt = {i["id"] for i in items if i.get("unticked")}
    return {i for i in leaves(items) if i not in unt}


def collapse(items: list[dict], ticked) -> list[str]:
    """The fewest ids that select exactly the ticked leaves: a node whose leaves are all ticked is named
    instead of its children. [] when nothing is ticked."""
    kids = children_of(items)
    ticked = set(ticked)
    memo: dict[str, bool] = {}

    def full(i) -> bool:
        if i not in memo:
            memo[i] = (i in ticked) if not kids.get(i) else all(full(c) for c in kids[i])
        return memo[i]
    out: list[str] = []

    def walk(i):
        if full(i):
            out.append(i)
        else:
            for c in kids.get(i, []):
                walk(c)
    for top in kids.get(None, []):
        walk(top)
    return out


def summary(items: list[dict], ticked) -> str:
    lv = leaves(items)
    n = len(set(ticked) & set(lv))
    kind = next((i.get("kind") for i in items if i["id"] in lv), "item") or "item"
    return f"{n} of {len(lv)} {kind}{'s' if len(lv) != 1 else ''} ticked"
