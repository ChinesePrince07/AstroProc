"""Worker counts and sum precision from free memory."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import resources as R  # noqa: E402


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m):
        self.msgs.append(("info", m))

    def warning(self, m):
        self.msgs.append(("warning", m))


def test_available_ram_is_sane():
    a = R.available_ram()
    assert a is None or a > 50e6


def test_plan_fits_memory(monkeypatch):
    monkeypatch.setattr(R.os, "cpu_count", lambda: 16)
    px = 18_000_000
    per = R.OVERHEAD + R.BYTES_PER_PX["stack_double"] * px          # ~2.8 GB
    assert R.plan("stack_double", px, avail=64e9) == 3                # capped
    rep = Rep()
    assert R.plan("stack_double", px, avail=2.5 * per / 0.85, reporter=rep) == 2
    assert rep.msgs and rep.msgs[0][0] == "info"
    rep = Rep()
    assert R.plan("stack_double", px, avail=0.5 * per, reporter=rep) == 1
    assert rep.msgs[0][0] == "warning"
    rep = Rep()
    assert R.plan("stack_double", px, requested=4, avail=per, reporter=rep) == 4
    assert rep.msgs[0][0] == "warning"
    assert R.plan("locate", px, avail=None) >= 1


def test_precision():
    px = 18_000_000
    assert R.sum_precision("double", px, 3, avail=1e9) == "double"
    assert R.sum_precision("auto", px, 1, avail=64e9) == "double"
    assert R.sum_precision("auto", px, 1, avail=4e9) == "single"


def test_workers_for_is_at_least_one():
    from astrocore.resources import workers_for
    assert workers_for(1000.0, 4) == 1
    assert 1 <= workers_for(0.1, 3) <= 3
