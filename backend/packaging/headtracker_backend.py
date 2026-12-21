"""Entry point of the bundled backend (PyInstaller): the same CLI as `python -m ps3eye`."""

import multiprocessing
import sys

from ps3eye.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # pseyepy imports multiprocessing; spawned children must not rerun the CLI
    sys.exit(main())
