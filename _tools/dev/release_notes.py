#!/usr/bin/env python3
"""What changed in a suite release, from the changelogs: AstroProc's and every tool's whose version moved.

    python dev/release_notes.py                     # since the newest v* tag before this one
    python dev/release_notes.py --previous v1.2.0   # since a given tag
    python dev/release_notes.py --output notes.md
    python dev/release_notes.py --check             # is AstroProc's version raised enough for this release?

For each tool (a folder of _tools with a CHANGELOG.md and a package with __version__) the version now is
compared with the version at the previous tag. A tool whose version changed gets every changelog section
newer than its old version, up to the new one; one that didn't is listed as unchanged; one that didn't
exist then is new. With no previous tag, each tool's newest section is given. The release workflow
(.github/workflows/release.yml) puts this under the download notes of the draft release.

--check applies the suite's version rule (CONTRIBUTING.md, *Releases*): AstroProc's version must have risen
since the previous release by at least the largest step of any tool. Exit 0 when it has, 1 when it hasn't
(saying which tool needs which step), with a line for each tool either way.

Only the standard library and git are used.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]           # _tools
REPO = TOOLS.parent
GUI = "astrogui"                                        # AstroProc itself: its version is the suite's
VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)
HEADING_RE = re.compile(r"^## +(\S+)")


def version_key(v: str) -> tuple:
    """1.10.0 after 1.9.3; a part that isn't a number sorts by its digits, then its text."""
    out = []
    for part in v.split("."):
        m = re.match(r"(\d*)(.*)", part)
        out.append((int(m.group(1) or 0), m.group(2)))
    return tuple(out)


def tools(root: Path = TOOLS) -> list[str]:
    """Tool folders with a changelog and a version, AstroProc first, the rest by name."""
    found = [d.name for d in sorted(root.iterdir())
             if (d / "CHANGELOG.md").is_file() and (d / d.name / "__init__.py").is_file()]
    return sorted(found, key=lambda n: (n != GUI, n))


def version_of(text: str | None) -> str | None:
    m = VERSION_RE.search(text or "")
    return m.group(1) if m else None


def git(*args: str, repo: Path = REPO) -> str | None:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def previous_tag(current: str, repo: Path = REPO) -> str | None:
    """The newest suite tag (v<version>) reachable from HEAD that isn't this release's own."""
    out = git("tag", "--merged", "HEAD", "--list", "v*", repo=repo) or ""
    tags = [t for t in out.split() if re.fullmatch(r"v\d[\w.]*", t) and t != f"v{current}"
            and version_key(t[1:]) < version_key(current)]
    return max(tags, key=lambda t: version_key(t[1:])) if tags else None


def sections(changelog: str) -> list[tuple[str, str]]:
    """The changelog's (version, text) sections, in file order; the text without its heading."""
    out: list[tuple[str, list[str]]] = []
    for line in changelog.splitlines():
        m = HEADING_RE.match(line)
        if m:
            out.append((m.group(1), []))
        elif out:
            out[-1][1].append(line)
    return [(v, "\n".join(lines).strip()) for v, lines in out]


def changes(changelog: str, old: str | None, new: str) -> list[tuple[str, str]]:
    """The sections after `old` up to `new`, newest first. With no `old`, only `new`'s own."""
    picked = []
    for v, text in sections(changelog):
        k = version_key(v)
        if k > version_key(new):
            continue                    # a section written ahead of the release
        if old is None:
            if v == new:
                picked.append((v, text))
        elif k > version_key(old):
            picked.append((v, text))
    return picked


STEPS = ("none", "patch", "minor", "major")


def step(old: str | None, new: str) -> str:
    """How big a version change is: major (X), minor (Y) or patch (Z) of X.Y.Z; none when equal. A tool that
    is new, or that goes from 0.x to 1.0 (tested on real data, nothing broken), counts as minor."""
    if old is None:
        return "minor"
    a, b = version_key(old), version_key(new)
    if b <= a:
        return "none"
    if b[0] != a[0]:
        return "minor" if a[0][0] == 0 else "major"
    if len(b) > 1 and (len(a) < 2 or b[1] != a[1]):
        return "minor"
    return "patch"


def versions(previous: str | None, root: Path = TOOLS, repo: Path = REPO) -> dict[str, tuple[str | None, str]]:
    """Each tool's (version at the previous tag, version now); None before it existed or with no previous tag."""
    rel = root.relative_to(repo).as_posix()
    out = {}
    for n in tools(root):
        new = version_of((root / n / n / "__init__.py").read_text(encoding="utf-8"))
        if not new:
            continue
        old = version_of(git("show", f"{previous}:{rel}/{n}/{n}/__init__.py", repo=repo)) if previous else None
        out[n] = (old, new)
    return out


def check(previous: str | None, root: Path = TOOLS, repo: Path = REPO) -> tuple[bool, list[str]]:
    """Is AstroProc's step since the previous release at least every tool's? (ok, one line per tool)"""
    if previous is None:
        return True, ["No earlier release to compare with: nothing to check."]
    vs = versions(previous, root, repo)
    old, new = vs.get(GUI, (None, "0"))
    suite = step(old, new)
    lines = [f"AstroProc {old} → {new}: {suite}" if suite != "none" else f"AstroProc {new}: unchanged"]
    worst, ok = "none", True
    for n, (o, v) in vs.items():
        if n == GUI:
            continue
        s = step(o, v)
        if s == "none":
            continue
        lines.append(f"{n} {o or '(new)'} → {v}: {s}")
        if STEPS.index(s) > STEPS.index(worst):
            worst = s
    if STEPS.index(suite) < max(STEPS.index(worst), 1):
        ok = False
        need = worst if worst != "none" else "patch"
        lines.append(f"AstroProc must rise by at least a {need} step for this release (the largest step of any tool"
                     f" since {previous}{'' if worst != 'none' else ', and a release needs a new version'}): raise "
                     f"__version__ in _tools/astrogui/astrogui/__init__.py and add a CHANGELOG entry, in a PR, then "
                     f"tag again.")
    return ok, lines


def notes(previous: str | None, root: Path = TOOLS, repo: Path = REPO) -> str:
    """The release's "what changed" in Markdown."""
    out, unchanged = [], []
    for n, (old, new) in versions(previous, root, repo).items():
        title = f"AstroProc {new}" if n == GUI else n
        if previous and old == new:
            unchanged.append(f"{title if n != GUI else 'AstroProc'} {new}")
            continue
        log = (root / n / "CHANGELOG.md").read_text(encoding="utf-8")
        picked = changes(log, old if previous else None, new)
        if n == GUI:
            head = f"## AstroProc {new}"
        elif previous and old is None:
            head = f"### {n} {new} (new)"
        elif previous:
            head = f"### {n} {old} → {new}"
        else:
            head = f"### {n} {new}"
        if n != GUI and not any(line.startswith("## Tools") for line in out):
            out += ["## Tools", "", ("Changed since " + previous + ". " if previous else "")
                    + "Each tool's full history is in its CHANGELOG.md.", ""]
        out += [head, ""]
        if not picked:
            out += [f"(No changelog section for {new}.)", ""]
        for v, text in picked:
            if len(picked) > 1:
                out += [f"**{v}**", ""]
            out += [text or "(no notes)", ""]
    if unchanged:
        if not any(line.startswith("## Tools") for line in out):
            out += ["## Tools", ""]
        out += ["Unchanged: " + ", ".join(unchanged) + ".", ""]
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What changed in a suite release, from the changelogs.")
    ap.add_argument("--previous", default="", help="the previous release's tag (default: the newest v* tag before this)")
    ap.add_argument("--output", default="", help="write to this file instead of the screen")
    ap.add_argument("--check", action="store_true",
                    help="check that AstroProc's version rose by at least the largest step of any tool (exit 1 if not)")
    args = ap.parse_args(argv)
    current = version_of((TOOLS / GUI / GUI / "__init__.py").read_text(encoding="utf-8")) or "0"
    previous = args.previous or previous_tag(current)
    if args.check:
        ok, lines = check(previous)
        print(f"Since {previous}:" if previous else "", *lines, sep="\n")
        return 0 if ok else 1
    text = notes(previous)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"release notes since {previous or '(no earlier release)'}: {args.output}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
