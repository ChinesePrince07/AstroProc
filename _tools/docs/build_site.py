"""Build the docs site from the repository's own Markdown files, with Zensical.

The site keeps no text of its own. Its pages are the READMEs, the HOW-IT-WORKS pages, the user guide, the changelogs,
CONTRIBUTING and the rest, read where they are. This script copies them into ``_site_src/`` (at the top of
the repository, ignored by git), then Zensical builds ``_site/`` from there with ``zensical.toml``:

- each file gets a shorter address (``_tools/`` taken off, lower case, a README as its folder's index);
- relative links between pages, written for GitHub, are pointed at the page's new place;
- links to repository files that aren't pages (``LICENSE``, a ``.py`` file, a folder) go to GitHub;
- a link to a file that doesn't exist is reported, and fails the build.

Zensical's ``--strict`` then fails on a link to a missing heading too.

    python -m pip install -r _tools/docs/requirements-docs.txt
    python _tools/docs/build_site.py              # stage and build _site/ (strict), what CI runs
    python _tools/docs/build_site.py serve        # http://localhost:8000, staged again as you edit
    python _tools/docs/build_site.py stage        # only write _site_src/ (no Zensical needed)
    python _tools/docs/build_site.py list         # which files become which pages
"""

from __future__ import annotations

import argparse
import functools
import posixpath
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STAGE = REPO / "_site_src"
CONFIG = REPO / "zensical.toml"
GITHUB = "https://github.com/mayersjd/AstroProc"
BRANCH = "main"

# Markdown files that become pages (globs from the top of the repository)
PAGES = [
    "*.md",
    "_tools/*.md",
    "_tools/*/README.md",
    "_tools/*/CHANGELOG.md",
    "_tools/*/HOW-IT-WORKS.md",
    "_tools/docs/*.md",
    "_tools/astrogui/DEVELOPING.md",
    "_tools/astrogui/icons/README.md",
    "_tools/astrogui/astrogui/ui/art/README.md",
]
SKIP = {"CLAUDE.md"}                  # it only points at AGENTS.md
MEDIA = ["_tools/docs/images/*", "_tools/docs/site.css"]   # pictures the pages show; the site's style

# [text](target) or ![alt](target), with an optional "title" (the docs use no reference-style links)
LINK = re.compile(r"(!?\[[^\]]*\]\()([^)\s]+)((?:\s+\"[^\"]*\")?\))")
FENCE = re.compile(r"^\s*(```|~~~)")
CODE_SPAN = re.compile(r"(`+[^`]*`+)")
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|#|/)", re.IGNORECASE)


def site_files() -> list[str]:
    """The repository paths of every page and picture, in a steady order."""
    found: set[str] = set()
    for pattern in PAGES + MEDIA:
        for p in REPO.glob(pattern):
            rel = p.relative_to(REPO).as_posix()
            hidden = any(part.startswith(".") for part in rel.split("/"))     # .pytest_cache, .venv
            if p.is_file() and rel not in SKIP and not hidden:
                found.add(rel)
    return sorted(found)


def staged_path(src: str) -> str:
    """Where a file goes in _site_src/: ``_tools/`` off; pages in lower case with a README as index.md."""
    path = src[len("_tools/"):] if src.startswith("_tools/") else src
    if not path.endswith(".md"):
        return path
    folder, name = posixpath.split(path)
    stem = name[:-3].lower().replace("_", "-")
    return posixpath.join(folder, "index.md" if stem == "readme" else f"{stem}.md")


def github_url(target: str) -> str:
    """A repository path as a link to it on GitHub (a folder as a tree, a file as a blob)."""
    kind = "tree" if (REPO / target).is_dir() else "blob"
    return f"{GITHUB}/{kind}/{BRANCH}/{target}"


def rewrite_links(markdown: str, src: str, staged: dict[str, str], problems: list[str]) -> str:
    """Point a page's relative links at the staged pages, or at GitHub for files that aren't pages.

    Anchors and absolute addresses are left alone, and so is everything in code (blocks and `spans`; a
    link's text may itself be code). A link to a file that doesn't exist in the repository is added to
    ``problems`` as ``file:line: target``.
    """
    base = posixpath.dirname(src)
    here = posixpath.dirname(staged[src])

    def fix(m: re.Match, lineno: int, code: list[tuple[int, int]]) -> str:
        target = m.group(2)
        if EXTERNAL.match(target) or any(a <= m.start() < b for a, b in code):
            return m.group(0)
        path, sep, anchor = target.partition("#")
        resolved = posixpath.normpath(posixpath.join(base, path))
        if resolved in staged:
            new = posixpath.relpath(staged[resolved], here or ".")
        elif not resolved.startswith("../") and (REPO / resolved).exists():
            new = github_url(resolved)
        else:
            problems.append(f"{src}:{lineno}: link to a missing file: {target}")
            return m.group(0)
        return f"{m.group(1)}{new}{sep}{anchor}{m.group(3)}"

    out, fenced = [], None
    for lineno, line in enumerate(markdown.split("\n"), 1):
        f = FENCE.match(line)
        if f and (fenced is None or f.group(1) == fenced):
            fenced = f.group(1) if fenced is None else None
            out.append(line)
        elif fenced is None:
            code = [c.span() for c in CODE_SPAN.finditer(line)]
            out.append(LINK.sub(functools.partial(fix, lineno=lineno, code=code), line))
        else:
            out.append(line)
    return "\n".join(out)


def stage(files: list[str] | None = None) -> list[str]:
    """Write _site_src/ (all of it, or only ``files``); returns the link problems found."""
    every = site_files()
    staged = {src: staged_path(src) for src in every}
    if files is None:
        shutil.rmtree(STAGE, ignore_errors=True)
        files = every
    problems: list[str] = []
    for src in files:
        dest = STAGE / staged[src]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.endswith(".md"):
            text = (REPO / src).read_text(encoding="utf-8")
            dest.write_text(rewrite_links(text, src, staged, problems), encoding="utf-8")
        else:
            shutil.copyfile(REPO / src, dest)
    return problems


def zensical(*args: str) -> list[str]:
    exe = shutil.which("zensical")
    if exe is None:
        sys.exit("zensical isn't installed: python -m pip install -r _tools/docs/requirements-docs.txt")
    return [exe, *args, "--config-file", str(CONFIG)]


def report(problems: list[str]) -> None:
    for p in problems:
        print(p, file=sys.stderr)


def serve() -> int:
    """Zensical's server on _site_src/, staging a source file again whenever it changes."""
    report(stage())
    proc = subprocess.Popen(zensical("serve"), cwd=REPO)
    seen = {src: (REPO / src).stat().st_mtime for src in site_files()}
    try:
        while proc.poll() is None:
            time.sleep(1)
            now = {src: (REPO / src).stat().st_mtime for src in site_files()}
            if set(now) != set(seen):
                report(stage())                        # a page came or went: all again
            else:
                changed = [src for src, t in now.items() if seen[src] != t]
                if changed:
                    report(stage(changed))
            seen = now
    except KeyboardInterrupt:
        proc.terminate()
    return proc.wait()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", nargs="?", default="build", choices=["build", "serve", "stage", "list"])
    args = ap.parse_args(argv)
    if args.command == "list":
        for src in site_files():
            print(f"{src:55} -> {staged_path(src)}")
        return 0
    if args.command == "serve":
        return serve()
    problems = stage()
    report(problems)
    if args.command == "stage":
        return 1 if problems else 0
    if problems:
        print(f"{len(problems)} broken link(s); not building", file=sys.stderr)
        return 1
    return subprocess.run(zensical("build", "--strict", "--clean"), cwd=REPO).returncode


if __name__ == "__main__":
    sys.exit(main())
