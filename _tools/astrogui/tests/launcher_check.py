#!/usr/bin/env python3
"""The launcher script that setup_all.py leaves behind when it can't build the AstroProc program (item 1
of the pre-release list; the program itself is checked in exe_check.py).

Checks, in a scratch copy of the folder layout, that the launcher for each system is written, points at
astrogui's own .venv with paths relative to itself, and that on Linux/macOS it really starts the GUI
entry point (a fake interpreter stands in for Python). Needs only the standard library.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import setup_all  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print(("ok   " if ok else "FAIL ") + what)
    fails += 0 if ok else 1


# --- text of each launcher ---
nt = setup_all.launcher_text("nt")
check("\r\n" in nt and "\n" not in nt.replace("\r\n", ""), "Windows launcher uses CRLF line ends")
check('cd /d "%~dp0_tools\\astrogui"' in nt and r".venv\Scripts\pythonw.exe" in nt and "astrogui_main.py" in nt,
      "Windows launcher starts astrogui_main.py with the .venv's pythonw from _tools next to itself")
check("setup.bat" in nt, "Windows launcher tells an unset-up user to run setup.bat")
for key in ("darwin", "posix"):
    t = setup_all.launcher_text(key)
    check(t.startswith("#!/bin/sh\n") and '"$(dirname "$0")/_tools/astrogui"' in t and ".venv/bin/python astrogui_main.py" in t,
          f"{key} launcher is a relative sh script for astrogui's .venv")
check(setup_all.ROOT == setup_all.HERE.parent and setup_all.TOOLS_NAME == "_tools",
      "the launcher goes in the AstroProc folder, one level above _tools (where setup_all.py is)")
check(setup_all.launcher_name("nt") == "AstroProc.bat" and setup_all.launcher_name("darwin") == "AstroProc.command"
      and setup_all.launcher_name("posix") == "AstroProc.sh", "launcher file names")

# --- writing, replacing, permissions ---
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "My AstroProc (x)"      # the clone; spaces and brackets on purpose
    gui = root / "_tools" / "astrogui"
    (gui / ".venv" / "bin").mkdir(parents=True)
    path = setup_all.write_launcher(root, "posix")
    check(path == root / "AstroProc.sh" and path.is_file(), "write_launcher writes AstroProc.sh")
    if os.name != "nt":     # NTFS has no executable bit
        check(bool(path.stat().st_mode & stat.S_IXUSR), "the Linux/macOS launcher is executable")
    path.write_text("old", encoding="utf-8")
    setup_all.write_launcher(root, "posix")
    check(path.read_text(encoding="utf-8").startswith("#!/bin/sh"), "running setup again replaces an old launcher")
    bat = setup_all.write_launcher(root, "nt")
    check(b"\r\n" in bat.read_bytes() and b"\r\r" not in bat.read_bytes(), "the .bat is written with single CRLFs")

    # --- really run the posix launcher with a fake interpreter ---
    if os.name != "nt":
        marker = root / "started.txt"
        fake = gui / ".venv" / "bin" / "python"
        fake.write_text(f'#!/bin/sh\necho "$PWD $1" > "{marker}"\n', encoding="utf-8")
        fake.chmod(0o755)
        (gui / "astrogui_main.py").write_text("", encoding="utf-8")
        rc = subprocess.call([str(path)], stdin=subprocess.DEVNULL)
        for _ in range(50):
            if marker.exists() and marker.read_text().strip():
                break
            time.sleep(0.1)
        got = marker.read_text().strip() if marker.exists() else ""
        check(rc == 0 and got == f"{gui.resolve()} astrogui_main.py",
              "the launcher starts astrogui_main.py from _tools/astrogui (path with spaces)")
        fake.unlink()
        rc = subprocess.call([str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        check(rc == 1, "without a .venv the launcher says so and exits 1")

    # --- Linux menu entry ---
    entry = setup_all.desktop_entry_text(root)
    check("[Desktop Entry]" in entry and "Terminal=false" in entry and "Type=Application" in entry,
          ".desktop entry has the required keys")
    exec_line = [ln for ln in entry.splitlines() if ln.startswith("Exec=")][0]
    if os.name != "nt":     # a Linux-only file; Windows paths are backslash-escaped in Exec=
        check(f'"{gui / ".venv" / "bin" / "python"}"' in exec_line and "astrogui_main.py" in exec_line,
              ".desktop Exec quotes the interpreter and script paths")
    os.environ["XDG_DATA_HOME"] = str(Path(tmp) / "share")
    made = setup_all.make_linux_menu_entry(root)
    check(made is not None and made.read_text(encoding="utf-8") == entry
          and made == Path(tmp) / "share" / "applications" / "astroproc.desktop", "menu entry written under XDG_DATA_HOME")
    check("Icon=astroproc\n" in entry, ".desktop entry names AstroProc's icon")
    hicolor = Path(tmp) / "share" / "icons" / "hicolor"
    check(all((hicolor / d / "apps" / f).is_file() for d, f in
              (("16x16", "astroproc.png"), ("48x48", "astroproc.png"), ("256x256", "astroproc.png"),
               ("scalable", "astroproc.svg"))),
          "the menu entry's icon is installed in the user's hicolor theme (PNG sizes and the SVG)")
    check((hicolor / "48x48" / "apps" / "astroproc.png").read_bytes()
          == (setup_all.ICON_DIR / "linux" / "astroproc-48.png").read_bytes(), "each size is copied as it is")

# --- --no-shortcut and the setup flow leave nothing behind when asked ---
with tempfile.TemporaryDirectory() as tmp:
    calls: list[Path] = []
    orig_make, orig_find = setup_all.make_launchers, setup_all.find_uv
    orig_build = setup_all.build_program
    setup_all.build_program = lambda *a, **k: None          # as if the build had failed: a launcher script is left
    setup_all.make_launchers = lambda root=setup_all.ROOT, program=None: calls.append(root)
    setup_all.find_uv = lambda: "uv"
    orig_tools, orig_setup, orig_venv = setup_all.tool_folders, setup_all.setup_tool, setup_all.venv_python
    gui = Path(tmp) / "astrogui"
    (gui / ".venv").mkdir(parents=True)
    exe = gui / ".venv" / "python"
    exe.write_text("", encoding="utf-8")
    setup_all.tool_folders = lambda: [gui]
    setup_all.setup_tool = lambda *a, **k: True
    setup_all.venv_python = lambda folder: exe
    try:
        setup_all.main(["--no-launch"])
        check(len(calls) == 1, "setup makes the launcher when astrogui is ready")
        calls.clear()
        setup_all.main(["--no-launch", "--no-shortcut"])
        check(not calls, "--no-shortcut skips it")
        calls.clear()
        # (--only needs a folder named like a tool: astrogui here)
        setup_all.main(["--no-launch", "--only", "astrogui"])
        check(len(calls) == 1, "--only astrogui still makes it")
    finally:
        setup_all.make_launchers, setup_all.find_uv = orig_make, orig_find
        setup_all.build_program = orig_build
        setup_all.tool_folders, setup_all.setup_tool, setup_all.venv_python = orig_tools, orig_setup, orig_venv

print("\nall OK" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
