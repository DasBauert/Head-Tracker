"""Computes the 3D position (in cm) from the marker's 2D pixel positions in
both camera images via linear triangulation.

Per frame:
  1. Remove the distortion (cv2.undistortPoints), per camera with its own
     intrinsics (K, dist) from the calibration.
  2. cv2.triangulatePoints with the projection matrices P_a, P_b gives the 3D
     point in camera A's reference frame (P_a = K_a * [I|0]).
  3. Transformation into the output coordinate system:
     - If the calibration defines a world origin ("world" in
       calibration.json), it is transformed there (independent of origin_mode).
     - Otherwise origin_mode determines where the origin lies (the axis
       directions stay aligned with camera A in all cases):
         "midpoint" - midpoint between camera A and camera B (default)
         "cam_a"    - at camera A itself
         "cam_b"    - at camera B itself
       Camera B relative to A follows from -R^T @ T (inverse of
       X_b = R @ X_a + T for X_a = 0), already known from R/T - no extra
       calibration step needed.
  4. Flip the Y sign: OpenCV camera coordinates have Y positive DOWN (image
     coordinate convention) - for the protocol/Unity Y should be positive UP
     like everywhere else in the project.
"""

import math
from dataclasses import dataclass

import numpy as np
import cv2

ORIGIN_MODES = ("midpoint", "cam_a", "cam_b")


@dataclass(frozen=True)
class PairCheck:
    """Result of Triangulator.triangulate_checked."""
    point: tuple[float, float, float] | None  # world coordinates, None if not finite
    depth_a_cm: float
    depth_b_cm: float
    error_px: float  # reprojection error, inf if not computable

    def valid(self, max_error_px: float) -> bool:
        """Can be the same point: in front of both cameras and, if max_error_px > 0,
        reprojected within max_error_px."""
        return (self.point is not None and self.depth_a_cm > 0.0 and self.depth_b_cm > 0.0
                and math.isfinite(self.error_px) and (max_error_px <= 0.0 or self.error_px <= max_error_px))


class Triangulator:
    def __init__(self, calib, origin_mode="midpoint"):
        if origin_mode not in ORIGIN_MODES:
            raise ValueError(f"origin_mode must be one of {ORIGIN_MODES}, not {origin_mode!r}")

        self.K_a = np.array(calib["camA"]["K"], dtype=np.float64)
        self.dist_a = np.array(calib["camA"]["dist"], dtype=np.float64)
        self.K_b = np.array(calib["camB"]["K"], dtype=np.float64)
        self.dist_b = np.array(calib["camB"]["dist"], dtype=np.float64)

        self.R = np.array(calib["R"], dtype=np.float64)
        self.T = np.array(calib["T"], dtype=np.float64).reshape(3, 1)

        self.P_a = self.K_a @ np.hstack([np.eye(3), np.zeros((3, 1))])
        self.P_b = self.K_b @ np.hstack([self.R, self.T])

        world = calib.get("world")
        if world is not None:
            self.R_w = np.array(world["R"], dtype=np.float64)
            self.t_w = np.array(world["t"], dtype=np.float64).reshape(3, 1)
        else:
            cam_b_in_a = -self.R.T @ self.T
            self.R_w = np.eye(3)
            if origin_mode == "midpoint":
                self.t_w = cam_b_in_a / 2.0
            elif origin_mode == "cam_b":
                self.t_w = cam_b_in_a
            else:  # "cam_a"
                self.t_w = np.zeros((3, 1))

        # Camera position A/B in the output coordinate system, for cases where a
        # camera itself is needed as a reference point (e.g. head geometry:
        # "gaze direction = from marker A towards camera A"). Camera A lies at
        # [0,0,0] in raw camera-A coordinates, camera B at cam_b_in_a - apply the
        # same origin transformation as in triangulate().
        cam_b_in_a = -self.R.T @ self.T
        self.cam_a_pos_cm = self.raw_to_world(np.zeros((3, 1)))
        self.cam_b_pos_cm = self.raw_to_world(cam_b_in_a)

    def raw_to_world(self, point_cam_a_frame):
        """point_cam_a_frame: 3x1 point in raw camera-A coordinates. Returns
        (x_cm, y_cm, z_cm) in the output coordinate system (same transformation
        as triangulate(), but without a preceding triangulation - for already
        known points like camera centres)."""
        world_point = self.R_w.T @ (point_cam_a_frame - self.t_w)
        return float(world_point[0, 0]), float(-world_point[1, 0]), float(world_point[2, 0])

    def world_to_raw(self, world_point) -> np.ndarray:
        """Inverse of raw_to_world: (x, y, z) cm in the output system -> 3x1 raw camera-A point."""
        x, y, z = world_point
        return self.R_w @ np.array([[x], [-y], [z]], dtype=np.float64) + self.t_w

    def triangulate_raw(self, pt_a, pt_b):
        """Raw triangulation: returns the 3D point (3x1) in raw camera-A
        coordinates (the reference frame of P_a/P_b, before world origin/Y flip)
        - shared basis of triangulate() and camera_depths().

        Also used directly from outside: the world-origin calibration builds
        R_w/t_w in exactly this reference frame, so it needs the clicked points
        BEFORE the world transformation."""
        pa = np.array([[[pt_a[0], pt_a[1]]]], dtype=np.float64)
        pb = np.array([[[pt_b[0], pt_b[1]]]], dtype=np.float64)

        pa_undist = cv2.undistortPoints(pa, self.K_a, self.dist_a, P=self.K_a).reshape(2, 1)
        pb_undist = cv2.undistortPoints(pb, self.K_b, self.dist_b, P=self.K_b).reshape(2, 1)

        point_4d = cv2.triangulatePoints(self.P_a, self.P_b, pa_undist, pb_undist)
        return (point_4d[:3] / point_4d[3]).reshape(3, 1)

    def triangulate(self, pt_a, pt_b):
        """pt_a, pt_b: (x, y) pixel positions of the marker in camera A/B.
        Returns (x_cm, y_cm, z_cm) in the world coordinate system."""
        point_3d = self.triangulate_raw(pt_a, pt_b)
        return self.raw_to_world(point_3d)

    def triangulate_checked(self, pt_a, pt_b) -> "PairCheck":
        """triangulate() plus what tells whether both pixels can show the same
        point: its depth in both cameras and the reprojection error (largest
        distance in pixels between the observed and the reprojected position, with
        distortion). Two blobs that are not the same marker (a distractor in one
        camera) do not lie on each other's epipolar line and give a large error, or
        a point behind a camera; parallel rays give non-finite values."""
        point_cam_a = self.triangulate_raw(pt_a, pt_b)
        if not np.all(np.isfinite(point_cam_a)):
            return PairCheck(None, math.nan, math.nan, math.inf)
        point_cam_b = self.R @ point_cam_a + self.T
        zero3 = np.zeros(3)
        proj_a, _ = cv2.projectPoints(point_cam_a.reshape(1, 1, 3), zero3, zero3, self.K_a, self.dist_a)
        proj_b, _ = cv2.projectPoints(point_cam_b.reshape(1, 1, 3), zero3, zero3, self.K_b, self.dist_b)
        error = max(math.dist(proj_a.ravel(), pt_a[:2]), math.dist(proj_b.ravel(), pt_b[:2]))
        if not math.isfinite(error):
            error = math.inf
        return PairCheck(self.raw_to_world(point_cam_a), float(point_cam_a[2, 0]), float(point_cam_b[2, 0]), error)

    def camera_depths(self, pt_a, pt_b):
        """Triangulated depth (Z, distance along the optical axis) in EACH camera
        separately, independent of the chosen world origin/axes. Useful for
        perspective size computations, e.g. a pixel radius for a desired real cm
        value in a camera image (see dual/dataset.py) - the raw depth is enough
        for that, no world transformation needed.
        Returns (depth_a_cm, depth_b_cm)."""
        point_cam_a = self.triangulate_raw(pt_a, pt_b)
        point_cam_b = self.R @ point_cam_a + self.T
        return float(point_cam_a[2, 0]), float(point_cam_b[2, 0])

    def project_to_cameras(self, world_point):
        """Inverts triangulate(): takes a point in the same output coordinate
        system (e.g. the computed eye position from eye_position.py) and projects
        it back into 2D pixel coordinates of both cameras - for the overlay (e.g.
        drawing the eye position into the camera image).
        Returns (pt_a, pt_b), each (x, y) in pixels."""
        x, y, z = world_point
        # Undo the Y flip from triangulate() (the output is Y-up positive,
        # internally everything uses OpenCV's Y-down positive).
        internal_world = np.array([[x], [-y], [z]], dtype=np.float64)
        # Undo the origin translation/rotation -> point in raw camera-A
        # coordinates (the reference frame of P_a/P_b).
        point_cam_a = self.R_w @ internal_world + self.t_w
        point_cam_b = self.R @ point_cam_a + self.T

        zero3 = np.zeros(3)
        pt_a, _ = cv2.projectPoints(point_cam_a.reshape(1, 1, 3), zero3, zero3, self.K_a, self.dist_a)
        pt_b, _ = cv2.projectPoints(point_cam_b.reshape(1, 1, 3), zero3, zero3, self.K_b, self.dist_b)
        return (float(pt_a[0, 0, 0]), float(pt_a[0, 0, 1])), (float(pt_b[0, 0, 0]), float(pt_b[0, 0, 1]))
