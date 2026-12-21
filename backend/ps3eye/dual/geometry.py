"""Adapt the calibration to the running cameras and compute the camera
geometry for the UI (3D scene, key figures)."""

import copy
import math

import numpy as np

from .triangulate import Triangulator

ROLE_KEYS = {"a": "camA", "b": "camB"}


def adapt_calibration(calib: dict, sizes: dict[str, tuple[int, int]]) -> tuple[dict, list[str]]:
    """Scales the intrinsics (K) of every camera to its actual image size if it
    runs at a different resolution than calibrated.

    With the same aspect ratio (e.g. 640x480 -> 320x240) this is exact: focal
    length and principal point scale linearly with the resolution. With a
    different aspect ratio the camera usually crops a different part of the
    sensor - then it is scaled anyway, but with a warning (recalibrate).
    Distortion coefficients are resolution independent.

    Returns (adapted copy, warnings)."""
    calib_size = tuple(calib.get("image_size") or (640, 480))
    adapted = copy.deepcopy(calib)
    warnings = []
    for role, size in sizes.items():
        key = ROLE_KEYS[role]
        cam_size = tuple(calib[key].get("image_size") or calib_size)
        if tuple(size) == cam_size:
            continue
        sx, sy = size[0] / cam_size[0], size[1] / cam_size[1]
        if abs(sx - sy) > 1e-3:
            warnings.append(
                f"camera {role.upper()} runs at {size[0]}x{size[1]} but was calibrated at "
                f"{cam_size[0]}x{cam_size[1]} (different aspect ratio) - recalibrate for accurate tracking"
            )
        K = np.array(calib[key]["K"], dtype=np.float64)
        K[0, 0] *= sx
        K[0, 2] *= sx
        K[1, 1] *= sy
        K[1, 2] *= sy
        adapted[key]["K"] = K.tolist()
        adapted[key]["image_size"] = list(size)
    return adapted, warnings


def _direction_to_world(tri: Triangulator, d_raw: np.ndarray) -> list[float]:
    """Direction (without translation) from raw camera-A coordinates into the
    output system - same rotation and Y flip as Triangulator.raw_to_world."""
    d = tri.R_w.T @ d_raw.reshape(3, 1)
    return [float(d[0, 0]), float(-d[1, 0]), float(d[2, 0])]


def camera_geometry(calib: dict, origin_mode: str = "midpoint") -> dict:
    """Key figures (baseline, angle) plus the pose of both cameras in the world
    coordinate system (Y up) for the 3D view."""
    tri = Triangulator(calib, origin_mode=origin_mode)
    R = tri.R
    T = tri.T.flatten()

    baseline_cm = float(np.linalg.norm(T))
    angle_deg = float(np.degrees(np.arccos(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))))
    image_size = calib.get("image_size") or [640, 480]

    def camera(role: str, center, rot_to_a: np.ndarray) -> dict:
        K = calib[ROLE_KEYS[role]]["K"]
        w, h = calib[ROLE_KEYS[role]].get("image_size") or image_size
        return {
            "position": list(center),
            # gaze direction (+Z of the camera) and camera up (-Y in OpenCV) in world coordinates
            "forward": _direction_to_world(tri, rot_to_a @ np.array([0.0, 0.0, 1.0])),
            "up": _direction_to_world(tri, rot_to_a @ np.array([0.0, -1.0, 0.0])),
            "hfov_deg": float(math.degrees(2 * math.atan(w / 2.0 / K[0][0]))),
            "vfov_deg": float(math.degrees(2 * math.atan(h / 2.0 / K[1][1]))),
        }

    return {
        "baseline_cm": baseline_cm,
        "angle_deg": angle_deg,
        "has_world_origin": "world" in calib,
        "origin_mode": origin_mode,
        "camera_a": camera("a", tri.cam_a_pos_cm, np.eye(3)),
        # camera-B axes in raw A coordinates: X_a = R^T X_b
        "camera_b": camera("b", tri.cam_b_pos_cm, R.T),
    }
