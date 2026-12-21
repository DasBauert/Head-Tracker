"""Known cameras: intrinsics per physical camera - derived from all setups.

The intrinsics (focal length, principal point, distortion) belong to the
camera itself. They are stored in the setup they were calibrated in, together
with the camera's identifier. If the same camera is selected in another setup,
find_intrinsics() finds them there - if the camera can be identified uniquely
(stable path), the app copies them automatically.

Identifier of a camera: backend + stable path (PS3 Eye: USB port, DirectShow:
device path), otherwise only the index ("#0") - that is not unique and shifts
when re-plugging, so then no automatic loading.
"""

import json
from datetime import datetime

import numpy as np

from .settings_base import CameraRef


def camera_uid(ref: CameraRef) -> str:
    return f"{ref.backend}:{ref.path}" if ref.path else f"{ref.backend}:#{ref.id}"


def is_stable(ref: CameraRef) -> bool:
    """Uniquely recognisable (not only via an index)?"""
    return bool(ref.path)


def size_key(size) -> str:
    return f"{int(size[0])}x{int(size[1])}"


def make_entry(ref: CameraRef, size, K, dist, rms: float | None, method: str) -> dict:
    """Intrinsics entry as stored in the setup."""
    return {
        "K": np.asarray(K, dtype=float).tolist(),
        "dist": np.asarray(dist, dtype=float).ravel().tolist(),
        "image_size": [int(size[0]), int(size[1])],
        "rms": rms,
        "method": method,
        "created": datetime.now().isoformat(timespec="seconds"),
        "camera": camera_uid(ref),
        "camera_name": ref.name,
    }


def scale_intrinsics(entry: dict, size) -> dict:
    """Convert intrinsics to another resolution with the SAME aspect ratio (focal
    length and principal point scale linearly with the image width, the
    distortion is dimensionless)."""
    s = size[0] / entry["image_size"][0]
    K = (np.array(entry["K"], dtype=float) * np.array([[s, 1, s], [1, s, s], [1, 1, 1]])).tolist()
    return {**entry, "K": K, "image_size": [int(size[0]), int(size[1])], "scaled_from": entry["image_size"]}


def fit_size(entry: dict | None, size) -> dict | None:
    """Entry for exactly this resolution - exact, scaled (same aspect ratio) or
    None."""
    if not entry or "image_size" not in entry:
        return None
    w, h = entry["image_size"]
    if (w, h) == tuple(size):
        return entry
    if abs(w / h - size[0] / size[1]) < 1e-3:
        return scale_intrinsics(entry, size)
    return None


def _read(path):
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def known_entries() -> list[dict]:
    """All intrinsics of all setups, each with its source (variant, setup_id, setup_name, role)."""
    from ..setups import all_setup_dirs  # imported late: setups -> paths -> ...

    out = []
    for variant, d, name in all_setup_dirs():
        calib = _read(d / "calibration.json") or {}
        if variant == "dual":
            found = [(role, calib.get(key)) for role, key in (("a", "camA"), ("b", "camB"))]
        else:
            found = [("0", calib.get("intrinsics"))]
        for role, entry in found:
            if entry and entry.get("camera") and "K" in entry:
                if "image_size" not in entry and calib.get("image_size"):
                    entry = {**entry, "image_size": calib["image_size"]}
                out.append({**entry, "variant": variant, "setup_id": d.name, "setup_name": name, "role": role})
    return out


def find_intrinsics(ref: CameraRef, size, exclude: tuple[str, str] | None = None) -> dict | None:
    """Best known intrinsics of this camera for this resolution: exact
    resolution before scaled, checkerboard before rig measurement, newer before
    older. exclude=(variant, setup_id) skips one setup (e.g. the active one)."""
    uid = camera_uid(ref)
    candidates = []
    for e in known_entries():
        if e["camera"] != uid or (exclude and (e["variant"], e["setup_id"]) == exclude):
            continue
        fitted = fit_size(e, size)
        if fitted is not None:
            candidates.append(fitted)
    if not candidates:
        return None
    return max(candidates, key=lambda e: (not e.get("scaled_from"), e.get("method") == "chessboard",
                                          e.get("created") or ""))


def known_cameras() -> dict[str, dict]:
    """{uid: {"name", "entries": [...]}} - for the "Known cameras" list."""
    out: dict[str, dict] = {}
    for e in known_entries():
        cam = out.setdefault(e["camera"], {"name": e.get("camera_name") or e["camera"], "entries": []})
        cam["entries"].append(e)
    return out
