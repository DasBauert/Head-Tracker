"""Settings of the single-camera IR variant.

Titles/descriptions double as the texts of the app's settings form.
"""

import numpy as np
from pydantic import BaseModel, Field, model_validator

from ..common.settings_base import (
    FROZEN, CameraConfig, CameraRef, Port, SettingsModel, Vec3, check_blob_area, setting,
)

CAMERA = "Camera"
DETECTION = "LED detection"
RIG = "Rig geometry"
POSE = "Pose"
SMOOTHING = "Smoothing"
OUTLIERS = "Outlier rejection"
LOGGING = "Logging"
NETWORK = "Network"


class RigGeometry(BaseModel):
    """The three IR LEDs on the rig and the point whose position is sent.

    Coordinates in cm, as the camera sees the rig when you look straight into
    it: X to the right (in the camera image), Y up, Z towards the camera (= gaze
    direction). The origin can be chosen freely - the calibration distances are
    measured from the lens to it. Any arrangement works, the LEDs just must not
    lie on one line."""

    model_config = FROZEN

    leds: tuple[Vec3, Vec3, Vec3] = Field(
        ((-13.5, 0.0, 0.0), (13.5, 0.0, 0.0), (0.0, 15.0, 0.0)), title="LED positions (cm)",
    )
    tracked_point: Vec3 = Field(
        (0.0, 0.0, 0.0), title="Tracked point (cm)",
        description="The point that is sent, e.g. between the eyes - in rig coordinates",
    )

    @model_validator(mode="after")
    def _not_collinear(self):
        a, b, c = (np.array(p, dtype=float) for p in self.leds)
        area = np.linalg.norm(np.cross(b - a, c - a)) / 2
        if area < 5.0:  # cm^2 - otherwise the pose can hardly be determined
            raise ValueError("the three LEDs must not lie on (or close to) one line")
        return self


LEGACY_RIG_KEYS = ("ear_to_ear_cm", "top_led_height_cm", "top_led_forward_cm", "use_rotation_correction")


class SingleSettings(SettingsModel):
    camera: CameraConfig = setting(
        CameraConfig(device=CameraRef(backend="pseyepy", id="0", name="PS3 Eye #0"), exposure=100, gain=40),
        "Camera", CAMERA, "mixed",
        "Low exposure = dark background, only the LEDs stay bright", widget="camera",
    )

    threshold: int = setting(
        30, "Brightness threshold", DETECTION,
        description="Raise if reflections or stray light are detected as LEDs", ge=0, le=255,
    )
    min_blob_area: int = setting(1, "Min blob area (px)", DETECTION, ge=0)
    max_blob_area: int = setting(5000, "Max blob area (px)", DETECTION, ge=1)

    rig: RigGeometry = setting(
        RigGeometry(), "Rig", RIG, "live", "Positions of the three LEDs and of the tracked point", widget="rig",
    )

    pose_refine_iterations: int = setting(
        3, "Pose refine iterations", POSE, "restart",
        "Fewer = calmer but slower to follow fast motion (try 2-8)", ge=1, le=100,
    )

    filter_min_cutoff: float = setting(
        3.0, "Filter min cutoff", SMOOTHING,
        description="Higher = less smoothing/lag at slow motion (time constant ~1/(2*pi*value))", gt=0,
    )
    filter_beta: float = setting(1.0, "Filter beta", SMOOTHING, description="Higher = less smoothing at fast motion", ge=0)

    max_jump_cm_per_s: float = setting(
        1500.0, "Max jump (cm/s)", OUTLIERS, description="Faster position changes are rejected as outliers", gt=0,
    )
    max_consecutive_rejects: int = setting(
        3, "Max consecutive rejects", OUTLIERS, description="Accept anyway after this many rejected frames", ge=0,
    )

    log_positions: bool = setting(False, "Log positions to CSV", LOGGING, "restart")

    udp_ip: str = setting("127.0.0.1", "UDP target IP", NETWORK, description="Must match the Unity receiver")
    udp_port: Port = setting(4242, "UDP port", NETWORK)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_rig(cls, data):
        """Old fields (ear distance + top LED) -> the free rig geometry."""
        if isinstance(data, dict) and any(k in data for k in LEGACY_RIG_KEYS):
            data = dict(data)
            half = float(data.pop("ear_to_ear_cm", 27.0)) / 2.0
            height = float(data.pop("top_led_height_cm", 15.0))
            forward = float(data.pop("top_led_forward_cm", 0.0))
            data.pop("use_rotation_correction", None)
            data.setdefault("rig", {"leds": [[-half, 0.0, 0.0], [half, 0.0, 0.0], [0.0, height, forward]],
                                    "tracked_point": [0.0, 0.0, 0.0]})
        return data

    @model_validator(mode="after")
    def _check(self):
        check_blob_area(self.min_blob_area, self.max_blob_area, "LED")
        return self
