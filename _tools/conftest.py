"""pytest from the tools folder (_tools): no test reads the observing site on this computer
(astro_site.json in the tools folder). Each tool's own conftest does the same for its tests."""
import os
from pathlib import Path
import tempfile

os.environ["ASTRO_SITE"] = str(Path(tempfile.gettempdir()) / "astroproc_tests_no_astro_site.json")
