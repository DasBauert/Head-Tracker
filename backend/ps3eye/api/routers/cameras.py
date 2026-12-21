"""Camera list and capture modes - the basis of the camera selection in the UI.

Both endpoints are sync (def), FastAPI runs them in the thread pool: listing/
querying talks to drivers and can take seconds without blocking the event loop
(WebSockets, other requests).
"""

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ...common import camera_library
from ...common.camera_backends import BACKENDS
from ...common.settings_base import CameraRef
from ..deps import get_state
from ..state import AppState

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


class BackendInfo(BaseModel):
    name: str
    label: str
    available: bool
    reason: str | None = None


class CameraEntry(BaseModel):
    backend: str
    backend_label: str
    id: str
    name: str
    path: str | None = None
    in_use: bool = False


class CameraList(BaseModel):
    backends: list[BackendInfo]
    cameras: list[CameraEntry]


class Mode(BaseModel):
    width: int
    height: int
    fps: list[int]


class Control(BaseModel):
    min: int
    max: int
    step: int
    default: int
    can_auto: bool
    can_manual: bool


class Controls(BaseModel):
    """Adjustable image parameters in the camera's units - null = not available."""

    exposure: Control | None
    gain: Control | None
    white_balance: Control | None


class CameraModes(BaseModel):
    modes: list[Mode]
    auto: Mode
    controls: Controls


@router.get("", response_model=CameraList)
def list_cameras(state: AppState = Depends(get_state)):
    if state.fake:
        backends = [BackendInfo(name="pseyepy", label="Fake camera", available=True)]
    else:
        backends = [
            BackendInfo(name=b.name, label=b.label, available=ok, reason=reason)
            for b in BACKENDS.values()
            for ok, reason in [b.available()]
        ]
    labels = {b.name: b.label for b in backends}
    lease = state.cameras.lease
    in_use = [spec.device for spec in lease.specs] if lease else []
    cameras = [
        CameraEntry(
            backend=c.backend, backend_label=labels.get(c.backend, c.backend), id=c.id, name=c.name, path=c.path,
            in_use=any(c.to_ref().same_device(d) for d in in_use),
        )
        for c in state.cameras.list_cameras()
    ]
    return CameraList(backends=backends, cameras=cameras)


class LibraryIntrinsics(BaseModel):
    size: str
    focal_px: float
    rms: float | None
    method: str
    created: str | None
    variant: str
    setup_id: str
    setup_name: str


class LibraryCamera(BaseModel):
    uid: str
    name: str
    stable: bool
    intrinsics: list[LibraryIntrinsics]


@router.get("/library", response_model=list[LibraryCamera])
def camera_library_list():
    """All cameras that any setup has intrinsics for (with source)."""
    out = []
    for uid, cam in camera_library.known_cameras().items():
        backend, _, rest = uid.partition(":")
        out.append(LibraryCamera(uid=uid, name=cam["name"], stable=not rest.startswith("#"), intrinsics=[
            LibraryIntrinsics(size=camera_library.size_key(e["image_size"]), focal_px=e["K"][0][0], rms=e.get("rms"),
                              method=e.get("method") or "chessboard", created=e.get("created"),
                              variant=e["variant"], setup_id=e["setup_id"], setup_name=e["setup_name"])
            for e in cam["entries"]
        ]))
    return out


@router.get("/modes", response_model=CameraModes)
def camera_modes(
    backend: str,
    id: str,
    path: str | None = Query(None),
    state: AppState = Depends(get_state),
):
    device = CameraRef(backend=backend, id=id, path=path)
    try:
        modes, auto = state.cameras.camera_modes(device)
        controls = state.cameras.camera_controls(device)
    except ValueError as exc:  # unknown backend
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:  # driver/device not reachable
        raise HTTPException(502, f"could not query camera modes: {exc}") from exc

    def mode(m) -> Mode:
        return Mode(width=m.width, height=m.height, fps=list(m.fps))

    return CameraModes(modes=[mode(m) for m in modes], auto=mode(auto), controls=Controls(**asdict(controls)))
