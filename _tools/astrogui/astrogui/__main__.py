import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from astrogui.ui.app import main
    sys.exit(main())
