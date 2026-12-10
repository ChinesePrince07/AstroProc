"""dev/settings_tables.py: a README's marked tables are written from a tool's info and --help, and nothing
outside the markers changes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import settings_tables as T  # noqa: E402

INFO = {"settings": [
    {"key": "general.targets", "default": ["Sun", "Solar"], "help": "folder names that hold Sun captures"},
    {"key": "general.mode", "default": "auto", "choices": ["auto", "fast"], "help": "how hard to try."},
    {"key": "stack.sigma", "default": 2.5},
    {"key": "stack.note", "default": "a|b", "help": "pipes | are escaped"},
]}

HELP = """usage: faketool file [-h] [--out DIR] [--mode {a,b}] [--keep] FILE [FILE ...]

positional arguments:
  FILE         a video file, or the images
               of one burst

options:
  -h, --help   show this help message and exit
  --out DIR    results folder
  --mode {a,b}
               the mode
  --keep       keep the work files
"""


def test_settings_table_by_section():
    t = T.settings_table(INFO)
    assert t.index("**`general`**") < t.index("**`stack`**")
    assert '| `general.targets` | `["Sun", "Solar"]` | Folder names that hold Sun captures |' in t
    assert '| `general.mode` | `"auto"` | How hard to try. Choices: `"auto"`, `"fast"`. |' in t
    assert "| `stack.sigma` | `2.5` | *(no help text)* |" in t                 # the gap shows, as #120 wants
    assert "Pipes \\| are escaped" in t


def test_options_table_with_positionals():
    t = T.options_table(HELP)
    assert "| `FILE` | A video file, or the images of one burst |" in t
    assert "| `--out DIR` | Results folder |" in t and "| `--keep` | Keep the work files |" in t
    assert "| `--mode {a,b}` | The mode |" in t                             # the choices are in the flag already
    assert "--help" not in t


def test_update_rewrites_only_between_the_markers(monkeypatch):
    monkeypatch.setattr(T, "tool_help", lambda tool, command, tools_dir=None: HELP)
    readme = ("# faketool\n\nWords stay.\n\n<!-- settings: start -->\nold table\n<!-- settings: end -->\n\n"
              "More words.\n\n<!-- options file: start -->\n<!-- options file: end -->\n")
    new = T.update(readme, "faketool", info=INFO)
    assert new.startswith("# faketool\n\nWords stay.\n\n<!-- settings: start -->\n**`general`**")
    assert "old table" not in new and "\n\nMore words.\n\n" in new
    assert "| `--keep` | Keep the work files |\n<!-- options file: end -->" in new
    assert T.update(new, "faketool", info=INFO) == new                       # a second run changes nothing


def test_the_repository_tables_are_current():
    """CI's check: every README with markers matches its tool (a README without markers isn't checked)."""
    assert T.main(["--check"]) == 0
