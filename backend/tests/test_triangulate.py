import numpy as np
import pytest

from ps3eye.dual.triangulate import ORIGIN_MODES, Triangulator

RAW_POINTS = [(0.0, 0.0, 300.0), (40.0, -25.0, 250.0), (-30.0, 30.0, 400.0)]


@pytest.mark.parametrize("origin_mode", ORIGIN_MODES)
def test_roundtrip_project_then_triangulate(synthetic_calib, origin_mode):
    tri = Triangulator(synthetic_calib, origin_mode=origin_mode)
    for raw in RAW_POINTS:
        world = tri.raw_to_world(np.array(raw).reshape(3, 1))
        pt_a, pt_b = tri.project_to_cameras(world)
        assert tri.triangulate(pt_a, pt_b) == pytest.approx(world, abs=1e-6)


def test_roundtrip_with_world_origin(synthetic_calib_with_world):
    tri = Triangulator(synthetic_calib_with_world)
    for raw in RAW_POINTS:
        world = tri.raw_to_world(np.array(raw).reshape(3, 1))
        assert tri.triangulate(*tri.project_to_cameras(world)) == pytest.approx(world, abs=1e-6)


def test_roundtrip_real_calibration(real_calib):
    tri = Triangulator(real_calib)
    w, h = real_calib["image_size"]

    def visible(pt):
        return 0 <= pt[0] < w and 0 <= pt[1] < h

    # Only points that lie in BOTH images - outside the image the distortion
    # model is not valid (and tracking never happens there).
    candidates = [(x, y, z) for x in (-40.0, 0.0, 40.0) for y in (-30.0, 0.0, 30.0) for z in (150.0, 200.0, 250.0)]
    checked = 0
    for world in candidates:
        pt_a, pt_b = tri.project_to_cameras(world)
        if not (visible(pt_a) and visible(pt_b)):
            continue
        assert min(tri.camera_depths(pt_a, pt_b)) > 0
        assert tri.triangulate(pt_a, pt_b) == pytest.approx(world, abs=1e-2)
        checked += 1
    assert checked >= 3


def test_origin_modes_place_cameras(synthetic_calib):
    a = Triangulator(synthetic_calib, origin_mode="cam_a")
    b = Triangulator(synthetic_calib, origin_mode="cam_b")
    mid = Triangulator(synthetic_calib, origin_mode="midpoint")
    assert a.cam_a_pos_cm == pytest.approx((0.0, 0.0, 0.0))
    assert a.cam_b_pos_cm == pytest.approx((150.0, 0.0, 0.0))
    assert b.cam_b_pos_cm == pytest.approx((0.0, 0.0, 0.0))
    assert mid.cam_a_pos_cm == pytest.approx((-75.0, 0.0, 0.0))


def test_y_axis_points_up(synthetic_calib):
    tri = Triangulator(synthetic_calib, origin_mode="cam_a")
    # OpenCV Y down: a raw point with negative y lies above the camera
    world = tri.raw_to_world(np.array([[0.0], [-50.0], [300.0]]))
    assert world[1] == pytest.approx(50.0)


def test_camera_depths(synthetic_calib):
    tri = Triangulator(synthetic_calib, origin_mode="cam_a")
    pt_a, pt_b = tri.project_to_cameras((0.0, 0.0, 300.0))
    depth_a, depth_b = tri.camera_depths(pt_a, pt_b)
    assert depth_a == pytest.approx(300.0, abs=1e-6)
    assert depth_b > 0


def test_invalid_origin_mode(synthetic_calib):
    with pytest.raises(ValueError):
        Triangulator(synthetic_calib, origin_mode="nowhere")
