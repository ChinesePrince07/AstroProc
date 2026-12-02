"""planetproc's scan skips every folder whose name starts with "_": the Hubble OPAL maps in
<library>/_reference/opal/<planet> were catalogued as burst captures (one failed "object too large")."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import catalog, config  # noqa: E402


def _pngs(folder: Path, n: int = 9, size=(60, 90)):
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        cv2.imwrite(str(folder / f"img_{i:03d}.png"), np.full((*size, 3), 90 + i, np.uint8))


def test_skip_dir_underscore_prefix():
    for name in ("_reference", "_processed", "_tools", "_plans"):
        assert catalog._skip_dir(name, [])
    assert not catalog._skip_dir("Jupiter", [])
    assert catalog._skip_dir("pipp_x", ["pipp_*"])


def test_scan_ignores_reference_folder(tmp_path):
    _pngs(tmp_path / "_reference" / "opal" / "jupiter")
    _pngs(tmp_path / "_reference" / "opal" / "saturn")
    _pngs(tmp_path / "Jupiter" / "2026-01-01")
    cfg = config.load_config(None, {"general": {"root": str(tmp_path)}})
    cat = catalog.scan(cfg, log=lambda *a, **k: None)
    ids = [c["id"] for c in cat["captures"]]
    assert ids, "the real Jupiter burst should be catalogued"
    assert all(not i.startswith("_reference") for i in ids), ids
    assert all("_reference" not in str(x["file"]) for x in cat["ignored"])


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
