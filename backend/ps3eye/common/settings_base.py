"""Shared building blocks for the settings models of both variants.

Every field carries metadata for the automatically generated UI (see the JSON
schema via model_json_schema()):
  group  - section in the settings form
  apply  - "live":    takes effect immediately, also during a running session
           "restart": takes effect only after restarting the running session
                      (e.g. camera selection/FPS/resolution, opening the log file)
           "mixed":   nested field - each subfield carries its own apply
                      (e.g. camera: device restart, exposure live)
  widget - optional: special input element instead of the default for the
           type (e.g. "camera" = dropdown with the cameras found)
  labels - optional, for tuples: label per element (e.g. H/S/V, X/Y/Z)
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Vec3 = tuple[float, float, float]
Byte = Annotated[int, Field(ge=0, le=255)]
Hue = Annotated[int, Field(ge=0, le=179)]  # OpenCV HSV: hue halved (0-179)
Hsv = tuple[Hue, Byte, Byte]
Coord = Annotated[int, Field(ge=0)]
Zone = tuple[Coord, Coord, Coord, Coord]  # (x1, y1, x2, y2) in Pixeln
Port = Annotated[int, Field(ge=1, le=65535)]
Pixels = Annotated[int, Field(ge=16, le=8192)]
Resolution = tuple[Pixels, Pixels]  # (width, height)


def _drop_docstring(schema, _cls):
    schema.pop("description", None)


# docstrings are developer documentation - not a UI description for the schema
FROZEN = ConfigDict(frozen=True, extra="forbid", json_schema_extra=_drop_docstring)


HSV_LABELS = ["H", "S", "V"]
XYZ_LABELS = ["X", "Y", "Z"]


def setting(default, title, group, apply="live", description=None, widget=None, labels=None, **constraints):
    """Field() with this project's UI metadata."""
    extra = {"group": group, "apply": apply}
    if widget:
        extra["widget"] = widget
    if labels:
        extra["labels"] = labels
    return Field(default, title=title, description=description, json_schema_extra=extra, **constraints)


class CameraRef(BaseModel):
    """Reference to a camera, independent of the camera backend (see
    common/camera_backends.py). id is backend specific (the device index for
    pseyepy and opencv). path is - if the backend knows it - a stable device
    path: indices can change when re-plugging, the path does not, so opening
    prefers resolving via the path. name is for display only."""

    model_config = FROZEN

    backend: str = "pseyepy"
    id: str = "0"
    name: str = ""
    path: str | None = None

    def same_device(self, other: "CameraRef") -> bool:
        if self.backend != other.backend:
            return False
        if self.path and other.path:
            return self.path == other.path
        return self.id == other.id


def _sub(title, apply, description=None, **constraints):
    """Field() for subfields of nested settings (without their own group)."""
    return Field(title=title, description=description, json_schema_extra={"apply": apply}, **constraints)


class CameraConfig(BaseModel):
    """Everything that concerns a single camera - per camera, so that two
    different cameras (model, resolution, exposure) work side by side.

    resolution/fps = None means "Auto": when opening, the camera backend picks
    this camera's recommended mode (see camera_backends.py). So in the normal
    case one only has to pick the device; a fixed value is there for fine
    tuning/reproducibility.

    Exposure/gain are in the units of the chosen camera (its range comes from
    the backend, see CameraControls); None = the camera's default."""

    model_config = FROZEN

    device: CameraRef = _sub("Device", "restart", default=CameraRef())
    resolution: Resolution | None = _sub(
        "Resolution", "restart", "Auto = recommended mode of this camera", default=None,
    )
    fps: Annotated[int, Field(ge=1, le=500)] | None = _sub(
        "FPS", "restart", "Auto = highest rate of the chosen resolution", default=None,
    )
    auto_exposure: bool = _sub(
        "Auto exposure", "live", "Keep off: auto regulation destabilises detection", default=False,
    )
    auto_gain: bool = _sub("Auto gain", "live", default=False)
    auto_white_balance: bool = _sub(
        "Auto white balance", "live", "Off = marker colours stay stable, the image can look tinted", default=False,
    )
    exposure: int | None = _sub("Exposure", "live", "Low = less motion blur", default=None)
    gain: int | None = _sub("Gain", "live", default=None)


class ZoneSet(BaseModel):
    """Rectangles (x1, y1, x2, y2) ignored by the marker detection, plus the
    image size they were drawn at - if the camera later runs at another
    resolution, they are scaled along."""

    model_config = FROZEN

    size: Resolution | None = None
    rects: list[Zone] = []


class SettingsModel(BaseModel):
    """Base: immutable (sessions read a snapshot, changes create a new object)
    and strict (unknown keys = error, so typos in settings.json are not
    silently ignored)."""

    model_config = FROZEN


def check_hsv_range(lower, upper, name):
    """Saturation and value only: the hue is a circle, lower > upper runs across its end."""
    if any(lo > hi for lo, hi in zip(lower[1:], upper[1:])):
        raise ValueError(f"{name}: lower bound must not exceed upper bound")


def check_blob_area(min_area, max_area, name):
    if min_area > max_area:
        raise ValueError(f"{name}: min blob area must not exceed max blob area")

