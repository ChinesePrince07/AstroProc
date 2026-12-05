#!/usr/bin/env python3
"""One-time setup: give every tool its own Python 3.13 environment (.venv) with uv.

Normally you don't run this directly: double-click setup.bat (Windows), setup.command (macOS) or
run ./setup.sh (Linux). They install uv if it's missing, then run this file with a Python 3.13
that uv downloads for you, so nothing needs to be installed beforehand.

    setup_all.py                 set up every tool that has no .venv yet, then start AstroProc
    setup_all.py --only cometproc,astrogui
    setup_all.py --rebuild       delete and recreate the .venv of every tool chosen
    setup_all.py --no-launch     don't start AstroProc at the end
    setup_all.py --no-shortcut   don't make the desktop shortcut / menu entry (see below)
    setup_all.py --rebuild-exe   build the AstroProc program again even if AstroProc hasn't changed
    setup_all.py --no-exe        don't build the program: leave a launcher script instead (see below)
    setup_all.py --keep-exe      keep the program that is already there (a downloaded release's): don't build
                                 it or set up astrogui's .venv; AstroProc's "Set up all tools" runs this
    setup_all.py --python 3.12   use another Python (3.10 - 3.13 work)

This file lives in _tools, inside your AstroProc folder (the clone). When AstroProc's environment is
ready it builds AstroProc itself into a program for this system, with PyInstaller, at the top of that
folder, one level up from here: AstroProc.exe on Windows, AstroProc.app on macOS, AstroProc on Linux
(astrogui/build_exe.py does it). It also makes a shortcut to it: on the Windows desktop, or in the
application menu on Linux. Run setup again after an update (git pull): it builds the program again only
when AstroProc itself changed, and tool updates never need that.

If the build can't be done (no internet for PyInstaller, binutils missing on Linux, ...) setup says why
and leaves a small launcher script instead (AstroProc.bat, AstroProc.command or AstroProc.sh), which
starts AstroProc with the .venv made here, so AstroProc still starts.

Only the standard library is used. Safe to run again: tools that are ready are skipped.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # the tools folder, _tools
ROOT = HERE.parent                              # the AstroProc folder: the launcher goes here
TOOLS_NAME = HERE.name                          # "_tools": the launcher's path to the tools
WINDOWS = os.name == "nt"
# astrocore has no .venv of its own: the tools built on it carry it (run_all_tests.py borrows one)
SKIP = {"astrocore"}
# pytest goes into every tool's .venv except astrogui (the GUI and its exe don't test themselves with it):
# run_all_tests.py skips its pytest steps without it, and some planetproc tests import it
TEST_PACKAGES = ["pytest>=7"]
NO_TEST_PACKAGES = {"astrogui"}
# what building the program needs in astrogui's .venv besides its requirements
BUILD_PACKAGES = ["pyinstaller>=6.6"]


def venv_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def find_uv() -> str | None:
    env = os.environ.get("UV")
    if env and Path(env).exists():
        return env
    found = shutil.which("uv")
    if found:
        return found
    home = Path.home()
    for cand in (home / ".local" / "bin", home / ".cargo" / "bin"):
        exe = cand / ("uv.exe" if WINDOWS else "uv")
        if exe.exists():
            return str(exe)
    return None


def tool_folders() -> list[Path]:
    """Folders next to this file with a requirements.txt, in a steady order (astrogui last)."""
    out = [d for d in sorted(HERE.iterdir())
           if d.is_dir() and d.name not in SKIP and (d / "requirements.txt").is_file()]
    return sorted(out, key=lambda d: d.name == "astrogui")


def run(argv: list[str], cwd: Path) -> int:
    print("  $ " + " ".join(argv), flush=True)
    return subprocess.call(argv, cwd=cwd)


def setup_tool(uv: str, folder: Path, python: str, rebuild: bool, tests: bool = True) -> bool:
    vp = venv_python(folder)
    if rebuild and (folder / ".venv").exists():
        shutil.rmtree(folder / ".venv", ignore_errors=True)
    if not vp.exists():
        if run([uv, "venv", "--seed", "--python", python, ".venv"], folder) != 0:
            return False
    # (--seed puts pip in the .venv: run_all_tests.py --install-pytest and AstroProc use it)
    # reinstalling is cheap when everything is already there, and picks up a changed requirements.txt
    if run([uv, "pip", "install", "--python", str(vp), "-r", "requirements.txt"], folder) != 0:
        return False
    if tests and folder.name not in NO_TEST_PACKAGES:
        return run([uv, "pip", "install", "--python", str(vp), *TEST_PACKAGES], folder) == 0
    return True


# ---- the AstroProc program ------------------------------------------------------------------------

def exe_name(platform: str | None = None) -> str:
    """What the build leaves at the top of the AstroProc folder: AstroProc.exe, AstroProc.app or AstroProc."""
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    return {"nt": "AstroProc.exe", "darwin": "AstroProc.app"}.get(key, "AstroProc")


def exe_program(root: Path = ROOT, platform: str | None = None) -> Path:
    """The file that runs: the program itself, or for a macOS bundle the one inside it."""
    path = root / exe_name(platform)
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    return path / "Contents" / "MacOS" / "AstroProc" if key == "darwin" else path


def build_program(uv: str, gui: Path, force: bool = False, root: Path = ROOT) -> Path | None:
    """Build AstroProc into a program for this system (astrogui/build_exe.py, run with astrogui's .venv).

    Returns the program's path, or None when it couldn't be built (setup then leaves a launcher script)."""
    vp = venv_python(gui)
    script = gui / "build_exe.py"
    if not script.is_file():
        print("  (this copy has no astrogui/build_exe.py; leaving a launcher script)")
        return None
    if run([uv, "pip", "install", "--python", str(vp), *BUILD_PACKAGES], gui) != 0:
        print("  Could not install PyInstaller (internet connection?).")
        return None
    argv = [str(vp), str(script), "--root", str(root)] + (["--force"] if force else [])
    if run(argv, gui) != 0:
        return None
    path = root / exe_name()
    return path if path.exists() else None


# marks the launcher scripts setup writes, so an old one is only removed when setup made it
LAUNCHER_MARKS = ("Starts AstroProc with the .venv that", "Double-click this in Finder to start AstroProc (made by setup)")


def remove_old_launchers(root: Path = ROOT) -> list[Path]:
    """Delete the launcher scripts an earlier setup wrote, now that the program is built. A file with the
    same name that setup didn't write is left alone."""
    gone = []
    for name in LAUNCHER_NAMES.values():
        path = root / name
        try:
            if path.is_file() and any(m in path.read_text(encoding="utf-8", errors="replace")[:400] for m in LAUNCHER_MARKS):
                path.unlink()
                gone.append(path)
        except OSError:
            pass
    return gone


# ---- launcher and shortcut ------------------------------------------------------------------------

LAUNCHER_NAMES = {"nt": "AstroProc.bat", "darwin": "AstroProc.command", "posix": "AstroProc.sh"}


def launcher_name(platform: str | None = None) -> str:
    """The launcher file for a system: "nt" (Windows), "darwin" (macOS) or anything else (Linux)."""
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    return LAUNCHER_NAMES.get(key, LAUNCHER_NAMES["posix"])


def launcher_text(platform: str | None = None, tools: str = TOOLS_NAME) -> str:
    """What the launcher file says. It sits in the AstroProc folder and uses only paths relative to
    itself (tools/astrogui), so moving the whole folder is fine."""
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    if key == "nt":
        return ("@echo off\r\n"
                "rem Starts AstroProc with the .venv that setup.bat made. Safe to copy a shortcut to this file.\r\n"
                "setlocal\r\n"
                f'cd /d "%~dp0{tools}\\astrogui"\r\n'
                'if not exist ".venv\\Scripts\\python.exe" (\r\n'
                "  echo AstroProc is not set up yet. Run setup.bat first.\r\n"
                "  pause\r\n"
                "  exit /b 1\r\n"
                ")\r\n"
                'if exist ".venv\\Scripts\\pythonw.exe" (\r\n'
                '  start "" ".venv\\Scripts\\pythonw.exe" astrogui_main.py\r\n'
                ") else (\r\n"
                '  start "" ".venv\\Scripts\\python.exe" astrogui_main.py\r\n'
                ")\r\n")
    first = "#!/bin/sh\n"
    if key == "darwin":
        first += "# Double-click this in Finder to start AstroProc (made by setup).\n"
    else:
        first += "# Starts AstroProc with the .venv that ./setup.sh made.\n"
    return (first +
            f'cd "$(dirname "$0")/{tools}/astrogui" || exit 2\n'
            'if [ ! -x .venv/bin/python ]; then\n'
            '  echo "AstroProc is not set up yet. Run ./setup.sh first."\n'
            '  [ -t 0 ] && { echo "Press Return to close."; read -r _; }\n'
            '  exit 1\n'
            'fi\n'
            'nohup .venv/bin/python astrogui_main.py >/dev/null 2>&1 &\n')


def write_launcher(root: Path = ROOT, platform: str | None = None) -> Path:
    """Write the launcher into root (replacing an older one) and return its path."""
    path = root / launcher_name(platform)
    # newline="" keeps the \r\n of the .bat as written
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(launcher_text(platform))
    if not (platform == "nt" or (platform is None and WINDOWS)):
        path.chmod(0o755)
    return path


# AstroProc's icon (astrogui/icons/README.md): Linux gets the PNG sizes and the SVG in the user's icon theme
ICON_DIR = HERE / "astrogui" / "icons"
ICON_NAME = "astroproc"


def install_linux_icons(base: Path, icons: Path = ICON_DIR) -> list[Path]:
    """Copy the icon into the user's hicolor theme under `base` (~/.local/share): each PNG size and the SVG,
    as astroproc.png / astroproc.svg, so a menu entry's Icon=astroproc finds it. Returns what was written."""
    made = []
    pairs = [(png, f"{png.stem.rsplit('-', 1)[1]}x{png.stem.rsplit('-', 1)[1]}", ".png")
             for png in sorted((icons / "linux").glob(f"{ICON_NAME}-*.png"))]
    if (icons / "AstroProc.svg").is_file():
        pairs.append((icons / "AstroProc.svg", "scalable", ".svg"))
    for src, size, ext in pairs:
        dest = base / "icons" / "hicolor" / size / "apps" / (ICON_NAME + ext)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            made.append(dest)
        except OSError as exc:
            print(f"  (could not install the icon {dest.name} ({size}): {exc})")
    return made


def desktop_entry_text(root: Path = ROOT, program: Path | None = None) -> str:
    """A freedesktop .desktop file (Linux application menu) that starts AstroProc from root: the built
    program when there is one, otherwise astrogui's .venv running astrogui_main.py."""
    gui = root / TOOLS_NAME / "astrogui"
    if program is not None:
        return ("[Desktop Entry]\nType=Application\nName=AstroProc\n"
                "Comment=Astrophotography processing tools\n"
                f"Icon={ICON_NAME}\nStartupWMClass=AstroProc\n"
                f"Exec={_desktop_quote(str(program))}\n"
                f"Path={root}\nTerminal=false\nCategories=Graphics;Science;\n")
    exe = str(gui / ".venv" / "bin" / "python")

    q = _desktop_quote
    return ("[Desktop Entry]\nType=Application\nName=AstroProc\n"
            "Comment=Astrophotography processing tools\n"
            f"Icon={ICON_NAME}\nStartupWMClass=AstroProc\n"
            f"Exec={q(exe)} {q(str(gui / 'astrogui_main.py'))}\n"
            f"Path={gui}\nTerminal=false\nCategories=Graphics;Science;\n")


def _desktop_quote(text: str) -> str:
    """Exec= quoting: wrap in double quotes, escape the specials."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%") + '"'


def make_linux_menu_entry(root: Path = ROOT, program: Path | None = None) -> Path | None:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    install_linux_icons(base)
    try:
        target = base / "applications" / "astroproc.desktop"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(desktop_entry_text(root, program), encoding="utf-8")
        target.chmod(0o755)
        return target
    except OSError as exc:
        print(f"  (could not add AstroProc to the application menu: {exc})")
        return None


def make_windows_shortcut(root: Path = ROOT, program: Path | None = None) -> bool:
    """A desktop shortcut (AstroProc.lnk) to the program (or, without one, the launcher), with PowerShell's
    WScript.Shell."""
    launcher = program if program is not None else root / launcher_name("nt")
    # the program carries its own icon; a shortcut to the launcher script takes AstroProc's from the icons folder
    icon = "" if program is not None else \
        f"$s.IconLocation='{_ps(str(root / TOOLS_NAME / 'astrogui' / 'icons' / 'AstroProc.ico'))},0';"
    script = (
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'AstroProc.lnk'));"
        f"$s.TargetPath='{_ps(str(launcher))}';"
        f"$s.WorkingDirectory='{_ps(str(root / TOOLS_NAME / 'astrogui'))}';"
        f"$s.WindowStyle={1 if program is not None else 7};$s.Description='AstroProc';"
        f"{icon}$s.Save()")
    try:
        rc = subprocess.call(["powershell", "-NoProfile", "-ExecutionPolicy", "ByPass", "-Command", script])
    except OSError:
        return False
    return rc == 0


def _ps(text: str) -> str:
    """Escape for a single-quoted PowerShell string."""
    return text.replace("'", "''")


def make_launchers(root: Path = ROOT, program: Path | None = None) -> None:
    """Leave a way to start AstroProc: with the built `program`, a desktop/menu shortcut to it (and any old
    launcher script setup wrote is removed); without one, a launcher script in root as before, plus the
    shortcut where the system has a convention. Never fatal."""
    if program is None:
        try:
            path = write_launcher(root)
        except OSError as exc:
            print(f"Could not write the launcher: {exc}")
            return
        print(f"Launcher: {path}")
    else:
        for old in remove_old_launchers(root):
            print(f"Removed the old launcher {old.name} (the program replaces it).")
    if WINDOWS:
        if make_windows_shortcut(root, program):
            print("Desktop shortcut: AstroProc (double-click it to start).")
        else:
            print(f"Could not make a desktop shortcut; double-click {program.name if program else 'AstroProc.bat'} instead.")
    elif sys.platform != "darwin":
        entry = make_linux_menu_entry(root, program)
        if entry:
            print(f"Application menu entry: {entry}")


def launch_astroproc(program: Path | None = None) -> None:
    """Start AstroProc, detached: the built program when there is one, else astrogui_main.py in its .venv."""
    gui = HERE / "astrogui"
    if program is not None and program.exists():
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(program)])
        elif WINDOWS:
            subprocess.Popen([str(program)], cwd=ROOT, creationflags=0x00000008 | 0x00000200)
        else:
            subprocess.Popen([str(program)], cwd=ROOT, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    py = venv_python(gui)
    if not py.exists():
        return
    if WINDOWS:
        pyw = py.with_name("pythonw.exe")
        subprocess.Popen([str(pyw if pyw.exists() else py), "astrogui_main.py"], cwd=gui,
                         creationflags=0x00000008 | 0x00000200)      # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        subprocess.Popen([str(py), "astrogui_main.py"], cwd=gui, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Set up every tool's .venv with uv.")
    ap.add_argument("--only", default="", help="comma-separated tool folders")
    ap.add_argument("--rebuild", action="store_true", help="recreate the chosen tools' .venv from scratch")
    ap.add_argument("--no-launch", action="store_true", help="don't start AstroProc at the end")
    ap.add_argument("--no-shortcut", action="store_true",
                    help="don't make the AstroProc desktop shortcut / menu entry (or the launcher script)")
    ap.add_argument("--no-exe", action="store_true",
                    help="don't build the AstroProc program (exe, app or binary): leave a launcher script instead")
    ap.add_argument("--rebuild-exe", action="store_true",
                    help="build the AstroProc program again even if AstroProc hasn't changed since the last build")
    ap.add_argument("--keep-exe", action="store_true",
                    help="keep the AstroProc program that is already there (a downloaded release's): don't build it, "
                         "and don't set up astrogui's .venv, which only building needs")
    ap.add_argument("--no-tests", action="store_true",
                    help="don't install pytest (what run_all_tests.py needs) into the tools' .venv")
    ap.add_argument("--python", default="3.13", help="Python version uv should use (default 3.13)")
    args = ap.parse_args(argv)

    uv = find_uv()
    if not uv:
        print("uv wasn't found. Run setup.bat (Windows), setup.command (macOS) or ./setup.sh (Linux): "
              "they install it first.")
        return 2
    folders = tool_folders()
    only = {s.strip().lower() for s in args.only.split(",") if s.strip()}
    if only:
        unknown = only - {f.name for f in folders}
        if unknown:
            print(f"unknown tool(s): {', '.join(sorted(unknown))}. Known: {', '.join(f.name for f in folders)}")
            return 2
        folders = [f for f in folders if f.name in only]
    if args.keep_exe:
        # the program carries its own Python: astrogui's .venv is only for building or running from source
        folders = [f for f in folders if f.name != "astrogui"]

    print(f"Setting up {len(folders)} tool(s) with Python {args.python} (uv downloads it if needed).\n")
    failed = []
    for i, folder in enumerate(folders, 1):
        print(f"[{i}/{len(folders)}] {folder.name}", flush=True)
        if setup_tool(uv, folder, args.python, args.rebuild, not args.no_tests):
            print("  ready\n")
        else:
            print("  FAILED\n")
            failed.append(folder.name)
    print("-" * 60)
    if failed:
        print(f"Did not finish: {', '.join(failed)}. Check the messages above (internet connection?), "
              f"then run setup again; finished tools are skipped.")
        return 1
    print("Everything is set up.")
    gui_chosen = (not only or "astrogui" in only) and venv_python(HERE / "astrogui").exists()
    program = None
    if args.keep_exe:
        program = ROOT / exe_name()
        program = program if program.exists() else None
        gui_chosen = program is not None and not only
        if program is None:
            print("No AstroProc program here to keep (--keep-exe); run setup without it to build one.")
    elif gui_chosen and not args.no_exe:
        print("AstroProc program")
        program = build_program(uv, HERE / "astrogui", args.rebuild_exe)
        if program is None:
            print("  AstroProc could not be built into a program; a launcher script starts it instead.\n"
                  "  Fix what the messages above say and run setup again.\n")
    if gui_chosen and not args.no_shortcut:
        make_launchers(ROOT, program)
    if gui_chosen and not args.no_launch:
        print("Starting AstroProc ...")
        launch_astroproc(program)
    return 0


if __name__ == "__main__":
    sys.exit(main())
