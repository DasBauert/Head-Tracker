"""The screen layout of the active setup.

Stored under the key "screens" in the setup's calibration.json: the measured
points are only valid in that calibration's coordinate system, and that way
"Load from another setup" (section "screens") and setup copies take it along.
"""

import json
import threading

from .. import paths
from .screens import ScreenLayout
from .settings_store import NoActiveSetup, write_json_atomic

KEY = "screens"
_lock = threading.Lock()


def _read(variant: str) -> dict:
    path = paths.calibration_file(variant)
    if path is None or not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def remap_points(calib: dict, convert) -> dict:
    """Pure: the calibration dict with every measured point converted by
    convert((x, y, z)) -> (x, y, z) - for a change of the output coordinate system
    (new pair calibration, world origin, camera swap). Screens follow: they hang on the points (corners)
    or on other screens, their fine adjustment is in their own frame."""
    layout = calib.get(KEY)
    if not layout or not layout.get("points"):
        return calib
    points = [{**p, "position_cm": [round(float(c), 2) for c in convert(p["position_cm"])]}
              for p in layout["points"]]
    return {**calib, KEY: {**layout, "points": points}}


def load(variant: str) -> ScreenLayout:
    return ScreenLayout.model_validate(_read(variant).get(KEY) or {})


def save(variant: str, layout: ScreenLayout) -> ScreenLayout:
    path = paths.calibration_file(variant)
    if path is None:
        raise NoActiveSetup("create or select a setup first")
    with _lock:  # read-modify-write of a file other stores write as well
        calib = _read(variant)
        calib[KEY] = layout.model_dump(mode="json")
        write_json_atomic(path, calib)
    return layout
