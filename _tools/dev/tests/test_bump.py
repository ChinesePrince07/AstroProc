"""dev/bump.py: versions from changelog fragments, and the CI check."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bump as B  # noqa: E402


def _tool(root: Path, name: str, version: str, changelog: str = "# Changelog\n\n## {v}\n\n- first\n") -> None:
    (root / name / name).mkdir(parents=True)
    (root / name / name / "__init__.py").write_text(f'"""{name}."""\n__version__ = "{version}"\n', encoding="utf-8")
    (root / name / "CHANGELOG.md").write_text(changelog.format(v=version), encoding="utf-8")


def _frag(root: Path, tool: str, name: str, text: str) -> Path:
    (root / tool / "changes").mkdir(exist_ok=True)
    p = root / tool / "changes" / name
    p.write_text(text, encoding="utf-8")
    return p


@pytest.mark.parametrize(("old", "level", "new"), [
    ("1.1.2", "patch", "1.1.3"), ("1.1.2", "minor", "1.2.0"), ("1.1.2", "major", "2.0.0"),
    ("0.25.8", "patch", "0.25.9"), ("0.25.8", "minor", "0.26.0"), ("0.25.8", "major", "0.26.0"),
    ("1.1.9", "patch", "1.1.10"), ("1.1", "patch", "1.1.1"),
])
def test_raise_version(old, level, new):
    assert B.raise_version(old, level) == new


def test_bump_takes_the_largest_level_and_writes_one_section(tmp_path):
    _tool(tmp_path, "astrocore", "1.1.2")
    _tool(tmp_path, "cometproc", "0.25.8", "# Changelog\n\nIntro line.\n\n## {v}\n\n- old\n")
    _tool(tmp_path, "astroplan", "1.0.1")                                        # no fragments: untouched
    _frag(tmp_path, "astrocore", "46.patch.md", "**Fix** (#46): require() checks the patch number.\n")
    _frag(tmp_path, "astrocore", "15.minor.md", "- **Fix** (#15): no SameFileError.")
    _frag(tmp_path, "cometproc", "17.patch.md", "Bright frames stay finite.")

    steps, problems = B.plan(tmp_path)
    assert not problems
    assert {t: (s["old"], s["new"], s["level"]) for t, s in steps.items()} == {
        "astrocore": ("1.1.2", "1.2.0", "minor"), "cometproc": ("0.25.8", "0.25.9", "patch")}
    B.apply(steps, tmp_path)

    assert '__version__ = "1.2.0"' in (tmp_path / "astrocore/astrocore/__init__.py").read_text()
    assert (tmp_path / "astrocore/CHANGELOG.md").read_text() == (
        "# Changelog\n\n## 1.2.0\n\n- **Fix** (#15): no SameFileError.\n"
        "- **Fix** (#46): require() checks the patch number.\n\n## 1.1.2\n\n- first\n")   # 15 before 46
    assert (tmp_path / "cometproc/CHANGELOG.md").read_text() == (
        "# Changelog\n\nIntro line.\n\n## 0.25.9\n\n- Bright frames stay finite.\n\n## 0.25.8\n\n- old\n")
    assert not (tmp_path / "astrocore/changes").exists() and not (tmp_path / "cometproc/changes").exists()
    assert '"1.0.1"' in (tmp_path / "astroplan/astroplan/__init__.py").read_text()
    assert B.title(steps) == "astrocore 1.2.0, cometproc 0.25.9"


def test_numbered_fragments_sort_numerically(tmp_path):
    _tool(tmp_path, "astrocore", "1.0.0")
    for n in ("100", "9", "fix-docs"):
        _frag(tmp_path, "astrocore", f"{n}.patch.md", f"entry {n}")
    names = [f.name for f, _ in B.fragments("astrocore", tmp_path)[0]]
    assert names == ["9.patch.md", "100.patch.md", "fix-docs.patch.md"]


def test_bad_fragments_are_reported(tmp_path):
    _tool(tmp_path, "astrocore", "1.0.0")
    _frag(tmp_path, "astrocore", "15.bugfix.md", "x")
    _frag(tmp_path, "astrocore", "16.patch.md", "  \n")
    _frag(tmp_path, "astrocore", "notes.txt", "x")
    _, problems = B.plan(tmp_path)
    assert len(problems) == 3


# --verify, on a small git repository: _tools/<tool>/... under a repo root

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    tools = r / "_tools"
    tools.mkdir(parents=True)
    _tool(tools, "eclipseproc", "1.0.1")
    (tools / "eclipseproc/eclipseproc/cli.py").write_text("x = 1\n")
    (tools / "eclipseproc/tests").mkdir()
    _git(r, "init", "-q", "-b", "main")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base")
    _git(r, "checkout", "-q", "-b", "feature")
    return r, tools


def test_verify_code_change_needs_a_fragment(repo):
    r, tools = repo
    (tools / "eclipseproc/eclipseproc/cli.py").write_text("x = 2\n")
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "no fragment" in problems[0]
    _frag(tools, "eclipseproc", "15.patch.md", "Fixed.")
    assert B.verify("main", tools, r) == []


def test_verify_tests_only_needs_nothing(repo):
    r, tools = repo
    (tools / "eclipseproc/tests/test_x.py").write_text("def test(): pass\n")
    assert B.verify("main", tools, r) == []


def test_verify_after_bump_passes_and_a_taken_version_fails(repo):
    r, tools = repo
    (tools / "eclipseproc/eclipseproc/cli.py").write_text("x = 2\n")
    _frag(tools, "eclipseproc", "15.patch.md", "Fixed.")
    B.apply(B.plan(tools)[0], tools)
    assert B.verify("main", tools, r) == []                                   # 1.0.2 with its section
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "bumped")
    # main moves on to 1.0.2 meanwhile: this branch's 1.0.2 is no longer a raise
    _git(r, "checkout", "-q", "main")
    (tools / "eclipseproc/eclipseproc/__init__.py").write_text('__version__ = "1.0.2"\n')
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-am", "other PR")
    _git(r, "checkout", "-q", "feature")
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "its code changed" in problems[0]


def test_verify_hand_edited_changelog_without_a_raise_fails(repo):
    r, tools = repo
    log = tools / "eclipseproc/CHANGELOG.md"
    log.write_text(log.read_text().replace("## 1.0.1", "## 1.0.2\n\n- hand\n\n## 1.0.1"))
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "CHANGELOG.md changed" in problems[0]


def test_verify_raised_version_needs_its_section(repo):
    r, tools = repo
    (tools / "eclipseproc/eclipseproc/__init__.py").write_text('__version__ = "1.0.2"\n')
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "newest section is 1.0.1" in problems[0]
