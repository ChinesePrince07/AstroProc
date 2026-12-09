#!/usr/bin/env python3
"""Set tool versions from changelog fragments, just before a pull request merges.

A pull request doesn't edit a tool's `__version__` or `CHANGELOG.md` by hand. For each tool it changes it adds
a fragment, `_tools/<tool>/changes/<name>.<level>.md`:

    <name>   anything that keeps it apart from other pull requests' fragments: the issue number is best (`15`)
    <level>  patch, minor or major (CONTRIBUTING.md, *Version numbers*)
    text     the CHANGELOG entry: what a user will notice, and whether results change

Just before merging, the maintainer runs this on the pull request's branch, brought up to date with `main`:

    python dev/bump.py --check        # what it would do, changing nothing
    python dev/bump.py                # raise each tool's version, move its fragments into CHANGELOG.md
    python dev/bump.py --verify       # (CI) fragments well formed; no tool code changed without a fragment or a
                                      # raised version; a raised version has its CHANGELOG section

A tool's new version is its version now raised by the largest level among its fragments. A tool still at 0.x
raises its minor number for a major or minor fragment and its patch number for a patch one (CONTRIBUTING.md).
The fragments become one section, `## <new version>`, at the top of CHANGELOG.md, in the order of their
names (numbers in numeric order), and are deleted. The last line printed is the tools and versions, for the
squash commit's title.

--verify compares the branch with where it leaves `main` (`--base`, default origin/main): a tool whose package
code (`_tools/<tool>/<tool>/`) changed needs a fragment, or a version raised above the base's with a CHANGELOG
section of that version at the top. It also fails on a version that went down or stayed the same while its
CHANGELOG got a new section, and on a badly named fragment. Exit 0 when all is well, 1 with one line per problem.

Only the standard library and git are used.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_notes import HEADING_RE, REPO, TOOLS, VERSION_RE, tools, version_key, version_of  # noqa: E402

LEVELS = ("patch", "minor", "major")
FRAGMENT_RE = re.compile(r"^(?P<name>[\w-]+(?:\.[\w-]+)*?)\.(?P<level>patch|minor|major)\.md$")
CHANGES = "changes"


def raise_version(version: str, level: str) -> str:
    """X.Y.Z raised by one level; a tool at 0.x takes a major or minor step as a minor one."""
    parts = [int(p) for p in re.findall(r"\d+", version)[:3]]
    parts += [0] * (3 - len(parts))
    major, minor, patch = parts
    if major == 0 and level == "major":
        level = "minor"
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def _name_key(path: Path) -> tuple:
    name = FRAGMENT_RE.match(path.name).group("name")
    return (0, int(name), "") if name.isdigit() else (1, 0, name)


def fragments(tool: str, root: Path = TOOLS) -> tuple[list[tuple[Path, str]], list[str]]:
    """A tool's fragments as (path, level), in order, and the problems with any file in its changes folder."""
    folder = root / tool / CHANGES
    good, bad = [], []
    if not folder.is_dir():
        return good, bad
    for f in sorted(folder.iterdir()):
        if f.name.startswith("."):
            continue
        m = FRAGMENT_RE.match(f.name)
        if not f.is_file() or not m:
            bad.append(f"{tool}: {CHANGES}/{f.name} is not <name>.<patch|minor|major>.md")
        elif not f.read_text(encoding="utf-8").strip():
            bad.append(f"{tool}: {CHANGES}/{f.name} is empty: write the CHANGELOG entry in it")
        else:
            good.append((f, m.group("level")))
    good.sort(key=lambda fl: _name_key(fl[0]))
    return good, bad


def entry(text: str) -> str:
    """A fragment's text as a CHANGELOG bullet (it may already be one, or several)."""
    text = text.strip()
    return text if text.startswith("- ") else "- " + text


def add_section(changelog: str, version: str, entries: list[str]) -> str:
    """CHANGELOG.md with a new `## version` section above its newest one (after any lines before it)."""
    lines = changelog.splitlines(keepends=True)
    at = next((i for i, line in enumerate(lines) if HEADING_RE.match(line)), len(lines))
    block = f"## {version}\n\n" + "\n".join(entries) + "\n\n"
    head = "".join(lines[:at])
    if head and not head.endswith("\n\n"):
        head = head.rstrip("\n") + "\n\n"
    return head + block + "".join(lines[at:])


def plan(root: Path = TOOLS) -> tuple[dict[str, dict], list[str]]:
    """What a bump would do: {tool: {old, new, level, fragments}}, and the problems found."""
    out, problems = {}, []
    for tool in tools(root):
        frags, bad = fragments(tool, root)
        problems += bad
        if not frags:
            continue
        init = root / tool / tool / "__init__.py"
        old = version_of(init.read_text(encoding="utf-8"))
        if not old:
            problems.append(f"{tool}: no __version__ in {init.relative_to(root)}")
            continue
        level = max((lv for _, lv in frags), key=LEVELS.index)
        out[tool] = {"old": old, "new": raise_version(old, level), "level": level, "fragments": frags}
    return out, problems


def apply(steps: dict[str, dict], root: Path = TOOLS) -> None:
    for tool, s in steps.items():
        init = root / tool / tool / "__init__.py"
        text = init.read_text(encoding="utf-8")
        init.write_text(VERSION_RE.sub(f'__version__ = "{s["new"]}"', text, count=1), encoding="utf-8")
        log = root / tool / "CHANGELOG.md"
        entries = [entry(f.read_text(encoding="utf-8")) for f, _ in s["fragments"]]
        log.write_text(add_section(log.read_text(encoding="utf-8"), s["new"], entries), encoding="utf-8")
        for f, _ in s["fragments"]:
            f.unlink()
        folder = root / tool / CHANGES
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def title(steps: dict[str, dict]) -> str:
    return ", ".join(f"{t} {s['new']}" for t, s in steps.items())


def _git(*args: str, repo: Path = REPO) -> str | None:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def verify(base: str, root: Path = TOOLS, repo: Path = REPO) -> list[str]:
    """Problems on this branch against `base` (see the module's docstring); empty when all is well."""
    problems = plan(root)[1]
    fork = (_git("merge-base", base, "HEAD", repo=repo) or "").strip()
    if not fork:
        return problems + [f"can't find where this branch leaves {base}: fetch it (git fetch origin main)"]
    rel = root.relative_to(repo).as_posix()
    changed = (_git("diff", "--name-only", fork, "--", rel, repo=repo) or "").split()
    untracked = (_git("ls-files", "--others", "--exclude-standard", "--", rel, repo=repo) or "").split()
    changed = set(changed) | set(untracked)
    for tool in tools(root):
        frags, _ = fragments(tool, root)
        code = any(p.startswith(f"{rel}/{tool}/{tool}/") for p in changed)
        log_changed = f"{rel}/{tool}/CHANGELOG.md" in changed
        new = version_of((root / tool / tool / "__init__.py").read_text(encoding="utf-8"))
        old = version_of(_git("show", f"{base}:{rel}/{tool}/{tool}/__init__.py", repo=repo))
        raised = bool(old and new and version_key(new) > version_key(old))
        if new and old and version_key(new) < version_key(old):
            problems.append(f"{tool}: version {new} is below {base}'s {old}: bring the branch up to date and "
                            f"take the next version (dev/bump.py)")
            continue
        if raised:
            top = next((m.group(1) for line in (root / tool / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
                        if (m := HEADING_RE.match(line))), None)
            if top != new:
                problems.append(f"{tool}: version raised to {new}, but CHANGELOG.md's newest section is {top}")
            continue
        if code and not frags:
            problems.append(f"{tool}: its code changed but it has no fragment in {tool}/{CHANGES}/ and its version "
                            f"wasn't raised ({new}, as on {base}). Add {tool}/{CHANGES}/<issue>.<level>.md")
        elif log_changed and not frags:
            problems.append(f"{tool}: CHANGELOG.md changed but the version stayed {new}: write a fragment in "
                            f"{tool}/{CHANGES}/ instead, and leave the numbers to dev/bump.py")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="say what would change, change nothing")
    g.add_argument("--verify", action="store_true", help="CI: fragments, versions and changelogs agree")
    ap.add_argument("--base", default="origin/main", help="what --verify compares with (default origin/main)")
    a = ap.parse_args(argv)
    if a.verify:
        problems = verify(a.base)
        for p in problems:
            print(f"ERROR: {p}")
        print("versions and fragments: " + ("ok" if not problems else f"{len(problems)} problem(s)"))
        return 1 if problems else 0
    steps, problems = plan()
    for p in problems:
        print(f"ERROR: {p}")
    if problems:
        return 1
    if not steps:
        print("no fragments: nothing to raise")
        return 0
    for tool, s in steps.items():
        names = ", ".join(f.name for f, _ in s["fragments"])
        print(f"{tool}: {s['old']} -> {s['new']} ({s['level']}; {names})")
    if not a.check:
        apply(steps)
    print(("would set: " if a.check else "set: ") + title(steps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
