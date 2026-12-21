"""Setups in the running backend: create, switch, delete, copy sections from
another setup - including switching the settings stores, stopping the
variant's session and notifying the UI."""

from .. import paths, setups
from ..dual import calibration_store as dual_calibration
from ..single import calibration_store as single_calibration
from .camera_sync import sync_dual, sync_single


def _switch(state, variant: str) -> None:
    current = state.sessions.current
    if current is not None and current.variant == variant:
        state.sessions.stop()  # the session depends on settings/calibration of the old setup
    state.stores[variant].switch(paths.settings_file(variant))
    if variant == "dual":
        sync_dual(state)
    else:
        sync_single(state)
    state.events.publish({"type": "setup", "variant": variant})


def activate(state, variant: str, setup_id: str) -> None:
    setups.set_active(variant, setup_id)
    _switch(state, variant)


def create(state, variant: str, name: str, copy_from: str | None = None) -> str:
    setup_id = setups.create(variant, name, copy_from)
    activate(state, variant, setup_id)
    return setup_id


def delete(state, variant: str, setup_id: str) -> None:
    was_active = setups.active_id(variant) == setup_id
    setups.delete(variant, setup_id)
    if was_active:
        _switch(state, variant)  # no active setup anymore - the UI asks for a new one


def import_sections(state, variant: str, source_id: str, sections: list[str]) -> None:
    """Copy sections from another setup into the active one."""
    store = state.stores[variant]
    settings_changes, calib_changes = setups.import_sections(variant, source_id, sections, store.model)
    if calib_changes:
        cal = dual_calibration if variant == "dual" else single_calibration
        calib = cal.load() or {}
        for key, value in calib_changes.items():
            if value is None:
                calib.pop(key, None)
            else:
                calib[key] = value
        cal._save(calib)
        state.events.publish({"type": "calibration", "variant": variant})
    if settings_changes:
        store.update(settings_changes)
    state.events.publish({"type": "setup", "variant": variant})
