"""Progress and result reporting: astrocore.lucky.events, with planetproc's name as the default tool. See the event types there."""
from __future__ import annotations

from . import _lucky  # noqa: F401 - checks astrocore's version first
from astrocore.lucky import events as _ev
from astrocore.lucky.events import clean, dumps, write_json  # noqa: F401

TOOL = "planetproc"


class Reporter(_ev.Reporter):
    def __init__(self, tool: str = TOOL, *args, **kw):
        super().__init__(tool, *args, **kw)
