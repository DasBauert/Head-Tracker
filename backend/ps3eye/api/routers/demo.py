"""Animated help demos (i button): MJPEG of a fake scene with hints."""

import time

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from ...demo import DEMOS, make_demo
from ...sessions.views import encode_jpeg

router = APIRouter(prefix="/api/demo", tags=["help"])
BOUNDARY = "frame"


@router.get("", response_model=list[str])
def list_demos():
    return sorted(DEMOS)


@router.get("/{demo_id}", response_class=StreamingResponse)
def demo_stream(demo_id: str, fps: float = Query(15.0, gt=0, le=30)):
    """Endless loop of the demo; ends when the client disconnects (dialog closed)."""
    demo = make_demo(demo_id)
    if demo is None:
        raise HTTPException(404, f"no demo {demo_id!r}")
    period = 1.0 / fps

    def frames():
        start = time.perf_counter()
        while True:
            t0 = time.perf_counter()
            jpeg = encode_jpeg(demo.render(t0 - start), 80)
            yield (f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode()
                   + jpeg + b"\r\n")
            time.sleep(max(0.0, period - (time.perf_counter() - t0)))

    return StreamingResponse(frames(), media_type=f"multipart/x-mixed-replace; boundary={BOUNDARY}",
                             headers={"Cache-Control": "no-store"})
