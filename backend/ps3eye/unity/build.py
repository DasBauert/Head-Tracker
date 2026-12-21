"""Sets up the scene of a closed Unity project in batch mode (one job at a time).

Unity imports and compiles the exported scripts first, then runs the editor
script HeadTracking.EditorTools.HeadTrackingSceneBuilder.BuildFromCommandLine.
That takes a while (minutes on the first run), so it runs in a thread and the
UI polls the status.
"""

from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import paths

METHOD = "HeadTracking.EditorTools.HeadTrackingSceneBuilder.BuildFromCommandLine"
TIMEOUT_S = 15 * 60


@dataclass
class BuildStatus:
    state: str = "idle"  # idle | running | succeeded | failed
    project: str | None = None
    started: float | None = None
    finished: float | None = None
    message: str | None = None
    log_file: str | None = None
    errors: list[str] = field(default_factory=list)


def command(editor: Path, project: Path, log_file: Path) -> list[str]:
    return [str(editor), "-batchmode", "-quit", "-projectPath", str(project),
            "-executeMethod", METHOD, "-logFile", str(log_file)]


def log_errors(text: str, limit: int = 8) -> list[str]:
    """Compiler errors and exceptions from a Unity log."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if "error CS" in line or "Exception:" in line or line.startswith("[HeadTracking] ERROR"):
            if line not in out:
                out.append(line)
        if len(out) >= limit:
            break
    return out


class UnityBuilder:
    def __init__(self, runner=subprocess.run):
        self._runner = runner
        self._lock = threading.Lock()
        self._status = BuildStatus()

    @property
    def status(self) -> BuildStatus:
        with self._lock:
            return BuildStatus(**vars(self._status))

    def start(self, editor: Path, project: Path) -> BuildStatus:
        with self._lock:
            if self._status.state == "running":
                raise RuntimeError("a Unity build is already running")
            log_file = paths.data_dir() / "unity_build.log"
            log_file.parent.mkdir(parents=True, exist_ok=True)
            self._status = BuildStatus(state="running", project=str(project), started=time.time(),
                                       log_file=str(log_file))
        threading.Thread(target=self._run, args=(editor, project, log_file), daemon=True,
                         name="unity-build").start()
        return self.status

    def _run(self, editor: Path, project: Path, log_file: Path) -> None:
        try:
            result = self._runner(command(editor, project, log_file), timeout=TIMEOUT_S,
                                  capture_output=True)
            code, message = result.returncode, None
        except subprocess.TimeoutExpired:
            code, message = -1, f"Unity did not finish within {TIMEOUT_S // 60} minutes"
        except OSError as exc:
            code, message = -1, f"Unity could not be started: {exc}"
        text = log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else ""
        errors = log_errors(text)
        with self._lock:
            ok = code == 0 and "[HeadTracking] Scene saved" in text
            self._status.state = "succeeded" if ok else "failed"
            self._status.finished = time.time()
            self._status.errors = errors
            if ok:
                self._status.message = None
            elif message:
                self._status.message = message
            elif "another Unity instance is running" in text:
                self._status.message = "The project is open in Unity - switch to Unity, it sets up the scene there."
            else:
                self._status.message = f"Unity exited with code {code} - see the log"
