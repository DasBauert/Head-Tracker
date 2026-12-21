"""Newest camera images of a session for any number of readers (image streams).

The session writes every frame into it (only a pointer swap, no copy, no
encoding) - so watching streams do not slow down the tracking. Every stream
waits for the next frame and encodes it itself, at its own frame rate.
"""

import threading

import numpy as np


class FrameHub:
    def __init__(self):
        self._cond = threading.Condition()
        self._frames: dict[str, np.ndarray] = {}
        self._seq = 0
        self._closed = False

    def publish(self, frames: dict[str, np.ndarray]) -> None:
        with self._cond:
            self._frames = frames
            self._seq += 1
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._closed

    def latest(self) -> dict[str, np.ndarray]:
        """Newest frames without waiting (empty as long as none arrived)."""
        with self._cond:
            return dict(self._frames)

    @property
    def roles(self) -> list[str]:
        return list(self._frames)

    def wait_next(self, after_seq: int, timeout: float = 1.0) -> tuple[int, dict[str, np.ndarray]] | None:
        """Waits for a frame newer than after_seq. None on timeout/end."""
        with self._cond:
            if not self._cond.wait_for(lambda: self._seq > after_seq or self._closed, timeout):
                return None
            if self._closed:
                return None
            return self._seq, self._frames
