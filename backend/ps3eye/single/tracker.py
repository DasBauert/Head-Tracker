"""Tracking logic of the single-camera IR variant, without camera/windows/network.

Find three bright LEDs, determine the rig pose (rig_pose.py: free LED
arrangement, automatic assignment), compute the position of the configured
tracked point (e.g. between the eyes) from it, reject outliers, One-Euro
filter. Same packet format as the dual variant.

Output coordinates of the tracked point: X right, Y up, Z = distance from the
camera (cm). X = 0 / Y = 0 is the tracked point on the camera axis.
"""

import math
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from ..common.smoothing import OneEuroFilter
from .led_detect import detect_leds
from .rig_pose import RigPose, RigPoseSolver
from .settings import SingleSettings

Pt = tuple[float, float]


@dataclass
class SingleResult:
    points: list = field(default_factory=list)  # all detected bright blobs (x, y, area)
    leds: list | None = None        # image point per rig LED (order as in the settings)
    tracked_px: Pt | None = None    # tracked point projected into the image
    pose: tuple | None = None       # tracked point raw (accepted), cm
    send: tuple | None = None       # filtered = what goes out via UDP
    yaw_deg: float | None = None
    pitch_deg: float | None = None
    roll_deg: float | None = None
    error_px: float | None = None   # mean reprojection error of the pose
    rejected: bool = False
    jump_cm: float | None = None

    @property
    def detected(self) -> bool:
        return self.leds is not None

    def to_dict(self) -> dict:
        return asdict(self)


def camera_point_to_output(p_cam) -> tuple[float, float, float]:
    """OpenCV camera coordinates -> output (Y up)."""
    return float(p_cam[0]), float(-p_cam[1]), float(p_cam[2])


class SingleTracker:
    def __init__(self, calib: dict, settings: SingleSettings):
        """calib: {"K": 3x3, "dist": [...]} for the running resolution."""
        self.K = np.asarray(calib["K"], dtype=float)
        self.dist = np.asarray(calib.get("dist") or np.zeros(5), dtype=float)
        self.settings = settings
        self.solver = RigPoseSolver(self.K, self.dist, settings.rig.leds, settings.pose_refine_iterations)
        self.filters = [OneEuroFilter(settings.filter_min_cutoff, settings.filter_beta) for _ in range(3)]
        self.last_pose = None
        self.consecutive_rejects = 0

    def update_settings(self, s: SingleSettings) -> None:
        old = self.settings
        if old.rig.leds != s.rig.leds or old.pose_refine_iterations != s.pose_refine_iterations:
            self.solver = RigPoseSolver(self.K, self.dist, s.rig.leds, s.pose_refine_iterations)
            self.last_pose = None
        for f in self.filters:
            f.min_cutoff = s.filter_min_cutoff
            f.beta = s.filter_beta
        self.settings = s

    def detect(self, frame_bgr) -> list:
        s = self.settings
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        return [(float(x), float(y), float(a)) for x, y, a in detect_leds(gray, s.threshold, s.min_blob_area,
                                                                         s.max_blob_area)]

    def _lost(self, r: SingleResult) -> SingleResult:
        self.solver.reset()
        self.last_pose = None
        self.consecutive_rejects = 0
        for f in self.filters:
            f.reset()
        return r

    def _describe(self, r: SingleResult, pose: RigPose) -> None:
        img = np.asarray([p[:2] for p in r.points[:3]])
        r.leds = [[float(v) for v in img[i]] for i in pose.order]
        tracked = pose.point(self.settings.rig.tracked_point)
        px, _ = cv2.projectPoints(tracked.reshape(1, 3), np.zeros(3), np.zeros(3), self.K, self.dist)
        r.tracked_px = tuple(float(v) for v in px.ravel())
        r.yaw_deg, r.pitch_deg, r.roll_deg = pose.angles_deg()
        r.error_px = pose.error_px

    def process(self, frame_bgr, dt_s: float) -> SingleResult:
        s = self.settings
        r = SingleResult(points=self.detect(frame_bgr))
        if len(r.points) < 3:
            return self._lost(r)  # reassign and do not check against the old position

        # detect_leds sorts by brightness/size - the three largest are the LEDs
        pose = self.solver.solve(r.points[:3])
        if pose is None:
            return self._lost(r)
        self._describe(r, pose)
        point = camera_point_to_output(pose.point(s.rig.tracked_point))

        if self.last_pose is not None:
            r.jump_cm = math.dist(point, self.last_pose)
            if (r.jump_cm > s.max_jump_cm_per_s * max(dt_s, 1e-3)
                    and self.consecutive_rejects < s.max_consecutive_rejects):
                self.consecutive_rejects += 1
                r.rejected = True
                return r
            self.consecutive_rejects = 0
        self.last_pose = point
        r.pose = point
        r.send = tuple(f.update(v, dt_s) for f, v in zip(self.filters, point))
        return r
