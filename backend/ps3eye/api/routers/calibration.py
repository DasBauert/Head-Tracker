import json
from dataclasses import asdict
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ... import paths
from ...common import camera_library
from ... import setups
from ...dual import calibration_store
from ...dual.calibration import (
    AXIS_CLICK_HINTS, axis_from_edge_clicks, base_triangulator, build_world_frame, camera_world_frame,
    point_from_clicks, world_report,
)
from ...dual.geometry import adapt_calibration, camera_geometry
from ...dual.triangulate import Triangulator
from ..camera_sync import current_devices, current_uids
from ..deps import get_state
from ..state import AppState, Variant

router = APIRouter(tags=["calibration"])


def _load(variant: str) -> dict:
    path = paths.calibration_file(variant)
    if path is None or not path.exists():
        raise HTTPException(404, f"{variant} is not calibrated yet")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@router.get("/api/{variant}/calibration")
def get_calibration(variant: Variant) -> dict[str, Any]:
    return _load(variant.value)


class CameraPose(BaseModel):
    position: list[float]
    forward: list[float]
    up: list[float]
    hfov_deg: float
    vfov_deg: float


class Geometry(BaseModel):
    baseline_cm: float
    angle_deg: float
    has_world_origin: bool
    origin_mode: str
    camera_a: CameraPose
    camera_b: CameraPose


@router.get("/api/dual/geometry", response_model=Geometry)
def get_geometry(state: AppState = Depends(get_state)):
    """Camera placement in the world coordinate system (Y up) - for the 3D scene."""
    origin_mode = state.stores["dual"].current.origin_mode
    return camera_geometry(_load("dual"), origin_mode)


# --- calibration wizard (dual) -----------------------------------------------------

Point = tuple[float, float]


def _live_calibration(state: AppState) -> dict:
    """Saved calibration, scaled to the resolution the cameras are currently
    running at - clicks arrive in current image pixels."""
    calib = calibration_store.load()
    if not calib or "R" not in calib:
        raise HTTPException(409, "the stereo calibration is required for the world origin")
    session = state.sessions.current
    if session is not None and session.lease is not None:
        calib, _w = adapt_calibration(calib, {r: m.size for r, m in session.lease.modes.items()})
    return calib


class LensInfo(BaseModel):
    focal_px: float
    image_size: list[int] | None = None


class CameraOffset(BaseModel):
    offset_cm: list[float]   # X, Y, Z
    angles_deg: list[float]  # yaw, pitch, roll


class WorldReport(BaseModel):
    camera_a: list[float]
    camera_b: list[float]
    height_difference_cm: float
    pair: CameraOffset
    origin: Literal["cam_a", "cam_b", "other"]
    a_to_origin: CameraOffset
    b_to_origin: CameraOffset


class RoleCamera(BaseModel):
    """The camera currently selected for a role and what is known about its intrinsics."""

    uid: str
    name: str
    stable: bool                     # uniquely identifiable (USB port/device path)
    own: bool                        # the active setup has intrinsics for exactly this camera
    from_setup: str | None = None    # ... copied automatically from this setup
    rms: float | None = None
    created: str | None = None
    other_setup: str | None = None   # another setup with intrinsics for this camera (if not own)
    other_setup_id: str | None = None


class CalibrationStatus(BaseModel):
    intrinsic_a: bool
    intrinsic_b: bool
    stereo: bool
    world: bool
    stereo_other_cameras: bool = False  # the stereo calibration belongs to other cameras
    cameras: dict[str, RoleCamera] = {}
    has_backup: bool
    camera_a: LensInfo | None = None
    camera_b: LensInfo | None = None
    report: WorldReport | None = None
    axis_hints: dict[str, tuple[str, str]] = AXIS_CLICK_HINTS


def _role_cameras(state: AppState) -> dict[str, RoleCamera]:
    calib = calibration_store.load() or {}
    active = setups.active_id("dual")
    out = {}
    for role, (ref, size) in current_devices(state).items():
        uid = camera_library.camera_uid(ref)
        mine = calib.get(calibration_store.ROLE_KEYS[role]) or {}
        own = mine.get("camera") == uid
        other = None if own else camera_library.find_intrinsics(ref, size, exclude=("dual", active) if active else None)
        out[role] = RoleCamera(
            uid=uid, name=ref.name or uid, stable=camera_library.is_stable(ref), own=own,
            from_setup=mine.get("from_setup") if own else None,
            rms=mine.get("rms") if own else None, created=mine.get("created") if own else None,
            other_setup=other and other["setup_name"], other_setup_id=other and other["setup_id"],
        )
    return out


@router.get("/api/dual/calibration/status", response_model=CalibrationStatus)
def calibration_status(state: AppState = Depends(get_state)):
    calib = calibration_store.load()
    st = calibration_store.status(calib, current_uids(state))
    path = paths.calibration_file("dual")  # None without an active setup
    has_backup = path is not None and path.with_name("calibration.json.bak").exists()
    extra = {"cameras": _role_cameras(state)}
    if calib:
        for role, key in (("a", "camA"), ("b", "camB")):
            if key in calib:
                cam = calib[key]
                size = cam.get("image_size") or calib.get("image_size")
                extra[f"camera_{role}"] = {"focal_px": cam["K"][0][0], "image_size": size}
        if st["stereo"]:
            extra["report"] = world_report(calib, calib.get("world"), state.stores["dual"].current.origin_mode)
    return CalibrationStatus(**st, has_backup=has_backup, **extra)


@router.post("/api/dual/calibration/restore", response_model=CalibrationStatus)
def restore_calibration(state: AppState = Depends(get_state)):
    try:
        calibration_store.restore_backup()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return calibration_status(state)


class AxisRequest(BaseModel):
    pts_a: tuple[Point, Point]
    pts_b: tuple[Point, Point]


@router.post("/api/dual/world/axis")
def world_axis(body: AxisRequest, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """Axis direction from edge clicks (2 in A in arrow direction, 2 in B anywhere on the edge)."""
    tri = base_triangulator(_live_calibration(state))
    return asdict(axis_from_edge_clicks(tri, body.pts_a, body.pts_b))


class PointRequest(BaseModel):
    pt_a: Point
    pt_b: Point


@router.post("/api/dual/world/point")
def world_point(body: PointRequest, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """The same point in both images -> 3D in raw camera-A coordinates (origin)."""
    raw, error = point_from_clicks(base_triangulator(_live_calibration(state)), body.pt_a, body.pt_b)
    return {"raw": raw, "error": error}


class WorldRequest(BaseModel):
    camera: Literal["a", "b"] | None = None  # origin and axes of this camera; ignores the rest
    pair: str = "XY"
    axes: dict[str, list[float] | None] = {}
    origin: dict[str, Any] = {"mode": "camera"}


@router.post("/api/dual/world/preview")
def world_preview(body: WorldRequest, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """Preview of a coordinate system: R/t, warnings and camera positions - nothing saved yet."""
    calib = _live_calibration(state)
    try:
        frame = camera_world_frame(calib, body.camera) if body.camera else build_world_frame(body.pair, body.axes, body.origin)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    world = {"R": frame.R, "t": frame.t}
    return {**asdict(frame), "report": world_report(calib, world)}


class MeasureResult(BaseModel):
    position: list[float] | None
    depth_a_cm: float
    depth_b_cm: float
    error: str | None = None


@router.post("/api/dual/measure", response_model=MeasureResult)
def measure(body: PointRequest, state: AppState = Depends(get_state)):
    """The same point clicked in both images -> world coordinates in the
    configured coordinate system."""
    tri = Triangulator(_live_calibration(state), origin_mode=state.stores["dual"].current.origin_mode)
    depth_a, depth_b = tri.camera_depths(body.pt_a, body.pt_b)
    if depth_a <= 0 or depth_b <= 0:
        return MeasureResult(position=None, depth_a_cm=depth_a, depth_b_cm=depth_b,
                             error="not the same physical point - the rays meet behind a camera")
    return MeasureResult(position=list(tri.triangulate(body.pt_a, body.pt_b)), depth_a_cm=depth_a, depth_b_cm=depth_b)


class WorldApply(BaseModel):
    world: dict[str, list] | None  # {"R": 3x3, "t": [3]} or null = no world origin


@router.post("/api/dual/world/apply", response_model=CalibrationStatus)
def world_apply(body: WorldApply, state: AppState = Depends(get_state)):
    try:
        calibration_store.apply_world(body.world, state.stores["dual"].current.origin_mode)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return calibration_status(state)
