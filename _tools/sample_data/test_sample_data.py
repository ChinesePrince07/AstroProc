"""The sample library still builds, with the files the guide describes (a few seconds)."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

EXPECTED = [
    "Jupiter/2026-01-10/2026-01-10-0300_0_.ser",
    "Moon/2026-05-26/moon_0200.ser",
    "Moon/2026-05-26/darks/dark_4ms.ser",
    "Moon/2026-05-26/flats/flat.ser",
    "Sun/2026-05-01/sun_1400.ser",
    "Sun/2026-05-01/darks/dark_4ms.ser",
    "Sun/2026-05-01/flats/flat.ser",
    "NGC 9999 - Sample Nebula/2026-01-15/Light_007.fits",
    "NGC 9999 - Sample Nebula/2026-01-15/Darks/Dark_002.fits",
    "NGC 9999 - Sample Nebula/2026-01-15/Flats/Flat_002.fits",
    "NGC 9999 - Sample Nebula/2026-01-15/Bias/Bias_002.fits",
]


def test_sample_library_builds(tmp_path):
    lib = tmp_path / "library"
    subprocess.run([sys.executable, str(HERE / "make_sample_data.py"), "--out", str(lib)], check=True,
                   capture_output=True)
    for rel in EXPECTED:
        assert (lib / rel).is_file(), rel
    assert (tmp_path / "sample_gear.json").is_file() and (tmp_path / "sample_site.json").is_file()
    assert sum(f.stat().st_size for f in lib.rglob("*") if f.is_file()) < 15e6     # stays small
