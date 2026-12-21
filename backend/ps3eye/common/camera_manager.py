"""Exclusive assignment of the cameras to exactly one user (session).

pseyepy holds a camera exclusively until it is released with end() - two
sessions can therefore never use the same camera at the same time. The manager
makes this explicit: acquire() returns a lease or raises CamerasBusy, instead
of a second access failing deep inside pseyepy.
"""

import threading
import time
from typing import Callable

from . import win_timer
from .camera import (
    PSEYE_AUTO, PSEYE_CONTROLS, PSEYE_MODES, CameraControls, CameraSpec, CaptureMode, FakeScene, FakeSource, FrameSource, ResolvedMode,
    resolve_mode,
)
from .camera_backends import CameraInfo, camera_controls, camera_modes, list_cameras, open_source
from .settings_base import CameraConfig, CameraRef

SourceFactory = Callable[[CameraSpec], FrameSource]
CameraLister = Callable[[], list[CameraInfo]]
ModeLister = Callable[[CameraRef], tuple[list[CaptureMode], CaptureMode]]


def _driver_order(specs: list[CameraSpec]) -> list[CameraSpec]:
    """Ascending device index. A lease closes its sources in opening order, and
    pseyepy needs both to be ascending: closing index 1 before 0 makes the next
    open hang in read() (holding the GIL) or crash with an access violation."""
    return sorted(specs, key=lambda s: (s.device.backend, int(s.device.id) if s.device.id.isdigit() else 0))


class CamerasBusy(RuntimeError):
    def __init__(self, owner: str):
        super().__init__(f"cameras are in use by {owner}")
        self.owner = owner


class _Reader:
    """Reads one camera continuously in its own thread and keeps its newest frame.

    Several cameras run unsynchronised, each with its own frame phase. Reading
    one frame of each per pair would lock the pairs to that phase - up to a whole
    frame period apart. With a reader per camera, read_all can pick the frames
    closest in time (see CameraLease.read_all)."""

    def __init__(self, role: str, source: FrameSource):
        self.source = source
        fps = getattr(source.mode, "fps", None)
        self.period_s: float | None = 1.0 / fps if fps else None  # refined from the frame intervals
        self._cond = threading.Condition()
        self._frame: tuple | None = None  # (frame_bgr, capture_time)
        self._seq = 0
        self._error: BaseException | None = None
        self._stop = False
        self._thread = threading.Thread(target=self._run, name=f"camera-{role}", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        last_t = None
        while not self._stop:
            try:
                frame = self.source.read()
            except BaseException as exc:  # camera gone: read_all raises it in the session thread
                with self._cond:
                    self._error = exc
                    self._cond.notify_all()
                return
            with self._cond:
                t = frame[1]
                if last_t is not None and 0.0 < t - last_t < 1.0:
                    dt = t - last_t
                    self.period_s = dt if self.period_s is None else 0.9 * self.period_s + 0.1 * dt
                last_t = t
                self._frame = frame
                self._seq += 1
                self._cond.notify_all()

    def newer_than(self, seq: int, timeout: float | None = None) -> tuple[tuple, int] | None:
        """(frame, seq) as soon as a frame newer than seq is there; None after timeout."""
        with self._cond:
            if not self._cond.wait_for(lambda: self._seq > seq or self._error is not None, timeout):
                return None
            if self._error is not None:
                raise self._error
            return self._frame, self._seq

    def stop(self) -> None:
        """Ends the thread after the read in progress (within one frame)."""
        self._stop = True
        self._thread.join()


class CameraLease:
    def __init__(self, manager: "CameraManager", owner: str, sources: dict[str, FrameSource]):
        self._manager = manager
        self.owner = owner
        self.sources = sources
        self.specs = [src.spec for src in sources.values()]
        # Several cameras: one reader thread each, started with the first read_all.
        self._readers: dict[str, _Reader] | None = None
        self._seqs: dict[str, int] = {}
        self._released = False

    def read_all(self) -> dict[str, tuple]:
        """{role: (frame_bgr, capture_time)} - one new frame per camera, for several
        cameras the ones closest in time: once every camera has a new frame, the
        newest one sets the time, and a camera whose frame is more than half a frame
        period older waits for its next frame, which is closer."""
        if len(self.sources) == 1:
            return {role: src.read() for role, src in self.sources.items()}
        if self._readers is None:
            self._readers = {role: _Reader(role, src) for role, src in self.sources.items()}
            self._seqs = {role: 0 for role in self.sources}
        got = {role: reader.newer_than(self._seqs[role]) for role, reader in self._readers.items()}
        newest = max(frame[1] for frame, _seq in got.values())
        for role, reader in self._readers.items():
            frame, seq = got[role]
            period = reader.period_s
            if period and newest - frame[1] > period / 2:
                nxt = reader.newer_than(seq, timeout=1.5 * period)
                if nxt is not None and abs(nxt[0][1] - newest) < newest - frame[1]:
                    got[role] = nxt
        self._seqs = {role: seq for role, (_frame, seq) in got.items()}
        return {role: frame for role, (frame, _seq) in got.items()}

    @property
    def modes(self) -> dict[str, ResolvedMode]:
        """Mode actually used per role ("Auto" resolved)."""
        return {role: src.mode for role, src in self.sources.items()}

    def apply(self, configs: dict[str, CameraConfig]) -> None:
        """Set image parameters (exposure/gain) live, per role."""
        for role, config in configs.items():
            if role in self.sources:
                self.sources[role].apply(config)

    @property
    def control_warnings(self) -> list[str]:
        """Image parameters a camera refused, for the UI."""
        return [
            f"{src.spec.device.name or role}: {name}: {error}"
            for role, src in self.sources.items()
            for name, error in src.control_errors.items()
        ]

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        # stop the readers before closing: closing a PS3 Eye inside read() can crash the driver
        for reader in (self._readers or {}).values():
            reader.stop()
        for src in self.sources.values():
            src.close()
        win_timer.release()
        self._manager._released(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


class CameraManager:
    def __init__(self, factory: SourceFactory, lister: CameraLister, mode_lister: ModeLister,
                 control_lister: Callable[[CameraRef], CameraControls] = lambda device: PSEYE_CONTROLS):
        self._factory = factory
        self._lister = lister
        self._mode_lister = mode_lister
        self._control_lister = control_lister
        self._lock = threading.Lock()
        self._lease: CameraLease | None = None

    @property
    def owner(self) -> str | None:
        lease = self._lease
        return lease.owner if lease else None

    @property
    def lease(self) -> CameraLease | None:
        return self._lease

    def list_cameras(self) -> list[CameraInfo]:
        """All cameras found by all backends (for the camera selection)."""
        return self._lister()

    def camera_modes(self, device: CameraRef) -> tuple[list[CaptureMode], CaptureMode]:
        """(supported modes, auto mode) - for the resolution/FPS selection. If the
        device is currently open, the modes come from the backend's cache
        (already queried when opening)."""
        return self._mode_lister(device)

    def camera_controls(self, device: CameraRef) -> CameraControls:
        """Adjustable image parameters (exposure/gain/auto) of the device."""
        return self._control_lister(device)

    def acquire(self, owner: str, specs: list[CameraSpec]) -> CameraLease:
        with self._lock:
            if self._lease is not None:
                raise CamerasBusy(self._lease.owner)
            opened: dict[str, FrameSource] = {}
            try:
                for spec in _driver_order(specs):
                    opened[spec.role] = self._factory(spec)
            except BaseException:
                for src in opened.values():
                    src.close()
                raise
            win_timer.acquire()
            self._lease = CameraLease(self, owner, opened)
            return self._lease

    def _released(self, lease: CameraLease) -> None:
        with self._lock:
            if self._lease is lease:
                self._lease = None


def real_camera_manager() -> CameraManager:
    return CameraManager(open_source, list_cameras, camera_modes, camera_controls)


def fake_camera_manager(scene_for: Callable[[CameraSpec], FakeScene], count: int = 2) -> CameraManager:
    """scene_for(spec) picks the scene per camera - dual roles "a"/"b" should
    get the same scene instance. All sources share a time origin so that fake
    cameras read at the same time show the same moment.

    The fake cameras pose as PS3 Eyes 0..count-1 and open any CameraRef - so
    the saved settings stay valid in fake mode. They offer the PS3 Eye modes
    but accept any fixed resolution."""
    t0 = time.perf_counter()
    cameras = [CameraInfo("pseyepy", str(i), f"Fake camera #{i}") for i in range(count)]

    def factory(spec: CameraSpec) -> FrameSource:
        mode = resolve_mode(spec.config, PSEYE_MODES, PSEYE_AUTO)
        return FakeSource(spec, mode, scene_for(spec), t0)

    return CameraManager(factory, lambda: cameras, lambda device: (list(PSEYE_MODES), PSEYE_AUTO))
