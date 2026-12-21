"""Camera sources: real PS3 Eyes (pseyepy) or synthetic fake cameras.

All sources deliver BGR frames (OpenCV convention) plus the capture time
(time.perf_counter()). The fake sources allow developing and testing every
session and every UI page without cameras attached.
"""

import math
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import cv2
import numpy as np

from .camera_utils import to_bgr
from .settings_base import CameraConfig, CameraRef

@dataclass(frozen=True)
class Control:
    """An image parameter as the camera offers it, in the camera's own units."""

    min: int
    max: int
    step: int
    default: int
    can_auto: bool = False
    can_manual: bool = True

    def resolve(self, value: int | None) -> int:
        """None = camera default; values from another camera are brought into range."""
        return self.default if value is None else max(self.min, min(self.max, value))


@dataclass(frozen=True)
class CameraControls:
    """Which image parameters a camera lets you set (None = it has none) - the
    UI builds its sliders/switches from this."""

    exposure: Control | None = None
    gain: Control | None = None
    white_balance: Control | None = None


PSEYE_CONTROLS = CameraControls(
    exposure=Control(0, 255, 1, 50, can_auto=True),
    gain=Control(0, 63, 1, 20, can_auto=True),
    white_balance=Control(0, 0, 1, 0, can_auto=True, can_manual=False),
)


@dataclass(frozen=True)
class CaptureMode:
    """A capture mode of a camera: resolution plus possible frame rates
    (empty = unknown, the backend then takes whatever the camera delivers)."""

    width: int
    height: int
    fps: tuple[int, ...] = ()

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height


@dataclass(frozen=True)
class ResolvedMode:
    """The mode actually used after resolving "Auto"."""

    width: int
    height: int
    fps: int

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height


def resolve_mode(config: CameraConfig, modes: list[CaptureMode], auto: CaptureMode,
                 fallback_fps: int = 30) -> ResolvedMode:
    """Fixed values from the config win; missing ones ("Auto") come from the
    recommended mode or the highest frame rate of the chosen resolution."""
    size = tuple(config.resolution) if config.resolution else auto.size
    if config.fps:
        fps = config.fps
    else:
        rates = next((m.fps for m in modes if m.size == size), auto.fps if auto.size == size else ())
        fps = max(rates) if rates else fallback_fps
    return ResolvedMode(size[0], size[1], fps)


@dataclass(frozen=True)
class CameraSpec:
    role: str             # "a"/"b" (dual) or "0" (single) - key for frames/streams
    config: CameraConfig  # device, requested mode, image parameters

    @property
    def device(self) -> CameraRef:
        return self.config.device


class FrameSource(ABC):
    def __init__(self, spec: CameraSpec, mode: ResolvedMode):
        self.spec = spec
        self.mode = mode  # actual mode (frames have exactly this size)
        self.control_errors: dict[str, str] = {}  # control -> why the camera refused it

    @abstractmethod
    def read(self) -> tuple[np.ndarray, float]:
        """Blocks until the next frame. Returns (frame_bgr, perf_counter time)."""

    @abstractmethod
    def apply(self, config: CameraConfig) -> None:
        """Set exposure/gain from the config - works while running."""

    @abstractmethod
    def close(self) -> None: ...


# PS3 Eye: fixed, known modes (pseyepy docs + sensor datasheet)
PSEYE_MODES = [
    CaptureMode(320, 240, (30, 40, 50, 60, 75, 100, 125, 150, 187)),
    CaptureMode(640, 480, (15, 30, 40, 50, 60, 75)),
]
PSEYE_AUTO = PSEYE_MODES[1]


class PseyeSource(FrameSource):
    def __init__(self, spec: CameraSpec, mode: ResolvedMode):
        super().__init__(spec, mode)
        from pseyepy import Camera  # imported only here: tests/fake mode run without pseyepy

        res = Camera.RES_SMALL if mode.size == (320, 240) else Camera.RES_LARGE
        self._cam = Camera(int(spec.device.id), fps=mode.fps, resolution=res)
        self.apply(spec.config)

    def read(self):
        frame, _ts = self._cam.read()
        now = time.perf_counter()
        return to_bgr(frame), now

    def apply(self, config):
        self._cam.auto_exposure = config.auto_exposure
        self._cam.auto_gain = config.auto_gain
        self._cam.auto_whitebalance = config.auto_white_balance
        self._cam.exposure = PSEYE_CONTROLS.exposure.resolve(config.exposure)
        self._cam.gain = PSEYE_CONTROLS.gain.resolve(config.gain)

    def close(self):
        self._cam.end()


# --- fake cameras ---------------------------------------------------------------

class FakeScene(ABC):
    """Time-dependent synthetic scene. render() is a pure function of (role,
    tick) - two fake cameras reading the same tick therefore show exactly the
    same moment (like hardware-synchronised cameras)."""

    @abstractmethod
    def render(self, role: str, size: tuple[int, int], t: float, config: CameraConfig) -> np.ndarray: ...


def _background(size, config: CameraConfig, base: int) -> np.ndarray:
    w, h = size
    # brightness roughly follows exposure/gain so the sliders in the UI have a visible effect
    exposure = PSEYE_CONTROLS.exposure.resolve(config.exposure)
    gain = PSEYE_CONTROLS.gain.resolve(config.gain)
    level = int(np.clip(base * (0.4 + exposure / 160.0) * (1.0 + gain / 63.0), 0, 200))
    gradient = np.linspace(level * 0.6, level, w, dtype=np.float32)
    img = np.repeat(gradient[None, :], h, axis=0).astype(np.uint8)
    return cv2.merge([img, img, img])


def head_path(t: float):
    """Lissajous motion (offset in cm) and yaw (degrees) - ~8 s period."""
    w = 2 * math.pi / 8.0
    offset = (25.0 * math.sin(w * t), 10.0 * math.sin(2 * w * t), 20.0 * math.sin(0.5 * w * t))
    yaw = 40.0 * math.sin(0.75 * w * t)
    return offset, yaw


class FakeDualScene(FakeScene):
    """Green marker A and red marker B (rotated around the head by yaw),
    projected into both cameras via the calibration - triangulable like the
    real thing. Plus a fixed green distractor in camera A (for testing the
    exclusion zones)."""

    MARKER_RADIUS_CM = 2.5

    def __init__(self, calib: dict, marker_b_offset_cm=(0.0, -6.0, 4.0)):
        from ..dual.triangulate import Triangulator

        self.tri = Triangulator(calib, origin_mode="cam_a")
        # centre of the motion: 220 cm in front of camera A
        self.center = np.array(self.tri.raw_to_world(np.array([[0.0], [0.0], [220.0]])))
        self.marker_b_offset = np.array(marker_b_offset_cm, dtype=np.float64)
        self.f_px = {"a": float(calib["camA"]["K"][0][0]), "b": float(calib["camB"]["K"][0][0])}
        self.calib_size = tuple(calib.get("image_size", (640, 480)))
        self.board = None  # (cols, rows, square_cm, texture) during a calibration session

    # --- checkerboard (for calibration sessions in fake mode) ---

    def show_board(self, board_size, square_cm: float, facing: str = "both") -> None:
        """facing: "a"/"b" = board close in front of this camera (intrinsics),
        "both" = between both, visible to both (stereo)."""
        self.board_facing = facing
        cols, rows = board_size
        px = 40  # texture pixels per square
        # (cols+1) x (rows+1) squares + white border of 1 square - the detector needs the border
        tex = np.full(((rows + 3) * px, (cols + 3) * px, 3), 255, np.uint8)
        for r in range(rows + 1):
            for c in range(cols + 1):
                if (r + c) % 2 == 0:
                    y0, x0 = (r + 1) * px, (c + 1) * px
                    tex[y0:y0 + px, x0:x0 + px] = 0
        self.board = (cols, rows, float(square_cm), tex)

    def hide_board(self) -> None:
        self.board = None

    # the board is moved like by hand: briefly to a new pose, then held still there
    BOARD_MOVE_S = 0.3
    BOARD_HOLD_S = 0.7

    def _board_time(self, t: float) -> float:
        """Time along the board's path: each move/hold cycle covers one cycle of the
        path in BOARD_MOVE_S (smoothly), then stands still."""
        cycle = self.BOARD_MOVE_S + self.BOARD_HOLD_S
        k, phase = divmod(t, cycle)
        s = min(phase / self.BOARD_MOVE_S, 1.0)
        return (k + s * s * (3.0 - 2.0 * s)) * cycle

    def board_pose(self, t: float):
        """(R, t) of the board in raw camera-A coordinates: board origin = first
        inner corner, board plane z=0. Wanders and tilts - enough variety for
        intrinsics (close to one camera) and stereo (both) - with pauses."""
        cols, rows, sq, _tex = self.board
        t = self._board_time(t)
        w = 2 * math.pi / 10.0
        cam_b = (-self.tri.R.T @ self.tri.T).flatten()
        if self.board_facing == "both":
            center = np.array([35.0 * math.sin(0.7 * w * t), 22.0 * math.sin(1.3 * w * t + 1.0),
                               210.0 + 40.0 * math.sin(0.5 * w * t)])
            to_a = -center / np.linalg.norm(center)
            to_b = (cam_b - center) / np.linalg.norm(cam_b - center)
            normal = to_a + to_b
        else:
            # close to the camera, wandering across the whole image (corners matter for the distortion)
            local = np.array([18.0 * math.sin(0.7 * w * t), 12.0 * math.sin(1.3 * w * t + 1.0),
                              85.0 + 20.0 * math.sin(0.5 * w * t)])
            if self.board_facing == "a":
                center = local
            else:  # camera-B system -> raw camera A: X_a = R^T (X_b - T)
                center = (self.tri.R.T @ (local.reshape(3, 1) - self.tri.T)).flatten()
            cam = np.zeros(3) if self.board_facing == "a" else cam_b
            normal = cam - center
        normal /= np.linalg.norm(normal)
        # base orientation: board z points away from the cameras, board x as horizontal as possible
        z = -normal
        x = np.cross([0.0, 1.0, 0.0], z)
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        base = np.column_stack([x, y, z])
        tilt, _ = cv2.Rodrigues(np.array([0.45 * math.sin(1.1 * w * t), 0.45 * math.sin(0.8 * w * t + 2.0),
                                          0.2 * math.sin(0.6 * w * t)]))
        R = base @ tilt
        board_center = np.array([cols * sq / 2.0, rows * sq / 2.0, 0.0])
        return R, center - R @ board_center

    def _render_board(self, img, role, size, t):
        cols, rows, sq, tex = self.board
        R, tvec = self.board_pose(t)
        # outer texture corners in board coordinates (border = 2 squares around the inner corners)
        corners = np.array([[-2 * sq, -2 * sq, 0], [(cols + 1) * sq, -2 * sq, 0],
                            [(cols + 1) * sq, (rows + 1) * sq, 0], [-2 * sq, (rows + 1) * sq, 0]], np.float64)
        cam_pts = (R @ corners.T).T + tvec
        if role == "b":
            cam_pts = (self.tri.R @ cam_pts.T).T + self.tri.T.flatten()
        if np.any(cam_pts[:, 2] <= 1.0):
            return
        K = self.tri.K_a if role == "a" else self.tri.K_b
        dist = self.tri.dist_a if role == "a" else self.tri.dist_b
        img_pts, _ = cv2.projectPoints(cam_pts.reshape(-1, 1, 3), np.zeros(3), np.zeros(3), K, dist)
        scale = size[0] / float(self.calib_size[0])
        dst = (img_pts.reshape(-1, 2) * scale).astype(np.float32)
        th, tw = tex.shape[:2]
        src = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], np.float32)
        H = cv2.getPerspectiveTransform(src, dst)
        warped = cv2.warpPerspective(tex, H, size, flags=cv2.INTER_LINEAR)
        mask = cv2.warpPerspective(np.full((th, tw), 255, np.uint8), H, size)
        img[mask > 127] = warped[mask > 127]

    def markers_world(self, t: float):
        offset, yaw = head_path(t)
        a = self.center + np.array(offset)
        r = math.radians(yaw)
        rot = np.array([[math.cos(r), 0, math.sin(r)], [0, 1, 0], [-math.sin(r), 0, math.cos(r)]])
        return a, a + rot @ self.marker_b_offset, yaw

    def render(self, role, size, t, config):
        img = _background(size, config, 60)
        if self.board is not None:
            self._render_board(img, role, size, t)
            return img
        scale = size[0] / float(self.calib_size[0])  # the calibration applies to image_size
        a, b, _yaw = self.markers_world(t)
        for pos, bgr in ((b, (0, 0, 255)), (a, (0, 255, 0))):
            pt_a, pt_b = self.tri.project_to_cameras(tuple(pos))
            pt = pt_a if role == "a" else pt_b
            depth_a, depth_b = self.tri.camera_depths(pt_a, pt_b)
            depth = depth_a if role == "a" else depth_b
            if depth <= 0:
                continue
            radius = max(2, int(self.f_px[role] * self.MARKER_RADIUS_CM / depth * scale))
            cv2.circle(img, (int(pt[0] * scale), int(pt[1] * scale)), radius, bgr, -1, cv2.LINE_AA)
        if role == "a":
            w, h = size
            cv2.rectangle(img, (int(w * 0.92), int(h * 0.55)), (w - 2, int(h * 0.75)), (40, 200, 40), -1)
        return img


class FakeSingleScene(FakeScene):
    """The three IR LEDs of the single rig (free geometry, rig coordinates as
    in RigGeometry), projected with a pinhole camera. The head moves along the
    Lissajous path and roughly looks at the camera (+-20 degrees yaw).

    hold(position) fixes the rig frontally at one place (cm, X right / Y up /
    Z distance) - the calibration session uses this in fake mode so that the
    stations have exactly the entered distance."""

    F_PX = 600.0

    def __init__(self, leds=((-13.5, 0.0, 0.0), (13.5, 0.0, 0.0), (0.0, 15.0, 0.0))):
        self.set_rig(leds)
        self.held: tuple | None = None

    def set_rig(self, leds) -> None:
        self.obj_points = np.array(leds, dtype=np.float64)

    def hold(self, position) -> None:
        self.held = tuple(position) if position is not None else None

    def pose(self, t):
        """(rig->camera rotation, rig origin in camera coordinates)."""
        if self.held is not None:
            x, y, z = self.held
            return np.diag([1.0, -1.0, -1.0]), np.array([x, -y, z])
        offset, yaw = head_path(t)
        origin = np.array([offset[0], -offset[1], 90.0 + offset[2]])  # OpenCV: y points down
        fwd = -origin / np.linalg.norm(origin)                        # looks at the camera ...
        right = np.cross(np.array([0.0, -1.0, 0.0]), fwd)
        right /= np.linalg.norm(right)
        R = np.column_stack([right, np.cross(fwd, right), fwd])
        R = cv2.Rodrigues(np.array([0.0, math.radians(0.5 * yaw), 0.0]))[0] @ R  # ... except for some yaw
        return R, origin

    def render(self, role, size, t, config):
        w, h = size
        img = _background(size, config, 12)
        f = self.F_PX * w / 640.0
        K = np.array([[f, 0, w / 2.0], [0, f, h / 2.0], [0, 0, 1]], dtype=np.float64)
        R, origin = self.pose(t)
        pts, _ = cv2.projectPoints(self.obj_points, cv2.Rodrigues(R)[0], origin, K, np.zeros(4))
        for p in pts.reshape(-1, 2):
            cv2.circle(img, (int(p[0]), int(p[1])), 4, (255, 255, 255), -1, cv2.LINE_AA)
        return img


class FakeSource(FrameSource):
    def __init__(self, spec: CameraSpec, mode: ResolvedMode, scene: FakeScene, t0: float):
        super().__init__(spec, mode)
        self.scene = scene
        self.config = spec.config
        self._t0 = t0
        self._last_tick = -1

    def read(self):
        # wait for the next frame tick (like a real camera with a fixed FPS)
        period = 1.0 / self.mode.fps
        while True:
            now = time.perf_counter()
            tick = int((now - self._t0) / period)
            if tick > self._last_tick:
                break
            time.sleep(max(0.0, self._t0 + (tick + 1) * period - now))
        self._last_tick = tick
        return self.scene.render(self.spec.role, self.mode.size, tick * period, self.config), now

    def apply(self, config):
        self.config = config

    def close(self):
        pass
