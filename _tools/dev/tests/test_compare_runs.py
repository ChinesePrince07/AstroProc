"""The comparison tool's rules: what it takes out, what it must still catch."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_runs as C  # noqa: E402

NOW = dt.datetime(2026, 11, 28, 18, 0, tzinfo=dt.timezone.utc)


def norm(root="/x/lib", versions=False):
    return C.Norm({root: "<library>"}, versions, now=NOW)


def test_paths_stamps_and_the_runs_own_times_are_taken_out():
    n = norm()
    s = n.text(r"/x/lib/_processed/Sun/2026-05-01/sun_1400_processed-20261128-1305_v0.2.3 at 2026-11-28T13:05:09")
    assert s == "<library>/_processed/Sun/2026-05-01/sun_1400_processed-<stamp> at <now>"
    w = C.Norm({r"D:\Astro": "<library>"}, False, now=NOW)
    assert w.text(r"D:\Astro\_processed and D:/Astro/x and D:\\Astro\\y") == \
        r"<library>\_processed and <library>/x and <library>\\y"


def test_data_dates_and_numbers_stay():
    n = norm()
    assert n.text("frames from 2024-04-08T18:20:00Z") == "frames from 2024-04-08T18:20:00Z"
    assert n.value({"night": "2026-01-15", "exposure_s": 120.0}) == {"night": "2026-01-15", "exposure_s": 120.0}


def test_volatile_and_version_keys():
    n = norm()
    v = n.value({"elapsed_s": 3.2, "extract_s": 0.1, "version": "0.9.28", "frames": 80})
    assert v == {"elapsed_s": "<volatile>", "extract_s": "<volatile>", "version": "<volatile>", "frames": 80}
    assert norm(versions=True).value({"version": "0.9.28"}) == {"version": "0.9.28"}


def test_events_leave_out_progress_and_step_times():
    a = "\n".join(json.dumps(e) for e in [{"event": "progress", "done": 0, "total": 48},
                                          {"event": "info", "message": "8 frames (2 s); done in 1s"}])
    b = "\n".join(json.dumps(e) for e in [{"event": "progress", "done": 25, "total": 40},
                                          {"event": "info", "message": "8 frames (3 s); done in 2s"}])
    assert not C.compare_streams("events", a, b, norm(), norm())["differ"]
    c = json.dumps({"event": "info", "message": "9 frames (3 s); done in 2s"})
    assert C.compare_streams("events", a, c, norm(), norm())["differ"]


def _tree(root: Path, img, meta):
    run = root / "_processed" / "M 1" / "2026-01-15_processed-20261128-1200_v1.0.0"
    run.mkdir(parents=True)
    np.save(run / "stack.npy", img)
    (run / "report.json").write_text(json.dumps(meta))
    (run / "log.txt").write_text("took 12 s\n")


def test_trees_pair_by_name_and_compare_exactly(tmp_path):
    img = np.arange(64, dtype=np.float32).reshape(8, 8)
    _tree(tmp_path / "a", img, {"frames": 8, "elapsed_s": 1.0, "out": str(tmp_path / "a")})
    _tree(tmp_path / "b", img.copy(), {"frames": 8, "elapsed_s": 9.0, "out": str(tmp_path / "b")})
    na, nb = C.Norm({str(tmp_path / "a"): "<r>"}, False), C.Norm({str(tmp_path / "b"): "<r>"}, False)
    r = C.compare_trees(tmp_path / "a", tmp_path / "b", na, nb)
    assert len(r["identical"]) == 2 and not r["differ"] and not r["only_old"] and not r["only_new"]


@pytest.mark.parametrize("change", ["pixel", "data_key"])
def test_trees_catch_a_change(tmp_path, change):
    img = np.arange(64, dtype=np.float32).reshape(8, 8)
    other = img.copy()
    meta_b = {"frames": 8}
    if change == "pixel":
        other[3, 3] = np.nextafter(other[3, 3], np.float32(1e9))   # the smallest possible change
    else:
        meta_b = {"frames": 9}
    _tree(tmp_path / "a", img, {"frames": 8})
    _tree(tmp_path / "b", other, meta_b)
    n = C.Norm({}, False)
    r = C.compare_trees(tmp_path / "a", tmp_path / "b", n, n)
    assert len(r["differ"]) == 1


def test_images_compare_pixels(tmp_path):
    cv2 = pytest.importorskip("cv2")
    a = np.zeros((10, 10, 3), np.uint16)
    cv2.imwrite(str(tmp_path / "a.tif"), a)
    b = a.copy()
    b[0, 0, 0] = 1
    cv2.imwrite(str(tmp_path / "b.tif"), b)
    n = C.Norm({}, False)
    ok, how = C.same(*C.normalise(tmp_path / "a.tif", n), *C.normalise(tmp_path / "b.tif", n))
    assert not ok and "1 of 300" in how
    ok, _ = C.same(*C.normalise(tmp_path / "a.tif", n), *C.normalise(tmp_path / "a.tif", n))
    assert ok


def test_online_caches_are_not_compared(tmp_path):
    for side, text in (("a", "asked at 10:00"), ("b", "asked at 11:00")):
        d = tmp_path / side / "_calibration" / "planetproc" / "horizons"
        d.mkdir(parents=True)
        (d / "q.json").write_text(json.dumps({"result": text}))
    n = C.Norm({}, False)
    r = C.compare_trees(tmp_path / "a", tmp_path / "b", n, n)
    assert not r["differ"] and not r["identical"]


def test_cache_keys_in_file_names_are_taken_out():
    n = norm()
    assert n.text("/x/lib/_calibration/masters/bias_Iso-1600_32da78983240.npy") == \
        "<library>/_calibration/masters/bias_Iso-1600_<key>.npy"
    assert n.text("flat_night_2026-01-15_flat_ISO100_0p5s_06ee60d5c0ac_mask.npy").endswith("_<key>_mask.npy")
    assert n.text("frame_0123456789ab.cr2") == "frame_0123456789ab.cr2"      # only cache files


def _two_runs(root: Path, first: dict, second: dict):
    """Two runs of one capture whose stamps are the same once taken out, written in either order."""
    for stamp, meta in (("20261128-1800", first), ("20261128-1801", second)):
        d = root / f"cap_processed-{stamp}_v1.0.0"
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps(meta))


def test_same_stamp_runs_paired_by_content(tmp_path):
    _two_runs(tmp_path / "a", {"frames": 8}, {"frames": 9})
    _two_runs(tmp_path / "b", {"frames": 9}, {"frames": 8})      # the other way round
    n = C.Norm({}, False)
    r = C.compare_trees(tmp_path / "a", tmp_path / "b", n, n)
    assert len(r["identical"]) == 2 and not r["differ"]


def test_same_stamp_runs_still_catch_a_change(tmp_path):
    _two_runs(tmp_path / "a", {"frames": 8}, {"frames": 9})
    _two_runs(tmp_path / "b", {"frames": 9}, {"frames": 7})
    n = C.Norm({}, False)
    r = C.compare_trees(tmp_path / "a", tmp_path / "b", n, n)
    assert len(r["differ"]) >= 1


def test_astap_comments_and_online_errors_are_not_differences(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, when, why in ((a, "0.1", "no Gaia stars in the answer"), (b, "0.2", "IncompleteRead(0 bytes read)")):
        d.mkdir()
        (d / "x.wcs").write_text(f"CRVAL1  =  10.68\nCOMMENT 7 Solved in {when} sec.\nCOMMENT cmd \"{d}\"\n")
        (d / "r.json").write_text(json.dumps({"error": f"vizier.cds.unistra.fr: timed out; vizier.cfa.harvard.edu: {why}"}))
    n = C.Norm({}, False)
    r = C.compare_trees(a, b, n, n)
    assert len(r["identical"]) == 2 and not r["differ"]
    (b / "x.wcs").write_text("CRVAL1  =  10.70\nCOMMENT 7 Solved in 0.2 sec.\n")      # the solution itself changed
    assert C.compare_trees(a, b, n, n)["differ"]


def test_plan_folders_pair_across_versions(tmp_path):
    """astroplan's plan folders (plan-<night>_<stamp>_v<version>) pair up across versions."""
    a, b = tmp_path / "a", tmp_path / "b"
    for d, v in ((a, "0.11.0"), (b, "1.0.0")):
        f = d / "_plans" / "M 42" / f"plan-2026-12-10_20261203-1709_v{v}"
        f.mkdir(parents=True)
        (f / "plan.csv").write_text("night,alt\n2026-12-10,61.2\n")
    n = C.Norm({}, False)
    r = C.compare_trees(a, b, n, n)
    assert len(r["identical"]) == 1 and not r["only_old"] and not r["only_new"]
    assert "plan-2026-12-10-<stamp>" in C.Norm({}, False).text("plan-2026-12-10_20261203-1709_v1.0.0")
