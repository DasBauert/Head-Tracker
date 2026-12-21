"""Link between settings and known cameras: which camera is currently selected
per role (identifier + resolution), and automatically copying the intrinsics of
uniquely identified cameras from other setups into the active setup."""

import logging

from .. import setups
from ..common import camera_library
from ..dual import calibration_store
from ..hardware import camera_configs
from ..single import calibration_store as single_calibration

log = logging.getLogger(__name__)


def current_devices(state, variant: str = "dual") -> dict:
    """{role: (CameraRef, (w, h))} - for resolution "Auto" the camera's auto mode."""
    settings = state.stores[variant].current
    devices = {}
    for role, cfg in camera_configs(variant, settings).items():
        size = tuple(cfg.resolution) if cfg.resolution else None
        if size is None:
            try:
                size = state.cameras.camera_modes(cfg.device)[1].size
            except Exception:  # camera not reachable - usual mode
                size = (640, 480)
        devices[role] = (cfg.device, size)
    return devices


def current_uids(state, variant: str = "dual") -> dict[str, str]:
    return {role: camera_library.camera_uid(ref) for role, (ref, _s) in current_devices(state, variant).items()}


def sync_dual(state) -> list[str]:
    """Copy the intrinsics of uniquely identified cameras from other setups."""
    try:
        changed = calibration_store.sync_intrinsics(current_devices(state), setups.active_id("dual"))
    except Exception:
        log.exception("could not sync intrinsics from the camera library")
        return []
    if changed:
        state.events.publish({"type": "calibration", "variant": "dual", "loaded": changed})
    return changed


def sync_single(state) -> bool:
    try:
        ref, size = current_devices(state, "single")["0"]
        changed = single_calibration.sync_intrinsics(ref, size, setups.active_id("single"))
    except Exception:
        log.exception("could not sync intrinsics from other setups")
        return False
    if changed:
        state.events.publish({"type": "calibration", "variant": "single", "loaded": ["0"]})
    return changed
