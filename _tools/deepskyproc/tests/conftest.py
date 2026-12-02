"""pytest: every test runs with a gear file of its own (ASTRO_GEAR), never the user's
astro_gear.json in _tools. The check scripts (unit_check.py, synthetic_check.py,
inputs_check.py, gear_check.py) set ASTRO_GEAR themselves when run directly."""
import pytest


@pytest.fixture(autouse=True)
def _no_shared_gear(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRO_GEAR", str(tmp_path / "no_astro_gear.json"))
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "no_astro_site.json"))   # nor the shared site file
