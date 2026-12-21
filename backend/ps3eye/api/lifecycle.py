"""End the backend cleanly when the desktop app goes away.

The app starts the backend with stdin as a pipe (serve --watch-stdin). It
closes that pipe to stop the backend; if the app dies without doing so, the
operating system closes it. Either way stdin reaches end-of-file, and the
backend then stops the running session (log file closed, cameras released) and
shuts the server down - instead of being killed mid-write, or lingering as an
orphan that keeps holding the cameras.
"""

import logging
import threading
from typing import BinaryIO, Callable

log = logging.getLogger(__name__)


def _wait_for_eof(stream: BinaryIO) -> None:
    while True:
        try:
            chunk = stream.read(1024)
        except (OSError, ValueError):  # pipe broken or closed - same meaning
            return
        if not chunk:
            return


def watch_stdin(stream: BinaryIO, on_eof: Callable[[], None]) -> threading.Thread:
    """Calls on_eof (in a background thread) as soon as stream reaches end-of-file."""

    def run():
        _wait_for_eof(stream)
        log.info("stdin closed - the app is gone, shutting down")
        on_eof()

    thread = threading.Thread(target=run, name="watch-stdin", daemon=True)
    thread.start()
    return thread


def graceful_shutdown(state, server) -> None:
    """Stop the session first: that also ends the camera streams, which the
    server would otherwise wait for (they never finish on their own)."""
    try:
        state.sessions.shutdown()
        state.udp_monitor.stop()
    finally:
        server.should_exit = True
