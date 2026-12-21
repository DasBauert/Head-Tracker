"""1 ms system timer on Windows while cameras are running.

Windows' default timer resolution (~15.6 ms) limits pseyepy's USB wait cycles
to a coarse grid (~64 Hz), even when frames are ready faster.
timeBeginPeriod(1) requests 1 ms. Reference counted so that nested users do
not reset the timer for each other.
"""

import sys
import threading

_lock = threading.Lock()
_users = 0


def _winmm():
    import ctypes

    return ctypes.WinDLL("winmm")


def acquire() -> None:
    global _users
    with _lock:
        if _users == 0 and sys.platform == "win32":
            _winmm().timeBeginPeriod(1)
        _users += 1


def release() -> None:
    global _users
    with _lock:
        if _users == 0:
            return
        _users -= 1
        if _users == 0 and sys.platform == "win32":
            _winmm().timeEndPeriod(1)
