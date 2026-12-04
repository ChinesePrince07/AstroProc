#!/usr/bin/env python3
"""Setup builds the AstroProc program (exe, app or binary) and rebuilds it only when AstroProc changed.

Checks, with a fake PyInstaller and scratch folders, build_exe.py (names per system, what counts as a
change, placing the result without losing the old one, the failure paths) and the parts of setup_all.py
that use it (shortcuts to the program, old launcher scripts removed, the launcher script left when the build
fails, --no-exe, --rebuild-exe). Also where a built AstroProc looks for _tools, and, when PySide6 is
installed, `astrogui_main.py --selftest` (the check the build workflow runs on the real program).
Standard library only otherwise.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GUI = Path(__file__).resolve().parents[1]
TOOLS = GUI.parent
sys.path.insert(0, str(GUI))
sys.path.insert(0, str(TOOLS))
import build_exe  # noqa: E402
import setup_all  # noqa: E402
from astrogui.core import paths  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print(("ok   " if ok else "FAIL ") + what)
    fails += 0 if ok else 1


# --- names ---
check([build_exe.output_name(k) for k in ("nt", "darwin", "posix")] == ["AstroProc.exe", "AstroProc.app", "AstroProc"],
      "the program is AstroProc.exe / AstroProc.app / AstroProc")
check([setup_all.exe_name(k) for k in ("nt", "darwin", "posix")] == ["AstroProc.exe", "AstroProc.app", "AstroProc"],
      "setup_all names it the same")
check(build_exe.program_inside(Path("x/AstroProc.app"), "darwin") == Path("x/AstroProc.app/Contents/MacOS/AstroProc")
      and build_exe.program_inside(Path("x/AstroProc"), "posix") == Path("x/AstroProc"),
      "inside a macOS bundle the program is Contents/MacOS/AstroProc")
check(build_exe.ROOT == build_exe.TOOLS.parent and build_exe.TOOLS.name == "_tools",
      "the program goes at the top of the AstroProc folder, one level above _tools")
check(setup_all.exe_program(Path("r"), "darwin") == Path("r/AstroProc.app/Contents/MacOS/AstroProc"),
      "setup finds the program inside a bundle")

# --- the icon ---
ICONS = GUI / "icons"
ico, icns = (ICONS / "AstroProc.ico").read_bytes(), (ICONS / "AstroProc.icns").read_bytes()
check(ico[:4] == b"\0\0\1\0" and int.from_bytes(ico[4:6], "little") >= 9, "AstroProc.ico is an icon file with all its sizes")
check(icns[:4] == b"icns" and int.from_bytes(icns[4:8], "big") == len(icns), "AstroProc.icns is a whole icns file")
spec = (GUI / "astrogui.spec").read_text(encoding="utf-8")
check('"AstroProc.ico"' in spec and '"AstroProc.icns"' in spec and "BUNDLE(coll" in spec,
      "the spec builds the .ico into the exe and the .icns into the bundle")
check({"icons/AstroProc.ico", "icons/AstroProc.icns"} <= set(build_exe.HASHED_FILES)
      and {ICONS / "AstroProc.ico", ICONS / "AstroProc.icns"} <= set(build_exe.source_files(GUI)),
      "a changed icon is a change to AstroProc (setup rebuilds the program)")
check(setup_all.ICON_DIR == GUI / "icons", "setup takes the icons from astrogui/icons")
seen: list[str] = []
_call = setup_all.subprocess.call
setup_all.subprocess.call = lambda argv, *a, **k: seen.append(argv[-1]) or 0
try:
    setup_all.make_windows_shortcut(Path("R"), None)
    setup_all.make_windows_shortcut(Path("R"), Path("R") / "AstroProc.exe")
finally:
    setup_all.subprocess.call = _call
check(f"IconLocation='{Path('R') / '_tools' / 'astrogui' / 'icons' / 'AstroProc.ico'},0'" in seen[0]
      and seen[0].endswith("$s.Save()") and "IconLocation" not in seen[1],
      "a shortcut to the launcher script gets the .ico; one to the program uses the program's own icon")

# --- what counts as a change ---
with tempfile.TemporaryDirectory() as tmp:
    gui = Path(tmp) / "_tools" / "astrogui"
    (gui / "astrogui" / "core").mkdir(parents=True)
    (gui / "astrogui" / "__pycache__").mkdir()
    for name, text in (("astrogui_main.py", "main\n"), ("astrogui.spec", "spec\n"), ("requirements.txt", "PySide6\n"),
                       ("README.md", "guide\n"), ("astrogui/__init__.py", "v=1\n"), ("astrogui/core/a.py", "a\n")):
        (gui / name).write_text(text, encoding="utf-8")
    base = build_exe.source_hash(gui)
    check(len(build_exe.source_hash(gui)) == 64 and base == build_exe.source_hash(gui), "the source hash is steady")
    (gui / "README.md").write_text("a new guide\n", encoding="utf-8")
    (gui / "astrogui" / "__pycache__" / "a.pyc").write_bytes(b"\0\1")
    check(build_exe.source_hash(gui) == base, "a guide or a .pyc changing is not a change (a copy in the tools folder wins)")
    (gui / "astrogui" / "core" / "a.py").write_bytes(b"a\r\n")
    check(build_exe.source_hash(gui) == base, "Windows line ends hash like Linux ones")
    (gui / "astrogui" / "core" / "a.py").write_text("a2\n", encoding="utf-8")
    check(build_exe.source_hash(gui) != base, "a changed .py file is a change")
    (gui / "astrogui" / "core" / "a.py").write_text("a\n", encoding="utf-8")
    (gui / "astrogui" / "core" / "new.py").write_text("n\n", encoding="utf-8")
    check(build_exe.source_hash(gui) != base, "a new .py file is a change")
    (gui / "astrogui" / "core" / "new.py").unlink()
    (gui / "requirements.txt").write_text("PySide6>=6.7\n", encoding="utf-8")
    check(build_exe.source_hash(gui) != base, "a changed requirements.txt is a change")
    (gui / "requirements.txt").write_text("PySide6\n", encoding="utf-8")

    # --- why_build ---
    root = Path(tmp)
    stamp = gui / "build" / "stamp.json"
    state = build_exe.current_state(gui, "posix")
    why = lambda st=state: build_exe.why_build(root, gui, stamp, "posix", st)   # noqa: E731
    check("not been built" in (why() or ""), "nothing built yet: build")
    (root / "AstroProc").write_bytes(b"x")
    check("no record" in (why() or ""), "a program with no record of its sources: build")
    stamp.parent.mkdir(parents=True)
    import json
    stamp.write_text(json.dumps(state), encoding="utf-8")
    check(why() is None, "same sources and tools: up to date")
    check(build_exe.why_build(root, gui, stamp, "posix", {**state, "sources": "other"}) == "AstroProc itself changed",
          "changed sources: build")
    for key in ("python", "pyside6", "pyinstaller", "machine", "system"):
        got = build_exe.why_build(root, gui, stamp, "posix", {**state, key: "other"})
        check(got is not None and key in got, f"a different {key}: build")
    stamp.write_text("{broken", encoding="utf-8")
    check("no record" in (why() or ""), "a damaged record: build")

# --- placing the result ---
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    built = t / "dist" / "AstroProc"
    built.parent.mkdir()
    built.write_bytes(b"new")
    target = t / "root" / "AstroProc"
    target.parent.mkdir()
    target.write_bytes(b"old")
    build_exe._place(built, target, "posix")
    check(target.read_bytes() == b"new" and not (target.parent / "AstroProc.new").exists(), "a file replaces the old one")
    if os.name != "nt":
        check(bool(target.stat().st_mode & 0o100), "and is executable")
    bundle = t / "dist" / "AstroProc.app"
    (bundle / "Contents" / "MacOS").mkdir(parents=True)
    (bundle / "Contents" / "MacOS" / "AstroProc").write_bytes(b"app2")
    if os.name != "nt":
        os.symlink("MacOS", bundle / "Contents" / "link")
    old_app = t / "root" / "AstroProc.app"
    (old_app / "Contents").mkdir(parents=True)
    (old_app / "stale.txt").write_text("old", encoding="utf-8")
    build_exe._place(bundle, old_app, "darwin")
    check((old_app / "Contents" / "MacOS" / "AstroProc").read_bytes() == b"app2" and not (old_app / "stale.txt").exists(),
          "a bundle replaces the old one whole")
    if os.name != "nt":
        check((old_app / "Contents" / "link").is_symlink(), "symlinks inside a bundle stay symlinks")

# --- build() with a fake PyInstaller ---
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    gui = t / "_tools" / "astrogui"
    gui.mkdir(parents=True)
    (gui / "astrogui_main.py").write_text("m\n", encoding="utf-8")
    saved = (build_exe.HERE, build_exe.BUILD_DIR, build_exe.STAMP, build_exe.DIST, build_exe.SPEC, build_exe._run,
             build_exe.system_problem)
    build_exe.BUILD_DIR, build_exe.STAMP, build_exe.DIST = gui / "build", gui / "build" / "s.json", gui / "dist"
    build_exe.SPEC = gui / "astrogui.spec"
    runs: list[list[str]] = []
    outcome = {"rc": 0, "make": True}

    def fake_run(argv, cwd):
        runs.append(argv)
        if outcome["make"]:
            build_exe.DIST.mkdir(exist_ok=True)
            (build_exe.DIST / build_exe.output_name()).write_bytes(b"built%d" % len(runs))
        return outcome["rc"]
    build_exe._run = fake_run
    build_exe.system_problem = lambda platform=None: None
    root = t
    try:
        check(build_exe.build(root, gui=gui) == 0 and len(runs) == 1, "first build runs PyInstaller")
        check("PyInstaller" in runs[0] and "--noconfirm" in runs[0] and str(build_exe.SPEC) in runs[0]
              and str(build_exe.DIST) in runs[0], "with the spec and our own folders")
        out = build_exe.output_path(root)
        check(out.exists() and build_exe.STAMP.is_file(), "the program is placed and the record written")
        check(build_exe.build(root, gui=gui) == 0 and len(runs) == 1, "second time: up to date, PyInstaller not run")
        check(build_exe.build(root, force=True, gui=gui) == 0 and len(runs) == 2, "--force builds again")
        (gui / "astrogui_main.py").write_text("changed\n", encoding="utf-8")
        check(build_exe.build(root, gui=gui) == 0 and len(runs) == 3, "a changed AstroProc builds again")
        before = out.read_bytes()
        (gui / "astrogui_main.py").write_text("changed again\n", encoding="utf-8")
        outcome["rc"] = 1
        check(build_exe.build(root, gui=gui) == 1 and out.read_bytes() == before,
              "a failed build returns 1 and leaves the old program alone")
        outcome.update(rc=0, make=False)
        check(build_exe.build(root, gui=gui) == 1, "PyInstaller 'succeeding' without output is a failure")
        outcome["make"] = True
        build_exe.system_problem = lambda platform=None: "binutils missing"
        n = len(runs)
        check(build_exe.build(root, gui=gui) == 1 and len(runs) == n, "a missing system tool stops before PyInstaller")
    finally:
        (build_exe.HERE, build_exe.BUILD_DIR, build_exe.STAMP, build_exe.DIST, build_exe.SPEC, build_exe._run,
         build_exe.system_problem) = saved

orig_which = shutil.which
shutil.which = lambda name, *a, **k: None
check("binutils" in (build_exe.system_problem("posix") or "") and build_exe.system_problem("nt") is None,
      "Linux without objdump says to install binutils; Windows is not asked")
shutil.which = orig_which

# --- where a built AstroProc looks for _tools ---
# (frozen_tool_dirs resolves its argument, which on Windows puts a drive letter on a bare "/x/..." path, so the
# expected paths are resolved the same way)
X = Path("/x/AstroProc").resolve()
c = paths.frozen_tool_dirs(X / "AstroProc")
check(c[0] == X / "_tools", "a program at the top of the AstroProc folder looks in _tools beside it")
check(X / "_tools" / "astrogui" in c or X / "_tools" in c, "(the old places are still searched)")
c = paths.frozen_tool_dirs(X / "AstroProc.app" / "Contents" / "MacOS" / "AstroProc")
check(c[0] == X / "_tools", "a program inside AstroProc.app looks in _tools beside the .app")
c = paths.frozen_tool_dirs(X / "_tools" / "AstroProc.exe")
check(X / "_tools" in c, "an AstroProc.exe made by hand in _tools is still found")

# --- setup: old launcher scripts, shortcuts, the flow ---
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for key in ("nt", "darwin", "posix"):
        setup_all.write_launcher(root, key)
    mine = root / "AstroProc.sh"
    (root / "AstroProc.bat").write_text("@echo off\r\nmy own\r\n", encoding="utf-8")
    gone = {p.name for p in setup_all.remove_old_launchers(root)}
    check(gone == {"AstroProc.command", "AstroProc.sh"} and (root / "AstroProc.bat").exists() and not mine.exists(),
          "the launcher scripts setup wrote are removed, a file of the same name that it didn't write is not")
    check(setup_all.remove_old_launchers(root) == [], "nothing left to remove the second time")
    entry = setup_all.desktop_entry_text(root, root / "AstroProc")
    # Exec= is Linux's: its quoting doubles a Windows path's backslashes, so expect what the quoting gives
    check("Exec=" + setup_all._desktop_quote(str(root / "AstroProc")) + "\n" in entry and "python" not in entry and "Terminal=false" in entry,
          "the menu entry starts the program itself")
    os.environ["XDG_DATA_HOME"] = str(root / "share")
    made = setup_all.make_linux_menu_entry(root, root / "AstroProc")
    check(made is not None and 'Exec="' in made.read_text(encoding="utf-8"), "the menu entry is written")

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    gui = t / "astrogui"
    (gui / ".venv").mkdir(parents=True)
    py = gui / ".venv" / "python"
    py.write_text("", encoding="utf-8")
    calls = {"build": [], "make": [], "launch": []}
    saved = {n: getattr(setup_all, n) for n in ("find_uv", "tool_folders", "setup_tool", "venv_python", "build_program",
                                                "make_launchers", "launch_astroproc")}
    setup_all.find_uv = lambda: "uv"
    setup_all.tool_folders = lambda: [gui]
    setup_all.setup_tool = lambda *a, **k: True
    setup_all.venv_python = lambda folder: py
    result = {"program": t / "AstroProc"}
    setup_all.build_program = lambda uv, g, force=False, root=setup_all.ROOT: calls["build"].append(force) or result["program"]
    setup_all.make_launchers = lambda root=setup_all.ROOT, program=None: calls["make"].append(program)
    setup_all.launch_astroproc = lambda program=None: calls["launch"].append(program)

    def go(*args):
        for v in calls.values():
            v.clear()
        return setup_all.main(list(args))
    try:
        go()
        check(calls["build"] == [False] and calls["make"] == [result["program"]] and calls["launch"] == [result["program"]],
              "setup builds the program, makes the shortcut to it and starts it")
        go("--rebuild-exe", "--no-launch")
        check(calls["build"] == [True] and not calls["launch"], "--rebuild-exe forces the build; --no-launch starts nothing")
        go("--no-exe", "--no-launch")
        check(not calls["build"] and calls["make"] == [None], "--no-exe builds nothing and leaves a launcher script")
        result["program"] = None
        go("--no-launch")
        check(calls["build"] == [False] and calls["make"] == [None], "a failed build falls back to the launcher script")
        result["program"] = t / "AstroProc"
        go("--no-launch", "--no-shortcut")
        check(len(calls["build"]) == 1 and not calls["make"], "--no-shortcut still builds, makes no shortcut")
        setup_all.tool_folders = lambda: [gui, t / "cometproc"]
        (t / "cometproc").mkdir()
        go("--no-launch", "--only", "cometproc")
        check(not calls["build"] and not calls["make"], "--only cometproc doesn't touch the program")
    finally:
        for n, f in saved.items():
            setattr(setup_all, n, f)

# --- build_program with a fake interpreter and uv ---
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    gui = t / "astrogui"
    gui.mkdir()
    orig = (setup_all.run, setup_all.venv_python)
    setup_all.venv_python = lambda folder: gui / "py"
    ran: list[list[str]] = []
    rcs = {"pip": 0, "build": 0}

    def fake(argv, cwd):
        ran.append(argv)
        if argv[1] == "pip":
            return rcs["pip"]
        (t / setup_all.exe_name()).write_bytes(b"x") if rcs["build"] == 0 else None
        return rcs["build"]
    setup_all.run = fake
    try:
        check(setup_all.build_program("uv", gui, root=t) is None and not ran, "no build_exe.py in the folder: no program, nothing run")
        (gui / "build_exe.py").write_text("", encoding="utf-8")
        got = setup_all.build_program("uv", gui, root=t)
        check(got == t / setup_all.exe_name() and any("pyinstaller" in a for a in ran[0]) and ran[1][1] == str(gui / "build_exe.py"),
              "PyInstaller is installed into astrogui's .venv, then build_exe.py runs with it")
        check(["--root", str(t)] == ran[1][2:4] and "--force" not in ran[1], "with the AstroProc folder, and no --force")
        ran.clear()
        setup_all.build_program("uv", gui, force=True, root=t)
        check("--force" in ran[1], "--rebuild-exe passes --force")
        rcs["pip"] = 1
        ran.clear()
        check(setup_all.build_program("uv", gui, root=t) is None and len(ran) == 1, "PyInstaller not installable: no program")
        rcs.update(pip=0, build=1)
        check(setup_all.build_program("uv", gui, root=t) is None, "build failed: no program")
    finally:
        setup_all.run, setup_all.venv_python = orig

# --- the program's own check (needs PySide6) ---
try:
    import PySide6  # noqa: F401
    have_qt = True
except ImportError:
    have_qt = False
if have_qt:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.txt"
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        p = subprocess.run([sys.executable, str(GUI / "astrogui_main.py"), "--selftest", str(report)], cwd=tmp,
                           env=env, capture_output=True, text=True, timeout=180)
        text = report.read_text(encoding="utf-8") if report.exists() else p.stdout + p.stderr
        check(p.returncode == 0 and "selftest ok" in text and "window: opened and closed" in text,
              "astrogui_main.py --selftest opens and closes the window")
        if p.returncode != 0:
            print(text)
else:
    print("SKIP: --selftest (PySide6 is not installed)")

print("\nall OK" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
