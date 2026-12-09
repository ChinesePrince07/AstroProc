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


def test_only_scripts_are_executable():
    """Git's executable bit only on what is run directly: shell scripts and files with a #! line
    (a commit from some Windows setups marks every file executable)."""
    import pytest
    try:
        out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    bad = []
    for entry in out.decode("utf-8").split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        if meta.split()[0] != "100755" or path.endswith((".sh", ".command")):
            continue
        with open(ROOT / path, "rb") as fh:
            if fh.read(2) != b"#!":
                bad.append(path)
    assert not bad, f"{len(bad)} files marked executable: " + ", ".join(bad[:10])


def test_worker_processes_start_through_astrocore():
    """A tool's worker processes start with astrocore.workers.pool(), never a plain process pool: a spawned
    worker (always on Windows) doesn't see the readers the main process set up, so a plain pool reads
    frames differently there than on Linux, where workers are forked (#91, #99). Maintainer scripts under
    a tool's tools/ folder are left out."""
    import re
    plain = re.compile(r"\bProcessPoolExecutor\s*\(|\bmultiprocessing\.Pool\s*\(|\bmp\.Pool\s*\(")
    allowed = {"_tools/astrocore/astrocore/workers.py"}
    bad = []
    for p in sorted((ROOT / "_tools").glob("*/*/**/*.py")):
        rel = p.relative_to(ROOT).as_posix()
        parts = rel.split("/")
        if rel in allowed or {"tests", ".venv", "tools"} & set(parts) or parts[1] == "dev":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if plain.search(line.split("#", 1)[0]):
                bad.append(f"{rel}:{n}: {line.strip()}")
    assert not bad, "start worker processes with astrocore.workers.pool():\n" + "\n".join(bad)
