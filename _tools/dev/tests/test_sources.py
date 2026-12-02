r"""Every tracked Python file compiles without a SyntaxWarning (an invalid escape such as "\S" in a
docstring warns on newer Pythons, and Python 3.14+ is heading towards making it an error)."""
import subprocess
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_no_syntax_warnings():
    try:
        files = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True,
                               check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):     # not a git checkout: every .py but the venvs
        files = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*.py")
                 if not {".venv", "build", "dist", "_test_logs"} & set(p.parts)]
    assert files
    bad = []
    for f in files:
        with warnings.catch_warnings():
            warnings.simplefilter("error", SyntaxWarning)
            try:
                compile((ROOT / f).read_text(encoding="utf-8"), f, "exec")
            except SyntaxWarning as e:
                bad.append(f"{f}: {e}")
    assert not bad, "\n".join(bad)
