"""Measure head-local offsets: marker_b_local_offset_cm (marker B relative to
A) and marker_to_eye_offset_cm (eyes relative to marker A), both in head
coordinates (x right, y up, z forward).

The missing head orientation comes for free when the person looks exactly at
camera A (head not tilted sideways): gaze direction = marker A -> camera A,
"no roll" gives the remaining axes - the same look-at basis as
eye_position.estimate_eye_position().
"""

import numpy as np

from .eye_position import WORLD_UP


def look_at_camera_rotation(marker_a_pos, cam_a_pos) -> np.ndarray | None:
    """3x3 head->world (columns: right, up, forward). None if camera A lies
    exactly vertically above/below marker A (degenerate)."""
    marker_a = np.asarray(marker_a_pos, dtype=np.float64)
    to_cam = np.asarray(cam_a_pos, dtype=np.float64) - marker_a
    dist = np.linalg.norm(to_cam)
    if dist < 1e-6:
        return None
    forward = to_cam / dist
    right = np.cross(WORLD_UP, forward)
    norm = np.linalg.norm(right)
    if norm < 1e-6:
        return None
    right /= norm
    up = np.cross(forward, right)
    return np.column_stack([right, up, forward])


def to_head_local(r_head: np.ndarray, world_vector) -> list[float]:
    """World vector (e.g. marker A -> marker B) in head coordinates."""
    return (r_head.T @ np.asarray(world_vector, dtype=np.float64)).tolist()
