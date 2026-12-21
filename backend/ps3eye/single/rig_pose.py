"""Pose of a freely designed 3-LED rig from one camera image.

Three image points, three known LED positions: which LED is which point is
unknown (they all look the same), and P3P returns up to four mathematically
valid poses per assignment. The most plausible one is chosen:
  - all LEDs in front of the camera,
  - the rig roughly "looks" at the camera (assumption: the user looks roughly
    towards the origin = camera),
  - little sideways tilt (roll),
  - while tracking: close to the pose of the previous image.
Afterwards, from image to image only the previous pose is tracked with a few LM
steps (damps pixel noise in the geometry itself) and the assignment is kept via
the nearest points. If that no longer fits (jump, LED briefly covered), a new
search starts.

Coordinates: rig as in RigGeometry (X right, Y up, Z towards the camera, as
the camera sees it frontally); camera like OpenCV (X right, Y down, Z into the
scene). Frontally in front of the camera the rig->camera rotation is R_FRONT.
"""

import itertools
import math
from dataclasses import dataclass

import cv2
import numpy as np

R_FRONT = np.diag([1.0, -1.0, -1.0])
PERMUTATIONS = list(itertools.permutations(range(3)))
TRACK_MAX_ERROR_PX = 12.0   # mean reprojection error from which a new search starts
TRACK_MAX_SHIFT_PX = 80.0   # a point does not jump further than this between two images


@dataclass
class RigPose:
    R: np.ndarray          # rig -> camera
    t: np.ndarray          # rig origin in camera coordinates (cm)
    order: tuple           # order[i] = index of the image point of LED i
    error_px: float        # mean reprojection error

    def point(self, rig_point) -> np.ndarray:
        """Rig point in camera coordinates (OpenCV)."""
        return self.R @ np.asarray(rig_point, dtype=float) + self.t

    @property
    def forward(self) -> np.ndarray:
        return self.R @ np.array([0.0, 0.0, 1.0])

    @property
    def up(self) -> np.ndarray:
        return self.R @ np.array([0.0, 1.0, 0.0])

    def angles_deg(self) -> tuple[float, float, float]:
        """(yaw, pitch, roll) relative to "looks straight into the camera":
        yaw + = head turned to the right in the image, pitch + = up, roll + = clockwise (image)."""
        f, u = self.forward, self.up
        yaw = math.degrees(math.atan2(f[0], -f[2]))
        pitch = math.degrees(math.asin(float(np.clip(-f[1], -1.0, 1.0))))
        roll = math.degrees(math.atan2(u[0], -u[1]))
        return yaw, pitch, roll


def _angle(a, b) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return math.pi
    return math.acos(float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0)))


def _rotation_angle(Ra, Rb) -> float:
    c = (np.trace(Ra @ Rb.T) - 1.0) / 2.0
    return math.acos(float(np.clip(c, -1.0, 1.0)))


class RigPoseSolver:
    def __init__(self, K, dist, leds, refine_iterations: int = 3):
        self.K = np.asarray(K, dtype=np.float64)
        self.dist = np.asarray(dist if dist is not None else np.zeros(5), dtype=np.float64).ravel()
        self.obj = np.asarray(leds, dtype=np.float64)
        self.criteria = (cv2.TERM_CRITERIA_COUNT, int(refine_iterations), 0.0)
        self.last: RigPose | None = None

    def reset(self) -> None:
        self.last = None

    def _project(self, R, t) -> np.ndarray:
        pts, _ = cv2.projectPoints(self.obj, cv2.Rodrigues(R)[0], t.reshape(3, 1), self.K, self.dist)
        return pts.reshape(-1, 2)

    def _score(self, R, t) -> float:
        """Smaller = more plausible (see module docstring)."""
        facing = _angle(R @ np.array([0.0, 0.0, 1.0]), -t)
        roll = _angle(R @ np.array([0.0, 1.0, 0.0]), np.array([0.0, -1.0, 0.0]))
        score = facing ** 2 + 0.5 * roll ** 2
        if self.last is not None:
            score += 2.0 * _rotation_angle(R, self.last.R) ** 2 + (np.linalg.norm(t - self.last.t) / 20.0) ** 2
        return score

    def search(self, img: np.ndarray) -> RigPose | None:
        """All assignments x all P3P solutions, the most plausible one wins."""
        best, best_score = None, math.inf
        for order in PERMUTATIONS:
            pts = img[list(order)].reshape(-1, 1, 2)
            try:
                n, rvecs, tvecs = cv2.solveP3P(self.obj, pts, self.K, self.dist, flags=cv2.SOLVEPNP_P3P)
            except cv2.error:
                continue
            for rvec, tvec in zip(rvecs[:n], tvecs[:n]):
                R = cv2.Rodrigues(rvec)[0]
                t = np.asarray(tvec, dtype=float).ravel()
                if np.any((self.obj @ R.T + t)[:, 2] <= 0):
                    continue  # LED behind the camera
                score = self._score(R, t)
                if score < best_score:
                    err = float(np.mean(np.linalg.norm(self._project(R, t) - img[list(order)], axis=1)))
                    best, best_score = RigPose(R, t, order, err), score
        return best

    def _track(self, img: np.ndarray) -> RigPose | None:
        last = self.last
        predicted = self._project(last.R, last.t)
        order = min(PERMUTATIONS, key=lambda o: float(np.sum(np.linalg.norm(img[list(o)] - predicted, axis=1))))
        ordered = img[list(order)]
        if np.max(np.linalg.norm(ordered - predicted, axis=1)) > TRACK_MAX_SHIFT_PX:
            return None
        rvec, tvec = cv2.solvePnPRefineLM(
            self.obj, ordered.reshape(-1, 1, 2), self.K, self.dist,
            cv2.Rodrigues(last.R)[0], last.t.reshape(3, 1).copy(), criteria=self.criteria,
        )
        R, t = cv2.Rodrigues(rvec)[0], tvec.ravel()
        err = float(np.mean(np.linalg.norm(self._project(R, t) - ordered, axis=1)))
        if err > TRACK_MAX_ERROR_PX or np.any((self.obj @ R.T + t)[:, 2] <= 0):
            return None
        return RigPose(R, t, order, err)

    def solve(self, points) -> RigPose | None:
        """points: exactly three image points (x, y[, ...]). None if no plausible pose exists."""
        img = np.asarray([p[:2] for p in points], dtype=np.float64)
        pose = self._track(img) if self.last is not None else None
        if pose is None:
            pose = self.search(img)
        self.last = pose
        return pose


def solve_once(K, dist, leds, points) -> RigPose | None:
    """Single image without history (calibration)."""
    return RigPoseSolver(K, dist, leds).search(np.asarray([p[:2] for p in points], dtype=np.float64))


def focal_from_distance(points, leds, size, distance_cm: float, f0: float | None = None) -> float | None:
    """Focal length (px) at which the rig appears at exactly distance_cm (lens ->
    rig origin). Image centre = principal point, no distortion. The distance
    scales practically linearly with f, so the fixed-point iteration
    f <- f * target / actual converges in a few steps."""
    w, h = size
    f = f0 or float(w)
    for _ in range(8):
        K = np.array([[f, 0.0, w / 2.0], [0.0, f, h / 2.0], [0.0, 0.0, 1.0]])
        pose = solve_once(K, None, leds, points)
        if pose is None:
            return None
        dist = float(np.linalg.norm(pose.t))
        if dist <= 1e-6:
            return None
        f_new = f * distance_cm / dist
        if abs(f_new - f) < 1e-3 * f:
            return f_new
        f = f_new
    return f
