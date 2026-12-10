"""A tiny tool that follows the astro-pipeline interface, for testing AstroProc."""
import argparse
import json
import sys
import time
from pathlib import Path

STAGES = ["inventory", "calibrate", "stack", "finish"]
REVIEW = ["inventory", "stack"]
# how a resume command starts, as the real tools write it (#122); quoted, as a path with a space would be
PY = '"' + sys.executable + '"'


def emit(ev, **kw):
    rec = {"event": ev, "tool": "fakeproc", "time": "2026-11-01T12:00:00"}
    rec.update(kw)
    print(json.dumps(rec), flush=True)


def main():
    p = argparse.ArgumentParser(prog="fakeproc")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("info")
    ic = sub.add_parser("init-config")
    ic.add_argument("file")

    def common(sp):
        sp.add_argument("--root", required=True, help="photo library")
        sp.add_argument("--target", action="append", help="only this folder (repeatable)")
        sp.add_argument("--night", metavar="YYYY-MM-DD", help="only this night")
        sp.add_argument("--only", action="append", metavar="ID", help="exactly this target or TARGET/NIGHT (repeatable)")
        sp.add_argument("--mode", choices=["fast", "slow"], help="how to run")
        sp.add_argument("--fail", action="store_true", help="make the stack stage fail")
        sp.add_argument("--config")
        sp.add_argument("--workers", type=int, help="fake items processed in parallel (each needs about 1 MB)")
        sp.add_argument("--json", action="store_true")
        sp.add_argument("--overwrite", action="store_true")
        sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE")
        sp.add_argument("--gear-setup", default="auto", metavar="SETUP", help="gear setup (Gear tab)")
        sp.add_argument("--site-name", default="", metavar="NAME", help="saved site (Site tab)")
        sp.add_argument("--gear-confirmed", action="store_true", help="carry on when the gear check disagrees")
        return sp

    for s in STAGES:
        common(sub.add_parser(s))
    pl = sub.add_parser("plan", help="plan a night")
    pl.add_argument("--designation", required=True, help="the object")
    pl.add_argument("--days", type=int, help="nights to plan")
    pl.add_argument("--root", help="photo library (optional)")
    pl.add_argument("--config")
    pl.add_argument("--json", action="store_true")
    ls = sub.add_parser("list", help="what a run would process")
    ls.add_argument("--root", required=True, help="photo library")
    ls.add_argument("--config")
    ls.add_argument("--json", action="store_true")
    r = common(sub.add_parser("run"))
    r.add_argument("--review", action="store_true")
    r.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0])
    a = p.parse_args()
    if a.command == "info":
        print(json.dumps({"tool": "fakeproc", "version": "9.9", "title": "Fake processing", "category": "deep-space",
                          "stages": STAGES, "review_points": REVIEW,
                          "commands": ["info", "init-config", "run"] + STAGES + ["plan", "list"],
                          "choose": {"command": "list", "option": "--only", "title": "Choose fake targets",
                                     "help": "Tick targets or nights."},
                          "extra_commands": [{"name": "plan", "title": "Plan a night",
                                              "description": "When to observe.", "root": "optional"}],
                          "settings": [{"key": "general.workers", "default": 0, "type": "int"},
                                       {"key": "stack.sigma", "default": 3.0, "type": "float",
                                        "help": "clipping threshold in noise units"},
                                       {"key": "stack.method", "default": "mean", "type": "str",
                                        "choices": ["mean", "median"], "help": "how frames are combined"},
                                       {"key": "stack.use_flat", "default": True, "type": "bool"},
                                       {"key": "finish.looks", "default": ["natural"], "type": "list"},
                                       {"key": "finish.path", "default": None, "type": "number|null"},
                                       {"key": "site.name", "default": "home", "type": "str"}]}, indent=1))
        return 0
    cfg = json.loads(Path(a.config).read_text()) if a.config else {}
    if a.command == "list":
        emit("run_start", stages=["list"], root=a.root, out=a.root, sessions=[])
        emit("progress", done=1, total=2, message="reading dates")
        if not Path(a.root).is_dir():
            emit("error", message=f"folder not found: {a.root}")
            emit("run_done", status="error", outputs={})
            return 2
        items = [{"id": "M1", "parent": None, "label": "M1", "kind": "target", "detail": "2 nights", "done": None},
                 {"id": "M1/2026-01-01", "parent": "M1", "label": "2026-01-01", "kind": "night", "detail": "10 frames",
                  "done": "2026-01-01_processed-20261101-1200_v9.9"},
                 {"id": "M1/2026-01-02", "parent": "M1", "label": "2026-01-02", "kind": "night", "detail": "12 frames",
                  "done": None},
                 {"id": "M2", "parent": None, "label": "M2", "kind": "target", "detail": "1 night", "done": None},
                 {"id": "M2/2026-02-01", "parent": "M2", "label": "2026-02-01", "kind": "night", "detail": "5 frames",
                  "done": None, "unticked": True}]
        emit("items", root=a.root, items=items)
        emit("run_done", status="ok", outputs={})
        return 0
    if a.command == "plan":
        base = Path(a.root) if a.root else Path.cwd()
        out = base / "_processed" / "_plans" / a.designation
        emit("run_start", stages=["plan"], root=str(base), out=str(out), sessions=[])
        emit("stage_start", stage="plan", text=f"plan for {a.designation}")
        out.mkdir(parents=True, exist_ok=True)
        (out / "plan.txt").write_text(f"plan for {a.designation}, {a.days or 14} nights\n")
        emit("stage_done", stage="plan", summary={"nights": a.days or 14},
             outputs={"plan": str(out / "plan.txt"), "images": [str(out / "field.png")]})
        emit("run_done", status="ok", outputs={"plan": str(out / "plan.txt")})
        return 0
    out = Path(a.root) / "_processed" / "Fake" / "2026-11-01"
    stages = [a.command] if a.command in STAGES else STAGES[STAGES.index(a.start):]
    emit("run_start", stages=stages, root=a.root, out=str(out), sessions=["Fake 2026-11-01"])
    emit("session_start", session="Fake 2026-11-01", source=a.root, out=str(out), date="2026-11-01")
    print(f"config seen: {json.dumps(cfg)}", file=sys.stderr, flush=True)
    if a.only:
        emit("message", level="info", message=f"only: {a.only}")
    for st in stages:
        emit("stage_start", session="Fake 2026-11-01", stage=st, total=3)
        for i in range(1, 4):
            time.sleep(0.02)
            emit("progress", session="Fake 2026-11-01", stage=st, done=i, total=3, message=f"frame {i}")
        if st == "stack" and a.fail:
            emit("error", stage=st, message="stack blew up")
            emit("run_done", status="error", outputs={})
            return 4
        if st == "calibrate":
            emit("message", stage=st, level="warning", message="no flats")
            emit("message", stage=st, level="info", message=f"gear {a.gear_setup} confirmed={a.gear_confirmed}")
        out.mkdir(parents=True, exist_ok=True)
        img = out / f"{st}.jpg"
        emit("stage_done", session="Fake 2026-11-01", stage=st, summary={"n": 3},
             outputs={"folder": str(out), "images": [str(img)]})
        if st == "inventory" and a.gear_setup == "Wrong" and not a.gear_confirmed:
            emit("review_needed", session="Fake 2026-11-01", stage=st,
                 message=f'Gear check: frames from another camera. To use this gear anyway, continue with: '
                         f'{PY} -m fakeproc run --root "{a.root}" --from calibrate --gear-setup "Wrong" '
                         '--gear-confirmed',
                 outputs={})
            emit("run_done", status="paused", outputs={})
            return 3
        if a.command == "run" and a.review and st in REVIEW and st != stages[-1]:
            nxt = STAGES[STAGES.index(st) + 1]
            more = " --review" if any(STAGES.index(x) > STAGES.index(st) for x in REVIEW) and nxt != "finish" else ""
            emit("review_needed", session="Fake 2026-11-01", stage=st,
                 message=f'check {st}, then resume with: {PY} -m fakeproc run --root "{a.root}" --from {nxt}{more}',
                 outputs={"sheet": str(out / "sheet.jpg")})
            emit("run_done", status="paused", outputs={})
            return 3
    emit("session_done", session="Fake 2026-11-01", status="ok", out=str(out))
    emit("run_done", status="ok", outputs={"finished": [str(out / "finish.jpg")]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
