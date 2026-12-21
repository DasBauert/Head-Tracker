"""Calibration capture: collect checkerboard images and compute intrinsics
(per camera) or extrinsics (both cameras at once) from them.

The board is searched in a background thread (findChessboardCorners can take
tens of ms without a board in the image), so the live image stays fluid. When
it is visible in all required cameras, held still (no motion blur, and for the
camera pair: the unsynchronised cameras see the same pose) and in a pose not
captured yet, a capture is taken automatically, at most once per second (can be
switched off); "capture" captures immediately in addition.

After computing, every capture has its own reprojection error; single bad
captures (blurred, wrongly detected) can be removed and the result recomputed.

All captures of a calibration belong to one board: the page locks the board
values from the first capture on, and if they change anyway (settings, setup
import), the captures are discarded.
"""

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

import cv2
import numpy as np

from ..dual import calibration_store
from ..dual.calibration import (
    board_outline, calibrate_intrinsic, calibrate_stereo, corner_shift, coverage, find_corners, rms_quality,
)
from ..dual.geometry import adapt_calibration
from .base import Session, SessionError

CAPTURE_INTERVAL_S = 1.0
# At 640 px image width (scaled along): the board counts as still while its corners move
# less than STILL_PX between two searches, for STILL_S; a pose is new once its corners are
# NEW_POSE_PX away from every capture on average.
STILL_PX = 2.0
STILL_S = 0.4
NEW_POSE_PX = 20.0
STEPS = {"intrinsic_a": ("a",), "intrinsic_b": ("b",), "stereo": ("a", "b")}


class CalibrationSession(Session):
    kind = "calibrate"
    label = "Calibration"
    variants = ("dual",)

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self.step = self.params.get("step", "intrinsic_a")
        if self.step not in STEPS:
            raise SessionError(f"unknown calibration step {self.step!r}")
        self.roles = STEPS[self.step]
        self.auto = bool(self.params.get("auto", True))
        self._lock = threading.Lock()
        self.samples: list[dict[str, np.ndarray]] = []
        self.sample_ids: list[int] = []  # parallel to samples, stable when captures are removed
        self._next_id = 1
        self._previous: dict[str, np.ndarray] | None = None  # board of the previous search
        self._still_since = 0.0
        self.auto_state: str | None = None  # "moving" | "same_pose" | "ready", None without a board
        self.detected: dict[str, np.ndarray | None] = {}
        self.result: dict | None = None
        self._capture_requested = False
        self._last_capture = 0.0
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._future: Future | None = None
        self._search_size: tuple[int, int] | None = None
        self._sizes: dict[str, tuple[int, int]] = {}

    # board parameters: intrinsics use the small, extrinsics the large board (settings)
    @property
    def board(self) -> tuple[tuple[int, int], float]:
        return self._board_of(self.settings)

    def _board_of(self, s) -> tuple[tuple[int, int], float]:
        if self.step == "stereo":
            return tuple(s.extrinsic_checkerboard_size), s.extrinsic_checkerboard_square_cm
        return tuple(s.checkerboard_size), s.checkerboard_square_cm

    @property
    def min_samples(self) -> int:
        s = self.settings
        return s.calib_min_stereo_samples if self.step == "stereo" else s.calib_min_single_samples

    def on_open(self):
        self._sizes = {role: mode.size for role, mode in self.lease.modes.items()}
        self._show_fake_board()

    def _show_fake_board(self) -> None:
        scene = getattr(self.ctx.cameras, "fake_scene", None)
        if scene is not None:  # fake mode: the cameras show a checkerboard
            size, square = self.board
            scene.show_board(size, square, "both" if self.step == "stereo" else self.roles[0])

    def on_settings(self, old, new):
        if self._board_of(old) == self._board_of(new):
            return
        with self._lock:
            self._clear()
            self.detected = {}
            self._capture_requested = False
        self._show_fake_board()

    def on_close(self):
        scene = getattr(self.ctx.cameras, "fake_scene", None)
        if scene is not None:
            scene.hide_board()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _detect(self, frames: dict[str, np.ndarray], board_size) -> dict:
        out = {}
        for role in self.roles:
            gray = cv2.cvtColor(frames[role], cv2.COLOR_BGR2GRAY)
            out[role] = find_corners(gray, board_size)
        return out

    def on_frames(self, frames, dt_s):
        # fetch the result of the last search, then keep searching with the newest frame
        if self._future is not None and self._future.done():
            detected = self._future.result()
            self._future = None
            if self._search_size == self.board[0]:  # otherwise searched for a board that was changed meanwhile
                self.detected = detected
                self._maybe_capture(detected, self._search_size)
        if self._future is None:
            images = {role: frames[role][0] for role in self.roles}
            self._search_size = self.board[0]
            self._future = self._executor.submit(self._detect, images, self._search_size)

    def _px(self, value: float) -> float:
        """A pixel threshold given for 640 px image width, at the running resolution."""
        width = max((self._sizes.get(role, (640, 480))[0] for role in self.roles), default=640)
        return value * width / 640.0

    def _shift(self, a: dict[str, np.ndarray], b: dict[str, np.ndarray]) -> float:
        """How far the board moved between two detections (the larger value of the cameras)."""
        return max(corner_shift(a[role], b[role]) for role in self.roles)

    def _maybe_capture(self, detected, board_size):
        now = time.perf_counter()
        if not all(detected.get(role) is not None for role in self.roles):
            self._previous = None
            self.auto_state = None
            return
        board = {role: detected[role] for role in self.roles}
        if self._previous is None or self._shift(board, self._previous) > self._px(STILL_PX):
            self._still_since = now
        self._previous = board
        with self._lock:
            if self.board[0] != board_size:
                return
            new_pose = not self.settings.calib_require_new_pose or all(
                self._shift(board, s) >= self._px(NEW_POSE_PX) for s in self.samples
            )
            still = now - self._still_since >= STILL_S
            self.auto_state = "moving" if not still else "same_pose" if not new_pose else "ready"
            due = self.auto and still and new_pose and now - self._last_capture >= CAPTURE_INTERVAL_S
            if not (due or self._capture_requested):
                return
            self._capture_requested = False
            self._last_capture = now
            self.samples.append(board)
            self.sample_ids.append(self._next_id)
            self._next_id += 1
            self.result = None  # new data -> old result is stale

    def _clear(self) -> None:
        self.samples.clear()
        self.sample_ids.clear()
        self.result = None

    # --- actions from the UI ----------------------------------------------------------

    def action(self, name: str, payload: dict) -> dict:
        with self._lock:
            if name == "capture":
                self._capture_requested = True
                return {}
            if name == "undo":
                if self.samples:
                    self.samples.pop()
                    self.sample_ids.pop()
                self.result = None
                return {}
            if name == "clear":
                self._clear()
                return {}
            if name == "set_auto":
                self.auto = bool(payload.get("enabled", True))
                return {}
            if name == "remove":
                # remove captures by id; with a result, compute it again right away
                ids = set(payload.get("ids") or [])
                keep = [i for i, sid in enumerate(self.sample_ids) if sid not in ids]
                self.samples = [self.samples[i] for i in keep]
                self.sample_ids = [self.sample_ids[i] for i in keep]
                had_result = self.result is not None
                self.result = None
                if not had_result or len(self.samples) < self.min_samples:
                    return {}
            samples = list(zip(self.sample_ids, self.samples))
        if name in ("compute", "remove"):
            return self._compute(samples)
        if name == "apply":
            return self._apply()
        raise SessionError(f"unknown action {name!r}")

    def _compute(self, numbered) -> dict:
        """numbered: [(capture id, sample)]."""
        size, square = self.board
        numbered = [(sid, s) for sid, s in numbered if self._fits(s, size)]
        samples = [s for _sid, s in numbered]
        if len(samples) < self.min_samples:
            raise SessionError(f"at least {self.min_samples} captures needed ({len(samples)} so far)")
        if self.step == "stereo":
            calib = calibration_store.load()
            if not calib or "camA" not in calib or "camB" not in calib:
                raise SessionError("calibrate the intrinsics of both cameras first")
            calib, _warnings = adapt_calibration(calib, self._sizes)  # K for the running resolution
            res = calibrate_stereo([s["a"] for s in samples], [s["b"] for s in samples], size, square,
                                   calib, self._sizes["a"])
            result = {"rms": res.rms, "R": res.R, "T": res.T, "baseline_cm": res.baseline_cm,
                      "reordered": res.reordered}
        else:
            role = self.roles[0]
            res = calibrate_intrinsic([s[role] for s in samples], size, square, self._sizes[role])
            result = {"rms": res.rms, "K": res.K, "dist": res.dist, "image_size": res.image_size,
                      "focal_px": res.K[0][0]}
        result["quality"] = rms_quality(result["rms"])
        result["samples"] = len(samples)
        result["per_view"] = [{"id": sid, "error": err} for (sid, _s), err in zip(numbered, res.per_view)]
        with self._lock:
            self.result = result
            # Pause automatic capture - otherwise the next capture would discard the
            # result immediately, before it can be checked/applied
            self.auto = False
        return result

    @staticmethod
    def _fits(sample: dict[str, np.ndarray], size: tuple[int, int]) -> bool:
        """False only in the moment between a board change and the discarding of the captures."""
        return all(corners.size == 2 * size[0] * size[1] for corners in sample.values())

    def _apply(self) -> dict:
        with self._lock:
            result = self.result
        if result is None:
            raise SessionError("compute the calibration first")
        if self.step == "stereo":
            calibration_store.apply_stereo(result["R"], result["T"], self.settings.origin_mode)
        else:
            role = self.roles[0]
            device = next((sp.device for sp in self.lease.specs if sp.role == role), None) if self.lease else None
            calibration_store.apply_intrinsic(role, result["K"], result["dist"], result["image_size"],
                                              camera=device, rms=result["rms"])
        return {"applied": self.step}

    def telemetry(self):
        size, square = self.board
        with self._lock:
            samples = [s for s in self.samples if self._fits(s, size)]
            outlines = {role: [board_outline(s[role], size) for s in samples] for role in self.roles}
            ids = [sid for sid, s in zip(self.sample_ids, self.samples) if self._fits(s, size)]
            n = len(samples)
            result = self.result
        detected = {
            role: (None if self.detected.get(role) is None else
                   np.round(self.detected[role].reshape(-1, 2), 1).tolist())
            for role in self.roles
        }
        return {
            "step": self.step,
            "roles": list(self.roles),
            "board": {"size": list(size), "square_cm": square},
            "detected": detected,
            "samples": n,
            "min_samples": self.min_samples,
            "outlines": outlines,
            "sample_ids": ids,
            "coverage": {role: coverage(outlines[role], self._sizes.get(role, (640, 480))) for role in self.roles},
            "auto": self.auto,
            "auto_state": self.auto_state if self.auto else None,
            "result": result,
        }
