"""The Help tab's document list and link handling (no Qt): which files are listed, where they are
read from (the tools folder first, else the copy that travels in the exe), and where a link goes."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrogui.core import helpdocs  # noqa: E402

fails = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


tools = Path(tempfile.mkdtemp(prefix="help_check_")) / "_tools"
(tools / "docs").mkdir(parents=True)
(tools / "cometproc").mkdir()
(tools / "cometproc" / "README.md").write_text("# cometproc\n")
(tools / "cometproc" / "CHANGELOG.md").write_text("# changes\n")
(tools / "docs" / "USER-GUIDE.md").write_text("# my copy of the guide\n")
(tools / "sample_data").mkdir()

bundled = helpdocs.bundled_dir()
check(bundled is not None and (bundled / "docs" / "USER-GUIDE.md").is_file(), "the bundled copy has the user guide")

# the tools folder's copy wins; the others come from the bundled copy
guide = helpdocs.find_doc("docs/USER-GUIDE.md", tools)
check(guide == tools / "docs" / "USER-GUIDE.md", "a guide in the tools folder is read from there")
check(helpdocs.find_doc("README.md", tools) == bundled.parent / "README.md",
      "a guide missing there comes from the bundle (the README one level above its _tools)")
check(helpdocs.find_doc("docs\\USER-GUIDE.md", tools) == guide, "backslashes are fine")
check(helpdocs.find_doc("nope/NOPE.md", tools) is None, "a file nobody has is None")
check(helpdocs.find_doc("README.md", None) == bundled.parent / "README.md", "no tools folder: the bundle")
check(helpdocs.find_doc("ROADMAP.md", None) == bundled / "ROADMAP.md", "the roadmap is in _tools")
check(all(p != "ROADMAP-DONE.md" for _t, p in helpdocs.SUITE_DOCS), "the completed roadmap is not listed (it stays in the archive)")
# the top-level documents sit at the top of the AstroProc folder, one level above _tools
(tools.parent / "README.md").write_text("# my AstroProc folder's README\n")
check(helpdocs.find_doc("README.md", tools) == tools.parent / "README.md",
      "README.md is read from the AstroProc folder above _tools")
(tools.parent / "ROADMAP.md").write_text("# not a top-level document\n")
check(helpdocs.find_doc("ROADMAP.md", tools) == bundled / "ROADMAP.md",
      "only the top-level documents are looked for above _tools")

titles = [d.title for d in helpdocs.suite_docs(tools)]
check(titles[:3] == ["User guide", "About AstroProc (README)", "Installing AstroProc"]
      and titles.index("Tool interface spec") > titles.index("Contributing"),
      f"suite documents listed in order, the user's first and the interface spec with the contributors' ({titles})")
check(all(d.path.is_file() for d in helpdocs.suite_docs(tools)), "every listed suite document exists")

td = helpdocs.tool_docs("cometproc", tools / "cometproc")
check([d.title for d in td] == ["README", "Changelog"] and td[0].rel == "cometproc/README.md", "a tool's README and changelog")
check(helpdocs.tool_docs("x", tools / "docs") == [], "a folder with neither lists nothing")

# links
check(helpdocs.is_web_link("https://example.com/x") and helpdocs.is_web_link("mailto:a@b.c"), "web links")
check(not helpdocs.is_web_link("docs/USER-GUIDE.md") and not helpdocs.is_web_link("C:\\x\\y.md".replace("C:", "c")), "files are not web links")
check(helpdocs.split_link("a%20b.md#sec%201") == ("a b.md", "sec 1"), "path and anchor split, escapes undone")
check(helpdocs.split_link("#top") == ("", "top"), "an anchor on its own")
check(helpdocs.is_markdown(Path("A/B.MD")) and not helpdocs.is_markdown("a.png"), "markdown by suffix")

cur = tools / "docs" / "USER-GUIDE.md"
check(helpdocs.resolve_link(cur, tools, "", tools) == cur, "an empty path is the document itself")
check(helpdocs.resolve_link(cur, tools, "../cometproc/README.md", tools) == tools / "cometproc" / "README.md",
      "a link next to the document")
check(helpdocs.resolve_link(cur, tools, "../sample_data", tools) == tools / "sample_data", "a link to a folder")
check(helpdocs.resolve_link(cur, tools, "../nothing.md", tools) is None, "a dead link is None")
# from the bundled guide to a tool's README, which is not in the bundle: found under the tools folder
bg = bundled / "docs" / "USER-GUIDE.md"
check(helpdocs.resolve_link(bg, bundled, "../cometproc/README.md", tools) == tools / "cometproc" / "README.md",
      "a link from the bundled guide to a tool's README finds it in the tools folder")
check(helpdocs.resolve_link(bg, bundled, "../../../outside.md", tools) is None, "a link out of the suite is None")
# from the top-level README into _tools, and back up
top = tools.parent / "README.md"
check(helpdocs.resolve_link(top, None, "_tools/docs/USER-GUIDE.md", tools) == guide,
      "a link from the top-level README into _tools")
check(helpdocs.resolve_link(guide, tools, "../../README.md", tools) == top,
      "a link from a guide in _tools up to the top-level README")

# the repository's own suite documents all exist, and each tool's "how it works" page is listed with it
real = Path(__file__).resolve().parents[2]
for _t, rel in helpdocs.SUITE_DOCS:
    check(helpdocs.find_doc(rel, real) is not None, f"the suite document {rel} exists")
tf = Path(tempfile.mkdtemp()) / "sometool"
tf.mkdir()
for n in ("README.md", "HOW-IT-WORKS.md", "CHANGELOG.md"):
    (tf / n).write_text("# x\n")
check([d.title for d in helpdocs.tool_docs("sometool", tf)] == ["README", "How it works", "Changelog"],
      "a tool's README, how-it-works page and changelog are listed, in that order")
(tf / "HOW-IT-WORKS.md").unlink()
check([d.title for d in helpdocs.tool_docs("sometool", tf)] == ["README", "Changelog"],
      "a tool without a how-it-works page lists the other two")

print("\n%s" % ("PASSED" if not fails else "FAILED: %d" % len(fails)))
sys.exit(1 if fails else 0)
