"""Read/change calibration.json - every calibration step on its own.

The format is read by the triangulator unchanged, extended by image_size per
camera (A and B may run at different resolutions) and the identifier of the
camera an intrinsics entry or the stereo calibration belongs to ("camera" per
camera, "cameras" for R/T).

The file belongs to the active setup. The intrinsics of a uniquely identified
camera that another setup has already calibrated are copied automatically
(sync_intrinsics). Before every write the old file is backed up as
calibration.json.bak - a failed calibration run can thus be undone in one step.
"""

import json
import shutil

from .. import paths
from ..common import camera_library
from ..common.screens_store import remap_points
from .triangulate import Triangulator
from ..common.settings_base import CameraRef
from ..common.settings_store import NoActiveSetup, write_json_atomic

ROLE_KEYS = {"a": "camA", "b": "camB"}
RES_NAMES = {(320, 240): "SMALL", (640, 480): "LARGE"}


def load() -> dict | None:
    path = paths.calibration_file("dual")
    if path is None or not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save(calib: dict) -> dict:
    path = paths.calibration_file("dual")
    if path is None:
        raise NoActiveSetup("create or select a setup first")
    if path.exists():
        shutil.copyfile(path, path.with_name(path.name + ".bak"))
    write_json_atomic(path, calib)
    return calib


def status(calib: dict | None, current: dict[str, str] | None = None) -> dict:
    """Which steps are done - for the stepper/checklist in the UI.

    current: {"a": uid, "b": uid} of the currently selected cameras. If an
    intrinsics/stereo calibration demonstrably belongs to ANOTHER camera, the
    step counts as open (old files without identifier remain valid)."""
    calib = calib or {}

    def matches(stored, role):
        return current is None or stored is None or stored == current.get(role)

    def own(role):
        cam = calib.get(ROLE_KEYS[role])
        return cam is not None and matches(cam.get("camera"), role)

    stereo_cams = calib.get("cameras") or {}
    stereo_own = all(matches(stereo_cams.get(r), r) for r in ("a", "b"))
    stereo = "R" in calib and "T" in calib
    return {
        "intrinsic_a": own("a"),
        "intrinsic_b": own("b"),
        "stereo": stereo and stereo_own,
        "world": "world" in calib and stereo and stereo_own,
        "stereo_other_cameras": stereo and not stereo_own,
    }


def apply_intrinsic(role: str, K: list, dist: list, image_size: list, camera: CameraRef | None = None,
                    rms: float | None = None) -> dict:
    """Set a camera's intrinsics (with the camera's identifier, so that other
    setups find them again). Extrinsics/world origin stay (they remain valid as
    long as the cameras were not moved)."""
    calib = load() or {}
    if camera is not None:
        entry = camera_library.make_entry(camera, image_size, K, dist, rms, "chessboard")
    else:
        entry = {"K": K, "dist": dist, "image_size": list(image_size), "rms": rms, "method": "chessboard"}
    calib[ROLE_KEYS[role]] = entry
    if role == "a" or "image_size" not in calib:
        # compatibility: there used to be only one shared image size (= camera A)
        calib["image_size"] = list(image_size)
        calib["cam_res"] = RES_NAMES.get(tuple(image_size))
    return _save(calib)


def apply_stereo(R: list, T: list, origin_mode: str) -> dict:
    """New arrangement of camera B relative to A. The measured screen points keep
    their place relative to camera A (it is the reference of the calibration; only
    camera B has moved)."""
    old = load()
    if not old or "camA" not in old or "camB" not in old:
        raise ValueError("calibrate the intrinsics of both cameras first")
    calib = dict(old)
    calib["R"] = R
    calib["T"] = T
    calib.pop("world", None)  # new arrangement - an old world origin no longer fits
    calib["cameras"] = {r: calib[ROLE_KEYS[r]].get("camera") for r in ("a", "b")}
    if "R" not in old:  # first pair calibration: no coordinate system to convert from
        return _save(calib)
    return _save(converted_screens(old, calib, origin_mode))


def converted_screens(old: dict, new: dict, origin_mode: str, raw_old_to_new=None) -> dict:
    """Pure: new with the screen points of old converted from old's output coordinates
    into new's - the same place relative to camera A. raw_old_to_new maps a 3x1 raw camera-A point of
    old into new's raw camera-A frame (for a camera swap), default: the same frame."""
    old_tri, new_tri = Triangulator(old, origin_mode), Triangulator(new, origin_mode)

    def convert(p):
        raw = old_tri.world_to_raw(p)
        return new_tri.raw_to_world(raw if raw_old_to_new is None else raw_old_to_new(raw))

    return remap_points(new, convert)


def apply_world(world: dict | None, origin_mode: str) -> dict:
    """Set the world origin ({"R", "t"}) or remove it (None -> origin_mode applies).
    The measured screen points are converted into the new system."""
    old = load()
    if not old or "R" not in old:
        raise ValueError("the stereo calibration is required first")
    calib = dict(old)
    if world is None:
        calib.pop("world", None)
    else:
        calib["world"] = {"R": world["R"], "t": world["t"]}
    return _save(converted_screens(old, calib, origin_mode))


def sync_intrinsics(devices: dict[str, tuple[CameraRef, tuple[int, int]]], setup_id: str | None) -> list[str]:
    """For every role: if the active setup has no intrinsics yet for the
    selected camera but another setup does, and the camera can be identified
    uniquely, they are copied (field "from_setup"). The setup's own
    calibrations are never overwritten. Returns the changed roles."""
    if paths.calibration_file("dual") is None:
        return []
    calib = load() or {}
    changed = []
    for role, (ref, size) in devices.items():
        uid = camera_library.camera_uid(ref)
        key = ROLE_KEYS[role]
        if (calib.get(key) or {}).get("camera") == uid or not camera_library.is_stable(ref):
            continue
        known = camera_library.find_intrinsics(ref, size, exclude=("dual", setup_id) if setup_id else None)
        if known is None:
            continue
        calib[key] = {k: v for k, v in known.items() if k not in ("variant", "setup_id", "setup_name", "role")}
        calib[key]["from_setup"] = known["setup_name"]
        if role == "a" or "image_size" not in calib:
            calib["image_size"] = known["image_size"]
            calib["cam_res"] = RES_NAMES.get(tuple(known["image_size"]))
        changed.append(role)
    if changed:
        _save(calib)
    return changed


def restore_backup() -> dict:
    path = paths.calibration_file("dual")
    if path is None:
        raise ValueError("no backup available")
    backup = path.with_name(path.name + ".bak")
    if not backup.exists():
        raise ValueError("no backup available")
    with open(backup, encoding="utf-8") as f:
        previous = json.load(f)
    write_json_atomic(path, previous)
    backup.unlink()
    return previous
