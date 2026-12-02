"""Run folders: every run in its own stamped folder, the first one too."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import sessions as S  # noqa: E402

T1 = dt.datetime(2026, 11, 12, 21, 30)
T2 = dt.datetime(2026, 11, 12, 22, 5)


def _mark(folder: Path, stage: str) -> None:
    p = folder / S.STAGE_MARKERS[stage]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}")


def test_first_run_is_stamped(tmp_path):
    base = tmp_path / "M42" / "2022-02-10"
    out, source = S.plan_run_folder(base, ["inventory"], "0.12.0", now=T1)
    assert out == base.parent / "2022-02-10_processed-20261112-2130_v0.12.0" and source is None
    assert not base.exists()


def test_resume_continues_and_rerun_gets_a_new_folder(tmp_path):
    base = tmp_path / "M42" / "2022-02-10"
    first, _ = S.plan_run_folder(base, ["inventory"], "0.12.0", now=T1)
    _mark(first, "inventory")
    # resuming with a stage that hasn't run yet: same folder
    assert S.plan_run_folder(base, ["calibrate"], "0.12.0", now=T2) == (first, None)
    # running a stage again: a new stamped folder, the earlier one supplies earlier stages
    out, source = S.plan_run_folder(base, ["inventory"], "0.12.0", now=T2)
    assert out.name == "2022-02-10_processed-20261112-2205_v0.12.0" and source == first
    # same minute: -2
    _mark(out, "inventory")
    out2, _ = S.plan_run_folder(base, ["inventory"], "0.12.0", now=T2)
    assert out2.name == "2022-02-10_processed-20261112-2205-2_v0.12.0"
    # --overwrite: the newest folder
    assert S.plan_run_folder(base, ["inventory"], "0.12.0", overwrite=True)[0] == out


def test_plain_folder_from_before_counts_as_oldest(tmp_path):
    base = tmp_path / "M42" / "combined"
    _mark(base, "integrate")
    out, source = S.plan_run_folder(base, ["integrate"], "0.12.0", now=T1)
    assert out.name == "combined_processed-20261112-2130_v0.12.0" and source == base
    assert S.run_folders(base)[0] == base


def test_out_names_the_first_folder(tmp_path):
    base = tmp_path / "mine"
    assert S.plan_run_folder(base, ["inventory"], "0.12.0", stamp_first=False) == (base, None)
    _mark(base, "inventory")
    out, source = S.plan_run_folder(base, ["inventory"], "0.12.0", now=T1, stamp_first=False)
    assert out.name == "mine_processed-20261112-2130_v0.12.0" and source == base


def test_own_stage_markers(tmp_path):
    base = tmp_path / "C2020 F3 NEOWISE" / "2023-02-15"
    first, _ = S.plan_run_folder(base, ["locate"], "0.12.0", now=T1, outputs=lambda f, st: (f / "x").exists())
    first.mkdir(parents=True)
    assert S.plan_run_folder(base, ["locate"], "0.12.0", outputs=lambda f, st: (f / "x").exists())[0] == first
    (first / "x").write_text("")
    assert S.plan_run_folder(base, ["locate"], "0.12.0", now=T2,
                             outputs=lambda f, st: (f / "x").exists())[0] != first
