"""Worker processes for the stages' parallel work: astrocore's pool, with eclipseproc's test-reader
hook run in every worker (the tests' stand-in raw readers; nothing happens outside the tests)."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

from astrocore import workers as _workers


def pool(max_workers: int | None = None, initializer=None, initargs: tuple = ()) -> ProcessPoolExecutor:
    """A process pool whose workers are ready for eclipseproc's work (see astrocore.workers)."""
    return _workers.pool(max_workers, initializer, initargs, setup=(_install_test_readers,))


def _install_test_readers() -> None:
    from . import frames
    frames._install_test_readers()
