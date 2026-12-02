"""Worker processes for a tool's parallel work.

A worker that starts fresh (always on Windows, where processes are spawned) doesn't see anything
the main process set up after import, such as a test's stand-in readers. pool() runs the same
set-up in every worker, whichever way the operating system starts them, so a stage behaves the same
on Linux, macOS and Windows.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor


def pool(max_workers: int | None = None, initializer=None, initargs: tuple = (),
         setup: tuple = ()) -> ProcessPoolExecutor:
    """A process pool whose workers first call each function in `setup` (module-level functions,
    no arguments: a tool's test-reader hook, say), then `initializer(*initargs)` if given."""
    return ProcessPoolExecutor(max_workers=max_workers, initializer=_init,
                               initargs=(tuple(setup), initializer, initargs))


def _init(setup: tuple = (), initializer=None, initargs: tuple = ()) -> None:
    for fn in setup:
        fn()
    if initializer is not None:
        initializer(*initargs)
