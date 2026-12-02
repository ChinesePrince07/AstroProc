"""Entry point script: `python planetproc_main.py ...` is `python -m planetproc ...` (and what a
PyInstaller build of planetproc would start)."""
import multiprocessing
import sys

from planetproc.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()   # worker processes (--workers) in a frozen build
    sys.exit(main())
