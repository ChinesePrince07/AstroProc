"""Regression checks on small crops of real frames (half resolution, black level removed).

The crops come from real frames taken through a 1250 mm Maksutov while aiming at a comet; they show
a bright star (and a faint field star), not the comet. The detector must call them star-like, so
they are kept out of a comet stack."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import comet  # noqa: E402

DATA = Path(__file__).parent / "data"


def _load(name):
    d = np.load(DATA / f"{name}_half_crop.npz")
    return d["lum"].astype(np.float32), d["sat"]


@pytest.mark.parametrize("name", ["bright_star_1", "bright_star_2", "bright_star_3"])
def test_bright_star_is_star_like(name):
    lum, sat = _load(name)
    d = comet.detect(lum, sat=sat)
    assert d["found"] and d["star_like"], f"slope {d.get('slope')}"
    assert d["slope"] < comet.STAR_SLOPE


def test_faint_field_star_is_star_like():
    """A faint, trailed field star in a long exposure: its small halo fades like a coma, but it is
    only as wide as the seeing across its trail."""
    lum, sat = _load("faint_trailed_star")
    d = comet.detect(lum, sat=sat)
    assert d["star_like"] and d["cross"] < comet.CROSS_MIN
