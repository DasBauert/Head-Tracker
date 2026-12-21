"""Calibration of the single-camera IR variant (calibration.json of the active setup):

  {"intrinsics": {K, dist, image_size, rms, method, created, camera, camera_name[, from_setup]}}

intrinsics - focal length/principal point of the camera (two-station measurement
             with the rig, or copied from another setup with the same camera);
             scaled for another resolution with the same aspect ratio
"""

import json
import shutil

from .. import paths
from ..common import camera_library
from ..common.settings_base import CameraRef
from ..common.settings_store import NoActiveSetup, write_json_atomic


def load() -> dict:
    path = paths.calibration_file("single")
    if path is None or not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> dict:
    path = paths.calibration_file("single")
    if path is None:
        raise NoActiveSetup("create or select a setup first")
    if path.exists():
        shutil.copyfile(path, path.with_name(path.name + ".bak"))
    write_json_atomic(path, data)
    return data


def intrinsics_for(ref: CameraRef, size) -> dict | None:
    """The setup's intrinsics if they belong to this camera and fit the resolution."""
    entry = load().get("intrinsics")
    if not entry or entry.get("camera") not in (None, camera_library.camera_uid(ref)):
        return None
    return camera_library.fit_size(entry, size)


def calibration_for(ref: CameraRef, size) -> tuple[dict | None, list[str]]:
    """Everything the tracker needs ({"K", "dist"}), plus hints.
    None if the setup has no intrinsics for this camera yet."""
    lib = intrinsics_for(ref, size)
    if lib is None:
        return None, []
    hints = []
    if lib.get("scaled_from"):
        w, h = lib["scaled_from"]
        hints.append(f"intrinsics scaled from {w}x{h} - recalibrate at this resolution for best accuracy")
    return {"K": lib["K"], "dist": lib["dist"]}, hints


def apply_intrinsics(ref: CameraRef, size, K, dist, rms, method: str) -> dict:
    data = load()
    data["intrinsics"] = camera_library.make_entry(ref, size, K, dist, rms, method)
    return _save(data)  # the screen layout stays: a recalibrated camera usually has (nearly) the same focal length


def sync_intrinsics(ref: CameraRef, size, setup_id: str | None) -> bool:
    """Like for dual: copy the intrinsics of a uniquely identified camera from
    another setup if this setup has none for it yet."""
    if paths.calibration_file("single") is None or not camera_library.is_stable(ref):
        return False
    data = load()
    if (data.get("intrinsics") or {}).get("camera") == camera_library.camera_uid(ref):
        return False
    known = camera_library.find_intrinsics(ref, size, exclude=("single", setup_id) if setup_id else None)
    if known is None:
        return False
    data["intrinsics"] = {k: v for k, v in known.items() if k not in ("variant", "setup_id", "setup_name", "role")}
    data["intrinsics"]["from_setup"] = known["setup_name"]
    _save(data)
    return True
