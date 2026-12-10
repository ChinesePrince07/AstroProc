"""dev/docs_audit.py, the documentation audit's automated part, on a small made-up repository with known answers."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import docs_audit as A  # noqa: E402

README = """# faketool

Run it with `--alpha` or `--beta`, or `--help`. Change a setting with `--set stack.keep=0.5`, and
`stack.noise_gain` is in the report.
`general.old_key` is ignored, with a warning. Results: `plan.txt`.

Stacking (since 0.9.4; was 90) keeps the best frames (before 1.2 it kept all).
On a real night the M42 telescope stack came out sharp (my telescope, the 2023 data).
No capture history here: this line is about the rule.

Reads `frames.csv`, writes `result.json`, and needs `nowhere.py`.

```
faketool run (a code block's (parentheses) don't count)
```
"""


def make_repo(tmp_path: Path) -> Path:
    tools = tmp_path / "_tools"
    pkg = tools / "faketool" / "faketool"
    pkg.mkdir(parents=True)
    (pkg / "__main__.py").write_text("")
    (pkg / "cli.py").write_text('ap.add_argument("--alpha", "-a")\nOUT, PLAN = "result.json", "plan.txt"\n')
    (tools / "faketool" / "README.md").write_text(README)
    (tools / "faketool" / "frames.csv").write_text("")
    (tools / "astrocore" / "astrocore").mkdir(parents=True)
    (tools / "astrocore" / "astrocore" / "clitools.py").write_text('p.add_argument("--json")\np.add_argument("--set")\n')
    (tmp_path / "README.md").write_text("# The suite\n\nPlain words (one aside).\n")
    return tmp_path


def test_flags_against_the_code(tmp_path):
    repo = make_repo(tmp_path)
    r = A.audit(repo / "_tools", repo, with_info=False)
    assert r["tools"]["faketool"]["unknown_flags"] == ["--beta"]          # --alpha is defined, --help always is
    assert any("unknown flag --beta" in p for p in r["problems"])


def test_keys_against_the_settings():
    keys = A.doc_keys(README, {"stack", "general", "plan"})
    assert keys == {"stack.keep", "stack.noise_gain"}                      # not the retired key, not plan.txt
    settings = {"stack.keep"}
    assert sorted(k for k in keys if k not in settings) == ["stack.noise_gain"]


def test_capture_history_and_version_history():
    hits = [line for _, line in A.capture_lines(README)]
    assert len(hits) == 1 and hits[0].startswith("On a real night")       # the rule's own line is not a hit
    m = A.measure(README)
    assert m["version_history_lines"] == [7]                               # one line, two kinds of history
    assert m["long_sentences"] == 0


def test_parentheses_leave_code_out():
    m = A.measure("Words (one) and `code (two)` here.\n\n```\nx (three)\n```\n")
    assert m["parentheses_per_1000_words"] == round(1000 * 1 / m["words"], 1)


def test_missing_files(tmp_path):
    repo = make_repo(tmp_path)
    r = A.audit(repo / "_tools", repo, with_info=False)
    # frames.csv is a file, result.json is named in the code (a run writes it), nowhere.py is neither
    assert r["docs"]["_tools/faketool/README.md"]["missing_files"] == ["nowhere.py"]


def test_each_tool_runs_from_its_own_venv(tmp_path):
    tools = make_repo(tmp_path) / "_tools"
    assert A.tool_python("faketool", tools) == sys.executable                  # no .venv: this Python
    exe = tools / "faketool" / ".venv" / "Scripts" / "python.exe"              # Windows' layout
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert A.tool_python("faketool", tools) == str(exe)


def test_info_that_does_not_run_is_a_problem(tmp_path):
    repo = make_repo(tmp_path)                                                 # faketool's __main__ prints nothing
    r = A.audit(repo / "_tools", repo, with_info=True)
    assert any("faketool: `python -m faketool info` didn't run" in p for p in r["problems"])


def test_list_items_and_table_rows_end_sentences():
    item = " ".join(["word"] * 25)
    text = f"Intro:\n\n- {item}\n- {item}\n\n| {item} |\n| {item} |\n"
    assert A.measure(text)["long_sentences"] == 0                              # no item is 40 words
    assert A.measure(" ".join(["word"] * 45) + ".")["long_sentences"] == 1


def test_link_targets_are_not_parentheses():
    """A Markdown link's (target) is not a parenthesis in the prose: only the one around "see" counts."""
    m = A.measure("See the [guide](docs/GUIDE.md) and ![a picture](img/a.jpg) (see [this](x.md)).\n")
    assert m["parentheses_per_1000_words"] == round(1000 * 1 / m["words"], 1)


def test_citations_match_their_references():
    """A page with a References section: every marker has an entry, every entry is cited, both in order."""
    good = "A claim [1] and another [2], and the first again [1]. A [link](x.md) and `code [9]`.\n\n" \
           "## References\n\n1. One.\n2. Two.\n"
    assert A.citation_problems(good) == []
    assert A.citation_problems("No references here [4].\n") == []                  # not checked
    bad = "Late [2] then early [1] and [5].\n\n## References\n\n1. One.\n2. Two.\n3. Three.\n"
    probs = A.citation_problems(bad)
    assert "marker [5] has no reference" in probs and "reference 3 is never cited" in probs
    assert any("order they are first cited" in p for p in probs)
