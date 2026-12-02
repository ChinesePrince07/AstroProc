"""Progress and result reporting: astrocore.lucky.events (the shared astro-pipeline event format; see
astro-pipeline-interface.md and the event types there), with lunarproc's name as the default tool.
No heavy imports (used by `info`).
"""
from __future__ import annotations

from astrocore.lucky import events as _ev
from astrocore.lucky.events import clean, dumps, write_json  # noqa: F401 - re-exported for lunarproc's modules

TOOL = "lunarproc"


class Reporter(_ev.Reporter):
    def __init__(self, tool: str = TOOL, *args, **kw):
        super().__init__(tool, *args, **kw)
