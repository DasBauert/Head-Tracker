"""Setups: named, complete configurations per variant.

A setup contains everything that belongs to one arrangement - cameras and image
values, calibration, marker colours, zones, head offsets or rig, tracking
parameters - and lives in data/<variant>/setups/<id>/:
  setup.json        {"name", "created"}
  settings.json     the settings
  calibration.json  the calibration
Exactly one setup per variant is active (active_setup.json); all changes of
the app go there. Single sections can be copied from other setups (SECTIONS,
import_sections).

Only the file level here - switching the running settings/sessions is done by
api/setup_service.py.
"""

import json
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from . import paths
from .common.settings_store import write_json_atomic


class SetupError(ValueError):
    pass


# sections for "Load from another setup": settings fields and calibration keys
SECTIONS: dict[str, dict[str, dict[str, tuple]]] = {
    "dual": {
        "cameras": {"settings": ("camera_a", "camera_b")},
        "intrinsics_a": {"calibration": ("camA",)},
        "intrinsics_b": {"calibration": ("camB",)},
        "stereo": {"calibration": ("R", "T", "cameras")},
        "world": {"calibration": ("world",), "settings": ("origin_mode",)},
        "marker-colors": {"settings": ("hsv_lower", "hsv_upper", "min_blob_area", "max_blob_area", "use_two_markers",
                                       "hsv_lower_b", "hsv_upper_b", "min_blob_area_b", "max_blob_area_b")},
        "exclusion-zones": {"settings": ("exclude_zones_a", "exclude_zones_b")},
        "head-geometry": {"settings": ("marker_b_local_offset_cm", "estimate_eye_position", "target_point_cm",
                                       "marker_to_eye_offset_cm")},
        "screens": {"calibration": ("screens",)},  # monitor layout for the Unity scene
        "other": {"settings": ()},  # all remaining settings (filters, outliers, UDP, boards, ...)
    },
    "single": {
        "cameras": {"settings": ("camera",)},
        "rig": {"settings": ("rig",)},
        "intrinsics": {"calibration": ("intrinsics",)},
        "detection": {"settings": ("threshold", "min_blob_area", "max_blob_area")},
        "screens": {"calibration": ("screens",)},
        "other": {"settings": ()},
    },
}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read(path: Path) -> dict | None:
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def setup_dir(variant: str, setup_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]{1,64}", setup_id or ""):
        raise SetupError(f"invalid setup id {setup_id!r}")
    d = paths.setups_dir(variant) / setup_id
    if not d.is_dir():
        raise SetupError(f"unknown setup {setup_id!r}")
    return d


def active_id(variant: str) -> str | None:
    d = paths.active_setup_dir(variant)
    return d.name if d else None


def list_setups(variant: str) -> list[dict]:
    root = paths.setups_dir(variant)
    out = []
    if root.is_dir():
        for d in root.iterdir():
            meta = _read(d / "setup.json") if d.is_dir() else None
            if meta is None:
                continue
            files = [f for f in (d / "settings.json", d / "calibration.json") if f.exists()]
            updated = max((f.stat().st_mtime for f in files), default=None)
            out.append({
                "id": d.name, "name": meta.get("name", d.name), "created": meta.get("created"),
                "updated": datetime.fromtimestamp(updated).isoformat(timespec="seconds") if updated else None,
            })
    return sorted(out, key=lambda s: (s["name"].lower(), s["id"]))


def _new_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "setup"
    return f"{slug}-{uuid.uuid4().hex[:6]}"


def create(variant: str, name: str, copy_from: str | None = None) -> str:
    """Create a new setup (empty = default values, or a copy of another one)."""
    name = name.strip()
    if not name:
        raise SetupError("enter a name for the setup")
    if any(s["name"].lower() == name.lower() for s in list_setups(variant)):
        raise SetupError(f"a setup named {name!r} already exists")
    source = setup_dir(variant, copy_from) if copy_from else None
    setup_id = _new_id(name)
    d = paths.setups_dir(variant) / setup_id
    d.mkdir(parents=True)
    if source is not None:
        for f in ("settings.json", "calibration.json"):
            if (source / f).exists():
                shutil.copyfile(source / f, d / f)
    write_json_atomic(d / "setup.json", {"name": name, "created": _now()})
    return setup_id


def set_active(variant: str, setup_id: str | None) -> None:
    if setup_id is None:
        paths.active_setup_file(variant).unlink(missing_ok=True)
        return
    setup_dir(variant, setup_id)  # checks that it exists
    write_json_atomic(paths.active_setup_file(variant), {"id": setup_id})


def rename(variant: str, setup_id: str, name: str) -> None:
    name = name.strip()
    if not name:
        raise SetupError("enter a name for the setup")
    if any(s["name"].lower() == name.lower() and s["id"] != setup_id for s in list_setups(variant)):
        raise SetupError(f"a setup named {name!r} already exists")
    d = setup_dir(variant, setup_id)
    meta = _read(d / "setup.json") or {}
    write_json_atomic(d / "setup.json", {**meta, "name": name})


def delete(variant: str, setup_id: str) -> None:
    d = setup_dir(variant, setup_id)
    if active_id(variant) == setup_id:
        set_active(variant, None)
    shutil.rmtree(d)


def name_of(variant: str, setup_id: str) -> str:
    meta = _read(paths.setups_dir(variant) / setup_id / "setup.json") or {}
    return meta.get("name", setup_id)


def load_files(variant: str, setup_id: str) -> tuple[dict, dict]:
    """(settings, calibration) of a setup as raw data (missing = empty)."""
    d = setup_dir(variant, setup_id)
    return _read(d / "settings.json") or {}, _read(d / "calibration.json") or {}


def is_calibrated(variant: str, setup_id: str) -> bool:
    """Has the setup the calibration data tracking needs? (Whether it fits the connected cameras shows at start.)"""
    _settings, calib = load_files(variant, setup_id)
    needed = ("camA", "camB", "R", "T") if variant == "dual" else ("intrinsics",)
    return all(calib.get(key) for key in needed)


def find(wanted: str, variants) -> list[tuple[str, dict]]:
    """Setups with this name (any case) or id, as (variant, setup)."""
    return [(v, s) for v in variants for s in list_setups(v)
            if wanted.lower() in (s["name"].lower(), s["id"])]


def available_sections(variant: str, setup_id: str) -> list[str]:
    """Sections the setup actually contains (for the selection dialog)."""
    settings, calib = load_files(variant, setup_id)
    out = []
    for sid, sec in SECTIONS[variant].items():
        if sec.get("calibration") and any(k in calib for k in sec["calibration"]):
            out.append(sid)
        elif not sec.get("calibration") and settings:
            out.append(sid)
    return out


def section_settings_keys(variant: str, section: str, model) -> tuple:
    sec = SECTIONS[variant][section]
    if section == "other":
        used = {k for s in SECTIONS[variant].values() for k in s.get("settings", ())}
        return tuple(k for k in model.model_fields if k not in used)
    return sec.get("settings", ())


def import_sections(variant: str, source_id: str, sections: list[str], model) -> tuple[dict, dict]:
    """What is copied from the source setup: (settings changes, calibration
    changes; None value = remove the key). Writes nothing - the caller applies
    it to the active setup."""
    unknown = [s for s in sections if s not in SECTIONS[variant]]
    if unknown:
        raise SetupError(f"unknown section(s): {', '.join(unknown)}")
    src_settings, src_calib = load_files(variant, source_id)
    full = model.model_validate(src_settings).model_dump(mode="json")  # missing fields = defaults
    settings_changes, calib_changes = {}, {}
    for section in sections:
        for key in section_settings_keys(variant, section, model):
            settings_changes[key] = full[key]
        for key in SECTIONS[variant][section].get("calibration", ()):
            calib_changes[key] = src_calib.get(key)
            if variant == "dual" and key == "camA" and key in src_calib:
                # compatibility: the shared image size follows camera A
                calib_changes["image_size"] = src_calib.get("image_size")
                calib_changes["cam_res"] = src_calib.get("cam_res")
    return settings_changes, calib_changes


def all_setup_dirs() -> list[tuple[str, Path, str]]:
    """(variant, folder, name) of all setups - for the derived camera library."""
    out = []
    for variant in paths.VARIANTS:
        for s in list_setups(variant):
            out.append((variant, paths.setups_dir(variant) / s["id"], s["name"]))
    return out


# --- adopting data from before setups existed ----------------------------------------

def migrate_flat_layout(variant: str) -> str | None:
    """If settings.json/calibration.json still lie directly in the variant folder
    (state before setups), they become the setup "Default". Once."""
    root = paths.variant_dir(variant)
    flat = [root / "settings.json", root / "calibration.json"]
    if not any(f.exists() for f in flat) or list_setups(variant):
        return None
    setup_id = create(variant, "Default")
    d = paths.setups_dir(variant) / setup_id
    if flat[0].exists():
        shutil.move(str(flat[0]), d / "settings.json")
    if flat[1].exists():
        calib = _read(flat[1])
        if variant == "single":
            calib = _migrate_single_calibration(calib, d)
        write_json_atomic(d / "calibration.json", calib)
        flat[1].unlink()
    for leftover in (root / "calibration.json.bak", root / "setups.json", root / "setup.json"):
        leftover.unlink(missing_ok=True)
    set_active(variant, setup_id)
    return setup_id


def _migrate_single_calibration(old: dict, setup: Path) -> dict:
    """Old single intrinsics in data/cameras.json -> new format of the setup."""
    from .common.camera_library import camera_uid
    from .common.settings_base import CameraRef

    settings = _read(setup / "settings.json") or {}
    ref = CameraRef.model_validate(settings.get("camera", {}).get("device", {}))
    uid = camera_uid(ref)
    out = {}
    library = _read(paths.data_dir() / "cameras.json") or {}
    entries = library.get("cameras", {}).get(uid, {}).get("intrinsics", {})
    if entries:
        entry = entries[sorted(entries)[-1]]
        out["intrinsics"] = {**entry, "camera": uid, "camera_name": ref.name}
    return out
