"""Worker processes for a tool's parallel work.

A worker that starts fresh (always on Windows, where processes are spawned) doesn't see anything
the main process set up after import, such as a test's stand-in readers. pool() runs the same
set-up in every worker, whichever way the operating system starts them, so a stage behaves the same
on Linux, macOS and Windows. The reader set-ups the main process ran (astrocore.readers.install,
noted in frames.installers()) are always run first, so FITS, JPEG/TIFF/PNG and video frames are
read in a worker just as in the main process.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor


def pool(max_workers: int | None = None, initializer=None, initargs: tuple = (),
         setup: tuple = ()) -> ProcessPoolExecutor:
    """A process pool whose workers first call each function in `setup` (module-level functions,
    no arguments: a tool's test-reader hook, say), then `initializer(*initargs)` if given. The
    reader set-ups noted in frames.installers() run before `setup`."""
    from . import frames as _frames
    setup = _frames.installers() + tuple(fn for fn in setup if fn not in _frames.installers())
    return ProcessPoolExecutor(max_workers=max_workers, initializer=_init,
                               initargs=(setup, initializer, initargs))


def _init(setup: tuple = (), initializer=None, initargs: tuple = ()) -> None:
    for fn in setup:
        fn()
    if initializer is not None:
        initializer(*initargs)
