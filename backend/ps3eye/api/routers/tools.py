"""Tools for both variants: log analysis and UDP monitor."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ... import paths
from ...common.log_analysis import LogError, analyze
from ..deps import get_state
from ..state import AppState, Variant

router = APIRouter(prefix="/api", tags=["tools"])


class TimelinePoint(BaseModel):
    row: int
    interval_ms: float | None
    detected: float


class FrameGap(BaseModel):
    row: int
    epoch: float | None
    interval_ms: float
    detected: bool


class TrackingGap(BaseModel):
    start: int
    end: int
    frames: int
    epoch: float | None


class ExtraBlobs(BaseModel):
    row: int
    epoch: float | None
    n_points: int
    areas: str


class LogReport(BaseModel):
    path: str
    variant: Variant
    frames: int
    empty: bool
    duration_s: float | None = None
    median_interval_ms: float | None = None
    fps: float | None = None
    detection_rate: float | None = None
    frame_gaps_total: int = 0
    frame_gaps: list[FrameGap] = []
    tracking_gaps_total: int = 0
    tracking_gaps: list[TrackingGap] = []
    longest_tracking_gap: int = 0
    rejected: int = 0
    timeline: list[TimelinePoint] = []
    extra_blobs_total: int | None = None
    extra_blobs: list[ExtraBlobs] | None = None
    missing_a: int | None = None
    missing_b: int | None = None


class LogFile(BaseModel):
    name: str
    path: str
    size_bytes: int
    modified: float  # Unix epoch


@router.get("/{variant}/logs", response_model=list[LogFile])
def list_logs(variant: Variant):
    """Position logs of the variant (one per tracking run), newest first."""
    out = []
    for p in paths.log_files(variant.value):
        try:
            st = p.stat()
        except OSError:  # deleted meanwhile
            continue
        out.append(LogFile(name=p.name, path=str(p), size_bytes=st.st_size, modified=st.st_mtime))
    return out


@router.get("/{variant}/log-analysis", response_model=LogReport)
def log_analysis(variant: Variant, path: str | None = Query(None, description="CSV file (default: the newest log)")):
    """Analyse a position log (written while tracking with "Log positions")."""
    target = Path(path) if path else paths.latest_log_file(variant.value)
    if target is None:
        raise HTTPException(404, "no position log yet - enable 'Log positions' and track first")
    try:
        return analyze(target)
    except FileNotFoundError:
        raise HTTPException(404, f"no log file at {target} - enable 'Log positions' and track first") from None
    except (LogError, KeyError, ValueError) as exc:
        raise HTTPException(422, f"cannot read {target.name}: {exc}") from None


class UdpPacket(BaseModel):
    x: float
    y: float
    z: float
    epoch: float
    extra: list[float]
    latency_ms: float
    received: float
    source: str


class UdpStatus(BaseModel):
    running: bool
    ip: str | None
    port: int | None
    count: int
    invalid: int
    rate_hz: float
    last: UdpPacket | None
    error: str | None


class UdpStart(BaseModel):
    ip: str = "127.0.0.1"
    port: int = Field(4242, ge=1, le=65535)


@router.get("/udp-monitor", response_model=UdpStatus)
def udp_status(state: AppState = Depends(get_state)) -> Any:
    return state.udp_monitor.status()


@router.post("/udp-monitor", response_model=UdpStatus)
def udp_start(body: UdpStart, state: AppState = Depends(get_state)) -> Any:
    try:
        state.udp_monitor.start(body.ip, body.port)
    except OSError as exc:
        raise HTTPException(409, str(exc)) from None
    return state.udp_monitor.status()


@router.delete("/udp-monitor", response_model=UdpStatus)
def udp_stop(state: AppState = Depends(get_state)) -> Any:
    state.udp_monitor.stop()
    return state.udp_monitor.status()
