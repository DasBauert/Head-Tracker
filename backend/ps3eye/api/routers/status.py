"""Setup progress per variant (overview, checks, tracking lock)."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ... import setup_status
from ..camera_sync import current_devices, current_uids
from ..deps import get_state
from ..state import AppState, Variant

router = APIRouter(prefix="/api", tags=["status"])


class StepPart(BaseModel):
    id: str
    done: bool
    optional: bool


class SetupStep(BaseModel):
    id: str
    done: bool
    optional: bool
    confirmable: bool
    parts: list[StepPart]
    detail: dict[str, Any]


class SetupStatus(BaseModel):
    variant: Variant
    steps: list[SetupStep]
    next_step: str | None   # first open required step
    ready: bool             # tracking can start
    blockers: list[str]     # steps still missing for that


@router.get("/{variant}/status", response_model=SetupStatus)
def setup_progress(variant: Variant, state: AppState = Depends(get_state)):
    settings = state.stores[variant].current
    try:
        connected = state.cameras.list_cameras()
    except Exception:
        connected = []
    if variant == Variant.dual:
        steps = setup_status.dual_steps(settings, connected, current_uids(state))
    else:
        _ref, size = current_devices(state, "single")["0"]
        steps = setup_status.single_steps(settings, connected, size)
    summary = setup_status.summarize(variant.value, steps)
    return {**summary, "steps": [asdict(s) for s in summary["steps"]]}


@router.post("/{variant}/setup/{step}/confirm", response_model=SetupStatus)
def confirm_step(variant: Variant, step: str, state: AppState = Depends(get_state)):
    """Mark a step as done (for steps that cannot be detected from the data)."""
    confirmable = {s["id"] for s in setup_progress(variant, state)["steps"] if s["confirmable"]}
    if step not in confirmable:
        raise HTTPException(422, f"step {step!r} cannot be confirmed manually")
    setup_status.confirm(variant.value, step)
    state.events.publish({"type": "setup", "variant": variant.value})
    return setup_progress(variant, state)

