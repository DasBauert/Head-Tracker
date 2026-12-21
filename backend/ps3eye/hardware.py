"""Connects settings with cameras: which cameras a variant opens, with which
image parameters, and whether real or fake cameras are used."""

import json
import math

import numpy as np

from . import paths
from .common.camera import CameraSpec, FakeDualScene, FakeSingleScene
from .common.settings_base import CameraConfig
from .common.camera_manager import CameraManager, fake_camera_manager, real_camera_manager
from .common.settings_store import SettingsStore
from .dual.settings import DualSettings
from .single.settings import SingleSettings


def camera_specs(variant: str, settings) -> list[CameraSpec]:
    if variant == "dual":
        return [CameraSpec("a", settings.camera_a), CameraSpec("b", settings.camera_b)]
    return [CameraSpec("0", settings.camera)]


def camera_configs(variant: str, settings) -> dict[str, CameraConfig]:
    """{role: CameraConfig} - for live updates of the image parameters (lease.apply)."""
    return {spec.role: spec.config for spec in camera_specs(variant, settings)}


def default_fake_calibration() -> dict:
    """Ideal stereo pair (B 150 cm to the right of A, turned in by 40 degrees),
    in case no real calibration exists yet."""
    K = [[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]]
    a = math.radians(40.0)
    R = np.array([[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0], [-math.sin(a), 0.0, math.cos(a)]])
    T = (-R @ np.array([[150.0], [0.0], [0.0]])).flatten()
    return {
        "cam_res": "LARGE", "image_size": [640, 480],
        "camA": {"K": K, "dist": [0.0] * 5}, "camB": {"K": K, "dist": [0.0] * 5},
        "R": R.tolist(), "T": T.tolist(),
    }


def make_camera_manager(fake: bool) -> CameraManager:
    if not fake:
        return real_camera_manager()

    calib = default_fake_calibration()
    calib_path = paths.calibration_file("dual")
    if calib_path is not None and calib_path.exists():
        with open(calib_path, encoding="utf-8") as f:
            stored = json.load(f)
        if "R" in stored:  # the scene needs a camera pair, a setup may only have intrinsics so far
            calib = stored
    dual = SettingsStore(paths.settings_file("dual"), DualSettings).current
    single = SettingsStore(paths.settings_file("single"), SingleSettings).current
    dual_scene = FakeDualScene(calib, dual.marker_b_local_offset_cm)
    single_scene = FakeSingleScene(single.rig.leds)
    manager = fake_camera_manager(lambda spec: dual_scene if spec.role in ("a", "b") else single_scene)
    manager.fake_scene = dual_scene  # calibration sessions show a checkerboard in it
    manager.fake_single_scene = single_scene  # follows the rig geometry, holds calibration stations
    return manager
