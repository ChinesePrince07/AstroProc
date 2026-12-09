"""Every tool finds astrocore with the same `_find_astrocore` (it can't import it from astrocore,
which it is looking for), and checks astrocore's version through `astrocore.require`."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

import astrocore

ROOT = Path(__file__).resolve().parents[2]
TOOLS = sorted(p.parent.parent.name for p in ROOT.glob("*/*/__init__.py")
               if p.parent.name == p.parent.parent.name and "_find_astrocore" in p.read_text(encoding="utf-8"))


def _source(tool: str) -> str:
    src = (ROOT / tool / tool / "__init__.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.FunctionDef) and node.name == "_find_astrocore":
            return ast.get_source_segment(src, node)
    raise AssertionError(f"{tool} has no _find_astrocore")


def test_every_tool_has_the_same_find_astrocore():
    assert len(TOOLS) >= 7, TOOLS
    first = _source(TOOLS[0])
    for tool in TOOLS[1:]:
        assert _source(tool) == first, f"{tool}'s _find_astrocore differs from {TOOLS[0]}'s: copy it over"


def test_require():
    astrocore.require("tool", "0.1")
    astrocore.require("tool", astrocore.__version__)
    with pytest.raises(ImportError, match="tool needs astrocore 99.0 or newer"):
        astrocore.require("tool", "99.0")


@pytest.mark.parametrize(("installed", "minimum", "accepted"), [
    ("1.1.0", "1.1.1", False),
    ("1.1.1", "1.1.2", False),
    ("1.1.1", "1.1", True),
    ("1.1", "1.1.0", True),
    ("1.1", "1.1.1", False),
    ("1.2.0", "1.1.9", True),
    ("1.1.9", "1.1.10", False),
    ("1.1.10", "1.1.9", True),
    ("2.0.0", "1.9.9", True),
    ("1.9.9", "2.0.0", False),
    ("1.1.1", "1.1.1", True),
    ("1.0.0", "1.0", True),
])
def test_require_compares_major_minor_and_patch(monkeypatch, installed, minimum, accepted):
    monkeypatch.setattr(astrocore, "__version__", installed)
    if accepted:
        astrocore.require("tool", minimum)
    else:
        with pytest.raises(ImportError) as caught:
            astrocore.require("tool", minimum)
        message = str(caught.value)
        assert f"tool needs astrocore {minimum} or newer (found {installed} in " in message
        assert "ASTROCORE_PATH" in message
