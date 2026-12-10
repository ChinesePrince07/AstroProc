"""Every tool's pyproject.toml lists what its requirements.txt installs, and its astrocore minimum
is the one its code asks for (astrocore.require), so a pip install of a tool gets what setup gives."""
import ast
import re
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
WITH_PYPROJECT = sorted(p.parent.name for p in TOOLS.glob("*/pyproject.toml"))


def _requirements(tool: str) -> list[str]:
    out = []
    for line in (TOOLS / tool / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            out.append(line.replace('"', "'"))
    return out


def _required_astrocore(tool: str) -> str | None:
    """The highest minimum any require() call in the tool's package asks for (a file may ask for less)."""
    found = []
    for f in sorted((TOOLS / tool / tool).glob("*.py")):
        for m in re.finditer(r'require\("' + tool + r'", "([\d.]+)"\)', f.read_text(encoding="utf-8")):
            found.append(m.group(1))
    return max(found, key=lambda v: [int(p) for p in v.split(".")]) if found else None


def test_every_tool_has_a_pyproject():
    tools = sorted(p.parent.name for p in TOOLS.glob("*/requirements.txt"))
    assert WITH_PYPROJECT == tools


@pytest.mark.parametrize("tool", WITH_PYPROJECT)
def test_dependencies_match_requirements(tool):
    text = (TOOLS / tool / "pyproject.toml").read_text(encoding="utf-8")
    deps = ast.literal_eval(re.search(r"^dependencies = (\[.*?\])", text, re.S | re.M).group(1))  # (no tomllib on 3.10)
    others = [d.replace('"', "'") for d in deps if not d.startswith("astrocore")]
    assert others == _requirements(tool)
    need = _required_astrocore(tool)
    core = [d for d in deps if d.startswith("astrocore")]
    assert core == ([f"astrocore>={need}"] if need else [])
