import json
import math
from pathlib import Path

import numpy as np
import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def data_with_setups(tmp_path, monkeypatch):
    """Every test gets its own data folder with one active setup per variant
    (without a setup nothing can be saved)."""
    from ps3eye import paths, setups

    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(paths, "_selected_setups", {})
    for variant in ("dual", "single"):
        setups.set_active(variant, setups.create(variant, "Test"))
    return tmp_path


def _rot_y(deg):
    a = math.radians(deg)
    return [[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0], [-math.sin(a), 0.0, math.cos(a)]]


@pytest.fixture
def real_calib():
    """Real stereo calibration (with world origin)."""
    with open(FIXTURES / "dual_calibration.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def synthetic_calib():
    """Ideal cameras without distortion: B stands 150 cm to the right of A,
    turned towards A by 40 degrees - both see the area ~3 m in front of camera A."""
    K = [[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]]
    R = np.array(_rot_y(40.0))
    cam_b_in_a = np.array([[150.0], [0.0], [0.0]])
    T = (-R @ cam_b_in_a).flatten().tolist()
    return {
        "cam_res": "LARGE",
        "image_size": [640, 480],
        "camA": {"K": K, "dist": [0.0] * 5},
        "camB": {"K": K, "dist": [0.0] * 5},
        "R": R.tolist(),
        "T": T,
    }


@pytest.fixture
def synthetic_calib_with_world(synthetic_calib):
    calib = dict(synthetic_calib)
    calib["world"] = {"R": _rot_y(15.0), "t": [10.0, -20.0, 250.0]}
    return calib


@pytest.fixture
def raised_calib(synthetic_calib):
    """Like synthetic_calib, but camera B 80 cm higher than A. With both cameras
    at the same height, horizontal edges would be (almost) degenerate - the edge
    would lie almost in a plane through both camera centres."""
    R = np.array(synthetic_calib["R"])
    calib = dict(synthetic_calib)
    calib["T"] = (-R @ np.array([[150.0], [-80.0], [0.0]])).flatten().tolist()  # OpenCV: y down
    return calib
