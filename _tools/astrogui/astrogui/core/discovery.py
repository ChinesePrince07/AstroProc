"""Find the processing tools in _tools and ask each one what it can do.

A tool is a folder `_tools\\<name>\\` holding a Python package `<name>\\__main__.py`
(runnable as `python -m <name>`), or a frozen `<name>.exe`. It is run from its
own folder with, in order of preference:

  1. a Python set by hand in AstroProc's settings,
  2. the folder's own `.venv` (`.venv\\Scripts\\python.exe`),
  3. the Windows `py` launcher (`py -3.13`, else 3.12, 3.11, 3.10, else `py -3`), or python3 elsewhere,
  4. a frozen `dist\\<name>.exe` (works, but doesn't pick up script changes).

What the tool can do comes from the tool itself, every time AstroProc starts:
`<tool> info` (title, stages, review points, settings) and `<cmd> --help`
(tool-specific options). Results are cached until a .py file in _tools changes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .helpparse import OptionSpec, parse_help, subcommands
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, is_frozen, sub_dir

SKIP_FOLDERS = {"astrogui"}
CACHE_VERSION = 3
INFO_TIMEOUT_S = 120


# --------------------------------------------------------------------------- launchers
@dataclass
class Launcher:
    argv: list[str]          # everything before the tool's own arguments
    kind: str                # custom | venv | py | python | exe
    label: str               # shown in the GUI
    python: list[str] | None = None   # the interpreter alone (for setting up a .venv); None for exe

    def to_dict(self) -> dict:
        return {"argv": self.argv, "kind": self.kind, "label": self.label, "python": self.python}


_py_ok: dict[tuple, bool] = {}


def _runs(argv: list[str]) -> bool:
    key = tuple(argv)
    if key not in _py_ok:
        try:
            r = subprocess.run(argv + ["-c", "import sys; print(sys.version)"], capture_output=True,
                               timeout=30, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
            _py_ok[key] = r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _py_ok[key] = False
    return _py_ok[key]


def split_command(text: str) -> list[str]:
    """Split a command line typed by the user; Windows paths keep their backslashes."""
    parts = shlex.split(text, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def system_python() -> list[str] | None:
    """A Python to create a tool's .venv with."""
    if IS_WINDOWS:
        py = shutil.which("py")
        if py:
            for ver in ("-3.13", "-3.12", "-3.11", "-3.10", "-3"):
                if _runs([py, ver]):
                    return [py, ver]
        for name in ("python", "python3"):
            exe = shutil.which(name)
            if exe and "WindowsApps" not in exe and _runs([exe]):
                return [exe]
        return None
    if not is_frozen():
        return [sys.executable]
    exe = shutil.which("python3") or shutil.which("python")
    return [exe] if exe else None


def required_packages(folder: Path) -> list[str]:
    """The package names in a tool's requirements.txt (empty when it has none)."""
    try:
        lines = (folder / "requirements.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        ln = ln.split("#", 1)[0].strip()
        if ln and not ln.startswith("-"):
            dist = re.split(r"[<>=!~;\[ ]", ln, maxsplit=1)[0].strip()
            if dist:
                out.append(dist)
    return list(dict.fromkeys(out))     # once each: a name repeats with different markers


def missing_packages(python: list[str], folder: Path) -> list[str]:
    """Which of the tool's required packages this Python hasn't installed."""
    dists = required_packages(folder)
    if not dists:
        return []
    code = ("import sys; from importlib.metadata import version, PackageNotFoundError\n"
            "def has(d):\n"
            "    try: version(d); return True\n"
            "    except PackageNotFoundError: return False\n"
            "print(' '.join(d for d in sys.argv[1:] if not has(d)))")
    try:
        r = subprocess.run(python + ["-c", code] + dists, capture_output=True, timeout=60, text=True,
                           stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    return r.stdout.split() if r.returncode == 0 else []


def _setup_file() -> str:
    """The one-click setup file for this system (at the top of the AstroProc folder, above _tools)."""
    if IS_WINDOWS:
        return "setup.bat"
    return "setup.command (or ./setup.sh)" if sys.platform == "darwin" else "./setup.sh"


def venv_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def resolve_launcher(folder: Path, package: str | None, override: str = "") -> Launcher | None:
    if override.strip():
        argv = split_command(override.strip())
        if argv and argv[0].lower().endswith(".exe") and package and Path(argv[0]).stem.lower() == package.lower():
            return Launcher(argv, "custom", f"custom: {override.strip()}")
        return Launcher(argv + (["-m", package] if package else []), "custom",
                        f"custom: {override.strip()}", python=argv)
    if package:
        vp = venv_python(folder)
        if vp.exists():
            return Launcher([str(vp), "-m", package], "venv", ".venv", python=[str(vp)])
        py = system_python()
        if py:
            name = " ".join(Path(py[0]).name if i == 0 else a for i, a in enumerate(py))
            return Launcher(py + ["-m", package], "py" if IS_WINDOWS else "python",
                            f"{name} (no .venv)", python=py)
    for exe in (folder / "dist" / f"{folder.name}.exe", folder / f"{folder.name}.exe"):
        if exe.exists():
            return Launcher([str(exe)], "exe", "frozen exe (script changes need a rebuild)")
    return None


# --------------------------------------------------------------------------- tools
@dataclass
class Tool:
    name: str
    folder: Path
    package: str | None
    launcher: Launcher | None
    info: dict | None = None
    error: str | None = None
    commands: list[str] = field(default_factory=list)
    options: dict[str, list[OptionSpec]] = field(default_factory=dict)   # command -> options
    help_text: dict[str, str] = field(default_factory=dict)

    # -- what the tool says about itself
    @property
    def ok(self) -> bool:
        return self.info is not None and self.launcher is not None

    @property
    def title(self) -> str:
        return (self.info or {}).get("title") or self.name

    @property
    def version(self) -> str:
        return str((self.info or {}).get("version") or "")

    @property
    def category(self) -> str:
        return (self.info or {}).get("category") or ""

    @property
    def description(self) -> str:
        return (self.info or {}).get("description") or ""

    @property
    def stages(self) -> list[str]:
        return list((self.info or {}).get("stages") or [])

    @property
    def review_points(self) -> list[str]:
        rp = (self.info or {}).get("review_points")
        if rp is None:
            # not declared: look for it among the settings (general.review_points)
            for s in self.settings:
                if s.get("key", "").endswith(".review_points") and isinstance(s.get("default"), list):
                    return list(s["default"])
            return []
        return list(rp)

    @property
    def settings(self) -> list[dict]:
        return list((self.info or {}).get("settings") or [])

    @property
    def exit_codes(self) -> dict[str, str]:
        return dict((self.info or {}).get("exit_codes") or {})

    @property
    def stage_commands(self) -> list[str]:
        return [s for s in self.stages if s in self.commands]

    @property
    def extra_commands(self) -> list[dict]:
        """Commands outside the pipeline (e.g. cometproc's "plan"): {"name", "title", "description",
        "root": "required" | "optional" | "none"}. From info["extra_commands"], else every command
        that is neither a stage nor run/info/init-config."""
        declared = (self.info or {}).get("extra_commands")
        if declared:
            return [dict(d) for d in declared if isinstance(d, dict) and d.get("name") in self.commands]
        plain = set(self.stages) | {"run", "info", "init-config", "setup", "help"}
        return [{"name": c, "title": c} for c in self.commands if c not in plain]

    def extra(self, name: str) -> dict | None:
        return next((d for d in self.extra_commands if d["name"] == name), None)

    def root_required(self, command: str) -> bool:
        """Whether a run of this command needs a folder: pipeline commands do; others say so with
        a required --root (or extra_commands' "root")."""
        d = self.extra(command)
        if d is None:
            return True
        if d.get("root") in ("optional", "none"):
            return False
        o = self.option(command, "--root")
        return bool(o and o.required)

    def supports(self, command: str, flag: str) -> bool:
        return any(flag in o.flags for o in self.options.get(command, []))

    def option(self, command: str, flag: str) -> OptionSpec | None:
        return next((o for o in self.options.get(command, []) if flag in o.flags), None)

    def settings_files(self) -> list[Path]:
        """Settings files the tool keeps in its own folder (e.g. cometproc_settings.json)."""
        return sorted(p for p in self.folder.glob(f"{self.name}*settings*.json") if p.is_file())

    def argv(self, args: list[str]) -> list[str]:
        if not self.launcher:
            raise RuntimeError(f"No way to run {self.name} (no Python or exe found)")
        return self.launcher.argv + list(args)

    # -- cache
    def to_cache(self) -> dict:
        return {"name": self.name, "folder": str(self.folder), "package": self.package,
                "launcher": self.launcher.to_dict() if self.launcher else None, "info": self.info,
                "error": self.error, "commands": self.commands, "help_text": self.help_text,
                "options": {c: [o.to_dict() for o in opts] for c, opts in self.options.items()}}

    @classmethod
    def from_cache(cls, d: dict, launcher: Launcher | None) -> "Tool":
        return cls(name=d["name"], folder=Path(d["folder"]), package=d.get("package"), launcher=launcher,
                   info=d.get("info"), error=d.get("error"), commands=list(d.get("commands") or []),
                   help_text=dict(d.get("help_text") or {}),
                   options={c: [OptionSpec.from_dict(o) for o in opts]
                            for c, opts in (d.get("options") or {}).items()})


def _package_of(folder: Path) -> str | None:
    if (folder / folder.name / "__main__.py").exists():
        return folder.name
    for sub in sorted(folder.iterdir()):
        if sub.is_dir() and (sub / "__main__.py").exists() and (sub / "__init__.py").exists() \
                and sub.name not in ("tests", ".venv"):
            return sub.name
    return None


def find_tool_folders(tools_dir: Path) -> list[tuple[str, Path, str | None]]:
    """(name, folder, package) for every tool folder in tools_dir."""
    out = []
    if not tools_dir.is_dir():
        return out
    for folder in sorted(tools_dir.iterdir(), key=lambda p: p.name.lower()):
        if not folder.is_dir() or folder.name.startswith((".", "_")) or folder.name.lower() in SKIP_FOLDERS:
            continue
        try:
            pkg = _package_of(folder)
        except OSError:
            continue
        has_exe = (folder / "dist" / f"{folder.name}.exe").exists() or (folder / f"{folder.name}.exe").exists()
        if pkg or has_exe:
            out.append((folder.name, folder, pkg))
    return out


def library_folders(tools_dir: Path) -> list[Path]:
    """Shared code folders in tools_dir that aren't tools themselves (e.g. astrocore: a package
    without __main__.py); a change there changes what the tools can do."""
    out = []
    if not tools_dir.is_dir():
        return out
    for folder in sorted(tools_dir.iterdir(), key=lambda p: p.name.lower()):
        if folder.is_dir() and not folder.name.startswith((".", "_")) and folder.name.lower() not in SKIP_FOLDERS \
                and (folder / folder.name / "__init__.py").exists() and not (folder / folder.name / "__main__.py").exists():
            out.append(folder / folder.name)
    return out


def fingerprint(tools_dir: Path) -> str:
    """Changes whenever any tool's code or settings file changes, or shared code they use (astrocore)."""
    h = hashlib.sha1()
    for pkg_dir in library_folders(tools_dir):
        for f in sorted(pkg_dir.rglob("*.py")):
            try:
                st = f.stat()
            except OSError:
                continue
            h.update(f"{f}|{st.st_mtime_ns}|{st.st_size}\n".encode())
    for _name, folder, pkg in find_tool_folders(tools_dir):
        files = list(folder.glob("*.json")) + list(folder.glob("dist/*.exe")) + list(folder.glob("*.exe"))
        if pkg:
            files += list((folder / pkg).rglob("*.py"))
        vp = venv_python(folder)
        if vp.exists():
            files.append(vp)
        for f in sorted(files):
            try:
                st = f.stat()
            except OSError:
                continue
            h.update(f"{f}|{st.st_mtime_ns}|{st.st_size}\n".encode())
    return h.hexdigest()


def _child_env() -> dict:
    env = dict(os.environ)
    for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
              "_MEIPASS2", "_PYI_APPLICATION_HOME_DIR", "_PYI_ARCHIVE_FILE", "_PYI_PARENT_PROCESS_LEVEL"):
        env.pop(k, None)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


_GEAR_FILE: str | None = None


def set_gear_file(path) -> None:
    """The shared gear file every tool run is told about (ASTRO_GEAR), so tools read the same file
    AstroProc's Gear tab edits, wherever their astrocore is installed."""
    global _GEAR_FILE
    _GEAR_FILE = str(path) if path else None


_SITE_FILE: str | None = None


def set_site_file(path) -> None:
    """The shared site file every tool run is told about (ASTRO_SITE), as with the gear file."""
    global _SITE_FILE
    _SITE_FILE = str(path) if path else None


def child_env() -> dict:
    env = _child_env()
    if _GEAR_FILE and not os.environ.get("ASTRO_GEAR"):
        env["ASTRO_GEAR"] = _GEAR_FILE
    if _SITE_FILE and not os.environ.get("ASTRO_SITE"):
        env["ASTRO_SITE"] = _SITE_FILE
    return env


def _call(tool: Tool, args: list[str], timeout: float = INFO_TIMEOUT_S) -> subprocess.CompletedProcess:
    env = _child_env()
    env["COLUMNS"] = "200"          # wider argparse help: fewer wrapped lines
    return subprocess.run(tool.argv(args), cwd=str(tool.folder), capture_output=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, env=env, creationflags=CREATE_NO_WINDOW)


def _decode(b: bytes) -> str:
    return b.decode("utf-8", errors="replace")


def _parse_info(text: str) -> dict | None:
    text = text.strip()
    if not text:
        return None
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else None
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
                if isinstance(d, dict) and "tool" in d:
                    return d
            except ValueError:
                continue
    return None


def probe(name: str, folder: Path, package: str | None, launcher: Launcher | None) -> Tool:
    tool = Tool(name=name, folder=folder, package=package, launcher=launcher)
    if launcher is None:
        tool.error = ("No Python found to run it. Create its .venv (Set up environment) or set a "
                      "Python for it in Settings.")
        return tool
    try:
        top = _call(tool, ["--help"])
        tool.help_text[""] = _decode(top.stdout)
        tool.commands = subcommands(tool.help_text[""])
        r = _call(tool, ["info"])
        info = _parse_info(_decode(r.stdout)) if r.returncode == 0 else None
        if info is None:
            err = _decode(r.stderr).strip().splitlines()
            if "info" not in tool.commands and tool.commands:
                tool.error = (f"{name} has no 'info' command yet, so it doesn't follow the shared "
                              f"astro-pipeline interface. Update it (see the AstroProc README).")
            elif any("ModuleNotFoundError" in e or "ImportError" in e for e in err):
                tool.error = (f"{name} can't start: {err[-1] if err else 'import error'}. "
                              f"Its Python is missing packages: use 'Set up environment'.")
            else:
                tool.error = f"'{name} info' failed (exit {r.returncode}): " + (err[-1] if err else "no output")
        else:
            tool.info = info
            if not tool.commands:
                tool.commands = list(info.get("commands") or [])
            # `info` needs no numpy/OpenCV, so a tool on the fallback Python (no .venv) can look fine
            # and then fail at once on its first run: say so now instead.
            if launcher.kind != "venv" and launcher.python:
                gone = missing_packages(launcher.python, folder)
                if gone:
                    tool.error = (f"{name} has no .venv and the Python it would use ({launcher.label}) "
                                  f"is missing {', '.join(gone)}. Use 'Set up environment', or run {_setup_file()} "
                                  f"in the AstroProc folder (the one holding _tools) to set up every tool.")
                    tool.info = None
                    return tool
        live = (tool.info or {}).get("interactive") or {}
        wanted = [c for c in dict.fromkeys(["run"] + tool.stages + [d["name"] for d in tool.extra_commands]
                                           + ([live["command"]] if isinstance(live, dict) and live.get("command") else []))
                  if c in tool.commands]
        with ThreadPoolExecutor(max_workers=max(1, len(wanted))) as ex:
            texts = list(ex.map(lambda c: _decode(_call(tool, [c, "--help"]).stdout), wanted))
        for cmd, text in zip(wanted, texts, strict=True):
            tool.help_text[cmd] = text
            tool.options[cmd] = parse_help(text)
    except subprocess.TimeoutExpired:
        tool.error = f"{name} didn't answer within {INFO_TIMEOUT_S} s."
    except OSError as e:
        tool.error = f"Couldn't start {name}: {e}"
    return tool


# --------------------------------------------------------------------------- discovery with cache
def _cache_file() -> Path:
    return sub_dir("cache") / "tools.json"


def discover(tools_dir: Path, overrides: dict[str, str] | None = None, force: bool = False,
             progress=None) -> list[Tool]:
    """All tools in tools_dir, probed in parallel (or from the cache when nothing changed)."""
    overrides = overrides or {}
    folders = find_tool_folders(tools_dir)
    fp = fingerprint(tools_dir)
    cache: dict = {}
    try:
        cache = json.loads(_cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    usable = (not force and cache.get("version") == CACHE_VERSION and cache.get("fingerprint") == fp
              and cache.get("tools_dir") == str(tools_dir))
    cached = {t["name"]: t for t in cache.get("tools", [])} if usable else {}

    def one(entry):
        name, folder, pkg = entry
        launcher = resolve_launcher(folder, pkg, overrides.get(name, ""))
        c = cached.get(name)
        if c and launcher and c.get("launcher") and c["launcher"].get("argv") == launcher.argv and not c.get("error"):
            return Tool.from_cache(c, launcher)
        if progress:
            progress(f"Asking {name} what it can do ...")
        return probe(name, folder, pkg, launcher)

    with ThreadPoolExecutor(max_workers=max(1, len(folders))) as ex:
        tools = list(ex.map(one, folders))
    try:
        _cache_file().write_text(json.dumps({"version": CACHE_VERSION, "fingerprint": fp,
                                             "tools_dir": str(tools_dir),
                                             "tools": [t.to_cache() for t in tools]}, indent=1),
                                 encoding="utf-8")
    except OSError:
        pass
    return tools
