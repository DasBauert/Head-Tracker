import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from ps3eye import paths
from ps3eye.api.lifecycle import watch_stdin
from ps3eye.common.settings_store import SettingsStore
from ps3eye.dual.settings import DualSettings

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_watch_stdin_fires_on_eof():
    read_fd, write_fd = os.pipe()
    fired = threading.Event()
    with os.fdopen(read_fd, "rb", buffering=0) as stream:
        watch_stdin(stream, fired.set)
        os.write(write_fd, b"anything the app might send\n")
        time.sleep(0.1)
        assert not fired.is_set()  # data is not the end
        os.close(write_fd)
        assert fired.wait(2.0)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url, timeout=2.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5.0) as r:
        return json.loads(r.read())


def _wait(predicate, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if predicate():
                return
        except OSError:
            pass
        time.sleep(0.1)
    raise AssertionError("timed out")


def test_serve_shuts_down_cleanly_when_stdin_closes(synthetic_calib):
    """Like the desktop app: the backend runs behind the venv launcher; closing
    stdin stops tracking (log complete) and ends the process, although an image
    stream is still open."""
    calib_path = paths.calibration_file("dual")
    calib_path.write_text(json.dumps(synthetic_calib), encoding="utf-8")
    SettingsStore(paths.settings_file("dual"), DualSettings).update({"log_positions": True})
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "ps3eye", "serve", "--fake", "--watch-stdin", "--port", str(port),
         "--log-level", "warning"],
        cwd=BACKEND_DIR, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        _wait(lambda: _get(f"{base}/api/health")["status"] == "ok")
        _post(f"{base}/api/session", {"variant": "dual", "kind": "track"})
        _wait(lambda: _get(f"{base}/api/session")["state"] == "running")
        stream = urllib.request.urlopen(f"{base}/api/stream/a", timeout=5.0)
        assert stream.read(2000)  # images are flowing
        time.sleep(0.5)

        proc.stdin.close()
        assert proc.wait(timeout=10) == 0
        stream.close()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()

    text = paths.latest_log_file("dual").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert text.endswith("\n") and len(lines) > 10
    width = lines[0].count(";")
    assert all(line.count(";") == width for line in lines)  # no half-written last row
