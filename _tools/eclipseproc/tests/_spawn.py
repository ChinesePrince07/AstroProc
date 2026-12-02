"""Stand-in raw readers that reach every worker process, on every system.

The tests replace eclipseproc's raw readers (`frames.read_mosaic`, `read_exif`,
`load_superpixel`) with stand-ins that draw synthetic frames. Worker processes that start fresh
(the only kind on Windows, "spawn") don't see a replacement made in the test's own process, so
after swapping them a test calls share(): the stand-ins, and the module state they read (the
tables of frames), are pickled to a file named by ECLIPSEPROC_TEST_READERS, and
`eclipseproc.frames` installs them in every process that imports it.

The tests start fresh workers on every system (`start_method()`), so Linux and GitHub check the
Windows way too; ECLIPSEPROC_TEST_START=fork brings back the old way.
"""
from __future__ import annotations

import atexit
import multiprocessing as mp
import os
import pickle
import shutil
import sys
import tempfile
import zlib
from pathlib import Path

ENV = "ECLIPSEPROC_TEST_READERS"
_DIR: Path | None = None
_N = 0


def start_method() -> str:
    """Workers start fresh ("spawn") unless ECLIPSEPROC_TEST_START says otherwise."""
    m = os.environ.get("ECLIPSEPROC_TEST_START", "spawn")
    mp.set_start_method(m, force=True)
    return m


def seed_of(name: str, mod: int = 2 ** 31) -> int:
    """A noise seed from a file name, the same in every process (unlike hash())."""
    return zlib.crc32(name.encode()) % mod


def share(*state: tuple[object, str]) -> Path:
    """Make the readers now in eclipseproc.frames, and the given (module, attribute) values they
    read, reach every worker process started from now on. Call it again after changing either."""
    global _DIR, _N
    from eclipseproc import frames as F
    if _DIR is None:
        _DIR = Path(tempfile.mkdtemp(prefix="eclipseproc_test_readers_"))
        atexit.register(shutil.rmtree, _DIR, True)
    readers = {n: getattr(F, n) for n in ("read_mosaic", "read_exif", "load_superpixel")}
    st = []
    for mod, attr in state:
        name = mod.__name__ if hasattr(mod, "__name__") else str(mod)
        st.append((name, attr, getattr(sys.modules[name], attr)))
    _N += 1
    path = _DIR / f"readers_{_N}.pkl"
    with open(path, "wb") as fh:
        pickle.dump({"readers": readers, "state": st}, fh, protocol=pickle.HIGHEST_PROTOCOL)
    os.environ[ENV] = str(path)
    return path
