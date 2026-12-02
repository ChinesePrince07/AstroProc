"""The AstroGUI -> AstroProc rename: the old data folder is copied over once, never overwritten."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrogui.core import paths  # noqa: E402

fails = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


root = Path(tempfile.mkdtemp(prefix="rename_check_"))
old, new = root / "AstroGUI", root / "AstroProc"
(old / "profiles" / "fakeproc").mkdir(parents=True)
(old / "settings.json").write_text('{"python": "x"}')
(old / "profiles" / "fakeproc" / "Mine.json").write_text('{"a": 1}')

check(paths.migrate_old_data(new, old) is True, "first start copies the old folder")
check((new / "settings.json").read_text() == '{"python": "x"}', "settings carried over")
check((new / "profiles" / "fakeproc" / "Mine.json").is_file(), "profiles carried over")
check((old / "settings.json").is_file(), "old folder left untouched")

(new / "settings.json").write_text('{"python": "changed"}')
check(paths.migrate_old_data(new, old) is False, "second start copies nothing")
check((new / "settings.json").read_text() == '{"python": "changed"}', "new settings never overwritten")

check(paths.migrate_old_data(root / "Fresh", root / "Missing") is False, "no old folder: nothing to do")

# app_dir(): the real path logic, through a fake home
home = Path(tempfile.mkdtemp(prefix="rename_home_"))
for v in ("ASTROPROC_HOME", "ASTROGUI_HOME"):
    os.environ.pop(v, None)
os.environ["APPDATA"] = str(home)
os.environ["HOME"] = str(home)
(home / "AstroGUI").mkdir()
(home / "AstroGUI" / "queue.json").write_text("[]")
paths.IS_WINDOWS = True
check(paths.app_dir() == home / "AstroProc" and (home / "AstroProc" / "queue.json").is_file(),
      "app_dir() migrates from %APPDATA%\\AstroGUI to AstroProc")

# overrides: new name wins, old name still works, and neither migrates
os.environ["ASTROGUI_HOME"] = str(root / "viaold")
check(paths.app_dir() == root / "viaold", "ASTROGUI_HOME still honoured")
os.environ["ASTROPROC_HOME"] = str(root / "vianew")
check(paths.app_dir() == root / "vianew", "ASTROPROC_HOME wins")

print("\n%s" % ("PASSED" if not fails else "FAILED: %d" % len(fails)))
sys.exit(1 if fails else 0)
