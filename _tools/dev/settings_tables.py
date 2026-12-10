#!/usr/bin/env python3
"""Each tool README's settings and options tables, written from the code, so the guides can't drift from it.

    python dev/settings_tables.py            # rewrite the tables in every README that has the markers
    python dev/settings_tables.py --check    # exit 1 when a table is out of date (CI runs this)
    python dev/settings_tables.py --only planetproc

A README holds a table between two markers, and only what is between them is rewritten:

    <!-- settings: start -->            every setting, from `python -m <tool> info`, by section
    <!-- settings: end -->
    <!-- options run: start -->         the options of one command (here `run`), from `<command> --help`
    <!-- options run: end -->

Each tool runs from its own .venv when setup has built it, else from this Python (as `dev/docs_audit.py`).
Standard library only, apart from the window's Qt-free help parser (`astrogui/core/helpparse.py`).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import docs_audit as A  # noqa: E402

TOOLS_DIR = A.TOOLS_DIR
SETTINGS = re.compile(r"(<!-- settings: start -->\n)(.*?)(<!-- settings: end -->)", re.S)
OPTIONS = re.compile(r"(<!-- options ([\w-]+): start -->\n)(.*?)(<!-- options \2: end -->)", re.S)
MANAGED_ALWAYS = {"-h", "--help"}


def cell(text: object) -> str:
    """Text for a Markdown table cell: one line, pipes escaped."""
    return " ".join(str(text).split()).replace("|", "\\|")


def value(v: object) -> str:
    """A default or a choice as the reader would type it: JSON, in a code span."""
    s = json.dumps(v, ensure_ascii=False)
    return "`" + s.replace("`", "'") + "`" if s != '""' else "`\"\"`"


def help_sentence(text: str) -> str:
    t = cell(text)
    return (t[:1].upper() + t[1:]) if t else "*(no help text)*"


def settings_table(info: dict) -> str:
    """Every setting from `info`, a table per section, in the order `info` gives them."""
    out: list[str] = []
    section = None
    for s in info.get("settings", []):
        if not isinstance(s, dict) or "key" not in s:
            continue
        sec, _, name = s["key"].partition(".")
        if sec != section:
            section = sec
            out += ["" if out else "", f"**`{sec}`**", "", "| Setting | Default | What it does |", "|---|---|---|"]
        what = help_sentence(s.get("help", ""))
        if s.get("choices"):
            what = what.rstrip(".") + ". Choices: " + ", ".join(value(c) for c in s["choices"]) + "."
        out.append(f"| `{cell(s['key'])}` | {cell(value(s.get('default')))} | {what} |")
    return "\n".join(out).lstrip("\n") + "\n"


def tool_help(tool: str, command: str, tools_dir: Path = TOOLS_DIR) -> str:
    env = dict(os.environ, COLUMNS="200",
               PYTHONPATH=os.pathsep.join([str(tools_dir / tool), str(tools_dir / "astrocore")]))
    r = subprocess.run([A.tool_python(tool, tools_dir), "-m", tool, command, "--help"], cwd=tools_dir / tool,
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"{tool} {command} --help failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def positionals(help_text: str) -> list[tuple[str, str]]:
    """(name, help) of the positional arguments, such as the `file` command's FILE."""
    out: list[tuple[str, str]] = []
    section = False
    for line in help_text.splitlines():
        if re.match(r"^\S.*:$", line):
            section = line.lower().startswith("positional arguments")
            continue
        if not section or not line.strip():
            continue
        m = re.match(r"^  (\S+)(?:\s{2,}(.*))?$", line)
        if m:
            out.append((m.group(1), m.group(2) or ""))
        elif out and line.startswith("    "):
            out[-1] = (out[-1][0], (out[-1][1] + " " + line.strip()).strip())
    return out


def options_table(help_text: str) -> str:
    """The arguments and options of one command, from its argparse help (the window reads it the same way)."""
    sys.path.insert(0, str(TOOLS_DIR / "astrogui"))
    from astrogui.core.helpparse import parse_help
    rows = ["| Option | What it does |", "|---|---|"]
    for name, text in positionals(help_text):
        rows.append(f"| `{cell(name)}` | {help_sentence(text)} |")
    for spec in parse_help(help_text):
        if spec.flag in MANAGED_ALWAYS:
            continue
        flag = spec.flag + (f" {spec.metavar}" if spec.metavar else "")
        what = help_sentence(spec.help)
        if spec.choices and not (spec.metavar or "").startswith("{"):
            what = what.rstrip(".") + ". Choices: " + ", ".join(f"`{c}`" for c in spec.choices) + "."
        rows.append(f"| `{cell(flag)}` | {what} |")
    return "\n".join(rows) + "\n"


def update(text: str, tool: str, tools_dir: Path = TOOLS_DIR, info: dict | None = None) -> str:
    """The README's text with its marked tables written from the tool."""
    if SETTINGS.search(text):
        info = info if info is not None else A.tool_info(tool, tools_dir)
        if not info:
            raise RuntimeError(f"`python -m {tool} info` didn't run")
        table = settings_table(info)
        text = SETTINGS.sub(lambda m: m.group(1) + table + m.group(3), text)
    for command in dict.fromkeys(m.group(2) for m in OPTIONS.finditer(text)):
        table = options_table(tool_help(tool, command, tools_dir))
        pattern = re.compile(rf"(<!-- options {re.escape(command)}: start -->\n)(.*?)(<!-- options "
                             rf"{re.escape(command)}: end -->)", re.S)
        text = pattern.sub(lambda m, t=table: m.group(1) + t + m.group(3), text)
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write each tool README's settings and options tables from the code.")
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 when a table is out of date")
    ap.add_argument("--only", default="", help="comma-separated tools")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    only = {t.strip() for t in a.only.split(",") if t.strip()}
    stale, failed = [], []
    for tool in A.tools(TOOLS_DIR):
        readme = TOOLS_DIR / tool / "README.md"
        if (only and tool not in only) or not readme.is_file():
            continue
        text = readme.read_text(encoding="utf-8")
        if not (SETTINGS.search(text) or OPTIONS.search(text)):
            continue
        try:
            new = update(text, tool)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            failed.append(f"{tool}: {e}")
            continue
        if new != text:
            stale.append(tool)
            if not a.check:
                readme.write_text(new, encoding="utf-8", newline="\n")
    for f in failed:
        print("ERROR:", f)
    if a.check:
        for t in stale:
            print(f"OUT OF DATE: _tools/{t}/README.md: run python _tools/dev/settings_tables.py --only {t}")
        print("settings tables: " + ("ok" if not (stale or failed) else f"{len(stale) + len(failed)} problem(s)"))
        return 1 if stale or failed else 0
    print("rewrote: " + (", ".join(stale) if stale else "nothing (all current)"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
