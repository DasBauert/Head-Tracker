"""Estimates the eye position (midpoint between the eyes) from the tracked
marker position (headband), assuming the head is always oriented towards a
known target point in the room (e.g. the centre of the display, setting
target_point_cm).

Why this assumption is needed: the two-camera triangulation only delivers ONE
3D point (the marker centroid), no head ORIENTATION (unlike the single IR
variant, which gets the full pose from 3 LEDs). Without orientation the fixed
offset marker->eyes (measured in head-local coordinates) cannot be rotated into
world coordinates. The assumption "the head always looks at the target point"
replaces the missing measurement: marker position and target point give a
plausible gaze direction, and from it (with the additional assumption "no
roll", i.e. upright head without sideways tilt) a complete head orientation.

Geometry (look-at basis, as usual in 3D engines/camera rigs):
  forward = normalize(target - marker_pos)         # gaze direction
  right   = normalize(cross(world_up, forward))     # head right
  up      = cross(forward, right)                   # head up (from the roll=0 assumption)
  eye_pos = marker_pos + right*offset.x + up*offset.y + forward*offset.z

offset (setting marker_to_eye_offset_cm) is the fixed offset from the marker
to the eyes IN HEAD-LOCAL coordinates (x=right, y=up, z=forward in gaze
direction) - measure it once on your own head/headband (e.g. the headband sits
slightly above and in front of the eyes -> offset=(0, -8, 2)).
"""

import numpy as np

WORLD_UP = np.array([0.0, 1.0, 0.0])


def estimate_eye_position(marker_pos, target_point, marker_to_eye_offset):
    """marker_pos, target_point, marker_to_eye_offset: each (x, y, z) in cm,
    marker_to_eye_offset in head-local coordinates (see module docstring).

    Returns (x_cm, y_cm, z_cm) of the estimated eye position in world
    coordinates, or None if the gaze direction is degenerate (head exactly
    vertically above/below the target point - "right" no longer unique, or
    head exactly on the target point)."""
    marker = np.array(marker_pos, dtype=np.float64)
    target = np.array(target_point, dtype=np.float64)
    offset = np.array(marker_to_eye_offset, dtype=np.float64)

    to_target = target - marker
    dist = np.linalg.norm(to_target)
    if dist < 1e-6:
        return None
    forward = to_target / dist

    right_unnorm = np.cross(WORLD_UP, forward)
    right_norm = np.linalg.norm(right_unnorm)
    if right_norm < 1e-6:
        return None
    right = right_unnorm / right_norm

    up = np.cross(forward, right)

    eye_pos = marker + right * offset[0] + up * offset[1] + forward * offset[2]
    return float(eye_pos[0]), float(eye_pos[1]), float(eye_pos[2])


def look_at_rotation(marker_pos, target_point):
    """Head->world rotation (columns: right, up, forward) of the assumption
    "looks at the target, no roll" - the same basis as in
    estimate_eye_position(). None for degenerate geometry."""
    forward = np.array(target_point, dtype=np.float64) - np.array(marker_pos, dtype=np.float64)
    dist = np.linalg.norm(forward)
    if dist < 1e-6:
        return None
    forward /= dist
    right = np.cross(WORLD_UP, forward)
    if np.linalg.norm(right) < 1e-6:
        return None
    right /= np.linalg.norm(right)
    return np.column_stack([right, np.cross(forward, right), forward])


def head_rotation_two_markers(marker_a_pos, marker_b_pos, marker_b_local_offset):
    """Head->world rotation from both markers (see _solve_head_rotation)."""
    return _solve_head_rotation(marker_a_pos, marker_b_pos, marker_b_local_offset)


def _solve_head_rotation(marker_a_pos, marker_b_pos, marker_b_local_offset):
    """Core of the two-marker method (see estimate_eye_position_two_markers for
    the full explanation): determines the 3x3 rotation matrix head->world from
    the measured marker A->B direction and the assumption "no roll" (head not
    tilted sideways relative to gravity).

    Geometry: build an orthonormal 3-axis basis each from (marker_local_offset,
    WORLD_UP) and (measured world vector, world up) (2nd axis via Gram-Schmidt,
    3rd via cross product) and determine the rotation mapping one basis onto
    the other - the standard way of determining a rotation from 2 known vector
    correspondences (similar to the Kabsch algorithm).

    Returns the 3x3 matrix, or None for degenerate geometry (markers A/B
    coincide, or the marker connection axis already lies exactly on the world
    up axis - a rare edge case)."""
    marker_a = np.array(marker_a_pos, dtype=np.float64)
    marker_b = np.array(marker_b_pos, dtype=np.float64)
    local_offset = np.array(marker_b_local_offset, dtype=np.float64)

    v_world_raw = marker_b - marker_a
    v_world_norm = np.linalg.norm(v_world_raw)
    local_norm = np.linalg.norm(local_offset)
    if v_world_norm < 1e-6 or local_norm < 1e-6:
        return None
    v_world = v_world_raw / v_world_norm
    v_local = local_offset / local_norm

    world_ref_raw = WORLD_UP - np.dot(WORLD_UP, v_world) * v_world
    local_ref_raw = WORLD_UP - np.dot(WORLD_UP, v_local) * v_local
    world_ref_norm = np.linalg.norm(world_ref_raw)
    local_ref_norm = np.linalg.norm(local_ref_raw)
    if world_ref_norm < 1e-6 or local_ref_norm < 1e-6:
        return None
    world_ref = world_ref_raw / world_ref_norm
    local_ref = local_ref_raw / local_ref_norm

    world_third = np.cross(v_world, world_ref)
    local_third = np.cross(v_local, local_ref)

    r_local = np.column_stack([v_local, local_ref, local_third])
    r_world = np.column_stack([v_world, world_ref, world_third])
    return r_world @ r_local.T


def estimate_eye_position_two_markers(marker_a_pos, marker_b_pos, marker_b_local_offset, eye_offset_from_a):
    """Like estimate_eye_position(), but without the "looks at the target"
    assumption: instead uses a SECOND, differently coloured marker (B) whose
    fixed position relative to marker A on the head is known
    (marker_b_local_offset, in head-local coordinates) to compute the actual
    head orientation from the measured 3D positions instead of assuming it.

    Why a (smaller) assumption is still needed: the measured vector marker A ->
    marker B only fixes 2 of the 3 rotational degrees of freedom (the direction
    of this one vector) - the third (rotation exactly around this connecting
    axis) stays undetermined, no matter how precisely or with how many cameras
    it is measured (2 points in space simply contain no information about the
    twist around their own connecting axis - like a pencil rotated around its
    long axis: both ends do not move). For that "head not tilted sideways
    relative to gravity" is assumed (a much weaker assumption than "always
    looks at the target").

    Returns (x_cm, y_cm, z_cm) of the estimated eye position in world
    coordinates, or None for degenerate geometry (see _solve_head_rotation)."""
    marker_a = np.array(marker_a_pos, dtype=np.float64)
    r_head = _solve_head_rotation(marker_a_pos, marker_b_pos, marker_b_local_offset)
    if r_head is None:
        return None

    eye_pos = marker_a + r_head @ np.array(eye_offset_from_a, dtype=np.float64)
    return float(eye_pos[0]), float(eye_pos[1]), float(eye_pos[2])


def estimate_head_yaw_deg(marker_a_pos, marker_b_pos, marker_b_local_offset):
    """Pure debug/display value: yaw angle (rotation around world up) of the head
    in degrees, from the same two-marker rotation as
    estimate_eye_position_two_markers(). 0 degrees = head-local gaze direction
    (z axis, see the marker_to_eye_offset_cm convention) points along world +Z,
    the angle grows clockwise seen from above (towards +X).

    Returns the angle in degrees, or None for degenerate geometry."""
    r_head = _solve_head_rotation(marker_a_pos, marker_b_pos, marker_b_local_offset)
    if r_head is None:
        return None
    forward_world = r_head @ np.array([0.0, 0.0, 1.0])
    return float(np.degrees(np.arctan2(forward_world[0], forward_world[2])))
