"""A warning's items: carried as a list in the JSON event, one line each in the readable output."""
import io
import json

from astrocore.events import Reporter
from astrocore.lucky.events import Reporter as LuckyReporter


def _run(cls, json_mode, **kw):
    out, err = io.StringIO(), io.StringIO()
    rep = cls("t", json_mode=json_mode, stream_human=err, stream_json=out)
    rep.warning("settings no longer used", **kw)
    return out.getvalue(), err.getvalue()


def test_items_in_the_event():
    for cls in (Reporter, LuckyReporter):
        out, _ = _run(cls, True, items=["camera.pixel_um", 3])
        ev = json.loads(out)
        assert ev["level"] == "warning" and ev["message"] == "settings no longer used"
        assert ev["items"] == ["camera.pixel_um", "3"]


def test_no_items_no_key():
    for cls in (Reporter, LuckyReporter):
        ev = json.loads(_run(cls, True)[0])
        assert "items" not in ev
        assert "items" not in json.loads(_run(cls, True, items=[])[0])


def test_items_one_line_each_when_readable():
    for cls in (Reporter, LuckyReporter):
        _, err = _run(cls, False, items=["a", "b"])
        assert err.splitlines() == ["WARNING: settings no longer used", "  - a", "  - b"]


def _events(cls, **kw):
    out = io.StringIO()
    rep = cls("t", json_mode=True, stream_human=io.StringIO(), stream_json=out, **kw)
    rep.stage_start("s", 2)
    rep.session_start("n", "/src", "/out", None)
    rep.progress(1, None, "frames")
    rep.info("  x  ")
    rep.session_done("ok", "/out")
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_each_family_keeps_its_fields():
    """One Reporter class: the frame tools' events and the lucky-imaging tools' stay as they were."""
    core = _events(Reporter)
    assert list(core[1]) == ["event", "tool", "time", "session", "stage", "source", "out", "date"]
    assert list(core[-1]) == ["event", "tool", "time", "session", "stage", "status", "out"]
    assert core[3]["message"] == "  x  " and core[2]["total"] is None
    lucky = _events(LuckyReporter)
    assert list(lucky[1]) == ["event", "tool", "time", "stage", "session", "source", "out", "date"]
    assert list(lucky[-1]) == ["event", "tool", "time", "stage", "session", "status", "out"]
    assert lucky[3]["message"] == "x"
    assert _events(LuckyReporter, quiet=True) == [] and _events(Reporter, quiet=True) == []
