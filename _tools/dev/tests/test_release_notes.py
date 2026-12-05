"""dev/release_notes.py: a release's notes hold AstroProc's changes and those of every tool whose version moved
since the previous v* tag, checked in a small git repository made here."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_notes as rn  # noqa: E402


def write_tool(tools: Path, name: str, version: str, log: str) -> None:
    (tools / name / name).mkdir(parents=True, exist_ok=True)
    (tools / name / name / "__init__.py").write_text(f'"""{name}"""\n__version__ = "{version}"\n', encoding="utf-8")
    (tools / name / "CHANGELOG.md").write_text(f"# Changelog\n\n{log}", encoding="utf-8")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True,
                   capture_output=True)


@pytest.fixture()
def repo(tmp_path):
    tools = tmp_path / "_tools"
    write_tool(tools, "astrogui", "1.0.0", "## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.9.0", "## 0.9.0 (2026-01-01)\n\n- a\n")
    write_tool(tools, "bproc", "2.0.0", "## 2.0.0\n\n- b\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "1.0.0")
    git(tmp_path, "tag", "v1.0.0")
    # the next release: AstroProc and aproc move (aproc by two versions), bproc doesn't, cproc is new
    write_tool(tools, "astrogui", "1.1.0", "## 1.1.0\n\n- second window\n\n## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.10.0", "## 0.11.0\n\n- not released yet\n\n## 0.10.0\n\n- ten\n\n"
                                          "## 0.9.1\n\n- nine one\n\n## 0.9.0 (2026-01-01)\n\n- a\n")
    write_tool(tools, "cproc", "0.1.0", "## 0.1.0\n\n- new tool\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "1.1.0")
    return tmp_path


def test_versions_sort_as_numbers():
    assert rn.version_key("0.10.0") > rn.version_key("0.9.34")
    assert rn.version_key("1.0.0") > rn.version_key("0.25.7")


def test_sections_read_headings_with_dates():
    secs = rn.sections("# Changelog\n\n## 0.2.4 (2026-12-01)\n\n- x\n\n## 0.2.3\n\n- y\n")
    assert secs == [("0.2.4", "- x"), ("0.2.3", "- y")]


def test_previous_tag_is_the_newest_older_suite_tag(repo):
    git(repo, "tag", "planetproc-v9.9.9")
    assert rn.previous_tag("1.1.0", repo=repo) == "v1.0.0"
    git(repo, "tag", "v1.1.0")
    assert rn.previous_tag("1.1.0", repo=repo) == "v1.0.0", "this release's own tag is never the previous one"
    assert rn.previous_tag("1.0.0", repo=repo) is None


def test_notes_since_the_previous_release(repo):
    text = rn.notes("v1.0.0", root=repo / "_tools", repo=repo)
    assert text.startswith("## AstroProc 1.1.0\n\n- second window")
    assert "first window" not in text, "only what is newer than the previous release"
    assert "### aproc 0.9.0 → 0.10.0" in text
    assert "**0.10.0**\n\n- ten" in text and "**0.9.1**\n\n- nine one" in text, "every version in between"
    assert "not released yet" not in text and "- a\n" not in text
    assert "### cproc 0.1.0 (new)" in text and "new tool" in text
    assert "Unchanged: bproc 2.0.0." in text
    assert text.index("## AstroProc") < text.index("## Tools") < text.index("### aproc") < text.index("### cproc")


def test_notes_without_an_earlier_release(repo):
    text = rn.notes(None, root=repo / "_tools", repo=repo)
    assert "- second window" in text and "first window" not in text
    assert "### aproc 0.10.0" in text and "- ten" in text and "nine one" not in text, "only the newest section"
    assert "Unchanged" not in text


def test_steps():
    assert rn.step("1.2.0", "1.2.1") == "patch"
    assert rn.step("1.2.3", "1.3.0") == "minor"
    assert rn.step("1.2.3", "2.0.0") == "major"
    assert rn.step("0.25.7", "0.26.0") == "minor"
    assert rn.step("0.25.7", "1.0.0") == "minor", "0.x to 1.0 is tested on real data, not a break"
    assert rn.step(None, "0.1.0") == "minor", "a new tool"
    assert rn.step("1.0.0", "1.0.0") == "none"


def test_check_passes_when_astroproc_rose_enough(repo):
    ok, lines = rn.check("v1.0.0", root=repo / "_tools", repo=repo)
    assert ok, lines                                   # AstroProc minor; aproc minor, cproc new (minor)
    assert "aproc 0.9.0 → 0.10.0: minor" in lines and "cproc (new) → 0.1.0: minor" in lines


def test_check_fails_when_a_tool_stepped_further(repo):
    write_tool(repo / "_tools", "bproc", "3.0.0", "## 3.0.0\n\n- breaking\n\n## 2.0.0\n\n- b\n")
    ok, lines = rn.check("v1.0.0", root=repo / "_tools", repo=repo)
    assert not ok and "at least a major step" in lines[-1]


def test_check_fails_when_astroproc_did_not_move(repo):
    write_tool(repo / "_tools", "astrogui", "1.0.0", "## 1.0.0\n\n- first window\n")
    write_tool(repo / "_tools", "aproc", "0.9.1", "## 0.9.1\n\n- fix\n\n## 0.9.0\n\n- a\n")
    ok, lines = rn.check("v1.0.0", root=repo / "_tools", repo=repo)
    assert not ok and "at least a minor step" in lines[-1], "cproc is new: a minor step"
    import shutil
    shutil.rmtree(repo / "_tools" / "cproc")
    ok, lines = rn.check("v1.0.0", root=repo / "_tools", repo=repo)
    assert not ok and "at least a patch step" in lines[-1], "aproc's fix alone: a patch step"
    ok, _ = rn.check(None, root=repo / "_tools", repo=repo)
    assert ok, "no earlier release: nothing to check"
