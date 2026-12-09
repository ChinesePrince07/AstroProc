"""Bright HDR preparation values stay finite in Moon-fit retry work arrays."""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import hdr  # noqa: E402


def main() -> None:
    image = np.full((128, 128), 70_000, dtype=np.float32)
    mask = np.zeros(image.shape, dtype=bool)
    original_load = hdr.load_calibrated
    original_fit = hdr.fit_moon_checked
    hdr.load_calibrated = lambda *args, **kwargs: (image, (mask, mask), {"cfa": [[0, 1], [3, 2]]})
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            failed = hdr._prepare(("synthetic", "synthetic.dng", 100, 1.0, ".", 2, 5.0))
        assert not any("overflow" in str(w.message).lower() for w in caught), caught
        assert not failed["moon"]["ok"]                       # flat scene has no Moon limb
        wl, valid, wl_m, valid_m = failed["work"]
        assert wl.dtype == np.float32 and wl_m.dtype == np.float32
        assert np.isfinite(wl).all() and np.isfinite(wl_m).all()
        assert np.isfinite(wl_m.astype(np.float32)).all()       # input passed to the retry
        assert valid.any() and valid_m.any()

        hdr.fit_moon_checked = lambda *args, **kwargs: {"ok": True, "cx": 16.0, "cy": 16.0, "r": 5.0}
        successful = hdr._prepare(("synthetic", "synthetic.dng", 100, 1.0, ".", 2, 5.0))
        assert successful["moon"]["ok"]
        assert successful["work"] is None                       # no retry images retained
    finally:
        hdr.load_calibrated = original_load
        hdr.fit_moon_checked = original_fit
    print("eclipseproc regression: bright HDR values stay finite in the float32 retry work arrays")


if __name__ == "__main__":
    main()
