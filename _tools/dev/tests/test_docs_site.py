"""docs/build_site.py: the docs site's pages, their addresses and their links (no Zensical needed).

The docs workflow builds the site with Zensical, which also fails on a link to a missing heading; these
checks run with the other tests, so a link to a missing file fails here too.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "docs"))
import build_site as S  # noqa: E402

GH = "https://github.com/mayersjd/AstroProc"


@pytest.mark.parametrize(("src", "staged"), [
    ("README.md", "index.md"),
    ("CONTRIBUTING.md", "contributing.md"),
    ("CODE_OF_CONDUCT.md", "code-of-conduct.md"),
    ("_tools/ROADMAP.md", "roadmap.md"),
    ("_tools/deepskyproc/README.md", "deepskyproc/index.md"),
    ("_tools/deepskyproc/CHANGELOG.md", "deepskyproc/changelog.md"),
    ("_tools/docs/USER-GUIDE.md", "docs/user-guide.md"),
    ("_tools/docs/images/sample-results.jpg", "docs/images/sample-results.jpg"),
])
def test_staged_path(src, staged):
    assert S.staged_path(src) == staged


def _rewrite(text: str, src: str = "_tools/deepskyproc/README.md") -> tuple[str, list[str]]:
    pages = ["README.md", "CONTRIBUTING.md", "_tools/deepskyproc/README.md", "_tools/astrocore/README.md",
             "_tools/docs/USER-GUIDE.md", "_tools/docs/images/sample-results.jpg"]
    problems: list[str] = []
    return S.rewrite_links(text, src, {p: S.staged_path(p) for p in pages}, problems), problems


def test_links_between_pages_follow_the_new_places():
    out, problems = _rewrite("[core](../astrocore/README.md), [rules](../../CONTRIBUTING.md#version-numbers), "
                             "[guide](../docs/USER-GUIDE.md)")
    assert out == "[core](../astrocore/index.md), [rules](../contributing.md#version-numbers), [guide](../docs/user-guide.md)"
    assert problems == []


def test_links_from_the_top_page_and_pictures():
    out, _ = _rewrite("[a](_tools/astrocore/README.md) ![p](_tools/docs/images/sample-results.jpg \"t\")", "README.md")
    assert out == "[a](astrocore/index.md) ![p](docs/images/sample-results.jpg \"t\")"


def test_files_that_are_not_pages_go_to_github():
    out, problems = _rewrite("[licence](../../LICENSE), [samples](../sample_data), [code](../astrocore/astrocore/__init__.py)")
    assert out == (f"[licence]({GH}/blob/main/LICENSE), [samples]({GH}/tree/main/_tools/sample_data), "
                   f"[code]({GH}/blob/main/_tools/astrocore/astrocore/__init__.py)")
    assert problems == []


def test_anchors_addresses_and_code_blocks_are_left_alone():
    text = "\n".join(["[here](#layout) [web](https://example.org/a.md) [mail](mailto:x@example.org)",
                      "```", "[not a link](../nowhere.md)", "```", "`[inline](x)` stays"])
    out, problems = _rewrite(text)
    assert out == text and problems == []


def test_a_link_whose_text_is_code():
    out, _ = _rewrite("see [`astrocore`](../astrocore/README.md) and `[x](y)`")
    assert out == "see [`astrocore`](../astrocore/index.md) and `[x](y)`"


def test_a_missing_file_is_reported_with_its_line():
    out, problems = _rewrite("first line\n[gone](../nowhere.md)")
    assert out.endswith("[gone](../nowhere.md)")
    assert problems == ["_tools/deepskyproc/README.md:2: link to a missing file: ../nowhere.md"]


def test_the_repository_has_no_link_to_a_missing_file(tmp_path, monkeypatch):
    """Every page of the real repository, staged into a temporary folder."""
    monkeypatch.setattr(S, "STAGE", tmp_path / "_site_src")
    problems = S.stage()
    assert problems == [], "\n".join(problems)
    assert (tmp_path / "_site_src" / "index.md").is_file()
    assert (tmp_path / "_site_src" / "docs" / "user-guide.md").is_file()


def test_every_page_is_in_the_nav():
    """zensical.toml's nav names every staged page (a new README or doc needs a line there)."""
    nav = (S.CONFIG).read_text(encoding="utf-8")
    missing = [S.staged_path(src) for src in S.site_files()
               if src.endswith(".md") and f'"{S.staged_path(src)}"' not in nav]
    assert missing == [], f"add these to the nav in zensical.toml: {missing}"
