"""render.load_npz: reads every array and leaves the file closed (Windows can then delete it)."""
import numpy as np

from astrocore.render import load_npz


def test_load_npz_reads_all_and_closes(tmp_path):
    p = tmp_path / "maps.npz"
    np.savez_compressed(p, coverage=np.ones((3, 4), np.float32), depth=np.arange(5))
    m = load_npz(p)
    assert sorted(m.files) == ["coverage", "depth"] and "coverage" in m.files
    assert m["coverage"].shape == (3, 4) and int(m["depth"][-1]) == 4
    p.unlink()                      # fails on Windows if the file were still open
    assert not p.exists() and m["depth"].sum() == 10
