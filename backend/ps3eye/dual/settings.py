"""Settings of the two-camera triangulation variant.

Titles/descriptions double as the texts of the app's settings form.
"""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from ..common.settings_base import (
    HSV_LABELS, XYZ_LABELS, CameraConfig, CameraRef, Hsv, Port, SettingsModel, Vec3, ZoneSet, check_blob_area, check_hsv_range,
    setting,
)

CAMERAS = "Cameras"
MARKER_A = "Marker A (position)"
MARKER_B = "Marker B (rotation)"
ZONES = "Exclusion zones"
CALIBRATION = "Calibration"
EYE = "Eye position"
SMOOTHING = "Smoothing"
OUTLIERS = "Outlier rejection"
LOGGING = "Logging"
NETWORK = "Network"
EXPERIMENTAL = "Experimental"

BoardSize = tuple[Annotated[int, Field(ge=2)], Annotated[int, Field(ge=2)]]


class DualSettings(SettingsModel):
    def needs_target_point(self) -> bool:
        """One marker gives no head rotation: the eye position needs a target point."""
        return not self.use_two_markers and self.estimate_eye_position and self.target_point_cm is None

    camera_a: CameraConfig = setting(
        CameraConfig(device=CameraRef(backend="pseyepy", id="1", name="PS3 Eye #1")), "Camera A", CAMERAS,
        "mixed", "Use 'Swap A/B' to exchange the cameras, it also swaps calibration and zones",
        widget="camera",
    )
    camera_b: CameraConfig = setting(
        CameraConfig(device=CameraRef(backend="pseyepy", id="0", name="PS3 Eye #0")), "Camera B", CAMERAS,
        "mixed", widget="camera",
    )

    hsv_lower: Hsv = setting((51, 94, 31), "HSV lower", MARKER_A, labels=HSV_LABELS)
    hsv_upper: Hsv = setting((116, 255, 255), "HSV upper", MARKER_A, labels=HSV_LABELS)
    min_blob_area: int = setting(20, "Min blob area (px)", MARKER_A, description="Lower for large distances", ge=0)
    max_blob_area: int = setting(20000, "Max blob area (px)", MARKER_A, ge=1)

    use_two_markers: bool = setting(
        True, "Use marker B for head rotation", MARKER_B,
        description="Second marker of another colour, fixed relative to marker A",
    )
    hsv_lower_b: Hsv = setting((0, 128, 69), "HSV lower", MARKER_B, labels=HSV_LABELS)
    hsv_upper_b: Hsv = setting((29, 255, 255), "HSV upper", MARKER_B, labels=HSV_LABELS)
    min_blob_area_b: int = setting(20, "Min blob area (px)", MARKER_B, ge=0)
    max_blob_area_b: int = setting(20000, "Max blob area (px)", MARKER_B, ge=1)
    marker_b_local_offset_cm: Vec3 = setting(
        (0.0, -6.0, 4.0), "Marker B offset from A (cm)", MARKER_B,
        description="Head-local (x right, y up, z forward). Measure on the Head & Markers page",
        labels=XYZ_LABELS,
    )
    marker_b_distance_tolerance_cm: float = setting(
        3.0, "Marker B distance tolerance (cm)", MARKER_B,
        description="Marker B is ignored for a frame when its measured distance to marker A differs from the "
                    "offset by more than this (wrong blob, e.g. a distractor). 0 = off",
        ge=0,
    )

    exclude_zones_a: ZoneSet = setting(
        ZoneSet(), "Zones camera A", ZONES, description="Image areas ignored by marker detection",
        widget="zones",
    )
    exclude_zones_b: ZoneSet = setting(ZoneSet(), "Zones camera B", ZONES, widget="zones")

    checkerboard_size: BoardSize = setting(
        (7, 4), "Intrinsic board", CALIBRATION, description="Inner corners of the checkerboard",
        labels=["Cols", "Rows"],
    )
    checkerboard_square_cm: float = setting(5.0, "Intrinsic board square (cm)", CALIBRATION, gt=0)
    calib_min_single_samples: int = setting(15, "Min intrinsic samples", CALIBRATION, ge=3)
    extrinsic_checkerboard_size: BoardSize = setting(
        (4, 3), "Extrinsic board", CALIBRATION, description="Inner corners of the checkerboard",
        labels=["Cols", "Rows"],
    )
    extrinsic_checkerboard_square_cm: float = setting(10.0, "Extrinsic board square (cm)", CALIBRATION, gt=0)
    calib_min_stereo_samples: int = setting(12, "Min extrinsic samples", CALIBRATION, ge=3)
    calib_require_new_pose: bool = setting(
        True, "Auto-capture only new poses", CALIBRATION,
        description="Off = auto-capture also takes a board pose that was captured already "
                    "(still held still, at most once per second)",
    )
    origin_mode: Literal["midpoint", "cam_a", "cam_b"] = setting(
        "cam_a", "Default origin", CALIBRATION,
        description="Where (0,0,0) is if no world origin was calibrated",
    )

    estimate_eye_position: bool = setting(
        True, "Estimate eye position", EYE, description="Off = send the raw marker position",
    )
    target_point_cm: Vec3 | None = setting(
        None, "Target point (cm)", EYE,
        description="Point the head is assumed to face, in world coordinates. Required with one marker; "
                    "with two markers only used while marker B is lost",
        labels=XYZ_LABELS,
    )
    marker_to_eye_offset_cm: Vec3 = setting(
        (0.0, -8.0, 2.0), "Marker to eye offset (cm)", EYE,
        description="Head-local (x right, y up, z forward). Measure on the Head & Markers page",
        labels=XYZ_LABELS,
    )

    filter_min_cutoff: float = setting(0.01, "Filter min cutoff", SMOOTHING, gt=0)
    filter_beta: float = setting(0.01, "Filter beta", SMOOTHING, ge=0)

    max_jump_cm_per_s: float = setting(400.0, "Max jump (cm/s)", OUTLIERS, gt=0)
    max_consecutive_rejects: int = setting(3, "Max consecutive rejects", OUTLIERS, ge=0)
    max_pair_error_px: float = setting(
        10.0, "Max pair error (px)", OUTLIERS,
        description="Largest reprojection error at which the blobs of both cameras still count as the same "
                    "marker (at 640 px image width, scaled along). Otherwise smaller blobs are tried, then the "
                    "frame counts as not detected. 0 = off",
        ge=0,
    )

    log_positions: bool = setting(False, "Log positions to CSV", LOGGING, "restart")

    udp_ip: str = setting("127.0.0.1", "UDP target IP", NETWORK)
    udp_port: Port = setting(4242, "UDP port", NETWORK)

    adaptive_hsv_test: bool = setting(
        False, "Adaptive marker colour (test)", EXPERIMENTAL,
        description="Searches near the last position with a colour range that follows the marker",
    )

    @model_validator(mode="after")
    def _check(self):
        if self.camera_a.device.same_device(self.camera_b.device):
            raise ValueError("camera A and camera B must be different devices")
        check_hsv_range(self.hsv_lower, self.hsv_upper, "Marker A")
        check_hsv_range(self.hsv_lower_b, self.hsv_upper_b, "Marker B")
        check_blob_area(self.min_blob_area, self.max_blob_area, "Marker A")
        check_blob_area(self.min_blob_area_b, self.max_blob_area_b, "Marker B")
        return self
