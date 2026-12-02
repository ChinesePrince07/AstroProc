"""Choosing what to process: a tool's `list` command and its `--only ID` option.

`<tool> list --root DIR --json` emits one `items` event listing what a run would process, as a
tree; AstroProc's Choose... dialog shows it with tick boxes and passes the ticked items back with
`--only ID` (repeatable). An item's `id` selects exactly that item; a parent's id selects all of
its children. Item:

    {"id": "M42 - Orion Nebula/2026-01-10", "parent": "M42 - Orion Nebula",
     "label": "2026-01-10", "kind": "night", "detail": "84 frames", "done": "2026-01-10_processed-..."}

`parent` is null for the top level; `done` names the newest run folder with results (or is null).
Ids are '/'-separated paths of names, so the same id works in a settings profile and on the
command line. For deepskyproc and cometproc: "<target folder name>" and "<target>/<YYYY-MM-DD>".
"""
from __future__ import annotations

import sys


def parse_only(only) -> dict[str, set[str] | None] | None:
    """--only values -> {target name (lower case): None (all nights) or {nights}}; None when no
    --only was given. Accepts "Target", "Target/YYYY-MM-DD" and ';'-separated lists."""
    if not only:
        return None
    out: dict[str, set[str] | None] = {}
    for raw in only:
        for part in str(raw).split(";"):
            part = part.strip().strip("/\\")
            if not part:
                continue
            target, _, night = part.replace("\\", "/").partition("/")
            key = target.strip().lower()
            if not night.strip():
                out[key] = None                       # the whole target
            elif key not in out or out[key] is not None:
                out.setdefault(key, set()).add(night.strip())
    return out


def session_items(sessions, newest_done=None) -> list[dict]:
    """The `items` of target/night sessions (deepskyproc, cometproc): one item per target and one per
    night. newest_done(session) -> name of the newest run folder with results, or None."""
    items: list[dict] = []
    by_target: dict[str, list] = {}
    for s in sessions:
        by_target.setdefault(s.object, []).append(s)
    for target in sorted(by_target, key=str.lower):
        nights = sorted(by_target[target], key=lambda s: s.night)
        frames = sum(len(s.files) for s in nights)
        items.append({"id": target, "parent": None, "label": target, "kind": "target",
                      "detail": f"{len(nights)} night{'s' if len(nights) != 1 else ''}, {frames} frames",
                      "done": None})
        for s in nights:
            done = newest_done(s) if newest_done else None
            items.append({"id": f"{target}/{s.night}", "parent": target, "label": s.night, "kind": "night",
                          "detail": f"{len(s.files)} frames" + (", small set" if getattr(s, "small", False) else ""),
                          "done": done})
    return items


def emit_items(rep, items: list[dict], root) -> None:
    """The list command's output: an `items` event (--json), else an indented text tree."""
    if rep.json_mode:
        rep.emit("items", root=str(root), items=items)
        return
    depth: dict[str | None, int] = {None: -1}
    for it in items:
        d = depth.get(it.get("parent"), -1) + 1
        depth[it["id"]] = d
        done = f"  [done: {it['done']}]" if it.get("done") else ""
        print(f"{'  ' * d}{it['label']}  ({it.get('detail') or ''}){done}", file=sys.stdout)
    print(f"\n{len(items)} items. Pick some with --only ID (repeatable), e.g. --only \"{items[-1]['id']}\""
          if items else "nothing found", file=sys.stdout)


