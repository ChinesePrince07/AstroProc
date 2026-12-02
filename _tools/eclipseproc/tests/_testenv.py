"""Imported first by every test script: the tests never use the shared gear file on this computer
(_tools\\astro_gear.json). ASTRO_GEAR points at a file that does not exist, so a run behaves as
with no gear file; gear_check.py writes its own and points ASTRO_GEAR at that."""
import os
from pathlib import Path

NO_GEAR = Path(__file__).resolve().parent / "data" / "no_astro_gear.json"
os.environ["ASTRO_GEAR"] = str(NO_GEAR)
os.environ["ASTRO_SITE"] = str(NO_GEAR.with_name("no_astro_site.json"))   # nor the shared site file
