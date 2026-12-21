import numpy as np
import pytest

from ps3eye.dual.swap import swap_calibration_dict
from ps3eye.dual.triangulate import Triangulator


@pytest.mark.parametrize("calib_name", ["synthetic_calib", "synthetic_calib_with_world", "real_calib"])
def test_double_swap_is_identity(request, calib_name):
    calib = request.getfixturevalue(calib_name)
    twice = swap_calibration_dict(swap_calibration_dict(calib))
    for key in ("R", "T"):
        assert np.allclose(twice[key], calib[key])
    assert twice["camA"] == calib["camA"]
    if "world" in calib:
        assert np.allclose(twice["world"]["R"], calib["world"]["R"])
        assert np.allclose(twice["world"]["t"], calib["world"]["t"])


def test_swap_does_not_mutate_input(synthetic_calib_with_world):
    before = {k: v for k, v in synthetic_calib_with_world.items()}
    swap_calibration_dict(synthetic_calib_with_world)
    assert synthetic_calib_with_world == before


def test_same_physical_point_after_swap(synthetic_calib_with_world):
    """The same point, triangulated from the (swapped) pixel pairs, must give the
    same world coordinates before and after the swap."""
    tri = Triangulator(synthetic_calib_with_world)
    swapped = Triangulator(swap_calibration_dict(synthetic_calib_with_world))
    for world in [(0.0, 0.0, 0.0), (30.0, 20.0, -40.0)]:
        pt_a, pt_b = tri.project_to_cameras(world)
        assert swapped.triangulate(pt_b, pt_a) == pytest.approx(world, abs=1e-6)
