"""Folders whose name starts with "_" (_processed, _tools, _reference, _plans...) are never scanned
for captures: the OPAL maps in <library>/_reference/opal were read as bursts of still images."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.lucky import captures  # noqa: E402


def _pngs(folder: Path, n: int = 3, size=(40, 60)):
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        cv2.imwrite(str(folder / f"img_{i:03d}.png"), np.full((*size, 3), 90 + i, np.uint8))


def test_skip_dir_underscore_prefix():
    for name in ("_reference", "_processed", "_tools", "_plans", "_Reference"):
        assert captures._skip_dir(name, [])
    assert not captures._skip_dir("Jupiter", [])
    assert not captures._skip_dir("my_reference", [])
    assert captures._skip_dir("Temp", ["temp"])  # globs still work


def test_walk_never_enters_underscore_folders(tmp_path):
    _pngs(tmp_path / "_reference" / "opal" / "jupiter")
    _pngs(tmp_path / "Jupiter" / "2026-01-01")
    seen = {p.relative_to(tmp_path).parts[0] for p, _ in captures._walk(tmp_path, []) if p != tmp_path}
    assert "_reference" not in seen and "Jupiter" in seen


def test_scan_ignores_reference_folder(tmp_path):
    _pngs(tmp_path / "_reference" / "opal" / "jupiter", n=4, size=(80, 160))
    _pngs(tmp_path / "Jupiter" / "2026-01-01", n=4)
    cat = captures.scan(tmp_path, {"Jupiter": []}, probe_frames=False)
    ids = [c["id"] for c in cat["captures"]]
    assert ids and all(not i.startswith("_reference") for i in ids), ids
    assert not any("_reference" in str(i.get("file", "")) for i in cat["ignored"])


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
