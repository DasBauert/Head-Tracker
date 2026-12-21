import math

import numpy as np
import pytest

from ps3eye.dual.eye_position import (
    estimate_eye_position,
    estimate_eye_position_two_markers,
    estimate_head_yaw_deg,
)


def _yaw_matrix(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0], [-math.sin(a), 0.0, math.cos(a)]])


def test_eye_moves_toward_target():
    # head at z=100 looks at the origin (gaze direction -Z): "forward" = -Z
    eye = estimate_eye_position((0.0, 0.0, 100.0), (0.0, 0.0, 0.0), (0.0, 0.0, 10.0))
    assert eye == pytest.approx((0.0, 0.0, 90.0))


def test_eye_offset_up_and_right():
    # gaze direction +Z: head right = world -X (cross(up, forward) = (1,0,0) x ... )
    eye = estimate_eye_position((0.0, 0.0, 0.0), (0.0, 0.0, 100.0), (0.0, -5.0, 0.0))
    assert eye == pytest.approx((0.0, -5.0, 0.0))
    right = estimate_eye_position((0.0, 0.0, 0.0), (0.0, 0.0, 100.0), (1.0, 0.0, 0.0))
    assert right == pytest.approx((1.0, 0.0, 0.0))


@pytest.mark.parametrize("target", [(0.0, 0.0, 0.0), (0.0, -50.0, 0.0)])
def test_degenerate_returns_none(target):
    # target = marker, or target exactly vertically below the marker
    assert estimate_eye_position((0.0, 0.0, 0.0), target, (0.0, 0.0, 1.0)) is None


@pytest.mark.parametrize("yaw", [0.0, 30.0, -75.0, 120.0])
def test_two_markers_recovers_yaw_and_eye(yaw):
    b_local = (-0.1, -5.1, 7.8)
    eye_local = (-1.2, -19.8, 19.9)
    r = _yaw_matrix(yaw)
    marker_a = np.array([20.0, 150.0, -80.0])
    marker_b = marker_a + r @ np.array(b_local)

    assert estimate_head_yaw_deg(marker_a, marker_b, b_local) == pytest.approx(yaw, abs=1e-6)
    eye = estimate_eye_position_two_markers(marker_a, marker_b, b_local, eye_local)
    assert eye == pytest.approx(tuple(marker_a + r @ np.array(eye_local)), abs=1e-6)


def test_two_markers_degenerate():
    assert estimate_eye_position_two_markers((0, 0, 0), (0, 0, 0), (0, 1, 1), (0, 0, 1)) is None
    assert estimate_head_yaw_deg((0, 0, 0), (0, 5, 0), (0, 5, 0)) is None


def test_head_rotations_match_eye_estimates():
    from ps3eye.dual.eye_position import head_rotation_two_markers, look_at_rotation

    marker, target, offset = (10.0, 20.0, 80.0), (0.0, 0.0, 0.0), (1.0, -8.0, 2.0)
    rot = look_at_rotation(marker, target)
    assert np.allclose(rot.T @ rot, np.eye(3))
    assert np.allclose(np.add(marker, rot @ offset), estimate_eye_position(marker, target, offset))
    b, local_b = (14.0, 21.0, 79.0), (4.0, 1.0, -1.0)
    rot2 = head_rotation_two_markers(marker, b, local_b)
    assert np.allclose(np.add(marker, rot2 @ offset), estimate_eye_position_two_markers(marker, b, local_b, offset))
