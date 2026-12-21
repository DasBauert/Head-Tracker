"""Camera backends: which cameras exist, which modes they support, and how to
open one.

Every backend can list its devices (camera selection in the UI), name the
capture modes of a device (resolution/FPS selection) including a recommended
"Auto" mode, and open a camera as a FrameSource. A new camera model/SDK (e.g.
industrial camera, RealSense) is added as another CameraBackend class and
registered in BACKENDS - the rest (sessions, trackers, UI) only works with
CameraConfig/FrameSource.

  pseyepy - PS3 Eye via libusb (high FPS, reliable manual exposure)
  opencv  - everything Windows knows as a camera (webcams, capture cards,
            virtual cameras), via DirectShow
"""

import logging
import sys
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import cv2

from .camera import (
    PSEYE_AUTO, PSEYE_CONTROLS, PSEYE_MODES, CameraControls, CameraSpec, CaptureMode, FrameSource, PseyeSource,
    ResolvedMode, resolve_mode,
)
from . import dshow_controls
from .pseye_usb import port_label, pseye_ports
from .settings_base import CameraConfig, CameraRef

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraInfo:
    backend: str
    id: str
    name: str
    path: str | None = None

    def to_ref(self) -> CameraRef:
        return CameraRef(backend=self.backend, id=self.id, name=self.name, path=self.path)


class CameraBackend(ABC):
    name: str   # Key in CameraRef.backend
    label: str  # display in the UI

    @abstractmethod
    def available(self) -> tuple[bool, str | None]:
        """(usable?, reason if not) - e.g. driver/package missing."""

    @abstractmethod
    def enumerate(self) -> list[CameraInfo]: ...

    @abstractmethod
    def modes(self, device: CameraRef) -> list[CaptureMode]:
        """Supported modes, ascending by resolution. May open the device briefly -
        so do not call it for a camera that is currently in use."""

    def controls(self, device: CameraRef) -> CameraControls:
        """Adjustable image parameters of the device (default: none)."""
        return CameraControls()

    @abstractmethod
    def auto_mode(self, modes: list[CaptureMode]) -> CaptureMode:
        """Recommended mode for tracking when the user picks "Auto"."""

    @abstractmethod
    def _open(self, spec: CameraSpec, mode: ResolvedMode) -> FrameSource: ...

    def resolve(self, config: CameraConfig) -> ResolvedMode:
        modes = self.modes(config.device)
        return resolve_mode(config, modes, self.auto_mode(modes))

    def open(self, spec: CameraSpec) -> FrameSource:
        return self._open(spec, self.resolve(spec.config))


class PseyeBackend(CameraBackend):
    name = "pseyepy"
    label = "PS3 Eye"

    def available(self):
        try:
            import pseyepy  # noqa: F401
        except ImportError as exc:
            return False, f"pseyepy not installed ({exc})"
        return True, None

    def enumerate(self):
        if not self.available()[0]:
            return []
        import pseyepy

        count = int(pseyepy.cam_count())
        # pseyepy knows no names/serial numbers - the USB port is the only stable
        # identifier (see pseye_usb.py); without the libusb query just the index
        try:
            ports = pseye_ports()
        except Exception:
            ports = None
        if ports is None or len(ports) != count:
            ports = [None] * count
        return [
            CameraInfo(self.name, str(i), f"PS3 Eye @ {port_label(port)}" if port else f"PS3 Eye #{i}", port)
            for i, port in enumerate(ports)
        ]

    def _resolve(self, spec: CameraSpec) -> CameraSpec:
        """Re-determine the index via the USB port - indices shift when another
        PS3 Eye is unplugged/plugged in."""
        if spec.device.path:
            for info in self.enumerate():
                if info.path == spec.device.path:
                    if info.id != spec.device.id:
                        device = spec.device.model_copy(update={"id": info.id})
                        return CameraSpec(spec.role, spec.config.model_copy(update={"device": device}))
                    return spec
            raise RuntimeError(f"no PS3 Eye at {port_label(spec.device.path)} - is it plugged into another port?")
        return spec

    def modes(self, device):
        return list(PSEYE_MODES)

    def controls(self, device):
        return PSEYE_CONTROLS

    def auto_mode(self, modes):
        return PSEYE_AUTO

    def _open(self, spec, mode):
        if mode.size not in {m.size for m in PSEYE_MODES}:
            raise ValueError(f"PS3 Eye supports only 320x240 and 640x480, not {mode.width}x{mode.height}")
        return PseyeSource(self._resolve(spec), mode)


class OpenCVSource(FrameSource):
    """Any camera via cv2.VideoCapture. Frames are brought to the requested
    resolution (calibration and exclusion zones apply to exactly that size)
    if the device does not deliver it exactly."""

    def __init__(self, spec, mode, index: int, api: int, controls: CameraControls):
        super().__init__(spec, mode)
        self._index = index
        self._controls = controls
        self._sent: dict[str, tuple[int, bool]] = {}  # setting a control takes ~80 ms: only send changes
        self._cap = cv2.VideoCapture(index, api)
        if not self._cap.isOpened():
            raise RuntimeError(f"could not open camera {spec.device.name or index} via OpenCV")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, mode.width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, mode.height)
        self._cap.set(cv2.CAP_PROP_FPS, mode.fps)
        self.apply(spec.config)

    def read(self):
        ok, frame = self._cap.read()
        now = time.perf_counter()
        if not ok or frame is None:
            raise RuntimeError(f"camera {self.spec.device.name or self.spec.device.id} delivered no frame")
        if (frame.shape[1], frame.shape[0]) != self.mode.size:
            frame = cv2.resize(frame, self.mode.size, interpolation=cv2.INTER_AREA)
        return frame, now

    def apply(self, config):
        wanted = {
            "exposure": (self._controls.exposure, config.exposure, config.auto_exposure),
            "gain": (self._controls.gain, config.gain, config.auto_gain),
            # no manual value in the settings: "off" means the camera's neutral default
            "white_balance": (self._controls.white_balance, None, config.auto_white_balance),
        }
        for name, (control, value, auto) in wanted.items():
            if control is None:
                continue
            state = control.resolve(value), auto and control.can_auto
            if not state[1] and not control.can_manual:
                continue
            if self._sent.get(name) == state:
                continue
            error = dshow_controls.set_control(self._index, name, *state)
            if error:
                log.warning("camera %s: %s: %s", self._index, name, error)
                self.control_errors[name] = error
                self._sent.pop(name, None)
            else:
                self.control_errors.pop(name, None)
                self._sent[name] = state

    def close(self):
        self._cap.release()


# Common resolutions tried when querying an OpenCV camera (DirectShow
# offers no direct mode list - the camera snaps to the next supported mode
# when it is set, which is then read back).
PROBE_SIZES = [(320, 240), (640, 480), (800, 600), (1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)]


def is_pseye_mirror(name: str, path: str | None) -> bool:
    """A Windows virtual camera showing a PS3 Eye: the same physical camera as
    the pseyepy entry, and black as soon as pseyepy holds the device."""
    return name.startswith("PS3 Eye") and "vcamdevapi" in (path or "").lower()


class OpenCVBackend(CameraBackend):
    name = "opencv"
    label = "System camera"

    def __init__(self):
        self.api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        self._mode_cache: dict[str, tuple[list[CaptureMode], CameraControls]] = {}
        self._lock = threading.Lock()

    def available(self):
        try:
            import cv2_enumerate_cameras  # noqa: F401
        except ImportError:
            return False, "cv2-enumerate-cameras not installed"
        return True, None

    def enumerate(self):
        if not self.available()[0]:
            return []
        from cv2_enumerate_cameras import enumerate_cameras

        return [
            CameraInfo(self.name, str(c.index), c.name, c.path or None)
            for c in enumerate_cameras(self.api)
            if not is_pseye_mirror(c.name, c.path)
        ]

    def _resolve_index(self, device: CameraRef) -> int:
        """Indices shift when re-plugging - look up the current position via the
        device path, otherwise use the stored index."""
        if device.path:
            for info in self.enumerate():
                if info.path == device.path:
                    return int(info.id)
        return int(device.id)

    def _probe(self, index: int) -> tuple[list[CaptureMode], CameraControls]:
        cap = cv2.VideoCapture(index, self.api)
        if not cap.isOpened():
            raise RuntimeError(f"could not open camera {index} via OpenCV")
        found: dict[tuple[int, int], set[int]] = {}
        try:
            for w, h in PROBE_SIZES:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
                size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
                fps = int(round(cap.get(cv2.CAP_PROP_FPS)))
                if size[0] > 0 and size[1] > 0:
                    found.setdefault(size, set())
                    if fps > 0:
                        found[size].add(fps)
        finally:
            cap.release()
        modes = [CaptureMode(w, h, tuple(sorted(rates))) for (w, h), rates in sorted(found.items())]
        return modes, dshow_controls.read_controls(index)

    def _probed(self, device) -> tuple[list[CaptureMode], CameraControls]:
        key = device.path or device.id
        with self._lock:
            if key not in self._mode_cache:
                self._mode_cache[key] = self._probe(self._resolve_index(device))
            return self._mode_cache[key]

    def modes(self, device):
        return list(self._probed(device)[0])

    def controls(self, device):
        return self._probed(device)[1]

    def auto_mode(self, modes):
        # For tracking, frame rate/latency matter more than resolution: 640x480
        # if available, otherwise the smallest mode from 640 width, otherwise the largest.
        if not modes:
            return CaptureMode(640, 480)
        for m in modes:
            if m.size == (640, 480):
                return m
        wide = [m for m in modes if m.width >= 640]
        return wide[0] if wide else modes[-1]

    def _open(self, spec, mode):
        return OpenCVSource(spec, mode, self._resolve_index(spec.device), self.api, self.controls(spec.device))


BACKENDS: dict[str, CameraBackend] = {b.name: b for b in (PseyeBackend(), OpenCVBackend())}


def get_backend(name: str) -> CameraBackend:
    try:
        return BACKENDS[name]
    except KeyError:
        raise ValueError(f"unknown camera backend {name!r}, known: {sorted(BACKENDS)}") from None


def list_cameras() -> list[CameraInfo]:
    cameras = []
    for backend in BACKENDS.values():
        try:
            cameras.extend(backend.enumerate())
        except Exception:  # one broken driver must not prevent the list of the others
            continue
    return cameras


def camera_modes(device: CameraRef) -> tuple[list[CaptureMode], CaptureMode]:
    """(modes, auto mode) of a device - for the selection in the UI."""
    backend = get_backend(device.backend)
    modes = backend.modes(device)
    return modes, backend.auto_mode(modes)


def camera_controls(device: CameraRef) -> CameraControls:
    return get_backend(device.backend).controls(device)


def open_source(spec: CameraSpec) -> FrameSource:
    return get_backend(spec.device.backend).open(spec)
