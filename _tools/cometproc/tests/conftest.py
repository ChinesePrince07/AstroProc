"""Tests use the gear in their settings, never a real shared gear file on this computer."""
import pytest


@pytest.fixture(autouse=True)
def _no_shared_gear(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRO_GEAR", str(tmp_path / "no_astro_gear.json"))
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "no_astro_site.json"))   # nor the shared site file
