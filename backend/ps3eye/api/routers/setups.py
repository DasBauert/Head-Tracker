"""Setups per variant: list, create, switch, rename, delete and copy
sections from another setup ("Load from another setup")."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ... import setups
from .. import setup_service
from ..deps import get_state
from ..state import AppState, Variant

router = APIRouter(prefix="/api/{variant}/setups", tags=["setups"])


class SetupInfo(BaseModel):
    id: str
    name: str
    created: str | None
    updated: str | None
    sections: list[str]  # sections with content (for "Load from another setup")


class SetupList(BaseModel):
    active: str | None
    setups: list[SetupInfo]
    sections: list[str]  # all sections of this variant


class SetupCreate(BaseModel):
    name: str
    copy_from: str | None = None  # copy of an existing setup instead of default values


class SetupRename(BaseModel):
    name: str


class SetupImport(BaseModel):
    source: str
    sections: list[str]


@router.get("", response_model=SetupList)
def list_setups(variant: Variant):
    return SetupList(
        active=setups.active_id(variant.value),
        setups=[SetupInfo(**s, sections=setups.available_sections(variant.value, s["id"]))
                for s in setups.list_setups(variant.value)],
        sections=list(setups.SECTIONS[variant.value]),
    )


@router.post("", response_model=SetupList)
def create_setup(variant: Variant, body: SetupCreate, state: AppState = Depends(get_state)):
    """Create a new setup and make it active."""
    setup_service.create(state, variant.value, body.name, body.copy_from)
    return list_setups(variant)


@router.post("/{setup_id}/activate", response_model=SetupList)
def activate_setup(variant: Variant, setup_id: str, state: AppState = Depends(get_state)):
    setup_service.activate(state, variant.value, setup_id)
    return list_setups(variant)


@router.patch("/{setup_id}", response_model=SetupList)
def rename_setup(variant: Variant, setup_id: str, body: SetupRename, state: AppState = Depends(get_state)):
    setups.rename(variant.value, setup_id, body.name)
    state.events.publish({"type": "setup", "variant": variant.value})
    return list_setups(variant)


@router.delete("/{setup_id}", response_model=SetupList)
def delete_setup(variant: Variant, setup_id: str, state: AppState = Depends(get_state)):
    setup_service.delete(state, variant.value, setup_id)
    return list_setups(variant)


@router.post("/import", response_model=SetupList)
def import_sections(variant: Variant, body: SetupImport, state: AppState = Depends(get_state)):
    """Copy the chosen sections from another setup into the active one."""
    setup_service.import_sections(state, variant.value, body.source, body.sections)
    return list_setups(variant)
