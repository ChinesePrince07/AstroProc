"""Which guides and help documents AstroProc shows in its Help tab, and where they are read from.

No Qt in here, so it is easy to test. A document is named by its path relative to the suite's
root (the tools folder, `_tools\\`): `docs/USER-GUIDE.md`, `cometproc/README.md`. A few documents
(`README.md`, `CONTRIBUTING.md`, `DATA-CREDITS.md`) sit one level up, at the top of the AstroProc
folder (the repository's root), and are looked up there. A document is read from
the tools folder when it is there, so a newer guide or README shows up without a rebuild; the
suite documents also travel inside `AstroProc.exe` (see `astrogui.spec`), and that copy is used
when the tools folder doesn't have the file.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from .paths import is_frozen

# (title, path relative to the suite root). Order is the order in the Help tab.
SUITE_DOCS: list[tuple[str, str]] = [
    ("User guide", "docs/USER-GUIDE.md"),
    ("About AstroProc (README)", "README.md"),
    ("Installing AstroProc", "docs/INSTALL.md"),
    ("Library folders", "docs/LIBRARY.md"),
    ("Troubleshooting", "docs/TROUBLESHOOTING.md"),
    ("Glossary", "docs/GLOSSARY.md"),
    ("The AstroProc window", "astrogui/README.md"),
    ("Data credits", "DATA-CREDITS.md"),
    # for contributors, after what a user needs
    ("Contributing", "CONTRIBUTING.md"),
    ("Roadmap", "ROADMAP.md"),
    ("Tool interface spec", "astro-pipeline-interface.md"),
    ("UI style guide", "docs/UI-STYLE-GUIDE.md"),
    ("Developing the AstroProc window", "astrogui/DEVELOPING.md"),
]
# Suite documents kept at the top of the AstroProc folder (the repository's root, one level above
# _tools) rather than in _tools itself.
ROOT_DOCS = {"README.md", "CONTRIBUTING.md", "DATA-CREDITS.md", "CODE_OF_CONDUCT.md", "SECURITY.md"}
# Documents each tool may have, in its own folder.
TOOL_DOCS: list[tuple[str, str]] = [("README", "README.md"), ("How it works", "HOW-IT-WORKS.md"), ("Changelog", "CHANGELOG.md")]

MARKDOWN_SUFFIXES = (".md", ".markdown")


@dataclass(frozen=True)
class Doc:
    title: str
    rel: str            # relative to the suite root, with forward slashes
    path: Path          # the file to show
    group: str          # "AstroProc" or a tool's name


def bundled_dir() -> Path | None:
    """The copy of the suite documents inside the exe (or, from source, the tools folder itself).

    Like the tools folder, it has the top-level documents (ROOT_DOCS) one level up: the exe keeps
    them in help/ and the rest in help/_tools/ (see astrogui.spec)."""
    if is_frozen():
        base = getattr(sys, "_MEIPASS", None)
        return Path(base) / "help" / "_tools" if base else None
    root = Path(__file__).resolve().parents[3]          # _tools/astrogui/astrogui/core/ -> _tools
    return root if (root / "docs").is_dir() else None


def _places(rel: str, base: Path) -> list[Path]:
    """Where `rel` may be for a suite root `base`: in it, and for a top-level document one level up."""
    out = [base / rel]
    if rel in ROOT_DOCS:
        out.append(base.parent / rel)
    return out


def find_doc(rel: str, tools_dir: Path | str | None) -> Path | None:
    """The file for `rel`: the tools folder's copy if there is one, else the bundled one."""
    rel = rel.replace("\\", "/").lstrip("/")
    for base in (Path(tools_dir) if tools_dir else None, bundled_dir()):
        if base is not None:
            for p in _places(rel, base):
                if p.is_file():
                    return p
    return None


def suite_docs(tools_dir: Path | str | None) -> list[Doc]:
    out = []
    for title, rel in SUITE_DOCS:
        p = find_doc(rel, tools_dir)
        if p:
            out.append(Doc(title, rel, p, "AstroProc"))
    return out


def tool_docs(tool_name: str, tool_folder: Path | str) -> list[Doc]:
    out = []
    for title, name in TOOL_DOCS:
        p = Path(tool_folder) / name
        if p.is_file():
            out.append(Doc(title, f"{tool_name}/{name}", p, tool_name))
    return out


def is_markdown(path: Path | str) -> bool:
    return str(path).lower().endswith(MARKDOWN_SUFFIXES)


def split_link(href: str) -> tuple[str, str]:
    """('docs/USER-GUIDE.md', 'section') from 'docs/USER-GUIDE.md#section'; percent-escapes undone."""
    path, _, frag = href.partition("#")
    return unquote(path), unquote(frag)


def is_web_link(href: str) -> bool:
    return href.lower().split(":", 1)[0] in ("http", "https", "mailto") and ":" in href


def resolve_link(current: Path, root: Path | None, href_path: str, tools_dir: Path | str | None) -> Path | None:
    """Where a relative link in `current` points, or None when nothing is there.

    The place the link names under the suite root is looked up in the tools folder first, then in
    the bundled copy (so a link from the bundled README to a tool's README finds the tool's). A path
    outside the suite is taken as it is."""
    if not href_path:
        return current
    target = Path(os.path.normpath(current.parent / href_path))
    if root is not None:
        try:
            rel = target.relative_to(root).as_posix()
        except ValueError:
            rel = None
        if rel is not None:
            found = find_doc(rel, tools_dir)
            if found is None and tools_dir and (Path(tools_dir) / rel).exists():
                found = Path(tools_dir) / rel           # a folder, say (the sample library)
            if found is not None:
                return found
    return target if target.exists() else None
