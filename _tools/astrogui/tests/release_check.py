#!/usr/bin/env python3
"""A downloaded release: the program with no tool set up, and no Python on the computer.

Checks that AstroProc sets the tools up with the one-click setup beside the tools folder (which installs uv and
lets it download Python) instead of the computer's Python: the "Set up all tools" job and each tool's
Set up environment…, and that setup_all.py --keep-exe keeps the release's program (no build, no astrogui .venv).
Runs the real job runner against a stand-in setup script. Needs no Qt.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
os.environ["ASTROPROC_HOME"] = tempfile.mkdtemp(prefix="astroproc_home_")

from astrogui.core import discovery, jobs, paths, runner  # noqa: E402
import setup_all  # noqa: E402

WINDOWS = os.name == "nt"
fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def layout(tmp: Path, script_exit: int = 0) -> Path:
    """A release-like folder: AstroProc/{setup.bat, setup.sh, _tools/{setup_all.py, aproc, bproc}}. The setup
    scripts are stand-ins that print what they were given and exit with `script_exit`."""
    root = tmp / "Astro Proc"                      # a space, as in "My Pictures"
    tools = root / "_tools"
    for name in ("aproc", "bproc"):
        (tools / name).mkdir(parents=True)
        (tools / name / "requirements.txt").write_text("numpy\n", encoding="utf-8")
    (tools / "setup_all.py").write_text("# stand-in\n", encoding="utf-8")
    (root / "setup.sh").write_text(f'#!/bin/sh\necho "setup got: $*"\necho "in: $(pwd)"\nexit {script_exit}\n',
                                   encoding="utf-8")
    (root / "setup.bat").write_text(f"@echo off\r\necho setup got: %*\r\necho in: %CD%\r\nexit /b {script_exit}\r\n",
                                    encoding="utf-8")
    return tools


def tool(tools: Path, name: str, venv: bool = False) -> discovery.Tool:
    if venv:
        launcher = discovery.Launcher(["python", "-m", name], "venv", ".venv")
    else:
        launcher = discovery.Launcher(["py", "-m", name], "py", "py -3.13 (no .venv)")
    return discovery.Tool(name=name, folder=tools / name, package=name, launcher=launcher, info={"name": name})


with tempfile.TemporaryDirectory() as tmp:
    tools = layout(Path(tmp))
    root = tools.parent

    # ---- finding the one-click setup
    script = jobs.setup_script(tools)
    check(script == root / ("setup.bat" if WINDOWS else "setup.sh"), f"the setup for this system is found ({script})")
    empty = Path(tmp) / "bare" / "_tools"
    empty.mkdir(parents=True)
    check(jobs.setup_script(empty) is None, "no setup beside the tools: none")
    (empty.parent / "setup.sh").write_text("", encoding="utf-8")
    (empty.parent / "setup.bat").write_text("", encoding="utf-8")
    check(jobs.setup_script(empty) is None, "a setup script without setup_all.py beside the tools: none")

    # ---- the command line: relative paths, so cmd.exe never splits a quoted path
    argv = jobs.setup_script_argv(Path(r"C:\My Photos\AstroProc\setup.bat"), Path(r"C:\My Photos\AstroProc\_tools"),
                                  "--keep-exe", windows=True)
    check(argv[:3] == ["cmd", "/d", "/c"] and argv[3].endswith("setup.bat") and argv[4:] == ["--keep-exe"],
          f"Windows runs setup.bat through cmd ({argv})")
    argv = jobs.setup_script_argv(root / "setup.sh", tools, "--keep-exe", windows=False)
    check(argv == ["sh", os.path.join("..", "setup.sh"), "--keep-exe"], f"elsewhere through sh, relative ({argv})")
    check(" " not in jobs.setup_script_argv(script, tools)[-1], "the script's path has no space in it")

    # ---- the steps
    steps = jobs.setup_all_steps(tools, frozen=True)
    check(len(steps) == 1 and steps[0][-2:] == ["--keep-exe", "--no-launch"],
          f"Set up all tools from the program: keep it, don't start another, make the shortcut ({steps})")
    steps = jobs.setup_all_steps(tools, frozen=False)
    check(steps[0][-3:] == ["--keep-exe", "--no-launch", "--no-shortcut"], "from source: no shortcut")
    try:
        jobs.setup_all_steps(empty)
        check(False, "no setup: Set up all tools says why")
    except RuntimeError as e:
        check("Set up environment" in str(e), "no setup: Set up all tools says why")
    a = tool(tools, "aproc")
    steps = jobs.setup_steps(a)
    check(len(steps) == 1 and steps[0][-5:] == ["--only", "aproc", "--keep-exe", "--no-launch", "--no-shortcut"],
          f"Set up environment… for one tool uses the one-click setup, for that tool only ({steps})")
    bare = discovery.Tool(name="cproc", folder=empty / "cproc", package="cproc", launcher=None)
    (empty / "cproc").mkdir()
    try:
        old = jobs.pip_setup_steps(bare)
    except RuntimeError:
        old = "no python"
    try:
        new = jobs.setup_steps(bare)
    except RuntimeError:
        new = "no python"
    check(new == old, "without the one-click setup, Set up environment… works as before (Python and pip)")

    # ---- when the program offers it
    ts = [tool(tools, "aproc"), tool(tools, "bproc", venv=True)]
    check([t.name for t in jobs.offer_setup_all(ts, tools, frozen=True)] == ["aproc"],
          "the program offers to set up the tools that have no .venv")
    check(jobs.offer_setup_all(ts, tools, frozen=False) == [], "running from source: no offer")
    check(jobs.offer_setup_all([tool(tools, "bproc", venv=True)], tools, frozen=True) == [], "all set up: no offer")
    check(jobs.offer_setup_all(ts, empty, frozen=True) == [], "no one-click setup here: no offer")
    custom = tool(tools, "aproc")
    custom.launcher = discovery.Launcher(["C:/Python313/python.exe", "-m", "aproc"], "custom", "custom")
    check(jobs.offer_setup_all([custom], tools, frozen=True) == [], "a Python chosen in AstroProc settings: no offer")

    job = jobs.Job(tool=jobs.SETUP_ALL, command=jobs.SETUP_ALL, root=str(tools))
    check(job.describe() == "Set up all tools", "the job's name")
    check(jobs.Job.from_dict(job.to_dict()).command == jobs.SETUP_ALL, "the job survives the saved queue")

    # ---- the real runner, with the stand-in setup
    def run(job, t):
        lines = []
        jp = runner.JobProcess(job, t, on_text=lambda s, e: lines.append(s))
        jp.start()
        jp.wait(60)
        return lines

    lines = run(job, jobs.setup_all_tool(tools))
    text = "\n".join(lines)
    check(job.status == "done", f"Set up all tools runs the setup ({job.status}, {job.error})")
    check("setup got: --keep-exe --no-launch" in text, "the setup got its options")
    check(f"in: {tools}" in text or f"in: {tools.resolve()}" in text, "it ran in the tools folder")

    job = jobs.Job(tool="aproc", command="setup", root=str(a.folder))
    text = "\n".join(run(job, a))
    check(job.status == "done" and "setup got: --only aproc --keep-exe --no-launch --no-shortcut" in text,
          f"Set up environment… runs the setup for that tool ({job.status})")

with tempfile.TemporaryDirectory() as tmp:
    tools = layout(Path(tmp), script_exit=1)
    job = jobs.Job(tool=jobs.SETUP_ALL, command=jobs.SETUP_ALL, root=str(tools))
    jp = runner.JobProcess(job, jobs.setup_all_tool(tools))
    jp.start()
    jp.wait(60)
    check(job.status == "failed", f"a setup that didn't finish (exit 1) fails, not 'nothing to process' ({job.status})")

check(paths.translocated("/private/var/folders/x/AppTranslocation/1234/d/AstroProc.app/Contents/MacOS/AstroProc"),
      "macOS App Translocation is recognised")
check(not paths.translocated("/Users/me/AstroProc/AstroProc.app/Contents/MacOS/AstroProc"), "a normal path is not")

# ---- setup_all.py --keep-exe: the release's program stays, astrogui gets no .venv
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    gui, comet = t / "astrogui", t / "cometproc"
    gui.mkdir()
    comet.mkdir()
    set_up, calls = [], {"build": [], "make": [], "launch": []}
    saved = {n: getattr(setup_all, n) for n in ("find_uv", "tool_folders", "setup_tool", "build_program",
                                                "make_launchers", "launch_astroproc", "ROOT")}
    setup_all.find_uv = lambda: "uv"
    setup_all.tool_folders = lambda: [comet, gui]
    setup_all.setup_tool = lambda uv, folder, *a, **k: set_up.append(folder.name) or True
    setup_all.build_program = lambda *a, **k: calls["build"].append(1)
    setup_all.make_launchers = lambda root=None, program=None: calls["make"].append(program)
    setup_all.launch_astroproc = lambda program=None: calls["launch"].append(program)
    setup_all.ROOT = t
    try:
        program = t / setup_all.exe_name()
        if program.suffix == ".app":
            (program / "Contents" / "MacOS").mkdir(parents=True)
        else:
            program.write_text("the release's program", encoding="utf-8")
        rc = setup_all.main(["--keep-exe", "--no-launch"])
        check(rc == 0 and set_up == ["cometproc"], f"--keep-exe sets up the tools, not astrogui ({set_up})")
        check(not calls["build"] and calls["make"] == [program] and not calls["launch"],
              "--keep-exe builds nothing; the shortcut goes to the program that is there")
        check(program.exists() and (program.is_dir() or program.read_text(encoding="utf-8") == "the release's program"),
              "the program is left as it was")
        set_up.clear()
        calls["make"].clear()
        setup_all.main(["--keep-exe", "--no-launch", "--only", "cometproc"])
        check(set_up == ["cometproc"] and not calls["make"], "--keep-exe --only one tool: no shortcut")
        if program.is_dir():
            import shutil
            shutil.rmtree(program)
        else:
            program.unlink()
        calls["make"].clear()
        setup_all.main(["--keep-exe", "--no-launch"])
        check(not calls["build"] and not calls["make"], "--keep-exe with no program: no build, no launcher")
    finally:
        for n, f in saved.items():
            setattr(setup_all, n, f)


# ---- the window: the program's first start asks once, and the answer queues the set-up run (real Qt, offscreen)
def window_part() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["ASTROGUI_NO_OPEN"] = "1"
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print("SKIP: PySide6 is not installed (the window part)")
        return
    import json
    import shutil
    import time
    app = QApplication.instance() or QApplication([])
    from astrogui.ui import main_window
    tmp = Path(tempfile.mkdtemp(prefix="releasecheck_"))
    tools = layout(tmp)
    shutil.copytree(HERE / "fake_tools" / "fakeproc", tools / "fakeproc")
    (Path(os.environ["ASTROPROC_HOME"]) / "settings.json").write_text(json.dumps({"tools_dir": str(tools)}))
    asked = []
    QMessageBox.question = staticmethod(lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
    real_frozen = jobs.is_frozen
    jobs.is_frozen = lambda: True
    try:
        w = main_window.MainWindow()
        deadline = time.time() + 60
        while time.time() < deadline:
            app.processEvents()
            done = [j for j in w.queue.jobs if j.command == jobs.SETUP_ALL and j.status in ("done", "failed")]
            if done and not w._loading:
                break
            time.sleep(0.05)
        check(len(asked) == 1 and asked[0].startswith("1 of 1 tools aren't set up yet"),
              "the program's first start offers to set up the tool that has no .venv")
        check(len(done) == 1 and done[0].status == "done", "Yes queues Set up all tools, and it runs")
        w.load_tools(force=True)
        while w._loading and time.time() < deadline:
            app.processEvents()
            time.sleep(0.05)
        check(len(asked) == 1, "asked once per start, not again when the tools are read again")
        w.queue.shutdown()
        w.close()
    finally:
        jobs.is_frozen = real_frozen


window_part()

print()
print("ALL PASSED" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
