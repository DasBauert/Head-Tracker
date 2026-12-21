"""Base of all sessions (preview, tracking, tools).

A session owns the cameras for its lifetime, runs in its own thread and reports
to the UI via events (/ws/events):
  session    - state changes (starting/running/error/stopped)
  telemetry  - current measurements, at most TELEMETRY_HZ times per second

Settings take effect live: image parameters (exposure/gain) are passed
directly to the cameras; if device/resolution/FPS change, the session reopens
the cameras by itself. Subclasses only implement the hooks.
"""

import threading
import time
import traceback
from dataclasses import dataclass
from typing import Any, ClassVar

from ..common.camera_manager import CameraLease, CameraManager
from ..common.settings_store import SettingsStore
from ..hardware import camera_configs, camera_specs
from .frames import FrameHub

TELEMETRY_HZ = 30


class SessionError(RuntimeError):
    """Error shown to the UI as a message (no stack trace)."""


@dataclass
class SessionContext:
    cameras: CameraManager
    stores: dict  # Variant/str -> SettingsStore
    events: Any   # EventHub (publish(dict)) - a no-op hub in headless operation
    fake: bool = False

    def store(self, variant: str) -> SettingsStore:
        return self.stores[variant]


def _camera_restart_needed(variant: str, old, new) -> bool:
    """Device/resolution/FPS changed -> the cameras have to be reopened."""
    def key(settings):
        return {role: (c.device, c.resolution, c.fps) for role, c in camera_configs(variant, settings).items()}

    return key(old) != key(new)


class Session:
    kind: ClassVar[str]
    label: ClassVar[str]  # for the UI ("Cameras in use by: <label>")
    variants: ClassVar[tuple[str, ...]] = ("single", "dual")

    def __init__(self, ctx: SessionContext, variant: str, params: dict | None = None):
        self.ctx = ctx
        self.variant = variant
        self.params = params or {}
        self.store = ctx.store(variant)
        self.settings = self.store.current
        self.frames = FrameHub()
        self.state = "starting"
        self.error: str | None = None
        self.warnings: list[str] = []
        self.lease: CameraLease | None = None
        self.fps: dict[str, float] = {}
        self.replaced = False  # replaced by a new session (see _set_state)
        self._stop = threading.Event()
        self._reopen = threading.Event()
        self._thread: threading.Thread | None = None
        self._unsubscribe = None
        self._started_at = time.time()

    # --- hooks for subclasses -------------------------------------------------

    def on_open(self) -> None:
        """The cameras are (re)opened - self.lease.modes knows the real image sizes."""

    def on_frames(self, frames: dict[str, tuple], dt_s: float) -> None:
        """One set of frames {role: (image, capture_time)}."""

    def display_frames(self, frames: dict[str, tuple]) -> dict:
        """What the image streams show (default: raw images). E.g. the dataset
        preview shows the processed image here."""
        return {role: img for role, (img, _t) in frames.items()}

    def on_settings(self, old, new) -> None:
        """Settings changed (image parameters have already been passed to the cameras)."""

    def on_close(self) -> None:
        """The session ends - release resources (sockets, files)."""

    def telemetry(self) -> dict | None:
        """Current measurements for the UI (sent throttled)."""
        return None

    def extra_status(self) -> dict:
        return {}

    def action(self, name: str, payload: dict) -> dict:
        """Command from the UI to the running session (e.g. "capture"). Returns a
        result dict; SessionError is shown to the UI as a message."""
        raise SessionError(f"{self.label} has no action {name!r}")

    # --- flow ------------------------------------------------------------------

    def start(self) -> None:
        self._unsubscribe = self.store.subscribe(self._settings_changed)
        self._thread = threading.Thread(target=self._run, name=f"session-{self.kind}", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout)
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _settings_changed(self, old, new) -> None:
        self.settings = new
        if _camera_restart_needed(self.variant, old, new):
            self._reopen.set()
            return
        lease = self.lease
        if lease is not None:
            before = lease.control_warnings
            try:
                lease.apply(camera_configs(self.variant, new))
            except Exception:
                pass  # image parameters are a convenience - a driver error must not stop the session
            if lease.control_warnings != before:
                self.ctx.events.publish({"type": "session", "session": self.status()})
        self.on_settings(old, new)

    def _open(self) -> None:
        self.lease = self.ctx.cameras.acquire(self.label, camera_specs(self.variant, self.settings))
        self.fps = {role: 0.0 for role in self.lease.sources}
        self.on_open()

    def _close_lease(self) -> None:
        if self.lease is not None:
            self.lease.release()
            self.lease = None

    def _set_state(self, state: str, error: str | None = None) -> None:
        self.state = state
        self.error = error
        # A replaced session no longer reports its end: otherwise the UI would see
        # "cameras free" although the new session is already starting - and e.g.
        # start a preview that the new session immediately replaces again.
        if self.replaced and state == "stopped":
            return
        self.ctx.events.publish({"type": "session", "session": self.status()})

    def _run(self) -> None:
        try:
            self._open()
            self._set_state("running")
            last = time.perf_counter()
            last_telemetry = 0.0
            counts = {role: 0 for role in self.lease.sources}
            window_start = last
            while not self._stop.is_set():
                if self._reopen.is_set():
                    self._reopen.clear()
                    self._close_lease()
                    self._set_state("starting")
                    self._open()
                    counts = {role: 0 for role in self.lease.sources}
                    self._set_state("running")

                frames = self.lease.read_all()
                now = time.perf_counter()
                dt = now - last
                last = now
                self.on_frames(frames, dt)
                self.frames.publish(self.display_frames(frames))

                for role in counts:
                    counts[role] += 1
                if now - window_start >= 1.0:
                    self.fps = {role: n / (now - window_start) for role, n in counts.items()}
                    counts = {role: 0 for role in counts}
                    window_start = now

                if now - last_telemetry >= 1.0 / TELEMETRY_HZ:
                    last_telemetry = now
                    data = self.telemetry() or {}
                    self.ctx.events.publish(
                        {"type": "telemetry", "kind": self.kind, "variant": self.variant, "fps": self.fps, **data}
                    )
        except SessionError as exc:
            self._fail(str(exc))
        except Exception as exc:  # camera gone, driver error, bug - report as an error instead of dying silently
            traceback.print_exc()
            self._fail(f"{type(exc).__name__}: {exc}")
        finally:
            self.frames.close()
            try:
                self.on_close()
            finally:
                self._close_lease()
            if self.state != "error":
                self._set_state("stopped")

    def _fail(self, message: str) -> None:
        self._set_state("error", message)

    def status(self) -> dict:
        lease = self.lease
        return {
            "kind": self.kind,
            "label": self.label,
            "variant": self.variant,
            "params": self.params,
            "state": self.state,
            "error": self.error,
            "warnings": self.warnings + (lease.control_warnings if lease else []),
            "started_at": self._started_at,
            "fps": self.fps,
            "modes": {
                role: {"width": m.width, "height": m.height, "fps": m.fps} for role, m in lease.modes.items()
            }
            if lease
            else {},
            **self.extra_status(),
        }
