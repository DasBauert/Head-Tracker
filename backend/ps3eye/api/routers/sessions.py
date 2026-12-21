"""Start/stop sessions and stream their camera images."""

import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from ...sessions.base import SessionError
from ...sessions.manager import SessionBusy, UnknownSession
from ...sessions.views import VIEWS, encode_jpeg, render_view
from ..deps import get_state
from ..state import AppState, Variant

router = APIRouter(prefix="/api", tags=["session"])


class ModeInfo(BaseModel):
    width: int
    height: int
    fps: int


class SessionStatus(BaseModel):
    kind: str
    label: str
    variant: str
    params: dict[str, Any] = {}
    state: Literal["starting", "running", "error", "stopped"]
    error: str | None = None
    warnings: list[str] = []
    started_at: float
    fps: dict[str, float] = {}
    modes: dict[str, ModeInfo] = {}
    packets_sent: int | None = None
    results: list[dict[str, Any]] | None = None  # benchmark: results per stage


class StartSession(BaseModel):
    variant: Variant
    kind: str
    params: dict[str, Any] = {}
    replace: bool = False  # replace another running session instead of 409


@router.get("/session", response_model=SessionStatus | None)
def get_session(state: AppState = Depends(get_state)):
    return state.sessions.status()


@router.post("/session", response_model=SessionStatus, responses={409: {"description": "another session runs"}})
def start_session(body: StartSession, state: AppState = Depends(get_state)):
    try:
        session = state.sessions.start(body.variant.value, body.kind, body.params, replace=body.replace)
    except UnknownSession as exc:
        raise HTTPException(404, str(exc)) from exc
    except SessionBusy as exc:
        raise HTTPException(409, {"message": str(exc), "current": exc.current}) from exc
    except SessionError as exc:
        raise HTTPException(422, str(exc)) from exc
    return session.status()


class SessionAction(BaseModel):
    action: str
    payload: dict[str, Any] = {}


@router.post("/session/action")
def session_action(body: SessionAction, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """Command to the running session (e.g. calibration: capture/compute/apply)."""
    session = state.sessions.current
    if session is None or not session.running:
        raise HTTPException(409, "no running session")
    try:
        return session.action(body.action, body.payload)
    except SessionError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/session/snapshot/{key}", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}})
def session_snapshot(key: str, state: AppState = Depends(get_state)):
    """Still image of the running session (e.g. head geometry: capture for clicking the eyes)."""
    session = state.sessions.current
    if session is None or not hasattr(session, "snapshot"):
        raise HTTPException(404, "no snapshots in this session")
    try:
        return Response(session.snapshot(key), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except SessionError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/session", status_code=204)
def stop_session(state: AppState = Depends(get_state)):
    state.sessions.stop()


BOUNDARY = "frame"


@router.get("/stream/{role}", response_class=StreamingResponse)
def stream(
    role: str,
    view: str = Query("raw"),
    fps: float = Query(30.0, gt=0, le=60),
    quality: int = Query(75, ge=20, le=95),
    state: AppState = Depends(get_state),
):
    """MJPEG stream of the running session (for <img src=...>). Ends with the
    session. Every stream encodes on its own and throttled - the session is
    not affected."""
    if view not in VIEWS:
        raise HTTPException(422, f"view must be one of {VIEWS}")
    session = state.sessions.current
    if session is None or session.frames.closed:
        raise HTTPException(409, "no running session")
    hub = session.frames
    period = 1.0 / fps

    def frames():
        seq = 0
        next_at = 0.0
        while True:
            got = hub.wait_next(seq, timeout=2.0)
            if got is None:
                if hub.closed:
                    return
                continue
            seq, images = got
            now = time.perf_counter()
            if now < next_at or role not in images:
                continue
            next_at = now + period
            img = render_view(session.variant, role, images[role], view, session.settings)
            jpeg = encode_jpeg(img, quality)
            yield (
                f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode()
                + jpeg
                + b"\r\n"
            )

    return StreamingResponse(
        frames(),
        media_type=f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        headers={"Cache-Control": "no-store"},
    )
