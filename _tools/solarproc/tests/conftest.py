"""pytest: the tests never read the observing site on this computer (the shared site file)."""
import pytest


@pytest.fixture(autouse=True)
def _no_shared_site(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "no_astro_site.json"))
