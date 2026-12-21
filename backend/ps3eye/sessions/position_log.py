"""CSV log of a tracking run ("Log positions"), shared by both variants.

Every run gets its own file (paths.new_log_file), so a new start never
overwrites the previous run. Rows are written to disk at least once per second:
if the backend is killed, at most the last second is missing. Only the newest
KEEP_RUNS logs are kept.
"""

import csv
import time

from .. import paths

KEEP_RUNS = 30
FLUSH_INTERVAL_S = 1.0


class PositionLog:
    def __init__(self, variant: str, header: list[str]):
        self.path = paths.new_log_file(variant)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _prune(variant, keep=KEEP_RUNS - 1)
        self._file = open(self.path, "w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file, delimiter=";")
        self._writer.writerow(header)
        self._last_flush = time.monotonic()

    def write(self, row: list) -> None:
        self._writer.writerow(row)
        now = time.monotonic()
        if now - self._last_flush >= FLUSH_INTERVAL_S:
            self._file.flush()
            self._last_flush = now

    def close(self) -> None:
        self._file.close()


def _prune(variant: str, keep: int) -> None:
    """Delete the oldest per-run logs so that at most keep remain (the old single log file stays)."""
    runs = [p for p in paths.log_files(variant) if p.parent == paths.logs_dir(variant)]
    for old in runs[keep:]:
        try:
            old.unlink()
        except OSError:  # e.g. open in another program - try again next run
            pass
