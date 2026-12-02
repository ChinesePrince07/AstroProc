"""Talking to a tool's live (interactive) process, e.g. `astroplan serve` for the Planner tab.

A tool offers one with `info["interactive"] = {"command": "serve", "protocol": "astroplan/1",
"title": "Planner"}`. The process reads one JSON request per line on stdin and answers with one
JSON object per line on stdout (first {"event": "ready", ...}). LiveClient starts it with the tool's
own Python (as every run), sends requests with an increasing "id", and hands every answer to a
callback from a reader thread (the UI turns that into a Qt signal). Qt-free, so it can be tested
without a window.
"""
from __future__ import annotations

import json
import subprocess
import threading
from collections import deque

from .discovery import Tool, child_env
from .paths import CREATE_NO_WINDOW, sub_dir


def interactive(tool: Tool | None) -> dict | None:
    """The tool's interactive view, if it has one: {"command", "protocol", "title"}."""
    d = ((tool.info or {}).get("interactive") if tool else None) or None
    return d if isinstance(d, dict) and d.get("command") and d.get("protocol") else None


class LiveClient:
    def __init__(self, tool: Tool, library: str, config: dict | None, on_message, on_exit=None):
        self.tool = tool
        self.library = library
        self.config = config
        self.on_message = on_message          # fn(dict): answers and events, from the reader thread
        self.on_exit = on_exit                # fn(code, stderr tail)
        self.proc: subprocess.Popen | None = None
        self.next_id = 0
        self.ready = False
        self.stderr_tail: deque[str] = deque(maxlen=40)
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ process
    def argv(self) -> list[str]:
        d = interactive(self.tool)
        args = [d["command"]]                 # the protocol's contract: --root and --config are understood
        if self.library:
            args += ["--root", self.library]
        if self.config:
            p = sub_dir("live") / f"{self.tool.name}_config.json"
            p.write_text(json.dumps(self.config, indent=1), encoding="utf-8")
            args += ["--config", str(p)]
        return self.tool.argv(args)

    def start(self) -> None:
        self.stop()
        self.ready = False
        self.proc = subprocess.Popen(self.argv(), cwd=str(self.tool.folder), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                     errors="replace", bufsize=1, env=child_env(), creationflags=CREATE_NO_WINDOW)
        threading.Thread(target=self._read_out, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._read_err, args=(self.proc,), daemon=True).start()

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            if p.poll() is None:
                p.stdin.write(json.dumps({"id": -1, "op": "quit"}) + "\n")
                p.stdin.flush()
                p.wait(timeout=3)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        if p.poll() is None:
            p.kill()

    # ------------------------------------------------------------------ requests
    def send(self, op: str, **params) -> int:
        """Send a request; returns its id (answers carry it)."""
        if not self.running():
            self.start()
        with self.lock:
            self.next_id += 1
            rid = self.next_id
            msg = json.dumps(dict(params, id=rid, op=op))
            try:
                self.proc.stdin.write(msg + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError, AttributeError) as e:
                self.on_message({"id": rid, "ok": False, "error": f"the planner process isn't running ({e})"})
        return rid

    # ------------------------------------------------------------------ readers
    def _read_out(self, p: subprocess.Popen) -> None:
        for line in p.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self.stderr_tail.append(line)
                continue
            if msg.get("event") == "ready":
                self.ready = True
            self.on_message(msg)
        code = p.wait()
        if self.on_exit and p is self.proc:
            self.on_exit(code, "\n".join(self.stderr_tail))

    def _read_err(self, p: subprocess.Popen) -> None:
        for line in p.stderr:
            self.stderr_tail.append(line.rstrip())


