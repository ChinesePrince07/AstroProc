"""Checks AstroProc's Qt-free core against a fake tool and (if given) the real tools.

    python tests/core_check.py [REAL_TOOLS_DIR]
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import discovery, jobs, profiles, runner, state  # noqa: E402
from astrogui.core.helpparse import parse_help  # noqa: E402,F401  (import check)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ---------------------------------------------------------------- tools dir: fake + real
tools_dir = Path(tempfile.mkdtemp(prefix="tools_")) / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
real = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if real:
    for d in real.iterdir():
        if d.is_dir():
            shutil.copytree(d, tools_dir / d.name, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
(tools_dir / "astrogui").mkdir()      # must be skipped
library = tools_dir.parent

tools = {t.name: t for t in discovery.discover(tools_dir, force=True)}
check("astrogui" not in tools, "astrogui folder is not a tool")
fake = tools["fakeproc"]
check(fake.ok, f"fakeproc probed ({fake.error})")
check(fake.stages == ["inventory", "calibrate", "stack", "finish"], "fakeproc stages")
check(fake.review_points == ["inventory", "stack"], "fakeproc review points")
opts = {o.flag: o for o in fake.options["run"]}
check(set(opts) >= {"--target", "--night", "--mode", "--fail", "--root", "--review", "--from"}, "fake run options parsed")
check(opts["--target"].repeatable and opts["--target"].kind == "dir", "--target is a repeatable folder")
check(opts["--mode"].choices == ["fast", "slow"], "--mode choices")
check(opts["--fail"].kind == "switch", "--fail is a switch")
check(opts["--root"].required, "--root required")
check("inventory" in fake.options, "stage command options parsed")
check([d["name"] for d in fake.extra_commands] == ["plan"] and fake.extra("plan")["title"] == "Plan a night",
      "extra command listed")
check({o.flag for o in fake.options.get("plan", [])} >= {"--designation", "--days", "--root"}, "extra command options parsed")
check(not fake.root_required("plan") and fake.root_required("run"), "root optional for the extra command")
check(any(s.get("choices") == ["mean", "median"] for s in fake.settings), "setting choices passed through")

# a tool with no .venv whose fallback Python lacks its requirements is flagged before any run
_req = tools_dir / "fakeproc" / "requirements.txt"
# (a package this Python has, whatever it is: astrogui's own .venv has no numpy or OpenCV)
from importlib.metadata import distributions  # noqa: E402
_here = next(d.metadata["Name"] for d in distributions() if d.metadata["Name"])
_req.write_text(f"{_here}\nnot-a-real-package-xyz>=1\n", encoding="utf-8")
_gone = discovery.missing_packages([sys.executable], tools_dir / "fakeproc")
check(_gone == ["not-a-real-package-xyz"], f"only the missing requirement is reported ({_gone})")
_req.write_text("", encoding="utf-8")
check(discovery.missing_packages([sys.executable], tools_dir / "fakeproc") == [], "nothing missing when requirements are met")
_req.write_text("not-a-real-package-xyz>=1\n", encoding="utf-8")
_t = discovery.probe("fakeproc", tools_dir / "fakeproc", "fakeproc",
                     discovery.resolve_launcher(tools_dir / "fakeproc", "fakeproc"))
check(not _t.ok and "no .venv" in (_t.error or "") and "not-a-real-package-xyz" in (_t.error or "")
      and "Set up environment" not in (_t.error or ""),
      f"tool without .venv and missing packages is flagged, the fix left to the Run tab's box: {_t.error}")
_req.unlink()

# choosing what to process: the tool's list command and --only (the Run tab's Choose... button)
from astrogui.core import choose  # noqa: E402
spec = choose.choose_spec(fake, "run")
check(spec is not None and spec["option"] == "--only" and choose.choose_spec(fake, "plan") is None,
      "choose offered for run, not for the extra command")
got = {}
lr = choose.ListRun(fake, spec, str(tools_dir), {"stack": {"sigma": 2.0}},
                    on_progress=lambda t: got.setdefault("progress", t),
                    on_done=lambda items, err: got.update(items=items, err=err))
lr.start()
check(lr.wait(60) and got.get("err") is None and [i["id"] for i in got.get("items") or []]
      == ["M1", "M1/2026-01-01", "M1/2026-01-02", "M2", "M2/2026-02-01"], f"list run: {got}")
check("reading dates" in (got.get("progress") or ""), "list progress passed on")
items = got.get("items") or []
check(choose.leaves(items) == ["M1/2026-01-01", "M1/2026-01-02", "M2/2026-02-01"], "leaves")
check(choose.default_ticks(items) == {"M1/2026-01-01", "M1/2026-01-02"}, "an unticked item starts unticked")
check(choose.collapse(items, {"M1/2026-01-01", "M1/2026-01-02", "M2/2026-02-01"}) == ["M1", "M2"]
      and choose.collapse(items, {"M1/2026-01-02", "M2/2026-02-01"}) == ["M1/2026-01-02", "M2"]
      and choose.collapse(items, set()) == [], "collapse names whole parents")
check(choose.expand(items, ["M1", "m2/2026-02-01"]) == {"M1/2026-01-01", "M1/2026-01-02", "M2/2026-02-01"},
      "expand ids to leaves (any case)")
check(choose.summary(items, {"M1/2026-01-02"}) == "1 of 3 nights ticked", "summary")
bad = {}
lr2 = choose.ListRun(fake, spec, str(tools_dir / "nope"), None, on_done=lambda i, e: bad.update(items=i, err=e))
lr2.start()
check(lr2.wait(60) and bad.get("items") is None and "folder not found" in (bad.get("err") or ""),
      f"list error reported ({bad})")
ja = jobs.build_args(jobs.Job(tool="fakeproc", root="E:/Lib", options={"--only": ["M1/2026-01-02", "M2"]}), fake)
check(ja.count("--only") == 2 and "M1/2026-01-02" in ja and "M2" in ja, f"--only passed per id ({ja})")

# cache: second discover comes from cache, and a code change invalidates it
t2 = discovery.discover(tools_dir)
check(any(t.name == "fakeproc" and t.ok for t in t2), "cached discovery")
fp1 = discovery.fingerprint(tools_dir)
(tools_dir / "fakeproc" / "fakeproc" / "extra.py").write_text("# changed\n")
check(discovery.fingerprint(tools_dir) != fp1, "editing a tool changes the fingerprint")
(tools_dir / "sharedcore" / "sharedcore").mkdir(parents=True)
(tools_dir / "sharedcore" / "sharedcore" / "__init__.py").write_text("x = 1\n")
fp2 = discovery.fingerprint(tools_dir)
check("sharedcore" not in {t[0] for t in discovery.find_tool_folders(tools_dir)}, "shared code folder is not a tool")
(tools_dir / "sharedcore" / "sharedcore" / "__init__.py").write_text("x = 22\n")
check(discovery.fingerprint(tools_dir) != fp2, "editing shared code (astrocore) changes the fingerprint")

# ---------------------------------------------------------------- command line
job = jobs.Job(tool="fakeproc", root=str(library), review=True, workers=2,
               options={"--target": [str(library / "M42"), str(library / "M31")], "--mode": "fast",
                        "--fail": False, "--nonexistent": "x"},
               extra='--night 2026-11-01', config={"stack": {"sigma": 2.5}})
args = jobs.build_args(job, fake, "C:/cfg.json")
check(args[:3] == ["run", "--root", str(library)], "args start with run --root")
check("--review" in args and "--json" in args and args.count("--target") == 2, "review, json, repeated target")
check("--nonexistent" not in args and "--fail" not in args, "unsupported/false options left out")
check(args[args.index("--workers") + 1] == "2" and "--config" in args, "workers and config")
check(args[-3:] == ["--night", "2026-11-01", "--json"], "extra arguments before --json")
check(discovery.split_command(r'--target "D:\Astro\M 42" --x') == [r"--target", r"D:\Astro\M 42", "--x"],
      "Windows paths survive splitting")

# ---------------------------------------------------------------- resume parsing
nxt, rv = jobs.parse_resume('x, then resume with: deepskyproc run --root "E:\\A B" --from calibrate --review',
                            "inventory", ["inventory", "calibrate", "stack", "integrate", "finish"], ["inventory", "stack"])
check((nxt, rv) == ("calibrate", True), "resume parsed from message")
nxt, rv = jobs.parse_resume("check it", "stack", ["inventory", "calibrate", "stack", "integrate", "finish"],
                            ["inventory", "stack"])
check((nxt, rv) == ("integrate", False), "resume derived from stage")


# ---------------------------------------------------------------- running
def run(job, tool):
    events, texts = [], []
    jp = runner.JobProcess(job, tool, on_event=events.append, on_text=lambda s, e: texts.append((s, e)))
    jp.start()
    jp.wait(60)
    return jp, events, texts


j1 = jobs.Job(tool="fakeproc", root=str(library), review=True, config={"stack": {"sigma": 2.5}})
jp, ev, tx = run(j1, fake)
check(j1.status == "paused" and j1.exit_code == 3, f"paused at first review ({j1.status}, {j1.exit_code})")
check((j1.resume_from, j1.resume_review) == ("calibrate", True), f"resume from calibrate with review ({j1.resume_from})")
check(any('config seen: {"stack": {"sigma": 2.5}}' in s for s, e in tx), "config file reached the tool")
check(jp.tracker.stage_state["inventory"] == "done", "inventory marked done")
check(Path(j1.log_path).exists() and "@ {" in Path(j1.log_path).read_text(), "log written with events")
check(j1.sessions.get("Fake 2026-11-01", "").endswith("2026-11-01"), "session folder recorded")

j2 = j1.continuation()
jp, ev, tx = run(j2, fake)
check(j2.status == "paused" and j2.resume_from == "finish", f"second pause after stack ({j2.status}, {j2.resume_from})")
check(jp.tracker.stage_state["inventory"] == "skipped", "earlier stages shown as skipped")
check(j2.warnings == 1, "warning counted")
j3 = j2.continuation()
jp, ev, tx = run(j3, fake)
check(j3.status == "done" and j3.exit_code == 0, f"finished ({j3.status})")
check(any(p.endswith("finish.jpg") for p in j3.images), "finished image collected")

j4 = jobs.Job(tool="fakeproc", root=str(library), options={"--fail": True})
run(j4, fake)
check(j4.status == "failed" and j4.exit_code == 4 and "blew up" in j4.error, f"failure reported ({j4.error})")

j5 = jobs.Job(tool="fakeproc", command="stack", root=str(library))
jp, ev, tx = run(j5, fake)
check(j5.status == "done" and jp.tracker.stage_state["inventory"] == "skipped", "single stage command")

j6 = jobs.Job(tool="fakeproc", command="plan", options={"--designation": "C2099 Z9", "--days": "3"},
              title_of_command="Plan a night")
a6 = jobs.build_args(j6, fake)
check(a6[:1] == ["plan"] and "--designation" in a6 and "--root" not in a6 and a6[-1] == "--json", f"plan args {a6}")
check(j6.describe() == "fakeproc: Plan a night", f"plan described ({j6.describe()})")
jobs.TOOL_TITLES["fakeproc"] = "Fake processing"
j7 = jobs.Job(tool="fakeproc", command="run", root="/lib/Astrophotography", start_stage="stack", review=True)
check(j7.describe() == "Fake processing, from stack · Astrophotography"
      and j7.describe(long=True) == "Fake processing, from stack (fakeproc) pausing at review points in /lib/Astrophotography",
      f"a run is named by the tool's title, its folder last ({j7.describe()!r} / {j7.describe(long=True)!r})")
check(jobs.review_text('check stack, then resume with: fakeproc run --root "X" --from finish --review') == "Check stack."
      and jobs.review_text("look at catalog.csv; then resume with: x") == "Look at catalog.csv."
      and jobs.review_text("All fine") == "All fine.", "a review message loses its command-line instruction")
jobs.TOOL_TITLES.clear()
j6.root = str(library)
jp, ev, tx = run(j6, fake)
check(j6.status == "done" and (library / "_processed" / "_plans" / "C2099 Z9" / "plan.txt").exists(), "plan ran")

# gear: the setup chosen in the Run tab goes to every run; a gear-check pause continues confirmed
check("--gear-setup" not in jobs.build_args(j6, fake), "no --gear-setup for a command without it")
args = jobs.build_args(jobs.Job(tool="fakeproc", root=str(library)), fake)
check(args[args.index("--gear-setup") + 1] == "auto", f"--gear-setup auto by default ({args})")
j7 = jobs.Job(tool="fakeproc", root=str(library), gear_setup="Wrong")
jp, ev, tx = run(j7, fake)
check(j7.status == "paused" and j7.resume_from == "calibrate" and j7.resume_gear_confirmed,
      f"gear check pauses ({j7.status}, {j7.resume_from}, {j7.resume_gear_confirmed})")
j8 = j7.continuation()
check(j8.gear_setup == "Wrong" and j8.gear_confirmed and "--gear-confirmed" in jobs.build_args(j8, fake),
      "continuing keeps the setup and confirms it")
jp, ev, tx = run(j8, fake)
check(j8.status == "done" and any("gear Wrong confirmed=True" in s for s, e in tx), f"confirmed run finished ({j8.status})")

# site: a picked name goes to --site-name; Auto and blank add nothing; it survives a continuation
a_site = jobs.build_args(jobs.Job(tool="fakeproc", root=str(library), site_name="Camp"), fake)
check(a_site[a_site.index("--site-name") + 1] == "Camp", f"--site-name passed ({a_site})")
check("--site-name" not in jobs.build_args(jobs.Job(tool="fakeproc", root=str(library), site_name="auto"), fake)
      and "--site-name" not in jobs.build_args(jobs.Job(tool="fakeproc", root=str(library)), fake), "auto adds no --site-name")
check(jobs.Job(tool="fakeproc", root=str(library), site_name="Camp").continuation().site_name == "Camp", "continuation keeps the site")

# ---------------------------------------------------------------- queue store
qs = state.QueueStore()
qs.save([j1, j2, j3, j4])
back = qs.load()
check([j.id for j in back] == [j1.id, j2.id, j3.id, j4.id] and back[0].resume_from == "calibrate", "queue saved and loaded")

# ---------------------------------------------------------------- profiles
sett = fake.settings
vals = {"stack.sigma": 2.5, "stack.use_flat": True, "finish.looks": ["natural", "hdr"], "gone.key": 1}
cfg = profiles.build_config(vals, sett, {"": {"_comment": "hi"}})
check(cfg == {"_comment": "hi", "stack": {"sigma": 2.5}, "finish": {"looks": ["natural", "hdr"]}},
      f"config keeps only changed, known keys ({cfg})")
check(profiles.parse_value("", "number|null") is None and profiles.parse_value("12", "number|null") == 12, "nullable")
check(profiles.parse_value("3", "float") == 3.0 and profiles.parse_value("4.0", "int") == 4, "numbers")
try:
    profiles.parse_value("[1,", "list")
    check(False, "bad list rejected")
except ValueError:
    check(True, "bad list rejected")

# ---------------------------------------------------------------- the real tools
if real:
    for name in ("deepskyproc", "eclipseproc", "cometproc"):
        t = tools.get(name)
        check(t is not None and t.ok, f"{name} probed ({t.error if t else 'missing'})")
        if t and t.ok:
            o = {x.flag for x in t.options.get("run", [])}
            check({"--review", "--from", "--config", "--json"} <= o, f"{name} run has the shared options")
            print(f"     {name} {t.version}: stages {t.stages}, review {t.review_points}, "
                  f"{len(t.settings)} settings, run options: "
                  f"{[x.flag for x in t.options['run'] if x.flag not in ('--help',)]}")
            a = jobs.build_args(jobs.Job(tool=name, root="E:/Lib", review=True), t)
            print("     " + jobs.quote_cmd(t.argv(a)))
    p = tools.get("planetproc")
    check(p is not None and not p.ok and "info" in (p.error or ""), f"planetproc flagged as needing update: {p.error if p else ''}")
    c = tools.get("cometproc")
    if c and c.ok:
        files = c.settings_files()
        check(any(f.name == "cometproc_settings.json" for f in files), "cometproc_settings.json offered as profile")
        lp = profiles.load_profile(files[0], c.settings)
        check(not lp.unknown, f"cometproc_settings.json keys all known (unknown: {lp.unknown})")
        print("     cometproc_settings.json ->", json.dumps(profiles.build_config(lp.values, c.settings, lp.comments)))
    for name, t in tools.items():
        for cmd, specs in t.options.items():
            for s in specs:
                if s.flag == "--from":
                    check(bool(s.choices), f"{name} {cmd} --from has choices")

# ---------------------------------------------------------------- PySide6 missing (#124)
from astrogui.ui.app import pyside_missing  # noqa: E402

for plat, frozen, want, never in (("win32", False, "setup.bat", "setup.sh"),
                                  ("darwin", False, "setup.command", "setup.bat"),
                                  ("linux", False, "./setup.sh", "setup.bat"),
                                  ("linux", True, "glibc 2.35", "setup"),
                                  ("win32", True, "Download it again", "glibc")):
    m = pyside_missing("No module named 'PySide6'", frozen=frozen, platform=plat)
    check(m.startswith("AstroProc needs PySide6: No module named 'PySide6'") and want in m and never not in m
          and "py -3" not in m and "pip" not in m,
          f"the PySide6 message fits {plat}{' (download)' if frozen else ''}: {want!r}")

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
