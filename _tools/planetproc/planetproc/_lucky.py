"""planetproc's stacker lives in astrocore.lucky (with its events and run folders): fail with what to do
when astrocore is missing or too old."""
from __future__ import annotations

try:
    import astrocore
    import astrocore.lucky  # noqa: F401
except ImportError as e:
    raise ImportError("planetproc needs astrocore for its stacker: keep the astrocore folder next to "
                      "planetproc in _tools (or set ASTROCORE_PATH)") from e
astrocore.require("planetproc", "1.1")
