"""The Sun and Moon tools' commands, shared by solarproc and
lunarproc. Each tool keeps its own argument parser, `info` and settings (so `info` runs without
astrocore) and hands the commands that need astrocore to `run`:

  list      what a run would process: folders, captures, mosaics (and colour sets), and which have
            results already; ids for --only
  scan, process, run
            the stages (lucky.disctool), the review pause after the scan, the gear check's pause
            (exit 3, resumed with --gear-confirmed)
  file      one capture (or several images as one burst), outside the library layout

`args` is the tool's parsed arguments (the options solarproc's parser defines); `T` its DiscTool.
Exit codes: 0 ok, 1 nothing to process, 2 bad arguments or config, 3 paused for review, 4 stage failed.
"""
from __future__ import annotations

from pathlib import Path

from .. import clitools
from . import captures, disctool as D, gearcheck, runs

STAGES = ["scan", "process"]
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def run(T: D.DiscTool, args, cfg, rep) -> int:
    """The command in args.command: list, file, or scan / process / run."""
    if args.command == "list":
        return cmd_list(T, args, cfg, rep)
    if args.command == "file":
        return cmd_file(T, args, cfg, rep)
    return cmd_pipeline(T, args, cfg, rep)


# --------------------------------------------------------------------------- selection
def _q(v: str) -> str:
    return f'"{v}"' if (not v or any(c in v for c in ' \t&()[]{}^=;!\'+,`~')) else v


def resume_command(T: D.DiscTool, args, root: Path, gear_confirmed: bool = False, lists=(), values=()) -> str:
    """The exact command that continues this run after the review (or the gear check). A tool's own
    options go in too: `lists`, (flag, attribute) of repeatable ones, before --only (planetproc's
    --planet and --kind); `values`, (flag, attribute) of single ones, after --match (its --limit)."""
    parts = [clitools.command(T.tool), "run", "--root", f'"{root}"']
    for flag, attr in (*lists, ("--only", "only")):
        for v in getattr(args, attr, None) or []:
            parts += [flag, _q(v)]
    for flag, val in (("--match", getattr(args, "match", None)),
                      *((f, getattr(args, a, None)) for f, a in values),
                      ("--out", getattr(args, "out", None)), ("--output-dir", args.output_dir),
                      ("--config", args.config)):
        if val:
            parts += [flag, _q(str(val))]
    for s in getattr(args, "sets", None) or []:
        parts += ["--set", _q(s)]
    if args.overwrite:
        parts.append("--overwrite")
    if getattr(args, "skip_done", False):
        parts.append("--skip-done")
    parts += ["--from", "process"]
    gs = (getattr(args, "gear_setup", None) or "auto").strip()
    if gs.lower() != "auto":
        parts += ["--gear-setup", f'"{gs}"']
    if gear_confirmed:
        parts.append("--gear-confirmed")
    return " ".join(parts)


def gear_message(T: D.DiscTool, lines, args, root: Path) -> str:
    return ("Gear check: " + " | ".join(lines) + ". To use this gear anyway, continue with: "
            + resume_command(T, args, root, gear_confirmed=True)
            + "  -- or run again with another gear setup (or fix the setup in AstroProc's Gear tab)")


def only_ids(args) -> list[str]:
    return [p.strip().strip("/\\").replace("\\", "/") for raw in (getattr(args, "only", None) or [])
            for p in str(raw).split(";") if p.strip()]


def picked(cid: str, ids) -> bool:
    low = cid.lower()
    return any(low == i.lower() or low.startswith(i.lower() + "/") for i in ids)


def selector(args, cat):
    """(select(capture), group_select(mosaic or colour set)) for --only and --match. A mosaic or a
    colour set named in --only brings its members."""
    ids = only_ids(args)
    groups = D.groups_of(cat)
    group_ids = {m["id"].lower(): m for m in groups}
    panel_of = {p.lower(): m["id"].lower() for m in groups for p in m["panels"]}
    want = set()
    for i in ids:
        if i.lower() in group_ids:
            want |= {p.lower() for p in group_ids[i.lower()]["panels"]}

    def select(c):
        if ids and not (picked(c["id"], ids) or c["id"].lower() in want):
            return False
        if getattr(args, "match", None) and args.match.lower() not in c["id"].lower():
            return False
        return True
    select.force = {i.lower() for i in ids} | want

    def group_select(m):
        if not ids:
            return True
        return picked(m["id"], ids) or all(picked(p, ids) for p in m["panels"])
    select.panel_of = panel_of
    return select, group_select


def within(inner, only: Path):
    def select(c):
        return any(captures.within(f, only) for f in c.get("files", [])) and (inner is None or inner(c))
    select.force = getattr(inner, "force", set())
    return select


def library(T: D.DiscTool, cfg, root: Path):
    lib = captures.library_root(root, T.targets_of(cfg))
    cfg["general"]["root"] = str(lib)
    out_root = D.out_root_of(cfg)
    cfg["general"]["output_dir"] = str(out_root)
    return lib, out_root


# --------------------------------------------------------------------------- commands
def nothing_found(T: D.DiscTool, root: Path, cfg) -> str:
    """The warning when the library holds nothing to process: what the tool looks for."""
    return f"no {T.target} captures found under {root} (folders named {', '.join(cfg['general']['targets'])})"


def cmd_list(T: D.DiscTool, args, cfg, rep) -> int:
    root = cfg["general"].get("root")
    if not root or not Path(root).is_dir():
        rep.error(f"folder not found: {root}" if root else "--root is required")
        rep.run_done("error", {})
        return EXIT_ARGS
    root = Path(root)
    lib, out_root = library(T, cfg, root)
    rep.run_start(["list"], root, out_root, [])
    quiet = type(rep)(T.tool, json_mode=False, quiet=True)
    quiet.progress = lambda d, t, m="": rep.progress(d, t, m)
    cat = D.build_catalog(T, cfg, quiet, root if lib != root else None)
    captures.refresh_versions(cat)
    items, seen = [], set()
    for c in sorted((c for c in cat["captures"] if not c.get("error")), key=lambda c: c["id"]):
        parts = c["id"].split("/")
        for depth in range(1, len(parts)):
            pid = "/".join(parts[:depth])
            if pid not in seen:
                seen.add(pid)
                n = sum(1 for x in cat["captures"] if x["id"].startswith(pid + "/") and not x.get("error"))
                items.append({"id": pid, "parent": "/".join(parts[:depth - 1]) or None, "label": parts[depth - 1],
                              "kind": "folder", "detail": f"{n} capture{'s' if n != 1 else ''}", "done": None})
        bits = [c.get("kind") or "", c.get("frame_kind") or "", c.get("camera") or ""]
        if c.get("filter") and T.colour_sets:
            bits.append(f"filter {c['filter']}")
        if c.get("n_frames"):
            bits.append(f"{c['n_frames']} frames")
        if c.get("eclipse"):
            bits.append(f"{c['eclipse']}: for eclipseproc")
        if c.get("process") == "no":
            bits.append("process = no in catalog.csv")
        items.append({"id": c["id"], "parent": "/".join(parts[:-1]) or None, "label": parts[-1], "kind": "capture",
                      "detail": ", ".join(b for b in bits if b),
                      "done": Path(c["latest"]).name if c.get("latest") else None,
                      "unticked": c.get("process") == "no" or (bool(c.get("eclipse")) and
                                                               cfg["general"]["eclipse_frames"] != "process")})
    for m in cat.get("mosaics", []):
        res = runs.results(Path(m["output"]))
        parts = m["id"].split("/")
        items.append({"id": m["id"], "parent": "/".join(parts[:-1]) or None, "label": parts[-1], "kind": "mosaic",
                      "detail": f"mosaic of {len(m['panels'])} panels", "done": res[-1].name if res else None})
    for s in cat.get("colour_sets", []) if T.colour_sets else []:
        res = runs.results(Path(s["output"]))
        parts = s["id"].split("/")
        items.append({"id": s["id"], "parent": "/".join(parts[:-1]) or None, "label": parts[-1], "kind": "colour",
                      "detail": f"colour set: {'+'.join(c for c in ('L', 'IR', 'R', 'G', 'B') if c in s['channels'])}",
                      "done": res[-1].name if res else None})
    if not items:                                         # say why the list is empty, as scan does (#121)
        rep.warning(nothing_found(T, root, cfg))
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


def cmd_pipeline(T: D.DiscTool, args, cfg, rep) -> int:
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
    lib, out_root = library(T, cfg, root)
    only = root if lib != root else None
    mode = "overwrite" if args.overwrite else ("skip_done" if args.skip_done else "reprocess")
    stages = STAGES[STAGES.index(args.start):] if args.command == "run" else [args.command]
    review = args.command == "run" and cfg["general"]["review"]
    pause_at = next((s for s in stages[:-1] if s in cfg["general"]["review_points"]), None) if review else None
    folder = D.catalog_dir(T, cfg)
    cat = None
    if (folder / "catalog.json").exists():
        try:
            cat = captures.load_catalog(folder)
        except (OSError, ValueError):
            cat = None
    rep.run_start(stages, root, out_root,
                  [{"name": c["id"], "source": D.source_of(c), "date": c.get("date"), "out": c["output"]}
                   for c in (cat or {}).get("captures", []) if not c.get("error")])
    outputs: dict = {}
    if "scan" in stages:
        cat = D.stage_scan(T, cfg, rep, only)
        outputs["scan"] = {"catalog_csv": str(folder / "catalog.csv"), "catalog_json": str(folder / "catalog.json")}
        if not cat["captures"]:
            rep.warning(nothing_found(T, root, cfg))
            rep.run_done("nothing", outputs)
            return EXIT_NOTHING
        if args.command == "scan":
            rep.run_done("ok", outputs)
            return EXIT_OK
        select, _ms = selector(args, cat)
        if only is not None:
            select = within(select, only)
        todo, skipped, _ex = D.plan_captures(T, cat, select, mode, getattr(args, "out", None))
        infos = D.gear_checks(T, [t[0] for t in todo], args.gear_setup, args.gear_confirmed, rep)
        D.save_catalog(T, cat, cfg, log=rep.warning)
        gear_lines = gearcheck.group_mismatches(D.unconfirmed(infos))
        if gear_lines or pause_at == "scan":
            if gear_lines:
                msg = gear_message(T, gear_lines, args, root)
            else:
                again = sum(1 for _r, _o, prev in todo if prev)
                ecl = sum(1 for r, _o, _p in todo if r.get("eclipse"))
                sets = f", {len(cat.get('colour_sets', []))} colour sets" if T.colour_sets else ""
                msg = (f"check {folder / 'catalog.csv'}: {len(todo)} captures to process"
                       + (f" ({again} again, into new folders; their earlier results are kept)" if again else "")
                       + (f", {ecl} of them taken during an eclipse (for eclipseproc)" if ecl else "")
                       + (f", {len(skipped)} already processed (skipped)" if skipped else "")
                       + f", {len(cat.get('mosaics', []))} mosaics{sets}. Set process = no for any capture to leave "
                       + f"out; then resume with: {resume_command(T, args, root)}")
            rep.review_needed(msg, {"catalog_csv": str(folder / "catalog.csv"), "images": []})
            rep.run_done("paused", outputs)
            return EXIT_PAUSED
    if cat is None:
        rep.info("no catalogue yet: scanning first")
        cat = D.stage_scan(T, cfg, rep, only)
    missing = [i for i in only_ids(args) if not any(picked(c["id"], [i]) for c in cat["captures"])
               and not any(m["id"].lower() == i.lower() for m in D.groups_of(cat))]
    if missing:
        what = "folder, capture, mosaic or colour set" if T.colour_sets else "folder, capture or mosaic"
        rep.error(f"--only: no {what} called " + ", ".join(f"'{m}'" for m in missing)
                  + " (the list command shows the names)")
        rep.run_done("error", outputs)
        return EXIT_ARGS
    select, group_select = selector(args, cat)
    if only is not None:
        select = within(select, only)
    if args.out:
        cands = [c for c in cat["captures"] if not c.get("error") and c.get("process") != "no" and select(c)]
        if len(cands) != 1:
            rep.error(f"--out needs exactly one capture, but {len(cands)} match: narrow it with --only")
            rep.run_done("error", outputs)
            return EXIT_ARGS
    status, summary, outs = D.stage_process(T, cfg, cat, rep, select, mode, args.keep_work, args.out,
                                            args.gear_setup, args.gear_confirmed, group_select)
    outputs["process"] = outs
    rep.say(f"\nProcessed: {summary}")
    if status == "paused":
        rep.review_needed(gear_message(T, gearcheck.group_mismatches(summary["gear_held"]), args, root),
                          {"catalog_csv": str(folder / "catalog.csv"), **outs})
        rep.run_done("paused", outputs)
        return EXIT_PAUSED
    rep.run_done(status, outputs)
    return {"ok": EXIT_OK, "nothing": EXIT_NOTHING}.get(status, EXIT_FAILED)


def cmd_file(T: D.DiscTool, args, cfg, rep) -> int:
    from . import sources
    paths = [Path(p).resolve() for p in args.paths]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        rep.error(f"file not found: {', '.join(missing)}")
        rep.run_done("error", {})
        return EXIT_ARGS
    first = paths[0]
    if not cfg["general"].get("root"):
        cfg["general"]["root"] = str(first.parent)
    if len(paths) == 1 and first.suffix.lower() in sources.VIDEO_EXTS:
        rec = captures.video_record(first)
        if rec.get("error"):
            rep.error(f"cannot read {first}: {rec['error']}")
            rep.run_done("error", {})
            return EXIT_ARGS
    else:
        groups, bad = captures.still_groups(first.parent, [p.name for p in paths], gap_s=1e12)
        if not groups:
            rep.error(f"cannot read {first}: {bad[0]['reason'] if bad else 'not a capture'}")
            rep.run_done("error", {})
            return EXIT_ARGS
        g = groups[0]
        rec = {**g["meta"], "files": g["files"], "kind": "burst" if len(g["files"]) > 1 else "single",
               "start_utc": captures.fmt_utc(min(g["times"])), "n_frames": len(g["files"]) if not g["cube"] else
               g["meta"].get("n_frames")}
    rec.update(id=first.stem, relpath=first.name, target=T.target,
               date=captures.capture_date(first.parent.parts, rec.get("start_utc")))
    try:
        rec.update(captures.probe(rec))
    except Exception as e:  # noqa: BLE001
        rec["probe_error"] = str(e)
    e = D.eclipse_of(T, rec, cfg)
    rec["eclipse"] = D.eclipse_name(T, e) if e else ""
    base = Path(args.out) if args.out else first.parent / f"{T.tool}_{first.stem}"
    out, prev = runs.plan_run_folder(base, T.version, "overwrite" if args.overwrite else "reprocess",
                                     stamp_first=not args.out)
    rep.run_start(["process"], first.parent, out, [{"name": rec["id"], "source": str(first), "date": rec["date"],
                                                    "out": str(out)}])
    infos = D.gear_checks(T, [rec], args.gear_setup, True, rep)
    rep.session_start(rec["id"], str(first), out, rec.get("date"))
    rep.stage_start("process", total=rec.get("n_frames"))
    res = D.process_capture(T, rec, cfg, [], rep, out, prev, infos[rec["id"]])
    images = D.capture_end(T, rep, rec["id"], res, out)
    st = res.get("status")
    status = "ok" if st in ("ok", D.HANDOFF) else ("nothing" if st == "no_target" else "error")
    rep.run_done(status, {"process": {"images": images, "captures": {rec["id"]: str(out)}}})
    return {"ok": EXIT_OK, "nothing": EXIT_NOTHING}.get(status, EXIT_FAILED)
