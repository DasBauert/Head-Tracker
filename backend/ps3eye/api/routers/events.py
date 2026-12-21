import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["events"])


@router.websocket("/ws/events")
async def events(ws: WebSocket):
    """Server -> UI: {"type": ..., ...}, e.g. hello, settings {variant} (settings
    changed), setup, calibration, session, telemetry, udp - see lib/events.tsx."""
    hub = ws.app.state.ps3eye.events
    hub.bind_loop(asyncio.get_running_loop())
    await hub.connect(ws)
    try:
        await ws.send_json({"type": "hello"})
        while True:
            await ws.receive_text()  # the client does not send anything (yet) - just wait for the disconnect
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)
