"""Setup progress per variant: which setup steps are done, what is next, and
can tracking start?

Basis of the overview (checklist, "Next step"), the checks in the sidebar and
the lock of the tracking start. Some steps cannot be read from the data
(marker colours may also be right with the defaults) - they count as done as
soon as they were changed or the user confirmed them in the overview
(progress.json in the active setup).
"""

import json
from dataclasses import dataclass, field
from datetime import datetime

from . import paths
from .common.settings_store import NoActiveSetup, write_json_atomic
from .dual import calibration_store as dual_calibration
from .dual.settings import DualSettings
from .single import calibration_store as single_calibration
from .single.settings import RigGeometry

# which settings fields mark a step as "adjusted"
CHANGE_MARKS = {
    "dual": {
        "marker-colors": ("hsv_lower", "hsv_upper", "hsv_lower_b", "hsv_upper_b"),
        "exclusion-zones": ("exclude_zones_a", "exclude_zones_b"),
        "head-geometry": ("marker_to_eye_offset_cm", "marker_b_local_offset_cm"),
    },
    "single": {"rig": ("rig",)},
}


@dataclass
class Part:
    id: str
    done: bool
    optional: bool = False


@dataclass
class Step:
    id: str
    done: bool
    optional: bool = False
    confirmable: bool = False   # "mark as done" possible (cannot be read from the data)
    parts: list[Part] = field(default_factory=list)
    detail: dict = field(default_factory=dict)  # extra info for the display text


def _flags_file(variant):
    d = paths.active_setup_dir(variant)
    return d / "progress.json" if d else None


def load_flags(variant: str) -> dict:
    path = _flags_file(variant)
    if path is None or not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("confirmed", {})


def confirm(variant: str, step: str) -> None:
    path = _flags_file(variant)
    if path is None:
        raise NoActiveSetup("create or select a setup first")
    flags = load_flags(variant)
    if step not in flags:
        flags[step] = datetime.now().isoformat(timespec="seconds")
        write_json_atomic(path, {"confirmed": flags})


def note_settings_change(variant: str, old, new) -> None:
    """Settings subscriber: changed fields mark their step as done."""
    for step, keys in CHANGE_MARKS.get(variant, {}).items():
        if any(getattr(old, k) != getattr(new, k) for k in keys):
            confirm(variant, step)


def _differs(settings, defaults, keys) -> bool:
    return any(getattr(settings, k) != getattr(defaults, k) for k in keys)


def _cameras_step(devices: dict, connected: list) -> Step:
    found = {role: any(ref.same_device(c.to_ref()) for c in connected) for role, ref in devices.items()}
    refs = list(devices.values())
    distinct = len(refs) < 2 or not refs[0].same_device(refs[1])
    return Step("cameras", all(found.values()) and distinct,
                parts=[Part(f"camera_{role}", ok) for role, ok in found.items()],
                detail={"names": {role: ref.name or ref.id for role, ref in devices.items()},
                        "same_device": not distinct})


def dual_steps(settings: DualSettings, connected: list, current_uids: dict) -> list[Step]:
    defaults = DualSettings()
    flags = load_flags("dual")
    calib = dual_calibration.status(dual_calibration.load(), current_uids)
    colour_keys = CHANGE_MARKS["dual"]["marker-colors"][: 4 if settings.use_two_markers else 2]
    needs_target = settings.needs_target_point()
    return [
        _cameras_step({"a": settings.camera_a.device, "b": settings.camera_b.device}, connected),
        Step("calibration", calib["intrinsic_a"] and calib["intrinsic_b"] and calib["stereo"], parts=[
            Part("intrinsic_a", calib["intrinsic_a"]), Part("intrinsic_b", calib["intrinsic_b"]),
            Part("stereo", calib["stereo"]), Part("world", calib["world"], optional=True),
        ], detail={"other_cameras": calib["stereo_other_cameras"]}),
        Step("marker-colors", ("marker-colors" in flags or _differs(settings, defaults, colour_keys)) and not needs_target,
             confirmable=True, detail={"blocks_tracking": True} if needs_target else {}),
        Step("exclusion-zones", "exclusion-zones" in flags
             or bool(settings.exclude_zones_a.rects or settings.exclude_zones_b.rects),
             optional=True, confirmable=True),
        Step("head-geometry", "head-geometry" in flags or _differs(settings, defaults, CHANGE_MARKS["dual"]["head-geometry"]),
             optional=not settings.estimate_eye_position, confirmable=True),
    ]


def single_steps(settings, connected: list, size) -> list[Step]:
    flags = load_flags("single")
    device = settings.camera.device
    intrinsics = single_calibration.intrinsics_for(device, size)
    return [
        _cameras_step({"0": device}, connected),
        Step("rig", "rig" in flags or settings.rig != RigGeometry(), confirmable=True),
        Step("calibration", intrinsics is not None, parts=[Part("focal", intrinsics is not None)],
             detail={"size": list(size)}),
    ]


# without these steps tracking is not possible
TRACKING_NEEDS = {"dual": ("cameras", "calibration"), "single": ("cameras", "calibration")}


def summarize(variant: str, steps: list[Step]) -> dict:
    by_id = {s.id: s for s in steps}
    next_step = next((s.id for s in steps if not s.done and not s.optional), None)
    blockers = [i for i in TRACKING_NEEDS[variant] if not by_id[i].done]
    blockers += [s.id for s in steps if s.detail.get("blocks_tracking")]
    return {"variant": variant, "steps": steps, "next_step": next_step, "ready": not blockers,
            "blockers": blockers}
