"""Tests use the gear they write themselves, never a real shared gear file on this computer, and
never the internet (JPL Horizons)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _no_shared_gear(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRO_GEAR", str(tmp_path / "no_astro_gear.json"))
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "no_astro_site.json"))   # nor the shared site file
    monkeypatch.setenv("PLANETPROC_OFFLINE", "1")
