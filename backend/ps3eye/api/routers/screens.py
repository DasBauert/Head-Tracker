"""Screens (monitor layout) and the Unity link, for both variants."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ... import setups
from ...common import screens_store
from ...common.screens import ScreenLayout, SolvedLayout, screen_size_cm, solve_layout
from ...unity import export as unity_export
from ...unity.build import BuildStatus
from ...unity.project import UnityProjectError, info as project_info, list_scenes
from ..deps import get_state
from ..state import AppState, Variant

router = APIRouter(tags=["screens"])

Vec3 = tuple[float, float, float]


class SolvedScreenOut(BaseModel):
    id: str
    name: str
    display: int
    ok: bool
    method: str | None = None
    level_from: str | None = None  # upright: screens it stands like ("" = tracking axes)
    residual_cm: float | None = None
    error: str | None = None
    warnings: list[str] = []
    width_cm: float
    height_cm: float
    center: Vec3 | None = None
    right: Vec3 | None = None
    up: Vec3 | None = None
    into: Vec3 | None = None
    corners: dict[str, Vec3] | None = None


class ScreensState(BaseModel):
    layout: ScreenLayout
    screens: list[SolvedScreenOut]
    warnings: list[str] = []


def _v(a) -> Vec3:
    return tuple(float(x) for x in a)  # type: ignore[return-value]


def _state(layout: ScreenLayout, solved: SolvedLayout) -> ScreensState:
    specs = {s.id: s for s in layout.screens}
    out = []
    for s in solved.screens:
        w, h = screen_size_cm(specs[s.id].diagonal_in, specs[s.id].aspect)
        p = s.pose
        out.append(SolvedScreenOut(
            id=s.id, name=s.name, display=s.display, ok=p is not None, method=s.method, level_from=s.level_from,
            residual_cm=s.residual_cm, error=s.error, warnings=s.warnings, width_cm=w, height_cm=h,
            center=_v(p.center) if p else None, right=_v(p.right) if p else None, up=_v(p.up) if p else None,
            into=_v(p.into) if p else None,
            corners={k: _v(c) for k, c in p.corners().items()} if p else None,
        ))
    return ScreensState(layout=layout, screens=out, warnings=solved.warnings)


@router.get("/api/{variant}/screens", response_model=ScreensState)
def get_screens(variant: Variant):
    layout = screens_store.load(variant.value)
    return _state(layout, solve_layout(layout))


@router.put("/api/{variant}/screens", response_model=ScreensState)
def put_screens(variant: Variant, layout: ScreenLayout, state: AppState = Depends(get_state)):
    """Save the layout of the active setup and return it placed."""
    screens_store.save(variant.value, layout)
    state.events.publish({"type": "screens", "variant": variant.value})
    return _state(layout, solve_layout(layout))


@router.post("/api/{variant}/screens/solve", response_model=ScreensState)
def solve_screens(variant: Variant, layout: ScreenLayout):
    """Place a layout without saving it (live preview while editing)."""
    return _state(layout, solve_layout(layout))


# --- Unity ---------------------------------------------------------------------------


class UnityStatus(BaseModel):
    project_path: str
    project_ok: bool
    error: str | None = None
    version: str | None = None
    editor: str | None = None
    project_open: bool = False
    exported: bool = False
    scenes: list[str] = []  # the project's scenes, to choose the one the rig goes into
    scene_exists: bool = False  # the chosen scene
    build: BuildStatus


class ExportRequest(BaseModel):
    # set up the scene: batch mode if the project is closed, otherwise the open editor does it
    setup_scene: bool = False


class ExportResult(BaseModel):
    files: list[str]
    project_open: bool
    build_started: bool
    status: UnityStatus


def _unity_status(variant: str, state: AppState) -> UnityStatus:
    layout = screens_store.load(variant)
    link = layout.unity
    status = UnityStatus(project_path=link.project_path, project_ok=False, build=state.unity_builder.status)
    try:
        p = project_info(link.project_path, link.editor_path)
    except UnityProjectError as exc:
        status.error = str(exc) if link.project_path else None
        return status
    folder = p.path / "Assets" / "HeadTracking"
    status.project_ok = True
    status.version = p.version
    status.editor = str(p.editor) if p.editor else None
    status.project_open = p.is_open
    status.exported = (folder / unity_export.LAYOUT_FILE).exists()
    status.scenes = list_scenes(p.path)
    status.scene_exists = link.scene_path in status.scenes
    return status


@router.get("/api/{variant}/unity", response_model=UnityStatus)
def unity_status(variant: Variant, state: AppState = Depends(get_state)):
    return _unity_status(variant.value, state)


@router.post("/api/{variant}/unity/export", response_model=ExportResult)
def unity_export_route(variant: Variant, body: ExportRequest, state: AppState = Depends(get_state)):
    """Write scripts + layout into the linked Unity project; with setup_scene
    also set up the scene (batch mode if the project is closed - otherwise the
    open editor does it when it next gets the focus)."""
    v = variant.value
    layout = screens_store.load(v)
    try:
        p = project_info(layout.unity.project_path, layout.unity.editor_path)
    except UnityProjectError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.setup_scene and layout.unity.scene_path not in list_scenes(p.path):
        raise HTTPException(422, "choose a scene of the project first")
    setup_id = setups.active_id(v)
    try:
        files = unity_export.export(
            layout, variant=v, setup=setups.name_of(v, setup_id) if setup_id else "",
            udp_port=state.stores[v].current.udp_port,
            request_build=body.setup_scene and p.is_open)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    build_started = False
    if body.setup_scene and not p.is_open:
        if p.editor is None:
            raise HTTPException(409, f"Unity {p.version or ''} was not found - set the path to Unity.exe".strip())
        try:
            state.unity_builder.start(p.editor, p.path)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        build_started = True
    return ExportResult(files=files, project_open=p.is_open, build_started=build_started,
                        status=_unity_status(v, state))
