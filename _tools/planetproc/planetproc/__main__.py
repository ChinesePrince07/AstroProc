import multiprocessing

from .cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()   # needed once this is frozen into an .exe (worker processes)
    raise SystemExit(main())
