"""Swaps the roles of camera A and B in a calibration.json dict:
"camA" <-> "camB" (K, dist), as well as
    R_new = R_old^T
    T_new = -R_old^T @ T_old
(inverse of X_camB = R@X_camA + T for swapped roles), and if a world origin is
set (world.R/world.t, relative to camera A):
    R_w_new = R_old @ R_w_old
    t_w_new = T_old + R_old @ t_w_old
(derived so that the same physical point maps to the same world coordinates
before and after the swap; swapping twice = original).

Swapping the camera configs and the exclusion zones (they belong to the camera
ROLE, not the USB index) happens in the settings, not here.
"""

import numpy as np


def swap_calibration_dict(calib):
    """Pure function (no file I/O): takes a loaded calibration.json dict and
    returns a NEW dict with swapped camA/camB roles - see the module docstring
    for the derivation. Does not change calib in place."""
    R = np.array(calib["R"], dtype=np.float64)
    T = np.array(calib["T"], dtype=np.float64).reshape(3, 1)

    new_calib = dict(calib)
    new_calib["camA"] = calib["camB"]
    new_calib["camB"] = calib["camA"]
    new_calib["R"] = R.T.tolist()
    new_calib["T"] = (-R.T @ T).flatten().tolist()

    world = calib.get("world")
    if world is not None:
        R_w = np.array(world["R"], dtype=np.float64)
        t_w = np.array(world["t"], dtype=np.float64).reshape(3, 1)
        R_w_new = R @ R_w
        t_w_new = T + R @ t_w
        new_calib["world"] = {"R": R_w_new.tolist(), "t": t_w_new.flatten().tolist()}

    return new_calib


def swapped_settings(settings) -> dict:
    """Settings changes for swapping roles A <-> B: camera configs (device, mode,
    image parameters) and exclusion zones - the zones belong to the camera ROLE
    (image areas of the respective physical camera) and have to move along,
    otherwise they would end up in the wrong image after the swap."""
    return {
        "camera_a": settings.camera_b.model_dump(),
        "camera_b": settings.camera_a.model_dump(),
        "exclude_zones_a": settings.exclude_zones_b.model_dump(),
        "exclude_zones_b": settings.exclude_zones_a.model_dump(),
    }
