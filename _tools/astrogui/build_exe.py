#!/usr/bin/env python3
"""Builds AstroProc itself (the window, not the processing tools) into one program for this system.

Setup (`setup.bat`, `setup.command`, `setup.sh`, i.e. `_tools/setup_all.py`) runs this with astrogui's
own .venv, so normally you never start it yourself. It does what PyInstaller can do on the system it
runs on (PyInstaller cannot build for another system):

    Windows   AstroProc.exe     one file
    macOS     AstroProc.app     an application bundle (double-click it in Finder)
    Linux     AstroProc         one executable file

and puts the result at the top of the AstroProc folder, beside `_tools`. The processing tools are not
inside it: it runs them from their own folders, so updating a tool never needs a rebuild.

    build_exe.py               build if AstroProc changed since the last build (or nothing was built)
    build_exe.py --force       build anyway
    build_exe.py --check       say whether a build is needed (exit 0: up to date, 10: needs a build)
    build_exe.py --root DIR    the AstroProc folder to put the result in (default: the one this is in)

Exit codes: 0 built or already up to date, 1 the build failed, 10 (--check) a build is needed.
Only the standard library is imported here (PyInstaller runs as a subprocess), so the staleness check
works with any Python.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform as _platform
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent             # _tools/astrogui
TOOLS = HERE.parent                                # _tools
ROOT = TOOLS.parent                                # the AstroProc folder
SPEC = HERE / "astrogui.spec"
BUILD_DIR = HERE / "build"
STAMP = BUILD_DIR / "astroproc-build.json"         # what the last build was made from
DIST = HERE / "dist"
NAME = "AstroProc"
# PyInstaller 6.6 made the Windows/macOS/Linux one-file and .app builds the way the spec asks for
BUILD_PACKAGES = ["pyinstaller>=6.6"]
# what goes into the build: AstroProc's own code and how it is built. The guides bundled for the Help tab
# are left out on purpose: a copy in the tools folder wins over the bundled one, so a guide change needs no rebuild.
HASHED_FILES = ["astrogui_main.py", "astrogui.spec", "requirements.txt", "build_exe.py",
                "icons/AstroProc.ico", "icons/AstroProc.icns"]      # the icons built into the program
HASHED_TREE = "astrogui"
NEEDS_BUILD = 10


def system_key(platform: str | None = None) -> str:
    """"nt" (Windows), "darwin" (macOS) or "posix" (Linux and the rest)."""
    if platform:
        return platform
    return "nt" if os.name == "nt" else "darwin" if sys.platform == "darwin" else "posix"


def output_name(platform: str | None = None) -> str:
    return {"nt": NAME + ".exe", "darwin": NAME + ".app"}.get(system_key(platform), NAME)


def output_path(root: Path = ROOT, platform: str | None = None) -> Path:
    """Where the finished program goes: the top of the AstroProc folder, beside _tools."""
    return root / output_name(platform)


def program_inside(path: Path, platform: str | None = None) -> Path:
    """The file that actually runs: for a macOS bundle the one inside it, otherwise the path itself."""
    if system_key(platform) == "darwin":
        return path / "Contents" / "MacOS" / NAME
    return path


def _package_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "none"


def source_files(gui: Path = HERE) -> list[Path]:
    out = [gui / f for f in HASHED_FILES if (gui / f).is_file()]
    tree = gui / HASHED_TREE
    if tree.is_dir():
        out += sorted(p for p in tree.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                      and p.suffix not in (".pyc", ".pyo"))
    return out


def environment(platform: str | None = None) -> dict:
    """What besides the sources decides the result: the Python, PySide6 and PyInstaller that build it."""
    return {"system": system_key(platform), "machine": _platform.machine(),
            "python": "%d.%d" % sys.version_info[:2], "pyside6": _package_version("PySide6-Essentials"),
            "pyinstaller": _package_version("pyinstaller")}


def source_hash(gui: Path = HERE) -> str:
    """One hash of AstroProc's sources (names and contents, line ends ignored so a Windows checkout and a
    Linux one agree)."""
    h = hashlib.sha256()
    for p in source_files(gui):
        h.update(p.relative_to(gui).as_posix().encode("utf-8") + b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def current_state(gui: Path = HERE, platform: str | None = None) -> dict:
    return {"sources": source_hash(gui), **environment(platform)}


def read_stamp(stamp: Path = STAMP) -> dict | None:
    try:
        data = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def why_build(root: Path = ROOT, gui: Path = HERE, stamp: Path = STAMP, platform: str | None = None,
              state: dict | None = None) -> str | None:
    """Why a build is needed, or None when the program in `root` is up to date."""
    target = output_path(root, platform)
    if not target.exists():
        return f"{target.name} has not been built yet"
    old = read_stamp(stamp)
    if old is None:
        return f"no record of what {target.name} was built from"
    now = state if state is not None else current_state(gui, platform)
    if old.get("sources") != now["sources"]:
        return "AstroProc itself changed"
    for key in ("system", "machine", "python", "pyside6", "pyinstaller"):
        if old.get(key) != now.get(key):
            return f"the {key} changed ({old.get(key)} -> {now.get(key)})"
    return None


def system_problem(platform: str | None = None) -> str | None:
    """Something this system lacks that PyInstaller needs, as a sentence, or None."""
    if system_key(platform) == "posix" and shutil.which("objdump") is None:
        return ("PyInstaller needs 'objdump' (the binutils package) to build on Linux: "
                "on Debian/Ubuntu run  sudo apt install binutils  and run setup again")
    return None


def _run(argv: list[str], cwd: Path) -> int:
    print("  $ " + " ".join(argv), flush=True)
    return subprocess.call(argv, cwd=cwd)


def _place(built: Path, target: Path, platform: str | None = None) -> None:
    """Move the built program to `target` without ever leaving a half-written one in its place."""
    tmp = target.with_name(target.name + ".new")
    if tmp.is_dir():
        shutil.rmtree(tmp)
    elif tmp.exists():
        tmp.unlink()
    if built.is_dir():                          # the macOS bundle (symlinks inside it stay symlinks)
        shutil.copytree(built, tmp, symlinks=True)
        if target.exists():
            shutil.rmtree(target)
        os.replace(tmp, target)
    else:
        shutil.copy2(built, tmp)
        if system_key(platform) != "nt":
            tmp.chmod(0o755)
        os.replace(tmp, target)                 # on Windows this fails while the old one is running


def build(root: Path = ROOT, force: bool = False, python: str | None = None, gui: Path = HERE) -> int:
    """Build if needed and put the result in `root`. Returns 0 (built or up to date) or 1 (failed)."""
    reason = "rebuild requested" if force else why_build(root, gui, STAMP)
    target = output_path(root)
    if reason is None:
        print(f"{target.name} is up to date.")
        return 0
    problem = system_problem()
    if problem:
        print(problem)
        return 1
    print(f"Building {target.name}: {reason}. This takes a few minutes.", flush=True)
    work = BUILD_DIR / "pyinstaller"
    old_output = DIST / output_name()          # never mistake an earlier build for this one's
    if old_output.is_dir():
        shutil.rmtree(old_output, ignore_errors=True)
    elif old_output.exists():
        old_output.unlink()
    if _run([python or sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
             "--distpath", str(DIST), "--workpath", str(work), str(SPEC)], gui) != 0:
        print("The build failed - see the messages above.")
        return 1
    built = DIST / output_name()
    if not built.exists():
        print(f"PyInstaller finished but {built} is not there.")
        return 1
    try:
        _place(built, target)
    except OSError as exc:
        print(f"Could not put {target.name} in {root}: {exc}\n"
              f"(If AstroProc is running, close it and run setup again.)")
        return 1
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    STAMP.write_text(json.dumps(current_state(gui), indent=1) + "\n", encoding="utf-8")
    print(f"Built: {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build AstroProc for this system with PyInstaller.")
    ap.add_argument("--root", default=str(ROOT), help="the AstroProc folder to put the program in")
    ap.add_argument("--force", action="store_true", help="build even if nothing changed")
    ap.add_argument("--check", action="store_true", help="only say whether a build is needed")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if args.check:
        reason = why_build(root)
        print("up to date" if reason is None else reason)
        return 0 if reason is None else NEEDS_BUILD
    return build(root, args.force)


if __name__ == "__main__":
    sys.exit(main())
