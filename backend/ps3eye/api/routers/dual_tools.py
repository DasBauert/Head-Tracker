"""Tools of the two-camera variant that do not need their own session."""

import json
import random

import numpy as np

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ... import paths
from ...common.settings_store import write_json_atomic
from ...dual.settings import DualSettings
from ...dual import dataset
from ...dual.hsv import sample_hsv, suggest_range
from ...dual.calibration_store import converted_screens
from ...dual.swap import swap_calibration_dict, swapped_settings
from ..deps import get_state
from ..state import AppState

router = APIRouter(prefix="/api/dual", tags=["dual tools"])


@router.post("/swap-cameras", response_model=DualSettings)
def swap_cameras(state: AppState = Depends(get_state)):
    """Fully swap camera A and B: camera configs, exclusion zones AND
    calibration (intrinsics, R/T, world origin). Only all of it together is
    consistent - otherwise the physical camera would get the calibration data
    of the other one without anything crashing. A running session reopens the
    cameras by itself afterwards."""
    store = state.stores["dual"]
    calib_path = paths.calibration_file("dual")
    if calib_path is not None and calib_path.exists():
        with open(calib_path, encoding="utf-8") as f:
            calib = json.load(f)
        swapped = swap_calibration_dict(calib)
        if "R" in calib:  # the origin may follow camera A: convert the screen points (X_B = R X_A + T)
            R, T = np.array(calib["R"], float), np.array(calib["T"], float).reshape(3, 1)
            swapped = converted_screens(calib, swapped, store.current.origin_mode, lambda raw: R @ raw + T)
        write_json_atomic(calib_path, swapped)  # only after closing (Windows)
    return store.update(swapped_settings(store.current))


class SampleRequest(BaseModel):
    role: str = Field(pattern="^[ab]$")
    x: int
    y: int


class SampleResult(BaseModel):
    hsv: tuple[int, int, int]
    lower: tuple[int, int, int]
    upper: tuple[int, int, int]


@router.post("/sample-hsv", response_model=SampleResult)
def sample(body: SampleRequest, state: AppState = Depends(get_state)):
    """Measure the colour at an image point of the running session and suggest
    a threshold (click into the camera image on the marker colour page).
    Saves nothing - the UI decides which marker it is for."""
    session = state.sessions.current
    frame = session.frames.latest().get(body.role) if session else None
    if frame is None:
        raise HTTPException(409, "no camera image - start the preview first")
    try:
        hsv = sample_hsv(frame, body.x, body.y)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    lower, upper = suggest_range(hsv)
    return SampleResult(hsv=hsv, lower=lower, upper=upper)


# --- dataset ----------------------------------------------------------------------


class DatasetStats(BaseModel):
    path: str
    total: int
    per_cam: dict[str, int]
    sessions: int
    size_mb: float


@router.get("/dataset/stats", response_model=DatasetStats)
def dataset_stats():
    return dataset.stats()


class DatasetItems(BaseModel):
    total: int
    items: list[dict[str, str]]


@router.get("/dataset/items", response_model=DatasetItems)
def dataset_items(
    cam: str | None = Query(None, pattern="^cam[AB]$"),
    offset: int = Query(0, ge=0),
    limit: int = Query(1, ge=1, le=200),
    seed: int | None = Query(None, description="random but stable order"),
):
    """Examples page by page (optionally shuffled)."""
    rows = dataset.read_rows(cam)
    if seed is not None:
        random.Random(seed).shuffle(rows)
    return DatasetItems(total=len(rows), items=rows[offset:offset + limit])


@router.get("/dataset/image/{kind}/{cam}/{filename}", response_class=FileResponse)
def dataset_image(kind: str, cam: str, filename: str):
    try:
        path = dataset.image_path(kind, cam, filename)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if path is None or not path.exists():
        raise HTTPException(404, "image not found")
    return FileResponse(path, media_type="image/png")


@router.delete("/dataset/items/{cam}/{filename}", status_code=204)
def dataset_delete(cam: str, filename: str):
    try:
        found = dataset.delete_example(cam, filename)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not found:
        raise HTTPException(404, "example not found")
